from core.flexload import (
    KIND_COOLING, KIND_HEATING, KIND_HOT_WATER, KIND_SWITCHED, LEVEL_BOOST, LEVEL_ECO, LEVEL_NORMAL, LEVEL_OFF,
    LEVEL_ON, LEVEL_SURPLUS, FlexSpec, SwitchInputs, SwitchState, ThermalSettings, plan_flex, switch_decision,
    target_temperature,
)
from core.consumption import ConsumptionForecast
from core.grid import GridConnection
from core.planner import FlexInput, make_plan
from core.tariff import DynamicTariff
from core.timeline import Slot

H = 3600.0
PRICES = [0.30, 0.20, 0.10, 0.12, 0.25, 0.40, 0.45, 0.35]


def _slots(prices=PRICES, solar=None, load=300.0):
    return [Slot(i * H, (i + 1) * H, p, p - 0.05, load_w=load, solar_w=(solar or {}).get(i, 0.0))
            for i, p in enumerate(prices)]


def test_thermal_levels_boost_cheapest_eco_dearest():
    plan = plan_flex(_slots(), FlexSpec(KIND_HEATING, 2000, cheap_pct=25, expensive_pct=25), now=0)
    assert plan.levels == [LEVEL_NORMAL, LEVEL_NORMAL, LEVEL_BOOST, LEVEL_BOOST, LEVEL_NORMAL, LEVEL_ECO, LEVEL_ECO, LEVEL_NORMAL]
    assert plan.power_w[2] == 1000 and plan.power_w[0] == 0


def test_thermal_two_level_prices_split_by_rank():
    prices = [0.10] * 4 + [0.35] * 20
    plan = plan_flex(_slots(prices), FlexSpec(KIND_HEATING, 2000, cheap_pct=25, expensive_pct=25), now=0)
    assert plan.levels[:4] == [LEVEL_BOOST] * 4 and set(plan.levels[4:]) == {LEVEL_NORMAL}


def test_thermal_boost_on_solar_surplus_and_flat_price():
    plan = plan_flex(_slots(solar={0: 3000}), FlexSpec(KIND_HEATING, 2000, surplus_w=1500), now=0)
    assert plan.levels[0] == LEVEL_BOOST
    flat = plan_flex(_slots([0.3] * 6), FlexSpec(KIND_COOLING, 1000), now=0)
    assert set(flat.levels) == {LEVEL_NORMAL}


def test_daily_load_picks_cheapest_blocks_before_deadline():
    spec = FlexSpec(KIND_SWITCHED, 1000, daily_s=2 * H, ready_by=5 * H, min_block_s=2 * H)
    plan = plan_flex(_slots(), spec, now=0)
    assert [i for i, lv in enumerate(plan.levels) if lv == LEVEL_ON] == [2, 3]
    assert plan.planned_s == 2 * H and plan.shortfall_s == 0
    assert plan.power_w[2] == 1000


def test_daily_load_counts_done_time_and_reports_shortfall():
    spec = FlexSpec(KIND_SWITCHED, 1000, daily_s=4 * H, ready_by=3 * H, done_today_s=H)
    plan = plan_flex(_slots(), spec, now=0)
    assert plan.planned_s == 3 * H and plan.shortfall_s == 0
    spec = FlexSpec(KIND_SWITCHED, 1000, daily_s=5 * H, ready_by=3 * H)
    assert plan_flex(_slots(), spec, now=0).shortfall_s == 2 * H


def test_daily_load_respects_grid_limit_and_runs_on_surplus():
    slots = _slots()
    slots[2].load_w = 5000
    spec = FlexSpec(KIND_SWITCHED, 1000, daily_s=H, ready_by=8 * H, surplus_w=800)
    plan = plan_flex(slots, spec, now=0, max_import_w=5500)
    assert plan.levels[2] != LEVEL_ON and plan.levels[3] == LEVEL_ON
    sunny = _slots(solar={6: 2000})
    plan = plan_flex(sunny, FlexSpec(KIND_SWITCHED, 1000, surplus_w=800), now=0)
    assert plan.levels[6] == LEVEL_SURPLUS and plan.levels[0] == LEVEL_OFF


