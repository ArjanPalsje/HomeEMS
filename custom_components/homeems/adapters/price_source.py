"""Prices from integrations that only give them through an action, not on a sensor.

Nord Pool, EnergyZero, easyEnergy, Tibber, OMIE, Green Planet Energy and Amber Electric are part of Home Assistant and
hold the prices of today and tomorrow, but have no sensor with that list. HomeEMS asks them itself: now and then, and
more often while the prices of tomorrow are due. The last answer is used until its hours are over. Nothing leaves Home
Assistant but what the chosen integration asks its own supplier.
"""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from ..const import (
    CONF_EXPORT_MODE, CONF_PRICE_ALL_IN, CONF_PRICE_AREA, CONF_PRICE_INTERVAL, CONF_PRICE_SOURCE, EXPORT_MARKET,
    EXPORT_SERVICE, PRICE_HOUR, PRICE_QUARTER,
)
from . import as_float

_LOGGER = logging.getLogger(__name__)

Block = tuple[float, float, float]
CACHE = "homeems_price_source"
CALL_TIMEOUT_S = 20.0
REFRESH_S = 3600.0
RETRY_S = 600.0  # tomorrow is not out yet, or the last answer failed while there still are prices
FIRST_RETRY_S = 60.0  # nothing at all yet (Home Assistant just started)
TOMORROW_HOUR = 13  # the day-ahead prices are published around this hour

NORDPOOL, ENERGYZERO, EASYENERGY = "nordpool", "energyzero", "easyenergy"
TIBBER, OMIE, GREEN_PLANET, AMBER = "tibber", "omie", "green_planet_energy", "amberelectric"
SOURCES = {
    AMBER: "Amber Electric", EASYENERGY: "easyEnergy", ENERGYZERO: "EnergyZero", GREEN_PLANET: "Green Planet Energy",
    NORDPOOL: "Nord Pool", OMIE: "OMIE", TIBBER: "Tibber",
}
MARKET_ONLY = (NORDPOOL, OMIE)  # the bare market price: tax, VAT and markup are to be added
ALL_IN_ONLY = (TIBBER, GREEN_PLANET, AMBER)  # what the customer pays
OWN_EXPORT = (EASYENERGY, AMBER)  # these know the price for delivery too
AREAS = (NORDPOOL, TIBBER, OMIE)  # one entry can hold several areas (homes, countries)


@dataclass(slots=True)
class Prices:
    """Raw blocks (start, end, price per kWh)."""

    imp: list[Block] = field(default_factory=list)
    market: list[Block] | None = None
    export: list[Block] | None = None


def domain(conf: dict[str, Any]) -> str:
    return str(conf.get(CONF_PRICE_SOURCE) or "").partition(":")[0]


def _entry_id(conf: dict[str, Any]) -> str:
    return str(conf.get(CONF_PRICE_SOURCE) or "").partition(":")[2]


def available(hass: HomeAssistant) -> dict[str, str]:
    """What can be chosen now: {"<domain>:<entry id>": label}."""
    out = {}
    for dom, name in SOURCES.items():
        for entry in hass.config_entries.async_entries(dom, include_disabled=False):
            title = entry.title or name
            out[f"{dom}:{entry.entry_id}"] = title if name.lower() in title.lower() else f"{name}: {title}"
    return out


def loaded(hass: HomeAssistant, conf: dict[str, Any]) -> bool:
    entry = hass.config_entries.async_get_entry(_entry_id(conf))
    return entry is not None and entry.state is ConfigEntryState.LOADED


def all_in(conf: dict[str, Any]) -> bool:
    """Whether the prices given are what the customer pays."""
    dom = domain(conf)
    return dom in ALL_IN_ONLY or (dom not in MARKET_ONLY and bool(conf.get(CONF_PRICE_ALL_IN, True)))


# ------------------------------------------------------------------ reading an answer


