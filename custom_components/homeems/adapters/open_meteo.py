"""Solar forecasts straight from weather models, by Open-Meteo (open-meteo.com; free without a key, non-commercial).

Every model chosen is a source of its own, so HomeEMS can see which comes closest for this roof. One request for all
of them, once an hour: only the location of Home Assistant rounded to two decimals (about a kilometre) and the
direction of the panels are sent.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from homeassistant.core import HomeAssistant

from ..const import CONF_PV_PEAK_W, CONF_SOLAR_AZIMUTH, CONF_SOLAR_KWP, CONF_SOLAR_MODELS, CONF_SOLAR_PLANES, CONF_SOLAR_TILT, SOLAR_MODELS
from ..core.solar import Block

URL = "https://api.open-meteo.com/v1/forecast"
CACHE = "homeems_open_meteo"
REFRESH_S = 3600.0
RETRY_S = 600.0  # after a failure
STALE_S = 12 * 3600.0  # an older answer is still used this long
YIELD = 0.9  # what the panels and the inverter make of the light, before HomeEMS has learned the rest
STEP_S = 900


def parse(data: dict[str, Any], models: list[str], kwp: float) -> dict[str, list[Block]]:
    """Per model its blocks. Radiation is the mean over the quarter BEFORE its time."""
    rows = data["minutely_15"]
    out = {}
    for m in models:
        values = rows.get(f"global_tilted_irradiance_{m}")
        if values is None and len(models) == 1:
            values = rows.get("global_tilted_irradiance")  # one model: the name without the model
        blocks = [(float(t) - STEP_S, float(t), max(0.0, float(v)) * kwp * YIELD)
                  for t, v in zip(rows["time"], values or []) if v is not None]
        if blocks:
            out[m] = blocks
    return out


async def forecasts(hass: HomeAssistant, conf: dict[str, Any]) -> dict[str, list[Block]]:
    """{name: blocks} for the models chosen; raises when there is no usable answer."""
    models = [m for m in conf.get(CONF_SOLAR_MODELS) or [] if m in SOLAR_MODELS]
    if not models:
        return {}
    kwp = float(conf.get(CONF_SOLAR_KWP) or 0) or float(conf.get(CONF_PV_PEAK_W) or 0) / 1000
    if kwp <= 0:
        raise ValueError("the peak power of the panels is not set")
    planes = [(kwp, float(conf.get(CONF_SOLAR_TILT) or 0), float(conf.get(CONF_SOLAR_AZIMUTH, 180)))]
    planes += [(float(p.get("kwp") or 0), float(p.get("tilt") or 0), float(p.get("azimuth", 180)))
               for p in conf.get(CONF_SOLAR_PLANES) or [] if float(p.get("kwp") or 0) > 0]
    parts = await asyncio.gather(*(_plane(hass, models, *p) for p in planes))
    if len(parts) == 1:
        return parts[0]
    out: dict[str, list[Block]] = {}
    for name in parts[0]:  # a model that has no answer for one of the planes would tell too little
        if all(name in p for p in parts):
            total: dict[tuple[float, float], float] = {}
            for p in parts:
                for a, b, w in p[name]:
                    total[a, b] = total.get((a, b), 0.0) + w
            out[name] = [(a, b, w) for (a, b), w in sorted(total.items())]
    return out


async def _plane(hass: HomeAssistant, models: list[str], kwp: float, tilt: float, azimuth: float) -> dict[str, list[Block]]:
    """The forecast of one roof plane."""
    params = {
        "latitude": f"{hass.config.latitude:.2f}", "longitude": f"{hass.config.longitude:.2f}",
        "minutely_15": "global_tilted_irradiance", "models": ",".join(models), "forecast_days": "7",
        "tilt": f"{tilt:g}",
        # compass (south 180) to Open-Meteo's (south 0, west 90)
        "azimuth": f"{(azimuth % 360) - 180:g}",
        "timeformat": "unixtime", "timezone": "UTC",
    }
    key = tuple(sorted(params.items()))
    cache = hass.data.setdefault(CACHE, {})
    hit = cache.get(key) or {"data": None, "t": 0.0, "next": 0.0, "error": None}
    now = time.time()
    if now >= hit["next"]:
        cache[key] = hit
        hit["next"] = now + RETRY_S
        hit["error"] = "no answer"  # stays when the request is cut off by the time limit
        try:
            data = await _fetch(hass, params)
            parse(data, models, kwp)  # an answer that does not parse is not kept
            hit.update(data=data, t=now, next=now + REFRESH_S, error=None)
        except Exception as err:  # noqa: BLE001 - the last answer is used while it is not too old
            hit["error"] = str(err) or type(err).__name__
    if hit["data"] is None or now - hit["t"] > STALE_S:
        raise ValueError(hit["error"] or "no answer")
    return {f"Open-Meteo {SOLAR_MODELS[m]}": b for m, b in parse(hit["data"], models, kwp).items()}


async def _fetch(hass: HomeAssistant, params: dict[str, str]) -> dict[str, Any]:
    import aiohttp  # noqa: PLC0415
    from homeassistant.helpers.aiohttp_client import async_get_clientsession  # noqa: PLC0415

    async with async_get_clientsession(hass).get(URL, params=params, timeout=aiohttp.ClientTimeout(total=9)) as resp:
        if resp.status != 200:
            raise ValueError(f"HTTP {resp.status}")
        return await resp.json()
