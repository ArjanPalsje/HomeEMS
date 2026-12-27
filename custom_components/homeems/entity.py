"""Shared entity base for HomeEMS."""

from __future__ import annotations

import time
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, NAME, VERSION
from .runtime import HomeEMSRuntime


class HomeEMSEntity(Entity):
    """Entity that follows the runtime; it writes its state only when it changed."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    _details_every_s = 0.0  # attributes alone (the state the same) are written at most once per this time
    _details_t = 0.0

    def __init__(self, runtime: HomeEMSRuntime, key: str, subentry_id: str | None = None,
                 device_name: str | None = None, model: str | None = None) -> None:
        self.runtime = runtime
        self.subentry_id = subentry_id
        entry_id = runtime.entry.entry_id
        self._attr_translation_key = key
        self._attr_unique_id = f"{subentry_id or entry_id}_{key}"
        if subentry_id is None:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, entry_id)}, name=runtime.entry.title or NAME,
                manufacturer=NAME, model="Energy management", sw_version=VERSION,
            )
        else:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, subentry_id)}, name=device_name, manufacturer=NAME,
                model=model, via_device_id=runtime.hub_device_id,
            )
        self._last_written: Any = object()

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.runtime.async_add_listener(self._handle_update))

    def _snapshot(self) -> Any:
        """Values that, when changed, require a state write."""
        return (self.state, repr(self.extra_state_attributes), self.available)

    @callback
    def _handle_update(self) -> None:
        if self.hass is None:
            return
        snap = self._snapshot()
        if snap == self._last_written:
            return
        if self._details_every_s and isinstance(self._last_written, tuple) and time.monotonic() < self._details_t:
            if (snap[0], snap[2]) == (self._last_written[0], self._last_written[2]):
                return  # only details changed: each write is a row in the database
        self._last_written = snap
        self._details_t = time.monotonic() + self._details_every_s
        self.async_write_ha_state()
