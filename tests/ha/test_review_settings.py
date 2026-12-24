"""Settings, presets, the cards' data and adapters: faults found in the review, and the price periods in the setup."""

from __future__ import annotations

import json
import time
from types import MappingProxyType
from unittest.mock import MagicMock

from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData, section
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homeems.adapters.battery import BatteryAdapter
from custom_components.homeems.adapters.sources import build_tariff
from custom_components.homeems.const import DOMAIN
from custom_components.homeems.presets import suggestions
from custom_components.homeems.websocket import _hide_calendar, _plan_answer, plan_payload


@pytest.fixture(autouse=True)
def _recorder(recorder_mock, enable_custom_integrations):
    yield


BAT = {"soc_entity": "sensor.soc", "setpoint_entity": "number.sp", "capacity_kwh": 10}
CH = {"current_entity": "number.amp", "ev_capacity_kwh": 60}


def _sub(kind: str, title: str, data: dict, sid: str) -> ConfigSubentry:
    return ConfigSubentry(data=MappingProxyType({"name": title, **data}), subentry_type=kind, title=title, unique_id=None, subentry_id=sid)


async def _make(hass: HomeAssistant, subs=(), **opts) -> MockConfigEntry:
    hass.states.async_set("sensor.grid", "500", {"unit_of_measurement": "W", "device_class": "power"})
    e = MockConfigEntry(domain=DOMAIN, title="EMS", options={"grid_power_entity": "sensor.grid", "phases": 3, "tariff_type": "fixed", **opts},
                        subentries_data=[s.as_dict() | {"data": dict(s.data)} for s in subs])
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    return e


def _values(schema) -> dict:
    """What the form shows, as the frontend sends it back unchanged."""
    out = {}
    for k, v in schema.schema.items():
        if isinstance(v, section):
            out[str(k)] = _values(v.schema)
            continue
        d = (k.description or {}).get("suggested_value") if isinstance(k.description, dict) else None
        if d is None and callable(k.default):
            d = k.default()
        if d is not None and "undefined" not in repr(d).lower():
            out[str(k)] = d
    return out


async def _reconfigure(hass, e, sid: str, change) -> dict:
    kind = e.subentries[sid].subentry_type
    r = await hass.config_entries.subentries.async_init((e.entry_id, kind), context={"source": "reconfigure", "subentry_id": sid})
    d = _values(r["data_schema"])
    change(d)
    r = await hass.config_entries.subentries.async_configure(r["flow_id"], d)
    await hass.async_block_till_done()
    return r


async def test_a_setting_changed_after_the_order_runs(hass) -> None:
    """Setting the order quietly must not swallow the next change of a device."""
    e = await _make(hass, [_sub("battery", "B", BAT, "b1"), _sub("ev_charger", "C", CH, "c1")])
    e.runtime_data.set_surplus_order(["battery", "c1"])
    e.runtime_data.set_surplus_order(["battery", "c1"])
    await hass.async_block_till_done()
    await _reconfigure(hass, e, "c1", lambda d: d.update(max_current_a=10))
    assert e.runtime_data.chargers["c1"].conf["max_current_a"] == 10


async def test_saving_keeps_what_the_form_does_not_show(hass) -> None:
    e = await _make(hass, [_sub("battery", "B", BAT, "b1"), _sub("ev_charger", "C", {
        **CH, "battery_may_supply": True, "ev_calendar_geocode": True, "ev_calendar_geocode_consent": "2026-01-01"}, "c1")])
    assert (await _reconfigure(hass, e, "c1", lambda d: None))["reason"] == "reconfigure_successful"
    assert e.runtime_data.battery_may_charge_car(e.runtime_data.chargers["c1"])
    assert e.subentries["c1"].data["ev_calendar_geocode_consent"] == "2026-01-01"


