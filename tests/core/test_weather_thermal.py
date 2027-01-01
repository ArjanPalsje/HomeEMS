"""The reserve per part of the day, the influence of the weather and the thermal model, on houses made up here."""

from datetime import date, datetime, timedelta, timezone
import math
import random

import pytest
from core.consumption import RESERVE_BY_PART, RESERVE_FIXED, ConsumptionForecast
from core.flexload import FlexSpec, plan_flex
from core.thermal_model import ThermalInput, ThermalModel, plan
from core.timeline import Slot
from core.weather_use import WeatherEffect

DAY0 = date(2026, 1, 5)
H = 3600.0


def _ts(day: int, hour: int) -> float:
    return datetime(DAY0.year, DAY0.month, DAY0.day, hour, tzinfo=timezone.utc).timestamp() + day * 86400


def test_evening_gets_its_own_reserve():
    """Quiet nights always the same, evenings now 500 W and then 1500 W."""
    rnd = random.Random(3)
    rows = [(_ts(d, h), 200.0 if h < 17 else 1000.0 * rnd.choice((0.5, 1.0, 1.5))) for d in range(60) for h in range(24)]
    fc = ConsumptionForecast()
    fc.load_history(rows)
    fc.apply(fc.learn()[0])
    fc.reserve_q = 0.8
    pooled = fc.margin_factor
    assert fc.margin_at(_ts(60, 20)) == fc.margin_at(_ts(60, 3)) == pooled  # as before, unless chosen
    fc.reserve_mode = RESERVE_BY_PART
    assert fc.margin_at(_ts(60, 3)) == pytest.approx(1.0, abs=0.01)
    assert fc.margin_at(_ts(60, 20)) > pooled + 0.05
    fc.reserve_mode, fc.extra_pct = RESERVE_FIXED, 25.0
    assert fc.margin_at(_ts(60, 20)) == 1.25


def _house(days: int, w_per_k: float, seed: int = 1):
    rnd = random.Random(seed)
    temps, use, t = [], [], 5.0
    for d in range(days):
        t = max(-8.0, min(16.0, t + rnd.uniform(-4, 4)))
        for h in range(24):
            temps.append((_ts(d, h), t + 3 * math.sin((h - 9) / 24 * 2 * math.pi)))
            use.append((_ts(d, h), 400 + w_per_k * max(0.0, 16 - t) + rnd.uniform(-60, 60)))
    return temps, use


def _learned(days: int, w_per_k: float):
    temps, use = _house(days, w_per_k)
    fc = ConsumptionForecast()
    fc.load_history(use[:-24])  # the last day is the one to forecast
    w = WeatherEffect()
    w.load(temps)
    info = w.learn(fc.profile, fc._hours)
    return fc, w, info, use[-24:]


def test_a_heat_pump_house_follows_the_temperature():
    fc, w, info, last = _learned(70, 80.0)
    assert info["used"] and info["gain"] > 0.3
    assert info["heat_kwh_per_k"] == pytest.approx(80 * 24 / 1000, rel=0.35)
    plain = sum(abs(fc.base_power_at(ts) - v) for ts, v in last)
    fc.weather = w
    assert sum(abs(fc.base_power_at(ts) - v) for ts, v in last) <= plain


def test_a_house_on_gas_keeps_its_plain_forecast():
    fc, w, info, _last = _learned(70, 0.0)
    assert not info["used"]
    fc.weather = w
    assert w.delta_w(_ts(69, 12)) == 0.0
    assert not _learned(15, 80.0)[2]["used"]  # and with two weeks nothing is known yet


def _run_model(outdoor: float | None, loss: float = 0.02, heat: float = 1.5, cooling: bool = False) -> ThermalModel:
    m = ThermalModel(cooling=cooling)
    t, now = 20.0, 0.0
    out = 5.0 if not cooling else 32.0
    for k in range(16):
        on = k % 2 == 1
        for _ in range(120 if not on else 60):
            t += (loss * (out - t) + (heat if on else 0.0)) / 60
            now += 60
            m.observe(now, on, t, outdoor)
    return m


