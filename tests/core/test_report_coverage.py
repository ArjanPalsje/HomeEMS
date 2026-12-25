"""Point 16: the energy ledger says how much of the time was measured and how much of the energy had a price."""

from datetime import date

from custom_components.homeems.core.report import EnergyLedger
from custom_components.homeems.core.report_pdf import ReportContext, build_report

DAY = "2026-11-03"


def _run(led: EnergyLedger, seconds: int, grid_w: float, ip, ep, hour: int = 10, step: float = 5.0) -> None:
    for _ in range(int(seconds / step)):
        led.add(DAY, step, grid_w, 0.0, None, ip, ep, None, hour=hour)


def test_complete_day_is_fully_covered():
    led = EnergyLedger()
    _run(led, 3600, 1000.0, 0.30, 0.10)
    cov = led.day(DAY)["coverage"]
    assert cov["measured"] == 1.0 and cov["priced"] == 1.0 and cov["priced_energy"] == 1.0
    assert cov["money_complete"] is True and led.day(DAY)["money_complete"] is True
    assert abs(led.day(DAY)["cost"] - 0.30) < 1e-9


def test_measurement_gap_is_elapsed_but_not_measured():
    led = EnergyLedger()
    _run(led, 1800, 1000.0, 0.30, 0.10, hour=10)
    # the meter was gone for 20 minutes: the next sample reports the gap instead of it being capped silently
    led.add(DAY, 5.0, 1000.0, 0.0, None, 0.30, 0.10, None, hour=11, gap_s=1200.0)
    _run(led, 1795, 1000.0, 0.30, 0.10, hour=11)
    d = led.day(DAY)
    cov = d["coverage"]
    assert cov["tracked_s"] == 1800 + 1200 + 1800
    assert cov["gap_s"] == 1200 and cov["measured_s"] == 3600
    assert abs(cov["measured"] - 3600 / 4800) < 1e-9
    assert cov["money_complete"] is True  # a gap is unmeasured energy, not energy without a price
    # per hour: hour 10 fully measured, hour 11 with the gap
    assert d["hours"]["t"][10] == 1800 and d["hours"]["gap"][10] == 0
    assert d["hours"]["t"][11] == 1800 and d["hours"]["gap"][11] == 1200
    assert abs(d["imp"] - 1.0) < 1e-9  # only measured energy counts


def test_gap_only_step_books_time_without_energy():
    led = EnergyLedger()
    led.add(DAY, 0.0, 0.0, 0.0, None, None, None, None, hour=0, gap_s=600.0)  # a gap split at midnight by the caller
    d = led.day(DAY)
    assert d["imp"] == 0 and d["t"] == 0 and d["coverage"]["measured"] == 0.0 and d["hours"]["gap"][0] == 600


def test_missing_tariff_flags_money_incomplete():
    led = EnergyLedger()
    _run(led, 1800, 2000.0, 0.30, 0.10)   # 1 kWh priced
    _run(led, 1800, 2000.0, None, None)   # 1 kWh without a price
    d = led.day(DAY)
    cov = d["coverage"]
    assert abs(d["imp"] - 2.0) < 1e-9
    assert abs(d["cost"] - 0.30) < 1e-9  # the money holds only the priced half: a lower bound
    assert cov["money_complete"] is False and d["money_complete"] is False
    assert abs(cov["unpriced_kwh"] - 1.0) < 1e-9 and abs(cov["priced_energy"] - 0.5) < 1e-9
    assert abs(cov["priced"] - 0.5) < 1e-9 and cov["measured"] == 1.0


def test_missing_export_price_only_counts_exported_energy():
    led = EnergyLedger()
    _run(led, 1800, 2000.0, 0.30, None)   # importing: the missing export price does not matter
    assert led.day(DAY)["coverage"]["money_complete"] is True
    _run(led, 1800, -2000.0, 0.30, None)  # exporting without an export price: revenue unknown
    cov = led.day(DAY)["coverage"]
    assert cov["money_complete"] is False and abs(cov["unpriced_kwh"] - 1.0) < 1e-9


def test_month_totals_carry_coverage_and_storage_round_trips():
    led = EnergyLedger()
    _run(led, 900, 1000.0, 0.30, 0.10)
    led.add("2026-11-04", 5.0, 1000.0, 0.0, None, None, None, None, hour=1, gap_s=95.0)
    m = led.month(2026, 11)
    assert m["coverage"]["tracked_s"] == 900 + 100 and m["coverage"]["gap_s"] == 95
    assert m["money_complete"] is False
    assert [r["coverage"]["money_complete"] for r in m["rows"]] == [True, False]
    y = led.year(2026)
    assert y["coverage"]["money_complete"] is False and y["rows"][10]["coverage"]["gap_s"] == 95
    again = EnergyLedger()
    again.restore(led.to_dict())
    again.restore_hours(led.hours_dict())
    back = again.month(2026, 11)["coverage"]
    for k, v in m["coverage"].items():  # stored rounded to 4 decimals
        assert back[k] == v if isinstance(v, bool) or v is None else abs(back[k] - v) < 1e-3, k
    assert again.day("2026-11-04")["hours"]["gap"][1] == 95


