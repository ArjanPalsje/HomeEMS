"""The surplus without blips, a car that stops by itself, and what the plan then counts on."""

from core.battery_plan import BatterySpec
from core.consumption import ConsumptionForecast
from core.ev import CAR_DONE_S, CAR_RETRY_S, CarStop, EVPlanRequest, SunSurplus
from core.grid import GridConnection
from core.planner import EVInput, make_plan
from core.solar import SolarForecast
from core.tariff import DynamicTariff

H = 3600.0


def test_a_blip_is_no_change_of_the_surplus():
    s = SunSurplus()
    for t in range(40):
        assert s.add(t, 2000) == 2000
    assert all(s.add(40 + t, 0) == 2000 for t in range(10))
    assert all(s.add(50 + t, 2000) == 2000 for t in range(30))
    seen = [s.add(80 + t, 0) for t in range(40)]
    assert seen[0] == 2000 and seen[-1] == 0  # lasting: followed within half a minute
    assert s.add(1000, 500) == 500  # after a gap the past says nothing


def test_the_car_stops_by_itself():
    c = CarStop()
    n = int(CAR_DONE_S)
    assert [c.step(t, 1, False, True, False) for t in range(n + 5)].count("done") == 0  # it never charged
    assert [c.step(t, 1, False, False, True) for t in range(n + 5)].count("done") == 0  # it was offered nothing
    out = [c.step(t, 1, False, True, True) for t in range(3 * n)]
    assert out.count("done") == 1 and out[n - 1] == "done" and c.done and c.no_sun(3 * n)
    assert not c.no_sun(c.done_t + CAR_RETRY_S)
    out = [c.step(t, 1, True, True, True) for t in range(70)]
    assert out.count("resumed") == 1 and not c.done


def test_the_battery_leaves_room_for_the_sun_a_stopped_car_does_not_take():
    """A cheap night, then sun that earns less than the night costs. A car planned through the day would take that sun;
    one that stops before does not: the battery charges less at night, the car's own charging stays as planned.
    (A car before the battery in the order of the solar surplus: after it, the car never gets that sun.)"""
    def prices(at_night):
        imp = [at_night] * 4 + [0.22] * 6 + [0.27] * 6
        return DynamicTariff(import_blocks=[(i * H, (i + 1) * H, p) for i, p in enumerate(imp)],
                             export_blocks=[(i * H, (i + 1) * H, 0.08) for i in range(16)])

    cons = ConsumptionForecast(timezone="UTC", extra_pct=0, fallback_w=500)
    sun = SolarForecast(sources=[[(5 * H, 10 * H, 1800.0)]])
    grid = GridConnection(phases=1, fuse_a=40, voltage=230, safety_margin_a=0)
    bat = BatterySpec(capacity_kwh=7, soc=5, max_charge_w=3500, max_discharge_w=3500, charge_efficiency=0.95,
                      discharge_efficiency=((0, 0.93),), energy_step_kwh=0.1, terminal_factor=0.56)  # what is left: the night price
    req = EVPlanRequest(energy_kwh=33, deadline=10 * H, min_power_w=1400, max_power_w=3700)

    def night(takes, first=True, price=0.137):
        plan = make_plan(0.0, prices(price), cons, sun, grid, bat, [EVInput("ev", req, takes_kwh=takes, solar_priority=first)])
        assert plan.valid and plan.battery.valid
        return plan, sum(d.grid_charge_w * (d.end - d.start) for d in plan.battery.dispatch if d.start < 4 * H) / 3.6e6

    everything, full = night(None)
    stopped, less = night(12.0)
    assert full > 4 and less < 1
    assert stopped.ev["ev"].power_by_slot == everything.ev["ev"].power_by_slot
    assert abs(sum(s.loads.get("ev", 0) * (s.end - s.start) for s in stopped.slots) / 3.6e6 - 12) < 0.01
    assert not any(s.loads.get("ev") for s in night(0.0)[0].slots)
    # the battery before the car: storing the sun makes the car buy as much more at 0.22, so a night at 0.137 fills the
    # battery cheaper (the real grid cost: 6.13 against 6.34 with room kept for the sun)
    cheap, filled = night(None, first=False)
    assert filled > 4 and cheap.battery.cost < 6.2
    # a night dearer than what the car then buys: the sun is the battery's, so there is room for it
    after, own = night(None, first=False, price=0.25)
    assert own < 1 and sum(s.loads.get("ev", 0) for s in after.slots if 5 * H <= s.start < 10 * H) > 0
    sun_kwh = sum(d.solar_charge_w * (d.end - d.start) for d in after.battery.dispatch) / 3.6e6
    assert sun_kwh > 5  # nearly all of the surplus (6.5 kWh)
    for s, d in zip(after.slots, after.battery.dispatch):  # and the power on the connection is all of it
        assert abs(d.grid_w - (s.load_w + s.fixed_load_w - s.solar_w + d.battery_w)) < 1 and d.grid_w <= grid.max_import_w + 1
