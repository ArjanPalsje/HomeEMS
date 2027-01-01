"""Point 15: departures in the local calendar across both clock changes (Europe/Amsterdam)."""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from custom_components.homeems.parts.common import next_occurrence

AMS = ZoneInfo("Europe/Amsterdam")


def test_a_day_later_over_the_spring_change_is_seven_on_the_next_date():
    now = datetime(2026, 3, 28, 20, 0, tzinfo=AMS)
    dep = next_occurrence(time(7, 0), now, days_later=1)
    assert (dep.month, dep.day, dep.hour, dep.minute) == (3, 30, 7, 0)
    nxt = next_occurrence(time(7, 0), now)
    assert (nxt.day, nxt.hour) == (29, 7)
    assert nxt.timestamp() - now.timestamp() == 10 * 3600  # a day of 23 h: 11 h of clock time, 10 real hours


def test_a_day_later_over_the_autumn_change_is_seven_on_the_next_date():
    now = datetime(2026, 10, 24, 20, 0, tzinfo=AMS)
    dep = next_occurrence(time(7, 0), now, days_later=1)
    assert (dep.month, dep.day, dep.hour) == (10, 26, 7)
    assert next_occurrence(time(7, 0), now).timestamp() - now.timestamp() == 12 * 3600


def test_a_time_in_the_skipped_hour_is_just_after_the_jump_and_a_double_one_the_first():
    now = datetime(2026, 3, 28, 20, 0, tzinfo=AMS)
    skipped = next_occurrence(time(2, 30), now)
    assert (skipped.day, skipped.hour, skipped.minute) == (29, 3, 30)
    now = datetime(2026, 10, 24, 20, 0, tzinfo=AMS)
    double = next_occurrence(time(2, 30), now)
    assert double.utcoffset().total_seconds() == 7200  # the first 02:30 (summer time)


def test_the_next_time_is_never_in_the_past():
    """Also in the hour that comes twice, where the clock says it is still to come."""
    for start in (datetime(2026, 3, 28, 20, tzinfo=UTC), datetime(2026, 10, 24, 20, tzinfo=UTC)):
        for minute in range(0, 1440, 5):
            now = (start + timedelta(minutes=minute)).astimezone(AMS)
            for q in range(96):
                nxt = next_occurrence(time(q // 4, q % 4 * 15), now)
                assert 0 < nxt.timestamp() - now.timestamp() <= 25 * 3600, (now, nxt)
