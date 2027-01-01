"""Export costs and the end of net metering, prices below zero (curtailing, extra use) and the reports."""

from datetime import date

from custom_components.homeems.core.curtail import FREE, LIMIT, OFF, CurtailInputs, SolarLimiter
from custom_components.homeems.core.flexload import (
    KIND_HEATING, KIND_SWITCHED, LEVEL_BOOST, LEVEL_SURPLUS, FlexSpec, plan_flex,
)
from custom_components.homeems.core.report import EnergyLedger, month_back
from custom_components.homeems.core.report_pdf import ReportContext, build_report
from custom_components.homeems.core.tariff import DynamicTariff, ExportRule, FixedTariff, NetMetering
from custom_components.homeems.core.timeline import Slot


def test_export_costs_and_net_metering():
    t = FixedTariff(normal_price=0.30, export_price=0.08, export_cost=0.11,
                    net_metering=NetMetering(True, 1_000_000.0))
    assert t.prices(10.0) == (0.30, 0.30 - 0.11)  # while netting: the import price minus the costs
    assert t.prices(10.0, netting=False) == (0.30, 0.08 - 0.11)
    assert t.prices(2_000_000.0) == (0.30, 0.08 - 0.11)  # after the end
    d = DynamicTariff(import_blocks=[(0.0, 3600.0, 0.25)], export_rule=ExportRule(mode="market", adjust=-0.01),
                      net_metering=NetMetering(True, None), export_cost=0.02)
    imp, exp = d.prices(100.0)
    assert imp == 0.25 and abs(exp - 0.23) < 1e-9
    assert abs(d.prices(100.0, netting=False)[1] - (0.25 - 0.01 - 0.02)) < 1e-9


def _ci(now, ip, ep, grid, solar=None, room=False, peak=4000.0, use=0.0, surplus=0.0):
    return CurtailInputs(now, ip, ep, grid, solar, room, peak, use, surplus)


def test_limiter_number_follows_the_grid_to_zero():
    lim = SolarLimiter()
    assert lim.number(_ci(0, 0.25, 0.05, -1500, 2500)) is None and lim.state == FREE  # export pays: no limit
    # export price below zero: limits only after delivering for a while
    assert lim.number(_ci(1, 0.20, -0.05, -1500, 2500)) is None
    first = lim.number(_ci(30, 0.20, -0.05, -1500, 2500))
    assert lim.state == LIMIT and first is not None and first < 2500
    # a simple plant: the house uses 1000 W, the panels could give 2500 W
    produce = min(2500.0, first)
    now = 30.0
    for _ in range(40):
        now += 10
        limit = lim.number(_ci(now, 0.20, -0.05, 1000 - produce, produce))
        produce = min(2500.0, limit if limit is not None else 2500.0)
    assert abs(1000 - produce) <= 60  # nothing delivered any more
    # the battery can take more: the limit goes up again until it is gone
    for _ in range(30):
        now += 10
        if lim.number(_ci(now, 0.20, -0.05, 0, produce, room=True)) is None:
            break
        produce = lim.limit_w
    assert lim.state == FREE
    # import price below zero: off
    assert lim.number(_ci(now + 10, -0.02, -0.05, 500, 0)) == 0.0 and lim.state == OFF
    assert lim.number(_ci(now + 20, 0.10, 0.02, 500, 0)) is None and lim.state == FREE


def test_limiter_switch_weighs_delivering_against_importing():
    lim = SolarLimiter()
    # delivering 2 kW at -0.05 costs 0.10/h; importing 0.5 kW at 0.25 costs 0.125/h: stay on
    assert lim.switch(_ci(1000, 0.25, -0.05, -2000, use=500, surplus=2000))
    # at -0.10 delivering costs 0.20/h: off, once the measured export has shown that for START_S
    assert lim.switch(_ci(1000, 0.25, -0.10, -2000, use=500, surplus=2000))
    assert not lim.switch(_ci(1020, 0.25, -0.10, -2000, use=500, surplus=2000)) and lim.state == OFF
    assert not lim.switch(_ci(1100, 0.25, 0.05, 500, use=500))  # not back on within 5 minutes
    assert lim.switch(_ci(1400, 0.25, 0.05, 500, use=500))
    assert not lim.switch(_ci(2000, -0.01, -0.01, 500, use=500))  # import price below zero: off


