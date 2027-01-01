"""Too much on the connection: the devices HomeEMS set going make room, after the chargers and the battery."""

from __future__ import annotations

from datetime import timedelta
import time

import pytest
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homeems.const import DOMAIN
from test_init import BATTERY, CHARGER, OPTIONS, _prices
from test_slow_devices import _step

V = 230.0
W = {"unit_of_measurement": "W", "device_class": "power"}


def heater(name: str, watts: int = 2000, **conf) -> tuple[str, str, dict]:
    return "appliance", name, {
        "kind": "switched", "name": name, "control_entity": f"switch.{name}", "power_entity": f"sensor.{name}_w",
        "rated_power_w": watts, "daily_hours": 0, "use_solar_surplus": False, "min_on_min": 60, "min_off_min": 1, **conf}


ROOM = ("appliance", "room", {
    "kind": "heating", "name": "room", "flex_control": "thermostat", "control_entity": "climate.room", "power_entity": "sensor.room_w",
    "comfort_temperature": 20.0, "min_temperature": 15.0, "max_temperature": 24.0, "rated_power_w": 2000,
    "use_solar_surplus": False, "setpoint_interval_min": 1})


class House:
    """Meters once a second; devices that follow at once, a car in three seconds, a battery in one."""

    def __init__(self, hass: HomeAssistant, freezer, subs, phases: int = 1, meters: bool = True, on_phase: dict | None = None) -> None:
        self.hass, self.freezer, self.subs, self.phases, self.meters = hass, freezer, subs, phases, meters
        self.names = [t for k, t, _d in subs if k == "appliance"]
        self.watts = {t: d["rated_power_w"] for k, t, d in subs if k == "appliance"}
        self.on = dict.fromkeys(self.names, False)
        self.on_phase = on_phase or {}
        self.house, self.spare = 1500.0, 0.0
        self.setpoint, self.warm = 17.0, 18.0
        self.amps, self.asked, self.bat = 0.0, [0.0] * 3, 0.0
        self.soc = 50.0
        self.refuse: set[str] = set()
        self.deaf: set[str] = set()
        self.calls: list[tuple[int, str, str | float]] = []
        self.log: list[list[float]] = []
        self.tells = True  # the thermostat tells whether it heats
        self.every = 1  # seconds between two readings of the grid meter
        self.runs_on, self.heated = 0, 0  # a heat pump runs on for so many seconds after its setpoint went down

    def runs(self, name: str) -> bool:
        if name != "room":
            return self.on[name]
        if self.setpoint > self.warm:
            self.heated = len(self.log)
            return True
        return self.heated > 0 and len(self.log) - self.heated < self.runs_on

    def show(self) -> None:
        st = self.hass.states.async_set
        amps = [0.0] * self.phases
        amps[0] += (self.house - self.spare + self.bat) / V + self.asked[0]
        for n in self.names:
            w = self.watts[n] if self.runs(n) else 0.0
            amps[self.on_phase.get(n, 0)] += w / V
            st(f"sensor.{n}_w", str(w), W)
            if n != "room":
                st(f"switch.{n}", "on" if self.on[n] else "off")
        if "room" in self.names:
            st("climate.room", "heat", {"temperature": self.setpoint, "current_temperature": self.warm, "hvac_modes": ["off", "heat"],
                                        "min_temp": 5, "max_temp": 30,
                                        **({"hvac_action": "heating" if self.runs("room") else "idle"} if self.tells else {})})
        self.log.append(amps)
        for p, a in enumerate(amps) if len(self.log) % self.every == 0 else ():
            st("sensor.grid_power", str(sum(amps) * V), W, force_update=True)
            st(f"sensor.l{p + 1}", str(a), {"unit_of_measurement": "A", "device_class": "current"}, force_update=True)
        st("sensor.prices", "0.35", {"unit_of_measurement": "EUR/kWh", "prices": _prices(dt_util.now())})
        st("sensor.bat_soc", str(self.soc), {"unit_of_measurement": "%"}, force_update=True)
        st("sensor.bat_power", str(self.bat), W, force_update=True)
        st("number.bat_setpoint", str(self.bat), {"min": -2000, "max": 2000})
        st("number.charger_current", str(self.amps), {"min": 0, "max": 16})
        st("sensor.charger_power", str(self.asked[0] * V), W, force_update=True)
        st("sensor.charger_energy", "1000", {"unit_of_measurement": "kWh"})

    async def _act(self, call) -> None:
        entity = call.data["entity_id"]
        name = entity.split(".")[1]
        value = call.data.get("temperature", call.data.get("value", call.service))
        if entity.startswith("number."):
            if name == "bat_setpoint":
                self.bat = float(value)
            else:
                self.amps = float(value)
            return
        self.calls.append((len(self.log), name, value))
        if name in self.refuse:
            raise HomeAssistantError("no")
        if name in self.deaf:
            return
        if name == "room":
            self.setpoint = value
        else:
            self.on[name] = value == "turn_on"

    async def start(self, **options):
        opts = {**OPTIONS, "control_interval_s": 3600, "phases": self.phases, **options}
        if self.phases > 1 and self.meters:
            opts["phase_current_entities"] = [f"sensor.l{p + 1}" for p in range(self.phases)]
        entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=opts, subentries_data=[
            ConfigSubentryData(subentry_type=k, title=t, data=d, unique_id=None) for k, t, d in self.subs])
        entry.add_to_hass(self.hass)
        self.freezer.move_to("2026-12-07 09:30:00+00:00")
        self.show()
        assert await self.hass.config_entries.async_setup(entry.entry_id)
        await self.hass.async_block_till_done()
        for domain, service in (("homeassistant", "turn_on"), ("homeassistant", "turn_off"), ("climate", "set_temperature"),
                                ("number", "set_value")):
            self.hass.services.async_register(domain, service, self._act)
        self.rt = entry.runtime_data
        self.rt.active = True

        async def none() -> None:
            return None

        self.rt.async_plan = lambda *a, **k: none()  # what the devices should do is set by the test
        return self.rt

    def load(self, name: str):
        return next(x for x in self.rt.loads.values() if x.name == name)

    def plan(self, name: str, level: str, hours: float = 24) -> None:
        self.load(name).levels = [(time.time() - 1, time.time() + hours * 3600, level)]

    async def run(self, seconds: int) -> None:
        for _ in range(seconds):
            self.freezer.tick(timedelta(seconds=1))
            self.asked = [*self.asked[1:], self.amps]
            self.show()
            await _step(self.rt, self.freezer)

    def longest_over(self, start: int, limit: float = 25.0) -> int:
        worst = n = 0
        for amps in self.log[start:]:
            n = n + 1 if max(amps) > limit else 0
            worst = max(worst, n)
        return worst


