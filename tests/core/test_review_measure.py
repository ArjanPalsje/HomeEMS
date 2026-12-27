"""Phase meters that show the direction (review B-09) and the car in the look-back (review B-07)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from custom_components.homeems.core.backtest import Contract, compare
from custom_components.homeems.core.battery_plan import BatterySpec
from custom_components.homeems.core.grid import PhaseSign
from test_lookback import T0, H, _rows

V = 230.0


def _seen(sign: PhaseSign, amps: list[float], shown: list[float], n: int = 60) -> bool:
    for _ in range(n):
        sign.observe(shown, sum(amps) * V, V)
    return sign.signed


def test_a_meter_with_a_direction_is_recognised():
    real = [-15.0, 2.0, 2.0]
    assert _seen(PhaseSign(), real, real)
    assert not _seen(PhaseSign(), real, real, 5)  # not from a single moment
    assert not _seen(PhaseSign(), real, [abs(a) for a in real])  # a meter without a sign
    assert not _seen(PhaseSign(), real, [-a for a in real])  # turned around: not to be trusted for more room
    assert not _seen(PhaseSign(), [5.0, 2.0, 2.0], [5.0, 2.0, 2.0])  # never exported yet: not known


def test_a_changed_meter_loses_it_soon():
    sign, real = PhaseSign(), [-15.0, 2.0, 2.0]
    assert _seen(sign, real, real, 5000)
    for k in range(80):
        sign.observe([-a for a in real], sum(real) * V, V)
        if not sign.signed:
            break
    assert k < 70 and not sign.signed


def test_the_car_adds_nothing_to_what_a_battery_saves_unless_it_may_supply_it():
    bat = BatterySpec(10, 20, max_charge_w=3000, max_discharge_w=3000)
    plain = _rows(20)
    car = [replace(r, use=r.use + 4.0, kept=4.0) if (r.start - T0) / H % 24 in (18, 19, 20) else r for r in plain]
    free = [replace(r, kept=0.0) for r in car]
    alone = compare(plain, "UTC", None, bat, Contract())["saves"]
    kept = compare(car, "UTC", None, bat, Contract())
    assert kept["saves"] == pytest.approx(alone, rel=0.02)
    assert compare(free, "UTC", None, bat, Contract())["saves"] > alone * 1.2
    assert kept["base"]["imp"] == pytest.approx(sum(r.use for r in car), abs=0.01)  # its energy still counts
