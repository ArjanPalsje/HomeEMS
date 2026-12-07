"""EV departure time (daily)."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import HomeEMSEntity
from .runtime import HomeEMSRuntime


class DepartureTime(HomeEMSEntity, TimeEntity):
    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        c = rt.chargers[sid]
        super().__init__(rt, "ev_departure", sid, c.name, "EV charger")

    @property
    def native_value(self) -> time | None:
        return self.runtime.chargers[self.subentry_id].departure

    async def async_set_value(self, value: time) -> None:
        self.runtime.update_charger(self.subentry_id, departure=value)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    rt: HomeEMSRuntime = entry.runtime_data
    for sid in rt.chargers:
        async_add_entities([DepartureTime(rt, sid)], config_subentry_id=sid)
