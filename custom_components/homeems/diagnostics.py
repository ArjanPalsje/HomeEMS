"""Diagnostics: configuration (entity ids only) and the live runtime state."""

from __future__ import annotations

import time
from typing import Any

from homeassistant.core import HomeAssistant

from . import HomeEMSConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: HomeEMSConfigEntry) -> dict[str, Any]:
    rt = entry.runtime_data
    plan = rt.plan
    return {
        "options": dict(entry.options),
        "subentries": [
            {"type": s.subentry_type, "title": s.title, "data": dict(s.data)} for s in entry.subentries.values()
        ],
        "state": {
            "status": rt.status,
            "active": rt.active,
            "grid_w": rt.grid_w,
            "free_current_a": rt.free_current_a,
            "import_price": rt.import_price,
            "export_price": rt.export_price,
            "plan_error": rt.plan_error,
            "plan_valid": bool(plan and plan.valid),
            "tariff_horizon_end": rt.tariff.horizon_end(time.time()) if rt.tariff else None,
        },
        "stored": rt._data(),  # noqa: SLF001
    }
