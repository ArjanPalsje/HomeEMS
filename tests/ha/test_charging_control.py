"""Charging through the whole integration: one phase or three under a limit, a restart halfway, the sun for two cars,
the state of charge of a car that was away, and a charger that shows little of itself."""

from __future__ import annotations

from datetime import timedelta
import time
from unittest.mock import patch

from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.homeems.const import DOMAIN
from test_closed_loop import _home as _two_cars
from test_init import CHARGER, OPTIONS, _prices
from test_profiles_v2x import PHASES, Home, _sub
from test_review_control import _make, _on, _tick

KWH = {"unit_of_measurement": "kWh"}
PLAN = "custom_components.homeems.runtime.HomeEMSRuntime.async_plan"


class House(Home):
    """Once it answers every meter tells once per step what is: a second value at the same moment is not looked at."""

    kwh = 1000.0
    answers = False

    def answer(self) -> None:
        super().answer()
        self.answers = True

    def show(self) -> None:
        if not self.answers:
            super().show()
            return
        st = self.hass.states.async_set
        st("sensor.grid_power", str(self.house + self.car_w), {"unit_of_measurement": "W", "device_class": "power"})
        st("sensor.prices", "0.35", {"unit_of_measurement": "EUR/kWh", "prices": _prices(dt_util.now())})
        st("number.charger_current", str(self.values["number.charger_current"]), {"min": 0, "max": 16})
        st("sensor.charger_power", str(self.car_w), {"unit_of_measurement": "W"})
        st("sensor.charger_energy", f"{self.kwh:.4f}", KWH)
        st("select.phases", self.phase_select, {"options": ["1", "3"]})

    async def tick(self, n=1, s=1.0) -> None:
        for _ in range(n):
            self.kwh += self.car_w * s / 3_600_000
            await super().tick(1, s)


# ------------------------------------------------------------------ one phase or three under an import limit
async def _limited(hass, freezer, limit_w: float, house: float = 200, max_a: float = 16, **conf):
    home = House(hass, freezer, house=house, binary_sensor__plug="on")
    home.phases = 3
    rt = await home.make([_sub("ev_charger", "Driveway", {**PHASES, "max_current_a": max_a, **conf})],
                         {**OPTIONS, "phases": 3, "import_limit_w": limit_w})
    ch = next(iter(rt.chargers.values()))
    rt.update_charger(ch.subentry_id, mode="smart", manual_soc=20, target_soc=100)
    ch.departure = (dt_util.now() + timedelta(hours=7)).time().replace(microsecond=0)
    await home.on()
    return home, rt, ch


@pytest.mark.parametrize(("limit_w", "max_a"), [(4500, 16), (3500, 10)])
async def test_a_plan_between_one_and_three_phases_charges_on_one(hass, freezer, limit_w, max_a) -> None:
    home, _rt, ch = await _limited(hass, freezer, limit_w, max_a=max_a)
    await home.tick(400, 5)
    assert home.phase_writes == ["1"] and home.values["number.charger_current"] >= max_a - 1
    assert home.kwh - 1000 > 0.6 * max_a * 230 * 2000 / 3_600_000 and ch.phases == 1


@pytest.mark.parametrize("switching", [True, False])
async def test_three_phases_just_under_the_import_limit_start(hass, freezer, switching) -> None:
    conf = {} if switching else {"phase_switch_entity": None}
    home, _rt, ch = await _limited(hass, freezer, 5000, **conf)
    await home.tick(200, 5)
    assert ch.phases == 3 and home.values["number.charger_current"] == 6 and home.kwh - 1000 > 0.7


async def test_one_phase_when_the_house_leaves_too_little_for_three(hass, freezer) -> None:
    """Planned for three phases, but the house takes more than was expected: one phase still fits under the limit."""
    home, _rt, ch = await _limited(hass, freezer, 5000, house=1100)
    with patch(PLAN):
        ch.plan_power = [(time.time() - 60, time.time() + 7200, 4140.0)]
        await home.tick(200, 5)
    assert home.phase_writes == ["1"] and home.kwh - 1000 > 0.4


