"""The car gives power back (V2H, V2G): when, how much, and what charging it back takes.

A discharge is worth it only when charging the same energy back later, with both losses, the wear and the margin the
user asks, is still cheaper than what it replaces. So a discharge is never planned alone: every amount tried is planned
together with the charging that brings the car to its goal at the departure, and the whole (with the home battery, which
might serve the same dear hours) is compared with not discharging at all.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace

from .battery_plan import BatterySpec, grid_cost, optimise
from .ev import EVPlan, EVPlanRequest
from .timeline import Slot

MIN_W = 200.0  # less than this in a quarter: not worth the start
SHARES = (0.12, 0.25, 0.4, 0.55, 0.7, 0.85, 1.0)  # of the most that could be given: the amounts tried


@dataclass(slots=True)
class V2XSpec:
    max_w: float
    soc: float
    min_soc: float  # never below this
    goal_soc: float  # at the departure
    capacity_kwh: float
    charge_efficiency: float = 0.9
    discharge_efficiency: float = 0.9
    export: bool = False  # it may sell to the grid; else it only covers the house
    cost_kwh: float = 0.0  # per kWh given: the wear and what it must earn at least
    phases_max_w: float = 0.0  # what the charger's phases may give the grid (0: no limit of their own)


@dataclass
class V2XPlan:
    power_w: list[float] = field(default_factory=list)  # given per slot (AC)
    kwh: float = 0.0
    saving: float = 0.0  # against not giving anything, after wear and margin


def house_need_w(s: Slot) -> float:
    return max(0.0, s.load_w + s.fixed_load_w - s.solar_w)


def _options(slots: Sequence[Slot], spec: V2XSpec, deadline: float | None, max_export_w: float
             ) -> list[tuple[float, int, float]]:
    """(what a kWh is worth, slot, W), the dearest first: the house's own use, then the grid."""
    out = []
    for k, s in enumerate(slots):
        if deadline is not None and s.end > deadline + 1:
            continue
        house = min(spec.max_w, house_need_w(s))
        if house >= MIN_W or (spec.export and house > 0):
            out.append((s.import_price, k, house))
        if spec.export and s.export_price > 0:
            sun = max(0.0, s.solar_w - s.load_w - s.fixed_load_w)  # what the sun already sends
            room = min(spec.max_w - house, max(0.0, max_export_w - sun))
            if room >= MIN_W:
                out.append((s.export_price, k, room))
    out.sort(key=lambda o: (-o[0], slots[o[1]].start))
    return out


def _choose(options: Sequence[tuple[float, int, float]], slots: Sequence[Slot], kwh: float) -> list[float]:
    power = [0.0] * len(slots)
    left = kwh
    for _price, k, w in options:
        if left <= 0.01:
            break
        w = min(w, left * 1000 / slots[k].hours)
        power[k] += w
        left -= w * slots[k].hours / 1000
    return [w if w >= MIN_W else 0.0 for w in power]


def _follow(slots: Sequence[Slot], give: Sequence[float], charge: EVPlan, spec: V2XSpec
            ) -> tuple[list[float], float, bool]:
    """The state of charge through the plan: (what can really be given per slot, the state at the end, fits)."""
    soc = spec.soc
    out = []
    fits = True
    for k, s in enumerate(slots):
        w = give[k] if k < len(give) else 0.0
        if w > 0:
            can = max(0.0, soc - spec.min_soc) / 100 * spec.capacity_kwh * spec.discharge_efficiency * 1000 / s.hours
            w = w if w <= can else can if can >= MIN_W else 0.0
            soc -= w * s.hours / 1000 / spec.discharge_efficiency / spec.capacity_kwh * 100
        elif charge.valid:
            soc += charge.mean_power(k, s) * s.hours / 1000 * spec.charge_efficiency / spec.capacity_kwh * 100
            fits = fits and soc <= 101.0
        out.append(w)
    return out, soc, fits


def give(s: Slot, w: float, key: str) -> None:
    """The car's power in this slot: first for the load the home battery may supply, then the rest, then the grid."""
    part = min(w, max(0.0, s.load_w))
    s.load_w -= part
    rest = min(w - part, max(0.0, s.fixed_load_w))
    s.fixed_load_w -= rest
    s.after_battery_w = min(s.after_battery_w, max(0.0, s.fixed_load_w))
    s.load_w -= w - part - rest
    s.loads[key] = s.loads.get(key, 0.0) - w


