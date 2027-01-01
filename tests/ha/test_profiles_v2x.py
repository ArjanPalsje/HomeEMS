"""Profiles, cars with their own settings, several batteries, a car that gives power back, and one or three phases:
through the whole integration, against simulated devices."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import time
from unittest.mock import patch

from homeassistant.config_entries import ConfigSubentryData
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed, async_mock_service

from custom_components.homeems.const import CONF_PROFILE_PAUSE, DOMAIN
from custom_components.homeems.websocket import plan_payload
from test_flexloads import HEATING
from test_init import BATTERY, CHARGER, OPTIONS, _entity, _set_states, _setup

W = {"unit_of_measurement": "W"}


def _sub(kind: str, title: str, data: dict) -> ConfigSubentryData:
    return ConfigSubentryData(subentry_type=kind, title=title, data=data, unique_id=None)


class Home:
    """A house with a charger and batteries that do what they are told: the meter follows from it."""

    def __init__(self, hass, freezer, house=800.0, **states) -> None:
        self.hass, self.freezer, self.house = hass, freezer, house
        self.states = states
        self.values = {"number.charger_current": 0.0, "number.v2g": 0.0, "number.bat_setpoint": 0.0, "number.bat2_setpoint": 0.0}
        self.phases = 1
        self.obeys = True
        self.phase_select = "3"
        self.writes: list[tuple[str, float]] = []
        self.phase_writes: list[str] = []

        async def number(call):
            for e in [call.data["entity_id"]] if isinstance(call.data["entity_id"], str) else call.data["entity_id"]:
                self.values[e] = float(call.data["value"])
                self.writes.append((e, float(call.data["value"])))
            self.show()

        async def select(call):
            self.phase_writes.append(call.data["option"])
            self.phase_select = call.data["option"]
            self.show()

        self.services = {"number": ("set_value", number), "select": ("select_option", select)}

    def answer(self) -> None:
        """From here on the devices do what they are told (after the setup, which registers Home Assistant's own)."""
        for domain, (name, handler) in self.services.items():
            self.hass.services.async_register(domain, name, handler)

    @property
    def car_w(self) -> float:
        if self.states.get("binary_sensor__plug") == "off":
            return 0.0
        n = int(self.phase_select) if self.phases > 1 else 1
        w = self.values["number.charger_current"] * 230 * n if self.values["number.charger_current"] >= 6 else 0.0
        return w - (self.values["number.v2g"] if self.obeys else 0.0)

    def show(self) -> None:
        bat = self.values["number.bat_setpoint"], self.values["number.bat2_setpoint"]
        _set_states(self.hass, grid_w=self.house + self.car_w + sum(bat))
        st = self.hass.states
        st.async_set("number.charger_current", str(self.values["number.charger_current"]), {"min": 0, "max": 16})
        st.async_set("number.v2g", str(self.values["number.v2g"]), {"min": 0, "max": 5000, **W})
        st.async_set("sensor.charger_power", str(self.car_w), W)
        st.async_set("number.bat_setpoint", str(bat[0]), {"min": -2000, "max": 2000})
        st.async_set("sensor.bat_power", str(bat[0]), W)
        st.async_set("number.bat2_setpoint", str(bat[1]), {"min": -2000, "max": 2000})
        st.async_set("sensor.bat2_power", str(bat[1]), W)
        st.async_set("select.phases", self.phase_select, {"options": ["1", "3"]})
        for k, v in self.states.items():
            st.async_set(k.replace("__", "."), *(v if isinstance(v, tuple) else (v,)))

    async def make(self, subs, options=OPTIONS):
        e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=options, subentries_data=subs)
        e.add_to_hass(self.hass)
        self.freezer.move_to("2026-12-07 19:59:00+00:00")  # the states are older than the setup, not newer
        self.show()
        await _setup(self.hass, e, self.freezer)
        self.answer()
        self.show()
        await self.hass.async_block_till_done()
        return e.runtime_data

    async def tick(self, n=1, s=1.0) -> None:
        for _ in range(n):
            self.freezer.tick(timedelta(seconds=s))
            self.show()
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done()

    async def on(self) -> None:
        await self.hass.services.async_call("switch", "turn_on", {"entity_id": _entity(self.hass, "control_active")}, blocking=True)


