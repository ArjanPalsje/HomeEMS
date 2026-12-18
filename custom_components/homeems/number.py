"""EV charging targets, flexible-load settings and battery trading limits."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.const import PERCENTAGE, UnitOfElectricCurrent, UnitOfEnergy, UnitOfLength, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import LOAD_MODELS, CONF_MAX_A, CONF_COMFORT_ENTITY, CONF_EV_SOC_ENTITY, CONF_MAX_TEMP, CONF_MIN_TEMP
from .core.efficiency_test import KIND_CURVE, KIND_ROUNDTRIP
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
            self._attr_native_min_value = float(fl.conf.get(CONF_MIN_TEMP) or 0)
            self._attr_native_max_value = float(fl.conf.get(CONF_MAX_TEMP) or 90)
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
    """How much state of charge each part of a battery test charges or discharges: one setting per test."""

    _attr_mode = NumberMode.BOX
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_native_min_value, _attr_native_max_value, _attr_native_step = 2, 20, 1

    def __init__(self, rt: HomeEMSRuntime, key: str = "battery_test_step", kind: str = KIND_ROUNDTRIP) -> None:
        b = rt.battery
        super().__init__(rt, key, b.subentry_id, b.name, "Battery")
        self._attr_entity_category = EntityCategory.CONFIG
        self._kind = kind

    @property
    def native_value(self) -> float | None:
        b = self.runtime.battery
        if b is None:
            return None
        return b.curve_pct if self._kind == KIND_CURVE else b.test_pct

    async def async_set_native_value(self, value: float) -> None:
        self.runtime.set_test_pct(value, self._kind)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    rt: HomeEMSRuntime = entry.runtime_data
    if rt.battery is not None:
        async_add_entities([BatteryTradeNumber(rt, "battery_trade_margin", "trade_margin"),
                            BatteryTradeNumber(rt, "battery_trade_reserve", "trade_reserve"),
                            BatteryTestStepNumber(rt), BatteryTestStepNumber(rt, "battery_curve_test_step", KIND_CURVE)],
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
