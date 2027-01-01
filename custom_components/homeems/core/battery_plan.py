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

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
import math

from .sun_room import SunRun
from .timeline import Slot, interp_curve

INF = math.inf
OVERLOAD_PENALTY = 10.0  # currency per kWh above the connection limit (at prices of around 0.10-1 per kWh)
# after selling, house use that the battery does not cover (it buys from the grid) costs this much extra per kWh:
# selling may only use what the house will not need until the battery is charged again
UNCOVERED_AFTER_SALE = 1.0
ROUGH_STEPS = 50  # steps of the stored energy where only an outline of the plan is needed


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


def battery_surplus(s: Slot, solar_w: float | None = None) -> float:
    """The sun the battery may take: what the loads before it in the order leave."""
    return max(0.0, (s.solar_w if solar_w is None else solar_w) - s.load_w - (s.fixed_load_w - s.after_battery_w))


def grid_cost(grid_w: float, h: float, s: Slot, max_import: float, max_export: float, real: bool = False,
              penalty: float = OVERLOAD_PENALTY) -> float:
    """What the grid exchange costs; with self-consumption (``s.solar_free``) the plan counts the sun exported at its
    solar price (nothing), so it keeps the sun at home; ``real``: what it really costs, for the totals shown (the
    penalty for more than the connection may take or give only steers)."""
    if grid_w >= 0:
        cost = grid_w * h / 1000 * (s.paid_price if real else s.import_price)
        if grid_w > max_import and not real:
            cost += (grid_w - max_import) * h / 1000 * penalty
        return cost
    exp = -grid_w
    sun = 0.0 if real or not s.solar_free else min(exp, battery_surplus(s))
    cost = -((exp - sun) * s.export_price + sun * s.solar_price) * h / 1000
    if exp > max_export and not real:
        cost += (exp - max_export) * h / 1000 * penalty
    return cost


def baseline_cost(slots: Sequence[Slot], max_import: float, max_export: float) -> float:
    total = 0.0
    for s in slots:
        total += grid_cost(s.load_w + s.fixed_load_w - s.solar_w, s.hours, s, max_import, max_export, real=True)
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
    if battery.gate_roundtrip is None:
        return _optimise(slots, battery, max_import_w, max_export_w, frozenset(), sun)
    # which slots those are shows on a rough grid too, so that the plan itself is worked out in full only once (on a small
    # home server a plan of two days in quarters takes many seconds, and one is made every few minutes)
    outline = rough(battery)
    plan, blocked = _gate_rounds(slots, outline, max_import_w, max_export_w, sun)
    if not plan.valid or outline.energy_step_kwh == battery.energy_step_kwh:
        return plan
    plan = _optimise(slots, battery, max_import_w, max_export_w, blocked, sun)
    found = gated_slots(slots, plan, battery)
    if blocked <= found and not any(plan.dispatch[k].battery_w < 0 for k in found - blocked):
        return plan
    # now and then a slot is on the edge and the rough grid was wrong about it: then all of it in full
    return _gate_rounds(slots, battery, max_import_w, max_export_w, sun)[0]


def _gate_rounds(slots: Sequence[Slot], battery: BatterySpec, max_import_w: float, max_export_w: float,
                 sun: Sequence[SunRun]) -> tuple[BatteryPlan, frozenset[int]]:
    """The plan without the discharging that does not pay, and the slots where it does not."""
    blocked: frozenset[int] = frozenset()
    plan = _optimise(slots, battery, max_import_w, max_export_w, blocked, sun)
    if not plan.valid:
        return plan, blocked
    for k in range(4):
        found = gated_slots(slots, plan, battery)
        if found == blocked or (k and found <= blocked):
            break
        blocked = found if k == 0 else blocked | found  # grows from the second round: always ends
        plan = _optimise(slots, battery, max_import_w, max_export_w, blocked, sun)
    return plan, blocked