async def test_a_house_that_goes_up_and_down_does_not_keep_switching(hass, freezer) -> None:
    """The import limit leaves room for three phases half of the time: one phase, with hardly a switch back."""
    home, _rt, ch = await _limited(hass, freezer, 5000, house=1100)
    with patch(PLAN):
        ch.plan_power = [(time.time() - 60, time.time() + 7200, 4140.0)]
        for i in range(700):
            home.house = 1100 if i * 5 // 400 % 2 == 0 else 300
            await home.tick(1, 5)
    assert home.phase_writes in (["1"], ["1", "3", "1"]) and home.kwh - 1000 > 2.5


async def test_fast_under_a_limit_too_low_for_three_phases(hass, freezer) -> None:
    home, _rt, ch = await _limited(hass, freezer, 4200)
    ch.mode = "fast"
    await home.tick(200, 5)
    assert home.phase_writes == ["1"] and home.kwh - 1000 > 0.6


# ------------------------------------------------------------------ a restart while the car charges
async def _started(hass, freezer, phases: str, amps: float, mode: str, house: float) -> tuple:
    home = House(hass, freezer, house=house, binary_sensor__plug="on")
    home.phases, home.phase_select = 3, phases
    home.values["number.charger_current"] = amps
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={**OPTIONS, "phases": 3},
                        subentries_data=[_sub("ev_charger", "Driveway", {**PHASES, "start_delay_s": 60})])
    e.add_to_hass(hass)
    freezer.move_to("2026-12-07 20:00:00+00:00")
    home.show()
    assert await hass.config_entries.async_setup(e.entry_id)
    home.answer()
    home.show()
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    ch.mode, rt.active = mode, True
    ch.soc.manual(time.time(), 20)
    await home.tick(50)
    return home, ch


async def test_a_car_on_one_phase_charges_on_over_a_restart(hass, freezer) -> None:
    home, ch = await _started(hass, freezer, "1", 8.0, "solar", -2300)
    assert ch.phases == 1 and ch.reason == "solar" and not home.phase_writes
    assert all(v >= 6 for e, v in home.writes if e == "number.charger_current")


async def test_a_car_on_three_phases_waits_for_the_first_plan(hass, freezer) -> None:
    with patch(PLAN):
        home, ch = await _started(hass, freezer, "3", 10.0, "smart", 500)
    assert ch.phases == 3 and ch.reason == "planned" and not home.phase_writes
    assert all(v >= 6 for e, v in home.writes if e == "number.charger_current")


async def test_what_was_charged_during_a_restart_is_in_the_session(hass, freezer) -> None:
    """No state of charge: the energy target ends the charge, also with a part of it while Home Assistant was away."""
    home = House(hass, freezer, binary_sensor__plug="on")
    rt = await home.make([_sub("ev_charger", "Driveway", {**CHARGER, "connected_entity": "binary_sensor.plug", "start_delay_s": 0})])
    e, ch = rt.entry, next(iter(rt.chargers.values()))
    rt.update_charger(ch.subentry_id, mode="fast", energy_target_kwh=2.0)
    await home.on()
    await home.tick(60, 5)
    before, start, watts = ch.session_kwh, home.kwh, home.car_w
    assert before > 0.05 and watts > 1000
    assert await hass.config_entries.async_unload(e.entry_id)
    home.values["number.charger_current"] = watts / 230  # it charges on, whatever is sent last
    freezer.tick(900)
    home.kwh += watts * 900 / 3_600_000
    home.show()
    assert await hass.config_entries.async_setup(e.entry_id)
    home.answer()
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    cost = ch.session_cost
    await home.tick(2)
    away = home.kwh - start
    assert ch.session_kwh == pytest.approx(before + away, abs=0.02)
    assert ch.session_cost - cost == pytest.approx(away * rt.import_price, rel=0.05)
    await home.tick(400, 5)
    assert ch.reason == "target_reached" and home.kwh - 1000 == pytest.approx(2.0, abs=0.1)


