"""The month and year reports as PDF, for the download button on the dashboard."""

from __future__ import annotations

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .core.report import valid_period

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


def async_register(hass: HomeAssistant) -> None:
    hass.http.register_view(ReportView())