def _ts(value: Any) -> float | None:
    if isinstance(value, str):
        value = dt_util.parse_datetime(value)
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
    return round(value.timestamp() / 60) * 60.0  # Amber's blocks start a second late


def parse(rows: Any, scale: float = 1.0, key: str = "price") -> list[Block]:
    """The blocks of one list; a row without an end lasts until the next one."""
    points = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        start = _ts(row.get("start") or row.get("start_time") or row.get("timestamp"))
        value = as_float(row.get(key))
        if start is not None and value is not None:
            points.append((start, _ts(row.get("end") or row.get("end_time")), value * scale))
    points.sort(key=lambda p: p[0])
    gaps = [b[0] - a[0] for a, b in zip(points, points[1:]) if b[0] > a[0]]
    step = min(gaps) if gaps else 3600.0
    out: list[Block] = []
    for i, (start, end, value) in enumerate(points):
        after = points[i + 1][0] if i + 1 < len(points) else None
        if end is None:
            end = min(start + step, after) if after else start + step
        if end > start and not (out and out[-1][0] == start):
            out.append((start, end, value))
    return out


def hourly(blocks: list[Block]) -> list[Block]:
    """The mean per whole hour, for a contract that is billed per hour while the market trades quarters."""
    sums: dict[float, list[float]] = {}
    for start, end, value in blocks:
        t = start
        while t < end:
            hour = t // 3600 * 3600
            stop = min(end, hour + 3600)
            acc = sums.setdefault(hour, [0.0, 0.0])
            acc[0] += value * (stop - t)
            acc[1] += stop - t
            t = stop
    return [(h, h + 3600, total / secs) for h, (total, secs) in sorted(sums.items())]


def _pick(areas: Any, wanted: str | None) -> list:
    """The list of the area (or home) asked for, or the first one: never another one when that has no prices (yet)."""
    if not isinstance(areas, dict):
        return []
    if wanted:
        return next((v for k, v in areas.items() if str(k).lower() == wanted.lower()), [])
    return next(iter(areas.values()), [])


# ------------------------------------------------------------------ asking


async def _call(hass: HomeAssistant, dom: str, service: str, data: dict[str, Any]) -> dict[str, Any]:
    answer = await asyncio.wait_for(
        hass.services.async_call(dom, service, data, blocking=True, return_response=True), CALL_TIMEOUT_S)
    return answer if isinstance(answer, dict) else {}


async def _day(hass: HomeAssistant, conf: dict[str, Any], day) -> Prices:
    """The prices of one day."""
    dom, entry_id = domain(conf), _entry_id(conf)
    area = str(conf.get(CONF_PRICE_AREA) or "").strip() or None
    if dom == NORDPOOL:
        data = {"config_entry": entry_id, "date": day.isoformat(), **({"areas": [area.upper()]} if area else {})}
        return Prices(parse(_pick(await _call(hass, dom, "get_prices_for_date", data), area), 0.001))
    if dom == OMIE:
        data = {"date": day.isoformat(), "countries": [(area or "es").lower()]}
        return Prices(parse(_pick(await _call(hass, dom, "get_prices_for_date", data), area)))
    if dom == TIBBER:
        start = dt_util.start_of_local_day(day)
        end = dt_util.start_of_local_day(day + timedelta(days=1))
        got = await _call(hass, dom, "get_prices", {"start": start.isoformat(), "end": end.isoformat()})
        homes = {k: v for k, v in (got.get("prices") or {}).items() if v}  # a home without a contract has none
        return Prices(parse(_pick(homes, area)))

    # EnergyZero and easyEnergy: the full price, or the market price without VAT to add everything to
    energyzero = dom == ENERGYZERO
    service, kind = ("get_energy_prices", "interval") if energyzero else ("get_energy_usage_prices", "granularity")
    base = {"config_entry": entry_id, "start": day.isoformat(), "end": day.isoformat(),
            kind: conf.get(CONF_PRICE_INTERVAL) or PRICE_HOUR}

    async def ask(full: bool) -> list[Block]:
        price_type = ("all_in" if energyzero else "invoice") if full else "market"
        return parse((await _call(hass, dom, service, {**base, "incl_vat": full, "price_type": price_type})).get("prices"))

    out = Prices(await ask(all_in(conf)))
    if all_in(conf) and conf.get(CONF_EXPORT_MODE) == EXPORT_MARKET:
        out.market = await ask(False)
    if not energyzero and conf.get(CONF_EXPORT_MODE) == EXPORT_SERVICE:
        out.export = parse((await _call(hass, dom, "get_energy_return_prices", base)).get("prices"))
    return out


