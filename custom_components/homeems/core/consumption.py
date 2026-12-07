"""Household consumption forecast from history.

Input are hourly mean powers (W) of the household load, for example from
Home Assistant's long-term statistics. The load that HomeEMS plans itself
(EV chargers, planned appliances, battery) must already be excluded.

For a target day every hour of the day gets a weighted mean of the same
hour on earlier days: days with the same weekday weigh ``weekday_weight``,
days of the last week weigh ``recent_weight`` (weights multiply). A safety
margin ``extra_pct`` is added on top.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


@dataclass
class ConsumptionForecast:
    timezone: str = "UTC"
    weekday_weight: float = 2.0
    recent_weight: float = 2.0
    extra_pct: float = 10.0
    fallback_w: float = 400.0
    # (local date, hour) -> mean W
    _hours: dict[tuple[str, int], float] = field(default_factory=dict)
    _cache: dict[str, list[float | None]] = field(default_factory=dict)

    def load_history(self, rows: Iterable[tuple[float, float | None]]) -> None:
        """Hourly ``(start_ts, mean_w)`` rows."""
        tz = ZoneInfo(self.timezone)
        self._hours.clear()
        self._cache.clear()
        for ts, value in rows:
            if value is None:
                continue
            local = datetime.fromtimestamp(ts, tz)
            self._hours[(local.date().isoformat(), local.hour)] = max(0.0, float(value))

    @property
    def days(self) -> int:
        return len({d for d, _ in self._hours})

    def profile(self, day: str) -> list[float | None]:
        """24 hourly values (W, without margin) for local date ``day``."""
        if day in self._cache:
            return self._cache[day]
        target = datetime.fromisoformat(day).date()
        sums = [0.0] * 24
        weights = [0.0] * 24
        for (d, hour), watts in self._hours.items():
            date = datetime.fromisoformat(d).date()
            if date >= target:
                continue
            w = 1.0
            if date.weekday() == target.weekday():
                w *= self.weekday_weight
            if target - date <= timedelta(days=7):
                w *= self.recent_weight
            sums[hour] += watts * w
            weights[hour] += w
        out = [sums[h] / weights[h] if weights[h] > 0 else None for h in range(24)]
        self._cache[day] = out
        return out

    def power_at(self, ts: float) -> float:
        """Forecast mean power (W, incl. margin) for the hour containing ``ts``."""
        local = datetime.fromtimestamp(ts, ZoneInfo(self.timezone))
        value = self.profile(local.date().isoformat())[local.hour]
        if value is None:
            value = self.fallback_w
        return value * (1 + self.extra_pct / 100)

    def mean_power(self, start: float, end: float) -> float:
        """Mean forecast power over [start, end), hour boundaries respected."""
        if end <= start:
            return self.power_at(start)
        total = 0.0
        t = start
        while t < end:
            nxt = min(end, (t // 3600) * 3600 + 3600)
            total += self.power_at(t) * (nxt - t)
            t = nxt
        return total / (end - start)

    def energy_kwh(self, start: float, end: float) -> float:
        return self.mean_power(start, end) * (end - start) / 3_600_000
