"""Read prices, solar forecasts and history from Home Assistant."""

from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta
import logging
import time
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from ..const import (
    CONF_ENERGY_TAX, CONF_EXPORT_ADJUST, CONF_EXPORT_ENTITIES, CONF_EXPORT_FIXED, CONF_EXPORT_FLOOR_ZERO,
    CONF_EXPORT_COST, CONF_EXPORT_INCLUDE_VAT, CONF_EXPORT_MODE, CONF_EXPORT_VALUE_KEY, CONF_FIXED_DUAL, CONF_FIXED_LOW,
    CONF_FIXED_NORMAL, CONF_LOW_END, CONF_LOW_START, CONF_MARKET_VALUE_KEY, CONF_MARKUP_FIXED, CONF_MARKUP_PCT,
    CONF_NET_METERING, CONF_NET_METERING_END, CONF_PRICE_ALL_IN, CONF_PRICE_ATTRIBUTE, CONF_PRICE_ENTITIES,
    CONF_PRICE_SCALE, CONF_PRICE_VALUE_KEY, CONF_SOLAR_COMBINE, CONF_SOLAR_ENTITIES, CONF_SOLAR_ENTRIES,
    CONF_SOLAR_SCALE, CONF_TARIFF_TYPE, CONF_VAT_PCT, CONF_WEEKEND_LOW, EXPORT_ENTITY, EXPORT_FIXED,
    TARIFF_FIXED, CONF_EXPORT_BELOW, CONF_PRICE_ENTITY, CONF_PRICE_FORECAST, CONF_PRICE_TOMORROW_ATTRIBUTE,
    CONF_PRICE_TOMORROW_ENTITY, EXPORT_IMPORT_MINUS, PRICE_FORECAST_HISTORY, TARIFF_BLOCKS, TARIFF_CURRENT,
    TARIFF_DAY_NIGHT, TARIFF_DYNAMIC,
)
from ..core.prices import blocks_from_profile, merge_blocks, parse_day, parse_forecast, profile_from_history
from ..core.solar import SolarForecast, blocks_from_attributes, blocks_from_energy_platform
from ..core.tariff import DynamicTariff, ExportRule, FixedTariff, NetMetering, PriceComposition, Tariff
from . import as_float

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
        parts.append(parse_day(state.attributes, attr or None, d0, d1, value_key or None, scale))
    return merge_blocks(*parts)


def offset_fn(hass: HomeAssistant):
    """Seconds since local midnight for a timestamp."""
    tz = ZoneInfo(hass.config.time_zone)

    def offset(ts: float) -> float:
        local = datetime.fromtimestamp(ts, tz)
        return local.hour * 3600 + local.minute * 60 + local.second + local.microsecond / 1e6

    return offset


PROFILE_SLOT_S = 900.0
CURRENT_HORIZON_S = 48 * 3600.0


def _current_blocks(
    hass: HomeAssistant, entity_id: str | None, scale: float, now: float, profile: dict[int, float] | None,
) -> list:
    """Current price for the running quarter; then the history profile (or the same price)."""
    state = hass.states.get(entity_id) if entity_id else None
    value = as_float(state.state) if state is not None else None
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
    value = as_float(state.state) if state is not None else None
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
        mode="fixed" if mode == EXPORT_ENTITY else mode,
        fixed_price=float(conf.get(CONF_EXPORT_FIXED) or 0),
        adjust=float(conf.get(CONF_EXPORT_ADJUST) or 0),
        include_vat=bool(conf.get(CONF_EXPORT_INCLUDE_VAT)),
        vat_pct=float(conf.get(CONF_VAT_PCT) or 0),
        floor_zero=bool(conf.get(CONF_EXPORT_FLOOR_ZERO)),
        below=float(conf.get(CONF_EXPORT_BELOW) or 0),
    )


