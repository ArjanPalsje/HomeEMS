"""Device presets: pre-fill entity choices for known integrations.

A preset only *suggests* entities; the user always sees and confirms the
full form, so wrong guesses are harmless. A preset is named after the
integration's domain. Each role lists patterns, tried in order:

* ``key``: the entity registry ``translation_key`` (stable across languages);
* ``_suffix`` / ``-suffix``: the end of the entity id or the unique id;
* ``.suffix``: the end of the unique id only (ids built with dots);
* ``~part``: a part anywhere in the unique id (for ids with the serial at the end);
* either may start with ``platform:`` (``number:``, ``select:``, ...) to only
  look at entities of that platform.

The chosen device is searched first, then the other devices of the same
integration entry: some integrations keep the controls on a separate device
(a "manager" or the inverter) next to the battery.
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .adapters import as_float
from .const import (
    ACTUATOR_BUTTON, CONF_ACTUATOR, CONF_BATTERY_POWER, CONF_BATTERY_POWER_INVERT, CONF_CAPACITY_ENTITY,
    CONF_CHARGE_POWER, CONF_CHARGER_ENERGY, CONF_CHARGER_POWER, CONF_CONNECTED_ENTITY, CONF_CONNECTED_STATES,
    CONF_CONTROL_TYPE, CONF_CURRENT_ENTITY, CONF_DIRECTION_CHARGE, CONF_DIRECTION_DISCHARGE, CONF_DIRECTION_ENTITY,
    CONF_DISCHARGE_POWER, CONF_DISCHARGE_SETPOINT_ENTITY, CONF_ENABLE_ENTITY, CONF_MAX_SOC_ENTITY, CONF_MIN_SOC_ENTITY,
    CONF_EV_SOC_ENTITY, CONF_PAUSE_BY_CURRENT, CONF_V2X_POWER,
    CONF_MODE_ENTITY, CONF_MODE_OPTION, CONF_PROFILE_SHAPE, CONF_READY_ENTITY, CONF_READY_STATES, CONF_RUNNING_STATES,
    CONF_SETPOINT_ENTITY, CONF_SETPOINT_INVERT, CONF_SOC_ENTITY, CONF_STALL_OPTION, CONF_START_ENTITY,
    CONF_STATE_ENTITY, CONF_STOP_ENTITY, CONTROL_DIRECTION, CONTROL_SIGNED, PRESET_ANKER, PRESET_GOE, PRESET_MARSTEK,
    PRESET_MIELE, PRESET_OCPP, PRESET_PEBLAR, PRESET_SESSY, PRESET_SOLAREDGE, PRESET_WALLBOX, PRESET_ZAPTEC,
    PRESET_ZENDURE, CONF_SOLAR_POWER, CONF_PV_LIMIT_ENTITY, CONF_PV_LIMIT_SWITCH, PRESET_GOODWE, PRESET_ENPHASE, PRESET_SOLAREDGE_CLOUD,
    PRESET_SMA, PRESET_FRONIUS, PRESET_APSYSTEMS, PRESET_HUAWEI, PRESET_GROWATT,
)

# config key -> patterns, per preset
_MAPS: dict[str, dict[str, tuple[str, ...]]] = {
    # ---- home batteries
    PRESET_ANKER: {
        CONF_SOC_ENTITY: ("battery_soc",),
        CONF_CAPACITY_ENTITY: ("rated_energy",),
        CONF_CHARGE_POWER: ("battery_charging_power",),
        CONF_DISCHARGE_POWER: ("battery_discharging_power",),
        CONF_SETPOINT_ENTITY: ("battery_power_setpoint",),
        CONF_DIRECTION_ENTITY: ("battery_power_direction",),
        CONF_MIN_SOC_ENTITY: ("discharge_limit_soc",),
        CONF_MAX_SOC_ENTITY: ("charging_limit_soc",),
        CONF_MODE_ENTITY: ("operating_mode",),
    },
    # Marstek Venus over Modbus (ViperRNMC/marstek_venus_modbus): a charge and a discharge power, a force mode,
    # and RS485 control mode must be on for the device to accept them
    PRESET_MARSTEK: {
        CONF_SOC_ENTITY: ("sensor:battery_soc",),
        CONF_CAPACITY_ENTITY: ("sensor:battery_total_energy",),
        CONF_SETPOINT_ENTITY: ("number:set_charge_power",),
        CONF_DISCHARGE_SETPOINT_ENTITY: ("number:set_discharge_power",),
        CONF_DIRECTION_ENTITY: ("select:force_mode",),
        CONF_MODE_ENTITY: ("switch:rs485_control_mode",),
        CONF_BATTERY_POWER: ("sensor:battery_power",),
        CONF_MIN_SOC_ENTITY: ("discharging_cutoff_capacity",),
        CONF_MAX_SOC_ENTITY: ("charging_cutoff_capacity",),
    },
    # Sessy (PimDoos/ha-sessy): one signed power setpoint and the "api" strategy
    PRESET_SESSY: {
        CONF_SOC_ENTITY: ("sensor:-stateofcharge",),
        CONF_SETPOINT_ENTITY: ("number:-powersetpoint",),
        CONF_MODE_ENTITY: ("select:battery_strategy", "select:-powerstrategy"),
        CONF_BATTERY_POWER: ("sensor:-sensor-power",),
    },
    # Zendure (zendure_ha): the setpoint and the operation mode are on the "manager" device
    PRESET_ZENDURE: {
        CONF_SOC_ENTITY: ("sensor:electric_level",),
        CONF_CAPACITY_ENTITY: ("sensor:total_kwh",),
        CONF_SETPOINT_ENTITY: ("number:manual_power",),
        CONF_MODE_ENTITY: ("select:operation",),
        CONF_BATTERY_POWER: ("sensor:bat_in_out",),
        CONF_MIN_SOC_ENTITY: ("min_soc",),
        CONF_MAX_SOC_ENTITY: ("soc_set",),
    },
    # SolarEdge over Modbus (solaredge_modbus_multi), with storage control enabled in its options: the controls
    # are on the inverter, the battery's own values on the battery device
    PRESET_SOLAREDGE: {
        CONF_SOC_ENTITY: ("sensor:_battery_soe", "sensor:_soe"),
        CONF_CAPACITY_ENTITY: ("sensor:_avail_energy",),
        CONF_SETPOINT_ENTITY: ("number:_storage_charge_limit",),
        CONF_DISCHARGE_SETPOINT_ENTITY: ("number:_storage_discharge_limit",),
        CONF_DIRECTION_ENTITY: ("select:_storage_command_mode",),
        CONF_MODE_ENTITY: ("select:_storage_control_mode",),
        CONF_MIN_SOC_ENTITY: ("number:_storage_backup_reserve",),
    },
    # ---- appliances
    PRESET_MIELE: {
        CONF_START_ENTITY: ("start_process",),
        CONF_STOP_ENTITY: ("stop_process",),
        CONF_READY_ENTITY: ("mobile_start",),
        CONF_STATE_ENTITY: ("running",),
    },
    # ---- EV chargers
    # go-e Charger (API v2 integration): matched on id suffix; please verify after setup
    PRESET_GOE: {
        CONF_CURRENT_ENTITY: ("_amp",),
        CONF_ENABLE_ENTITY: ("_frc",),
        # "Car connected" (on/off); the car state text sensor only as a fallback
        CONF_CONNECTED_ENTITY: ("binary_sensor:_car_0", "_car_value"),
        CONF_CHARGER_POWER: ("_nrg_11",),
        CONF_CHARGER_ENERGY: ("_eto",),
    },
    PRESET_WALLBOX: {
        CONF_CURRENT_ENTITY: ("number:maximum_charging_current",),
        CONF_ENABLE_ENTITY: ("switch:pause_resume",),
        CONF_CONNECTED_ENTITY: ("sensor:status_description",),
        CONF_CHARGER_POWER: ("sensor:charging_power",),
        CONF_CHARGER_ENERGY: ("sensor:added_energy",),
    },
    PRESET_ZAPTEC: {
        CONF_CURRENT_ENTITY: ("number:_charger_max_current",),
        CONF_ENABLE_ENTITY: ("switch:_charger_operation_mode",),
        CONF_CONNECTED_ENTITY: ("sensor:_charger_operation_mode",),
        CONF_CHARGER_POWER: ("sensor:_total_charge_power",),
        CONF_CHARGER_ENERGY: ("sensor:_total_charge_power_session",),
    },
    PRESET_PEBLAR: {
        CONF_CURRENT_ENTITY: ("number:charge_current_limit",),
        CONF_ENABLE_ENTITY: ("switch:charge",),
        CONF_CONNECTED_ENTITY: ("sensor:cp_state",),
        CONF_CHARGER_POWER: ("sensor:_power_total",),
        CONF_CHARGER_ENERGY: ("sensor:energy_session",),
    },
    # OCPP (lbbrhzn/ocpp), checked against its source (0.11): unique ids like sensor "ocpp.<id>[.conn1].<metric>.sensor"
    # and number/switch "number.ocpp.<id>[.conn1].<key>"; no translation keys
    PRESET_OCPP: {
        CONF_CURRENT_ENTITY: ("number:.maximum_current", "number:_maximum_current"),
        CONF_ENABLE_ENTITY: ("switch:.charge_control", "switch:_charge_control"),
        CONF_CONNECTED_ENTITY: ("sensor:.status_connector.sensor", "sensor:_status_connector"),
        CONF_CHARGER_POWER: ("sensor:.power_active_import.sensor", "sensor:_power_active_import"),
        CONF_CHARGER_ENERGY: ("sensor:.energy_active_import_register.sensor", "sensor:.energy_session.sensor",
                              "sensor:_energy_active_import_register", "sensor:_energy_session"),
        # only when the charger reports it (see _ocpp)
        CONF_EV_SOC_ENTITY: ("sensor:.soc.sensor",),
        CONF_V2X_POWER: ("sensor:.power_active_export.sensor",),
    },
}

# solar inverters: the solar power now (PV, not the battery) and, where there is one, a limit on the output.
# Checked against the integrations' source. GoodWe's number limits what goes to the grid, not the panels themselves: it
# only works with its switch on, and at a limit of 0 the panels still feed the house.
_SOLAR_MAPS: dict[str, dict[str, tuple[str, ...]]] = {
    PRESET_GOODWE: {CONF_SOLAR_POWER: ("sensor:~goodwe-ppv-", "sensor:_ppv", "sensor:-ppv"),
                    CONF_PV_LIMIT_ENTITY: ("number:~goodwe-grid_export_limit-",),
                    CONF_PV_LIMIT_SWITCH: ("switch:~goodwe-grid_export_limit_switch-",)},
    PRESET_ENPHASE: {CONF_SOLAR_POWER: ("sensor:current_power_production", "sensor:_production")},
    PRESET_SOLAREDGE_CLOUD: {CONF_SOLAR_POWER: ("sensor:current_power", "sensor:solar_power")},
    PRESET_SOLAREDGE: {CONF_SOLAR_POWER: ("sensor:_dc_power", "sensor:_ac_power"),
                       CONF_PV_LIMIT_ENTITY: ("number:_active_power_limit_set",)},
    PRESET_SMA: {CONF_SOLAR_POWER: ("sensor:-6100_0046C200_0", "sensor:-6100_40263F00_0")},
    PRESET_FRONIUS: {CONF_SOLAR_POWER: ("sensor:-power_flow-power_photovoltaics", "sensor:-power_ac"),
                     CONF_PV_LIMIT_ENTITY: ("number:-modbus-ac_power_limit",)},
    PRESET_APSYSTEMS: {CONF_SOLAR_POWER: ("sensor:total_power", "sensor:_total_power"),
                       CONF_PV_LIMIT_ENTITY: ("number:max_output", "number:_output_limit")},
    PRESET_HUAWEI: {CONF_SOLAR_POWER: ("sensor:_input_power", "sensor:_active_power"),
                    CONF_PV_LIMIT_ENTITY: ("number:_active_power_fixed_value_derating",)},
    PRESET_GROWATT: {CONF_SOLAR_POWER: ("sensor:-inverter_internal_wattage", "sensor:-tlx_internal_wattage",
                                        "sensor:-mix_wattage_pv_all")},
}

_FIXED: dict[str, dict[str, Any]] = {
    PRESET_ANKER: {
        CONF_CONTROL_TYPE: CONTROL_DIRECTION,
        CONF_DIRECTION_CHARGE: "charge",
        CONF_DIRECTION_DISCHARGE: "discharge",
        CONF_MODE_OPTION: "third_party_control",
        CONF_STALL_OPTION: "custom_mode",
    },
    PRESET_MARSTEK: {
        CONF_CONTROL_TYPE: CONTROL_DIRECTION,
        CONF_DIRECTION_CHARGE: "charge",
        CONF_DIRECTION_DISCHARGE: "discharge",
        CONF_MODE_OPTION: "on",
    },
    # positive = discharging, both for the setpoint and the measured power
    PRESET_SESSY: {
        CONF_CONTROL_TYPE: CONTROL_SIGNED,
        CONF_SETPOINT_INVERT: True,
        CONF_BATTERY_POWER_INVERT: True,
        CONF_MODE_OPTION: "api",
    },
    PRESET_ZENDURE: {
        CONF_CONTROL_TYPE: CONTROL_SIGNED,
        CONF_SETPOINT_INVERT: True,
        CONF_BATTERY_POWER_INVERT: True,
        CONF_MODE_OPTION: "manual",
    },
    PRESET_SOLAREDGE: {
        CONF_CONTROL_TYPE: CONTROL_DIRECTION,
        CONF_DIRECTION_CHARGE: "Charge from Solar Power and Grid",
        CONF_DIRECTION_DISCHARGE: "Discharge to Maximize Export",
        CONF_MODE_OPTION: "Remote Control",
    },
    PRESET_MIELE: {
        CONF_ACTUATOR: ACTUATOR_BUTTON,
        CONF_READY_STATES: ["on"],
        CONF_RUNNING_STATES: ["on"],
        CONF_PROFILE_SHAPE: "heat_first",
    },
    PRESET_GOE: {},
    # the states that mean a car is plugged in
    PRESET_WALLBOX: {
        CONF_CONNECTED_STATES: ["Charging", "Paused", "Waiting for car demand", "Locked, car connected", "Scheduled",
                                "Waiting for next schedule", "Discharging", "Waiting in queue by Power Boost",
                                "Waiting in queue by Power Sharing", "Waiting MID safety margin exceeded",
                                "Waiting in queue by Eco-Smart"],
    },
    PRESET_ZAPTEC: {CONF_CONNECTED_STATES: ["connected_requesting", "connected_charging", "connected_finished"]},
    PRESET_PEBLAR: {CONF_CONNECTED_STATES: ["suspended", "charging"]},
    PRESET_OCPP: {
        CONF_CONNECTED_STATES: ["Preparing", "Charging", "SuspendedEV", "SuspendedEVSE", "Finishing"],
        CONF_PAUSE_BY_CURRENT: True,
    },
}


def _matches(entry: er.RegistryEntry, pattern: str) -> bool:
    platform, _, key = pattern.rpartition(":")
    if platform and entry.domain != platform:
        return False
    if key[:1] == "~":
        return key[1:].lower() in (entry.unique_id or "").lower()
    if key[:1] == ".":
        return (entry.unique_id or "").lower().endswith(key.lower())
    if key[:1] in ("_", "-"):
        return entry.entity_id.endswith(key.lower()) or (entry.unique_id or "").lower().endswith(key.lower())
    return entry.translation_key == key


def _entries(hass: HomeAssistant, device_id: str) -> list[er.RegistryEntry]:
    """The device's entities, then those of the other devices of the same integration entry."""
    registry = er.async_get(hass)
    own = er.async_entries_for_device(registry, device_id)
    device = dr.async_get(hass).async_get(device_id)
    others: list[er.RegistryEntry] = []
    # newer Home Assistant: one entry per device (config_entry_id); older: a set (config_entries)
    entry_ids = ([device.config_entry_id] if getattr(device, "config_entry_id", None)
                 else list(getattr(device, "config_entries", ()))) if device else []
    for entry_id in entry_ids:
        others += [e for e in er.async_entries_for_config_entry(registry, entry_id)
                   if e.device_id != device_id and e not in others]
    return [e for e in own if not e.disabled_by] + [e for e in own if e.disabled_by] + others


