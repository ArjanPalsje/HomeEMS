"""Departures from a calendar, the distance of a trip, the notices of the bell and the savings of smart charging."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from core.ev import immediate_cost
from core.notices import NoticeBoard
from core.report import EnergyLedger
from core.trips import haversine_km, match_zone, next_departure, parse_coords, road_km, trip_soc

T0 = datetime(2026, 12, 18, 8, 0, tzinfo=timezone.utc)


def _ev(start: datetime | str, title: str = "Meeting", location: str = "", description: str = "") -> dict:
    return {"start": start.isoformat() if isinstance(start, datetime) else start, "summary": title,
            "location": location, "description": description}


def test_the_first_timed_event_still_to_come_is_the_departure() -> None:
    now = T0.timestamp()
    events = [
        _ev("2026-12-19", "Whole day"),  # a date without a time: not a departure
        _ev(T0 + timedelta(minutes=10), "Too soon"),  # its departure (15 min before) has passed
        _ev(T0 + timedelta(hours=5), "Later"),
        _ev(T0 + timedelta(hours=2), "First", "Office"),
    ]
    trip = next_departure(events, now, 15 * 60)
    assert trip["title"] == "First" and trip["location"] == "Office"
    assert trip["at"] == pytest.approx((T0 + timedelta(hours=2, minutes=-15)).timestamp())
    # only events with the word (in the title or the description, any case)
    events.append(_ev(T0 + timedelta(hours=3), "Dentist", description="with the CAR"))
    assert next_departure(events, now, 0, "car")["title"] == "Dentist"
    assert next_departure(events, now, 0, "boat") is None


def test_where_a_location_is() -> None:
    assert parse_coords("52.09, 5.12") == (52.09, 5.12)
    assert parse_coords("52.09 5.12") == (52.09, 5.12)
    assert parse_coords("Main street 5, Utrecht") is None
    assert parse_coords("95, 5") is None
    zones = [("Office", 52.0, 5.0), ("Home", 51.0, 4.0), ("Gym", 50.0, 3.0)]
    assert match_zone("office", zones) == (52.0, 5.0)
    assert match_zone("Meeting at the Office Utrecht", zones) == (52.0, 5.0)
    assert match_zone("Gymnasium", zones) is None  # a short name only as the whole location
    assert match_zone("Somewhere", zones) is None


def test_the_distance_and_what_a_trip_needs() -> None:
    # one degree of latitude is about 111 km; by road 1.3 times that
    assert haversine_km((52.0, 5.0), (53.0, 5.0)) == pytest.approx(111.2, abs=0.2)
    assert road_km((52.0, 5.0), (53.0, 5.0)) == pytest.approx(144.6, abs=0.3)
    # 200 km there and back plus 30 km reserve at 4 km per percent: 57.5 %
    assert trip_soc(200, 30, 4.0) == pytest.approx(57.5)
    assert trip_soc(2000, 30, 4.0) == 100.0
    assert trip_soc(200, 30, None) is None


def test_charging_at_once_against_the_prices_of_the_session() -> None:
    t = T0.timestamp()
    prices = [(t, 0.40), (t + 3600, 0.10)]
    # 11 kWh at 11 kW: one hour at 0.40
    assert immediate_cost(prices, t, 11, 11) == pytest.approx(4.40)
    # 22 kWh: an hour at 0.40, an hour at 0.10
    assert immediate_cost(prices, t, 22, 11) == pytest.approx(5.50)
    # plugged in before the first price known: that price
    assert immediate_cost(prices, t - 1800, 11, 11) == pytest.approx(4.40)
    assert immediate_cost([], t, 11, 11) is None


def test_smart_charging_counts_in_what_was_saved() -> None:
    led = EnergyLedger()
    led.add_ev_session("2026-12-03", 20.0, 2.5)
    led.add_ev_session("2026-12-10", 10.0, 1.0)
    m = led.month(2026, 12)
    assert m["evn"] == 2 and m["evkwh"] == pytest.approx(30.0) and m["evsav"] == pytest.approx(3.5)
    assert m["tsav"] == pytest.approx(3.5)
    restored = EnergyLedger()
    restored.restore(led.to_dict())
    assert restored.month(2026, 12)["evsav"] == pytest.approx(3.5)


def test_notices_come_go_and_stay_dismissed() -> None:
    b = NoticeBoard()
    assert b.post("plug_x", "plug", 100.0, "warning", {"kwh": 5}, until=1000.0)
    assert b.post("negative_now", "negative_now", 200.0)
    assert [n["id"] for n in b.active(300.0)] == ["plug_x", "negative_now"]  # the warning first
    # posting again updates it, it is not new
    assert not b.post("plug_x", "plug", 400.0, "warning", {"kwh": 4}, until=1000.0)
    assert b.active(400.0)[0]["params"] == {"kwh": 4} and b.active(400.0)[0]["since"] == 100.0
    # dismissed: away until it is something new
    assert b.dismiss("negative_now")
    assert [n["id"] for n in b.active(400.0)] == ["plug_x"]
    assert not b.post("negative_now", "negative_now", 500.0)
    assert [n["id"] for n in b.active(500.0)] == ["plug_x"]
    b.post("soon", "negative_soon", 500.0, key="13:00")
    b.dismiss("soon")
    assert b.post("soon", "negative_soon", 600.0, key="14:00")  # another stretch: shown again
    assert "soon" in [n["id"] for n in b.active(600.0)]
    # ended by itself
    assert "plug_x" not in [n["id"] for n in b.active(1000.0)]
    again = NoticeBoard()
    again.restore(b.to_dict())
    assert [n["id"] for n in again.active(1000.0)] == [n["id"] for n in b.active(1000.0)]
    assert again.items["negative_now"]["dismissed"]


def test_the_events_of_one_day_as_one_trip():
    """Home → each event of that day in turn → home: the distance of each part; an event without a known place is
    skipped (the car stays where it was); a whole-day event, one of another day and one without the word are no stop."""
    from core.trips import day_stops, route_km

    day0 = 1_800_000_000.0
    ev = lambda h, title, loc="", desc="": {"start": _iso(day0 + h * 3600), "summary": title, "location": loc, "description": desc}
    events = [ev(13, "Client B", "52.5, 5.0"), ev(9, "Client A", "52.2, 5.0"), ev(11, "Lunch"),
              {"start": "2027-01-15", "summary": "Holiday"}, ev(30, "Tomorrow", "53, 5"), ev(15, "Private", "52.1, 5.0")]
    stops = day_stops(events, day0 + 9 * 3600, day0 + 24 * 3600)
    assert [s["title"] for s in stops] == ["Client A", "Lunch", "Client B", "Private"]
    assert [s["title"] for s in day_stops(events, day0 + 9 * 3600, day0 + 24 * 3600, "client")] == ["Client A", "Client B"]
    home = (52.0, 5.0)
    legs, back, total = route_km(home, [(52.2, 5.0), None, (52.5, 5.0)])
    assert legs[0] == pytest.approx(road_km(home, (52.2, 5.0))) and legs[1] is None
    assert legs[2] == pytest.approx(road_km((52.2, 5.0), (52.5, 5.0)))  # from client A, not from home
    assert back == pytest.approx(road_km((52.5, 5.0), home))
    assert total == pytest.approx(legs[0] + legs[2] + back)
    # one event: there and back, as before
    _, back1, total1 = route_km(home, [(52.5, 5.0)])
    assert total1 == pytest.approx(2 * road_km(home, (52.5, 5.0)))


def _iso(ts: float) -> str:
    from datetime import datetime, timezone
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()
