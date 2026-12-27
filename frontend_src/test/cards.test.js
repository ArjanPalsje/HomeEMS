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

// why, looking back and the smart functions: drawn in both languages without a text missing
const smart = { reserve: { mode: 'by_part', pct: 20, learned: true, parts: [5, 10, 15, 30] }, decisions: true, lookback: true, dynamic: true,
  peak: { floor_w: 2500, limit_w: 3900, peak_w: 3900, quarter_w: 900, helping_w: 400, raised: true, months: [{ m: '2026-11', w: 3000 }, { m: '2026-12', w: 3900 }] },
  co2: { mode: 'mix', now_g: 300, plan_g: 200, mean_g: 260, source: 'forecast' },
  weather: { mode: 'entities', used: true, gain: 0.1, days: 50, need_days: 21, heat_base: 15, heat_kwh_per_k: 0.4, cool_kwh_per_k: 0.2, error: 'x', outdoor: 4 },
  models: { h: { ready: true, rate: 1.2, drift: -0.4, off_seen: 5, on_seen: 5, need: 4 } },
  watch: { nights: Array.from({ length: 20 }, (_, i) => ['2026-12-' + String(i + 1).padStart(2, '0'), 100 + i]), standby: { more_w: 90, since: '2026-12-18' }, devices: [{ name: 'Fridge', kwh: 2, before: 1 }] } };
const card = (tag, lang, extra, set) => {
  const el = new cards[tag](), h = { ...hass, language: lang, locale: { language: lang }, callWS: async () => ({}) }, d = plan({ extras: smart, loads: [{ id: 'h', name: 'Room', kind: 'heating', temps: [[1, 19], [2, 21]] }], ...extra });
  el.style = {}; el._hass = h; el._config = {}; el.rerender = () => {}; Object.assign(el, set);
  return el.body(d, new Store.Fmt(h, d));
};
const RAW = />\s*(?:wy|bt|sm|r|c|l|lr|a|mt)_[a-z_]+/; // a key instead of its text
for (const lang of ['en', 'nl']) {
  test(`smart functions, why and looking back (${lang})`, () => {
    const all = card('homeems-smart-card', lang);
    assert.doesNotMatch(all, RAW); assert.doesNotMatch(all, /undefined|NaN|\{\w\}/);
    assert.equal((all.match(/class="smi"/g) || []).length, 6);
    assert.match(card('homeems-smart-card', lang, { extras: {} }), /class="s"/);
    const line = (kind, act, reason, v) => ({ t: T0, end: T0 + 1000, dev: kind === 'load' ? 'h' : kind, kind, act, reason, name: 'N', v: v || {} });
    const items = [line('battery', 'discharge', 'peak_guard', { w: -900, soc: 50, price: 0.3 }), line('charger', 'wait', 'hard_limit', { goal: 80, next: T0 / 1000 }), line('charger', 'away', null),
      line('load', 'boost', null, { target: 21 }), line('load', 'eco', null), line('solar', 'limited', null), ...['idle', 'waiting', 'starting', 'running', 'done', 'uncertain', 'expired', 'failed', 'cancelled'].map(s => line('appliance', s, null, { start: T0 / 1000 }))];
    const why = card('homeems-why-card', lang, {}, { _log: { items, day: 'today' }, _asked: 'today' + Math.floor((T0 + 60000) / 60000), _all: true });
    assert.doesNotMatch(why, RAW); assert.doesNotMatch(why, /undefined|NaN|\{\w\}/);
    assert.equal((why.match(/<li /g) || []).length, items.length);
    const res = { days: 40, first: '2026-11-01', last: '2026-12-10', base: { cost: 50 }, alt: { cost: 40, fixed: 5 }, measured: 52, saves: 5, year: 45, year_low: 20, year_high: 70, seasons: false };
    for (const [ask, out] of [[{ contract: 'fixed' }, res], [{ contract: 'day_night', battery: 'custom' }, { ...res, saves: -5, year: -45 }], [{ contract: 'dynamic' }, { ...res, saves: 0 }],
      ...['too_few_days', 'no_hourly_prices', 'battery_size', 'busy', 'x'].map(error => [{ contract: 'current' }, { error, days: 1, need: 3 }])]) {
      const html = card('homeems-backtest-card', lang, {}, { _ask: { battery: 'current', price: 0.2, low: 0.18, low_start: '23:00', low_end: '07:00', ...ask }, _res: out, _fold: (k, t, x) => t + x });
      assert.doesNotMatch(html, RAW); assert.doesNotMatch(html, /undefined|NaN|\{\w\}/);
    }
  });
}
test('off: the cards are not there; the question of looking back holds only what was chosen', () => {
  for (const tag of ['homeems-why-card', 'homeems-backtest-card']) assert.equal(card(tag, 'en', { extras: {} }), '');
  const el = new cards['homeems-backtest-card'](); el._config = {};
  el._ask = { contract: 'fixed', battery: 'none', price: '0.21', low: 0.1, export: '', net_metering: '', add: 1, fixed_year: '12', days: '30', capacity_kwh: 9 };
  assert.deepEqual(el._msg(), { type: 'homeems/backtest', contract: 'fixed', battery: 'none', days: 30, price: 0.21, fixed_year: 12 });
  el._ask = { contract: 'current', battery: 'custom', capacity_kwh: '10', power_w: 3000, trading: true, days: 365, price: 1 };
  assert.deepEqual(el._msg(), { type: 'homeems/backtest', contract: 'current', battery: 'custom', days: 365, capacity_kwh: 10, power_w: 3000, trading: true });
});

test('an update that fails: the cards keep what they show for a while, only a lasting failure is told', async () => {
  let fail = false;
  const h = { callWS: async () => { if (fail) throw { code: 'not_found' }; return JSON.parse(JSON.stringify(plan())); } };
  await Store.fetch(h, 'gone');
  const shown = Store.data.gone;
  fail = true;
  await Store.fetch(h, 'gone');
  assert.equal(Store.data.gone, shown);
  Store.failed.gone -= Store.KEEP_MS + 1;
  await Store.fetch(h, 'gone');
  assert.equal(Store.data.gone.error, 'not_found');
  fail = false;
  await Store.fetch(h, 'gone');
  assert.ok(Store.data.gone.slots && !Store.failed.gone);
  // nothing shown yet: told at once
  fail = true;
  await Store.fetch(h, 'never');
  assert.equal(Store.data.never.error, 'not_found');
});
