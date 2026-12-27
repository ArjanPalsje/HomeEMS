"""Settings HomeEMS works out itself by watching its sensors.

* :class:`LagLearner`: how far a slow (calibrated) meter lags the fast meter on the same circuit. While the power
  moves, the slow meter's values are compared with the fast meter's values a few seconds earlier; the shift at which
  the two move together best (highest correlation, so a meter that reads a different level or scale does not matter)
  is that meter's delay. Only a clear, single best shift counts (a load that repeats itself, e.g. a hob pulsing every
  10 s, fits several shifts equally well: that says nothing), and only fresh movement that an earlier vote did not
  already use. Each judgement is a timestamped vote; the median of the recent votes is used, so a single odd window
  does not change anything, and votes expire. Without enough fresh votes the last reliable delay is kept. A changed
  delay is best brought in gradually (:meth:`LagLearner.ramp`), so the computed power does not jump.
* :class:`HouseMeterJudge`: which meters give the most sensible house use. The house is grid + solar − battery: a
  difference of three meters, so meters that do not move together make it jump, even below zero, which is impossible.
  Every option is computed side by side; the one that is least often below zero and least restless is chosen.

What is learned belongs to one measuring chain: each learner carries a ``signature`` (see :func:`config_signature`)
of the settings it was learned with (entities, signs, delays, sample interval). Saved data with another signature is
not restored.
"""

from __future__ import annotations

from collections import deque
import hashlib
import json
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
PEAK_MARGIN = 0.05     # another peak (past a dip) this close to the best: ambiguous, no vote
VOTE_SPACING_S = WINDOW_S / 2  # two votes share at most half their window
FRESH_MIN_SAMPLES = MIN_SAMPLES // 2  # slow-meter values after the previous vote needed for a new one
SLOW_MAX_AGE_S = 120.0  # the slow meter must have reported this recently (a stalled meter: old movement only)
VOTE_MAX_AGE_S = 3 * 86400.0  # a vote counts this long
LAG_RAMP_S_PER_MIN = 1.0  # a changed delay is brought in at most this fast (s of delay per minute)
STEADY_S = 120.0       # the deviation between the meters is measured once the power held this long
STEADY_BAND = 0.02     # "held": every value within 2 % (at least 20 W) of the mean
STEADY_MIN_W = 100.0   # a percentage only above this (below it the offset in W says more)
STEADY_KEEP = 60


def config_signature(*parts: object, **named: object) -> str:
    """A short, stable identity of the settings something was learned with (entity ids, invert flags, delays,
    sample interval, ...). Equal settings give an equal string; any change gives another."""
    raw = json.dumps([list(parts), sorted(named.items())], sort_keys=True, default=str)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def signature_ok(own: str | None, data: dict, strict: bool) -> bool:
    """Saved data fits this learner: same signature; data saved before signatures existed only when not strict."""
    saved = data.get("signature")
    if saved is None:
        return not strict or own is None
    return own is None or saved == own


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


def _spread(values: list[float]) -> float:
    n = len(values)
    mean = sum(values) / n
    return sqrt(sum((v - mean) ** 2 for v in values) / n)


def _ambiguous(corrs: dict[float, float], best: float) -> bool:
    """Another peak, separated from the best by a dip, fits (almost) as well: the best shift is not distinguishable.
    The shifts right around the best (one broad peak, e.g. from a slow meter's coarse sampling) do not count."""
    level = corrs[best] - PEAK_MARGIN
    lags = sorted(corrs)
    i = lags.index(best)
    lo = hi = i
    while lo > 0 and corrs[lags[lo - 1]] >= level:
        lo -= 1
    while hi < len(lags) - 1 and corrs[lags[hi + 1]] >= level:
        hi += 1
    return any(corrs[lag] >= level for k, lag in enumerate(lags) if k < lo or k > hi)