def rough(b: BatterySpec) -> BatterySpec:
    """The same battery on a coarser grid (one with a grid of its own keeps it)."""
    return b if b.energy_step_kwh else replace(
        b, energy_step_kwh=max(0.02, b.capacity_kwh * (b.max_soc - b.min_soc) / 100 / ROUGH_STEPS))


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
        if battery_surplus(s) <= 50:
            continue
        if runs and s.start - slots[runs[-1][-1]].end <= 2 * 3600 + 1:
            runs[-1].append(k)  # a cloud or a short load: still the same stretch of sun
        else:
            runs.append([k])
    prev_end = -1
    for run in runs:
        surplus = sum(battery_surplus(slots[k]) * slots[k].hours / 1000
                      for k in range(run[0], run[-1] + 1))
        if surplus >= full_kwh * b.care_sun_margin:
            for k in range(prev_end + 1, run[-1] + 1):
                bands[k][0] = b.min_soc  # the sun fills it again: it may be used down to the minimum
            for k in range(run[0], run[-1] + 1):
                bands[k][1] = b.max_soc  # and filled to the top by that sun
        prev_end = run[-1]
    return [(a, z) for a, z in bands]


def _solve_rising(f: Callable[[float], float], target: float, lo: float, hi: float) -> float:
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


class Efficiency:
    """What a battery loses on the way in and out, and the AC power that goes with a power of the cells (DC).

    The dynamic programme asks the same conversions millions of times: each one is computed once and kept (a plan took
    minutes on a small home server otherwise)."""

    __slots__ = ("_charge_curve", "_discharge_curve", "_charging", "_discharging")

    def __init__(self, charge: float | Sequence[tuple[float, float]], discharge: Sequence[tuple[float, float]]) -> None:
        """``charge`` and ``discharge`` as in ``BatterySpec``."""
        points = [(0.0, float(charge))] if isinstance(charge, (int, float)) else list(charge)
        self._charge_curve = sorted(points or [(0.0, 0.95)])
        self._discharge_curve = sorted(discharge or [(0.0, 0.95)])
        self._charging: dict[float, float] = {}
        self._discharging: dict[float, float] = {}

    def charge(self, ac_w: float) -> float:
        """Charge efficiency at a charging power."""
        return min(1.0, max(0.01, interp_curve(self._charge_curve, ac_w)))

    def discharge(self, ac_w: float) -> float:
        """Discharge efficiency at an AC power."""
        return min(1.0, max(0.01, interp_curve(self._discharge_curve, ac_w)))

    def ac_to_store(self, dc_w: float) -> float:
        """The charging power that stores ``dc_w``: ac * eta(ac) = dc."""
        if dc_w <= 0:
            return 0.0
        key = round(dc_w, 4)
        v = self._charging.get(key)
        if v is None:
            v = self._charging[key] = _solve_rising(lambda ac: ac * self.charge(ac), key, key, key / 0.01)
        return v

    def ac_given(self, dc_w: float) -> float:
        """The AC power a DC power gives: ac / eta(ac) = dc. Taking eta at the DC power instead would give a
        few watts too much, and a plan that covers the house exactly would look like selling those watts."""
        if dc_w <= 0:
            return 0.0
        key = round(dc_w, 4)
        v = self._discharging.get(key)
        if v is None:
            v = self._discharging[key] = _solve_rising(lambda ac: ac / self.discharge(ac), key, 0.0, key)
        return v


@dataclass(slots=True)
class Store:
    """The energy the plan works with: kWh above the minimum state of charge, on a grid of ``steps`` steps."""

    low_kwh: float  # what the minimum state of charge holds
    capacity_kwh: float  # from there to the maximum state of charge
    steps: int
    step_kwh: float
    reserve_kwh: float  # the trade reserve
    refilled_kwh: float  # charged this far again after selling: the buffer is free for the house

    @classmethod
    def of(cls, b: BatterySpec) -> Store:
        low = b.capacity_kwh * b.min_soc / 100
        capacity = b.capacity_kwh * (b.max_soc - b.min_soc) / 100
        step = b.energy_step_kwh or max(0.02, capacity / 150)
        n = max(1, math.ceil(capacity / step)) if capacity > 0 else 0
        reserve = max(0.0, b.capacity_kwh * max(b.trade_reserve_soc, b.min_soc) / 100 - low)
        return cls(low, capacity, n, capacity / n if n else 1.0, reserve, reserve + 0.5 * (capacity - reserve))

    def above_minimum(self, total_kwh: float) -> float:
        """What ``total_kwh`` in the battery is on this scale, within its ends."""
        return min(self.capacity_kwh, max(0.0, total_kwh - self.low_kwh))

    def value_at(self, values: list[float], e: float) -> float:
        """``values`` (one per step of the grid) at energy ``e``, between two steps in proportion."""
        n = self.steps
        if not n:
            return values[0]
        x = min(n, max(0.0, e / self.step_kwh))
        i = int(x)
        f = x - i
        if i >= n or f < 1e-9:
            return values[min(i, n)]
        return values[i] * (1 - f) + values[i + 1] * f