def test_days_kept_before_coverage_are_unknown_not_complete():
    led = EnergyLedger()
    old_day = {"t": 86400.0, "imp": 10.0, "cost": 3.0}  # stored by a version without coverage
    old_hours = {k: [0.0] * 24 for k in ("imp", "exp", "sol", "bin", "bout", "use")}
    led.restore({"days": {DAY: old_day}})
    led.restore_hours({DAY: old_hours})
    d = led.day(DAY)
    assert d["coverage"]["measured"] is None and d["money_complete"] is None
    assert "t" not in d["hours"] and "gap" not in d["hours"]
    # the day goes on after an update: only the tracked part has a coverage, the old measurements stay counted
    led.add(DAY, 5.0, 1000.0, 0.0, None, 0.30, 0.10, None, hour=23, gap_s=55.0)
    d = led.day(DAY)
    assert d["t"] == 86405 and d["coverage"]["tracked_s"] == 60 and d["coverage"]["gap_s"] == 55
    assert "t" not in d["hours"]  # the old profile does not pretend its earlier hours were tracked
    assert "t" not in led.hours_dict()[DAY]


def test_seeded_profile_has_no_coverage_per_hour():
    led = EnergyLedger()
    hist = [{"s": 0, "grid": 400.0, "ip": None, "ep": None}]
    led.seed(hist, lambda s: DAY, lambda s: 0)
    d = led.day(DAY)
    assert d["coverage"]["tracked_s"] == 900 and d["money_complete"] is False
    led2 = EnergyLedger()
    led2.seed_hours(hist, lambda s: DAY, lambda s: 0)
    assert "t" not in led2.hours[DAY]


def test_pdf_shows_coverage_and_marks_incomplete_money():
    led = EnergyLedger()
    _run(led, 1800, 2000.0, 0.30, 0.10)
    led.add(DAY, 5.0, 2000.0, 0.0, None, None, None, None, hour=10, gap_s=1800.0)
    _run(led, 1795, 2000.0, None, None)
    data = led.month(2026, 11)
    pdf = build_report(data, ReportContext(lang="en", today=date(2026, 12, 1)))
    assert pdf.startswith(b"%PDF")
    raw = pdf.decode("latin1")
    assert "Data coverage" in raw and "*" in raw


def test_battery_energy_comes_from_its_own_counters_when_they_cover_the_day():
    from custom_components.homeems.core.report import EnergyLedger
    led = EnergyLedger()
    # the power summed up says 1.1 kWh in; the battery's own counter 1.0 kWh, over the whole measured hour
    for _ in range(720):
        led.add("2026-12-17", 5.0, 0.0, 1100.0, None, 0.25, 0.1, None, hour=10)
        led.add_battery_counters("2026-12-17", 10, 5.0, 1.0 / 720, 0.0)
    d = led.day("2026-12-17")
    assert d["bat_src"] == "counter"
    assert abs(d["bin"] - 1.0) < 1e-6 and abs(d["hours"]["bin"][10] - 1.0) < 1e-6
    # kept and restored
    led2 = EnergyLedger()
    led2.restore(led.to_dict())
    led2.restore_hours(led.hours_dict())
    assert abs(led2.day("2026-12-17")["bin"] - 1.0) < 1e-6
    assert abs(led2.month(2026, 12)["bin"] - 1.0) < 1e-6


def test_battery_energy_falls_back_to_power_when_the_counters_cover_too_little():
    from custom_components.homeems.core.report import EnergyLedger
    led = EnergyLedger()
    for i in range(720):
        led.add("2026-12-17", 5.0, 0.0, 1100.0, None, 0.25, 0.1, None, hour=10)
        if i < 100:  # the counters were readable only a short while
            led.add_battery_counters("2026-12-17", 10, 5.0, 0.001, 0.0)
    d = led.day("2026-12-17")
    assert d["bat_src"] == "power" and abs(d["bin"] - 1.1) < 1e-6


def test_what_is_still_in_the_battery_counts_with_the_savings():
    """A day that ends with a fuller battery is no loss: charging costs money now and earns the next day."""
    led = EnergyLedger()
    led.add("2026-11-03", 3600, 2500.0, 2000.0, 0.0, 0.15, 0.05, None, stored=0.27)  # 2 kWh at 0.15, a tenth lost
    led.add("2026-11-04", 3600, -10.0, -1800.0, 0.0, 0.30, 0.10, None, stored=-0.27)
    a, b, m = led.day("2026-11-03"), led.day("2026-11-04"), led.month(2026, 11)
    assert abs(a["sav"] - (-0.30 + 0.27)) < 1e-9 and a["stv"] == 0.27 and a["tsav"] == a["sav"]
    assert b["sav"] > 0.2 and abs(m["sav"] - a["sav"] - b["sav"]) < 1e-9 and abs(m["stv"]) < 1e-9
    assert [r["sav"] for r in m["rows"]] == [a["sav"], b["sav"]] and led.day("2026-11-03")["sav"] == a["sav"]
    back = EnergyLedger()
    back.restore(led.to_dict())
    assert abs(back.day("2026-11-03")["sav"] - a["sav"]) < 1e-9
    old = {"days": {"2026-11-03": {k: v for k, v in led.to_dict()["days"]["2026-11-03"].items() if k != "stv"}}}
    back.restore(old)  # kept by an older version: as it was
    assert abs(back.day("2026-11-03")["sav"] + 0.30) < 1e-9
