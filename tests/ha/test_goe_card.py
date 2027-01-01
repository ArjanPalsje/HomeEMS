"""A go-e that loses the card held to it, as seen in the history of a real one (December 2026 and January 2027): when
the car starts to charge within about 40 s after plugging in, the charger is often without the card 12 to 23 s later, and
waits for it again ("access control wait"), whether or not it was stopped meanwhile. A start later than that, or a card
held to it while the car was plugged in for long, kept the card every time. Why it does that is not known."""

from __future__ import annotations

import json
import time
from unittest.mock import patch

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homeems.const import DOMAIN
from custom_components.homeems.parts.common import CARD_LOST_S, CARD_SETTLE_S
from custom_components.homeems.websocket import plan_payload
from test_charger_away import FRC, GOE, KWH, W
from test_init import OPTIONS, _setup
from test_review_control import _on, _sub, _tick

ACCESS = "Not charging because access control wait"
QUICK_S, LOSE_S, ACCEPT_S, WAKE_S = 40, 12, 10, 10


class GoeWithCard:
    """``real``: the force state the charger has; ``frc``: the one its entity shows (the two can differ)."""

    def __init__(self, hass, freezer, status: bool) -> None:
        self.hass, self.freezer, self.status = hass, freezer, status
        self.frc = self.real = "1"
        self.amps, self.kwh, self.t, self.lost = 6.0, 1000.0, 0, 0
        self.sent: list[tuple[int, str]] = []
        self.forgets = False  # the charger lets go of its pause while nobody is there, and its entity does not tell
        self.plug(False)

    async def option(self, call) -> None:
        if call.data["entity_id"] == "select.goe_frc":
            self.frc = self.real = call.data["option"]
            self.sent.append((self.t, self.real))

    async def value(self, call) -> None:
        self.amps = float(call.data["value"])

    def plug(self, on: bool) -> None:
        self.plug_t = self.t if on else None
        self.trx, self.started = "null", False
        self.card_t = self.go_t = self.charge_t = self.lose_t = None
        if on and self.forgets:
            self.real = "0"

    def card(self) -> None:
        self.card_t = self.t

    def drop_card(self) -> None:
        self.trx, self.go_t, self.charge_t, self.lose_t = "null", None, None, None
        self.lost += 1

    def step(self) -> None:
        if self.plug_t is None:
            return
        if self.trx == "null" and self.card_t is not None and self.t - self.card_t >= ACCEPT_S:
            self.trx, self.card_t = "1", None
        if self.trx == "null" or self.real == "1":
            self.go_t = self.charge_t = None
        elif self.go_t is None:
            self.go_t = self.t
        elif self.charge_t is None and self.t - self.go_t >= WAKE_S:
            self.charge_t = self.t
            if not self.started and self.trx != "0" and self.t - self.plug_t <= QUICK_S:
                self.lose_t = self.t + LOSE_S
            self.started = True
        if self.lose_t is not None and self.t >= self.lose_t:
            self.drop_card()

    @property
    def power(self) -> float:
        return self.amps * 230 if self.charge_t is not None else 0.0

    def states(self) -> dict:
        status = (ACCESS if self.trx == "null" else "Not charging because of forced state 'off'" if self.real == "1"
                  else "Charging because of fallback (default)")
        return {"select.goe_frc": (self.frc, FRC), "number.charger_current": (str(self.amps), {"min": 6, "max": 16}),
                "binary_sensor.plug": ("off" if self.plug_t is None else "on", {}),
                "sensor.charger_power": (str(self.power), W), "sensor.charger_energy": (str(self.kwh), KWH),
                "select.goe_trx": (self.trx, {"options": ["null", "0", "1", "2"]}),
                **({"sensor.goe_modelstatus_value": (status, {})} if self.status else {})}

    async def run(self, seconds: float) -> None:
        for _ in range(int(seconds)):
            self.t += 1
            self.step()
            self.kwh += self.power / 3_600_000
            await _tick(self.hass, self.freezer, 1, grid=500 + self.power, extra=self.states())


