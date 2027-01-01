import math

import pytest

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


# --- review point 11: SOC anchors and energy counting with changing sources ---------------------------------------


def test_old_telemetry_does_not_replace_a_newer_manual_soc():
    """An old 25 % from the car (reported before the 60 % entered by hand) leaves the manual anchor alone."""
    est = SocEstimator(capacity_kwh=50, efficiency=1.0)
    est.reading(100, 25, reported_t=100)
    est.manual(500, 60)
    est.reading(600, 25, reported_t=100)  # the same old report, seen again
    assert est.soc == 60 and est.manual_anchor
    est.reading(700, 64, reported_t=650)  # a report after the manual entry: a real new reading
    assert est.soc == 64 and not est.manual_anchor
    # without a report time: only a value the car changed counts
    car = SocEstimator(capacity_kwh=50, efficiency=1.0)
    car.reading(0, 25)
    car.manual(10, 60)
    for t in (20, 30, 40):
        car.reading(t, 25)
    assert car.soc == 60
    car.reading(50, 27)  # the car woke up with a new value
    assert car.soc == 27
    # after a restart (nothing seen yet) an unchanged old value does not undo the manual anchor either
    again = SocEstimator(capacity_kwh=50, efficiency=1.0)
    again.restore({"anchor_soc": 60, "anchor_t": 10, "manual_anchor": True})
    again.reading(60, 25)
    assert again.soc == 60


def test_soc_meter_gap_falls_back_to_power_and_the_meter_settles_it():
    """A meter that was seen goes unavailable: power is integrated; when it returns its own increase replaces that
    estimate (no double counting)."""
    est = SocEstimator(capacity_kwh=50, efficiency=1.0)
    est.meter(10.0)
    est.power(0, 3600)
    est.reading(0, 40)
    assert est.source == "meter"
    est.meter(None)  # unavailable
    est.power(900, 3600)
    est.power(1800, 3600)  # half an hour at 3.6 kW: 1.8 kWh
    assert est.source == "power"
    assert abs(est.delivered_kwh - 1.8) < 1e-9  # not stuck while the meter is away
    est.meter(12.0)  # back: it counted 2.0 kWh over the gap
    est.power(1801, 3600)
    assert abs(est.delivered_kwh - 2.0) < 1e-9
    est.meter(13.0)
    assert abs(est.delivered_kwh - 3.0) < 1e-9


def test_soc_meter_reset_during_a_gap_loses_nothing():
    est = SocEstimator(capacity_kwh=50, efficiency=1.0)
    est.meter(8.0)
    est.reading(0, 20)
    est.power(0, 3600)
    est.meter(9.0)  # +1
    est.meter(None)
    for t in (900, 1800, 2700, 3600):
        est.power(t, 3600)  # +3.6 estimated over the gap
    est.meter(0.5)  # back after a reset (a new session counter): 0.5 since the reset
    assert abs(est.delivered_kwh - (1 + 3.6)) < 1e-9  # the gap was at least 0.5: the estimate stays
    est.meter(1.5)
    assert abs(est.delivered_kwh - (1 + 3.6 + 1.0)) < 1e-9


def test_soc_anchor_set_while_the_meter_is_away():
    est = SocEstimator(capacity_kwh=50, efficiency=1.0)
    est.meter(10.0)
    est.reading(0, 40)
    est.power(0, 3600)
    est.meter(None)
    est.power(500, 3600)
    est.power(1000, 3600)  # 1 kWh before the new reading
    est.reading(1000, 50)
    assert est.soc == 50
    est.power(1500, 3600)
    est.power(2000, 3600)  # 1 kWh after it
    est.meter(12.5)  # the meter: 2.5 kWh over the whole gap; 1 kWh of it estimated before the anchor
    assert abs(est.delivered_kwh - 1.5) < 1e-9