# ------------------------------------------------------------------ profiles
AWAY = {"name": "Away", "profile_kind": "away", "profile_battery_mode": "hold", "profile_reserve_soc": 60, "profile_ev_mode": "solar",
        "profile_ev_target_soc": 50, "profile_setback": 3, "profile_trigger": "person.me", "profile_trigger_states": ["not_home"]}


async def test_a_profile_lies_over_the_settings_and_leaves_them(hass, freezer) -> None:
    home = Home(hass, freezer, sensor__living_t=("20", {"unit_of_measurement": "°C"}), person__me="home")
    rt = await home.make([_sub("battery", "Battery", BATTERY), _sub("ev_charger", "Driveway", CHARGER),
                          _sub("appliance", "Heating", HEATING), _sub("profile", "Away", AWAY)])
    ch, load = next(iter(rt.chargers.values())), next(iter(rt.loads.values()))
    rt.battery.mode, ch.mode, ch.target_soc = "auto", "smart", 80
    sel = _entity(hass, "profile")
    assert hass.states.get(sel).state == "normal" and hass.states.get(sel).attributes["options"] == ["normal", "Away"]
    await rt.profiles.async_select("Away")
    assert (rt.battery.mode, ch.mode, ch.target_soc, load.setback) == ("hold", "solar", 50, 3)
    assert rt.battery.adapter.reading().min_soc == 60
    rt.set_charger_value(ch.subentry_id, "mode", "fast")  # changed meanwhile by hand: that stays
    await rt.profiles.async_select("normal")
    assert (rt.battery.mode, ch.mode, ch.target_soc, load.setback) == ("auto", "fast", 80, 0)
    assert rt.battery.adapter.reading().min_soc < 60


async def test_a_profile_by_its_entity_and_over_a_restart(hass, freezer) -> None:
    home = Home(hass, freezer, person__me="home")
    rt = await home.make([_sub("battery", "Battery", BATTERY), _sub("ev_charger", "Driveway", CHARGER), _sub("profile", "Away", AWAY)])
    rt.battery.mode = "auto"
    await home.tick(2)
    home.states["person__me"] = "not_home"
    await home.tick(3)
    assert rt.profiles.current == "Away" and rt.battery.mode == "hold"
    home.states["person__me"] = "unavailable"
    await home.tick(3)
    assert rt.profiles.current == "Away"
    assert await hass.config_entries.async_reload(rt.entry.entry_id)
    await hass.async_block_till_done()
    rt = rt.entry.runtime_data
    assert rt.profiles.current == "Away" and rt.battery.mode == "hold"
    home.states["person__me"] = "home"
    await home.tick(3)
    assert rt.profiles.current == "normal" and rt.battery.mode == "auto"


def _thermostat() -> tuple[str, dict]:
    return "heat", {"temperature": 22, "current_temperature": 19, "min_temp": 5, "max_temp": 30, "hvac_modes": ["heat", "off"]}


@pytest.fixture
def gate(hass):
    """Shut: the cloud of the thermostats does not answer."""
    event = asyncio.Event()
    event.set()
    yield event
    event.set()


async def _steered_heating(hass, freezer, gate, n: int, **away):
    """A house with ``n`` thermostats, which the profile "Away" leaves off. ``changed`` makes them changed by HomeEMS:
    given back when it leaves them."""
    rooms = [f"Room {i}" for i in range(1, n + 1)]
    home = Home(hass, freezer, sensor__living_t=("19", {"unit_of_measurement": "°C"}), person__me="home",
                binary_sensor__plug="on", **{f"climate__r{i}": _thermostat() for i in range(1, n + 1)})
    rt = await home.make([_sub("ev_charger", "Driveway", {**CHARGER, "connected_entity": "binary_sensor.plug"}),
                          *(_sub("appliance", name, {**HEATING, "name": name, "control_entity": f"climate.r{i}"})
                            for i, name in enumerate(rooms, 1)), _sub("profile", "Away", {"name": "Away", **away})])
    rt.profiles.profiles[next(iter(rt.profiles.profiles))][CONF_PROFILE_PAUSE] = list(rt.loads)
    asked = []

    async def slow(call):
        asked.append(call.data["entity_id"])
        await gate.wait()

    def changed() -> None:
        for load in rt.loads.values():
            load.restored, load.written_target, load.before_target = False, 22.0, 20.0

    hass.services.async_register("climate", "set_temperature", slow)
    return home, rt, asked, changed


