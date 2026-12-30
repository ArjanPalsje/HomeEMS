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


COMPOSITION = {"price_scale": 1, "price_all_in": True, "markup_pct": 0, "markup_fixed": 0, "energy_tax": 0, "vat_pct": 21}
EXPORT = {"export_mode": "import_minus", "export_fixed_price": 0, "export_below_import": 0.02, "export_adjust": 0,
          "export_include_vat": False, "export_floor_zero": False, "net_metering": True, "net_metering_end": "2027-01-01"}
FORECAST = {"house_exclude_planned": True, "history_days": 14, "weekday_weight": 2, "recent_weight": 2,
            "fallback_w": 400}


async def test_flow_price_blocks(recorder_mock, hass: HomeAssistant) -> None:
    # a Nord Pool-like sensor: 24 numbers for today, 24 for tomorrow
    hass.states.async_set("sensor.prices", "0.3", {"today": [0.3] * 24, "tomorrow": [0.2] * 24, "unit": "EUR/kWh"})
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"tariff_type": "blocks"})
    assert result["step_id"] == "tariff_blocks"
    # wrong attribute -> error that lists the attributes that do hold lists
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"price_entity": "sensor.prices", "price_attribute": "raw_today", **COMPOSITION})
    assert result["errors"] == {"price_attribute": "no_prices_found"}
    assert result["description_placeholders"]["attributes"] == "today, tomorrow"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {
        "price_entity": "sensor.prices", "price_attribute": "today", "price_tomorrow_attribute": "tomorrow", **COMPOSITION})
    assert result["step_id"] == "tariff_export"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], EXPORT)
    assert result["step_id"] == "forecast"
    # house sensor chosen but missing -> error
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {**FORECAST, "house_source": "sensor"})
    assert result["errors"] == {"house_entity": "house_entity_required"}
    with _no_setup():
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {**FORECAST, "house_source": "derived"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "My EMS"
    opts = result["options"]
    assert opts["phases"] == 3 and opts["tariff_type"] == "blocks"
    assert opts["price_attribute"] == "today" and opts["price_tomorrow_attribute"] == "tomorrow"
    assert opts["export_mode"] == "import_minus" and opts["export_below_import"] == 0.02
    assert opts["net_metering"] is True and opts["net_metering_end"] == "2027-01-01"
    assert "name" not in opts


async def test_flow_current_price(recorder_mock, hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.price_now", "unknown")
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"tariff_type": "current"})
    assert result["step_id"] == "tariff_current"
    data = {"price_entity": "sensor.price_now", "price_forecast": "history", "price_history_days": 7, **COMPOSITION}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    assert result["errors"] == {"price_entity": "price_not_numeric"}
    hass.states.async_set("sensor.price_now", "0.27")
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    assert result["step_id"] == "tariff_export"


async def test_flow_one_price(recorder_mock, hass: HomeAssistant) -> None:
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"tariff_type": "fixed"})
    assert result["step_id"] == "tariff_fixed"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {
        "fixed_normal_price": 0.30, "export_mode": "import_minus", "export_fixed_price": 0, "export_below_import": 0.03,
        "export_floor_zero": False, "net_metering": False,
    })
    assert result["step_id"] == "forecast"


async def test_flow_day_night(recorder_mock, hass: HomeAssistant) -> None:
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"tariff_type": "day_night"})
    assert result["step_id"] == "tariff_day_night"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {
        "fixed_normal_price": 0.30, "fixed_low_price": 0.25, "low_start": "23:00:00", "low_end": "07:00:00",
        "weekend_low": True, "export_mode": "fixed", "export_fixed_price": 0.05, "export_below_import": 0,
        "export_floor_zero": False, "net_metering": False,
    })
    assert result["step_id"] == "forecast"


async def test_options_switch_tariff_type(recorder_mock, hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={
        "grid_power_entity": "sensor.grid_power", "tariff_type": "fixed", "fixed_normal_price": 0.3, "fixed_dual": True,
        "fixed_low_price": 0.2})
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "tariff_type"})
    assert result["data_schema"]({})["tariff_type"] == "day_night"  # old 'fixed + dual' shows as day/night
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"tariff_type": "fixed"})
    assert result["step_id"] == "tariff_fixed"
    with _no_setup():
        result = await hass.config_entries.options.async_configure(result["flow_id"], {
            "fixed_normal_price": 0.28, "export_mode": "fixed", "export_fixed_price": 0.01, "export_below_import": 0,
            "export_floor_zero": False, "net_metering": False})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["tariff_type"] == "fixed" and "fixed_dual" not in entry.options
    assert entry.options["fixed_normal_price"] == 0.28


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


