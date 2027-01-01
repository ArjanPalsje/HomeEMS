"""Who the plan gives the sun and the room of the connection first: the home battery, the cars and the devices."""

import math
import random

import pytest
from core.battery_plan import BatterySpec, battery_surplus
from core.consumption import ConsumptionForecast
from core.ev import EVPlanRequest
from core.flexload import KIND_SWITCHED, LEVEL_SURPLUS, FlexSpec
from core.grid import GridConnection
from core.planner import EVInput, FlexInput, PlannerConfig, make_plan
from core.solar import SolarForecast
from core.tariff import DynamicTariff
from core.timeline import Slot

H = 3600.0
T0 = 1_782_864_000.0  # midnight UTC


# --- who goes first --------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("order", [("late", "early"), ("early", "late")])
def test_the_car_that_leaves_first_gets_the_room_whatever_the_order_of_the_chargers(order):
    prices = [0.10, 0.10, 0.40, 0.40, 0.10, 0.10, 0.10, 0.10]
    tariff = DynamicTariff(import_blocks=[(k * H, (k + 1) * H, p) for k, p in enumerate(prices)])
    cars = {"late": EVInput("late", EVPlanRequest(7, 8 * H, 1380, 3680)), "early": EVInput("early", EVPlanRequest(7, 2 * H, 1380, 3680)),
            "sun": EVInput("sun", EVPlanRequest(7, None, 1380, 3680, solar_only=True))}
    plan = make_plan(0.0, tariff, ConsumptionForecast(fallback_w=0, extra_pct=0), None,
                     GridConnection(phases=1, fuse_a=20, safety_margin_a=0), None, [cars["sun"], *(cars[k] for k in order)])
    assert [plan.ev[k].shortfall_kwh for k in order] == pytest.approx([0, 0], abs=0.01)


def test_the_order_of_a_full_connection_goes_before_the_departure():
    """A car placed before the battery's grid charging keeps its place, also when another one leaves earlier."""
    tariff = DynamicTariff(import_blocks=[(k * H, (k + 1) * H, 0.2) for k in range(4)])
    first = EVInput("first", EVPlanRequest(14, 4 * H, 1380, 3680), grid_priority=True)
    early = EVInput("early", EVPlanRequest(14, 3.9 * H, 1380, 3680))
    plan = make_plan(0.0, tariff, ConsumptionForecast(fallback_w=0, extra_pct=0), None,
                     GridConnection(phases=1, fuse_a=20, safety_margin_a=0), None, [early, first])
    assert plan.ev["first"].shortfall_kwh < 0.01 < plan.ev["early"].shortfall_kwh


@pytest.mark.parametrize("solar_only", [True, False])
@pytest.mark.parametrize("first", ["late", "early"])
def test_the_sun_of_the_plan_goes_to_the_cars_in_the_order_of_the_surplus(first, solar_only):
    """Sun for one car. The one that leaves first is planned first, but when the sun goes to the other it would charge
    beside it from the grid in the dear hours of the day: then it takes the cheap night."""
    tariff = DynamicTariff(import_blocks=[(h * H, (h + 1) * H, 0.35 if h < 16 else 0.10) for h in range(30)],
                           export_blocks=[(0, 30 * H, 0.05)])
    sun = SolarForecast([[(2 * H, 9 * H, 4000)]])
    rank = {"late": 0, "early": 1} if first == "late" else {"late": 1, "early": 0}
    cars = [EVInput("early", EVPlanRequest(11, 22 * H, 1380, 3680), sun_rank=rank["early"]),
            EVInput("late", EVPlanRequest(26, None if solar_only else 30 * H, 1380, 3680, solar_only=solar_only), sun_rank=rank["late"])]
    plan = make_plan(0.0, tariff, ConsumptionForecast(fallback_w=0, extra_pct=0), sun,
                     GridConnection(phases=1, fuse_a=40, safety_margin_a=0), None, cars)
    by_day = sum(w * (s.end - s.start) for s, w in zip(plan.slots, plan.ev["early"].power_by_slot) if s.end <= 16 * H) / 3.6e6
    assert by_day == pytest.approx(0 if first == "late" else 11, abs=0.01) and plan.ev["early"].shortfall_kwh < 0.01


def test_the_sun_a_car_has_no_use_for_is_for_the_next_one():
    """The first car in the order needs 4 kWh: what comes after that is for the other one."""
    tariff = DynamicTariff(import_blocks=[(h * H, (h + 1) * H, 0.35 if h < 16 else 0.10) for h in range(30)],
                           export_blocks=[(0, 30 * H, 0.05)])
    cars = [EVInput("early", EVPlanRequest(7, 22 * H, 1380, 3680), sun_rank=1),
            EVInput("late", EVPlanRequest(4, 30 * H, 1380, 3680), sun_rank=0)]
    plan = make_plan(0.0, tariff, ConsumptionForecast(fallback_w=0, extra_pct=0), SolarForecast([[(2 * H, 9 * H, 4000)]]),
                     GridConnection(phases=1, fuse_a=40, safety_margin_a=0), None, cars)
    sunny = [w for s, w in zip(plan.slots, plan.ev["early"].power_by_slot) if 2 * H <= s.start < 9 * H]
    assert sum(sunny) * 900 / 3.6e6 == pytest.approx(7, abs=0.01) and max(sunny[:4]) == 0