async def _home(hass, freezer, status: bool = True, tag: str = "select.goe_trx", **options):
    goe = GoeWithCard(hass, freezer, status)
    owner = MockConfigEntry(domain="goecharger_api2")
    owner.add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(config_entry_id=owner.entry_id, identifiers={("goe", "1")})
    for domain, oid in (("select", "goe_trx"), ("select", "goe_frc"), ("sensor", "charger_power"),
                        *((("sensor", "goe_modelstatus_value"),) if status else ())):
        er.async_get(hass).async_get_or_create(domain, "goecharger_api2", oid, suggested_object_id=oid, device_id=dev.id,
                                               config_entry=owner)
    car = ConfigSubentryData(subentry_type="vehicle", title="Car", unique_id=None, data={
        "name": "Car", "vehicle_tag_entity": tag, "vehicle_tag": ["1"], "ev_capacity_kwh": 50})
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={**OPTIONS, **options}, subentries_data=[
        _sub("ev_charger", "Driveway", {**GOE, "enable_entity": "select.goe_frc"}), car])
    e.add_to_hass(hass)
    for k, v in goe.states().items():
        hass.states.async_set(k, *v)
    await _setup(hass, e, freezer)
    hass.services.async_register("select", "select_option", goe.option)
    hass.services.async_register("number", "set_value", goe.value)
    await _on(hass)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    rt.notifier.link(ch.subentry_id, "1", "person.a", True)
    rt.notifier.set_prefs("person.a", ch.subentry_id, "1", ["connect"])
    told: list[str] = []
    rt.notifier.push = lambda _person, title, msg, *_a, **_k: told.append(msg) if "card" in title else None
    return rt, ch, goe, told


AWAY = {k: ("unavailable", {}) for k in ("select.goe_trx", "select.goe_frc", "sensor.charger_power", "sensor.charger_energy",
                                         "number.charger_current", "sensor.goe_modelstatus_value", "binary_sensor.plug")}
NO_METER = {"sensor.grid_power": ("unavailable", {})}


def _session_rows(folder) -> list[dict]:
    text = "".join(folder.read(d["day"]).decode() for d in reversed(folder.days()))
    return [json.loads(x.split("\t")[3]) for x in text.splitlines() if "\tsession\t" in x]


async def _again(hass, rt, goe, states: dict):
    """HomeEMS off and on again, with these states when it is back."""
    assert await hass.config_entries.async_unload(rt.entry.entry_id)
    for k, v in states.items():
        hass.states.async_set(k, *v)
    assert await hass.config_entries.async_setup(rt.entry.entry_id)
    await hass.async_block_till_done()
    hass.services.async_register("select", "select_option", goe.option)
    hass.services.async_register("number", "set_value", goe.value)
    rt = rt.entry.runtime_data
    return rt, next(iter(rt.chargers.values()))


def _shown(rt) -> dict:
    return plan_payload(rt)["chargers"][0]


async def test_a_start_wanted_at_once_waits_until_the_card_is_safe(hass, freezer) -> None:
    rt, ch, goe, told = await _home(hass, freezer)
    rt.update_charger(ch.subentry_id, mode="normal")
    await goe.run(30)
    goe.plug(True)
    plugged = goe.t
    goe.card()
    await goe.run(60)
    assert not goe.lost and not goe.power and _shown(rt)["reason"] == "card_settling"
    await goe.run(120)
    assert goe.trx == "1" and not goe.lost and goe.power > 1000 and not told
    assert CARD_SETTLE_S <= min(t for t, v in goe.sent if v == "2") - plugged <= CARD_SETTLE_S + 5


async def test_a_pause_the_charger_let_go_of_is_sent_again_when_a_car_comes(hass, freezer) -> None:
    """Its entity goes on showing the pause, and the charger starts by itself: seen on 1 January 2027."""
    rt, ch, goe, _told = await _home(hass, freezer)
    rt.update_charger(ch.subentry_id, paused=True)
    await goe.run(60)
    assert goe.frc == "1"
    goe.forgets = True
    goe.plug(True)
    plugged = goe.t
    goe.card()
    await goe.run(90)
    assert goe.trx == "1" and not goe.lost and not goe.started and goe.real == "1"
    assert [v for t, v in goe.sent if t >= plugged] == ["1"]  # once, not every step


