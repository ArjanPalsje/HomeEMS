"""Switches: control active (vs. shadow mode) and appliance auto-scheduling."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import HomeEMSEntity
from .runtime import HomeEMSRuntime


class ControlSwitch(HomeEMSEntity, SwitchEntity):
    """On: HomeEMS writes to devices. Off: shadow mode (calculate and show only)."""

    def __init__(self, rt: HomeEMSRuntime) -> None:
        super().__init__(rt, "control_active")

    @property
    def is_on(self) -> bool:
        return self.runtime.active

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.runtime.async_set_active(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.runtime.async_set_active(False)


class AutoScheduleSwitch(HomeEMSEntity, SwitchEntity):
    """Plan automatically as soon as the appliance reports it is ready."""

    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        a = rt.appliances[sid]
        super().__init__(rt, "appliance_auto_schedule", sid, a.name, "Appliance")

    @property
    def is_on(self) -> bool:
        return self.runtime.appliances[self.subentry_id].auto_schedule

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.runtime.update_appliance(self.subentry_id, auto_schedule=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.runtime.update_appliance(self.subentry_id, auto_schedule=False)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    rt: HomeEMSRuntime = entry.runtime_data
    async_add_entities([ControlSwitch(rt)])
    for sid in rt.appliances:
        async_add_entities([AutoScheduleSwitch(rt, sid)], config_subentry_id=sid)
