"""How fast a room or a boiler warms up and cools down, and what that makes possible.

Learned from the temperature while the device runs and while it does not. A stretch of half an hour or more in one
state gives one observation: the change per hour, with the mean temperature and, when known, the outdoor temperature.
The medians of the last observations are the model:

* off: with an outdoor temperature a share of the difference per hour (``loss``), otherwise a fixed ``drift`` per hour;
* on: ``rate``, the change per hour the device makes on top of that.

With those numbers :func:`plan` finds the cheapest moments to heat (or cool) within the limits the user set: as far
ahead of an expensive evening as the house holds its warmth, and no further. Without enough observations there is no
model and the caller plans as before.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
import math

MIN_STRETCH_S = 1800.0
MAX_STRETCH_S = 4 * 3600.0
MAX_GAP_S = 900.0  # a longer hole in the measurements ends a stretch
SETTLE_S = 300.0  # after switching the pipes and the sensor lag: not counted
MIN_SEEN = 5  # observations of each state before the model is used
STEP_K = 0.1
MIN_DIFF_K = 3.0  # indoor against outdoor: below this the loss cannot be told


def _median(values: Sequence[float]) -> float:
    v = sorted(values)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


@dataclass
class ThermalModel:
    cooling: bool = False
    # [change per hour, mean temperature, mean outdoor temperature or None]
    off: deque = field(default_factory=lambda: deque(maxlen=40))
    on: deque = field(default_factory=lambda: deque(maxlen=40))
    _run: dict | None = None

    # ------------------------------------------------------------- learning
    def observe(self, now: float, running: bool | None, temp: float | None, outdoor: float | None) -> bool:
        """One sample (a minute or so apart). True: an observation was added."""
        r = self._run
        if running is None or temp is None or not math.isfinite(temp):
            return False
        if r is not None and (r["on"] != running or now - r["t"] > MAX_GAP_S or now < r["t"]):
            done = self._close()
            self._run = {"on": running, "since": now, "t": now, "first": None}
            return done
        if r is None:
            self._run = {"on": running, "since": now, "t": now, "first": None}
            return False
        r["t"] = now
        if now - r["since"] < SETTLE_S:
            return False
        if r["first"] is None:
            r.update(first=(now, temp), sum=0.0, out=0.0, out_n=0, n=0)
        r["last"] = (now, temp)
        r["sum"] += temp
        r["n"] += 1
        if outdoor is not None:
            r["out"] += outdoor
            r["out_n"] += 1
        if now - r["first"][0] >= MAX_STRETCH_S:
            done = self._close()
            self._run = {"on": running, "since": now - SETTLE_S, "t": now, "first": None}
            return done
        return False

    def _close(self) -> bool:
        r = self._run
        self._run = None
        if r is None or r.get("first") is None or r["last"][0] - r["first"][0] < MIN_STRETCH_S:
            return False
        rate = (r["last"][1] - r["first"][1]) / (r["last"][0] - r["first"][0]) * 3600
        out = r["out"] / r["out_n"] if r["out_n"] >= r["n"] / 2 else None
        (self.on if r["on"] else self.off).append([round(rate, 4), round(r["sum"] / r["n"], 2),
                                                   None if out is None else round(out, 2)])
        return True

    # ------------------------------------------------------------- the model
    def loss(self) -> float | None:
        """Share of the difference with outdoors that goes per hour (None: not known)."""
        v = [rate / (out - t) for rate, t, out in self.off if out is not None and abs(out - t) >= MIN_DIFF_K]
        if len(v) < MIN_SEEN:
            return None
        k = _median(v)
        return k if 0 < k < 0.5 else None

    def drift(self) -> float | None:
        """The change per hour when off, whatever the weather."""
        return _median([x[0] for x in self.off]) if len(self.off) >= MIN_SEEN else None

    def off_rate(self, temp: float, outdoor: float | None) -> float | None:
        k = self.loss() if outdoor is not None else None
        return k * (outdoor - temp) if k is not None else self.drift()

    def rate(self) -> float | None:
        """What running adds per hour, on top of what it would do when off."""
        if len(self.on) < MIN_SEEN:
            return None
        v = []
        for rate, t, out in self.on:
            base = self.off_rate(t, out)
            if base is None:
                return None
            v.append(rate - base)
        r = _median(v)
        return r if (r < -0.05 if self.cooling else r > 0.05) else None

    @property
    def ready(self) -> bool:
        return self.rate() is not None and self.drift() is not None

    def info(self) -> dict:
        r = lambda v, n=3: None if v is None else round(v, n)  # noqa: E731
        return {"ready": self.ready, "off_seen": len(self.off), "on_seen": len(self.on), "need": MIN_SEEN,
                "rate": r(self.rate(), 2), "drift": r(self.drift(), 2), "loss": r(self.loss(), 4)}

    def to_dict(self) -> dict:
        return {"cooling": self.cooling, "off": [list(x) for x in self.off], "on": [list(x) for x in self.on]}

    def restore(self, data: dict | None) -> None:
        if not data or bool(data.get("cooling")) != self.cooling:
            return
        for key, store in (("off", self.off), ("on", self.on)):
            store.clear()
            for x in data.get(key) or []:
                if isinstance(x, (list, tuple)) and len(x) == 3 and all(isinstance(v, (int, float)) for v in x[:2]):
                    store.append([float(x[0]), float(x[1]), None if x[2] is None else float(x[2])])


@dataclass(slots=True)
class ThermalInput:
    """What :func:`plan` needs next to the prices."""

    rate: float  # K per hour while running (negative: cooling), on top of the loss
    drift: float  # K per hour when off, without an outdoor temperature
    loss: float | None
    temp: float  # now
    comfort: float
    low: float  # never below / above these
    high: float
    outdoor: Sequence[float | None] = ()  # per slot
    outdoor_blocks: Sequence[tuple[float, float, float]] = ()  # the forecast; the caller makes ``outdoor`` of it
    outdoor_now: float | None = None  # where that has nothing


def plan(hours: Sequence[float], prices: Sequence[float], power_w: float, x: ThermalInput) -> tuple[list[float], list[float]]:
    """(share of each slot it runs: 0, 0.5 or 1; the temperature at the end of each slot).

    Dynamic programming over the temperature. Being on the wrong side of the comfort temperature costs a little per
    degree-hour: more than the energy a cooler house saves, so it is used to skip expensive hours, not to save on heat."""
    n = len(hours)
    if not n or x.high <= x.low:
        return [0.0] * n, [x.temp] * n
    sign = -1.0 if x.rate < 0 else 1.0
    kw = power_w / 1000
    mean = max(1e-6, sum(max(0.0, p) * h for p, h in zip(prices, hours)) / sum(hours))
    per_k = kw / abs(x.rate)  # kWh for a degree
    keep = abs(x.loss) if x.loss else abs(x.drift) / 10  # what a degree warmer loses extra per hour (K)
    discomfort = (3 * keep + 0.02) * per_k * mean  # per degree-hour below comfort
    outside = 50 * per_k * mean  # per degree-hour outside the limits: only when it cannot be helped
    lo, hi = min(x.low, x.temp) - 1, max(x.high, x.temp) + 1
    m = int(math.ceil((hi - lo) / STEP_K)) + 1
    grid = [lo + i * STEP_K for i in range(m)]
    # what is left at the end is worth the heat in it, at the mean price
    value = [-(sign * (t - x.comfort)) * per_k * mean * 0.9 for t in grid]

    def at(v: list[float], t: float) -> float:
        p = min(max((t - lo) / STEP_K, 0.0), m - 1.0)
        i = min(int(p), m - 2)
        return v[i] + (v[i + 1] - v[i]) * (p - i)

    def step(t: float, k: int, share: float) -> float:
        out = x.outdoor[k] if k < len(x.outdoor) else None
        off = x.loss * (out - t) if x.loss is not None and out is not None else x.drift
        return min(hi, max(lo, t + (off + share * x.rate) * hours[k]))

    def cost(t: float, k: int, share: float, nxt: list[float]) -> tuple[float, float]:
        end = step(t, k, share)
        mid = (t + end) / 2
        c = share * kw * hours[k] * prices[k] + at(nxt, end)
        c += discomfort * max(0.0, sign * (x.comfort - mid)) * hours[k]
        c += outside * (max(0.0, x.low - end) + max(0.0, end - x.high)) * hours[k]
        return c, end

    stages: list[list[float]] = [value]
    for k in range(n - 1, 0, -1):
        nxt = stages[-1]
        stages.append([min(cost(t, k, s, nxt)[0] for s in (0.0, 0.5, 1.0)) for t in grid])
    stages.reverse()  # stages[k]: the value after slot k
    shares, temps, t = [], [], x.temp
    for k in range(n):
        best = min(((*cost(t, k, s, stages[k]), s) for s in (0.0, 0.5, 1.0)), key=lambda c: c[0])
        t = best[1]
        shares.append(best[2])
        temps.append(t)
    return shares, temps
