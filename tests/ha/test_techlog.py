"""The technical log through the real control loop with made-up devices."""

from __future__ import annotations

import json
import logging
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Context, HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.homeems.adapters import CALL_WATCHERS
from custom_components.homeems.core.logfiles import LogFolder
from test_extras import _early_client, _entry, _run, _start, _states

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
    from custom_components.homeems.adapters import call_service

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
    assert (await client.get(f"{url}/..%2Fsecrets.log")).status in (400, 404)
    assert (await client.get(f"/api/homeems/log/nope/{today}.log")).status == 404
    hass_admin_user.groups = []  # someone who is no administrator
    assert (await client.get(f"{url}/{today}.log")).status == 403
    assert await hass.config_entries.async_unload(e.entry_id)
