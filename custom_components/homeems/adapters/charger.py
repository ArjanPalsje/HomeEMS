"""EV charger adapter (generic: current ``number`` + optional enable entity).

The enable entity may be a ``switch``/``input_boolean`` (on/off) or a
``select`` with configurable on/off options (e.g. go-e "force state").
Current writes are rate-limited because many chargers store the value in
flash memory.
"""

from __future__ import annotations

from functools import partial
import logging
import math
import re
import time
from typing import Any

from homeassistant.core import HomeAssistant

from ..const import (
    CONF_CHARGER_ENERGY, CONF_CHARGER_PHASES, CONF_CHARGER_POWER, CONF_CONNECTED_ENTITY, CONF_CONNECTED_STATES, CONF_CURRENT_ENTITY,
    CONF_CURRENT_WRITE_INTERVAL_S, CONF_ENABLE_ENTITY, CONF_ENABLE_INVERT, CONF_ENABLE_OFF, CONF_ENABLE_ON, CONF_EV_SOC_ENTITY, DEFAULTS,
    CONF_PAUSE_BY_CURRENT, CONF_PHASE_ENTITY, CONF_PHASE_MANY, CONF_PHASE_ONE, CONF_V2X_INVERT, CONF_V2X_MODE, CONF_V2X_OPTION_CHARGE,
    CONF_V2X_OPTION_DISCHARGE, CONF_V2X_OPTION_ENTITY, CONF_V2X_POWER, CONF_V2X_SETPOINT, V2X_OFF,
)
from . import set_value_call, call_service, as_float, domain_of, read, reported_at, state_in, state_value

_LOGGER = logging.getLogger(__name__)


CHARGING_W = 200.0  # above this the charger is charging a car
# a pause sent and shown, yet the car still charges this long after it: the charger let go of the pause (go-e: a tag
# presented, its "simulate unplugging" after plugging in again) or the state shown is not its own any more: send it again
PAUSE_RESEND_S = 30.0
V2X_WRITE_S = 10.0  # between two discharge powers sent (going down: a third of it)
V2X_DELTA_W = 50.0  # a smaller change is not sent
RESEND_S = 10.0  # a switch that does not show what was sent (a slow charger, one that refuses): again after this long,
RESEND_MAX_S = 300.0  # ... twice as long each time, up to this
RESUME_RETRIES = 3  # a resume shown but no charging: sent again this often (then the car is taken as full or waiting)
# car states that mean no car is plugged in, of the common charger integrations (lower case, without separators)
NOT_CONNECTED = {"idle", "available", "disconnected", "notconnected", "unplugged", "nocar", "nocarconnected",
                 "nocarplugged", "carnotconnected", "standby", "disconnectednocar", "free", "notplugged", "statea",
                 "a", "a1", "a2"}  # the letters of IEC 61851: A is no car


def _normal(value: str) -> str:
    return "".join(ch for ch in value.lower() if ch.isalnum())


def _amps(option: str) -> float | None:
    """The current in an option of a select: 16 of ``16``, ``16 A`` or ``16A``."""
    m = re.match(r"\s*(\d+(?:[.,]\d+)?)\s*A?\s*$", str(option), re.IGNORECASE)
    return float(m.group(1).replace(",", ".")) if m else None


