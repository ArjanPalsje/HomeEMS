"""Checks of the sensors HomeEMS relies on: sign, unit and speed, judged from how they behave.

Most mistakes in a setup are a sensor with the wrong sign (import or charging
shown negative), the wrong unit (kW where W is expected) or a meter that is too
slow. Each check below watches a moment where the answer is clear and gives a
verdict only after several such moments:

* :class:`GridResponseCheck`: when the battery steps on its own (a fixed power
  from the plan or a test, not the control loop reacting to the house), the grid
  meter should move by about the same power, in the same direction (charging
  draws from the grid). Gives the sign, the scale (a meter on one phase only, or
  kW as W) and how long the meter takes to show it;
* :class:`BatterySignCheck`: charging should raise the state of charge, and the
  energy per percent should be about a hundredth of the capacity (else the power
  is in another unit);
* :class:`SetpointCheck`: after a step of the setpoint the battery should move
  the same way (else the setpoint works the other way round), and how fast;
* :class:`ChargerCheck`: a charger at a known current should show about that
  power, positive.

The verdicts are ``None`` (not yet judged), ``"ok"`` or a problem code. Pure
logic; the runtime feeds them and turns problems into repair notices.
"""

from __future__ import annotations

FORGET = 0.995  # per qualifying sample: the oldest evidence counts less, so a fixed sensor is judged again


class GridResponseCheck:
    """Does the grid meter see the battery, with the right sign and scale, and how fast?"""

    LAGS = (5, 10, 20, 40, 80, 120, 180)  # seconds between the two readings compared
    MIN_STEP_W = 250.0
    NEED_STEPS = 3

    def __init__(self) -> None:
        self._hist: dict[int, tuple[float, float, bool]] = {}  # second -> (battery W, grid W, open loop)
        self.sxy = {lag: 0.0 for lag in self.LAGS}
        self.sxx = {lag: 0.0 for lag in self.LAGS}
        self.steps = 0
        self._in_step = False

    def observe(self, now: float, battery_w: float | None, grid_w: float | None, open_loop: bool) -> None:
        """``open_loop``: the battery follows a fixed power now, not the control loop (which reacts to the grid
        and so would hide the meter's answer)."""
        if battery_w is None or grid_w is None:
            return
        sec = int(now)
        self._hist[sec] = (battery_w, grid_w, open_loop)
        for k in [k for k in self._hist if k < sec - max(self.LAGS) - 5]:
            del self._hist[k]
        if not open_loop:
            self._in_step = False
            return
        short = self._at(sec - self.LAGS[0])
        stepping = short is not None and abs(battery_w - short[0]) >= self.MIN_STEP_W
        if stepping and not self._in_step:
            self.steps += 1
        self._in_step = stepping
        for lag in self.LAGS:
            then = self._at(sec - lag)
            if then is None:
                continue
            d_b, d_g = battery_w - then[0], grid_w - then[1]
            if abs(d_b) < self.MIN_STEP_W:
                continue
            self.sxy[lag] = self.sxy[lag] * FORGET + d_b * d_g
            self.sxx[lag] = self.sxx[lag] * FORGET + d_b * d_b

    def _at(self, sec: int) -> tuple[float, float, bool] | None:
        for k in (sec, sec - 1, sec + 1):
            if k in self._hist:
                return self._hist[k]
        return None

    def slopes(self) -> dict[int, float]:
        return {lag: self.sxy[lag] / self.sxx[lag] for lag in self.LAGS if self.sxx[lag] > 0}

    def verdict(self) -> tuple[str | None, dict]:
        sl = self.slopes()
        if self.steps < self.NEED_STEPS or not sl:
            return None, {}
        best = max(sl, key=lambda lag: abs(sl[lag]))
        s = sl[best]
        detail = {"ratio": round(s, 3)}
        # a meter that shows a step only after a while: the longer the gap compared, the more of it is seen. Still
        # rising at the longest gap means slow (its scale is not known yet), not a meter that sees only part
        mid, last = sl.get(40), sl.get(self.LAGS[-1])
        if mid is not None and last is not None and last > 0.15 and last > 1.3 * max(mid, 0.0) and s < 0.6:
            detail["delay_s"] = self.LAGS[-1]
            return "grid_slow", detail
        if abs(s) < 0.15:
            return "grid_blind", detail  # does not see the battery (another phase, another meter, kW as W)
        if s < 0:
            return "grid_sign", detail
        if s < 0.6:
            return "grid_part", detail  # sees only part of it: e.g. one phase of three
        if s > 1.6:
            return "grid_scale", detail
        lag = min(lag for lag in self.LAGS if lag in sl and sl[lag] >= 0.6 * s)
        detail["delay_s"] = lag
        return ("grid_slow" if lag >= 40 else "ok"), detail

    def to_dict(self) -> dict:
        return {"sxy": [self.sxy[k] for k in self.LAGS], "sxx": [self.sxx[k] for k in self.LAGS], "steps": self.steps}

    def restore(self, d: dict) -> None:
        if len(d.get("sxy") or []) == len(self.LAGS) and len(d.get("sxx") or []) == len(self.LAGS):
            self.sxy = dict(zip(self.LAGS, map(float, d["sxy"])))
            self.sxx = dict(zip(self.LAGS, map(float, d["sxx"])))
        self.steps = int(d.get("steps", 0))


