"""A car in fast mode goes before the battery, but only with what it still comes to take; and a chosen import limit counts
all phases of what was just sent. In a simulated house on 3 × 25 A with the battery on the first phase."""

from __future__ import annotations

from datetime import timedelta
import time
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.util import dt as dt_util

import test_closed_loop
from custom_components.homeems.core.ev import DrawLimit
from test_closed_loop import V, _home
from test_init import BATTERY, CHARGER, _prices
from test_slow_devices import _step

PHASES = ["sensor.l1", "sensor.l2", "sensor.l3"]


class WideHouse:
    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory, rt, car_phases: int, car_max_a: float) -> None:
        self.hass, self.freezer, self.rt = hass, freezer, rt
        self.car_phases, self.car_max_a = car_phases, car_max_a
        self.load, self.bat, self.amps, self.asked, self.on_s = 300.0, 0.0, 0.0, [0.0] * 3, 0
        self.wake_s, self.phases_out = 20, False
        self.phase_a: list[list[float]] = []
        self.bats: list[float] = []
        self.car: list[float] = []
        hass.services.async_register("number", "set_value", self._write)

    async def _write(self, call: ServiceCall) -> None:
        if call.data["entity_id"] == "number.bat_setpoint":
            self.bat = float(call.data["value"])
        else:
            self.amps = float(call.data["value"])

    async def run(self, seconds: int) -> None:
        for _ in range(seconds):
            self.freezer.tick(timedelta(seconds=1))
            self.asked = [*self.asked[1:], self.amps]
            self.on_s = self.on_s + 1 if self.asked[0] >= 6 else 0
            car_a = min(self.asked[0], self.car_max_a) if self.on_s > self.wake_s else 0.0
            amps = [car_a if p < self.car_phases else 0.0 for p in range(3)]
            amps[0] += (self.load + self.bat) / V
            self.phase_a.append(amps)
            self.bats.append(self.bat)
            self.car.append(car_a)
            st = self.hass.states.async_set
            st("sensor.grid_power", str(sum(amps) * V), {"unit_of_measurement": "W", "device_class": "power"})
            for name, a in zip(PHASES, amps):
                st(name, "unavailable" if self.phases_out else str(a), {"unit_of_measurement": "A", "device_class": "current"})
            st("sensor.prices", "0.35", {"unit_of_measurement": "EUR/kWh", "prices": _prices(dt_util.now())})
            st("sensor.bat_soc", "50", {"unit_of_measurement": "%"})
            st("sensor.bat_power", str(self.bat), {"unit_of_measurement": "W"})
            st("number.bat_setpoint", str(self.bat), {"min": -2000, "max": 2000})
            st("number.charger_current", str(self.amps), {"min": 0, "max": 16})
            st("sensor.charger_power", str(car_a * V * self.car_phases), {"unit_of_measurement": "W"})
            await _step(self.rt, self.freezer)


async def _wide(hass, freezer, car_phases: int = 3, car_max_a: float = 16.0, **options) -> WideHouse:
    for name in PHASES:
        hass.states.async_set(name, "1", {"unit_of_measurement": "A", "device_class": "current"})
    with patch.object(test_closed_loop, "BATTERY", {**BATTERY, "battery_phase": 1}), \
            patch.object(test_closed_loop, "CHARGER", {**CHARGER, "charger_phases": 3}):
        home = await _home(hass, freezer, phases=3, phase_current_entities=PHASES, **options)
    return WideHouse(hass, freezer, home.rt, car_phases, car_max_a)


@pytest.mark.parametrize(("car_phases", "car_max_a", "battery_w"), [
    (3, 0.0, 2000),  # full: it takes nothing
    (3, 10.0, 2000),  # its own limit
    (1, 16.0, 1540),  # one phase of the three: the battery's
])
async def test_the_battery_gets_what_the_car_never_takes(
        hass: HomeAssistant, freezer: FrozenDateTimeFactory, car_phases: int, car_max_a: float, battery_w: float) -> None:
    h = await _wide(hass, freezer, car_phases, car_max_a)
    h.rt.battery.mode = "charge"
    await h.run(300)
    assert h.bats[-1] == pytest.approx(battery_w, abs=60) and h.car[-1] == car_max_a
    assert max(abs(a - b) for a, b in zip(h.bats[-60:], h.bats[-61:])) < 100  # and keeps it
    assert max(max(p) for p in h.phase_a[-200:]) <= 25.0


