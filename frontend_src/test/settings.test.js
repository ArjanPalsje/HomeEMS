'use strict';
// The settings page: what a form of Home Assistant's flows starts with.
const test = require('node:test');
const assert = require('node:assert');
const path = require('node:path');
const fs = require('node:fs');

const elements = {};
global.window = {};
global.document = { hidden: false };
global.localStorage = { getItem: () => null, setItem() {} };
global.HTMLElement = class { attachShadow() { return (this.shadowRoot = { innerHTML: '', querySelector: () => null, querySelectorAll: () => [] }); } };
global.customElements = { get: () => false, define: (name, cls) => { elements[name] = cls; } };
// eslint-disable-next-line no-eval
eval(fs.readFileSync(path.join(__dirname, '../../custom_components/homeems/frontend/homeems-settings.js'), 'utf8'));
const { initialData, sectionsOf } = window.__homeemsSettings;

const schema = [
  { name: 'name', required: true, default: 'Solar panels', selector: { text: {} } },
  { name: 'solar_power_entity', selector: { entity: {} }, description: { suggested_value: 'sensor.pv' } },
  { name: 'solar_value', default: 'cheap', description: { suggested_value: 'self_consumption' } },
  { name: 'unset', selector: { entity: {} } },
  { name: 'solar_forecast', type: 'expandable', expanded: false, schema: [
    { name: 'solar_scale', default: 1, selector: { number: {} } },
    { name: 'solar_learn', description: { suggested_value: false }, selector: { boolean: {} } },
  ] },
];

test('the saved value goes before the default, sections are nested', () => {
  assert.deepStrictEqual(initialData(schema), {
    name: 'Solar panels', solar_power_entity: 'sensor.pv', solar_value: 'self_consumption',
    solar_forecast: { solar_scale: 1, solar_learn: false },
  });
});

test('each field knows its section', () => {
  assert.deepStrictEqual(sectionsOf(schema), { solar_scale: 'solar_forecast', solar_learn: 'solar_forecast' });
  assert.deepStrictEqual(initialData([]), {});
});

// what each form shows, with the real forms (tests/ha/test_settings_forms.py keeps them equal to the integration)
const { shown, setup, RULES } = window.__homeemsSettings;
const FORMS = JSON.parse(fs.readFileSync(path.join(__dirname, 'forms.json'), 'utf8'));
const flat = s => s.flatMap(f => f.type === 'expandable' ? f.schema.map(g => g.name) : [f.name]);
const ALL = ['solar', 'battery', 'ev_charger', 'vehicle', 'appliance'];
const ctx = (types = ALL, told) => setup(types.map(t => ({ subentry_type: t })), told);
function fields(form, set = {}, c = ctx(), errors = {}) {
  const schema = FORMS[form], d = initialData(schema), sec = sectionsOf(schema);
  for (const k of Object.keys(set)) assert.ok(flat(schema).includes(k), form + ' has no field ' + k);
  for (const [k, v] of Object.entries(set)) { if (sec[k]) d[sec[k]][k] = v; else d[k] = v; }
  return new Set(flat(shown(form.split(':')[0], schema, d, errors, c)));
}
const has = (s, yes, no) => { for (const k of yes) assert.ok(s.has(k), 'missing ' + k); for (const k of no) assert.ok(!s.has(k), 'shown ' + k); };
const PRICE = ['cheap_share_pct', 'boost_offset', 'expensive_share_pct', 'eco_offset'];

test('every rule is about a field that its form has, and can be told', () => {
  for (const [form, rules] of Object.entries(RULES)) {
    const keys = Object.keys(FORMS).filter(k => k.split(':')[0] === form);
    assert.ok(keys.length, 'no form ' + form);
    const all = new Set(Object.keys(FORMS).filter(k => RULES[k.split(':')[0]] === rules).flatMap(k => flat(FORMS[k]))), seen = new Set(); // all: of the forms that share these rules
    for (const k of keys) for (const [name, on] of Object.entries(rules({}, ctx([]), new Set(flat(FORMS[k]))))) { assert.ok(all.has(name), form + ': ' + name); on(); seen.add(name); }
    assert.ok(seen.size, form);
  }
});
test('what is needed is never hidden: every form as it starts keeps its fields without a default', () => {
  const needed = { grid: ['grid_power_entity'], battery: ['soc_entity', 'setpoint_entity', 'capacity_kwh'], ev_charger: ['current_entity', 'charger_phases'], solar: ['solar_power_entity'],
    tariff_current: ['price_entity', 'price_forecast'], tariff_blocks: ['price_entity', 'price_all_in'], tariff_export: ['export_mode'], profile: ['profile_trigger'], vehicle: ['vehicle_tag_entity', 'ev_capacity_kwh'] };
  for (const [form, keys] of Object.entries(needed)) has(fields(form, {}, ctx([], { phases: 1, fast: false, v2x: false, thermal: false })), keys, []);
});
test('nothing told by an older integration: the fields it would tell about show', () => {
  has(fields('meters'), ['phase_estimate'], []); has(fields('control'), ['pi_fast_step_w'], []); has(fields('profile'), ['profile_no_v2x', 'profile_setback'], []);
});