class BatterySignCheck:
    """Does the battery's power have the right sign (charging +) and unit (W)?"""

    MIN_W = 150.0
    NEED = 6

    def __init__(self) -> None:
        self.agree = 0.0
        self.disagree = 0.0
        self.kwh = 0.0  # energy and percents over the changes counted: kWh per percent
        self.pct = 0.0
        self._soc: float | None = None
        self._e = 0.0  # signed energy since the last change of the state of charge
        self._t = 0.0

    def observe(self, soc: float | None, power_w: float | None, dt: float) -> None:
        if soc is None or power_w is None or not 0 < dt < 10:
            return
        self._e += power_w * dt / 3_600_000
        self._t += dt
        if self._soc is None:
            self._soc = soc
            self._e = self._t = 0.0
            return
        if soc == self._soc:
            return
        d = soc - self._soc
        mean_w = self._e / self._t * 3_600_000 if self._t > 0 else 0.0
        if abs(mean_w) >= self.MIN_W and abs(d) <= 3:
            if (mean_w > 0) == (d > 0):
                self.agree = self.agree * 0.97 + 1
            else:
                self.disagree = self.disagree * 0.97 + 1
            self.kwh = self.kwh * 0.97 + abs(self._e)
            self.pct = self.pct * 0.97 + abs(d)
        self._soc = soc
        self._e = self._t = 0.0

    def verdict(self, capacity_kwh: float | None) -> tuple[str | None, dict]:
        n = self.agree + self.disagree
        if n < self.NEED:
            return None, {}
        if self.disagree / n >= 0.75:
            return "battery_sign", {}
        if self.agree / n < 0.75:
            return None, {}
        if capacity_kwh and self.pct > 0:
            ratio = self.kwh / self.pct / (capacity_kwh / 100)
            if not 0.2 <= ratio <= 5:
                return "battery_unit", {"ratio": round(ratio, 4)}
        return "ok", {}

    def to_dict(self) -> dict:
        return {"agree": self.agree, "disagree": self.disagree, "kwh": self.kwh, "pct": self.pct}

    def restore(self, d: dict) -> None:
        for k in ("agree", "disagree", "kwh", "pct"):
            setattr(self, k, float(d.get(k, 0.0)))


