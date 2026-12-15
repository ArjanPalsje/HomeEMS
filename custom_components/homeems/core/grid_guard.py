"""Grid connection guard: the battery keeps the current on its phase below a limit.

When the house takes more than the connection allows, the EV charger is turned down first (it reacts at the
connection limit itself). Only when the current on the battery's phase still goes above the guard limit (for
example 27 A on a 1x25 A connection), and no charger on that phase can still go lower, does the battery discharge
extra, also when that does not pay or the plan keeps the energy for later.

The extra discharge (``help_w``) grows while the phase is above the limit and shrinks slowly once it is clearly
below again; in between it holds, so it does not swing. It is measured on the grid meter, which already includes
what the battery gives, so it settles by itself.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class GridGuard:
    limit_a: float  # most current allowed on the battery's phase
    voltage: float = 230.0
    gain: float = 0.6  # share of the excess (W) added per step while above the limit
    aim_below_a: float = 1.0  # while helping, aim this far below the limit
    release_band_a: float = 2.5  # give the help back only below limit - this
    release_gain: float = 0.1
    release_min_w: float = 50.0
    release_max_w: float = 150.0  # per step: the help goes back gradually (a load that returns does not trip it)
    charger_grace_s: float = 15.0  # a charger on the phase that can still go lower gets this long first
    emergency_a: float = 3.0  # this far above the limit the battery does not wait for the charger
    help_w: float = 0.0
    over_since: float | None = None
    release_w: float = 0.0  # how much of the help went back in the last step (0: not giving back)

    @property
    def active(self) -> bool:
        return self.help_w > 0.5

    def step(self, now: float, phase_a: float, charger_can_reduce: bool, max_help_w: float) -> float:
        """The extra discharge (W) for this step. ``phase_a``: current drawn from the grid on the battery's phase
        (0 when exporting); ``charger_can_reduce``: a charger on this phase is still above its minimum or still
        reacting; ``max_help_w``: the most the battery can give extra."""
        over = phase_a - self.limit_a
        self.release_w = 0.0
        if over > -0.5:
            if self.over_since is None:
                self.over_since = now
            # the charger goes first: wait for it, unless far above the limit or already helping
            waiting = (not self.active and charger_can_reduce and over < self.emergency_a
                       and now - self.over_since < self.charger_grace_s)
            if not waiting and (over > 0 or self.active):
                excess_w = (phase_a - (self.limit_a - self.aim_below_a)) * self.voltage
                self.help_w += max(0.0, excess_w) * self.gain
        elif phase_a < self.limit_a - self.release_band_a:
            self.over_since = None
            if self.help_w > 0:
                gap_w = (self.limit_a - self.aim_below_a - phase_a) * self.voltage
                self.release_w = min(self.release_max_w, max(self.release_min_w, gap_w * self.release_gain))
                self.help_w -= self.release_w
        self.help_w = min(max(0.0, self.help_w), max(0.0, max_help_w))
        return self.help_w

    def reset(self) -> None:
        self.help_w = 0.0
        self.over_since = None