# --- the sun: the home battery first, the car and the devices what it leaves --------------------------------------------
def _sunny(seed: int):
    r = random.Random(seed)
    imp = [0.27 + 0.07 * math.cos((h % 24 - 19) / 12 * math.pi) + r.uniform(-0.03, 0.03) - (0.08 if 10 <= h % 24 < 16 else 0)
           for h in range(24)]
    tariff = DynamicTariff(import_blocks=[(T0 + h * H, T0 + (h + 1) * H, p) for h, p in enumerate(imp)],
                           export_blocks=[(T0 + h * H, T0 + (h + 1) * H, p - 0.14) for h, p in enumerate(imp)])
    peak = r.choice([4500, 6000])
    sun = SolarForecast([[(T0 + h * H, T0 + (h + 1) * H, peak * math.sin((h - 5.5) / 14 * math.pi)) for h in range(6, 19)]])
    return tariff, sun, BatterySpec(5, r.uniform(10, 40), 10, 100, 3000, 3000)


def test_no_grid_charging_at_night_to_make_room_for_a_car_on_the_same_sun():
    """The sun of the day is enough for the battery and the car. The car is planned on what the battery, which goes
    first, leaves: not on morning sun the battery takes, which made the battery buy at night."""
    for seed in range(12):
        tariff, sun, bat = _sunny(seed)
        car = EVInput("car", EVPlanRequest(6.0, T0 + 18 * H, 1380, 3680))
        plan = make_plan(T0, tariff, ConsumptionForecast(fallback_w=350, extra_pct=0), sun, GridConnection(3, fuse_a=25), bat, [car],
                         config=PlannerConfig(slot_s=3600, solar_free=True))
        alone = make_plan(T0, tariff, ConsumptionForecast(fallback_w=350, extra_pct=0), sun, GridConnection(3, fuse_a=25), bat,
                          config=PlannerConfig(slot_s=3600, solar_free=True))
        night = [sum(d.grid_charge_w for d in p.battery.dispatch if d.start < T0 + 6 * H) / 1000 for p in (plan, alone)]
        assert night[0] <= night[1] + 0.5, seed  # the car is no reason to buy more at night


@pytest.mark.parametrize("before", [False, True])
def test_a_device_after_the_battery_is_planned_on_the_sun_the_battery_leaves(before):
    """A surplus of 3 kW that the battery takes until it is full is no surplus for a device after it in the order; a
    device placed before the battery does get it."""
    tariff = DynamicTariff(import_blocks=[(k * H, (k + 1) * H, 0.30) for k in range(10)],
                           export_blocks=[(k * H, (k + 1) * H, 0.05) for k in range(10)])
    sun = SolarForecast([[(k * H, (k + 1) * H, 3300.0) for k in range(8)]])
    bat = BatterySpec(9, 0, 0, 100, 3000, 3000, charge_efficiency=1.0, discharge_efficiency=((0, 1.0),))
    plan = make_plan(0.0, tariff, ConsumptionForecast(fallback_w=200, extra_pct=0), sun, GridConnection(3, fuse_a=25), bat,
                     config=PlannerConfig(slot_s=3600), flex=[FlexInput(
                         "boiler", FlexSpec(KIND_SWITCHED, 2000, surplus_w=2000), after_battery=not before)])
    on = [k for k, lv in enumerate(plan.flex["boiler"].levels) if lv == LEVEL_SURPLUS]
    assert on == (list(range(8)) if before else [3, 4, 5, 6, 7])
    if not before:
        assert all(d.grid_w < 1 for d in plan.battery.dispatch[:8])  # nothing bought for it, nor for the battery
        assert [s.loads.get("boiler", 0) for s in plan.slots[:8]] == [0, 0, 0, 2000, 2000, 2000, 2000, 2000]
        assert all(s.solar_w == 3300 for s in plan.slots[:8])  # the sun of the plan itself stays whole


def test_a_device_between_the_battery_and_the_cars_leaves_the_battery_its_sun():
    tariff = DynamicTariff(import_blocks=[(k * H, (k + 1) * H, 0.30) for k in range(10)])
    sun = SolarForecast([[(k * H, (k + 1) * H, 3300.0) for k in range(8)]])
    bat = BatterySpec(9, 0, 0, 100, 3000, 3000, charge_efficiency=1.0, discharge_efficiency=((0, 1.0),))
    car = EVInput("car", EVPlanRequest(3.0, None, 1380, 3680, solar_only=True))
    plan = make_plan(0.0, tariff, ConsumptionForecast(fallback_w=200, extra_pct=0), sun, GridConnection(3, fuse_a=25), bat, [car],
                     config=PlannerConfig(slot_s=3600, solar_free=True), flex=[FlexInput(
                         "boiler", FlexSpec(KIND_SWITCHED, 1500, surplus_w=1500), before_ev=True, after_battery=True)])
    assert [k for k, lv in enumerate(plan.flex["boiler"].levels) if lv == LEVEL_SURPLUS] == [3, 4, 5, 6, 7]
    assert all(w == 0 for w in plan.ev["car"].power_by_slot[:3])


def test_the_sun_a_slot_has_left_for_the_battery_and_for_everything_after_it():
    """A car after the battery leaves the battery its sun; for the next device there is none left."""
    s = Slot(0, H, 0.30, 0.10, load_w=500, fixed_load_w=4000, after_battery_w=3700, solar_w=3000)
    assert s.surplus_w == -1500 and battery_surplus(s) == 2200
    assert battery_surplus(s, 600) == 0.0  # with another sun: never below nothing
