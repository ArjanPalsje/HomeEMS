"""A charger that drops off the network keeps its session; a reload leaves it as it was; waiting for a tag is shown."""

from __future__ import annotations

import asyncio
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


@pytest.mark.parametrize("how", ["control off", "disabled", "removed", "subentry", "failed", "not_made"])
async def test_let_go_of_for_good_it_charges_on(hass, freezer, how) -> None:
    """A car paused for a cheaper hour is not left empty when no HomeEMS follows."""
    e, rt, ch, goe = await _home(hass, freezer)
    ch.mode = "smart"
    ch.plan_power = [(time.time() + 7200, time.time() + 9000, 3000.0)]
    await goe.run(10)
    assert goe.frc == "1"
    goe.sent.clear()
    if how == "control off":
        await rt.async_set_active(False)
    elif how == "disabled":
        await hass.config_entries.async_set_disabled_by(e.entry_id, ConfigEntryDisabler.USER)
    elif how == "removed":
        await hass.config_entries.async_remove(e.entry_id)
    elif how == "subentry":
        hass.config_entries.async_remove_subentry(e, ch.subentry_id)
    else:
        where = "async_start" if how == "failed" else "__init__"
        with patch(f"custom_components.homeems.runtime.HomeEMSRuntime.{where}", side_effect=RuntimeError("no")):
            await hass.config_entries.async_reload(e.entry_id)
        assert e.state is not ConfigEntryState.LOADED
    await hass.async_block_till_done()
    assert goe.sent[-1] == ("frc", 2.0) and goe.amps == 6


@pytest.mark.parametrize("why", ["limit", "paused", "off"])
@pytest.mark.parametrize("how", ["control off", "disabled"])
async def test_let_go_of_it_stays_off_when_the_car_may_not_have_more(hass, freezer, how, why) -> None:
    """At the charge limit the user set, paused by hand, or the charger switched off."""
    e, rt, ch, goe = await _home(hass, freezer)
    ch.mode = "off" if why == "off" else "smart"
    ch.paused = why == "paused"
    if why == "limit":
        ch.conf["ev_hard_limit"] = 80
        rt.update_charger(ch.subentry_id, manual_soc=81, target_soc=80)
    await goe.run(10)
    assert goe.frc == "1" and ch.reason == {"limit": "hard_limit", "paused": "paused", "off": "mode_off"}[why]
    goe.sent.clear()
    if how == "disabled":
        await hass.config_entries.async_set_disabled_by(e.entry_id, ConfigEntryDisabler.USER)
    else:
        await rt.async_set_active(False)
    await hass.async_block_till_done()
    assert not goe.sent and goe.frc == "1"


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


async def _with_card(hass, freezer, shown: str):
    """A charger that tells the card, with its car; someone who hears of plugging in and of a card that is needed."""
    goe = Goe(hass, freezer)
    goe.plug = "off"
    car = ConfigSubentryData(subentry_type="vehicle", title="Car", unique_id=None, data={
        "name": "Car", "vehicle_tag_entity": "select.goe_trx", "vehicle_tag": ["1"], "ev_capacity_kwh": 50})
    at = lambda v: {**goe.states(), "select.goe_trx": (v, {})}
    e = await _make(hass, freezer, [_sub("ev_charger", "Driveway", GOE), car], at(shown))
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    hass.services.async_register("select", "select_option", goe._option)
    hass.services.async_register("number", "set_value", goe._value)
    rt.notifier.phones = lambda person: ["phone"]
    await _on(hass)
    rt.notifier.link(ch.subentry_id, "1", "person.a", True)
    rt.notifier.set_prefs("person.a", ch.subentry_id, "1", ["connect"])
    hass.services.async_register("notify", "phone", lambda call: None)

    async def go(minutes: float, card: str) -> list[str]:
        """The messages meanwhile."""
        before = len(rt.notifier.sent)
        for _ in range(round(minutes * 6)):
            await _tick(hass, freezer, extra=at(card), s=10)
        return ["needed" if "card" in title else "plugged in" for _s, title, _m in rt.notifier.sent[before:]]
    return e, rt, ch, goe, go


async def test_no_other_card_is_asked_for_when_one_was_held_to_it(hass, freezer) -> None:
    """A car plugged in with its card waits for the sun or a cheap hour, and the charger shows the card no longer."""
    e, rt, ch, goe, go = await _with_card(hass, freezer, "null")
    goe.plug = "on"
    assert await go(0.5, "1") == ["plugged in"]
    # the first time it is not known what that means: not said after two minutes, as without a card, but after ten
    ch.mode = "solar"
    assert await go(6, "null") == [] and not ch.tag_hides
    ch.mode = "fast"
    await go(6, "null")
    assert goe.power > 1000 and ch.tag_hides  # it charges, and still shows none
    ch.mode = "solar"
    await go(1, "null")
    assert await go(25, "null") == []
    assert ch.current_a == 0 and ch.car.name == "Car" and f"tag_{ch.subentry_id}" not in rt.notices.items and not _shown(rt)["waits_tag"]
    assert rt._data()["chargers"][ch.subentry_id]["tag_held"] == "1" and rt._data()["chargers"][ch.subentry_id]["tag_hides"]
    # the next car without a card: then it is asked for
    goe.plug = "off"
    await go(1, "null")
    goe.plug = "on"
    await go(5, "null")
    assert f"tag_{ch.subentry_id}" in rt.notices.items and _shown(rt)["waits_tag"]


async def test_switched_on_and_nothing_happens_a_card_is_asked_for_again(hass, freezer) -> None:
    """The charger forgot the card: it does not charge though it may. Said after a while, not after two minutes."""
    e, rt, ch, goe, go = await _with_card(hass, freezer, "null")
    ch.mode = "solar"
    goe.plug = "on"
    await go(0.5, "1")
    with patch.object(type(rt), "_control_charger", lambda *_a, **_k: asyncio.sleep(0)):
        ch.current_a, ch.reason = 16.0, "solar"
        assert await go(5, "null") == [] and await go(8, "null") == ["needed"]


async def test_the_card_of_the_last_session_is_not_that_of_the_car_just_plugged_in(hass, freezer) -> None:
    """The charger shows the last card until it asks for the next one: no message that the car was plugged in with it."""
    e, rt, ch, goe, go = await _with_card(hass, freezer, "null")
    await go(10, "1")
    goe.plug = "on"
    assert await go(0.5, "1") == [] and await go(4, "null") == ["needed"]
    # a charger that never takes it away: then it is taken for the card after all
    goe.plug = "off"
    await go(1, "1")
    await go(10, "1")
    goe.plug = "on"
    assert await go(1, "1") == [] and await go(3, "1") == ["plugged in"]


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
