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
import copy
from functools import partial
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, time as dtime, timedelta
import logging
import math
import time
from typing import Any
import uuid

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .adapters import call_service, distance_km, read, reported_at
from .adapters.appliance import ApplianceAdapter
from .adapters.battery import BatteryAdapter
from .adapters.fleet import FLEET_KEY, BatteryFleet, FleetMember
from .adapters.charger import CHARGING_W, ChargerAdapter
from .adapters.flexload import FlexLoadAdapter, HvacModeUnsupported
from .adapters.sources import (
    build_solar, build_tariff, hourly_energy, hourly_means, price_entity_ids, price_hours, price_profile, price_signature,
    state_series,
    tariff_type,
)
from .const import (
    CONF_EV_HARD_LIMIT, CONF_EV_HARD_LIMIT_TRIP, CONF_RESERVE_MODE,
    KIND_COOLING, CONF_CURRENT_ENTITY, CONF_PHASE_ESTIMATE, PHASE_EVEN, PHASE_WORST,
    CONF_SURPLUS_ORDER, CONF_GRID_ORDER, SURPLUS_BATTERY, CONF_CONTROL_ENTITY, CONF_SUN_ONLY, CONF_SURPLUS_TEMP,
    CONF_EV_SURPLUS_NOTIFY, CONF_EV_SURPLUS_NOTIFY_W, CONF_EV_SURPLUS_NOTIFY_KWH,
    CONF_EV_NEGATIVE_CHARGE, CONF_EV_SUN_PAST_GOAL, CONF_EV_PLUG_REMINDER, CONF_EV_PLUG_REMINDER_TIME, CONF_EV_PLUG_REMINDER_PEOPLE,
    CONF_EV_CALENDAR, CONF_EV_CALENDAR_URL, CONF_EV_CALENDAR_FILTER, CONF_EV_CALENDAR_LEAD_MIN, CONF_EV_CALENDAR_DISTANCE, CONF_EV_CALENDAR_ROUTE,
    CONF_EV_CALENDAR_GEOCODE, CONF_EV_TRIP_RESERVE_KM, CONF_EV_CONSUMPTION,
    TARGET_KM, TARGET_PERCENT, TARGET_UNITS, GOAL_CALENDAR, GOAL_SOURCES,
    DEPARTURE_DATE, DEPARTURE_MAX_DAYS, CONF_ENERGY_SOURCE, ENERGY_AUTO, ENERGY_POWER, ENERGY_FAST, ENERGY_COUNTER, METER_ACCURATE,
    DEPARTURE_DAY_LATER, DEPARTURE_DAYS, DEPARTURE_NEXT, DEPARTURE_NONE, CONF_SOLAR_LEARN,
    CONF_GRID_FAST_INVERT, CONF_SETPOINT_INVERT, CONF_CONTROL_TYPE, CONF_WRITE_MIN_INTERVAL_S, CONF_WRITE_MIN_DELTA_W,
    CONF_MAX_CHARGE_W, CONF_MAX_DISCHARGE_W, CONF_DISPLAY_BATTERY, CONF_DISPLAY_GRID, CONF_DISPLAY_SOLAR, METER_COMBINED, METER_FAST, METER_AUTO, CONF_AUTO_DELAYS, with_old_choices, CONF_DEBUG_TAB, CONF_TECH_LOG, CONF_HOUSE_METERS,
    CONF_PI_FAST_STEP,
    SOLAR_KEYS, SUBENTRY_SOLAR, CONF_SOLAR_VALUE, SOLAR_SELF,
    CONF_IMPORT_LIMIT_W, CONF_NAME, CONF_ALLOW_EXPORT, CONF_TRADE_MAX_EXPORT_W, CONF_TRADE_MIN_MARGIN, CONF_TRADE_RESERVE_SOC, CONF_ALLOW_GRID_CHARGE, CONF_AUTO_SCHEDULE, CONF_BATTERY_MAY_SUPPLY, CONF_BAT_CHARGE_ENERGY, CONF_BAT_DISCHARGE_ENERGY, CONF_CAPACITY_KWH, CONF_AC_ENERGY, CONF_AC_POWER, CONF_BATTERY_POWER, CONF_BATTERY_POWER_INVERT,
    CONF_SOC_ENTITY, CONF_CHARGE_POWER, CONF_CHARGER_PHASE, CONF_CHARGER_PHASES, CONF_PHASE_ENTITY, CONF_PHASE_INTERVAL_MIN, CONF_V2X_EFFICIENCY, CONF_V2X_POWER, CONF_BATTERY_PHASE, CONF_GRID_GUARD,
    CONF_BATTERY_CHARGES_CAR, CONF_BATTERY_DELAY_S, CONF_BATTERY_FAST_DELAY_S, CONF_BATTERY_FAST_POWER,
    CONF_SOLAR_DELAY_S, CONF_SOLAR_FAST_DELAY_S, CONF_SOLAR_FAST_POWER,
    CONF_GRID_GUARD_A, CONF_GUARD_REFILL, CONF_GUARD_REFILL_LOW, CONF_GUARD_REFILL_TO, GRID_GUARD_OVER_A, CONF_CARE_MAX_SOC, CONF_CARE_MIN_SOC, CONF_CARE_MODE,
    CONF_CHARGER_POWER, CONF_CHARGER_ENERGY, CONF_CONFIRM_TIMEOUT_S, CONF_CONTROL_INTERVAL_S, CONF_DEFAULT_DEPARTURE, CONF_DEFAULT_FINISH,
    CONF_DEFAULT_TARGET_SOC, CONF_DISCHARGE_POWER, CONF_DURATION_MIN,
    CONF_ECONOMIC_GATE, CONF_END_DEBOUNCE_S, CONF_ENERGY_KWH, CONF_EV_CAPACITY_KWH, CONF_EV_EFFICIENCY,
    CONF_EV_SOLAR_PRIORITY, CONF_CHARGER_HOUSE_EXCLUDE, CONF_BRIDGE_W, CONF_EXPORT_COST, CONF_NET_METERING_END, CONF_EXPORT_LIMIT_W, CONF_PV_LIMIT_ENTITY, CONF_PV_LIMIT_ON, CONF_PV_LIMIT_SWITCH, CONF_PV_PEAK_W, CONF_NEGATIVE_LOADS, CONF_CAR_GOAL_FIRST, CONF_BATTERY_FIRST, CONF_EXTRA_PCT, CONF_FALLBACK_W, CONF_FUSE_A,
    CONF_GRID_DELAY_S, CONF_GRID_FAST_DELAY_S, CONF_GRID_FAST_POWER, CONF_GRID_MAX_AGE_S, CONF_GRID_POWER,
    CONF_GRID_POWER_INVERT, CONF_HISTORY_DAYS, CONF_HORIZON_H, CONF_HOUSE_ENTITY, CONF_HOUSE_EXCLUDE_PLANNED,
    CONF_HOUSE_SOURCE, CONF_LEARN, CONF_MAX_A, CONF_MAX_AHEAD_H, CONF_MAX_UP_STEP_A, CONF_MEASURE_DELAY_S,
    CONF_MIN_A, CONF_PHASE_CURRENTS, CONF_PHASE_CURRENTS_FAST, CONF_PHASES, CONF_PI_DEADBAND, CONF_PI_KI,
    CONF_PI_KP, CONF_PI_MAX_STEP, CONF_PI_TARGET, CONF_PLAN_INTERVAL_S, CONF_POWER_ENTITY, CONF_PRICE_ENTITY, CONF_PRICE_HISTORY_DAYS, CONF_PRICE_PREDICT_H, TARIFF_CURRENT,
    CONF_PROFILE_SHAPE, CONF_PROTECTED, CONF_RECENT_WEIGHT, CONF_RESPONSE_S, CONF_SAFETY_BAND_A,
    CONF_SAFETY_MARGIN_A, CONF_SETTLE_S, CONF_SLOT_MINUTES, CONF_SOLAR_POWER, CONF_START_DELAY_S, CONF_STOP_DELAY_S,
    CONF_TERMINAL_FACTOR, CONF_UPSCALE_DELAY_S, CONF_VOLTAGE, CONF_VOLTAGE_ENTITY, CONF_WEAR_COST, CONF_BATTERY_PRICE, CONF_BATTERY_CYCLES,
    CONF_WEEKDAY_WEIGHT, DEFAULTS, DOMAIN, HOUSE_SENSOR, STORAGE_VERSION, SUBENTRY_APPLIANCE, SUBENTRY_BATTERY, KIND_MONITOR, CONF_LEARN_SEPARATE, CONF_ENERGY_ENTITY,
    CONF_VEHICLE_OWN_SETTINGS, CONF_VEHICLE_PLUG_ENTITY,
    SUBENTRY_CHARGER, SUBENTRY_VEHICLE, CONF_VEHICLE_CHARGER, CONF_VEHICLE_TAG, CONF_VEHICLE_TAG_ENTITY, CONF_EV_SOC_ENTITY, CONF_EV_CAPACITY_ENTITY, CONF_EV_RANGE_ENTITY, CONF_BOOST_OFFSET, CONF_CHEAP_PCT, CONF_COMFORT_TEMP, CONF_DAILY_HOURS,
    CONF_ECO_OFFSET, CONF_EXPENSIVE_PCT, CONF_HYSTERESIS, CONF_KIND, CONF_MAX_TEMP, CONF_MIN_OFF_MIN, CONF_MIN_ON_MIN,
    CONF_MIN_TEMP, CONF_RATED_POWER_W, CONF_READY_BY, CONF_SETPOINT_INTERVAL_MIN, CONF_SURPLUS_DELAY_S, CONF_SURPLUS_W,
    CONF_USE_SURPLUS, KIND_DEFAULTS, KIND_PROGRAM,
    CONF_ROUNDTRIP_EFF, EFF_MODE_INTERNET, EFF_MODE_MANUAL, EFF_MODE_ROUNDTRIP, EFF_MODES, check_roundtrip_table, CONF_SETPOINT_ENTITY, roundtrip_setting,
)
from .core.appliance import (
    ACTIVE_STATES, JOB_CANCELLED, JOB_DONE, JOB_IDLE, JOB_RUNNING, JOB_STARTING, JOB_WAITING, Job, JobTracker,
    LearnedProfile, RunProfile, TrackerConfig, TrackerInputs, replaceable,
)
from .core.battery_control import (
    MODE_AUTO, MODE_OFF, MODE_ZERO_GRID, BatteryDecision, BatteryInputs, ChargeCostLedger, PIConfig, ZeroGridController, decide,
)
from .core.autotune import BatteryEnergyLearner, Gains, PlugDirectionCheck, RoundTripLearner, LoopTuner, PowerLearner, fits_from_history, hold_merge
from .core.battery_health import BatteryHealth
from .core.solar import SolarForecast, SolarLearner, SourceTracker
from .debug import DebugMonitor
from .core.bridge import BRIDGING, BatteryBridge, BridgeInputs
from .core.grid_guard import GridGuard
from .core.guard_refill import ChargePause, GuardRefill
from .core.curtail import FREE, CurtailInputs, SolarLimiter
from .core.report import EnergyLedger, month_back
from .core.battery_plan import BatterySpec
from .core.sensor_check import BatterySignCheck, ChargerCheck, GridResponseCheck, SetpointCheck
from .core.consumption import LEARN_HISTORY_DAYS, ConsumptionForecast, ConsumptionSettings, reserve_quantile
from .core.flexload import (
    LEVEL_BOOST, LEVEL_FREE, LEVEL_NORMAL, LEVEL_OFF, LEVEL_ON, LEVEL_SURPLUS, RUN_LEVELS, THERMAL_KINDS, FlexSpec, SwitchInputs,
    SwitchState, ThermalSettings, switch_decision, target_temperature,
)
from .ev_notify import EvNotifier
from .extras import Extras
from .techlog import TechLog, log_folder
from .core.ev import (
    EV_MODE_FAST, EV_MODE_MIN_SOLAR, EV_MODE_NORMAL, EV_MODE_OFF, EV_MODE_SMART, EV_MODE_SOLAR, ChargerLimits,
    CurrentControlConfig, CurrentController, EVPlanRequest, ReactionLearner, ReactionLearners, SessionEnergy,
    SocEstimator, CarRange, CarStop, STOP_SOC_LEAST, STOP_SOC_PAST, SunSurplus, immediate_cost, reaction_key, vehicle_tags,
)
from .core.notices import NoticeBoard
from .core import trips as trip_calc
from .core.grid import GridConnection
from .core.autoconf import HouseMeterJudge, LagLearner, config_signature
from . import ownership
from .profiles import ProfileManager
from .sun_only import SunOnly
from .v2x import ChargerV2X, v2x_on
from .core.phases import FULL, KEEP, POWER, SUN, PhaseSwitcher
from .core.price_forecast import PriceForecaster
from .core.measurement import FusedChannel, SignalBuffer
from .core.planner import ApplianceInput, EVInput, FlexInput, PlannerConfig, PlanResult
from .core.timeline import expected_roundtrip, interp_curve
from .core.battery_models import find_model
from .core.response_test import ResponseRefused, ResponseTest
from .core.efficiency_test import KIND_ROUNDTRIP, TEST_PCT, TEST_RUN_DELTA, EfficiencyTest, TestRefused
from .core.tariff import DynamicTariff, Tariff

_LOGGER = logging.getLogger(__name__)


def house_rows(required: str, add: list[str], sub: list[str],
               stats: dict[str, dict[float, float]]) -> list[tuple[float, float]]:
    """Hourly house use from hourly means: the sum of ``add`` minus ``sub``. ``required`` (the grid, or the house
    sensor) must have the hour; another sensor without it counts as 0: a solar inverter is unavailable at night, and a
    sensor added later has no history yet, which must not throw away the hours the grid did measure."""
    rows = []
    for ts in stats.get(required, {}):
        total = sum(stats.get(ent, {}).get(ts, 0.0) for ent in add) - sum(stats.get(ent, {}).get(ts, 0.0) for ent in sub)
        rows.append((ts, max(0.0, total)))
    return rows


def _wmedian(values: list[float], weights: list[float]) -> float:
    """The time-weighted median: the value below which half of the time lies."""
    pairs = sorted(zip(values, weights))
    half, acc = sum(weights) / 2, 0.0
    for v, w in pairs:
        acc += w
        if acc >= half:
            return v
    return pairs[-1][0]


def _minute_medians(samples: list[tuple]) -> tuple[list[list[int] | None], list[int]]:
    """Per minute of a quarter [grid, house, solar, battery, devices] as time-weighted medians of the control steps
    (``(minute, dt, grid, battery, solar, devices)``), None for a minute with too little measured; and per minute
    how many readings the grid meter gave (its sample rate: a median of a few readings says little)."""
    out: list[list[int] | None] = []
    counts: list[int] = []
    for m in range(15):
        rows = [r for r in samples if r[0] == m and r[1] > 0]
        counts.append(sum(1 for k, r in enumerate(rows) if k == 0 or r[2] != rows[k - 1][2]) if rows else 0)
        if sum(r[1] for r in rows) < 12:
            out.append(None)
            continue
        w = [r[1] for r in rows]
        house = [max(0.0, r[2] + r[4] - r[3] - r[5]) for r in rows]
        out.append([round(_wmedian([r[2] for r in rows], w)), round(_wmedian(house, w)), round(_wmedian([r[4] for r in rows], w)),
                    round(_wmedian([r[3] for r in rows], w)), round(_wmedian([r[5] for r in rows], w))])
    return out, counts


TRIP_REFRESH_S = 900.0  # how often a charger's calendar is read for the next departure
TRIP_INITIAL_WAIT_S = 20.0  # the calendars read before the first plan, at most this long
# just plugged in, cars told apart by their tag: no charging and no plan until the tag says which car it is (seen: the
# tag 10 s after plugging in, meanwhile a stale state of charge of another car and a plan that started charging)
CAR_ID_WAIT_S = 90.0
# a planned quarter is held (charging on to its end) only once the inputs settled: not in the first minutes after
# plugging in or a start, when the car, the calendar and the readings are still coming in
HOLD_SETTLE_S = 180.0
ICAL_MAX_BYTES = 10 * 1024 * 1024  # a calendar feed larger than this is not read


def _f(conf: dict, key: str) -> float:
    value = conf.get(key, DEFAULTS.get(key))
    return float(value) if value is not None else 0.0


def _parse_time(text: Any, fallback: str) -> dtime:
    try:
        return dtime.fromisoformat(str(text or fallback))
    except ValueError:
        return dtime.fromisoformat(fallback)


def local_at(day, t: dtime, tz) -> datetime:
    """Clock time ``t`` on local date ``day`` in the calendar: a time that does not exist (the clock jumps ahead) is
    the moment just after the jump; a time that occurs twice (the clock goes back) is the first of the two."""
    naive = datetime.combine(day, dtime(t.hour, t.minute, t.second))
    aware = naive.replace(tzinfo=tz, fold=0)
    # normalised through UTC: a non-existent wall time comes out as the real moment after the jump
    return aware.astimezone(dt_util.UTC).astimezone(tz)


def next_occurrence(t: dtime, now: datetime, days_later: int = 0) -> datetime:
    """Next local datetime with clock time ``t`` (today or tomorrow), ``days_later`` local dates after that: whole
    calendar days, not 24 h (a day with a clock change has 23 or 25)."""
    tz = now.tzinfo
    candidate = local_at(now.date(), t, tz)
    if candidate <= now:
        candidate = local_at(now.date() + timedelta(days=1), t, tz)
    if days_later:
        candidate = local_at(candidate.date() + timedelta(days=days_later), t, tz)
    return candidate


# ======================================================================= devices


GRID_CHARGING = ("plan_grid_charge", "manual_charge")  # reasons to charge from the grid


@dataclass
class BatteryRuntime:
    subentry_id: str
    name: str
    conf: dict
    adapter: BatteryAdapter
    pi: ZeroGridController
    mode: str = MODE_AUTO
    test: EfficiencyTest | None = None  # an efficiency test in progress (or the last one, finished)
    counter_stats: dict | None = None  # the battery's own counters over the last days: energy in, out, round trip
    ledger: ChargeCostLedger = field(default_factory=ChargeCostLedger)
    decision: BatteryDecision | None = None
    setpoint_w: float = 0.0
    want_w: float = 0.0  # the grid charging it wants now, before the connection's room (for the battery first)
    last_watchdog: float = 0.0
    last_message: str | None = None
    last_write: object = None  # the adapter's result of this step's write (None: nothing written)
    tuner: LoopTuner | None = None
    fast_step_w: float = 0.0  # the fast step as set up (the oscillation guard may pause it)
    trading: bool = False  # may sell stored energy to the grid when that pays
    trade_margin: float = 0.0  # earnings per kWh sold before selling is worth it
    trade_reserve: float = 0.0  # never sell below this state of charge (%)
    energy: BatteryEnergyLearner = field(default_factory=BatteryEnergyLearner)
    roundtrip: RoundTripLearner = field(default_factory=RoundTripLearner)  # by energy meters, over whole cycles
    plug_io: list = field(default_factory=lambda: [0.0, 0.0])  # the plug's energy in and out (kWh), added up here
    _plug_meter: float | None = None
    plug_check: PlugDirectionCheck = field(default_factory=PlugDirectionCheck)  # does the plug see the way out?
    sign_check: BatterySignCheck = field(default_factory=BatterySignCheck)  # the battery power's sign and unit
    sp_check: SetpointCheck = field(default_factory=SetpointCheck)  # does it follow the setpoint, which way, how fast
    health: BatteryHealth = field(default_factory=BatteryHealth)  # its capacity over the months
    _plug_dir: list = field(default_factory=lambda: [0.0, 0.0, 0.0, 0.0])  # meter in/out, power in/out per direction
    power_io: list = field(default_factory=lambda: [0.0, 0.0])  # the battery's own power added up, in and out (kWh)
    test_results: dict = field(default_factory=dict)  # per kind of test (roundtrip, curve): what it last measured
    test_pct: float = TEST_PCT  # % state of charge per part of the round-trip test
    eff_mode: str = EFF_MODE_INTERNET  # which efficiency the plan uses: internet, roundtrip or curve
    eff_learning: bool = True  # adjust it with what everyday use measures
    eff_table: list = field(default_factory=list)  # the user's own round trip per power: [(W, share), ...]
    last_t: float = 0.0
    sold: bool = False  # energy was sold since the last recharge: keep the buffer for the house
    buffer: tuple[float, float, float, float] | None = None  # (time, reserve soc, extra kWh, trend)
    guard: GridGuard | None = None  # keeps the current on its phase below a limit (when set up)
    refill: GuardRefill | None = None  # charges it between peaks when nearly empty (when set up)
    pause: ChargePause = field(default_factory=ChargePause)  # grid charging waits a moment after it helped
    guard_base: float | None = None  # the setpoint when the guard started helping (the PI rests meanwhile)
    grid_capped: bool = False  # charging from the grid less than it wants: the connection has no more room


# what a car with settings of its own keeps (and its departure time)
CAR_VALUES = ("mode", "target_soc", "target_km", "target_unit", "min_soc", "departure_day", "max_current_a", "price_cap",
              "priority_kwh", "energy_target_kwh", "goal_source")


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
    departure_day: str = DEPARTURE_NEXT  # next departure time, a day later (this charge only), or none
    departure_at: float | None = None  # the deadline fixed when 'a day later' was chosen
    energy_target_kwh: float = 10.0  # used when the SOC is unknown
    form: dict | None = None  # what the settings form gave the values the dashboard can change
    unknown_since: float | None = None  # since when the charger does not tell whether a car is plugged in
    first_t: float | None = None  # the first control step after the start
    max_current_a: float = 0.0  # the user's limit on the charging current (0: the charger's maximum from the settings)
    paused: bool = False  # paused by hand: no charging until resumed (the mode stays as it was)
    charge_on: bool = False  # charge on by hand, past the (estimated) target, until the car stops taking power
    charge_on_idle_s: float = 0.0  # how long the car has taken nothing while offered current (charging on)
    price_cap: float = 0.0  # charge from the grid only below this import price (0: no limit); priority and sun always
    priority_kwh: float = 0.0  # without a state of charge: this much right after connecting, whatever the price
    session_kwh: float = 0.0  # charged since the car was connected
    session_cost: float = 0.0  # what it cost: grid energy at the import price, sun at the export price it did not earn
    session_solar_kwh: float = 0.0  # of which from the sun
    session_start: float | None = None  # when the car was connected
    was_connected: bool = False
    wanted_a: float = 0.0
    current_a: float = 0.0
    connected: bool = False
    reason: str = ""
    planned_kwh: float = 0.0
    shortfall_kwh: float = 0.0
    next_start: float | None = None
    plan_power: list[tuple[float, float, float]] = field(default_factory=list)  # (start, end, W)
    # the planned quarter it is charging in: a new plan does not stop it halfway (start, end, W)
    slot_hold: tuple[float, float, float, float | None] | None = None
    # measured power / power the commanded current should give (0.33: the car charges on 1 of 3 phases)
    power_ratio: PowerLearner = field(default_factory=lambda: PowerLearner(0.2, 1.15, min_s=900))
    check: ChargerCheck = field(default_factory=ChargerCheck)  # its power sensor's sign and unit
    last_t: float = 0.0
    # a rise on the charger's phase that its own (slower) meter has not shown yet: taken as the car starting
    own_ref_t: float | None = None  # receive time of the charger's last power reading
    own_ref_load: float = 0.0  # the load on its phase that is not the charger (A), as far as its readings explain
    own_ref_a: float = 0.0  # the charger's own current in that reading (A)
    rise_since: float | None = None  # since when the phase is higher than then
    rise_load: float = 0.0  # the load on its phase a moment ago, while the car took nothing (A)
    raise_t: float | None = None  # when HomeEMS last sent a higher current (the car may still be starting on it)
    start_sent_t: float | None = None  # when HomeEMS last started it from a pause, until the car draws power
    start_lag_s: float | None = None  # how long the car took to draw power after a start (learned)
    draw_t: float | None = None  # when the car last drew power
    device_max_a: float | None = None  # the highest current the charger's setting takes now
    tag_wait_t: float | None = None  # plugged in, and the charger has no tag (card) for it: since when
    tag_missing: bool = False  # ... for so long that it waits for one
    car_stop: CarStop = field(default_factory=CarStop)  # the car stopped charging by itself
    own_stop_soc: float | None = None  # where the charger's own car did so the last time (its own limit)
    sun: SunSurplus = field(default_factory=SunSurplus)  # the surplus it follows, without the blips
    sun_run: bool = False  # it charges on the sun: a dip is waited out (the stop delay), also when all of it is gone
    limitation: str | None = None  # why the charger cannot do what HomeEMS decided (e.g. it cannot pause)
    adopted: bool = False  # the charging going on at start (a restart, a reload) taken over
    base_response_s: float = 0.0  # the reaction time from the settings (plus the measuring delay)
    reactions: ReactionLearners = field(default_factory=ReactionLearners)  # per car: the reaction seen in control
    session_energy: SessionEnergy = field(default_factory=SessionEnergy)  # this session's kWh (meter, else power)
    power_jump_t: float = -1e9  # when its power last jumped (a car starting or stopping)
    last_power_w: float | None = None
    unplugged_t: float | None = None  # when the car was unplugged (None: plugged in, or not seen leaving)
    last_deadline: float | None = None  # the departure planned for (smart mode)
    overdue: bool = False  # that departure passed with the car still plugged in and not full: charge on now
    own_soc: SocEstimator | None = None  # the charger's own car (from its settings): any car no tag tells apart
    car: VehicleRuntime | None = None  # the car set up of its own that charges now (by its tag); None: own_soc
    own_range: CarRange = field(default_factory=CarRange)  # the range of the charger's own car
    target_unit: str = TARGET_PERCENT  # the target as a state of charge or as a range
    target_km: float = 0.0  # the target as range (km)
    km_ready: bool = False  # the car plugged in is known, with its state of charge and range: km can be turned into %
    car_known: bool = False  # which car is plugged in is known (its tag, or the only car there is): a % for km is its own
    last_car: VehicleRuntime | None = None  # the car last recognised by its tag: the guess while none is known now
    # the next departure from the calendar: {"at", "start", "title", "location", "km" (there and back, or None)}
    trip: dict | None = None
    trip_applies: bool = False  # that trip is the departure planned for now: what it needs counts
    goal_source: str = GOAL_CALENDAR  # follow the calendar (when there is one) or the fixed target
    trip_checked: float = 0.0  # when the calendar was last read
    limit_hold: bool = False  # at the hard limit, until the state of charge is a percent below it
    session_prices: list = field(default_factory=list)  # [(moment, import price)] while plugged in: the savings
    surplus_day: str | None = None  # the day the notice of solar surplus was given (once a day)
    surplus_w: deque = field(default_factory=lambda: deque(maxlen=10))  # delivered to the grid, a sample a minute
    remind_day: str | None = None  # the day the reminder to plug in was given (once a day)
    car_manual: str | None = None  # the car at the charger as chosen by hand, until it is unplugged
    # a car with settings of its own brings them along: whose the values above are now (None: the charger's), and the
    # charger's own while they are a car's
    values_of: str | None = None
    own_values: dict | None = None
    v2x: ChargerV2X | None = None  # its car may give power back (None: not set up)
    phase_switch: PhaseSwitcher | None = None  # it can switch between one and all phases (None: it cannot)
    phase_auto: bool = True  # the switch on the dashboard
    # what the car takes on the phases not in use now (``power_ratio`` is for those in use)
    other_ratio: PowerLearner = field(default_factory=lambda: PowerLearner(0.2, 1.15, min_s=900))

    def __post_init__(self) -> None:
        if self.own_soc is None:
            self.own_soc = self.soc

    def values(self) -> dict:
        """The values a car with settings of its own keeps for itself."""
        return {**{k: getattr(self, k) for k in CAR_VALUES}, "departure": self.departure.isoformat()}

    def load_values(self, values: dict | None) -> None:
        for key in CAR_VALUES:
            if values and values.get(key) is not None:
                setattr(self, key, values[key])
        if values and values.get("departure"):
            self.departure = _parse_time(values["departure"], "07:00:00")
        if self.departure_day == DEPARTURE_DATE:  # a chosen moment was of that charge
            self.departure_day = DEPARTURE_NEXT
        self.departure_at, self.last_deadline, self.overdue = None, None, False

    @property
    def car_conf(self) -> dict:
        """The settings of the car charging now: capacity, efficiency."""
        return self.car.conf if self.car is not None else self.conf

    @property
    def range(self) -> CarRange:
        """The range of the car charging now."""
        return self.car.range if self.car is not None else self.own_range

    @property
    def phases(self) -> int:
        """The phases it charges on now."""
        return self.phase_switch.active if self.phase_switch is not None else int(self.conf.get(CONF_CHARGER_PHASES) or 1)

    def use_phases(self, phases: int) -> None:
        """The charger was switched to one phase, or back to all: what the car takes is learned for each apart."""
        ps = self.phase_switch
        if ps is None:
            return
        ps.active = phases
        if self.controller.limits.phases != phases:
            self.controller.limits.phases = phases
            self.power_ratio, self.other_ratio = self.other_ratio, self.power_ratio

    @property
    def full_ratio(self) -> PowerLearner:
        """What the car takes on all phases."""
        one = self.phase_switch is not None and self.phase_switch.active != self.phase_switch.many
        return self.other_ratio if one else self.power_ratio

    def km_per_pct(self) -> float | None:
        """How far a percent of the battery goes: learned from the car's range, else from the consumption set.
        While the car plugged in is not known (not plugged in, or its tag not seen yet): of the car last
        recognised, an estimate (see car_known)."""
        car = self.car or self.last_car
        rng = car.range if car is not None else self.own_range
        if rng.per_pct:
            return rng.per_pct
        cap = car.soc.capacity_kwh if car is not None else self.soc.capacity_kwh
        # the car's own consumption when set, else the charger's
        cons = _f(car.conf, CONF_EV_CONSUMPTION) if car is not None and car.conf.get(CONF_EV_CONSUMPTION) else 0.0
        cons = cons or _f(self.conf, CONF_EV_CONSUMPTION)
        return cap / cons if cons > 0 and cap > 0 else None

    @property
    def estimate_car(self) -> str | None:
        """The car an estimate is made for while the car plugged in is not known (None: the charger's own settings)."""
        car = self.car or self.last_car
        return car.name if car is not None else None

    @property
    def has_calendar(self) -> bool:
        return bool(self.conf.get(CONF_EV_CALENDAR) or self.conf.get(CONF_EV_CALENDAR_URL))

    @property
    def follows_calendar(self) -> bool:
        """The goal comes from the calendar: chosen, and the charger has a calendar."""
        return self.goal_source == GOAL_CALENDAR and self.has_calendar

    def trip_soc(self) -> float | None:
        """The state of charge the calendar's next trip needs (there and back plus the reserve)."""
        if not self.trip or not self.trip.get("km"):
            return None
        return trip_calc.trip_soc(self.trip["km"], _f(self.conf, CONF_EV_TRIP_RESERVE_KM), self.km_per_pct())

    @property
    def goal_soc(self) -> float:
        """The state of charge to charge to. Following the calendar: what the trip to the next event needs (there
        and back plus the reserve). Otherwise, and when that trip's distance is not known: the fixed target (as
        range when set in km)."""
        limit = self.hard_limit
        need = self.trip_soc() if self.trip_applies else None
        if need is not None:
            return min(need, limit)
        goal = min(self.target_soc, limit)
        per = self.km_per_pct() if self.target_unit == TARGET_KM and self.km_ready and self.target_km > 0 else None
        if per:
            goal = min(limit, self.target_km / per)
        return goal

    @property
    def stop_soc(self) -> float | None:
        """Where the car charging now stopped by itself the last time (None: it did not, before it was full)."""
        return self.car.stop_soc if self.car is not None else self.own_stop_soc

    def keep_stop_soc(self, soc: float | None) -> None:
        if self.car is not None:
            self.car.stop_soc = soc
        else:
            self.own_stop_soc = soc

    def car_takes_kwh(self, needed: float) -> float:
        """What the car will take of ``needed``: nothing once it stopped by itself, else up to where it did so the
        last time. Only what the battery and the devices count on: the car is still offered all of it."""
        if self.car_stop.done:
            return 0.0
        soc, stop, cap = self.soc.soc, self.stop_soc, self.soc.capacity_kwh
        if stop is None or soc is None or cap <= 0:
            return needed
        eff = max(0.5, min(1.0, _f(self.car_conf, CONF_EV_EFFICIENCY)))
        return min(needed, max(0.0, (stop - soc) / 100 * cap / eff))

    @property
    def hard_limit(self) -> float:
        """The state of charge it never charges past (100: no limit), whatever the price, the sun or the mode: the
        car's own, else the charger's. A trip that needs more goes before it, unless that was switched off."""
        own = self.car.hard_limit if self.car is not None else None
        limit = min(100.0, max(50.0, float(own or _f(self.conf, CONF_EV_HARD_LIMIT) or 100.0)))
        if limit < 100 and self.trip_applies and self.conf.get(CONF_EV_HARD_LIMIT_TRIP, True):
            return max(limit, self.trip_soc() or 0.0)
        return limit

    def hard_limit_reached(self) -> bool:
        """At the limit; once there, until the car is a percent below it (it must not switch on and off around it).
        Without a state of charge there is nothing to go by."""
        soc, limit = self.soc.soc, self.hard_limit
        self.limit_hold = limit < 100 and soc is not None and soc >= limit - (1.0 if self.limit_hold else 0.2)
        return self.limit_hold

    def energy_needed_kwh(self) -> float:
        soc = self.soc.soc
        cap = self.soc.capacity_kwh  # from the car's own sensor when it has one, else as set
        eff = max(0.5, min(1.0, _f(self.car_conf, CONF_EV_EFFICIENCY)))
        if soc is None or cap <= 0:
            # without a state of charge: the charge target in kWh, less what this session already charged
            return max(0.0, self.energy_target_kwh - self.session_kwh)
        return max(0.0, (self.goal_soc - soc) / 100 * cap / eff)

    @property
    def energy_proof(self) -> str | None:
        """What proves the energy that went into the car: its state of charge, the charger's kWh meter or its
        power; None: nothing (a kWh target cannot be reached by proof, only the departure ends the charging)."""
        if self.soc.soc is not None:
            return "soc"
        if self.conf.get(CONF_CHARGER_ENERGY):
            return "meter"
        if self.conf.get(CONF_CHARGER_POWER):
            return "power"
        return None

    @property
    def reaction(self) -> ReactionLearner:
        """The reaction learned for the car at the charger now (each car responds in its own way)."""
        return self.reactions.get(reaction_key(self.car.subentry_id if self.car is not None else None, self.phases))


@dataclass
class VehicleRuntime:
    """A car of its own at a charger, told apart by the tag (card) it charges with: its own capacity and state of
    charge, estimated between its own readings from the energy that went into it."""

    subentry_id: str
    name: str
    conf: dict
    soc: SocEstimator
    charger_id: str | None
    tag_entity: str | None
    tags: list[str]  # one car may charge with more than one tag (card)
    range: CarRange = field(default_factory=CarRange)
    values: dict | None = None  # its own mode, target, departure, ... (None: not used yet)
    hard_limit: float | None = None  # never charged above this (None: the charger's limit)
    stop_soc: float | None = None  # where it stopped charging by itself the last time (its own limit)

    @property
    def own_settings(self) -> bool:
        return bool(self.conf.get(CONF_VEHICLE_OWN_SETTINGS))

    @property
    def plug_entity(self) -> str | None:
        return self.conf.get(CONF_VEHICLE_PLUG_ENTITY) or None

    def charges_now(self, hass: HomeAssistant) -> bool:
        st = hass.states.get(self.tag_entity or "")
        return st is not None and self.has_tag(st.state)

    def has_tag(self, value: Any) -> bool:
        v = _norm_tag(value)
        return v != "" and v in (_norm_tag(t) for t in self.tags)


