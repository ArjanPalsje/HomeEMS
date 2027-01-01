"""Setting up HomeEMS with a battery, an EV charger and an appliance."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
import time

import pytest
from dataclasses import replace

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


async def test_departure_a_day_later_or_none(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    sid = next(iter(rt.chargers))
    ch = rt.chargers[sid]
    devs = {d.name: d.id for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)}
    now = dt_util.now().timestamp()
    nxt = rt.charger_deadline(ch, now)
    assert nxt is not None and now < nxt <= now + 86400

    # a day later: fixed when chosen, so it does not move on once the usual departure time passes
    await hass.services.async_call("select", "select_option", {"entity_id": _entity(hass, "ev_departure_day"), "option": "day_later"}, blocking=True)
    assert ch.departure_day == "day_later" and rt.charger_deadline(ch, now) == nxt + 86400
    freezer.move_to(dt_util.utc_from_timestamp(nxt + 60))
    assert rt.charger_deadline(ch, nxt + 60) == nxt + 86400
    # ... and is for this charge only: when the car leaves it is the next departure again
    ch.was_connected = True
    ch.adapter.connected = lambda: False
    await rt._control_charger(nxt + 60, ch, 0.0, [0.0, 0.0, 0.0], 0.0)
    assert not ch.connected and ch.departure_day == "next" and ch.departure_at is None

    # no departure: no deadline, the plan takes the cheapest quarters it knows
    await hass.services.async_call(DOMAIN, "set_ev_target", {"device_id": devs["Driveway"], "departure_day": "none"}, blocking=True)
    assert ch.departure_day == "none" and rt.charger_deadline(ch, nxt + 60) is None
    assert hass.states.get(_entity(hass, "ev_departure_day")).state == "none"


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
    with patch("custom_components.homeems.parts.history.price_profile", return_value=profile):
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
    # nothing busy once planned; how long the steps took is kept (for the progress bar next time) and saved
    rt = entry.runtime_data
    assert data["busy"] is None and rt._step_s.get("plan") is not None and rt._step_s.get("history") is not None
    assert rt._data()["step_s"] == rt._step_s
    rt._begin("plan")
    busy = plan_payload(rt)["busy"]
    assert busy["step"] == "plan" and busy["expected_s"] == rt._step_s["plan"] and busy["since"] <= plan_payload(rt)["now"]
    rt._end("plan")
    assert rt.busy is None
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
    assert bat.decision.reason == "efficiency_test" and bat.setpoint_w == 100  # charging first, at the lowest power
    assert [float(c.data["value"]) for c in writes if c.data["entity_id"] == "number.bat_setpoint"][-1] == 100
    with pytest.raises(HomeAssistantError):  # one test at a time
        await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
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
    from custom_components.homeems.parts import history as rt_mod

    await _setup(hass, entry, freezer)
    hass.states.async_set("sensor.bat_in", "812.5", {"unit_of_measurement": "kWh", "device_class": "energy"})
    hass.states.async_set("sensor.bat_out", "700.25", {"unit_of_measurement": "kWh", "device_class": "energy"})

    async def energy(_hass, ids, start, end):
        rest = {h * 3600.0: 0.0 for h in range(2, 96)}  # hours without energy are in the statistics too
        return {"sensor.bat_in": {0.0: 60.0, 3600.0: 40.0, **rest}, "sensor.bat_out": {0.0: 80.0, 3600.0: 0.0, **rest}}

    async def series(_hass, ids, start, end, kind=None):
        return {"sensor.bat_soc": [(0.0, 30.0), (4 * 86400.0, 50.0)]}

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


async def test_grid_guard_battery_helps_the_connection(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """1x25 A with the guard on (empty limit: 27 A): above it the battery discharges extra, whatever the plan;
    once the load is gone it gives the help back. A car that would have to stop keeps its minimum on that phase."""
    e = MockConfigEntry(
        domain=DOMAIN, title="HomeEMS", options=OPTIONS,
        subentries_data=[
            ConfigSubentryData(subentry_type="battery", title="Battery", data={**BATTERY, "grid_guard": True}, unique_id=None),
            ConfigSubentryData(subentry_type="ev_charger", title="Driveway", data=CHARGER, unique_id=None),
        ],
    )
    e.add_to_hass(hass)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    bat = rt.battery
    assert bat.guard is not None and bat.guard.limit_a == 27.0

    async def ticks(n: int, grid_w: float) -> None:
        for _ in range(n):
            freezer.tick(timedelta(seconds=1))
            _set_states(hass, grid_w=grid_w)
            async_fire_time_changed(hass)
            await hass.async_block_till_done()

    await ticks(5, 5000)  # 21.7 A: nothing to do
    assert not bat.guard.active and bat.decision.reason != "grid_guard"
    await ticks(5, 30 * 230)  # 30 A, no car charging: the battery helps at once
    assert bat.guard.active and bat.decision.reason == "grid_guard" and bat.setpoint_w <= -600
    assert bat.decision.details["limit_a"] == 27.0 and bat.decision.details["phase"] == 1
    await ticks(2, 2000)  # the load is gone: the help goes back step by step, not at once
    assert bat.guard.active
    await ticks(120, 2000)
    assert not bat.guard.active and bat.decision.reason != "grid_guard"

    # a car at its minimum can still stop (it charges on later): the battery waits for that first
    ch = next(iter(rt.chargers.values()))
    ch.connected, ch.controller.current_a, ch.controller.last_change_t = True, ch.controller.limits.min_current_a, 0.0
    assert rt._charger_can_reduce(time.time(), 1, 1)
    ch.controller.current_a = 0.0
    assert not rt._charger_can_reduce(time.time(), 1, 1)


async def test_charger_priority_price_limit_and_max_current(hass: HomeAssistant, entry: MockConfigEntry,
                                                            freezer: FrozenDateTimeFactory) -> None:
    """Priority kWh without a state of charge first, whatever the price; above the price limit only the sun; the
    user's maximum current; whether the battery helps charge the car comes from the battery's setting."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers.values()))

    async def ticks(n: int = 2) -> None:
        for _ in range(n):
            freezer.tick(timedelta(seconds=1))
            _set_states(hass)
            async_fire_time_changed(hass)
            await hass.async_block_till_done()

    async def setn(key: str, value: float) -> None:
        await hass.services.async_call("number", "set_value", {"entity_id": _entity(hass, key), "value": value}, blocking=True)

    assert ch.soc.soc is None and ch.connected
    await setn("ev_max_current", 10)
    assert ch.controller.limits.max_current_a == 10 and float(hass.states.get(_entity(hass, "ev_max_current")).state) == 10
    await setn("ev_energy_target", 30)
    # priority: the first 10 kWh right away
    await setn("ev_priority_kwh", 10)
    await ticks()
    assert ch.reason == "priority_kwh" and ch.wanted_a == 10
    ch.session_kwh = 10.5
    await ticks()
    assert ch.reason != "priority_kwh"
    # normal mode at 0.35 with a limit of 0.30: waits; a higher limit lets it charge
    await hass.services.async_call("select", "select_option", {"entity_id": _entity(hass, "ev_mode"), "option": "normal"}, blocking=True)
    await setn("ev_price_cap", 0.30)
    await ticks()
    assert ch.reason == "price_above_cap" and ch.wanted_a == 0
    await setn("ev_price_cap", 0.40)
    await ticks()
    assert ch.reason == "normal" and ch.wanted_a == 10
    # a new session starts the count again
    ch.was_connected = False
    await ticks(1)
    assert ch.session_kwh < 1
    # back to the charger's own maximum
    await setn("ev_max_current", 16)
    assert ch.controller.limits.max_current_a == 16
    # the battery's setting decides whether it helps charge the car
    assert rt.battery_may_charge_car(ch) is False
    rt.battery.conf = {**rt.battery.conf, "battery_charges_car": True}
    assert rt.battery_may_charge_car(ch) is True
    # without a state of charge the charge target in kWh counts down and stops the charging when reached
    await setn("ev_priority_kwh", 0)
    await setn("ev_energy_target", 8)
    ch.session_kwh = 5.0
    assert ch.energy_needed_kwh() == 3.0
    ch.session_kwh = 8.2
    await ticks()
    assert ch.energy_needed_kwh() == 0.0 and ch.reason == "target_reached" and ch.wanted_a == 0
    # kept over a restart
    saved = rt._data()["chargers"][ch.subentry_id]
    assert saved["price_cap"] == 0.40 and saved["energy_target_kwh"] == 8
    # the retired "minimum + solar" mode comes back as smart
    from unittest.mock import AsyncMock
    rt.store.async_load = AsyncMock(return_value={"chargers": {ch.subentry_id: {**saved, "mode": "min_solar"}}})
    await rt._restore()
    assert ch.mode == "smart"


def test_roundtrip_table_check() -> None:
    from custom_components.homeems.const import check_roundtrip_table

    assert check_roundtrip_table([]) == [] and check_roundtrip_table(None) == []
    assert check_roundtrip_table([[2500, 80], [350, 68], ["800", "78.5"]]) == [(350.0, 0.68), (800.0, 0.785), (2500.0, 0.80)]
    for bad in ([[350, 68], [350, 70]], [[350, 20]], [[0, 80]], [[350, 101]], [[w, 80] for w in range(1, 22)]):
        with pytest.raises(ValueError):
            check_roundtrip_table(bad)


async def test_battery_own_efficiency_table(hass: HomeAssistant, entry: MockConfigEntry,
                                           freezer: FrozenDateTimeFactory) -> None:
    """The user's own table (power : percentage), saved from the dashboard, is used as entered; learning leaves it
    alone; it survives a restart; clearing it goes back to the published curve."""
    from unittest.mock import MagicMock

    from custom_components.homeems.core.timeline import interp_curve
    from custom_components.homeems.websocket import ws_battery_table

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    bat = rt.battery
    conn = MagicMock()
    conn.user.is_admin = True  # the sign-in tokens do not survive the frozen clock: call the handler itself
    ws_battery_table(hass, conn, {"id": 1, "type": "homeems/battery_table", "points": [[350, 120]]})
    assert conn.send_error.call_args[0][1] == "invalid_format" and bat.eff_mode != "manual"
    ws_battery_table(hass, conn, {"id": 2, "type": "homeems/battery_table", "points": [[2500, 80], [350, 68], [800, 78]]})
    assert conn.send_result.call_args[0][1]["table"] == [[350, 68.0], [800, 78.0], [2500, 80.0]]
    await hass.async_block_till_done()
    assert bat.eff_mode == "manual" and hass.states.get(_entity(hass, "battery_efficiency_mode")).state == "manual"
    curve, seen = rt.battery_rt_curve()
    assert seen is None and curve == [(350.0, 0.68), (800.0, 0.78), (2500.0, 0.80)]
    cc, dc = rt.battery_eff_curves()
    assert abs(interp_curve(cc, 800) * interp_curve(dc, 800) - 0.78) < 1e-9
    bat.energy.charge_runs = bat.energy.discharge_runs = 3
    bat.energy.charge_kwh_per_pct, bat.energy.discharge_kwh_per_pct = 0.1, 0.06  # learning would say 0.6
    assert rt.battery_rt_curve()[0] == curve
    info = rt.battery_efficiency_info()
    assert info["source"] == "manual" and info["table"] == [[350, 0.68], [800, 0.78], [2500, 0.8]]
    # stored and restored
    saved = rt._data()
    assert saved["battery"]["eff_table"] == [[350.0, 0.68], [800.0, 0.78], [2500.0, 0.8]]
    await rt._save()
    bat.eff_table = []
    await rt._restore()
    assert rt.battery_table() == [(350.0, 0.68), (800.0, 0.78), (2500.0, 0.80)] and bat.eff_mode == "manual"
    # the other curves can be chosen again; the table stays
    rt.set_efficiency_mode("internet")
    assert rt.battery_efficiency_info()["source"] != "manual" and rt.battery_table()
    # cleared: back to the published curve
    rt.set_efficiency_mode("manual")
    ws_battery_table(hass, conn, {"id": 3, "type": "homeems/battery_table", "points": []})
    assert conn.send_result.call_args[0][0] == 3 and bat.eff_mode == "internet" and rt.battery_table() is None
    conn.user.is_admin = False  # only an administrator may change it
    from homeassistant.exceptions import Unauthorized

    with pytest.raises(Unauthorized):
        ws_battery_table(hass, conn, {"id": 4, "type": "homeems/battery_table", "points": [[800, 78]]})
    assert rt.battery_table() is None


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
    # learning from use: the runs measure a round trip of 0.76; it sets the level, the shape stays
    bat.energy.charge_runs = bat.energy.discharge_runs = 3
    bat.energy.charge_kwh_per_pct, bat.energy.discharge_kwh_per_pct = 0.1, 0.076
    curve, seen = rt.battery_rt_curve()
    assert abs(interp_curve(curve, (350 + 2000) / 2) - 0.76) < 1e-3 and interp_curve(curve, 350) < interp_curve(curve, 2000)
    cc, dc = rt.battery_eff_curves()
    assert cc == dc and interp_curve(cc, 350) < 0.80 ** 0.5
    await hass.services.async_call("switch", "turn_off", {"entity_id": _entity(hass, "battery_efficiency_learning")}, blocking=True)
    curve, _ = rt.battery_rt_curve()
    assert abs(interp_curve(curve, 350) - 0.80) < 1e-6
    info = rt.battery_efficiency_info()
    assert info["mode"] == "roundtrip" and info["learning"] is False and info["learned_rt"] == 0.76
    # a finished test is kept and chosen; forgetting wipes it
    await hass.services.async_call("number", "set_value", {"entity_id": _entity(hass, "battery_test_step"), "value": 5}, blocking=True)
    assert bat.test_pct == 5 and rt._data()["battery"]["test_pct"] == 5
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


