"""The write interval of a charger: a raise it holds back is still a raise when it goes out (review B-01)."""

from __future__ import annotations

from collections import deque
from datetime import timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from custom_components.homeems.adapters.charger import ChargerAdapter
from test_sun_charging import _car


class SlowMeterCar:
    """A car that draws 24 s after its start; the charger's own meter is ``late`` s behind the grid meter."""

    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory, car, late: int, house_w: float) -> None:
        self.hass, self.freezer, self.car, self.house_w = hass, freezer, car, house_w
        self.seen: deque[float] = deque([0.0] * late, maxlen=late)
        self.on_s, self.kwh, self.stops = 0, 1000.0, 0

    async def run(self, seconds: int) -> None:
        for _ in range(seconds):
            before = self.car.amps
            self.on_s = self.on_s + 1 if before >= 6 else 0
            w = before * 230 if self.on_s > 24 else 0.0
            self.kwh += w / 3_600_000
            late = self.seen[0]
            self.seen.append(w)
            self.freezer.tick(timedelta(seconds=1))
            st = self.hass.states
            st.async_set("sensor.charger_power", str(late), {"unit_of_measurement": "W"})
            st.async_set("sensor.charger_energy", f"{self.kwh:.4f}", {"unit_of_measurement": "kWh"})
            st.async_set("number.charger_current", str(before), {"min": 0, "max": 16})
            st.async_set("sensor.grid_power", str(self.house_w + w), {"unit_of_measurement": "W", "device_class": "power"})
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done()
            self.stops += before >= 6 and self.car.amps < 6


@pytest.mark.parametrize("offset", range(5))
async def test_a_start_anywhere_in_the_write_interval(hass: HomeAssistant, freezer: FrozenDateTimeFactory, offset: int) -> None:
    """House 2000 W and 11 A for the car on 1x25 A fit. The car had not charged for over 10 minutes and its own meter is
    late: only the raise that was sent tells that the rise on the grid meter is the car."""
    rt, ch, car = await _car(hass, freezer, "off", 40, current_write_interval_s=5)
    sim = SlowMeterCar(hass, freezer, car, 3, 2000.0)
    await sim.run(20)
    ch.adapter._last_write_t = -1e9
    await sim.run(700 + offset)  # long since the car drew anything
    rt.update_charger(ch.subentry_id, mode="fast")
    await sim.run(8)
    assert car.amps >= 6 and ch.raise_t is not None and ch.start_sent_t is not None
    await sim.run(50)
    assert sim.stops == 0 and car.amps >= 11


async def test_only_a_real_write_starts_the_interval(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    calls = async_mock_service(hass, "number", "set_value")
    hass.states.async_set("number.amps", "6", {"min": 0, "max": 16})
    ad = ChargerAdapter(hass, {"current_entity": "number.amps", "current_write_interval_s": 5})
    assert await ad.async_apply(6) and len(calls) == 1
    freezer.tick(2)
    assert not await ad.async_apply(10) and ad.deferred and ad.last_error is None
    freezer.tick(4)
    assert await ad.async_apply(6) and len(calls) == 1  # nothing to send: no new interval
    assert await ad.async_apply(10) and not ad.deferred and calls[-1].data["value"] == 10
    freezer.tick(1)
    assert await ad.async_apply(8) and calls[-1].data["value"] == 8  # lower goes out at once


async def test_a_refused_current_is_not_held_back(hass: HomeAssistant) -> None:
    async def refuse(_call: ServiceCall) -> None:
        raise ValueError("no")

    hass.services.async_register("number", "set_value", refuse)
    hass.states.async_set("number.amps", "6", {"min": 0, "max": 16})
    ad = ChargerAdapter(hass, {"current_entity": "number.amps", "current_write_interval_s": 5})
    assert not await ad.async_apply(10) and not ad.deferred and ad.last_error
