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


def _live(learner, sig, lag: float, until: float = 3600.0, slow_every: int = 5, start: float = 0.0,
          judge_from: float = 700.0, slow=None, fast=None, scale: float = 0.8, offset: float = 100.0):
    """Feed both meters second by second and let the learner judge each minute, as the runtime does."""
    slow = slow if slow is not None else SignalBuffer(0.0)
    fast = fast if fast is not None else SignalBuffer(0.0)
    votes = []
    t = start
    while t <= until:
        fast.add(t, sig(t))                       # the fast meter: every second, no delay
        if int(t) % slow_every == 0:
            slow.add(t, sig(t - lag) * scale + offset)  # the slow one: `lag` behind, another level
        if t >= judge_from and int(t) % 60 == 0:
            votes.append(learner.judge(slow, fast, t))
        t += 1.0
    return slow, fast, votes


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
    a.votes.extend([(1000.0 + i, 3.0) for i in range(6)])
    b = LagLearner(1.0)
    assert b.restore(a.to_dict())
    assert b.learned == 3.0 and list(b.votes) == list(a.votes)
    # saved before votes had a time (plain numbers): still read; they give the reliable delay, then expire
    old = LagLearner(1.0)
    assert old.restore({"votes": [4.0] * 6, "steady": []})
    assert old.learned == 4.0
    old.prune(10 * 86400.0)
    assert not old.votes and old.learned == 4.0  # the last reliable delay is kept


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


def _pulsing(t: float) -> float:
    """A hob that pulses 2 kW on and off every 5 s: a period of exactly 10 s."""
    return 2000.0 if int(t // 5) % 2 else 0.0


def test_lag_learner_refuses_a_repeating_load_and_keeps_what_it_knew() -> None:
    """A load with a 10 s period fits shifts of 0, 10, 20 and 30 s equally well (the true delay is 20 s): no new
    estimate; the delay known before stays. A load step that is distinguishable is then learned."""
    learner = LagLearner(configured=1.0)
    slow, fast, votes = _live(learner, _pulsing, 20.0, slow_every=2)
    assert votes and all(v is None for v in votes)
    assert learner.last_reason == "ambiguous" and learner.last_corr > 0.99
    assert learner.learned is None  # nothing invented: the setting stays in use

    known = LagLearner(configured=1.0)
    known.restore({"votes": [[0.0, 18.0]] * 6})
    _live(known, _pulsing, 20.0, slow_every=2)
    assert known.learned == 18.0  # ambiguity keeps the last reliable delay

    # then the house changes in a way that can be told apart (irregular steps): the true 20 s is learned
    sig = _signal(5)
    _live(known, lambda t: sig(t - 3700), 20.0, until=3700 + 3600 * 3, start=3601, judge_from=3601,
          slow=slow, fast=fast)
    assert known.learned == 20.0


def test_lag_learner_does_not_vote_on_old_movement() -> None:
    """A slow meter that stops reporting leaves its last movement in the buffer: no votes on it."""
    sig = _signal(3)
    learner = LagLearner(configured=1.0)
    slow, fast, _ = _live(learner, sig, 5.0, until=1500)
    assert learner.votes
    for t in range(1501, 2400):  # the slow meter is quiet, the fast one goes on
        fast.add(float(t), sig(float(t)))
        if t % 60 == 0:
            learner.judge(slow, fast, float(t))
    # more than two minutes without a report: nothing judged on what is left in the buffer
    assert all(t <= 1620 for t, _v in learner.votes) and learner.last_reason == "slow_meter_quiet"


def test_lag_learner_needs_fresh_movement_for_each_vote() -> None:
    """After a vote the power holds still: the movement still in the window was already counted."""
    sig = _signal(4)
    learner = LagLearner(configured=1.0)
    slow, fast, _ = _live(learner, sig, 6.0, until=1020)
    n = len(learner.votes)
    last = learner.votes[-1][0]
    assert last == 1020.0
    held = sig(1020.0)
    for t in range(1021, 1900):
        fast.add(float(t), held)
        if t % 5 == 0:
            slow.add(float(t), held * 0.8 + 100)
        if t % 60 == 0:
            learner.judge(slow, fast, float(t))
    assert len(learner.votes) == n and learner.votes[-1][0] == last
    assert learner.last_reason in ("no_fresh_movement", "no_movement")


def test_lag_learner_votes_expire() -> None:
    learner = LagLearner(configured=1.0)
    _live(learner, _signal(), 7.0)
    assert len(learner.votes) >= 5 and learner.learned == 7.0
    learner.prune(3600.0 + 4 * 86400.0)
    assert not learner.votes
    assert learner.learned == 7.0  # the reliable delay stays until new votes agree on another


def test_lag_change_is_brought_in_gradually() -> None:
    """A learned delay of 7 s instead of the configured 1 s does not jump the computed power: 1 s per minute."""
    slow, fast = SignalBuffer(1.0), SignalBuffer(0.0)
    for t in range(0, 1200):
        fast.add(float(t), 1000.0 + 20.0 * t)  # a steady ramp
        slow.add(float(t), 1000.0 + 20.0 * t)
    learner = LagLearner(configured=1.0)
    prev = None
    applied = []
    for k, now in enumerate(range(600, 1200, 10)):
        slow.delay = learner.ramp(float(now), 7.0, current=1.0)
        applied.append(slow.delay)
        if prev is not None:
            assert abs(slow.delay - prev) <= 1.0 / 6 + 1e-9  # at most 1 s per minute, every 10 s
        prev = slow.delay
    assert applied[0] == 1.0 and applied[-1] == 7.0


def test_saved_learning_only_returns_for_the_same_measuring_chain() -> None:
    from custom_components.homeems.core.autoconf import config_signature

    sig_a = config_signature("sensor.grid", False, 2.0, sample_s=1.0)
    sig_b = config_signature("sensor.grid_new", False, 2.0, sample_s=1.0)
    assert sig_a == config_signature("sensor.grid", False, 2.0, sample_s=1.0) and sig_a != sig_b
    a = LagLearner(1.0, signature=sig_a)
    a.votes.extend([(1000.0 + i, 3.0) for i in range(6)])
    same, other = LagLearner(1.0, signature=sig_a), LagLearner(1.0, signature=sig_b)
    assert same.restore(a.to_dict()) and same.learned == 3.0
    assert not other.restore(a.to_dict()) and other.learned is None
    # data saved before signatures existed: taken unless strict
    legacy = {"votes": [3.0] * 6}
    assert LagLearner(1.0, signature=sig_a).restore(legacy)
    assert not LagLearner(1.0, signature=sig_a).restore(legacy, strict=True)
    # the house judge the same way
    judge = HouseMeterJudge(signature=sig_a)
    for i in range(700):
        judge.observe(1000.0 + i, {"fast": 200.0, "combined": 200.0, "accurate": 200.0})
    assert judge.choice is not None
    assert not HouseMeterJudge(signature=sig_b).restore(judge.to_dict())
    kept = HouseMeterJudge(signature=sig_a)
    assert kept.restore(judge.to_dict()) and kept.choice == judge.choice
    # clearing forgets everything
    same.clear()
    kept.clear()
    assert same.learned is None and not same.votes and not same.steady_rows
    assert kept.choice is None and not kept.scores()