async def test_a_device_makes_room_and_comes_back_when_there_is_room_for_a_while(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, [heater("boiler")])
    await h.start()
    h.plan("boiler", "on")
    await h.run(60)
    assert h.on["boiler"]
    start, h.house = len(h.log), 5300.0  # hob and oven
    await h.run(60)
    assert not h.on["boiler"] and h.load("boiler").reason == "no_room"  # long before its minimum on time
    assert h.longest_over(start) <= 20
    for _ in range(4):  # a hob goes on and off: the boiler does not follow it
        h.house = 1500.0
        await h.run(120)
        h.house = 5300.0
        await h.run(30)
    assert [c[2] for c in h.calls] == ["turn_on", "turn_off"]
    h.house = 1500.0
    await h.run(290)
    assert not h.on["boiler"]
    await h.run(30)
    assert h.on["boiler"]


async def test_a_short_peak_switches_nothing_off(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, [heater("boiler")])
    await h.start()
    h.plan("boiler", "on")
    await h.run(30)
    h.house = 6000.0
    await h.run(7)
    h.house = 1500.0
    await h.run(30)
    assert h.on["boiler"] and len(h.calls) == 1


async def test_a_device_switched_on_by_hand_is_left_alone(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, [heater("mine"), heater("ours", 1000)])
    h.on["mine"] = True
    await h.start()
    h.plan("mine", "on")
    h.plan("ours", "on")
    await h.run(30)
    assert h.on["ours"]
    h.house = 5000.0
    await h.run(120)
    assert h.on["mine"] and not h.on["ours"] and "mine" not in {c[1] for c in h.calls}


async def test_switched_on_again_by_hand_it_stays_on(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, [heater("boiler")])
    await h.start()
    h.plan("boiler", "on")
    await h.run(30)
    h.house = 5300.0
    await h.run(40)
    assert not h.on["boiler"]
    h.on["boiler"] = True
    n = len(h.calls)
    await h.run(150)
    assert h.on["boiler"] and len(h.calls) == n


async def test_the_largest_first_and_the_next_only_when_it_is_needed(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, [heater("small", 500), heater("large", 1500), heater("middle", 1000)])
    await h.start()
    for name in h.names:
        h.plan(name, "on")
        await h.run(35)  # each shows before the next one
    assert all(h.on.values())
    h.house = 4100.0
    await h.run(60)
    assert h.on == {"small": True, "large": False, "middle": True}
    h.house = 5000.0
    await h.run(60)
    assert h.on == {"small": True, "large": False, "middle": False}