class ChargerAdapter:
    def __init__(self, hass: HomeAssistant, conf: dict[str, Any]) -> None:
        self.hass = hass
        self.conf = {**DEFAULTS, **conf}
        self._last_current: float | None = None
        self._last_enabled: bool | None = None
        self._warned_no_pause = False
        self._last_write_t = -1e9
        self._calls = 0  # device calls made: tells a real write from "nothing to send"
        self.deferred = False  # the last asked current was held back by the write interval (nothing refused it)
        self.last_command: tuple[bool, float] | None = None  # the last start (True) or pause sent, and when
        self._enabled_sent_t = 0.0  # when the on/off entity was last written (monotonic)
        self._once_more = False  # the next pause is a repeated one (``plugged_in``)
        self._pause_resends = 0  # pauses sent again while it went on charging (logged once)
        self._refused = 0  # sent again while the entity went on showing the other state
        self._resume_resends = 0  # resumes sent again while it did not start
        self._written: float | None = None  # what the setting made of the last current (a list, a number with steps)
        self.last_error: str | None = None
        self.watts_per_amp = 230.0 * int(self.conf.get(CONF_CHARGER_PHASES) or 1)  # for a setting in W (the control keeps it)

        self.v2x = (self.conf.get(CONF_V2X_MODE) or V2X_OFF) != V2X_OFF
        self.discharging = False  # the car was asked to give power, and not (confirmed) stopped since
        self._given_w: float | None = None  # the discharge power sent last
        self._given_t = -1e9

    def entities(self) -> list[str]:
        keys = (CONF_CURRENT_ENTITY, CONF_ENABLE_ENTITY, CONF_CHARGER_POWER, CONF_CHARGER_ENERGY,
                CONF_CONNECTED_ENTITY, CONF_EV_SOC_ENTITY, CONF_PHASE_ENTITY,
                *((CONF_V2X_SETPOINT, CONF_V2X_OPTION_ENTITY, CONF_V2X_POWER) if self.v2x else ()))
        return [self.conf[k] for k in keys if self.conf.get(k)]

    def connected(self) -> bool:
        """Vehicle plugged in. Without a connection sensor a car is assumed present."""
        entity = self.conf.get(CONF_CONNECTED_ENTITY)
        if not entity:
            return True
        power = self.power_w()
        if power is not None and (power > CHARGING_W or (self.v2x and power < -CHARGING_W)):
            return True  # it charges: a car is plugged in, whatever the connection sensor says
        states = [s for s in (self.conf.get(CONF_CONNECTED_STATES) or []) if str(s).strip()]
        if states:
            return bool(state_in(self.hass, entity, states))
        st = self.hass.states.get(entity)
        if st is None:
            return False
        value = st.state.strip().lower()
        if value in ("on", "off", "true", "false", "unavailable", "unknown", ""):
            return value in ("on", "true")
        # a text state (a car state sensor) and no connected states set: plugged in unless it says otherwise
        return _normal(value) not in NOT_CONNECTED

    def _gone(self, keys: tuple[str, ...]) -> bool:
        """Every one of these entities that is set is unavailable (and there is one). A helper or a script always has
        a state: it tells nothing about the charger."""
        ids = [e for k in keys if (e := self.conf.get(k)) and domain_of(e) != "script" and not domain_of(e).startswith("input_")]
        states = [self.hass.states.get(e) for e in ids]
        return any(s is not None and s.state == "unavailable" for s in states) and all(
            s is None or s.state in ("unavailable", "unknown") for s in states)

    def reachable(self) -> bool:
        """The charger answers: not while all it has is unavailable (off the network, no power)."""
        return not self._gone((CONF_CURRENT_ENTITY, CONF_ENABLE_ENTITY, CONF_CHARGER_POWER, CONF_CONNECTED_ENTITY))

    def writable(self) -> bool:
        """A command can still be given: one of the settings that steer it is there (a helper or a script always)."""
        ids = [e for k in (CONF_CURRENT_ENTITY, CONF_ENABLE_ENTITY) if (e := self.conf.get(k))]
        return any((s := self.hass.states.get(e)) is not None and s.state != "unavailable" for e in ids)

    def connection_known(self) -> bool:
        """Whether it is known if a car is plugged in: not while the connection sensor is unavailable (a charger that
        drops off the network says nothing about the cable)."""
        entity = self.conf.get(CONF_CONNECTED_ENTITY)
        if not entity:
            return True
        power = self.power_w()
        if power is not None and power > CHARGING_W:
            return True
        st = self.hass.states.get(entity)
        return st is not None and st.state.strip().lower() not in ("unavailable", "unknown", "")

    def power_w(self) -> float | None:
        """The charger's power; below zero while the car gives power back (where that is set up)."""
        power = read(self.hass, self.conf.get(CONF_CHARGER_POWER), "power")
        if self.v2x and self.conf.get(CONF_V2X_POWER):
            given = abs(read(self.hass, self.conf[CONF_V2X_POWER], "power") or 0.0)
            if given > 20 and (power is None or power >= 0):
                return -given  # a sensor of its own (the charging sensor may show the same power, without a sign)
        return power

    def energy_kwh(self) -> float | None:
        return read(self.hass, self.conf.get(CONF_CHARGER_ENERGY), "energy")

    def soc(self) -> tuple[float | None, float | None]:
        entity = self.conf.get(CONF_EV_SOC_ENTITY)
        if not entity:
            return None, None
        state = self.hass.states.get(entity)
        return read(self.hass, entity), reported_at(state)

    def current_setting(self) -> float | None:
        entity = self.conf.get(CONF_CURRENT_ENTITY)
        state = self.hass.states.get(entity or "")
        if state is None:
            return None
        if domain_of(entity) in ("select", "input_select"):
            return _amps(state.state)
        value = state_value(state)
        return value / self._scale() if value is not None else None

    async def _call(self, domain: str, service: str, data: dict, command: bool | None = None) -> None:
        """``command``: this is a start (True) or a pause."""
        self._calls += 1
        if command is not None:
            self.last_command = (command, time.time())
        await call_service(self.hass, domain, service, data, blocking=True)

    def _enabled_now(self) -> bool | None:
        """What the enable entity shows now (None: unknown)."""
        entity = self.conf.get(CONF_ENABLE_ENTITY)
        state = self.hass.states.get(entity or "")
        if state is None or state.state in ("unavailable", "unknown"):
            return None
        if domain_of(entity) in ("select", "input_select"):
            on, off = self.conf.get(CONF_ENABLE_ON), self.conf.get(CONF_ENABLE_OFF)
            return True if state.state == on else False if state.state == off else None
        return (state.state == "on") != bool(self.conf.get(CONF_ENABLE_INVERT))

    def _shows_neither(self) -> bool:
        """The select shows a choice of its own that is neither on nor off (go-e: "neutral", which it goes back to an
        hour after the car left): not paused, a car plugged in now starts by itself."""
        entity = self.conf.get(CONF_ENABLE_ENTITY)
        state = self.hass.states.get(entity or "")
        if state is None or domain_of(entity) not in ("select", "input_select"):
            return False
        options, off = state.attributes.get("options") or [], self.conf.get(CONF_ENABLE_OFF)
        return off in options and state.state in options and state.state not in (off, self.conf.get(CONF_ENABLE_ON))

    def plugged_in(self) -> None:
        """A car comes: what was sent before is sent once more. A charger with a choice of its own beside on and off
        (go-e: "neutral") may have let go of the pause while nobody was there, without its entity telling; the car
        then starts by itself."""
        entity = self.conf.get(CONF_ENABLE_ENTITY)
        state = self.hass.states.get(entity or "")
        if state is None or domain_of(entity) not in ("select", "input_select"):
            return
        ours = {self.conf.get(CONF_ENABLE_ON), self.conf.get(CONF_ENABLE_OFF)}
        if any(o not in ours for o in state.attributes.get("options") or []):
            self._once_more = self._last_enabled is False
            self._last_enabled = None
            self._last_write_t = -1e9  # at once: held back by the time between two writes it comes too late

    def _turn(self, enabled: bool) -> str:
        """The action on the switch: the other way round for one that pauses."""
        return "turn_on" if enabled != bool(self.conf.get(CONF_ENABLE_INVERT)) else "turn_off"

    async def _set_enabled(self, enabled: bool) -> None:
        entity = self.conf.get(CONF_ENABLE_ENTITY)
        if not entity:
            return
        shown = self._enabled_now()
        if shown is None and not enabled and self._shows_neither():
            # sent again before a car comes: one that starts by itself and is stopped seconds later can lose its
            # card (go-e ends the session), and then does not charge when the plan wants it to
            shown = True
        now = time.monotonic()
        # sent before and the charger shows it (or cannot say): nothing to do; after a reboot, the maker's app or a
        # schedule it shows something else: send it again. A pause it shows while the car goes on charging is not
        # taken (the state shown is stale, or the charger let go of it): send it again, now and then
        power = self.power_w()
        charging = power is not None and power > CHARGING_W
        due = now - self._enabled_sent_t >= PAUSE_RESEND_S
        if self._last_enabled != enabled:
            self._pause_resends = self._resume_resends = 0  # a new command: its own tries
        if not enabled and not charging:
            self._pause_resends = 0  # stopped: the pause holds
        ignored = not enabled and charging and due
        # the other way round (a resume shown, the charger still holding the pause it had): a few times, since a
        # full car, or one waiting for its own timer, does not charge either
        stalled = (enabled and power is not None and not charging and due and self._resume_resends < RESUME_RETRIES)
        if self._last_enabled == enabled and shown in (None, enabled):
            self._refused = 0
            if not (ignored or stalled):
                return
        elif self._last_enabled == enabled:
            if now - self._enabled_sent_t < min(RESEND_MAX_S, RESEND_S * 2 ** self._refused) and self._refused:
                return  # sent a moment ago: a charger that starts a session takes its time, or refuses it
            self._refused = min(10, self._refused + 1)
        else:
            self._refused = 0
        if self._last_enabled == enabled and ignored:
            self._pause_resends += 1
            if self._pause_resends == 1:
                _LOGGER.warning("%s shows the pause but the car charges at %.0f W: the pause is sent again",
                                entity, power)
        elif self._last_enabled == enabled and stalled:
            self._resume_resends += 1
        domain = domain_of(entity)
        if domain in ("select", "input_select"):
            option = self.conf.get(CONF_ENABLE_ON if enabled else CONF_ENABLE_OFF)
            if option:
                await self._call(domain, "select_option", {"entity_id": entity, "option": option}, enabled)
        else:
            await self._call("homeassistant", self._turn(enabled), {"entity_id": entity}, enabled)
        self._last_enabled = enabled
        if enabled or not self._once_more:  # the pause repeated as a car came does not hold back the next one
            self._enabled_sent_t = now
        self._once_more = False

    @property
    def pause_ignored(self) -> bool:
        """The pause was sent again and again, and the car still charges: the charger does not take it."""
        return self._pause_resends >= 2

    async def async_apply(self, amps: float, force: bool = False) -> bool:
        """Set the current; 0 A pauses charging (via the enable entity when present). False: not sent, refused
        (``last_error``) or held back by the write interval (``deferred``: ask again, it goes out a moment later)."""
        now, calls = time.monotonic(), self._calls
        interval = float(self.conf.get(CONF_CURRENT_WRITE_INTERVAL_S) or 0)
        decreasing = self._last_current is not None and amps < self._last_current
        self.deferred = not force and not decreasing and now - self._last_write_t < interval
        if self.deferred:
            return False
        try:
            if amps <= 0:
                if self.conf.get(CONF_ENABLE_ENTITY) and not self._pauses_by_current():
                    await self._set_enabled(False)
                    self._last_current = 0.0
                else:
                    # no way to pause: as little as the current setting allows (0 A, or its minimum)
                    lowest = self._lowest_current()
                    shown = self.current_setting()
                    # also when it shows another current again (a reboot, its app): the lowest again
                    if self._last_current != lowest or (shown is not None and abs(shown - lowest) >= 1.0):
                        await self._write_current(lowest, False if lowest <= 0 else None)
                    self._last_current = lowest
            else:
                shown = self.current_setting()
                # the charger may have gone back to another current (a reboot, its app): then send it again
                if self._last_current != amps or (
                        shown is not None and abs(shown - (amps if self._written is None else self._written)) >= 1.0):
                    await self._write_current(amps, True if self._last_current == 0 and self._pauses_by_current() else None)
                    self._last_current = amps
                await self._v2x_option(False)
                await self._set_enabled(True)
        except Exception as err:  # noqa: BLE001 - any refusal (input_number raises vol.Invalid): try again later
            self.last_error = str(err)
            _LOGGER.warning("Writing charger current failed: %s", err)
            return False
        self.last_error = None
        if self._calls != calls:  # only what really went out counts for the interval between writes
            self._last_write_t = now
        return True

    # ------------------------------------------------------------- the car gives power
    def _v2x_scale(self, watts_per_amp: float) -> float:
        """What a watt is in the unit of the discharge setting (W, kW, or A on the charger's phases)."""
        state = self.hass.states.get(self.conf.get(CONF_V2X_SETPOINT) or "")
        unit = str(state.attributes.get("unit_of_measurement") or "").strip() if state is not None else ""
        return {"kW": 0.001, "A": 1 / watts_per_amp, "mA": 1000 / watts_per_amp}.get(unit, 1.0)

    def _v2x_range(self) -> tuple[float | None, float | None, float | None]:
        """The lowest and highest discharge the setting takes, and its step, in its own unit (without sign)."""
        state = self.hass.states.get(self.conf.get(CONF_V2X_SETPOINT) or "")
        if state is None or state.domain == "script":
            return None, None, None
        lo, hi, step = (as_float(state.attributes.get(k)) for k in ("min", "max", "step"))
        if self.conf.get(CONF_V2X_INVERT):
            lo, hi = (-hi if hi is not None else None), (-lo if lo is not None else None)
        return (max(0.0, lo) if lo is not None else None), hi, step

    def discharge_step(self, watts: float, watts_per_amp: float) -> float:
        """The discharge power the setting can really be given: a whole step at or below the ask; 0 below its least."""
        scale = self._v2x_scale(watts_per_amp)
        lo, hi, step = self._v2x_range()
        value = watts * scale
        value = min(value, hi) if hi is not None else value
        if step and step > 0:
            value = math.floor(value / step + 1e-9) * step
        if value <= 0 or (lo and value < lo - 1e-9):
            return 0.0
        return value / scale

    async def _v2x_write(self, watts: float, watts_per_amp: float) -> None:
        value = watts * self._v2x_scale(watts_per_amp)
        lo, _hi, _step = self._v2x_range()
        value = round(max(value, lo or 0.0), 3)
        await self._call(*set_value_call(self.conf[CONF_V2X_SETPOINT], -value if self.conf.get(CONF_V2X_INVERT) else value))

    async def _v2x_option(self, give: bool) -> None:
        """The select that chooses charging or giving, when there is one and it shows the other."""
        entity = self.conf.get(CONF_V2X_OPTION_ENTITY)
        option = self.conf.get(CONF_V2X_OPTION_DISCHARGE if give else CONF_V2X_OPTION_CHARGE)
        if not self.v2x or not entity or not option:
            return
        state = self.hass.states.get(entity)
        if state is None or state.state != option:
            await self._call(domain_of(entity), "select_option", {"entity_id": entity, "option": option})

    async def async_discharge(self, watts: float, watts_per_amp: float) -> bool:
        """The car gives this power: the direction, the power, then on. Sent again when it changes."""
        now = time.monotonic()
        last = self._given_w
        self.discharging = True
        if last is not None:
            if abs(watts - last) < V2X_DELTA_W and self._enabled_now() is not False:
                return True
            if now - self._given_t < (V2X_WRITE_S if watts > last else V2X_WRITE_S / 3):
                return True
        try:
            await self._v2x_option(True)
            await self._v2x_write(watts, watts_per_amp)
            if self.conf.get(CONF_ENABLE_ENTITY) and self._enabled_now() is not True:
                await self._switch(True)
        except Exception as err:  # noqa: BLE001 - tried again with the next step, or stopped
            self.last_error = str(err)
            _LOGGER.warning("Asking the car for power failed: %s", err)
            return False
        self._given_w, self._given_t, self.last_error = watts, now, None
        return True

    async def async_stop_discharge(self) -> bool:
        """No more power from the car: the power to 0, off, and back to charging; every part is tried."""
        failed = None
        for step in (partial(self._v2x_write, 0.0, self.watts_per_amp),
                     partial(self._switch, False), partial(self._v2x_option, False)):
            try:
                await step()
            except Exception as err:  # noqa: BLE001 - the next one may still stop it
                failed = err
        self._given_w = None
        if failed is not None:
            self.last_error = str(failed)
            _LOGGER.warning("Stopping the power from the car failed: %s", failed)
            return False
        self.discharging = False
        self._last_enabled, self._last_current = (False if self.conf.get(CONF_ENABLE_ENTITY) else None), None
        self._enabled_sent_t = time.monotonic()
        self.last_error = None
        return True

    async def _switch(self, on: bool) -> None:
        """The on/off entity, whatever it shows."""
        entity = self.conf.get(CONF_ENABLE_ENTITY)
        if not entity:
            return
        domain = domain_of(entity)
        if domain in ("select", "input_select"):
            option = self.conf.get(CONF_ENABLE_ON if on else CONF_ENABLE_OFF)
            if option:
                await self._call(domain, "select_option", {"entity_id": entity, "option": option})
        else:
            await self._call("homeassistant", self._turn(on), {"entity_id": entity})
        self._last_enabled = on

    # ------------------------------------------------------------- one or all phases
    def _phase_values(self) -> tuple[str, str]:
        """What the phase setting shows for one phase and for all of them."""
        plain = {"switch": ("off", "on"), "input_boolean": ("off", "on")}.get(
            domain_of(self.conf.get(CONF_PHASE_ENTITY) or ""), ("1", str(int(self.conf.get(CONF_CHARGER_PHASES) or 3))))
        return tuple(str(self.conf.get(k) or d).strip()  # type: ignore[return-value]
                     for k, d in zip((CONF_PHASE_ONE, CONF_PHASE_MANY), plain))

    def phases_shown(self) -> int | None:
        """The phases the charger is set to now (None: it does not tell)."""
        state = self.hass.states.get(self.conf.get(CONF_PHASE_ENTITY) or "")
        if state is None or state.state in ("unavailable", "unknown"):
            return None

        def same(value: str) -> bool:
            a, b = as_float(state.state), as_float(value)
            return abs(a - b) < 1e-6 if a is not None and b is not None else state.state.lower() == value.lower()

        one, many = self._phase_values()
        return 1 if same(one) else int(self.conf.get(CONF_CHARGER_PHASES) or 3) if same(many) else None

    async def async_set_phases(self, phases: int) -> bool:
        entity = self.conf[CONF_PHASE_ENTITY]
        value = self._phase_values()[0 if phases == 1 else 1]
        domain = domain_of(entity)
        try:
            if domain in ("select", "input_select"):
                await self._call(domain, "select_option", {"entity_id": entity, "option": value})
            elif domain in ("switch", "input_boolean"):
                await self._call("homeassistant", "turn_on" if value.lower() in ("on", "1", "true") else "turn_off",
                                 {"entity_id": entity})
            else:
                await self._call(*set_value_call(entity, float(value)))
        except Exception as err:  # noqa: BLE001 - tried again later
            self.last_error = str(err)
            _LOGGER.warning("Switching the phases failed: %s", err)
            return False
        return True

    def _scale(self) -> float:
        """What one ampere is in the unit of the setting (its value and limits): 1 for A, 1000 for mA, and for a
        charger that takes a power the watts (or kW) of an ampere on its phases."""
        state = self.hass.states.get(self.conf.get(CONF_CURRENT_ENTITY) or "")
        unit = str(state.attributes.get("unit_of_measurement") or "").strip() if state is not None else ""
        if unit in ("W", "kW"):
            return self.watts_per_amp / (1000.0 if unit == "kW" else 1.0)
        return 1000.0 if unit == "mA" else 1.0

    def _options(self, state) -> list[tuple[float, str]]:
        """The currents of a select (its options with a number in them), lowest first."""
        return sorted((a, o) for o in state.attributes.get("options") or [] if (a := _amps(o)) is not None)

    def device_range(self) -> tuple[float | None, float | None, float | None]:
        """The current setting's own range now (A): lowest positive value, highest and step (None: not known).
        The decision must fit inside it before it is written: a write the setting clamps up would charge above
        the budget HomeEMS computed."""
        state = self.hass.states.get(self.conf.get(CONF_CURRENT_ENTITY) or "")
        if state is None or state.domain == "script":
            return None, None, None
        if state.domain in ("select", "input_select"):
            amps = [a for a, _o in self._options(state)]
            return (amps[0], amps[-1], None) if amps else (None, None, None)
        scale = self._scale()
        lo, hi, step = (as_float(state.attributes.get(k)) for k in ("min", "max", "step"))
        return (lo / scale if lo is not None else None, hi / scale if hi is not None else None,
                step / scale if step else None)

    def can_pause(self) -> bool:
        """Charging can really be paused: an on/off entity, or a current setting that takes 0 A."""
        if self.conf.get(CONF_ENABLE_ENTITY):
            return True
        lo, _hi, _step = self.device_range()
        return not lo or lo <= 0

    def _pauses_by_current(self) -> bool:
        """The pause is a current of 0 A (chosen, and the setting takes it); else the on/off entity does it."""
        lo = self.device_range()[0]
        return bool(self.conf.get(CONF_PAUSE_BY_CURRENT)) and (lo is None or lo <= 0)

    def _lowest_current(self) -> float:
        """The lowest current the setting takes: 0 A, or its minimum (then charging cannot be paused)."""
        low = self.device_range()[0]
        if low and low > 0:
            if not self._warned_no_pause:
                self._warned_no_pause = True
                _LOGGER.warning("%s cannot be paused: its current goes no lower than %s A and no on/off entity is "
                                "set; add one in the charger's settings", self.conf.get(CONF_CURRENT_ENTITY), low)
            return float(low)
        return 0.0

    async def _write_current(self, amps: float, command: bool | None = None) -> None:
        entity = self.conf.get(CONF_CURRENT_ENTITY)
        if not entity:
            return
        state = self.hass.states.get(entity)
        if state is not None and domain_of(entity) in ("select", "input_select"):
            fits = [(a, o) for a, o in self._options(state) if a <= amps + 1e-6]
            if not fits and amps > 0:
                raise ValueError(f"no option of at most {amps} A")
            self._written = fits[-1][0] if fits else None
            option = fits[-1][1] if fits else next(iter(self._options(state)), (0, None))[1]
            if option is not None:
                await self._call(domain_of(entity), "select_option", {"entity_id": entity, "option": option}, command)
            return
        scale = self._scale()
        value = amps if scale == 1.0 else round(amps * scale) if scale > 20 else round(amps * scale, 3)
        if state is not None:  # within the setting's own range (input_number raises outside it)
            lo, hi = as_float(state.attributes.get("min")), as_float(state.attributes.get("max"))
            step = as_float(state.attributes.get("step"))
            value = min(value, hi) if hi is not None else value
            if step and step > 0:
                base = lo if lo is not None else 0.0
                value = base + math.floor((value - base) / step + 1e-9) * step  # down to a step: never above the ask
            if lo is not None and value < lo:
                if amps > 0 and lo / scale > amps + 1e-6:
                    raise ValueError(f"{amps} A is below the lowest setting {lo / scale} A")  # not executable
                value = lo
        self._written = value / scale
        await self._call(*set_value_call(entity, value), command=command)