async def _turns(n: int = 80) -> None:
    for _ in range(n):
        await asyncio.sleep(0)


async def test_a_profile_whose_thermostats_hang_does_not_hold_the_control(hass, freezer, gate) -> None:
    home, rt, asked, changed = await _steered_heating(
        hass, freezer, gate, 2, profile_trigger="person.me", profile_trigger_states=["not_home"])
    await home.on()
    next(iter(rt.chargers.values())).mode = "fast"
    await home.tick(60)
    gate.clear()
    asked.clear()
    changed()
    before = home.values["number.charger_current"]
    assert before >= 6
    home.states["person__me"], home.house = "not_home", 8000.0  # over the fuse just when the profile comes on
    for _ in range(5):  # not until all is done: the thermostats never answer
        freezer.tick(timedelta(seconds=1))
        home.show()
        async_fire_time_changed(hass)
        await _turns()
    assert asked and home.values["number.charger_current"] < before
    gate.set()
    await home.tick(3)
    assert rt.profiles.current == "Away" and not any(x.enabled for x in rt.loads.values())


async def test_another_profile_chosen_while_one_is_applied_is_the_last_word(hass, freezer, gate) -> None:
    _home, rt, asked, changed = await _steered_heating(hass, freezer, gate, 2)
    rt.active = True
    changed()
    gate.clear()
    first = asyncio.ensure_future(rt.profiles.async_select("Away"))
    await _turns()
    second = asyncio.ensure_future(rt.profiles.async_select("normal"))
    await _turns()
    assert asked == ["climate.r1"]
    gate.set()
    await asyncio.gather(first, second)
    assert rt.profiles.current == "normal" and all(x.enabled for x in rt.loads.values()) and not rt.profiles.saved


async def test_a_profile_that_could_not_be_applied_is_tried_again(hass, freezer) -> None:
    """Its entity changed once: a failure halfway must not leave half a profile until the next change."""
    home = Home(hass, freezer, person__me="home")
    rt = await home.make([_sub("battery", "Battery", BATTERY), _sub("ev_charger", "Driveway", CHARGER), _sub("profile", "Away", AWAY)])
    ch = next(iter(rt.chargers.values()))
    rt.battery.mode, ch.mode = "auto", "smart"
    await home.tick(2)
    home.states["person__me"] = "not_home"
    with patch.object(rt, "set_charger_value", side_effect=ValueError("no")):
        await home.tick(2)
    assert ch.mode == "smart"
    await home.tick(3, 30)
    assert rt.profiles.current == "Away" and ch.mode == "solar" and rt.battery.mode == "hold"
    await rt.profiles.async_select("normal")
    assert rt.battery.mode == "auto" and ch.mode == "smart"  # what was there before, not what the first try made of it


@pytest.mark.parametrize("then", ["by_hand", "back"])
async def test_a_profile_that_failed_is_not_forced(hass, freezer, then) -> None:
    """Chosen otherwise by hand, or its entity back to what it was, before the next try: half a profile does not stay."""
    home = Home(hass, freezer, person__me="home")
    rt = await home.make([_sub("battery", "Battery", BATTERY), _sub("ev_charger", "Driveway", CHARGER), _sub("profile", "Away", AWAY)])
    ch = next(iter(rt.chargers.values()))
    rt.battery.mode, ch.mode = "auto", "smart"
    await home.tick(2)
    home.states["person__me"] = "not_home"
    with patch.object(rt, "set_charger_value", side_effect=ValueError("no")):
        await home.tick(2)
    assert rt.battery.mode == "hold"
    if then == "by_hand":
        await rt.profiles.async_select("normal")
    else:
        home.states["person__me"] = "home"
    await home.tick(5, 30)
    assert rt.profiles.current == "normal" and rt.battery.mode == "auto" and ch.mode == "smart"
    home.states["person__me"] = "home"
    await home.tick(2)
    home.states["person__me"] = "not_home"  # the next time it counts again
    await home.tick(2)
    assert rt.profiles.current == "Away" and ch.mode == "solar"


