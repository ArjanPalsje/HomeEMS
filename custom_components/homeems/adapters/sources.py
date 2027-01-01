"""Read prices, solar forecasts and history from Home Assistant."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, time as dtime, timedelta
import logging
import time
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from ..const import (
    CONF_ENERGY_TAX, CONF_EXPORT_ADJUST, CONF_EXPORT_ENTITIES, CONF_EXPORT_FIXED, CONF_EXPORT_FLOOR_ZERO,
    CONF_EXPORT_COST, CONF_EXPORT_INCLUDE_VAT, CONF_EXPORT_MODE, CONF_EXPORT_VALUE_KEY, CONF_FIXED_DUAL, CONF_FIXED_LOW,
    CONF_FIXED_NORMAL, CONF_LOW_END, CONF_LOW_START, CONF_MARKET_VALUE_KEY, CONF_MARKUP_FIXED, CONF_MARKUP_PCT,
    CONF_NET_METERING, CONF_NET_METERING_END, CONF_PRICE_ALL_IN, CONF_PRICE_ATTRIBUTE, CONF_PRICE_ENTITIES,
    CONF_PRICE_SCALE, CONF_PRICE_VALUE_KEY, CONF_SOLAR_COMBINE, CONF_SOLAR_ENTITIES, CONF_SOLAR_ENTRIES,
    CONF_SOLAR_MODELS, CONF_SOLAR_SCALE, CONF_TARIFF_TYPE, CONF_VAT_PCT, CONF_WEEKEND_LOW, EXPORT_ENTITY, EXPORT_FIXED,
    TARIFF_FIXED, CONF_EXPORT_BELOW, CONF_PRICE_ENTITY, CONF_PRICE_FORECAST, CONF_PRICE_TOMORROW_ATTRIBUTE,
    CONF_PRICE_TOMORROW_ENTITY, EXPORT_IMPORT_MINUS, PRICE_FORECAST_HISTORY, TARIFF_BLOCKS, TARIFF_CURRENT,
    TARIFF_DAY_NIGHT, TARIFF_DYNAMIC, TARIFF_PERIODS, CONF_PRICE_PERIODS, EXPORT_MARKET, EXPORT_SERVICE, TARIFF_SERVICE,
)
from ..core.prices import (
    blocks_from_profile, day_list_error, merge_blocks, parse_day, parse_forecast, positional, profile_from_history,
)
from ..core.solar import SolarForecast, blocks_from_attributes, blocks_from_energy_platform
from ..core.tariff import DynamicTariff, ExportRule, FixedTariff, NetMetering, PriceComposition, Tariff
from ..core.tariff import PeriodTariff, PricePeriod
from . import as_float, open_meteo, price_source, reported_at

_LOGGER = logging.getLogger(__name__)


# when net metering ends by law, per country, for when no end date is set
NET_METERING_LAW_END = {"NL": "2027-01-01"}


def net_metering_end(hass: HomeAssistant, conf: dict[str, Any]) -> str | None:
    """The end date of net metering: as set, else the end by law in the country Home Assistant is set to."""
    return conf.get(CONF_NET_METERING_END) or NET_METERING_LAW_END.get(str(hass.config.country or "").upper())


def _net_metering(hass: HomeAssistant, conf: dict[str, Any]) -> NetMetering:
    end = net_metering_end(hass, conf)
    end_ts = None
    if end:
        try:
            d = date.fromisoformat(str(end)[:10])
            end_ts = datetime.combine(d, dtime(0, 0), ZoneInfo(hass.config.time_zone)).timestamp()
        except ValueError:
            end_ts = None
    return NetMetering(bool(conf.get(CONF_NET_METERING)), end_ts)


def _blocks(hass: HomeAssistant, entities: list[str], attribute: str | None, value_key: str | None, scale: float):
    parsed = []
    for entity_id in entities or []:
        state = hass.states.get(entity_id)
        if state is None:
            continue
        parsed.append(parse_forecast(state.attributes, attribute or None, value_key or None, scale))
    return merge_blocks(*parsed)


def tariff_type(conf: dict[str, Any]) -> str:
    """The tariff type, with older names mapped to the current ones."""
    kind = conf.get(CONF_TARIFF_TYPE) or TARIFF_BLOCKS
    if kind == TARIFF_DYNAMIC:
        return TARIFF_BLOCKS
    if kind == TARIFF_FIXED and conf.get(CONF_FIXED_DUAL):
        return TARIFF_DAY_NIGHT
    return kind


def all_in(conf: dict[str, Any]) -> bool:
    """Whether the prices read are what is paid; else tax, VAT and markup come on top."""
    if tariff_type(conf) == TARIFF_SERVICE:
        return price_source.all_in(conf)
    return bool(conf.get(CONF_PRICE_ALL_IN, True))


def _day_bounds(hass: HomeAssistant, now: float, offset_days: int) -> tuple[float, float]:
    tz = ZoneInfo(hass.config.time_zone)
    day = datetime.fromtimestamp(now, tz).date() + timedelta(days=offset_days)
    start = datetime.combine(day, dtime(0, 0), tz)
    end = datetime.combine(day + timedelta(days=1), dtime(0, 0), tz)
    return start.timestamp(), end.timestamp()


def day_blocks(
    hass: HomeAssistant, now: float, today_entity: str | None, today_attr: str | None,
    tomorrow_entity: str | None, tomorrow_attr: str | None, value_key: str | None, scale: float,
) -> list:
    """Blocks from a 'today' source and an optional 'tomorrow' source."""
    parts = []
    sources = [(today_entity, today_attr, 0)]
    if tomorrow_attr or tomorrow_entity:
        sources.append((tomorrow_entity or today_entity, tomorrow_attr, 1))
    for entity_id, attr, offset in sources:
        state = hass.states.get(entity_id) if entity_id else None
        if state is None:
            continue
        d0, d1 = _day_bounds(hass, now, offset)
        if positional(state.attributes, attr or None) and now - (reported_at(state) or now) > POSITIONAL_MAX_AGE_S:
            continue  # a list without times from a sensor silent for over a day: the prices of another day
        _warn_day_list(entity_id, attr, state.attributes, d0, d1)
        parts.append(parse_day(state.attributes, attr or None, d0, d1, value_key or None, scale))
    return merge_blocks(*parts)


POSITIONAL_MAX_AGE_S = 26 * 3600.0
_DAY_LIST_WARNED: set[tuple] = set()


def _warn_day_list(entity_id: str, attr: str | None, attributes, d0: float, d1: float) -> str | None:
    """Log (once per entity, attribute and day) a positional price list that does not fit the local day: those
    prices are left out (a gap) rather than stretched over the day."""
    error = day_list_error(attributes, attr or None, d0, d1)
    if error and (key := (entity_id, attr, d0)) not in _DAY_LIST_WARNED:
        _DAY_LIST_WARNED.add(key)
        _LOGGER.warning("Prices in %s.%s are left out: %s", entity_id, attr, error)
    return error


def offset_fn(hass: HomeAssistant):
    """Seconds since local midnight for a timestamp."""
    tz = ZoneInfo(hass.config.time_zone)

    def offset(ts: float) -> float:
        local = datetime.fromtimestamp(ts, tz)
        return local.hour * 3600 + local.minute * 60 + local.second + local.microsecond / 1e6

    return offset


PROFILE_SLOT_S = 900.0
CURRENT_HORIZON_S = 48 * 3600.0


CURRENT_MAX_AGE_S = 2 * 3600.0  # a "price now" sensor silent this long is stale: its value is not the price now


def _event_driven(hass: HomeAssistant | None, entity_id: str) -> bool:
    """A value that only reports when it changes (a helper, a template): old does not mean stuck."""
    if hass is None:
        return False
    if entity_id.split(".", 1)[0] in ("input_number", "number"):
        return True
    from homeassistant.helpers import entity_registry as er  # noqa: PLC0415
    entry = er.async_get(hass).async_get(entity_id)
    return entry is not None and entry.platform in ("template", "group", "min_max", "utility_meter")


def _current_value(state, now: float, hass: HomeAssistant | None = None) -> float | None:
    """A "price now" sensor's value, or None when unavailable or stale (it stopped updating, for instance at a
    negative price: that price must not be taken as the price of every hour after)."""
    value = as_float(state.state) if state is not None else None
    if value is None:
        return None
    seen = getattr(state, "last_reported", None) or state.last_updated
    if seen is not None and now - seen.timestamp() > CURRENT_MAX_AGE_S and not _event_driven(hass, state.entity_id):
        return None
    return value


def _current_blocks(
    hass: HomeAssistant, entity_id: str | None, scale: float, now: float, profile: dict[int, float] | None,
) -> list:
    """Current price for the running quarter; then the history profile (or the same price)."""
    state = hass.states.get(entity_id) if entity_id else None
    value = _current_value(state, now, hass)
    if value is None:
        return []
    value *= scale
    slot_start = now // PROFILE_SLOT_S * PROFILE_SLOT_S
    slot_end = slot_start + PROFILE_SLOT_S
    out = [(slot_start, slot_end, value)]
    if profile:
        scaled = {k: v * scale for k, v in profile.items()}
        out += blocks_from_profile(scaled, slot_end, now + CURRENT_HORIZON_S, PROFILE_SLOT_S, offset_fn(hass), value)
    else:
        out.append((slot_end, now + CURRENT_HORIZON_S, value))
    return out


def _value_at(blocks: list, ts: float) -> float | None:
    for start, end, value in blocks or []:
        if start <= ts < end:
            return value
    return None


def _follow_current(hass: HomeAssistant, entity_id: str, scale: float, now: float, ref: list | None) -> list:
    """Blocks for a sensor that only reports the price *now* (e.g. a "current feed-in price").

    The running quarter gets the sensor's value; later quarters follow the shape of ``ref`` (the market or
    import price) at the same distance as now. Without a usable reference the value is kept flat.
    """
    state = hass.states.get(entity_id)
    value = _current_value(state, now, hass)
    if value is None:
        return []
    value *= scale
    slot_start = now // PROFILE_SLOT_S * PROFILE_SLOT_S
    slot_end = slot_start + PROFILE_SLOT_S
    ref_now = _value_at(ref, now)
    if ref_now is None:
        return [(slot_start, now + CURRENT_HORIZON_S, value)]
    diff = value - ref_now
    out = [(slot_start, slot_end, value)]
    for start, end, v in sorted(ref):
        if end > slot_end:
            out.append((max(start, slot_end), end, v + diff))
    return out


def _export_blocks(hass: HomeAssistant, entities: list[str], scale: float, now: float, ref: list | None, read) -> list:
    """Export price blocks per sensor: its own forecast list, or else its current value (see _follow_current)."""
    parts = []
    for entity_id in entities:
        blocks = read(entity_id)
        parts.append(blocks if blocks else _follow_current(hass, entity_id, scale, now, ref))
    return merge_blocks(*parts)


def _export_rule(conf: dict[str, Any], mode: str) -> ExportRule:
    return ExportRule(
        mode="fixed" if mode in (EXPORT_ENTITY, EXPORT_SERVICE) else mode,
        fixed_price=float(conf.get(CONF_EXPORT_FIXED) or 0),
        adjust=float(conf.get(CONF_EXPORT_ADJUST) or 0),
        include_vat=bool(conf.get(CONF_EXPORT_INCLUDE_VAT)),
        vat_pct=float(conf.get(CONF_VAT_PCT) or 0),
        floor_zero=bool(conf.get(CONF_EXPORT_FLOOR_ZERO)),
        below=float(conf.get(CONF_EXPORT_BELOW) or 0),
    )


def price_periods(conf: dict[str, Any]) -> list[PricePeriod]:
    """The rows of the settings; one that makes no sense (edited by hand) is left out."""
    out = []
    for row in conf.get(CONF_PRICE_PERIODS) or []:
        try:
            out.append(PricePeriod.from_dict(row))
        except (KeyError, TypeError, ValueError, AttributeError) as err:
            _LOGGER.warning("Price period left out (%s): %s", err, row)
    return out


def _keep(hass: HomeAssistant, kept: dict[tuple, list] | None, what: tuple, entities: list[str | None], now: float,
          blocks: list) -> list:
    """The prices read. While a sensor of them is away (its integration reloads, the internet is down) the last ones it
    gave fill in until they are past: prices published ahead do not change, and ``price_source`` does the same."""
    if kept is None:
        return blocks
    states = [hass.states.get(e) for e in entities if e]
    if any(st is None or st.state in (STATE_UNAVAILABLE, STATE_UNKNOWN) for st in states):
        blocks = merge_blocks([b for b in kept.get(what, ()) if b[1] > now], blocks)
    kept[what] = blocks
    return blocks


def build_tariff(
    hass: HomeAssistant, conf: dict[str, Any], now: float | None = None, profile: dict[int, float] | None = None,
    kept: dict[tuple, list] | None = None,
) -> Tariff:
    """Build the tariff for the configured price type.

    ``profile`` is the price per quarter of the day learned from history; it
    is only used for the "current price" type. ``kept``: the price lists read before, for while a sensor is away
    (None: only what the sensors say now).
    """
    now = time.time() if now is None else now
    nm = _net_metering(hass, conf)
    kind = tariff_type(conf)
    mode = conf.get(CONF_EXPORT_MODE) or EXPORT_FIXED
    if kind in (TARIFF_FIXED, TARIFF_DAY_NIGHT, TARIFF_PERIODS):
        dual = kind == TARIFF_DAY_NIGHT and conf.get(CONF_FIXED_LOW) is not None
        more = {}
        if kind == TARIFF_PERIODS:
            more["periods"] = price_periods(conf)
        return (PeriodTariff if more else FixedTariff)(
            normal_price=float(conf.get(CONF_FIXED_NORMAL) or 0),
            low_price=float(conf[CONF_FIXED_LOW]) if dual else None,
            low_start=str(conf.get(CONF_LOW_START) or "23:00")[:5],
            low_end=str(conf.get(CONF_LOW_END) or "07:00")[:5],
            weekend_low=bool(conf.get(CONF_WEEKEND_LOW)),
            export_price=float(conf.get(CONF_EXPORT_FIXED) or 0),
            net_metering=nm,
            timezone=hass.config.time_zone,
            export_mode=EXPORT_IMPORT_MINUS if mode == EXPORT_IMPORT_MINUS else EXPORT_FIXED,
            export_below=float(conf.get(CONF_EXPORT_BELOW) or 0),
            export_floor_zero=bool(conf.get(CONF_EXPORT_FLOOR_ZERO)),
            export_cost=float(conf.get(CONF_EXPORT_COST) or 0), **more,
        )
    scale = float(conf.get(CONF_PRICE_SCALE) or 1.0)
    value_key = conf.get(CONF_PRICE_VALUE_KEY)
    market = None
    export_blocks = None
    if kind == TARIFF_SERVICE and mode == EXPORT_MARKET and price_source.domain(conf) in price_source.ALL_IN_ONLY:
        mode = EXPORT_SERVICE  # these have no market price: not known, rather than the full price
    if kind == TARIFF_SERVICE:
        got = price_source.cached(hass, conf)
        imp, market, export_blocks = list(got.imp), list(got.market or []) or None, list(got.export or []) or None
        if mode == EXPORT_ENTITY and conf.get(CONF_EXPORT_ENTITIES):
            export_blocks = _export_blocks(
                hass, conf[CONF_EXPORT_ENTITIES], 1.0, now, market or imp,
                lambda e: _keep(hass, kept, (e, conf.get(CONF_EXPORT_VALUE_KEY)), [e], now,
                                day_blocks(hass, now, e, None, None, None, conf.get(CONF_EXPORT_VALUE_KEY), 1.0)))
    elif kind == TARIFF_CURRENT:
        forecast = conf.get(CONF_PRICE_FORECAST, PRICE_FORECAST_HISTORY)
        use_profile = profile if forecast == PRICE_FORECAST_HISTORY else None
        imp = _current_blocks(hass, conf.get(CONF_PRICE_ENTITY), scale, now, use_profile)
        if mode == EXPORT_ENTITY and conf.get(CONF_EXPORT_ENTITIES):
            export_blocks = _export_blocks(hass, conf[CONF_EXPORT_ENTITIES], scale, now, imp, lambda e: [])
    elif conf.get(CONF_PRICE_ENTITY):
        args = (conf.get(CONF_PRICE_ENTITY), conf.get(CONF_PRICE_ATTRIBUTE),
                conf.get(CONF_PRICE_TOMORROW_ENTITY), conf.get(CONF_PRICE_TOMORROW_ATTRIBUTE))

        def listed(entity: str | None, attr: str | None, entity2: str | None, attr2: str | None, key: str | None) -> list:
            return _keep(hass, kept, (entity, attr, entity2, attr2, key, scale), [entity, entity2], now,
                         day_blocks(hass, now, entity, attr, entity2, attr2, key, scale))

        imp = listed(*args, value_key)
        if conf.get(CONF_MARKET_VALUE_KEY):
            market = listed(*args, conf.get(CONF_MARKET_VALUE_KEY))
        if mode == EXPORT_ENTITY and conf.get(CONF_EXPORT_ENTITIES):
            export_blocks = _export_blocks(
                hass, conf[CONF_EXPORT_ENTITIES], scale, now, market or imp,
                lambda e: listed(e, conf.get(CONF_PRICE_ATTRIBUTE), None, conf.get(CONF_PRICE_TOMORROW_ATTRIBUTE),
                                 conf.get(CONF_EXPORT_VALUE_KEY)))
    else:  # older configuration: a list of forecast sensors
        entities = conf.get(CONF_PRICE_ENTITIES) or []
        attribute = conf.get(CONF_PRICE_ATTRIBUTE)

        def from_all(ids: list[str], key: str | None) -> list:
            return _keep(hass, kept, (*ids, attribute, key, scale), [*ids], now, _blocks(hass, ids, attribute, key, scale))

        imp = from_all(entities, value_key)
        if conf.get(CONF_MARKET_VALUE_KEY):
            market = from_all(entities, conf.get(CONF_MARKET_VALUE_KEY))
        if mode == EXPORT_ENTITY and conf.get(CONF_EXPORT_ENTITIES):
            export_blocks = _export_blocks(
                hass, conf[CONF_EXPORT_ENTITIES], scale, now, market or imp,
                lambda e: from_all([e], conf.get(CONF_EXPORT_VALUE_KEY)))
    return DynamicTariff(
        import_blocks=imp,
        export_blocks=export_blocks,
        market_blocks=market,
        composition=PriceComposition(
            all_in=all_in(conf),
            markup_pct=float(conf.get(CONF_MARKUP_PCT) or 0),
            markup_fixed=float(conf.get(CONF_MARKUP_FIXED) or 0),
            energy_tax=float(conf.get(CONF_ENERGY_TAX) or 0),
            vat_pct=float(conf.get(CONF_VAT_PCT) or 0),
        ),
        export_rule=_export_rule(conf, mode),
        # a fixed price filled in next to the sensor is what to use when it has none; without one it is not known
        export_own=not conf.get(CONF_EXPORT_FIXED) and (
            (mode == EXPORT_ENTITY and bool(conf.get(CONF_EXPORT_ENTITIES))) or (mode == EXPORT_SERVICE and kind == TARIFF_SERVICE)),
        net_metering=nm,
        export_cost=float(conf.get(CONF_EXPORT_COST) or 0),
    )


def price_entity_ids(conf: dict[str, Any]) -> list[str]:
    """All sensors the tariff reads."""
    if tariff_type(conf) in (TARIFF_FIXED, TARIFF_DAY_NIGHT, TARIFF_PERIODS):
        return []
    if tariff_type(conf) == TARIFF_SERVICE:
        return sorted(set(conf.get(CONF_EXPORT_ENTITIES) or [])) if conf.get(CONF_EXPORT_MODE) == EXPORT_ENTITY else []
    ids = [conf.get(CONF_PRICE_ENTITY), conf.get(CONF_PRICE_TOMORROW_ENTITY)]
    ids += list(conf.get(CONF_PRICE_ENTITIES) or []) + list(conf.get(CONF_EXPORT_ENTITIES) or [])
    return sorted({i for i in ids if i})


def _price_content(attrs, attributes: list[str | None], value_keys: list[str | None]) -> int:
    """A hash of the price blocks an entity gives: changes with any price and any block boundary."""
    parts: list = []
    for attr in attributes:
        if attr:
            raw = attrs.get(attr)
            if isinstance(raw, list) and raw and not any(isinstance(v, (dict, list)) for v in raw):
                # positional list: its values (placed on the local day by day_blocks)
                parts.append((attr, tuple(None if isinstance(v, float) and v != v else v for v in raw)))
                continue
        for key in value_keys:
            try:
                blocks = parse_forecast(attrs, attr, key)
            except Exception:  # noqa: BLE001 - a malformed attribute must not break the state listener
                blocks = []
            parts.append((attr, key, tuple(blocks)))
    return hash(tuple(parts))


def price_signature(hass: HomeAssistant, conf: dict[str, Any]) -> tuple:
    """Changes when the prices change (used to trigger a new plan).

    Per sensor it holds a hash of the parsed price blocks (every value and every start and end), so a
    correction of one price or one block boundary in a list of the same length gives a new signature.
    """
    sig = []
    current = tariff_type(conf) == TARIFF_CURRENT
    export_ids = set(conf.get(CONF_EXPORT_ENTITIES) or [])
    price_attr = conf.get(CONF_PRICE_ATTRIBUTE) or None
    tomorrow_attr = conf.get(CONF_PRICE_TOMORROW_ATTRIBUTE) or None
    keys = list(dict.fromkeys([conf.get(CONF_PRICE_VALUE_KEY) or None, conf.get(CONF_MARKET_VALUE_KEY) or None,
                               conf.get(CONF_EXPORT_VALUE_KEY) or None]))
    for entity_id in price_entity_ids(conf):
        state = hass.states.get(entity_id)
        if state is not None:
            attrs = state.attributes
            size = sum(len(v) for v in attrs.values() if isinstance(v, (list, dict)))
            # a sensor with only the current price (often the export price) changes its state, not a list
            live = current or (entity_id in export_ids and not size)
            if entity_id == conf.get(CONF_PRICE_TOMORROW_ENTITY) and entity_id != conf.get(CONF_PRICE_ENTITY):
                used = [tomorrow_attr]
            elif conf.get(CONF_PRICE_ENTITY) and tomorrow_attr:
                used = [price_attr, tomorrow_attr]
            else:
                used = [price_attr]
            content = _price_content(attrs, list(dict.fromkeys(used)), keys) if size else None
            sig.append((entity_id, size, content, str(state.last_updated.date()), state.state if live else None))
    return tuple(sig)


async def _price_points(hass: HomeAssistant, entity_id: str | None, start: datetime, end: datetime) -> list[tuple[float, float]]:
    """(timestamp, price) of every change of the price sensor, in time order; nothing without a recorder."""
    if not entity_id or "recorder" not in hass.config.components:
        return []
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.history import state_changes_during_period

    def _query() -> dict:
        return state_changes_during_period(hass, start, end, entity_id, include_start_time_state=True)

    try:
        raw = await get_instance(hass).async_add_executor_job(_query)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Reading price history failed: %s", err)
        return []
    return sorted((max(st.last_changed.timestamp(), start.timestamp()), value)
                  for st in raw.get(entity_id, []) if (value := as_float(st.state)) is not None)


async def price_hours(hass: HomeAssistant, entity_id: str | None, days: int) -> dict[int, float]:
    """The price sensor's state per whole hour (epoch hour start -> time-weighted mean) over the last ``days``."""
    end = dt_util.utcnow()
    pts = await _price_points(hass, entity_id, end - timedelta(days=days), end)
    sums: dict[int, list[float]] = {}
    stop = end.timestamp() // 3600 * 3600  # the running hour is not whole yet
    for i, (t0, v) in enumerate(pts):
        t1 = min(pts[i + 1][0] if i + 1 < len(pts) else stop, stop)
        t = t0
        while t < t1:
            h = int(t // 3600 * 3600)
            e = min(t1, h + 3600)
            acc = sums.setdefault(h, [0.0, 0.0])
            acc[0] += v * (e - t)
            acc[1] += e - t
            t = e
    return {h: s / w for h, (s, w) in sums.items() if w >= 3599}


async def price_profile(hass: HomeAssistant, entity_id: str | None, days: int) -> dict[int, float]:
    """Mean price per quarter of the day over the last ``days`` (from the recorder)."""
    end = dt_util.utcnow()
    points = await _price_points(hass, entity_id, end - timedelta(days=days), end)
    return profile_from_history(points, PROFILE_SLOT_S, offset_fn(hass), end.timestamp(), days)


# --------------------------------------------------------------------- solar


# how long one solar forecast source may take; a slower one is left out of this plan
SOLAR_SOURCE_TIMEOUT_S = 10.0


async def solar_forecast_entries(hass: HomeAssistant, timeout: float = SOLAR_SOURCE_TIMEOUT_S) -> dict[str, str]:
    """Config entries whose integration offers an energy solar forecast."""
    out: dict[str, str] = {}
    checked: dict[str, bool] = {}
    for entry in hass.config_entries.async_entries():
        if entry.state is not ConfigEntryState.LOADED or entry.domain in ("homeems",):
            continue
        if entry.domain not in checked:
            try:
                checked[entry.domain] = await asyncio.wait_for(_has_solar_platform(hass, entry.domain), timeout)
            except TimeoutError:
                _LOGGER.warning("Checking %s for a solar forecast took longer than %.0f s", entry.domain, timeout)
                checked[entry.domain] = False
        if checked[entry.domain]:
            out[entry.entry_id] = f"{entry.title or entry.domain} ({entry.domain})"
    return out


async def _has_solar_platform(hass: HomeAssistant, domain: str) -> bool:
    try:
        integration = await async_get_integration(hass, domain)
        exists = getattr(integration, "platforms_exists", None)
        if exists is not None and "energy" not in (exists(["energy"]) or []):
            return False
        platform = await integration.async_get_platform("energy")
    except Exception:  # noqa: BLE001 - any import problem means: not usable
        return False
    return hasattr(platform, "async_get_solar_forecast")


async def _platform_solar(hass: HomeAssistant, entry) -> tuple[str, list]:
    """(name, blocks) from one config entry's energy platform; parsing happens here, inside the time limit."""
    integration = await async_get_integration(hass, entry.domain)
    platform = await integration.async_get_platform("energy")
    data = await platform.async_get_solar_forecast(hass, entry.entry_id)
    if data is not None and not isinstance(data, dict):
        raise TypeError(f"forecast is a {type(data).__name__}, not a dict")
    blocks = blocks_from_energy_platform(data)
    return f"{integration.name}{f' ({entry.title})' if entry.title else ''}", blocks


async def build_solar(
    hass: HomeAssistant, conf: dict[str, Any], timeout: float = SOLAR_SOURCE_TIMEOUT_S,
) -> SolarForecast:
    """The solar forecast from every configured source.

    Each energy-platform source is read at the same time, each within its own ``timeout``; a source that
    hangs, fails or answers with data that does not parse is left out and named in ``failed`` on the result
    (with the reason in ``failed_reasons``), while the other sources are used as usual.
    """
    sources, names, failed, reasons = [], [], [], {}
    entries = []
    for entry_id in conf.get(CONF_SOLAR_ENTRIES) or []:
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.state is not ConfigEntryState.LOADED:
            continue
        entries.append(entry)

    async def one(entry):
        try:
            return await asyncio.wait_for(_platform_solar(hass, entry), timeout)
        except TimeoutError:
            return TimeoutError(f"no answer within {timeout:g} s")
        except Exception as err:  # noqa: BLE001 - a failing provider must not stop the others
            return err

    results = await asyncio.gather(*(one(e) for e in entries))
    for entry, result in zip(entries, results):
        if isinstance(result, BaseException):
            label = f"{entry.title or entry.domain} ({entry.domain})"
            _LOGGER.warning("Solar forecast from %s left out: %s", label, result)
            failed.append(label)
            reasons[label] = str(result) or type(result).__name__
            continue
        name, blocks = result
        if blocks:
            sources.append(blocks)
            names.append(name)
    for entity_id in conf.get(CONF_SOLAR_ENTITIES) or []:
        state = hass.states.get(entity_id)
        if state is None:
            continue
        try:
            blocks = blocks_from_attributes(state.attributes)
        except Exception as err:  # noqa: BLE001 - malformed attributes: leave this source out
            label = state.name or entity_id
            _LOGGER.warning("Solar forecast from %s left out: %s", label, err)
            failed.append(label)
            reasons[label] = str(err) or type(err).__name__
            continue
        if blocks:
            sources.append(blocks)
            names.append(state.name or entity_id)
    if conf.get(CONF_SOLAR_MODELS):
        try:
            for name, blocks in (await asyncio.wait_for(open_meteo.forecasts(hass, conf), timeout)).items():
                sources.append(blocks)
                names.append(name)
        except Exception as err:  # noqa: BLE001 - as with the other sources (a time limit too)
            _LOGGER.warning("Solar forecast from Open-Meteo left out: %s", err or type(err).__name__)
            failed.append("Open-Meteo")
            reasons["Open-Meteo"] = str(err) or type(err).__name__
    forecast = SolarForecast(sources, conf.get(CONF_SOLAR_COMBINE) or "mean", float(conf.get(CONF_SOLAR_SCALE) or 1.0),
                             names)
    forecast.failed = failed  # sources that hung, failed or gave data that does not parse (this run)
    forecast.failed_reasons = reasons
    return forecast


# --------------------------------------------------------------------- history


async def state_series(
    hass: HomeAssistant, entity_ids: list[str], start: datetime, end: datetime, kind: str | None = None
) -> dict[str, list[tuple[float, float | None]]]:
    """Every recorded state change per entity: ``{entity: [(ts, value or None), ...]}``."""
    if not entity_ids or "recorder" not in hass.config.components:
        return {}
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.history import state_changes_during_period

    from . import state_value

    def _query() -> dict:
        out = {}
        for entity_id in entity_ids:
            raw = state_changes_during_period(hass, start, end, entity_id, include_start_time_state=True)
            out[entity_id] = [(max(st.last_changed.timestamp(), start.timestamp()), state_value(st, kind))
                              for st in raw.get(entity_id, [])]
        return out

    try:
        return await get_instance(hass).async_add_executor_job(_query)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Reading state history failed: %s", err)
        return {}


async def hourly_means(
    hass: HomeAssistant, entity_ids: list[str], start: datetime, end: datetime, period: str = "hour"
) -> dict[str, dict[float, float]]:
    """Hourly mean statistics per entity: ``{entity: {hour_start_ts: mean}}``.

    Units are converted to W for power sensors by the recorder when the
    statistic has a unit; values are returned as stored (W or kW).
    """
    if not entity_ids or "recorder" not in hass.config.components:
        return {}
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.statistics import statistics_during_period

    def _query() -> dict:
        return statistics_during_period(
            hass, start, end, set(entity_ids), period, {"power": "W"}, {"mean"}
        )

    try:
        raw = await get_instance(hass).async_add_executor_job(_query)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Reading statistics failed: %s", err)
        return {}
    out: dict[str, dict[float, float]] = {}
    for entity_id, rows in raw.items():
        series: dict[float, float] = {}
        for row in rows:
            ts = row.get("start")
            if isinstance(ts, datetime):
                ts = ts.timestamp()
            mean = as_float(row.get("mean"))
            if ts is not None and mean is not None:
                series[float(ts)] = mean
        out[entity_id] = series
    return out


async def hourly_energy(
    hass: HomeAssistant, entity_ids: list[str], start: datetime, end: datetime
) -> dict[str, dict[float, float]]:
    """Energy per hour (kWh) of energy meters, from their statistics: ``{entity: {hour_start_ts: kWh}}``."""
    if not entity_ids or "recorder" not in hass.config.components:
        return {}
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.statistics import statistics_during_period

    def _query() -> dict:
        return statistics_during_period(hass, start, end, set(entity_ids), "hour", {"energy": "kWh"}, {"change"})

    try:
        raw = await get_instance(hass).async_add_executor_job(_query)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Reading energy statistics failed: %s", err)
        return {}
    out: dict[str, dict[float, float]] = {}
    for entity_id, rows in raw.items():
        series: dict[float, float] = {}
        for row in rows:
            ts = row.get("start")
            if isinstance(ts, datetime):
                ts = ts.timestamp()
            change = as_float(row.get("change"))
            if ts is not None and change is not None and change >= 0:  # a negative change is a meter reset
                series[float(ts)] = change
        out[entity_id] = series
    return out