@pytest.mark.parametrize("how", ["refuses", "lost"])
async def test_a_device_that_does_not_do_it_does_not_hold_up_the_next(hass: HomeAssistant, freezer, how: str) -> None:
    h = House(hass, freezer, [heater("bad", 1500), heater("good", 1000)])
    await h.start()
    for name in h.names:
        h.plan(name, "on")
        await h.run(35)
    (h.refuse if how == "refuses" else h.deaf).add("bad")
    h.house = 4500.0
    await h.run(50)
    assert h.on == {"bad": True, "good": False}
    h.house = 6000.0
    h.refuse, h.deaf = set(), set()
    await h.run(90)
    assert not h.on["bad"]  # and it is tried again


async def test_the_car_goes_first(hass: HomeAssistant, freezer) -> None:
    fast = {"start_delay_s": 0, "upscale_delay_s": 20, "current_write_interval_s": 0, "response_s": 3}
    h = House(hass, freezer, [heater("boiler", 1500), ("ev_charger", "Car", {**CHARGER, **fast})])
    rt = await h.start()
    h.plan("boiler", "on")
    h.house = 500.0
    await h.run(30)
    ch = next(iter(rt.chargers.values()))
    rt.update_charger(ch.subentry_id, mode="fast", manual_soc=20, target_soc=80)
    await h.run(150)
    assert h.on["boiler"] and h.amps >= 10
    h.house = 3500.0
    await h.run(60)
    assert h.on["boiler"] and h.amps == 0  # the car makes the room
    h.house = 4700.0
    await h.run(60)
    assert not h.on["boiler"]


async def test_the_battery_goes_first_until_it_is_empty(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, [heater("boiler", 1500), ("battery", "Battery", {**BATTERY, "grid_guard": True, "grid_guard_a": 25})])
    rt = await h.start()
    rt.battery.mode = "idle"
    h.plan("boiler", "on")
    await h.run(30)
    assert h.on["boiler"]
    h.house = 5200.0
    await h.run(120)
    assert h.on["boiler"] and h.bat < -500
    h.soc = 5.0
    await h.run(60)
    assert not h.on["boiler"]


@pytest.mark.parametrize("phases", [1, 3])
async def test_a_battery_that_charges_from_the_grid_leaves_room_to_a_device_that_waits(hass: HomeAssistant, freezer, phases) -> None:
    h = House(hass, freezer, [heater("boiler", 3000), ("battery", "Battery", BATTERY)], phases=phases)
    rt = await h.start()
    rt.battery.mode = "charge"
    await h.run(60)
    assert h.bat > 1900
    h.plan("boiler", "on")
    start = len(h.log)
    await h.run(40)
    assert h.on["boiler"] and 500 < h.bat < 1100  # what is left beside it
    h.house = 5300.0  # the hob: first the battery, then the boiler
    await h.run(60)
    assert not h.on["boiler"] and h.bat < 220  # what the hob leaves
    h.house = 1500.0
    await h.run(360)
    assert h.on["boiler"] and h.bat > 500
    assert h.longest_over(start) < 30


async def test_a_battery_does_not_wait_for_a_device_that_does_not_fit_anyway_or_is_not_wanted(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, [heater("large", 5000), heater("other", 3000), ("battery", "Battery", BATTERY)])
    rt = await h.start()
    rt.battery.mode = "charge"
    h.plan("large", "on")
    h.plan("other", "off")
    await h.run(90)
    assert h.load("large").reason == "no_room" and h.bat > 1900 and not h.on["large"] and not h.on["other"]


async def test_a_thermostat_gets_its_own_setpoint_and_later_the_higher_one_again(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, [ROOM])
    await h.start()
    h.plan("room", "boost")
    await h.run(30)
    assert h.setpoint == 21.0
    h.house = 5300.0
    await h.run(40)
    assert h.setpoint == 17.0 and h.load("room").reason == "no_room"
    await h.run(200)
    assert [c[2] for c in h.calls] == [21.0, 17.0]
    h.house = 1500.0
    await h.run(330)
    assert h.setpoint == 21.0
    await h.rt.async_set_active(False)
    assert h.setpoint == 17.0


