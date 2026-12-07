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