test('grid, meters, control, display: by what is set up', () => {
  has(fields('grid', {}, ctx(['ev_charger'])), ['negative_price_loads'], ['car_goal_first']);
  has(fields('grid', {}, ctx([])), [], ['negative_price_loads', 'car_goal_first']);
  has(fields('grid'), ['car_goal_first'], []);
  has(fields('meters', {}, ctx(ALL, { phases: 1 })), ['grid_fast_power_entity', 'phase_current_entities'], ['grid_fast_invert', 'grid_fast_delay_s', 'phase_estimate']);
  has(fields('meters', { grid_fast_power_entity: 'sensor.f', phase_current_entities: ['sensor.l1'] }), ['grid_fast_invert', 'grid_fast_delay_s'], ['phase_estimate']);
  has(fields('control', {}, ctx([])), ['control_interval_s', 'plan_interval_s', 'slot_minutes'], ['pi_kp', 'settle_s', 'terminal_factor', 'economic_gate']);
  has(fields('control', {}, ctx(ALL, { fast: false })), ['pi_kp', 'terminal_factor'], ['pi_fast_step_w']);
  has(fields('display', {}, ctx(['solar'])), ['display_grid', 'display_solar', 'solar_paths'], ['display_battery']);
  has(fields('display', {}, ctx(['battery'])), ['display_battery', 'battery_paths', 'battery_color'], ['solar_paths', 'solar_color']);
  has(fields('display', { battery_paths: false }, ctx(['battery', 'solar'])), ['battery_paths', 'solar_color'], ['battery_color']);
});
test('prices of another integration: only what that one needs', () => {
  const all = ['price_area', 'price_interval', 'price_all_in', 'markup_fixed', 'energy_tax', 'vat_pct'], f = (from, more) => fields('tariff_integration', { price_source: from + ':x', ...more });
  const see = (s, yes) => has(s, ['price_source', 'price_predict_h', ...yes], all.filter(k => !yes.includes(k)));
  see(f('nordpool', { price_all_in: true }), ['price_area', 'price_interval', 'markup_fixed', 'energy_tax', 'vat_pct']);
  see(f('energyzero', { price_all_in: true }), ['price_interval', 'price_all_in']); see(f('energyzero', { price_all_in: false }), all.slice(1));
  see(f('tibber'), ['price_area']); see(f('amberelectric'), []);
});
test('a switch or a list: only the fields of what is chosen', () => {
  has(fields('ev_charger', { enable_entity: 'switch.x' }), ['enable_invert'], ['enable_on_option']); has(fields('ev_charger', { enable_entity: 'select.x' }), ['enable_on_option'], ['enable_invert']);
  has(fields('ev_charger', {}), [], ['enable_invert', 'enable_on_option']);
  has(fields('appliance:program', { actuator: 'select', start_entity: 'select.x' }), ['start_option'], []); has(fields('appliance:program', { actuator: 'button', start_entity: 'button.x' }), [], ['start_option']);
});
test('the tariff: the parts of the price and the way of paying for export', () => {
  has(fields('tariff_current', { price_all_in: true, price_forecast: 'flat' }), ['vat_pct', 'price_scale'], ['markup_pct', 'markup_fixed', 'energy_tax', 'price_history_days']);
  has(fields('tariff_current', { price_all_in: false, price_forecast: 'history' }), ['markup_pct', 'energy_tax', 'price_history_days'], []);
  const E = ['export_fixed_price', 'export_below_import', 'export_adjust', 'export_include_vat', 'export_entities', 'export_value_key'];
  for (const [mode, yes] of Object.entries({ fixed: E.slice(0, 1), import_minus: E.slice(1, 2), import: [], market: E.slice(2, 4), entity: [E[0], ...E.slice(4)] }))
    has(fields('tariff_export', { export_mode: mode, net_metering: false }), [...yes, 'export_cost', 'net_metering'], [...E.filter(k => !yes.includes(k)), 'net_metering_end']);
  for (const f of ['tariff_fixed', 'tariff_day_night', 'tariff_periods']) has(fields(f, { export_mode: 'import_minus', net_metering: true }), ['export_below_import', 'net_metering_end'], ['export_fixed_price']);
  has(fields('forecast', { house_source: 'derived' }), ['history_days'], ['house_entity']);
  has(fields('forecast', { house_source: 'sensor' }), ['house_entity'], []);
});
test('solar panels: the forecast and the limit', () => {
  has(fields('solar'), ['solar_power_entity', 'solar_value', 'pv_limit_on'], ['solar_forecast_entries', 'solar_kwp', 'solar_scale', 'solar_delay_s', 'pv_peak_w']);
  has(fields('solar', { solar_power_entity: 'sensor.pv', solar_forecast_entities: ['sensor.a'] }), ['solar_models', 'solar_scale', 'solar_learn', 'solar_delay_s'], ['solar_combine', 'solar_kwp', 'solar_tilt', 'solar_planes', 'solar_fast_delay_s']);
  has(fields('solar', { solar_power_entity: 'sensor.pv', solar_models: ['a', 'b'], pv_limit_entity: 'number.x', pv_limit_on: true }), ['solar_combine', 'solar_kwp', 'solar_tilt', 'solar_planes', 'pv_limit_switch_entity', 'pv_peak_w'], []);
  has(fields('solar', { pv_limit_entity: 'number.x', pv_limit_on: false }), ['pv_limit_on'], ['pv_limit_entity', 'pv_limit_switch_entity', 'pv_peak_w']);
});
test('home battery', () => {
  const DIR = ['direction_entity', 'direction_charge_option', 'direction_discharge_option', 'discharge_setpoint_entity'], TRADE = ['trade_min_margin', 'trade_reserve_soc', 'trade_max_export_w'];
  has(fields('battery', { control_type: 'signed_number', allow_export: false, care_mode: false, grid_guard: false, battery_price: 0 }), ['setpoint_invert', 'mode_entity', 'stall_s', 'wear_cost', 'battery_power_entity', 'charge_power_entity'],
    [...DIR, ...TRADE, 'care_min_soc', 'care_max_soc', 'grid_guard_a', 'mode_option', 'stop_option', 'mode_restore_s', 'battery_cycles', 'battery_power_invert', 'battery_delay_s', 'battery_fast_invert', 'energy_source']);
  has(fields('battery', { control_type: 'number_direction', allow_export: true, care_mode: true, grid_guard: true, battery_price: 3000, battery_cycles: 6000, battery_power_entity: 'sensor.b', mode_entity: 'select.m', mode_option: 'api' }),
    [...DIR, ...TRADE, 'care_min_soc', 'grid_guard_a', 'stop_option', 'mode_restore_s', 'stall_kick_option', 'battery_cycles', 'battery_power_invert', 'energy_source'], ['setpoint_invert', 'wear_cost', 'charge_power_entity', 'discharge_power_entity']);
  has(fields('battery', { battery_power_entity: 'sensor.b', charge_power_entity: 'sensor.c' }), ['charge_power_entity', 'discharge_power_entity'], ['guard_refill']);
  has(fields('battery', { keep_sun_room: false }), ['keep_sun_room'], ['sun_room_level']);
  has(fields('battery', { keep_sun_room: true }), ['keep_sun_room', 'sun_room_level'], []);
  has(fields('battery', { keep_sun_room: true, allow_grid_charge: false }), [], ['keep_sun_room', 'sun_room_level']);
  has(fields('battery', { grid_guard: true }), ['guard_refill'], ['guard_refill_low', 'guard_refill_to']);
  has(fields('battery', { grid_guard: true, guard_refill: true }), ['guard_refill_low', 'guard_refill_to'], []);
  has(fields('battery', { grid_guard: true, guard_refill: true, allow_grid_charge: false }), ['grid_guard_a'], ['guard_refill', 'guard_refill_low']); // set: it stands in when the other is out
});
test('EV charger', () => {
  const V = ['v2x_setpoint_entity', 'v2x_max_w', 'v2x_margin', 'v2x_option_entity'], CAL = ['ev_calendar_filter', 'ev_calendar_lead_min', 'ev_calendar_distance', 'ev_trip_reserve_km'];
  has(fields('ev_charger', { charger_phases: '3', ev_surplus_notify: false, ev_plug_reminder: false }), ['v2x_mode', 'ev_calendar', 'ev_calendar_url', 'enable_entity', 'phase_switch_entity', 'ev_consumption', 'pause_by_current'],
    [...V, ...CAL, 'charger_phase', 'energy_source', 'connected_states', 'enable_on_option', 'phase_option_one', 'phase_interval_min', 'ev_plug_reminder_time', 'ev_plug_reminder_people', 'ev_surplus_notify_w', 'v2x_option_charge']);
  has(fields('ev_charger', { charger_phases: '1', ev_plug_reminder: true, enable_entity: 'select.x', connected_entity: 'sensor.car', ev_calendar: 'calendar.x', ev_calendar_distance: true, v2x_mode: 'home', v2x_option_entity: 'select.y' }),
    [...V, ...CAL, 'charger_phase', 'connected_states', 'enable_on_option', 'enable_off_option', 'ev_plug_reminder_time', 'ev_plug_reminder_people', 'ev_calendar_route', 'ev_calendar_geocode', 'v2x_option_charge'], ['phase_switch_entity']);
  has(fields('ev_charger', { charger_phases: '3', phase_switch_entity: 'switch.p', enable_entity: 'switch.x', connected_entity: 'binary_sensor.c', ev_surplus_notify: true }), ['charger_phase', 'phase_interval_min', 'ev_surplus_notify_kwh', 'ev_plug_reminder_people'], ['phase_option_one', 'enable_on_option', 'connected_states']);
  const CURVE = [1, 2, 3, 4].flatMap(i => ['ev_sun_short_w_' + i, 'ev_sun_short_s_' + i]), WAIT = ['ev_sun_back_s', 'ev_sun_slack_w'], OWN = ['start_delay_s', 'stop_delay_s'];
  has(fields('ev_charger', {}), ['ev_sun_mode', ...OWN], [...WAIT, ...CURVE]);
  has(fields('ev_charger', { ev_sun_mode: 'pure' }), ['ev_sun_mode', ...WAIT], [...OWN, ...CURVE]);
  has(fields('ev_charger', { ev_sun_mode: 'hybrid' }), ['ev_sun_mode', ...WAIT, ...CURVE], OWN);
  has(fields('ev_charger', { ev_sun_mode: 'hybrid' }, ctx(['ev_charger'])), [], ['ev_sun_mode', ...WAIT, ...CURVE]);
  has(fields('ev_charger', { phase_switch_entity: 'number.p' }), ['phase_option_one', 'phase_option_many'], []);
  has(fields('ev_charger', { ev_surplus_notify: true }, ctx(['ev_charger'])), [], ['ev_surplus_notify', 'ev_surplus_notify_w']);
});
test('car and profile', () => {
  has(fields('vehicle', { vehicle_v2x: false }), ['vehicle_tag_entity'], ['vehicle_tag', 'vehicle_v2x_min_soc']);
  has(fields('vehicle', { vehicle_v2x: true, vehicle_tag: ['a'] }), ['vehicle_tag', 'vehicle_v2x_min_soc'], []); // a tag left alone shows, or its remark would be a riddle
  has(fields('profile', {}, ctx([], { v2x: false, thermal: false })), ['name', 'profile_trigger'], ['profile_battery_mode', 'profile_reserve_soc', 'profile_trading', 'profile_solar_value', 'profile_ev_mode', 'profile_ev_target_soc', 'profile_no_v2x', 'profile_setback', 'profile_trigger_states']);
  has(fields('profile', { profile_trigger: 'person.x' }), ['profile_battery_mode', 'profile_ev_mode', 'profile_setback', 'profile_trigger_states'], []);
});