async def test_a_value_that_cannot_be_put_back_does_not_hold_the_profile(hass, freezer) -> None:
    home = Home(hass, freezer)
    rt = await home.make([_sub("battery", "Battery", BATTERY), _sub("profile", "Away", AWAY)])
    rt.battery.mode = "auto"
    await rt.profiles.async_select("Away")
    rt.profiles.saved = {"boiler:x": [1, 2], **rt.profiles.saved}  # of a version that knew more
    await rt.profiles.async_select("normal")
    assert rt.profiles.current == "normal" and rt.battery.mode == "auto" and not rt.profiles.saved


async def test_another_car_while_a_profile_ends(hass, freezer, gate) -> None:
    """The profile's values are taken off that car's settings and put on another's while its thermostats answer."""
    _home, rt, _asked, _changed = await _steered_heating(hass, freezer, gate, 1, profile_ev_mode="solar")
    ch = next(iter(rt.chargers.values()))
    ch.mode = "smart"
    await rt.profiles.async_select("Away")
    assert ch.mode == "solar"
    org = rt.async_update_load

    async def update(*args, **kw):
        await org(*args, **kw)
        rt.profiles.charger_off(ch.subentry_id)
        ch.mode = "normal"  # the next car's own
        rt.profiles.charger_on(ch.subentry_id)

    with patch.object(rt, "async_update_load", update):
        await rt.profiles.async_select("normal")
    assert ch.mode == "normal" and not rt.profiles.saved


# ------------------------------------------------------------------ cars
def _car(name: str, **kw) -> ConfigSubentryData:
    return _sub("vehicle", name, {"name": name, "ev_capacity_kwh": 50, "ev_charge_efficiency": 0.9, **kw})


async def test_every_car_its_own_settings(hass, freezer) -> None:
    home = Home(hass, freezer, binary_sensor__plug="off", binary_sensor__a="off")
    rt = await home.make([_sub("ev_charger", "Driveway", {**CHARGER, "connected_entity": "binary_sensor.plug"}),
                          _car("A", vehicle_own_settings=True, vehicle_plug_entity="binary_sensor.a"),
                          _car("B", vehicle_own_settings=True)])
    ch = next(iter(rt.chargers.values()))
    ids = {v.name: k for k, v in rt.vehicles.items()}
    ch.mode, ch.target_soc = "smart", 80
    home.states["binary_sensor__plug"] = "on"
    await home.tick(2)
    sel = _entity(hass, "ev_car")
    assert hass.states.get(sel).attributes["options"] == ["auto", "A", "B"]
    rt.set_charger_car(ch.subentry_id, ids["B"])
    rt.set_charger_value(ch.subentry_id, "target_soc", 60)
    rt.set_charger_value(ch.subentry_id, "mode", "fast")
    await home.tick(1)
    assert ch.car.name == "B" and hass.states.get(sel).state == "B"
    rt.set_charger_car(ch.subentry_id, ids["A"])
    assert (ch.car.name, ch.mode, ch.target_soc) == ("A", "smart", 80)
    rt.set_charger_car(ch.subentry_id, ids["B"])
    assert (ch.mode, ch.target_soc) == ("fast", 60)
    # unplugged, and car A plugged in: found by its own plug, the choice by hand is over
    home.states["binary_sensor__plug"] = "off"
    await home.tick(40)
    home.states.update(binary_sensor__plug="on", binary_sensor__a="on")
    await home.tick(3)
    assert ch.car is not None and ch.car.name == "A" and ch.mode == "smart"


# ------------------------------------------------------------------ batteries
BATTERY2 = {**BATTERY, "name": "Second", "soc_entity": "sensor.bat2_soc", "battery_power_entity": "sensor.bat2_power",
            "setpoint_entity": "number.bat2_setpoint", "capacity_kwh": 10.0}
BATTERY2 = {k: v for k, v in BATTERY2.items() if k not in ("charge_energy_entity", "discharge_energy_entity")}


