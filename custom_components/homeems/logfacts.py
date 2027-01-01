"""What the technical log tells about an installation nobody here knows: how its entities look (attributes and their
form), which integration and device they come from, and what else that device shows. Nothing personal goes in: values
only when they are numbers, times, codes or a known technical text; other text only by its length."""

from __future__ import annotations

from collections.abc import Callable, Iterable
import re
from typing import Any

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import async_get_loaded_integration
from homeassistant.util import dt as dt_util

from .diagnostics import REDACTED, _CODE, _private, _safe_value

Clean = Callable[[str], str]

# attributes whose text is technical whatever it says
_TECH_ATTRS = {"unit_of_measurement", "device_class", "state_class", "options", "hvac_modes", "preset_modes", "fan_modes",
               "swing_modes", "operation_list", "hvac_action", "currency", "unit", "price_unit", "resolution"}
# ... of these a change means that a device can do something else now
_FORM_ATTRS = ("unit_of_measurement", "device_class", "min", "max", "step", "options")
_SKIP_ATTRS = {"friendly_name", "icon", "entity_picture", "attribution", "editable"}
# settings that hold a text of the device itself: an option of a select, a state, the name of an attribute
_TECH_KEYS = re.compile(r"(^|_)(options?|states?|attributes?|attr|unit)(_|$)")
# words in the id of an entity that is never shown (besides those of the diagnostics)
_HIDE = {"ssid", "bssid", "ip", "ipv4", "ipv6", "mac", "wifi", "wlan", "serial", "card", "cards", "rfid", "host", "hostname",
         "uid", "imei", "iccid", "key", "pin", "pincode", "code", "trx", "message", "text", "note"}
_STATUS = re.compile(r"(status|state|error|err|fault|alarm|warning|mode|reason|phase|allow|connected|online|charg|access|limit)")
RELATED_DOMAINS = ("binary_sensor", "switch", "select", "number", "sensor", "climate", "water_heater")
RELATED_MAX = 60  # of one device


def _is_time(v: str) -> bool:
    return len(v) >= 10 and v[:4].isdigit() and (dt_util.parse_datetime(v) is not None or dt_util.parse_date(v) is not None)


def _is_number(v: Any) -> bool:
    try:
        float(v)
    except (TypeError, ValueError):
        return False
    return True


def shape(value: Any, key: str, clean: Clean, depth: int = 0, private: Callable[[str], bool] = _private) -> Any:
    """An attribute as it is when it is technical, else its form: enough to see how a price list is built, say. What is
    under a ``private`` key is never shown."""
    if key and private(key):
        return "hidden"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if hasattr(value, "isoformat"):
        return {type(value).__name__: value.isoformat()}  # no text but a real time: it matters which of the two
    if isinstance(value, str):
        if key in _TECH_ATTRS:
            return clean(value)[:60]
        if _is_number(value) or _is_time(value) or _CODE.match(value):
            return clean(value)
        return f"text({len(value)})"
    if isinstance(value, dict):
        if depth >= 3:
            return {"dict": len(value)}
        rows = list(value.items())
        if len(rows) > 30 or (rows and all(_is_time(str(k)) or _is_number(k) for k, _ in rows)):
            return {"dict": len(rows), "first": [_key(rows[0][0], clean), shape(rows[0][1], key, clean, depth + 1, private)],
                    "last": [_key(rows[-1][0], clean), shape(rows[-1][1], key, clean, depth + 1, private)]}
        return {_key(k, clean): shape(v, str(k), clean, depth + 1, private) for k, v in rows}
    if isinstance(value, (list, tuple, set, frozenset)):
        items = list(value)
        if key in _TECH_ATTRS and all(isinstance(x, str) for x in items):
            return [clean(x)[:60] for x in items[:60]]
        if depth >= 3 or len(items) <= 3:
            return {"list": len(items)} if depth >= 3 else [shape(x, key, clean, depth + 1, private) for x in items]
        return {"list": len(items), "first": shape(items[0], key, clean, depth + 1, private),
                "last": shape(items[-1], key, clean, depth + 1, private)}
    return type(value).__name__


def _key(k: Any, clean: Clean) -> str:
    k = str(k)
    return clean(k) if re.fullmatch(r"[\w .:+/-]{1,40}", k) else f"key({len(k)})"


def form(st: State | None) -> tuple | None:
    """What makes an entity look different to HomeEMS: its attributes' names, their limits and the length of lists."""
    if st is None or st.state in ("unavailable", "unknown"):
        return None  # most integrations leave their attributes out then
    return (tuple(sorted(st.attributes)), *(str(st.attributes.get(k)) for k in _FORM_ATTRS),
            *(len(v) for _, v in sorted(st.attributes.items()) if isinstance(v, (list, dict))))


