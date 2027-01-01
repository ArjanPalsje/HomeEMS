"""Constants and configuration keys for HomeEMS."""

from __future__ import annotations


from homeassistant.const import Platform

DOMAIN = "homeems"
NAME = "HomeEMS"
VERSION = "2.0.1"

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.DATETIME,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]

STORAGE_VERSION = 1

# ---------------------------------------------------------------- subentries
SUBENTRY_BATTERY = "battery"
SUBENTRY_CHARGER = "ev_charger"
SUBENTRY_APPLIANCE = "appliance"
SUBENTRY_VEHICLE = "vehicle"  # a car of its own (by the tag it charges with): its own state of charge
SUBENTRY_PROFILE = "profile"  # settings put over the normal ones for a while (away, vacation, ...)
SUBENTRY_SOLAR = "solar"  # the solar panels: their meter, forecast and inverter limit

# ---------------------------------------------------------------- grid
CONF_PHASES = "phases"
CONF_FUSE_A = "fuse_a"
CONF_IMPORT_LIMIT_W = "import_limit_w"  # stay below this much from the grid (a capacity tariff); unset: the fuse only
CONF_VOLTAGE = "voltage"
CONF_SAFETY_MARGIN_A = "safety_margin_a"
CONF_EXPORT_LIMIT_W = "export_limit_w"
# at prices below zero: limit the solar inverter (a number: W, kW or %; or a switch), run flexible loads extra
CONF_PV_LIMIT_ENTITY = "pv_limit_entity"
CONF_PV_LIMIT_ON = "pv_limit_on"  # whether HomeEMS limits the inverter at all
# some inverters (GoodWe) only follow the number while a separate switch is on: on with a limit of ours, off after it
CONF_PV_LIMIT_SWITCH = "pv_limit_switch_entity"
CONF_PV_PEAK_W = "pv_peak_w"
CONF_NEGATIVE_LOADS = "negative_price_loads"
# on a full connection the home battery waits with grid charging when a car would miss its charging goal otherwise
CONF_CAR_GOAL_FIRST = "car_goal_first"
CONF_BATTERY_FIRST = "battery_first"  # on a full connection the battery charges first, the cars get the rest
# who gets the solar surplus first: keys in order ("battery", or a charger's or device's subentry id); empty: the
# default (cars with solar priority, the home battery, the other cars, then devices on surplus)
CONF_SURPLUS_ORDER = "surplus_order"
# on a full connection: who gets the room of the connection first, the home battery or each car (keys as in the
# surplus order); unset: as the order of the solar surplus
CONF_GRID_ORDER = "grid_order"
SURPLUS_BATTERY = "battery"
CONF_GRID_POWER = "grid_power_entity"
CONF_GRID_POWER_INVERT = "grid_power_invert"
CONF_GRID_DELAY_S = "grid_delay_s"
CONF_GRID_MAX_AGE_S = "grid_max_age_s"
CONF_GRID_FAST_POWER = "grid_fast_power_entity"
CONF_GRID_FAST_DELAY_S = "grid_fast_delay_s"
# the fast meter's own sign (a clamp or plug meter may count the other way than the calibrated one); not set: the
# calibrated meter's setting, as before this option existed
CONF_GRID_FAST_INVERT = "grid_fast_invert"
# a fast meter on the solar panels, combined with the solar power the same way
CONF_SOLAR_DELAY_S = "solar_delay_s"
CONF_SOLAR_FAST_POWER = "solar_fast_power_entity"
CONF_SOLAR_FAST_DELAY_S = "solar_fast_delay_s"
CONF_PHASE_CURRENTS = "phase_current_entities"
CONF_PHASE_CURRENTS_FAST = "phase_current_fast_entities"
# a climate entity turned on by HomeEMS: the mode it is put in ("auto": heat for heating and hot water, cool for
# cooling; a switched load: the one heating or cooling mode it has, else the device's own last mode via turn_on)
CONF_HVAC_ON_MODE = "hvac_on_mode"
HVAC_ON_AUTO = "auto"
HVAC_ON_MODES = [HVAC_ON_AUTO, "heat", "cool", "dry", "fan_only", "heat_cool"]
# without phase meters on a multi-phase connection: how the house use is put on the phases. "worst_case" (the
# default): the unknown part of it may all be on one phase; "even": spread evenly (only when the loads are known to
# be balanced). Devices with a known phase (chargers, the battery) are on their own phases either way.
CONF_PHASE_ESTIMATE = "phase_estimate"
PHASE_WORST = "worst_case"
PHASE_EVEN = "even"
PHASE_ESTIMATES = [PHASE_WORST, PHASE_EVEN]
CONF_VOLTAGE_ENTITY = "voltage_entity"

# ---------------------------------------------------------------- tariff
CONF_TARIFF_TYPE = "tariff_type"
TARIFF_CURRENT = "current"  # sensor with only the current price
TARIFF_BLOCKS = "blocks"  # price blocks for today (+ tomorrow): 24 / 96 values or timestamped
TARIFF_FIXED = "fixed"  # one price
TARIFF_DAY_NIGHT = "day_night"  # normal and low rate
TARIFF_PERIODS = "periods"  # a price per part of the day, the week and the year (peak / shoulder / off-peak, seasons)
CONF_PRICE_PERIODS = "price_periods"  # its rows; outside them the normal price
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
TARIFF_DYNAMIC = "dynamic"  # legacy name of TARIFF_BLOCKS
TARIFF_SERVICE = "integration"  # an integration that gives its prices through an action (adapters.price_source)
TARIFF_TYPES = [TARIFF_SERVICE, TARIFF_BLOCKS, TARIFF_CURRENT, TARIFF_FIXED, TARIFF_DAY_NIGHT, TARIFF_PERIODS]
CONF_PRICE_SOURCE = "price_source"  # "<domain>:<config entry id>"
CONF_PRICE_AREA = "price_area"
CONF_PRICE_INTERVAL = "price_interval"
PRICE_HOUR = "hour"
PRICE_QUARTER = "quarter"
CONF_PRICE_ENTITY = "price_entity"
CONF_PRICE_TOMORROW_ENTITY = "price_tomorrow_entity"
CONF_PRICE_TOMORROW_ATTRIBUTE = "price_tomorrow_attribute"
CONF_PRICE_FORECAST = "price_forecast"
PRICE_FORECAST_HISTORY = "history"
PRICE_FORECAST_FLAT = "flat"
CONF_PRICE_HISTORY_DAYS = "price_history_days"
CONF_PRICE_PREDICT_H = "price_predict_h"  # predict the price this far ahead (0: off); the cars plan with it
CONF_PRICE_ENTITIES = "price_entities"  # legacy: list of forecast sensors
CONF_PRICE_ATTRIBUTE = "price_attribute"
CONF_PRICE_VALUE_KEY = "price_value_key"
CONF_PRICE_SCALE = "price_scale"
CONF_PRICE_ALL_IN = "price_all_in"
CONF_MARKUP_PCT = "markup_pct"
CONF_MARKUP_FIXED = "markup_fixed"
CONF_ENERGY_TAX = "energy_tax"
CONF_VAT_PCT = "vat_pct"
CONF_EXPORT_MODE = "export_mode"
EXPORT_ENTITY = "entity"
EXPORT_MARKET = "market"
EXPORT_FIXED = "fixed"
EXPORT_IMPORT = "import"
EXPORT_IMPORT_MINUS = "import_minus"
EXPORT_SERVICE = "integration"  # the price integration knows the price for delivery too
CONF_EXPORT_BELOW = "export_below_import"
CONF_EXPORT_ENTITIES = "export_entities"
CONF_EXPORT_VALUE_KEY = "export_value_key"
CONF_MARKET_VALUE_KEY = "market_value_key"
CONF_EXPORT_FIXED = "export_fixed_price"
CONF_EXPORT_ADJUST = "export_adjust"
CONF_EXPORT_INCLUDE_VAT = "export_include_vat"
CONF_EXPORT_FLOOR_ZERO = "export_floor_zero"
CONF_FIXED_NORMAL = "fixed_normal_price"
CONF_FIXED_DUAL = "fixed_dual"
CONF_FIXED_LOW = "fixed_low_price"
CONF_LOW_START = "low_start"
CONF_LOW_END = "low_end"
CONF_WEEKEND_LOW = "weekend_low"
CONF_NET_METERING = "net_metering"
CONF_NET_METERING_END = "net_metering_end"
CONF_EXPORT_COST = "export_cost"  # per kWh delivered (a supplier's fee), also while net metering applies

