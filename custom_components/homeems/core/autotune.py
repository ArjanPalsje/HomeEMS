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
* :class:`BatteryEnergyLearner` measures the energy that goes in and comes out
  per percent of charge, giving the real charge and discharge efficiency, and
  how that efficiency depends on the power (:class:`LossFit`).
* :class:`PowerLearner` learns the real power of a device while it runs
  (flexible loads) and the real power per ampere of a charger (e.g. a car
  that charges on one phase of a three-phase charger).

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
            self.gains = Gains(max(0.05, g.kp * 0.75), max(0.02, g.ki * 0.7), min(20.0, g.settle_s * 1.2))
            self.ceiling = self.gains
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
        if g := d.get("gains"):
            self.gains = Gains(*map(float, g))
        if c := d.get("ceiling"):
            self.ceiling = Gains(*map(float, c))
        if m := d.get("model"):
            self.model = LoopModel(*map(float, m))
        return True


@dataclass
class LossFit:
    """Battery losses as a function of power, fitted over whole charge or discharge runs.

    The loss power of a converter and its battery is well described by
    ``a + b*P + c*P**2`` (P in kW): a fixed part (electronics), a part that
    scales with the power (switching) and a resistive part. Over a run with
    duration ``T`` (h, while the battery runs), energy ``E`` (kWh, measured)
    and ``Q`` = the integral of P**2 (kW**2 h) the loss is ``a*T + b*E + c*Q``,
    and the loss itself follows from the SOC change: for charging it is the
    energy put in minus the energy stored, for discharging the energy taken
    out of storage minus the energy delivered. That is linear in (a, b, c), so
    least squares over the runs gives them, also when the power varies within
    a run. Older runs count less (``decay`` per run), so the fit follows an
    ageing battery.

    With runs at only one power the three terms cannot be told apart; a mild
    pull towards a constant efficiency (only ``b``) then keeps the answer
    sensible, and the curve is only used within the range of powers seen.
    """

    decay: float = 0.97
    xtx: list[list[float]] = field(default_factory=lambda: [[0.0] * 3 for _ in range(3)])
    xe: list[float] = field(default_factory=lambda: [0.0] * 3)  # sum of x * E
    xd: list[float] = field(default_factory=lambda: [0.0] * 3)  # sum of x * SOC change (%)
    weight: float = 0.0
    runs: int = 0
    powers: list[float] = field(default_factory=list)  # mean power (W) of the last runs

    def add(self, t_h: float, e_kwh: float, q: float, delta_pct: float) -> None:
        if t_h <= 0 or e_kwh <= 0:
            return
        x = (t_h, e_kwh, q)
        k = self.decay
        for i in range(3):
            self.xe[i] = k * self.xe[i] + x[i] * e_kwh
            self.xd[i] = k * self.xd[i] + x[i] * delta_pct
            for j in range(3):
                self.xtx[i][j] = k * self.xtx[i][j] + x[i] * x[j]
        self.weight = k * self.weight + 1.0
        self.runs += 1
        self.powers = (self.powers + [e_kwh / t_h * 1000])[-30:]

    def coefficients(self, kwh_per_pct: float, charging: bool, min_runs: int = 3) -> tuple[float, float, float] | None:
        """(a kW, b, c 1/kW) for a battery that stores ``kwh_per_pct`` per percent, or None while learning."""
        if self.runs < min_runs or self.weight <= 0 or kwh_per_pct <= 0:
            return None
        sign = 1.0 if charging else -1.0  # loss = E - stored (charging) or stored - E (discharging)
        xy = [sign * (self.xe[i] - kwh_per_pct * self.xd[i]) for i in range(3)]
        b0 = min(0.3, max(0.0, xy[1] / self.xtx[1][1])) if self.xtx[1][1] > 0 else 0.05
        # a pull of about one run's weight towards (0, b0, 0): weak for b, so a constant efficiency is preferred
        lam = [k * self.xtx[i][i] / self.weight for i, k in enumerate((1.0, 0.2, 1.0))]
        prior = (0.0, b0, 0.0)
        a = [[self.xtx[i][j] + (lam[i] if i == j else 0.0) for j in range(3)] for i in range(3)]
        r = [xy[i] + lam[i] * prior[i] for i in range(3)]
        best, best_j = None, math.inf
        for mask in range(1, 8):  # all non-negative solutions with some terms fixed at zero: take the best
            idx = [i for i in range(3) if mask >> i & 1]
            sol = _solve([[a[i][j] for j in idx] for i in idx], [r[i] for i in idx])
            if sol is None or any(v < -1e-12 for v in sol):
                continue
            th = [0.0, 0.0, 0.0]
            for i, v in zip(idx, sol):
                th[i] = max(0.0, v)
            j = sum(th[i] * a[i][k] * th[k] for i in range(3) for k in range(3)) - 2 * sum(th[i] * r[i] for i in range(3))
            if j < best_j:
                best, best_j = th, j
        return (best[0], best[1], best[2]) if best else None

    def curve(self, kwh_per_pct: float, charging: bool, points: int = 6,
              clamp: bool = True) -> list[tuple[float, float]] | None:
        """Efficiency at the measured power, over the range of powers seen: [(W, efficiency), ...]. Unclamped it
        may pass 100%: against a capacity that is a little off, one direction looks too good, the other too bad."""
        co = self.coefficients(kwh_per_pct, charging)
        if co is None or not self.powers:
            return None
        a, b, c = co
        lo, hi = min(self.powers), max(self.powers)
        if hi - lo < 50:
            lo, hi = lo * 0.9, hi * 1.1
        out: list[tuple[float, float]] = []
        for k in range(points):
            p = (lo + (hi - lo) * k / (points - 1)) / 1000
            loss = a + b * p + c * p * p
            eta = (p - loss) / p if charging else p / (p + loss)
            out.append((round(p * 1000), min(1.0, max(0.5, eta)) if clamp else min(2.0, max(0.25, eta))))
        return out

    def to_dict(self) -> dict:
        return {"xtx": self.xtx, "xe": self.xe, "xd": self.xd, "weight": self.weight, "runs": self.runs, "powers": self.powers}

    @classmethod
    def from_dict(cls, d: dict | None) -> "LossFit":
        f = cls()
        if not d:
            return f
        try:
            f.xtx = [[float(v) for v in row] for row in d["xtx"]][:3]
            f.xe, f.xd = [float(v) for v in d["xe"]][:3], [float(v) for v in d["xd"]][:3]
            f.weight, f.runs = float(d.get("weight", 0)), int(d.get("runs", 0))
            f.powers = [float(v) for v in d.get("powers", [])][-30:]
        except (KeyError, TypeError, ValueError, IndexError):
            return cls()
        return f


