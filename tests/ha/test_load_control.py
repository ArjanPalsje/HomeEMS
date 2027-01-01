"""Heating, hot water and switched devices: what the sun, the meter, the clock and their own thermostat make of them."""

from __future__ import annotations

from datetime import timedelta
import time

import pytest
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.homeems.const import DOMAIN
from test_init import OPTIONS, _prices


def pump(name: str, **conf) -> dict:
    return {"kind": "switched", "name": name, "control_entity": f"switch.{name}", "power_entity": f"sensor.{name}_w",
            "rated_power_w": 1000, "surplus_delay_s": 30, "min_on_min": 0, "min_off_min": 0, **conf}


def boiler(name: str, **conf) -> dict:
    return {"kind": "hot_water", "name": name, "flex_control": "switch", "control_entity": f"switch.{name}",
            "power_entity": f"sensor.{name}_w", "temperature_entity": f"sensor.{name}_t", "comfort_temperature": 50.0,
            "min_temperature": 40.0, "max_temperature": 80.0, "rated_power_w": 1000, "surplus_delay_s": 30,
            "min_on_min": 0, "min_off_min": 0, **conf}


class Home:
    """A house of 500 W with some sun, and devices that do as they are told."""

    def __init__(self, hass: HomeAssistant, freezer, *confs: dict, **options) -> None:
        self.hass, self.freezer, self.confs, self.options = hass, freezer, confs, {**OPTIONS, **options}
        self.on = {c["control_entity"]: "off" for c in confs}
        self.watts = {c["control_entity"]: c.get("rated_power_w", 1000) for c in confs}
        self.temps: dict[str, float] = {}
        self.sun, self.setpoint, self.whole, self.half = 0.0, 17.0, False, 0.5
        self.lost = 0  # so many setpoints do not reach the thermostat
        self.calls: list[tuple[str, str | float]] = []
        freezer.move_to("2026-12-07 09:30:00+00:00")  # 01:30 local: the cheap hours

    def show(self) -> None:
        st = self.hass.states.async_set
        use = {e: self.watts[e] if v == "on" else 0 for e, v in self.on.items()}
        st("sensor.grid_power", str(500 + sum(use.values()) - self.sun), {"unit_of_measurement": "W"})
        st("sensor.prices", "0.35", {"prices": _prices(dt_util.now())})
        for entity, state in self.on.items():
            name = entity.split(".")[1]
            if entity.startswith("climate."):
                st(entity, "heat", {"temperature": self.setpoint, "current_temperature": 16.0, "hvac_modes": ["off", "heat"],
                                    "hvac_action": "idle", "min_temp": 5, "max_temp": 30})
                continue
            st(entity, state)
            st(f"sensor.{name}_w", str(use[entity]), {"unit_of_measurement": "W"})
        for entity, value in self.temps.items():
            st(entity, str(value), {"unit_of_measurement": "°C"})

    async def _act(self, call) -> None:
        entity = call.data["entity_id"]
        if call.service == "set_temperature":
            self.calls.append((entity, call.data["temperature"]))
            if self.lost:
                self.lost -= 1
                return
            self.setpoint = float(int(call.data["temperature"] + self.half)) if self.whole else call.data["temperature"]
        else:
            self.calls.append((entity, call.service))
            self.on[entity] = "on" if call.service == "turn_on" else "off"
        self.show()

    async def start(self):
        entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=self.options, subentries_data=[
            ConfigSubentryData(subentry_type="appliance", title=c["name"], data=c, unique_id=None) for c in self.confs])
        entry.add_to_hass(self.hass)
        self.show()
        assert await self.hass.config_entries.async_setup(entry.entry_id)
        await self.hass.async_block_till_done()
        for domain, service in (("homeassistant", "turn_on"), ("homeassistant", "turn_off"), ("climate", "set_temperature")):
            self.hass.services.async_register(domain, service, self._act)
        self.rt = entry.runtime_data
        await self.tick(3, 1)
        return self.rt

    def load(self, name: str):
        return next(x for x in self.rt.loads.values() if x.name == name)

    def plan(self, name: str, *levels: tuple[float, str]) -> None:
        """What the plan says for a device: (seconds, level) one after the other; no other plan is made."""
        async def none() -> None:
            return None

        self.rt.async_plan = lambda *a, **k: none()
        t, out = time.time() - 1, []
        for seconds, level in levels:
            out.append((t, t + seconds, level))
            t += seconds
        self.load(name).levels = out

    async def tick(self, n: int = 1, s: float = 5.0) -> None:
        for _ in range(n):
            self.freezer.tick(timedelta(seconds=s))
            self.show()
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done()


