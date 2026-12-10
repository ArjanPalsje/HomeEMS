"""A battery efficiency test: charge and discharge at a few fixed powers, one measuring run each, in about an hour.

Everyday use mostly charges at full power and discharges at what the house uses,
so the efficiency curve is only known in part. The test fills it in: it holds
the battery at a fixed power, first in the direction there is room for, until
the efficiency learner has finished one run at that power, then moves on to the
next power. A run goes from one change of the state of charge to a later one,
so it measures from edge to edge and a few percent are enough; the test picks
that size (``delta``, at least 2 %) so the whole test fits in about an hour for
this battery. Charging takes energy from the grid and discharging above what
the house uses gives it back to the grid: the test is started by the user only.

Pure logic: the runtime asks :meth:`EfficiencyTest.setpoint` every control
tick; whenever ``new_step`` is set it restarts the learner's run (so a run is
measured at one power only) with ``delta`` as its size, and clears the flag.
"""

from __future__ import annotations

from dataclasses import dataclass, field

TEST_FRACTIONS = (0.4, 0.7, 1.0)  # of the battery's maximum power, low to high
TEST_BUDGET_S = 3600.0  # the test should take about this long
TEST_MIN_DELTA = 2.0  # % state of charge, edge to edge: smaller is too coarse with whole percents
TEST_MAX_DELTA = 8.0
TEST_WAIT_PCT = 1.0  # until the first change of the state of charge, a run cannot start
TEST_MIN_W = 100.0
TRACE_EVERY_S = 10.0  # a point of the test's trace (state of charge, setpoint, measured power) this often
TRACE_MAX = 1500


