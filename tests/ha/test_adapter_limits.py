"""The adapters write what the device takes: its own limits, units and kinds of entities, and they go on after a
refusal or a call that hangs."""

from __future__ import annotations

import asyncio

import pytest
from homeassistant.core import HomeAssistant, ServiceCall

from custom_components.homeems.adapters import call_service
from custom_components.homeems.adapters.battery import BatteryAdapter
from custom_components.homeems.adapters.charger import ChargerAdapter
from custom_components.homeems.adapters.flexload import FlexLoadAdapter


def _record(hass: HomeAssistant, *services: str) -> list[tuple[str, dict]]:
    calls: list[tuple[str, dict]] = []

    async def record(call: ServiceCall) -> None:
        calls.append((f"{call.domain}.{call.service}", dict(call.data)))

    for s in services:
        domain, service = s.split(".")
        hass.services.async_register(domain, service, record)
    return calls


async def test_signed_number_discharge_limit_comes_from_its_minimum(hass: HomeAssistant) -> None:
    """One signed number from -800 to +2400 W: charging up to 2400, discharging up to 800 (not 2400)."""
    hass.states.async_set("number.bat", "0", {"min": -800, "max": 2400})
    ad = BatteryAdapter(hass, {"control_type": "signed_number", "setpoint_entity": "number.bat",
                               "max_charge_w": 5000, "max_discharge_w": 5000})
    r = ad.reading()
    assert r.max_charge_w == 2400 and r.max_discharge_w == 800
    # inverted (+ is discharging): the other way round
    ad = BatteryAdapter(hass, {"control_type": "signed_number", "setpoint_entity": "number.bat", "setpoint_invert": True,
                               "max_charge_w": 5000, "max_discharge_w": 5000})
    r = ad.reading()
    assert r.max_charge_w == 800 and r.max_discharge_w == 2400


async def test_battery_setpoint_within_the_number_range(hass: HomeAssistant) -> None:
    calls = _record(hass, "number.set_value")
    hass.states.async_set("number.bat", "0", {"min": -2000, "max": 2000})
    ad = BatteryAdapter(hass, {"control_type": "signed_number", "setpoint_entity": "number.bat"})
    assert await ad.async_set(3000, force=True)
    assert calls[-1][1]["value"] == 2000
    assert await ad.async_set(-3500, force=True)
    assert calls[-1][1]["value"] == -2000


async def test_direction_on_an_input_select(hass: HomeAssistant) -> None:
    calls = _record(hass, "input_number.set_value", "input_select.select_option")
    hass.states.async_set("input_number.bat", "0", {"min": 0, "max": 3000})
    hass.states.async_set("input_select.bat_dir", "charge", {"options": ["charge", "discharge"]})
    ad = BatteryAdapter(hass, {"control_type": "number_direction", "setpoint_entity": "input_number.bat",
                               "direction_entity": "input_select.bat_dir", "direction_charge_option": "charge",
                               "direction_discharge_option": "discharge"})
    assert await ad.async_set(-1500, force=True)
    assert ("input_select.select_option", {"entity_id": "input_select.bat_dir", "option": "discharge"}) in calls
    assert ("input_number.set_value", {"entity_id": "input_number.bat", "value": 1500}) in calls


async def test_a_refused_write_does_not_stop_the_battery(hass: HomeAssistant) -> None:
    async def refuse(call: ServiceCall) -> None:
        raise ValueError("out of range")

    hass.services.async_register("number", "set_value", refuse)
    hass.states.async_set("number.bat", "0")
    ad = BatteryAdapter(hass, {"control_type": "signed_number", "setpoint_entity": "number.bat"})
    res = await ad.async_set(500, force=True)
    assert not res and res.status == "failed"
    assert ad.last_error and "out of range" in ad.last_error