async def test_options_display_weather(recorder_mock, hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={k: v for k, v in GRID.items() if k != "name"})
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert "display" in result["menu_options"]
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "display"})
    assert result["step_id"] == "display"
    with _no_setup():
        result = await hass.config_entries.options.async_configure(result["flow_id"], {"weather_entity": "weather.home"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["weather_entity"] == "weather.home"
    assert entry.options["house_style"] == "detached"  # the default
    assert entry.options["battery_paths"] is True
    assert entry.options["battery_color"] == [74, 168, 255]
    # clearing the field removes the setting
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "display"})
    with _no_setup():
        await hass.config_entries.options.async_configure(result["flow_id"], {"house_style": "terraced"})
    assert "weather_entity" not in entry.options
    assert entry.options["house_style"] == "terraced"


def _nested(result, flat: dict) -> dict:
    """Put flat form values into the sections of the shown form."""
    from homeassistant.data_entry_flow import section  # noqa: PLC0415

    out: dict = {}
    for key, val in result["data_schema"].schema.items():
        name = str(key)
        if isinstance(val, section):
            out[name] = {str(k): flat[str(k)] for k in val.schema.schema if str(k) in flat}
        elif name in flat:
            out[name] = flat[name]
    return out


async def test_subentry_charger_and_single_battery(recorder_mock, hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={"grid_power_entity": "sensor.grid_power", "phases": 3})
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
    }
    bad = await hass.config_entries.subentries.async_configure(result["flow_id"], _nested(result, {**charger, "min_current_a": 20}))
    assert bad["errors"] == {"min_current_a": "min_above_max"}
    with _no_setup():
        result = await hass.config_entries.subentries.async_configure(bad["flow_id"], _nested(bad, charger))
    assert result["type"] is FlowResultType.CREATE_ENTRY
    sub = next(s for s in entry.subentries.values() if s.subentry_type == "ev_charger")
    assert sub.title == "Driveway" and sub.data["charger_phase"] == 2 and sub.data["preset"] == "generic"

    # batteries: as many as there are, each with its own setting to control
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "battery"), context={"source": "user"})
    assert result["step_id"] == "user"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"preset": "generic"})
    battery = {
        "name": "Battery", "soc_entity": "sensor.bat_soc", "capacity_kwh": 5.0, "min_soc": 10, "max_soc": 100,
        "battery_power_invert": False, "control_type": "signed_number", "setpoint_entity": "number.bat_setpoint",
        "setpoint_invert": False, "max_charge_w": 2500, "max_discharge_w": 2500, "roundtrip_efficiency": 0.9,
         "allow_grid_charge": True,
        "allow_export": False, "wear_cost": 0, "write_min_delta_w": 15, "write_min_interval_s": 1, "response_s": 3,
        "measure_delay_s": 1, "mode_restore_s": 60,
        "grid_guard": True, "grid_guard_a": 27, "battery_phase": "2", "battery_charges_car": True,
    }
    assert "grid_guard" in {str(k) for k in result["data_schema"].schema}
    with _no_setup():
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], _nested(result, battery))
    assert result["type"] is FlowResultType.CREATE_ENTRY
    bsub = next(s for s in entry.subentries.values() if s.subentry_type == "battery")
    assert bsub.data["grid_guard"] is True and bsub.data["grid_guard_a"] == 27 and bsub.data["battery_phase"] == 2
    assert bsub.data["battery_charges_car"] is True  # asked because a charger is set up
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "battery"), context={"source": "user"})
    assert result["step_id"] == "user"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"preset": "generic"})
    same = await hass.config_entries.subentries.async_configure(result["flow_id"], _nested(result, battery))
    assert "actuator_in_use" in same["errors"].values()
    with _no_setup():
        result = await hass.config_entries.subentries.async_configure(
            same["flow_id"], _nested(same, {**battery, "name": "Second", "setpoint_entity": "number.bat2_setpoint",
                                            "soc_entity": "sensor.bat2_soc"}))
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert sum(s.subentry_type == "battery" for s in entry.subentries.values()) == 2


