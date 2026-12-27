"""Home-battery schedule optimiser (dynamic programming).

The state is the stored energy above the minimum SOC, on a grid of
``energy_step_kwh``. Working backwards from the end of the horizon, the
optimiser computes for every state the cheapest cost-to-go; the forward
pass then follows the best decisions with continuous energy (values between
grid points are interpolated, so small steps are not rounded away).

Per slot the decision is the battery AC power ``b`` (W, + = charge):

* ``grid = load + fixed_load - solar + b`` (W, + = import);
* discharging only covers ``load`` (never ``fixed_load``, never causes export,
  unless ``allow_export``: trading, and then only while the export price is
  positive, at most ``trade_max_export_w`` to the grid, and every kWh sold must
  earn ``trade_min_margin``); charging from the grid only if ``allow_grid_charge``;
* ``trade_reserve_soc`` is a buffer on top of the house's expected use: once
  energy has been sold, the battery stays above the reserve (also for the
  house) until it has been charged again to at least halfway between the
  reserve and full. The state therefore also holds a "sold since charged" flag;
* import above the connection limit is penalised, not forbidden, so the
  planner always returns a schedule (the real-time controller enforces limits);
* cost = import x import price - export x export price + wear x throughput
  + penalties + value of what is left at the end.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
import math

from .sun_room import SunRun
from .timeline import Slot, interp_curve

INF = math.inf
OVERLOAD_PENALTY = 10.0  # currency per kWh above the connection limit (at prices of around 0.10-1 per kWh)
# after selling, house use that the battery does not cover (it buys from the grid) costs this much extra per kWh:
# selling may only use what the house will not need until the battery is charged again
UNCOVERED_AFTER_SALE = 1.0


@dataclass(slots=True)
class BatterySpec:
    capacity_kwh: float
    soc: float
    min_soc: float = 0.0
    max_soc: float = 100.0
    max_charge_w: float = 3000.0
    max_discharge_w: float = 3000.0
    # a constant, or (charging power W, efficiency) pairs: the efficiency depends on the power
    charge_efficiency: float | Sequence[tuple[float, float]] = 0.95
    # (power W the battery delivers, efficiency) pairs; a single pair means a constant
    discharge_efficiency: Sequence[tuple[float, float]] = ((0.0, 0.95),)
    allow_grid_charge: bool = True
    allow_export: bool = False
    trade_min_margin: float = 0.0  # extra earnings per kWh sold before selling is worth it
    trade_reserve_soc: float = 0.0  # never sell below this state of charge (%)
    trade_max_export_w: float = 0.0  # most power to the grid while selling (0 = no own limit)
    sold_since_charge: bool = False  # sold earlier and not recharged since: the reserve already holds now
    wear_cost: float = 0.0
    # "only discharge when profitable": the energy and what it cost now (the charge cost ledger) and the round trip.
    # Set (gate_roundtrip not None): no discharge in a slot whose import price does not beat the cost of the stored
    # energy (per kWh given back, with wear), following that cost through the charges the plan makes
    gate_energy_kwh: float = 0.0
    gate_cost: float = 0.0
    gate_roundtrip: float | None = None
    # Battery Care Mode: keep the state of charge between these when it costs nothing (care_min_soc None: off).
    # Every kWh outside the band costs care_cost per hour, so the plan leaves it only when that saves more. On a day
    # whose sun can clearly fill the battery, it may go down to the minimum the night before and up to full on sun.
    care_min_soc: float | None = None
    care_max_soc: float = 100.0
    care_cost: float = 0.002
    care_sun_margin: float = 1.25  # "clearly": the expected surplus is this much more than a full charge needs
    terminal_factor: float = 0.9
    energy_step_kwh: float = 0.0  # 0 = automatic


@dataclass(slots=True)
class DispatchSlot:
    start: float
    end: float
    import_price: float
    export_price: float
    load_w: float
    fixed_load_w: float
    solar_w: float
    battery_w: float
    grid_w: float
    grid_charge_w: float
    solar_charge_w: float
    soc: float
    action: str
    care_lo: float = 0.0  # the Battery Care Mode band for this slot (state of charge, %)
    care_hi: float = 100.0

    def as_dict(self) -> dict:
        return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in {
            "start": self.start, "end": self.end, "import_price": self.import_price,
            "export_price": self.export_price, "load_w": self.load_w, "fixed_load_w": self.fixed_load_w,
            "solar_w": self.solar_w, "battery_w": self.battery_w, "grid_w": self.grid_w,
            "grid_charge_w": self.grid_charge_w, "solar_charge_w": self.solar_charge_w,
            "soc": self.soc, "action": self.action, "care_lo": self.care_lo, "care_hi": self.care_hi}.items()}


@dataclass
class BatteryPlan:
    valid: bool
    reason: str | None = None
    dispatch: list[DispatchSlot] = field(default_factory=list)
    cost: float = 0.0
    cost_without_battery: float = 0.0
    objective: float = 0.0  # what the plan minimises: with wear, margins and what is left at the end

    @property
    def saving(self) -> float:
        return self.cost_without_battery - self.cost

    def slot_at(self, ts: float) -> DispatchSlot | None:
        for d in self.dispatch:
            if d.start <= ts < d.end:
                return d
        return None

    def charge_windows(self, min_w: float = 25.0) -> list[dict]:
        """Merged periods of planned grid charging."""
        out: list[dict] = []
        for d in self.dispatch:
            if d.grid_charge_w <= min_w:
                continue
            energy = d.grid_charge_w * (d.end - d.start) / 3_600_000
            if out and abs(out[-1]["end"] - d.start) < 1:
                out[-1]["end"] = d.end
                out[-1]["energy_kwh"] += energy
                out[-1]["target_soc"] = d.soc
            else:
                out.append({"start": d.start, "end": d.end, "energy_kwh": energy, "target_soc": d.soc})
        return out


def price_scale(slots: Sequence[Slot]) -> float:
    """How many times more a kWh is in this currency than in euros, dollars or pounds (1 there): the fixed amounts
    above are for those, and would mean nothing next to a price of 30 or 50 per kWh."""
    prices = sorted(abs(s.import_price) for s in slots)
    return max(1.0, prices[len(prices) // 2]) if prices else 1.0


def _surplus(s: Slot, solar_w: float | None = None) -> float:
    """The sun the battery may take: what the loads before it in the order leave."""
    return max(0.0, (s.solar_w if solar_w is None else solar_w) - s.load_w - (s.fixed_load_w - s.after_battery_w))


def _grid_cost(grid_w: float, h: float, s: Slot, max_import: float, max_export: float, real: bool = False,
               penalty: float = OVERLOAD_PENALTY) -> float:
    """What the grid exchange costs; with self-consumption (``s.solar_free``) the plan counts the sun exported at its
    solar price (nothing), so it keeps the sun at home; ``real``: what it really costs, for the totals shown."""
    if grid_w >= 0:
        cost = grid_w * h / 1000 * (s.paid_price if real else s.import_price)
        if grid_w > max_import:
            cost += (grid_w - max_import) * h / 1000 * penalty
        return cost
    exp = -grid_w
    sun = 0.0 if real or not s.solar_free else min(exp, _surplus(s))
    cost = -((exp - sun) * s.export_price + sun * s.solar_price) * h / 1000
    if exp > max_export:
        cost += (exp - max_export) * h / 1000 * penalty
    return cost


def baseline_cost(slots: Sequence[Slot], max_import: float, max_export: float) -> float:
    total = 0.0
    for s in slots:
        total += _grid_cost(s.load_w + s.fixed_load_w - s.solar_w, s.hours, s, max_import, max_export, real=True)
    return total


def optimise(
    slots: Sequence[Slot],
    battery: BatterySpec,
    max_import_w: float,
    max_export_w: float,
    sun: Sequence[SunRun] = (),
) -> BatteryPlan:
    """Cheapest battery schedule for ``slots``; with the economic gate, without discharging where it does not pay
    against the cost of the stored energy (which the plan's own charging changes: solved again until it holds).
    ``sun``: the ways the sun can go per day; what is stored before and during it is then weighed over all of them."""
    plan = _optimise(slots, battery, max_import_w, max_export_w, frozenset(), sun)
    if battery.gate_roundtrip is None or not plan.valid:
        return plan
    blocked: frozenset[int] = frozenset()
    for k in range(4):
        found = gated_slots(slots, plan, battery)
        if found == blocked or (k and found <= blocked):
            break
        blocked = found if k == 0 else blocked | found  # grows from the second round: always ends
        plan = _optimise(slots, battery, max_import_w, max_export_w, blocked, sun)
    return plan


def gated_slots(slots: Sequence[Slot], plan: BatteryPlan, b: BatterySpec) -> frozenset[int]:
    """The slots where discharging does not pay against what the stored energy cost, following that cost through
    the plan: charging adds energy at the price paid (grid) or the export price missed (sun), discharging takes it
    out at the average."""
    rt = max(0.01, b.gate_roundtrip or 1.0)
    energy, cost = max(0.0, b.gate_energy_kwh), max(0.0, b.gate_cost)
    out = set()
    for k, (s, d) in enumerate(zip(slots, plan.dispatch)):
        if energy > 0.05 and s.import_price <= cost / energy / rt + b.wear_cost:
            out.add(k)
        h = s.hours
        if d.battery_w > 0:
            cost += (d.solar_charge_w * max(0.0, s.solar_price) + d.grid_charge_w * max(0.0, s.import_price)) * h / 1000
            energy += d.battery_w * h / 1000
        elif d.battery_w < 0 and energy > 0:
            take = min(energy, -d.battery_w * h / 1000)
            cost -= take * cost / energy
            energy -= take
    return frozenset(out)


def care_bands(slots: Sequence[Slot], b: BatterySpec, charge_eff: float) -> list[tuple[float, float]] | None:
    """Per slot the Battery Care Mode band as state of charge (%), or None when the mode is off.

    The band is (care_min, care_max). A stretch of solar surplus that clearly fills the battery from empty (the
    surplus is care_sun_margin times what a full charge takes) opens the top during that stretch and the bottom
    from the previous stretch of sun (or now) until it ends: empty in the night, full on the sun."""
    if b.care_min_soc is None:
        return None
    lo = max(b.min_soc, min(b.care_min_soc, b.max_soc))
    hi = max(lo, min(b.care_max_soc, b.max_soc))
    bands = [[lo, hi] for _ in slots]
    full_kwh = b.capacity_kwh * (b.max_soc - b.min_soc) / 100 / max(0.01, charge_eff)
    runs: list[list[int]] = []
    for k, s in enumerate(slots):
        if _surplus(s) <= 50:
            continue
        if runs and s.start - slots[runs[-1][-1]].end <= 2 * 3600 + 1:
            runs[-1].append(k)  # a cloud or a short load: still the same stretch of sun
        else:
            runs.append([k])
    prev_end = -1
    for run in runs:
        surplus = sum(_surplus(slots[k]) * slots[k].hours / 1000
                      for k in range(run[0], run[-1] + 1))
        if surplus >= full_kwh * b.care_sun_margin:
            for k in range(prev_end + 1, run[-1] + 1):
                bands[k][0] = b.min_soc  # the sun fills it again: it may be used down to the minimum
            for k in range(run[0], run[-1] + 1):
                bands[k][1] = b.max_soc  # and filled to the top by that sun
        prev_end = run[-1]
    return [(a, z) for a, z in bands]


def _optimise(
    slots: Sequence[Slot],
    battery: BatterySpec,
    max_import_w: float,
    max_export_w: float,
    blocked: frozenset[int],
    sun: Sequence[SunRun] = (),
) -> BatteryPlan:
    if not slots:
        return BatteryPlan(False, "no_slots")
    b = battery
    if b.capacity_kwh <= 0 or not (0 <= b.min_soc <= b.max_soc <= 100):
        return BatteryPlan(False, "invalid_battery")
    for prev, nxt in zip(slots, slots[1:]):
        if abs(prev.end - nxt.start) > 1:
            return BatteryPlan(False, "gap_in_slots")

    scale = price_scale(slots)
    penalty = OVERLOAD_PENALTY * scale
    low = b.capacity_kwh * b.min_soc / 100
    capacity = b.capacity_kwh * (b.max_soc - b.min_soc) / 100
    step = b.energy_step_kwh or max(0.02, capacity / 150)
    n = max(1, math.ceil(capacity / step)) if capacity > 0 else 0
    q = capacity / n if n else 1.0
    ccurve = [(0.0, float(b.charge_efficiency))] if isinstance(b.charge_efficiency, (int, float)) else list(b.charge_efficiency)
    ccurve = sorted(ccurve or [(0.0, 0.95)])
    curve = sorted(b.discharge_efficiency or [(0.0, 0.95)])
    # the dynamic programme asks the same conversions millions of times: each one computed once (a plan took minutes
    # on a small home server otherwise)
    memo_c: dict[float, float] = {}
    memo_d: dict[float, float] = {}

    def eta_c(ac_w: float) -> float:
        """Charge efficiency at a charging power."""
        return min(1.0, max(0.01, interp_curve(ccurve, ac_w)))

    def _solve(f, target: float, lo: float, hi: float) -> float:
        """The x in [lo, hi] where the rising f(x) reaches ``target`` (bisection: no overshoot, whatever the curve)."""
        if f(hi) <= target:
            return hi
        for _ in range(40):
            mid = (lo + hi) / 2
            if f(mid) < target:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2

    def ac_for_stored(dc_w: float) -> float:
        """The charging power that stores ``dc_w``: ac * eta(ac) = dc."""
        if dc_w <= 0:
            return 0.0
        key = round(dc_w, 4)
        v = memo_c.get(key)
        if v is None:
            v = memo_c[key] = _solve(lambda ac: ac * eta_c(ac), key, key, key / 0.01)
        return v

    def eta_d(ac_w: float) -> float:
        """Discharge efficiency at an AC power."""
        return min(1.0, max(0.01, interp_curve(curve, ac_w)))

    def ac_from_dc(dc_w: float) -> float:
        """The AC power a DC power gives: ac / eta(ac) = dc. Taking eta at the DC power instead would give a
        few watts too much, and a plan that covers the house exactly would look like selling those watts."""
        if dc_w <= 0:
            return 0.0
        key = round(dc_w, 4)
        v = memo_d.get(key)
        if v is None:
            v = memo_d[key] = _solve(lambda ac: ac / eta_d(ac), key, 0.0, key)
        return v

    # what is left at the end is worth a usual low price (a third of the time is cheaper): one very cheap hour says
    # little about the day after, and going by it emptied the battery for too little on the last evening
    prices = sorted(s.import_price for s in slots)
    terminal_price = max(0.0, prices[len(prices) // 3]) * b.terminal_factor * eta_d(b.max_discharge_w / 2)

    def interp(values: list[float], e: float) -> float:
        if not n:
            return values[0]
        x = min(n, max(0.0, e / q))
        i = int(x)
        f = x - i
        if i >= n or f < 1e-9:
            return values[min(i, n)]
        return values[i] * (1 - f) + values[i + 1] * f

    care_soc = care_bands(slots, b, eta_c(b.max_charge_w))
    # the band as stored energy above the minimum (kWh)
    care = [(min(capacity, max(0.0, b.capacity_kwh * a / 100 - low)), min(capacity, max(0.0, b.capacity_kwh * z / 100 - low)))
            for a, z in care_soc] if care_soc else None
    reserve = max(0.0, b.capacity_kwh * max(b.trade_reserve_soc, b.min_soc) / 100 - low)
    refilled = reserve + 0.5 * (capacity - reserve)  # charged this far again: the buffer is free for the house

    def make_stage(k: int, s: Slot) -> tuple[Slot, float, float, float, float, float, int]:
        h = s.hours
        # without a load after the battery in the order (a car): it takes from the grid what the sun leaves it. This is
        # what the battery may take and supply; what the grid costs is counted with that load (``stage_cost``)
        net = s.load_w + s.fixed_load_w - s.after_battery_w - s.solar_w
        supp = max(0.0, min(s.load_w, net))  # what battery discharge may cover
        # selling stored energy only when allowed and the grid pays for it (never at a negative export price); not while
        # a load the battery may not supply (a car) still takes from the grid: what the battery gives beyond the house
        # would go to that load first, not to the grid
        sell = b.allow_export and s.export_price > 0 and net + s.after_battery_w - supp <= 1.0
        max_dis_w = min(b.max_discharge_w, supp)
        if sell:
            limit = b.max_discharge_w if b.trade_max_export_w <= 0 else max(supp, net + b.trade_max_export_w)
            max_dis_w = min(b.max_discharge_w, max(max_dis_w, limit))
        if k in blocked:
            max_dis_w = 0.0  # discharging does not pay against what the stored energy cost
        if b.allow_grid_charge:
            max_ch_w = b.max_charge_w
        else:
            max_ch_w = min(b.max_charge_w, max(0.0, -net))
        return s, h, net, max_ch_w, max_dis_w, supp, k

    stages = [make_stage(k, s) for k, s in enumerate(slots)]
    seen: dict[tuple[int, float], list[tuple[float, float, bool]]] = {}

    def decisions(e: float, stage, sold: bool) -> list[tuple[float, float]]:
        """Candidate (end_energy, battery_w) pairs from energy ``e``."""
        key = (stage[6], e)
        found = seen.get(key)
        if found is None:
            found = seen[key] = _decisions(e, stage)
        return [(end, bw) for end, bw, below in found if not (below and sold)]

    def _decisions(e: float, stage) -> list[tuple[float, float, bool]]:
        """All candidates, each with whether it goes below the reserve (allowed only while nothing was sold)."""
        s, h, net, max_ch_w, max_dis_w, supp, k = stage
        if h <= 0:
            return [(e, 0.0, False)]
        gain = min(max_ch_w * h / 1000 * eta_c(max_ch_w), capacity - e)
        # discharge energy (DC) limited by AC power / efficiency
        loss = min(max_dis_w * h / 1000 / eta_d(max_dis_w), e) if max_dis_w > 0 else 0.0
        lo, hi = e - max(0.0, loss), e + max(0.0, gain)
        ends = {lo, hi, e}
        # exact self-consumption points
        if net > 0 and max_dis_w > 0:
            dc = min(net, max_dis_w) * h / 1000 / eta_d(min(net, max_dis_w))
            ends.add(max(lo, e - dc))
        if net < 0 and max_ch_w > 0:
            ends.add(min(hi, e + min(-net, max_ch_w) * h / 1000 * eta_c(min(-net, max_ch_w))))
        # a car after the battery in the order: while there is room the battery takes the sun first, as the control does,
        # also when that makes the car buy dearer. Leaving that sun to the car is no choice the plan has
        first = e
        if s.after_battery_w > 0 and net < 0 and max_ch_w > 0:
            first = min(hi, e + min(-net, max_ch_w) * h / 1000 * eta_c(min(-net, max_ch_w)))
            if care:
                first = min(first, max(e, care[k][1]))  # the control stops at the care band
            ends.add(first)
        if care:
            ends.update(x for x in care[k] if lo <= x <= hi)  # exactly to the edge of the care band
        if lo < reserve < e:
            ends.add(reserve)  # sell, or after selling supply the house, down to the reserve
        house = e - min(supp, max_dis_w) * h / 1000 / eta_d(min(supp, max_dis_w)) if supp > 0 and max_dis_w > 0 else e
        ends.add(max(lo, house))
        ends.add(max(lo, house, reserve))
        j0 = max(0, math.ceil((lo - 1e-9) / q)) if n else 0
        j1 = min(n, math.floor((hi + 1e-9) / q)) if n else 0
        for j in range(j0, j1 + 1):
            ends.add(j * q)
        out = []
        for end in ends:
            if end < lo - 1e-9 or end > hi + 1e-9:
                continue  # more than the battery charges or discharges in this slot (e.g. "up to the reserve")
            if e - 1e-9 <= end < first - 1e-9:
                continue  # less than the sun it takes first
            delta = end - e
            below = False
            if delta >= 0:  # never more than the battery takes or gives, whatever the efficiency curve
                bw = min(max_ch_w, ac_for_stored(delta / (h / 1000))) if delta > 0 else 0.0
            else:
                bw = -min(max_dis_w, ac_from_dc(-delta / (h / 1000)))
                selling = -bw > max(0.0, net) + 1
                below = end < reserve - 1e-9
                if selling and below:
                    continue  # the reserve is a buffer once energy is sold: not for selling, not for the house
            out.append((end, bw, below))
        return out

    def next_sold(sold: bool, bw: float, net: float, end: float) -> bool:
        if max(0.0, -bw - max(0.0, net)) > 1:
            return True
        if bw > 25 and end >= refilled - 1e-9:
            return False
        return sold

    def stage_cost(e: float, stage, nxt: tuple[list[float], list[float]], sold: bool) -> tuple[float, float, float, bool]:
        s, h, net, _, _, supp, k = stage
        best = (INF, e, 0.0, sold)
        for end, bw in decisions(e, stage, sold):
            grid = net + s.after_battery_w + bw  # the whole meter: sun stored is sun a car that charges has to buy
            cost = _grid_cost(grid, h, s, max_import_w, max_export_w, penalty=penalty)
            sold_w = max(0.0, -bw - max(0.0, net))  # battery power that goes to the grid
            if sold_w > 0:
                cost += b.trade_min_margin * sold_w * h / 1000
            if sold and supp > 0 and bw < 0.5 * b.max_charge_w:
                cost += UNCOVERED_AFTER_SALE * scale * max(0.0, supp + min(0.0, bw)) * h / 1000
            flag = next_sold(sold, bw, net, end)
            cost += b.wear_cost * abs(end - e) + interp(nxt[flag], end) + abs(end - e) * 1e-7
            if care:
                outside = max(0.0, end - care[k][1]) + max(0.0, care[k][0] - end)
                cost += b.care_cost * scale * outside * h
            if cost < best[0] - 1e-12:
                best = (cost, end, bw, flag)
        return best

    # values[k][sold][i]: cheapest cost-to-go from stage k with energy i*q, with or without the buffer holding
    trading = b.allow_export
    terminal = [-(i * q) * terminal_price for i in range(n + 1)]
    values: list[tuple[list[float], list[float]]] = [([], [])] * (len(stages) + 1)
    values[-1] = (terminal, terminal)

    def back(stage, after: tuple[list[float], list[float]]) -> tuple[list[float], list[float]]:
        free = [stage_cost(i * q, stage, after, False)[0] for i in range(n + 1)]
        held = [stage_cost(i * q, stage, after, True)[0] for i in range(n + 1)] if trading else free
        seen.clear()  # only this stage asks again
        return free, held

    # a day of sun is worked out for every way it can go; what a state of charge is worth before and during it is their
    # mean, so energy bought at night counts with the chance that it takes the room of free sun
    day_of = {k: run for run in sun for k in range(run.first, min(run.last, len(stages)))}
    ways: list[tuple[list[float], list[float]]] = []
    for k in range(len(stages) - 1, -1, -1):
        run = day_of.get(k)
        if run is None:
            values[k] = back(stages[k], values[k + 1])
            continue
        if day_of.get(k + 1) is not run:
            ways = [values[k + 1]] * len(run.cases)
        ways = [back(make_stage(k, replace(slots[k], solar_w=power[k - run.first])), after)
                for (_p, power), after in zip(run.cases, ways)]
        free = [sum(p * w[0][i] for (p, _c), w in zip(run.cases, ways)) for i in range(n + 1)]
        held = [sum(p * w[1][i] for (p, _c), w in zip(run.cases, ways)) for i in range(n + 1)] if trading else free
        values[k] = (free, held)

    energy = min(capacity, max(0.0, b.capacity_kwh * b.soc / 100 - low))
    sold = bool(trading and b.sold_since_charge)
    objective = stage_cost(energy, stages[0], values[1], sold)[0]
    dispatch: list[DispatchSlot] = []
    total = 0.0
    for k, stage in enumerate(stages):
        s, h, net, *_ = stage
        _, end, bw, sold = stage_cost(energy, stage, values[k + 1], sold)
        grid = net + s.after_battery_w + bw
        total += _grid_cost(grid, h, s, max_import_w, max_export_w, real=True)
        surplus = max(0.0, -net)
        solar_charge = min(max(0.0, bw), surplus)
        grid_charge = max(0.0, bw - solar_charge)
        if grid_charge > 25:
            action = "charge_grid"
        elif solar_charge > 25:
            action = "charge_solar"
        elif bw < -25 and grid < -25 and -bw > max(0.0, net) + 25:
            action = "export"  # selling: discharging more than the house uses
        elif bw < -25:
            action = "discharge"
        elif net > 25 and b.max_discharge_w > 0 and energy > 1e-6:
            action = "hold"  # load present but the plan keeps the energy for later
        else:
            action = "idle"
        energy = end
        dispatch.append(DispatchSlot(
            s.start, s.end, s.paid_price, s.export_price, s.load_w, s.fixed_load_w, s.solar_w,
            bw, grid, grid_charge, solar_charge, 100 * (low + energy) / b.capacity_kwh, action,
            *(care_soc[k] if care_soc else (b.min_soc, b.max_soc)),
        ))
    return BatteryPlan(True, None, dispatch, total, baseline_cost(slots, max_import_w, max_export_w),
                       objective)