async def test_a_card_held_later_starts_at_once(hass, freezer) -> None:
    rt, ch, goe, _told = await _home(hass, freezer)
    rt.update_charger(ch.subentry_id, mode="normal")
    goe.plug(True)
    await goe.run(200)
    goe.card()
    await goe.run(40)
    assert goe.power > 1000 and not goe.lost


async def test_a_charger_without_cards_does_not_wait(hass, freezer) -> None:
    """"0": a session without a card, so there is none to lose."""
    rt, ch, goe, _told = await _home(hass, freezer)
    rt.update_charger(ch.subentry_id, mode="normal")
    await goe.run(5)
    goe.plug(True)
    goe.trx = "0"
    await goe.run(110)
    assert goe.power > 1000 and not rt.card_settling(ch, time.time())


@pytest.mark.parametrize("status", [True, False])
async def test_a_lost_card_is_told_soon_when_the_charger_says_it_waits(hass, freezer, status) -> None:
    rt, ch, goe, told = await _home(hass, freezer, status)
    rt.update_charger(ch.subentry_id, mode="normal")
    goe.plug(True)
    goe.card()
    await goe.run(200)
    assert goe.power > 1000 and not told
    goe.drop_card()
    await goe.run(5)
    assert _shown(rt)["waits_tag"] is status  # shown at once when it says so itself
    await goe.run(CARD_LOST_S + 65)  # it is looked at once a minute
    if not status:
        assert not told  # it may only not show it: told later
        return
    assert len(told) == 1 and "lost the card" in told[0] and _shown(rt)["limitation"] == "no_tag"
    goe.card()
    await goe.run(60)
    assert _shown(rt)["limitation"] != "no_tag" and not _shown(rt)["waits_tag"] and goe.power > 1000 and len(told) == 1


async def test_a_charger_that_says_it_waits_is_believed_also_when_it_hid_a_card_before(hass, freezer) -> None:
    rt, ch, goe, told = await _home(hass, freezer)
    goe.plug(True)
    goe.card()
    await goe.run(60)
    ch.tag_hides = True
    goe.drop_card()
    await goe.run(CARD_LOST_S + 65)
    assert len(told) == 1


async def test_the_technical_log_tells_how_a_card_was_lost(hass, freezer, tmp_path) -> None:
    from custom_components.homeems.core.logfiles import LogFolder

    folder = LogFolder(str(tmp_path / "logs"), 7)
    with patch("custom_components.homeems.runtime.log_folder", return_value=folder):
        rt, ch, goe, _told = await _home(hass, freezer, tech_log=True)
    rt.update_charger(ch.subentry_id, mode="normal")
    goe.plug(True)
    await goe.run(3)
    goe.card()
    await goe.run(197)
    goe.drop_card()
    await goe.run(3)
    goe.plug(False)
    await goe.run(3)
    await rt.tech.async_write()
    lines = [x.split("\t") for x in folder.read(folder.days()[0]["day"]).decode().splitlines() if not x.startswith("#")]
    rows = [json.loads(x[3]) for x in lines if x[1] == "session"]
    assert [r["event"] for r in rows] == [["start of the log"], ["plugged in", "waits for card"], ["card there"], ["charging"],
                                          ["card gone", "waits for card", "not charging"], ["unplugged"]]
    assert rows[4]["last_sent"] == "start" and rows[4]["last_sent_s"] > 50 and rows[4]["sent_now"] == "start"  # not as if it came first
    there, began, gone = rows[2], rows[3], rows[4]
    assert there["since_plug_s"] in range(11, 16) and there["last_sent"] == "pause" and there["switch"] == "1"
    assert CARD_SETTLE_S <= began["since_plug_s"] <= CARD_SETTLE_S + 20 and began["last_sent"] == "start" and began["last_sent_s"] <= 12
    assert gone["since_charging_s"] > 50 and gone["since_card_s"] > 150 and gone["says"] == ACCESS and gone["card"] is False
    assert not any("tag" in k or v == "1" and k != "switch" for r in rows for k, v in r.items())  # never which card


