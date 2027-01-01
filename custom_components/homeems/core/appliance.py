"""Deferrable appliances: find the cheapest start and follow the run.

An appliance has a run profile (duration and energy, optionally a learned
power curve). A *job* asks: finish before ``finish_by``, not before
``earliest_start``. :func:`best_start` evaluates candidate starts every
``step_s`` seconds (and on price-slot boundaries) and picks the lowest cost:
energy covered by expected solar surplus is valued at its solar price (the export price, or free), the
rest at the import price. Starts that would exceed the grid connection are
skipped.

:class:`JobTracker` is the state machine for one job:
``waiting -> starting -> running -> done`` (``starting`` only after a sent command, see
:class:`JobTracker`) with ``uncertain`` (start not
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
        cost += solar_kwh * s.solar_price + (kwh - solar_kwh) * s.import_price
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
POWER_HOLD_S = 120.0  # the last power reading counts on for this long; a longer gap in a run is not measured
UNMEASURED_MAX = 0.05  # a run with a larger part not measured is not learned from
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
    power_t: float | None = None  # the last power reading of the run
    unmeasured_s: float = 0.0  # time of the run without one: its energy is not in ``measured_kwh``
    detected: bool = False  # the device told whether it runs during this job: a drop-out is then no "no detection"

    @property
    def well_measured(self) -> bool:
        """The run was measured (almost) in full: else its energy says nothing about the next one."""
        if self.started_t is None or self.ended_t is None:
            return False
        return self.unmeasured_s <= UNMEASURED_MAX * (self.ended_t - self.started_t)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Job:
        """A saved job; ValueError when it is not one (the caller then goes on without it)."""
        known = {k: data[k] for k in cls.__dataclass_fields__ if k in data}
        job = cls(**known)
        number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)  # noqa: E731
        needed = (job.earliest_start, job.finish_by, job.duration_s, job.energy_kwh, job.measured_kwh, job.unmeasured_s)
        maybe = (job.planned_start, job.planned_cost, job.cost_if_now, job.command_t, job.started_t, job.ended_t, job.power_t)
        if (job.status not in JOB_STATES or not all(map(number, needed)) or job.duration_s <= 0
                or not all(v is None or number(v) for v in maybe)
                or not isinstance(job.curve_w, list) or not all(map(number, job.curve_w))):
            raise ValueError("not a saved job")
        return job


@dataclass(slots=True)
class TrackerConfig:
    confirm_timeout_s: float = 60.0
    end_debounce_s: float = 180.0
    start_window_s: float = 600.0  # this long after the planned start it may still start; later: planned again


@dataclass(slots=True)
class TrackerInputs:
    now: float
    ready: bool  # start conditions on the device are met
    running: bool | None  # None = the device has no running detection
    power_w: float | None = None


START_LATE_S = 60.0  # planned at its latest start, a look a second later must still start it

# a job in these states is being executed: a new request must not replace it (nor its tracker), see ``replaceable``
IN_PROGRESS_STATES = {JOB_STARTING, JOB_RUNNING}


def replaceable(job: Job | None, tracker: JobTracker | None = None) -> bool:
    """Whether a new request may replace ``job`` (and its tracker): not while it starts or runs, nor while a start
    was asked and its result not yet reported."""
    if job is None:
        return True
    if job.status in IN_PROGRESS_STATES:
        return False
    return not (tracker is not None and tracker.start_requested_t is not None)


DETECTION_LOST_S = 600.0  # a running detection that is gone this long: the job ends on its expected duration


class JobTracker:
    """Advance one job; returns the command to execute (``"start"``/``"stop"``/``None``).

    The latest start (``finish_by - duration``) is binding: no start more than a minute after it. A planned start that was missed is
    planned again while there is time (``planned_start`` is None until then). The job stays ``waiting`` after a
    ``"start"`` until the caller reports the result: :meth:`mark_sent` (the command went out: ``starting``),
    :meth:`mark_not_sent` (shadow mode or not ready any more: still ``waiting``) or :meth:`mark_failed` (refused:
    ``failed``, never retried). Without feedback from the device a job only becomes ``running`` after a sent command.
    """

    def __init__(self, config: TrackerConfig) -> None:
        self.config = config
        self._not_running_since: float | None = None
        self._unknown_since: float | None = None
        self._last_power_w: float | None = None  # None: no reading yet, also after a restart
        self.start_requested_t: float | None = None  # a "start" was returned and its result not reported yet

    def step(self, job: Job, i: TrackerInputs) -> str | None:
        c = self.config
        if job.status == JOB_WAITING:
            latest = job.finish_by - job.duration_s
            if i.running:
                # started by hand or by the device itself (or the start just asked, confirmed by the device)
                job.status, job.started_t = JOB_RUNNING, i.now
                job.message = "started_externally" if self.start_requested_t is None else None
                self.start_requested_t = None
                return None
            if self.start_requested_t is not None:
                return None  # the result of the start asked is not reported yet: never ask twice
            if job.planned_start is None:
                if i.now > latest:
                    job.status, job.message = JOB_EXPIRED, "no_feasible_start"
                return None
            if i.now >= max(job.planned_start, job.earliest_start):
                if i.now > latest + 1e-6 and i.now > job.planned_start + START_LATE_S:
                    job.status, job.message = JOB_EXPIRED, "not_ready_in_time"
                    return None
                if i.now > job.planned_start + c.start_window_s:
                    # missed (not ready, or Home Assistant was away): there is still time, so it is planned again
                    job.planned_start, job.message = None, None if i.ready else "waiting_for_ready"
                    return None
                if i.ready:
                    self.start_requested_t = i.now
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
                if self._unknown_since is None:
                    self._unknown_since = i.now
                lost = not job.detected or i.now - self._unknown_since >= max(DETECTION_LOST_S, c.end_debounce_s)
                if lost and i.now - started >= job.duration_s:
                    self._end(job, i.now)
                    return "stop"
                return None
            job.detected, self._unknown_since = True, None
            if i.running:
                self._not_running_since = None
            else:
                if self._not_running_since is None:
                    self._not_running_since = i.now
                if i.now - self._not_running_since >= c.end_debounce_s:
                    self._end(job, self._not_running_since)
                    self._not_running_since = None
                    return "stop"
        return None

    def mark_sent(self, job: Job, t: float) -> None:
        """The start command was really sent at ``t``: the job is ``starting`` until the device confirms it."""
        self.start_requested_t = None
        if job.status == JOB_WAITING:
            job.status, job.command_t, job.message = JOB_STARTING, t, None

    def mark_not_sent(self, job: Job, reason: str) -> None:
        """No command went out (shadow mode, no longer ready, not this job any more): the job stays ``waiting``
        (and expires at its latest start)."""
        self.start_requested_t = None
        if job.status == JOB_WAITING:
            job.message = reason

    def mark_failed(self, job: Job, reason: str) -> None:
        """The start was refused or failed: ``failed`` (not retried automatically, to avoid a double start)."""
        self.start_requested_t = None
        if job.status in (JOB_WAITING, JOB_STARTING):
            job.status, job.message = JOB_FAILED, reason

    def _end(self, job: Job, t: float) -> None:
        job.status, job.ended_t = JOB_DONE, t
        self._note_gap(job, t)

    def _note_gap(self, job: Job, t: float) -> None:
        """No power reading since the last one (or since the start) until ``t``. One from before a restart does not
        count on."""
        since = job.power_t if job.power_t is not None else job.started_t
        if since is not None:
            job.unmeasured_s += max(0.0, t - since - (POWER_HOLD_S if self._last_power_w is not None else 0.0))

    def _integrate(self, job: Job, i: TrackerInputs) -> None:
        if i.power_w is None:
            return
        self._note_gap(job, i.now)
        if job.power_t is not None:
            dt = max(0.0, min(POWER_HOLD_S, i.now - job.power_t))
            held_w = self._last_power_w or 0.0
            job.measured_kwh += held_w * dt / 3_600_000
            # the mean power of every minute of the run (a heater that pulses counts for what it really used)
            began = job.started_t if job.started_t is not None else i.now
            t = max(began, i.now - dt)
            while t < i.now:
                minute = int((t - began) // 60)
                end = min(i.now, began + (minute + 1) * 60)
                if end <= t:
                    break
                while len(job.curve_w) <= minute:
                    job.curve_w.append(0.0)
                job.curve_w[minute] += held_w * (end - t) / 60
                t = end
        job.power_t = i.now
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
