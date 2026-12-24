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


# --------------------------------------------------------------------- point 8: real tariff boundaries


def test_fixed_low_rate_from_2307_live_and_blocks_agree():
    """Live price and planner blocks switch at the same minute, 23:07, not at the next quarter."""
    f = FixedTariff(normal_price=0.30, low_price=0.20, low_start="23:07", low_end="06:53", weekend_low=False,
                    timezone="Europe/Amsterdam")
    switch = ts("2026-12-07T23:07:00+01:00")  # a Monday
    back = ts("2026-12-08T06:53:00+01:00")
    assert f.prices(switch - 1)[0] == 0.30 and f.prices(switch)[0] == 0.20
    blocks = f.blocks(ts("2026-12-07T22:00:00+01:00"), ts("2026-12-08T08:00:00+01:00"))
    assert [(b[0], b[1], b[2]) for b in blocks] == [
        (ts("2026-12-07T22:00:00+01:00"), switch, 0.30), (switch, back, 0.20), (back, ts("2026-12-08T08:00:00+01:00"), 0.30)]
    # every block's price is the live price over its whole length
    for b0, b1, imp, _ in blocks:
        assert f.prices(b0)[0] == imp and f.prices(b1 - 1)[0] == imp


def test_fixed_blocks_start_and_end_off_the_quarter_grid():
    f = FixedTariff(normal_price=0.30, low_price=0.20, low_start="23:07", low_end="07:00", weekend_low=False,
                    timezone="Europe/Amsterdam")
    start, end = ts("2026-12-07T23:01:30+01:00"), ts("2026-12-07T23:10:10+01:00")
    blocks = f.blocks(start, end)
    assert [(b[0], b[1], b[2]) for b in blocks] == [(start, ts("2026-12-07T23:07:00+01:00"), 0.30),
                                                   (ts("2026-12-07T23:07:00+01:00"), end, 0.20)]


def test_fixed_blocks_on_clock_change_days_follow_the_live_price():
    """Low rate 02:30-05:00: on 29 March 02:30 does not exist; on 25 October it occurs twice."""
    for day in ("2026-03-29", "2026-10-25"):
        f = FixedTariff(normal_price=0.30, low_price=0.20, low_start="02:30", low_end="05:00", weekend_low=False,
                        timezone="Europe/Amsterdam")
        start = datetime.fromisoformat(f"{day}T00:00:00+01:00").timestamp() - 3600
        end = start + 8 * 3600
        blocks = f.blocks(start, end)
        assert blocks[0][0] == start and blocks[-1][1] == end
        for (a0, a1, *_), (b0, *_r) in zip(blocks, blocks[1:]):
            assert a1 == b0
        for b0, b1, imp, _ in blocks:
            for t in (b0, (b0 + b1) / 2, b1 - 1):
                assert f.prices(t)[0] == imp, (day, t)


def test_fixed_blocks_weekend_and_net_metering_end_split_exactly():
    end_nm = ts("2026-12-12T10:10:00+01:00")  # a Saturday
    f = FixedTariff(normal_price=0.30, low_price=0.20, low_start="23:00", low_end="07:00", weekend_low=True,
                    export_price=0.05, net_metering=NetMetering(True, end_nm), timezone="Europe/Amsterdam")
    blocks = f.blocks(ts("2026-12-11T20:00:00+01:00"), ts("2026-12-12T12:00:00+01:00"))
    assert [b[0] for b in blocks] == [ts("2026-12-11T20:00:00+01:00"), ts("2026-12-11T23:00:00+01:00"), end_nm]
    assert blocks[1][3] == 0.20 and blocks[2][3] == 0.05


def test_timestamped_series_with_a_gap_keeps_the_gap():
    rows = [{"start": f"2026-12-07T{h:02d}:00:00+01:00", "end": f"2026-12-07T{h + 1:02d}:00:00+01:00", "value": 0.2}
            for h in range(10) if h != 5]
    blocks = parse_forecast({"data": rows}, "data")
    assert len(blocks) == 9
    t = DynamicTariff(import_blocks=blocks)
    assert t.prices(ts("2026-12-07T05:30:00+01:00")) is None  # unknown, not the neighbour's price
    assert t.horizon_end(ts("2026-12-07T01:00:00+01:00")) == ts("2026-12-07T05:00:00+01:00")
    assert all(b[0] != ts("2026-12-07T05:00:00+01:00") for b in t.blocks(blocks[0][0], blocks[-1][1]))
    # without end times the gap stays as well (not stretched over the missing hour)
    bare = [{"start": r["start"], "value": r["value"]} for r in rows]
    assert parse_forecast({"data": bare}, "data")[4][1] == ts("2026-12-07T05:00:00+01:00")