async def test_a_car_that_begins_gets_its_room_from_the_battery(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _wide(hass, freezer)
    h.load = 1500.0
    ch = next(iter(h.rt.chargers.values()))
    h.rt.update_charger(ch.subentry_id, mode="off")
    h.rt.battery.mode = "charge"
    await h.run(60)
    assert h.bats[-1] == 2000
    h.rt.update_charger(ch.subentry_id, mode="fast")
    await h.run(200)
    assert h.car[-1] == 16 and h.bats[-1] == pytest.approx(24 * V - 1500 - 16 * V, abs=60)
    assert max(max(p) for p in h.phase_a) <= 25.5


async def test_a_car_that_stopped_and_goes_on_gets_its_room_back(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _wide(hass, freezer, car_max_a=0.0)
    h.load = 1500.0
    h.rt.battery.mode = "charge"
    await h.run(250)
    assert h.bats[-1] > 1500
    h.car_max_a = 16.0  # its own timer, its limit raised
    await h.run(150)
    assert h.car[-1] >= 15 and h.bats[-1] < 700


async def test_the_import_limit_counts_all_phases_of_a_car_just_sent(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _wide(hass, freezer, import_limit_w=8000, fuse_a=80)
    ch = next(iter(h.rt.chargers.values()))
    h.rt.update_charger(ch.subentry_id, mode="normal")
    await h.run(2)
    h.rt.grid_w = 500.0
    ch.raise_t, ch.current_a = time.time(), 10.0
    assert h.rt._battery_headroom_w([0.7] * 3) == pytest.approx(8000 - 500 - 3 * 10 * V)
    with patch.object(type(ch), "phases", 1):
        assert h.rt._battery_headroom_w([0.7] * 3) == pytest.approx(8000 - 500 - 10 * V)


async def test_a_car_with_a_meter_that_is_not_steady_leaves_the_battery_its_room(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _wide(hass, freezer, car_max_a=8.0)
    h.load = 2900.0  # 780 W is left for the battery
    h.rt.battery.mode = "charge"
    for t in range(260):
        h.car_max_a = 8.0 + (0.2, -0.15, 0.1, -0.2, 0.0)[t % 5]
        await h.run(1)
    assert sum(h.bats[-60:]) / 60 > 400
    assert max(max(p) for p in h.phase_a[-100:]) <= 25.0


async def test_phase_meters_that_drop_out_do_not_stop_the_limit(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _wide(hass, freezer, car_max_a=0.0)
    h.rt.update_charger(next(iter(h.rt.chargers)), mode="off")
    h.rt.battery.mode = "charge"
    await h.run(40)
    assert h.bats[-1] == 2000
    h.phases_out, h.load = True, 5000.0  # all of it may be on the battery's phase
    await h.run(6)
    assert h.bats[-1] < 700


def test_what_a_car_proves_to_take() -> None:
    d = DrawLimit()

    def run(t0: int, n: int, offered: float, draws: float) -> None:
        for t in range(t0, t0 + n):
            d.step(float(t), offered, draws, 60.0)

    run(0, 50, 16, 0)
    assert d.missing_a(16, 0) == 16  # it may still be starting
    run(50, 20, 16, 10)
    assert d.missing_a(16, 10) == 0  # it stays at 10 A by itself
    run(70, 100, 10, 10)
    assert d.missing_a(16, 10) == 0  # offered less by now: that does not change what it takes
    run(170, 1, 16, 14)
    assert d.missing_a(16, 14) == 2  # more after all
    d.reset()
    run(200, 300, 10, 10)
    assert d.missing_a(16, 10) == 6  # held back by the connection: the rest is still to come
    run(500, 300, 0, 0)
    assert d.missing_a(16, 0) == 16  # paused by HomeEMS


def test_what_a_car_takes_is_not_read_from_the_noise_of_its_meter() -> None:
    d = DrawLimit()
    for t in range(600):
        draws = 10 + (0.4, 0.0, -0.4)[t % 3]
        d.step(float(t), 16, draws, 60.0)
        assert t <= 60 or d.missing_a(16, draws) == 0
    for t in range(600, 730):
        d.step(float(t), 16, 0.0, 60.0)
    assert d.takes_a == 0  # and it is full