test('a thermostat only on surplus: no comfort, prices or interval', () => {
  const s = fields('appliance:heating', { flex_control: 'thermostat', control_entity: 'climate.x', surplus_only: true, power_entity: 'sensor.p' });
  has(s, ['name', 'control_entity', 'hvac_on_mode', 'surplus_only', 'surplus_temperature', 'surplus_threshold_w', 'surplus_delay_s', 'min_temperature', 'max_temperature', 'running_threshold_w'],
    [...PRICE, 'comfort_temperature', 'comfort_entity', 'use_solar_surplus', 'setpoint_interval_min', 'hysteresis', 'min_on_min']);
});
test('a switch only on surplus: no running hours', () => {
  has(fields('appliance:switched', { surplus_only: true, control_entity: 'switch.x' }), ['surplus_threshold_w', 'surplus_delay_s', 'battery_bridge_w', 'min_on_min', 'min_off_min', 'rated_power_w'],
    ['daily_hours', 'ready_by_time', 'use_solar_surplus', 'hvac_on_mode', 'running_threshold_w', 'energy_source']);
  has(fields('appliance:switched', { use_solar_surplus: true, daily_hours: 3 }), ['daily_hours', 'ready_by_time', 'use_solar_surplus', 'surplus_only', 'surplus_threshold_w'], []);
  has(fields('appliance:switched', { use_solar_surplus: false, daily_hours: 0 }, ctx(['solar'])), ['daily_hours', 'use_solar_surplus', 'surplus_only'],
    ['ready_by_time', 'surplus_threshold_w', 'surplus_delay_s', 'battery_bridge_w', 'protected']);
});
test('thermostat or switch, hours a day for hot water, no surplus', () => {
  has(fields('appliance:heating', { flex_control: 'thermostat', use_solar_surplus: false }), [...PRICE, 'comfort_temperature', 'setpoint_interval_min'], ['surplus_temperature', 'surplus_threshold_w', 'hysteresis', 'min_on_min']);
  has(fields('appliance:cooling', { flex_control: 'switch' }), ['hysteresis', 'min_on_min', 'min_off_min'], ['setpoint_interval_min']);
  has(fields('appliance:hot_water', { flex_control: 'switch', daily_hours: 3 }), ['daily_hours', 'ready_by_time'], [...PRICE, 'surplus_temperature', 'hysteresis']);
  has(fields('appliance:hot_water', { flex_control: 'thermostat', daily_hours: 3 }), PRICE, ['daily_hours', 'ready_by_time']);
});
test('a program and a measured device', () => {
  has(fields('appliance:program', { actuator: 'none' }), ['ready_entity', 'state_entity'], ['start_entity', 'ready_states', 'running_states', 'switch_off_after_run', 'running_threshold_w']);
  has(fields('appliance:program', { actuator: 'switch', ready_entity: 'binary_sensor.r', power_entity: 'sensor.p' }), ['start_entity', 'ready_states', 'switch_off_after_run', 'running_threshold_w'], ['running_states']);
  has(fields('appliance:monitor'), ['power_entity', 'energy_entity'], ['energy_source']);
});
test('a field with a remark always shows; a section with nothing left goes; an unknown form shows all', () => {
  assert.ok(fields('appliance:switched', { surplus_only: true }, ctx(), { daily_hours: 'x' }).has('daily_hours'));
  assert.equal(shown('appliance', [{ name: 'actuator' }, { name: 'a', type: 'expandable', schema: [{ name: 'ready_states' }] }], {}, {}, ctx()).length, 1);
  assert.equal(shown('tariff_type', FORMS.tariff_type, {}, {}, ctx()).length, FORMS.tariff_type.length);
});