# --------------------------------------------------------------------- point 9: forecast error per horizon


def test_price_forecast_error_is_kept_per_horizon_and_survives_a_restart():
    from core.price_forecast import PriceForecaster

    pf = PriceForecaster()
    h0 = 1_800_000_000 // 3600 * 3600
    # forecasts for the same kind of hour, made 10 h, 30 h and 60 h ahead
    pf.made[h0] = {"24h": (h0 - 10 * 3600, 0.30)}
    pf.made[h0 + 3600] = {"48h": (h0 + 3600 - 30 * 3600, 0.20)}
    pf.made[h0 + 7200] = {"72h": (h0 + 7200 - 60 * 3600, 0.50)}
    pf.learn([(h0, h0 + 3 * 3600, 0.25)], h0 + 3 * 3600)
    by = pf.mae_by_horizon()
    assert by["24h"] == {"mae": 0.05, "n": 1}
    assert by["48h"] == {"mae": 0.05, "n": 1}
    assert by["72h"] == {"mae": 0.25, "n": 1}
    assert pf.info()["by_horizon"] == by
    again = PriceForecaster()
    again.restore(pf.to_dict())
    assert again.mae_by_horizon() == by


def test_blocks_split_on_every_export_boundary():
    """TODO P1-5: import €0.30 for one hour; export €0.20 (0-15 min), -€0.05 (15-30 min), €0.15 (30-60 min). The
    blocks follow every export change (before: one block with the export price of its start for the whole hour)."""
    t0 = ts("2026-12-21T12:00:00+00:00")
    q = 900.0
    tariff = DynamicTariff(import_blocks=[(t0, t0 + 4 * q, 0.30)],
                           export_blocks=[(t0, t0 + q, 0.20), (t0 + q, t0 + 2 * q, -0.05), (t0 + 2 * q, t0 + 4 * q, 0.15)])
    blocks = tariff.blocks(t0, t0 + 4 * q)
    assert [(b[0] - t0, b[1] - t0, b[2], b[3]) for b in blocks] == [
        (0.0, q, 0.30, 0.20), (q, 2 * q, 0.30, -0.05), (2 * q, 4 * q, 0.30, 0.15)]
    # the same from the market prices of an export rule, and with net metering ending inside the hour
    market = DynamicTariff(import_blocks=[(t0, t0 + 4 * q, 0.30)], export_rule=ExportRule(mode="market"),
                           market_blocks=[(t0, t0 + 2 * q, 0.10), (t0 + 2 * q, t0 + 4 * q, -0.02)],
                           net_metering=NetMetering(True, t0 + q))
    cuts = [b[0] - t0 for b in market.blocks(t0, t0 + 4 * q)]
    assert cuts == [0.0, q, 2 * q]
    # a part without an import price stays out (unknown), as before
    gap = DynamicTariff(import_blocks=[(t0, t0 + q, 0.30), (t0 + 2 * q, t0 + 3 * q, 0.31)],
                        export_blocks=[(t0, t0 + 3 * q, 0.05)])
    assert [(b[0] - t0, b[1] - t0) for b in gap.blocks(t0, t0 + 3 * q)] == [(0.0, q), (2 * q, 3 * q)]


def test_the_planner_sees_the_negative_export_quarter():
    """TODO P1-5: the planner's slots carry the export price of each quarter, the negative one included."""
    from core.consumption import ConsumptionForecast
    from core.grid import GridConnection
    from core.planner import make_plan
    from core.solar import SolarForecast

    t0 = ts("2026-12-21T12:00:00+00:00")
    q = 900.0
    tariff = DynamicTariff(import_blocks=[(t0, t0 + 4 * q, 0.30), (t0 + 4 * q, t0 + 40 * q, 0.30)],
                           export_blocks=[(t0, t0 + q, 0.20), (t0 + q, t0 + 2 * q, -0.05), (t0 + 2 * q, t0 + 40 * q, 0.15)])
    plan = make_plan(t0, tariff, ConsumptionForecast(), SolarForecast(), GridConnection(), None, [])
    exports = {s.start - t0: s.export_price for s in plan.slots if s.start < t0 + 4 * q}
    assert exports[q] == -0.05 and exports[0.0] == 0.20 and exports[3 * q] == 0.15
