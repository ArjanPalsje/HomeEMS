"""One or three phases: which a charger should use now, and the switch between them.

On three phases a car takes at least three times the minimum current (about 4.1 kW at 6 A), on one phase a third of
that but at most a third of the power. So little sun charges on one phase, much sun or a full power on three. A switch
is made only while the charger is paused and the car takes no power, and not often: relays and cars wear from it.
"""

from __future__ import annotations

from dataclasses import dataclass

SUN_WAIT_S = 120.0  # the sun must be over (or under) the edge this long
IDLE_GAP_S = 120.0  # between two switches while the car does not charge
PAUSE_S = 5.0  # paused, and no power, this long before the phases are switched
PAUSE_MAX_S = 90.0  # it still takes power: given up
SETTLE_S = 10.0  # after the switch, before it may charge again
CONFIRM_S = 60.0  # the charger must show the new phases within this time

FULL = "full"  # as much as it can
POWER = "power"  # a planned power
SUN = "sun"  # what the sun gives
KEEP = "keep"


@dataclass
class PhaseSwitcher:
    many: int  # the phases of the charger (2 or 3)
    interval_s: float = 600.0  # at least this long between two switches while the car charges
    sun_wait_s: float = SUN_WAIT_S
    active: int = 0  # the phases in use now
    target: int | None = None  # a switch is going on
    since: float = 0.0  # when this step of the switch began
    sent_t: float | None = None  # when the switch was written
    last_t: float = -1e9  # when the phases were last switched (or failed to)
    fault: str | None = None
    _edge_t: float | None = None  # since when the sun asks for the other one

    def __post_init__(self) -> None:
        self.active = self.active or self.many

    def wanted(self, now: float, kind: str, watts: float, min_a: float, max_a: float, volts: float) -> int:
        """The phases this power asks for (the present ones when both will do)."""
        low, high = min_a * volts * self.many, max_a * volts
        if kind == KEEP:
            self._edge_t = None
            return self.active
        if kind == FULL:
            self._edge_t = None
            return self.many
        if self.active == 1:
            # planned: more than one phase gives; the sun: enough for all phases, with a little to spare
            other = watts > high + 1 if kind == POWER else watts >= max(low * 1.05, high)
        else:
            other = watts < low * 0.97
            if kind == SUN and watts < min_a * volts:
                other = False  # not enough for one phase either: nothing to switch for
        if not other:
            self._edge_t = None
            return self.active
        if kind == SUN:
            self._edge_t = self._edge_t if self._edge_t is not None else now
            if now - self._edge_t < self.sun_wait_s:
                return self.active
        return 1 if self.active != 1 else self.many

    def may_start(self, now: float, charging: bool) -> bool:
        return self.target is None and now - self.last_t >= (self.interval_s if charging else min(self.interval_s, IDLE_GAP_S))

    def begin(self, now: float, target: int) -> None:
        self.target, self.since, self.sent_t, self._edge_t, self.fault = target, now, None, None, None

    def step(self, now: float, drawing: bool | None, shown: int | None) -> str:
        """What the switch going on needs now: ``wait``, ``write`` (send the new phases) or ``done``. ``drawing``:
        the car takes power (None: not known); ``shown``: the phases the charger shows (None: it does not tell)."""
        if self.target is None:
            return "done"
        if self.sent_t is None:
            if drawing or (drawing is None and now - self.since < PAUSE_MAX_S / 3):
                if now - self.since > PAUSE_MAX_S:
                    return self._end(now, "phase_no_pause")
                return "wait"
            return "write" if now - self.since >= PAUSE_S else "wait"
        if shown == self.target or (shown is None and now - self.sent_t >= SETTLE_S):
            if now - self.sent_t < SETTLE_S:
                return "wait"
            self.active = self.target
            return self._end(now, None)
        return self._end(now, "phase_not_taken") if now - self.sent_t > CONFIRM_S else "wait"

    def written(self, now: float, ok: bool) -> None:
        if ok:
            self.sent_t = now
        else:
            self._end(now, "phase_write_failed")

    def _end(self, now: float, fault: str | None) -> str:
        self.target, self.sent_t, self.last_t, self.fault = None, None, now, fault
        return "done"