# ------------------------------------------------------------- what a device uses now
async def test_a_device_that_draws_nothing_does_not_hold_the_sun(hass: HomeAssistant, freezer) -> None:
    """The boiler's own thermostat stopped: its meter shows 0 W, which is a measurement and not a missing one."""
    h = Home(hass, freezer, pump("a", surplus_only=True))
    rt = await h.start()
    await rt.async_set_active(True)
    h.sun = 2500.0
    await h.tick(20)
    assert h.on["switch.a"] == "on"
    h.watts["switch.a"] = 0
    await h.tick(20)
    assert h.on["switch.a"] == "on" and rt._sun_claim(time.time(), h.load("a").subentry_id, 2000.0, 0.0) == 0
    h.sun = 0.0
    await h.tick(20)
    assert h.on["switch.a"] == "off" and h.load("a").held is None


async def test_a_slow_power_meter_does_not_end_the_start(hass: HomeAssistant, freezer) -> None:
    """Just switched on and its meter still at 0 W: the export that dropped is the device itself."""
    h = Home(hass, freezer, pump("a", surplus_only=True, surplus_delay_s=5, power_entity="sensor.slow"))
    hass.states.async_set("sensor.slow", "0", {"unit_of_measurement": "W"})
    rt = await h.start()
    await rt.async_set_active(True)
    h.sun = 1700.0
    await h.tick(12)
    assert h.calls == [("switch.a", "turn_on")]


async def test_a_negative_export_price_keeps_a_device_without_a_meter_on(hass: HomeAssistant, freezer) -> None:
    h = Home(hass, freezer, pump("a", power_entity=None))
    rt = await h.start()
    rt.import_price, rt.export_price = 0.10, -0.05
    assert rt._negative_for(h.load("a"), -1300.0)
    h.on["switch.a"] = "on"
    h.show()
    assert rt._negative_for(h.load("a"), -300.0)


# ------------------------------------------------------------- the plan and the real sun
async def test_a_planned_surplus_waits_for_the_sun(hass: HomeAssistant, freezer) -> None:
    h = Home(hass, freezer, pump("a", daily_hours=0, use_solar_surplus=True))
    rt = await h.start()
    await rt.async_set_active(True)
    h.plan("a", (7200, "surplus"))
    await h.tick(20)
    assert h.calls == [] and h.load("a").level == "off"
    h.sun = 3000.0
    await h.tick(3)
    assert h.calls == []  # the sun must last
    await h.tick(10)
    assert h.calls == [("switch.a", "turn_on")] and h.load("a").level == "surplus"


@pytest.mark.parametrize("why", ["paid to use", "the inverter is held back"])
async def test_a_planned_surplus_the_meter_cannot_show(hass: HomeAssistant, freezer, why: str) -> None:
    """At a negative price it runs without sun; and an inverter that is limited hides the sun there is."""
    h = Home(hass, freezer, pump("a", daily_hours=0, use_solar_surplus=True))
    rt = await h.start()
    await rt.async_set_active(True)
    h.plan("a", (7200, "surplus"))
    if why == "paid to use":
        rt._negative_for = lambda *a: True
    else:
        rt.pv_limited = True
    await h.tick(3)
    assert h.calls == [("switch.a", "turn_on")]


