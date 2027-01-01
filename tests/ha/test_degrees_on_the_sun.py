"""Degrees added to the set temperature on solar surplus and exactly the old value back; the hot run against legionella."""

from __future__ import annotations

import time
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homeems.const import DOMAIN
from test_init import OPTIONS, _entity
from test_sun_only import HEATER, House

FREEZER = {"kind": "cooling", "name": "Freezer", "flex_control": "thermostat", "control_entity": "input_number.freezer",
           "comfort_temperature": -18.0, "min_temperature": -26.0, "max_temperature": -15.0, "surplus_offset": 4.0,
           "rated_power_w": 100, "surplus_only": True, "surplus_delay_s": 30}
ROOM = {**HEATER, "surplus_temperature": None, "surplus_offset": 2.0, "min_temperature": 15.0}
BOILER = {"kind": "hot_water", "name": "Boiler", "flex_control": "thermostat", "control_entity": "climate.room",
          "comfort_temperature": 50.0, "min_temperature": 45.0, "max_temperature": 65.0, "rated_power_w": 2000,
          "use_solar_surplus": False, "legionella": True, "legionella_temperature": 60.0, "legionella_hold_min": 5,
          "legionella_days": 7, "setpoint_interval_min": 1}


class Numbers(House):
    """As the house, with a freezer whose set temperature is a number."""

    value: float = -18.3

    def show(self) -> None:
        super().show()
        self.hass.states.async_set("input_number.freezer", str(self.value), {"min": -30, "max": -10, "step": 0.5})

    def answer(self) -> None:
        super().answer()

        async def set_value(call) -> None:
            self.calls.append(("set_value", call.data["value"]))
            if not self.deaf:
                self.value = call.data["value"]
            self.show()

        self.hass.services.async_register("input_number", "set_value", set_value)


async def test_a_freezer_gets_colder_and_its_own_value_back(hass: HomeAssistant, freezer) -> None:
    h = Numbers(hass, freezer, FREEZER)
    await h.start()
    await h.tick(10, 5)
    assert h.calls == []
    await h.sun(2500)
    assert h.value == -22.5 and h.load.held["temp"] == -18.3 and h.load.level == "surplus"
    await h.sun(2500, n=40)
    assert len(h.calls) == 1  # four degrees once, not again and again
    await h.sun(0)
    assert h.value == -18.3 and h.load.held is None  # exactly, although the number goes in steps of 0.5


async def test_the_limit_holds_and_the_next_surplus_starts_from_the_new_value(hass: HomeAssistant, freezer) -> None:
    h = Numbers(hass, freezer, FREEZER)
    h.value = -24.0
    await h.start()
    await h.sun(2500)
    assert h.value == -26.0
    await h.sun(0)
    assert h.value == -24.0
    h.value = -17.0
    await h.sun(2500)
    assert h.value == -21.0
    await h.sun(0)
    assert h.value == -17.0


async def test_a_value_outside_the_limits_is_left_alone(hass: HomeAssistant, freezer) -> None:
    h = Numbers(hass, freezer, {**FREEZER, "min_temperature": 21.0, "max_temperature": 27.0})
    await h.start()
    await h.sun(2500)
    assert h.calls == [] and h.load.reason == "outside_limits"


async def test_the_old_value_is_kept_over_a_restart(hass: HomeAssistant, freezer) -> None:
    h = Numbers(hass, freezer, FREEZER)
    await h.start()
    await h.sun(2500)
    saved = h.rt._data()
    assert saved["loads"][h.load.subentry_id]["held"]["temp"] == -18.3
    assert await hass.config_entries.async_unload(h.entry.entry_id)
    await hass.async_block_till_done()
    assert h.value == -18.3  # and HomeEMS never leaves it behind


async def test_a_thermostat_gets_degrees_on_top(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, ROOM, mode="heat", temp=19.5)
    await h.start()
    await h.sun(2500)
    assert (h.mode, h.temp) == ("heat", 21.5)
    await h.sun(0)
    assert (h.mode, h.temp) == ("heat", 19.5)


async def test_a_thermostat_that_is_off_stays_off(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, ROOM, mode="off", temp=19.5)
    await h.start()
    await h.sun(2500)
    assert h.calls == [] and h.load.reason == "is_off"


async def test_changed_by_hand_stays(hass: HomeAssistant, freezer) -> None:
    h = Numbers(hass, freezer, FREEZER)
    await h.start()
    await h.sun(2500, n=40)
    h.value = -20.0
    await h.sun(2500)
    await h.sun(0)
    assert h.value == -20.0 and len(h.calls) == 1


async def test_with_the_price_the_degrees_go_on_the_comfort_temperature(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, {**ROOM, "surplus_only": False, "comfort_temperature": 19.0, "cheap_share_pct": 0,
                              "expensive_share_pct": 0, "setpoint_interval_min": 1, "surplus_threshold_w": 1000}, mode="heat", temp=17.0)
    await h.start()
    await h.tick(20, 5)
    assert h.temp == 19.0
    await h.sun(2500, n=30)
    assert h.temp == 21.0
    await h.sun(0, n=60)
    assert h.temp == 19.0
    await h.rt.async_set_active(False)
    assert h.temp == 17.0


# ------------------------------------------------------------- legionella
async def _boiler(hass, freezer, **conf):
    h = House(hass, freezer, {**BOILER, **conf}, mode="heat", temp=50.0, room=48.0)
    h.top = 80
    rt = await h.start()
    return h, rt, h.load.legionella