def test_session_energy_from_a_meter_only_and_from_power_only():
    from core.ev import SessionEnergy
    # only a cumulative meter: the session follows it, with a reset and a dip
    m = SessionEnergy()
    assert m.update(0, 100.0, None) == 0.0  # the baseline
    m.update(60, 101.0, None)
    m.update(120, 100.9, None)  # a dip: nothing
    m.update(180, 101.5, None)
    assert abs(m.kwh - 1.5) < 1e-9 and m.source == "meter"
    m.update(240, 0.2, None)  # a reset of the counter: 0.2 since
    assert abs(m.kwh - 1.7) < 1e-9
    m.start()  # a new session: what the meter showed does not count
    m.update(300, 0.4, None)
    assert abs(m.kwh - 0.2) < 1e-9
    # only power
    p = SessionEnergy()
    for t in range(0, 3601, 10):
        p.update(t, None, 3600.0)
    assert abs(p.kwh - 3.6) < 1e-9 and p.source == "power"
    p.update(3700, None, 3600.0)  # a gap longer than max_dt_s: not guessed
    assert abs(p.kwh - 3.6) < 1e-9


def test_session_energy_meter_away_and_back_counts_once():
    from core.ev import SessionEnergy
    e = SessionEnergy()
    e.update(0, 5.0, 3600.0)
    for t in range(10, 610, 10):
        e.update(t, None, 3600.0)  # meter unavailable 10 min: 0.6 kWh from power
    assert abs(e.kwh - 0.6) < 1e-9 and e.source == "power"
    e.update(610, 5.7, 3600.0)  # back: the meter counted 0.7 over the gap, 0.6 counted already
    assert abs(e.kwh - 0.7) < 1e-9 and e.source == "meter"
    # away again and back after a reset to 0.1: the gap is at least what was estimated
    for t in range(620, 1220, 10):
        e.update(t, None, 3600.0)
    e.update(1220, 0.1, 3600.0)
    assert abs(e.kwh - 1.3) < 1e-9
    e.update(1280, 0.2, 3600.0)
    assert abs(e.kwh - 1.4) < 1e-9


# --- review point 10: an EV plan matches the charging time the commands give ----------------------------------------


def _quarters(prices, load=0.0):
    return [Slot(i * 900.0, (i + 1) * 900.0, p, 0.0, load_w=load) for i, p in enumerate(prices)]


def _executed_kwh(slots, plan, req, volts):
    """What the commands the runtime derives from the plan deliver before the departure: whole amps (as the runtime
    rounds: up, not for a rounding hair), the start delay after a pause, charging until the departure."""
    per_amp = volts * req.phases
    total, prev = 0.0, (1 if req.charging else 0)
    for s, w in zip(slots, plan.power_by_slot):
        amps = math.ceil(w / per_amp - 0.05) if w > 0 else 0
        if amps and amps * per_amp < req.min_power_w:
            amps = math.ceil(req.min_power_w / per_amp)
        if amps == 0:
            prev = 0
            continue
        begin = s.start + (req.start_delay_s if not prev else 0.0)
        end = min(s.end, req.deadline) if req.deadline is not None else s.end
        total += amps * per_amp * max(0.0, end - begin) / 3_600_000
        prev = amps
    return total


def test_ev_plan_with_the_departure_inside_a_slot_counts_only_the_time_before_it():
    """Departure 10 minutes into a quarter: the plan counts power x 10 min, not x 15 min (it counted 0.6 kWh where
    the power gave 0.4)."""
    slots = _quarters([0.10, 0.30, 0.30])
    req = EVPlanRequest(energy_kwh=2.0, deadline=600.0, min_power_w=1380, max_power_w=3680)
    plan = plan_ev(slots, req, 20000)
    assert plan.power_by_slot[0] == 3680  # full power while the car is there, not scaled down
    assert abs(plan.energy_before_departure_kwh - 3680 * 600 / 3_600_000) < 1e-9
    assert abs(plan.shortfall_kwh - (2.0 - 3680 * 600 / 3_600_000)) < 1e-9
    # enough time: the power for 0.5 kWh in the 10 minutes left; the slot's mean load counts those 10 minutes
    small = plan_ev(slots, EVPlanRequest(energy_kwh=0.5, deadline=600.0, min_power_w=1380, max_power_w=3680), 20000)
    assert abs(small.power_by_slot[0] - 3000) < 1e-9 and small.shortfall_kwh == 0
    assert abs(small.energy_before_departure_kwh - 0.5) < 1e-9
    assert abs(small.charge_s_by_slot[0] - 600) < 1e-9
    assert abs(small.mean_power(0, slots[0]) - 2000) < 1e-9


