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
  age, so the profile follows the seasons;
* with ``year_weight`` > 0 the same time of year in earlier years counts too
  (``year_weight`` times as much as a day of now, less the further from the
  date it lies): last winter tells how use goes on into the winter, and the
  holidays. Those days are scaled first by how this year's recent use relates
  to that of the same weeks back then, so a changed level (a new heat pump,
  a new household) does not come back with them.

Within the day the forecast also follows what is measured now: when the last
quarter used more (or less) than expected, the next hours move by that
difference, fading by half every ``persist_half_life_h`` (0 = off).

:meth:`ConsumptionForecast.learn` checks which settings would have predicted
this household's own recent days best (each day forecast only from the days
before it) and returns them. Every installation learns from its own history
in the same way; nothing about a particular household is built in.

Planning adds a margin on top. Without learning that is ``extra_pct``.
Learning also measures how far real use ran above the forecast in blocks of
``RESERVE_BLOCK_H`` hours (``reserve_ratios``); the planner then asks for the
factor that covers a chosen share ``reserve_q`` of those blocks. That share
comes from the prices: the dearer running empty in the peak is compared with
keeping a little too much, the more reserve (see :func:`reserve_quantile`).
The expectation itself (:meth:`expected_power_at`) never includes a margin.

Devices that are only measured (not planned) can be given with their own
history (``parts``). Learning then also tries a split forecast: the rest of
the house and every device each with their own best weighting, added up. It
is used only when it would have forecast the recent days better than the
house as a whole: a device with its own rhythm (a heat pump, a sauna on
Saturdays) then no longer blurs the profile of the rest.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date as Date, datetime
from zoneinfo import ZoneInfo

from .weather_use import WeatherEffect


@dataclass(frozen=True)
class ConsumptionSettings:
    """How history is weighted: learned per household, or taken from the options."""

    window_days: int = 14
    half_life_days: float = 0.0
    group: str = "weekday"
    group_weight: float = 2.0
    recent_weight: float = 2.0
    persist_half_life_h: float = 0.0
    # real use divided by the forecast, per block of RESERVE_BLOCK_H hours on the tested days (sorted)
    reserve_ratios: tuple[float, ...] = ()
    # split forecast: (device id, its own weighting) per separately learned device; the fields above weigh the rest
    parts: tuple = ()
    # the same time of year in earlier years (0 = not used)
    year_weight: float = 0.0
    # the same ratios apart per part of the day (RESERVE_PARTS), each sorted
    reserve_by_part: tuple[tuple[float, ...], ...] = ()


RESERVE_BLOCK_H = 6
RESERVE_PARTS = ((0, 6), (6, 12), (12, 17), (17, 24))  # night, morning, afternoon, evening
RESERVE_PART_MIN = 10  # days measured before a part of the day gets a reserve of its own
RESERVE_FIXED, RESERVE_LEARNED, RESERVE_BY_PART = "fixed", "learned", "by_part"
RESERVE_MODES = [RESERVE_FIXED, RESERVE_LEARNED, RESERVE_BY_PART]
RESERVE_Q_MIN, RESERVE_Q_MAX = 0.5, 0.9
RESERVE_FACTOR_MAX = 2.0


def reserve_quantile(prices: list[float], roundtrip_efficiency: float, wear_cost: float = 0.0) -> float | None:
    """Share of blocks the planning margin should cover, from the prices ahead.

    Running short in an expensive slot costs about the expensive price minus
    what the energy would have cost when stored cheaply; keeping a kWh too
    many costs only its losses (and wear) before it is used another day. The
    best share to cover is shortage / (shortage + surplus).
    """
    if len(prices) < 4:
        return None
    ordered = sorted(prices)
    low, high = ordered[0], ordered[int(0.8 * (len(ordered) - 1))]
    eff = max(0.3, min(1.0, roundtrip_efficiency))
    shortage = max(0.0, high - low / eff)
    surplus = max(1e-3, max(0.0, low) * (1 / eff - 1) + max(0.0, wear_cost))
    return max(RESERVE_Q_MIN, min(RESERVE_Q_MAX, shortage / (shortage + surplus)))


def _known(values: list[float | None], a: int, b: int) -> list[float] | None:
    """Hours a up to b, or None when one of them is not known."""
    out = [v for v in values[a:b] if v is not None]
    return out if len(out) == b - a else None


def quantile(values: tuple[float, ...] | list[float], q: float) -> float:
    """Linear-interpolated quantile of sorted ``values``."""
    if not values:
        raise ValueError("no values")
    pos = q * (len(values) - 1)
    i = int(pos)
    j = min(i + 1, len(values) - 1)
    return values[i] + (values[j] - values[i]) * (pos - i)