def settings(data: Any, clean: Clean, key: str = "") -> Any:
    """Settings as in the diagnostics, with the options, states and attribute names HomeEMS looks for as well."""
    if key and _private(key):
        # that something is on, or a number of minutes or watts, tells nothing about anybody (where a place is does)
        place = bool({"lat", "latitude", "lon", "longitude"} & set(key.split("_")))
        return data if data in (None, "", [], {}) or (isinstance(data, (bool, int, float)) and not place) else REDACTED
    if isinstance(data, dict) or hasattr(data, "items"):
        return {str(k): settings(v, clean, str(k)) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [settings(v, clean, key) for v in data]
    if isinstance(data, str) and _TECH_KEYS.search(key):
        return clean(data)[:80]
    return _safe_value(data)


def entity(hass: HomeAssistant, ent: str, clean: Clean, private: bool) -> dict[str, Any]:
    """An entity HomeEMS uses: where it comes from, and (unless it holds something personal) what it looks like."""
    out: dict[str, Any] = {"entity": ent, "from": source(hass, ent)}
    st = hass.states.get(ent)
    if st is None:
        return {**out, "missing": True}
    now = dt_util.utcnow()
    out |= {"changed_s_ago": round((now - st.last_changed).total_seconds()), "reported_s_ago": round((now - st.last_reported).total_seconds())}
    if not private:
        out["state"] = shape(st.state, "", clean)
        out["attributes"] = {_key(k, clean): shape(v, k, clean) for k, v in st.attributes.items() if k not in _SKIP_ATTRS}
    return out


def source(hass: HomeAssistant, ent: str) -> dict[str, Any] | None:
    """The integration and the device (make, model, firmware) an entity is of; None: not in the registry (a template)."""
    row = er.async_get(hass).async_get(ent)
    if row is None:
        return None
    out: dict[str, Any] = {"integration": row.platform}
    if row.disabled_by is not None:
        out["disabled_by"] = str(row.disabled_by)
    dev = dr.async_get(hass).async_get(row.device_id) if row.device_id else None
    if dev is not None:
        out |= {k: str(v)[:60] for k, v in (("maker", dev.manufacturer), ("model", dev.model), ("firmware", dev.sw_version),
                                            ("hardware", dev.hw_version)) if v}
    return out


def integrations(hass: HomeAssistant, ents: Iterable[str]) -> dict[str, dict[str, Any]]:
    """The integrations the entities come from: version, whether it is a custom one, and how their entries are doing."""
    reg = er.async_get(hass)
    out: dict[str, dict[str, Any]] = {}
    for ent in ents:
        row = reg.async_get(ent)
        if row is None:
            continue
        if row.platform not in out:
            info: dict[str, Any] = {}
            try:
                it = async_get_loaded_integration(hass, row.platform)
                info = {"version": str(it.version) if it.version else None, "custom": not it.is_built_in, "logger": it.pkg_path}
            except Exception:  # noqa: BLE001 - not loaded (its entities are leftovers)
                info = {"loaded": False}
            out[row.platform] = {**info, "entries": {}}
        entry = hass.config_entries.async_get_entry(row.config_entry_id) if row.config_entry_id else None
        if entry is not None:
            out[row.platform]["entries"][entry.entry_id[-4:]] = entry.state.value
    return out


def hidden(ent: str) -> bool:
    """An entity id, or a key of an action, that may hold something personal (a card, a network, a number of the device)."""
    name = ent.split(".", 1)[-1].lower()
    return _private(name) or bool(_HIDE & set(re.split(r"[^a-z0-9]+", name)))


def related(hass: HomeAssistant, used: Iterable[str], known: Iterable[str]) -> list[str]:
    """What else the device of these entities shows of its state (its status, errors, what it allows): often the
    reason of what it does. No measurements, nothing personal."""
    reg, skip = er.async_get(hass), set(known)
    devices = {row.device_id for e in used if (row := reg.async_get(e)) is not None and row.device_id}
    out: list[str] = []
    for dev in sorted(devices):
        rows = [r.entity_id for r in er.async_entries_for_device(reg, dev)
                if r.entity_id not in skip and r.domain in RELATED_DOMAINS and not hidden(r.entity_id)
                and (r.domain != "sensor" or r.original_device_class == "enum"
                     or (r.unit_of_measurement is None and _STATUS.search(r.entity_id.split(".", 1)[1])))]
        # the status itself first, when there are more than fit
        out += sorted(rows, key=lambda e: (not _STATUS.search(e.split(".", 1)[1]), e))[:RELATED_MAX]
    return out


def related_state(st: State | None, clean: Clean) -> Any:
    if st is None:
        return "missing"
    return clean(st.state)[:80]