# ---------------------------------------------------------------- forecast
CONF_HOUSE_SOURCE = "house_source"
HOUSE_SENSOR = "sensor"
HOUSE_DERIVED = "derived"
CONF_HOUSE_ENTITY = "house_entity"
CONF_HOUSE_EXCLUDE_PLANNED = "house_exclude_planned"
CONF_HISTORY_DAYS = "history_days"
CONF_WEEKDAY_WEIGHT = "weekday_weight"
CONF_RECENT_WEIGHT = "recent_weight"
CONF_EXTRA_PCT = "extra_pct"
CONF_FALLBACK_W = "fallback_w"
CONF_SOLAR_POWER = "solar_power_entity"
CONF_SOLAR_ENTRIES = "solar_forecast_entries"
CONF_SOLAR_ENTITIES = "solar_forecast_entities"
CONF_SOLAR_COMBINE = "solar_combine"
# forecasts straight from weather models (Open-Meteo), each a source of its own; empty: off (nothing is sent)
CONF_SOLAR_MODELS = "solar_models"
CONF_SOLAR_KWP = "solar_kwp"  # peak power of the panels (kWp); unset: pv_peak_w
CONF_SOLAR_TILT = "solar_tilt"  # 0 flat, 90 upright
CONF_SOLAR_AZIMUTH = "solar_azimuth"  # compass: 90 east, 180 south, 270 west
CONF_SOLAR_PLANES = "solar_planes"  # more roof planes: [{"kwp", "tilt", "azimuth"}]
SOLAR_MODELS = {
    "ecmwf_ifs025": "ECMWF", "meteofrance_seamless": "Météo-France", "icon_seamless": "DWD ICON",
    "ukmo_seamless": "UK Met Office", "knmi_seamless": "KNMI", "dmi_seamless": "DMI", "gfs_seamless": "NOAA GFS",
}
CONF_SOLAR_SCALE = "solar_scale"
CONF_SOLAR_LEARN = "solar_learn"  # correct the forecast by what the panels produced
# what own solar power is worth to the plan: self-consumption (free: keep it at home) or cheap (the export price it
# would earn: send it to the grid when that pays more than using it later)
CONF_SOLAR_VALUE = "solar_value"
SOLAR_SELF = "self_consumption"
SOLAR_CHEAP = "cheap"
SOLAR_VALUES = [SOLAR_SELF, SOLAR_CHEAP]
CONF_WEATHER_ENTITY = "weather_entity"

# ---------------------------------------------------------------- smart planning, each off until chosen
CONF_RESERVE_MODE = "reserve_mode"  # how much more than expected the battery keeps for: fixed, learned, learned per part of the day
CONF_WEATHER_LEARN = "weather_learn"  # learn how the use follows the outdoor temperature, and where that comes from
WEATHER_OFF = "off"
WEATHER_ENTITIES = "entities"
WEATHER_OPEN_METEO = "open_meteo"
WEATHER_MODES = [WEATHER_OFF, WEATHER_ENTITIES, WEATHER_OPEN_METEO]
CONF_OUTDOOR_TEMP = "outdoor_temperature_entity"
CONF_PEAK_GUARD = "peak_guard"  # keep the month's highest quarter hour low
CONF_PEAK_FLOOR_W = "peak_floor_w"  # what is charged anyway
CONF_PEAK_PRICE = "peak_price"  # per kW per month, for the notice
CONF_CO2_MODE = "co2_mode"
CONF_CO2_ENTITY = "co2_entity"
CONF_CO2_PRICE = "co2_price"  # per kg, for the mix of price and CO₂
CONF_LEARN_THERMAL = "learn_thermal"  # per room or boiler: learn how it warms up and cools down
CONF_EV_HARD_LIMIT = "ev_hard_limit"  # never charge above this state of charge (%; 100: no limit)
CONF_EV_HARD_LIMIT_TRIP = "ev_hard_limit_trip"  # except for a trip that needs more

# ---------------------------------------------------------------- messages and looking back
CONF_NOTIFY_PEOPLE = "notify_people"
CONF_NOTIFY_BUTTONS = "notify_buttons"
ACTIONS = ("now", "later", "skip")  # the buttons under a message about a charger
CONF_WEEK_REPORT = "week_report"
CONF_WEEK_REPORT_DAY = "week_report_day"
CONF_WEEK_REPORT_TIME = "week_report_time"
CONF_ANOMALY_NOTICE = "anomaly_notice"
CONF_ANOMALY_SENSITIVITY = "anomaly_sensitivity"
SENSITIVITIES = ["low", "normal", "high"]
CONF_DECISION_LOG = "decision_log"
CONF_TECH_LOG = "tech_log"  # everything technical in a file per day
CONF_TECH_LOG_DAYS = "tech_log_days"  # how many days of it are kept
CONF_LOOKBACK = "lookback"
CONF_HOUSE_STYLE = "house_style"
CONF_SOLAR_PATHS = "solar_paths"  # in the picture: lines that carry the sun's power have the colour of the sun
CONF_VOICE = "voice"  # questions and commands through the voice assistant
CONF_BATTERY_PATHS = "battery_paths"  # and lines that carry the battery's power that of the battery
CONF_SOLAR_COLOR = "solar_color"  # [red, green, blue]
CONF_BATTERY_COLOR = "battery_color"
# roller shutters on the windows of the house picture: (window key, option); the picture follows their position
COVER_WINDOWS = ("down", "up1", "up2", "up3")
CONF_COVERS = tuple(f"cover_{w}" for w in COVER_WINDOWS)
HOUSE_DETACHED = "detached"
HOUSE_SEMI = "semi_detached"
HOUSE_TERRACED = "terraced"
HOUSE_SEMI_FRONT = "semi_detached_front"
HOUSE_STYLES = [HOUSE_DETACHED, HOUSE_SEMI, HOUSE_SEMI_FRONT, HOUSE_TERRACED, "modern", "barn", "brick", "apartment",
                "small", "semi_brick", "semi_modern", "terraced_brick", "terraced_modern"]

# ---------------------------------------------------------------- control
CONF_CONTROL_INTERVAL_S = "control_interval_s"
CONF_PLAN_INTERVAL_S = "plan_interval_s"
CONF_PI_KP = "pi_kp"
CONF_PI_KI = "pi_ki"
CONF_PI_MAX_STEP = "pi_max_step_w_per_s"
CONF_PI_TARGET = "pi_target_w"
CONF_PI_DEADBAND = "pi_deadband_w"
CONF_SETTLE_S = "settle_s"
# which meter the overview shows, per value (the control always uses both together); the house is a sum: its own choice
CONF_DISPLAY_GRID = "display_grid"
CONF_DISPLAY_SOLAR = "display_solar"
CONF_DISPLAY_BATTERY = "display_battery"
CONF_DEBUG_TAB = "debug_tab"  # the debug tab in the HomeEMS panel
# where the measured house use (the history, the learning, the overview) comes from: the fast meters as far as they
# go, the combination the control uses, or only the calibrated (slow) meters; the control itself always combines
CONF_HOUSE_METERS = "house_meters"
CONF_AUTO_DELAYS = "auto_delays"  # learn how far each slow meter lags its fast meter, and use that
METER_AUTO = "auto"
CONF_DISPLAY_HOUSE = "display_house"  # no longer used: the house is the sum of the values shown
METER_COMBINED = "combined"
METER_ACCURATE = "accurate"
METER_FAST = "fast"
DISPLAY_METERS = [METER_COMBINED, METER_ACCURATE, METER_FAST]
HOUSE_METERS = [METER_AUTO, METER_FAST, METER_COMBINED, METER_ACCURATE]


def with_old_choices(conf: dict) -> dict:
    """The settings with what an older version stored under another name: the meter choice for the house was
    ``display_house`` before ``house_meters`` existed (kept when no newer choice was made)."""
    if not conf.get(CONF_HOUSE_METERS) and conf.get(CONF_DISPLAY_HOUSE) in HOUSE_METERS:
        conf = {**conf, CONF_HOUSE_METERS: conf[CONF_DISPLAY_HOUSE]}
    return conf
