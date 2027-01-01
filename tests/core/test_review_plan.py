"""The plan of the car with a little sun, and a program whose start was missed (review B-03, B-05)."""

from __future__ import annotations

import itertools
import math
import random

import pytest

from custom_components.homeems.core.appliance import (
    JOB_EXPIRED, JOB_STARTING, JOB_WAITING, Job, JobTracker, RunProfile, TrackerConfig, TrackerInputs, best_start,
)
from custom_components.homeems.core.ev import EVPlanRequest, plan_ev
from custom_components.homeems.core.timeline import Slot

H = 3600.0
Q = 900.0


def _real_cost(slots: list[Slot], power: list[float]) -> float:
    """What a plan costs: each slot's own sun first, the rest from the grid."""
    cost = 0.0
    for s, p in zip(slots, power):
        sun = min(p, max(0.0, s.solar_w - s.load_w))
        cost += (sun * s.solar_price + (p - sun) * s.import_price) * s.hours / 1000
    return cost


def _day(sun_w: float) -> list[Slot]:
    """Sun from 12:00 to 14:00, a cheap night from 22:00."""
    return [Slot(k * Q, (k + 1) * Q, 0.20 if k >= 88 else 0.30, 0.05, solar_w=sun_w if 48 <= k < 56 else 0.0)
            for k in range(96)]


def test_the_cost_does_not_jump_with_a_little_less_sun():
    costs = []
    for sun in range(3500, 4550, 50):
        slots = _day(sun)
        plan = plan_ev(slots, EVPlanRequest(8.0, 24 * H, 4140, 11040), 17250)
        assert plan.shortfall_kwh < 0.01
        costs.append(_real_cost(slots, plan.power_by_slot))
        assert plan.cost == pytest.approx(costs[-1], abs=0.12)  # and it says what it costs
    assert max(abs(a - b) for a, b in zip(costs, costs[1:])) < 0.10, costs
    assert max(costs) < 1.0


def test_the_cost_per_slot_adds_up_to_the_cost_of_the_plan():
    late = [Slot(k * Q, (k + 1) * Q, 0.20 + 0.01 * (k % 7), 0.05, solar_w=6000.0 if k % 5 == 0 else 1500.0) for k in range(24)]
    for slots, req in (
        (_day(9000.0), EVPlanRequest(8.0, 24 * H, 4140, 11040)),  # all on the sun
        (_day(4000.0), EVPlanRequest(30.0, 24 * H, 4140, 11040)),  # partly on the sun, the rest at night
        (_day(0.0), EVPlanRequest(5.3, 24 * H, 4140, 11040, volts=230, phases=3, start_delay_s=60)),  # less in the dearest slot
        (late, EVPlanRequest(20.0, 5 * Q + 300, 1380, 7360, volts=230)),  # short: it charges on after the departure
        (late, EVPlanRequest(0.0, None, 1380, 7360)),
    ):
        plan = plan_ev(slots, req, 17250)
        assert len(plan.cost_by_slot) == len(slots)
        assert sum(plan.cost_by_slot) == pytest.approx(plan.cost, abs=1e-9)
        assert all(c == 0 for c, p in zip(plan.cost_by_slot, plan.power_by_slot) if p <= 0)
    sunny = plan_ev(_day(9000.0), EVPlanRequest(8.0, 24 * H, 4140, 11040), 17250)
    assert sunny.cost_by_slot[48] == pytest.approx(sunny.power_by_slot[48] * Q / 3_600_000 * 0.05)  # what selling it brings


def test_a_little_sun_against_the_exact_plan():
    """Against every combination of powers, over random small days."""
    levels = (0.0, 4140.0, 6900.0, 11040.0)
    for seed in range(40):
        r = random.Random(seed)
        slots = [Slot(k * H, (k + 1) * H, r.uniform(0.15, 0.35), 0.05, solar_w=r.choice((0, 2000, 3900, 6000)))
                 for k in range(5)]
        plan = plan_ev(slots, EVPlanRequest(8.28, 5 * H, 4140, 11040), 17250)
        got = _real_cost(slots, plan.power_by_slot)
        kwh = sum(plan.power_by_slot) / 1000
        best = min(_real_cost(slots, list(c)) for c in itertools.product(levels, repeat=5) if sum(c) / 1000 >= 8.27)
        assert kwh >= 8.27 and got <= best + 0.35, (seed, got, best)


def test_no_more_than_asked_when_the_last_bit_is_small():
    """The least power gives more than the bit left: the other hours give that much less."""
    slots = _day(3000)
    plan = plan_ev(slots, EVPlanRequest(6.0, 24 * H, 1400, 3700), 17250)
    assert sum(plan.power_by_slot) * 0.25 / 1000 == pytest.approx(6.0) and plan.shortfall_kwh == 0
    assert all(w == 0 or w >= 1400 for w in plan.power_by_slot)


def test_a_price_limit_still_counts_for_the_part_from_the_grid():
    slots = _day(3000)
    plan = plan_ev(slots, EVPlanRequest(8.0, 24 * H, 4140, 11040, price_cap=0.25), 17250)
    assert not any(plan.power_by_slot[48:56]) and any(plan.power_by_slot[88:])


def _tracker() -> JobTracker:
    return JobTracker(TrackerConfig(start_window_s=600))


@pytest.mark.parametrize("away_min", [5, 15, 60])
def test_a_missed_start_is_planned_again(away_min: int):
    tr, job = _tracker(), Job("j", 0, 9 * H, 2 * H, 1.5, planned_start=60)
    now = 60 + away_min * 60
    command = tr.step(job, TrackerInputs(now, ready=True, running=False))
    if away_min * 60 > 600:
        assert command is None and job.status == JOB_WAITING and job.planned_start is None
        job.planned_start = now + 30  # the new plan
        command = tr.step(job, TrackerInputs(now + 31, ready=True, running=False))
    assert command == "start"
    tr.mark_sent(job, now + 31)
    assert job.status == JOB_STARTING


def test_not_ready_until_after_the_latest_start_still_expires():
    tr, job = _tracker(), Job("j", 0, 3 * H, 2 * H, 1.5, planned_start=0)
    for t in range(0, int(H) + 120, 60):
        tr.step(job, TrackerInputs(t, ready=False, running=False))
        if job.planned_start is None and job.status == JOB_WAITING:
            job.planned_start = t
    assert job.status == JOB_EXPIRED


def test_the_latest_start_can_really_be_made():
    """Falling prices: the latest start is the cheapest. The control looks once a second: it must not be too late."""
    slots = [Slot(k * Q, (k + 1) * Q, 0.40 - 0.01 * k, 0.05) for k in range(16)]
    best, _first = best_start(slots, RunProfile(H, 1.0), 0.0, 4 * H, 9000)
    assert best is not None and best.start == 3 * H
    tr, job = _tracker(), Job("j", 0, 4 * H, H, 1.0, planned_start=best.start)
    assert tr.step(job, TrackerInputs(math.floor(best.start) + 0.9, ready=True, running=False)) == "start"
