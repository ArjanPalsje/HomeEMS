"""Room in the battery for sun the forecast did not see coming.

A battery filled from the grid on a cheap night has no room left when the day turns out sunnier than forecast: that sun
goes to the grid for little. Leaving it empty costs something too: on a grey day the energy is bought later, dearer.
So the plan does not reckon with one forecast but with a few ways the day can go, each with its chance:

* what every forecast source says of the day, each with its own lasting correction;
* the forecast times how far off it was on past days;
* until there are enough of those days, a usual spread.

The battery optimiser (``optimise(..., sun=...)``) takes the cheapest night over all of them together, with the real
prices: how much stays free follows from what a kWh costs at night, by day and in the evening, and what the grid pays.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .solar import SolarForecast
from .timeline import Slot, average_over

FULL_DAYS = 7  # with this many past days their spread counts in full, and the usual spread no longer
USUAL = ((0.5, 1.0), (0.8, 1.0), (1.0, 2.0), (1.2, 1.0), (1.6, 1.0))  # (times the forecast, weight)
MAX_RATIO = 4.0
SMALL_KWH = 0.3  # on a day with hardly any sun a few watt-hours are no large surprise
CASES = 4  # ways a day can go the optimiser reckons with
SUN_W = 20.0
# how much room to keep: how far the plan reckons with the ways the day can go; the rest is the plain forecast. Every
# step lies between not keeping room at all (0) and the full weighing (1)
ROOM_LEVELS = {"very_little": 0.35, "little": 0.6, "normal": 1.0}
SAME_DAY_S = 3 * 3600.0  # a shorter pause in the sun is still the same day

Curve = tuple[float, list[float]]  # (weight, solar power per slot)


@dataclass(frozen=True, slots=True)
class SunRun:
    """The sun of one day: slots ``first`` up to ``last``, and the ways it can go as (chance, W per slot)."""

    first: int
    last: int
    cases: tuple[tuple[float, tuple[float, ...]], ...]


def past_ratios(days: Mapping[str, tuple[float, float]], today: str | None = None, keep: int = 30) -> list[float]:
    """How many times the (corrected) forecast the panels gave, per past day of (forecast kWh, measured kWh)."""
    use = [v for k, v in sorted(days.items()) if k != today and max(v) >= SMALL_KWH][-keep:]
    return [min(MAX_RATIO, (m + SMALL_KWH) / (f + SMALL_KWH)) for f, m in use]


def curves(slots: Sequence[Slot], solar: SolarForecast, own: Mapping[str, float], ratios: Sequence[float],
           settled: Callable[[float], float] | None = None) -> list[Curve]:
    """The ways the sun can go. ``own``: each source's lasting correction; ``settled``: how much of the forecast at a
    time is known already from what the panels give now (0..1): there the ways come together."""
    base = [s.solar_w for s in slots]
    out: list[Curve] = []
    if solar.method != "sum" and len(solar.sources) > 1:  # with "sum" every source is another part of the panels
        for name, blocks in zip(solar.names, solar.sources):
            k = own.get(name, 1.0) * solar.scale
            found = [average_over(blocks, s.start, s.end) for s in slots]
            out.append((1.0 / len(solar.sources), [b if v is None else v * k for v, b in zip(found, base)]))
    trust = min(1.0, len(ratios) / FULL_DAYS)
    out += [(trust / len(ratios), [w * r for w in base]) for r in ratios]
    if trust < 1:
        whole = sum(w for _r, w in USUAL)
        share = (1 - trust) * (0.5 if out else 1.0)
        out += [(share * w / whole, [x * r for x in base]) for r, w in USUAL]
    if settled is not None:
        known = [min(1.0, max(0.0, settled((s.start + s.end) / 2))) for s in slots]
        out = [(p, [k * b + (1 - k) * w for w, b, k in zip(c, base, known)]) for p, c in out]
    return out


def sun_runs(slots: Sequence[Slot], ways: Sequence[Curve], cases: int = CASES, level: str = "normal") -> list[SunRun]:
    """Per day of sun the ways it can go, brought down to a few equally likely ones (from little to much sun). With a
    ``level`` below normal the forecast itself is one more way, with the chance the others leave."""
    if not ways:
        return []
    runs: list[list[int]] = []
    for k, s in enumerate(slots):
        if max(s.solar_w, *(c[k] for _p, c in ways)) <= SUN_W:
            continue
        if runs and s.start - slots[runs[-1][1]].end <= SAME_DAY_S:
            runs[-1][1] = k
        else:
            runs.append([k, k])
    total = sum(p for p, _c in ways)
    out = []
    for a, z in runs:
        span = range(a, z + 1)
        ranked = sorted(ways, key=lambda way: sum(way[1][k] * slots[k].hours for k in span))
        share = total / cases
        bins = [[0.0] * len(span) for _ in range(cases)]
        i, room = 0, share
        for p, curve in ranked:
            while p > 1e-12:
                take = min(p, room) if i < cases - 1 else p
                for j, k in enumerate(span):
                    bins[i][j] += curve[k] * take / share
                p, room = p - take, room - take
                if room <= 1e-12 and i < cases - 1:
                    i, room = i + 1, share
        weight = ROOM_LEVELS.get(level, 1.0)
        found = tuple((weight / cases, tuple(b)) for b in bins)
        plain = ((1 - weight, tuple(slots[k].solar_w for k in span)),) if weight < 1 else ()
        out.append(SunRun(a, z + 1, found + plain))
    return out


def room_info(slots: Sequence[Slot], runs: Sequence[SunRun], dispatch: Sequence[Any], capacity_kwh: float, max_soc: float,
              surplus: Callable[[Slot, float], float]) -> dict[str, float] | None:
    """For the first day of sun still to begin: what the plan leaves free in the battery and what may come."""
    for run in runs:
        if run.first == 0 or run.last > len(dispatch):
            continue
        span = range(run.first, run.last)

        def kwh(power: Sequence[float], span=span) -> float:
            return sum(surplus(slots[k], w) * slots[k].hours / 1000 for k, w in zip(span, power))

        high = max(kwh(c) for _p, c in run.cases)
        if high < 0.1:
            continue
        soc = dispatch[run.first - 1].soc
        return {"start": slots[run.first].start, "end": slots[run.last - 1].end, "soc": round(soc, 1),
                "room_kwh": round(max(0.0, max_soc - soc) * capacity_kwh / 100, 2),
                "expected_kwh": round(kwh([slots[k].solar_w for k in span]), 2), "high_kwh": round(high, 2)}
    return None
