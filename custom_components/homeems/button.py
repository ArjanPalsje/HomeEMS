"""Buttons: replan, reset self-tuning, schedule / cancel an appliance."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, LOAD_MODELS
from .core.efficiency_test import TestRefused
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


class BatteryTestButton(HomeEMSEntity, ButtonEntity):
    """Pause the running battery test, or resume a paused one (the part that was going on starts again)."""

    def __init__(self, rt: HomeEMSRuntime, key: str) -> None:
        b = rt.battery
        super().__init__(rt, key, b.subentry_id, b.name, "Battery")
        self._key = key

    async def async_press(self) -> None:
        if self._key == "battery_test_pause":
            self.runtime.pause_efficiency_test()
            return
        try:
            self.runtime.resume_efficiency_test()
        except TestRefused as err:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key=f"efficiency_test_{err.reason}") from err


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


class LegionellaButton(HomeEMSEntity, ButtonEntity):
    """The hot run against legionella now, whatever the price."""

    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        fl = rt.loads[sid]
        super().__init__(rt, "legionella_now", sid, fl.name, LOAD_MODELS.get(fl.kind))

    async def async_press(self) -> None:
        if not self.runtime.start_legionella(self.subentry_id):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="legionella_not_controlled")


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    rt: HomeEMSRuntime = entry.runtime_data
    async_add_entities([ReplanButton(rt), ResetTuningButton(rt)])
    if rt.battery is not None:
        async_add_entities([ForgetEfficiencyButton(rt), BatteryTestButton(rt, "battery_test_pause"),
                            BatteryTestButton(rt, "battery_test_resume")], config_subentry_id=rt.battery.subentry_id)
    for sid, fl in rt.loads.items():
        if fl.legionella is not None:
            async_add_entities([LegionellaButton(rt, sid)], config_subentry_id=sid)
    for sid in rt.appliances:
        async_add_entities(
            [ApplianceButton(rt, sid, "appliance_schedule"), ApplianceButton(rt, sid, "appliance_cancel")],
            config_subentry_id=sid,
        )
