"""Binary sensors."""

from __future__ import annotations

from collections.abc import Callable
import time
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import HomeEMSEntity
from .runtime import HomeEMSRuntime


def _window_active(rt: HomeEMSRuntime) -> bool:
    plan = rt.plan
    if plan is None or plan.battery is None or not plan.battery.valid:
        return False
    d = plan.battery.slot_at(time.time())
    return bool(d and d.action == "charge_grid")


class EMSBinary(HomeEMSEntity, BinarySensorEntity):
    def __init__(self, rt: HomeEMSRuntime, key: str, fn: Callable[[HomeEMSRuntime, Any], bool], obj: Any = None,
                 sid: str | None = None, device: str | None = None, model: str | None = None,
                 device_class: BinarySensorDeviceClass | None = None) -> None:
        super().__init__(rt, key, sid, device, model)
        self._fn = fn
        self._obj = obj
        self._attr_device_class = device_class

    @property
    def is_on(self) -> bool:
        return bool(self._fn(self.runtime, self._obj))


class NegativePrice(EMSBinary):
    """On while the import or export price is below zero; the next such period in its attributes, for automations."""

    def __init__(self, rt: HomeEMSRuntime) -> None:
        super().__init__(rt, "negative_price", lambda r, _: r.negative_price_now())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self.runtime.negative_price_info()


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    rt: HomeEMSRuntime = entry.runtime_data
    async_add_entities([
        EMSBinary(rt, "plan_valid", lambda r, _: bool(r.plan and r.plan.valid)),
        EMSBinary(rt, "grid_measurement_ok", lambda r, _: r.grid_w is not None,
                  device_class=BinarySensorDeviceClass.CONNECTIVITY),
        EMSBinary(rt, "charge_window_active", lambda r, _: _window_active(r)),
        NegativePrice(rt),
    ])
    for sid, c in rt.chargers.items():
        async_add_entities([
            EMSBinary(rt, "ev_connected", lambda r, ch: ch.connected, c, sid, c.name, "EV charger",
                      BinarySensorDeviceClass.PLUG),
        ], config_subentry_id=sid)
