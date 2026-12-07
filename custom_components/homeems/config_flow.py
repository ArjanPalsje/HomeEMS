"""Config flow, options flow and subentry flows for HomeEMS.

* Main flow: grid connection -> tariff -> forecasts. Creates the hub.
* Options (menu): grid & meters, tariff, forecasts & solar, control tuning.
* Subentries (added from the integration page): home battery (one),
  EV chargers (any number) and deferrable appliances (any number).
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry, ConfigFlow, ConfigFlowResult, ConfigSubentryFlow, OptionsFlow, SubentryFlowResult,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector as sel

from .adapters.sources import build_tariff, solar_forecast_entries, tariff_type
from .const import (
    ACTUATOR_BUTTON, ACTUATOR_NONE, ACTUATOR_SCRIPT, ACTUATOR_SWITCH, CONF_ACTUATOR, CONF_ALLOW_EXPORT,
    CONF_ALLOW_GRID_CHARGE, CONF_AUTO_SCHEDULE, CONF_BATTERY_MAY_SUPPLY, CONF_BATTERY_POWER,
    CONF_BATTERY_POWER_INVERT, CONF_CAPACITY_ENTITY, CONF_CAPACITY_KWH, CONF_CHARGE_EFF, CONF_CHARGE_POWER,
    CONF_CHARGER_ENERGY, CONF_CHARGER_PHASE, CONF_CHARGER_PHASES, CONF_CHARGER_POWER, CONF_CONFIRM_TIMEOUT_S,
    CONF_CONNECTED_ENTITY, CONF_CONNECTED_STATES, CONF_CONTROL_INTERVAL_S, CONF_CONTROL_TYPE, CONF_CURRENT_ENTITY,
    CONF_CURRENT_WRITE_INTERVAL_S, CONF_DEFAULT_DEPARTURE, CONF_DEFAULT_FINISH, CONF_DEFAULT_TARGET_SOC,
    CONF_DEVICE, CONF_DIRECTION_CHARGE, CONF_DIRECTION_DISCHARGE, CONF_DIRECTION_ENTITY, CONF_DISCHARGE_EFF_HIGH,
    CONF_DISCHARGE_EFF_LOW, CONF_DISCHARGE_POWER, CONF_DURATION_MIN, CONF_ECONOMIC_GATE, CONF_ENABLE_ENTITY,
    CONF_ENABLE_OFF, CONF_ENABLE_ON, CONF_END_DEBOUNCE_S, CONF_ENERGY_KWH, CONF_ENERGY_TAX, CONF_EV_CAPACITY_KWH,
    CONF_EV_EFFICIENCY, CONF_EV_SOC_ENTITY, CONF_EV_SOLAR_PRIORITY, CONF_EXPORT_ADJUST, CONF_EXPORT_ENTITIES,
    CONF_EXPORT_FIXED, CONF_EXPORT_FLOOR_ZERO, CONF_EXPORT_INCLUDE_VAT, CONF_EXPORT_LIMIT_W, CONF_EXPORT_MODE,
    CONF_EXPORT_VALUE_KEY, CONF_EXTRA_PCT, CONF_FALLBACK_W, CONF_FIXED_DUAL, CONF_FIXED_LOW, CONF_FIXED_NORMAL,
    CONF_FUSE_A, CONF_GRID_DELAY_S, CONF_GRID_FAST_DELAY_S, CONF_GRID_FAST_POWER, CONF_GRID_MAX_AGE_S,
    CONF_GRID_POWER, CONF_GRID_POWER_INVERT, CONF_HISTORY_DAYS, CONF_HORIZON_H, CONF_HOUSE_ENTITY,
    CONF_HOUSE_EXCLUDE_PLANNED, CONF_HOUSE_SOURCE, CONF_LEARN, CONF_LOW_END, CONF_LOW_START, CONF_MARKET_VALUE_KEY,
    CONF_MARKUP_FIXED, CONF_MARKUP_PCT, CONF_MAX_A, CONF_MAX_AHEAD_H, CONF_MAX_CHARGE_W, CONF_MAX_DISCHARGE_W,
    CONF_MAX_SOC, CONF_MAX_SOC_ENTITY, CONF_MAX_UP_STEP_A, CONF_MEASURE_DELAY_S, CONF_MIN_A, CONF_MIN_SOC,
    CONF_MIN_SOC_ENTITY, CONF_MODE_ENTITY, CONF_MODE_OPTION, CONF_MODE_RESTORE_S, CONF_NAME, CONF_NET_METERING,
    CONF_NET_METERING_END, CONF_PHASE_CURRENTS, CONF_PHASE_CURRENTS_FAST, CONF_PHASES, CONF_PI_DEADBAND,
    CONF_PI_KI, CONF_PI_KP, CONF_PI_MAX_STEP, CONF_PI_TARGET, CONF_PLAN_INTERVAL_S, CONF_POWER_ENTITY,
    CONF_PRESET, CONF_PRICE_ALL_IN, CONF_PRICE_ATTRIBUTE, CONF_PRICE_SCALE,
    CONF_PRICE_VALUE_KEY, CONF_PROFILE_SHAPE, CONF_PROTECTED, CONF_READY_ENTITY, CONF_READY_STATES,
    CONF_RECENT_WEIGHT, CONF_RESPONSE_S, CONF_RUNNING_STATES, CONF_RUNNING_THRESHOLD_W, CONF_SAFETY_BAND_A,
    CONF_SAFETY_MARGIN_A, CONF_SETPOINT_ENTITY, CONF_SETPOINT_INVERT, CONF_SETTLE_S, CONF_SLOT_MINUTES,
    CONF_SOC_ENTITY, CONF_SOLAR_COMBINE, CONF_SOLAR_ENTITIES, CONF_SOLAR_ENTRIES, CONF_SOLAR_POWER,
    CONF_SOLAR_SCALE, CONF_START_DELAY_S, CONF_START_ENTITY, CONF_STATE_ENTITY, CONF_STOP_DELAY_S,
    CONF_STOP_ENTITY, CONF_SWITCH_OFF_AFTER, CONF_TARIFF_TYPE, CONF_TERMINAL_FACTOR, CONF_UPSCALE_DELAY_S,
    CONF_VAT_PCT, CONF_VOLTAGE, CONF_VOLTAGE_ENTITY, CONF_WEAR_COST, CONF_WEEKDAY_WEIGHT, CONF_WEEKEND_LOW,
    CONF_WRITE_MIN_DELTA_W, CONF_WRITE_MIN_INTERVAL_S, CONTROL_DIRECTION, CONTROL_SIGNED, DEFAULTS, DOMAIN,
    EXPORT_ENTITY, EXPORT_FIXED, EXPORT_IMPORT, EXPORT_MARKET, HOUSE_DERIVED, HOUSE_SENSOR, NAME, PRESET_ANKER,
    PRESET_GENERIC, PRESET_GOE, PRESET_MIELE, SUBENTRY_APPLIANCE, SUBENTRY_BATTERY, SUBENTRY_CHARGER,
    TARIFF_FIXED, CONF_EXPORT_BELOW, CONF_PRICE_ENTITY, CONF_PRICE_FORECAST, CONF_PRICE_HISTORY_DAYS,
    CONF_PRICE_TOMORROW_ATTRIBUTE, CONF_PRICE_TOMORROW_ENTITY, EXPORT_IMPORT_MINUS, PRICE_FORECAST_FLAT,
    PRICE_FORECAST_HISTORY, TARIFF_BLOCKS, TARIFF_CURRENT, TARIFF_DAY_NIGHT, TARIFF_TYPES,
)
from .core.solar import COMBINE_METHODS
from .presets import suggestions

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


def _text_list() -> sel.SelectSelector:
    return sel.SelectSelector(sel.SelectSelectorConfig(options=[], multiple=True, custom_value=True))


BOOL = sel.BooleanSelector()
TEXT = sel.TextSelector()
TIME = sel.TimeSelector()
DATE = sel.DateSelector()
SENSOR = ["sensor", "input_number", "number"]
POWER = _ent(["sensor"], device_class="power")


_INT_CHOICES = (CONF_PHASES, CONF_SLOT_MINUTES, CONF_CHARGER_PHASES, CONF_CHARGER_PHASE)


def _value(key: str, conf: dict[str, Any]) -> Any:
    value = conf.get(key, DEFAULTS.get(key))
    if key in _INT_CHOICES and value is not None:
        return str(int(value))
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


# ------------------------------------------------------------------ schemas (shared by flows)


def grid_schema(c: dict[str, Any]) -> vol.Schema:
    return vol.Schema({
        _req(CONF_PHASES, c): _choice(["1", "3"], "phases"),
        _req(CONF_FUSE_A, c): _num(6, 100, 1, "A"),
        _req(CONF_VOLTAGE, c): _num(100, 260, 1, "V"),
        _req(CONF_SAFETY_MARGIN_A, c): _num(0, 20, 0.5, "A"),
        _req(CONF_GRID_POWER, c): POWER,
        _req(CONF_GRID_POWER_INVERT, c): BOOL,
        _opt(CONF_EXPORT_LIMIT_W, c): _num(0, 100000, 10, "W"),
    })


def meters_schema(c: dict[str, Any]) -> vol.Schema:
    return vol.Schema({
        _req(CONF_GRID_DELAY_S, c): _num(0, 30, 0.1, "s"),
        _req(CONF_GRID_MAX_AGE_S, c): _num(2, 600, 1, "s"),
        _opt(CONF_GRID_FAST_POWER, c): POWER,
        _req(CONF_GRID_FAST_DELAY_S, c): _num(0, 30, 0.1, "s"),
        _opt(CONF_PHASE_CURRENTS, c): _ent(["sensor"], True, "current"),
        _opt(CONF_PHASE_CURRENTS_FAST, c): _ent(["sensor"], True, "current"),
        _opt(CONF_VOLTAGE_ENTITY, c): _ent(["sensor"], device_class="voltage"),
    })


def tariff_type_schema(c: dict[str, Any]) -> vol.Schema:
    return vol.Schema({vol.Required(CONF_TARIFF_TYPE, default=tariff_type(c)): _choice(TARIFF_TYPES, "tariff_type")})


def _composition(c: dict[str, Any]) -> dict:
    return {
        _req(CONF_PRICE_SCALE, c): _num(0.000001, 1000, 0.000001),
        _req(CONF_PRICE_ALL_IN, c): BOOL,
        _req(CONF_MARKUP_PCT, c): _num(-100, 100, 0.01, "%"),
        _req(CONF_MARKUP_FIXED, c): _num(-10, 10, 0.00001),
        _req(CONF_ENERGY_TAX, c): _num(0, 10, 0.00001),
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
        _req(CONF_PRICE_ENTITY, c): _ent(["sensor"]),
        _opt(CONF_PRICE_ATTRIBUTE, c): TEXT,
        _opt(CONF_PRICE_TOMORROW_ENTITY, c): _ent(["sensor"]),
        _opt(CONF_PRICE_TOMORROW_ATTRIBUTE, c): TEXT,
        _opt(CONF_PRICE_VALUE_KEY, c): TEXT,
        _opt(CONF_MARKET_VALUE_KEY, c): TEXT,
        **_composition(c),
    })


DYNAMIC_EXPORT = [EXPORT_FIXED, EXPORT_IMPORT_MINUS, EXPORT_IMPORT, EXPORT_MARKET, EXPORT_ENTITY]
FIXED_EXPORT = [EXPORT_FIXED, EXPORT_IMPORT_MINUS]


def _net(c: dict[str, Any]) -> dict:
    return {_req(CONF_NET_METERING, c): BOOL, _opt(CONF_NET_METERING_END, c): DATE}


def export_schema(c: dict[str, Any]) -> vol.Schema:
    """Export compensation for the dynamic price types."""
    return vol.Schema({
        vol.Required(CONF_EXPORT_MODE, default=c.get(CONF_EXPORT_MODE) if c.get(CONF_EXPORT_MODE) in DYNAMIC_EXPORT
                     else EXPORT_FIXED): _choice(DYNAMIC_EXPORT, "export_mode"),
        _req(CONF_EXPORT_FIXED, c): _num(-10, 10, 0.00001),
        _req(CONF_EXPORT_BELOW, c): _num(-10, 10, 0.00001),
        _req(CONF_EXPORT_ADJUST, c): _num(-10, 10, 0.00001),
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
        _req(CONF_EXPORT_FIXED, c): _num(-10, 10, 0.00001),
        _req(CONF_EXPORT_BELOW, c): _num(-10, 10, 0.00001),
        _req(CONF_EXPORT_FLOOR_ZERO, c): BOOL,
        **_net(c),
    }


def fixed_schema(c: dict[str, Any]) -> vol.Schema:
    return vol.Schema({_req(CONF_FIXED_NORMAL, c): _num(0, 10, 0.00001), **_fixed_export(c)})


def day_night_schema(c: dict[str, Any]) -> vol.Schema:
    return vol.Schema({
        _req(CONF_FIXED_NORMAL, c): _num(0, 10, 0.00001),
        _req(CONF_FIXED_LOW, c): _num(0, 10, 0.00001),
        _req(CONF_LOW_START, c): TIME,
        _req(CONF_LOW_END, c): TIME,
        _req(CONF_WEEKEND_LOW, c): BOOL,
        **_fixed_export(c),
    })


TARIFF_STEPS = {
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


def forecast_schema(c: dict[str, Any], solar_entries: dict[str, str]) -> vol.Schema:
    entry_selector = sel.SelectSelector(sel.SelectSelectorConfig(
        options=[sel.SelectOptionDict(value=k, label=v) for k, v in solar_entries.items()], multiple=True))
    return vol.Schema({
        _req(CONF_HOUSE_SOURCE, c): _choice([HOUSE_DERIVED, HOUSE_SENSOR], "house_source"),
        _opt(CONF_HOUSE_ENTITY, c): POWER,
        _req(CONF_HOUSE_EXCLUDE_PLANNED, c): BOOL,
        _req(CONF_HISTORY_DAYS, c): _num(1, 60, 1, "d"),
        _req(CONF_WEEKDAY_WEIGHT, c): _num(1, 10, 0.5),
        _req(CONF_RECENT_WEIGHT, c): _num(1, 10, 0.5),
        _req(CONF_EXTRA_PCT, c): _num(0, 100, 1, "%"),
        _req(CONF_FALLBACK_W, c): _num(0, 20000, 10, "W"),
        _opt(CONF_SOLAR_POWER, c): POWER,
        _opt(CONF_SOLAR_ENTRIES, c): entry_selector,
        _opt(CONF_SOLAR_ENTITIES, c): _ent(["sensor"], True),
        _req(CONF_SOLAR_COMBINE, c): _choice(COMBINE_METHODS, "solar_combine"),
        _req(CONF_SOLAR_SCALE, c): _num(0, 2, 0.05),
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
        _req(CONF_ECONOMIC_GATE, c): BOOL,
        _req(CONF_TERMINAL_FACTOR, c): _num(0, 1.5, 0.01),
    })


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
            SUBENTRY_BATTERY: BatterySubentryFlow,
            SUBENTRY_CHARGER: ChargerSubentryFlow,
            SUBENTRY_APPLIANCE: ApplianceSubentryFlow,
        }

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._data.update(_normalise(user_input))
            return await self.async_step_tariff_type()
        schema = vol.Schema({vol.Required(CONF_NAME, default=NAME): TEXT}).extend(grid_schema({}).schema)
        return self.async_show_form(step_id="user", data_schema=schema)

    async def async_step_tariff_type(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._data.update(user_input)
            self._data.pop(CONF_FIXED_DUAL, None)
            return await getattr(self, f"async_step_{TARIFF_STEPS[user_input[CONF_TARIFF_TYPE]]}")()
        return self.async_show_form(step_id="tariff_type", data_schema=tariff_type_schema(self._data))

    async def _price_step(self, step_id: str, schema_fn, user_input: dict[str, Any] | None, next_step) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"attributes": "-"}
        if user_input is not None:
            data = {**self._data, **_clean(user_input)}
            errors, placeholders = check_prices(self.hass, self._data[CONF_TARIFF_TYPE], data)
            if not errors:
                self._data = data
                return await next_step()
        schema = schema_fn(self._data)
        if user_input is not None:
            schema = self.add_suggested_values_to_schema(schema, user_input)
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

    async def async_step_forecast(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(CONF_HOUSE_SOURCE) == HOUSE_SENSOR and not user_input.get(CONF_HOUSE_ENTITY):
                errors[CONF_HOUSE_ENTITY] = "house_entity_required"
            else:
                self._data.update(_clean(user_input))
                name = self._data.pop(CONF_NAME, NAME)
                return self.async_create_entry(title=name, data={}, options=self._data)
        entries = await solar_forecast_entries(self.hass)
        return self.async_show_form(step_id="forecast", data_schema=forecast_schema(self._data, entries), errors=errors)


class HomeEMSOptionsFlow(OptionsFlow):
    """Menu with one form per topic; the tariff is a small chain of forms."""

    def __init__(self) -> None:
        self._data: dict[str, Any] | None = None

    @property
    def _conf(self) -> dict[str, Any]:
        if self._data is None:
            self._data = dict(self.config_entry.options)
        return self._data

    def _store(self, user_input: dict[str, Any], schema: vol.Schema) -> None:
        """Merge a form into the options; cleared optional fields are removed."""
        conf = self._conf
        for marker in schema.schema:
            if isinstance(marker, vol.Optional) and not isinstance(marker, vol.Required) and str(marker) not in user_input:
                conf.pop(str(marker), None)
        conf.update(_clean(_normalise(user_input)))

    def _finish(self) -> ConfigFlowResult:
        return self.async_create_entry(data=self._conf)

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=["grid", "meters", "tariff_type", "forecast", "control"])

    async def _simple(self, step_id: str, schema: vol.Schema, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        if user_input is not None:
            self._store(user_input, schema)
            return self._finish()
        return self.async_show_form(step_id=step_id, data_schema=schema)

    async def async_step_grid(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._simple("grid", grid_schema(self._conf), user_input)

    async def async_step_meters(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._simple("meters", meters_schema(self._conf), user_input)

    async def async_step_control(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._simple("control", control_schema(self._conf), user_input)

    async def async_step_tariff_type(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._conf.update(user_input)
            self._conf.pop(CONF_FIXED_DUAL, None)
            return await getattr(self, f"async_step_{TARIFF_STEPS[user_input[CONF_TARIFF_TYPE]]}")()
        return self.async_show_form(step_id="tariff_type", data_schema=tariff_type_schema(self._conf))

    async def _price_step(self, step_id: str, schema_fn, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"attributes": "-"}
        schema = schema_fn(self._conf)
        if user_input is not None:
            errors, placeholders = check_prices(self.hass, self._conf[CONF_TARIFF_TYPE], {**self._conf, **user_input})
            if not errors:
                self._store(user_input, schema)
                return await self.async_step_tariff_export()
            schema = self.add_suggested_values_to_schema(schema, user_input)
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

    async def async_step_forecast(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entries = await solar_forecast_entries(self.hass)
        schema = forecast_schema(self._conf, entries)
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(CONF_HOUSE_SOURCE) == HOUSE_SENSOR and not user_input.get(CONF_HOUSE_ENTITY):
                errors[CONF_HOUSE_ENTITY] = "house_entity_required"
            else:
                self._store(user_input, schema)
                return self._finish()
        return self.async_show_form(step_id="forecast", data_schema=schema, errors=errors)


# ------------------------------------------------------------------ subentries


class _DeviceSubentryFlow(ConfigSubentryFlow):
    """Common steps: choose a preset (+ device), then fill in the details."""

    presets: list[str] = [PRESET_GENERIC]
    integration_filter: dict[str, str] = {}

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    def _schema(self) -> vol.Schema:
        raise NotImplementedError

    def _validate(self, data: dict[str, Any]) -> dict[str, str]:
        return {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if user_input is not None:
            preset = user_input.get(CONF_PRESET, PRESET_GENERIC)
            self._data = suggestions(self.hass, preset, user_input.get(CONF_DEVICE))
            self._data[CONF_PRESET] = preset
            return await self.async_step_details()
        fields: dict[Any, Any] = {vol.Required(CONF_PRESET, default=PRESET_GENERIC): _choice(self.presets, "preset")}
        if len(self.presets) > 1:
            fields[vol.Optional(CONF_DEVICE)] = sel.DeviceSelector(sel.DeviceSelectorConfig(
                filter=[sel.DeviceFilterSelectorConfig(integration=i) for i in self.presets if i != PRESET_GENERIC]))
        return self.async_show_form(step_id="user", data_schema=vol.Schema(fields))

    async def async_step_details(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        schema = self._schema()
        if user_input is not None:
            data = {CONF_PRESET: self._data.get(CONF_PRESET, PRESET_GENERIC), **_clean(_normalise(user_input))}
            errors = self._validate(data)
            if not errors:
                if self.source == "reconfigure":
                    return self.async_update_and_abort(
                        self._get_entry(), self._get_reconfigure_subentry(), data=data, title=data[CONF_NAME])
                return self.async_create_entry(title=data[CONF_NAME], data=data)
        return self.async_show_form(
            step_id="details", data_schema=self.add_suggested_values_to_schema(schema, _for_form(self._data)), errors=errors)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        self._data = dict(self._get_reconfigure_subentry().data)
        return await self.async_step_details()


class BatterySubentryFlow(_DeviceSubentryFlow):
    presets = [PRESET_GENERIC, PRESET_ANKER]

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        entry = self._get_entry()
        if any(s.subentry_type == SUBENTRY_BATTERY for s in entry.subentries.values()):
            return self.async_abort(reason="battery_exists")
        return await super().async_step_user(user_input)

    def _schema(self) -> vol.Schema:
        c: dict[str, Any] = {}
        return vol.Schema({
            vol.Required(CONF_NAME, default="Home battery"): TEXT,
            vol.Required(CONF_SOC_ENTITY): _ent(SENSOR),
            _opt(CONF_CAPACITY_KWH, c): _num(0, 1000, 0.1, "kWh"),
            _opt(CONF_CAPACITY_ENTITY, c): _ent(SENSOR),
            _req(CONF_MIN_SOC, c): _num(0, 100, 1, "%"),
            _opt(CONF_MIN_SOC_ENTITY, c): _ent(SENSOR),
            _req(CONF_MAX_SOC, c): _num(0, 100, 1, "%"),
            _opt(CONF_MAX_SOC_ENTITY, c): _ent(SENSOR),
            _opt(CONF_BATTERY_POWER, c): POWER,
            _req(CONF_BATTERY_POWER_INVERT, c): BOOL,
            _opt(CONF_CHARGE_POWER, c): POWER,
            _opt(CONF_DISCHARGE_POWER, c): POWER,
            _req(CONF_CONTROL_TYPE, c): _choice([CONTROL_SIGNED, CONTROL_DIRECTION], "control_type"),
            vol.Required(CONF_SETPOINT_ENTITY): _ent(["number", "input_number"]),
            _req(CONF_SETPOINT_INVERT, c): BOOL,
            _opt(CONF_DIRECTION_ENTITY, c): _ent(["select", "input_select"]),
            _opt(CONF_DIRECTION_CHARGE, c): TEXT,
            _opt(CONF_DIRECTION_DISCHARGE, c): TEXT,
            _req(CONF_MAX_CHARGE_W, c): _num(0, 100000, 10, "W"),
            _req(CONF_MAX_DISCHARGE_W, c): _num(0, 100000, 10, "W"),
            _req(CONF_CHARGE_EFF, c): _num(0.5, 1, 0.01),
            _req(CONF_DISCHARGE_EFF_LOW, c): _num(0.5, 1, 0.01),
            _req(CONF_DISCHARGE_EFF_HIGH, c): _num(0.5, 1, 0.01),
            _req(CONF_ALLOW_GRID_CHARGE, c): BOOL,
            _req(CONF_ALLOW_EXPORT, c): BOOL,
            _req(CONF_WEAR_COST, c): _num(0, 1, 0.001),
            _req(CONF_WRITE_MIN_DELTA_W, c): _num(0, 1000, 1, "W"),
            _req(CONF_WRITE_MIN_INTERVAL_S, c): _num(0, 60, 0.5, "s"),
            _req(CONF_RESPONSE_S, c): _num(0, 60, 0.5, "s"),
            _req(CONF_MEASURE_DELAY_S, c): _num(0, 30, 0.1, "s"),
            _opt(CONF_MODE_ENTITY, c): _ent(["select", "input_select"]),
            _opt(CONF_MODE_OPTION, c): TEXT,
            _req(CONF_MODE_RESTORE_S, c): _num(10, 3600, 5, "s"),
        })

    def _validate(self, data: dict[str, Any]) -> dict[str, str]:
        errors = {}
        if not data.get(CONF_CAPACITY_KWH) and not data.get(CONF_CAPACITY_ENTITY):
            errors[CONF_CAPACITY_KWH] = "capacity_required"
        if data.get(CONF_CONTROL_TYPE) == CONTROL_DIRECTION and not (
            data.get(CONF_DIRECTION_ENTITY) and data.get(CONF_DIRECTION_CHARGE) and data.get(CONF_DIRECTION_DISCHARGE)
        ):
            errors[CONF_DIRECTION_ENTITY] = "direction_required"
        return errors


class ChargerSubentryFlow(_DeviceSubentryFlow):
    presets = [PRESET_GENERIC, PRESET_GOE]

    def _schema(self) -> vol.Schema:
        c: dict[str, Any] = {}
        return vol.Schema({
            vol.Required(CONF_NAME, default="EV charger"): TEXT,
            vol.Required(CONF_CURRENT_ENTITY): _ent(["number", "input_number"]),
            _opt(CONF_ENABLE_ENTITY, c): _ent(["switch", "input_boolean", "select", "input_select"]),
            _opt(CONF_ENABLE_ON, c): TEXT,
            _opt(CONF_ENABLE_OFF, c): TEXT,
            _opt(CONF_CHARGER_POWER, c): POWER,
            _opt(CONF_CHARGER_ENERGY, c): _ent(["sensor"], device_class="energy"),
            _opt(CONF_CONNECTED_ENTITY, c): _ent(["sensor", "binary_sensor"]),
            _opt(CONF_CONNECTED_STATES, c): _text_list(),
            _req(CONF_CHARGER_PHASES, c): _choice(["1", "3"], "phases"),
            _req(CONF_CHARGER_PHASE, c): _choice(["1", "2", "3"], "charger_phase"),
            _req(CONF_MIN_A, c): _num(1, 32, 1, "A"),
            _req(CONF_MAX_A, c): _num(1, 80, 1, "A"),
            _req(CONF_SAFETY_BAND_A, c): _num(0, 16, 0.5, "A"),
            _req(CONF_UPSCALE_DELAY_S, c): _num(0, 3600, 5, "s"),
            _req(CONF_MAX_UP_STEP_A, c): _num(1, 32, 1, "A"),
            _req(CONF_RESPONSE_S, c): _num(0, 120, 1, "s"),
            _req(CONF_MEASURE_DELAY_S, c): _num(0, 30, 0.1, "s"),
            _req(CONF_START_DELAY_S, c): _num(0, 1800, 5, "s"),
            _req(CONF_STOP_DELAY_S, c): _num(0, 3600, 5, "s"),
            _req(CONF_CURRENT_WRITE_INTERVAL_S, c): _num(0, 300, 1, "s"),
            vol.Required(CONF_EV_CAPACITY_KWH, default=60): _num(1, 300, 0.5, "kWh"),
            _opt(CONF_EV_SOC_ENTITY, c): _ent(SENSOR),
            _req(CONF_EV_EFFICIENCY, c): _num(0.5, 1, 0.01),
            _req(CONF_DEFAULT_TARGET_SOC, c): _num(10, 100, 1, "%"),
            _req(CONF_DEFAULT_DEPARTURE, c): TIME,
            _req(CONF_BATTERY_MAY_SUPPLY, c): BOOL,
            _req(CONF_EV_SOLAR_PRIORITY, c): BOOL,
        })

    def _validate(self, data: dict[str, Any]) -> dict[str, str]:
        errors = {}
        if float(data.get(CONF_MIN_A, 6)) > float(data.get(CONF_MAX_A, 16)):
            errors[CONF_MIN_A] = "min_above_max"
        enable = data.get(CONF_ENABLE_ENTITY) or ""
        if enable.split(".")[0] in ("select", "input_select") and not (data.get(CONF_ENABLE_ON) and data.get(CONF_ENABLE_OFF)):
            errors[CONF_ENABLE_ENTITY] = "enable_options_required"
        return errors


class ApplianceSubentryFlow(_DeviceSubentryFlow):
    presets = [PRESET_GENERIC, PRESET_MIELE]

    def _schema(self) -> vol.Schema:
        c: dict[str, Any] = {}
        return vol.Schema({
            vol.Required(CONF_NAME): TEXT,
            _req(CONF_ACTUATOR, c): _choice([ACTUATOR_BUTTON, ACTUATOR_SWITCH, ACTUATOR_SCRIPT, ACTUATOR_NONE], "actuator"),
            _opt(CONF_START_ENTITY, c): _ent(["button", "switch", "input_boolean", "script"]),
            _opt(CONF_STOP_ENTITY, c): _ent(["button", "switch", "input_boolean", "script"]),
            _req(CONF_SWITCH_OFF_AFTER, c): BOOL,
            _opt(CONF_READY_ENTITY, c): _ent(),
            _opt(CONF_READY_STATES, c): _text_list(),
            _opt(CONF_POWER_ENTITY, c): POWER,
            _req(CONF_RUNNING_THRESHOLD_W, c): _num(0, 5000, 1, "W"),
            _opt(CONF_STATE_ENTITY, c): _ent(),
            _opt(CONF_RUNNING_STATES, c): _text_list(),
            _req(CONF_DURATION_MIN, c): _num(1, 1440, 1, "min"),
            _req(CONF_ENERGY_KWH, c): _num(0.01, 100, 0.01, "kWh"),
            _req(CONF_PROFILE_SHAPE, c): _choice(["uniform", "heat_first"], "profile_shape"),
            _req(CONF_LEARN, c): BOOL,
            _req(CONF_DEFAULT_FINISH, c): TIME,
            _req(CONF_MAX_AHEAD_H, c): _num(1, 96, 1, "h"),
            _req(CONF_CONFIRM_TIMEOUT_S, c): _num(5, 600, 5, "s"),
            _req(CONF_END_DEBOUNCE_S, c): _num(0, 3600, 10, "s"),
            _req(CONF_PROTECTED, c): BOOL,
            _req(CONF_AUTO_SCHEDULE, c): BOOL,
        })

    def _validate(self, data: dict[str, Any]) -> dict[str, str]:
        if data.get(CONF_ACTUATOR) != ACTUATOR_NONE and not data.get(CONF_START_ENTITY):
            return {CONF_START_ENTITY: "start_entity_required"}
        return {}

