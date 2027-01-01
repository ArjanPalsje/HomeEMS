"""Settings, presets, the cards' data and adapters: faults found in the review, and the price periods in the setup."""

from __future__ import annotations

from datetime import timedelta
import json
from pathlib import Path
import time
from types import MappingProxyType
from unittest.mock import MagicMock

from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData, section
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
import voluptuous as vol
import yaml

from custom_components import homeems
from custom_components.homeems import EV_SOC_SCHEMA, EV_TARGET_SCHEMA, SCHEDULE_SCHEMA
from custom_components.homeems.adapters.battery import BatteryAdapter
from custom_components.homeems.adapters.sources import build_tariff
from custom_components.homeems.const import DEFAULTS, DOMAIN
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


V2X = {"v2x_mode": "home", "v2x_setpoint_entity": "number.give", "v2x_power_entity": "sensor.given"}


@pytest.mark.parametrize(("sid", "saved", "opts"), [
    ("v1", {"vehicle_v2x": False, "vehicle_v2x_min_soc": 70}, {}),  # no charger can discharge a car now
    ("b1", {"battery_phase": "2"}, {"phases": 1}),
    ("c1", {"charger_phase": "3"}, {"phases": 1}),
])
async def test_a_setting_not_shown_now_is_kept(hass, sid, saved, opts) -> None:
    """A field that is only in the form with something else set up: saving the form without it keeps its value."""
    data = {"b1": BAT, "c1": CH, "v1": {"ev_capacity_kwh": 60, "vehicle_charger": "c1"}}
    data[sid] = {**data[sid], **saved}
    e = await _make(hass, [_sub("battery", "B", data["b1"], "b1"), _sub("ev_charger", "C", data["c1"], "c1"),
                           _sub("vehicle", "V", data["v1"], "v1")], **opts)
    assert (await _reconfigure(hass, e, sid, lambda d: d.update(name="Other name")))["reason"] == "reconfigure_successful"
    now = e.subentries[sid].data
    assert now["name"] == "Other name" and {k: now.get(k) for k in saved} == saved


async def test_batteries_with_a_phase_kept_still_relieve_a_connection_of_one_phase(hass) -> None:
    """The phase kept from a connection with three of them: on one phase every battery is on that one."""
    hass.states.async_set("sensor.soc", "60", {"unit_of_measurement": "%"})
    two = [_sub("battery", n, {**BAT, "setpoint_entity": f"number.sp{n}", "battery_phase": 2, "max_discharge_w": 1000}, n) for n in ("b1", "b2")]
    for n in ("b1", "b2"):
        hass.states.async_set(f"number.sp{n}", "0", {"unit_of_measurement": "W"})
    e = await _make(hass, two, phases=1)
    assert e.runtime_data.fleet.guard_room_w(0) == 2000
    assert e.subentries["b1"].data["battery_phase"] == 2  # only for as long as there is one phase


async def test_help_for_the_car_is_kept_without_a_charger(hass) -> None:
    e = await _make(hass, [_sub("battery", "B", {**BAT, "battery_charges_car": False}, "b1")])
    await _reconfigure(hass, e, "b1", lambda d: None)
    assert e.subentries["b1"].data.get("battery_charges_car") is False


async def test_a_shown_field_that_was_emptied_stays_empty(hass) -> None:
    e = await _make(hass, [_sub("ev_charger", "C", {**CH, **V2X}, "c1"),
                           _sub("vehicle", "V", {"ev_capacity_kwh": 60, "vehicle_charger": "c1", "vehicle_v2x_min_soc": 70}, "v1")])
    await _reconfigure(hass, e, "v1", lambda d: d.pop("vehicle_v2x_min_soc"))
    assert "vehicle_v2x_min_soc" not in e.subentries["v1"].data and e.subentries["v1"].data["vehicle_v2x"] is True


