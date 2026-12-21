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
