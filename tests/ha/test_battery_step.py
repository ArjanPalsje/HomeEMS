"""The steps of the home battery's control apart: its reading, its limits and the setpoint that carries out a decision."""

from __future__ import annotations

from dataclasses import replace
import time
from types import SimpleNamespace

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
import pytest

from custom_components.homeems.core.battery_control import BatteryDecision
from custom_components.homeems.core.measurement import CLOCK_BACK_S
from custom_components.homeems.parts.battery import NO_ROOM, BatteryLimits
from custom_components.homeems.parts.common import BAT_SOC_GRACE_S, BAT_SOC_STALE_S
from test_closed_loop import _home

LIMITS = BatteryLimits(charge_w=900.0, floor_w=-700.0, sale_floor_w=-300.0)


@pytest.mark.parametrize(("limits", "asked", "test", "discharge", "sale"), [
    (LIMITS, 2000.0, 900.0, None, None),
    (LIMITS, 500.0, 500.0, None, None),
    (LIMITS, 0.0, 0.0, None, None),
    (LIMITS, -200.0, -200.0, -200.0, -200.0),
    (LIMITS, -500.0, -500.0, -500.0, -300.0),
    (LIMITS, -2000.0, -700.0, -700.0, -300.0),
    (NO_ROOM, 2000.0, 0.0, None, None),
    (NO_ROOM, -2000.0, 0.0, 0.0, 0.0),
])
def test_a_fixed_power_stays_within_the_connection(
        limits: BatteryLimits, asked: float, test: float, discharge: float | None, sale: float | None) -> None:
    assert limits.test_power(asked) == test
    if discharge is not None:
        assert (limits.discharge(asked), limits.discharge(asked, sale=True)) == (discharge, sale)


async def test_the_limits_come_from_the_house_and_what_may_go_to_the_grid(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    rt = (await _home(hass, freezer)).rt
    bat = rt.battery
    rt.grid.export_limit_w, bat.conf["trade_max_export_w"] = 1000.0, 300.0
    rt._bat_shown_w, bat.house.value = -500.0, None  # the averages start again
    limits = rt._battery_limits(bat, 100.0, [10.0])  # the battery gives 500 W of the 600 W the house uses
    assert bat.house_w == 600 and (limits.floor_w, limits.sale_floor_w) == (-1600, -900)
    assert limits.charge_w > 0
    assert rt._battery_limits(bat, 100.0, []).charge_w == 0  # no current known: no room
    bat.conf["trade_max_export_w"], bat.house.value = 0, None
    limits = rt._battery_limits(bat, 100.0, [10.0])
    assert limits.sale_floor_w == limits.floor_w  # no limit of its own


@pytest.mark.parametrize("reason", ["plan_export", "manual_discharge", "efficiency_test", "response_test"])
async def test_no_fixed_discharge_passes_the_limits(hass: HomeAssistant, freezer: FrozenDateTimeFactory, reason: str) -> None:
    rt = (await _home(hass, freezer)).rt
    bat = rt.battery
    r = bat.adapter.reading()
    bat.pi.reset(time.monotonic(), 400.0)
    setpoint = rt._battery_setpoint(time.time(), bat, r, BatteryDecision("fixed", -2000.0, reason=reason), None, LIMITS, 0.0)
    assert setpoint == (-300 if reason == "plan_export" else -700)
    assert bat.pi.state is None  # the PI starts again after it


async def test_the_setpoint_of_a_battery_that_follows_the_meter(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Three ways to follow it: the PI, holding while a charger was just switched, and resting while the guard helps."""
    rt = (await _home(hass, freezer)).rt
    bat, now = rt.battery, time.time()
    r = bat.adapter.reading()
    follow = BatteryDecision("pi", max_charge_w=2000.0, max_discharge_w=350.0)
    inputs = SimpleNamespace(sun_first_w=0.0, protected_load_w=0.0)

    def setpoint() -> float:
        return rt._battery_setpoint(now, bat, r, follow, inputs, LIMITS, 3000.0)

    ch = next(iter(rt.chargers.values()))
    ch.power_jump_t, ch.last_power_w = now, 0.0
    bat.pi.state, bat.setpoint_w = None, -500.0
    bat.decision = replace(follow, kind="fixed")
    assert setpoint() == -350  # the PI from 0 W, down to what the battery may give
    bat.setpoint_w = 250.0
    assert setpoint() == 250 == bat.pi.state.output  # it holds, and the PI goes on from there
    bat.setpoint_w = -500.0
    assert setpoint() == -350  # also then within its limits
    bat.guard, bat.guard_base = SimpleNamespace(active=True), 120.0
    assert setpoint() == 120
    assert rt._battery_setpoint(now, bat, r, BatteryDecision("off"), inputs, LIMITS, 3000.0) == 0 and bat.pi.state is None


async def test_the_state_of_charge_that_may_be_used(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    rt = (await _home(hass, freezer)).rt
    bat, now = rt.battery, time.time()
    good = replace(bat.adapter.reading(), soc=50.0, soc_received_at=now)
    lost = replace(good, soc=None, soc_received_at=None)
    rt._bat_good, rt._bat_soc_t = None, 0.0
    assert rt._with_soc_grace(now, bat, lost).soc is None  # never had one
    assert rt._with_soc_grace(now, bat, good) is good and rt._bat_good == (now, good)
    assert rt._with_soc_grace(now + BAT_SOC_GRACE_S - 1, bat, lost).soc == 50
    assert rt._with_soc_grace(now + BAT_SOC_GRACE_S, bat, lost).soc is None
    assert rt._with_soc_grace(now + BAT_SOC_STALE_S, bat, good).soc == 50  # the same report again
    assert rt._with_soc_grace(now + BAT_SOC_STALE_S + 1, bat, good).soc is None
    assert rt._with_soc_grace(now - CLOCK_BACK_S, bat, lost).soc is None and rt._bat_good is None  # the clock went back


async def test_a_reaction_test_gets_the_limits_of_the_step(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    rt = (await _home(hass, freezer)).rt
    now, r = time.time(), rt.battery.adapter.reading()
    for asked, given in ((1000.0, 900.0), (-1000.0, -700.0), (0.0, 0.0)):
        rt._response_step = lambda *_a, asked=asked: asked
        assert rt._response_test_decision(now, r, LIMITS) == BatteryDecision("fixed", given, reason="response_test")