async def test_a_profile_can_be_saved_after_a_device_it_pauses_was_removed(hass) -> None:
    heat = {"kind": "heating", "flex_control": "thermostat", "comfort_temperature": 20}
    e = await _make(hass, [_sub("appliance", "H1", {**heat, "control_entity": "climate.a"}, "h1"),
                           _sub("appliance", "H2", {**heat, "control_entity": "climate.b"}, "h2"),
                           _sub("profile", "P", {"profile_kind": "away", "profile_pause": ["h1", "h2"]}, "p1")])
    hass.config_entries.async_remove_subentry(e, "h1")
    await hass.async_block_till_done()
    assert (await _reconfigure(hass, e, "p1", lambda d: None))["reason"] == "reconfigure_successful"
    assert e.subentries["p1"].data["profile_pause"] == ["h2"] and e.subentries["p1"].data["profile_kind"] == "away"


async def test_a_car_of_a_removed_charger_asks_for_its_charger(hass) -> None:
    e = await _make(hass, [_sub("ev_charger", f"C{n}", {**CH, "current_entity": f"number.amp{n}"}, f"c{n}") for n in (1, 2, 3)] + [
        _sub("vehicle", "V", {"ev_capacity_kwh": 60, "vehicle_charger": "c3"}, "v1")])
    hass.config_entries.async_remove_subentry(e, "c3")
    await hass.async_block_till_done()

    def choose(form: dict) -> None:
        assert "vehicle_charger" not in form  # not filled in with another charger unasked
        form["vehicle_charger"] = "c2"

    assert (await _reconfigure(hass, e, "v1", choose))["reason"] == "reconfigure_successful"
    assert e.subentries["v1"].data["vehicle_charger"] == "c2"


@pytest.mark.parametrize(("state", "filled"), [
    ("null", {}), ("ABC123", {"vehicle_tag_entity": "sensor.goe_trx", "vehicle_tag": ["ABC123"]})])
