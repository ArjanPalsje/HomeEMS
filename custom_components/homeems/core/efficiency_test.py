"""A battery efficiency test: sweep the whole charge and discharge range in small power steps.

Everyday use mostly charges at full power and discharges at what the house uses,
so the efficiency curve is only known in part. The test walks the range instead:
from ``step_w`` (about 200 W) up to the maximum, first in the direction there is
room for, then the other way. Each step holds the power for a short while to
settle and then measures for a minute:

* whether the battery follows: a step it does not follow at the low end is
  below its minimum; when it stops getting more power at the high end, its
  real maximum is found and the rest of that direction is skipped, so the test
  detects the range the battery really has;
* with a smart plug in front of the battery, its power at the socket against
  the battery's own power: their ratio is the conversion efficiency at that
  power (when the battery reports the power on its battery side; when both
  read the same, it reports at the socket and the ratio says nothing).

Meanwhile the efficiency learner keeps measuring runs between changes of the
state of charge, now at many different powers, which its loss fit needs.
Charging takes energy from the grid and discharging above what the house uses
gives it back: the test is started by the user only.

Pure logic: the runtime asks :meth:`EfficiencyTest.setpoint` every control tick
and passes the measured powers to :meth:`EfficiencyTest.observe`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

TEST_STEP_W = 200.0  # power step; larger for big batteries, so a direction has at most TEST_MAX_STEPS
TEST_MAX_STEPS = 20
TEST_SETTLE_S = 30.0  # after a change of power, before measuring
TEST_SETTLE_TURN_S = 60.0  # the first step after a change of direction
TEST_MEASURE_S = 60.0
TEST_RUN_DELTA = 3.0  # % state of charge per learner run while the test runs (edge to edge)
TEST_MIN_W = 100.0
FOLLOW_OK = 0.9  # the battery follows a step when it reaches this share of it
FOLLOW_NONE = 0.5  # below this share it does not respond at all
CONVERSION_MIN = 0.015  # plug and battery power must differ this much on average to say something about losses
TRACE_EVERY_S = 10.0  # a point of the test's trace (state of charge, setpoint, measured power) this often
TRACE_MAX = 1500


class TestRefused(Exception):
    """The test cannot start; ``reason`` says why (``no_power``, ``no_room``)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _powers(max_w: float) -> list[float]:
    step = max(TEST_STEP_W, math.ceil(max_w / TEST_MAX_STEPS / 100) * 100)
    out, w = [], step
    while w < max_w - step * 0.25:
        out.append(float(w))
        w += step
    return out + [float(round(max_w))]


def _step_time(first: bool) -> float:
    return (TEST_SETTLE_TURN_S if first else TEST_SETTLE_S) + TEST_MEASURE_S


def _pct(powers: list[float], capacity_kwh: float) -> float:
    """State of charge a direction's steps move (%)."""
    return sum(w * _step_time(i == 0) for i, w in enumerate(powers)) / 3_600_000 / capacity_kwh * 100


