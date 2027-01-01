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
from functools import partial
from collections import deque
from collections.abc import Awaitable, Callable, Iterable
from datetime import datetime, timedelta
import logging
import time
from typing import Any

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .adapters import distance_km, read, reported_at
from .adapters.appliance import ApplianceAdapter
from .adapters.battery import BatteryAdapter
from .adapters.fleet import FLEET_KEY, BatteryFleet, FleetMember
from .adapters.charger import CHARGING_W, ChargerAdapter
from .adapters.flexload import FlexLoadAdapter
from .adapters import price_source
from .adapters.sources import price_entity_ids, price_signature, tariff_type
from .const import (
    CONF_EV_HARD_LIMIT, CONF_RESERVE_MODE, CONF_SURPLUS_DELAY_S, CONF_PHASE_ESTIMATE, PHASE_EVEN, PHASE_WORST,
    CONF_EV_CALENDAR, CONF_EV_CALENDAR_URL, TARGET_KM, TARGET_UNITS, GOAL_SOURCES, DEPARTURE_DATE, DEPARTURE_MAX_DAYS,
    DEPARTURE_DAYS, DEPARTURE_NEXT, CONF_GRID_FAST_INVERT, CONF_SETPOINT_INVERT, CONF_CONTROL_TYPE,
    CONF_WRITE_MIN_INTERVAL_S, CONF_WRITE_MIN_DELTA_W, CONF_MAX_CHARGE_W, CONF_MAX_DISCHARGE_W, with_old_choices,
    CONF_DEBUG_TAB, CONF_TECH_LOG, CONF_PI_FAST_STEP, SOLAR_KEYS, SUBENTRY_SOLAR, CONF_IMPORT_LIMIT_W, CONF_NAME,
    CONF_ALLOW_EXPORT, CONF_TRADE_MIN_MARGIN, CONF_TRADE_RESERVE_SOC, CONF_ALLOW_GRID_CHARGE, CONF_AUTO_SCHEDULE,
    CONF_BATTERY_POWER, CONF_BATTERY_POWER_INVERT, CONF_CHARGE_POWER, CONF_CHARGER_PHASES, CONF_PHASE_ENTITY,
    CONF_PHASE_INTERVAL_MIN, CONF_GRID_GUARD, CONF_BATTERY_PHASE, CONF_BATTERY_DELAY_S, CONF_BATTERY_FAST_DELAY_S,
    CONF_BATTERY_FAST_POWER, CONF_SOLAR_DELAY_S, CONF_SOLAR_FAST_DELAY_S, CONF_SOLAR_FAST_POWER, CONF_GRID_GUARD_A,
    CONF_GUARD_REFILL, CONF_GUARD_REFILL_LOW, CONF_GUARD_REFILL_TO, GRID_GUARD_OVER_A, CONF_CHARGER_POWER,
    CONF_CONFIRM_TIMEOUT_S, CONF_CONTROL_INTERVAL_S, CONF_DEFAULT_DEPARTURE, CONF_DEFAULT_TARGET_SOC,
    CONF_DISCHARGE_POWER, CONF_END_DEBOUNCE_S, CONF_EV_CAPACITY_KWH, CONF_EV_EFFICIENCY, CONF_EXPORT_LIMIT_W,
    CONF_EXTRA_PCT, CONF_FALLBACK_W, CONF_FUSE_A, CONF_GRID_DELAY_S, CONF_GRID_FAST_DELAY_S, CONF_GRID_FAST_POWER,
    CONF_GRID_MAX_AGE_S, CONF_GRID_POWER, CONF_GRID_POWER_INVERT, CONF_HISTORY_DAYS, CONF_MAX_A, CONF_MAX_AHEAD_H, CONF_MAX_UP_STEP_A,
    CONF_MEASURE_DELAY_S, CONF_MIN_A, CONF_PHASE_CURRENTS, CONF_PHASE_CURRENTS_FAST, CONF_PHASES, CONF_PI_DEADBAND,
    CONF_PI_KI, CONF_PI_KP, CONF_PI_MAX_STEP, CONF_PI_TARGET, CONF_PLAN_INTERVAL_S, CONF_RECENT_WEIGHT,
    CONF_RESPONSE_S, CONF_SAFETY_BAND_A, CONF_SAFETY_MARGIN_A, CONF_SETTLE_S, CONF_SOLAR_POWER, CONF_START_DELAY_S,
    CONF_CURRENT_ENTITY, CONF_ENABLE_ENTITY, TARIFF_SERVICE,
    CONF_STOP_CURRENT_A, CONF_STOP_DELAY_S, CONF_UPSCALE_DELAY_S, CONF_VOLTAGE, CONF_VOLTAGE_ENTITY,
    CONF_WEEKDAY_WEIGHT, DEFAULTS, DOMAIN, STORAGE_VERSION, SUBENTRY_APPLIANCE, SUBENTRY_BATTERY, KIND_MONITOR, KIND_HYBRID,
    CONF_VOICE,
    SUBENTRY_CHARGER, SUBENTRY_VEHICLE, CONF_VEHICLE_CHARGER, CONF_VEHICLE_TAG, CONF_VEHICLE_TAG_ENTITY,
    CONF_EV_CAPACITY_ENTITY, CONF_EV_RANGE_ENTITY, CONF_COMFORT_TEMP, CONF_DAILY_HOURS, CONF_KIND, CONF_MIN_OFF_MIN,
    CONF_MIN_ON_MIN, KIND_DEFAULTS, KIND_PROGRAM, CONF_SETPOINT_ENTITY,
)
from .core.appliance import JOB_WAITING, JobTracker, TrackerConfig, replaceable
from .core.battery_control import PIConfig, ZeroGridController
from .core.autotune import Gains, LoopTuner
from .core.solar import SolarForecast, SolarLearner, SourceTracker
from .debug import DebugMonitor
from .core.grid_guard import GridGuard
from .core.guard_refill import GuardRefill
from .core.report import EnergyLedger
from .core.sensor_check import GridResponseCheck
from .core.consumption import ConsumptionForecast, ConsumptionSettings
from .core.flexload import (
    LEVEL_FREE, LEVEL_LEGIONELLA, LEVEL_NORMAL, LEVEL_OFF, LEVEL_SURPLUS, RUN_LEVELS, SwitchInputs, switch_decision,
)
from .ev_notify import EvNotifier
from .extras import Extras
from .techlog import TechLog, log_folder
from .core.ev import (
    EV_MODE_OFF, ChargerLimits, CurrentControlConfig, CurrentController, SocEstimator, CarRange, vehicle_tags,
)
from .core.notices import NoticeBoard
from .core.grid import GridConnection, PhaseSign
from .core.autoconf import HouseMeterJudge, LagLearner, config_signature
from . import ownership
from .profiles import ProfileManager
from .sun_only import SunOnly
from .hybrid import STEER_KEYS, HybridHeat
from .voice import Voice
from .v2x import ChargerV2X, v2x_on
from .core.phases import PhaseSwitcher
from .core.price_forecast import PriceForecaster
from .core.curtail import SunProbe
from .core.measurement import CLOCK_BACK_S, FusedChannel, SignalBuffer
from .core.planner import PlanResult
from .core.response_test import ResponseTest
from .core.tariff import Tariff
from .parts.battery import BatteryPart
from .parts.battery_facts import BatteryFactsPart
from .parts.chargers import ChargerPart
from .parts.device_tests import DeviceTestPart
from .parts.history import HistoryPart
from .parts.loads import LoadPart
from .parts.notices import NoticePart
from .parts.overload import OverloadPart
from .parts.planning import PlanningPart
from .parts.reports import ReportPart
from .parts.solar_limit import SolarLimitPart
from .parts.storage import StoragePart
from .parts.trips import TripPart
from .parts.common import (
    ApplianceRuntime, BatteryRuntime, CAR_HAS_ENOUGH, CONTROL_FAILS, ChargerRuntime, FlexRuntime, GRID_GRACE_S, GRID_START_S,
    HA_STOP_WAIT_S, HISTORY_RETRY_S, LEAVE_RETRY_MAX_S, LEAVE_RETRY_S, MonitorRuntime, OVERLOAD_CONFIRM_S, OVERLOAD_HARD_A,
    RESPONSE_TEST_MAX_S, SAFE_BAT_RESIDUAL_W, SAFE_BAT_RETRIES, STEP_RETRY_MAX_S, STEP_RETRY_S, STEP_WAIT_S,
    STOP_WAIT_S, TRIP_INITIAL_WAIT_S, VehicleRuntime, legionella_guard, WRITE_WAIT_S, _export_limit, _f, _parse_time,
)

_LOGGER = logging.getLogger(__name__)


