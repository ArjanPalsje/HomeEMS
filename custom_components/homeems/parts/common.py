"""What the parts of the runtime share: constants, small helpers and the state kept per device."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, time as dtime, timedelta
import logging
import math
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from ..adapters.appliance import ApplianceAdapter
from ..adapters.battery import BatteryAdapter
from ..adapters.charger import ChargerAdapter
from ..adapters.flexload import FlexLoadAdapter
from ..const import (
    CONF_EV_SUN_BACK_S, CONF_EV_SUN_CURVE, CONF_EV_SUN_MODE,
    CONF_EV_HARD_LIMIT, CONF_EV_HARD_LIMIT_TRIP, KIND_COOLING, CONF_SUN_ONLY, CONF_SURPLUS_TEMP, CONF_SURPLUS_OFFSET,
    CONF_LEGIONELLA, CONF_LEGIONELLA_TEMP, CONF_LEGIONELLA_HOLD_MIN, CONF_LEGIONELLA_DAYS, KIND_HOT_WATER, CONF_EV_CALENDAR,
    CONF_EV_CALENDAR_URL, CONF_EV_TRIP_RESERVE_KM, CONF_EV_CONSUMPTION, TARGET_KM, TARGET_PERCENT, GOAL_CALENDAR,
    DEPARTURE_DATE, DEPARTURE_NEXT, CONF_CHARGER_PHASES, CONF_CHARGER_POWER, CONF_CHARGER_ENERGY, CONF_DURATION_MIN,
    CONF_ENERGY_KWH, CONF_EV_EFFICIENCY, CONF_LEARN, CONF_PROFILE_SHAPE, DEFAULTS, CONF_LEARN_SEPARATE,
    CONF_ENERGY_ENTITY, CONF_VEHICLE_OWN_SETTINGS, CONF_VEHICLE_PLUG_ENTITY, CONF_BOOST_OFFSET, CONF_ECO_OFFSET,
    CONF_BATTERY_POWER, CONF_BATTERY_POWER_INVERT, CONF_CHARGE_POWER, CONF_DISCHARGE_POWER,
    CONF_HYSTERESIS, CONF_MAX_TEMP, CONF_MIN_TEMP, CONF_RATED_POWER_W, CONF_SURPLUS_W, CONF_USE_SURPLUS, EFF_MODE_INTERNET,
)
from ..core.appliance import JOB_IDLE, Job, JobTracker, LearnedProfile, RunProfile
from ..core.battery_control import MODE_AUTO, BatteryDecision, ChargeCostLedger, SteadyRoom, ZeroGridController
from ..core.autotune import LoopTuner, PowerLearner
from ..core.battery_health import BatteryHealth
from ..core.battery_learning import BatteryEnergyLearner, PlugDirectionCheck, RoundTripLearner
from ..core.bridge import BatteryBridge
from ..core.grid_guard import GridGuard
from ..core.guard_refill import ChargePause, GuardRefill
from ..core.sensor_check import BatterySignCheck, ChargerCheck, SetpointCheck
from ..core.flexload import (
    LEVEL_LEGIONELLA, LEVEL_NORMAL, LEVEL_OFF, LEVEL_SURPLUS, THERMAL_KINDS, SwitchState, ThermalSettings,
    target_temperature,
)
from ..core.legionella import LegionellaGuard
from ..core.ev import (
    EV_MODE_SMART, CurrentController, ReactionLearner, ReactionLearners, SessionEnergy, SocEstimator, CarRange,
    CarStop, DrawLimit, SunBridge, SunHold, SunSurplus, SUN_MODES, SUN_PURE, SUN_STANDARD, reaction_key,
)
from ..core import trips as trip_calc
from ..v2x import ChargerV2X
from ..core.phases import PhaseSwitcher
from ..core.measurement import SignalBuffer
from ..core.efficiency_test import TEST_PCT, EfficiencyTest


_LOGGER = logging.getLogger(__name__)


def house_rows(required: str, add: list[str], sub: list[str],
               stats: dict[str, dict[float, float]]) -> list[tuple[float, float]]:
    """Hourly house use from hourly means: the sum of ``add`` minus ``sub``. ``required`` (the grid, or the house
    sensor) must have the hour; another sensor without it counts as 0: a solar inverter is unavailable at night, and a
    sensor added later has no history yet, which must not throw away the hours the grid did measure. Unless more went to
    the grid than the others brought: then the one without a value did give something (an inverter that was out by day),
    and what the house used is not known."""
    rows = []
    for ts in stats.get(required, {}):
        total = sum(stats.get(ent, {}).get(ts, 0.0) for ent in add) - sum(stats.get(ent, {}).get(ts, 0.0) for ent in sub)
        if total < -100 and any(ts not in stats.get(ent, {}) for ent in add):
            continue
        rows.append((ts, max(0.0, total)))
    return rows


def battery_power_terms(conf: dict) -> list[tuple[str, int]]:
    """The sensors a battery's power is made of, each with its sign for + = charging: one signed sensor (inverted:
    + = discharging), or separate ones for charging and discharging."""
    if conf.get(CONF_BATTERY_POWER):
        return [(conf[CONF_BATTERY_POWER], -1 if conf.get(CONF_BATTERY_POWER_INVERT) else 1)]
    return [(conf[key], sign) for key, sign in ((CONF_CHARGE_POWER, 1), (CONF_DISCHARGE_POWER, -1)) if conf.get(key)]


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
    # compared as real moments: two datetimes of one time zone compare by the clock, which in the hour that comes twice
    # puts a moment of an hour ago still ahead
    if candidate.timestamp() <= now.timestamp():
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
    hole_s: float = 0.0  # how long its power or state of charge was not measured, up to now
    seen_w: float = 0.0  # its power (W, without the sign) when it was last measured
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
    room: SteadyRoom = field(default_factory=SteadyRoom)  # what it may charge with (its own charging counted in)
    phase_rooms: list[SteadyRoom] = field(default_factory=list)  # several batteries: the same per phase, to divide it
    house: SteadyRoom = field(default_factory=SteadyRoom)  # the house's net use without it, for what it may deliver
    house_w: float = 0.0  # ... as it counts in this step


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
    offline_since: float | None = None  # since when the charger does not answer at all (off the network)
    offline: bool = False  # ... long enough to say so
    unknown_since: float | None = None  # since when the charger does not tell whether a car is plugged in
    first_t: float | None = None  # the first control step after the start
    max_current_a: float = 0.0  # the user's limit on the charging current (0: the charger's maximum from the settings)
    paused: bool = False  # paused by hand: no charging until resumed (the mode stays as it was)
    charge_on: bool = False  # charge on by hand, past the (estimated) target, until the car stops taking power
    charge_on_idle_s: float = 0.0  # how long the car has taken nothing while offered current (charging on)
    price_cap: float = 0.0  # charge from the grid only below this import price (0: no limit); priority and sun always
    priority_kwh: float = 0.0  # without a state of charge: this much right after connecting, whatever the price
    session_kwh: float = 0.0  # charged since the car was connected
    # what it cost: grid energy at the import price, sun at the export price it did not earn, the battery's energy at
    # what that cost
    session_cost: float = 0.0
    session_solar_kwh: float = 0.0  # of which from the sun
    session_start: float | None = None  # when the car was connected
    was_connected: bool = False
    wanted_a: float = 0.0
    current_a: float = 0.0
    connected: bool = False
    reason: str = ""
    planned_kwh: float = 0.0
    planned_cost: float | None = None  # what the plan's charging costs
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
    held_from_a: float | None = None  # a change held back by the write interval: the current the charger still has
    start_sent_t: float | None = None  # when HomeEMS last started it from a pause, until the car draws power
    start_lag_s: float | None = None  # how long the car took to draw power after a start (learned)
    draw_t: float | None = None  # when the car last drew power
    device_max_a: float | None = None  # the highest current the charger's setting takes now
    settle_t: float | None = None  # from when CARD_SETTLE_S counts (None: from the start of the session)
    plug_seen: bool = False  # a car was plugged in at the last look, also while the grid meter is gone
    tag_held: str | None = None  # the tag (card) of this charging session, also once the charger no longer shows it
    tag_hides: bool = False  # it has charged on without showing the card that was held to it: showing none says nothing
    tag_wait_t: float | None = None  # plugged in, and the charger has no tag (card) for it: since when
    tag_missing: bool = False  # ... for so long that it waits for one
    car_stop: CarStop = field(default_factory=CarStop)  # the car stopped charging by itself
    draw_limit: DrawLimit = field(default_factory=DrawLimit)  # it takes less than it is offered
    own_stop_soc: float | None = None  # where the charger's own car did so the last time (its own limit)
    sun: SunSurplus = field(default_factory=SunSurplus)  # the surplus it follows, without the blips
    sun_bridge: SunBridge = field(default_factory=SunBridge)  # hybrid: too little sun, filled up from the grid
    sun_hold: SunHold = field(default_factory=SunHold)  # the sun is this car's, not the home battery's
    sun_run: bool = False  # it charges on the sun: a dip is waited out (the stop delay), also when all of it is gone
    limitation: str | None = None  # why the charger cannot do what HomeEMS decided (e.g. it cannot pause)
    adopted: bool = False  # the charging going on at start (a restart, a reload) taken over
    base_response_s: float = 0.0  # the reaction time from the settings (plus the measuring delay)
    reactions: ReactionLearners = field(default_factory=ReactionLearners)  # per car: the reaction seen in control
    session_energy: SessionEnergy = field(default_factory=SessionEnergy)  # this session's kWh (meter, else power)
    power_jump_t: float = -1e9  # when its power last jumped (a car starting or stopping)
    last_power_w: float | None = None
    # the calendar and the feed: the events of the last time each could be read (used while it cannot)
    trip_events: dict[str, list[dict]] = field(default_factory=dict)
    unplugged_t: float | None = None  # when the car was unplugged (None: plugged in, or not seen leaving)
    last_deadline: float | None = None  # the departure planned for (smart mode)
    had_enough: bool = False  # the car had the state of charge that departure asked for
    overdue: bool = False  # that departure passed with the car still plugged in and not full: charge on now
    # the last moment to begin at full power to be ready in time: without a plan (no prices) it charges from then on
    latest_start: float | None = None
    plan_for: tuple | None = None  # the mode and the session ``plan_power`` was made for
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
        self.departure_at = None
        self.forget_departure()

    def forget_departure(self) -> None:
        """Another departure, goal or car: that the one before passed says nothing any more."""
        self.last_deadline, self.had_enough, self.overdue, self.latest_start = None, False, False, None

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
        cons = _f(self.conf, CONF_EV_CONSUMPTION)  # set on the charger: the form of a car has no such field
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
    def sun_mode(self) -> str:
        """How it follows the solar surplus (see ``core.ev.SUN_MODES``)."""
        mode = str(self.conf.get(CONF_EV_SUN_MODE) or SUN_STANDARD)
        return mode if mode in SUN_MODES else SUN_STANDARD

    def no_sun(self) -> None:
        """It does not charge now (off, paused, unplugged, not known): nothing about the sun goes on."""
        self.sun_run = False
        self.sun_bridge.reset()
        self.sun_hold.reset()

    def sun_delays(self) -> tuple[float, float]:
        """(how long there must be enough sun before it starts, how long it goes on with too little)."""
        c, mode = self.controller.config, self.sun_mode
        if mode == SUN_STANDARD:
            return c.start_delay_s, c.stop_delay_s
        # hybrid: ``sun_bridge`` says when it stops
        return _f(self.conf, CONF_EV_SUN_BACK_S), 0.0 if mode == SUN_PURE else math.inf

    def sun_curve(self) -> list[tuple[float, float]]:
        """Hybrid: how long (s) a shortfall (W) may last."""
        return [(_f(self.conf, w), _f(self.conf, s)) for w, s in CONF_EV_SUN_CURVE]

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
    over_target: float | None = None  # the setpoint it showed when that was written
    shown_target: float | None = None  # what the device made of it (its own rounding)
    written_n: int = 0  # how often that one was written in a row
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
    ours_t: float = 0.0  # when that was sent: its state may still be the one before it
    give_back_t: float = 0.0  # when giving the setpoint back was last tried
    setback: float = 0.0  # a profile: this many degrees less heating, or less cooling
    bridge: BatteryBridge = field(default_factory=BatteryBridge)  # running on surplus with the battery's help
    on_t: float | None = None  # when HomeEMS switched it on (pending in the budget until its power shows)
    open_dt: float = 0.0  # seconds since its last control step (one that was still busy skips some)
    shed_t: float | None = None  # made room on an overloaded connection: since when there is room for it again
    shed_on: bool = False  # it has not shown off yet since
    shed_try_t: float = 0.0
    shed_vain: dict[int, tuple[int, float]] = field(default_factory=dict)  # per phase: how often that did not help it, last
    by_user: bool = False  # on, and somebody else switched it on
    held: dict | None = None  # only on surplus: taken now, with how it was found (see sun_only.py)
    sun_skip: bool = False  # changed by hand while taken: left alone until this surplus is over
    legionella: LegionellaGuard | None = None  # hot water: the weekly hot run, when that is on
    legionella_f: bool = False  # the thermostat is in °F

    @property
    def sun_only(self) -> bool:
        return bool(self.conf.get(CONF_SUN_ONLY))

    @property
    def uses_sun(self) -> bool:
        return self.sun_only or bool(self.conf.get(CONF_USE_SURPLUS))

    @property
    def surplus_threshold_w(self) -> float:
        """The solar surplus (W) it starts on: as set, else its rated power. 0: neither is set, so it never does."""
        return float(self.conf.get(CONF_SURPLUS_W) or self.conf.get(CONF_RATED_POWER_W) or 0)

    @property
    def thermal(self) -> bool:
        return self.kind in THERMAL_KINDS

    @property
    def daily(self) -> bool:
        return self.daily_hours > 0 and not self.sun_only and not (self.thermal and not self.adapter.is_switch)

    @property
    def sun_offset(self) -> float:
        """Degrees further on solar surplus than the device was set to (a device on a switch has no set value)."""
        return 0.0 if not self.thermal or self.adapter.is_switch else max(0.0, float(self.conf.get(CONF_SURPLUS_OFFSET) or 0))

    @property
    def hot_run(self) -> bool:
        return self.legionella is not None and self.legionella.active

    def sun_goal(self) -> tuple[float | None, str | None]:
        """Only on surplus: the setpoint it gets, or why there is none. With degrees to add: from the value the device
        was found with. That value outside the limits set: nothing is known to be safe, so it is left alone."""
        settings, a = self.settings(), self.adapter
        if settings is None:
            return None, "no_comfort_temperature"
        if self.hot_run:
            goal = target_temperature(LEVEL_LEGIONELLA, settings)
        elif not self.sun_offset:
            goal = target_temperature(LEVEL_SURPLUS, settings)
        else:
            found = self.held.get("temp") if self.held is not None else a.device_setpoint()
            if found is None:
                return None, "no_setpoint"
            if settings.min_temp is not None and found < settings.min_temp - 0.05 \
                    or settings.max_temp is not None and found > settings.max_temp + 0.05:
                return None, "outside_limits"
            goal = found + (-self.sun_offset if self.kind == KIND_COOLING else self.sun_offset)
        return (goal if a.is_switch else a.setpoint_for(goal, settings.min_temp, settings.max_temp)), None

    def shows_ours(self, current: float) -> bool:
        """The setpoint it shows is the one HomeEMS wrote, or what the device made of that one."""
        return any(v is not None and abs(current - v) < 0.05 for v in (self.written_target, self.shown_target))

    def by_hand(self, current: float) -> bool:
        """Somebody else set the setpoint it shows since HomeEMS wrote one. Not when it still shows the one of before:
        then the device is slow, or did not take it."""
        return self.written_target is not None and not self.shows_ours(current) \
            and not (self.shown_target is None and self.unmoved(current))

    def unmoved(self, current: float) -> bool:
        """It still shows the setpoint it had when HomeEMS wrote another one."""
        return self.over_target is not None and abs(current - self.over_target) < 0.05

    def see_setpoint(self, now: float, current: float | None) -> None:
        """Remember what the device made of the setpoint HomeEMS wrote (its own rounding). One that did not move may
        have missed it: only after a second try that is its rounding."""
        if current is not None and self.shown_target is None and self.last_write_t \
                and (self.written_n > 1 or not self.unmoved(current)):
            self.shown_target = shown_for(self.written_target, self.over_target, current, now - self.last_write_t)

    def see_switch(self, now: float, on: bool) -> None:
        """Follow the switch as it shows, and who switched it on: HomeEMS a moment ago (or before a restart), or
        somebody else."""
        if on == self.sw.on:
            return
        if on:
            mine = not self.sw.changed_t or self.on_t is not None and now - self.on_t <= SWITCH_CONFIRM_S
            known = self.by_user and not self.sw.changed_t  # on since before a restart, and known to be somebody else's
            self.by_user = known or not (self.ours and mine)
        self.sw.on, self.sw.changed_t = on, now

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
        extra = self.sun_offset if not self.sun_only else 0.0  # taken only on the sun: from the value found (sun_goal)
        surplus = comfort + (-extra if self.kind == KIND_COOLING else extra) if extra else None
        if surplus is None and c.get(CONF_SURPLUS_TEMP) is not None:
            surplus = float(c[CONF_SURPLUS_TEMP])
        # a little more than asked: the water really gets there, also with a thermostat that stops just short of it
        hot = None if self.legionella is None else self.legionella.temp + (4.0 if self.legionella_f else 2.0)
        return ThermalSettings(
            self.kind, comfort, boost_offset=_f(c, CONF_BOOST_OFFSET), eco_offset=_f(c, CONF_ECO_OFFSET),
            min_temp=float(c[CONF_MIN_TEMP]) if c.get(CONF_MIN_TEMP) is not None else None,
            max_temp=float(c[CONF_MAX_TEMP]) if c.get(CONF_MAX_TEMP) is not None else None,
            hysteresis=_f(c, CONF_HYSTERESIS),
            surplus_temp=surplus, legionella_temp=hot,
        )

    def planned_level(self, now: float) -> str:
        for s0, s1, lv in self.levels:
            if s0 <= now < s1:
                return lv
        return LEVEL_OFF if self.daily or self.kind not in THERMAL_KINDS else LEVEL_NORMAL


def shown_for(written: float | None, before: float | None, current: float, since_s: float) -> float | None:
    """What the device made of a setpoint written ``since_s`` ago. A thermostat may round by itself (to whole degrees)
    without telling its step: shortly after the write that is another one than it showed before; one it still shows
    after that time is what it rounds to as well. None: nothing to see (yet)."""
    if written is None or abs(current - written) >= 1:
        return None
    if abs(current - written) < 0.05:
        return current
    unmoved = before is not None and abs(current - before) < 0.05
    return current if unmoved == (since_s > THERMO_CONFIRM_S) else None


def legionella_guard(kind: str | None, conf: dict) -> LegionellaGuard | None:
    if kind != KIND_HOT_WATER or not conf.get(CONF_LEGIONELLA):
        return None
    return LegionellaGuard(_f(conf, CONF_LEGIONELLA_TEMP) or 60.0, max(1.0, _f(conf, CONF_LEGIONELLA_HOLD_MIN)) * 60,
                           max(1.0, _f(conf, CONF_LEGIONELLA_DAYS)) * 86400)


# ======================================================================= runtime


SHOWS_S = 120.0  # a switch shows a command within this
CAR_HAS_ENOUGH = ("target_reached", "hard_limit", "full", "car_full")  # a charger's reasons to give it no more
CHARGER_JUMP_W = 1000.0  # a change of a charger's power this large is a car starting or stopping
LEAVE_RETRY_S = 60.0  # control is off: a battery that did not confirm its stop (or a charger) is asked again after this
LEAVE_RETRY_MAX_S = 600.0  # ... each time a minute longer, up to this
GRID_GRACE_S = 20.0  # grid meter gone: the devices hold their last setting this long before the safe state
GRID_START_S = 60.0  # ... and after a start this long for its first value (Home Assistant is still starting it)
BAT_SOC_STALE_S = 1800.0  # a state of charge not reported again (not even unchanged) for this long is unknown
BAT_SOC_GRACE_S = 60.0  # battery state of charge gone: the battery holds this long before it goes to 0 W
BAT_PLAN_SOC_KEEP_S = 900.0  # and the plan goes on with the last known one this long
TAG_MISSING_S = 120.0  # plugged in without a tag (card) this long: the charger waits for one
TAG_AGAIN_S = 600.0  # ... with a card held to it in this session already: asked again only after this long
CARD_LOST_S = 60.0  # the charger itself says it waits for a card again, with one held to it in this session: told after this (looked at
# once a minute)
# a charger that asks for a card: no start this soon after plugging in. A go-e whose car started within 40 s lost the
# card in 6 of 7 sessions and waited for it all night; the sessions that started later never did (seen in the history of
# one charger; why it does that is not known)
CARD_SETTLE_S = 120.0
PLUG_FLICKER_S = 10.0  # unplugged no longer than this, and the card never gone: the same car
TAG_BEFORE_PLUG_S = 300.0  # a card may be held to the charger this long before plugging in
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
CHARGE_ON_METER_S = 900.0  # ... or its kWh meter has stood still this long (steps of 0.1 kWh), without a power reading
CHARGE_ON_DONE_S = 180.0  # charging on by hand ends when the car has taken nothing this long while offered current
LOAD_SHOWS_S = 60.0  # a load switched on: from then on 0 W on its meter is a measurement, no slow meter
LOAD_PENDING_S = 30.0  # a load switched on counts as pending this long before its power must show
WRITE_WAIT_S = 2.0  # a control step waits this long for a device call, then goes on without it
STEP_WAIT_S = 1.0  # and this long for the steps of all appliances and heating loads together
STEP_RETRY_S = 5.0  # a device whose step failed gets its next one after this, twice as long after each failure more
STEP_RETRY_MAX_S = 60.0
CONTROL_FAILS = 5  # the control failed this many steps in a row: the battery (or everything) to its safe state
SWITCH_CONFIRM_S = 120.0  # a device shows within this that HomeEMS switched it on; later somebody else did
THERMO_CONFIRM_S = 120.0  # a thermostat shows a setpoint HomeEMS wrote within this; after it a difference is by hand
HA_STOP_WAIT_S = 20.0  # Home Assistant stops: leaving the devices takes at most this long
HISTORY_RETRY_S = 900.0  # the recorder gave no history: read again after this
CONNECTION_LOST_S = 900.0  # a connection sensor that says nothing (while the charger itself answers): so long the car stays
FIRST_PLAN_WAIT_S = 300.0  # after a start: charging going on is not paused this long for want of a first plan
OFFLINE_SHOW_S = 10.0  # a charger that does not answer this long is shown as not reachable
ADOPT_WAIT_S = 90.0  # after a start: how long a charger's first reading is waited for before it is controlled
PV_OFF_RETRY_S = 30.0  # an inverter on a switch that goes on producing is asked again this often
PLAN_MAX_AGE_S = 6 * 3600.0  # planning that keeps failing: the last plan is followed at most this long
TARGET_SLACK_PCT = 0.2  # a car this close to its goal (state of charge, %) has reached it
NO_PRICES_NOTICE_S = 1800.0  # no prices to plan with for this long: a notice (a sensor that hiccups is no news)
PV_RELEASE_TRIES = 10  # with control off the inverter gets its power back at most this often
STOP_WAIT_S = 10.0  # unload / shadow mode: how long the stop is waited for (it still goes out after that)
SAFE_BAT_RESIDUAL_W = 150.0  # a stopped battery measured above this has not stopped (a late command, ignored stop)
SAFE_BAT_RETRIES = 3  # stops sent again at most, after which it is reported
BAT_RAISE_WINDOW_S = 20.0  # a higher battery charge counts as pending this long before the meter must show it
CHARGER_RATIO_MIN_S = 120.0  # steady charging before the plan uses what the car really takes
