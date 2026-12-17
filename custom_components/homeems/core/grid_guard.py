"""Grid connection guard: the battery keeps the current on its phase below a limit.

When the house takes more than the connection allows, the EV charger is turned down first (it reacts at the
connection limit itself). Only when the current on the battery's phase still goes above the guard limit (for
example 27 A on a 1x25 A connection), and no charger on that phase can still go lower, does the battery discharge
extra, also when that does not pay or the plan keeps the energy for later.

The extra discharge (``help_w``) grows while the phase is above the limit and shrinks slowly once it is clearly
below again; in between it holds, so it does not swing. It is measured on the grid meter, which already includes
what the battery gives, so it settles by itself.

Time: ``now`` is a monotonic clock (s). The help grows and shrinks with the real time since the previous step, not
per call: ``gain`` is the share of the excess added per second (at one step per second exactly as before), and the
same load gives the same help after the same time at any step rate. Help that was asked for but has not shown on
the meter yet (``pending_w``; a battery answers seconds later) counts as given: a repeated reading or a slow device
does not stack more help on top. It counts as given until the meter shows it or ``confirm_s`` passes after the
last request. The same
holds for help given back (``pending_release_w``). :meth:`reset` forgets all of it (after a measurement failure).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

MAX_DT_S = 5.0  # a longer gap between steps counts as this long


@dataclass(slots=True)
class GridGuard:
    limit_a: float  # most current allowed on the battery's phase
    voltage: float = 230.0
    gain: float = 0.6  # share of the (not yet answered) excess added per second while above the limit
    aim_below_a: float = 1.0  # while helping, aim this far below the limit
    release_band_a: float = 2.5  # give the help back only below limit - this
    release_gain: float = 0.1
    release_min_w: float = 50.0  # per second
    release_max_w: float = 150.0  # per second: the help goes back gradually (a load that returns does not trip it)
    charger_grace_s: float = 15.0  # a charger on the phase that can still go lower gets this long first
    emergency_a: float = 3.0  # this far above the limit the battery does not wait for the charger
    confirm_s: float = 12.0  # help the meter has not shown this long after the last request no longer counts
    help_w: float = 0.0
    over_since: float | None = None
    release_w: float = 0.0  # how much of the help went back in the last step (0: not giving back)
    pending_w: float = 0.0  # help asked for that the meter does not show yet
    pending_release_w: float = 0.0  # help given back that the meter does not show yet
    pending_since: float | None = None
    last_t: float | None = None
    last_a: float | None = None

    @property
    def active(self) -> bool:
        return self.help_w > 0.5

    def step(self, now: float, phase_a: float, charger_can_reduce: bool, max_help_w: float) -> float:
        """The extra discharge (W) for this step. ``now``: monotonic time (s); ``phase_a``: current drawn from the
        grid on the battery's phase (0 when exporting); ``charger_can_reduce``: a charger on this phase is still
        above its minimum or still reacting; ``max_help_w``: the most the battery can give extra."""
        dt = 0.0 if self.last_t is None else min(MAX_DT_S, max(0.0, now - self.last_t))
        self.last_t = now if self.last_t is None else max(self.last_t, now)
        self._observe(now, phase_a)
        over = phase_a - self.limit_a
        self.release_w = 0.0
        if over > -0.5:
            self.pending_release_w = 0.0  # what still had to go back no longer matters
            if self.over_since is None:
                self.over_since = now
            # the charger goes first: wait for it, unless far above the limit or already helping
            waiting = (not self.active and charger_can_reduce and over < self.emergency_a
                       and now - self.over_since < self.charger_grace_s)
            if not waiting and (over > 0 or self.active):
                excess_w = (phase_a - (self.limit_a - self.aim_below_a)) * self.voltage
                need_w = excess_w - self.pending_w  # what is on its way already will lower the phase
                if need_w > 0 and dt > 0:
                    add = need_w * (1.0 - math.exp(-self._rate() * dt))
                    self.help_w += add
                    self.pending_w += add
                    if self.pending_since is None or add >= 10.0:
                        self.pending_since = now  # counted from the last real request
        elif phase_a < self.limit_a - self.release_band_a:
            self.over_since = None
            self.pending_w = 0.0
            if self.help_w > 0 and dt > 0:
                # what goes back that the meter does not show yet still raises the phase: count it
                expect_a = phase_a + self.pending_release_w / self.voltage
                if expect_a < self.limit_a - self.release_band_a:
                    gap_w = (self.limit_a - self.aim_below_a - expect_a) * self.voltage
                    rate = min(self.release_max_w, max(self.release_min_w, gap_w * self.release_gain))
                    self.release_w = min(self.help_w, rate * dt)
                    self.help_w -= self.release_w
                    self.pending_release_w += self.release_w
                    if self.pending_since is None:
                        self.pending_since = now
        was = self.help_w
        self.help_w = min(max(0.0, self.help_w), max(0.0, max_help_w))
        if self.help_w < was:  # capped: what was cut is not on its way
            self.pending_w = max(0.0, self.pending_w - (was - self.help_w))
        if self.help_w <= 0.5:
            self.pending_w = self.pending_release_w = 0.0
        if self.pending_w <= 0 and self.pending_release_w <= 0:
            self.pending_since = None
        return self.help_w

    def _rate(self) -> float:
        """Per second, as a rate: ``gain`` of the excess in one second."""
        return -math.log(1.0 - min(0.99, max(0.0, self.gain)))

    def _observe(self, now: float, phase_a: float) -> None:
        """Count what the meter shows of the pending help (a drop of the phase current) or give-back (a rise)."""
        if self.last_a is not None:
            moved_w = (phase_a - self.last_a) * self.voltage
            if moved_w < 0:
                self.pending_w = max(0.0, self.pending_w + moved_w)
            elif moved_w > 0:
                self.pending_release_w = max(0.0, self.pending_release_w - moved_w)
        self.last_a = phase_a
        if self.pending_since is not None and now - self.pending_since >= self.confirm_s:
            # not shown in time (the device did less, or the load changed): no longer counted as on its way
            self.pending_w = self.pending_release_w = 0.0
            self.pending_since = None

    def reset(self) -> None:
        """Forget everything: no help, nothing pending, no time base (after a measurement failure or when the
        battery is off). The next step starts from scratch."""
        self.help_w = 0.0
        self.over_since = None
        self.release_w = 0.0
        self.pending_w = self.pending_release_w = 0.0
        self.pending_since = None
        self.last_t = self.last_a = None
