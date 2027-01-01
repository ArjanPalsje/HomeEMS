"""The technical log through the real control loop with made-up devices."""

from __future__ import annotations

import gzip
import json
import logging
from collections import deque
from pathlib import Path
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Context, HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, MockModule, async_mock_service, mock_integration

from custom_components.homeems.adapters import CALL_WATCHERS, call_service
from custom_components.homeems.core.logfiles import LogFolder
from test_extras import _early_client, _entry, _run, _start, _states
from test_init import BATTERY

DAY = "2026-12-07"


@pytest.fixture
def folder(tmp_path):
    f = LogFolder(str(tmp_path / "logs"), 14)
    with patch("custom_components.homeems.runtime.log_folder", return_value=f):
        yield f
    assert not CALL_WATCHERS


def _rows(folder: LogFolder, day: str = DAY) -> list[tuple[str, str, dict]]:
    text = folder.read(day).decode()
    rows = [x.split("\t") for x in text.splitlines() if not x.startswith("#")]
    assert [r[0] for r in rows] == sorted(r[0] for r in rows)  # in the order it happened
    return [(kind, dev, json.loads(data)) for _, kind, dev, data in rows]


async def test_off_by_default(hass: HomeAssistant, freezer, folder) -> None:
    e = _entry(hass)
    rt = await _start(hass, e, freezer)
    await _run(hass, freezer, 40)
    assert rt.tech is None and folder.days() == []
    assert await hass.config_entries.async_unload(e.entry_id)


async def test_what_is_in_it(hass: HomeAssistant, freezer, folder) -> None:
    e = _entry(hass, {"tech_log": True})
    async_mock_service(hass, "number", "set_value")
    rt = await _start(hass, e, freezer)
    rt.active = True
    await _run(hass, freezer, 70)
    hass.states.async_set("sensor.grid_power", "3000", {"unit_of_measurement": "W"}, context=Context(user_id="someone"))
    await hass.async_block_till_done()
    logging.getLogger("custom_components.homeems.runtime").warning(
        "Battery and Driveway: jan@example.com at https://example.com/x?token=abc failed")
    assert await hass.config_entries.async_unload(e.entry_id)
    assert rt.tech is not None
    rows = _rows(folder)
    kinds = [r[0] for r in rows]
    assert {"start", "state", "step", "decide", "sent", "plan", "log", "stop"} <= set(kinds)
    assert rows[0][0] == "start" and rows[0][2]["sensors"]["sensor.grid_power"] == ["grid.grid_power_entity"]
    assert {"battery", "charger1", "device1"} == set(rows[0][2]["devices"])
    assert ("state", "grid", {"grid_power_entity": 3000, "hand": True}) in rows
    # every command, with how long it took; the last one (0 W when HomeEMS lets go) as well
    sent = [d for k, dev, d in rows if k == "sent" and dev == "battery"]
    assert sent and all({"action", "ms"} <= set(d) and "error" not in d for d in sent) and sent[-1]["value"] == 0
    step = next(d for k, _, d in rows if k == "step")
    assert {"grid", "phases", "battery", "sp", "soc", "charger1"} <= set(step)
    assert any(k == "decide" and dev == "battery" and d["reason"] for k, dev, d in rows)
    assert isinstance(next(d for k, _, d in rows if k == "plan")["slots"], list)
    # a measurement that stays the same is written once a minute, not every second
    assert kinds.count("step") < 30
    # no names, addresses or users
    msg = next(d["msg"] for k, _, d in rows if k == "log" and "failed" in d["msg"])
    assert msg == "battery and charger1: <mail> at <url> failed"
    text = folder.read(DAY).decode()
    assert not any(x in text for x in ("Driveway", "Washer", "example.com", "someone"))


async def test_a_command_that_fails(hass: HomeAssistant, freezer, folder) -> None:
    e = _entry(hass, {"tech_log": True})
    rt = await _start(hass, e, freezer)
    with pytest.raises(Exception):
        await call_service(hass, "number", "no_such_action", {"entity_id": rt.battery.conf["setpoint_entity"], "value": 1})
    await rt.tech.async_write()
    d = next(d for k, _, d in _rows(folder) if k == "sent" and "error" in d)
    assert d["action"] == "number.no_such_action" and "ServiceNotFound" in d["error"]
    assert await hass.config_entries.async_unload(e.entry_id)


