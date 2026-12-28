"""Flexible loads: heating, cooling, hot water and switchable loads.

Unlike a program appliance (one run before a deadline), these loads run
continuously or every day. HomeEMS shifts *when* they use energy:

* **thermal** loads (heating, heat pump, air conditioning, boiler) get a
  *level* per time slot: ``boost`` in the cheapest slots or with solar
  surplus (pre-heat / pre-cool / heat water a bit further), ``eco`` in the
  most expensive slots (allow a bit cooler / warmer), ``normal`` otherwise,
  and ``boost`` whenever running would earn money (a price below zero).
  The level becomes a setpoint (comfort ± offset) on a thermostat, or an
  on/off decision with hysteresis on a switch, always within hard limits.
* **daily** loads (a boiler or pump on a switch, a dehumidifier, …) need a
  number of running hours per day, before a "ready by" time. The cheapest
  slots are chosen, in blocks of at least the minimum run time. Optionally
  they also run on solar surplus.

Everything here is pure Python; the adapter writes to Home Assistant.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
import math

from .legionella import LegionellaSpec, cheapest_run
from .thermal_model import ThermalInput, plan as plan_thermal
from .timeline import Slot, average_over

KIND_PROGRAM = "program"
KIND_HEATING = "heating"
KIND_COOLING = "cooling"
KIND_HOT_WATER = "hot_water"
KIND_SWITCHED = "switched"
KINDS = [KIND_PROGRAM, KIND_HEATING, KIND_COOLING, KIND_HOT_WATER, KIND_SWITCHED]
THERMAL_KINDS = (KIND_HEATING, KIND_COOLING, KIND_HOT_WATER)

CONTROL_THERMOSTAT = "thermostat"
CONTROL_SWITCH = "switch"

LEVEL_BOOST = "boost"
LEVEL_NORMAL = "normal"
LEVEL_ECO = "eco"
LEVEL_ON = "on"
LEVEL_OFF = "off"
LEVEL_SURPLUS = "surplus"
LEVEL_FREE = "free"  # left alone: only taken on solar surplus, and there is none now
LEVEL_LEGIONELLA = "legionella"  # hot water: the hot run against legionella
LEVELS = [LEVEL_BOOST, LEVEL_NORMAL, LEVEL_ECO, LEVEL_ON, LEVEL_OFF, LEVEL_SURPLUS, LEVEL_FREE, LEVEL_LEGIONELLA]
RUN_LEVELS = (LEVEL_BOOST, LEVEL_ON, LEVEL_SURPLUS, LEVEL_LEGIONELLA)


@dataclass(slots=True)
class FlexSpec:
    kind: str
    power_w: float  # typical electrical power when running
    cheap_pct: float = 25.0  # boost in this share of the cheapest slots (thermal)
    expensive_pct: float = 25.0  # eco in this share of the most expensive slots (thermal)
    surplus_w: float | None = None  # boost / run when the solar surplus is at least this (None = off)
    daily_s: float = 0.0  # running time needed per day (daily loads)
    ready_by: float | None = None  # next deadline for the daily running time (timestamp)
    done_today_s: float = 0.0  # running time already done in the current period
    min_block_s: float = 0.0  # minimum run length (planning blocks, switch control)
    boost_duty: float = 0.5  # share of the power expected during boost (thermal planning estimate)
    window_s: float = 24 * 3600.0  # thermal: rank prices within this window from now
    sun_only: bool = False  # only on solar surplus; the rest of the time the device is left alone
    run_negative: bool = False  # boost / run extra whenever running it would earn money (a price below zero)
    model: ThermalInput | None = None  # how fast it warms up and cools down, when that is learned (thermal)
    legionella: LegionellaSpec | None = None  # a hot run is due (or going on)


@dataclass
class FlexPlan:
    levels: list[str] = field(default_factory=list)  # per slot
    power_w: list[float] = field(default_factory=list)  # extra expected load per slot
    planned_s: float = 0.0  # daily loads: planned running time before ready_by
    shortfall_s: float = 0.0
    temps: list[float] = field(default_factory=list)  # with a learned model: the temperature expected per slot


def _surplus(s: Slot) -> float:
    return s.solar_w - s.load_w - s.fixed_load_w


def effective_price(s: Slot, power_w: float) -> float:
    """Price per kWh for running ``power_w`` in this slot (solar surplus valued at export price)."""
    if power_w <= 0:
        return s.import_price
    from_sun = max(0.0, min(power_w, _surplus(s))) / power_w
    return from_sun * s.solar_price + (1 - from_sun) * s.import_price


def thermal_levels(slots: Sequence[Slot], spec: FlexSpec, now: float) -> list[str]:
    """Boost in the cheapest share, eco in the most expensive share (ranked within the window)."""
    if not slots:
        return []
    window = [s for s in slots if s.end > now and s.start < now + spec.window_s] or list(slots)
    prices = sorted(effective_price(s, spec.power_w) for s in window)
    n = len(prices)

    spread = prices[-1] - prices[0]

    def rank(p: float) -> float:
        """Mid-rank percentile (0..1): ties share the middle, so two-level prices split sensibly."""
        less = sum(1 for x in prices if x < p - 1e-9)
        equal = sum(1 for x in prices if abs(x - p) <= 1e-9)
        return (less + 0.5 * equal) / n

    out = []
    for s in slots:
        p = effective_price(s, spec.power_w)
        if spec.surplus_w is not None and _surplus(s) >= spec.surplus_w or spec.run_negative and p < 0:
            out.append(LEVEL_BOOST)
        elif spread < 1e-6:
            out.append(LEVEL_NORMAL)  # flat price: nothing to gain
        else:
            r = rank(p)
            if r < spec.cheap_pct / 100:
                out.append(LEVEL_BOOST)
            elif r > 1 - spec.expensive_pct / 100:
                out.append(LEVEL_ECO)
            else:
                out.append(LEVEL_NORMAL)
    return out


def _pick_blocks(slots: Sequence[Slot], idx: list[int], need_s: float, block_n: int, power_w: float,
                 max_import_w: float) -> set[int]:
    """Cheapest slot indices from ``idx`` (contiguous runs of ``block_n``) covering ``need_s``."""
    chosen: set[int] = set()
    if need_s <= 0 or not idx:
        return chosen
    block_n = max(1, block_n)
    have = 0.0
    while have < need_s - 1:
        best, best_cost = None, math.inf
        for k in range(len(idx) - block_n + 1):
            run = idx[k:k + block_n]
            if any(run[j + 1] != run[j] + 1 for j in range(len(run) - 1)):
                continue
            new = [i for i in run if i not in chosen]
            if not new:
                continue
            if any(slots[i].load_w + slots[i].fixed_load_w + power_w - slots[i].solar_w > max_import_w for i in new):
                continue
            secs = sum(slots[i].end - slots[i].start for i in new)
            cost = sum(effective_price(slots[i], power_w) * (slots[i].end - slots[i].start) for i in new) / secs
            if cost < best_cost - 1e-12:
                best, best_cost = new, cost
        if best is None:
            if block_n > 1:
                block_n = 1  # no full block fits any more: fill with single slots
                continue
            break
        for i in best:
            chosen.add(i)
            have += slots[i].end - slots[i].start
    return chosen


def _plan_model(slots: Sequence[Slot], spec: FlexSpec) -> FlexPlan:
    """Heating or cooling with a learned model: on in the cheapest hours that keep it comfortable, ahead of the dear
    ones as far as the warmth lasts. Running past the comfort temperature is a boost, waiting below it eco."""
    x = spec.model
    assert x is not None  # the caller chose this plan because there is a model
    x = replace(x, outdoor=[v if (v := average_over(x.outdoor_blocks, s.start, s.end)) is not None else x.outdoor_now
                            for s in slots])
    prices = [effective_price(s, spec.power_w) for s in slots]
    shares, temps = plan_thermal([s.hours for s in slots], prices, spec.power_w, x)
    sign = -1.0 if x.rate < 0 else 1.0
    # the house's use holds what this device usually takes: only what a slot takes above that is extra
    usual = sum(share * s.hours for share, s in zip(shares, slots)) / sum(s.hours for s in slots)
    out = FlexPlan(power_w=[spec.power_w * max(0.0, share - usual) for share in shares], temps=[round(t, 2) for t in temps])
    for s, share, t, p in zip(slots, shares, temps, prices):
        if spec.surplus_w is not None and _surplus(s) >= spec.surplus_w or spec.run_negative and p < 0:
            out.levels.append(LEVEL_BOOST)
        elif share <= 0:
            out.levels.append(LEVEL_ECO)  # not started now, unless it gets below the eco temperature
        else:
            out.levels.append(LEVEL_BOOST if sign * (t - x.comfort) > 0.15 else LEVEL_NORMAL)
    return out


def plan_flex(slots: Sequence[Slot], spec: FlexSpec, now: float, max_import_w: float = math.inf) -> FlexPlan:
    """Levels and expected extra power per slot for one flexible load, with the hot run against legionella."""
    plan = _plan_levels(slots, spec, now, max_import_w)
    leg = spec.legionella
    if leg is None or not slots:
        return plan
    fits = [s.load_w + s.fixed_load_w + leg.power_w - s.solar_w <= max_import_w for s in slots]
    run = cheapest_run([(s.start, s.end) for s in slots], [effective_price(s, leg.power_w) for s in slots], fits,
                       leg.run_s, now if leg.running else leg.deadline)
    for i in run:
        plan.levels[i], plan.power_w[i] = LEVEL_LEGIONELLA, leg.power_w
    return plan


def _plan_levels(slots: Sequence[Slot], spec: FlexSpec, now: float, max_import_w: float) -> FlexPlan:
    plan = FlexPlan()
    if not slots:
        return plan
    if spec.sun_only:
        plan.levels = [LEVEL_SURPLUS if spec.surplus_w is not None and _surplus(s) >= spec.surplus_w > 0 else LEVEL_FREE
                       for s in slots]
        w = spec.power_w * (spec.boost_duty if spec.kind in THERMAL_KINDS else 1.0)
        plan.power_w = [w if lv == LEVEL_SURPLUS else 0.0 for lv in plan.levels]
        return plan
    if spec.kind in THERMAL_KINDS and spec.daily_s <= 0 and spec.model is not None and spec.power_w > 0:
        return _plan_model(slots, spec)
    if spec.kind in THERMAL_KINDS and spec.daily_s <= 0:
        plan.levels = thermal_levels(slots, spec, now)
        plan.power_w = [spec.power_w * spec.boost_duty if lv == LEVEL_BOOST else 0.0 for lv in plan.levels]
        return plan
    # daily running time (switched loads, boilers on a switch)
    # the usual slot length: the first slot is only what is left of the running quarter
    slot_s = max(s.end - s.start for s in slots)
    block_n = max(1, math.ceil(spec.min_block_s / slot_s)) if spec.min_block_s > 0 else 1
    chosen: set[int] = set()
    if spec.daily_s > 0 and spec.ready_by is not None:
        deadline = spec.ready_by
        need = max(0.0, spec.daily_s - spec.done_today_s)
        first = True
        # later periods only when their whole window has known prices (otherwise the choice is premature)
        while first or deadline <= slots[-1].end + 1:
            start = now if first else deadline - 24 * 3600
            idx = [i for i, s in enumerate(slots) if s.start >= start - 1 and s.end <= deadline + 1 and s.end > now]
            got = _pick_blocks(slots, idx, need, block_n, spec.power_w, max_import_w)
            chosen |= got
            if first:
                plan.planned_s = sum(slots[i].end - slots[i].start for i in got)
                # only a real shortfall when the deadline lies within the known prices
                plan.shortfall_s = max(0.0, need - plan.planned_s) if deadline <= slots[-1].end else 0.0
            first = False
            deadline += 24 * 3600
            need = spec.daily_s
    for i, s in enumerate(slots):
        if i in chosen:
            plan.levels.append(LEVEL_ON)
            plan.power_w.append(spec.power_w)
        elif spec.surplus_w is not None and _surplus(s) >= spec.surplus_w or \
                spec.run_negative and effective_price(s, spec.power_w) < 0:
            plan.levels.append(LEVEL_SURPLUS)
            plan.power_w.append(spec.power_w)
        else:
            plan.levels.append(LEVEL_OFF)
            plan.power_w.append(0.0)
    return plan


# ---------------------------------------------------------------------------
# Real-time control
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class ThermalSettings:
    kind: str
    comfort: float  # comfort setpoint (°C)
    boost_offset: float = 1.0  # K further in the useful direction during boost
    eco_offset: float = 1.0  # K the other way during eco
    min_temp: float | None = None  # hard limits (never below / above)
    max_temp: float | None = None
    hysteresis: float = 0.5  # switch control: on/off band around the target
    # switch control: may it switch on without a temperature reading? None (auto): not when it is switched on a
    # temperature (a target is given), since its limits are then unknown. False: the device has its own protection
    # (a thermostat or cut-out of its own), so the plan's level may switch it. True: never without a reading
    needs_temperature: bool | None = None
    surplus_temp: float | None = None  # the setpoint on solar surplus (None: the comfort setpoint plus the boost)
    legionella_temp: float | None = None  # the setpoint of a hot run against legionella


def target_temperature(level: str, st: ThermalSettings) -> float:
    """Setpoint for ``level``; cooling works the other way round."""
    sign = -1.0 if st.kind == KIND_COOLING else 1.0
    t = st.comfort
    if level == LEVEL_SURPLUS and st.surplus_temp is not None:
        t = st.surplus_temp
    elif level in (LEVEL_BOOST, LEVEL_SURPLUS):
        t += sign * st.boost_offset
    elif level == LEVEL_ECO:
        t -= sign * st.eco_offset
    step = 1.0 if st.kind == KIND_HOT_WATER else 0.5
    if level == LEVEL_LEGIONELLA and st.legionella_temp is not None:
        t = math.ceil(st.legionella_temp - 1e-9)  # never rounded to just below it
    t = round(t / step) * step
    # within the minimum and maximum also after the rounding (a 51.5 °C maximum for hot water is 51, never 52)
    if st.max_temp is not None and t > st.max_temp:
        t = math.floor(st.max_temp / step) * step
    if st.min_temp is not None and t < st.min_temp:
        t = math.ceil(st.min_temp / step) * step
        if st.max_temp is not None and t > st.max_temp:
            t = st.max_temp  # no step fits between them: the maximum itself
    return t


@dataclass(slots=True)
class SwitchState:
    on: bool = False
    changed_t: float = 0.0


@dataclass(slots=True)
class SwitchInputs:
    now: float
    level: str
    temperature: float | None = None
    target: float | None = None  # thermal switch: target temperature for this level


def temperature_required(kind: str, settings: ThermalSettings | None, target: float | None) -> bool:
    """Whether a thermal load on a switch needs a temperature reading to be switched on (see ``needs_temperature``)."""
    if kind not in THERMAL_KINDS:
        return False
    explicit = settings.needs_temperature if settings is not None else None
    if explicit is not None:
        return explicit
    return target is not None


def switch_decision(kind: str, st: SwitchState, i: SwitchInputs, min_on_s: float, min_off_s: float,
                    settings: ThermalSettings | None = None) -> tuple[bool, str]:
    """Desired on/off and the reason. Hard temperature limits override the minimum times."""
    hyst = settings.hysteresis if settings else 0.5
    temp = i.temperature
    cooling = kind == KIND_COOLING
    if temp is None and temperature_required(kind, settings, i.target):
        # the reading it needs is unknown: never switched on (the plan's level does not stand in for it); one that
        # is on goes off once its minimum on time has passed
        if st.on and st.changed_t and i.now - st.changed_t < min_on_s:
            return True, "min_on_time"
        return False, "no_temperature"
    # hard limits
    if settings and temp is not None:
        if settings.min_temp is not None and not cooling and temp < settings.min_temp:
            return True, "below_min"
        if settings.max_temp is not None and not cooling and temp >= settings.max_temp:
            return False, "above_max"
        if settings.max_temp is not None and cooling and temp > settings.max_temp:
            return True, "above_max"
        if settings.min_temp is not None and cooling and temp <= settings.min_temp:
            return False, "below_min"
    if kind in THERMAL_KINDS and temp is not None and i.target is not None:
        # thermostat with hysteresis around the level's target
        if cooling:
            want = True if temp > i.target + hyst else False if temp < i.target - hyst else st.on
        else:
            want = True if temp < i.target - hyst else False if temp > i.target + hyst else st.on
        reason = i.level
    else:
        want = i.level in RUN_LEVELS
        reason = i.level
    held = i.now - st.changed_t
    if want != st.on and st.changed_t:
        if st.on and held < min_on_s:
            return True, "min_on_time"
        if not st.on and held < min_off_s:
            return False, "min_off_time"
    return want, reason
