"""Charging a nearly empty battery between peaks (simulated: a cook with peaks above what the connection takes)."""

from collections import deque

from core.grid_guard import GridGuard
from core.guard_refill import GuardRefill

V = 230.0
FUSE_W = 25 * V
MAX_W = 3500.0


def _cook(t: float) -> float:
    """An hour of cooking: every 5 minutes 2 minutes at 8 kW (above 5.75 kW), 1.8 kW in between."""
    return 8000.0 if t % 300 < 120 else 1800.0


def _simulate(refill: GuardRefill | None, soc: float = 4.0, cap_kwh: float = 7.0, lag_s: int = 5, load=_cook, seconds: int = 3600):
    """The control as in the runtime, a battery that answers ``lag_s`` later. -> (unprotected kWh above the limit in the
    peaks, lowest soc, soc at the end, seconds the charging itself overloaded the connection after a change)."""
    g = GridGuard(27.0)
    way = deque([0.0] * lag_s)
    over_kwh, own_over, low = 0.0, 0, soc
    for t in range(seconds):
        bat = way.popleft()
        bat = max(bat, 0.0) if soc <= 0 else bat
        soc += bat / 1000 / 3600 / cap_kwh * 100
        low = min(low, soc)
        grid = load(t) + bat
        if grid > g.limit_a * V:
            over_kwh += (grid - g.limit_a * V) / 3.6e6
            own_over += bat > 0
        sp = 0.0
        power = refill.step(t, soc, FUSE_W - V - grid + max(0.0, bat), MAX_W) if refill else None
        phase = grid / V
        if power is not None:
            sp = power
            phase -= refill.leaving_w(t, bat, sp) / V
        if refill and (phase > g.limit_a or g.active):
            refill.peak(t)
        help_w = g.step(t, phase, False, max(0.0, sp) + (MAX_W if soc > 0 else 0.0))
        way.append(max(-MAX_W, sp - help_w))
    return over_kwh, low, soc, own_over


def test_the_later_peaks_are_covered_too():
    without, _, end0, _ = _simulate(None)
    with_it, _, end1, own = _simulate(GuardRefill(5.0, 15.0))
    assert end0 <= 0.5  # empty halfway: nothing left for the rest
    assert end1 > 3
    assert with_it < 0.35 * without
    assert own <= 12 * 8  # at most the battery's reaction at the start of each peak


def test_only_after_a_peak_and_only_when_nearly_empty():
    r = GuardRefill(5.0, 15.0)
    assert r.step(0, 3.0, 5000, MAX_W) is None  # no peak seen: an empty battery is left to the plan
    r.peak(1)
    assert r.step(2, 40.0, 5000, MAX_W) is None  # enough left
    assert r.step(3, 5.0, 5000, MAX_W) == 0.0  # nearly empty: it waits for a calm moment first
    r2 = GuardRefill(5.0, 15.0)
    r2.peak(0)
    assert r2.step(3700, 3.0, 5000, MAX_W) is None  # the peak is long ago


def test_goes_up_slowly_down_at_once_and_stops_at_the_target():
    r = GuardRefill(5.0, 15.0, margin_w=400)
    r.peak(0)
    got = [r.step(t, 4.0, 3000, MAX_W) for t in range(1, 60)]
    assert got[5] == 0 and max(b - a for a, b in zip(got, got[1:])) <= 150 and got[-1] == 2600
    assert r.step(60, 4.0, 1500, MAX_W) == 1100  # less room: at once
    assert r.leaving_w(61, 2600, 1100) == 1500 and r.leaving_w(90, 2600, 1100) == 0
    assert r.step(61, 4.0, 500, MAX_W) == 0
    assert r.step(80, 14.0, 3000, MAX_W) is not None  # it goes on past the start level
    assert r.step(81, 15.0, 3000, MAX_W) is None and r.power_w == 0


def test_never_more_than_the_room():
    r = GuardRefill(5.0, 15.0, margin_w=400)
    r.peak(0)
    for t in range(1, 200):
        room = 3000 if (t // 7) % 2 else 900
        assert r.step(t, 4.0, room, MAX_W) <= max(0, room - 400)
