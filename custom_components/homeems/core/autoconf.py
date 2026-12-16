"""Settings HomeEMS works out itself by watching its sensors.

* :class:`LagLearner`: how far a slow (calibrated) meter lags the fast meter on the same circuit. While the power
  moves, the slow meter's values are compared with the fast meter's values a few seconds earlier; the shift at which
  the two move together best (highest correlation, so a meter that reads a different level or scale does not matter)
  is that meter's delay. Each judgement is a vote; the median of the recent votes is used, so a single odd window
  does not change anything.
* :class:`HouseMeterJudge`: which meters give the most sensible house use. The house is grid + solar − battery: a
  difference of three meters, so meters that do not move together make it jump, even below zero, which is impossible.
  Every option is computed side by side; the one that is least often below zero and least restless is chosen.
"""

from __future__ import annotations

from collections import deque
from math import sqrt
from statistics import median

from .measurement import SignalBuffer

LAGS = tuple(float(x) for x in (*range(13), 15, 20, 25, 30))
WINDOW_S = 600.0       # judged over the last 10 minutes
MIN_SAMPLES = 12       # values of the slow meter needed in that window
MIN_SPREAD_W = 150.0   # the power must have moved this much (standard deviation), else there is nothing to see
MIN_CORR = 0.6         # below this the meters do not follow each other well enough to say anything
VOTES = 30             # the median of the last 30 votes is used
MIN_VOTES = 5
STEADY_S = 120.0       # the deviation between the meters is measured once the power held this long
STEADY_BAND = 0.02     # "held": every value within 2 % (at least 20 W) of the mean
STEADY_MIN_W = 100.0   # a percentage only above this (below it the offset in W says more)
STEADY_KEEP = 60


def _corr(a: list[float], b: list[float]) -> float | None:
    n = len(a)
    if n < 3:
        return None
    ma, mb = sum(a) / n, sum(b) / n
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if va <= 0 or vb <= 0:
        return None
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / sqrt(va * vb)


class LagLearner:
    """The delay of a slow meter behind the fast meter on the same circuit (s)."""

    def __init__(self, configured: float) -> None:
        self.configured = configured
        self.votes: deque[float] = deque(maxlen=VOTES)
        self.last_corr: float | None = None
        # while the power holds: how far the fast meter is off the calibrated one [(t, slow W, fast W)]
        self.steady_rows: deque[tuple[float, float, float]] = deque(maxlen=STEADY_KEEP)

    def steady(self, slow: SignalBuffer, fast: SignalBuffer, now: float) -> tuple[float, float] | None:
        """When both meters held the same power for a while: note (slow, fast). Returns it, or None."""
        f = [v for _t, v in fast.samples(now - STEADY_S, now)]
        s = [v for _t, v in slow.samples(now - STEADY_S + max(LAGS), now)]
        if len(f) < 5 or not s:
            return None

        def held(vals: list[float]) -> float | None:
            m = sum(vals) / len(vals)
            band = max(20.0, STEADY_BAND * abs(m))
            return m if all(abs(v - m) <= band for v in vals) else None

        fm, sm = held(f), held(s)
        if fm is None or sm is None:
            return None
        if self.steady_rows and now - self.steady_rows[-1][0] < STEADY_S:
            return None  # one measurement per steady stretch, not one a minute of the same
        self.steady_rows.append((now, sm, fm))
        return sm, fm

    def deviation(self) -> dict:
        """How far the fast meter is off the calibrated one, as measured at steady moments."""
        rows = list(self.steady_rows)
        pct = [(f - s) / abs(s) * 100 for _t, s, f in rows if abs(s) >= STEADY_MIN_W]
        last = rows[-1] if rows else None
        return {
            "n": len(rows), "n_pct": len(pct),
            "pct": round(median(pct), 1) if pct else None,
            "pct_min": round(min(pct), 1) if pct else None, "pct_max": round(max(pct), 1) if pct else None,
            "offset_w": round(median(f - s for _t, s, f in rows), 1) if rows else None,
            "last": {"t": last[0], "slow_w": round(last[1], 1), "fast_w": round(last[2], 1),
                     "pct": round((last[2] - last[1]) / abs(last[1]) * 100, 1) if abs(last[1]) >= STEADY_MIN_W else None} if last else None,
        }

    @property
    def learned(self) -> float | None:
        return median(self.votes) if len(self.votes) >= MIN_VOTES else None

    def judge(self, slow: SignalBuffer, fast: SignalBuffer, now: float) -> float | None:
        """Look at the last window; add a vote when it says something. Returns the vote (or None)."""
        samples = [(t, v) for t, v in slow.samples(now - WINDOW_S, now) if t > now - WINDOW_S + max(LAGS)]
        if len(samples) < MIN_SAMPLES:
            return None
        values = [v for _t, v in samples]
        n = len(values)
        mean = sum(values) / n
        if sqrt(sum((v - mean) ** 2 for v in values) / n) < MIN_SPREAD_W:
            return None
        best, best_corr = None, None
        for lag in LAGS:
            # the fast meter's value about the moment the slow value would describe with this lag
            other = [fast.at(t - lag) for t, _v in samples]
            if any(x is None for x in other):
                continue
            c = _corr(values, other)  # type: ignore[arg-type]
            if c is not None and (best_corr is None or c > best_corr + 1e-9):
                best, best_corr = lag, c
        self.last_corr = best_corr
        if best is None or best_corr is None or best_corr < MIN_CORR:
            return None
        self.votes.append(best)
        return best

    def to_dict(self) -> dict:
        return {"votes": list(self.votes), "steady": [list(r) for r in self.steady_rows]}

    def restore(self, data: dict | None) -> None:
        for v in (data or {}).get("votes") or []:
            if isinstance(v, (int, float)) and 0 <= v <= max(LAGS):
                self.votes.append(float(v))
        for r in (data or {}).get("steady") or []:
            if isinstance(r, list) and len(r) == 3 and all(isinstance(x, (int, float)) for x in r):
                self.steady_rows.append((float(r[0]), float(r[1]), float(r[2])))