def _ocpp(hass: HomeAssistant, entries: list[er.RegistryEntry], device_id: str, out: dict[str, Any]) -> None:
    """OCPP: only what this charger really reports (the integration makes a sensor of every measurand), the current per
    connector on a charger with several where it can be set without a session."""

    def silent(entity: str | None) -> bool:
        st = hass.states.get(entity or "")
        return st is None or st.state in ("unknown", "unavailable")

    for key in (CONF_EV_SOC_ENTITY, CONF_V2X_POWER):
        if key in out and silent(out[key]):
            del out[key]
    # a meter that has a value goes before one that has none
    if silent(out.get(CONF_CHARGER_ENERGY)):
        for pattern in _MAPS[PRESET_OCPP][CONF_CHARGER_ENERGY]:
            hit = next((e for e in entries if e.device_id == device_id and _matches(e, pattern) and not silent(e.entity_id)), None)
            if hit is not None:
                out[CONF_CHARGER_ENERGY] = hit.entity_id
                break
    # "Maximum Current" is of the whole charger; the connector's own limit only exists during a session, unless the
    # charger is set up in OCPP with a default profile per connector
    own = next((e for e in entries if e.device_id == device_id and _matches(e, "number:.session_current_limit")), None)
    if own is not None and ".conn" in (own.unique_id or ""):
        st = hass.states.get(own.entity_id)
        if st is not None and st.attributes.get("profile_purpose") == "TxDefaultProfile":
            out[CONF_CURRENT_ENTITY] = own.entity_id