def _amber_now(hass: HomeAssistant, entry_id: str, channel: str) -> list[Block]:
    """The interval that runs now: Amber's action only gives those after it."""
    entry = hass.config_entries.async_get_entry(entry_id)
    data = getattr(getattr(entry, "runtime_data", None), "data", None)
    now = (data.get("current") or {}).get(channel) if isinstance(data, dict) else None
    cents = as_float(getattr(now, "per_kwh", None))
    if cents is None:
        return []
    return parse([{"start": getattr(now, "start_time", None), "end": getattr(now, "end_time", None),
                   "price": cents * (-0.01 if channel == "feed_in" else 0.01)}])


def _stale_day(hass: HomeAssistant, conf: dict[str, Any]) -> bool:
    """Green Planet Energy puts the hours of its last answer on today: until it has asked again after midnight (it
    does so every hour) those are the prices of yesterday."""
    if domain(conf) != GREEN_PLANET:
        return False
    entry = hass.config_entries.async_get_entry(_entry_id(conf))
    local = dt_util.now()
    return (getattr(getattr(entry, "runtime_data", None), "last_update_success", True) is False
            or local.hour * 60 + local.minute < 65)


async def _ahead(hass: HomeAssistant, conf: dict[str, Any]) -> Prices:
    """The integrations that give what they have from now on."""
    dom, entry_id = domain(conf), _entry_id(conf)
    if dom == GREEN_PLANET:
        return Prices(parse((await _call(hass, dom, "get_prices", {"config_entry_id": entry_id, "hours": 24})).get("prices")))

    async def ask(channel: str) -> list[Block]:
        got = await _call(hass, AMBER, "get_forecasts", {"config_entry_id": entry_id, "channel_type": channel})
        return sorted(_join(_amber_now(hass, entry_id, channel), parse(got.get("forecasts"), key="per_kwh"), 0.0) or [])

    out = Prices(await ask("general"))
    if conf.get(CONF_EXPORT_MODE) == EXPORT_SERVICE:
        out.export = await ask("feed_in")
    return out


def _join(old: list[Block] | None, new: list[Block] | None, since: float) -> list[Block] | None:
    """The new blocks, with what was known before where they say nothing."""
    if not new:
        return [b for b in old if b[1] > since] if old else new
    if not old:
        return new
    first, last = new[0][0], new[-1][1]
    keep = [b for b in old if since < b[1] and (b[1] <= first or b[0] >= last)]
    return sorted(keep + new)