def step_toward(current: float, target: float, dt_s: float, rate_s_per_min: float = LAG_RAMP_S_PER_MIN) -> float:
    """``current`` moved towards ``target`` by at most ``rate_s_per_min`` per minute over ``dt_s`` seconds."""
    room = max(0.0, rate_s_per_min * dt_s / 60.0)
    return current + max(-room, min(room, target - current))


class LagLearner:
    """The delay of a slow meter behind the fast meter on the same circuit (s)."""

    def __init__(self, configured: float, signature: str | None = None) -> None:
        self.configured = configured
        self.signature = signature
        self.votes: deque[tuple[float, float]] = deque(maxlen=VOTES)  # (time of the vote, delay)
        self.reliable: float | None = None  # the last delay enough votes agreed on: kept while nothing new is clear
        self.last_corr: float | None = None
        self.last_reason: str | None = None  # why the last window gave no vote (or "vote")
        self._last_vote_t: float | None = None
        self._applied: float | None = None
        self._applied_t: float | None = None
        # while the power holds: how far the fast meter is off the calibrated one [(t, slow W, fast W)]
        self.steady_rows: deque[tuple[float, float, float]] = deque(maxlen=STEADY_KEEP)

    def clear(self) -> None:
        """Forget everything learned (votes, the reliable delay, the steady deviations)."""
        self.votes.clear()
        self.reliable = None
        self.last_corr = None
        self.last_reason = None
        self._last_vote_t = None
        self._applied = self._applied_t = None
        self.steady_rows.clear()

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
        """The median of the live votes when there are enough, else the last reliable delay (or None)."""
        if len(self.votes) >= MIN_VOTES:
            return median(v for _t, v in self.votes)
        return self.reliable

    def prune(self, now: float) -> None:
        """Drop votes older than ``VOTE_MAX_AGE_S`` (the reliable delay stays)."""
        while self.votes and now - self.votes[0][0] > VOTE_MAX_AGE_S:
            self.votes.popleft()

    def judge(self, slow: SignalBuffer, fast: SignalBuffer, now: float) -> float | None:
        """Look at the last window; add a vote when it says something clear and new. Returns the vote (or None);
        ``last_reason`` tells why not."""
        self.prune(now)
        vote = self._judge(slow, fast, now)
        self.last_reason = "vote" if vote is not None else self.last_reason
        return vote

    def _no(self, reason: str) -> float | None:
        self.last_reason = reason
        return None

    def _judge(self, slow: SignalBuffer, fast: SignalBuffer, now: float) -> float | None:
        age = slow.age(now)
        if age is None or age > SLOW_MAX_AGE_S:
            return self._no("slow_meter_quiet")  # only old movement in the buffer
        if self._last_vote_t is not None and now - self._last_vote_t < VOTE_SPACING_S:
            return self._no("too_soon")  # the window would largely be the previous vote's
        samples = [(t, v) for t, v in slow.samples(now - WINDOW_S, now) if t > now - WINDOW_S + max(LAGS)]
        if len(samples) < MIN_SAMPLES:
            return self._no("few_samples")
        values = [v for _t, v in samples]
        if _spread(values) < MIN_SPREAD_W:
            return self._no("no_movement")
        if self._last_vote_t is not None:
            # the part the previous vote did not see must move by itself
            new = [v for t, v in samples if t > self._last_vote_t]
            if len(new) < FRESH_MIN_SAMPLES or _spread(new) < MIN_SPREAD_W:
                return self._no("no_fresh_movement")
        corrs: dict[float, float] = {}
        for lag in LAGS:
            # the fast meter's value about the moment the slow value would describe with this lag
            other = [fast.at(t - lag) for t, _v in samples]
            if any(x is None for x in other):
                continue
            c = _corr(values, other)  # type: ignore[arg-type]
            if c is not None:
                corrs[lag] = c
        if not corrs:
            self.last_corr = None
            return self._no("no_overlap")
        best = max(corrs, key=lambda k: (corrs[k], -k))
        best_corr = corrs[best]
        self.last_corr = best_corr
        if best_corr < MIN_CORR:
            return self._no("low_correlation")
        if _ambiguous(corrs, best):
            return self._no("ambiguous")  # several shifts fit (a repeating load): keep what was known
        self.votes.append((now, best))
        self._last_vote_t = now
        if len(self.votes) >= MIN_VOTES:
            self.reliable = median(v for _t, v in self.votes)
        return best

    def ramp(self, now: float, target: float, current: float | None = None,
             rate_s_per_min: float = LAG_RAMP_S_PER_MIN) -> float:
        """The delay to apply now on the way to ``target``: at most ``rate_s_per_min`` seconds per minute, so the
        computed power glides instead of jumping. The first call starts from ``current`` (the delay in use), or
        from ``target`` when not given."""
        if self._applied is None or self._applied_t is None:
            self._applied = target if current is None else current
        else:
            self._applied = step_toward(self._applied, target, now - self._applied_t, rate_s_per_min)
        self._applied_t = now
        return self._applied

    def to_dict(self) -> dict:
        return {"votes": [[t, v] for t, v in self.votes], "reliable": self.reliable, "last_vote_t": self._last_vote_t,
                "signature": self.signature, "steady": [list(r) for r in self.steady_rows]}

    def restore(self, data: dict | None, strict: bool = False) -> bool:
        """Take saved data back; False (nothing taken) when it was learned with another signature. Votes saved
        before they had a time (plain numbers) count as old: they give the reliable delay, then expire."""
        data = data or {}
        if not data or not signature_ok(self.signature, data, strict):
            return False
        old: list[float] = []
        for v in data.get("votes") or []:
            if isinstance(v, (int, float)) and 0 <= v <= max(LAGS):
                old.append(float(v))
                self.votes.append((0.0, float(v)))
            elif (isinstance(v, (list, tuple)) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v)
                  and 0 <= v[1] <= max(LAGS)):
                self.votes.append((float(v[0]), float(v[1])))
        rel = data.get("reliable")
        if isinstance(rel, (int, float)) and 0 <= rel <= max(LAGS):
            self.reliable = float(rel)
        elif len(self.votes) >= MIN_VOTES:
            self.reliable = median(v for _t, v in self.votes)
        lv = data.get("last_vote_t")
        if isinstance(lv, (int, float)):
            self._last_vote_t = float(lv)
        for r in data.get("steady") or []:
            if isinstance(r, list) and len(r) == 3 and all(isinstance(x, (int, float)) for x in r):
                self.steady_rows.append((float(r[0]), float(r[1]), float(r[2])))
        return True