def hold_merge(*series: list[tuple[float, float | None]]) -> list[tuple[float, list[float | None]]]:
    """Merge time series of (ts, value) into (ts, [value of each series]) at every change, holding values."""
    times = sorted({t for ser in series for t, _v in ser})
    idx = [0] * len(series)
    cur: list[float | None] = [None] * len(series)
    out = []
    for t in times:
        for k, ser in enumerate(series):
            while idx[k] < len(ser) and ser[idx[k]][0] <= t:
                cur[k] = ser[idx[k]][1]
                idx[k] += 1
        out.append((t, cur[:]))
    return out


def fits_from_history(soc: list[tuple[float, float | None]], power: list[tuple[float, float | None]],
                      min_delta: float = 8.0, max_gap_s: float = 900.0) -> "BatteryEnergyLearner":
    """Replay recorded SOC and battery power (+ = charging) through a fresh learner.

    Used once, so the power-dependent efficiency is known from the start instead
    of after days of new runs. A gap without data ends the run that was going on.
    """
    learner = BatteryEnergyLearner(min_delta=min_delta)
    rows = hold_merge(soc, power)
    for (t0, (_s0, p0)), (t1, (s1, _p1)) in zip(rows, rows[1:]):
        dt = t1 - t0
        if p0 is None or s1 is None or dt > max_gap_s:
            learner._abort()
            learner._soc = s1
            continue
        learner.observe(s1, p0, dt)
    return learner