@dataclass
class EfficiencyTest:
    plan_steps: list[tuple[int, float]]  # (direction +1 charge / -1 discharge, power W), in order
    has_plug: bool = False
    index: int = 0
    step_start: float = 0.0
    state: str = "running"  # running, done, stopped
    started: float = 0.0
    expected_s: float = 0.0
    results: list[dict] = field(default_factory=list)  # per finished step
    trace: list[list] = field(default_factory=list)  # [t, soc, setpoint W, battery W, plug W]
    _acc: list[float] = field(default_factory=lambda: [0.0] * 4)  # seconds, setpoint, battery, plug (W*s)
    _plug_s: float = 0.0
    _last: float | None = None
    _done_dirs: set = field(default_factory=set)  # directions ended early (limit found, or full / empty)

    # ------------------------------------------------------------------ setup
    @classmethod
    def plan(cls, now: float, soc: float, min_soc: float, max_soc: float, max_charge_w: float,
             max_discharge_w: float, capacity_kwh: float | None = None, has_plug: bool = False) -> EfficiencyTest:
        """The steps for this battery, starting in the direction there is room for."""
        if max_charge_w < TEST_MIN_W or max_discharge_w < TEST_MIN_W:
            raise TestRefused("no_power")
        cap = capacity_kwh if capacity_kwh and capacity_kwh > 0 else 10.0
        ch, dis = _powers(max_charge_w), _powers(max_discharge_w)
        up, down = max_soc - soc, soc - min_soc
        need_c, need_d = _pct(ch, cap) + 2, _pct(dis, cap) + 2
        if up >= need_c and (down < need_d or up >= down):
            steps = [(1, w) for w in ch] + [(-1, w) for w in dis]  # charge first: the discharge then has room
        elif down >= need_d:
            steps = [(-1, w) for w in dis] + [(1, w) for w in ch]
        else:
            raise TestRefused("no_room")
        expected = sum(_step_time(i == 0 or steps[i - 1][0] != d) for i, (d, _w) in enumerate(steps))
        return cls(plan_steps=steps, has_plug=has_plug, step_start=now, started=now, expected_s=expected)

    # ------------------------------------------------------------------ running
    @property
    def running(self) -> bool:
        return self.state == "running"

    @property
    def step(self) -> tuple[int, float] | None:
        return self.plan_steps[self.index] if self.running and self.index < len(self.plan_steps) else None

    def _first_of_direction(self, i: int) -> bool:
        return i == 0 or self.plan_steps[i - 1][0] != self.plan_steps[i][0]

    def _settle(self) -> float:
        return TEST_SETTLE_TURN_S if self._first_of_direction(self.index) else TEST_SETTLE_S

    def stop(self) -> None:
        if self.running:
            self.state = "stopped"

    def observe(self, now: float, setpoint_w: float | None, battery_w: float | None, plug_w: float | None) -> None:
        """Measured powers of this tick: counted once the step has settled."""
        dt, self._last = (now - self._last if self._last is not None else 0.0), now
        if not self.running or self.step is None or dt <= 0 or dt > 30:
            return
        if now - self.step_start < self._settle() or battery_w is None and plug_w is None:
            return
        a = self._acc
        a[0] += dt
        a[1] += abs(setpoint_w or 0.0) * dt
        a[2] += abs(battery_w if battery_w is not None else plug_w) * dt
        if plug_w is not None:
            a[3] += abs(plug_w) * dt
            self._plug_s += dt

    def setpoint(self, now: float, soc: float | None, min_soc: float, max_soc: float) -> float | None:
        """The battery setpoint (W, + charging) for now, or None once the test is over."""
        while self.running:
            if self.index >= len(self.plan_steps):
                self.state = "done"
                return None
            direction, power = self.plan_steps[self.index]
            if direction in self._done_dirs:
                self._skip("skipped", now)
                continue
            at_limit = soc is not None and (soc >= max_soc - 0.5 if direction > 0 else soc <= min_soc + 0.5)
            if at_limit:
                self._done_dirs.add(direction)
                self._skip("soc_limit", now)
                continue
            if now - self.step_start >= self._settle() + TEST_MEASURE_S and self._acc[0] >= TEST_MEASURE_S * 0.5:
                self._finish_step(now)
                continue
            if now - self.step_start > (self._settle() + TEST_MEASURE_S) * 3:  # no measurements came in
                self._skip("no_data", now)
                continue
            return direction * power
        return None

    def _skip(self, state: str, now: float) -> None:
        d, w = self.plan_steps[self.index]
        self.results.append({"dir": d, "w": w, "state": state})
        self._next(now)

    def _next(self, now: float) -> None:
        self.index += 1
        self.step_start = now
        self._acc = [0.0] * 4
        self._plug_s = 0.0

    def _finish_step(self, now: float) -> None:
        d, w = self.plan_steps[self.index]
        a = self._acc
        got = a[2] / a[0]
        row = {"dir": d, "w": w, "sp_w": round(a[1] / a[0]), "got_w": round(got), "s": self.step_start, "e": now}
        if self._plug_s >= a[0] * 0.5:
            plug = a[3] / self._plug_s
            row["plug_w"] = round(plug)
            if plug > 0 and got > 0:
                ratio = got / plug if d > 0 else plug / got  # into the battery / from the socket, or the other way
                row["ratio"] = round(ratio, 4)
        prev = [r for r in self.results if r["dir"] == d and r["state"] == "measured"]
        if got < FOLLOW_NONE * w:
            row["state"] = "limit" if prev else "no_response"
        elif got < FOLLOW_OK * w and prev and got <= prev[-1]["got_w"] * 1.03:
            row["state"] = "limit"  # no more power than the step before: the battery's maximum
        else:
            row["state"] = "measured"
        if row["state"] == "limit":
            self._done_dirs.add(d)
        self.results.append(row)
        self._next(now)

    def sample(self, now: float, soc: float | None, setpoint: float | None, power_w: float | None,
               plug_w: float | None) -> None:
        """Keep a point of the trace, at most every ``TRACE_EVERY_S``."""
        if self.trace and now - self.trace[-1][0] < TRACE_EVERY_S:
            return
        r = lambda v: None if v is None else round(v, 1)  # noqa: E731
        self.trace = (self.trace + [[round(now), r(soc), r(setpoint), r(power_w), r(plug_w)]])[-TRACE_MAX:]

    # ------------------------------------------------------------------ results
    def detected_range(self) -> dict:
        """Per direction the lowest power the battery followed and the most it delivered (W), when measured."""
        out = {}
        for d, key in ((1, "charge"), (-1, "discharge")):
            ok = [r for r in self.results if r["dir"] == d and r["state"] in ("measured", "limit") and r.get("got_w")]
            followed = [r["w"] for r in ok if r["state"] == "measured"]
            if ok:
                out[key] = [min(followed) if followed else None, max(r["got_w"] for r in ok)]
        return out

    def conversion_curves(self) -> dict:
        """Per direction [[W, efficiency]] from plug against battery, when the two differ enough to mean something."""
        out = {}
        for d, key in ((1, "charge"), (-1, "discharge")):
            pts = [(r["got_w"], r["ratio"]) for r in self.results
                   if r["dir"] == d and r["state"] == "measured" and 0.6 <= r.get("ratio", 0) <= 1.0]
            if len(pts) >= 3 and sum(1 - e for _w, e in pts) / len(pts) >= CONVERSION_MIN:
                out[key] = [[round(w), round(e, 4)] for w, e in sorted(pts)]
        return out

    def info(self, now: float, progress: dict | None = None) -> dict:
        step = self.step
        rows = [dict(r) for r in self.results]
        for i in range(self.index, len(self.plan_steps)):
            d, w = self.plan_steps[i]
            if i == self.index and self.running:
                settle = self._settle()
                rows.append({"dir": d, "w": w, "state": "current", "s": self.step_start,
                             "phase": "settle" if now - self.step_start < settle else "measure",
                             "phase_s": round(max(0.0, now - self.step_start - (0 if now - self.step_start < settle else settle)))})
            else:
                rows.append({"dir": d, "w": w, "state": "stopped" if self.state == "stopped" and i == self.index else "pending"})
        left = 0.0
        if step:
            left = max(0.0, self._settle() + TEST_MEASURE_S - (now - self.step_start))
            left += sum(_step_time(self._first_of_direction(i)) for i in range(self.index + 1, len(self.plan_steps))
                        if self.plan_steps[i][0] not in self._done_dirs)
        return {
            "rows": rows, "trace": self.trace, "run": progress if self.running else None,
            "state": self.state, "step": min(self.index + 1, len(self.plan_steps)), "steps": len(self.plan_steps),
            "direction": "charge" if step and step[0] > 0 else "discharge" if step else None,
            "power_w": step[1] if step else None, "step_s": round(now - self.step_start) if step else None,
            "skipped": sum(1 for r in self.results if r["state"] in ("no_data", "soc_limit")),
            "started": self.started, "expected_s": round(self.expected_s), "elapsed_s": round(now - self.started),
            "left_s": round(left), "range": self.detected_range(), "conversion": self.conversion_curves(),
            "has_plug": self.has_plug,
        }
