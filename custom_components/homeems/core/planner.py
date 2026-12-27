"""Combine everything into one plan.

Order (each step sees the loads of the previous steps):

1. price slots with the household forecast and the solar forecast;
2. loads that are already fixed (running appliances, locked starts);
3. EV charging (cheapest slots before the departure time), with what a car may give back in the dearest ones; the solar surplus
   the home battery takes is held for it first (unless a car has solar priority);
4. waiting appliance jobs (cheapest start before their deadline);
5. flexible loads (heating, cooling, hot water, daily switched loads); those placed before every car in the order of
   the solar surplus already before step 3;
6. the home battery schedule (dynamic programming) on top of all of that.

Loads marked ``protected`` (not to be supplied by the home battery) are put
in ``fixed_load_w``; the others in ``load_w``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from functools import partial

from .appliance import Job, RunProfile, StartOption, best_start, run_cost
from .battery_plan import BatteryPlan, BatterySpec, _surplus as surplus_w, optimise
from .consumption import ConsumptionForecast
from .ev import EVPlan, EVPlanRequest, plan_ev
from .flexload import FlexPlan, FlexSpec, plan_flex
from .grid import GridConnection
from .solar import SolarForecast
from .sun_room import Curve, room_info, sun_runs
from .tariff import Tariff
from .timeline import Slot, average_over, build_grid, overlap
from .v2x import V2XPlan, V2XSpec, give, plan_v2x


@dataclass(slots=True)
class EVInput:
    key: str
    request: EVPlanRequest
    protected: bool = True
    solar_priority: bool = False  # the sun goes to this car before the home battery
    grid_priority: bool = False  # on a full connection this car before the home battery's grid charging
    v2x: V2XSpec | None = None  # it may give power back
    goal: bool = False  # it has a charging goal for its departure (not: charge at once, or on solar only)
    # what the car will really take (kWh), when it stops by itself before its goal: the charging is planned for all of
    # it (the car may go on after all), the battery and the devices count on this much. None: all of it
    takes_kwh: float | None = None


@dataclass(slots=True)
class ApplianceInput:
    key: str
    job: Job
    profile: RunProfile
    protected: bool = False
    locked: bool = False  # keep ``job.planned_start`` (start is imminent or running)


@dataclass(slots=True)
class FlexInput:
    key: str
    spec: FlexSpec
    protected: bool = False
    before_ev: bool = False  # first in the order of the solar surplus: planned before the cars


@dataclass
class PlanResult:
    valid: bool
    reason: str | None
    created: float
    slots: list[Slot] = field(default_factory=list)
    battery: BatteryPlan | None = None
    ev: dict[str, EVPlan] = field(default_factory=dict)
    appliances: dict[str, tuple[StartOption | None, StartOption | None]] = field(default_factory=dict)
    flex: dict[str, FlexPlan] = field(default_factory=dict)
    v2x: dict[str, V2XPlan] = field(default_factory=dict)  # what the cars give back
    sun_room: dict[str, float] | None = None  # what the battery keeps free for sun the forecast does not promise
    car_first: set[str] = field(default_factory=set)  # cars before the battery now: they would miss their goal
    horizon_end: float = 0.0
    # beyond the known prices, with a predicted price: only the cars plan in these (a departure further away)
    ahead: list[Slot] = field(default_factory=list)

    def slot_at(self, ts: float) -> Slot | None:
        for s in self.slots:
            if s.start <= ts < s.end:
                return s
        return None

    @property
    def energy_cost(self) -> float | None:
        return None if self.battery is None or not self.battery.valid else self.battery.cost


@dataclass
class PlannerConfig:
    slot_s: float = 900.0
    max_horizon_s: float = 48 * 3600.0
    appliance_step_s: float = 300.0
    battery_first: bool = False  # the battery's grid charging gets the room of the connection before the cars
    car_goal_first: bool = False  # but not when a car would miss its charging goal by it
    ahead_s: float = 0.0  # how far the cars may plan with predicted prices (0: only known prices)
    solar_free: bool = False  # self-consumption: own solar power is free in the plan; off (cheap): worth the export price
    # (start, end, amount per kWh): what counts next to the price of the grid's power (its CO₂); never in the costs
    surcharge: Sequence[tuple[float, float, float]] = ()
    sun_ways: Callable[[Sequence[Slot]], list[Curve]] | None = None  # the ways the sun can go (None: only the forecast)
    sun_room_level: str = "normal"  # how much room to keep for them (sun_room.ROOM_LEVELS)


SHORT_KWH = 0.05  # a goal missed by less is met


def _add_run(slots: Sequence[Slot], key: str, profile: RunProfile, start: float, protected: bool) -> None:
    end = start + profile.duration_s
    for s in slots:
        ov = overlap(s.start, s.end, start, end)
        if ov <= 0:
            continue
        w = profile.power_between(start, s.start, s.end)
        if w <= 0:
            continue
        if protected:
            s.fixed_load_w += w
        else:
            s.load_w += w
        s.loads[key] = s.loads.get(key, 0.0) + w


def _add_flex(slots: Sequence[Slot], result: PlanResult, f: FlexInput, now: float, max_import: float) -> None:
    fp = plan_flex(slots, f.spec, now, max_import)
    result.flex[f.key] = fp
    for s, w in zip(slots, fp.power_w):
        if w <= 0:
            continue
        if f.protected:
            s.fixed_load_w += w
        else:
            s.load_w += w
        s.loads[f.key] = s.loads.get(f.key, 0.0) + w


def make_plan(
    now: float,
    tariff: Tariff,
    consumption: ConsumptionForecast,
    solar: SolarForecast | None,
    grid: GridConnection,
    battery: BatterySpec | None,
    evs: Sequence[EVInput] = (),
    appliances: Sequence[ApplianceInput] = (),
    config: PlannerConfig | None = None,
    flex: Sequence[FlexInput] = (),
) -> PlanResult:
    cfg = config or PlannerConfig()
    known = min(tariff.known_end(now), now + cfg.max_horizon_s)
    horizon = min(tariff.horizon_end(now), now + max(cfg.max_horizon_s, cfg.ahead_s)) if cfg.ahead_s else known
    if known - now < 60:
        return PlanResult(False, "no_prices", now)
    fc_from = getattr(tariff, "forecast_from", None)
    margin = getattr(tariff, "forecast_margin", 0.0) or 0.0
    every: list[Slot] = []
    for b0, b1, imp, exp in tariff.blocks(now, horizon):
        for s0, s1 in build_grid(b0, b1, cfg.slot_s):
            house = consumption.mean_power(s0, s1)
            sun = solar.mean_power(s0, s1) if solar else 0.0
            predicted = fc_from is not None and s0 >= fc_from - 1
            extra = (average_over(cfg.surcharge, s0, s1) or 0.0) if cfg.surcharge else 0.0
            every.append(Slot(s0, s1, (imp + margin if predicted else imp) + extra, exp, extra=extra, load_w=house, solar_w=sun,
                              loads={"house": house}, expected_w=consumption.mean_power(s0, s1, margin=False),
                              predicted=imp if predicted else None, solar_free=cfg.solar_free))
    if not every:
        return PlanResult(False, "no_prices", now)
    # continuity check: the battery optimiser needs contiguous slots
    contiguous = [every[0]]
    for s in every[1:]:
        if abs(s.start - contiguous[-1].end) > 1:
            break
        contiguous.append(s)
    every = contiguous
    # the known prices for everything; the predicted ones (further ahead) only for the cars
    slots = [s for s in every if s.start < known - 1 and s.predicted is None]
    if not slots:
        return PlanResult(False, "no_prices", now)
    result = PlanResult(True, None, now, slots, horizon_end=slots[-1].end, ahead=every[len(slots):])

    max_import = grid.max_import_w
    sun_days = sun_runs(slots, cfg.sun_ways(slots), level=cfg.sun_room_level) if cfg.sun_ways and battery is not None else []
    # 2. locked / running appliance jobs first
    for a in appliances:
        if a.locked and a.job.planned_start is not None:
            _add_run(slots, a.key, a.profile, a.job.planned_start, a.protected)
    # 2b. devices placed before every car in the order of the solar surplus: the sun goes to them first
    for f in flex:
        if f.before_ev:
            _add_flex(slots, result, f, now, max_import)
    # 3. EVs; with the battery first, around the room its grid charging takes (planned without the cars), and
    #    the sun goes to the home battery first: a car only gets the surplus the battery does not take
    reserve: list[float] = [0.0] * len(slots)  # the battery's grid charging
    sun_reserve: list[float] = [0.0] * len(slots)  # the sun the battery takes
    ev_top = sum(ev.request.max_power_w for ev in evs)
    tight = any(s.load_w + s.fixed_load_w + ev_top + (battery.max_charge_w if battery else 0.0) > max_import + s.solar_w
                for s in slots)
    # only when they do not both fit anyway, and only for a car after the battery in the order of the connection
    grid_first = cfg.battery_first and tight and any(not ev.grid_priority for ev in evs)
    sunny = any(s.solar_w > s.load_w + s.fixed_load_w + 50 for s in slots)
    sun_first = sunny and any(not ev.solar_priority for ev in evs)
    if battery is not None and evs and (grid_first or sun_first):
        first = optimise([replace(s, loads=dict(s.loads)) for s in slots], battery, max_import, grid.max_export_w, sun_days)
        if first.valid:
            by_start = {d.start: d for d in first.dispatch}
            if grid_first:
                reserve = [max(0.0, by_start[s.start].grid_charge_w) if s.start in by_start else 0.0 for s in slots]
            if sun_first:
                sun_reserve = [max(0.0, by_start[s.start].solar_charge_w) if s.start in by_start else 0.0 for s in slots]
    for ev in evs:
        held = [0.0 if ev.solar_priority else r for r in sun_reserve]
        room = [0.0 if ev.grid_priority else r for r in reserve]  # the battery's grid charging comes first

        def charging(req: EVPlanRequest, shut: set[int], held=held, room=room) -> EVPlan:
            view = [replace(s, solar_w=s.solar_w - (held[k] if k < len(held) else 0.0),
                            fixed_load_w=s.fixed_load_w + (room[k] if k < len(room) else 0.0) + (1e9 if k in shut else 0.0))
                    for k, s in enumerate(every)]
            return plan_ev(view, req, max_import)

        plan = charging(ev.request, set())
        if cfg.car_goal_first and ev.goal and any(room) and plan.shortfall_kwh > SHORT_KWH:
            # not in time around the battery's grid charging: when it gets further without, the battery waits
            alone = charging(ev.request, set(), room=[])
            if alone.shortfall_kwh < plan.shortfall_kwh - SHORT_KWH:
                plan, charging = alone, partial(charging, room=[])
                result.car_first.add(ev.key)
        if ev.v2x is not None:
            plan, back = plan_v2x(slots, result.ahead, ev.request, ev.v2x, plan, charging, ev.key, ev.protected,
                                  battery, max_import, grid.max_export_w)
            result.v2x[ev.key] = back
        result.ev[ev.key] = plan
        left = ev.takes_kwh if ev.takes_kwh is not None and ev.v2x is None else None
        for k, s in enumerate(every[:len(plan.power_by_slot)]):
            # the slot's mean: in the slot with the departure the car charges only until it leaves
            w = plan.mean_power(k, s)
            if w <= 0:
                continue
            if left is not None:
                kwh = w * (s.end - s.start) / 3_600_000
                w *= min(1.0, left / kwh)
                left = max(0.0, left - kwh)
                if w <= 0:
                    break  # the car has stopped by then
            if ev.protected:
                s.fixed_load_w += w
                if not ev.solar_priority:
                    s.after_battery_w += w  # the battery gets the sun first, also while this car charges
            else:
                s.load_w += w
            s.loads[ev.key] = s.loads.get(ev.key, 0.0) + w
        for s, w in zip(slots, result.v2x[ev.key].power_w if ev.key in result.v2x else ()):
            if w > 0:
                give(s, w, ev.key)
    # 4. waiting appliance jobs, earliest deadline first
    for a in sorted((a for a in appliances if not a.locked), key=lambda x: x.job.finish_by):
        earliest = max(now, a.job.earliest_start)
        start, asap = best_start(slots, a.profile, earliest, a.job.finish_by, max_import, cfg.appliance_step_s)
        if cfg.surcharge:  # the amounts shown are what is paid
            paid = [replace(s, import_price=s.paid_price, extra=0.0) for s in slots]
            start, asap = (replace(o, cost=run_cost(paid, a.profile, o.start, max_import).cost) if o else o
                           for o in (start, asap))
        result.appliances[a.key] = (start, asap)
        if start is not None:
            _add_run(slots, a.key, a.profile, start.start, a.protected)
    # 5. flexible loads (those first in the order of the solar surplus were planned before the cars)
    for f in flex:
        if not f.before_ev:
            _add_flex(slots, result, f, now, max_import)
    # 6. battery
    if battery is not None:
        result.battery = optimise(slots, battery, max_import, grid.max_export_w, sun_days)
        if sun_days and result.battery.valid:
            result.sun_room = room_info(slots, sun_days, result.battery.dispatch, battery.capacity_kwh, battery.max_soc, surplus_w)
    if cfg.surcharge:
        for s in every:  # it steered; from here on only the price paid counts
            s.import_price, s.extra = s.paid_price, 0.0
    return result


def goal_import_w(plan: Callable[[float], PlanResult], limit_w: float, max_w: float, step_w: float = 100.0) -> float | None:
    """The lowest import limit (W) at which every car with a goal gets as far as it does without that limit; None: the
    limit now does. ``plan``: a plan (without the battery, for speed) at a given limit."""
    def short(w: float) -> float:
        res = plan(w)
        return sum(p.shortfall_kwh for p in res.ev.values()) if res.valid else 0.0

    best = short(max_w)
    if short(limit_w) <= best + SHORT_KWH:
        return None
    lo, hi = limit_w, max_w
    while hi - lo > step_w:
        mid = (lo + hi) / 2
        if short(mid) <= best + SHORT_KWH:
            hi = mid
        else:
            lo = mid
    return hi
