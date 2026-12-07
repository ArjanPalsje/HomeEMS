"""Serve the bundled Lovelace cards and load them in the frontend.

The card is available as ``type: custom:homeems-ev-report-card`` without
adding a dashboard resource by hand.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from ..const import DOMAIN

URL_BASE = f"/{DOMAIN}_frontend"
CARDS = ["homeems-ev-report-card.js", "homeems-cards.js"]
_REGISTERED = f"{DOMAIN}_frontend_registered"


def _digest(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()[:8]  # noqa: S324 - cache buster only


async def async_register_card(hass: HomeAssistant) -> None:
    if hass.data.get(_REGISTERED):
        return
    hass.data[_REGISTERED] = True
    folder = Path(__file__).parent
    await hass.http.async_register_static_paths(
        [StaticPathConfig(f"{URL_BASE}/{name}", str(folder / name), cache_headers=True) for name in CARDS]
    )
    for name in CARDS:
        version = await hass.async_add_executor_job(_digest, folder / name)
        add_extra_js_url(hass, f"{URL_BASE}/{name}?v={version}")