async def test_a_card_only_as_there_or_not(hass: HomeAssistant, freezer, folder) -> None:
    hass.states.async_set("sensor.card", "null")
    probe = _entry(hass)  # the charger's id is needed to add the car
    sid = next(s.subentry_id for s in probe.subentries.values() if s.subentry_type == "ev_charger")
    await hass.config_entries.async_remove(probe.entry_id)
    car = ConfigSubentryData(subentry_type="vehicle", title="Jan's car", unique_id=None, data={
        "name": "Jan's car", "vehicle_charger": sid, "vehicle_tag_entity": "sensor.card", "vehicle_tag": "04AABBCC"})
    e = _entry(hass, {"tech_log": True}, subs=(car,))
    await _start(hass, e, freezer)
    hass.states.async_set("sensor.card", "04AABBCC")
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(e.entry_id)
    seen = [d["vehicle_tag_entity"] for k, dev, d in _rows(folder) if k == "state" and dev == "car1" and "vehicle_tag_entity" in d]
    assert seen == ["no value", "has a value"]
    assert "04AABBCC" not in folder.read(DAY).decode() and "Jan" not in folder.read(DAY).decode()


async def test_a_new_day_and_the_stop_of_home_assistant(hass: HomeAssistant, freezer, folder) -> None:
    e = _entry(hass, {"tech_log": True})
    await _start(hass, e, freezer)
    for t in ("2026-12-08 07:59:25+00:00", "2026-12-08 08:00:30+00:00"):  # midnight where the tests are
        freezer.move_to(t)
        await _run(hass, freezer, 4, 10)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    days = [x["day"] for x in folder.days()]
    assert days == ["2026-12-08", "2026-12-07"]
    new = _rows(folder, "2026-12-08")
    assert new[0][0] == "start" and new[0][2]["why"] == "day" and new[-1][0] == "stop"
    assert any(k == "gap" for k, _, _ in _rows(folder, "2026-12-07"))
    assert await hass.config_entries.async_unload(e.entry_id)


async def test_a_full_disk_does_not_stop_the_control(hass: HomeAssistant, freezer, folder) -> None:
    with patch.object(folder, "write", side_effect=OSError("no space left")):
        e = _entry(hass, {"tech_log": True})
        rt = await _start(hass, e, freezer)
        await _run(hass, freezer, 70)
        assert rt.status in ("active", "shadow") and rt.last_tick
        assert await hass.config_entries.async_unload(e.entry_id)


async def test_what_the_disk_did_not_take_is_written_later(hass: HomeAssistant, freezer, folder) -> None:
    with patch.object(folder, "write", side_effect=OSError("no space left")):
        e = _entry(hass, {"tech_log": True})
        rt = await _start(hass, e, freezer)
        await _run(hass, freezer, 7, 10)
        assert folder.days() == []
    await _run(hass, freezer, 4, 10)
    assert await hass.config_entries.async_unload(e.entry_id)
    rows = _rows(folder)
    assert rt.tech is not None and rows[0][0] == "start" and rows[0][2]["settings"]
    kinds = [r[0] for r in rows]
    assert kinds.count("start") == 1 and kinds.count("entity") == len(rt.tech._entities) and kinds[-1] == "stop"


async def test_the_disk_full_at_midnight_and_a_file_that_cannot_be_packed(hass: HomeAssistant, freezer, folder) -> None:
    e = _entry(hass, {"tech_log": True})
    rt = await _start(hass, e, freezer)
    write = folder.write
    freezer.move_to("2026-12-08 07:59:40+00:00")
    rt.tech.add("log", "test", {"msg": "before"})

    def not_the_new_day(day, lines):
        if day != DAY:
            raise OSError("no space left")
        write(day, lines)

    with patch.object(folder, "write", side_effect=not_the_new_day):
        freezer.move_to("2026-12-08 08:00:20+00:00")  # midnight where the tests are
        rt.tech.add("log", "test", {"msg": "after"})
        await rt.tech.async_write()
        await rt.tech.async_write()
    with patch.object(folder, "tidy", side_effect=OSError("locked")):
        await rt.tech.async_write()
        await rt.tech.async_write()
    assert await hass.config_entries.async_unload(e.entry_id)
    old, new = _rows(folder), _rows(folder, "2026-12-08")
    assert [d["msg"] for k, dev, d in old + new if dev == "test"] == ["before", "after"]  # each once
    assert new[0][0] == "start" and new[0][2]["why"] == "day" and [r[0] for r in new].count("start") == 1


