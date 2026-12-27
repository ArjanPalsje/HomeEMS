"""Measurement handling: time-stamped buffers, lag alignment and meter fusion.

Meters report with different delays. A P1 meter may lag a second or more,
a CT clamp or a charger may lag less or more. Comparing them as they arrive
creates false load steps and makes controllers oscillate. Three tools here:

* :class:`SignalBuffer` keeps recent samples and answers "what did this
  meter say about moment *t*", correcting for its configured delay.
* :class:`FusedChannel` combines an accurate (calibrated, slow) meter with a
  fast meter on the same circuit: the fast meter shows changes quickly, the
  accurate meter defines the level. The estimate is
  ``accurate + (fast_now - fast_at_the_moment_the_accurate_value_describes)``,
  so steady-state accuracy is that of the accurate meter while steps appear
  with the speed of the fast one.
* :class:`PeakHold` remembers the highest value over a window, used to stop
  a charger from following a load that switches on and off (induction hob).
"""

from __future__ import annotations

from bisect import bisect_right
from collections import deque
from dataclasses import dataclass, field


@dataclass(slots=True)
class Sample:
    t: float  # moment the value was received (epoch s)
    value: float


CLOCK_BACK_S = 60.0  # a time this much before the last one: not out of order, but a system clock that was set back


class SignalBuffer:
    """Recent samples of one meter, with a known reporting delay.

    ``delay`` is how far the reported value lags reality in seconds: a value
    received at time *r* describes the physical moment ``r - delay``.
    Values are treated as piecewise constant (a meter that reports on change).
    """

    def __init__(self, delay: float = 0.0, keep: float = 900.0, max_age: float | None = None) -> None:
        self.delay = max(0.0, float(delay))
        self.keep = keep
        self.max_age = max_age
        self._t: deque[float] = deque()
        self._v: deque[float] = deque()
        self.down = False  # the meter itself says unavailable/unknown: its last value no longer holds

    def add(self, t: float, value: float | None) -> None:
        if value is None:
            return
        self.down = False
        if self._t and t < self._t[-1]:
            if self._t[-1] - t < CLOCK_BACK_S:
                return  # out of order: ignore
            self._t.clear()  # the system clock went back: what was kept has times that are still to come
            self._v.clear()
        self._t.append(t)
        self._v.append(float(value))
        cutoff = t - self.keep
        while len(self._t) > 2 and self._t[1] < cutoff:
            self._t.popleft()
            self._v.popleft()

    @property
    def empty(self) -> bool:
        return not self._t

    def last(self) -> Sample | None:
        if not self._t:
            return None
        return Sample(self._t[-1], self._v[-1])

    def samples(self, a: float, b: float) -> list[tuple[float, float]]:
        """The samples from receive time ``a`` to ``b``: the value going on at ``a`` (at ``a``), then the ones after."""
        if not self._t:
            return []
        i = bisect_right(self._t, a) - 1
        out = [(a, self._v[i])] if i >= 0 else []
        for k in range(max(0, i + 1), len(self._t)):
            if self._t[k] > b:
                break
            out.append((self._t[k], self._v[k]))
        return out

    def age(self, now: float) -> float | None:
        return None if not self._t else now - self._t[-1]

    def fresh(self, now: float) -> bool:
        if not self._t or self.down:
            return False
        return self.max_age is None or -CLOCK_BACK_S < now - self._t[-1] <= self.max_age

    def received_at(self, t: float) -> float | None:
        """Value as known at receive time ``t``."""
        if not self._t:
            return None
        i = bisect_right(self._t, t) - 1
        if i < 0:
            return None
        return self._v[i]

    def received_time(self, t: float) -> float | None:
        """Receive time of the value known at receive time ``t``."""
        i = bisect_right(self._t, t) - 1
        return self._t[i] if i >= 0 else None

    def at(self, moment: float) -> float | None:
        """Value describing physical ``moment`` (delay-corrected)."""
        return self.received_at(moment + self.delay)

    def mean(self, start: float, end: float) -> float | None:
        """Time-weighted mean over receive times [start, end]."""
        if not self._t or end <= start:
            return self.received_at(end)
        total = 0.0
        covered = 0.0
        times = list(self._t)
        values = list(self._v)
        i = max(0, bisect_right(times, start) - 1)
        while i < len(times):
            t0 = max(start, times[i])
            t1 = min(end, times[i + 1] if i + 1 < len(times) else end)
            if t1 > t0 and times[i] <= end:
                total += values[i] * (t1 - t0)
                covered += t1 - t0
            if i + 1 < len(times) and times[i + 1] > end:
                break
            i += 1
        return total / covered if covered > 0 else self.received_at(end)

    def max(self, start: float, end: float) -> float | None:
        """Highest value active at any receive time in [start, end]."""
        best = self.received_at(start)
        for t, v in zip(self._t, self._v):
            if t > end:
                break
            if t >= start:
                best = v if best is None else max(best, v)
        return best


