"""A device that hangs or fails must not hold the control loop, which guards the grid connection (review B-04, V-01, V-02)."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import time
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant, ServiceCall
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homeems.const import DOMAIN
from test_init import APPLIANCE, BATTERY, CHARGER, OPTIONS, _set_states, _setup

HEATER = {"name": "Heater", "kind": "hot_water", "flex_control": "switch", "control_entity": "switch.heater",
          "comfort_temperature": 50, "min_temperature": 40, "max_temperature": 60, "temperature_entity": "sensor.boiler",
          "rated_power_w": 2000, "min_on_min": 0, "min_off_min": 0}


async def _home(hass: HomeAssistant, freezer: FrozenDateTimeFactory, *subs: tuple[str, str, dict], **charger):
    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={**OPTIONS, "control_interval_s": 3600}, subentries_data=[
        ConfigSubentryData(subentry_type="ev_charger", title="Driveway", unique_id=None,
                           data={**CHARGER, "current_write_interval_s": 0, **charger}),
        *(ConfigSubentryData(subentry_type=k, title=t, data=d, unique_id=None) for k, t, d in subs)])
    entry.add_to_hass(hass)
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    rt.active = True
    ch = next(iter(rt.chargers.values()))
    rt.update_charger(ch.subentry_id, mode="fast", manual_soc=20, target_soc=80)
    return entry, rt, ch


async def _step(rt, freezer: FrozenDateTimeFactory) -> float:
    """One control step with the clock running: how long it took (s)."""
    t0 = time.monotonic()
    task = asyncio.ensure_future(rt._async_tick())
    for _ in range(400):
        if task.done():
            break
        await asyncio.sleep(0)
        if not task.done():
            freezer.tick(timedelta(seconds=0.05))
    assert task.done()
    return time.monotonic() - t0


class Hang:
    """A service that never answers (Home Assistant's own time limit ends it)."""

    def __init__(self, hass: HomeAssistant, domain: str, service: str) -> None:
        self.gate, self.calls = asyncio.Event(), 0
        hass.services.async_register(domain, service, self)

    async def __call__(self, _call: ServiceCall) -> None:
        self.calls += 1
        await self.gate.wait()


def _amps(hass: HomeAssistant) -> list[float]:
    written: list[float] = []

    async def write(call: ServiceCall) -> None:
        if call.data["entity_id"] == "number.charger_current":
            written.append(float(call.data["value"]))
            hass.states.async_set("number.charger_current", call.data["value"], {"min": 0, "max": 16})

    hass.services.async_register("number", "set_value", write)
    return written


async def _overload(hass: HomeAssistant, rt, ch, freezer: FrozenDateTimeFactory, written: list[float]) -> float:
    """The house jumps far over the main fuse while the car charges at 16 A: seconds until the charger is turned down."""
    t0 = time.monotonic()
    n = len(written)
    for _ in range(12):
        freezer.tick(timedelta(seconds=1))
        _set_states(hass, grid_w=9000)
        hass.states.async_set("number.charger_current", "16", {"min": 0, "max": 16})
        hass.states.async_set("sensor.charger_power", "3680", {"unit_of_measurement": "W"})
        await _step(rt, freezer)
        if any(a < 16 for a in written[n:]):
            return time.monotonic() - t0
    raise AssertionError("never turned down")


def _charging(rt, ch) -> None:
    ch.controller.current_a = ch.current_a = 16.0
    ch.adapter._last_current, ch.adapter._last_enabled = 16.0, True


@pytest.mark.parametrize("what", ["appliance", "switch", "thermostat", "sun_only"])
async def test_a_hanging_device_does_not_hold_the_grid_guard(hass: HomeAssistant, freezer: FrozenDateTimeFactory, what: str) -> None:
    subs = {"appliance": ("appliance", "Dishwasher", APPLIANCE), "switch": ("appliance", "Heater", HEATER),
            "thermostat": ("appliance", "Heater", {**HEATER, "flex_control": "thermostat", "control_entity": "number.boiler"}),
            "sun_only": ("appliance", "Heater", {**HEATER, "surplus_only": True})}[what]
    hass.states.async_set("switch.heater", "off")
    hass.states.async_set("number.boiler", "40", {"min": 30, "max": 70, "step": 1})
    hass.states.async_set("sensor.boiler", "35", {"unit_of_measurement": "°C", "device_class": "temperature"})
    _entry, rt, ch = await _home(hass, freezer, subs)
    written = _amps(hass)
    gate = asyncio.Event()
    calls = 0

    async def hang(*_a, **_k):
        nonlocal calls
        calls += 1
        await gate.wait()

    dev = next(iter([*rt.appliances.values(), *rt.loads.values()]))
    if what == "appliance":
        dev.adapter.ready = lambda: True
        rt._new_job(dev)
        dev.job.planned_start = time.time() - 1
    names = ("async_start",) if what == "appliance" else ("async_switch", "async_set_temperature")
    with patch.multiple(dev.adapter, **{n: hang for n in names}):
        if what == "sun_only":
            rt._control_load = hang  # the same step, whatever it does inside
        _set_states(hass, grid_w=-3000 if what != "appliance" else 500)
        first = await _step(rt, freezer)
        assert calls == 1 and first <= 1.5  # a short wait, then the control goes on
        _charging(rt, ch)
        assert await _overload(hass, rt, ch, freezer, written) <= 6.0
        assert calls == 1  # and no second command beside the one still on its way
        gate.set()
        await hass.async_block_till_done()


async def test_a_battery_kick_does_not_hold_the_step(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """The checks of the battery send more than one command with a wait in between: beside the control, in the battery's
    own queue, and the newest setpoint is the last word."""
    _entry, rt, _ch = await _home(hass, freezer, ("battery", "Battery", BATTERY))
    gate, order = asyncio.Event(), []

    async def kick(*_a):
        order.append("kick")
        await gate.wait()
        order.append("kicked")
        return "woke it"

    async def none(*_a):
        return None

    async def put(w, force=False):
        order.append(round(w))
        return True

    ad = rt.battery.adapter
    with patch.multiple(ad, async_check_stall=kick, async_check_runaway=none, async_set=put):
        assert await _step(rt, freezer) <= 2.5 and order[-1] == "kick"
        n = len(order)
        assert await _step(rt, freezer) <= 0.5 and len(order) == n  # its command waits behind the kick
        gate.set()
        for _ in range(20):
            await asyncio.sleep(0)
        assert order[n] == "kicked" and isinstance(order[n + 1], int) and rt.battery.last_message == "woke it"


async def test_a_failing_device_waits_longer_each_time(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    hass.states.async_set("switch.heater", "off")
    hass.states.async_set("sensor.boiler", "35", {"unit_of_measurement": "°C", "device_class": "temperature"})
    _entry, rt, ch = await _home(hass, freezer, ("appliance", "Heater", HEATER))
    rt.update_charger(ch.subentry_id, mode="off")
    load = next(iter(rt.loads.values()))
    at: list[float] = []

    async def refuse(*_a, **_k):
        at.append(time.monotonic())
        raise OSError("gone")

    with patch.object(load.adapter, "async_switch", refuse):
        for _ in range(130):
            freezer.tick(timedelta(seconds=1))
            _set_states(hass, grid_w=500)
            await _step(rt, freezer)
    gaps = [round(b - a) for a, b in zip(at, at[1:])]
    assert 4 <= len(at) <= 6 and gaps == sorted(gaps) and gaps[0] >= 5 and gaps[-1] >= 35, gaps


async def test_the_first_steps_of_two_loads_do_not_take_the_same_room(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """A load whose switch is still on its way holds its room already."""
    hass.states.async_set("switch.heater", "off")
    hass.states.async_set("sensor.boiler", "35", {"unit_of_measurement": "°C", "device_class": "temperature"})
    _entry, rt, ch = await _home(hass, freezer, ("appliance", "Heater", HEATER))
    rt.update_charger(ch.subentry_id, mode="off")
    load = next(iter(rt.loads.values()))
    gate = asyncio.Event()

    async def hang(*_a, **_k):
        await gate.wait()

    with patch.object(load.adapter, "async_switch", hang):
        await _step(rt, freezer)
        assert load.on_t is not None, (load.reason, load.level, load.adapter.is_on())
        assert sum(rt._pending_a(time.time(), 1)) > 5
        gate.set()
        await hass.async_block_till_done()


async def test_a_battery_whose_control_keeps_failing_is_stopped(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    _entry, rt, ch = await _home(hass, freezer, ("battery", "Battery", BATTERY))
    stops, controlled = [], []

    async def stop():
        stops.append(time.monotonic())
        return True

    async def fail(*_a):
        raise ValueError("broken")

    org = rt._control_charger

    async def charger(*a):
        controlled.append(1)
        await org(*a)

    def unreadable():
        raise ValueError("no reading")

    ad = rt.battery.adapter
    rt.battery.setpoint_w = 3000.0
    with patch.object(rt, "_control_battery", fail), patch.object(rt, "_control_charger", charger), \
            patch.object(ad, "async_stop", stop):
        for _ in range(4):
            await _step(rt, freezer)
        assert not stops and rt.battery.setpoint_w == 3000.0  # a hiccup: it holds
        await _step(rt, freezer)
        assert len(stops) == 1 and rt.battery.setpoint_w == 0.0
        assert len(controlled) == 5  # the chargers were controlled all the time
    controlled.clear()
    with patch.object(ad, "reading", unreadable):
        await _step(rt, freezer)
    assert ch is not None and rt.status != "error"
    await _step(rt, freezer)
    assert rt._bat_fails == 0


async def test_a_control_that_keeps_failing_goes_to_the_safe_state(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    _entry, rt, _ch = await _home(hass, freezer)
    safe = []

    async def note():
        safe.append(1)

    def broken(*_a):
        raise ValueError("broken")

    with patch.object(rt, "_phase_currents", broken), patch.object(rt, "_safe_state", note):
        for _ in range(4):
            await _step(rt, freezer)
        assert not safe
        await _step(rt, freezer)
        assert safe == [1] and rt.status == "error"
    await _step(rt, freezer)
    assert rt._tick_fails == 0 and rt.status == "active"


@pytest.mark.parametrize(("limit", "now_a", "written"), [(0, 16.0, []), (8, 16.0, [8.0]), (8, 6.0, []), (3, 16.0, [6.0])])
async def test_the_current_while_home_assistant_is_down(
        hass: HomeAssistant, freezer: FrozenDateTimeFactory, limit: float, now_a: float, written: list[float]) -> None:
    _entry, rt, ch = await _home(hass, freezer, stop_current_a=limit)
    out = _amps(hass)
    _charging(rt, ch)
    ch.controller.current_a = ch.current_a = ch.adapter._last_current = now_a
    hass.states.async_set("number.charger_current", str(now_a), {"min": 0, "max": 16})
    await rt._async_on_ha_stop(None)
    assert out == written


async def test_letting_go_waits_for_a_step_still_busy(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    _entry, rt, _ch = await _home(hass, freezer)
    order = []

    async def busy():
        await asyncio.sleep(0)
        order.append("step")

    async def restore():
        order.append("restored")

    rt._steps_until = 0.0
    await rt._device_step("x", busy, "failed")
    with patch.object(rt, "_restore_thermostats", restore):
        await rt.async_set_active(False)
    assert order == ["step", "restored"]


async def test_a_sale_keeps_its_own_limit_when_the_house_uses_less(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Review B-06: at most 1000 W sold, whatever the plan expected of the house."""
    from custom_components.homeems.core.battery_control import BatteryDecision

    _entry, rt, _ch = await _home(hass, freezer, ("battery", "Battery", {
        **BATTERY, "max_discharge_w": 5000, "allow_export": True, "trade_max_export_w": 1000}))
    sale = BatteryDecision("fixed", setpoint_w=-1800.0, max_charge_w=2000, max_discharge_w=5000, reason="plan_export")
    bat_w, exported = 0.0, []
    with patch("custom_components.homeems.parts.battery.decide", lambda _i: sale):
        for t in range(40):
            house = 800 if t < 15 else 200
            freezer.tick(timedelta(seconds=1))
            _set_states(hass, grid_w=house + bat_w)
            hass.states.async_set("sensor.bat_soc", "80", {"unit_of_measurement": "%"})
            hass.states.async_set("sensor.bat_power", str(bat_w), {"unit_of_measurement": "W"})
            await _step(rt, freezer)
            exported.append(-(house + bat_w))
            bat_w = rt.battery.setpoint_w
    assert rt.battery.decision.reason == "plan_export"
    assert exported[10] == pytest.approx(1000, abs=60)  # as planned
    assert max(exported[17:]) <= 1060 and exported[-1] >= 900, exported
