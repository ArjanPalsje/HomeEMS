"""Appliance "finish by" moment and the EV charger's departure."""

from __future__ import annotations

from datetime import datetime
import time

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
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
        if value <= dt_util.utcnow():
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="finish_by_in_the_past")
        self.runtime.update_appliance(self.subentry_id, finish_by=value)


class ChargerDepartureAt(HomeEMSEntity, DateTimeEntity):
    """The departure the car is charged by, any day ahead: setting it chooses that moment (departure "date")."""

    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        c = rt.chargers[sid]
        super().__init__(rt, "ev_departure_at", sid, c.name, "EV charger")

    @property
    def native_value(self) -> datetime | None:
        ch = self.runtime.chargers[self.subentry_id]
        dl = self.runtime.charger_deadline(ch, time.time())
        return None if dl is None else dt_util.utc_from_timestamp(dl)

    async def async_set_value(self, value: datetime) -> None:
        try:
            self.runtime.update_charger(self.subentry_id, departure_at=value)
        except ValueError as err:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key=str(err)) from err


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    rt: HomeEMSRuntime = entry.runtime_data
    for sid in rt.appliances:
        async_add_entities([FinishBy(rt, sid)], config_subentry_id=sid)
    for sid in rt.chargers:
        async_add_entities([ChargerDepartureAt(rt, sid)], config_subentry_id=sid)
