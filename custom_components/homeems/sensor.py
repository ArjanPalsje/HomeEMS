"""HomeEMS sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
import time
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import MATCH_ALL, PERCENTAGE, EntityCategory, UnitOfElectricCurrent, UnitOfEnergy, UnitOfPower, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import LOAD_MODELS, CONF_CHARGER_ENERGY, CONF_CHARGER_POWER, CONF_CONNECTED_ENTITY
from .core.appliance import JOB_STATES
from .core.flexload import LEVELS
from .core.hybrid_heat import ELECTRIC, GAS
from .entity import HomeEMSEntity
from .hybrid import HybridHeat
from .runtime import HomeEMSRuntime

PRICE_UNIT_SUFFIX = "/kWh"


def _ts(value: float | None) -> datetime | None:
    return dt_util.utc_from_timestamp(value) if value else None


def _round(value: float | None, digits: int = 0) -> float | None:
    return None if value is None else round(value, digits)


@dataclass(frozen=True, kw_only=True)
class EMSSensorDescription(SensorEntityDescription):
    value_fn: Callable[[HomeEMSRuntime, Any], Any]
    attrs_fn: Callable[[HomeEMSRuntime, Any], dict | None] | None = None
    price: bool = False


def _today_window(rt: HomeEMSRuntime) -> tuple[float, float]:
    start = dt_util.start_of_local_day()
    return start.timestamp(), (start + timedelta(days=1)).timestamp()


def _plan_attrs(rt: HomeEMSRuntime, _: Any) -> dict:
    plan = rt.plan
    if plan is None:
        return {"error": rt.plan_error}
    slots = []
    disp = {d.start: d for d in (plan.battery.dispatch if plan.battery and plan.battery.valid else [])}
    for s in plan.slots:
        d = disp.get(s.start)
        slots.append({
            "start": dt_util.utc_from_timestamp(s.start).isoformat(),
            "end": dt_util.utc_from_timestamp(s.end).isoformat(),
            "import_price": round(s.import_price, 5), "export_price": round(s.export_price, 5),
            "house_w": round(s.loads.get("house", 0)), "solar_w": round(s.solar_w),
            "planned_loads_w": {k: round(v) for k, v in s.loads.items() if k != "house" and v > 0},
            "battery_w": round(d.battery_w) if d else None, "grid_w": round(d.grid_w) if d else None,
            "soc": round(d.soc, 1) if d else None, "action": d.action if d else None,
        })
    windows = plan.battery.charge_windows() if plan.battery and plan.battery.valid else []
    return {
        "created": dt_util.utc_from_timestamp(plan.created).isoformat(),
        "horizon_end": dt_util.utc_from_timestamp(plan.horizon_end).isoformat() if plan.horizon_end else None,
        "valid": plan.valid, "reason": plan.reason or rt.plan_error,
        "cost": _round(plan.battery.cost, 2) if plan.battery else None,
        "cost_without_battery": _round(plan.battery.cost_without_battery, 2) if plan.battery else None,
        "charge_windows": [{"start": dt_util.utc_from_timestamp(w["start"]).isoformat(),
                            "end": dt_util.utc_from_timestamp(w["end"]).isoformat(),
                            "energy_kwh": round(w["energy_kwh"], 2), "target_soc": round(w["target_soc"], 1)}
                           for w in windows],
        "slots": slots,
    }


def _plan_state(rt: HomeEMSRuntime, _: Any) -> str | None:
    if rt.plan is None or not rt.plan.valid:
        return "invalid"
    if rt.plan.battery and rt.plan.battery.valid:
        d = rt.plan.battery.slot_at(time.time())
        return d.action if d else "idle"
    return "no_battery"


def _next_window(rt: HomeEMSRuntime, which: str) -> datetime | None:
    plan = rt.plan
    if plan is None or plan.battery is None or not plan.battery.valid:
        return None
    now = time.time()
    for w in plan.battery.charge_windows():
        if w["end"] > now:
            return _ts(w[which])
    return None


MAIN_SENSORS: tuple[EMSSensorDescription, ...] = (
    EMSSensorDescription(key="status", value_fn=lambda rt, _: rt.status,
                         attrs_fn=lambda rt, _: {"control_active": rt.active, "plan_error": rt.plan_error}),
    EMSSensorDescription(key="plan", value_fn=_plan_state, attrs_fn=_plan_attrs),
    EMSSensorDescription(key="self_tuning_status", value_fn=lambda rt, _: rt.tuning_info()["state"],
                         device_class=SensorDeviceClass.ENUM, options=["learning", "tuned", "off"],
                         entity_category=EntityCategory.DIAGNOSTIC,
                         attrs_fn=lambda rt, _: {k: v for k, v in rt.tuning_info().items() if k not in ("state", "enabled")}),
    EMSSensorDescription(key="import_price", value_fn=lambda rt, _: _round(rt.import_price, 5),
                         # known / predicted / unknown: only a known price now is acted on
                         attrs_fn=lambda rt, _: {"price_quality": rt.price_quality},
                         state_class=SensorStateClass.MEASUREMENT, price=True, suggested_display_precision=3),
    EMSSensorDescription(key="export_price", value_fn=lambda rt, _: _round(rt.export_price, 5),
                         state_class=SensorStateClass.MEASUREMENT, price=True, suggested_display_precision=3),
    EMSSensorDescription(key="grid_power", value_fn=lambda rt, _: _round(rt.grid_w),
                         device_class=SensorDeviceClass.POWER, native_unit_of_measurement=UnitOfPower.WATT,
                         state_class=SensorStateClass.MEASUREMENT, entity_registry_enabled_default=False),
    EMSSensorDescription(key="free_current", value_fn=lambda rt, _: _round(rt.free_current_a, 1),
                         # how each phase is known (measured / unknown / worst_case / estimated) and the writes'
                         # state: the room shown is only as good as these
                         attrs_fn=lambda rt, _: rt.phase_info(),
                         device_class=SensorDeviceClass.CURRENT,
                         native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
                         state_class=SensorStateClass.MEASUREMENT, entity_registry_enabled_default=False),
    EMSSensorDescription(key="savings_total", value_fn=lambda rt, _: round(rt.savings_total, 2),
                         device_class=SensorDeviceClass.MONETARY, state_class=SensorStateClass.TOTAL,
                         attrs_fn=lambda rt, _: {"battery": round(rt.savings_battery, 2), "solar": round(rt.savings_solar, 2)}),
    EMSSensorDescription(key="consumption_forecast_today",
                         value_fn=lambda rt, _: round(rt.consumption.energy_kwh(*_today_window(rt)), 2),
                         device_class=SensorDeviceClass.ENERGY, native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
                         attrs_fn=lambda rt, _: {"history_days": rt.consumption.days}),
    EMSSensorDescription(key="next_charge_window_start", value_fn=lambda rt, _: _next_window(rt, "start"),
                         device_class=SensorDeviceClass.TIMESTAMP),
    EMSSensorDescription(key="next_charge_window_end", value_fn=lambda rt, _: _next_window(rt, "end"),
                         device_class=SensorDeviceClass.TIMESTAMP),
)

BATTERY_SENSORS: tuple[EMSSensorDescription, ...] = (
    EMSSensorDescription(key="battery_setpoint", value_fn=lambda rt, b: round(b.setpoint_w),
                         device_class=SensorDeviceClass.POWER, native_unit_of_measurement=UnitOfPower.WATT,
                         state_class=SensorStateClass.MEASUREMENT),
    EMSSensorDescription(key="battery_reason", value_fn=lambda rt, b: b.decision.reason if b.decision else None,
                         attrs_fn=lambda rt, b: {"last_message": b.last_message,
                                                 "last_error": b.adapter.last_error}),
    EMSSensorDescription(key="battery_charge_cost", value_fn=lambda rt, b: _round(b.ledger.average, 4),
                         price=True, state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=3,
                         attrs_fn=lambda rt, b: {"stored_kwh": round(b.ledger.energy_kwh, 3)}),
)

CHARGER_SENSORS: tuple[EMSSensorDescription, ...] = (
    EMSSensorDescription(key="ev_soc", value_fn=lambda rt, c: _round(c.soc.soc, 1),
                         device_class=SensorDeviceClass.BATTERY, native_unit_of_measurement=PERCENTAGE,
                         state_class=SensorStateClass.MEASUREMENT,
                         attrs_fn=lambda rt, c: {"estimated": c.soc.estimated, "last_real_soc": c.soc.anchor_soc,
                                                 "last_real_soc_at": _ts(c.soc.anchor_t).isoformat() if c.soc.anchor_t else None,
                                                 "delivered_since_kwh": round(c.soc.delivered_kwh, 2)}),
    EMSSensorDescription(key="ev_current_setpoint", value_fn=lambda rt, c: c.current_a,
                         device_class=SensorDeviceClass.CURRENT,
                         native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
                         state_class=SensorStateClass.MEASUREMENT,
                         attrs_fn=lambda rt, c: {"wanted_a": round(c.wanted_a, 1), "reason": c.reason,
                                                 "last_error": c.adapter.last_error,
                                                 # used by the bundled EV charging report card
                                                 "energy_entity": c.conf.get(CONF_CHARGER_ENERGY),
                                                 "power_entity": c.conf.get(CONF_CHARGER_POWER),
                                                 "connected_entity": c.conf.get(CONF_CONNECTED_ENTITY)}),
    EMSSensorDescription(key="ev_energy_needed", value_fn=lambda rt, c: round(c.energy_needed_kwh(), 2),
                         device_class=SensorDeviceClass.ENERGY, native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR),
    EMSSensorDescription(key="ev_planned_energy", value_fn=lambda rt, c: round(c.planned_kwh, 2),
                         device_class=SensorDeviceClass.ENERGY, native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
                         attrs_fn=lambda rt, c: {"shortfall_kwh": round(c.shortfall_kwh, 2), "slots": [
                             {"start": _ts(s).isoformat(), "end": _ts(e).isoformat(), "power_w": round(w)}
                             for s, e, w in c.plan_power]}),
    EMSSensorDescription(key="ev_next_charge", value_fn=lambda rt, c: _ts(c.next_start),
                         device_class=SensorDeviceClass.TIMESTAMP),
)

V2X_SENSORS: tuple[EMSSensorDescription, ...] = (
    EMSSensorDescription(key="ev_given_power", value_fn=lambda rt, c: round(c.v2x.power_w),
                         device_class=SensorDeviceClass.POWER, native_unit_of_measurement=UnitOfPower.WATT,
                         state_class=SensorStateClass.MEASUREMENT, attrs_fn=lambda rt, c: c.v2x.info()),
    EMSSensorDescription(key="ev_given_energy", value_fn=lambda rt, c: round(c.v2x.kwh_total, 2),
                         device_class=SensorDeviceClass.ENERGY, native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
                         state_class=SensorStateClass.TOTAL_INCREASING),
)

APPLIANCE_SENSORS: tuple[EMSSensorDescription, ...] = (
    EMSSensorDescription(key="appliance_status", value_fn=lambda rt, a: a.status,
                         device_class=SensorDeviceClass.ENUM, options=JOB_STATES,
                         attrs_fn=lambda rt, a: {
                             "message": a.job.message if a.job else None,
                             "finish_by": _ts(a.job.finish_by).isoformat() if a.job else None,
                             "planned_cost": _round(a.job.planned_cost, 3) if a.job else None,
                             "cost_if_started_now": _round(a.job.cost_if_now, 3) if a.job else None,
                             "measured_kwh": round(a.job.measured_kwh, 3) if a.job else None,
                             "learned_runs": len(a.learned.runs),
                         }),
    EMSSensorDescription(key="appliance_planned_start",
                         value_fn=lambda rt, a: _ts(a.job.planned_start) if a.job and a.job.status == "waiting" else None,
                         device_class=SensorDeviceClass.TIMESTAMP),
    EMSSensorDescription(key="appliance_expected_energy", value_fn=lambda rt, a: round(a.profile().energy_kwh, 2),
                         device_class=SensorDeviceClass.ENERGY, native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
                         entity_category=EntityCategory.DIAGNOSTIC,
                         attrs_fn=lambda rt, a: {"duration_min": round(a.profile().duration_s / 60)}),
)

LOAD_SENSORS: tuple[EMSSensorDescription, ...] = (
    EMSSensorDescription(key="load_status", value_fn=lambda rt, fl: fl.level,
                         device_class=SensorDeviceClass.ENUM, options=LEVELS,
                         attrs_fn=lambda rt, fl: {
                             "reason": fl.reason, "temperature": fl.adapter.temperature(),
                             "comfort_temperature": fl.comfort_now(), "controlled": fl.enabled and rt.active,
                             "planned_hours": round(fl.planned_s / 3600, 2), "shortfall_hours": round(fl.shortfall_s / 3600, 2),
                         }),
    EMSSensorDescription(key="load_target_temperature", value_fn=lambda rt, fl: fl.target,
                         device_class=SensorDeviceClass.TEMPERATURE, state_class=SensorStateClass.MEASUREMENT),
    EMSSensorDescription(key="load_run_today", value_fn=lambda rt, fl: round(fl.run_today_s / 3600, 2),
                         device_class=SensorDeviceClass.DURATION, native_unit_of_measurement=UnitOfTime.HOURS,
                         attrs_fn=lambda rt, fl: {"period_end": _ts(fl.period_end).isoformat() if fl.period_end else None}),
)


LEGIONELLA_SENSOR = EMSSensorDescription(
    key="legionella_last", value_fn=lambda rt, fl: _ts(fl.legionella.last_t), device_class=SensorDeviceClass.TIMESTAMP,
    attrs_fn=lambda rt, fl: {
        "running": fl.legionella.active, "ready_before": _ts(fl.legionella.deadline(time.time())).isoformat(timespec="minutes"),
        "planned_start": _ts(fl.legionella.planned).isoformat() if fl.legionella.planned else None,
        "last_run_failed": fl.legionella.failed_t is not None})


def _hybrid_attrs(rt: HomeEMSRuntime, hp: HybridHeat) -> dict:
    h = hp.hours[0] if hp.hours else None
    return {"advice": hp.wanted, "reason": hp.reason, "controlled": hp.enabled and rt.active, "gas_price": hp.gas_price(),
            "heat_from_electricity": _round(h.cost_electric, 4) if h else None, "heat_from_gas": _round(h.cost_gas, 4) if h else None,
            "cop": _round(h.cop, 2) if h else None, "outdoor_c": _round(h.outdoor_c, 1) if h else None,
            "hours": [{"start": _ts(a).isoformat(), "end": _ts(b).isoformat(), "source": s} for a, b, s in hp.runs()]}  # type: ignore[union-attr]


HYBRID_SENSOR = EMSSensorDescription(key="hybrid_source", value_fn=lambda rt, hp: hp.source(), attrs_fn=_hybrid_attrs,
                                     device_class=SensorDeviceClass.ENUM, options=[ELECTRIC, GAS])


class EMSSensor(HomeEMSEntity, SensorEntity):
    entity_description: EMSSensorDescription
    _unrecorded_attributes = frozenset({"slots", "charge_windows", "hours"})

    def __init__(self, runtime: HomeEMSRuntime, desc: EMSSensorDescription, obj: Any = None,
                 subentry_id: str | None = None, device_name: str | None = None, model: str | None = None) -> None:
        super().__init__(runtime, desc.key, subentry_id, device_name, model)
        self.entity_description = desc
        self._obj = obj
        if desc.price:
            self._attr_native_unit_of_measurement = f"{runtime.hass.config.currency}{PRICE_UNIT_SUFFIX}"
        if desc.device_class == SensorDeviceClass.MONETARY:
            self._attr_native_unit_of_measurement = runtime.hass.config.currency
        if desc.device_class == SensorDeviceClass.TEMPERATURE:
            self._attr_native_unit_of_measurement = runtime.hass.config.units.temperature_unit

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.runtime, self._obj)

    @property
    def extra_state_attributes(self) -> dict | None:
        fn = self.entity_description.attrs_fn
        return fn(self.runtime, self._obj) if fn else None


class EMSDetailSensor(EMSSensor):
    """A sensor whose many attributes change all the time (what self-tuning learned): to look at now, not for the
    database, and not written every second."""

    _unrecorded_attributes = frozenset({MATCH_ALL})
    _details_every_s = 60.0


VEHICLE_SENSORS: tuple[EMSSensorDescription, ...] = (
    EMSSensorDescription(key="vehicle_soc", value_fn=lambda rt, v: _round(v.soc.soc, 1),
                         device_class=SensorDeviceClass.BATTERY, native_unit_of_measurement=PERCENTAGE,
                         state_class=SensorStateClass.MEASUREMENT,
                         attrs_fn=lambda rt, v: {"estimated": v.soc.estimated, "last_real_soc": v.soc.anchor_soc,
                                                 "last_real_soc_at": _ts(v.soc.anchor_t).isoformat() if v.soc.anchor_t else None,
                                                 "delivered_since_kwh": round(v.soc.delivered_kwh, 2),
                                                 "charging_now": any(c.car is v for c in rt.chargers.values()),
                                                 "tag": ", ".join(v.tags), "tags": v.tags}),
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    rt: HomeEMSRuntime = entry.runtime_data
    for v in rt.vehicles.values():
        async_add_entities([EMSSensor(rt, d, v, v.subentry_id, v.name, "Car") for d in VEHICLE_SENSORS],
                           config_subentry_id=v.subentry_id)
    async_add_entities([(EMSDetailSensor if d.key == "self_tuning_status" else EMSSensor)(rt, d) for d in MAIN_SENSORS])
    if rt.battery is not None:
        b = rt.battery
        async_add_entities([EMSSensor(rt, d, b, b.subentry_id, b.name, "Battery") for d in BATTERY_SENSORS],
                           config_subentry_id=b.subentry_id)
    for c in rt.chargers.values():
        async_add_entities([EMSSensor(rt, d, c, c.subentry_id, c.name, "EV charger")
                            for d in (*CHARGER_SENSORS, *(V2X_SENSORS if c.v2x is not None else ()))],
                           config_subentry_id=c.subentry_id)
    for a in rt.appliances.values():
        async_add_entities([EMSSensor(rt, d, a, a.subentry_id, a.name, "Appliance") for d in APPLIANCE_SENSORS],
                           config_subentry_id=a.subentry_id)
    for fl in rt.loads.values():
        descs = [d for d in LOAD_SENSORS if fl.thermal or d.key != "load_target_temperature"]
        descs += [LEGIONELLA_SENSOR] if fl.legionella is not None else []
        async_add_entities([EMSSensor(rt, d, fl, fl.subentry_id, fl.name, LOAD_MODELS.get(fl.kind)) for d in descs],
                           config_subentry_id=fl.subentry_id)
    for hp in rt.hybrids.values():
        async_add_entities([EMSSensor(rt, HYBRID_SENSOR, hp, hp.subentry_id, hp.name, LOAD_MODELS[hp.kind])],
                           config_subentry_id=hp.subentry_id)