@dataclass
class BatteryEnergyLearner:
    """Energy in and out per percent of charge, measured between SOC changes.

    A run starts at the moment the SOC value changes and ends at a later SOC
    change in the same direction, at least ``min_delta`` percent further, so
    the integer SOC of most batteries does not bias the result. Each run also
    feeds a :class:`LossFit`, which gives the efficiency as a function of power.
    """

    min_delta: float = 8.0
    charge_kwh_per_pct: float | None = None
    discharge_kwh_per_pct: float | None = None
    charge_runs: int = 0
    discharge_runs: int = 0
    _soc: float | None = None
    _start_soc: float | None = None
    _dir: int = 0
    _energy: float = 0.0
    _idle_s: float = 0.0
    _t_h: float = 0.0
    _q: float = 0.0
    charge_fit: LossFit = field(default_factory=LossFit)
    discharge_fit: LossFit = field(default_factory=LossFit)
    # runs measured with a smart plug's energy meter (AC, at the socket), and when the learned values were last wiped
    meter_runs: int = 0
    reset_at: float = 0.0
    _meter0: float | None = None
    counter_runs: int = 0  # runs measured with the battery's own energy counters
    _cnt0: float | None = None
    _cnt_now: tuple = (None, None)
    last_run: dict | None = None  # the last finished run (not stored): to show what a test measured

    def progress(self) -> dict:
        """The run in progress: waiting for the first change of the state of charge, or how far it is."""
        if self._start_soc is None:
            return {"running": False, "soc": self._soc, "target": self.min_delta}
        return {"running": True, "dir": self._dir, "start_soc": self._start_soc, "soc": self._soc,
                "target": self.min_delta, "kwh": round(self._energy, 4), "min": round(self._t_h * 60, 1)}

    def observe(self, soc: float | None, power_w: float | None, dt: float,
                ac_w: float | None = None, ac_kwh: float | None = None,
                in_kwh: float | None = None, out_kwh: float | None = None) -> None:
        """``power_w``: the battery's own power (+ charging), which gives the direction. With a smart plug in front
        of it, ``ac_w`` (its power, either sign) and ``ac_kwh`` (its energy meter) measure the energy instead;
        without its meter, the battery's own counters of energy charged (``in_kwh``) and discharged (``out_kwh``)
        do, which beats adding up the power."""
        if soc is None or power_w is None or dt <= 0:
            return
        self._cnt_now = (in_kwh, out_kwh)
        flow_w = abs(ac_w) if ac_w is not None else abs(power_w)
        direction = 1 if power_w > 100 else -1 if power_w < -100 else 0
        if direction == 0:
            self._idle_s += dt
            if self._idle_s > 900:
                self._abort()
        else:
            self._idle_s = 0.0
        if self._dir and direction and direction != self._dir:
            self._abort()
        if self._start_soc is not None:
            self._energy += flow_w * dt / 3_600_000
            if direction:
                self._t_h += dt / 3600
                self._q += (flow_w / 1000) ** 2 * dt / 3600
        if self._soc is not None and soc != self._soc:
            if self._start_soc is None:
                if direction:
                    self._start_soc, self._dir, self._energy, self._t_h, self._q = soc, direction, 0.0, 0.0, 0.0
                    self._meter0, self._cnt0 = ac_kwh, self._counter()
            elif (soc - self._start_soc) * self._dir >= self.min_delta:
                self._finish(abs(soc - self._start_soc), ac_kwh, self._counter())
                self._start_soc, self._energy, self._t_h, self._q = soc, 0.0, 0.0, 0.0
                self._meter0, self._cnt0 = ac_kwh, self._counter()
            elif (soc - self._start_soc) * self._dir < 0:
                self._abort()
        self._soc = soc

    def restart(self) -> None:
        """Forget the run in progress: the next run starts at the next change of the state of charge."""
        self._abort()

    def forget(self, now: float) -> None:
        """Wipe what was learned (after a test gone wrong, or a new battery); history before ``now`` no longer counts."""
        self.charge_kwh_per_pct = self.discharge_kwh_per_pct = None
        self.charge_runs = self.discharge_runs = self.meter_runs = self.counter_runs = 0
        self.charge_fit, self.discharge_fit = LossFit(), LossFit()
        self.reset_at = now
        self._abort()

    def _counter(self) -> float | None:
        """The battery's own counter for the direction of the run in progress."""
        c = self._cnt_now
        return c[0] if self._dir > 0 else c[1] if self._dir < 0 else None

    def _abort(self) -> None:
        self._start_soc, self._dir, self._energy, self._t_h, self._q = None, 0, 0.0, 0.0, 0.0
        self._meter0 = self._cnt0 = None

    def _finish(self, delta: float, ac_kwh: float | None = None, cnt: float | None = None) -> None:
        # the plug's energy meter counts what really went through the socket: trust it over the summed power,
        # unless it is far off (a meter that only counts one way, or was reset); else the battery's own counter
        source = None
        for start, end, kind in ((self._meter0, ac_kwh, "meter"), (self._cnt0, cnt, "counter")):
            if start is None or end is None:
                continue
            metered = end - start
            if self._energy > 0 and 0.6 * self._energy <= metered <= 1.4 * self._energy:
                self._energy, source = metered, kind
                break
        if source == "meter":
            self.meter_runs += 1
        elif source == "counter":
            self.counter_runs += 1
        per = self._energy / delta
        self.last_run = {"dir": self._dir, "delta": delta, "kwh": round(self._energy, 4), "h": round(self._t_h, 4),
                         "w": round(self._energy / self._t_h * 1000) if self._t_h > 0 else None,
                         "kwh_per_pct": per, "meter": source == "meter", "source": source or "power"}
        if self._dir > 0:
            self.charge_kwh_per_pct = per if self.charge_kwh_per_pct is None else 0.75 * self.charge_kwh_per_pct + 0.25 * per
            self.charge_runs += 1
            self.charge_fit.add(self._t_h, self._energy, self._q, delta)
        else:
            self.discharge_kwh_per_pct = per if self.discharge_kwh_per_pct is None else 0.75 * self.discharge_kwh_per_pct + 0.25 * per
            self.discharge_runs += 1
            self.discharge_fit.add(self._t_h, self._energy, self._q, delta)

    def curves(self, capacity_kwh: float,
               clamp: bool = True) -> tuple[list[tuple[float, float]] | None, list[tuple[float, float]] | None]:
        """(charge, discharge) efficiency against the measured power, or None while still learning. Only their
        product, the round trip, is sure: the split hangs on the capacity."""
        pct = capacity_kwh / 100 if capacity_kwh > 0 else 0.0
        if not pct:
            return None, None
        return self.charge_fit.curve(pct, True, clamp=clamp), self.discharge_fit.curve(pct, False, clamp=clamp)

    def efficiencies(self, capacity_kwh: float, min_runs: int = 3) -> tuple[float | None, float | None]:
        """(charge, discharge) efficiency against the nominal capacity, or None while still learning."""
        pct = capacity_kwh / 100 if capacity_kwh > 0 else 0.0
        ch = dis = None
        if pct and self.charge_kwh_per_pct and self.charge_runs >= min_runs:
            ch = min(1.0, max(0.7, pct / self.charge_kwh_per_pct))
        if pct and self.discharge_kwh_per_pct and self.discharge_runs >= min_runs:
            dis = min(1.0, max(0.7, self.discharge_kwh_per_pct / pct))
        return ch, dis

    def to_dict(self) -> dict:
        return {"charge": self.charge_kwh_per_pct, "discharge": self.discharge_kwh_per_pct,
                "charge_runs": self.charge_runs, "discharge_runs": self.discharge_runs,
                "meter_runs": self.meter_runs, "counter_runs": self.counter_runs, "reset_at": self.reset_at,
                "charge_fit": self.charge_fit.to_dict(), "discharge_fit": self.discharge_fit.to_dict()}

    def restore(self, d: dict) -> None:
        self.charge_kwh_per_pct = d.get("charge")
        self.discharge_kwh_per_pct = d.get("discharge")
        self.charge_runs = int(d.get("charge_runs", 0))
        self.discharge_runs = int(d.get("discharge_runs", 0))
        self.meter_runs = int(d.get("meter_runs", 0))
        self.counter_runs = int(d.get("counter_runs", 0))
        self.reset_at = float(d.get("reset_at", 0.0))
        self.charge_fit = LossFit.from_dict(d.get("charge_fit"))
        self.discharge_fit = LossFit.from_dict(d.get("discharge_fit"))


