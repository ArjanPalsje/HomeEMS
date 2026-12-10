"""Buttons: replan, reset self-tuning, schedule / cancel an appliance."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import HomeEMSEntity
from .runtime import HomeEMSRuntime


class ReplanButton(HomeEMSEntity, ButtonEntity):
    def __init__(self, rt: HomeEMSRuntime) -> None:
        super().__init__(rt, "replan")

    async def async_press(self) -> None:
        self.runtime.request_replan()
        await self.runtime.async_plan()


class ResetTuningButton(HomeEMSEntity, ButtonEntity):
    """Forget what self-tuning has learned (e.g. after replacing the battery or the meter)."""

    def __init__(self, rt: HomeEMSRuntime) -> None:
        super().__init__(rt, "reset_tuning")
        self._attr_entity_category = EntityCategory.CONFIG

    async def async_press(self) -> None:
        await self.runtime.async_reset_tuning()


class ForgetEfficiencyButton(HomeEMSEntity, ButtonEntity):
    """Wipe the learned battery efficiency: the curves start again from what is measured from now on."""

    def __init__(self, rt: HomeEMSRuntime) -> None:
        b = rt.battery
        super().__init__(rt, "battery_forget_efficiency", b.subentry_id, b.name, "Battery")
        self._attr_entity_category = EntityCategory.CONFIG

    async def async_press(self) -> None:
        await self.runtime.async_forget_efficiency()


class ApplianceButton(HomeEMSEntity, ButtonEntity):
    def __init__(self, rt: HomeEMSRuntime, sid: str, key: str) -> None:
        a = rt.appliances[sid]
        super().__init__(rt, key, sid, a.name, "Appliance")
        self._key = key

    async def async_press(self) -> None:
        if self._key == "appliance_schedule":
            await self.runtime.async_schedule(self.subentry_id)
        else:
            await self.runtime.async_cancel(self.subentry_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    rt: HomeEMSRuntime = entry.runtime_data
    async_add_entities([ReplanButton(rt), ResetTuningButton(rt)])
    if rt.battery is not None:
        async_add_entities([ForgetEfficiencyButton(rt)], config_subentry_id=rt.battery.subentry_id)
    for sid in rt.appliances:
        async_add_entities(
            [ApplianceButton(rt, sid, "appliance_schedule"), ApplianceButton(rt, sid, "appliance_cancel")],
            config_subentry_id=sid,
        )
