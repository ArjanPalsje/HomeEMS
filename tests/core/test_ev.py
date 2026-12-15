from core.ev import (
    ChargerLimits, CurrentControlConfig, CurrentController, EVPlanRequest, SocEstimator, plan_ev,
)
from core.timeline import Slot

H = 3600.0


def test_soc_estimate_from_energy_meter_between_readings():
    est = SocEstimator(capacity_kwh=50, efficiency=0.9)
    est.meter(100.0)
    est.reading(0, 40)  # anchor at meter 100 kWh
    est.meter(110.0)  # 10 kWh delivered, car does not report
    assert abs(est.soc - (40 + 10 * 0.9 / 50 * 100)) < 1e-9  # 58 %
    assert est.estimated
    est.reading(3600, 58)  # same-ish value is not a new anchor... (diff 0)
    assert abs(est.soc - 58) < 1e-6
    est.reading(7200, 61)  # real new value -> re-anchor
    est.meter(115.0)
    assert abs(est.soc - (61 + 5 * 0.9 / 50 * 100)) < 1e-9


def test_soc_estimate_integrates_power_without_meter():
    est = SocEstimator(capacity_kwh=40, efficiency=1.0)
    est.reading(0, 50)
    est.power(0, 7200)
    est.power(900, 7200)
    est.power(1800, 7200)  # 30 min at 7.2 kW = 3.6 kWh
    assert abs(est.soc - 59.0) < 1e-6


def test_soc_estimate_handles_session_counter_reset():
    est = SocEstimator(capacity_kwh=50, efficiency=1.0)
    est.meter(5.0)
    est.reading(0, 20)
    est.meter(8.0)  # +3
    est.meter(0.0)  # new session counter
    est.meter(2.0)  # +2
    assert abs(est.delivered_kwh - 5.0) < 1e-9
    assert abs(est.soc - 30.0) < 1e-9


def test_soc_estimate_ignores_a_meter_dipping_for_a_moment():
    """A go-e meter reads 10.87, 10.81, 10.88: a dip, not a reset (that would count the whole meter again)."""
    est = SocEstimator(capacity_kwh=87, efficiency=1.0)
    est.meter(10.0)
    est.reading(0, 56)
    for kwh in (10.5, 10.87, 10.81, 10.88, 13.62, 13.58, 13.63, 14.36, 14.32, 14.37):
        est.meter(kwh)
    assert abs(est.delivered_kwh - 4.37) < 1e-6
    assert abs(est.soc - (56 + 4.37 / 87 * 100)) < 1e-6


def test_manual_soc_and_clamp():
    est = SocEstimator(capacity_kwh=10, efficiency=1.0)
    est.manual(0, 95)
    for t in range(0, 3601, 600):
        est.power(t, 3600)
    assert est.soc == 100.0


def test_manual_soc_goes_on_with_the_energy_and_is_forgotten_on_unplug():
    """A state of charge entered by hand: charged energy and capacity carry it on; unplugged, it is forgotten (a
    reading from the car is not)."""
    est = SocEstimator(capacity_kwh=50, efficiency=1.0)
    est.meter(100.0)
    est.manual(0, 40)
    est.meter(110.0)  # 10 kWh charged
    assert est.soc == 60.0 and est.manual_anchor
    saved = SocEstimator(capacity_kwh=50, efficiency=1.0)
    saved.restore(est.to_dict())  # survives a restart while plugged in
    assert saved.soc == 60.0 and saved.manual_anchor
    assert est.forget_manual() and est.soc is None
    assert not est.forget_manual()
    car = SocEstimator(capacity_kwh=50)
    car.reading(0, 55)
    assert not car.forget_manual() and car.soc == 55
    car.manual(1, 30)
    car.reading(2, 35)  # the car reports itself: no longer the hand-entered value
    assert not car.forget_manual() and car.soc == 35


def _slots(prices, load=500.0, solar=None):
    return [Slot(i * H, (i + 1) * H, p, 0.05, load_w=load, solar_w=(solar[i] if solar else 0.0)) for i, p in enumerate(prices)]