RT_CLOSE_PCT = 3.0  # a cycle closes back within this many percent of the state of charge it began at
RT_MIN_CYCLE = 0.5  # ... once at least this share of the capacity went in and came out
RT_MAX_CYCLE = 4.0  # a cycle that never comes back after this many capacities in starts again


@dataclass
class PlugDirectionCheck:
    """Does the smart plug in front of the battery see the power going back out of it?

    Many plugs only measure power flowing into a device: when the battery discharges through them they show
    nothing, or the same power as positive. Then they cannot measure what comes out, and the battery is measured
    on its own. Compared with the battery's own power: charging, the plug should show about the same power;
    discharging, about the same power as negative. Judged over at least ``NEED_S`` of each, as the share of time
    the two agree; the oldest time counts less after ``CAP_S``, so a plug set up again is judged again.
    """

    MIN_W = 150.0  # below this the two are too close to the plug's own use and their noise
    NEED_S = 600.0
    CAP_S = 3600.0

    def __init__(self) -> None:
        self.secs = [0.0, 0.0, 0.0, 0.0]  # charging agrees / not, discharging agrees / not
        self.status = "unknown"  # unknown, ok, one_way

    def observe(self, battery_w: float | None, plug_w: float | None, dt: float) -> bool:
        """One tick; True when the verdict changed."""
        if battery_w is None or plug_w is None or not 0 < dt < 10 or abs(battery_w) < self.MIN_W:
            return False
        ok = 0.5 <= plug_w / battery_w <= 1.6  # same sign, about the same size (the conversion loss between)
        base = 0 if battery_w > 0 else 2
        self.secs[base + (0 if ok else 1)] += dt
        tot = self.secs[base] + self.secs[base + 1]
        if tot > self.CAP_S:
            self.secs[base] *= self.CAP_S / tot
            self.secs[base + 1] *= self.CAP_S / tot
        old = self.status
        c_tot, d_tot = self.secs[0] + self.secs[1], self.secs[2] + self.secs[3]
        if c_tot >= self.NEED_S and d_tot >= self.NEED_S:
            c_ok, d_ok = self.secs[0] / c_tot, self.secs[2] / d_tot
            if d_ok >= 0.6:
                self.status = "ok"
            elif c_ok >= 0.6 and d_ok <= 0.2:
                self.status = "one_way"  # right while charging, not while discharging: it misses the way out
        return self.status != old

    def to_dict(self) -> dict:
        return {"secs": [round(v, 1) for v in self.secs], "status": self.status}

    def restore(self, d: dict) -> None:
        secs = d.get("secs")
        if isinstance(secs, list) and len(secs) == 4:
            self.secs = [float(v) for v in secs]
        if d.get("status") in ("unknown", "ok", "one_way"):
            self.status = d["status"]