async def test_a_car_charging_already_when_first_seen_charges_on(hass, freezer) -> None:
    """Plugged in and started while Home Assistant was down: no pause of two minutes for it."""
    rt, ch, goe, _told = await _home(hass, freezer)
    rt.update_charger(ch.subentry_id, mode="normal")
    await goe.run(5)
    assert await hass.config_entries.async_unload(rt.entry.entry_id)
    goe.plug(True)
    goe.trx, goe.frc, goe.real, goe.started, goe.go_t, goe.charge_t = "1", "2", "2", True, goe.t, goe.t
    for k, v in goe.states().items():
        hass.states.async_set(k, *v)
    goe.sent.clear()
    assert await hass.config_entries.async_setup(rt.entry.entry_id)
    await hass.async_block_till_done()
    hass.services.async_register("select", "select_option", goe.option)
    hass.services.async_register("number", "set_value", goe.value)
    rt = rt.entry.runtime_data
    ch = next(iter(rt.chargers.values()))
    assert rt.active and ch.mode == "normal"
    await goe.run(60)
    assert goe.power > 1000 and not any(v == "1" for _t, v in goe.sent)
    goe.plug(False)
    await goe.run(5)
    goe.plug(True)
    goe.card()
    await goe.run(60)
    assert not goe.power and not goe.lost  # the next one waits as always


async def test_the_charger_s_own_card_counts_also_when_the_car_is_known_by_another_entity(hass, freezer) -> None:
    hass.states.async_set("sensor.card_name", "1")
    rt, ch, goe, told = await _home(hass, freezer, tag="sensor.card_name")
    rt.update_charger(ch.subentry_id, mode="normal")
    await goe.run(5)
    goe.plug(True)
    goe.card()
    await goe.run(60)
    assert not goe.power and not goe.lost
    await goe.run(140)
    assert goe.power > 1000
    goe.drop_card()
    await goe.run(CARD_LOST_S + 65)
    assert _shown(rt)["waits_tag"] and len(told) == 1


async def test_a_car_that_has_enough_needs_no_card(hass, freezer) -> None:
    rt, ch, goe, told = await _home(hass, freezer)
    rt.update_charger(ch.subentry_id, mode="normal", manual_soc=81, target_soc=80)
    goe.plug(True)
    goe.card()
    await goe.run(20)
    rt.update_charger(ch.subentry_id, manual_soc=81, target_soc=80)
    await goe.run(130)
    assert ch.reason == "target_reached"
    goe.drop_card()
    await goe.run(CARD_LOST_S + 65)
    assert not _shown(rt)["waits_tag"] and not told


async def test_the_log_tells_nothing_that_did_not_happen(hass, freezer, tmp_path) -> None:
    """The charger's entities away for a moment, at the start of the log and while charging."""
    from custom_components.homeems.core.logfiles import LogFolder

    gone = {k: ("unavailable", {}) for k in ("select.goe_trx", "select.goe_frc", "sensor.charger_power", "sensor.charger_energy",
                                             "number.charger_current", "sensor.goe_modelstatus_value", "binary_sensor.plug")}
    folder = LogFolder(str(tmp_path / "logs"), 7)
    with patch("custom_components.homeems.runtime.log_folder", return_value=folder):
        rt, ch, goe, _told = await _home(hass, freezer, tech_log=True)
    rt.update_charger(ch.subentry_id, mode="normal")
    rt.tech._sessions.clear()
    await _tick(hass, freezer, 3, extra=gone)
    await goe.run(3)
    goe.plug(True)
    goe.card()
    await goe.run(200)
    await _tick(hass, freezer, 5, extra=gone)
    await goe.run(5)
    goe.plug(False)
    await goe.run(3)
    await rt.tech.async_write()
    rows = [json.loads(x.split("\t")[3]) for x in folder.read(folder.days()[0]["day"]).decode().splitlines() if "\tsession\t" in x]
    events = [e for r in rows for e in r["event"] if e not in ("start of the log", "now known")]
    assert events == ["plugged in", "waits for card", "card there", "charging", "unplugged", "card cleared", "not charging"]
    assert rows[-1]["since_charging_s"] > 50  # not from after the moment away


async def test_the_pause_at_plugging_in_is_not_held_back(hass, freezer) -> None:
    """A command went out just before, and the time between two writes is set long."""
    rt, ch, goe, _told = await _home(hass, freezer)
    rt.update_charger(ch.subentry_id, mode="normal")
    goe.plug(True)
    goe.card()
    await goe.run(200)
    ch.adapter.conf["current_write_interval_s"] = 60
    goe.plug(False)
    await goe.run(15)
    goe.forgets = True
    goe.plug(True)
    goe.card()
    await goe.run(60)
    assert not goe.lost and not goe.started and goe.trx == "1"


