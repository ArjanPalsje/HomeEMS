"""Appliance "finish by" moment."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import HomeEMSEntity
from .runtime import HomeEMSRuntime


class FinishBy(HomeEMSEntity, DateTimeEntity):
    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        a = rt.appliances[sid]
        super().__init__(rt, "appliance_finish_by", sid, a.name, "Appliance")

    @property
    def native_value(self) -> datetime | None:
        return self.runtime.appliances[self.subentry_id].finish_by

    async def async_set_value(self, value: datetime) -> None:
        self.runtime.update_appliance(self.subentry_id, finish_by=value)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    rt: HomeEMSRuntime = entry.runtime_data
    for sid in rt.appliances:
        async_add_entities([FinishBy(rt, sid)], config_subentry_id=sid)
