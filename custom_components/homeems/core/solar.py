"""Solar production forecast from one or more sources.

Each source is reduced to blocks ``(start, end, mean W)``. Supported inputs:

* Home Assistant energy forecast platforms (Forecast.Solar, Open-Meteo Solar
  Forecast, Solcast, ...): ``{"wh_hours": {iso: Wh}}``;
* sensor attributes: ``wh_period`` / ``wh_period_15m`` (``{iso: Wh}``),
  ``watts`` (``{iso: W}``), Solcast ``detailedForecast`` /
  ``detailedHourly`` (``[{period_start, pv_estimate (kW)}]``).

Several sources are combined per slot with ``mean``, ``median``, ``min``,
``max`` or ``first`` (first source that covers the slot), then multiplied
by ``scale`` (the user's own factor, for a forecast that is always too high
or too low). It counts until ``SolarLearner`` or ``SourceTracker`` has learned
the lasting difference from the panels, which then takes its place.

A source that forecasts (almost) nothing while the others do is left out:
a forecast service that stopped working would otherwise pull the mean down.
``SourceTracker`` keeps, per source, what it forecast for a day the evening before against what the panels gave
that day; the combination ``best`` uses the source that came closest (the mean until that is known).
``SolarLearner`` compares the forecast with what the panels produced: per day
(a lasting bias, for example panels that do better than their settings say)
and over the last hours (today's weather, which the forecast misses), and
gives the factor to correct the forecast with.
"""


from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from statistics import median
from typing import Any

from .prices import parse_time
from .timeline import average_over

Block = tuple[float, float, float]

COMBINE_METHODS = ["mean", "median", "min", "max", "first", "best", "sum"]


def _usual_gap(times: list[float], default: float) -> float:
    """The most common distance between two rows (the longest of equally common ones). Not the shortest: Forecast.Solar
    begins a day at sunrise, so one short row must not make every hour short."""
    count: dict[float, int] = {}
    for a, b in zip(times, times[1:]):
        if b > a:
            count[b - a] = count.get(b - a, 0) + 1
    return max(count, key=lambda g: (count[g], g)) if count else default


def _period_map_to_blocks(data: Mapping[str, Any], as_energy: bool) -> list[Block]:
    rows = []
    for key, value in data.items():
        t = parse_time(key)
        try:
            v = float(value)
        except (TypeError, ValueError):
            continue
        if t is not None:
            rows.append((t, v))
    rows.sort()
    if not rows:
        return []
    typical = _usual_gap([t for t, _v in rows], 3600.0)
    out = []
    for i, (t, v) in enumerate(rows):
        end = rows[i + 1][0] if i + 1 < len(rows) and rows[i + 1][0] - t <= typical * 1.01 else t + typical
        watts = v * 3600 / (end - t) if as_energy else v
        out.append((t, end, max(0.0, watts)))
    return out


def blocks_from_energy_platform(data: Mapping[str, Any] | None) -> list[Block]:
    if not data:
        return []
    return _period_map_to_blocks(data.get("wh_hours") or {}, as_energy=True)


def blocks_from_attributes(attributes: Mapping[str, Any]) -> list[Block]:
    for key in ("wh_period_15m", "wh_period"):
        if isinstance(attributes.get(key), Mapping):
            return _period_map_to_blocks(attributes[key], as_energy=True)
    if isinstance(attributes.get("watts"), Mapping):
        return _period_map_to_blocks(attributes["watts"], as_energy=False)
    for key in ("detailedForecast", "detailedHourly", "forecast"):
        items = attributes.get(key)
        if isinstance(items, list) and items and isinstance(items[0], Mapping):
            rows = {}
            for item in items:
                t = parse_time(item.get("period_start") or item.get("datetime") or item.get("start"))
                v = item.get("pv_estimate", item.get("watts", item.get("power")))
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    continue
                if t is None:
                    continue
                # Solcast reports kW
                rows[t] = v * 1000 if "pv_estimate" in item else v
            return _blocks_from_points(rows)
    return []