async def test_single_phase_needs_no_phase_choice(recorder_mock, hass: HomeAssistant) -> None:
    """With one phase coming in, the charger and battery forms ask for no phase."""
    from homeassistant.data_entry_flow import section  # noqa: PLC0415

    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={"grid_power_entity": "sensor.grid_power", "phases": 1})
    entry.add_to_hass(hass)

    def fields(result) -> set[str]:
        out = set()
        for key, val in result["data_schema"].schema.items():
            out |= {str(k) for k in val.schema.schema} if isinstance(val, section) else {str(key)}
        return out

    for kind, phase_key in (("ev_charger", "charger_phase"), ("battery", "battery_phase")):
        result = await hass.config_entries.subentries.async_init((entry.entry_id, kind), context={"source": "user"})
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"preset": "generic"})
        assert phase_key not in fields(result)
        if kind == "battery":
            assert {"grid_guard", "grid_guard_a"} <= fields(result)
            assert "battery_charges_car" not in fields(result)  # no charger set up: nothing to ask


async def test_subentry_appliance_requires_start_entity(recorder_mock, hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={"grid_power_entity": "sensor.grid_power"})
    entry.add_to_hass(hass)
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "appliance"), context={"source": "user"})
    assert result["step_id"] == "user"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"kind": "program"})
    assert result["step_id"] == "program"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"preset": "generic"})
    assert result["step_id"] == "details"
    data = {
        "name": "Dishwasher", "actuator": "button", "switch_off_after_run": False, "running_threshold_w": 10,
        "duration_min": 150, "energy_kwh": 1.1, "profile_shape": "heat_first", "learn_profile": True,
        "default_finish_time": "07:00:00", "max_ahead_h": 36, "confirm_timeout_s": 60, "end_debounce_s": 180,
        "protected": False, "auto_schedule_when_ready": False,
    }
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], _nested(result, data))
    assert result["errors"] == {"start_entity": "start_entity_required"}
    with _no_setup():
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"], _nested(result, {**data, "start_entity": "button.dishwasher_start"}))
    assert result["type"] is FlowResultType.CREATE_ENTRY
    sub = next(s for s in entry.subentries.values() if s.subentry_type == "appliance")
    assert sub.data["kind"] == "program"


async def test_subentry_heating_and_switched_load(recorder_mock, hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={"grid_power_entity": "sensor.grid_power"})
    entry.add_to_hass(hass)
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "appliance"), context={"source": "user"})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"kind": "heating"})
    assert result["step_id"] == "heating"
    # starting values for heating are filled in
    defaults = {str(k): k.default() for k in result["data_schema"].schema if hasattr(k, "default") and callable(k.default)}
    assert defaults["name"] == "Heating" and defaults["comfort_temperature"] == 20.0
    flat = {
        "name": "Living room", "flex_control": "switch", "control_entity": "switch.heater", "comfort_temperature": 20,
        "rated_power_w": 1500, "min_temperature": 18, "max_temperature": 22, "cheap_share_pct": 25, "boost_offset": 1,
        "expensive_share_pct": 25, "eco_offset": 1, "use_solar_surplus": True, "hysteresis": 0.3, "min_on_min": 10,
        "min_off_min": 10, "setpoint_interval_min": 15, "surplus_delay_s": 120, "running_threshold_w": 10,
        "protected": False,
    }
    bad = await hass.config_entries.subentries.async_configure(result["flow_id"], _nested(result, flat))
    assert bad["errors"] == {"temperature_entity": "temperature_required"}
    bad2 = await hass.config_entries.subentries.async_configure(
        bad["flow_id"], _nested(bad, {**flat, "flex_control": "thermostat"}))
    assert bad2["errors"] == {"control_entity": "control_needs_thermostat"}
    with _no_setup():
        result = await hass.config_entries.subentries.async_configure(
            bad2["flow_id"], _nested(bad2, {**flat, "temperature_entity": "sensor.living_temp"}))
    assert result["type"] is FlowResultType.CREATE_ENTRY
    sub = next(s for s in entry.subentries.values() if s.subentry_type == "appliance")
    assert sub.data["kind"] == "heating" and sub.data["control_entity"] == "switch.heater"

    result = await hass.config_entries.subentries.async_init((entry.entry_id, "appliance"), context={"source": "user"})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"kind": "switched"})
    assert result["step_id"] == "switched"
    flat = {"name": "Pool pump", "control_entity": "switch.pool", "rated_power_w": 600, "daily_hours": 6,
            "ready_by_time": "20:00:00", "use_solar_surplus": True, "min_on_min": 60, "min_off_min": 5,
            "surplus_delay_s": 120, "running_threshold_w": 10, "protected": False}
    with _no_setup():
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], _nested(result, flat))
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_subentry_measured_device_needs_no_control(recorder_mock, hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={"grid_power_entity": "sensor.grid_power"})
    entry.add_to_hass(hass)
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "appliance"), context={"source": "user"})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"kind": "monitor"})
    assert result["step_id"] == "monitor"
    flat = {"name": "Washing machine", "power_entity": "sensor.washer_power", "learn_separately": True}
    with _no_setup():
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], _nested(result, flat))
    assert result["type"] is FlowResultType.CREATE_ENTRY
    sub = next(s for s in entry.subentries.values() if s.subentry_type == "appliance")
    assert sub.data["kind"] == "monitor" and sub.data["power_entity"] == "sensor.washer_power"


