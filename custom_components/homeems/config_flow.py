"""Config flow, options flow and subentry flows for HomeEMS.

* Main flow: grid connection -> tariff -> forecasts. Creates the hub.
* Options (menu): one form per topic, see ``async_step_init`` of the options flow.
* Subentries (added from the integration page): the solar panels (one), and home
  batteries, EV chargers, cars, appliances and profiles (any number of each).
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry, ConfigFlow, ConfigFlowResult, ConfigSubentryFlow, OptionsFlow, SubentryFlowResult,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector as sel
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from .adapters import price_source
from .adapters.sources import build_tariff, solar_forecast_entries, tariff_type
from . import ownership
from .adapters.flexload import FlexLoadAdapter
from .core.co2 import MODE_OFF, MODES as CO2_MODES
from .core.consumption import RESERVE_MODES
from .core.ev import SUN_MODES
from .core.sun_room import ROOM_LEVELS
from .const import (
    TUNING,
    CONF_ANOMALY_NOTICE, CONF_ANOMALY_SENSITIVITY, CONF_CO2_ENTITY, CONF_CO2_MODE, CONF_CO2_PRICE, CONF_DECISION_LOG, CONF_TECH_LOG, CONF_TECH_LOG_DAYS,
    CONF_EV_HARD_LIMIT, CONF_EV_HARD_LIMIT_TRIP, CONF_LEARN_THERMAL, CONF_LOOKBACK, CONF_NOTIFY_BUTTONS, CONF_NOTIFY_PEOPLE,
    CONF_OUTDOOR_TEMP, CONF_PEAK_FLOOR_W, CONF_PEAK_GUARD, CONF_PEAK_PRICE, CONF_RESERVE_MODE, CONF_WEATHER_LEARN,
    CONF_WEEK_REPORT, CONF_WEEK_REPORT_DAY, CONF_WEEK_REPORT_TIME, SENSITIVITIES, WEATHER_ENTITIES, WEATHER_MODES,
    CONF_IMPORT_LIMIT_W, CONF_PRICE_PERIODS, CONF_SOLAR_PLANES, TARIFF_PERIODS, WEEKDAYS,
    CONF_GRID_FAST_INVERT,
    CONF_DISPLAY_BATTERY, CONF_DISPLAY_GRID, CONF_DISPLAY_SOLAR, DISPLAY_METERS, CONF_DEBUG_TAB, CONF_HOUSE_METERS, HOUSE_METERS, with_old_choices, CONF_AUTO_DELAYS,
    CONF_PI_FAST_STEP,
    SOLAR_PRESETS,
    SUBENTRY_SOLAR, SUBENTRY_VEHICLE, CONF_VEHICLE_CHARGER, CONF_VEHICLE_TAG, CONF_VEHICLE_TAG_ENTITY,
    CONF_VEHICLE_OWN_SETTINGS, CONF_VEHICLE_PLUG_ENTITY, CONF_VEHICLE_V2X, CONF_VEHICLE_V2X_MIN_SOC,
    CONF_V2X_EFFICIENCY, CONF_V2X_INVERT, CONF_V2X_MARGIN, CONF_V2X_MAX_W, CONF_V2X_MIN_SOC, CONF_V2X_MODE,
    CONF_PAUSE_BY_CURRENT, CONF_PHASE_ENTITY, CONF_PHASE_INTERVAL_MIN, CONF_PHASE_MANY, CONF_PHASE_ONE, CONF_V2X_POWER,
    CONF_V2X_OPTION_CHARGE, CONF_V2X_OPTION_DISCHARGE, CONF_V2X_OPTION_ENTITY, CONF_V2X_SETPOINT, CONF_V2X_WEAR,
    V2X_MODES, V2X_OFF,
    CONF_PROFILE_BATTERY_MODE, CONF_PROFILE_EV_MODE, CONF_PROFILE_EV_TARGET, CONF_PROFILE_KIND, CONF_PROFILE_NO_V2X,
    CONF_PROFILE_PAUSE, CONF_PROFILE_RESERVE_SOC, CONF_PROFILE_SETBACK, CONF_PROFILE_SOLAR_VALUE, CONF_PROFILE_TRADING,
    CONF_PROFILE_TRIGGER, CONF_PROFILE_TRIGGER_STATES, PROFILE_KINDS, PROFILE_PRESETS, SUBENTRY_PROFILE,
    ACTUATOR_BUTTON, ACTUATOR_NONE, ACTUATOR_SCRIPT, ACTUATOR_SELECT, ACTUATOR_SWITCH, CONF_START_OPTION, CONF_ENABLE_INVERT,
    CONF_PRICE_AREA, CONF_PRICE_ENTITIES, CONF_PRICE_INTERVAL, CONF_PRICE_SOURCE, EXPORT_SERVICE, PRICE_HOUR, PRICE_QUARTER, TARIFF_SERVICE,
    PRESET_HOME_CONNECT, PRESET_LEKTRICO, PRESET_LG, PRESET_MIELE_CORE, PRESET_NRGKICK, PRESET_OPENEVSE, PRESET_RENAULT,
    PRESET_SMARTTHINGS, PRESET_SOLAREDGE_CORE, PRESET_TESLA_FLEET, PRESET_TESLEMETRY, PRESET_TESSIE, PRESET_V2C, PRESET_VOLVO,
    CONF_ACTUATOR, CONF_ALLOW_EXPORT,
    CONF_TRADE_MAX_EXPORT_W, CONF_TRADE_MIN_MARGIN, CONF_TRADE_RESERVE_SOC,
    CONF_ALLOW_GRID_CHARGE, CONF_KEEP_SUN_ROOM, CONF_SUN_ROOM_LEVEL, CONF_AUTO_SCHEDULE, CONF_BATTERY_MAY_SUPPLY, CONF_BAT_CHARGE_ENERGY, CONF_BAT_DISCHARGE_ENERGY, CONF_AC_ENERGY, CONF_AC_POWER, CONF_BATTERY_POWER,
    CONF_BATTERY_POWER_INVERT, CONF_BATTERY_DELAY_S, CONF_BATTERY_FAST_POWER, CONF_BATTERY_FAST_INVERT, CONF_BATTERY_FAST_DELAY_S,
    CONF_SOLAR_DELAY_S, CONF_SOLAR_FAST_POWER, CONF_SOLAR_FAST_DELAY_S, CONF_CAPACITY_ENTITY, CONF_CAPACITY_KWH, CONF_CHARGE_POWER,
    CONF_CHARGER_ENERGY, CONF_CHARGER_HOUSE_EXCLUDE, CONF_CHARGER_PHASE, CONF_CHARGER_PHASES, CONF_CHARGER_POWER, CONF_CONFIRM_TIMEOUT_S,
    CONF_CONNECTED_ENTITY, CONF_CONNECTED_STATES, CONF_CONTROL_INTERVAL_S, CONF_CONTROL_TYPE, CONF_CURRENT_ENTITY,
    CONF_CURRENT_WRITE_INTERVAL_S, CONF_STOP_CURRENT_A, CONF_DEFAULT_DEPARTURE, CONF_DEFAULT_FINISH, CONF_DEFAULT_TARGET_SOC,
    CONF_DEVICE, CONF_DIRECTION_CHARGE, CONF_DIRECTION_DISCHARGE, CONF_DIRECTION_ENTITY,
    CONF_DISCHARGE_POWER, CONF_DURATION_MIN, CONF_ECONOMIC_GATE, CONF_ENABLE_ENTITY,
    CONF_ENABLE_OFF, CONF_ENABLE_ON, CONF_END_DEBOUNCE_S, CONF_ENERGY_KWH, CONF_ENERGY_TAX, CONF_EV_CAPACITY_KWH,
    CONF_EV_EFFICIENCY, CONF_EV_SOC_ENTITY, CONF_EV_CAPACITY_ENTITY, CONF_EV_RANGE_ENTITY, CONF_EV_SOLAR_PRIORITY, CONF_EV_NEGATIVE_CHARGE, CONF_EV_SUN_PAST_GOAL, CONF_EV_PLUG_REMINDER, CONF_EV_PLUG_REMINDER_TIME, CONF_EV_PLUG_REMINDER_PEOPLE, CONF_EV_CALENDAR, CONF_EV_CALENDAR_URL, CONF_EV_CALENDAR_FILTER, CONF_EV_CALENDAR_LEAD_MIN, CONF_EV_CALENDAR_DISTANCE, CONF_EV_CALENDAR_ROUTE, CONF_EV_CALENDAR_GEOCODE, CONF_EV_CALENDAR_GEOCODE_CONSENT, CONF_EV_TRIP_RESERVE_KM, CONF_EV_CONSUMPTION, CONF_EXPORT_ADJUST, CONF_EXPORT_ENTITIES,
    CONF_EXPORT_FIXED, CONF_EXPORT_FLOOR_ZERO, CONF_EXPORT_INCLUDE_VAT, CONF_EXPORT_LIMIT_W, CONF_EXPORT_MODE,
    CONF_EXPORT_VALUE_KEY, CONF_EXTRA_PCT, CONF_FALLBACK_W, CONF_FIXED_DUAL, CONF_FIXED_LOW, CONF_FIXED_NORMAL,
    CONF_FUSE_A, CONF_GRID_DELAY_S, CONF_GRID_FAST_DELAY_S, CONF_GRID_FAST_POWER, CONF_GRID_MAX_AGE_S,
    CONF_GRID_POWER, CONF_GRID_POWER_INVERT, CONF_HISTORY_DAYS, CONF_HORIZON_H, CONF_HOUSE_ENTITY,
    CONF_HOUSE_EXCLUDE_PLANNED, CONF_HOUSE_SOURCE, CONF_LEARN, CONF_LOW_END, CONF_LOW_START, CONF_MARKET_VALUE_KEY, CONF_PRICE_PREDICT_H,
    CONF_MARKUP_FIXED, CONF_MARKUP_PCT, CONF_MAX_A, CONF_MAX_AHEAD_H, CONF_MAX_CHARGE_W, CONF_MAX_DISCHARGE_W,
    CONF_MAX_SOC, CONF_MAX_SOC_ENTITY, CONF_MAX_UP_STEP_A, CONF_MEASURE_DELAY_S, CONF_MIN_A, CONF_MIN_SOC,
    CONF_LEARN_SEPARATE, CONF_ENERGY_ENTITY, KIND_MONITOR, CONF_ENERGY_SOURCE, ENERGY_AUTO, ENERGY_POWER, ENERGY_FAST, ENERGY_COUNTER, CONF_MIN_SOC_ENTITY, CONF_MODE_ENTITY, CONF_DISCHARGE_SETPOINT_ENTITY, CONF_MODE_OPTION, CONF_STOP_OPTION, CONF_MODE_RESTORE_S, CONF_STALL_OPTION, CONF_STALL_S, CONF_NAME, CONF_NET_METERING, CONF_EXPORT_COST, CONF_PV_LIMIT_ENTITY, CONF_PV_PEAK_W, CONF_NEGATIVE_LOADS, CONF_CAR_GOAL_FIRST,
    CONF_HVAC_ON_MODE, HVAC_ON_MODES, CONF_NET_METERING_END, CONF_PHASE_CURRENTS, CONF_PHASE_CURRENTS_FAST, CONF_PHASE_ESTIMATE, PHASE_ESTIMATES, CONF_PHASES, CONF_PI_DEADBAND,
    CONF_PI_KI, CONF_PI_KP, CONF_PI_MAX_STEP, CONF_PI_TARGET, CONF_PLAN_INTERVAL_S, CONF_POWER_ENTITY,
    CONF_PRESET, CONF_PRICE_ALL_IN, CONF_PRICE_ATTRIBUTE, CONF_PRICE_SCALE,
    CONF_PRICE_VALUE_KEY, CONF_PROFILE_SHAPE, CONF_PROTECTED, CONF_READY_ENTITY, CONF_READY_STATES,
    CONF_RECENT_WEIGHT, CONF_RESPONSE_S, CONF_RUNNING_STATES, CONF_RUNNING_THRESHOLD_W, CONF_SAFETY_BAND_A,
    CONF_SAFETY_MARGIN_A, CONF_SETPOINT_ENTITY, CONF_SETPOINT_INVERT, CONF_SETTLE_S, CONF_SLOT_MINUTES,
    CONF_SOC_ENTITY, CONF_SURPLUS_TEMP, CONF_SOLAR_VALUE, SOLAR_VALUES, CONF_SOLAR_COMBINE, CONF_SOLAR_MODELS, CONF_SOLAR_KWP, CONF_SOLAR_TILT, CONF_SOLAR_AZIMUTH, SOLAR_MODELS,
    CONF_PV_LIMIT_ON, CONF_PV_LIMIT_SWITCH, CONF_EV_SURPLUS_NOTIFY, CONF_EV_SURPLUS_NOTIFY_W, CONF_EV_SURPLUS_NOTIFY_KWH, CONF_SOLAR_ENTITIES, CONF_SOLAR_ENTRIES, CONF_SOLAR_POWER,
    CONF_SOLAR_SCALE, CONF_SOLAR_LEARN, CONF_WEATHER_ENTITY, CONF_EV_SUN_MODE, CONF_EV_SUN_BACK_S, CONF_EV_SUN_CURVE, CONF_EV_SUN_SLACK_W, CONF_HOUSE_STYLE, CONF_SOLAR_PATHS, CONF_BATTERY_PATHS, CONF_SOLAR_COLOR, CONF_BATTERY_COLOR, CONF_COVERS, HOUSE_STYLES, CONF_START_DELAY_S, CONF_START_ENTITY, CONF_STATE_ENTITY, CONF_STOP_DELAY_S,
    CONF_STOP_ENTITY, CONF_SWITCH_OFF_AFTER, CONF_TARIFF_TYPE, CONF_TERMINAL_FACTOR, CONF_UPSCALE_DELAY_S,
    CONF_VAT_PCT, CONF_VOLTAGE, CONF_VOLTAGE_ENTITY, CONF_WEAR_COST, CONF_BATTERY_PRICE, CONF_BATTERY_CYCLES, CONF_WEEKDAY_WEIGHT, CONF_WEEKEND_LOW,
    CONF_WRITE_MIN_DELTA_W, CONF_WRITE_MIN_INTERVAL_S, CONTROL_DIRECTION, CONTROL_SIGNED, DEFAULTS, DOMAIN,
    EXPORT_ENTITY, EXPORT_FIXED, EXPORT_IMPORT, EXPORT_MARKET, HOUSE_DERIVED, HOUSE_SENSOR, NAME, PRESET_ANKER,
    PRESET_GENERIC, PRESET_GOE, PRESET_MARSTEK, PRESET_MIELE, PRESET_OCPP, PRESET_PEBLAR, PRESET_SESSY,
    PRESET_SOLAREDGE, PRESET_WALLBOX, PRESET_ZAPTEC, PRESET_ZENDURE, SUBENTRY_APPLIANCE, SUBENTRY_BATTERY, SUBENTRY_CHARGER,
    TARIFF_FIXED, CONF_EXPORT_BELOW, CONF_PRICE_ENTITY, CONF_PRICE_FORECAST, CONF_PRICE_HISTORY_DAYS,
    CONF_PRICE_TOMORROW_ATTRIBUTE, CONF_PRICE_TOMORROW_ENTITY, EXPORT_IMPORT_MINUS, PRICE_FORECAST_FLAT,
    PRICE_FORECAST_HISTORY, TARIFF_BLOCKS, TARIFF_CURRENT, TARIFF_DAY_NIGHT, TARIFF_TYPES,
    KIND_FREEZER, KIND_HYBRID, kind_defaults, CONF_SURPLUS_OFFSET, CONF_LEGIONELLA, CONF_LEGIONELLA_TEMP,
    CONF_LEGIONELLA_HOLD_MIN, CONF_LEGIONELLA_DAYS, CONF_VOICE, CONF_HYBRID_ELECTRIC, CONF_HYBRID_GAS, CONF_HYBRID_INVERT,
    CONF_GAS_PRICE, CONF_GAS_PRICE_ENTITY, CONF_GAS_KWH, CONF_BOILER_EFF, CONF_COP_COLD, CONF_COP_MILD, CONF_HYBRID_MARGIN,
    CONF_HYBRID_MIN_TEMP, CONF_HYBRID_INTERVAL_MIN,
    APPLIANCE_KINDS, CONF_BOOST_OFFSET, CONF_CHEAP_PCT, CONF_COMFORT_ENTITY, CONF_COMFORT_TEMP, CONF_CONTROL_ENTITY,
    CONF_DAILY_HOURS, CONF_ECO_OFFSET, CONF_EXPENSIVE_PCT, CONF_FLEX_CONTROL, CONF_HYSTERESIS, CONF_KIND, CONF_MAX_TEMP,
    CONF_MIN_OFF_MIN, CONF_MIN_ON_MIN, CONF_MIN_TEMP, CONF_RATED_POWER_W, CONF_READY_BY, CONF_SETPOINT_INTERVAL_MIN,
    CONF_SURPLUS_DELAY_S, CONF_SURPLUS_W, CONF_SUN_ONLY, CONF_BRIDGE_W, CONF_TEMP_ENTITY, CONF_USE_SURPLUS, FLEX_SWITCH, FLEX_THERMOSTAT,
    KIND_COOLING, KIND_HEATING, KIND_HOT_WATER, KIND_PROGRAM, KIND_SWITCHED,
    CONF_ROUNDTRIP_EFF, roundtrip_setting, CONF_BATTERY_PHASE, CONF_GRID_GUARD, CONF_GRID_GUARD_A,
    CONF_GUARD_REFILL, CONF_GUARD_REFILL_LOW, CONF_GUARD_REFILL_TO,
    CONF_CARE_MAX_SOC, CONF_CARE_MIN_SOC, CONF_CARE_MODE, CONF_BATTERY_CHARGES_CAR,
)
from .core.battery_control import BATTERY_MODES
from .core.ev import EV_MODES, vehicle_tags
from .core.solar import COMBINE_METHODS
from .presets import detect, device_preset, suggestions

# ------------------------------------------------------------------ selectors


def _num(minimum: float, maximum: float, step: float = 1, unit: str | None = None) -> sel.NumberSelector:
    """Number box; steps finer than the frontend allows become 'any' (free entry)."""
    cfg: dict[str, Any] = {"min": minimum, "max": maximum, "step": "any" if step < 0.001 else step,
                           "mode": sel.NumberSelectorMode.BOX}
    if unit:
        cfg["unit_of_measurement"] = unit
    return sel.NumberSelector(sel.NumberSelectorConfig(**cfg))


def _ent(domains: list[str] | None = None, multiple: bool = False, device_class: str | None = None) -> sel.EntitySelector:
    cfg: dict[str, Any] = {"multiple": multiple}
    if domains:
        cfg["domain"] = domains
    if device_class:
        cfg["device_class"] = device_class
    return sel.EntitySelector(sel.EntitySelectorConfig(**cfg))


def _choice(options: list[str], key: str, multiple: bool = False, custom: bool = False) -> sel.SelectSelector:
    return sel.SelectSelector(sel.SelectSelectorConfig(
        options=options, translation_key=key, multiple=multiple, custom_value=custom,
        mode=sel.SelectSelectorMode.DROPDOWN))


def _energy_source(c: dict[str, Any], fast: bool = False) -> dict:
    """How the device's energy is counted: its power (slow meter), its fast meter, or its own kWh counter."""
    options = [ENERGY_AUTO, ENERGY_POWER, *([ENERGY_FAST] if fast else []), ENERGY_COUNTER]
    return {_req(CONF_ENERGY_SOURCE, c): _choice(options, "energy_source")}


