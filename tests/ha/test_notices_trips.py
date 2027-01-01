"""Charging on at a price below zero, the target in km, departures from a calendar, the reminder to plug in, the
notices of the bell and the savings of smart charging."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import time
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service
import pytest

from custom_components.homeems.const import DOMAIN
from custom_components.homeems.core.ev import immediate_cost
from test_init import BATTERY, CHARGER, OPTIONS, _entity, _setup


def _entry(hass: HomeAssistant, **charger) -> MockConfigEntry:
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type="battery", title="Battery", data=BATTERY, unique_id=None),
        ConfigSubentryData(subentry_type="ev_charger", title="Driveway", data={**CHARGER, **charger}, unique_id=None),
    ])
    e.add_to_hass(hass)
    return e


async def test_a_price_below_zero_charges_the_car_on(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    e = _entry(hass)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    lim = ch.controller.limits
    rt.import_price, rt.export_price = 0.25, 0.05
    assert rt._ev_negative_a(ch, 80, 10) == 0.0
    # paid to take: all it can, past the target
    rt.import_price = -0.02
    assert rt._ev_negative_a(ch, 80, 0) == lim.max_current_a
    assert rt._ev_negative_a(ch, 100, 0) == 0.0  # full
    # delivering costs: what would be delivered (only when that is enough to charge at all)
    rt.import_price, rt.export_price = 0.10, -0.03
    assert rt._ev_negative_a(ch, 80, 9.0) == 9.0
    assert rt._ev_negative_a(ch, 80, lim.min_current_a - 1) == 0.0
    # off on the charger, or off for the whole of HomeEMS
    ch.conf = {**ch.conf, "ev_negative_charge": False}
    assert rt._ev_negative_a(ch, 80, 9.0) == 0.0


async def test_the_target_in_km(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """The target as a range counts only while the car plugged in is known with its state of charge and range."""
    from custom_components.homeems.websocket import plan_payload

    e = _entry(hass, ev_consumption=20.0)
    await _setup(hass, e, freezer)
    assert _entity(hass, "ev_target_km") and _entity(hass, "ev_target_unit")
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    ch.target_soc = 80
    ch.connected = True
    ch.soc.manual(time.time(), 50)
    # no range known and no consumption set: km cannot be turned into a percentage, the percentage counts
    conf = ch.conf
    ch.conf = {**conf, "ev_consumption": 0}
    assert not rt.km_ready(ch)
    # no range known (the car's integration out): from the consumption set
    ch.conf = conf
    assert rt.km_ready(ch) and ch.km_per_pct() == pytest.approx(ch.soc.capacity_kwh / 20.0)
    ch.range.reading(200, 50)  # the car: 200 km at 50 %, 4 km per percent
    assert rt.km_ready(ch)
    # switching to km starts from what the percentage gives (80 % x 4 km)
    rt.update_charger(ch.subentry_id, target_unit="km")
    assert ch.target_unit == "km" and ch.target_km == 320
    ch.km_ready = rt.km_ready(ch)
    rt.update_charger(ch.subentry_id, target_km=180)
    assert ch.goal_soc == pytest.approx(45.0)
    c = plan_payload(rt)["chargers"][0]
    assert c["km_ready"] and c["target_unit"] == "km" and c["goal_soc"] == pytest.approx(45.0) and c["km_per_pct"] == 4.0
    # unplugged (or a car not known): back to the percentage, the km is not shown
    ch.connected = False
    ch.km_ready = rt.km_ready(ch)
    assert ch.goal_soc == 80
    c = plan_payload(rt)["chargers"][0]
    assert not c["km_ready"] and c["km_per_pct"] is None and c["range_target_km"] is None
    # in percent: the km set does not count
    ch.connected = True
    ch.km_ready = rt.km_ready(ch)
    rt.update_charger(ch.subentry_id, target_unit="percent")
    assert ch.goal_soc == 80


async def test_a_trip_from_the_calendar(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    e = _entry(hass, ev_calendar="calendar.trips", ev_calendar_distance=True, ev_calendar_lead_min=30,
               ev_trip_reserve_km=20, ev_consumption=20.0)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    home = (hass.config.latitude, hass.config.longitude)
    # a zone half a degree north: about 55.6 km as the crow flies
    hass.states.async_set("zone.office", "0", {"friendly_name": "Office", "latitude": home[0] + 0.5,
                                               "longitude": home[1]})
    start = dt_util.now() + timedelta(hours=3)
    async_mock_service(hass, "calendar", "get_events", supports_response=SupportsResponse.ONLY, response={
        "calendar.trips": {"events": [{"start": start.isoformat(), "end": (start + timedelta(hours=1)).isoformat(),
                                       "summary": "Client visit", "location": "Office"}]}})
    now = time.time()
    ch.trip_checked = 0.0  # read at the start already (without a calendar then): read again now
    await rt._refresh_trips(now)
    assert ch.trip["title"] == "Client visit"
    assert ch.trip["km"] == pytest.approx(2 * 55.6 * 1.3, abs=0.5)
    # earlier than the next departure time set (07:00 tomorrow): the trip is the deadline, and what it needs counts
    assert rt.charger_deadline(ch, now) == pytest.approx(start.timestamp() - 1800)
    assert ch.trip_applies
    ch.target_soc = 50
    need = (ch.trip["km"] + 20) / 2.5
    assert ch.goal_soc == pytest.approx(need)
    rt._plug_reminders(now)
    trip = [n for n in rt.notice_list() if n["kind"] == "trip"]
    assert trip and trip[0]["params"]["km"] == ch.trip["km"]
    # following the calendar the trip sets the goal, also below the fixed target
    ch.target_soc = 90
    assert ch.goal_soc == pytest.approx(need)
    # the fixed target: the calendar does not count (the departure set, the target set)
    from custom_components.homeems.websocket import plan_payload
    rt.update_charger(ch.subentry_id, goal_source="fixed")
    assert rt.charger_deadline(ch, now) != pytest.approx(start.timestamp() - 1800)
    assert not ch.trip_applies and ch.goal_soc == 90
    p = plan_payload(rt)["chargers"][0]
    assert p["goal_source"] == "fixed" and p["has_calendar"] and not p["follows_calendar"]
    with pytest.raises(ValueError):
        rt.update_charger(ch.subentry_id, goal_source="moon")
    rt.update_charger(ch.subentry_id, goal_source="calendar")
    # an event later than the departure time set: following the calendar it is still the departure
    later = dt_util.now() + timedelta(days=3)
    ch.trip = {**ch.trip, "at": later.timestamp() - 1800, "start": later.timestamp()}
    assert rt.charger_deadline(ch, now) == pytest.approx(later.timestamp() - 1800) and ch.trip_applies
    p = plan_payload(rt)["chargers"][0]
    assert p["follows_calendar"] and p["trip"]["start"] == int(later.timestamp() * 1000)
    assert p["goal_soc"] == pytest.approx(need, abs=0.1)
    ch.target_soc = 50
    # the calendar taken away: no trip any more
    ch.conf = {k: v for k, v in ch.conf.items() if k != "ev_calendar"}
    await rt._refresh_trips(now + 1)
    assert ch.trip is None
    rt.charger_deadline(ch, now + 1)
    assert not ch.trip_applies and ch.goal_soc == 50


async def test_a_reminder_to_plug_in_once_a_day(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    from custom_components.homeems.websocket import plan_payload

    hass.states.async_set("person.me", "home", {"device_trackers": []})
    e = _entry(hass, ev_plug_reminder=True, ev_plug_reminder_time="11:00:00", ev_plug_reminder_people=["person.me"])
    await _setup(hass, e, freezer)  # noon in the test time zone: past the reminder time
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    ch.connected = False
    now = time.time()
    rt._plug_reminders(now)
    notes = [n for n in plan_payload(rt)["notices"] if n["kind"] == "plug"]
    assert len(notes) == 1 and notes[0]["level"] == "warning" and notes[0]["params"]["kwh"] == pytest.approx(10.0)
    # dismissed: not again that day
    assert rt.dismiss_notice(notes[0]["id"])
    rt._plug_reminders(now + 60)
    assert not [n for n in rt.notice_list() if n["kind"] == "plug"]
    # plugged in: the reminder is gone
    ch.connected = True
    rt._plug_reminders(now + 120)
    assert f"plug_{ch.subentry_id}" not in rt.notices.items


@pytest.mark.parametrize(("language", "days", "text"), [
    ("nl", 0, "Vertrek 23:30:"), ("nl", 1, "Vertrek morgen 08:00:"), ("nl", 2, "Vertrek overmorgen 08:00:"),
    ("en", 2, "Departure the day after tomorrow 08:00:")])
async def test_the_day_of_the_departure_in_the_reminder(hass: HomeAssistant, freezer: FrozenDateTimeFactory, language, days, text) -> None:
    hass.config.language = language
    calls = async_mock_service(hass, "notify", "phone_me")
    e = _entry(hass, ev_plug_reminder=True, ev_plug_reminder_people=["person.me"])
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    rt.notifier.phones = lambda person: ["phone_me"]
    rt.notifier.buttons = lambda sid: [{"action": f"now_{sid}", "title": "Now"}]
    tomorrow = dt_util.start_of_local_day(dt_util.now()) + timedelta(days=1)
    freezer.move_to(tomorrow + timedelta(hours=21, minutes=5))
    leave = tomorrow + (timedelta(hours=23, minutes=30) if not days else timedelta(days=days, hours=8))
    rt.update_charger(ch.subentry_id, departure_at=leave)
    ch.connected = False
    rt._plug_reminders(time.time())
    await hass.async_block_till_done()
    assert len(calls) == 1 and text in calls[0].data["message"], calls
    # the buttons are found by the charger, and the message takes the place of its earlier one
    assert calls[0].data["data"]["tag"].endswith(ch.subentry_id)
    assert calls[0].data["data"]["actions"] == [{"action": f"now_{ch.subentry_id}", "title": "Now"}]


async def test_no_reminder_when_off_or_before_its_time(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    e = _entry(hass, ev_plug_reminder=True, ev_plug_reminder_time="21:00:00")
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    ch.connected = False
    rt._plug_reminders(time.time())
    assert not [n for n in rt.notice_list() if n["kind"] == "plug"]
    ch.conf = {**ch.conf, "ev_plug_reminder": False, "ev_plug_reminder_time": "00:00:00"}
    rt._plug_reminders(time.time())
    assert not [n for n in rt.notice_list() if n["kind"] == "plug"]


async def test_price_notices(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    e = _entry(hass)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    rt.import_price, rt.export_price = 0.20, -0.01
    rt._price_notices(time.time())
    assert "negative_now" in rt.notices.items
    rt.import_price, rt.export_price = 0.20, 0.05
    rt._price_notices(time.time())
    assert "negative_now" not in rt.notices.items


async def test_what_smart_charging_saved(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    e = _entry(hass)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    t0 = time.time() - 4 * 3600
    ch.session_start, ch.session_kwh, ch.session_cost = t0, 10.0, 1.0
    ch.session_prices = [(t0, 0.35), (t0 + 3600, 0.10)]
    rt._book_ev_session(time.time(), ch)
    max_kw = ch.controller.limits.max_current_a * rt._voltage() * ch.phases * rt.charger_ratio(ch) / 1000
    day = dt_util.now().date()
    m = rt.ledger.month(day.year, day.month)
    assert m["evn"] == 1 and m["evkwh"] == pytest.approx(10.0)
    assert m["evsav"] == pytest.approx(immediate_cost(ch.session_prices, t0, 10.0, max_kw) - 1.0)

    # the first week of the next month: a notice of what that month saved
    freezer.move_to("2027-01-03 20:00:00+00:00")
    rt._month_notice(time.time())
    n = rt.notices.items.get(f"month_{day.year}-{day.month:02d}")
    assert n is not None and n["params"]["evsav"] == pytest.approx(m["evsav"])


async def test_reminders_and_trips_set_on_the_charger_tab(hass: HomeAssistant, freezer: FrozenDateTimeFactory,
                                                          hass_ws_client) -> None:
    """The charger tab saves the calendar and the reminder in the charger's settings; wrong values are refused."""
    from custom_components.homeems.websocket import plan_payload

    from homeassistant.setup import async_setup_component

    from test_init import _set_states

    assert await async_setup_component(hass, "http", {})
    e = _entry(hass)
    # the sign-in tokens are made at the real time: keep the clock there (no jump to a fixed day)
    _set_states(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    rt = e.runtime_data
    sid = next(iter(rt.chargers))
    conf = plan_payload(rt)["chargers"][0]["trips_conf"]
    assert conf["ev_calendar"] is None and conf["ev_plug_reminder"] is False and conf["ev_calendar_lead_min"] == 15.0
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "homeems/charger_trips", "charger_id": sid,
                            "values": {"ev_calendar": "light.kitchen"}})
    assert not (await client.receive_json())["success"]
    await client.send_json({"id": 2, "type": "homeems/charger_trips", "charger_id": sid,
                            "values": {"ev_calendar": "calendar.trips", "ev_calendar_filter": "auto",
                                       "ev_plug_reminder": True, "ev_plug_reminder_time": "21:30",
                                       "ev_plug_reminder_people": ["person.me"], "ev_calendar_lead_min": 20}})
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    data = e.subentries[sid].data
    assert data["ev_calendar"] == "calendar.trips" and data["ev_calendar_filter"] == "auto"
    assert data["ev_plug_reminder_time"] == "21:30:00" and data["ev_plug_reminder_people"] == ["person.me"]
    assert data["ev_calendar_lead_min"] == 20.0 and data["charger_power_entity"] == CHARGER["charger_power_entity"]
    # emptied: the setting is gone
    e.runtime_data.set_charger_trips(sid, {"ev_calendar": "", "ev_calendar_filter": ""})
    await hass.async_block_till_done()
    assert "ev_calendar" not in e.subentries[sid].data and "ev_calendar_filter" not in e.subentries[sid].data
    # looking addresses up sends the location to OpenStreetMap: refused without the user's consent
    await client.send_json({"id": 3, "type": "homeems/charger_trips", "charger_id": sid,
                            "values": {"ev_calendar_distance": True, "ev_calendar_geocode": True}})
    res = await client.receive_json()
    assert not res["success"] and res["error"]["code"] == "consent_required"
    assert "ev_calendar_geocode" not in e.subentries[sid].data
    await client.send_json({"id": 4, "type": "homeems/charger_trips", "charger_id": sid,
                            "values": {"ev_calendar_distance": True, "ev_calendar_geocode": True}, "consent": True})
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    data = e.subentries[sid].data
    assert data["ev_calendar_geocode"] is True and data["ev_calendar_geocode_consent"]
    rt = e.runtime_data
    assert plan_payload(rt)["chargers"][0]["trips_conf"]["ev_calendar_geocode_consent"] == data["ev_calendar_geocode_consent"]
    # withdrawn: the consent and the addresses looked up are gone
    rt._geo = {"stationsplein 1, utrecht": [52.09, 5.11]}
    rt.set_charger_trips(sid, {"ev_calendar_geocode": False})
    assert rt._geo == {}
    await hass.async_block_till_done()
    data = e.subentries[sid].data
    assert "ev_calendar_geocode" not in data and "ev_calendar_geocode_consent" not in data
    assert e.runtime_data._geo == {}
    # a calendar link: only http(s) and webcal; empty removes it
    await client.send_json({"id": 5, "type": "homeems/charger_trips", "charger_id": sid,
                            "values": {"ev_calendar_url": "file:///etc/passwd"}})
    assert not (await client.receive_json())["success"]
    await client.send_json({"id": 6, "type": "homeems/charger_trips", "charger_id": sid,
                            "values": {"ev_calendar_url": "webcal://p01-caldav.icloud.com/published/2/abc"}})
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    assert e.subentries[sid].data["ev_calendar_url"] == "webcal://p01-caldav.icloud.com/published/2/abc"
    e.runtime_data.set_charger_trips(sid, {"ev_calendar_url": ""})
    await hass.async_block_till_done()
    assert "ev_calendar_url" not in e.subentries[sid].data