CONF_PI_FAST_STEP = "pi_fast_step_w"  # with a fast grid meter: answer a jump this large at once (0: off)
CONF_ECONOMIC_GATE = "economic_gate"
CONF_TERMINAL_FACTOR = "terminal_factor"
CONF_SLOT_MINUTES = "slot_minutes"
CONF_HORIZON_H = "horizon_h"

# ---------------------------------------------------------------- battery subentry
CONF_NAME = "name"
CONF_PRESET = "preset"
PRESET_GENERIC = "generic"
PRESET_ANKER = "anker_solix_official"
PRESET_GOE = "goecharger_api2"
PRESET_MIELE = "miele_lan"
# home batteries (the value is the integration's domain)
PRESET_MARSTEK = "marstek_modbus"
PRESET_SESSY = "sessy"
PRESET_ZENDURE = "zendure_ha"
PRESET_SOLAREDGE = "solaredge_modbus_multi"
PRESET_SOLAREDGE_CORE = "solaredge_modbus"  # the one that is part of Home Assistant
# EV chargers
PRESET_WALLBOX = "wallbox"
PRESET_ZAPTEC = "zaptec"
PRESET_PEBLAR = "peblar"
PRESET_OCPP = "ocpp"
PRESET_V2C = "v2c"
PRESET_LEKTRICO = "lektrico"
PRESET_NRGKICK = "nrgkick"
PRESET_OPENEVSE = "openevse"
# cars
PRESET_TESLA_FLEET = "tesla_fleet"
PRESET_TESLEMETRY = "teslemetry"
PRESET_TESSIE = "tessie"
PRESET_RENAULT = "renault"
PRESET_VOLVO = "volvo"
# appliances of integrations that are part of Home Assistant
PRESET_MIELE_CORE = "miele"
PRESET_HOME_CONNECT = "home_connect"
PRESET_SMARTTHINGS = "smartthings"
PRESET_LG = "lg_thinq"
# solar inverters (the preset is the integration's domain)
PRESET_GOODWE = "goodwe"
PRESET_ENPHASE = "enphase_envoy"
PRESET_SOLAREDGE_CLOUD = "solaredge"
PRESET_SMA = "sma"
PRESET_FRONIUS = "fronius"
PRESET_APSYSTEMS = "apsystems"
PRESET_HUAWEI = "huawei_solar"
PRESET_GROWATT = "growatt_server"
PRESET_KOSTAL = "kostal_plenticore"
PRESET_SOLARLOG = "solarlog"
PRESET_ZEVERSOLAR = "zeversolar"
PRESET_IMEON = "imeon_inverter"
SOLAR_PRESETS = [PRESET_GOODWE, PRESET_ENPHASE, PRESET_SOLAREDGE_CLOUD, PRESET_SOLAREDGE, PRESET_SMA, PRESET_FRONIUS,
                 PRESET_APSYSTEMS, PRESET_HUAWEI, PRESET_GROWATT, PRESET_SOLAREDGE_CORE, PRESET_KOSTAL, PRESET_SOLARLOG,
                 PRESET_ZEVERSOLAR, PRESET_IMEON]
CONF_DEVICE = "device_id"
CONF_SOC_ENTITY = "soc_entity"
CONF_CAPACITY_KWH = "capacity_kwh"
CONF_CAPACITY_ENTITY = "capacity_entity"
CONF_MIN_SOC = "min_soc"
CONF_MIN_SOC_ENTITY = "min_soc_entity"
CONF_MAX_SOC = "max_soc"
CONF_MAX_SOC_ENTITY = "max_soc_entity"
CONF_BATTERY_POWER = "battery_power_entity"
# a smart plug in front of the battery: its AC power (W, either sign) and energy meter (kWh), a second measurement
CONF_AC_POWER = "ac_power_entity"
CONF_AC_ENERGY = "ac_energy_entity"
# the battery's own energy counters (kWh, rising): energy charged and energy discharged
CONF_BAT_CHARGE_ENERGY = "charge_energy_entity"
CONF_BAT_DISCHARGE_ENERGY = "discharge_energy_entity"
CONF_BATTERY_POWER_INVERT = "battery_power_invert"
# a fast meter on the battery (e.g. a plug meter): combined with the battery power, like the grid's fast meter
CONF_BATTERY_DELAY_S = "battery_delay_s"
CONF_BATTERY_FAST_POWER = "battery_fast_power_entity"
CONF_BATTERY_FAST_INVERT = "battery_fast_invert"
CONF_BATTERY_FAST_DELAY_S = "battery_fast_delay_s"
CONF_CHARGE_POWER = "charge_power_entity"
CONF_DISCHARGE_POWER = "discharge_power_entity"
CONF_CONTROL_TYPE = "control_type"
CONTROL_SIGNED = "signed_number"
CONTROL_DIRECTION = "number_direction"
CONF_SETPOINT_ENTITY = "setpoint_entity"
CONF_SETPOINT_INVERT = "setpoint_invert"
CONF_DIRECTION_ENTITY = "direction_entity"
CONF_DIRECTION_CHARGE = "direction_charge_option"
CONF_DIRECTION_DISCHARGE = "direction_discharge_option"
CONF_MAX_CHARGE_W = "max_charge_w"
CONF_MAX_DISCHARGE_W = "max_discharge_w"
CONF_ROUNDTRIP_EFF = "roundtrip_efficiency"
# which efficiency the plan uses: the published curve, or what the round-trip test measured
EFF_MODE_INTERNET = "internet"
EFF_MODE_ROUNDTRIP = "roundtrip"
EFF_MODE_MANUAL = "manual"  # the user's own table: round trip per power
EFF_MODES = [EFF_MODE_INTERNET, EFF_MODE_ROUNDTRIP, EFF_MODE_MANUAL]
TABLE_MAX_ROWS = 20


def check_roundtrip_table(points) -> list[tuple[float, float]]:
    """The user's own round trip per power, as [(power W, percentage), ...]: sorted (W, share) pairs.
    ValueError when a power is not above 0, a percentage not between 30 and 100, or a power appears twice."""
    out: dict[float, float] = {}
    for row in points or []:
        w, pct = float(row[0]), float(row[1])
        if not (0 < w <= 100000) or not (30 <= pct <= 100) or w in out or len(out) >= TABLE_MAX_ROWS:
            raise ValueError(row)
        out[w] = pct / 100
    return sorted(out.items())
# until 1.0: charging and discharging set apart; now only the round trip (their product) is used
LEGACY_CHARGE_EFF = "charge_efficiency"
LEGACY_DISCHARGE_EFF_LOW = "discharge_efficiency_low"
LEGACY_DISCHARGE_EFF_HIGH = "discharge_efficiency_high"
CONF_WRITE_MIN_DELTA_W = "write_min_delta_w"
CONF_WRITE_MIN_INTERVAL_S = "write_min_interval_s"
CONF_RESPONSE_S = "response_s"
CONF_MEASURE_DELAY_S = "measure_delay_s"
CONF_WEAR_COST = "wear_cost"
CONF_BATTERY_PRICE = "battery_price"  # what the battery cost: with its cycles, the wear per kWh
CONF_BATTERY_CYCLES = "battery_cycles"
CONF_ALLOW_GRID_CHARGE = "allow_grid_charge"
CONF_KEEP_SUN_ROOM = "keep_sun_room"  # the plan reckons with more (or less) sun than forecast when it charges from the grid
CONF_SUN_ROOM_LEVEL = "sun_room_level"  # how much room: normal, more, much_more
CONF_ALLOW_EXPORT = "allow_export"
CONF_TRADE_MIN_MARGIN = "trade_min_margin"
CONF_TRADE_RESERVE_SOC = "trade_reserve_soc"
CONF_TRADE_MAX_EXPORT_W = "trade_max_export_w"
CONF_MODE_ENTITY = "mode_entity"
CONF_DISCHARGE_SETPOINT_ENTITY = "discharge_setpoint_entity"
CONF_MODE_OPTION = "mode_option"
# an option of the mode entity that physically stops the battery: used where 0 W cannot be written
CONF_STOP_OPTION = "stop_option"
CONF_MODE_RESTORE_S = "mode_restore_s"
CONF_STALL_OPTION = "stall_kick_option"
CONF_STALL_S = "stall_s"