async def test_a_new_car_is_filled_in_with_a_tag_only_while_a_card_is_active(hass, state, filled) -> None:
    e = await _make(hass, [_sub("ev_charger", "C", CH, "c1")])
    hass.states.async_set("sensor.goe_trx", state)
    subs = hass.config_entries.subentries
    form = await subs.async_init((e.entry_id, "vehicle"), context={"source": "user"})
    form = await subs.async_configure(form["flow_id"], {})
    shown = _values(form["data_schema"])
    assert {k: v for k, v in shown.items() if k.startswith("vehicle_tag")} == filled
    assert (await subs.async_configure(form["flow_id"], shown))["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(("kind", "hysteresis"), [("heating", 0.5), ("cooling", 0.9), ("hot_water", 5.4)])
async def test_in_fahrenheit_the_hysteresis_starts_at_the_same_difference(hass, kind, hysteresis) -> None:
    hass.config.units = US_CUSTOMARY_SYSTEM
    e = await _make(hass)
    subs = hass.config_entries.subentries
    form = await subs.async_init((e.entry_id, "appliance"), context={"source": "user"})
    form = await subs.async_configure(form["flow_id"], {"kind": kind})
    assert _values(form["data_schema"])["advanced"]["hysteresis"] == hysteresis


@pytest.mark.parametrize(("units", "away", "vacation"), [(METRIC_SYSTEM, 3.0, 5.0), (US_CUSTOMARY_SYSTEM, 5.5, 9.0)])
async def test_the_setback_of_a_new_profile_is_in_the_units_of_home_assistant(hass, units, away, vacation) -> None:
    hass.config.units = units
    e = await _make(hass)
    subs = hass.config_entries.subentries
    for kind, setback in (("away", away), ("vacation", vacation)):
        form = await subs.async_init((e.entry_id, "profile"), context={"source": "user"})
        form = await subs.async_configure(form["flow_id"], {"profile_kind": kind})
        assert _values(form["data_schema"])["profile_setback"] == setback


async def test_entities_of_a_part_switched_off_are_gone(hass) -> None:
    """A car that got a state of charge sensor, a boiler without its hot run any more: nothing left as unavailable."""
    hass.states.async_set("sensor.car_soc", "50", {"unit_of_measurement": "%"})
    boiler = {"kind": "hot_water", "flex_control": "thermostat", "control_entity": "climate.dhw", "comfort_temperature": 50,
              "min_temperature": 40, "max_temperature": 65, "legionella": True}
    e = await _make(hass, [_sub("ev_charger", "C", CH, "c1"), _sub("appliance", "H", boiler, "h1"),
                           _sub("vehicle", "V", {"ev_capacity_kwh": 60, "vehicle_charger": "c1"}, "v1")])

    def there() -> set:
        entities = er.async_entries_for_config_entry(er.async_get(hass), e.entry_id)
        return {x.translation_key for x in entities} & {"vehicle_manual_soc", "legionella_last", "legionella_now"}

    assert len(there()) == 3
    for sid, change in (("v1", {"ev_soc_entity": "sensor.car_soc"}), ("h1", {"legionella": False})):
        hass.config_entries.async_update_subentry(e, e.subentries[sid], data={**e.subentries[sid].data, **change})
        await hass.async_block_till_done()
    assert not there()


async def test_the_strictest_of_the_own_limit_and_that_of_the_battery_counts(hass) -> None:
    hass.states.async_set("sensor.low", "10", {"unit_of_measurement": "%"})
    hass.states.async_set("sensor.high", "100", {"unit_of_measurement": "%"})
    r = BatteryAdapter(hass, {**DEFAULTS, **BAT, "min_soc": 20, "max_soc": 90, "min_soc_entity": "sensor.low",
                              "max_soc_entity": "sensor.high"}).reading()
    assert (r.min_soc, r.max_soc) == (20, 90)


async def test_a_new_value_in_the_settings_counts(hass) -> None:
    """A value once changed on the dashboard does not hide the one set later in the settings."""
    e = await _make(hass, [
        _sub("appliance", "H", {"kind": "heating", "flex_control": "thermostat", "control_entity": "climate.x", "comfort_temperature": 20.0,
                                "min_temperature": 15, "max_temperature": 24}, "l1"),
        _sub("appliance", "S", {"kind": "switched", "control_entity": "switch.x", "daily_hours": 4}, "s1"),
        _sub("appliance", "A", {"kind": "program", "actuator": "none", "auto_schedule_when_ready": False, "ready_entity": "binary_sensor.rdy"}, "a1"), _sub("ev_charger", "C", CH, "c1")])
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


async def test_the_finish_by_entity_takes_no_moment_in_the_past(hass) -> None:
    e = await _make(hass, [_sub("appliance", "A", {"kind": "program", "actuator": "none"}, "a1")])
    app = e.runtime_data.appliances["a1"]
    await e.runtime_data.async_schedule("a1", finish_by=dt_util.now() + timedelta(hours=8))
    before = app.job.finish_by
    entity = next(x.entity_id for x in er.async_entries_for_config_entry(er.async_get(hass), e.entry_id)
                  if x.translation_key == "appliance_finish_by")

    async def finish_by(ahead: timedelta) -> None:
        await hass.services.async_call("datetime", "set_value", {"entity_id": entity, "datetime": dt_util.now() + ahead}, blocking=True)

    with pytest.raises(ServiceValidationError):
        await finish_by(-timedelta(hours=1))
    assert (app.job.status, app.job.finish_by, app.finish_by) == ("waiting", before, None)
    await finish_by(timedelta(days=30))  # as for a new run: no further ahead than the appliance may be planned
    assert app.job.finish_by == pytest.approx(time.time() + app.conf["max_ahead_h"] * 3600, abs=60)


def test_what_the_actions_editor_offers_is_accepted() -> None:
    """The lowest and highest value and every option of a field in services.yaml pass the check of that action."""
    schemas = {"schedule_appliance": SCHEDULE_SCHEMA, "set_ev_target": EV_TARGET_SCHEMA, "set_ev_soc": EV_SOC_SCHEMA}
    actions = yaml.safe_load((Path(homeems.__file__).parent / "services.yaml").read_text(encoding="utf-8"))
    refused = []
    for action, schema in schemas.items():
        for field, about in actions[action]["fields"].items():
            number, choice = about["selector"].get("number") or {}, about["selector"].get("select") or {}
            for value in [number[k] for k in ("min", "max") if k in number] + list(choice.get("options", [])):
                try:
                    vol.Schema({k: v for k, v in schema.schema.items() if k == field})({field: value})
                except vol.Invalid:
                    refused.append((action, field, value))
    assert not refused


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
