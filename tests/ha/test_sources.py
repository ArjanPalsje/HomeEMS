"""Reading prices from Home Assistant sensors."""

from __future__ import annotations

from datetime import datetime, time as dtime

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.homeems.adapters.sources import build_tariff, price_signature


def _midnight(hass: HomeAssistant) -> float:
    return datetime.combine(dt_util.now().date(), dtime(0, 0), dt_util.get_default_time_zone()).timestamp()


CONF = {"tariff_type": "blocks", "price_entity": "sensor.prices", "price_attribute": "today", "price_all_in": True,
        "export_mode": "entity", "export_entities": ["sensor.feed_in"]}


async def test_export_sensor_with_only_the_current_price(hass: HomeAssistant) -> None:
    """A 'current feed-in price' sensor without a list: use it now, follow the import shape later."""
    day = _midnight(hass)
    today = [0.30 if q < 48 else 0.50 for q in range(96)]  # cheaper in the morning, dearer in the afternoon
    hass.states.async_set("sensor.prices", "0.30", {"today": today})
    hass.states.async_set("sensor.feed_in", "0.12", {"unit_of_measurement": "EUR/kWh"})
    now = day + 2 * 3600 + 60  # 02:01
    tariff = build_tariff(hass, CONF, now)
    assert tariff.prices(now)[1] == pytest.approx(0.12)  # not 0: the sensor's value now
    assert tariff.prices(day + 14 * 3600)[1] == pytest.approx(0.32)  # same distance to the import price later


async def test_export_sensor_change_triggers_a_new_plan(hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.prices", "0.30", {"today": [0.3] * 96})
    hass.states.async_set("sensor.feed_in", "0.12", {})
    before = price_signature(hass, CONF)
    hass.states.async_set("sensor.feed_in", "0.15", {})
    assert price_signature(hass, CONF) != before