# what ConsumptionForecast.learn tries
LEARN_WINDOWS = (14, 28, 56, 112)
LEARN_HALF_LIVES = (0.0, 7.0, 14.0)
LEARN_GROUPS = (("none", 1.0), ("kind", 2.0), ("kind", 4.0), ("weekday", 2.0), ("weekday", 4.0), ("weekday", 100.0))
LEARN_PERSIST = (0.0, 0.5, 1.0, 2.0)
LEARN_TEST_DAYS = 28
LEARN_BLOCK_H = 4  # judged on the energy per block of hours: timing within a block matters less
LEARN_MIN_DAYS = 14  # history needed before a day can be used as a test day
LEARN_YEAR_WEIGHTS = (0.5, 1.0, 2.0, 4.0)  # tried on top of the best weighting, once there is a year of history
YEAR_DAYS = 365.25
YEARS_BACK = 2
YEAR_SPAN_DAYS = 14  # days on either side of the date a year back that count
YEAR_HALF_DAYS = 3.0  # ... weighing half as much per this many days from the date: the date itself tells most
YEAR_LEVEL_DAYS = 28  # recent days compared with the same days a year back, to scale that year to now
LEARN_HISTORY_DAYS = int(YEARS_BACK * YEAR_DAYS) + YEAR_SPAN_DAYS + LEARN_TEST_DAYS + 1
SPLIT_MIN_GAIN = 0.02  # the split forecast must be this much better (share of the error) to be used


def _same_group(group: str, a: Date, b: Date) -> bool:
    if group == "weekday":
        return a.weekday() == b.weekday()
    if group == "kind":
        return (a.weekday() >= 5) == (b.weekday() >= 5)
    return False


def _year_levels(days: list[tuple[Date, list[float | None]]], target: Date) -> dict[int, float]:
    """Per year back: this year's use in the weeks before ``target`` over the use in the same weeks back then."""
    def mean(a: int, b: int) -> float | None:  # mean W of the days with an age in [a, b)
        tot, n = 0.0, 0
        for day, values in days:
            if a <= (target - day).days < b:
                for v in values:
                    if v is not None:
                        tot += v
                        n += 1
        return tot / n if n >= 24 * 7 else None

    now = mean(1, YEAR_LEVEL_DAYS + 1)
    out = {}
    for k in range(1, YEARS_BACK + 1):
        off = round(k * YEAR_DAYS)
        then = mean(off + 1, off + YEAR_LEVEL_DAYS + 1)
        if now is not None and then:
            out[k] = max(0.5, min(2.0, now / then))
    return out


