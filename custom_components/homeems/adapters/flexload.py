"""Flexible load adapter: thermostats (climate / water_heater, or a setpoint number) and switches (a switch or
boolean, or a climate / water_heater turned on and off)."""

from __future__ import annotations

import math
import time
from typing import Any

from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant

from ..const import (
    CONF_COMFORT_ENTITY, CONF_CONTROL_ENTITY, CONF_FLEX_CONTROL, CONF_HVAC_ON_MODE, CONF_KIND, CONF_POWER_ENTITY,
    CONF_RUNNING_THRESHOLD_W, CONF_TEMP_ENTITY, DEFAULTS, FLEX_SWITCH, HVAC_ON_AUTO, KIND_COOLING, KIND_HEATING,
    KIND_HOT_WATER,
)
from . import call_service, as_float, domain_of, read


SETPOINT_DOMAINS = ("number", "input_number")  # a set temperature without a thermostat entity
THERMO_DOMAINS = ("climate", "water_heater")
TEMP_MAX_AGE_S = 3 * 3600.0  # a temperature sensor silent this long is stale (no switching on an old value)


class HvacModeUnsupported(ValueError):
    """The climate entity has not got the mode HomeEMS would switch it on in: it is left as it is."""


def snap_to_step(value: float, step: float | None, base: float, lo: float | None, hi: float | None) -> float:
    """``value`` on the grid ``base + k * step`` and within ``lo``..``hi`` also after the rounding: a step that
    rounds past a bound goes to the last step inside it (a 51.5 °C maximum on a 1 °C step is 51, never 52). Without
    a step only the bounds apply."""
    if not step or step <= 0:
        if hi is not None:
            value = min(value, hi)
        return max(value, lo) if lo is not None else value
    k = round((value - base) / step)
    if hi is not None and base + k * step > hi + 1e-9:
        k = math.floor((hi - base) / step + 1e-9)
    if lo is not None and base + k * step < lo - 1e-9:
        k = math.ceil((lo - base) / step - 1e-9)
        if hi is not None and base + k * step > hi + 1e-9:
            return hi  # no step fits between the bounds: the bound itself (the device rounds it)
    return round(base + k * step, 6)


