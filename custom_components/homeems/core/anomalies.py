"""Standby use that creeps up, and devices that use more than they did.

Standby: the quietest hours of the night (the median of the three lowest hours before six) are what the house uses when
nobody does anything. The last nights are compared with the weeks before. Devices: the energy of the last days against
the usual range of that same device. Both need clearly more than the normal variation before they say anything, and
both only look at days that were really measured.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

NIGHT = range(0, 6)
RECENT = 3  # nights / days that must agree
MIN_BEFORE = 10
KEEP = 60

SENSITIVITY = {"low": 1.6, "normal": 1.0, "high": 0.6}


def median(values: Sequence[float]) -> float:
    v = sorted(values)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def spread(values: Sequence[float]) -> float:
    """The usual deviation (median absolute deviation, on the scale of a standard deviation)."""
    m = median(values)
    return 1.4826 * median([abs(v - m) for v in values])


def standby_nights(hours: dict[tuple[str, int], float]) -> list[tuple[str, float]]:
    """Per night the standby use (W) from ``{(day, hour): mean W}``."""
    per: dict[str, list[float]] = {}
    for (day, hour), w in hours.items():
        if hour in NIGHT:
            per.setdefault(day, []).append(w)
    return [(d, round(median(sorted(v)[:3]), 1)) for d, v in sorted(per.items()) if len(v) >= 4][-KEEP:]


@dataclass
class Rise:
    now: float
    before: float
    since: str

    @property
    def more(self) -> float:
        return self.now - self.before


def standby_rise(nights: Sequence[tuple[str, float]], sensitivity: str = "normal") -> Rise | None:
    """The last nights are all clearly above the weeks before."""
    if len(nights) < RECENT + MIN_BEFORE:
        return None
    last, before = nights[-RECENT:], nights[-RECENT - 28:-RECENT]
    k = SENSITIVITY.get(sensitivity, 1.0)
    base = median([w for _d, w in before])
    limit = base + k * max(30.0, 0.2 * base, 3 * spread([w for _d, w in before]))
    if min(w for _d, w in last) <= limit:
        return None
    since = last[0][0]
    for d, w in reversed(before):  # it may have started earlier than the last nights
        if w <= limit:
            break
        since = d
    return Rise(median([w for _d, w in last]), base, since)


def device_rise(days: Sequence[tuple[str, float]], sensitivity: str = "normal") -> Rise | None:
    """``days``: (day, kWh) of one device, every measured day (0 when it was not used). Compared per day it was used,
    so a machine used more often is not a defect; the last three days of use must all be high."""
    used = [(d, v) for d, v in days if v >= 0.05]
    if len(used) < RECENT + MIN_BEFORE:
        return None
    last, before = used[-RECENT:], used[-RECENT - 28:-RECENT]
    k = SENSITIVITY.get(sensitivity, 1.0)
    vals = [v for _d, v in before]
    base = median(vals)
    limit = base + k * max(0.3, 0.25 * base, 3 * spread(vals))
    if min(v for _d, v in last) <= limit:
        return None
    return Rise(median([v for _d, v in last]), base, last[0][0])
