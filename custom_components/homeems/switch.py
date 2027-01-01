"""Switches: control active (vs. shadow mode) and appliance auto-scheduling."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_READY_ENTITY, DOMAIN, KIND_HYBRID, LOAD_MODELS
from .core.efficiency_test import TestRefused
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


class SelfTuningSwitch(HomeEMSEntity, SwitchEntity):
    """On: HomeEMS tunes its control loop and learns efficiencies and device power itself."""

    def __init__(self, rt: HomeEMSRuntime) -> None:
        super().__init__(rt, "self_tuning")
        self._attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self) -> bool:
        return self.runtime.self_tuning

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.runtime.async_set_self_tuning(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.runtime.async_set_self_tuning(False)


class BatteryTradingSwitch(HomeEMSEntity, SwitchEntity):
    """On: the battery may also sell stored energy to the grid when the plan finds that it pays."""

    def __init__(self, rt: HomeEMSRuntime) -> None:
        b = rt.battery
        super().__init__(rt, "battery_trading", b.subentry_id, b.name, "Battery")

    @property
    def is_on(self) -> bool:
        return bool(self.runtime.battery and self.runtime.battery.trading)

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.runtime.set_battery_trading(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.runtime.set_battery_trading(False)


class EfficiencyTestSwitch(HomeEMSEntity, SwitchEntity):
    """On: the round-trip test runs: the battery charges and discharges a fixed share at a few powers."""

    def __init__(self, rt: HomeEMSRuntime) -> None:
        b = rt.battery
        super().__init__(rt, "battery_efficiency_test", b.subentry_id, b.name, "Battery")

    @property
    def is_on(self) -> bool:
        b = self.runtime.battery
        return bool(b and b.test and b.test.active)

    async def async_turn_on(self, **kwargs: Any) -> None:
        try:
            self.runtime.start_efficiency_test()
        except TestRefused as err:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key=f"efficiency_test_{err.reason}") from err

    async def async_turn_off(self, **kwargs: Any) -> None:
        if self.is_on:
            self.runtime.stop_efficiency_test()


class EfficiencyLearningSwitch(HomeEMSEntity, SwitchEntity):
    """On: what everyday use measures adjusts the battery's efficiency, whichever curve is used."""

    def __init__(self, rt: HomeEMSRuntime) -> None:
        b = rt.battery
        super().__init__(rt, "battery_efficiency_learning", b.subentry_id, b.name, "Battery")
        self._attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self) -> bool:
        return bool(self.runtime.battery and self.runtime.battery.eff_learning)

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.runtime.set_efficiency_learning(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.runtime.set_efficiency_learning(False)


class AutoScheduleSwitch(HomeEMSEntity, SwitchEntity):
    """Plan automatically as soon as the appliance reports it is ready."""

    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        a = rt.appliances[sid]
        super().__init__(rt, "appliance_auto_schedule", sid, a.name, "Appliance")

    @property
    def is_on(self) -> bool:
        return self.runtime.appliances[self.subentry_id].auto_schedule

    async def async_turn_on(self, **kwargs: Any) -> None:
        if not self.runtime.appliances[self.subentry_id].conf.get(CONF_READY_ENTITY):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="auto_schedule_no_ready")
        self.runtime.update_appliance(self.subentry_id, auto_schedule=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.runtime.update_appliance(self.subentry_id, auto_schedule=False)


class LoadControlSwitch(HomeEMSEntity, SwitchEntity):
    """Off: HomeEMS leaves this device alone (a thermostat goes back to comfort)."""

    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        fl = rt.loads[sid]
        super().__init__(rt, "load_control", sid, fl.name, LOAD_MODELS.get(fl.kind))

    @property
    def is_on(self) -> bool:
        return self.runtime.loads[self.subentry_id].enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.runtime.async_update_load(self.subentry_id, enabled=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.runtime.async_update_load(self.subentry_id, enabled=False)


class HybridControlSwitch(HomeEMSEntity, SwitchEntity):
    """Off: HomeEMS gives the heat pump its own source back and leaves it alone."""

    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        super().__init__(rt, "load_control", sid, rt.hybrids[sid].name, LOAD_MODELS[KIND_HYBRID])

    @property
    def is_on(self) -> bool:
        return self.runtime.hybrids[self.subentry_id].enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.runtime.update_hybrid(self.subentry_id, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.runtime.update_hybrid(self.subentry_id, False)


class ChargerPauseSwitch(HomeEMSEntity, SwitchEntity):
    """On: charging is paused by hand until switched off again; the charging mode stays as it was."""

    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        c = rt.chargers[sid]
        super().__init__(rt, "ev_paused", sid, c.name, "EV charger")

    @property
    def is_on(self) -> bool:
        return self.runtime.chargers[self.subentry_id].paused

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.runtime.update_charger(self.subentry_id, paused=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.runtime.update_charger(self.subentry_id, paused=False)


class ChargerChargeOnSwitch(HomeEMSEntity, SwitchEntity):
    """On: charge on at full power past the (estimated) target, until the car stops taking power or is unplugged.
    For when the estimated state of charge is off."""

    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        c = rt.chargers[sid]
        super().__init__(rt, "ev_charge_on", sid, c.name, "EV charger")

    @property
    def is_on(self) -> bool:
        return self.runtime.chargers[self.subentry_id].charge_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.runtime.update_charger(self.subentry_id, charge_on=True, charge_on_idle_s=0.0)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.runtime.update_charger(self.subentry_id, charge_on=False, charge_on_idle_s=0.0)


class ChargerV2XSwitch(HomeEMSEntity, SwitchEntity):
    """On: the car may give power back when the plan finds that it pays."""

    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        super().__init__(rt, "ev_v2x", sid, rt.chargers[sid].name, "EV charger")

    @property
    def is_on(self) -> bool:
        return self.runtime.chargers[self.subentry_id].v2x.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.runtime.set_v2x(self.subentry_id, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.runtime.set_v2x(self.subentry_id, False)


class ChargerPhaseSwitch(HomeEMSEntity, SwitchEntity):
    """On: HomeEMS switches the charger between one and all phases."""

    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        super().__init__(rt, "ev_phase_auto", sid, rt.chargers[sid].name, "EV charger")

    @property
    def is_on(self) -> bool:
        return self.runtime.chargers[self.subentry_id].phase_auto

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.runtime.set_phase_auto(self.subentry_id, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.runtime.set_phase_auto(self.subentry_id, False)


class BatteryUsedSwitch(HomeEMSEntity, SwitchEntity):
    """One of several batteries. Off: HomeEMS stops it and leaves it alone."""

    def __init__(self, rt: HomeEMSRuntime, member) -> None:
        name = rt.battery.name if member.subentry_id == rt.battery.subentry_id else member.name
        super().__init__(rt, "battery_used", member.subentry_id, name, "Battery")
        self._member = member

    @property
    def is_on(self) -> bool:
        return self._member.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.runtime.async_use_battery(self.subentry_id, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.runtime.async_use_battery(self.subentry_id, False)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    rt: HomeEMSRuntime = entry.runtime_data
    async_add_entities([ControlSwitch(rt), SelfTuningSwitch(rt)])
    if rt.battery is not None:
        async_add_entities([BatteryTradingSwitch(rt), EfficiencyTestSwitch(rt), EfficiencyLearningSwitch(rt)],
                           config_subentry_id=rt.battery.subentry_id)
    for sid in rt.appliances:
        async_add_entities([AutoScheduleSwitch(rt, sid)], config_subentry_id=sid)
    for sid in rt.loads:
        async_add_entities([LoadControlSwitch(rt, sid)], config_subentry_id=sid)
    for sid in rt.hybrids:
        async_add_entities([HybridControlSwitch(rt, sid)], config_subentry_id=sid)
    for sid in rt.chargers:
        c = rt.chargers[sid]
        async_add_entities([ChargerPauseSwitch(rt, sid), ChargerChargeOnSwitch(rt, sid),
                            *([ChargerV2XSwitch(rt, sid)] if c.v2x is not None else []),
                            *([ChargerPhaseSwitch(rt, sid)] if c.phase_switch is not None else [])], config_subentry_id=sid)
    for m in rt.fleet.members if rt.fleet is not None else ():
        async_add_entities([BatteryUsedSwitch(rt, m)], config_subentry_id=m.subentry_id)