# ---------------------------------------------------------------- charger subentry
CONF_CURRENT_ENTITY = "current_entity"
CONF_ENABLE_ENTITY = "enable_entity"
CONF_ENABLE_ON = "enable_on_option"
CONF_ENABLE_OFF = "enable_off_option"
CONF_ENABLE_INVERT = "enable_invert"  # a switch that pauses: on means no charging
CONF_CHARGER_POWER = "charger_power_entity"
CONF_CHARGER_ENERGY = "charger_energy_entity"
# the charger's power is taken off the house consumption (live house power and the consumption forecast)
CONF_CHARGER_HOUSE_EXCLUDE = "charger_house_exclude"
CONF_CONNECTED_ENTITY = "connected_entity"
CONF_CONNECTED_STATES = "connected_states"
CONF_CHARGER_PHASES = "charger_phases"
CONF_CHARGER_PHASE = "charger_phase"
# grid connection guard: the battery discharges to keep the current on its phase below a limit
CONF_GRID_GUARD = "grid_guard"
CONF_GRID_GUARD_A = "grid_guard_a"  # empty: the main fuse + GRID_GUARD_OVER_A
CONF_GUARD_REFILL = "guard_refill"  # nearly empty after a peak: charge between the peaks, for the next one
CONF_GUARD_REFILL_LOW = "guard_refill_low"  # % left above the lowest state of charge: below it that starts
CONF_GUARD_REFILL_TO = "guard_refill_to"  # ... and up to here
CONF_BATTERY_PHASE = "battery_phase"  # the phase the battery is on (with more than one phase coming in)
# Battery Care Mode: keep the state of charge between two values when that costs nothing
CONF_CARE_MODE = "care_mode"
CONF_CARE_MIN_SOC = "care_min_soc"
CONF_CARE_MAX_SOC = "care_max_soc"
GRID_GUARD_OVER_A = 2.0
CONF_MIN_A = "min_current_a"
CONF_MAX_A = "max_current_a"
CONF_UPSCALE_DELAY_S = "upscale_delay_s"
CONF_SAFETY_BAND_A = "safety_band_a"
CONF_MAX_UP_STEP_A = "max_up_step_a"
CONF_START_DELAY_S = "start_delay_s"
CONF_STOP_DELAY_S = "stop_delay_s"
CONF_CURRENT_WRITE_INTERVAL_S = "current_write_interval_s"
CONF_STOP_CURRENT_A = "stop_current_a"  # no more than this while Home Assistant is down (0: the current it has)
CONF_EV_CAPACITY_KWH = "ev_capacity_kwh"
CONF_EV_SOC_ENTITY = "ev_soc_entity"
CONF_EV_CAPACITY_ENTITY = "ev_capacity_entity"  # the car's own battery capacity (kWh), e.g. from its integration
CONF_EV_RANGE_ENTITY = "ev_range_entity"  # the range the car reports (km)
CONF_EV_EFFICIENCY = "ev_charge_efficiency"
CONF_VEHICLE_CHARGER = "vehicle_charger"  # a car: the charger it charges at
CONF_VEHICLE_TAG_ENTITY = "vehicle_tag_entity"  # a car: the entity that tells which tag (card) started the charging
CONF_VEHICLE_TAG = "vehicle_tag"  # a car: the state of that entity when this car charges
# the car tells by itself that it is plugged in (its integration): recognises it without a tag
CONF_VEHICLE_PLUG_ENTITY = "vehicle_plug_entity"
CONF_VEHICLE_OWN_SETTINGS = "vehicle_own_settings"  # this car keeps its own mode, target, departure, ...
CONF_VEHICLE_V2X = "vehicle_v2x"  # this car may give power back (only at a charger set up for it)
CONF_VEHICLE_V2X_MIN_SOC = "vehicle_v2x_min_soc"  # empty: the charger's
# the car as a battery (V2H / V2G): the charger can discharge it
CONF_V2X_MODE = "v2x_mode"
# a pause by a current of 0 A, the on/off entity only to start (OCPP: switching off ends the session, and many cars do
# not start again after that without being plugged in anew)
CONF_PAUSE_BY_CURRENT = "pause_by_current"
# switching between one and all phases while charging: a select, a switch (on: all phases) or a number
CONF_PHASE_ENTITY = "phase_switch_entity"
CONF_PHASE_ONE = "phase_option_one"  # its option or value for one phase
CONF_PHASE_MANY = "phase_option_many"  # ... and for all phases
CONF_PHASE_INTERVAL_MIN = "phase_interval_min"  # at least this long between two switches while charging
V2X_OFF = "off"
V2X_HOME = "home"  # it covers the house only
V2X_GRID = "grid"  # and may sell to the grid
V2X_MODES = [V2X_OFF, V2X_HOME, V2X_GRID]
CONF_V2X_SETPOINT = "v2x_setpoint_entity"  # the discharge power (W, kW) or current (A)
CONF_V2X_INVERT = "v2x_setpoint_invert"  # a negative value discharges
CONF_V2X_POWER = "v2x_power_entity"  # what the car gives, when the charger's own power sensor does not go below zero
CONF_V2X_OPTION_ENTITY = "v2x_option_entity"  # a select that chooses charging or discharging
CONF_V2X_OPTION_DISCHARGE = "v2x_option_discharge"
CONF_V2X_OPTION_CHARGE = "v2x_option_charge"
CONF_V2X_MAX_W = "v2x_max_w"
CONF_V2X_MIN_SOC = "v2x_min_soc"
CONF_V2X_MARGIN = "v2x_margin"  # what a kWh from the car must earn at least
CONF_V2X_WEAR = "v2x_wear_cost"
CONF_V2X_EFFICIENCY = "v2x_efficiency"  # of discharging
# a profile: every value is optional, an empty one leaves the setting as it is
CONF_PROFILE_KIND = "profile_kind"
PROFILE_KINDS = ["home", "away", "vacation", "saving", "outage", "custom"]
CONF_PROFILE_BATTERY_MODE = "profile_battery_mode"
CONF_PROFILE_RESERVE_SOC = "profile_reserve_soc"
CONF_PROFILE_TRADING = "profile_trading"
CONF_PROFILE_SOLAR_VALUE = "profile_solar_value"
CONF_PROFILE_EV_MODE = "profile_ev_mode"
CONF_PROFILE_EV_TARGET = "profile_ev_target_soc"
CONF_PROFILE_NO_V2X = "profile_no_v2x"
CONF_PROFILE_SETBACK = "profile_setback"  # degrees less heating, less cooling
CONF_PROFILE_PAUSE = "profile_pause"  # devices HomeEMS leaves off meanwhile (subentry ids)
CONF_PROFILE_TRIGGER = "profile_trigger"
CONF_PROFILE_TRIGGER_STATES = "profile_trigger_states"
PROFILE_NORMAL = "normal"
PROFILE_PRESETS: dict[str, dict[str, object]] = {
    "home": {},
    "away": {CONF_PROFILE_SETBACK: 3.0},
    "vacation": {CONF_PROFILE_SETBACK: 5.0},
    "saving": {CONF_PROFILE_BATTERY_MODE: "auto", CONF_PROFILE_TRADING: "on", CONF_PROFILE_SOLAR_VALUE: "cheap",
               CONF_PROFILE_EV_MODE: "smart"},
    # the battery filled from the grid and kept full, and nothing sold
    "outage": {CONF_PROFILE_BATTERY_MODE: "charge", CONF_PROFILE_RESERVE_SOC: 90.0, CONF_PROFILE_TRADING: "off",
               CONF_PROFILE_NO_V2X: True},
    "custom": {},
}
CONF_DEFAULT_TARGET_SOC = "default_target_soc"
CONF_DEFAULT_DEPARTURE = "default_departure"
CONF_BATTERY_MAY_SUPPLY = "battery_may_supply"
# on the battery: it may help charge the car (else it covers the house only); overrides the old per-charger setting
CONF_BATTERY_CHARGES_CAR = "battery_charges_car"
CONF_EV_SOLAR_PRIORITY = "ev_solar_priority"
# a price below zero: charge the car on beyond its target (import price below zero: from the grid; export price below
# zero: what would be delivered)
CONF_EV_NEGATIVE_CHARGE = "ev_negative_charge"
CONF_EV_SUN_PAST_GOAL = "ev_sun_past_goal"  # solar surplus goes to the car in every mode, also past its target
# how the car follows the solar surplus: standard (the start and stop delay), pure (sun only: too little is a stop at once)
# or hybrid (a dip is filled up from the grid at the least current: the more it is short, the shorter)
CONF_EV_SUN_MODE = "ev_sun_mode"
CONF_EV_SUN_BACK_S = "ev_sun_back_s"  # pure and hybrid: enough sun without a break this long before it starts (again)
# hybrid: the curve of how long a shortfall may last (W, s), four points
CONF_EV_SUN_CURVE = tuple((f"ev_sun_short_w_{i}", f"ev_sun_short_s_{i}") for i in range(1, 5))
EV_SUN_CURVE = ((50.0, 600.0), (100.0, 200.0), (300.0, 60.0), (800.0, 20.0))
CONF_EV_SUN_SLACK_W = "ev_sun_slack_w"  # pure and hybrid: this little short of what is needed counts as enough
# a reminder to plug the car in: at this time, when it is not plugged in and the next departure needs a charge
CONF_EV_PLUG_REMINDER = "ev_plug_reminder"
CONF_EV_PLUG_REMINDER_TIME = "ev_plug_reminder_time"
# the home battery is full and much solar power goes to the grid while the car is not plugged in: tell the same people,
# when at least this much is delivered (W) and this much more is expected today that the car could take (kWh)
CONF_EV_SURPLUS_NOTIFY = "ev_surplus_notify"
CONF_EV_SURPLUS_NOTIFY_W = "ev_surplus_notify_w"
CONF_EV_SURPLUS_NOTIFY_KWH = "ev_surplus_notify_kwh"
CONF_EV_PLUG_REMINDER_PEOPLE = "ev_plug_reminder_people"  # persons whose phones get it (none: only in HomeEMS)
# departures from a calendar: an event (with the word, when set) is a departure this many minutes before its start
CONF_EV_CALENDAR = "ev_calendar"
CONF_EV_CALENDAR_FILTER = "ev_calendar_filter"
# an iCalendar feed (https:// or webcal://, e.g. the secret address of a Google, Outlook or iCloud calendar): read by
# HomeEMS itself, next to or instead of a calendar of Home Assistant. Kept from the dashboard (only whether it is set
# and its host are shown there: such a link gives access to the calendar)
CONF_EV_CALENDAR_URL = "ev_calendar_url"
CONF_EV_CALENDAR_LEAD_MIN = "ev_calendar_lead_min"
# the event's location: the distance (a zone, coordinates, or an address looked up) sets how much charge the trip needs
CONF_EV_CALENDAR_DISTANCE = "ev_calendar_distance"
# the distance of all the events of that day as one trip: home, each event in turn, home again
CONF_EV_CALENDAR_ROUTE = "ev_calendar_route"
CONF_EV_CALENDAR_GEOCODE = "ev_calendar_geocode"  # look an address up at OpenStreetMap (sends the location there)
# when the user gave that consent on the dashboard (ISO time); switching the lookup on there needs it, off removes it
CONF_EV_CALENDAR_GEOCODE_CONSENT = "ev_calendar_geocode_consent"
CONF_EV_TRIP_RESERVE_KM = "ev_trip_reserve_km"  # left in the battery on return
CONF_EV_CONSUMPTION = "ev_consumption"  # kWh per 100 km, while the car's range has taught nothing
# the charger's settings that can also be changed on the charger tab of the dashboard (reminders and trips)
TRIP_KEYS = (CONF_EV_SURPLUS_NOTIFY, CONF_EV_SURPLUS_NOTIFY_W, CONF_EV_SURPLUS_NOTIFY_KWH,
             CONF_EV_NEGATIVE_CHARGE, CONF_EV_SUN_PAST_GOAL, CONF_EV_SUN_MODE, CONF_EV_SUN_BACK_S, CONF_EV_SUN_SLACK_W, *(k for pair in CONF_EV_SUN_CURVE for k in pair),
             CONF_EV_PLUG_REMINDER, CONF_EV_PLUG_REMINDER_TIME, CONF_EV_PLUG_REMINDER_PEOPLE,
             CONF_EV_CALENDAR, CONF_EV_CALENDAR_URL, CONF_EV_CALENDAR_FILTER, CONF_EV_CALENDAR_LEAD_MIN,
             CONF_EV_CALENDAR_DISTANCE, CONF_EV_CALENDAR_ROUTE, CONF_EV_CALENDAR_GEOCODE, CONF_EV_TRIP_RESERVE_KM,
             CONF_EV_CONSUMPTION)

