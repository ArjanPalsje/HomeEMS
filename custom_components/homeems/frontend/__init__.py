"""Serve the bundled Lovelace cards and load them in the frontend.

The cards are available as ``type: custom:homeems-…-card`` without adding a
dashboard resource by hand, and a "HomeEMS" dashboard is added to the sidebar.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from ..const import DOMAIN

URL_BASE = f"/{DOMAIN}_frontend"
CARDS = ["homeems-ev-report-card.js", "homeems-calendar-card.js", "homeems-graphics.js", "homeems-settings.js",
         "homeems-cards.js"]
LOGO = "homeems-logo.png"  # shown in the dashboard header
_REGISTERED = f"{DOMAIN}_frontend_registered"
PANEL_URL = DOMAIN


def _digest(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()[:8]  # noqa: S324 - cache buster only


async def async_register_card(hass: HomeAssistant) -> None:
    if hass.data.get(_REGISTERED):
        return
    hass.data[_REGISTERED] = True
    folder = Path(__file__).parent
    await hass.http.async_register_static_paths(
        [StaticPathConfig(f"{URL_BASE}/{name}", str(folder / name), cache_headers=True) for name in [*CARDS, LOGO]]
    )
    urls = {}
    for name in CARDS:
        version = await hass.async_add_executor_job(_digest, folder / name)
        urls[name] = f"{URL_BASE}/{name}?v={version}"
        add_extra_js_url(hass, urls[name])
    await _async_register_panel(hass, urls["homeems-cards.js"])


async def _async_register_panel(hass: HomeAssistant, url: str) -> None:
    """The HomeEMS dashboard in the sidebar (all cards on one page)."""
    from homeassistant.components import panel_custom  # noqa: PLC0415

    if PANEL_URL in hass.data.get("frontend_panels", {}):
        return
    await panel_custom.async_register_panel(
        hass, frontend_url_path=PANEL_URL, webcomponent_name="homeems-panel", sidebar_title="HomeEMS",
        sidebar_icon="mdi:home-lightning-bolt-outline",
        module_url=url,  # the module the cards are already loaded as (the same URL): as a script it would run once more
        embed_iframe=False, require_admin=False, config={},
    )
