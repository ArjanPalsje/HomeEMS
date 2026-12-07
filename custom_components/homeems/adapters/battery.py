"""Home battery adapter.

Supported control styles:

* ``signed_number``: one ``number`` entity, positive = charge (or inverted);
* ``number_direction``: a ``number`` with the absolute power plus a
  ``select`` for the direction (e.g. Anker SOLIX: charge / discharge).

Writes are filtered (minimum change, minimum interval). A change of
direction is done as **0 W -> direction -> new power**, so the battery never
jumps from charging to discharging in one step.

An optional watchdog keeps an operating-mode ``select`` on the option that
allows external control (some batteries fall back to their own mode after a
communication problem).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
import time
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from ..const import (
    CONF_BATTERY_POWER, CONF_BATTERY_POWER_INVERT, CONF_CAPACITY_ENTITY, CONF_CAPACITY_KWH, CONF_CHARGE_POWER,
    CONF_CONTROL_TYPE, CONF_DIRECTION_CHARGE, CONF_DIRECTION_DISCHARGE, CONF_DIRECTION_ENTITY, CONF_DISCHARGE_POWER,
    CONF_MAX_CHARGE_W, CONF_MAX_DISCHARGE_W, CONF_MAX_SOC, CONF_MAX_SOC_ENTITY, CONF_MIN_SOC, CONF_MIN_SOC_ENTITY,
    CONF_MODE_ENTITY, CONF_MODE_OPTION, CONF_MODE_RESTORE_S, CONF_SETPOINT_ENTITY, CONF_SETPOINT_INVERT,
    CONF_SOC_ENTITY, CONF_WRITE_MIN_DELTA_W, CONF_WRITE_MIN_INTERVAL_S, CONTROL_DIRECTION, DEFAULTS,
)
from . import as_float, read

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class BatteryReading:
    soc: float | None
    capacity_kwh: float | None
    min_soc: float
    max_soc: float
    power_w: float | None  # measured, + = charge
    setpoint_w: float | None  # what the battery was told, signed
    max_charge_w: float
    max_discharge_w: float


class BatteryAdapter:
    def __init__(self, hass: HomeAssistant, conf: dict[str, Any]) -> None:
        self.hass = hass
        self.conf = {**DEFAULTS, **conf}
        self._last_write_t = 0.0
        self._last_written: float | None = None
        self._lock = asyncio.Lock()
        self._custom_since: float | None = None
        self._last_restore_t = 0.0
        self.last_error: str | None = None

    def _c(self, key: str) -> Any:
        return self.conf.get(key)

    # ----------------------------------------------------------------- read
    def entities(self) -> list[str]:
        keys = (CONF_SOC_ENTITY, CONF_CAPACITY_ENTITY, CONF_MIN_SOC_ENTITY, CONF_MAX_SOC_ENTITY, CONF_BATTERY_POWER,
                CONF_CHARGE_POWER, CONF_DISCHARGE_POWER, CONF_SETPOINT_ENTITY, CONF_DIRECTION_ENTITY, CONF_MODE_ENTITY)
        return [self.conf[k] for k in keys if self.conf.get(k)]

    def measured_power(self) -> float | None:
        signed = read(self.hass, self._c(CONF_BATTERY_POWER), "power")
        if signed is not None:
            return -signed if self._c(CONF_BATTERY_POWER_INVERT) else signed
        ch = read(self.hass, self._c(CONF_CHARGE_POWER), "power")
        dis = read(self.hass, self._c(CONF_DISCHARGE_POWER), "power")
        if ch is None and dis is None:
            return None
        return (ch or 0.0) - (dis or 0.0)

    def current_setpoint(self) -> float | None:
        value = read(self.hass, self._c(CONF_SETPOINT_ENTITY), "power")
        if value is None:
            return None
        if self._c(CONF_CONTROL_TYPE) == CONTROL_DIRECTION:
            direction = self.hass.states.get(self._c(CONF_DIRECTION_ENTITY) or "")
            if direction is None:
                return None
            if direction.state == self._c(CONF_DIRECTION_DISCHARGE):
                return -abs(value)
            return abs(value)
        return -value if self._c(CONF_SETPOINT_INVERT) else value

    def reading(self) -> BatteryReading:
        cap = read(self.hass, self._c(CONF_CAPACITY_ENTITY), "energy") or as_float(self._c(CONF_CAPACITY_KWH))
        min_soc = read(self.hass, self._c(CONF_MIN_SOC_ENTITY))
        max_soc = read(self.hass, self._c(CONF_MAX_SOC_ENTITY))
        # a configured minimum is a floor on top of the device's own limit
        min_soc = max(as_float(self._c(CONF_MIN_SOC)) or 0.0, min_soc or 0.0)
        max_soc = min(as_float(self._c(CONF_MAX_SOC)) or 100.0, max_soc if max_soc is not None else 100.0)
        max_ch = as_float(self._c(CONF_MAX_CHARGE_W)) or 0.0
        max_dis = as_float(self._c(CONF_MAX_DISCHARGE_W)) or 0.0
        sp = self.hass.states.get(self._c(CONF_SETPOINT_ENTITY) or "")
        if sp is not None:
            attr_max = as_float(sp.attributes.get("max"))
            if attr_max:
                max_ch = min(max_ch, attr_max)
                max_dis = min(max_dis, attr_max)
        return BatteryReading(
            soc=read(self.hass, self._c(CONF_SOC_ENTITY)),
            capacity_kwh=cap,
            min_soc=min_soc,
            max_soc=max_soc,
            power_w=self.measured_power(),
            setpoint_w=self.current_setpoint(),
            max_charge_w=max_ch,
            max_discharge_w=max_dis,
        )

    # ----------------------------------------------------------------- write
    async def _call(self, domain: str, service: str, data: dict) -> None:
        await self.hass.services.async_call(domain, service, data, blocking=True)

    async def _write_number(self, value: float) -> None:
        entity = self._c(CONF_SETPOINT_ENTITY)
        domain = entity.split(".", 1)[0]
        await self._call(domain, "set_value", {"entity_id": entity, "value": round(value)})

    async def async_set(self, watts: float, force: bool = False) -> bool:
        """Write a signed setpoint (+ charge). Returns True when something was written."""
        if not self._c(CONF_SETPOINT_ENTITY):
            return False
        now = time.monotonic()
        watts = float(round(watts))
        async with self._lock:
            current = self.current_setpoint()
            reference = current if current is not None else self._last_written
            delta = float(self._c(CONF_WRITE_MIN_DELTA_W) or 0)
            interval = float(self._c(CONF_WRITE_MIN_INTERVAL_S) or 0)
            if not force:
                if reference is not None and abs(watts - reference) < delta and not (watts == 0 and reference != 0):
                    return False
                if now - self._last_write_t < interval:
                    return False
            try:
                if self._c(CONF_CONTROL_TYPE) == CONTROL_DIRECTION:
                    await self._set_with_direction(watts, current)
                else:
                    value = -watts if self._c(CONF_SETPOINT_INVERT) else watts
                    await self._write_number(value)
            except (HomeAssistantError, ValueError) as err:
                self.last_error = str(err)
                _LOGGER.warning("Writing battery setpoint failed: %s", err)
                return False
            self.last_error = None
            self._last_write_t = now
            self._last_written = watts
            return True

    async def _set_with_direction(self, watts: float, current: float | None) -> None:
        dir_entity = self._c(CONF_DIRECTION_ENTITY)
        want = self._c(CONF_DIRECTION_CHARGE) if watts >= 0 else self._c(CONF_DIRECTION_DISCHARGE)
        state = self.hass.states.get(dir_entity) if dir_entity else None
        if watts != 0 and state is not None and state.state != want:
            if current is not None and current != 0:
                await self._write_number(0)  # direction change: first 0 W
            await self._call("select", "select_option", {"entity_id": dir_entity, "option": want})
        await self._write_number(abs(watts))

    async def async_stop(self) -> None:
        await self.async_set(0.0, force=True)

    # ----------------------------------------------------------------- watchdog
    async def async_watchdog(self, now: float) -> str | None:
        """Keep the operating mode on the external-control option. Returns a log message."""
        entity, option = self._c(CONF_MODE_ENTITY), self._c(CONF_MODE_OPTION)
        if not entity or not option:
            return None
        state = self.hass.states.get(entity)
        if state is None or state.state in ("unavailable", "unknown"):
            return None
        if state.state == option:
            self._custom_since = None
            return None
        if self._custom_since is None:
            self._custom_since = now
            return None
        if now - self._custom_since < float(self._c(CONF_MODE_RESTORE_S) or 60) or now - self._last_restore_t < 300:
            return None
        self._last_restore_t = now
        try:
            await self._call("select", "select_option", {"entity_id": entity, "option": option})
        except HomeAssistantError as err:
            return f"restore_failed: {err}"
        return f"restored {entity} from {state.state} to {option}"