def test_ev_plan_in_whole_amps_with_a_start_delay_matches_the_commands():
    slots = _quarters([0.30, 0.10, 0.20, 0.25])
    for charging in (False, True):
        req = EVPlanRequest(energy_kwh=0.4, deadline=900 + 600.0, min_power_w=6 * 230, max_power_w=16 * 230,
                            volts=230.0, phases=1, start_delay_s=60.0, charging=charging)
        plan = plan_ev(slots, req, 20000)
        for w in plan.power_by_slot:
            assert abs(w / 230 - round(w / 230)) < 1e-9  # whole amps
        executed = _executed_kwh(slots, plan, req, 230.0)
        assert abs(plan.energy_before_departure_kwh - executed) < 1e-9
        assert executed >= 0.4 - 1e-9 and plan.shortfall_kwh == 0
    # the cheap quarter (with the departure in it) starts after a pause: 12 A for 9 min, not 11 A for 10 min
    assert plan.power_by_slot[1] == 12 * 230


def test_ev_plan_after_a_pause_and_a_new_session_in_the_same_slot():
    """A session that starts halfway (paused charger, new car): the start delay is counted, the commands deliver what
    the plan says; continuing an ongoing charge needs no delay."""
    slots = _quarters([0.10, 0.10, 0.10, 0.10])
    base = dict(energy_kwh=3.0, deadline=3600.0, min_power_w=6 * 230 * 3, max_power_w=16 * 230 * 3, volts=230.0,
                phases=3, start_delay_s=120.0)
    new = plan_ev(slots, EVPlanRequest(**base, charging=False), 20000)
    going = plan_ev(slots, EVPlanRequest(**base, charging=True), 20000)
    for p, charging in ((new, False), (going, True)):
        req = EVPlanRequest(**base, charging=charging)
        assert abs(p.energy_before_departure_kwh - _executed_kwh(slots, p, req, 230.0)) < 1e-9
        assert p.energy_before_departure_kwh >= 3.0 - 1e-9
    assert sum(new.power_by_slot) >= sum(going.power_by_slot)


# --- review point 31: reaction time from the power before the command, per vehicle ------------------------------------


def test_reaction_uses_the_power_before_the_command_and_real_report_times():
    from core.ev import ReactionLearner, ReactionLearners, reaction_key
    r = ReactionLearner()
    # 10 -> 14 A at 230 V: the step is already done when the write is confirmed (3220 W read after it)
    r.sent(100.0, 3220.0, 920.0, before_w=2300.0)
    r.seen(103.0, 3220.0, measured_t=101.5)
    assert r.samples == [1.5]  # learned from 2300 -> 3220, timed by the meter's own report
    # a reading reported before the command is not its response
    r.sent(200.0, 2300.0, 920.0, before_w=2300.0)
    r.seen(205.0, 3300.0, measured_t=199.0)
    assert r.pending is not None and len(r.samples) == 1
    r.seen(210.0, 3300.0, measured_t=208.0)
    assert r.samples == [1.5, 8.0]
    # per vehicle: two cars with different reactions do not mix
    book = ReactionLearners()
    for i in range(3):
        a = book.get(reaction_key("car_a", 3))
        a.sent(i * 100.0, None, 2000.0, before_w=4000.0)
        a.seen(i * 100.0 + 4, 6000.0)
        b = book.get(reaction_key("car_b", 1))
        b.sent(i * 100.0, None, 900.0, before_w=1400.0)
        b.seen(i * 100.0 + 20, 2300.0)
    assert book.get(reaction_key("car_a", 3)).value == 4.0
    assert book.get(reaction_key("car_b", 1)).value == 20.0
    again = ReactionLearners()
    again.restore(book.to_dict())
    assert again.get(reaction_key("car_b", 1)).value == 20.0
    old = ReactionLearners()
    old.restore({"samples": [8.0, 9.0, 9.0]}, legacy_key=reaction_key(None, 0))  # an old single record
    assert old.get(reaction_key(None, 0)).value == 9.0


