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


@pytest.mark.parametrize("attrs", [{"min": 6, "max": 32, "step": 4}, {"min": 1380, "max": 7380, "step": 1000, "unit_of_measurement": "W"}])
async def test_a_current_setting_with_coarse_steps_is_written_once(hass: HomeAssistant, attrs: dict) -> None:
    """13 A becomes the step below it: what the charger then shows is what was sent, not another current."""
    writes: list[float] = []

    async def write(call) -> None:
        writes.append(call.data["value"])
        hass.states.async_set("number.ch", str(call.data["value"]), attrs)

    hass.states.async_set("number.ch", str(attrs["min"]), attrs)
    hass.services.async_register("number", "set_value", write)
    ad = ChargerAdapter(hass, {"current_entity": "number.ch"})
    ad.watts_per_amp = 230.0
    for _ in range(20):
        assert await ad.async_apply(13, force=True)
    assert len(writes) == 1
    hass.states.async_set("number.ch", str(attrs["max"]), attrs)  # changed in its app: sent again
    assert await ad.async_apply(13, force=True) and len(writes) == 2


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


async def test_a_pause_the_charger_shows_but_does_not_take_is_sent_again(hass: HomeAssistant, monkeypatch) -> None:
    """go-e: plugged in again with a tag, the charger let go of the pause ("charging because of fallback") while
    its force state still showed "off". The car charging shows the pause was not taken: it is sent again."""
    import custom_components.homeems.adapters.charger as mod

    clock = [1000.0]
    monkeypatch.setattr(mod.time, "monotonic", lambda: clock[0])
    calls = _record(hass, "select.select_option", "number.set_value")
    hass.states.async_set("number.amp", "6", {"min": 6, "max": 16})
    hass.states.async_set("select.frc", "0")
    hass.states.async_set("sensor.power", "0")
    ad = ChargerAdapter(hass, {"current_entity": "number.amp", "enable_entity": "select.frc", "enable_on_option": "0",
                               "enable_off_option": "1", "charger_power_entity": "sensor.power"})
    assert await ad.async_apply(0, force=True)
    assert calls == [("select.select_option", {"entity_id": "select.frc", "option": "1"})]
    hass.states.async_set("select.frc", "1")
    # shown and not charging: nothing more to send
    clock[0] += 60
    await ad.async_apply(0, force=True)
    assert len(calls) == 1
    # the car charges anyway: not at once (a car takes a moment to stop) ...
    hass.states.async_set("sensor.power", "1340")
    await ad.async_apply(0, force=True)
    assert len(calls) == 2  # 60 s since the pause was sent: again
    clock[0] += 10
    await ad.async_apply(0, force=True)
    assert len(calls) == 2  # ... and then at most every 30 s
    clock[0] += 30
    await ad.async_apply(0, force=True)
    assert len(calls) == 3 and calls[-1] == ("select.select_option", {"entity_id": "select.frc", "option": "1"})
    # stopped: quiet again
    hass.states.async_set("sensor.power", "0")
    clock[0] += 60
    await ad.async_apply(0, force=True)
    assert len(calls) == 3
    assert not ad.pause_ignored


async def test_a_resume_the_charger_does_not_take_is_sent_again_a_few_times(hass: HomeAssistant, monkeypatch) -> None:
    """The other way round: the resume shown, the charger still holding its pause. Sent again a few times, then
    left (a full car, or one waiting for its own timer, does not charge either)."""
    import custom_components.homeems.adapters.charger as mod

    clock = [1000.0]
    monkeypatch.setattr(mod.time, "monotonic", lambda: clock[0])
    calls = _record(hass, "select.select_option", "number.set_value")
    hass.states.async_set("number.amp", "6", {"min": 6, "max": 16})
    hass.states.async_set("select.frc", "1")
    hass.states.async_set("sensor.power", "0")
    ad = ChargerAdapter(hass, {"current_entity": "number.amp", "enable_entity": "select.frc", "enable_on_option": "0",
                               "enable_off_option": "1", "charger_power_entity": "sensor.power"})
    await ad.async_apply(6, force=True)
    hass.states.async_set("select.frc", "0")
    on = lambda: [c for c in calls if c == ("select.select_option", {"entity_id": "select.frc", "option": "0"})]
    assert len(on()) == 1
    for _ in range(6):
        clock[0] += 31
        await ad.async_apply(6, force=True)
    assert len(on()) == 1 + mod.RESUME_RETRIES


async def test_a_charger_without_on_off_goes_back_to_its_lowest_current(hass: HomeAssistant) -> None:
    """No on/off entity: 'pause' is its lowest current. Gone back to another current (its app): written again."""
    calls = _record(hass, "number.set_value")
    hass.states.async_set("number.amp", "6", {"min": 6, "max": 16})
    ad = ChargerAdapter(hass, {"current_entity": "number.amp"})
    await ad.async_apply(0, force=True)
    assert calls == [("number.set_value", {"entity_id": "number.amp", "value": 6})]
    await ad.async_apply(0, force=True)
    assert len(calls) == 1
    hass.states.async_set("number.amp", "16", {"min": 6, "max": 16})
    await ad.async_apply(0, force=True)
    assert len(calls) == 2 and calls[-1][1]["value"] == 6


async def test_a_pause_the_charger_let_go_of_is_sent_again_before_a_car_comes(hass: HomeAssistant, monkeypatch) -> None:
    """go-e: an hour after the car left it goes back from "off" to "neutral". A car plugged in then starts by itself, is
    stopped seconds later and loses its card. So the pause is sent again at once, not when the car already charges."""
    import custom_components.homeems.adapters.charger as mod

    clock = [1000.0]
    monkeypatch.setattr(mod.time, "monotonic", lambda: clock[0])
    calls = _record(hass, "select.select_option", "number.set_value")
    opts = {"options": ["0", "1", "2"]}
    hass.states.async_set("number.amp", "6", {"min": 6, "max": 16})
    hass.states.async_set("select.frc", "2", opts)
    hass.states.async_set("sensor.power", "0")
    ad = ChargerAdapter(hass, {"current_entity": "number.amp", "enable_entity": "select.frc", "enable_on_option": "2",
                               "enable_off_option": "1", "charger_power_entity": "sensor.power"})
    pause = ("select.select_option", {"entity_id": "select.frc", "option": "1"})
    await ad.async_apply(0, force=True)
    hass.states.async_set("select.frc", "1", opts)
    clock[0] += 3600
    await ad.async_apply(0, force=True)
    assert calls == [pause]
    hass.states.async_set("select.frc", "0", opts)  # neutral
    await ad.async_apply(0, force=True)
    assert calls == [pause, pause]
    # it does not take it: again, ever less often
    for _ in range(600):
        clock[0] += 1
        await ad.async_apply(0, force=True)
    assert 3 <= len(calls) <= 8
    hass.states.async_set("select.frc", "unavailable", opts)
    n = len(calls)
    clock[0] += 900
    await ad.async_apply(0, force=True)
    assert len(calls) == n  # says nothing: nothing sent