async def test_two_batteries_as_one(hass, freezer) -> None:
    home = Home(hass, freezer, house=2400, sensor__bat2_soc=("80", {"unit_of_measurement": "%"}))
    rt = await home.make([_sub("battery", "Battery", BATTERY), _sub("battery", "Second", BATTERY2)])
    assert rt.battery.adapter.reading().capacity_kwh == 15 and rt.battery.adapter.reading().soc == pytest.approx(70)
    await home.on()
    rt.set_battery_mode("zero_grid")
    await home.tick(90)
    a, b = home.values["number.bat_setpoint"], home.values["number.bat2_setpoint"]
    assert a + b == pytest.approx(-2400, abs=120) and b < a < 0
    # one left alone: the other goes on with what it can
    second = rt.fleet.members[1].subentry_id
    await rt.async_use_battery(second, False)
    await home.tick(90)
    assert home.values["number.bat2_setpoint"] == 0 and home.values["number.bat_setpoint"] == pytest.approx(-2000, abs=20)
    assert hass.states.get(_entity(hass, "battery_used", "Second")).state == "off"
    await hass.services.async_call("switch", "turn_off", {"entity_id": _entity(hass, "control_active")}, blocking=True)
    await home.tick(3)
    assert home.values["number.bat_setpoint"] == 0


async def test_a_battery_that_drops_out(hass, freezer) -> None:
    home = Home(hass, freezer, house=1500, sensor__bat2_soc=("80", {"unit_of_measurement": "%"}))
    rt = await home.make([_sub("battery", "Battery", BATTERY), _sub("battery", "Second", BATTERY2)])
    await home.on()
    rt.set_battery_mode("zero_grid")
    await home.tick(60)
    home.states["sensor__bat2_soc"] = "unavailable"
    await home.tick(260)
    assert home.values["number.bat2_setpoint"] == 0 and home.values["number.bat_setpoint"] == pytest.approx(-1500, abs=100)


@pytest.mark.parametrize("off_house", [True, False])
async def test_the_live_power_says_what_of_the_car_is_in_the_house(hass, freezer, off_house) -> None:
    """A charger that counts as house use is in both figures: the dashboard must not add them up."""
    home = Home(hass, freezer, binary_sensor__plug="on", sensor__car_soc=("40", {"unit_of_measurement": "%"}), house=900)
    rt = await home.make([_sub("ev_charger", "Driveway", {**CHARGER, "connected_entity": "binary_sensor.plug", "ev_soc_entity": "sensor.car_soc",
                                                          "charger_house_exclude": off_house})],
                         {**OPTIONS, "debug_tab": True})
    next(iter(rt.chargers.values())).mode = "fast"
    await home.on()
    await home.tick(120)
    live, car = rt.live_power(), home.car_w
    assert car > 1000 and live["ev_w"] == pytest.approx(car, abs=5)
    assert live["ev_in_house_w"] == (0 if off_house else live["ev_w"])
    assert live["house_w"] == pytest.approx(900 if off_house else 900 + car, abs=60)
    payload = plan_payload(rt)
    assert payload["chargers"][0]["in_house"] is not off_house and payload["live"]["ev_in_house_w"] == pytest.approx(live["ev_in_house_w"], abs=1)
    # the sum of the meters in the debug tab is of the same house
    node = rt.debug.payload()["nodes"]["house"]
    assert node["raw"] == pytest.approx(node["value"], abs=1)


# ------------------------------------------------------------------ the car gives power back
V2G = {**CHARGER, "connected_entity": "binary_sensor.plug", "ev_soc_entity": "sensor.car_soc", "v2x_mode": "home",
       "v2x_setpoint_entity": "number.v2g", "v2x_max_w": 5000, "v2x_min_soc": 40, "v2x_margin": 0.02,
       "default_departure": "07:00:00", "default_target_soc": 80}


async def _v2g(hass, freezer, **kw):
    home = Home(hass, freezer, binary_sensor__plug="on", sensor__car_soc=("70", {"unit_of_measurement": "%"}), house=900)
    rt = await home.make([_sub("ev_charger", "Driveway", {**V2G, **kw})])
    ch = next(iter(rt.chargers.values()))
    ch.mode = "smart"
    await home.on()
    rt.request_replan()
    await home.tick(120)
    return home, rt, ch