def test_charger_does_not_flap_between_pause_and_start_at_the_limit():
    """The night of 17 Dec: 1x25 A, the battery charging from the grid takes the room the car leaves. The car
    started at the limit, was cut to a pause within seconds, the battery took the room, the car started again 40 s
    later: 7 starts in 7 minutes until the charger (simulating unplugging on each start) and car gave an error.
    Now a start leaves the safety band free, and each stop by the connection makes the next start wait longer."""
    from core.ev import RESTART_FIRST_S, RESTART_MAX_S

    c = make_ctrl()
    c.config.upscale_delay_s = 30
    t = 0.0
    # room 10 A: a start leaves the 2 A band: 8 A, not 9 or 10
    for _ in range(40):
        t += 1
        c.step(t, free_a=10, wanted_a=16, charger_a_measured=0.0)
    assert c.current_a == 8
    # the car does not draw yet: no step up before it does
    for _ in range(30):
        t += 1
        c.step(t, free_a=10, wanted_a=16, charger_a_measured=0.0)
    assert c.current_a == 8
    # the battery takes its share back: the room drops below the minimum, a stop by the connection
    t += 1
    assert c.step(t, free_a=4, wanted_a=16, charger_a_measured=8.0) == 0.0
    starts, stops, last = [], 1, t
    for _ in range(3600):  # an hour of the same tug of war: room whenever the car is off, none when it charges
        t += 1
        free = 10.0 if c.current_a == 0 else 4.0
        before = c.current_a
        c.step(t, free_a=free, wanted_a=16, charger_a_measured=c.current_a)
        if before == 0 and c.current_a > 0:
            starts.append(t - last)
        if before > 0 and c.current_a == 0:
            stops += 1
            last = t
    assert starts and starts[0] >= RESTART_FIRST_S
    # each wait about twice the one before, up to the longest wait
    # (the first wait also holds the low room seen for the calm time)
    assert all(b >= min(a * 1.9, RESTART_MAX_S) for a, b in zip(starts[1:], starts[2:]))
    assert len(starts) <= 6  # not 7 in 7 minutes: a handful in an hour
    assert c.grid_limited and c.up_at is not None and c.up_at > t - 1


def test_charger_backoff_clears_after_calm_charging():
    c = make_ctrl()
    t = 0.0
    for _ in range(40):
        t += 1
        c.step(t, free_a=12, wanted_a=8, charger_a_measured=c.current_a)
    t += 1
    c.step(t, free_a=3, wanted_a=8)
    assert c.current_a == 0 and c.restart_at is not None
    for _ in range(2000):  # room again, charging calmly for longer than the stable time
        t += 1
        c.step(t, free_a=12, wanted_a=8, charger_a_measured=c.current_a)
    assert c.current_a == 8 and not c.grid_stops and c.restart_at is None


def test_car_range_follows_the_state_of_charge():
    """The range per percent from the car's own reports: the range at the estimated state of charge and at the
    target; a report at a low state of charge or a repeated one teaches nothing."""
    from core.ev import CarRange

    r = CarRange()
    assert r.at(50) is None
    r.reading(150, None)
    assert r.at(None) == 150 and r.at(80) is None  # without a state of charge: only the range as reported
    r.reading(200, 50)
    assert r.at(50) == 200 and r.at(80) == 320
    r.reading(200, 50)  # the same report again
    assert r.per_pct == 4.0
    r.reading(30, 5)  # too low to learn from
    assert r.per_pct == 4.0 and r.km == 30
    r.reading(-1, 60)
    assert r.km == 30


def test_a_quick_start_does_not_wait_the_start_delay():
    """A planned (or asked for) start goes at once; the sun's start waits the start delay; the wait after a stop by
    the connection holds for both."""
    cfg = dict(safety_band_a=2, upscale_delay_s=120, response_s=10, max_up_step_a=2, stop_delay_s=300)
    slow = CurrentController(ChargerLimits(phases=1, min_current_a=6, max_current_a=16), CurrentControlConfig(start_delay_s=60, **cfg))
    quick = CurrentController(ChargerLimits(phases=1, min_current_a=6, max_current_a=16), CurrentControlConfig(start_delay_s=60, **cfg))
    assert slow.step(1000.0, free_a=20, wanted_a=16) == 0.0
    assert quick.step(1000.0, free_a=20, wanted_a=16, quick=True) >= 6
    assert slow.step(1061.0, free_a=20, wanted_a=16) >= 6  # after the start delay
    quick.restart_at = 2000.0
    quick.current_a = 0.0
    assert quick.step(1500.0, free_a=20, wanted_a=16, quick=True) == 0.0  # still waiting after a stop


