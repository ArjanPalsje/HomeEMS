"""Diagnostics: the configuration and the live runtime state, without personal data.

What goes out is decided by an allowlist, not by hoping a list of secrets is complete:

* settings keep a value only when it is a number, a yes/no, an entity id (not of a person, a tracker, a calendar,
  a notifier or a zone), a short code (a mode, a preset) or a time of day, and its key is not one that holds personal data (calendar addresses and filters, tags, people,
  addresses, notification targets, names); everything else is replaced by ``REDACTED``, also in nested sections;
* of an error text only the parts known to be technical are kept (a status, a time limit);
* of the stored state only the technical parts are kept (what was learned, the checks, the battery's tests), and
  even those go through the same filter; histories, the ledger, notifications, notices, the address cache and the
  plans are reduced to how many entries they hold.
"""

from __future__ import annotations

import re
import time
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant

if TYPE_CHECKING:
    from . import HomeEMSConfigEntry

REDACTED = "**REDACTED**"

# keys whose values are personal whatever they look like: one of these words in the key (split at "_"), or one of
# the fragments anywhere in it
_PRIVATE_WORDS = {"tag", "tags", "people", "person", "persons", "phone", "phones", "email", "name", "names", "title",
                  "lat", "latitude", "lon", "longitude", "plate", "vin", "user", "users", "tracker", "trackers", "me"}
_PRIVATE_PARTS = ("url", "token", "secret", "password", "api_key", "calendar", "filter", "address", "location",
                  "geo", "notify", "notif", "mobile_app", "ical", "webcal")


def _private(key: str) -> bool:
    k = key.lower()
    return any(p in k for p in _PRIVATE_PARTS) or any(w in _PRIVATE_WORDS for w in re.split(r"[^a-z0-9]+", k))


_ENTITY_ID = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
PEOPLE_DOMAINS = ("person", "device_tracker", "calendar", "notify", "zone")  # their entity ids often name somebody
_CODE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_CLOCK = re.compile(r"^\d{1,2}:\d{2}(:\d{2})?$")

# the parts of the stored state that are technical (kept, filtered); the rest is only counted
_STORED_KEEP = ("active", "step_s", "pv_peak_w", "pv_limited", "tuning", "autoconf", "battery", "response_results",
                "savings_total", "savings_battery", "savings_solar")


def _safe_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        v = value.strip()
        if "." in v and v.split(".", 1)[0] in PEOPLE_DOMAINS:
            return REDACTED
        if _ENTITY_ID.match(v) or _CODE.match(v) or _CLOCK.match(v):
            return value
        return REDACTED
    return REDACTED


def redact(data: Any, key: str = "") -> Any:
    """``data`` with every value that is not known to be safe replaced (recursively)."""
    if key and _private(key):
        if isinstance(data, (dict, list, tuple)) and not data:
            return data
        return REDACTED
    if isinstance(data, dict):
        return {str(k): redact(v, str(k)) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [redact(v, key) for v in data]
    return _safe_value(data)


# what may be told of an error text: a provider puts its address in it, with the coordinates of the house or a key
_REASON = re.compile(r"HTTP \d{3}\b|^\d{3}(?=, message=)|no answer(?: within [\d.]+ s)?|time(?:d )?out"
                     r"|forecast is a \w+, not a dict|the peak power of the panels is not set|^\w+(?:Error|Exception)$")


def _solar_failed(hass: HomeAssistant, failed: list[str], reasons: dict[str, str]) -> list[dict[str, str]]:
    """The solar forecast sources left out and why; an integration by its domain, as its title is often an address."""
    out = []
    for label in failed:
        domain = label.rpartition("(")[2].rstrip(")")
        known = label == "Open-Meteo" or bool(hass.config_entries.async_entries(domain))
        why = _REASON.search(reasons.get(label, ""))
        out.append({"source": domain if known else "sensor", "reason": why[0] if why else REDACTED})
    return out


def _size(value: Any) -> Any:
    if isinstance(value, (dict, list, tuple, set)):
        return {"entries": len(value)}
    return {"present": value is not None}


def stored_summary(stored: dict[str, Any]) -> dict[str, Any]:
    return {k: (redact(v, "") if k in _STORED_KEEP else _size(v)) for k, v in stored.items()}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: HomeEMSConfigEntry) -> dict[str, Any]:
    rt = entry.runtime_data
    plan = rt.plan
    return {
        "options": redact(dict(entry.options)),
        "subentries": [
            # the type and a number, not the title (a car or a person's name)
            {"type": s.subentry_type, "index": i, "data": redact(dict(s.data))}
            for i, s in enumerate(entry.subentries.values())
        ],
        "state": {
            "status": rt.status,
            "active": rt.active,
            "grid_w": rt.grid_w,
            "free_current_a": rt.free_current_a,
            "phase_quality": list(rt.phase_quality),
            "import_price": rt.import_price,
            "export_price": rt.export_price,
            "price_quality": rt.price_quality,
            "plan_error": rt.plan_error,
            "plan_valid": bool(plan and plan.valid),
            "solar_failed": _solar_failed(hass, rt.solar_failed, rt.solar_failed_reasons),
            "tariff_horizon_end": rt.tariff.horizon_end(time.time()) if rt.tariff else None,
            "writes": redact({k: dict(v) for k, v in rt.write_state.items()}),
            "held": sorted(rt._write_hold),  # noqa: SLF001 - actuators held at their safe state
        },
        "stored": stored_summary(rt._data()),  # noqa: SLF001
    }