async def test_the_hot_run_and_back_to_normal(hass: HomeAssistant, freezer) -> None:
    h, rt, g = await _boiler(hass, freezer)
    g.last_t = time.time() - 8 * 86400  # overdue: planned at once
    await rt.async_plan()
    await h.tick(30, 5)
    assert g.active and h.load.level == "legionella" and h.temp == 62.0
    assert hass.states.get(_entity(hass, "load_status")).state == "legionella"
    h.room = 60.5
    await h.tick(70, 5)
    assert not g.active and time.time() - g.last_t < 120
    await h.tick(30, 5)
    assert h.temp <= 60.0 and h.load.level != "legionella"
    assert hass.states.get(_entity(hass, "legionella_last")).attributes["running"] is False


async def test_a_hot_run_done_sooner_than_planned_heats_no_longer(hass: HomeAssistant, freezer) -> None:
    h, rt, g = await _boiler(hass, freezer)
    g.last_t = time.time() - 8 * 86400
    await rt.async_plan()
    await h.tick(10, 5)
    assert g.active and h.temp == 62.0

    async def later() -> None:
        """The new plan takes long: the old one still says hot."""

    with patch.object(rt, "async_plan", later):
        h.room = 60.5
        await h.tick(100, 5)
        assert not g.active and h.load.planned_level(time.time()) == "legionella"
        assert h.temp < 60.0 and h.load.level != "legionella"


async def test_not_due_no_run(hass: HomeAssistant, freezer) -> None:
    h, rt, g = await _boiler(hass, freezer)
    g.last_t = time.time() - 86400
    await rt.async_plan()
    await h.tick(20, 5)
    assert not g.active and all(lv != "legionella" for _a, _b, lv in h.load.levels)


async def test_a_boiler_only_on_the_sun_still_gets_its_hot_run(hass: HomeAssistant, freezer) -> None:
    h, rt, g = await _boiler(hass, freezer, surplus_only=True, surplus_temperature=55.0)
    h.mode, h.temp = "off", 40.0
    await h.tick(3)
    g.last_t = time.time() - 8 * 86400
    await rt.async_plan()
    await h.tick(10, 5)
    assert g.active and (h.mode, h.temp) == ("heat", 62.0) and h.load.level == "legionella"
    h.room = 61.0
    await h.tick(100, 5)
    assert not g.active and (h.mode, h.temp) == ("off", 40.0) and h.load.held is None


async def test_a_run_that_fails_gives_a_notice(hass: HomeAssistant, freezer) -> None:
    h, rt, g = await _boiler(hass, freezer)
    g.last_t = time.time() - 8 * 86400
    await rt.async_plan()
    await h.tick(5, 5)
    g.started -= 9 * 3600
    await h.tick(30, 5)
    assert not g.active and g.failed_t is not None
    assert any(n["kind"] == "legionella" and n["params"]["failed"] for n in rt.notice_list())


async def test_switched_off_no_run_and_the_button(hass: HomeAssistant, freezer) -> None:
    h, rt, g = await _boiler(hass, freezer)
    button = _entity(hass, "legionella_now")
    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    await h.tick(30, 5)
    assert g.active and h.temp == 62.0
    await rt.async_update_load(h.load.subentry_id, enabled=False)
    await h.tick(3, 5)
    assert not g.active and h.temp == 50.0
    with pytest.raises(Exception, match="does not control"):
        await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)


# ------------------------------------------------------------- the form
async def _add(hass, kind, main, **sections):
    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type="appliance", title="x", unique_id=None, data={"kind": "monitor", "name": "x"})])
    entry.add_to_hass(hass)
    subs = hass.config_entries.subentries
    flow = await subs.async_init((entry.entry_id, "appliance"), context={"source": "user"})
    form = await subs.async_configure(flow["flow_id"], {"kind": kind})
    out = await subs.async_configure(form["flow_id"], {**main, **sections})
    return entry, form, out


async def test_a_freezer_in_the_form(hass: HomeAssistant) -> None:
    hass.states.async_set("input_number.freezer", "-18")
    entry, form, out = await _add(hass, "freezer", {"control_entity": "input_number.freezer"}, comfort={}, price={}, advanced={})
    assert form["step_id"] == "cooling" and out["type"] == "create_entry", out
    data = next(s.data for s in entry.subentries.values() if s.data["name"] != "x")
    assert data["kind"] == "cooling" and data["surplus_only"] and data["surplus_offset"] == 4 and data["min_temperature"] == -26


async def test_limits_that_do_not_fit_the_value(hass: HomeAssistant) -> None:
    hass.states.async_set("input_number.freezer", "4")
    _entry, _form, out = await _add(hass, "freezer", {"control_entity": "input_number.freezer"}, comfort={}, price={}, advanced={})
    assert out["errors"] == {"base": "setpoint_outside_limits"}


async def test_legionella_needs_the_water_temperature(hass: HomeAssistant) -> None:
    run = {"legionella": True, "legionella_temperature": 60, "legionella_hold_min": 30, "legionella_days": 7}
    rest = {"comfort": {}, "price": {}, "advanced": {}, "legionella_run": run}
    _entry, _form, out = await _add(hass, "hot_water", {"control_entity": "number.boiler"}, **rest)
    assert out["errors"] == {"temperature_entity": "legionella_needs_temperature"}
    subs = hass.config_entries.subentries
    out = await subs.async_configure(out["flow_id"], {"control_entity": "climate.boiler", **rest, "legionella_run": {**run, "legionella_temperature": 70}})
    assert out["errors"] == {"base": "legionella_above_max"}
    out = await subs.async_configure(out["flow_id"], {"control_entity": "climate.boiler", **rest})
    assert out["type"] == "create_entry"
