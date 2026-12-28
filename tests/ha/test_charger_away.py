"""A charger that drops off the network keeps its session; a reload leaves it as it was; waiting for a tag is shown."""

from __future__ import annotations

import time
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState, ConfigSubentryData


from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.homeems.websocket import plan_payload
from test_init import CHARGER
from test_review_control import _make, _on, _sub, _tick

GOE = {**CHARGER, "enable_entity": "select.frc", "enable_on_option": "2", "enable_off_option": "1", "connected_entity": "binary_sensor.plug",
       "current_write_interval_s": 0, "start_delay_s": 0}
FRC = {"options": ["0", "1", "2"]}
W, KWH = {"unit_of_measurement": "W"}, {"unit_of_measurement": "kWh"}
GONE = ("unavailable", {})


class Goe:
    """A charger whose entities follow what is sent, and which can drop off the network."""

    def __init__(self, hass, freezer) -> None:
        self.hass, self.freezer = hass, freezer
        self.frc, self.amps, self.plug, self.kwh, self.away, self.draw = "1", 6.0, "on", 1000.0, False, True
        self.sent: list[tuple[str, float]] = []
        hass.services.async_register("select", "select_option", self._option)
        hass.services.async_register("number", "set_value", self._value)

    async def _option(self, call) -> None:
        if call.data["entity_id"] == "select.frc" and not self.away:
            self.frc = call.data["option"]
            self.sent.append(("frc", float(self.frc)))

    async def _value(self, call) -> None:
        if self.away:
            self.sent.append(("lost", 0.0))
            raise ValueError("when set value 11.0: for amp")
        self.amps = float(call.data["value"])
        self.sent.append(("amp", self.amps))

    @property
    def power(self) -> float:
        return self.amps * 230 if self.frc == "2" and self.plug == "on" and self.draw else 0.0

    def states(self) -> dict:
        if self.away:
            return dict.fromkeys(("select.frc", "number.charger_current", "binary_sensor.plug", "sensor.charger_power",
                                  "sensor.charger_energy"), GONE)
        return {"select.frc": (self.frc, FRC), "number.charger_current": (str(self.amps), {"min": 6, "max": 16}),
                "binary_sensor.plug": (self.plug, {}), "sensor.charger_power": (str(self.power), W),
                "sensor.charger_energy": (str(self.kwh), KWH)}

    async def run(self, n: int, s: float = 1) -> None:
        for _ in range(n):
            self.kwh += self.power * s / 3_600_000
            await _tick(self.hass, self.freezer, 1, grid=500 + self.power, extra=self.states(), s=s)


async def _home(hass, freezer):
    goe = Goe(hass, freezer)
    e = await _make(hass, freezer, [_sub("ev_charger", "Driveway", GOE)], goe.states())
    # the entities of HomeEMS itself use these services too: the charger's own ones go through the fake
    hass.services.async_register("select", "select_option", goe._option)
    hass.services.async_register("number", "set_value", goe._value)
    await _on(hass)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    return e, rt, ch, goe


def _shown(rt) -> dict:
    return plan_payload(rt)["chargers"][0]


async def test_off_the_network_for_hours_keeps_the_session(hass, freezer) -> None:
    _e, rt, ch, goe = await _home(hass, freezer)
    ch.mode = "normal"
    await goe.run(60)
    assert goe.power > 1000 and ch.connected and not _shown(rt)["offline"]
    ch.departure_day = "day_later"
    rt.charger_deadline(ch, time.time())
    start, kwh, at = ch.session_start, ch.session_kwh, ch.departure_at
    goe.away = True
    await goe.run(5)
    assert not ch.offline  # a hiccup is not shown
    await goe.run(20)
    now = _shown(rt)
    assert now["offline"] and now["offline_since"] and now["power_w"] is None and now["reason"] == "unreachable"
    await goe.run(80, 60)  # far longer than the quarter of an hour it used to be
    assert ch.connected and ch.session_start == start and (ch.departure_day, ch.departure_at) == ("day_later", at)
    assert ch.session_kwh == pytest.approx(kwh) and not [x for x in goe.sent if x[0] == "lost"]
    assert not rt._ev_inputs(time.time())  # not counted on: it cannot be switched
    goe.away, goe.sent[:] = False, []
    await goe.run(30)
    assert ch.connected and ch.session_start == start and ch.departure_day == "day_later" and not _shown(rt)["offline"]
    assert ("frc", 1.0) not in goe.sent and ch.current_a >= 6 and ch.reason == "normal"  # it charged on: taken over as it is
    assert ch.session_kwh > kwh and rt._ev_inputs(time.time())


