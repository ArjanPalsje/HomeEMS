"""Backtest, standby and device use, the decision log and the week's advice."""

from dataclasses import replace
from datetime import datetime, time, timezone

import pytest
from core.anomalies import device_rise, standby_nights, standby_rise
from core.backtest import Contract, HourRow, compare
from core.battery_plan import BatterySpec
from core.decisions import KEEP_S, DecisionLog
from core.report import EnergyLedger
from core.week_report import advice, dear_hours, notable_device

T0 = datetime(2026, 3, 2, tzinfo=timezone.utc).timestamp()
H = 3600.0


def _rows(days: int = 14, sun: float = 0.0) -> list[HourRow]:
    out = []
    for k in range(days * 24):
        h = k % 24
        out.append(HourRow(T0 + k * H, 1.0 if 17 <= h < 22 else 0.3, sun if 10 <= h < 15 else 0.0,
                           0.40 if 17 <= h < 22 else 0.15, 0.08, 0.08))
    return out


def test_a_battery_saves_on_dear_evenings():
    r = compare(_rows(), "UTC", None, BatterySpec(5, 20, max_charge_w=2500, max_discharge_w=2500), Contract())
    assert r["days"] == 14 and r["saves"] > 0
    assert r["base"]["cost"] == pytest.approx(14 * (5 * 0.40 + 19 * 0.3 * 0.15), abs=0.01)
    assert r["year_low"] <= r["year"] <= r["year_high"] and not r["seasons"] and len(r["rows"]) == 14
    big = compare(_rows(), "UTC", None, BatterySpec(5, 20, max_charge_w=1, max_discharge_w=1), Contract())
    assert abs(big["saves"]) < 0.1


def test_contracts():
    same = compare(_rows(), "UTC", None, None, Contract())
    assert same["saves"] == 0
    fixed = compare(_rows(), "UTC", None, None, Contract("fixed", price=0.30))
    assert fixed["alt"]["cost"] == pytest.approx(14 * (5 + 19 * 0.3) * 0.30, abs=0.01)
    dn = compare(_rows(), "UTC", None, None, Contract("day_night", price=0.4, low=0.2, low_start=time(23), low_end=time(7), weekend_low=False))
    assert dn["alt"]["cost"] == pytest.approx(14 * (8 * 0.3 * 0.2 + (5 + 11 * 0.3) * 0.4), abs=0.01)
    dyn = compare(_rows(), "UTC", None, None, Contract("dynamic", add=0.1), hourly={int(T0 + k * H): 0.05 for k in range(14 * 24)})
    assert dyn["alt"]["cost"] == pytest.approx(14 * (5 + 19 * 0.3) * 0.15, abs=0.01)
    assert compare(_rows(), "UTC", None, None, Contract("dynamic"))["error"] == "too_few_days"
    year = compare(_rows(), "UTC", None, None, Contract(fixed_year=365.0))
    assert year["saves"] == pytest.approx(-14)


def test_without_net_metering_the_sun_is_worth_less():
    rows = _rows(sun=2.0)
    for r in rows:
        r.exp = r.imp  # netted
    out = compare(rows, "UTC", None, None, Contract(net_metering=False))
    assert out["saves"] < 0
    back = compare(rows, "UTC", None, None, Contract(net_metering=True))
    assert back["saves"] == pytest.approx(0, abs=0.01)


def test_a_day_with_holes_is_left_out():
    rows = [r for k, r in enumerate(_rows(5)) if not 24 <= k < 40]
    assert compare(rows, "UTC", None, None, Contract())["days"] == 4
    assert compare(_rows(2), "UTC", None, None, Contract())["error"] == "too_few_days"


def _saves(rows: list[HourRow], tz: str = "UTC") -> dict[str, float]:
    out = compare(rows, tz, None, BatterySpec(5, 20, max_charge_w=2500, max_discharge_w=2500), Contract())
    return {r["day"]: r["base"] - r["alt"] for r in out["rows"]}


def test_an_hour_that_was_not_measured_does_not_stop_the_battery_that_day():
    whole = _saves(_rows(8))
    some = _saves([r for k, r in enumerate(_rows(8)) if k != 3 * 24 + 12])  # one hour on the fourth day
    assert all(some[d] == pytest.approx(whole[d], rel=0.1) for d in whole) and min(some.values()) > 0.5
    each = _saves([r for k, r in enumerate(_rows(8)) if k % 24 != 12])
    assert sum(each.values()) == pytest.approx(sum(whole.values()), rel=0.15)


