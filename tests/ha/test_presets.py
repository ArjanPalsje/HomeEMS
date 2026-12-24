"""Device presets and the battery controls they rely on: a separate discharge setting and a switch as mode."""

from __future__ import annotations

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homeems.adapters.battery import BatteryAdapter
from custom_components.homeems.presets import suggestions


def _device(hass: HomeAssistant, entry: MockConfigEntry, name: str) -> str:
    return dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("x", name)}, name=name).id


def _entity(hass, entry, device_id, platform, uid, key=None, object_id=None):
    return er.async_get(hass).async_get_or_create(
        platform, "vendor", uid, config_entry=entry, device_id=device_id, translation_key=key,
        suggested_object_id=object_id).entity_id


async def test_marstek_preset(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain="marstek_modbus")
    entry.add_to_hass(hass)
    dev = _device(hass, entry, "venus")
    ids = {k: _entity(hass, entry, dev, p, f"e_{k}", k) for p, k in (
        ("sensor", "battery_soc"), ("sensor", "battery_total_energy"), ("number", "set_charge_power"),
        ("number", "set_discharge_power"), ("select", "force_mode"), ("switch", "rs485_control_mode"),
        ("sensor", "battery_power"), ("number", "charging_cutoff_capacity"), ("number", "discharging_cutoff_capacity"))}
    hass.states.async_set(ids["set_charge_power"], "0", {"max": 2500})
    hass.states.async_set(ids["set_discharge_power"], "0", {"max": 2200})
    out = suggestions(hass, "marstek_modbus", dev)
    assert out["setpoint_entity"] == ids["set_charge_power"]
    assert out["discharge_setpoint_entity"] == ids["set_discharge_power"]
    assert out["mode_entity"] == ids["rs485_control_mode"] and out["mode_option"] == "on"
    assert out["direction_entity"] == ids["force_mode"]
    assert out["max_soc_entity"] == ids["charging_cutoff_capacity"]
    assert (out["max_charge_w"], out["max_discharge_w"]) == (2500, 2200)


async def test_controls_on_another_device(hass: HomeAssistant) -> None:
    """Zendure keeps the setpoint on a manager device: found next to the battery the user picked."""
    entry = MockConfigEntry(domain="zendure_ha")
    entry.add_to_hass(hass)
    bat, mgr = _device(hass, entry, "hyper"), _device(hass, entry, "manager")
    soc = _entity(hass, entry, bat, "sensor", "hyper_electric_level", "electric_level")
    sp = _entity(hass, entry, mgr, "number", "mgr_manual_power", "manual_power")
    mode = _entity(hass, entry, mgr, "select", "mgr_operation", "operation")
    out = suggestions(hass, "zendure_ha", bat)
    assert (out["soc_entity"], out["setpoint_entity"], out["mode_entity"]) == (soc, sp, mode)
    assert out["setpoint_invert"] is True and out["mode_option"] == "manual"


async def test_suffix_and_platform(hass: HomeAssistant) -> None:
    """Suffix patterns look at the unique id too, and a platform prefix keeps same-named entities apart."""
    entry = MockConfigEntry(domain="zaptec")
    entry.add_to_hass(hass)
    dev = _device(hass, entry, "go")
    sw = _entity(hass, entry, dev, "switch", "abc_charger_operation_mode")
    st = _entity(hass, entry, dev, "sensor", "abc_charger_operation_mode")
    pw = _entity(hass, entry, dev, "sensor", "abc_total_charge_power")
    en = _entity(hass, entry, dev, "sensor", "abc_total_charge_power_session")
    out = suggestions(hass, "zaptec", dev)
    assert (out["enable_entity"], out["connected_entity"]) == (sw, st)
    assert (out["charger_power_entity"], out["charger_energy_entity"]) == (pw, en)
    assert "connected_charging" in out["connected_states"]


