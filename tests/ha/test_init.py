"""Setting up HomeEMS with a battery, an EV charger and an appliance."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
import time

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
    "tariff_type": "blocks", "price_entity": "sensor.prices", "price_attribute": "prices", "price_all_in": True,
    "export_mode": "import", "net_metering": False,
    "house_source": "derived", "fallback_w": 400,
}
BATTERY = {
    "preset": "generic", "name": "Battery", "soc_entity": "sensor.bat_soc", "capacity_kwh": 5.0,
    "battery_power_entity": "sensor.bat_power", "control_type": "signed_number",
    "setpoint_entity": "number.bat_setpoint", "max_charge_w": 2000, "max_discharge_w": 2000,
    "charge_energy_entity": "sensor.bat_in", "discharge_energy_entity": "sensor.bat_out",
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

MONITOR = {"kind": "monitor", "name": "Washer", "power_entity": "sensor.washer_power", "energy_entity": "sensor.washer_energy",
           "learn_separately": True}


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
    hass.states.async_set("sensor.washer_power", "120", {"unit_of_measurement": "W", "device_class": "power"})
    if hass.states.get("sensor.washer_energy") is None:
        hass.states.async_set("sensor.washer_energy", "10.0", {"unit_of_measurement": "kWh", "device_class": "energy"})


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    e = MockConfigEntry(
        domain=DOMAIN, title="HomeEMS", options=OPTIONS,
        subentries_data=[
            ConfigSubentryData(subentry_type="battery", title="Battery", data=BATTERY, unique_id=None),
            ConfigSubentryData(subentry_type="ev_charger", title="Driveway", data=CHARGER, unique_id=None),
            ConfigSubentryData(subentry_type="appliance", title="Dishwasher", data=APPLIANCE, unique_id=None),
            ConfigSubentryData(subentry_type="appliance", title="Washer", data=MONITOR, unique_id=None),
        ],
    )
    e.add_to_hass(hass)
    return e


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-12-07 20:00:00+00:00")  # noon in the test time zone; results must not depend on the real time of day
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
    # a time from the UI has no time zone: it is Home Assistant's local time
    tomorrow = (dt_util.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    resp = await hass.services.async_call(DOMAIN, "schedule_appliance", {
        "device_id": devs["Dishwasher"], "finish_by": f"{tomorrow} 07:00:00", "earliest_start": f"{tomorrow} 01:00:00"},
        blocking=True, return_response=True)
    assert resp["status"] == "waiting"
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


def _entry_with(hass: HomeAssistant, **options) -> MockConfigEntry:
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={**OPTIONS, **options})
    e.add_to_hass(hass)
    return e


async def test_price_blocks_today_and_tomorrow(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-12-07 10:07:00+01:00")
    entry = _entry_with(hass, price_attribute="today", price_tomorrow_attribute="tomorrow", price_scale=0.001,
                        export_mode="import_minus", export_below_import=0.02)
    _set_states(hass)
    today = [300.0] * 24
    today[10] = 250.0
    hass.states.async_set("sensor.prices", "250", {"today": today, "tomorrow": [100.0] * 96})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=1))
    _set_states(hass)
    hass.states.async_set("sensor.prices", "250", {"today": today, "tomorrow": [100.0] * 96})
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    rt = entry.runtime_data
    assert rt.import_price == pytest.approx(0.25)
    assert rt.export_price == pytest.approx(0.23)
    # tomorrow's quarters are known, so the horizon runs to the end of tomorrow
    end = dt_util.as_local(dt_util.utc_from_timestamp(rt.tariff.horizon_end(dt_util.utcnow().timestamp())))
    assert end.date().isoformat() == "2026-12-09" and end.hour == 0


async def test_current_price_uses_history_pattern(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = _entry_with(hass, tariff_type="current", price_entity="sensor.price_now", price_forecast="history")
    _set_states(hass)
    hass.states.async_set("sensor.price_now", "0.31")
    from unittest.mock import patch

    profile = {q: (0.10 if q < 24 else 0.30) for q in range(96)}  # cheap 00:00-06:00
    with patch("custom_components.homeems.runtime.price_profile", return_value=profile):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        freezer.tick(timedelta(seconds=1))
        _set_states(hass)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    rt = entry.runtime_data
    assert rt.import_price == pytest.approx(0.31)
    blocks = rt.tariff.blocks(dt_util.utcnow().timestamp(), dt_util.utcnow().timestamp() + 36 * 3600)
    cheap = [b for b in blocks if b[2] == pytest.approx(0.10)]
    assert cheap, "the learned night prices are used for the coming hours"
    assert all(dt_util.as_local(dt_util.utc_from_timestamp(b[0])).hour < 6 for b in cheap)


async def test_websocket_plan(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    import json

    from custom_components.homeems.websocket import plan_payload

    await _setup(hass, entry, freezer)
    devs = {d.name: d.id for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)}
    await hass.services.async_call(DOMAIN, "schedule_appliance", {"device_id": devs["Dishwasher"]}, blocking=True)
    await hass.async_block_till_done()
    data = json.loads(json.dumps(plan_payload(entry.runtime_data)))  # must be plain JSON
    assert data["status"] == "shadow" and data["valid"] is True
    assert len(data["slots"]) > 40 and data["slots"][0]["s"] <= data["now"]
    assert data["battery"]["name"] == "Battery" and data["battery"]["soc"] == 50
    assert data["chargers"][0]["name"] == "Driveway"
    # a measured device: shown with its power, never planned or controlled
    assert [m["name"] for m in data["monitors"]] == ["Washer"] and data["monitors"][0]["power_w"] == 120
    # the round trip against power, up to the battery's maximum (only the round trip is measured)
    eff = data["battery"]["efficiency"]
    assert eff["points"] and all(len(q) == 2 for q in eff["points"])
    assert all(0.3 <= q[1] <= 1 for q in eff["points"]) and eff["seen"] is None and not eff["learned"]
    assert [a["name"] for a in data["appliances"]] == ["Dishwasher"]
    app = data["appliances"][0]
    assert app["status"] == "waiting" and app["planned_start"]
    # the planned run shows up as a load in the slots
    assert any(app["id"] in s["loads"] for s in data["slots"])


async def test_replans_when_battery_reports_late(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """Right after a restart the battery may not have reported yet: plan again as soon as it does."""
    freezer.move_to("2026-12-07 20:00:00+00:00")
    _set_states(hass)
    hass.states.async_set("sensor.bat_soc", "unavailable")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    rt = entry.runtime_data
    for _ in range(3):
        freezer.tick(timedelta(seconds=1))
        _set_states(hass)
        hass.states.async_set("sensor.bat_soc", "unavailable")
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert rt.plan is not None and rt.plan.battery is None
    for _ in range(3):  # the battery reports: a new plan with the battery follows within seconds
        freezer.tick(timedelta(seconds=1))
        _set_states(hass)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    # planning runs as a background task and takes a moment: wait for it
    await hass.async_block_till_done(wait_background_tasks=True)
    assert rt.plan.battery is not None and rt.plan.battery.valid


async def test_trading_settings_from_entities(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Trading can be switched and tuned with entities; the planner gets the values."""
    _set_states(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    rt = entry.runtime_data
    await hass.services.async_call("switch", "turn_on", {"entity_id": _entity(hass, "battery_trading")}, blocking=True)
    await hass.services.async_call("number", "set_value", {"entity_id": _entity(hass, "battery_trade_margin"), "value": 0.05}, blocking=True)
    await hass.services.async_call("number", "set_value", {"entity_id": _entity(hass, "battery_trade_reserve"), "value": 45}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(_entity(hass, "battery_trading")).state == "on"
    assert float(hass.states.get(_entity(hass, "battery_trade_reserve")).state) == 45
    spec = rt._battery_spec()
    assert spec.allow_export and spec.trade_min_margin == pytest.approx(0.05) and spec.trade_reserve_soc == 45


async def test_trade_buffer_grows_when_the_house_uses_more(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """A usage trend above the forecast adds an extra buffer on top of the reserve."""
    _set_states(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    rt = entry.runtime_data
    rt.set_battery_trading(on=True, reserve=20)
    now = time.time()
    start = now - now % 900
    rt.consumption.load_history([(start - d * 86400 + h * 3600, 500.0) for d in range(1, 8) for h in range(-12, 24)])
    reserve, extra, trend = rt.trade_buffer(now)
    assert extra == 0 and reserve == 20  # no measurements yet: as expected
    rt.history = [{"s": start - (k + 1) * 900, "e": start - k * 900, "house": 1100} for k in range(12)]
    rt.battery.buffer = None
    reserve, extra, trend = rt.trade_buffer(now)
    assert trend == pytest.approx(2.0, rel=0.05)  # 1100 W against 500 W + 10 % margin
    assert extra > 0 and reserve > 20
    budget = rt.battery_budget(now)
    assert budget["buffer_kwh"] >= extra - 0.01
    assert budget["house_kwh"] + budget["buffer_kwh"] + budget["trade_room_kwh"] == pytest.approx(
        budget["capacity_kwh"] * (budget["max_soc"] - budget["min_soc"]) / 100)


async def test_measured_device_energy_meter(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """The energy meter of a measured device gives today's total, and fills in a quarter the power meter missed."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    m = next(iter(rt.monitors.values()))
    for i in range(905):  # one quarter in which the power meter is away; the energy meter counts 0.25 kWh
        freezer.tick(timedelta(seconds=1))
        _set_states(hass)
        hass.states.async_set("sensor.washer_power", "unavailable")
        hass.states.async_set("sensor.washer_energy", str(round(10.0 + 0.25 * min(i, 896) / 896, 4)),
                              {"unit_of_measurement": "kWh", "device_class": "energy"})
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    q = rt.history[-1]
    assert abs(q["loads"][m.subentry_id] - 1000) < 30
    # the quarter in 5-minute parts, and its peaks (highest use, highest and lowest grid minute)
    assert q["f"] is not None and len(q["f"]) == 3 and all(len(x) == 5 for x in q["f"] if x)
    assert q["pk"] is not None and q["pk"][1] >= q["pk"][2]
    assert abs(rt.monitor_today_kwh(m) - 0.25) < 0.005


async def test_battery_efficiency_test(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """The efficiency test needs control; it then holds the battery at its first power until it is stopped."""
    from homeassistant.exceptions import HomeAssistantError

    await _setup(hass, entry, freezer)
    switch = _entity(hass, "battery_efficiency_test")
    with pytest.raises(HomeAssistantError):  # shadow mode: HomeEMS does not drive the battery
        await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    writes = async_mock_service(hass, "number", "set_value")
    await hass.services.async_call("switch", "turn_on", {"entity_id": _entity(hass, "control_active")}, blocking=True)
    battery_mode = _entity(hass, "battery_mode")
    await hass.services.async_call("select", "select_option", {"entity_id": battery_mode, "option": "off"}, blocking=True)
    with pytest.raises(HomeAssistantError):  # the battery is turned off
        await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    await hass.services.async_call("select", "select_option", {"entity_id": battery_mode, "option": "auto"}, blocking=True)
    await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    for _ in range(3):
        freezer.tick(timedelta(seconds=1))
        _set_states(hass)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert hass.states.get(switch).state == "on"
    bat = entry.runtime_data.battery
    assert bat.decision.reason == "efficiency_test" and bat.setpoint_w == 350  # charging first, at the lowest power
    assert [float(c.data["value"]) for c in writes if c.data["entity_id"] == "number.bat_setpoint"][-1] == 350
    with pytest.raises(HomeAssistantError):  # one test at a time
        await hass.services.async_call("switch", "turn_on", {"entity_id": _entity(hass, "battery_curve_test")}, blocking=True)
    # paused: HomeEMS controls as usual meanwhile; resumed with the button
    await hass.services.async_call("button", "press", {"entity_id": _entity(hass, "battery_test_pause")}, blocking=True)
    assert bat.test.state == "paused" and hass.states.get(switch).state == "on"
    assert entry.runtime_data._data()["battery"]["test"]["state"] == "paused"
    await hass.services.async_call("button", "press", {"entity_id": _entity(hass, "battery_test_resume")}, blocking=True)
    assert bat.test.state == "running"
    await hass.services.async_call("switch", "turn_off", {"entity_id": switch}, blocking=True)
    assert hass.states.get(switch).state == "off" and bat.test.state == "stopped"
    with pytest.raises(HomeAssistantError):  # nothing paused to resume
        await hass.services.async_call("button", "press", {"entity_id": _entity(hass, "battery_test_resume")}, blocking=True)
    assert bat.energy.min_delta < 8  # the test's short runs ...
    freezer.tick(timedelta(seconds=1))
    _set_states(hass)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert bat.energy.min_delta == 8  # ... end with the test
    bat.energy.charge_runs = 2
    await hass.services.async_call("button", "press", {"entity_id": _entity(hass, "battery_forget_efficiency")}, blocking=True)
    assert bat.energy.charge_runs == 0 and bat.energy.reset_at > 0


async def test_battery_counters_give_the_round_trip(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """The battery's own counters of energy charged and discharged: their round trip over the last days."""
    from custom_components.homeems import runtime as rt_mod

    await _setup(hass, entry, freezer)
    hass.states.async_set("sensor.bat_in", "812.5", {"unit_of_measurement": "kWh", "device_class": "energy"})
    hass.states.async_set("sensor.bat_out", "700.25", {"unit_of_measurement": "kWh", "device_class": "energy"})

    async def energy(_hass, ids, start, end):
        return {"sensor.bat_in": {0.0: 60.0, 3600.0: 40.0}, "sensor.bat_out": {0.0: 80.0}}

    async def series(_hass, ids, start, end, kind=None):
        return {"sensor.bat_soc": [(0.0, 30.0), (1.0, 50.0)]}

    monkeypatch.setattr(rt_mod, "hourly_energy", energy)
    monkeypatch.setattr(rt_mod, "state_series", series)
    rt = entry.runtime_data
    await rt._battery_counter_stats(dt_util.now())
    stats = rt.battery.counter_stats
    assert stats["in_kwh"] == 100 and stats["out_kwh"] == 80
    assert stats["roundtrip"] == round(80 / (100 - 1.0), 4)  # 20 % of 5 kWh is still in the battery
    info = rt.battery_efficiency_info()
    assert info["counters"] == [812.5, 700.25] and info["counter_stats"] == stats
    # the counters' round trip sets the level of the round-trip curve; the plan gets it split evenly
    from custom_components.homeems.core.timeline import interp_curve
    r = rt.battery.adapter.reading()
    mid = max(r.max_charge_w, r.max_discharge_w) / 2
    curve, _seen = rt.battery_rt_curve()
    assert abs(interp_curve(curve, mid) - stats["roundtrip"]) < 0.01 and info["rt_meas"]["roundtrip"] == round(stats["roundtrip"], 3)
    cc, dc = rt.battery_eff_curves()
    assert cc == dc and abs(interp_curve(cc, mid) ** 2 - stats["roundtrip"]) < 0.01


async def test_battery_efficiency_modes_and_learning(hass: HomeAssistant, entry: MockConfigEntry,
                                                    freezer: FrozenDateTimeFactory) -> None:
    """Published curve, round-trip test or charge and discharge test; learning from use sets the level in each."""
    from custom_components.homeems.core import battery_models
    from custom_components.homeems.core.timeline import interp_curve

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    bat = rt.battery
    sel = _entity(hass, "battery_efficiency_mode")
    assert hass.states.get(sel).state == "internet" and hass.states.get(_entity(hass, "battery_efficiency_learning")).state == "on"
    assert float(hass.states.get(_entity(hass, "battery_test_step")).state) == 10
    # no published values for this (test) device: the setting, the same at every power
    curve, seen = rt.battery_rt_curve()
    assert seen is None and abs(interp_curve(curve, 300) - 0.9) < 1e-6
    assert rt.battery_efficiency_info()["source"] == "setting"
    # a battery in the list: its published curve
    rt._bat_model = (battery_models.find_model("Zendure SolarFlow 2400 AC+"), "Zendure SolarFlow 2400 AC+")
    curve, _ = rt.battery_rt_curve()
    assert abs(interp_curve(curve, 300) - 0.822) < 1e-6 and abs(interp_curve(curve, 2400) - 0.878) < 1e-6
    # the round-trip test chosen but not done: still the published curve
    await hass.services.async_call("select", "select_option", {"entity_id": sel, "option": "roundtrip"}, blocking=True)
    assert bat.eff_mode == "roundtrip" and rt.battery_efficiency_info()["source"] == "internet"
    bat.test_results["roundtrip"] = {"at": 1, "kind": "roundtrip", "points": [[350, 0.80], [2000, 0.86]]}
    curve, seen = rt.battery_rt_curve()
    assert seen == [350, 2000] and abs(interp_curve(curve, 350) - 0.80) < 1e-6
    cc, dc = rt.battery_eff_curves()
    assert cc == dc and abs(interp_curve(cc, 350) - 0.80 ** 0.5) < 1e-6
    # the charge and discharge test: each with its own curve
    bat.test_results["curve"] = {"at": 2, "kind": "curve", "points": [[350, 0.81], [2000, 0.85]],
                                 "curves": {"charge": [[350, 0.95], [2000, 0.93]], "discharge": [[350, 0.85], [2000, 0.91]], "ref_w": 800}}
    rt.set_efficiency_mode("curve")
    cc, dc = rt.battery_eff_curves()
    assert interp_curve(cc, 350) == 0.95 and interp_curve(dc, 2000) == 0.91
    # learning from use: the runs measure a round trip of 0.76; it sets the level, the shape stays
    bat.energy.charge_runs = bat.energy.discharge_runs = 3
    bat.energy.charge_kwh_per_pct, bat.energy.discharge_kwh_per_pct = 0.1, 0.076
    curve, seen = rt.battery_rt_curve()
    assert abs(interp_curve(curve, (350 + 2000) / 2) - 0.76) < 1e-3 and interp_curve(curve, 350) < interp_curve(curve, 2000)
    cc, dc = rt.battery_eff_curves()
    assert interp_curve(cc, 350) < 0.95
    await hass.services.async_call("switch", "turn_off", {"entity_id": _entity(hass, "battery_efficiency_learning")}, blocking=True)
    curve, _ = rt.battery_rt_curve()
    assert abs(interp_curve(curve, 350) - 0.81) < 1e-6
    info = rt.battery_efficiency_info()
    assert info["mode"] == "curve" and info["learning"] is False and info["learned_rt"] == 0.76
    # a finished test is kept and chosen; forgetting wipes it
    await hass.services.async_call("number", "set_value", {"entity_id": _entity(hass, "battery_test_step"), "value": 5}, blocking=True)
    await hass.services.async_call("number", "set_value", {"entity_id": _entity(hass, "battery_curve_test_step"), "value": 3}, blocking=True)
    assert bat.test_pct == 5 and bat.curve_pct == 3  # each test its own step
    assert rt._data()["battery"]["curve_pct"] == 3
    # a test stopped half-way does not replace a whole one
    from custom_components.homeems.core.efficiency_test import EfficiencyTest

    whole = {"at": 3, "kind": "roundtrip", "points": [[350, 0.8]], "complete": True}
    bat.test_results["roundtrip"] = whole
    half = EfficiencyTest.plan(0, 30, 0, 100, 2000, 2000, 7.0)
    half.results = [{"i": 0, "dir": 1, "w": 350.0, "state": "measured", "kwh": 0.8, "delta": 10, "got_w": 350},
                    {"i": 1, "dir": -1, "w": 350.0, "state": "measured", "kwh": 0.6, "delta": 10, "got_w": 350}]
    half.stop()
    rt._keep_test_result(bat, half, 10)
    assert bat.test_results["roundtrip"] is whole
    bat.test = EfficiencyTest.plan(0, 30, 0, 100, 2000, 2000, 7.0)
    bat.test.pause(5)
    await hass.services.async_call("button", "press", {"entity_id": _entity(hass, "battery_forget_efficiency")}, blocking=True)
    assert bat.test_results == {} and bat.test.state == "stopped"  # a paused test is ended too


async def test_battery_plug_meter_counting_one_way_still_measures_both(hass: HomeAssistant, entry: MockConfigEntry,
                                                                       freezer: FrozenDateTimeFactory) -> None:
    """A plug whose meter only counts what goes into the battery: what comes out is added up from its power."""
    from custom_components.homeems.runtime import BatteryRuntime, HomeEMSRuntime

    await _setup(hass, entry, freezer)
    bat = entry.runtime_data.battery
    meter = 100.0
    for _ in range(360):  # an hour charging at 1 kW: the meter counts it
        meter += 1000 * 10 / 3_600_000
        HomeEMSRuntime._add_plug_energy(bat, 950.0, 10.0, 1000.0, meter)
    for _ in range(360):  # an hour discharging at 800 W: the meter stands still
        HomeEMSRuntime._add_plug_energy(bat, -850.0, 10.0, -800.0, meter)
    assert abs(bat.plug_io[0] - 1.0) < 0.01 and abs(bat.plug_io[1] - 0.8) < 0.01
    assert isinstance(bat, BatteryRuntime)


async def test_battery_form_shows_trading_as_set_on_the_dashboard(hass: HomeAssistant, entry: MockConfigEntry,
                                                                  freezer: FrozenDateTimeFactory) -> None:
    """Trading changed on the dashboard: the battery's settings form shows it like that, not as first set up."""
    from homeassistant.config_entries import SOURCE_RECONFIGURE

    await _setup(hass, entry, freezer)
    await hass.services.async_call("switch", "turn_on", {"entity_id": _entity(hass, "battery_trading")}, blocking=True)
    entry.runtime_data.set_battery_trading(margin=0.07, reserve=45)
    sid = entry.runtime_data.battery.subentry_id
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "battery"), context={"source": SOURCE_RECONFIGURE, "subentry_id": sid})
    found = {}

    def walk(schema):
        for key, value in schema.schema.items():
            sv = (getattr(key, "description", None) or {}).get("suggested_value")
            if sv is not None:
                found[str(key)] = sv
            inner = getattr(value, "schema", None)
            if inner is not None and hasattr(inner, "schema"):
                walk(inner)

    walk(result["data_schema"])
    assert found["allow_export"] is True and found["trade_min_margin"] == 0.07 and found["trade_reserve_soc"] == 45


def test_every_form_section_is_flattened() -> None:
    """Each collapsible section of the forms is stored as plain keys (the runtime reads those)."""
    import re
    from pathlib import Path

    from custom_components.homeems import config_flow

    src = Path(config_flow.__file__).read_text(encoding="utf-8")
    used = set(re.findall(r'\("([a-z_]+)", \{', src))
    assert used and used <= set(config_flow.SECTIONS)
    assert config_flow._flatten({"name": "B", "trading": {"allow_export": True, "trade_max_export_w": 800}}) == {
        "name": "B", "allow_export": True, "trade_max_export_w": 800}


async def test_unload_while_controlling_leaves_the_battery_at_zero(hass: HomeAssistant, entry: MockConfigEntry,
                                                                    freezer: FrozenDateTimeFactory) -> None:
    await _setup(hass, entry, freezer)
    writes = async_mock_service(hass, "number", "set_value")
    await hass.services.async_call("switch", "turn_on", {"entity_id": _entity(hass, "control_active")}, blocking=True)
    writes.clear()
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert [float(c.data["value"]) for c in writes if c.data["entity_id"] == "number.bat_setpoint"] == [0.0]


def test_export_limit_zero_means_no_export() -> None:
    from custom_components.homeems.core.grid import GridConnection
    from custom_components.homeems.runtime import _export_limit

    assert _export_limit(None) is None and _export_limit("") is None
    assert _export_limit(0) == 0.0 and _export_limit("800") == 800.0
    assert GridConnection(phases=1, fuse_a=25, export_limit_w=_export_limit(0)).max_export_w == 0.0


async def test_old_charge_and_discharge_settings_become_one_round_trip(hass: HomeAssistant, entry: MockConfigEntry,
                                                                        freezer: FrozenDateTimeFactory) -> None:
    """Set up before there was one field for the round trip: the old charge and discharge efficiencies give it."""
    from custom_components.homeems.const import CONF_ROUNDTRIP_EFF, roundtrip_setting
    from custom_components.homeems.core.timeline import interp_curve

    old = {"name": "B", "charge_efficiency": 0.95, "discharge_efficiency_low": 0.9, "discharge_efficiency_high": 0.92}
    assert roundtrip_setting(old) == {"name": "B", CONF_ROUNDTRIP_EFF: 0.874}
    assert roundtrip_setting({CONF_ROUNDTRIP_EFF: 0.8, "charge_efficiency": 0.95,
                              "discharge_efficiency_high": 0.95}) == {CONF_ROUNDTRIP_EFF: 0.8}
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    rt.self_tuning = False
    rt.battery.conf = {k: v for k, v in rt.battery.conf.items() if k != CONF_ROUNDTRIP_EFF} | {
        "charge_efficiency": 0.95, "discharge_efficiency_high": 0.92}
    curve, seen = rt.battery_rt_curve()
    assert seen is None and abs(interp_curve(curve, 100) - 0.874) < 1e-6 and abs(interp_curve(curve, 2500) - 0.874) < 1e-6


async def test_battery_test_counts_one_source(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """Without a plug the test counts the battery's own power (one sensor both ways) before its energy counters,
    which may count charging on the cell side; the counters only without a power reading; the plug before all."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    bat = rt.battery
    hass.states.async_set("sensor.bat_in", "812.5", {"unit_of_measurement": "kWh", "device_class": "energy"})
    hass.states.async_set("sensor.bat_out", "700.25", {"unit_of_measurement": "kWh", "device_class": "energy"})
    bat.power_io = [1.5, 1.2]
    assert rt._test_energy(bat) == (1.5, 1.2, "power")
    hass.states.async_set("sensor.bat_power", "unavailable")
    assert rt._test_energy(bat)[2] == "counter" and rt._test_energy(bat)[0] == 812.5
    bat.conf = {**bat.conf, "ac_power_entity": "sensor.plug_power"}
    bat.plug_io = [0.4, 0.3]
    assert rt._test_energy(bat) == (0.4, 0.3, "plug")


async def test_a_plug_that_misses_the_way_out_is_not_used(hass: HomeAssistant, entry: MockConfigEntry,
                                                          freezer: FrozenDateTimeFactory) -> None:
    """A plug that shows no negative power while the battery discharges: the battery is measured on its own, what
    was learned with the plug is forgotten, a test counting with the plug ends; the dashboard says why."""
    from custom_components.homeems.core.efficiency_test import EfficiencyTest

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    bat = rt.battery
    bat.conf = {**bat.conf, "ac_power_entity": "sensor.plug_power"}
    assert rt._has_plug(bat) and rt.battery_efficiency_info()["plug_check"] == "unknown"
    bat.energy.charge_runs = 4
    bat.test = EfficiencyTest.plan(0, 30, 0, 100, 2000, 2000, 7.0, source="plug")
    for _ in range(130):
        rt._check_plug(bat, 1500.0, 1600.0, 5)
    for _ in range(130):
        rt._check_plug(bat, -1200.0, 1150.0, 5)  # positive while discharging
    assert not rt._has_plug(bat) and rt._test_energy(bat)[2] == "power"
    assert bat.energy.charge_runs == 0 and bat.test.state == "stopped" and bat.test_results == {}
    info = rt.battery_efficiency_info()
    assert info["plug_check"] == "one_way" and info["plug_set"] and not info["has_plug"]
    assert rt._data()["battery"]["plug_check"]["status"] == "one_way"
