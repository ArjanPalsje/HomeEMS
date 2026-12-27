"""Parse price forecasts from the attributes of price sensors.

Price integrations publish their forecast in many shapes. This module turns
the common ones into ``(start, end, value)`` blocks with epoch seconds:

* lists of dicts with a start key (``from``, ``start``, ``start_time``,
  ``time``, ``datetime``, ``startsAt``, ``period_start``), an optional end
  key (``till``, ``end``, ``end_time``, ``until``, ``endsAt``) and a value
  key (``total_price_eur_kwh``, ``total``, ``price``, ``value``, ...);
  this covers Frank Energie, Nord Pool (``raw_today``/``raw_tomorrow``),
  ENTSO-e, Tibber-style and most template sensors;
* dicts that map an ISO timestamp to a number.

Missing end times are derived from the next start or from the most common
interval length.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

START_KEYS = ("from", "start", "start_time", "starttime", "time", "datetime", "startsAt", "starts_at", "period_start", "date")
END_KEYS = ("till", "end", "end_time", "endtime", "until", "endsAt", "ends_at", "period_end")
VALUE_KEYS = (
    "total_price_eur_kwh",
    "total",
    "price_total",
    "total_price",
    "price",
    "value",
    "price_eur_kwh",
    "electricity_price",
    "energy_price",
    "market_price",
    "price_per_kwh",  # EPEX Spot
    "per_kwh",  # Amber
    "marketprice",  # aWATTar, Energy-Charts (EUR/MWh: set the scale)
    "value_inc_vat",  # Octopus Energy (its rates are event entities with a "rates" list)
)

Block = tuple[float, float, float]


def parse_time(value: Any) -> float | None:
    """Epoch seconds from an ISO string, datetime or epoch number."""
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return None
        return value.timestamp()
    if isinstance(value, (int, float)):
        # milliseconds vs seconds
        return float(value) / 1000.0 if value > 1e11 else float(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
        if dt.tzinfo is None:
            return None
        return dt.timestamp()
    return None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if out != out or out in (float("inf"), float("-inf")):
        return None
    return out


def _pick(item: Mapping[str, Any], keys: Iterable[str], preferred: str | None = None) -> Any:
    if preferred and preferred in item:
        return item[preferred]
    for key in keys:
        if item.get(key) is not None:  # an empty field does not hide a filled one
            return item[key]
    return None


def _from_list(items: list[Any], value_key: str | None) -> list[tuple[float, float | None, float]]:
    rows: list[tuple[float, float | None, float]] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        start = parse_time(_pick(item, START_KEYS))
        value = _number(_pick(item, VALUE_KEYS, value_key))
        if start is None or value is None:
            continue
        end = parse_time(_pick(item, END_KEYS))
        rows.append((start, end, value))
    return rows


def _from_mapping(data: Mapping[str, Any]) -> list[tuple[float, float | None, float]]:
    rows: list[tuple[float, float | None, float]] = []
    for key, val in data.items():
        start = parse_time(key)
        value = _number(val)
        if start is not None and value is not None:
            rows.append((start, None, value))
    return rows


def _close(rows: list[tuple[float, float | None, float]]) -> list[Block]:
    rows = sorted({r[0]: r for r in rows}.values())
    if not rows:
        return []
    gaps = [b[0] - a[0] for a, b in zip(rows, rows[1:]) if b[0] > a[0]]
    typical = max(set(gaps), key=gaps.count) if gaps else 3600.0
    out: list[Block] = []
    for i, (start, end, value) in enumerate(rows):
        if end is None or end <= start:
            nxt = rows[i + 1][0] if i + 1 < len(rows) else start + typical
            end = min(nxt, start + typical) if nxt > start else start + typical
        out.append((start, end, value))
    return out


def parse_forecast(
    attributes: Mapping[str, Any],
    attribute: str | None = None,
    value_key: str | None = None,
    scale: float = 1.0,
) -> list[Block]:
    """Blocks from one entity's attributes.

    ``attribute`` restricts parsing to one attribute; otherwise every
    attribute that parses is used and merged (later blocks win on equal start).
    ``scale`` converts units, e.g. 0.01 for ct/kWh or 0.001 for EUR/MWh.
    """
    candidates: list[Any]
    if attribute:
        candidates = [attributes.get(attribute)]
    else:
        candidates = list(attributes.values())
    rows: list[tuple[float, float | None, float]] = []
    for cand in candidates:
        if isinstance(cand, list):
            rows.extend(_from_list(cand, value_key))
        elif isinstance(cand, Mapping) and not attribute:
            # only bare {timestamp: value} maps, never nested objects like ``full_block``
            rows.extend(_from_mapping(cand))
        elif isinstance(cand, Mapping):
            rows.extend(_from_mapping(cand))
    blocks = _close(rows)
    return [(s, e, v * scale) for s, e, v in blocks]


def merge_blocks(*sources: Iterable[Block]) -> list[Block]:
    """Merge block lists; on equal start time the later source wins."""
    by_start: dict[float, Block] = {}
    for src in sources:
        for block in src:
            by_start[block[0]] = block
    # overlaps: the block that starts later wins; what a longer block has left after it (an hour around a quarter)
    # stays, so no hole appears in the prices
    cleaned: list[Block] = []
    rest: list[Block] = []  # blocks cut short whose tail is still open, innermost last

    def tails(until: float) -> None:
        while rest and cleaned[-1][1] < until:
            _s, e, v = rest[-1]
            a = cleaned[-1][1]
            if e > a:
                cleaned.append((a, min(e, until), v))
            if e <= until:
                rest.pop()

    for block in sorted(by_start.values()):
        if block[1] <= block[0]:
            continue
        tails(block[0])
        if cleaned and block[0] < cleaned[-1][1]:
            prev = cleaned[-1]
            cleaned[-1] = (prev[0], block[0], prev[2])
            if prev[1] > block[1]:
                rest.append(prev)
        cleaned.append(block)
    tails(float("inf"))
    return [b for b in cleaned if b[1] > b[0]]


def coverage_end(blocks: list[Block], start: float) -> float:
    """End of the continuous coverage that contains ``start`` (or ``start``)."""
    t = start
    for b0, b1, _ in sorted(blocks):
        if b1 <= t:
            continue
        if b0 > t + 1:
            break
        t = b1
    return t


# --------------------------------------------------------------------- day blocks (24 / 96 values)


def _numbers(value: Any) -> list[float] | None:
    """A list that only holds numbers (or None for gaps), else None."""
    if not isinstance(value, list) or not value:
        return None
    out: list[float] = []
    for item in value:
        if item is None:
            out.append(float("nan"))
            continue
        num = _number(item)
        if num is None:
            return None
        out.append(num)
    return out


# a positional list holds one value per hour, half hour or quarter of the local day
POSITIONAL_STEPS = (3600.0, 1800.0, 900.0)


def positional_step(count: int, day_start: float, day_end: float) -> float | None:
    """The length of one value when ``count`` values fill the local day [day_start, day_end), else None.

    The day has 23, 24 or 25 hours (daylight saving), so a valid list has 23/24/25 hourly, 46/48/50 half-hourly
    or 92/96/100 quarter values. Any other count (say 95 on a normal day: a quarter is missing, but which one?)
    cannot be placed in time.
    """
    length = day_end - day_start
    if count <= 0 or length <= 0:
        return None
    for step in POSITIONAL_STEPS:
        if abs(count * step - length) < 1:
            return step
    return None


def positional_error(count: int, day_start: float, day_end: float) -> str | None:
    """Why ``count`` positional values do not fit the local day (None: they do)."""
    if positional_step(count, day_start, day_end) is not None:
        return None
    hours = (day_end - day_start) / 3600
    valid = ", ".join(str(int(round(hours * 3600 / s))) for s in POSITIONAL_STEPS)
    return f"{count} values do not fit a day of {hours:g} h (expected {valid})"


def blocks_from_values(values: list[float], day_start: float, day_end: float, scale: float = 1.0) -> list[Block]:
    """Positional prices for one local day: one value per hour, half hour or quarter.

    The count must fit the length of the local day (23/24/25 or 92/96/100 on daylight-saving days, see
    ``positional_step``); a list that does not fit gives no blocks (an explicit gap) instead of being stretched
    over the day. Gaps (NaN) are skipped and stay gaps.
    """
    if not values or day_end <= day_start:
        return []
    step = positional_step(len(values), day_start, day_end)
    if step is None:
        return []
    out: list[Block] = []
    for i, v in enumerate(values):
        if v != v:  # NaN
            continue
        out.append((day_start + i * step, day_start + (i + 1) * step, v * scale))
    return out


def parse_day(
    attributes: Mapping[str, Any],
    attribute: str | None,
    day_start: float,
    day_end: float,
    value_key: str | None = None,
    scale: float = 1.0,
) -> list[Block]:
    """Prices for one day from an attribute.

    A plain list of numbers is positional (24 / 96 per day). Lists of dicts
    or ``{timestamp: price}`` maps carry their own times. Without
    ``attribute`` every attribute with timestamps is used.
    """
    if attribute:
        nums = _numbers(attributes.get(attribute))
        if nums is not None:
            return blocks_from_values(nums, day_start, day_end, scale)
    return parse_forecast(attributes, attribute, value_key, scale)


def positional(attributes: Mapping[str, Any], attribute: str | None) -> bool:
    """Whether ``attribute`` is a list of bare numbers: its place in time is only the day it is read on."""
    return attribute is not None and attribute != "" and _numbers(attributes.get(attribute)) is not None


def day_list_error(attributes: Mapping[str, Any], attribute: str | None, day_start: float, day_end: float) -> str | None:
    """Why the positional list in ``attribute`` does not fit the local day (None: it fits or is not positional)."""
    if not attribute:
        return None
    nums = _numbers(attributes.get(attribute))
    return positional_error(len(nums), day_start, day_end) if nums is not None else None


# --------------------------------------------------------------------- profile from history


def profile_from_history(
    points: list[tuple[float, float]], slot_s: float, offset_fn, until: float, days: int = 7,
) -> dict[int, float]:
    """Time-weighted mean price per slot of the day over the last ``days``.

    ``points`` are (timestamp, price) state changes in time order; each value
    holds until the next point (the last until ``until``). ``offset_fn(ts)``
    gives the seconds since local midnight, so the profile follows local time.
    """
    sums: dict[int, float] = {}
    weights: dict[int, float] = {}
    start_limit = until - days * 86400
    pts = sorted(p for p in points if p[1] == p[1])
    for i, (t0, value) in enumerate(pts):
        t1 = pts[i + 1][0] if i + 1 < len(pts) else until
        t0 = max(t0, start_limit)
        t = t0
        while t < t1:
            off = offset_fn(t)
            slot = int(off // slot_s)
            nxt = min(t1, t + (slot + 1) * slot_s - off)
            if nxt <= t:
                nxt = t1
            sums[slot] = sums.get(slot, 0.0) + value * (nxt - t)
            weights[slot] = weights.get(slot, 0.0) + (nxt - t)
            t = nxt
    return {k: sums[k] / weights[k] for k in sums if weights[k] > 0}


def blocks_from_profile(
    profile: dict[int, float], start: float, end: float, slot_s: float, offset_fn, fallback: float,
) -> list[Block]:
    """Blocks from a slot-of-day profile; missing slots use ``fallback``."""
    out: list[Block] = []
    t = start
    while t < end:
        off = offset_fn(t)
        slot = int(off // slot_s)
        nxt = min(end, t + (slot + 1) * slot_s - off)
        if nxt <= t:
            nxt = min(end, t + slot_s)
        out.append((t, nxt, profile.get(slot, fallback)))
        t = nxt
    return out
