"""What can be downloaded: the month and year reports as PDF, and the files of the technical log."""

from __future__ import annotations

import logging

from aiohttp import web

from homeassistant.components.http import KEY_HASS_USER, HomeAssistantView
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .core.logfiles import UNREADABLE, valid_day
from .core.report import valid_period

_LOGGER = logging.getLogger(__name__)


class ReportView(HomeAssistantView):
    """``/api/homeems/report/<entry_id>/<period>.pdf``; period ``2026-11`` or ``2026``. Signed-in users only."""

    url = "/api/homeems/report/{entry_id}/{period}"
    name = "api:homeems:report"
    requires_auth = True

    async def get(self, request: web.Request, entry_id: str, period: str) -> web.Response:
        hass: HomeAssistant = request.app["hass"]
        period = period.removesuffix(".pdf")
        if not valid_period(period):
            return web.Response(status=400, text="bad period")
        entry = next((e for e in hass.config_entries.async_loaded_entries(DOMAIN) if e.entry_id == entry_id), None)
        if entry is None:
            return web.Response(status=404, text="not found")
        rt = entry.runtime_data
        data = await hass.async_add_executor_job(rt.report_job(period))
        return web.Response(body=data, content_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="homeems-{period}.pdf"', "Cache-Control": "no-store"})


class LogView(HomeAssistantView):
    """``/api/homeems/log/<entry_id>/<day>.log``; day ``2026-11-30``. Administrators only."""

    url = "/api/homeems/log/{entry_id}/{day}"
    name = "api:homeems:log"
    requires_auth = True

    async def get(self, request: web.Request, entry_id: str, day: str) -> web.Response:
        if not request[KEY_HASS_USER].is_admin:
            return web.Response(status=403, text="administrators only")
        day = day.removesuffix(".log")
        if not valid_day(day):
            return web.Response(status=400, text="bad day")
        hass: HomeAssistant = request.app["hass"]
        entry = next((e for e in hass.config_entries.async_loaded_entries(DOMAIN) if e.entry_id == entry_id), None)
        if entry is None:
            return web.Response(status=404, text="not found")
        rt = entry.runtime_data
        if rt.tech is not None:
            await rt.tech.async_write()  # up to now
        try:
            data = await hass.async_add_executor_job(rt.log_folder.read, day)
        except (OSError, *UNREADABLE) as err:
            _LOGGER.warning("The technical log of %s cannot be read: %s", day, err)
            return web.Response(status=500, text=f"the log of {day} cannot be read")
        if data is None:
            return web.Response(status=404, text="not found")
        res = web.Response(body=data, content_type="text/plain", charset="utf-8", headers={
            "Content-Disposition": f'attachment; filename="homeems-{day}.log"', "Cache-Control": "no-store"})
        res.enable_compression()
        return res


def async_register(hass: HomeAssistant) -> None:
    hass.http.register_view(ReportView())
    hass.http.register_view(LogView())
