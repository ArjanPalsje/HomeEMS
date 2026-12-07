"""Price types: day blocks (24 / 96), profile from history, export below import."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from core import prices, tariff

TZ = ZoneInfo("Europe/Berlin")


def day(y, m, d):
    start = datetime(y, m, d, tzinfo=TZ)
    end = datetime.combine(start.date() + timedelta(days=1), datetime.min.time(), TZ)
    return start.timestamp(), end.timestamp()


def test_24_hourly_values():
    d0, d1 = day(2026, 12, 7)
    blocks = prices.parse_day({"today": list(range(24))}, "today", d0, d1)
    assert len(blocks) == 24
    assert blocks[0] == (d0, d0 + 3600, 0)
    assert blocks[13][2] == 13 and blocks[-1][1] == d1


def test_96_quarter_values_with_scale():
    d0, d1 = day(2026, 12, 7)
    blocks = prices.parse_day({"today": [100.0] * 96}, "today", d0, d1, scale=0.001)
    assert len(blocks) == 96
    assert blocks[1][0] - blocks[0][0] == 900
    assert blocks[0][2] == pytest.approx(0.1)


def test_dst_day_has_23_hours():
    d0, d1 = day(2026, 3, 29)  # clocks go forward
    assert d1 - d0 == 23 * 3600
    blocks = prices.parse_day({"today": [1.0] * 23}, "today", d0, d1)
    assert len(blocks) == 23 and all(b[1] - b[0] == 3600 for b in blocks)


def test_gaps_and_timestamped_lists_still_work():
    d0, d1 = day(2026, 12, 7)
    vals = [0.2] * 24
    vals[5] = None
    assert len(prices.parse_day({"today": vals}, "today", d0, d1)) == 23
    rows = [{"start": datetime(2026, 12, 7, h, tzinfo=TZ).isoformat(), "value": h / 10} for h in range(24)]
    blocks = prices.parse_day({"data": rows}, "data", d0, d1)
    assert len(blocks) == 24 and blocks[3][2] == pytest.approx(0.3)


def test_profile_from_history_follows_time_of_day():
    def offset(ts):
        t = datetime.fromtimestamp(ts, TZ)
        return t.hour * 3600 + t.minute * 60 + t.second

    start = datetime(2026, 12, 1, tzinfo=TZ).timestamp()
    points = []
    for d in range(6):
        for h in range(24):
            points.append((start + d * 86400 + h * 3600, 0.10 if h < 6 else 0.30))
    until = start + 6 * 86400
    prof = prices.profile_from_history(points, 900, offset, until, days=7)
    assert prof[0] == pytest.approx(0.10) and prof[4 * 5 + 3] == pytest.approx(0.10)
    assert prof[4 * 12] == pytest.approx(0.30)
    blocks = prices.blocks_from_profile(prof, until, until + 86400, 900, offset, fallback=0.5)
    assert len(blocks) == 96
    assert blocks[0][2] == pytest.approx(0.10) and blocks[60][2] == pytest.approx(0.30)


def test_export_import_minus_dynamic():
    t0 = 1_800_000_000.0
    tar = tariff.DynamicTariff(import_blocks=[(t0, t0 + 3600, 0.30)],
                               export_rule=tariff.ExportRule(mode="import_minus", below=0.02))
    imp, exp = tar.prices(t0 + 10)
    assert imp == pytest.approx(0.30) and exp == pytest.approx(0.28)


def test_export_import_minus_day_night_and_floor():
    tar = tariff.FixedTariff(normal_price=0.30, low_price=0.01, low_start="23:00", low_end="07:00", weekend_low=False,
                             export_mode="import_minus", export_below=0.02, export_floor_zero=True,
                             timezone="Europe/Berlin")
    day_ts = datetime(2026, 12, 8, 12, tzinfo=TZ).timestamp()  # Tuesday
    night_ts = datetime(2026, 12, 8, 2, tzinfo=TZ).timestamp()
    assert tar.prices(day_ts) == (pytest.approx(0.30), pytest.approx(0.28))
    assert tar.prices(night_ts) == (pytest.approx(0.01), 0.0)  # floored at zero


def test_net_metering_beats_import_minus():
    tar = tariff.FixedTariff(normal_price=0.30, export_mode="import_minus", export_below=0.05,
                             net_metering=tariff.NetMetering(True, None), timezone="UTC")
    assert tar.prices(1_800_000_000.0) == (0.30, 0.30)