async def test_the_car_covers_the_house_in_dear_hours(hass, freezer) -> None:
    home, rt, ch = await _v2g(hass, freezer)
    assert ch.v2x.planned and ch.v2x.planned_saving > 0
    assert ch.v2x.giving and home.values["number.v2g"] == pytest.approx(900, abs=60) and home.values["number.charger_current"] == 0
    assert ch.reason == "discharging" and ch.v2x.kwh_today > 0 and ch.v2x.value_today > 0
    assert rt.live_power()["ev_given_w"] == pytest.approx(900, abs=60) and rt.live_power()["ev_w"] == 0
    assert float(hass.states.get(_entity(hass, "ev_given_power")).state) == pytest.approx(900, abs=60)
    # its minimum: it stops there
    home.states["sensor__car_soc"] = ("40", {"unit_of_measurement": "%"})
    await home.tick(30)
    assert home.values["number.v2g"] == 0 and not ch.v2x.giving and ch.v2x.reason == "min_soc"


@pytest.mark.parametrize("how", ["switch", "mode", "control", "meter", "unload", "unplugged"])
async def test_it_always_stops(hass, freezer, how) -> None:
    home, rt, ch = await _v2g(hass, freezer)
    assert home.values["number.v2g"] > 0
    if how == "switch":
        await hass.services.async_call("switch", "turn_off", {"entity_id": _entity(hass, "ev_v2x")}, blocking=True)
    elif how == "mode":
        ch.mode = "off"
    elif how == "control":
        await hass.services.async_call("switch", "turn_off", {"entity_id": _entity(hass, "control_active")}, blocking=True)
    elif how == "meter":
        home.states["sensor__grid_power"] = "unavailable"
    elif how == "unplugged":
        home.states["binary_sensor__plug"] = "off"
    else:
        assert await hass.config_entries.async_unload(rt.entry.entry_id)
    await home.tick(90 if how != "unload" else 1)
    assert home.values["number.v2g"] == 0


async def test_a_charger_that_does_not_give(hass, freezer) -> None:
    home = Home(hass, freezer, binary_sensor__plug="on", sensor__car_soc=("70", {"unit_of_measurement": "%"}), house=900)
    home.obeys = False
    rt = await home.make([_sub("ev_charger", "Driveway", V2G)])
    ch = next(iter(rt.chargers.values()))
    ch.mode = "smart"
    await home.on()
    rt.request_replan()
    await home.tick(240)
    assert ch.v2x.fault == "v2x_no_answer" and home.values["number.v2g"] == 0 and not ch.v2x.planned


class SlowToStop(Home):
    """The car goes on charging for a while after the charger is told to stop."""

    left = 0

    @property
    def car_w(self) -> float:
        return super().car_w + (3000.0 if self.left > 0 else 0.0)

    async def tick(self, n=1, s=1.0) -> None:
        for _ in range(n):
            self.left = 15 if self.values["number.charger_current"] >= 6 else self.left - 1
            await super().tick(1, s)


class WrongWay(Home):
    """Asked to give, it charges with that power."""

    @property
    def car_w(self) -> float:
        return self.values["number.v2g"] or super().car_w


async def _giver(hass, freezer, home: Home, subs=(), options=OPTIONS, **kw):
    home.states.update(binary_sensor__plug="on", sensor__car_soc=("70", {"unit_of_measurement": "%"}))
    rt = await home.make([_sub("ev_charger", "Driveway", {**V2G, **kw}), *subs], options)
    ch = next(iter(rt.chargers.values()))
    ch.mode = "smart"
    return rt, ch


@pytest.mark.parametrize("house", [300, -1000])
@pytest.mark.parametrize("phases", [1, 3])
async def test_selling_stays_within_the_fuse(hass, freezer, phases, house) -> None:
    """A car on one phase: also when the connection as a whole could take more, and with the sun on that phase too."""
    home = Home(hass, freezer, house=house)
    rt, ch = await _giver(hass, freezer, home, options={**OPTIONS, "phases": phases, "fuse_a": 16}, v2x_mode="grid")
    await home.on()
    most, out = rt.grid.limit_a * 230, []
    with patch("custom_components.homeems.runtime.HomeEMSRuntime.async_plan"):
        ch.v2x.planned = [(time.time() - 60, time.time() + 3600, 5000.0)]
        for _ in range(90):
            await home.tick()
            out.append(-(home.house + home.car_w))
    assert ch.v2x.giving and most < 4000 and most - 500 < max(out) <= most + 1