async def test_separate_discharge_setting_and_switch_mode(hass: HomeAssistant) -> None:
    calls: list[tuple[str, dict]] = []

    async def record(call: ServiceCall) -> None:
        calls.append((f"{call.domain}.{call.service}", dict(call.data)))

    for domain, service in (("select", "select_option"), ("number", "set_value"), ("switch", "turn_on")):
        hass.services.async_register(domain, service, record)
    hass.states.async_set("select.force", "charge")
    hass.states.async_set("number.ch", "800", {"max": 2500})
    hass.states.async_set("number.dis", "0", {"max": 2000})
    hass.states.async_set("switch.rs485", "off")
    ad = BatteryAdapter(hass, {
        "control_type": "number_direction", "setpoint_entity": "number.ch", "discharge_setpoint_entity": "number.dis",
        "direction_entity": "select.force", "direction_charge_option": "charge", "direction_discharge_option": "discharge",
        "mode_entity": "switch.rs485", "mode_option": "on", "mode_restore_s": 10,
        "write_min_delta_w": 0, "write_min_interval_s": 0, "max_charge_w": 3000, "max_discharge_w": 3000})
    assert ad.current_setpoint() == 800
    r = ad.reading()
    assert (r.max_charge_w, r.max_discharge_w) == (2500, 2000)
    assert await ad.async_set(-1500)
    assert calls == [("number.set_value", {"entity_id": "number.ch", "value": 0}),
                     ("select.select_option", {"entity_id": "select.force", "option": "discharge"}),
                     ("number.set_value", {"entity_id": "number.dis", "value": 1500})]
    hass.states.async_set("select.force", "discharge")
    hass.states.async_set("number.dis", "1500", {"max": 2000})
    assert ad.current_setpoint() == -1500
    # stopping while discharging: the discharge number goes to 0 too, not only the charge one
    calls.clear()
    assert await ad.async_set(0, force=True)
    assert ("number.set_value", {"entity_id": "number.dis", "value": 0}) in calls
    assert ("number.set_value", {"entity_id": "number.ch", "value": 0}) in calls
    # a number in kW: written in kW, its max read in kW
    hass.states.async_set("number.ch", "0.8", {"max": 2.5, "unit_of_measurement": "kW"})
    hass.states.async_set("select.force", "charge")
    assert ad.reading().max_charge_w == 2500
    calls.clear()
    assert await ad.async_set(1200, force=True)
    assert calls[-1] == ("number.set_value", {"entity_id": "number.ch", "value": 1.2})
    hass.states.async_set("number.ch", "800", {"max": 2500})
    hass.states.async_set("select.force", "standby")
    assert ad.current_setpoint() == 0
    # the mode is a switch: turned on again when it stays off
    calls.clear()
    assert await ad.async_watchdog(1000) is None
    assert await ad.async_watchdog(1020)
    assert calls == [("switch.turn_on", {"entity_id": "switch.rs485"})]


async def test_charger_without_on_off_goes_to_its_minimum_current(hass: HomeAssistant) -> None:
    """A current setting that takes no 0 A and no on/off entity: 'pause' writes its minimum instead of nothing."""
    from custom_components.homeems.adapters.charger import ChargerAdapter

    calls: list[dict] = []

    async def record(call: ServiceCall) -> None:
        calls.append(dict(call.data))

    hass.services.async_register("number", "set_value", record)
    hass.states.async_set("number.amps", "16", {"min": 6, "max": 16})
    ad = ChargerAdapter(hass, {"current_entity": "number.amps", "current_write_interval_s": 0})
    assert await ad.async_apply(16, force=True)
    assert await ad.async_apply(0, force=True)
    assert calls[-1] == {"entity_id": "number.amps", "value": 6.0}
    calls.clear()
    hass.states.async_set("number.amps", "6", {"min": 6, "max": 16})  # the charger shows what it was given
    assert await ad.async_apply(0, force=True)
    assert calls == []  # already as low as it goes
    hass.states.async_set("number.amps", "16", {"min": 0, "max": 16})
    ad2 = ChargerAdapter(hass, {"current_entity": "number.amps", "current_write_interval_s": 0})
    assert await ad2.async_apply(0, force=True)
    assert calls[-1] == {"entity_id": "number.amps", "value": 0.0}


def test_power_units_are_read_whatever_their_case(hass: HomeAssistant) -> None:
    from custom_components.homeems.adapters import read

    hass.states.async_set("sensor.p", "1.5", {"unit_of_measurement": "KW"})
    hass.states.async_set("sensor.q", "2", {"unit_of_measurement": "mW"})
    assert read(hass, "sensor.p", "power") == 1500.0 and read(hass, "sensor.q", "power") == 0.002