# ---------------------------------------------------------------- appliance subentry
CONF_ACTUATOR = "actuator"
ACTUATOR_BUTTON = "button"
ACTUATOR_SWITCH = "switch"
ACTUATOR_SCRIPT = "script"
ACTUATOR_SELECT = "select"  # a list whose choice starts it (the program, or "start")
CONF_START_OPTION = "start_option"
ACTUATOR_NONE = "none"
CONF_START_ENTITY = "start_entity"
CONF_STOP_ENTITY = "stop_entity"
CONF_SWITCH_OFF_AFTER = "switch_off_after_run"
CONF_READY_ENTITY = "ready_entity"
CONF_READY_STATES = "ready_states"
CONF_POWER_ENTITY = "power_entity"
CONF_RUNNING_THRESHOLD_W = "running_threshold_w"
CONF_STATE_ENTITY = "state_entity"
CONF_RUNNING_STATES = "running_states"
CONF_DURATION_MIN = "duration_min"
CONF_ENERGY_KWH = "energy_kwh"
CONF_PROFILE_SHAPE = "profile_shape"
CONF_LEARN = "learn_profile"
CONF_DEFAULT_FINISH = "default_finish_time"
CONF_MAX_AHEAD_H = "max_ahead_h"
CONF_CONFIRM_TIMEOUT_S = "confirm_timeout_s"
CONF_END_DEBOUNCE_S = "end_debounce_s"
CONF_PROTECTED = "protected"
CONF_AUTO_SCHEDULE = "auto_schedule_when_ready"

# ---------------------------------------------------------------- flexible loads (appliance kinds)
CONF_KIND = "kind"
KIND_PROGRAM = "program"
KIND_HEATING = "heating"
KIND_COOLING = "cooling"
KIND_HOT_WATER = "hot_water"
KIND_SWITCHED = "switched"
KIND_MONITOR = "monitor"  # only measured, never controlled
KIND_HYBRID = "hybrid"  # a hybrid heat pump: HomeEMS chooses gas or electricity, by the price of the heat
KIND_FREEZER = "freezer"  # only a choice when adding a device: cooling, with the values of a freezer
APPLIANCE_KINDS = [KIND_PROGRAM, KIND_HEATING, KIND_COOLING, KIND_FREEZER, KIND_HOT_WATER, KIND_HYBRID, KIND_SWITCHED,
                   KIND_MONITOR]