async def test_a_pause_wanted_meanwhile_is_given_when_it_is_back(hass, freezer) -> None:
    _e, rt, ch, goe = await _home(hass, freezer)
    ch.mode = "normal"
    await goe.run(60)
    goe.away = True
    await goe.run(30)
    rt.update_charger(ch.subentry_id, paused=True)
    await goe.run(30)
    assert goe.frc == "2"
    goe.away = False
    await goe.run(10)
    assert goe.frc == "1" and ch.current_a == 0


async def test_unplugged_while_away_ends_the_session_when_it_is_back(hass, freezer) -> None:
    _e, rt, ch, goe = await _home(hass, freezer)
    ch.mode, ch.departure_day = "normal", "day_later"
    await goe.run(30)
    goe.away = True
    await goe.run(40, 60)
    assert ch.connected and ch.departure_day == "day_later"
    goe.away, goe.plug = False, "off"
    await goe.run(3)
    assert not ch.connected and ch.departure_day == "next" and _shown(rt)["reason"] == "not_connected"


async def test_only_the_connection_sensor_gone_still_ends_after_a_while(hass, freezer) -> None:
    _e, _rt, ch, goe = await _home(hass, freezer)
    ch.mode, goe.draw = "off", False
    await goe.run(5)
    goe.plug = "unavailable"
    await goe.run(10, 60)
    assert ch.connected and not ch.offline
    await goe.run(10, 60)
    assert not ch.connected


@pytest.mark.parametrize("what", ["waiting", "charging"])
async def test_a_reload_leaves_the_charger_as_it_was(hass, freezer, what) -> None:
    e, rt, ch, goe = await _home(hass, freezer)
    ch.mode = "smart"
    now = time.time()
    if what == "charging":
        rt.update_charger(ch.subentry_id, manual_soc=20, target_soc=100)
        ch.mode = "normal"
        await goe.run(60)
        assert goe.power > 1000
    else:
        ch.plan_power = [(now + 7200, now + 9000, 3000.0)]
        await goe.run(10)
        assert goe.frc == "1"
    before = goe.frc
    goe.sent.clear()
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    assert e.runtime_data is not rt and not goe.sent
    await goe.run(20)
    assert {v for k, v in goe.sent if k == "frc"} <= {float(before)} and goe.frc == before


async def test_a_reload_goes_on_with_planned_charging(hass, freezer) -> None:
    """Also before the new plan is there: no pause in between."""
    e, rt, ch, goe = await _home(hass, freezer)
    rt.update_charger(ch.subentry_id, mode="smart", manual_soc=20, target_soc=100)
    with patch("custom_components.homeems.runtime.HomeEMSRuntime.async_plan"):
        ch.plan_power = [(time.time() - 60, time.time() + 3600, 3000.0)]
        await goe.run(60)
        assert goe.power > 1000
        goe.sent.clear()
        assert await hass.config_entries.async_reload(e.entry_id)
        await hass.async_block_till_done()
        await goe.run(20)
    assert ("frc", 1.0) not in goe.sent and goe.frc == "2"