# ------------------------------------------------------------------ the sun
@pytest.mark.parametrize("way", ["standard", "pure", "hybrid"])
async def test_sun_for_one_car_goes_to_one_of_two(hass, freezer, way) -> None:
    """No order set, two cars on the sun and enough for one: they do not start and stop together."""
    h = await _two_cars(hass, freezer, cars=2, battery=False)
    for ch in h.rt.chargers.values():
        ch.mode, ch.conf["ev_sun_mode"] = "solar", way
        ch.controller.config.start_delay_s, ch.controller.config.stop_delay_s = 60, 300
    h.load = -1900.0
    starts, on = [0, 0], [False, False]
    for _ in range(900):
        await h.run(1)
        now = [a >= 6 for a in h.amps]
        starts = [n + (b and not a) for n, a, b in zip(starts, on, now)]
        on = now
    assert sorted(starts) == [0, 1] and sum(max(0.0, g) for g in h.grid) / 3_600_000 < 0.02


@pytest.mark.parametrize("way", ["standard", "pure"])
async def test_a_car_on_the_sun_is_not_stopped_for_one_that_comes_later(hass, freezer, way) -> None:
    """No order set: the first in the list is plugged in while the second charges on all the sun there is."""
    h = await _two_cars(hass, freezer, cars=2, battery=False)
    first, second = h.rt.chargers.values()
    for ch in (first, second):
        ch.conf["ev_sun_mode"], ch.controller.config.start_delay_s = way, 60
    first.mode, second.mode = "off", "solar"
    h.load = -1900.0
    await h.run(200)
    assert h.amps[0] == 0 and h.amps[1] >= 6
    first.mode, n = "solar", len(h.writes)
    await h.run(400)
    assert h.amps[0] == 0 and h.amps[1] >= 6 and not [v for _e, v in h.writes[n:] if v == 0]


async def test_sun_just_under_the_minimum_starts_one_car(hass, freezer) -> None:
    """Pure sun may be 50 W short: enough for the first car, not for both."""
    h = await _two_cars(hass, freezer, cars=2, battery=False)
    for ch in h.rt.chargers.values():
        ch.mode, ch.conf["ev_sun_mode"] = "solar", "pure"
    h.load, most = -1350.0, [0.0, 0.0]
    for _ in range(300):
        await h.run(1)
        most = [max(a, b) for a, b in zip(most, h.amps)]
    assert sorted(most) == [0, 6]


async def test_sun_for_two_cars_is_shared(hass, freezer) -> None:
    h = await _two_cars(hass, freezer, cars=2, battery=False)
    for ch in h.rt.chargers.values():
        ch.mode = "solar"
        ch.controller.config.start_delay_s, ch.controller.config.stop_delay_s = 60, 300
    h.load = -5000.0
    await h.run(600)
    assert min(h.amps) >= 6 and sum(max(0.0, -g) for g in h.grid[-200:]) / 200 < 500


async def test_sun_past_the_target_finds_one_phase(hass, freezer) -> None:
    home = House(hass, freezer, house=-2200, binary_sensor__plug="on")
    home.phases = 3
    rt = await home.make([_sub("ev_charger", "Driveway", {**PHASES, "ev_sun_past_goal": True})], {**OPTIONS, "phases": 3})
    ch = next(iter(rt.chargers.values()))
    rt.update_charger(ch.subentry_id, mode="smart", manual_soc=85, target_soc=80)
    await home.on()
    await home.tick(300)
    assert home.phase_writes == ["1"] and ch.reason == "solar" and home.values["number.charger_current"] >= 6


# ------------------------------------------------------------------ the state of charge of a car that was away
PLUG = {**CHARGER, "connected_entity": "binary_sensor.plug"}


