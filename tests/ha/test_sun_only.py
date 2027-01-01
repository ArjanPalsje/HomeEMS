"""Devices HomeEMS takes only on solar surplus, and then puts back as it found them (sun_only.py)."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.homeems.const import DOMAIN
from test_init import OPTIONS, _entity, _prices

SWITCH = {"kind": "switched", "name": "Freezer", "control_entity": "switch.load", "rated_power_w": 1000, "daily_hours": 4,
          "power_entity": "sensor.load_power", "surplus_only": True, "surplus_delay_s": 30, "min_on_min": 0, "min_off_min": 0}
HEATER = {"kind": "heating", "name": "Bedroom", "flex_control": "thermostat", "control_entity": "climate.room",
          "comfort_temperature": 20.0, "min_temperature": 18.0, "max_temperature": 23.0, "surplus_temperature": 22.0,
          "rated_power_w": 1000, "power_entity": "sensor.load_power", "surplus_only": True, "surplus_delay_s": 30}


class House:
    """A switch and a thermostat that do what they are told, and a sun that can go."""

    top = 30

    def __init__(self, hass, freezer, conf, on="off", mode="off", temp=5.0, room=16.0):
        self.hass, self.freezer, self.conf = hass, freezer, conf
        self.on, self.mode, self.temp, self.room, self.spare = on, mode, temp, room, 0.0
        self.calls: list[tuple] = []
        self.deaf = False
        freezer.move_to("2026-12-07 09:30:00+00:00")  # 01:30 local: the cheap hours

    def running(self) -> bool:
        if self.conf["kind"] == "switched":
            return self.on == "on"
        return self.mode != "off" and self.temp > self.room

    def show(self) -> None:
        w = 1000 if self.running() else 0
        st = self.hass.states
        st.async_set("sensor.grid_power", str(500 - self.spare + w), {"unit_of_measurement": "W"})
        st.async_set("sensor.prices", "0.35", {"prices": _prices(dt_util.now())})
        st.async_set("sensor.load_power", str(w), {"unit_of_measurement": "W"})
        st.async_set("switch.load", self.on)
        st.async_set("climate.room", self.mode, {
            "temperature": self.temp, "current_temperature": self.room, "hvac_modes": ["off", "heat", "cool"],
            "hvac_action": "off" if self.mode == "off" else "heating" if self.running() else "idle",
            "min_temp": 5, "max_temp": self.top, "target_temp_step": 0.5})

    def answer(self) -> None:
        async def act(call) -> None:
            self.calls.append((call.service, call.data.get("temperature", call.data.get("hvac_mode"))))
            if self.deaf:
                return
            if call.service in ("turn_on", "turn_off"):
                self.on = "on" if call.service == "turn_on" else "off"
            elif call.service == "set_temperature":
                self.temp = call.data["temperature"]
            elif call.service == "set_hvac_mode":
                self.mode = call.data["hvac_mode"]
            self.show()

        for domain, service in (("homeassistant", "turn_on"), ("homeassistant", "turn_off"),
                                ("climate", "set_temperature"), ("climate", "set_hvac_mode")):
            self.hass.services.async_register(domain, service, act)

    async def start(self, active=True):
        self.entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
            ConfigSubentryData(subentry_type="appliance", title=self.conf["name"], data=self.conf, unique_id=None)])
        self.entry.add_to_hass(self.hass)
        self.show()
        assert await self.hass.config_entries.async_setup(self.entry.entry_id)
        await self.hass.async_block_till_done()
        self.answer()
        await self.tick(3)
        if active:
            await self.rt.async_set_active(True)
        return self.rt

    @property
    def rt(self):
        return self.entry.runtime_data

    @property
    def load(self):
        return next(iter(self.rt.loads.values()))

    async def tick(self, n=1, s=1.0) -> None:
        for _ in range(n):
            self.freezer.tick(timedelta(seconds=s))
            self.show()
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done()

    async def sun(self, w: float, n=12) -> None:
        self.spare = w
        await self.tick(n, 5)


async def test_a_switch_only_on_the_sun(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, SWITCH)
    await h.start()
    await h.tick(10, 5)
    assert h.calls == [] and h.load.level == "free"  # the cheap hours and the daily hours do nothing
    assert hass.states.get(_entity(hass, "load_status")).state == "free"
    await h.sun(2500, n=3)
    assert h.on == "off"  # the surplus must last
    await h.sun(2500)
    assert h.on == "on" and h.load.level == "surplus" and h.load.held["on"] is False
    await h.sun(0, n=3)
    assert h.on == "on"
    await h.sun(0)
    assert h.on == "off" and h.load.held is None and h.load.level == "free"
    assert [c[0] for c in h.calls] == ["turn_on", "turn_off"]


async def test_a_negative_price_is_no_sun(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, SWITCH)
    rt = await h.start()
    rt._negative_for = lambda *a: True
    await h.tick(10, 5)
    assert h.calls == []


async def test_a_switch_that_was_on_stays_on(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, SWITCH, on="on")
    await h.start()
    await h.sun(2500)
    await h.sun(0, n=20)
    assert h.on == "on" and h.calls == [] and h.load.held is None


async def test_min_off_time_before_it_goes_on_again(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, {**SWITCH, "min_off_min": 10})
    await h.start()
    h.load.sw.changed_t = 0.0
    await h.sun(2500)
    await h.sun(0)
    assert [c[0] for c in h.calls] == ["turn_on", "turn_off"]
    await h.sun(2500)
    assert h.on == "off" and h.load.held is None and h.load.reason == "min_off_time"
    await h.sun(2500, n=120)
    assert h.on == "on"


async def test_no_room_on_the_connection_is_left_alone(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, SWITCH)
    rt = await h.start()
    with patch.object(rt, "_load_fits", return_value=False):
        await h.sun(2500)
        assert h.calls == [] and h.load.held is None and h.load.reason == "no_room"
    await h.sun(2500, n=2)
    assert h.on == "on"


async def test_one_that_does_not_go_back_is_given_up(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, SWITCH)
    await h.start()
    await h.sun(2500)
    assert h.on == "on"
    h.deaf, h.spare = True, 0.0
    await h.tick(40, 30)
    assert [c[0] for c in h.calls] == ["turn_on", *["turn_off"] * 5] and h.load.held is None


async def test_min_on_time_before_it_goes_back(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, {**SWITCH, "min_on_min": 10})
    await h.start()
    await h.sun(2500)
    await h.sun(0, n=20)
    assert h.on == "on" and h.load.reason == "min_on_time"
    await h.tick(100, 6)
    assert h.on == "off" and h.load.held is None


async def test_a_thermostat_that_was_off(hass: HomeAssistant, freezer) -> None:
    """Switched on with the surplus setpoint; back to off and its own 5 °C, although the minimum set is 18."""
    h = House(hass, freezer, HEATER)
    await h.start()
    await h.tick(10, 5)
    assert h.calls == []
    await h.sun(2500)
    assert (h.mode, h.temp) == ("heat", 22.0)
    assert h.load.held["temp"] == 5.0 and h.load.held["mode"] == "off"
    await h.sun(0)
    assert (h.mode, h.temp) == ("off", 5.0) and h.load.held is None


async def test_a_thermostat_that_was_on(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, HEATER, mode="heat", temp=17.5)
    await h.start()
    await h.sun(2500)
    assert (h.mode, h.temp) == ("heat", 22.0)
    await h.sun(0)
    assert (h.mode, h.temp) == ("heat", 17.5)
    assert [c[0] for c in h.calls] == ["set_temperature", "set_temperature"]


async def test_never_less_than_it_was(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, HEATER, mode="heat", temp=24.0)
    await h.start()
    await h.sun(2500)
    await h.sun(0)
    assert h.calls == [] and h.temp == 24.0


async def test_warm_enough_or_in_another_mode(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, HEATER, room=22.5)
    await h.start()
    await h.sun(2500)
    assert h.calls == []
    h.room, h.mode = 16.0, "cool"
    await h.sun(2500)
    assert h.calls == [] and h.load.reason == "other_mode"


async def test_a_setpoint_changed_by_hand_stays(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, HEATER, mode="heat", temp=17.0)
    await h.start()
    await h.sun(2500, n=40)
    h.temp = 19.0
    await h.tick(5, 5)
    assert h.load.held is None and h.load.sun_skip
    await h.tick(20, 5)
    assert h.temp == 19.0  # not taken again while this surplus lasts
    await h.sun(0)
    assert h.temp == 19.0
    await h.sun(2500)
    assert h.temp == 22.0  # the next surplus
    await h.sun(0)
    assert h.temp == 19.0


async def test_switched_off_by_hand_gets_its_own_setpoint(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, HEATER)
    await h.start()
    await h.sun(2500, n=40)
    h.mode = "off"
    await h.tick(10, 5)
    assert (h.mode, h.temp) == ("off", 5.0) and h.load.held is None
    await h.tick(20, 5)
    assert h.mode == "off"


async def test_a_switch_put_off_by_hand_stays_off(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, SWITCH)
    await h.start()
    await h.sun(2500, n=40)
    h.on = "off"
    await h.tick(30, 5)
    assert h.on == "off" and [c[0] for c in h.calls] == ["turn_on"]


@pytest.mark.parametrize("how", ["control", "device", "unload"])
async def test_back_when_homeems_lets_go(hass: HomeAssistant, freezer, how) -> None:
    h = House(hass, freezer, HEATER)
    rt = await h.start()
    await h.sun(2500)
    assert h.mode == "heat"
    if how == "control":
        await rt.async_set_active(False)
    elif how == "device":
        await rt.async_update_load(h.load.subentry_id, enabled=False)
        await h.tick(2)
    else:
        await hass.config_entries.async_unload(h.entry.entry_id)
    assert (h.mode, h.temp) == ("off", 5.0)


async def test_kept_over_a_restart(hass: HomeAssistant, freezer) -> None:
    """Home Assistant stopped without a chance to give back: what was found is still known after the start."""
    h = House(hass, freezer, HEATER)
    rt = await h.start()
    await h.sun(2500)
    saved = rt._data()["loads"][h.load.subentry_id]["held"]
    assert saved["temp"] == 5.0 and saved["mode"] == "off"
    h.load.held = None
    h.load.held = dict(saved)
    h.load.surplus_active, h.load.surplus_since = False, None
    await h.sun(0)
    assert (h.mode, h.temp) == ("off", 5.0)


async def test_a_lost_command_is_sent_again(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, SWITCH)
    await h.start()
    await h.sun(2500)
    h.deaf = True
    await h.sun(0)
    assert h.on == "on" and h.load.held is not None
    h.deaf = False
    await h.tick(20, 5)
    assert h.on == "off" and h.load.held is None


async def test_shadow_mode_only_shows_it(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, SWITCH)
    await h.start(active=False)
    await h.sun(2500)
    assert h.calls == [] and h.load.level == "surplus"


NORMAL = {**HEATER, "surplus_only": False, "use_solar_surplus": False, "setpoint_interval_min": 1}


async def test_a_warm_room_plans_no_heating_power(hass: HomeAssistant, freezer) -> None:
    """16 °C with 6 °C to reach at most: the plan expects nothing; with 21 °C to reach it does."""
    h = House(hass, freezer, {**NORMAL, "comfort_temperature": 5.0, "min_temperature": 5.0, "surplus_temperature": 6.0}, mode="heat")
    rt = await h.start(active=False)
    assert rt._flex_inputs(dt_util.now().timestamp())[0].spec.power_w == 0
    h.load.comfort = 20.0
    assert rt._flex_inputs(dt_util.now().timestamp())[0].spec.power_w == 1000


async def test_the_own_setpoint_back_outside_the_limits(hass: HomeAssistant, freezer) -> None:
    """A thermostat HomeEMS always controls: its own 5 °C comes back, not the minimum of 18."""
    h = House(hass, freezer, NORMAL, mode="heat", temp=5.0)
    rt = await h.start()
    await h.tick(3)
    assert h.temp >= 18.0
    await rt.async_set_active(False)
    assert h.temp == 5.0