def suggestions(hass: HomeAssistant, preset: str, device_id: str | None, kind: str | None = None) -> dict[str, Any]:
    """Suggested config values for ``preset`` on ``device_id`` (``kind`` "solar": the solar inverter maps)."""
    if kind == "solar":
        out: dict[str, Any] = {}
        mapping = _SOLAR_MAPS.get(preset)
    else:
        out = dict(_FIXED.get(preset, {}))
        mapping = _MAPS.get(preset)
    if not mapping or not device_id:
        return out
    entries = _entries(hass, device_id)
    for conf_key, patterns in mapping.items():
        for pattern in patterns:
            hit = next((e for e in entries if _matches(e, pattern)), None)
            if hit is not None:
                out[conf_key] = hit.entity_id
                break
    if preset == PRESET_OCPP and kind is None:
        _ocpp(hass, entries, device_id, out)
    # derived settings: the setpoint's own maximum
    signed = out.get(CONF_CONTROL_TYPE) == CONTROL_SIGNED
    for entity, key, discharge in (
            (out.get(CONF_SETPOINT_ENTITY), "max_charge_w", False),
            (out.get(CONF_DISCHARGE_SETPOINT_ENTITY) or out.get(CONF_SETPOINT_ENTITY), "max_discharge_w", True)):
        state = hass.states.get(entity) if entity else None
        if state is None:
            continue
        # one signed number: each direction has its own side of zero (the other way round when inverted)
        low_side = signed and discharge != bool(out.get(CONF_SETPOINT_INVERT))
        edge = as_float(state.attributes.get("min" if low_side else "max"))
        if edge is None:
            continue
        unit = str(state.attributes.get("unit_of_measurement") or "").strip().lower()
        watts = (-edge if low_side else edge) * (1000.0 if unit == "kw" else 1.0)
        if watts > 0:
            out.setdefault(key, float(round(watts)))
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
