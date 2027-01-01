"""An overloaded connection: heating, hot water and switched devices that HomeEMS set going itself make room again.

The chargers and the battery go first: they react on their own, and are given the time for it. What is left above the
main fuse after that is for the devices, the one that takes the most first. One at a time, since the meter must show
what it brought: a device's phase is not known. A device the user switched on is left alone, and so is an appliance's
run. A device that made room comes back once there has been room for it for a while on end.
"""

from __future__ import annotations

from functools import partial
import logging

from ..const import KIND_COOLING
from .common import OVERLOAD_CONFIRM_S, FlexRuntime

_LOGGER = logging.getLogger(__name__)

CONFIRM_S = 10.0  # above the fuse this long, with nothing else that can give way (a motor that starts is over sooner)
SETTLE_S = 15.0  # after one device: the meter must show it before the next one follows
STOPS_S = 3.0  # a device takes this long to go off: a reading from before then says nothing about it
READ_S = 60.0  # a slow meter's next reading is waited for this long (one that only tells changes may have none)
VAIN_TRIES, VAIN_S = 2, 3600.0  # switched off this often without any help for a phase: left on for it this long
CALM_S = 300.0  # room for the device this long on end before it comes back (a hob goes on and off all the time)
RETRY_S = 60.0  # a device that refused is passed over this long
MIN_W = 100.0  # a device that takes less brings nothing