def build_tariff(
    hass: HomeAssistant, conf: dict[str, Any], now: float | None = None, profile: dict[int, float] | None = None,
) -> Tariff:
    """Build the tariff for the configured price type.

    ``profile`` is the price per quarter of the day learned from history; it
    is only used for the "current price" type.
    """
    now = time.time() if now is None else now
    nm = _net_metering(hass, conf)
    kind = tariff_type(conf)
    mode = conf.get(CONF_EXPORT_MODE) or EXPORT_FIXED
    if kind in (TARIFF_FIXED, TARIFF_DAY_NIGHT):
        dual = kind == TARIFF_DAY_NIGHT and conf.get(CONF_FIXED_LOW) is not None
        return FixedTariff(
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
            export_cost=float(conf.get(CONF_EXPORT_COST) or 0),
        )
    scale = float(conf.get(CONF_PRICE_SCALE) or 1.0)
    value_key = conf.get(CONF_PRICE_VALUE_KEY)
    market = None
    export_blocks = None
    if kind == TARIFF_CURRENT:
        forecast = conf.get(CONF_PRICE_FORECAST, PRICE_FORECAST_HISTORY)
        use_profile = profile if forecast == PRICE_FORECAST_HISTORY else None
        imp = _current_blocks(hass, conf.get(CONF_PRICE_ENTITY), scale, now, use_profile)
        if mode == EXPORT_ENTITY and conf.get(CONF_EXPORT_ENTITIES):
            export_blocks = _export_blocks(hass, conf[CONF_EXPORT_ENTITIES], scale, now, imp, lambda e: [])
    elif conf.get(CONF_PRICE_ENTITY):
        args = (conf.get(CONF_PRICE_ENTITY), conf.get(CONF_PRICE_ATTRIBUTE),
                conf.get(CONF_PRICE_TOMORROW_ENTITY), conf.get(CONF_PRICE_TOMORROW_ATTRIBUTE))
        imp = day_blocks(hass, now, *args, value_key, scale)
        if conf.get(CONF_MARKET_VALUE_KEY):
            market = day_blocks(hass, now, *args, conf.get(CONF_MARKET_VALUE_KEY), scale)
        if mode == EXPORT_ENTITY and conf.get(CONF_EXPORT_ENTITIES):
            export_blocks = _export_blocks(
                hass, conf[CONF_EXPORT_ENTITIES], scale, now, market or imp,
                lambda e: day_blocks(hass, now, e, conf.get(CONF_PRICE_ATTRIBUTE), None, conf.get(CONF_PRICE_TOMORROW_ATTRIBUTE),
                                     conf.get(CONF_EXPORT_VALUE_KEY), scale))
    else:  # older configuration: a list of forecast sensors
        entities = conf.get(CONF_PRICE_ENTITIES) or []
        attribute = conf.get(CONF_PRICE_ATTRIBUTE)
        imp = _blocks(hass, entities, attribute, value_key, scale)
        if conf.get(CONF_MARKET_VALUE_KEY):
            market = _blocks(hass, entities, attribute, conf.get(CONF_MARKET_VALUE_KEY), scale)
        if mode == EXPORT_ENTITY and conf.get(CONF_EXPORT_ENTITIES):
            export_blocks = _export_blocks(
                hass, conf[CONF_EXPORT_ENTITIES], scale, now, market or imp,
                lambda e: _blocks(hass, [e], attribute, conf.get(CONF_EXPORT_VALUE_KEY), scale))
    return DynamicTariff(
        import_blocks=imp,
        export_blocks=export_blocks,
        market_blocks=market,
        composition=PriceComposition(
            all_in=bool(conf.get(CONF_PRICE_ALL_IN, True)),
            markup_pct=float(conf.get(CONF_MARKUP_PCT) or 0),
            markup_fixed=float(conf.get(CONF_MARKUP_FIXED) or 0),
            energy_tax=float(conf.get(CONF_ENERGY_TAX) or 0),
            vat_pct=float(conf.get(CONF_VAT_PCT) or 0),
        ),
        export_rule=_export_rule(conf, mode),
        net_metering=nm,
        export_cost=float(conf.get(CONF_EXPORT_COST) or 0),
    )


def price_entity_ids(conf: dict[str, Any]) -> list[str]:
    """All sensors the tariff reads."""
    if tariff_type(conf) in (TARIFF_FIXED, TARIFF_DAY_NIGHT):
        return []
    ids = [conf.get(CONF_PRICE_ENTITY), conf.get(CONF_PRICE_TOMORROW_ENTITY)]
    ids += list(conf.get(CONF_PRICE_ENTITIES) or []) + list(conf.get(CONF_EXPORT_ENTITIES) or [])
    return sorted({i for i in ids if i})


