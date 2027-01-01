"""What is learned to look further ahead than the known prices and the CO2 forecast."""

from __future__ import annotations

from datetime import timedelta
import time

from homeassistant.util import dt as dt_util
import pytest

import custom_components.homeems.parts.planning as planning
from test_extras import _entry, _start

BARE = {"price_all_in": False, "energy_tax": 0.11, "vat_pct": 21, "price_forecast_hours": 72}


def _hour() -> int:
    return int(time.time() // 3600 * 3600)


@pytest.mark.parametrize("bare", [True, False])
async def test_a_list_of_bare_market_prices_is_not_filled_with_prices_that_have_tax_in_them(hass, freezer, monkeypatch, bare) -> None:
    """HomeEMS's own price sensor shows what is paid. The learned prices are on the scale of the list: tax and VAT come
    on top of the forecast again."""
    rt = await _start(hass, _entry(hass, BARE if bare else {}, battery=False), freezer)
    raw, paid = rt.tariff.import_blocks[1][2], rt.tariff.prices(time.time())[0]
    assert (paid > raw + 0.1) == bare
    end = _hour()

    async def means(_hass, ids, start, stop, period="hour"):
        return {ids[0]: {float(end - k * 3600): paid for k in range(1, 700)}}

    monkeypatch.setattr(planning, "hourly_means", means)
    fc = rt.price_fc["imp"]
    fc.hours.clear()
    fc.learn(rt.tariff.import_blocks, time.time())
    known = dict(fc.hours)
    await rt._seed_price_history()
    assert (fc.hours == known) == bare


async def test_prices_learned_with_tax_are_forgotten_when_the_list_becomes_the_bare_price(hass, freezer) -> None:
    rt = await _start(hass, _entry(hass, battery=False), freezer)
    assert rt._price_kind() is None  # as it was stored always
    data = rt._data()
    data["price_fc"]["imp"] = {"hours": {str(_hour() - k * 3600): 0.35 for k in range(48)}}
    fc = rt.price_fc["imp"]
    fc.hours.clear()
    rt._restore_autoconf(data)
    assert fc.hours
    rt.conf.update(BARE)
    fc.hours.clear()
    rt._restore_autoconf(data)
    assert not fc.hours
    rt._restore_autoconf(rt._data() | {"price_fc": data["price_fc"]})  # stored as the bare price: used
    assert fc.hours


@pytest.mark.parametrize("bare", [True, False])
async def test_the_look_back_pays_tax_on_a_day_from_the_learned_prices(hass, freezer, bare) -> None:
    rt = await _start(hass, _entry(hass, BARE if bare else {}, battery=False), freezer)
    day = dt_util.now().replace(hour=0, minute=0, second=0, microsecond=0)
    past = dt_util.start_of_local_day((day.replace(hour=12) - timedelta(days=2)))
    rt.ledger.hours[past.date().isoformat()] = {"use": [0.5] * 24, "t": [3600.0] * 24}
    rt.price_fc["imp"].hours.update({int(past.timestamp()) + k * 3600: 0.08 for k in range(24)})
    rows = [r for r in rt.extras._hour_rows(30) if past.timestamp() <= r.start < past.timestamp() + 86400]
    assert len(rows) == 24
    assert {round(r.imp, 4) for r in rows} == {round((0.08 + 0.11) * 1.21, 4) if bare else 0.08}


async def test_after_the_co2_sensors_own_forecast_the_learned_pattern_goes_on(hass, freezer) -> None:
    """Hours without a value count as the cleanest there are, so the plan went to the first unknown ones."""
    blocks = lambda: [{"from": dt_util.utc_from_timestamp(_hour() + k * 3600).isoformat(), "value": 200 + k} for k in range(18)]  # noqa: E731
    freezer.move_to("2026-12-07 20:00:00+00:00")
    rt = await _start(hass, _entry(hass, {"co2_mode": "clean", "co2_entity": "sensor.co2"}, battery=False), freezer,
                      sensor__co2=(200, {"unit_of_measurement": "g/kWh", "forecast": blocks()}))
    x, now = rt.extras, time.time()
    x.co2_fc.seed({_hour() - k * 3600: 400.0 for k in range(1, 24 * 12)}, now)
    await x._refresh_co2(now)
    own_end = _hour() + 18 * 3600
    assert [v for a, _b, v in x.co2_blocks if a < own_end][:3] == [200, 201, 202] and x.co2_source == "forecast"
    after = [(a, b, v) for a, b, v in x.co2_blocks if a >= own_end]
    assert after and after[0][0] == own_end and after[-1][1] >= now + 4 * 86400
    assert all(b[0] == a[1] for a, b in zip(x.co2_blocks, x.co2_blocks[1:])) and min(v for *_t, v in after) > 100