def _norm_tag(value: Any) -> str:
    v = str(value if value is not None else "").strip().lower()
    return "" if v in ("unknown", "unavailable", "none", "null") else v


def _r3(v: float | None) -> float | None:
    return round(v, 3) if v is not None else None


def _export_limit(value: Any) -> float | None:
    """The grid's export limit (W): empty is no limit, 0 is no export at all."""
    if value is None or value == "":
        return None
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return None


def _r0(v: float | None) -> float | None:
    return round(v) if v is not None else None


@dataclass
class MonitorRuntime:
    """A device that is only measured: shown apart, and learned apart in the forecast when that helps."""

    subentry_id: str
    name: str
    conf: dict
    # with an energy meter: its reading when we first saw it today (local day), and when that was
    e_since: float | None = None
    e_since_t: float = 0.0
    e_day: str = ""

    @property
    def learn_separately(self) -> bool:
        return bool(self.conf.get(CONF_LEARN_SEPARATE, True))

    @property
    def energy_entity(self) -> str | None:
        return self.conf.get(CONF_ENERGY_ENTITY) or None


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
    finish_retry_t: float | None = None  # the switch-off after a run failed: tried again then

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


@dataclass
class FlexRuntime:
    """Heating, cooling, hot water or a daily switched load."""

    subentry_id: str
    name: str
    conf: dict
    adapter: FlexLoadAdapter
    kind: str
    comfort: float | None = None  # comfort setpoint (thermal), adjustable from the dashboard
    daily_hours: float = 0.0
    enabled: bool = True  # HomeEMS may control this device
    power: PowerLearner = field(default_factory=lambda: PowerLearner(30.0, 100_000.0, min_s=1800))  # W while running
    level: str = LEVEL_NORMAL
    reason: str | None = None
    target: float | None = None
    sw: SwitchState = field(default_factory=SwitchState)
    run_today_s: float = 0.0
    period_end: float | None = None  # end of the current "ready by" period
    last_write_t: float = 0.0
    write_failed_t: float = 0.0  # the thermostat refused the last setpoint (the next try waits the interval)
    written_target: float | None = None
    surplus_since: float | None = None
    surplus_low_since: float | None = None
    surplus_active: bool = False
    levels: list[tuple[float, float, str]] = field(default_factory=list)  # from the plan
    temps: list[tuple[float, float]] = field(default_factory=list)  # with a learned model: the temperature expected
    planned_s: float = 0.0
    shortfall_s: float = 0.0
    restored: bool = True  # thermostat is back at comfort (after control was switched off)
    before_target: float | None = None  # the device's own setpoint before HomeEMS first changed it (to give back)
    form: dict | None = None  # what the settings form gave the values the dashboard can change
    ours: bool | None = None  # what HomeEMS last switched it to (None: nothing yet)
    give_back_t: float = 0.0  # when giving the setpoint back was last tried
    setback: float = 0.0  # a profile: this many degrees less heating, or less cooling
    bridge: BatteryBridge = field(default_factory=BatteryBridge)  # running on surplus with the battery's help
    on_t: float | None = None  # when HomeEMS switched it on (pending in the budget until its power shows)
    held: dict | None = None  # only on surplus: taken now, with how it was found (see sun_only.py)
    sun_skip: bool = False  # changed by hand while taken: left alone until this surplus is over

    @property
    def sun_only(self) -> bool:
        return bool(self.conf.get(CONF_SUN_ONLY))

    @property
    def uses_sun(self) -> bool:
        return self.sun_only or bool(self.conf.get(CONF_USE_SURPLUS))

    @property
    def thermal(self) -> bool:
        return self.kind in THERMAL_KINDS

    @property
    def daily(self) -> bool:
        return self.daily_hours > 0 and not self.sun_only and not (self.thermal and not self.adapter.is_switch)

    def comfort_now(self) -> float | None:
        """The comfort temperature as set, without what a profile takes off."""
        return self.adapter.comfort_from_entity() or self.comfort

    def settings(self) -> ThermalSettings | None:
        comfort = self.comfort_now()
        if not self.thermal or comfort is None:
            return None
        c = self.conf
        if self.setback:
            comfort += self.setback if self.kind == KIND_COOLING else -self.setback
            if c.get(CONF_MIN_TEMP) is not None:
                comfort = max(comfort, float(c[CONF_MIN_TEMP]))
            if c.get(CONF_MAX_TEMP) is not None:
                comfort = min(comfort, float(c[CONF_MAX_TEMP]))
        return ThermalSettings(
            self.kind, comfort, boost_offset=_f(c, CONF_BOOST_OFFSET), eco_offset=_f(c, CONF_ECO_OFFSET),
            min_temp=float(c[CONF_MIN_TEMP]) if c.get(CONF_MIN_TEMP) is not None else None,
            max_temp=float(c[CONF_MAX_TEMP]) if c.get(CONF_MAX_TEMP) is not None else None,
            hysteresis=_f(c, CONF_HYSTERESIS),
            surplus_temp=float(c[CONF_SURPLUS_TEMP]) if c.get(CONF_SURPLUS_TEMP) is not None else None,
        )

    def planned_level(self, now: float) -> str:
        for s0, s1, lv in self.levels:
            if s0 <= now < s1:
                return lv
        return LEVEL_OFF if self.daily or self.kind not in THERMAL_KINDS else LEVEL_NORMAL


# ======================================================================= runtime


CHARGER_JUMP_W = 1000.0  # a change of a charger's power this large is a car starting or stopping
CHARGER_SETTLE_S = 12.0  # after a charger was switched or jumped: the battery holds this long (see _charger_settling)
GRID_GRACE_S = 20.0  # grid meter gone: the devices hold their last setting this long before the safe state
BAT_SOC_STALE_S = 1800.0  # a state of charge not reported again (not even unchanged) for this long is unknown
BAT_SOC_GRACE_S = 60.0  # battery state of charge gone: the battery holds this long before it goes to 0 W
BAT_PLAN_SOC_KEEP_S = 900.0  # and the plan goes on with the last known one this long
TAG_MISSING_S = 120.0  # plugged in without a tag (card) this long: the charger waits for one
UNPLUG_FORGET_S = 60.0  # unplugged this long: a state of charge entered by hand is forgotten
RESPONSE_TEST_MAX_S = 600.0  # a reaction test takes a few minutes: past this it has stalled
# a start (from a pause): how long a charger and car take until the car draws power (go-e: the simulated unplugging,
# the car waking up), learned per charger; a planned quarter is started this much earlier, so the car charges from
# its first second (at most START_LEAD_MAX_S early)
START_LAG_DEFAULT_S = 20.0
START_LEAD_MAX_S = 45.0
OVERLOAD_CONFIRM_S = 3.0  # a charger above the room this long (or OVERLOAD_HARD_A above it) gets the safety cut
OVERLOAD_HARD_A = 6.0
CAR_PLUG_MATCH_S = 900.0  # a car that says it is plugged in is at the charger that got its car this close to it
CAR_RESUME_S = 600.0  # a car that drew power this recently may start again by itself (its own pause): its rise is its own
START_WATCH_S = 300.0  # a start the car has not answered within this long is no longer "starting"
CHARGER_RISE_GRACE_S = 10.0  # how long a rise on the charger's phase may wait for the charger's own meter
CHARGER_RAISE_WINDOW_S = 60.0  # a rise counts as the car's only this long after HomeEMS sent it a higher current
CHARGE_ON_DONE_S = 180.0  # charging on by hand ends when the car has taken nothing this long while offered current
LOAD_PENDING_S = 30.0  # a load switched on counts as pending this long before its power must show
WRITE_WAIT_S = 2.0  # a control step waits this long for a device call, then goes on without it
THERMO_CONFIRM_S = 120.0  # a thermostat shows a setpoint HomeEMS wrote within this; after it a difference is by hand
HA_STOP_WAIT_S = 20.0  # Home Assistant stops: leaving the devices takes at most this long
HISTORY_RETRY_S = 900.0  # the recorder gave no history: read again after this
CONNECTION_LOST_S = 900.0  # a charger that dropped off the network keeps its car (and session) this long
ADOPT_WAIT_S = 90.0  # after a start: how long a charger's first reading is waited for before it is controlled
PV_RELEASE_TRIES = 10  # with control off the inverter gets its power back at most this often
STOP_WAIT_S = 10.0  # unload / shadow mode: how long the stop is waited for (it still goes out after that)
SAFE_BAT_RESIDUAL_W = 150.0  # a stopped battery measured above this has not stopped (a late command, ignored stop)
SAFE_BAT_RETRIES = 3  # stops sent again at most, after which it is reported
BAT_SUN_CONFIRM_S = 90.0  # a battery offered the sun that takes nothing for this long gives its room to the car
BAT_RAISE_WINDOW_S = 20.0  # a higher battery charge counts as pending this long before the meter must show it
CHARGER_RATIO_MIN_S = 120.0  # steady charging before the plan uses what the car really takes


