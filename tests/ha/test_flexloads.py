"""Heating on a thermostat and a pump on a switch: entities, plan and control."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry, async_fire_time_changed, async_mock_service,
)

from custom_components.homeems.const import DOMAIN
from custom_components.homeems.websocket import plan_payload

from test_init import OPTIONS, _entity, _prices

HEATING = {
    "kind": "heating", "name": "Living room", "flex_control": "thermostat", "control_entity": "climate.living",
    "comfort_temperature": 20.0, "min_temperature": 18.0, "max_temperature": 22.0, "rated_power_w": 1500,
    "use_solar_surplus": False, "setpoint_interval_min": 1,
}
PUMP = {
    "kind": "switched", "name": "Pool pump", "control_entity": "switch.pool", "rated_power_w": 600,
    "daily_hours": 2, "ready_by_time": "23:00:00", "use_solar_surplus": False, "min_on_min": 0, "min_off_min": 0,
}


def _states(hass: HomeAssistant, now) -> None:
    hass.states.async_set("sensor.grid_power", "500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.prices", "0.35", {"prices": _prices(now)})
    hass.states.async_set("climate.living", "heat", {"temperature": 20.0, "current_temperature": 19.6,
                                                     "hvac_action": "idle"})
    if hass.states.get("switch.pool") is None:
        hass.states.async_set("switch.pool", "off")


async def test_flexible_loads(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    from homeassistant.util import dt as dt_util

    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type="appliance", title="Living room", data=HEATING, unique_id=None),
        ConfigSubentryData(subentry_type="appliance", title="Pool pump", data=PUMP, unique_id=None),
    ])
    entry.add_to_hass(hass)
    # 01:30 local (US/Pacific): the cheap hours (01-05) have started
    freezer.move_to("2026-12-07 09:30:00+00:00")
    _states(hass, dt_util.now())
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    temps = async_mock_service(hass, "climate", "set_temperature")
    ons = async_mock_service(hass, "homeassistant", "turn_on")

    rt = entry.runtime_data
    assert set(rt.loads) and not rt.appliances
    for _ in range(3):
        freezer.tick(timedelta(seconds=1))
        _states(hass, dt_util.now())
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    heat = next(fl for fl in rt.loads.values() if fl.kind == "heating")
    pump = next(fl for fl in rt.loads.values() if fl.kind == "switched")

    # plan: cheap hour now -> heating boost (comfort + 1), pump planned on now
    assert heat.level == "boost" and heat.target == 21.0
    assert pump.level == "on" and pump.planned_s == 2 * 3600
    assert not temps and not ons  # shadow mode: nothing written

    # entities
    assert hass.states.get(_entity(hass, "load_status", "Living room")).state == "boost"
    assert float(hass.states.get(_entity(hass, "load_target_temperature", "Living room")).state) == 21.0
    assert _entity(hass, "load_comfort_temperature", "Living room")
    assert _entity(hass, "load_daily_hours", "Pool pump")
    assert hass.states.get(_entity(hass, "load_control", "Pool pump")).state == "on"

    # switch control on: the thermostat gets the boost setpoint, the pump is switched on
    await rt.async_set_active(True)
    freezer.tick(timedelta(seconds=1))
    _states(hass, dt_util.now())
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert temps and temps[-1].data == {"entity_id": "climate.living", "temperature": 21.0}
    assert ons and ons[-1].data["entity_id"] == "switch.pool"

    # a new comfort temperature from the dashboard is used right away
    await rt.async_update_load(heat.subentry_id, comfort=20.5)
    freezer.tick(timedelta(seconds=1))
    _states(hass, dt_util.now())
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert temps[-1].data["temperature"] == 21.5

    payload = plan_payload(rt)
    loads = {x["name"]: x for x in payload["loads"]}
    assert loads["Living room"]["level"] == "boost" and loads["Pool pump"]["daily"] is True
    assert any("lv" in s for s in payload["slots"])

    # self-tuning: on by default, visible, can be switched off and reset; learned power is used for planning
    assert hass.states.get(_entity(hass, "self_tuning")).state == "on"
    assert hass.states.get(_entity(hass, "self_tuning_status")).state == "learning"
    assert payload["tuning"]["state"] == "learning" and payload["entities"]["hub"]["self_tuning"]
    pump.power.value, pump.power.seconds = 550.0, 4000.0
    assert rt.load_power(pump) == 550.0
    assert rt.tuning_info()["state"] == "tuned"
    await hass.services.async_call("switch", "turn_off", {"entity_id": _entity(hass, "self_tuning")}, blocking=True)
    assert rt.self_tuning is False and rt.load_power(pump) == 600.0
    assert rt._data()["tuning"]["loads"][pump.subentry_id]["value"] == 550.0
    await hass.services.async_call("button", "press", {"entity_id": _entity(hass, "reset_tuning")}, blocking=True)
    assert pump.power.value is None
    await hass.config_entries.async_unload(entry.entry_id)


async def test_two_loads_start_only_within_the_connection(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Point 26: two switched loads want to start at once (cheap hour); 24 A, 4 kW in use already: room for one
    1200 W load only. The second waits (its reason says why); a load just switched on counts until it shows."""
    from homeassistant.util import dt as dt_util

    pumps = [{**PUMP, "name": n, "control_entity": f"switch.{n}", "rated_power_w": 1200} for n in ("p1", "p2")]
    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type="appliance", title=p["name"], data=p, unique_id=None) for p in pumps])
    entry.add_to_hass(hass)
    freezer.move_to("2026-12-07 09:30:00+00:00")

    def states() -> None:
        hass.states.async_set("sensor.grid_power", "4000", {"unit_of_measurement": "W"})
        hass.states.async_set("sensor.prices", "0.35", {"prices": _prices(dt_util.now())})
        for p in pumps:
            if hass.states.get(p["control_entity"]) is None:
                hass.states.async_set(p["control_entity"], "off")

    states()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    rt = entry.runtime_data
    await rt.async_set_active(True)
    for _ in range(3):
        freezer.tick(timedelta(seconds=1))
        states()
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    started = {c.data["entity_id"] if isinstance(c.data["entity_id"], str) else c.data["entity_id"][0] for c in ons}
    assert len(started) == 1
    assert sorted(fl.reason for fl in rt.loads.values() if fl.reason == "no_room") == ["no_room"]


