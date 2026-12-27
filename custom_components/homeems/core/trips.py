"""Departures from a calendar and the distance of a trip.

An event with a start time (not a whole-day one), and with the chosen word in its title or description when one is
set, is a departure: ``lead_s`` before its start. Its location gives the distance: coordinates in the text, the name
of a zone, or an address looked up elsewhere (by the caller). The road is taken as the distance as the crow flies
times ``ROAD_FACTOR``.
"""

from __future__ import annotations

from datetime import datetime
import math
import re
from typing import Any, Iterable

ROAD_FACTOR = 1.3  # roads are longer than the straight line
EARTH_KM = 6371.0
_COORDS = re.compile(r"^\s*(-?\d{1,2}(?:\.\d+)?)\s*[,; ]\s*(-?\d{1,3}(?:\.\d+)?)\s*$")


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * EARTH_KM * math.asin(min(1.0, math.sqrt(h)))


def road_km(home: tuple[float, float], there: tuple[float, float]) -> float:
    """One way by road (estimated)."""
    return haversine_km(home, there) * ROAD_FACTOR


def parse_coords(text: str | None) -> tuple[float, float] | None:
    m = _COORDS.match(text or "")
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 else None


def match_zone(text: str | None, zones: Iterable[tuple[str, float, float]]) -> tuple[float, float] | None:
    """A zone (name, latitude, longitude) the location names: the same name, or the name as a word in it."""
    loc = (text or "").strip().lower()
    if not loc:
        return None
    best = None
    for name, lat, lon in zones:
        n = (name or "").strip().lower()
        if not n:
            continue
        if n == loc:
            return (lat, lon)
        if len(n) >= 4 and re.search(r"(^|\W)" + re.escape(n) + r"($|\W)", loc) and (best is None or len(n) > best[0]):
            best = (len(n), (lat, lon))
    return best[1] if best else None


def _ts(value: Any) -> float | None:
    """The moment of an event's start or end; None for a whole day (a date without a time)."""
    if isinstance(value, datetime):
        return value.timestamp() if value.tzinfo else None
    if not isinstance(value, str) or len(value) <= 10:
        return None
    try:
        d = datetime.fromisoformat(value)
    except ValueError:
        return None
    return d.timestamp() if d.tzinfo else None


def next_departure(events: Iterable[dict], now: float, lead_s: float, word: str | None = None) -> dict | None:
    """The first event that is a departure still to come: {"at", "start", "title", "location"}."""
    word = (word or "").strip().lower()
    best: dict[str, Any] | None = None
    for ev in events or []:
        start = _ts(ev.get("start"))
        if start is None:
            continue
        title, desc = str(ev.get("summary") or ""), str(ev.get("description") or "")
        if word and word not in title.lower() and word not in desc.lower():
            continue
        at = start - max(0.0, lead_s)
        if at <= now:
            continue
        if best is None or at < best["at"]:
            best = {"at": at, "start": start, "title": title, "location": str(ev.get("location") or "").strip()}
    return best


def day_stops(events: Iterable[dict], first_start: float, day_end: float, word: str | None = None) -> list[dict]:
    """The departures of one day, from the first one on, in order of their start: {"start", "title", "location"}.
    The same filter as ``next_departure``; a whole-day event is no stop."""
    word = (word or "").strip().lower()
    out: dict[tuple, dict] = {}
    for ev in events or []:
        start = _ts(ev.get("start"))
        if start is None or start < first_start - 1 or start >= day_end:
            continue
        title, desc = str(ev.get("summary") or ""), str(ev.get("description") or "")
        if word and word not in title.lower() and word not in desc.lower():
            continue
        loc = str(ev.get("location") or "").strip()
        out.setdefault((start, title, loc), {"start": start, "title": title, "location": loc})
    return sorted(out.values(), key=lambda x: x["start"])


def route_km(home: tuple[float, float], places: list[tuple[float, float] | None]) -> tuple[list[float | None], float, float]:
    """Home, the places in order, and home again, by road (estimated): the distance to each place from where the car
    was before it (None for a place that is not known: the car is taken to stay where it was), the way back home,
    and the total."""
    legs: list[float | None] = []
    here = home
    for place in places:
        if place is None:
            legs.append(None)
            continue
        legs.append(road_km(here, place))
        here = place
    back = road_km(here, home)
    return legs, back, sum(x for x in legs if x is not None) + back


def trip_soc(round_trip_km: float, reserve_km: float, km_per_pct: float | None) -> float | None:
    """The state of charge (%) a trip there and back needs, with the reserve left on return."""
    if not km_per_pct or km_per_pct <= 0 or round_trip_km <= 0:
        return None
    return min(100.0, (round_trip_km + max(0.0, reserve_km)) / km_per_pct)
