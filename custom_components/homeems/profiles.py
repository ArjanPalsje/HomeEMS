"""Profiles: settings put over the normal ones for a while (away, a holiday, a power cut expected).

One profile is active at a time, or none (normal). What a profile changes comes in two kinds:

* laid over: the battery's reserve, the value of solar power, the lower temperatures and "the car gives nothing back"
  only count while the profile is active; the settings themselves stay as they are;
* changed and put back: the modes, selling, the car's target and the devices left off. What was there before is kept
  (also over a restart) and comes back when the profile ends, except where the user changed it in the meantime.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
import logging
from typing import TYPE_CHECKING, Any

from .adapters import state_in
from .const import (
    CONF_NAME, CONF_PROFILE_BATTERY_MODE, CONF_PROFILE_EV_MODE, CONF_PROFILE_EV_TARGET, CONF_PROFILE_KIND,
    CONF_PROFILE_NO_V2X, CONF_PROFILE_PAUSE, CONF_PROFILE_RESERVE_SOC, CONF_PROFILE_SETBACK, CONF_PROFILE_SOLAR_VALUE,
    CONF_PROFILE_TRADING, CONF_PROFILE_TRIGGER, CONF_PROFILE_TRIGGER_STATES, GOAL_FIXED, PROFILE_NORMAL, SUBENTRY_PROFILE,
    TARGET_PERCENT,
)
from .core.autoconf import config_signature

if TYPE_CHECKING:
    from .runtime import HomeEMSRuntime

_LOGGER = logging.getLogger(__name__)

_NONE = object()


class ProfileManager:
    def __init__(self, rt: HomeEMSRuntime, subentries: Mapping[str, Any]) -> None:
        self.rt = rt
        self.profiles: dict[str, dict[str, Any]] = {}  # subentry id -> its settings
        self.names: dict[str, str] = {}
        taken = {PROFILE_NORMAL}
        for sub in subentries.values():
            if sub.subentry_type != SUBENTRY_PROFILE:
                continue
            name = base = str(sub.data.get(CONF_NAME) or sub.title)
            n = 2
            while name.lower() in taken:  # two of the same name: told apart in the list
                name, n = f"{base} ({n})", n + 1
            taken.add(name.lower())
            self.profiles[sub.subentry_id] = dict(sub.data)
            self.names[sub.subentry_id] = name
        self.active: str | None = None
        self.by_trigger = False  # its entity switched it on
        self.saved: dict[str, list] = {}  # what it changed: key -> [before, applied]
        self._sig: str | None = None  # the settings it was applied with (None while that is not done)
        self._trig: dict[str, bool] = {}  # per profile: its entity at the last look
        self._failed: dict[str, bool] = {}  # per profile: what its entity asked that failed, to be tried again
        self._pending: str | None = None  # to apply at the start (restored)
        self._lock = asyncio.Lock()  # one change at a time: a thermostat given back can take long to answer

    # ------------------------------------------------------------- what counts now
    @property
    def conf(self) -> dict[str, Any]:
        return self.profiles.get(self.active or "", {})

    @property
    def options(self) -> list[str]:
        return [PROFILE_NORMAL, *self.names.values()]

    @property
    def current(self) -> str:
        return self.names.get(self.active or "", PROFILE_NORMAL)

    @property
    def solar_value(self) -> str | None:
        return self.conf.get(CONF_PROFILE_SOLAR_VALUE)

    @property
    def no_v2x(self) -> bool:
        return bool(self.conf.get(CONF_PROFILE_NO_V2X))

    def info(self) -> dict | None:
        """For the dashboard; None without profiles."""
        if not self.profiles:
            return None
        return {"active": self.active, "by_trigger": self.by_trigger,
                "list": [{"id": sid, "name": self.names[sid], "kind": c.get(CONF_PROFILE_KIND, "custom"),
                          "trigger": c.get(CONF_PROFILE_TRIGGER)} for sid, c in self.profiles.items()]}

    # ------------------------------------------------------------- choosing
    async def async_select(self, option: str) -> None:
        """By name, as the select shows it."""
        sid = next((k for k, v in self.names.items() if v == option), None)
        if sid is None and option != PROFILE_NORMAL:
            raise ValueError("unknown_profile")
        await self.async_activate(sid)

    async def async_activate(self, sid: str | None, by_trigger: bool = False) -> None:
        if sid is not None and sid not in self.profiles:
            raise ValueError("unknown_profile")
        if not by_trigger:  # the last word is the user's: what an entity asked before and failed is not tried again
            self._trig.update(self._failed)
            self._failed.clear()
        async with self._lock:
            if sid == self.active and self._sig == self._signature(sid):  # else it failed halfway: once more
                self.by_trigger = self.by_trigger and by_trigger  # chosen by hand: it stays when its entity goes off
                self.rt._schedule_save()
                return
            await self._change(sid, by_trigger and sid is not None)
            _LOGGER.info("Profile: %s", self.current)

    async def _change(self, sid: str | None, by_trigger: bool) -> None:
        self._sig = None
        await self._put_back()
        self.active, self.by_trigger = sid, by_trigger
        await self._apply()
        self._sig = self._signature(sid)
        self._pending = None
        self._done()

    async def async_step(self) -> None:
        """Each control step, beside the control: the entities that switch a profile on and off (only their changes
        count)."""
        if self._pending is not None:  # restored with other settings than it was applied with
            async with self._lock:
                if self._pending is not None:  # not chosen by hand meanwhile
                    await self._change(self.active, self.by_trigger)
        for sid, c in self.profiles.items():
            now = state_in(self.rt.hass, c.get(CONF_PROFILE_TRIGGER), c.get(CONF_PROFILE_TRIGGER_STATES))
            if now is None:
                continue  # none, or unavailable: nothing changes
            try:
                if now and not self._trig.get(sid):
                    await self.async_activate(sid, by_trigger=True)
                elif not now and self.active == sid and self.by_trigger:  # also when switching it on failed halfway
                    await self.async_activate(None, by_trigger=True)
            except Exception:
                self._failed[sid] = now
                raise
            self._failed.pop(sid, None)
            self._trig[sid] = now  # only now: one that failed is tried again

    # ------------------------------------------------------------- applying
    def _signature(self, sid: str | None) -> str | None:
        c = self.profiles.get(sid or "")
        if c is None:
            return None
        return config_signature(*(repr(c.get(k)) for k in (
            CONF_PROFILE_BATTERY_MODE, CONF_PROFILE_TRADING, CONF_PROFILE_EV_MODE, CONF_PROFILE_EV_TARGET, CONF_PROFILE_PAUSE)))

    def _wanted(self) -> dict[str, Any]:
        """What the active profile changes (and puts back later)."""
        c, rt = self.conf, self.rt
        out: dict[str, Any] = {}
        if rt.battery is not None:
            if c.get(CONF_PROFILE_BATTERY_MODE):
                out["battery:mode"] = c[CONF_PROFILE_BATTERY_MODE]
            if c.get(CONF_PROFILE_TRADING):
                out["battery:trading"] = c[CONF_PROFILE_TRADING] == "on"
        for sid in rt.chargers:
            out.update(self._wanted_charger(sid))
        for sid in c.get(CONF_PROFILE_PAUSE) or []:
            if sid in rt.loads:
                out[f"load:{sid}:enabled"] = False
            elif sid in rt.appliances:
                out[f"appliance:{sid}:auto_schedule"] = False
        return out

    def _wanted_charger(self, sid: str) -> dict[str, Any]:
        c = self.conf
        out: dict[str, Any] = {}
        if c.get(CONF_PROFILE_EV_MODE):
            out[f"charger:{sid}:mode"] = c[CONF_PROFILE_EV_MODE]
        if c.get(CONF_PROFILE_EV_TARGET):  # as a percentage, also at a charger that follows a calendar
            out[f"charger:{sid}:target_soc"] = float(c[CONF_PROFILE_EV_TARGET])
            out[f"charger:{sid}:target_unit"] = TARGET_PERCENT
            out[f"charger:{sid}:goal_source"] = GOAL_FIXED
        return out

    def _get(self, key: str) -> Any:
        rt, parts = self.rt, key.split(":")
        if parts[0] == "battery":
            return getattr(rt.battery, parts[1]) if rt.battery is not None else _NONE
        group = {"charger": rt.chargers, "load": rt.loads, "appliance": rt.appliances}[parts[0]]
        dev = group.get(parts[1])
        return getattr(dev, parts[2]) if dev is not None else _NONE

    async def _set(self, key: str, value: Any) -> None:
        rt, parts = self.rt, key.split(":")
        if parts[0] == "battery":
            if parts[1] == "mode":
                rt.set_battery_mode(value)
            else:
                rt.set_battery_trading(bool(value))
        elif parts[0] == "charger":
            rt.set_charger_value(parts[1], parts[2], value)
        elif parts[0] == "load":
            await rt.async_update_load(parts[1], **{parts[2]: value})
        else:
            rt.update_appliance(parts[1], **{parts[2]: value})

    async def _apply(self) -> None:
        self._overlay()
        for key, value in self._wanted().items():
            before = self._get(key)
            if before is _NONE:
                continue
            self.saved[key] = [before, value]
            if before != value:
                await self._set(key, value)

    async def _put_back(self) -> None:
        while self.saved:  # also what is added while a device answers: another car at a charger
            key = next(iter(self.saved))
            before, applied = self.saved[key]
            try:
                if self._get(key) == applied and before != applied:  # else changed by the user meanwhile: that stays
                    await self._set(key, before)
            except Exception:  # noqa: BLE001 - one that cannot be put back must not hold the others, nor the next profile
                _LOGGER.exception("Putting back %s after a profile failed", key)
            self.saved.pop(key, None)  # only now: ended here, the next start still knows it

    def _overlay(self) -> None:
        c, rt = self.conf, self.rt
        if rt.battery is not None:
            reserve = c.get(CONF_PROFILE_RESERVE_SOC)
            rt.battery.adapter.reserve_soc = float(reserve) if reserve is not None else 0.0
        for load in rt.loads.values():
            load.setback = float(c.get(CONF_PROFILE_SETBACK) or 0.0)

    def _done(self) -> None:
        self.rt.request_replan()
        self.rt._schedule_save()
        self.rt._notify()

    # ------------------------------------------------------------- another car at a charger
    # The profile's values lie over whatever the charger has: they are taken off before the car's own values are kept,
    # and put on again over those of the next car.
    def charger_off(self, sid: str) -> None:
        for key in [k for k in self.saved if k.startswith(f"charger:{sid}:")]:
            before, applied = self.saved.pop(key)
            if self._get(key) == applied:
                self.rt.set_charger_value(sid, key.split(":")[2], before)

    def charger_on(self, sid: str) -> None:
        for key, value in self._wanted_charger(sid).items() if self.active else ():
            self.saved[key] = [self._get(key), value]
            self.rt.set_charger_value(sid, key.split(":")[2], value)

    # ------------------------------------------------------------- storage
    def to_dict(self) -> dict:
        return {"active": self.active, "by_trigger": self.by_trigger, "saved": self.saved, "sig": self._sig,
                "trig": self._trig}

    def restore(self, data: dict | None) -> None:
        """After the devices' own values were restored (they hold what the profile made of them)."""
        data = data or {}
        self.saved = {k: list(v) for k, v in (data.get("saved") or {}).items()
                      if isinstance(v, (list, tuple)) and len(v) == 2 and k.count(":") in (1, 2)}
        self._trig = {k: bool(v) for k, v in (data.get("trig") or {}).items() if k in self.profiles}
        sid = data.get("active")
        self.active = sid if sid in self.profiles else None
        self.by_trigger = bool(data.get("by_trigger")) and self.active is not None
        self._sig = self._signature(self.active)
        self._overlay()
        if (sid and self.active is None) or (self.active and self._sig != data.get("sig")):
            self._pending = "changed"  # removed, changed, or ended halfway: put back, and applied anew
            self._sig = None
