"""What HomeEMS works out itself: a slow meter's delay, and the meters for the house."""

import random

from custom_components.homeems.core.autoconf import HouseMeterJudge, LagLearner
from custom_components.homeems.core.measurement import SignalBuffer


def _signal(seed: int = 1):
    """A power that jumps to a new level every 20-60 s (clouds, a kettle)."""
    rnd = random.Random(seed)
    steps, t = [], 0.0
    while t < 4000:
        steps.append((t, rnd.uniform(0, 3000)))
        t += rnd.uniform(20, 60)

    def at(x: float) -> float:
        v = steps[0][1]
        for s, w in steps:
            if s > x:
                break
            v = w
        return v
    return at


def _feed(lag: float, scale: float = 0.8, offset: float = 100.0, until: float = 3600.0):
    sig = _signal()
    slow, fast = SignalBuffer(0.0), SignalBuffer(0.0)
    t = 0.0
    while t <= until:
        fast.add(t, sig(t))                       # the fast meter: every second, no delay
        if int(t) % 5 == 0:
            slow.add(t, sig(t - lag) * scale + offset)  # the slow one: every 5 s, `lag` behind, another level
        t += 1.0
    return slow, fast


def test_lag_learner_finds_the_delay_of_the_slow_meter() -> None:
    slow, fast = _feed(7.0)
    learner = LagLearner(configured=1.0)
    for now in range(700, 3601, 60):
        learner.judge(slow, fast, float(now))
    assert learner.learned == 7.0 and learner.last_corr > 0.9


def test_lag_learner_needs_movement() -> None:
    slow, fast = SignalBuffer(0.0), SignalBuffer(0.0)
    for t in range(0, 1200):
        fast.add(float(t), 500.0)
        if t % 5 == 0:
            slow.add(float(t), 480.0)
    learner = LagLearner(configured=2.0)
    for now in range(700, 1200, 60):
        assert learner.judge(slow, fast, float(now)) is None
    assert learner.learned is None  # nothing to see: the setting stays


def test_lag_learner_restores_its_votes() -> None:
    a = LagLearner(1.0)
    a.votes.extend([3.0] * 6)
    b = LagLearner(1.0)
    b.restore(a.to_dict())
    assert b.learned == 3.0


def test_house_judge_drops_the_choice_that_goes_below_zero() -> None:
    judge = HouseMeterJudge()
    rnd = random.Random(2)
    for i in range(2000):
        base = 200 + rnd.uniform(-20, 20)
        # the hybrid house dips below zero now and then (slow meters out of step), the fast one does not
        judge.observe(1000.0 + i, {"fast": base, "combined": base - (400 if i % 25 == 0 else 0), "accurate": base + rnd.uniform(-150, 150)})
    assert judge.choice == "fast"
    sc = judge.scores()
    assert sc["combined"]["below_zero"] > 0 and sc["fast"]["below_zero"] == 0
    # kept over a restart
    other = HouseMeterJudge()
    other.restore(judge.to_dict())
    assert other.choice == "fast" and other.scores()["fast"]["n"] == sc["fast"]["n"]


def test_deviation_is_measured_only_while_the_power_holds() -> None:
    slow, fast = SignalBuffer(0.0), SignalBuffer(0.0)
    learner = LagLearner(1.0)
    # moving power: nothing measured
    for t in range(0, 300):
        fast.add(float(t), 1000.0 + (t % 20) * 50)
        if t % 5 == 0:
            slow.add(float(t), 900.0 + (t % 20) * 50)
    assert learner.steady(slow, fast, 299.0) is None
    # then 1200 W held for minutes: the fast meter reads 5 % high
    for t in range(300, 700):
        fast.add(float(t), 1260.0 + (t % 3))
        if t % 5 == 0:
            slow.add(float(t), 1200.0)
    for now in (480.0, 540.0, 620.0, 699.0):
        learner.steady(slow, fast, now)
    dev = learner.deviation()
    assert dev["n"] == 2  # one per 2 minutes of the same steady stretch
    assert abs(dev["pct"] - 5.1) < 0.2 and abs(dev["offset_w"] - 61) < 2 and dev["last"]["slow_w"] == 1200.0
    again = LagLearner(1.0)
    again.restore(learner.to_dict())
    assert again.deviation()["n"] == 2
