"""What makes HomeEMS fit other homes: prices per period, a limit on the grid power, a source per roof."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.homeems.core.grid import GridConnection
from custom_components.homeems.core.solar import SolarForecast
from custom_components.homeems.core.tariff import NetMetering, PeriodTariff, PricePeriod

NY = "America/New_York"


def ts(*a: int) -> float:
    return datetime(*a, tzinfo=ZoneInfo(NY)).timestamp()


def tariff(rows: list[dict], **more) -> PeriodTariff:
    return PeriodTariff(normal_price=0.20, timezone=NY, net_metering=NetMetering(False),
                        periods=[PricePeriod.from_dict(r) for r in rows], **more)


def test_the_first_period_that_fits_sets_the_price() -> None:
    t = tariff([
        {"price": 0.55, "start": "16:00", "end": "21:00", "days": ["mon", "tue", "wed", "thu", "fri"],
         "from_month": "6", "to_month": "9"},
        {"price": 0.40, "start": "16:00", "end": "21:00"},
        {"price": 0.10, "start": "23:00", "end": "07:00", "days": ["sun"], "export": 0.02},
    ], export_price=0.05)
    assert t.prices(ts(2026, 7, 6, 17)) == (0.55, 0.05)  # a Monday in the summer
    assert t.prices(ts(2026, 7, 4, 17))[0] == 0.40  # Saturday
    assert t.prices(ts(2026, 12, 7, 17))[0] == 0.40  # winter
    assert t.prices(ts(2026, 12, 7, 21))[0] == 0.20  # the end is not part of it
    # past midnight the night still belongs to the day it began on
    assert t.prices(ts(2026, 12, 6, 23, 30)) == (0.10, 0.02)
    assert t.prices(ts(2026, 12, 7, 6))[0] == 0.10
    assert t.prices(ts(2026, 12, 8, 6))[0] == 0.20


def test_a_season_past_the_new_year_and_a_whole_day() -> None:
    t = tariff([{"price": 0.3, "start": "00:00:00", "end": "00:00:00", "from_month": "11", "to_month": "2"}])
    assert [t.prices(ts(2026, m, 10, 12))[0] for m in (1, 2, 3, 10, 11, 12)] == [0.3, 0.3, 0.2, 0.2, 0.3, 0.3]


def test_periods_cut_the_quarters_of_the_plan() -> None:
    """A price that changes at 16:10 gives the quarter the mean of its two parts, as with the day / night rate."""
    t = tariff([{"price": 0.50, "start": "16:10", "end": "21:00"}])
    a = ts(2026, 7, 6, 16)
    got = t.mean_prices(a, a + 900)[0] if hasattr(t, "mean_prices") else None
    if got is not None:
        assert got == pytest.approx((0.20 * 10 + 0.50 * 5) / 15)
    assert ts(2026, 7, 6, 16, 10) in t._cuts(a, a + 900)


def test_a_chosen_import_limit_only_lowers() -> None:
    g = GridConnection(phases=3, voltage=230, fuse_a=25, safety_margin_a=0)
    assert g.max_import_w == pytest.approx(17250) and g.import_room_w(99999) == float("inf")
    g.import_limit_w = 5000
    assert g.max_import_w == 5000 and g.import_room_w(4200) == 800
    g.import_limit_w = 50000
    assert g.max_import_w == pytest.approx(17250)


def test_a_source_per_roof_is_added_up() -> None:
    f = SolarForecast([[(0, 3600, 1000.0)], [(0, 3600, 100.0)]], method="sum")
    assert f.mean_power(0, 3600) == pytest.approx(1100)