// the start page, the switches and the search
const { GENERAL, GROUPS, SMART, TEXT, indexOf, norm } = window.__homeemsSettings;
const lang = l => { const out = {}; const walk = (o, at) => { for (const [k, v] of Object.entries(o)) typeof v === 'string' ? (out[at + k] = v) : walk(v, at + k + '.'); };
  walk(JSON.parse(fs.readFileSync(path.join(__dirname, `../../custom_components/homeems/translations/${l}.json`), 'utf8')), 'component.homeems.'); return out; };

test('every part of the settings is in the menu once, with a name and an explanation in both languages', () => {
  const items = GROUPS.flatMap(g => g[1]);
  assert.deepStrictEqual(items.filter(x => x.startsWith('g:')).map(x => x.slice(2)).sort(), [...GENERAL].sort());
  assert.equal(new Set(items).size, items.length);
  assert.deepStrictEqual(Object.keys(TEXT.nl).sort(), Object.keys(TEXT.en).sort());
  for (const [g, list] of GROUPS) { assert.ok(TEXT.en[g]); for (const x of list) assert.ok(TEXT.en['a_' + x.replace('g:', '')], x); }
});
test('each switch sets a field its form has, turns on and off, and has its texts', () => {
  for (const x of SMART) {
    const names = flat(FORMS[x.step]);
    for (const k of [x.field, ...Object.keys(x.on), ...Object.keys(x.off), ...(x.need ? [x.need] : [])]) assert.ok(names.includes(k), `${x.key}: ${k}`);
    assert.ok(x.is(x.on) && !x.is(x.off), x.key);
    for (const f of FORMS[x.step]) for (const set of [x.on, x.off]) if (f.name in set && f.selector.select) assert.ok(f.selector.select.options.includes(set[f.name]), `${x.key}: ${set[f.name]}`);
    for (const k of ['f_' + x.key, `f_${x.key}_d`, ...(x.when ? [`f_${x.key}_n`] : [])]) assert.ok(TEXT.nl[k], k);
  }
});
test('the search finds every field of every form, in both languages', () => {
  for (const l of ['en', 'nl']) {
    const idx = indexOf(lang(l));
    for (const [form, schema] of Object.entries(FORMS)) {
      const [part, st] = form.split(':'), step = st === 'freezer' ? 'cooling' : st, general = !['solar', 'battery', 'ev_charger', 'vehicle', 'appliance', 'profile'].includes(part);
      for (const name of flat(schema)) {
        const hit = idx.find(x => x.field === name && (general ? x.step === 'g:' + (part.startsWith('tariff') ? 'tariff_type' : part) : x.type === part && (!step || x.step === step)));
        assert.ok(hit && hit.label, `${l}: ${form} ${name}`);
      }
    }
  }
  assert.equal(norm('CO₂ Één'), 'co2 een');
});
test('degrees on solar surplus, the hot run and a hybrid heat pump: only what goes with the choices', () => {
  has(fields('appliance:cooling', { flex_control: 'thermostat', use_solar_surplus: true, surplus_offset: 0 }), ['surplus_offset', 'surplus_temperature'], []);
  has(fields('appliance:cooling', { flex_control: 'thermostat', surplus_only: true, surplus_offset: 4 }), ['surplus_offset'], ['surplus_temperature', 'comfort_temperature']);
  has(fields('appliance:cooling', { flex_control: 'switch', use_solar_surplus: true, surplus_offset: 4 }), ['surplus_temperature'], ['surplus_offset']);
  has(fields('appliance:freezer'), ['surplus_offset', 'min_temperature'], ['surplus_temperature']);
  has(fields('appliance:hot_water', { legionella: false }), ['legionella'], ['legionella_temperature', 'legionella_days']);
  has(fields('appliance:hot_water', { legionella: true }), ['legionella_temperature', 'legionella_hold_min', 'legionella_days'], []);
  has(fields('appliance:hybrid', { control_entity: 'select.source' }), ['hybrid_electric_option', 'hybrid_gas_option', 'gas_price'], ['hybrid_invert']);
  has(fields('appliance:hybrid', { control_entity: 'switch.source', gas_price_entity: 'sensor.gas' }), ['hybrid_invert'], ['hybrid_electric_option', 'gas_price']);
});
test('smart planning and messages: only what goes with the choices', () => {
  has(fields('planning', {}, ctx([], { thermal: false })), ['extra_pct', 'weather_learn', 'peak_guard', 'co2_mode'], ['reserve_mode', 'outdoor_temperature_entity', 'weather_entity', 'peak_floor_w', 'peak_price', 'co2_entity', 'co2_price']);
  has(fields('planning', { weather_learn: 'entities', peak_guard: true, co2_mode: 'mix' }), ['reserve_mode', 'outdoor_temperature_entity', 'weather_entity', 'peak_floor_w', 'peak_price', 'co2_entity', 'co2_price'], []);
  has(fields('planning', { co2_mode: 'clean' }), ['co2_entity'], ['co2_price']);
  has(fields('notify', {}, ctx([])), ['notify_people', 'week_report', 'decision_log', 'lookback'], ['notify_buttons', 'week_report_day', 'week_report_time', 'anomaly_sensitivity']);
  has(fields('notify', { week_report: true, anomaly_notice: true }), ['notify_buttons', 'week_report_day', 'week_report_time', 'anomaly_sensitivity', 'tech_log'], ['tech_log_days']);
  has(fields('notify', { tech_log: true }), ['tech_log_days'], []);
  has(fields('ev_charger', { ev_hard_limit: 80 }), ['ev_hard_limit'], ['ev_hard_limit_trip']);
  has(fields('ev_charger', { ev_hard_limit: 80, ev_calendar: 'calendar.x' }), ['ev_hard_limit_trip'], []);
  has(fields('appliance:heating', { flex_control: 'thermostat' }), ['learn_thermal'], []);
  has(fields('appliance:heating', { flex_control: 'thermostat', surplus_only: true }), [], ['learn_thermal']);
});

