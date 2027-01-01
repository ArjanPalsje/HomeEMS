"""A car before the home battery in the order of the sun: the battery does not take the sun it charges on, and does take
what is too little for the car (after the time the curve of the shortfall gives), in a simulated house."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant

from custom_components.homeems.core.ev import SunHold
from custom_components.homeems.websocket import plan_payload
from test_closed_loop import House, V, _home

CAR_W = 7 * V


async def _sunny(hass: HomeAssistant, freezer: FrozenDateTimeFactory, first: bool = True, mode: str = "normal", **conf) -> House:
    """A car at 7 A that charges whatever the sun does, and a battery with room for 2 kW."""
    h = await _home(hass, freezer)
    ch = next(iter(h.rt.chargers.values()))
    ch.conf = {**ch.conf, "ev_solar_priority": first, "ev_sun_mode": "hybrid", **conf}
    h.rt.update_charger(ch.subentry_id, mode=mode, max_current_a=7)
    h.rt.battery.mode = "zero_grid"
    h.ch = ch
    return h


def _last(h: House, n: int = 10) -> tuple[float, float]:
    return h.bat, sum(h.grid[-n:]) / n


@pytest.mark.parametrize("mode", ["auto", "zero_grid", "hold"])
async def test_the_battery_does_not_charge_from_the_grid(hass: HomeAssistant, freezer: FrozenDateTimeFactory, mode: str) -> None:
    h = await _sunny(hass, freezer)
    h.rt.battery.mode = mode
    h.load = 0.0
    await h.run(60)
    assert h.amps[0] == 7
    h.load = -1500.0  # enough for 6 A, not for the 7 A it charges at
    await h.run(90)
    bat, grid = _last(h)
    assert abs(bat) < 60 and abs(grid - (CAR_W - 1500)) < 80
    h.load = -2600.0  # more than the car takes: the rest is for the battery, nothing from or to the grid
    await h.run(120)
    bat, grid = _last(h)
    assert abs(bat - (2600 - CAR_W)) < 120 and abs(grid) < 100


async def test_the_car_keeps_the_sun_from_a_battery_that_does_not_measure_its_power(
        hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """What the battery was asked tells what it takes; also after a cloud the car gets the sun back."""
    h = await _sunny(hass, freezer)
    show = hass.states.async_set
    with patch.object(type(hass.states), "async_set",
                      lambda _self, e, *a, **k: None if e == "sensor.bat_power" else show(e, *a, **k)):
        hass.states.async_remove("sensor.bat_power")
        h.load = -1500.0
        await h.run(150)
        assert h.rt.battery.adapter.reading().power_w is None
        bat, grid = _last(h)
        assert abs(bat) < 60 and abs(grid - (CAR_W - 1500)) < 80
        h.load = -600.0  # a cloud: too little for the car, so the battery's
        await h.run(170)
        assert not h.ch.sun_hold.has and _last(h)[0] > 400
        h.load = -1500.0
        await h.run(170)
        bat, grid = _last(h)
        assert h.ch.sun_hold.has and abs(bat) < 60 and abs(grid - (CAR_W - 1500)) < 80
        h.load = -2600.0
        await h.run(120)
        bat, grid = _last(h)
        assert abs(bat - (2600 - CAR_W)) < 130 and abs(grid) < 110


async def test_too_little_for_the_car_goes_to_the_battery(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _sunny(hass, freezer)
    h.load = -1500.0
    await h.run(120)
    assert h.ch.sun_hold.has and abs(h.bat) < 60
    h.load = -1080.0  # 300 W short of 6 A: a minute by the curve
    await h.run(45)
    assert h.ch.sun_hold.has and abs(h.bat) < 60
    low = plan_payload(h.rt)["chargers"][0]["sun_low"]
    assert low["then"] == "battery" and abs(low["w"] - 300) < 30 and 0.3 < low["used"] < 1
    await h.run(75)
    bat, grid = _last(h)
    assert not h.ch.sun_hold.has and abs(bat - 1080) < 120 and abs(grid - CAR_W) < 120  # the car goes on, from the grid
    h.load = -1500.0  # enough again, for the time set (a minute) first
    await h.run(40)
    assert not h.ch.sun_hold.has and h.bat > 1000
    await h.run(100)
    assert h.ch.sun_hold.has and abs(h.bat) < 60


async def test_on_the_sun_alone_the_battery_waits_too(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _sunny(hass, freezer, mode="solar")
    h.load = -1700.0
    await h.run(50)
    assert h.amps[0] == 0 and h.bat > 1400  # until the car starts the battery has it
    await h.run(200)
    assert h.amps[0] == 7 and abs(h.bat) < 150
    h.load = 100.0  # all of it gone: 20 s from the grid, then the car stops
    await h.run(60)
    assert h.amps[0] == 0
    h.load = -900.0  # never enough for the car: the battery's
    await h.run(60)
    assert h.amps[0] == 0 and abs(h.bat - 900) < 100


async def test_the_battery_first_keeps_the_sun(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _sunny(hass, freezer, first=False)
    h.load = -1500.0
    await h.run(120)
    bat, grid = _last(h)
    assert not h.ch.sun_hold.has and abs(bat - 1500) < 120 and abs(grid - CAR_W) < 120


def test_who_has_the_sun() -> None:
    hold, curve = SunHold(), [(50.0, 600.0), (300.0, 60.0)]

    def run(t0: int, n: int, short: float, **kw) -> int:
        """How many seconds of these the car has it."""
        a = {"charging": True, "on_sun": False, "curve": curve, "back_s": 60.0, "stop_s": 0.0, **kw}
        return sum(hold.step(float(t), short_w=short, enough_w=20.0, **a) for t in range(t0, t0 + n))

    assert run(0, 10, -100) == 10  # it starts with enough sun: at once
    assert 58 <= run(10, 100, 300) <= 62
    assert run(110, 60, -100) == 0 and run(170, 10, -100) == 10
    assert run(180, 100, 20) == 100  # a few watts short is enough
    assert run(280, 5, 300, charging=False) == 0
    assert run(300, 50, 300) == 0 and run(350, 60, 0) == 0  # started with too little: the time to wait counts
    assert run(410, 5, 0) == 5
    assert run(415, 400, 300, on_sun=True) == 400  # on the sun alone: its own clock
    assert run(815, 40, 300, curve=None, stop_s=30.0) == 30
    hold.reset()
    assert run(900, 5, 0) == 5 and run(905, 5, 300, curve=None) == 0


@pytest.mark.parametrize(("short", "seconds"), [(50.0, 600), (120.0, 200), (290.0, 70), (800.0, 20), (1300.0, 20)])
def test_the_battery_waits_as_long_as_the_curve_says(short: float, seconds: int) -> None:
    curve = [(50.0, 600.0), (120.0, 200.0), (290.0, 70.0), (800.0, 20.0)]
    hold = SunHold()
    hold.step(0.0, True, False, -100.0, 20.0, curve, 60.0, 0.0)
    kept = sum(hold.step(float(t), True, False, short, 20.0, curve, 60.0, 0.0) for t in range(1, 900))
    assert abs(kept - seconds) <= 2