class TestRefused(Exception):
    """The test cannot start; ``reason`` says why (``no_power``, ``no_room``)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _step_s(pct: float, power_w: float, capacity_kwh: float) -> float:
    """Seconds to move the state of charge ``pct`` percent at ``power_w``."""
    return pct / 100 * capacity_kwh * 3_600_000 / power_w


@dataclass
class EfficiencyTest:
    steps: list[tuple[int, float]]  # (direction: +1 charge / -1 discharge, power W)
    delta: float = TEST_MAX_DELTA  # % per measuring run
    limits: list[float] = field(default_factory=list)  # longest a step may take (s): twice the expected time
    index: int = 0
    step_start: float = 0.0
    runs_at_step: int = 0
    state: str = "running"  # running, done, stopped
    skipped: int = 0
    new_step: bool = True
    started: float = 0.0
    expected_s: float = 0.0
    log: list[dict] = field(default_factory=list)  # per finished step: direction, power, measured, start, end, result
    trace: list[list] = field(default_factory=list)  # [t, soc, setpoint W, battery W, plug W]

    def sample(self, now: float, soc: float | None, setpoint: float | None, power_w: float | None,
               plug_w: float | None) -> None:
        """Keep a point of the trace, at most every ``TRACE_EVERY_S``."""
        if self.trace and now - self.trace[-1][0] < TRACE_EVERY_S:
            return
        r = lambda v: None if v is None else round(v, 1)  # noqa: E731
        self.trace = (self.trace + [[round(now), r(soc), r(setpoint), r(power_w), r(plug_w)]])[-TRACE_MAX:]

    def record_run(self, run: dict | None, capacity_kwh: float | None) -> None:
        """What the learner measured for the step that just ended (efficiency against the nominal capacity)."""
        if not self.log or not self.log[-1]["measured"] or "run" in self.log[-1] or not run:
            return
        entry = dict(run)
        if capacity_kwh and run.get("kwh_per_pct"):
            stored = capacity_kwh / 100
            entry["eff"] = round(stored / run["kwh_per_pct"] if run["dir"] > 0 else run["kwh_per_pct"] / stored, 4)
        self.log[-1]["run"] = entry

    @classmethod
    def plan(cls, now: float, soc: float, min_soc: float, max_soc: float, max_charge_w: float,
             max_discharge_w: float, charge_runs: int, discharge_runs: int,
             capacity_kwh: float | None = None, budget_s: float = TEST_BUDGET_S) -> EfficiencyTest:
        """The steps for this battery, starting in the direction there is room for."""
        if max_charge_w < TEST_MIN_W or max_discharge_w < TEST_MIN_W:
            raise TestRefused("no_power")
        charge = [(1, round(max_charge_w * f)) for f in TEST_FRACTIONS]
        discharge = [(-1, round(max_discharge_w * f)) for f in TEST_FRACTIONS]
        cap = capacity_kwh if capacity_kwh and capacity_kwh > 0 else 10.0
        # the run size that fits the budget: each step waits for a change, then runs `delta` further
        per_pct = sum(_step_s(1.0, w, cap) for _d, w in charge + discharge)
        delta = max(TEST_MIN_DELTA, min(TEST_MAX_DELTA, float(int(budget_s / per_pct - TEST_WAIT_PCT))))
        need = len(TEST_FRACTIONS) * (delta + TEST_WAIT_PCT) + 1
        up, down = max_soc - soc, soc - min_soc
        if up >= need and (down < need or up >= down):
            steps = charge + discharge  # charge first: the discharge after it then has the room
        elif down >= need:
            steps = discharge + charge
        else:
            raise TestRefused("no_room")
        expected = [_step_s(delta + TEST_WAIT_PCT, w, cap) for _d, w in steps]
        test = cls(steps=steps, delta=delta, limits=[2 * s + 300 for s in expected], step_start=now,
                   started=now, expected_s=sum(expected))
        test.runs_at_step = charge_runs if steps[0][0] > 0 else discharge_runs
        return test

    @property
    def running(self) -> bool:
        return self.state == "running"

    @property
    def step(self) -> tuple[int, float] | None:
        return self.steps[self.index] if self.running and self.index < len(self.steps) else None

    def stop(self) -> None:
        if self.running:
            self.state = "stopped"

    def setpoint(self, now: float, soc: float, min_soc: float, max_soc: float,
                 charge_runs: int, discharge_runs: int) -> float | None:
        """The battery setpoint (W, + charging) for now, or None once the test is over."""
        while self.running:
            if self.index >= len(self.steps):
                self.state = "done"
                return None
            direction, power = self.steps[self.index]
            runs = charge_runs if direction > 0 else discharge_runs
            at_limit = soc >= max_soc - 0.5 if direction > 0 else soc <= min_soc + 0.5
            measured = runs > self.runs_at_step
            limit = self.limits[self.index] if self.index < len(self.limits) else 4 * 3600.0
            if not (measured or at_limit or now - self.step_start > limit):
                return direction * power
            self.log.append({"dir": direction, "w": power, "measured": measured, "s": self.step_start, "e": now})
            if not measured:
                self.skipped += 1
            self.index += 1
            self.step_start = now
            self.new_step = True
            if self.index < len(self.steps):
                self.runs_at_step = charge_runs if self.steps[self.index][0] > 0 else discharge_runs
        return None

    def info(self, now: float, progress: dict | None = None) -> dict:
        step = self.step
        rows = []
        for i, (d, w) in enumerate(self.steps):
            row = {"dir": d, "w": w}
            if i < len(self.log):
                e = self.log[i]
                row.update(state="measured" if e["measured"] else "skipped", s=e["s"], e=e["e"])
                run = e.get("run") or {}
                row.update({k: run[k] for k in ("eff", "kwh", "h", "delta", "meter") if k in run})
                if run.get("w"):
                    row["avg_w"] = run["w"]
            elif i == self.index and self.running:
                row.update(state="current", s=self.step_start)
            else:
                row["state"] = "stopped" if i == self.index and self.state == "stopped" else "pending"
            rows.append(row)
        return {
            "rows": rows, "trace": self.trace, "run": progress if self.running else None,
            "state": self.state, "step": min(self.index + 1, len(self.steps)), "steps": len(self.steps),
            "direction": "charge" if step and step[0] > 0 else "discharge" if step else None,
            "power_w": step[1] if step else None, "step_s": round(now - self.step_start) if step else None,
            "skipped": self.skipped, "started": self.started, "delta": self.delta,
            "expected_s": round(self.expected_s), "elapsed_s": round(now - self.started),
            "left_s": round(max(0.0, self.expected_s - (now - self.started))) if step else 0,
        }
