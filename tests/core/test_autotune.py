"""Self-tuning: loop identification, gains, oscillation guard, battery and power learners."""

import random

from custom_components.homeems.core.autotune import (
    BatteryEnergyLearner, Gains, LoopModel, LoopTuner, PowerLearner, nearest_phases, simc, step_model,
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
        grid = 600.0 if (t // 3) % 2 else -600.0  # swinging with a period of 6 s
        tuner.observe(1000.0 + t, 0.0, grid, in_control=True)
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


def test_efficiency_test_runs_each_power_once_and_ends():
    import pytest

    from core.autotune import BatteryEnergyLearner
    from core.efficiency_test import TEST_FRACTIONS, EfficiencyTest, TestRefused

    with pytest.raises(TestRefused):
        EfficiencyTest.plan(0, 50, 45, 55, 3000, 3000, 0, 0, 10.0)  # too little room either way
    learner = BatteryEnergyLearner()
    test = EfficiencyTest.plan(0, 30, 10, 100, 3000, 3600, 0, 0, 10.0)
    assert test.delta == 2.0 and test.expected_s < 3700  # runs of 2 %, edge to edge: about an hour
    assert [d for d, _w in test.steps] == [1, 1, 1, -1, -1, -1]  # room to charge: charge first
    assert [w for _d, w in test.steps][:3] == [round(3000 * f) for f in TEST_FRACTIONS]
    soc, t, seen = 30.0, 0.0, []
    while True:
        sp = test.setpoint(t, round(soc), 10, 100, learner.charge_runs, learner.discharge_runs)
        test.record_run(learner.last_run, 10.0)
        test.sample(t, soc, sp, sp, None)
        if test.new_step:
            learner.restart()
            learner.min_delta = test.delta
            test.new_step = False
        if sp is None:
            break
        if t == 600:
            live = test.info(t, learner.progress())
            assert [r["state"] for r in live["rows"]][:2] == ["current", "pending"] and live["run"]["target"] == 2.0
        seen.append(sp)
        stored = sp * (0.9 if sp > 0 else 1 / 0.9)  # 10 kWh battery, 90 % each way
        soc += stored * 10 / 3600 / 10_000 * 100
        learner.observe(round(soc), sp, 10)
        t += 10
    assert test.state == "done" and test.skipped == 0
    rows = test.info(t)["rows"]
    assert all(r["state"] == "measured" for r in rows)
    assert all(abs(r["eff"] - 0.9) < 0.06 for r in rows)  # the simulated battery: 90 % each way
    assert len(test.trace) > 100 and test.trace[1][0] - test.trace[0][0] >= 10
    assert learner.charge_runs == 3 and learner.discharge_runs == 3
    assert sorted(set(seen)) == sorted({d * w for d, w in test.steps})
    assert t < 1.3 * 3600


def test_efficiency_test_starts_with_discharge_when_full_and_can_be_stopped():
    from core.efficiency_test import EfficiencyTest

    test = EfficiencyTest.plan(0, 95, 10, 100, 3000, 3000, 2, 5, 10.0)
    assert test.steps[0][0] == -1 and test.runs_at_step == 5
    assert test.setpoint(1, 95, 10, 100, 2, 5) == -1200
    test.stop()
    assert test.setpoint(2, 95, 10, 100, 2, 5) is None and test.state == "stopped"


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
