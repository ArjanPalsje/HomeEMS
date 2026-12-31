"""Charging on the sun without starting and stopping all the time, the sun past the target, and a car that stops by
itself: simulated with a grid meter that shows the car before the charger's own meter does."""

from __future__ import annotations

from collections import deque
from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant, ServiceCall
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.homeems.const import DOMAIN
from test_init import CHARGER, OPTIONS, _setup

HOUSE_W = 300.0


class Car:
    """A charger with a car: it draws power ``lag_s`` after it is switched on, its own meter is ``late_s`` behind."""

    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory, lag_s: int = 24, late_s: int = 3) -> None:
        self.hass, self.freezer, self.lag_s = hass, freezer, lag_s
        self.amps, self.on_s, self.kwh, self.full = 0.0, 0, 1000.0, False
        self.seen: deque[float] = deque([0.0] * late_s, maxlen=late_s)
        self.starts = self.stops = 0
        self.drawn: list[float] = []

    async def write(self, call: ServiceCall) -> None:
        if call.data["entity_id"] == "number.charger_current":
            self.amps = float(call.data["value"])

    async def run(self, seconds: int, sun: float | list[float]) -> None:
        for i in range(seconds):
            sun_w = sun if isinstance(sun, (int, float)) else sun[i % len(sun)]
            if self.amps >= 6:
                self.starts += self.on_s == 0
                self.on_s += 1
            else:
                self.stops += self.on_s > 0
                self.on_s = 0
            w = self.amps * 230 if self.on_s > self.lag_s and not self.full else 0.0
            self.kwh += w / 3_600_000
            self.drawn.append(w)
            late = self.seen[0]
            self.seen.append(w)
            self.freezer.tick(timedelta(seconds=1))
            self.hass.states.async_set("sensor.grid_power", str(HOUSE_W + w - sun_w),
                                       {"unit_of_measurement": "W", "device_class": "power"})
            self.hass.states.async_set("number.charger_current", str(self.amps), {"min": 0, "max": 16})
            self.hass.states.async_set("sensor.charger_power", str(late), {"unit_of_measurement": "W"})
            self.hass.states.async_set("sensor.charger_energy", f"{self.kwh:.4f}", {"unit_of_measurement": "kWh"})
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done()


async def _car(hass: HomeAssistant, freezer: FrozenDateTimeFactory, mode: str, soc: float, **conf):
    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={**OPTIONS, "control_interval_s": 1}, subentries_data=[
        ConfigSubentryData(subentry_type="ev_charger", title="Driveway", unique_id=None, data={
            **CHARGER, "start_delay_s": 5, "stop_delay_s": 300, "upscale_delay_s": 30, "max_up_step_a": 5,
            "response_s": 3, "measure_delay_s": 2, **conf})])
    entry.add_to_hass(hass)
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    car = Car(hass, freezer)
    hass.services.async_register("number", "set_value", car.write)
    ch = next(iter(rt.chargers.values()))
    rt.update_charger(ch.subentry_id, manual_soc=soc, target_soc=80, mode=mode)
    rt.active = True
    return rt, ch, car


