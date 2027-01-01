"""Time-slot helpers shared by the planners."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
import math

HOUR = 3600.0


@dataclass(slots=True)
class Slot:
    """One planning interval with every known input for that interval.

    Powers are averages over the slot in W, prices in currency per kWh.
    ``fixed_load_w`` is load the home battery may not supply (for example an
    EV that must charge from the grid); ``load_w`` is load it may supply.
    """

    start: float
    end: float
    import_price: float
    export_price: float
    load_w: float = 0.0
    fixed_load_w: float = 0.0
    solar_w: float = 0.0
    loads: dict[str, float] = field(default_factory=dict)
    expected_w: float | None = None  # the house use expected, without planning margin (for display)
    predicted: float | None = None  # a predicted import price (no known price yet); ``import_price`` adds caution
    solar_free: bool = False  # self-consumption: own solar power counts as free in the plan (not as export missed)
    extra: float = 0.0  # what ``import_price`` holds on top of the price paid, only to steer the plan (CO₂)
    # the part of ``fixed_load_w`` that comes after the home battery in the order of the solar surplus (a car): the
    # battery takes the sun first and this load the grid, as the control does it
    after_battery_w: float = 0.0

    @property
    def hours(self) -> float:
        return (self.end - self.start) / HOUR

    @property
    def surplus_w(self) -> float:
        """The sun that all loads leave; below zero: what they take from the grid."""
        return self.solar_w - self.load_w - self.fixed_load_w

    @property
    def paid_price(self) -> float:
        return self.import_price - self.extra

    @property
    def expected_price(self) -> float:
        """The price to show amounts with: for a predicted hour the prediction itself, without the caution on top."""
        return self.paid_price if self.predicted is None else self.predicted

    @property
    def solar_price(self) -> float:
        """What a kWh of own solar power costs a load in the plan: the export price it does not earn, or nothing
        with self-consumption (a negative export price still counts: using the sun then saves paying to export)."""
        return min(self.export_price, 0.0) if self.solar_free else self.export_price


def floor_to(ts: float, step: float) -> float:
    """Round ``ts`` down to a multiple of ``step`` seconds (UTC based)."""
    return math.floor(ts / step) * step


def overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    """Length of the overlap of [a0, a1) and [b0, b1)."""
    return max(0.0, min(a1, b1) - max(a0, b0))


def build_grid(start: float, end: float, step: float) -> list[tuple[float, float]]:
    """Slots from ``start`` to ``end``; the first is shortened to align to ``step``."""
    out: list[tuple[float, float]] = []
    t = start
    while t < end - 1e-6:
        nxt = min(end, floor_to(t, step) + step)
        if nxt - t < 1e-6:
            nxt = min(end, t + step)
        out.append((t, nxt))
        t = nxt
    return out


def average_over(
    points: Sequence[tuple[float, float, float]], start: float, end: float
) -> float | None:
    """Time-weighted mean of piecewise-constant ``(start, end, value)`` blocks."""
    total = 0.0
    covered = 0.0
    for p0, p1, value in points:
        ov = overlap(start, end, p0, p1)
        if ov > 0:
            total += value * ov
            covered += ov
    if covered <= 0:
        return None
    return total / covered


def interp_curve(points: Sequence[tuple[float, float]], x: float) -> float:
    """Linear interpolation in a sorted ``(x, y)`` table, clamped at the ends."""
    if not points:
        raise ValueError("empty curve")
    pts = sorted(points)
    if x <= pts[0][0]:
        return pts[0][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1:
            if x1 == x0:
                return y1
            return y0 + (x - x0) / (x1 - x0) * (y1 - y0)
    return pts[-1][1]


def expected_roundtrip(charge: Sequence[tuple[float, float]], discharge: Sequence[tuple[float, float]],
                       powers_w: Sequence[float]) -> float | None:
    """The round trip these efficiency curves give at the powers a battery really worked at (+ charging, in steps of
    equal length); None when it hardly charged or discharged."""
    e_in = stored = e_out = taken = 0.0
    for w in powers_w:
        if w > 50:
            e_in += w
            stored += w * interp_curve(charge, w)
        elif w < -50:
            e_out -= w
            taken -= w / max(0.01, interp_curve(discharge, -w))
    if e_in < 4000 or e_out < 4000:  # 1 kWh each, in quarters of an hour
        return None
    return stored / e_in * e_out / taken
