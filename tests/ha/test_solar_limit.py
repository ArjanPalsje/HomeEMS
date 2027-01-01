"""The solar inverter's limit at a price below zero together with what can still use the sun: in a simulated house with
panels, an inverter that takes a power limit (or is switched), a car, a boiler and a battery."""

from __future__ import annotations

from datetime import timedelta
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant, ServiceCall, State
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homeems.const import DOMAIN
from custom_components.homeems.core.measurement import SignalBuffer
from custom_components.homeems.core.response_test import ResponseTest
from custom_components.homeems.parts.solar_limit import LimitEntity, SolarLimitPart
from test_init import BATTERY, CHARGER, OPTIONS, _prices, _setup
from test_slow_devices import _step

V = 230.0
W = {"unit_of_measurement": "W", "device_class": "power"}
BOILER = {"name": "Boiler", "kind": "hot_water", "flex_control": "switch", "control_entity": "switch.boiler",
          "comfort_temperature": 50, "min_temperature": 40, "max_temperature": 65, "temperature_entity": "sensor.boiler",
          "rated_power_w": 2000, "power_entity": "sensor.boiler_power", "use_solar_surplus": True, "surplus_only": True,
          "min_on_min": 0, "min_off_min": 0}


class SunnyHouse:
    """1 × 25 A, 500 W in use, 4500 W of sun; the car follows after 3 s and needs 12 s to begin."""

    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
        self.hass, self.freezer = hass, freezer
        self.load, self.sun, self.limit, self.pv = 500.0, 4500.0, 5000.0, 0.0
        self.plugged, self.amps, self.asked, self.wakes, self.car_w = True, 0.0, [0.0] * 3, 0, 0.0
        self.boiler_on, self.soc, self.bat, self.bat_set = False, 100.0, 0.0, 0.0
        self.grid: list[float] = []
        self.limits: list[float] = []
        self.rt = None
        for domain, service in (("number", "set_value"), ("homeassistant", "turn_on"), ("homeassistant", "turn_off"),
                                ("switch", "turn_on"), ("switch", "turn_off")):
            hass.services.async_register(domain, service, self._write)

    async def _write(self, call: ServiceCall) -> None:
        entities = call.data["entity_id"]
        for entity in [entities] if isinstance(entities, str) else entities:
            if entity == "number.pv":
                self.limit = float(call.data["value"])
                self.limits.append(self.limit)
            elif entity == "number.charger_current":
                self.amps = float(call.data["value"])
            elif entity == "number.bat_setpoint":
                self.bat_set = float(call.data["value"])
            elif entity == "switch.boiler":
                self.boiler_on = call.service == "turn_on"

    def show(self) -> None:
        self.asked = [*self.asked[1:], self.amps if self.plugged else 0.0]
        self.wakes = self.wakes + 1 if self.asked[0] >= 6 else 0
        self.car_w = self.asked[0] * V if self.wakes > 12 else 0.0
        self.pv = min(self.sun, self.limit)
        self.bat = 0.0 if self.bat_set > 0 and self.soc >= 100 else self.bat_set
        boiler_w = 2000.0 if self.boiler_on else 0.0
        self.grid.append(self.load + self.car_w + boiler_w + self.bat - self.pv)
        st = self.hass.states.async_set
        st("sensor.grid_power", str(self.grid[-1]), W)
        st("sensor.solar", str(self.pv), W)
        st("number.pv", str(self.limit), {"min": 0, "max": 5000, "step": 10, "unit_of_measurement": "W"})
        st("sensor.prices", "0.35", {"unit_of_measurement": "EUR/kWh", "prices": _prices(dt_util.now())})
        st("sensor.charger_power", str(self.car_w), {"unit_of_measurement": "W"})
        st("number.charger_current", str(self.amps), {"min": 0, "max": 16})
        st("binary_sensor.car", "on" if self.plugged else "off")
        st("switch.boiler", "on" if self.boiler_on else "off")
        st("sensor.boiler", "45", {"unit_of_measurement": "°C", "device_class": "temperature"})
        st("sensor.boiler_power", str(boiler_w), W)
        st("sensor.bat_soc", str(self.soc), {"unit_of_measurement": "%"})
        st("sensor.bat_power", str(self.bat), {"unit_of_measurement": "W"})
        st("number.bat_setpoint", str(self.bat_set), {"min": -2000, "max": 2000})

    async def run(self, seconds: int) -> None:
        for _ in range(seconds):
            self.freezer.tick(timedelta(seconds=1))
            self.show()
            await _step(self.rt, self.freezer)