async def test_what_the_car_sells_is_not_for_the_battery_or_another_car(hass, freezer) -> None:
    other = {**CHARGER, "name": "Garage", "current_entity": "number.charger2_current", "charger_power_entity": "sensor.charger2_power",
             "start_delay_s": 5}
    other.pop("charger_energy_entity", None)
    home = Home(hass, freezer, house=300, number__charger2_current=("0", {"min": 0, "max": 16}), sensor__charger2_power=("0", W))
    rt, ch = await _giver(hass, freezer, home, [_sub("ev_charger", "Garage", other), _sub("battery", "Battery", BATTERY)], v2x_mode="grid")
    second = list(rt.chargers.values())[1]
    second.mode = "solar"
    rt.conf["surplus_order"] = [second.subentry_id, "battery", ch.subentry_id]
    await home.on()
    rt.set_battery_mode("zero_grid")
    ch.v2x.enabled = False
    await home.tick(60)
    ch.v2x.enabled = True
    with patch("custom_components.homeems.runtime.HomeEMSRuntime.async_plan"):
        ch.plan_power, ch.v2x.planned = [], [(time.time() - 60, time.time() + 3600, 3000.0)]
        await home.tick(90)
    assert ch.v2x.giving and home.house + home.car_w + home.values["number.bat_setpoint"] < -1000
    assert home.values["number.bat_setpoint"] <= 50 and second.current_a == 0
    assert rt._sun_avail[second.subentry_id] < 500


async def test_giving_waits_until_the_charging_has_stopped(hass, freezer) -> None:
    home = SlowToStop(hass, freezer, house=900)
    rt, ch = await _giver(hass, freezer, home)
    home.values["number.charger_current"] = 13.0
    await home.on()
    rt.request_replan()
    seen = False
    for _ in range(90):
        charging = home.left > 1
        await home.tick()
        seen = seen or (charging and home.values["number.charger_current"] == 0)
        assert not (charging and home.values["number.v2g"] > 0)
    assert seen and home.values["number.v2g"] > 0


async def test_giving_starts_again_only_a_minute_after_a_stop(hass, freezer) -> None:
    home, _rt, ch = await _v2g(hass, freezer)
    assert ch.v2x.giving
    planned = ch.v2x.planned
    ch.v2x.enabled = False
    await home.tick(5)
    assert home.values["number.v2g"] == 0
    ch.v2x.enabled, ch.v2x.planned = True, planned
    with patch("custom_components.homeems.runtime.HomeEMSRuntime.async_plan"):
        await home.tick(50)
        assert ch.v2x.want_w > 0 and home.values["number.v2g"] == 0
        await home.tick(15)
    assert home.values["number.v2g"] > 0


async def test_a_charger_that_goes_the_wrong_way_is_stopped(hass, freezer) -> None:
    """It charges when it is asked to give: stopped and left alone. Its own charging is no use of the house, so it is
    not asked for more and more meanwhile."""
    home = WrongWay(hass, freezer, house=900)
    rt, ch = await _giver(hass, freezer, home)
    await home.on()
    rt.request_replan()
    await home.tick(120)
    asked = [v for e, v in home.writes if e == "number.v2g" and v > 0]
    assert asked and max(asked) <= 950
    assert ch.v2x.fault == "v2x_charges" and home.values["number.v2g"] == 0 and not ch.v2x.giving


async def test_no_giving_at_an_unknown_price(hass, freezer) -> None:
    """The prices known have run out: the forecast is for planning only."""
    home, rt, ch = await _v2g(hass, freezer)
    assert ch.v2x.giving
    with patch("custom_components.homeems.runtime.HomeEMSRuntime.async_plan"):
        rt.tariff.forecast_from = time.time()
        await home.tick(20)
        assert rt.import_price is None and ch.v2x.reason == "price_unknown"
        assert home.values["number.v2g"] == 0 and not ch.v2x.giving


async def test_power_nobody_asked_for_is_stopped(hass, freezer) -> None:
    """As after a restart of Home Assistant, or a stop the charger did not take."""
    home = Home(hass, freezer, house=900)
    _rt, ch = await _giver(hass, freezer, home)
    ch.v2x.enabled = False
    await home.on()
    home.values["number.v2g"] = 2000.0
    await home.tick(5)
    assert home.values["number.v2g"] == 0