def test_the_model_finds_loss_and_heating_rate():
    m = _run_model(5.0)
    assert m.ready and m.loss() == pytest.approx(0.02, rel=0.1) and m.rate() == pytest.approx(1.5, rel=0.1)
    again = ThermalModel()
    again.restore(m.to_dict())
    assert again.info() == m.info()
    blind = _run_model(None)  # no outdoor temperature: a fixed drift instead
    assert blind.ready and blind.loss() is None and blind.drift() < 0
    assert not ThermalModel().ready
    cool = _run_model(32.0, heat=-2.0, cooling=True)
    assert cool.ready and cool.rate() == pytest.approx(-2.0, rel=0.1)


def test_preheats_just_before_the_dear_hours():
    prices = [0.20] * 8 + [0.60] * 4 + [0.20] * 8
    x = ThermalInput(rate=1.5, drift=-0.3, loss=None, temp=20.0, comfort=20.0, low=19.0, high=21.0)
    shares, temps = plan([1.0] * 20, prices, 2000.0, x)
    assert sum(shares[8:12]) == 0  # nothing at the dear price
    assert max(temps[5:8]) > 20.3  # warmed up ahead of it
    assert min(temps) >= 18.9 and max(temps) <= 21.1
    assert temps[2] < 20.6  # not already hours before it is needed


def test_flat_price_stays_at_comfort():
    x = ThermalInput(rate=1.5, drift=-0.3, loss=None, temp=20.0, comfort=20.0, low=19.0, high=21.0)
    _shares, temps = plan([1.0] * 24, [0.25] * 24, 2000.0, x)
    assert all(19.9 <= t < 21.0 for t in temps[:20]) and sum(temps[:20]) / 20 < 20.6


def test_flex_plan_uses_the_model_and_falls_back_without():
    slots = [Slot(k * H, (k + 1) * H, 0.6 if 8 <= k < 12 else 0.2, 0.05) for k in range(20)]
    x = ThermalInput(rate=1.5, drift=-0.3, loss=None, temp=20.0, comfort=20.0, low=19.0, high=21.0)
    got = plan_flex(slots, FlexSpec("heating", 2000.0, model=x), 0.0)
    assert set(got.levels[8:12]) == {"eco"} and "boost" in got.levels[4:8] and len(got.temps) == 20
    old = plan_flex(slots, FlexSpec("heating", 2000.0), 0.0)
    assert old.temps == [] and len(old.levels) == 20


def test_cooling_goes_the_other_way():
    prices = [0.20] * 6 + [0.60] * 4 + [0.20] * 4
    x = ThermalInput(rate=-2.0, drift=0.5, loss=None, temp=24.0, comfort=24.0, low=23.0, high=26.0)
    shares, temps = plan([1.0] * 14, prices, 1200.0, x)
    assert sum(shares[6:10]) == 0 and min(temps[:6]) < 23.8 and max(temps) <= 26.1


def test_yesterday_counts_in_the_temperature():
    w = WeatherEffect()
    w.load([(_ts(d, h), 10.0 * d) for d in range(3) for h in range(24)])
    assert w.day_temp(DAY0 + timedelta(days=1)) == pytest.approx(7.0)
    assert w.day_temp(DAY0 + timedelta(days=9)) is None


def test_a_cold_spell_counts_the_same_on_every_day_ahead():
    """The profile of a day ahead is made of measured days: the days still to come are no part of the comparison."""
    w = WeatherEffect(used=True, heat=(100.0,) * 4, cool=(0.0,) * 4)
    w.load((_ts(d, h), 5.0 if d < 14 else -5.0) for d in range(20) for h in range(24))
    ahead = [w.delta_w(_ts(d, 12), now=_ts(14, 10)) for d in range(15, 20)]
    assert ahead == pytest.approx([1000.0] * 5)
