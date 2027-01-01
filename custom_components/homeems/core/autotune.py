"""Self-tuning: HomeEMS learns how this house really behaves.

Everything here is pure Python and runs in the 1-second control loop, so it
is cheap and safe:

* :class:`LoopTuner` identifies how the grid meter follows the battery
  setpoint (gain, dead time, time constant) from normal operation, without
  test steps, and derives PI gains with the SIMC rules. An oscillation guard
  steps in as soon as the loop starts to swing (see :meth:`LoopTuner._guard`):
  first it turns the fast step off, then it lowers the gains. What the guard
  did stays in force until calm, active control has been proven (see
  :meth:`LoopTuner._stability`), also when the gains are not learned.
* :class:`PowerLearner` learns the real power of a device while it runs
  (flexible loads) and the real power per ampere of a charger (e.g. a car
  that charges on one phase of a three-phase charger).

What is learned about the battery itself is in :mod:`.battery_learning`.

How the loop is identified
--------------------------
The grid power changes because the battery setpoint changes (what we
control) and because the house changes (a disturbance). In closed loop the
setpoint reacts to the grid, so a plain correlation is biased. A
least-squares FIR model on the *past* setpoint changes is not: the setpoint
change of an earlier tick only depends on earlier disturbances. So

    dgrid(t) = sum_{L=1..N} h_L * dsp(t - L) + e(t)

gives the impulse response ``h``; its running sum is the step response, from
which the gain, dead time and time constant follow (two-point method).

Only what can be traced counts: the setpoint is the one really *sent* to the
battery (held between writes), the steps are resampled onto a fixed grid of
``sample_s`` with their real timestamps, and samples outside PI control, at a
limit, with a doubtful measurement or after a failed write break the history.
The steps are split over alternating one-minute blocks; a candidate model is
only taken when the two halves, fitted apart, agree and each explains the
other.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import math

from .autoconf import signature_ok

LAGS = 16  # seconds of step response that are identified
MIN_EXCITATION_W2 = 1.0e5  # weighted sum of squared setpoint changes (W²) before a fit is trusted
SOLVE_EVERY_S = 300.0
FORGET = 0.9995  # per sample: memory of roughly half an hour of operation
BLOCK_S = 60.0  # identification blocks: alternate ones fit and check each other
GAP_SAMPLES = 2.5  # no step for this many sample intervals: the history is broken
ON_GRID_S = 0.05  # (share of sample_s) a step this close after a grid point counts for that point
VALIDATE_GAIN = 0.35  # the two halves' gains agree within 35 % ...
VALIDATE_TIME_S = 2.0  # ... and their dead time + time constant within 2 s
VALIDATE_FIT = 0.02  # each half's model explains at least this share of the other half

GUARD_WINDOW_S = 30.0  # the swinging the guard looks at
GUARD_LONG_S = 90.0  # ... and over a longer stretch for slower swings (periods up to ~30 s)
GUARD_CROSSINGS = 6  # crossings of the mean (three full swings) in a window
GUARD_REGULAR = 0.4  # a swing: the half periods differ by at most 40 % (standard deviation over the mean)
GUARD_COOLDOWN_S = 60.0  # after a step of the guard: let it work before the next
DRIVER_SHARE = 0.75  # the battery's share of the grid's swing above which the loop, not the house, drives it
ALIGN_TOL_S = 0.3  # grid and battery measurements this close in time describe the same moment
ALIGNED_MIN = 0.5  # share of the window with aligned measurements needed to judge the house

FAST_RETRY_S = 6 * 3600.0  # at least this long after the guard stepped in before the fast step is tried again
STABLE_REQUIRED_S = 1800.0  # ... and this much calm, active PI control with valid measurements (doubles per trip)
STABLE_MIN_MOTION_W = 3000.0  # ... in which the controller had real work to do (sum of setpoint changes)
STABLE_MAX_DT_S = 5.0  # one step counts at most this long towards it (a gap proves nothing)
FAST_TRIAL_S = 1800.0  # the fast step comes back as a trial: twice the threshold, for this much calm control
FAST_TRIAL_FACTOR = 2.0
FAST_MAX_TRIPS = 3  # after this many times swinging with it, the fast step stays off (until the tuning is reset)
CEILING_RELAX = 1.2  # per proven calm period the cap on the gains set by the guard is raised by this factor
MAX_KP, MAX_KI = 1.0, 0.5  # the largest gains SIMC gives: a cap above both is no cap

_UNSET = object()


@dataclass(slots=True)
class LoopModel:
    gain: float
    dead_time_s: float
    time_constant_s: float
    fit: float  # share of the grid variation explained (0..1)


@dataclass(slots=True)
class Gains:
    kp: float
    ki: float
    settle_s: float


def simc(model: LoopModel, sample_s: float = 1.0) -> Gains:
    """PI gains for a first-order process with dead time (Skogestad SIMC, tau_c = theta).

    The controller is ``u = I - kp*e``, ``I -= ki*e*dt`` with ``e = grid - target``.
    """
    k = max(0.3, model.gain)
    theta = max(0.5, model.dead_time_s + sample_s / 2)  # half a sample for the discrete loop
    tau = max(0.0, model.time_constant_s)
    tc = theta
    kp = (1 / k) * tau / (tc + theta)
    tau_i = min(tau, 4 * (tc + theta)) if tau > 0.2 else 0.0
    ki = kp / tau_i if tau_i > 0 else 1 / (k * (tc + theta))  # dead-time dominant: integral action
    return Gains(
        kp=min(MAX_KP, max(0.05, kp)),
        ki=min(MAX_KI, max(0.02, ki)),
        settle_s=min(20.0, max(1.0, model.dead_time_s + tau)),
    )


def _cap(g: Gains, ceiling: Gains | None) -> Gains:
    """``g`` no more aggressive than ``ceiling``."""
    if ceiling is None:
        return g
    return Gains(min(g.kp, ceiling.kp), min(g.ki, ceiling.ki), max(g.settle_s, ceiling.settle_s))


def _solve(a: list[list[float]], b: list[float]) -> list[float] | None:
    """Gaussian elimination with partial pivoting (small, dense systems)."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[p][c]) < 1e-12:
            return None
        m[c], m[p] = m[p], m[c]
        for r in range(c + 1, n):
            f = m[r][c] / m[c][c]
            if f:
                for k in range(c, n + 1):
                    m[r][k] -= f * m[c][k]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (m[r][n] - sum(m[r][k] * x[k] for k in range(r + 1, n))) / m[r][r]
    return x