def test_a_short_overload_is_waited_out_a_lasting_one_cut():
    """The peak of a car starting (a second above the room) is held, not cut; one that lasts the confirm time, or
    one far above the room, is cut (and counts as a stop by the connection)."""
    cfg = CurrentControlConfig(safety_band_a=2, upscale_delay_s=30, response_s=5, max_up_step_a=5, start_delay_s=0,
                               stop_delay_s=300, overload_confirm_s=3.0, overload_hard_a=6.0)
    c = CurrentController(ChargerLimits(phases=1, min_current_a=6, max_current_a=16), cfg)
    c.current_a, c.last_change_t = 11.0, 0.0
    assert c.step(100.0, free_a=7.0, wanted_a=16) == 11.0  # 4 A over for a moment: held
    assert c.step(101.0, free_a=20.0, wanted_a=16) == 11.0  # gone: nothing happened
    assert not c.grid_stops
    assert c.step(110.0, free_a=7.0, wanted_a=16) == 11.0
    assert c.step(113.5, free_a=7.0, wanted_a=16) == 7.0  # still over after the confirm time: down to the room
    c.current_a = 11.0
    c.over_since = None
    assert c.step(200.0, free_a=4.0, wanted_a=16) == 0.0  # 7 A over: at once (below the minimum: a stop)
    assert c.grid_stops


def test_the_range_learned_is_kept_over_a_restart():
    """How far a percent goes is saved: after a restart with the car's integration out it is still known."""
    from custom_components.homeems.core.ev import CarRange

    r = CarRange()
    r.reading(320, 80)
    back = CarRange()
    back.restore(r.to_dict())
    assert back.per_pct == 4.0 and back.at(50) == 200.0
    for bad in ({}, {"per_pct": "x"}, {"per_pct": 500}, None or {}):
        other = CarRange()
        other.restore(bad)
        assert other.per_pct is None


def test_a_car_back_with_the_same_state_of_charge_is_read_again():
    """Charged from 60 % to an estimated 80 %, driven, and back with 60 %: that is a new reading. What the car
    repeated before it left, or repeats once it charges again, is not."""
    est = SocEstimator(capacity_kwh=50, efficiency=1.0)
    est.meter(100.0)
    est.reading(100, 60, reported_t=100)
    est.meter(110.0)
    est.reading(900, 60, reported_t=900)
    assert est.soc == 80
    est.left(1000)
    est.reading(1060, 60, reported_t=900)
    assert est.soc == 80
    est.reading(9000, 60, reported_t=9000)
    assert est.soc == 60
    est.left(1000)  # still away: read since
    est.meter(120.0)
    est.reading(9900, 60, reported_t=9900)
    assert est.soc == 80


def test_leaving_forgets_only_what_was_entered_before():
    est = SocEstimator(capacity_kwh=50, efficiency=1.0)
    est.reading(0, 25, reported_t=0)
    est.manual(500, 60)
    assert not est.left(400) and est.soc == 60  # entered after it was unplugged: for the next charge
    est.reading(700, 25, reported_t=700)
    assert est.soc == 60
    assert est.left(800) and est.soc is None


def test_a_car_that_repeats_its_old_value_does_not_undo_one_entered_by_hand():
    est = SocEstimator(capacity_kwh=50, efficiency=1.0)
    est.reading(100, 25, reported_t=100)
    est.manual(500, 60)
    est.reading(700, 25, reported_t=700)  # polled again: a new report time, the same old value
    assert est.soc == 60 and est.manual_anchor
    est.reading(800, 27, reported_t=800)
    assert est.soc == 27
    first = SocEstimator(capacity_kwh=50, efficiency=1.0)
    first.manual(500, 60)
    first.reading(700, 25, reported_t=700)  # the first value seen from the car
    assert first.soc == 25