async def test_a_trip_from_an_ical_link(hass: HomeAssistant, freezer: FrozenDateTimeFactory, aioclient_mock) -> None:
    """A calendar link (.ics, webcal://) is read by HomeEMS itself: a weekly event gives the departure; a link that
    cannot be read keeps the trip and gives a notice after an hour."""
    from custom_components.homeems.websocket import plan_payload

    e = _entry(hass, ev_calendar_url="webcal://cal.example.org/private-abc/basic.ics", ev_calendar_lead_min=30)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    first = (dt_util.now() + timedelta(hours=3)).replace(second=0, microsecond=0) - timedelta(weeks=2)
    tz = str(dt_util.get_default_time_zone())
    feed = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:w\r\n"
            f"DTSTART;TZID={tz}:{first:%Y%m%dT%H%M%S}\r\nDURATION:PT1H\r\nRRULE:FREQ=WEEKLY\r\n"
            "SUMMARY:Training\r\nLOCATION:Sporthal\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
    aioclient_mock.get("https://cal.example.org/private-abc/basic.ics", text=feed)
    now = time.time()
    ch.trip_checked = 0.0
    await rt._refresh_trips(now)
    assert ch.trip is not None and ch.trip["title"] == "Training"
    assert ch.trip["start"] == pytest.approx((first + timedelta(weeks=2)).timestamp())
    assert rt.charger_deadline(ch, now) == pytest.approx(ch.trip["start"] - 1800)
    # the link itself is not sent to the dashboard: only its host
    conf = plan_payload(rt)["chargers"][0]["trips_conf"]
    assert conf["ev_calendar_url"] is None and conf["ev_calendar_url_host"] == "cal.example.org"
    # unreadable: the trip stays; after an hour a notice
    aioclient_mock.clear_requests()
    aioclient_mock.get("https://cal.example.org/private-abc/basic.ics", status=404)
    trip = ch.trip
    ch.trip_checked = 0.0
    await rt._refresh_trips(now + 60)
    assert ch.trip == trip and not [n for n in rt.notice_list() if n["kind"] == "ical"]
    ch.trip_checked = 0.0
    await rt._refresh_trips(now + 3700)
    bad = [n for n in rt.notice_list() if n["kind"] == "ical"]
    assert bad and bad[0]["params"]["error"] == "HTTP 404"
    # readable again: the notice goes
    aioclient_mock.clear_requests()
    aioclient_mock.get("https://cal.example.org/private-abc/basic.ics", text=feed)
    ch.trip_checked = 0.0
    await rt._refresh_trips(now + 3800)
    assert not [n for n in rt.notice_list() if n["kind"] == "ical"]