def test_the_day_before_a_missing_day_still_uses_the_battery():
    whole = _saves(_rows(8))
    gone = _saves([r for k, r in enumerate(_rows(8)) if k // 24 != 4])
    assert len(gone) == 7
    assert all(gone[d] == pytest.approx(whole[d], abs=0.25) and gone[d] > 0.5 for d in gone)


def test_the_double_hour_of_the_autumn_clock_change_does_not_stop_the_battery():
    start = datetime(2026, 10, 21, 22, tzinfo=timezone.utc).timestamp()  # local midnight in Amsterdam
    rows = [replace(r, start=start + k * H) for k, r in enumerate(_rows(6)) if k != 3 * 24 + 3]  # measured as one hour
    saves = _saves(rows, "Europe/Amsterdam")
    assert saves["2026-10-24"] > 0.5 and saves["2026-10-25"] > 0.5


def test_standby():
    def hours(last: float) -> dict:
        return {(f"2026-01-{d:02d}", h): (last if d > 25 else 120 + d % 3) + (900 if h == 2 and d % 4 == 0 else 0)
                for d in range(1, 29) for h in range(24)}
    nights = standby_nights(hours(240))
    assert nights[0][1] < 130  # one busy hour does not count
    r = standby_rise(nights)
    assert r.more == pytest.approx(119, abs=3) and r.since == "2026-01-26"
    assert standby_rise(standby_nights(hours(130))) is None
    assert standby_rise(nights[-8:]) is None


def test_a_fridge_that_uses_more():
    days = [(f"d{k:02d}", 0.8 + 0.05 * (k % 3)) for k in range(20)]
    assert device_rise(days) is None
    assert device_rise(days + [(f"e{k}", 1.6) for k in range(3)]).more == pytest.approx(0.75, abs=0.1)
    assert device_rise(days + [("e0", 1.6), ("e1", 0.8), ("e2", 1.6)]) is None  # one normal day: no fault


def test_decisions_that_last():
    log = DecisionLog()
    for s in range(0, 600, 10):
        log.note(s, "bat", "battery", "charge" if s >= 300 else "hold", "x", {"soc": 50})
    log.note(610, "bat", "battery", "discharge", "y")  # a moment: no decision
    log.note(620, "bat", "battery", "charge", "x")
    assert [(x["act"], x["t"]) for x in log.items] == [("hold", 0), ("charge", 300)]
    assert [x["act"] for x in log.between(0, 1000)] == ["charge", "hold"]
    again = DecisionLog()
    again.restore(log.to_dict())
    again.note(700, "bat", "battery", "charge", "x")
    assert len(again.items) == 3
    again.note(700 + KEEP_S + 1000, "car", "charger", "idle", None)
    assert [x["dev"] for x in again.items] == ["bat", "car"]


def test_a_decision_starts_a_new_line_when_control_goes_on_or_off():
    log = DecisionLog()
    for s in range(0, 900, 10):  # the same decision all the time: worked out only, carried out, worked out only
        log.note(s, "car", "charger", "charge", "cheap", {"a": 16, "shadow": not 300 <= s < 600})
    assert [(x["t"], x["v"]["shadow"]) for x in log.items] == [(0, True), (300, False), (600, True)]
    log.note(900, "car", "charger", "charge", "cheap", {"a": 10, "shadow": True})  # another value: the same decision
    assert len(log.items) == 3


def test_week():
    assert notable_device({"a": 20, "b": 3}, {"a": 10, "b": 3}, 7, 7) == {"dev": "a", "kwh": 20, "before": 10, "diff": 10}
    assert notable_device({"a": 20}, {}, 7, 2) is None
    d = dear_hours([(1.0 if k % 24 >= 17 else 0.2, 0.4 if k % 24 >= 17 else 0.15) for k in range(168)])
    assert d["gain"] == pytest.approx(0.5 * 49 * 0.25, rel=0.05)
    assert advice({"standby": {"more_w": 100}, "dear": d}, 0.25)["key"] == "dear_hours"
    assert advice({"standby": {"more_w": 5}}, 0.25) is None
    assert advice({"solar": True, "exp_kwh": 40, "export_price": 0.05}, 0.25)["key"] == "use_sun"
    assert advice({"solar": True, "exp_kwh": 40, "export_price": 0.05, "net_metering": True}, 0.25) is None


def test_the_ledger_keeps_the_price_per_hour():
    led = EnergyLedger()
    led.add("2026-01-01", 1800, 1000, 0, None, 0.20, 0.05, 0.04, hour=3)
    led.add("2026-01-01", 1800, 1000, 0, None, 0.30, None, None, hour=3)
    assert led.hours["2026-01-01"]["ip"][3] == pytest.approx(0.25) and led.hours["2026-01-01"]["ep"][3] == 0.05
    again = EnergyLedger()
    again.restore_hours(led.hours_dict())
    assert again.hours["2026-01-01"]["en"][3] == 0.04 and again.hours["2026-01-01"]["ip"][4] is None
    assert "_ip" not in led.day("2026-01-01")["hours"]
