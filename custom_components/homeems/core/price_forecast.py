"""A forecast of the energy price beyond the prices that are known (the day-ahead market publishes one day ahead).

Learned from the prices themselves, with nothing set by hand:

* the shape of a day: the price per local hour, apart for workdays, Saturdays and Sundays, weighted to the last weeks;
* the level: how far the last known days were above or below that shape, carried forward and fading;
* the sun: with solar panels, how much the price drops per unit of sun above what is usual for that hour (on
  sunny days the market price drops around noon). Learned from the panels' own production; the forecast uses the
  solar forecast.

Each forecast is kept until the real price of that hour is known: that gives the error it makes (the mean absolute
error), which is shown and which the planning adds as a margin of caution to a predicted price.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Callable

HOUR = 3600
KEEP_DAYS = 42  # the prices kept to learn from
HALF_LIFE_D = 10.0  # the shape of a day: older days weigh less
LEVEL_HOURS = 48  # the level from the last known hours
LEVEL_FADE_H = 48.0  # a level difference halves every this many hours ahead
MIN_DAYS = 5  # a forecast only with at least this many days of prices
DAYTYPE_PRIOR = 2.0  # a kind of day (Saturday, Sunday) seen on few days leans on all days: as if this many days of those
ANCHOR_HOURS = 2  # the forecast starts from the last known hours ...
ANCHOR_FADE_H = 4.0  # ... and their difference with the pattern halves every this many hours
ERRORS_KEEP = 1200
HORIZONS = (("24h", 0, 24), ("48h", 24, 48), ("72h", 48, 1e9))  # hours ahead a forecast is scored for

Local = Callable[[float], tuple[int, int]]  # ts -> (weekday 0..6, local hour 0..23)
Block = tuple[float, float, float]


def _daytype(weekday: int) -> int:
    return 0 if weekday < 5 else weekday - 4  # 0 workday, 1 Saturday, 2 Sunday


class PriceForecaster:
    """The price per hour ahead from the prices seen (one series: import, or the market price)."""

    def __init__(self, half_life_d: float = HALF_LIFE_D, fade_h: float = LEVEL_FADE_H) -> None:
        self.half_life_d, self.fade_h = half_life_d, fade_h
        self.hours: dict[int, float] = {}  # hour start (epoch) -> price
        self.sun: dict[int, float] = {}  # hour start -> the panels' production (kWh), for the sun's effect
        # hour start -> {horizon: (made at, forecast)} not yet scored: the first forecast of every horizon, so the
        # error far ahead is known too (not only that of the last forecast before the price was published)
        self.made: dict[int, dict[str, tuple[float, float]]] = {}
        self.errors: deque[tuple[float, float]] = deque(maxlen=ERRORS_KEEP)  # (hours ahead, |error|)

    # ------------------------------------------------------------- learning
    def learn(self, blocks: list[Block], now: float) -> None:
        """Known prices (start, end, value): kept per whole hour; a forecast made for such an hour is scored."""
        sums: dict[int, list[float]] = {}
        for b0, b1, v in blocks:
            if v is None or v != v:
                continue
            t = b0
            while t < b1:
                h = int(t // HOUR * HOUR)
                e = min(b1, h + HOUR)
                acc = sums.setdefault(h, [0.0, 0.0])
                acc[0] += v * (e - t)
                acc[1] += e - t
                t = e
        for h, (s, w) in sums.items():
            if w < HOUR - 1:
                continue  # only whole hours
            value = s / w
            self.hours[h] = value
            for at, v in (self.made.pop(h, None) or {}).values():
                if at < h:
                    self.errors.append((round((h - at) / HOUR, 1), abs(v - value)))
        self._prune(now)

    def seed(self, points: dict[int, float], now: float) -> None:
        """Hours from the past (the recorder), for hours not known otherwise."""
        for h, v in points.items():
            if h not in self.hours and h < now and v == v:
                self.hours[h] = v
        self._prune(now)

    def observe_sun(self, hour: int, kwh: float | None) -> None:
        """The panels' production in an hour; None: not (yet) measured, which is not the same as no sun."""
        if kwh is None:
            self.sun.pop(int(hour), None)
        else:
            self.sun[int(hour)] = max(0.0, kwh)

    def _prune(self, now: float) -> None:
        cut = now - KEEP_DAYS * 86400
        for store in (self.hours, self.sun):
            for h in [h for h in store if h < cut]:
                del store[h]
        for h in [h for h in self.made if h < now - 86400]:
            del self.made[h]

    # ------------------------------------------------------------- the model
    def _shape(self, now: float, local: Local, prior: float = DAYTYPE_PRIOR) -> dict[tuple[int, int], float] | None:
        acc: dict[tuple[int, int], list[float]] = {}
        allday: dict[int, list[float]] = {}
        for h, v in self.hours.items():
            wd, hr = local(h)
            w = 0.5 ** (max(0.0, now - h) / 86400 / self.half_life_d)
            for s in (acc.setdefault((_daytype(wd), hr), [0.0, 0.0]), allday.setdefault(hr, [0.0, 0.0])):
                s[0] += v * w
                s[1] += w
        if not allday:
            return None
        means = {hr: b[0] / b[1] for hr, b in allday.items() if b[1] > 0}
        # how much dearer or cheaper a kind of day is over the whole day (a weekend is usually cheaper): from all its
        # hours, so one weekend already tells it well
        off: dict[int, list[float]] = {}
        for (dt, hr), a in acc.items():
            if hr in means and a[1] > 0:
                o = off.setdefault(dt, [0.0, 0.0])
                o[0] += a[0] - means[hr] * a[1]
                o[1] += a[1]
        offset = {dt: o[0] / o[1] for dt, o in off.items() if o[1] > 0}
        out = {}
        for dt in range(3):
            for hr in range(24):
                own = acc.get((dt, hr))
                mean = means.get(hr)
                base = None if mean is None else mean + offset.get(dt, 0.0)
                if own and own[1] > (0.6 if not prior else 0.0):
                    # the hour of this kind of day, drawn to all days' hour (with this kind of day's own level) by
                    # how little of it there is: one Saturday night is no pattern, a cheaper weekend is
                    out[(dt, hr)] = (own[0] + prior * base) / (own[1] + prior) if base is not None else own[0] / own[1]
                elif base is not None:
                    out[(dt, hr)] = base
        return out

    def _sun_effect(self, shape, local: Local) -> tuple[float, dict[int, float], float]:
        """(price per unit of sun, the usual sun per hour, the largest hour of sun): from the hours with both."""
        both = [(h, self.hours[h], s) for h, s in self.sun.items() if h in self.hours]
        if len(both) < 24 * 3:
            return 0.0, {}, 0.0
        peak = max(s for _h, _p, s in both)
        if peak <= 0.05:
            return 0.0, {}, 0.0
        usual: dict[int, list[float]] = {}
        for h, _p, s in both:
            u = usual.setdefault(local(h)[1], [0.0, 0.0])
            u[0] += s / peak
            u[1] += 1
        mean = {hr: a / n for hr, (a, n) in usual.items()}
        xs, ys = [], []
        for h, p, s in both:
            wd, hr = local(h)
            base = shape.get((_daytype(wd), hr))
            if base is None or mean.get(hr, 0.0) < 0.05:
                continue  # night: no sun to learn from
            xs.append(s / peak - mean[hr])
            ys.append(p - base)
        if len(xs) < 24:
            return 0.0, mean, peak
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        sxx = sum((x - mx) ** 2 for x in xs)
        if sxx < 1e-6:
            return 0.0, mean, peak
        beta = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
        return min(0.0, beta), mean, peak  # more sun than usual never makes the price higher

    def days(self) -> float:
        return len(self.hours) / 24

    def predict(self, start: float, end: float, now: float, local: Local,
                sun_kwh: Callable[[float, float], float | None] | None = None) -> list[Block]:
        """Hourly blocks for [start, end): the forecast. Empty without enough history."""
        if end <= start or self.days() < MIN_DAYS:
            return []
        shape = self._shape(now, local)
        own = self._shape(now, local, prior=0.0)  # each kind of day as it was seen: what the level is measured to
        if not shape or not own:
            return []
        # the level: the last known hours against the shape
        last = sorted(self.hours)[-LEVEL_HOURS:]
        diffs = [self.hours[h] - own[(_daytype(local(h)[0]), local(h)[1])] for h in last
                 if (_daytype(local(h)[0]), local(h)[1]) in own]
        level = sum(diffs) / len(diffs) if diffs else 0.0
        level_at = last[-1] + HOUR if last else now
        # where the known prices end: the pattern (with its level) against the last known hours, so the forecast
        # carries on from them instead of jumping to the pattern; the difference fades within a few hours
        tail = [h for h in last[-ANCHOR_HOURS:] if (_daytype(local(h)[0]), local(h)[1]) in shape]
        anchor = sum(self.hours[h] - shape[(_daytype(local(h)[0]), local(h)[1])] - level for h in tail) / len(tail) \
            if tail else 0.0
        beta, usual, peak = self._sun_effect(shape, local) if sun_kwh else (0.0, {}, 0.0)
        out: list[Block] = []
        t = float(int(start // HOUR * HOUR))
        while t < end:
            wd, hr = local(t)
            base = shape.get((_daytype(wd), hr))
            if base is None:
                break
            ahead = max(0.0, (t - level_at) / HOUR)
            v = base + level * 0.5 ** (ahead / self.fade_h) + anchor * 0.5 ** (ahead / ANCHOR_FADE_H)
            if sun_kwh and beta and peak > 0 and usual.get(hr, 0.0) >= 0.05:
                s = sun_kwh(t, t + HOUR)
                if s is not None:
                    v += beta * (s / peak - usual[hr])
            out.append((max(start, t), min(end, t + HOUR), v))
            if t >= now + HOUR:
                name = next(n for n, lo, hi in HORIZONS if lo <= (t - now) / HOUR < hi)
                self.made.setdefault(int(t), {}).setdefault(name, (now, v))  # scored once the real price is known
            t += HOUR
        return out

    # ------------------------------------------------------------- how good it is
    def mae(self) -> float | None:
        """The mean absolute error of the forecasts scored so far (None: none yet)."""
        if len(self.errors) < 12:
            return None
        return sum(e for _a, e in self.errors) / len(self.errors)

    def spread(self) -> float | None:
        """The usual spread of the price over the hours (standard deviation), before any error is known."""
        vals = list(self.hours.values())
        if len(vals) < 48:
            return None
        m = sum(vals) / len(vals)
        return math.sqrt(sum((v - m) ** 2 for v in vals) / len(vals))

    def margin(self) -> float:
        """The caution added to a predicted price when planning: half the error it makes (or a quarter of the
        spread before that is known). A known cheap hour then wins from a predicted one that is only a little
        cheaper."""
        mae = self.mae()
        if mae is not None:
            return 0.5 * mae
        sp = self.spread()
        return 0.25 * sp if sp is not None else 0.0

    def mae_by_horizon(self) -> dict[str, dict]:
        """The error per how far ahead the forecast was made: up to 24 h, 24-48 h, 48 h and more."""
        out = {}
        for name, lo, hi in HORIZONS:
            errs = [e for a, e in self.errors if lo <= a < hi]
            if errs:
                out[name] = {"mae": round(sum(errs) / len(errs), 4), "n": len(errs)}
        return out

    def info(self) -> dict:
        mae = self.mae()
        return {"days": round(self.days(), 1), "mae": None if mae is None else round(mae, 4),
                "scored": len(self.errors), "margin": round(self.margin(), 4), "ready": self.days() >= MIN_DAYS,
                "by_horizon": self.mae_by_horizon()}

    # ------------------------------------------------------------- storage
    def to_dict(self) -> dict:
        return {"hours": {str(h): round(v, 5) for h, v in self.hours.items()},
                "sun": {str(h): round(v, 3) for h, v in self.sun.items()},
                "made": {str(h): {n: [at, round(v, 5)] for n, (at, v) in m.items()} for h, m in self.made.items()},
                "errors": [list(e) for e in self.errors]}

    def restore(self, data: dict | None) -> None:
        data = data or {}
        for key, store in (("hours", self.hours), ("sun", self.sun)):
            for h, v in (data.get(key) or {}).items():
                try:
                    store[int(h)] = float(v)
                except (TypeError, ValueError):
                    continue
        for h, m in (data.get("made") or {}).items():
            try:
                if isinstance(m, dict):
                    self.made[int(h)] = {str(n): (float(x[0]), float(x[1])) for n, x in m.items()}
                else:  # stored before the horizons were kept apart
                    self.made[int(h)] = {"24h": (float(m[0]), float(m[1]))}
            except (TypeError, ValueError, IndexError):
                continue
        for e in data.get("errors") or []:
            if isinstance(e, list) and len(e) == 2:
                self.errors.append((float(e[0]), float(e[1])))