@dataclass(slots=True)
class Stage:
    """What the battery may do in one slot. Powers are AC (W); the energies are what they do to the store in the whole
    slot, with the losses."""

    k: int
    slot: Slot
    hours: float
    net_w: float  # house and other loads less the sun (+ = from the grid), without a load after the battery in the order
    supply_w: float  # what discharging may cover
    max_charge_w: float
    max_discharge_w: float
    gain_kwh: float  # at full charging power
    loss_kwh: float  # at full discharging power
    sun_kwh: float | None  # taking just the sun that is left (None: none left, or no charging)
    cover_kwh: float | None  # covering just what is taken from the grid (None: nothing, or no discharging)
    house_kwh: float  # covering just what it may supply
    care_soc: tuple[float, float] | None  # the Battery Care Mode band (state of charge, %); None: off
    care_kwh: tuple[float, float] | None  # the same band on the scale of the store


def make_stage(k: int, s: Slot, b: BatterySpec, store: Store, eff: Efficiency, blocked: bool = False,
               care_soc: tuple[float, float] | None = None) -> Stage:
    """The limits of slot ``k``. ``blocked``: discharging does not pay against what the stored energy cost."""
    h = s.hours
    # without a load after the battery in the order (a car): it takes from the grid what the sun leaves it. This is
    # what the battery may take and supply; what the grid costs is counted with that load (``best_step``)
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
    if blocked:
        max_dis_w = 0.0
    if b.allow_grid_charge:
        max_ch_w = b.max_charge_w
    else:
        max_ch_w = min(b.max_charge_w, max(0.0, -net))

    def stored(ac_w: float) -> float:
        return ac_w * h / 1000 * eff.charge(ac_w)

    def taken(ac_w: float) -> float:  # discharge energy (DC), limited by AC power / efficiency
        return ac_w * h / 1000 / eff.discharge(ac_w)

    return Stage(
        k, s, h, net, supp, max_ch_w, max_dis_w,
        gain_kwh=stored(max_ch_w),
        loss_kwh=taken(max_dis_w) if max_dis_w > 0 else 0.0,
        sun_kwh=stored(min(-net, max_ch_w)) if net < 0 and max_ch_w > 0 else None,
        cover_kwh=taken(min(net, max_dis_w)) if net > 0 and max_dis_w > 0 else None,
        house_kwh=taken(min(supp, max_dis_w)) if supp > 0 and max_dis_w > 0 else 0.0,
        care_soc=care_soc,
        care_kwh=(store.above_minimum(b.capacity_kwh * care_soc[0] / 100),
                  store.above_minimum(b.capacity_kwh * care_soc[1] / 100)) if care_soc else None)


def candidates(e: float, stage: Stage, store: Store, eff: Efficiency) -> list[tuple[float, float, bool]]:
    """Everything worth trying from energy ``e`` in this slot, as (energy at the end, battery power W, whether that is
    below the reserve: allowed only while nothing was sold)."""
    h, net, care = stage.hours, stage.net_w, stage.care_kwh
    max_ch_w, max_dis_w = stage.max_charge_w, stage.max_discharge_w
    reserve, n, q = store.reserve_kwh, store.steps, store.step_kwh
    if h <= 0:
        return [(e, 0.0, False)]
    gain = min(stage.gain_kwh, store.capacity_kwh - e)
    loss = min(stage.loss_kwh, e)
    lo, hi = e - max(0.0, loss), e + max(0.0, gain)
    ends = {lo, hi, e}
    # exact self-consumption points
    if stage.cover_kwh is not None:
        ends.add(max(lo, e - stage.cover_kwh))
    first = e
    if stage.sun_kwh is not None:
        full_sun = min(hi, e + stage.sun_kwh)
        ends.add(full_sun)
        # a car after the battery in the order: while there is room the battery takes the sun first, as the control does,
        # also when that makes the car buy dearer. Leaving that sun to the car is no choice the plan has
        if stage.slot.after_battery_w > 0:
            first = full_sun
            if care:
                first = min(first, max(e, care[1]))  # the control stops at the care band
            ends.add(first)
    if care:
        ends.update(x for x in care if lo <= x <= hi)  # exactly to the edge of the care band
    if lo < reserve < e:
        ends.add(reserve)  # sell, or after selling supply the house, down to the reserve
    house = e - stage.house_kwh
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
            bw = min(max_ch_w, eff.ac_to_store(delta / (h / 1000))) if delta > 0 else 0.0
        else:
            bw = -min(max_dis_w, eff.ac_given(-delta / (h / 1000)))
            selling = -bw > max(0.0, net) + 1
            below = end < reserve - 1e-9
            if selling and below:
                continue  # the reserve is a buffer once energy is sold: not for selling, not for the house
        out.append((end, bw, below))
    return out