async def test_solar_panels_subentry(recorder_mock, hass: HomeAssistant) -> None:
    """The solar panels are added like the other devices, once; their settings are their own."""
    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={"grid_power_entity": "sensor.grid_power", "phases": 1})
    entry.add_to_hass(hass)
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "solar"), context={"source": "user"})
    assert result["step_id"] == "user"  # the brand of the inverter first
    presets = result["data_schema"].schema["preset"].config["options"]
    assert {"goodwe", "enphase_envoy", "sma", "fronius", "huawei_solar"} <= set(presets)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"preset": "generic"})
    assert result["step_id"] == "details"
    # weather models need the size of the panels
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {
        "name": "Roof", "solar_power_entity": "sensor.solar",
        "solar_forecast": {"solar_combine": "best", "solar_models": ["ecmwf_ifs025"]},
        "solar_limit": {}, "measurement": {"solar_delay_s": 5, "solar_fast_delay_s": 0.5},
    })
    assert result["errors"] == {"base": "solar_kwp_required"}
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {
        "name": "Roof", "solar_power_entity": "sensor.solar",
        "solar_forecast": {"solar_combine": "mean", "solar_scale": 0.9},
        "solar_limit": {"pv_peak_w": 4000},
        "measurement": {"solar_delay_s": 5, "solar_fast_power_entity": "sensor.solar_fast", "solar_fast_delay_s": 0.5},
    })
    assert result["type"] == "create_entry"
    sub = next(s for s in entry.subentries.values() if s.subentry_type == "solar")
    assert sub.data["solar_power_entity"] == "sensor.solar" and sub.data["pv_peak_w"] == 4000
    assert sub.data["solar_fast_power_entity"] == "sensor.solar_fast" and sub.data["solar_scale"] == 0.9
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "solar"), context={"source": "user"})
    assert result["type"] == "abort" and result["reason"] == "solar_exists"


async def test_solar_forecast_needs_the_solar_power(recorder_mock, hass: HomeAssistant) -> None:
    """A forecast without the measured solar power is not used: asked for, and a cleared field stays cleared."""
    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={"grid_power_entity": "sensor.grid_power", "phases": 1})
    entry.add_to_hass(hass)
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "solar"), context={"source": "user"})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"preset": "generic"})
    form = {"name": "", "solar_forecast": {"solar_forecast_entities": ["sensor.fc"], "solar_combine": "mean",
                                           "solar_scale": 1.0},
            "solar_limit": {}, "measurement": {"solar_delay_s": 5, "solar_fast_delay_s": 0.5}}
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], form)
    assert result["type"] == "form" and result["errors"] == {"solar_power_entity": "solar_power_required"}
    form["solar_power_entity"] = "sensor.solar"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], form)
    assert result["type"] == "create_entry"
    assert result["title"]  # an emptied name: the default, not an error


async def test_saved_solar_forecast_entry_that_is_not_loaded(recorder_mock, hass: HomeAssistant) -> None:
    """A forecast integration that is gone (or not started) stays in the choice, so the form can still be saved."""
    from types import MappingProxyType

    from homeassistant.config_entries import ConfigSubentry

    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={"grid_power_entity": "sensor.grid_power", "phases": 1})
    entry.add_to_hass(hass)
    hass.config_entries.async_add_subentry(entry, ConfigSubentry(
        data=MappingProxyType({"name": "Roof", "solar_power_entity": "sensor.solar", "solar_forecast_entries": ["gone"]}),
        subentry_type="solar", title="Roof", unique_id=None))
    sub = next(s for s in entry.subentries.values() if s.subentry_type == "solar")
    result = await entry.start_subentry_reconfigure_flow(hass, sub.subentry_id)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {
        "name": "Roof", "solar_power_entity": "sensor.solar",
        "solar_forecast": {"solar_forecast_entries": ["gone"], "solar_combine": "mean", "solar_scale": 1.0},
        "solar_limit": {}, "measurement": {"solar_delay_s": 5, "solar_fast_delay_s": 0.5}})
    assert result["type"] == "abort" and result["reason"] == "reconfigure_successful"