async def test_the_sun_starts_the_car_once(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """The car starting, seen first by the grid meter, is no surplus gone: one start, and a steady current."""
    _rt, ch, car = await _car(hass, freezer, "solar", 60)
    await car.run(420, HOUSE_W + 2100)
    assert car.starts == 1 and car.stops == 0 and ch.reason == "solar"
    assert len({round(w) for w in car.drawn[-200:]}) == 1  # not up and down
    assert abs(car.drawn[-1] - 2070) < 240


async def test_a_dip_of_the_sun_does_not_stop_the_car(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    _rt, ch, car = await _car(hass, freezer, "solar", 60)
    await car.run(240, HOUSE_W + 2100)
    n = len(car.drawn)
    await car.run(5, 0)  # all of it gone for a moment
    await car.run(60, HOUSE_W + 2100)
    assert car.stops == 0 and min(car.drawn[n:]) > 2000
    # gone for longer: down to the least the charger can, and only after the stop delay a stop
    await car.run(200, 0)
    assert car.stops == 0 and car.amps == 6
    await car.run(200, 0)
    assert car.stops == 1 and car.amps == 0


async def test_clouds_around_the_least_current(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """The surplus around what the charger needs at least, going up and down: hardly any starts."""
    _rt, _ch, car = await _car(hass, freezer, "solar", 60)
    await car.run(900, [HOUSE_W + 1900] * 50 + [HOUSE_W + 900] * 40)
    assert car.starts == 1 and car.stops == 0


async def test_the_sun_past_the_target_in_every_mode(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    rt, ch, car = await _car(hass, freezer, "smart", 85)
    await car.run(90, HOUSE_W + 2100)
    assert ch.reason == "target_reached" and car.starts == 0  # as it always was
    ch.conf = {**ch.conf, "ev_sun_past_goal": True}
    for mode in ("smart", "normal", "fast"):
        ch.mode = mode
        await car.run(100, HOUSE_W + 2100)
        assert ch.reason == "solar" and 6 <= car.amps <= 10, mode
        assert rt._charger_takes_sun(ch), mode
    assert car.starts == 1
    ev = rt._ev_inputs(dt_now())[0]
    assert ev.request.solar_only and ev.request.deadline is None and ev.request.energy_kwh > 5
    ch.target_soc = 95  # below its target: normal charging is no sun-taker, smart charging is
    assert [rt._charger_takes_sun(ch) for ch.mode in ("normal", "fast", "smart")] == [False, False, True]
    ch.target_soc = 80
    ch.mode = "off"
    await car.run(5, HOUSE_W + 2100)
    assert car.amps == 0
    # never past the hard limit
    ch.mode, ch.conf = "smart", {**ch.conf, "ev_hard_limit": 80}
    await car.run(90, HOUSE_W + 2100)
    assert car.amps == 0 and ch.reason == "hard_limit"


def dt_now() -> float:
    import time
    return time.time()


async def test_a_car_that_stops_by_itself(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Its own limit is below the target: no longer in the plan, still offered, and remembered for the next night."""
    from custom_components.homeems.websocket import plan_payload

    rt, ch, car = await _car(hass, freezer, "normal", 60)
    await car.run(900, 0)
    assert ch.session_kwh > 0.5 and ch.car_takes_kwh(ch.energy_needed_kwh()) == ch.energy_needed_kwh() > 5
    car.full = True
    await car.run(500, 0)
    assert not ch.car_stop.done
    await car.run(130, 0)
    assert ch.car_stop.done and ch.reason == "car_full" and car.amps > 6  # offered on: it may go on after all
    stop = ch.stop_soc
    assert stop == round(ch.soc.soc, 1) and 60 < stop < 65
    ev = rt._ev_inputs(dt_now())[0]
    assert ev.takes_kwh == 0 and ev.request.energy_kwh > 5
    shown = plan_payload(rt)["chargers"][0]
    assert shown["car_done"] and not shown["starting"]
    # kept over a restart
    saved = rt._data()["chargers"][ch.subentry_id]
    assert saved["stop_soc"] == stop and saved["car_done_t"]
    # it goes on after all (its limit was raised): counted on again, and past the old limit that is forgotten
    car.full = False
    await car.run(70, 0)
    assert not ch.car_stop.done and ch.stop_soc == stop and ch.reason == "normal"
    ch.soc.manual(dt_now(), stop - 10)
    assert abs(rt._ev_inputs(dt_now())[0].takes_kwh - 10 / 100 * 50 / 0.9) < 0.6
    ch.soc.manual(dt_now(), stop + 3)
    await car.run(2, 0)
    assert ch.stop_soc is None


async def test_waiting_for_a_card_is_not_a_full_car(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """A car that never charged in this session, or a charger that waits for a card: nothing learned from it."""
    _rt, ch, car = await _car(hass, freezer, "normal", 60)
    car.full = True
    await car.run(700, 0)
    assert not ch.car_stop.done and ch.stop_soc is None


async def test_pure_sun_stops_at_once_and_waits_a_minute(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    _rt, ch, car = await _car(hass, freezer, "solar", 60, ev_sun_mode="pure")
    enough = HOUSE_W + 2100
    await car.run(30, enough)
    await car.run(2, 0)  # not a minute without a break: the wait starts again
    await car.run(50, enough)
    assert car.starts == 0
    await car.run(25, enough)
    assert car.starts == 1
    # the car starts drawing (24 s later), first seen by the grid meter only: that is no sun gone
    await car.run(180, enough)
    assert car.starts == 1 and car.stops == 0 and car.drawn[-1] > 1300
    await car.run(3, 0)  # a kettle of a few seconds
    await car.run(60, enough)
    assert car.stops == 0
    n = len(car.drawn)
    await car.run(12, 0)
    assert car.stops == 1 and car.amps == 0 and sum(w > 0 for w in car.drawn[n:]) <= 10
    await car.run(55, enough)
    assert car.starts == 1
    await car.run(15, enough)
    assert car.starts == 2
    # less sun, still enough: down with it, never more than the sun gives
    await car.run(200, enough)
    n = len(car.drawn)
    await car.run(60, HOUSE_W + 1500)
    assert car.stops == 1 and max(car.drawn[n + 15:]) <= 1500


async def test_hybrid_bridges_a_dip_at_the_least_current(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    from custom_components.homeems.websocket import plan_payload

    rt, ch, car = await _car(hass, freezer, "solar", 60, ev_sun_mode="hybrid")
    enough, until = HOUSE_W + 2500, lambda: plan_payload(rt)["chargers"][0]["sun_bridge_until"]
    await car.run(50, enough)
    assert car.starts == 0  # enough sun for a minute first
    await car.run(200, enough)
    assert car.starts == 1 and car.amps >= 9 and until() is None
    # 300 W short of the least current (1380 W): down to it at once, and a stop after a minute
    await car.run(12, HOUSE_W + 1080)
    assert car.amps == 6 and car.stops == 0 and 44 < until() / 1000 - dt_now() < 56
    c = plan_payload(rt)["chargers"][0]
    assert c["sun_has"] and abs(c["sun_low"]["w"] - 300) < 30 and c["sun_low"]["then"] == "stop" and 0 < c["sun_low"]["used"] < 0.4
    await car.run(38, HOUSE_W + 1080)
    assert car.stops == 0
    await car.run(150, enough)  # back in time: on with the sun, and the next dip has its full time again
    assert car.stops == 0 and car.amps > 6 and until() is None
    await car.run(180, HOUSE_W + 1280)  # 100 W short: 200 s
    assert car.stops == 0 and car.amps == 6
    await car.run(30, HOUSE_W + 1280)
    assert car.stops == 1 and car.amps == 0
    await car.run(55, enough)
    assert car.starts == 1
    await car.run(100, enough)
    assert car.starts == 2
    await car.run(15, 0)  # all of it gone: 20 s
    assert car.stops == 1 and car.amps == 6
    await car.run(10, 0)
    assert car.stops == 2


def test_the_curve_of_too_little_sun() -> None:
    from custom_components.homeems.const import EV_SUN_CURVE
    from custom_components.homeems.core.ev import SunBridge, bridge_s

    curve = list(EV_SUN_CURVE)
    assert [round(bridge_s(w, curve)) for w in (20, 50, 100, 300, 800, 1400)] == [600, 600, 200, 60, 20, 20]
    assert round(bridge_s(200, curve)) == 94 and bridge_s(200, curve[::-1]) == bridge_s(200, curve)
    assert bridge_s(100, [(100, 60)] * 4) == 60 and bridge_s(500, [(100, 60)] * 4) == 60 and bridge_s(9, []) == 0
    # a dip that gets deeper: half of the time used at 100 W leaves half of the time at 800 W
    b, t = SunBridge(), 0.0
    while t <= 100:
        assert not b.step(t, 100, 50, curve, 60)
        t += 1
    n = 0
    while not b.step(t, 800, 50, curve, 60):
        t, n = t + 1, n + 1
    assert 9 <= n <= 11
    # enough sun gives it back
    b.reset()
    for t in range(150):
        b.step(t, 100, 50, curve, 60)
    for t in range(150, 212):
        assert not b.step(t, 0, 50, curve, 60)
    assert b.used == 0 and b.until is None


async def test_the_way_of_the_sun_leaves_planned_charging_alone(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    for how in ("pure", "hybrid"):
        rt, ch, car = await _car(hass, freezer, "normal", 60, ev_sun_mode=how)
        await car.run(120, 0)
        assert car.starts == 1 and car.stops == 0 and car.amps >= 11 and ch.reason == "normal", how
        assert await hass.config_entries.async_unload(rt.entry.entry_id)
        hass.config_entries.async_entries(DOMAIN)
        await hass.config_entries.async_remove(rt.entry.entry_id)


async def test_a_slow_charger_meter_does_not_stop_pure_sun(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """The charger's meter 12 s behind the grid meter: seen late, but never as the sun gone."""
    _rt, _ch, car = await _car(hass, freezer, "solar", 60, ev_sun_mode="pure")
    car.seen = deque([0.0] * 12, maxlen=12)
    await car.run(500, HOUSE_W + 2500)
    assert car.starts == 1 and car.stops == 0 and car.drawn[-1] > 2000


def test_the_delays_of_each_way() -> None:
    from custom_components.homeems.core.ev import sun_with_car

    assert sun_with_car(-1400, 1380, 0) == -20 and sun_with_car(2000, 1380, 0) == 2000  # never a reason to go up
    assert sun_with_car(700, 1380, 0) == 1380 and sun_with_car(700, 1380, 1400) == 700


async def test_a_few_watts_short_is_enough_sun(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """20 W below what the least current takes: it starts, and goes on; what is set as too much of it does not."""
    _rt, ch, car = await _car(hass, freezer, "solar", 60, ev_sun_mode="pure")
    await car.run(50, HOUSE_W + 1360)
    assert car.starts == 0  # it waits its minute all the same
    await car.run(120, HOUSE_W + 1360)
    assert car.starts == 1 and car.stops == 0 and car.amps == 6
    ch.conf = {**ch.conf, "ev_sun_slack_w": 0}
    await car.run(15, HOUSE_W + 1360)
    assert car.stops == 1