CONF_LEARN_SEPARATE = "learn_separately"
CONF_ENERGY_ENTITY = "energy_entity"  # a measured device's energy meter (kWh)
# how a device's energy is counted (the day review, the reports, a car's session): its power from the slow (calibrated)
# meter, its power from the fast meter, or the device's own kWh counter; "auto": the counter when it has one, else power
CONF_ENERGY_SOURCE = "energy_source"
ENERGY_AUTO = "auto"
ENERGY_POWER = "power"
ENERGY_FAST = "fast"
ENERGY_COUNTER = "counter"
CONF_FLEX_CONTROL = "flex_control"
FLEX_THERMOSTAT = "thermostat"
FLEX_SWITCH = "switch"
CONF_CONTROL_ENTITY = "control_entity"
CONF_TEMP_ENTITY = "temperature_entity"
CONF_RATED_POWER_W = "rated_power_w"
CONF_COMFORT_TEMP = "comfort_temperature"
CONF_COMFORT_ENTITY = "comfort_entity"
CONF_MIN_TEMP = "min_temperature"
CONF_MAX_TEMP = "max_temperature"
CONF_BOOST_OFFSET = "boost_offset"
CONF_ECO_OFFSET = "eco_offset"
CONF_CHEAP_PCT = "cheap_share_pct"
CONF_EXPENSIVE_PCT = "expensive_share_pct"
CONF_USE_SURPLUS = "use_solar_surplus"
# HomeEMS takes the device only while there is solar surplus and then puts it back as it was; the rest of the time it
# leaves it alone (no cheap hours, no daily running time)
CONF_SUN_ONLY = "surplus_only"
CONF_SURPLUS_TEMP = "surplus_temperature"  # the setpoint while there is solar surplus (empty: comfort + boost)
# instead of a setpoint: this many degrees further than the device was set to (cooling: colder); 0: not used
CONF_SURPLUS_OFFSET = "surplus_offset"
CONF_SURPLUS_W = "surplus_threshold_w"
CONF_SURPLUS_DELAY_S = "surplus_delay_s"
# a surplus load may run when the sun gives a little too little: the full battery supplies up to this much (W)
CONF_BRIDGE_W = "battery_bridge_w"
CONF_DAILY_HOURS = "daily_hours"
CONF_READY_BY = "ready_by_time"
CONF_HYSTERESIS = "hysteresis"
CONF_MIN_ON_MIN = "min_on_min"
CONF_MIN_OFF_MIN = "min_off_min"
CONF_SETPOINT_INTERVAL_MIN = "setpoint_interval_min"
# hot water: once in so many days hot enough against legionella, at the cheapest moment
CONF_LEGIONELLA = "legionella"
CONF_LEGIONELLA_TEMP = "legionella_temperature"
CONF_LEGIONELLA_HOLD_MIN = "legionella_hold_min"
CONF_LEGIONELLA_DAYS = "legionella_days"
# a hybrid heat pump: what the heat costs from gas and from electricity
CONF_HYBRID_ELECTRIC = "hybrid_electric_option"
CONF_HYBRID_GAS = "hybrid_gas_option"
CONF_HYBRID_INVERT = "hybrid_invert"
CONF_GAS_PRICE = "gas_price"
CONF_GAS_PRICE_ENTITY = "gas_price_entity"
CONF_GAS_KWH = "gas_kwh_m3"
CONF_BOILER_EFF = "boiler_efficiency"
CONF_COP_COLD = "cop_cold"
CONF_COP_MILD = "cop_mild"
CONF_HYBRID_MARGIN = "hybrid_margin_pct"
CONF_HYBRID_MIN_TEMP = "hybrid_min_outdoor"
CONF_HYBRID_INTERVAL_MIN = "hybrid_interval_min"

LOAD_MODELS = {KIND_HEATING: "Heating", KIND_COOLING: "Cooling", KIND_HOT_WATER: "Hot water", KIND_SWITCHED: "Switched load",
               KIND_HYBRID: "Hybrid heat pump"}

# per-kind starting values (the user sees and can change them in the form)
KIND_DEFAULTS: dict[str, dict[str, object]] = {
    KIND_MONITOR: {CONF_LEARN_SEPARATE: True},
    KIND_HEATING: {CONF_FLEX_CONTROL: FLEX_THERMOSTAT, CONF_RATED_POWER_W: 2000.0, CONF_COMFORT_TEMP: 20.0,
                   CONF_MIN_TEMP: 18.0, CONF_MAX_TEMP: 22.0, CONF_BOOST_OFFSET: 1.0, CONF_ECO_OFFSET: 1.0,
                   CONF_HYSTERESIS: 0.3, CONF_MIN_ON_MIN: 10.0, CONF_MIN_OFF_MIN: 10.0},
    KIND_COOLING: {CONF_FLEX_CONTROL: FLEX_THERMOSTAT, CONF_RATED_POWER_W: 1200.0, CONF_COMFORT_TEMP: 24.0,
                   CONF_MIN_TEMP: 21.0, CONF_MAX_TEMP: 27.0, CONF_BOOST_OFFSET: 1.0, CONF_ECO_OFFSET: 2.0,
                   CONF_HYSTERESIS: 0.5, CONF_MIN_ON_MIN: 10.0, CONF_MIN_OFF_MIN: 10.0},
    KIND_HOT_WATER: {CONF_FLEX_CONTROL: FLEX_THERMOSTAT, CONF_RATED_POWER_W: 2000.0, CONF_COMFORT_TEMP: 50.0,
                     CONF_MIN_TEMP: 45.0, CONF_MAX_TEMP: 65.0, CONF_BOOST_OFFSET: 10.0, CONF_ECO_OFFSET: 5.0,
                     CONF_HYSTERESIS: 3.0, CONF_MIN_ON_MIN: 15.0, CONF_MIN_OFF_MIN: 5.0, CONF_DAILY_HOURS: 0.0,
                     CONF_LEGIONELLA: False, CONF_LEGIONELLA_TEMP: 60.0, CONF_LEGIONELLA_HOLD_MIN: 30.0,
                     CONF_LEGIONELLA_DAYS: 7.0},
    KIND_HYBRID: {CONF_RATED_POWER_W: 1500.0, CONF_HYBRID_INVERT: False, CONF_GAS_PRICE: 1.30, CONF_GAS_KWH: 9.77,
                  CONF_BOILER_EFF: 95.0, CONF_COP_COLD: 2.8, CONF_COP_MILD: 4.5, CONF_HYBRID_MARGIN: 5.0,
                  CONF_HYBRID_INTERVAL_MIN: 60.0},
    KIND_SWITCHED: {CONF_FLEX_CONTROL: FLEX_SWITCH, CONF_RATED_POWER_W: 500.0, CONF_DAILY_HOURS: 4.0,
                    CONF_MIN_ON_MIN: 30.0, CONF_MIN_OFF_MIN: 5.0},
}

# a freezer (or fridge) with a number for its set temperature: colder on the sun, and back to what it was
FREEZER_DEFAULTS: dict[str, object] = {
    CONF_RATED_POWER_W: 100.0, CONF_COMFORT_TEMP: -18.0, CONF_MIN_TEMP: -26.0, CONF_MAX_TEMP: -15.0,
    CONF_SUN_ONLY: True, CONF_SURPLUS_OFFSET: 4.0,
}


def kind_defaults(kind: str | None, fahrenheit: bool = False, freezer: bool = False) -> dict[str, object]:
    """The starting values of a kind of appliance. They are in °C: with ``fahrenheit`` the same temperatures in °F."""
    base = {**KIND_DEFAULTS.get(kind or "", {}), **(FREEZER_DEFAULTS if freezer else {})}
    if fahrenheit:
        for key in (CONF_COMFORT_TEMP, CONF_MIN_TEMP, CONF_MAX_TEMP, CONF_LEGIONELLA_TEMP):
            if isinstance(value := base.get(key), (int, float)):
                base[key] = round(float(value) * 1.8 + 32)
        for key in (CONF_BOOST_OFFSET, CONF_ECO_OFFSET, CONF_SURPLUS_OFFSET):
            if isinstance(value := base.get(key), (int, float)):
                base[key] = round(float(value) * 1.8 * 2) / 2
        if isinstance(value := base.get(CONF_HYSTERESIS), (int, float)):
            base[CONF_HYSTERESIS] = round(float(value) * 1.8, 1)
    return base


