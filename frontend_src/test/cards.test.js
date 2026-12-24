'use strict';
// The cards' shared store and the light cards (homeems-cards.js), without a browser. Run: node --test test/
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');

const cards = {};
global.HTMLElement = class { attachShadow() { this.shadowRoot = {}; } };
global.customElements = { get: k => cards[k], define: (k, c) => { cards[k] = c; }, whenDefined: () => new Promise(() => {}) };
global.window = { customCards: [], addEventListener() {} };
global.document = { documentElement: { lang: 'en' }, visibilityState: 'visible', querySelector: () => null, addEventListener() {} };
global.location = { search: '' };
console.info = () => {};
const dir = path.join(__dirname, '../../custom_components/homeems/frontend/');
// eslint-disable-next-line no-eval
(0, eval)(fs.readFileSync(path.join(dir, 'homeems-cards.js'), 'utf8'));
const Store = window.__homeemsStore;

const H = 3600000, T0 = Date.UTC(2026, 11, 24, 8, 0);
const slots = Array.from({ length: 96 }, (_, i) => ({ s: T0 + i * H / 4, e: T0 + (i + 1) * H / 4, ip: 0.2 + (Math.floor(i / 4) === 5 ? -0.1 : 0), loads: {} }));
const plan = extra => Object.assign({ now: T0 + 60000, rev: 'r1', currency: 'EUR', valid: true, status: 'active', import_price: 0.2, grid_w: 400,
  live: { solar_w: 1200, has_solar: true, house_w: 500, devices_w: 100, grid_w: 400, battery_w: -300 }, chargers: [], appliances: [], loads: [], entities: {},
  battery: { id: 'b', name: 'Battery', soc: 55, reason: 'plan_hold', windows: [] }, slots, ahead: [], history: [] }, extra);
const hass = { language: 'en', locale: { language: 'en' }, config: { time_zone: 'Europe/Amsterdam', currency: 'EUR' }, themes: {}, states: {}, entities: {} };

test('the report card in the integration is the one built from the source', () => {
  const built = require('node:child_process').execFileSync(process.execPath, ['-e', `
    const fs = require('fs'), out = []; fs.writeFileSync = (p, d) => { out.push(String(d)); }; fs.copyFileSync = () => {}; fs.mkdirSync = () => {};
    const log = console.log; console.log = () => {}; require('./build.js'); process.stdout.write(out[0]);`], { cwd: path.join(__dirname, '..'), maxBuffer: 1e8 }).toString();
  const lf = s => s.replace(/\r\n/g, '\n').trimEnd();
  assert.ok(lf(built) === lf(fs.readFileSync(path.join(dir, 'homeems-ev-report-card.js'), 'utf8')), 'run: node frontend_src/build.js');
});

test('the store: the plan is kept when the answer leaves it out, and live values are no new plan', async () => {
  const asked = [];
  let answer = plan();
  const h = { callWS: async m => { asked.push(m); return JSON.parse(JSON.stringify(answer)); } };
  let draws = 0;
  const l = () => { draws++; };
  Store.listeners.add(l);
  await Store.fetch(h, 'a');
  const first = Store.data.a;
  assert.equal(asked[0].have, '');
  answer = plan({ now: T0 + 61000, grid_w: 700 });
  for (const k of ['slots', 'ahead', 'history']) delete answer[k];
  await Store.fetch(h, 'a');
  assert.equal(asked[1].have, 'r1');
  assert.equal(Store.data.a.slots, first.slots);
  assert.equal(Store.data.a._v, first._v);
  assert.equal(draws, 2);
  await Store.fetch(h, 'a'); // the same again: nothing to draw
  assert.equal(draws, 2);
  answer = Object.assign({}, answer, { battery: Object.assign({}, plan().battery, { mode: 'charge' }) });
  await Store.fetch(h, 'a');
  assert.notEqual(Store.data.a._v, first._v);
  Store.listeners.delete(l);
});

test('the store: an integration from before this file still answers', async () => {
  const asked = [], p = plan();
  delete p.rev;
  const h = { callWS: async m => { asked.push(m); if ('have' in m) throw { code: 'invalid_format' }; return p; } };
  await Store.fetch(h, 'old');
  await new Promise(r => setTimeout(r, 5));
  assert.equal(asked.length, 2);
  assert.equal(Store.data.old.slots.length, 96);
  Store.noHave = false;
});

test('one failing card does not stop the others', () => {
  const err = console.error;
  console.error = () => {};
  let ok = 0;
  const bad = () => { throw new Error('x'); }, good = () => { ok++; };
  Store.listeners.add(bad); Store.listeners.add(good);
  Store.emit();
  Store.listeners.delete(bad); Store.listeners.delete(good);
  console.error = err;
  assert.equal(ok, 1);
});

const lite = (tag, config, data) => {
  const c = Object.create(cards[tag].prototype);
  c._hass = hass; c._config = config;
  return c._values(data, new (Store.Fmt)(hass, data));
};

test('the light cards: the values they show', () => {
  const v = lite('homeems-lite-card', {}, plan({ chargers: [{ id: 'c', name: 'Car', connected: true, soc: 40, goal_soc: 80, power_w: 7200 }] }));
  assert.deepEqual(v.tiles.map(t => [t.id, t.value]), [['solar', '1.2 kW'], ['house', '600 W'], ['grid', '400 W'], ['battery', '55%'], ['car0', '40%']]);
  assert.equal(v.tiles[4].mark, 80);
  assert.equal(v.price.bars.length, 24);
  assert.match(v.price.sub, /02:00 PM|14:00/); // the cheapest hour, in Home Assistant's time zone
  assert.equal(v.next.length, 1);
  // only what was chosen, and no solar tile without panels
  assert.deepEqual(lite('homeems-lite-card', { parts: ['grid', 'solar'] }, plan({ live: { has_solar: false, house_w: 1, grid_w: -900 } })).tiles.map(t => t.id), ['grid']);
  assert.equal(lite('homeems-lite-price-card', {}, plan()).tiles.length, 0);
  assert.equal(lite('homeems-lite-power-card', {}, plan()).price, null);
  // without prices or a battery: no error
  const bare = lite('homeems-lite-card', {}, plan({ battery: null, slots: [], import_price: null }));
  assert.equal(bare.price, null);
});

test('days start in the time zone of Home Assistant, also around a clock change', () => {
  const f = new (Store.Fmt)(hass, {});
  assert.equal(f.midnight(Date.UTC(2026, 11, 24, 8)), Date.UTC(2026, 11, 23, 23));
  assert.equal(f.midnight(Date.UTC(2026, 2, 29, 10)), Date.UTC(2026, 2, 28, 23)); // 23 hours long
  assert.equal(f.midnight(Date.UTC(2026, 9, 25, 12)), Date.UTC(2026, 9, 24, 22)); // 25 hours long
  assert.equal(f.yesterday(Date.UTC(2026, 9, 26, 0)), '2026-10-25');
  assert.equal(f.local(Date.UTC(2026, 11, 24, 8, 15)), '2026-12-24T09:15');
  assert.equal(f.hour(Date.UTC(2026, 11, 24, 23)), '00');
});

test('a device only on surplus: every level and reason has its text in both languages', () => {
  const src = fs.readFileSync(path.join(__dirname, '../../custom_components/homeems/frontend/homeems-cards.js'), 'utf8');
  for (const k of ['l_free', 'l_surplus', 'lr_other_mode', 'lr_min_on_time']) assert.equal(src.split(k + ': ').length - 1, 2, k);
});
