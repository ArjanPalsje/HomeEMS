"""Charging a nearly empty battery between peaks, so that it can help the grid connection with the next one.

The grid connection guard (``grid_guard``) discharges the battery while its phase carries too much. Cooking or washing
gives such peaks again and again; once the battery is empty the later ones are not covered. After a peak, with less
left than ``low_pct``, the battery charges from the grid in the quiet moments in between, with the room there is on
the connection, up to ``target_pct``. What it takes goes up gradually and comes down at once.

Both percentages count from the lowest state of charge set for the battery. ``now`` is a monotonic clock (s).
"""

from __future__ import annotations

from dataclasses import dataclass

PEAK_KEEP_S = 3600.0  # a peak this long ago still asks for it (once started, it goes on to the target)
CALM_S = 10.0  # the phase must have been quiet this long
RAISE_W_PER_S = 150.0
MIN_W = 300.0  # less room than this: not worth it
ANSWER_S = 12.0  # charging that was cut still shows on the meter for at most this long
MAX_DT_S = 5.0


@dataclass(slots=True, kw_only=True)
class _Charging:
    """Charging that may be cut: what still shows on the meter afterwards."""

    power_w: float = 0.0
    cut_t: float | None = None  # when the charging was last lowered
    last_t: float | None = None

    def _set(self, now: float, power_w: float) -> None:
        if power_w < self.power_w - 50:
            self.cut_t = now
        self.power_w = power_w

    def leaving_w(self, now: float, measured_w: float, setpoint_w: float) -> float:
        """Charging that was cut and still shows on the meter: it goes by itself, the guard need not answer it too."""
        if self.cut_t is None or now - self.cut_t > ANSWER_S:
            return 0.0
        return max(0.0, measured_w - max(0.0, setpoint_w))


@dataclass(slots=True)
class GuardRefill(_Charging):
    low_pct: float
    target_pct: float
    margin_w: float = 460.0  # stays this far below what the connection has left
    filling: bool = False
    peak_t: float | None = None
    calm_t: float | None = None

    def peak(self, now: float) -> None:
        """The battery's phase carries too much now (whether the battery can help or is empty)."""
        self.peak_t = now
        self.calm_t = None

    def step(self, now: float, left_pct: float, room_w: float, max_w: float) -> float | None:
        """What to charge with now (W); None: nothing to do. ``left_pct``: above the lowest state of charge;
        ``room_w``: what the connection has left for the battery, what it charges with now counted in."""
        dt = 0.0 if self.last_t is None else min(MAX_DT_S, max(0.0, now - self.last_t))
        self.last_t = now
        if left_pct >= max(self.target_pct, self.low_pct + 1):
            self.filling = False
        elif left_pct <= self.low_pct and self.peak_t is not None and now - self.peak_t < PEAK_KEEP_S:
            self.filling = True
        if not self.filling:
            self.power_w = 0.0
            self.calm_t = None
            return None
        room = min(max_w, room_w - self.margin_w)
        if room < MIN_W:
            self.calm_t = None
            self._set(now, 0.0)
            return 0.0
        if self.calm_t is None:
            self.calm_t = now  # it just began, or a peak a moment ago
            self._set(now, 0.0)
        if now - self.calm_t >= CALM_S or room < self.power_w:
            self._set(now, min(room, self.power_w + RAISE_W_PER_S * dt))
        return self.power_w


@dataclass(slots=True)
class ChargePause(_Charging):
    """Charging from the grid (by the plan or by hand) after the battery had to help the connection: only when it
    has been calm for a moment, and then built up. Without it a cooking plate that goes on and off turns the battery
    round at every pulse, also because what it gives itself looks like room to charge."""

    peak_t: float | None = None  # the last moment it helped; None: charging as asked

    def peak(self, now: float) -> None:
        self.peak_t = now

    def step(self, now: float, asked_w: float) -> float:
        """What to charge with now (W) of ``asked_w``."""
        dt = 0.0 if self.last_t is None else min(MAX_DT_S, max(0.0, now - self.last_t))
        self.last_t = now
        power = asked_w
        if self.peak_t is not None:
            power = 0.0 if now - self.peak_t < CALM_S else min(asked_w, self.power_w + RAISE_W_PER_S * dt)
            if now - self.peak_t >= CALM_S and power >= asked_w > 0:
                self.peak_t = None  # up to what is asked again
        self._set(now, power)
        return power

    def idle(self, now: float) -> None:
        """Not charging from the grid now."""
        self.power_w, self.last_t = 0.0, now