def plan_v2x(
    slots: Sequence[Slot],
    ahead: Sequence[Slot],
    req: EVPlanRequest,
    spec: V2XSpec,
    base: EVPlan,
    plan: Callable[[EVPlanRequest, set[int]], EVPlan],
    key: str,
    protected: bool,
    battery: BatterySpec | None,
    max_import_w: float,
    max_export_w: float,
) -> tuple[EVPlan, V2XPlan]:
    """The charging and what the car gives, together the cheapest. ``slots``: the known prices, ``ahead`` the
    predicted ones after them; ``plan(request, slots not to charge in)`` plans the charging."""
    none = V2XPlan([0.0] * len(slots))
    if spec.capacity_kwh <= 0 or spec.max_w < MIN_W or not base.valid:
        return base, none
    export = min(max_export_w, spec.phases_max_w) if spec.phases_max_w > 0 else max_export_w
    options = _options(slots, spec, req.deadline, export)
    ec, ed = max(0.5, spec.charge_efficiency), max(0.5, spec.discharge_efficiency)
    full = max(0.0, 100.0 - spec.min_soc) / 100 * spec.capacity_kwh * ed
    most = min(sum(w * slots[k].hours / 1000 for _p, k, w in options), full)
    if most < 0.2:
        return base, none
    every = [*slots, *ahead]
    # the home battery's plan for each amount tried on a coarser grid: only to compare
    rough = replace(battery, energy_step_kwh=max(0.05, battery.capacity_kwh * (battery.max_soc - battery.min_soc)
                                                 / 100 / 40)) if battery is not None else None
    left_price = max(0.0, min(s.import_price for s in slots)) * 0.9 / ec  # what is left above the goal is worth

    def total(ev: EVPlan, power: Sequence[float], end_soc: float) -> float:
        trial = [replace(s, loads=dict(s.loads)) for s in every]
        for k, s in enumerate(trial):
            w = ev.mean_power(k, s)
            if w > 0:
                if protected:
                    s.fixed_load_w += w
                else:
                    s.load_w += w
            if k < len(power) and power[k] > 0:
                give(s, power[k], key)
        known, later = trial[:len(slots)], trial[len(slots):]
        cost = None
        if rough is not None:
            bp = optimise(known, rough, max_import_w, max_export_w)
            cost = bp.objective if bp.valid else None
        if cost is None:
            cost = sum(grid_cost(s.load_w + s.fixed_load_w - s.solar_w, s.hours, s, max_import_w, max_export_w)
                       for s in known)
        cost += sum(ev.mean_power(len(slots) + k, s) * s.hours / 1000 * s.import_price for k, s in enumerate(later))
        kwh = sum(w * s.hours / 1000 for w, s in zip(power, slots))
        return cost + kwh * spec.cost_kwh - max(0.0, end_soc - spec.goal_soc) / 100 * spec.capacity_kwh * left_price

    # what is still to charge for the goal, below zero when the car has more than it needs
    signed = (spec.goal_soc - spec.soc) / 100 * spec.capacity_kwh / ec
    _, base_end, _ = _follow(every, [], base, spec)
    nothing = total(base, [], base_end)
    best = (nothing - 1e-4, base, none)

    def attempt(kwh: float) -> float | None:
        nonlocal best
        power = _choose(options, slots, kwh)
        for _ in range(4):
            given = sum(w * s.hours / 1000 for w, s in zip(power, slots))
            if given < 0.1:
                return None
            need = max(req.energy_kwh, signed + given / ed / ec)
            ev = plan(replace(req, energy_kwh=need), {k for k, w in enumerate(power) if w > 0})
            if not ev.valid or ev.shortfall_kwh > base.shortfall_kwh + 0.05:
                return None  # the car would not be ready in time
            real, end, fits = _follow(every, power, ev, spec)
            if all(abs(a - b) < 1 for a, b in zip(real, power)):
                break
            power = real[:len(slots)]  # it has less at that moment: with what it does have
        else:
            return None
        if not fits:
            return None  # the charging comes before the giving, and does not fit in the car
        cost = total(ev, power, end)
        if cost < best[0]:
            best = (cost, ev, V2XPlan(power, given, nothing - cost))
        return cost

    tried = [(attempt(most * share), share) for share in SHARES]
    good = sorted((c, share) for c, share in tried if c is not None)
    if good and good[0][0] < nothing:
        for step in (-0.07, 0.07):  # around the best
            if 0.03 < good[0][1] + step < 1:
                attempt(most * (good[0][1] + step))
    return best[1], best[2]


# ---------------------------------------------------------------------------
# The power now
# ---------------------------------------------------------------------------


def give_now_w(planned_w: float, max_w: float, house_w: float, export: bool, max_export_w: float, now_w: float) -> float:
    """What the car should give now. For the house only: what the house really takes, whatever the plan expected; with
    selling: what was planned (at least the house), within what may go to the grid. ``house_w``: below zero when the sun
    goes to the grid already, which counts for that limit too. ``now_w``: what it gives now;
    halfway to the new value each step, so a slow meter does not make it swing."""
    if planned_w <= 0:
        return 0.0
    need = max(0.0, house_w)
    want = min(max_w, need if not export else min(max(planned_w, need), max(0.0, house_w + max(0.0, max_export_w))))
    if now_w > MIN_W and want > now_w:
        want = now_w + 0.6 * (want - now_w)  # down at once, up in steps
    return max(0.0, want)
