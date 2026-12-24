"""Which entities a device writes to: one writer per actuator.

Two devices that write the same entity (two chargers on one current setting, a battery and a solar inverter on one
number) would give it opposite commands. Reading the same sensor is fine; writing is exclusive.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from .const import (
    CONF_CONTROL_ENTITY, CONF_CURRENT_ENTITY, CONF_DIRECTION_ENTITY, CONF_DISCHARGE_SETPOINT_ENTITY,
    CONF_ENABLE_ENTITY, CONF_MODE_ENTITY, CONF_PV_LIMIT_ENTITY, CONF_PV_LIMIT_SWITCH, CONF_SETPOINT_ENTITY, CONF_START_ENTITY,
    CONF_STOP_ENTITY, CONF_V2X_OPTION_ENTITY, CONF_V2X_SETPOINT, CONF_PHASE_ENTITY,
)

WRITE_KEYS: dict[str, tuple[str, ...]] = {
    "battery": (CONF_SETPOINT_ENTITY, CONF_DISCHARGE_SETPOINT_ENTITY, CONF_DIRECTION_ENTITY, CONF_MODE_ENTITY),
    "ev_charger": (CONF_CURRENT_ENTITY, CONF_ENABLE_ENTITY, CONF_V2X_SETPOINT, CONF_V2X_OPTION_ENTITY,
                   CONF_PHASE_ENTITY),
    "appliance": (CONF_START_ENTITY, CONF_STOP_ENTITY, CONF_CONTROL_ENTITY),
    "solar": (CONF_PV_LIMIT_ENTITY, CONF_PV_LIMIT_SWITCH),
}


def write_entities(sub_type: str, data: Mapping[str, Any]) -> set[str]:
    """The entities a device of this type writes to."""
    out: set[str] = set()
    for key in WRITE_KEYS.get(sub_type, ()):
        value = data.get(key)
        if isinstance(value, str) and value:
            out.add(value)
    return out


def conflicts(devices: Iterable[tuple[str, str, Mapping[str, Any]]]) -> dict[str, set[str]]:
    """Per device id: the entities it writes that another device writes too (only devices in a conflict)."""
    owners: dict[str, set[str]] = {}
    for sid, sub_type, data in devices:
        for ent in write_entities(sub_type, data):
            owners.setdefault(ent, set()).add(sid)
    out: dict[str, set[str]] = {}
    for ent, sids in owners.items():
        if len(sids) > 1:
            for sid in sids:
                out.setdefault(sid, set()).add(ent)
    return out
