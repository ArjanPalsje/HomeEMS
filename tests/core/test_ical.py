"""Events of an iCalendar feed (core/ical.py)."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from custom_components.homeems.core import ical
from custom_components.homeems.core.trips import next_departure

AMS = ZoneInfo("Europe/Amsterdam")


def _feed(*events: str) -> str:
    return "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n" + "".join(
        "BEGIN:VEVENT\r\n" + e.strip().replace("\n", "\r\n") + "\r\nEND:VEVENT\r\n" for e in events) + "END:VCALENDAR\r\n"


def _between(text, a, b):
    return ical.events_between(text, datetime(*a, tzinfo=AMS), datetime(*b, tzinfo=AMS), AMS)


def test_single_event_zones_text_and_folding():
    text = _feed("""UID:1
DTSTART;TZID=Europe/Amsterdam:20261221T090000
DTEND;TZID=Europe/Amsterdam:20261221T100000
SUMMARY:Klant bezoek\\, auto
LOCATION:Stationsplein 1\\,
  Utrecht
BEGIN:VALARM
DESCRIPTION:not the event
END:VALARM""", """UID:2
DTSTART:20261222T070000Z
DURATION:PT1H
SUMMARY:UTC""", """UID:3
DTSTART;TZID="W. Europe Standard Time":20261223T080000
SUMMARY:Outlook""", """UID:4
DTSTART;VALUE=DATE:20261224
SUMMARY:Hele dag""")
    ev = _between(text, (2026, 12, 20), (2027, 1, 3))
    assert [e["summary"] for e in ev] == ["Klant bezoek, auto", "UTC", "Outlook", "Hele dag"]
    assert ev[0]["start"] == "2026-12-21T09:00:00+01:00" and ev[0]["location"] == "Stationsplein 1, Utrecht"
    assert ev[0]["description"] == ""
    assert ev[1]["start"] == "2026-12-22T07:00:00+00:00" and ev[1]["end"] == "2026-12-22T08:00:00+00:00"
    assert ev[2]["start"] == "2026-12-23T08:00:00+01:00"
    assert ev[3]["start"] == "2026-12-24"      # a whole day: a date, no departure
    now = datetime(2026, 12, 20, 12, tzinfo=AMS).timestamp()
    trip = next_departure(ev, now, 15 * 60, "auto")
    assert trip["title"] == "Klant bezoek, auto" and trip["start"] == datetime(2026, 12, 21, 9, tzinfo=AMS).timestamp()


def test_weekly_with_exception_moved_and_summer_time():
    text = _feed("""UID:w
DTSTART;TZID=Europe/Amsterdam:20260302T080000
DTEND;TZID=Europe/Amsterdam:20260302T170000
RRULE:FREQ=WEEKLY;BYDAY=MO,TH;UNTIL=20260402T235959Z
EXDATE;TZID=Europe/Amsterdam:20260319T080000
SUMMARY:Werk""", """UID:w
RECURRENCE-ID;TZID=Europe/Amsterdam:20260326T080000
DTSTART;TZID=Europe/Amsterdam:20260326T100000
SUMMARY:Werk later""")
    ev = _between(text, (2026, 3, 16), (2026, 4, 10))
    got = [(e["start"], e["summary"]) for e in ev]
    assert got == [("2026-03-16T08:00:00+01:00", "Werk"),
                   ("2026-03-23T08:00:00+01:00", "Werk"),
                   ("2026-03-26T10:00:00+01:00", "Werk later"),
                   ("2026-03-30T08:00:00+02:00", "Werk"),      # summer time: still 8 o'clock
                   ("2026-04-02T08:00:00+02:00", "Werk")]


def test_daily_count_monthly_and_cancelled():
    text = _feed("""UID:d
DTSTART:20261228T060000Z
RRULE:FREQ=DAILY;INTERVAL=2;COUNT=3
SUMMARY:Om de dag""", """UID:m
DTSTART;TZID=Europe/Amsterdam:20260105T090000
RRULE:FREQ=MONTHLY;BYDAY=1MO
SUMMARY:Eerste maandag""", """UID:x
DTSTART;TZID=Europe/Amsterdam:20261229T090000
STATUS:CANCELLED
SUMMARY:Afgezegd""", """UID:y
DTSTART;TZID=Europe/Amsterdam:20260131T090000
RRULE:FREQ=MONTHLY
SUMMARY:De 31e""")
    ev = _between(text, (2026, 12, 20), (2027, 2, 10))
    got = [(e["start"][:16], e["summary"]) for e in ev]
    assert got == [("2026-12-28T06:00", "Om de dag"), ("2026-12-30T06:00", "Om de dag"), ("2026-12-31T09:00", "De 31e"),
                   ("2027-01-01T06:00", "Om de dag"), ("2027-01-04T09:00", "Eerste maandag"),
                   ("2027-01-31T09:00", "De 31e"), ("2027-02-01T09:00", "Eerste maandag")]


def test_webcal_and_floating_time():
    assert ical.to_url(" webcal://example.org/a.ics ") == "https://example.org/a.ics"
    assert ical.to_url("https://example.org/a.ics") == "https://example.org/a.ics"
    ev = _between(_feed("UID:f\nDTSTART:20261221T090000\nSUMMARY:Lokaal"), (2026, 12, 20), (2026, 12, 22))
    assert ev[0]["start"] == "2026-12-21T09:00:00+01:00"
    assert ical.events_between("geen agenda", datetime(2026, 1, 1, tzinfo=timezone.utc),
                               datetime(2027, 1, 1, tzinfo=timezone.utc), AMS) == []
