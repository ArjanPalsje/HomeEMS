"""The control in a closed loop with a simulated house, and what happens when a measurement goes or HomeEMS reloads."""

from __future__ import annotations

from datetime import timedelta
import time
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.homeems.const import DOMAIN
from custom_components.homeems.core.battery_control import BatteryDecision
from test_init import APPLIANCE, BATTERY, CHARGER, OPTIONS, _prices, _set_states, _setup
from test_slow_devices import _step

V = 230.0


class House:
    """A house on 1 × 25 A: a battery that follows in a second, cars that follow in three."""

    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory, rt, cars: int, battery: bool) -> None:
        self.hass, self.freezer, self.rt, self.battery = hass, freezer, rt, battery
        self.load, self.bat, self.bat_set = 500.0, 0.0, 0.0
        self.amps = [0.0] * cars
        self.asked: list[list[float]] = [[0.0] * 4 for _ in range(cars)]
        self.kwh = [1000.0] * cars
        self.grid: list[float] = []
        self.shown: str | float | None = None  # what the grid meter shows instead of the truth
        self.writes: list[tuple[str, float]] = []
        hass.services.async_register("number", "set_value", self._write)

    async def _write(self, call: ServiceCall) -> None:
        entity, value = call.data["entity_id"], float(call.data["value"])
        self.writes.append((entity, value))
        if entity == "number.bat_setpoint":
            self.bat_set = value
        else:
            self.amps[self._names().index(entity)] = value

    def _names(self) -> list[str]:
        return ["number.charger_current", "number.charger2_current"][:len(self.amps)]

    async def run(self, seconds: int) -> None:
        for _ in range(seconds):
            self.freezer.tick(timedelta(seconds=1))
            powers = [a[0] * V for a in self.asked]
            self.asked = [[*a[1:], now] for a, now in zip(self.asked, self.amps)]
            self.bat = self.bat_set
            grid = self.load + self.bat + sum(powers)
            self.grid.append(grid)
            st = self.hass.states.async_set  # every meter once a second: a second value at the same moment is not looked at
            st("sensor.grid_power", str(grid if self.shown is None else self.shown), {"unit_of_measurement": "W", "device_class": "power"})
            st("sensor.prices", "0.35", {"unit_of_measurement": "EUR/kWh", "prices": _prices(dt_util.now())})
            st("sensor.bat_soc", "50", {"unit_of_measurement": "%"})
            st("sensor.bat_power", str(self.bat), {"unit_of_measurement": "W"})
            st("number.bat_setpoint", str(self.bat_set), {"min": -2000, "max": 2000})
            for i, (name, w) in enumerate(zip(self._names(), powers)):
                self.kwh[i] += w / 3_600_000
                p = "sensor.charger" if i == 0 else "sensor.charger2"
                st(name, str(self.amps[i]), {"min": 0, "max": 16})
                st(f"{p}_power", str(w), {"unit_of_measurement": "W"})
                st(f"{p}_energy", str(self.kwh[i]), {"unit_of_measurement": "kWh"})
            await _step(self.rt, self.freezer)

    def longest_over(self, limit_a: float, start: int = 0) -> int:
        worst = now = 0
        for g in self.grid[start:]:
            now = now + 1 if g / V > limit_a else 0
            worst = max(worst, now)
        return worst


async def _home(hass, freezer, cars: int = 1, battery: bool = True, **options) -> House:
    second = {**CHARGER, "name": "Garage", "current_entity": "number.charger2_current", "charger_power_entity": "sensor.charger2_power",
              "charger_energy_entity": "sensor.charger2_energy"}
    fast = {"start_delay_s": 0, "upscale_delay_s": 20, "current_write_interval_s": 0, "response_s": 3}
    subs = [("ev_charger", "Driveway", {**CHARGER, **fast}), ("ev_charger", "Garage", {**second, **fast})][:cars]
    if battery:
        subs.append(("battery", "Battery", BATTERY))
    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={**OPTIONS, "control_interval_s": 3600, **options}, subentries_data=[
        ConfigSubentryData(subentry_type=k, title=t, data=d, unique_id=None) for k, t, d in subs])
    entry.add_to_hass(hass)
    hass.states.async_set("number.charger2_current", "0", {"min": 0, "max": 16})
    hass.states.async_set("sensor.charger2_power", "0", {"unit_of_measurement": "W"})
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    rt.active = True
    for ch in rt.chargers.values():
        rt.update_charger(ch.subentry_id, mode="fast", manual_soc=20, target_soc=80)
    house = House(hass, freezer, rt, cars, battery)
    house.entry = entry
    return house


