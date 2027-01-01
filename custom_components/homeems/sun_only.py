"""Devices HomeEMS takes only while there is solar surplus.

The rest of the time such a device is left alone. When the surplus has lasted long enough, HomeEMS remembers how it
found the device (on or off, its mode, its setpoint), switches it on and gives it the surplus setpoint, or the setpoint it
had with some degrees added (then a device that is off stays off: it has no value to add to). When the surplus is gone
the device gets back what it had. What somebody changes by hand meanwhile stays: HomeEMS lets go of the device and leaves
it alone until the next surplus.

``held`` (kept over a restart):

* ``on`` / ``mode`` / ``temp``: as found (``temp`` may only be known once the device is on);
* ``want``: a device on a switch: what HomeEMS set it to; ``mode_set``: the mode it was switched on in;
  ``set``: the setpoint HomeEMS wrote; ``over``: the one it showed then; ``shown``: what the device made of it (its
  own rounding); ``set_done``: the setpoint was looked at;
* ``t``: taken since; ``sent``: the last command; ``back``: giving back since; ``tries``: how often.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING

from .adapters.flexload import HvacModeUnsupported
from .const import CONF_MIN_OFF_MIN, CONF_MIN_ON_MIN, DEFAULTS, KIND_COOLING
from .core.flexload import LEVEL_FREE, LEVEL_LEGIONELLA, LEVEL_SURPLUS, SwitchInputs, switch_decision

from .parts.common import shown_for

if TYPE_CHECKING:
    from .runtime import HomeEMSRuntime
    from .parts.common import FlexRuntime

_LOGGER = logging.getLogger(__name__)

CONFIRM_S = 120.0  # a device shows a command within this; after it a difference is by hand
RETRY_S = 60.0  # between two tries to give back (or after a refused command)
BACK_TRIES = 5
SAME = 0.05  # setpoints closer than this are the same


def _minutes(load: FlexRuntime, key: str) -> float:
    return float(load.conf.get(key) or DEFAULTS.get(key) or 0) * 60


class SunOnly:
    def __init__(self, rt: HomeEMSRuntime) -> None:
        self.rt = rt

    async def control(self, now: float, load: FlexRuntime, sun: bool) -> None:
        a = load.adapter
        on = a.is_on()
        if a.is_switch and on is not None and on != load.sw.on:
            load.sw.on, load.sw.changed_t = on, now
        settings = load.settings()
        goal, _why = load.sun_goal()
        may = self.rt.active and load.enabled and load.sun_only
        if not sun:
            load.sun_skip = False
        if load.held is None:
            would = sun and load.enabled and load.sun_only and not load.sun_skip
            load.level = LEVEL_SURPLUS if would and not may else LEVEL_FREE  # not active: what it would do
            load.reason, load.target = load.level, None
            if would and may:
                await self._take(now, load, goal)
        elif a.available():
            self._see_setpoint(now, load)
            if not (sun and may) or load.held.get("back"):
                await self._give_back(now, load, may)
            elif self._by_hand(now, load):
                _LOGGER.info("%s was changed by hand: left alone until the next solar surplus", load.name)
                load.sun_skip = True
                if "setpoint" in self._left(load):
                    await self._give_back(now, load, may)  # switched off by hand: our setpoint still goes back
                else:
                    self._let_go(load)
            else:
                await self._hold(now, load, settings, goal)
        if load.held is not None:
            load.level = LEVEL_LEGIONELLA if load.hot_run else LEVEL_SURPLUS
            load.target = goal
            if load.reason in (LEVEL_FREE, LEVEL_SURPLUS):
                load.reason = load.level

    # ------------------------------------------------------------- taking
    async def _take(self, now: float, load: FlexRuntime, goal: float | None) -> None:
        a = load.adapter
        if not a.available() or now - load.write_failed_t < RETRY_S:
            return
        if load.thermal and goal is None:
            load.reason = load.sun_goal()[1] or "no_comfort_temperature"
            return
        if load.shed_t is not None:
            load.reason = "no_room"
            return
        if not self.rt._load_takes_sun(load):
            return  # warm (or cool) enough already
        mode = a.hvac_state()
        found = {"on": a.is_on() if a.is_switch else None, "mode": mode, "temp": a.device_setpoint(), "want": None,
                 "mode_set": None, "set": None, "set_done": a.is_switch, "t": now, "sent": now}
        off = found["on"] is False if a.is_switch else mode == "off"
        if off and load.sun_offset and not load.hot_run:
            load.reason = "is_off"  # degrees added to a device that is off: it stays off
            return
        on_mode = None
        if not a.is_switch and mode is not None:
            st = self.rt.hass.states.get(a.entity)
            on_mode = a.on_mode(list(st.attributes.get("hvac_modes") or []))
            if a.entity.startswith("climate.") and mode not in ("off", on_mode, "auto", "heat_cool"):
                load.reason = "other_mode"  # in use for something else (an air conditioner that heats): left alone
                return
        if off:
            if a.is_switch and load.sw.changed_t and now - load.sw.changed_t < _minutes(load, CONF_MIN_OFF_MIN):
                load.reason = "min_off_time"
                return
        if not a.is_on() and not self.rt._load_fits(now, load):
            load.reason = "no_room"
            return
        load.held = found
        if off and not a.is_switch:
            if not await self._send(now, load, a.async_switch(True), starts=True):
                load.held = None
                return
            found["mode_set"] = on_mode or "on"
        self.rt._schedule_save()  # kept at once: a restart must not lose how it was found
        if a.is_switch or not off:
            await self._hold(now, load, load.settings(), goal)

    async def _hold(self, now: float, load: FlexRuntime, settings, goal: float | None) -> None:
        a, h = load.adapter, load.held
        load.reason = LEVEL_SURPLUS
        if a.is_switch:
            if h["on"]:
                return  # it was on already: never switched off for the sun
            want, reason = switch_decision(
                load.kind, load.sw, SwitchInputs(now, LEVEL_SURPLUS, a.temperature(), goal if load.thermal else None),
                _minutes(load, CONF_MIN_ON_MIN), _minutes(load, CONF_MIN_OFF_MIN), settings)
            load.reason = reason
            on = a.is_on()
            if on is None or want == on:
                return
            if h["want"] == want and now - h["sent"] < CONFIRM_S:
                return  # sent, not shown yet
            if want and not self.rt._load_fits(now, load):
                load.reason = "no_room"
                return
            if await self._send(now, load, a.async_switch(want), starts=want):
                h["want"] = want
                load.sw.on, load.sw.changed_t = want, now
                self.rt._schedule_save()
            return
        if h["set_done"] and not (load.hot_run and h["set"] != goal):  # a hot run may begin while it has the sun
            return
        if h["mode_set"] and a.hvac_state() == "off" and now - h["sent"] < CONFIRM_S:
            return  # switched on a moment ago: its setpoint shows once it is on
        current = a.device_setpoint()
        if current is None and now - h["sent"] < RETRY_S:
            return
        if h["temp"] is None:
            h["temp"] = current
        cooling = load.kind == KIND_COOLING
        further = current is None or (goal < current - SAME if cooling else goal > current + SAME)
        if further:  # never less than the device was set to
            if now - load.write_failed_t < RETRY_S or not await self._send(
                    now, load, a.async_set_temperature(goal, settings.min_temp, settings.max_temp), starts=True):
                return
            h["set"], h["over"], h["shown"] = goal, current, None
        h["set_done"] = True
        self.rt._schedule_save()

    async def _send(self, now: float, load: FlexRuntime, command, starts: bool = False) -> bool:
        pending = load.on_t
        if starts:
            load.on_t = now  # pending in the budget at once, also while a slow call is on its way
        try:
            await command
        except HvacModeUnsupported as err:
            load.reason = "hvac_mode_unsupported"
            self.rt._log_failure(f"hvac:{load.subentry_id}", f"Not switching {load.name} on: {err}")
        except asyncio.CancelledError:  # HomeEMS lets go while the call hangs: see _started
            load.write_failed_t = now
            raise
        except Exception as err:  # noqa: BLE001 - refused: tried again later
            _LOGGER.warning("%s refused a command: %s", load.name, err)
        else:
            if load.held is not None:
                load.held["sent"] = now
            load.write_failed_t = 0.0
            return True
        load.on_t = pending
        load.write_failed_t = now
        return False

    # ------------------------------------------------------------- by hand
    def _by_hand(self, now: float, load: FlexRuntime) -> bool:
        a, h = load.adapter, load.held
        if now - h["sent"] <= CONFIRM_S:
            return False
        if a.is_switch:
            wanted = True if h["on"] else h["want"]
            return wanted is not None and a.is_on() is not None and a.is_on() != wanted
        mode = a.hvac_state()
        if h["mode_set"]:
            if mode == "off":
                return True
        elif mode != h["mode"]:
            return True
        return self._setpoint_changed(load)

    @staticmethod
    def _see_setpoint(now: float, load: FlexRuntime) -> None:
        h, current = load.held, load.adapter.device_setpoint()
        if h["set"] is not None and h.get("shown") is None and current is not None:
            h["shown"] = shown_for(h["set"], h.get("over"), current, now - h["sent"])

    @staticmethod
    def _setpoint_changed(load: FlexRuntime) -> bool:
        current, h = load.adapter.device_setpoint(), load.held
        return h["set"] is not None and current is not None \
            and all(v is None or abs(current - v) >= SAME for v in (h["set"], h.get("shown")))

    # ------------------------------------------------------------- giving back
    def _let_go(self, load: FlexRuntime) -> None:
        load.held = None
        load.level, load.reason, load.target = LEVEL_FREE, LEVEL_FREE, None
        self.rt._schedule_save()

    @staticmethod
    def _started(load: FlexRuntime) -> bool:
        """A device on a switch that was off and HomeEMS switched on, also when that command failed halfway (it timed
        out): the device may have carried it out all the same."""
        h = load.held
        return not h["on"] and (bool(h["want"]) or h["want"] is None and load.write_failed_t >= h["t"])

    def _left(self, load: FlexRuntime) -> list[str]:
        """What still is as HomeEMS set it, and so must go back (what somebody changed since stays)."""
        a, h = load.adapter, load.held
        if a.is_switch:
            return ["switch"] if self._started(load) and a.is_on() else []
        out, current = [], a.device_setpoint()
        if h["set"] is not None and h["temp"] is not None and abs(h["set"] - h["temp"]) >= SAME \
                and not self._setpoint_changed(load) and (current is None or abs(current - h["temp"]) >= SAME):
            out.append("setpoint")
        if h["mode_set"] and a.hvac_state() != "off":
            out.append("mode")
        return out

    async def _give_back(self, now: float, load: FlexRuntime, may: bool) -> None:
        h = load.held
        if not h.get("back"):
            if may and load.adapter.is_switch and h["want"] and not h["on"] and load.sw.on \
                    and now - load.sw.changed_t < _minutes(load, CONF_MIN_ON_MIN):
                load.reason = "min_on_time"
                return
            if self._shows(now, load) and not self._left(load):
                self._let_go(load)
                return
        elif not self._left(load):
            self._let_go(load)
            return
        elif now - h["back"] < RETRY_S:
            return
        elif h.get("tries", 0) >= BACK_TRIES:
            _LOGGER.warning("%s did not go back to how it was before the solar surplus", load.name)
            self._let_go(load)
            return
        h["back"], h["tries"] = now, h.get("tries", 0) + 1
        await self._put_back(now, load)
        self.rt._schedule_save()

    @staticmethod
    def _shows(now: float, load: FlexRuntime) -> bool:
        return now - load.held["sent"] > CONFIRM_S

    async def _put_back(self, now: float, load: FlexRuntime) -> bool:
        """False: the device refused (a part of) it."""
        a, h = load.adapter, load.held
        if a.is_switch:
            if self._started(load):
                if not await self._send(now, load, a.async_switch(False)):
                    return False
                load.sw.on, load.sw.changed_t = False, now
            return True
        # what somebody changed since stays; within the confirm time the device may still show the old value
        fresh = not self._shows(now, load)
        left, done = self._left(load), True
        if h["set"] is not None and h["temp"] is not None and (fresh or "setpoint" in left):
            # before the mode: some refuse it when off
            done = await self._send(now, load, a.async_set_temperature(h["temp"], exact=True))
        if h["mode_set"] and (fresh or "mode" in left):
            done = await self._send(now, load, a.async_set_mode(h["mode"])) and done
        return done

    async def make_room(self, now: float, load: FlexRuntime) -> None:
        """Back to how it was found at once: too much on the connection. Refused: tried again as after the surplus."""
        load.held["back"], load.held["tries"] = now, 1
        await self._put_back(now, load)

    async def release(self, load: FlexRuntime) -> None:
        """HomeEMS lets go (switched off, unloaded, Home Assistant stops): back at once."""
        if load.held is None or not load.adapter.available():
            return  # not reachable: kept, and given back when it is there again
        now = time.time()
        if await self._put_back(now, load):
            self._let_go(load)
            return
        load.held["back"], load.held["tries"] = now, 1  # refused: `control` goes on giving it back
        self.rt._schedule_save()

    async def meter_out(self, now: float, load: FlexRuntime) -> None:
        """The grid meter is out for longer than the sun may be gone: the surplus is not known any more."""
        if load.held is not None and load.adapter.available():
            await self._give_back(now, load, self.rt.active and load.enabled)