class RoundTripLearner:
    """The round trip (energy out against energy in) measured with energy meters: a smart plug in front of the
    battery, else the battery's own counters of energy charged and discharged.

    It measures over whole cycles: a cycle closes when the battery is back at about the state of charge it began
    with, after at least half its capacity went in and came out. The state of charge only says when, and corrects
    for the little that is still stored: a percent off weighs little against a whole cycle. The planner takes the
    level of the efficiency from this, the shape against power from the runs.
    """

    source: str | None = None  # "plug" or "counter"
    roundtrip: float | None = None
    cycles: int = 0
    last: dict | None = None  # the last closed cycle
    e_in: float = 0.0  # the open cycle (kWh)
    e_out: float = 0.0
    _soc0: float | None = None
    _prev: tuple | None = None  # the last (in, out) readings

    def observe(self, soc: float | None, capacity_kwh: float | None, in_kwh: float | None, out_kwh: float | None,
                source: str) -> None:
        """Cumulative energy in and out (kWh) by ``source``, and the state of charge."""
        if source != self.source:
            if self.source is not None:
                self.roundtrip, self.cycles, self.last = None, 0, None  # another meter: measure again
            self.source = source
            self._restart(soc)
            self._prev = None
        if in_kwh is None or out_kwh is None or soc is None or not capacity_kwh:
            self._prev = None
            return
        prev, self._prev = self._prev, (in_kwh, out_kwh)
        if prev is None:
            if self._soc0 is None:
                self._restart(soc)
            return
        d_in, d_out = in_kwh - prev[0], out_kwh - prev[1]
        if not (0 <= d_in < capacity_kwh and 0 <= d_out < capacity_kwh):
            return  # a meter that was reset or jumped
        if self._soc0 is None:
            self._restart(soc)
            return
        self.e_in += d_in
        self.e_out += d_out
        if self.e_in > RT_MAX_CYCLE * capacity_kwh:
            self._restart(soc)
            return
        need = RT_MIN_CYCLE * capacity_kwh
        if self.e_in >= need and self.e_out >= need and abs(soc - self._soc0) <= RT_CLOSE_PCT:
            stored = (soc - self._soc0) / 100 * capacity_kwh  # still in the battery, compared with the start
            eta_in = (self.roundtrip or 0.9) ** 0.5
            used = self.e_in - stored / eta_in
            if used > 0:
                rt = self.e_out / used
                if 0.5 <= rt <= 1.0:
                    self.roundtrip = rt if self.roundtrip is None else 0.7 * self.roundtrip + 0.3 * rt
                    self.cycles += 1
                    self.last = {"in_kwh": round(self.e_in, 3), "out_kwh": round(self.e_out, 3),
                                 "stored_kwh": round(stored, 3), "roundtrip": round(rt, 4)}
            self._restart(soc)

    def _restart(self, soc: float | None) -> None:
        self.e_in = self.e_out = 0.0
        self._soc0 = soc

    def forget(self) -> None:
        self.roundtrip, self.cycles, self.last = None, 0, None
        self._restart(None)
        self._prev = None

    def to_dict(self) -> dict:
        return {"source": self.source, "roundtrip": self.roundtrip, "cycles": self.cycles, "last": self.last}

    def restore(self, d: dict) -> None:
        self.source = d.get("source")
        rt = d.get("roundtrip")
        self.roundtrip = float(rt) if rt is not None else None
        self.cycles = int(d.get("cycles", 0))
        self.last = d.get("last")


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


def nearest_phases(ratio: float, phases: int) -> int:
    """Number of phases a measured power ratio points to (1..phases)."""
    return max(1, min(phases, round(ratio * phases))) if math.isfinite(ratio) else phases