def _slots(prices, solar=0.0, load=300.0):
    return [Slot(start=k * 900.0, end=(k + 1) * 900.0, import_price=p, export_price=p - 0.02, solar_w=solar,
                 load_w=load) for k, p in enumerate(prices)]


def test_flexible_loads_run_extra_at_negative_prices():
    prices = [0.30] * 8 + [-0.05] * 4 + [0.30] * 8
    heat = plan_flex(_slots(prices), FlexSpec(KIND_HEATING, 2000.0, cheap_pct=0, expensive_pct=0, run_negative=True), 0.0)
    assert [lv == LEVEL_BOOST for lv in heat.levels] == [p < 0 for p in prices]
    off = plan_flex(_slots(prices), FlexSpec(KIND_HEATING, 2000.0, cheap_pct=0, expensive_pct=0), 0.0)
    assert LEVEL_BOOST not in off.levels
    pump = plan_flex(_slots(prices), FlexSpec(KIND_SWITCHED, 500.0, run_negative=True), 0.0)
    assert [lv == LEVEL_SURPLUS for lv in pump.levels] == [p < 0 for p in prices]


def _ledger() -> EnergyLedger:
    led = EnergyLedger()
    for d in (3, 4, 28):
        for h in range(24):
            solar = 2000.0 if 10 <= h < 14 else 0.0
            grid = 500.0 - solar  # the house 500 W
            ip = -0.05 if (d == 4 and h == 12) else 0.25
            led.add(f"2026-11-{d:02d}", 3600.0, grid, 0.0, solar, ip, ip - 0.02 if ip > 0 else -0.08, 0.07,
                    {"dw": 1000.0 if h == 20 else 0.0}, curtailed=d == 4 and h == 12)
    led.add("2026-12-01", 3600.0, 1000.0, -500.0, 0.0, 0.30, 0.28, 0.07)
    return led


def test_ledger_month_year_and_storage():
    led = _ledger()
    m = led.month(2026, 11)
    assert m["days"] == 3 and m["length"] == 30 and m["first"] == "2026-11-03"
    assert abs(m["imp"] - 3 * 20 * 0.5) < 1e-6 and abs(m["exp"] - 3 * 4 * 1.5) < 1e-6
    assert abs(m["sol"] - 3 * 8) < 1e-6 and abs(m["use"] - 3 * 12) < 1e-6
    assert abs(m["dev"]["dw"] - 3.0) < 1e-6 and abs(m["neg_s"] - 3600) < 1e-6 and abs(m["cut_s"] - 3600) < 1e-6
    assert abs(m["ncost"] - 1.5 * 0.08) < 1e-6 and m["self_suff"] is not None
    # net metering: export earned (import - 0.02) where without it 0.07
    assert m["net"] > 0
    y = led.year(2026)
    assert y["days"] == 4 and [r["days"] for r in y["rows"]][10:] == [3, 1]
    assert led.periods() == ["2026-12", "2026-11", "2026"]
    led.add("2025-10-31", 0.0, 0.0, 0.0, None, None, None, None, hour=3, gap_s=3600.0)  # only a gap: nothing to report
    assert led.periods() == ["2026-12", "2026-11", "2026"]
    r = EnergyLedger()
    r.restore(led.to_dict())
    assert abs(r.month(2026, 11)["cost"] - m["cost"]) < 1e-3 and r.has_solar
    assert month_back(date(2026, 1, 15)) == (2025, 12)


def test_report_pdf_in_both_languages():
    led = _ledger()
    for lang in ("nl", "en"):
        ctx = ReportContext(lang=lang, today=date(2026, 12, 11), devices={"dw": "Vaatwasser"}, has_battery=True,
                            has_solar=True, net_end=date(2027, 1, 1), net_enabled=True)
        for data in (led.month(2026, 11), led.year(2026), led.month(2025, 3)):
            pdf = build_report(data, ctx)
            assert pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF") and b"/Count 1" in pdf
    # the euro sign and accents are written in the Windows encoding (\200 is the euro)
    pdf = build_report(led.month(2026, 11), ReportContext(lang="nl", has_battery=True))
    assert b"\\200" in pdf


def test_report_periods_are_checked():
    from custom_components.homeems.core.report import valid_period

    for ok in ("2026", "2026-01", "2026-12", "1999-06"):
        assert valid_period(ok), ok
    for bad in ("2026-00", "2026-13", "0000", "9999", "2026-1", "../x", "", "2026-11.pdf"):
        assert not valid_period(bad), bad
