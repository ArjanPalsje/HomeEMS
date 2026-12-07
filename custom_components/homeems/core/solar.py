"""Solar production forecast from one or more sources.

Each source is reduced to blocks ``(start, end, mean W)``. Supported inputs:

* Home Assistant energy forecast platforms (Forecast.Solar, Open-Meteo Solar
  Forecast, Solcast, ...): ``{"wh_hours": {iso: Wh}}``;
* sensor attributes: ``wh_period`` / ``wh_period_15m`` (``{iso: Wh}``),
  ``watts`` (``{iso: W}``), Solcast ``detailedForecast`` /
  ``detailedHourly`` (``[{period_start, pv_estimate (kW)}]``).

Several sources are combined per slot with ``mean``, ``median``, ``min``,
``max`` or ``first`` (first source that covers the slot), then multiplied
by ``scale`` (for example 0.9 to plan a little pessimistically).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from statistics import median
from typing import Any

from .prices import parse_time
from .timeline import average_over

Block = tuple[float, float, float]

COMBINE_METHODS = ["mean", "median", "min", "max", "first"]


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
    gaps = [b[0] - a[0] for a, b in zip(rows, rows[1:]) if b[0] > a[0]]
    typical = min(gaps) if gaps else 3600.0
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
    gaps = [b[0] - a[0] for a, b in zip(items, items[1:]) if b[0] > a[0]]
    typical = min(gaps) if gaps else 1800.0
    return [(t, t + typical, max(0.0, v)) for t, v in items]


@dataclass
class SolarForecast:
    sources: list[list[Block]] = field(default_factory=list)
    method: str = "mean"
    scale: float = 1.0

    @property
    def available(self) -> bool:
        return any(self.sources)

    def mean_power(self, start: float, end: float) -> float:
        values: list[float] = []
        for src in self.sources:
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
        else:
            out = sum(values) / len(values)
        return max(0.0, out * self.scale)

    def energy_kwh(self, start: float, end: float) -> float:
        return self.mean_power(start, end) * (end - start) / 3_600_000

    def per_source(self, start: float, end: float) -> Sequence[float | None]:
        return [average_over(src, start, end) for src in self.sources]