async def test_battery_car_and_house_on_one_phase(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _home(hass, freezer)
    await h.run(150)
    assert h.amps[0] >= 14  # room enough: the car charges
    for load in (4300.0, 700.0, 3000.0, 5200.0):  # hob, oven, kettle
        start = len(h.grid)
        h.load = load
        await h.run(45)
        # the plan may stop the battery while the car charges at full: 3 s to be sure, 3 s of the charger, 2 s to see it
        assert h.longest_over(25.0, start) <= 9, [round(g / V, 1) for g in h.grid[start:]]
        assert sum(g / V > 25.0 for g in h.grid[start:]) <= 18 and max(h.grid[start + 1:]) / V <= 25.0 * 1.45
        assert min(h.grid[start + 15:]) >= -300  # and the battery does not feed the grid
    last = [v for e, v in h.writes if e == "number.charger_current"][-30:]
    assert all(v == 0 or 6 <= v <= 16 for v in last)
    h.load = 500.0
    n = len(h.writes)
    await h.run(150)
    ups = [v for e, v in h.writes[n:] if e == "number.charger_current"]
    assert h.amps[0] >= 14 and len(ups) <= 12  # back up in a few steps, not up and down


async def test_two_cars_share_the_connection(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _home(hass, freezer, cars=2, battery=False)
    await h.run(240)
    assert h.longest_over(25.0) <= 8
    assert max(h.grid[-60:]) / V <= 25.0 and sum(h.amps) >= 12  # the room is used
    start = len(h.grid)
    h.load = 4000.0
    await h.run(60)
    assert h.longest_over(25.0, start) <= 8 and max(h.grid[start + 20:]) / V <= 25.0


@pytest.mark.parametrize("value", ["unavailable", "unknown", "nan", "inf"])
async def test_without_a_grid_meter_everything_goes_to_its_safe_state(
        hass: HomeAssistant, freezer: FrozenDateTimeFactory, value: str) -> None:
    h = await _home(hass, freezer, grid_max_age_s=30)
    sale = BatteryDecision("fixed", setpoint_w=1500.0, max_charge_w=2000, max_discharge_w=2000, reason="plan_grid_charge")
    with patch("custom_components.homeems.parts.battery.decide", lambda _i: sale):
        await h.run(60)
        assert h.bat_set > 1000 and h.amps[0] >= 6
        h.shown = value
        await h.run(90)
        assert h.bat_set == 0 and h.amps[0] <= 6
    h.shown = None
    await h.run(120)
    assert h.amps[0] >= 10  # the meter is back: it goes on


async def test_an_absurd_reading_never_asks_more_than_the_devices_can(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _home(hass, freezer)
    await h.run(60)
    for h.shown in (1e9, -1e9):
        await h.run(20)
    assert all(-2000 <= v <= 2000 for e, v in h.writes if e == "number.bat_setpoint")
    assert all(0 <= v <= 16 for e, v in h.writes if e == "number.charger_current")


async def test_a_reload_during_a_sale_stops_the_battery_first(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _home(hass, freezer, cars=0)
    sale = BatteryDecision("fixed", setpoint_w=-1500.0, max_charge_w=2000, max_discharge_w=2000, reason="plan_export")
    with patch("custom_components.homeems.parts.battery.decide", lambda _i: sale):
        await h.run(20)
        assert h.bat_set < -1000
        n = len(h.writes)
        assert await hass.config_entries.async_unload(h.entry.entry_id)
        await hass.async_block_till_done()
    assert h.writes[n:] and h.writes[-1] == ("number.bat_setpoint", 0.0)
    assert await hass.config_entries.async_setup(h.entry.entry_id)
    await hass.async_block_till_done()
    rt = h.entry.runtime_data
    assert rt is not h.rt and rt.battery.sold  # and the buffer still holds after it


async def test_a_reload_during_a_program_does_not_start_it_again(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type="appliance", title="Dishwasher", data=APPLIANCE, unique_id=None)])
    entry.add_to_hass(hass)
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    rt.active = True
    presses = async_mock_service(hass, "button", "press")
    app = next(iter(rt.appliances.values()))
    rt._new_job(app)
    app.job.planned_start = time.time() - 1
    for _ in range(12):
        freezer.tick(timedelta(seconds=1))
        _set_states(hass)
        await _step(rt, freezer)
    job = app.job
    assert len(presses) == 1 and job.status == "running"
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    presses = async_mock_service(hass, "button", "press")
    rt2 = entry.runtime_data
    app2 = next(iter(rt2.appliances.values()))
    assert rt2 is not rt and app2.job.job_id == job.job_id and app2.job.status == "running"
    for _ in range(140):
        freezer.tick(timedelta(seconds=60))
        _set_states(hass)
        await _step(rt2, freezer)
    assert not presses and app2.job.status == "done"
