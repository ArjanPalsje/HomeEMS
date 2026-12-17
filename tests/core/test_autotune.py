"""Self-tuning: loop identification, gains, oscillation guard, battery and power learners."""

import random

from custom_components.homeems.core.autotune import (
    BatteryEnergyLearner, Gains, LoopModel, PlugDirectionCheck, LoopTuner, PowerLearner, nearest_phases, simc, step_model,
)
from custom_components.homeems.core.battery_control import PIConfig, ZeroGridController


def _simulate(dead_s: int, tau_s: float, gain: float, kp: float, ki: float, seconds: int, seed: int = 1):
    """Closed loop: PI -> battery (dead time + first order) -> grid meter, with a noisy house."""
    rnd = random.Random(seed)
    pi = ZeroGridController(PIConfig(kp=kp, ki=ki, settle_s=0.0, max_step_w_per_s=5000))
    tuner = LoopTuner(Gains(kp, ki, 3.0))
    sent = [0.0] * (dead_s + 1)
    bat, house, grid = 0.0, 500.0, 500.0
    errors = []
    for t in range(seconds):
        now = 1000.0 + t
        # house: steps now and then (kettle, fridge, cooker) plus noise
        if rnd.random() < 0.03:
            house = min(2500.0, max(150.0, house + rnd.choice([-1, 1]) * rnd.uniform(200, 1500)))
        sp = pi.step(now, grid, sent[-1], 3000, 3000)
        tuner.observe(now, sp, grid, in_control=True, saturated=pi.saturated)
        sent.append(sp)
        target = gain * sent[-1 - dead_s]
        bat += (target - bat) * (1 - pow(2.718281828, -1 / tau_s)) if tau_s > 0 else (target - bat)
        grid = house + bat + rnd.gauss(0, 15)
        errors.append(abs(grid))
    return tuner, errors


def test_identifies_dead_time_and_gain_in_closed_loop():
    tuner, _ = _simulate(dead_s=3, tau_s=1.5, gain=0.95, kp=0.4, ki=0.08, seconds=3 * 3600)
    m = tuner.model
    assert m is not None and tuner.fits > 0
    assert 0.7 <= m.gain <= 1.3  # gain is noisy (house steps); an overestimate only makes the loop gentler
    assert 2.0 <= m.dead_time_s + m.time_constant_s <= 6.5
    g = tuner.current
    assert 0.05 <= g.kp <= 1.0 and 0.02 <= g.ki <= 0.5


def test_simc_dead_time_dominant_gives_integral_action():
    g = simc(LoopModel(gain=1.0, dead_time_s=3.0, time_constant_s=0.0, fit=0.5))
    assert g.kp == 0.05  # floor: hardly any proportional action
    assert abs(g.ki - 1 / 7.0) < 1e-6  # 1 / (K * (tc + theta)), theta = 3 + 0.5
    g2 = simc(LoopModel(gain=1.0, dead_time_s=1.0, time_constant_s=4.0, fit=0.5))
    assert g2.kp > 0.9 and g2.settle_s == 5.0


def test_step_model_from_impulse_response():
    h = [0, 0, 0.5, 0.3, 0.15, 0.05] + [0.0] * 10  # dead time ~2 s, fast first order
    m = step_model(h)
    assert m is not None and abs(m.gain - 1.0) < 1e-9
    assert 1.5 <= m.dead_time_s <= 3.0
    assert step_model([0.01] * 16) is None  # gain 0.16: battery does not follow


