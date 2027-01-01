"""The plans against an exact model, their limits over random days, and the days the clock changes."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
import itertools
import random
from zoneinfo import ZoneInfo

import pytest

from core import battery_plan
from core.battery_plan import BatterySpec, optimise
from core.consumption import ConsumptionForecast
from core.ev import EVPlanRequest
from core.grid import GridConnection
from core.planner import EVInput, make_plan
from core.solar import SolarForecast
from core.tariff import DynamicTariff, NetMetering
from core.timeline import Slot
from test_ev import make_ctrl

H = 3600.0
AMS = ZoneInfo("Europe/Amsterdam")


def _spec(**kw) -> BatterySpec:
    return BatterySpec(**{**dict(capacity_kwh=4.0, soc=50.0, min_soc=0, max_soc=100, max_charge_w=2000, max_discharge_w=2000,
                                 charge_efficiency=0.9, discharge_efficiency=((0, 0.9),), terminal_factor=0.0, energy_step_kwh=0.05), **kw})


def _cost(slots: list[Slot], b: BatterySpec, powers, limit: float) -> float | None:
    """What the battery powers cost (with wear), or None when they are not possible."""
    e = b.capacity_kwh * min(max(b.soc, b.min_soc), b.max_soc) / 100
    lo, hi, cost = b.capacity_kwh * b.min_soc / 100, b.capacity_kwh * b.max_soc / 100, 0.0
    for s, w in zip(slots, powers):
        e += w * s.hours / 1000 * 0.9 if w > 0 else w * s.hours / 1000 / 0.9
        grid = s.load_w - s.solar_w + w
        if e < lo - 1e-6 or e > hi + 1e-6 or grid > limit or (w < 0 and -w > max(0.0, s.load_w - s.solar_w) + 1e-6):
            return None
        cost += grid * s.hours / 1000 * (s.import_price if grid > 0 else s.export_price) + abs(w) * s.hours / 1000 * b.wear_cost
    return cost


@pytest.mark.parametrize("wear", [0.0, 0.06])
def test_battery_plan_against_every_combination(wear: float):
    for seed in range(12):
        r = random.Random(seed)
        slots = [Slot(k * H, (k + 1) * H, r.uniform(0.05, 0.6), 0.04, load_w=r.choice((400, 1200, 2000)),
                      solar_w=r.choice((0, 0, 1500, 3500))) for k in range(5)]
        b = _spec(soc=r.choice((10.0, 50.0, 90.0)), min_soc=10, max_soc=90, wear_cost=wear)
        plan = optimise(slots, b, 3500, 5000)
        got = _cost(slots, b, [d.battery_w for d in plan.dispatch], 3500 + 1)
        assert got is not None, (seed, [d.battery_w for d in plan.dispatch])
        levels = [sorted({-2000.0, -1000.0, -400.0, 0.0, 500.0, 1000.0, 2000.0, -max(0.0, min(2000.0, s.load_w - s.solar_w)),
                          max(0.0, min(2000.0, s.solar_w - s.load_w))}) for s in slots]
        best = min(c for p in itertools.product(*levels) if (c := _cost(slots, b, p, 3500)) is not None)
        assert got <= best + 0.012, (seed, got, best)


def test_limits_and_energy_balance_over_random_days():
    r = random.Random(3)
    for _ in range(60):
        slots, t = [], 0.0
        for _k in range(r.choice((4, 12, 24))):
            price = r.uniform(-0.3, 0.8)
            slots.append(Slot(t, t + 900, price, r.uniform(-0.3, price), load_w=r.choice((0, 300, 5000)),
                              fixed_load_w=r.choice((0, 0, 4000)), solar_w=r.choice((0, 2500, 9000))))
            t += 900
        lo, hi = r.choice((0, 10, 30)), r.choice((80, 100))
        b = _spec(capacity_kwh=r.choice((1.5, 5, 20)), soc=r.uniform(0, 100), min_soc=lo, max_soc=hi, energy_step_kwh=0.0,
                  allow_grid_charge=r.random() < 0.7, allow_export=r.random() < 0.5, trade_max_export_w=r.choice((0, 1000)))
        plan = optimise(slots, b, 6000, 3000)
        assert plan.valid
        soc = min(hi, max(lo, b.soc))
        for s, d in zip(slots, plan.dispatch):
            assert d.grid_w == pytest.approx(s.load_w + s.fixed_load_w - s.solar_w + d.battery_w, abs=0.5)
            assert lo - 0.01 <= d.soc <= hi + 0.01 and -b.max_discharge_w - 0.5 <= d.battery_w <= b.max_charge_w + 0.5
            kwh = d.battery_w / 4000
            assert (d.soc - soc) * b.capacity_kwh / 100 == pytest.approx(kwh * 0.9 if kwh > 0 else kwh / 0.9, abs=0.01)
            if not b.allow_grid_charge:
                assert d.battery_w <= max(0.0, s.solar_w - s.load_w - s.fixed_load_w) + 1
            soc = d.soc


def test_a_start_outside_the_range():
    dear = [Slot(k * H, (k + 1) * H, p, 0.05, load_w=1500) for k, p in enumerate((0.60, 0.60, 0.05, 0.60))]
    low = optimise(dear, _spec(soc=5, min_soc=20), 9000, 9000)
    assert all(d.battery_w >= -1 for d in low.dispatch[:2]) and low.dispatch[2].battery_w > 500  # nothing to give yet
    assert all(d.soc >= 20 - 0.01 for d in low.dispatch)
    sunny = [Slot(k * H, (k + 1) * H, 0.30, 0.05, solar_w=3000) for k in range(3)]
    full = optimise(sunny, _spec(soc=97, max_soc=90), 9000, 9000)
    assert all(d.battery_w <= 1 for d in full.dispatch)


def _make(start: float, hours: int, tariff, **kw):
    return make_plan(start, tariff, ConsumptionForecast(timezone="Europe/Amsterdam", extra_pct=0, fallback_w=500),
                     SolarForecast([]), GridConnection(phases=1, fuse_a=25, voltage=230, safety_margin_a=0), kw.pop("battery", None),
                     kw.pop("evs", []), **kw)


def test_a_negative_import_price_fills_the_battery_and_never_exports_from_it():
    slots = [Slot(k * H, (k + 1) * H, p, p - 0.02, load_w=500) for k, p in enumerate((0.20, -0.10, -0.10, 0.30))]
    plan = optimise(slots, _spec(soc=20, allow_export=True), 9000, 9000)
    assert plan.dispatch[0].battery_w <= 1 and sum(d.battery_w for d in plan.dispatch[1:3]) > 3000
    assert all(d.battery_w >= -1 for d in plan.dispatch if d.import_price < 0)


def test_net_metering_that_ends_within_the_plan():
    """Until midnight a kWh exported earns the import price; after it 0.05: sun is stored only after the change."""
    t0 = datetime(2026, 12, 31, 20, tzinfo=AMS).timestamp()
    end = datetime(2027, 1, 1, tzinfo=AMS).timestamp()
    tariff = DynamicTariff(import_blocks=[(t0 + k * H, t0 + (k + 1) * H, 0.30) for k in range(12)],
                           export_blocks=[(t0 + k * H, t0 + (k + 1) * H, 0.05) for k in range(12)],
                           net_metering=NetMetering(True, end))
    plan = _make(t0, 12, tariff)
    assert {round(s.export_price, 2) for s in plan.slots if s.end <= end} == {0.30}
    assert {round(s.export_price, 2) for s in plan.slots if s.start >= end} == {0.05}


@pytest.mark.parametrize(("day", "hours"), [("2027-03-28", 23), ("2027-10-31", 25), ("2027-06-01", 24)])
def test_a_day_the_clock_changes(day: str, hours: int):
    y, m, d = map(int, day.split("-"))
    start = datetime(y, m, d, tzinfo=AMS).timestamp()
    end = start + hours * H
    leave = datetime(y, m, d, 7, 30, tzinfo=AMS).timestamp()
    tariff = DynamicTariff(import_blocks=[(start + k * H, start + (k + 1) * H, 0.1 if k < 3 else 0.3) for k in range(hours)])
    plan = _make(start, hours, tariff, battery=_spec(energy_step_kwh=0.0),
                 evs=[EVInput("ev", EVPlanRequest(8.0, leave, 1400, 3700))])
    assert plan.valid and plan.slots[0].start == start and plan.slots[-1].end == end
    assert all(abs(a.end - b.start) < 1e-6 for a, b in zip(plan.slots, plan.slots[1:]))
    assert sum(s.hours for s in plan.slots) == pytest.approx(hours)
    ev = plan.ev["ev"]
    assert ev.shortfall_kwh < 0.01 and not any(w for s, w in zip(plan.slots, ev.power_by_slot) if s.start >= leave)
    assert datetime.fromtimestamp(leave, AMS).strftime("%H:%M") == "07:30"
    assert len(plan.battery.dispatch) == len(plan.slots)


def test_a_week_of_rolling_plans_stays_close_to_the_ideal():
    """Planned every four hours with the prices known then (tomorrow's from 13:00), against knowing the whole week."""
    r = random.Random(4)
    slots = []
    for k in range(7 * 24):
        h, d = k % 24, k // 24
        price = 0.24 + 0.09 * (17 <= h < 21) - 0.08 * (h < 5) + 0.05 * r.uniform(-1, 1) + 0.03 * (d % 3 - 1)
        sun = max(0.0, 1 - abs(h - 13) / 5) * r.uniform(500, 3500)
        slots.append(Slot(k * H, (k + 1) * H, price, price * 0.4, load_w=1300 if 17 <= h < 23 else 350, solar_w=sun))
    b = _spec(capacity_kwh=8, soc=30, min_soc=10, max_soc=95, max_charge_w=3000, max_discharge_w=3000, energy_step_kwh=0.1,
              terminal_factor=0.9)

    def cost(powers: list[float], soc: float) -> float:
        grid = [s.load_w - s.solar_w + w for s, w in zip(slots, powers)]
        left = (soc - b.soc) / 100 * b.capacity_kwh * 0.22  # what is in it more than at the start
        return sum(g / 1000 * (s.import_price if g > 0 else s.export_price) for g, s in zip(grid, slots)) - left

    powers, soc, k = [], b.soc, 0
    while k < len(slots):
        known = min(len(slots), (k // 24 + (2 if k % 24 >= 13 else 1)) * 24)
        for d in optimise(slots[k:known], replace(b, soc=soc), 9000, 9000).dispatch[:4]:
            powers.append(d.battery_w)
            soc = d.soc
        k = len(powers)
    ideal = optimise(slots, b, 9000, 9000).dispatch
    none, got, best = cost([0.0] * len(slots), b.soc), cost(powers, soc), cost([d.battery_w for d in ideal], ideal[-1].soc)
    assert best < none and (got - best) <= 0.15 * (none - best), (none, got, best)


def test_the_charging_current_is_never_rounded_up():
    for free, most in ((6.4, 0), (8.4, 8), (9.99, 9), (15.6, 14)):  # up only with the safety band free
        c = make_ctrl()
        amps = [c.step(float(t), free_a=free, wanted_a=16) for t in range(0, 4000, 10)]
        assert max(amps) <= free and amps[-1] == most


def test_the_battery_takes_the_sun_that_may_not_be_exported():
    """Selling now pays more than using it later, but at most 2 kW may go out: the rest goes into the battery."""
    slots = [Slot(k * H, (k + 1) * H, 0.30, 0.30, solar_w=3500) for k in range(2)] + [Slot(2 * H, 3 * H, 0.05, 0.0, load_w=200)]
    plan = optimise(slots, _spec(soc=0), 9000, 2000)
    assert all(d.grid_w >= -2000 - 1 for d in plan.dispatch)


def test_energy_left_at_the_end_is_worth_a_usual_low_price():
    """One hour at 0.10 does not make what is left worth 0.10: at 0.12 the battery is not emptied before the dear day
    that follows."""
    slots = [Slot(k * H, (k + 1) * H, p, 0.02, load_w=500) for k, p in enumerate((0.10, 0.28, 0.28, 0.28, 0.28, 0.12))]
    plan = optimise(slots, _spec(soc=100, allow_grid_charge=False, terminal_factor=0.9), 9000, 9000)
    assert plan.dispatch[-1].battery_w > -1 and all(d.battery_w < -499 for d in plan.dispatch[1:5])
    # with a price below zero in it: worth nothing below zero
    negative = [Slot(k * H, (k + 1) * H, -0.20, -0.20, load_w=500) for k in range(4)]
    assert optimise(negative, _spec(terminal_factor=0.9), 9000, 9000).valid


def _gated_case(seed: int, kwh_cost: float = 0.25) -> tuple[list[Slot], BatterySpec]:
    r = random.Random(seed)
    slots = [Slot(k * H, (k + 1) * H, r.uniform(0.18, 0.36), 0.08, load_w=r.choice([300, 800, 2500]),
                  solar_w=3000.0 if 10 <= k % 24 < 15 and seed % 2 else 0.0) for k in range(24)]
    stored = 5 * r.uniform(30, 90) / 100
    return slots, BatterySpec(5, stored * 20, 10, 100, 2500, 2500, wear_cost=0.01, gate_energy_kwh=stored,
                              gate_cost=stored * kwh_cost, gate_roundtrip=0.85)


def test_the_economic_gate_works_out_the_whole_plan_once(monkeypatch):
    """Which slots do not pay is found on a coarse grid; the plan is the one the full grid would have given."""
    solve, steps = battery_plan._optimise, []
    monkeypatch.setattr(battery_plan, "_optimise", lambda s, b, *a: steps.append(b.energy_step_kwh) or solve(s, b, *a))
    for seed in range(8):
        slots, b = _gated_case(seed)
        whole = battery_plan._gate_rounds(slots, b, 17000, 17000, ())[0]
        steps.clear()
        plan = optimise(slots, b, 17000, 17000)
        assert steps.count(0.0) == 1 and len(steps) > 1
        assert [d.battery_w for d in plan.dispatch] == pytest.approx([d.battery_w for d in whole.dispatch], abs=1)
        assert plan.cost == pytest.approx(whole.cost, abs=0.001)


def test_a_wrong_outline_of_the_economic_gate_does_not_stay_in_the_plan(monkeypatch):
    """The coarse grid can be wrong about a slot on the edge: one shut for nothing would cost money."""
    slots, b = _gated_case(3)
    whole = battery_plan._gate_rounds(slots, b, 17000, 17000, ())[0]
    rounds = battery_plan._gate_rounds

    def wrong(s, spec, *a):
        plan, shut = rounds(s, spec, *a)
        return plan, shut if spec.energy_step_kwh == 0 else frozenset(range(len(s)))

    monkeypatch.setattr(battery_plan, "_gate_rounds", wrong)
    assert any(d.battery_w < -50 for d in whole.dispatch)
    assert optimise(slots, b, 17000, 17000).cost == pytest.approx(whole.cost, abs=0.001)