async def test_a_device_taken_on_the_sun_goes_back_as_found(hass: HomeAssistant, freezer) -> None:
    """The sun on one phase, the overload on another: the surplus alone would keep it on."""
    h = House(hass, freezer, [heater("boiler", surplus_only=True, surplus_delay_s=10)])
    await h.start()
    h.spare, h.house = 6000.0, 500.0
    await h.run(40)
    assert h.on["boiler"] and h.load("boiler").held is not None
    h.house = 11000.0
    h.rt._surplus_state = lambda *a: True
    await h.run(40)
    assert not h.on["boiler"] and h.load("boiler").held is None
    await h.run(120)
    assert [c[2] for c in h.calls] == ["turn_on", "turn_off"]


async def test_a_hot_run_is_interrupted_not_done(hass: HomeAssistant, freezer) -> None:
    boiler = heater("boiler", kind="hot_water", flex_control="switch", temperature_entity="sensor.water", comfort_temperature=50.0,
                    min_temperature=40.0, max_temperature=70.0, legionella=True, legionella_temperature=60)
    hass.states.async_set("sensor.water", "52", {"unit_of_measurement": "°C"})
    h = House(hass, freezer, [boiler])
    rt = await h.start()
    load = h.load("boiler")
    h.plan("boiler", "normal")
    await h.run(5)
    assert rt.start_legionella(load.subentry_id)
    await h.run(30)
    assert h.on["boiler"] and load.hot_run
    h.house = 5300.0
    await h.run(40)
    assert not h.on["boiler"] and not load.hot_run
    assert load.legionella.last_t is None and load.legionella.failed_t is None


async def test_a_device_on_another_phase_does_not_wait_and_the_next_one_goes(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, [heater("elsewhere", 2000), heater("here", 1500)], phases=3, on_phase={"elsewhere": 2})
    await h.start()
    for name in h.names:
        h.plan(name, "on")
        await h.run(35)
    assert all(h.on.values())
    h.house = 5000.0
    await h.run(70)
    assert not h.on["here"] and h.load("elsewhere").shed_t is None and h.load("here").shed_t is not None
    h.house = 1500.0
    await h.run(30)
    assert h.on["elsewhere"] and not h.on["here"]  # switched off for nothing: back as soon as there is room


async def test_without_phase_meters_only_a_certain_overload_counts(hass: HomeAssistant, freezer) -> None:
    """5.9 kW may be all on one phase, or spread: too little known to switch a device off. 18 kW is too much anyway."""
    h = House(hass, freezer, [heater("boiler")], phases=3, meters=False)
    rt = await h.start()
    h.plan("boiler", "on")
    await h.run(30)
    assert h.on["boiler"]
    h.house = 5900.0
    await h.run(60)
    assert rt.phase_quality[0] == "worst_case" and h.on["boiler"]
    h.house = 16000.0
    await h.run(60)
    assert not h.on["boiler"]


async def test_not_in_control_nothing_is_switched_off(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, [heater("boiler")])
    h.on["boiler"] = True
    rt = await h.start()
    load = h.load("boiler")
    h.house = 5300.0
    for load.enabled, rt.active in ((False, True), (True, False)):
        await h.run(60)
        assert h.on["boiler"] and not h.calls


@pytest.mark.parametrize("taken", ["device", "control"])
async def test_a_device_of_ours_that_does_not_go_off_when_let_go_of_is_not_for_making_room(hass: HomeAssistant, freezer, taken) -> None:
    h = House(hass, freezer, [heater("boiler")])
    rt = await h.start()
    h.plan("boiler", "on")
    await h.run(30)
    load = h.load("boiler")
    assert h.on["boiler"] and load.ours
    h.refuse.add("boiler")
    load.enabled, rt.active = taken != "device", taken != "control"
    h.house = 5300.0
    await h.run(60)
    assert h.on["boiler"] and load.ours and not load.by_user  # still to be switched off by letting go
    assert load.shed_t is None and not load.shed_try_t


async def test_who_switched_it_on_is_still_known_after_a_restart(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, [heater("boiler")])
    h.on["boiler"] = True
    rt = await h.start()
    await h.run(2)
    load = h.load("boiler")
    for by_user in (True, False):
        load.by_user, load.ours = by_user, True  # (HomeEMS is the thermostat of a heater that was on already as well)
        saved = rt._data()["loads"][load.subentry_id]
        load.sw.on, load.sw.changed_t, load.by_user, load.ours = False, 0.0, False, None  # as it starts
        rt._restore_load(load, saved)
        load.see_switch(time.time(), True)
        assert load.by_user is by_user


