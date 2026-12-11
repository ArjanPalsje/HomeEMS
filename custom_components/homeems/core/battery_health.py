"""The battery's health: how much of its capacity is left, followed over months.

HomeEMS already measures the energy per percent of the state of charge, charging
(``in``) and discharging (``out``). Per percent ``in = C / eta_c`` and ``out = C *
eta_d``, so ``100 * sqrt(in * out) = C * sqrt(eta_d / eta_c)``: the capacity, up to
a factor the efficiencies give that barely changes over the years. The trend of
that estimate is the trend of the capacity.

One point a day at most, and only when new runs were measured. Points measured
with another meter (a smart plug, the battery's counters, its power) are not
compared with each other: the newest meter sets which points count.
"""

from __future__ import annotations

import math

MAX_POINTS = 400
MIN_GAP_S = 20 * 3600
WARN_DROP = 0.10  # this much below the start: a notice
WARN_TREND = -0.10  # or losing this share a year, once the points cover WARN_DAYS
WARN_DAYS = 90


def _median(v: list[float]) -> float:
    s = sorted(v)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


class BatteryHealth:
    def __init__(self) -> None:
        self.points: list[list] = []  # [time, capacity estimate kWh, meter, runs counted]

    def add(self, now: float, in_kwh_pct: float | None, out_kwh_pct: float | None, source: str, runs: int) -> bool:
        """A point for today, when there is something new; True when added."""
        if not in_kwh_pct or not out_kwh_pct or in_kwh_pct <= 0 or out_kwh_pct <= 0:
            return False
        last = self.points[-1] if self.points else None
        if last is not None and (now - last[0] < MIN_GAP_S or (runs == last[3] and source == last[2])):
            return False
        self.points.append([round(now), round(100 * math.sqrt(in_kwh_pct * out_kwh_pct), 3), source, runs])
        self.points = self.points[-MAX_POINTS:]
        return True

    def summary(self, nominal_kwh: float | None = None) -> dict | None:
        """The capacity at the start and now, the share left, the trend a year, and whether that warrants a notice."""
        if not self.points:
            return None
        src = self.points[-1][2]
        pts = [p for p in self.points if p[2] == src]
        start = _median([p[1] for p in pts[:7]])
        now = _median([p[1] for p in pts[-7:]])
        days = (pts[-1][0] - pts[0][0]) / 86400
        trend = None
        recent = [p for p in pts if p[0] >= pts[-1][0] - 365 * 86400]
        if len(recent) >= 5 and (recent[-1][0] - recent[0][0]) >= 30 * 86400:
            xs = [(p[0] - recent[0][0]) / (365 * 86400) for p in recent]
            ys = [p[1] for p in recent]
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            sxx = sum((x - mx) ** 2 for x in xs)
            if sxx > 0 and my > 0:
                trend = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx / my  # share of the capacity a year
        health = now / start if start > 0 else None
        warn = len(pts) >= 14 and health is not None and (
            health <= 1 - WARN_DROP or (trend is not None and days >= WARN_DAYS and trend <= WARN_TREND))
        return {"start_kwh": round(start, 2), "now_kwh": round(now, 2), "health": round(health, 3) if health else None,
                "since": pts[0][0], "days": round(days), "trend_year": round(trend, 3) if trend is not None else None,
                "nominal_kwh": nominal_kwh, "source": src, "warn": warn,
                "points": [[p[0], p[1]] for p in pts]}

    def to_dict(self) -> dict:
        return {"points": self.points}

    def restore(self, d: dict) -> None:
        pts = d.get("points") or []
        self.points = [[float(p[0]), float(p[1]), str(p[2]), int(p[3])] for p in pts if isinstance(p, list) and len(p) == 4]