async def test_subentry_car_by_its_tag(recorder_mock, hass: HomeAssistant) -> None:
    """A car: its tag entity found (go-e "trx") and the tag in use now filled in; the charger set for it."""
    from homeassistant.config_entries import ConfigSubentryData  # noqa: PLC0415

    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={"grid_power_entity": "sensor.grid_power", "phases": 1},
                            subentries_data=[ConfigSubentryData(subentry_type="ev_charger", title="Driveway",
                                                                data={"current_entity": "number.c"}, unique_id=None)])
    entry.add_to_hass(hass)
    hass.states.async_set("select.goe_123_trx", "2", {"options": ["null", "0", "1", "2"]})
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "vehicle"), context={"source": "user"})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {})  # no device chosen
    assert result["step_id"] == "details"
    keys = {str(k): k for k in result["data_schema"].schema}
    assert "vehicle_charger" not in keys  # one charger: nothing to choose
    assert keys["vehicle_tag_entity"].description["suggested_value"] == "select.goe_123_trx"
    assert keys["vehicle_tag"].description["suggested_value"] == ["2"]
    bad = await hass.config_entries.subentries.async_configure(result["flow_id"], {
        "name": "Leaf", "vehicle_tag_entity": "select.goe_123_trx", "vehicle_tag": [" "], "ev_capacity_kwh": 40,
        "ev_charge_efficiency": 0.9})
    assert bad["errors"] == {"vehicle_tag": "tag_required"}
    with _no_setup():
        result = await hass.config_entries.subentries.async_configure(bad["flow_id"], {
            "name": "Leaf", "vehicle_tag_entity": "select.goe_123_trx", "vehicle_tag": ["2", " 5 "], "ev_capacity_kwh": 40,
            "ev_charge_efficiency": 0.9})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    sub = next(s for s in entry.subentries.values() if s.subentry_type == "vehicle")
    charger = next(s for s in entry.subentries.values() if s.subentry_type == "ev_charger")
    assert sub.title == "Leaf" and sub.data["vehicle_tag"] == ["2", "5"] and sub.data["vehicle_charger"] == charger.subentry_id
    # with a car set up, the charger's own battery fields are gone (the car has them); what was set stays
    hass.config_entries.async_update_subentry(entry, charger, data={**charger.data, "ev_capacity_kwh": 77})
    with _no_setup():
        result = await entry.start_subentry_reconfigure_flow(hass, charger.subentry_id)
        car_keys = {str(k) for k in result["data_schema"].schema["car"].schema.schema}
        assert "ev_capacity_kwh" not in car_keys and "ev_soc_entity" not in car_keys and "default_target_soc" in car_keys
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], {
            "name": "Driveway", "current_entity": "number.c", "charger_phases": "1", "min_current_a": 6, "max_current_a": 16,
            "car": {"default_target_soc": 80, "default_departure": "07:00"},
            "trips": {}, "sun_curve": {"ev_sun_short_w_4": 900}, "switching": {}, "phase_switch": {}, "v2x": {}, "control": {}})
    assert result["type"] == "abort", result
    assert entry.subentries[charger.subentry_id].data["ev_capacity_kwh"] == 77
    assert entry.subentries[charger.subentry_id].data["ev_sun_short_w_4"] == 900  # the curve is kept as well