def step_model(h: list[float], sample_s: float = 1.0) -> LoopModel | None:
    """Gain, dead time and time constant from an impulse response h[0] = lag 1."""
    s, acc = [], 0.0
    for v in h:
        acc += v
        s.append(acc)
    gain = sum(s[-4:]) / 4  # end of the window, averaged against noise
    if not 0.3 <= gain <= 1.5:
        return None

    def cross(frac: float) -> float | None:
        level = frac * gain
        prev_t, prev_v = 0.0, 0.0
        for i, v in enumerate(s):
            t = (i + 1) * sample_s
            if v >= level:
                return prev_t + (level - prev_v) / (v - prev_v) * (t - prev_t) if v != prev_v else t
            prev_t, prev_v = t, v
        return None

    t28, t63 = cross(0.283), cross(0.632)
    if t28 is None or t63 is None:
        return None
    tau = max(0.0, 1.5 * (t63 - t28))
    theta = max(0.0, t63 - tau)
    if theta + tau > LAGS * sample_s * 0.8:
        return None  # slower than the window: not identifiable here
    return LoopModel(gain, theta, tau, 0.0)


class _Moments:
    """Running (forgetting) normal equations of the FIR model over one set of blocks."""

    __slots__ = ("r", "q", "yy", "excitation")

    def __init__(self) -> None:
        self.r = [[0.0] * LAGS for _ in range(LAGS)]
        self.q = [0.0] * LAGS
        self.yy = 0.0
        self.excitation = 0.0

    def add(self, x: list[float], y: float, forget: float) -> None:
        r, q = self.r, self.q
        for i in range(LAGS):
            xi = x[i]
            q[i] = q[i] * forget + xi * y
            row = r[i]
            for j in range(i, LAGS):
                row[j] = row[j] * forget + xi * x[j]
        self.yy = self.yy * forget + y * y
        self.excitation = self.excitation * forget + x[0] * x[0]

    def matrix(self, other: "_Moments | None" = None) -> tuple[list[list[float]], list[float], float]:
        r = [[self.r[min(i, j)][max(i, j)] + (other.r[min(i, j)][max(i, j)] if other else 0.0) for j in range(LAGS)]
             for i in range(LAGS)]
        q = [self.q[i] + (other.q[i] if other else 0.0) for i in range(LAGS)]
        return r, q, self.yy + (other.yy if other else 0.0)


