"""EV charging targets, flexible-load settings and battery trading limits."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.const import PERCENTAGE, UnitOfElectricCurrent, UnitOfEnergy, UnitOfLength, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import LOAD_MODELS, CONF_MAX_A, CONF_COMFORT_ENTITY, CONF_EV_SOC_ENTITY, CONF_MAX_TEMP, CONF_MIN_TEMP
from .entity import HomeEMSEntity
from .runtime import HomeEMSRuntime


class ChargerNumber(HomeEMSEntity, NumberEntity):
    _attr_mode = NumberMode.BOX

    def __init__(self, rt: HomeEMSRuntime, sid: str, key: str, attr: str, unit: str, maximum: float,
                 step: float = 1.0, minimum: float = 0.0) -> None:
        c = rt.chargers[sid]
        super().__init__(rt, key, sid, c.name, "EV charger")
        self._attr_name_attr = attr
        self._attr_native_unit_of_measurement = unit
        self._attr_native_min_value = minimum
        self._attr_native_max_value = maximum
        self._attr_native_step = step
        self._attr_device_class = {PERCENTAGE: NumberDeviceClass.BATTERY, UnitOfEnergy.KILO_WATT_HOUR: NumberDeviceClass.ENERGY,
                                   UnitOfElectricCurrent.AMPERE: NumberDeviceClass.CURRENT}.get(unit)

    @property
    def native_value(self) -> float | None:
        c = self.runtime.chargers[self.subentry_id]
        if self._attr_name_attr == "manual_soc":
            return round(c.soc.soc, 1) if c.soc.soc is not None else None
        if self._attr_name_attr == "max_current_a":
            return c.controller.limits.max_current_a  # 0 means "the charger's maximum": show what that is
        return getattr(c, self._attr_name_attr)

    async def async_set_native_value(self, value: float) -> None:
        self.runtime.update_charger(self.subentry_id, **{self._attr_name_attr: value})


class VehicleSocNumber(HomeEMSEntity, NumberEntity):
    """A car without a state of charge sensor: its state of charge entered by hand (the estimate goes on from it)."""

    _attr_mode = NumberMode.BOX
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_device_class = NumberDeviceClass.BATTERY
    _attr_native_min_value, _attr_native_max_value, _attr_native_step = 0, 100, 1

    def __init__(self, rt: HomeEMSRuntime, sid: str) -> None:
        v = rt.vehicles[sid]
        super().__init__(rt, "vehicle_manual_soc", sid, v.name, "Car")

    @property
    def native_value(self) -> float | None:
        soc = self.runtime.vehicles[self.subentry_id].soc.soc
        return round(soc, 1) if soc is not None else None

    async def async_set_native_value(self, value: float) -> None:
        self.runtime.update_vehicle(self.subentry_id, manual_soc=value)


class LoadNumber(HomeEMSEntity, NumberEntity):
    """Comfort temperature or running hours per day of a flexible load."""

    _attr_mode = NumberMode.BOX

    def __init__(self, rt: HomeEMSRuntime, sid: str, key: str, attr: str) -> None:
        fl = rt.loads[sid]
        super().__init__(rt, key, sid, fl.name, LOAD_MODELS.get(fl.kind))
        self._attr_name_attr = attr
        if attr == "comfort":
            self._attr_device_class = NumberDeviceClass.TEMPERATURE
            self._attr_native_unit_of_measurement = rt.hass.config.units.temperature_unit
            low, high = (32, 195) if "F" in str(self._attr_native_unit_of_measurement) else (0, 90)
            low, high = fl.conf.get(CONF_MIN_TEMP, low), fl.conf.get(CONF_MAX_TEMP, high)
            self._attr_native_min_value, self._attr_native_max_value = float(low), float(high)
            self._attr_native_step = 0.5
        else:
            self._attr_device_class = NumberDeviceClass.DURATION
            self._attr_native_unit_of_measurement = UnitOfTime.HOURS
            self._attr_native_min_value, self._attr_native_max_value, self._attr_native_step = 0, 24, 0.25

    @property
    def native_value(self) -> float | None:
        return getattr(self.runtime.loads[self.subentry_id], self._attr_name_attr)

    async def async_set_native_value(self, value: float) -> None:
        await self.runtime.async_update_load(self.subentry_id, **{self._attr_name_attr: value})


class BatteryTradeNumber(HomeEMSEntity, NumberEntity):
    """Trading limits of the home battery: earnings per kWh before selling, and the reserve."""

    _attr_mode = NumberMode.BOX

    def __init__(self, rt: HomeEMSRuntime, key: str, attr: str) -> None:
        b = rt.battery
        super().__init__(rt, key, b.subentry_id, b.name, "Battery")
        self._attr_name_attr = attr
        if attr == "trade_reserve":
            self._attr_device_class = NumberDeviceClass.BATTERY
            self._attr_native_unit_of_measurement = PERCENTAGE
            self._attr_native_min_value, self._attr_native_max_value, self._attr_native_step = 0, 100, 1
        else:
            self._attr_native_unit_of_measurement = f"{rt.hass.config.currency}/{UnitOfEnergy.KILO_WATT_HOUR}"
            # wide: a margin per kWh differs a lot per currency (EUR 0.05, SEK 0.5, HUF 20)
            self._attr_native_min_value, self._attr_native_max_value, self._attr_native_step = 0, 1000, 0.001

    @property
    def native_value(self) -> float | None:
        return getattr(self.runtime.battery, self._attr_name_attr) if self.runtime.battery else None

    async def async_set_native_value(self, value: float) -> None:
        key = "margin" if self._attr_name_attr == "trade_margin" else "reserve"
        self.runtime.set_battery_trading(**{key: value})


class BatteryTestStepNumber(HomeEMSEntity, NumberEntity):
    """How much state of charge each part of the round-trip test charges or discharges."""

    _attr_mode = NumberMode.BOX
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_native_min_value, _attr_native_max_value, _attr_native_step = 2, 20, 1

    def __init__(self, rt: HomeEMSRuntime) -> None:
        b = rt.battery
        super().__init__(rt, "battery_test_step", b.subentry_id, b.name, "Battery")
        self._attr_entity_category = EntityCategory.CONFIG

    @property
    def native_value(self) -> float | None:
        b = self.runtime.battery
        return b.test_pct if b is not None else None

    async def async_set_native_value(self, value: float) -> None:
        self.runtime.set_test_pct(value)


def _remove_replaced(hass: HomeAssistant, entry: ConfigEntry, rt: HomeEMSRuntime) -> None:
    """Numbers a sensor set in the settings took over (the state of charge by hand, the comfort temperature), and what
    belongs to a hot run that is off: gone from the registry too, not left behind as unavailable."""
    gone = {(sid, "ev_manual_soc") for sid, c in rt.chargers.items() if c.conf.get(CONF_EV_SOC_ENTITY)}
    gone |= {(sid, "vehicle_manual_soc") for sid, v in rt.vehicles.items() if v.conf.get(CONF_EV_SOC_ENTITY)}
    gone |= {(sid, "load_comfort_temperature") for sid, fl in rt.loads.items() if not fl.thermal or fl.conf.get(CONF_COMFORT_ENTITY)}
    gone |= {(sid, "load_daily_hours") for sid, fl in rt.loads.items() if not (fl.daily or fl.kind == "switched")}
    gone |= {(sid, key) for sid, fl in rt.loads.items() if fl.legionella is None for key in ("legionella_last", "legionella_now")}
    reg = er.async_get(hass)
    for ent in er.async_entries_for_config_entry(reg, entry.entry_id):
        if (ent.config_subentry_id, ent.translation_key) in gone:
            reg.async_remove(ent.entity_id)


def _remove_unset(hass: HomeAssistant, entry: ConfigEntry, rt: HomeEMSRuntime) -> None:
    """Controls of a part that is no longer set up (giving power back, switching phases, several batteries, profiles):
    gone too, not left behind as unavailable."""
    keep: set[tuple[str | None, str]] = set()
    if rt.profiles.profiles:
        keep.add((None, "profile"))
    for sid, c in rt.chargers.items():
        if c.v2x is not None:
            keep |= {(sid, "ev_v2x"), (sid, "ev_given_power"), (sid, "ev_given_energy")}
        if c.phase_switch is not None:
            keep.add((sid, "ev_phase_auto"))
        if any(v.charger_id == sid for v in rt.vehicles.values()):
            keep.add((sid, "ev_car"))
    keep |= {(m.subentry_id, "battery_used") for m in (rt.fleet.members if rt.fleet is not None else ())}
    mine = {"profile", "ev_v2x", "ev_given_power", "ev_given_energy", "ev_phase_auto", "ev_car", "battery_used",
            "battery_curve_test", "battery_curve_test_step"}  # the last two: a test that no longer exists
    reg = er.async_get(hass)
    for ent in er.async_entries_for_config_entry(reg, entry.entry_id):
        if ent.translation_key in mine and (ent.config_subentry_id, ent.translation_key) not in keep:
            reg.async_remove(ent.entity_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    rt: HomeEMSRuntime = entry.runtime_data
    _remove_replaced(hass, entry, rt)
    _remove_unset(hass, entry, rt)
    if rt.battery is not None:
        async_add_entities([BatteryTradeNumber(rt, "battery_trade_margin", "trade_margin"),
                            BatteryTradeNumber(rt, "battery_trade_reserve", "trade_reserve"),
                            BatteryTestStepNumber(rt)],
                           config_subentry_id=rt.battery.subentry_id)
    for sid, c in rt.chargers.items():
        entities = [
            ChargerNumber(rt, sid, "ev_target_soc", "target_soc", PERCENTAGE, 100),
            ChargerNumber(rt, sid, "ev_target_km", "target_km", UnitOfLength.KILOMETERS, 1500, 10),
            ChargerNumber(rt, sid, "ev_min_soc", "min_soc", PERCENTAGE, 100),
            ChargerNumber(rt, sid, "ev_energy_target", "energy_target_kwh", UnitOfEnergy.KILO_WATT_HOUR, 200, 0.5),
            ChargerNumber(rt, sid, "ev_max_current", "max_current_a", UnitOfElectricCurrent.AMPERE,
                          float(c.conf.get(CONF_MAX_A) or 32), 1, c.controller.limits.min_current_a),
            ChargerNumber(rt, sid, "ev_price_cap", "price_cap", f"{rt.hass.config.currency}/{UnitOfEnergy.KILO_WATT_HOUR}", 1000, 0.001),
            ChargerNumber(rt, sid, "ev_priority_kwh", "priority_kwh", UnitOfEnergy.KILO_WATT_HOUR, 100, 1),
        ]
        if not c.conf.get(CONF_EV_SOC_ENTITY):
            entities.append(ChargerNumber(rt, sid, "ev_manual_soc", "manual_soc", PERCENTAGE, 100))
        async_add_entities(entities, config_subentry_id=sid)
    for sid, v in rt.vehicles.items():
        if not v.conf.get(CONF_EV_SOC_ENTITY):
            async_add_entities([VehicleSocNumber(rt, sid)], config_subentry_id=sid)
    for sid, fl in rt.loads.items():
        entities: list[NumberEntity] = []
        if fl.thermal and not fl.conf.get(CONF_COMFORT_ENTITY):
            entities.append(LoadNumber(rt, sid, "load_comfort_temperature", "comfort"))
        if fl.daily or fl.kind == "switched":
            entities.append(LoadNumber(rt, sid, "load_daily_hours", "daily_hours"))
        if entities:
            async_add_entities(entities, config_subentry_id=sid)
