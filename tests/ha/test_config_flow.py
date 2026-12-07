"""Config flow, options flow and subentry flows."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homeems.const import DOMAIN

GRID = {
    "name": "My EMS",
    "phases": "3",
    "fuse_a": 25,
    "voltage": 230,
    "safety_margin_a": 1,
    "grid_power_entity": "sensor.grid_power",
    "grid_power_invert": False,
}


async def _start(hass: HomeAssistant) -> dict:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], GRID)
    assert result["step_id"] == "tariff_type"
    return result


async def test_flow_dynamic_tariff(recorder_mock, hass: HomeAssistant) -> None:
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"tariff_type": "dynamic"})
    assert result["step_id"] == "tariff_dynamic"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {
        "price_entities": ["sensor.prices"], "price_scale": 1, "price_all_in": True, "markup_pct": 0,
        "markup_fixed": 0, "energy_tax": 0, "vat_pct": 21, "export_mode": "import", "export_fixed_price": 0,
        "export_adjust": 0, "export_include_vat": False, "export_floor_zero": False,
        "net_metering": True, "net_metering_end": "2027-01-01",
    })
    assert result["step_id"] == "forecast"
    # house sensor chosen but missing -> error
    base = {"house_exclude_planned": True, "history_days": 14, "weekday_weight": 2, "recent_weight": 2,
            "extra_pct": 10, "fallback_w": 400, "solar_combine": "mean", "solar_scale": 1}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {**base, "house_source": "sensor"})
    assert result["errors"] == {"house_entity": "house_entity_required"}
    with _no_setup():
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {**base, "house_source": "derived"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "My EMS"
    opts = result["options"]
    assert opts["phases"] == 3 and opts["tariff_type"] == "dynamic"
    assert opts["net_metering"] is True and opts["net_metering_end"] == "2027-01-01"
    assert "name" not in opts


async def test_flow_fixed_dual_tariff(recorder_mock, hass: HomeAssistant) -> None:
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"tariff_type": "fixed"})
    assert result["step_id"] == "tariff_fixed"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {
        "fixed_normal_price": 0.30, "fixed_dual": True, "fixed_low_price": 0.25, "low_start": "23:00:00",
        "low_end": "07:00:00", "weekend_low": True, "export_fixed_price": 0.05, "net_metering": False,
    })
    assert result["step_id"] == "forecast"


def _no_setup():
    from unittest.mock import patch

    return patch("custom_components.homeems.async_setup_entry", return_value=True)


async def test_options_menu_grid(recorder_mock, hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={**{k: v for k, v in GRID.items() if k != "name"},
                                                                  "phases": 1, "export_limit_w": 5000})
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "grid"})
    assert result["step_id"] == "grid"
    # clear the export limit, change the fuse
    data = {k: v for k, v in GRID.items() if k != "name"} | {"fuse_a": 35}
    with _no_setup():
        result = await hass.config_entries.options.async_configure(result["flow_id"], data)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["fuse_a"] == 35
    assert entry.options["phases"] == 3
    assert "export_limit_w" not in entry.options


async def test_subentry_charger_and_single_battery(recorder_mock, hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={"grid_power_entity": "sensor.grid_power"})
    entry.add_to_hass(hass)

    result = await hass.config_entries.subentries.async_init((entry.entry_id, "ev_charger"), context={"source": "user"})
    assert result["step_id"] == "user"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"preset": "generic"})
    assert result["step_id"] == "details"
    charger = {
        "name": "Driveway", "current_entity": "number.charger_current", "charger_phases": "1", "charger_phase": "2",
        "min_current_a": 6, "max_current_a": 16, "safety_band_a": 2, "upscale_delay_s": 120, "max_up_step_a": 2,
        "response_s": 5, "measure_delay_s": 2, "start_delay_s": 60, "stop_delay_s": 300,
        "current_write_interval_s": 5, "ev_capacity_kwh": 58, "ev_charge_efficiency": 0.9,
        "default_target_soc": 80, "default_departure": "07:30:00", "battery_may_supply": False,
        "ev_solar_priority": True,
    }
    bad = await hass.config_entries.subentries.async_configure(result["flow_id"], {**charger, "min_current_a": 20})
    assert bad["errors"] == {"min_current_a": "min_above_max"}
    with _no_setup():
        result = await hass.config_entries.subentries.async_configure(bad["flow_id"], charger)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    sub = next(s for s in entry.subentries.values() if s.subentry_type == "ev_charger")
    assert sub.title == "Driveway" and sub.data["charger_phase"] == 2 and sub.data["preset"] == "generic"

    # battery: first one is allowed, second aborts
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "battery"), context={"source": "user"})
    assert result["step_id"] == "user"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"preset": "generic"})
    battery = {
        "name": "Battery", "soc_entity": "sensor.bat_soc", "capacity_kwh": 5.0, "min_soc": 10, "max_soc": 100,
        "battery_power_invert": False, "control_type": "signed_number", "setpoint_entity": "number.bat_setpoint",
        "setpoint_invert": False, "max_charge_w": 2500, "max_discharge_w": 2500, "charge_efficiency": 0.95,
        "discharge_efficiency_low": 0.9, "discharge_efficiency_high": 0.95, "allow_grid_charge": True,
        "allow_export": False, "wear_cost": 0, "write_min_delta_w": 15, "write_min_interval_s": 1, "response_s": 3,
        "measure_delay_s": 1, "mode_restore_s": 60,
    }
    with _no_setup():
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], battery)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "battery"), context={"source": "user"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "battery_exists"


async def test_subentry_appliance_requires_start_entity(recorder_mock, hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={"grid_power_entity": "sensor.grid_power"})
    entry.add_to_hass(hass)
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "appliance"), context={"source": "user"})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"preset": "generic"})
    data = {
        "name": "Dishwasher", "actuator": "button", "switch_off_after_run": False, "running_threshold_w": 10,
        "duration_min": 150, "energy_kwh": 1.1, "profile_shape": "heat_first", "learn_profile": True,
        "default_finish_time": "07:00:00", "max_ahead_h": 36, "confirm_timeout_s": 60, "end_debounce_s": 180,
        "protected": False, "auto_schedule_when_ready": False,
    }
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], data)
    assert result["errors"] == {"start_entity": "start_entity_required"}
    with _no_setup():
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"], {**data, "start_entity": "button.dishwasher_start"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