async def _two_calendars(hass: HomeAssistant, freezer: FrozenDateTimeFactory, **charger):
    """A charger with a calendar (a later trip, at an address) and a feed (an early one, set by the test)."""
    later, early = (dt_util.now() + timedelta(hours=h) for h in (30, 5))
    async_mock_service(hass, "calendar", "get_events", supports_response=SupportsResponse.ONLY, response={
        "calendar.trips": {"events": [{"start": later.isoformat(), "end": (later + timedelta(hours=1)).isoformat(),
                                       "summary": "Later", "location": "Street 1"}]}})
    e = _entry(hass, ev_calendar="calendar.trips", ev_calendar_url="https://example.com/a.ics", **charger)
    feed: list[list[dict] | None] = [[{"start": early.isoformat(), "end": (early + timedelta(hours=1)).isoformat(), "summary": "Early"}]]
    with patch("custom_components.homeems.runtime.HomeEMSRuntime._read_ical", side_effect=lambda *_a: feed[-1]):
        await _setup(hass, e, freezer)
    rt = e.runtime_data
    return rt, next(iter(rt.chargers.values())), feed


async def test_a_feed_that_cannot_be_read_keeps_its_trip(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """The other calendar can be read: its later trip does not take the place of the one in the feed."""
    rt, ch, feed = await _two_calendars(hass, freezer)
    assert ch.trip["title"] == "Early"
    with patch.object(rt, "_read_ical", side_effect=lambda *_a: feed[-1]):
        for shown, title in ((None, "Early"), ([], "Later"), (None, "Later")):
            feed.append(shown)
            await rt.async_refresh_trips()
            assert ch.trip["title"] == title


async def test_a_trip_skipped_while_the_calendar_is_read_stays_skipped(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    rt, ch, _feed = await _two_calendars(hass, freezer, ev_calendar_distance=True)
    with patch.object(rt, "_read_ical", return_value=[]):
        await rt.async_refresh_trips()
    assert ch.trip["title"] == "Later"
    found = asyncio.Event()

    async def slow(*_a) -> None:
        await found.wait()

    with patch.object(rt, "_read_ical", return_value=[]), patch.object(rt, "_locate", slow):
        ch.trip_checked = 0.0
        reading = hass.async_create_task(rt._refresh_trips(time.time()))
        for _ in range(9):
            await asyncio.sleep(0)
        rt.extras.skip_trip(ch, True)
        found.set()
        await reading
        assert ch.trip is None
        await rt._refresh_trips(time.time())
    assert ch.trip is None


async def test_a_trip_in_percent_only_for_a_known_car(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """What the calendar's trip needs in % depends on the car: known only once the car plugged in is recognised.
    Until then it is an estimate, for the car last recognised (else the charger's own settings)."""
    from custom_components.homeems.websocket import plan_payload

    car = {"vehicle_tag_entity": "select.goe_trx", "ev_charge_efficiency": 1.0}
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type="battery", title="Battery", data=BATTERY, unique_id=None),
        ConfigSubentryData(subentry_type="ev_charger", title="Driveway", unique_id=None,
                           data={**CHARGER, "ev_calendar": "calendar.trips", "ev_trip_reserve_km": 50,
                                 "ev_consumption": 20.0}),
        ConfigSubentryData(subentry_type="vehicle", title="Tesla", unique_id=None,
                           data={**car, "name": "Tesla", "vehicle_tag": "1", "ev_capacity_kwh": 75}),
    ])
    e.add_to_hass(hass)
    hass.states.async_set("select.goe_trx", "null")
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    tesla = next(iter(rt.vehicles.values()))
    now = time.time()
    ch.trip = {"at": now + 6 * 3600, "start": now + 7 * 3600, "title": "Visit", "location": "Office", "km": 313.0}
    ch.trip_applies = True
    # nothing plugged in, no car recognised ever: an estimate from the charger's settings
    ch.connected = False
    assert not rt.car_known(ch) and ch.estimate_car is None
    assert ch.trip_soc() == pytest.approx(min(100.0, (313 + 50) / (ch.own_soc.capacity_kwh / 20)))
    # the Tesla recognised by its tag: its own %, and known
    ch.connected = True
    rt._set_car(ch, tesla)
    tesla.range.reading(300, 50)  # 6 km per percent
    ch.car_known = rt.car_known(ch)
    assert ch.car_known and ch.trip_soc() == pytest.approx(363 / 6)
    c = plan_payload(rt)["chargers"][0]
    assert c["car_known"] and c["estimate_car"] is None
    # unplugged (or plugged in, the tag not seen yet): any car may come; the Tesla is the estimate
    ch.connected = False
    rt._set_car(ch, None)
    ch.car_known = rt.car_known(ch)
    assert not ch.car_known and ch.last_car is tesla and ch.trip_soc() == pytest.approx(363 / 6)
    c = plan_payload(rt)["chargers"][0]
    assert not c["car_known"] and c["estimate_car"] == "Tesla"
    rt._plug_reminders(now)
    trip = [n for n in rt.notice_list() if n["kind"] == "trip"]
    assert trip and trip[0]["params"]["car_known"] is False
    # the car last recognised survives a restart
    assert rt._data()["chargers"][ch.subentry_id]["last_car"] == tesla.subentry_id


