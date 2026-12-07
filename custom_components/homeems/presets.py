"""Device presets: pre-fill entity choices for known integrations.

A preset only *suggests* entities; the user always sees and confirms the
full form, so wrong guesses are harmless. Matching is done on the entity
registry ``translation_key`` (stable across languages) and, as a fallback,
on the end of the entity id / unique id.
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import (
    ACTUATOR_BUTTON, CONF_ACTUATOR, CONF_CAPACITY_ENTITY, CONF_CHARGE_POWER, CONF_CHARGER_ENERGY,
    CONF_CHARGER_POWER, CONF_CONNECTED_ENTITY, CONF_CONTROL_TYPE, CONF_CURRENT_ENTITY, CONF_DIRECTION_CHARGE,
    CONF_DIRECTION_DISCHARGE, CONF_DIRECTION_ENTITY, CONF_DISCHARGE_POWER, CONF_ENABLE_ENTITY, CONF_MAX_SOC_ENTITY,
    CONF_MIN_SOC_ENTITY, CONF_MODE_ENTITY, CONF_MODE_OPTION, CONF_STALL_OPTION, CONF_PROFILE_SHAPE, CONF_READY_ENTITY,
    CONF_READY_STATES, CONF_RUNNING_STATES, CONF_SETPOINT_ENTITY, CONF_SOC_ENTITY, CONF_START_ENTITY,
    CONF_STATE_ENTITY, CONF_STOP_ENTITY, CONTROL_DIRECTION, PRESET_ANKER, PRESET_GOE, PRESET_MIELE,
)

# translation_key (or id suffix) -> config key, per preset
_MAPS: dict[str, dict[str, str]] = {
    PRESET_ANKER: {
        "battery_soc": CONF_SOC_ENTITY,
        "rated_energy": CONF_CAPACITY_ENTITY,
        "battery_charging_power": CONF_CHARGE_POWER,
        "battery_discharging_power": CONF_DISCHARGE_POWER,
        "battery_power_setpoint": CONF_SETPOINT_ENTITY,
        "battery_power_direction": CONF_DIRECTION_ENTITY,
        "discharge_limit_soc": CONF_MIN_SOC_ENTITY,
        "charging_limit_soc": CONF_MAX_SOC_ENTITY,
        "operating_mode": CONF_MODE_ENTITY,
    },
    PRESET_MIELE: {
        "start_process": CONF_START_ENTITY,
        "stop_process": CONF_STOP_ENTITY,
        "mobile_start": CONF_READY_ENTITY,
        "running": CONF_STATE_ENTITY,
    },
    # go-e Charger (API v2 integration): matched on id suffix; please verify after setup
    PRESET_GOE: {
        "_amp": CONF_CURRENT_ENTITY,
        "_frc": CONF_ENABLE_ENTITY,
        "_car_value": CONF_CONNECTED_ENTITY,
        "_nrg_11": CONF_CHARGER_POWER,
        "_eto": CONF_CHARGER_ENERGY,
    },
}

_FIXED: dict[str, dict[str, Any]] = {
    PRESET_ANKER: {
        CONF_CONTROL_TYPE: CONTROL_DIRECTION,
        CONF_DIRECTION_CHARGE: "charge",
        CONF_DIRECTION_DISCHARGE: "discharge",
        CONF_MODE_OPTION: "third_party_control",
        CONF_STALL_OPTION: "custom_mode",
    },
    PRESET_MIELE: {
        CONF_ACTUATOR: ACTUATOR_BUTTON,
        CONF_READY_STATES: ["on"],
        CONF_RUNNING_STATES: ["on"],
        CONF_PROFILE_SHAPE: "heat_first",
    },
    PRESET_GOE: {},
}


def suggestions(hass: HomeAssistant, preset: str, device_id: str | None) -> dict[str, Any]:
    """Suggested config values for ``preset`` on ``device_id``."""
    out: dict[str, Any] = dict(_FIXED.get(preset, {}))
    mapping = _MAPS.get(preset)
    if not mapping or not device_id:
        return out
    registry = er.async_get(hass)
    for entry in er.async_entries_for_device(registry, device_id):
        for key, conf_key in mapping.items():
            if conf_key in out:
                continue
            if key.startswith("_"):
                if entry.entity_id.endswith(key) or (entry.unique_id or "").endswith(key):
                    out[conf_key] = entry.entity_id
            elif entry.translation_key == key:
                out[conf_key] = entry.entity_id
    # derived settings
    setpoint = out.get(CONF_SETPOINT_ENTITY)
    if setpoint:
        state = hass.states.get(setpoint)
        if state is not None and state.attributes.get("max"):
            out.setdefault("max_charge_w", float(state.attributes["max"]))
            out.setdefault("max_discharge_w", float(state.attributes["max"]))
    goe_enable = out.get(CONF_ENABLE_ENTITY) if preset == PRESET_GOE else None
    if goe_enable:
        state = hass.states.get(goe_enable)
        options = [str(o) for o in (state.attributes.get("options") or [])] if state else []
        for opt in options:
            low = opt.lower()
            if low in ("on", "2", "force_on", "charge"):
                out.setdefault("enable_on_option", opt)
            if low in ("off", "1", "force_off", "do_not_charge"):
                out.setdefault("enable_off_option", opt)
    return out
