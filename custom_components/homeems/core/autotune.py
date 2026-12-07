"""Self-tuning: HomeEMS learns how this house really behaves.

Everything here is pure Python and runs in the 1-second control loop, so it
is cheap and safe:

* :class:`LoopTuner` identifies how the grid meter follows the battery
  setpoint (gain, dead time, time constant) from normal operation, without
  test steps, and derives PI gains with the SIMC rules. An oscillation guard
  lowers the gains immediately when the loop starts to swing.
* :class:`BatteryEnergyLearner` measures the energy that goes in and comes out
  per percent of charge, giving the real charge and discharge efficiency.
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
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import math

LAGS = 16  # seconds of step response that are identified
MIN_EXCITATION_W2 = 1.0e5  # weighted sum of squared setpoint changes (W²) before a fit is trusted
SOLVE_EVERY_S = 300.0
FORGET = 0.9995  # per sample: memory of roughly half an hour of operation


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
        kp=min(1.0, max(0.05, kp)),
        ki=min(0.5, max(0.02, ki)),
        settle_s=min(20.0, max(1.0, model.dead_time_s + tau)),
    )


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


@dataclass
class LoopTuner:
    """Learns the battery → grid loop and proposes PI gains."""

    base: Gains
    sample_s: float = 1.0  # control interval
    gains: Gains | None = None
    model: LoopModel | None = None
    fits: int = 0
    oscillations: int = 0
    _sp: deque = field(default_factory=lambda: deque(maxlen=LAGS))
    _grid_prev: float | None = None
    _sp_prev: float | None = None
    _t_prev: float = 0.0
    _r: list[list[float]] = field(default_factory=lambda: [[0.0] * LAGS for _ in range(LAGS)])
    _q: list[float] = field(default_factory=lambda: [0.0] * LAGS)
    _yy: float = 0.0
    _excitation: float = 0.0
    _last_solve: float = 0.0
    _err: deque = field(default_factory=lambda: deque(maxlen=90))
    _last_guard: float = 0.0

    @property
    def current(self) -> Gains:
        return self.gains or self.base

    def reset_signal(self) -> None:
        """Forget the running signal (a gap, or the PI was not in charge)."""
        self._sp.clear()
        self._grid_prev = self._sp_prev = None
        self._err.clear()

    def observe(self, now: float, setpoint_w: float, grid_w: float, in_control: bool, saturated: bool = False) -> bool:
        """Feed one control step; True when the gains changed."""
        if self._t_prev and not 0.5 * self.sample_s <= now - self._t_prev <= 2.5 * self.sample_s:
            self.reset_signal()  # irregular sampling breaks the lag structure
        self._t_prev = now
        changed = False
        if self._sp_prev is not None and self._grid_prev is not None:
            dsp = setpoint_w - self._sp_prev
            dgrid = grid_w - self._grid_prev
            if len(self._sp) == LAGS:
                x = list(self._sp)[::-1]  # x[0] = change one tick ago
                r, q = self._r, self._q
                for i in range(LAGS):
                    xi = x[i]
                    q[i] = q[i] * FORGET + xi * dgrid
                    row = r[i]
                    for j in range(i, LAGS):
                        row[j] = row[j] * FORGET + xi * x[j]
                self._yy = self._yy * FORGET + dgrid * dgrid
                self._excitation = self._excitation * FORGET + x[0] * x[0]
            self._sp.append(dsp)
        self._sp_prev, self._grid_prev = setpoint_w, grid_w
        if in_control and not saturated:
            self._err.append(grid_w)
            changed |= self._guard(now)
        else:
            self._err.clear()
        if now - self._last_solve >= SOLVE_EVERY_S:
            self._last_solve = now
            changed |= self._fit()
        return changed

    def _guard(self, now: float) -> bool:
        """Sustained swinging around the target: lower the gains at once."""
        e = list(self._err)
        if len(e) < 60 or now - self._last_guard < 120:
            return False
        mean = sum(e) / len(e)
        crossings, last = 0, 0
        for v in e:
            d = v - mean
            if abs(d) < 120:
                continue
            sgn = 1 if d > 0 else -1
            if last and sgn != last:
                crossings += 1
            last = sgn
        amp = (max(e) - min(e)) / 2
        if crossings >= 10 and amp >= 200:
            g = self.current
            self.gains = Gains(max(0.05, g.kp * 0.75), max(0.02, g.ki * 0.7), min(20.0, g.settle_s * 1.2))
            self.oscillations += 1
            self._last_guard = now
            self._err.clear()
            return True
        return False

    def _fit(self) -> bool:
        if self._excitation < MIN_EXCITATION_W2:
            return False
        n = LAGS
        ridge = 1e-3 * max(1.0, sum(self._r[i][i] for i in range(n)) / n)
        a = [[(self._r[min(i, j)][max(i, j)]) + (ridge if i == j else 0.0) for j in range(n)] for i in range(n)]
        h = _solve(a, self._q)
        if h is None:
            return False
        model = step_model(h, self.sample_s)
        if model is None:
            return False
        explained = sum(h[i] * self._q[i] for i in range(n))
        model.fit = max(0.0, min(1.0, explained / self._yy)) if self._yy > 0 else 0.0
        if model.fit < 0.05:
            return False
        self.model = model
        target = simc(model, self.sample_s)
        g = self.current
        a_ = 0.3 if self.fits else 0.5  # move gradually towards the new gains
        self.gains = Gains(
            g.kp + a_ * (target.kp - g.kp), g.ki + a_ * (target.ki - g.ki), g.settle_s + a_ * (target.settle_s - g.settle_s),
        )
        self.fits += 1
        return True

    def to_dict(self) -> dict:
        out: dict = {"fits": self.fits, "oscillations": self.oscillations}
        if self.gains:
            out["gains"] = [self.gains.kp, self.gains.ki, self.gains.settle_s]
        if self.model:
            m = self.model
            out["model"] = [m.gain, m.dead_time_s, m.time_constant_s, m.fit]
        return out

    def restore(self, d: dict) -> None:
        self.fits = int(d.get("fits", 0))
        self.oscillations = int(d.get("oscillations", 0))
        if g := d.get("gains"):
            self.gains = Gains(*map(float, g))
        if m := d.get("model"):
            self.model = LoopModel(*map(float, m))


@dataclass
class BatteryEnergyLearner:
    """Energy in and out per percent of charge, measured between SOC changes.

    A run starts at the moment the SOC value changes and ends at a later SOC
    change in the same direction, at least ``min_delta`` percent further, so
    the integer SOC of most batteries does not bias the result.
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

    def observe(self, soc: float | None, power_w: float | None, dt: float) -> None:
        if soc is None or power_w is None or dt <= 0:
            return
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
            self._energy += abs(power_w) * dt / 3_600_000
        if self._soc is not None and soc != self._soc:
            if self._start_soc is None:
                if direction:
                    self._start_soc, self._dir, self._energy = soc, direction, 0.0
            elif (soc - self._start_soc) * self._dir >= self.min_delta:
                self._finish(abs(soc - self._start_soc))
                self._start_soc, self._energy = soc, 0.0
            elif (soc - self._start_soc) * self._dir < 0:
                self._abort()
        self._soc = soc

    def _abort(self) -> None:
        self._start_soc, self._dir, self._energy = None, 0, 0.0

    def _finish(self, delta: float) -> None:
        per = self._energy / delta
        if self._dir > 0:
            self.charge_kwh_per_pct = per if self.charge_kwh_per_pct is None else 0.75 * self.charge_kwh_per_pct + 0.25 * per
            self.charge_runs += 1
        else:
            self.discharge_kwh_per_pct = per if self.discharge_kwh_per_pct is None else 0.75 * self.discharge_kwh_per_pct + 0.25 * per
            self.discharge_runs += 1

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
                "charge_runs": self.charge_runs, "discharge_runs": self.discharge_runs}

    def restore(self, d: dict) -> None:
        self.charge_kwh_per_pct = d.get("charge")
        self.discharge_kwh_per_pct = d.get("discharge")
        self.charge_runs = int(d.get("charge_runs", 0))
        self.discharge_runs = int(d.get("discharge_runs", 0))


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