def sold_after(sold: bool, battery_w: float, net_w: float, end: float, store: Store) -> bool:
    """Whether energy was sold and the battery not charged again since, after a slot that ends at ``end`` kWh."""
    if max(0.0, -battery_w - max(0.0, net_w)) > 1:
        return True
    if battery_w > 25 and end >= store.refilled_kwh - 1e-9:
        return False
    return sold


# the cheapest cost-to-go per step of the stored energy: as it is, and with the trade reserve holding (sold since charged)
Values = tuple[list[float], list[float]]


@dataclass(slots=True)
class Step:
    """The best decision in a slot from one state of charge."""

    cost: float  # of this slot and all after it
    end: float  # the stored energy after it
    battery_w: float
    sold: bool  # sold since charged, after it


def _optimise(
    slots: Sequence[Slot],
    battery: BatterySpec,
    max_import_w: float,
    max_export_w: float,
    blocked: frozenset[int],
    sun: Sequence[SunRun] = (),
) -> BatteryPlan:
    """The cheapest schedule with no discharging in the slots ``blocked``: what every state of charge is worth, worked
    out backwards, and then the way through it from the charge now (``_follow``)."""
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
    store = Store.of(b)
    eff = Efficiency(b.charge_efficiency, b.discharge_efficiency)
    n, q = store.steps, store.step_kwh
    # what is left at the end is worth a usual low price (a third of the time is cheaper): one very cheap hour says
    # little about the day after, and going by it emptied the battery for too little on the last evening
    prices = sorted(s.import_price for s in slots)
    terminal_price = max(0.0, prices[len(prices) // 3]) * b.terminal_factor * eff.discharge(b.max_discharge_w / 2)
    care = care_bands(slots, b, eff.charge(b.max_charge_w))

    def stage_of(k: int, s: Slot) -> Stage:
        return make_stage(k, s, b, store, eff, k in blocked, care[k] if care else None)

    stages = [stage_of(k, s) for k, s in enumerate(slots)]
    seen: dict[tuple[int, float], list[tuple[float, float, bool]]] = {}

    def decisions(e: float, stage: Stage, sold: bool) -> list[tuple[float, float]]:
        """Candidate (end_energy, battery_w) pairs from energy ``e``."""
        key = (stage.k, e)
        found = seen.get(key)
        if found is None:
            found = seen[key] = candidates(e, stage, store, eff)
        return [(end, bw) for end, bw, below in found if not (below and sold)]

    def best_step(e: float, stage: Stage, after: Values, sold: bool) -> Step:
        s, h, net, supp, band = stage.slot, stage.hours, stage.net_w, stage.supply_w, stage.care_kwh
        best = Step(INF, e, 0.0, sold)
        for end, bw in decisions(e, stage, sold):
            grid = net + s.after_battery_w + bw  # the whole meter: sun stored is sun a car that charges has to buy
            cost = grid_cost(grid, h, s, max_import_w, max_export_w, penalty=penalty)
            sold_w = max(0.0, -bw - max(0.0, net))  # battery power that goes to the grid
            if sold_w > 0:
                cost += b.trade_min_margin * sold_w * h / 1000
            if sold and supp > 0 and bw < 0.5 * b.max_charge_w:
                cost += UNCOVERED_AFTER_SALE * scale * max(0.0, supp + min(0.0, bw)) * h / 1000
            flag = sold_after(sold, bw, net, end, store)
            cost += b.wear_cost * abs(end - e) + store.value_at(after[flag], end) + abs(end - e) * 1e-7
            if band:
                outside = max(0.0, end - band[1]) + max(0.0, band[0] - end)
                cost += b.care_cost * scale * outside * h
            if cost < best.cost - 1e-12:
                best = Step(cost, end, bw, flag)
        return best

    # values[k]: what every state of charge costs from stage k on
    trading = b.allow_export
    terminal = [-(i * q) * terminal_price for i in range(n + 1)]
    values: list[Values] = [([], [])] * (len(stages) + 1)
    values[-1] = (terminal, terminal)

    def back(stage: Stage, after: Values) -> Values:
        free = [best_step(i * q, stage, after, False).cost for i in range(n + 1)]
        held = [best_step(i * q, stage, after, True).cost for i in range(n + 1)] if trading else free
        seen.clear()  # only this stage asks again
        return free, held

    # a day of sun is worked out for every way it can go; what a state of charge is worth before and during it is their
    # mean, so energy bought at night counts with the chance that it takes the room of free sun
    day_of = {k: run for run in sun for k in range(run.first, min(run.last, len(stages)))}
    ways: list[Values] = []
    for k in range(len(stages) - 1, -1, -1):
        run = day_of.get(k)
        if run is None:
            values[k] = back(stages[k], values[k + 1])
            continue
        if day_of.get(k + 1) is not run:
            ways = [values[k + 1]] * len(run.cases)
        ways = [back(stage_of(k, replace(slots[k], solar_w=power[k - run.first])), after)
                for (_p, power), after in zip(run.cases, ways)]
        free = [sum(p * w[0][i] for (p, _c), w in zip(run.cases, ways)) for i in range(n + 1)]
        held = [sum(p * w[1][i] for (p, _c), w in zip(run.cases, ways)) for i in range(n + 1)] if trading else free
        values[k] = (free, held)

    return _follow(stages, values, best_step, b, store, terminal_price, max_import_w, max_export_w)


def _follow(stages: Sequence[Stage], values: Sequence[Values], best_step: Callable[[float, Stage, Values, bool], Step],
            b: BatterySpec, store: Store, terminal_price: float, max_import_w: float, max_export_w: float) -> BatteryPlan:
    """The plan from the charge now: the best step slot after slot, with the energy as it comes out (not rounded to the
    grid), what the battery then does, and what it all costs."""
    energy = store.above_minimum(b.capacity_kwh * b.soc / 100)
    sold = bool(b.allow_export and b.sold_since_charge)
    objective = 0.0
    dispatch: list[DispatchSlot] = []
    total = 0.0
    for k, stage in enumerate(stages):
        s, net = stage.slot, stage.net_w
        step = best_step(energy, stage, values[k + 1], sold)
        bw, sold = step.battery_w, step.sold
        # the sum of what the steps chosen cost, not the value of the start: that is interpolated on the grid
        objective += step.cost - store.value_at(values[k + 1][sold], step.end)
        grid = net + s.after_battery_w + bw
        total += grid_cost(grid, stage.hours, s, max_import_w, max_export_w, real=True)
        solar_charge = min(max(0.0, bw), max(0.0, -net))
        grid_charge = max(0.0, bw - solar_charge)
        action = _action(bw, grid, net, grid_charge, solar_charge, b.max_discharge_w > 0 and energy > 1e-6)
        energy = step.end
        dispatch.append(DispatchSlot(
            s.start, s.end, s.paid_price, s.export_price, s.load_w, s.fixed_load_w, s.solar_w,
            bw, grid, grid_charge, solar_charge, 100 * (store.low_kwh + energy) / b.capacity_kwh, action,
            *(stage.care_soc or (b.min_soc, b.max_soc)),
        ))
    return BatteryPlan(True, None, dispatch, total, baseline_cost([st.slot for st in stages], max_import_w, max_export_w),
                       objective - energy * terminal_price)


def _action(battery_w: float, grid_w: float, net_w: float, grid_charge_w: float, solar_charge_w: float, can_give: bool) -> str:
    """What the battery does in a slot, in one word. ``can_give``: it holds energy it could discharge."""
    if grid_charge_w > 25:
        return "charge_grid"
    if solar_charge_w > 25:
        return "charge_solar"
    if battery_w < -25 and grid_w < -25 and -battery_w > max(0.0, net_w) + 25:
        return "export"  # selling: discharging more than the house uses
    if battery_w < -25:
        return "discharge"
    if net_w > 25 and can_give:
        return "hold"  # load present but the plan keeps the energy for later
    return "idle"
