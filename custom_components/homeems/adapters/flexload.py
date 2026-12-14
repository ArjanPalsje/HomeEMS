"""Flexible load adapter: thermostats (climate / water_heater) and switches."""

from __future__ import annotations

from typing import Any

from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant

from ..const import (
    CONF_COMFORT_ENTITY, CONF_CONTROL_ENTITY, CONF_FLEX_CONTROL, CONF_POWER_ENTITY, CONF_RUNNING_THRESHOLD_W,
    CONF_TEMP_ENTITY, DEFAULTS, FLEX_SWITCH,
)
from . import call_service, as_float, domain_of, read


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

    def available(self) -> bool:
        st = self.hass.states.get(self.entity) if self.entity else None
        return st is not None and st.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)

    def temperature(self) -> float | None:
        """Measured temperature: the sensor, else the thermostat's own reading."""
        value = read(self.hass, self.conf.get(CONF_TEMP_ENTITY))
        if value is not None:
            return value
        st = self.hass.states.get(self.entity) if self.entity else None
        return as_float(st.attributes.get("current_temperature")) if st is not None else None

    def device_setpoint(self) -> float | None:
        st = self.hass.states.get(self.entity) if self.entity else None
        if st is None or self.is_switch:
            return None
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
            return st.state == STATE_ON
        action = st.attributes.get("hvac_action")
        if action:
            return action in ("heating", "cooling", "preheating", "drying")
        power = self.power_w()
        if power is not None:
            return power > float(self.conf.get(CONF_RUNNING_THRESHOLD_W) or 10)
        return None

    async def async_set_temperature(self, value: float) -> None:
        if not self.entity:
            return
        domain = domain_of(self.entity)
        st = self.hass.states.get(self.entity)
        if st is not None:  # within the thermostat's own range and step: outside it the call is refused
            attrs = st.attributes
            step = as_float(attrs.get("target_temp_step"))
            if step:
                value = round(value / step) * step
            lo, hi = as_float(attrs.get("min_temp")), as_float(attrs.get("max_temp"))
            value = min(value, hi) if hi is not None else value
            value = max(value, lo) if lo is not None else value
        await call_service(
            self.hass, domain, "set_temperature", {"entity_id": self.entity, "temperature": value}, blocking=True)

    async def async_switch(self, on: bool) -> None:
        if not self.entity:
            return
        await call_service(
            self.hass, "homeassistant", "turn_on" if on else "turn_off", {"entity_id": self.entity}, blocking=True)