async def test_climate_modes_steps_and_stale_temperatures(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """TODO P1-4: a cooling air conditioner that can also heat is switched on in "cool", never "heat"; a mode it has
    not got is refused (no fallback); a switched device with both modes keeps its own (turn_on). The setpoint stays
    within the set maximum after the device's step (51.5 °C on 1 °C steps from 30: 51). A temperature sensor that is
    unavailable or silent for hours is unknown."""
    import pytest
    from custom_components.homeems.adapters.flexload import FlexLoadAdapter, HvacModeUnsupported, snap_to_step

    calls = async_mock_service(hass, "climate", "set_hvac_mode")
    turn_on = async_mock_service(hass, "homeassistant", "turn_on")
    hass.states.async_set("climate.ac", "off", {"hvac_modes": ["off", "heat", "cool", "dry"]})
    cool = FlexLoadAdapter(hass, {"control_entity": "climate.ac", "flex_control": "switch", "kind": "cooling"})
    await cool.async_switch(True)
    assert calls[-1].data["hvac_mode"] == "cool"
    heat = FlexLoadAdapter(hass, {"control_entity": "climate.ac", "flex_control": "switch", "kind": "heating"})
    await heat.async_switch(True)
    assert calls[-1].data["hvac_mode"] == "heat"
    fan = FlexLoadAdapter(hass, {"control_entity": "climate.ac", "flex_control": "switch", "kind": "switched",
                                 "hvac_on_mode": "fan_only"})
    n = len(calls)
    with pytest.raises(HvacModeUnsupported):
        await fan.async_switch(True)
    assert len(calls) == n  # nothing sent
    both = FlexLoadAdapter(hass, {"control_entity": "climate.ac", "flex_control": "switch", "kind": "switched"})
    await both.async_switch(True)
    assert len(calls) == n and len(turn_on) == 1  # its own last mode
    await cool.async_switch(False)
    assert calls[-1].data["hvac_mode"] == "off"
    hass.states.async_set("climate.heater", "off", {"hvac_modes": ["off", "heat"]})
    one = FlexLoadAdapter(hass, {"control_entity": "climate.heater", "flex_control": "switch", "kind": "switched"})
    await one.async_switch(True)
    assert calls[-1].data["hvac_mode"] == "heat"
    # steps and bounds
    assert snap_to_step(52.0, 1.0, 30.0, None, 51.5) == 51.0
    assert snap_to_step(51.6, 1.0, 30.0, 30.0, 51.5) == 51.0
    assert snap_to_step(20.3, 0.5, 7.0, 21.0, None) == 21.0
    hass.states.async_set("water_heater.boiler", "eco", {"min_temp": 30, "max_temp": 70, "target_temp_step": 1,
                                                          "temperature": 50})
    boiler = FlexLoadAdapter(hass, {"control_entity": "water_heater.boiler", "flex_control": "thermostat",
                                    "kind": "hot_water"})
    assert boiler.setpoint_for(55.0, None, 51.5) == 51.0
    # temperatures: unavailable and stale are unknown
    t = FlexLoadAdapter(hass, {"control_entity": "climate.ac", "temperature_entity": "sensor.t", "flex_control": "switch"})
    hass.states.async_set("sensor.t", "21.5")
    assert t.temperature() == 21.5
    freezer.tick(timedelta(hours=4))
    assert t.temperature() is None  # silent for 4 h
    hass.states.async_set("sensor.t", "unavailable")
    assert t.temperature() is None