test('the step-by-step setup: every form of the settings has its step, and only steps that apply', () => {
  const { guideSteps, lacking, GENERAL, TEXT } = window.__homeemsSettings;
  const keys = t => guideSteps(t.map(x => ({ subentry_type: x }))), all = keys(ALL), none = keys([]).map(s => s.key);
  for (const g of GENERAL) assert.equal(all.some(s => s.sel === 'g:' + g), g !== 'tuning', 'no step for ' + g); // that one is for the detailed setup
  for (const t of [...ALL, 'profile']) assert.ok(all.some(s => s.type === t), 'no step for ' + t);
  assert.ok(all.some(s => s.key === 'order') && all.some(s => s.key === 'gorder'));
  for (const k of ['vehicle', 'order', 'gorder']) assert.ok(!none.includes(k), k);
  assert.equal(none[0], 'welcome'); assert.equal(none[none.length - 1], 'done');
  for (const l of ['en', 'nl']) for (const s of all) for (const k of [`gd_${s.key}`, `gd_${s.key}_d`]) assert.ok(TEXT[l][k] !== undefined, `${l}: ${k}`);
  assert.deepStrictEqual(Object.keys(TEXT.nl).sort(), Object.keys(TEXT.en).sort());
  const f = [{ name: 'a', required: true }, { name: 'b' }, { name: 's', type: 'expandable', schema: [{ name: 'c', required: true }] }];
  assert.ok(lacking(f, { a: 1, s: {} }) && lacking(f, { s: { c: 0 } }) && !lacking(f, { a: false, s: { c: 0 } }));
});
test('the detailed setup has every form, every device apart with its measurements, and what differs at the end', () => {
  const { expertSteps, GENERAL, TEXT, RULES } = window.__homeemsSettings;
  const subs = [['b1', 'battery'], ['b2', 'battery'], ['c1', 'ev_charger'], ['s1', 'solar'], ['d1', 'appliance']].map(([subentry_id, subentry_type]) => ({ subentry_id, subentry_type, title: subentry_id }));
  const all = expertSteps(subs, id => id !== 'd1' && id !== 's1'), keys = all.map(s => s.key);
  for (const g of GENERAL) assert.equal(all.filter(s => s.sel === 'g:' + g).length, 1, g);
  for (const x of subs) assert.ok(keys.includes('dev:' + x.subentry_id));
  assert.deepStrictEqual(keys.filter(k => k.startsWith('test:')), ['test:b1', 'test:b2', 'test:c1']);
  assert.ok(keys.indexOf('battery') < keys.indexOf('dev:b1') && keys.indexOf('dev:b1') + 1 === keys.indexOf('test:b1'));
  assert.equal(new Set(keys).size, keys.length); assert.deepStrictEqual(keys.slice(-2), ['changed', 'done']);
  for (const l of ['en', 'nl']) for (const s of all) if (!s.title) assert.ok(TEXT[l]['ex_' + s.key] || TEXT[l]['gd_' + s.key], s.key);
  has(fields('tuning', {}, ctx([])), ['tune_price_fade_h', 'tune_surplus_smooth_s'], ['tune_sun_quick_s', 'tune_curtail_start_s', 'tune_bridge_pct', 'tune_restart_first_s']);
  has(fields('tuning', {}, ctx(['battery', 'ev_charger', 'solar', 'appliance'])), flat(FORMS.tuning), []);
});