def test_oscillation_guard_lowers_gains():
    tuner = LoopTuner(Gains(0.8, 0.3, 3.0))
    for t in range(200):
        grid = 600.0 if (t // 3) % 2 else -600.0  # swinging with a period of 6 s, the battery with it
        tuner.observe(1000.0 + t, -grid, grid, in_control=True)
    assert tuner.oscillations >= 1
    assert tuner.current.kp < 0.8 and tuner.current.ki < 0.3


def test_no_guard_on_house_steps():
    tuner = LoopTuner(Gains(0.8, 0.3, 3.0))
    for t in range(300):
        grid = 0.0 if t % 60 > 5 else 1500.0  # a load switching on, corrected within seconds
        tuner.observe(1000.0 + t, 0.0, grid, in_control=True)
    assert tuner.oscillations == 0


def test_tuner_round_trip():
    tuner = LoopTuner(Gains(0.7, 0.09, 3.0))
    tuner.gains = Gains(0.3, 0.12, 4.0)
    tuner.model = LoopModel(1.0, 2.0, 1.0, 0.4)
    other = LoopTuner(Gains(0.7, 0.09, 3.0))
    other.restore(tuner.to_dict())
    assert other.current == Gains(0.3, 0.12, 4.0) and other.model == tuner.model


def test_battery_learner_efficiencies():
    learner = BatteryEnergyLearner(min_delta=8)
    soc_f = 20.0
    for _ in range(4):  # charge 20 -> 80 % with 10 kWh nominal: 0.1 kWh per % stored, 0.95 efficient
        for _s in range(3600 * 3):
            if soc_f >= 80:
                break
            soc_f += 2000 * 0.95 / 3_600_000 / 0.1
            learner.observe(float(int(soc_f)), 2000.0, 1.0)
        for _s in range(3600 * 3):  # discharge back, 0.93 efficient
            if soc_f <= 20:
                break
            soc_f -= 2000 / 0.93 / 3_600_000 / 0.1
            learner.observe(float(int(soc_f)), -2000.0, 1.0)
    ch, dis = learner.efficiencies(10.0)
    assert ch is not None and abs(ch - 0.95) < 0.02
    assert dis is not None and abs(dis - 0.93) < 0.02


def test_power_learner_one_phase_car():
    p = PowerLearner(0.2, 1.2, min_s=600)
    for _ in range(1200):  # 16 A commanded on a 3-phase charger, car takes one phase
        p.observe(16 * 230.0, 16 * 230.0 * 3, 1.0)
    assert p.ready and abs(p.get() - 1 / 3) < 0.01
    assert nearest_phases(p.get(), 3) == 1


def test_tuned_gains_control_better_than_defaults():
    learned, _ = _simulate(dead_s=1, tau_s=0.5, gain=0.95, kp=0.7, ki=0.09, seconds=4 * 3600)
    _, tuned = _simulate(1, 0.5, 0.95, learned.current.kp, learned.current.ki, 4 * 3600, seed=2)
    _, default = _simulate(1, 0.5, 0.95, 0.7, 0.09, 4 * 3600, seed=2)
    assert sum(tuned) < 0.8 * sum(default)


def _true_loss_kw(p_kw: float) -> float:
    return 0.03 + 0.03 * p_kw + 0.015 * p_kw * p_kw  # electronics + switching + resistive


def test_battery_learner_learns_efficiency_against_power():
    # a 10 kWh battery, charged and discharged at different powers; the loss depends on the power
    learner = BatteryEnergyLearner(min_delta=8)
    soc_f = 20.0
    for p_w in (500, 1500, 3000, 800, 2200, 3000, 500, 1500):
        p = p_w / 1000
        for _s in range(3600 * 6):  # charge to 80 %: stored power = P - loss(P)
            if soc_f >= 80:
                break
            soc_f += (p - _true_loss_kw(p)) / 3600 / 0.1
            learner.observe(float(int(soc_f)), p_w, 1.0)
        for _s in range(3600 * 6):  # discharge to 20 %: taken from storage = P + loss(P)
            if soc_f <= 20:
                break
            soc_f -= (p + _true_loss_kw(p)) / 3600 / 0.1
            learner.observe(float(int(soc_f)), -p_w, 1.0)
    charge, discharge = learner.curves(10.0)
    assert charge is not None and discharge is not None
    assert charge[0][0] <= 600 and charge[-1][0] >= 2900  # the range of powers seen
    for w, eta in charge:
        p = w / 1000
        assert abs(eta - (p - _true_loss_kw(p)) / p) < 0.015, (w, eta)
    for w, eta in discharge:
        p = w / 1000
        assert abs(eta - p / (p + _true_loss_kw(p))) < 0.015, (w, eta)
    # low and high power lose more than the middle
    best = max(e for _w, e in charge)
    assert charge[0][1] < best and charge[-1][1] < best
    # it survives a restart
    other = BatteryEnergyLearner()
    other.restore(learner.to_dict())
    assert other.curves(10.0) == (charge, discharge)


def test_battery_learner_one_power_gives_a_flat_curve():
    learner = BatteryEnergyLearner(min_delta=8)
    soc_f = 20.0
    for _ in range(4):
        for _s in range(3600 * 6):
            if soc_f >= 80:
                break
            soc_f += 2000 * 0.92 / 3_600_000 / 0.1
            learner.observe(float(int(soc_f)), 2000.0, 1.0)
        for _s in range(3600 * 6):
            if soc_f <= 20:
                break
            soc_f -= 2000 / 0.93 / 3_600_000 / 0.1
            learner.observe(float(int(soc_f)), -2000.0, 1.0)
    charge, discharge = learner.curves(10.0)
    assert all(abs(e - 0.92) < 0.015 for _w, e in charge)
    assert all(abs(e - 0.93) < 0.015 for _w, e in discharge)


def test_efficiency_from_recorded_history():
    from custom_components.homeems.core.autotune import fits_from_history

    # recorded as the recorder keeps it: a value only when it changes; one gap of an hour without data
    soc_rec, pow_rec = [], []
    soc_f, t = 20.0, 0.0
    for p_w in (600, 2800, 1500, 600, 2800, 1500):
        for sign in (1, -1):
            p = p_w / 1000
            pow_rec.append((t, sign * p_w))
            while (soc_f < 80) if sign > 0 else (soc_f > 20):
                soc_f += sign * (p - sign * _true_loss_kw(p)) / 3600 / 0.1 * 10
                t += 10
                if not soc_rec or soc_rec[-1][1] != float(int(soc_f)):
                    soc_rec.append((t, float(int(soc_f))))
        pow_rec.append((t, 0.0))
        t += 3600  # nothing recorded for an hour
        pow_rec.append((t, None))
        t += 1
    learner = fits_from_history(soc_rec, pow_rec)
    charge, discharge = learner.curves(10.0)
    assert charge and discharge
    for w, eta in charge:
        p = w / 1000
        assert abs(eta - (p - _true_loss_kw(p)) / p) < 0.02, (w, eta)


def _charge_run(learner, ac_w=None, meter=None, battery_w=2000.0, stored_w=1800.0, cap_kwh=10.0):
    """Charge from 20 % to well over 8 % more, in 10 s ticks; ``meter`` gets the AC energy added when given."""
    soc, kwh = 20.0, 0.0
    for _ in range(2000):
        soc += stored_w * 10 / 3600 / (cap_kwh * 1000) * 100
        kwh += (ac_w if ac_w is not None else battery_w) * 10 / 3_600_000
        learner.observe(round(soc), battery_w, 10, ac_w, (meter + kwh) if meter is not None else None)
        if learner.charge_runs:
            return


def test_battery_learner_uses_the_smart_plug_when_there_is_one():
    from core.autotune import BatteryEnergyLearner

    own = BatteryEnergyLearner()
    _charge_run(own)  # the battery's own power: 2000 W in, 1800 W stored
    plug = BatteryEnergyLearner()
    _charge_run(plug, ac_w=2100.0)  # the plug sees 2100 W at the socket: more loss
    metered = BatteryEnergyLearner()
    _charge_run(metered, ac_w=2100.0, meter=12.0)
    assert own.charge_kwh_per_pct < plug.charge_kwh_per_pct
    assert abs(metered.charge_kwh_per_pct - plug.charge_kwh_per_pct) < 0.002 and metered.meter_runs == 1
    assert plug.meter_runs == 0


def test_battery_learner_forgets():
    from core.autotune import BatteryEnergyLearner

    learner = BatteryEnergyLearner()
    _charge_run(learner)
    assert learner.charge_runs == 1
    learner.forget(123.0)
    assert learner.charge_runs == 0 and learner.charge_kwh_per_pct is None and learner.charge_fit.runs == 0
    again = BatteryEnergyLearner()
    again.restore(learner.to_dict())
    assert again.reset_at == 123.0


def test_battery_learner_uses_the_batterys_own_counters():
    from core.autotune import BatteryEnergyLearner

    learner = BatteryEnergyLearner()
    soc, cin = 20.0, 100.0
    for _ in range(2000):  # it reports 2000 W, but its counter says 2100 W went in
        soc += 1800 * 10 / 3600 / 10_000 * 100
        cin += 2100 * 10 / 3_600_000
        learner.observe(round(soc), 2000.0, 10, in_kwh=cin, out_kwh=50.0)
        if learner.charge_runs:
            break
    own = BatteryEnergyLearner()
    _charge_run(own)
    assert learner.counter_runs == 1 and learner.last_run["source"] == "counter"
    assert learner.charge_kwh_per_pct > own.charge_kwh_per_pct * 1.03


def _cycle(lr, soc0=50.0, cap=7.0, rt=0.88, kwh_in=4.0, soc_noise=0.0, source="counter", start=(10.0, 20.0)):
    """Charge ``kwh_in`` then give back what comes out, in small steps; the state of charge follows the energy."""
    e_in, e_out = start
    soc = soc0
    eta = rt ** 0.5
    for _ in range(40):
        e_in += kwh_in / 40
        soc += kwh_in / 40 * eta / cap * 100
        lr.observe(soc + soc_noise, cap, e_in, e_out, source)
    for _ in range(40):
        e_out += kwh_in * rt / 40
        soc -= kwh_in * rt / 40 / eta / cap * 100
        lr.observe(soc + soc_noise, cap, e_in, e_out, source)
    return e_in, e_out


def test_roundtrip_is_measured_with_meters_over_whole_cycles():
    from core.autotune import RoundTripLearner

    lr = RoundTripLearner()
    lr.observe(50, 7.0, 10.0, 20.0, "counter")
    end = _cycle(lr)
    assert lr.cycles == 1 and abs(lr.roundtrip - 0.88) < 0.01
    # a state of charge 2 % off at the close changes the result only a little: the meters carry it
    lr2 = RoundTripLearner()
    lr2.observe(50, 7.0, 10.0, 20.0, "counter")
    _cycle(lr2, soc_noise=2.0)
    assert lr2.cycles == 1 and abs(lr2.roundtrip - 0.88) < 0.05
    # too little energy for a cycle: nothing yet
    lr3 = RoundTripLearner()
    lr3.observe(50, 7.0, 10.0, 20.0, "counter")
    _cycle(lr3, kwh_in=2.0)
    assert lr3.cycles == 0 and lr3.roundtrip is None
    # a meter that was reset does not count as energy, another source starts again
    lr.observe(50, 7.0, 0.0, 0.0, "counter")
    assert lr.e_in == 0.0
    lr.observe(50, 7.0, 1.0, 1.0, "plug")
    assert lr.roundtrip is None and lr.cycles == 0
    restored = RoundTripLearner()
    restored.restore({"source": "counter", "roundtrip": 0.88, "cycles": 1})
    assert restored.roundtrip == 0.88 and end[0] > 10



def test_only_the_round_trip_does_not_hang_on_the_capacity() -> None:
    """Charging and discharging against a capacity that is off move apart, their product does not."""
    from core.autotune import BatteryEnergyLearner

    lr = BatteryEnergyLearner(min_delta=2)
    soc = 50.0
    for k in range(6):  # 10 kWh battery, 90% charging, 90% discharging, at several powers
        for direction, w in ((1, 1000.0 + 400 * k), (-1, 600.0 + 300 * k)):
            for _ in range(40):
                stored = w * 60 / 3_600_000 * (0.9 if direction > 0 else 1 / 0.9)
                soc += direction * stored / 10 * 100
                lr.observe(round(soc, 1), direction * w, 60.0)
    a_c, a_d = lr.curves(9.0, clamp=False)
    b_c, b_d = lr.curves(11.0, clamp=False)
    assert a_c and a_d and b_c and b_d
    from core.timeline import interp_curve
    w = 1500.0
    assert abs(interp_curve(a_c, w) - interp_curve(b_c, w)) > 0.05  # the split moves with the capacity ...
    ra = interp_curve(a_c, w) * interp_curve(a_d, w)
    rb = interp_curve(b_c, w) * interp_curve(b_d, w)
    assert abs(ra - rb) < 0.005 and abs(ra - 0.81) < 0.01  # ... the round trip does not


def _run_test(test, eta_c, eta_d, soc=30.0, cap=7.0, respond_after=0.0, max_w=None, min_w=0.0):
    """Drive a battery test against a simulated battery: integer state of charge, energy counted at the socket."""
    e_in = e_out = now = sp = 0.0
    while now < 400 * 3600:
        reported = float(int(soc))
        got = 0.0 if abs(sp) < min_w else 0.0 if now - test.step_start < respond_after else (min(sp, max_w) if max_w and sp > 0 else sp)
        test.observe(now, sp, got, None, reported, e_in, e_out)
        sp = test.setpoint(now, reported, 0, 100)
        if sp is None:
            return now
        got = 0.0 if abs(sp) < min_w else 0.0 if now - test.step_start < respond_after else (min(sp, max_w) if max_w and sp > 0 else sp)
        ac = got * 10 / 3_600_000
        if got > 0:
            e_in += ac
            soc += ac * eta_c(got) / cap * 100
        elif got < 0:
            e_out -= ac
            soc += ac / eta_d(-got) / cap * 100
        now += 10
    return now


def test_round_trip_test_measures_the_round_trip_per_power():
    import pytest

    from core.efficiency_test import EfficiencyTest, TestRefused, test_powers

    assert test_powers(3344, 3344) == [100, 350, 800, 2500, 3344] and test_powers(2000, 1500) == [100, 350, 800, 1500]
    with pytest.raises(TestRefused):
        EfficiencyTest.plan(0, 50, 45, 55, 3000, 3000, 7.0)  # too little room either way
    test = EfficiencyTest.plan(0, 30, 0, 100, 3344, 3344, 7.0, pct=5)
    assert test.plan_steps[:2] == [(1, 100), (-1, 100)] and len(test.plan_steps) == 10
    eta_c = lambda w: 0.97 - 0.02 * w / 3344  # noqa: E731
    eta_d = lambda w: 0.80 + 0.13 * w / (w + 400)  # noqa: E731
    end = _run_test(test, eta_c, eta_d)
    assert test.state == "done" and end < 1.2 * test.expected_s
    for p in test.pairs():
        assert abs(p["roundtrip"] - eta_c(p["w"]) * eta_d(p["w"])) < 0.02
    tot = test.totals()
    assert tot["pct_in"] == tot["pct_out"] == 25 and abs(tot["lost_kwh"] - (tot["in_kwh"] - tot["out_kwh"])) < 0.002
    res = test.result(end)
    assert res["kind"] == "roundtrip" and len(res["points"]) == 5 and res["complete"] and res["curves"] is None


def test_charge_and_discharge_test_gives_every_combination_and_both_shapes():
    from core.efficiency_test import EfficiencyTest

    test = EfficiencyTest.plan(0, 30, 0, 100, 2500, 2500, 7.0, pct=4, kind="curve")
    assert len(test.plan_steps) == 2 * 2 * 16  # 4 powers: 16 combinations, twice, two parts each
    first = test.plan_steps[:6]
    assert first == [(1, 100), (-1, 100), (1, 100), (-1, 350), (1, 100), (-1, 800)]  # charging held, discharging varies
    half = test.plan_steps[32:38]
    assert half == [(1, 100), (-1, 100), (1, 350), (-1, 100), (1, 800), (-1, 100)]  # then the other way round
    eta_c = lambda w: 0.97 - 0.03 * w / 2500  # noqa: E731
    eta_d = lambda w: 0.82 + 0.10 * w / (w + 400)  # noqa: E731
    _run_test(test, eta_c, eta_d)
    assert test.state == "done"
    m = {(c, d): v for c, d, v in test.matrix()}
    assert len(m) == 16 and abs(m[(2500, 350)] - eta_c(2500) * eta_d(350)) < 0.02
    cv = test.curves()
    assert cv["ref_w"] == 350
    c, d = dict(cv["charge"]), dict(cv["discharge"])
    # the shape of each is measured (charging worse at high power, discharging better), the split taken equal at 350 W
    assert c[350] > c[2500] and d[350] < d[2500] and abs(c[350] - d[350]) < 1e-3
    assert abs(c[2500] / c[350] - eta_c(2500) / eta_c(350)) < 0.02
    assert test.agreement() is not None and test.agreement() < 0.05


def test_battery_test_starts_with_discharge_when_full_waits_and_can_be_stopped():
    from core.efficiency_test import EfficiencyTest

    test = EfficiencyTest.plan(0, 95, 0, 100, 3000, 3000, 7.0)
    assert test.plan_steps[0] == (-1, 100)
    assert test.setpoint(1, 95, 0, 100) == -100
    # a slow battery: no state-of-charge part starts before it follows (or the wait is over)
    test.observe(60, -100, 0.0, None, 95, 0.0, 0.0)
    test.setpoint(60, 95, 0, 100)
    assert test.phase == "wait" and test.info(60)["rows"][0]["phase"] == "wait"
    test.observe(100, -100, -97.0, None, 95, 0.0, 0.0)
    test.setpoint(100, 95, 0, 100)
    assert test.phase == "start"
    test.stop()
    assert test.setpoint(200, 95, 0, 100) is None and test.state == "stopped" and test.result(200) is None


def test_battery_test_held_back_too_long_gives_up_that_part():
    from core.efficiency_test import EfficiencyTest

    test = EfficiencyTest.plan(0, 30, 0, 100, 2500, 2500, 7.0, pct=4)
    _run_test(test, lambda w: 0.95, lambda w: 0.9, max_w=1000)  # charging never gets above 1000 W
    by = {(r["dir"], r["w"]): r["state"] for r in test.results}
    assert by[(1, 350)] == "measured" and by[(1, 2500)] == "measured_low"
    low = next(r for r in test.results if r["dir"] == 1 and r["w"] == 2500)
    assert abs(low["got_w"] - 1000) < 30  # counted at the power it really had


def test_a_long_battery_test_can_be_paused_kept_and_resumed():
    import json

    from core.efficiency_test import EfficiencyTest

    eta_c, eta_d = (lambda w: 0.95), (lambda w: 0.9)
    test = EfficiencyTest.plan(0, 30, 0, 100, 2500, 2500, 7.0, pct=4, kind="curve")
    full = EfficiencyTest.plan(0, 30, 0, 100, 2500, 2500, 7.0, pct=4, kind="curve")
    _run_test(full, eta_c, eta_d)
    # run a while, pause in the middle of a part
    e_in = e_out = now = sp = 0.0
    soc = 30.0
    while len(test.results) < 5:
        test.observe(now, sp, sp, None, float(int(soc)), e_in, e_out)
        sp = test.setpoint(now, float(int(soc)), 0, 100)
        ac = sp * 10 / 3_600_000
        if sp > 0:
            e_in += ac
            soc += ac * 0.95 / 7.0 * 100
        else:
            e_out -= ac
            soc += ac / 0.9 / 7.0 * 100
        now += 10
    test.pause(now)
    assert test.state == "paused" and test.active and not test.running
    assert test.setpoint(now + 10, float(int(soc)), 0, 100) is None and test.state == "paused"
    assert test.info(now)["rows"][5]["state"] == "paused"
    # kept over a restart (as JSON), then resumed hours later: it finishes, what was measured before counts
    kept = EfficiencyTest.from_dict(json.loads(json.dumps(test.to_dict())), now + 3600)
    assert kept.state == "paused" and len(kept.results) == 5 and kept.plan_steps == test.plan_steps
    kept.resume(now + 7200)
    assert kept.running and kept.phase == "wait" and kept.paused_s == 7200
    e_in2, e_out2, t, sp = e_in, e_out, now + 7200, 0.0
    while t < now + 400 * 3600:
        kept.observe(t, sp, sp, None, float(int(soc)), e_in2, e_out2)
        sp = kept.setpoint(t, float(int(soc)), 0, 100)
        if sp is None:
            break
        ac = sp * 10 / 3_600_000
        if sp > 0:
            e_in2 += ac
            soc += ac * 0.95 / 7.0 * 100
        else:
            e_out2 -= ac
            soc += ac / 0.9 / 7.0 * 100
        t += 10
    assert kept.state == "done" and len(kept.results) == len(kept.plan_steps)
    assert all(abs(p["roundtrip"] - 0.855) < 0.03 for p in kept.pairs())


def test_a_plug_that_does_not_see_the_way_out_is_found():
    def run(plug_for):
        c = PlugDirectionCheck()
        for _ in range(130):
            c.observe(1500.0, plug_for(1500.0), 5)
        assert c.status == "unknown"  # not judged before it saw discharging too
        for _ in range(130):
            c.observe(-1200.0, plug_for(-1200.0), 5)
        return c

    assert run(lambda w: w * 1.08 if w > 0 else w * 0.92).status == "ok"  # both ways, with the conversion loss
    assert run(lambda w: abs(w) * 1.05).status == "one_way"  # the same power, always positive
    assert run(lambda w: w * 1.05 if w > 0 else 0.0).status == "one_way"  # nothing on the way out
    assert run(lambda w: 3.0 * w).status == "unknown"  # agrees neither way: no verdict on the direction
    c = run(lambda w: abs(w))
    c.observe(100.0, -500.0, 5)  # too little power to judge
    assert c.secs[0] == 650
    for _ in range(1000):  # set up again: judged again
        c.observe(-1200.0, -1100.0, 5)
    assert c.status == "ok"
    d = PlugDirectionCheck()
    d.restore(c.to_dict())
    assert d.status == "ok" and all(abs(a - b) < 0.1 for a, b in zip(d.secs, c.secs))


def test_a_power_the_battery_does_not_follow_is_given_up_quickly():
    from core.efficiency_test import TEST_NO_RESPONSE_S, TEST_WAIT_S, EfficiencyTest

    test = EfficiencyTest.plan(0, 30, 0, 100, 2500, 2500, 7.0, pct=4, kind="curve")
    _run_test(test, lambda w: 0.95, lambda w: 0.9, min_w=200)  # does nothing below 200 W
    assert test.state == "done"
    slow = [r for r in test.results if r["w"] == 100]
    assert slow and all(r["state"] == "no_response" for r in slow)
    first = [r for r in slow if r["dir"] == 1][0]
    assert first["e"] - first["s"] <= TEST_WAIT_S + TEST_NO_RESPONSE_S + 20  # not hours of waiting
    assert all(r["e"] - r["s"] < 20 for r in slow[2:])  # and later parts at that power not again
    assert {p["w"] for p in test.pairs()} == {350, 800, 2500}






def _feed(tuner, t0: float, seconds: float, house, battery, fast_step: bool = True, hz: float = 5.0,
          meter_lag_s: float = 0.0, saturated=None, in_control: bool = True) -> float:
    """Control steps at irregular moments (the regular second plus fast-meter steps in between). The battery
    meter may lag the grid meter by ``meter_lag_s``: its value then describes an earlier moment, and says so."""
    t, changed = t0, False
    k = 0
    while t < t0 + seconds:
        bat = battery(t)
        measured = battery(t - meter_lag_s)
        changed |= tuner.observe(t, bat, house(t) + bat, in_control=in_control,
                                 saturated=bool(saturated and saturated(k)), battery_w=measured,
                                 fast_step=fast_step, grid_t=t, battery_t=t - meter_lag_s)
        t = round(t + (1 / hz if int(t * hz) % 3 else 0.35), 3)
    return t


def _calm(tuner, t0: float, seconds: float, fast_step: bool = True) -> float:
    """Calm, active PI control at 1 Hz: the house changes by 600 W every minute and the battery takes it over."""
    t = t0
    while t < t0 + seconds:
        house = 1200.0 + (600.0 if int(t // 60) % 2 else 0.0)
        tuner.observe(t, -house, 0.0, in_control=True, battery_w=-house, fast_step=fast_step, grid_t=t, battery_t=t)
        t += 1.0
    return t


def _swing(t: float) -> float:
    return -3000.0 if int(t) % 2 else 0.0


def test_guard_pauses_the_fast_step_when_the_loop_swings():
    """The loop swings (battery 0 <-> -3000 W every 2 s, the house a steady 1700 W, as seen in a real home): the
    guard turns the fast step off within about half a minute, then lowers the gains if it keeps swinging."""
    from custom_components.homeems.core.autotune import Gains, LoopTuner

    tuner = LoopTuner(Gains(0.7, 0.09, 3.0))
    t = _feed(tuner, 1000.0, 40, lambda t: 1700.0, _swing)
    assert not tuner.fast_ok and tuner.last_action == "fast_step_off" and tuner.oscillations == 1
    assert tuner.last_cause == "loop"
    assert tuner.current.kp == 0.7  # the gains are not touched for this
    t = _feed(tuner, t, 90, lambda t: 1700.0, _swing)
    assert tuner.last_action == "gains_lowered" and tuner.current.kp < 0.7
    # six hours later, without any proof of calm control: the fast step stays off (point 20)
    _feed(tuner, t + 6 * 3600, 2, lambda t: 1700.0, lambda t: -1700.0)
    assert not tuner.fast_ok and tuner.fast_threshold(300.0) == 0.0
    # it survives a restart
    again = LoopTuner(Gains(0.7, 0.09, 3.0))
    again.restore(tuner.to_dict())
    assert not again.fast_ok and again.fast_trips == 1 and again.ceiling == tuner.ceiling


def test_guard_leaves_a_pulsing_load_alone():
    """An induction hob pulsing 2 kW on and off: the battery follows it and the grid swings a little, but the house
    itself swings: that is not the loop, nothing is turned off."""
    from custom_components.homeems.core.autotune import Gains, LoopTuner

    tuner = LoopTuner(Gains(0.7, 0.09, 3.0))
    house = lambda t: 2300.0 if int(t / 2) % 2 else 300.0  # noqa: E731
    follow = lambda t: -house(t - 0.6)  # noqa: E731
    _feed(tuner, 1000.0, 120, house, follow)
    assert tuner.fast_ok and tuner.oscillations == 0


# -- point 19: limited steps, slow swings, meters out of step ---------------------------------------------------------

def _square(period: float, amp: float):
    return lambda t: amp if (t % period) < period / 2 else -amp


def test_guard_still_sees_a_swing_with_every_fifth_step_at_a_limit():
    from custom_components.homeems.core.autotune import Gains, LoopTuner

    for battery_known in (False, True):
        tuner = LoopTuner(Gains(0.8, 0.3, 3.0))
        for k in range(200):  # a 6 s swing; every fifth step the PI is at its limit
            grid = 600.0 if (k // 3) % 2 else -600.0
            # the house holds 1700 W: the battery is what moves the grid
            tuner.observe(1000.0 + k, -grid - 1700.0, grid, in_control=True, saturated=k % 5 == 0,
                          battery_w=grid - 1700.0 if battery_known else None, grid_t=1000.0 + k, battery_t=1000.0 + k)
        assert tuner.oscillations >= 2, battery_known
        assert tuner.current.kp < 0.8


def test_guard_sees_a_slow_swing():
    """A swing with a period of 20 s: only one and a half swings in half a minute, three in a minute and a half."""
    from custom_components.homeems.core.autotune import Gains, LoopTuner

    tuner = LoopTuner(Gains(0.8, 0.3, 3.0))
    sq = _square(20.0, 600.0)
    for k in range(200):
        t = 1000.0 + k
        # the house holds 1700 W; the setpoint leads the battery by half a period (a dead-time limit cycle)
        tuner.observe(t, -sq(t) - 1700.0, sq(t), in_control=True, battery_w=sq(t) - 1700.0, grid_t=t, battery_t=t)
    assert tuner.oscillations >= 1 and tuner.last_cause == "loop"
    # a 6 s swing is still caught within half a minute
    fast = LoopTuner(Gains(0.8, 0.3, 3.0))
    sq6 = _square(6.0, 600.0)
    for k in range(35):
        t = 1000.0 + k
        fast.observe(t, -sq6(t), sq6(t), in_control=True, fast_step=True)
    assert not fast.fast_ok


def test_meters_out_of_step_make_the_cause_unknown_and_the_guard_still_acts():
    """The battery meter runs 1 or 2 s behind the grid meter: grid − battery would show a swinging house that is
    not there. That is not taken as the house: the cause is unknown and control is limited."""
    from custom_components.homeems.core.autotune import Gains, LoopTuner

    for lag in (1.0, 2.0):
        tuner = LoopTuner(Gains(0.7, 0.09, 3.0))
        _feed(tuner, 1000.0, 40, lambda t: 1700.0, _swing, meter_lag_s=lag)
        assert not tuner.fast_ok and tuner.last_cause == "unknown", lag


def test_a_real_periodic_house_load_with_aligned_meters_is_followed_not_damped():
    from custom_components.homeems.core.autotune import Gains, LoopTuner

    for period in (6.0, 10.0, 20.0):
        tuner = LoopTuner(Gains(0.7, 0.09, 3.0))
        house = lambda t, p=period: 1300.0 + _square(p, 1000.0)(t)  # noqa: E731
        follow = lambda t, h=house: -h(t - 1.0)  # noqa: E731  the battery takes the load over a second later
        _feed(tuner, 1000.0, 300, house, follow, hz=2.0)
        assert tuner.fast_ok and tuner.oscillations == 0, period


def test_a_swinging_loop_on_top_of_a_pulsing_load_is_caught():
    """Mixed: the hob pulses (10 s) and the battery follows it, but the loop also swings by itself (6 s)."""
    from custom_components.homeems.core.autotune import Gains, LoopTuner

    tuner = LoopTuner(Gains(0.7, 0.09, 3.0))
    house = lambda t: 1000.0 + _square(10.0, 300.0)(t)  # noqa: E731
    battery = lambda t: -house(t - 1.0) + _square(6.0, 1500.0)(t)  # noqa: E731
    _feed(tuner, 1000.0, 120, house, battery, hz=2.0)
    assert not tuner.fast_ok and tuner.last_cause == "loop"


# -- point 20: the fast step back only on proof ----------------------------------------------------------------------

def _tripped():
    from custom_components.homeems.core.autotune import Gains, LoopTuner

    tuner = LoopTuner(Gains(0.7, 0.09, 3.0))
    t = _feed(tuner, 1000.0, 40, lambda t: 1700.0, _swing)
    assert not tuner.fast_ok
    return tuner, t


def test_fast_step_is_not_retried_after_a_night_in_manual_mode_or_an_outage():
    tuner, t = _tripped()
    # a night in manual mode: steps come, but the PI is not in charge
    t += 60
    for k in range(8 * 360):
        tuner.observe(t + 10 * k, -1500.0, 0.0, in_control=False, battery_w=-1500.0, fast_step=True)
    assert not tuner.fast_ok
    # then a long outage: one step 10 hours later
    tuner.observe(t + 18 * 3600, -1500.0, 0.0, in_control=True, battery_w=-1500.0, fast_step=True,
                  grid_t=t + 18 * 3600, battery_t=t + 18 * 3600)
    assert not tuner.fast_ok
    # and steps with the grid meter out (in control, but no valid measurement) do not count either
    t2 = t + 18 * 3600
    for k in range(3600):
        tuner.observe(t2 + k, -1500.0 - (k % 120) * 10, 0.0, in_control=True, fast_step=True, measurement_ok=False)
    assert not tuner.fast_ok and tuner.stable_s == 0.0


def test_fast_step_comes_back_after_proven_calm_control_as_a_trial():
    from custom_components.homeems.core.autotune import FAST_TRIAL_S, STABLE_REQUIRED_S

    tuner, t = _tripped()
    t = _calm(tuner, t + 6 * 3600, STABLE_REQUIRED_S - 30)
    assert not tuner.fast_ok  # just before the minimum
    t = _calm(tuner, t, 60)
    assert tuner.fast_ok and tuner.fast_trial and tuner.last_action == "fast_step_retry"  # just after it
    assert tuner.fast_threshold(300.0) == 600.0  # the trial: only larger jumps
    t = _calm(tuner, t, FAST_TRIAL_S + 5)
    assert tuner.fast_ok and not tuner.fast_trial and tuner.fast_threshold(300.0) == 300.0
    assert tuner.last_action == "fast_step_restored"


def test_fast_step_needs_the_elapsed_time_too():
    from custom_components.homeems.core.autotune import STABLE_REQUIRED_S

    tuner, t = _tripped()
    _calm(tuner, t + 60, STABLE_REQUIRED_S + 60)  # proven calm, but only half an hour after the trip
    assert not tuner.fast_ok


def test_swinging_again_on_trial_turns_it_off_and_asks_for_longer_proof():
    from custom_components.homeems.core.autotune import STABLE_REQUIRED_S

    tuner, t = _tripped()
    t = _calm(tuner, t + 6 * 3600, STABLE_REQUIRED_S + 30)
    assert tuner.fast_trial
    t = _feed(tuner, t, 40, lambda t: 1700.0, _swing)
    assert not tuner.fast_ok and not tuner.fast_trial and tuner.fast_trips == 2
    t = _calm(tuner, t + 6 * 3600, STABLE_REQUIRED_S + 30)
    assert not tuner.fast_ok  # the second time it takes twice as long
    t = _calm(tuner, t, STABLE_REQUIRED_S)
    assert tuner.fast_ok and tuner.fast_trial


def test_guard_gives_up_on_the_fast_step_after_three_times():
    from custom_components.homeems.core.autotune import FAST_MAX_TRIPS, STABLE_REQUIRED_S

    tuner, t = _tripped()
    for trip in range(1, FAST_MAX_TRIPS):
        t = _calm(tuner, t + 6 * 3600, STABLE_REQUIRED_S * 2 ** (trip - 1) + 30)
        assert tuner.fast_ok, trip
        t = _feed(tuner, t, 40, lambda t: 1700.0, _swing)
        assert not tuner.fast_ok
    assert tuner.fast_trips == FAST_MAX_TRIPS
    _calm(tuner, t + 6 * 3600, STABLE_REQUIRED_S * 8)
    assert not tuner.fast_ok  # no fourth try


def test_the_guard_holds_whether_or_not_gains_are_learned():
    """Self-tuning off (no learned gains) during a block: the fast step stays off and the lowered gains stay."""
    from custom_components.homeems.core.autotune import Gains, LoopTuner

    tuner = LoopTuner(Gains(0.7, 0.09, 3.0), learning=False)
    t = _feed(tuner, 1000.0, 40, lambda t: 1700.0, _swing)
    t = _feed(tuner, t, 90, lambda t: 1700.0, _swing)
    assert not tuner.fast_ok and tuner.last_action == "gains_lowered"
    assert tuner.applied().kp < 0.7 and tuner.fast_threshold(300.0) == 0.0
    # switching self-tuning on and off again changes nothing about the block
    tuner.learning = True
    assert tuner.fast_threshold(300.0) == 0.0 and tuner.applied().kp < 0.7
    tuner.learning = False
    assert tuner.fast_threshold(300.0) == 0.0 and tuner.applied().kp < 0.7
    assert tuner.applied().kp <= tuner.ceiling.kp


def test_proof_of_calm_is_not_kept_over_a_restart():
    from custom_components.homeems.core.autotune import STABLE_REQUIRED_S, Gains, LoopTuner

    tuner, t = _tripped()
    t = _calm(tuner, t + 6 * 3600, STABLE_REQUIRED_S - 60)
    again = LoopTuner(Gains(0.7, 0.09, 3.0))
    again.restore(tuner.to_dict())
    assert not again.fast_ok and again.stable_s == 0.0
    _calm(again, t, 120)
    assert not again.fast_ok  # the half hour starts again


# -- point 27 and 28: learn only from what can be traced; a fit does not undo damping ---------------------------------

def _loop(tuner, seconds: int, dead_s: float = 3.0, tau_s: float = 1.5, gain: float = 0.95, kp: float = 0.4,
          ki: float = 0.08, seed: int = 1, write_every: int = 1, in_control: bool = True, saturated: bool = False,
          write_failed: bool = False, gain_of=None, jitter: bool = False):
    """A closed loop that applies only what was really sent (dead time + first order), with a noisy house; the
    tuner gets the asked and the sent setpoint. ``jitter``: steps at irregular moments (fast-meter steps)."""
    rnd = random.Random(seed)
    pi = ZeroGridController(PIConfig(kp=kp, ki=ki, settle_s=0.0, max_step_w_per_s=5000))
    sent_hist = [(0.0, 0.0)]  # (time, value sent)
    bat, house, grid, sent = 0.0, 500.0, 500.0, 0.0
    t, last_write = 1000.0, -1e9
    dt_sim = 0.05
    sim_t = t
    while t < 1000.0 + seconds:
        if rnd.random() < 0.03:
            house = min(2500.0, max(150.0, house + rnd.choice([-1, 1]) * rnd.uniform(200, 1500)))
        sp = pi.step(t, grid, sent, 3000, 3000)
        sent_w = None
        if t - last_write >= write_every - 1e-9:
            sent, last_write, sent_w = sp, t, sp
            sent_hist.append((t, sp))
        tuner.observe(t, sp, grid, in_control=in_control, saturated=saturated or pi.saturated,
                      sent_w=None if write_failed else sent_w, write_failed=write_failed and sent_w is not None)
        nxt = t + (rnd.choice((0.2, 0.35, 0.45)) if jitter and rnd.random() < 0.5 else 1.0)
        while sim_t < nxt:  # the plant, in fine steps: the battery does what was sent dead_s ago
            target = next(v for ts, v in reversed(sent_hist) if ts <= sim_t - dead_s) if sent_hist[0][0] <= sim_t - dead_s else 0.0
            g = gain_of(sim_t) if gain_of else gain
            bat += (g * target - bat) * (1 - pow(2.718281828, -dt_sim / tau_s))
            sim_t += dt_sim
        grid = house + bat + rnd.gauss(0, 15)
        t = nxt
    return tuner


def test_no_fit_from_steps_that_were_not_traceable():
    from custom_components.homeems.core.autotune import Gains, LoopTuner

    cases = {
        "manual": dict(in_control=False),
        "at a limit": dict(saturated=True),
        "writes failed": dict(write_failed=True),
    }
    for name, kw in cases.items():
        tuner = _loop(LoopTuner(Gains(0.4, 0.08, 3.0)), 3600, **kw)
        assert tuner.fits == 0 and tuner.model is None, name
    # a grid meter that is not valid
    tuner = LoopTuner(Gains(0.4, 0.08, 3.0))
    rnd = random.Random(3)
    for k in range(3600):
        sp = rnd.uniform(-2000, 2000)
        tuner.observe(1000.0 + k, sp, sp + 500, in_control=True, sent_w=sp, measurement_ok=False)
    assert tuner.fits == 0
    # nothing ever sent (every write skipped): nothing to learn from
    tuner = LoopTuner(Gains(0.4, 0.08, 3.0))
    for k in range(3600):
        sp = rnd.uniform(-2000, 2000)
        tuner.observe(1000.0 + k, sp, sp + 500, in_control=True, sent_w=None)
    assert tuner.fits == 0


def test_a_valid_loop_still_learns_from_what_was_sent():
    """Writes go out only every 3 s (write interval); the tuner learns from what was sent, at irregular steps."""
    from custom_components.homeems.core.autotune import Gains, LoopTuner

    tuner = _loop(LoopTuner(Gains(0.4, 0.08, 3.0)), 3 * 3600, write_every=3, jitter=True)
    m = tuner.model
    assert m is not None and tuner.fits > 0
    assert 0.7 <= m.gain <= 1.3
    assert 2.5 <= m.dead_time_s + m.time_constant_s <= 6.5


def test_a_candidate_the_other_window_does_not_confirm_is_rejected():
    """The battery's response differs from minute to minute (gain 1.2, then 0.4): the halves disagree."""
    from custom_components.homeems.core.autotune import Gains, LoopTuner

    tuner = _loop(LoopTuner(Gains(0.4, 0.08, 3.0)), 3 * 3600, gain_of=lambda t: 1.2 if int(t // 60) % 2 else 0.4)
    assert tuner.fits == 0 and tuner.fits_rejected > 0 and tuner.gains is None


def test_a_fit_does_not_undo_the_guards_damping():
    from custom_components.homeems.core.autotune import Gains, LoopTuner

    tuner = LoopTuner(Gains(0.4, 0.08, 3.0))
    tuner.gains = tuner.ceiling = Gains(0.1, 0.02, 6.0)  # as the guard left it
    seen = []
    observe = tuner.observe

    def watched(*a, **kw):
        changed = observe(*a, **kw)
        if tuner.fits and tuner.ceiling is not None and tuner.ceiling.ki == 0.02:
            seen.append((tuner.current, tuner.gains))
        return changed

    tuner.observe = watched
    _loop(tuner, 3 * 3600)
    assert tuner.fits > 0 and tuner.model is not None and seen
    # while the cap stood, no fit lifted the gains past it (the model alone would ask for more: ki ~0.15)
    assert all(c.kp <= 0.1 and c.ki <= 0.02 and g.ki <= 0.02 for c, g in seen)


def test_calm_control_lifts_the_cap_a_step_at_a_time():
    from custom_components.homeems.core.autotune import STABLE_REQUIRED_S, Gains, LoopTuner

    tuner = LoopTuner(Gains(0.4, 0.08, 3.0))
    tuner.gains = tuner.ceiling = Gains(0.1, 0.02, 6.0)
    _calm(tuner, 1000.0, STABLE_REQUIRED_S + 30, fast_step=False)
    assert tuner.last_action == "gains_released" and abs(tuner.ceiling.ki - 0.024) < 1e-9


# -- point 32: saved tuning belongs to one measuring chain -----------------------------------------------------------

def test_tuning_returns_only_for_the_same_chain_and_can_be_cleared():
    from custom_components.homeems.core.autoconf import config_signature
    from custom_components.homeems.core.autotune import Gains, LoopTuner

    sig = config_signature("sensor.grid", "number.bat_sp", False, 2.0, sample_s=1.0)
    flipped = config_signature("sensor.grid", "number.bat_sp", True, 2.0, sample_s=1.0)
    tuner = LoopTuner(Gains(0.7, 0.09, 3.0), signature=sig)
    tuner.gains = Gains(0.3, 0.12, 4.0)
    tuner.model = LoopModel(1.0, 2.0, 1.0, 0.4)
    tuner.fast_ok, tuner.fast_trips, tuner.ceiling = False, 1, Gains(0.3, 0.12, 4.0)
    same = LoopTuner(Gains(0.7, 0.09, 3.0), signature=sig)
    assert same.restore(tuner.to_dict()) and same.current == Gains(0.3, 0.12, 4.0)
    other = LoopTuner(Gains(0.7, 0.09, 3.0), signature=flipped)
    assert not other.restore(tuner.to_dict())
    assert other.current == Gains(0.7, 0.09, 3.0) and other.model is None and other.fast_ok
    # clearing during active tuning: what was learned goes, the guard's block stays (unless asked)
    same.clear()
    assert same.gains is None and same.model is None and same.fits == 0
    assert not same.fast_ok and same.ceiling is not None
    same.clear(keep_safety=False)
    assert same.fast_ok and same.ceiling is None and same.current == Gains(0.7, 0.09, 3.0)