def _blocks_from_points(points: Mapping[float, float]) -> list[Block]:
    items = sorted(points.items())
    if not items:
        return []
    typical = _usual_gap([t for t, _v in items], 1800.0)
    ends = [min(t + typical, nxt) for (t, _v), (nxt, _w) in zip(items, items[1:])] + [items[-1][0] + typical]
    return [(t, end, max(0.0, v)) for (t, v), end in zip(items, ends)]


@dataclass
class SolarForecast:
    sources: list[list[Block]] = field(default_factory=list)
    method: str = "mean"
    scale: float = 1.0
    names: list[str] = field(default_factory=list)  # per source, for messages
    correction: Callable[[float], float] | None = None  # learned factor at a time (None: none)
    dropped: list[str] = field(default_factory=list)  # sources left out: they forecast (almost) nothing
    ranking: list[tuple[str, float]] = field(default_factory=list)  # for "best": (name, its own factor), closest first

    @property
    def available(self) -> bool:
        return any(self.sources)

    def drop_empty(self, start: float, end: float, share: float = 0.03, min_kwh: float = 0.5) -> list[str]:
        """Leave out a source that forecasts (almost) nothing in [start, end) while another one expects sun."""
        if len(self.sources) < 2 or self.method == "sum":  # a roof each: a small one is not an empty one
            return []
        totals = [sum(max(0.0, min(b, end) - max(a, start)) * w for a, b, w in src) / 3_600_000 for src in self.sources]
        top = max(totals)
        if top < min_kwh:
            return []
        keep = [k for k, t in enumerate(totals) if t >= share * top]
        names = self.names + [f"source {k + 1}" for k in range(len(self.names), len(self.sources))]
        self.dropped = [names[k] for k in range(len(self.sources)) if k not in keep]
        self.sources = [self.sources[k] for k in keep]
        self.names = [names[k] for k in keep]
        return self.dropped

    def raw(self) -> SolarForecast:
        """The same forecast without the learned correction."""
        return SolarForecast(self.sources, self.method, self.scale, self.names, None, self.dropped, self.ranking)

    def mean_power(self, start: float, end: float) -> float:
        values: list[float] = []
        if self.method == "best":
            for name, own in self.ranking:  # the closest source that covers this moment
                v = average_over(self.sources[self.names.index(name)], start, end) if name in self.names else None
                if v is not None:
                    values.append(v * own)
                    break
        for src in self.sources if not values else []:
            v = average_over(src, start, end)
            if v is not None:
                values.append(v)
                if self.method == "first":
                    break
        if not values:
            return 0.0
        if self.method == "median":
            out = median(values)
        elif self.method == "min":
            out = min(values)
        elif self.method == "max":
            out = max(values)
        elif self.method == "first":
            out = values[0]
        elif self.method == "sum":  # every source is another part of the panels
            out = sum(values)
        else:
            out = sum(values) / len(values)
        k = self.correction((start + end) / 2) if self.correction else 1.0
        return max(0.0, out * self.scale * k)

    def energy_kwh(self, start: float, end: float) -> float:
        return self.mean_power(start, end) * (end - start) / 3_600_000

    def per_source(self, start: float, end: float) -> Sequence[float | None]:
        return [average_over(src, start, end) for src in self.sources]