@pytest.mark.parametrize("how", ["disabled", "removed", "subentry", "failed"])
async def test_let_go_of_for_good_it_charges_on(hass, freezer, how) -> None:
    """A car paused for a cheaper hour is not left empty when no HomeEMS follows."""
    e, _rt, ch, goe = await _home(hass, freezer)
    ch.mode = "smart"
    ch.plan_power = [(time.time() + 7200, time.time() + 9000, 3000.0)]
    await goe.run(10)
    assert goe.frc == "1"
    goe.sent.clear()
    if how == "disabled":
        await hass.config_entries.async_set_disabled_by(e.entry_id, ConfigEntryDisabler.USER)
    elif how == "removed":
        await hass.config_entries.async_remove(e.entry_id)
    elif how == "subentry":
        hass.config_entries.async_remove_subentry(e, ch.subentry_id)
    else:
        with patch("custom_components.homeems.runtime.HomeEMSRuntime.async_start", side_effect=RuntimeError("no")):
            await hass.config_entries.async_reload(e.entry_id)
        assert e.state is not ConfigEntryState.LOADED
    await hass.async_block_till_done()
    assert goe.sent[-1] == ("frc", 2.0) and goe.amps == 6


async def test_waiting_for_a_tag_is_shown_at_once(hass, freezer) -> None:
    goe = Goe(hass, freezer)
    goe.plug = "off"
    trx = lambda v: {"select.goe_trx": (v, {})}
    car = ConfigSubentryData(subentry_type="vehicle", title="Car", unique_id=None, data={
        "name": "Car", "vehicle_tag_entity": "select.goe_trx", "vehicle_tag": ["1"], "ev_capacity_kwh": 50})
    e = await _make(hass, freezer, [_sub("ev_charger", "Driveway", GOE), car], {**goe.states(), **trx("null")})
    rt = e.runtime_data
    await _tick(hass, freezer, 2, extra={**goe.states(), **trx("null")})
    assert not _shown(rt)["waits_tag"]
    goe.plug = "on"
    await _tick(hass, freezer, 2, extra={**goe.states(), **trx("null")})
    assert _shown(rt)["waits_tag"]
    await _tick(hass, freezer, 3, extra={**goe.states(), **trx("null")}, s=60)
    assert _shown(rt)["waits_tag"]  # also once it no longer waits to know which car it is
    await _tick(hass, freezer, 2, extra={**goe.states(), **trx("1")})
    assert not _shown(rt)["waits_tag"] and _shown(rt)["car"] == "Car"
    await _tick(hass, freezer, 2, extra={**goe.states(), **trx("0")})
    assert not _shown(rt)["waits_tag"]  # a session without a card


@pytest.mark.parametrize("mode", ["smart", "normal"])
async def test_a_restart_before_the_prices_are_there(hass, freezer, mode) -> None:
    """Home Assistant starts the price sensor later than HomeEMS: the first plan is none, and that is no "do not charge"."""
    e, rt, ch, goe = await _home(hass, freezer)
    rt.update_charger(ch.subentry_id, mode=mode, manual_soc=20, target_soc=100, price_cap=0.45)
    ch.plan_power = [(time.time() - 60, time.time() + 3600, 3000.0)]
    with patch("custom_components.homeems.runtime.HomeEMSRuntime.async_plan"):
        await goe.run(60)
    assert goe.power > 1000
    assert await hass.config_entries.async_unload(e.entry_id)
    for ent in ("sensor.prices", "sensor.grid_power"):
        hass.states.async_set(ent, "unavailable")
    goe.sent.clear()
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()

    async def second(grid: bool) -> None:
        freezer.tick(1)
        if grid:
            hass.states.async_set("sensor.grid_power", str(500 + goe.power), {**W, "device_class": "power"})
        for k, v in goe.states().items():
            hass.states.async_set(k, *v)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    for _ in range(30):  # the grid meter is late as well
        await second(False)
    for _ in range(10):
        await second(True)
    rt = e.runtime_data
    assert rt.plan is not None and not rt.plan.valid and rt.import_price is None
    assert ("frc", 1.0) not in goe.sent and goe.frc == "2" and goe.power > 1000