async def test_the_pause_at_plugging_in_also_without_a_grid_meter(hass, freezer) -> None:
    rt, ch, goe, _told = await _home(hass, freezer)
    await goe.run(5)

    async def blind(seconds: int) -> None:
        for _ in range(seconds):
            goe.t += 1
            goe.step()
            await _tick(hass, freezer, 1, extra={**goe.states(), "sensor.grid_power": ("unavailable", {})})

    await blind(60)
    goe.forgets = True
    goe.plug(True)
    plugged = goe.t
    goe.card()
    await blind(60)
    assert rt.status == "no_grid_measurement" and not goe.lost and not goe.started
    assert [v for t, v in goe.sent if t >= plugged] == ["1"]


async def test_a_flicker_of_the_plug_does_not_start_the_wait_again(hass, freezer) -> None:
    rt, ch, goe, _told = await _home(hass, freezer)
    rt.update_charger(ch.subentry_id, mode="normal")
    goe.plug(True)
    goe.card()
    await goe.run(CARD_SETTLE_S + 4)
    off = {**goe.states(), "binary_sensor.plug": ("off", {}), "sensor.charger_power": ("0", W)}
    await _tick(hass, freezer, 1, extra=off)
    await goe.run(30)
    assert goe.trx == "1" and goe.power > 1000
    goe.plug(False)  # a real one: the next car waits
    await goe.run(4)
    goe.plug(True)
    goe.card()
    await goe.run(60)
    assert not goe.power and not goe.lost


async def test_a_card_lost_again_right_away_is_told_again(hass, freezer) -> None:
    rt, ch, goe, told = await _home(hass, freezer)
    rt.update_charger(ch.subentry_id, mode="normal")
    goe.plug(True)
    goe.card()
    await goe.run(200)
    goe.drop_card()
    await goe.run(CARD_LOST_S + 65)
    assert len(told) == 1
    goe.trx = "1"
    await goe.run(15)
    goe.drop_card()
    await goe.run(CARD_LOST_S + 65)
    assert len(told) == 2


async def test_a_card_held_before_plugging_in_keeps_its_time_in_the_log(hass, freezer, tmp_path) -> None:
    from custom_components.homeems.core.logfiles import LogFolder

    folder = LogFolder(str(tmp_path / "logs"), 7)
    with patch("custom_components.homeems.runtime.log_folder", return_value=folder):
        rt, _ch, goe, _told = await _home(hass, freezer, tech_log=True)
    await goe.run(3)
    goe.trx = "1"
    await goe.run(10)
    goe.plug(True)
    goe.trx = "1"
    await goe.run(3)
    await rt.tech.async_write()
    rows = [json.loads(x.split("\t")[3]) for x in folder.read(folder.days()[0]["day"]).decode().splitlines() if "\tsession\t" in x]
    assert rows[-1]["event"] == ["plugged in"] and rows[-1]["since_card_s"] in range(9, 12) and rows[-1]["since_plug_s"] == 0


@pytest.mark.parametrize(("tag", "gap"), [("sensor.card_name", 2), ("select.goe_trx", 70)])
async def test_a_lost_card_is_not_told_again_after_a_moment_off_the_network(hass, freezer, tag, gap) -> None:
    hass.states.async_set("sensor.card_name", "1")
    rt, ch, goe, told = await _home(hass, freezer, tag=tag)
    rt.update_charger(ch.subentry_id, mode="normal")
    goe.plug(True)
    goe.card()
    await goe.run(180)
    goe.drop_card()
    await goe.run(CARD_LOST_S + 65)
    assert len(told) == 1
    for _ in range(2):
        await _tick(hass, freezer, gap, extra=AWAY)
        await goe.run(CARD_LOST_S + 65)
    assert len(told) == 1


async def test_a_pause_let_go_of_after_plugging_in_is_sent_again_at_once(hass, freezer) -> None:
    rt, ch, goe, _told = await _home(hass, freezer)
    rt.update_charger(ch.subentry_id, paused=True)
    await goe.run(60)
    goe.plug(True)
    goe.trx = "1"
    await goe.run(5)
    goe.real = "0"
    charged = 0
    for _ in range(40):
        await goe.run(1)
        charged += goe.power > 0
    assert charged <= 2