class HomeEMSRuntime(
    BatteryPart, DeviceTestPart, BatteryFactsPart, HistoryPart, ChargerPart, LoadPart, SolarLimitPart, OverloadPart,
    PlanningPart, NoticePart, TripPart, ReportPart, StoragePart,
):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.conf: dict[str, Any] = {**DEFAULTS, **with_old_choices({**entry.data, **entry.options})}
        solar = next((s for s in entry.subentries.values() if s.subentry_type == SUBENTRY_SOLAR), None)
        if solar is not None:  # the solar panels' own settings
            for key in SOLAR_KEYS:
                self.conf.pop(key, None)
                if key in DEFAULTS:
                    self.conf[key] = DEFAULTS[key]
            self.conf.update({k: v for k, v in solar.data.items() if k in SOLAR_KEYS})
        self.store: Store = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        # the energy per hour of every day (for the history tab): large, so apart and saved less often
        self.day_store: Store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.days")
        self._days_saved = 0.0
        self.grid = GridConnection(
            phases=int(self.conf[CONF_PHASES]),
            fuse_a=_f(self.conf, CONF_FUSE_A),
            voltage=_f(self.conf, CONF_VOLTAGE),
            safety_margin_a=_f(self.conf, CONF_SAFETY_MARGIN_A),
            export_limit_w=_export_limit(self.conf.get(CONF_EXPORT_LIMIT_W)),
            import_limit_w=_f(self.conf, CONF_IMPORT_LIMIT_W) or None,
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
        # solar power, with an optional fast meter
        self.solar_accurate = SignalBuffer(_f(self.conf, CONF_SOLAR_DELAY_S))
        self.solar_channel = (
            FusedChannel(self.solar_accurate, SignalBuffer(_f(self.conf, CONF_SOLAR_FAST_DELAY_S), max_age=10))
            if self.conf.get(CONF_SOLAR_FAST_POWER) and self.conf.get(CONF_SOLAR_POWER) else None
        )
        # one channel per phase, from the meters really set for it: the calibrated meter with its fast one, or a fast
        # meter alone (as its own source: only fast sensors set must still guard the phases, not be ignored)
        if self.phase_accurate:
            self.phase_channels = [
                FusedChannel(acc, self.phase_fast[i] if i < len(self.phase_fast) else None)
                for i, acc in enumerate(self.phase_accurate)
            ]
        else:
            self.phase_channels = [FusedChannel(fast) for fast in self.phase_fast]
        # what HomeEMS works out itself: each slow meter's delay behind its fast meter, and the meters for the house
        self.lag_learners: dict[str, LagLearner] = {}
        # each learner's data belongs to the meters it was learned with: another meter, sign or delay starts over
        c = self.conf
        if self.grid_fast is not None:
            self.lag_learners["grid"] = LagLearner(_f(c, CONF_GRID_DELAY_S), signature=config_signature(
                c.get(CONF_GRID_POWER), c.get(CONF_GRID_FAST_POWER), bool(c.get(CONF_GRID_POWER_INVERT)),
                bool(c.get(CONF_GRID_FAST_INVERT, c.get(CONF_GRID_POWER_INVERT))), _f(c, CONF_GRID_DELAY_S),
                _f(c, CONF_GRID_FAST_DELAY_S)))
        if self.solar_channel is not None:
            self.lag_learners["solar"] = LagLearner(_f(c, CONF_SOLAR_DELAY_S), signature=config_signature(
                c.get(CONF_SOLAR_POWER), c.get(CONF_SOLAR_FAST_POWER), _f(c, CONF_SOLAR_DELAY_S),
                _f(c, CONF_SOLAR_FAST_DELAY_S)))
        self.house_judge = HouseMeterJudge(signature=config_signature(
            c.get(CONF_GRID_POWER), c.get(CONF_GRID_FAST_POWER), c.get(CONF_SOLAR_POWER), c.get(CONF_SOLAR_FAST_POWER)))
        # the price beyond the known prices: per series (import, market, export), learned from the prices seen
        self.price_fc: dict[str, PriceForecaster] = {k: PriceForecaster(_f(self.conf, "tune_price_half_life_d"), _f(self.conf, "tune_price_fade_h")) for k in ("imp", "mkt", "exp")}
        self._counter_hour: int | None = None  # the local hour the battery's counter statistics were last read
        self._lag_t = 0.0
        self._lag_saved: dict | None = None
        self.consumption = ConsumptionForecast(
            timezone=hass.config.time_zone,
            weekday_weight=_f(self.conf, CONF_WEEKDAY_WEIGHT),
            recent_weight=_f(self.conf, CONF_RECENT_WEIGHT),
            extra_pct=_f(self.conf, CONF_EXTRA_PCT),
            fallback_w=_f(self.conf, CONF_FALLBACK_W),
            window_days=int(_f(self.conf, CONF_HISTORY_DAYS)),
            reserve_mode=self.conf.get(CONF_RESERVE_MODE) or "learned",
        )
        # what the consumption forecast learned from this household's history: (settings, info)
        self._cons_learned: tuple[ConsumptionSettings, dict] | None = None
        self.battery: BatteryRuntime | None = None
        self.chargers: dict[str, ChargerRuntime] = {}
        self.vehicles: dict[str, VehicleRuntime] = {}
        self.appliances: dict[str, ApplianceRuntime] = {}
        self.loads: dict[str, FlexRuntime] = {}
        self.sun_only = SunOnly(self)
        self.monitors: dict[str, MonitorRuntime] = {}
        self.hybrids: dict[str, HybridHeat] = {}
        self._build_devices()
        self.profiles = ProfileManager(self, entry.subentries)

        self.hub_device_id: str | None = None  # set by async_setup_entry
        self.active = False  # write to devices (False = shadow mode)
        self.plan: PlanResult | None = None
        self.plan_error: str | None = None
        self.tariff: Tariff | None = None
        self._prices_kept: dict[tuple, list] = {}  # the price lists last read, for while their sensor is away
        self._no_prices_t: float | None = None  # since when planning finds no prices
        self.savings_total = 0.0  # battery + solar panels
        self.savings_battery = 0.0  # what the battery saved
        self.savings_solar = 0.0  # what the solar panels saved and earned
        self.status = "starting"
        self.grid_w: float | None = None
        self.grid_check = GridResponseCheck()  # does the grid meter see the battery, right way round, in time?
        self._issues: set[str] = set()  # repair notices raised by the sensor checks
        self._checks_t = 0.0
        self.free_current_a: float | None = None
        self.import_price: float | None = None
        self.export_price: float | None = None
        self.price_quality = "unknown"  # the price now: known / predicted (not acted on) / unknown (stale or missing)
        self.export_price_nonet: float | None = None  # what export would earn without net metering
        self.limiter = self.new_limiter()  # the solar inverter at prices below zero
        self.sun_probe = SunProbe()  # lets the sun through for what waits for it (outlives a limiter)
        self.pv_limited = False  # HomeEMS limited or switched off the inverter (and must give it back)
        self.pv_restore: float | None = None  # the limit's value before HomeEMS limited it
        # which actuator that value belongs to (entity and unit): it is never written to another one
        self.pv_restore_for: dict | None = None
        self._pv_off_t = -1e9  # when an inverter on a switch was last asked to stop
        self._pv_off_asked = False
        self._pv_switch_t = -1e9  # when the switch that makes the limit count was last turned on
        self._pv_release_n = 0  # how often in a row
        self._safe_solar_sent = False
        self._sun_guess_w = 0.0  # the sun counted in the gross load without a measurement (W)
        self._history_retry_t = 0.0  # the recorder gave nothing: not read again before this
        self._pv_release_t = 0.0  # when the give-back was last sent (resent until the inverter confirms it)
        self.response_tests: dict[str, ResponseTest] = {}  # reaction tests per device ("battery", "solar", charger id)
        self.response_results: dict[str, dict] = {}  # what the last reaction test of each device measured
        self._bat_shown_w = 0.0  # the battery's power in this control step (+ charging); without a sensor what it was asked
        self._surplus_est: tuple[float, float] | None = None  # (time, smoothed solar surplus W)
        self._surplus_last: deque[float] = deque(maxlen=5)  # the last ones as measured
        # with an order set: the surplus each one may use this control step (what those before it left)
        self._sun_avail: dict[str, float] | None = None
        self._sun_short = False  # without an order set: too little sun for all the cars that take it, handed out in order
        self._sun_counted: set[str] = set()
        self.quiet_options: dict | None = None  # options saved by HomeEMS itself that need no reload
        self.pv_peak_w = 0.0  # the most the panels gave (learned): the limit when not curtailing
        self.ledger = EnergyLedger()  # energy and money per day, for the month and year reports
        self._start_t = 0.0  # when HomeEMS started
        self.last_tick = 0.0
        self._sun_idle_t: float | None = None
        self.sun_room_released = False  # the battery did not take the sun reserved for it: the car may have it
        self._restored = False  # the saved state was read: only then may it be written over
        self._restore_failed: list[str] = []  # parts of the saved state that could not be used
        self._left_out: dict[tuple[str, ...], dict] = {}  # what was saved of devices left out for a clash: where -> it
        self._batteries_off: list[str] = []  # batteries the user does not use, that are no part of ``fleet`` meanwhile
        self._writes: dict[str, asyncio.Task] = {}  # per actuator: the call on its way
        self._write_next: dict[str, Any] = {}  # per actuator: the newest command asked meanwhile
        self._steps: dict[str, asyncio.Task] = {}  # per appliance or heating load: its control step, maybe still busy
        self._steps_until = 0.0  # this control step waits for them until then (the event loop's clock)
        self._step_fails: dict[str, tuple[int, float]] = {}  # per device: failures in a row, no new step before
        self._bat_fails = 0  # steps in a row the battery control failed
        self._tick_fails = 0  # and the whole control step
        # per actuator held at its safe state (a stop for a lost meter, mode off, unload, shadow): normal commands are
        # refused until the control releases it, so no raise can follow (or overtake) a stop
        self._write_hold: set[str] = set()
        # control went off: per actuator its last command, until it is confirmed (tries, how)
        self._left: dict[str, tuple[int, Callable[[], Any]]] = {}
        self.write_state: dict[str, dict[str, Any]] = {}  # per actuator: asked / sent / confirmed (the UI and diagnostics)
        self._safe_bat_retries = 0  # stops sent again because the battery still had power after the first
        self.plan_runs = 0  # plans made: a dashboard sees a short run that fell between two of its polls
        self.solar_failed: list[str] = []
        self.solar_failed_reasons: dict[str, str] = {}
        self._ledger_gap = 0.0  # seconds not measured since the last booked step
        self._stored_change = 0.0  # what the energy in the battery became worth more (what it cost) since the last booked step
        self._bat_counters_prev: tuple[float, float] | None = None  # the battery's own kWh counters at the last step
        # per device counted with its own kWh counter: its last reading and when that changed
        self._dev_counters: dict[str, tuple[float, float]] = {}
        self.phases_measured = False  # the phase currents come from phase meters (else estimated from the grid power)
        self.phase_quality: list[str] = []  # per phase: measured / unknown (meter out) / estimated (no meters)
        self._failure_log: dict[str, float] = {}  # when a failing device was last logged
        self._plan_done = asyncio.Event()  # set when no plan is being made
        self._plan_done.set()
        self._grid_lost_t: float | None = None  # since when the grid meter gives nothing usable
        self._bat_raise_t: float | None = None  # when the battery was last sent a higher charging power
        self._bat_soc_t = 0.0  # receive time of the last state of charge reported
        self._phase_i: list[float] = []  # this control step's phase currents
        self._over_since: float | None = None  # since when the connection is above the main fuse (parts/overload.py)
        self._over_read = 0.0  # the moment of the meter's reading that showed it first
        self._shed_t = 0.0  # when the last device made room: the meter gets a while to show it
        self._shed_last: tuple[FlexRuntime, int, float, float] | None = None  # that device, the phase, A before, A it took
        self._phase_sign = PhaseSign()  # whether the phase meters show the direction
        self._safe_bat_done = False  # the battery's stop for a lost grid meter went out
        self._safe_bat_again = False  # ... but not every battery confirmed it: only those are asked again
        self._fast_seen_t: float | None = None  # the fast grid reading the PI last saw
        self._bat_good: tuple[float, object] | None = None  # (time, reading) of the last battery reading with a SoC
        self.fast_ticks = 0  # control steps started by a jump on the fast grid meter
        self.last_plan_t = 0.0
        self.plan_inputs: dict[str, Any] = {}  # what the last plan was made from
        self._grid_seen = False  # the grid meter gave a value since the start
        # what is being done before there is a plan (shown as a progress bar): the step, since when, and how long the
        # same step took last time (kept across restarts)
        self.busy: dict | None = None
        self._step_s: dict[str, float] = {}
        self.notifier = EvNotifier(hass)  # push notifications of the chargers, per person and tag
        self.notices = NoticeBoard()  # short notices for the dashboard (the bell)
        self._trips_busy = False
        self._geo: dict[str, list[float] | None] = {}  # addresses looked up: [lat, lon], or None (not found)
        self._geo_t = 0.0  # the last lookup at OpenStreetMap: at most one a second (its usage policy)
        self._ical_failing: dict[str, float] = {}  # since when a charger's calendar feed cannot be read
        self._price_sig: tuple = ()
        self._replan_requested = True
        self._planning = False
        self._unsubs: list[CALLBACK_TYPE] = []
        self._listeners: list[Callable[[], None]] = []
        self._history_day: str | None = None
        self._bat_model: tuple | None = None  # (published entry or None, the device's manufacturer and model)
        self._price_ids = set(price_entity_ids(self.conf))
        self.price_profile: dict[int, float] = {}  # learned prices per quarter (type "current price")
        self._tick_lock = asyncio.Lock()
        self._stopping = False  # unloading: no control step may write to a device any more
        self.history: list[dict] = []  # measured values per quarter hour (last 48 h)
        self.solar_learner = SolarLearner()  # the solar forecast against what the panels produced
        self.solar_sources = SourceTracker()  # every forecast source against what the panels produced
        self._solar_now: SolarForecast | None = None  # the forecast of the last plan, corrected
        self._solar_raw: SolarForecast | None = None  # the forecast of the last plan, without the learned correction
        self._solar_dropped: list[str] = []
        self.debug: DebugMonitor | None = DebugMonitor(self) if self.conf.get(CONF_DEBUG_TAB) else None
        self.log_folder = log_folder(hass, self.conf)
        self.tech: TechLog | None = None  # the technical log, made at the start
        # what was planned per quarter (start ts): the first plan that covered it, and the last one before it began
        self._plan_first: dict[int, dict] = {}
        self._plan_last: dict[int, dict] = {}
        self.self_tuning = True  # learn control gains, efficiencies and device power
        self._plan_without_battery = False
        self._hist: dict | None = None
        self.extras = Extras(self)
        self.notifier.buttons = self.extras.buttons

    # ------------------------------------------------------------- construction
    def _build_devices(self) -> None:
        from homeassistant.helpers import issue_registry as ir

        # one writer per actuator: devices that write the same entity are not controlled at all (either could be
        # the right one), the others go on; a repair issue names them
        clash = self._clash()
        self.conflicts = {sid: sorted(ents) for sid, ents in clash.items()}
        iid = f"{self.entry.entry_id}_actuator_conflict"
        if clash:
            names = sorted({self.entry.subentries[sid].title for sid in clash})
            ents = sorted({e for v in clash.values() for e in v})
            _LOGGER.error("These devices write the same entities (%s) and are not controlled: %s",
                          ", ".join(ents), ", ".join(names))
            ir.async_create_issue(self.hass, DOMAIN, iid, is_fixable=False, severity=ir.IssueSeverity.ERROR,
                                  translation_key="actuator_conflict",
                                  translation_placeholders={"names": ", ".join(names), "entities": ", ".join(ents)})
        else:
            ir.async_delete_issue(self.hass, DOMAIN, iid)
        if any(self.entry.subentries[sid].subentry_type == SUBENTRY_SOLAR for sid in clash):
            for key in ownership.WRITE_KEYS["solar"]:
                self.conf.pop(key, None)
        batteries = [s for s in self.entry.subentries.values()
                     if s.subentry_type == SUBENTRY_BATTERY and s.subentry_id not in clash]
        if batteries:
            self.battery = self._battery_runtime(batteries)
        for sub in self.entry.subentries.values():
            if sub.subentry_id in clash and sub.subentry_type in ownership.WRITE_KEYS:
                continue
            if sub.subentry_type == SUBENTRY_CHARGER:
                self.chargers[sub.subentry_id] = self._charger_runtime(sub)
            elif sub.subentry_type == SUBENTRY_VEHICLE:
                conf = {**DEFAULTS, **sub.data}
                self.vehicles[sub.subentry_id] = VehicleRuntime(
                    sub.subentry_id, sub.data.get(CONF_NAME) or sub.title, conf,
                    SocEstimator(_f(conf, CONF_EV_CAPACITY_KWH), _f(conf, CONF_EV_EFFICIENCY)),
                    conf.get(CONF_VEHICLE_CHARGER), conf.get(CONF_VEHICLE_TAG_ENTITY), vehicle_tags(conf.get(CONF_VEHICLE_TAG)),
                    hard_limit=sub.data.get(CONF_EV_HARD_LIMIT))
            elif sub.subentry_type == SUBENTRY_APPLIANCE and sub.data.get(CONF_KIND) == KIND_MONITOR:
                self.monitors[sub.subentry_id] = MonitorRuntime(sub.subentry_id, sub.data.get(CONF_NAME) or sub.title, dict(sub.data))
            elif sub.subentry_type == SUBENTRY_APPLIANCE and sub.data.get(CONF_KIND) == KIND_HYBRID:
                self.hybrids[sub.subentry_id] = HybridHeat(self.hass, sub.subentry_id, sub.data.get(CONF_NAME) or sub.title, dict(sub.data))
            elif sub.subentry_type == SUBENTRY_APPLIANCE:
                if sub.data.get(CONF_KIND, KIND_PROGRAM) == KIND_PROGRAM:
                    self.appliances[sub.subentry_id] = self._appliance_runtime(sub)
                else:
                    self.loads[sub.subentry_id] = self._flex_runtime(sub)
        for v in self.vehicles.values():  # one charger: a car that names none need not name it
            # a car linked to a charger that is gone keeps that link (shown as missing): it does not move to another
            # charger with its tag, state of charge and what was learned
            if not v.charger_id and len(self.chargers) == 1:
                v.charger_id = next(iter(self.chargers))

    def _clash(self) -> dict[str, set[str]]:
        """Per device that writes the same entity as another one: those entities."""
        return ownership.conflicts((s.subentry_id, s.subentry_type, s.data) for s in self.entry.subentries.values())

    def _car_sensors(self, conf: dict, soc: SocEstimator, rng: CarRange, reported_soc: float | None) -> None:
        """The car's own battery capacity and range, from its sensors (e.g. the car's integration): a capacity
        reported replaces the one set (kept while the sensor has no value)."""
        cap = read(self.hass, conf.get(CONF_EV_CAPACITY_ENTITY), "energy")
        if cap is not None and 1 <= cap <= 300:
            soc.capacity_kwh = cap
        if conf.get(CONF_EV_RANGE_ENTITY):
            rng.reading(distance_km(self.hass.states.get(conf[CONF_EV_RANGE_ENTITY])), reported_soc)

    def _battery_runtime(self, subs: list[ConfigSubentry]) -> BatteryRuntime:
        """The home battery; several of them work as one (see ``adapters/fleet``), with how it is used (selling, care
        mode, charging the car) from the first."""
        confs = []
        for sub in subs:
            data = dict(sub.data)
            if isinstance(data.get("trading"), dict):  # saved by version 0.x, whose form kept this section nested
                data = {**data.pop("trading"), **data}
            if self.grid.phases <= 1:  # a phase kept from a connection with more of them: there is only one now
                data[CONF_BATTERY_PHASE] = 1
            confs.append({**DEFAULTS, **data})
        sub, conf = subs[0], confs[0]
        adapter = BatteryAdapter(self.hass, conf)
        name = sub.title
        if len(subs) > 1:
            members = [FleetMember(s.subentry_id, s.title, adapter if i == 0 else BatteryAdapter(self.hass, c))
                       for i, (s, c) in enumerate(zip(subs, confs))]
            adapter = BatteryFleet(self.hass, members)
            conf = adapter.conf
            name = " + ".join(m.name for m in members)
        pi = ZeroGridController(PIConfig(
            kp=_f(self.conf, CONF_PI_KP), ki=_f(self.conf, CONF_PI_KI),
            max_step_w_per_s=_f(self.conf, CONF_PI_MAX_STEP), target_w=_f(self.conf, CONF_PI_TARGET),
            deadband_w=_f(self.conf, CONF_PI_DEADBAND),
            # a gap longer than this restarts the controller: it must be longer than the control interval
            restart_gap_s=max(5.0, 2.5 * _f(self.conf, CONF_CONTROL_INTERVAL_S)),
            settle_s=max(_f(self.conf, CONF_SETTLE_S), _f(conf, CONF_RESPONSE_S) + _f(conf, CONF_MEASURE_DELAY_S)),
            # with a fast grid meter a jump in the house's use is answered at once; then held for the battery's
            # reaction time plus the fast meter's delay
            fast_step_w=_f(self.conf, CONF_PI_FAST_STEP) if self.grid_fast is not None else 0.0,
            fast_hold_s=min(10.0, max(0.5, _f(conf, CONF_RESPONSE_S) + _f(self.conf, CONF_GRID_FAST_DELAY_S))),
        ))
        rt = BatteryRuntime(sub.subentry_id, name, conf, adapter, pi)
        rt.fast_step_w = pi.config.fast_step_w
        if conf.get(CONF_BATTERY_FAST_POWER):
            rt.adapter.channel = FusedChannel(SignalBuffer(_f(conf, CONF_BATTERY_DELAY_S)),
                                              SignalBuffer(_f(conf, CONF_BATTERY_FAST_DELAY_S), max_age=10))
            most_in, most_out = _f(conf, CONF_MAX_CHARGE_W), _f(conf, CONF_MAX_DISCHARGE_W)
            rt.adapter.channel.limits = (-most_out if most_out > 0 else None, most_in if most_in > 0 else None)
        rt.trading = bool(conf.get(CONF_ALLOW_EXPORT))
        rt.trade_margin = _f(conf, CONF_TRADE_MIN_MARGIN)
        rt.trade_reserve = _f(conf, CONF_TRADE_RESERVE_SOC)
        if conf.get(CONF_GRID_GUARD):
            limit = conf.get(CONF_GRID_GUARD_A) or self.grid.fuse_a + GRID_GUARD_OVER_A
            rt.guard = GridGuard(float(limit), self.grid.voltage)
            if conf.get(CONF_GUARD_REFILL) and conf.get(CONF_ALLOW_GRID_CHARGE, True):
                rt.refill = GuardRefill(_f(conf, CONF_GUARD_REFILL_LOW), _f(conf, CONF_GUARD_REFILL_TO))
        sample_s = max(0.5, _f(self.conf, CONF_CONTROL_INTERVAL_S))
        # the gains belong to this plant and this measurement: grid meter, sign, delays, setpoint and power entities,
        # the write filter and the sample time; another one of these starts from the configured gains
        rt.tuner = LoopTuner(Gains(pi.config.kp, pi.config.ki, pi.config.settle_s), sample_s=sample_s,
                             signature=self._tuner_signature(conf, sample_s))
        return rt

    def _tuner_signature(self, bc: dict, sample_s: float) -> str:
        c = self.conf
        return config_signature(
            c.get(CONF_GRID_POWER), c.get(CONF_GRID_FAST_POWER), bool(c.get(CONF_GRID_POWER_INVERT)),
            _f(c, CONF_GRID_DELAY_S), _f(c, CONF_GRID_FAST_DELAY_S), bc.get(CONF_SETPOINT_ENTITY),
            bc.get(CONF_BATTERY_POWER), bc.get(CONF_CHARGE_POWER), bc.get(CONF_DISCHARGE_POWER),
            bool(bc.get(CONF_BATTERY_POWER_INVERT)), bool(bc.get(CONF_SETPOINT_INVERT)), _f(bc, CONF_BATTERY_DELAY_S),
            bc.get(CONF_CONTROL_TYPE), bc.get(CONF_WRITE_MIN_INTERVAL_S), bc.get(CONF_WRITE_MIN_DELTA_W), sample_s,
            *([",".join(bc[FLEET_KEY])] if bc.get(FLEET_KEY) else []))

    @property
    def fleet(self) -> BatteryFleet | None:
        """The batteries when there are several (None: one, or none)."""
        adapter = self.battery.adapter if self.battery is not None else None
        return adapter if isinstance(adapter, BatteryFleet) else None

    def _battery_key(self) -> str | None:
        """What was learned and measured belongs to this battery, or to these together."""
        if self.battery is None:
            return None
        return "+".join(sorted(self.battery.conf.get(FLEET_KEY) or [])) or self.battery.subentry_id

    def _battery_confs(self) -> list[dict]:
        """The settings of each battery (its own meters), also of one switched off for HomeEMS: for the past, in which
        the grid meter saw them all."""
        if self.battery is None:
            return []
        return [m.conf for m in self.fleet.members] if self.fleet is not None else [self.battery.conf]

    def _battery_nominal(self):
        """The reading with what the battery can do over time: of several, also one that is full or empty now."""
        assert self.battery is not None
        return self.fleet.nominal() if self.fleet is not None else self.battery.adapter.reading()

    async def async_use_battery(self, subentry_id: str, on: bool) -> None:
        """One of several batteries: used by HomeEMS, or left alone."""
        fleet = self.fleet
        member = next((m for m in fleet.members if m.subentry_id == subentry_id), None) if fleet else None
        if member is None:
            raise ValueError("unknown_battery")
        left = self.active and member.enabled and not on
        fleet.enable(member, on, stop=left)
        if left:
            # in the queue of all of them: after a power already on its way to it
            await self._enqueue("battery", fleet.async_stop_left, None, command=False)
            if member.stop_t is not None and self.battery is not None:
                self.battery.last_message = f"{member.name}: stop not confirmed: {member.adapter.last_error or 'on its way'}"
        self.request_replan()
        self._schedule_save()
        self._notify()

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
            restart_first_s=_f(self.conf, "tune_restart_first_s"), overload_confirm_s=OVERLOAD_CONFIRM_S, overload_hard_a=OVERLOAD_HARD_A,
        )
        rt = ChargerRuntime(
            sub.subentry_id, sub.title, conf, ChargerAdapter(self.hass, conf), CurrentController(limits, cfg),
            SocEstimator(_f(conf, CONF_EV_CAPACITY_KWH), _f(conf, CONF_EV_EFFICIENCY)),
            SignalBuffer(_f(conf, CONF_MEASURE_DELAY_S), max_age=120),
        )
        rt.target_soc = _f(conf, CONF_DEFAULT_TARGET_SOC)
        rt.departure = _parse_time(conf.get(CONF_DEFAULT_DEPARTURE), "07:00:00")
        rt.base_response_s = cfg.response_s
        rt.car_stop.retry_s = _f(self.conf, "tune_car_retry_min") * 60
        if v2x_on(conf):
            rt.v2x = ChargerV2X(self, rt)
        if conf.get(CONF_PHASE_ENTITY) and limits.phases > 1:
            rt.phase_switch = PhaseSwitcher(limits.phases, _f(conf, CONF_PHASE_INTERVAL_MIN) * 60, _f(self.conf, "tune_phase_wait_s"))
        return rt

    def _appliance_runtime(self, sub: ConfigSubentry) -> ApplianceRuntime:
        conf = {**DEFAULTS, **sub.data}
        tracker = JobTracker(TrackerConfig(
            confirm_timeout_s=_f(conf, CONF_CONFIRM_TIMEOUT_S), end_debounce_s=_f(conf, CONF_END_DEBOUNCE_S),
        ))
        rt = ApplianceRuntime(sub.subentry_id, sub.title, conf, ApplianceAdapter(self.hass, conf), tracker)
        rt.auto_schedule = bool(conf.get(CONF_AUTO_SCHEDULE))
        return rt

    def _flex_runtime(self, sub: ConfigSubentry) -> FlexRuntime:
        kind = sub.data.get(CONF_KIND)
        conf = {**DEFAULTS, **KIND_DEFAULTS.get(kind, {}), **sub.data}
        rt = FlexRuntime(sub.subentry_id, sub.title, conf, FlexLoadAdapter(self.hass, conf), kind)
        rt.bridge.band_pct = _f(self.conf, "tune_bridge_pct")
        rt.comfort = float(conf[CONF_COMFORT_TEMP]) if conf.get(CONF_COMFORT_TEMP) is not None else None
        rt.daily_hours = float(conf.get(CONF_DAILY_HOURS) or 0)
        rt.legionella, rt.legionella_f = legionella_guard(kind, conf), "F" in str(self.hass.config.units.temperature_unit)
        rt.level = LEVEL_FREE if rt.sun_only else LEVEL_NORMAL if rt.thermal and not rt.daily else LEVEL_OFF
        return rt

    # ------------------------------------------------------------- lifecycle
    async def async_start(self) -> None:
        self._start_t = time.time()
        if self.debug is not None:
            self.debug.start()
        await self._restore()
        await self.extras.async_start()
        self._restored = True
        if self.conf.get(CONF_TECH_LOG):
            try:
                self.tech = TechLog(self, self.log_folder)
                self.tech.start()
            except Exception:  # noqa: BLE001 - the log must never stop the control
                _LOGGER.exception("Starting the technical log failed")
        entities = self._watched_entities()
        if entities:
            self._unsubs.append(async_track_state_change_event(self.hass, entities, self._on_state))
        if self.conf.get(CONF_VOICE):
            self._unsubs.append(Voice(self).start())
        interval = max(0.5, _f(self.conf, CONF_CONTROL_INTERVAL_S))
        self._unsubs.append(async_track_time_interval(self.hass, self._async_tick, timedelta(seconds=interval)))
        self._unsubs.append(async_track_time_interval(self.hass, self._async_save_periodic, timedelta(minutes=5)))
        # Home Assistant stopping does not unload HomeEMS: save then too (with the quarter running now)
        self._unsubs.append(self.hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, self._async_on_ha_stop))
        self.entry.async_create_background_task(self.hass, self._async_initial(), f"{DOMAIN}_initial")

    async def _async_daily_history(self) -> None:
        try:
            await self.async_refresh_history()
        except Exception:  # noqa: BLE001 - tried again tomorrow
            _LOGGER.exception("Reading the history failed")
        self.request_replan()

    async def _async_initial(self) -> None:
        self._history_day = dt_util.now().date().isoformat()  # read below: a plan asked for meanwhile must not wait
        # a first plan soon: from the last weeks only (a quick read); then the full history (years, for the yearly
        # pattern) and the learned weighting, which can take minutes on a large recorder, and a plan with that
        self._begin("history")
        try:
            await self.async_refresh_history(quick=True)
        except Exception:  # noqa: BLE001 - the full read below tries again
            _LOGGER.exception("Reading the recent history failed")
        self._end("history")
        # the calendar's next trip before the first plan: without it the plan takes the fixed departure (often
        # the next morning) and may start charging at once, for a trip that is days away
        await self._initial_trips()
        await self.async_plan()
        try:
            await self.async_refresh_history()
        except Exception:  # noqa: BLE001 - tried again with the next plan
            _LOGGER.exception("Reading the history failed")
            self._history_day, self._history_retry_t = None, time.time() + HISTORY_RETRY_S
        await self.async_plan()

    async def _initial_trips(self) -> None:
        """Read the chargers' calendars once at the start (a calendar that hangs does not hold the first plan long)."""
        if self._trips_busy or not any(c.conf.get(CONF_EV_CALENDAR) or c.conf.get(CONF_EV_CALENDAR_URL)
                                       for c in self.chargers.values()):
            return
        self._trips_busy = True
        try:
            async with asyncio.timeout(TRIP_INITIAL_WAIT_S):
                await self._refresh_trips(time.time())
        except TimeoutError:
            _LOGGER.debug("Reading the calendars at the start takes long: the first plan goes on without them")
        except Exception:  # noqa: BLE001 - read again by the control loop
            _LOGGER.exception("Reading the calendars at the start failed")
        finally:
            self._trips_busy = False

    async def _async_on_ha_stop(self, _event: Any) -> None:
        self._stopping = True  # no control step after this one: what is left behind stays
        try:
            if self.active:
                # nothing drives the devices while Home Assistant is down (a restart, or longer): the battery at
                # 0 W, not at its last setpoint. The chargers keep what they have (a restart is no reason to switch),
                # or no more than the current set for it: nothing guards the connection meanwhile
                async with asyncio.timeout(HA_STOP_WAIT_S):
                    await self._limit_chargers()
                    await self._leave_devices(chargers=False)
        except Exception as err:  # noqa: BLE001 - stopping goes on
            _LOGGER.warning("Leaving the devices in a neutral state at the stop failed: %s", err)
        await self._stop_log()
        try:
            await self._save()
        except Exception:  # noqa: BLE001 - stopping goes on
            _LOGGER.exception("Saving at the stop of Home Assistant failed")

    async def async_stop(self, reload: bool = False) -> None:
        if self.debug is not None:
            self.debug.stop()
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._stopping = True
        if self.active:
            await self._leave_devices(reload=reload)
        await self._stop_log()
        await self._save()

    async def _stop_log(self) -> None:
        """After the last commands: those are in it too."""
        if self.tech is None:
            return
        try:
            await self.tech.async_stop()
        except Exception:  # noqa: BLE001 - stopping goes on
            _LOGGER.exception("Closing the technical log failed")

    @callback
    def clear_issues(self) -> None:
        """Repair notices of this entry: raised again by the next start when their cause is still there."""
        from homeassistant.helpers import issue_registry as ir  # noqa: PLC0415

        for domain, iid in list(ir.async_get(self.hass).issues):
            if domain == DOMAIN and iid.startswith(self.entry.entry_id):
                ir.async_delete_issue(self.hass, DOMAIN, iid)

    async def async_remove_stores(self) -> None:
        """HomeEMS is removed: what it learned and measured goes with it."""
        await self.store.async_remove()
        await self.day_store.async_remove()
        await self.extras.store.async_remove()
        for key in (self.store.key, self.extras.store.key):  # the copies of what could not be read
            await self._unreadable_store(key).async_remove()
        await self.hass.async_add_executor_job(self.log_folder.remove)

    def _steered_again(self, dev: ChargerRuntime | FlexRuntime | HybridHeat, keys: tuple[str, ...]) -> bool:
        """After a reload HomeEMS steers this device again: still set up, with the same settings to steer it (`keys`)."""
        sub = self.entry.subentries.get(dev.subentry_id)
        if sub is None or sub.subentry_id in self._clash():
            return False
        conf = {**DEFAULTS, **KIND_DEFAULTS.get(sub.data.get(CONF_KIND), {}), **sub.data}
        return all((conf.get(k) or None) == (dev.conf.get(k) or None) for k in keys)

    async def async_let_go_left(self) -> None:
        """What a reload would have steered again, when no new start came (HomeEMS removed, a failed start)."""
        await self._let_go_each([ch for ch in self.chargers.values() if self._charger_left_on(ch)], self._let_go_charger)
        await self._leave_switches()
        await self._release_hybrids()

    @staticmethod
    async def _let_go_each(devices: Iterable[Any], let_go: Callable[[Any], Awaitable[None]]) -> None:
        """Let go of these devices; one that fails does not keep the others from it."""
        for dev in list(devices):
            try:
                await let_go(dev)
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Letting go of %s failed: %s", dev.name, err or type(err).__name__)

    async def _release_hybrids(self, reload: bool = False) -> None:
        """The hybrid heat pumps back to the source they were found with; at a reload only those not steered again."""
        await self._let_go_each([hp for hp in self.hybrids.values() if not (reload and self._steered_again(hp, STEER_KEYS))],
                                HybridHeat.release)

    def update_hybrid(self, subentry_id: str, enabled: bool) -> None:
        self.hybrids[subentry_id].enabled = enabled
        self._schedule_save()
        self._notify()

    def start_legionella(self, subentry_id: str) -> bool:
        """The hot run now, by hand. False: HomeEMS may not steer the boiler."""
        load = self.loads[subentry_id]
        if load.legionella is None or not (self.active and load.enabled):
            return False
        if not load.legionella.active:
            load.legionella.held_s = 0.0
            load.legionella.start(time.time())
            load.last_write_t = 0.0  # its setpoint at once
            self.request_replan()
            self._schedule_save()
            self._notify()
        return True

    async def _let_go_charger(self, ch: ChargerRuntime) -> None:
        """Nothing guards the connection any more: no more current than HomeEMS last gave (never its maximum); a car
        paused for a cheaper hour charges on at the minimum, so it is not left empty."""
        lim = ch.controller.limits
        amps = max(lim.min_current_a, min(lim.max_current_a, ch.current_a or 0.0))
        key, step = f"charger:{ch.subentry_id}", partial(ch.adapter.async_apply, amps, force=True)
        self._left[key] = (0, step)
        try:
            await self._write_safe(key, step, wait=STOP_WAIT_S)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Leaving charger %s at %s A failed: %s", ch.name, amps, err)

    async def _finish_write(self, key: str) -> None:
        """Drop what still waits for this device and wait for the command on its way: nothing old after a new start."""
        self._write_next.pop(key, None)
        task = self._writes.get(key)
        if task is not None and not task.done():
            await asyncio.wait({task}, timeout=STOP_WAIT_S)

    async def _leave_devices(self, chargers: bool = True, reload: bool = False) -> None:
        """Nothing drives the devices any more (control off; removed, disabled or reloaded; Home Assistant stops): the
        battery at 0 W rather than at the last setpoint (a grid charge, a sale, an efficiency test), and the
        thermostats, the switches and the inverter as found; after a control step that is still busy (it may
        write once more), so 0 W is the last word. At a reload the chargers, switches and hybrid heat pumps steered
        again stay as they are: switching a charger on for the seconds until the new start pauses it again can make
        it, or the car, stop charging altogether."""
        async with self._tick_lock:
            for step in (self._stop_battery, partial(self._stop_giving, STOP_WAIT_S), self._settle_steps,
                         self._restore_thermostats, partial(self._leave_switches, reload, stopping=not chargers),
                         partial(self._release_hybrids, reload), partial(self._release_solar, force=True)):
                try:
                    await step()
                except Exception as err:  # noqa: BLE001 - the next device must still be left well
                    _LOGGER.warning("Leaving the devices in a neutral state failed: %s", err)
            for ch in self.chargers.values() if chargers else ():
                if reload and self._steered_again(ch, (CONF_CURRENT_ENTITY, CONF_ENABLE_ENTITY)):
                    await self._finish_write(f"charger:{ch.subentry_id}")
                elif self._charger_left_on(ch):
                    await self._let_go_charger(ch)

    async def _limit_chargers(self) -> None:
        """Home Assistant stops: a charger with a current set for that charges on at no more than it."""
        for ch in self.chargers.values():
            limit = _f(ch.conf, CONF_STOP_CURRENT_A)
            if limit <= 0 or ch.current_a <= limit:
                continue
            amps = max(ch.controller.limits.min_current_a, limit)
            if amps < ch.current_a and await self._write_safe(
                    f"charger:{ch.subentry_id}", partial(ch.adapter.async_apply, amps, force=True), wait=WRITE_WAIT_S):
                ch.controller.current_a = ch.current_a = amps

    def _battery_stop(self, again: bool = False) -> Callable[[], Any]:
        """The battery to 0 W. ``again``: of several only those that did not confirm it."""
        assert self.battery is not None
        return partial(self.fleet.async_stop, again=True) if again and self.fleet is not None else self.battery.adapter.async_stop

    async def _stop_battery(self, again: bool = False) -> None:
        if self.battery is None:
            return
        self._left["battery"] = (0, self._battery_stop(again=True))
        res = await self._write_safe("battery", self._battery_stop(again), wait=STOP_WAIT_S)
        if not res:
            self.battery.last_message = ("stop on its way" if res is None else
                                         f"stop not confirmed: {getattr(res, 'reason', None) or 'failed'}")

    async def _leave_again(self, now: float) -> None:
        """Control is off, and the battery did not confirm its stop or a charger refused its last command: asked again,
        less and less often, until it does (once: after that it is no longer a matter of HomeEMS)."""
        for key, (n, step) in list(self._left.items()):
            st = self.write_state.get(key, {})
            ch = self.chargers.get(key.removeprefix("charger:"))
            if st.get("confirmed") or ch is not None and (ch.paused or ch.mode == EV_MODE_OFF):
                del self._left[key]
            elif not self._write_busy(key) and now - st.get("asked_t", 0.0) >= min(LEAVE_RETRY_MAX_S, LEAVE_RETRY_S * (n + 1)):
                self._left[key] = (n + 1, step)
                done = await self._write_safe(key, step)
                if done and key == "battery" and self.battery is not None:
                    self.battery.last_message = "stopped"
        for ch in self.chargers.values():
            # a car that still gives the power HomeEMS asked of it
            key = f"charger:{ch.subentry_id}"
            if ch.adapter.discharging and not self._write_busy(key) \
                    and now - self.write_state.get(key, {}).get("asked_t", 0.0) >= LEAVE_RETRY_S:
                if await self._write_safe(key, ch.adapter.async_stop_discharge) and self._charger_left_on(ch):
                    # the stop switched the charger off: it charges on, as it would have
                    step = partial(ch.adapter.async_apply, ch.controller.limits.min_current_a, force=True)
                    self._left[key] = (0, step)
                    await self._write_safe(key, step)

    @staticmethod
    def _charger_left_on(ch: ChargerRuntime) -> bool:
        """A charger HomeEMS lets go of charges on, unless the user paused it or switched it off, or its car has
        what it needs."""
        if ch.mode == EV_MODE_OFF or ch.paused:
            return False
        reason = ch.v2x.instead_of if ch.v2x is not None and ch.reason == "discharging" else ch.reason
        return not (ch.connected and ch.current_a <= 0 and reason in CAR_HAS_ENOUGH)

    def _watched_entities(self) -> list[str]:
        ids = [self.conf.get(CONF_GRID_POWER), self.conf.get(CONF_GRID_FAST_POWER)]
        ids += list(self.conf.get(CONF_PHASE_CURRENTS) or []) + list(self.conf.get(CONF_PHASE_CURRENTS_FAST) or [])
        ids += price_entity_ids(self.conf)
        for ch in self.chargers.values():
            ids += [ch.conf.get(CONF_CHARGER_POWER)]
        if self.solar_channel is not None:
            ids += [self.conf.get(CONF_SOLAR_POWER), self.conf.get(CONF_SOLAR_FAST_POWER)]
        if self.battery is not None and self.battery.adapter.channel is not None:
            bc = self.battery.adapter.conf
            ids += [bc.get(CONF_BATTERY_POWER), bc.get(CONF_CHARGE_POWER), bc.get(CONF_DISCHARGE_POWER), bc.get(CONF_BATTERY_FAST_POWER)]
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
            try:
                cb()
            except Exception:  # noqa: BLE001 - one entity that cannot show its value must not stop the others
                self._log_failure("notify", "Showing the new values failed")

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
        now = time.time()
        self._sample(now)
        if entity_id == self.conf.get(CONF_GRID_FAST_POWER):
            self._fast_tick(now)

    def _fast_tick(self, now: float) -> None:
        """The fast grid meter jumped: control now, not at the next tick (the battery answers the jump at once)."""
        bat = self.battery
        step = bat.pi.config.fast_step_w if bat is not None else 0.0
        if step <= 0 or self.grid_w is None or now - self.last_tick < 0.2 or self._tick_lock.locked():
            return
        grid_w = self.grid_channel.value(now)
        if grid_w is not None and abs(grid_w - self.grid_w) >= step:
            self.fast_ticks += 1
            self.entry.async_create_background_task(self.hass, self._async_tick(), f"{DOMAIN}_fast_tick")

    def _prices_due(self) -> bool:
        """An integration that gives its prices through an action is asked again when planning."""
        now = time.time()
        return tariff_type(self.conf) == TARIFF_SERVICE and now - self.last_plan_t > 30 and price_source.due(self.hass, self.conf, now)

    def request_replan(self) -> None:
        self._replan_requested = True

    # ------------------------------------------------------------- sampling
    def _sample(self, now: float) -> None:
        def newer(buf: SignalBuffer, t: float) -> bool:
            """Not the same report again, nor one out of order; far back in time: the clock was set back, the buffer
            starts again."""
            last = buf.last()
            return last is None or t > last.t or last.t - t >= CLOCK_BACK_S

        def add(buf: SignalBuffer, entity_id: str | None, kind: str, invert: bool = False) -> None:
            if not entity_id:
                return
            state = self.hass.states.get(entity_id)
            value = read(self.hass, entity_id, kind)
            t = reported_at(state)
            if value is None or t is None:
                buf.down = True  # unavailable/unknown (or gone): its last value must not be used on
                return
            if newer(buf, t):
                buf.add(min(t, now), -value if invert else value)

        invert = bool(self.conf.get(CONF_GRID_POWER_INVERT))
        add(self.grid_accurate, self.conf.get(CONF_GRID_POWER), "power", invert)
        if self.grid_fast is not None:
            fast_invert = bool(self.conf.get(CONF_GRID_FAST_INVERT, invert))
            add(self.grid_fast, self.conf.get(CONF_GRID_FAST_POWER), "power", fast_invert)
        for buf, ent in zip(self.phase_accurate, self.conf.get(CONF_PHASE_CURRENTS) or []):
            add(buf, ent, "current")
        for buf, ent in zip(self.phase_fast, self.conf.get(CONF_PHASE_CURRENTS_FAST) or []):
            add(buf, ent, "current")
        for ch in self.chargers.values():
            add(ch.power_buffer, ch.conf.get(CONF_CHARGER_POWER), "power")
        if self.solar_channel is not None:
            add(self.solar_accurate, self.conf.get(CONF_SOLAR_POWER), "power")
            add(self.solar_channel.fast, self.conf.get(CONF_SOLAR_FAST_POWER), "power")
        bat = self.battery
        if bat is not None and bat.adapter.channel is not None:
            ch_ = bat.adapter.channel
            for buf, value, t in ((ch_.accurate, bat.adapter.raw_power(), bat.adapter.power_reported_at()),
                                  (ch_.fast, bat.adapter.fast_power(),
                                   reported_at(self.hass.states.get(bat.adapter.conf.get(CONF_BATTERY_FAST_POWER) or "")))):
                if value is not None and t is not None and newer(buf, t):
                    buf.add(min(t, now), value)

    def solar_w(self) -> float | None:
        """Solar power now; with a fast meter, the solar power plus what the fast meter moved since."""
        raw = read(self.hass, self.conf.get(CONF_SOLAR_POWER), "power") if self.conf.get(CONF_SOLAR_POWER) else None
        # only while the solar meter itself gives a value: unavailable, the last value must not stay forever
        if self.solar_channel is not None and raw is not None:
            value = self.solar_channel.value(time.time())
            if value is not None:
                return max(0.0, value)
        return raw

    def _voltage(self) -> float:
        v = read(self.hass, self.conf.get(CONF_VOLTAGE_ENTITY))
        return v if v is not None and 0.65 * self.grid.voltage <= v <= 1.2 * self.grid.voltage else self.grid.voltage

    def phase_info(self) -> dict[str, Any]:
        """The phase currents as the control sees them, how each is known, and the fallback in use."""
        q = list(self.phase_quality)
        fallback = None
        if "unknown" in q:
            fallback = "phase_meter_out"  # that phase counts as carrying all of the house's use
        elif "worst_case" in q:
            fallback = "no_phase_meters_worst_case"
        elif "estimated" in q and len(q) > 1:
            fallback = "no_phase_meters_even"
        return {"phase_currents": [round(x, 1) for x in (self._phase_i or [])], "phase_quality": q,
                "fallback": fallback,
                "note": "HomeEMS steers within the connection; it does not replace the fuses and breakers."}

    def _phase_even(self) -> bool:
        """No phase meters and the house use spread evenly over the phases (only when chosen: see
        CONF_PHASE_ESTIMATE); the default puts the unknown part of it on each phase in full."""
        return (not self.phase_channels and self.grid.phases > 1
                and self.conf.get(CONF_PHASE_ESTIMATE, PHASE_WORST) == PHASE_EVEN)

    def _gross_load_w(self, now: float, grid_w: float) -> float:
        """All power used behind the grid meter now: the grid plus the sources (the sun, a discharging battery). A
        phase can never import more than this: net 0 W can be 25 A import on one phase and 25 A export on another,
        but only with a source behind it. Sun that is configured but not measured now counts at the most it gave."""
        solar = 0.0
        self._sun_guess_w = 0.0
        if self.conf.get(CONF_SOLAR_POWER):
            w = self.solar_w()
            if w is None and self._sun_down():
                w = 0.0  # an inverter that switches off at night: no sun is no guess
            if w is None:
                self._sun_guess_w = w = max(self.pv_peak_w, 0.0)
            solar = w
        bat_w = self.battery.adapter.reading().power_w if self.battery is not None else None
        discharge = max(0.0, -(bat_w or 0.0))
        return max(0.0, grid_w + solar + discharge + self.cars_give_w())

    def cars_give_w(self) -> float:
        """What cars give back now (V2H, V2G)."""
        return sum(ch.v2x.power_w for ch in self.chargers.values() if ch.v2x is not None)

    @staticmethod
    def _ev_w(ch: ChargerRuntime) -> float:
        """A charger's power for the sums of the house: below zero while its car gives power."""
        w = ch.adapter.power_w() or 0.0
        return w if ch.v2x is not None else max(0.0, w)

    def _sun_down(self) -> bool:
        st = self.hass.states.get("sun.sun")
        if st is not None and st.state in ("above_horizon", "below_horizon"):
            return st.state == "below_horizon"
        return False

    def _phase_worst(self, now: float, grid_w: float, n: int) -> list[float]:
        """Per phase without phase meters, the safe side: the house use HomeEMS cannot place (the gross use minus
        the chargers and the battery charging, which are on their known phases) all on each phase, plus the known
        devices on that phase, minus the battery's discharge where it feeds. The sun gets no credit on any phase (a
        one-phase inverter may be on another phase than the load)."""
        v = self._voltage()
        known = [0.0] * n
        rest = self._gross_load_w(now, grid_w)
        for ch in self.chargers.values():
            w = max(0.0, ch.adapter.power_w() or 0.0) if ch.power_buffer.fresh(now) else 0.0
            rest -= w
            ratio = ch.power_ratio.value
            one = ch.phases > 1 and ratio is not None and ratio <= 0.5  # a one-phase car: its phase is not known
            for p in range(n):
                if self._charger_on_phase(ch, p, n):
                    known[p] += w / v if one else w / (v * min(ch.phases, n))
        bat = self.battery
        bat_w = bat.adapter.reading().power_w if bat is not None else None
        if bat_w or self.fleet is not None:
            if bat_w and bat_w > 0:
                rest -= bat_w  # charging: a load on its own phase(s)
            if self.fleet is not None:  # each on its own phase
                known = [k + w / v for k, w in zip(known, self.fleet.phase_power_w(n))]
            else:
                three = self._battery_three_phase(n)
                share = bat_w / (v * n) if three else bat_w / v
                for p in range(n):
                    if three or p == self._battery_phase(n):
                        known[p] += share  # charging adds, discharging takes off (negative)
        rest_a = max(0.0, rest) / v
        return [rest_a + k for k in known]

    def _phase_currents(self, now: float, grid_w: float) -> list[float]:
        """The current on each phase (A, + import). ``phase_quality`` says per phase how it is known: "measured"
        (its meter, fresh), "unknown" (its meter is set but out: the worst case, all of the house's use on it) or,
        with no phase meters at all, "worst_case" (the house use that cannot be placed on each phase: see
        ``_phase_worst``) or "estimated" (the grid power spread evenly, only when chosen)."""
        if not self.phase_channels:
            self.phases_measured = False
            if self.grid.phases > 1 and not self._phase_even():
                values = self._phase_worst(now, grid_w, self.grid.phases)
                self.phase_quality = ["worst_case"] * len(values)
                return values
            values = self.grid.phase_currents_from_power(grid_w, self._voltage())
            self.phase_quality = ["estimated"] * len(values)
            return values
        n = max(len(self.phase_channels), self.grid.phases)
        # a phase whose meter is out: all of the house's use may be on it (not the net power: net 0 W can be full
        # import on one phase and export on another)
        worst = self._gross_load_w(now, grid_w) / self._voltage()
        values, quality = [], []
        for i in range(n):
            c = self.phase_channels[i] if i < len(self.phase_channels) else None
            v = c.value(now) if c is not None and c.fresh(now) else None
            if v is None:
                values.append(worst)  # keep the other phases' real values, assume the worst only for this one
                quality.append("unknown")
            else:
                values.append(v)
                quality.append("measured")
        self.phase_quality = quality
        self.phases_measured = all(q == "measured" for q in quality)
        if self.phases_measured and n > 1:
            self._phase_sign.observe(values, grid_w, self._voltage())
        if n == 1 or not self._phase_sign.signed:  # many meters only give a size: then any current counts as load
            values = [abs(v) for v in values]
        if n == 1 and grid_w < 0 and self.phases_measured:
            return [-values[0]]  # one phase, exporting: not load
        return values

    # ------------------------------------------------------------- control loop
    async def _async_tick(self, _now: datetime | None = None) -> None:
        if self._stopping or self._tick_lock.locked():
            return
        async with self._tick_lock:
            try:
                await self._tick(time.time())
                self._tick_fails = 0
            except Exception:  # noqa: BLE001 - never let the loop die
                self._log_failure("tick", "HomeEMS control step failed")
                self.status = "error"
                self._tick_fails += 1
                if self._tick_fails % CONTROL_FAILS == 0:
                    try:
                        await self._safe_state()  # nothing guards the connection now: not on the last settings
                    except Exception:  # noqa: BLE001 - tried again a few steps later
                        self._log_failure("safe_state", "The safe state after failing control steps failed")
            if self.debug is not None:
                try:
                    self.debug.tick(time.time())
                except Exception:  # noqa: BLE001 - the debug view must never stop the control
                    _LOGGER.debug("Debug view failed", exc_info=True)
            if self.tech is not None:
                try:
                    self.tech.tick(time.time())
                except Exception:  # noqa: BLE001 - nor the technical log
                    self._log_failure("tech_log", "The technical log missed a step")
            if self._replan_requested and not self._planning:
                self.entry.async_create_background_task(self.hass, self.async_plan(), f"{DOMAIN}_plan")
            elif not self._planning and (time.time() - self.last_plan_t > _f(self.conf, CONF_PLAN_INTERVAL_S) or self._prices_due()):
                self.entry.async_create_background_task(self.hass, self.async_plan(), f"{DOMAIN}_plan")
            self._notify()

    async def _tick(self, now: float) -> None:
        raw = max(0.0, now - self.last_tick) if self.last_tick else 0.0
        dt = min(5.0, raw)
        # time beyond a step's 5 s (a stalled loop, a restart) is booked as not measured: the report shows its coverage
        self._ledger_gap += raw - dt
        self.last_tick = now
        self._sample(now)
        try:
            self._autoconf(now)
        except Exception:  # noqa: BLE001 - learning must never stop the control
            _LOGGER.exception("Auto-configuration step failed")
        for test in self.response_tests.values():
            # a test whose device stopped answering the control (unavailable, no state of charge) ends here
            if test.running and now - test.started > RESPONSE_TEST_MAX_S:
                test.stop(now, "timeout", failed=True)
                self._keep_response(test)
        if self.tariff is not None:
            prices = self.tariff.prices(now)
            # the price now must be a known one: a predicted price (the forecast beyond the known prices) is fine
            # for planning, never for acting now (selling, charging on a negative price); unknown: nothing done
            fc = self.tariff.forecast_from
            known = prices is not None and (fc is None or now < fc)
            self.price_quality = "known" if known else "predicted" if prices else "unknown"
            self.import_price, self.export_price = prices if known else (None, None)
            nonet = self.tariff.prices(now, netting=False) if known else None
            sure = getattr(self.tariff, "export_known", None)
            if known and sure is not None and not sure(now):
                self.export_price, nonet = None, None  # its own sensor has none now: an estimate is for planning
            self.export_price_nonet = nonet[1] if nonet else None
        if not self.active:
            try:
                await self._leave_again(now)
            except Exception:  # noqa: BLE001 - tried again
                self._log_failure("leave", "Letting go of the devices failed")
        fresh = self.grid_channel.fresh(now)
        grid_w = self.grid_channel.value(now) if fresh else None
        self.grid_w = grid_w
        if grid_w is None:
            self.status = "no_grid_measurement"
            self._over_since = self._shed_last = None  # an overload is counted from the meter's first value again
            # a short drop-out (a wifi hiccup): everything holds its last setting, nothing is steered on a stale
            # value; only a longer one goes to the safe state
            if self._grid_lost_t is None:
                self._grid_lost_t = now
            self._ledger_gap += dt  # no grid meter: this step is not measured
            if now - self._grid_lost_t >= (GRID_GRACE_S if self._grid_seen else GRID_START_S):
                self.free_current_a = None  # not known any more: nobody should go on with the last one
                await self._safe_state()
            await self._guard_switches(now, dt)
            # a run goes on without the grid meter: its energy and its end are followed, but no new one is started
            for app in self.appliances.values():
                await self._device_step(app.subentry_id, partial(self._control_appliance, now, app, may_start=False),
                                        f"Control of {app.name} failed")
            return
        self._grid_lost_t, self._grid_seen = None, True
        self._safe_bat_done = self._safe_bat_again = False
        self._safe_bat_retries = 0
        self._safe_solar_sent = False
        phase_i = self._phase_currents(now, grid_w)
        self._phase_i = phase_i
        self.free_current_a = min(self.grid.headroom_a(phase_i)) if phase_i else None
        self.status = "active" if self.active else "shadow"
        self.extras.before_control(now, dt, grid_w)

        # beside the control as well: a profile gives thermostats back, and their cloud may hang
        self._steps_until = self.hass.loop.time() + STEP_WAIT_S
        await self._device_step("profiles", self.profiles.async_step, "Switching the profile failed")
        # every device on its own: one that fails (or hangs, see call_service) must not stop the others, least of
        # all the chargers, which guard the grid connection
        try:
            battery_w = await self._control_battery(now, grid_w, phase_i)
            self._bat_fails = 0
        except Exception:  # noqa: BLE001
            self._log_failure("battery", "Battery control failed")
            battery_w = self._bat_shown_w = await self._battery_failed()
        try:
            sun_grid_w = grid_w + self.cars_give_w()  # what a car gives is no solar surplus
            self._sun_avail = self._share_sun(now, sun_grid_w, self._bat_shown_w)
        except Exception:  # noqa: BLE001 - each goes by the meter as without an order
            _LOGGER.exception("Sharing the solar surplus failed")
            self._sun_avail = None
        try:
            await self._control_solar(now, grid_w, self._bat_shown_w)
        except Exception:  # noqa: BLE001 - the inverter must not stop the rest
            self._log_failure("solar", "Limiting the solar inverter failed")
        for ch in self.chargers.values():
            try:
                await self._control_charger(now, ch, grid_w, phase_i, battery_w, self._bat_shown_w)
            except Exception:  # noqa: BLE001
                self._log_failure(ch.subentry_id, f"Control of charger {ch.name} failed")
            try:
                self._notify_charger(now, ch)
            except Exception:  # noqa: BLE001 - a notification must never stop the control
                _LOGGER.exception("Charger notification failed")
        self._steps_until = self.hass.loop.time() + STEP_WAIT_S
        try:
            await self._guard_loads(now, grid_w, phase_i)  # after the chargers and the battery, before anything new starts
        except Exception:  # noqa: BLE001 - the devices must still be controlled
            self._log_failure("overload", "Making room on the connection failed")
        for app in self.appliances.values():
            await self._device_step(app.subentry_id, partial(self._control_appliance, now, app), f"Control of {app.name} failed")
        for load in self.loads.values():
            load.open_dt += dt
            await self._device_step(load.subentry_id, partial(self._load_step, now, load, grid_w + self.cars_give_w()),
                                    f"Control of {load.name} failed")
        for hp in self.hybrids.values():
            await self._device_step(hp.subentry_id, partial(hp.control, self, now), f"Control of {hp.name} failed")
        self.extras.after_control(now, dt)
        self._bookkeeping(now, dt, grid_w, battery_w)
        self._record(now, dt, grid_w, battery_w)
        if now - self._checks_t >= 60:
            self._checks_t = now
            self._track_health(now)
            self._update_issues()
            self._net_metering_issue()
            self._prices_issue(now)
            for step in (self._price_notices, self._plug_reminders, self._tag_notices, self._surplus_notices, self._month_notice,
                         self._efficiency_notice, self._legionella_notices):
                try:
                    step(now)
                except Exception:  # noqa: BLE001 - a notice must never stop the control
                    _LOGGER.exception("Notice step failed")
            if not self._trips_busy and any(c.conf.get(CONF_EV_CALENDAR) or c.conf.get(CONF_EV_CALENDAR_URL) or c.trip
                                            for c in self.chargers.values()):
                self._trips_busy = True
                self.entry.async_create_background_task(self.hass, self._refresh_trips(now), f"{DOMAIN}_trips")

    async def _load_step(self, now: float, load: FlexRuntime, grid_w: float) -> None:
        dt, load.open_dt = load.open_dt, 0.0  # also the time of the steps it was still busy
        await self._control_load(now, dt, load, grid_w)

    async def _device_step(self, key: str, step: Callable[[], Any], failed: str) -> None:
        """One control step of an appliance or heating load, or the switching of a profile. A device that is slow to
        answer (a cloud that hangs) must not hold the control loop, which guards the grid connection: its step goes on
        by itself and the device gets no new one until it is done. After a failure it waits a little longer each time."""
        task = self._steps.get(key)
        if task is not None and not task.done():
            return
        if time.monotonic() < self._step_fails.get(key, (0, -1e9))[1]:
            return

        async def run() -> None:
            try:
                await step()
            except Exception:  # noqa: BLE001 - one device must not stop the others
                n = self._step_fails.get(key, (0, 0.0))[0] + 1
                self._step_fails[key] = (n, time.monotonic() + min(STEP_RETRY_MAX_S, STEP_RETRY_S * 2 ** min(n - 1, 8)))
                self._log_failure(key, failed)
            else:
                self._step_fails.pop(key, None)

        task = self._steps[key] = self.entry.async_create_task(self.hass, run(), f"{DOMAIN}_step_{key}")
        wait = self._steps_until - self.hass.loop.time()
        if not task.done() and wait > 0:
            await asyncio.wait({task}, timeout=wait)
        if not task.done():
            _LOGGER.debug("The control step of %s is still busy: the control goes on", key)

    async def _settle_steps(self) -> None:
        """HomeEMS lets go of the devices: a step still busy is done first (or ended), so what follows is the last."""
        busy = {t for t in self._steps.values() if not t.done()}
        if not busy:
            return
        _done, late = await asyncio.wait(busy, timeout=STOP_WAIT_S / 2)
        for task in late:
            task.cancel()
        if late:
            await asyncio.wait(late, timeout=1)

    async def _battery_failed(self) -> float:
        """The battery's control step failed: its power as far as it is known. It keeps its last setpoint for a few
        steps; when it goes on failing nothing follows the house any more, so the battery is stopped (tried again
        every few steps, until its control works)."""
        self._bat_fails += 1
        bat = self.battery
        if bat is None:
            return 0.0
        if self.active and bat.mode != "off" and self._bat_fails % CONTROL_FAILS == 0:
            self._battery_idle(bat)
            try:
                res = await self._write_safe("battery", bat.adapter.async_stop)
                bat.last_message = "control failed: stopped" if res else "control failed: stop not confirmed"
            except Exception:  # noqa: BLE001 - tried again
                self._log_failure("battery_stop", "Stopping the battery after its control failed did not work")
        try:
            return bat.adapter.reading().power_w or 0.0
        except Exception:  # noqa: BLE001 - what it reads may be what failed: the chargers must still be controlled
            return 0.0

    def _log_failure(self, key: str, message: str) -> None:
        """Log a failing device with its traceback, once every 10 minutes (it is tried again soon)."""
        now = time.time()
        if now - self._failure_log.get(key, 0.0) >= 600:
            self._failure_log[key] = now
            _LOGGER.exception(message)

    async def _safe_state(self) -> None:
        """Stale grid data: chargers to a pause (or their minimum current) first, then the battery to 0 W. Each goes
        through its own write queue with priority (older commands still waiting are dropped, a call on its way is
        followed by the stop), so a hanging battery does not hold up a charger's reduction."""
        if not self.active:
            return
        await self._safe_chargers()
        if self.battery is not None:
            bat = self.battery
            bat.setpoint_w = 0.0
            bat.pi.state = None
            # the guard's help (and the base it worked from) is gone with the meter: after it comes back the
            # control starts over from what it measures, not from help given before
            if bat.guard is not None:
                bat.guard.reset()
            bat.guard_base = None
            measured = bat.adapter.reading().power_w
            if self._safe_bat_done and measured is not None and abs(measured) > SAFE_BAT_RESIDUAL_W \
                    and self._safe_bat_retries < SAFE_BAT_RETRIES:
                # confirmed, yet it still has power (a late command a slow device carried out after the stop, or a
                # device that ignored it): stop it again, a bounded number of times
                self._safe_bat_retries += 1
                self._safe_bat_done = self._safe_bat_again = False
            if not self._safe_bat_done:  # until confirmed (a failed stop is tried again on the next step)
                res = await self._write_safe("battery", self._battery_stop(self._safe_bat_again))
                self._safe_bat_done, self._safe_bat_again = bool(res), True
                if not res:
                    bat.last_message = ("stop on its way" if res is None
                                        else f"stop not confirmed: {getattr(res, 'reason', None) or 'failed'}")
            elif measured is not None and abs(measured) > SAFE_BAT_RESIDUAL_W:
                bat.last_message = f"stop not confirmed: still {measured:.0f} W after {self._safe_bat_retries} retries"
        # without the meter the limit cannot follow the house: the panels get their full power back (at once, then
        # again every half minute until the inverter shows it)
        await self._release_solar(force=not self._safe_solar_sent)
        self._safe_solar_sent = True

    async def _guard_switches(self, now: float, dt: float) -> None:
        """No grid meter: nothing new is switched on, but a device HomeEMS is the thermostat of still goes off at its
        limit (its maximum temperature, a lost temperature reading, its hours of the day done), and what HomeEMS runs
        on the solar surplus stops when the meter stays out: nobody sees the sun go."""
        self._steps_until = self.hass.loop.time() + STEP_WAIT_S
        out_s = now - (self._grid_lost_t or now)
        for load in self.loads.values():
            on = load.adapter.is_switch and load.adapter.is_on()
            if on:
                self._load_period(now, load)
                load.run_today_s += dt
            no_sun = out_s >= max(GRID_GRACE_S if self._grid_seen else GRID_START_S, _f(load.conf, CONF_SURPLUS_DELAY_S))
            if no_sun:
                load.surplus_active, load.surplus_since = False, None
            mine = self.active and load.enabled
            if load.held is not None and (no_sun and not load.hot_run or not mine):
                await self._device_step(load.subentry_id, partial(self.sun_only.meter_out, now, load),
                                        f"Giving {load.name} back failed")
                if load.held is None or load.held.get("back"):
                    continue  # else it waits for its minimum on time: its limits count meanwhile
            if not mine and load.ours is not None:
                await self._device_step(load.subentry_id, partial(self._leave_late, now, load),
                                        f"Letting go of {load.name} failed")
            if not mine:
                continue
            planned = load.planned_level(now)
            if planned in (LEVEL_LEGIONELLA, LEVEL_SURPLUS):  # the plan only expected that sun: nobody sees it now
                planned = LEVEL_OFF if load.daily or not load.thermal else LEVEL_NORMAL
            # on for the sun (or an hour of the plan that is over), not for the plan now
            over = no_sun and load.level in RUN_LEVELS and load.level != planned and not load.hot_run \
                and load.held is None and (self.import_price or 0.0) >= 0
            if not load.adapter.is_switch:
                if no_sun and load.held is None and not load.sun_only and not load.hot_run and not load.restored:
                    load.level = planned if over else load.level
                    await self._device_step(load.subentry_id, partial(self._control_thermostat, now, load, load.settings()),
                                            f"Setting the temperature of {load.name} failed")
                continue
            if not on:
                continue
            load.see_switch(now, True)
            if load.sun_only and (load.held is None or load.held["on"]):
                continue  # not taken, or on already when it was: not HomeEMS's to switch off
            settings = load.settings()
            done = load.daily and not load.hot_run and load.run_today_s >= load.daily_hours * 3600
            if over and load.ours:
                load.level = planned
            level = LEVEL_OFF if done else load.level
            target = self._switch_target(load, level, settings)
            want, reason = switch_decision(
                load.kind, load.sw, SwitchInputs(now, level, load.adapter.temperature(), target),
                _f(load.conf, CONF_MIN_ON_MIN) * 60, _f(load.conf, CONF_MIN_OFF_MIN) * 60, settings)
            if want:
                continue
            load.reason = reason
            await self._device_step(load.subentry_id, partial(self._guard_off, now, load), f"Switching {load.name} off failed")

    @staticmethod
    async def _guard_off(now: float, load: FlexRuntime) -> None:
        await load.adapter.async_switch(False)
        load.sw.on, load.sw.changed_t = False, now
        if load.held is not None:
            load.held["want"], load.held["sent"] = False, now  # else it seems switched off by hand
        else:
            load.ours, load.ours_t = False, now

    async def _stop_giving(self, wait: float | None = None) -> None:
        """No car gives power any more (no grid meter, HomeEMS off, Home Assistant stops)."""
        for ch in self.chargers.values():
            if ch.v2x is None or not (ch.adapter.discharging or (ch.adapter.power_w() or 0.0) < -CHARGING_W):
                continue
            ch.v2x.want_w = ch.v2x.export_w = 0.0
            try:
                await self._write_safe(f"charger:{ch.subentry_id}", ch.adapter.async_stop_discharge, wait=wait)
            except Exception as err:  # noqa: BLE001 - the next one must still be stopped
                _LOGGER.warning("Stopping the power from the car at %s failed: %s", ch.name, err)

    async def _safe_chargers(self) -> None:
        await self._stop_giving()
        for ch in self.chargers.values():
            # what this charger can really do without a meter: pause (no room is known), else its minimum; also a
            # charger HomeEMS thinks idle but that charges (a restart, its own app): what it does, not what we think
            charging = (ch.adapter.power_w() or 0.0) > CHARGING_W
            plugged = ch.adapter.connected()
            came, ch.plug_seen = plugged and not ch.plug_seen, plugged
            if came:
                ch.adapter.plugged_in()  # the pause once more: it may start by itself
            if ch.controller.current_a <= 0 and not charging and not plugged:
                continue
            can_pause = ch.adapter.can_pause()
            amps = 0.0 if can_pause else ch.controller.limits.min_current_a
            if ch.controller.current_a == amps and ch.limitation is None and not charging and not came:
                continue  # done before, nothing changed
            ch.controller.current_a = ch.current_a = amps
            sent = await self._write_safe(f"charger:{ch.subentry_id}", partial(ch.adapter.async_apply, amps, force=True))
            ch.limitation = None if sent and can_pause else ("cannot_pause" if sent else "safe_state_failed")

    # ------------------------------------------------------------- writes
    async def _write_latest(self, key: str, factory, wait: float | None = None):
        """Write to one actuator without letting a slow call hold the control loop. Per actuator one call at a
        time, in order; a command asked while one is on its way replaces any older one still waiting (latest wins),
        so a reduction asked now is the next thing sent, never an older raise. Returns the call's result when it
        finished within ``wait`` seconds, else None (it goes on in the background). An actuator held at its safe
        state (see ``_write_safe``) takes no normal command: None, nothing sent."""
        if key in self._write_hold:
            return None
        return await self._enqueue(key, factory, wait)

    async def _write_safe(self, key: str, factory, wait: float | None = None):
        """The safe state (stop, 0 W, a charger paused or at its minimum) with priority over normal commands: every
        command still waiting is dropped, and the actuator is held (normal commands refused) until
        ``_write_release``. A call already on its way cannot be called back (cancelling the coroutine does not undo
        what a slow device may still do), so the stop is sent right after it, as the last word. Returns the stop's
        result when it finished within ``wait`` seconds, else None (it still goes out)."""
        self._write_hold.add(key)
        self._write_next.pop(key, None)
        return await self._enqueue(key, factory, wait, safe=True)

    async def _battery_check(self, check: Callable[[], Any], event: str) -> None:
        """A check of the battery that may send something itself (its mode put back, a kick, the setpoint again), in
        the battery's own queue: a slow one does not hold the control step, and the newest setpoint follows it."""
        if self._write_busy("battery"):
            return

        async def run() -> None:
            try:
                msg = await check()
            except Exception:  # noqa: BLE001 - only a check
                self._log_failure(event, "A check of the battery failed")
                return
            if msg and self.battery is not None:
                self.battery.last_message = msg
                _LOGGER.info("%s", msg)
                self.hass.bus.async_fire(f"{DOMAIN}_event", {"type": event, "message": msg})

        await self._enqueue("battery", run, None, command=False)

    def _write_busy(self, key: str) -> bool:
        """A call to this actuator is on its way (or a command waits behind it)."""
        task = self._writes.get(key)
        return (task is not None and not task.done()) or key in self._write_next

    def _write_release(self, key: str) -> None:
        """The control takes the actuator back (fresh data, mode on, active): normal commands go out again, after
        the stop if that is still on its way."""
        self._write_hold.discard(key)

    async def _enqueue(self, key: str, factory, wait: float | None, safe: bool = False, command: bool = True):
        if command:
            self.write_state.setdefault(key, {}).update(asked_t=time.time(), safe=safe, confirmed=None)
        task = self._writes.get(key)
        if task is not None and not task.done():
            self._write_next[key] = factory
            return None
        task = self.entry.async_create_task(self.hass, self._run_writes(key, factory, command), f"{DOMAIN}_write_{key}")
        self._writes[key] = task
        if task.done():  # done at once (eagerly started, nothing to wait for)
            return task.result()
        try:
            async with asyncio.timeout(WRITE_WAIT_S if wait is None else wait):
                return await asyncio.shield(task)
        except TimeoutError:
            _LOGGER.debug("Write to %s still on its way: the control goes on", key)
            return None

    async def _run_writes(self, key: str, factory, command: bool = True):
        result = await (self._send(key, factory) if command else factory())
        while (nxt := self._write_next.pop(key, None)) is not None:
            try:
                result = await self._send(key, nxt)  # the newest command asked meanwhile
            except Exception as err:  # noqa: BLE001 - a later one may still go through
                _LOGGER.warning("Write to %s failed: %s", key, err)
        return result

    async def _send(self, key: str, factory):
        st = self.write_state.setdefault(key, {})
        st["sent_t"] = time.time()
        try:
            result = await factory()
        except Exception:
            st.update(confirmed=False, done_t=time.time())
            raise
        st.update(confirmed=bool(result), done_t=time.time())
        return result

    # ------------------------------------------------------------- setters used by entities/services
    async def async_set_active(self, active: bool) -> None:
        was, self.active = self.active, active
        if active:
            self._left.clear()
        else:
            self._pv_release_n = 0
            if was:
                await self._leave_devices()
            else:
                # off already: another controller may have the devices. Only what HomeEMS itself still has to undo
                async with self._tick_lock:
                    stop = self.write_state.get("battery", {})
                    if stop.get("safe") and not stop.get("confirmed"):
                        await self._stop_battery(again=True)
                    await self._release_solar(force=True)
        self._schedule_save()
        self._notify()

    def set_battery_mode(self, mode: str) -> None:
        if self.battery is not None:
            self.battery.mode = mode
            self.battery.pi.state = None
            self.request_replan()
            self._schedule_save()
            self._notify()

    def set_battery_trading(self, on: bool | None = None, margin: float | None = None,
                            reserve: float | None = None) -> None:
        """Allow or forbid selling stored energy to the grid, and its limits."""
        if self.battery is not None:
            if on is not None:
                self.battery.trading = on
            if margin is not None:
                self.battery.trade_margin = max(0.0, float(margin))
            if reserve is not None:
                self.battery.trade_reserve = min(100.0, max(0.0, float(reserve)))
            self.battery.buffer = None
            self.request_replan()
            self._schedule_save()
            self._notify()

    def _trade_conf(self) -> list:
        """The trading values of the settings form (to see whether they changed since)."""
        c = self.battery.conf if self.battery else {}
        return [bool(c.get(CONF_ALLOW_EXPORT)), _f(c, CONF_TRADE_MIN_MARGIN), _f(c, CONF_TRADE_RESERVE_SOC)]

    def update_charger(self, subentry_id: str, **values: Any) -> None:
        ch = self.chargers[subentry_id]
        at = values.pop("departure_at", None)
        per = ch.km_per_pct()
        if values.get("target_unit") == TARGET_KM and ch.target_unit != TARGET_KM and per:
            # to km: start from the range the percentage target gives now (in whole tens)
            ch.target_km = max(10.0, round(ch.target_soc * per / 10) * 10)
        if "target_unit" in values and values["target_unit"] not in TARGET_UNITS:
            raise ValueError("unknown_target_unit")
        if "goal_source" in values and values["goal_source"] not in GOAL_SOURCES:
            raise ValueError("unknown_goal_source")
        for key, value in values.items():
            if key == "manual_soc":
                ch.soc.manual(time.time(), float(value))
            else:
                setattr(ch, key, value)
        if ch.departure_day not in DEPARTURE_DAYS:
            ch.departure_day = DEPARTURE_NEXT
        if at is not None:
            # a chosen moment (any day, up to DEPARTURE_MAX_DAYS ahead): charged by then
            ts = at.timestamp() if isinstance(at, datetime) else float(at)
            now = time.time()
            if ts <= now:
                raise ValueError("departure_in_the_past")
            ch.departure_day, ch.departure_at = DEPARTURE_DATE, min(ts, now + DEPARTURE_MAX_DAYS * 86400)
            ch.forget_departure()
        elif "departure_day" in values or "departure" in values:
            ch.departure_at = None  # 'a day later' counts from the next departure time, as now set
            ch.forget_departure()
            self.charger_deadline(ch, time.time())
        elif {"mode", "goal_source"} & values.keys():
            ch.forget_departure()  # the departure that passed was of the choice before
        self._apply_charger_max(ch)
        self.request_replan()
        self._schedule_save()
        self._notify()

    def update_vehicle(self, subentry_id: str, manual_soc: float | None = None) -> None:
        v = self.vehicles[subentry_id]
        if manual_soc is not None:
            v.soc.manual(time.time(), float(manual_soc))
        self.request_replan()
        self._schedule_save()
        self._notify()

    async def async_update_load(self, subentry_id: str, **values: Any) -> None:
        load = self.loads[subentry_id]
        for key, value in values.items():
            setattr(load, key, value)
        if values.get("enabled") is False and self.active:
            # beside the control, as its own steps (a profile does this for several, some of them slow); a step
            # still busy goes first: the next one lets go then
            await self._device_step(subentry_id, partial(self._let_go_load, load), f"Letting go of {load.name} failed")
        load.last_write_t = 0.0  # apply a new comfort value right away
        self.request_replan()
        self._schedule_save()
        self._notify()

    def update_appliance(self, subentry_id: str, **values: Any) -> None:
        app = self.appliances[subentry_id]
        changed = False
        for key, value in values.items():
            if getattr(app, key, None) != value:
                changed = True
            setattr(app, key, value)
        if not changed:
            return  # the same value again: nothing to plan anew
        # a waiting job takes the new end time at once (a running cycle keeps its own), and the plan follows
        job = app.job
        fb = values.get("finish_by")
        if fb is not None and job is not None and job.status == JOB_WAITING and replaceable(job, app.tracker):
            # as for a new run: no further ahead than this appliance may be planned
            job.finish_by = min(fb, dt_util.now() + timedelta(hours=_f(app.conf, CONF_MAX_AHEAD_H))).timestamp()
        self.request_replan()
        self._schedule_save()
        self._notify()