async def test_the_consumption_set_on_the_charger_counts_for_a_car(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """A car whose range taught nothing yet: the distance goes by the consumption of the charger's form (a car has none)."""
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type="ev_charger", title="Driveway", unique_id=None, subentry_id="c1",
                           data={**CHARGER, "ev_calendar": "calendar.trips", "ev_trip_reserve_km": 0, "ev_consumption": 25.0}),
        ConfigSubentryData(subentry_type="vehicle", title="Tesla", unique_id=None, subentry_id="v1",
                           data={"name": "Tesla", "vehicle_charger": "c1", "ev_capacity_kwh": 60})])
    e.add_to_hass(hass)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    ch = rt.chargers["c1"]
    rt._set_car(ch, rt.vehicles["v1"])
    ch.trip = {"km": 200.0}
    assert ch.km_per_pct() == pytest.approx(60 / 25)
    assert ch.trip_soc() == pytest.approx(200 / 2.4)


async def test_the_calendar_is_read_before_the_first_plan_and_kept_over_a_restart(
        hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Right after a (re)start the plan must know the calendar's trip: without it, it takes the fixed departure (the
    next morning) and may start charging at once for a trip days away (seen: charging at 23:00 for Monday)."""
    start = dt_util.now() + timedelta(days=2, hours=3)
    async_mock_service(hass, "calendar", "get_events", supports_response=SupportsResponse.ONLY, response={
        "calendar.trips": {"events": [{"start": start.isoformat(), "end": (start + timedelta(hours=1)).isoformat(),
                                       "summary": "Work trip"}]}})
    e = _entry(hass, ev_calendar="calendar.trips", ev_calendar_lead_min=30)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    assert ch.trip and ch.trip["title"] == "Work trip"
    assert rt.charger_deadline(ch, time.time()) == pytest.approx(start.timestamp() - 1800)
    # saved with the rest, and back at once after a restart (before the calendar is read again)
    saved = rt._data()["chargers"][ch.subentry_id]["trip"]
    assert saved["at"] == pytest.approx(start.timestamp() - 1800)
    await rt.store.async_save(rt._data())
    ch.trip = None
    await rt._restore()
    assert ch.trip and ch.trip["title"] == "Work trip"


async def test_just_plugged_in_waits_for_the_tag_before_planning(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Seen: plugged in, the tag 10 s later; meanwhile a stale state of charge of the charger's own car gave a plan
    that started charging, and the quarter was held after the car was known. Now: no plan and no charging for the
    charger until the tag tells which car it is (at most CAR_ID_WAIT_S), and no quarter held in the first minutes."""
    from custom_components.homeems.parts.common import CAR_ID_WAIT_S

    car = {"vehicle_tag_entity": "select.goe_trx", "ev_charge_efficiency": 1.0}
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type="battery", title="Battery", data=BATTERY, unique_id=None),
        ConfigSubentryData(subentry_type="ev_charger", title="Driveway", data=CHARGER, unique_id=None),
        ConfigSubentryData(subentry_type="vehicle", title="Tesla", unique_id=None,
                           data={**car, "name": "Tesla", "vehicle_tag": "1", "ev_capacity_kwh": 75}),
    ])
    e.add_to_hass(hass)
    hass.states.async_set("select.goe_trx", "null")
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    tesla = next(iter(rt.vehicles.values()))
    now = time.time()
    ch.connected, ch.car, ch.session_start = True, None, now
    assert rt.identifying_car(ch, now)
    assert all(i.key != ch.subentry_id for i in rt._ev_inputs(now))  # not planned yet
    # the tag tells: planned as usual
    rt._set_car(ch, tesla)
    assert not rt.identifying_car(ch, now) and any(i.key == ch.subentry_id for i in rt._ev_inputs(now))
    # a tag that never comes: after the wait the charger is planned (with the estimate)
    rt._set_car(ch, None)
    assert not rt.identifying_car(ch, now + CAR_ID_WAIT_S + 1)
    # no cars with a tag: nothing to wait for
    tesla.tag_entity = None
    assert not rt.identifying_car(ch, now)


