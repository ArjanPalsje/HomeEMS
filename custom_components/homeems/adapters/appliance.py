"""Deferrable appliance adapter: start/stop and running detection."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from ..const import (
    ACTUATOR_BUTTON, ACTUATOR_NONE, ACTUATOR_SCRIPT, ACTUATOR_SWITCH, CONF_ACTUATOR, CONF_POWER_ENTITY,
    CONF_READY_ENTITY, CONF_READY_STATES, CONF_RUNNING_STATES, CONF_RUNNING_THRESHOLD_W, CONF_START_ENTITY,
    CONF_START_OPTION, CONF_STATE_ENTITY, CONF_STOP_ENTITY, CONF_SWITCH_OFF_AFTER, DEFAULTS,
)
from . import call_service, domain_of, read, state_in


class ApplianceAdapter:
    def __init__(self, hass: HomeAssistant, conf: dict[str, Any]) -> None:
        self.hass = hass
        self.conf = {**DEFAULTS, **conf}

    def entities(self) -> list[str]:
        keys = (CONF_START_ENTITY, CONF_STOP_ENTITY, CONF_READY_ENTITY, CONF_POWER_ENTITY, CONF_STATE_ENTITY)
        return [self.conf[k] for k in keys if self.conf.get(k)]

    def ready(self) -> bool:
        value = state_in(self.hass, self.conf.get(CONF_READY_ENTITY), self.conf.get(CONF_READY_STATES))
        return True if value is None and not self.conf.get(CONF_READY_ENTITY) else bool(value)

    def ready_known(self) -> bool:
        """Whether the ready entity tells anything now (not while it is unavailable)."""
        entity = self.conf.get(CONF_READY_ENTITY)
        if not entity:
            return True
        st = self.hass.states.get(entity)
        return st is not None and st.state not in ("unavailable", "unknown")

    def power_w(self) -> float | None:
        return read(self.hass, self.conf.get(CONF_POWER_ENTITY), "power")

    def running(self) -> bool | None:
        by_state = state_in(self.hass, self.conf.get(CONF_STATE_ENTITY), self.conf.get(CONF_RUNNING_STATES))
        if by_state is not None:
            return by_state
        power = self.power_w()
        if power is not None:
            return power > float(self.conf.get(CONF_RUNNING_THRESHOLD_W) or 10)
        return None

    async def async_start(self) -> None:
        kind, entity = self.conf.get(CONF_ACTUATOR), self.conf.get(CONF_START_ENTITY)
        if kind == ACTUATOR_NONE or not entity:
            return
        domain = domain_of(entity)
        # by what the entity is, whatever start method was chosen: a button is pressed, anything else turned on
        if domain in ("button", "input_button"):
            await call_service(self.hass, domain, "press", {"entity_id": entity}, blocking=True)
        elif domain in ("select", "input_select"):
            option = self.conf.get(CONF_START_OPTION)
            if option:
                await call_service(self.hass, domain, "select_option", {"entity_id": entity, "option": option}, blocking=True)
        elif domain == "script":
            await call_service(self.hass, domain, "turn_on", {"entity_id": entity}, blocking=True)
        elif kind in (ACTUATOR_BUTTON, ACTUATOR_SCRIPT, ACTUATOR_SWITCH):
            await call_service(self.hass, "homeassistant", "turn_on", {"entity_id": entity}, blocking=True)

    async def async_finish(self) -> None:
        """End of a run: switch off when configured (e.g. a heater on a smart plug)."""
        if self.conf.get(CONF_ACTUATOR) == ACTUATOR_SWITCH and self.conf.get(CONF_SWITCH_OFF_AFTER):
            entity = self.conf.get(CONF_START_ENTITY)
            if entity:
                await call_service(self.hass, "homeassistant", "turn_off", {"entity_id": entity}, blocking=True)

    async def async_cancel_running(self) -> None:
        """Stop a running program (only when a stop entity is configured)."""
        stop = self.conf.get(CONF_STOP_ENTITY)
        if stop:
            domain = domain_of(stop)
            service = "press" if domain == "button" else "turn_off" if domain in ("switch", "input_boolean") else "turn_on"
            await call_service(self.hass, domain, service, {"entity_id": stop}, blocking=True)
        else:
            await self.async_finish()