def _energy_source_error(data: dict[str, Any], power: tuple[str, ...], fast: tuple[str, ...] = (),
                         counter: tuple[str, ...] = ()) -> dict[str, str]:
    """The chosen way of counting energy needs its meter: all of ``counter`` (in and out), one of ``power``."""
    src = data.get(CONF_ENERGY_SOURCE) or ENERGY_AUTO
    missing = ((src == ENERGY_POWER and not any(data.get(k) for k in power))
               or (src == ENERGY_FAST and not any(data.get(k) for k in fast))
               or (src == ENERGY_COUNTER and not (counter and all(data.get(k) for k in counter))))
    return {CONF_ENERGY_SOURCE: "energy_source_missing"} if missing else {}


def _text_list() -> sel.SelectSelector:
    return sel.SelectSelector(sel.SelectSelectorConfig(options=[], multiple=True, custom_value=True))


BOOL = sel.BooleanSelector()
COLOR = sel.ColorRGBSelector()
TEXT = sel.TextSelector()
TIME = sel.TimeSelector()
DATE = sel.DateSelector()
SENSOR = ["sensor", "input_number", "number"]
POWER = _ent(["sensor"], device_class="power")


_INT_CHOICES = (CONF_PHASES, CONF_SLOT_MINUTES, CONF_CHARGER_PHASES, CONF_CHARGER_PHASE, CONF_BATTERY_PHASE)


def _value(key: str, conf: dict[str, Any]) -> Any:
    value = conf.get(key, DEFAULTS.get(key))
    if key in _INT_CHOICES and value is not None:
        return str(int(value))
    if key == CONF_SUN_ROOM_LEVEL and value not in ROOM_LEVELS:
        return DEFAULTS[key]  # "little" and "very little" of 1.8.0 to 1.8.2: less than normal is no choice any more
    return value


def _for_form(data: dict[str, Any]) -> dict[str, Any]:
    return {k: (str(int(v)) if k in _INT_CHOICES and v is not None else v) for k, v in data.items()}


def _opt(key: str, conf: dict[str, Any]) -> vol.Optional:
    """Optional field with the stored value or the default as suggestion."""
    value = _value(key, conf)
    if value is None or value == []:
        return vol.Optional(key)
    return vol.Optional(key, description={"suggested_value": value})


def _req(key: str, conf: dict[str, Any]) -> vol.Required:
    value = _value(key, conf)
    return vol.Required(key, default=value) if value is not None else vol.Required(key)


def _clean(data: dict[str, Any]) -> dict[str, Any]:
    """Drop empty optional values so defaults apply."""
    return {k: v for k, v in data.items() if v not in (None, "", [])}


def _emptied(marker: Any, user_input: dict[str, Any]) -> bool:
    """An optional field the form gave no value for: left out, or an empty list (the last one of it taken away)."""
    return isinstance(marker, vol.Optional) and user_input.get(str(marker)) in (None, "", [])


def _merged(conf: dict[str, Any], schema: vol.Schema, user_input: dict[str, Any]) -> dict[str, Any]:
    """The settings with a form's input over them; an optional field that was emptied is gone, not its old value."""
    out = dict(conf)
    for marker in schema.schema:
        if _emptied(marker, user_input):
            out.pop(str(marker), None)
    return {**out, **_clean(user_input)}


# ------------------------------------------------------------------ schemas (shared by flows)


def grid_schema(c: dict[str, Any]) -> vol.Schema:
    return vol.Schema({
        _req(CONF_PHASES, c): _choice(["1", "2", "3"], "phases"),
        _req(CONF_FUSE_A, c): _num(6, 1000, 1, "A"),
        _req(CONF_VOLTAGE, c): _num(90, 300, 1, "V"),
        _req(CONF_SAFETY_MARGIN_A, c): _num(0, 20, 0.5, "A"),
        _req(CONF_GRID_POWER, c): POWER,
        _req(CONF_GRID_POWER_INVERT, c): BOOL,
        _opt(CONF_IMPORT_LIMIT_W, c): _num(0, 1000000, 10, "W"),
        _opt(CONF_EXPORT_LIMIT_W, c): _num(0, 1000000, 10, "W"),
        _req(CONF_NEGATIVE_LOADS, c): BOOL,
        _req(CONF_CAR_GOAL_FIRST, c): BOOL,
    })  # who goes first (battery or cars): the order in HomeEMS' settings, no longer a switch here


def meters_schema(c: dict[str, Any]) -> vol.Schema:
    return vol.Schema({
        _req(CONF_AUTO_DELAYS, c): BOOL,
        _req(CONF_GRID_DELAY_S, c): _num(0, 30, 0.1, "s"),
        _req(CONF_GRID_MAX_AGE_S, c): _num(2, 600, 1, "s"),
        _opt(CONF_GRID_FAST_POWER, c): POWER,
        vol.Required(CONF_GRID_FAST_INVERT, default=bool(c.get(CONF_GRID_FAST_INVERT, c.get(CONF_GRID_POWER_INVERT, False)))): BOOL,
        _req(CONF_GRID_FAST_DELAY_S, c): _num(0, 30, 0.1, "s"),
        _opt(CONF_PHASE_CURRENTS, c): _ent(["sensor"], True, "current"),
        _opt(CONF_PHASE_CURRENTS_FAST, c): _ent(["sensor"], True, "current"),
        _req(CONF_PHASE_ESTIMATE, c): _choice(PHASE_ESTIMATES, "phase_estimate"),
        _opt(CONF_VOLTAGE_ENTITY, c): _ent(["sensor"], device_class="voltage"),
    })


def tariff_type_schema(hass: HomeAssistant, c: dict[str, Any]) -> vol.Schema:
    """The first time: straight from an integration when there is one that has the prices."""
    fresh = not c.get(CONF_TARIFF_TYPE) and not c.get(CONF_PRICE_ENTITY) and not c.get(CONF_PRICE_ENTITIES)
    default = TARIFF_SERVICE if fresh and price_source.available(hass) else tariff_type(c)
    return vol.Schema({vol.Required(CONF_TARIFF_TYPE, default=default): _choice(TARIFF_TYPES, "tariff_type")})


def tariff_type_errors(hass: HomeAssistant, user_input: dict[str, Any]) -> dict[str, str]:
    if user_input[CONF_TARIFF_TYPE] == TARIFF_SERVICE and not price_source.available(hass):
        return {CONF_TARIFF_TYPE: "no_price_integration"}
    return {}


def service_schema(hass: HomeAssistant, c: dict[str, Any]) -> vol.Schema:
    """Prices from an integration without a sensor for them."""
    found = price_source.available(hass)
    chosen = c.get(CONF_PRICE_SOURCE)
    if chosen and chosen not in found:
        found[chosen] = f"{price_source.SOURCES.get(price_source.domain(c), chosen)} (not found)"
    more = _composition(c)
    more.pop(next(k for k in more if str(k) == CONF_PRICE_SCALE))
    return vol.Schema({
        vol.Required(CONF_PRICE_SOURCE, default=chosen or next(iter(found), "")): sel.SelectSelector(sel.SelectSelectorConfig(
            options=[sel.SelectOptionDict(value=k, label=v) for k, v in found.items()], mode=sel.SelectSelectorMode.LIST)),
        _opt(CONF_PRICE_AREA, c): TEXT,
        _req(CONF_PRICE_INTERVAL, c): _choice([PRICE_HOUR, PRICE_QUARTER], "price_interval"),
        _req(CONF_PRICE_PREDICT_H, c): _num(0, 96, 1, "h"),
        **more,
    })