class FusedChannel:
    """Accurate + optional fast meter on the same circuit.

    ``value(now)`` is the best estimate of the current power on the circuit.
    Without a fast meter it is simply the latest accurate value.
    """

    # how long an accurate reading may serve as the level the fast meter's changes are added to; older, the fast
    # meter alone carries the circuit (its own level, uncalibrated) rather than a stale level plus a lost change
    CAL_MAX_AGE = 300.0

    def __init__(self, accurate: SignalBuffer, fast: SignalBuffer | None = None, step_threshold: float = 0.0,
                 cal_max_age: float | None = None) -> None:
        self.accurate = accurate
        self.fast = fast
        self.step_threshold = step_threshold
        self.cal_max_age = self.CAL_MAX_AGE if cal_max_age is None else cal_max_age
        # the lowest and highest power the device on this circuit can have (W); None: not known
        self.limits: tuple[float | None, float | None] = (None, None)

    def fresh(self, now: float) -> bool:
        # the fast meter carries the circuit for a while when the accurate one is quiet (not when it is down)
        if self.accurate.fresh(now):
            return True
        return (self.fast is not None and not self.accurate.down and self.accurate_value() is not None
                and self.fast.fresh(now))

    def _calibrated(self, now: float) -> bool:
        """The accurate reading is recent enough, and the fast meter still knows what it read at that moment."""
        last = self.accurate.last()
        if last is None or self.accurate.down or now - last.t > self.cal_max_age:
            return False
        return self.fast is None or self.fast.at(last.t - self.accurate.delay) is not None

    def quality(self, now: float) -> str:
        """How the value is made: "fused" (accurate level + fast change), "accurate" (the accurate meter alone,
        fresh), "fast" (the fast meter alone: no usable calibration), or "none" (nothing fresh to go by)."""
        fast_ok = self.fast is not None and self.fast.fresh(now)
        if fast_ok:
            return "fused" if self._calibrated(now) else "fast"
        return "accurate" if self.accurate.fresh(now) else "none"

    def accurate_value(self) -> float | None:
        last = self.accurate.last()
        return None if last is None else last.value

    def change_since_accurate(self, now: float) -> float:
        """How much the fast meter moved since the moment the accurate value describes."""
        if self.fast is None or not self.fast.fresh(now):
            return 0.0
        last = self.accurate.last()
        if last is None:
            return 0.0
        moment = last.t - self.accurate.delay
        if now - last.t > self.cal_max_age:
            return 0.0
        then = self.fast.at(moment)
        current = self.fast.at(now - self.fast.delay)
        if then is None or current is None:
            return 0.0
        delta = current - then
        return 0.0 if abs(delta) < self.step_threshold else delta

    def shown(self, now: float, meter: str) -> float | None:
        """The value of one meter for display: "accurate", "fast" (the accurate one when there is no fresh fast
        reading), or "combined" (:meth:`value`)."""
        if meter == "accurate":
            return self.accurate_value()
        if meter == "fast" and self.fast is not None and self.fast.fresh(now):
            last = self.fast.last()
            if last is not None:
                return last.value
        return self.value(now)

    def value(self, now: float) -> float | None:
        base = self.accurate_value()
        fast_ok = self.fast is not None and self.fast.fresh(now)
        if base is None or (fast_ok and not self._calibrated(now)):
            # no level to add the change to (none yet, too old, or the fast meter's reading of that moment is gone):
            # the fast meter's own value, not a stale level that misses everything since
            if fast_ok and self.fast is not None:
                last = self.fast.last()
                return None if last is None else last.value
            return base
        return self._possible(base + self.change_since_accurate(now), base)

    def _possible(self, value: float, base: float) -> float:
        """Within what the device can do. A power that swings while the two meters are out of step adds a whole swing
        twice: 3500 W out plus a change of 7000 W is no 10500 W. What a meter itself reads always holds."""
        lo, hi = self.limits
        last = self.fast.last() if self.fast is not None else None
        read = (base,) if last is None else (base, last.value)
        if hi is not None:
            value = min(value, max(hi, *read))
        if lo is not None:
            value = max(value, min(lo, *read))
        return value


@dataclass
class PeakHold:
    """Highest value that was active during the last ``window`` seconds.

    Values are piecewise constant: a value stays active until the next one.
    """

    window: float
    _items: deque[tuple[float, float]] = field(default_factory=deque)

    def add(self, t: float, value: float) -> None:
        self._items.append((t, value))
        # drop samples that ended before the window (the next one started earlier)
        while len(self._items) > 1 and self._items[1][0] <= t - self.window:
            self._items.popleft()

    def value(self, now: float) -> float | None:
        while len(self._items) > 1 and self._items[1][0] <= now - self.window:
            self._items.popleft()
        if not self._items:
            return None
        return max(v for _, v in self._items)

    def shift(self, by: float) -> None:
        self._items = deque((t + by, v) for t, v in self._items)

    def reset(self) -> None:
        self._items.clear()


def aligned(buffers: dict[str, SignalBuffer], now: float) -> tuple[float, dict[str, float | None]]:
    """Read several meters at the same physical moment.

    The moment is ``now - max(delay)``: the most recent moment every meter
    has already reported on. Returns that moment and the values.
    """
    if not buffers:
        return now, {}
    moment = now - max(b.delay for b in buffers.values())
    return moment, {name: b.at(moment) for name, b in buffers.items()}