@dataclass
class SolarLearner:
    """How the forecast compares with what the panels produce, and the factor to correct it with.

    Per day the forecast and the measured energy are added up; the lasting factor is their ratio over the
    last two weeks (only days with some sun, trusted more with more days). Over the last 90 minutes the same
    ratio says how today goes; that holds for the next hours and fades out (halved every two hours) towards
    the lasting factor.
    """

    days: dict[str, list[float]] = field(default_factory=dict)  # day -> [forecast kWh, measured kWh]
    recent: list[list[float]] = field(default_factory=list)  # [quarter start, forecast W, measured W]
    KEEP_DAYS = 30
    LONG_DAYS = 14
    FULL_DAYS = 7  # with this many days the lasting factor counts in full
    NOW_S = 5400.0
    HALF_S = 7200.0

    def observe(self, day: str, start: float, forecast_w: float, measured_w: float, hours: float = 0.25) -> None:
        d = self.days.setdefault(day, [0.0, 0.0])
        d[0] += max(0.0, forecast_w) * hours / 1000
        d[1] += max(0.0, measured_w) * hours / 1000
        self.recent.append([start, max(0.0, forecast_w), max(0.0, measured_w)])
        self.recent = [r for r in self.recent if r[0] >= start - 6 * 3600]
        for k in sorted(self.days)[:-self.KEEP_DAYS]:
            del self.days[k]

    def factor(self, today: str | None = None) -> float:
        use = [v for k, v in sorted(self.days.items()) if k != today and v[0] >= 0.5 and v[1] > 0][-self.LONG_DAYS:]
        if len(use) < 2:
            return 1.0
        ratio = min(3.0, max(0.3, sum(v[1] for v in use) / sum(v[0] for v in use)))
        return 1.0 + (ratio - 1.0) * min(1.0, len(use) / self.FULL_DAYS)

    def nowcast(self, now: float) -> float | None:
        rows = [r for r in self.recent if r[0] >= now - self.NOW_S - 900]
        if len(rows) < 3:
            return None
        fc, meas = sum(r[1] for r in rows), sum(r[2] for r in rows)
        if fc < 150 or max(fc, meas) < 300:  # too little sun to tell
            return None
        return min(5.0, max(0.2, meas / fc))

    def scale_at(self, t: float, now: float, factor: float, nowcast: float | None) -> float:
        if nowcast is None:
            return factor
        w = 0.5 ** (max(0.0, t - now) / self.HALF_S)
        return factor + (nowcast - factor) * w

    def info(self, now: float, today: str | None = None) -> dict:
        use = [v for k, v in sorted(self.days.items()) if k != today and v[0] >= 0.5 and v[1] > 0][-self.LONG_DAYS:]
        return {"factor": round(self.factor(today), 3), "nowcast": None if (n := self.nowcast(now)) is None else round(n, 2),
                "days": len(use), "forecast_kwh": round(sum(v[0] for v in use), 1), "measured_kwh": round(sum(v[1] for v in use), 1)}

    def to_dict(self) -> dict:
        return {"days": self.days, "recent": self.recent}

    def restore(self, data: Mapping[str, Any]) -> None:
        self.days = {str(k): [float(v[0]), float(v[1])] for k, v in (data.get("days") or {}).items() if isinstance(v, list | tuple) and len(v) == 2}
        self.recent = [[float(x) for x in r] for r in (data.get("recent") or []) if isinstance(r, list | tuple) and len(r) == 3]


