"""Planning on clean power: what a kWh costs in the plan when its CO₂ counts too.

The plan minimises money. A surcharge per kWh taken from the grid, in proportion to the CO₂ of the power at that
moment, makes it choose the clean hours. ``mix``: a chosen price per kg CO₂ next to the electricity price. ``clean``: so
much that the CO₂ decides and the price only settles between hours that are about as clean. The surcharge only steers:
every amount shown is the real price.
"""

from __future__ import annotations

from collections.abc import Sequence

MODE_OFF, MODE_MIX, MODE_CLEAN = "off", "mix", "clean"
MODES = [MODE_OFF, MODE_MIX, MODE_CLEAN]
CLEAN_FACTOR = 4.0  # the spread of the CO₂ weighs this many times the spread of the price

Block = tuple[float, float, float]


def weight(mode: str, price_per_kg: float, prices: Sequence[float], grams: Sequence[float],
           clean_factor: float = CLEAN_FACTOR) -> float:
    """Currency per kg CO₂ in the plan."""
    if mode == MODE_MIX:
        return max(0.0, price_per_kg)
    if mode != MODE_CLEAN or not grams or not prices:
        return 0.0
    spread_g = max(grams) - min(grams)
    if spread_g < 5:
        return 0.0  # equally clean all day: the price decides
    spread_p = max(prices) - min(prices)
    level = sorted(abs(p) for p in prices)[len(prices) // 2]
    return clean_factor * max(spread_p, 0.25 * level) / (spread_g / 1000)


def surcharge(blocks: Sequence[Block], per_kg: float) -> list[Block]:
    """The CO₂ per kWh (g) as an amount per kWh, against its lowest value: what matters is the difference, and the
    level of the price stays what it is for everything that compares it with a fixed amount."""
    if not blocks or per_kg <= 0:
        return []
    low = min(v for _a, _b, v in blocks)
    return [(a, b, (v - low) / 1000 * per_kg) for a, b, v in blocks]


def mean_g(blocks: Sequence[Block], rows: Sequence[tuple[float, float, float]]) -> float | None:
    """The CO₂ per kWh of what was taken: ``rows`` are (start, end, W from the grid)."""
    kg = kwh = 0.0
    for s, e, w in rows:
        if w <= 0:
            continue
        for a, b, v in blocks:
            h = max(0.0, min(e, b) - max(s, a)) / 3600
            if h > 0:
                kwh += w * h / 1000
                kg += w * h / 1000 * v
    return kg / kwh if kwh > 0 else None