class HouseMeterJudge:
    """Which meter choice gives the most sensible house use; judged over the last hours."""

    OPTIONS = ("fast", "combined", "accurate")
    BUCKET_S = 300.0
    KEEP = 72            # 5-minute buckets: the last 6 hours
    MIN_N = 600          # observations before a choice is made
    NEG_W = -30.0        # below this the house is impossible (meter noise aside)
    SWITCH = 0.8         # another option must be clearly better (score below 80 %) to switch

    def __init__(self, signature: str | None = None) -> None:
        self.signature = signature
        self.buckets: deque[dict] = deque(maxlen=self.KEEP)
        self.choice: str | None = None
        self._prev: dict[str, float] = {}

    def clear(self) -> None:
        """Forget the scores and the choice."""
        self.buckets.clear()
        self.choice = None
        self._prev.clear()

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
        return {"choice": self.choice, "buckets": list(self.buckets), "signature": self.signature}

    def restore(self, data: dict | None, strict: bool = False) -> bool:
        """Take saved data back; False (nothing taken) when it was judged with another signature."""
        data = data or {}
        if not data or not signature_ok(self.signature, data, strict):
            return False
        if data.get("choice") in self.OPTIONS:
            self.choice = data["choice"]
        for b in data.get("buckets") or []:
            if isinstance(b, dict) and all(isinstance(b.get(k), list) and len(b[k]) == 3 for k in self.OPTIONS):
                self.buckets.append(b)
        return True
