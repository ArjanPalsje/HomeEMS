"""EV charger adapter (generic: current ``number`` + optional enable entity).

The enable entity may be a ``switch``/``input_boolean`` (on/off) or a
``select`` with configurable on/off options (e.g. go-e "force state").
Current writes are rate-limited because many chargers store the value in
flash memory.
"""

from __future__ import annotations

import math

import logging
import time
from typing import Any

from homeassistant.core import HomeAssistant

from ..const import (
    CONF_CHARGER_ENERGY, CONF_CHARGER_POWER, CONF_CONNECTED_ENTITY, CONF_CONNECTED_STATES, CONF_CURRENT_ENTITY,
    CONF_CURRENT_WRITE_INTERVAL_S, CONF_ENABLE_ENTITY, CONF_ENABLE_OFF, CONF_ENABLE_ON, CONF_EV_SOC_ENTITY, DEFAULTS,
)
from . import call_service, as_float, domain_of, read, reported_at, state_in

_LOGGER = logging.getLogger(__name__)


CHARGING_W = 200.0  # above this the charger is charging a car
# a pause sent and shown, yet the car still charges this long after it: the charger let go of the pause (go-e: a tag
# presented, its "simulate unplugging" after plugging in again) or the state shown is not its own any more: send it again
PAUSE_RESEND_S = 30.0
RESUME_RETRIES = 3  # a resume shown but no charging: sent again this often (then the car is taken as full or waiting)
# car states that mean no car is plugged in, of the common charger integrations (lower case, without separators)
NOT_CONNECTED = {"idle", "available", "disconnected", "notconnected", "unplugged", "nocar", "nocarconnected",
                 "nocarplugged", "carnotconnected", "standby", "disconnectednocar", "free", "notplugged", "statea"}


def _normal(value: str) -> str:
    return "".join(ch for ch in value.lower() if ch.isalnum())