async def fetch(hass: HomeAssistant, conf: dict[str, Any]) -> Prices:
    """Today and, when it is out, tomorrow. Raises when there is nothing for today."""
    if domain(conf) not in SOURCES:
        raise ValueError("no price integration chosen")
    if domain(conf) in (GREEN_PLANET, AMBER):
        out = await _ahead(hass, conf)
    else:
        today = dt_util.now().date()
        got = await asyncio.gather(*(_day(hass, conf, today + timedelta(days=d)) for d in (0, 1)), return_exceptions=True)
        if domain(conf) == NORDPOOL and isinstance(got[0], Prices) and got[0].imp and got[0].imp[0][0] > time.time():
            # its days are those of Central Europe: further east the first hour of today is in the day before
            with contextlib.suppress(Exception):
                got.append(await _day(hass, conf, today - timedelta(days=1)))
        for one in got:
            if isinstance(one, BaseException) and not isinstance(one, Exception):
                raise one
        if isinstance(got[0], Exception):
            raise got[0]
        days = [p for p in got if isinstance(p, Prices)]  # tomorrow is often not there yet: an error, or nothing
        out = Prices(sorted(b for p in days for b in p.imp))
        out.market = sorted(b for p in days for b in p.market or []) or None
        out.export = sorted(b for p in days for b in p.export or []) or None
        if conf.get(CONF_PRICE_INTERVAL, PRICE_HOUR) != PRICE_QUARTER and domain(conf) != TIBBER:
            out = Prices(hourly(out.imp), hourly(out.market) if out.market else None,
                         hourly(out.export) if out.export else None)
    if not out.imp:
        raise ValueError("no prices")
    return out


# ------------------------------------------------------------------ kept between plans


def _key(conf: dict[str, Any]) -> tuple:
    return (conf.get(CONF_PRICE_SOURCE), conf.get(CONF_PRICE_AREA), conf.get(CONF_PRICE_INTERVAL), all_in(conf),
            conf.get(CONF_EXPORT_MODE))


def _slot(hass: HomeAssistant, conf: dict[str, Any]) -> dict[str, Any]:
    cache = hass.data.setdefault(CACHE, {})
    key = _key(conf)
    if key not in cache:
        while len(cache) >= 4:  # other settings: the oldest answers are of no use any more
            cache.pop(next(iter(cache)))
        cache[key] = {"prices": None, "next": 0.0, "error": None}
    return cache[key]


def cached(hass: HomeAssistant, conf: dict[str, Any]) -> Prices:
    return _slot(hass, conf)["prices"] or Prices()


def due(hass: HomeAssistant, conf: dict[str, Any], now: float) -> bool:
    return now >= _slot(hass, conf)["next"]


async def refresh(hass: HomeAssistant, conf: dict[str, Any], now: float | None = None) -> None:
    """Ask again when it is time. A failure keeps the prices known, and is told once."""
    now = time.time() if now is None else now
    slot = _slot(hass, conf)
    if now < slot["next"]:
        return
    slot["next"] = now + FIRST_RETRY_S  # stays when this is cut off
    old: Prices | None = slot["prices"]
    if old is not None and any(b[0] <= now < b[1] for b in old.imp) and _stale_day(hass, conf):
        return  # what is known is right, a new answer would not be
    try:
        new = await fetch(hass, conf)
    except Exception as err:  # noqa: BLE001 - whatever the other integration raises
        text = str(err) or type(err).__name__
        if slot["error"] is None:
            _LOGGER.warning("Asking %s for the prices failed: %s", SOURCES.get(domain(conf), "the integration"), text)
        slot["error"] = text
        slot["next"] = now + (RETRY_S if old is not None and any(b[1] > now for b in old.imp) else FIRST_RETRY_S)
        return
    if slot["error"] is not None:
        _LOGGER.info("The prices of %s are back", SOURCES[domain(conf)])
    slot["error"] = None
    since = now - 86400
    if old is not None:
        new = Prices(_join(old.imp, new.imp, since) or [], _join(old.market, new.market, since),
                     _join(old.export, new.export, since))
    slot["prices"] = new
    local = dt_util.now()
    days = 2 if local.hour >= TOMORROW_HOUR else 1
    want = dt_util.start_of_local_day(local.date() + timedelta(days=days)).timestamp()
    # an hour less is all there is where the market has another time (OMIE in Portugal)
    slot["next"] = now + (REFRESH_S if new.imp[-1][1] >= want - 3600 else RETRY_S)
    if domain(conf) == AMBER:  # the running interval is only right once it runs
        ends = [b[1] for b in new.imp if b[0] <= now < b[1]]
        slot["next"] = min([now + 300.0, *(e + 45.0 for e in ends)])
