"""Household consumption forecast from history, that tunes itself.

Input are hourly mean powers (W) of the household load, for example from
Home Assistant's long-term statistics. The load that HomeEMS plans itself
(EV chargers, planned appliances, battery) must already be excluded.

For a target day every hour of the day gets a weighted mean of the same
hour on earlier days within ``window_days``:

* days of the same group weigh ``weekday_weight`` more; the group is the
  same weekday (``"weekday"``), the same kind of day, workday or weekend
  (``"kind"``), or nothing (``"none"``);
* days of the last week weigh ``recent_weight`` more;
* with ``half_life_days`` > 0 every day weighs half as much per half-life of
  age, so the profile follows the seasons.

Within the day the forecast also follows what is measured now: when the last
quarter used more (or less) than expected, the next hours move by that
difference, fading by half every ``persist_half_life_h`` (0 = off).

:meth:`ConsumptionForecast.learn` checks which settings would have predicted
this household's own recent days best (each day forecast only from the days
before it) and returns them. Every installation learns from its own history
in the same way; nothing about a particular household is built in.

A safety margin ``extra_pct`` is added on top.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date as Date, datetime
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class ConsumptionSettings:
    """How history is weighted: learned per household, or taken from the options."""

    window_days: int = 14
    half_life_days: float = 0.0
    group: str = "weekday"
    group_weight: float = 2.0
    recent_weight: float = 2.0
    persist_half_life_h: float = 0.0


# what ConsumptionForecast.learn tries
LEARN_WINDOWS = (14, 28, 56, 112)
LEARN_HALF_LIVES = (0.0, 7.0, 14.0)
LEARN_GROUPS = (("none", 1.0), ("kind", 2.0), ("kind", 4.0), ("weekday", 2.0), ("weekday", 4.0))
LEARN_PERSIST = (0.0, 0.5, 1.0, 2.0)
LEARN_TEST_DAYS = 28
LEARN_BLOCK_H = 4  # judged on the energy per block of hours: timing within a block matters less
LEARN_MIN_DAYS = 14  # history needed before a day can be used as a test day
LEARN_HISTORY_DAYS = max(LEARN_WINDOWS) + LEARN_TEST_DAYS


def _same_group(group: str, a: Date, b: Date) -> bool:
    if group == "weekday":
        return a.weekday() == b.weekday()
    if group == "kind":
        return (a.weekday() >= 5) == (b.weekday() >= 5)
    return False


def _profile(days: list[tuple[Date, list[float | None]]], target: Date, s: ConsumptionSettings) -> list[float | None]:
    sums = [0.0] * 24
    weights = [0.0] * 24
    for day, values in days:
        age = (target - day).days
        if age <= 0 or age > s.window_days:
            continue
        w = 0.5 ** (age / s.half_life_days) if s.half_life_days > 0 else 1.0
        if s.group != "none" and _same_group(s.group, day, target):
            w *= s.group_weight
        if age <= 7:
            w *= s.recent_weight
        for hour, watts in enumerate(values):
            if watts is not None:
                sums[hour] += watts * w
                weights[hour] += w
    return [sums[h] / weights[h] if weights[h] > 0 else None for h in range(24)]


@dataclass
class ConsumptionForecast:
    timezone: str = "UTC"
    weekday_weight: float = 2.0
    recent_weight: float = 2.0
    extra_pct: float = 10.0
    fallback_w: float = 400.0
    window_days: int = 14
    half_life_days: float = 0.0
    group: str = "weekday"
    persist_half_life_h: float = 0.0
    max_deviation_w: float = 3000.0
    # (local date, hour) -> mean W
    _hours: dict[tuple[str, int], float] = field(default_factory=dict)
    _cache: dict[str, list[float | None]] = field(default_factory=dict)
    # (end of the last measured period, measured minus forecast in W)
    _deviation: tuple[float, float] | None = None

    # ------------------------------------------------------------ settings
    @property
    def settings(self) -> ConsumptionSettings:
        return ConsumptionSettings(self.window_days, self.half_life_days, self.group, self.weekday_weight,
                                   self.recent_weight, self.persist_half_life_h)

    def apply(self, s: ConsumptionSettings) -> None:
        self.window_days, self.half_life_days, self.group = s.window_days, s.half_life_days, s.group
        self.weekday_weight, self.recent_weight = s.group_weight, s.recent_weight
        self.persist_half_life_h = s.persist_half_life_h
        self._cache.clear()

    # ------------------------------------------------------------- history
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

    def _days(self) -> list[tuple[Date, list[float | None]]]:
        out: dict[str, list[float | None]] = {}
        for (d, hour), watts in self._hours.items():
            out.setdefault(d, [None] * 24)[hour] = watts
        return sorted((datetime.fromisoformat(d).date(), v) for d, v in out.items())

    def profile(self, day: str) -> list[float | None]:
        """24 hourly values (W, without margin or live correction) for local date ``day``."""
        if day not in self._cache:
            self._cache[day] = _profile(self._days(), datetime.fromisoformat(day).date(), self.settings)
        return self._cache[day]

    # ------------------------------------------------------------- forecast
    def base_power_at(self, ts: float) -> float:
        """Forecast mean power (W) from history only, for the hour containing ``ts``."""
        local = datetime.fromtimestamp(ts, ZoneInfo(self.timezone))
        value = self.profile(local.date().isoformat())[local.hour]
        return self.fallback_w if value is None else value

    def observe(self, start: float, end: float, measured_w: float | None) -> None:
        """What the house really used in [start, end) (W); the next hours follow it when learned so."""
        if end <= start or measured_w is None:
            return
        expected = 0.0
        t = start
        while t < end:
            nxt = min(end, (t // 3600) * 3600 + 3600)
            expected += self.base_power_at(t) * (nxt - t)
            t = nxt
        expected /= end - start
        self._deviation = (end, max(-expected, min(self.max_deviation_w, measured_w - expected)))

    def correction_at(self, ts: float) -> float:
        """Live correction (W) for time ``ts``: the last measured difference, fading out."""
        if self._deviation is None or self.persist_half_life_h <= 0:
            return 0.0
        since, dev = self._deviation
        if ts < since - 900:
            return 0.0
        hours = max(0.0, ts - since) / 3600
        if hours > 8 * self.persist_half_life_h:
            return 0.0
        return dev * 0.5 ** (hours / self.persist_half_life_h)

    def power_at(self, ts: float) -> float:
        """Forecast mean power (W, incl. live correction and margin) at ``ts``."""
        value = max(0.0, self.base_power_at(ts) + self.correction_at(ts))
        return value * (1 + self.extra_pct / 100)

    def mean_power(self, start: float, end: float) -> float:
        """Mean forecast power over [start, end), in quarter-hour steps."""
        if end <= start:
            return self.power_at(start)
        total = 0.0
        t = start
        while t < end:
            nxt = min(end, (t // 900) * 900 + 900)
            total += self.power_at((t + nxt) / 2) * (nxt - t)
            t = nxt
        return total / (end - start)

    def energy_kwh(self, start: float, end: float) -> float:
        return self.mean_power(start, end) * (end - start) / 3_600_000

    # ------------------------------------------------------------- learning
    def learn(self) -> tuple[ConsumptionSettings, dict] | None:
        """Settings that would have forecast the most recent days best, and what was found.

        Each test day is forecast only from the days before it. First the
        weighting of history is chosen (lowest mean hourly error), then the
        live correction (lowest error over the next three hours, starting
        from the difference measured in the hour before). The settings in
        use now compete too, so learning never makes the forecast worse on
        this history. ``None`` while there is too little history.
        Pure computation on the loaded history: safe to run in an executor.
        """
        days = [(d, v) for d, v in self._days() if sum(x is not None for x in v) >= 20]
        if len(days) < LEARN_MIN_DAYS + 3:
            return None
        first = days[0][0]
        tests = [(d, v) for d, v in days if (d - first).days >= LEARN_MIN_DAYS][-LEARN_TEST_DAYS:]

        def score(s: ConsumptionSettings) -> tuple[float, dict[Date, list[float | None]]]:
            err, n, fc = 0.0, 0, {}
            for d, actual in tests:
                prof = fc[d] = _profile(days, d, s)
                for b0 in range(0, 24, LEARN_BLOCK_H):
                    diff, k = 0.0, 0
                    for h in range(b0, b0 + LEARN_BLOCK_H):
                        if actual[h] is not None:
                            diff += (prof[h] if prof[h] is not None else self.fallback_w) - actual[h]
                            k += 1
                    if k:
                        err += abs(diff) / k
                        n += 1
            return (err / n if n else float("inf")), fc

        start = replace(self.settings, persist_half_life_h=0.0)
        start_err, best_fc = score(start)
        best, best_err = start, start_err
        for window in LEARN_WINDOWS:
            for half_life in LEARN_HALF_LIVES:
                for group, weight in LEARN_GROUPS:
                    s = ConsumptionSettings(window, half_life, group, weight, 1.0, 0.0)
                    err, fc = score(s)
                    if err < best_err - 1e-9:
                        best, best_err, best_fc = s, err, fc

        def persist_err(half_life_h: float) -> float:
            """Mean absolute error (Wh) of the energy over hours h..h+2, corrected from hour h-1."""
            err, n = 0.0, 0
            for d, actual in tests:
                prof = best_fc[d]
                for h in range(1, 22):
                    if any(actual[k] is None or prof[k] is None for k in range(h - 1, h + 3)):
                        continue
                    dev = max(-prof[h - 1], min(self.max_deviation_w, actual[h - 1] - prof[h - 1]))
                    total = 0.0
                    for k in range(3):
                        corr = dev * 0.5 ** ((k + 0.5) / half_life_h) if half_life_h > 0 else 0.0
                        total += max(0.0, prof[h + k] + corr) - actual[h + k]
                    err += abs(total)
                    n += 1
            return err / n if n else float("inf")

        persist = {p: persist_err(p) for p in LEARN_PERSIST}
        best_p = min(persist, key=lambda p: (round(persist[p], 6), p))
        best = replace(best, persist_half_life_h=best_p)
        info = {
            "days": len(days), "tested_days": len(tests),
            "window_days": best.window_days, "half_life_days": best.half_life_days, "group": best.group,
            "group_weight": best.group_weight, "persist_half_life_h": best.persist_half_life_h,
            "mae_w": round(best_err), "mae_start_w": round(start_err),
            "next3h_wh": round(persist[best_p]), "next3h_start_wh": round(persist[0.0]),
        }
        return best, info