class ChargerAdapter:
    def __init__(self, hass: HomeAssistant, conf: dict[str, Any]) -> None:
        self.hass = hass
        self.conf = {**DEFAULTS, **conf}
        self._last_current: float | None = None
        self._last_enabled: bool | None = None
        self._warned_no_pause = False
        self._last_write_t = 0.0
        self._enabled_sent_t = 0.0  # when the on/off entity was last written (monotonic)
        self._pause_resends = 0  # pauses sent again while it went on charging (logged once)
        self._resume_resends = 0  # resumes sent again while it did not start
        self.last_error: str | None = None

    def entities(self) -> list[str]:
        keys = (CONF_CURRENT_ENTITY, CONF_ENABLE_ENTITY, CONF_CHARGER_POWER, CONF_CHARGER_ENERGY,
                CONF_CONNECTED_ENTITY, CONF_EV_SOC_ENTITY)
        return [self.conf[k] for k in keys if self.conf.get(k)]

    def connected(self) -> bool:
        """Vehicle plugged in. Without a connection sensor a car is assumed present."""
        entity = self.conf.get(CONF_CONNECTED_ENTITY)
        if not entity:
            return True
        power = self.power_w()
        if power is not None and power > CHARGING_W:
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

    def power_w(self) -> float | None:
        return read(self.hass, self.conf.get(CONF_CHARGER_POWER), "power")

    def energy_kwh(self) -> float | None:
        return read(self.hass, self.conf.get(CONF_CHARGER_ENERGY), "energy")

    def soc(self) -> tuple[float | None, float | None]:
        entity = self.conf.get(CONF_EV_SOC_ENTITY)
        if not entity:
            return None, None
        state = self.hass.states.get(entity)
        return read(self.hass, entity), reported_at(state)

    def current_setting(self) -> float | None:
        return read(self.hass, self.conf.get(CONF_CURRENT_ENTITY), "current")

    async def _call(self, domain: str, service: str, data: dict) -> None:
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
        return state.state == "on"

    async def _set_enabled(self, enabled: bool) -> None:
        entity = self.conf.get(CONF_ENABLE_ENTITY)
        if not entity:
            return
        shown = self._enabled_now()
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
        if self._last_enabled == enabled and shown in (None, enabled) and not (ignored or stalled):
            return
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
                await self._call(domain, "select_option", {"entity_id": entity, "option": option})
        else:
            await self._call("homeassistant", "turn_on" if enabled else "turn_off", {"entity_id": entity})
        self._last_enabled = enabled
        self._enabled_sent_t = now

    @property
    def pause_ignored(self) -> bool:
        """The pause was sent again and again, and the car still charges: the charger does not take it."""
        return self._pause_resends >= 2

    async def async_apply(self, amps: float, force: bool = False) -> bool:
        """Set the current; 0 A pauses charging (via the enable entity when present)."""
        now = time.monotonic()
        interval = float(self.conf.get(CONF_CURRENT_WRITE_INTERVAL_S) or 0)
        decreasing = self._last_current is not None and amps < self._last_current
        if not force and not decreasing and now - self._last_write_t < interval:
            return False
        try:
            if amps <= 0:
                if self.conf.get(CONF_ENABLE_ENTITY):
                    await self._set_enabled(False)
                    self._last_current = 0.0
                else:
                    # no way to pause: as little as the current setting allows (0 A, or its minimum)
                    lowest = self._lowest_current()
                    shown = self.current_setting()
                    # also when it shows another current again (a reboot, its app): the lowest again
                    if self._last_current != lowest or (shown is not None and abs(shown - lowest) >= 1.0):
                        await self._write_current(lowest)
                    self._last_current = lowest
            else:
                shown = self.current_setting()
                # the charger may have gone back to another current (a reboot, its app): then send it again
                if self._last_current != amps or (shown is not None and abs(shown - amps) >= 1.0):
                    await self._write_current(amps)
                    self._last_current = amps
                await self._set_enabled(True)
        except Exception as err:  # noqa: BLE001 - any refusal (input_number raises vol.Invalid): try again later
            self.last_error = str(err)
            _LOGGER.warning("Writing charger current failed: %s", err)
            return False
        self.last_error = None
        self._last_write_t = now
        return True

    def _ma_scale(self) -> float:
        """1000 for a current setting in mA (its value and limits are in mA), else 1."""
        state = self.hass.states.get(self.conf.get(CONF_CURRENT_ENTITY) or "")
        unit = str(state.attributes.get("unit_of_measurement") or "") if state is not None else ""
        return 1000.0 if unit.strip() == "mA" else 1.0

    def device_range(self) -> tuple[float | None, float | None, float | None]:
        """The current setting's own range now (A): lowest positive value, highest and step (None: not known).
        The decision must fit inside it before it is written: a write the setting clamps up would charge above
        the budget HomeEMS computed."""
        state = self.hass.states.get(self.conf.get(CONF_CURRENT_ENTITY) or "")
        if state is None:
            return None, None, None
        scale = self._ma_scale()
        lo, hi, step = (as_float(state.attributes.get(k)) for k in ("min", "max", "step"))
        return (lo / scale if lo is not None else None, hi / scale if hi is not None else None,
                step / scale if step else None)

    def can_pause(self) -> bool:
        """Charging can really be paused: an on/off entity, or a current setting that takes 0 A."""
        if self.conf.get(CONF_ENABLE_ENTITY):
            return True
        lo, _hi, _step = self.device_range()
        return not lo or lo <= 0

    def _lowest_current(self) -> float:
        """The lowest current the setting takes: 0 A, or its minimum (then charging cannot be paused)."""
        state = self.hass.states.get(self.conf.get(CONF_CURRENT_ENTITY) or "")
        low = as_float(state.attributes.get("min")) if state is not None else None
        low = low / self._ma_scale() if low is not None else None
        if low and low > 0:
            if not self._warned_no_pause:
                self._warned_no_pause = True
                _LOGGER.warning("%s cannot be paused: its current goes no lower than %s A and no on/off entity is "
                                "set; add one in the charger's settings", self.conf.get(CONF_CURRENT_ENTITY), low)
            return float(low)
        return 0.0

    async def _write_current(self, amps: float) -> None:
        entity = self.conf.get(CONF_CURRENT_ENTITY)
        if not entity:
            return
        scale = self._ma_scale()
        value = round(amps * scale) if scale != 1.0 else amps
        state = self.hass.states.get(entity)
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
        await self._call(domain_of(entity), "set_value", {"entity_id": entity, "value": value})
