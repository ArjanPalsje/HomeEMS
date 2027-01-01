"""How much more (or less) a house uses when it gets colder or warmer than in the weeks its profile comes from.

The consumption profile is a mean of recent days, so it carries the weather of those days. This adds what the forecast
temperature makes different: per part of the day a number of watts per degree of heating (below ``heat_base``) and per
degree of cooling (above ``cool_base``), against the mean of the days behind the profile.

:meth:`WeatherEffect.learn` finds those numbers from the house's own history and tries them out on days they were not
learned from (two halves, each judged with the numbers of the other). Only when the forecast gets clearly better is the
effect used; a house on gas or district heating simply shows no gain and keeps its plain profile.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date as Date, datetime, timedelta
import time
from zoneinfo import ZoneInfo

PARTS = ((0, 6), (6, 12), (12, 18), (18, 24))
HEAT_BASES = (14.0, 16.0, 18.0)
COOL_BASE = 20.0
MIN_DAYS = 21  # days with use and temperature before anything is learned
TEST_DAYS = 56
MIN_GAIN = 0.03  # the error must drop by this share
YESTERDAY = 0.3  # a house follows the temperature slowly: yesterday counts for this much
MAX_W_PER_K = 1500.0


def part_of(hour: int) -> int:
    return min(3, hour // 6)


@dataclass
class WeatherEffect:
    timezone: str = "UTC"
    window_days: int = 14
    heat_base: float = 16.0
    heat: tuple[float, ...] = ()  # W per degree of heating, per part of the day
    cool: tuple[float, ...] = ()
    used: bool = False
    info: dict | None = None
    _days: dict[Date, float] = field(default_factory=dict)  # mean outdoor temperature per local day

    # ------------------------------------------------------------- the temperature
    def load(self, rows: Iterable[tuple[float, float]]) -> None:
        """Hourly (start, °C), the past and the forecast. A day with half its hours known counts."""
        tz = ZoneInfo(self.timezone)
        sums: dict[Date, list[float]] = {}
        for ts, temp in rows:
            acc = sums.setdefault(datetime.fromtimestamp(ts, tz).date(), [0.0, 0.0])
            acc[0] += temp
            acc[1] += 1
        self._days = {d: s / n for d, (s, n) in sums.items() if n >= 12}

    def day_temp(self, day: Date) -> float | None:
        now, before = self._days.get(day), self._days.get(day - timedelta(days=1))
        if now is None:
            return None
        return now if before is None else (1 - YESTERDAY) * now + YESTERDAY * before

    def _degrees(self, day: Date, base: float) -> tuple[float, float] | None:
        t = self.day_temp(day)
        return None if t is None else (max(0.0, base - t), max(0.0, t - COOL_BASE))

    def _against_profile(self, day: Date, base: float, today: Date | None = None) -> tuple[float, float] | None:
        """The degrees of ``day`` above the mean of the days the profile is made of: measured ones, so before
        ``today`` (the days in between are only forecast)."""
        own = self._degrees(day, base)
        days = [day - timedelta(days=k) for k in range(1, self.window_days + 1)]
        ref = [x for d in days if (today is None or d < today) and (x := self._degrees(d, base))]
        if own is None or len(ref) < max(3, self.window_days // 3):
            return None
        return own[0] - sum(x[0] for x in ref) / len(ref), own[1] - sum(x[1] for x in ref) / len(ref)

    # ------------------------------------------------------------- use
    def delta_w(self, ts: float, now: float | None = None) -> float:
        if not self.used:
            return 0.0
        tz = ZoneInfo(self.timezone)
        local = datetime.fromtimestamp(ts, tz)
        x = self._against_profile(local.date(), self.heat_base,
                                  datetime.fromtimestamp(time.time() if now is None else now, tz).date())
        if x is None:
            return 0.0
        p = part_of(local.hour)
        return x[0] * self.heat[p] + x[1] * self.cool[p]

    # ------------------------------------------------------------- learning
    def learn(self, profile: Callable[[str], list[float | None]], actual: dict[tuple[str, int], float]) -> dict:
        """``profile(day)``: the plain forecast of a day, from the days before it. Sets ``used`` and tells why."""
        days = sorted({d for d, _h in actual})[-TEST_DAYS:]
        self.used = False
        best = None
        for base in HEAT_BASES:
            rows = []  # (day number, part, x heat, x cool, actual minus profile, profile)
            for k, d in enumerate(days):
                x = self._against_profile(Date.fromisoformat(d), base)
                if x is None:
                    continue
                prof = profile(d)
                for p, (a, b) in enumerate(PARTS):
                    got = [(actual[(d, h)], prof[h]) for h in range(a, b) if (d, h) in actual and prof[h] is not None]
                    if len(got) >= 4:
                        rows.append((k, p, x[0], x[1], sum(m - f for m, f in got if f is not None) / len(got)))
            n = len({r[0] for r in rows})
            if n < MIN_DAYS:
                self.info = {"days": n, "used": False, "need_days": MIN_DAYS}
                continue
            plain = sum(abs(r[4]) for r in rows)
            err = 0.0
            for half in (0, 1):  # weeks in turn: each half judged with what the other taught
                fit = _fit([r for r in rows if (r[0] // 7) % 2 != half])
                err += sum(abs(r[4] - r[2] * fit[0][r[1]] - r[3] * fit[1][r[1]]) for r in rows if (r[0] // 7) % 2 == half)
            gain = 1 - err / plain if plain > 0 else 0.0
            if best is None or gain > best[0]:
                best = (gain, base, _fit(rows), n, plain / len(rows), err / len(rows))
        if best is None:
            return self.info or {"days": 0, "used": False, "need_days": MIN_DAYS}
        gain, self.heat_base, (self.heat, self.cool), n, before, after = best
        self.used = gain >= MIN_GAIN
        self.info = {
            "days": n, "used": self.used, "gain": round(gain, 3), "mae_w": round(before), "mae_with_w": round(after),
            "heat_base": self.heat_base, "heat_kwh_per_k": round(sum(self.heat) * 6 / 1000, 2),
            "cool_kwh_per_k": round(sum(self.cool) * 6 / 1000, 2),
        }
        return self.info


def _fit(rows: list[tuple]) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """Per part of the day the watts per degree of heating and cooling (least squares, held back a little)."""
    heat: list[float] = []
    cool: list[float] = []
    for p in range(4):
        for col, out in ((2, heat), (3, cool)):
            xy = [(r[col], r[4]) for r in rows if r[1] == p]
            sxx = sum(x * x for x, _y in xy)
            b = sum(x * y for x, y in xy) / (sxx + 0.05 * len(xy) + 1.0)
            out.append(max(0.0, min(MAX_W_PER_K, b)))  # colder never means less heating
    return tuple(heat), tuple(cool)
