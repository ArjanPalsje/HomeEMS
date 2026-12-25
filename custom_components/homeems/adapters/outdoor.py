"""The outdoor temperature per hour, in °C: the past and the forecast.

From Home Assistant itself (an outdoor sensor and a weather entity) or, when the user chose that, from Open-Meteo
(open-meteo.com; free without a key, non-commercial). To Open-Meteo goes one thing: the location of Home Assistant
rounded to two decimals, about a kilometre.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from . import as_float
from .open_meteo import _fetch
from .sources import hourly_means

PAST_DAYS = 92


def celsius(value: float | None, unit: Any) -> float | None:
    return None if value is None else (value - 32) / 1.8 if "F" in str(unit or "") else value


def state_c(hass: HomeAssistant, entity: str | None) -> float | None:
    """The temperature an entity gives now: a sensor's state, or a weather or climate entity's temperature."""
    st = hass.states.get(entity) if entity else None
    if st is None:
        return None
    if entity.startswith("weather."):
        return celsius(as_float(st.attributes.get("temperature")),
                       st.attributes.get("temperature_unit") or hass.config.units.temperature_unit)
    return celsius(as_float(st.state), st.attributes.get("unit_of_measurement"))


async def past_hours(hass: HomeAssistant, entity: str | None) -> dict[int, float]:
    """The sensor's own history."""
    if not entity or entity.startswith("weather."):
        return {}
    end = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    stats = await hourly_means(hass, [entity], end - timedelta(days=PAST_DAYS), end)
    st = hass.states.get(entity)
    unit = st.attributes.get("unit_of_measurement") if st is not None else None
    return {int(h): celsius(v, unit) for h, v in (stats.get(entity) or {}).items()}


async def forecast_hours(hass: HomeAssistant, entity: str | None) -> dict[int, float]:
    """The weather entity's forecast: per hour, else the mean of each day for all its hours."""
    if not entity or hass.states.get(entity) is None:
        return {}
    unit = hass.states.get(entity).attributes.get("temperature_unit") or hass.config.units.temperature_unit
    for kind, hours in (("hourly", 1), ("daily", 24)):
        try:
            resp = await hass.services.async_call("weather", "get_forecasts", {"entity_id": entity, "type": kind},
                                                  blocking=True, return_response=True)
        except Exception:  # noqa: BLE001 - not every weather entity has every kind of forecast
            continue
        out: dict[int, float] = {}
        for row in ((resp or {}).get(entity) or {}).get("forecast") or []:
            at = row.get("datetime")
            at = dt_util.parse_datetime(at) if isinstance(at, str) else at
            temp, low = as_float(row.get("temperature")), as_float(row.get("templow"))
            if not isinstance(at, datetime) or temp is None:
                continue
            temp = temp if hours == 1 or low is None else (temp + low) / 2
            if hours == 24:
                at = dt_util.start_of_local_day(dt_util.as_local(at))
            start = int(at.timestamp() // 3600 * 3600)
            out.update({start + 3600 * k: celsius(temp, unit) for k in range(hours)})
        if out:
            return out
    return {}


async def open_meteo_hours(hass: HomeAssistant, past_days: int = PAST_DAYS) -> dict[int, float]:
    data = await _fetch(hass, {
        "latitude": f"{hass.config.latitude:.2f}", "longitude": f"{hass.config.longitude:.2f}",
        "hourly": "temperature_2m", "past_days": str(past_days), "forecast_days": "7",
        "timeformat": "unixtime", "timezone": "UTC"})
    rows = data["hourly"]
    return {int(t): float(v) for t, v in zip(rows["time"], rows["temperature_2m"]) if v is not None}