def test_target_temperature_directions_and_limits():
    heat = ThermalSettings(KIND_HEATING, 20.0, boost_offset=1.5, eco_offset=1.0, min_temp=18.5, max_temp=21.0)
    assert target_temperature(LEVEL_BOOST, heat) == 21.0  # capped by max
    assert target_temperature(LEVEL_ECO, heat) == 19.0
    cool = ThermalSettings(KIND_COOLING, 24.0, boost_offset=1.0, eco_offset=2.0)
    assert target_temperature(LEVEL_BOOST, cool) == 23.0 and target_temperature(LEVEL_ECO, cool) == 26.0
    water = ThermalSettings(KIND_HOT_WATER, 50.0, boost_offset=10.0)
    assert target_temperature(LEVEL_BOOST, water) == 60


def test_switch_decision_hysteresis_min_times_and_limits():
    s = ThermalSettings(KIND_HEATING, 20.0, min_temp=17.0, max_temp=23.0, hysteresis=0.5)
    st = SwitchState(on=False, changed_t=0.0)
    assert switch_decision(KIND_HEATING, st, SwitchInputs(1000, LEVEL_NORMAL, 19.2, 20.0), 600, 600, s) == (True, LEVEL_NORMAL)
    assert switch_decision(KIND_HEATING, st, SwitchInputs(1000, LEVEL_NORMAL, 19.8, 20.0), 600, 600, s)[0] is False
    st = SwitchState(on=True, changed_t=900.0)
    assert switch_decision(KIND_HEATING, st, SwitchInputs(1000, LEVEL_ECO, 21.0, 19.0), 600, 600, s) == (True, "min_on_time")
    assert switch_decision(KIND_HEATING, st, SwitchInputs(1000, LEVEL_BOOST, 23.5, 21.0), 600, 600, s) == (False, "above_max")
    st = SwitchState(on=False, changed_t=900.0)
    assert switch_decision(KIND_HEATING, st, SwitchInputs(1000, LEVEL_ECO, 16.0, 19.0), 600, 600, s) == (True, "below_min")
    # daily load without temperature
    st = SwitchState(on=False, changed_t=0.0)
    assert switch_decision(KIND_SWITCHED, st, SwitchInputs(10, LEVEL_ON), 600, 600) == (True, LEVEL_ON)
    assert switch_decision(KIND_HOT_WATER, st, SwitchInputs(10, LEVEL_OFF), 600, 600)[0] is False


def test_planner_adds_flex_load_before_battery():
    tariff = DynamicTariff(import_blocks=[(i * H, (i + 1) * H, p) for i, p in enumerate(PRICES)])
    cons = ConsumptionForecast(timezone="UTC", fallback_w=300)
    grid = GridConnection(phases=1, fuse_a=25, voltage=230, safety_margin_a=1)
    flex = FlexInput("boiler", FlexSpec(KIND_SWITCHED, 2000, daily_s=H, ready_by=8 * H), protected=True)
    plan = make_plan(0, tariff, cons, None, grid, None, flex=[flex])
    on = [s for s, lv in zip(plan.slots, plan.flex["boiler"].levels) if lv == LEVEL_ON]
    assert sum(s.end - s.start for s in on) == H and on[0].start == 2 * H
    i = plan.flex["boiler"].levels.index(LEVEL_ON)
    assert plan.slots[i].loads["boiler"] == 2000 and plan.slots[i].fixed_load_w == 2000