async def test_no_giving_without_it_set_up(hass, freezer) -> None:
    home, rt, ch = await _v2g(hass, freezer, v2x_mode="off")
    assert ch.v2x is None and not any(e == "number.v2g" for e, _ in home.writes)


# ------------------------------------------------------------------ one phase or three
PHASES = {**CHARGER, "charger_phases": 3, "connected_entity": "binary_sensor.plug", "phase_switch_entity": "select.phases",
          "phase_option_one": "1", "phase_option_many": "3", "phase_interval_min": 5, "start_delay_s": 5, "stop_delay_s": 60}


async def test_phases_follow_the_sun(hass, freezer) -> None:
    home = Home(hass, freezer, house=-2200, binary_sensor__plug="on")
    home.phases = 3
    rt = await home.make([_sub("ev_charger", "Driveway", PHASES)], {**OPTIONS, "phases": 3})
    ch = next(iter(rt.chargers.values()))
    ch.mode = "solar"
    await home.on()
    await home.tick(300)
    assert home.phase_writes == ["1"] and ch.phases == 1
    assert 6 <= home.values["number.charger_current"] <= 10
    # full power: all phases, and not switched with the current on
    ch.mode = "fast"
    seen = []
    for _ in range(420):
        n = len(home.phase_writes)
        await home.tick(1)
        if len(home.phase_writes) > n:
            seen.append(home.values["number.charger_current"])
    assert home.phase_writes == ["1", "3"] and seen == [0.0] and ch.phases == 3
    assert home.values["number.charger_current"] >= 6


async def test_phases_left_alone_when_switched_off(hass, freezer) -> None:
    home = Home(hass, freezer, house=-2200, binary_sensor__plug="on")
    home.phases = 3
    rt = await home.make([_sub("ev_charger", "Driveway", PHASES)], {**OPTIONS, "phases": 3})
    ch = next(iter(rt.chargers.values()))
    ch.mode = "solar"
    await hass.services.async_call("switch", "turn_off", {"entity_id": _entity(hass, "ev_phase_auto")}, blocking=True)
    await home.on()
    await home.tick(300)
    assert not home.phase_writes and ch.phases == 3


# ------------------------------------------------------------------ OCPP: a pause is 0 A
async def test_pause_by_current(hass, freezer) -> None:
    home = Home(hass, freezer, binary_sensor__plug="on", switch__chg="off")
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    offs = async_mock_service(hass, "homeassistant", "turn_off")
    rt = await home.make([_sub("ev_charger", "Driveway", {**CHARGER, "connected_entity": "binary_sensor.plug",
                                                          "enable_entity": "switch.chg", "pause_by_current": True})])
    ch = next(iter(rt.chargers.values()))
    ch.mode = "fast"
    await home.on()
    await home.tick(60)
    # the switch goes on showing off (a session that has not begun): sent again, but not every second
    assert home.values["number.charger_current"] >= 6 and 1 <= len(ons) <= 4
    home.states["switch__chg"] = "on"
    ch.paused = True
    await home.tick(20)
    assert home.values["number.charger_current"] == 0 and not offs


async def test_payload_and_notifications_survive(hass, freezer) -> None:
    """The dashboard's data with everything set up."""
    from custom_components.homeems.websocket import plan_payload  # noqa: PLC0415

    home = Home(hass, freezer, binary_sensor__plug="on", person__me="home", sensor__bat2_soc=("80", {"unit_of_measurement": "%"}),
                sensor__car_soc=("70", {"unit_of_measurement": "%"}))
    rt = await home.make([_sub("battery", "Battery", BATTERY), _sub("battery", "Second", BATTERY2),
                          _sub("ev_charger", "Driveway", {**V2G, **PHASES}), _car("A"), _sub("profile", "Away", AWAY)],
                         {**OPTIONS, "phases": 3})
    out = plan_payload(rt)
    c = out["chargers"][0]
    assert out["profiles"]["list"][0]["name"] == "Away" and len(out["battery"]["members"]) == 2
    assert c["v2x"]["enabled"] and c["phase_switch"] == {"auto": True, "many": 3, "switching": False, "fault": None}
