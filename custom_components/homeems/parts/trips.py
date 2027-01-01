"""Trips from calendars and their distance."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
import time

from homeassistant.util import dt as dt_util

from ..const import (
    CONF_EV_CALENDAR, CONF_EV_CALENDAR_URL, CONF_EV_CALENDAR_FILTER, CONF_EV_CALENDAR_LEAD_MIN,
    CONF_EV_CALENDAR_DISTANCE, CONF_EV_CALENDAR_ROUTE, CONF_EV_CALENDAR_GEOCODE, DEPARTURE_MAX_DAYS,
)
from ..core import trips as trip_calc
from .common import ChargerRuntime, ICAL_MAX_BYTES, TRIP_REFRESH_S, _f

_LOGGER = logging.getLogger(__name__)


class TripPart:
    """Trips from calendars and their distance. A part of :class:`..runtime.HomeEMSRuntime`."""

    async def async_refresh_trips(self, calendar: str | None = None) -> int:
        """Read the calendars again now (an event added, changed or removed on the dashboard): the plan follows at
        once instead of at the next quarter-hour read. ``calendar``: only the chargers that follow it. The number
        of chargers read again."""
        n = 0
        for ch in self.chargers.values():
            if calendar is None or ch.conf.get(CONF_EV_CALENDAR) == calendar:
                ch.trip_checked = 0.0
                n += 1
        if n:
            await self._refresh_trips(time.time())
        return n

    async def _refresh_trips(self, now: float) -> None:
        """Read the next departure from each charger's calendar (every 15 minutes, and when the last one passed)."""
        try:
            for ch in list(self.chargers.values()):
                try:
                    await self._refresh_trip(now, ch)
                except Exception:  # noqa: BLE001 - one calendar must not keep the others from being read
                    self._log_failure(f"trip:{ch.subentry_id}", f"Reading the next trip of {ch.name} failed")
        finally:
            self._trips_busy = False

    async def _refresh_trip(self, now: float, ch: ChargerRuntime) -> None:
        cal, url = ch.conf.get(CONF_EV_CALENDAR), ch.conf.get(CONF_EV_CALENDAR_URL)
        if not cal and not url:
            if ch.trip is not None:
                ch.trip = None
                self.request_replan()
            return
        passed = ch.trip is not None and ch.trip["at"] <= now
        if now - ch.trip_checked < TRIP_REFRESH_S and not passed:
            return
        ch.trip_checked = now
        read: dict[str, list[dict]] = {}
        if cal:
            try:
                resp = await self.hass.services.async_call(
                    "calendar", "get_events", {"entity_id": cal, "duration": {"days": DEPARTURE_MAX_DAYS}},
                    blocking=True, return_response=True)
                read["calendar"] = ((resp or {}).get(cal) or {}).get("events") or []
            except Exception as err:  # noqa: BLE001 - a calendar that is gone must not stop the rest
                _LOGGER.debug("Reading calendar %s failed: %s", cal, err)
        if url:
            feed = await self._read_ical(ch, url, now)
            if feed is not None:
                read["feed"] = feed
        if not read:
            return
        # one of the two that cannot be read now: its events of the last time, or its trip would be gone meanwhile
        ch.trip_events.update(read)
        events = self.extras.filter_events(ch, [ev for part in ch.trip_events.values() for ev in part], now)
        trip = trip_calc.next_departure(events, now, _f(ch.conf, CONF_EV_CALENDAR_LEAD_MIN) * 60,
                                        ch.conf.get(CONF_EV_CALENDAR_FILTER))
        if trip is not None and ch.conf.get(CONF_EV_CALENDAR_DISTANCE):
            await self._trip_distance(ch, trip, events)
        if ch.trip_checked != now:
            return  # asked to read again meanwhile (this trip skipped, an event changed): that reading decides
        old = ch.trip or {}
        ch.trip = trip
        if old.get("at") != (trip or {}).get("at") or old.get("km") != (trip or {}).get("km") \
                or old.get("stops") != (trip or {}).get("stops"):
            self.request_replan()
            self._notify()

    async def _trip_distance(self, ch: ChargerRuntime, trip: dict, events: list[dict]) -> None:
        """The distance of the trip: there and back for one event; with "all events of that day as one trip" on and
        more events that day: home, each event in turn and home again, with the distance of each part in
        ``trip["stops"]`` ({"title", "start", "location", "km" from the place before, "found"}) and ``trip["back_km"]``."""
        lookup = bool(ch.conf.get(CONF_EV_CALENDAR_GEOCODE))
        home = (self.hass.config.latitude, self.hass.config.longitude)
        stops = [trip]
        if ch.conf.get(CONF_EV_CALENDAR_ROUTE):
            local = dt_util.as_local(dt_util.utc_from_timestamp(trip["start"]))
            day_end = dt_util.start_of_local_day(local + timedelta(days=1)).timestamp()
            stops = trip_calc.day_stops(events, trip["start"], day_end, ch.conf.get(CONF_EV_CALENDAR_FILTER)) or [trip]
        if len(stops) < 2:
            if not trip["location"]:
                return
            there = await self._locate(trip["location"], lookup)
            trip["found"] = there is not None
            trip["km"] = round(2 * trip_calc.road_km(home, there), 1) if there is not None else None
            return
        places = [await self._locate(s["location"], lookup) if s["location"] else None for s in stops]
        legs, back, total = trip_calc.route_km(home, places)
        trip["stops"] = [{"title": s["title"], "start": s["start"], "location": s["location"],
                          "km": round(km, 1) if km is not None else None, "found": p is not None}
                         for s, p, km in zip(stops, places, legs)]
        trip["back_km"] = round(back, 1)
        # the first event decides whether the distance is known (as with one event); a later one not found is
        # skipped, the card says so
        trip["found"] = places[0] is not None if trip["location"] else None
        known = any(p is not None for p in places)
        trip["km"] = round(total, 1) if known else None

    async def _read_ical(self, ch: ChargerRuntime, url: str, now: float) -> list[dict] | None:
        """The events of the charger's iCalendar feed for the coming days; None when it cannot be read (a notice
        says so after an hour, the last trip found stays meanwhile)."""
        import aiohttp  # noqa: PLC0415
        from homeassistant.helpers.aiohttp_client import async_get_clientsession  # noqa: PLC0415

        from ..core import ical  # noqa: PLC0415

        nid = f"ical_{ch.subentry_id}"
        err: str | None = None
        text = None
        try:
            async with async_get_clientsession(self.hass).get(
                    ical.to_url(url), timeout=aiohttp.ClientTimeout(total=30),
                    headers={"Accept": "text/calendar, */*"}) as resp:
                if resp.status != 200:
                    err = f"HTTP {resp.status}"
                else:
                    # to the end: one read gives only what has arrived so far
                    raw, stream = bytearray(), resp.content
                    while len(raw) <= ICAL_MAX_BYTES and (part := await stream.read(65536)):
                        raw += part
                    if len(raw) > ICAL_MAX_BYTES:
                        err = "too_large"
                    else:
                        text = raw.decode(resp.charset or "utf-8", errors="replace")
        except Exception as e:  # noqa: BLE001 - offline, wrong address: tried again in 15 minutes
            err = type(e).__name__
        if text is not None and "BEGIN:VCALENDAR" not in text[:4096].upper():
            text, err = None, "not_ical"
        if text is not None and "END:VCALENDAR" not in text[-4096:].upper():
            text, err = None, "incomplete"  # cut off on the way: events would be missing without a word
        if text is None:
            _LOGGER.debug("Reading the calendar feed of %s failed: %s", ch.name, err)
            first = self._ical_failing.setdefault(ch.subentry_id, now)
            if now - first >= 3600 and self.notices.post(nid, "ical", now, "warning", {"charger": ch.name, "error": err}):
                self._schedule_save()
            return None
        self._ical_failing.pop(ch.subentry_id, None)
        self.notices.clear(nid)
        start = dt_util.utc_from_timestamp(now)
        tz = dt_util.get_time_zone(self.hass.config.time_zone) or dt_util.UTC
        return await self.hass.async_add_executor_job(
            ical.events_between, text, start, start + timedelta(days=DEPARTURE_MAX_DAYS), tz)

    async def _locate(self, text: str, lookup: bool) -> tuple[float, float] | None:
        """Where a location is: coordinates in it, a zone by its name, or (when allowed) an address at OpenStreetMap."""
        found = trip_calc.parse_coords(text)
        if found is not None:
            return found
        zones = [(st.attributes.get("friendly_name") or st.object_id, float(st.attributes["latitude"]),
                  float(st.attributes["longitude"])) for st in self.hass.states.async_all("zone")
                 if st.attributes.get("latitude") is not None and st.attributes.get("longitude") is not None]
        found = trip_calc.match_zone(text, zones)
        if found is not None or not lookup:
            return found
        key = " ".join(text.lower().split())
        if key in self._geo:
            v = self._geo[key]
            return (v[0], v[1]) if v else None
        import aiohttp  # noqa: PLC0415
        from homeassistant.helpers.aiohttp_client import async_get_clientsession  # noqa: PLC0415

        wait = self._geo_t + 1.1 - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)  # several addresses of one day: one lookup a second
        self._geo_t = time.monotonic()
        try:
            async with async_get_clientsession(self.hass).get(
                    "https://nominatim.openstreetmap.org/search",
                    params={"q": text, "format": "json", "limit": "1", "accept-language": self.hass.config.language or "en"},
                    headers={"User-Agent": "HomeEMS Home Assistant integration (https://github.com/ArjanPalsje/HomeEMS)"},
                    timeout=aiohttp.ClientTimeout(total=15)) as resp:
                data = await resp.json() if resp.status == 200 else None
        except Exception as err:  # noqa: BLE001 - offline: tried again at the next reading of the calendar
            _LOGGER.debug("Looking up %s failed: %s", text, err)
            return None
        if data is None:
            return None
        v = [float(data[0]["lat"]), float(data[0]["lon"])] if data else None
        self._geo[key] = v
        self._schedule_save()
        return (v[0], v[1]) if v else None
