"""The smaller findings of the code review, in the integration."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.homeems import diagnostics, websocket
from custom_components.homeems.adapters.battery import BatteryAdapter
from custom_components.homeems.parts.common import PLAN_MAX_AGE_S
from test_closed_loop import _home
from test_init import BATTERY, OPTIONS, _set_states, _setup, entry  # noqa: F401
from test_slow_devices import _step


async def test_the_free_current_goes_with_the_grid_meter(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """B-19: an automation of the user must not go on with what was free before the meter went."""
    h = await _home(hass, freezer, battery=False, grid_max_age_s=30)
    await h.run(5)
    assert h.rt.free_current_a is not None
    h.shown = "unavailable"
    await h.run(60)
    assert h.rt.free_current_a is None


async def test_a_car_charging_from_the_battery_is_no_sun(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """B-22: charging at night from the battery: 0% sun, at what the energy in the battery cost."""
    h = await _home(hass, freezer)
    await h.run(40)
    ch, bat = next(iter(h.rt.chargers.values())), h.rt.battery
    bat.ledger.energy_kwh, bat.ledger.cost = 2.5, 0.75  # 0.30 per kWh
    ch.session_kwh = ch.session_cost = ch.session_solar_kwh = 0.0

    async def give(*_a) -> float:
        h.bat_set = -h.amps[0] * 230.0
        return h.bat

    with patch.object(h.rt, "_control_battery", give):
        h.load = 0.0
        h.bat_set = -max(h.amps[0] * 230.0, 1.0)
        await h.run(60)
    assert ch.session_kwh > 0.005 and ch.session_solar_kwh == pytest.approx(0.0, abs=0.003)
    assert ch.session_cost / ch.session_kwh == pytest.approx(0.30, abs=0.02)


def test_diagnostics_never_name_a_person() -> None:
    """B-24: a person or a tracker as the trigger of a profile."""
    out = diagnostics.redact({"profile_trigger": "person.jan", "list": ["device_tracker.phone_jan", "sensor.grid_power"]})
    assert out == {"profile_trigger": diagnostics.REDACTED, "list": [diagnostics.REDACTED, "sensor.grid_power"]}


def test_diagnostics_hide_the_calendar_a_profile_starts_with() -> None:
    """A calendar, a zone or a notifier often has somebody's name in its id; the plain code "calendar" tells nothing."""
    ids = ["calendar.jan_de_vries", "zone.home_of_jan", "notify.jans_phone"]
    assert [diagnostics.redact({"profile_trigger": x})["profile_trigger"] for x in ids] == [diagnostics.REDACTED] * 3
    assert diagnostics.redact({"goal_source": "calendar"}) == {"goal_source": "calendar"}


async def test_an_inverter_that_does_not_switch_off_is_not_limited(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """V-03: asked now and then (not every second), and not shown as limited while it goes on."""
    e = MockConfigEntry(domain="homeems", title="HomeEMS", options={
        **OPTIONS, "pv_limit_entity": "switch.inverter", "solar_power_entity": "sensor.solar"})
    e.add_to_hass(hass)
    hass.states.async_set("switch.inverter", "on")
    hass.states.async_set("sensor.solar", "3000", {"unit_of_measurement": "W", "device_class": "power"})
    await _setup(hass, e, freezer)
    off = async_mock_service(hass, "switch", "turn_off")
    on = async_mock_service(hass, "switch", "turn_on")
    rt = e.runtime_data
    rt.active = True
    with patch.object(rt.limiter, "switch", return_value=False):
        for _ in range(100):
            freezer.tick(timedelta(seconds=1))
            _set_states(hass)
            await _step(rt, freezer)
        assert 2 <= len(off) <= 5 and not rt.pv_limited
        hass.states.async_set("switch.inverter", "off")
        freezer.tick(timedelta(seconds=1))
        _set_states(hass)
        await _step(rt, freezer)
        assert rt.pv_limited  # it followed after all: ours to give back
    with patch.object(rt.limiter, "switch", return_value=True):
        freezer.tick(timedelta(seconds=1))
        _set_states(hass)
        await _step(rt, freezer)
    assert on


async def test_the_minimum_of_the_battery_stays_when_its_entity_goes(hass: HomeAssistant) -> None:
    """V-06: the device's own minimum of 25% holds while it does not answer for a moment, not the 10% set here."""
    hass.states.async_set("number.bat_min", "25", {"unit_of_measurement": "%"})
    hass.states.async_set("number.bat_max", "80", {"unit_of_measurement": "%"})
    a = BatteryAdapter(hass, {**BATTERY, "min_soc": 10, "min_soc_entity": "number.bat_min", "max_soc_entity": "number.bat_max"})
    assert (a.reading().min_soc, a.reading().max_soc) == (25, 80)
    for name in ("number.bat_min", "number.bat_max"):
        hass.states.async_set(name, "unavailable")
    assert (a.reading().min_soc, a.reading().max_soc) == (25, 80)
    hass.states.async_set("number.bat_min", "15", {"unit_of_measurement": "%"})
    assert a.reading().min_soc == 15


async def test_an_old_plan_is_not_followed_for_ever(
        hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:  # noqa: F811
    """V-06: planning that keeps failing: the last plan holds for some hours, then the battery goes by the meter."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    assert rt.plan is not None
    with patch.object(rt.extras, "make_plan", side_effect=ValueError("no")):
        freezer.tick(timedelta(hours=1))
        await rt.async_plan()
        assert rt.plan is not None and rt.plan_error
        freezer.tick(timedelta(seconds=PLAN_MAX_AGE_S))
        await rt.async_plan()
        assert rt.plan is None
    await rt.async_plan()
    assert rt.plan is not None and rt.plan_error is None


async def test_what_the_cards_need(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:  # noqa: F811
    """B-17: the cost of the charging planned comes from the plan. B-26: the power of the battery for "what if"."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers.values()))
    rt.update_charger(ch.subentry_id, mode="smart", manual_soc=20, target_soc=60)
    await rt.async_plan()
    out = websocket.plan_payload(rt)
    car = out["chargers"][0]
    assert ch.planned_kwh > 1 and car["planned_cost"] == pytest.approx(rt.plan.ev[ch.subentry_id].cost, abs=0.001)
    # and per quarter, where it charges
    costs = {s["s"]: s["cost"][ch.subentry_id] for s in out["slots"] + out["ahead"] if "cost" in s}
    assert set(costs) == {s["s"] for s in out["slots"] + out["ahead"] if ch.subentry_id in s["loads"]}
    assert sum(costs.values()) == pytest.approx(car["planned_cost"], abs=0.005)
    assert out["battery"]["max_charge_w"] == 2000
    # a car that stops by itself before the target takes less than it is offered: only what it takes counts per quarter
    ch.keep_stop_soc(ch.soc.soc + 6)
    await rt.async_plan()
    out = websocket.plan_payload(rt)
    rows = [s for s in out["slots"] + out["ahead"] if "cost" in s]
    assert rows and rows == [s for s in out["slots"] + out["ahead"] if ch.subentry_id in s["loads"]]
    taken = {s["s"]: s["loads"][ch.subentry_id] / 1000 * (s["e"] - s["s"]) / 3_600_000 for s in rows}
    assert sum(taken.values()) < ch.planned_kwh - 1
    for s in rows:
        assert s["cost"][ch.subentry_id] <= taken[s["s"]] * s["ip"] + 0.001
