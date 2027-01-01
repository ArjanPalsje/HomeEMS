"""The battery at the limits of the connection while its own meter and the grid meter tell at different moments, seldom,
or not at all: in a simulated house with a battery that takes its time."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

import test_closed_loop
from custom_components.homeems.core.battery_control import BatteryDecision
from test_closed_loop import House, V, _home
from test_init import BATTERY, _prices
from test_slow_devices import _step

SALE = BatteryDecision("fixed", setpoint_w=-1800.0, max_charge_w=2000, max_discharge_w=2000, reason="plan_export")


class SlowHouse(House):
    """The battery follows after ``dead`` steps, then gradually (``tau`` s); each meter has its own delay and period."""

    dead, tau = 1, 0.0
    grid_delay = bat_delay = 0
    grid_every = 1
    max_w = 2000.0
    soc = "50"
    power_sensor = True

    async def run(self, seconds: int) -> None:
        if not hasattr(self, "bats"):
            self.bats, self.sent, self.n = [0.0], [0.0], 0
        for _ in range(seconds):
            self.freezer.tick(timedelta(seconds=1))
            self.n += 1
            powers = [a[0] * V for a in self.asked]
            self.asked = [[*a[1:], now] for a, now in zip(self.asked, self.amps)]
            self.sent.append(self.bat_set)
            self.bat += (self.sent[max(0, len(self.sent) - self.dead)] - self.bat) / (1 + self.tau)
            self.bats.append(self.bat)
            self.grid.append(self.load + self.bat + sum(powers))
            st = self.hass.states.async_set
            if self.n % self.grid_every == 0:
                st("sensor.grid_power", str(self.grid[max(0, len(self.grid) - 1 - self.grid_delay)]),
                   {"unit_of_measurement": "W", "device_class": "power"})
            st("sensor.prices", "0.35", {"unit_of_measurement": "EUR/kWh", "prices": _prices(dt_util.now())})
            st("sensor.bat_soc", self.soc, {"unit_of_measurement": "%"})
            if self.power_sensor:
                st("sensor.bat_power", str(self.bats[max(0, len(self.bats) - 1 - self.bat_delay)]), {"unit_of_measurement": "W"})
            else:
                self.hass.states.async_remove("sensor.bat_power")
            st("number.bat_setpoint", str(self.bat_set), {"min": -self.max_w, "max": self.max_w})
            for name, w in zip(self._names(), powers):
                st(name, str(self.amps[0]), {"min": 0, "max": 16})
                st("sensor.charger_power", str(w), {"unit_of_measurement": "W"})
            await _step(self.rt, self.freezer)


async def _slow(hass: HomeAssistant, freezer: FrozenDateTimeFactory, cars: int = 0, battery: dict | None = None, **physics) -> SlowHouse:
    with patch.object(test_closed_loop, "BATTERY", {**BATTERY, **(battery or {})}):
        home = await _home(hass, freezer, cars=cars)
    h = SlowHouse(hass, freezer, home.rt, cars, True)
    for key, value in physics.items():
        setattr(h, key, value)
    return h


# (dead time, time constant, grid meter's delay, battery meter's delay)
DELAYS = [(1, 0.0, 0, 0), (1, 0.0, 0, 1), (1, 0.0, 1, 0), (1, 0.0, 0, 5), (1, 0.0, 5, 0), (2, 1.5, 3, 1), (2, 0.0, 1, 3), (1, 1.5, 5, 5)]


@pytest.mark.parametrize(("dead", "tau", "grid_delay", "bat_delay"), DELAYS)
async def test_grid_charging_settles_below_the_fuse_whatever_the_meters_delays(
        hass: HomeAssistant, freezer: FrozenDateTimeFactory, dead: int, tau: float, grid_delay: int, bat_delay: int) -> None:
    h = await _slow(hass, freezer, dead=dead, tau=tau, grid_delay=grid_delay, bat_delay=bat_delay)
    h.rt.battery.mode = "charge"
    await h.run(30)
    assert h.bat > 1900
    start = len(h.grid)
    h.load = 4300.0  # 5520 W may be taken: 1220 W is left for the battery
    await h.run(100)
    assert h.longest_over(25.0, start) <= 2 + grid_delay + dead + 2 * tau
    last = h.bats[-40:]
    assert max(last) - min(last) < 100 and abs(sum(last) / 40 - 1220) < 80, [round(b) for b in last]
    assert max(h.grid[-60:]) / V <= 25.0


@pytest.mark.parametrize(("dead", "tau", "grid_delay", "bat_delay"), DELAYS)
async def test_a_sale_settles_at_its_own_limit_whatever_the_meters_delays(
        hass: HomeAssistant, freezer: FrozenDateTimeFactory, dead: int, tau: float, grid_delay: int, bat_delay: int) -> None:
    h = await _slow(hass, freezer, battery={"trade_max_export_w": 1000}, dead=dead, tau=tau, grid_delay=grid_delay, bat_delay=bat_delay)
    h.load = 200.0
    with patch("custom_components.homeems.parts.battery.decide", lambda _i: SALE):
        await h.run(90)
    last = h.bats[-30:]
    assert max(last) - min(last) < 100 and abs(sum(last) / 30 + 1200) < 80, [round(b) for b in last]
    assert min(h.grid[-40:]) >= -1060


@pytest.mark.parametrize("grid_delay", [0, 4])
async def test_a_grid_meter_that_tells_every_ten_seconds_does_not_make_it_swing(
        hass: HomeAssistant, freezer: FrozenDateTimeFactory, grid_delay: int) -> None:
    h = await _slow(hass, freezer, battery={"max_charge_w": 5000}, max_w=5000.0, grid_delay=grid_delay, grid_every=10, tau=1.5)
    h.rt.battery.mode = "charge"
    await h.run(40)
    h.load = 4300.0
    await h.run(140)
    last = h.bats[-50:]
    assert max(last) - min(last) < 150 and abs(sum(last) / 50 - 1220) < 100, [round(b) for b in last[::5]]
    assert max(h.grid[-80:]) / V <= 25.0


async def test_room_that_comes_back_is_used_again(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _slow(hass, freezer, grid_delay=1)
    h.rt.battery.mode = "charge"
    h.load = 5400.0
    await h.run(40)
    assert h.bat < 300
    h.load = 500.0
    await h.run(30)
    assert h.bat > 1900


async def test_zero_on_the_meter_answers_at_its_own_pace(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """The steady room is for the limits alone: covering the house follows a load as fast as before."""
    h = await _slow(hass, freezer)
    h.rt.battery.mode = "zero_grid"
    await h.run(60)
    h.load = 1500.0
    n = len(h.grid)
    await h.run(35)
    assert h.grid[n + 1] < 300 and h.grid[n + 20] < 300 and h.grid[n + 30] < 200


@pytest.mark.parametrize("guard", [False, True])
async def test_the_connection_stays_guarded_while_the_state_of_charge_is_gone(
        hass: HomeAssistant, freezer: FrozenDateTimeFactory, guard: bool) -> None:
    h = await _slow(hass, freezer, battery={"grid_guard": True, "grid_guard_a": 26} if guard else None)
    assert (h.rt.battery.guard is not None) == guard
    h.rt.battery.mode = "charge"
    await h.run(30)
    n = len(h.grid)
    h.soc, h.load = "unavailable", 5000.0
    await h.run(50)
    assert sum(g / V > 25.0 for g in h.grid[n:]) <= 3
    assert h.bats[-1] > 300  # and it goes on with what there is room for
    await h.run(30)
    assert h.bat == 0  # gone for too long


async def test_grid_charging_without_a_power_sensor_is_steady(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _slow(hass, freezer, power_sensor=False)
    h.rt.battery.mode = "charge"
    h.load = 4300.0
    await h.run(60)
    writes = len(h.writes)
    await h.run(20)
    last = h.bats[-20:]
    assert max(last) - min(last) < 60 and abs(last[-1] - 1220) < 60, [round(b) for b in last]
    assert len(h.writes) - writes <= 3


@pytest.mark.parametrize("sensor", [True, False])
async def test_a_car_gets_the_rest_beside_a_battery_without_a_power_sensor(
        hass: HomeAssistant, freezer: FrozenDateTimeFactory, sensor: bool) -> None:
    """What the battery was asked is on the grid meter already: no room is kept for it once more."""
    h = await _slow(hass, freezer, cars=1, power_sensor=sensor)
    ch = next(iter(h.rt.chargers.values()))
    h.rt.update_charger(ch.subentry_id, mode="normal")
    h.rt.battery.mode = "charge"
    h.load = 800.0
    await h.run(180)
    assert h.bat > 1900 and h.amps[0] >= 9  # 24 A less 800 and 2000 W leaves 11 A
    assert max(h.grid[-60:]) / V <= 25.0


async def test_a_sale_without_a_power_sensor_is_steady(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _slow(hass, freezer, battery={"trade_max_export_w": 1000}, power_sensor=False)
    h.load = 200.0
    with patch("custom_components.homeems.parts.battery.decide", lambda _i: SALE):
        await h.run(60)
    last = h.bats[-20:]
    assert max(last) - min(last) < 60 and abs(last[-1] + 1200) < 60, [round(b) for b in last]


@pytest.mark.parametrize("mode", ["zero_grid", "hold"])
async def test_choosing_a_mode_does_not_drop_the_battery(hass: HomeAssistant, freezer: FrozenDateTimeFactory, mode: str) -> None:
    h = await _slow(hass, freezer, tau=1.0)
    h.rt.battery.mode = "zero_grid"
    h.load = 1500.0 if mode == "zero_grid" else -1500.0  # covering the house, or storing the sun
    await h.run(90)
    was = h.bat
    assert abs(abs(was) - 1500) < 60
    n = len(h.bats)
    h.rt.set_battery_mode(mode)
    await h.run(40)
    assert max(abs(b - was) for b in h.bats[n:]) < 150


async def test_leaving_grid_charging_still_starts_from_nothing(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _slow(hass, freezer)
    h.rt.battery.mode = "charge"
    await h.run(30)
    h.rt.set_battery_mode("zero_grid")
    await h.run(2)
    assert h.rt.battery.setpoint_w < 1000


@pytest.mark.parametrize(("house", "sold"), [(-1500.0, False), (200.0, True)])
async def test_only_a_real_sale_keeps_the_buffer(hass: HomeAssistant, freezer: FrozenDateTimeFactory, house: float, sold: bool) -> None:
    h = await _slow(hass, freezer, battery={"trade_max_export_w": 1000}, soc="80")
    h.load = house  # the sun delivers more than the sale may already, or not
    with patch("custom_components.homeems.parts.battery.decide", lambda _i: SALE):
        await h.run(20)
    assert (h.rt.battery.setpoint_w < -100) == sold and h.rt.battery.sold == sold


async def test_a_clock_set_back_does_not_blind_the_control(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _slow(hass, freezer)
    await h.run(20)
    assert h.rt.status == "active"
    freezer.move_to(dt_util.utcnow() - timedelta(minutes=10))
    await h.run(3)
    assert h.rt.status == "active" and h.rt.grid_w is not None
    h.soc = "unavailable"
    await h.run(75)
    assert h.rt.battery.decision.reason == "soc_unknown"  # the time it is waited for counts on the new clock
