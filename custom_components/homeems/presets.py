"""Device presets: pre-fill entity choices for known integrations.

A preset only *suggests* entities; the user always sees and confirms the
full form, so wrong guesses are harmless. A preset is named after the
integration's domain. Each role lists patterns, tried in order:

* ``key``: the entity registry ``translation_key`` (stable across languages);
* ``_suffix`` / ``-suffix``: the end of the entity id or the unique id;
* ``.suffix``: the end of the unique id only (ids built with dots);
* ``~part``: a part anywhere in the unique id (for ids with the serial at the end);
* any of these may start with ``platform:`` (``number:``, ``select:``, ...) to only
  look at entities of that platform.

The chosen device is searched first, then the other devices of the same
integration entry: some integrations keep the controls on a separate device
(a "manager" or the inverter) next to the battery.
"""

from __future__ import annotations

import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .adapters import as_float
from .const import (
    ACTUATOR_BUTTON, ACTUATOR_SELECT, CONF_ACTUATOR, CONF_BATTERY_POWER, CONF_BATTERY_POWER_INVERT, CONF_CAPACITY_ENTITY,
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
    CONF_ENABLE_INVERT, CONF_ENABLE_OFF, CONF_ENABLE_ON, CONF_ENERGY_ENTITY, CONF_EV_CAPACITY_ENTITY, CONF_EV_RANGE_ENTITY,
    CONF_POWER_ENTITY, CONF_START_OPTION, CONF_VEHICLE_PLUG_ENTITY, PRESET_HOME_CONNECT, PRESET_IMEON, PRESET_KOSTAL, PRESET_LEKTRICO,
    PRESET_LG, PRESET_MIELE_CORE, PRESET_NRGKICK, PRESET_OPENEVSE, PRESET_RENAULT, PRESET_SMARTTHINGS, PRESET_SOLAREDGE_CORE,
    PRESET_SOLARLOG, PRESET_TESLA_FLEET, PRESET_TESLEMETRY, PRESET_TESSIE, PRESET_V2C, PRESET_VOLVO, PRESET_ZEVERSOLAR,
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
    # SolarEdge Modbus, the integration that is part of Home Assistant: the controls are on the inverter or a storage
    # device. It does not say how much the battery holds unless a hidden sensor is switched on: filled in by hand
    PRESET_SOLAREDGE_CORE: {
        CONF_SOC_ENTITY: ("sensor:state_of_energy", "sensor:storage_state_of_charge"),
        CONF_SETPOINT_ENTITY: ("number:charge_limit",),
        CONF_DISCHARGE_SETPOINT_ENTITY: ("number:discharge_limit",),
        CONF_DIRECTION_ENTITY: ("select:storage_command_mode",),
        CONF_MODE_ENTITY: ("select:storage_control_mode",),
        CONF_MIN_SOC_ENTITY: ("number:backup_reserve",),
    },
    # ---- appliances
    PRESET_MIELE: {
        CONF_START_ENTITY: ("start_process",),
        CONF_STOP_ENTITY: ("stop_process",),
        CONF_READY_ENTITY: ("mobile_start",),
        CONF_STATE_ENTITY: ("running",),
    },
    PRESET_MIELE_CORE: {
        CONF_START_ENTITY: ("button:start",),
        CONF_STOP_ENTITY: ("button:stop",),
        CONF_READY_ENTITY: ("binary_sensor:mobile_start",),
        CONF_STATE_ENTITY: ("sensor:status",),
    },
    # Home Connect (Bosch, Siemens, Neff, ...): choosing the active program starts it
    PRESET_HOME_CONNECT: {
        CONF_START_ENTITY: ("select:active_program",),
        CONF_STOP_ENTITY: ("button:stop_program",),
        CONF_READY_ENTITY: ("binary_sensor:remote_start",),
        CONF_STATE_ENTITY: ("sensor:operation_state",),
    },
    PRESET_SMARTTHINGS: {
        CONF_START_ENTITY: ("select:operating_state",),
        CONF_READY_ENTITY: ("binary_sensor:remote_control",),
        CONF_STATE_ENTITY: ("sensor:washer_machine_state", "sensor:dryer_machine_state", "sensor:dishwasher_machine_state"),
        CONF_POWER_ENTITY: ("sensor:_power_meter", "sensor:_powerConsumptionReport_powerConsumption_power_meter"),
    },
    PRESET_LG: {
        CONF_START_ENTITY: ("select:operation_mode",),
        CONF_READY_ENTITY: ("binary_sensor:remote_control_enabled",),
        CONF_STATE_ENTITY: ("sensor:current_state",),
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
    PRESET_V2C: {
        CONF_CURRENT_ENTITY: ("number:intensity",),
        CONF_ENABLE_ENTITY: ("switch:paused",),  # on: paused
        CONF_CONNECTED_ENTITY: ("binary_sensor:connected", "binary_sensor:_connected"),
        CONF_CHARGER_POWER: ("sensor:charge_power",),
        CONF_CHARGER_ENERGY: ("sensor:charge_energy",),
    },
    # no switch for charging: a limit of 0 A pauses
    PRESET_LEKTRICO: {
        CONF_CURRENT_ENTITY: ("number:dynamic_limit",),
        CONF_CONNECTED_ENTITY: ("sensor:state",),
        CONF_CHARGER_POWER: ("sensor:_power",),
        CONF_CHARGER_ENERGY: ("sensor:lifetime_energy", "sensor:_energy"),
    },
    PRESET_NRGKICK: {
        CONF_CURRENT_ENTITY: ("number:current_set",),
        CONF_ENABLE_ENTITY: ("switch:charging_enabled",),
        CONF_CONNECTED_ENTITY: ("sensor:status",),
        CONF_CHARGER_POWER: ("sensor:total_active_power",),
        CONF_CHARGER_ENERGY: ("sensor:total_charged_energy",),
    },
    PRESET_OPENEVSE: {
        CONF_CURRENT_ENTITY: ("number:charge_rate",),
        CONF_ENABLE_ENTITY: ("select:override_state",),
        CONF_CONNECTED_ENTITY: ("binary_sensor:vehicle",),
        CONF_CHARGER_POWER: ("sensor:charging_power", "sensor:current_power"),
        CONF_CHARGER_ENERGY: ("sensor:usage_total", "sensor:usage_session"),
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
    PRESET_SOLAREDGE_CORE: {CONF_SOLAR_POWER: ("sensor:dc_power",), CONF_PV_LIMIT_ENTITY: ("number:active_power_limit",)},
    PRESET_KOSTAL: {CONF_SOLAR_POWER: ("sensor:_dc_p",)},
    PRESET_SOLARLOG: {CONF_SOLAR_POWER: ("sensor:power_ac",)},
    PRESET_ZEVERSOLAR: {CONF_SOLAR_POWER: ("sensor:_pac",)},
    PRESET_IMEON: {CONF_SOLAR_POWER: ("sensor:pv_power_total",)},
}

_TESLA: dict[str, tuple[str, ...]] = {
    CONF_EV_SOC_ENTITY: ("sensor:charge_state_battery_level", "sensor:charge_state_usable_battery_level"),
    CONF_EV_RANGE_ENTITY: ("sensor:charge_state_battery_range",),
    CONF_VEHICLE_PLUG_ENTITY: ("binary_sensor:charge_state_conn_charge_cable",),
}
_VEHICLE_MAPS: dict[str, dict[str, tuple[str, ...]]] = {
    PRESET_TESLA_FLEET: _TESLA, PRESET_TESLEMETRY: _TESLA, PRESET_TESSIE: _TESLA,
    PRESET_RENAULT: {CONF_EV_SOC_ENTITY: ("sensor:_battery_level",), CONF_EV_RANGE_ENTITY: ("sensor:battery_autonomy",),
                     CONF_VEHICLE_PLUG_ENTITY: ("binary_sensor:_plugged_in",)},
    PRESET_VOLVO: {CONF_EV_SOC_ENTITY: ("sensor:_battery_charge_level",), CONF_EV_CAPACITY_ENTITY: ("sensor:_battery_capacity",),
                   CONF_EV_RANGE_ENTITY: ("sensor:_distance_to_empty_battery",)},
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
    PRESET_SOLAREDGE_CORE: {
        CONF_CONTROL_TYPE: CONTROL_DIRECTION,
        CONF_DIRECTION_CHARGE: "charge_from_solar_and_grid",
        CONF_DIRECTION_DISCHARGE: "discharge_to_maximize_export",
        CONF_MODE_OPTION: "remote_control",
    },
    PRESET_MIELE_CORE: {
        CONF_ACTUATOR: ACTUATOR_BUTTON,
        CONF_READY_STATES: ["on"],
        CONF_RUNNING_STATES: ["in_use"],
        CONF_PROFILE_SHAPE: "heat_first",
    },
    PRESET_HOME_CONNECT: {
        CONF_ACTUATOR: ACTUATOR_SELECT, CONF_READY_STATES: ["on"], CONF_RUNNING_STATES: ["run"], CONF_PROFILE_SHAPE: "heat_first",
    },
    PRESET_SMARTTHINGS: {
        CONF_ACTUATOR: ACTUATOR_SELECT, CONF_START_OPTION: "run", CONF_READY_STATES: ["on"], CONF_RUNNING_STATES: ["run"],
        CONF_PROFILE_SHAPE: "heat_first",
    },
    PRESET_LG: {
        CONF_ACTUATOR: ACTUATOR_SELECT, CONF_START_OPTION: "start", CONF_READY_STATES: ["on"],
        CONF_RUNNING_STATES: ["running", "detecting", "prewash", "soaking", "rinsing", "spinning", "steam_softening", "drying",
                              "cooling", "wrinkle_care"],
        CONF_PROFILE_SHAPE: "heat_first",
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
    PRESET_V2C: {CONF_ENABLE_INVERT: True},
    PRESET_LEKTRICO: {CONF_CONNECTED_STATES: ["connected", "charging", "paused", "paused_by_scheduler", "need_auth"], CONF_PAUSE_BY_CURRENT: True},
    PRESET_NRGKICK: {CONF_CONNECTED_STATES: ["connected", "charging", "wakeup"]},
    PRESET_OPENEVSE: {CONF_ENABLE_ON: "active", CONF_ENABLE_OFF: "disabled"},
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


ONE_DEVICE = (PRESET_MIELE_CORE, PRESET_MIELE, PRESET_HOME_CONNECT, PRESET_SMARTTHINGS, PRESET_LG)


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


def device_preset(hass: HomeAssistant, device_id: str | None, presets: list[str]) -> str | None:
    """The preset that belongs to the integration of this device, when there is one."""
    for e in _entries(hass, device_id) if device_id else []:
        if e.device_id == device_id and e.platform in presets:
            return e.platform
    return None


# ---- any other device: looked up by what its entities measure and are called


def _find(entries: list[er.RegistryEntry], platform: str, units: str, words: tuple[str, ...], but: str = "", only: bool = False,
          classes: tuple[str, ...] = ()) -> er.RegistryEntry | None:
    """The first entity with one of ``words`` (tried in order) that measures in ``units``; with ``only`` also the only
    one there is. ``but``: words it may not have."""
    left = []
    for e in entries:
        if e.domain != platform or e.disabled_by or (units and str(e.unit_of_measurement or "") not in units.split("|")):
            continue
        if classes and str(e.device_class or e.original_device_class or "") not in classes:
            continue
        name = "_".join(str(x) for x in (e.original_name, e.translation_key, e.entity_id.split(".")[1]) if x).lower().replace(" ", "_")
        if not (but and re.search(but, name)):
            left.append((name, e))
    for word in words:
        for name, e in left:
            if re.search(word, name):
                return e
    return left[0][1] if only and len(left) == 1 else None


def _options(hass: HomeAssistant, entry: er.RegistryEntry) -> list[str]:
    state = hass.states.get(entry.entity_id)
    found = (state.attributes.get("options") if state is not None else None) or (entry.capabilities or {}).get("options") or []
    return [str(o) for o in found]


def detect(hass: HomeAssistant, device_id: str, kind: str) -> dict[str, Any]:
    """Suggestions for a device of an integration HomeEMS has no preset for."""
    every = _entries(hass, device_id)
    own = [e for e in every if e.device_id == device_id]
    out: dict[str, Any] = {}
    w = "W|kW"

    def put(key: str, hit: er.RegistryEntry | None) -> None:
        if hit is not None:
            out[key] = hit.entity_id

    if kind == "solar":
        put(CONF_SOLAR_POWER, _find(own, "sensor", w, ("pv.*(total|power)", "solar", "photovolt", "production|generation", "dc_power|input_power",
                                                       "(ac|active|output|current)_power"),
                                    "grid|batt|load|house|home|consum|export|import|phase|_l[123]|string|pv_?[1-9]|max|rated|peak", True))
    elif kind == "battery":
        put(CONF_SOC_ENTITY, _find(own, "sensor", "%", ("state_of_charge|soc", "batt", "charge|level"), "min|max|limit|reserve|health|soh|target|humid", True))
        put(CONF_CAPACITY_ENTITY, _find(own, "sensor", "Wh|kWh", ("rated|total_cap|usable_cap|nominal", "capacity"), "charged|discharged|today|remain|avail"))
        put(CONF_BATTERY_POWER, _find(own, "sensor", w, ("^(?!.*charg).*batt.*power",), "grid|pv|solar|load|max|rated|limit"))
        put(CONF_SETPOINT_ENTITY, _find(own, "number", w, ("set_?point", "charge.*power|power.*charge", "power"), "limit|max|min|discharg|export|import|feed"))
    elif kind == "ev_charger":
        put(CONF_CURRENT_ENTITY, _find(own, "number", "A", ("charg.*(current|limit)", "current|limit|intensity|amp"), "min|phase|fallback|fuse|main|grid|install|offline", True))
        switch = _find(own, "switch", "", ("^(?!.*pause).*charg.*(enable|control|allow|start)|(enable|allow|start).*charg", "charg(e|ing|er)?$"),
                       "lock|solar|eco|schedul|light|led|smart|boost|phase|pause")
        pause = None if switch else _find(own, "switch", "", ("pause",), "schedul|solar")
        put(CONF_ENABLE_ENTITY, switch or pause)
        if pause is not None:
            out[CONF_ENABLE_INVERT] = True
        put(CONF_CONNECTED_ENTITY, _find(own, "binary_sensor", "", ("vehicle|car|ev|cable|plug|connect",), "cloud|online|wifi|network|internet|server|mqtt|ocpp",
                                         True, ("plug",))
            or _find(own, "binary_sensor", "", ("(vehicle|car|cable|plug)", ), "cloud|online|wifi|network|charging|error|lock"))
        put(CONF_CHARGER_POWER, _find(own, "sensor", w, ("charg.*power|power.*charg", "total.*power|power.*total", "power"), "max|limit|rated|avail|offer|_l[123]|phase|grid|solar|house", True))
        put(CONF_CHARGER_ENERGY, _find(own, "sensor", "Wh|kWh", ("total|lifetime", "session|charged|added", "energy"), "_l[123]|phase|grid|solar|house|cost|remain", True))
    elif kind == "vehicle":
        put(CONF_EV_SOC_ENTITY, _find(own, "sensor", "%", ("state_of_charge|soc", "batt.*(level|charge)|charge_level", "batt"),
                                      "target|limit|min|max|12v|aux|key|tyre|tire|fob|health|soh", True, ("battery",)))
        put(CONF_EV_RANGE_ENTITY, _find(own, "sensor", "km|mi", ("electric.*range|range.*electric|batt.*range|ev_range", "distance_to_empty_batt",
                                                                 "range|autonomy|distance_to_empty"),
                                        "odomet|mileage|trip|service|oil|inspect|fuel|tank|petrol|gasoline|diesel|full|maint"))
        put(CONF_EV_CAPACITY_ENTITY, _find(own, "sensor", "kWh", ("batt.*capacity|capacity.*batt",), "remain|avail|charged"))
        put(CONF_VEHICLE_PLUG_ENTITY, _find(own, "binary_sensor", "", ("plug|cable|connect",), "cloud|online|lock", True, ("plug",))
            or _find(own, "binary_sensor", "", ("plug|cable|charger_conn",), "cloud|online|lock"))
    elif kind == "appliance":
        button = _find(own, "button", "", ("(^|_)start",), "restart|time|delay")
        if button is not None:
            put(CONF_START_ENTITY, button)
            out[CONF_ACTUATOR] = ACTUATOR_BUTTON
        else:
            for e in own:
                go = next((o for o in _options(hass, e) if o.lower() in ("start", "run")), None) if e.domain == "select" else None
                if go is not None:
                    out.update({CONF_START_ENTITY: e.entity_id, CONF_ACTUATOR: ACTUATOR_SELECT, CONF_START_OPTION: go})
                    break
        put(CONF_STOP_ENTITY, _find(own, "button", "", ("(^|_)stop",), "time"))
        ready = _find(own, "binary_sensor", "", ("mobile_start|remote_start|smart_start", "remote"), "")
        if ready is not None:
            put(CONF_READY_ENTITY, ready)
            out[CONF_READY_STATES] = ["on"]
        for e in own:
            runs = [o for o in _options(hass, e) if re.fullmatch("run|running|in_use|in use|active", o.lower())] if e.domain == "sensor" else []
            if runs:
                out[CONF_STATE_ENTITY], out[CONF_RUNNING_STATES] = e.entity_id, runs
                break
        put(CONF_POWER_ENTITY, _find(own, "sensor", w, ("power",), "max|rated|limit", True))
        put(CONF_ENERGY_ENTITY, _find(own, "sensor", "Wh|kWh", ("total", "energy"), "today|day|week|month|year|cost|forecast", True))
    return out


def suggestions(hass: HomeAssistant, preset: str, device_id: str | None, kind: str | None = None) -> dict[str, Any]:
    """Suggested config values for ``preset`` on ``device_id`` (``kind`` "solar", "vehicle": maps of their own)."""
    if kind in ("solar", "vehicle"):
        out: dict[str, Any] = {}
        mapping = (_SOLAR_MAPS if kind == "solar" else _VEHICLE_MAPS).get(preset)
    else:
        out = dict(_FIXED.get(preset, {}))
        mapping = _MAPS.get(preset)
    if not mapping or not device_id:
        return out
    entries = _entries(hass, device_id)
    if kind == "vehicle" or preset in ONE_DEVICE:  # one account holds them all: never the start of another machine
        entries = [e for e in entries if e.device_id == device_id]
    if kind == "solar":  # an inverter's battery can measure under the same name
        entries = [e for e in entries if "battery" not in f"{e.unique_id} {e.entity_id}".lower()]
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
        if 0 < watts <= 100_000:  # more is no real limit (SolarEdge: 1 MW)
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
