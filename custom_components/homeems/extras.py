"""What HomeEMS does on top of the plan and the control, each switched on by the user: the month's highest quarter,
planning on CO₂, the influence of the weather, the learned thermal behaviour, the timeline of decisions, the buttons in
notifications, the week report and the watch over standby use. With everything off nothing here does anything.
"""

from __future__ import annotations

import asyncio
import copy
from dataclasses import replace
from datetime import datetime, time as dtime, timedelta
from functools import partial
import logging
import math
import time
from typing import TYPE_CHECKING, Any

from homeassistant.core import Event, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .adapters import as_float
from .adapters.outdoor import forecast_hours, open_meteo_hours, past_hours, state_c
from .adapters.sources import _blocks, price_hours
from .const import (
    ACTIONS, CONF_ANOMALY_NOTICE, CONF_ANOMALY_SENSITIVITY, CONF_CO2_ENTITY, CONF_CO2_MODE,
    CONF_CO2_PRICE, CONF_DECISION_LOG, CONF_EV_PLUG_REMINDER_PEOPLE,
    CONF_LEARN_THERMAL, CONF_LOOKBACK, CONF_NOTIFY_BUTTONS, CONF_NOTIFY_PEOPLE,
    CONF_OUTDOOR_TEMP, CONF_PEAK_FLOOR_W, CONF_PEAK_GUARD, CONF_PEAK_PRICE, CONF_NET_METERING, CONF_PROTECTED,
    CONF_RUNNING_THRESHOLD_W, CONF_WEATHER_ENTITY, CONF_WEATHER_LEARN, CONF_WEEK_REPORT, CONF_WEEK_REPORT_DAY,
    CONF_WEEK_REPORT_TIME, DEFAULTS, DEPARTURE_DAY_LATER, DOMAIN, KIND_COOLING, WEATHER_OFF,
    WEATHER_OPEN_METEO, WEEKDAYS,
)
from .core import co2, trips as trip_calc
from .core.anomalies import KEEP as KEEP_NIGHTS, device_rise, standby_nights, standby_rise
from .core.backtest import CONTRACTS, CURRENT, Contract, HourRow, compare
from .core.battery_plan import BatterySpec
from .core.decisions import DecisionLog
from .core.ev import EV_MODE_FAST, EV_MODE_NORMAL, EV_MODE_OFF, EV_MODE_SMART, EV_MODE_SOLAR
from .core.month_peak import MonthPeak
from .core.planner import PlanResult, goal_import_w, make_plan
from .core.price_forecast import PriceForecaster
from .core.tariff import DynamicTariff
from .core.thermal_model import ThermalInput, ThermalModel
from .core.weather_use import WeatherEffect
from .core.week_report import advice, dear_hours, notable_device
from .core.wording import is_dutch, money_sign

if TYPE_CHECKING:
    from .runtime import HomeEMSRuntime
    from .parts.common import ChargerRuntime, FlexRuntime

_LOGGER = logging.getLogger(__name__)

WEATHER_REFRESH_S = 3 * 3600.0
RETRY_S = 1800.0
OUTSIDE_WAIT_S = 12.0  # a slow source of weather or CO₂ does not hold up the plan longer
# asked for, or only just in time for the departure (without a plan): goes before the month's highest quarter
PEAK_FREE = ("below_min_soc", "charge_on", "priority_kwh", "no_plan", EV_MODE_NORMAL, EV_MODE_FAST)
PEAK_GAIN = 0.2  # how fast the battery's help follows the grid meter
HOLD_S = 120.0
SAVE_S = 600.0


def _num(conf: dict, key: str) -> float:
    v = as_float(conf.get(key, DEFAULTS.get(key)))
    return float(DEFAULTS.get(key) or 0.0) if v is None else v


def _clock(text: Any, default: str) -> dtime:
    try:
        return dtime.fromisoformat(str(text))
    except ValueError:
        return dtime.fromisoformat(default)


