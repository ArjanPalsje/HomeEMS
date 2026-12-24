"""One phase or three, and the switch between them."""

from __future__ import annotations

from core.phases import FULL, KEEP, POWER, SUN, PhaseSwitcher


def _want(ps, now, kind, w):
    return ps.wanted(now, kind, w, 6, 16, 230)


def test_little_sun_one_phase_much_sun_three() -> None:
    ps = PhaseSwitcher(3)
    assert _want(ps, 0, SUN, 2000) == 3 and _want(ps, 60, SUN, 2000) == 3  # not for a passing cloud
    assert _want(ps, 121, SUN, 2000) == 1
    ps.active = 1
    assert _want(ps, 200, SUN, 3900) == 1 and _want(ps, 400, SUN, 3900) == 1  # one phase can still do most of that
    assert _want(ps, 500, SUN, 5000) == 1 and _want(ps, 621, SUN, 5000) == 3


def test_not_enough_for_one_phase_either() -> None:
    ps = PhaseSwitcher(3)
    assert all(_want(ps, t, SUN, 900) == 3 for t in range(0, 1000, 100))


def test_the_edge_starts_over_when_the_sun_comes_back() -> None:
    ps = PhaseSwitcher(3)
    _want(ps, 0, SUN, 2000)
    _want(ps, 100, SUN, 5000)
    assert _want(ps, 130, SUN, 2000) == 3


def test_planned_and_full_power() -> None:
    ps = PhaseSwitcher(3, active=1)
    assert _want(ps, 0, POWER, 3000) == 1 and _want(ps, 0, POWER, 7000) == 3
    assert _want(ps, 0, FULL, 0) == 3 and _want(ps, 0, KEEP, 9000) == 1
    ps.active = 3
    assert _want(ps, 0, POWER, 2000) == 1 and _want(ps, 0, POWER, 4140) == 3


def test_the_switch_waits_for_no_power() -> None:
    ps = PhaseSwitcher(3)
    ps.begin(0, 1)
    assert ps.step(1, True, 3) == "wait" and ps.step(4, False, 3) == "wait"
    assert ps.step(6, False, 3) == "write"
    ps.written(6, True)
    assert ps.active == 3 and ps.step(8, False, 1) == "wait"  # taken, but settling
    assert ps.step(17, False, 1) == "done" and ps.active == 1 and ps.fault is None
    assert not ps.may_start(100, True) and not ps.may_start(100, False)
    assert ps.may_start(200, False) and not ps.may_start(200, True) and ps.may_start(700, True)


def test_a_switch_that_fails_leaves_it_as_it_was() -> None:
    ps = PhaseSwitcher(3)
    ps.begin(0, 1)
    assert ps.step(89, True, 3) == "wait" and ps.step(91, True, 3) == "done" and ps.fault == "phase_no_pause"
    ps.begin(1000, 1)
    ps.step(1006, False, 3)
    ps.written(1006, True)
    assert ps.step(1060, False, 3) == "wait" and ps.step(1070, False, 3) == "done"
    assert ps.fault == "phase_not_taken" and ps.active == 3 and ps.target is None