async def _sunny(hass: HomeAssistant, freezer: FrozenDateTimeFactory, *subs: str, export: float = -0.10, **options) -> SunnyHouse:
    h = SunnyHouse(hass, freezer)
    data = {"battery": ("battery", "Battery", BATTERY), "boiler": ("appliance", "Boiler", BOILER),
            "car": ("ev_charger", "Driveway", {**CHARGER, "connected_entity": "binary_sensor.car"})}
    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={
        **OPTIONS, "control_interval_s": 3600, "export_mode": "fixed", "export_fixed_price": export, "solar_power_entity": "sensor.solar",
        "pv_limit_entity": "number.pv", "pv_peak_w": 5000, **options}, subentries_data=[
        ConfigSubentryData(subentry_type=data[s][0], title=data[s][1], data=data[s][2], unique_id=None) for s in subs])
    entry.add_to_hass(hass)
    h.show()
    await _setup(hass, entry, freezer)
    h.__init__(hass, freezer)  # the services again: the platforms of HomeEMS registered the real ones
    h.rt = entry.runtime_data
    h.rt.active = True
    for ch in h.rt.chargers.values():
        h.rt.update_charger(ch.subentry_id, mode="solar", manual_soc=40, target_soc=80)
    return h


async def test_a_car_plugged_in_while_the_panels_are_held_back_gets_the_sun(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _sunny(hass, freezer, "battery", "car")
    h.plugged = False
    await h.run(120)
    assert h.pv < 700 and abs(h.grid[-1]) < 150  # nothing can use it: only what the house takes
    h.plugged = True
    await h.run(300)
    assert h.car_w >= 3400 and h.pv > 3800
    assert abs(sum(h.grid[-20:]) / 20) < 350


async def test_a_car_goes_on_with_the_sun_after_a_cloud(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _sunny(hass, freezer, "car")
    await h.run(240)
    assert h.car_w >= 3400
    h.sun = 300.0
    await h.run(400)
    assert h.car_w == 0
    h.sun = 4500.0
    await h.run(360)
    assert h.car_w >= 3400 and h.pv > 3800


async def test_a_boiler_on_the_surplus_alone_starts_at_a_negative_export_price(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _sunny(hass, freezer, "boiler")
    await h.run(260)
    assert h.boiler_on and h.pv == pytest.approx(2500, abs=100) and abs(h.grid[-1]) < 60


async def test_a_car_climbs_back_after_a_short_load(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _sunny(hass, freezer, "car")
    await h.run(260)
    was = h.car_w
    assert was >= 3400
    h.load = 2500.0  # an oven
    await h.run(150)
    assert h.car_w < 2400
    h.load = 500.0
    await h.run(360)
    assert h.car_w >= was - 1


async def test_what_cannot_start_does_not_keep_the_panels_free(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """800 W to spare is too little for the car: tried for a moment, then held back again, and not tried all the time."""
    h = await _sunny(hass, freezer, "car")
    h.sun = 1300.0
    await h.run(1500)
    assert h.car_w == 0
    assert sum(g < -100 for g in h.grid) <= 330 and max(h.grid[-900:]) < 60 and min(h.grid[-900:]) > -150


async def test_a_negative_import_price_leaves_nobody_waiting(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _sunny(hass, freezer, "boiler")
    with patch.object(type(h.rt.tariff), "prices", lambda *_a, **_k: (-0.05, -0.10)):
        await h.run(20)
    assert h.limit == 0  # the panels off, whatever could use the sun


@pytest.mark.parametrize("entity", ["number.pv", "switch.pv"])
@pytest.mark.parametrize("mode", ["charge", "zero_grid"])
async def test_the_inverter_is_not_switched_all_the_time_while_the_battery_takes_the_sun(
        hass: HomeAssistant, freezer: FrozenDateTimeFactory, mode: str, entity: str) -> None:
    """Taking is paid for and delivering pays too: producing only pays when there is something left to sell."""
    h = await _sunny(hass, freezer, "battery", pv_limit_entity=entity)
    h.soc, h.sun = 50.0, 2400.0
    h.rt.battery.mode = mode
    slot = type("S", (), {"solar_w": 2400.0, "load_w": 500.0, "fixed_load_w": 0.0})()
    plan = type("P", (), {"slot_at": lambda *_a: slot, "battery": None, "valid": True, "ev": {}, "slots": []})()
    h.rt.plan, h.rt._solar_raw = plan, type("F", (), {"available": True})()
    lim, states = h.rt.limiter, []
    use = 500.0
    for t in range(0, 7200, 10):
        on = not states or states[-1] == "free"
        h.pv = h.sun if on else 0.0
        bat_w = 2000.0 if mode == "charge" else max(0.0, min(2000.0, h.pv - use))
        h.rt.import_price, h.rt.export_price, h.rt.active = -0.02, 0.08, True
        hass.states.async_set(entity, "on" if entity[0] == "s" else "5000", {"min": 0, "max": 5000, "unit_of_measurement": "W"})
        hass.states.async_set("sensor.solar", str(h.pv), W)
        with patch.object(h.rt, "_release_solar"), patch("custom_components.homeems.parts.solar_limit.call_service"):
            await h.rt._control_solar(1e6 + t, use + bat_w - h.pv, bat_w)
        assert h.rt.limiter is lim
        states.append(lim.state)
    assert sum(a != b for a, b in zip(states, states[1:])) <= 1, [s for s in states[::30]]


async def test_the_reaction_test_stays_below_a_limit_that_was_set(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _sunny(hass, freezer, export=0.10)
    h.limit = 3000.0  # by the user, or the grid operator
    buf = SignalBuffer()
    with patch.object(h.rt, "response_meter", lambda _d: buf):
        await h.run(1)
        h.rt.response_tests["solar"] = ResponseTest.begin(
            time.time(), "solar", -1.0, [("limit", 1250.0), ("release", -1.0)], min_change=300.0)
        for _ in range(60):
            buf.add(time.time(), h.pv)
            await h.run(1)
    assert h.limits and h.limits[0] == 1250 and max(h.limits) <= 3000 and h.limit == 3000
    assert h.rt.response_tests["solar"].state == "done"


async def test_a_full_car_is_shown_the_sun_once_not_each_time_it_is_offered_current(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    h = await _sunny(hass, freezer, "car")
    show = h.show

    def full() -> None:
        h.wakes = -5  # it never begins
        show()

    h.show = full
    await h.run(1500)
    assert max(h.amps, *h.asked) == 0 and h.car_w == 0
    assert sum(g < -100 for g in h.grid) <= 330 and min(h.grid[-1000:]) > -150


async def test_a_battery_that_does_not_measure_its_power_does_not_keep_the_panels_free(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """It takes all it can: what is left is delivered, and that costs money."""
    h = await _sunny(hass, freezer, "battery")
    h.soc = 50.0
    show = type(hass.states).async_set
    with patch.object(type(hass.states), "async_set",
                      lambda s, e, *a, **k: None if e == "sensor.bat_power" else show(s, e, *a, **k)):
        hass.states.async_remove("sensor.bat_power")
        await h.run(300)
    assert h.bat > 1900 and h.pv < 2700 and h.grid[-1] > -100


# ------------------------------------------------------------- its parts apart
def _inverter(state: str = "5000", entity: str = "number.pv", **attrs) -> LimitEntity:
    return LimitEntity(entity, State(entity, state, attrs))


@pytest.mark.parametrize(("attrs", "limit_w", "outer", "value"), [
    ({"max": 5000, "step": 10}, 1234.0, None, 1230),                                   # W, on its step
    ({"unit_of_measurement": "kW", "max": 5, "step": 0.1}, 1234.0, None, 1.2),
    ({"unit_of_measurement": "%", "max": 100, "step": 1}, 1000.0, None, 25),            # of a peak of 4000 W
    ({"unit_of_measurement": "%", "min": 10, "max": 100}, 0.0, None, 10),              # no lower than it can
    ({"max": 3000}, 3900.0, None, 3000),
    ({"max": 5000}, 2000.0, 1500.0, 1500),                                             # the limit somebody else set
    ({"min": 500, "max": 5000}, 0.0, 300.0, 300),                                      # also below its minimum
])
def test_a_limit_in_the_unit_of_the_inverter(attrs: dict, limit_w: float, outer: float | None, value: float) -> None:
    assert _inverter(**attrs).value_for(limit_w, 4000.0, outer) == pytest.approx(value)


def test_what_the_inverter_shows() -> None:
    near = _inverter("1995", step=10)
    assert near.shows(2000.0) and not near.shows(2010.0)
    assert not _inverter("1995").shows(2000.0) and not _inverter("?").shows(0.0) and _inverter("?").value() is None
    assert not _inverter("0", step="odd").shows(0.0)  # an odd step: sent once more, rather than taken for done
    assert _inverter("on", "switch.pv").is_switch and not _inverter(entity="input_number.pv").is_switch


def _part(**kw) -> SolarLimitPart:
    part = SolarLimitPart()
    for key, value in {"active": True, "battery": None, "plan": None, "_solar_raw": None, "conf": {}, "pv_peak_w": 0.0,
                       "pv_restore": None, **kw}.items():
        setattr(part, key, value)
    return part


def _battery(soc: float, decision=None, mode: str = "auto"):
    reading = SimpleNamespace(soc=soc, max_soc=100.0, max_charge_w=2000.0)
    return SimpleNamespace(mode=mode, decision=decision, adapter=SimpleNamespace(reading=lambda: reading))


def test_what_the_battery_takes_of_the_sun() -> None:
    assert _part()._battery_takes(500.0, 1000.0, False) == (False, 0.0)
    assert _part(battery=_battery(50, mode="off"))._battery_takes(500.0, 1000.0, False) == (False, 0.0)
    part = _part(battery=_battery(50))
    assert part._battery_takes(500.0, None, False) == (True, 2000.0)
    assert part._battery_takes(1900.0, None, False) == (False, 2000.0)  # it takes all it can already
    # on a switch: what it takes now says nothing about the time the panels are off
    assert part._battery_takes(1900.0, 1000.0, True)[0] and not part._battery_takes(0.0, 3000.0, True)[0]
    assert _part(battery=_battery(99.5))._battery_takes(300.0, None, False) == (False, 300.0)  # full
    held = SimpleNamespace(kind="pi", max_charge_w=0.0)  # it may not charge now
    assert _part(battery=_battery(50, held))._battery_takes(0.0, None, False) == (False, 0.0)


def test_the_surplus_is_only_expected_with_a_forecast() -> None:
    slot = SimpleNamespace(solar_w=3000.0, load_w=400.0, fixed_load_w=600.0)
    plan = SimpleNamespace(slot_at=lambda _now: slot)
    sun, none = SimpleNamespace(available=True), SimpleNamespace(available=False)
    assert _part(plan=plan, _solar_raw=sun)._expected_surplus_w(0.0) == 2000.0
    assert _part(plan=plan, _solar_raw=none)._expected_surplus_w(0.0) is None
    assert _part(plan=plan)._expected_surplus_w(0.0) is None and _part(_solar_raw=sun)._expected_surplus_w(0.0) is None


def test_the_full_power_is_what_it_was_before_else_the_maximum() -> None:
    assert _part(pv_restore=0.0)._full_power(_inverter(max=5000)) == 0.0
    assert _part()._full_power(_inverter(max=5000)) == 5000.0
    assert _part()._full_power(_inverter(unit_of_measurement="%")) == 100.0
    assert _part(pv_peak_w=4200.0)._full_power(_inverter(unit_of_measurement="kW")) == pytest.approx(4.2)
    assert _part(conf={"pv_peak_w": 5000})._full_power(_inverter()) == 5000.0