class OverloadPart:
    """Devices that make room on an overloaded connection. A part of :class:`..runtime.HomeEMSRuntime`."""

    async def _guard_loads(self, now: float, grid_w: float, phase_i: list[float]) -> None:
        for load in self.loads.values():
            self._shed_calm(now, load)
        over_a, phase = self._overload(grid_w, phase_i)
        if over_a <= 0 or not self.active:
            self._over_since = self._shed_last = None
            return
        read = self._phase_read_t(phase)
        if self._over_since is None:
            self._over_since, self._over_read = now, read
        if now - self._over_since < self._others_react_s(now, phase, len(phase_i)) or now - self._shed_t < SETTLE_S:
            return
        if read <= self._over_read and now - self._over_since < READ_S:
            return  # one reading of a slow meter may be a short peak
        if read < self._shed_t + STOPS_S and now - self._shed_t < READ_S:
            return  # it does not show the last device yet
        self._shed_seen(now, phase, phase_i)
        found = [x for x in self.loads.values() if self._can_shed(now, x) and not self._in_vain(now, x, phase)]
        if not found:
            return
        load = max(found, key=lambda x: self._takes_w(now, x))
        self._shed_t = load.shed_try_t = now
        self._shed_last = (load, phase, phase_i[phase], self._takes_w(now, load) / self._voltage())
        await self._device_step(load.subentry_id, partial(self._shed, now, load), f"Making room with {load.name} failed")

    def _overload(self, grid_w: float, phase_i: list[float]) -> tuple[float, int]:
        """How far the connection is above the main fuse for certain (A), and on which phase. A phase that is not
        measured counts with its worst case elsewhere; no device is switched off for that guess: then only what all
        phases together must carry counts."""
        busiest = max(range(len(phase_i)), key=lambda p: phase_i[p], default=0)
        out = (grid_w / (self._voltage() * max(1, self.grid.phases)) - self.grid.fuse_a, busiest)
        for p, quality in enumerate(self.phase_quality):
            if quality in ("measured", "estimated"):
                out = max(out, (self._phase_import_a(p, phase_i, grid_w) - self.grid.fuse_a, p))
        return out

    def _phase_read_t(self, phase: int) -> float:
        """The moment the newest reading describes of the meter that tells about this phase."""
        known = phase < len(self.phase_quality) and self.phase_quality[phase] == "measured"
        meter = self.phase_channels[phase] if known and phase < len(self.phase_channels) else self.grid_channel
        return max((s.t - buf.delay for buf in (meter.accurate, meter.fast) if buf is not None and (s := buf.last())), default=0.0)

    def _takes_w(self, now: float, load: FlexRuntime) -> float:
        """What it takes now. A thermostat that does not tell whether it runs (and has no power meter) may take all."""
        quiet = not load.adapter.is_switch and load.adapter.is_on() is None and load.adapter.hvac_state() != "off"
        return self.load_power(load) if quiet else self._own_w(now, load)

    @staticmethod
    def _in_vain(now: float, load: FlexRuntime, phase: int) -> bool:
        tries, t = load.shed_vain.get(phase, (0, 0.0))
        return tries >= VAIN_TRIES and now - t < VAIN_S

    def _others_react_s(self, now: float, phase: int, phases: int) -> float:
        """How long the chargers and the battery on this phase are given to solve it."""
        wait = OVERLOAD_CONFIRM_S
        if self._charger_can_reduce(now, phase, phases):
            wait += max(ch.controller.config.response_s for ch in self.chargers.values()
                        if ch.connected and self._charger_on_phase(ch, phase, phases))
        bat = self.battery
        if bat is not None and bat.guard is not None and bat.mode != "off":
            r = bat.adapter.reading()
            here = (self.fleet.covers(phase, phases) if self.fleet is not None
                    else self._battery_three_phase(phases) or phase == self._battery_phase(phases))
            if here and r.soc is not None and r.soc > r.min_soc:
                wait += bat.guard.confirm_s
        return max(CONFIRM_S, wait)

    def _can_shed(self, now: float, load: FlexRuntime) -> bool:
        if not load.enabled or not load.adapter.available() or now - load.shed_try_t < RETRY_S \
                or load.adapter.is_on() is False or self._takes_w(now, load) < MIN_W:
            return False
        h = load.held
        if load.adapter.is_switch:
            # one of ours, or one that was sent off for room and still is on (the command got lost)
            return bool(h["want"] and not h["on"] if h is not None else load.ours and not load.by_user or load.shed_on)
        if h is not None:
            return bool(h["mode_set"] or h["set"] is not None)
        current = load.adapter.device_setpoint()
        return self._raised(load) and not (current is not None and load.by_hand(current))

    @staticmethod
    def _raised(load: FlexRuntime) -> bool:
        """HomeEMS set this thermostat further than it was found."""
        if load.restored or load.written_target is None or load.before_target is None:
            return False
        more = load.written_target - load.before_target
        return (-more if load.kind == KIND_COOLING else more) >= 0.05

    async def _shed(self, now: float, load: FlexRuntime) -> None:
        """The device makes room, also within its minimum on time: off, or the setpoint it was found with."""
        if load.held is not None:
            await self.sun_only.make_room(now, load)
        elif load.adapter.is_switch:
            await load.adapter.async_switch(False)
            load.sw.on, load.sw.changed_t, load.ours = False, now, False
        else:
            current = load.adapter.device_setpoint()
            await load.adapter.async_set_temperature(load.before_target, exact=True)
            load.written_target, load.last_write_t = load.before_target, now
            load.over_target, load.shown_target = current, None
        load.shed_t, load.shed_on, load.on_t, load.reason = now, load.adapter.is_switch, None, "no_room"
        if load.hot_run:
            load.legionella.stop()  # interrupted, not done: planned again
        _LOGGER.info("The connection is overloaded: %s makes room", load.name)
        self.request_replan()
        self._schedule_save()

    def _shed_seen(self, now: float, phase: int, phase_i: list[float]) -> None:
        """Still too much after the last device: when this (measured) phase did not go down with it, it is on another
        one. Then it need not wait for a calm time here, only for room as always. Something else may have started at
        the same moment, so it may be tried once more."""
        if self._shed_last is None:
            return
        load, p, before, own = self._shed_last
        self._shed_last = None
        if load.adapter.is_on() is not False or p != phase or len(phase_i) < 2 or self.phase_quality[phase] != "measured":
            return  # it did not go off, or runs on for a while (a heat pump): that says nothing
        if before - phase_i[phase] < own / 4:  # (one on three phases takes a third on each)
            load.shed_t = None
            tries, t = load.shed_vain.get(phase, (0, 0.0))
            load.shed_vain[phase] = (tries + 1 if now - t < VAIN_S else 1, now)
        else:
            load.shed_vain.pop(phase, None)

    def _shed_calm(self, now: float, load: FlexRuntime) -> None:
        """A device that made room may come back when there has been room for it for a while on end."""
        if load.adapter.is_switch and load.adapter.is_on() is False:
            load.shed_on = False
        if load.shed_t is None:
            return
        if load.adapter.is_switch and load.adapter.is_on() and not load.shed_on:
            load.shed_t = None  # it was off and somebody switched it on
        elif not self._load_fits(now, load):
            load.shed_t = now
        elif now - load.shed_t >= CALM_S:
            load.shed_t = None
