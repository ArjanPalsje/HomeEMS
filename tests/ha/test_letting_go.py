"""HomeEMS lets go of devices: control switched off, one device no longer controlled, removed, reloaded, stopped."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState, ConfigSubentryData
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.homeems.const import CONF_PROFILE_PAUSE, DOMAIN
from test_hybrid_voice import Pump
from test_init import BATTERY, OPTIONS, _entity, _prices
from test_profiles_v2x import BATTERY2, PHASES, V2G, Home, _sub, _v2g
from test_sun_only import HEATER, SWITCH, House


def _heater(name: str, **kw) -> dict:
    return {"kind": "heating", "name": name, "flex_control": "switch", "control_entity": f"switch.{name}",
            "temperature_entity": f"sensor.{name}_t", "comfort_temperature": 20.0, "min_temperature": 15.0,
            "max_temperature": 24.0, "rated_power_w": 1000, "use_solar_surplus": False, **kw}


def _pump(name: str, **kw) -> dict:
    return {"kind": "switched", "name": name, "control_entity": f"switch.{name}", "rated_power_w": 1000, "daily_hours": 24,
            "use_solar_surplus": False, **kw}


FRIDGE = {**_heater("fridge"), "kind": "cooling", "comfort_temperature": 6.0, "min_temperature": 2.0, "max_temperature": 8.0}


class Plugs:
    """Devices on switches that do what they are told, unless they refuse; their temperatures are set by the test."""

    def __init__(self, hass, freezer, *devices: dict, others=(), **on: str) -> None:
        self.hass, self.freezer = hass, freezer
        self.subs = [_sub("appliance", d["name"], d) for d in devices] + list(others)
        self.on = {d["name"]: "off" for d in devices} | on
        self.temp = {d["name"]: 17.0 for d in devices}
        self.calls: list[tuple[str, str]] = []
        self.refuse: set[str] = set()
        self.grid = "500"
        freezer.move_to("2026-12-07 09:30:00+00:00")

    def show(self) -> None:
        st = self.hass.states
        st.async_set("sensor.grid_power", self.grid, {"unit_of_measurement": "W"})
        st.async_set("sensor.prices", "0.35", {"prices": _prices(dt_util.now())})
        for name, state in self.on.items():
            st.async_set(f"switch.{name}", state)
            st.async_set(f"sensor.{name}_t", str(self.temp[name]), {"unit_of_measurement": "°C"})

    async def _turn(self, call) -> None:
        name = call.data["entity_id"].split(".")[1]
        self.calls.append((name, call.service))
        if name in self.refuse:
            raise HomeAssistantError("busy")
        self.on[name] = "on" if call.service == "turn_on" else "off"
        self.show()

    async def start(self):
        self.entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=self.subs)
        self.entry.add_to_hass(self.hass)
        self.show()
        assert await self.hass.config_entries.async_setup(self.entry.entry_id)
        await self.hass.async_block_till_done()
        for service in ("turn_on", "turn_off"):
            self.hass.services.async_register("homeassistant", service, self._turn)
        await self.tick(3)
        await self.rt.async_set_active(True)
        await self.tick(3)
        return self.rt

    @property
    def rt(self):
        return self.entry.runtime_data

    def load(self, name: str):
        return next(x for x in self.rt.loads.values() if x.name == name)

    async def tick(self, n=1, s=1.0) -> None:
        for _ in range(n):
            self.freezer.tick(timedelta(seconds=s))
            self.show()
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done()


# ------------------------------------------------------------- one device
@pytest.mark.parametrize("how", ["device", "profile"])
async def test_a_device_no_longer_controlled_gets_no_heat_and_a_cooler_goes_on(hass, freezer, how) -> None:
    """HomeEMS was their thermostat: nobody else would switch the heater off, or the fridge on again."""
    away = _sub("profile", "Away", {"name": "Away", "profile_kind": "away"})
    h = Plugs(hass, freezer, _heater("heater"), FRIDGE, others=[away], fridge="on")
    h.temp["fridge"] = 1.0
    rt = await h.start()
    assert h.on == {"heater": "on", "fridge": "off"}
    if how == "device":
        for sid in rt.loads:
            await rt.async_update_load(sid, enabled=False)
    else:
        for c in rt.profiles.profiles.values():
            c[CONF_PROFILE_PAUSE] = list(rt.loads)
        await rt.profiles.async_select("Away")
    await hass.async_block_till_done()
    assert not any(x.enabled for x in rt.loads.values())
    assert h.on == {"heater": "off", "fridge": "on"}
    h.on["heater"] = "on"  # by hand: no longer a matter of HomeEMS
    await h.tick(30, 10)
    assert h.on["heater"] == "on"


@pytest.mark.parametrize("meter", [True, False])
async def test_a_heater_that_refuses_to_go_off_is_told_again(hass, freezer, meter) -> None:
    h = Plugs(hass, freezer, _heater("heater"))
    rt = await h.start()
    h.refuse = {"heater"}
    await rt.async_update_load(h.load("heater").subentry_id, enabled=False)
    await h.tick(2)
    assert h.on["heater"] == "on"
    h.refuse = set()
    h.grid = "500" if meter else "unavailable"
    await h.tick(20, 5)
    assert h.on["heater"] == "off" and h.load("heater").ours is None


@pytest.mark.parametrize("how", ["control", "device", "ended halfway"])
async def test_a_switch_that_shows_its_command_late_goes_off_as_well(hass, freezer, how) -> None:
    """Switched on a moment ago, or still on its way: its state says off, and it would come on after HomeEMS let go."""
    h = Plugs(hass, freezer, _pump("pump"), pump="unavailable")
    rt = await h.start()
    asked, gate = [], asyncio.Event()

    async def late(call) -> None:
        asked.append(call.service)
        if how == "ended halfway" and call.service == "turn_on":
            await gate.wait()

    for service in ("turn_on", "turn_off"):
        hass.services.async_register("homeassistant", service, late)
    h.on["pump"] = "off"
    h.show()
    freezer.tick(timedelta(seconds=1))
    async_fire_time_changed(hass)
    for _ in range(200):
        await asyncio.sleep(0)
    assert asked == ["turn_on"]
    if how == "device":
        await rt.async_update_load(h.load("pump").subentry_id, enabled=False)
    else:
        off = asyncio.ensure_future(rt.async_set_active(False))
        for _ in range(400):  # the clock of the event loop stands still as well
            await asyncio.sleep(0)
            if off.done():
                break
            freezer.tick(timedelta(seconds=0.05))
        await off
    assert asked == ["turn_on", "turn_off"]
    gate.set()
    await hass.async_block_till_done()


# ------------------------------------------------------------- all of them
async def test_one_that_refuses_or_is_away_does_not_keep_the_others_on(hass, freezer) -> None:
    h = Plugs(hass, freezer, _heater("a"), _heater("b"), _heater("c"))
    rt = await h.start()
    assert set(h.on.values()) == {"on"}
    h.refuse, h.on["b"] = {"a"}, "unavailable"
    h.show()
    await rt.async_set_active(False)
    assert h.on == {"a": "on", "b": "unavailable", "c": "off"}
    h.refuse, h.on["b"] = set(), "on"
    await h.tick(20, 5)
    assert h.on == {"a": "off", "b": "off", "c": "off"}


@pytest.mark.parametrize("how", ["refuses", "away"])
@pytest.mark.parametrize("kind", ["thermostat", "only on the sun", "switch only on the sun", "heat pump"])
async def test_every_device_gets_back_what_it_had_also_later(hass, freezer, kind, how) -> None:
    """Whatever steers it: refused or not there when control goes off, it is given back once it can be."""
    if kind == "heat pump":
        h, sets, what = Pump(hass, freezer), [("select", "select_option")], "state"
    elif kind == "switch only on the sun":
        h, sets, what = House(hass, freezer, SWITCH), [("homeassistant", "turn_off")], "on"
    else:
        h = House(hass, freezer, {**HEATER, "surplus_only": kind != "thermostat"}, mode="heat", temp=17.5)
        sets, what = [("climate", "set_temperature")], "temp"
    entity, found = h.conf["control_entity"], getattr(h, what)
    rt = await h.start()
    await (h.tick(3) if kind == "heat pump" else h.sun(2500))
    steered = getattr(h, what)
    assert steered != found
    works = {key: hass.services.async_services_for_domain(key[0])[key[1]].job.target for key in sets}
    show = h.show

    async def no_use(call) -> None:
        if how == "refuses":  # (Home Assistant passes over an entity that is not there)
            raise HomeAssistantError("busy")

    def gone() -> None:
        show()
        hass.states.async_set(entity, "unavailable")

    for domain, service in sets:
        hass.services.async_register(domain, service, no_use)
    if how == "away":
        h.show = gone
        h.show()
    await rt.async_set_active(False)
    assert getattr(h, what) == steered
    h.show = show
    h.show()
    for (domain, service), act in works.items():
        hass.services.async_register(domain, service, act)
    await h.tick(30, 5)
    assert getattr(h, what) == found


async def test_a_heater_that_was_on_at_the_start_goes_off_as_well(hass, freezer) -> None:
    """Home Assistant came back after a power cut: no command was needed, yet HomeEMS is its thermostat."""
    h = Plugs(hass, freezer, _heater("heater"), heater="on")
    rt = await h.start()
    assert h.calls == []
    await rt.async_set_active(False)
    assert h.on["heater"] == "off"


@pytest.mark.parametrize("how", ["control", "device", "removed", "entry removed"])
async def test_a_pump_homeems_switched_on_goes_off(hass, freezer, how) -> None:
    h = Plugs(hass, freezer, _pump("ours"), _pump("theirs"), theirs="on")
    rt = await h.start()
    assert h.on == {"ours": "on", "theirs": "on"} and h.calls == [("ours", "turn_on")]
    if how == "control":
        await rt.async_set_active(False)
    elif how == "device":
        for sid in rt.loads:
            await rt.async_update_load(sid, enabled=False)
    elif how == "removed":
        for sid in list(rt.loads):
            hass.config_entries.async_remove_subentry(h.entry, sid)
    else:
        await hass.config_entries.async_remove(h.entry.entry_id)
    await hass.async_block_till_done()
    assert h.on == {"ours": "off", "theirs": "on"}


async def test_a_pump_stays_on_while_home_assistant_restarts(hass, freezer) -> None:
    h = Plugs(hass, freezer, _heater("heater"), _pump("pump"))
    rt = await h.start()
    await rt._async_on_ha_stop(None)
    assert h.on == {"heater": "off", "pump": "on"}


# ------------------------------------------------------------- a reload
async def test_a_reload_does_not_switch_a_compressor_off_and_on(hass, freezer) -> None:
    h = Plugs(hass, freezer, _heater("heat_pump"), _pump("pump"))
    old = await h.start()
    h.calls.clear()
    assert await hass.config_entries.async_reload(h.entry.entry_id)
    await hass.async_block_till_done()
    await h.tick(10)
    assert h.rt is not old and h.calls == []
    await h.rt.async_set_active(False)  # still known as switched on by HomeEMS
    assert h.on == {"heat_pump": "off", "pump": "off"}


async def test_the_minimum_off_time_holds_over_a_restart(hass, freezer) -> None:
    h = Plugs(hass, freezer, _heater("heat_pump", min_off_min=10))
    rt = await h.start()
    await rt._async_on_ha_stop(None)
    assert h.on["heat_pump"] == "off"
    assert await hass.config_entries.async_reload(h.entry.entry_id)
    await hass.async_block_till_done()
    await h.tick(100, 5)
    assert h.on["heat_pump"] == "off" and h.load("heat_pump").reason == "min_off_time"
    await h.tick(30, 5)
    assert h.on["heat_pump"] == "on"


@pytest.mark.parametrize("how", ["removed", "other entity", "only on the sun", "entry removed", "failed start"])
async def test_a_heater_not_steered_again_after_a_reload_goes_off(hass, freezer, how) -> None:
    h = Plugs(hass, freezer, _heater("heater"), other="off")
    h.temp["other"] = 17.0
    await h.start()
    sub = h.entry.subentries[h.load("heater").subentry_id]
    if how == "removed":
        hass.config_entries.async_remove_subentry(h.entry, sub.subentry_id)
    elif how == "other entity":
        hass.config_entries.async_update_subentry(h.entry, sub, data={**sub.data, "control_entity": "switch.other"})
    elif how == "only on the sun":
        hass.config_entries.async_update_subentry(h.entry, sub, data={**sub.data, "surplus_only": True})
    elif how == "entry removed":
        await hass.config_entries.async_remove(h.entry.entry_id)
    else:
        with patch("custom_components.homeems.runtime.HomeEMSRuntime.async_start", side_effect=RuntimeError("no")):
            await hass.config_entries.async_reload(h.entry.entry_id)
        assert h.entry.state is not ConfigEntryState.LOADED
    await hass.async_block_till_done()
    assert h.on["heater"] == "off"


async def test_what_was_found_is_not_given_to_another_thermostat(hass, freezer) -> None:
    h = House(hass, freezer, HEATER)
    rt = await h.start()
    await h.sun(2500)
    sid = h.load.subentry_id
    saved = rt._data()["loads"][sid]
    assert saved["held"]["temp"] == 5.0
    h.load.held = None
    h.load.adapter.conf["control_entity"] = "climate.other"
    rt._restore_load(h.load, saved)
    assert h.load.held is None and h.load.restored
    h.load.adapter.conf["control_entity"] = "climate.room"
    rt._restore_load(h.load, {k: v for k, v in saved.items() if k != "entity"})  # saved by an older version
    assert h.load.held is not None


# ------------------------------------------------------------- only on solar surplus
async def test_a_refused_command_does_not_lose_how_it_was_found(hass, freezer) -> None:
    h = House(hass, freezer, HEATER, mode="heat", temp=17.5)
    rt = await h.start()
    await h.sun(2500)
    assert h.temp == 22.0

    async def refuse(call) -> None:
        raise HomeAssistantError("busy")

    hass.services.async_register("climate", "set_temperature", refuse)
    await rt.async_set_active(False)
    assert h.temp == 22.0
    h.answer()
    await h.tick(15, 5)
    assert h.temp == 17.5 and h.load.held is None


# ------------------------------------------------------------- the grid meter out
async def _no_meter(h: House, n: int, s: float) -> None:
    """The house goes on, its grid meter does not."""
    for _ in range(n):
        h.freezer.tick(timedelta(seconds=s))
        h.show()
        h.hass.states.async_set("sensor.grid_power", "unavailable")
        async_fire_time_changed(h.hass)
        await h.hass.async_block_till_done()


async def test_a_device_that_was_on_already_stays_on_without_the_grid_meter(hass, freezer) -> None:
    h = House(hass, freezer, SWITCH, on="on")
    await h.start()
    await h.tick(3)
    await _no_meter(h, 20, 5)
    assert h.on == "on" and h.calls == []
    await h.sun(2500)
    assert h.load.held["on"]
    await _no_meter(h, 20, 5)
    assert h.on == "on" and h.calls == []


async def test_warm_enough_is_no_reason_to_switch_off_what_was_on(hass, freezer) -> None:
    h = House(hass, freezer, {**HEATER, "flex_control": "switch", "control_entity": "switch.load", "min_on_min": 0,
                              "temperature_entity": "sensor.room"}, on="on")
    hass.states.async_set("sensor.room", "18", {"unit_of_measurement": "°C"})
    await h.start()
    await h.sun(3000)
    assert h.load.held["on"]
    hass.states.async_set("sensor.room", "22.8", {"unit_of_measurement": "°C"})
    await h.tick(3)
    await _no_meter(h, 1, 1)
    assert h.on == "on" and h.calls == []


@pytest.mark.parametrize("only", [True, False])
async def test_the_sun_is_not_taken_for_granted_without_the_grid_meter(hass, freezer, only) -> None:
    h = House(hass, freezer, {**SWITCH, "surplus_only": only, "use_solar_surplus": True, "daily_hours": 0 if only else 1})
    await h.start()
    if not only:
        async def no_plan() -> None:
            pass

        h.rt.async_plan = no_plan
        h.load.levels = []
    await h.sun(2500)
    assert h.on == "on" and h.load.level == "surplus"
    await _no_meter(h, 3, 5)
    assert h.on == "on"  # a hiccup
    await _no_meter(h, 10, 5)
    assert h.on == "off" and h.load.held is None
    h.calls.clear()
    await h.sun(0)
    assert h.calls == []


async def test_a_thermostat_on_the_sun_goes_back_without_the_grid_meter(hass, freezer) -> None:
    h = House(hass, freezer, HEATER)
    await h.start()
    await h.sun(2500)
    assert (h.mode, h.temp) == ("heat", 22.0)
    await _no_meter(h, 40, 5)
    assert (h.mode, h.temp) == ("off", 5.0) and h.load.held is None


async def test_the_maximum_counts_during_the_minimum_on_time_without_the_grid_meter(hass, freezer) -> None:
    """Taken on the sun, the meter out, and its minimum on time not over yet: too warm is too warm."""
    h = House(hass, freezer, {**HEATER, "flex_control": "switch", "control_entity": "switch.load", "min_on_min": 60,
                              "temperature_entity": "sensor.room"})
    hass.states.async_set("sensor.room", "18", {"unit_of_measurement": "°C"})
    await h.start()
    await h.sun(2500)
    await _no_meter(h, 20, 5)
    assert h.on == "on" and h.load.reason == "min_on_time"
    hass.states.async_set("sensor.room", "23.5", {"unit_of_measurement": "°C"})
    await _no_meter(h, 2, 5)
    assert h.on == "off"
    await _no_meter(h, 30, 5)
    assert h.on == "off" and h.load.held is None


async def test_more_heat_for_the_sun_ends_without_the_grid_meter(hass, freezer) -> None:
    """A heater without a surplus temperature of its own gets the boost on the sun."""
    h = Plugs(hass, freezer, _heater("heater", use_solar_surplus=True, boost_offset=3.0, min_on_min=0, min_off_min=0,
                                   surplus_delay_s=30))
    rt = await h.start()

    async def no_plan() -> None:
        pass

    rt.async_plan = no_plan
    h.load("heater").levels = []
    h.grid, h.temp["heater"] = "-3000", 21.0
    await h.tick(20, 5)
    assert h.load("heater").level == "boost" and h.on["heater"] == "on"
    h.grid = "unavailable"
    await h.tick(3, 5)
    assert h.on["heater"] == "on"  # a hiccup
    await h.tick(10, 5)
    assert h.on["heater"] == "off"


@pytest.mark.parametrize("refuses", [False, True])
async def test_a_thermostat_with_more_heat_for_the_sun_goes_back_to_normal_without_the_grid_meter(hass, freezer, refuses) -> None:
    """One that is not only for the sun: its setpoint does not stay high until the meter is back."""
    h = House(hass, freezer, {**HEATER, "surplus_only": False, "use_solar_surplus": True, "comfort_temperature": 20.0,
                              "surplus_temperature": 24.0, "max_temperature": 25.0, "setpoint_interval_min": 1})
    await h.start()

    async def no_plan() -> None:
        pass

    h.rt.async_plan = no_plan
    h.load.levels = []
    for _ in range(3):  # a new setpoint at most once a minute
        await h.sun(2500)
    assert h.load.level == "surplus" and h.temp == 24.0
    await _no_meter(h, 3, 5)
    assert h.temp == 24.0  # a hiccup
    if refuses:
        with patch.object(type(h.load.adapter), "async_set_temperature", side_effect=RuntimeError("no")):
            await _no_meter(h, 30, 5)
        assert h.temp == 24.0
    await _no_meter(h, 30, 5)
    assert h.temp == 20.0 and h.load.level == "normal"


async def test_an_hour_planned_on_the_sun_ends_without_the_grid_meter(hass, freezer) -> None:
    """The plan expects the sun, the meter that would show it is out."""
    h = Plugs(hass, freezer, _pump("pump", use_solar_surplus=True, daily_hours=8, min_on_min=0, min_off_min=0,
                                 surplus_delay_s=30))
    rt = await h.start()

    async def no_plan() -> None:
        pass

    rt.async_plan = no_plan
    load = h.load("pump")
    t = dt_util.utcnow().timestamp()
    load.levels = [(t, t + 7200, "surplus")]
    h.grid = "-3000"
    await h.tick(20, 5)
    assert load.level == "surplus" and h.on["pump"] == "on"
    h.grid = "unavailable"
    await h.tick(20, 5)
    assert h.on["pump"] == "off"


async def test_hours_the_plan_wants_go_on_without_the_grid_meter(hass, freezer) -> None:
    """On for the sun, and meanwhile the plan wants it on anyway."""
    h = Plugs(hass, freezer, _pump("pump", use_solar_surplus=True, daily_hours=8, min_on_min=0, min_off_min=0,
                                 surplus_delay_s=30))
    rt = await h.start()

    async def no_plan() -> None:
        pass

    rt.async_plan = no_plan
    load = h.load("pump")
    load.levels = []
    h.grid = "-3000"
    await h.tick(20, 5)
    assert load.level == "surplus" and h.on["pump"] == "on"
    t = dt_util.utcnow().timestamp()
    load.levels = [(t, t + 300, "on")]
    h.grid = "unavailable"
    await h.tick(30, 5)
    assert h.on["pump"] == "on"
    await h.tick(40, 5)
    assert h.on["pump"] == "off"


async def test_a_start_that_timed_out_but_came_through_goes_back(hass, freezer) -> None:
    """On the sun: the command failed halfway and the device carried it out all the same."""
    h = House(hass, freezer, SWITCH)
    await h.start()

    async def half(call) -> None:
        h.on = "on"
        raise TimeoutError

    hass.services.async_register("homeassistant", "turn_on", half)
    await h.sun(2500)
    assert h.on == "on" and h.load.held is not None
    await h.sun(0, n=40)
    assert h.on == "off" and h.load.held is None


# ------------------------------------------------------------- a hybrid heat pump
async def test_a_heat_pump_removed_gets_its_own_source_back(hass, freezer) -> None:
    h = Pump(hass, freezer)
    await h.start()
    assert h.state == "Pump"
    hass.config_entries.async_remove_subentry(h.entry, h.pump.subentry_id)
    await hass.async_block_till_done()
    assert h.state == "Auto" and not h.rt.hybrids


async def test_another_source_entity_starts_afresh(hass, freezer) -> None:
    h = Pump(hass, freezer)
    await h.start()
    hass.states.async_set("select.other", "Eco", {"options": ["Eco", "Pump", "Boiler"]})
    calls = []

    async def act(call) -> None:
        calls.append((call.data["entity_id"], call.data["option"]))
        if call.data["entity_id"] == "select.source":
            h.state = call.data["option"]
            h.show()
        else:
            hass.states.async_set(call.data["entity_id"], call.data["option"], {"options": ["Eco", "Pump", "Boiler"]})

    hass.services.async_register("select", "select_option", act)
    sub = h.entry.subentries[h.pump.subentry_id]
    hass.config_entries.async_update_subentry(h.entry, sub, data={**sub.data, "control_entity": "select.other"})
    await hass.async_block_till_done()
    await h.tick(3)
    assert calls == [("select.source", "Auto"), ("select.other", "Pump")] and h.pump.by_hand is None
    await h.rt.async_set_active(False)
    assert calls[-1] == ("select.other", "Eco")


async def test_a_source_kept_for_another_entity_is_not_used(hass, freezer) -> None:
    h = Pump(hass, freezer)
    await h.start()
    kept = h.pump.to_dict()
    h.pump.load({**kept, "entity": "select.other"})
    assert (h.pump.found, h.pump.set, h.pump.by_hand, h.pump.set_t) == (None, None, None, 0.0) and h.pump.enabled
    h.pump.load({k: v for k, v in kept.items() if k != "entity"})  # saved by an older version
    assert h.pump.found == "Auto"


# ------------------------------------------------------------- one of several batteries
async def _two(hass, freezer) -> tuple[Home, object]:
    home = Home(hass, freezer, house=3400, sensor__bat2_soc=("80", {"unit_of_measurement": "%"}))
    rt = await home.make([_sub("battery", "Battery", BATTERY), _sub("battery", "Second", BATTERY2)])
    await home.on()
    rt.set_battery_mode("zero_grid")
    await home.tick(90)
    assert home.values["number.bat2_setpoint"] < -1000
    return home, rt


async def test_a_battery_let_go_of_that_refuses_is_stopped_later(hass, freezer) -> None:
    home, rt = await _two(hass, freezer)
    good, refused = home.services["number"][1], []

    async def busy(call) -> None:
        if "bat2" in str(call.data["entity_id"]) and len(refused) < 2:
            refused.append(1)
            raise HomeAssistantError("busy")
        await good(call)

    hass.services.async_register("number", "set_value", busy)
    await rt.async_use_battery(rt.fleet.members[1].subentry_id, False)
    assert home.values["number.bat2_setpoint"] < -1000 and "Second" in rt.battery.last_message
    await home.tick(60)
    assert len(refused) == 2 and home.values["number.bat2_setpoint"] == 0
    home.values["number.bat2_setpoint"] = -500.0  # used by something else now
    await home.tick(30)
    await rt.async_set_active(False)
    assert home.values["number.bat2_setpoint"] == -500


async def test_a_battery_let_go_of_is_stopped_with_the_others(hass, freezer) -> None:
    """It refused its stop, and control is switched off before it was told again."""
    home, rt = await _two(hass, freezer)

    async def refuse(call) -> None:
        raise HomeAssistantError("busy")

    hass.services.async_register("number", "set_value", refuse)
    await rt.async_use_battery(rt.fleet.members[1].subentry_id, False)
    home.answer()
    await rt.async_set_active(False)
    assert home.values["number.bat_setpoint"] == home.values["number.bat2_setpoint"] == 0


async def test_a_stop_still_to_come_is_not_forgotten(hass, freezer) -> None:
    """The battery refused its stop. The user switches it off again; control off tells it did not stop, and again repeats it."""
    home, rt = await _two(hass, freezer)
    good = home.services["number"][1]

    async def refuse(call) -> None:
        if "bat2" in str(call.data["entity_id"]):
            raise HomeAssistantError("busy")
        await good(call)

    hass.services.async_register("number", "set_value", refuse)
    second = rt.fleet.members[1]
    for _ in range(2):
        await rt.async_use_battery(second.subentry_id, False)
        assert second.stop_t is not None and "Second" in rt.battery.last_message
    rt.battery.last_message = None
    await rt.async_set_active(False)
    assert home.values["number.bat_setpoint"] == 0 and home.values["number.bat2_setpoint"] < -1000
    assert "Second" in rt.battery.last_message
    home.answer()
    await rt.async_set_active(False)
    assert home.values["number.bat2_setpoint"] == 0
    home.values["number.bat2_setpoint"] = -500.0  # used by something else now
    await rt.async_set_active(False)
    assert home.values["number.bat2_setpoint"] == -500


async def test_a_battery_let_go_of_is_stopped_without_the_grid_meter(hass, freezer) -> None:
    home, rt = await _two(hass, freezer)

    async def refuse(call) -> None:
        raise HomeAssistantError("busy")

    hass.services.async_register("number", "set_value", refuse)
    await rt.async_use_battery(rt.fleet.members[1].subentry_id, False)

    async def no_meter(n: int) -> None:
        for _ in range(n):
            freezer.tick(timedelta(seconds=1))
            home.show()
            hass.states.async_set("sensor.grid_power", "unavailable")
            async_fire_time_changed(hass)
            await hass.async_block_till_done()

    good = home.services["number"][1]

    async def first_only(call) -> None:
        if "bat2" in str(call.data["entity_id"]):
            raise HomeAssistantError("busy")
        await good(call)

    hass.services.async_register("number", "set_value", first_only)
    await no_meter(40)
    assert home.values["number.bat_setpoint"] == 0 and home.values["number.bat2_setpoint"] < -1000
    home.answer()
    await no_meter(10)
    assert home.values["number.bat2_setpoint"] == 0


async def test_no_power_follows_the_stop_of_a_slow_battery(hass, freezer) -> None:
    home, rt = await _two(hass, freezer)
    for m in rt.fleet.members:
        m.adapter.conf["write_min_interval_s"] = 0.0
    good, gate, asked = home.services["number"][1], asyncio.Event(), []

    async def slow(call) -> None:
        if "bat2" in str(call.data["entity_id"]):
            asked.append(call.data["value"])
            await gate.wait()
        await good(call)

    hass.services.async_register("number", "set_value", slow)
    task = asyncio.ensure_future(rt.async_use_battery(rt.fleet.members[1].subentry_id, False))
    for i in range(4):
        home.house = 3400 - 700 * (i % 2)
        freezer.tick(timedelta(seconds=1.3))
        home.show()
        async_fire_time_changed(hass)
        for _ in range(80):
            await asyncio.sleep(0)
    gate.set()
    await task
    await home.tick(10)
    assert asked[-1] == 0 and home.values["number.bat2_setpoint"] == 0


# ------------------------------------------------------------- the control switch
async def test_a_failing_step_does_not_keep_the_rest_from_being_let_go(hass, freezer) -> None:
    h = Plugs(hass, freezer, _heater("heater"))
    rt = await h.start()

    async def broken() -> None:
        raise ValueError("no")

    with patch.object(rt, "_stop_battery", broken), patch.object(rt, "_schedule_save") as saved:
        await rt.async_set_active(False)
    assert h.on["heater"] == "off" and saved.called


@pytest.mark.parametrize("why", ["target", "limit", "neither"])
async def test_a_car_that_gave_power_is_not_charged_past_its_limit(hass, freezer, why) -> None:
    """While it gives power the reason says so, and no longer that the car has what it needs."""
    home, rt, ch = await _v2g(hass, freezer)
    if why == "target":
        rt.set_charger_value(ch.subentry_id, "target_soc", 60)
    elif why == "limit":
        ch.conf["ev_hard_limit"] = 70
    await home.tick(3)
    assert ch.reason == "discharging" and home.values["number.v2g"] > 0
    await rt.async_set_active(False)
    assert home.values["number.v2g"] == 0
    assert home.values["number.charger_current"] == (6 if why == "neither" else 0)


async def test_no_phases_are_switched_after_control_went_off(hass, freezer) -> None:
    home = Home(hass, freezer, house=-2200, binary_sensor__plug="on")
    home.phases = 3
    rt = await home.make([_sub("ev_charger", "Driveway", PHASES)], {**OPTIONS, "phases": 3})
    ch = next(iter(rt.chargers.values()))
    ch.mode = "solar"
    await home.on()
    for _ in range(300):
        await home.tick()
        if ch.phase_switch.target is not None:
            break
    assert ch.phase_switch.target == 1 and not home.phase_writes
    await rt.async_set_active(False)
    await home.tick(120)
    assert not home.phase_writes and ch.phase_switch.target is None and ch.phase_switch.fault is None


async def test_unplugged_during_a_phase_switch_forgets_it(hass, freezer) -> None:
    home = Home(hass, freezer, house=-2200, binary_sensor__plug="on")
    home.phases = 3
    rt = await home.make([_sub("ev_charger", "Driveway", PHASES)], {**OPTIONS, "phases": 3})
    ch = next(iter(rt.chargers.values()))
    await home.on()
    await home.tick(5)
    ch.phase_switch.begin(dt_util.utcnow().timestamp(), 1)
    ch.paused = True
    await home.tick(2)
    assert ch.phase_switch.target is None and not home.phase_writes


async def test_switching_control_off_again_writes_nothing(hass, freezer) -> None:
    """In shadow mode another controller has the battery."""
    home = Home(hass, freezer)
    await home.make([_sub("battery", "Battery", BATTERY)])
    off = {"entity_id": _entity(hass, "control_active")}
    home.values["number.bat_setpoint"] = -800.0
    await home.tick(5)
    await hass.services.async_call("switch", "turn_off", off, blocking=True)
    assert home.writes == []


async def test_switching_control_off_again_repeats_a_stop_that_was_refused(hass, freezer) -> None:
    home = Home(hass, freezer, house=1500)
    rt = await home.make([_sub("battery", "Battery", BATTERY)])
    await home.on()
    rt.set_battery_mode("zero_grid")
    await home.tick(60)
    assert home.values["number.bat_setpoint"] < -1000

    async def refuse(call) -> None:
        raise HomeAssistantError("busy")

    hass.services.async_register("number", "set_value", refuse)
    await rt.async_set_active(False)
    home.answer()
    assert home.values["number.bat_setpoint"] < -1000
    await rt.async_set_active(False)
    assert home.values["number.bat_setpoint"] == 0


@pytest.mark.parametrize("meter", [True, False])
async def test_a_stop_refused_when_control_went_off_is_sent_again_once(hass, freezer, meter) -> None:
    """Two batteries, one refuses its 0 W: asked again until it does it; the other may be used by something else."""
    home, rt = await _two(hass, freezer)
    good, busy = home.services["number"][1], [1]

    async def refuse(call) -> None:
        if busy and "bat2" in str(call.data["entity_id"]):
            raise HomeAssistantError("busy")
        await good(call)

    hass.services.async_register("number", "set_value", refuse)
    await rt.async_set_active(False)
    assert home.values["number.bat_setpoint"] == 0 and home.values["number.bat2_setpoint"] < -1000
    home.values["number.bat_setpoint"] = -700.0
    if not meter:
        show = home.show

        def no_grid() -> None:
            show()
            hass.states.async_set("sensor.grid_power", "unavailable")

        home.show = no_grid
    await home.tick(70)
    assert home.values["number.bat2_setpoint"] < -1000
    busy.clear()
    await home.tick(130)
    assert home.values["number.bat2_setpoint"] == 0 and home.values["number.bat_setpoint"] == -700
    assert rt.battery.last_message == "stopped"
    home.values["number.bat2_setpoint"] = -500.0  # used by something else now
    await home.tick(200, 5)
    assert home.values["number.bat2_setpoint"] == -500


@pytest.mark.parametrize("then", ["nothing", "paused", "on again"])
async def test_a_charger_that_refused_when_control_went_off_is_asked_again(hass, freezer, then) -> None:
    home = Home(hass, freezer, house=500, binary_sensor__plug="on", sensor__car_soc=("70", {"unit_of_measurement": "%"}))
    rt = await home.make([_sub("ev_charger", "Driveway", {k: v for k, v in V2G.items() if not k.startswith("v2x")})])
    ch = next(iter(rt.chargers.values()))
    ch.mode = "solar"
    await home.on()
    await home.tick(60)
    assert home.values["number.charger_current"] == 0

    async def refuse(call) -> None:
        raise HomeAssistantError("busy")

    hass.services.async_register("number", "set_value", refuse)
    await rt.async_set_active(False)
    home.answer()
    assert home.values["number.charger_current"] == 0
    if then == "paused":
        ch.paused = True
    elif then == "on again":
        await rt.async_set_active(True)
    await home.tick(70)
    assert home.values["number.charger_current"] == (6 if then == "nothing" else 0)
    home.values["number.charger_current"] = 10
    if then == "nothing":
        await home.tick(200, 5)
        assert home.values["number.charger_current"] == 10


async def test_a_car_that_goes_on_giving_when_control_went_off_is_stopped(hass, freezer) -> None:
    home, rt, ch = await _v2g(hass, freezer)
    assert home.values["number.v2g"] > 0
    good = home.services["number"][1]

    async def refuse(call) -> None:
        if "v2g" in str(call.data["entity_id"]):
            raise HomeAssistantError("busy")
        await good(call)

    hass.services.async_register("number", "set_value", refuse)
    await rt.async_set_active(False)
    assert home.values["number.v2g"] > 0
    home.answer()
    await home.tick(70)
    assert home.values["number.v2g"] == 0 and home.values["number.charger_current"] == 6


# ------------------------------------------------------------- one entity for two devices
async def test_an_inverter_in_a_conflict_is_not_limited(hass, freezer) -> None:
    home = Home(hass, freezer, house=-3500, sensor__sun=("4000", {"unit_of_measurement": "W"}))
    rt = await home.make([_sub("battery", "Battery", BATTERY), ConfigSubentryData(
        subentry_type="solar", title="Panels", unique_id=None,
        data={"solar_power_entity": "sensor.sun", "pv_limit_entity": "number.bat_setpoint", "pv_peak_w": 5000})])
    assert rt.battery is None and len(rt.conflicts) == 2
    home.values["number.bat_setpoint"] = 1500.0
    await home.on()

    class Negative:
        forecast_from = None

        def prices(self, now, netting=True):
            return 0.2, -0.2

        def known_end(self, now):
            return now

        def blocks(self, start, end):
            return []

    async def no_plan() -> None:
        pass

    rt.tariff, rt.async_plan = Negative(), no_plan
    await home.tick(120)
    assert home.writes == []
