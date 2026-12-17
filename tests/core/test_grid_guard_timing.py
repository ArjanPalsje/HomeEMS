"""GridGuard in real time (review point 22): the help grows with elapsed time, not per call, and help that is on
its way but not yet seen on the meter does not stack."""

from core.grid_guard import GridGuard

V = 230.0


def _constant_reading(hz: float, seconds: float = 4.0) -> float:
    """The same 29 A reading against a 25 A limit (the meter does not show the help yet) for ``seconds``."""
    g = GridGuard(25.0)
    n = int(round(seconds * hz))
    for i in range(n + 1):
        g.step(i / hz, 29.0, False, 3000.0)
    return g.help_w


def test_same_help_after_the_same_time_at_any_rate():
    """It was 1380 W at 0.5 Hz, 2760 W at 1 Hz and the 3000 W cap at 5 Hz."""
    helps = [_constant_reading(hz) for hz in (0.5, 1.0, 5.0, 10.0)]
    assert max(helps) - min(helps) < 1.0, helps
    # and no more than the excess (29 A against an aim of 24 A: 5 A = 1150 W): unanswered help does not stack
    assert all(h <= 5 * V + 1e-6 for h in helps)
    assert helps[0] > 0.9 * 5 * V


def test_repeated_samples_do_not_stack():
    g = GridGuard(25.0)
    g.step(0.0, 29.0, False, 3000.0)
    for _ in range(50):
        g.step(1.0, 29.0, False, 3000.0)  # the same moment over and over
    once = GridGuard(25.0)
    once.step(0.0, 29.0, False, 3000.0)
    once.step(1.0, 29.0, False, 3000.0)
    assert abs(g.help_w - once.help_w) < 1e-9


def _delayed(delay_s: float, hz: float = 1.0, seconds: float = 60.0, house_a: float = 29.0):
    """The battery carries out the help ``delay_s`` later; the meter then shows it."""
    g = GridGuard(25.0)
    asked: list[tuple[float, float]] = [(-1e9, 0.0)]
    trace = []
    for i in range(int(seconds * hz)):
        t = i / hz
        given = next(w for ts, w in reversed(asked) if ts <= t - delay_s)
        phase = max(0.0, house_a - given / V)
        g.step(t, phase, False, 3000.0)
        asked.append((t, g.help_w))
        trace.append((t, phase, g.help_w))
    return g, trace


def test_device_delay_does_not_stack_unconfirmed_help():
    for delay in (5.0, 8.0, 10.0):
        for hz in (1.0, 5.0):
            g, trace = _delayed(delay, hz)
            # never more than the excess (plus rounding), never near the 3000 W the old guard ran up to
            assert max(h for _t, _p, h in trace) < 5 * V * 1.05, (delay, hz)
            phase = trace[-1][1]
            assert 23.0 <= phase <= 25.0, (delay, hz, phase)


def test_release_with_delay_does_not_overshoot():
    """Giving back while the meter lags: what goes back but does not show yet counts, so the phase does not end up
    over the limit again."""
    g = GridGuard(25.0)
    asked: list[tuple[float, float]] = [(-1e9, 0.0)]
    worst = 0.0
    for i in range(400):
        t = float(i)
        house = 29.0 if t < 60 else 26.0  # part of the load goes away
        given = next(w for ts, w in reversed(asked) if ts <= t - 8.0)
        phase = max(0.0, house - given / V)
        g.step(t, phase, False, 3000.0)
        asked.append((t, g.help_w))
        if t > 80:
            worst = max(worst, phase)
    assert worst <= 25.0 + 0.5, worst


def test_reset_forgets_help_and_pending():
    g = GridGuard(25.0)
    for t in range(5):
        g.step(float(t), 29.0, False, 3000.0)
    assert g.active and g.pending_w > 0
    g.reset()
    assert not g.active and g.pending_w == 0 and g.last_t is None and g.over_since is None
    assert g.step(100.0, 29.0, False, 3000.0) == 0.0  # no time base yet: nothing added for the gap
