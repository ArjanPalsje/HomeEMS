"""What is known about the battery: buffer after a sale, learned efficiency, wear and budget."""

from __future__ import annotations

import logging
import time

from ..adapters import read
from ..const import (
    CONF_BAT_CHARGE_ENERGY, CONF_BAT_DISCHARGE_ENERGY, CONF_CAPACITY_KWH, CONF_AC_ENERGY, CONF_AC_POWER,
    CONF_BATTERY_POWER, CONF_SOC_ENTITY, CONF_WEAR_COST, CONF_BATTERY_PRICE, CONF_BATTERY_CYCLES, DOMAIN,
    CONF_ROUNDTRIP_EFF, EFF_MODE_INTERNET, EFF_MODE_MANUAL, check_roundtrip_table, CONF_SETPOINT_ENTITY,
    roundtrip_setting,
)
from ..core.battery_control import BatteryDecision
from ..core.timeline import interp_curve
from ..core.battery_models import find_model
from .common import BatteryRuntime, _f, _r0, _r3

_LOGGER = logging.getLogger(__name__)

HOLE_S = 15.0  # a run measured for its energy per percent is dropped when more than this was not measured


class BatteryFactsPart:
    """What is known about the battery: buffer after a sale, learned efficiency, wear and budget. A part of :class:`..runtime.HomeEMSRuntime`."""

    def _track_sale(self, bat: BatteryRuntime, r, decision: BatteryDecision, setpoint: float, grid_w: float) -> None:
        """Remember a sale until the battery is clearly recharged above the buffer. A sale is what really goes to the
        grid from it: the sun may use up the limit already, or the house all it gives."""
        reserve = self.trade_buffer(time.time())[0]
        if decision.reason == "plan_export" and setpoint < -100 and grid_w < -100:
            bat.sold = True
        elif bat.sold and r.soc is not None and r.soc >= reserve + 0.5 * (r.max_soc - reserve):
            bat.sold = False

    def house_until_recharge(self, now: float) -> tuple[float, float | None]:
        """(kWh the battery is planned to give the house, start of the next recharge) from now on."""
        plan = self.plan.battery if self.plan and self.plan.battery and self.plan.battery.valid else None
        if plan is None:
            return self.consumption.energy_kwh(now, now + 12 * 3600), None
        total = 0.0
        for d in plan.dispatch:
            if d.end <= now:
                continue
            if d.battery_w > 25 and d.action in ("charge_grid", "charge_solar"):
                return total, d.start
            if d.battery_w < 0:
                part = (d.end - max(now, d.start)) / 3600
                house_w = -d.battery_w - max(0.0, -d.grid_w)  # the part that is not sold
                total += max(0.0, house_w) * part / 1000
        return total, None

    def usage_trend(self, now: float) -> float:
        """Measured house use of the last 3 h divided by the forecast for the same time (1.0 = as expected)."""
        if self.consumption.days == 0:
            return 1.0
        recent = [h for h in self.history if h.get("house") is not None and h["s"] >= now - 3 * 3600]
        if len(recent) < 6:
            return 1.0
        actual = sum(h["house"] for h in recent)
        expected = sum(self.consumption.mean_power(h["s"], h["e"]) for h in recent)
        return actual / expected if expected > 50 * len(recent) else 1.0

    def trade_buffer(self, now: float) -> tuple[float, float, float]:
        """(buffer state of charge %, extra kWh from the usage trend, trend factor), cached for a minute."""
        bat = self.battery
        if bat is None:
            return 0.0, 0.0, 1.0
        if bat.buffer is not None and now - bat.buffer[0] < 60:
            return bat.buffer[1:]
        r = bat.adapter.reading()
        base = max(bat.trade_reserve, r.min_soc)
        trend = self.usage_trend(now)
        extra = 0.0
        cap = r.capacity_kwh or 0.0
        if trend > 1.05 and cap > 0:
            _, until = self.house_until_recharge(now)
            end = until if until and until > now + 3600 else now + 12 * 3600
            extra = (min(trend, 1.6) - 1) * self.consumption.energy_kwh(now, end)
            extra = min(extra, 0.5 * cap)
        reserve = min(r.max_soc, base + (extra / cap * 100 if cap else 0.0))
        bat.buffer = (now, reserve, extra, trend)
        return reserve, extra, trend

    def battery_budget(self, now: float) -> dict | None:
        """How the stored energy is divided: house until the next recharge, buffer, tradable."""
        bat = self.battery
        if bat is None:
            return None
        r = bat.adapter.reading()
        cap = r.capacity_kwh or 0.0
        if not cap or r.soc is None:
            return None
        reserve_soc, extra, trend = self.trade_buffer(now)
        house, recharge = self.house_until_recharge(now)
        usable = cap * max(0.0, r.max_soc - r.min_soc) / 100
        buffer = min(cap * max(0.0, reserve_soc - r.min_soc) / 100, usable)
        house = min(house, usable - buffer)
        stored = cap * max(0.0, r.soc - r.min_soc) / 100
        return {
            "capacity_kwh": cap, "soc": r.soc, "min_soc": r.min_soc, "max_soc": r.max_soc,
            "house_kwh": house, "buffer_kwh": buffer, "extra_kwh": extra, "trend": trend,
            "trade_room_kwh": max(0.0, usable - house - buffer),
            "trade_kwh": max(0.0, stored - house - buffer),
            "stored_kwh": stored, "recharge": recharge, "sold": bat.sold, "reserve_soc": reserve_soc,
        }

    def _learn_battery(self, now: float, bat: BatteryRuntime, r, setpoint: float, grid_w: float, decision) -> None:
        """Self-tuning: identify the battery -> grid loop and the real efficiencies."""
        dt = now - bat.last_t if bat.last_t else 0.0
        bat.last_t = now
        bat.sign_check.observe(r.soc, r.power_w, dt)
        bat.hole_s = bat.hole_s + dt if r.power_w is None or r.soc is None or dt >= 10 else 0.0
        if bat.hole_s > HOLE_S:
            bat.energy.restart()  # the charge went on meanwhile: the run would come out with too little energy
        if r.power_w is None or dt >= 10:
            if self._has_plug(bat):
                # the plug's energy is added up by the battery's direction: nothing is now, whatever goes through it
                ac_w = read(self.hass, bat.conf.get(CONF_AC_POWER), "power") if bat.conf.get(CONF_AC_POWER) else None
                bat.roundtrip.missed((bat.seen_w if ac_w is None else abs(ac_w)) * dt / 3_600_000,
                                     r.capacity_kwh or _f(bat.conf, CONF_CAPACITY_KWH))
        else:
            bat.seen_w = abs(r.power_w)
            bat.power_io[0 if r.power_w > 0 else 1] += abs(r.power_w) * dt / 3_600_000
            ac_w = read(self.hass, bat.conf.get(CONF_AC_POWER), "power") if bat.conf.get(CONF_AC_POWER) else None
            ac_kwh = read(self.hass, bat.conf.get(CONF_AC_ENERGY), "energy") if bat.conf.get(CONF_AC_ENERGY) else None
            if bat.conf.get(CONF_AC_POWER):
                self._check_plug(bat, r.power_w, ac_w, dt)
            cap = r.capacity_kwh or _f(bat.conf, CONF_CAPACITY_KWH)
            if self._has_plug(bat):
                # a smart plug in front of the battery: only the plug measures the energy (the battery's own power
                # still says whether it charges or discharges); without a reading from it, no run is measured
                if ac_w is None and ac_kwh is None:
                    bat.energy.restart()
                    bat.roundtrip.observe(r.soc, cap, None, None, "plug")
                    bat.roundtrip.missed(abs(r.power_w) * dt / 3_600_000, cap)
                else:
                    bat.energy.observe(r.soc, r.power_w, dt, ac_w, ac_kwh)
                    self._add_plug_energy(bat, r.power_w, dt, ac_w, ac_kwh)
                    bat.roundtrip.observe(r.soc, cap, bat.plug_io[0], bat.plug_io[1], "plug")
            else:
                in_kwh, out_kwh = self._battery_counters(bat)
                bat.energy.observe(r.soc, r.power_w, dt, None, None, in_kwh, out_kwh)
                if in_kwh is not None and out_kwh is not None:
                    bat.roundtrip.observe(r.soc, cap, in_kwh, out_kwh, "counter")
        tuner = bat.tuner
        if tuner is None:
            return
        if not self.active or decision.kind == "off":
            tuner.reset_signal()  # the setpoint is not ours: nothing to learn from
            return
        was = tuner.last_action
        # where each sample comes from: what was really written (None: nothing this step), whether a write failed,
        # whether the grid meter is fresh, and the moments the grid and battery readings describe (house = grid −
        # battery only when they describe the same moment)
        wrote = bat.last_write
        status = getattr(wrote, "status", None)
        grid_buf = self.grid_fast if self.grid_fast is not None and self.grid_fast.fresh(now) else self.grid_accurate
        g_last = grid_buf.last()
        chan = bat.adapter.channel
        b_buf = (chan.fast if chan is not None and chan.fast is not None and chan.fast.fresh(now)
                 else chan.accurate if chan is not None else None)
        b_last = b_buf.last() if b_buf is not None else None
        changed = tuner.observe(now, setpoint, grid_w, in_control=decision.kind == "pi", saturated=bat.pi.saturated,
                                # the house = grid − battery only holds with a battery meter as fast as the grid's
                                battery_w=r.power_w if chan is not None else None,
                                fast_step=bat.fast_step_w > 0,
                                sent_w=getattr(wrote, "written", setpoint) if wrote else None,
                                write_failed=status in ("failed", "partial"),
                                measurement_ok=self.grid_channel.fresh(now),
                                grid_t=None if g_last is None else g_last.t - grid_buf.delay,
                                battery_t=None if b_last is None else b_last.t - b_buf.delay)
        bat.last_write = None
        if changed:
            self._apply_gains()  # the guard's damping applies whether gains are learned or not
            if tuner.last_action != was or tuner.last_action in ("fast_step_off", "gains_lowered"):
                _LOGGER.warning("Battery control was swinging: %s (kp %.3f, ki %.3f, fast step %s)", tuner.last_action,
                                bat.pi.config.kp, bat.pi.config.ki, "on" if bat.pi.config.fast_step_w else "off")
                self.hass.bus.async_fire(f"{DOMAIN}_event", {"type": "control_stabilised", "action": tuner.last_action})
                self._schedule_save()

    def _apply_gains(self) -> None:
        bat = self.battery
        if bat is None or bat.tuner is None:
            return
        bat.tuner.learning = self.self_tuning
        g = bat.tuner.applied()  # learned or configured, always within the damping the guard set
        # re-anchored on what the battery does: a new gain must not make a jump of its own
        if (bat.pi.config.kp, bat.pi.config.ki, bat.pi.config.settle_s) != (g.kp, g.ki, g.settle_s):
            r = bat.adapter.reading()
            done = r.power_w if r.power_w is not None and getattr(r, "power_measured", True) else None
            bat.pi.set_gains(g.kp, g.ki, g.settle_s, output_w=done)
        # the oscillation guard may have turned the fast step off (or on trial): also without learning
        bat.pi.config.fast_step_w = bat.tuner.fast_threshold(bat.fast_step_w)

    def battery_model(self) -> dict | None:
        """The battery's entry in the list of published round trips, by its device's manufacturer and model."""
        bat = self.battery
        if bat is None:
            return None
        if self._bat_model is None:
            from homeassistant.helpers import device_registry as dr, entity_registry as er

            text = ""
            ents, devs = er.async_get(self.hass), dr.async_get(self.hass)
            for key in (CONF_SETPOINT_ENTITY, CONF_SOC_ENTITY, CONF_BATTERY_POWER):
                ent = ents.async_get(bat.conf.get(key) or "")
                dev = devs.async_get(ent.device_id) if ent and ent.device_id else None
                if dev is not None:
                    text = " ".join(str(v) for v in (dev.manufacturer, dev.model, dev.model_id, dev.name) if v)
                    break
            self._bat_model = (find_model(text), text)
        return self._bat_model[0]

    def _rt_curve_parts(self) -> tuple[list[tuple[float, float]], list[float] | None, str, float]:
        """(round trip against power, range where it was measured, where it comes from, level factor).

        The mode chooses the base: ``internet`` (the published curve for this battery, else the setting),
        ``roundtrip`` (the round-trip test) or ``curve`` (the charge and discharge test); a test not done yet falls
        back to the published curve. With learning on, everyday use adjusts the level: the round trip over whole
        cycles by one energy meter (the smart plug, else the battery itself), else the charge and discharge runs."""
        bat = self.battery
        assert bat is not None
        r = self._battery_nominal()
        top = max(r.max_charge_w or 0.0, r.max_discharge_w or 0.0)
        model = self.battery_model()
        if model and model.get("points"):
            # of several batteries: they share the power, so each works at its part of it
            f = top / self.fleet.members[0].adapter.reading().max_charge_w if self.fleet is not None and top > 0 \
                and self.fleet.members[0].adapter.reading().max_charge_w > 0 else 1.0
            curve, src = [(float(w) * f, float(v)) for w, v in model["points"]], "internet"
        else:
            curve, src = [(top, _f(roundtrip_setting(bat.conf), CONF_ROUNDTRIP_EFF))], "setting"
        seen = None
        table = self.battery_table() if bat.eff_mode == EFF_MODE_MANUAL else None
        if table:
            return table, None, EFF_MODE_MANUAL, 1.0  # the user's own numbers, as entered: learning leaves them
        res = bat.test_results.get(bat.eff_mode) if bat.eff_mode not in (EFF_MODE_INTERNET, EFF_MODE_MANUAL) else None
        if res and res.get("points"):
            curve, src = [(float(w), float(v)) for w, v in res["points"]], bat.eff_mode
            seen = [curve[0][0], curve[-1][0]]
        k = 1.0
        rt = self.battery_learned_roundtrip() if bat.eff_learning else None
        if rt is not None:
            ref = (seen[0] + seen[1]) / 2 if seen else (top / 2 or curve[-1][0])
            now = interp_curve(curve, ref)
            if now > 0:
                k = rt / now
                curve = [(w, v * k) for w, v in curve]
        return curve, seen, src, k

    def battery_table(self) -> list[tuple[float, float]] | None:
        """The round trip per power the user entered on the dashboard (None: none)."""
        bat = self.battery
        return [(float(w), float(v)) for w, v in bat.eff_table] if bat and bat.eff_table else None

    def set_battery_table(self, points) -> None:
        """Store the user's own round trip per power ([(W, %), ...]) and use it; an empty table goes back to the
        published curve. ValueError when a row is wrong."""
        bat = self.battery
        if bat is None:
            raise ValueError("no battery")
        table = check_roundtrip_table(points)
        bat.eff_table = table
        if table:
            bat.eff_mode = EFF_MODE_MANUAL
        elif bat.eff_mode == EFF_MODE_MANUAL:
            bat.eff_mode = EFF_MODE_INTERNET
        self.request_replan()
        self._schedule_save()
        self._notify()

    def battery_learned_roundtrip(self) -> float | None:
        """The round trip everyday use measured: over whole cycles by the energy meter, else from the charge and
        discharge runs (energy out against in per percent: the capacity drops out); None before enough was seen."""
        bat = self.battery
        if bat is None:
            return None
        rt = self.battery_measured_roundtrip()
        en = bat.energy
        if rt is None and en.charge_runs >= 3 and en.discharge_runs >= 3 and en.charge_kwh_per_pct and en.discharge_kwh_per_pct:
            rt = en.discharge_kwh_per_pct / en.charge_kwh_per_pct
        return min(1.0, max(0.3, rt)) if rt is not None else None

    def battery_rt_curve(self) -> tuple[list[tuple[float, float]], list[float] | None]:
        """The round trip against power (charged and given back at that power), and the range of power where it
        was measured (None: published or set)."""
        curve, seen, _src, _k = self._rt_curve_parts()
        return [(w, min(1.0, max(0.3, v))) for w, v in curve], seen

    def battery_eff_curves(self) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
        """The (charge, discharge) efficiency against AC power as the plan uses it: the round trip at that power,
        split evenly."""
        curve = self._rt_curve_parts()[0]
        half = [(w, min(1.0, max(0.3, v)) ** 0.5) for w, v in curve]
        return half, list(half)

    def battery_wear(self) -> tuple[float, str]:
        """What a kWh into or out of the battery costs in lifetime (currency per kWh), and where that comes from:
        ``price`` (what it cost, over its cycles: a cycle is the capacity in and out again) or ``setting``."""
        bat = self.battery
        if bat is None:
            return 0.0, "setting"
        if self.fleet is not None:
            return self.fleet.wear()
        price, cycles = _f(bat.conf, CONF_BATTERY_PRICE), _f(bat.conf, CONF_BATTERY_CYCLES)
        cap = bat.adapter.reading().capacity_kwh or _f(bat.conf, CONF_CAPACITY_KWH)
        if price > 0 and cycles > 0 and cap:
            return price / (2 * cycles * cap), "price"
        return _f(bat.conf, CONF_WEAR_COST), "setting"

    def battery_measured_roundtrip(self) -> float | None:
        """The round trip measured with energy meters: the smart plug, else the battery's own counters (live cycles,
        else their last days); None without such meters, or before a whole cycle was measured."""
        bat = self.battery
        if bat is None:
            return None
        lr = bat.roundtrip
        if lr.roundtrip is not None and lr.source == ("plug" if self._has_plug(bat) else "counter"):
            return lr.roundtrip
        cs = bat.counter_stats
        if not self._has_plug(bat) and cs and cs.get("roundtrip") is not None:
            return float(cs["roundtrip"])
        return None

    def battery_proven_roundtrip(self) -> float | None:
        """The measured round trip once enough energy went through to hold it against the settings: the battery's
        counters over the last weeks, else at least three whole cycles."""
        bat = self.battery
        if bat is None:
            return None
        cs, cap = bat.counter_stats, bat.adapter.reading().capacity_kwh or 0.0
        if not self._has_plug(bat) and cs and cs.get("roundtrip") is not None and cap \
                and float(cs.get("in_kwh") or 0.0) >= 3 * cap:
            return float(cs["roundtrip"])
        return self.battery_measured_roundtrip() if bat.roundtrip.cycles >= 3 else None

    def battery_roundtrip(self, discharge_w: float | None = None) -> float:
        """Share of a kWh taken from the grid that comes back out: charged at full power (as the plan does when it
        charges from the grid), given back at ``discharge_w``; by default at what the house uses now."""
        bat = self.battery
        assert bat is not None
        r = self._battery_nominal()
        cc, dc = self.battery_eff_curves()
        if discharge_w is None:
            discharge_w = self.consumption.base_power_at(time.time()) if self.consumption.days else 0.0
            discharge_w = discharge_w or (r.max_discharge_w or 0.0) / 2
        if r.max_discharge_w:
            discharge_w = min(discharge_w, r.max_discharge_w)
        return interp_curve(cc, r.max_charge_w or cc[-1][0]) * interp_curve(dc, max(1.0, discharge_w))

    def battery_efficiency_info(self) -> dict | None:
        """The efficiency curves for the dashboard: charge, discharge and round trip against power."""
        bat = self.battery
        if bat is None:
            return None
        r = bat.adapter.reading()
        curve, seen = self.battery_rt_curve()
        _c, _s, source, _k = self._rt_curve_parts()
        top = max(r.max_charge_w or 0.0, r.max_discharge_w or 0.0)
        if top <= 0:
            return None
        model = self.battery_model()
        points = []
        for k in range(1, 41):
            w = top * k / 40
            points.append([round(w), _r3(interp_curve(curve, w))])  # charged and given back at this power
        return {
            "points": points, "max_charge_w": round(r.max_charge_w or 0.0), "max_discharge_w": round(r.max_discharge_w or 0.0),
            # where it was measured (the rest is held flat, or comes from the options)
            "seen": [round(seen[0]), round(seen[1])] if seen else None,
            "learned": seen is not None, "roundtrip_now": _r3(self.battery_roundtrip()),
            # where the curve comes from (test, learned, internet, setting), and the published values for this battery
            "source": source, "mode": bat.eff_mode, "learning": bat.eff_learning,
            "table": [[round(w), _r3(v)] for w, v in self.battery_table() or []] or None,
            "learned_rt": _r3(self.battery_learned_roundtrip()),
            "model": {"name": f"{model['manufacturer']} {model['model']}", "points": model.get("points"),
                      "sources": model.get("sources"), "note": model.get("note")} if model else None,
            "device": (self._bat_model or (None, ""))[1] or None,
            "runs": [bat.energy.charge_runs, bat.energy.discharge_runs], "meter_runs": bat.energy.meter_runs,
            # the smart plug in front of the battery, when there is one: a second measurement
            "plug_w": _r0(read(self.hass, bat.conf.get(CONF_AC_POWER), "power")) if bat.conf.get(CONF_AC_POWER) else None,
            "plug_kwh": _r3(read(self.hass, bat.conf.get(CONF_AC_ENERGY), "energy")) if bat.conf.get(CONF_AC_ENERGY) else None,
            "has_plug": self._has_plug(bat),
            # a plug set up, and whether it sees the power going back out (one_way: it does not, so it is not used)
            "plug_set": bool(bat.conf.get(CONF_AC_POWER) or bat.conf.get(CONF_AC_ENERGY)),
            "plug_check": bat.plug_check.status if bat.conf.get(CONF_AC_POWER) else None,
            # the battery's own counters of energy charged and discharged, and what they say over the last days
            "counters": [_r3(v) for v in self._battery_counters(bat)] if not self._has_plug(bat) and (
                bat.conf.get(CONF_BAT_CHARGE_ENERGY) or bat.conf.get(CONF_BAT_DISCHARGE_ENERGY)) else None,
            "counter_runs": bat.energy.counter_runs, "counter_stats": bat.counter_stats,
            # the round trip by energy meters over whole cycles (what sets the level of the curves), and the open cycle
            "rt_meas": {"source": bat.roundtrip.source, "roundtrip": _r3(self.battery_measured_roundtrip()),
                        "cycles": bat.roundtrip.cycles, "last": bat.roundtrip.last,
                        "open": [_r3(bat.roundtrip.e_in), _r3(bat.roundtrip.e_out)]}
            if self._has_plug(bat) or (bat.conf.get(CONF_BAT_CHARGE_ENERGY) and bat.conf.get(CONF_BAT_DISCHARGE_ENERGY))
            else None,
            "test_results": bat.test_results, "test_pct": bat.test_pct,
            "health": self.battery_health(),
            # what using the battery costs in lifetime, per kWh in or out (a full cycle: twice the capacity)
            "wear": {"cost": round(self.battery_wear()[0], 4), "source": self.battery_wear()[1],
                     "price": _f(bat.conf, CONF_BATTERY_PRICE), "cycles": _f(bat.conf, CONF_BATTERY_CYCLES)},
        }