class FlexLoadAdapter:
    def __init__(self, hass: HomeAssistant, conf: dict[str, Any]) -> None:
        self.hass = hass
        self.conf = {**DEFAULTS, **conf}

    @property
    def entity(self) -> str | None:
        return self.conf.get(CONF_CONTROL_ENTITY)

    @property
    def is_switch(self) -> bool:
        return self.conf.get(CONF_FLEX_CONTROL) == FLEX_SWITCH

    def entities(self) -> list[str]:
        keys = (CONF_CONTROL_ENTITY, CONF_TEMP_ENTITY, CONF_POWER_ENTITY, CONF_COMFORT_ENTITY)
        return [self.conf[k] for k in keys if self.conf.get(k)]

    def on_mode(self, modes: list[str]) -> str | None:
        """The hvac mode a climate entity is switched on in: the one set, else by the kind (heating and hot water:
        heat, cooling: cool), else for a switched load the one of heat / cool it has. None: both or neither, the
        device's own last mode is kept (turn_on)."""
        chosen = self.conf.get(CONF_HVAC_ON_MODE) or HVAC_ON_AUTO
        if chosen != HVAC_ON_AUTO:
            return chosen
        kind = self.conf.get(CONF_KIND)
        if kind in (KIND_HEATING, KIND_HOT_WATER):
            return "heat"
        if kind == KIND_COOLING:
            return "cool"
        have = [m for m in ("heat", "cool") if m in modes]
        return have[0] if len(have) == 1 else None

    def available(self) -> bool:
        st = self.hass.states.get(self.entity) if self.entity else None
        return st is not None and st.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)

    def temperature(self, now: float | None = None) -> float | None:
        """Measured temperature: the sensor, else the thermostat's own reading. A sensor that is set but unavailable
        or silent for ``TEMP_MAX_AGE_S`` gives None (unknown), not its old value and not the thermostat's."""
        entity = self.conf.get(CONF_TEMP_ENTITY)
        if entity:
            st = self.hass.states.get(entity)
            if st is None or st.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                return None
            seen = getattr(st, "last_reported", None) or st.last_updated
            t = time.time() if now is None else now
            if seen is not None and t - seen.timestamp() > TEMP_MAX_AGE_S:
                return None
            return read(self.hass, entity)
        st = self.hass.states.get(self.entity) if self.entity else None
        if st is None or st.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        return as_float(st.attributes.get("current_temperature"))

    def device_setpoint(self) -> float | None:
        st = self.hass.states.get(self.entity) if self.entity else None
        if st is None or self.is_switch:
            return None
        if domain_of(self.entity) in SETPOINT_DOMAINS:
            return as_float(st.state)
        return as_float(st.attributes.get("temperature"))

    def comfort_from_entity(self) -> float | None:
        return read(self.hass, self.conf.get(CONF_COMFORT_ENTITY))

    def power_w(self) -> float | None:
        return read(self.hass, self.conf.get(CONF_POWER_ENTITY), "power")

    def is_on(self) -> bool | None:
        """Switch: its state. Thermostat: actively heating/cooling (hvac_action), else from power."""
        st = self.hass.states.get(self.entity) if self.entity else None
        if st is None or st.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        if self.is_switch:
            if domain_of(self.entity) in THERMO_DOMAINS:
                return st.state != "off"  # a thermostat turned on and off: any mode but off is on
            return st.state == STATE_ON
        action = st.attributes.get("hvac_action")
        if action:
            return action in ("heating", "cooling", "preheating", "drying")
        power = self.power_w()
        if power is not None:
            return power > float(self.conf.get(CONF_RUNNING_THRESHOLD_W) or 10)
        return None

    def setpoint_for(self, value: float, lo: float | None = None, hi: float | None = None) -> float:
        """The value that would be written for ``value``: on the device's step (counted from its own minimum),
        within its own range and within ``lo``..``hi`` (the configured minimum and maximum), also after rounding."""
        domain = domain_of(self.entity) if self.entity else ""
        number = domain in SETPOINT_DOMAINS
        st = self.hass.states.get(self.entity) if self.entity else None
        step = dlo = dhi = None
        if st is not None:
            attrs = st.attributes
            step = as_float(attrs.get("step" if number else "target_temp_step"))
            dlo, dhi = as_float(attrs.get("min" if number else "min_temp")), as_float(attrs.get("max" if number else "max_temp"))
        los = [x for x in (lo, dlo) if x is not None]
        his = [x for x in (hi, dhi) if x is not None]
        return snap_to_step(value, step, dlo if dlo is not None else 0.0, max(los) if los else None,
                            min(his) if his else None)

    async def async_set_temperature(self, value: float, lo: float | None = None, hi: float | None = None,
                                    exact: bool = False) -> None:
        """``exact``: the value as it is (the device had it before), not rounded to its step."""
        if not self.entity:
            return
        domain = domain_of(self.entity)
        number = domain in SETPOINT_DOMAINS
        if not exact:
            value = self.setpoint_for(value, lo, hi)
        if number:
            await call_service(self.hass, domain, "set_value", {"entity_id": self.entity, "value": value}, blocking=True)
            return
        await call_service(
            self.hass, domain, "set_temperature", {"entity_id": self.entity, "temperature": value}, blocking=True)

    def hvac_state(self) -> str | None:
        """The mode of a climate or water heater entity ("off", "heat", ...); None: not one, or not available."""
        if not self.entity or domain_of(self.entity) not in THERMO_DOMAINS or not self.available():
            return None
        return self.hass.states.get(self.entity).state

    async def async_set_mode(self, mode: str) -> None:
        """The mode the device was found in."""
        if mode == "off":
            await self.async_switch(False)
        elif domain_of(self.entity) == "climate":
            await call_service(self.hass, "climate", "set_hvac_mode", {"entity_id": self.entity, "hvac_mode": mode}, blocking=True)
        else:
            await call_service(self.hass, "water_heater", "set_operation_mode",
                               {"entity_id": self.entity, "operation_mode": mode}, blocking=True)

    async def async_switch(self, on: bool) -> None:
        if not self.entity:
            return
        domain = domain_of(self.entity)
        if domain == "climate":
            st = self.hass.states.get(self.entity)
            modes = list((st.attributes.get("hvac_modes") if st is not None else None) or [])
            mode = "off" if not on else self.on_mode(modes)
            if on and mode is None and st is not None and st.state not in ("off", STATE_UNAVAILABLE, STATE_UNKNOWN):
                return  # already on in a mode of its own: left as it is
            if mode is not None:
                if mode not in modes:
                    # never a fallback to another mode (heating an air conditioner meant to cool)
                    raise HvacModeUnsupported(f"{self.entity} has no hvac mode {mode!r} (has {modes})")
                await call_service(self.hass, "climate", "set_hvac_mode", {"entity_id": self.entity, "hvac_mode": mode},
                                   blocking=True)
                return
        await call_service(
            self.hass, "homeassistant", "turn_on" if on else "turn_off", {"entity_id": self.entity}, blocking=True)