async def test_the_separate_charge_and_discharge_test_is_gone(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """Whoever used it keeps what it measured, as a round trip per power; its controls do not stay as unavailable."""
    from unittest.mock import AsyncMock, patch

    from homeassistant.helpers import entity_registry as er

    reg = er.async_get(hass)
    sid = next(k for k, v in entry.subentries.items() if v.subentry_type == "battery")
    for domain, key in (("switch", "battery_curve_test"), ("number", "battery_curve_test_step")):
        reg.async_get_or_create(domain, DOMAIN, f"old_{key}", config_entry=entry, config_subentry_id=sid, translation_key=key)
    await _setup(hass, entry, freezer)
    assert not [e for e in er.async_entries_for_config_entry(reg, entry.entry_id) if "curve" in (e.translation_key or "")]
    rt = entry.runtime_data
    old = {"at": 2, "kind": "curve", "points": [[350, 0.81], [2000, 0.85]], "matrix": [], "agreement": 0.01, "complete": True,
           "curves": {"charge": [[350, 0.95]], "discharge": [[350, 0.85]], "ref_w": 800}}
    data = rt._data()
    data["battery"].update(eff_mode="curve", curve_pct=3, test_results={"curve": old}, test={"kind": "curve", "plan_steps": [[1, 100]]})
    with patch.object(rt.store, "async_load", AsyncMock(return_value=data)):
        await rt._restore()
    bat = rt.battery
    assert bat.eff_mode == "roundtrip" and bat.test is None
    assert bat.test_results == {"roundtrip": {"at": 2, "kind": "roundtrip", "points": [[350, 0.81], [2000, 0.85]], "complete": True}}
    own = {"at": 3, "kind": "roundtrip", "points": [[350, 0.80]]}  # a round-trip test of its own goes first
    data["battery"]["test_results"] = {"curve": old, "roundtrip": own}
    with patch.object(rt.store, "async_load", AsyncMock(return_value=data)):
        await rt._restore()
    assert bat.test_results == {"roundtrip": own}


async def test_battery_plug_meter_counting_one_way_still_measures_both(hass: HomeAssistant, entry: MockConfigEntry,
                                                                       freezer: FrozenDateTimeFactory) -> None:
    """A plug whose meter only counts what goes into the battery: what comes out is added up from its power."""
    from custom_components.homeems.runtime import HomeEMSRuntime
    from custom_components.homeems.parts.common import BatteryRuntime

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
    from custom_components.homeems.parts.common import _export_limit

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


async def test_wear_health_and_sensor_notices(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """The wear follows from the purchase price and cycles; the capacity is followed a point a day and a clear drop,
    like a sensor with the wrong sign, becomes a repair notice that goes away once it is right."""
    from homeassistant.helpers import issue_registry as ir

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    bat = rt.battery
    assert rt.battery_wear() == (0.0, "setting")
    bat.conf = {**bat.conf, "battery_price": 3000, "battery_cycles": 6000}
    cost, src = rt.battery_wear()
    assert src == "price" and abs(cost - 3000 / (2 * 6000 * 5.0)) < 1e-9
    assert rt.battery_efficiency_info()["wear"]["source"] == "price"

    # the capacity: nothing before three runs each way, then a point a day while there is something new
    hass.states.async_set("sensor.bat_in", "812.5", {"unit_of_measurement": "kWh", "device_class": "energy"})
    hass.states.async_set("sensor.bat_out", "700.25", {"unit_of_measurement": "kWh", "device_class": "energy"})
    rt._track_health(1_000_000.0)
    assert bat.health.points == []
    e = bat.energy
    e.charge_runs = e.discharge_runs = 3
    for k in range(20):
        f = 1 - 0.15 * k / 19
        e.charge_kwh_per_pct, e.discharge_kwh_per_pct = 0.055 * f, 0.045 * f
        e.discharge_runs = 3 + k
        rt._track_health(1_000_000.0 + k * 86400)
    hs = rt.battery_health()
    assert len(bat.health.points) == 20 and hs["warn"] and hs["source"] == "counter"
    assert rt.battery_efficiency_info()["health"]["warn"]
    rt._update_issues()
    reg = ir.async_get(hass)
    ours = [i for (d, i) in reg.issues if d == DOMAIN]
    assert any("battery_health" in i for i in ours)

    # a battery sensor with the wrong sign: a notice, gone once it is right again
    bat.sign_check.agree, bat.sign_check.disagree = 0.0, 8.0
    rt._update_issues()
    assert any("battery_sign" in i for (d, i) in reg.issues if d == DOMAIN)
    bat.sign_check.agree, bat.sign_check.disagree = 8.0, 0.0
    rt._update_issues()
    assert not any("battery_sign" in i for (d, i) in reg.issues if d == DOMAIN)
    assert {c["check"] for c in rt.tuning_info()["checks"]} >= {"grid", "battery_power", "setpoint", "health", "charger"}

    # all of it is kept over a restart
    data = rt._data()["battery"]
    assert len(data["health"]["points"]) == 20


async def test_reports_download_websocket_and_service(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory,
                                                      hass_client, hass_ws_client) -> None:
    """The day totals are kept, a month and a year come as totals over the websocket and as a PDF."""
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "http", {})
    # the sign-in tokens are made at the real time: keep the clock there (no jump to a fixed day)
    _set_states(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    rt = entry.runtime_data
    for i in range(30):
        freezer.tick(timedelta(seconds=1))
        _set_states(hass, grid_w=800)
        # the washer is counted with its own kWh counter (it has one): that counter goes up
        hass.states.async_set("sensor.washer_energy", str(round(10.0 + 0.001 * i, 4)),
                              {"unit_of_measurement": "kWh", "device_class": "energy"})
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    month = dt_util.now().strftime("%Y-%m")
    m = rt.report_data(month)
    assert m["days"] == 1 and m["imp"] > 0 and m["cost"] > 0

    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": f"{DOMAIN}/report"})
    msg = await ws.receive_json()
    assert msg["success"] and msg["result"]["period"] == month and month in msg["result"]["periods"]
    assert msg["result"]["data"]["imp"] > 0 and "Washer" in msg["result"]["data"]["dev"]

    client = await hass_client()
    res = await client.get(f"/api/homeems/report/{entry.entry_id}/{month}.pdf")
    assert res.status == 200 and res.headers["Content-Type"] == "application/pdf"
    assert (await res.read()).startswith(b"%PDF")
    assert (await client.get(f"/api/homeems/report/{entry.entry_id}/2026-13.pdf")).status == 400
    assert (await client.get(f"/api/homeems/report/nope/{month}.pdf")).status == 404

    out = await hass.services.async_call(DOMAIN, "save_report", {"period": month[:4]}, blocking=True, return_response=True)
    import os
    assert out["period"] == month[:4] and os.path.exists(out["path"])
    with open(out["path"], "rb") as fh:
        assert fh.read(5) == b"%PDF-"
    os.remove(out["path"])
    # kept over a restart
    assert rt._data()["ledger"]["days"]

    # one day for the history tab: the totals and the energy per hour, counted by HomeEMS
    today = dt_util.now().date().isoformat()
    await ws.send_json({"id": 2, "type": f"{DOMAIN}/day", "day": today})
    msg = await ws.receive_json()
    r = msg["result"]
    hour = dt_util.now().hour
    assert msg["success"] and r["source"] == "ems" and r["first"] == today and r["data"]["imp"] > 0
    assert abs(sum(r["data"]["hours"]["imp"]) - r["data"]["imp"]) < 1e-6 and r["data"]["hours"]["imp"][hour] > 0
    assert any(x["name"] == "Washer" for x in r["devices"])
    # devices removed later keep their name (kept in the ledger); one removed before names were kept has none
    assert any(v["name"] == "Washer" for v in rt.ledger.names.values())
    rt.ledger.names["01OLDPLUG"] = {"name": "Old plug", "kind": "monitor"}
    rt.ledger.days[today]["dev"].update({"01OLDPLUG": 1.0, "01M9TH64ZCT5BSDFMVNE92G6V8": 0.5})
    await ws.send_json({"id": 5, "type": f"{DOMAIN}/day", "day": today})
    devs = {x["id"]: x for x in (await ws.receive_json())["result"]["devices"]}
    assert devs["01OLDPLUG"]["name"] == "Old plug" and devs["01OLDPLUG"]["removed"]
    assert devs["01M9TH64ZCT5BSDFMVNE92G6V8"]["name"] is None and not any(x["removed"] for k, x in devs.items() if not k.startswith("01"))
    await ws.send_json({"id": 6, "type": f"{DOMAIN}/report"})
    dev = (await ws.receive_json())["result"]["data"]["dev"]
    assert dev["Old plug"] == 1.0 and "Removed device" in dev and not any(k.startswith("01") for k in dev)
    assert rt._data()["ledger"]["names"]["01OLDPLUG"]["name"] == "Old plug"
    # a day without anything: no data, no error
    await ws.send_json({"id": 7, "type": f"{DOMAIN}/day", "day": "2001-01-01"})
    msg = await ws.receive_json()
    assert msg["success"] and msg["result"]["data"] is None and msg["result"]["source"] is None
    # the power over the day: no recorder in the test, so HomeEMS's own quarters
    rt.history.append({"s": time.time() // 900 * 900 - 900, "grid": 500.0, "bat": -200.0, "solar": 300.0, "loads": {}})
    await ws.send_json({"id": 8, "type": f"{DOMAIN}/day_power", "day": dt_util.as_local(dt_util.utc_from_timestamp(rt.history[-1]["s"])).date().isoformat()})
    msg = await ws.receive_json()
    pw = msg["result"]
    assert msg["success"] and pw["step"] == 900 and pw["grid"][-1] == 500.0 and pw["use"][-1] == 1000.0 and len(pw["t"]) == len(pw["sol"])
    # the hours are saved apart
    await rt._save_days(force=True)
    assert today in await rt.day_store.async_load()


async def test_negative_prices_limit_the_panels(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """At an export price below zero the inverter's power limit follows the grid to zero (only with control on);
    at an import price below zero the panels go off; the binary sensor shows it."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    writes = async_mock_service(hass, "number", "set_value")
    hass.states.async_set("number.pv_limit", "4000", {"unit_of_measurement": "W", "min": 0, "max": 4000, "step": 1})
    rt.conf = {**rt.conf, "pv_limit_entity": "number.pv_limit", "pv_peak_w": 4000}
    for ch in rt.chargers.values():
        rt.update_charger(ch.subentry_id, mode="off")  # a car that waits for the sun would get to see it first
    rt.import_price, rt.export_price = 0.20, -0.05
    assert rt.negative_price_now()
    now = time.time()
    for k in range(4):
        await rt._control_solar(now + 10 * k, -1500.0, 0.0)
    assert rt.limiter.state == "limit" and not writes  # shadow mode: decided, not written
    rt.active = True
    await rt._control_solar(now + 60, -1500.0, 0.0)
    assert writes and float(writes[-1].data["value"]) < 4000
    assert rt.solar_limit_info()["state"] == "limit"
    rt.import_price = -0.01
    await rt._control_solar(now + 80, 300.0, 0.0)
    assert float(writes[-1].data["value"]) == 0 and rt.limiter.state == "off"
    hass.states.async_set("number.pv_limit", "0", {"unit_of_measurement": "W", "min": 0, "max": 4000, "step": 1})
    rt.import_price, rt.export_price = 0.25, 0.05
    await rt._control_solar(now + 100, 300.0, 0.0)
    assert float(writes[-1].data["value"]) == 4000 and rt.limiter.state == "free" and not rt.negative_price_now()
    # a switch: off at an import price below zero
    switches = async_mock_service(hass, "switch", "turn_off")
    hass.states.async_set("switch.inverter", "on")
    rt.conf = {**rt.conf, "pv_limit_entity": "switch.inverter"}
    rt.limiter = type(rt.limiter)()
    rt.import_price = -0.01
    await rt._control_solar(now + 500, 300.0, 0.0)
    assert switches and switches[-1].data["entity_id"] == "switch.inverter"
    attrs = hass.states.get(_entity(hass, "negative_price")).attributes
    assert "next_start" in attrs
    # shadow mode: the panels get their power back
    ons = async_mock_service(hass, "switch", "turn_on")
    hass.states.async_set("switch.inverter", "off")
    assert rt.pv_limited
    await rt.async_set_active(False)
    assert ons and ons[-1].data["entity_id"] == "switch.inverter" and rt.pv_limited  # sent, not yet shown
    hass.states.async_set("switch.inverter", "on")
    await rt._release_solar()
    assert not rt.pv_limited  # given back once the inverter shows it


async def test_solar_limit_given_back_and_left_alone(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """A limit of HomeEMS's own is given back when it stops or loses the meter; a limit someone else set stays."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    writes = async_mock_service(hass, "number", "set_value")
    attrs = {"unit_of_measurement": "W", "min": 0, "max": 4000, "step": 1}
    hass.states.async_set("number.pv_limit", "2500", attrs)  # set by the user or the grid operator
    rt.conf = {**rt.conf, "pv_limit_entity": "number.pv_limit", "pv_peak_w": 4000}
    rt.active = True
    rt.import_price, rt.export_price = 0.25, 0.05
    now = time.time()
    await rt._control_solar(now, -1500.0, 0.0)
    assert not writes and not rt.pv_limited  # free: not ours to change
    rt.import_price = -0.01
    await rt._control_solar(now + 10, 300.0, 0.0)
    assert float(writes[-1].data["value"]) == 0 and rt.pv_limited
    hass.states.async_set("number.pv_limit", "0", attrs)
    await rt._safe_state()  # the meter went quiet
    # back to the limit it had before ours (the user's 2500 W), not to the maximum; given back once the inverter shows it
    assert float(writes[-1].data["value"]) == 2500 and rt.pv_limited
    hass.states.async_set("number.pv_limit", "2500", attrs)
    await rt._release_solar()
    assert not rt.pv_limited
    n = len(writes)
    hass.states.async_set("number.pv_limit", "4000", attrs)
    await rt._control_solar(now + 20, 300.0, 0.0)  # still negative: limited again (from the full 4000 W now)
    hass.states.async_set("number.pv_limit", "0", attrs)
    assert len(writes) == n + 1 and rt.pv_limited
    await rt.async_stop()
    pv = [w for w in writes if w.data["entity_id"] == "number.pv_limit"]
    assert float(pv[-1].data["value"]) == 4000  # what it had before this limit
    # the charger is not let loose at its maximum on unload (review point 5): at most what it had
    assert float([w for w in writes if w.data["entity_id"] == "number.charger_current"][-1].data["value"]) < 16


async def test_net_metering_ending_notice(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """In the month before net metering ends a notice asks to check the export compensation and costs; in the
    Netherlands it ends by law on 1 January 2027 when no date is set."""
    from homeassistant.helpers import issue_registry as ir

    from custom_components.homeems.adapters.sources import net_metering_end
    from custom_components.homeems.core.tariff import FixedTariff, NetMetering

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    hass.config.country = "NL"
    assert net_metering_end(hass, {"net_metering": True}) == "2027-01-01"
    assert net_metering_end(hass, {"net_metering_end": "2028-01-01"}) == "2028-01-01"
    hass.config.country = "BE"
    assert net_metering_end(hass, {}) is None
    end = time.time() + 20 * 86400
    rt.tariff = FixedTariff(normal_price=0.3, export_price=0.05, export_cost=0.1, net_metering=NetMetering(True, end))
    rt.export_price_nonet = -0.05
    info = rt.net_metering_info()
    assert info["active"] and 19 <= info["days"] <= 20
    rt._net_metering_issue()
    assert (DOMAIN, f"{entry.entry_id}_net_metering_ending") in ir.async_get(hass).issues
    rt.tariff = FixedTariff(normal_price=0.3)
    rt._net_metering_issue()
    assert (DOMAIN, f"{entry.entry_id}_net_metering_ending") not in ir.async_get(hass).issues


async def test_surplus_load_with_the_battery_bridging(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """A surplus load runs on a little too little sun when the battery is full and allowed to help; a discharging
    battery never counts as surplus (behind a cloud the load stops)."""
    from custom_components.homeems.parts.common import FlexRuntime

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    bat = rt.battery
    load = next(iter(rt.loads.values()), None)
    if load is None:  # the test entry has no controlled load: make one like a heater on a switch
        from unittest.mock import MagicMock
        adapter = MagicMock()
        adapter.power_w.return_value = 0.0
        adapter.is_on.return_value = False
        load = FlexRuntime("heater", "Heater", {"use_solar_surplus": True, "rated_power_w": 700, "surplus_delay_s": 60,
                                                 "battery_bridge_w": 250}, adapter, "switched")
    rt.active = True
    bat.mode = "auto"
    hass.states.async_set("sensor.bat_soc", "100")
    await hass.async_block_till_done()
    rt._rest_surplus_kwh = lambda now: 3.0
    now = time.time()
    rt._bat_shown_w = 0.0
    assert not rt._surplus_state(now, load, -500.0)  # 500 W delivered, 700 W needed: within the battery's help
    assert rt._surplus_state(now + 70, load, -500.0) and load.bridge.state == "bridging"
    # the battery now supplies the 200 W: the load keeps running, and the battery may discharge for it
    rt._bat_shown_w = -200.0
    assert rt._surplus_state(now + 80, load, 0.0)
    # without the battery's help a discharging battery is not surplus: the load stops after the delay
    load.conf = {**load.conf, "battery_bridge_w": 0}
    rt._surplus_state(now + 100, load, 0.0)
    assert not rt._surplus_state(now + 200, load, 0.0)
    # all it takes comes from the battery (nothing from the grid, no sun): that is no surplus either
    adapter.power_w.return_value, adapter.is_on.return_value, rt._bat_shown_w = 700.0, True, -700.0
    load.surplus_active = True
    rt._surplus_state(now + 300, load, 0.0)
    assert not rt._surplus_state(now + 400, load, 0.0)


async def test_solar_forecast_needs_a_solar_sensor(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """Without a sensor for what the panels make, the house use learned from the meter already holds any sun:
    the forecast is left out of the plan (else counted twice, or sun the meter never sees), with a notice."""
    from homeassistant.helpers import issue_registry as ir

    from custom_components.homeems.core.solar import SolarForecast

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    fc = SolarForecast([[(time.time(), time.time() + 3600, 1000.0)]])
    iid = f"{entry.entry_id}_solar_forecast_unused"
    rt.conf = {k: v for k, v in rt.conf.items() if k != "solar_power_entity"}
    assert not rt._usable_solar(fc).available
    assert ir.async_get(hass).async_get_issue("homeems", iid)
    rt.conf = {**rt.conf, "solar_power_entity": "sensor.solar"}
    assert rt._usable_solar(fc) is fc
    assert ir.async_get(hass).async_get_issue("homeems", iid) is None


async def test_fast_meters_on_battery_and_solar(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """A fast meter on the battery and on the solar panels: the slow meter stays the base, the fast one adds what
    changed since that slow value was measured."""
    e = MockConfigEntry(
        domain=DOMAIN, title="HomeEMS",
        options={**OPTIONS, "solar_power_entity": "sensor.solar", "solar_fast_power_entity": "sensor.solar_fast",
                 "solar_delay_s": 0, "solar_fast_delay_s": 0},
        subentries_data=[ConfigSubentryData(subentry_type="battery", title="Battery", unique_id=None, data={
            **BATTERY, "battery_fast_power_entity": "sensor.bat_plug", "battery_fast_invert": True,
            "battery_delay_s": 0, "battery_fast_delay_s": 0})],
    )
    e.add_to_hass(hass)
    freezer.move_to("2026-12-07 19:59:00+00:00")  # the sensors report before the start, on the test clock
    hass.states.async_set("sensor.solar", "2000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.solar_fast", "2000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.bat_plug", "0", {"unit_of_measurement": "W"})
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    bat = rt.battery
    assert bat.adapter.channel is not None and rt.solar_channel is not None
    assert "sensor.bat_plug" in rt._watched_entities() and "sensor.solar_fast" in rt._watched_entities()
    assert rt.solar_w() == 2000 and bat.adapter.measured_power() == 0

    # the fast meters move; the slow ones have not reported yet
    freezer.tick(timedelta(seconds=2))
    hass.states.async_set("sensor.solar_fast", "3100", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.bat_plug", "1500", {"unit_of_measurement": "W"})  # the plug sees 1500 W going out
    await hass.async_block_till_done()
    rt._sample(time.time())
    assert rt.solar_w() == 3100
    assert bat.adapter.measured_power() == -1500  # discharging, as the plug meter is inverted
    # the overview shows the meter chosen per value under Display; the control keeps the combined value
    live = rt.live_power()
    assert (live["solar_w"], live["battery_w"]) == (3100, -1500)
    rt.conf.update({"display_solar": "accurate", "display_battery": "accurate"})
    live = rt.live_power()
    assert (live["solar_w"], live["battery_w"]) == (2000, 0)
    rt.conf.update({"display_solar": "fast", "display_battery": "accurate"})  # each its own
    live = rt.live_power()
    assert (live["solar_w"], live["battery_w"]) == (3100, 0)
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.solar_fast", "3000", {"unit_of_measurement": "W"})  # the fast meter's own value
    await hass.async_block_till_done()
    rt._sample(time.time())
    live = rt.live_power()
    assert live["solar_w"] == 3000 and rt.solar_w() == 3000 and live["grid_w"] == rt.grid_w  # no fast grid meter
    # the house follows the meters chosen for it (hybrid: the control's values), whatever the overview shows
    rt.conf["house_meters"] = "combined"
    hybrid = max(0.0, rt.grid_w + rt.solar_w() - bat.adapter.reading().power_w)
    assert live["house_w"] == hybrid
    rt.conf["display_solar"] = "accurate"
    live = rt.live_power()
    assert live["solar_w"] == 2000 and live["house_w"] == hybrid
    rt.conf["house_meters"] = "accurate"  # only the slow meters: the overview adds up again
    live = rt.live_power()
    assert live["house_w"] == max(0.0, live["grid_w"] + 2000 - 0)
    rt.conf["house_meters"] = "fast"
    assert rt.live_power()["house_w"] == max(0.0, rt.grid_w + 3000 - bat.adapter.reading().power_w)
    # the measured past follows the same choice; the savings keep the control's values
    h = rt._hist
    t0, s0 = h["t"], h["solar"]
    rt.conf["house_meters"] = "accurate"
    rt._record(time.time(), 10.0, rt.grid_w, bat.adapter.reading().power_w)
    assert h["t"] - t0 == 10 and h["solar"] - s0 == 2000 * 10
    rt.conf.pop("house_meters")
    for key in ("display_solar", "display_battery"):
        rt.conf.pop(key)
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.solar_fast", "3100", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    rt._sample(time.time())

    # the slow meters catch up: no double counting
    freezer.tick(timedelta(seconds=5))
    hass.states.async_set("sensor.solar", "3100", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.bat_power", "-1500", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    rt._sample(time.time())
    assert rt.solar_w() == 3100 and bat.adapter.measured_power() == -1500


async def test_battery_reaction_test(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """The reaction test steps the battery and reads on its fast meter how long it takes to follow; only with a fast
    meter; the advice goes into the battery's settings on request."""
    from custom_components.homeems.core.response_test import ResponseRefused
    from custom_components.homeems.websocket import plan_payload

    e = MockConfigEntry(
        domain=DOMAIN, title="HomeEMS", options=OPTIONS,
        subentries_data=[ConfigSubentryData(subentry_type="battery", title="Battery", unique_id=None, data={
            **BATTERY, "battery_fast_power_entity": "sensor.bat_plug", "battery_delay_s": 0, "battery_fast_delay_s": 0})],
    )
    e.add_to_hass(hass)
    freezer.move_to("2026-12-07 19:59:00+00:00")
    hass.states.async_set("sensor.bat_plug", "0", {"unit_of_measurement": "W"})
    await _setup(hass, e, freezer)
    async_mock_service(hass, "number", "set_value")
    rt = e.runtime_data
    with pytest.raises(ResponseRefused) as err:
        rt.start_response_test("battery")
    assert err.value.reason == "shadow"
    await hass.services.async_call("switch", "turn_on", {"entity_id": _entity(hass, "control_active")}, blocking=True)
    rt.start_response_test("battery")
    with pytest.raises(ResponseRefused):
        rt.start_response_test("battery")  # one at a time
    bat = rt.battery
    history = []  # the plug meter follows the setpoint 3 s later
    for _ in range(240):
        freezer.tick(timedelta(seconds=1))
        _set_states(hass)
        now = time.time()
        history.append((now, bat.setpoint_w))
        lagged = next((w for t, w in reversed(history) if t <= now - 3), 0.0)
        hass.states.async_set("sensor.bat_plug", str(round(lagged)), {"unit_of_measurement": "W"})
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        if not rt.response_tests["battery"].running:
            break
    test = rt.response_tests["battery"]
    assert test.state == "done", test.as_dict()
    assert [r["label"] for r in test.results] == ["charge", "idle", "discharge", "idle"]
    s = test.summary()
    assert 2 <= s["t90_s"] <= 5 and s["advice_s"] is not None
    data = plan_payload(rt)["response"]["battery"]
    assert data["unavailable"] is None and data["last"]["state"] == "done" and data["running"] is None
    # into the settings
    value = await rt.async_apply_response("battery")
    await hass.async_block_till_done()
    sub = next(iter(e.subentries.values()))
    assert sub.data["response_s"] == value == s["advice_s"]


async def test_reaction_test_needs_a_fast_meter(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    from custom_components.homeems.core.response_test import ResponseRefused

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers))
    assert rt.response_unavailable("battery") == "no_fast_meter"
    assert rt.response_unavailable(ch) == "no_fast_meter"
    with pytest.raises(ResponseRefused) as err:
        rt.start_response_test("battery")
    assert err.value.reason == "no_fast_meter"


async def test_solar_settings_move_to_their_own_subentry(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """An installation from before keeps its solar settings: they move from the hub to a solar panels subentry."""
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={
        **OPTIONS, "solar_power_entity": "sensor.solar", "pv_peak_w": 4200, "solar_scale": 0.8})
    e.add_to_hass(hass)
    hass.states.async_set("sensor.solar", "1500", {"unit_of_measurement": "W"})
    await _setup(hass, e, freezer)
    subs = [s for s in e.subentries.values() if s.subentry_type == "solar"]
    assert len(subs) == 1
    assert subs[0].data["solar_power_entity"] == "sensor.solar" and subs[0].data["pv_peak_w"] == 4200
    assert "solar_power_entity" not in e.options and "pv_peak_w" not in e.options
    rt = e.runtime_data
    assert rt.conf["solar_power_entity"] == "sensor.solar" and rt.conf["solar_scale"] == 0.8 and rt.solar_w() == 1500


async def test_fast_meter_jump_controls_at_once(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """With a fast grid meter, a jump in the house's use is answered between the ticks, in one step."""
    e = MockConfigEntry(
        domain=DOMAIN, title="HomeEMS",
        options={**OPTIONS, "grid_fast_power_entity": "sensor.grid_fast", "grid_fast_delay_s": 0, "grid_delay_s": 0},
        subentries_data=[ConfigSubentryData(subentry_type="battery", title="Battery", unique_id=None,
                                            data={**BATTERY, "response_s": 1})],
    )
    e.add_to_hass(hass)
    freezer.move_to("2026-12-07 19:59:00+00:00")
    hass.states.async_set("sensor.grid_fast", "500", {"unit_of_measurement": "W"})
    await _setup(hass, e, freezer)
    writes = async_mock_service(hass, "number", "set_value")
    await hass.services.async_call("select", "select_option", {"entity_id": _entity(hass, "battery_mode"), "option": "zero_grid"}, blocking=True)
    await hass.services.async_call("switch", "turn_on", {"entity_id": _entity(hass, "control_active")}, blocking=True)
    rt = e.runtime_data
    for _ in range(30):  # settle at zero first: the battery follows its setpoint
        freezer.tick(timedelta(seconds=1))
        _set_states(hass, grid_w=500 + rt.battery.setpoint_w)
        hass.states.async_set("sensor.grid_fast", str(500 + rt.battery.setpoint_w), {"unit_of_measurement": "W"})
        hass.states.async_set("sensor.bat_power", str(rt.battery.setpoint_w), {"unit_of_measurement": "W"})
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    before = rt.battery.setpoint_w
    assert rt.battery.pi.config.fast_step_w == 300 and abs(500 + before) < 60
    # the kettle: +1200 W on the fast meter, a fraction of a second after the tick
    freezer.tick(timedelta(seconds=0.4))
    writes.clear()
    ticks = rt.fast_ticks
    hass.states.async_set("sensor.grid_fast", str(1700 + before), {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    assert rt.fast_ticks == ticks + 1
    assert rt.battery.setpoint_w == pytest.approx(before - 1200, abs=60)
    assert any(c.data["entity_id"] == "number.bat_setpoint" for c in writes)
    # the oscillation guard pauses the fast step; the dashboard says so
    rt.battery.tuner.fast_ok = False
    rt._apply_gains()
    assert rt.battery.pi.config.fast_step_w == 0 and rt.tuning_info()["battery"]["fast_step"] == "paused"
    rt.battery.tuner.fast_ok = True
    rt._apply_gains()
    assert rt.battery.pi.config.fast_step_w == 300
    # a small change waits for the next tick
    freezer.tick(timedelta(seconds=0.4))
    hass.states.async_set("sensor.grid_fast", str(1800 + before), {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    assert rt.fast_ticks == ticks + 1


async def test_three_phases_battery_and_charger_room(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """3×25 A: a battery on one phase gets that phase's room, not three times it; a three-phase one all three. A
    one-phase charger without phase meters: the rest of the house spread evenly, its own current on its phase."""
    e = MockConfigEntry(
        domain=DOMAIN, title="HomeEMS", options={**OPTIONS, "phases": 3},
        subentries_data=[
            ConfigSubentryData(subentry_type="battery", title="Battery", data={**BATTERY, "battery_phase": 1},
                               unique_id=None),
            ConfigSubentryData(subentry_type="ev_charger", title="Driveway", data=CHARGER, unique_id=None),
        ],
    )
    e.add_to_hass(hass)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    phase_i = [20.0, 20.0, 20.0]
    assert rt._battery_headroom_w(phase_i) == pytest.approx(4 * 230)  # 24 - 20 A on L1 only
    rt.battery.conf["battery_phase"] = "0"
    assert rt._battery_headroom_w(phase_i) == pytest.approx(4 * 230 * 3)
    rt.battery.conf["battery_phase"] = 1
    # 16 A car on L1 plus 4 kW house: grid 7.7 kW. Free on L1 = 24 - (house 4 kW / 3 phases) = 18.2 A
    ch = next(iter(rt.chargers.values()))
    from custom_components.homeems.core.measurement import SignalBuffer

    own = SignalBuffer()
    own.add(0.0, 3680.0)
    buf, ch.power_buffer = ch.power_buffer, own
    try:
        rt.grid_w = 7680.0
        rt.phases_measured = False
        rt.conf["phase_estimate"] = "even"  # chosen: the loads are known to be balanced
        free = rt._free_for_charger(time.time(), ch, rt.grid.phase_currents_from_power(7680.0, 230))
        assert free == pytest.approx(24 - 4000 / (3 * 230), abs=0.2)  # was 24 - (11.1 - 16) = 28.9 A
        # the default, safe: the 4 kW of the house may all be on L1 with the car
        rt.conf["phase_estimate"] = "worst_case"
        from unittest.mock import patch
        with patch.object(ch.adapter, "power_w", return_value=3680.0), \
                patch.object(rt.battery.adapter, "reading", return_value=replace(rt.battery.adapter.reading(), power_w=0.0)):
            now = time.time()
            free = rt._free_for_charger(now, ch, rt._phase_currents(now, 7680.0))
        assert free == pytest.approx(24 - 4000 / 230, abs=0.2)
    finally:
        ch.power_buffer = buf


async def test_charging_paused_by_hand(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """The pause switch stops charging whatever the mode; resuming charges on in the mode that was chosen."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers.values()))
    await hass.services.async_call("select", "select_option", {"entity_id": _entity(hass, "ev_mode"), "option": "fast"},
                                   blocking=True)
    pause = _entity(hass, "ev_paused")

    async def tick() -> None:
        freezer.tick(timedelta(seconds=1))
        _set_states(hass, grid_w=300)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    for _ in range(3):
        await tick()
    assert ch.wanted_a > 0
    await hass.services.async_call("switch", "turn_on", {"entity_id": pause}, blocking=True)
    await tick()
    assert ch.paused and ch.wanted_a == 0 and ch.reason == "paused" and ch.mode == "fast"
    assert hass.states.get(pause).state == "on"
    await hass.services.async_call("switch", "turn_off", {"entity_id": pause}, blocking=True)
    await tick()
    assert not ch.paused and ch.wanted_a > 0


async def test_car_starting_is_not_taken_for_another_load(hass: HomeAssistant, entry: MockConfigEntry,
                                                          freezer: FrozenDateTimeFactory) -> None:
    """The car starts: the phase meter (fast) shows +15 A before the charger's own meter (every few seconds). That
    rise is the car, up to the current it may take: no safety cut. One the charger's meter does not confirm is
    another load, and after the grace time it counts."""
    from custom_components.homeems.core.measurement import SignalBuffer
    from custom_components.homeems.parts.common import CHARGER_RISE_GRACE_S

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers.values()))
    buf, ch.power_buffer = ch.power_buffer, SignalBuffer()
    try:
        ch.controller.current_a = 16.0
        rt.phases_measured = True
        t0 = 1000.0
        ch.raise_t = t0  # HomeEMS just sent it 16 A: a rise now may be the car (not without such a command)
        ch.power_buffer.add(t0, 0.0)  # the charger's meter: nothing yet
        assert rt._free_for_charger(t0 + 1, ch, [2.0]) == pytest.approx(22.0)
        # the car starts: 2 + 15 A on the phase, the charger still says 0 W
        v = rt._free_for_charger(t0 + 2, ch, [17.0])

        assert v == pytest.approx(22.0)
        # the charger's meter shows it: the same room
        ch.power_buffer.add(t0 + 5, 15 * 230.0)
        assert rt._free_for_charger(t0 + 5.5, ch, [17.0]) == pytest.approx(22.0)
        # now a kettle: +9 A the charger's meter does not show; at most the room up to its 16 A counts as the car,
        # and only for the grace time
        assert rt._free_for_charger(t0 + 6, ch, [17.0]) == pytest.approx(22.0)  # (the reading describes this now)
        assert rt._free_for_charger(t0 + 7, ch, [26.0]) == pytest.approx(24 - 26 + 15 + 1)
        later = t0 + 7 + max(CHARGER_RISE_GRACE_S, 2 * ch.controller.config.response_s) + 1
        assert rt._free_for_charger(later, ch, [26.0]) == pytest.approx(24 - 26 + 15)
    finally:
        ch.power_buffer = buf


async def test_car_start_read_halfway_is_not_another_load(hass: HomeAssistant, entry: MockConfigEntry,
                                                           freezer: FrozenDateTimeFactory) -> None:
    """The charger's meter reads the car halfway its start (384 W of 3.4 kW): the rest of the rise is still the car,
    no safety cut (it stopped the charge one second after the start)."""
    from custom_components.homeems.core.measurement import SignalBuffer

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers.values()))
    buf, ch.power_buffer = ch.power_buffer, SignalBuffer()
    try:
        ch.controller.current_a = 16.0
        rt.phases_measured = True
        t0 = 1000.0
        ch.raise_t = t0  # HomeEMS just sent it 16 A: a rise now may be the car (not without such a command)
        ch.power_buffer.add(t0, 0.0)
        assert rt._free_for_charger(t0 + 1, ch, [2.0]) == pytest.approx(22.0)
        assert rt._free_for_charger(t0 + 2, ch, [8.0]) == pytest.approx(22.0)  # starting
        ch.power_buffer.add(t0 + 2.5, 384.0)  # a reading halfway: 1.7 A
        assert rt._free_for_charger(t0 + 3, ch, [17.0]) == pytest.approx(22.0)
        assert rt._free_for_charger(t0 + 4, ch, [17.0]) == pytest.approx(22.0)
        ch.power_buffer.add(t0 + 7.5, 15 * 230.0)  # the next reading shows all of it: steady again
        assert rt._free_for_charger(t0 + 8, ch, [17.0]) == pytest.approx(22.0)
    finally:
        ch.power_buffer = buf


async def test_planned_quarter_is_not_stopped_by_a_new_plan(hass: HomeAssistant, entry: MockConfigEntry,
                                                             freezer: FrozenDateTimeFactory) -> None:
    """Charging in a planned quarter: a new plan halfway that no longer has this quarter lets it finish the quarter."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers.values()))
    ch.mode, ch.priority_kwh, ch.charge_on, ch.paused = "smart", 0.0, False, False
    ch.adapter.connected = lambda: True
    ch.adapter.power_w = lambda: 3600.0
    ch.was_connected = True
    t0 = dt_util.now().timestamp()
    from custom_components.homeems.parts.common import HOLD_SETTLE_S
    # just plugged in (or just started): the inputs still come in, a plan made then is not held
    ch.session_start = t0 - 10
    ch.plan_power = [(t0 - 100, t0 + 800, 3600.0)]
    await rt._control_charger(t0, ch, 0.0, [0.0, 0.0, 0.0], 0.0)
    assert ch.reason == "planned" and ch.slot_hold is None
    # charging a while: a planned quarter is held
    ch.session_start = rt._start_t = t0 - HOLD_SETTLE_S - 1
    await rt._control_charger(t0, ch, 0.0, [0.0, 0.0, 0.0], 0.0)
    assert ch.reason == "planned" and ch.wanted_a > 0 and ch.slot_hold is not None
    ch.plan_power = []  # replanned: this quarter dropped
    await rt._control_charger(t0 + 60, ch, 0.0, [0.0, 0.0, 0.0], 0.0)
    assert ch.reason == "planned" and ch.wanted_a > 0
    await rt._control_charger(t0 + 801, ch, 0.0, [0.0, 0.0, 0.0], 0.0)  # the quarter is over
    assert ch.reason != "planned" and ch.slot_hold is None


async def test_price_forecast_through_plan_and_payload(hass: HomeAssistant, entry: MockConfigEntry,
                                                       freezer: FrozenDateTimeFactory) -> None:
    """Too few days of prices: no forecast, the plan stays on the known prices. With enough: the predicted price
    follows the known ones without a gap, only the cars plan there, and the dashboard gets it marked as predicted."""
    from custom_components.homeems.websocket import plan_payload

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    assert not rt.plan.ahead and plan_payload(rt)["ahead"] == []
    assert plan_payload(rt)["price_forecast"]["ready"] is False
    # ten days of prices seen before: cheap at night
    now = dt_util.now().timestamp()
    start = (now // 3600 - 240) * 3600
    rt.price_fc["imp"].learn([(start + i * 3600, start + (i + 1) * 3600,
                               0.10 if 1 <= dt_util.as_local(dt_util.utc_from_timestamp(start + i * 3600)).hour < 5 else 0.35)
                              for i in range(240)], now)
    await rt.async_plan()
    t = rt.tariff
    assert t.forecast_from is not None and abs(t.forecast_from - rt.plan.slots[-1].end) < 1
    assert rt.plan.ahead and rt.plan.ahead[0].start == rt.plan.slots[-1].end  # no gap at the border
    assert all(s.predicted is not None and s.import_price >= s.predicted for s in rt.plan.ahead)
    assert rt.plan.battery is None or len(rt.plan.battery.dispatch) == len(rt.plan.slots)
    pay = plan_payload(rt)
    assert pay["ahead"] and all(a["ip"] in (0.10, 0.35) for a in pay["ahead"])
    # the grid out there: the house and what the cars plan, less the sun (no battery plan beyond the known prices)
    assert all(abs(a["grid"] - (a["house"] + sum(a["loads"].values()) - (a["solar"] or 0))) < 2 for a in pay["ahead"])
    assert pay["price_forecast"]["ready"] is True and pay["price_forecast"]["from"] == int(t.forecast_from * 1000)
    for ev in rt.plan.ev.values():
        assert len(ev.power_by_slot) == len(rt.plan.slots) + len(rt.plan.ahead)
    # switched off: only the known prices again
    rt.conf["price_predict_h"] = 0
    await rt.async_plan()
    assert not rt.plan.ahead and rt.tariff.forecast_from is None


async def test_charging_carries_on_after_a_restart(hass: HomeAssistant, entry: MockConfigEntry,
                                                   freezer: FrozenDateTimeFactory) -> None:
    """A car charging at 16 A when HomeEMS is reloaded: no pause for the start delay, it carries on at 16 A."""
    await _setup(hass, entry, freezer)
    await hass.services.async_call("select", "select_option", {"entity_id": _entity(hass, "ev_mode"), "option": "fast"},
                                   blocking=True)

    def charging() -> None:
        hass.states.async_set("sensor.grid_power", "4000", {"unit_of_measurement": "W", "device_class": "power"})
        hass.states.async_set("number.charger_current", "16", {"min": 0, "max": 16})
        hass.states.async_set("sensor.charger_power", "3600", {"unit_of_measurement": "W"})

    charging()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    ch = next(iter(entry.runtime_data.chargers.values()))
    assert ch.mode == "fast"
    for _ in range(5):
        freezer.tick(timedelta(seconds=1))
        charging()
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert ch.current_a == 16  # never 0 (a pause) in between


async def test_charger_waits_as_long_as_it_reacts(hass: HomeAssistant, entry: MockConfigEntry,
                                                  freezer: FrozenDateTimeFactory) -> None:
    """The control learns how long the charger's meter takes to show a step and waits at least that long."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers.values()))
    base = ch.base_response_s
    ch.reaction.samples = [8.0, 9.0, 9.0]
    rt._learn_reaction(time.time(), ch, None)
    assert ch.controller.config.response_s == max(base, 10.0)
    rt.self_tuning = False
    rt._learn_reaction(time.time(), ch, None)
    assert ch.controller.config.response_s == base


async def test_battery_charges_first_the_car_gets_the_rest(hass: HomeAssistant, entry: MockConfigEntry,
                                                            freezer: FrozenDateTimeFactory) -> None:
    """Charging the battery by hand on a full connection: the charger leaves the room the battery still wants (the
    default), and takes it back once the battery does charge. Not in fast mode, nor with the setting off."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers.values()))
    await hass.services.async_call("select", "select_option", {"entity_id": _entity(hass, "ev_mode"), "option": "normal"},
                                   blocking=True)
    await hass.services.async_call("select", "select_option", {"entity_id": _entity(hass, "battery_mode"), "option": "charge"},
                                   blocking=True)
    freezer.tick(timedelta(seconds=1))
    _set_states(hass, grid_w=4000)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert rt.battery.decision.reason == "manual_charge"
    assert rt.battery.want_w == 2000  # its full power, whatever the room now
    # discharging (supplying the house): never "charging less than it wants because of the connection"
    await hass.services.async_call("select", "select_option", {"entity_id": _entity(hass, "battery_mode"), "option": "zero_grid"},
                                   blocking=True)
    freezer.tick(timedelta(seconds=1))
    _set_states(hass, grid_w=4000)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert rt.battery.want_w == 0 and rt.battery.setpoint_w < -50 and not rt.battery.grid_capped
    await hass.services.async_call("select", "select_option", {"entity_id": _entity(hass, "battery_mode"), "option": "charge"},
                                   blocking=True)
    freezer.tick(timedelta(seconds=1))
    _set_states(hass, grid_w=4000)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    now = time.time()
    phase_i = rt._phase_currents(now, rt.grid_w)
    room = rt._free_room(now, ch, phase_i)
    assert abs(rt._free_for_charger(now, ch, phase_i) - (room - 2000 / 230)) < 0.01
    # the battery charges: nothing left to reserve
    hass.states.async_set("sensor.bat_power", "2000", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    assert abs(rt._free_for_charger(now, ch, phase_i) - room) < 0.01
    hass.states.async_set("sensor.bat_power", "0", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    ch.mode = "fast"  # the car first, as asked
    assert rt._free_for_charger(now, ch, phase_i) == room
    # the plan found that the car misses its goal otherwise: first too, but only while it charges to a goal
    ch.mode = "smart"
    assert rt._free_for_charger(now, ch, phase_i) < room
    rt.plan.car_first = {ch.subentry_id}
    assert rt._free_for_charger(now, ch, phase_i) == room
    ch.mode = "normal"
    assert rt._free_for_charger(now, ch, phase_i) < room
    rt.plan.car_first = set()
    rt.conf["battery_first"] = False
    assert rt._free_for_charger(now, ch, phase_i) == room
    # with an order set, the battery above every car is the battery first; a car above it goes first
    rt.conf["battery_first"] = True
    rt.conf["surplus_order"] = [ch.subentry_id, "battery"]
    assert not rt.battery_first() and rt._free_for_charger(now, ch, phase_i) == room
    rt.conf["surplus_order"] = ["battery", ch.subentry_id]
    assert rt.battery_first()
    # the order of a full connection set apart: the sun to the battery first, the grid room to the car first
    assert rt.grid_order() == ["battery", ch.subentry_id]  # unset: as the solar surplus
    rt.set_grid_order([ch.subentry_id, "battery", "gone"])
    assert entry.options["grid_order"] == [ch.subentry_id, "battery"] and rt.surplus_order()[0] == "battery"
    assert rt._grid_before_battery(ch.subentry_id) and not rt.battery_first()
    assert rt._free_for_charger(now, ch, phase_i) == room
    assert rt.grid_order_info()["custom"] and [i["kind"] for i in rt.grid_order_info()["order"]] == ["ev_charger", "battery"]
    rt.set_grid_order(None)  # back to following the solar surplus
    assert "grid_order" not in entry.options and rt.battery_first()
    assert abs(rt._free_for_charger(now, ch, phase_i) - (room - 2000 / 230)) < 0.01


async def test_charging_on_past_an_estimated_target(hass: HomeAssistant, entry: MockConfigEntry,
                                                    freezer: FrozenDateTimeFactory) -> None:
    """The estimate says the target is reached, but it may be off: "charge on anyway" charges at full power until
    the car itself takes nothing any more while offered current; then it switches itself off."""
    from custom_components.homeems.parts.common import CHARGE_ON_DONE_S

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    sid, ch = next(iter(rt.chargers.items()))
    rt.update_charger(sid, manual_soc=95, target_soc=80)
    sw = _entity(hass, "ev_charge_on")

    async def tick(power: str = "0") -> None:
        freezer.tick(timedelta(seconds=1))
        _set_states(hass, grid_w=300)
        hass.states.async_set("sensor.charger_power", power, {"unit_of_measurement": "W"})
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    await tick()
    assert ch.reason == "target_reached" and ch.wanted_a == 0
    await hass.services.async_call("switch", "turn_on", {"entity_id": sw}, blocking=True)
    await tick()
    assert ch.charge_on and ch.reason == "charge_on" and ch.wanted_a == ch.controller.limits.max_current_a
    # the car still takes power: it goes on
    ch.controller.current_a = ch.current_a = 16.0
    ch.controller.last_change_t = 0.0
    ch.charge_on_idle_s = CHARGE_ON_DONE_S + 10
    await tick("3500")
    assert ch.charge_on and ch.charge_on_idle_s == 0
    # offered current, but the car takes nothing for long enough: full, charging on ends
    ch.charge_on_idle_s = CHARGE_ON_DONE_S - 0.5
    await tick("0")
    await tick("0")
    assert not ch.charge_on and ch.reason == "target_reached"
    assert hass.states.get(sw).state == "off"


async def test_each_tag_is_a_car_with_its_own_state_of_charge(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Two cars at one charger, told apart by the tag they charge with: each counts only its own energy."""
    car = {"vehicle_tag_entity": "select.goe_trx", "ev_charge_efficiency": 1.0}
    e = MockConfigEntry(
        domain=DOMAIN, title="HomeEMS", options=OPTIONS,
        subentries_data=[
            ConfigSubentryData(subentry_type="ev_charger", title="Driveway", data=CHARGER, unique_id=None),
            ConfigSubentryData(subentry_type="vehicle", title="Tesla", unique_id=None,
                               data={**car, "name": "Tesla", "vehicle_tag": ["1", "3"], "ev_capacity_kwh": 50}),
            ConfigSubentryData(subentry_type="vehicle", title="Leaf", unique_id=None,
                               data={**car, "name": "Leaf", "vehicle_tag": "2", "ev_capacity_kwh": 40}),
        ],
    )
    e.add_to_hass(hass)
    hass.states.async_set("select.goe_trx", "null")
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    tesla, leaf = (next(v for v in rt.vehicles.values() if v.name == n) for n in ("Tesla", "Leaf"))
    assert tesla.charger_id == leaf.charger_id == ch.subentry_id  # one charger: no need to name it

    async def tick(tag: str, kwh: float) -> None:
        freezer.tick(timedelta(seconds=1))
        _set_states(hass, grid_w=300)
        hass.states.async_set("select.goe_trx", tag)
        hass.states.async_set("sensor.charger_energy", str(kwh), {"unit_of_measurement": "kWh"})
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    await tick("1", 1000)
    assert ch.car is tesla and ch.soc is tesla.soc
    rt.update_vehicle(tesla.subentry_id, manual_soc=40)
    await tick("1", 1005)  # 5 kWh into the Tesla
    assert tesla.soc.soc == pytest.approx(50.0)
    await tick("2", 1005)
    assert ch.car is leaf
    rt.update_vehicle(leaf.subentry_id, manual_soc=60)
    await tick("2", 1009)  # 4 kWh into the Leaf
    assert leaf.soc.soc == pytest.approx(70.0)
    assert tesla.soc.soc == pytest.approx(50.0)  # the Tesla counts none of it
    await tick("1", 1010)
    assert ch.car is tesla and tesla.soc.soc == pytest.approx(52.0)
    # its own sensor, the charger's payload
    ent = next(x.entity_id for x in er.async_entries_for_config_entry(er.async_get(hass), e.entry_id)
               if x.translation_key == "vehicle_soc" and x.config_subentry_id == tesla.subentry_id)
    assert float(hass.states.get(ent).state) == pytest.approx(52.0)
    assert ch.energy_needed_kwh() == pytest.approx((ch.target_soc - 52.0) / 100 * 50 / 1.0)
    # a car with two tags (cards): either one is that car; the tag now is shown with its car, or as not linked
    from custom_components.homeems.websocket import _tag_info
    await tick("2", 1010)
    await tick("3", 1010)
    assert ch.car is tesla
    assert _tag_info(rt, ch) == {"tag_entity": "select.goe_trx", "tag": "3", "tag_car": "Tesla"}
    await tick("4", 1010)
    assert ch.car is tesla and _tag_info(rt, ch)["tag_car"] is None and _tag_info(rt, ch)["tag"] == "4"
    # for the charging report per car: each car with its tags and its charger (by the setpoint entity)
    from custom_components.homeems.websocket import vehicles_payload
    setpoint = next(x.entity_id for x in er.async_entries_for_config_entry(er.async_get(hass), e.entry_id)
                    if x.translation_key == "ev_current_setpoint")
    cars = {v["name"]: v for v in vehicles_payload(rt)}
    assert cars["Tesla"]["tags"] == [str(t) for t in tesla.tags] and "3" in cars["Tesla"]["tags"]
    assert cars["Tesla"]["charger"] == cars["Leaf"]["charger"] == setpoint


async def test_solar_learning_battery_sun_room_and_solar_savings(hass: HomeAssistant, entry: MockConfigEntry,
                                                                   freezer: FrozenDateTimeFactory) -> None:
    """The forecast is corrected by what the panels made, the battery keeps its room for the sun before a car
    without solar priority, and the savings count the panels as well."""
    from custom_components.homeems.core.solar import SolarForecast

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    rt.conf = {**rt.conf, "solar_power_entity": "sensor.solar"}
    now = time.time()
    for k in range(7):  # a week: the panels make 30 % more than forecast
        for q in range(16):
            rt.solar_learner.observe(f"2020-01-0{k + 1}", now - (8 - k) * 86400 + q * 900, 1000.0, 1300.0)
    fc = rt._prepare_solar(SolarForecast([[(now + 86400, now + 90000, 1000.0)]], names=["A"]), now)
    assert abs(fc.mean_power(now + 86400, now + 87300) - 1300.0) < 1.0
    assert abs(rt._solar_raw.mean_power(now + 86400, now + 87300) - 1000.0) < 1e-6
    assert rt.tuning_info()["solar"]["days"] == 7
    rt.conf["solar_learn"] = False
    fc = rt._prepare_solar(SolarForecast([[(now + 86400, now + 90000, 1000.0)]]), now)
    assert fc.mean_power(now + 86400, now + 87300) == 1000.0
    # the home battery's room for the sun: nothing while control is off
    assert rt._battery_sun_room(time.time(), 0.0) == 0.0
    # the savings: the panels too
    rt.import_price, rt.export_price = 0.30, 0.05
    before_s = rt.savings_solar
    hass.states.async_set("sensor.solar", "2000", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    rt._bookkeeping(now, 3600.0, -500.0, 1000.0)
    assert abs(rt.savings_solar - before_s - (0.5 * 0.30 + 1.5 * 0.05)) < 1e-3
    assert abs(rt.savings_total - rt.savings_battery - rt.savings_solar) < 1e-9


async def test_debug_view(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """With the debug tab on: every sensor with its value and problems, the flow, the control and a log."""
    import json
    import logging

    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={**OPTIONS, "debug_tab": True}, subentries_data=[
        ConfigSubentryData(subentry_type="battery", title="Battery", data=BATTERY, unique_id=None),
        ConfigSubentryData(subentry_type="ev_charger", title="Driveway", data=CHARGER, unique_id=None),
    ])
    e.add_to_hass(hass)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    assert rt.debug is not None
    from unittest.mock import MagicMock

    from custom_components.homeems.websocket import ws_debug

    conn = MagicMock()
    ws_debug(hass, conn, {"id": 1, "type": "homeems/debug", "entry_id": e.entry_id})
    assert conn.send_result.called, conn.send_error.call_args
    data = json.loads(json.dumps(conn.send_result.call_args[0][1]))
    ents = {r["entity"]: r for r in data["sensors"]}
    grid = next(r for r in data["sensors"] if r["key"] == "grid_power_entity")
    assert grid["meter"] == "slow" and grid["measures"] == "power" and grid["value"] is not None and not grid["issues"]
    assert data["nodes"]["grid"]["value"] is not None and "battery" in data["nodes"]
    assert data["control"]["battery"]["pi_config"]["kp"] > 0 and data["control"]["chargers"][0]["name"] == "Driveway"
    # a sensor that goes away: a problem, and a change in the log
    hass.states.async_set(grid["entity"], "unavailable")
    await hass.async_block_till_done()
    rt.debug._tick_t = 0
    rt.debug.tick(time.time())
    logging.getLogger("custom_components.homeems.runtime").warning("something to see")
    data = rt.debug.payload()
    row = next(r for r in data["sensors"] if r["entity"] == grid["entity"])
    assert any(i["code"] == "unavailable" for i in row["issues"])
    assert any(l.get("event") and grid["entity"] in l["msg"] for l in data["log"])
    assert any(l["msg"] == "something to see" and l["src"] == "runtime" for l in data["log"])
    assert ents  # every entity of the settings is listed
    # off: no debug data, and the handler is gone after unloading
    assert await hass.config_entries.async_unload(e.entry_id)
    assert rt.debug.handler is None


async def test_manual_soc_forgotten_after_unplugging(hass: HomeAssistant, entry: MockConfigEntry,
                                                     freezer: FrozenDateTimeFactory) -> None:
    """A state of charge entered by hand holds (and goes on with the charged energy) while the car stays plugged in;
    a minute after unplugging it is forgotten, so the energy target counts again. A flicker does not forget it."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    sid, ch = next(iter(rt.chargers.items()))
    plugged = {"v": True}
    ch.adapter.connected = lambda: plugged["v"]

    async def tick(seconds: int = 1, energy: str = "1000") -> None:
        freezer.tick(timedelta(seconds=seconds))
        _set_states(hass, grid_w=300)
        hass.states.async_set("sensor.charger_energy", energy, {"unit_of_measurement": "kWh"})
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    await tick()
    rt.update_charger(sid, manual_soc=40)
    await tick(energy="1005")  # 5 kWh into a 50 kWh car
    assert ch.soc.soc == pytest.approx(40 + 5 * ch.soc.efficiency / 50 * 100)
    plugged["v"] = False
    await tick(10)
    plugged["v"] = True  # the plug sensor flickered
    await tick()
    assert ch.soc.soc is not None
    plugged["v"] = False
    for _ in range(7):
        await tick(10)
    assert ch.soc.soc is None and not ch.soc.manual_anchor


async def test_battery_holds_while_a_car_starts_or_stops(hass: HomeAssistant, entry: MockConfigEntry,
                                                        freezer: FrozenDateTimeFactory) -> None:
    """The car stops: the grid meter shows it at once, the charger's slower meter later. The battery leaves the car
    to the grid, so for a moment it would see 3 kW too little import and swing to full discharge (seen in a real
    home: ±3.5 kW swings). It holds until the charger settled, then follows the house again."""
    from custom_components.homeems.const import DEFAULTS

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    bat = rt.battery
    await hass.services.async_call("select", "select_option", {"entity_id": _entity(hass, "battery_mode"),
                                                               "option": "zero_grid"}, blocking=True)
    await hass.services.async_call("switch", "turn_on", {"entity_id": _entity(hass, "control_active")}, blocking=True)

    async def tick(grid: int, car: str) -> None:
        freezer.tick(timedelta(seconds=1))
        _set_states(hass, grid_w=grid)
        hass.states.async_set("sensor.charger_power", car, {"unit_of_measurement": "W"})
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    for _ in range(20):  # the car charges 3300 W, the house 500 W covered by the battery: the grid shows the car
        await tick(3300, "3300")
    before = bat.setpoint_w
    await tick(0, "3300")  # the car stopped: the grid meter shows it, the charger's meter not yet
    await tick(0, "0")  # now it does: its power jumped
    assert bat.setpoint_w == before and rt._charger_settling(time.time())
    for _ in range(int(DEFAULTS["tune_charger_settle_s"]) + 1):
        await tick(0, "0")
    assert not rt._charger_settling(time.time())
    await tick(500, "0")
    assert bat.setpoint_w < before  # follows the house again


async def test_push_notifications_per_person_and_tag(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """A tag linked to persons: each hears of plugging in, unplugging and power changes as they chose, with the car."""
    from custom_components.homeems.websocket import notify_payload

    car = {"vehicle_tag_entity": "select.goe_trx", "ev_charge_efficiency": 1.0}
    e = MockConfigEntry(
        domain=DOMAIN, title="HomeEMS", options=OPTIONS,
        subentries_data=[
            ConfigSubentryData(subentry_type="ev_charger", title="Driveway", data=CHARGER, unique_id=None),
            ConfigSubentryData(subentry_type="vehicle", title="Tesla", unique_id=None,
                               data={**car, "name": "Tesla", "vehicle_tag": ["1"], "ev_capacity_kwh": 50}),
        ],
    )
    e.add_to_hass(hass)
    hass.states.async_set("select.goe_trx", "null")
    hass.states.async_set("person.anna", "home", {"friendly_name": "Anna", "user_id": "u-anna", "device_trackers": []})
    hass.states.async_set("person.bob", "home", {"friendly_name": "Bob", "user_id": "u-bob", "device_trackers": []})
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    sent: list[dict] = []

    async def _capture(call) -> None:
        sent.append(dict(call.data))

    hass.services.async_register("notify", "mobile_app_anna", _capture)
    rt.notifier.phones = lambda person: ["mobile_app_anna"] if person == "person.anna" else []
    n = rt.notifier
    n.link(ch.subentry_id, "1", "person.anna", True)
    n.link(ch.subentry_id, "1", "person.bob", True)
    n.set_prefs("person.anna", ch.subentry_id, "1", ["connect", "disconnect", "power"])
    with pytest.raises(ValueError):
        n.set_prefs("person.anna", ch.subentry_id, "9", ["connect"])  # not linked to her
    # the dashboard: the tag with its car, both persons, and what Anna chose
    data = notify_payload(rt, "u-anna")
    row = next(t for t in data["chargers"][0]["tags"] if t["tag"] == "1")
    assert data["me"] == "person.anna" and row == {"tag": "1", "car": "Tesla", "linked": True, "mine": ["connect", "disconnect", "power"]}
    # nobody sees who else has a tag, or what they chose
    import json as _json
    bob = notify_payload(rt, "u-bob")
    assert bob["chargers"][0]["tags"][0]["mine"] == [] and "person.anna" not in _json.dumps(bob) and "Anna" not in _json.dumps(bob)

    t = time.time() + 100
    ch.connected, ch.current_a, ch.session_kwh = False, 0.0, 0.0
    rt._notify_charger(t, ch)
    ch.connected = True
    rt._notify_charger(t + 1, ch)  # plugged in, no tag yet: nothing
    hass.states.async_set("select.goe_trx", "1")
    rt._notify_charger(t + 5, ch)
    await hass.async_block_till_done()
    assert len(sent) == 1 and "Tesla (tag 1)" in sent[0]["message"] and "Driveway" in sent[0]["title"]
    ch.current_a = 10.0
    rt._notify_charger(t + 10, ch)
    rt._notify_charger(t + 30, ch)  # not steady long enough yet
    await hass.async_block_till_done()
    assert len(sent) == 1
    rt._notify_charger(t + 80, ch)
    await hass.async_block_till_done()
    assert len(sent) == 2 and "10 A" in sent[1]["message"] and "Tesla" in sent[1]["message"]
    ch.session_kwh, ch.session_cost = 4.25, 1.2
    ch.connected = False
    hass.states.async_set("select.goe_trx", "null")
    rt._notify_charger(t + 90, ch)
    await hass.async_block_till_done()
    assert len(sent) == 3 and "4.2 kWh" in sent[2]["message"] and "Tesla" in sent[2]["message"] and "unplugged" in sent[2]["message"]
    # unlinking oneself takes one's choices with it; the others stay
    n.link(ch.subentry_id, "1", "person.anna", False)
    n.link(ch.subentry_id, "2", "person.anna", True)
    assert "person.anna" not in n.tag_people[f"{ch.subentry_id}|1"] and f"{ch.subentry_id}|1" not in n.prefs["person.anna"]
    assert rt._data()["notify"]["tag_people"] == {f"{ch.subentry_id}|1": ["person.bob"], f"{ch.subentry_id}|2": ["person.anna"]}


async def test_autoconf_reported_and_kept(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """The learned delays, the meters' deviation and the house choice are shown (Insights, debug) and kept."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    info = rt.tuning_info()["autoconf"]
    assert info["auto_delays"] is True and info["house_setting"] == "auto" and info["house_meters"] == "fast"
    from custom_components.homeems.core.autoconf import LagLearner

    rt._autoconf(time.time())  # a step runs without errors (it never stops the control, so call it directly)
    rt._autoconf(time.time() + 61)
    assert rt.house_judge.buckets
    rt.lag_learners["grid"] = learner = LagLearner(1.0)
    t_vote = time.time()
    learner.votes.extend([(t_vote, 4.0)] * 6)  # votes carry their time (they expire)
    learner.steady_rows.append((1.0, 1000.0, 1050.0))
    data = rt._data()["autoconf"]
    assert all(v["votes"] == [[t_vote, 4.0]] * 6 and v["steady"] for v in data["lags"].values())
    info = rt.autoconf_info()
    assert all(v["learned"] == 4.0 and v["deviation"]["pct"] == 5.0 for v in info["delays"].values())


def test_house_meters_default_fast_and_old_choice_kept() -> None:
    """The house is computed from the fast meters by default; a choice an older version stored as ``display_house``
    is taken over, but a newer explicit choice wins."""
    from custom_components.homeems.const import DEFAULTS, with_old_choices

    assert DEFAULTS["house_meters"] == "auto"
    assert with_old_choices({"display_house": "accurate"})["house_meters"] == "accurate"
    assert with_old_choices({"display_house": "accurate", "house_meters": "combined"})["house_meters"] == "combined"
    assert "house_meters" not in with_old_choices({"display_house": "nonsense"})


async def test_a_planned_start_is_switched_on_early_and_shown_as_starting(hass: HomeAssistant, entry: MockConfigEntry,
                                                                          freezer: FrozenDateTimeFactory) -> None:
    """The next planned quarter begins in a moment: the charger is switched on that much earlier (the time a start
    takes, learned), shown as starting until the car draws power, and how long that took is learned."""
    from custom_components.homeems.parts.common import START_LAG_DEFAULT_S
    from custom_components.homeems.websocket import plan_payload

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers.values()))
    ch.mode, ch.priority_kwh, ch.charge_on, ch.paused, ch.price_cap = "smart", 0.0, False, False, 0.0
    power = {"w": 0.0}
    ch.adapter.connected = lambda: True
    ch.adapter.power_w = lambda: power["w"]
    ch.was_connected = True
    rt.active = True

    async def apply(amps, force=False):
        return True
    ch.adapter.async_apply = apply
    t0 = dt_util.now().timestamp()
    ch.session_start = rt._start_t = t0 - 3600
    ch.controller.config.start_delay_s = 60.0
    q = t0 + 300  # the planned quarter
    ch.plan_power = [(q, q + 900, 3600.0)]
    await rt._control_charger(t0, ch, 0.0, [0.0, 0.0, 0.0], 0.0)
    assert ch.wanted_a == 0 and not rt.charger_starting(ch)
    # within the start's lead before the quarter: switched on now, at once (no start delay for a planned start)
    t1 = q - START_LAG_DEFAULT_S + 2
    await rt._control_charger(t1, ch, 0.0, [0.0, 0.0, 0.0], 0.0)
    assert ch.reason == "planned" and ch.wanted_a > 0 and ch.current_a >= ch.controller.limits.min_current_a
    assert ch.start_sent_t is not None and rt.charger_starting(ch)
    pay = next(c for c in plan_payload(rt)["chargers"] if c["id"] == ch.subentry_id)
    assert pay["starting"] is True and pay["starting_since"] is not None
    # the car draws power 25 s after the start: no longer starting, the time learned
    power["w"] = 3500.0
    sent = ch.start_sent_t
    await rt._control_charger(sent + 25, ch, 0.0, [15.0, 0.0, 0.0], 0.0)
    assert not rt.charger_starting(ch) and ch.start_sent_t is None and abs(ch.start_lag_s - 25) < 1
    # the next planned start is switched on 25 s early
    assert abs(rt._start_lead_s(ch) - 25) < 1


async def test_a_car_starting_again_by_itself_is_not_another_load(hass: HomeAssistant, entry: MockConfigEntry,
                                                                  freezer: FrozenDateTimeFactory) -> None:
    """The car paused by itself (balancing, its own timer) and starts again on the current it is offered, without
    a new command: the phase meter shows it before the charger's own meter. That rise is the car's (no safety cut
    and no wait after it); long after the car last drew power a rise is another load again."""
    from custom_components.homeems.core.measurement import SignalBuffer
    from custom_components.homeems.parts.common import CAR_RESUME_S, CHARGER_RISE_GRACE_S

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers.values()))
    buf, ch.power_buffer = ch.power_buffer, SignalBuffer()
    try:
        lim = rt.grid.limit_a
        ch.controller.current_a = 16.0
        ch.raise_t = ch.own_ref_t = None  # no higher current sent lately (and nothing seen before this test)
        rt.phases_measured = True
        t0 = 10_000.0
        ch.draw_t = t0 - 60  # it charged a minute ago
        ch.power_buffer.add(t0, 0.0)  # and stopped by itself
        assert rt._free_for_charger(t0 + 1, ch, [3.0]) == pytest.approx(lim - 3)
        # it starts again: +16 A on the phase, the charger's meter still at 0 W
        assert rt._free_for_charger(t0 + 2, ch, [19.0]) == pytest.approx(lim - 3)
        # the same long after it last drew power: another load
        ch.draw_t = t0 - CAR_RESUME_S - 10
        ch.rise_since = None
        later = t0 + 2 + max(CHARGER_RISE_GRACE_S, 2 * ch.controller.config.response_s) + 5
        ch.power_buffer.add(later - 1, 0.0)
        assert rt._free_for_charger(later, ch, [19.0]) == pytest.approx(lim - 19)
    finally:
        ch.power_buffer = buf


@pytest.mark.parametrize("before", [60, 16, 15, 10, 3, None])
async def test_a_kettle_just_before_the_car_starts(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory,
                                                   before: int | None) -> None:
    """As measured: the car waits for its card on the 11 A it is offered (its meter says 0 W and then nothing more), the
    house takes 8 A more, and ``before`` seconds later the car starts. 22 A on a connection of 25 A is no overload."""
    from custom_components.homeems.core.measurement import SignalBuffer

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers.values()))
    buf, ch.power_buffer = ch.power_buffer, SignalBuffer()
    delay, rt.grid_accurate.delay = rt.grid_accurate.delay, 1.0
    try:
        ch.controller.current_a, ch.controller.over_since = 11.0, None
        ch.controller.config.response_s = 7.7
        ch.raise_t = ch.own_ref_t = ch.rise_since = None
        rt.phases_measured = True
        t0 = 10_000.0
        ch.draw_t = t0 - 10
        ch.power_buffer.add(t0 - 60, 11 * 230.0)
        ch.power_buffer.add(t0 - 5, 0.0)  # it stopped: the last thing the charger's meter said
        start = t0 + 200
        for k in range(-200, 12):
            now = start + k + 0.5
            if k == 0:
                ch.power_buffer.add(start + 0.05, 1052.0)
            if k == 2:
                ch.power_buffer.add(start + 2.2, 2273.0)
            house = 11.0 if before is not None and k >= -before else 3.0
            car = 0.0 if k < 0 else 8.0 if k == 0 else 11.0
            free = rt._free_for_charger(now, ch, [house + car])
            new = ch.controller.step(now, free_a=free, wanted_a=11.0, charger_a_measured=None)
            assert new == 11.0, (k, free)
        # a real overload is still cut: the house goes up while the car charges
        for k in range(12, 40):
            ch.power_buffer.add(start + k, 11 * 230.0)
            new = ch.controller.step(start + k + 0.5, free_a=rt._free_for_charger(start + k + 0.5, ch, [31.0]), wanted_a=11.0)
        assert new == 0.0
    finally:
        ch.power_buffer, rt.grid_accurate.delay = buf, delay


def _sun_load(key: str, watts: float, on: bool = False):
    """A device on the solar surplus, like a heater on a switch."""
    from unittest.mock import MagicMock
    from custom_components.homeems.parts.common import FlexRuntime
    adapter = MagicMock()
    adapter.power_w.return_value = watts if on else 0.0
    adapter.is_on.return_value = on
    adapter.is_switch = True
    return FlexRuntime(key, key.title(), {"use_solar_surplus": True, "rated_power_w": watts, "surplus_delay_s": 60,
                                          "battery_bridge_w": 0}, adapter, "switched")


async def test_the_order_of_the_solar_surplus(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """Without an order the old way (cars with solar priority, the battery, devices); with one the surplus is handed
    out in that order, saved without a reload, and a device added later finds its place."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    car = next(iter(rt.chargers))
    rt.loads["heater"] = _sun_load("heater", 700)
    rt.loads["freezer"] = _sun_load("freezer", 300)
    assert rt.surplus_order() == [car, "battery", "heater", "freezer"]
    assert rt._share_sun(time.time(), -1500.0, 1000.0) is None  # no order: each goes by the meter
    rt._battery_sun_room = lambda now, w: 1500.0  # the battery could take 1.5 kW more
    # the freezer first, then the battery, the heater last; the car (left out) keeps its default place
    rt.set_surplus_order(["freezer", "battery", "heater", "gone"])
    await hass.async_block_till_done()
    assert entry.runtime_data is rt and entry.state is ConfigEntryState.LOADED  # no reload
    assert entry.options["surplus_order"] == ["freezer", "battery", "heater"]
    assert rt.surplus_order() == [car, "freezer", "battery", "heater"]
    info = rt.surplus_order_info()
    assert info["custom"] and [i["kind"] for i in info["order"]] == ["ev_charger", "switched", "battery", "switched"]
    # 1.5 kW to the grid and 1 kW into the battery: 2.5 kW of sun to share (the car is not plugged in)
    rt.chargers[car].connected = False
    avail = rt._share_sun(time.time(), -1500.0, 1000.0)
    assert avail["freezer"] == 2500.0  # first: all of it
    assert avail["battery"] == 2200.0  # the freezer takes its 300 W
    assert avail["heater"] == 0.0  # the battery takes what it charges (1 kW) and its room (1.5 kW): nothing left
    # the heater before the battery: it gets the sun the battery would take
    rt.set_surplus_order(["heater", "freezer", "battery"])
    await hass.async_block_till_done()
    avail = rt._share_sun(time.time(), -1500.0, 1000.0)
    assert avail["heater"] == 2500.0 and avail["freezer"] == 1800.0 and avail["battery"] == 1500.0
    rt._bat_shown_w = 1000.0
    load = rt.loads["heater"]
    rt._sun_avail = avail
    assert not rt._surplus_state(time.time(), load, -1500.0)  # enough, but waits its delay
    assert rt._surplus_state(time.time() + 61, load, -1500.0)
    # back to the default
    rt.set_surplus_order(None)
    await hass.async_block_till_done()
    assert "surplus_order" not in entry.options and not rt.surplus_order_info()["custom"]
    # the plan: a car after the battery has no solar priority any more, a device before every car is planned first
    rt.set_surplus_order(["heater", "battery", car])
    await hass.async_block_till_done()
    assert rt.surplus_order() == ["heater", "freezer", "battery", car]  # the freezer (not placed) after the heater
    assert not rt._sun_before_battery(car) and rt._sun_before_cars("heater") and rt._sun_before_cars("freezer")


async def test_a_climate_turned_on_and_off_and_a_set_temperature_number(hass: HomeAssistant) -> None:
    """A heater as a climate entity switched on (heat) and off; a set temperature as a number entity."""
    from pytest_homeassistant_custom_component.common import async_mock_service
    from custom_components.homeems.adapters.flexload import FlexLoadAdapter
    hvac = async_mock_service(hass, "climate", "set_hvac_mode")
    hass.states.async_set("climate.heater", "off", {"hvac_modes": ["off", "heat"]})
    heater = FlexLoadAdapter(hass, {"control_entity": "climate.heater", "flex_control": "switch"})
    assert heater.is_on() is False
    await heater.async_switch(True)
    await heater.async_switch(False)
    assert [c.data["hvac_mode"] for c in hvac] == ["heat", "off"]
    hass.states.async_set("climate.heater", "heat", {"hvac_modes": ["off", "heat"]})
    assert heater.is_on() is True
    value = async_mock_service(hass, "number", "set_value")
    hass.states.async_set("number.boiler_setpoint", "50", {"min": 30, "max": 65, "step": 1})
    boiler = FlexLoadAdapter(hass, {"control_entity": "number.boiler_setpoint", "flex_control": "thermostat"})
    assert boiler.device_setpoint() == 50.0
    await boiler.async_set_temperature(70.4)
    assert value[-1].data == {"entity_id": "number.boiler_setpoint", "value": 65}


def _soc(ch, soc: float) -> None:
    """The car's state of charge, as an anchor with nothing charged since."""
    est = ch.soc
    est.anchor_soc, est.anchor_t, est.integrated_kwh, est.gap_kwh = soc, time.time(), 0.0, 0.0
    est.anchor_meter_kwh = est.last_meter_kwh


async def test_the_sun_goes_past_a_full_car_and_a_disabled_device(hass: HomeAssistant, entry: MockConfigEntry,
                                                                  freezer: FrozenDateTimeFactory) -> None:
    """TODO P1-3: a smart car at its 80 % target (16 A, one phase) claimed 3680 W of sun, and a device switched off
    for HomeEMS claimed its 1000 W: both claim nothing now, and the next one in the order gets the surplus. A
    discharging battery is no sun to hand out."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    car = next(iter(rt.chargers))
    ch = rt.chargers[car]
    rt.loads["heater"] = _sun_load("heater", 1000)
    rt.loads["freezer"] = _sun_load("freezer", 300)
    rt._battery_sun_room = lambda now, w: 0.0
    rt.set_surplus_order([car, "heater", "freezer", "battery"])
    await hass.async_block_till_done()
    ch.connected, ch.paused, ch.mode, ch.charge_on = True, False, "smart", False
    ch.target_soc, ch.goal_source = 80.0, "fixed"
    _soc(ch, 80.0)
    now = time.time()
    assert rt._sun_claim(now, car, 5000.0, 0.0) == 0.0  # at its target: nothing
    rt.loads["heater"].enabled = False
    assert rt._sun_claim(now, "heater", 5000.0, 0.0) == 0.0  # switched off for HomeEMS: nothing
    avail = rt._share_sun(now, -1500.0, 0.0)
    assert avail[car] == 1500.0 and avail["heater"] == 1500.0 and avail["freezer"] == 1500.0
    # below its target it claims again, and charging on by hand overrides the target
    _soc(ch, 60.0)
    assert rt._sun_claim(now, car, 5000.0, 0.0) > 0
    _soc(ch, 80.0)
    ch.charge_on = True
    assert rt._sun_claim(now, car, 5000.0, 0.0) > 0
    ch.charge_on = False
    # an unavailable device (or charger) claims nothing either
    rt.loads["heater"].enabled = True
    rt.loads["heater"].adapter.available.return_value = False
    assert rt._sun_claim(now, "heater", 5000.0, 0.0) == 0.0
    # the battery discharging 2 kW into the grid: that export is not sun
    avail = rt._share_sun(now, -1500.0, -2000.0)
    assert avail[car] == 0.0 or avail[car] < 0


async def test_a_charging_smart_car_is_counted_once(hass: HomeAssistant, entry: MockConfigEntry,
                                                    freezer: FrozenDateTimeFactory) -> None:
    """TODO P1-3: a smart car already charging 2.3 kW (max 10 A, one phase) with 3 kW exported: the pool is 5.3 kW,
    the car takes its 2.3 kW of it, and the device after it still finds the 3 kW."""
    from unittest.mock import patch

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    car = next(iter(rt.chargers))
    ch = rt.chargers[car]
    rt.loads["heater"] = _sun_load("heater", 1000)
    rt.set_surplus_order([car, "heater"])
    await hass.async_block_till_done()
    ch.connected, ch.paused, ch.mode, ch.charge_on = True, False, "smart", False
    ch.target_soc, ch.goal_source = 80.0, "fixed"
    _soc(ch, 50.0)
    ch.controller.limits.max_current_a = 10.0
    with patch.object(ch.adapter, "power_w", return_value=2300.0), patch.object(rt, "charger_ratio", return_value=1.0):
        avail = rt._share_sun(time.time(), -3000.0, 0.0)
    assert car in rt._sun_counted
    assert avail[car] == 5300.0 and avail["heater"] == pytest.approx(5300.0 - 10 * rt._voltage())


async def test_the_handover_gives_back_only_what_homeems_changed(hass: HomeAssistant, entry: MockConfigEntry,
                                                                  freezer: FrozenDateTimeFactory) -> None:
    """TODO P1-4: HomeEMS stops: a thermostat it changed goes back to the setpoint it had before (not to a comfort
    value of HomeEMS'); one set by hand since is left alone; one HomeEMS never wrote is not touched."""
    from unittest.mock import AsyncMock, MagicMock
    from custom_components.homeems.parts.common import FlexRuntime

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data

    def thermo(key, device_setpoint, written, before, restored=False):
        a = MagicMock()
        a.is_switch = False
        a.available.return_value = True
        a.device_setpoint.return_value = device_setpoint
        a.comfort_from_entity.return_value = None
        a.async_set_temperature = AsyncMock()
        load = FlexRuntime(key, key, {"comfort_temperature": 20.0, "boost_offset": 1.0, "eco_offset": 1.0,
                                      "hysteresis": 0.5}, a, "heating", comfort=20.0)
        load.written_target, load.before_target, load.restored = written, before, restored
        return load

    ours = thermo("ours", 21.0, 21.0, 19.0)
    by_hand = thermo("hand", 23.0, 21.0, 19.0)
    never = thermo("never", 22.0, None, None, restored=True)
    rt.loads.update({"ours": ours, "hand": by_hand, "never": never})
    await rt._restore_thermostats()
    ours.adapter.async_set_temperature.assert_awaited_once()
    assert ours.adapter.async_set_temperature.await_args.args[0] == 19.0
    by_hand.adapter.async_set_temperature.assert_not_awaited()
    never.adapter.async_set_temperature.assert_not_awaited()
    assert ours.restored and by_hand.restored and ours.before_target is None


async def test_a_higher_setpoint_that_would_start_the_device_needs_room(hass: HomeAssistant, entry: MockConfigEntry,
                                                                         freezer: FrozenDateTimeFactory) -> None:
    """TODO P1-4: a boost setpoint above the room temperature starts the heat pump: without room on the connection
    for its power it is not written ("no_room"); with room, or when it already runs, it is."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from custom_components.homeems.core.flexload import LEVEL_BOOST, ThermalSettings
    from custom_components.homeems.parts.common import FlexRuntime

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    a = MagicMock()
    a.is_switch = False
    a.available.return_value = True
    a.is_on.return_value = False
    a.device_setpoint.return_value = 20.0
    a.setpoint_for.side_effect = lambda v, lo, hi: v
    a.async_set_temperature = AsyncMock()
    load = FlexRuntime("hp", "hp", {"setpoint_interval_min": 0}, a, "heating", comfort=20.0)
    load.level, load.enabled, load.restored = LEVEL_BOOST, True, True
    settings = ThermalSettings("heating", 20.0, boost_offset=1.5)
    rt.active = True
    now = time.time()
    with patch.object(rt, "_load_fits", return_value=False):
        await rt._control_thermostat(now, load, settings)
    assert load.reason == "no_room" and not a.async_set_temperature.await_count
    a.is_on.return_value = True  # already running: the higher setpoint starts nothing
    with patch.object(rt, "_load_fits", return_value=False):
        await rt._control_thermostat(now, load, settings)
    assert a.async_set_temperature.await_args.args[0] == 21.5 and load.before_target == 20.0


async def test_the_panel_uses_the_cards_already_loaded(hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch) -> None:
    """Loaded as a script beside the module, the file would run twice: two stores, two sets of listeners."""
    from custom_components.homeems import frontend  # noqa: PLC0415

    class Http:
        async def async_register_static_paths(self, paths) -> None:
            pass

    loaded: list[str] = []
    monkeypatch.setattr(hass, "http", Http())
    monkeypatch.setattr(frontend, "add_extra_js_url", lambda _hass, url: loaded.append(url))
    await frontend.async_register_card(hass)
    panel = hass.data["frontend_panels"][DOMAIN].config["_panel_custom"]
    assert "js_url" not in panel
    assert panel["module_url"] in loaded and "homeems-cards.js?v=" in panel["module_url"]