class HomeEMSRuntime:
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
        self.price_fc: dict[str, PriceForecaster] = {k: PriceForecaster() for k in ("imp", "mkt", "exp")}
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
        self._build_devices()
        self.profiles = ProfileManager(self, entry.subentries)

        self.hub_device_id: str | None = None  # set by async_setup_entry
        self.active = False  # write to devices (False = shadow mode)
        self.plan: PlanResult | None = None
        self.plan_error: str | None = None
        self.tariff: Tariff | None = None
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
        self.limiter = SolarLimiter()  # the solar inverter at prices below zero
        self.pv_limited = False  # HomeEMS limited or switched off the inverter (and must give it back)
        self.pv_restore: float | None = None  # the limit's value before HomeEMS limited it
        # which actuator that value belongs to (entity and unit): it is never written to another one
        self.pv_restore_for: dict | None = None
        self._pv_switch_t = -1e9  # when the switch that makes the limit count was last turned on
        self._pv_release_n = 0  # how often in a row
        self._safe_solar_sent = False
        self._sun_guess_w = 0.0  # the sun counted in the gross load without a measurement (W)
        self._history_retry_t = 0.0  # the recorder gave nothing: not read again before this
        self._pv_release_t = 0.0  # when the give-back was last sent (resent until the inverter confirms it)
        self.response_tests: dict[str, ResponseTest] = {}  # reaction tests per device ("battery", "solar", charger id)
        self.response_results: dict[str, dict] = {}  # what the last reaction test of each device measured
        self._battery_w = 0.0  # the battery's power in this control step (+ charging)
        self._surplus_est: tuple[float, float] | None = None  # (time, smoothed solar surplus W)
        # with an order set: the surplus each one may use this control step (what those before it left)
        self._sun_avail: dict[str, float] | None = None
        self._sun_counted: set[str] = set()
        self.quiet_options: dict | None = None  # options saved by HomeEMS itself that need no reload
        self.pv_peak_w = 0.0  # the most the panels gave (learned): the limit when not curtailing
        self.ledger = EnergyLedger()  # energy and money per day, for the month and year reports
        self.last_tick = 0.0
        self._sun_idle_t: float | None = None
        self.sun_room_released = False  # the battery did not take the sun reserved for it: the car may have it
        self._writes: dict[str, asyncio.Task] = {}  # per actuator: the call on its way
        self._write_next: dict[str, Any] = {}  # per actuator: the newest command asked meanwhile
        # per actuator held at its safe state (a stop for a lost meter, mode off, unload, shadow): normal commands are
        # refused until the control releases it, so no raise can follow (or overtake) a stop
        self._write_hold: set[str] = set()
        self.write_state: dict[str, dict[str, Any]] = {}  # per actuator: asked / sent / confirmed (the UI and diagnostics)
        self._safe_bat_retries = 0  # stops sent again because the battery still had power after the first
        self.plan_runs = 0  # plans made: a dashboard sees a short run that fell between two of its polls
        self.solar_failed: list[str] = []
        self._ledger_gap = 0.0  # seconds not measured since the last booked step
        self._stored_change = 0.0  # what the energy in the battery became worth more (what it cost) since the last booked step
        self._bat_counters_prev: tuple[float, float] | None = None  # the battery's own kWh counters at the last step
        self._dev_counters: dict[str, float] = {}  # per device counted with its own kWh counter: its last reading
        self.phases_measured = False  # the phase currents come from phase meters (else estimated from the grid power)
        self.phase_quality: list[str] = []  # per phase: measured / unknown (meter out) / estimated (no meters)
        self._failure_log: dict[str, float] = {}  # when a failing device was last logged
        self._plan_done = asyncio.Event()  # set when no plan is being made
        self._plan_done.set()
        self._grid_lost_t: float | None = None  # since when the grid meter gives nothing usable
        self._bat_raise_t: float | None = None  # when the battery was last sent a higher charging power
        self._bat_soc_t = 0.0
        self._phase_i: list[float] = []  # this control step's phase currents
        self._safe_bat_done = False  # the battery's stop for a lost grid meter went out
        self._fast_seen_t: float | None = None  # the fast grid reading the PI last saw  # receive time of the last state of charge reported
        self._bat_good: tuple[float, object] | None = None  # (time, reading) of the last battery reading with a SoC
        self.fast_ticks = 0  # control steps started by a jump on the fast grid meter
        self.last_plan_t = 0.0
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
        self._fits_seeded = False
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
        clash = ownership.conflicts((s.subentry_id, s.subentry_type, s.data) for s in self.entry.subentries.values())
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
        """The settings of each battery (its own meters)."""
        if self.battery is None:
            return []
        return [m.conf for m in self.fleet.used] if self.fleet is not None else [self.battery.conf]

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
        if self.active:
            await fleet.async_enable(member, on)
        else:
            member.enabled = on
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
            overload_confirm_s=OVERLOAD_CONFIRM_S, overload_hard_a=OVERLOAD_HARD_A,
        )
        rt = ChargerRuntime(
            sub.subentry_id, sub.title, conf, ChargerAdapter(self.hass, conf), CurrentController(limits, cfg),
            SocEstimator(_f(conf, CONF_EV_CAPACITY_KWH), _f(conf, CONF_EV_EFFICIENCY)),
            SignalBuffer(_f(conf, CONF_MEASURE_DELAY_S), max_age=120),
        )
        rt.target_soc = _f(conf, CONF_DEFAULT_TARGET_SOC)
        rt.departure = _parse_time(conf.get(CONF_DEFAULT_DEPARTURE), "07:00:00")
        rt.base_response_s = cfg.response_s
        if v2x_on(conf):
            rt.v2x = ChargerV2X(self, rt)
        if conf.get(CONF_PHASE_ENTITY) and limits.phases > 1:
            rt.phase_switch = PhaseSwitcher(limits.phases, _f(conf, CONF_PHASE_INTERVAL_MIN) * 60)
        return rt

    def _appliance_runtime(self, sub: ConfigSubentry) -> ApplianceRuntime:
        conf = {**DEFAULTS, **sub.data}
        tracker = JobTracker(TrackerConfig(
            confirm_timeout_s=_f(conf, CONF_CONFIRM_TIMEOUT_S), end_debounce_s=_f(conf, CONF_END_DEBOUNCE_S),
            await_send=True,  # starting / running only after the start command really went out
        ))
        rt = ApplianceRuntime(sub.subentry_id, sub.title, conf, ApplianceAdapter(self.hass, conf), tracker)
        rt.auto_schedule = bool(conf.get(CONF_AUTO_SCHEDULE))
        return rt

    def _flex_runtime(self, sub: ConfigSubentry) -> FlexRuntime:
        kind = sub.data.get(CONF_KIND)
        conf = {**DEFAULTS, **KIND_DEFAULTS.get(kind, {}), **sub.data}
        rt = FlexRuntime(sub.subentry_id, sub.title, conf, FlexLoadAdapter(self.hass, conf), kind)
        rt.comfort = float(conf[CONF_COMFORT_TEMP]) if conf.get(CONF_COMFORT_TEMP) is not None else None
        rt.daily_hours = float(conf.get(CONF_DAILY_HOURS) or 0)
        rt.level = LEVEL_FREE if rt.sun_only else LEVEL_NORMAL if rt.thermal and not rt.daily else LEVEL_OFF
        return rt

    # ------------------------------------------------------------- lifecycle
    async def async_start(self) -> None:
        self._start_t = time.time()
        if self.debug is not None:
            self.debug.start()
        await self._restore()
        await self.extras.async_start()
        if self.conf.get(CONF_TECH_LOG):
            try:
                self.tech = TechLog(self, self.log_folder)
                self.tech.start()
            except Exception:  # noqa: BLE001 - the log must never stop the control
                _LOGGER.exception("Starting the technical log failed")
        entities = self._watched_entities()
        if entities:
            self._unsubs.append(async_track_state_change_event(self.hass, entities, self._on_state))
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
                # 0 W, not at its last setpoint. The chargers keep what they have: a restart is no reason to switch
                async with asyncio.timeout(HA_STOP_WAIT_S):
                    await self._leave_devices(chargers=False)
        except Exception as err:  # noqa: BLE001 - stopping goes on
            _LOGGER.warning("Leaving the devices in a neutral state at the stop failed: %s", err)
        await self._stop_log()
        try:
            await self._save()
        except Exception:  # noqa: BLE001 - stopping goes on
            _LOGGER.exception("Saving at the stop of Home Assistant failed")

    async def async_stop(self) -> None:
        if self.debug is not None:
            self.debug.stop()
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._stopping = True
        if self.active:
            await self._leave_devices()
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
        await self.hass.async_add_executor_job(self.log_folder.remove)

    async def _leave_devices(self, chargers: bool = True) -> None:
        """Nothing drives the devices any more (unloaded: removed, disabled or reloaded; Home Assistant stops): the
        battery at 0 W rather than at the last setpoint (a grid charge, a sale, an efficiency test), and the
        thermostats, the heating switches and the inverter as found; after a control step that is still busy (it may
        write once more), so 0 W is the last word."""
        async with self._tick_lock:
            for step in (self._stop_battery, partial(self._stop_giving, STOP_WAIT_S), self._restore_thermostats, self._leave_switches,
                         partial(self._release_solar, force=True)):
                try:
                    await step()
                except Exception as err:  # noqa: BLE001 - the next device must still be left well
                    _LOGGER.warning("Leaving the devices in a neutral state failed: %s", err)
            for ch in self.chargers.values() if chargers else ():
                if not self._charger_left_on(ch):
                    continue
                # nothing guards the connection any more: no more current than HomeEMS last gave (never its
                # maximum); a car paused for a cheaper hour charges on at the minimum, so it is not left empty
                lim = ch.controller.limits
                amps = max(lim.min_current_a, min(lim.max_current_a, ch.current_a or 0.0))
                try:
                    await self._write_safe(f"charger:{ch.subentry_id}", partial(ch.adapter.async_apply, amps, force=True),
                                           wait=STOP_WAIT_S)
                except Exception as err:  # noqa: BLE001
                    _LOGGER.warning("Leaving charger %s at %s A failed: %s", ch.name, amps, err)

    async def _stop_battery(self) -> None:
        if self.battery is None:
            return
        res = await self._write_safe("battery", self.battery.adapter.async_stop, wait=STOP_WAIT_S)
        if not res:
            self.battery.last_message = ("stop on its way" if res is None else
                                         f"stop not confirmed: {getattr(res, 'reason', None) or 'failed'}")

    @staticmethod
    def _charger_left_on(ch: ChargerRuntime) -> bool:
        """A charger HomeEMS lets go of charges on, unless the user paused it or switched it off, or its car has
        what it needs."""
        if ch.mode == EV_MODE_OFF or ch.paused:
            return False
        return not (ch.connected and ch.current_a <= 0 and ch.reason in ("target_reached", "full", "car_full"))

    async def _leave_switches(self) -> None:
        """Heating and hot water on a switch: HomeEMS is their thermostat, so one it switched on goes off when it
        lets go (nobody would switch it off at its maximum temperature any more). A cooler it held off goes on."""
        for load in self.loads.values():
            if not load.adapter.is_switch or not load.thermal or load.ours is None:
                continue
            want = load.kind == KIND_COOLING
            if load.adapter.is_on() is (not want) and load.ours is (not want):
                await load.adapter.async_switch(want)
            load.ours = None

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
                buf.down = True  # unavailable/unknown (or gone): its last value must not be used on
                return
            last = buf.last()
            if last is not None and t <= last.t:
                return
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
                last = buf.last()
                if value is not None and t is not None and (last is None or t > last.t):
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
                values.append(abs(v))  # meters give it unsigned
                quality.append("measured")
        self.phase_quality = quality
        self.phases_measured = all(q == "measured" for q in quality)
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
            except Exception:  # noqa: BLE001 - never let the loop die
                _LOGGER.exception("HomeEMS control step failed")
                self.status = "error"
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
            elif time.time() - self.last_plan_t > _f(self.conf, CONF_PLAN_INTERVAL_S) and not self._planning:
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
            fc = getattr(self.tariff, "forecast_from", None)
            known = prices is not None and (fc is None or now < fc)
            self.price_quality = "known" if known else "predicted" if prices else "unknown"
            self.import_price, self.export_price = prices if known else (None, None)
            nonet = self.tariff.prices(now, netting=False) if known else None
            sure = getattr(self.tariff, "export_known", None)
            if known and sure is not None and not sure(now):
                self.export_price, nonet = None, None  # its own sensor has none now: an estimate is for planning
            self.export_price_nonet = nonet[1] if nonet else None
        fresh = self.grid_channel.fresh(now)
        grid_w = self.grid_channel.value(now) if fresh else None
        self.grid_w = grid_w
        if grid_w is None:
            self.status = "no_grid_measurement"
            # a short drop-out (a wifi hiccup): everything holds its last setting, nothing is steered on a stale
            # value; only a longer one goes to the safe state
            if self._grid_lost_t is None:
                self._grid_lost_t = now
            self._ledger_gap += dt  # no grid meter: this step is not measured
            if now - self._grid_lost_t >= GRID_GRACE_S:
                await self._safe_state()
            await self._guard_switches(now, dt)
            return
        self._grid_lost_t = None
        self._safe_bat_done = False
        self._safe_bat_retries = 0
        self._safe_solar_sent = False
        phase_i = self._phase_currents(now, grid_w)
        self._phase_i = phase_i
        self.free_current_a = min(self.grid.headroom_a(phase_i)) if phase_i else None
        self.status = "active" if self.active else "shadow"
        self.extras.before_control(now, dt, grid_w)

        try:
            await self.profiles.async_step()
        except Exception:  # noqa: BLE001 - the control goes on with the settings as they are
            self._log_failure("profiles", "Switching the profile failed")
        # every device on its own: one that fails (or hangs, see call_service) must not stop the others, least of
        # all the chargers, which guard the grid connection
        try:
            battery_w = await self._control_battery(now, grid_w, phase_i)
        except Exception:  # noqa: BLE001
            self._log_failure("battery", "Battery control failed")
            battery_w = self.battery.adapter.reading().power_w or 0.0 if self.battery is not None else 0.0
        self._battery_w = battery_w
        try:
            sun_grid_w = grid_w + self.cars_give_w()  # what a car gives is no solar surplus
            self._sun_avail = self._share_sun(now, sun_grid_w, battery_w)
        except Exception:  # noqa: BLE001 - each goes by the meter as without an order
            _LOGGER.exception("Sharing the solar surplus failed")
            self._sun_avail = None
        try:
            await self._control_solar(now, grid_w, battery_w)
        except Exception:  # noqa: BLE001 - the inverter must not stop the rest
            self._log_failure("solar", "Limiting the solar inverter failed")
        for ch in self.chargers.values():
            try:
                await self._control_charger(now, ch, grid_w, phase_i, battery_w)
            except Exception:  # noqa: BLE001
                self._log_failure(ch.subentry_id, f"Control of charger {ch.name} failed")
            try:
                self._notify_charger(now, ch)
            except Exception:  # noqa: BLE001 - a notification must never stop the control
                _LOGGER.exception("Charger notification failed")
        for app in self.appliances.values():
            try:
                await self._control_appliance(now, app)
            except Exception:  # noqa: BLE001
                self._log_failure(app.subentry_id, f"Control of {app.name} failed")
        for load in self.loads.values():
            try:
                await self._control_load(now, dt, load, grid_w + self.cars_give_w())
            except Exception:  # noqa: BLE001 - one device must not stop the others
                _LOGGER.exception("Control of %s failed", load.name)
        self.extras.after_control(now, dt)
        self._bookkeeping(now, dt, grid_w, battery_w)
        self._record(now, dt, grid_w, battery_w)
        if now - self._checks_t >= 60:
            self._checks_t = now
            self._track_health(now)
            self._update_issues()
            self._net_metering_issue()
            for step in (self._price_notices, self._plug_reminders, self._tag_notices, self._surplus_notices, self._month_notice,
                         self._efficiency_notice):
                try:
                    step(now)
                except Exception:  # noqa: BLE001 - a notice must never stop the control
                    _LOGGER.exception("Notice step failed")
            if not self._trips_busy and any(c.conf.get(CONF_EV_CALENDAR) or c.conf.get(CONF_EV_CALENDAR_URL) or c.trip
                                            for c in self.chargers.values()):
                self._trips_busy = True
                self.entry.async_create_background_task(self.hass, self._refresh_trips(now), f"{DOMAIN}_trips")

    def _log_failure(self, key: str, message: str) -> None:
        """Log a failing device with its traceback, once every 10 minutes (it is tried again every tick)."""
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
                self._safe_bat_done = False
            if not self._safe_bat_done:  # until confirmed (a failed stop is tried again on the next step)
                res = await self._write_safe("battery", bat.adapter.async_stop)
                self._safe_bat_done = bool(res)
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
        limit (its maximum temperature, a lost temperature reading, its hours of the day done)."""
        for load in self.loads.values():
            if not load.adapter.is_switch or not load.adapter.is_on():
                continue
            self._load_period(now, load)
            load.run_today_s += dt
            if not (self.active and load.enabled):
                continue
            if not load.sw.on:
                load.sw.on, load.sw.changed_t = True, now
            settings = load.settings()
            done = load.daily and load.run_today_s >= load.daily_hours * 3600
            level = LEVEL_OFF if done else load.level
            target = target_temperature(level, settings) if settings and not load.daily else None
            want, reason = switch_decision(
                load.kind, load.sw, SwitchInputs(now, level, load.adapter.temperature(), target),
                _f(load.conf, CONF_MIN_ON_MIN) * 60, _f(load.conf, CONF_MIN_OFF_MIN) * 60, settings)
            if want:
                continue
            load.reason = reason
            try:
                await load.adapter.async_switch(False)
            except Exception:  # noqa: BLE001 - one device must not stop the others
                self._log_failure(load.subentry_id, f"Switching {load.name} off failed")
                continue
            load.sw.on, load.sw.changed_t, load.ours = False, now, False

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
            if ch.controller.current_a <= 0 and not charging and not ch.adapter.connected():
                continue
            can_pause = ch.adapter.can_pause()
            amps = 0.0 if can_pause else ch.controller.limits.min_current_a
            if ch.controller.current_a == amps and ch.limitation is None and not charging:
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

    def _write_busy(self, key: str) -> bool:
        """A call to this actuator is on its way (or a command waits behind it)."""
        task = self._writes.get(key)
        return (task is not None and not task.done()) or key in self._write_next

    def _write_release(self, key: str) -> None:
        """The control takes the actuator back (fresh data, mode on, active): normal commands go out again, after
        the stop if that is still on its way."""
        self._write_hold.discard(key)

    async def _enqueue(self, key: str, factory, wait: float | None, safe: bool = False):
        st = self.write_state.setdefault(key, {})
        st.update(asked_t=time.time(), safe=safe, confirmed=None)
        task = self._writes.get(key)
        if task is not None and not task.done():
            self._write_next[key] = factory
            return None
        task = self.entry.async_create_task(self.hass, self._run_writes(key, factory), f"{DOMAIN}_write_{key}")
        self._writes[key] = task
        if task.done():  # done at once (eagerly started, nothing to wait for)
            return task.result()
        try:
            async with asyncio.timeout(WRITE_WAIT_S if wait is None else wait):
                return await asyncio.shield(task)
        except TimeoutError:
            _LOGGER.debug("Write to %s still on its way: the control goes on", key)
            return None

    async def _run_writes(self, key: str, factory):
        result = await self._send(key, factory)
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

    # ------------------------------------------------------------- battery
    def _fresh_fast_grid(self, now: float) -> bool:
        """The grid's fast meter is fresh and has a new reading since the last control step (no fast meter: the
        calibrated one decides, as always)."""
        fast = self.grid_fast
        if fast is None:
            return True
        last = fast.last()
        if last is None or not fast.fresh(now) or last.t == self._fast_seen_t:
            return False
        self._fast_seen_t = last.t
        return True

    def _charger_settling(self, now: float) -> bool:
        """A charger was switched on or off or given a much other current, or its car started or stopped, a moment
        ago (small steps, as when following the sun, do not count)."""
        return any(now - ch.power_jump_t < CHARGER_SETTLE_S for ch in self.chargers.values())

    def _sold_by_cars_w(self) -> float:
        return sum(min(ch.v2x.export_w, ch.v2x.power_w) for ch in self.chargers.values() if ch.v2x is not None)

    def _protected_load_w(self) -> float:
        load = 0.0
        for ch in self.chargers.values():
            if not self.battery_may_charge_car(ch):
                load += max(0.0, ch.adapter.power_w() or 0.0) if ch.v2x is not None else ch.adapter.power_w() or 0.0
        for app in self.appliances.values():
            if app.conf.get(CONF_PROTECTED) and app.status == JOB_RUNNING:
                load += app.adapter.power_w() or 0.0
        for fl in self.loads.values():
            if fl.conf.get(CONF_PROTECTED) and fl.adapter.is_on():
                load += fl.adapter.power_w() or 0.0
        return load

    async def _control_battery(self, now: float, grid_w: float, phase_i: list[float]) -> float:
        bat = self.battery
        if bat is None:
            return 0.0
        r = bat.adapter.reading()
        # only a real measurement: a setpoint (asked, maybe never done) is no proof of power for the accounting,
        # the current budget or the self-tuning
        measured = r.power_w if r.power_w is not None and getattr(r, "power_measured", True) else 0.0
        if now - bat.last_watchdog > 30:
            bat.last_watchdog = now
            if self.active and bat.mode != "off":
                msg = await bat.adapter.async_watchdog(now)
                if msg:
                    bat.last_message = msg
                    self.hass.bus.async_fire(f"{DOMAIN}_event", {"type": "battery_mode_restored", "message": msg})
        if bat.mode == "off":
            # switched off: stop now, whatever the state of charge says (no grace period, no test, no plan)
            was = bat.setpoint_w
            self._response_test_decision(now, r, 0.0, grid_w)  # a test that runs ends
            self._efficiency_test_decision(now, bat, r, 0.0, grid_w)  # and one over days goes on hold
            bat.decision = BatteryDecision("off", 0.0, reason="mode_off")
            self._battery_idle(bat)
            if self.active:
                # at once when it still had a power (past the write interval); after that only when it drifts
                await self._write_safe("battery", partial(bat.adapter.async_set, 0.0, force=bool(was)))
            return measured
        if r.soc is not None and self._soc_is_new(bat, r):
            self._bat_good = (now, r)
        elif r.soc is not None and self._bat_good is not None and now - self._bat_good[0] > BAT_SOC_STALE_S:
            r = replace(r, soc=None)  # a number nobody has reported for long: unknown, not the truth
        if r.soc is None and self._bat_good is not None and now - self._bat_good[0] < BAT_SOC_GRACE_S:
            return measured  # a moment without a state of charge (a missed poll): hold what it does
        if r.soc is None:
            bat.decision = BatteryDecision("off", 0.0, reason="soc_unknown")
            self._battery_idle(bat)
            if self.active:
                await self._write_safe("battery", partial(bat.adapter.async_set, 0.0))
            return measured
        if self._plan_without_battery and r.capacity_kwh:
            self._plan_without_battery = False
            self.request_replan()
        slot = self.plan.battery.slot_at(now) if self.plan and self.plan.battery and self.plan.battery.valid else None
        free_w = self._battery_headroom_w(phase_i)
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
            current_import_price=self.import_price, current_export_price=self.export_price,
            avg_charge_cost=bat.ledger.average,
            roundtrip_efficiency=self.battery_roundtrip(
                -slot.battery_w if slot and slot.battery_w is not None and slot.battery_w < 0 else None),
            economic_gate=bool(self.conf.get(CONF_ECONOMIC_GATE)) and not self.extras.co2_steers, protected_load_w=self._protected_load_w(),
            wear_cost=self.battery_wear()[0],
            trade_reserve_soc=self.trade_buffer(now)[0],
            keep_reserve_soc=self.trade_buffer(now)[0] if bat.sold else 0.0,
            trading=bat.trading,
            plan_grid_charge_w=slot.grid_charge_w if slot else None,
            surplus_w=self._measured_surplus(now, r.power_w, grid_w + self.cars_give_w()),
            **self._care_inputs(bat, slot),
            bridge_w=sum(1.2 * _f(fl.conf, CONF_BRIDGE_W) for fl in self.loads.values() if fl.bridge.state == BRIDGING),
        )
        decision = (self._response_test_decision(now, r, headroom, grid_w)
                    or self._efficiency_test_decision(now, bat, r, headroom, grid_w) or decide(inputs))
        # what it would charge with the whole connection: the chargers leave that room (the battery first)
        want = decide(replace(inputs, grid_headroom_w=1e9)) if decision.reason in (
            "plan_grid_charge", "manual_charge") else None
        bat.want_w = want.setpoint_w if want is not None and want.kind == "fixed" and want.setpoint_w > 0 else 0.0
        decision = self._refill_decision(bat, r, decision, headroom)
        if bat.guard is not None and decision.reason in GRID_CHARGING:
            decision = replace(decision, setpoint_w=bat.pause.step(time.monotonic(), max(0.0, decision.setpoint_w)))
        else:
            bat.pause.idle(time.monotonic())
        guarding = bat.guard is not None and bat.guard.active and bat.guard_base is not None
        bat.pi.fast = False  # set by this step's PI only
        if decision.kind == "off":
            setpoint = 0.0
            bat.pi.state = None
        elif decision.kind == "fixed":
            setpoint = decision.setpoint_w
            if setpoint < 0 and decision.reason not in ("efficiency_test", "response_test"):  # the tests clamp it
                # a fixed discharge (a planned sale, manual): no more than the house uses plus what may go to the grid,
                # whatever the plan expected of the house and the sun
                # (net: with sun the house may give power itself, then the battery may give that much less)
                setpoint = min(0.0, max(setpoint, self._discharge_floor(grid_w, measured)))
            bat.pi.state = None  # restart bumpless from 0 when leaving forced charging
        elif guarding:
            setpoint = bat.guard_base  # the guard helps the grid connection: the PI waits, it would work against it
        elif bat.pi.state is not None and self._charger_settling(now):
            # a charger was just switched, or its car started or stopped: the grid meter shows that at once, the
            # charger's own (slower) meter, which the battery leaves to the grid, a few seconds later. Answering
            # that gap would swing the battery from full discharge to charging: it holds until both agree
            setpoint = max(-decision.max_discharge_w, min(decision.max_charge_w, bat.setpoint_w))
            st = bat.pi.state
            st.output = st.integral = setpoint  # the PI goes on from here, as if it had held itself
            st.t, st.hold_until, st.hold_error, st.pending_until = time.monotonic(), 0.0, 0.0, 0.0
            bat.pi.fast = False
        else:
            feedback = r.setpoint_w if r.setpoint_w is not None else measured
            if bat.pi.state is None and bat.setpoint_w != 0:
                # leaving a fixed power (grid charging, a planned sale): start the PI from 0 W, not from that power
                bat.pi.reset(time.monotonic(), 0.0)
            # while a car charges, a jump of the grid meter may be the car (its own meter tells a few seconds later):
            # no fast step then, only the normal, ramped control
            fast_step = bat.pi.config.fast_step_w
            if any((ch.last_power_w or 0.0) > CHARGING_W for ch in self.chargers.values()):
                bat.pi.config.fast_step_w = 0.0
            try:
                # the PI on the monotonic clock (real elapsed time, a wall clock jump does not count); a fast step
                # only on a fresh, new fast reading
                setpoint = bat.pi.step(
                    # what a car sells is not for the battery to take in
                    time.monotonic(), grid_w + self._sold_by_cars_w(), feedback, decision.max_charge_w, decision.max_discharge_w,
                    decision.target_w, fresh=self._fresh_fast_grid(now),
                )
            finally:
                bat.pi.config.fast_step_w = fast_step
        setpoint, decision = self._guard_battery(now, bat, r, setpoint, decision, grid_w, phase_i)
        if decision.kind != "off" and decision.reason not in ("grid_guard", "efficiency_test", "response_test"):
            setpoint, helps = self.extras.battery_setpoint(now, setpoint, grid_w, r.soc, r.min_soc, r.max_discharge_w,
                                                             measured)
            if helps:
                decision = replace(decision, reason="peak_guard")
        # the last word, whatever asked for it: never more than the battery can do
        setpoint = max(-float(r.max_discharge_w or 0.0), min(float(r.max_charge_w or 0.0), setpoint))
        # held back only while it wants to charge from the grid (want_w 0: not charging from the grid at all, e.g. it
        # supplies the house; a discharge setpoint is no "charging less than it wants")
        bat.grid_capped = bat.want_w > 50 and bat.want_w > max(0.0, setpoint) + 50 and (
            decision.reason != "grid_guard" or setpoint >= 0)
        bat.decision = decision
        self._track_sale(bat, r, decision)
        if self.active and setpoint > max(0.0, bat.setpoint_w) + 50:
            self._bat_raise_t = now  # more charging asked: the chargers leave room until the meter shows it
        bat.setpoint_w = setpoint
        # a fixed power (plan, test, manual charging) does not react to the grid: then the meter's answer shows
        fixed = self.active and decision.kind == "fixed"
        # what the grid meter shows of the battery alone: without the devices HomeEMS steers, which react to the grid
        # themselves (a charger turned down when the battery starts would make the meter seem to see only part of it)
        steered: list[float | None] = [a.adapter.power_w() for a in self.appliances.values()] + [f.adapter.power_w() for f in self.loads.values()]
        self.grid_check.observe(now, r.power_w, grid_w - sum(self._ev_w(c) for c in self.chargers.values())
                                - sum(max(0.0, w or 0.0) for w in steered), fixed)
        bat.sp_check.observe(now, setpoint, r.power_w, fixed)
        if self.active:
            # a fast step goes out at once, past the minimum interval between writes (a hold follows it); so does a
            # reaction test's new step, whose clock starts when it is really sent
            test = self.response_tests.get("battery") if decision.reason == "response_test" else None
            first = test is not None and test.unsent
            sent_t = time.time()
            force = (decision.kind == "pi" and bat.pi.fast) or first
            # a slow or hanging battery call does not hold up the control step (a charger may have to go down now):
            # it runs on, and the newest setpoint follows it (older ones it would have sent are dropped)
            self._write_release("battery")  # fresh data and a battery that is on: the control has it again
            wrote = await self._write_latest("battery", partial(bat.adapter.async_set, setpoint, force=force))
            bat.last_write = wrote
            if first and wrote:
                test.sent(sent_t)
            # its own resends (runaway, stall) only with no command on its way: never a setpoint past a newer one
            if bat.mode != "off" and not self._write_busy("battery"):
                msg = (await bat.adapter.async_check_runaway(now, setpoint, r)
                       or await bat.adapter.async_check_stall(now, setpoint, r))
                if msg:
                    bat.last_message = msg
                    _LOGGER.info("%s", msg)
                    self.hass.bus.async_fire(f"{DOMAIN}_event", {"type": "battery_stall_kick", "message": msg})
        self._learn_battery(now, bat, r, setpoint, grid_w, decision)
        return measured

    @staticmethod
    def _battery_idle(bat: BatteryRuntime) -> None:
        """The battery at 0 W without a decision: nothing it wants or helps with counts any more."""
        bat.setpoint_w = bat.want_w = 0.0
        if isinstance(bat.adapter, BatteryFleet):
            bat.adapter.guard = None
        bat.grid_capped = False
        bat.pi.state = None
        if bat.guard is not None:
            bat.guard.reset()
        bat.guard_base = None

    def _soc_is_new(self, bat: BatteryRuntime, r) -> bool:
        """The state of charge was really received again (not the last value of a sensor that went quiet): the
        grace period after it is lost counts from the last real report, not from the last tick that saw a number."""
        received = getattr(r, "soc_received_at", None)
        if received is None:
            return True  # an adapter without the timestamps: as before
        if self._bat_good is not None and received <= self._bat_soc_t:
            return False  # nothing new: keep the time of the last report
        self._bat_soc_t = received
        return True

    def _care_inputs(self, bat: BatteryRuntime, slot) -> dict:
        """Battery Care Mode for now: the plan's band for this slot (it knows the sun), else the set band."""
        if not bat.conf.get(CONF_CARE_MODE):
            return {}
        if slot is not None:
            return {"care_min_soc": slot.care_lo, "care_max_soc": slot.care_hi, "plan_soc": slot.soc}
        return {"care_min_soc": _f(bat.conf, CONF_CARE_MIN_SOC), "care_max_soc": _f(bat.conf, CONF_CARE_MAX_SOC)}

    def _battery_three_phase(self, phases: int) -> bool:
        """The battery feeds all phases (a three-phase hybrid inverter): battery phase "0"."""
        bat = self.battery
        if self.fleet is not None:
            return phases > 1 and all(m.phase is None for m in self.fleet.used)
        return phases > 1 and bat is not None and str(bat.conf.get(CONF_BATTERY_PHASE, 1)) == "0"

    def _battery_phase(self, phases: int, phase_i: list[float] | None = None) -> int:
        """Index of the phase the battery is on (0 with one phase coming in); a three-phase battery: the busiest."""
        bat = self.battery
        if phases <= 1 or bat is None:
            return 0
        if self.fleet is not None:  # the busiest phase one of them can relieve
            here = [p for p in range(phases) if self.fleet.covers(p, phases)] or [0]
            return max(here, key=lambda i: phase_i[i]) if phase_i else here[0]
        if self._battery_three_phase(phases):
            return max(range(phases), key=lambda i: phase_i[i]) if phase_i else 0
        return max(0, min(phases - 1, int(bat.conf.get(CONF_BATTERY_PHASE) or 1) - 1))

    def _battery_headroom_w(self, phase_i: list[float]) -> float:
        """What the battery may still take: the room on the connection, and below the chosen import limit."""
        room = self._battery_phase_room_w(phase_i)
        if not self.grid.import_limit_w or not phase_i:
            return room
        pending = max(self._pending_a(time.time(), len(phase_i), exclude=self.battery))
        return min(room, self.grid.import_room_w(self.grid_w) - pending * self._voltage())

    def _battery_phase_room_w(self, phase_i: list[float]) -> float:
        """What the battery may still take from the grid: the room on its own phase (all three for a three-phase
        battery, evenly spread: as much as the fullest phase allows)."""
        if not phase_i:
            return 0.0
        pending = self._pending_a(time.time(), len(phase_i), exclude=self.battery)
        room = [r - p for r, p in zip(self.grid.headroom_a(phase_i), pending)]
        fleet = self.fleet
        if fleet is not None:
            # each battery within the room of its own phase, what it charges with now counted in
            v = self._voltage()
            if len(room) <= 1:
                room = [room[0] * self.grid.phases]
            now_w = [max(0.0, w) for w in fleet.phase_power_w(len(room))]
            fleet.phase_room_w = [r * v + w for r, w in zip(room, now_w)]
            return fleet.charge_room_w(fleet.phase_room_w) - max(0.0, fleet.measured_power() or 0.0)
        if len(room) <= 1:
            return room[0] * self._voltage() * self.grid.phases
        if self._battery_three_phase(len(room)):
            return min(room) * self._voltage() * len(room)
        return room[self._battery_phase(len(room))] * self._voltage()

    def _charger_on_phase(self, ch: ChargerRuntime, p: int, phases: int) -> bool:
        if phases <= 1 or ch.phases >= phases:
            return True
        first = max(0, min(phases - 1, int(ch.conf.get(CONF_CHARGER_PHASE) or 1) - 1))
        return (p - first) % phases < ch.phases  # two of three: its phase and the next

    def _charger_can_reduce(self, now: float, p: int, phases: int) -> bool:
        """A car charging on phase ``p``: it can still go lower or stop (it charges on later), or is still reacting."""
        for ch in self.chargers.values():
            c = ch.controller
            if not ch.connected or not self._charger_on_phase(ch, p, phases):
                continue
            if c.current_a > 0 or now - c.last_change_t < c.config.response_s:
                return True
        return False

    def _refill_decision(self, bat: BatteryRuntime, r, decision: BatteryDecision, headroom_w: float) -> BatteryDecision:
        """Nearly empty after helping the connection: charge in the quiet moments, so the next peak is covered too.
        Meanwhile the house gets nothing from it. Not when it charges by the plan already, nor in a mode or a test
        that says what the battery does."""
        f = bat.refill
        if f is None:
            return decision
        if bat.mode not in (MODE_AUTO, MODE_ZERO_GRID) or r.soc >= r.max_soc or decision.kind == "off" or decision.reason in (
                "plan_grid_charge", "efficiency_test", "response_test"):
            f.filling, f.power_w = False, 0.0
            return decision
        max_w = float(r.max_charge_w or 0.0)
        power = f.step(time.monotonic(), r.soc - r.min_soc, headroom_w, max_w)
        if power is None:
            return decision
        bat.want_w = max_w  # the chargers leave the room to it, as for other grid charging
        return BatteryDecision("fixed", power, reason="guard_refill", details={"to_soc": min(r.max_soc, r.min_soc + f.target_pct)})

    def _guard_battery(self, now: float, bat: BatteryRuntime, r, setpoint: float, decision: BatteryDecision,
                       grid_w: float, phase_i: list[float]) -> tuple[float, BatteryDecision]:
        """The grid connection guard: when the current on the battery's phase goes above the limit (and the car
        cannot go lower), the battery discharges extra, also when that does not pay or the plan holds."""
        if self.fleet is not None:
            self.fleet.guard = None
        g = bat.guard
        if g is None:
            return setpoint, decision
        if bat.mode == "off" or not phase_i:
            if g.active and decision.kind == "pi":
                bat.pi.reset(time.monotonic(), setpoint)
            g.reset()
            bat.guard_base = None
            return setpoint, decision
        g.voltage = self._voltage()
        p = self._battery_phase(len(phase_i), phase_i)
        phase_a = self._phase_import_a(p, phase_i, grid_w)
        if self._sun_guess_w > 0 and (not self.phase_quality or p >= len(self.phase_quality)
                                      or self.phase_quality[p] in ("unknown", "worst_case")):
            # the sun not measured now counts at its highest for the room of a charger; a guess is no overload to
            # empty the battery for
            phase_a -= self._sun_guess_w / self._voltage()
        cut = (bat.refill if decision.reason == "guard_refill" else bat.pause if decision.reason in GRID_CHARGING else None)
        if cut is not None:
            phase_a -= cut.leaving_w(time.monotonic(), self._bat_measured(r), setpoint) / self._voltage() / (
                len(phase_i) if self._battery_three_phase(len(phase_i)) else 1)
        if bat.refill is not None and (phase_a > g.limit_a or g.active):
            bat.refill.peak(time.monotonic())
        can_dis = r.soc is not None and r.soc > r.min_soc
        max_dis = float(r.max_discharge_w or 0.0) if can_dis else 0.0
        fleet = self.fleet
        if fleet is not None:
            max_dis = min(max_dis, fleet.guard_room_w(p))
        # a three-phase battery spreads what it gives over all phases: a third of it relieves the busiest one
        share = len(phase_i) if self._battery_three_phase(len(phase_i)) else 1
        was = g.active
        help_w = share * g.step(time.monotonic(), phase_a, self._charger_can_reduce(now, p, len(phase_i)),
                                (max(0.0, setpoint) + max_dis) / share)
        if g.active:
            bat.pause.peak(time.monotonic())
        if not g.active:
            if was:
                bat.guard_base = None
                if decision.kind == "pi":
                    bat.pi.reset(time.monotonic(), setpoint)  # carry on smoothly from where the guard leaves it
            return setpoint, decision
        if not was or bat.guard_base is None:
            bat.guard_base = setpoint
        new = max(-max_dis, setpoint - help_w)
        if fleet is not None:
            new = setpoint - help_w  # the batteries on that phase give it, each within its limits
            fleet.guard = (p, help_w)
        details = {**decision.details, "guard_w": round(help_w), "phase": p + 1, "limit_a": g.limit_a}
        return new, replace(decision, reason="grid_guard", details=details)

    @staticmethod
    def _bat_measured(r) -> float:
        return r.power_w if r.power_w is not None and getattr(r, "power_measured", True) else 0.0

    def _discharge_floor(self, grid_w: float, battery_w: float) -> float:
        """The most the battery may discharge (as a negative setpoint) without the grid exporting more than allowed:
        the house's own net use (grid − battery; negative when the sun already exports) plus the export limit. With
        800 W exported already and a 1000 W limit that is 200 W; with a limit of 0 W, nothing beyond the house."""
        return -max(0.0, (grid_w - battery_w) + self.grid.max_export_w)

    def _phase_import_a(self, p: int, phase_i: list[float], grid_w: float) -> float:
        """The import current on phase ``p`` the guard must bring down. Net export does not mean every phase
        exports: a measured phase still counts, unless it cannot be importing (its current is more than the other
        phases could export beside the net export: it is exporting itself). An estimated phase on net export: 0."""
        q = self.phase_quality[p] if p < len(self.phase_quality) else "estimated"
        if grid_w > 0 or q == "worst_case":
            return phase_i[p]  # worst_case: already a bound on what this phase may import, whatever the net
        if q != "measured" or phase_i[p] <= 0:
            return 0.0
        v = self._voltage()
        others = sum(abs(x) for i, x in enumerate(phase_i) if i != p) * v
        return phase_i[p] if others >= phase_i[p] * v + abs(grid_w) else 0.0

    def _efficiency_test_decision(self, now: float, bat: BatteryRuntime, r, headroom_w: float,
                                  grid_w: float | None) -> BatteryDecision | None:
        """While an efficiency test runs: its fixed power, within the grid connection: charging no more than its
        headroom, discharging no more than the house uses plus what may go to the grid."""
        test = bat.test
        normal = type(bat.energy).min_delta
        if test is None or not test.running:
            bat.energy.min_delta = normal  # the test's shorter runs end with the test
            return None
        if not self.active or bat.mode == MODE_OFF:
            test.pause(now)  # back in shadow mode, or the battery turned off: on hold until resumed
            bat.energy.min_delta = normal
            self._schedule_save()
            self._notify()
            return None
        bat.energy.min_delta = TEST_RUN_DELTA  # many short runs at many powers, for the loss fit
        ac_id = bat.conf.get(CONF_AC_POWER)
        plug_w = read(self.hass, ac_id, "power") if ac_id else None
        e_in, e_out, _src = self._test_energy(bat, test.source)
        test.observe(now, bat.setpoint_w, r.power_w, plug_w, r.soc, e_in, e_out)
        done = len(test.results)
        sp = test.setpoint(now, r.soc, r.min_soc, r.max_soc)
        for row in test.results[done:]:
            if row["state"] in ("skipped",):
                continue
            _LOGGER.info("Battery %s test: %s %s W -> %s (%s kWh for %s%%, %s W)", test.kind, "charge" if row["dir"] > 0
                         else "discharge", row["w"], row["state"], row.get("kwh"), row.get("delta"), row.get("got_w"))
            self.hass.bus.async_fire(f"{DOMAIN}_event", {
                "type": "efficiency_test_step", "test": test.kind, "direction": "charge" if row["dir"] > 0 else "discharge",
                "power_w": row["w"], "state": row["state"], "measured_w": row.get("got_w"), "kwh": row.get("kwh"),
                "soc_pct": row.get("delta")})
        if len(test.results) > done:
            self._schedule_save()  # a long test survives a restart
            self._notify()
        test.sample(now, r.soc, sp, r.power_w, plug_w)
        if sp is None:
            bat.energy.min_delta = normal
            self._keep_test_result(bat, test, now)
            _LOGGER.info("Battery %s test %s: %s", test.kind, test.state, test.pairs())
            self.hass.bus.async_fire(f"{DOMAIN}_event", {"type": "efficiency_test", "test": test.kind, "state": test.state,
                                                         "roundtrip": test.pairs(), "total": test.totals()})
            self._schedule_save()
            self._notify()
            return None
        if sp > 0:
            sp = min(sp, headroom_w)
        elif sp < 0 and grid_w is not None:
            sp = max(sp, self._discharge_floor(grid_w, self._bat_measured(r)))
        return BatteryDecision("fixed", sp, reason="efficiency_test")

    # ------------------------------------------------------------- reaction test
    def response_meter(self, device: str) -> SignalBuffer | None:
        """The fast meter a reaction test of ``device`` reads ("battery", "solar" or a charger's id), or None."""
        if device == "battery" and self.battery is not None:
            ch = self.battery.adapter.channel
            return ch.fast if ch is not None else self.grid_fast
        if device == "solar":
            return self.solar_channel.fast if self.solar_channel is not None else None
        if device in self.chargers:
            return self.grid_fast
        return None

    def response_unavailable(self, device: str) -> str | None:
        """Why a reaction test of ``device`` cannot be done at all (None: it can)."""
        if self.response_meter(device) is None:
            return "no_fast_meter"
        if device == "solar":
            ent = self.conf.get(CONF_PV_LIMIT_ENTITY)
            if not ent or ent.split(".", 1)[0] == "switch":
                return "no_pv_limit"  # a switch cannot be put at half
        return None

    def start_response_test(self, device: str) -> None:
        """Start a reaction test; raises :class:`ResponseRefused` with the reason it cannot."""
        why = self.response_unavailable(device)
        if why:
            raise ResponseRefused(why)
        if not self.active:
            raise ResponseRefused("shadow")
        if any(t.running for t in self.response_tests.values()):
            raise ResponseRefused("running")
        now = time.time()
        buf = self.response_meter(device)
        assert buf is not None
        if device == "battery":
            bat = self.battery
            if bat.mode == MODE_OFF:
                raise ResponseRefused("mode_off")
            if bat.test is not None and bat.test.running:
                raise ResponseRefused("efficiency_test")
            r = bat.adapter.reading()
            if r.soc is None:
                raise ResponseRefused("soc_unknown")
            if r.soc < r.min_soc + 3 or r.soc > r.max_soc - 3:
                raise ResponseRefused("soc_edge")
            x = round(min(1000.0, 0.5 * (r.max_charge_w or 0.0), 0.5 * (r.max_discharge_w or 0.0)) / 50) * 50
            if x < 200:
                raise ResponseRefused("too_small")
            test = ResponseTest.begin(now, device, 0.0, [("charge", x), ("idle", 0.0), ("discharge", -x), ("idle", 0.0)],
                                      meter_delay=buf.delay, min_change=max(100.0, 0.25 * x))
        elif device == "solar":
            solar = self.solar_w() or 0.0
            state = self.hass.states.get(self.conf.get(CONF_PV_LIMIT_ENTITY) or "")
            if state is None or state.state in ("unavailable", "unknown"):
                raise ResponseRefused("no_pv_limit")
            if not (_f(self.conf, CONF_PV_PEAK_W) or self.pv_peak_w or float(state.attributes.get("max") or 0)):
                raise ResponseRefused("no_pv_peak")
            if solar < 600:
                raise ResponseRefused("too_little_sun")
            test = ResponseTest.begin(now, device, -1.0, [("limit", float(round(0.5 * solar))), ("release", -1.0)],
                                      meter_delay=buf.delay, min_change=max(100.0, 0.2 * solar))
        else:
            ch = self.chargers[device]
            if not ch.adapter.connected():
                raise ResponseRefused("not_connected")
            lim = ch.controller.limits
            lo = lim.min_current_a
            phase_i = self._phase_currents(now, self.grid_w or 0.0)
            free = self._free_for_charger(now, ch, phase_i) if phase_i else lim.max_current_a
            hi = float(min(lim.max_current_a, lo + 6, math.floor(free)))
            if hi - lo < 2:
                raise ResponseRefused("no_room")
            test = ResponseTest.begin(now, device, lo, [("up", hi), ("down", lo)], meter_delay=buf.delay,
                                      min_change=max(100.0, 0.5 * (hi - lo) * self._voltage() * ch.phases))
        self.response_tests[device] = test
        _LOGGER.info("Reaction test of %s started: %s", device, test.steps)
        self._notify()

    def stop_response_test(self, device: str) -> None:
        test = self.response_tests.get(device)
        if test is not None and test.running:
            test.stop(time.time())
            self._keep_response(test)

    def _keep_response(self, test: ResponseTest) -> None:
        self.response_results[test.device] = test.as_dict()
        _LOGGER.info("Reaction test of %s %s: %s", test.device, test.state, test.summary())
        self.hass.bus.async_fire(f"{DOMAIN}_event", {"type": "response_test", "device": test.device, "state": test.state,
                                                     "summary": test.summary()})
        self._schedule_save()
        self._notify()

    def _response_step(self, now: float, device: str) -> float | None:
        """The command a running reaction test of ``device`` gives now (None: no test, normal control)."""
        test = self.response_tests.get(device)
        if test is None or not test.running:
            return None
        if not self.active:
            test.stop(now, "shadow", failed=True)
            self._keep_response(test)
            return None
        buf = self.response_meter(device)
        if buf is None:
            test.stop(now, "no_fast_meter", failed=True)
            self._keep_response(test)
            return None
        before = (test.i, len(test.results))
        test.step(now, buf.samples)
        if not test.running:
            self._keep_response(test)
            return None
        if (test.i, len(test.results)) != before:
            self._notify()
        return test.command()

    def _response_test_decision(self, now: float, r, headroom_w: float, grid_w: float | None) -> BatteryDecision | None:
        """While the battery's reaction test runs: its fixed power, within the grid connection."""
        bat = self.battery
        cmd = self._response_step(now, "battery")
        if cmd is None or bat is None:
            return None
        if bat.mode == MODE_OFF:
            self.response_tests["battery"].stop(now, "mode_off", failed=True)
            self._keep_response(self.response_tests["battery"])
            return None
        sp = cmd
        if sp > 0:
            sp = min(sp, headroom_w)
        elif sp < 0 and grid_w is not None:
            sp = max(sp, self._discharge_floor(grid_w, self._bat_measured(r)))
        return BatteryDecision("fixed", sp, reason="response_test")

    async def _response_test_charger(self, now: float, ch: ChargerRuntime, phase_i: list[float]) -> bool:
        """While this charger's reaction test runs: its fixed current (True: the test drove the charger)."""
        test = self.response_tests.get(ch.subentry_id)
        if test is None or not test.running:
            return False
        if not ch.connected:
            test.stop(now, "not_connected", failed=True)
            self._keep_response(test)
            return False
        if phase_i and min(self.grid.headroom_a(phase_i)) < 0:
            test.stop(now, "overload", failed=True)  # the connection comes first: normal control takes over
            self._keep_response(test)
            return False
        if not phase_i or self.grid_w is None or (self.phase_channels and not self.phases_measured):
            test.stop(now, "no_measurement", failed=True)  # no reliable meters: no test steps
            self._keep_response(test)
            return False
        cmd = self._response_step(now, ch.subentry_id)
        if cmd is None:
            return False
        # the same budget as normal control: a step the connection has no room for ends the test
        free = self._free_for_charger(now, ch, phase_i)
        if cmd > ch.current_a and cmd > free:
            test.stop(now, "no_room", failed=True)
            self._keep_response(test)
            return False
        ch.wanted_a, ch.reason = cmd, "response_test"
        if cmd != ch.controller.current_a:
            ch.controller.current_a, ch.controller.last_change_t = cmd, now
        test = self.response_tests[ch.subentry_id]
        first = test.unsent
        sent_t = time.time()
        if await self._apply_charger(ch, cmd, force=first) and first:
            test.sent(sent_t)  # the step's clock starts when the current is really sent
        return True

    def _stop_response_test(self, now: float, ch: ChargerRuntime) -> None:
        """A running reaction test of a charger that is off, paused or unplugged ends (failed)."""
        test = self.response_tests.get(ch.subentry_id)
        if test is None or not test.running:
            return
        if not ch.connected or ch.mode == EV_MODE_OFF or ch.paused:
            test.stop(now, "not_connected" if not ch.connected else "paused" if ch.paused else "mode_off", failed=True)
            self._keep_response(test)

    async def async_apply_response(self, device: str) -> float:
        """Put the reaction time the last test advises in the device's settings (battery or charger)."""
        res = self.response_results.get(device) or {}
        advice = (res.get("summary") or {}).get("advice_s")
        if advice is None:
            raise ResponseRefused("no_result")
        if device == "battery" and self.battery is not None:
            sid, step, top = self.battery.subentry_id, 0.5, 60.0
        elif device in self.chargers:
            sid, step, top = device, 1.0, 120.0
        else:
            raise ResponseRefused("no_setting")
        value = min(top, math.ceil(float(advice) / step) * step)
        sub = self.entry.subentries[sid]
        self.hass.config_entries.async_update_subentry(self.entry, sub, data={**sub.data, CONF_RESPONSE_S: value})
        return value

    def _keep_test_result(self, bat: BatteryRuntime, test: EfficiencyTest, now: float) -> None:
        """A test that ended (done or stopped): keep what it measured, when it measured at least one power both
        ways. A test stopped half-way replaces an earlier result only when that one was not complete either."""
        res = test.result(now)
        prev = bat.test_results.get(test.kind)
        if res is not None and not res["complete"] and prev and prev.get("complete"):
            res = None  # a test stopped half-way does not replace a whole one done before
        if res is not None:
            bat.test_results[test.kind] = res
            if test.state == "done":
                bat.eff_mode = test.kind  # a finished test is used from now on (the user may choose otherwise)
            self.request_replan()
            self._schedule_save()

    def _test_energy(self, bat: BatteryRuntime, source: str | None = None) -> tuple[float | None, float | None, str]:
        """The energy in and out (kWh, cumulative) a test counts, from one source only: the smart plug, else the
        battery's own power added up (one sensor both ways), else its energy counters. The counters come last: some
        count charging on the cell side and discharging at the socket, which hides the loss of charging. A running
        test keeps the ``source`` it began with."""
        if source == "plug" or (source is None and self._has_plug(bat)):
            return bat.plug_io[0], bat.plug_io[1], "plug"
        if source == "power" or (source is None and bat.adapter.measured_power() is not None):
            return bat.power_io[0], bat.power_io[1], "power"
        c_in, c_out = self._battery_counters(bat)
        if c_in is not None and c_out is not None:
            return c_in, c_out, "counter"
        return bat.power_io[0], bat.power_io[1], "power"

    def start_efficiency_test(self) -> None:
        """Start the round-trip test; raises :class:`TestRefused` (``shadow``, ``no_battery``, ...)."""
        bat = self.battery
        if bat is None:
            raise TestRefused("no_battery")
        if not self.active:
            raise TestRefused("shadow")
        if bat.mode == MODE_OFF:
            raise TestRefused("mode_off")
        if not bat.conf.get(CONF_ALLOW_GRID_CHARGE, True):
            raise TestRefused("no_grid_charge")  # the test charges from the grid
        r = bat.adapter.reading()
        if r.soc is None:
            raise TestRefused("soc_unknown")
        if bat.test is not None and bat.test.state == "paused":
            bat.test.resume(time.time())  # turning a paused test on again: it goes on
            self._schedule_save()
            self._notify()
            return
        if bat.test is not None and bat.test.active:
            raise TestRefused("running")
        bat.test = EfficiencyTest.plan(time.time(), r.soc, r.min_soc, r.max_soc, r.max_charge_w or 0.0,
                                       r.max_discharge_w or 0.0, r.capacity_kwh, self._has_plug(bat),
                                       pct=bat.test_pct,
                                       source=self._test_energy(bat)[2])
        _LOGGER.info("Battery round-trip test started: %s", bat.test.plan_steps)
        self._schedule_save()
        self._notify()

    async def async_forget_efficiency(self) -> None:
        """Wipe the learned battery efficiency (runs and curves); learning starts again from now."""
        bat = self.battery
        if bat is None:
            return
        if bat.test is not None and bat.test.active:
            bat.test.stop()  # running or paused: what it measured is forgotten too
        bat.energy.forget(time.time())
        bat.roundtrip.forget()
        bat.test_results = {}
        bat.counter_stats = None  # the counters' round trip covers the time before too: again from the next refresh
        self._fits_seeded = True  # and not again from the history before now
        self.request_replan()
        self._schedule_save()
        self._notify()

    def set_efficiency_mode(self, mode: str) -> None:
        """Which efficiency the plan uses: the published curve, or what a test measured."""
        bat = self.battery
        if bat is None or mode not in EFF_MODES:
            return
        bat.eff_mode = mode
        self.request_replan()
        self._schedule_save()
        self._notify()

    def set_efficiency_learning(self, on: bool) -> None:
        """Adjust the efficiency with what everyday use measures (or not)."""
        bat = self.battery
        if bat is None:
            return
        bat.eff_learning = bool(on)
        self.request_replan()
        self._schedule_save()
        self._notify()

    def set_test_pct(self, pct: float) -> None:
        """How much state of charge each part of the test charges or discharges (%)."""
        bat = self.battery
        if bat is None:
            return
        bat.test_pct = min(20.0, max(2.0, float(pct)))
        self._schedule_save()
        self._notify()

    def stop_efficiency_test(self) -> None:
        bat = self.battery
        if bat is not None and bat.test is not None and bat.test.active:
            bat.test.stop()
            self._keep_test_result(bat, bat.test, time.time())
            self._schedule_save()
            self._notify()

    def pause_efficiency_test(self) -> None:
        """Hold the running test; resume it later (the part going on then starts again)."""
        bat = self.battery
        if bat is not None and bat.test is not None and bat.test.running:
            bat.test.pause(time.time())
            self._schedule_save()
            self._notify()

    def resume_efficiency_test(self) -> None:
        """Go on with a paused test; raises :class:`TestRefused` when HomeEMS may not drive the battery."""
        bat = self.battery
        if bat is None or bat.test is None or bat.test.state != "paused":
            raise TestRefused("not_paused")
        self.start_efficiency_test()

    def _track_sale(self, bat: BatteryRuntime, r, decision: BatteryDecision) -> None:
        """Remember a sale until the battery is clearly recharged above the buffer."""
        reserve = self.trade_buffer(time.time())[0]
        if decision.reason == "plan_export" and decision.setpoint_w < -100:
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
        return {"solar_w": s, "grid_w": g, "battery_w": b, "ev_w": ev, "ev_given_w": given, "devices_w": apps, "house_w": house}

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
        names = {"grid": "grid", "solar": "solar", "battery": "battery"}
        return {
            "auto_delays": bool(self.conf.get(CONF_AUTO_DELAYS, True)),
            "delays": {names[k]: {"learned": v.learned, "configured": v.configured, "votes": len(v.votes),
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
        if r.power_w is not None and dt < 10:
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

    # ------------------------------------------------------------- chargers
    async def _control_charger(
        self, now: float, ch: ChargerRuntime, grid_w: float, phase_i: list[float], battery_w: float
    ) -> None:
        ch.connected = ch.adapter.connected()
        if ch.adapter.connection_known():
            ch.unknown_since = None
        elif ch.was_connected:
            # the charger dropped off the network: the car is still there, its session goes on (for a while)
            ch.unknown_since = ch.unknown_since or now
            ch.connected = now - ch.unknown_since < CONNECTION_LOST_S
        if not ch.connected and ch.was_connected:
            self._book_ev_session(now, ch)
            ch.session_prices = []
        if ch.connected and not ch.was_connected:
            ch.session_kwh = ch.session_cost = ch.session_solar_kwh = 0.0  # a new charging session
            ch.session_prices = []
            ch.session_energy.start()
            ch.slot_hold = None  # a quarter held is of the session it was given to
            ch.session_start = now
            self._set_car(ch, None)  # which car: its tag tells (often a moment after plugging in)
        if ch.connected != ch.was_connected:
            ch.car_manual = None  # chosen for the car that was there
            ch.charge_on, ch.charge_on_idle_s = False, 0.0  # charging on is for the car plugged in when asked
            ch.car_stop.reset()
            ch.sun_run = False
            if not ch.connected and ch.departure_day == DEPARTURE_DAY_LATER:  # 'a day later' was for that charge
                ch.departure_day, ch.departure_at = DEPARTURE_NEXT, None
            ch.unplugged_t = None if ch.connected else now
            ch.overdue, ch.last_deadline = False, None
        # a state of charge entered by hand was for this charge: once the car has been away a minute (not a
        # flicker of the plug sensor) back to the energy target, until a new one is entered
        if (not ch.connected and ch.unplugged_t is not None and now - ch.unplugged_t >= UNPLUG_FORGET_S
                and ch.soc.forget_manual()):
            self.request_replan()
            self._schedule_save()
        ch.was_connected = ch.connected
        if ch.connected:
            self._pick_car(ch)
        self._sync_charger_range(ch)
        self._apply_charger_max(ch)
        ch.km_ready = self.km_ready(ch)
        ch.car_known = self.car_known(ch)
        soc, reported = ch.adapter.soc()
        ch.own_soc.reading(now, soc, reported)
        self._car_sensors(ch.conf, ch.own_soc, ch.own_range, soc)
        cars = self._cars_of(ch)
        for car in cars:
            car_soc = None
            if car.conf.get(CONF_EV_SOC_ENTITY):  # each car's own reading, also while it is away
                car_soc = read(self.hass, car.conf[CONF_EV_SOC_ENTITY])
                car.soc.reading(now, car_soc, reported_at(self.hass.states.get(car.conf[CONF_EV_SOC_ENTITY])))
            self._car_sensors(car.conf, car.soc, car.range, car_soc)
        kwh = ch.adapter.energy_kwh()
        power = ch.adapter.power_w()
        if power is not None:
            if ch.last_power_w is not None and abs(power - ch.last_power_w) >= CHARGER_JUMP_W:
                ch.power_jump_t = now
            ch.last_power_w = power
        self._watch_start(now, ch, power)
        if power is not None and power > CHARGING_W:
            ch.draw_t = now
        for est in [ch.own_soc] + [car.soc for car in cars]:
            if est is ch.soc:
                est.discharge_efficiency = _f(ch.conf, CONF_V2X_EFFICIENCY)
                est.meter(kwh)
                est.power(now, power)
            else:
                est.idle_meter(kwh)  # the energy goes to the car charging now, not to this one
        # this session's energy: from the charger's kWh meter when it has one (a reset or a gap counts once), else
        # from its power; counted also while paused (a car that charges anyway)
        by_counter = self._energy_choice(ch.conf, bool(ch.conf.get(CONF_CHARGER_ENERGY))) == ENERGY_COUNTER
        kwh_now = ch.session_energy.update(now, kwh if by_counter else None,
                                           power if not by_counter or kwh is None else None) if ch.connected else 0.0
        if ch.connected and self.import_price is not None and (
                not ch.session_prices or ch.session_prices[-1][1] != self.import_price):
            ch.session_prices.append((now, self.import_price))
            del ch.session_prices[:-3000]
        if kwh_now > 0:
            ch.session_kwh += kwh_now
            # what all chargers use together: two cars do not each pay for the same power from the grid. Without a
            # power meter: what the current given comes to
            v3 = self._voltage()
            used = sum(max(0.0, w) if (w := c.adapter.power_w()) is not None
                       else max(c.current_a, c.controller.limits.min_current_a) * v3 * c.phases
                       for c in self.chargers.values() if c.connected)
            from_grid = min(1.0, max(0.0, grid_w) / max(1.0, used))  # the rest came from the sun (or the battery)
            ch.session_solar_kwh += kwh_now * (1 - from_grid)
            ch.session_cost += kwh_now * (from_grid * (self.import_price or 0.0)
                                          + (1 - from_grid) * max(0.0, self.export_price or 0.0))
        if ch.v2x is not None:
            ch.v2x.meter(now, grid_w)
            ch.v2x.want_w = ch.v2x.export_w = 0.0  # decided again below, when it may
        self._learn_reaction(now, ch, power)
        if not ch.adopted:
            ch.first_t = ch.first_t or now
            if power is None and ch.conf.get(CONF_CHARGER_POWER) and now - ch.first_t < ADOPT_WAIT_S:
                return  # just started, the charger is not there yet: a car that charges must not be paused for it
            ch.adopted = True
            self._adopt_charging(now, ch, power)
        # a reaction test only under the normal stop conditions: off, paused or unplugged stop it (below)
        if ch.connected and ch.mode != EV_MODE_OFF and not ch.paused and await self._response_test_charger(now, ch, phase_i):
            return
        self._stop_response_test(now, ch)
        if not ch.connected or ch.mode == EV_MODE_OFF or ch.paused:
            ch.slot_hold, ch.sun_run = None, False
            ch.wanted_a, ch.reason = 0.0, "not_connected" if not ch.connected else "paused" if ch.paused else "mode_off"
            new = ch.controller.step(now, free_a=self._free_for_charger(now, ch, phase_i), wanted_a=0.0)
            await self._apply_charger(ch, new)
            return
        v = self._voltage()
        dt = now - ch.last_t if ch.last_t else 0.0
        ch.last_t = now
        if self.active and ch.current_a > 0 and dt < 10:
            ch.power_ratio.observe(power, ch.current_a * v * ch.phases, dt, settle_s=60)
            ch.check.observe(power, ch.current_a * v * ch.phases, dt)
        per_amp_w = v * ch.phases * self.charger_ratio(ch)
        ch.adapter.watts_per_amp = v * ch.phases
        charger_w = power or 0.0
        # solar surplus available to the car (+ what the battery is absorbing, if the car has priority)
        # (what another car gives back is no sun)
        grid_without_car = grid_w - charger_w + sum(c.v2x.power_w for c in self.chargers.values()
                                                    if c is not ch and c.v2x is not None)
        surplus = -grid_without_car
        shared = self._sun_avail.get(ch.subentry_id) if self._sun_avail is not None else None
        if shared is not None:
            # the order set: what those before it left (the car's own power counted in when it runs on the sun)
            surplus = shared + (0.0 if ch.subentry_id in self._sun_counted else charger_w)
        elif ch.conf.get(CONF_EV_SOLAR_PRIORITY):
            surplus += max(0.0, battery_w)
        else:
            surplus -= self._battery_sun_room(now, battery_w)  # the home battery takes the sun first
        if battery_w < 0 and shared is not None:
            if self.battery_may_charge_car(ch):
                surplus += -battery_w  # the shared pool left the discharge out; this car may have the battery's help
        elif battery_w < 0 and not self.battery_may_charge_car(ch):
            surplus -= -battery_w  # export from a discharging battery is not sun for the car
        surplus = ch.sun.add(now, surplus)
        solar_a = max(0.0, surplus) / per_amp_w
        lim = ch.controller.limits
        self._watch_car_stop(now, ch, power, dt if dt < 10 else 0.0)
        running = ch.sun_run and ch.current_a >= lim.min_current_a
        if ch.car_stop.no_sun(now):
            solar_a, running = 0.0, False  # full by its own limit: the sun is for the others
        elif running:
            if ch.current_a - 0.5 <= solar_a < ch.current_a:
                solar_a = ch.current_a  # around a whole amp: not up and down all the time
            # too little sun now: down to the minimum, and a stop only after the stop delay
            solar_a = max(solar_a, 0.1)
        sun_a = solar_a if running or solar_a >= lim.min_current_a else 0.0  # what charging on the sun alone would be
        if self.identifying_car(ch, now):
            # which car is plugged in is not known yet (its tag comes a moment later): nothing yet, also no
            # fallback charging of the charger; the plan follows once the car is known
            ch.slot_hold = None
            ch.wanted_a, ch.reason = 0.0, "identifying_car"
            new = ch.controller.step(now, free_a=self._free_for_charger(now, ch, phase_i), wanted_a=0.0)
            await self._apply_charger(ch, new)
            return
        cur_soc = ch.soc.soc
        target_reached = (cur_soc >= ch.goal_soc - 0.2 if cur_soc is not None
                          else ch.energy_target_kwh > 0 and ch.session_kwh >= ch.energy_target_kwh)
        below_min = cur_soc is not None and ch.min_soc > 0 and cur_soc < ch.min_soc
        # without a state of charge: the first kWh of a session right away
        priority_kwh = cur_soc is None and ch.priority_kwh > 0 and ch.session_kwh < ch.priority_kwh
        if ch.charge_on and dt < 10:
            # the car stops taking power while offered current: it is full (its own limit), charging on is done
            offered = ch.current_a >= lim.min_current_a and now - ch.controller.last_change_t > ch.controller.config.response_s
            ch.charge_on_idle_s = ch.charge_on_idle_s + dt if offered and (power or 0.0) < CHARGING_W else 0.0
            if ch.charge_on_idle_s >= CHARGE_ON_DONE_S:
                ch.charge_on, ch.charge_on_idle_s = False, 0.0
                self._schedule_save()
        if ch.hard_limit_reached():
            wanted, reason = 0.0, "hard_limit"
        elif below_min:
            wanted, reason = lim.max_current_a, "below_min_soc"
        elif ch.charge_on:
            # asked by hand: the estimate may be off, so charge at full power until the car itself stops
            wanted, reason = lim.max_current_a, "charge_on"
        elif priority_kwh:
            wanted, reason = lim.max_current_a, "priority_kwh"
        elif (neg_a := self._ev_negative_a(ch, cur_soc, sun_a)) > 0:
            wanted, reason = neg_a, "negative_price"
        elif ch.mode == EV_MODE_SOLAR:
            wanted, reason = (0.0, "full") if cur_soc is not None and cur_soc >= 99.5 else (solar_a, "solar")
        elif target_reached and sun_a > 0 and self._sun_past_goal(ch):
            wanted, reason = sun_a, "solar"
        elif target_reached:
            wanted, reason = 0.0, "target_reached"
        elif ch.mode in (EV_MODE_NORMAL, EV_MODE_FAST):
            wanted, reason = lim.max_current_a, ch.mode
        else:  # smart
            planned_w = next((w for s, e, w in ch.plan_power if s <= now < e), 0.0)
            # charging in a planned quarter: a new plan halfway (a price, a forecast, a reading changed) does not stop
            # it until the quarter ends; stopping and starting again costs more than the rest of the quarter saves
            hold = ch.slot_hold
            if hold is not None and (not hold[0] <= now < hold[1] or hold[3] != ch.session_start):
                hold = ch.slot_hold = None  # its quarter is over, or it was given to another session
            settled = (ch.session_start is not None and now - ch.session_start >= HOLD_SETTLE_S
                       and now - getattr(self, "_start_t", 0.0) >= HOLD_SETTLE_S)
            if planned_w > 0 and (power or 0.0) > CHARGING_W and settled:
                slot = next(((s, e, w) for s, e, w in ch.plan_power if s <= now < e), None)
                if slot is not None:
                    ch.slot_hold = (*slot, ch.session_start)
            elif planned_w <= 0 and hold is not None:
                planned_w = hold[2]
            if planned_w <= 0 and (power or 0.0) <= CHARGING_W:
                # the next planned quarter is about to begin: switched on a little earlier (what a start took the last
                # times), so the car draws power from the quarter's start and not half a minute later
                lead = self._start_lead_s(ch)
                planned_w = next((w for s, e, w in ch.plan_power if now < s <= now + lead and w > 0), 0.0)
            # up to whole amps, but not for a rounding difference: the plan's maximum (16 A in W) back to amps can come
            # out a hair above 16 (the learned charger ratio moves a little between plan and now), which is not 17 A
            planned_a = min(lim.max_current_a, math.ceil(planned_w / per_amp_w - 0.05)) if planned_w > 0 else 0.0
            if planned_a and planned_a < lim.min_current_a:
                planned_a = lim.min_current_a
            wanted = max(planned_a, sun_a)
            reason = "planned" if planned_a else ("solar" if wanted else "waiting_for_cheap_slot")
        if (ch.price_cap > 0 and (self.import_price is None or self.import_price > ch.price_cap)
                and reason in (EV_MODE_NORMAL, EV_MODE_FAST, "planned")):
            # above the price limit, or the price unknown (missing, expired): only what the sun gives; the limit
            # lets grid charging through only on a price known to be under it
            wanted = sun_a
            reason = "solar" if wanted else "price_above_cap"
        wanted = min(wanted, lim.max_current_a)  # never more than set for the charger (the sun can give more)
        if ch.phase_switch is not None:
            waiting, wanted = await self._phase_step(now, ch, reason, wanted, surplus, power)
            if waiting:
                return
        ch.wanted_a, ch.reason = wanted, reason
        if ch.car_stop.done and (power or 0.0) <= CHARGING_W and reason not in (
                "target_reached", "hard_limit", "full", "charge_on"):
            ch.reason = "car_full"  # still offered what was planned, for when it goes on
        if ch.v2x is not None and wanted <= 0 and reason in ("waiting_for_cheap_slot", "target_reached", "hard_limit"):
            if ch.v2x.decide(now, grid_w, battery_w, phase_i) > 0:
                ch.reason = "discharging"
        free = self._free_for_charger(now, ch, phase_i)
        own = ch.power_buffer.last()
        own_a = (max(0.0, own.value) / (self._voltage() * ch.phases * self.charger_ratio(ch))
                 if own is not None and ch.power_buffer.fresh(now) else None)
        # a start that is planned or asked for (not the sun): no waiting time to see the room stays (that guards
        # against a passing cloud); the connection's own checks (calm grid, the wait after a stop) still apply
        quick = reason in ("planned", EV_MODE_NORMAL, EV_MODE_FAST, "charge_on", "below_min_soc", "priority_kwh")
        new = ch.controller.step(now, free_a=free, wanted_a=wanted, charger_a_measured=own_a, quick=quick)
        ch.sun_run = new >= lim.min_current_a and (reason == "solar" or (reason == "negative_price" and wanted <= sun_a))
        await self._apply_charger(ch, new)

    async def _phase_step(self, now: float, ch: ChargerRuntime, reason: str, wanted: float, surplus: float,
                          power: float | None) -> tuple[bool, float]:
        """One phase or all of them, for what is wanted now. (a switch is going on: nothing else for now, the current)"""
        ps = ch.phase_switch
        assert ps is not None
        shown = ch.adapter.phases_shown()
        if ps.target is None and shown is not None and shown != ps.active:
            ch.use_phases(shown)  # switched elsewhere (its app, a restart)
            return False, 0.0  # the currents of this step were for the other phases
        if ps.target is None:
            if not (self.active and ch.phase_auto) or shown is None or not ch.adapter.can_pause() or (
                    ch.v2x is not None and ch.v2x.giving):
                return False, wanted
            lim = ch.controller.limits
            v = self._voltage()
            kind, watts = KEEP, 0.0
            if reason == "planned":
                kind = POWER
                watts = max(next((w for s, e, w in ch.plan_power if s <= now < e), 0.0),
                            ch.slot_hold[2] if ch.slot_hold else 0.0) or next((w for s, _e, w in ch.plan_power if s > now), 0.0)
            elif reason in (EV_MODE_NORMAL, EV_MODE_FAST, "charge_on", "below_min_soc", "priority_kwh") or (
                    reason == "negative_price" and (self.import_price or 0.0) < 0):
                kind = FULL
            elif reason in ("solar", "negative_price", "waiting_for_cheap_slot", "price_above_cap"):
                kind, watts = SUN, max(0.0, surplus)
            want = ps.wanted(now, kind, watts, lim.min_current_a, lim.max_current_a, v)
            charging = (power or 0.0) > CHARGING_W
            if want == ps.active or not ps.may_start(now, charging):
                if reason == "planned" and ps.active == 1:
                    wanted = min(wanted, lim.max_current_a)
                return False, wanted
            ps.begin(now, want)
        ch.wanted_a, ch.reason = 0.0, "switching_phases"
        ch.controller.current_a = 0.0
        # switched by hand to off, or HomeEMS no longer active: this step is not reached, the switch waits with it
        await self._apply_charger(ch, 0.0)
        step = ps.step(now, power > CHARGING_W if power is not None else None, shown)
        if step == "write":
            target = ps.target
            ps.written(now, bool(await ch.adapter.async_set_phases(target)))
        elif step == "done" and ps.fault is None:
            ch.use_phases(ps.active)
            ch.controller.last_change_t = now
        if ps.fault:
            _LOGGER.warning("%s: switching between one and all phases failed (%s)", ch.name, ps.fault)
        return True, 0.0

    def set_charger_trips(self, subentry_id: str, values: dict[str, Any], consent: bool = False) -> None:
        """Reminders and trips set on the dashboard: into the charger's settings (Home Assistant then reloads
        HomeEMS, as after the settings form). An empty calendar, word or list of persons removes the setting.

        Looking addresses up at OpenStreetMap sends the location of an event there: it is switched on only with the
        user's explicit consent (`consent`), kept with its time; switched off, the consent and the addresses looked
        up are removed."""
        from .const import CONF_EV_CALENDAR_GEOCODE_CONSENT, TRIP_KEYS  # noqa: PLC0415

        if subentry_id not in self.chargers:
            raise ValueError("unknown_charger")
        sub = self.entry.subentries[subentry_id]
        data = dict(sub.data)
        for key, value in values.items():
            if key not in TRIP_KEYS:
                raise ValueError("unknown_setting")
            if value in (None, "", []):
                data.pop(key, None)
            else:
                data[key] = value
        was = bool(sub.data.get(CONF_EV_CALENDAR_GEOCODE))
        if data.get(CONF_EV_CALENDAR_GEOCODE) and not was:
            if not consent:
                raise ValueError("consent_required")
            data[CONF_EV_CALENDAR_GEOCODE_CONSENT] = dt_util.utcnow().isoformat(timespec="seconds")
        elif not data.get(CONF_EV_CALENDAR_GEOCODE):
            data.pop(CONF_EV_CALENDAR_GEOCODE, None)
            data.pop(CONF_EV_CALENDAR_GEOCODE_CONSENT, None)
            if was:
                self.forget_addresses(but=subentry_id)
        if data != dict(sub.data):
            self.hass.config_entries.async_update_subentry(self.entry, sub, data=data)

    def forget_addresses(self, but: str | None = None) -> None:
        """Remove the addresses looked up at OpenStreetMap, unless another charger (than `but`) still has that
        consent."""
        if self._geo and not any(c.conf.get(CONF_EV_CALENDAR_GEOCODE) for sid, c in self.chargers.items() if sid != but):
            self._geo = {}
            self._schedule_save()

    def identifying_car(self, ch: ChargerRuntime, now: float) -> bool:
        """Just plugged in and the car not recognised yet, while its tag can tell (cars set up with a tag entity):
        waiting a moment for it (at most CAR_ID_WAIT_S), rather than planning for a guessed car."""
        if not ch.connected or ch.car is not None or ch.session_start is None or now - ch.session_start >= CAR_ID_WAIT_S:
            return False
        return any(v.tag_entity or v.plug_entity for v in self._cars_of(ch))

    def car_known(self, ch: ChargerRuntime) -> bool:
        """Which car is plugged in is known: plugged in, and recognised by its tag, or no cars set up (the charger's
        own car is the only one). Not plugged in: any car may come, so what a trip needs in % is an estimate."""
        return ch.connected and (ch.car is not None or not self._cars_of(ch))

    def km_ready(self, ch: ChargerRuntime) -> bool:
        """The target can be a range: the car plugged in is known (by its tag, or the charger's own car when no
        cars are set up), and its state of charge and its range (how far a percent goes) are known."""
        # how far a percent goes: learned from the car's range, else from the consumption set (the car's
        # integration may be out for a while)
        if not ch.connected or ch.soc.soc is None or not ch.km_per_pct() or ch.soc.capacity_kwh <= 0:
            return False
        return ch.car is not None or not self._cars_of(ch)

    def _ev_negative_a(self, ch: ChargerRuntime, cur_soc: float | None, solar_a: float) -> float:
        """The current for charging on at a price below zero, past the target: all it can at an import price below
        zero (taking is paid for), what would be delivered at an export price below zero; 0: not now."""
        if not ch.conf.get(CONF_EV_NEGATIVE_CHARGE, True) or not self.conf.get(CONF_NEGATIVE_LOADS, True):
            return 0.0
        if cur_soc is not None and cur_soc >= 99.5:
            return 0.0
        if cur_soc is None and ch.hard_limit < 100 and 0 < ch.energy_target_kwh <= ch.session_kwh:
            return 0.0  # a limit that cannot be seen: nothing extra past the energy asked for
        lim = ch.controller.limits
        if self.import_price is not None and self.import_price < 0:
            return lim.max_current_a
        if self.export_price is not None and self.export_price < 0 and (
                solar_a >= lim.min_current_a or (ch.sun_run and ch.current_a >= lim.min_current_a)):
            return solar_a
        return 0.0

    def _sun_past_goal(self, ch: ChargerRuntime) -> bool:
        """Solar surplus goes on to this car past its target, whatever the mode (when set): until it is full or at
        its hard limit. A limit that cannot be seen (no state of charge): not past the energy asked for."""
        if not ch.conf.get(CONF_EV_SUN_PAST_GOAL) or ch.mode == EV_MODE_OFF:
            return False
        soc = ch.soc.soc
        return ch.hard_limit >= 100 if soc is None else soc < min(99.5, ch.hard_limit - 0.2)

    def _watch_car_stop(self, now: float, ch: ChargerRuntime, power: float | None, dt: float) -> None:
        """A car that takes nothing any more of what it is offered stopped by itself: the plan no longer counts on
        it, and where it stopped is remembered for the nights to come. Charging past that point, it is forgotten."""
        if power is None or not self.active:
            return
        soc = ch.soc.soc
        drawing = power > CHARGING_W
        offered = (ch.current_a >= ch.controller.limits.min_current_a
                   and now - ch.controller.last_change_t > ch.controller.config.response_s
                   # waiting for a card, a charger that is away or refuses: that is not the car
                   and ch.tag_wait_t is None and ch.unknown_since is None and ch.limitation is None)
        took = ch.session_kwh >= 0.2 or (
            ch.draw_t is not None and ch.session_start is not None and ch.draw_t >= ch.session_start)
        change = ch.car_stop.step(now, dt, drawing, offered, took)
        if change == "done" and soc is not None and soc >= STOP_SOC_LEAST and ch.session_kwh >= 0.5:
            ch.keep_stop_soc(round(soc, 1) if soc < 98 else None)
        elif drawing and ch.stop_soc is not None and soc is not None and soc > ch.stop_soc + STOP_SOC_PAST:
            ch.keep_stop_soc(None)
            change = "past"
        if change is not None:
            _LOGGER.debug("%s: the car %s at %s %%", ch.name, change, soc)
            self.request_replan()
            self._schedule_save()

    def _book_ev_session(self, now: float, ch: ChargerRuntime) -> None:
        """A session that ended: what charging at the right moments saved against charging at once at full power."""
        if ch.session_start is None or ch.session_kwh < 0.5 or not ch.session_prices:
            return
        lim = ch.controller.limits
        max_kw = lim.max_current_a * self._voltage() * ch.phases * self.charger_ratio(ch) / 1000
        at_once = immediate_cost(ch.session_prices, ch.session_start, ch.session_kwh, max_kw)
        if at_once is None:
            return
        day = dt_util.as_local(dt_util.utc_from_timestamp(now)).date().isoformat()
        self.ledger.add_ev_session(day, ch.session_kwh, at_once - ch.session_cost)

    def _notify_charger(self, now: float, ch: ChargerRuntime) -> None:
        """Push notifications of plugging in, unplugging and power changes, to the persons of the session's tag."""
        _, tag = self.charger_tag(ch)
        tag = str(tag).strip() if tag else None
        if self.notifier.note_tag(ch.subentry_id, tag):
            self._schedule_save()
        car = next((v for v in self._cars_of(ch) if tag and v.has_tag(tag)), None) or ch.car
        v = self._voltage() * ch.phases * self.charger_ratio(ch)
        cur = self.hass.config.currency or "EUR"
        sym = {"EUR": "€", "USD": "$", "GBP": "£"}.get(cur, cur)
        cost = f"{sym} {ch.session_cost:.2f}".replace(".", "," if (self.hass.config.language or "").startswith("nl") else ".")
        for event, sess_tag, title, message in self.notifier.step(
                now, ch.subentry_id, ch.name, ch.connected, tag, car.name if car else None, ch.current_a,
                ch.current_a * v / 1000, ch.reason, ch.controller.grid_limited, ch.session_kwh,
                cost if ch.session_kwh > 0.01 else None):
            self.notifier.send(ch.subentry_id, sess_tag, event, title, message)

    def _cars_of(self, ch: ChargerRuntime) -> list[VehicleRuntime]:
        return [v for v in self.vehicles.values() if v.charger_id == ch.subentry_id]

    def charger_tag(self, ch: ChargerRuntime) -> tuple[str | None, str | None]:
        """(entity, tag now) of the charger's tag (the card that started the charging): from the cars set up for it,
        else an entity of the charger's own device whose id ends in "_trx" (go-e) or "_id_tag" (OCPP). (None, None): not known."""
        ent = next((v.tag_entity for v in self._cars_of(ch) if v.tag_entity), None)
        if ent is None:
            from homeassistant.helpers import entity_registry as er
            reg = er.async_get(self.hass)
            src = reg.async_get(ch.conf.get(CONF_CHARGER_POWER) or "")
            if src is not None and src.device_id:
                ent = next((e.entity_id for e in er.async_entries_for_device(reg, src.device_id)
                            if e.entity_id.endswith(("_trx", "_id_tag"))), None)
        if ent is None:
            return None, None
        st = self.hass.states.get(ent)
        tag = _norm_tag(st.state) if st is not None else ""
        return ent, (st.state if tag and tag != "0" else None)

    def _pick_car(self, ch: ChargerRuntime) -> None:
        """The car plugged in: chosen by hand, else by the tag it charges with, else the car that says it is plugged
        in; none of these: the one known stays."""
        cars = self._cars_of(ch)
        car = next((v for v in cars if v.subentry_id == ch.car_manual), None)
        car = car or next((v for v in cars if v.charges_now(self.hass)), None)
        if car is None and ch.car is None:
            # one that is plugged in somewhere; more than one: the one that said so when this charger got its car
            plugged = [(v, st) for v in cars if v.plug_entity and (st := self.hass.states.get(v.plug_entity)) is not None
                       and st.state == "on"]
            if len(plugged) > 1 and ch.session_start is not None:
                near = [(abs(st.last_changed.timestamp() - ch.session_start), v) for v, st in plugged]
                near = [x for x in near if x[0] <= CAR_PLUG_MATCH_S]
                car = min(near, key=lambda x: x[0])[1] if near else None
            elif plugged:
                car = plugged[0][0]
        if car is not None:
            self._set_car(ch, car)

    def set_v2x(self, subentry_id: str, on: bool) -> None:
        """The car may give power back, or not for now."""
        ch = self.chargers[subentry_id]
        if ch.v2x is not None and ch.v2x.enabled != on:
            ch.v2x.enabled = on
            self.request_replan()
            self._schedule_save()
            self._notify()

    def set_phase_auto(self, subentry_id: str, on: bool) -> None:
        """HomeEMS chooses between one and all phases, or leaves them as they are."""
        ch = self.chargers[subentry_id]
        if ch.phase_auto != on:
            ch.phase_auto = on
            self.request_replan()
            self._schedule_save()
            self._notify()

    def set_charger_car(self, subentry_id: str, vehicle_id: str | None) -> None:
        """Which car is at the charger, chosen by hand (None: HomeEMS finds out)."""
        ch = self.chargers[subentry_id]
        if vehicle_id is not None and all(v.subentry_id != vehicle_id for v in self._cars_of(ch)):
            raise ValueError("unknown_car")
        ch.car_manual = vehicle_id
        if vehicle_id is None:
            self._set_car(ch, None)
        self._pick_car(ch)
        self._schedule_save()
        self._notify()

    def _set_car(self, ch: ChargerRuntime, car: VehicleRuntime | None) -> None:
        if ch.car is car:
            return
        ch.car = car
        ch.car_stop.reset()
        ch.soc = car.soc if car is not None else ch.own_soc
        if car is not None:
            ch.last_car = car
        self._car_values(ch, car if car is not None and car.own_settings else None)
        self.request_replan()
        self._schedule_save()

    def _car_values(self, ch: ChargerRuntime, car: VehicleRuntime | None) -> None:
        """A car with settings of its own brings its mode, target, departure and so on; the ones of the car (or of
        the charger) before it are kept for the next time. Changed on the dashboard, they are that car's."""
        to = car.subentry_id if car is not None else None
        if to == ch.values_of:
            return
        self.profiles.charger_off(ch.subentry_id)  # what a profile laid over them is not the car's
        was = self.vehicles.get(ch.values_of or "")
        if ch.values_of is None:
            ch.own_values = ch.values()
        elif was is not None:
            was.values = ch.values()
        # a car that charges here for the first time starts with the charger's values
        ch.load_values((car.values or ch.own_values) if car is not None else ch.own_values)
        ch.values_of = to
        self._apply_charger_max(ch)
        self.profiles.charger_on(ch.subentry_id)

    def set_charger_value(self, subentry_id: str, key: str, value: Any) -> None:
        """One value as it is, without what goes with a change by hand (see ``update_charger``)."""
        ch = self.chargers[subentry_id]
        setattr(ch, key, value)
        ch.last_deadline, ch.overdue = None, False
        self.request_replan()

    def _adopt_charging(self, now: float, ch: ChargerRuntime, power: float | None) -> None:
        """A car charging when HomeEMS starts (a restart, a reload, an update): carry on at the current it has,
        instead of starting from 0 A, which pauses it for the start delay (and some chargers take long to resume)."""
        if not ch.connected or power is None or power <= CHARGING_W:
            return
        lim = ch.controller.limits
        setting = ch.adapter.current_setting()
        amps = setting if setting and setting > 0 else power / (self._voltage() * ch.phases)
        amps = max(lim.min_current_a, min(lim.max_current_a, float(round(amps))))
        ch.controller.current_a = ch.current_a = amps
        ch.controller.last_change_t = now

    def _sync_charger_range(self, ch: ChargerRuntime) -> None:
        """The controller decides within what the charger's setting takes now: its lowest positive current (a
        budget below it means pause, not a write the setting clamps up) and its step."""
        lo, hi, step = ch.adapter.device_range()
        lim = ch.controller.limits
        lim.min_current_a = max(_f(ch.conf, CONF_MIN_A), lo if lo and lo > 0 else 0.0)
        ch.device_max_a = hi if hi and hi > 0 else None
        if step and step > 0:
            lim.current_step_a = max(1.0, step)

    def _apply_charger_max(self, ch: ChargerRuntime) -> None:
        """The user's maximum charging current, within what the charger allows (from its settings)."""
        top = _f(ch.conf, CONF_MAX_A)
        if ch.device_max_a is not None:
            top = min(top, ch.device_max_a)
        lim = ch.controller.limits
        lim.max_current_a = max(lim.min_current_a, min(top, ch.max_current_a)) if ch.max_current_a > 0 else top

    def battery_may_charge_car(self, ch: ChargerRuntime) -> bool:
        """The battery may help charge this car (the battery's setting, else the charger's older one)."""
        bat = self.battery
        if bat is not None and CONF_BATTERY_CHARGES_CAR in bat.conf:
            return bool(bat.conf[CONF_BATTERY_CHARGES_CAR])
        return bool(ch.conf.get(CONF_BATTERY_MAY_SUPPLY))

    def charger_ratio(self, ch: ChargerRuntime) -> float:
        """Share of the nominal charging power the car really takes (the car's own limit, the real voltage, one of
        three phases): as soon as a few minutes of steady charging showed it, else 1.0."""
        lr = ch.power_ratio
        if not self.self_tuning or lr.value is None or lr.seconds < CHARGER_RATIO_MIN_S:
            return 1.0
        return lr.value

    def _free_for_charger(self, now: float, ch: ChargerRuntime, phase_i: list[float]) -> float:
        """Free current for the charger, less the room the battery still wants when it charges first."""
        # the battery: the room it wants (charging first), or at least the charging it was sent and does not show
        # yet; one of the two, not both (they are the same current)
        n = len(phase_i)
        bat_pending = 0.0
        if n:
            per = self._pending_a(now, n, exclude=ch)
            others = self._pending_a(now, n, exclude=ch, battery=False)
            bat_pending = max((a - b for a, b, p in zip(per, others, range(n)) if self._charger_on_phase(ch, p, n)),
                              default=0.0)
        return self._free_room(now, ch, phase_i) - max(self._battery_reserve_a(ch, phase_i), bat_pending)

    def _battery_reserve_a(self, ch: ChargerRuntime, phase_i: list[float]) -> float:
        """The battery charges first (the default): the grid charging it wants and does not do yet, as a current on
        the charger's phase. The charger goes down first, then the battery takes the room. Not in fast mode: then the
        car comes first, as asked."""
        bat = self.battery
        if bat is None or not bat.want_w or self._grid_before_battery(ch.subentry_id) or ch.mode == EV_MODE_FAST \
                or self._goal_before_battery(ch):
            return 0.0
        doing = max(0.0, bat.adapter.reading().power_w or 0.0)
        missing = max(0.0, bat.want_w - doing)
        if not missing or not phase_i:
            return 0.0
        n = len(phase_i)
        if n > 1 and self.fleet is not None:
            shares = self.fleet.phase_shares(n)
            return missing / self._voltage() * max(
                (s for p, s in enumerate(shares) if self._charger_on_phase(ch, p, n)), default=0.0)
        if n > 1 and self._battery_three_phase(n):
            return missing / (self._voltage() * n)
        if n > 1 and ch.phases < n and not self._charger_on_phase(ch, self._battery_phase(n), n):
            return 0.0  # the battery is on another phase
        return missing / self._voltage()

    def _free_room(self, now: float, ch: ChargerRuntime, phase_i: list[float]) -> float:
        """Free current on the charger's phases, excluding what the charger draws itself.

        The charger's own current is read at the moment the grid meter
        describes (delay compensation), so a lagging meter does not create
        a phantom load step.
        """
        if not phase_i:
            return 0.0
        moment = now - self.grid_accurate.delay
        # the charger's own power only from a fresh reading of it: a meter that went quiet (or is out) explains
        # nothing, so nothing is subtracted (its last value could free room for a car that is no longer the load)
        own_w = ch.power_buffer.at(moment) if ch.power_buffer.fresh(now) else None
        own_w = max(0.0, own_w or 0.0) if ch.v2x is None else own_w or 0.0
        own_a = own_w / (self._voltage() * ch.phases)
        one = self._car_phase(ch, phase_i, own_w)
        if one is not None:
            own_a = own_w / self._voltage()  # a one-phase car on a multi-phase charger: all of it on that phase
        # spread evenly only without any phase meter; a phase meter that is out counts as fully loaded (above), the
        # others keep their real values: an even spread of the net power would free room nobody measured
        estimated = (self._phase_even() and len(phase_i) > 1 and self.grid_w is not None)
        if estimated:
            load = self.grid_w / (self._voltage() * len(phase_i))  # per phase, evenly
        else:
            phases = [p for p in range(len(phase_i)) if self._charger_on_phase(ch, p, len(phase_i))]
            if one is not None:
                phases = range(one, one + 1)
            load = max(phase_i[p] for p in phases)
        measured_a = own_a
        own_a += self._charger_rise_a(now, moment, ch, max(0.0, own_a), load * (len(phase_i) / ch.phases if estimated else 1.0))
        # what the other chargers were sent and do not show yet (the battery's part: in _free_for_charger)
        pending = self._pending_a(now, len(phase_i), exclude=ch, battery=False)
        if estimated:
            # no phase meters: the rest of the house spread evenly over the phases, the charger on its own
            # (subtracting a one-phase charger's whole current from an even share would free far too much)
            rest_a = max(0.0, self.grid_w / self._voltage() - own_a * ch.phases) / len(phase_i)
            free = self.grid.limit_a - rest_a - max(pending)
        else:
            free = min(self.grid.limit_a - (phase_i[p] - own_a) - pending[p] for p in phases)
        per_a = self._voltage() * (1 if one is not None else ch.phases)
        room = self.extras.charger_room_w(now, ch, measured_a * per_a)
        if room is not None:
            # the chosen limit counts all phases together: what is left of it, with what the car takes itself
            free = min(free, room / per_a - max(pending) / ch.phases)
        return free

    def _car_phase(self, ch: ChargerRuntime, phase_i: list[float], own_w: float) -> int | None:
        """The one phase a car on a multi-phase charger proves to use: it takes about a third of the nominal power
        and exactly one measured phase carries its whole current. Else None (spread over its phases: subtracting
        less of its own current per phase is the safe side)."""
        n = len(phase_i)
        if ch.phases < 2 or n < 2 or own_w <= CHARGING_W or not self.phases_measured:
            return None
        ratio = ch.power_ratio.value
        if ratio is None or ratio > 0.5:
            return None
        own_one = own_w / self._voltage()
        carrying = [p for p in range(n) if self._charger_on_phase(ch, p, n) and phase_i[p] >= own_one - 1.0]
        return carrying[0] if len(carrying) == 1 else None

    def _pending_a(self, now: float, phases: int, exclude: object = None, battery: bool = True) -> list[float]:
        """Per phase: current HomeEMS sent devices (more charging current, battery charging) that the meters do
        not show yet. Room taken by one device is not offered again to another before it shows; what has shown is
        in the measurement and counts once. A reduction frees nothing here: only when the meter shows it."""
        out = [0.0] * max(1, phases)
        v = self._voltage()
        for c in self.chargers.values():
            if c is exclude or c.raise_t is None:
                continue
            window = max(CHARGER_RAISE_WINDOW_S, 4 * c.controller.config.response_s)
            if now - c.raise_t > window:
                continue
            own = c.power_buffer.last()
            seen_a = max(0.0, own.value) / (v * c.phases) if own is not None and c.power_buffer.fresh(now) else 0.0
            missing = max(0.0, c.current_a * self.charger_ratio(c) - seen_a)
            for p in range(len(out)):
                if self._charger_on_phase(c, p, len(out)):
                    out[p] += missing
        for fl in self.loads.values():
            if fl is exclude or fl.on_t is None or now - fl.on_t > LOAD_PENDING_S or not fl.adapter.is_switch:
                continue
            seen = fl.adapter.power_w() or 0.0
            missing = max(0.0, self.load_power(fl) - seen) / v
            out = [x + missing for x in out]  # its phase is not known: on each one
        bat = self.battery
        if battery and bat is not None and bat is not exclude and bat.setpoint_w > 0 and self._bat_raise_t is not None \
                and now - self._bat_raise_t <= BAT_RAISE_WINDOW_S:
            missing_w = max(0.0, bat.setpoint_w - max(0.0, bat.adapter.reading().power_w or 0.0))
            if self.fleet is not None:
                out = [x + missing_w * s / v for x, s in zip(out, self.fleet.phase_shares(len(out)))]
            elif self._battery_three_phase(len(out)):
                out = [x + missing_w / (v * len(out)) for x in out]
            else:
                out[self._battery_phase(len(out))] += missing_w / v
        return out

    def _charger_rise_a(self, now: float, moment: float, ch: ChargerRuntime, own_a: float, load_a: float) -> float:
        """The part of a rise on the charger's phase that is the car starting (or going up) before the charger's own
        meter, often slower than the grid's, shows it: up to the current the charger may give, for a short while.
        Without this the start of every charge looks like another load and the safety cut takes the current down,
        then it may only go up again after the calm time. A rise the charger's meter does not confirm within the
        grace time is another load after all, and the cut follows (well within what a fuse takes)."""
        # the charger's reading that describes ``moment`` (the one ``own_a`` comes from)
        t = ch.power_buffer.received_time(moment + ch.power_buffer.delay)
        room = ch.controller.current_a - own_a  # what the car may still start to draw
        if t != ch.own_ref_t:  # a new reading of the charger: it explains what came before
            if ch.own_ref_t is None or room <= 0.5 or ch.controller.current_a <= 0:
                ch.own_ref_load = load_a  # steady (or off): all of the load is explained
            else:
                # still going up (a reading taken halfway the car's start): it explains only the part it shows,
                # the rest of the rise stays the car's for the grace time. Taking the whole load as explained
                # here made the rest of the start look like another load, and the safety cut stopped the charge.
                ch.own_ref_load = min(load_a, ch.own_ref_load + max(0.0, own_a - ch.own_ref_a))
            ch.own_ref_t, ch.own_ref_a = t, own_a
            if load_a - ch.own_ref_load < 0.5:
                ch.rise_since = None
                return 0.0
        grace = max(CHARGER_RISE_GRACE_S, 2 * ch.controller.config.response_s)
        if own_a < 0.5 and room >= ch.controller.limits.min_current_a:
            # the car takes nothing (yet) of what it is offered, and a meter at 0 W may say nothing more: what the
            # house does meanwhile is no start of the car. Else a kettle uses up the grace time, and the car that
            # starts a moment later (its card was shown) is stopped as an overload
            if load_a < ch.own_ref_load:
                ch.own_ref_load, ch.rise_since = load_a, None
            elif ch.rise_since is not None and load_a >= ch.rise_load + ch.controller.limits.min_current_a / 2:
                ch.rise_since = now  # up again: this may be the car
            elif ch.rise_since is not None and now - ch.rise_since > grace:
                ch.own_ref_load, ch.rise_since = load_a, None  # it was the house
            ch.rise_load = load_a
        rise = load_a - ch.own_ref_load
        window = max(CHARGER_RAISE_WINDOW_S, 4 * ch.controller.config.response_s)
        # the car's own: a higher current was just sent, or the car drew power a moment ago and stopped by itself
        # (a pause of its own, balancing): it starts again on the current it is offered, without a command
        recent = ((ch.raise_t is not None and now - ch.raise_t <= window)
                  or (ch.draw_t is not None and now - ch.draw_t <= CAR_RESUME_S))
        if rise < 0.5 or room <= 0.5 or not recent:
            # a rise without a recent higher current sent to it is not the car: another load (a car taking less
            # than offered for long does not explain a new load on the phase)
            ch.rise_since = None
            return 0.0
        if ch.rise_since is None:
            ch.rise_since = now
        return min(rise, room) if now - ch.rise_since <= grace else 0.0

    async def _apply_charger(self, ch: ChargerRuntime, amps: float, force: bool = False) -> bool:
        before = ch.current_a
        ch.current_a = amps
        if not self.active:
            return False
        if ch.v2x is not None and await ch.v2x.step(time.time(), amps):
            return False  # the car gives power, or that is being stopped first
        sent_t = time.time()
        before_w = ch.adapter.power_w()  # the baseline before the command (a fast charger answers before the write returns)
        self._write_release(f"charger:{ch.subentry_id}")  # the control steers it again (fresh data, active)
        sent = await self._write_latest(f"charger:{ch.subentry_id}", partial(ch.adapter.async_apply, amps, force=force))
        if sent is None:  # still on its way (a slow charger): the newest command follows when it is done
            if amps > before:
                ch.raise_t = sent_t  # reserved as pending meanwhile: the room is not given to another device
            lo = ch.controller.limits.min_current_a
            if amps >= lo > before:
                ch.start_sent_t = sent_t  # a start on its way: "starting" already
            return False
        # a pause the charger cannot do (no on/off, its lowest current above 0): it charges at its minimum
        ch.limitation = "cannot_pause" if amps <= 0 and ch.connected and not ch.adapter.can_pause() else (
            None if sent else (ch.adapter.last_error and "write_failed"))
        if amps <= 0 and ch.adapter.pause_ignored:
            ch.limitation = "pause_ignored"  # it shows the pause, sent again and again, and still charges
        if sent and amps > before:
            ch.raise_t = sent_t
        lo = ch.controller.limits.min_current_a
        if amps < lo:
            ch.start_sent_t = None
        elif sent and before < lo:
            ch.start_sent_t = sent_t  # started: "starting" until the car draws power
        if sent and abs(amps - before) * self._voltage() * ch.phases >= CHARGER_JUMP_W:
            ch.power_jump_t = sent_t  # switched on or off, or a big step: the battery holds while it settles
        if sent and amps != before and min(amps, before) >= lo:
            power = ch.adapter.power_w()
            if power is not None and power > CHARGING_W:
                ratio = ch.power_ratio.value or 1.0
                ch.reaction.sent(sent_t, power, (amps - before) * self._voltage() * ch.phases * ratio, before_w=before_w)
        return sent

    def _watch_start(self, now: float, ch: ChargerRuntime, power: float | None) -> None:
        """A start under way: once the car draws power, how long that took is learned (the lead for the next
        planned start); a start not answered for long, or the car unplugged, is no longer one."""
        if ch.start_sent_t is None:
            return
        if power is not None and power > CHARGING_W:
            lag = now - ch.start_sent_t
            if 1.0 <= lag <= START_WATCH_S:
                ch.start_lag_s = lag if ch.start_lag_s is None else 0.7 * ch.start_lag_s + 0.3 * lag
                self._schedule_save()
            ch.start_sent_t = None
        elif not ch.adapter.connected() or now - ch.start_sent_t > START_WATCH_S:
            ch.start_sent_t = None

    def charger_starting(self, ch: ChargerRuntime) -> bool:
        """Switched on by HomeEMS and the car not drawing power yet (the charger and car are starting)."""
        return bool(ch.connected and ch.start_sent_t is not None and not ch.paused and not ch.car_stop.done
                    and ch.current_a >= ch.controller.limits.min_current_a)

    def _start_lead_s(self, ch: ChargerRuntime) -> float:
        lag = ch.start_lag_s if ch.start_lag_s is not None else START_LAG_DEFAULT_S
        return max(0.0, min(START_LEAD_MAX_S, lag))

    def _learn_reaction(self, now: float, ch: ChargerRuntime, power: float | None) -> None:
        """The reaction time seen in normal control: the control waits at least that long after a step (self-tuning)."""
        st = self.hass.states.get(ch.conf.get(CONF_CHARGER_POWER) or "")
        ch.reaction.seen(now, power, measured_t=reported_at(st) if st is not None else None)
        learned = ch.reaction.value if self.self_tuning else None
        ch.controller.config.response_s = min(60.0, max(ch.base_response_s, (learned or 0.0) + 1.0))

    # ------------------------------------------------------------- appliances
    async def _control_appliance(self, now: float, app: ApplianceRuntime) -> None:
        ready = app.adapter.ready()
        if app.adapter.ready_known():  # an entity that drops out and comes back is not a machine made ready again
            if app.auto_schedule and ready and not app.last_ready and (app.job is None or app.job.status not in ACTIVE_STATES):
                self._new_job(app)  # the plan follows beside the control, which must not wait for it
            app.last_ready = ready
        if app.finish_retry_t is not None and self.active and now >= app.finish_retry_t \
                and (app.job is None or app.job.status not in ACTIVE_STATES):
            await self._finish_appliance(now, app)
        job = app.job
        if job is None or job.status not in ACTIVE_STATES:
            return
        before = job.status
        command = app.tracker.step(job, TrackerInputs(now, ready, app.adapter.running(), app.adapter.power_w()))
        if command == "start":
            # the job is starting only once the command went out: in shadow mode, not ready or refused it is not
            if not self.active:
                app.tracker.mark_not_sent(job, "shadow_mode_not_started")
            elif not (app.adapter.ready() and app.job is job):  # re-check right before writing
                app.tracker.mark_not_sent(job, "not_ready")
            else:
                try:
                    await app.adapter.async_start()
                except Exception as err:  # noqa: BLE001
                    app.tracker.mark_failed(job, str(err))
                else:
                    app.tracker.mark_sent(job, time.time())
        elif command == "stop" and self.active:
            await self._finish_appliance(now, app)
        if job.status == JOB_DONE and before != JOB_DONE and job.started_t and job.ended_t:
            app.learned.add(job.measured_kwh, job.ended_t - job.started_t, job.curve_w)
        if job.status != before:
            self.hass.bus.async_fire(f"{DOMAIN}_event", {
                "type": "appliance_status", "appliance": app.name, "status": job.status, "message": job.message,
            })
            self.request_replan()
            self._schedule_save()

    async def _finish_appliance(self, now: float, app: ApplianceRuntime) -> None:
        """Switch off after the run; refused (the plug is out for a moment): again every minute until it is done."""
        try:
            await app.adapter.async_finish()
        except Exception as err:  # noqa: BLE001
            app.finish_retry_t = now + 60
            self._log_failure(f"finish:{app.subentry_id}", f"Switching {app.name} off after its run failed: {err}")
        else:
            app.finish_retry_t = None

    # ------------------------------------------------------------- flexible loads
    def _negative_for(self, load: FlexRuntime, grid_w: float) -> bool:
        """Running this load now earns money: the import price is below zero, or the export price is and the load
        would use power that is delivered now."""
        if not self.conf.get(CONF_NEGATIVE_LOADS, True) or self.import_price is None:
            return False
        if self.import_price < 0:
            return True
        own = load.adapter.power_w() or 0.0
        return self.export_price is not None and self.export_price < 0 and -grid_w + own >= 0.5 * self.load_power(load)

    async def _control_solar(self, now: float, grid_w: float, battery_w: float) -> None:
        """Limit the solar inverter when delivering (or at a negative import price even producing) costs money."""
        if not self.active and self.pv_limited:
            # switched off with a limit of ours still there (the inverter was out, or did not show it yet)
            await self._release_solar()
        solar_w = self.solar_w()
        if solar_w is not None and solar_w > self.pv_peak_w and self.limiter.state == FREE:
            self.pv_peak_w = solar_w
        ent = self.conf.get(CONF_PV_LIMIT_ENTITY)
        if not ent:
            return
        testing = (t := self.response_tests.get("solar")) is not None and t.running
        if not self.conf.get(CONF_PV_LIMIT_ON, True) and not testing:
            if self.active and self.pv_limited:
                await self._release_solar()  # switched off while limited: the inverter gets its power back
            return
        state = self.hass.states.get(ent)
        if state is None or state.state in ("unavailable", "unknown"):
            return
        domain = ent.split(".", 1)[0]
        bat = self.battery
        room = False
        slot = self.plan.slot_at(now) if self.plan is not None else None
        # the plan's surplus only with a solar forecast behind it: without one the surplus is unknown (None), not 0
        forecast = self._solar_raw is not None and self._solar_raw.available
        expected = (max(0.0, slot.solar_w - slot.load_w - slot.fixed_load_w)
                    if slot is not None and forecast else None)
        if bat is not None and self.active and bat.mode != "off":
            r = bat.adapter.reading()
            d = bat.decision
            max_ch = d.max_charge_w if d is not None and d.max_charge_w is not None else (r.max_charge_w or 0.0)
            room = r.soc is not None and r.soc < r.max_soc - 1
            # a number limit follows the battery: room while it can take more. A switch is all or nothing: judged
            # on the expected surplus, else switching off empties the room and the next check switches on again
            room = room and (battery_w < 0.85 * max_ch if domain != "switch" else (expected or 0.0) <= 0.85 * max_ch)
        peak = _f(self.conf, CONF_PV_PEAK_W) or self.pv_peak_w
        attrs = state.attributes
        unit = str(attrs.get("unit_of_measurement") or "W")
        top = float(attrs.get("max") or 0) or None
        if not peak and top and unit in ("W", "kW"):
            peak = top * (1000 if unit == "kW" else 1)
        i = CurtailInputs(now, self.import_price, self.export_price, grid_w, solar_w, room, peak or 0.0,
                          use_w=max(0.0, grid_w + (solar_w or 0.0) - battery_w),
                          surplus_w=expected)
        if domain == "switch":
            want = self.limiter.switch(i)
            if not self.active:
                return
            if not want and state.state == "on":
                await self.hass.services.async_call("switch", "turn_off", {"entity_id": ent})
                self.pv_limited = True
                self.pv_restore, self.pv_restore_for = None, {"entity": ent, "unit": None}
                self._schedule_save()
            elif want and self.pv_limited:
                await self._release_solar()
            return
        if not peak:
            return  # without the peak power the limit cannot be put in the entity's unit
        test_cmd = self._response_step(now, "solar")
        if test_cmd is not None:
            limit = peak if test_cmd < 0 else test_cmd  # the reaction test: a fixed limit, or the full power
        else:
            limit = self.limiter.number(i)
        if limit is None:
            # free: give back only a limit of our own (a limit the user or the grid operator set stays)
            if self.active and self.pv_limited:
                await self._release_solar()
            return
        else:
            value = limit / 1000 if unit == "kW" else 100 * limit / peak if unit == "%" else limit
            value = min(value, top) if top is not None else value
            value = max(value, float(attrs.get("min") or 0))
        try:
            now_v = float(state.state)
        except ValueError:
            now_v = None
        # a limit someone else set (the user, the grid operator) stays the upper bound: ours only ever goes lower
        outer = self.pv_restore if self.pv_limited else now_v
        if outer is not None and test_cmd is None:
            value = min(value, outer)
        step = float(attrs.get("step") or 0) or None
        if step:
            value = round(value / step) * step
        test = self.response_tests.get("solar") if test_cmd is not None else None
        if test is not None and test.unsent and now_v is not None and abs(now_v - value) < max(step or 0.0, 1e-6):
            test.sent(time.time())  # the inverter has this limit already
        if not self.active:
            return
        same = now_v is not None and abs(now_v - value) < max(step or 0.0, 1e-6)
        if same:
            await self._pv_limit_counts(ent, unit, now_v)
            return
        if not self.pv_limited:
            # the value before our first limit (one the user or the grid operator set): given back on release
            self.pv_restore = now_v
            self.pv_restore_for = {"entity": ent, "unit": unit}
        sent_t = time.time()
        await call_service(self.hass, domain, "set_value", {"entity_id": ent, "value": value}, blocking=False)
        if test is not None:
            test.sent(sent_t)  # the step's clock starts when the limit is really sent
        if not self.pv_limited:
            self.pv_limited = True
            self._schedule_save()
        await self._pv_limit_counts(ent, unit, now_v)

    async def _pv_limit_counts(self, ent: str, unit: str, before: float | None) -> None:
        """Turn on the switch an inverter needs before it follows the limit (after the number, so never a wrong one).

        One that was on already is not ours: it stays on afterwards."""
        sw = self.conf.get(CONF_PV_LIMIT_SWITCH)
        st = self.hass.states.get(sw or "")
        if st is None or st.state != "off" or time.monotonic() - self._pv_switch_t < 30:
            return
        self._pv_switch_t = time.monotonic()
        if not self.pv_limited:  # the number stood right already: only the switch makes it a limit of ours
            self.pv_limited, self.pv_restore, self.pv_restore_for = True, before, {"entity": ent, "unit": unit}
        self.pv_restore_for = {**(self.pv_restore_for or {}), "switch": sw}
        self._schedule_save()
        await self.hass.services.async_call(sw.split(".", 1)[0], "turn_on", {"entity_id": sw})

    async def _release_solar(self, entity: str | None = None, force: bool = False) -> None:
        """Give the inverter its full power back after a limit of our own (also when control stops)."""
        ent = entity or self.conf.get(CONF_PV_LIMIT_ENTITY)
        if not self.pv_limited or not ent:
            return
        state = self.hass.states.get(ent)
        if state is None or state.state in ("unavailable", "unknown"):
            return  # try again when it is back
        domain = ent.split(".", 1)[0]
        attrs = state.attributes
        unit = str(attrs.get("unit_of_measurement") or "W")
        if domain == "switch":
            target: float | None = None
            done = state.state == "on"
        else:
            top = float(attrs.get("max") or 0) or None
            peak = _f(self.conf, CONF_PV_PEAK_W) or self.pv_peak_w
            target = top if top is not None else 100.0 if unit == "%" else (peak / 1000 if unit == "kW" else peak)
            if self.pv_restore is not None:
                target = self.pv_restore  # back to what it was before our limit (also 0 %), not to the maximum
            if target is None:
                return
            try:
                done = abs(float(state.state) - target) < max(float(attrs.get("step") or 0), 1e-6)
            except ValueError:
                done = False
        sw = (self.pv_restore_for or {}).get("switch")  # the switch we turned on for our limit
        sw_state = self.hass.states.get(sw or "")
        sw_on = sw_state is not None and sw_state.state == "on"
        if not self.active and self._pv_release_n >= PV_RELEASE_TRIES:
            done, sw_on = True, False  # sent often enough: what it shows now is someone else's choice
        if done and not sw_on:  # the inverter shows it: only now is the limit given back
            self.pv_limited = False
            self.pv_restore = self.pv_restore_for = None
            self._pv_release_n = 0
            self.limiter = SolarLimiter()
            self._schedule_save()
            return
        if time.monotonic() - self._pv_release_t < 30 and not force:
            return  # sent a moment ago: wait for the inverter to show it before sending again
        try:
            if domain == "switch":
                await self.hass.services.async_call("switch", "turn_on", {"entity_id": ent})
            elif not done:
                await call_service(self.hass, domain, "set_value", {"entity_id": ent, "value": target}, blocking=False)
            if sw_on:
                await self.hass.services.async_call(sw.split(".", 1)[0], "turn_off", {"entity_id": sw})
        except Exception as err:  # noqa: BLE001 - try again next time
            _LOGGER.warning("Giving the solar inverter its power back failed: %s", err)
            return
        self._pv_release_t = time.monotonic()
        self._pv_release_n += 1

    def solar_limit_info(self) -> dict | None:
        """For the dashboard: is the inverter limited now, why, and to how much."""
        if not self.conf.get(CONF_PV_LIMIT_ENTITY) or not self.conf.get(CONF_PV_LIMIT_ON, True):
            return None
        lim = self.limiter
        return {"state": lim.state, "reason": lim.reason, "limit_w": round(lim.limit_w) if lim.limit_w is not None else None,
                "entity": self.conf.get(CONF_PV_LIMIT_ENTITY), "peak_w": round(_f(self.conf, CONF_PV_PEAK_W) or self.pv_peak_w)}

    def _surplus_state(self, now: float, load: FlexRuntime, grid_w: float) -> bool:
        """Live solar surplus (export plus what this load already uses), with a start/stop delay."""
        if not load.uses_sun:
            load.surplus_active = False
            return False
        threshold = float(load.conf.get(CONF_SURPLUS_W) or load.conf.get(CONF_RATED_POWER_W) or 0)
        own = (load.adapter.power_w() or (float(load.conf.get(CONF_RATED_POWER_W) or 0) if load.adapter.is_on() else 0.0))
        # a battery that discharges is not surplus: else a load would keep running on the battery behind a cloud
        # (charging is: the battery goes first, surplus loads get what it leaves)
        available = -grid_w + own + min(0.0, self._battery_w)
        shared = self._sun_avail.get(load.subentry_id) if self._sun_avail is not None else None
        if shared is not None:  # the order set: what those before it left
            # (the shared pool has a discharging battery taken off already)
            available = shared + (0.0 if load.subentry_id in self._sun_counted else own)
        delay = _f(load.conf, CONF_SURPLUS_DELAY_S)
        bridged = self._bridge_state(now, load, available, threshold, delay)
        if available >= threshold > 0:
            load.surplus_low_since = None
            load.surplus_since = load.surplus_since or now
            if now - load.surplus_since >= delay:
                load.surplus_active = True
        else:
            load.surplus_since = None
            if available < threshold * 0.5:
                load.surplus_low_since = load.surplus_low_since or now
                if now - load.surplus_low_since >= delay:
                    load.surplus_active = False
        return load.surplus_active or bridged

    def surplus_order(self) -> list[str]:
        """Who gets the solar surplus first: the order set, with a device not in it (added later) where it goes by
        default. The default is the behaviour without an order: cars with solar priority, the home battery, the other
        cars, then the devices that run on surplus."""
        default = [c.subentry_id for c in self.chargers.values() if c.conf.get(CONF_EV_SOLAR_PRIORITY)]
        default += [SURPLUS_BATTERY] if self.battery is not None else []
        default += [c.subentry_id for c in self.chargers.values() if not c.conf.get(CONF_EV_SOLAR_PRIORITY)]
        default += [x.subentry_id for x in self.loads.values() if x.uses_sun]
        saved = [k for k in self.conf.get(CONF_SURPLUS_ORDER) or [] if k in default]
        out = list(dict.fromkeys(saved))
        for i, key in enumerate(default):
            if key in out:
                continue
            before = next((k for k in reversed(default[:i]) if k in out), None)
            out.insert(out.index(before) + 1 if before is not None else 0, key)
        return out

    def _share_sun(self, now: float, grid_w: float, battery_w: float) -> dict[str, float] | None:
        """With an order set: the solar surplus handed out in that order. The pool is what goes to the grid plus what
        the sun-takers use now (a charging battery, a car on the sun, a device switched on by the surplus); each
        takes what it can use, the next one sees the rest. Without an order: None (each goes by the meter)."""
        if not self.conf.get(CONF_SURPLUS_ORDER):
            self._sun_counted = set()
            return None
        # a discharging battery is not sun: its export (a sale, a car it helps) is taken off, never handed out
        pool = -grid_w + battery_w
        counted: set[str] = set()
        for ch in self.chargers.values():
            # every car that takes the sun now and may go on (solar, or smart charging below its target): its own
            # use is in the pool once, and its claim below covers it, so it is not counted twice
            if self._charger_takes_sun(ch) and (ch.mode == EV_MODE_SOLAR or (ch.adapter.power_w() or 0.0) > CHARGING_W):
                pool += max(0.0, ch.adapter.power_w() or 0.0)
                counted.add(ch.subentry_id)
        for load in self.loads.values():
            if load.uses_sun and load.surplus_active and load.adapter.is_on() \
                    and self._load_takes_sun(load):
                pool += load.adapter.power_w() or self.load_power(load)
                counted.add(load.subentry_id)
        self._sun_counted = counted
        out: dict[str, float] = {}
        for key in self.surplus_order():
            out[key] = pool
            take = self._sun_claim(now, key, pool, battery_w)
            pool -= max(0.0, min(take, max(0.0, pool)))
        return out

    def _charger_takes_sun(self, ch: ChargerRuntime) -> bool:
        """This car may take solar surplus now: plugged in, not paused, on solar or smart, and not done (solar: full;
        smart: its goal or energy target reached), unless charging on was asked by hand."""
        if not ch.connected or ch.paused or ch.mode == EV_MODE_OFF:
            return False
        # past its target; below it, normal and fast charging go on with or without the sun: no surplus to share
        soc = ch.soc.soc
        past = self._sun_past_goal(ch) and (soc >= ch.goal_soc - 0.2 if soc is not None
                                            else 0 < ch.energy_target_kwh <= ch.session_kwh)
        if ch.mode not in (EV_MODE_SOLAR, EV_MODE_SMART) and not past:
            return False
        st = self.hass.states.get(ch.conf.get(CONF_CURRENT_ENTITY) or "")
        if st is None or st.state in ("unavailable", "unknown"):
            return False  # its current cannot be set now: what it would claim goes to the next one
        if ch.charge_on:
            return True
        if ch.car_stop.done:
            return False  # it stopped by itself: the next one gets the sun
        if past:
            return True
        if ch.mode == EV_MODE_SOLAR:
            return soc is None or soc < min(99.5, ch.hard_limit - 0.2)
        if soc is not None:
            return soc < ch.goal_soc - 0.2
        return not (ch.energy_target_kwh > 0 and ch.session_kwh >= ch.energy_target_kwh)

    def _load_takes_sun(self, load: FlexRuntime) -> bool:
        """This device can use solar surplus now: HomeEMS may steer it, it is available, and a thermal one is not
        at the temperature the surplus heats it to (or cools it to) already."""
        if not load.enabled or not load.adapter.available():
            return False
        settings = load.settings()
        temp = load.adapter.temperature() if settings is not None else None
        if settings is None or temp is None:
            return True
        goal = target_temperature(LEVEL_SURPLUS, settings)
        if goal is None:
            return True
        return temp > goal if load.kind == KIND_COOLING else temp < goal

    def _sun_claim(self, now: float, key: str, pool: float, battery_w: float) -> float:
        """What one sun-taker in the order would take from ``pool`` (W)."""
        if key == SURPLUS_BATTERY:
            return max(0.0, battery_w) + self._battery_sun_room(now, battery_w)
        ch = self.chargers.get(key)
        if ch is not None:
            if not self._charger_takes_sun(ch):
                return 0.0
            lim = ch.controller.limits
            per_amp_w = self._voltage() * ch.phases * self.charger_ratio(ch)
            charging = (ch.adapter.power_w() or 0.0) > CHARGING_W
            # a car that charges keeps its room; one that does not yet only claims when its minimum fits
            return lim.max_current_a * per_amp_w if charging or pool >= lim.min_current_a * per_amp_w else 0.0
        load = self.loads.get(key)
        if load is not None:
            if not self._load_takes_sun(load):
                return 0.0  # switched off for HomeEMS, unavailable or at its top temperature: the next one gets it
            threshold = float(load.conf.get(CONF_SURPLUS_W) or load.conf.get(CONF_RATED_POWER_W) or 0)
            if load.surplus_active:
                return load.adapter.power_w() or self.load_power(load) or threshold
            return threshold if threshold > 0 and pool >= threshold else 0.0
        return 0.0

    def _measured_surplus(self, now: float, battery_w: float | None, grid_w: float | None) -> float | None:
        """Solar surplus measured now: battery − grid (= solar − house), with no solar sensor needed. Smoothed over
        ~30 s: the battery and the meter report at different moments, so one sample may mix old and new."""
        if battery_w is None or grid_w is None:
            return None
        raw = battery_w - grid_w
        last = self._surplus_est
        if last is None or now - last[0] > 120:
            self._surplus_est = (now, raw)
        else:
            dt = max(0.0, now - last[0])
            self._surplus_est = (now, last[1] + (raw - last[1]) * dt / (dt + 30.0))
        return self._surplus_est[1]

    def _bridge_state(self, now: float, load: FlexRuntime, surplus_w: float, power_w: float, delay: float) -> bool:
        """The sun gives a little too little for this load: may the full battery make up the difference?"""
        help_w = _f(load.conf, CONF_BRIDGE_W)
        bat = self.battery
        if help_w <= 0 or bat is None or not self.active or bat.mode not in ("auto", "zero_grid"):
            load.bridge.state, load.bridge.help_w = "idle", 0.0
            return False
        r = bat.adapter.reading()
        cap = r.capacity_kwh or _f(bat.conf, CONF_CAPACITY_KWH)
        return load.bridge.step(BridgeInputs(now, r.soc, r.max_soc, cap or 0.0, surplus_w, power_w, help_w,
                                             self._rest_surplus_kwh(now), delay))

    def _rest_surplus_kwh(self, now: float) -> float:
        """The solar surplus the plan still expects today (after the house and the planned loads)."""
        if self.plan is None:
            return 0.0
        end = dt_util.start_of_local_day(dt_util.as_local(dt_util.utc_from_timestamp(now)) + timedelta(days=1)).timestamp()
        out = 0.0
        for s in self.plan.slots:
            a, b = max(now, s.start), min(end, s.end)
            if b > a:
                out += max(0.0, s.solar_w - s.load_w - s.fixed_load_w) * (b - a) / 3_600_000
        return out

    @staticmethod
    def _load_period(now: float, load: FlexRuntime) -> None:
        """Start a new daily period at the "ready by" time (the running time counts again from zero)."""
        if load.period_end is None or now >= load.period_end:
            if load.period_end is not None:
                load.run_today_s = 0.0
            load.period_end = next_occurrence(
                _parse_time(load.conf.get(CONF_READY_BY), "07:00:00"), dt_util.as_local(dt_util.utc_from_timestamp(now))
            ).timestamp()

    async def _control_load(self, now: float, dt: float, load: FlexRuntime, grid_w: float) -> None:
        self._load_period(now, load)
        on = load.adapter.is_on()
        if on and dt > 0:
            load.run_today_s += dt
        pw = load.adapter.power_w()
        load.power.observe(pw if on and pw and pw > 30 else None, 1.0, dt, settle_s=120)
        level = load.planned_level(now)
        sun = self._surplus_state(now, load, grid_w)
        if load.sun_only or load.held is not None:
            await self.sun_only.control(now, load, sun)
            return
        if load.thermal and not load.daily and sun and load.conf.get(CONF_SURPLUS_TEMP) is not None and level != LEVEL_ON:
            level = LEVEL_SURPLUS  # its own setpoint on the surplus, also over a boost planned for a cheap price
        elif (sun or self._negative_for(load, grid_w)) and level not in RUN_LEVELS:
            level = LEVEL_BOOST if load.thermal and not load.daily else LEVEL_SURPLUS
        if load.daily and load.run_today_s >= load.daily_hours * 3600 and level == LEVEL_ON:
            level = LEVEL_OFF  # done for today
        load.level = level
        settings = load.settings()
        if not load.adapter.is_switch:
            await self._control_thermostat(now, load, settings)
            return
        if on is not None and on != load.sw.on:
            load.sw.on, load.sw.changed_t = on, now  # follow manual / device changes
        target = target_temperature(level, settings) if settings and not load.daily else None
        load.target = target
        want, reason = switch_decision(
            load.kind, load.sw, SwitchInputs(now, level, load.adapter.temperature(), target),
            _f(load.conf, CONF_MIN_ON_MIN) * 60, _f(load.conf, CONF_MIN_OFF_MIN) * 60, settings)
        load.reason = reason
        if not (self.active and load.enabled) or on is None or want == on:
            return
        if want and not self._load_fits(now, load):
            load.reason = "no_room"  # the connection has no room for it now (others started, a load came)
            return
        try:
            await load.adapter.async_switch(want)
        except HvacModeUnsupported as err:
            load.reason = "hvac_mode_unsupported"
            self._log_failure(f"hvac:{load.subentry_id}", f"Not switching {load.name} on: {err}")
            return
        load.sw.on, load.sw.changed_t = want, now
        load.ours = want
        if want:
            load.on_t = now  # it counts as pending in the budget until its power shows

    async def _control_thermostat(self, now: float, load: FlexRuntime, settings: ThermalSettings | None) -> None:
        if settings is None:
            load.reason, load.target = "no_comfort_temperature", None
            return
        # what the device will really get: on its step and within the set minimum and maximum after the rounding
        target = load.adapter.setpoint_for(target_temperature(load.level, settings), settings.min_temp, settings.max_temp)
        load.target, load.reason = target, load.level
        if not (self.active and load.enabled):
            if not load.restored and now - load.give_back_t >= 60:
                await self._give_back(load)  # it was out when HomeEMS let go: its setpoint is given back now
            return
        if not load.adapter.available():
            return
        current = load.adapter.device_setpoint()
        if current is not None and abs(current - target) < 0.05:
            if not load.restored:
                load.written_target = target  # still ours; one that only happens to match was never taken over
            return
        if not load.restored and load.written_target is not None and current is not None \
                and abs(current - load.written_target) >= 0.05 and load.last_write_t \
                and now - load.last_write_t > THERMO_CONFIRM_S:
            # changed by hand (or by the device) since HomeEMS wrote it: that is the new setpoint to give back later
            load.before_target = current
        cooling = load.kind == KIND_COOLING
        raises = current is not None and (target < current if cooling else target > current)
        if raises and not load.adapter.is_on() and not self._load_fits(now, load):
            load.reason = "no_room"  # the higher setpoint would start it: its power must fit on the connection first
            return
        interval = _f(load.conf, CONF_SETPOINT_INTERVAL_MIN) * 60
        if load.last_write_t and now - load.last_write_t < interval and load.written_target is not None:
            load.reason = "waiting_interval"
            return
        if load.write_failed_t and now - load.write_failed_t < max(interval, 60.0):
            return  # refused a moment ago: not again every second
        if load.restored:
            load.before_target = current  # the device's own setpoint, to give back when HomeEMS lets go
        try:
            await load.adapter.async_set_temperature(target, settings.min_temp, settings.max_temp)
        except Exception as err:  # noqa: BLE001 - refused (a mode without a setpoint, ...): the next try waits
            _LOGGER.warning("Could not set the temperature of %s to %s: %s", load.name, target, err)
            load.write_failed_t = now
            return
        load.write_failed_t = 0.0
        load.last_write_t, load.written_target, load.restored = now, target, False
        if raises:
            load.on_t = now  # it may start now: pending in the budget until its power shows

    async def _restore_thermostats(self) -> None:
        """Hand the thermostats back when HomeEMS stops controlling: only those HomeEMS changed, to the setpoint
        they had before (else comfort), and not one that was changed by hand since HomeEMS wrote it."""
        for load in self.loads.values():
            if load.held is not None:
                await self.sun_only.release(load)
            if load.adapter.is_switch or load.restored:
                continue
            await self._give_back(load)

    async def _give_back(self, load: FlexRuntime) -> None:
        settings = load.settings()
        load.give_back_t = time.time()
        current = load.adapter.device_setpoint()
        manual = (load.written_target is not None and current is not None
                  and abs(current - load.written_target) >= 0.05)
        if settings is not None and not manual:
            if not load.adapter.available():
                return  # tried again when it is back
            back = load.before_target if load.before_target is not None else target_temperature(LEVEL_NORMAL, settings)
            try:
                if load.before_target is not None:
                    await load.adapter.async_set_temperature(back)  # as found, also outside the limits set here
                else:
                    await load.adapter.async_set_temperature(back, settings.min_temp, settings.max_temp)
            except Exception:  # noqa: BLE001
                _LOGGER.warning("Could not restore the setpoint of %s", load.name)
                return
        load.restored, load.written_target, load.before_target = True, None, None

    async def async_schedule(
        self, subentry_id: str, finish_by: datetime | None = None, earliest: datetime | None = None,
        duration_min: float | None = None, energy_kwh: float | None = None,
    ) -> Job:
        app = self.appliances[subentry_id]
        if not replaceable(app.job, app.tracker):
            return app.job  # a cycle that runs (or was just started) keeps its job and tracker: no new plan for it
        job = self._new_job(app, finish_by, earliest, duration_min, energy_kwh)
        await self.async_plan()
        self._notify()
        return job

    def _new_job(
        self, app: ApplianceRuntime, finish_by: datetime | None = None, earliest: datetime | None = None,
        duration_min: float | None = None, energy_kwh: float | None = None,
    ) -> Job:
        """A run to plan, by default ready at the appliance's own time; the next plan gives it its start."""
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
        self._schedule_save()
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
        solar_raw = self.solar_w()
        solar_w = solar_raw or 0.0
        # the ledger (savings) keeps the control's values; the measured past follows the meters chosen for the house
        ctl_grid, ctl_bat = grid_w, battery_w
        house_meter = self.house_meters()
        if house_meter != METER_COMBINED:
            g, b, so = (self.meter_value(k, house_meter, now) for k in ("grid", "battery", "solar"))
            grid_w = grid_w if g is None else g
            battery_w = battery_w if b is None else b
            solar_w = solar_w if so is None else max(0.0, so)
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
        local = dt_util.as_local(dt_util.utc_from_timestamp(now))
        day = local.date().isoformat()
        gap, self._ledger_gap = min(self._ledger_gap, 7 * 86400.0), 0.0
        stored, self._stored_change = self._stored_change, 0.0
        # the energy of the day as each device is set to count it: its power (slow or fast meter) or its own counter
        src = self.battery_energy_source()
        self.ledger.use_counters = src == ENERGY_COUNTER
        led_bat = ctl_bat
        if src in (ENERGY_POWER, ENERGY_FAST):
            b = self.meter_value("battery", METER_ACCURATE if src == ENERGY_POWER else METER_FAST, now)
            led_bat = ctl_bat if b is None else b
        self.ledger.add(day, dt, ctl_grid, led_bat,
                        solar_raw, self.import_price, self.export_price,
                        self.export_price_nonet, self._ledger_devices(dict(devices), dt),
                        curtailed=self.active and self.pv_limited, hour=local.hour, gap_s=gap, stored=stored)
        if src == ENERGY_COUNTER:
            self._book_battery_counters(day, local.hour, dt)
        else:
            self._bat_counters_prev = None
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
        expected = self.consumption.base_power_at(h["s"] + 450) if self.consumption.days else None
        sun_fc = None
        if self._solar_raw is not None and self._solar_raw.available and self.conf.get(CONF_SOLAR_POWER) and not h.get("cut"):
            sun_fc = self._solar_raw.mean_power(h["s"], h["s"] + 900)
            day = dt_util.as_local(dt_util.utc_from_timestamp(h["s"])).date().isoformat()
            self.solar_learner.observe(day, h["s"], sun_fc, solar, t / 3600 if t < 900 else 0.25)
        if self.conf.get(CONF_SOLAR_POWER):
            day = dt_util.as_local(dt_util.utc_from_timestamp(h["s"])).date().isoformat()
            hours = min(t, 900) / 3600
            self.solar_sources.measured(day, solar * hours / 1000, hours, bool(h.get("cut")))
        self.history.append({
            "s": h["s"], "e": h["s"] + 900, "ip": h["ip"], "ep": h["ep"], "grid": round(grid), "bat": round(bat),
            "solar": round(solar), "loads": loads, "house": round(max(0.0, grid + solar - bat + given - sum(loads.values()))),
            **({"giv": round(given)} if given >= 1 else {}),
            "soc": round(soc, 1) if soc is not None else None,
            # per charger with a car plugged in: the car's state of charge at the end of the quarter (for the session chart)
            "evsoc": {sid: round(ch.soc.soc, 1) for sid, ch in self.chargers.items() if ch.connected and ch.soc.soc is not None} or None,
            "fc": round(expected) if expected is not None else None, "fc_meas": round(fc_meas),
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
        self.consumption.observe(h["s"], h["s"] + 900, fc_meas)

    # ------------------------------------------------------------- price forecast
    def _local_hour(self):
        tz = dt_util.get_time_zone(self.hass.config.time_zone) or dt_util.DEFAULT_TIME_ZONE

        def local(ts: float) -> tuple[int, int]:
            d = datetime.fromtimestamp(ts, tz)
            return d.weekday(), d.hour

        return local

    def _predict_prices(self, now: float, solar: SolarForecast | None) -> None:
        """Learn from the known prices; then extend the tariff with the predicted price up to the set hours ahead
        (only a price list tariff: the current-price type has its own profile, fixed prices need none)."""
        t = self.tariff
        if not isinstance(t, DynamicTariff) or tariff_type(self.conf) == TARIFF_CURRENT:
            return
        series = {"imp": t.import_blocks, "mkt": t.market_blocks, "exp": t.export_blocks}
        for key, blocks in series.items():
            if blocks:
                self.price_fc[key].learn(blocks, now)
        hours = _f(self.conf, CONF_PRICE_PREDICT_H)
        known = t.horizon_end(now)
        end = now + hours * 3600
        if hours <= 0 or end <= known + 3600:
            return
        # the panels' own production per hour (kept in the day ledger): what the sun did to the price
        tz = dt_util.get_time_zone(self.hass.config.time_zone) or dt_util.DEFAULT_TIME_ZONE
        imp = self.price_fc["imp"]
        for day, h in list(self.ledger.hours.items())[-45:]:
            try:
                d0 = datetime.fromisoformat(day).replace(tzinfo=tz)
            except ValueError:
                continue
            seen = h.get("t") or []
            for hr, kwh in enumerate(h.get("sol") or []):
                at = int((d0 + timedelta(hours=hr)).timestamp())
                # an hour that is not over, or mostly not measured, would tell the price followed a dark hour
                whole = at + 3600 <= now and (hr >= len(seen) or seen[hr] >= 1800)
                imp.observe_sun(at, kwh if whole else None)

        def sun_kwh(a: float, b: float) -> float | None:
            if solar is None or not solar.available or all(v is None for v in solar.per_source(a, b)):
                return None
            return solar.energy_kwh(a, b)

        local = self._local_hour()
        fc = imp.predict(known, end, now, local, sun_kwh if self.ledger.hours else None)
        if not fc:
            return
        t.import_blocks = sorted(t.import_blocks + fc)
        for key, attr in (("mkt", "market_blocks"), ("exp", "export_blocks")):
            blocks = getattr(t, attr)
            if blocks:  # a series of its own: its own forecast (or none, then the export rule)
                more = self.price_fc[key].predict(known, end, now, local)
                setattr(t, attr, sorted(blocks + more))
        t.forecast_from = known
        t.forecast_margin = imp.margin()

    async def _seed_price_history(self) -> None:
        """The weeks before HomeEMS kept the prices itself: the price sensor's own history in the recorder, put on
        the scale of the price list by the hours both know (a sensor may show the price in cents, or with taxes)."""
        fc = self.price_fc["imp"]
        if fc.days() >= 28:
            return
        await self._seed_own_price_stats(fc)
        if fc.days() >= 28:
            return
        pts = await price_hours(self.hass, self.conf.get(CONF_PRICE_ENTITY), 35)
        both = [(pts[h], fc.hours[h]) for h in pts if h in fc.hours]
        if len(both) < 8:
            return
        n = len(both)
        mx, my = sum(x for x, _ in both) / n, sum(y for _, y in both) / n
        sxx = sum((x - mx) ** 2 for x, _ in both)
        syy = sum((y - my) ** 2 for _, y in both)
        if sxx <= 0 or syy <= 0:
            return
        sxy = sum((x - mx) * (y - my) for x, y in both)
        if sxy / math.sqrt(sxx * syy) < 0.9:
            return  # the sensor is not the same price as the list: better nothing than a wrong history
        a = sxy / sxx
        b = my - a * mx
        fc.seed({h: a * v + b for h, v in pts.items()}, time.time())

    async def _seed_own_price_stats(self, fc: PriceForecaster) -> None:
        """HomeEMS's own import price sensor keeps hourly mean statistics in the recorder: the price as HomeEMS used
        it, on the same scale as the price list. Those hours fill the forecaster right away (after an update or a
        restore without stored prices) instead of waiting days for it to learn them live."""
        from homeassistant.helpers import entity_registry as er
        entity = er.async_get(self.hass).async_get_entity_id("sensor", DOMAIN, f"{self.entry.entry_id}_import_price")
        if not entity:
            return
        end = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
        stats = await hourly_means(self.hass, [entity], end - timedelta(days=35), end)
        pts = {int(h): float(v) for h, v in (stats.get(entity) or {}).items() if v is not None and math.isfinite(v)}
        if pts:
            # a wrong reading far outside the rest is left out, whatever the currency (0.25 euro, 90 forint)
            size = sorted(abs(v) for v in pts.values())[len(pts) // 2]
            pts = {h: v for h, v in pts.items() if size <= 0 or abs(v) <= 30 * size}
        if pts:
            fc.seed(pts, time.time())

    def price_forecast_info(self) -> dict | None:
        t = self.tariff
        if not isinstance(t, DynamicTariff) or tariff_type(self.conf) == TARIFF_CURRENT or _f(self.conf, CONF_PRICE_PREDICT_H) <= 0:
            return None
        info = self.price_fc["imp"].info()
        info["from"] = t.forecast_from
        info["hours"] = _f(self.conf, CONF_PRICE_PREDICT_H)
        return info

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
            await self._seed_battery_fits(tz_now)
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
                if bc.get(CONF_BATTERY_POWER):
                    # signed sensor, + = charge (charging is not house load); inverted: + = discharge
                    (add if bc.get(CONF_BATTERY_POWER_INVERT) else sub).append(bc[CONF_BATTERY_POWER])
                else:
                    if bc.get(CONF_CHARGE_POWER):
                        sub.append(bc[CONF_CHARGE_POWER])
                    if bc.get(CONF_DISCHARGE_POWER):
                        add.append(bc[CONF_DISCHARGE_POWER])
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
            self._dev_counters[sid] = kwh
            if prev is None or dt <= 0:
                out[sid] = 0.0  # the first reading: the baseline
                continue
            delta = kwh - prev
            out[sid] = delta * 3_600_000 / dt if 0 <= delta < 5 else 0.0  # a reset or a jump: nothing this step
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
        bat = self.battery
        if bat is None or self._has_plug(bat) or self.battery_energy_source() != ENERGY_COUNTER:
            return
        c, d = bat.conf.get(CONF_BAT_CHARGE_ENERGY), bat.conf.get(CONF_BAT_DISCHARGE_ENERGY)
        if not c or not d:
            return
        now = dt_util.now()
        start = dt_util.start_of_local_day(now) - timedelta(days=days)
        stats = await hourly_energy(self.hass, [c, d], start, now)
        if not stats.get(c) and not stats.get(d):
            return
        tz = now.tzinfo
        per: dict[str, tuple[dict[int, float], dict[int, float]]] = {}
        for ent, i in ((c, 0), (d, 1)):
            for ts, kwh in (stats.get(ent) or {}).items():
                t = datetime.fromtimestamp(ts, tz)
                hours = per.setdefault(t.date().isoformat(), ({}, {}))[i]
                hours[t.hour] = hours.get(t.hour, 0.0) + kwh  # the hour that comes twice when the clock goes back
        for day, (kin, kout) in per.items():
            # an hour one counter has and the other not (the statistics of the other came late): not known yet
            both = set(kin) & set(kout)
            self.ledger.set_counter_hours(day, {h: kin[h] for h in both}, {h: kout[h] for h in both})
        self._counter_hour = now.hour

    async def _battery_counter_stats(self, tz_now: datetime, days: int = 30) -> None:
        """Daily: energy charged and discharged by the battery's own counters over the last days, and the round
        trip that follows (discharged against charged, corrected for the change of the state of charge)."""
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
        e_in, e_out = sum(hours_in.values()), sum(hours_out.values())
        out = {"days": round((end - start).total_seconds() / 86400, 1), "in_kwh": round(e_in, 2), "out_kwh": round(e_out, 2)}
        soc_id = bat.conf.get(CONF_SOC_ENTITY)
        cap = bat.adapter.reading().capacity_kwh or _f(bat.conf, CONF_CAPACITY_KWH)
        soc = ((await state_series(self.hass, [soc_id], start, end)).get(soc_id) or []) if soc_id else []
        vals = [v for _t, v in soc if v is not None]
        if e_in >= 5 and e_out > 0 and len(vals) >= 2 and cap:
            stored = (vals[-1] - vals[0]) / 100 * cap  # still in the battery at the end, compared with the start
            if e_in - stored > 0:
                out["roundtrip"] = round(min(1.0, e_out / (e_in - stored)), 4)
                out["stored_kwh"] = round(stored, 2)
        bat.counter_stats = out

    async def _seed_battery_fits(self, tz_now: datetime) -> None:
        """Once: learn the power-dependent efficiency from the battery's recorded history."""
        bat = self.battery
        if bat is None or bat.energy.charge_fit.runs or bat.energy.discharge_fit.runs or self._fits_seeded:
            return
        self._fits_seeded = True
        bc = bat.conf
        soc_id = bc.get(CONF_SOC_ENTITY)
        signed, ch_id, dis_id = bc.get(CONF_BATTERY_POWER), bc.get(CONF_CHARGE_POWER), bc.get(CONF_DISCHARGE_POWER)
        ids = [x for x in (soc_id, signed or ch_id, None if signed else dis_id) if x]
        if not soc_id or len(ids) < 2:
            return
        days = max(1, int(_f(self.conf, CONF_HISTORY_DAYS)))
        start = tz_now - timedelta(days=days)
        if bat.energy.reset_at:  # wiped: only what came after counts
            start = max(start, datetime.fromtimestamp(bat.energy.reset_at, tz_now.tzinfo))
        if start >= tz_now - timedelta(hours=1):
            return
        soc = (await state_series(self.hass, [soc_id], start, tz_now)).get(soc_id) or []
        data = await state_series(self.hass, ids[1:], start, tz_now, "power")
        if signed:
            sign = -1.0 if bc.get(CONF_BATTERY_POWER_INVERT) else 1.0
            power = [(t, None if v is None else sign * v) for t, v in data.get(signed) or []]
        elif dis_id:
            power = [(t, None if c is None and d is None else (c or 0.0) - (d or 0.0))
                     for t, (c, d) in hold_merge(data.get(ch_id) or [], data.get(dis_id) or [])]
        else:
            power = data.get(ch_id) or []
        if not soc or not power:
            return
        seeded = await self.hass.async_add_executor_job(fits_from_history, soc, power)
        bat.energy.charge_fit, bat.energy.discharge_fit = seeded.charge_fit, seeded.discharge_fit
        _LOGGER.debug("Battery efficiency from history: %s charge and %s discharge runs",
                      seeded.charge_fit.runs, seeded.discharge_fit.runs)
        self._schedule_save()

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

    # ------------------------------------------------------------- planning
    def _battery_spec(self) -> BatterySpec | None:
        bat = self.battery
        if bat is None:
            return None
        r = bat.adapter.reading()
        if (r.soc is None or not r.capacity_kwh) and self._bat_good is not None \
                and time.time() - self._bat_good[0] < BAT_PLAN_SOC_KEEP_S:
            r = self._bat_good[1]  # a moment without data: plan with the last good reading, not without battery
        if r.soc is None or not r.capacity_kwh:
            return None
        if self.fleet is not None:
            full = self.fleet.nominal()
            r = replace(r, max_charge_w=full.max_charge_w, max_discharge_w=full.max_discharge_w)
        cc, dc = self.battery_eff_curves()
        return BatterySpec(
            capacity_kwh=r.capacity_kwh, soc=r.soc, min_soc=r.min_soc, max_soc=r.max_soc,
            max_charge_w=r.max_charge_w, max_discharge_w=r.max_discharge_w,
            charge_efficiency=cc, discharge_efficiency=dc,
            allow_grid_charge=bool(bat.conf.get(CONF_ALLOW_GRID_CHARGE, True)),
            allow_export=bat.trading,
            trade_min_margin=bat.trade_margin,
            trade_reserve_soc=self.trade_buffer(time.time())[0],
            sold_since_charge=bat.sold,
            trade_max_export_w=_f(bat.conf, CONF_TRADE_MAX_EXPORT_W),
            wear_cost=self.battery_wear()[0],
            # the same check the control makes before discharging: the plan shows no discharge it would not do
            gate_energy_kwh=bat.ledger.energy_kwh, gate_cost=bat.ledger.cost,
            care_min_soc=_f(bat.conf, CONF_CARE_MIN_SOC) if bat.conf.get(CONF_CARE_MODE) else None,
            care_max_soc=_f(bat.conf, CONF_CARE_MAX_SOC),
            gate_roundtrip=self.battery_roundtrip() if self.conf.get(CONF_ECONOMIC_GATE) and not self.extras.co2_steers else None,
            terminal_factor=_f(self.conf, CONF_TERMINAL_FACTOR),
        )

    def charger_deadline(self, ch: ChargerRuntime, now: float, local_now: datetime | None = None) -> float | None:
        """When the car must be charged. Following the calendar: the next event (less the time to leave before it);
        without one, and with the fixed target: the departure set (the next departure time, the day after it, a
        date, or none)."""
        at = ch.trip.get("at") if ch.trip and ch.follows_calendar else None
        ch.trip_applies = at is not None and at > now
        return at if ch.trip_applies else self._set_deadline(ch, now, local_now)

    def _set_deadline(self, ch: ChargerRuntime, now: float, local_now: datetime | None = None) -> float | None:
        if ch.departure_day == DEPARTURE_NONE:
            return None
        local_now = local_now or dt_util.as_local(dt_util.utc_from_timestamp(now))  # the moment asked about
        nxt = next_occurrence(ch.departure, local_now).timestamp()
        if ch.departure_day == DEPARTURE_DATE:
            if ch.departure_at is None:  # chosen without a date: two days after the next departure time
                ch.departure_at = next_occurrence(ch.departure, local_now, days_later=2).timestamp()
            if ch.departure_at > now:
                return ch.departure_at
            ch.departure_day, ch.departure_at = DEPARTURE_NEXT, None  # that departure has passed
            return nxt
        if ch.departure_day == DEPARTURE_DAY_LATER:
            if ch.departure_at is None:
                ch.departure_at = next_occurrence(ch.departure, local_now, days_later=1).timestamp()
            if ch.departure_at > now:
                return ch.departure_at
            ch.departure_day, ch.departure_at = DEPARTURE_NEXT, None  # that departure has passed
        return nxt

    def _ev_inputs(self, now: float) -> list[EVInput]:
        out = []
        local_now = dt_util.now()
        for ch in self.chargers.values():
            if not ch.connected or ch.mode == EV_MODE_OFF or ch.paused:
                continue  # paused by hand: nothing to plan until it is resumed
            if self.identifying_car(ch, now):
                continue  # which car is not known yet: planned once its tag tells (the car set asks a new plan)
            lim = ch.controller.limits
            v = self._voltage() * self.charger_ratio(ch)
            phases = ch.phases
            min_w, max_w = lim.min_current_a * v * phases, lim.max_current_a * v * phases
            if ch.phase_switch is not None and ch.phase_auto:
                # from the least on one phase to the most on all of them
                v, phases = self._voltage(), 1
                full = ch.full_ratio.value if self.self_tuning and ch.full_ratio.seconds >= CHARGER_RATIO_MIN_S else None
                min_w = lim.min_current_a * v
                max_w = max(lim.max_current_a * v, lim.max_current_a * v * ch.phase_switch.many * (full or 1.0))
            needed = ch.energy_needed_kwh()
            solar_only = ch.mode in (EV_MODE_SOLAR,)
            if ch.mode in (EV_MODE_NORMAL, EV_MODE_FAST):
                deadline = now + needed / max(0.1, max_w / 1000) * 3600 * 1.05 + 900
            elif ch.mode == EV_MODE_SMART:
                deadline = self.charger_deadline(ch, now, local_now)
                # the departure passed and the car is still here, not yet at its target: no waiting for tomorrow's
                # cheap hours, it charges on now
                if ch.last_deadline is not None and now >= ch.last_deadline and needed > 0.1:
                    ch.overdue = True
                if ch.overdue and needed <= 0.1:
                    ch.overdue = False
                ch.last_deadline = deadline
                if ch.overdue:
                    deadline = now + needed / max(0.1, max_w / 1000) * 3600 * 1.05 + 900
                    ch.last_deadline = None
            else:
                deadline = None
            if ch.mode == EV_MODE_SOLAR:
                needed = max(0.0 if ch.hard_limit < 100 else needed, (ch.hard_limit - (ch.soc.soc or 0)) / 100 * ch.soc.capacity_kwh)
            goal = ch.mode == EV_MODE_SMART and deadline is not None
            if needed <= 0.1 and ch.soc.soc is not None and ch.soc.capacity_kwh > 0 and self._sun_past_goal(ch):
                # at its target: what the sun may still add
                eff = max(0.5, min(1.0, _f(ch.car_conf, CONF_EV_EFFICIENCY)))
                needed = max(0.0, (ch.hard_limit - ch.soc.soc) / 100 * ch.soc.capacity_kwh / eff)
                solar_only, deadline, goal = True, None, False
            out.append(EVInput(
                ch.subentry_id, EVPlanRequest(
                    needed, deadline, min_w, max_w, solar_only, price_cap=ch.price_cap if ch.price_cap > 0 else None,
                    # what the charger can really be given: whole current steps, and a pause costs its start delay:
                    # by the sun the waiting time set; a planned start is switched on early by what a start takes
                    # (only what is beyond that early start is lost), then it goes up to its power
                    volts=v, phases=phases, current_step_a=lim.current_step_a,
                    start_delay_s=(ch.controller.config.start_delay_s if solar_only else max(
                        0.0, (ch.start_lag_s if ch.start_lag_s is not None else START_LAG_DEFAULT_S) - self._start_lead_s(ch)))
                    + ch.controller.config.response_s,
                    charging=ch.current_a > 0),
                protected=not self.battery_may_charge_car(ch),
                solar_priority=self._sun_before_battery(ch.subentry_id),
                grid_priority=self._grid_before_battery(ch.subentry_id),
                goal=goal,
                takes_kwh=ch.car_takes_kwh(needed),
                v2x=ch.v2x.spec() if ch.v2x is not None else None,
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

    def _load_fits(self, now: float, load: FlexRuntime) -> bool:
        """Switching this load on stays within the connection: its power on the fullest phase (its phase is not
        known), with what others were sent and do not show yet. Unknown phases leave no room to prove."""
        phase_i = self._phase_i
        if not phase_i or self.grid_w is None:
            return False
        need_a = max(0.0, self.load_power(load)) / self._voltage()
        pending = self._pending_a(now, len(phase_i), exclude=load)
        room = min(h - p for h, p in zip(self.grid.headroom_a(phase_i), pending))
        return need_a <= room and need_a <= self.grid.import_room_w(self.grid_w) / self._voltage() - max(pending)

    def load_power(self, load: FlexRuntime) -> float:
        """Power while running: learned from the measurement, else the rated power."""
        learned = load.power.get() if self.self_tuning else None
        return learned if learned is not None else _f(load.conf, CONF_RATED_POWER_W)

    def sensor_checks(self) -> list[dict]:
        """What the sensor checks found: per check its sensor, and ``state`` None (not judged yet), ``ok`` or a
        problem code, with details (the ratio seen, the delay)."""
        out: list[dict] = []
        bat = self.battery
        if bat is not None:
            r = bat.adapter.reading()
            b_code, b_det = bat.sign_check.verdict(r.capacity_kwh)
            g_code, g_det = self.grid_check.verdict()
            if b_code == "battery_sign" and g_code == "grid_sign":
                g_code, g_det = None, {}  # the battery's own sign explains it
            s_code, s_det = bat.sp_check.verdict()
            out += [
                {"check": "grid", "name": None, "entity": self.conf.get(CONF_GRID_POWER), "state": g_code, **g_det},
                {"check": "battery_power", "name": bat.name, "entity": bat.conf.get(CONF_BATTERY_POWER), "state": b_code, **b_det},
                {"check": "setpoint", "name": bat.name, "entity": bat.conf.get(CONF_SETPOINT_ENTITY), "state": s_code, **s_det},
            ]
        hs = self.battery_health() if bat is not None else None
        if hs is not None:
            out.append({"check": "health", "name": bat.name, "entity": None,
                        "state": "battery_health" if hs["warn"] else "ok" if len(hs["points"]) >= 14 else None,
                        "ratio": round(hs["health"] * 100) if hs["health"] else None, "start": hs["start_kwh"],
                        "now": hs["now_kwh"]})
        for ch in self.chargers.values():
            c_code, c_det = ch.check.verdict()
            out.append({"check": "charger", "name": ch.name, "entity": ch.conf.get(CONF_CHARGER_POWER), "state": c_code, **c_det})
        return out

    def _track_health(self, now: float) -> None:
        """A point a day for the battery's health, from the energy per percent learned with the meter in use."""
        bat = self.battery
        if bat is None:
            return
        e = bat.energy
        if e.charge_runs < 3 or e.discharge_runs < 3:
            return
        src = "plug" if self._has_plug(bat) else "counter" if all(v is not None for v in self._battery_counters(bat)) else "power"
        if bat.health.add(now, e.charge_kwh_per_pct, e.discharge_kwh_per_pct, src, e.charge_runs + e.discharge_runs):
            self._schedule_save()

    def battery_health(self) -> dict | None:
        bat = self.battery
        if bat is None:
            return None
        return bat.health.summary(bat.adapter.reading().capacity_kwh or _f(bat.conf, CONF_CAPACITY_KWH) or None)

    def _update_issues(self) -> None:
        """Turn what the sensor checks found into repair notices in Home Assistant; gone once it is right."""
        from homeassistant.helpers import issue_registry as ir

        now_ids: set[str] = set()
        for c in self.sensor_checks():
            code = c["state"]
            if not code or code == "ok":
                continue
            iid = f"{self.entry.entry_id}_{code}_{c['entity'] or c['check']}".replace(".", "_")
            now_ids.add(iid)
            if iid in self._issues:
                continue
            ph = {"entity": c["entity"] or "-", "name": c["name"] or "-", "ratio": str(c.get("ratio", "-")),
                  "delay": str(c.get("delay_s", "-")), "start": str(c.get("start", "-")), "now": str(c.get("now", "-"))}
            ir.async_create_issue(
                self.hass, DOMAIN, iid, is_fixable=False, translation_key=f"check_{code}", translation_placeholders=ph,
                severity=ir.IssueSeverity.ERROR if code == "setpoint_sign" else ir.IssueSeverity.WARNING)
            _LOGGER.warning("Sensor check: %s (%s)", code, c["entity"])
        for iid in self._issues - now_ids:
            ir.async_delete_issue(self.hass, DOMAIN, iid)
        self._issues = now_ids

    # ------------------------------------------------------------- net metering and reports
    def net_metering_info(self) -> dict | None:
        """Whether net metering applies, until when, and what export earns without it now."""
        nm = getattr(self.tariff, "net_metering", None)
        if nm is None or not nm.enabled:
            return None
        end = dt_util.as_local(dt_util.utc_from_timestamp(nm.end_ts)).date() if nm.end_ts else None
        days = (end - dt_util.now().date()).days if end else None
        return {"end": end.isoformat() if end else None, "days": days, "active": nm.active(time.time()),
                "export_after": self.export_price_nonet, "export_cost": _f(self.conf, CONF_EXPORT_COST),
                "by_law": not self.conf.get(CONF_NET_METERING_END) and end is not None}

    def _battery_sun_room(self, now: float, battery_w: float) -> float:
        """What the home battery could still take from the sun on top of what it takes now (W).

        A car without solar priority only gets the surplus beyond this: otherwise the battery, which follows the
        grid meter, would give way to the car and stay empty. Nothing while the battery may not charge now."""
        bat = self.battery
        if bat is None or not self.active or bat.mode == "off":
            return 0.0
        r = bat.adapter.reading()
        d = bat.decision
        if r.soc is None or r.soc >= r.max_soc - 1 or d is None or d.kind == "off":
            return 0.0
        max_ch = d.max_charge_w if d.max_charge_w is not None else (r.max_charge_w or 0.0)
        room = max(0.0, max_ch - max(0.0, battery_w))
        # kept only while the battery shows it takes the sun: one that stays at (nearly) 0 W while offered room (it
        # refuses, lags far behind or is full in its own way) gives the room back after a confirmation window
        if room > 100 and battery_w < 50:
            if self._sun_idle_t is None:
                self._sun_idle_t = now
            if now - self._sun_idle_t >= BAT_SUN_CONFIRM_S:
                self.sun_room_released = True
                return 0.0
        else:
            self._sun_idle_t = None
        self.sun_room_released = False
        return room

    def _prepare_solar(self, solar: SolarForecast, now: float) -> SolarForecast:
        """Leave out a source that forecasts nothing, and correct the forecast by what the panels did."""
        from homeassistant.helpers import issue_registry as ir

        start = dt_util.start_of_local_day().timestamp()
        self._track_sources(solar)  # before one is left out: that one is compared too
        dropped = solar.drop_empty(start, start + 2 * 86400)
        iid = f"{self.entry.entry_id}_solar_source_empty"
        if dropped:
            if dropped != self._solar_dropped:
                _LOGGER.warning("Solar forecast source(s) left out, they forecast nothing: %s", ", ".join(dropped))
            ir.async_create_issue(self.hass, DOMAIN, iid, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                                  translation_key="solar_source_empty", translation_placeholders={"names": ", ".join(dropped)})
        else:
            ir.async_delete_issue(self.hass, DOMAIN, iid)
        self._solar_dropped = dropped
        learn = bool(self.conf.get(CONF_SOLAR_LEARN, True) and self.conf.get(CONF_SOLAR_POWER))
        if solar.method == "best":
            solar.ranking = [(r["name"], r["factor"] if learn else 1.0) for r in self.source_ranking(solar.names)
                             if r["error_kwh"] is not None]
        self._solar_raw = solar.raw()
        self._solar_now = solar
        if self.conf.get(CONF_SOLAR_LEARN, True) and self.conf.get(CONF_SOLAR_POWER):
            today = dt_util.now().date().isoformat()
            factor, nowcast = self.solar_learner.factor(today), self.solar_learner.nowcast(now)
            learner = self.solar_learner
            if solar.ranking:
                factor = 1.0  # the source used has its own lasting correction already
            solar.correction = lambda t: learner.scale_at(t, now, factor, nowcast)
        return solar

    def _track_sources(self, solar: SolarForecast) -> None:
        """Keep what each source says of tomorrow (until midnight), and early in the morning of today when missing."""
        if not self.conf.get(CONF_SOLAR_POWER):
            return
        today = dt_util.start_of_local_day()
        days = [dt_util.start_of_local_day(today + timedelta(days=k, hours=12)) for k in (0, 1, 2)]
        for name, blocks in zip(solar.names, solar.sources):
            for k in (0, 1):
                if k == 0 and dt_util.now().hour >= 6:
                    continue
                a, b = days[k].timestamp(), days[k + 1].timestamp()
                inside = [(max(s, a), min(e, b), w) for s, e, w in blocks if e > a and s < b]
                if inside:
                    self.solar_sources.forecast(days[k].date().isoformat(), name,
                                                sum((e - s) * w for s, e, w in inside) / 3_600_000, replace=k == 1)

    def source_ranking(self, names: list[str]) -> list[dict]:
        return self.solar_sources.rank(names, dt_util.now().date().isoformat())

    def solar_info(self) -> dict | None:
        """How the solar forecast compares with what the panels produced, and how it is corrected."""
        if not self.conf.get(CONF_SOLAR_POWER) or self._solar_raw is None:
            return None
        return {**self.solar_learner.info(time.time(), dt_util.now().date().isoformat()),
                "learning": bool(self.conf.get(CONF_SOLAR_LEARN, True)), "dropped": self._solar_dropped,
                "sources": self._solar_raw.names, "method": self._solar_raw.method,
                "ranking": self.source_ranking([*self._solar_raw.names, *self._solar_dropped])}

    def _usable_solar(self, solar: SolarForecast) -> SolarForecast:
        """The solar forecast the plan may use.

        Without a sensor for what the panels produce, the house use is learned from the meter and the battery
        (grid − battery): any solar power behind the meter is already in it. Adding a forecast on top would count
        that sun twice, or invent sun the meter never sees (a forecast set up for panels that are not on this
        connection). Then the forecast is left out, with a notice.
        """
        from homeassistant.helpers import issue_registry as ir

        iid = f"{self.entry.entry_id}_solar_forecast_unused"
        if solar.available and not self.conf.get(CONF_SOLAR_POWER):
            ir.async_create_issue(self.hass, DOMAIN, iid, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                                  translation_key="solar_forecast_unused")
            return SolarForecast([], solar.method, solar.scale)
        ir.async_delete_issue(self.hass, DOMAIN, iid)
        return solar

    def _net_metering_issue(self) -> None:
        """A notice in the month before net metering ends: check the export compensation and costs."""
        from homeassistant.helpers import issue_registry as ir

        info = self.net_metering_info()
        iid = f"{self.entry.entry_id}_net_metering_ending"
        if info and info["days"] is not None and 0 < info["days"] <= 31:
            cur = self.hass.config.currency
            fmt = (lambda v: f"{v:.3f} {cur}") if info["export_after"] is not None else (lambda v: "-")
            ir.async_create_issue(self.hass, DOMAIN, iid, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                                  translation_key="net_metering_ending", translation_placeholders={
                                      "days": str(info["days"]), "date": info["end"],
                                      "price": fmt(info["export_after"]) if info["export_after"] is not None else "-",
                                      "cost": f"{info['export_cost']:.3f} {cur}"})
        else:
            ir.async_delete_issue(self.hass, DOMAIN, iid)

    def negative_price_now(self) -> bool:
        return any(p is not None and p < 0 for p in (self.import_price, self.export_price))

    def negative_price_info(self) -> dict:
        """The next (or current) stretch with a price below zero in the known prices, and the lowest prices then."""
        if self.tariff is None:
            return {}
        now = time.time()
        start = end = None
        low_imp = low_exp = None
        for b0, b1, imp, exp in self.tariff.blocks(now, self.tariff.known_end(now)):
            neg = imp < 0 or exp < 0
            if neg and (end is None or abs(b0 - end) < 1):
                start = b0 if start is None else start
                end = b1
                low_imp = imp if low_imp is None else min(low_imp, imp)
                low_exp = exp if low_exp is None else min(low_exp, exp)
            elif start is not None:
                break
        iso = lambda ts: dt_util.as_local(dt_util.utc_from_timestamp(ts)).isoformat() if ts else None  # noqa: E731
        return {"next_start": iso(start), "next_end": iso(end), "lowest_import_price": low_imp,
                "lowest_export_price": low_exp, "solar_limited": self.limiter.state != FREE}

    # ------------------------------------------------------------- notices (the bell on the dashboard)
    def notice_list(self) -> list[dict]:
        """What the dashboard shows under the bell: HomeEMS's own notices and its repair notices in Home Assistant."""
        from homeassistant.helpers import issue_registry as ir

        out = self.notices.active(time.time())
        for issue in ir.async_get(self.hass).issues.values():
            if issue.domain != DOMAIN or issue.dismissed_version is not None or not issue.active:
                continue
            sev = str(getattr(issue.severity, "value", issue.severity) or "warning")
            out.append({"id": "issue:" + issue.issue_id, "kind": "issue",
                        "level": "error" if sev in ("error", "critical") else "warning",
                        "since": issue.created.timestamp() if issue.created else 0.0, "until": None,
                        "params": {"key": issue.translation_key or "", **(issue.translation_placeholders or {})}})
        levels = ("error", "warning", "info")
        out.sort(key=lambda n: (levels.index(n["level"]), -n["since"]))
        return out

    def dismiss_notice(self, nid: str) -> bool:
        if not self.notices.dismiss(nid):
            return False
        self._schedule_save()
        self._notify()
        return True

    def _price_notices(self, now: float) -> None:
        """A price below zero now, or coming: what HomeEMS does then."""
        if self.negative_price_now():
            self.notices.post("negative_now", "negative_now", now, "info", {
                "import": self.import_price, "export": self.export_price, "solar_limited": self.limiter.state != FREE,
                "cars": [ch.name for ch in self.chargers.values() if ch.reason == "negative_price"],
                "loads": bool(self.conf.get(CONF_NEGATIVE_LOADS, True))})
        else:
            self.notices.clear("negative_now")
        info = self.negative_price_info()
        start = dt_util.parse_datetime(info["next_start"]) if info.get("next_start") else None
        if start is not None and start.timestamp() > now:
            self.notices.post("negative_soon", "negative_soon", now, "info", {
                "start": info["next_start"], "end": info.get("next_end"), "import": info.get("lowest_import_price"),
                "export": info.get("lowest_export_price"), "limit": self.solar_limit_info() is not None,
                "cars": [ch.name for ch in self.chargers.values() if ch.conf.get(CONF_EV_NEGATIVE_CHARGE, True)]
                if self.conf.get(CONF_NEGATIVE_LOADS, True) else []},
                until=start.timestamp(), key=info["next_start"])
        else:
            self.notices.clear("negative_soon")

    def _plug_reminders(self, now: float) -> None:
        """Once a day at the time set: the car is not plugged in while the next departure needs a charge. And the
        next trip from the calendar, while it is the departure planned for."""
        local = dt_util.now()
        today = local.date().isoformat()
        nl = (self.hass.config.language or "").lower().startswith("nl")
        for sid, ch in self.chargers.items():
            deadline = self.charger_deadline(ch, now, local)
            trip = ch.trip if ch.trip_applies else None
            if trip is not None:
                self.notices.post(f"trip_{sid}", "trip", now, "info", {
                    "charger": ch.name, "title": trip.get("title"), "at": trip["at"], "km": trip.get("km"),
                    "location": trip.get("location"), "found": trip.get("found"),
                    "soc": round(ch.goal_soc), "need_soc": round(ch.trip_soc()) if ch.trip_soc() else None,
                    "car_known": ch.car_known},
                    until=trip["at"], key=(trip["at"], trip.get("title")))
            else:
                self.notices.clear_prefix(f"trip_{sid}")
            nid = f"plug_{sid}"
            if not ch.conf.get(CONF_EV_PLUG_REMINDER) or ch.connected or deadline is None or deadline <= now:
                self.notices.clear(nid)
                continue
            at = _parse_time(ch.conf.get(CONF_EV_PLUG_REMINDER_TIME), "21:00:00")
            if ch.remind_day == today or local.time() < at or nid in self.notices.items:
                continue
            ch.remind_day = today
            if deadline - now > 36 * 3600:
                continue
            need = ch.energy_needed_kwh() if ch.soc.soc is not None else ch.energy_target_kwh
            if need < 1.0:
                continue
            when = dt_util.as_local(dt_util.utc_from_timestamp(deadline))
            self.notices.post(nid, "plug", now, "warning", {
                "charger": ch.name, "at": deadline, "kwh": round(need, 1), "soc": ch.soc.soc, "goal": round(ch.goal_soc),
                "trip": trip.get("title") if trip else None}, until=deadline)
            self._schedule_save()
            title = f"{ch.name}: " + ("stekker erin?" if nl else "plug in?")
            day = ("morgen " if nl else "tomorrow ") if when.date() > local.date() else ""
            kwh = f"{need:.1f}".replace(".", ",") if nl else f"{need:.1f}"
            msg = (f"De auto is niet aangesloten. Vertrek {day}{when:%H:%M}: nog {kwh} kWh nodig." if nl
                   else f"The car is not plugged in. Departure {day}{when:%H:%M}: {kwh} kWh still needed.")
            for person in ch.conf.get(CONF_EV_PLUG_REMINDER_PEOPLE) or []:
                for service in self.notifier.phones(person):
                    self.notifier.sent.append((service, title, msg))
                    del self.notifier.sent[:-20]
                    self.hass.async_create_task(self.notifier._call(service, title, msg, sid))

    def _tag_notices(self, now: float) -> None:
        """Plugged in and the charger waits for a tag (card): told at once, not found out the next morning."""
        nl = (self.hass.config.language or "").lower().startswith("nl")
        for sid, ch in self.chargers.items():
            nid = f"tag_{sid}"
            ent, _tag = self.charger_tag(ch)
            st = self.hass.states.get(ent) if ent else None
            empty = st is not None and st.state.strip().lower() in ("null", "none", "")
            on = ch.current_a >= ch.controller.limits.min_current_a
            # a go-e has no tag only when it asks for one; elsewhere it may be gone between two charging runs, so
            # there only when it was switched on and nothing happens
            waits = (empty and ch.connected and not ch.paused and ch.mode != EV_MODE_OFF and (on or str(ent).endswith("_trx"))
                     and (ch.adapter.power_w() or 0.0) <= CHARGING_W and ch.reason not in ("target_reached", "hard_limit", "full", "car_full"))
            if not waits:
                ch.tag_wait_t, ch.tag_missing = None, False
                self.notices.clear(nid)
                continue
            ch.tag_wait_t = ch.tag_wait_t or now
            if now - ch.tag_wait_t < TAG_MISSING_S:
                continue
            ch.tag_missing = True
            if not self.notices.post(nid, "tag", now, "warning", {"charger": ch.name, "car": ch.car.name if ch.car else None}):
                continue
            self._schedule_save()
            people = self.notifier.people_of(sid, ch.car.tags if ch.car else []) or (
                ch.conf.get(CONF_EV_PLUG_REMINDER_PEOPLE) or [] if ch.conf.get(CONF_EV_PLUG_REMINDER) else [])
            title = f"{ch.name}: " + ("laadpas nodig" if nl else "charging card needed")
            msg = ("De auto is aangesloten, maar de laadpaal wacht op een laadpas. Houd de pas ervoor, anders laadt hij niet." if nl
                   else "The car is plugged in, but the charger waits for a card. Hold the card to it, or it will not charge.")
            for person in people:
                self.notifier.push(person, title, msg, nid)

    def _surplus_expected(self, now: float, min_w: float, max_w: float, seen_w: float) -> float:
        """What a car could still take of the solar surplus today (kWh): the quarters with enough of it to charge."""
        fc = self._solar_now
        if fc is None or not fc.available:
            return seen_w / 1000  # no forecast: as if it holds for one hour more
        end = dt_util.start_of_local_day(dt_util.now() + timedelta(days=1)).timestamp()
        total, t = 0.0, now
        while t < end:
            e = min(end, t + 900)
            w = fc.mean_power(t, e) - self.consumption.base_power_at((t + e) / 2)
            if t < now + 1800:
                w = max(w, seen_w)  # the first half hour: what is measured now counts, not only the forecast
            if w >= min_w:
                total += min(w, max_w) * (e - t) / 3_600_000
            t = e
        return total

    def _surplus_notices(self, now: float) -> None:
        """The home battery is full, much solar power goes to the grid and the car is not plugged in: say so, once a
        day, when plugging in is still worth it and to the people who are at home."""
        nl = (self.hass.config.language or "").lower().startswith("nl")
        today = dt_util.now().date().isoformat()
        r = self.battery.adapter.reading() if self.battery is not None else None
        full = r is None or (r.soc is not None and r.soc >= r.max_soc - 1)
        for sid, ch in self.chargers.items():
            nid = f"surplus_{sid}"
            if not ch.conf.get(CONF_EV_SURPLUS_NOTIFY) or not self.conf.get(CONF_SOLAR_POWER) or ch.connected:
                ch.surplus_w.clear()
                self.notices.clear(nid)
                continue
            # only what the panels give: a battery that sells is no solar surplus
            out = min(max(0.0, -(self.grid_w or 0.0)), max(0.0, self.solar_w() or 0.0)) if full else 0.0
            ch.surplus_w.append(out)
            seen = sum(ch.surplus_w) / len(ch.surplus_w)
            if nid in self.notices.items:
                if len(ch.surplus_w) == ch.surplus_w.maxlen and seen < 200:
                    self.notices.clear(nid)  # the sun is gone
                continue
            if ch.surplus_day == today or not full or len(ch.surplus_w) < ch.surplus_w.maxlen:
                continue
            lim = ch.controller.limits
            used = ch.power_ratio.value if ch.power_ratio.ready and ch.power_ratio.value else 1.0  # a one-phase car
            per_a = self._voltage() * ch.phases * min(1.0, used)
            min_w = 0.9 * lim.min_current_a * per_a
            if seen < max(_f(ch.conf, CONF_EV_SURPLUS_NOTIFY_W), min_w):
                continue
            kwh = self._surplus_expected(now, min_w, lim.max_current_a * per_a, seen)
            if ch.soc.soc is not None and ch.soc.capacity_kwh > 0:
                kwh = min(kwh, ch.soc.capacity_kwh * max(0.0, ch.hard_limit - ch.soc.soc) / 100)  # what still fits in the car
            if kwh < _f(ch.conf, CONF_EV_SURPLUS_NOTIFY_KWH):
                continue
            people = ch.conf.get(CONF_EV_PLUG_REMINDER_PEOPLE) or []
            home = [p for p in people if (st := self.hass.states.get(p)) is not None
                    and st.state in ("home", "unknown", "unavailable")]
            if people and not home:
                continue  # nobody there to plug it in; later today perhaps
            ch.surplus_day = today
            midnight = dt_util.start_of_local_day(dt_util.now() + timedelta(days=1)).timestamp()
            self.notices.post(nid, "surplus", now, "info", {
                "charger": ch.name, "w": round(seen), "kwh": round(kwh, 1), "battery": r is not None}, until=midnight, key=today)
            self._schedule_save()
            kw, e = f"{seen / 1000:.1f}", f"{kwh:.1f}"
            if nl:
                kw, e = kw.replace(".", ","), e.replace(".", ",")
                title = f"{ch.name}: zon over, stekker erin?"
                msg = (("De thuisbatterij is vol en er" if r is not None else "Er") + f" gaat {kw} kW zonne-energie naar het net. "
                       f"De auto is niet aangesloten; er kan vandaag nog zo'n {e} kWh in.")
            else:
                title = f"{ch.name}: solar to spare, plug in?"
                msg = (("The home battery is full and " if r is not None else "") + f"{kw} kW of solar power goes to the grid. "
                       f"The car is not plugged in; it could still take about {e} kWh today.")
            for person in home:
                for service in self.notifier.phones(person):
                    self.notifier.sent.append((service, title, msg))
                    del self.notifier.sent[:-20]
                    self.hass.async_create_task(self.notifier._call(service, title, msg, sid))

    def _efficiency_notice(self, now: float) -> None:
        """The plan counts with another round trip than the energy meters measured: then charging can look like it
        earns while it costs, or the other way round. Not while the efficiency follows what everyday use measures."""
        bat, nid = self.battery, "efficiency"
        meas = self.battery_proven_roundtrip()
        if bat is None or meas is None or (bat.eff_learning and bat.eff_mode != EFF_MODE_MANUAL):
            self.notices.clear(nid)
            return
        plan = expected_roundtrip(*self.battery_eff_curves(), [q["bat"] for q in self.history if q.get("bat") is not None])
        if plan is None:
            return  # hardly used these days: nothing to compare the power with
        off = plan - meas
        if abs(off) < (0.03 if nid in self.notices.items else 0.05):
            self.notices.clear(nid)
            return
        self.notices.post(nid, "efficiency", now, "warning" if off > 0 else "info",
                          {"plan": round(plan, 3), "measured": round(meas, 3), "mode": bat.eff_mode},
                          key=[bat.eff_mode, bat.eff_table if bat.eff_mode == EFF_MODE_MANUAL else None])

    def _month_notice(self, now: float) -> None:
        """In the first week of a month: what the month before saved."""
        local = dt_util.now()
        if local.day > 7:
            return
        y, m = month_back(local.date())
        nid = f"month_{y}-{m:02d}"
        if nid in self.notices.items:
            return
        tot = self.ledger.month(y, m)
        if not tot.get("days"):
            return
        end = local.replace(day=8, hour=0, minute=0, second=0, microsecond=0).timestamp()
        self.notices.post(nid, "month", now, "info", {
            "period": f"{y}-{m:02d}", "tsav": tot.get("tsav", 0.0), "sav": tot.get("sav", 0.0),
            "ssav": tot.get("ssav", 0.0), "evsav": tot.get("evsav", 0.0), "evkwh": tot.get("evkwh", 0.0),
            "net": tot.get("cost", 0.0) - tot.get("rev", 0.0)}, until=end)
        self._schedule_save()

    async def async_refresh_trips(self, calendar: str | None = None) -> int:
        """Read the calendars again now (an event added, changed or removed on the dashboard): the plan follows at
        once instead of at the next quarter-hour read. ``calendar``: only the chargers that follow it. The number
        of chargers read again."""
        n = 0
        for ch in self.chargers.values():
            if calendar is None or ch.conf.get(CONF_EV_CALENDAR) == calendar:
                ch.trip_checked = 0.0
                n += 1
        if n:
            await self._refresh_trips(time.time())
        return n

    async def _refresh_trips(self, now: float) -> None:
        """Read the next departure from each charger's calendar (every 15 minutes, and when the last one passed)."""
        try:
            for ch in list(self.chargers.values()):
                try:
                    await self._refresh_trip(now, ch)
                except Exception:  # noqa: BLE001 - one calendar must not keep the others from being read
                    self._log_failure(f"trip:{ch.subentry_id}", f"Reading the next trip of {ch.name} failed")
        finally:
            self._trips_busy = False

    async def _refresh_trip(self, now: float, ch: ChargerRuntime) -> None:
        cal, url = ch.conf.get(CONF_EV_CALENDAR), ch.conf.get(CONF_EV_CALENDAR_URL)
        if not cal and not url:
            if ch.trip is not None:
                ch.trip = None
                self.request_replan()
            return
        passed = ch.trip is not None and ch.trip["at"] <= now
        if now - ch.trip_checked < TRIP_REFRESH_S and not passed:
            return
        ch.trip_checked = now
        events: list[dict] = []
        read = False
        if cal:
            try:
                resp = await self.hass.services.async_call(
                    "calendar", "get_events", {"entity_id": cal, "duration": {"days": DEPARTURE_MAX_DAYS}},
                    blocking=True, return_response=True)
                events += ((resp or {}).get(cal) or {}).get("events") or []
                read = True
            except Exception as err:  # noqa: BLE001 - a calendar that is gone must not stop the rest
                _LOGGER.debug("Reading calendar %s failed: %s", cal, err)
        if url:
            feed = await self._read_ical(ch, url, now)
            if feed is not None:
                events += feed
                read = True
        if not read:
            return
        events = self.extras.filter_events(ch, events, now)
        trip = trip_calc.next_departure(events, now, _f(ch.conf, CONF_EV_CALENDAR_LEAD_MIN) * 60,
                                        ch.conf.get(CONF_EV_CALENDAR_FILTER))
        if trip is not None and ch.conf.get(CONF_EV_CALENDAR_DISTANCE):
            await self._trip_distance(ch, trip, events)
        old = ch.trip or {}
        ch.trip = trip
        if old.get("at") != (trip or {}).get("at") or old.get("km") != (trip or {}).get("km") \
                or old.get("stops") != (trip or {}).get("stops"):
            self.request_replan()
            self._notify()

    async def _trip_distance(self, ch: ChargerRuntime, trip: dict, events: list[dict]) -> None:
        """The distance of the trip: there and back for one event; with "all events of that day as one trip" on and
        more events that day: home, each event in turn and home again, with the distance of each part in
        ``trip["stops"]`` ({"title", "start", "location", "km" from the place before, "found"}) and ``trip["back_km"]``."""
        lookup = bool(ch.conf.get(CONF_EV_CALENDAR_GEOCODE))
        home = (self.hass.config.latitude, self.hass.config.longitude)
        stops = [trip]
        if ch.conf.get(CONF_EV_CALENDAR_ROUTE):
            local = dt_util.as_local(dt_util.utc_from_timestamp(trip["start"]))
            day_end = dt_util.start_of_local_day(local + timedelta(days=1)).timestamp()
            stops = trip_calc.day_stops(events, trip["start"], day_end, ch.conf.get(CONF_EV_CALENDAR_FILTER)) or [trip]
        if len(stops) < 2:
            if not trip["location"]:
                return
            there = await self._locate(trip["location"], lookup)
            trip["found"] = there is not None
            trip["km"] = round(2 * trip_calc.road_km(home, there), 1) if there is not None else None
            return
        places = [await self._locate(s["location"], lookup) if s["location"] else None for s in stops]
        legs, back, total = trip_calc.route_km(home, places)
        trip["stops"] = [{"title": s["title"], "start": s["start"], "location": s["location"],
                          "km": round(km, 1) if km is not None else None, "found": p is not None}
                         for s, p, km in zip(stops, places, legs)]
        trip["back_km"] = round(back, 1)
        # the first event decides whether the distance is known (as with one event); a later one not found is
        # skipped, the card says so
        trip["found"] = places[0] is not None if trip["location"] else None
        known = any(p is not None for p in places)
        trip["km"] = round(total, 1) if known else None

    async def _read_ical(self, ch: ChargerRuntime, url: str, now: float) -> list[dict] | None:
        """The events of the charger's iCalendar feed for the coming days; None when it cannot be read (a notice
        says so after an hour, the last trip found stays meanwhile)."""
        import aiohttp  # noqa: PLC0415
        from homeassistant.helpers.aiohttp_client import async_get_clientsession  # noqa: PLC0415

        from .core import ical  # noqa: PLC0415

        nid = f"ical_{ch.subentry_id}"
        err: str | None = None
        text = None
        try:
            async with async_get_clientsession(self.hass).get(
                    ical.to_url(url), timeout=aiohttp.ClientTimeout(total=30),
                    headers={"Accept": "text/calendar, */*"}) as resp:
                if resp.status != 200:
                    err = f"HTTP {resp.status}"
                else:
                    # to the end: one read gives only what has arrived so far
                    raw, stream = bytearray(), resp.content
                    while len(raw) <= ICAL_MAX_BYTES and (part := await stream.read(65536)):
                        raw += part
                    if len(raw) > ICAL_MAX_BYTES:
                        err = "too_large"
                    else:
                        text = raw.decode(resp.charset or "utf-8", errors="replace")
        except Exception as e:  # noqa: BLE001 - offline, wrong address: tried again in 15 minutes
            err = type(e).__name__
        if text is not None and "BEGIN:VCALENDAR" not in text[:4096].upper():
            text, err = None, "not_ical"
        if text is not None and "END:VCALENDAR" not in text[-4096:].upper():
            text, err = None, "incomplete"  # cut off on the way: events would be missing without a word
        if text is None:
            _LOGGER.debug("Reading the calendar feed of %s failed: %s", ch.name, err)
            first = self._ical_failing.setdefault(ch.subentry_id, now)
            if now - first >= 3600 and self.notices.post(nid, "ical", now, "warning", {"charger": ch.name, "error": err}):
                self._schedule_save()
            return None
        self._ical_failing.pop(ch.subentry_id, None)
        self.notices.clear(nid)
        start = dt_util.utc_from_timestamp(now)
        tz = dt_util.get_time_zone(self.hass.config.time_zone) or dt_util.UTC
        return await self.hass.async_add_executor_job(
            ical.events_between, text, start, start + timedelta(days=DEPARTURE_MAX_DAYS), tz)

    async def _locate(self, text: str, lookup: bool) -> tuple[float, float] | None:
        """Where a location is: coordinates in it, a zone by its name, or (when allowed) an address at OpenStreetMap."""
        found = trip_calc.parse_coords(text)
        if found is not None:
            return found
        zones = [(st.attributes.get("friendly_name") or st.object_id, float(st.attributes["latitude"]),
                  float(st.attributes["longitude"])) for st in self.hass.states.async_all("zone")
                 if st.attributes.get("latitude") is not None and st.attributes.get("longitude") is not None]
        found = trip_calc.match_zone(text, zones)
        if found is not None or not lookup:
            return found
        key = " ".join(text.lower().split())
        if key in self._geo:
            v = self._geo[key]
            return (v[0], v[1]) if v else None
        import aiohttp  # noqa: PLC0415
        from homeassistant.helpers.aiohttp_client import async_get_clientsession  # noqa: PLC0415

        wait = self._geo_t + 1.1 - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)  # several addresses of one day: one lookup a second
        self._geo_t = time.monotonic()
        try:
            async with async_get_clientsession(self.hass).get(
                    "https://nominatim.openstreetmap.org/search",
                    params={"q": text, "format": "json", "limit": "1", "accept-language": self.hass.config.language or "en"},
                    headers={"User-Agent": "HomeEMS Home Assistant integration (https://github.com/ArjanPalsje/HomeEMS)"},
                    timeout=aiohttp.ClientTimeout(total=15)) as resp:
                data = await resp.json() if resp.status == 200 else None
        except Exception as err:  # noqa: BLE001 - offline: tried again at the next reading of the calendar
            _LOGGER.debug("Looking up %s failed: %s", text, err)
            return None
        if data is None:
            return None
        v = [float(data[0]["lat"]), float(data[0]["lon"])] if data else None
        self._geo[key] = v
        self._schedule_save()
        return (v[0], v[1]) if v else None

    def device_kinds(self) -> dict[str, str]:
        return {sid: kind for kind, group in (("charger", self.chargers), ("appliance", self.appliances), ("load", self.loads),
                                              ("monitor", self.monitors)) for sid in group}

    def remember_names(self) -> None:
        """Keep the name of every device in the ledger: one removed later is still named in the history."""
        kinds = self.device_kinds()
        for sid, name in self.device_names(current=True).items():
            self.ledger.names[sid] = {"name": name, "kind": kinds.get(sid)}

    def device_names(self, current: bool = False) -> dict[str, str]:
        """The name per device id: the devices there are now, and (unless ``current``) the ones removed since."""
        names: dict[str, str] = {} if current else {k: v["name"] for k, v in self.ledger.names.items()}
        for group in (self.chargers, self.appliances, self.loads, self.monitors):
            for sid, dev in group.items():
                names[sid] = dev.name
        return names

    def report_data(self, period: str) -> dict:
        """A month (``2026-11``) or a year (``2026``) of the energy ledger."""
        if len(period) == 7:
            return self.ledger.month(int(period[:4]), int(period[5:7]))
        return self.ledger.year(int(period[:4]))

    async def day_report(self, day: str) -> dict:
        """One day for the history tab: the totals HomeEMS counted and its energy per hour. A day HomeEMS has no hours
        of (before it kept them, or before it was installed) is read from the recorder's hourly statistics of the
        configured sensors, as far as they go back: then without money, and an hour nets import and export."""
        from .core.report import HOUR_KEYS, _derived  # noqa: PLC0415

        out = self.ledger.day(day)
        source = "ems" if out and out.get("hours") else None
        if source is None:
            rec = await self._day_from_recorder(day)
            if rec is not None:
                source = "recorder"
                if out is None:  # nothing counted that day: the totals are the sum of the hours
                    out = _derived({k: sum(rec[k]) for k in HOUR_KEYS} | {"t": 0.0})
                    out["dev"] = {sid: sum(v) for sid, v in rec["dev"].items()}
                out["hours"] = rec
        names, kinds, now = self.device_names(), self.device_kinds(), self.device_names(current=True)
        kinds = {k: v.get("kind") for k, v in self.ledger.names.items()} | kinds
        days = sorted(self.ledger.days)
        return {"day": day, "first": days[0] if days else None, "source": source, "data": out,
                "devices": [{"id": sid, "name": names.get(sid), "kind": kinds.get(sid), "removed": sid not in now}
                            for sid in (out or {}).get("dev") or {}],
                "has_solar": self.ledger.has_solar or bool(self.conf.get(CONF_SOLAR_POWER)), "has_battery": self.battery is not None}

    async def _day_series(self, day: str, period: str) -> list[tuple[float, dict]] | None:
        """The configured sensors' mean power per ``period`` (``5minute`` or ``hour``) over a local day, with HomeEMS's
        signs: ``[(ts, {"grid": + import, "sol", "bat": + charging, "use", "dev": {id: W}})]``."""
        from datetime import date as _date  # noqa: PLC0415

        try:
            d0 = _date.fromisoformat(day)
        except ValueError:
            return None
        start, end = dt_util.start_of_local_day(d0), dt_util.start_of_local_day(d0 + timedelta(days=1))
        grid = self.conf.get(CONF_GRID_POWER)
        if not grid:
            return None
        solar = self.conf.get(CONF_SOLAR_POWER)
        bats = self._battery_confs()
        devs = {c.subentry_id: c.conf.get(CONF_CHARGER_POWER) for c in self.chargers.values()}
        devs |= {x.subentry_id: x.conf.get(CONF_POWER_ENTITY) for g in (self.appliances, self.loads, self.monitors) for x in g.values()}
        devs = {k: v for k, v in devs.items() if v}
        ids = [grid, solar, *devs.values(), *(bc.get(k) for bc in bats
                                              for k in (CONF_BATTERY_POWER, CONF_CHARGE_POWER, CONF_DISCHARGE_POWER))]
        stats = await hourly_means(self.hass, [i for i in ids if i], start, end, period)
        if not stats.get(grid):
            return None

        def at(ent: str | None, ts: float) -> float:
            return (stats.get(ent) or {}).get(ts, 0.0) if ent else 0.0

        out = []
        for ts in sorted(stats[grid]):
            g = stats[grid][ts] * (-1 if self.conf.get(CONF_GRID_POWER_INVERT) else 1)
            sol = max(0.0, at(solar, ts))
            b = 0.0
            for bc in bats:
                if bc.get(CONF_BATTERY_POWER):
                    b += at(bc[CONF_BATTERY_POWER], ts) * (-1 if bc.get(CONF_BATTERY_POWER_INVERT) else 1)
                else:
                    b += at(bc.get(CONF_CHARGE_POWER), ts) - at(bc.get(CONF_DISCHARGE_POWER), ts)
            out.append((ts, {"grid": g, "sol": sol, "bat": b, "use": max(0.0, g + sol - b),
                             "dev": {sid: max(0.0, at(e, ts)) for sid, e in devs.items() if stats.get(e)}}))
        return out

    async def _day_from_recorder(self, day: str) -> dict | None:
        rows = await self._day_series(day, "hour")
        if not rows:
            return None
        hours: dict = {k: [0.0] * 24 for k in ("imp", "exp", "sol", "bin", "bout", "use")}
        hours["dev"] = {}
        counted = await self._counter_hours_of(day)  # the battery's own counters, where it has them
        for ts, r in rows:
            h = dt_util.as_local(dt_util.utc_from_timestamp(ts)).hour
            for k, w in (("imp", max(0.0, r["grid"])), ("exp", max(0.0, -r["grid"])), ("sol", r["sol"]), ("bin", max(0.0, r["bat"])),
                         ("bout", max(0.0, -r["bat"])), ("use", r["use"])):
                hours[k][h] += w / 1000
            for sid, w in r["dev"].items():
                hours["dev"].setdefault(sid, [0.0] * 24)[h] += w / 1000
        if counted and self.battery_energy_source() == ENERGY_COUNTER:
            kin, kout = counted
            for h in set(kin) & set(kout):
                hours["bin"][h], hours["bout"][h] = kin[h], kout[h]
        return hours

    async def _counter_hours_of(self, day: str) -> tuple[dict[int, float], dict[int, float]] | None:
        """The battery's own counters per local hour of ``day`` (kWh in, kWh out), from the recorder's statistics."""
        from datetime import date as _date  # noqa: PLC0415

        bat = self.battery
        if bat is None or self._has_plug(bat):
            return None
        c, d = bat.conf.get(CONF_BAT_CHARGE_ENERGY), bat.conf.get(CONF_BAT_DISCHARGE_ENERGY)
        if not c or not d:
            return None
        try:
            d0 = _date.fromisoformat(day)
        except ValueError:
            return None
        start = dt_util.start_of_local_day(d0)
        stats = await hourly_energy(self.hass, [c, d], start, dt_util.start_of_local_day(d0 + timedelta(days=1)))
        out: tuple[dict[int, float], dict[int, float]] = ({}, {})
        for ent, i in ((c, 0), (d, 1)):
            for ts, kwh in (stats.get(ent) or {}).items():
                t = dt_util.as_local(dt_util.utc_from_timestamp(ts))
                if t.date() == d0:
                    out[i][t.hour] = out[i].get(t.hour, 0.0) + kwh
        return out if out[0] or out[1] else None

    async def day_power(self, day: str) -> dict:
        """The power over a day for the history tab: per 5 minutes while the recorder still has those (about 10
        days), else per hour; mean W with HomeEMS's signs."""
        step, rows = 300, await self._day_series(day, "5minute")
        if not rows:
            # the sensors keep no statistics (or the recorder is off): HomeEMS's own quarters of the last two days
            rows = [(q["s"], {"grid": q["grid"], "sol": max(0.0, q.get("solar") or 0.0), "bat": q.get("bat") or 0.0,
                              "use": max(0.0, q["grid"] + max(0.0, q.get("solar") or 0.0) - (q.get("bat") or 0.0)),
                              "dev": {k: max(0.0, v) for k, v in (q.get("loads") or {}).items()}})
                    for q in self.history if q.get("grid") is not None
                    and dt_util.as_local(dt_util.utc_from_timestamp(q["s"])).date().isoformat() == day]
            step = 900
        if not rows:
            step, rows = 3600, await self._day_series(day, "hour")
        rows = rows or []
        devs = sorted({sid for _ts, r in rows for sid in r["dev"]})
        r1 = lambda v: round(v, 1)  # noqa: E731
        return {"day": day, "step": step, "t": [int(ts * 1000) for ts, _r in rows],
                **{k: [r1(r[k]) for _ts, r in rows] for k in ("grid", "sol", "bat", "use")},
                "dev": {sid: [r1(r["dev"].get(sid, 0.0)) for _ts, r in rows] for sid in devs}}

    def report_pdf(self, period: str) -> bytes:
        return self.report_job(period)()

    def report_job(self, period: str):
        """Take the report's numbers now (on the event loop: the ledger changes while the loop runs) and return
        the PDF builder, safe to run in an executor."""
        import copy  # noqa: PLC0415
        from datetime import date as _date
        from functools import partial as _partial

        from .core.report_pdf import ReportContext, build_report

        info = self.net_metering_info()
        ctx = ReportContext(
            lang="nl" if str(self.hass.config.language or "").startswith("nl") else "en",
            currency=self.hass.config.currency or "EUR", title=self.entry.title or "HomeEMS",
            today=dt_util.now().date(), devices=self.device_names(), has_battery=self.battery is not None,
            has_solar=self.ledger.has_solar or bool(self.conf.get(CONF_SOLAR_POWER)),
            net_end=_date.fromisoformat(info["end"]) if info and info["end"] else None, net_enabled=info is not None)
        return _partial(build_report, copy.deepcopy(self.report_data(period)), ctx)

    def tuning_info(self) -> dict:
        """What self-tuning has learned so far (for the sensor and the dashboard)."""
        out: dict = {"enabled": self.self_tuning}
        bat = self.battery
        if bat is not None and bat.tuner is not None:
            g, m = bat.pi.config, bat.tuner.model
            curve, seen = self.battery_rt_curve()
            out["battery"] = {
                "kp": round(g.kp, 3), "ki": round(g.ki, 3), "settle_s": round(g.settle_s, 1),
                "fits": bat.tuner.fits, "oscillations": bat.tuner.oscillations,
                "fast_step": ("off" if not bat.fast_step_w else "on" if bat.pi.config.fast_step_w else "paused"),
                "fast_trips": bat.tuner.fast_trips, "last_action": bat.tuner.last_action,
                "last_action_t": bat.tuner.last_action_t or None,
                "gain": round(m.gain, 2) if m else None, "dead_time_s": round(m.dead_time_s, 1) if m else None,
                "time_constant_s": round(m.time_constant_s, 1) if m else None,
                "roundtrip_efficiency": round(interp_curve(curve, (curve[0][0] + curve[-1][0]) / 2), 3),
                "charge_runs": bat.energy.charge_runs, "discharge_runs": bat.energy.discharge_runs,
                # the round trip against power: [[W, efficiency], ...] once learned
                "roundtrip_curve": [[round(w), round(e, 3)] for w, e in curve] if seen else [],
            }
        out["autoconf"] = self.autoconf_info()
        out["chargers"] = {
            sid: {"ratio": round(ch.power_ratio.value, 3) if ch.power_ratio.value is not None else None,
                  "ready": ch.power_ratio.ready}
            for sid, ch in self.chargers.items()
        }
        out["loads"] = {
            sid: {"power_w": round(fl.power.value) if fl.power.value is not None else None, "ready": fl.power.ready}
            for sid, fl in self.loads.items()
        }
        sun = self.solar_info()
        if sun is not None:
            out["solar"] = sun
        if self._cons_learned:
            out["consumption"] = {**self._cons_learned[1], "used": self.self_tuning}
            if self.consumption.reserve_q is not None:
                out["consumption"]["reserve_q"] = round(self.consumption.reserve_q, 2)
                out["consumption"]["margin_factor"] = round(self.consumption.margin_factor, 2)
        check = self.consumption_check()
        if check:
            out.setdefault("consumption", {})["check"] = check
        learned = (bool(bat and bat.tuner and bat.tuner.fits) or bool(self._cons_learned)
                   or any(c.power_ratio.ready for c in self.chargers.values())
                   or any(fl.power.ready for fl in self.loads.values()))
        out["checks"] = self.sensor_checks()
        out["state"] = "off" if not self.self_tuning else ("tuned" if learned else "learning")
        return out

    async def async_set_self_tuning(self, on: bool) -> None:
        self.self_tuning = on
        self._apply_gains()
        self._apply_consumption()
        self.request_replan()
        self._schedule_save()
        self._notify()

    async def async_reset_tuning(self) -> None:
        """Forget everything learned and go back to the configured values."""
        if self.battery is not None and self.battery.tuner is not None:
            self.battery.tuner.clear()  # what was learned goes; the guard's damping (a safety state) stays
            # learn the efficiency from the history again, but not from before a "forget" (that stays forgotten)
            self.battery.energy = BatteryEnergyLearner(reset_at=self.battery.energy.reset_at)
            self._fits_seeded = False
            self._apply_gains()
        for ch in self.chargers.values():
            ch.power_ratio = PowerLearner(0.2, 1.15, min_s=900)
            ch.other_ratio = PowerLearner(0.2, 1.15, min_s=900)
            ch.reactions = ReactionLearners()
        for fl in self.loads.values():
            fl.power = PowerLearner(30.0, 100_000.0, min_s=1800)
        self.request_replan()
        self._schedule_save()
        self._notify()

    @staticmethod
    def _load_satisfied(load: FlexRuntime) -> bool:
        """Already well beyond the furthest temperature HomeEMS would set (a room of 16 °C with 6 °C to reach): the
        plan expects no power for it."""
        settings = load.settings()
        if settings is None or load.daily:
            return False
        temp = load.adapter.temperature()
        if temp is None:
            return False
        goals = [target_temperature(lv, settings) for lv in (LEVEL_BOOST, LEVEL_SURPLUS)]
        return temp < min(goals) - 2 if load.kind == KIND_COOLING else temp > max(goals) + 2

    def _flex_inputs(self, now: float) -> list[FlexInput]:
        out = []
        for load in self.loads.values():
            if not load.enabled:
                continue
            self._load_period(now, load)
            c = load.conf
            surplus = float(c.get(CONF_SURPLUS_W) or c.get(CONF_RATED_POWER_W) or 0) if load.uses_sun else None
            out.append(FlexInput(load.subentry_id, FlexSpec(
                kind=load.kind, power_w=0.0 if self._load_satisfied(load) else self.load_power(load), sun_only=load.sun_only, cheap_pct=_f(c, CONF_CHEAP_PCT),
                expensive_pct=_f(c, CONF_EXPENSIVE_PCT), surplus_w=surplus,
                daily_s=load.daily_hours * 3600 if load.daily else 0.0, ready_by=load.period_end,
                done_today_s=load.run_today_s, min_block_s=_f(c, CONF_MIN_ON_MIN) * 60,
                run_negative=bool(self.conf.get(CONF_NEGATIVE_LOADS, True)), model=self.extras.thermal_input(load),
            ), protected=bool(c.get(CONF_PROTECTED)), before_ev=self._sun_before_cars(load.subentry_id)))
        return out

    def surplus_order_info(self) -> dict:
        """The order of the solar surplus for the settings: each sun-taker with its name and what it is."""
        items = []
        for key in self.surplus_order():
            if key == SURPLUS_BATTERY and self.battery is not None:
                items.append({"key": key, "name": self.battery.name, "kind": "battery"})
            elif key in self.chargers:
                items.append({"key": key, "name": self.chargers[key].name, "kind": "ev_charger"})
            elif key in self.loads:
                load = self.loads[key]
                items.append({"key": key, "name": load.name, "kind": load.kind,
                              "entity": load.conf.get(CONF_CONTROL_ENTITY)})
        return {"order": items, "custom": bool(self.conf.get(CONF_SURPLUS_ORDER))}

    def set_surplus_order(self, keys: list[str] | None) -> None:
        """A new order (None or empty: the default); saved in the options, used from the next control step on (no
        reload: nothing else changes)."""
        known = set(self.surplus_order())
        order = [k for k in dict.fromkeys(keys or []) if k in known]
        options = {**self.entry.options, CONF_SURPLUS_ORDER: order}
        if not order:
            options.pop(CONF_SURPLUS_ORDER, None)
        self.conf[CONF_SURPLUS_ORDER] = order
        self._save_options(options)
        self.request_replan()

    def _sun_battery_first(self) -> bool:
        """How it went before the order of the connection could be set apart: with an order of the solar surplus
        set, the battery first when it stands above every car in it; without one, the old setting (on by default)."""
        if not self.conf.get(CONF_SURPLUS_ORDER):
            return bool(self.conf.get(CONF_BATTERY_FIRST, True))
        order = self.surplus_order()
        cars = [order.index(k) for k in self.chargers if k in order]
        return SURPLUS_BATTERY in order and (not cars or order.index(SURPLUS_BATTERY) < min(cars))

    def grid_order(self) -> list[str]:
        """Who gets the room of a full connection first: the home battery's grid charging and the cars. The order
        set (``CONF_GRID_ORDER``), with a charger added later after the others; unset: as before, from the order of
        the solar surplus (the battery before all cars, or after them)."""
        cars = list(self.chargers)
        default = ([SURPLUS_BATTERY] + cars if self._sun_battery_first() else cars + [SURPLUS_BATTERY]) \
            if self.battery is not None else cars
        saved = [k for k in dict.fromkeys(self.conf.get(CONF_GRID_ORDER) or []) if k in default]
        if not saved:
            return default
        return saved + [k for k in default if k not in saved]

    def _grid_before_battery(self, key: str) -> bool:
        """This car gets the room of a full connection before the home battery's grid charging."""
        order = self.grid_order()
        return key in order and (SURPLUS_BATTERY not in order or order.index(key) < order.index(SURPLUS_BATTERY))

    def _goal_before_battery(self, ch: ChargerRuntime) -> bool:
        """The plan found that this car misses its charging goal when the home battery takes the room first."""
        return ch.mode == EV_MODE_SMART and self.plan is not None and self.plan.valid and ch.subentry_id in self.plan.car_first

    def battery_first(self) -> bool:
        """On a full connection the home battery's grid charging before (at least one of) the cars."""
        order = self.grid_order()
        if SURPLUS_BATTERY not in order:
            return False
        cars = [k for k in self.chargers if k in order]
        return not cars or any(not self._grid_before_battery(k) for k in cars)

    def grid_order_info(self) -> dict:
        """The order of a full connection for the settings."""
        items = []
        for key in self.grid_order():
            if key == SURPLUS_BATTERY and self.battery is not None:
                items.append({"key": key, "name": self.battery.name, "kind": "battery"})
            elif key in self.chargers:
                items.append({"key": key, "name": self.chargers[key].name, "kind": "ev_charger"})
        return {"order": items, "custom": bool(self.conf.get(CONF_GRID_ORDER))}

    def _save_options(self, options: dict[str, Any]) -> None:
        """Save options HomeEMS uses already, without the reload a change in the settings gives. Nothing changed: no
        update comes, so nothing to skip (else the next real change would be taken for this one)."""
        if options == dict(self.entry.options):
            return
        self.quiet_options = options
        self.hass.config_entries.async_update_entry(self.entry, options=options)

    def set_grid_order(self, keys: list[str] | None) -> None:
        """A new order of the connection (None or empty: as the solar surplus); saved in the options, no reload."""
        known = set(self.grid_order())
        order = [k for k in dict.fromkeys(keys or []) if k in known]
        options = {**self.entry.options, CONF_GRID_ORDER: order}
        if not order:
            options.pop(CONF_GRID_ORDER, None)
        self.conf[CONF_GRID_ORDER] = order
        self._save_options(options)
        self.request_replan()

    def _sun_before_battery(self, key: str) -> bool:
        """In the order set (or by the charger's own setting without one): before the home battery."""
        ch = self.chargers.get(key)
        if not self.conf.get(CONF_SURPLUS_ORDER):
            return bool(ch.conf.get(CONF_EV_SOLAR_PRIORITY)) if ch is not None else False
        order = self.surplus_order()
        return key in order and (SURPLUS_BATTERY not in order or order.index(key) < order.index(SURPLUS_BATTERY))

    def _sun_before_cars(self, key: str) -> bool:
        """A device placed before every car in the order set: the plan gives it the sun before the cars."""
        if not self.conf.get(CONF_SURPLUS_ORDER):
            return False
        order = self.surplus_order()
        cars = [order.index(k) for k in self.chargers if k in order]
        return key in order and bool(cars) and order.index(key) < min(cars)

    async def async_plan(self) -> None:
        if self._planning:
            # a plan is being made (perhaps with older inputs): wait for it, then plan again, so whoever asks (a
            # service, a changed setting) gets a plan made after the change
            self._replan_requested = True
            await self._plan_done.wait()
            if self._planning or not self._replan_requested:
                return  # made meanwhile by the control loop
        self._planning = True
        self._plan_done.clear()
        self._replan_requested = False
        self._begin("plan")
        try:
            now = time.time()
            if self._history_day != dt_util.now().date().isoformat() and now >= self._history_retry_t:
                # a new day: the history is read again beside the planning, which goes on with what it has
                self._history_day = dt_util.now().date().isoformat()
                self.entry.async_create_background_task(self.hass, self._async_daily_history(), f"{DOMAIN}_history")
            self.tariff = build_tariff(self.hass, self.conf, now, self.price_profile)
            jobs = {sid: app.job.job_id for sid, app in self.appliances.items() if app.job is not None}
            self._price_sig = price_signature(self.hass, self.conf)
            fetched = await build_solar(self.hass, self.conf)
            # a forecast source that hung, failed or answered nonsense: the plan goes on without it, and says so
            self.solar_failed = list(getattr(fetched, "failed", None) or [])
            solar = self._prepare_solar(self._usable_solar(fetched), now)
            try:
                self._predict_prices(now, solar)
            except Exception:  # noqa: BLE001 - the plan goes on with the known prices
                _LOGGER.exception("Predicting the prices failed")
            for ch in self.chargers.values():
                ch.connected = ch.adapter.connected()
            await self.extras.async_before_plan(now)
            surcharge = self.extras.surcharge(now, self.tariff, now + 5 * 86400)
            cfg = PlannerConfig(
                surcharge=surcharge,
                slot_s=_f(self.conf, CONF_SLOT_MINUTES) * 60, max_horizon_s=_f(self.conf, CONF_HORIZON_H) * 3600,
                battery_first=self.battery_first(), car_goal_first=bool(self.conf.get(CONF_CAR_GOAL_FIRST, True)),
                solar_free=(self.profiles.solar_value or self.conf.get(CONF_SOLAR_VALUE)) == SOLAR_SELF,
                ahead_s=_f(self.conf, CONF_PRICE_PREDICT_H) * 3600 if getattr(self.tariff, "forecast_from", None) else 0.0,
            )
            spec = self._battery_spec()
            # how much reserve to plan with: from the prices ahead (only matters with a battery)
            self.consumption.reserve_q = self._reserve_quantile(now) if spec is not None else None
            # the battery has not reported yet (e.g. right after a restart): plan again as soon as it does
            self._plan_without_battery = self.battery is not None and spec is None
            # a fixed snapshot for the executor: the history and settings may change while it computes
            args = (now, self.tariff, copy.deepcopy(self.consumption), solar, self.grid, spec,
                    self._ev_inputs(now), self._appliance_inputs(now), cfg)
            result: PlanResult
            result, need = await self.hass.async_add_executor_job(self.extras.make_plan, args, self._flex_inputs(now))
        except Exception as err:  # noqa: BLE001
            _LOGGER.exception("Planning failed")
            self.plan_error = str(err)
            return
        finally:
            self._planning = False
            self._plan_done.set()
            self.last_plan_t = time.time()
            self.plan_runs += 1
            self._end("plan")
        if self._stopping:
            return  # unloaded meanwhile: this result belongs to nothing any more
        self.extras.after_plan(time.time(), need)
        self.plan = result
        self.plan_error = None if result.valid else result.reason
        self._remember_plan(result, time.time())
        self._apply_plan(result, jobs)
        self._notify()

    def _begin(self, step: str) -> None:
        self.busy = {"step": step, "since": time.time(), "expected_s": self._step_s.get(step)}
        self._notify()

    def _end(self, step: str) -> None:
        if self.busy is None or self.busy.get("step") != step:
            return
        took = time.time() - self.busy["since"]
        old = self._step_s.get(step)
        self._step_s[step] = round(took if old is None else 0.5 * old + 0.5 * took, 2)
        self.busy = None
        self._notify()

    def _remember_plan(self, plan: PlanResult, now: float) -> None:
        """Keep, per coming quarter, what this plan intends: for the look-back of plan against reality."""
        if not plan.valid:
            return
        bat = plan.battery if plan.battery and plan.battery.valid else None
        disp = {d.start: d for d in (bat.dispatch if bat else [])}
        for sl in plan.slots:
            key = int(sl.start)
            if key % 900 or sl.start < now:
                continue  # only whole quarters that have not begun
            d = disp.get(sl.start)
            snap = {
                "h": round(sl.expected_w if sl.expected_w is not None else sl.loads.get("house", 0.0)),
                "ip": round(sl.import_price, 5),
                "g": round(d.grid_w) if d else round(sl.load_w + sl.fixed_load_w - sl.solar_w),
            }
            if d:
                snap.update({"b": round(d.battery_w), "soc": round(d.soc, 1), "a": d.action})
            self._plan_first.setdefault(key, {**snap, "t": int(now)})
            self._plan_last[key] = snap
        self._prune_plans(now)

    def _prune_plans(self, now: float) -> None:
        cutoff = now - 48 * 3600
        for store in (self._plan_first, self._plan_last):
            for k in [k for k in store if k < cutoff]:
                del store[k]

    def _apply_plan(self, plan: PlanResult, jobs: dict[str, str] | None = None) -> None:
        """The plan to the devices. ``jobs``: the runs it was made for (one asked for meanwhile waits for its own)."""
        for load in self.loads.values():
            fp = plan.flex.get(load.subentry_id)
            if fp is None:
                load.levels, load.planned_s, load.shortfall_s = [], 0.0, 0.0
                continue
            load.levels = [(s.start, s.end, lv) for s, lv in zip(plan.slots, fp.levels)]
            load.planned_s, load.shortfall_s = fp.planned_s, fp.shortfall_s
            load.temps = [(s.start, t) for s, t in zip(plan.slots, fp.temps)]
        for ch in self.chargers.values():
            evp = plan.ev.get(ch.subentry_id)
            if ch.v2x is not None:
                ch.v2x.apply_plan(plan.slots, plan.v2x.get(ch.subentry_id))
            if evp is None:
                ch.plan_power, ch.planned_kwh, ch.shortfall_kwh, ch.next_start = [], 0.0, 0.0, None
                continue
            ch.plan_power = [(s.start, s.end, w) for s, w in zip(plan.slots + plan.ahead, evp.power_by_slot) if w > 0]
            ch.planned_kwh, ch.shortfall_kwh = evp.energy_kwh, evp.shortfall_kwh
            ch.next_start = ch.plan_power[0][0] if ch.plan_power else None
        for app in self.appliances.values():
            job = app.job
            if job is None or job.status != JOB_WAITING or (jobs is not None and jobs.get(app.subentry_id) != job.job_id):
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
    def _restore_pv(self, data: dict) -> None:
        """The solar limit kept from before a restart, for the actuator it was taken from only."""
        self.pv_limited = bool(data.get("pv_limited", False))
        self.pv_restore = data.get("pv_restore") if self.pv_limited else None
        self.pv_restore_for = data.get("pv_restore_for") if self.pv_limited else None
        if self.pv_limited:
            # a give-back belongs to the actuator it was taken from: another entity or unit (a replaced inverter)
            # or a record without that identity gets no write; the user sees the inverter as it is
            ent = self.conf.get(CONF_PV_LIMIT_ENTITY)
            st = self.hass.states.get(ent or "")
            unit = str(st.attributes.get("unit_of_measurement") or "W") if st is not None else None
            mine = self.pv_restore_for or {}
            if (not ent or mine.get("entity") != ent
                    or (mine.get("unit") is not None and unit is not None and mine.get("unit") != unit)):
                _LOGGER.warning("A solar limit kept for %s is not given back to %s: another actuator",
                                mine.get("entity") or "an unknown inverter", ent or "none")
                self.pv_limited, self.pv_restore, self.pv_restore_for = False, None, None

    async def _restore(self) -> None:
        data = await self.store.async_load() or {}
        self.active = bool(data.get("active", False))
        self.savings_total = float(data.get("savings_total", 0.0))
        # older versions counted only the battery
        self.savings_battery = float(data.get("savings_battery", self.savings_total))
        self.savings_solar = float(data.get("savings_solar", 0.0))
        self.savings_total = self.savings_battery + self.savings_solar
        self.history = [x for x in data.get("history") or [] if x.get("s", 0) > time.time() - 48 * 3600]
        self._restore_running_quarter(data.get("hist_now"))
        self.ledger.restore(data.get("ledger") or {})
        self.remember_names()
        self.ledger.restore_hours(await self.day_store.async_load() or {})
        tz_day = lambda ts: dt_util.as_local(dt_util.utc_from_timestamp(ts)).date().isoformat()  # noqa: E731
        tz_hour = lambda ts: dt_util.as_local(dt_util.utc_from_timestamp(ts)).hour  # noqa: E731
        self.ledger.seed(self.history, tz_day, tz_hour)
        self.ledger.seed_hours(self.history, tz_day, tz_hour)
        self.pv_peak_w = float(data.get("pv_peak_w", 0.0))
        self._restore_pv(data)
        self.response_results = dict(data.get("response_results") or {})
        plans = data.get("plans") or {}
        self._plan_first = {int(k): v for k, v in (plans.get("first") or {}).items()}
        self._plan_last = {int(k): v for k, v in (plans.get("last") or {}).items()}
        self._prune_plans(time.time())
        auto = data.get("autoconf") or {}
        self._lag_saved = auto.get("lags") or {}
        for key, learner in self.lag_learners.items():
            learner.restore(self._lag_saved.get(key))
        self.house_judge.restore(auto.get("house"))
        for key, fc in self.price_fc.items():
            fc.restore((data.get("price_fc") or {}).get(key))
        tune = data.get("tuning") or {}
        self.self_tuning = bool(tune.get("enabled", True))
        self._step_s = {k: float(v) for k, v in (data.get("step_s") or {}).items() if isinstance(v, (int, float))}
        self.notifier.restore(data.get("notify"))
        self.notices.restore(data.get("notices"))
        # addresses looked up are kept only while a charger has the consent to look them up
        self._geo = {str(k): v for k, v in (data.get("geo") or {}).items()} if any(
            c.conf.get(CONF_EV_CALENDAR_GEOCODE) for c in self.chargers.values()) else {}
        self._apply_consumption()
        # what was learned of another battery (replaced: removed and added again) does not apply to this one; saved
        # before this was kept (no id): it is this battery's
        same = tune.get("battery_id") in (None, self._battery_key())
        if self.battery is not None and self.battery.tuner is not None and same:
            self.battery.tuner.restore(tune.get("loop") or {})
            self.battery.energy.restore(tune.get("battery_energy") or {})
            self.battery.roundtrip.restore(tune.get("battery_roundtrip") or {})
            chk = tune.get("checks") or {}
            self.grid_check.restore(chk.get("grid") or {})
            self.battery.sign_check.restore(chk.get("battery_power") or {})
            self.battery.sp_check.restore(chk.get("setpoint") or {})
            self._apply_gains()
        for sid, ch in self.chargers.items():
            ch.full_ratio.restore((tune.get("chargers") or {}).get(sid) or {})
            ch.check.restore(((tune.get("checks") or {}).get("chargers") or {}).get(sid) or {})
        for sid, fl in self.loads.items():
            fl.power.restore((tune.get("loads") or {}).get(sid) or {})
        if self.battery is not None:
            b = data.get("battery", {})
            self.battery.mode = b.get("mode", MODE_AUTO)
            # changes made on the dashboard win, until the settings form changes the same values
            if b.get("trade_conf") == self._trade_conf():
                self.battery.trading = bool(b.get("trading", self.battery.trading))
                self.battery.trade_margin = float(b.get("trade_margin", self.battery.trade_margin))
                self.battery.trade_reserve = float(b.get("trade_reserve", self.battery.trade_reserve))
            mode = EFF_MODE_ROUNDTRIP if b.get("eff_mode") == "curve" else b.get("eff_mode")  # "curve": see below
            mode = mode if mode in EFF_MODES else EFF_MODE_INTERNET
            if not same:
                b = {}  # another battery than these were measured of: its health, its tests, what its energy cost
                self.battery.test = None
            self.battery.test_results = dict(b.get("test_results") or {})
            # the separate charge and discharge test is gone: the round trip per power it measured stays
            old = self.battery.test_results.pop("curve", None)
            if old and old.get("points") and KIND_ROUNDTRIP not in self.battery.test_results:
                self.battery.test_results[KIND_ROUNDTRIP] = {
                    k: v for k, v in old.items() if k not in ("matrix", "curves", "agreement")} | {"kind": KIND_ROUNDTRIP}
            if b.get("test") and b["test"].get("kind", KIND_ROUNDTRIP) == KIND_ROUNDTRIP:
                try:
                    self.battery.test = EfficiencyTest.from_dict(b["test"], time.time())
                except (TypeError, ValueError, KeyError):
                    _LOGGER.warning("Could not restore the unfinished battery test")
            self.battery.test_pct = float(b.get("test_pct") or TEST_PCT)
            self.battery.health.restore(b.get("health") or {})
            pc = b.get("plug_check") or {}
            if pc.get("entity") == self.battery.conf.get(CONF_AC_POWER):  # judged again for another plug
                self.battery.plug_check.restore(pc)
            self.battery.eff_mode = mode
            try:
                self.battery.eff_table = check_roundtrip_table([(w, v * 100) for w, v in b.get("eff_table") or []])
            except (TypeError, ValueError, IndexError):
                self.battery.eff_table = []
            self.battery.eff_learning = bool(b.get("eff_learning", True))
            self.battery.sold = bool(b.get("sold", False))
            self.battery.buffer = None
            led = b.get("ledger") or {}
            self.battery.ledger = ChargeCostLedger(led.get("energy_kwh", 0.0), led.get("cost", 0.0))
        for m in self.fleet.members if self.fleet is not None else ():
            m.enabled = m.subentry_id not in (data.get("batteries_off") or [])
        self.solar_learner.restore(data.get("solar_learn") or {})
        self.solar_sources.restore(data.get("solar_sources") or {})
        for sid, v in self.vehicles.items():
            saved = (data.get("vehicles") or {}).get(sid) or {}
            v.soc.restore(saved.get("soc") or {})
            v.range.restore(saved.get("range") or {})
            v.values = saved.get("values") if isinstance(saved.get("values"), dict) else None
            v.stop_soc = float(saved["stop_soc"]) if saved.get("stop_soc") else None
        for sid, ch in self.chargers.items():
            c = (data.get("chargers") or {}).get(sid, {})
            ch.mode = c.get("mode", ch.mode)
            if ch.mode == EV_MODE_MIN_SOLAR:
                ch.mode = EV_MODE_SMART  # this mode is gone
            # a value changed on the dashboard wins, until the settings form changes that same value
            form = c.get("form") if isinstance(c.get("form"), dict) else None
            now_form = self._charger_form(ch)
            ch.form = now_form
            if form is None or form.get("target_soc") == now_form["target_soc"]:
                ch.target_soc = c.get("target_soc", ch.target_soc)
            ch.min_soc = c.get("min_soc", ch.min_soc)
            ch.energy_target_kwh = c.get("energy_target_kwh", ch.energy_target_kwh)
            ch.max_current_a = float(c.get("max_current_a") or 0.0)
            ch.paused = bool(c.get("paused", False))
            ch.overdue = bool(c.get("overdue", False))
            ch.charge_on = bool(c.get("charge_on", False))
            ch.own_stop_soc = float(c["stop_soc"]) if c.get("stop_soc") else None
            ch.car_stop.done_t = float(c.get("car_done_t") or 0.0)
            ch.car_stop.done = ch.car_stop.done_t > 0
            ch.start_lag_s = float(c["start_lag_s"]) if c.get("start_lag_s") else None
            ch.own_range.restore(c.get("range") or {})
            ch.reactions.restore(c.get("reaction") or {}, legacy_key=reaction_key(None, ch.phases))
            ch.price_cap = float(c.get("price_cap") or 0.0)
            ch.priority_kwh = float(c.get("priority_kwh") or 0.0)
            ch.session_kwh = float(c.get("session_kwh") or 0.0)
            ch.was_connected = bool(c.get("was_connected", False))
            self._apply_charger_max(ch)
            if c.get("departure") and (form is None or form.get("departure") == now_form["departure"]):
                ch.departure = _parse_time(c["departure"], "07:00:00")
            if c.get("departure_day") in DEPARTURE_DAYS:
                ch.departure_day = c["departure_day"]
            ch.departure_at = c.get("departure_at")
            ch.session_cost = float(c.get("session_cost") or 0.0)
            ch.session_solar_kwh = float(c.get("session_solar_kwh") or 0.0)
            ch.session_start = c.get("session_start")
            ch.target_km = float(c.get("target_km") or 0.0)
            ch.target_unit = c.get("target_unit") if c.get("target_unit") in TARGET_UNITS else TARGET_PERCENT
            ch.goal_source = c.get("goal_source") if c.get("goal_source") in GOAL_SOURCES else GOAL_CALENDAR
            ch.session_prices = [(float(t), float(p)) for t, p in (c.get("session_prices") or [])][-3000:]
            ch.remind_day = c.get("remind_day")
            ch.surplus_day = c.get("surplus_day")
            ch.own_soc.restore(c.get("soc") or {})
            car = self.vehicles.get(c.get("car") or "")
            if car is not None and car.charger_id == sid:
                ch.car, ch.soc = car, car.soc
            ch.car_manual = c.get("car_manual") if c.get("car_manual") in self.vehicles else None
            ch.own_values = c.get("own_values") if isinstance(c.get("own_values"), dict) else None
            ch.values_of = c.get("values_of")
            ch.phase_auto = bool(c.get("phase_auto", True))
            if ch.v2x is not None and isinstance(c.get("v2x"), dict):
                ch.v2x.restore(c["v2x"])
            owner = self.vehicles.get(ch.values_of or "")
            if ch.values_of and (owner is None or not owner.own_settings):
                ch.load_values(ch.own_values)  # that car is gone, or keeps no settings of its own any more
                ch.values_of = None
                self._apply_charger_max(ch)
            elif ch.values_of is None and ch.car is not None and ch.car.own_settings:
                self._car_values(ch, ch.car)  # switched on in its settings while it is here
            trip = c.get("trip")
            if isinstance(trip, dict) and isinstance(trip.get("at"), (int, float)) and trip["at"] > time.time():
                ch.trip = trip  # until the calendar is read again (trip_checked is 0: at the first tick)
            last = self.vehicles.get(c.get("last_car") or "") or ch.car
            if last is not None and last.charger_id == sid:
                ch.last_car = last
        for sid, app in self.appliances.items():
            a = (data.get("appliances") or {}).get(sid, {})
            if a.get("job"):
                app.job = Job.from_dict(a["job"])
            app.learned.runs = a.get("learned", [])
            # changed on the dashboard: until the settings form changes it
            if a.get("auto_schedule_conf") in (None, bool(app.conf.get(CONF_AUTO_SCHEDULE))):
                app.auto_schedule = a.get("auto_schedule", app.auto_schedule)
            app.last_ready = bool(a.get("last_ready", False))
            if a.get("finish_by"):
                app.finish_by = dt_util.parse_datetime(a["finish_by"])
        for sid, load in self.loads.items():
            fl = (data.get("loads") or {}).get(sid, {})
            form = fl.get("form") if isinstance(fl.get("form"), dict) else None
            load.form = {"comfort": load.comfort, "daily_hours": load.daily_hours}
            if fl.get("comfort") is not None and (form is None or form.get("comfort") == load.form["comfort"]):
                load.comfort = float(fl["comfort"])
            if fl.get("daily_hours") is not None and (form is None or form.get("daily_hours") == load.form["daily_hours"]):
                load.daily_hours = float(fl["daily_hours"])
            load.enabled = bool(fl.get("enabled", True))
            if fl.get("period_end") and fl["period_end"] > time.time():
                load.period_end, load.run_today_s = fl["period_end"], float(fl.get("run_today_s", 0.0))
            load.restored = bool(fl.get("restored", True))
            load.held = fl.get("held") if isinstance(fl.get("held"), dict) else None
            load.before_target = fl.get("before_target")
        self.profiles.restore(data.get("profile"))

    @staticmethod
    def _charger_form(ch: ChargerRuntime) -> dict:
        """What the settings form gives these values, before the dashboard's own are put over them."""
        return {"target_soc": ch.target_soc, "departure": ch.departure.isoformat()}

    def _data(self) -> dict:
        return {
            "active": self.active,
            "profile": self.profiles.to_dict(),
            "step_s": self._step_s,
            "notify": self.notifier.to_dict(),
            "notices": self.notices.to_dict(),
            "geo": dict(list(self._geo.items())[-200:]),
            "savings_total": self.savings_total, "savings_battery": self.savings_battery, "savings_solar": self.savings_solar,
            "history": self.history,
            # the quarter running now: after a restart in the same quarter it goes on, an older one is finished
            "hist_now": copy.deepcopy(self._hist) if self._hist is not None else None,
            "ledger": self.ledger.to_dict(),
            "pv_peak_w": self.pv_peak_w,
            "pv_limited": self.pv_limited,
            "pv_restore": self.pv_restore,
            "pv_restore_for": self.pv_restore_for,
            "response_results": self.response_results,
            "plans": {"first": {str(k): v for k, v in self._plan_first.items()},
                      "last": {str(k): v for k, v in self._plan_last.items()}},
            "autoconf": {"lags": {k: v.to_dict() for k, v in self.lag_learners.items()}, "house": self.house_judge.to_dict()},
            "price_fc": {k: v.to_dict() for k, v in self.price_fc.items() if v.hours},
            "tuning": {
                "enabled": self.self_tuning,
                "battery_id": self._battery_key(),  # what was learned is of this battery
                "loop": self.battery.tuner.to_dict() if self.battery and self.battery.tuner else {},
                "battery_energy": self.battery.energy.to_dict() if self.battery else {},
                "battery_roundtrip": self.battery.roundtrip.to_dict() if self.battery else {},
                "checks": {"grid": self.grid_check.to_dict(),
                           "battery_power": self.battery.sign_check.to_dict() if self.battery else {},
                           "setpoint": self.battery.sp_check.to_dict() if self.battery else {},
                           "chargers": {sid: ch.check.to_dict() for sid, ch in self.chargers.items()}},
                "chargers": {sid: ch.full_ratio.to_dict() for sid, ch in self.chargers.items()},
                "loads": {sid: fl.power.to_dict() for sid, fl in self.loads.items()},
            },
            "battery": {"mode": self.battery.mode, "trading": self.battery.trading,
                        "test_results": self.battery.test_results, "test_pct": self.battery.test_pct,
                        "test": self.battery.test.to_dict() if self.battery.test and self.battery.test.active else None,
                        "plug_check": {**self.battery.plug_check.to_dict(), "entity": self.battery.conf.get(CONF_AC_POWER)},
                        "health": self.battery.health.to_dict(),
                        "eff_mode": self.battery.eff_mode, "eff_learning": self.battery.eff_learning,
                        "eff_table": [[w, v] for w, v in self.battery.eff_table],
                        "trade_margin": self.battery.trade_margin, "trade_reserve": self.battery.trade_reserve,
                        "trade_conf": self._trade_conf(), "sold": self.battery.sold,
                        "ledger": self.battery.ledger.as_dict()} if self.battery else {},
            "batteries_off": [m.subentry_id for m in self.fleet.members if not m.enabled] if self.fleet else [],
            "chargers": {
                sid: {"mode": ch.mode, "form": ch.form, "target_soc": ch.target_soc, "min_soc": ch.min_soc,
                      "energy_target_kwh": ch.energy_target_kwh, "departure": ch.departure.isoformat(),
                      "departure_day": ch.departure_day, "departure_at": ch.departure_at,
                      "session_cost": ch.session_cost, "session_solar_kwh": ch.session_solar_kwh, "session_start": ch.session_start,
                      "max_current_a": ch.max_current_a, "price_cap": ch.price_cap, "priority_kwh": ch.priority_kwh,
                      "session_kwh": ch.session_kwh, "was_connected": ch.was_connected, "paused": ch.paused, "overdue": ch.overdue, "charge_on": ch.charge_on,
                      "stop_soc": ch.own_stop_soc, "car_done_t": ch.car_stop.done_t if ch.car_stop.done else None,
                      "start_lag_s": ch.start_lag_s, "range": ch.own_range.to_dict(),
                      "soc": ch.own_soc.to_dict(), "car": ch.car.subentry_id if ch.car else None,
                      "last_car": ch.last_car.subentry_id if ch.last_car else None,
                      # the calendar's next trip: known at once after a restart (read again soon after)
                      "trip": ch.trip if ch.trip and ch.trip.get("at") else None,
                      "reaction": ch.reactions.to_dict(), "target_km": ch.target_km, "target_unit": ch.target_unit,
                      "goal_source": ch.goal_source, "car_manual": ch.car_manual, "values_of": ch.values_of,
                      "own_values": ch.own_values, "phase_auto": ch.phase_auto,
                      "v2x": ch.v2x.to_dict() if ch.v2x is not None else None,
                      "session_prices": [[round(t, 1), p] for t, p in ch.session_prices], "remind_day": ch.remind_day,
                      "surplus_day": ch.surplus_day}
                for sid, ch in self.chargers.items()
            },
            "vehicles": {sid: {"soc": v.soc.to_dict(), "range": v.range.to_dict(), "values": v.values, "stop_soc": v.stop_soc} for sid, v in self.vehicles.items()},
            "solar_learn": self.solar_learner.to_dict(),
            "solar_sources": self.solar_sources.to_dict(),
            "appliances": {
                sid: {"job": app.job.to_dict() if app.job else None, "learned": app.learned.runs,
                      "auto_schedule": app.auto_schedule, "auto_schedule_conf": bool(app.conf.get(CONF_AUTO_SCHEDULE)), "last_ready": app.last_ready,
                      "finish_by": app.finish_by.isoformat() if app.finish_by else None}
                for sid, app in self.appliances.items()
            },
            "loads": {
                sid: {"form": fl.form, "comfort": fl.comfort, "daily_hours": fl.daily_hours, "enabled": fl.enabled,
                      "period_end": fl.period_end, "run_today_s": round(fl.run_today_s), "restored": fl.restored,
                      "before_target": fl.before_target, "held": fl.held}
                for sid, fl in self.loads.items()
            },
        }

    @callback
    def _schedule_save(self) -> None:
        if self._stopping:
            return  # the last save is made by the stop itself: a later one would write over the next start's
        self.store.async_delay_save(self._data, 10)

    async def _save(self) -> None:
        await self.store.async_save(self._data())
        await self._save_days(force=True)
        await self.extras.async_save(force=True)

    async def _save_days(self, force: bool = False) -> None:
        """The hours of the days: at most every 15 minutes (and when stopping)."""
        if not self.ledger.hours_changed or (not force and time.time() - self._days_saved < 900):
            return
        self.ledger.hours_changed = False
        self._days_saved = time.time()
        await self.day_store.async_save(self.ledger.hours_dict())

    async def _async_save_periodic(self, _now: datetime | None = None) -> None:
        local = dt_util.now()
        if local.hour != self._counter_hour and local.minute >= 10:  # the hour's statistics are in by then
            self._counter_hour = local.hour
            try:
                await self._fill_battery_counter_hours()
            except Exception:  # noqa: BLE001 - the next hour tries again
                _LOGGER.exception("Reading the battery counters failed")
        self._schedule_save()
        await self._save_days()
        await self.extras.async_save()

    # ------------------------------------------------------------- setters used by entities/services
    async def async_set_active(self, active: bool) -> None:
        self.active = active
        if not active:
            # leave devices in a neutral state, after a control step that is still busy (it may write once more)
            async with self._tick_lock:
                self._pv_release_n = 0
                await self._stop_battery()
                await self._stop_giving(STOP_WAIT_S)
                await self._restore_thermostats()
                try:
                    await self._leave_switches()
                except Exception as err:  # noqa: BLE001 - the inverter must still get its power back
                    _LOGGER.warning("Switching a device off failed: %s", err)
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
            ch.last_deadline, ch.overdue = None, False
        elif "departure_day" in values or "departure" in values:
            ch.departure_at = None  # 'a day later' counts from the next departure time, as now set
            ch.last_deadline, ch.overdue = None, False
            self.charger_deadline(ch, time.time())
        elif {"mode", "goal_source"} & values.keys():
            ch.last_deadline, ch.overdue = None, False  # the departure that passed was of the choice before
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
        if values.get("enabled") is False and not load.adapter.is_switch and self.active and not load.restored:
            await self._give_back(load)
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
            job.finish_by = fb.timestamp()
        self.request_replan()
        self._schedule_save()
        self._notify()