async def test_charger_current_in_milliampere(hass: HomeAssistant) -> None:
    calls = _record(hass, "number.set_value")
    hass.states.async_set("number.ch", "16000", {"unit_of_measurement": "mA", "min": 6000, "max": 32000})
    ad = ChargerAdapter(hass, {"current_entity": "number.ch"})
    assert await ad.async_apply(10, force=True)
    assert calls[-1][1]["value"] == 10000
    # paused without an on/off entity: its lowest setting, in A
    assert ad._lowest_current() == 6.0


async def test_charger_sends_again_after_it_went_back(hass: HomeAssistant) -> None:
    """The charger rebooted to 16 A while HomeEMS wants 8 A: sent again, also with the same wanted current."""
    calls = _record(hass, "number.set_value", "homeassistant.turn_on", "homeassistant.turn_off")
    hass.states.async_set("number.ch", "8", {"min": 0, "max": 32})
    hass.states.async_set("switch.ch", "on")
    ad = ChargerAdapter(hass, {"current_entity": "number.ch", "enable_entity": "switch.ch"})
    assert await ad.async_apply(8, force=True)
    n = len([c for c in calls if c[0] == "number.set_value"])
    assert await ad.async_apply(8, force=True)
    assert len([c for c in calls if c[0] == "number.set_value"]) == n  # nothing changed: not again
    hass.states.async_set("number.ch", "16", {"min": 0, "max": 32})
    hass.states.async_set("switch.ch", "off")  # and switched off in its app
    assert await ad.async_apply(8, force=True)
    assert calls[-2:] == [("number.set_value", {"entity_id": "number.ch", "value": 8}),
                          ("homeassistant.turn_on", {"entity_id": "switch.ch"})]


async def test_thermostat_setpoint_within_its_range_and_step(hass: HomeAssistant) -> None:
    calls = _record(hass, "climate.set_temperature")
    hass.states.async_set("climate.room", "heat", {"min_temp": 7, "max_temp": 25, "target_temp_step": 0.5,
                                                   "temperature": 20})
    ad = FlexLoadAdapter(hass, {"control_entity": "climate.room"})
    await ad.async_set_temperature(27.3)
    assert calls[-1][1]["temperature"] == 25
    await ad.async_set_temperature(20.3)
    assert calls[-1][1]["temperature"] == 20.5


async def test_a_hanging_device_call_ends(hass: HomeAssistant) -> None:
    """A cloud integration that does not answer must not hold up the control loop."""
    async def hang(call: ServiceCall) -> None:
        await asyncio.sleep(60)

    hass.services.async_register("number", "set_value", hang)
    with pytest.raises(TimeoutError):
        await call_service(hass, "number", "set_value", {"entity_id": "number.x", "value": 1}, timeout=0.05)


async def test_car_connected_from_a_car_state_text(hass: HomeAssistant) -> None:
    """A car state sensor (go-e "Charging") without connected states set: plugged in unless it says otherwise;
    charging power always means a car is there."""
    ad = ChargerAdapter(hass, {"connected_entity": "sensor.car", "charger_power_entity": "sensor.ch_power"})
    hass.states.async_set("sensor.ch_power", "0", {"unit_of_measurement": "W"})
    for state, plugged in (("Charging", True), ("Wait for car", True), ("Complete", True), ("Idle", False),
                           ("disconnected", False), ("Not connected", False)):
        hass.states.async_set("sensor.car", state)
        assert ad.connected() is plugged, state
    hass.states.async_set("sensor.car", "Idle")
    hass.states.async_set("sensor.ch_power", "3300", {"unit_of_measurement": "W"})
    assert ad.connected()
    # an on/off sensor, and configured states, as before
    hass.states.async_set("sensor.ch_power", "0", {"unit_of_measurement": "W"})
    ad = ChargerAdapter(hass, {"connected_entity": "binary_sensor.plug", "charger_power_entity": "sensor.ch_power"})
    hass.states.async_set("binary_sensor.plug", "off")
    assert not ad.connected()
    hass.states.async_set("binary_sensor.plug", "on")
    assert ad.connected()
    ad = ChargerAdapter(hass, {"connected_entity": "sensor.car", "connected_states": ["Charging"]})
    hass.states.async_set("sensor.car", "Complete")
    assert not ad.connected()
