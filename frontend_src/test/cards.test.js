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

const build = (root, ...args) => require('node:child_process').spawnSync(process.execPath, [path.join(root, 'frontend_src/build.js'), ...args], { encoding: 'utf8' });

test('the report card in the integration is the one built from the source', () => {
  const r = build(path.join(__dirname, '../..'), '--check');
  assert.equal(r.status, 0, r.stderr);
  // a report says which version made it
  const { version } = JSON.parse(fs.readFileSync(path.join(dir, '../manifest.json'), 'utf8'));
  assert.equal(fs.readFileSync(path.join(dir, 'homeems-ev-report-card.js'), 'utf8').match(/CARD_VERSION = '([^']*)'/)[1], version);
});

test('why an appliance was not started is a sentence in both languages', () => {
  const py = f => fs.readFileSync(path.join(dir, '..', f), 'utf8');
  const codes = new Set([...py('parts/loads.py').matchAll(/mark_not_sent\(job, "(\w+)"\)/g)].map(m => m[1]));
  assert.ok(codes.size >= 3);
  const cards = fs.readFileSync(path.join(dir, 'homeems-cards.js'), 'utf8');
  for (const c of codes) assert.equal(cards.split(`am_${c}: '`).length - 1, 2, c);
});

test('the build only writes the report card when asked to', t => {
  const root = fs.mkdtempSync(path.join(require('node:os').tmpdir(), 'homeems-build-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const repo = path.join(__dirname, '../..'), out = path.join(root, 'custom_components/homeems');
  fs.cpSync(path.join(repo, 'frontend_src/src'), path.join(root, 'frontend_src/src'), { recursive: true });
  fs.copyFileSync(path.join(repo, 'frontend_src/build.js'), path.join(root, 'frontend_src/build.js'));
  fs.mkdirSync(path.join(out, 'frontend'), { recursive: true });
  fs.copyFileSync(path.join(dir, '../manifest.json'), path.join(out, 'manifest.json'));
  const file = path.join(out, 'frontend/homeems-ev-report-card.js');
  fs.writeFileSync(file, 'old');
  assert.equal(build(root, '--help').status, 2);
  assert.equal(build(root, '--check').status, 1);
  assert.equal(fs.readFileSync(file, 'utf8'), 'old');
  assert.equal(build(root).status, 0);
  fs.writeFileSync(file, fs.readFileSync(file, 'utf8').replace(/\r?\n/g, '\r\n')); // as git checks it out on Windows
  assert.equal(build(root, '--check').status, 0);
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
  for (const k of ['l_free', 'l_surplus', 'lr_other_mode', 'lr_min_on_time', 'lr_no_room']) assert.equal(src.split(k + ': ').length - 1, 2, k);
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

/* ---- the charger cards, the devices and the dialogs ---- */
const bare = (tag, h = hass, extra = {}) => Object.assign(new cards[tag](), { style: {}, _hass: h, _config: {}, rerender() { this.drawn = (this.drawn || 0) + 1; } }, extra);
const rootWith = (query, ...found) => ({ querySelectorAll: q => q === query ? found : [], querySelector: () => null, getElementById: () => null });

test('the state of charge dialog: Enter saves from the number, on a button it does what the button says', () => {
  const doc = { createElement: document.createElement, body: document.body, querySelectorAll: document.querySelectorAll, addEventListener: document.addEventListener, removeEventListener: document.removeEventListener };
  const open = () => {
    const parts = {}, part = k => parts[k] = parts[k] || Object.assign(el(''), { tagName: /cancel|save/.test(k) ? 'BUTTON' : 'INPUT', focus() {}, select() {} });
    const root = { getElementById: part, querySelector: part, querySelectorAll: () => [], activeElement: null }, sent = [];
    let key = null;
    Object.assign(document, { createElement: () => ({ attachShadow: () => root, remove() {} }), body: { appendChild() {} }, querySelectorAll: () => [],
      addEventListener: (k, fn) => { if (k === 'keydown') key = fn; }, removeEventListener() {} });
    const c = bare('homeems-charger-card', { ...hass, callService: async (...a) => { sent.push(a); }, callWS: async () => plan() }, { hover() {} });
    const b = Object.assign(el(), { dataset: { act: 'socdlg|number.soc||Car' }, tagName: 'BUTTON', classList: { contains: () => false } });
    c.shadowRoot = rootWith('[data-act]', b);
    cardWithActions(c).afterRender.call(c, plan(), new Store.Fmt(hass, plan()));
    b.fire('click');
    const enter = on => { root.activeElement = on; let own = true; key({ key: 'Enter', preventDefault() { own = false; } }); return own; };
    return { part, sent, enter };
  };
  try {
    const a = open();
    assert.equal(a.enter(a.part('.cancel')), true); // the button's own click goes on
    assert.deepEqual(a.sent, []);
    a.enter(a.part('num'));
    assert.deepEqual(a.sent, [['number', 'set_value', { entity_id: 'number.soc', value: 50 }]]);
    const b = open(); // clicked beside the fields: nothing has the focus
    b.enter(null);
    assert.equal(b.sent.length, 1);
  } finally { Object.assign(document, doc); }
});

test('a charger without a power reading: the speed is unknown, and it charges while it is given current', () => {
  const c = { id: 'c', name: 'Car', connected: true, mode: 'smart', reason: 'planned', soc: null, target_soc: 80, power_w: null, current_a: 16, min_current_a: 6, session_kwh: 1 };
  const show = (extra, more = {}) => {
    const d = plan({ battery: null, chargers: [{ ...c, ...extra }], ...more }), f = new Store.Fmt(hass, d);
    const [full, compact] = ['homeems-charger-card', 'homeems-charger-compact-card'].map(t => bare(t).body(d, f));
    return { full, state: full.match(/<h3>(.*?)<\/h3>/)[1], compact: compact.match(/class="pl".*?<span>(.*?)<\/span>/)[1], lite: lite('homeems-lite-card', {}, d).tiles.find(t => t.id === 'car0').sub };
  };
  const on = show({});
  assert.deepEqual([on.state, on.compact, on.lite], ['Charging', 'Charging', 'charging']);
  assert.doesNotMatch(on.full, />0 kW</);
  assert.match(show({ power_w: 11000 }).compact, /^Charging · 11 kW$/);
  assert.match(show({ power_w: 0 }).full, />0 kW</); // measured: nothing
  // the current is what HomeEMS gives, no measurement: not when the car is known to take nothing, or nothing is sent
  for (const [extra, more] of [[{ current_a: 0 }], [{ reason: 'car_full' }], [{ starting: true }], [{}, { active: false }], [{ paused: true }]]) {
    const x = show(extra, more);
    assert.notEqual(x.state, 'Charging', JSON.stringify(extra));
    assert.doesNotMatch(x.full, />0 kW</);
  }
});

test('the full-screen charging plan: the cost per quarter adds up to the cost of the plan', () => {
  const c = { id: 'c', name: 'Car', connected: true, mode: 'solar', soc: 40, capacity_kwh: 60, target_soc: 80, power_w: 7000, planned_cost: 0.36, planned_kwh: 7 };
  const table = (now, slotsNow, extra = {}, more = {}) => {
    const d = plan({ now, slots: slotsNow, chargers: [{ ...c, ...extra }], ...more }), el = bare('homeems-charger-card', hass, { _full: true });
    Object.defineProperty(el, 'clientWidth', { value: 600 });
    return [...el.body(d, new Store.Fmt(hass, d)).matchAll(/<td class="n">([^<]*)<\/td><\/tr>/g)].map(m => m[1]);
  };
  // 7 kW on 9 kW of sun: the import price of that quarter says nothing about what it costs
  const sunny = slots.map((s, i) => i < 4 ? { ...s, ip: 0.3, ep: 0.05, solar: 9000, house: 300, loads: { c: 7000 }, cost: { c: 0.09 } } : s);
  assert.deepEqual(table(T0, sunny), ['€0.09', '€0.09', '€0.09', '€0.09']);
  assert.equal(table(T0 + 5 * 60000, sunny)[0], '€0.06'); // the rest of the quarter under way
  // an integration from before this file does not tell: at the import price, as the total then is
  assert.equal(table(T0, sunny.map(({ cost, ...s }) => s))[0], '€0.53');
  // what was charged: the sun at what selling it would have brought, the battery at what was paid for it
  const h = (i, x) => ({ s: T0 - (4 - i) * H / 4, e: T0 - (3 - i) * H / 4, ip: 0.3, ep: 0.04, loads: { c: 8000 }, evsoc: { c: 40 }, bat: 0, ...x });
  const history = [h(0, { grid: -500 }), h(1, { grid: 9000 }), h(2, { grid: 4000 }), h(3, { grid: 0, bat: -8000 })];
  const bat = { ...plan().battery, charge_cost: 0.2 };
  assert.deepEqual(table(T0, slots, { session_start: T0 - H, session_kwh: 8 }, { history, battery: bat }), ['€0.08', '€0.60', '€0.34', '€0.40']);
  // two cars at once share what comes from the grid
  const two = [h(0, { grid: 8000, loads: { c: 8000, e: 8000 } })];
  const other = { id: 'e', name: 'Other', connected: true };
  assert.deepEqual(table(T0 - 0.75 * H, [], { session_start: T0 - H, session_kwh: 2 }, { history: two, battery: null, chargers: [{ ...c, session_start: T0 - H, session_kwh: 2 }, other] }), ['€0.34']);
});

test('looking back: an answer belongs to the question it was asked for', async () => {
  let answer;
  const c = bare('homeems-backtest-card', { ...hass, callWS: () => new Promise(r => { answer = r; }) }, { _ask: { contract: 'fixed', battery: 'current', price: 0.3 } });
  const field = (k, tagName, value) => Object.assign(el(value), { dataset: { k }, tagName, type: tagName === 'SELECT' ? 'select-one' : 'number' });
  let shown = false; // the result on the page, apart from the drawing: a card with a focused field is not drawn again
  const change = (...x) => {
    const i = Object.assign(field(...x), { blur() { this.left = true; } }), res = { remove() { shown = false; } };
    c.shadowRoot = { ...rootWith('[data-k]', i), getElementById: id => id === 'btres' ? res : null };
    c.afterRender(plan(), new Store.Fmt(hass, plan()));
    i.fire('change');
    return i;
  };
  const first = c._go();
  change('contract', 'SELECT', 'day_night');
  answer({ saves: 100 });
  await first;
  assert.equal(c._res || null, null);
  assert.equal(c._run, false);
  // asked again and left alone: shown, until something of the question changes
  for (const x of [['price', 'INPUT', '0.9'], ['net_metering', 'SELECT', '1']]) {
    const again = c._go();
    answer({ error: 'busy', saves: 100 });
    await again;
    assert.equal(c._res.saves, 100);
    assert.match(c.body(plan({ extras: { lookback: true } }), new Store.Fmt(hass, plan())), /<div id="btres">.+<\/div>$/s);
    shown = true;
    const drawn = c.drawn, i = change(...x);
    assert.equal(c._res, null, x[0]);
    assert.equal(shown, false);
    // a number is left by a click on the button: the card is not rebuilt under that click. A choice may ask for other
    // fields: drawn at once, which waits as long as the choice has the focus
    assert.deepEqual([c.drawn - drawn, !!i.left], x[1] === 'SELECT' ? [1, true] : [0, false]);
  }
});

test('a notification switch that is refused goes back to what it was, with the error beside it', async () => {
  const c = bare('homeems-charger-card', { ...hass, callWS: async () => { throw { code: 'no_person', message: 'no person' }; } }, { _render() {}, _afterTrips() {}, _ntAt: Date.now(), _ntSig: 'x' });
  c._ntSet({ me: 'p', events: ['start', 'done'], chargers: [{ id: 'c', tags: [{ tag: 'a', linked: false, mine: null }, { tag: 'b', linked: true, mine: ['done'] }] }] });
  const before = JSON.stringify(c._nt), d = plan({ chargers: [{ id: 'c', name: 'Car' }] });
  for (const quick of [['link|a|1'], ['pref|b|start'], ['link|a|1', 'pref|b|start']]) { // also two before the first answer
    for (const nt of quick) {
      const b = Object.assign(el(), { dataset: { nt } });
      c.shadowRoot = rootWith('[data-nt]', b);
      c.afterRender(d, new Store.Fmt(hass, d));
      b.fire('click');
    }
    assert.notEqual(JSON.stringify(c._nt), before); // shown at once
    await new Promise(r => setTimeout(r, 2));
    assert.equal(JSON.stringify(c._nt), before);
    assert.equal(c._ntErr, 'no person');
  }
});

test('the 12 or 24-hour clock chosen in Home Assistant goes before that of the language', () => {
  const at = (language, time_format) => new Store.Fmt({ ...hass, locale: { language, time_format } }, {});
  const t = Date.UTC(2026, 11, 24, 14, 5);
  assert.equal(at('en', '24').time(t), '15:05');
  assert.match(at('nl', '12').time(t), /^0?3:05/);
  for (const own of ['language', 'system', undefined]) {
    assert.match(at('en', own).time(t), /03:05\sPM/);
    assert.equal(at('nl', own).time(t), '15:05');
  }
  assert.equal(at('en', '12').hm(t), '15:05'); // the time fields keep HH:MM
  assert.equal(at('en', '24').time(Date.UTC(2026, 11, 24, 23, 30)), '00:30');
  assert.notEqual(at('en', '24').key, at('en', '12').key); // what is drawn is drawn again
  assert.equal(at('en', '24')._timeS.format(new Date(t)), '15:05:00'); // the log of the debug card
});

test('the price axis in another currency: every line has its own number', () => {
  const draw = (lo, hi, currency) => {
    const d = plan({ currency, slots: slots.map((s, i) => ({ ...s, ip: lo + (hi - lo) * (i % 16) / 15, ep: 0.05, bat: 0, grid: 0, soc: 50 })) });
    const svg = { setAttribute() {}, style: {}, _zoomWired: true, addEventListener() {}, getBoundingClientRect: () => ({}), querySelectorAll: () => [], querySelector: () => null };
    const c = bare('homeems-plan-card', { ...hass, callWS: async () => [] });
    Object.defineProperty(c, 'clientWidth', { value: 800 });
    c.shadowRoot = { getElementById: () => svg, querySelector: () => null, querySelectorAll: () => [] };
    try { c._draw(d, new Store.Fmt({ ...hass, config: { ...hass.config, currency } }, d)); } catch (e) { if (!svg.innerHTML) throw e; }
    const [head, ...rest] = String(svg.innerHTML).split(/<text[^>]*>(?=Power|House)/);
    const from = head.indexOf('/kWh)');
    return { ticks: [...head.slice(from).matchAll(/text-anchor="end"[^>]*>(-?[\d.]+)</g)].map(m => m[1]), legend: (head.match(/Export price[^<]*/) || [''])[0], rest };
  };
  const usd = draw(0.15, 0.3, 'USD');
  assert.deepEqual(usd.ticks.slice(0, 4), ['0.15', '0.2', '0.25', '0.3']);
  assert.match(usd.legend, /0\.05/);
  const flat = draw(0.2, 0.205, 'USD').ticks;
  assert.ok(flat.length > 1 && new Set(flat).size === flat.length, flat.join());
  assert.deepEqual(draw(0.15, 0.3, 'EUR').ticks.slice(0, 4), ['15', '20', '25', '30']);
  const cents = draw(0.1, 0.1, 'EUR').ticks; // lines half a cent apart
  assert.deepEqual(cents.slice(0, 5), ['9', '9.5', '10', '10.5', '11']);
});

test('a device that does not answer is not shown as off', () => {
  const d = plan({ loads: [null, false, true].map((on, i) => ({ id: 'l' + i, name: 'Boiler', kind: 'boiler', on, enabled: true, level: 'off' })), battery: null });
  assert.deepEqual([...bare('homeems-devices-card').body(d, new Store.Fmt(hass, d)).matchAll(/class="big"><span class="v">(.*?)</g)].map(m => m[1]), ['—', 'Off', 'on']);
});

test('every switch and every − / + says what it is for, and a switch whether it is on', () => {
  const d = plan({ extras: {}, tuning: { state: 'learning', enabled: true, loads: {} }, hybrids: [{ id: 'y', name: 'Heat pump', enabled: false, source: 'gas', hours: [] }],
    battery: { ...plan().battery, trading: true, trade_margin: 0.02, trade_reserve: 20 },
    loads: [{ id: 'l', name: 'Boiler', kind: 'boiler', on: true, enabled: true, level: 'on', daily: true, daily_hours: 4, run_today_h: 1 }], appliances: [{ id: 'a', name: 'Washer', status: 'idle' }],
    chargers: [{ id: 'c', name: 'Car', mode: 'smart', connected: true, soc: 40, target_soc: 80, min_soc: 20 }],
    entities: { hub: { self_tuning: 'switch.t' }, l: { load_control: 'switch.l', load_daily_hours: 'number.l' }, y: { load_control: 'switch.y' }, a: { appliance_auto_schedule: 'switch.a' }, b: { battery_trading: 'switch.b', battery_trade_margin: 'number.m', battery_trade_reserve: 'number.r' },
      c: { ev_target_soc: 'number.c', ev_min_soc: 'number.p' } } });
  const nt = { me: 'p', name: 'P', events: ['start'], chargers: [{ id: 'c', tags: [{ tag: 'blue', linked: true, mine: [] }] }] };
  const h = { ...hass, states: { 'switch.a': { state: 'on', attributes: {} } } };
  let switches = 0, steps = 0;
  for (const tag of ['homeems-devices-card', 'homeems-appliance-card', 'homeems-charger-card', 'homeems-charger-compact-card', 'homeems-battery-card']) {
    const html = bare(tag, h, { _nt: nt }).body(d, new Store.Fmt(h, d));
    for (const [b] of html.matchAll(/<button class="tg[^>]*>/g)) { switches++; assert.match(b, /aria-label="[^"]+"/, `${tag} ${b}`); assert.match(b, /aria-pressed="(true|false)"/, `${tag} ${b}`); }
    for (const [b] of html.matchAll(/<span class="step"[^>]*>/g)) { steps++; assert.match(b, /role="group" aria-label="[^"]+"/, `${tag} ${b}`); }
  }
  assert.ok(switches >= 8 && steps >= 6, `${switches} ${steps}`);
  // two devices on one page: whose switch it is
  const names = [...bare('homeems-devices-card', h).body(d, new Store.Fmt(h, d)).matchAll(/<button class="tg[^>]*aria-label="([^"]+)"/g)].map(m => m[1]);
  assert.ok(names.some(n => n.includes('Boiler')) && names.some(n => n.includes('Heat pump')) && names.some(n => n.includes('Washer')), names.join());
});

test('a browser that keeps nothing: the plan and schedule are drawn, and the panel can change tabs', () => {
  const was = global.localStorage, no = () => { throw new Error('SecurityError'); }, { history, scrollTo } = window;
  global.localStorage = { getItem: no, setItem: no };
  Object.assign(window, { history: { state: null, replaceState() {} }, scrollTo() {} });
  try {
    for (const tag of ['homeems-plan-card', 'homeems-schedule-card']) assert.equal(typeof bare(tag).extraKey(), 'string');
    const p = Object.create(cards['homeems-panel'].prototype);
    let drawn = 0;
    Object.defineProperty(p, '_update', { value: () => { drawn++; } });
    assert.equal(p._tab, 'overview');
    p._go('settings');
    assert.equal(drawn, 1);
  } finally { global.localStorage = was; Object.assign(window, { history, scrollTo }); }
});

test('saving the efficiency table: a failure that is not about the table says what it is', async () => {
  const f = new Store.Fmt(hass, plan()), save = async err => { const c = bare('homeems-efficiency-card', { ...hass, callWS: async () => { throw err; } }); await c._saveTable([[100, 80]], f); return c._tblMsg; };
  const lost = await save({ code: 'not_found', message: 'No loaded HomeEMS entry' });
  assert.deepEqual([lost.bad, lost.text], [true, 'Not saved: No loaded HomeEMS entry']);
  assert.equal((await save({ code: 'invalid_format', message: 'x' })).text, f.s('em_tbl_bad'));
});

test('the efficiency test asks for as many powers as it will test', () => {
  const asked = [], ask = window.confirm;
  window.confirm = m => { asked.push(m); return false; };
  try {
    for (const [lang, w] of [['en', 5000], ['en', 2500], ['en', 830], ['nl', 5000]]) {
      const h = { ...hass, language: lang, locale: { language: lang } };
      const d = plan({ active: true, entities: { b: { battery_efficiency_test: 'switch.t' } } });
      Object.assign(d.battery, { capacity_kwh: 5, efficiency: { mode: 'roundtrip', max_charge_w: w, max_discharge_w: w, points: [], test_pct: 10 } });
      const c = bare('homeems-efficiency-card', h, { _config: { details: true } }), html = c.body(d, new Store.Fmt(h, d)), [, attrs] = html.match(/<button([^>]*data-test="switch\.t"[^>]*)>/);
      const b = Object.assign(el(), { dataset: Object.fromEntries([...attrs.matchAll(/data-(\w+)="([^"]*)"/g)].map(m => [m[1], m[2]])) });
      c.shadowRoot = rootWith('button[data-test]', b);
      c.afterRender(d, new Store.Fmt(h, d));
      b.fire('click');
    }
  } finally { window.confirm = ask; }
  assert.match(asked[0], /at 5 powers/);
  assert.match(asked[1], /at 4 powers/);
  assert.match(asked[2], /at 3 powers/); // 800 and 830 W are one test
  assert.match(asked[3], /op 5 vermogens/);
});
