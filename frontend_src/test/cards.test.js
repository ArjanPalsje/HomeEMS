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

test('B-20: the hours on the day of a clock change stand where the clock shows them', () => {
  const f = new (Store.Fmt)(hass, {}), at = (m, h) => f.local(f.atHour(m, h));
  const spring = Date.UTC(2026, 2, 28, 23), autumn = Date.UTC(2026, 9, 24, 22), plain = Date.UTC(2026, 11, 23, 23);
  for (const [m, day, next] of [[spring, '2026-03-29', '2026-03-30'], [autumn, '2026-10-25', '2026-10-26'], [plain, '2026-12-24', '2026-12-25']]) {
    for (const h of [0, 3, 6, 12, 18, 21, 23]) assert.equal(at(m, h), `${day}T${String(h).padStart(2, '0')}:00`);
    assert.equal(at(m, 24), `${next}T00:00`);
  }
  assert.deepEqual([spring, autumn, plain].map(m => f.hoursOf(m).map(x => x.length).filter(n => n !== 1)), [[0], [2], []]);
  assert.equal(f.hoursOf(spring)[2].length, 0);
  assert.equal(f.hoursOf(autumn)[2].length, 2);
});

test('B-17: the charger cards show the same cost, that of the plan', () => {
  const c = { id: 'c', name: 'Car', connected: true, mode: 'smart', planned_kwh: 8, soc: 40, target_soc: 80 };
  const money = extra => ['homeems-charger-card', 'homeems-charger-compact-card'].filter(t => cards[t]).map(tag => {
    const el = new cards[tag](), d = plan({ now: T0 + 450000, chargers: [{ ...c, ...extra }], slots: slots.map((s, i) => ({ ...s, loads: i < 4 ? { c: 8000 } : {} })) });
    Object.assign(el, { style: {}, _hass: hass, _config: {}, rerender() {} });
    return el.body(d, new Store.Fmt(hass, d));
  });
  const all = money({ planned_cost: 1.37 });
  assert.equal(all.length, 2, Object.keys(cards).join());
  for (const html of all) assert.match(html, /€1\.37/);
  for (const html of money({})) assert.match(html, /€1\.40/); // 7 of the 8 kWh are still to come, at 0.20
});

test('B-21: values that move while charging are no new plan', async () => {
  const car = { id: 'c', soc: 40, session_kwh: 1, session_cost: 0.2, session_solar_kwh: 0, needed_kwh: 5, mode: 'smart' };
  let answer = plan({ chargers: [car] });
  const h = { callWS: async () => JSON.parse(JSON.stringify(answer)) };
  await Store.fetch(h, 'b21');
  const v = Store.data.b21._v;
  answer = plan({ chargers: [{ ...car, soc: 40.1, session_cost: 0.21, session_solar_kwh: 0.1, needed_kwh: 4.9 }] });
  await Store.fetch(h, 'b21');
  assert.equal(Store.data.b21._v, v);
  answer = plan({ chargers: [{ ...car, mode: 'fast' }] });
  await Store.fetch(h, 'b21');
  assert.notEqual(Store.data.b21._v, v);
});

