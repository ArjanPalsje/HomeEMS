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
        if key in item:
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
    out = sorted(by_start.values())
    # drop overlaps: cut a block where the next one starts
    cleaned: list[Block] = []
    for block in out:
        if cleaned and block[0] < cleaned[-1][1]:
            prev = cleaned[-1]
            cleaned[-1] = (prev[0], block[0], prev[2])
        cleaned.append(block)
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
