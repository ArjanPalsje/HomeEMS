from datetime import datetime, timezone

from core.prices import coverage_end, merge_blocks, parse_forecast
from core.tariff import DynamicTariff, ExportRule, FixedTariff, NetMetering, PriceComposition


def ts(text: str) -> float:
    return datetime.fromisoformat(text).timestamp()


FRANK_LIKE = {
    "prices": [
        {"from": "2026-12-07T00:00:00+01:00", "till": "2026-12-07T00:15:00+01:00", "market_price": 0.25, "total_price_eur_kwh": 0.44},
        {"from": "2026-12-07T00:15:00+01:00", "till": "2026-12-07T00:30:00+01:00", "market_price": 0.20, "total_price_eur_kwh": 0.40},
    ],
    "full_block": {"from": "x", "till": "y"},
    "average_price": 0.5,
}

NORDPOOL_LIKE = {
    "raw_today": [
        {"start": "2026-12-07T00:00:00+01:00", "end": "2026-12-07T01:00:00+01:00", "value": 12.5},
        {"start": "2026-12-07T01:00:00+01:00", "end": "2026-12-07T02:00:00+01:00", "value": 10.0},
    ],
    "today": [12.5, 10.0],
}


def test_parse_frank_total_and_market():
    blocks = parse_forecast(FRANK_LIKE, attribute="prices")
    assert [round(b[2], 2) for b in blocks] == [0.44, 0.40]
    assert blocks[0][1] - blocks[0][0] == 900
    market = parse_forecast(FRANK_LIKE, attribute="prices", value_key="market_price")
    assert [b[2] for b in market] == [0.25, 0.20]


def test_parse_auto_detect_and_scale():
    blocks = parse_forecast(NORDPOOL_LIKE, scale=0.01)
    assert len(blocks) == 2
    assert abs(blocks[0][2] - 0.125) < 1e-9
    assert blocks[1][1] - blocks[1][0] == 3600


def test_missing_end_is_derived():
    data = {"forecast": [{"time": "2026-12-07T00:00:00+00:00", "price": 1}, {"time": "2026-12-07T00:15:00+00:00", "price": 2}]}
    blocks = parse_forecast(data)
    assert [b[1] - b[0] for b in blocks] == [900, 900]


def test_merge_and_coverage():
    a = [(0.0, 900.0, 1.0), (900.0, 1800.0, 2.0)]
    b = [(1800.0, 2700.0, 3.0)]
    merged = merge_blocks(a, b)
    assert coverage_end(merged, 100) == 2700


def test_composition_and_export_rules():
    comp = PriceComposition(all_in=False, markup_pct=0, markup_fixed=0.02, energy_tax=0.1, vat_pct=21)
    assert abs(comp.apply(0.1) - (0.22 * 1.21)) < 1e-9
    t = DynamicTariff(import_blocks=[(0, 900, 0.1)], composition=comp, export_rule=ExportRule(mode="market", adjust=-0.01))
    imp, exp = t.prices(10)
    assert abs(imp - 0.2662) < 1e-9 and abs(exp - 0.09) < 1e-9


def test_net_metering_until_date():
    end = ts("2027-01-01T00:00:00+01:00")
    t = DynamicTariff(
        import_blocks=[(end - 900, end, 0.3), (end, end + 900, 0.3)],
        export_rule=ExportRule(mode="fixed", fixed_price=0.05),
        net_metering=NetMetering(True, end),
    )
    assert t.prices(end - 10) == (0.3, 0.3)
    assert t.prices(end + 10) == (0.3, 0.05)
    blocks = t.blocks(end - 900, end + 900)
    assert [b[3] for b in blocks] == [0.3, 0.05]


def test_fixed_dual_tariff():
    f = FixedTariff(normal_price=0.30, low_price=0.20, low_start="23:00", low_end="07:00", weekend_low=True,
                    export_price=0.07, timezone="Europe/Amsterdam")
    monday_noon = ts("2026-12-07T12:00:00+01:00")
    monday_night = ts("2026-12-07T23:30:00+01:00")
    saturday_noon = ts("2026-12-12T12:00:00+01:00")
    assert f.prices(monday_noon) == (0.30, 0.07)
    assert f.prices(monday_night) == (0.20, 0.07)
    assert f.prices(saturday_noon) == (0.20, 0.07)
    single = FixedTariff(normal_price=0.25, export_price=0.0, net_metering=NetMetering(True, None))
    assert single.prices(monday_night) == (0.25, 0.25)


def test_fixed_blocks_merge():
    f = FixedTariff(normal_price=0.3, low_price=0.2, timezone="UTC", low_start="00:00", low_end="06:00", weekend_low=False)
    start = datetime(2026, 12, 7, 0, 0, tzinfo=timezone.utc).timestamp()
    blocks = f.blocks(start, start + 12 * 3600)
    assert len(blocks) == 2
    assert blocks[0][1] - blocks[0][0] == 6 * 3600