async def test_an_event_changed_on_the_dashboard_is_read_at_once(hass: HomeAssistant, freezer: FrozenDateTimeFactory,
                                                                 hass_ws_client) -> None:
    """The calendar card added or changed an event: homeems/trips_refresh reads the calendar now, not at the next
    quarter-hour read; only the chargers that follow that calendar."""
    from homeassistant.setup import async_setup_component

    from test_init import _set_states

    assert await async_setup_component(hass, "http", {})
    e = _entry(hass, ev_calendar="calendar.trips", ev_calendar_lead_min=30)
    # the sign-in tokens are made at the real time: keep the clock there
    _set_states(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    start = dt_util.now() + timedelta(hours=5)
    calls = async_mock_service(hass, "calendar", "get_events", supports_response=SupportsResponse.ONLY, response={
        "calendar.trips": {"events": [{"start": start.isoformat(), "end": (start + timedelta(hours=1)).isoformat(),
                                       "summary": "New from the card"}]}})
    ch.trip_checked = time.time()  # read just now: the regular read would wait
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "homeems/trips_refresh", "calendar": "calendar.other"})
    msg = await client.receive_json()
    assert msg["success"] and msg["result"]["chargers"] == 0 and not calls
    await client.send_json({"id": 2, "type": "homeems/trips_refresh", "calendar": "calendar.trips"})
    msg = await client.receive_json()
    assert msg["success"] and msg["result"]["chargers"] == 1
    assert len(calls) == 1 and ch.trip and ch.trip["title"] == "New from the card"


