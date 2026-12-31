"""Settings changed while everything runs: after each change the car, the home battery and the grid do what the settings
now say, and a change that has nothing to do with it does not interrupt the charging. In a simulated house. More of it: SWITCH_SEEDS=1,2,3 SWITCH_STEPS=6."""

from __future__ import annotations

import json
import os
import random
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant

from custom_components.homeems.core.battery_control import BATTERY_MODES
from custom_components.homeems.core.ev import EV_MODES
from custom_components.homeems.websocket import plan_payload
from test_closed_loop import House, V, _home

BAT_W, LEAST_W = 2000.0, 6 * V


class Switching:
    """The house of the closed loop, the settings as they are now, and what should come of them."""

    def __init__(self, hass: HomeAssistant, h: House) -> None:
        self.hass, self.h, self.failures = hass, h, []
        self.now: dict[str, Any] = {"mode": "normal", "paused": False, "sun_mode": "hybrid", "first": "car", "battery": "zero_grid",
                                    "max_a": 7, "sun": 1700.0}
        self._watch()

    def _watch(self) -> None:
        self.h.rt = rt = self.h.entry.runtime_data
        self.ch = next(iter(rt.chargers.values()))
        log = rt._log_failure
        rt._log_failure = lambda *a: (self.failures.append(a), log(*a))

    async def _conf(self, **values: Any) -> None:
        """A value of the charger's form: Home Assistant loads HomeEMS again."""
        entry = self.h.entry
        sub = entry.subentries[self.ch.subentry_id]
        assert self.hass.config_entries.async_update_subentry(entry, sub, data={**sub.data, **values})
        await self.hass.async_block_till_done()
        assert entry.runtime_data is not self.h.rt
        self._watch()

    async def set(self, **values: Any) -> None:
        for key, value in values.items():
            if self.now.get(key) == value and key != "sun":
                continue
            self.now[key] = value
            rt, sid = self.h.rt, self.ch.subentry_id
            if key == "mode":
                rt.update_charger(sid, mode=value)
            elif key == "paused":
                rt.update_charger(sid, paused=value)
            elif key == "max_a":
                rt.update_charger(sid, max_current_a=value)
            elif key == "battery":
                rt.set_battery_mode(value)
            elif key == "first":
                rt.set_surplus_order([sid, "battery"] if value == "car" else ["battery", sid])
                await self.hass.async_block_till_done()
                assert self.h.entry.runtime_data is rt
            elif key == "sun_mode":
                await self._conf(ev_sun_mode=value)
            elif key == "sun":
                self.h.load = -value

    def wanted(self) -> tuple[float, float]:
        """(the car's current, the battery's power) once all has settled."""
        n, sun = self.now, self.now["sun"]
        takes = 0.0 if n["battery"] == "off" else BAT_W
        car_first = n["first"] == "car"
        if n["mode"] == "off" or n["paused"]:
            amps = 0.0
        elif n["mode"] == "solar":
            share = sun if car_first else sun - takes
            amps = min(n["max_a"], share // V) if share >= LEAST_W else 0.0
        else:
            amps = float(n["max_a"])
        left = max(0.0, sun - amps * V) if car_first and sun >= LEAST_W else sun
        return amps, min(takes, left)

    async def check(self, what: str, seconds: int = 260) -> None:
        h, start = self.h, len(self.h.grid)
        was = h.amps[0]
        amps_seen, wrong = [], 0
        for _ in range(seconds):
            await h.run(1)
            amps_seen.append(h.amps[0])
            c = plan_payload(h.rt)["chargers"][0]
            if c["sun_low"]:
                assert h.amps[0] >= 6, f"{what}: counting down for a car that does not charge"
            if self.ch.sun_hold.has and h.bat > 150 and h.grid[-1] > 150:
                wrong += 1
        amps, bat = self.wanted()
        ctx = f"{what} {self.now} amps {h.amps[0]} (want {amps}) bat {h.bat:.0f} (want {bat:.0f}) grid {h.grid[-1]:.0f} wrong {wrong}"
        assert not self.failures, (ctx, self.failures)
        assert abs(h.amps[0] - amps) <= (1 if self.now["mode"] == "solar" else 0), ctx
        assert abs(h.bat - (bat if amps == h.amps[0] else self.wanted_at(h.amps[0]))) < 150, ctx
        assert wrong <= 25, ctx  # the sun taken from the car, and the car from the grid: only a moment
        if was >= 6 and amps >= 6:
            assert min(amps_seen) >= 6, f"{ctx}: interrupted {amps_seen}"
        starts = sum(b >= 6 > a for a, b in zip([was, *amps_seen], amps_seen))
        assert starts <= 1, f"{ctx}: {starts} starts"
        assert max(h.grid[start:]) <= 26 * V, ctx

    def wanted_at(self, amps: float) -> float:
        n = self.now
        return min(0.0 if n["battery"] == "off" else BAT_W, max(0.0, n["sun"] - amps * V))


async def _switching(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Switching:
    h = await _home(hass, freezer)
    s = Switching(hass, h)
    await s._conf(ev_sun_mode="hybrid", stop_delay_s=60)
    s.h.rt.active = True
    sid = s.ch.subentry_id
    s.h.rt.update_charger(sid, mode="normal", max_current_a=7, manual_soc=20, target_soc=100)
    s.h.rt.set_battery_mode("zero_grid")
    s.h.rt.set_surplus_order([sid, "battery"])
    h.load = -1700.0
    await hass.async_block_till_done()
    return s


CHOICES = {"mode": ["off", "solar", "normal", "fast"], "paused": [True, False], "sun_mode": ["standard", "pure", "hybrid"], "first": ["car", "battery"],
           "battery": ["zero_grid", "hold", "off"], "max_a": [7, 10, 16], "sun": [300.0, 1000.0, 1700.0, 2600.0, 3700.0]}


@pytest.mark.parametrize("seed", [int(x) for x in os.environ.get("SWITCH_SEEDS", "2,14").split(",")])
async def test_any_setting_at_any_moment(hass: HomeAssistant, freezer: FrozenDateTimeFactory, seed: int) -> None:
    rnd, s = random.Random(seed), await _switching(hass, freezer)
    await s.check("at first")
    for i in range(int(os.environ.get("SWITCH_STEPS", "3"))):
        # one or two changes, sometimes shortly after one another
        for key in rnd.sample(list(CHOICES), rnd.choice([1, 1, 2])):
            value = rnd.choice([v for v in CHOICES[key] if v != s.now[key]])
            await s.set(**{key: value})
            await s.h.run(rnd.choice([0, 3, 20]))
        await s.check(f"step {i}")
        json.dumps(plan_payload(s.h.rt))


@pytest.mark.parametrize("seed", [int(x) for x in os.environ.get("SWITCH_SEEDS", "1").split(",")])
async def test_two_cars_and_every_mode(hass: HomeAssistant, freezer: FrozenDateTimeFactory, seed: int) -> None:
    """Whatever is chosen: no step fails, the connection holds, a car that is off gets nothing, and it comes to rest."""
    rnd, h = random.Random(1000 + seed), await _home(hass, freezer, cars=2)
    failures: list = []

    def watch() -> None:
        h.rt = rt = h.entry.runtime_data
        log = rt._log_failure
        rt._log_failure = lambda *a: (failures.append(a), log(*a))

    watch()
    bat = next(s for s in h.entry.subentries.values() if s.subentry_type == "battery")
    done: list = []
    for _ in range(int(os.environ.get("SWITCH_STEPS", "3"))):
        for _ in range(rnd.choice([1, 2, 3])):
            sid, rt = rnd.choice(list(h.rt.chargers)), h.rt
            what = rnd.choice(["mode", "mode", "paused", "battery", "order", "grid", "target", "sun_mode", "bat_form", "load", "active"])
            value: Any = None
            if what == "mode":
                rt.update_charger(sid, mode=(value := rnd.choice(EV_MODES)))
            elif what == "paused":
                rt.update_charger(sid, paused=(value := rnd.random() < .5))
            elif what == "battery":
                rt.set_battery_mode(value := rnd.choice(BATTERY_MODES))
            elif what in ("order", "grid"):
                value = rnd.sample(["battery", *rt.chargers], 3)
                (rt.set_surplus_order if what == "order" else rt.set_grid_order)(value)
            elif what == "target":
                rt.update_charger(sid, target_soc=(value := rnd.choice([30, 60, 100])))
            elif what == "sun_mode" or what == "bat_form":
                sub = h.entry.subentries[sid] if what == "sun_mode" else bat
                new = {"ev_sun_mode": rnd.choice(["standard", "pure", "hybrid"]), "ev_sun_all_modes": rnd.random() < .5} \
                    if what == "sun_mode" else {"battery_charges_car": rnd.random() < .5, "max_charge_w": rnd.choice([1000, 2000])}
                hass.config_entries.async_update_subentry(h.entry, sub, data={**h.entry.subentries[sub.subentry_id].data, **(value := new)})
                await hass.async_block_till_done()
                if h.entry.runtime_data is not rt:
                    watch()
            elif what == "load":
                h.load = value = rnd.choice([-5000.0, -2500.0, -800.0, 500.0, 3500.0])
            elif what == "active":
                await rt.async_set_active(False)
                await h.run(5)
                await rt.async_set_active(True)
            done.append((what, value))
            await h.run(rnd.choice([0, 2, 15]))
        start = len(h.grid)
        await h.run(200)
        assert not failures, (done, failures)
        assert h.longest_over(25.0, start) <= 9, (done, [round(g / V, 1) for g in h.grid[start:]])
        writes = len(h.writes)
        amps = [list(h.amps)]
        for _ in range(60):
            await h.run(1)
            amps.append(list(h.amps))
        for i, ch in enumerate(h.rt.chargers.values()):
            assert ch.mode != "off" and not ch.paused or h.amps[i] == 0, (done, h.amps)
            assert sum(a[i] != b[i] for a, b in zip(amps, amps[1:])) <= 4, (done, i, amps)
        assert len([w for w in h.writes[writes:] if w[0] != "number.bat_setpoint"]) <= 8, done
        assert max(h.grid[-60:]) <= 25.5 * V, done
        json.dumps(plan_payload(h.rt))