def test_thermal_switch_stays_off_without_its_temperature_reading():
    """Review point 26: the temperature sensor is unavailable while a thermal load is off: the plan's boost level does
    not switch it on (its limits are unknown), unless the device is declared to protect itself."""
    from core.flexload import temperature_required
    st = ThermalSettings(KIND_HEATING, comfort=20.0, min_temp=15.0, max_temp=24.0)
    off = SwitchState(on=False, changed_t=0.0)
    target = target_temperature(LEVEL_BOOST, st)
    want, reason = switch_decision(KIND_HEATING, off, SwitchInputs(1000, LEVEL_BOOST, None, target), 0, 0, st)
    assert (want, reason) == (False, "no_temperature")
    # one that is on goes off once its minimum on time is over
    on = SwitchState(on=True, changed_t=900.0)
    assert switch_decision(KIND_HEATING, on, SwitchInputs(1000, LEVEL_BOOST, None, target), 300, 0, st) == \
        (True, "min_on_time")
    assert switch_decision(KIND_HEATING, on, SwitchInputs(1300, LEVEL_BOOST, None, target), 300, 0, st) == \
        (False, "no_temperature")
    # explicitly protected by the device itself: the plan's level may switch it
    own = ThermalSettings(KIND_HOT_WATER, comfort=55.0, needs_temperature=False)
    assert switch_decision(KIND_HOT_WATER, off, SwitchInputs(1000, LEVEL_BOOST, None, 56.0), 0, 0, own)[0]
    # the requirement, explicit: a daily load on running hours (no target) needs none, a non-thermal load never
    assert temperature_required(KIND_HEATING, st, target)
    assert not temperature_required(KIND_HOT_WATER, ThermalSettings(KIND_HOT_WATER, 55.0), None)
    assert not temperature_required(KIND_SWITCHED, None, None)
    assert temperature_required(KIND_HOT_WATER, ThermalSettings(KIND_HOT_WATER, 55.0, needs_temperature=True), None)
    # with a reading the normal hysteresis applies
    assert switch_decision(KIND_HEATING, off, SwitchInputs(1000, LEVEL_BOOST, 19.0, target), 0, 0, st)[0]


def test_an_own_setpoint_on_solar_surplus():
    """With a setpoint on surplus: that one while the sun gives surplus, the comfort setpoint otherwise; without it the
    comfort setpoint plus the boost, as before."""
    from core.flexload import LEVEL_BOOST, LEVEL_NORMAL, LEVEL_SURPLUS, ThermalSettings, target_temperature
    st = ThermalSettings("heating", 19.0, boost_offset=1.0, surplus_temp=23.0, max_temp=22.5)
    assert target_temperature(LEVEL_NORMAL, st) == 19.0
    assert target_temperature(LEVEL_SURPLUS, st) == 22.5  # within the limits
    assert target_temperature(LEVEL_BOOST, st) == 20.0  # a cheap price keeps the boost
    assert target_temperature(LEVEL_SURPLUS, ThermalSettings("heating", 19.0, boost_offset=1.0)) == 20.0
    boiler = ThermalSettings("hot_water", 50.0, surplus_temp=60.0)
    assert target_temperature(LEVEL_SURPLUS, boiler) == 60 and target_temperature(LEVEL_NORMAL, boiler) == 50


def test_the_maximum_holds_after_rounding():
    """TODO P1-4: hot water with a 51.5 °C maximum and a boost to 55 °C: whole degrees, never 52 °C (the rounding
    went past the maximum). The same for the minimum, and on the half degrees of heating."""
    water = ThermalSettings(KIND_HOT_WATER, 50.0, boost_offset=10.0, max_temp=51.5)
    assert target_temperature(LEVEL_BOOST, water) == 51.0
    low = ThermalSettings(KIND_HOT_WATER, 40.0, eco_offset=10.0, min_temp=35.5)
    assert target_temperature(LEVEL_ECO, low) == 36.0
    heat = ThermalSettings(KIND_HEATING, 21.0, boost_offset=1.0, max_temp=21.7)
    assert target_temperature(LEVEL_BOOST, heat) == 21.5


def test_only_on_surplus_plans_nothing_else():
    """Cheap hours, a negative price and daily hours do not count; only the slots with enough surplus."""
    from core.flexload import FlexSpec, plan_flex
    from core.timeline import Slot

    slots = [Slot(k * 900.0, (k + 1) * 900.0, import_price=p, export_price=0.05, solar_w=sun, load_w=300)
             for k, (p, sun) in enumerate([(-0.1, 0), (0.1, 0), (0.3, 900), (0.3, 2000), (0.3, 2000)])]
    for kind, w in (("switched", 1000.0), ("heating", 500.0)):
        plan = plan_flex(slots, FlexSpec(kind=kind, power_w=1000, surplus_w=1000, daily_s=3600, ready_by=4500,
                                         run_negative=True, sun_only=True), 0.0)
        assert plan.levels == ["free", "free", "free", "surplus", "surplus"]
        assert plan.power_w == [0, 0, 0, w, w] and plan.shortfall_s == 0