def _profile(days: list[tuple[Date, list[float | None]]], target: Date, s: ConsumptionSettings) -> list[float | None]:
    sums = [0.0] * 24
    weights = [0.0] * 24
    levels = _year_levels(days, target) if s.year_weight > 0 else {}
    for day, values in days:
        age = (target - day).days
        if age <= 0:
            continue
        scale = 1.0
        if age <= s.window_days:
            w = 0.5 ** (age / s.half_life_days) if s.half_life_days > 0 else 1.0
            if age <= 7:
                w *= s.recent_weight
        else:
            # the same time of year, a year or two back: around the date, before and after it
            k = round(age / YEAR_DAYS)
            dist = abs(age - k * YEAR_DAYS)
            if k not in levels or dist > YEAR_SPAN_DAYS:
                continue
            w = s.year_weight * 0.5 ** (k - 1) * 0.5 ** (dist / YEAR_HALF_DAYS)
            scale = levels[k]
        if s.group != "none" and _same_group(s.group, day, target):
            w *= s.group_weight
        for hour, watts in enumerate(values):
            if watts is not None:
                sums[hour] += watts * scale * w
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
    year_weight: float = 0.0
    max_deviation_w: float = 3000.0
    reserve_ratios: tuple[float, ...] = ()
    reserve_q: float | None = None  # share of blocks to cover, set before each plan (None: use extra_pct)
    reserve_by_part: tuple[tuple[float, ...], ...] = ()
    reserve_mode: str = RESERVE_LEARNED
    weather: WeatherEffect | None = None  # what colder or warmer days than those of the profile make different
    # (local date, hour) -> mean W
    _hours: dict[tuple[str, int], float] = field(default_factory=dict)
    # separately measured devices: id -> (local date, hour) -> mean W; and their weighting when the split is used
    _parts: dict[str, dict[tuple[str, int], float]] = field(default_factory=dict)
    part_settings: dict[str, ConsumptionSettings] = field(default_factory=dict)
    _cache: dict[str, list[float | None]] = field(default_factory=dict)
    # (end of the last measured period, measured minus forecast in W)
    _deviation: tuple[float, float] | None = None

    # ------------------------------------------------------------ settings
    @property
    def settings(self) -> ConsumptionSettings:
        return ConsumptionSettings(self.window_days, self.half_life_days, self.group, self.weekday_weight,
                                   self.recent_weight, self.persist_half_life_h, self.reserve_ratios,
                                   tuple(self.part_settings.items()), self.year_weight, self.reserve_by_part)

    def apply(self, s: ConsumptionSettings) -> None:
        self.window_days, self.half_life_days, self.group = s.window_days, s.half_life_days, s.group
        self.weekday_weight, self.recent_weight = s.group_weight, s.recent_weight
        self.persist_half_life_h = s.persist_half_life_h
        self.year_weight = s.year_weight
        self.reserve_ratios, self.reserve_by_part = s.reserve_ratios, s.reserve_by_part
        # a split only for devices that still have history
        self.part_settings = {k: v for k, v in s.parts if k in self._parts}
        self._cache.clear()

    @property
    def margin_factor(self) -> float:
        """What planning multiplies the expectation by: the learned reserve, else ``extra_pct``."""
        if self.reserve_ratios and self.reserve_q is not None and self.reserve_mode != RESERVE_FIXED:
            return max(1.0, min(RESERVE_FACTOR_MAX, quantile(self.reserve_ratios, self.reserve_q)))
        return 1 + self.extra_pct / 100

    def part_factors(self) -> list[float] | None:
        """The factor per part of the day (RESERVE_PARTS); None: one for the whole day. A part with few days measured
        takes that of the whole day."""
        if self.reserve_mode != RESERVE_BY_PART or self.reserve_q is None or len(self.reserve_by_part) != len(RESERVE_PARTS):
            return None
        whole = self.margin_factor
        return [max(1.0, min(RESERVE_FACTOR_MAX, quantile(r, self.reserve_q))) if len(r) >= RESERVE_PART_MIN else whole
                for r in self.reserve_by_part]

    def margin_at(self, ts: float) -> float:
        """The margin for the moment planned: an evening that varies a lot gets more than a quiet night."""
        parts = self.part_factors()
        if parts is None:
            return self.margin_factor
        hour = datetime.fromtimestamp(ts, ZoneInfo(self.timezone)).hour
        return next(f for f, (a, b) in zip(parts, RESERVE_PARTS) if a <= hour < b)

    # ------------------------------------------------------------- history
    def load_history(self, rows: Iterable[tuple[float, float | None]],
                     parts: dict[str, Iterable[tuple[float, float | None]]] | None = None) -> None:
        """Hourly ``(start_ts, mean_w)`` rows of the house, and of separately measured devices (part of it)."""
        tz = ZoneInfo(self.timezone)

        def hours(src: Iterable[tuple[float, float | None]]) -> dict[tuple[str, int], float]:
            out = {}
            for ts, value in src:
                if value is None:
                    continue
                local = datetime.fromtimestamp(ts, tz)
                out[(local.date().isoformat(), local.hour)] = max(0.0, float(value))
            return out

        self._hours = hours(rows)
        self._parts = {k: hours(v) for k, v in (parts or {}).items()}
        self.part_settings = {k: v for k, v in self.part_settings.items() if k in self._parts}
        self._cache.clear()

    @property
    def days(self) -> int:
        return len({d for d, _ in self._hours})

    @staticmethod
    def _days_of(hours: dict[tuple[str, int], float]) -> list[tuple[Date, list[float | None]]]:
        out: dict[str, list[float | None]] = {}
        for (d, hour), watts in hours.items():
            out.setdefault(d, [None] * 24)[hour] = watts
        return sorted((datetime.fromisoformat(d).date(), v) for d, v in out.items())

    def _days(self) -> list[tuple[Date, list[float | None]]]:
        return self._days_of(self._hours)

    def _rest_hours(self, ids: Iterable[str]) -> dict[tuple[str, int], float]:
        """The house without the given devices, for the hours all of them were measured."""
        ids = list(ids)
        out = {}
        for key, total in self._hours.items():
            vals = [v for i in ids if (v := self._parts[i].get(key)) is not None]
            if len(vals) == len(ids):
                out[key] = max(0.0, total - sum(vals))
        return out

    def profile(self, day: str) -> list[float | None]:
        """24 hourly values (W, without margin or live correction) for local date ``day``."""
        cached = self._cache.get(day)  # one read: the cache may be cleared meanwhile (a history refresh beside a plan)
        if cached is not None:
            return cached
        if True:
            target = datetime.fromisoformat(day).date()
            if self.part_settings:
                rest = _profile(self._days_of(self._rest_hours(self.part_settings)), target, replace(self.settings, parts=()))
                parts = [_profile(self._days_of(self._parts[i]), target, ps) for i, ps in self.part_settings.items()]
                prof = [None if (w := rest[h]) is None else w + sum(pp[h] or 0.0 for pp in parts) for h in range(24)]
            else:
                prof = _profile(self._days(), target, self.settings)
        self._cache[day] = prof
        return prof

    # ------------------------------------------------------------- forecast
    def base_power_at(self, ts: float) -> float:
        """Forecast mean power (W) from history only, for the hour containing ``ts``."""
        local = datetime.fromtimestamp(ts, ZoneInfo(self.timezone))
        value = self.profile(local.date().isoformat())[local.hour]
        if value is None:
            return self.fallback_w
        return max(0.0, value + self.weather.delta_w(ts)) if self.weather is not None else value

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

    def expected_power_at(self, ts: float) -> float:
        """Expected mean power (W, incl. live correction, without any margin) at ``ts``."""
        return max(0.0, self.base_power_at(ts) + self.correction_at(ts))

    def power_at(self, ts: float) -> float:
        """Power to plan with (W): the expectation times the margin."""
        return self.expected_power_at(ts) * self.margin_at(ts)

    def mean_power(self, start: float, end: float, margin: bool = True) -> float:
        """Mean power over [start, end) in quarter-hour steps: to plan with, or (``margin=False``) expected."""
        at = self.power_at if margin else self.expected_power_at
        if end <= start:
            return at(start)
        total = 0.0
        t = start
        while t < end:
            nxt = min(end, (t // 900) * 900 + 900)
            total += at((t + nxt) / 2) * (nxt - t)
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
        def usable(hours: dict[tuple[str, int], float]) -> list[tuple[Date, list[float | None]]]:
            return [(d, v) for d, v in self._days_of(hours) if sum(x is not None for x in v) >= 20]

        days = usable(self._hours)
        if len(days) < LEARN_MIN_DAYS + 3:
            return None
        first = days[0][0]
        tests = [(d, v) for d, v in days if (d - first).days >= LEARN_MIN_DAYS][-LEARN_TEST_DAYS:]

        def block_err(fc: dict[Date, list[float | None]], test: list[tuple[Date, list[float | None]]],
                      fallback: float) -> float:
            err, n = 0.0, 0
            for d, actual in test:
                prof = fc[d]
                for b0 in range(0, 24, LEARN_BLOCK_H):
                    diff, k = 0.0, 0
                    for h in range(b0, b0 + LEARN_BLOCK_H):
                        if (real := actual[h]) is not None:
                            diff += (fallback if (w := prof[h]) is None else w) - real
                            k += 1
                    if k:
                        err += abs(diff) / k
                        n += 1
            return err / n if n else float("inf")

        def search(series, test, start: ConsumptionSettings, fallback: float):
            """The weighting that forecasts ``test`` best from ``series``: (settings, error, forecasts)."""
            # without the years back only the days within the longest window matter: skip the rest
            recent = [(d, v) for d, v in series if test and (test[0][0] - d).days <= max(*LEARN_WINDOWS, start.window_days)]

            def score(s):
                src = series if s.year_weight > 0 else recent
                fc = {d: _profile(src, d, s) for d, _ in test}
                return block_err(fc, test, fallback), fc
            best_err, best_fc = score(start)
            best, start_err = start, best_err
            for window in LEARN_WINDOWS:
                for half_life in LEARN_HALF_LIVES:
                    for group, weight in LEARN_GROUPS:
                        s = ConsumptionSettings(window, half_life, group, weight, 1.0, 0.0)
                        err, fc = score(s)
                        if err < best_err - 1e-9:
                            best, best_err, best_fc = s, err, fc
            # the same season in earlier years, on top of the best weighting: only with a year of history
            # before the first test day, and only when it forecasts better
            if test and series and (test[0][0] - series[0][0]).days > YEAR_DAYS:
                base = replace(best, year_weight=0.0)
                for yw in LEARN_YEAR_WEIGHTS:
                    s = replace(base, year_weight=yw)
                    err, fc = score(s)
                    if err < best_err - 1e-9:
                        best, best_err, best_fc = s, err, fc
            return best, best_err, best_fc, start_err

        start = replace(self.settings, persist_half_life_h=0.0, parts=())
        best, best_err, best_fc, start_err = search(days, tests, start, self.fallback_w)
        whole_err = best_err

        # split: the rest of the house and every measured device with its own weighting, added up
        split_info = None
        ids = [i for i, hours in self._parts.items() if len(usable(hours)) >= LEARN_MIN_DAYS + 3]
        if ids:
            rest_series = usable(self._rest_hours(ids))
            if len(rest_series) >= LEARN_MIN_DAYS + 3:
                rest_tests = [(d, v) for d, v in rest_series if d in {t for t, _ in tests}]
                rest_s, _e, _f, _s = search(rest_series, rest_tests or tests, start, self.fallback_w)
                found = {}
                for i in ids:
                    series = usable(self._parts[i])
                    own = [(d, v) for d, v in series if (d - series[0][0]).days >= LEARN_MIN_DAYS][-LEARN_TEST_DAYS:]
                    ps, perr, _f, _s = search(series, own, ConsumptionSettings(), 0.0)
                    found[i] = (ps, series, perr)
                split_fc = {}
                for d, _ in tests:
                    rest = _profile(rest_series, d, rest_s)
                    parts = [_profile(series, d, ps) for ps, series, _ in found.values()]
                    split_fc[d] = [None if (w := rest[h]) is None else w + sum(pp[h] or 0.0 for pp in parts) for h in range(24)]
                split_err = block_err(split_fc, tests, self.fallback_w)
                used = split_err < whole_err * (1 - SPLIT_MIN_GAIN)
                split_info = {"used": used, "mae_w": round(split_err), "devices": {i: round(e) for i, (_p, _s, e) in found.items()}}
                if used:
                    best = replace(rest_s, parts=tuple((i, ps) for i, (ps, _s, _e) in found.items()))
                    best_err, best_fc = split_err, split_fc

        def persist_err(half_life_h: float) -> float:
            """Mean absolute error (Wh) of the energy over hours h..h+2, corrected from hour h-1."""
            err, n = 0.0, 0
            for d, actual in tests:
                prof = best_fc[d]
                for h in range(1, 22):
                    real, fc = _known(actual, h - 1, h + 3), _known(prof, h - 1, h + 3)
                    if real is None or fc is None:
                        continue
                    dev = max(-fc[0], min(self.max_deviation_w, real[0] - fc[0]))
                    total = 0.0
                    for k in range(3):
                        corr = dev * 0.5 ** ((k + 0.5) / half_life_h) if half_life_h > 0 else 0.0
                        total += max(0.0, fc[k + 1] + corr) - real[k + 1]
                    err += abs(total)
                    n += 1
            return err / n if n else float("inf")

        persist = {p: persist_err(p) for p in LEARN_PERSIST}
        best_p = min(persist, key=lambda p: (round(persist[p], 6), p))

        # how far real use ran above (or below) the forecast, per block of hours: the planning reserve
        ratios = []
        for d, actual in tests:
            prof = best_fc[d]
            for b0 in range(0, 24, RESERVE_BLOCK_H):
                real, fc = _known(actual, b0, b0 + RESERVE_BLOCK_H), _known(prof, b0, b0 + RESERVE_BLOCK_H)
                if real is not None and fc is not None and sum(fc) > 0:
                    ratios.append(sum(real) / sum(fc))
        ratios.sort()
        by_part = []
        for a, b in RESERVE_PARTS:
            part_ratios = []
            for d, actual in tests:
                real, fc = _known(actual, a, b), _known(best_fc[d], a, b)
                if real is not None and fc is not None and sum(fc) > 0:
                    part_ratios.append(round(sum(real) / sum(fc), 4))
            by_part.append(tuple(sorted(part_ratios)))
        best = replace(best, persist_half_life_h=best_p, reserve_ratios=tuple(round(r, 4) for r in ratios),
                       reserve_by_part=tuple(by_part))
        info = {
            "days": len(days), "tested_days": len(tests),
            "window_days": best.window_days, "half_life_days": best.half_life_days, "group": best.group,
            "group_weight": best.group_weight, "persist_half_life_h": best.persist_half_life_h,
            "year_weight": best.year_weight,
            "mae_w": round(best_err), "mae_start_w": round(start_err),
            "next3h_wh": round(persist[best_p]), "next3h_start_wh": round(persist[0.0]),
            "reserve_blocks": len(ratios),
            "reserve": {f"q{int(q * 100)}": round(quantile(ratios, q), 2) for q in (0.5, 0.7, 0.8, 0.9)} if ratios else None,
            "mae_whole_w": round(whole_err), "split": split_info,
        }
        return best, info