def _fir(r: list[list[float]], q: list[float]) -> list[float] | None:
    ridge = 1e-3 * max(1.0, sum(r[i][i] for i in range(LAGS)) / LAGS)
    return _solve([[r[i][j] + (ridge if i == j else 0.0) for j in range(LAGS)] for i in range(LAGS)], q)


def _explained(h: list[float], r: list[list[float]], q: list[float], yy: float) -> float:
    """Share of ``yy`` that ``h`` removes on the data behind (r, q, yy): 1 - |y - Xh|² / |y|²."""
    if yy <= 0:
        return 0.0
    hrh = sum(h[i] * r[i][j] * h[j] for i in range(LAGS) for j in range(LAGS))
    return (2 * sum(h[i] * q[i] for i in range(LAGS)) - hrh) / yy


@dataclass
class LoopTuner:
    """Learns the battery → grid loop and proposes PI gains; guards against a swinging loop."""

    base: Gains
    sample_s: float = 1.0  # control interval
    gains: Gains | None = None
    model: LoopModel | None = None
    fits: int = 0
    oscillations: int = 0
    signature: str | None = None  # the measuring and steering chain this was learned with (see config_signature)
    learning: bool = True  # gains are learned (self-tuning on); the guard works either way
    _sp: deque = field(default_factory=lambda: deque(maxlen=LAGS))
    _grid_prev: float | None = None
    _sp_prev: float | None = None
    _moments: list = field(default_factory=lambda: [_Moments(), _Moments()])
    _last_solve: float = 0.0
    _u: float | None = None  # what was last really sent to the battery
    _grid_next: float | None = None  # the next point of the fixed sample grid
    _held: tuple | None = None  # (setpoint sent, grid W, valid) of the last step, held until the next
    _obs_t: float | None = None
    # (t, grid W, setpoint W, house W or None, battery known, saturated)
    _err: deque = field(default_factory=lambda: deque(maxlen=3000))
    _last_guard: float = 0.0
    fast_ok: bool = True  # the fast step may be used (the guard turns it off when the loop swings with it)
    fast_trial: bool = False  # it is back, but on trial (a larger threshold) until calm control is proven again
    fast_trips: int = 0
    ceiling: Gains | None = None  # the guard's cap on the gains: a fit does not raise them past it
    stable_s: float = 0.0  # calm, active, measured PI control since the guard last stepped in (not kept over a restart)
    stable_motion_w: float = 0.0
    _stab_t: float | None = None
    _stab_sp: float | None = None
    last_action: str | None = None  # "fast_step_off", "gains_lowered", "fast_step_retry", "fast_step_restored", "gains_released"
    last_action_t: float = 0.0
    last_cause: str | None = None  # why the guard stepped in last: "loop" (proven) or "unknown" (house not known)
    fits_rejected: int = 0  # candidate models the check on the other half turned down

    @property
    def current(self) -> Gains:
        """The learned gains (the configured ones while nothing is learned), within the guard's cap."""
        return _cap(self.gains or self.base, self.ceiling)

    def applied(self) -> Gains:
        """The gains to use: learned when learning, else the configured ones; always within the guard's cap."""
        return self.current if self.learning else _cap(self.base, self.ceiling)

    def fast_threshold(self, configured_w: float) -> float:
        """The fast step's threshold to use for a configured one: 0 (off) while the guard holds it off, larger
        during its trial. Independent of learning."""
        if configured_w <= 0 or not self.fast_ok:
            return 0.0
        return configured_w * (FAST_TRIAL_FACTOR if self.fast_trial else 1.0)

    def reset_signal(self) -> None:
        """Forget the running signal (a gap, or the PI was not in charge)."""
        self._reset_fir()
        self._grid_next = self._held = self._obs_t = None
        self._err.clear()

    def _reset_fir(self) -> None:
        self._sp.clear()
        self._grid_prev = self._sp_prev = None

    def clear(self, keep_safety: bool = True) -> None:
        """Forget what was learned (gains, model, identification). The guard's state (fast step off or on trial,
        the cap on the gains, the trips) stays unless ``keep_safety`` is False."""
        self.gains = self.model = None
        self.fits = self.fits_rejected = 0
        self._moments = [_Moments(), _Moments()]
        self._u = None
        self.reset_signal()
        if not keep_safety:
            self.fast_ok, self.fast_trial, self.fast_trips, self.ceiling = True, False, 0, None
            self.oscillations = 0
            self.last_action, self.last_action_t, self.last_cause = None, 0.0, None
            self.stable_s = self.stable_motion_w = 0.0

    def observe(self, now: float, setpoint_w: float, grid_w: float, in_control: bool, saturated: bool = False,
                battery_w: float | None = None, fast_step: bool = False, *, sent_w: object = _UNSET,
                write_failed: bool = False, measurement_ok: bool = True, grid_t: float | None = None,
                battery_t: float | None = None) -> bool:
        """Feed one control step; True when the gains, the cap or the fast step changed.

        ``setpoint_w``: what the controller asked for; ``sent_w``: what was really written to the battery in this
        step (None: nothing written, the battery keeps the value sent before); ``write_failed``: a write was tried
        and failed (what the battery does is unknown until the next good write). Leaving ``sent_w`` out takes the
        asked setpoint as sent (older callers). ``in_control``: the PI decides (not a plan, test or manual power);
        ``saturated``: the PI is at a limit; ``measurement_ok``: the grid meter is fresh and valid.
        ``battery_w``: the battery's measured power (+ charging), to tell a swinging loop from a pulsing load; the
        house is only taken as grid − battery when ``grid_t`` and ``battery_t`` (the physical moments the two
        values describe: received time minus meter delay) are within ``ALIGN_TOL_S``; otherwise the cause of a
        swing is unknown and the guard acts as for the loop.
        ``fast_step``: the fast step is set up (the guard may turn it off).
        Steps come every ``sample_s``, and in between when a fast meter jumps: the identification resamples them
        onto a fixed grid (its lags are in samples), the guard uses all of them (it works in time).
        """
        changed = False
        verdict = None
        active = in_control and measurement_ok and grid_w is not None
        if active and grid_w is not None:
            house, bat_known = None, battery_w is not None
            if battery_w is not None and grid_t is not None and battery_t is not None and abs(grid_t - battery_t) <= ALIGN_TOL_S:
                house = grid_w - battery_w
            self._err.append((now, grid_w, setpoint_w, house, bat_known, saturated))
            while self._err and self._err[0][0] < now - GUARD_LONG_S:
                self._err.popleft()
            verdict = self._judge_swing(now)
            changed |= self._guard(now, fast_step, verdict)
        else:
            self._err.clear()
        changed |= self._stability(now, active and not saturated, setpoint_w, fast_step, verdict)
        changed |= self._identify(now, setpoint_w, grid_w, active and not saturated, sent_w, write_failed)
        return changed

    # -- identification -------------------------------------------------------------------------------------------

    def _identify(self, now: float, setpoint_w: float, grid_w: float, ok: bool, sent_w: object,
                  write_failed: bool) -> bool:
        if sent_w is _UNSET:
            u: float | None = setpoint_w
        else:
            if write_failed:
                self._u = None  # unknown what the battery does now
            elif sent_w is not None:
                self._u = float(sent_w)  # type: ignore[arg-type]
            u = self._u
        valid = ok and u is not None and grid_w is not None
        step = self.sample_s
        if self._grid_next is None or self._obs_t is None or now - self._obs_t > GAP_SAMPLES * step or now < self._obs_t:
            self._reset_fir()  # a gap (or time going back) breaks the lag structure: start a new grid here
            self._grid_next = now
        while self._grid_next <= now + 1e-9:
            g = self._grid_next
            if now - g <= ON_GRID_S * step or self._held is None:
                self._sample(g, u, grid_w, valid)
            else:
                self._sample(g, *self._held)  # the value going on at that point of the grid
            self._grid_next = g + step
        self._held = (u, grid_w, valid)
        self._obs_t = now
        if now - self._last_solve >= SOLVE_EVERY_S:
            self._last_solve = now
            return self._fit()
        return False

    def _sample(self, g: float, u: float | None, grid_w: float, valid: bool) -> None:
        """One sample of the fixed grid."""
        if not valid or u is None:
            self._reset_fir()
            return
        if self._sp_prev is not None and self._grid_prev is not None:
            dsp = u - self._sp_prev
            dgrid = grid_w - self._grid_prev
            if len(self._sp) == LAGS:
                x = list(self._sp)[::-1]  # x[0] = change one sample ago
                # alternate blocks go to the two halves; each sees every other block, so it forgets twice as fast
                self._moments[int(g // BLOCK_S) % 2].add(x, dgrid, FORGET * FORGET)
            self._sp.append(dsp)
        self._sp_prev, self._grid_prev = u, grid_w

    def _fit(self) -> bool:
        a, b = self._moments
        if a.excitation < MIN_EXCITATION_W2 or b.excitation < MIN_EXCITATION_W2:  # each half on its own
            return False
        r, q, yy = a.matrix(b)
        h = _fir(r, q)
        if h is None:
            return False
        model = step_model(h, self.sample_s)
        if model is None:
            return False
        model.fit = max(0.0, min(1.0, _explained(h, r, q, yy)))
        if model.fit < 0.05:
            return False
        if not self._validated(a, b):
            self.fits_rejected += 1
            return False
        self.model = model
        target = simc(model, self.sample_s)
        g = self.current
        a_ = 0.3 if self.fits else 0.5  # move gradually towards the new gains
        new = Gains(
            g.kp + a_ * (target.kp - g.kp), g.ki + a_ * (target.ki - g.ki), g.settle_s + a_ * (target.settle_s - g.settle_s),
        )
        self.gains = _cap(new, self.ceiling)  # a damping the guard set is not undone by a fit
        self.fits += 1
        return True

    def _validated(self, a: _Moments, b: _Moments) -> bool:
        """The two halves, fitted apart, give the same loop, and each explains the other half."""
        ra, qa, ya = a.matrix()
        rb, qb, yb = b.matrix()
        ha, hb = _fir(ra, qa), _fir(rb, qb)
        if ha is None or hb is None:
            return False
        ma, mb = step_model(ha, self.sample_s), step_model(hb, self.sample_s)
        if ma is None or mb is None:
            return False
        if abs(ma.gain - mb.gain) > VALIDATE_GAIN * max(ma.gain, mb.gain):
            return False
        if abs((ma.dead_time_s + ma.time_constant_s) - (mb.dead_time_s + mb.time_constant_s)) > VALIDATE_TIME_S:
            return False
        return _explained(ha, rb, qb, yb) >= VALIDATE_FIT and _explained(hb, ra, qa, ya) >= VALIDATE_FIT

    # -- oscillation guard ----------------------------------------------------------------------------------------

    @staticmethod
    def _swing(values: list[float], band: float = 120.0, times: list[float] | None = None) -> tuple[int, float]:
        """Crossings of the mean (with a band against noise) and the amplitude of a signal. With ``times``: only
        the crossings of a regular swing count (the half periods alike, see ``GUARD_REGULAR``); house steps at
        random moments are not a swing."""
        mean = sum(values) / len(values)
        crossings, last = 0, 0
        at: list[float] = []
        for k, v in enumerate(values):
            d = v - mean
            if abs(d) < band:
                continue
            sgn = 1 if d > 0 else -1
            if last and sgn != last:
                crossings += 1
                if times is not None:
                    at.append(times[k])
            last = sgn
        amp = (max(values) - min(values)) / 2
        if times is not None and len(at) >= 3:
            half = [b - a for a, b in zip(at, at[1:])]
            m = sum(half) / len(half)
            sd = math.sqrt(sum((h - m) ** 2 for h in half) / len(half))
            if m <= 0 or sd > GUARD_REGULAR * m:
                crossings = 0
        return crossings, amp

    def _judge_swing(self, now: float) -> str | None:
        """None: calm; "unjudged": too little recent data to say; else who drives the swing: "loop", "house" or
        "unknown".

        Swinging: the grid and the setpoint go up and down, at least three full and regular swings, in the last
        half minute or (slower swings) in the last minute and a half. Steps at a limit count too: a controller that
        slams from one limit to the other swings all the same. Who drives it follows from the grid's swing: grid = house +
        battery, so the battery's share of it is cov(battery, grid) / var(grid). A battery that follows a pulsing
        load (an induction hob) has a share of about half; a loop that swings by itself, nearly all of it."""
        judged = False
        for window in (GUARD_WINDOW_S, GUARD_LONG_S):
            e = [x for x in self._err if x[0] >= now - window]
            if len(e) < 10 or e[-1][0] - e[0][0] < 0.8 * window:
                continue
            judged = True
            crossings, amp = self._swing([x[1] for x in e], times=[x[0] for x in e])
            sp_crossings, sp_amp = self._swing([x[2] for x in e])
            if crossings < GUARD_CROSSINGS or amp < 200 or sp_crossings < GUARD_CROSSINGS - 2 or sp_amp < 200:
                continue
            aligned = [x for x in e if x[3] is not None]
            if len(aligned) < ALIGNED_MIN * len(e) or len(aligned) < 10:
                return "unknown"  # the house cannot be told: treat it as the loop
            grid = [x[1] for x in aligned]
            bat = [x[1] - x[3] for x in aligned]
            n = len(aligned)
            mg, mb = sum(grid) / n, sum(bat) / n
            var = sum((g - mg) ** 2 for g in grid)
            share = sum((b - mb) * (g - mg) for b, g in zip(bat, grid)) / var if var > 0 else 0.0
            return "loop" if share >= DRIVER_SHARE else "house"
        return None if judged else "unjudged"

    def _guard(self, now: float, fast_step: bool, verdict: str | None) -> bool:
        """The loop swings (or might, when the house cannot be told): first the fast step goes off (the most
        aggressive part), then the gains go down, a step at a time, until it is calm. The lowered gains become a
        cap a fit cannot lift; a swinging house load is followed, not damped."""
        if verdict not in ("loop", "unknown") or now - self._last_guard < GUARD_COOLDOWN_S:
            return False
        if fast_step and self.fast_ok:
            self.fast_ok = False
            self.fast_trial = False
            self.fast_trips += 1
            self.last_action = "fast_step_off"
        else:
            g = self.applied()
            # only the cap: what was learned stays, and counts again once calm control has lifted it
            self.ceiling = Gains(max(0.05, g.kp * 0.75), max(0.02, g.ki * 0.7), min(20.0, g.settle_s * 1.2))
            self.last_action = "gains_lowered"
        self.last_cause = verdict
        self.oscillations += 1
        self._last_guard = self.last_action_t = now
        self.stable_s = self.stable_motion_w = 0.0
        self._err.clear()
        return True

    def _stability(self, now: float, valid: bool, setpoint_w: float, fast_step: bool, verdict: str | None) -> bool:
        """Count calm, active, measured PI control; what the guard did is undone only on that proof.

        The fast step comes back after ``FAST_RETRY_S`` and ``STABLE_REQUIRED_S`` (doubled per trip) of such
        control in which the controller moved at least ``STABLE_MIN_MOTION_W``, first as a trial (a larger
        threshold); after ``FAST_TRIAL_S`` more of it, in full. Swinging again during the trial turns it off and
        counts as a trip. The guard's cap on the gains goes up a step per proven calm period."""
        dt = 0.0 if self._stab_t is None else max(0.0, min(STABLE_MAX_DT_S, now - self._stab_t))
        self._stab_t = now
        prev_sp, self._stab_sp = self._stab_sp, (setpoint_w if valid else None)
        if not valid or verdict == "unjudged":
            return False  # no proof either way: manual, a plan, at a limit, a measurement gap, just after a gap
        if verdict in ("loop", "unknown"):
            self.stable_s = self.stable_motion_w = 0.0
            return False
        self.stable_s += dt
        if prev_sp is not None:
            self.stable_motion_w += abs(setpoint_w - prev_sp)
        proven = self.stable_motion_w >= STABLE_MIN_MOTION_W
        if (not self.fast_ok and fast_step and self.fast_trips < FAST_MAX_TRIPS
                and now - self.last_action_t >= FAST_RETRY_S
                and self.stable_s >= STABLE_REQUIRED_S * 2 ** max(0, self.fast_trips - 1) and proven):
            self.fast_ok, self.fast_trial = True, True
            self.last_action, self.last_action_t = "fast_step_retry", now
            self.stable_s = self.stable_motion_w = 0.0
            return True
        if self.fast_trial and self.stable_s >= FAST_TRIAL_S and proven:
            self.fast_trial = False
            self.last_action, self.last_action_t = "fast_step_restored", now
            self.stable_s = self.stable_motion_w = 0.0
            return True
        if (self.ceiling is not None and (self.fast_ok or not fast_step or self.fast_trips >= FAST_MAX_TRIPS)
                and not self.fast_trial and self.stable_s >= STABLE_REQUIRED_S and proven):
            c = self.ceiling
            relaxed = Gains(c.kp * CEILING_RELAX, c.ki * CEILING_RELAX, c.settle_s / CEILING_RELAX)
            self.ceiling = None if relaxed.kp >= MAX_KP and relaxed.ki >= MAX_KI else relaxed
            self.last_action, self.last_action_t = "gains_released", now
            self.stable_s = self.stable_motion_w = 0.0
            return True
        return False

    # -- saved state ----------------------------------------------------------------------------------------------

    def to_dict(self) -> dict:
        out: dict = {"fits": self.fits, "oscillations": self.oscillations, "fast_ok": self.fast_ok,
                     "fast_trial": self.fast_trial, "fast_trips": self.fast_trips, "last_action": self.last_action,
                     "last_action_t": self.last_action_t, "last_cause": self.last_cause, "signature": self.signature}
        if self.gains:
            out["gains"] = [self.gains.kp, self.gains.ki, self.gains.settle_s]
        if self.ceiling:
            out["ceiling"] = [self.ceiling.kp, self.ceiling.ki, self.ceiling.settle_s]
        if self.model:
            m = self.model
            out["model"] = [m.gain, m.dead_time_s, m.time_constant_s, m.fit]
        return out

    def restore(self, d: dict | None, strict: bool = False) -> bool:
        """Take saved state back; False (nothing taken) when it was learned with another ``signature``. Saved
        without a signature (older versions): taken unless ``strict``. The proof of calm control is not kept: after
        a restart the fast step and the gains come back only on new proof."""
        d = d or {}
        if not d or not signature_ok(self.signature, d, strict):
            return False
        self.fits = int(d.get("fits", 0))
        self.oscillations = int(d.get("oscillations", 0))
        self.fast_ok = bool(d.get("fast_ok", True))
        self.fast_trial = bool(d.get("fast_trial", False))
        self.fast_trips = int(d.get("fast_trips", 0))
        self.last_action = d.get("last_action")
        self.last_action_t = float(d.get("last_action_t", 0.0))
        self.last_cause = d.get("last_cause")
        if (g := d.get("gains")) and (self.fits or d.get("model")):
            # without a fit they are not learned: older versions stored the guard's lowered gains here too
            self.gains = Gains(*map(float, g))
        if c := d.get("ceiling"):
            self.ceiling = Gains(*map(float, c))
        if m := d.get("model"):
            self.model = LoopModel(*map(float, m))
        return True


@dataclass
class PowerLearner:
    """Running average of a ratio while a device is clearly on and steady.

    For a load the ratio is its power in W (``expected`` = 1); for a charger
    it is the measured power divided by the power the commanded current
    should give, so 0.33 means the car charges on one of three phases.
    """

    lo: float
    hi: float
    min_s: float = 1800.0
    value: float | None = None
    seconds: float = 0.0
    _steady_s: float = 0.0
    _last_expected: float | None = None

    def observe(self, measured: float | None, expected: float, dt: float, settle_s: float = 30.0) -> None:
        if measured is None or expected <= 0 or dt <= 0:
            self._steady_s, self._last_expected = 0.0, None
            return
        if self._last_expected is None or abs(expected - self._last_expected) > 1e-6 * max(1.0, expected):
            self._steady_s = 0.0
        self._last_expected = expected
        self._steady_s += dt
        if self._steady_s < settle_s:
            return
        ratio = measured / expected
        if not self.lo <= ratio <= self.hi:
            return
        w = dt / 600.0  # ~10 minute averaging
        self.value = ratio if self.value is None else self.value + min(1.0, w) * (ratio - self.value)
        self.seconds += dt

    @property
    def ready(self) -> bool:
        return self.value is not None and self.seconds >= self.min_s

    def get(self) -> float | None:
        return self.value if self.ready else None

    def to_dict(self) -> dict:
        return {"value": self.value, "seconds": round(self.seconds)}

    def restore(self, d: dict) -> None:
        self.value = d.get("value")
        self.seconds = float(d.get("seconds", 0.0))