async def test_the_setpoint_on_the_sun_of_a_boiler_with_hours_per_day(hass: HomeAssistant, freezer) -> None:
    h = Home(hass, freezer, boiler("b", daily_hours=3, use_solar_surplus=True, surplus_temperature=55.0, hysteresis=1.0))
    h.temps["sensor.b_t"] = 50.0
    rt = await h.start()
    await rt.async_set_active(True)
    h.plan("b", (3600, "off"), (3600, "on"))
    h.sun = 4000.0
    await h.tick(20)
    assert h.on["switch.b"] == "on" and h.load("b").target == 55.0
    h.temps["sensor.b_t"] = 57.0
    await h.tick(3)
    assert h.on["switch.b"] == "off"
    await h.tick(1, 3600)
    await h.tick(3)
    assert h.on["switch.b"] == "on" and h.load("b").level == "on"  # its planned hours go on to the upper limit


async def test_a_boiler_with_hours_per_day_and_no_thermometer_still_takes_the_sun(hass: HomeAssistant, freezer) -> None:
    h = Home(hass, freezer, boiler("b", daily_hours=3, use_solar_surplus=True, surplus_temperature=55.0, temperature_entity=None))
    rt = await h.start()
    await rt.async_set_active(True)
    h.plan("b", (3600, "off"))
    h.sun = 4000.0
    await h.tick(20)
    assert h.on["switch.b"] == "on"


async def test_hours_done_in_the_sun_go_on_without_a_stop(hass: HomeAssistant, freezer) -> None:
    h = Home(hass, freezer, pump("a", daily_hours=1, use_solar_surplus=True))
    rt = await h.start()
    h.load("a").run_today_s = 3600 - 100
    await rt.async_set_active(True)
    h.plan("a", (900, "on"), (3600, "off"))
    h.sun = 3000.0
    await h.tick(60)
    assert h.calls == [("switch.a", "turn_on")] and h.load("a").run_today_s > 3600 and h.load("a").level == "surplus"
    h.sun = 0.0
    await h.tick(20)
    assert h.on["switch.a"] == "off"


# ------------------------------------------------------------- a thermostat that rounds by itself
def _room(**conf) -> dict:
    return {"kind": "heating", "name": "room", "flex_control": "thermostat", "control_entity": "climate.room",
            "comfort_temperature": 19.5, "min_temperature": 15.0, "max_temperature": 24.0, "rated_power_w": 1000,
            "use_solar_surplus": False, "setpoint_interval_min": 1, **conf}


async def test_a_thermostat_on_whole_degrees_is_written_once_and_given_back(hass: HomeAssistant, freezer) -> None:
    h = Home(hass, freezer, _room())
    h.whole = True
    rt = await h.start()
    h.plan("room", (7200, "boost"))
    await rt.async_set_active(True)
    await h.tick(80)
    assert h.calls == [("climate.room", 20.5)] and h.setpoint == 21.0  # what it made of it is no other wish
    await rt.async_set_active(False)
    assert h.setpoint == 17.0


async def test_a_small_change_by_hand_on_such_a_thermostat_still_counts(hass: HomeAssistant, freezer) -> None:
    h = Home(hass, freezer, _room())
    h.whole = True
    rt = await h.start()
    h.plan("room", (7200, "boost"))
    await rt.async_set_active(True)
    await h.tick(40)
    h.setpoint = 20.0
    h.show()
    await rt.async_set_active(False)
    assert h.setpoint == 20.0


async def test_only_on_the_sun_such_a_thermostat_gets_its_own_value_back(hass: HomeAssistant, freezer) -> None:
    h = Home(hass, freezer, _room(surplus_only=True, surplus_temperature=21.5, surplus_delay_s=30))
    h.whole = True
    rt = await h.start()
    await rt.async_set_active(True)
    h.sun = 3000.0
    await h.tick(60)
    assert h.calls == [("climate.room", 21.5)] and h.setpoint == 22.0 and h.load("room").held is not None
    h.sun = 0.0
    await h.tick(20)
    assert h.setpoint == 17.0


