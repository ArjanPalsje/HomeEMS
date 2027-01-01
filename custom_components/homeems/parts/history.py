"""Meters, bookkeeping of energy and money, and the measured history."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
import math
import time
from typing import Any

from homeassistant.util import dt as dt_util

from ..adapters import read
from ..adapters.sources import hourly_energy, hourly_means, price_profile, state_series, tariff_type
from ..const import (
    CONF_ENERGY_SOURCE, ENERGY_AUTO, ENERGY_POWER, ENERGY_FAST, ENERGY_COUNTER, METER_ACCURATE, CONF_DISPLAY_BATTERY,
    CONF_DISPLAY_GRID, CONF_DISPLAY_SOLAR, METER_COMBINED, METER_FAST, METER_AUTO, CONF_AUTO_DELAYS,
    CONF_HOUSE_METERS, CONF_BAT_CHARGE_ENERGY, CONF_BAT_DISCHARGE_ENERGY, CONF_CAPACITY_KWH, CONF_AC_ENERGY,
    CONF_AC_POWER, CONF_BATTERY_POWER, CONF_BATTERY_POWER_INVERT, CONF_SOC_ENTITY, CONF_CHARGE_POWER, CONF_V2X_POWER,
    CONF_BATTERY_DELAY_S, CONF_BATTERY_FAST_DELAY_S, CONF_BATTERY_FAST_POWER, CONF_CHARGER_POWER, CONF_CHARGER_ENERGY,
    CONF_DISCHARGE_POWER, CONF_CHARGER_HOUSE_EXCLUDE, CONF_GRID_POWER, CONF_GRID_POWER_INVERT, CONF_HISTORY_DAYS,
    CONF_HOUSE_ENTITY, CONF_HOUSE_EXCLUDE_PLANNED, CONF_HOUSE_SOURCE, CONF_POWER_ENTITY, CONF_PRICE_ENTITY,
    CONF_PRICE_HISTORY_DAYS, CONF_PRICE_PREDICT_H, TARIFF_CURRENT, CONF_RECENT_WEIGHT, CONF_SOLAR_POWER,
    CONF_WEEKDAY_WEIGHT, DOMAIN, HOUSE_SENSOR, CONF_ENERGY_ENTITY,
)
from ..core.consumption import LEARN_HISTORY_DAYS, ConsumptionSettings, reserve_quantile
from ..core.autoconf import HouseMeterJudge, LagLearner, config_signature
from .common import (
    BatteryRuntime, HISTORY_RETRY_S, MonitorRuntime, _f, _minute_medians, battery_power_terms, house_rows,
)

_LOGGER = logging.getLogger(__name__)

COUNTER_STATS_MIN_S = 3 * 86400.0  # over less, what is still in the battery weighs too much in the counters' round trip


class HistoryPart:
    """Meters, bookkeeping of energy and money, and the measured history. A part of :class:`..runtime.HomeEMSRuntime`."""

    def monitor_power(self, m: MonitorRuntime) -> float | None:
        return read(self.hass, m.conf.get(CONF_POWER_ENTITY), "power")

    def monitor_energy(self, m: MonitorRuntime) -> float | None:
        """The reading of the device's energy meter (kWh), when it has one."""
        return read(self.hass, m.energy_entity, "energy") if m.energy_entity else None

    def monitor_today_kwh(self, m: MonitorRuntime) -> float:
        """Energy used today: from the energy meter since we first saw it today, plus the quarters before that."""
        day0 = dt_util.start_of_local_day().timestamp()
        quarters = [h for h in self.history if h["s"] >= day0]
        e = self.monitor_energy(m)
        if e is not None and m.e_since is not None and m.e_day == dt_util.now().date().isoformat() and e >= m.e_since:
            before = sum(h["loads"].get(m.subentry_id, 0) / 4000 for h in quarters if h["e"] <= m.e_since_t)
            return before + e - m.e_since
        return sum(h["loads"].get(m.subentry_id, 0) / 4000 for h in quarters)

    def live_power(self) -> dict:
        """Power right now (W): solar, the grid (+ import), the battery (+ charging), EV and appliances, and the house.

        Grid, solar and battery each show the meter chosen under Display; the house is grid + solar − battery − EV −
        appliances from the meters chosen for the house (the same values, so the overview adds up, when those match).
        """
        now = time.time()

        def choice(key: str) -> str:
            return self.conf.get(key) or METER_COMBINED

        ev = sum(max(0.0, c.adapter.power_w() or 0.0) for c in self.chargers.values())
        given = self.cars_give_w()
        ev_house = sum(max(0.0, c.adapter.power_w() or 0.0) for c in self.chargers.values() if self._charger_off_house(c)) - given
        apps = sum(max(0.0, a.adapter.power_w() or 0.0) for a in self.appliances.values())
        apps += sum(max(0.0, fl.adapter.power_w() or 0.0) for fl in self.loads.values())
        s = self.meter_value("solar", choice(CONF_DISPLAY_SOLAR), now)
        g = self.meter_value("grid", choice(CONF_DISPLAY_GRID), now)
        b = self.meter_value("battery", choice(CONF_DISPLAY_BATTERY), now)
        house_meter = self.house_meters()
        hs, hg, hb = s, g, b
        if any(choice(k) != house_meter for k in (CONF_DISPLAY_SOLAR, CONF_DISPLAY_GRID, CONF_DISPLAY_BATTERY)):
            hs, hg, hb = (self.meter_value(k, house_meter, now) for k in ("solar", "grid", "battery"))
        house = None if hg is None else max(0.0, hg + (hs or 0.0) - (hb or 0.0) - ev_house - apps)
        # what of the EV power is in the house as well: the chargers that count as house use
        in_house = sum(max(0.0, c.adapter.power_w() or 0.0) for c in self.chargers.values() if not self._charger_off_house(c))
        return {"solar_w": s, "grid_w": g, "battery_w": b, "ev_w": ev, "ev_given_w": given, "ev_in_house_w": in_house,
                "devices_w": apps, "house_w": house}

    def house_meters(self) -> str:
        """The meters the house is computed from: as chosen, or (automatic) the ones judged most sensible."""
        choice = self.conf.get(CONF_HOUSE_METERS) or METER_AUTO
        if choice == METER_AUTO:
            return self.house_judge.choice or METER_FAST
        return choice

    def _autoconf(self, now: float) -> None:
        """Each step: the house by every meter choice, side by side; each minute: the delay of each slow meter."""
        ev = sum(max(0.0, c.adapter.power_w() or 0.0) for c in self.chargers.values() if self._charger_off_house(c)) - self.cars_give_w()
        apps = sum(max(0.0, a.adapter.power_w() or 0.0) for a in self.appliances.values())
        apps += sum(max(0.0, fl.adapter.power_w() or 0.0) for fl in self.loads.values())
        house = {}
        for m in HouseMeterJudge.OPTIONS:
            g = self.meter_value("grid", m, now)
            house[m] = None if g is None else g + (self.meter_value("solar", m, now) or 0.0) - (self.meter_value("battery", m, now) or 0.0) - ev - apps
        self.house_judge.observe(now, house)
        if now - self._lag_t < 60:
            return
        self._lag_t = now
        pairs = {"grid": (self.grid_accurate, self.grid_fast)}
        if self.solar_channel is not None:
            pairs["solar"] = (self.solar_channel.accurate, self.solar_channel.fast)
        bat = self.battery
        if bat is not None and bat.adapter.channel is not None and bat.adapter.channel.fast is not None:
            if "battery" not in self.lag_learners:
                bc = bat.conf
                self.lag_learners["battery"] = LagLearner(_f(bc, CONF_BATTERY_DELAY_S), signature=config_signature(
                    bc.get(CONF_BATTERY_POWER), bc.get(CONF_CHARGE_POWER), bc.get(CONF_DISCHARGE_POWER),
                    bc.get(CONF_BATTERY_FAST_POWER), bool(bc.get(CONF_BATTERY_POWER_INVERT)),
                    _f(bc, CONF_BATTERY_DELAY_S), _f(bc, CONF_BATTERY_FAST_DELAY_S)))
                self.lag_learners["battery"].restore((self._lag_saved or {}).get("battery"))
            pairs["battery"] = (bat.adapter.channel.accurate, bat.adapter.channel.fast)
        for key, learner in self.lag_learners.items():
            slow, fast = pairs.get(key, (None, None))
            if slow is None or fast is None:
                continue
            learner.judge(slow, fast, now)
            learner.steady(slow, fast, now)
            # used once learned (and while learning is on); else the delay from the settings
            lag = learner.learned
            target = (lag + fast.delay) if (lag is not None and self.conf.get(CONF_AUTO_DELAYS, True)) else learner.configured
            # a new delay is taken in gradually: the combined value must not jump while the power stays the same
            slow.delay = learner.ramp(now, target, current=slow.delay)

    def autoconf_info(self) -> dict:
        return {
            "auto_delays": bool(self.conf.get(CONF_AUTO_DELAYS, True)),
            "delays": {k: {"learned": v.learned, "configured": v.configured, "votes": len(v.votes),
                                  "corr": None if v.last_corr is None else round(v.last_corr, 2), "deviation": v.deviation()}
                       for k, v in self.lag_learners.items()},
            "house_setting": self.conf.get(CONF_HOUSE_METERS) or METER_AUTO,
            "house_meters": self.house_meters(), "house_scores": self.house_judge.scores(),
        }

    @staticmethod
    def _charger_off_house(ch) -> bool:
        """Whether this charger's power is taken off the house consumption (its own setting, on by default)."""
        return bool(ch.conf.get(CONF_CHARGER_HOUSE_EXCLUDE, True))

    def meter_value(self, what: str, meter: str, now: float) -> float | None:
        """Grid, solar or battery power (W) from one meter: "combined" (what the control uses), "accurate" (only the
        calibrated meter) or "fast" (the fast meter while it is fresh, else the combined value)."""

        def grid(meter: str) -> float | None:
            if self.grid_w is None:  # no fresh calibrated meter: unknown, as for the control
                return None
            if meter == METER_COMBINED:
                return self.grid_w
            shown = self.grid_channel.shown(now, meter)
            return self.grid_w if shown is None else shown

        def solar(meter: str) -> float | None:
            if self.solar_w() is None:
                return None  # the solar meter is unavailable: unknown, not its last value
            if meter != METER_COMBINED and self.solar_channel is not None:
                shown = self.solar_channel.shown(now, meter)
                if shown is not None:
                    return max(0.0, shown)
            return self.solar_w()

        def battery(meter: str) -> float | None:
            if self.battery is None:
                return None
            adapter = self.battery.adapter
            if meter != METER_COMBINED and adapter.raw_power() is not None:
                shown = adapter.channel.shown(now, meter) if adapter.channel is not None else adapter.raw_power()
                if shown is not None:
                    return shown
            return adapter.reading().power_w

        return {"grid": grid, "solar": solar, "battery": battery}[what](meter)

    # ------------------------------------------------------------- bookkeeping
    def _bookkeeping(self, now: float, dt: float, grid_w: float, battery_w: float) -> None:
        if dt <= 0 or self.import_price is None:
            return
        imp, exp = self.import_price, self.export_price if self.export_price is not None else 0.0

        def cost(g: float) -> float:
            return g * (imp if g > 0 else exp)

        without = grid_w - battery_w
        bat_sav = (cost(without) - cost(grid_w)) * dt / 3_600_000
        # the panels: what the grid would have cost without them (and without the battery), minus without the battery
        sun = max(0.0, self.solar_w() or 0.0) if self.conf.get(CONF_SOLAR_POWER) else 0.0
        sun_sav = (cost(without + sun) - cost(without)) * dt / 3_600_000
        self.savings_battery += bat_sav
        self.savings_solar += sun_sav
        self.savings_total += bat_sav + sun_sav
        bat = self.battery
        if bat is None:
            return
        kwh, cost0 = abs(battery_w) * dt / 3_600_000, bat.ledger.cost
        if battery_w > 0:
            surplus = max(0.0, -without)
            solar_part = min(battery_w, surplus) / battery_w
            bat.ledger.charge(kwh * solar_part, exp)
            bat.ledger.charge(kwh * (1 - solar_part), imp)
        elif battery_w < 0:
            bat.ledger.discharge(kwh)
        self._stored_change += bat.ledger.cost - cost0
        r = bat.adapter.reading()
        if r.soc is not None and r.capacity_kwh:
            self._stored_change += bat.ledger.follow(r.soc / 100 * r.capacity_kwh, r.capacity_kwh)

    # ------------------------------------------------------------- measured history (for the cards)
    def _restore_running_quarter(self, h: Any) -> None:
        """The quarter that ran when HomeEMS stopped: the same quarter goes on (the minutes it was down stay
        unmeasured); an earlier one is finished by the first control step, as if it had ended normally."""
        keys = ("s", "t", "grid", "bat", "solar", "loads", "f", "mm")
        if not isinstance(h, dict) or not all(k in h for k in keys) or self._hist is not None:
            return
        try:
            s = float(h["s"])
            if s < time.time() - 3600 or any(x.get("s") == s for x in self.history):
                return
            h = {**h, "s": s, "m": None, "loads": dict(h.get("loads") or {}), "pw": dict(h.get("pw") or {}),
                 "f": [list(x) for x in h["f"]], "mm": [list(x) for x in h["mm"]],
                 "smp": [tuple(x) for x in h.get("smp") or []], "pk": h.get("pk"), "e0": dict(h.get("e0") or {}),
                 "e0_t": float(h.get("e0_t") or time.time())}
            if s != math.floor(time.time() / 900) * 900:
                h["e0"] = {}  # the devices' meters since then also count the time after the quarter
            if len(h["f"]) != 3 or len(h["mm"]) != 15:
                return
        except (TypeError, ValueError):
            return
        self._hist = h

    def _record(self, now: float, dt: float, grid_w: float, battery_w: float) -> None:
        """Time-weighted averages per quarter hour of what really happened."""
        q0 = math.floor(now / 900) * 900
        h = self._hist
        if h is not None and h["s"] != q0:
            self._finish_quarter(h)
            h = None
            self._schedule_save()  # kept at once: a restart soon after must not lose the quarter
        if h is None:
            h = self._hist = {"s": q0, "t": 0.0, "grid": 0.0, "bat": 0.0, "solar": 0.0, "loads": {},
                              "ip": self.import_price, "ep": self.export_price, "e0": {}, "e0_t": now, "pw": {},
                              # per 5 minutes [t, grid, bat, solar, devices] (W·s), the minute running now and the
                              # highest / lowest minute means: so short peaks still show in the history
                              "f": [[0.0] * 5 for _ in range(3)], "mm": [[0.0] * 5 for _ in range(15)], "m": None, "pk": None}
        self._track_monitor_energy(now, h)
        if dt <= 0:
            return
        devices = self._quarter_step(h, now, dt, grid_w, battery_w)
        self._ledger_step(now, dt, grid_w, battery_w, dict(devices))

    def _quarter_step(self, h: dict, now: float, dt: float, grid_w: float,
                      battery_w: float) -> list[tuple[str, float | None]]:
        """One control step in the running quarter ``h``, by the meters chosen for the house; gives each device's power."""
        solar_raw = self.solar_w()
        solar_w = solar_raw or 0.0
        house_meter = self.house_meters()
        if house_meter != METER_COMBINED:
            g, b, so = (self.meter_value(k, house_meter, now) for k in ("grid", "battery", "solar"))
            grid_w = grid_w if g is None else g
            battery_w = battery_w if b is None else b
            solar_w = solar_w if so is None else max(0.0, so)
        if solar_raw is None and self.conf.get(CONF_SOLAR_POWER) and not self._sun_down():
            h["nosun"] = h.get("nosun", 0.0) + dt  # the sun is up and its meter gives nothing: not known, not 0 W
        h["t"] += dt
        h["grid"] += grid_w * dt
        h["bat"] += battery_w * dt
        h["solar"] += solar_w * dt
        devices = [(c.subentry_id, c.adapter.power_w()) for c in self.chargers.values()]
        devices += [(a.subentry_id, a.adapter.power_w()) for a in self.appliances.values()]
        devices += [(f.subentry_id, f.adapter.power_w()) for f in self.loads.values()]
        for m in self.monitors.values():
            w = self.monitor_power(m)
            devices.append((m.subentry_id, w))
            if w is not None:
                h["pw"][m.subentry_id] = h["pw"].get(m.subentry_id, 0.0) + dt
        for sid, w in devices:
            if w:
                h["loads"][sid] = h["loads"].get(sid, 0.0) + max(0.0, w) * dt
        given = self.cars_give_w()
        if given:
            h["giv"] = h.get("giv", 0.0) + given * dt  # what cars gave back
        dev_w = sum(max(0.0, w) for _sid, w in devices if w) - given
        if self.active and self.pv_limited:
            h["cut"] = True  # the panels were limited: this quarter says nothing about the forecast
        fine = h["f"][min(2, int((now - h["s"]) // 300))]
        per_min = h.setdefault("mm", [[0.0] * 5 for _ in range(15)])[min(14, int((now - h["s"]) // 60))]
        for k, v in enumerate((dt, grid_w * dt, battery_w * dt, solar_w * dt, dev_w * dt)):
            fine[k] += v
            per_min[k] += v
        # every control step, for the median per minute (short peaks of the fast meter do not pull it along)
        h.setdefault("smp", []).append((min(14, int((now - h["s"]) // 60)), dt, grid_w, battery_w, solar_w, dev_w))
        minute = int(now // 60)
        if h["m"] is not None and h["m"][0] != minute:
            self._close_minute(h)
        if h["m"] is None:
            h["m"] = [minute, 0.0, 0.0, 0.0]  # minute, t, grid, house
        h["m"][1] += dt
        h["m"][2] += grid_w * dt
        h["m"][3] += max(0.0, grid_w + solar_w - battery_w) * dt  # all use, devices included
        return devices

    def _ledger_step(self, now: float, dt: float, grid_w: float, battery_w: float, devices: dict[str, float | None]) -> None:
        """One control step in the day ledger, by the values the control uses (as the savings)."""
        local = dt_util.as_local(dt_util.utc_from_timestamp(now))
        day = local.date().isoformat()
        gap, self._ledger_gap = min(self._ledger_gap, 7 * 86400.0), 0.0
        self._book_gap(now - dt, gap)
        stored, self._stored_change = self._stored_change, 0.0
        # the energy of the day as each device is set to count it: its power (slow or fast meter) or its own counter
        src = self.battery_energy_source()
        self.ledger.use_counters = src == ENERGY_COUNTER
        led_bat = battery_w
        if src in (ENERGY_POWER, ENERGY_FAST):
            b = self.meter_value("battery", METER_ACCURATE if src == ENERGY_POWER else METER_FAST, now)
            led_bat = battery_w if b is None else b
        self.ledger.add(day, dt, grid_w, led_bat,
                        self.solar_w(), self.import_price, self.export_price,
                        self.export_price_nonet, self._ledger_devices(devices, dt),
                        curtailed=self.active and self.pv_limited, hour=local.hour, stored=stored)
        if src == ENERGY_COUNTER:
            self._book_battery_counters(day, local.hour, dt)
        else:
            self._bat_counters_prev = None

    def _book_gap(self, until: float, seconds: float) -> None:
        """Time that was not measured (``seconds`` up to ``until``), on the days and hours it was in."""
        t = until - seconds
        while until - t > 1e-3:
            local = dt_util.as_local(dt_util.utc_from_timestamp(t))
            # to the next full hour in real time: the hour that comes twice as the clock goes back gets both
            end = min(until, t + 3600 - local.minute * 60 - local.second - local.microsecond / 1e6)
            self.ledger.add(local.date().isoformat(), 0.0, 0.0, 0.0, None, None, None, None, hour=local.hour, gap_s=end - t)
            t = max(end, t + 1e-3)

    @staticmethod
    def _close_minute(h: dict) -> None:
        """A minute ended: keep the highest use (devices included) and the highest and lowest grid power (minute means)."""
        _m, t, grid, house = h["m"]
        h["m"] = None
        if t < 20:
            return
        grid, house = grid / t, house / t
        pk = h["pk"]
        h["pk"] = [house, grid, grid] if pk is None else [max(pk[0], house), max(pk[1], grid), min(pk[2], grid)]

    def _track_monitor_energy(self, now: float, h: dict) -> None:
        """Energy meters of measured devices: the reading at the start of the quarter and of the day."""
        day = None
        for m in self.monitors.values():
            e = self.monitor_energy(m)
            if e is None:
                continue
            if m.subentry_id not in h["e0"] and now - h["e0_t"] < 30:
                h["e0"][m.subentry_id] = e  # only at the very start: a later reading would miss part of the quarter
            day = day or dt_util.now().date().isoformat()
            if m.e_day != day or m.e_since is None or e < m.e_since - 1e-6:  # a new day, or the meter was reset
                m.e_since, m.e_since_t, m.e_day = e, now, day

    def _finish_quarter(self, h: dict) -> None:
        t = h["t"]
        if t < 60:
            return
        if h.get("m") is not None:
            self._close_minute(h)
        # per 5 minutes: [grid, house, solar, battery, devices] (W), None for a part that was not measured
        fine = []
        for ft, fg, fb, fs, fd in h.get("f") or []:
            if ft < 60:
                fine.append(None)
                continue
            g, b, so, dv = fg / ft, fb / ft, fs / ft, fd / ft
            fine.append([round(g), round(max(0.0, g + so - b - dv)), round(so), round(b), round(max(0.0, dv))])
        # per minute, the same (served apart: too much to send with every refresh of the plan)
        minutes = []
        for ft, fg, fb, fs, fd in h.get("mm") or []:
            if ft < 12:
                minutes.append(None)
                continue
            g, b, so, dv = fg / ft, fb / ft, fs / ft, fd / ft
            minutes.append([round(g), round(max(0.0, g + so - b - dv)), round(so), round(b), round(max(0.0, dv))])
        medians, readings = _minute_medians(h.get("smp") or [])
        loads = {k: round(v / t) for k, v in h["loads"].items() if v / t >= 1}
        # a measured device whose power meter missed part of the quarter: its energy meter tells what it used
        wall = time.time() - h.get("e0_t", time.time())
        for sid, e0 in (h.get("e0") or {}).items():
            m = self.monitors.get(sid)
            e1 = self.monitor_energy(m) if m is not None else None
            if e1 is None or e1 < e0 or wall < 60 or h["pw"].get(sid, 0.0) >= 0.9 * t:
                continue
            w = (e1 - e0) * 3_600_000 / wall
            if w >= 1:
                loads[sid] = round(w)
            else:
                loads.pop(sid, None)
        grid, bat, solar = h["grid"] / t, h["bat"] / t, h["solar"] / t
        given = h.get("giv", 0.0) / t  # from the cars
        soc = None
        if self.battery is not None:
            soc = self.battery.adapter.reading().soc
        # the house as the consumption forecast sees it: without the loads HomeEMS plans itself
        planned = set()
        if self.conf.get(CONF_HOUSE_EXCLUDE_PLANNED, True):
            planned = {*(k for k, c in self.chargers.items() if self._charger_off_house(c)), *self.appliances, *(k for k, fl in self.loads.items() if fl.daily)}
        fc_meas = max(0.0, grid + solar - bat + given - sum(w for k, w in loads.items() if k in planned))
        # the solar meter was out while there was sun: what the panels gave and the house used is not known, and says
        # nothing of the forecasts. An inverter that goes off at dusk, with the sun just up, did give nothing
        raw = self._solar_raw if self._solar_raw is not None and self._solar_raw.available else None
        blind = h.get("nosun", 0.0) > 0.1 * t and (raw is None or raw.mean_power(h["s"], h["s"] + 900) >= 50)
        expected = self.consumption.base_power_at(h["s"] + 450) if self.consumption.days else None
        sun_fc = None
        if raw is not None and self.conf.get(CONF_SOLAR_POWER) and not h.get("cut"):
            sun_fc = raw.mean_power(h["s"], h["s"] + 900)
            if not blind:
                day = dt_util.as_local(dt_util.utc_from_timestamp(h["s"])).date().isoformat()
                self.solar_learner.observe(day, h["s"], sun_fc, solar, t / 3600 if t < 900 else 0.25)
        if self.conf.get(CONF_SOLAR_POWER) and not blind:
            day = dt_util.as_local(dt_util.utc_from_timestamp(h["s"])).date().isoformat()
            hours = min(t, 900) / 3600
            self.solar_sources.measured(day, solar * hours / 1000, hours, bool(h.get("cut")))
        self.history.append({
            "s": h["s"], "e": h["s"] + 900, "ip": h["ip"], "ep": h["ep"], "grid": round(grid), "bat": round(bat),
            "solar": None if blind else round(solar), "loads": loads,
            "house": None if blind else round(max(0.0, grid + solar - bat + given - sum(loads.values()))),
            **({"giv": round(given)} if given >= 1 else {}),
            "soc": round(soc, 1) if soc is not None else None,
            # per charger with a car plugged in: the car's state of charge at the end of the quarter (for the session chart)
            "evsoc": {sid: round(ch.soc.soc, 1) for sid, ch in self.chargers.items() if ch.connected and ch.soc.soc is not None} or None,
            "fc": round(expected) if expected is not None else None, "fc_meas": None if blind else round(fc_meas),
            "sf": round(sun_fc) if sun_fc is not None else None,  # the solar forecast for it (without correction)
            # what was planned for this quarter: first (usually the day ahead) and just before it began
            "plan0": self._plan_first.get(int(h["s"])), "plan1": self._plan_last.get(int(h["s"])),
            "f": fine if any(x is not None for x in fine) else None,
            "mm": minutes if any(x is not None for x in minutes) else None,
            "mmd": medians if any(x is not None for x in medians) else None,  # the same as time-weighted medians
            "mmn": readings,  # readings of the grid meter per minute
            # the highest minute of all use (devices included), the highest and lowest minute of the grid
            "pk": [round(v) for v in h["pk"]] if h.get("pk") else None,
        })
        cutoff = h["s"] - 48 * 3600
        self.history = [x for x in self.history if x["s"] >= cutoff]
        # the next hours follow what the house uses right now (when learning found that this helps)
        self.consumption.observe(h["s"], h["s"] + 900, None if blind else fc_meas)

    # ------------------------------------------------------------- history
    async def async_refresh_history(self, quick: bool = False) -> None:
        """Daily: learned price pattern (current-price tariff) and the consumption profile. ``quick``: only the
        consumption of the last weeks with the configured weighting (right after a start, for a first plan)."""
        if tariff_type(self.conf) == TARIFF_CURRENT:
            self.price_profile = await price_profile(
                self.hass, self.conf.get(CONF_PRICE_ENTITY), int(_f(self.conf, CONF_PRICE_HISTORY_DAYS)))
        elif not quick and _f(self.conf, CONF_PRICE_PREDICT_H) > 0:
            await self._seed_price_history()
        tz_now = dt_util.now()
        self._history_day = tz_now.date().isoformat()  # once a day, also when there is nothing to read
        if not quick:
            await self._battery_counter_stats(tz_now)
            await self._fill_battery_counter_hours(30)
        days = int(_f(self.conf, CONF_HISTORY_DAYS)) + 7 if quick else max(int(_f(self.conf, CONF_HISTORY_DAYS)), LEARN_HISTORY_DAYS)
        end = dt_util.start_of_local_day(tz_now)
        start = end - timedelta(days=days)
        add: list[str] = []
        sub: list[str] = []
        if self.conf.get(CONF_HOUSE_SOURCE) == HOUSE_SENSOR and self.conf.get(CONF_HOUSE_ENTITY):
            add.append(self.conf[CONF_HOUSE_ENTITY])
        else:
            if self.conf.get(CONF_GRID_POWER):
                (sub if self.conf.get(CONF_GRID_POWER_INVERT) else add).append(self.conf[CONF_GRID_POWER])
            if self.conf.get(CONF_SOLAR_POWER):
                add.append(self.conf[CONF_SOLAR_POWER])
            for bc in self._battery_confs():
                for ent, sign in battery_power_terms(bc):
                    (sub if sign > 0 else add).append(ent)  # charging is not house load
        if self.conf.get(CONF_HOUSE_EXCLUDE_PLANNED, True):
            sub += [c.conf[CONF_CHARGER_POWER] for c in self.chargers.values()
                    if c.conf.get(CONF_CHARGER_POWER) and self._charger_off_house(c)]
            add += [c.conf[CONF_V2X_POWER] for c in self.chargers.values() if c.v2x is not None and c.conf.get(CONF_V2X_POWER)]
            sub += [a.conf[CONF_POWER_ENTITY] for a in self.appliances.values() if a.conf.get(CONF_POWER_ENTITY)]
            # daily switched loads are planned on their own; thermal loads stay in the house profile
            sub += [fl.conf[CONF_POWER_ENTITY] for fl in self.loads.values() if fl.daily and fl.conf.get(CONF_POWER_ENTITY)]
        if not add:
            return
        # measured-only devices with their own history: learned apart when that forecasts better
        apart = {m.subentry_id: m.conf[CONF_POWER_ENTITY] for m in self.monitors.values()
                 if m.learn_separately and m.conf.get(CONF_POWER_ENTITY)}
        stats = await hourly_means(self.hass, list({*add, *sub, *apart.values()}), start, end)
        # with an energy meter: its hourly energy is the most reliable measure of what the device used
        meters = {m.subentry_id: m.energy_entity for m in self.monitors.values() if m.subentry_id in apart and m.energy_entity}
        energy = await hourly_energy(self.hass, list(meters.values()), start, end) if meters else {}
        required = add[0] if self.conf.get(CONF_HOUSE_SOURCE) == HOUSE_SENSOR else self.conf.get(CONF_GRID_POWER) or add[0]
        rows = house_rows(required, add, sub, stats)
        parts = {}
        for sid, ent in apart.items():
            kwh = energy.get(meters.get(sid) or "", {})
            if kwh:
                parts[sid] = sorted((ts, v * 1000) for ts, v in kwh.items())  # kWh in an hour = mean kW
            elif stats.get(ent):
                parts[sid] = sorted(stats[ent].items())
        if not rows and required and self.consumption.days:
            # nothing read while there was history before (the recorder busy or not ready): keep what we had, and try
            # again with the next plan
            _LOGGER.warning("No history read for the consumption forecast; trying again later")
            self._history_day, self._history_retry_t = None, time.time() + HISTORY_RETRY_S
            if quick:
                self._apply_consumption()
            return
        self.consumption.load_history(rows, parts)
        self._history_day = end.date().isoformat()
        if quick:
            self._apply_consumption()  # what was learned before, if anything; else the options
            return
        _LOGGER.debug("Loaded %s hourly history rows for the consumption forecast", len(rows))
        # learn from the configured starting point, so every day starts from the same place
        self.consumption.apply(self._configured_consumption())
        self._cons_learned = await self.hass.async_add_executor_job(self.consumption.learn)
        if self._cons_learned:
            _LOGGER.debug("Consumption forecast learned: %s", self._cons_learned[1])
        self._apply_consumption()
        await self.extras.async_learn_weather()

    @staticmethod
    def _add_plug_energy(bat: BatteryRuntime, power_w: float, dt: float, ac_w: float | None,
                         ac_kwh: float | None) -> None:
        """The plug's energy into and out of the battery: its meter (split by the battery's direction), or its power
        added up when there is no meter, or when the meter does not count that direction (many count only one way)."""
        direction = 0 if power_w > 50 else 1 if power_w < -50 else None
        d_meter = None
        if ac_kwh is not None:
            if bat._plug_meter is not None and 0 <= ac_kwh - bat._plug_meter < 1:
                d_meter = ac_kwh - bat._plug_meter
            bat._plug_meter = ac_kwh
        if direction is None:
            return
        d_pow = abs(ac_w) * dt / 3_600_000 if ac_w is not None else None
        k = bat._plug_dir
        if d_meter is not None:
            k[direction] += d_meter
        if d_pow is not None:
            k[2 + direction] += d_pow
        # the meter counts this direction when it rose with the power (judged once some energy went through; until
        # then the power counts)
        meter_ok = d_meter is not None and (d_pow is None or (
            k[2 + direction] >= 0.2 and 0.6 * k[2 + direction] <= k[direction] <= 1.4 * k[2 + direction]))
        step = d_meter if meter_ok else d_pow
        if step is not None:
            bat.plug_io[direction] += step

    @staticmethod
    def _has_plug(bat: BatteryRuntime) -> bool:
        """A smart plug in front of the battery that measures both ways: then only the plug measures the battery's
        energy. A plug found not to see the power going back out is not used: the battery is measured on its own."""
        return bool(bat.conf.get(CONF_AC_POWER) or bat.conf.get(CONF_AC_ENERGY)) and bat.plug_check.status != "one_way"

    def _check_plug(self, bat: BatteryRuntime, battery_w: float | None, plug_w: float | None, dt: float) -> None:
        """Whether the plug sees the power going back out; when that verdict changes the source of the measurements
        changes, and what was learned with the other source is forgotten (never two sources mixed)."""
        before = self._has_plug(bat)
        if not bat.plug_check.observe(battery_w, plug_w, dt) or self._has_plug(bat) == before:
            return
        if bat.plug_check.status == "one_way":
            msg = ("The smart plug in front of the battery shows no negative power while the battery discharges: it "
                   "cannot measure what comes out. HomeEMS no longer uses it and measures with the battery itself.")
            _LOGGER.warning("%s", msg)
        else:
            msg = "The smart plug in front of the battery now measures both ways: HomeEMS uses it again."
            _LOGGER.info("%s", msg)
        bat.last_message = msg
        self.hass.bus.async_fire(f"{DOMAIN}_event", {"type": "battery_plug_check", "status": bat.plug_check.status,
                                                     "message": msg})
        if bat.test is not None and bat.test.active and bat.test.source == "plug":
            bat.test.stop()  # what it measured with the plug does not count: it ends without a result
        bat.energy.forget(time.time())
        bat.roundtrip.forget()
        self.request_replan()
        self._schedule_save()
        self._notify()

    @staticmethod
    def _energy_choice(conf: dict, has_counter: bool, has_fast: bool = False) -> str:
        """How a device's energy is counted: as set, the automatic choice being its own counter when it has one; a
        choice whose meter is not there (any more) falls back to its power."""
        src = conf.get(CONF_ENERGY_SOURCE) or ENERGY_AUTO
        if src == ENERGY_AUTO:
            return ENERGY_COUNTER if has_counter else ENERGY_POWER
        if (src == ENERGY_COUNTER and not has_counter) or (src == ENERGY_FAST and not has_fast):
            return ENERGY_POWER
        return src

    def battery_energy_source(self) -> str | None:
        bat = self.battery
        if bat is None:
            return None
        counters = bool(bat.conf.get(CONF_BAT_CHARGE_ENERGY) and bat.conf.get(CONF_BAT_DISCHARGE_ENERGY)) \
            and not self._has_plug(bat)
        return self._energy_choice(bat.conf, counters, bool(bat.conf.get(CONF_BATTERY_FAST_POWER)))

    def _device_counter(self, sid: str) -> tuple[str, float | None] | None:
        """A device counted with its own kWh counter: (its source, its reading now); None when counted by power."""
        if sid in self.chargers:
            ch = self.chargers[sid]
            if self._energy_choice(ch.conf, bool(ch.conf.get(CONF_CHARGER_ENERGY))) == ENERGY_COUNTER:
                return ENERGY_COUNTER, ch.adapter.energy_kwh()
            return None
        dev = self.appliances.get(sid) or self.loads.get(sid) or self.monitors.get(sid)
        if dev is None:
            return None
        entity = dev.conf.get(CONF_ENERGY_ENTITY)
        if self._energy_choice(dev.conf, bool(entity)) != ENERGY_COUNTER:
            return None
        return ENERGY_COUNTER, read(self.hass, entity, "energy")

    def _ledger_devices(self, devices: dict[str, float | None], dt: float) -> dict[str, float | None]:
        """The devices' power for the day ledger: a device counted with its own kWh counter gets what the counter
        went up in this step (as a mean power over it); its power only while the counter cannot be read."""
        out = dict(devices)
        for sid in list(out):
            found = self._device_counter(sid)
            if found is None:
                self._dev_counters.pop(sid, None)
                continue
            kwh = found[1]
            prev = self._dev_counters.get(sid)
            if kwh is None:
                self._dev_counters.pop(sid, None)
                continue  # unreadable now: its power meanwhile
            now = time.time()
            if prev is None or kwh != prev[0]:
                self._dev_counters[sid] = (kwh, now)
            if prev is None or dt <= 0:
                out[sid] = 0.0  # the first reading: the baseline
                continue
            delta = kwh - prev[0]
            # a counter may report once an hour, or after a drop-out: as much as 30 kW gives since it last changed
            most = max(5.0, 30.0 * min(now - prev[1], 86400.0) / 3600)
            out[sid] = delta * 3_600_000 / dt if 0 <= delta < most else 0.0  # a reset or a jump: nothing this step
        return out

    def _book_battery_counters(self, day: str, hour: int, dt: float) -> None:
        """The battery's energy in and out of the report from its own kWh counters (its own measurement), where
        both are readable: the power summed per step misses samples and reads the AC side with its own offset."""
        bat = self.battery
        if bat is None or self._has_plug(bat):
            self._bat_counters_prev = None
            return
        kin, kout = self._battery_counters(bat)
        prev, self._bat_counters_prev = self._bat_counters_prev, (
            (kin, kout) if kin is not None and kout is not None else None)
        if prev is None or self._bat_counters_prev is None:
            return
        din, dout = kin - prev[0], kout - prev[1]
        # a counter that went back (a reset) or jumped implausibly says nothing about this step
        if not (0 <= din < 5 and 0 <= dout < 5):
            return
        self.ledger.add_battery_counters(day, hour, dt, din, dout)

    def _battery_counters(self, bat: BatteryRuntime) -> tuple[float | None, float | None]:
        """The battery's own counters of energy charged and discharged (kWh), when it has them."""
        c, d = bat.conf.get(CONF_BAT_CHARGE_ENERGY), bat.conf.get(CONF_BAT_DISCHARGE_ENERGY)
        return (read(self.hass, c, "energy") if c else None), (read(self.hass, d, "energy") if d else None)

    async def _fill_battery_counter_hours(self, days: int = 1) -> None:
        """The battery's own energy counters per hour from the recorder's statistics, into the day ledger: a day
        then counts what the battery measured itself (also the hours before HomeEMS read them live), not its power
        summed up on the AC side. ``days``: the days before today too."""
        now = dt_util.now()
        for day, (kin, kout) in (await self._counter_hours(dt_util.start_of_local_day(now) - timedelta(days=days), now)).items():
            self.ledger.set_counter_hours(day, kin, kout)
            self._counter_hour = now.hour

    async def _counter_hours(self, start: datetime, end: datetime) -> dict[str, tuple[dict[int, float], dict[int, float]]]:
        """The battery's own counters from the recorder's statistics: per local day kWh in and kWh out per hour. Only
        the hours both know: the statistics of one may come later. Nothing when its energy is not counted by them."""
        bat = self.battery
        if bat is None or self.battery_energy_source() != ENERGY_COUNTER:
            return {}
        ids = [bat.conf[CONF_BAT_CHARGE_ENERGY], bat.conf[CONF_BAT_DISCHARGE_ENERGY]]
        stats = await hourly_energy(self.hass, ids, start, end)
        per: dict[str, tuple[dict[int, float], dict[int, float]]] = {}
        for i, ent in enumerate(ids):
            for ts, kwh in (stats.get(ent) or {}).items():
                t = dt_util.as_local(dt_util.utc_from_timestamp(ts))
                hours = per.setdefault(t.date().isoformat(), ({}, {}))[i]
                hours[t.hour] = hours.get(t.hour, 0.0) + kwh  # the hour that comes twice when the clock goes back
        return {day: ({h: v for h, v in kin.items() if h in kout}, {h: v for h, v in kout.items() if h in kin})
                for day, (kin, kout) in per.items() if set(kin) & set(kout)}

    async def _battery_counter_stats(self, tz_now: datetime, days: int = 30) -> None:
        """Daily: energy charged and discharged by the battery's own counters over the last days, and the round
        trip that follows (discharged against charged, corrected for the change of the state of charge). Both over the
        same time: as far back as the counters and the state of charge are known."""
        bat = self.battery
        if bat is None:
            return
        c, d = bat.conf.get(CONF_BAT_CHARGE_ENERGY), bat.conf.get(CONF_BAT_DISCHARGE_ENERGY)
        if not c or not d or self._has_plug(bat):  # with a plug, only the plug measures
            bat.counter_stats = None
            return
        end = dt_util.start_of_local_day(tz_now)
        start = end - timedelta(days=days)
        if bat.energy.reset_at:
            start = max(start, datetime.fromtimestamp(bat.energy.reset_at, tz_now.tzinfo))
        stats = await hourly_energy(self.hass, [c, d], start, end)
        hours_in, hours_out = stats.get(c) or {}, stats.get(d) or {}
        e_in, e_out, seconds = sum(hours_in.values()), sum(hours_out.values()), (end - start).total_seconds()
        soc_id = bat.conf.get(CONF_SOC_ENTITY)
        cap = bat.adapter.reading().capacity_kwh or _f(bat.conf, CONF_CAPACITY_KWH)
        soc: list[tuple[float, float]] = []
        if soc_id and cap:
            # its hourly statistics go back as far as those of the counters (a mean counts for the middle of its hour);
            # without them its states, which the recorder keeps for only some days
            means = (await hourly_means(self.hass, [soc_id], start, end)).get(soc_id) or {}
            states = [(ts + 1800, v) for ts, v in sorted(means.items())] or [
                (t, v) for t, v in (await state_series(self.hass, [soc_id], start, end)).get(soc_id) or [] if v is not None]
            # no further back (or on) than both counters go: one added or replaced last week says nothing before that
            if hours_in and hours_out:
                first, last = max(min(hours_in), min(hours_out)), min(max(hours_in), max(hours_out)) + 3600
                held = [v for t, v in states if t <= first][-1:] if not means else []  # a state counts until the next
                soc = [(first, v) for v in held] + [(t, v) for t, v in states if first < t <= last]
        known = len(soc) >= 2 and soc[-1][0] - soc[0][0] >= COUNTER_STATS_MIN_S
        if known:
            t0, t1 = soc[0][0], soc[-1][0]
            e_in, e_out = (sum(kwh * max(0.0, min(ts + 3600, t1) - max(ts, t0)) / 3600 for ts, kwh in hours.items())
                           for hours in (hours_in, hours_out))
            seconds = t1 - t0
        out = {"days": round(seconds / 86400, 1), "in_kwh": round(e_in, 2), "out_kwh": round(e_out, 2)}
        if known and e_in >= 5 and e_out > 0:
            stored = (soc[-1][1] - soc[0][1]) / 100 * cap  # still in the battery at the end, compared with the start
            if e_in - stored > 0:
                out["roundtrip"] = round(min(1.0, e_out / (e_in - stored)), 4)
                out["stored_kwh"] = round(stored, 2)
        bat.counter_stats = out

    def _configured_consumption(self) -> ConsumptionSettings:
        return ConsumptionSettings(
            window_days=int(_f(self.conf, CONF_HISTORY_DAYS)), group="weekday",
            group_weight=_f(self.conf, CONF_WEEKDAY_WEIGHT), recent_weight=_f(self.conf, CONF_RECENT_WEIGHT),
        )

    def _apply_consumption(self) -> None:
        """Learned weighting when self-tuning is on and there is enough history, else the options."""
        learned = self._cons_learned[0] if self._cons_learned and self.self_tuning else None
        self.consumption.apply(learned or self._configured_consumption())

    def _reserve_quantile(self, now: float) -> float | None:
        """Share of blocks the planning reserve should cover, from the coming day's prices."""
        if self.battery is None or self.tariff is None:
            return None
        prices = [imp for _b0, _b1, imp, _exp in self.tariff.blocks(now, min(now + 24 * 3600, self.tariff.known_end(now)))]
        return reserve_quantile(prices, self.battery_roundtrip(), self.battery_wear()[0])

    def consumption_check(self, hours: float = 24.0) -> dict | None:
        """How well the expectation matched what the house really used, over the last ``hours``."""
        now = time.time()
        rows = [h for h in self.history if h.get("fc") is not None and h.get("fc_meas") is not None
                and h["s"] >= now - hours * 3600]
        if len(rows) < 8:
            return None
        exp = sum(h["fc"] for h in rows) / 4000
        meas = sum(h["fc_meas"] for h in rows) / 4000
        hourly: dict[int, list[float]] = {}
        for h in rows:
            hourly.setdefault(int(h["s"] // 3600), []).append(h["fc"] - h["fc_meas"])
        mae = sum(abs(sum(v) / len(v)) for v in hourly.values()) / len(hourly)
        return {"hours": round(len(rows) / 4, 1), "expected_kwh": round(exp, 2), "measured_kwh": round(meas, 2),
                "diff_pct": round((exp - meas) / meas * 100) if meas > 0.05 else None, "hourly_mae_w": round(mae)}