def price_signature(hass: HomeAssistant, conf: dict[str, Any]) -> tuple:
    """Changes when the prices change (used to trigger a new plan)."""
    sig = []
    current = tariff_type(conf) == TARIFF_CURRENT
    export_ids = set(conf.get(CONF_EXPORT_ENTITIES) or [])
    for entity_id in price_entity_ids(conf):
        state = hass.states.get(entity_id)
        if state is not None:
            attrs = state.attributes
            size = sum(len(v) for v in attrs.values() if isinstance(v, (list, dict)))
            # a sensor with only the current price (often the export price) changes its state, not a list
            live = current or (entity_id in export_ids and not size)
            sig.append((entity_id, size, str(state.last_updated.date()), state.state if live else None))
    return tuple(sig)


async def price_hours(hass: HomeAssistant, entity_id: str | None, days: int) -> dict[int, float]:
    """The price sensor's state per whole hour (epoch hour start -> time-weighted mean) over the last ``days``."""
    if not entity_id or "recorder" not in hass.config.components:
        return {}
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.history import state_changes_during_period

    end = dt_util.utcnow()
    start = end - timedelta(days=days)

    def _query() -> dict:
        return state_changes_during_period(hass, start, end, entity_id, include_start_time_state=True)

    try:
        raw = await get_instance(hass).async_add_executor_job(_query)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Reading price history failed: %s", err)
        return {}
    pts = []
    for st in raw.get(entity_id, []):
        value = as_float(st.state)
        if value is not None:
            pts.append((max(st.last_changed.timestamp(), start.timestamp()), value))
    pts.sort()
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
    if not entity_id or "recorder" not in hass.config.components:
        return {}
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.history import state_changes_during_period

    end = dt_util.utcnow()
    start = end - timedelta(days=days)

    def _query() -> dict:
        return state_changes_during_period(hass, start, end, entity_id, include_start_time_state=True)

    try:
        raw = await get_instance(hass).async_add_executor_job(_query)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Reading price history failed: %s", err)
        return {}
    points = []
    for st in raw.get(entity_id, []):
        value = as_float(st.state)
        if value is not None:
            points.append((max(st.last_changed.timestamp(), start.timestamp()), value))
    return profile_from_history(points, PROFILE_SLOT_S, offset_fn(hass), end.timestamp(), days)


# --------------------------------------------------------------------- solar


async def solar_forecast_entries(hass: HomeAssistant) -> dict[str, str]:
    """Config entries whose integration offers an energy solar forecast."""
    out: dict[str, str] = {}
    checked: dict[str, bool] = {}
    for entry in hass.config_entries.async_entries():
        if entry.state is not ConfigEntryState.LOADED or entry.domain in ("homeems",):
            continue
        if entry.domain not in checked:
            checked[entry.domain] = await _has_solar_platform(hass, entry.domain)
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


async def build_solar(hass: HomeAssistant, conf: dict[str, Any]) -> SolarForecast:
    sources, names = [], []
    for entry_id in conf.get(CONF_SOLAR_ENTRIES) or []:
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.state is not ConfigEntryState.LOADED:
            continue
        try:
            integration = await async_get_integration(hass, entry.domain)
            platform = await integration.async_get_platform("energy")
            data = await platform.async_get_solar_forecast(hass, entry_id)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Solar forecast from %s failed: %s", entry.domain, err)
            continue
        blocks = blocks_from_energy_platform(data)
        if blocks:
            sources.append(blocks)
            names.append(f"{integration.name}{f' ({entry.title})' if entry.title else ''}")
    for entity_id in conf.get(CONF_SOLAR_ENTITIES) or []:
        state = hass.states.get(entity_id)
        if state is not None:
            blocks = blocks_from_attributes(state.attributes)
            if blocks:
                sources.append(blocks)
                names.append(state.name or entity_id)
    return SolarForecast(sources, conf.get(CONF_SOLAR_COMBINE) or "mean", float(conf.get(CONF_SOLAR_SCALE) or 1.0), names)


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


def local_today_start(hass: HomeAssistant) -> datetime:
    return dt_util.start_of_local_day()