async def test_all_events_of_a_day_as_one_trip(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """With "all events of that day as one trip" on: home → office → client → home, each part from the place before,
    and the charge for the whole of it; off (the default): only the first event there and back."""
    e = _entry(hass, ev_calendar="calendar.trips", ev_calendar_distance=True, ev_calendar_lead_min=30,
               ev_trip_reserve_km=20, ev_consumption=20.0)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    home = (hass.config.latitude, hass.config.longitude)
    hass.states.async_set("zone.office", "0", {"friendly_name": "Office", "latitude": home[0] + 0.5, "longitude": home[1]})
    day = dt_util.start_of_local_day(dt_util.now() + timedelta(days=1))
    at = lambda h: (day + timedelta(hours=h)).isoformat()
    async_mock_service(hass, "calendar", "get_events", supports_response=SupportsResponse.ONLY, response={
        "calendar.trips": {"events": [
            {"start": at(9), "end": at(10), "summary": "Office day", "location": "Office"},
            {"start": at(12), "end": at(13), "summary": "Lunch"},
            {"start": at(14), "end": at(15), "summary": "Client", "location": f"{home[0] + 0.5}, {home[1] + 0.5}"},
            {"start": at(33), "end": at(34), "summary": "Next day", "location": "Office"}]}})
    ch.trip_checked = 0.0
    await rt._refresh_trips(time.time())
    one = ch.trip["km"]
    assert one == pytest.approx(2 * 55.6 * 1.3, abs=0.5) and "stops" not in ch.trip
    # switched on: the day as one trip
    ch.conf["ev_calendar_route"] = True
    ch.trip_checked = 0.0
    await rt._refresh_trips(time.time())
    stops = ch.trip["stops"]
    assert [s["title"] for s in stops] == ["Office day", "Lunch", "Client"]
    assert stops[0]["km"] == pytest.approx(55.6 * 1.3, abs=0.5) and stops[1]["km"] is None
    from custom_components.homeems.core.trips import road_km
    office = (home[0] + 0.5, home[1])
    assert stops[2]["km"] == pytest.approx(road_km(office, (home[0] + 0.5, home[1] + 0.5)), abs=0.1)  # from the office
    assert ch.trip["km"] == pytest.approx(stops[0]["km"] + stops[2]["km"] + ch.trip["back_km"], abs=0.2)
    assert ch.trip["km"] > one and ch.trip["title"] == "Office day"
    ch.target_soc = 50
    assert ch.goal_soc == pytest.approx(min(100, (ch.trip["km"] + 20) / 2.5), abs=0.1)
    from custom_components.homeems.websocket import plan_payload
    p = plan_payload(rt)["chargers"][0]["trip"]
    assert [s["km"] for s in p["stops"]] == [s["km"] for s in stops] and p["back_km"] == ch.trip["back_km"]
    assert p["stops"][2]["start"] == int((day + timedelta(hours=14)).timestamp() * 1000)


async def test_solar_to_spare_with_the_car_not_plugged_in(hass: HomeAssistant, freezer: FrozenDateTimeFactory, monkeypatch) -> None:
    """The home battery full, much delivered to the grid and no car plugged in: one message a day, to who is at home,
    and only while the sun still has enough for the car today."""
    from custom_components.homeems.core.solar import SolarForecast

    hass.states.async_set("person.me", "not_home", {})
    hass.states.async_set("person.you", "home", {})
    e = _entry(hass, ev_surplus_notify=True, ev_plug_reminder_people=["person.me", "person.you"])
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    rt.conf["solar_power_entity"] = "sensor.sun"
    monkeypatch.setattr(rt, "solar_w", lambda: 3500.0)
    monkeypatch.setattr(rt.notifier, "phones", lambda p: [f"phone_{p.split('.')[1]}"])
    now = time.time()
    ch.connected, rt.grid_w = False, -2500.0

    def sun(hours):
        rt._solar_now = SolarForecast([[(now - 3600, now + hours * 3600, 3500.0)]])

    def run(minutes=10):
        ch.surplus_w.clear()
        for k in range(minutes):
            rt._surplus_notices(now + k * 60)
        return [n for n in rt.notice_list() if n["kind"] == "surplus"]

    sun(3)
    hass.states.async_set("sensor.bat_soc", "60")
    assert not run()  # the battery still has room
    hass.states.async_set("sensor.bat_soc", "100")
    assert not run(9)  # not ten minutes yet
    rt.grid_w = -800.0
    assert not run()  # too little to charge with
    rt.grid_w = -2500.0
    sun(0.1)
    assert not run()  # about half an hour of it left: not worth it
    sun(3)
    hass.states.async_set("person.you", "not_home", {})
    assert not run()  # nobody there to plug it in
    hass.states.async_set("person.you", "home", {})
    got = run()
    assert len(got) == 1 and got[0]["params"]["kwh"] > 5 and got[0]["params"]["w"] == 2500
    assert [s[0] for s in rt.notifier.sent] == ["phone_you"]
    ch.connected = True
    assert not run(1)  # plugged in: gone
    ch.connected = False
    assert not run() and len(rt.notifier.sent) == 1  # once a day
    ch.surplus_day = None
    ch.conf = {**ch.conf, "ev_surplus_notify": False}
    assert not run()


async def test_the_efficiency_the_plan_counts_with_is_held_against_the_meters(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    e = _entry(hass)
    await _setup(hass, e, freezer)
    rt, now = e.runtime_data, time.time()
    bat = rt.battery
    cap = bat.adapter.reading().capacity_kwh
    rt.history = [{"s": 0, "bat": w} for w in (2500, 2500, 2500, -2500, -2500, -2500)]
    rt.set_battery_table([(500, 80), (2500, 92)])

    def notice():
        rt._efficiency_notice(now)
        return next((n for n in rt.notice_list() if n["kind"] == "efficiency"), None)

    bat.counter_stats = {"in_kwh": cap, "out_kwh": cap * 0.8, "roundtrip": 0.80}
    assert notice() is None  # too little to tell
    bat.counter_stats = {"in_kwh": 5 * cap, "out_kwh": 4 * cap, "roundtrip": 0.80}
    n = notice()
    assert n["level"] == "warning" and n["params"]["measured"] == 0.8 and n["params"]["plan"] == pytest.approx(0.92, abs=0.005)
    rt.dismiss_notice("efficiency")
    assert notice() is None
    rt.set_battery_table([(500, 80), (2500, 90)])  # another table, still too high: told again
    assert notice() is not None
    rt.set_battery_table([(500, 75), (2500, 81)])
    assert notice() is None and "efficiency" not in rt.notices.items
    rt.set_battery_table([(500, 60), (2500, 70)])
    assert notice()["level"] == "info"
    bat.eff_mode, bat.eff_learning = "internet", True  # follows what is measured by itself
    assert notice() is None


async def test_the_book_of_the_battery_goes_with_the_day(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Charging from the grid costs money, and is not a loss: the energy is in the battery at what it cost."""
    from custom_components.homeems.core.battery_control import ChargeCostLedger

    e = _entry(hass)
    await _setup(hass, e, freezer)
    rt, now = e.runtime_data, time.time()
    r = rt.battery.adapter.reading()
    stored = r.soc / 100 * r.capacity_kwh
    rt.battery.ledger, rt.ledger.days, rt.ledger.hours = ChargeCostLedger(stored, stored * 0.20), {}, {}
    rt.import_price, rt.export_price, rt._stored_change = 0.20, 0.05, 0.0
    for k in range(3):  # the state of charge has not moved yet
        rt._bookkeeping(now + k, 60, 2600.0, 2400.0)
        rt._record(now + k, 60, 2600.0, 2400.0)
    d = rt.ledger.day(dt_util.now().date().isoformat())
    assert d["stv"] == pytest.approx(0.12 * 0.20, abs=1e-3) and d["sav"] == pytest.approx(0.0, abs=1e-3)
    assert rt._stored_change == 0.0


@pytest.mark.parametrize("soc, late", [(60, False), (None, False), (15, True)])
async def test_a_car_that_had_enough_for_its_trip_is_not_late_when_the_trip_begins(hass, freezer, soc, late) -> None:
    """The trip needs little; once its time has passed the fixed target counts again. A car that had enough waits for the
    cheap hours of the night, one that had not charges on at once."""
    async_mock_service(hass, "calendar", "get_events", supports_response=SupportsResponse.ONLY, response={"calendar.a": {"events": []}})
    e = _entry(hass, ev_calendar="calendar.a", ev_consumption=20.0)
    await _setup(hass, e, freezer)
    rt, now = e.runtime_data, time.time()
    ch = next(iter(rt.chargers.values()))
    ch.connected, ch.mode, ch.target_soc = True, "smart", 80
    ch.soc.manual(now, soc or 15)
    ch.trip = {"at": now + 600, "start": now + 600, "km": 20.0, "title": "Shop"}
    req = rt._ev_inputs(now)[0].request
    if soc is None:  # charged for the trip: the control stops a hair below the goal, of a large battery over 0.1 kWh
        ch.soc.capacity_kwh = 90
        ch.soc.manual(now, ch.goal_soc - 0.15)
        req = rt._ev_inputs(now + 60)[0].request
        assert req.energy_kwh > 0.1
    else:
        assert (req.energy_kwh > 0.1) == late  # what this trip needs, at once
    assert ch.trip_applies and ch.goal_soc < 40
    req = rt._ev_inputs(now + 660)[0].request
    assert not ch.trip_applies and ch.goal_soc == 80 and req.energy_kwh > 5
    assert ch.overdue == late