def test_ev_plan_picks_cheapest_before_deadline():
    slots = _slots([0.40, 0.10, 0.30, 0.05, 0.01])
    plan = plan_ev(slots, EVPlanRequest(energy_kwh=10, deadline=4 * H, min_power_w=1400, max_power_w=7000), 20000)
    assert plan.power_by_slot[4] == 0  # after departure
    assert plan.power_by_slot[3] == 7000  # cheapest before deadline
    assert abs(plan.power_by_slot[1] - 3000) < 1e-6
    assert plan.shortfall_kwh == 0


def test_ev_plan_respects_connection_and_reports_shortfall():
    slots = _slots([0.1, 0.1], load=4000)
    plan = plan_ev(slots, EVPlanRequest(energy_kwh=20, deadline=2 * H, min_power_w=1400, max_power_w=11000), 5750)
    assert all(p <= 1750 + 1e-6 for p in plan.power_by_slot)
    assert plan.shortfall_kwh > 15


def test_ev_plan_solar_only():
    slots = _slots([0.3, 0.3], load=500, solar=[4000, 0])
    plan = plan_ev(slots, EVPlanRequest(energy_kwh=10, deadline=None, min_power_w=1400, max_power_w=7000, solar_only=True), 20000)
    assert abs(plan.power_by_slot[0] - 3500) < 1e-6 and plan.power_by_slot[1] == 0


def make_ctrl(**kw):
    cfg = CurrentControlConfig(safety_band_a=2, upscale_delay_s=120, response_s=10, max_up_step_a=2,
                               start_delay_s=0, stop_delay_s=300, **kw)
    return CurrentController(ChargerLimits(phases=1, min_current_a=6, max_current_a=16), cfg)