async def test_what_waits_for_the_disk_has_a_limit(hass: HomeAssistant, freezer, folder, monkeypatch) -> None:
    e = _entry(hass, {"tech_log": True})
    rt = await _start(hass, e, freezer)
    tech = rt.tech
    monkeypatch.setattr("custom_components.homeems.techlog.MAX_WAITING", 20)
    tech.lines = deque(maxlen=20)
    for i in range(15):
        tech.add("log", "test", {"n": i})

    def write(_day, _lines):
        for i in range(15, 25):  # what comes in meanwhile
            tech.lines.append((dt_util.utcnow().timestamp(), "log", "test", {"n": i}))
        raise OSError("no space left")

    with patch.object(folder, "write", side_effect=write):
        await tech.async_write()
    assert [x[3]["n"] for x in tech.lines] == list(range(5, 25))  # the newest are kept
    assert await hass.config_entries.async_unload(e.entry_id)


async def test_the_download(hass: HomeAssistant, folder, hass_ws_client, hass_client, hass_admin_user) -> None:
    assert await async_setup_component(hass, "http", {})
    ws = await _early_client(hass, hass_ws_client)
    client = await hass_client()
    e = _entry(hass, {"tech_log": True})
    _states(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    today = dt_util.now().date().isoformat()  # the real clock: the token of the client is of today
    await ws.send_json({"id": 1, "type": "homeems/tech_log"})
    r = (await ws.receive_json())["result"]
    assert r["on"] and r["entry_id"] == e.entry_id and [d["day"] for d in r["days"]] == [today] and r["days"][0]["bytes"] > 100
    url = f"/api/homeems/log/{e.entry_id}"
    res = await client.get(f"{url}/{today}.log")
    assert res.status == 200 and (await res.text()).startswith(f"# HomeEMS technical log of {today}")
    assert "attachment" in res.headers["Content-Disposition"]
    assert (await client.get(f"{url}/2020-01-01.log")).status == 404
    (folder_path := Path(folder.path)).joinpath("homeems-2020-01-02.log.gz").write_bytes(gzip.compress(b"x" * 99)[:15])
    res = await client.get(f"{url}/2020-01-02.log")
    assert res.status == 500 and "cannot be read" in await res.text()
    folder_path.joinpath("homeems-2020-01-02.log.gz").unlink()
    assert (await client.get(f"{url}/..%2Fsecrets.log")).status in (400, 404)
    assert (await client.get(f"/api/homeems/log/nope/{today}.log")).status == 404
    hass_admin_user.groups = []  # someone who is no administrator
    assert (await client.get(f"{url}/{today}.log")).status == 403
    assert await hass.config_entries.async_unload(e.entry_id)


async def _goe(hass: HomeAssistant):
    """A charger of an integration HomeEMS does not know, with more on its device than HomeEMS uses."""
    from homeassistant.helpers import device_registry as dr, entity_registry as er
    from homeassistant.loader import async_get_integration

    mock_integration(hass, MockModule("goe"), built_in=False)
    await async_get_integration(hass, "goe")
    own = MockConfigEntry(domain="goe", title="Jan's charger")
    own.add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(config_entry_id=own.entry_id, identifiers={("goe", "508")}, name="Garage of Jan",
                                                 manufacturer="go-e", model="Gemini 2.0", sw_version="59.4", serial_number="SN12345")
    reg = er.async_get(hass)
    for domain, oid in (("number", "charger_current"), ("sensor", "charger_power"), ("sensor", "goe_modelstatus"), ("binary_sensor", "goe_alw"),
                        ("sensor", "goe_wifi_ssid_status"), ("select", "goe_trx"), ("sensor", "goe_temperature")):
        reg.async_get_or_create(domain, "goe", oid, suggested_object_id=oid, device_id=dev.id, config_entry=own)
    hass.states.async_set("sensor.goe_modelstatus", "Not charging because access control wait")
    hass.states.async_set("binary_sensor.goe_alw", "off")
    hass.states.async_set("sensor.goe_wifi_ssid_status", "JansNetwork")
    hass.states.async_set("select.goe_trx", "04AABBCC")
    return own


async def test_enough_to_know_an_installation_nobody_has_seen(hass: HomeAssistant, freezer, folder) -> None:
    await _goe(hass)
    e = _entry(hass, {"tech_log": True})
    async_mock_service(hass, "number", "set_value")
    rt = await _start(hass, e, freezer)
    await _run(hass, freezer, 5)
    hass.states.async_set("sensor.goe_modelstatus", "Charging")
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(e.entry_id)
    assert rt.tech is not None
    rows = _rows(folder)
    start = rows[0][2]
    assert start["time_zone"] and start["ha_state"] == "RUNNING" and start["settings"]["price_attribute"] == "prices"
    assert start["defaults"]["control_interval_s"] == 1.0 and "price_attribute" not in start["defaults"]
    assert start["integrations"]["goe"]["custom"] and list(start["integrations"]["goe"]["entries"].values()) == ["not_loaded"]
    assert start["chargers"]["charger1"]["phases"] == 1
    looks = {d["entity"]: d for k, _, d in rows if k == "entity"}
    # the names of the attributes and how a price list is built
    prices = looks["sensor.prices"]["attributes"]["prices"]
    assert prices["list"] == 36 and set(prices["first"]) == {"from", "till", "total_price_eur_kwh"}
    assert looks["sensor.prices"]["used_as"] == ["price.price"]
    amps = looks["number.charger_current"]
    assert amps["from"] == {"integration": "goe", "maker": "go-e", "model": "Gemini 2.0", "firmware": "59.4"}
    assert amps["attributes"] == {"min": 0, "max": 16}
    # what else the charger says, also when it changes
    related = [d for k, dev, d in rows if k == "related" and dev == "charger1"]
    assert related[0] == {"sensor.goe_modelstatus": "Not charging because access control wait", "binary_sensor.goe_alw": "off"}
    assert related[1] == {"sensor.goe_modelstatus": "Charging"}
    plan = next(d for k, _, d in rows if k == "plan")
    assert plan["inputs"]["cars"][0]["key"] == "charger1" and plan["inputs"]["battery"]["capacity_kwh"] == 5 and plan["sources"]["prices_until"]
    text = folder.read(DAY).decode()
    assert not any(x in text for x in ("Jan", "SN12345", "04AABBCC", "wifi_ssid"))


async def test_what_others_do(hass: HomeAssistant, freezer, folder, hass_admin_user) -> None:
    from homeassistant.helpers import entity_registry as er

    e = _entry(hass, {"tech_log": True})
    async_mock_service(hass, "number", "set_value")
    rt = await _start(hass, e, freezer)
    rt.active = True
    await _run(hass, freezer, 5)
    call = hass.services.async_call
    await call("number", "set_value", {"entity_id": "number.charger_current", "value": 9}, blocking=True, context=Context(user_id=hass_admin_user.id))
    await call("number", "set_value", {"entity_id": ["number.bat_setpoint", "number.not_ours"], "value": 1}, blocking=True, context=Context(parent_id="x"))
    mode = next(x for x in er.async_entries_for_config_entry(er.async_get(hass), e.entry_id) if x.translation_key == "ev_mode")
    await call("select", "select_option", {"entity_id": mode.entity_id, "option": "fast"}, blocking=True, context=Context(user_id=hass_admin_user.id))
    hass.states.async_set("number.charger_current", "9", {"min": 0, "max": 16}, context=Context(parent_id="x"))
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(e.entry_id)
    rows = _rows(folder)
    assert [(dev, d) for k, dev, d in rows if k == "other"] == [
        ("charger1", {"action": "number.set_value", "entity_id": "number.charger_current", "value": 9, "by": "person"}),
        ("battery", {"action": "number.set_value", "entity_id": "number.bat_setpoint", "value": 1, "by": "automation"}),
        ("charger1", {"action": "select.select_option", "setting": "ev_mode", "option": "fast", "by": "person"})]
    assert any(k == "sent" for k, _, _ in rows)  # its own are not among those of others
    assert any(d == {"current_entity": 9.0, "automation": True} for k, _, d in rows if k == "state")


async def test_personal_data_in_an_action_of_somebody_else(hass: HomeAssistant, freezer, folder) -> None:
    e = _entry(hass, {"tech_log": True})
    async_mock_service(hass, "script", "turn_on")
    await _start(hass, e, freezer)
    await hass.services.async_call("script", "turn_on", {
        "entity_id": "number.charger_current", "message": "Jan Jansen is home", "code": 4711, "value": 7, "option": "Fast charging",
        "variables": {"message": "Jan Jansen, Dorpsstraat 1", "email": "jan@example.com", "token": "abcSECRET", "amps": 9,
                      "code": 4711, "PIN": "4712", "door": [{"pin_code": 4713}]}}, blocking=True)
    assert await hass.config_entries.async_unload(e.entry_id)
    row = next(d for k, _, d in _rows(folder) if k == "other")
    assert row["value"] == 7 and row["option"] == "Fast charging" and row["variables"]["amps"] == 9
    text = json.dumps(row)
    assert not any(x in text for x in ("Jan", "Dorpsstraat", "example", "SECRET", "4711", "4712", "4713"))


async def test_a_profile_that_starts_with_a_calendar_of_somebody(hass: HomeAssistant, freezer, folder) -> None:
    away = ConfigSubentryData(subentry_type="profile", title="Away", unique_id=None,
                              data={"name": "Away", "profile_trigger": "calendar.jan_de_vries"})
    e = _entry(hass, {"tech_log": True}, subs=(away,))
    await _start(hass, e, freezer)
    assert await hass.config_entries.async_unload(e.entry_id)
    assert _rows(folder)[0][2]["devices"]["profile1"] and "jan_de_vries" not in folder.read(DAY).decode()


async def test_every_battery_is_in_the_log_and_the_debug_view(hass: HomeAssistant, freezer, folder) -> None:
    second = {k: v.replace("bat_", "second_") if isinstance(v, str) else v for k, v in BATTERY.items()}
    e = _entry(hass, {"tech_log": True, "debug_tab": True}, subs=(
        ConfigSubentryData(subentry_type="battery", title="First", unique_id=None, data=BATTERY),
        ConfigSubentryData(subentry_type="battery", title="Second", unique_id=None, data=second)), battery=False)
    async_mock_service(hass, "number", "set_value")
    states = {"number__second_setpoint": (0, {"min": -2000, "max": 2000}), "sensor__second_soc": ("unavailable", {})}
    rt = await _start(hass, e, freezer, **states)
    assert rt.fleet is not None
    own = {(name, ent) for name, conf in (("First", BATTERY), ("Second", second)) for k, ent in conf.items() if k.endswith("_entity")}
    view = rt.debug.payload()
    assert own <= {(r["name"], r["entity"]) for r in view["sensors"]}
    assert ("sensor.second_soc", "unavailable") in {(i["entity"], i["code"]) for i in view["nodes"]["battery"]["issues"]}
    await call_service(hass, "number", "set_value", {"entity_id": "number.second_setpoint", "value": 100})
    await call_service(hass, "number", "set_value", {"entity_id": "number.bat_setpoint", "value": 200})
    assert await hass.config_entries.async_unload(e.entry_id)
    rows = _rows(folder)
    assert {ent for _, ent in own} <= {d["entity"] for k, _, d in rows if k == "entity"}
    sent = {(dev, d["value"]) for k, dev, d in rows if k == "sent"}
    assert {("battery2", 100), ("battery", 200)} <= sent and not [dev for dev, _ in sent if dev == "homeems"]


@pytest.mark.parametrize("limit", ["switch.pv", "number.pv"])
async def test_giving_the_inverter_its_power_back_is_a_command_of_homeems(hass: HomeAssistant, freezer, folder, limit) -> None:
    e = _entry(hass, {"tech_log": True, "solar_power_entity": "sensor.solar_power", "pv_limit_entity": limit, "pv_limit_switch_entity": "switch.pv_on"})
    for domain, service in (("switch", "turn_on"), ("switch", "turn_off"), ("number", "set_value")):
        async_mock_service(hass, domain, service)
    number = limit.startswith("number")
    states = {limit.replace(".", "__"): ("0" if number else "off", {"min": 0, "max": 100}), "switch__pv_on": ("off", {})}
    rt = await _start(hass, e, freezer, **states)
    if number:  # the switch the limit needs
        await rt._pv_limit_counts(limit, "%", 100.0)
        hass.states.async_set("switch.pv_on", "on")
    rt.pv_limited = True
    await rt._release_solar(force=True)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(e.entry_id)
    rows = [(k, dev, d["action"]) for k, dev, d in _rows(folder) if k in ("sent", "other") and "pv" in d.get("entity_id", "")]
    assert [x[0] for x in rows] == ["sent"] * len(rows)
    actions = [x[2] for x in rows]
    assert actions == (["switch.turn_on", "number.set_value", "switch.turn_off"] if number else ["switch.turn_on"])


async def test_a_sensor_that_starts_to_look_different(hass: HomeAssistant, freezer, folder) -> None:
    e = _entry(hass, {"tech_log": True})
    await _start(hass, e, freezer)
    for st, attrs in (("unavailable", {}), ("0", {"min": 6, "max": 32}), ("7", {"min": 6, "max": 32})):
        hass.states.async_set("number.charger_current", st, attrs)
        await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(e.entry_id)
    seen = [d["attributes"] for k, _, d in _rows(folder) if k == "entity" and d["entity"] == "number.charger_current"]
    assert seen == [{"min": 0, "max": 16}, {"min": 6, "max": 32}]


async def test_messages_of_the_integrations_in_use(hass: HomeAssistant, freezer, folder) -> None:
    from homeassistant.loader import async_get_loaded_integration

    await _goe(hass)
    e = _entry(hass, {"tech_log": True})
    await _start(hass, e, freezer)
    log = logging.getLogger(async_get_loaded_integration(hass, "goe").pkg_path + ".api")
    n = len(logging.getLogger(async_get_loaded_integration(hass, "goe").pkg_path).handlers)
    for _ in range(5):
        log.warning("No answer of 192.168.1.20 (aa:bb:cc:dd:ee:ff) at 52.12345, 5.12345")
    log.info("nothing")
    try:
        raise ValueError("bad amp")
    except ValueError:
        logging.getLogger("custom_components.homeems.runtime").exception("Control failed")
    await _run(hass, freezer, 7, 10)
    log.warning("No answer of 192.168.1.20 (aa:bb:cc:dd:ee:ff) at 52.12345, 5.12345")
    assert await hass.config_entries.async_unload(e.entry_id)
    said = [d for k, src, d in _rows(folder) if k == "log" and "goe" in src]
    assert said == [{"level": "warning", "msg": "No answer of <ip> (<mac>) at <place>"},
                    {"level": "warning", "msg": "No answer of <ip> (<mac>) at <place>", "times_since": 4}]
    failed = next(d for k, _, d in _rows(folder) if k == "log" and "Control failed" in d["msg"])
    assert failed["where"][-1].startswith("test_techlog.py:")
    assert len(logging.getLogger(async_get_loaded_integration(hass, "goe").pkg_path).handlers) == n - 1


def test_the_form_of_an_attribute() -> None:
    from datetime import datetime

    from custom_components.homeems.logfacts import hidden, settings, shape

    same = str
    assert shape("Dorpsstraat 1", "street", same) == "text(13)" and shape("Jan", "owner_name", same) == "hidden"
    assert shape("2026-12-28T00:00:00+01:00", "from", same) == "2026-12-28T00:00:00+01:00"
    assert shape([{"start": datetime(2026, 12, 28), "value": 0.2}] * 24, "raw_today", same) == {
        "list": 24, "first": {"start": {"datetime": "2026-12-28T00:00:00"}, "value": 0.2}, "last": {"start": {"datetime": "2026-12-28T00:00:00"}, "value": 0.2}}
    assert shape({f"2026-12-28T{h:02}:00:00": h for h in range(24)}, "watts", same) == {
        "dict": 24, "first": ["2026-12-28T00:00:00", 0], "last": ["2026-12-28T23:00:00", 23]}
    assert shape(["Force On", "Force Off"], "options", same) == ["Force On", "Force Off"]
    assert shape([[["deep", [1]]]], "x", same) and shape(None, "x", same) is None
    assert settings({"enable_on_option": "Force On", "price_attribute": "Prices today", "name": "Jan", "ev_calendar_lead_min": 30, "solar_latitude": 52.1,
                     "connected_states": ["Charging", "Wait for car"], "note": "Call Jan", "vehicle_tag": ""}, same) == {
        "enable_on_option": "Force On", "price_attribute": "Prices today", "name": "**REDACTED**", "ev_calendar_lead_min": 30, "solar_latitude": "**REDACTED**",
        "connected_states": ["Charging", "Wait for car"], "note": "**REDACTED**", "vehicle_tag": ""}
    assert hidden("sensor.goe_wifi_ssid") and hidden("text.goe_card_name") and not hidden("sensor.goe_modelstatus_value")