@dataclass
class SourceTracker:
    """How close each forecast source comes to what the panels really give.

    Per day it keeps what every source forecast for it on the evening before (the forecast a night of charging is
    planned with; without one, that of the early morning) and the energy measured. A source with a lasting
    difference (panels set up a little differently) is easy to correct, so sources are compared by how far off
    they are after their own correction, on the same days.
    """

    days: dict[str, dict[str, Any]] = field(default_factory=dict)  # day -> {"f": {source: kWh}, "m": kWh, "h": hours, "cut"}
    KEEP_DAYS = 60
    WINDOW = 21  # days the comparison looks back
    MIN_DAYS = 3  # days a source needs before it is compared
    MIN_HOURS = 22.0  # hours measured before a day counts

    def _day(self, day: str) -> dict[str, Any]:
        d = self.days.setdefault(day, {"f": {}, "m": 0.0, "h": 0.0, "cut": False})
        for k in sorted(self.days)[:-self.KEEP_DAYS]:
            del self.days[k]
        return d

    def forecast(self, day: str, name: str, kwh: float, replace: bool = True) -> None:
        f = self._day(day)["f"]
        if replace or name not in f:
            f[name] = round(max(0.0, kwh), 3)

    def measured(self, day: str, kwh: float, hours: float, cut: bool = False) -> None:
        """What the panels gave; ``cut``: HomeEMS limited the inverter, so the day says nothing of the forecast."""
        d = self._day(day)
        d["m"] += max(0.0, kwh)
        d["h"] += hours
        d["cut"] = bool(d["cut"] or cut)

    def _rows(self, name: str, today: str | None) -> dict[str, tuple[float, float]]:
        out = {k: (d["f"][name], d["m"]) for k, d in sorted(self.days.items())
               if k != today and not d["cut"] and d["h"] >= self.MIN_HOURS and name in d["f"]
               and max(d["f"][name], d["m"]) >= 0.2}
        return dict(list(out.items())[-self.WINDOW:])

    def outcomes(self, own: Mapping[str, float], used: str | None = None, method: str = "mean") -> dict[str, tuple[float, float]]:
        """Per whole day (what the plan reckoned with the evening before, what the panels gave) in kWh. ``own``: the
        sources with their correction; ``used``: the one the plan goes by (None: all of them, by ``method``)."""
        out = {}
        for k, d in self.days.items():
            f = [v * own[n] for n, v in d["f"].items() if n in own and used in (None, n)]
            if f and not d["cut"] and d["h"] >= self.MIN_HOURS:
                whole = {"sum": sum(f), "min": min(f), "max": max(f), "median": median(f), "first": f[0]}
                out[k] = (float(whole.get(method, sum(f) / len(f))), d["m"])
        return out

    @staticmethod
    def _factor(rows: Sequence[tuple[float, float]], start: float = 1.0) -> float:
        f, m = sum(r[0] for r in rows), sum(r[1] for r in rows)
        if len(rows) < 2 or f <= 0 or m <= 0:
            return start
        return start + (min(3.0, max(0.3, m / f)) - start) * min(1.0, len(rows) / 7)

    def rank(self, names: Sequence[str], today: str | None = None, start: float = 1.0) -> list[dict[str, Any]]:
        """The sources, closest first; one without enough days yet comes last, with ``error_kwh`` None. ``start``: the
        user's own factor, which what is learned takes the place of bit by bit in the first week."""
        rows = {n: self._rows(n, today) for n in dict.fromkeys(names)}
        ready = [n for n, r in rows.items() if len(r) >= self.MIN_DAYS]
        same = set.intersection(*(set(rows[n]) for n in ready)) if ready else set()
        out = []
        for n, r in rows.items():
            use = {k: v for k, v in r.items() if k in same} if n in ready and len(same) >= self.MIN_DAYS else r
            item = {"name": n, "days": len(use), "error_kwh": None, "error_pct": None, "ratio": None,
                    "factor": round(self._factor(list(r.values()), start), 3)}
            f, m = sum(v[0] for v in use.values()), sum(v[1] for v in use.values())
            if n in ready and m > 0:
                # each day judged with the correction the other days teach, not with its own outcome
                err = sum(abs(v[0] * self._factor([w for j, w in use.items() if j != k], start) - v[1]) for k, v in use.items())
                item.update(error_kwh=round(err / len(use), 2), error_pct=round(100 * err / m),
                            ratio=round(m / f, 2) if f > 0 else None)
            out.append(item)
        out.sort(key=lambda x: (x["error_kwh"] is None, x["error_kwh"] or 0.0))
        return out

    def to_dict(self) -> dict:
        return {"days": self.days}

    def restore(self, data: Mapping[str, Any]) -> None:
        self.days = {}
        for k, d in (data.get("days") or {}).items():
            if isinstance(d, Mapping) and isinstance(d.get("f"), Mapping):
                self.days[str(k)] = {"f": {str(n): float(v) for n, v in d["f"].items()}, "m": float(d.get("m") or 0.0),
                                     "h": float(d.get("h") or 0.0), "cut": bool(d.get("cut"))}