async def test_a_heat_pump_that_runs_on_is_not_set_higher_again(hass: HomeAssistant, freezer) -> None:
    """It takes a minute to stop: that the phase did not go down at once does not mean it is on another one."""
    h = House(hass, freezer, [ROOM])
    h.runs_on = 90
    await h.start()
    h.plan("room", "boost")
    await h.run(30)
    assert h.setpoint == 21.0
    h.house = 5300.0
    await h.run(200)
    assert [c[2] for c in h.calls] == [21.0, 17.0]


async def test_a_setpoint_chosen_by_hand_is_not_taken_down(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, [ROOM])
    await h.start()
    h.plan("room", "boost")
    await h.run(30)
    h.setpoint = 22.5
    h.house = 5300.0
    await h.run(25)
    assert h.setpoint == 22.5 and [c[2] for c in h.calls] == [21.0]


async def test_a_thermostat_taken_on_the_sun_that_refuses_still_gets_its_setpoint_back(hass: HomeAssistant, freezer) -> None:
    kind, name, conf = ROOM
    h = House(hass, freezer, [(kind, name, {**conf, "surplus_only": True, "surplus_temperature": 22.0, "surplus_delay_s": 10})])
    await h.start()
    h.spare, h.house = 6000.0, 500.0
    await h.run(40)
    assert h.setpoint == 22.0 and h.load("room").held is not None
    h.refuse.add("room")
    h.house = 11000.0
    await h.run(30)
    assert h.setpoint == 22.0
    h.refuse.clear()
    h.house = 1500.0
    h.spare = 0.0
    await h.run(150)
    assert h.setpoint == 17.0 and h.load("room").held is None


async def test_one_reading_of_a_slow_meter_is_no_overload(hass: HomeAssistant, freezer) -> None:
    """A peak of a second that a meter of every fifteen seconds just happens to catch."""
    h = House(hass, freezer, [heater("boiler")])
    await h.start()
    h.plan("boiler", "on")
    await h.run(30)
    h.every = 15
    await h.run(14 - len(h.log) % 15)
    shown = hass.states.get("sensor.grid_power").state
    h.house = 8000.0
    await h.run(1)
    assert float(hass.states.get("sensor.grid_power").state) > float(shown) + 6000
    h.house = 1500.0
    await h.run(40)
    assert h.longest_over(0) == 1 and h.on["boiler"] and len(h.calls) == 1


async def test_with_a_slow_meter_the_next_device_waits_for_its_reading(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, [heater("large", 1500), heater("small", 1000)])
    await h.start()
    for name in h.names:
        h.plan(name, "on")
        await h.run(35)
    h.every = 30
    h.house = 4500.0
    await h.run(150)
    assert h.on == {"large": False, "small": True}


async def test_off_and_on_again_by_hand_it_is_the_users(hass: HomeAssistant, freezer) -> None:
    """HomeEMS switched it on, somebody off and later on again: from then on it is not HomeEMS's to switch off."""
    h = House(hass, freezer, [heater("boiler", min_off_min=10)])
    await h.start()
    h.plan("boiler", "on")
    await h.run(200)
    assert h.on["boiler"]
    h.on["boiler"] = False
    await h.run(60)
    h.on["boiler"] = True
    await h.run(10)
    h.house = 5300.0
    await h.run(60)
    assert h.on["boiler"] and [c[2] for c in h.calls] == ["turn_on"]


async def test_a_device_on_another_phase_is_not_switched_off_again_and_again(hass: HomeAssistant, freezer) -> None:
    h = House(hass, freezer, [heater("elsewhere", 2000)], phases=3, on_phase={"elsewhere": 2})
    await h.start()
    h.plan("elsewhere", "on")
    await h.run(35)
    for _ in range(6):  # an oven and a hob on the first phase, two minutes on and two off
        h.house = 6500.0
        await h.run(120)
        h.house = 1500.0
        await h.run(120)
    assert h.on["elsewhere"] and [c[2] for c in h.calls].count("turn_off") == 2


async def test_a_thermostat_that_does_not_tell_whether_it_heats_makes_room_too(hass: HomeAssistant, freezer) -> None:
    kind, name, conf = ROOM
    h = House(hass, freezer, [(kind, name, {k: v for k, v in conf.items() if k != "power_entity"})])
    h.tells = False
    await h.start()
    h.plan("room", "boost")
    await h.run(30)
    assert h.setpoint == 21.0 and h.load("room").adapter.is_on() is None
    h.house = 5300.0
    await h.run(200)
    assert [c[2] for c in h.calls] == [21.0, 17.0]
