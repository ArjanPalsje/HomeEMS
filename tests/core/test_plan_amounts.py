"""The amounts a plan shows: what will be paid, without what only steers the choice."""

from dataclasses import replace
import random

import pytest
from core.battery_plan import BatterySpec, grid_cost, optimise
from core.co2 import surcharge, weight
from core.consumption import ConsumptionForecast
from core.ev import EVPlanRequest, plan_ev
from core.grid import GridConnection
from core.planner import EVInput, PlannerConfig, make_plan
from core.tariff import DynamicTariff
from core.timeline import Slot

H = 3600.0
T0 = 1_782_864_000.0  # midnight UTC


@pytest.mark.parametrize("limits", [(2500.0, 17000.0), (17000.0, 2000.0)])
def test_what_a_plan_costs_is_what_is_paid_also_beyond_the_limits_of_the_connection(limits):
    """The penalty that keeps the plan within the limits is no money: not in the cost shown, nor in the saving."""
    slots = [Slot(T0 + k * H, T0 + (k + 1) * H, 0.25, 0.05, load_w=4500.0 if k == 18 else 400.0,
                  solar_w=5000.0 if 10 <= k < 15 else 0.0) for k in range(24)]
    plan = optimise(slots, BatterySpec(5, 30, 10, 100, 1500, 1500), *limits)
    paid = sum(d.grid_w / 1000 * (0.25 if d.grid_w > 0 else 0.05) for d in plan.dispatch)
    without = sum(w / 1000 * (0.25 if w > 0 else 0.05) for w in (s.load_w - s.solar_w for s in slots))
    assert plan.cost == pytest.approx(paid) and plan.cost_without_battery == pytest.approx(without)


def _paid_for_the_car(slots: list[Slot], plan) -> float:
    """Each slot's own sun first, the rest from the grid at the price expected there."""
    cost = 0.0
    for k, s in enumerate(slots):
        w = plan.mean_power(k, s)
        sun = min(w, max(0.0, s.solar_w - s.load_w))
        cost += (sun * s.solar_price + (w - sun) * (s.predicted if s.predicted is not None else s.paid_price)) * s.hours / 1000
    return cost


@pytest.mark.parametrize("kwh, deadline_h", [(3.0, 8), (14.0, 8), (20.0, 3)])
def test_the_cost_of_the_car_is_without_what_only_steers_the_plan(kwh, deadline_h):
    """The surcharge for CO2 and the caution on a predicted price choose the hours, they are not paid."""
    plain = [Slot(k * H, (k + 1) * H, 0.20 + 0.01 * k, 0.05, solar_w=2000.0 if k == 1 else 0.0) for k in range(8)]
    steered = [replace(s, import_price=s.import_price + 0.06 + (0.03 if k >= 5 else 0.0), extra=0.06,
                       predicted=s.import_price if k >= 5 else None) for k, s in enumerate(plain)]
    plan = plan_ev(steered, EVPlanRequest(kwh, deadline_h * H, 1380, 3680), 17000)
    assert plan.cost == pytest.approx(_paid_for_the_car(steered, plan), abs=1e-6)
    assert sum(plan.cost_by_slot) == pytest.approx(plan.cost)


def test_clean_hours_that_are_not_enough_still_show_what_the_car_costs():
    grams = [(T0 + k * H, T0 + (k + 1) * H, 100.0 if k == 10 else 300.0 + 10 * k) for k in range(24)]
    tariff = DynamicTariff(import_blocks=[(T0 + k * H, T0 + (k + 1) * H, 0.25) for k in range(24)])
    cfg = PlannerConfig(slot_s=3600, surcharge=surcharge(grams, weight("clean", 0, [0.25], [v for _a, _b, v in grams])))
    plan = make_plan(T0, tariff, ConsumptionForecast(fallback_w=300, extra_pct=0), None, GridConnection(3, fuse_a=25), None,
                     [EVInput("car", EVPlanRequest(20.0, T0 + 20 * H, 1400, 5500))], config=cfg)
    assert plan.ev["car"].cost == pytest.approx(20.0 * 0.25, abs=0.01)


def test_the_objective_is_the_cost_of_the_schedule_that_is_returned():
    """Also on a coarse grid: V2X compares plans by it."""
    for seed in range(40):
        r = random.Random(seed)
        slots = [Slot(k * H, (k + 1) * H, r.uniform(0.1, 0.4), r.uniform(0.0, 0.15), load_w=r.choice([300, 900, 3500]),
                      solar_w=r.choice([0, 0, 1500, 4000])) for k in range(24)]
        b = BatterySpec(8, r.uniform(20, 80), 10, 100, 3000, 3000, charge_efficiency=0.94, discharge_efficiency=((0, 0.93),),
                        wear_cost=0.01, energy_step_kwh=0.4)
        plan = optimise(slots, b, 4000, 3000)
        real, soc = 0.0, b.soc
        for s, d in zip(slots, plan.dispatch):
            real += grid_cost(d.grid_w, 1.0, s, 4000, 3000) + b.wear_cost * abs(d.soc - soc) / 100 * b.capacity_kwh
            soc = d.soc
        worth = sorted(s.import_price for s in slots)[8] * b.terminal_factor * 0.93
        assert plan.objective == pytest.approx(real - worth * (soc - b.min_soc) / 100 * b.capacity_kwh, abs=1e-5)