test('B-26: a text with the same value twice, and a failed question in the why card', async () => {
  const f = new (Store.Fmt)(hass, {});
  f.t = { twice: '{n} and {n}: {v}' };
  assert.equal(f.s('twice', { n: 'A', v: '$& 5' }), 'A and A: $& 5');
  const el = new cards['homeems-why-card'](), d = plan({ extras: { decisions: true } });
  Object.assign(el, { style: {}, _hass: { ...hass, callWS: async () => { throw new Error('no'); } }, _config: {}, rerender() {} });
  assert.match(el.body(d, new Store.Fmt(hass, d)), /…/);
  await new Promise(r => setTimeout(r, 5));
  assert.doesNotMatch(el.body(d, new Store.Fmt(hass, d)), />…</);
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
for (const lang of ['en', 'nl']) test(`degrees on the sun, the hot run and gas or electricity on the devices page (${lang})`, () => {
  const h = { id: 'f', name: 'Freezer', kind: 'cooling', thermal: true, enabled: true, sun_only: true, cooling: true, level: 'surplus', offset: 4, found: -18, target: -22, temperature: -19 };
  const lg = { temp: 60, last: null, due: T0 + 86400000, active: false, planned: T0 + 7200000, failed: false, held_min: null, hold_min: 30 }, b = { ...h, id: 'b', kind: 'hot_water', cooling: false, level: 'normal', sun_only: false, legionella: lg };
  const hy = { id: 'y', name: 'Pump', enabled: true, source: 'gas', wanted: 'electricity', gas_price: 1.3, hours: [0, 1, 2].map(i => ({ s: T0 + i * H, e: T0 + (i + 1) * H, src: i ? 'gas' : 'electricity', el: 0.1, gas: 0.14, cop: 3, c: -2 })) };
  const look = (loads, hybrids) => card('homeems-devices-card', lang, { active: true, loads, hybrids, entities: { b: { legionella_now: 'button.b', load_control: 'switch.b' } } });
  const html = look([h, b], [hy]);
  assert.match(html, /4(?:[.,]0)? °C/); assert.match(html, /-18/); assert.match(html, /press\|button\.b/);
  const RAWS = />\s*(?:hy|lg|l|lr|k)_[a-z_]+/;
  const all = [html, look([{ ...b, level: 'legionella', legionella: { ...lg, active: true, held_min: 4 } }], [{ ...hy, source: null, hours: [] }])];
  for (const reason of ['no_setpoint', 'outside_limits', 'is_off']) all.push(look([{ ...h, reason }], []));
  for (const reason of ['cheapest', 'small_difference', 'too_cold', 'no_temperature', 'no_gas_price', 'no_price', 'by_hand', 'waiting_interval', 'unavailable']) all.push(look([], [{ ...hy, reason }]));
  for (const x of all) { assert.doesNotMatch(x, RAWS); assert.doesNotMatch(x, /undefined|NaN|\{\w\}/); }
  assert.doesNotMatch(all[1], /press\|button\.b/); // it is running already
});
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

/* ---- corrections of the review ---- */
const el = value => {
  const on = {};
  return { value, dataset: {}, addEventListener(k, fn) { (on[k] = on[k] || []).push(fn); }, fire(k, ev) { for (const fn of on[k] || []) fn(ev || {}); } };
};

test('a time typed digit by digit is sent once', async () => {
  const sent = [], e = el('');
  window.__homeemsTest.sendWhenDone(e, v => sent.push(v), 30);
  for (const v of ['00:00', '07:00', '07:03', '07:30']) { e.value = v; e.fire('change'); }
  assert.deepEqual(sent, []);
  e.fire('keydown', { key: 'Enter' });
  e.fire('blur');
  assert.deepEqual(sent, ['07:30']);
  e.value = '08:00'; e.fire('change'); // picked with the mouse: no key and no other field
  await new Promise(r => setTimeout(r, 60));
  e.fire('blur');
  assert.deepEqual(sent, ['07:30', '08:00']);
  e.value = ''; e.fire('change'); e.fire('blur');
  assert.equal(sent.length, 2);
});

function cardWithActions(c) { // the class in its line that wires the buttons
  for (let q = Object.getPrototypeOf(c); q; q = Object.getPrototypeOf(q)) if (Object.hasOwn(q, 'afterRender') && /Optim/.test(String(q.afterRender))) return q;
  return null;
}
test('a refused command: the switch shows what it is, and the next click asks the right thing', async () => {
  const { Optim } = window.__homeemsTest;
  const h = { callService: async () => { throw new Error('refused'); }, callWS: async () => plan() };
  Optim.set('switch.x', true);
  assert.equal(await Store.act(h, 'act', 'switch', 'turn_on', { entity_id: 'switch.x' }), false);
  assert.equal(Optim.has('switch.x'), false);
  assert.equal(Optim.pick('switch.x', false), false);
  // through a card: drawn again once it is refused
  const Chargers = Object.values(cards).find(k => k.prototype && cardWithActions(Object.create(k.prototype))), c = new Chargers();
  const b = Object.assign(el(), { dataset: { act: 'toggle|switch.x|false' }, tagName: 'BUTTON', classList: { contains: () => false } });
  let drawn = 0;
  Object.assign(c, { _hass: h, _config: {}, rerender() { drawn++; } });
  c.shadowRoot = { querySelectorAll: q => q === '[data-act]' ? [b] : [], querySelector: () => null };
  cardWithActions(c).afterRender.call(c, plan(), new window.__homeemsTest.Fmt(hass, plan()));
  b.fire('click');
  assert.equal(Optim.has('switch.x'), true);
  await new Promise(r => setTimeout(r, 5));
  assert.equal(Optim.has('switch.x'), false);
  assert.equal(drawn, 2);
});

test('an unknown power is a dash, not a battery or grid at rest', () => {
  const Stats = Object.values(cards).find(c => /class HomeEMSStatsCard/.test(String(c)));
  const { Fmt } = window.__homeemsTest;
  const c = new Stats();
  c.setConfig({});
  c._hass = hass;
  const d = plan({ grid_w: null, live: { solar_w: null, has_solar: true, house_w: null, devices_w: null, grid_w: null, battery_w: null } });
  Object.assign(d.battery, { power_w: null });
  const dash = c.body(d, new Fmt(hass, d)), full = c.body(plan(), new Fmt(hass, plan()));
  assert.equal((dash.match(/—/g) || []).length, 4, dash);
  assert.ok(!/Idle/i.test(dash) && !/—/.test(full));
});

test('every house of the settings can be chosen on the card, has a name in each language and a drawing', () => {
  const read = p => fs.readFileSync(path.join(dir, '..', p), 'utf8');
  const list = [...read('const.py').match(/HOUSE_STYLES = \[([^\]]+)\]/)[1].matchAll(/"(\w+)"/g)].map(m => m[1]);
  assert.deepEqual([...list].sort(), Object.keys(window.__homeemsTest.EXTRA_HOUSES).sort());
  const styles = ['detached', 'semi_detached', 'semi_detached_front', 'terraced', ...list], card = customElements.get('homeems-flow-card');
  assert.deepEqual(card.getConfigForm().schema.find(f => f.name === 'house').selector.select.options.map(o => o.value).sort(), [...styles].sort());
  for (const f of ['strings.json', 'translations/en.json', 'translations/nl.json']) assert.deepEqual(Object.keys(JSON.parse(read(f)).selector.house_style.options).sort(), [...styles].sort(), f);
});

test('with the option on nothing is redrawn while the page scrolls; what was held back is drawn once it stands still', async () => {
  const { Scrolling } = window.__homeemsTest;
  const cls = new Set(), card = { classList: { add: c => cls.add(c), remove: c => cls.delete(c) } };
  let drawn = 0, seen = 0;
  const free = new Set(), other = { _card: { classList: { add: c => free.add(c), remove: () => 0 } }, still: false };
  Store.cards.add(other); // a card without the option goes on
  const c = { _card: card, still: true, _late: true, _render() { drawn++; this._late = false; }, _onSeen() { seen++; } };
  Store.cards.add(c);
  for (let i = 0; i < 8; i++) { Scrolling.seen(); assert.ok(Scrolling.on && cls.has('x-still')); await new Promise(r => setTimeout(r, 60)); }
  assert.equal(drawn + seen, 0); // longer than the rest time, but it kept moving
  await new Promise(r => setTimeout(r, 400));
  assert.ok(!Scrolling.on && !cls.size);
  assert.deepEqual([drawn, seen], [1, 1]);
  assert.equal(free.size, 0);
  Store.cards.delete(c); Store.cards.delete(other);
});

test('a charger that does not answer, or waits for a tag, says so on every card', () => {
  const c = { id: 'c', name: 'Driveway', connected: true, mode: 'smart', reason: 'waiting_for_cheap_slot', soc: 41, target_soc: 80, power_w: 0, session_kwh: 1 };
  const show = (extra, language) => ['homeems-charger-card', 'homeems-charger-compact-card', 'homeems-devices-card', 'homeems-status-card'].filter(t => cards[t]).map(tag => {
    const h = { ...hass, language, locale: { language } }, d = plan({ battery: null, chargers: [{ ...c, ...extra }] }), el = new cards[tag]();
    Object.assign(el, { style: {}, _hass: h, _config: {}, rerender() {} });
    return el.body(d, new Store.Fmt(h, d));
  });
  const off = { offline: true, offline_since: T0 - H, power_w: null, reason: 'unreachable' };
  for (const [extra, language, text] of [[off, 'nl', /[Nn]iet bereikbaar/], [off, 'en', /[Nn]ot reachable/],
    [{ waits_tag: true }, 'nl', /Aangesloten, wachten op tag/], [{ waits_tag: true }, 'en', /Plugged in, waiting for tag/]]) {
    const all = show(extra, language);
    assert.ok(all.length >= 3);
    for (const html of all) { assert.match(html, text); assert.doesNotMatch(html, /Wacht op een goedkoper|Waiting for a cheaper/); }
  }
  assert.doesNotMatch(show(off, 'nl')[0], />0 kW</);
  for (const html of show({}, 'nl')) assert.doesNotMatch(html, /bereikbaar|wachten op tag/);
  for (const html of show({ waits_tag: true, paused: true }, 'nl')) assert.doesNotMatch(html, /wachten op tag/);
});

test('a line turns yellow while the sun gives 80 % or more of its power, and can stay green', () => {
  const Flow = customElements.get('homeems-flow-card'), { Fmt } = window.__homeemsTest, SUN = '#f5c542', GREEN = '#7ee396';
  // the colour per line, in the order they are drawn (the sun's own line left out)
  const count = (live, extra = {}, conf = {}, style = 'detached', c = new Flow()) => {
    c.setConfig({ type: 'x', ...conf }); c._hass = hass;
    const [s, h, e, b] = live, d = plan({ house_style: style, chargers: [{ id: 'c', name: 'Charger', connected: true }], ...extra, live: { solar_w: s, has_solar: true, house_w: h, devices_w: 0, ev_w: e, ev_given_w: 0, battery_w: b, grid_w: h + e + b - s } });
    d.battery.power_w = b; d.chargers[0].power_w = e;
    const on = [...c.body(d, new Fmt(hass, d)).matchAll(/<path d="[^"]*" fill="none" stroke="(#\w+)" stroke-width="1\.7"/g)].map(m => m[1].toLowerCase());
    return `${on.filter(x => x === SUN).length - (s >= 15 ? 1 : 0)} yellow, ${on.filter(x => x === GREEN).length} green`;
  };
  for (const style of ['detached', 'semi_detached', 'semi_detached_front', 'terraced', ...Object.keys(window.__homeemsTest.EXTRA_HOUSES)]) {
    assert.equal(count([5000, 500, 1400, 2000], {}, {}, style), '4 yellow, 0 green', style); // all on the sun, and exporting it
    assert.equal(count([0, 500, 1400, 2000], {}, {}, style), '0 yellow, 4 green', style); // all from the grid
    assert.equal(count([5000, 500, 1400, 2000], { solar_paths: false }, {}, style), '0 yellow, 4 green', style);
  }
  assert.equal(count([5000, 500, 1400, 2000], {}, { green_paths: true }), '0 yellow, 4 green'); // off on this card only
  assert.equal(count([400, 500, 0, 0]), '1 yellow, 1 green'); // 80 % of the house, the rest from the grid
  assert.equal(count([390, 500, 0, 0]), '0 yellow, 2 green');
  assert.equal(count([1000, 500, 1400, 0]), '1 yellow, 2 green'); // the car mostly from the grid
  assert.equal(count([1000, 500, 0, 2000]), '1 yellow, 2 green'); // the battery mostly from the grid
  assert.equal(count([0, 500, 0, -3000]), '0 yellow, 0 green'); // the battery's power sold: blue
  const c = new Flow(); // no flicker around the limit
  assert.deepEqual([400, 380, 370, 390].map(s => count([s, 500, 0, 0], {}, {}, 'detached', c)[0]), ['1', '1', '0', '0']);
});

test('a line turns blue while more than half of its power comes out of the battery, in the colour of the settings', () => {
  const Flow = customElements.get('homeems-flow-card'), { Fmt } = window.__homeemsTest, NAME = { '#f5c542': 'y', '#4aa8ff': 'b', '#7ee396': 'g' };
  // the lines that carry power, in the order they are drawn: sun, house, grid, then the car and the battery
  const lines = ([s, h, e, b], extra = {}, conf = {}, style = 'detached', c = new Flow()) => {
    c.setConfig({ type: 'x', ...conf }); c._hass = hass;
    const d = plan({ house_style: style, chargers: [{ id: 'c', name: 'Charger', connected: true }], ...extra, live: { solar_w: s, has_solar: true, house_w: h, devices_w: 0, ev_w: e, ev_given_w: 0, battery_w: b, grid_w: h + e + b - s } });
    d.battery.power_w = b; d.chargers[0].power_w = e;
    return [...c.body(d, new Fmt(hass, d)).matchAll(/<path d="[^"]*" fill="none" stroke="(#\w+)" stroke-width="1\.7"/g)].map(m => NAME[m[1].toLowerCase()] || m[1]).sort().join('');
  };
  for (const style of ['detached', 'semi_detached', 'semi_detached_front', 'terraced', ...Object.keys(window.__homeemsTest.EXTRA_HOUSES)]) {
    assert.equal(lines([0, 500, 0, -500], {}, {}, style), 'bb', style); // the house on the battery: both lines
    assert.equal(lines([0, 500, 1400, -1900], {}, {}, style), 'bbb', style); // and the car
    assert.equal(lines([0, 500, 0, -500], { battery_paths: false }, {}, style), 'gg', style);
  }
  assert.equal(lines([0, 500, 0, -500], {}, { green_paths: true }), 'gg');
  assert.equal(lines([0, 500, 0, -3000]), 'bbb'); // sold
  assert.equal(lines([0, 500, 0, -260]), 'bbg'); // just over half, the grid gives the rest
  assert.equal(lines([0, 500, 0, -240]), 'bgg'); // just under: only the battery's own line
  assert.equal(lines([0, 500, 0, 2000]), 'ggg'); // charging from the grid
  assert.equal(lines([450, 500, 0, -50]), 'byy'); // the sun first
  assert.equal(lines([200, 500, 0, -300]), 'bby');
  assert.equal(lines([450, 500, 0, -50], { solar_paths: false }), 'bgy'); // the panels' own line keeps the colour of the sun
  assert.equal(lines([200, 500, 0, -300], { line_colors: { sun: '#112233', bat: '#445566' } }), '#112233#445566#445566');
  assert.equal(lines([0, 500, 0, -500], { line_colors: { bat: '"><script>' } }), 'bb'); // nothing but a colour
  const c = new Flow(); // no flicker around the limit
  assert.deepEqual([260, 240, 220, 240].map(b => lines([0, 500, 0, -b], {}, {}, 'detached', c)), ['bbg', 'bbg', 'bgg', 'bgg']);
});