// ---- the page itself, with a Home Assistant that answers what the test says
const tick = () => new Promise(r => setImmediate(r));
function page(hass = {}, more = {}) {
  const el = new elements['homeems-settings']();
  el._hass = { language: 'en', user: { is_admin: true }, callApi: async () => ({}), callWS: async () => ({}), ...hass };
  el._lang = 'en'; el._entryId = 'x'; el.getBoundingClientRect = () => ({ top: 0 });
  return Object.assign(el, more);
}
const open = (el, step, schema, data, more = {}) => { el._flow = { kind: 'options', target: step, id: '1', step, schema, data, start: JSON.stringify(data), errors: {}, placeholders: {}, ...more }; el._sel = 'g:' + step; };
const asked = answer => { const q = []; window.confirm = t => { q.push(t); return answer; }; return q; };

test('a refused value: the field is marked with the reason, in a section too, and what was typed stays', async () => {
  const num = { number: { min: 1, max: 100 } };
  const form = [{ name: 'amps', selector: num }, { name: 'name', required: true, selector: { text: {} } }, { name: 'limits', type: 'expandable', schema: [{ name: 'peak', selector: num }, { name: 'low', selector: num }] }];
  // the shapes of Home Assistant's own answer (data_entry_flow.py)
  const errors = { amps: 'Value 900.0 is too large', name: 'required key not provided', base: ["Value 500.0 is too large at 'limits.peak'", 'something else'] };
  const el = page({ callApi: async () => { throw { error: 'Response error: 400', status_code: 400, body: { errors } }; } });
  const data = { amps: 900, limits: { peak: 500, low: 5 } };
  open(el, 'grid', form, data);
  await el._submit();
  const e = el._flow.errors;
  assert.match(e.amps, /1 – 100/); assert.equal(e.name, TEXT.en.refused_empty); assert.match(e.peak, /1 – 100/); assert.ok(!e.low);
  assert.ok(e.base.includes('peak: ') && e.base.includes('something else')); // Home Assistant's form shows no remark inside a section
  assert.equal(el._msg.text, TEXT.en.refused); assert.ok(el._msg.bad);
  assert.equal(el._flow.data, data); assert.equal(el._busy, false);
  assert.equal(shown('solar', [{ name: 'l', type: 'expandable', schema: [{ name: 'solar_scale' }] }], {}, { solar_scale: 'x' }, ctx()).length, 1);
});
test('leaving on the second page of a form asks first: the first page is not saved yet', async () => {
  const el = page({ callApi: async m => (m === 'POST' ? { type: 'form', flow_id: '1', step_id: 'tariff_export', data_schema: [{ name: 'export_mode', default: 'market' }], errors: {} } : {}) });
  open(el, 'tariff_type', [{ name: 'p' }], { p: 0.25 });
  el._flow.data = { p: 0.31 };
  assert.ok(el.dirty);
  await el._submit();
  assert.equal(el._flow.step, 'tariff_export');
  assert.ok(el.dirty);
  assert.match(el.shadowRoot.innerHTML, /data-act="reset" disabled/); // nothing on this page to undo
  const q = asked(false);
  el._pick('home');
  assert.deepEqual(q, [TEXT.en.leave_q]); assert.equal(el._sel, 'g:tariff_type');
  el._flow.id = null; assert.ok(!el.dirty); // finished: all of it is saved
});
test('the button says Next on every page that another one follows', () => {
  const el = page();
  const button = step => { open(el, step, [], {}); el._render(); return el.shadowRoot.innerHTML.match(/data-act="save">(\w+)</)[1]; };
  for (const step of ['tariff_type', 'tariff_integration', 'tariff_current', 'tariff_blocks', 'program']) assert.equal(button(step), 'Next', step);
  for (const step of ['tariff_export', 'tariff_fixed', 'grid', 'details']) assert.equal(button(step), 'Save', step);
});
test('energy from a meter that is gone: the field that must change shows, for a battery, a charger and a device', () => {
  for (const form of ['battery', 'ev_charger', 'appliance:switched', 'appliance:monitor', 'appliance:program']) {
    has(fields(form, { energy_source: 'power' }), ['energy_source'], []);
    has(fields(form, { energy_source: 'auto' }), [], ['energy_source']);
  }
});
test('two orders asked one after the other: the page shows its own, whichever answer comes last', async () => {
  const wait = [], el = page({ callWS: m => new Promise(r => wait.push([m.type, r])) });
  el._sel = 'order'; const a = el._openOrder(); el._sel = 'gorder'; const b = el._openOrder();
  assert.deepEqual(wait.map(x => x[0]), ['homeems/surplus_order', 'homeems/grid_order']);
  wait[1][1]({ order: [{ key: 'G1' }, { key: 'G2' }] }); await b;
  wait[0][1]({ order: [{ key: 'SUN1' }] }); await a;
  assert.deepEqual(el._order.keys, ['G1', 'G2']); assert.equal(el._busy, false);
  // the same for an order still being saved
  const c = el._saveOrder(false); el._sel = 'order'; el._order = null;
  wait[2][1]({ order: [{ key: 'G2' }, { key: 'G1' }] }); await c;
  assert.equal(el._order, null);
});
test('a page left while it loads leaves the next one usable', async () => {
  const wait = [], el = page({ callWS: m => (m.type === 'homeems/surplus_order' ? new Promise(r => wait.push(r)) : Promise.resolve({})) });
  const a = el._open('order'); await tick();
  assert.ok(el._busy);
  await el._open('home');
  wait[0]({ order: [] }); await a;
  assert.equal(el._sel, 'home'); assert.ok(!el._busy);
});
test('opened at another part while an order loads: that part opens', async () => {
  const wait = [], el = page({ callWS: m => (m.type === 'homeems/surplus_order' ? new Promise(r => wait.push(r)) : Promise.resolve({})),
    callApi: async (m, path, body) => (body && body.next_step_id ? { type: 'form', flow_id: '1', step_id: body.next_step_id, data_schema: [] } : { type: 'menu', flow_id: '1' }) });
  const a = el._open('order'); await tick();
  el.show('g:grid'); await tick();
  wait[0]({ order: [] }); await a; await tick();
  assert.equal(el._sel, 'g:grid'); assert.equal(el._flow && el._flow.step, 'grid'); assert.ok(!el._busy);
});
test('a switch of the setup that needs a choice first goes back to the switches after saving', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const el = page({ callWS: async m => (m.type.includes('subentries') ? [] : { smart: {} }) });
  el._guide = { at: 'smart', done: {}, expert: false };
  open(el, 'planning', [{ name: 'co2_entity' }], {});
  el._msg = { text: 'saved' };
  await el._after(el._flow);
  t.mock.timers.tick(1000); await tick();
  assert.equal(el._guide.at, 'smart'); assert.equal(el._sel, 'guide'); assert.equal(el._msg.text, 'saved'); assert.ok(!el._guide.done.smart);
  // a form that is a step of its own does go on
  el._guide.at = 'planning'; open(el, 'planning', [], {});
  await el._after(el._flow);
  t.mock.timers.tick(1000); await tick();
  assert.notEqual(el._guide.at, 'planning');
});
test('texts that could not be read are asked again at the next search', async () => {
  const texts = lang('en');
  let down = true, calls = 0;
  const el = page({ callWS: async m => { calls++; if (down || (m.category === 'options' && calls < 5)) throw new Error('gone'); return { resources: Object.fromEntries(Object.entries(texts).filter(([k]) => k.startsWith(`component.homeems.${m.category}.`))) }; } });
  await el._loadIndex();
  assert.ok(!el._idx); // not 'nothing found': there is nothing to search in
  down = false;
  await el._loadIndex();
  assert.ok(el._idx.some(x => x.kind === 'sub') && !el._idx.some(x => x.kind === 'options')); // part of it is something
  await el._loadIndex();
  assert.ok(el._idx.some(x => x.kind === 'options'));
  await el._loadIndex();
  assert.equal(calls, 6); // all there: not asked again
});
test('the VAT of an all-in price shows when the export price adds it', () => {
  const f = (told, set = {}) => fields('tariff_integration', { price_source: 'energyzero:x', price_all_in: true, ...set }, ctx(ALL, told));
  has(f({ export_mode: 'market' }), ['vat_pct'], ['energy_tax']); has(f({ export_mode: 'fixed' }), [], ['vat_pct']);
});
test('a rule looks only at values that its own form has', () => {
  for (const [form, rules] of Object.entries(RULES)) {
    const names = new Set(Object.keys(FORMS).filter(k => RULES[k.split(':')[0]] === rules).flatMap(k => flat(FORMS[k])));
    for (const [, name] of String(rules).matchAll(/\bv\.(\w+)/g)) assert.ok(names.has(name), `${form}: ${name}`);
  }
});
