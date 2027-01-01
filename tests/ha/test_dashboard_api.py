"""What the dashboard and the settings page get over the websocket: who sees what, and which entry it is about."""

from __future__ import annotations

import pytest
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM

from custom_components.homeems import websocket
from custom_components.homeems.const import DOMAIN
from test_extras import _entry, _states

# what each command cannot do without
NEEDS = {
    "backtest": {}, "battery_table": {"points": []}, "charger_trips": {"charger_id": "x", "values": {}}, "day": {"day": "2026-12-07"},
    "day_power": {"day": "2026-12-07"}, "debug": {}, "decisions": {"start": 0, "end": 1}, "ev_notify": {},
    "ev_notify_prefs": {"charger": "x", "tag": "t", "events": []}, "ev_tag_people": {"charger": "x", "tag": "t", "linked": True},
    "grid_order": {}, "grid_order_set": {"order": None}, "history_minutes": {}, "notice_dismiss": {"notice_id": "x"}, "plan": {},
    "report": {}, "response_test": {"device": "battery", "action": "stop"}, "settings_context": {}, "solar_day": {}, "surplus_order": {},
    "surplus_order_set": {"order": None}, "tech_log": {}, "trip_skip": {"charger": "x", "skip": True}, "trips_refresh": {}, "vehicles": {},
}


async def _set_up(hass: HomeAssistant, e) -> None:
    _states(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()


async def test_every_command_for_an_entry_that_is_not_there(hass: HomeAssistant, hass_ws_client) -> None:
    await _set_up(hass, _entry(hass))
    ws = await hass_ws_client(hass)
    known = {k.removeprefix(f"{DOMAIN}/") for k in hass.data["websocket_api"] if k.startswith(f"{DOMAIN}/")}
    assert known == set(NEEDS)
    for i, (name, needs) in enumerate(NEEDS.items(), 1):
        await ws.send_json({"id": i, "type": f"{DOMAIN}/{name}", "entry_id": "nope", **needs})
        answer = await ws.receive_json()
        if name == "vehicles":  # the cars of every entry, or of this one: none
            assert answer["result"] == {"vehicles": []}
        else:
            assert answer["error"]["code"] == "not_found", (name, answer)


async def test_the_calendar_filter_only_for_who_may_read_the_calendar(hass: HomeAssistant, hass_ws_client, hass_admin_user) -> None:
    await _set_up(hass, _entry(hass, charger={"ev_calendar_url": "https://x.example/secret.ics", "ev_calendar_filter": "Jansen hospital",
                                              "ev_plug_reminder_people": ["person.jan"]}))
    ws = await hass_ws_client(hass)

    async def trips(i: int) -> dict:
        await ws.send_json({"id": i, "type": f"{DOMAIN}/plan"})
        return (await ws.receive_json())["result"]["chargers"][0]["trips_conf"]

    conf = await trips(1)
    assert conf["ev_calendar_filter"] == "Jansen hospital" and conf["ev_plug_reminder_people"] == ["person.jan"]
    hass_admin_user.groups = []  # someone who is no administrator
    conf = await trips(2)
    assert conf["ev_calendar_filter"] is None and conf["ev_plug_reminder_people"] == []
    assert conf["ev_calendar_url_host"] == "x.example"  # the card shows that there is one


@pytest.mark.parametrize(("units", "comfort", "boost", "hysteresis"), [
    (METRIC_SYSTEM, 50, 10, 3.0), (US_CUSTOMARY_SYSTEM, 122, 18, 5.4)])
async def test_what_differs_from_the_default_of_a_boiler(hass: HomeAssistant, units, comfort, boost, hysteresis) -> None:
    hass.config.units = units
    boiler = {"name": "Boiler", "kind": "hot_water", "control_entity": "water_heater.x", "comfort_temperature": comfort + 8,
              "boost_offset": 3.0, "hysteresis": hysteresis, "legionella": True, "max_temperature": 149 if comfort > 100 else 65}
    e = _entry(hass, subs=(ConfigSubentryData(subentry_type="appliance", title="Boiler", unique_id=None, data=boiler),))
    await _set_up(hass, e)
    sid = next(s.subentry_id for s in e.subentries.values() if s.title == "Boiler")
    changed = {x["field"]: x["default"] for x in websocket._changed(e.runtime_data) if x["id"] == sid}
    assert changed == {"comfort_temperature": comfort, "boost_offset": boost, "legionella": False}
