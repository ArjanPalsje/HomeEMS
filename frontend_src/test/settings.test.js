'use strict';
// The settings page: what a form of Home Assistant's flows starts with.
const test = require('node:test');
const assert = require('node:assert');
const path = require('node:path');
const fs = require('node:fs');

global.window = {};
global.HTMLElement = class {};
global.customElements = { get: () => false, define: () => {} };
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

// what a device's form shows, with the real forms (tests/ha/test_device_forms.py keeps them equal to the integration)
const { shown } = window.__homeemsSettings;
const FORMS = JSON.parse(fs.readFileSync(path.join(__dirname, 'device-forms.json'), 'utf8'));
const flat = s => s.flatMap(f => f.type === 'expandable' ? f.schema.map(g => g.name) : [f.name]);
function fields(kind, set = {}, errors = {}, battery = true) {
  const d = initialData(FORMS[kind]), sec = sectionsOf(FORMS[kind]);
  for (const [k, v] of Object.entries(set)) { if (sec[k]) d[sec[k]][k] = v; else d[k] = v; }
  return new Set(flat(shown(FORMS[kind], d, errors, battery)));
}
const has = (s, yes, no) => { for (const k of yes) assert.ok(s.has(k), 'missing ' + k); for (const k of no) assert.ok(!s.has(k), 'shown ' + k); };
const PRICE = ['cheap_share_pct', 'boost_offset', 'expensive_share_pct', 'eco_offset'];

test('a thermostat only on surplus: no comfort, prices or interval', () => {
  const s = fields('heating', { flex_control: 'thermostat', control_entity: 'climate.x', surplus_only: true, power_entity: 'sensor.p' });
  has(s, ['name', 'control_entity', 'hvac_on_mode', 'surplus_only', 'surplus_temperature', 'surplus_threshold_w', 'surplus_delay_s', 'min_temperature', 'max_temperature', 'running_threshold_w'],
    [...PRICE, 'comfort_temperature', 'comfort_entity', 'use_solar_surplus', 'setpoint_interval_min', 'hysteresis', 'min_on_min']);
});
test('a switch only on surplus: no running hours', () => {
  has(fields('switched', { surplus_only: true, control_entity: 'switch.x' }), ['surplus_threshold_w', 'surplus_delay_s', 'battery_bridge_w', 'min_on_min', 'min_off_min', 'rated_power_w'],
    ['daily_hours', 'ready_by_time', 'use_solar_surplus', 'hvac_on_mode', 'running_threshold_w', 'energy_source']);
  has(fields('switched', { use_solar_surplus: true, daily_hours: 3 }), ['daily_hours', 'ready_by_time', 'use_solar_surplus', 'surplus_only', 'surplus_threshold_w'], []);
  has(fields('switched', { use_solar_surplus: false, daily_hours: 0 }, {}, false), ['daily_hours', 'use_solar_surplus', 'surplus_only'],
    ['ready_by_time', 'surplus_threshold_w', 'surplus_delay_s', 'battery_bridge_w', 'protected']);
});
test('thermostat or switch, hours a day for hot water, no surplus', () => {
  has(fields('heating', { flex_control: 'thermostat', use_solar_surplus: false }), [...PRICE, 'comfort_temperature', 'setpoint_interval_min'], ['surplus_temperature', 'surplus_threshold_w', 'hysteresis', 'min_on_min']);
  has(fields('heating', { flex_control: 'switch' }), ['hysteresis', 'min_on_min', 'min_off_min'], ['setpoint_interval_min']);
  has(fields('hot_water', { flex_control: 'switch', daily_hours: 3 }), ['daily_hours', 'ready_by_time'], [...PRICE, 'surplus_temperature', 'hysteresis']);
  has(fields('hot_water', { flex_control: 'thermostat', daily_hours: 3 }), PRICE, ['daily_hours', 'ready_by_time']);
});
test('a program: only what belongs to the way it starts and is detected', () => {
  has(fields('program', { actuator: 'none' }), ['ready_entity', 'state_entity'], ['start_entity', 'ready_states', 'running_states', 'switch_off_after_run', 'running_threshold_w']);
  has(fields('program', { actuator: 'switch', ready_entity: 'binary_sensor.r', power_entity: 'sensor.p' }), ['start_entity', 'ready_states', 'switch_off_after_run', 'running_threshold_w'], ['running_states']);
});
test('a field with a remark always shows; a section with nothing left goes', () => {
  assert.ok(fields('switched', { surplus_only: true }, { daily_hours: 'x' }).has('daily_hours'));
  assert.equal(shown([{ name: 'actuator' }, { name: 'a', type: 'expandable', schema: [{ name: 'ready_states' }] }], {}, {}).length, 1);
});
