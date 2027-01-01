"""Reaction test: how fast a device follows a step, measured on a fast meter.

The test holds the device at a starting command until the meter is steady, then sends each step in turn. For
every step it waits until the meter is steady again (or a timeout), and reads from the meter's samples:

* dead time: from sending the setpoint until the meter has moved 10 % of the change,
* 90 % time: from sending the setpoint until the meter has moved 90 % of the change.

The clock starts when the setpoint is really sent to the device (:meth:`ResponseTest.sent`), not when the test
moves to the next step: what is measured is the device and the meter, not HomeEMS's own write interval. The fast
meter's own reporting delay is taken off both. Pure logic: the runtime sends the commands, says when, and hands
in the meter's samples.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from statistics import median
from typing import Callable

Samples = Callable[[float, float], list[tuple[float, float]]]

STATE_RUNNING = "running"
STATE_DONE = "done"
STATE_STOPPED = "stopped"
STATE_FAILED = "failed"


class ResponseRefused(Exception):
    """A reaction test cannot start (or a result cannot be applied); ``reason`` says why."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class ResponseTest:
    device: str
    start_command: float
    steps: list[tuple[str, float]]  # (label, command)
    meter_delay: float = 0.0
    min_change: float = 100.0  # W: less than this is no reaction
    settle_s: float = 10.0  # the steady start before the first step
    stable_s: float = 5.0  # the meter steady this long ends a step
    timeout_s: float = 90.0
    state: str = STATE_RUNNING
    reason: str | None = None
    started: float = 0.0
    finished: float | None = None
    i: int = -1  # the step going on; -1: the steady start
    phase_t: float = 0.0
    base: float | None = None
    sent_t: float | None = None  # when this step's setpoint was really sent (None: not yet)
    results: list[dict] = field(default_factory=list)

    @classmethod
    def begin(cls, now: float, device: str, start_command: float, steps: list[tuple[str, float]], **kw) -> ResponseTest:
        return cls(device, start_command, steps, started=now, phase_t=now, **kw)

    @property
    def running(self) -> bool:
        return self.state == STATE_RUNNING

    def command(self) -> float:
        return self.start_command if self.i < 0 else self.steps[self.i][1]

    @property
    def unsent(self) -> bool:
        """This step's setpoint still has to go out (the runtime writes it at once, past any write interval)."""
        return self.running and self.i >= 0 and self.sent_t is None

    def sent(self, now: float) -> None:
        """The runtime sent this step's setpoint to the device at ``now``: the clock of the step starts here."""
        if self.unsent:
            self.sent_t = now

    def label(self) -> str:
        return "start" if self.i < 0 else self.steps[self.i][0]

    def stop(self, now: float, reason: str | None = None, failed: bool = False) -> None:
        if self.running:
            self.state = STATE_FAILED if failed else STATE_STOPPED
            self.reason = reason
            self.finished = now

    def step(self, now: float, samples: Samples) -> None:
        """Advance the test with the meter's samples (``samples(a, b)``: [(t, w)] from a to b)."""
        if not self.running:
            return
        if self.i < 0:
            if now - self.phase_t < self.settle_s:
                return
            window = samples(now - 3.0, now)
            if not window:
                if now - self.phase_t > self.timeout_s:
                    self.stop(now, "no_meter", failed=True)
                return
            self.base = _mean(window, now - 3.0, now)
            self._next(now)
            return
        base = self.base if self.base is not None else 0.0
        seen = samples(self.phase_t, now)
        elapsed = now - self.phase_t
        if elapsed >= self.stable_s + 1.0 and seen:
            window = samples(now - self.stable_s, now)
            values = [w for _, w in window]
            level = _mean(window, now - self.stable_s, now)
            change = level - base
            tol = max(30.0, 0.05 * abs(change))
            steady = bool(values) and max(values) - min(values) <= tol
            if steady and abs(change) >= self.min_change:
                self._finish_step(now, seen, base, level, "ok")
                return
        if elapsed >= self.timeout_s:
            level = _mean(samples(now - self.stable_s, now), now - self.stable_s, now) if seen else base
            state = "no_response" if abs(level - base) < self.min_change else "slow"
            self._finish_step(now, seen, base, level, state)

    def _finish_step(self, now: float, seen: list[tuple[float, float]], base: float, level: float, state: str) -> None:
        label, command = self.steps[self.i]
        change = level - base
        row = {"label": label, "command": command, "from_w": round(base), "to_w": round(level), "state": state,
               "dead_s": None, "t90_s": None,
               # how long the setpoint took to go out after the step began (normally 0)
               "send_s": round(self.sent_t - self.phase_t, 1) if self.sent_t is not None else None}
        if state != "no_response" and abs(change) > 1e-9:
            row["dead_s"] = self._cross(seen, base, change, 0.1)
            row["t90_s"] = self._cross(seen, base, change, 0.9)
        self.results.append(row)
        self.base = level
        self._next(now)

    def _cross(self, seen: list[tuple[float, float]], base: float, change: float, share: float) -> float | None:
        start = self.sent_t if self.sent_t is not None else self.phase_t
        for t, w in seen:
            # what comes in sooner than the meter's delay happened before the sending
            if t >= start + self.meter_delay and (w - base) / change >= share:
                return round(max(0.0, t - start - self.meter_delay), 1)
        return None

    def _next(self, now: float) -> None:
        self.i += 1
        self.phase_t = now
        self.sent_t = None
        if self.i >= len(self.steps):
            self.i = len(self.steps) - 1
            self.state = STATE_DONE
            self.finished = now

    def summary(self) -> dict:
        """Dead time and 90 % time over the steps that reacted, and the reaction time to set (rounded up)."""
        ok = [r for r in self.results if r["state"] in ("ok", "slow") and r["t90_s"] is not None]
        dead = [r["dead_s"] for r in ok if r["dead_s"] is not None]
        t90 = [r["t90_s"] for r in ok]
        return {
            "steps": len(self.results), "reacted": len(ok),
            "dead_s": round(median(dead), 1) if dead else None,
            "t90_s": round(median(t90), 1) if t90 else None,
            "t90_max_s": max(t90) if t90 else None,
            "advice_s": math.ceil(max(t90) * 2) / 2 if t90 else None,
        }

    def as_dict(self) -> dict:
        return {
            "device": self.device, "state": self.state, "reason": self.reason, "started": self.started,
            "finished": self.finished, "step": self.i + 1 if self.i >= 0 else 0, "steps": len(self.steps),
            "label": self.label(), "results": self.results, "summary": self.summary(),
        }


def _mean(window: list[tuple[float, float]], a: float, b: float) -> float:
    """Time-weighted mean of a piecewise-constant signal over [a, b]."""
    if not window:
        return 0.0
    if b <= a:
        return window[-1][1]
    total = 0.0
    for k, (t, w) in enumerate(window):
        s = max(a, t)
        e = window[k + 1][0] if k + 1 < len(window) else b
        e = min(b, e)
        if e > s:
            total += w * (e - s)
    span = b - max(a, window[0][0])
    return total / span if span > 0 else window[-1][1]