async def test_a_new_value_in_the_settings_counts(hass) -> None:
    """A value once changed on the dashboard does not hide the one set later in the settings."""
    e = await _make(hass, [
        _sub("appliance", "H", {"kind": "heating", "flex_control": "thermostat", "control_entity": "climate.x", "comfort_temperature": 20.0,
                                "min_temperature": 15, "max_temperature": 24}, "l1"),
        _sub("appliance", "S", {"kind": "switched", "control_entity": "switch.x", "daily_hours": 4}, "s1"),
        _sub("appliance", "A", {"kind": "program", "actuator": "none", "auto_schedule_when_ready": False}, "a1"), _sub("ev_charger", "C", CH, "c1")])
    await _reconfigure(hass, e, "l1", lambda d: d.update(comfort_temperature=22))
    await _reconfigure(hass, e, "s1", lambda d: d.update(daily_hours=8))
    await _reconfigure(hass, e, "a1", lambda d: d.update(auto_schedule_when_ready=True))
    await _reconfigure(hass, e, "c1", lambda d: d["car"].update(default_target_soc=95))
    rt = e.runtime_data
    assert (rt.loads["l1"].comfort, rt.loads["s1"].daily_hours, rt.appliances["a1"].auto_schedule, rt.chargers["c1"].target_soc) == (22, 8, True, 95)


async def test_repair_notices_and_storage_go_with_the_integration(hass, hass_storage) -> None:
    e = await _make(hass)
    rt = e.runtime_data
    rt.sensor_checks = lambda: [{"check": "grid", "state": "grid_sign", "entity": "sensor.grid", "name": "g"}]
    rt._update_issues()

    def issues() -> list:
        return [i for i in ir.async_get(hass).issues if i[0] == DOMAIN]

    assert issues()
    await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    e.runtime_data._update_issues()
    assert not issues()
    await e.runtime_data._save()
    await hass.config_entries.async_remove(e.entry_id)
    await hass.async_block_till_done()
    assert not [k for k in hass_storage if k.startswith(DOMAIN)]


async def test_a_run_cannot_be_planned_in_the_past(hass) -> None:
    e = await _make(hass, [_sub("appliance", "A", {"kind": "program", "actuator": "none"}, "a1")])
    dev = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, "a1"), e.entry_id)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "schedule_appliance", {"device_id": dev.id, "finish_by": "2020-01-01T08:00:00"},
                                       blocking=True, return_response=True)


async def test_the_power_sensor_of_an_sma_inverter(hass) -> None:
    ce = MockConfigEntry(domain="sma")
    ce.add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(config_entry_id=ce.entry_id, identifiers={("sma", "1")})
    er.async_get(hass).async_get_or_create("sensor", "sma", "123456-6100_0046C200_0", config_entry=ce, device_id=dev.id, suggested_object_id="sma_pv_power")
    assert suggestions(hass, "sma", dev.id, "solar") == {"solar_power_entity": "sensor.sma_pv_power"}


async def test_a_rounded_setpoint_is_not_sent_forever(hass) -> None:
    calls = []

    async def h(call) -> None:
        calls.append(call.data["value"])
        hass.states.async_set("number.p", str(100 * round(call.data["value"] / 100)), {"min": -2000, "max": 2000, "step": 100})

    hass.services.async_register("number", "set_value", h)
    hass.states.async_set("number.p", "0", {"min": -2000, "max": 2000, "step": 100})
    a = BatteryAdapter(hass, {"setpoint_entity": "number.p", "write_min_interval_s": 0})
    for _ in range(10):
        await a.async_set(1250)
    assert len(calls) <= 2


async def test_yesterdays_price_list_is_not_todays(hass) -> None:
    now = time.time()
    hass.states.async_set("sensor.p", "0.2", {"today": [0.1] * 24}, timestamp=now - 5 * 86400)
    t = build_tariff(hass, {"tariff_type": "blocks", "price_entity": "sensor.p", "price_attribute": "today"}, now)
    assert not t.import_blocks