class HouseMeterJudge:
    """Which meter choice gives the most sensible house use; judged over the last hours."""

    OPTIONS = ("fast", "combined", "accurate")
    BUCKET_S = 300.0
    KEEP = 72            # 5-minute buckets: the last 6 hours
    MIN_N = 600          # observations before a choice is made
    NEG_W = -30.0        # below this the house is impossible (meter noise aside)
    SWITCH = 0.8         # another option must be clearly better (score below 80 %) to switch

    def __init__(self) -> None:
        self.buckets: deque[dict] = deque(maxlen=self.KEEP)
        self.choice: str | None = None
        self._prev: dict[str, float] = {}

    def observe(self, now: float, house: dict[str, float | None]) -> None:
        """One control step: the house (W, not clipped at zero) by each option."""
        start = now - now % self.BUCKET_S
        if not self.buckets or self.buckets[-1]["s"] != start:
            self.buckets.append({"s": start, **{k: [0, 0, 0.0] for k in self.OPTIONS}})
        b = self.buckets[-1]
        for k in self.OPTIONS:
            v = house.get(k)
            if v is None:
                continue
            row = b[k]
            row[0] += 1
            if v < self.NEG_W:
                row[1] += 1
            prev = self._prev.get(k)
            if prev is not None:
                row[2] += abs(v - prev)
            self._prev[k] = v
        self._decide()

    def scores(self) -> dict[str, dict]:
        out = {}
        for k in self.OPTIONS:
            n = sum(b[k][0] for b in self.buckets)
            if n == 0:
                continue
            neg = sum(b[k][1] for b in self.buckets) / n
            jump = sum(b[k][2] for b in self.buckets) / n
            # being below zero is a real fault; restlessness only counts between otherwise equal options
            out[k] = {"n": n, "below_zero": round(neg, 4), "jump_w": round(jump, 1), "score": round(neg * 1000 + jump, 2)}
        return out

    def _decide(self) -> None:
        sc = {k: v for k, v in self.scores().items() if v["n"] >= self.MIN_N}
        if not sc:
            return
        best = min(sc, key=lambda k: (sc[k]["score"], self.OPTIONS.index(k)))
        cur = self.choice if self.choice in sc else None
        if cur is None or (best != cur and sc[best]["score"] < self.SWITCH * sc[cur]["score"]):
            self.choice = best

    def to_dict(self) -> dict:
        return {"choice": self.choice, "buckets": list(self.buckets)}

    def restore(self, data: dict | None) -> None:
        data = data or {}
        if data.get("choice") in self.OPTIONS:
            self.choice = data["choice"]
        for b in data.get("buckets") or []:
            if isinstance(b, dict) and all(isinstance(b.get(k), list) and len(b[k]) == 3 for k in self.OPTIONS):
                self.buckets.append(b)