async def test_a_flicker_after_a_restart_does_not_start_the_wait_again(hass, freezer) -> None:
    rt, ch, goe, _told = await _home(hass, freezer)
    rt.update_charger(ch.subentry_id, mode="normal", paused=True)
    goe.plug(True)
    goe.card()
    await goe.run(200)
    rt, ch = await _again(hass, rt, goe, goe.states())
    rt.update_charger(ch.subentry_id, paused=False)
    await goe.run(40)
    assert goe.power > 1000
    await _tick(hass, freezer, 1, extra={**goe.states(), "binary_sensor.plug": ("off", {}), "sensor.charger_power": ("0", W)})
    await goe.run(30)
    assert goe.power > 1000 and goe.trx == "1"


async def test_control_switched_on_leaves_a_car_that_charges(hass, freezer) -> None:
    rt, ch, goe, _told = await _home(hass, freezer)
    rt.update_charger(ch.subentry_id, mode="normal")
    await rt.async_set_active(False)
    await goe.run(5)
    goe.plug(True)
    goe.trx, goe.real, goe.started = "1", "0", True  # this one keeps its card
    await goe.run(30)
    assert goe.power > 1000
    goe.sent.clear()
    await rt.async_set_active(True)
    await goe.run(30)
    assert goe.power > 1000 and not any(v == "1" for _t, v in goe.sent)


async def test_the_log_after_a_restart_and_without_a_grid_meter(hass, freezer, tmp_path) -> None:
    from custom_components.homeems.core.logfiles import LogFolder

    folder = LogFolder(str(tmp_path / "logs"), 7)
    with patch("custom_components.homeems.runtime.log_folder", return_value=folder):
        rt, ch, goe, _told = await _home(hass, freezer, tech_log=True)
        rt.update_charger(ch.subentry_id, mode="normal")
        goe.plug(True)
        goe.card()
        await goe.run(200)
        rt, ch = await _again(hass, rt, goe, {**AWAY, **NO_METER})
    await _tick(hass, freezer, 5, extra={**AWAY, **NO_METER})
    await goe.run(20)
    goe.drop_card()
    await goe.run(2)
    await rt.tech.async_write()
    rows = _session_rows(folder)
    rows = rows[max(i for i, r in enumerate(rows) if r["event"] == ["start of the log"]):]
    assert len(rows) > 1 and rows[0]["plugged_in"] is True and rows[0]["since_plug_s"] >= 195
    assert not any("plugged in" in r["event"] for r in rows) and "card gone" in rows[-1]["event"] and rows[-1]["since_plug_s"] > 215
    # the car leaves while the meter is away: told then, and not as a card that was lost
    goe.trx = "1"
    await goe.run(3)
    await _tick(hass, freezer, 30, extra={**goe.states(), **NO_METER})
    goe.plug(False)
    await _tick(hass, freezer, 2, extra={**goe.states(), **NO_METER})
    await rt.tech.async_write()
    last = _session_rows(folder)[-1]
    assert last["event"][:2] == ["unplugged", "card cleared"] and last["plugged_in"] is False


async def test_the_log_knows_a_pause_that_failed_to_answer(hass, freezer, tmp_path) -> None:
    from custom_components.homeems.core.logfiles import LogFolder

    folder = LogFolder(str(tmp_path / "logs"), 7)
    with patch("custom_components.homeems.runtime.log_folder", return_value=folder):
        rt, ch, goe, _told = await _home(hass, freezer, tech_log=True)
    rt.update_charger(ch.subentry_id, mode="normal")
    goe.plug(True)
    goe.card()
    await goe.run(200)

    async def no_answer(call) -> None:
        await goe.option(call)
        raise TimeoutError

    hass.services.async_register("select", "select_option", no_answer)
    rt.update_charger(ch.subentry_id, paused=True)
    await goe.run(3)
    await rt.tech.async_write()
    row = next(r for r in _session_rows(folder) if "not charging" in r["event"])
    assert "pause" in (row["last_sent"], row.get("sent_now"))