async def test_solar_inverter_presets(hass: HomeAssistant) -> None:
    """GoodWe keeps the serial at the end of its ids, Enphase uses the translation key, APsystems has a limit."""
    entry = MockConfigEntry(domain="goodwe")
    entry.add_to_hass(hass)
    dev = _device(hass, entry, "inverter")
    _entity(hass, entry, dev, "sensor", "goodwe-pbattery1-123", object_id="battery_power")
    ppv = _entity(hass, entry, dev, "sensor", "goodwe-ppv-123", object_id="pv_power")
    assert suggestions(hass, "goodwe", dev, "solar") == {"solar_power_entity": ppv}
    assert suggestions(hass, "goodwe", dev) == {}  # not the battery maps

    envoy = MockConfigEntry(domain="enphase_envoy")
    envoy.add_to_hass(hass)
    dev = _device(hass, envoy, "envoy")
    _entity(hass, envoy, dev, "sensor", "999_consumption", "current_power_consumption")
    prod = _entity(hass, envoy, dev, "sensor", "999_production", "current_power_production")
    assert suggestions(hass, "enphase_envoy", dev, "solar")["solar_power_entity"] == prod

    aps = MockConfigEntry(domain="apsystems")
    aps.add_to_hass(hass)
    dev = _device(hass, aps, "ez1")
    power = _entity(hass, aps, dev, "sensor", "E07_total_power", "total_power")
    limit = _entity(hass, aps, dev, "number", "E07_output_limit", "max_output")
    assert suggestions(hass, "apsystems", dev, "solar") == {"solar_power_entity": power, "pv_limit_entity": limit}


async def test_ocpp_preset(hass: HomeAssistant) -> None:
    """lbbrhzn/ocpp: ids built with dots, no translation keys; found by them also after a rename. A measurand that this
    charger never reports is left out."""
    entry = MockConfigEntry(domain="ocpp")
    entry.add_to_hass(hass)
    dev = _device(hass, entry, "cp")
    ids = {k: _entity(hass, entry, dev, p, uid, object_id=f"renamed_{i}") for i, (k, p, uid) in enumerate((
        ("max", "number", "number.ocpp.cp1.maximum_current"),
        ("on", "switch", "switch.ocpp.cp1.charge_control"),
        ("status", "sensor", "ocpp.cp1.status.sensor"),
        ("connector", "sensor", "ocpp.cp1.status_connector.sensor"),
        ("power", "sensor", "ocpp.cp1.power_active_import.sensor"),
        ("export", "sensor", "ocpp.cp1.power_active_export.sensor"),
        ("register", "sensor", "ocpp.cp1.energy_active_import_register.sensor"),
        ("session", "sensor", "ocpp.cp1.energy_session.sensor"),
        ("soc", "sensor", "ocpp.cp1.soc.sensor")))}
    for k in ("connector", "power", "session"):
        hass.states.async_set(ids[k], "1")
    for k in ("export", "register", "soc"):
        hass.states.async_set(ids[k], "unknown")
    out = suggestions(hass, "ocpp", dev)
    assert (out["current_entity"], out["enable_entity"], out["connected_entity"]) == (ids["max"], ids["on"], ids["connector"])
    assert out["charger_power_entity"] == ids["power"] and out["charger_energy_entity"] == ids["session"]
    assert out["pause_by_current"] is True and "Charging" in out["connected_states"]
    assert "ev_soc_entity" not in out and "v2x_power_entity" not in out
    hass.states.async_set(ids["soc"], "55")
    assert suggestions(hass, "ocpp", dev)["ev_soc_entity"] == ids["soc"]


async def test_ocpp_connector_with_its_own_limit(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain="ocpp")
    entry.add_to_hass(hass)
    dev = _device(hass, entry, "cp-c2")
    station = _entity(hass, entry, dev, "number", "number.ocpp.cp1.conn2.maximum_current")
    own = _entity(hass, entry, dev, "number", "number.ocpp.cp1.conn2.session_current_limit")
    hass.states.async_set(own, "16", {"profile_purpose": "TxProfile"})
    assert suggestions(hass, "ocpp", dev)["current_entity"] == station
    hass.states.async_set(own, "16", {"profile_purpose": "TxDefaultProfile"})
    assert suggestions(hass, "ocpp", dev)["current_entity"] == own