class SetpointCheck:
    """After a step of a fixed setpoint, does the battery follow the same way, and how fast?"""

    MIN_STEP_W = 300.0
    WINDOW_S = 60.0
    NEED = 3
    SLOW_S = 30.0

    def __init__(self) -> None:
        self.agree = 0.0
        self.disagree = 0.0
        self.delays: list[float] = []
        self._sp: float | None = None
        self._step: tuple[float, float, float, float] | None = None  # t, setpoint step, battery before, setpoint
        self._reached: float | None = None

    def observe(self, now: float, setpoint_w: float | None, battery_w: float | None, fixed: bool) -> None:
        if setpoint_w is None or battery_w is None or not fixed:
            self._sp, self._step = None, None
            return
        if self._sp is not None and abs(setpoint_w - self._sp) >= self.MIN_STEP_W and self._step is None:
            self._step, self._reached = (now, setpoint_w - self._sp, battery_w, setpoint_w), None
        elif self._step is not None and abs(setpoint_w - self._step[3]) > 100:
            self._step = None  # changed again before the battery could show: no verdict
        self._sp = setpoint_w
        if self._step is None:
            return
        t0, step, b0, _sp = self._step
        moved = (battery_w - b0) / step
        if self._reached is None and moved >= 0.5:
            self._reached = now - t0
        if now - t0 < self.WINDOW_S:
            return
        if moved > 0.3:
            self.agree = self.agree * 0.9 + 1
            if self._reached is not None:
                self.delays = (self.delays + [self._reached])[-10:]
        elif moved < -0.3:
            self.disagree = self.disagree * 0.9 + 1
        self._step = None  # did not follow at all (full, empty, held back): no verdict on the sign

    def verdict(self) -> tuple[str | None, dict]:
        n = self.agree + self.disagree
        if n < self.NEED:
            return None, {}
        if self.disagree / n >= 0.75:
            return "setpoint_sign", {}
        if self.agree / n < 0.75:
            return None, {}
        if len(self.delays) >= self.NEED:
            mid = sorted(self.delays)[len(self.delays) // 2]
            if mid >= self.SLOW_S:
                return "battery_slow", {"delay_s": round(mid)}
            return "ok", {"delay_s": round(mid)}
        return "ok", {}

    def to_dict(self) -> dict:
        return {"agree": self.agree, "disagree": self.disagree, "delays": self.delays}

    def restore(self, d: dict) -> None:
        self.agree, self.disagree = float(d.get("agree", 0.0)), float(d.get("disagree", 0.0))
        self.delays = [float(v) for v in d.get("delays") or []][-10:]


class ChargerCheck:
    """A charger at a known current should show about that power, positive and in W."""

    NEED_S = 900.0
    MIN_EXPECTED_W = 1000.0

    def __init__(self) -> None:
        self.secs = {"ok": 0.0, "neg": 0.0, "unit": 0.0, "high": 0.0}
        self._steady = 0.0
        self._last: float | None = None

    def observe(self, power_w: float | None, expected_w: float, dt: float) -> None:
        if power_w is None or expected_w < self.MIN_EXPECTED_W or not 0 < dt < 10:
            self._steady, self._last = 0.0, None
            return
        if self._last is None or abs(expected_w - self._last) > 1:
            self._steady = 0.0
        self._last = expected_w
        self._steady += dt
        if self._steady < 60:
            return
        ratio = power_w / expected_w
        if abs(ratio) < 0.0005:
            return  # the car takes nothing (full, waiting): says nothing about the sensor
        key = "neg" if ratio < -0.1 else "unit" if abs(ratio) < 0.02 else "high" if ratio > 1.6 else "ok" if ratio >= 0.1 else None
        if key is None:
            return
        self.secs[key] += dt
        total = sum(self.secs.values())
        if total > 4 * self.NEED_S:
            for k in self.secs:
                self.secs[k] *= 4 * self.NEED_S / total

    def verdict(self) -> tuple[str | None, dict]:
        total = sum(self.secs.values())
        if total < self.NEED_S:
            return None, {}
        for key, code in (("neg", "charger_sign"), ("unit", "charger_unit"), ("high", "charger_scale")):
            if self.secs[key] / total >= 0.7:
                return code, {}
        return ("ok" if self.secs["ok"] / total >= 0.7 else None), {}

    def to_dict(self) -> dict:
        return {k: round(v, 1) for k, v in self.secs.items()}

    def restore(self, d: dict) -> None:
        for k in self.secs:
            self.secs[k] = float(d.get(k, 0.0))
