"""Charging on at a price below zero, the target in km, departures from a calendar, the reminder to plug in, the
notices of the bell and the savings of smart charging."""

from __future__ import annotations

from datetime import timedelta
import time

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
    from custom_components.homeems.websocket import plan_payload

    e = _entry(hass, ev_consumption=20.0)
    await _setup(hass, e, freezer)
    assert _entity(hass, "ev_target_km")
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    # 50 kWh at 20 kWh per 100 km: 2.5 km per percent, until the car's range teaches otherwise
    assert ch.km_per_pct() == pytest.approx(2.5)
    ch.target_soc = 80
    assert ch.goal_soc == 80
    ch.target_km = 150
    assert ch.goal_soc == pytest.approx(60.0)
    ch.range.reading(200, 50)  # the car: 200 km at 50 %
    assert ch.goal_soc == pytest.approx(37.5)
    c = plan_payload(rt)["chargers"][0]
    assert c["goal_soc"] == pytest.approx(37.5) and c["target_km"] == 150 and c["km_per_pct"] == 4.0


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