def test_a_value_entered_by_hand_holds_over_a_restart_and_small_steps_add_up():
    est = SocEstimator(capacity_kwh=50, efficiency=1.0)
    est.reading(100, 25, reported_t=100)
    est.manual(500, 60)
    after = SocEstimator(capacity_kwh=50, efficiency=1.0)
    after.restore(est.to_dict())
    after.reading(700, 25, reported_t=700)  # Home Assistant gives every state a new time at its start
    assert after.soc == 60 and after.manual_anchor
    for i, soc in enumerate((25.2, 25.4, 25.6)):  # a car that reports in tenths does change
        after.reading(800 + 60 * i, soc, reported_t=800 + 60 * i)
    assert after.soc == 25.6


def test_session_energy_goes_on_from_the_meter_of_before_a_restart():
    from core.ev import SessionEnergy
    e = SessionEnergy()
    e.update(0, 100.0, 3600.0)
    e.update(10, 102.0, 3600.0)
    after = SessionEnergy(kwh=e.kwh)
    after.restore(e.to_dict(), 11000)
    assert after.update(1210, 105.5, 3600.0) == pytest.approx(3.5) and after.caught_up
    assert after.kwh == pytest.approx(5.5)
    assert after.update(1220, 105.6, 3600.0) == pytest.approx(0.1) and not after.caught_up
    # never more than the charger can have given meanwhile
    odd = SessionEnergy()
    odd.restore(e.to_dict(), 11000)
    assert odd.update(1210, 900.0, None) == pytest.approx(11.0 / 3)
    # reset meanwhile: what it counted since
    reset = SessionEnergy()
    reset.restore(e.to_dict(), 11000)
    assert reset.update(1210, 1.2, None) == pytest.approx(1.2)
    nothing = SessionEnergy()
    nothing.restore({}, 11000)
    assert nothing.update(1210, 105.5, None) == 0.0


def test_session_energy_leaves_a_late_report_of_the_last_session_out():
    from core.ev import SessionEnergy
    e = SessionEnergy()
    e.update(0, 100.0, None)
    e.update(10, 102.0, None)
    e.idle(102.4)  # unplugged; the meter reports the last bit only now
    e.start()
    e.update(30, 102.4, None)
    assert e.kwh == 0.0
    e.update(40, 102.5, None)
    assert e.kwh == pytest.approx(0.1)
    # the car of before a restart is gone, and the meter was away all that time
    gone = SessionEnergy()
    gone.restore(SessionEnergy(_last_meter=100.0, _last_t=0.0).to_dict(), 11000)
    gone.idle(None)
    gone.start()
    assert gone.update(9000, 106.0, None) == 0.0


@pytest.mark.parametrize("step", [1, 2, 500 / 230, 4, 5])
def test_the_charger_reaches_the_highest_step_asked_for(step):
    c = make_ctrl()
    c.limits.current_step_a = step
    for t in range(3600):
        c.step(float(t), free_a=25, wanted_a=16, charger_a_measured=c.current_a)
    assert c.current_a == pytest.approx(math.floor(16 / step + 1e-9) * step)


def test_the_band_of_a_start_is_for_the_fuse_not_for_a_chosen_limit():
    """Room for the least current under the import limit, and plenty under the fuse: the car starts, at the least."""
    c = make_ctrl()
    for t in range(200):
        c.step(float(t), free_a=6.9, wanted_a=6, fuse_free_a=20)
    assert c.current_a == 6
    for free, fuse in ((5.9, 20), (6.9, 6.9), (6.9, 7.5)):
        c = make_ctrl()
        for t in range(200):
            c.step(float(t), free_a=free, wanted_a=6, fuse_free_a=fuse)
        assert c.current_a == 0


def test_a_second_restart_before_the_meter_answers_keeps_when_its_value_is_from():
    from core.ev import SessionEnergy

    s = SessionEnergy()
    s.update(1000.0, 50.0, 0.0)
    for t in (None, 4600.0):  # saved again at once, and after an hour without the meter
        again = SessionEnergy()
        again.restore(s.to_dict(), 3600.0)
        if t is not None:
            again.update(t, None, None)
        assert again.to_dict() == {"meter": 50.0, "t": 1000.0}
        s = again
    last = SessionEnergy()
    last.restore(s.to_dict(), 3600.0)
    assert abs(last.update(8200.0, 90.0, None) - 7.2) < 1e-6  # two hours at no more than what the charger gives
