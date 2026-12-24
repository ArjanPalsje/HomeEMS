"""Mode selects: home battery and EV chargers."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DEPARTURE_DAYS, EFF_MODES, GOAL_SOURCES, TARGET_UNITS
from .core.battery_control import BATTERY_MODES
from .core.ev import EV_MODES
from .entity import HomeEMSEntity
from .runtime import HomeEMSRuntime


class BatteryModeSelect(HomeEMSEntity, SelectEntity):
    _attr_options = BATTERY_MODES

    def __init__(self, rt: HomeEMSRuntime) -> None:
        b = rt.battery
        super().__init__(rt, "battery_mode", b.subentry_id, b.name, "Battery")

    @property
    def current_option(self) -> str | None:
        return self.runtime.battery.mode if self.runtime.battery else None

    async def async_select_option(self, option: str) -> None:
        self.runtime.set_battery_mode(option)


class BatteryEfficiencyModeSelect(HomeEMSEntity, SelectEntity):
    """Which efficiency the plan uses: the published curve, the round-trip test, or the charge and discharge test."""

    _attr_options = EFF_MODES

    def __init__(self, rt: HomeEMSRuntime) -> None:
        b = rt.battery
        super().__init__(rt, "battery_efficiency_mode", b.subentry_id, b.name, "Battery")

    @property
    def current_option(self) -> str | None:
        return self.runtime.battery.eff_mode if self.runtime.battery else None

    async def async_select_option(self, option: str) -> None:
        self.runtime.set_efficiency_mode(option)


class ChargerModeSelect(HomeEMSEntity, SelectEntity):
    _attr_options = EV_MODES

    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        c = rt.chargers[sid]
        super().__init__(rt, "ev_mode", sid, c.name, "EV charger")

    @property
    def current_option(self) -> str | None:
        return self.runtime.chargers[self.subentry_id].mode

    async def async_select_option(self, option: str) -> None:
        self.runtime.update_charger(self.subentry_id, mode=option)


class ChargerDepartureDaySelect(HomeEMSEntity, SelectEntity):
    """Charge by the next departure time, by the day after it (this charge only), or without a departure."""

    _attr_options = DEPARTURE_DAYS

    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        c = rt.chargers[sid]
        super().__init__(rt, "ev_departure_day", sid, c.name, "EV charger")

    @property
    def current_option(self) -> str | None:
        return self.runtime.chargers[self.subentry_id].departure_day

    async def async_select_option(self, option: str) -> None:
        self.runtime.update_charger(self.subentry_id, departure_day=option)


class ChargerTargetUnitSelect(HomeEMSEntity, SelectEntity):
    """The charge target as a state of charge or as a range (km, once the car plugged in is known well enough)."""

    _attr_options = TARGET_UNITS

    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        c = rt.chargers[sid]
        super().__init__(rt, "ev_target_unit", sid, c.name, "EV charger")

    @property
    def current_option(self) -> str | None:
        return self.runtime.chargers[self.subentry_id].target_unit

    async def async_select_option(self, option: str) -> None:
        self.runtime.update_charger(self.subentry_id, target_unit=option)


class ChargerGoalSourceSelect(HomeEMSEntity, SelectEntity):
    """What sets the goal: the calendar (the next event and its trip) or the fixed target and departure time."""

    _attr_options = GOAL_SOURCES

    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        c = rt.chargers[sid]
        super().__init__(rt, "ev_goal_source", sid, c.name, "EV charger")

    @property
    def current_option(self) -> str | None:
        return self.runtime.chargers[self.subentry_id].goal_source

    async def async_select_option(self, option: str) -> None:
        self.runtime.update_charger(self.subentry_id, goal_source=option)


class ProfileSelect(HomeEMSEntity, SelectEntity):
    """The profile that lies over the settings now: normal (none), or one of the profiles set up."""

    def __init__(self, rt: HomeEMSRuntime) -> None:
        super().__init__(rt, "profile")
        self._attr_options = rt.profiles.options

    @property
    def current_option(self) -> str | None:
        return self.runtime.profiles.current

    async def async_select_option(self, option: str) -> None:
        await self.runtime.profiles.async_select(option)


CAR_AUTO = "auto"


class ChargerCarSelect(HomeEMSEntity, SelectEntity):
    """Which car is at the charger: found out by its tag or plug, or chosen here until it is unplugged."""

    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        c = rt.chargers[sid]
        super().__init__(rt, "ev_car", sid, c.name, "EV charger")
        self._cars: dict[str, str] = {}
        for v in rt.vehicles.values():
            if v.charger_id == sid:
                name, n = v.name, 2
                while name in self._cars or name == CAR_AUTO:
                    name, n = f"{v.name} ({n})", n + 1
                self._cars[name] = v.subentry_id
        self._attr_options = [CAR_AUTO, *self._cars]

    @property
    def current_option(self) -> str | None:
        manual = self.runtime.chargers[self.subentry_id].car_manual
        return next((name for name, vid in self._cars.items() if vid == manual), CAR_AUTO)

    @property
    def extra_state_attributes(self) -> dict | None:
        car = self.runtime.chargers[self.subentry_id].car
        return {"car": car.name if car is not None else None}

    async def async_select_option(self, option: str) -> None:
        self.runtime.set_charger_car(self.subentry_id, self._cars.get(option))


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    rt: HomeEMSRuntime = entry.runtime_data
    if rt.profiles.profiles:
        async_add_entities([ProfileSelect(rt)])
    if rt.battery is not None:
        async_add_entities([BatteryModeSelect(rt), BatteryEfficiencyModeSelect(rt)], config_subentry_id=rt.battery.subentry_id)
    for sid in rt.chargers:
        async_add_entities([ChargerModeSelect(rt, sid), ChargerDepartureDaySelect(rt, sid), ChargerTargetUnitSelect(rt, sid),
                            ChargerGoalSourceSelect(rt, sid),
                            *([ChargerCarSelect(rt, sid)] if any(v.charger_id == sid for v in rt.vehicles.values()) else [])],
                           config_subentry_id=sid)