# ---------------------------------------------------------------- defaults
DEFAULTS: dict[str, object] = {
    CONF_ENERGY_SOURCE: ENERGY_AUTO,
    CONF_PHASES: 1,
    CONF_FUSE_A: 25.0,
    CONF_VOLTAGE: 230.0,
    CONF_SAFETY_MARGIN_A: 1.0,
    CONF_GRID_DELAY_S: 1.0,
    CONF_GRID_MAX_AGE_S: 40.0,
    CONF_GRID_FAST_DELAY_S: 0.2,
    CONF_SOLAR_DELAY_S: 1.0,
    CONF_SOLAR_FAST_DELAY_S: 0.2,
    CONF_GRID_POWER_INVERT: False,
    CONF_TARIFF_TYPE: TARIFF_BLOCKS,
    CONF_PRICE_FORECAST: PRICE_FORECAST_HISTORY,
    CONF_PRICE_HISTORY_DAYS: 7,
    CONF_PRICE_PREDICT_H: 72,
    CONF_EXPORT_BELOW: 0.0,
    CONF_PRICE_SCALE: 1.0,
    CONF_PRICE_ALL_IN: True,
    CONF_MARKUP_PCT: 0.0,
    CONF_MARKUP_FIXED: 0.0,
    CONF_ENERGY_TAX: 0.0,
    CONF_VAT_PCT: 21.0,
    CONF_EXPORT_MODE: EXPORT_FIXED,
    CONF_PRICE_INTERVAL: PRICE_HOUR,
    CONF_EXPORT_FIXED: 0.0,
    CONF_EXPORT_ADJUST: 0.0,
    CONF_EXPORT_INCLUDE_VAT: False,
    CONF_EXPORT_FLOOR_ZERO: False,
    CONF_EXPORT_COST: 0.0,
    CONF_FIXED_NORMAL: 0.30,
    CONF_FIXED_DUAL: False,
    CONF_FIXED_LOW: 0.25,
    CONF_LOW_START: "23:00:00",
    CONF_LOW_END: "07:00:00",
    CONF_WEEKEND_LOW: True,
    CONF_NET_METERING: False,
    CONF_HOUSE_SOURCE: HOUSE_DERIVED,
    CONF_HOUSE_EXCLUDE_PLANNED: True,
    CONF_HISTORY_DAYS: 14,
    CONF_WEEKDAY_WEIGHT: 2.0,
    CONF_RECENT_WEIGHT: 2.0,
    CONF_EXTRA_PCT: 10.0,
    CONF_RESERVE_MODE: "learned",
    CONF_WEATHER_LEARN: WEATHER_OFF,
    CONF_PEAK_GUARD: False,
    CONF_PEAK_FLOOR_W: 2500.0,
    CONF_PEAK_PRICE: 0.0,
    CONF_CO2_MODE: "off",
    CONF_CO2_PRICE: 0.10,
    CONF_LEARN_THERMAL: False,
    CONF_EV_HARD_LIMIT: 100.0,
    CONF_EV_HARD_LIMIT_TRIP: True,
    CONF_NOTIFY_BUTTONS: False,
    CONF_WEEK_REPORT: False,
    CONF_WEEK_REPORT_DAY: "mon",
    CONF_WEEK_REPORT_TIME: "08:00:00",
    CONF_ANOMALY_NOTICE: False,
    CONF_ANOMALY_SENSITIVITY: "normal",
    CONF_DECISION_LOG: False,
    CONF_TECH_LOG: False,
    CONF_TECH_LOG_DAYS: 14,
    CONF_LOOKBACK: False,
    CONF_FALLBACK_W: 400.0,
    CONF_SOLAR_COMBINE: "mean",
    CONF_PV_LIMIT_ON: True,
    CONF_SOLAR_TILT: 35.0,
    CONF_SOLAR_AZIMUTH: 180.0,
    CONF_SOLAR_SCALE: 1.0,
    CONF_SOLAR_LEARN: True,
    CONF_SOLAR_VALUE: SOLAR_CHEAP,
    CONF_PHASE_ESTIMATE: PHASE_WORST,
    CONF_HOUSE_STYLE: HOUSE_DETACHED,
    CONF_SOLAR_PATHS: True,
    CONF_SOLAR_COLOR: [245, 197, 66],
    CONF_BATTERY_PATHS: True,
    CONF_BATTERY_COLOR: [74, 168, 255],
    CONF_CONTROL_INTERVAL_S: 1.0,
    CONF_PLAN_INTERVAL_S: 300.0,
    CONF_PI_KP: 0.7,
    CONF_PI_KI: 0.09,
    CONF_PI_MAX_STEP: 1200.0,
    CONF_PI_TARGET: 0.0,
    CONF_PI_DEADBAND: 0.0,
    CONF_SETTLE_S: 3.0,
    CONF_DISPLAY_GRID: "combined",
    CONF_DISPLAY_SOLAR: "combined",
    CONF_DISPLAY_BATTERY: "combined",
    CONF_DEBUG_TAB: False,
    # the house is a difference of three meters: only meters that move together give a sensible one (slow meters
    # next to a fast one make it jump, down to 0 W, while the sun or the battery changes quickly)
    CONF_HOUSE_METERS: "auto",
    CONF_AUTO_DELAYS: True,
    CONF_PI_FAST_STEP: 300.0,
    CONF_ECONOMIC_GATE: True,
    CONF_NEGATIVE_LOADS: True,
    CONF_CAR_GOAL_FIRST: True,
    CONF_BATTERY_FIRST: True,
    CONF_TERMINAL_FACTOR: 0.9,
    CONF_SLOT_MINUTES: 15,
    CONF_HORIZON_H: 48,
    # battery
    CONF_MIN_SOC: 10.0,
    CONF_MAX_SOC: 100.0,
    CONF_CONTROL_TYPE: CONTROL_SIGNED,
    CONF_SETPOINT_INVERT: False,
    CONF_BATTERY_POWER_INVERT: False,
    CONF_BATTERY_DELAY_S: 1.0,
    CONF_BATTERY_FAST_INVERT: False,
    CONF_BATTERY_FAST_DELAY_S: 0.2,
    CONF_MAX_CHARGE_W: 2500.0,
    CONF_MAX_DISCHARGE_W: 2500.0,
    CONF_ROUNDTRIP_EFF: 0.90,
    CONF_WRITE_MIN_DELTA_W: 15.0,
    CONF_WRITE_MIN_INTERVAL_S: 1.0,
    CONF_RESPONSE_S: 3.0,
    CONF_MEASURE_DELAY_S: 1.0,
    CONF_WEAR_COST: 0.0,
    CONF_BATTERY_PRICE: 0.0,
    CONF_BATTERY_CYCLES: 6000,
    CONF_ALLOW_GRID_CHARGE: True,
    CONF_KEEP_SUN_ROOM: False,
    CONF_SUN_ROOM_LEVEL: "normal",
    CONF_GRID_GUARD: False,
    CONF_GUARD_REFILL: False,
    CONF_GUARD_REFILL_LOW: 5.0,
    CONF_GUARD_REFILL_TO: 15.0,
    CONF_CARE_MODE: False,
    CONF_CARE_MIN_SOC: 20.0,
    CONF_CARE_MAX_SOC: 80.0,
    CONF_BATTERY_PHASE: 1,
    CONF_ALLOW_EXPORT: False,
    CONF_TRADE_MIN_MARGIN: 0.02,
    CONF_TRADE_RESERVE_SOC: 30.0,
    CONF_TRADE_MAX_EXPORT_W: 0.0,
    CONF_MODE_RESTORE_S: 60.0,
    CONF_STALL_S: 90.0,
    # charger
    CONF_CHARGER_PHASES: 1,
    CONF_CHARGER_PHASE: 1,
    CONF_MIN_A: 6.0,
    CONF_MAX_A: 16.0,
    CONF_UPSCALE_DELAY_S: 120.0,
    CONF_SAFETY_BAND_A: 2.0,
    CONF_MAX_UP_STEP_A: 2.0,
    CONF_START_DELAY_S: 60.0,
    CONF_STOP_DELAY_S: 300.0,
    CONF_CURRENT_WRITE_INTERVAL_S: 5.0,
    CONF_STOP_CURRENT_A: 0.0,
    CONF_EV_EFFICIENCY: 0.9,
    CONF_DEFAULT_TARGET_SOC: 80.0,
    CONF_DEFAULT_DEPARTURE: "07:00:00",
    CONF_BATTERY_MAY_SUPPLY: False,
    CONF_EV_SOLAR_PRIORITY: True,
    CONF_EV_NEGATIVE_CHARGE: True,
    CONF_EV_SUN_PAST_GOAL: False,
    CONF_EV_SUN_MODE: "standard",
    CONF_EV_SUN_BACK_S: 60.0,
    **{k: x for pair, point in zip(CONF_EV_SUN_CURVE, EV_SUN_CURVE) for k, x in zip(pair, point)},
    CONF_EV_SUN_SLACK_W: 50.0,
    CONF_EV_PLUG_REMINDER: False,
    CONF_EV_SURPLUS_NOTIFY: False,
    CONF_EV_SURPLUS_NOTIFY_W: 1500.0,
    CONF_EV_SURPLUS_NOTIFY_KWH: 1.5,
    CONF_EV_PLUG_REMINDER_TIME: "21:00:00",
    CONF_EV_CALENDAR_LEAD_MIN: 15.0,
    CONF_EV_CALENDAR_DISTANCE: False,
    CONF_EV_CALENDAR_ROUTE: False,
    CONF_EV_CALENDAR_GEOCODE: False,
    CONF_EV_TRIP_RESERVE_KM: 30.0,
    CONF_EV_CONSUMPTION: 18.0,
    CONF_CHARGER_HOUSE_EXCLUDE: True,
    CONF_VEHICLE_OWN_SETTINGS: False,
    CONF_VEHICLE_V2X: True,
    CONF_V2X_MODE: V2X_OFF,
    CONF_PHASE_INTERVAL_MIN: 10.0,
    CONF_PAUSE_BY_CURRENT: False,
    CONF_ENABLE_INVERT: False,
    CONF_V2X_INVERT: False,
    CONF_V2X_MAX_W: 5000.0,
    CONF_V2X_MIN_SOC: 40.0,
    CONF_V2X_MARGIN: 0.05,
    CONF_V2X_WEAR: 0.0,
    CONF_V2X_EFFICIENCY: 0.9,
    # appliance
    CONF_ACTUATOR: ACTUATOR_BUTTON,
    CONF_SWITCH_OFF_AFTER: False,
    CONF_RUNNING_THRESHOLD_W: 10.0,
    CONF_DURATION_MIN: 120.0,
    CONF_ENERGY_KWH: 1.0,
    CONF_PROFILE_SHAPE: "uniform",
    CONF_LEARN: True,
    CONF_DEFAULT_FINISH: "07:00:00",
    CONF_MAX_AHEAD_H: 36.0,
    CONF_CONFIRM_TIMEOUT_S: 60.0,
    CONF_END_DEBOUNCE_S: 180.0,
    CONF_PROTECTED: False,
    CONF_AUTO_SCHEDULE: False,
    # flexible loads
    CONF_KIND: KIND_PROGRAM,
    CONF_CHEAP_PCT: 25.0,
    CONF_EXPENSIVE_PCT: 25.0,
    CONF_USE_SURPLUS: True,
    CONF_SUN_ONLY: False,
    CONF_SURPLUS_OFFSET: 0.0,
    CONF_VOICE: False,
    CONF_SURPLUS_DELAY_S: 120.0,
    CONF_READY_BY: "07:00:00",
    CONF_SETPOINT_INTERVAL_MIN: 15.0,
}

