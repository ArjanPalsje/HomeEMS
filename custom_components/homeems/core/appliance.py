"""Deferrable appliances: find the cheapest start and follow the run.

An appliance has a run profile (duration and energy, optionally a learned
power curve). A *job* asks: finish before ``finish_by``, not before
``earliest_start``. :func:`best_start` evaluates candidate starts every
``step_s`` seconds (and on price-slot boundaries) and picks the lowest cost:
energy covered by expected solar surplus is valued at the export price, the
rest at the import price. Starts that would exceed the grid connection are
skipped.

:class:`JobTracker` is the state machine for one job:
``waiting -> starting -> running -> done`` with ``uncertain`` (start not
confirmed; never retried automatically, to avoid a double start),
``expired`` (could not start in time), ``failed`` and ``cancelled``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
import math

from .timeline import Slot, overlap

PROFILE_UNIFORM = "uniform"
PROFILE_HEAT_FIRST = "heat_first"  # washing machine / dishwasher: heating at the start
PROFILES = [PROFILE_UNIFORM, PROFILE_HEAT_FIRST]


@dataclass(slots=True)
class RunProfile:
    duration_s: float
    energy_kwh: float
    shape: str = PROFILE_UNIFORM
    curve_w: list[float] | None = None  # learned power per minute, overrides shape

    def power_between(self, start: float, t0: float, t1: float) -> float:
        """Mean power (W) of a run started at ``start`` during [t0, t1)."""
        if t1 <= t0:
            return 0.0
        end = start + self.duration_s
        if self.curve_w:
            total = 0.0
            t = max(t0, start)
            stop = min(t1, end)
            while t < stop:
                minute = int((t - start) // 60)
                nxt = min(stop, start + (minute + 1) * 60)
                w = self.curve_w[min(minute, len(self.curve_w) - 1)]
                total += w * (nxt - t)
                t = nxt
            return total / (t1 - t0)
        if self.shape == PROFILE_HEAT_FIRST and self.duration_s > 120:
            heat = min(900.0, self.duration_s / 2)
            e_heat, e_rest = self.energy_kwh * 0.8, self.energy_kwh * 0.2
            p_heat = e_heat * 3_600_000 / heat
            p_rest = e_rest * 3_600_000 / (self.duration_s - heat)
            joules = overlap(t0, t1, start, start + heat) * p_heat + overlap(t0, t1, start + heat, end) * p_rest
            return joules / (t1 - t0)
        p = self.energy_kwh * 3_600_000 / self.duration_s if self.duration_s > 0 else 0.0
        return overlap(t0, t1, start, end) * p / (t1 - t0)

    @property
    def peak_w(self) -> float:
        if self.curve_w:
            return max(self.curve_w)
        if self.shape == PROFILE_HEAT_FIRST and self.duration_s > 120:
            heat = min(900.0, self.duration_s / 2)
            return self.energy_kwh * 0.8 * 3_600_000 / heat
        return self.energy_kwh * 3_600_000 / self.duration_s if self.duration_s > 0 else 0.0


@dataclass(slots=True)
class StartOption:
    start: float
    cost: float
    feasible: bool = True


def run_cost(slots: Sequence[Slot], profile: RunProfile, start: float, max_import_w: float) -> StartOption:
    end = start + profile.duration_s
    cost = 0.0
    feasible = True
    covered = 0.0
    for s in slots:
        ov = overlap(s.start, s.end, start, end)
        if ov <= 0:
            continue
        covered += ov
        p = profile.power_between(start, max(s.start, start), min(s.end, end))
        kwh = p * ov / 3_600_000
        other = s.load_w + s.fixed_load_w
        surplus_w = max(0.0, s.solar_w - other)
        solar_kwh = min(kwh, surplus_w * ov / 3_600_000)
        cost += solar_kwh * s.export_price + (kwh - solar_kwh) * s.import_price
        if other + p - s.solar_w > max_import_w + 1e-6:
            feasible = False
    if covered < profile.duration_s - 1:
        feasible = False  # beyond the known prices
    return StartOption(start, cost, feasible)


def best_start(
    slots: Sequence[Slot],
    profile: RunProfile,
    earliest: float,
    finish_by: float,
    max_import_w: float,
    step_s: float = 300.0,
) -> tuple[StartOption | None, StartOption | None]:
    """(best option, option for starting at ``earliest``)."""
    latest = finish_by - profile.duration_s
    if latest < earliest or not slots:
        return None, None
    candidates = {earliest, latest}
    t = math.ceil(earliest / step_s) * step_s
    while t <= latest:
        candidates.add(t)
        t += step_s
    for s in slots:
        for c in (s.start, s.end - profile.duration_s):
            if earliest <= c <= latest:
                candidates.add(c)
    best: StartOption | None = None
    first: StartOption | None = None
    for c in sorted(candidates):
        opt = run_cost(slots, profile, c, max_import_w)
        if c == earliest:
            first = opt
        if not opt.feasible:
            continue
        if best is None or opt.cost < best.cost - 1e-6:
            best = opt
    return best, first


# ---------------------------------------------------------------------------
# Job state machine
# ---------------------------------------------------------------------------

JOB_WAITING = "waiting"
JOB_STARTING = "starting"
JOB_RUNNING = "running"
JOB_DONE = "done"
JOB_UNCERTAIN = "uncertain"
JOB_EXPIRED = "expired"
JOB_FAILED = "failed"
JOB_CANCELLED = "cancelled"
JOB_IDLE = "idle"
ACTIVE_STATES = {JOB_WAITING, JOB_STARTING, JOB_RUNNING}
JOB_STATES = [JOB_IDLE, JOB_WAITING, JOB_STARTING, JOB_RUNNING, JOB_DONE, JOB_UNCERTAIN, JOB_EXPIRED, JOB_FAILED, JOB_CANCELLED]


@dataclass
class Job:
    job_id: str
    earliest_start: float
    finish_by: float
    duration_s: float
    energy_kwh: float
    status: str = JOB_WAITING
    planned_start: float | None = None
    planned_cost: float | None = None
    cost_if_now: float | None = None
    command_t: float | None = None
    started_t: float | None = None
    ended_t: float | None = None
    measured_kwh: float = 0.0
    message: str | None = None
    curve_w: list[float] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Job:
        known = {k: data[k] for k in cls.__dataclass_fields__ if k in data}
        return cls(**known)


@dataclass(slots=True)
class TrackerConfig:
    confirm_timeout_s: float = 60.0
    end_debounce_s: float = 180.0
    start_window_s: float = 600.0  # how long after the planned start we may still start


@dataclass(slots=True)
class TrackerInputs:
    now: float
    ready: bool  # start conditions on the device are met
    running: bool | None  # None = the device has no running detection
    power_w: float | None = None


class JobTracker:
    """Advance one job; returns the command to execute (``"start"``/``"stop"``/``None``)."""

    def __init__(self, config: TrackerConfig) -> None:
        self.config = config
        self._not_running_since: float | None = None
        self._last_power_t: float | None = None
        self._last_power_w: float = 0.0

    def step(self, job: Job, i: TrackerInputs) -> str | None:
        c = self.config
        if job.status == JOB_WAITING:
            latest = job.finish_by - job.duration_s
            if i.running:
                # started by hand or by the device itself
                job.status, job.started_t = JOB_RUNNING, i.now
                job.message = "started_externally"
                return None
            if job.planned_start is None:
                if i.now > latest:
                    job.status, job.message = JOB_EXPIRED, "no_feasible_start"
                return None
            if i.now >= job.planned_start:
                if i.now > max(latest, job.planned_start + c.start_window_s):
                    job.status, job.message = JOB_EXPIRED, "not_ready_in_time"
                    return None
                if i.ready:
                    job.status, job.command_t = JOB_STARTING, i.now
                    return "start"
                job.message = "waiting_for_ready"
            return None
        if job.status == JOB_STARTING:
            since = i.now - (job.command_t if job.command_t is not None else i.now)
            if i.running or (i.running is None and since >= 5):
                job.status, job.started_t = JOB_RUNNING, i.now
                job.message = None
            elif since > c.confirm_timeout_s:
                job.status, job.message = JOB_UNCERTAIN, "start_not_confirmed"
            return None
        if job.status == JOB_RUNNING:
            self._integrate(job, i)
            started = job.started_t if job.started_t is not None else i.now
            if i.running is None:
                if i.now - started >= job.duration_s:
                    job.status, job.ended_t = JOB_DONE, i.now
                    return "stop"
                return None
            if i.running:
                self._not_running_since = None
            else:
                if self._not_running_since is None:
                    self._not_running_since = i.now
                if i.now - self._not_running_since >= c.end_debounce_s:
                    job.status, job.ended_t = JOB_DONE, self._not_running_since
                    self._not_running_since = None
                    return "stop"
        return None

    def _integrate(self, job: Job, i: TrackerInputs) -> None:
        if i.power_w is None:
            return
        if self._last_power_t is not None:
            dt = max(0.0, min(120.0, i.now - self._last_power_t))
            job.measured_kwh += self._last_power_w * dt / 3_600_000
            minute = int((i.now - (job.started_t if job.started_t is not None else i.now)) // 60)
            if minute >= 0:
                while len(job.curve_w) <= minute:
                    job.curve_w.append(0.0)
                job.curve_w[minute] = max(job.curve_w[minute], i.power_w)
        self._last_power_t = i.now
        self._last_power_w = max(0.0, i.power_w)


@dataclass
class LearnedProfile:
    """Average of the last runs (energy, duration, power curve)."""

    runs: list[dict] = field(default_factory=list)
    keep: int = 5

    def add(self, energy_kwh: float, duration_s: float, curve_w: list[float]) -> None:
        if energy_kwh <= 0.01 or duration_s < 60:
            return
        self.runs.append({"energy_kwh": energy_kwh, "duration_s": duration_s, "curve_w": curve_w[:600]})
        self.runs = self.runs[-self.keep :]

    def profile(self, default: RunProfile) -> RunProfile:
        if not self.runs:
            return default
        n = len(self.runs)
        energy = sum(r["energy_kwh"] for r in self.runs) / n
        duration = sum(r["duration_s"] for r in self.runs) / n
        curves = [r["curve_w"] for r in self.runs if r.get("curve_w")]
        curve = None
        if curves:
            length = max(len(c) for c in curves)
            curve = [sum(c[i] if i < len(c) else 0.0 for c in curves) / len(curves) for i in range(length)]
        return RunProfile(duration, energy, default.shape, curve)