async def test_subentry_car_tag_used_by_another_car(recorder_mock, hass: HomeAssistant) -> None:
    """A tag can belong to one car only: a second car with it is refused; another tag is fine."""
    from homeassistant.config_entries import ConfigSubentryData  # noqa: PLC0415

    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={"grid_power_entity": "sensor.grid_power", "phases": 1},
                            subentries_data=[
                                ConfigSubentryData(subentry_type="ev_charger", title="Driveway",
                                                   data={"current_entity": "number.c"}, unique_id=None),
                                ConfigSubentryData(subentry_type="vehicle", title="Tesla", unique_id=None,
                                                   data={"name": "Tesla", "vehicle_tag_entity": "select.goe_123_trx",
                                                         "vehicle_tag": ["1", "3"], "ev_capacity_kwh": 75})])
    entry.add_to_hass(hass)
    hass.states.async_set("select.goe_123_trx", "null")
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "vehicle"), context={"source": "user"})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {})  # no device chosen
    form = {"name": "Leaf", "vehicle_tag_entity": "select.goe_123_trx", "vehicle_tag": ["2", "3"], "ev_capacity_kwh": 40,
            "ev_charge_efficiency": 0.9}
    bad = await hass.config_entries.subentries.async_configure(result["flow_id"], form)
    assert bad["errors"] == {"vehicle_tag": "tag_in_use"}
    with _no_setup():
        result = await hass.config_entries.subentries.async_configure(bad["flow_id"], {**form, "vehicle_tag": ["2"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    # the car itself, saved again with its own tags: no error
    tesla = next(s for s in entry.subentries.values() if s.title == "Tesla")
    with _no_setup():
        result = await entry.start_subentry_reconfigure_flow(hass, tesla.subentry_id)
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], {
            "name": "Tesla", "vehicle_tag_entity": "select.goe_123_trx", "vehicle_tag": ["1", "3"], "ev_capacity_kwh": 75,
            "ev_charge_efficiency": 0.9})
    assert result["type"] == "abort" and result["reason"] == "reconfigure_successful"


async def test_energy_source_needs_its_meter(recorder_mock, hass: HomeAssistant) -> None:
    """Counting a device's energy with its own counter needs that counter: without it the form says so; with it
    the choice is kept."""
    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={"grid_power_entity": "sensor.grid_power"})
    entry.add_to_hass(hass)
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "appliance"), context={"source": "user"})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"kind": "monitor"})
    flat = {"name": "Washing machine", "power_entity": "sensor.washer_power", "learn_separately": True,
            "energy_source": "counter"}
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], _nested(result, flat))
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"energy_source": "energy_source_missing"}
    with _no_setup():
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"], _nested(result, {**flat, "energy_entity": "sensor.washer_energy"}))
    assert result["type"] is FlowResultType.CREATE_ENTRY
    sub = next(s for s in entry.subentries.values() if s.subentry_type == "appliance")
    assert sub.data["energy_source"] == "counter"


async def test_subentry_profile(recorder_mock, hass: HomeAssistant) -> None:
    """A profile: its kind fills in the start, an empty field changes nothing."""
    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={"grid_power_entity": "sensor.grid_power", "phases": 1})
    entry.add_to_hass(hass)
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "profile"), context={"source": "user"})
    assert result["step_id"] == "user"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"profile_kind": "outage"})
    keys = {str(k): k for k in result["data_schema"].schema}
    assert keys["profile_battery_mode"].description["suggested_value"] == "charge" and "devices" not in keys
    with _no_setup():
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], {
            "name": "Storm", "profile_battery_mode": "charge", "profile_reserve_soc": 90, "profile_no_v2x": True,
            "trigger": {"profile_trigger": "binary_sensor.storm"}})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = next(iter(entry.subentries.values())).data
    assert data["profile_kind"] == "outage" and data["profile_trigger"] == "binary_sensor.storm" and "profile_ev_mode" not in data


async def test_subentry_charger_phases_and_giving_back(recorder_mock, hass: HomeAssistant) -> None:
    """What switching phases and giving power back need is asked for."""
    entry = MockConfigEntry(domain=DOMAIN, title="EMS", options={"grid_power_entity": "sensor.grid_power", "phases": 3})
    entry.add_to_hass(hass)

    async def errors(phases="3", **kw):
        result = await hass.config_entries.subentries.async_init((entry.entry_id, "ev_charger"), context={"source": "user"})
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"preset": "generic"})
        data = {"name": "Driveway", "current_entity": "number.c", "charger_phases": phases, "min_current_a": 6, "max_current_a": 16, **kw}
        with _no_setup():
            result = await hass.config_entries.subentries.async_configure(result["flow_id"], _nested(result, data))
        return result.get("errors")

    assert await errors("1", phase_switch_entity="switch.p") == {"charger_phases": "phase_needs_three"}
    assert await errors(phase_switch_entity="select.p") == {"base": "phase_options_required"}
    assert await errors(v2x_mode="home") == {"base": "v2x_setpoint_required"}
    assert await errors(v2x_mode="home", v2x_setpoint_entity="number.g") == {"charger_power_entity": "v2x_power_required"}
    assert not await errors(v2x_mode="home", v2x_setpoint_entity="number.g", charger_power_entity="sensor.p",
                            phase_switch_entity="select.p", phase_option_one="1", phase_option_many="3")
