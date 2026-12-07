"""Setting up HomeEMS with a battery, an EV charger and an appliance."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest

from homeassistant.config_entries import ConfigEntryState, ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry, async_fire_time_changed, async_mock_service,
)

from custom_components.homeems.const import DOMAIN

OPTIONS = {
    "phases": 1, "fuse_a": 25, "voltage": 230, "safety_margin_a": 1,
    "grid_power_entity": "sensor.grid_power", "grid_power_invert": False,
    "tariff_type": "dynamic", "price_entities": ["sensor.prices"], "price_all_in": True,
    "export_mode": "import", "net_metering": False,
    "house_source": "derived", "fallback_w": 400,
}
BATTERY = {
    "preset": "generic", "name": "Battery", "soc_entity": "sensor.bat_soc", "capacity_kwh": 5.0,
    "battery_power_entity": "sensor.bat_power", "control_type": "signed_number",
    "setpoint_entity": "number.bat_setpoint", "max_charge_w": 2000, "max_discharge_w": 2000,
}
CHARGER = {
    "preset": "generic", "name": "Driveway", "current_entity": "number.charger_current",
    "charger_power_entity": "sensor.charger_power", "charger_energy_entity": "sensor.charger_energy",
    "charger_phases": 1, "charger_phase": 1, "ev_capacity_kwh": 50,
}
APPLIANCE = {
    "preset": "generic", "name": "Dishwasher", "actuator": "button", "start_entity": "button.dw_start",
    "duration_min": 120, "energy_kwh": 1.2,
}


def _prices(now) -> list[dict]:
    start = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    out = []
    for h in range(36):
        s = start + timedelta(hours=h)
        price = 0.10 if 1 <= s.hour < 5 else 0.35
        out.append({"from": s.isoformat(), "till": (s + timedelta(hours=1)).isoformat(), "total_price_eur_kwh": price})
    return out


def _set_states(hass: HomeAssistant, grid_w: float = 500) -> None:
    now = dt_util.now()
    hass.states.async_set("sensor.grid_power", str(grid_w), {"unit_of_measurement": "W", "device_class": "power"})
    hass.states.async_set("sensor.prices", "0.35", {"unit_of_measurement": "EUR/kWh", "prices": _prices(now)})
    hass.states.async_set("sensor.bat_soc", "50", {"unit_of_measurement": "%"})
    hass.states.async_set("sensor.bat_power", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("number.bat_setpoint", "0", {"min": -2000, "max": 2000})
    hass.states.async_set("number.charger_current", "0", {"min": 0, "max": 16})
    hass.states.async_set("sensor.charger_power", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.charger_energy", "1000", {"unit_of_measurement": "kWh"})
    hass.states.async_set("button.dw_start", "unknown")


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    e = MockConfigEntry(
        domain=DOMAIN, title="HomeEMS", options=OPTIONS,
        subentries_data=[
            ConfigSubentryData(subentry_type="battery", title="Battery", data=BATTERY, unique_id=None),
            ConfigSubentryData(subentry_type="ev_charger", title="Driveway", data=CHARGER, unique_id=None),
            ConfigSubentryData(subentry_type="appliance", title="Dishwasher", data=APPLIANCE, unique_id=None),
        ],
    )
    e.add_to_hass(hass)
    return e


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    _set_states(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    # let a few control ticks and the first plan run
    for _ in range(3):
        freezer.tick(timedelta(seconds=1))
        _set_states(hass)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()


def _entity(hass: HomeAssistant, key: str, subentry_title: str | None = None) -> str:
    reg = er.async_get(hass)
    for ent in reg.entities.values():
        if ent.platform == DOMAIN and ent.translation_key == key:
            if subentry_title is None:
                return ent.entity_id
            dev = dr.async_get(hass).async_get(ent.device_id)
            if dev and dev.name == subentry_title:
                return ent.entity_id
    raise AssertionError(f"no entity {key}")


async def test_setup_shadow_mode(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    await _setup(hass, entry, freezer)
    # mock after setup: loading HomeEMS's own number/button platforms registers the real services
    writes = async_mock_service(hass, "number", "set_value")
    presses = async_mock_service(hass, "button", "press")
    for _ in range(3):
        freezer.tick(timedelta(seconds=1))
        _set_states(hass, grid_w=800)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    # main device plus one device per subentry
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert {d.name for d in devices} >= {"HomeEMS", "Battery", "Driveway", "Dishwasher"}

    assert hass.states.get(_entity(hass, "status")).state == "shadow"
    assert hass.states.get(_entity(hass, "control_active")).state == "off"
    assert float(hass.states.get(_entity(hass, "import_price")).state) == pytest.approx(0.35)
    assert entry.runtime_data.grid_w == pytest.approx(800)  # grid_power sensor is disabled by default
    assert hass.states.get(_entity(hass, "plan_valid")).state == "on"
    setpoint = hass.states.get(_entity(hass, "ev_current_setpoint"))
    assert setpoint.attributes["energy_entity"] == "sensor.charger_energy"

    # shadow mode: nothing is written to devices
    assert writes == [] and presses == []


async def test_control_active_writes_battery(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    await _setup(hass, entry, freezer)
    writes = async_mock_service(hass, "number", "set_value")
    battery_mode = _entity(hass, "battery_mode")
    await hass.services.async_call("select", "select_option", {"entity_id": battery_mode, "option": "zero_grid"}, blocking=True)
    await hass.services.async_call("switch", "turn_on", {"entity_id": _entity(hass, "control_active")}, blocking=True)
    for _ in range(5):
        freezer.tick(timedelta(seconds=1))
        _set_states(hass, grid_w=800)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert hass.states.get(_entity(hass, "status")).state == "active"
    battery_writes = [c for c in writes if c.data["entity_id"] == "number.bat_setpoint"]
    assert battery_writes, "zero-on-the-meter should discharge against 800 W import"
    assert float(battery_writes[-1].data["value"]) < 0


async def test_stale_grid_measurement(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    await _setup(hass, entry, freezer)
    freezer.tick(timedelta(seconds=120))  # no new meter readings
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(_entity(hass, "status")).state == "no_grid_measurement"
    assert hass.states.get(_entity(hass, "grid_measurement_ok")).state == "off"


async def test_services(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    await _setup(hass, entry, freezer)
    devs = {d.name: d.id for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)}

    await hass.services.async_call(DOMAIN, "set_ev_soc", {"device_id": devs["Driveway"], "soc": 40}, blocking=True)
    await hass.async_block_till_done()
    assert float(hass.states.get(_entity(hass, "ev_soc")).state) == 40

    await hass.services.async_call(DOMAIN, "set_ev_target", {"device_id": devs["Driveway"], "target_soc": 70, "mode": "smart"}, blocking=True)
    await hass.async_block_till_done()
    assert float(hass.states.get(_entity(hass, "ev_target_soc")).state) == 70

    resp = await hass.services.async_call(DOMAIN, "schedule_appliance", {"device_id": devs["Dishwasher"]},
                                          blocking=True, return_response=True)
    assert resp["status"] == "waiting"
    await hass.async_block_till_done()
    assert hass.states.get(_entity(hass, "appliance_status")).state == "waiting"
    planned = hass.states.get(_entity(hass, "appliance_planned_start")).state
    start = dt_util.parse_datetime(planned)
    assert start is not None and 1 <= dt_util.as_local(start).hour < 5, "should pick the cheap night hours"

    await hass.services.async_call(DOMAIN, "cancel_appliance", {"device_id": devs["Dishwasher"]}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(_entity(hass, "appliance_status")).state == "cancelled"

    from homeassistant.exceptions import ServiceValidationError

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "set_ev_soc", {"device_id": devs["Dishwasher"], "soc": 40}, blocking=True)


async def test_unload(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    await _setup(hass, entry, freezer)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
