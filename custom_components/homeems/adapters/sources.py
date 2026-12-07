"""Read prices, solar forecasts and history from Home Assistant."""

from __future__ import annotations

from datetime import date, datetime, time as dtime
import logging
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from ..const import (
    CONF_ENERGY_TAX, CONF_EXPORT_ADJUST, CONF_EXPORT_ENTITIES, CONF_EXPORT_FIXED, CONF_EXPORT_FLOOR_ZERO,
    CONF_EXPORT_INCLUDE_VAT, CONF_EXPORT_MODE, CONF_EXPORT_VALUE_KEY, CONF_FIXED_DUAL, CONF_FIXED_LOW,
    CONF_FIXED_NORMAL, CONF_LOW_END, CONF_LOW_START, CONF_MARKET_VALUE_KEY, CONF_MARKUP_FIXED, CONF_MARKUP_PCT,
    CONF_NET_METERING, CONF_NET_METERING_END, CONF_PRICE_ALL_IN, CONF_PRICE_ATTRIBUTE, CONF_PRICE_ENTITIES,
    CONF_PRICE_SCALE, CONF_PRICE_VALUE_KEY, CONF_SOLAR_COMBINE, CONF_SOLAR_ENTITIES, CONF_SOLAR_ENTRIES,
    CONF_SOLAR_SCALE, CONF_TARIFF_TYPE, CONF_VAT_PCT, CONF_WEEKEND_LOW, EXPORT_ENTITY, EXPORT_FIXED,
    TARIFF_FIXED,
)
from ..core.prices import merge_blocks, parse_forecast
from ..core.solar import SolarForecast, blocks_from_attributes, blocks_from_energy_platform
from ..core.tariff import DynamicTariff, ExportRule, FixedTariff, NetMetering, PriceComposition, Tariff
from . import as_float

_LOGGER = logging.getLogger(__name__)


def _net_metering(hass: HomeAssistant, conf: dict[str, Any]) -> NetMetering:
    end = conf.get(CONF_NET_METERING_END)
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


def build_tariff(hass: HomeAssistant, conf: dict[str, Any]) -> Tariff:
    nm = _net_metering(hass, conf)
    if conf.get(CONF_TARIFF_TYPE) == TARIFF_FIXED:
        return FixedTariff(
            normal_price=float(conf.get(CONF_FIXED_NORMAL) or 0),
            low_price=float(conf[CONF_FIXED_LOW]) if conf.get(CONF_FIXED_DUAL) and conf.get(CONF_FIXED_LOW) is not None else None,
            low_start=str(conf.get(CONF_LOW_START) or "23:00")[:5],
            low_end=str(conf.get(CONF_LOW_END) or "07:00")[:5],
            weekend_low=bool(conf.get(CONF_WEEKEND_LOW)),
            export_price=float(conf.get(CONF_EXPORT_FIXED) or 0),
            net_metering=nm,
            timezone=hass.config.time_zone,
        )
    scale = float(conf.get(CONF_PRICE_SCALE) or 1.0)
    entities = conf.get(CONF_PRICE_ENTITIES) or []
    attribute = conf.get(CONF_PRICE_ATTRIBUTE)
    imp = _blocks(hass, entities, attribute, conf.get(CONF_PRICE_VALUE_KEY), scale)
    market = None
    if conf.get(CONF_MARKET_VALUE_KEY):
        market = _blocks(hass, entities, attribute, conf.get(CONF_MARKET_VALUE_KEY), scale)
    export_blocks = None
    mode = conf.get(CONF_EXPORT_MODE) or EXPORT_FIXED
    if mode == EXPORT_ENTITY and conf.get(CONF_EXPORT_ENTITIES):
        export_blocks = _blocks(hass, conf[CONF_EXPORT_ENTITIES], attribute, conf.get(CONF_EXPORT_VALUE_KEY), scale)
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
        export_rule=ExportRule(
            mode="fixed" if mode == EXPORT_ENTITY else mode,
            fixed_price=float(conf.get(CONF_EXPORT_FIXED) or 0),
            adjust=float(conf.get(CONF_EXPORT_ADJUST) or 0),
            include_vat=bool(conf.get(CONF_EXPORT_INCLUDE_VAT)),
            vat_pct=float(conf.get(CONF_VAT_PCT) or 0),
            floor_zero=bool(conf.get(CONF_EXPORT_FLOOR_ZERO)),
        ),
        net_metering=nm,
    )


def price_signature(hass: HomeAssistant, conf: dict[str, Any]) -> tuple:
    """Changes when the price forecast changes (used to trigger a new plan)."""
    sig = []
    for entity_id in (conf.get(CONF_PRICE_ENTITIES) or []) + (conf.get(CONF_EXPORT_ENTITIES) or []):
        state = hass.states.get(entity_id)
        if state is not None:
            attrs = state.attributes
            size = sum(len(v) for v in attrs.values() if isinstance(v, (list, dict)))
            sig.append((entity_id, size, str(state.last_updated.date())))
    return tuple(sig)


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
    sources = []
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
    for entity_id in conf.get(CONF_SOLAR_ENTITIES) or []:
        state = hass.states.get(entity_id)
        if state is not None:
            blocks = blocks_from_attributes(state.attributes)
            if blocks:
                sources.append(blocks)
    return SolarForecast(sources, conf.get(CONF_SOLAR_COMBINE) or "mean", float(conf.get(CONF_SOLAR_SCALE) or 1.0))


# --------------------------------------------------------------------- history


async def hourly_means(
    hass: HomeAssistant, entity_ids: list[str], start: datetime, end: datetime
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
            hass, start, end, set(entity_ids), "hour", {"power": "W"}, {"mean"}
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


def local_today_start(hass: HomeAssistant) -> datetime:
    return dt_util.start_of_local_day()