async def test_another_price_sensor_clears_the_old_attribute(hass) -> None:
    d0 = dt_util.start_of_local_day()
    rows = [{"start": d0.replace(hour=h).isoformat(), "value": 0.2} for h in range(24)]
    hass.states.async_set("sensor.old", "0.2", {"prices_a": [0.2] * 24})
    hass.states.async_set("sensor.new", "0.2", {"raw_today": rows})
    e = await _make(hass, tariff_type="blocks", price_entity="sensor.old", price_attribute="prices_a")
    flow = hass.config_entries.options
    r = await flow.async_init(e.entry_id)
    r = await flow.async_configure(r["flow_id"], {"next_step_id": "tariff_type"})
    r = await flow.async_configure(r["flow_id"], {"tariff_type": "blocks"})
    d = _values(r["data_schema"])
    d["price_entity"] = "sensor.new"
    d.pop("price_attribute")
    r = await flow.async_configure(r["flow_id"], d)
    assert r["step_id"] == "tariff_export"
    r = await flow.async_configure(r["flow_id"], _values(r["data_schema"]))
    assert r["type"] is FlowResultType.CREATE_ENTRY and not e.options.get("price_attribute")


async def test_price_periods_in_the_settings(hass) -> None:
    """A tariff with its own periods: a row that is not complete is refused, a good one is kept and used."""
    e = await _make(hass)
    flow = hass.config_entries.options
    r = await flow.async_init(e.entry_id)
    r = await flow.async_configure(r["flow_id"], {"next_step_id": "tariff_type"})
    r = await flow.async_configure(r["flow_id"], {"tariff_type": "periods"})
    assert r["step_id"] == "tariff_periods"
    d = _values(r["data_schema"])
    with pytest.raises(InvalidData):  # a row without its name and end
        await flow.async_configure(r["flow_id"], {**d, "price_periods": [{"start": "07:00", "price": 0.1}]})
    r = await flow.async_configure(r["flow_id"], {**d, "price_periods": [
        {"name": "Off-peak", "start": "00:00", "end": "07:00", "price": 0.10}, {"name": "Day", "start": "07:00", "end": "00:00", "price": 0.30}]})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    t = build_tariff(hass, dict(e.options))
    day = dt_util.start_of_local_day()
    assert t.prices(day.replace(hour=3).timestamp())[0] == pytest.approx(0.10)
    assert t.prices(day.replace(hour=12).timestamp())[0] == pytest.approx(0.30)


async def test_the_plan_is_left_out_when_the_card_has_it(hass, hass_ws_client) -> None:
    e = await _make(hass)
    ws = await hass_ws_client(hass)

    async def ask(n: int, **kw) -> dict:
        await ws.send_json({"id": n, "type": f"{DOMAIN}/plan", **kw})
        return (await ws.receive_json())["result"]

    old = await ask(1)
    assert "rev" not in old and "slots" in old  # a card from before: as it was
    full = await ask(2, have="")
    assert full["rev"] and full["slots"] == old["slots"]
    small = await ask(3, have=full["rev"])
    assert small["rev"] == full["rev"] and not {"slots", "ahead", "history"} & set(small)
    # other measurements: all of it again
    p = plan_payload(e.runtime_data)
    assert "slots" in _plan_answer({**p, "history": [{"s": 1}]}, full["rev"])


def test_an_appointment_only_for_who_may_read_the_calendar() -> None:
    def payload() -> dict:
        return {"chargers": [{"trips_conf": {"ev_calendar": "calendar.family"}, "trip": {
            "at": 1, "km": 40, "title": "Doctor", "location": "Main St", "stops": [{"title": "Doctor", "location": "Main St", "km": 20}]}}],
            "notices": [{"id": "trip_c1", "kind": "trip", "params": {"title": "Doctor", "location": "Main St", "km": 40}}]}

    user = MagicMock(is_admin=False)
    user.permissions.check_entity.return_value = False
    hidden = _hide_calendar(payload(), user)
    assert "Doctor" not in json.dumps(hidden) and "Main St" not in json.dumps(hidden)
    assert hidden["chargers"][0]["trip"]["km"] == 40
    user.permissions.check_entity.return_value = True
    assert _hide_calendar(payload(), user) == payload()
    assert _hide_calendar(payload(), MagicMock(is_admin=True)) == payload()