async def test_a_setpoint_that_rounds_to_the_one_it_showed_is_no_change_by_hand(hass: HomeAssistant, freezer) -> None:
    """19.5 becomes the 20 it showed already (so it goes after a restart as well): tried once more, in case it was
    missed, and the value it was found with is not lost."""
    h = Home(hass, freezer, _room(comfort_temperature=20.0))
    h.whole = True
    rt = await h.start()
    h.plan("room", (7200, "normal"))
    await rt.async_set_active(True)
    await h.tick(40)
    assert h.setpoint == 20.0
    h.load("room").comfort = 19.5
    await h.tick(160)
    assert h.calls == [("climate.room", 20.0), *[("climate.room", 19.5)] * 2] and h.setpoint == 20.0
    await rt.async_set_active(False)
    assert h.setpoint == 17.0


async def test_a_setpoint_that_got_lost_is_sent_again(hass: HomeAssistant, freezer) -> None:
    """Half a degree that did not arrive looks the same as one rounded away."""
    h = Home(hass, freezer, _room(comfort_temperature=20.0))
    rt = await h.start()
    h.plan("room", (7200, "normal"))
    await rt.async_set_active(True)
    await h.tick(40)
    h.load("room").comfort, h.lost = 19.5, 1
    await h.tick(80)
    assert h.setpoint == 19.5 and len(h.calls) == 3


async def test_after_a_restart_such_a_thermostat_still_gets_its_own_value_back(hass: HomeAssistant, freezer) -> None:
    h = Home(hass, freezer, _room())
    h.whole = True
    rt = await h.start()
    h.plan("room", (7200, "boost"))
    await rt.async_set_active(True)
    await h.tick(40)
    load = h.load("room")
    load.written_target = load.over_target = load.shown_target = None  # not kept over a restart
    load.last_write_t = 0.0
    await h.tick(80)
    assert h.calls == [("climate.room", 20.5)] * 3 and load.before_target == 17.0
    await rt.async_set_active(False)
    assert h.setpoint == 17.0


async def test_only_on_the_sun_a_setpoint_that_rounds_to_the_old_one(hass: HomeAssistant, freezer) -> None:
    h = Home(hass, freezer, _room(surplus_only=True, surplus_temperature=17.5, surplus_delay_s=30))
    h.whole, h.half = True, 0.0  # this one drops the half degree
    rt = await h.start()
    await rt.async_set_active(True)
    load = h.load("room")
    h.sun = 3000.0
    await h.tick(80)
    assert load.held is not None and not load.sun_skip
    h.sun = 0.0
    await h.tick(60)
    assert h.setpoint == 17.0 and load.held is None and len(h.calls) == 1


async def test_a_device_still_off_keeps_its_place_on_the_sun(hass: HomeAssistant, freezer) -> None:
    """The few watts its meter shows while it is off are not what it is going to take."""
    h = Home(hass, freezer, pump("a", use_solar_surplus=True, power_entity="sensor.standby"))
    hass.states.async_set("sensor.standby", "3", {"unit_of_measurement": "W"})
    rt = await h.start()
    load = h.load("a")
    load.surplus_active = True
    assert rt._sun_claim(time.time(), load.subentry_id, 2000.0, 0.0) == 1000.0


async def test_a_hot_run_goes_on_without_the_grid_meter(hass: HomeAssistant, freezer) -> None:
    """The hours of the day are done, but a hot run is no part of those."""
    h = Home(hass, freezer, boiler("b", daily_hours=1, legionella=True, legionella_temperature=60))
    h.temps["sensor.b_t"] = 55.0
    rt = await h.start()
    await rt.async_set_active(True)
    h.plan("b", (7200, "off"))
    load = h.load("b")
    assert rt.start_legionella(load.subentry_id)
    await h.tick(3)
    assert h.on["switch.b"] == "on" and load.hot_run
    load.run_today_s = 4000.0
    await rt._guard_switches(time.time(), 5.0)
    assert h.on["switch.b"] == "on"
