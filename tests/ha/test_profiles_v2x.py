"""Profiles, cars with their own settings, several batteries, a car that gives power back, and one or three phases:
through the whole integration, against simulated devices."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.config_entries import ConfigSubentryData
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed, async_mock_service

from custom_components.homeems.const import DOMAIN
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