class Extras:
    def __init__(self, rt: HomeEMSRuntime) -> None:
        self.rt = rt
        self.hass = rt.hass
        c = rt.conf
        self.store: Store = Store(rt.hass, 1, f"{DOMAIN}.{rt.entry.entry_id}.extras")
        self.busy = False  # a look back is being worked out
        self._saved_t = 0.0
        self._minute = 0.0
        # the month's highest quarter
        self.own_limit_w = rt.grid.import_limit_w  # the import limit from the settings
        self.peak = MonthPeak(_num(c, CONF_PEAK_FLOOR_W)) if c.get(CONF_PEAK_GUARD) else None
        self.peak_help_w = 0.0
        # CO₂
        self.co2_mode = c.get(CONF_CO2_MODE) if c.get(CONF_CO2_ENTITY) else co2.MODE_OFF
        self.co2_fc = PriceForecaster()
        self.co2_blocks: list[tuple[float, float, float]] = []
        self.co2_source = "none"
        self.co2_per_kg = 0.0
        self._co2_seed_t = 0.0
        # the weather
        self.weather_mode = c.get(CONF_WEATHER_LEARN) or WEATHER_OFF
        self.weather = WeatherEffect(timezone=rt.hass.config.time_zone)
        self.temps: dict[int, float] = {}
        self._temps_next = 0.0
        self._past_day: str | None = None
        self.weather_error: str | None = None
        # rooms and boilers
        self.models: dict[str, ThermalModel] = {}
        for sid, load in rt.loads.items():
            if load.thermal and load.conf.get(CONF_LEARN_THERMAL):
                self.models[sid] = ThermalModel(cooling=load.kind == KIND_COOLING)
        self.log = DecisionLog() if c.get(CONF_DECISION_LOG) else None
        # standby use and devices, looked at once a day
        self.nights: list[tuple[str, float]] = []
        self.standby: dict | None = None
        self.rises: dict[str, dict] = {}
        self._watch_day: str | None = None
        self.week_sent: str | None = None  # the week last reported
        self.week: dict | None = None
        self.skips: dict[str, dict] = {}  # charger -> the appointment passed over by hand

    @property
    def nl(self) -> bool:
        return is_dutch(self.hass.config.language)

    # ------------------------------------------------------------- storage
    async def async_start(self) -> None:
        """Each part on its own, as the main state: what cannot be read is no reason not to start."""
        stored = await self.store.async_load() or {}
        data = stored if isinstance(stored, dict) else {}
        failed = self.rt._restore_failed
        before = len(failed)
        if data is not stored:
            failed.append("extras")
        part = self.rt._restore_part
        if self.peak is not None:
            part("extras.peak", self.peak.restore, data.get("peak"), time.time())
        part("extras.co2", self._restore_co2, data)
        for sid, m in self.models.items():
            part(f"extras.models.{sid}", lambda sid=sid, m=m: m.restore((data.get("models") or {}).get(sid)))
        if self.log is not None:
            part("extras.log", self.log.restore, data.get("log"))
        part("extras.week", self._restore_week, data)
        part("extras.skips", self._restore_skips, data)
        if len(failed) > before:
            await self.rt._keep_unreadable(stored, self.store.key)
        if self.rt.conf.get(CONF_NOTIFY_BUTTONS):
            self.rt._unsubs.append(self.hass.bus.async_listen("mobile_app_notification_action", self._on_button))

    def _restore_co2(self, data: dict) -> None:
        co = data.get("co2") or {}
        if co.get("entity") == self.rt.conf.get(CONF_CO2_ENTITY):
            self.co2_fc.restore(co.get("fc"))

    def _restore_week(self, data: dict) -> None:
        self.week_sent = data.get("week_sent")
        self.week = data["week"] if isinstance(data.get("week"), dict) else None

    def _restore_skips(self, data: dict) -> None:
        self.skips = {k: v for k, v in (data.get("skips") or {}).items()
                      if isinstance(v, dict) and isinstance(v.get("start") or 0, (int, float))}

    def data(self) -> dict:
        return {
            "peak": self.peak.to_dict() if self.peak is not None else None,
            "co2": {"entity": self.rt.conf.get(CONF_CO2_ENTITY), "fc": self.co2_fc.to_dict()} if self.co2_fc.hours else None,
            "models": {sid: m.to_dict() for sid, m in self.models.items()},
            "log": self.log.to_dict() if self.log is not None else None,
            "week_sent": self.week_sent, "week": self.week, "skips": self.skips,
        }

    async def async_save(self, force: bool = False) -> None:
        if not force and time.time() - self._saved_t < SAVE_S:
            return
        self._saved_t = time.time()
        await self.store.async_save(copy.deepcopy(self.data()))

    # ------------------------------------------------------------- every control step
    def before_control(self, now: float, dt: float, grid_w: float) -> None:
        """The room under the month's highest quarter, for everything that is controlled in this step."""
        if self.peak is None:
            return
        new = self.peak.step(now, dt, grid_w, dt_util.now().strftime("%Y-%m"))
        room = max(1.0, self.peak.room_w(now))  # 0 would mean: no limit
        self.rt.grid.import_limit_w = min(room, self.own_limit_w) if self.own_limit_w else room
        if new is not None:
            rate = _num(self.rt.conf, CONF_PEAK_PRICE)
            self.rt.notices.post(f"peak_{new['month']}", "peak", now, "info", {
                "w": new["w"], "before_w": new["before_w"], "at": new["at"],
                "cost": round((new["w"] - new["before_w"]) / 1000 * rate, 2) if rate else None}, key=round(new["w"], -2))
            self.rt._schedule_save()

    def charger_room_w(self, now: float, ch: ChargerRuntime, measured_w: float) -> float | None:
        """What this charger may take under the import limits (None: no limit set). What the user asks for at once
        goes before the month's highest quarter. A charger that runs keeps its power through a short peak of the house
        while the quarter can still end under the limit: stopping a car for a kettle helps nobody."""
        grid_w = self.rt.grid_w or 0.0
        if self.peak is None:
            return measured_w + self.rt.grid.import_room_w(grid_w) if self.rt.grid.import_limit_w else None
        own = self.own_limit_w or math.inf
        if ch.reason in PEAK_FREE:
            return measured_w + own - grid_w if math.isfinite(own) else None
        up = measured_w + min(own, self.peak.room_w(now)) - grid_w
        hold = measured_w + min(own, self.peak.hold_w(now, HOLD_S)) - grid_w
        return max(up, min(hold, measured_w))

    def battery_setpoint(self, now: float, setpoint: float, grid_w: float, soc: float | None, min_soc: float,
                         max_w: float, measured_w: float) -> tuple[float, bool]:
        """The battery helps to stay under the month's highest quarter when nothing else asked it to give enough. What it
        charges with itself is no reason to: that already goes down with the room under the limit."""
        if self.peak is None:
            return setpoint, False
        if soc is None or soc <= min_soc + 0.5:
            self.peak_help_w = 0.0
            return setpoint, False
        # what the user asked a car to take at once is no reason to empty the battery
        cars = sum(self.rt._ev_w(ch) for ch in self.rt.chargers.values()
                   if ch.reason in PEAK_FREE or not self.rt.battery_may_charge_car(ch))
        over = grid_w - cars - max(0.0, measured_w) - self.peak.room_w(now)
        self.peak_help_w = min(max_w, max(0.0, self.peak_help_w + PEAK_GAIN * over))
        if self.peak_help_w > 50 and setpoint > -self.peak_help_w:
            return -self.peak_help_w, True
        return setpoint, False

    def after_control(self, now: float, dt: float) -> None:
        if self.log is not None:
            self._note_decisions(now)
        if now - self._minute < 60:
            return
        self._minute = now
        for step in (self._observe_rooms, self._watch, self._week_report):
            try:
                step(now)
            except Exception:  # noqa: BLE001 - none of this may stop the control
                _LOGGER.exception("Step %s failed", step.__name__)

    # ------------------------------------------------------------- before and during a plan
    async def async_before_plan(self, now: float) -> None:
        for name, on, step in (("weather", self.weather_mode != WEATHER_OFF, self._refresh_temps),
                               ("CO2", self.co2_mode != co2.MODE_OFF, self._refresh_co2)):
            if not on:
                continue
            try:
                async with asyncio.timeout(OUTSIDE_WAIT_S):
                    await step(now)
            except Exception as err:  # noqa: BLE001 - the plan goes on with what it has
                _LOGGER.warning("Reading the %s data failed: %s", name, err or type(err).__name__)

    def surcharge(self, now: float, tariff: Any, end: float) -> list[tuple[float, float, float]]:
        """What the CO₂ of the grid's power adds to its price in the plan."""
        self.co2_per_kg = 0.0
        if self.co2_mode == co2.MODE_OFF or not self.co2_blocks or tariff is None:
            return []
        ahead = [(a, b, v) for a, b, v in self.co2_blocks if b > now and a < end]
        prices = [imp for _a, _b, imp, _e in tariff.blocks(now, min(end, tariff.known_end(now)))]
        self.co2_per_kg = co2.weight(self.co2_mode, _num(self.rt.conf, CONF_CO2_PRICE), prices, [v for _a, _b, v in ahead],
                                     _num(self.rt.conf, "tune_co2_factor"))
        return co2.surcharge(ahead, self.co2_per_kg)

    def make_plan(self, args: tuple, flex: list) -> tuple[PlanResult, float | None]:
        """The plan (in the executor). With the month's highest quarter guarded: under its limit, raised by no more
        than what a car needs to be charged in time."""
        if self.peak is None:
            return make_plan(*args, flex=flex), None
        now, tariff, cons, solar, grid, spec, evs, apps, cfg = args
        month = dt_util.as_local(dt_util.utc_from_timestamp(now)).strftime("%Y-%m")
        own = self.own_limit_w or math.inf
        limit = min(own, max(self.peak.floor_w, self.peak.peak_w(month) or 0.0))
        top = min(own, grid.fuse_w)
        due = [e for e in evs if e.request.deadline is not None and not e.request.solar_only]
        need = goal_import_w(lambda w: make_plan(now, tariff, cons, solar, replace(grid, import_limit_w=w), None, due, apps,
                                                 cfg, flex=flex), limit, top) if due and top > limit else None
        return make_plan(now, tariff, cons, solar, replace(grid, import_limit_w=need or limit), spec, evs, apps, cfg,
                         flex=flex), need

    def after_plan(self, now: float, need: float | None) -> None:
        if self.peak is not None:
            self.peak.allow_w, self.peak.allow_month = need, dt_util.now().strftime("%Y-%m") if need else ""

    # ------------------------------------------------------------- CO₂
    async def _refresh_co2(self, now: float) -> None:
        ent = self.rt.conf[CONF_CO2_ENTITY]
        st = self.hass.states.get(ent)
        unit = str(st.attributes.get("unit_of_measurement") or "").lower() if st is not None else ""
        scale = 1000.0 if unit.startswith("kg") and "kwh" in unit else 1.0  # g/kWh; kg/MWh is the same number
        hour = now // 3600 * 3600
        own = [(a, b, v) for a, b, v in _blocks(self.hass, [ent], None, None, scale) if b > now and v >= 0]
        if hour > self._co2_seed_t:
            self._co2_seed_t = hour
            days = 35 if self.co2_fc.days() < 28 else 2
            self.co2_fc.seed({h: v * scale for h, v in (await price_hours(self.hass, ent, days)).items()}, now)
        value = as_float(st.state) if st is not None else None
        if len(own) > 1:
            # after it the learned pattern: an hour without a value would count as the cleanest there is
            more = self.co2_fc.predict(own[-1][1], hour + 5 * 86400, now, self.rt._local_hour())
            self.co2_blocks, self.co2_source = own + [(a, b, max(0.0, v)) for a, b, v in more], "forecast"
            return
        blocks = [(a, b, max(0.0, v)) for a, b, v in self.co2_fc.predict(hour, hour + 5 * 86400, now, self.rt._local_hour())]
        if blocks and value is not None:
            blocks[0] = (*blocks[0][:2], value * scale)
        self.co2_blocks, self.co2_source = blocks, "history" if blocks else "learning"

    @property
    def co2_steers(self) -> bool:
        """The plan weighs CO₂ now: a check that goes by money alone must not undo it."""
        return self.co2_per_kg > 0

    def co2_info(self) -> dict | None:
        if self.co2_mode == co2.MODE_OFF:
            return None
        now, plan = time.time(), self.rt.plan
        g = next((v for a, b, v in self.co2_blocks if a <= now < b), None)
        mean = house = None
        if plan is not None and plan.valid and self.co2_blocks:
            disp = {d.start: d.grid_w for d in plan.battery.dispatch} if plan.battery and plan.battery.valid else {}
            mean = co2.mean_g(self.co2_blocks, [(s.start, s.end, disp.get(s.start, s.load_w + s.fixed_load_w - s.solar_w)) for s in plan.slots])
            house = co2.mean_g(self.co2_blocks, [(s.start, s.end, 1000.0) for s in plan.slots])
        return {"mode": self.co2_mode, "now_g": g, "plan_g": mean, "mean_g": house, "source": self.co2_source,
                "days": round(self.co2_fc.days(), 1), "per_kg": round(self.co2_per_kg, 4)}

    # ------------------------------------------------------------- weather
    async def _refresh_temps(self, now: float) -> None:
        if now < self._temps_next:
            return
        self._temps_next = now + RETRY_S
        c, today = self.rt.conf, dt_util.now().date().isoformat()
        whole = self._past_day != today
        try:
            if self.weather_mode == WEATHER_OPEN_METEO:
                got = await open_meteo_hours(self.hass, 92 if whole else 2)
            else:
                got = await past_hours(self.hass, c.get(CONF_OUTDOOR_TEMP)) if whole else {}
                if (t := state_c(self.hass, c.get(CONF_OUTDOOR_TEMP) or c.get(CONF_WEATHER_ENTITY))) is not None:
                    got[int(now // 3600 * 3600)] = t
                got = {**await forecast_hours(self.hass, c.get(CONF_WEATHER_ENTITY)), **got}
        except Exception as err:
            self.weather_error = str(err) or type(err).__name__
            raise
        self.weather_error = None if got else "no_data"
        if not got:
            return
        self.temps = {h: t for h, t in {**self.temps, **got}.items() if h > now - 100 * 86400}
        self._past_day, self._temps_next = today, now + WEATHER_REFRESH_S
        self.weather.load(self.temps.items())

    async def async_learn_weather(self) -> None:
        """After the history was read: does the temperature explain what the use differs from its profile?"""
        cons = self.rt.consumption
        if self.weather_mode == WEATHER_OFF:
            cons.weather = None
            return
        await self.async_before_plan(time.time())
        fresh = WeatherEffect(timezone=self.weather.timezone, window_days=cons.window_days)
        fresh.load(self.temps.items())
        snap = copy.deepcopy(cons)
        snap.weather = None
        await self.hass.async_add_executor_job(fresh.learn, snap.profile, dict(snap._hours))
        self.weather = cons.weather = fresh

    def outdoor_c(self, now: float) -> float | None:
        c = self.rt.conf
        t = state_c(self.hass, c.get(CONF_OUTDOOR_TEMP))
        t = state_c(self.hass, c.get(CONF_WEATHER_ENTITY)) if t is None else t
        return self.temps.get(int(now // 3600 * 3600)) if t is None else t

    # ------------------------------------------------------------- rooms and boilers
    def _own_unit(self, c: float | None) -> float | None:
        """°C in the unit the thermostats use."""
        return None if c is None else c * 1.8 + 32 if "F" in str(self.hass.config.units.temperature_unit) else c

    def _observe_rooms(self, now: float) -> None:
        if not self.models:
            return
        out = self._own_unit(self.outdoor_c(now))
        for sid, m in self.models.items():
            load = self.rt.loads.get(sid)
            if load is None:
                continue
            w = load.adapter.power_w()
            running = w > max(10.0, _num(load.conf, CONF_RUNNING_THRESHOLD_W)) if w is not None else load.adapter.is_on()
            m.observe(now, running, load.adapter.temperature(), out)

    def thermal_input(self, load: FlexRuntime) -> ThermalInput | None:
        """What the plan knows of this room or boiler; None: not (yet) enough, then the price decides as before."""
        m = self.models.get(load.subentry_id)
        settings, temp = load.settings(), load.adapter.temperature()
        if m is None or settings is None or temp is None or load.daily or load.sun_only or not m.ready:
            return None
        cool = load.kind == KIND_COOLING
        warm, cold = settings.eco_offset if cool else settings.boost_offset, settings.boost_offset if cool else settings.eco_offset
        low, high = settings.comfort - cold, settings.comfort + warm
        if settings.min_temp is not None:
            low = max(low, settings.min_temp)
        if settings.max_temp is not None:
            high = min(high, settings.max_temp)
        if high - low < 0.5:
            return None
        blocks = [(h, h + 3600.0, self._own_unit(t)) for h, t in sorted(self.temps.items()) if h > time.time() - 7200]
        return ThermalInput(rate=m.rate(), drift=m.drift(), loss=m.loss(), temp=temp, comfort=settings.comfort, low=low,
                            high=high, outdoor_blocks=blocks, outdoor_now=self._own_unit(self.outdoor_c(time.time())))

    # ------------------------------------------------------------- the timeline
    def _note_decisions(self, now: float) -> None:
        rt, log = self.rt, self.log
        base = {"price": rt.import_price, "shadow": not rt.active}
        bat = rt.battery
        if bat is not None and bat.decision is not None:
            d, w = bat.decision, bat.setpoint_w
            act = "off" if d.kind == "off" else "balance" if d.kind == "pi" and d.max_discharge_w > 0 and d.max_charge_w > 0 \
                else "charge" if w > 50 else "discharge" if w < -50 else "hold"
            log.note(now, bat.subentry_id, "battery", act, d.reason, {**base, "w": round(w), "soc": bat.adapter.reading().soc})
        for ch in rt.chargers.values():
            act = "away" if not ch.connected else "charge" if ch.wanted_a > 0 else "wait"
            log.note(now, ch.subentry_id, "charger", act, ch.reason if ch.connected else None, {
                **base, "a": round(ch.wanted_a, 1), "soc": ch.soc.soc, "next": ch.next_start, "goal": round(ch.goal_soc)})
        for load in rt.loads.values():
            if load.enabled:
                log.note(now, load.subentry_id, "load", str(load.level), load.reason, {**base, "target": load.target})
        for app in rt.appliances.values():
            log.note(now, app.subentry_id, "appliance", app.status, None, {
                **base, "start": app.job.planned_start if app.job else None})
        if rt.solar_limit_info() is not None:
            log.note(now, "solar", "solar", "limited" if rt.pv_limited else "free", None, {**base, "export": rt.export_price})

    def decisions(self, start: float, end: float) -> dict:
        names = dict(self.rt.device_names())
        if self.rt.battery is not None:
            names[self.rt.battery.subentry_id] = self.rt.battery.name
        return {"on": self.log is not None, "items": [
            {**x, "name": names.get(x["dev"])} for x in (self.log.between(start, end) if self.log is not None else [])]}

    # ------------------------------------------------------------- standby use and devices
    def _day_devices(self) -> dict[str, list[tuple[str, float]]]:
        """Per measured device its kWh per fully measured day before today. Not the cars, heating and cooling: those
        differ with the plan and the weather."""
        rt, today = self.rt, dt_util.now().date().isoformat()
        out: dict[str, list[tuple[str, float]]] = {}
        for day in sorted(rt.ledger.days)[-KEEP_NIGHTS:]:
            d = rt.ledger.days[day]
            if day >= today or d["t"] < 20 * 3600:
                continue
            for sid in (*rt.monitors, *rt.appliances):
                out.setdefault(sid, []).append((day, (d.get("dev") or {}).get(sid, 0.0)))
        return out

    def _paid_price(self) -> float:
        """What a kWh from the grid cost on average over the last four weeks (the price of this moment says little)."""
        today = dt_util.now().date()
        t = self.rt.ledger.period(today - timedelta(days=28), today)
        return max(0.0, t["cost"] / t["imp"]) if t.get("imp", 0) > 1 else 0.25

    def _watch(self, now: float) -> None:
        c = self.rt.conf
        today = dt_util.now().date().isoformat()
        if not c.get(CONF_ANOMALY_NOTICE) or self._watch_day == today or not self.rt.consumption._hours:
            return
        self._watch_day = today
        how = c.get(CONF_ANOMALY_SENSITIVITY) or "normal"
        self.nights = standby_nights({k: v for k, v in self.rt.consumption._hours.items() if k[0] < today})
        price = self._paid_price()
        r = standby_rise(self.nights, how)
        self.standby = None if r is None else {
            "w": round(r.now), "before_w": round(r.before), "more_w": round(r.more), "since": r.since,
            "year": round(r.more * 8.76 * price)}
        if r is None:
            self.rt.notices.clear("standby")
        elif self.rt.notices.post("standby", "standby", now, "warning", dict(self.standby), key=r.since):
            self.push("standby", self.standby)
        self.rises = {}
        names = self.rt.device_names()
        for sid, days in self._day_devices().items():
            nid = f"use_{sid}"
            d = device_rise(days, how)
            if d is None:
                self.rt.notices.clear(nid)
                continue
            self.rises[sid] = {"name": names.get(sid), "kwh": round(d.now, 2), "before": round(d.before, 2), "since": d.since}
            if self.rt.notices.post(nid, "device_use", now, "warning", dict(self.rises[sid]), key=d.since):
                self.push("device_use", self.rises[sid])
        self.rt._schedule_save()

    # ------------------------------------------------------------- the week
    def _week_report(self, now: float) -> None:
        c, local = self.rt.conf, dt_util.now()
        if not c.get(CONF_WEEK_REPORT):
            return
        day = WEEKDAYS.index(c.get(CONF_WEEK_REPORT_DAY)) if c.get(CONF_WEEK_REPORT_DAY) in WEEKDAYS else 0
        due = local.date() - timedelta(days=(local.weekday() - day) % 7)
        if self.week_sent == due.isoformat() or local.date() != due or local.time() < _clock(c.get(CONF_WEEK_REPORT_TIME), "08:00:00"):
            return
        self.week_sent = due.isoformat()
        self.week = self.build_week(due)
        self.rt._schedule_save()
        if self.week is None:
            return
        self.rt.notices.post("week", "week", now, "info", self.week, until=now + 6 * 86400, key=self.week_sent)
        self.push("week", self.week)

    def build_week(self, end: Any) -> dict | None:
        """The seven days before ``end``; None when too few of them were measured."""
        rt = self.rt
        week, before = rt.ledger.period(end - timedelta(days=7), end), rt.ledger.period(end - timedelta(days=14), end - timedelta(days=7))
        n = week.get("days") or 0
        if n < 4:
            return None
        own = {ch.subentry_id for ch in rt.chargers.values()}
        dev = lambda t: {k: v for k, v in (t.get("dev") or {}).items() if k not in own}  # noqa: E731
        note = notable_device(dev(week), dev(before), n, before.get("days") or 0)
        names = rt.device_names()
        if note is not None:
            note["name"] = names.get(note["dev"])
            if not note["name"]:
                note = None
        rows = []
        for k in range(1, 8):
            h = rt.ledger.hours.get((end - timedelta(days=k)).isoformat()) or {}
            rows += list(zip(h.get("imp") or [], h.get("ip") or [])) if h.get("ip") else []
        price = week["cost"] / week["imp"] if week.get("imp", 0) > 1 else self._paid_price()
        eff, meas = None, rt.battery_proven_roundtrip()
        notice = rt.notices.items.get("efficiency")
        if notice is not None and meas is not None:
            p = notice["params"]
            eff = {"plan": p["plan"], "measured": p["measured"], "gain": week.get("bin", 0.0) * abs(p["plan"] - p["measured"]) * price}
        best = advice({
            "standby": self.standby, "dear": dear_hours(rows), "solar": rt.ledger.has_solar, "exp_kwh": week.get("exp"),
            "export_price": rt.export_price_nonet, "efficiency": eff,
            "net_metering": bool((rt.net_metering_info() or {}).get("active"))}, price)
        return {"first": week["first"], "last": week["last"], "days": n, "use": round(week.get("use", 0.0), 1),
                "use_before": round(before["use"], 1) if (before.get("days") or 0) >= 4 else None, "days_before": before.get("days") or 0,
                "net": round(week["cost"] - week["rev"], 2), "saved": round(week.get("tsav", 0.0), 2),
                "sun": round(week.get("sol", 0.0), 1) if rt.ledger.has_solar else None,
                "car": round(week.get("evkwh", 0.0), 1) or None, "note": note, "advice": best}

    # ------------------------------------------------------------- messages
    def money(self, v: float) -> str:
        text = f"{money_sign(self.hass.config.currency)} {v:.2f}"
        return text.replace(".", ",") if self.nl else text

    def _n(self, v: float, digits: int = 1) -> str:
        return f"{v:.{digits}f}".replace(".", "," if self.nl else ".")

    def text(self, kind: str, p: dict) -> tuple[str, str]:
        nl, n, m = self.nl, self._n, self.money
        if kind == "standby":
            return (("Sluipverbruik is gestegen", f"'s Nachts gebruikt je huis nu ongeveer {p['w']} W, eerder {p['before_w']} W. "
                     f"Dat is zo'n {m(p['year'])} per jaar. Staat er iets aan dat uit kan?") if nl else
                    ("Standby use has gone up", f"At night your house now uses about {p['w']} W, before {p['before_w']} W. "
                     f"That is about {m(p['year'])} a year. Is something on that could be off?"))
        if kind == "device_use":
            return ((f"{p['name']} gebruikt meer dan normaal", f"De laatste dagen {n(p['kwh'])} kWh per dag dat het draait, eerder {n(p['before'])} kWh.") if nl else
                    (f"{p['name']} uses more than normal", f"{n(p['kwh'])} kWh per day of use lately, {n(p['before'])} kWh before."))
        net = p["net"]
        parts = [f"{n(p['use'], 0)} kWh gebruikt" if nl else f"{n(p['use'], 0)} kWh used",
                 (f"{m(net)} betaald" if nl else f"{m(net)} paid") if net >= 0 else (f"{m(-net)} ontvangen" if nl else f"{m(-net)} received"),
                 f"{m(p['saved'])} bespaard" if nl else f"{m(p['saved'])} saved"]
        msg = ", ".join(parts) + "."
        if (d := p.get("note")) is not None:
            msg += (f" Opvallend: {d['name']} {n(d['kwh'])} kWh, een week eerder {n(d['before'])} kWh." if nl else
                    f" Notable: {d['name']} {n(d['kwh'])} kWh, {n(d['before'])} kWh the week before.")
        if (a := p.get("advice")) is not None:
            msg += " " + self.advice_text(a)
        return ("Je energieweek" if nl else "Your energy week"), msg

    def advice_text(self, a: dict) -> str:
        nl, g = self.nl, self.money(a["gain"])
        return {
            "standby": (f"Tip: zoek uit wat er 's nachts {a.get('w')} W extra gebruikt, dat kost {g} per week." if nl else
                        f"Tip: find what uses {a.get('w')} W more at night, it costs {g} a week."),
            "dear_hours": (f"Tip: {self._n(a.get('kwh') or 0)} kWh kwam in de duurste uren van het net. De helft verschuiven scheelt {g} per week." if nl else
                           f"Tip: {self._n(a.get('kwh') or 0)} kWh came from the grid in the dearest hours. Moving half of it saves {g} a week."),
            "use_sun": (f"Tip: {self._n(a.get('kwh') or 0)} kWh zon ging naar het net. Meer zelf gebruiken scheelt tot {g} per week." if nl else
                        f"Tip: {self._n(a.get('kwh') or 0)} kWh of solar went to the grid. Using more yourself saves up to {g} a week."),
            "efficiency": (f"Tip: de accu haalt een ander rendement dan de planning gebruikt. Bijwerken scheelt tot {g} per week." if nl else
                           f"Tip: the battery reaches another efficiency than the plan uses. Updating it saves up to {g} a week."),
        }.get(a["key"], "")

    def push(self, kind: str, params: dict) -> None:
        title, msg = self.text(kind, params)
        for person in self.rt.conf.get(CONF_NOTIFY_PEOPLE) or []:
            self.rt.notifier.push(person, title, msg, f"{kind}")

    # ------------------------------------------------------------- buttons in notifications
    def buttons(self, charger_id: str) -> list[dict]:
        """The buttons under a message about this charger."""
        ch = self.rt.chargers.get(charger_id)
        if ch is None or not self.rt.conf.get(CONF_NOTIFY_BUTTONS):
            return []
        out = []
        if ch.connected and ch.mode != EV_MODE_FAST:
            out.append(("now", "Nu laden" if self.nl else "Charge now"))
        if ch.trip is not None and ch.trip_applies:
            out.append(("skip", "Afspraak overslaan" if self.nl else "Skip appointment"))
        elif ch.departure_day != DEPARTURE_DAY_LATER and ch.mode == EV_MODE_SMART:
            out.append(("later", "Morgen pas" if self.nl else "Not until tomorrow"))
        return [{"action": f"HOMEEMS|{self.rt.entry.entry_id}|{verb}|{charger_id}", "title": title} for verb, title in out]

    @callback
    def _on_button(self, event: Event) -> None:
        part = str(event.data.get("action") or "").split("|")
        if len(part) != 4 or part[0] != "HOMEEMS" or part[1] != self.rt.entry.entry_id or part[2] not in ACTIONS:
            return
        ch = self.rt.chargers.get(part[3])
        if ch is None:
            return
        done = self.do(part[2], ch)
        device = event.data.get("device_id")
        for person in {*(ch.conf.get(CONF_EV_PLUG_REMINDER_PEOPLE) or []), *(self.rt.conf.get(CONF_NOTIFY_PEOPLE) or [])}:
            if device and device not in self.rt.notifier.devices(person):
                continue  # the answer goes to the phone that asked
            self.rt.notifier.push(person, ch.name, done, ch.subentry_id)

    def do(self, verb: str, ch: ChargerRuntime) -> str:
        """Carry out a button; what to answer."""
        rt, nl = self.rt, self.nl
        if verb == "now":
            if ch.mode in (EV_MODE_OFF, EV_MODE_SOLAR):
                rt.update_charger(ch.subentry_id, mode=EV_MODE_NORMAL, paused=False)
            else:
                rt.update_charger(ch.subentry_id, paused=False)
                ch.overdue = ch.mode == EV_MODE_SMART  # as when the departure has passed: on until the goal
            if ch.hard_limit_reached():
                return "Laadgrens bereikt: de auto laadt niet verder." if nl else "Charge limit reached: the car does not charge further."
            return "De auto laadt nu tot het doel." if nl else "The car now charges to its goal."
        if verb == "later":
            rt.update_charger(ch.subentry_id, departure_day=DEPARTURE_DAY_LATER)
            at = rt.charger_deadline(ch, time.time())
            when = dt_util.as_local(dt_util.utc_from_timestamp(at)) if at else None
            text = f"{when:%d-%m %H:%M}" if when else ""
            return f"Vertrek een dag later: klaar op {text}." if nl else f"Departure a day later: ready on {text}."
        if ch.trip is None:
            return "Er is geen afspraak om over te slaan." if nl else "There is no appointment to skip."
        title = ch.trip.get("title") or ""
        self.skip_trip(ch, True)
        return f"Afspraak '{title}' telt niet meer mee." if nl else f"Appointment '{title}' no longer counts."

    def skip_trip(self, ch: ChargerRuntime, on: bool) -> None:
        """Leave the next appointment out of the planning, or take it in again."""
        if on and ch.trip is not None:
            self.skips[ch.subentry_id] = {"start": ch.trip.get("start"), "title": ch.trip.get("title"), "at": ch.trip.get("at")}
            ch.trip, ch.trip_applies = None, False
        elif not on:
            self.skips.pop(ch.subentry_id, None)
        ch.trip_checked = 0.0
        ch.forget_departure()
        self.rt.request_replan()
        self.rt._schedule_save()
        self._saved_t = 0.0
        self.rt._notify()

    def filter_events(self, ch: ChargerRuntime, events: list[dict], now: float) -> list[dict]:
        """The calendar without the appointment passed over (gone by itself when its time is past)."""
        skip = self.skips.get(ch.subentry_id)
        if skip is None:
            return events
        if (skip.get("start") or 0) < now:
            self.skips.pop(ch.subentry_id, None)
            return events
        return [e for e in events if not self._same(e, skip)]

    @staticmethod
    def _same(event: dict, skip: dict) -> bool:
        at = trip_calc._ts(event.get("start"))
        return str(event.get("summary") or "") == (skip.get("title") or "") and at is not None \
            and abs(at - (skip.get("start") or 0)) < 60

    # ------------------------------------------------------------- looking back
    def _hour_rows(self, days: int) -> list[HourRow]:
        rt = self.rt
        tz = dt_util.get_time_zone(self.hass.config.time_zone) or dt_util.DEFAULT_TIME_ZONE
        today, known = dt_util.now().date().isoformat(), rt.price_fc["imp"].hours
        with_tax = rt.tariff.composition.apply if isinstance(rt.tariff, DynamicTariff) and rt.learns_bare_prices() else None
        exp_known, netted = rt.price_fc["exp"].hours, bool(rt.conf.get(CONF_NET_METERING))
        fixed = rt.tariff if rt.tariff is not None and type(rt.tariff).__name__ != "DynamicTariff" else None
        # what the battery may not supply, as it is set now: the control never lets it, so the look-back must not either
        kept = [c.subentry_id for c in rt.chargers.values() if not rt.battery_may_charge_car(c)] + [
            d.subentry_id for d in (*rt.appliances.values(), *rt.loads.values()) if d.conf.get(CONF_PROTECTED)]
        out = []
        for day in sorted(rt.ledger.hours)[-days - 1:]:
            h = rt.ledger.hours[day]
            if day >= today or not h.get("use"):
                continue
            d0 = datetime.fromisoformat(day).replace(tzinfo=tz)
            for k in range(24):
                if (h.get("t") or [3600.0] * 24)[k] < 2700:
                    continue  # mostly not measured
                at = d0.replace(hour=k).timestamp()
                imp, exp, plain = ((h.get(x) or [None] * 24)[k] for x in ("ip", "ep", "en"))
                if imp is None:  # before HomeEMS kept the price per hour
                    now_p = fixed.prices(at) if fixed is not None else None
                    imp, exp = now_p if now_p else (known.get(int(at)), exp_known.get(int(at)))
                    if imp is not None and with_tax is not None:
                        imp = with_tax(imp)
                if imp is None:
                    continue
                if exp is None:
                    exp = imp if netted else rt.export_price_nonet
                scale = 3600.0 / max(2700.0, min(3600.0, (h.get("t") or [3600.0] * 24)[k]))
                use, dev = max(0.0, h["use"][k]), h.get("dev") or {}
                own = min(use, sum(max(0.0, dev[sid][k]) for sid in kept if sid in dev))
                out.append(HourRow(at, use * scale, max(0.0, (h.get("sol") or [0.0] * 24)[k]) * scale,
                                   imp, exp, plain if plain is not None else rt.export_price_nonet, own * scale))
        return out

    async def async_backtest(self, ask: dict) -> dict:
        """What the days behind would have cost with another contract or battery."""
        rt = self.rt
        rows = self._hour_rows(int(ask.get("days") or 365))
        spec = rt._battery_spec()
        if spec is not None:  # as a battery on its own: without what is in it now
            spec = replace(spec, soc=(spec.min_soc + spec.max_soc) / 2, gate_energy_kwh=0.0, gate_cost=0.0, gate_roundtrip=None,
                           sold_since_charge=0.0, energy_step_kwh=0.0)
        base, alt = spec, spec
        how = ask.get("battery") or "current"
        if how == "none":
            alt = None
        elif how == "custom":
            kwh, w = float(ask.get("capacity_kwh") or 0), float(ask.get("power_w") or 0)
            alt = replace(spec, capacity_kwh=kwh, max_charge_w=w, max_discharge_w=w) if spec is not None else \
                BatterySpec(kwh, 50, max_charge_w=w, max_discharge_w=w)
            if kwh <= 0 or w <= 0:
                return {"error": "battery_size"}
        if alt is not None and ask.get("trading") is not None:
            alt = replace(alt, allow_export=bool(ask["trading"]))
        kind = ask.get("contract") if ask.get("contract") in CONTRACTS else CURRENT
        if (kind in ("fixed", "day_night") and ask.get("price") is None) or (kind == "day_night" and ask.get("low") is None):
            return {"error": "price_missing"}  # not as a contract that costs nothing
        num = lambda k: float(ask[k]) if ask.get(k) is not None else 0.0  # noqa: E731
        contract = Contract(
            kind, num("price"), num("low"), _clock(ask.get("low_start"), "23:00"), _clock(ask.get("low_end"), "07:00"),
            bool(ask.get("weekend_low", True)), num("export") if ask.get("export") is not None else None,
            ask.get("net_metering"), num("add"), num("fixed_year"))
        measured = {d: v["cost"] - v["rev"] for d, v in rt.ledger.days.items() if v["t"] >= 23 * 3600}
        # only a contract whose price changes per hour tells what another one of those would have cost
        hourly = {int(r.start): r.imp for r in rows if r.imp is not None} if self.dynamic_known() else None
        if kind == "dynamic" and hourly is None:
            return {"error": "no_hourly_prices"}
        out = await self.hass.async_add_executor_job(partial(
            compare, rows, self.hass.config.time_zone, base, alt, contract, hourly, rt.grid.fuse_w, rt.grid.max_export_w,
            measured, lambda: rt._stopping))
        return {**out, "contract": kind, "battery": how,
                "base_kwh": base.capacity_kwh if base else None, "alt_kwh": alt.capacity_kwh if alt else None}

    def dynamic_known(self) -> bool:
        return self.rt.price_fc["imp"].days() >= 1

    # ------------------------------------------------------------- for the dashboard
    def info(self) -> dict:
        now, c = time.time(), self.rt.conf
        p = self.peak
        return {
            "peak": {"floor_w": p.floor_w, "limit_w": round(p.limit_w()), "peak_w": round(v) if (v := p.peak_w(p.month)) else None,
                     "at": p.peaks[p.month][1] * 1000 if p.month in p.peaks else None, "quarter_w": round(p.quarter_w()),
                     "room_w": round(p.room_w(now)), "raised": p.allow_w is not None and p.allow_w > max(p.floor_w, p.peak_w(p.month) or 0),
                     "helping_w": round(self.peak_help_w) if self.peak_help_w > 50 else None,
                     "price": _num(c, CONF_PEAK_PRICE) or None,
                     "months": [{"m": m, "w": round(v[0])} for m, v in sorted(p.peaks.items())[-13:]]} if p is not None else None,
            "co2": self.co2_info(),
            "weather": {"mode": self.weather_mode, **(self.weather.info or {}), "error": self.weather_error,
                        "outdoor": self.outdoor_c(now)} if self.weather_mode != WEATHER_OFF else None,
            "reserve": self.reserve_info(),
            "models": {sid: m.info() for sid, m in self.models.items()},
            "decisions": self.log is not None, "lookback": bool(c.get(CONF_LOOKBACK)), "dynamic": self.dynamic_known(),
            "watch": {"nights": self.nights[-42:], "standby": self.standby,
                      "devices": list(self.rises.values())} if c.get(CONF_ANOMALY_NOTICE) else None,
            "week": self.week if c.get(CONF_WEEK_REPORT) else None,
        }

    def reserve_info(self) -> dict | None:
        cons = self.rt.consumption
        if self.rt.battery is None:
            return None
        parts = cons.part_factors()
        whole = round((cons.margin_factor - 1) * 100)
        return {"mode": cons.reserve_mode, "pct": whole, "learned": bool(cons.reserve_ratios) and cons.reserve_q is not None,
                "parts": [round((f - 1) * 100) for f in parts] if parts else None,
                "days": [len(r) for r in cons.reserve_by_part] if cons.reserve_by_part else None,
                "cover": round(cons.reserve_q * 100) if cons.reserve_q is not None else None}