def test_current_controller_drops_immediately_and_waits_before_rising():
    c = make_ctrl()
    t = 0.0
    # plenty of room: ramps up in steps
    for _ in range(200):
        t += 1
        c.step(t, free_a=20, wanted_a=16)
    assert c.current_a == 16
    # induction hob: other load +8 A every 30 s on/off
    seen = []
    for k in range(630):  # ends with the hob switched on
        t += 1
        hob = 8 if (k // 30) % 2 == 0 else 0
        seen.append(c.step(t, free_a=20 - hob, wanted_a=16))
    # never above what was free at that moment
    assert c.current_a <= 12
    # after the first drop it does not ramp up again while the hob keeps cycling
    after_first_drop = seen[1:]
    assert max(after_first_drop) <= 12
    # hob stops: current comes back only after the upscale delay
    t_stop = t
    for _ in range(115):
        t += 1
        c.step(t, free_a=20, wanted_a=16)
    assert c.current_a <= 12
    for _ in range(200):
        t += 1
        c.step(t, free_a=20, wanted_a=16)
    assert c.current_a == 16
    assert t - t_stop > 120


def test_current_controller_pauses_below_minimum():
    c = make_ctrl()
    t = 0.0
    for _ in range(100):
        t += 1
        c.step(t, free_a=20, wanted_a=8)
    assert c.current_a == 8
    # overload: free drops to 3 A -> stop immediately
    t += 1
    assert c.step(t, free_a=3, wanted_a=8) == 0.0


def test_current_controller_solar_keeps_minimum_for_stop_delay():
    c = make_ctrl()
    t = 0.0
    for _ in range(100):
        t += 1
        c.step(t, free_a=20, wanted_a=7)
    assert c.current_a == 7
    for _ in range(100):  # less sun: wants 3 A
        t += 1
        c.step(t, free_a=20, wanted_a=3)
    assert c.current_a == 6  # minimum kept
    for _ in range(250):
        t += 1
        c.step(t, free_a=20, wanted_a=3)
    assert c.current_a == 0


def test_ev_plan_respects_the_price_limit():
    from core.ev import EVPlanRequest, plan_ev
    from core.timeline import Slot

    H = 3600.0
    prices = [0.40, 0.25, 0.35, 0.20]
    solar = [0.0, 0.0, 4000.0, 0.0]
    slots = [Slot(i * H, (i + 1) * H, p, 0.05, load_w=300, fixed_load_w=0, solar_w=solar[i]) for i, p in enumerate(prices)]
    plan = plan_ev(slots, EVPlanRequest(20.0, None, 1400, 3700, price_cap=0.30), 10000)
    assert plan.power_by_slot[0] == 0  # 0.40: above the limit
    assert plan.power_by_slot[1] > 0 and plan.power_by_slot[3] > 0
    assert plan.power_by_slot[2] > 0  # 0.35, but the sun gives it
    assert plan.shortfall_kwh > 0  # not all 20 kWh fit under the limit
    free = plan_ev(slots, EVPlanRequest(20.0, None, 1400, 3700), 10000)
    assert free.power_by_slot[0] > 0 or free.shortfall_kwh == 0


def test_reaction_time_learned_from_steps():
    from core.ev import ReactionLearner
    r = ReactionLearner()
    assert r.value is None
    for i, delay in enumerate((5.0, 6.0, 5.0, 11.0)):
        t0 = i * 100.0
        r.sent(t0, 2000.0, +900.0)
        r.seen(t0 + 1, 2000.0)  # not yet
        r.seen(t0 + delay, 2600.0)  # more than half the change: seen
    assert r.samples == [5.0, 6.0, 5.0, 11.0]
    assert r.value == 11.0  # the upper quarter: the control waits long enough most of the time
    r.sent(500.0, 3000.0, -900.0)
    r.seen(600.0, 2000.0)  # too late: the car did something else, no result
    assert len(r.samples) == 4
    r.sent(700.0, 3000.0, 100.0)  # too small to see
    assert r.pending is None
    s = ReactionLearner()
    s.restore(r.to_dict())
    assert s.value == 11.0


def test_soc_estimate_of_a_car_away_counts_nothing():
    """Two cars at one charger: the energy for the other car does not count for this one."""
    est = SocEstimator(capacity_kwh=50, efficiency=1.0)
    est.meter(10.0)
    est.reading(0, 40)
    est.meter(15.0)  # +5 for this car
    est.idle_meter(25.0)  # 10 kWh to another car
    est.meter(27.0)  # +2 for this car again
    assert abs(est.delivered_kwh - 7.0) < 1e-9
    assert abs(est.soc - 54.0) < 1e-9


def test_ev_plan_charges_on_after_departure_when_short():
    # 2 h before departure at 3 kW cannot give 10 kWh: the rest right after departure (the car may still be there)
    slots = _slots([0.30, 0.30, 0.40, 0.10, 0.10], load=0)
    plan = plan_ev(slots, EVPlanRequest(energy_kwh=10, deadline=2 * H, min_power_w=1400, max_power_w=3000), 20000)
    assert plan.power_by_slot[:2] == [3000, 3000]
    assert abs(plan.shortfall_kwh - 4) < 1e-6  # still short at departure
    assert plan.power_by_slot[2] == 3000 and abs(plan.power_by_slot[3] - 1400) < 1e-6  # on at once, not at 0.10
    assert abs(plan.energy_kwh - 10) < 1e-6


def test_current_controller_tells_when_the_connection_holds_it_back():
    c = make_ctrl()
    t = 0.0
    for _ in range(200):
        t += 1
        c.step(t, free_a=20, wanted_a=16)
    assert c.current_a == 16 and not c.grid_limited
    t += 1
    c.step(t, free_a=10, wanted_a=17)  # the house takes more: down at once (and the mode asks above the maximum)
    assert c.current_a == 10 and c.grid_limited and c.up_at is None  # no room above it now
    assert c.want_a == c.limits.max_current_a == 16  # what it holds back from: never above the charger's maximum
    t += 1
    c.step(t, free_a=11, wanted_a=16)  # the house stays high: inside the safety band, no countdown that keeps restarting
    assert c.grid_limited and c.up_at is None
    t += 1
    c.step(t, free_a=20, wanted_a=16)  # room again: up after the calm time
    assert c.grid_limited and c.up_at == t - 1 + 120
    for _ in range(130):
        t += 1
        c.step(t, free_a=20, wanted_a=16)
    assert c.current_a > 10
    c.step(t + 1, free_a=20, wanted_a=8)  # the mode wants less: not the connection
    assert not c.grid_limited


def test_vehicle_tags_from_old_and_new_settings():
    from core.ev import vehicle_tags
    assert vehicle_tags("2") == ["2"]
    assert vehicle_tags("1, 3;4") == ["1", "3", "4"]  # one text with several
    assert vehicle_tags(["2", " 5 ", "", "2"]) == ["2", "5"]
    assert vehicle_tags(None) == []