async def check_service(hass: HomeAssistant, data: dict[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    """Asks the integration once, to see that there are prices. Not loaded now: accepted, checked while running."""
    if not price_source.loaded(hass, data):
        return {}, {"reason": "-"}
    try:
        await price_source.fetch(hass, data)
    except Exception as err:  # noqa: BLE001 - whatever the other integration raises
        return {CONF_PRICE_SOURCE: "no_prices_integration"}, {"reason": str(err) or type(err).__name__}
    return {}, {"reason": "-"}


def _composition(c: dict[str, Any]) -> dict:
    return {
        _req(CONF_PRICE_SCALE, c): _num(0.000001, 1000, 0.000001),
        _req(CONF_PRICE_ALL_IN, c): BOOL,
        _req(CONF_MARKUP_PCT, c): _num(-100, 100, 0.01, "%"),
        _req(CONF_MARKUP_FIXED, c): _num(-1000, 1000, 0.00001),  # per kWh: wide, prices differ per currency
        _req(CONF_ENERGY_TAX, c): _num(0, 1000, 0.00001),
        _req(CONF_VAT_PCT, c): _num(0, 100, 0.1, "%"),
    }


def current_schema(c: dict[str, Any]) -> vol.Schema:
    return vol.Schema({
        _req(CONF_PRICE_ENTITY, c): _ent(["sensor", "input_number", "number"]),
        _req(CONF_PRICE_FORECAST, c): _choice([PRICE_FORECAST_HISTORY, PRICE_FORECAST_FLAT], "price_forecast"),
        _req(CONF_PRICE_HISTORY_DAYS, c): _num(1, 60, 1, "d"),
        **_composition(c),
    })


def blocks_schema(c: dict[str, Any]) -> vol.Schema:
    return vol.Schema({
        # event: Octopus Energy keeps its day rates in event entities
        _req(CONF_PRICE_ENTITY, c): _ent(["sensor", "event"]),
        _opt(CONF_PRICE_ATTRIBUTE, c): TEXT,
        _opt(CONF_PRICE_TOMORROW_ENTITY, c): _ent(["sensor", "event"]),
        _opt(CONF_PRICE_TOMORROW_ATTRIBUTE, c): TEXT,
        _opt(CONF_PRICE_VALUE_KEY, c): TEXT,
        _opt(CONF_MARKET_VALUE_KEY, c): TEXT,
        _req(CONF_PRICE_PREDICT_H, c): _num(0, 96, 1, "h"),
        **_composition(c),
    })


DYNAMIC_EXPORT = [EXPORT_FIXED, EXPORT_IMPORT_MINUS, EXPORT_IMPORT, EXPORT_MARKET, EXPORT_ENTITY]
FIXED_EXPORT = [EXPORT_FIXED, EXPORT_IMPORT_MINUS]


def _net(c: dict[str, Any]) -> dict:
    return {_req(CONF_EXPORT_COST, c): _num(0, 1000, 0.00001), _req(CONF_NET_METERING, c): BOOL,
            _opt(CONF_NET_METERING_END, c): DATE}


def export_schema(c: dict[str, Any]) -> vol.Schema:
    """Export compensation for the dynamic price types."""
    modes = list(DYNAMIC_EXPORT)
    if tariff_type(c) == TARIFF_SERVICE and price_source.domain(c) in price_source.OWN_EXPORT:
        modes.insert(0, EXPORT_SERVICE)
    if tariff_type(c) == TARIFF_SERVICE and price_source.domain(c) in price_source.ALL_IN_ONLY:
        modes.remove(EXPORT_MARKET)  # these only give the full price
    return vol.Schema({
        vol.Required(CONF_EXPORT_MODE, default=c.get(CONF_EXPORT_MODE) if c.get(CONF_EXPORT_MODE) in modes
                     else EXPORT_FIXED): _choice(modes, "export_mode"),
        _req(CONF_EXPORT_FIXED, c): _num(-1000, 1000, 0.00001),
        _req(CONF_EXPORT_BELOW, c): _num(-1000, 1000, 0.00001),
        _req(CONF_EXPORT_ADJUST, c): _num(-1000, 1000, 0.00001),
        _opt(CONF_EXPORT_ENTITIES, c): _ent(["sensor"], True),
        _opt(CONF_EXPORT_VALUE_KEY, c): TEXT,
        _req(CONF_EXPORT_INCLUDE_VAT, c): BOOL,
        _req(CONF_EXPORT_FLOOR_ZERO, c): BOOL,
        **_net(c),
    })


def _fixed_export(c: dict[str, Any]) -> dict:
    return {
        vol.Required(CONF_EXPORT_MODE, default=c.get(CONF_EXPORT_MODE) if c.get(CONF_EXPORT_MODE) in FIXED_EXPORT
                     else EXPORT_FIXED): _choice(FIXED_EXPORT, "export_mode"),
        _req(CONF_EXPORT_FIXED, c): _num(-1000, 1000, 0.00001),
        _req(CONF_EXPORT_BELOW, c): _num(-1000, 1000, 0.00001),
        _req(CONF_EXPORT_FLOOR_ZERO, c): BOOL,
        **_net(c),
    }


def fixed_schema(c: dict[str, Any]) -> vol.Schema:
    return vol.Schema({_req(CONF_FIXED_NORMAL, c): _num(0, 1000, 0.00001), **_fixed_export(c)})


def day_night_schema(c: dict[str, Any]) -> vol.Schema:
    return vol.Schema({
        _req(CONF_FIXED_NORMAL, c): _num(0, 1000, 0.00001),
        _req(CONF_FIXED_LOW, c): _num(0, 1000, 0.00001),
        _req(CONF_LOW_START, c): TIME,
        _req(CONF_LOW_END, c): TIME,
        _req(CONF_WEEKEND_LOW, c): BOOL,
        **_fixed_export(c),
    })


def periods_schema(c: dict[str, Any]) -> vol.Schema:
    """A price per part of the day, the week and the year; outside the periods the normal price."""
    price = sel.NumberSelector(sel.NumberSelectorConfig(min=-1000, max=1000, step="any", mode=sel.NumberSelectorMode.BOX))
    months = _choice([str(m) for m in range(1, 13)], "month")
    return vol.Schema({
        _req(CONF_FIXED_NORMAL, c): _num(0, 1000, 0.00001),
        _opt(CONF_PRICE_PERIODS, c): sel.ObjectSelector(sel.ObjectSelectorConfig(
            multiple=True, translation_key="price_periods", label_field="name", description_field="price", fields={
                "name": {"selector": TEXT, "required": True},
                "price": {"selector": price, "required": True},
                "start": {"selector": TIME, "required": True},
                "end": {"selector": TIME, "required": True},
                "days": {"selector": sel.SelectSelector(sel.SelectSelectorConfig(
                    options=WEEKDAYS, multiple=True, translation_key="weekday"))},
                "from_month": {"selector": months},
                "to_month": {"selector": months},
                "export": {"selector": price}})),
        **_fixed_export(c),
    })


TARIFF_STEPS = {
    TARIFF_SERVICE: "tariff_integration",
    TARIFF_PERIODS: "tariff_periods",
    TARIFF_CURRENT: "tariff_current",
    TARIFF_BLOCKS: "tariff_blocks",
    TARIFF_FIXED: "tariff_fixed",
    TARIFF_DAY_NIGHT: "tariff_day_night",
}


def _list_attributes(state) -> str:
    names = [k for k, v in state.attributes.items() if isinstance(v, (list, dict))]
    return ", ".join(names) or "-"


def check_prices(hass: HomeAssistant, kind: str, data: dict[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    """Errors and placeholders for the price step: are prices found right now?"""
    placeholders = {"attributes": "-"}
    entity_id = data.get(CONF_PRICE_ENTITY)
    state = hass.states.get(entity_id) if entity_id else None
    if state is None:
        return {}, placeholders  # sensor not available yet: accept, it is checked at runtime
    if kind == TARIFF_CURRENT:
        try:
            float(state.state)
        except (TypeError, ValueError):
            return {CONF_PRICE_ENTITY: "price_not_numeric"}, placeholders
        return {}, placeholders
    placeholders["attributes"] = _list_attributes(state)
    tariff = build_tariff(hass, {**data, CONF_TARIFF_TYPE: TARIFF_BLOCKS})
    if not getattr(tariff, "import_blocks", None):
        return {CONF_PRICE_ATTRIBUTE: "no_prices_found"}, placeholders
    return {}, placeholders


def forecast_schema(c: dict[str, Any]) -> vol.Schema:
    """The house's use (the solar panels have their own subentry)."""
    return vol.Schema({
        _req(CONF_HOUSE_SOURCE, c): _choice([HOUSE_DERIVED, HOUSE_SENSOR], "house_source"),
        _opt(CONF_HOUSE_ENTITY, c): POWER,
        _req(CONF_HOUSE_EXCLUDE_PLANNED, c): BOOL,
        _req(CONF_HISTORY_DAYS, c): _num(1, 60, 1, "d"),
        _req(CONF_WEEKDAY_WEIGHT, c): _num(1, 10, 0.5),
        _req(CONF_RECENT_WEIGHT, c): _num(1, 10, 0.5),
        _req(CONF_FALLBACK_W, c): _num(0, 20000, 10, "W"),
    })


def planning_schema(c: dict[str, Any]) -> vol.Schema:
    """What the plan weighs beyond the price: each off until chosen."""
    return vol.Schema({
        _req(CONF_RESERVE_MODE, c): _choice(RESERVE_MODES, "reserve_mode"),
        _req(CONF_EXTRA_PCT, c): _num(0, 100, 1, "%"),
        _req(CONF_WEATHER_LEARN, c): _choice(WEATHER_MODES, "weather_learn"),
        _opt(CONF_OUTDOOR_TEMP, c): _ent(["sensor"], device_class="temperature"),
        _opt(CONF_WEATHER_ENTITY, c): _ent(["weather"]),
        _req(CONF_PEAK_GUARD, c): BOOL,
        _req(CONF_PEAK_FLOOR_W, c): _num(0, 100000, 100, "W"),
        _req(CONF_PEAK_PRICE, c): _num(0, 100000, 0.01),
        _req(CONF_CO2_MODE, c): _choice(CO2_MODES, "co2_mode"),
        _opt(CONF_CO2_ENTITY, c): _ent(["sensor"]),
        _req(CONF_CO2_PRICE, c): _num(0, 10000, 0.01),
    })


def notify_schema(c: dict[str, Any]) -> vol.Schema:
    """What HomeEMS tells, to whom, and what it keeps to look back on."""
    return vol.Schema({
        _opt(CONF_NOTIFY_PEOPLE, c): _ent(["person"], multiple=True),
        _req(CONF_NOTIFY_BUTTONS, c): BOOL,
        _req(CONF_WEEK_REPORT, c): BOOL,
        _req(CONF_WEEK_REPORT_DAY, c): _choice(WEEKDAYS, "weekday"),
        _req(CONF_WEEK_REPORT_TIME, c): TIME,
        _req(CONF_ANOMALY_NOTICE, c): BOOL,
        _req(CONF_ANOMALY_SENSITIVITY, c): _choice(SENSITIVITIES, "anomaly_sensitivity"),
        _req(CONF_DECISION_LOG, c): BOOL,
        _req(CONF_LOOKBACK, c): BOOL,
        _req(CONF_TECH_LOG, c): BOOL,
        _req(CONF_TECH_LOG_DAYS, c): _num(1, 90, 1, "d"),
    })


def display_schema(c: dict[str, Any]) -> vol.Schema:
    return vol.Schema({
        _req(CONF_HOUSE_STYLE, c): _choice(HOUSE_STYLES, "house_style"),
        _req(CONF_SOLAR_PATHS, c): BOOL,
        _req(CONF_SOLAR_COLOR, c): COLOR,
        _req(CONF_BATTERY_PATHS, c): BOOL,
        _req(CONF_BATTERY_COLOR, c): COLOR,
        _req(CONF_DISPLAY_GRID, c): _choice(DISPLAY_METERS, "display_meter"),
        _req(CONF_DISPLAY_SOLAR, c): _choice(DISPLAY_METERS, "display_meter"),
        _req(CONF_DISPLAY_BATTERY, c): _choice(DISPLAY_METERS, "display_meter"),
        _req(CONF_HOUSE_METERS, c): _choice(HOUSE_METERS, "house_meters"),
        _opt(CONF_WEATHER_ENTITY, c): _ent(["weather"]),
        **{_opt(k, c): _ent(["cover"]) for k in CONF_COVERS},
        _req(CONF_VOICE, c): BOOL,
        _req(CONF_DEBUG_TAB, c): BOOL,
    })


def control_schema(c: dict[str, Any]) -> vol.Schema:
    return vol.Schema({
        _req(CONF_CONTROL_INTERVAL_S, c): _num(0.5, 30, 0.5, "s"),
        _req(CONF_PLAN_INTERVAL_S, c): _num(30, 3600, 10, "s"),
        _req(CONF_SLOT_MINUTES, c): _choice(["15", "30", "60"], "slot_minutes"),
        _req(CONF_HORIZON_H, c): _num(6, 96, 1, "h"),
        _req(CONF_PI_KP, c): _num(0, 5, 0.01),
        _req(CONF_PI_KI, c): _num(0, 5, 0.01),
        _req(CONF_PI_MAX_STEP, c): _num(10, 20000, 10, "W/s"),
        _req(CONF_PI_TARGET, c): _num(-5000, 5000, 5, "W"),
        _req(CONF_PI_DEADBAND, c): _num(0, 500, 5, "W"),
        _req(CONF_SETTLE_S, c): _num(0, 60, 0.5, "s"),
        _req(CONF_PI_FAST_STEP, c): _num(0, 5000, 10, "W"),
        _req(CONF_ECONOMIC_GATE, c): BOOL,
        _req(CONF_TERMINAL_FACTOR, c): _num(0, 1.5, 0.01),
    })


def tuning_schema(c: dict[str, Any]) -> vol.Schema:
    return _layout({}, *((name, {_req(key, c): _num(lo, hi, step, unit) for key, _default, lo, hi, step, unit in fields}, False)
                         for name, fields in TUNING.items()))


def _normalise(data: dict[str, Any]) -> dict[str, Any]:
    out = dict(data)
    for key in _INT_CHOICES:
        if key in out and out[key] is not None:
            out[key] = int(out[key])
    return out


# ------------------------------------------------------------------ main flow


class HomeEMSConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> HomeEMSOptionsFlow:
        return HomeEMSOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        return {
            SUBENTRY_SOLAR: SolarSubentryFlow,
            SUBENTRY_BATTERY: BatterySubentryFlow,
            SUBENTRY_CHARGER: ChargerSubentryFlow,
            SUBENTRY_APPLIANCE: ApplianceSubentryFlow,
            SUBENTRY_VEHICLE: VehicleSubentryFlow,
            SUBENTRY_PROFILE: ProfileSubentryFlow,
        }

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._data.update(_normalise(user_input))
            return await self.async_step_tariff_type()
        schema = vol.Schema({vol.Required(CONF_NAME, default=NAME): TEXT}).extend(grid_schema({}).schema)
        return self.async_show_form(step_id="user", data_schema=schema)

    async def async_step_tariff_type(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors = tariff_type_errors(self.hass, user_input) if user_input is not None else {}
        if user_input is not None and not errors:
            self._data.update(user_input)
            self._data.pop(CONF_FIXED_DUAL, None)
            return await getattr(self, f"async_step_{TARIFF_STEPS[user_input[CONF_TARIFF_TYPE]]}")()
        return self.async_show_form(step_id="tariff_type", data_schema=tariff_type_schema(self.hass, {**self._data, **(user_input or {})}),
                                    errors=errors)

    async def async_step_tariff_integration(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"reason": "-"}
        if user_input is not None:
            self._data = _merged(self._data, service_schema(self.hass, self._data), user_input)
            errors, placeholders = await check_service(self.hass, self._data)
            if not errors:
                return await self.async_step_tariff_export()
        return self.async_show_form(step_id="tariff_integration", data_schema=service_schema(self.hass, self._data), errors=errors,
                                    description_placeholders=placeholders)

    async def _price_step(self, step_id: str, schema_fn, user_input: dict[str, Any] | None, next_step) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"attributes": "-"}
        if user_input is not None:
            data = _merged(self._data, schema_fn(self._data), user_input)
            errors, placeholders = check_prices(self.hass, self._data[CONF_TARIFF_TYPE], data)
            self._data = data  # with an error too: the form comes back as it was filled in
            if not errors:
                return await next_step()
        schema = schema_fn(self._data)
        return self.async_show_form(step_id=step_id, data_schema=schema, errors=errors,
                                    description_placeholders=placeholders)

    async def async_step_tariff_current(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._price_step("tariff_current", current_schema, user_input, self.async_step_tariff_export)

    async def async_step_tariff_blocks(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._price_step("tariff_blocks", blocks_schema, user_input, self.async_step_tariff_export)

    async def async_step_tariff_export(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._data.update(_clean(user_input))
            return await self.async_step_forecast()
        return self.async_show_form(step_id="tariff_export", data_schema=export_schema(self._data))

    async def async_step_tariff_fixed(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._data.update(_clean(user_input))
            return await self.async_step_forecast()
        return self.async_show_form(step_id="tariff_fixed", data_schema=fixed_schema(self._data))

    async def async_step_tariff_day_night(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._data.update(_clean(user_input))
            return await self.async_step_forecast()
        return self.async_show_form(step_id="tariff_day_night", data_schema=day_night_schema(self._data))

    async def async_step_tariff_periods(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._data.update(_clean(user_input))
            return await self.async_step_forecast()
        return self.async_show_form(step_id="tariff_periods", data_schema=periods_schema(self._data))

    async def async_step_forecast(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(CONF_HOUSE_SOURCE) == HOUSE_SENSOR and not user_input.get(CONF_HOUSE_ENTITY):
                errors[CONF_HOUSE_ENTITY] = "house_entity_required"
            self._data = _merged(self._data, forecast_schema(self._data), user_input)
            if not errors:
                name = self._data.pop(CONF_NAME, NAME)
                return self.async_create_entry(title=name, data={}, options=self._data)
        return self.async_show_form(step_id="forecast", data_schema=forecast_schema(self._data), errors=errors)


class HomeEMSOptionsFlow(OptionsFlow):
    """Menu with one form per topic; the tariff is a small chain of forms."""

    def __init__(self) -> None:
        self._data: dict[str, Any] | None = None

    @property
    def _conf(self) -> dict[str, Any]:
        if self._data is None:
            self._data = with_old_choices(dict(self.config_entry.options))
        return self._data

    def _store(self, user_input: dict[str, Any], schema: vol.Schema) -> None:
        """Merge a form into the options; cleared optional fields are removed."""
        conf = self._conf
        for marker in schema.schema:
            if _emptied(marker, user_input):
                conf.pop(str(marker), None)
        conf.update(_clean(_normalise(user_input)))

    def _finish(self) -> ConfigFlowResult:
        return self.async_create_entry(data=self._conf)

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=["grid", "meters", "tariff_type", "forecast", "planning", "notify", "control", "tuning", "display"])

    async def _simple(self, step_id: str, schema: vol.Schema, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        if user_input is not None:
            self._store(user_input, schema)
            return self._finish()
        return self.async_show_form(step_id=step_id, data_schema=schema)

    async def async_step_grid(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._simple("grid", grid_schema(self._conf), user_input)

    async def async_step_meters(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._simple("meters", meters_schema(self._conf), user_input)

    async def async_step_planning(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        schema, errors = planning_schema(self._conf), {}
        if user_input is not None:
            if user_input.get(CONF_CO2_MODE) != MODE_OFF and not user_input.get(CONF_CO2_ENTITY):
                errors[CONF_CO2_ENTITY] = "co2_entity_required"
            elif user_input.get(CONF_WEATHER_LEARN) == WEATHER_ENTITIES and not user_input.get(CONF_OUTDOOR_TEMP):
                errors[CONF_OUTDOOR_TEMP] = "outdoor_required"  # its history is what there is to learn from
            else:
                self._store(user_input, schema)
                return self._finish()
            schema = planning_schema(_merged(self._conf, schema, user_input))
        return self.async_show_form(step_id="planning", data_schema=schema, errors=errors)

    async def async_step_notify(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._simple("notify", notify_schema(self._conf), user_input)

    async def async_step_control(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._simple("control", control_schema(self._conf), user_input)

    async def async_step_tuning(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._simple("tuning", tuning_schema(self._conf), None if user_input is None else _flatten(user_input))

    async def async_step_display(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._simple("display", display_schema(self._conf), user_input)

    async def async_step_tariff_type(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors = tariff_type_errors(self.hass, user_input) if user_input is not None else {}
        if user_input is not None and not errors:
            self._conf.update(user_input)
            self._conf.pop(CONF_FIXED_DUAL, None)
            return await getattr(self, f"async_step_{TARIFF_STEPS[user_input[CONF_TARIFF_TYPE]]}")()
        return self.async_show_form(step_id="tariff_type", data_schema=tariff_type_schema(self.hass, {**self._conf, **(user_input or {})}),
                                    errors=errors)

    async def async_step_tariff_integration(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"reason": "-"}
        schema = service_schema(self.hass, self._conf)
        if user_input is not None:
            data = _merged(self._conf, schema, user_input)
            errors, placeholders = await check_service(self.hass, data)
            if not errors:
                self._store(user_input, schema)
                return await self.async_step_tariff_export()
            schema = service_schema(self.hass, data)
        return self.async_show_form(step_id="tariff_integration", data_schema=schema, errors=errors,
                                    description_placeholders=placeholders)

    async def _price_step(self, step_id: str, schema_fn, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"attributes": "-"}
        schema = schema_fn(self._conf)
        if user_input is not None:
            data = _merged(self._conf, schema, user_input)
            errors, placeholders = check_prices(self.hass, self._conf[CONF_TARIFF_TYPE], data)
            if not errors:
                self._store(user_input, schema)
                return await self.async_step_tariff_export()
            schema = schema_fn(data)  # the form comes back as it was filled in, also what was emptied
        return self.async_show_form(step_id=step_id, data_schema=schema, errors=errors,
                                    description_placeholders=placeholders)

    async def async_step_tariff_current(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._price_step("tariff_current", current_schema, user_input)

    async def async_step_tariff_blocks(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._price_step("tariff_blocks", blocks_schema, user_input)

    async def async_step_tariff_export(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._simple("tariff_export", export_schema(self._conf), user_input)

    async def async_step_tariff_fixed(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._simple("tariff_fixed", fixed_schema(self._conf), user_input)

    async def async_step_tariff_day_night(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._simple("tariff_day_night", day_night_schema(self._conf), user_input)

    async def async_step_tariff_periods(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._simple("tariff_periods", periods_schema(self._conf), user_input)

    async def async_step_forecast(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        schema = forecast_schema(self._conf)
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(CONF_HOUSE_SOURCE) == HOUSE_SENSOR and not user_input.get(CONF_HOUSE_ENTITY):
                errors[CONF_HOUSE_ENTITY] = "house_entity_required"
            else:
                self._store(user_input, schema)
                return self._finish()
            schema = forecast_schema(_merged(self._conf, schema, user_input))
        return self.async_show_form(step_id="forecast", data_schema=schema, errors=errors)


# ------------------------------------------------------------------ subentries
#
# Device forms show the essentials at the top; everything else sits in
# sections (collapsed when the defaults are usually right).

SECTIONS = (*TUNING, "solar_forecast", "solar_limit", "limits", "grid_guard", "trading", "measurement", "control", "advanced", "car", "trips", "sun_curve", "switching", "detection", "comfort", "price", "legionella_run", "gas", "heat_pump", "v2x", "phase_switch", "devices", "trigger")
_NAME_CACHE = "homeems_default_names"


def _layout(main: dict[Any, Any], *sections: tuple[str, dict[Any, Any], bool]) -> vol.Schema:
    schema = dict(main)
    for key, fields, collapsed in sections:
        if fields:
            schema[vol.Required(key)] = section(vol.Schema(fields), {"collapsed": collapsed})
    return vol.Schema(schema)


def _flatten(user_input: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in user_input.items():
        if key in SECTIONS and isinstance(value, dict):
            out.update(value)
        else:
            out[key] = value
    return out


def _nest(schema: vol.Schema, data: dict[str, Any]) -> dict[str, Any]:
    """Suggested values in the shape of a sectioned schema."""
    out: dict[str, Any] = {}
    for key, val in schema.schema.items():
        name = str(key)
        if isinstance(val, section):
            out[name] = {str(k): data[str(k)] for k in val.schema.schema if str(k) in data}
        elif name in data:
            out[name] = data[name]
    return out


def _main_keys(schema: vol.Schema) -> set[str]:
    return {str(k) for k, v in schema.schema.items() if not isinstance(v, section)}


def _shown_keys(schema: vol.Schema) -> set[str]:
    """Every field of a form, those in its sections too."""
    return _main_keys(schema).union(*(_main_keys(v.schema) for v in schema.schema.values() if isinstance(v, section)))


async def _default_name(hass: HomeAssistant, key: str, fallback: str) -> str:
    """Device name in the user's language (from the translations)."""
    lang = hass.config.language
    cache = hass.data.setdefault(_NAME_CACHE, {})
    if lang not in cache:
        cache[lang] = await async_get_translations(hass, lang, "selector", {DOMAIN})
    return cache[lang].get(f"component.{DOMAIN}.selector.default_name.options.{key}", fallback)


class _DeviceSubentryFlow(ConfigSubentryFlow):
    """Common steps: choose a preset (+ device), then fill in the details."""

    presets: list[str] = [PRESET_GENERIC]
    preset_kind: str | None = None  # "solar", "vehicle": presets of their own
    detect_kind = ""  # what to look for on a device of any other integration
    name_key = "device"
    name_fallback = "Device"
    keep_keys: tuple[str, ...] = ()  # saved values no longer in the form, kept as they are
    # fields that are only in the form with something else set up: kept while they are not shown (shown and emptied: gone)
    hidden_keys: tuple[str, ...] = ()

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    def _hub_phases(self) -> int:
        """The number of phases coming in (the grid connection of the HomeEMS entry)."""
        try:
            entry = self._get_entry()
            return int({**entry.data, **entry.options}.get(CONF_PHASES) or 1)
        except Exception:  # noqa: BLE001 - no entry (yet): show everything
            return 3

    def _chargers(self) -> list:
        """The EV chargers set up in this HomeEMS entry."""
        try:
            return [s for s in self._get_entry().subentries.values() if s.subentry_type == "ev_charger"]
        except Exception:  # noqa: BLE001
            return []

    def _temp_unit(self) -> str:
        return self.hass.config.units.temperature_unit

    def _fahrenheit(self) -> bool:
        return "F" in str(self._temp_unit())

    def _schema(self, c: dict[str, Any], name: str) -> vol.Schema:
        raise NotImplementedError

    def _validate(self, data: dict[str, Any]) -> dict[str, str]:
        return {}

    def _complete(self, data: dict[str, Any]) -> None:
        """What goes with the values entered but is no field of the form."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._preset_step("user", user_input)

    async def _preset_step(self, step_id: str, user_input: dict[str, Any] | None) -> SubentryFlowResult:
        if user_input is not None or len(self.presets) == 1:
            preset = (user_input or {}).get(CONF_PRESET, PRESET_GENERIC)
            device = (user_input or {}).get(CONF_DEVICE)
            if preset == PRESET_GENERIC:  # the device tells which one it is
                preset = device_preset(self.hass, device, self.presets) or PRESET_GENERIC
            found = (detect(self.hass, device, self.detect_kind) if preset == PRESET_GENERIC and device and self.detect_kind
                     else suggestions(self.hass, preset, device, self.preset_kind))
            self._data = {**self._data, **found}
            self._data[CONF_PRESET] = preset
            return await self.async_step_details()
        # any device: of an integration without a preset HomeEMS looks at what its entities measure
        fields: dict[Any, Any] = {vol.Optional(CONF_DEVICE): sel.DeviceSelector(sel.DeviceSelectorConfig())}
        if self.preset_kind != "vehicle":
            fields[vol.Required(CONF_PRESET, default=PRESET_GENERIC)] = _choice(self.presets, "preset")
        return self.async_show_form(step_id=step_id, data_schema=vol.Schema(fields))

    async def _form(self, step_id: str, user_input: dict[str, Any] | None, base: dict[str, Any]) -> SubentryFlowResult:
        """Show / handle a sectioned device form."""
        errors: dict[str, str] = {}
        c = {**base, **self._data}
        name = self._data.get(CONF_NAME) or await _default_name(self.hass, self.name_key, self.name_fallback)
        schema = self._schema(c, name)
        if user_input is not None:
            keep = {CONF_PRESET, CONF_KIND, *self.keep_keys, *(set(self.hidden_keys) - _shown_keys(schema))}
            data = {**{k: v for k, v in self._data.items() if k in keep},
                    **_clean(_normalise(_flatten(user_input)))}
            data[CONF_NAME] = str(data.get(CONF_NAME) or "").strip() or name  # an emptied name: the default
            self._complete(data)
            found = self._validate(data)
            found.update(self._ownership_errors(data))
            main = _main_keys(schema)
            errors = {(k if k in main else "base"): v for k, v in found.items()}
            if not errors:
                if self.source == "reconfigure":
                    return self.async_update_and_abort(
                        self._get_entry(), self._get_reconfigure_subentry(), data=data, title=data[CONF_NAME])
                return self.async_create_entry(title=data[CONF_NAME], data=data)
            # what was entered, nothing else: a field the user emptied stays empty
            self._data = data
            schema = self._schema({**base, **data}, name)
        return self.async_show_form(
            step_id=step_id, data_schema=self.add_suggested_values_to_schema(schema, _nest(schema, _for_form(self._data))),
            errors=errors)

    def _ownership_errors(self, data: dict[str, Any]) -> dict[str, str]:
        """An entity this device would write that another HomeEMS device writes already: one writer per actuator."""
        try:
            entry = self._get_entry()
            own = self._get_reconfigure_subentry().subentry_id if self.source == "reconfigure" else None
            sub_type = self._subentry_type
        except Exception:  # noqa: BLE001 - outside a real flow (tests of the schema): nothing to compare
            return {}
        mine = ownership.write_entities(sub_type, data)
        errors: dict[str, str] = {}
        for other in entry.subentries.values():
            if other.subentry_id == own:
                continue
            taken = mine & ownership.write_entities(other.subentry_type, other.data)
            for key in ownership.WRITE_KEYS.get(sub_type, ()):
                if data.get(key) in taken:
                    errors[key] = "actuator_in_use"
        return errors

    async def async_step_details(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._form("details", user_input, {})

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        self._data = dict(self._get_reconfigure_subentry().data)
        return await self.async_step_details()


class SolarSubentryFlow(_DeviceSubentryFlow):
    """The solar panels: their power meter (and a fast one), the forecast, and the inverter's limit."""

    presets = [PRESET_GENERIC, *SOLAR_PRESETS]
    preset_kind = detect_kind = "solar"
    name_key = "solar"
    name_fallback = "Solar panels"
    _entries: dict[str, str] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if any(s.subentry_type == SUBENTRY_SOLAR for s in self._get_entry().subentries.values()):
            return self.async_abort(reason="solar_exists")
        self._entries = await solar_forecast_entries(self.hass)
        return await self._preset_step("user", user_input)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        self._entries = await solar_forecast_entries(self.hass)
        return await super().async_step_reconfigure(user_input)

    def _validate(self, data: dict[str, Any]) -> dict[str, str]:
        # a forecast or a limit works against the measured solar power: without it the plan cannot use them
        uses = (CONF_SOLAR_ENTRIES, CONF_SOLAR_ENTITIES, CONF_SOLAR_MODELS, CONF_PV_LIMIT_ENTITY)
        if not data.get(CONF_SOLAR_POWER) and any(data.get(k) for k in uses):
            return {CONF_SOLAR_POWER: "solar_power_required"}
        if data.get(CONF_SOLAR_MODELS) and not (data.get(CONF_SOLAR_KWP) or data.get(CONF_PV_PEAK_W)):
            return {"base": "solar_kwp_required"}
        return {}

    def _schema(self, c: dict[str, Any], name: str) -> vol.Schema:
        entries = dict(self._entries)
        for key in c.get(CONF_SOLAR_ENTRIES) or []:
            entries.setdefault(key, f"{key} (not loaded)")  # a saved one that is not loaded now: shown, removable
        entry_selector = sel.SelectSelector(sel.SelectSelectorConfig(
            options=[sel.SelectOptionDict(value=k, label=v) for k, v in entries.items()], multiple=True))
        return _layout(
            {vol.Required(CONF_NAME, default=name): TEXT, _opt(CONF_SOLAR_POWER, c): POWER,
             _req(CONF_SOLAR_VALUE, c): _choice(SOLAR_VALUES, "solar_value")},
            ("solar_forecast", {
                _opt(CONF_SOLAR_ENTRIES, c): entry_selector,
                _opt(CONF_SOLAR_ENTITIES, c): _ent(["sensor"], True),
                _opt(CONF_SOLAR_MODELS, c): sel.SelectSelector(sel.SelectSelectorConfig(
                    options=[sel.SelectOptionDict(value=k, label=v) for k, v in SOLAR_MODELS.items()], multiple=True)),
                _opt(CONF_SOLAR_KWP, c): _num(0, 100, 0.01, "kWp"),
                _req(CONF_SOLAR_TILT, c): _num(0, 90, 1, "°"),
                _req(CONF_SOLAR_AZIMUTH, c): _num(0, 360, 1, "°"),
                _opt(CONF_SOLAR_PLANES, c): sel.ObjectSelector(sel.ObjectSelectorConfig(
                    multiple=True, translation_key="solar_planes", label_field="kwp", description_field="azimuth", fields={
                        "kwp": {"selector": _num(0.1, 100, 0.01, "kWp"), "required": True},
                        "tilt": {"selector": _num(0, 90, 1, "°"), "required": True},
                        "azimuth": {"selector": _num(0, 360, 1, "°"), "required": True}})),
                _req(CONF_SOLAR_COMBINE, c): _choice(COMBINE_METHODS, "solar_combine"),
                _req(CONF_SOLAR_SCALE, c): _num(0, 2, 0.05),
                _req(CONF_SOLAR_LEARN, c): BOOL,
            }, False),
            ("solar_limit", {
                _req(CONF_PV_LIMIT_ON, c): BOOL,
                _opt(CONF_PV_LIMIT_ENTITY, c): _ent(["number", "input_number", "switch"]),
                _opt(CONF_PV_LIMIT_SWITCH, c): _ent(["switch", "input_boolean"]),
                _opt(CONF_PV_PEAK_W, c): _num(0, 100000, 10, "W"),
            }, True),
            ("measurement", {
                _req(CONF_SOLAR_DELAY_S, c): _num(0, 120, 0.1, "s"),
                _opt(CONF_SOLAR_FAST_POWER, c): POWER,
                _req(CONF_SOLAR_FAST_DELAY_S, c): _num(0, 30, 0.1, "s"),
            }, True),
        )


class BatterySubentryFlow(_DeviceSubentryFlow):
    presets = [PRESET_GENERIC, PRESET_ANKER, PRESET_MARSTEK, PRESET_SESSY, PRESET_ZENDURE, PRESET_SOLAREDGE, PRESET_SOLAREDGE_CORE]
    detect_kind = "battery"
    name_key = "battery"
    name_fallback = "Home battery"
    hidden_keys = (CONF_BATTERY_PHASE, CONF_BATTERY_CHARGES_CAR)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """The form shows trading as it is now: the dashboard switch and numbers change it after setup."""
        sub = self._get_reconfigure_subentry()
        # version 0.x kept the trading section nested, and set charging and discharging apart
        self._data = roundtrip_setting(_flatten(dict(sub.data)))
        rt = getattr(self._get_entry(), "runtime_data", None)
        bat = getattr(rt, "battery", None)
        if bat is not None and bat.subentry_id == sub.subentry_id:
            self._data.update({CONF_ALLOW_EXPORT: bool(bat.trading), CONF_TRADE_MIN_MARGIN: round(bat.trade_margin, 4),
                               CONF_TRADE_RESERVE_SOC: round(bat.trade_reserve, 1)})
        return await self.async_step_details()

    def _schema(self, c: dict[str, Any], name: str) -> vol.Schema:
        return _layout(
            {
                vol.Required(CONF_NAME, default=name): TEXT,
                vol.Required(CONF_SOC_ENTITY): _ent(SENSOR),
                _opt(CONF_CAPACITY_KWH, c): _num(0, 1000, 0.1, "kWh"),
                _opt(CONF_CAPACITY_ENTITY, c): _ent(SENSOR),
                _req(CONF_CONTROL_TYPE, c): _choice([CONTROL_SIGNED, CONTROL_DIRECTION], "control_type"),
                vol.Required(CONF_SETPOINT_ENTITY): _ent(["number", "input_number", "script"]),
                _req(CONF_MAX_CHARGE_W, c): _num(0, 100000, 10, "W"),
                _req(CONF_MAX_DISCHARGE_W, c): _num(0, 100000, 10, "W"),
            },
            ("limits", {
                _req(CONF_MIN_SOC, c): _num(0, 100, 1, "%"),
                _opt(CONF_MIN_SOC_ENTITY, c): _ent(SENSOR),
                _req(CONF_MAX_SOC, c): _num(0, 100, 1, "%"),
                _opt(CONF_MAX_SOC_ENTITY, c): _ent(SENSOR),
                _req(CONF_ALLOW_GRID_CHARGE, c): BOOL,
                _req(CONF_KEEP_SUN_ROOM, c): BOOL,
                _req(CONF_SUN_ROOM_LEVEL, c): _choice(list(ROOM_LEVELS), "sun_room_level"),
                # only with a charger: may the battery help charge the car, or cover the house only
                **({vol.Required(CONF_BATTERY_CHARGES_CAR, default=bool(c.get(CONF_BATTERY_CHARGES_CAR, any(
                    s.data.get(CONF_BATTERY_MAY_SUPPLY) for s in self._chargers())))): BOOL} if self._chargers() else {}),
                _req(CONF_CARE_MODE, c): BOOL,
                _req(CONF_CARE_MIN_SOC, c): _num(0, 100, 1, "%"),
                _req(CONF_CARE_MAX_SOC, c): _num(0, 100, 1, "%"),
            }, False),
            ("grid_guard", {
                _req(CONF_GRID_GUARD, c): BOOL,
                _opt(CONF_GRID_GUARD_A, c): _num(1, 200, 1, "A"),
                _req(CONF_GUARD_REFILL, c): BOOL,
                _req(CONF_GUARD_REFILL_LOW, c): _num(1, 90, 1, "%"),
                _req(CONF_GUARD_REFILL_TO, c): _num(2, 100, 1, "%"),
                # with one phase coming in there is nothing to choose
                **({_req(CONF_BATTERY_PHASE, c): _choice(["1", "2", "3", "0"], "battery_phase")} if self._hub_phases() > 1 else {}),
            }, True),
            ("trading", {
                _req(CONF_ALLOW_EXPORT, c): BOOL,
                _req(CONF_TRADE_MIN_MARGIN, c): _num(0, 1000, 0.001),
                _req(CONF_TRADE_RESERVE_SOC, c): _num(0, 100, 1, "%"),
                _req(CONF_TRADE_MAX_EXPORT_W, c): _num(0, 100000, 10, "W"),
            }, True),
            ("measurement", {
                _opt(CONF_BATTERY_POWER, c): POWER,
                _req(CONF_BATTERY_POWER_INVERT, c): BOOL,
                _req(CONF_BATTERY_DELAY_S, c): _num(0, 120, 0.1, "s"),
                _opt(CONF_BATTERY_FAST_POWER, c): POWER,
                _req(CONF_BATTERY_FAST_INVERT, c): BOOL,
                _req(CONF_BATTERY_FAST_DELAY_S, c): _num(0, 30, 0.1, "s"),
                _opt(CONF_CHARGE_POWER, c): POWER,
                _opt(CONF_DISCHARGE_POWER, c): POWER,
                _opt(CONF_AC_POWER, c): POWER,
                _opt(CONF_AC_ENERGY, c): _ent(["sensor"], device_class="energy"),
                _opt(CONF_BAT_CHARGE_ENERGY, c): _ent(["sensor"], device_class="energy"),
                _opt(CONF_BAT_DISCHARGE_ENERGY, c): _ent(["sensor"], device_class="energy"),
                **_energy_source(c, fast=True),
            }, True),
            ("control", {
                _req(CONF_SETPOINT_INVERT, c): BOOL,
                _opt(CONF_DIRECTION_ENTITY, c): _ent(["select", "input_select"]),
                _opt(CONF_DIRECTION_CHARGE, c): TEXT,
                _opt(CONF_DIRECTION_DISCHARGE, c): TEXT,
                _opt(CONF_DISCHARGE_SETPOINT_ENTITY, c): _ent(["number", "input_number", "script"]),
                _opt(CONF_MODE_ENTITY, c): _ent(["select", "input_select", "switch", "input_boolean"]),
                _opt(CONF_MODE_OPTION, c): TEXT,
                _opt(CONF_STOP_OPTION, c): TEXT,
                _req(CONF_MODE_RESTORE_S, c): _num(10, 3600, 5, "s"),
                _opt(CONF_STALL_OPTION, c): TEXT,
                _req(CONF_STALL_S, c): _num(30, 3600, 5, "s"),
            }, True),
            ("advanced", {
                _req(CONF_ROUNDTRIP_EFF, c): _num(0.5, 1, 0.01),
                _req(CONF_BATTERY_PRICE, c): _num(0, 100000000, 1),  # wide: in the user's own currency
                _req(CONF_BATTERY_CYCLES, c): _num(100, 20000, 100),
                _req(CONF_WEAR_COST, c): _num(0, 1000, 0.001),
                _req(CONF_WRITE_MIN_DELTA_W, c): _num(0, 1000, 1, "W"),
                _req(CONF_WRITE_MIN_INTERVAL_S, c): _num(0, 60, 0.5, "s"),
                _req(CONF_RESPONSE_S, c): _num(0, 60, 0.5, "s"),
                _req(CONF_MEASURE_DELAY_S, c): _num(0, 30, 0.1, "s"),
            }, True),
        )

    def _validate(self, data: dict[str, Any]) -> dict[str, str]:
        errors = {}
        if not data.get(CONF_CAPACITY_KWH) and not data.get(CONF_CAPACITY_ENTITY):
            errors[CONF_CAPACITY_KWH] = "capacity_required"
        if data.get(CONF_CONTROL_TYPE) == CONTROL_DIRECTION and not (
            data.get(CONF_DIRECTION_ENTITY) and data.get(CONF_DIRECTION_CHARGE) and data.get(CONF_DIRECTION_DISCHARGE)
        ):
            errors[CONF_DIRECTION_ENTITY] = "direction_required"
        if float(data.get(CONF_MIN_SOC, 0)) >= float(data.get(CONF_MAX_SOC, 100)):
            errors[CONF_MIN_SOC] = "min_above_max"
        if data.get(CONF_CARE_MODE) and float(data.get(CONF_CARE_MIN_SOC, 20)) >= float(data.get(CONF_CARE_MAX_SOC, 80)):
            errors[CONF_CARE_MIN_SOC] = "min_above_max"
        errors.update(_energy_source_error(data, (CONF_BATTERY_POWER, CONF_CHARGE_POWER, CONF_AC_POWER),
                                           (CONF_BATTERY_FAST_POWER,), (CONF_BAT_CHARGE_ENERGY, CONF_BAT_DISCHARGE_ENERGY)))
        return errors


class ChargerSubentryFlow(_DeviceSubentryFlow):
    presets = [PRESET_GENERIC, PRESET_GOE, PRESET_WALLBOX, PRESET_ZAPTEC, PRESET_PEBLAR, PRESET_OCPP, PRESET_V2C, PRESET_LEKTRICO,
               PRESET_NRGKICK, PRESET_OPENEVSE]
    detect_kind = "ev_charger"
    # the battery's help as set per charger by an older version, until the battery's own setting replaces it
    keep_keys = (CONF_EV_SOLAR_PRIORITY, CONF_BATTERY_MAY_SUPPLY, CONF_EV_CALENDAR_GEOCODE_CONSENT)  # the sun before the battery: now set in the order of the solar surplus
    # the car's own fields go to the car once one is set up; they stay for a car no tag is known of
    hidden_keys = (CONF_CHARGER_PHASE, CONF_EV_CAPACITY_KWH, CONF_EV_SOC_ENTITY, CONF_EV_CAPACITY_ENTITY, CONF_EV_RANGE_ENTITY,
                   CONF_EV_EFFICIENCY)
    name_key = "ev_charger"
    name_fallback = "EV charger"

    def _schema(self, c: dict[str, Any], name: str) -> vol.Schema:
        return _layout(
            {
                vol.Required(CONF_NAME, default=name): TEXT,
                vol.Required(CONF_CURRENT_ENTITY): _ent(["number", "input_number", "select", "input_select", "script"]),
                _req(CONF_CHARGER_PHASES, c): _choice(["1", "2", "3"], "phases"),
                **({_req(CONF_CHARGER_PHASE, c): _choice(["1", "2", "3"], "charger_phase")} if self._hub_phases() > 1 else {}),
                _req(CONF_MIN_A, c): _num(1, 32, 1, "A"),
                _req(CONF_MAX_A, c): _num(1, 80, 1, "A"),
                _opt(CONF_CHARGER_POWER, c): POWER,
                _opt(CONF_CHARGER_ENERGY, c): _ent(["sensor"], device_class="energy"),
                **_energy_source(c),
                _req(CONF_CHARGER_HOUSE_EXCLUDE, c): BOOL,
                _opt(CONF_CONNECTED_ENTITY, c): _ent(["sensor", "binary_sensor"]),
            },
            ("car", {
                # the car's own battery, state of charge sensor and efficiency: set per car once cars are set up
                **({} if self._has_cars() else {
                    vol.Required(CONF_EV_CAPACITY_KWH, default=c.get(CONF_EV_CAPACITY_KWH, 60)): _num(1, 300, 0.5, "kWh"),
                    _opt(CONF_EV_SOC_ENTITY, c): _ent(SENSOR),
                    _opt(CONF_EV_CAPACITY_ENTITY, c): _ent(SENSOR),
                    _opt(CONF_EV_RANGE_ENTITY, c): _ent(["sensor"]),
                }),
                _req(CONF_DEFAULT_TARGET_SOC, c): _num(10, 100, 1, "%"),
                _req(CONF_DEFAULT_DEPARTURE, c): TIME,
                **({} if self._has_cars() else {_req(CONF_EV_EFFICIENCY, c): _num(0.5, 1, 0.01)}),
                _req(CONF_EV_HARD_LIMIT, c): _num(50, 100, 1, "%"),
                _req(CONF_EV_HARD_LIMIT_TRIP, c): BOOL,
                _req(CONF_EV_SUN_MODE, c): _choice(SUN_MODES, "ev_sun_mode"),
                _req(CONF_EV_SUN_BACK_S, c): _num(0, 1800, 5, "s"),
                _req(CONF_EV_SUN_SLACK_W, c): _num(0, 500, 5, "W"),
                _req(CONF_EV_SUN_PAST_GOAL, c): BOOL,
                _req(CONF_EV_NEGATIVE_CHARGE, c): BOOL,
            }, False),
            ("sun_curve", {k: v for w, s in CONF_EV_SUN_CURVE for k, v in (
                (_req(w, c), _num(5, 5000, 5, "W")), (_req(s, c), _num(5, 3600, 5, "s")))}, False),
            ("trips", {
                _req(CONF_EV_PLUG_REMINDER, c): BOOL,
                _req(CONF_EV_PLUG_REMINDER_TIME, c): TIME,
                _req(CONF_EV_SURPLUS_NOTIFY, c): BOOL,
                _req(CONF_EV_SURPLUS_NOTIFY_W, c): _num(100, 20000, 100, "W"),
                _req(CONF_EV_SURPLUS_NOTIFY_KWH, c): _num(0.5, 50, 0.5, "kWh"),
                _opt(CONF_EV_PLUG_REMINDER_PEOPLE, c): _ent(["person"], multiple=True),
                _opt(CONF_EV_CALENDAR, c): _ent(["calendar"]),
                _opt(CONF_EV_CALENDAR_URL, c): sel.TextSelector(sel.TextSelectorConfig(type=sel.TextSelectorType.URL)),
                _opt(CONF_EV_CALENDAR_FILTER, c): TEXT,
                _req(CONF_EV_CALENDAR_LEAD_MIN, c): _num(0, 240, 5, "min"),
                _req(CONF_EV_CALENDAR_DISTANCE, c): BOOL,
                _req(CONF_EV_CALENDAR_ROUTE, c): BOOL,
                _req(CONF_EV_CALENDAR_GEOCODE, c): BOOL,
                _req(CONF_EV_TRIP_RESERVE_KM, c): _num(0, 500, 5, "km"),
                _req(CONF_EV_CONSUMPTION, c): _num(5, 50, 0.5, "kWh/100 km"),
            }, True),
            ("switching", {
                _opt(CONF_ENABLE_ENTITY, c): _ent(["switch", "input_boolean", "select", "input_select"]),
                _opt(CONF_ENABLE_ON, c): TEXT,
                _opt(CONF_ENABLE_OFF, c): TEXT,
                _req(CONF_ENABLE_INVERT, c): BOOL,
                _req(CONF_PAUSE_BY_CURRENT, c): BOOL,
                _opt(CONF_CONNECTED_STATES, c): _text_list(),
            }, True),
            ("phase_switch", {
                _opt(CONF_PHASE_ENTITY, c): _ent(["select", "input_select", "switch", "input_boolean", "number", "input_number"]),
                _opt(CONF_PHASE_ONE, c): TEXT,
                _opt(CONF_PHASE_MANY, c): TEXT,
                _req(CONF_PHASE_INTERVAL_MIN, c): _num(2, 240, 1, "min"),
            }, True),
            ("v2x", {
                _req(CONF_V2X_MODE, c): _choice(V2X_MODES, "v2x_mode"),
                _opt(CONF_V2X_SETPOINT, c): _ent(["number", "input_number", "script"]),
                _req(CONF_V2X_INVERT, c): BOOL,
                _opt(CONF_V2X_OPTION_ENTITY, c): _ent(["select", "input_select"]),
                _opt(CONF_V2X_OPTION_DISCHARGE, c): TEXT,
                _opt(CONF_V2X_OPTION_CHARGE, c): TEXT,
                _opt(CONF_V2X_POWER, c): POWER,
                _req(CONF_V2X_MAX_W, c): _num(100, 50000, 10, "W"),
                _req(CONF_V2X_MIN_SOC, c): _num(5, 100, 1, "%"),
                _req(CONF_V2X_MARGIN, c): _num(0, 1000, 0.001),
                _req(CONF_V2X_WEAR, c): _num(0, 1000, 0.001),
                _req(CONF_V2X_EFFICIENCY, c): _num(0.5, 1, 0.01),
            }, True),
            ("control", {
                _req(CONF_SAFETY_BAND_A, c): _num(0, 16, 0.5, "A"),
                _req(CONF_UPSCALE_DELAY_S, c): _num(0, 3600, 5, "s"),
                _req(CONF_MAX_UP_STEP_A, c): _num(1, 32, 1, "A"),
                _req(CONF_START_DELAY_S, c): _num(0, 1800, 5, "s"),
                _req(CONF_STOP_DELAY_S, c): _num(0, 3600, 5, "s"),
                _req(CONF_RESPONSE_S, c): _num(0, 120, 1, "s"),
                _req(CONF_MEASURE_DELAY_S, c): _num(0, 30, 0.1, "s"),
                _req(CONF_CURRENT_WRITE_INTERVAL_S, c): _num(0, 300, 1, "s"),
                _req(CONF_STOP_CURRENT_A, c): _num(0, 32, 1, "A"),
            }, True),
        )

    def _complete(self, data: dict[str, Any]) -> None:
        """Looking addresses up at OpenStreetMap: chosen in this form (which says what is sent) is the consent, kept
        with its time; switched off, it is gone."""
        if not data.get(CONF_EV_CALENDAR_GEOCODE):
            data.pop(CONF_EV_CALENDAR_GEOCODE_CONSENT, None)
        elif not data.get(CONF_EV_CALENDAR_GEOCODE_CONSENT):
            data[CONF_EV_CALENDAR_GEOCODE_CONSENT] = dt_util.utcnow().isoformat(timespec="seconds")

    def _has_cars(self) -> bool:
        """Cars set up for this charger (a car without a charger: the only one): they carry the battery size."""
        if self.source != "reconfigure":
            return False
        try:
            me = self._get_reconfigure_subentry().subentry_id
        except Exception:  # noqa: BLE001
            return False
        n = len(self._chargers())
        return any(s.subentry_type == SUBENTRY_VEHICLE and (s.data.get(CONF_VEHICLE_CHARGER) == me
                                                           or (not s.data.get(CONF_VEHICLE_CHARGER) and n == 1))
                   for s in self._get_entry().subentries.values())

    def _validate(self, data: dict[str, Any]) -> dict[str, str]:
        errors = {}
        if float(data.get(CONF_MIN_A, 6)) > float(data.get(CONF_MAX_A, 16)):
            errors[CONF_MIN_A] = "min_above_max"
        enable = data.get(CONF_ENABLE_ENTITY) or ""
        if enable.split(".")[0] in ("select", "input_select") and not (data.get(CONF_ENABLE_ON) and data.get(CONF_ENABLE_OFF)):
            errors[CONF_ENABLE_ENTITY] = "enable_options_required"
        errors.update(_energy_source_error(data, (CONF_CHARGER_POWER,), counter=(CONF_CHARGER_ENERGY,)))
        phase = data.get(CONF_PHASE_ENTITY) or ""
        if phase:
            if int(data.get(CONF_CHARGER_PHASES) or 1) < 2:
                errors[CONF_CHARGER_PHASES] = "phase_needs_three"
            elif phase.split(".")[0] in ("select", "input_select") and not (data.get(CONF_PHASE_ONE) and data.get(CONF_PHASE_MANY)):
                errors["base"] = "phase_options_required"
        if data.get(CONF_V2X_MODE, V2X_OFF) != V2X_OFF:
            # HomeEMS must be able to set the discharge and to see that it really flows (and stops)
            if not data.get(CONF_V2X_SETPOINT):
                errors["base"] = "v2x_setpoint_required"
            elif not (data.get(CONF_CHARGER_POWER) or data.get(CONF_V2X_POWER)):
                errors[CONF_CHARGER_POWER] = "v2x_power_required"
            elif data.get(CONF_V2X_OPTION_ENTITY) and not (data.get(CONF_V2X_OPTION_DISCHARGE)
                                                           and data.get(CONF_V2X_OPTION_CHARGE)):
                errors["base"] = "v2x_options_required"
        return errors


class VehicleSubentryFlow(_DeviceSubentryFlow):
    """A car of its own at a charger, told apart by the tag (card) it charges with: its own state of charge."""

    presets = [PRESET_GENERIC, PRESET_TESLA_FLEET, PRESET_TESLEMETRY, PRESET_TESSIE, PRESET_RENAULT, PRESET_VOLVO]
    preset_kind = detect_kind = "vehicle"
    name_key = "vehicle"
    name_fallback = "Car"
    hidden_keys = (CONF_VEHICLE_V2X, CONF_VEHICLE_V2X_MIN_SOC)

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        # the tag entity: one that says which card started the charging (go-e: "trx"); its state now is the tag of
        # the car plugged in, a good guess for the car being set up
        tag = next((s.entity_id for s in self.hass.states.async_all(["select", "sensor"])
                    if s.entity_id.endswith(("_trx", "_id_tag"))), None)
        now = self.hass.states.get(tag) if tag else None
        # both or neither: the form does not take the entity without a tag
        if now is not None and now.state not in ("unknown", "unavailable", "null", "none", "0", ""):
            self._data[CONF_VEHICLE_TAG_ENTITY] = tag
            self._data[CONF_VEHICLE_TAG] = [now.state]
        chargers = self._chargers()
        if chargers:
            self._data[CONF_VEHICLE_CHARGER] = chargers[0].subentry_id
        return await self._preset_step("user", user_input)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        self._data = dict(self._get_reconfigure_subentry().data)
        if self._data.get(CONF_VEHICLE_CHARGER) not in {s.subentry_id for s in self._chargers()}:
            self._data.pop(CONF_VEHICLE_CHARGER, None)  # that charger was removed: the user chooses another
        return await self.async_step_details()

    def _schema(self, c: dict[str, Any], name: str) -> vol.Schema:
        chargers = [sel.SelectOptionDict(value=s.subentry_id, label=s.title) for s in self._chargers()]
        return _layout({
            vol.Required(CONF_NAME, default=name): TEXT,
            **({_req(CONF_VEHICLE_CHARGER, c): sel.SelectSelector(sel.SelectSelectorConfig(
                options=chargers, mode=sel.SelectSelectorMode.DROPDOWN))} if len(chargers) > 1 else {}),
            _opt(CONF_VEHICLE_TAG_ENTITY, c): _ent(["sensor", "select", "input_select", "input_text"]),
            # one car, one or more tags (each card it may charge with)
            _opt(CONF_VEHICLE_TAG, {**c, CONF_VEHICLE_TAG: vehicle_tags(c.get(CONF_VEHICLE_TAG))}):
                sel.TextSelector(sel.TextSelectorConfig(multiple=True)),
            _opt(CONF_VEHICLE_PLUG_ENTITY, c): _ent(["binary_sensor", "input_boolean"]),
            vol.Required(CONF_EV_CAPACITY_KWH, default=c.get(CONF_EV_CAPACITY_KWH, 60)): _num(1, 300, 0.5, "kWh"),
            _opt(CONF_EV_SOC_ENTITY, c): _ent(SENSOR),
            _opt(CONF_EV_CAPACITY_ENTITY, c): _ent(SENSOR),
            _opt(CONF_EV_RANGE_ENTITY, c): _ent(["sensor"]),
            _req(CONF_EV_EFFICIENCY, c): _num(0.5, 1, 0.01),
            # its own limit, before the charger's; empty: the charger's
            _opt(CONF_EV_HARD_LIMIT, {CONF_EV_HARD_LIMIT: c.get(CONF_EV_HARD_LIMIT) or []}): _num(50, 100, 1, "%"),
            _req(CONF_VEHICLE_OWN_SETTINGS, c): BOOL,
            # only with a charger that can discharge a car
            **({_req(CONF_VEHICLE_V2X, c): BOOL, _opt(CONF_VEHICLE_V2X_MIN_SOC, c): _num(5, 100, 1, "%")}
               if any(s.data.get(CONF_V2X_MODE, V2X_OFF) != V2X_OFF for s in self._chargers()) else {}),
        })

    def _validate(self, data: dict[str, Any]) -> dict[str, str]:
        data[CONF_VEHICLE_TAG] = vehicle_tags(data.get(CONF_VEHICLE_TAG))
        if data.get(CONF_VEHICLE_TAG_ENTITY) and not data[CONF_VEHICLE_TAG]:
            return {CONF_VEHICLE_TAG: "tag_required"}
        if data[CONF_VEHICLE_TAG] and not data.get(CONF_VEHICLE_TAG_ENTITY):
            return {CONF_VEHICLE_TAG_ENTITY: "tag_entity_required"}
        if CONF_VEHICLE_CHARGER not in data and self._chargers():
            data[CONF_VEHICLE_CHARGER] = self._chargers()[0].subentry_id
        if self._tag_taken(data):
            return {CONF_VEHICLE_TAG: "tag_in_use"}
        return {}

    def _tag_taken(self, data: dict[str, Any]) -> bool:
        """A tag of this car that another car at the same charger (same tag entity) has too: which car charges
        could not be told."""
        try:
            me = self._get_reconfigure_subentry().subentry_id if self.source == "reconfigure" else None
            subs = list(self._get_entry().subentries.values())
        except Exception:  # noqa: BLE001
            return False
        mine = {t.lower() for t in data[CONF_VEHICLE_TAG]}
        if not mine:
            return False
        for s in subs:
            if s.subentry_type != SUBENTRY_VEHICLE or s.subentry_id == me:
                continue
            if s.data.get(CONF_VEHICLE_TAG_ENTITY) != data.get(CONF_VEHICLE_TAG_ENTITY):
                continue
            if (s.data.get(CONF_VEHICLE_CHARGER) or None) not in (None, data.get(CONF_VEHICLE_CHARGER) or None) \
                    and data.get(CONF_VEHICLE_CHARGER):
                continue
            if mine & {t.lower() for t in vehicle_tags(s.data.get(CONF_VEHICLE_TAG))}:
                return True
        return False


class ProfileSubentryFlow(_DeviceSubentryFlow):
    """Settings that go over the normal ones for a while: chosen by hand, or by an entity (nobody home, a holiday)."""

    keep_keys = (CONF_PROFILE_KIND,)

    @property
    def name_key(self) -> str:  # type: ignore[override]
        return f"profile_{self._data.get(CONF_PROFILE_KIND, 'custom')}"

    @property
    def name_fallback(self) -> str:  # type: ignore[override]
        return {"home": "At home", "away": "Away", "vacation": "Vacation", "saving": "Maximum saving",
                "outage": "Power cut expected"}.get(self._data.get(CONF_PROFILE_KIND, ""), "Profile")

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if user_input is not None:
            kind = user_input[CONF_PROFILE_KIND]
            self._data = {CONF_PROFILE_KIND: kind, **PROFILE_PRESETS.get(kind, {})}
            setback = self._data.get(CONF_PROFILE_SETBACK)
            if setback and self._fahrenheit():  # set in °C: the same difference in °F, in the steps of the field
                self._data[CONF_PROFILE_SETBACK] = round(float(setback) * 1.8 * 2) / 2
            return await self.async_step_details()
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required(CONF_PROFILE_KIND, default=PROFILE_KINDS[0]): sel.SelectSelector(sel.SelectSelectorConfig(
                options=PROFILE_KINDS, translation_key="profile_kind", mode=sel.SelectSelectorMode.LIST))}))

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        self._data = dict(self._get_reconfigure_subentry().data)
        there = {d["value"] for d in self._devices()}  # a removed device is no choice any more: the form would refuse it
        self._data[CONF_PROFILE_PAUSE] = [i for i in self._data.get(CONF_PROFILE_PAUSE) or [] if i in there]
        return await self.async_step_details()

    def _devices(self) -> list[sel.SelectOptionDict]:
        """The devices a profile can pause: programs HomeEMS starts, and the loads it switches or sets."""
        try:
            subs = self._get_entry().subentries.values()
        except Exception:  # noqa: BLE001 - outside a real flow
            return []
        return [sel.SelectOptionDict(value=s.subentry_id, label=s.title) for s in subs
                if s.subentry_type == SUBENTRY_APPLIANCE and s.data.get(CONF_KIND) not in (KIND_MONITOR, KIND_HYBRID)]

    def _schema(self, c: dict[str, Any], name: str) -> vol.Schema:
        devices = self._devices()
        return _layout(
            {
                vol.Required(CONF_NAME, default=name): TEXT,
                _opt(CONF_PROFILE_BATTERY_MODE, c): _choice(BATTERY_MODES, "battery_mode"),
                _opt(CONF_PROFILE_RESERVE_SOC, c): _num(0, 100, 1, "%"),
                _opt(CONF_PROFILE_TRADING, c): _choice(["on", "off"], "on_off"),
                _opt(CONF_PROFILE_SOLAR_VALUE, c): _choice(SOLAR_VALUES, "solar_value"),
                _opt(CONF_PROFILE_EV_MODE, c): _choice(EV_MODES, "ev_mode"),
                _opt(CONF_PROFILE_EV_TARGET, c): _num(10, 100, 1, "%"),
                vol.Required(CONF_PROFILE_NO_V2X, default=bool(c.get(CONF_PROFILE_NO_V2X))): BOOL,
                _opt(CONF_PROFILE_SETBACK, c): _num(0, 20, 0.5, "°"),
            },
            ("devices", {_opt(CONF_PROFILE_PAUSE, c): sel.SelectSelector(sel.SelectSelectorConfig(
                options=devices, multiple=True))} if devices else {}, False),
            ("trigger", {
                _opt(CONF_PROFILE_TRIGGER, c): _ent(),
                _opt(CONF_PROFILE_TRIGGER_STATES, c): _text_list(),
            }, False),
        )


class ApplianceSubentryFlow(_DeviceSubentryFlow):
    """First the kind of device, then a form that fits it."""

    presets = [PRESET_GENERIC, PRESET_MIELE_CORE, PRESET_MIELE, PRESET_HOME_CONNECT, PRESET_SMARTTHINGS, PRESET_LG]
    detect_kind = "appliance"
    _freezer = False  # added as a freezer: cooling, with other values to start from

    @property
    def _kind(self) -> str:
        return self._data.get(CONF_KIND, KIND_PROGRAM)

    @property
    def name_key(self) -> str:  # type: ignore[override]
        return KIND_FREEZER if self._freezer else self._kind

    @property
    def name_fallback(self) -> str:  # type: ignore[override]
        return {KIND_PROGRAM: "Appliance", KIND_HEATING: "Heating", KIND_COOLING: "Air conditioning",
                KIND_HOT_WATER: "Boiler", KIND_SWITCHED: "Switched load", KIND_MONITOR: "Measured device",
                KIND_FREEZER: "Freezer", KIND_HYBRID: "Hybrid heat pump"}[self.name_key]

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if user_input is not None:
            kind = user_input[CONF_KIND]
            self._freezer = kind == KIND_FREEZER
            self._data = {CONF_KIND: KIND_COOLING if self._freezer else kind}
            if self._kind == KIND_PROGRAM:
                return await self.async_step_program()
            return await self.async_step_details()
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required(CONF_KIND, default=KIND_PROGRAM): sel.SelectSelector(sel.SelectSelectorConfig(
                options=APPLIANCE_KINDS, translation_key="appliance_kind", mode=sel.SelectSelectorMode.LIST)),
        }))

    async def async_step_program(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._preset_step("program", user_input)

    async def async_step_details(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        step_id = "details" if self._kind == KIND_PROGRAM else self._kind
        return await self._form(step_id, user_input, kind_defaults(self._kind, self._fahrenheit(), self._freezer))

    # one step per kind, so each gets its own title and texts
    async def async_step_heating(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self.async_step_details(user_input)

    async def async_step_cooling(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self.async_step_details(user_input)

    async def async_step_hot_water(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self.async_step_details(user_input)

    async def async_step_switched(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self.async_step_details(user_input)

    async def async_step_hybrid(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self.async_step_details(user_input)

    async def async_step_monitor(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self.async_step_details(user_input)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        self._data = {CONF_KIND: KIND_PROGRAM, **self._get_reconfigure_subentry().data}
        return await self.async_step_details()

    def _schema(self, c: dict[str, Any], name: str) -> vol.Schema:
        if self._kind == KIND_PROGRAM:
            return self._program_schema(c, name)
        if self._kind == KIND_SWITCHED:
            return self._switched_schema(c, name)
        if self._kind == KIND_HYBRID:
            return self._hybrid_schema(c, name)
        if self._kind == KIND_MONITOR:
            return _layout({
                vol.Required(CONF_NAME, default=name): TEXT,
                vol.Required(CONF_POWER_ENTITY): POWER,
                _opt(CONF_ENERGY_ENTITY, c): _ent(["sensor"], device_class="energy"),
                **_energy_source(c),
                _req(CONF_LEARN_SEPARATE, c): BOOL,
            })
        return self._thermal_schema(c, name)

    def _program_schema(self, c: dict[str, Any], name: str) -> vol.Schema:
        return _layout(
            {
                vol.Required(CONF_NAME, default=name): TEXT,
                _req(CONF_ACTUATOR, c): _choice([ACTUATOR_BUTTON, ACTUATOR_SELECT, ACTUATOR_SWITCH, ACTUATOR_SCRIPT, ACTUATOR_NONE], "actuator"),
                _opt(CONF_START_ENTITY, c): _ent(["button", "select", "input_select", "switch", "input_boolean", "script"]),
                _opt(CONF_START_OPTION, c): TEXT,
                _opt(CONF_POWER_ENTITY, c): POWER,
                _opt(CONF_ENERGY_ENTITY, c): _ent(["sensor"], device_class="energy"),
                **_energy_source(c),
                _req(CONF_DURATION_MIN, c): _num(1, 1440, 1, "min"),
                _req(CONF_ENERGY_KWH, c): _num(0.01, 100, 0.01, "kWh"),
                _req(CONF_DEFAULT_FINISH, c): TIME,
                _req(CONF_AUTO_SCHEDULE, c): BOOL,
            },
            ("detection", {
                _opt(CONF_READY_ENTITY, c): _ent(),
                _opt(CONF_READY_STATES, c): _text_list(),
                _opt(CONF_STATE_ENTITY, c): _ent(),
                _opt(CONF_RUNNING_STATES, c): _text_list(),
                _req(CONF_RUNNING_THRESHOLD_W, c): _num(0, 5000, 1, "W"),
                _opt(CONF_STOP_ENTITY, c): _ent(["button", "switch", "input_boolean", "script"]),
                _req(CONF_SWITCH_OFF_AFTER, c): BOOL,
            }, True),
            ("advanced", {
                _req(CONF_PROFILE_SHAPE, c): _choice(["uniform", "heat_first"], "profile_shape"),
                _req(CONF_LEARN, c): BOOL,
                _req(CONF_MAX_AHEAD_H, c): _num(1, 96, 1, "h"),
                _req(CONF_CONFIRM_TIMEOUT_S, c): _num(5, 600, 5, "s"),
                _req(CONF_END_DEBOUNCE_S, c): _num(0, 3600, 10, "s"),
                _req(CONF_PROTECTED, c): BOOL,
            }, True),
        )

    def _hybrid_schema(self, c: dict[str, Any], name: str) -> vol.Schema:
        return _layout(
            {
                vol.Required(CONF_NAME, default=name): TEXT,
                _opt(CONF_CONTROL_ENTITY, c): _ent(["select", "input_select", "switch", "input_boolean"]),
                _opt(CONF_HYBRID_ELECTRIC, c): TEXT,
                _opt(CONF_HYBRID_GAS, c): TEXT,
                _req(CONF_HYBRID_INVERT, c): BOOL,
                _req(CONF_RATED_POWER_W, c): _num(0, 50000, 50, "W"),
            },
            ("gas", {
                _opt(CONF_GAS_PRICE_ENTITY, c): _ent(["sensor", "input_number", "number"]),
                _req(CONF_GAS_PRICE, c): _num(0, 10, 0.001, f"{self.hass.config.currency}/m³"),
                _req(CONF_GAS_KWH, c): _num(5, 15, 0.01, "kWh/m³"),
                _req(CONF_BOILER_EFF, c): _num(50, 110, 1, "%"),
            }, False),
            ("heat_pump", {
                _req(CONF_COP_COLD, c): _num(1, 8, 0.1),
                _req(CONF_COP_MILD, c): _num(1, 8, 0.1),
                _opt(CONF_HYBRID_MIN_TEMP, c): _num(-40, 60, 0.5, self._temp_unit()),
            }, False),
            ("advanced", {
                _req(CONF_HYBRID_MARGIN, c): _num(0, 50, 1, "%"),
                _req(CONF_HYBRID_INTERVAL_MIN, c): _num(5, 720, 5, "min"),
            }, True),
        )

    def _validate_hybrid(self, data: dict[str, Any]) -> dict[str, str]:
        entity = data.get(CONF_CONTROL_ENTITY) or ""
        if not entity:
            return {CONF_CONTROL_ENTITY: "control_entity_required"}
        if entity.split(".")[0] in ("select", "input_select"):
            electric, gas = data.get(CONF_HYBRID_ELECTRIC), data.get(CONF_HYBRID_GAS)
            if not electric or not gas or electric == gas:
                return {CONF_HYBRID_GAS if electric else CONF_HYBRID_ELECTRIC: "hybrid_options_required"}
            st = self.hass.states.get(entity)
            options = list((st.attributes.get("options") if st is not None else None) or [])
            for key in (CONF_HYBRID_ELECTRIC, CONF_HYBRID_GAS):
                if options and data[key] not in options:
                    return {key: "hybrid_unknown_option"}
        if not data.get(CONF_GAS_PRICE_ENTITY) and not float(data.get(CONF_GAS_PRICE) or 0) > 0:
            return {CONF_GAS_PRICE: "gas_price_required"}
        return {}

    def _thermal_schema(self, c: dict[str, Any], name: str) -> vol.Schema:
        u = self._temp_unit()
        hot = self._kind == KIND_HOT_WATER
        f = self._fahrenheit()
        top = (194 if hot else 104) if f else (90 if hot else 40)  # 90 / 40 °C
        low = -40 if self._kind == KIND_COOLING else 0  # a freezer
        span = (30 if hot else 10 if self._kind == KIND_COOLING else 5) * (1.8 if f else 1)
        price: dict[Any, Any] = {
            _req(CONF_LEARN_THERMAL, c): BOOL,
            _req(CONF_SUN_ONLY, c): BOOL,
            _req(CONF_CHEAP_PCT, c): _num(0, 100, 5, "%"),
            _req(CONF_BOOST_OFFSET, c): _num(0, span, 0.5, u),
            _req(CONF_EXPENSIVE_PCT, c): _num(0, 100, 5, "%"),
            _req(CONF_ECO_OFFSET, c): _num(0, span, 0.5, u),
            _req(CONF_USE_SURPLUS, c): BOOL,
            _req(CONF_SURPLUS_OFFSET, c): _num(0, span, 0.5, u),
            _opt(CONF_SURPLUS_TEMP, c): _num(low, top, 0.5, u),
            _opt(CONF_SURPLUS_W, c): _num(0, 50000, 50, "W"),
            _opt(CONF_BRIDGE_W, c): _num(0, 50000, 50, "W"),
        }
        if hot:
            price[_req(CONF_DAILY_HOURS, c)] = _num(0, 24, 0.25, "h")
            price[_req(CONF_READY_BY, c)] = TIME
        return _layout(
            {
                vol.Required(CONF_NAME, default=name): TEXT,
                _req(CONF_FLEX_CONTROL, c): _choice([FLEX_THERMOSTAT, FLEX_SWITCH], "flex_control"),
                _opt(CONF_CONTROL_ENTITY, c): _ent(["climate", "water_heater", "number", "input_number", "switch", "input_boolean"]),
                _opt(CONF_HVAC_ON_MODE, c): _choice(HVAC_ON_MODES, "hvac_on_mode"),
                _opt(CONF_TEMP_ENTITY, c): _ent(["sensor"], device_class="temperature"),
                _req(CONF_COMFORT_TEMP, c): _num(low, top, 0.5, u),
                _req(CONF_RATED_POWER_W, c): _num(0, 50000, 50, "W"),
                _opt(CONF_POWER_ENTITY, c): POWER,
                _opt(CONF_ENERGY_ENTITY, c): _ent(["sensor"], device_class="energy"),
                **_energy_source(c),
            },
            ("comfort", {
                _req(CONF_MIN_TEMP, c): _num(low, top, 0.5, u),
                _req(CONF_MAX_TEMP, c): _num(low, top, 0.5, u),
                _opt(CONF_COMFORT_ENTITY, c): _ent(["input_number", "number", "sensor"]),
            }, False),
            ("price", price, False),
            ("legionella_run", {
                _req(CONF_LEGIONELLA, c): BOOL,
                _req(CONF_LEGIONELLA_TEMP, c): _num(122 if f else 50, top, 1, u),
                _req(CONF_LEGIONELLA_HOLD_MIN, c): _num(1, 240, 1, "min"),
                _req(CONF_LEGIONELLA_DAYS, c): _num(1, 30, 1, "d"),
            } if hot else {}, False),
            ("advanced", {
                _req(CONF_HYSTERESIS, c): _num(0, 10, 0.1, u),
                _req(CONF_MIN_ON_MIN, c): _num(0, 240, 1, "min"),
                _req(CONF_MIN_OFF_MIN, c): _num(0, 240, 1, "min"),
                _req(CONF_SETPOINT_INTERVAL_MIN, c): _num(1, 240, 1, "min"),
                _req(CONF_SURPLUS_DELAY_S, c): _num(0, 3600, 10, "s"),
                _req(CONF_RUNNING_THRESHOLD_W, c): _num(0, 5000, 1, "W"),
                _req(CONF_PROTECTED, c): BOOL,
            }, True),
        )

    def _switched_schema(self, c: dict[str, Any], name: str) -> vol.Schema:
        return _layout(
            {
                vol.Required(CONF_NAME, default=name): TEXT,
                _opt(CONF_CONTROL_ENTITY, c): _ent(["switch", "input_boolean", "light", "fan", "climate", "water_heater"]),
                _opt(CONF_HVAC_ON_MODE, c): _choice(HVAC_ON_MODES, "hvac_on_mode"),
                _req(CONF_RATED_POWER_W, c): _num(0, 50000, 10, "W"),
                _opt(CONF_POWER_ENTITY, c): POWER,
                _opt(CONF_ENERGY_ENTITY, c): _ent(["sensor"], device_class="energy"),
                **_energy_source(c),
                _req(CONF_DAILY_HOURS, c): _num(0, 24, 0.25, "h"),
                _req(CONF_READY_BY, c): TIME,
            },
            ("price", {
                _req(CONF_SUN_ONLY, c): BOOL,
                _req(CONF_USE_SURPLUS, c): BOOL,
                _opt(CONF_SURPLUS_W, c): _num(0, 50000, 50, "W"),
                _opt(CONF_BRIDGE_W, c): _num(0, 50000, 50, "W"),
            }, False),
            ("advanced", {
                _req(CONF_MIN_ON_MIN, c): _num(0, 240, 1, "min"),
                _req(CONF_MIN_OFF_MIN, c): _num(0, 240, 1, "min"),
                _req(CONF_SURPLUS_DELAY_S, c): _num(0, 3600, 10, "s"),
                _req(CONF_RUNNING_THRESHOLD_W, c): _num(0, 5000, 1, "W"),
                _req(CONF_PROTECTED, c): BOOL,
            }, True),
        )

    def _validate(self, data: dict[str, Any]) -> dict[str, str]:
        found = _energy_source_error(data, (CONF_POWER_ENTITY,), counter=(CONF_ENERGY_ENTITY,))
        return found or self._validate_kind(data)

    def _validate_kind(self, data: dict[str, Any]) -> dict[str, str]:
        kind = data.get(CONF_KIND, KIND_PROGRAM)
        if kind == KIND_PROGRAM:
            if data.get(CONF_ACTUATOR) != ACTUATOR_NONE and not data.get(CONF_START_ENTITY):
                return {CONF_START_ENTITY: "start_entity_required"}
            start = str(data.get(CONF_START_ENTITY) or "")
            if data.get(CONF_ACTUATOR) != ACTUATOR_NONE and start.split(".")[0] in ("select", "input_select"):
                st = self.hass.states.get(start)
                options = list((st.attributes.get("options") if st is not None else None) or [])
                if not data.get(CONF_START_OPTION) or (options and data[CONF_START_OPTION] not in options):
                    return {CONF_START_OPTION: "start_option_required"}
            if data.get(CONF_AUTO_SCHEDULE) and not data.get(CONF_READY_ENTITY):
                return {CONF_AUTO_SCHEDULE: "ready_entity_required"}  # nothing else tells that a machine was filled
            return {}
        if kind == KIND_MONITOR:  # only measured: nothing to control
            return {}
        if kind == KIND_HYBRID:
            return self._validate_hybrid(data)
        errors: dict[str, str] = {}
        entity = data.get(CONF_CONTROL_ENTITY) or ""
        domain = entity.split(".")[0]
        switch = kind == KIND_SWITCHED or data.get(CONF_FLEX_CONTROL) == FLEX_SWITCH
        if not entity:
            errors[CONF_CONTROL_ENTITY] = "control_entity_required"
        elif switch and domain in ("number", "input_number"):
            errors[CONF_CONTROL_ENTITY] = "control_needs_switch"  # a number has no on and off
        elif not switch and domain not in ("climate", "water_heater", "number", "input_number"):
            errors[CONF_CONTROL_ENTITY] = "control_needs_thermostat"
        sun_only = bool(data.get(CONF_SUN_ONLY))
        if kind != KIND_SWITCHED:
            if switch and not data.get(CONF_TEMP_ENTITY) and not (
                    kind == KIND_HOT_WATER and not sun_only and float(data.get(CONF_DAILY_HOURS) or 0) > 0):
                errors[CONF_TEMP_ENTITY] = "temperature_required"
            lo, hi = data.get(CONF_MIN_TEMP), data.get(CONF_MAX_TEMP)
            if lo is not None and hi is not None and float(lo) >= float(hi):
                errors["base"] = "min_above_max"
            elif sun_only:
                by_degrees = not switch and float(data.get(CONF_SURPLUS_OFFSET) or 0) > 0
                if not by_degrees and data.get(CONF_SURPLUS_TEMP) is None:
                    errors[CONF_SURPLUS_TEMP] = "surplus_temperature_required"  # the one setpoint it is given
                elif by_degrees and lo is not None and hi is not None and entity:
                    # degrees are only added to a value within the limits: say so now, not when the sun shines
                    now = FlexLoadAdapter(self.hass, data).device_setpoint()
                    if now is not None and not float(lo) <= now <= float(hi):
                        errors["base"] = "setpoint_outside_limits"
            elif lo is not None and hi is not None and not float(lo) <= float(data.get(CONF_COMFORT_TEMP, lo)) <= float(hi):
                errors[CONF_COMFORT_TEMP] = "comfort_outside_limits"
            if kind == KIND_HOT_WATER and data.get(CONF_LEGIONELLA) and not errors:
                if not data.get(CONF_TEMP_ENTITY) and domain not in ("climate", "water_heater"):
                    errors[CONF_TEMP_ENTITY] = "legionella_needs_temperature"  # else nobody knows it got that hot
                elif hi is not None and float(data.get(CONF_LEGIONELLA_TEMP) or 0) > float(hi):
                    errors["base"] = "legionella_above_max"
        return errors