ATTR_FINISH_BY = "finish_by"
ATTR_EARLIEST_START = "earliest_start"
ATTR_DURATION = "duration"
ATTR_ENERGY = "energy_kwh"
ATTR_TARGET_SOC = "target_soc"
ATTR_DEPARTURE = "departure"
ATTR_DEPARTURE_DAY = "departure_day"

# when the car must be charged: at the next departure time, a day later (this charge only), or no departure
DEPARTURE_NEXT = "next"
DEPARTURE_DAY_LATER = "day_later"
DEPARTURE_NONE = "none"
DEPARTURE_DATE = "date"  # a chosen date and time, days ahead (e.g. a car that stays home a while)
DEPARTURE_MAX_DAYS = 14  # how far ahead a departure may be chosen
DEPARTURE_DAYS = [DEPARTURE_NEXT, DEPARTURE_DAY_LATER, DEPARTURE_DATE, DEPARTURE_NONE]
# the charge target as a state of charge or as a range: km only counts while the car plugged in is known with its
# state of charge and its range (how far a percent goes)
TARGET_PERCENT = "percent"
TARGET_KM = "km"
TARGET_UNITS = [TARGET_PERCENT, TARGET_KM]
# what sets the goal: the calendar (the next event is the departure, its trip there and back the charge) or the fixed
# target and departure time; the calendar only counts while the charger has one
GOAL_CALENDAR = "calendar"
GOAL_FIXED = "fixed"
GOAL_SOURCES = [GOAL_CALENDAR, GOAL_FIXED]
ATTR_SOC = "soc"

SERVICE_SCHEDULE = "schedule_appliance"
SERVICE_CANCEL = "cancel_appliance"
SERVICE_SET_EV_TARGET = "set_ev_target"
SERVICE_SET_EV_SOC = "set_ev_soc"
SERVICE_REPLAN = "replan"
SERVICE_SAVE_REPORT = "save_report"


def roundtrip_setting(conf: dict) -> dict:
    """The battery's settings with the round trip: from the old charge and discharge efficiencies when it was set
    up before there was one field for it (their product, discharging at high power), which are then dropped."""
    out = dict(conf)
    old = [out.pop(k, None) for k in (LEGACY_CHARGE_EFF, LEGACY_DISCHARGE_EFF_LOW, LEGACY_DISCHARGE_EFF_HIGH)]
    if out.get(CONF_ROUNDTRIP_EFF) is None and old[0] is not None and old[2] is not None:
        try:
            out[CONF_ROUNDTRIP_EFF] = round(min(1.0, max(0.5, float(old[0]) * float(old[2]))), 3)
        except (TypeError, ValueError):
            pass
    return out


# the settings of the solar panels (their own subentry; older versions kept them in the hub's options)
SOLAR_KEYS = (
    CONF_SOLAR_POWER, CONF_SOLAR_DELAY_S, CONF_SOLAR_FAST_POWER, CONF_SOLAR_FAST_DELAY_S, CONF_SOLAR_ENTRIES,
    CONF_SOLAR_ENTITIES, CONF_SOLAR_MODELS, CONF_SOLAR_KWP, CONF_SOLAR_TILT, CONF_SOLAR_AZIMUTH, CONF_SOLAR_COMBINE,
    CONF_SOLAR_SCALE, CONF_SOLAR_LEARN, CONF_PV_LIMIT_ENTITY, CONF_PV_LIMIT_ON, CONF_PV_LIMIT_SWITCH,
    CONF_PV_PEAK_W, CONF_SOLAR_VALUE, CONF_SOLAR_PLANES,
)

# Values inside the control that suit nearly every home, for who wants to tune them (the form "Fine-tuning"): per
# section the key, the default, the least, the most, the step and the unit
TUNING: dict[str, tuple[tuple[str, float, float, float, float, str | None], ...]] = {
    "tune_sun": (
        ("tune_sun_window_s", 30.0, 5, 120, 1, "s"),
        ("tune_sun_quick_s", 10.0, 2, 60, 1, "s"),
        ("tune_car_wake_s", 90.0, 10, 600, 5, "s"),
        ("tune_car_retry_min", 60.0, 5, 720, 5, "min"),
        ("tune_phase_wait_s", 120.0, 30, 1800, 10, "s"),
        ("tune_restart_first_s", 60.0, 60, 900, 10, "s"),
    ),
    "tune_battery": (
        ("tune_surplus_smooth_s", 30.0, 2, 180, 1, "s"),
        ("tune_charger_settle_s", 12.0, 3, 60, 1, "s"),
        ("tune_sun_left_slack_w", 100.0, 0, 500, 10, "W"),
        ("tune_battery_idle_s", 90.0, 30, 900, 10, "s"),
        ("tune_bridge_pct", 4.0, 1, 20, 0.5, "%"),
    ),
    "tune_inverter": (
        ("tune_curtail_export_w", 100.0, 0, 1000, 10, "W"),
        ("tune_curtail_start_s", 20.0, 5, 300, 5, "s"),
        ("tune_curtail_write_s", 10.0, 2, 120, 1, "s"),
        ("tune_curtail_switch_min", 5.0, 1, 60, 1, "min"),
    ),
    "tune_prices": (
        ("tune_price_half_life_d", 10.0, 2, 42, 1, "d"),
        ("tune_price_fade_h", 48.0, 6, 168, 1, "h"),
        ("tune_co2_factor", 4.0, 0.5, 20, 0.5, None),
    ),
}
DEFAULTS.update({key: default for fields in TUNING.values() for key, default, *_ in fields})
