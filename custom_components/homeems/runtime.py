"""HomeEMS runtime: measurement, planning and real-time control loop.

One :class:`HomeEMSRuntime` exists per config entry. It owns

* the measurement buffers (grid accurate/fast, phase currents, chargers),
* the device runtimes (battery, EV chargers, appliances, each a subentry),
* the plan (recomputed every few minutes or when inputs change, in an
  executor thread), and
* the control loop (every second): battery PI / plan execution, charge
  current control, appliance starts, savings bookkeeping.

When control is disabled ("shadow mode") everything is computed and shown,
but nothing is written to devices.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, time as dtime, timedelta
import logging
import math
import time
from typing import Any
import uuid

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .adapters import read, reported_at
from .adapters.appliance import ApplianceAdapter
from .adapters.battery import BatteryAdapter
from .adapters.charger import ChargerAdapter
from .adapters.sources import (
    build_solar, build_tariff, hourly_means, price_entity_ids, price_profile, price_signature, tariff_type,
)
from .const import (
    CONF_ALLOW_EXPORT, CONF_ALLOW_GRID_CHARGE, CONF_AUTO_SCHEDULE, CONF_BATTERY_MAY_SUPPLY, CONF_BATTERY_POWER, CONF_BATTERY_POWER_INVERT,
    CONF_CHARGE_EFF, CONF_CHARGE_POWER, CONF_CHARGER_PHASE, CONF_CHARGER_PHASES,
    CONF_CHARGER_POWER, CONF_CONFIRM_TIMEOUT_S, CONF_CONTROL_INTERVAL_S, CONF_DEFAULT_DEPARTURE, CONF_DEFAULT_FINISH,
    CONF_DEFAULT_TARGET_SOC, CONF_DISCHARGE_EFF_HIGH, CONF_DISCHARGE_EFF_LOW, CONF_DISCHARGE_POWER, CONF_DURATION_MIN,
    CONF_ECONOMIC_GATE, CONF_END_DEBOUNCE_S, CONF_ENERGY_KWH, CONF_EV_CAPACITY_KWH, CONF_EV_EFFICIENCY,
    CONF_EV_SOLAR_PRIORITY, CONF_EXPORT_LIMIT_W, CONF_EXTRA_PCT, CONF_FALLBACK_W, CONF_FUSE_A,
    CONF_GRID_DELAY_S, CONF_GRID_FAST_DELAY_S, CONF_GRID_FAST_POWER, CONF_GRID_MAX_AGE_S, CONF_GRID_POWER,
    CONF_GRID_POWER_INVERT, CONF_HISTORY_DAYS, CONF_HORIZON_H, CONF_HOUSE_ENTITY, CONF_HOUSE_EXCLUDE_PLANNED,
    CONF_HOUSE_SOURCE, CONF_LEARN, CONF_MAX_A, CONF_MAX_AHEAD_H, CONF_MAX_UP_STEP_A, CONF_MEASURE_DELAY_S,
    CONF_MIN_A, CONF_PHASE_CURRENTS, CONF_PHASE_CURRENTS_FAST, CONF_PHASES, CONF_PI_DEADBAND, CONF_PI_KI,
    CONF_PI_KP, CONF_PI_MAX_STEP, CONF_PI_TARGET, CONF_PLAN_INTERVAL_S, CONF_POWER_ENTITY, CONF_PRICE_ENTITY, CONF_PRICE_HISTORY_DAYS, TARIFF_CURRENT,
    CONF_PROFILE_SHAPE, CONF_PROTECTED, CONF_RECENT_WEIGHT, CONF_RESPONSE_S, CONF_SAFETY_BAND_A,
    CONF_SAFETY_MARGIN_A, CONF_SETTLE_S, CONF_SLOT_MINUTES, CONF_SOLAR_POWER, CONF_START_DELAY_S, CONF_STOP_DELAY_S,
    CONF_TERMINAL_FACTOR, CONF_UPSCALE_DELAY_S, CONF_VOLTAGE, CONF_VOLTAGE_ENTITY, CONF_WEAR_COST,
    CONF_WEEKDAY_WEIGHT, DEFAULTS, DOMAIN, HOUSE_SENSOR, STORAGE_VERSION, SUBENTRY_APPLIANCE, SUBENTRY_BATTERY,
    SUBENTRY_CHARGER,
)
from .core.appliance import (
    ACTIVE_STATES, JOB_CANCELLED, JOB_DONE, JOB_IDLE, JOB_RUNNING, JOB_STARTING, JOB_WAITING, Job, JobTracker,
    LearnedProfile, RunProfile, TrackerConfig, TrackerInputs,
)
from .core.battery_control import (
    MODE_AUTO, BatteryDecision, BatteryInputs, ChargeCostLedger, PIConfig, ZeroGridController, decide,
)
from .core.battery_plan import BatterySpec
from .core.consumption import ConsumptionForecast
from .core.ev import (
    EV_MODE_FAST, EV_MODE_MIN_SOLAR, EV_MODE_NORMAL, EV_MODE_OFF, EV_MODE_SMART, EV_MODE_SOLAR, ChargerLimits,
    CurrentControlConfig, CurrentController, EVPlanRequest, SocEstimator,
)
from .core.grid import GridConnection
from .core.measurement import FusedChannel, SignalBuffer
from .core.planner import ApplianceInput, EVInput, PlannerConfig, PlanResult, make_plan
from .core.tariff import Tariff

_LOGGER = logging.getLogger(__name__)


def _f(conf: dict, key: str) -> float:
    value = conf.get(key, DEFAULTS.get(key))
    return float(value) if value is not None else 0.0


def _parse_time(text: Any, fallback: str) -> dtime:
    try:
        return dtime.fromisoformat(str(text or fallback))
    except ValueError:
        return dtime.fromisoformat(fallback)


def next_occurrence(t: dtime, now: datetime) -> datetime:
    """Next local datetime with clock time ``t`` (today or tomorrow)."""
    candidate = now.replace(hour=t.hour, minute=t.minute, second=t.second, microsecond=0)
    if candidate <= now:
        candidate += timedelta(days=1)
    return candidate


# ======================================================================= devices


@dataclass
class BatteryRuntime:
    subentry_id: str
    name: str
    conf: dict
    adapter: BatteryAdapter
    pi: ZeroGridController
    mode: str = MODE_AUTO
    ledger: ChargeCostLedger = field(default_factory=ChargeCostLedger)
    decision: BatteryDecision | None = None
    setpoint_w: float = 0.0
    last_watchdog: float = 0.0
    last_message: str | None = None


@dataclass
class ChargerRuntime:
    subentry_id: str
    name: str
    conf: dict
    adapter: ChargerAdapter
    controller: CurrentController
    soc: SocEstimator
    power_buffer: SignalBuffer
    mode: str = EV_MODE_SMART
    target_soc: float = 80.0
    min_soc: float = 0.0
    departure: dtime = dtime(7, 0)
    energy_target_kwh: float = 10.0  # used when the SOC is unknown
    wanted_a: float = 0.0
    current_a: float = 0.0
    connected: bool = False
    reason: str = ""
    planned_kwh: float = 0.0
    shortfall_kwh: float = 0.0
    next_start: float | None = None
    plan_power: list[tuple[float, float, float]] = field(default_factory=list)  # (start, end, W)

    @property
    def phases(self) -> int:
        return int(self.conf.get(CONF_CHARGER_PHASES) or 1)

    def energy_needed_kwh(self) -> float:
        soc = self.soc.soc
        cap = _f(self.conf, CONF_EV_CAPACITY_KWH)
        eff = max(0.5, min(1.0, _f(self.conf, CONF_EV_EFFICIENCY)))
        if soc is None or cap <= 0:
            return max(0.0, self.energy_target_kwh)
        return max(0.0, (self.target_soc - soc) / 100 * cap / eff)


@dataclass
class ApplianceRuntime:
    subentry_id: str
    name: str
    conf: dict
    adapter: ApplianceAdapter
    tracker: JobTracker
    job: Job | None = None
    learned: LearnedProfile = field(default_factory=LearnedProfile)
    finish_by: datetime | None = None
    auto_schedule: bool = False
    last_ready: bool = False

    def profile(self) -> RunProfile:
        default = RunProfile(
            _f(self.conf, CONF_DURATION_MIN) * 60,
            _f(self.conf, CONF_ENERGY_KWH),
            str(self.conf.get(CONF_PROFILE_SHAPE) or "uniform"),
        )
        return self.learned.profile(default) if self.conf.get(CONF_LEARN, True) else default

    @property
    def status(self) -> str:
        return self.job.status if self.job else JOB_IDLE


# ======================================================================= runtime


class HomeEMSRuntime:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.conf: dict[str, Any] = {**DEFAULTS, **entry.data, **entry.options}
        self.store: Store = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self.grid = GridConnection(
            phases=int(self.conf[CONF_PHASES]),
            fuse_a=_f(self.conf, CONF_FUSE_A),
            voltage=_f(self.conf, CONF_VOLTAGE),
            safety_margin_a=_f(self.conf, CONF_SAFETY_MARGIN_A),
            export_limit_w=float(self.conf[CONF_EXPORT_LIMIT_W]) if self.conf.get(CONF_EXPORT_LIMIT_W) else None,
        )
        max_age = _f(self.conf, CONF_GRID_MAX_AGE_S)
        self.grid_accurate = SignalBuffer(_f(self.conf, CONF_GRID_DELAY_S), max_age=max_age)
        self.grid_fast = (
            SignalBuffer(_f(self.conf, CONF_GRID_FAST_DELAY_S), max_age=10) if self.conf.get(CONF_GRID_FAST_POWER) else None
        )
        self.grid_channel = FusedChannel(self.grid_accurate, self.grid_fast)
        self.phase_accurate = [SignalBuffer(_f(self.conf, CONF_GRID_DELAY_S), max_age=max_age)
                               for _ in self.conf.get(CONF_PHASE_CURRENTS) or []]
        self.phase_fast = [SignalBuffer(_f(self.conf, CONF_GRID_FAST_DELAY_S), max_age=10)
                           for _ in self.conf.get(CONF_PHASE_CURRENTS_FAST) or []]
        self.phase_channels = [
            FusedChannel(acc, self.phase_fast[i] if i < len(self.phase_fast) else None)
            for i, acc in enumerate(self.phase_accurate)
        ]
        self.consumption = ConsumptionForecast(
            timezone=hass.config.time_zone,
            weekday_weight=_f(self.conf, CONF_WEEKDAY_WEIGHT),
            recent_weight=_f(self.conf, CONF_RECENT_WEIGHT),
            extra_pct=_f(self.conf, CONF_EXTRA_PCT),
            fallback_w=_f(self.conf, CONF_FALLBACK_W),
        )
        self.battery: BatteryRuntime | None = None
        self.chargers: dict[str, ChargerRuntime] = {}
        self.appliances: dict[str, ApplianceRuntime] = {}
        self._build_devices()

        self.hub_device_id: str | None = None  # set by async_setup_entry
        self.active = False  # write to devices (False = shadow mode)
        self.plan: PlanResult | None = None
        self.plan_error: str | None = None
        self.tariff: Tariff | None = None
        self.savings_total = 0.0
        self.status = "starting"
        self.grid_w: float | None = None
        self.free_current_a: float | None = None
        self.import_price: float | None = None
        self.export_price: float | None = None
        self.last_tick = 0.0
        self.last_plan_t = 0.0
        self._price_sig: tuple = ()
        self._replan_requested = True
        self._planning = False
        self._unsubs: list[CALLBACK_TYPE] = []
        self._listeners: list[Callable[[], None]] = []
        self._history_day: str | None = None
        self._price_ids = set(price_entity_ids(self.conf))
        self.price_profile: dict[int, float] = {}  # learned prices per quarter (type "current price")
        self._tick_lock = asyncio.Lock()

    # ------------------------------------------------------------- construction
    def _build_devices(self) -> None:
        for sub in self.entry.subentries.values():
            if sub.subentry_type == SUBENTRY_BATTERY and self.battery is None:
                self.battery = self._battery_runtime(sub)
            elif sub.subentry_type == SUBENTRY_CHARGER:
                self.chargers[sub.subentry_id] = self._charger_runtime(sub)
            elif sub.subentry_type == SUBENTRY_APPLIANCE:
                self.appliances[sub.subentry_id] = self._appliance_runtime(sub)

    def _battery_runtime(self, sub: ConfigSubentry) -> BatteryRuntime:
        conf = {**DEFAULTS, **sub.data}
        pi = ZeroGridController(PIConfig(
            kp=_f(self.conf, CONF_PI_KP), ki=_f(self.conf, CONF_PI_KI),
            max_step_w_per_s=_f(self.conf, CONF_PI_MAX_STEP), target_w=_f(self.conf, CONF_PI_TARGET),
            deadband_w=_f(self.conf, CONF_PI_DEADBAND),
            settle_s=max(_f(self.conf, CONF_SETTLE_S), _f(conf, CONF_RESPONSE_S) + _f(conf, CONF_MEASURE_DELAY_S)),
        ))
        return BatteryRuntime(sub.subentry_id, sub.title, conf, BatteryAdapter(self.hass, conf), pi)

    def _charger_runtime(self, sub: ConfigSubentry) -> ChargerRuntime:
        conf = {**DEFAULTS, **sub.data}
        limits = ChargerLimits(
            phases=int(conf[CONF_CHARGER_PHASES]), min_current_a=_f(conf, CONF_MIN_A),
            max_current_a=_f(conf, CONF_MAX_A), voltage=_f(self.conf, CONF_VOLTAGE),
        )
        cfg = CurrentControlConfig(
            safety_band_a=_f(conf, CONF_SAFETY_BAND_A), upscale_delay_s=_f(conf, CONF_UPSCALE_DELAY_S),
            response_s=_f(conf, CONF_RESPONSE_S) + _f(conf, CONF_MEASURE_DELAY_S),
            max_up_step_a=_f(conf, CONF_MAX_UP_STEP_A), start_delay_s=_f(conf, CONF_START_DELAY_S),
            stop_delay_s=_f(conf, CONF_STOP_DELAY_S),
        )
        rt = ChargerRuntime(
            sub.subentry_id, sub.title, conf, ChargerAdapter(self.hass, conf), CurrentController(limits, cfg),
            SocEstimator(_f(conf, CONF_EV_CAPACITY_KWH), _f(conf, CONF_EV_EFFICIENCY)),
            SignalBuffer(_f(conf, CONF_MEASURE_DELAY_S), max_age=120),
        )
        rt.target_soc = _f(conf, CONF_DEFAULT_TARGET_SOC)
        rt.departure = _parse_time(conf.get(CONF_DEFAULT_DEPARTURE), "07:00:00")
        return rt

    def _appliance_runtime(self, sub: ConfigSubentry) -> ApplianceRuntime:
        conf = {**DEFAULTS, **sub.data}
        tracker = JobTracker(TrackerConfig(
            confirm_timeout_s=_f(conf, CONF_CONFIRM_TIMEOUT_S), end_debounce_s=_f(conf, CONF_END_DEBOUNCE_S),
        ))
        rt = ApplianceRuntime(sub.subentry_id, sub.title, conf, ApplianceAdapter(self.hass, conf), tracker)
        rt.auto_schedule = bool(conf.get(CONF_AUTO_SCHEDULE))
        return rt

    # ------------------------------------------------------------- lifecycle
    async def async_start(self) -> None:
        await self._restore()
        entities = self._watched_entities()
        if entities:
            self._unsubs.append(async_track_state_change_event(self.hass, entities, self._on_state))
        interval = max(0.5, _f(self.conf, CONF_CONTROL_INTERVAL_S))
        self._unsubs.append(async_track_time_interval(self.hass, self._async_tick, timedelta(seconds=interval)))
        self._unsubs.append(async_track_time_interval(self.hass, self._async_save_periodic, timedelta(minutes=5)))
        self.entry.async_create_background_task(self.hass, self._async_initial(), f"{DOMAIN}_initial")

    async def _async_initial(self) -> None:
        await self.async_refresh_history()
        await self.async_plan()

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        await self._save()

    def _watched_entities(self) -> list[str]:
        ids = [self.conf.get(CONF_GRID_POWER), self.conf.get(CONF_GRID_FAST_POWER)]
        ids += list(self.conf.get(CONF_PHASE_CURRENTS) or []) + list(self.conf.get(CONF_PHASE_CURRENTS_FAST) or [])
        ids += price_entity_ids(self.conf)
        for ch in self.chargers.values():
            ids += [ch.conf.get(CONF_CHARGER_POWER)]
        return sorted({i for i in ids if i})

    # ------------------------------------------------------------- listeners
    @callback
    def async_add_listener(self, cb: Callable[[], None]) -> CALLBACK_TYPE:
        self._listeners.append(cb)

        def remove() -> None:
            if cb in self._listeners:
                self._listeners.remove(cb)

        return remove

    @callback
    def _notify(self) -> None:
        for cb in list(self._listeners):
            cb()

    @callback
    def _on_state(self, event: Event[EventStateChangedData]) -> None:
        """Feed fast-changing meters between ticks; detect new prices."""
        entity_id = event.data["entity_id"]
        if entity_id in self._price_ids:
            sig = price_signature(self.hass, self.conf)
            if sig != self._price_sig:
                self._price_sig = sig
                self.request_replan()
            return
        self._sample(time.time())

    def request_replan(self) -> None:
        self._replan_requested = True

    # ------------------------------------------------------------- sampling
    def _sample(self, now: float) -> None:
        def add(buf: SignalBuffer, entity_id: str | None, kind: str, invert: bool = False) -> None:
            if not entity_id:
                return
            state = self.hass.states.get(entity_id)
            value = read(self.hass, entity_id, kind)
            t = reported_at(state)
            if value is None or t is None:
                return
            last = buf.last()
            if last is not None and t <= last.t:
                return
            buf.add(min(t, now), -value if invert else value)

        invert = bool(self.conf.get(CONF_GRID_POWER_INVERT))
        add(self.grid_accurate, self.conf.get(CONF_GRID_POWER), "power", invert)
        if self.grid_fast is not None:
            add(self.grid_fast, self.conf.get(CONF_GRID_FAST_POWER), "power", invert)
        for buf, ent in zip(self.phase_accurate, self.conf.get(CONF_PHASE_CURRENTS) or []):
            add(buf, ent, "current")
        for buf, ent in zip(self.phase_fast, self.conf.get(CONF_PHASE_CURRENTS_FAST) or []):
            add(buf, ent, "current")
        for ch in self.chargers.values():
            add(ch.power_buffer, ch.conf.get(CONF_CHARGER_POWER), "power")

    def _voltage(self) -> float:
        v = read(self.hass, self.conf.get(CONF_VOLTAGE_ENTITY))
        return v if v is not None and 150 <= v <= 270 else self.grid.voltage

    def _phase_currents(self, now: float, grid_w: float) -> list[float]:
        if self.phase_channels and all(c.fresh(now) for c in self.phase_channels):
            values = [c.value(now) for c in self.phase_channels]
            if all(v is not None for v in values):
                return [abs(v) for v in values]  # type: ignore[arg-type]
        return self.grid.phase_currents_from_power(grid_w, self._voltage())

    # ------------------------------------------------------------- control loop
    async def _async_tick(self, _now: datetime | None = None) -> None:
        if self._tick_lock.locked():
            return
        async with self._tick_lock:
            try:
                await self._tick(time.time())
            except Exception:  # noqa: BLE001 - never let the loop die
                _LOGGER.exception("HomeEMS control step failed")
                self.status = "error"
            if self._replan_requested and not self._planning:
                self.entry.async_create_background_task(self.hass, self.async_plan(), f"{DOMAIN}_plan")
            elif time.time() - self.last_plan_t > _f(self.conf, CONF_PLAN_INTERVAL_S) and not self._planning:
                self.entry.async_create_background_task(self.hass, self.async_plan(), f"{DOMAIN}_plan")
            self._notify()

    async def _tick(self, now: float) -> None:
        dt = min(5.0, now - self.last_tick) if self.last_tick else 0.0
        self.last_tick = now
        self._sample(now)
        if self.tariff is not None:
            prices = self.tariff.prices(now)
            self.import_price, self.export_price = prices if prices else (None, None)
        fresh = self.grid_channel.fresh(now)
        grid_w = self.grid_channel.value(now) if fresh else None
        self.grid_w = grid_w
        if grid_w is None:
            self.status = "no_grid_measurement"
            await self._safe_state()
            return
        phase_i = self._phase_currents(now, grid_w)
        self.free_current_a = min(self.grid.headroom_a(phase_i)) if phase_i else None
        self.status = "active" if self.active else "shadow"

        battery_w = await self._control_battery(now, grid_w, phase_i)
        for ch in self.chargers.values():
            await self._control_charger(now, ch, grid_w, phase_i, battery_w)
        for app in self.appliances.values():
            await self._control_appliance(now, app)
        self._bookkeeping(now, dt, grid_w, battery_w)

    async def _safe_state(self) -> None:
        """Stale grid data: battery to 0 W, chargers to their minimum current."""
        if not self.active:
            return
        if self.battery is not None:
            self.battery.setpoint_w = 0.0
            self.battery.pi.state = None
            await self.battery.adapter.async_set(0.0)
        for ch in self.chargers.values():
            if ch.controller.current_a > 0:
                ch.controller.current_a = ch.controller.limits.min_current_a
                ch.current_a = ch.controller.current_a
                await ch.adapter.async_apply(ch.current_a)

    # ------------------------------------------------------------- battery
    def _protected_load_w(self) -> float:
        load = 0.0
        for ch in self.chargers.values():
            if not ch.conf.get(CONF_BATTERY_MAY_SUPPLY):
                load += ch.adapter.power_w() or 0.0
        for app in self.appliances.values():
            if app.conf.get(CONF_PROTECTED) and app.status == JOB_RUNNING:
                load += app.adapter.power_w() or 0.0
        return load

    async def _control_battery(self, now: float, grid_w: float, phase_i: list[float]) -> float:
        bat = self.battery
        if bat is None:
            return 0.0
        r = bat.adapter.reading()
        measured = r.power_w if r.power_w is not None else (r.setpoint_w or 0.0)
        if now - bat.last_watchdog > 30:
            bat.last_watchdog = now
            if self.active and bat.mode != "off":
                msg = await bat.adapter.async_watchdog(now)
                if msg:
                    bat.last_message = msg
                    self.hass.bus.async_fire(f"{DOMAIN}_event", {"type": "battery_mode_restored", "message": msg})
        if r.soc is None:
            bat.decision = BatteryDecision("off", 0.0, reason="soc_unknown")
            bat.setpoint_w = 0.0
            if self.active:
                await bat.adapter.async_set(0.0)
            return measured
        slot = self.plan.battery.slot_at(now) if self.plan and self.plan.battery and self.plan.battery.valid else None
        free_w = min(self.grid.headroom_a(phase_i)) * self._voltage() * self.grid.phases if phase_i else 0.0
        fast_ev_w = sum(
            ch.controller.power_for_amps(ch.wanted_a) - (ch.adapter.power_w() or 0.0)
            for ch in self.chargers.values() if ch.mode == EV_MODE_FAST and ch.connected
        )
        headroom = max(0.0, free_w + max(0.0, measured) - max(0.0, fast_ev_w))
        inputs = BatteryInputs(
            mode=bat.mode, soc=r.soc, min_soc=r.min_soc, max_soc=r.max_soc,
            max_charge_w=r.max_charge_w, max_discharge_w=r.max_discharge_w,
            plan_action=slot.action if slot else None, plan_battery_w=slot.battery_w if slot else None,
            plan_valid=slot is not None, grid_headroom_w=headroom,
            current_import_price=self.import_price, avg_charge_cost=bat.ledger.average,
            roundtrip_efficiency=_f(bat.conf, CONF_CHARGE_EFF) * _f(bat.conf, CONF_DISCHARGE_EFF_HIGH),
            economic_gate=bool(self.conf.get(CONF_ECONOMIC_GATE)), protected_load_w=self._protected_load_w(),
        )
        decision = decide(inputs)
        bat.decision = decision
        if decision.kind == "off":
            setpoint = 0.0
            bat.pi.state = None
        elif decision.kind == "fixed":
            setpoint = decision.setpoint_w
            bat.pi.state = None  # restart bumpless from 0 when leaving forced charging
        else:
            feedback = r.setpoint_w if r.setpoint_w is not None else measured
            if bat.pi.state is None and bat.setpoint_w > 0:
                # leaving forced grid charging: start the PI from 0 W, not from the charge power
                bat.pi.reset(now, 0.0)
            setpoint = bat.pi.step(
                now, grid_w, feedback, decision.max_charge_w, decision.max_discharge_w, decision.target_w,
            )
        bat.setpoint_w = setpoint
        if self.active:
            await bat.adapter.async_set(setpoint)
        return measured

    # ------------------------------------------------------------- chargers
    async def _control_charger(
        self, now: float, ch: ChargerRuntime, grid_w: float, phase_i: list[float], battery_w: float
    ) -> None:
        ch.connected = ch.adapter.connected()
        soc, reported = ch.adapter.soc()
        ch.soc.reading(now, soc, reported)
        ch.soc.meter(ch.adapter.energy_kwh())
        power = ch.adapter.power_w()
        ch.soc.power(now, power)
        if not ch.connected or ch.mode == EV_MODE_OFF:
            ch.wanted_a, ch.reason = 0.0, "not_connected" if not ch.connected else "mode_off"
            new = ch.controller.step(now, free_a=self._free_for_charger(now, ch, phase_i), wanted_a=0.0)
            await self._apply_charger(ch, new)
            return
        v = self._voltage()
        per_amp_w = v * ch.phases
        charger_w = power or 0.0
        # solar surplus available to the car (+ what the battery is absorbing, if the car has priority)
        grid_without_car = grid_w - charger_w
        surplus = -grid_without_car
        if ch.conf.get(CONF_EV_SOLAR_PRIORITY):
            surplus += max(0.0, battery_w)
        solar_a = max(0.0, surplus) / per_amp_w
        lim = ch.controller.limits
        cur_soc = ch.soc.soc
        target_reached = cur_soc is not None and cur_soc >= ch.target_soc - 0.2
        below_min = cur_soc is not None and ch.min_soc > 0 and cur_soc < ch.min_soc
        if below_min:
            wanted, reason = lim.max_current_a, "below_min_soc"
        elif ch.mode == EV_MODE_SOLAR:
            wanted, reason = (0.0, "full") if cur_soc is not None and cur_soc >= 99.5 else (solar_a, "solar")
        elif ch.mode == EV_MODE_MIN_SOLAR:
            wanted, reason = max(lim.min_current_a, solar_a), "min_solar"
        elif target_reached:
            wanted, reason = 0.0, "target_reached"
        elif ch.mode in (EV_MODE_NORMAL, EV_MODE_FAST):
            wanted, reason = lim.max_current_a, ch.mode
        else:  # smart
            planned_w = next((w for s, e, w in ch.plan_power if s <= now < e), 0.0)
            planned_a = math.ceil(planned_w / per_amp_w) if planned_w > 0 else 0.0
            if planned_a and planned_a < lim.min_current_a:
                planned_a = lim.min_current_a
            wanted = max(planned_a, solar_a if solar_a >= lim.min_current_a else 0.0)
            reason = "planned" if planned_a else ("solar" if wanted else "waiting_for_cheap_slot")
        ch.wanted_a, ch.reason = wanted, reason
        free = self._free_for_charger(now, ch, phase_i)
        new = ch.controller.step(now, free_a=free, wanted_a=wanted)
        await self._apply_charger(ch, new)

    def _free_for_charger(self, now: float, ch: ChargerRuntime, phase_i: list[float]) -> float:
        """Free current on the charger's phases, excluding what the charger draws itself.

        The charger's own current is read at the moment the grid meter
        describes (delay compensation), so a lagging meter does not create
        a phantom load step.
        """
        if not phase_i:
            return 0.0
        moment = now - self.grid_accurate.delay
        own_w = ch.power_buffer.at(moment)
        if own_w is None:
            own_w = ch.adapter.power_w() or 0.0
        own_a = max(0.0, own_w) / (self._voltage() * ch.phases)
        if ch.phases >= len(phase_i):
            phases = range(len(phase_i))
        else:
            first = max(0, min(len(phase_i) - 1, int(ch.conf.get(CONF_CHARGER_PHASE) or 1) - 1))
            phases = range(first, first + 1)
        return min(self.grid.limit_a - (phase_i[p] - own_a) for p in phases)

    async def _apply_charger(self, ch: ChargerRuntime, amps: float) -> None:
        ch.current_a = amps
        if self.active:
            await ch.adapter.async_apply(amps)

    # ------------------------------------------------------------- appliances
    async def _control_appliance(self, now: float, app: ApplianceRuntime) -> None:
        ready = app.adapter.ready()
        if app.auto_schedule and ready and not app.last_ready and (app.job is None or app.job.status not in ACTIVE_STATES):
            await self.async_schedule(app.subentry_id)
        app.last_ready = ready
        job = app.job
        if job is None or job.status not in ACTIVE_STATES:
            return
        before = job.status
        command = app.tracker.step(job, TrackerInputs(now, ready, app.adapter.running(), app.adapter.power_w()))
        if command == "start":
            if self.active:
                # re-check right before writing: still ready and still this job
                if app.adapter.ready() and app.job is job:
                    try:
                        await app.adapter.async_start()
                    except Exception as err:  # noqa: BLE001
                        job.status, job.message = "failed", str(err)
            else:
                job.message = "shadow_mode_not_started"
        elif command == "stop" and self.active:
            await app.adapter.async_finish()
        if job.status == JOB_DONE and before != JOB_DONE and job.started_t and job.ended_t:
            app.learned.add(job.measured_kwh, job.ended_t - job.started_t, job.curve_w)
        if job.status != before:
            self.hass.bus.async_fire(f"{DOMAIN}_event", {
                "type": "appliance_status", "appliance": app.name, "status": job.status, "message": job.message,
            })
            self.request_replan()
            self._schedule_save()

    async def async_schedule(
        self, subentry_id: str, finish_by: datetime | None = None, earliest: datetime | None = None,
        duration_min: float | None = None, energy_kwh: float | None = None,
    ) -> Job:
        app = self.appliances[subentry_id]
        now = dt_util.now()
        if finish_by is None:
            finish_by = app.finish_by if app.finish_by and app.finish_by > now else None
        if finish_by is None:
            finish_by = next_occurrence(_parse_time(app.conf.get(CONF_DEFAULT_FINISH), "07:00:00"), now)
        max_ahead = timedelta(hours=_f(app.conf, CONF_MAX_AHEAD_H))
        finish_by = min(finish_by, now + max_ahead)
        prof = app.profile()
        job = Job(
            job_id=uuid.uuid4().hex[:8],
            earliest_start=(earliest or now).timestamp(),
            finish_by=finish_by.timestamp(),
            duration_s=(duration_min * 60) if duration_min else prof.duration_s,
            energy_kwh=energy_kwh or prof.energy_kwh,
            status=JOB_WAITING,
        )
        app.job = job
        app.tracker = JobTracker(app.tracker.config)
        self.request_replan()
        await self.async_plan()
        self._schedule_save()
        self._notify()
        return job

    async def async_cancel(self, subentry_id: str) -> None:
        app = self.appliances[subentry_id]
        if app.job and app.job.status in ACTIVE_STATES:
            if app.job.status in (JOB_RUNNING, JOB_STARTING) and self.active:
                await app.adapter.async_cancel_running()
            app.job.status = JOB_CANCELLED
        self.request_replan()
        self._schedule_save()
        self._notify()

    # ------------------------------------------------------------- bookkeeping
    def _bookkeeping(self, now: float, dt: float, grid_w: float, battery_w: float) -> None:
        if dt <= 0 or self.import_price is None:
            return
        imp, exp = self.import_price, self.export_price if self.export_price is not None else 0.0

        def cost(g: float) -> float:
            return g * (imp if g > 0 else exp)

        without = grid_w - battery_w
        self.savings_total += (cost(without) - cost(grid_w)) * dt / 3_600_000
        bat = self.battery
        if bat is None:
            return
        kwh = abs(battery_w) * dt / 3_600_000
        if battery_w > 0:
            surplus = max(0.0, -without)
            solar_part = min(battery_w, surplus) / battery_w
            bat.ledger.charge(kwh * solar_part, exp)
            bat.ledger.charge(kwh * (1 - solar_part), imp)
        elif battery_w < 0:
            bat.ledger.discharge(kwh)

    # ------------------------------------------------------------- history
    async def async_refresh_history(self) -> None:
        """Daily: learned price pattern (current-price tariff) and the consumption profile."""
        if tariff_type(self.conf) == TARIFF_CURRENT:
            self.price_profile = await price_profile(
                self.hass, self.conf.get(CONF_PRICE_ENTITY), int(_f(self.conf, CONF_PRICE_HISTORY_DAYS)))
        tz_now = dt_util.now()
        self._history_day = tz_now.date().isoformat()  # once a day, also when there is nothing to read
        days = int(_f(self.conf, CONF_HISTORY_DAYS))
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
            if self.battery is not None:
                bc = self.battery.conf
                if bc.get(CONF_BATTERY_POWER):
                    # signed sensor, + = charge (charging is not house load); inverted: + = discharge
                    (add if bc.get(CONF_BATTERY_POWER_INVERT) else sub).append(bc[CONF_BATTERY_POWER])
                else:
                    if bc.get(CONF_CHARGE_POWER):
                        sub.append(bc[CONF_CHARGE_POWER])
                    if bc.get(CONF_DISCHARGE_POWER):
                        add.append(bc[CONF_DISCHARGE_POWER])
        if self.conf.get(CONF_HOUSE_EXCLUDE_PLANNED, True):
            sub += [c.conf[CONF_CHARGER_POWER] for c in self.chargers.values() if c.conf.get(CONF_CHARGER_POWER)]
            sub += [a.conf[CONF_POWER_ENTITY] for a in self.appliances.values() if a.conf.get(CONF_POWER_ENTITY)]
        if not add:
            return
        stats = await hourly_means(self.hass, list({*add, *sub}), start, end)
        base = stats.get(add[0], {})
        rows = []
        for ts in base:
            total = 0.0
            ok = True
            for ent in add:
                v = stats.get(ent, {}).get(ts)
                if v is None:
                    ok = False
                    break
                total += v
            if not ok:
                continue
            for ent in sub:
                total -= stats.get(ent, {}).get(ts, 0.0)
            rows.append((ts, max(0.0, total)))
        self.consumption.load_history(rows)
        self._history_day = end.date().isoformat()
        _LOGGER.debug("Loaded %s hourly history rows for the consumption forecast", len(rows))

    # ------------------------------------------------------------- planning
    def _battery_spec(self) -> BatterySpec | None:
        bat = self.battery
        if bat is None:
            return None
        r = bat.adapter.reading()
        if r.soc is None or not r.capacity_kwh:
            return None
        lo, hi = _f(bat.conf, CONF_DISCHARGE_EFF_LOW), _f(bat.conf, CONF_DISCHARGE_EFF_HIGH)
        return BatterySpec(
            capacity_kwh=r.capacity_kwh, soc=r.soc, min_soc=r.min_soc, max_soc=r.max_soc,
            max_charge_w=r.max_charge_w, max_discharge_w=r.max_discharge_w,
            charge_efficiency=_f(bat.conf, CONF_CHARGE_EFF),
            discharge_efficiency=((r.max_discharge_w * 0.2, lo), (r.max_discharge_w, hi)),
            allow_grid_charge=bool(bat.conf.get(CONF_ALLOW_GRID_CHARGE, True)),
            allow_export=bool(bat.conf.get(CONF_ALLOW_EXPORT)),
            wear_cost=_f(bat.conf, CONF_WEAR_COST),
            terminal_factor=_f(self.conf, CONF_TERMINAL_FACTOR),
        )

    def _ev_inputs(self, now: float) -> list[EVInput]:
        out = []
        local_now = dt_util.now()
        for ch in self.chargers.values():
            if not ch.connected or ch.mode == EV_MODE_OFF:
                continue
            lim = ch.controller.limits
            v = self._voltage()
            min_w, max_w = lim.min_current_a * v * ch.phases, lim.max_current_a * v * ch.phases
            needed = ch.energy_needed_kwh()
            solar_only = ch.mode in (EV_MODE_SOLAR,)
            if ch.mode in (EV_MODE_NORMAL, EV_MODE_FAST):
                deadline = now + needed / max(0.1, max_w / 1000) * 3600 * 1.05 + 900
            elif ch.mode == EV_MODE_SMART:
                deadline = next_occurrence(ch.departure, local_now).timestamp()
            else:
                deadline = None
            if ch.mode == EV_MODE_SOLAR:
                needed = max(needed, (100 - (ch.soc.soc or 0)) / 100 * _f(ch.conf, CONF_EV_CAPACITY_KWH))
            out.append(EVInput(
                ch.subentry_id, EVPlanRequest(needed, deadline, min_w, max_w, solar_only),
                protected=not ch.conf.get(CONF_BATTERY_MAY_SUPPLY),
            ))
        return out

    def _appliance_inputs(self, now: float) -> list[ApplianceInput]:
        out = []
        for app in self.appliances.values():
            job = app.job
            if job is None or job.status not in ACTIVE_STATES:
                continue
            prof = app.profile()
            prof = RunProfile(job.duration_s, job.energy_kwh, prof.shape, prof.curve_w)
            locked = job.status in (JOB_RUNNING, JOB_STARTING) or (
                job.planned_start is not None and job.planned_start - now < 300
            )
            if job.status in (JOB_RUNNING, JOB_STARTING) and job.started_t:
                job.planned_start = job.started_t
            out.append(ApplianceInput(app.subentry_id, job, prof, bool(app.conf.get(CONF_PROTECTED)), locked))
        return out

    async def async_plan(self) -> None:
        if self._planning:
            self._replan_requested = True
            return
        self._planning = True
        self._replan_requested = False
        try:
            now = time.time()
            if self._history_day != dt_util.now().date().isoformat():
                await self.async_refresh_history()
                self._history_day = dt_util.now().date().isoformat()
            self.tariff = build_tariff(self.hass, self.conf, now, self.price_profile)
            self._price_sig = price_signature(self.hass, self.conf)
            solar = await build_solar(self.hass, self.conf)
            for ch in self.chargers.values():
                ch.connected = ch.adapter.connected()
            cfg = PlannerConfig(
                slot_s=_f(self.conf, CONF_SLOT_MINUTES) * 60, max_horizon_s=_f(self.conf, CONF_HORIZON_H) * 3600,
            )
            args = (now, self.tariff, self.consumption, solar, self.grid, self._battery_spec(),
                    self._ev_inputs(now), self._appliance_inputs(now), cfg)
            result: PlanResult = await self.hass.async_add_executor_job(make_plan, *args)
        except Exception as err:  # noqa: BLE001
            _LOGGER.exception("Planning failed")
            self.plan_error = str(err)
            return
        finally:
            self._planning = False
            self.last_plan_t = time.time()
        self.plan = result
        self.plan_error = None if result.valid else result.reason
        self._apply_plan(result)
        self._notify()

    def _apply_plan(self, plan: PlanResult) -> None:
        for ch in self.chargers.values():
            evp = plan.ev.get(ch.subentry_id)
            if evp is None:
                ch.plan_power, ch.planned_kwh, ch.shortfall_kwh, ch.next_start = [], 0.0, 0.0, None
                continue
            ch.plan_power = [(s.start, s.end, w) for s, w in zip(plan.slots, evp.power_by_slot) if w > 0]
            ch.planned_kwh, ch.shortfall_kwh = evp.energy_kwh, evp.shortfall_kwh
            ch.next_start = ch.plan_power[0][0] if ch.plan_power else None
        for app in self.appliances.values():
            job = app.job
            if job is None or job.status != JOB_WAITING:
                continue
            result = plan.appliances.get(app.subentry_id)
            if result is None:
                continue  # locked: keep the planned start
            best, first = result
            if best is None:
                job.planned_start, job.message = None, "no_feasible_start"
            else:
                job.planned_start, job.planned_cost = best.start, best.cost
                job.cost_if_now = first.cost if first else None
                job.message = None

    # ------------------------------------------------------------- state & storage
    async def _restore(self) -> None:
        data = await self.store.async_load() or {}
        self.active = bool(data.get("active", False))
        self.savings_total = float(data.get("savings_total", 0.0))
        if self.battery is not None:
            b = data.get("battery", {})
            self.battery.mode = b.get("mode", MODE_AUTO)
            led = b.get("ledger") or {}
            self.battery.ledger = ChargeCostLedger(led.get("energy_kwh", 0.0), led.get("cost", 0.0))
        for sid, ch in self.chargers.items():
            c = (data.get("chargers") or {}).get(sid, {})
            ch.mode = c.get("mode", ch.mode)
            ch.target_soc = c.get("target_soc", ch.target_soc)
            ch.min_soc = c.get("min_soc", ch.min_soc)
            ch.energy_target_kwh = c.get("energy_target_kwh", ch.energy_target_kwh)
            if c.get("departure"):
                ch.departure = _parse_time(c["departure"], "07:00:00")
            ch.soc.restore(c.get("soc") or {})
        for sid, app in self.appliances.items():
            a = (data.get("appliances") or {}).get(sid, {})
            if a.get("job"):
                app.job = Job.from_dict(a["job"])
            app.learned.runs = a.get("learned", [])
            app.auto_schedule = a.get("auto_schedule", app.auto_schedule)
            if a.get("finish_by"):
                app.finish_by = dt_util.parse_datetime(a["finish_by"])

    def _data(self) -> dict:
        return {
            "active": self.active,
            "savings_total": self.savings_total,
            "battery": {"mode": self.battery.mode, "ledger": self.battery.ledger.as_dict()} if self.battery else {},
            "chargers": {
                sid: {"mode": ch.mode, "target_soc": ch.target_soc, "min_soc": ch.min_soc,
                      "energy_target_kwh": ch.energy_target_kwh, "departure": ch.departure.isoformat(),
                      "soc": ch.soc.to_dict()}
                for sid, ch in self.chargers.items()
            },
            "appliances": {
                sid: {"job": app.job.to_dict() if app.job else None, "learned": app.learned.runs,
                      "auto_schedule": app.auto_schedule,
                      "finish_by": app.finish_by.isoformat() if app.finish_by else None}
                for sid, app in self.appliances.items()
            },
        }

    @callback
    def _schedule_save(self) -> None:
        self.store.async_delay_save(self._data, 10)

    async def _save(self) -> None:
        await self.store.async_save(self._data())

    async def _async_save_periodic(self, _now: datetime | None = None) -> None:
        self._schedule_save()

    # ------------------------------------------------------------- setters used by entities/services
    async def async_set_active(self, active: bool) -> None:
        self.active = active
        if not active:
            # leave devices in a neutral state
            if self.battery is not None:
                await self.battery.adapter.async_stop()
        self._schedule_save()
        self._notify()

    def set_battery_mode(self, mode: str) -> None:
        if self.battery is not None:
            self.battery.mode = mode
            self.battery.pi.state = None
            self.request_replan()
            self._schedule_save()
            self._notify()

    def update_charger(self, subentry_id: str, **values: Any) -> None:
        ch = self.chargers[subentry_id]
        for key, value in values.items():
            if key == "manual_soc":
                ch.soc.manual(time.time(), float(value))
            else:
                setattr(ch, key, value)
        self.request_replan()
        self._schedule_save()
        self._notify()

    def update_appliance(self, subentry_id: str, **values: Any) -> None:
        app = self.appliances[subentry_id]
        for key, value in values.items():
            setattr(app, key, value)
        self._schedule_save()
        self._notify()
