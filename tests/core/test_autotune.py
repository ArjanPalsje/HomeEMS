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