async def test_a_state_of_charge_entered_before_plugging_in_stays(hass, freezer) -> None:
    on, off = {"binary_sensor.plug": ("on",)}, {"binary_sensor.plug": ("off",)}
    e = await _make(hass, freezer, [_sub("ev_charger", "Driveway", PLUG)], on)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    rt.update_charger(ch.subentry_id, manual_soc=70)
    await _tick(hass, freezer, 3, extra=on)
    await _tick(hass, freezer, 70, extra=off)
    assert ch.soc.soc is None
    rt.update_charger(ch.subentry_id, manual_soc=45)
    await _tick(hass, freezer, 5, extra=off)
    await _tick(hass, freezer, 3, extra=on)
    assert ch.soc.soc == 45


async def test_an_old_state_of_charge_is_forgotten_over_a_restart_too(hass, freezer) -> None:
    on, off = {"binary_sensor.plug": ("on",)}, {"binary_sensor.plug": ("off",)}
    e = await _make(hass, freezer, [_sub("ev_charger", "Driveway", PLUG)], on)
    ch = next(iter(e.runtime_data.chargers.values()))
    e.runtime_data.update_charger(ch.subentry_id, manual_soc=70)
    await _tick(hass, freezer, 3, extra=on)
    await _tick(hass, freezer, 5, extra=off)
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    ch = next(iter(e.runtime_data.chargers.values()))
    assert ch.soc.soc == 70
    await _tick(hass, freezer, 60, extra=off)
    assert ch.soc.soc is None


@pytest.mark.parametrize(("seconds", "soc"), [(10, 72), (70, 60)])
async def test_a_car_that_comes_back_with_the_same_reading(hass, freezer, seconds, soc) -> None:
    """Away for a while the car was driven: its report counts again. A flicker of the plug sensor is no drive."""
    on, off = {"binary_sensor.plug": ("on",)}, {"binary_sensor.plug": ("off",)}
    car = {"sensor.car_soc": ("60", {"unit_of_measurement": "%"})}
    e = await _make(hass, freezer, [_sub("ev_charger", "Driveway", {**PLUG, "ev_soc_entity": "sensor.car_soc"})], on)
    ch = next(iter(e.runtime_data.chargers.values()))
    await _tick(hass, freezer, 3, extra={**on, **car})
    ch.soc.integrated_kwh += (72 - 60) / 100 * ch.soc.capacity_kwh / ch.soc.efficiency
    assert ch.soc.soc == pytest.approx(72)
    await _tick(hass, freezer, seconds, extra=off)
    await _tick(hass, freezer, 3, extra=on)
    await _tick(hass, freezer, 3, extra={**on, **car})
    assert ch.soc.soc == pytest.approx(soc)


# ------------------------------------------------------------------ charging on, without a power sensor
@pytest.mark.parametrize("meter", [True, False])
async def test_charging_on_without_a_power_sensor(hass, freezer, meter) -> None:
    """The car is full when the kWh meter stands still for long; a meter in steps of 0.1 kWh is not standing still, and
    without any meter nothing tells."""
    conf = {k: v for k, v in CHARGER.items() if k != "charger_power_entity" and (meter or k != "charger_energy_entity")}
    e = await _make(hass, freezer, [_sub("ev_charger", "Driveway", conf)])
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    async_mock_service(hass, "number", "set_value")
    await _on(hass)
    rt.update_charger(ch.subentry_id, mode="smart", target_soc=80, manual_soc=80, charge_on=True)
    kwh = 1000.0

    async def run(steps: int, takes: bool) -> None:
        nonlocal kwh
        for _ in range(steps):
            kwh += 1400 * 5 / 3_600_000 if takes else 0.0
            shown = {"sensor.charger_energy": (f"{int(kwh * 10 + 1e-6) / 10:.1f}", KWH)} if meter else {}
            await _tick(hass, freezer, 1, s=5, extra={
                "number.charger_current": (str(ch.current_a), {"min": 0, "max": 16}), **shown})

    await run(200, True)
    assert ch.charge_on and ch.current_a >= 6
    await run(220, False)
    assert ch.charge_on is not meter
