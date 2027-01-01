'use strict';
// What the cards say and draw for given data (homeems-cards.js), without a browser. Run: node --test test/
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
const dir = path.join(__dirname, '../../custom_components/homeems/');
const source = fs.readFileSync(path.join(dir, 'frontend/homeems-cards.js'), 'utf8').replace(/\r/g, '');
// eslint-disable-next-line no-eval
(0, eval)(source);
const Store = window.__homeemsStore;

const H = 3600000, T0 = Date.UTC(2026, 11, 24, 8, 0); // 09:00 in Amsterdam
const slots = Array.from({ length: 96 }, (_, i) => ({ s: T0 + i * H / 4, e: T0 + (i + 1) * H / 4, ip: 0.2, loads: {} }));
const plan = extra => Object.assign({ now: T0 + 60000, currency: 'EUR', valid: true, status: 'active', import_price: 0.2, grid_w: 400,
  live: { solar_w: 1200, has_solar: true, house_w: 500, devices_w: 100, grid_w: 400, battery_w: -300 }, chargers: [], appliances: [], loads: [], entities: {},
  battery: { id: 'b', name: 'Battery', soc: 55, reason: 'plan_hold', windows: [] }, slots, ahead: [], history: [] }, extra);
const home = (language = 'en', extra = {}) => ({ language, locale: { language }, config: { time_zone: 'Europe/Amsterdam', currency: 'EUR' }, themes: {}, states: {}, entities: {}, ...extra });
const card = (tag, hass = home(), extra = {}) => Object.assign(new cards[tag](), { style: {}, _hass: hass, _config: {}, rerender() { this.drawn = (this.drawn || 0) + 1; } }, extra);
const draw = (c, d) => c.body(d, new Store.Fmt(c._hass, d));
const words = html => html.replace(/<style>.*?<\/style>/gs, '').replace(/<[^>]+>/g, '|').replace(/\s+/g, ' ').replace(/(\| ?)+/g, '|');

/* ---- the power now ---- */
const flow = (live, extra = {}, lang = 'en', conf = {}, hass = {}) => {
  const c = card('homeems-flow-card', home(lang, hass), { _config: conf });
  const html = draw(c, plan({ battery: null, slots: [], ...extra, live: { solar_w: 0, has_solar: true, house_w: 0, devices_w: 0, ev_w: 0, ev_given_w: 0, battery_w: 0, grid_w: 0, ...live } }));
  return Object.assign(html.split('<div class="status">'), { html });
};

test('a car that gives power to the house is named as its source, not the grid', () => {
  const ch = { chargers: [{ id: 'c', name: 'Charger', connected: true, soc: 60, power_w: -3000 }] };
  const [, all] = flow({ house_w: 3000, ev_given_w: 3000 }, ch);
  assert.match(all, /Powered by the car/); assert.match(all, /100% car/); assert.doesNotMatch(all, /grid/);
  assert.match(flow({ house_w: 3000, ev_given_w: 3000 }, ch, 'nl')[1], /Gevoed door de auto.*100% auto/s);
  assert.match(flow({ house_w: 3000, ev_given_w: 1000, grid_w: 2000 }, ch)[1], /67% grid|33% car · 67% grid/);
  const mix = flow({ house_w: 3000, ev_given_w: 1000, grid_w: 500, battery_w: -1500 }, { ...ch, battery: { id: 'b', soc: 50 } })[1];
  assert.match(mix, /50% battery · 33% car · 17% grid/);
});

test('a charger that counts as house use is counted once in where the power comes from', () => {
  const ch = { chargers: [{ id: 'c', name: 'Charger', connected: true, power_w: 7000, in_house: true }] };
  const live = { solar_w: 5000, grid_w: 2500, house_w: 7500, ev_w: 7000, ev_in_house_w: 7000 };
  assert.match(flow(live, ch)[1], /67% solar · 33% grid/);
  // the house's own line is wholly on the sun: the car in it has its own line
  const own = flow({ ...live, solar_w: 500, grid_w: 7000 }, ch).html;
  assert.ok((own.match(/stroke="#f5c542" stroke-width="1\.7"/g) || []).length >= 2, 'the sun and the house');
  // and the total of today follows the number above it
  const h = { s: T0 - H, e: T0, ip: 0.2, grid: 7500, house: 500, solar: 0, bat: 0, loads: { c: 7000 } };
  const house = html => words(html).match(/House\|([\d.]+ k?W)\|([^|]+)/).slice(1);
  assert.deepEqual(house(flow(live, { ...ch, history: [h] })[0]), ['7.5 kW', 'Today 7.5 kWh']);
  assert.deepEqual(house(flow({ ...live, house_w: 500, ev_in_house_w: 0 }, { chargers: [{ ...ch.chargers[0], in_house: false }], history: [h] })[0]).slice(1), ['Today 0.5 kWh']);
});

test('the car plugged in shows whichever charger it hangs on, also while it gives power', () => {
  const a = { id: 'a', name: 'A', connected: false, power_w: 3 }, b = { id: 'b', name: 'B', connected: true, soc: 47, power_w: 0 };
  for (const chargers of [[a, b], [b, a], [{ ...a, power_w: 0 }, { ...b, power_w: -2000 }]])
    assert.match(flow({ house_w: 2000, ev_given_w: chargers.some(c => c.power_w < 0) ? 2000 : 0 }, { chargers })[0], />47%</);
});

test('without a grid measurement the flow card says nothing about the use', () => {
  const none = { grid_w: null };
  for (const [live, extra] of [[{ solar_w: 3000 }, {}], [{ solar_w: 3000, ev_w: 7000 }, { chargers: [{ id: 'c', connected: true, power_w: 7000 }] }]]) {
    const [, s] = flow({ ...live, grid_w: null, house_w: null }, { ...none, ...extra });
    assert.match(s, /No grid measurement/); assert.doesNotMatch(s, /Little use|Powered by|%/);
  }
  assert.match(flow({ house_w: 5 })[1], /Little use right now/);
});

test('the flow card shows a dash for a charger whose power is not known', () => {
  const label = chargers => words(flow({ house_w: 500, grid_w: 500 }, { chargers })[0]).match(/Charger\|([^|]+)/)[1].trim();
  assert.equal(label([{ id: 'c', connected: true, power_w: null }]), '—');
  assert.equal(label([{ id: 'c', connected: true, power_w: null }, { id: 'd', power_w: null }]), '—');
  assert.equal(label([{ id: 'c', connected: true, power_w: 0 }]), '0 W');
  assert.equal(label([{ id: 'c', connected: true, power_w: 0, offline: true }]), '—');
});

test('what the plan has for the battery is only announced while it follows the plan', () => {
  const later = slots.map((s, i) => ({ ...s, bat: i >= 20 && i < 24 ? 2000 : 0, soc: 50, action: i >= 20 && i < 24 ? 'charge_grid' : 'hold' }));
  const windows = [{ s: later[20].s, e: later[23].e, kwh: 2 }];
  const says = (tag, mode) => {
    const d = plan({ battery: { id: 'b', name: 'Battery', soc: 55, reason: 'plan_hold', mode, windows }, slots: later });
    if (tag === 'homeems-lite-card') { const c = card(tag); return c._values(d, new Store.Fmt(c._hass, d)).next.join('|'); }
    return words(draw(card(tag, home(), { _strip: () => '', _tradeRows: () => '' }), d));
  };
  for (const tag of ['homeems-flow-card', 'homeems-battery-card', 'homeems-status-card', 'homeems-lite-card']) {
    for (const mode of ['auto', undefined]) assert.match(says(tag, mode), /harg(?:e|ing) from (?:the )?grid/, `${tag} ${mode}`);
    for (const mode of ['off', 'hold', 'charge', 'zero_grid']) assert.doesNotMatch(says(tag, mode), /harg(?:e|ing) from (?:the )?grid/, `${tag} ${mode}`);
  }
});

test('by day the masks of the moon and of the neighbours stay black', () => {
  const states = { 'weather.x': { state: 'clear-night', attributes: {} } };
  for (const house of ['detached', 'semi_detached']) {
    const { html } = flow({ house_w: 500, grid_w: 500 }, {}, 'en', { house, weather: 'weather.x' }, { states, themes: { darkMode: false } });
    const masks = [...html.matchAll(/<mask.*?<\/mask>|<linearGradient id="hs-dof.*?<\/linearGradient>/gs)].map(m => m[0]).join('');
    assert.match(masks, /moon/);
    assert.deepEqual([...new Set(masks.match(/(?:fill|stop-color)="(?!url)[^"]+"/g).map(x => x.split('"')[1]))].sort(), ['black', 'white'], house);
  }
});

test('a roller shutter that does not answer has no position', () => {
  const conf = { house: 'semi_detached', cover_up1: 'cover.a' }, title = states => flow({}, {}, 'en', conf, { states })[0].match(/data-cover="cover\.a"><title>([^<]*)/)[1];
  for (const state of ['unavailable', 'unknown']) assert.equal(title({ 'cover.a': { state, attributes: { friendly_name: 'Shutter' } } }), 'Shutter: —');
  assert.equal(title({}), 'cover.a: —');
  assert.equal(title({ 'cover.a': { state: 'open', attributes: { friendly_name: 'Shutter' } } }), 'Shutter: 100%');
  assert.equal(title({ 'cover.a': { state: 'closed', attributes: { friendly_name: 'Shutter' } } }), 'Shutter: 0%');
  // back at 100 %: that is another picture
  const key = st => { Store.data._ = plan(); const c = card('homeems-flow-card', home('en', { states: { 'cover.a': st } }), { _config: conf }); return c.extraKey(); };
  assert.notEqual(key({ state: 'unavailable', attributes: {} }), key({ state: 'open', attributes: { current_position: 100 } }));
  delete Store.data._;
});

test('what flows now is one answer for every card', () => {
  const { liveNow } = window.__homeemsTest;
  const at = (live, extra) => liveNow(plan({ battery: null, grid_w: null, ...extra, live }));
  const c = x => ({ id: 'c', name: 'Charger', connected: true, ...x });
  // nothing measured is not known, not zero
  const none = at({ has_solar: true }, { chargers: [c({ power_w: null })], battery: { id: 'b' } });
  assert.deepEqual([none.solar, none.grid, none.bat, none.house, none.ev, none.use], [null, null, null, null, null, null]);
  assert.deepEqual([at({ solar_w: 5 }).hasSolar, at({}).hasSolar, at({ solar_w: 5, has_solar: false }).solar], [true, false, null]);
  // the house worked out from the rest, and the battery's own power, when only those are there
  assert.equal(at({ solar_w: 1000, devices_w: 200 }, { grid_w: 500, battery: { id: 'b', power_w: 300 } }).house, 1000);
  // the car gives: below zero, and a source
  const v2h = at({ house_w: 3000, grid_w: 500, ev_given_w: 2500 }, { chargers: [c({ power_w: -2500 })] });
  assert.deepEqual([v2h.ev, v2h.evBack, v2h.use, v2h.from], [-2500, true, 3000, { solar: 0, battery: 0, car: 2500, grid: 500 }]);
  // a charger inside the house's use is counted once
  const inside = at({ house_w: 8000, ev_w: 7000, ev_in_house_w: 7000, grid_w: 6000, solar_w: 2000 }, { chargers: [c({ power_w: 7000 })] });
  assert.deepEqual([inside.home, inside.use, inside.from.grid], [1000, 8000, 6000]);
  // two chargers together
  const two = [c({ power_w: 7000 }), c({ id: 'd', power_w: 1000 })];
  assert.equal(at({ house_w: 500, ev_w: 8000, grid_w: 8500 }, { chargers: two }).ev, 8000);
  // the cards show the same
  const d = plan({ live: { solar_w: 1200, has_solar: true, house_w: 3400, devices_w: 100, grid_w: 6300, battery_w: -4000, ev_w: 8000 }, chargers: two });
  const flowText = words(draw(card('homeems-flow-card'), d)), stats = words(draw(card('homeems-stats-card'), d));
  const lite = card('homeems-lite-card')._values(d, new Store.Fmt(home(), d)).tiles.map(x => `${x.label} ${x.value} ${x.sub}`).join('|');
  for (const v of ['1.2 kW', '3.5 kW', '6.3 kW', '4 kW']) for (const [name, text] of [['flow', flowText], ['stats', stats], ['lite', lite]]) assert.ok(text.replaceAll('.0 kW', ' kW').includes(v), `${name} ${v}: ${text}`);
  for (const text of [flowText, stats]) assert.match(text, /Charger\|8(\.0)? kW/);
});

/* ---- the energy of a day ---- */
const MID = Date.UTC(2026, 11, 23, 23), Q = H / 4; // midnight in Amsterdam
const quarters = (from, to, x, len = Q) => { const out = []; for (let s = from; s < to; s = Math.min(to, Math.floor(s / len) * len + len)) out.push({ s, e: Math.min(to, Math.floor(s / len) * len + len), ip: 0.2, loads: {}, ...x }); return out; };
const energySub = (d, day = 'today', lang = 'en') => words(draw(card('homeems-energy-card', home(lang), { _day: day }), d)).split('|')[2];

test('the energy card: tomorrow from the quarters beyond the known prices, and nothing said when there is no plan for it', () => {
  const now = MID + 10 * H, d = plan({ now, slots: quarters(now, MID + 24 * H, { house: 500, solar: 1000 }) });
  for (const [lang, text] of [['en', /No forecast for tomorrow yet/], ['nl', /Nog geen verwachting voor morgen/]]) {
    const sub = energySub(d, 'tomorrow', lang);
    assert.match(sub, text); assert.doesNotMatch(sub, /0 kWh/);
  }
  const ahead = quarters(MID + 24 * H, MID + 48 * H, { house: 500, solar: 1000 });
  assert.equal(energySub({ ...d, ahead }, 'tomorrow'), 'Expected: 24 kWh generated · 12 kWh used');
  assert.equal(energySub({ ...d, ahead: ahead.slice(0, 80) }, 'tomorrow'), 'Expected: 20 kWh generated · 10 kWh used (until 08:00 PM)');
  assert.equal(energySub({ ...d, ahead: ahead.slice(0, 80) }, 'tomorrow', 'nl'), 'Verwacht: 20 kWh opgewekt · 10 kWh verbruik (tot 20:00)');
  // the battery has no plan there: no line at zero, and the price is a predicted one
  const c = card('homeems-energy-card'), q = c._series({ ...d, ahead }, new Store.Fmt(home(), d), 'tomorrow');
  assert.ok(q.length === 96 && q.every(x => x.bat === null && x.pf));
  // under the pointer: that price as a predicted one, and a dash for the battery
  const node = () => ({ style: {}, dataset: {}, setAttribute() {}, addEventListener(k, fn) { this[k] = fn; }, querySelector: () => null, querySelectorAll: () => [], appendChild() {}, getBoundingClientRect: () => ({ left: 0, top: 0, width: 600, height: 250 }) });
  for (const [lang, price, title] of [['en', '€0.200 (predicted)', /<title>12:00 AM: €0\.200 \(predicted\)<\/title>/], ['nl', '€ 0,200 (verwacht)', /<title>00:00: €\u00a00,200 \(verwacht\)<\/title>/]]) {
    const els = {}, by = id => els[id] || (els[id] = node()), h = card('homeems-energy-card', home(lang), { _day: 'tomorrow' });
    Object.defineProperty(h, 'clientWidth', { value: 640 });
    h.shadowRoot = { getElementById: by, querySelector: s => by(s), querySelectorAll: () => [] };
    by('svg').querySelector = s => by('svg ' + s);
    const x = { ...d, ahead };
    h.afterRender(x, new Store.Fmt(h._hass, x));
    assert.match(els.svg.innerHTML, title, lang);
    els['svg #hit'].pointermove({ clientX: 300 });
    const tip = words(els.tip.innerHTML);
    assert.ok(tip.includes(`|${price}|`), tip);
    assert.match(tip, lang === 'nl' ? /Accu \(laden\)\|—\|/ : /Battery \(charging\)\|—\|/);
  }
});

test('the energy card: the measured and the planned part of the day meet, whenever the plan was made', () => {
  const kW4 = { house: 4000, solar: 0, bat: 0, grid: 4000 };
  const total = (measured, planned, now, len) => energySub(plan({ now, history: quarters(MID, measured, kW4), slots: quarters(planned, MID + 24 * H, kW4, len) })).match(/whole day: (\S+)/)[1];
  const at = (h, m = 0, s = 0) => MID + h * H + m * 60000 + s * 1000;
  assert.equal(total(at(8, 15), at(8, 0, 30), at(8, 15, 30), Q), '96'); // the plan of a quarter ago still holds the measured quarter
  assert.equal(total(at(8, 15), at(8, 0, 30), at(8, 15, 30), H), '96'); // slots of an hour
  assert.equal(total(at(8, 15), at(8, 22), at(8, 23), Q), '96'); // planned halfway the running quarter
  assert.equal(total(at(8), at(8, 0, 30), at(8, 7), Q), '96');
  assert.equal(total(MID, at(0, 3), at(0, 4), Q), '96');
  // slots of an hour where the day does not start on an hour of UTC: only the part within the day counts, at both ends
  const hass = home('en', { config: { time_zone: 'Australia/Adelaide', currency: 'EUR' } }), mid = new Store.Fmt(hass, plan()).midnight(T0);
  for (const _day of ['today', 'tomorrow']) {
    const d = plan({ now: mid + 1000, slots: quarters(mid, mid + 60 * H, kW4, H) });
    assert.match(words(draw(card('homeems-energy-card', hass, { _day }), d)), /(?:whole day: 96 kWh\||· 96 kWh used\|)/, _day);
  }
});

/* ---- the reaction test ---- */
const py = p => fs.readFileSync(path.join(dir, p), 'utf8').replace(/\r/g, '');
const TEXTS = Function(`${source.slice(source.indexOf('const I18N = {'), source.indexOf('const PALETTE = {'))}; ${[...source.matchAll(/^Object\.assign\(I18N\.(?:en|nl), \{\n[^]*?^\}\);/gm)].map(m => m[0]).join('\n')}; return I18N;`)();

test('every reason a reaction test can end or be refused with has its text, and an unknown one a neutral text', () => {
  const reasons = new Set();
  for (const p of ['parts/device_tests.py', 'core/response_test.py', 'runtime.py']) {
    for (const [, x] of py(p).matchAll(/ResponseRefused\("(\w+)"\)/g)) reasons.add(x);
    for (const [, x] of py(p).matchAll(/\.stop\(now, (.*), failed=True\)/g)) for (const [, y] of x.matchAll(/"(\w+)"(?! else "\w+" if)/g)) reasons.add(y);
  }
  for (const x of ['timeout', 'paused', 'no_measurement', 'no_setting', 'no_meter']) assert.ok(reasons.has(x), x);
  for (const lang of ['en', 'nl']) {
    assert.deepEqual([...reasons].filter(x => !TEXTS[lang]['rt_why_' + x]), [], lang);
    const c = card('homeems-response-card', home(lang), { _config: { device: 'c' }, _fold: (k, t, x) => t + x });
    for (const reason of ['no_measurement', 'something_new']) {
      const html = draw(c, plan({ response: { c: { unavailable: null, running: null, last: { state: 'failed', reason, results: [], finished: 1 }, response_s: 5 } } }));
      assert.doesNotMatch(html, /rt_why_/, `${lang} ${reason}`);
    }
  }
});

test('the message of a reaction test goes after a while, and as soon as a newer test tells more', async () => {
  const x = { unavailable: null, running: null, last: null, response_s: 5 }, d = extra => plan({ response: { battery: { ...x, ...extra } } });
  const c = card('homeems-response-card', home('en', { callWS: async () => { throw { code: 'too_little_sun' }; } }), { _fold: (k, t, h) => t + h });
  const on = {}, b = { dataset: { rt: 'start' }, addEventListener(k, fn) { on[k] = fn; } };
  Store.data._ = d();
  c.shadowRoot = { querySelectorAll: q => q === '[data-rt]' ? [b] : [], querySelector: () => null, getElementById: () => null };
  const fetch = Store.fetch, timer = global.setTimeout, now = Date.now;
  Store.fetch = async () => {};
  let later = null;
  global.setTimeout = (fn, ms) => { later = [fn, ms]; };
  try {
    c.afterRender(d(), new Store.Fmt(c._hass, d()));
    await on.click();
    assert.match(draw(c, d()), /Too little sun now/);
    assert.match(draw(c, d({ last: { state: 'done', results: [], finished: T0 / 1000 - 60 } })), /Too little sun now/); // the test before it
    assert.doesNotMatch(draw(c, d({ last: { state: 'done', results: [], finished: T0 / 1000 + 120 } })), /Too little sun now/);
    assert.doesNotMatch(draw(c, d({ running: { step: 1, steps: 2, label: 'charge', results: [] } })), /Too little sun now/);
    const drawn = c.drawn;
    assert.ok(later && later[1] >= 30000);
    Date.now = () => now() + later[1];
    later[0]();
    assert.equal(c.drawn, drawn + 1); // by itself, not only when the data changes
    assert.doesNotMatch(draw(c, d()), /Too little sun now/);
  } finally { Store.fetch = fetch; global.setTimeout = timer; Date.now = now; delete Store.data._; }
});

/* ---- the debug tab ---- */
const debugData = (nodes = {}, extra = {}) => ({ now: T0 / 1000, sensors: [], checks: [], log: [], logger_level: 'INFO', control: { homeems: {}, grid: {}, plan: {} }, meters: {},
  nodes: { grid: { value: 0 }, solar: { value: 0 }, battery: { value: 0, name: 'Battery' }, devices: [], ...nodes, house: { value: 0, raw: 0, issues: [], ...(nodes.house || {}) } }, ...extra });
const picture = (nodes, hass = home()) => {
  const c = card('homeems-debug-card', hass), set = {}, el = { innerHTML: '', querySelector: q => set[q] || (set[q] = {}) };
  c._schematic(el, debugData(nodes), new Store.Fmt(hass, plan()));
  return { svg: el.innerHTML, text: k => (set[`[data-v="${k}"]`] || {}).textContent };
};

test('the debug card is built again when the data comes back, and for the full screen', () => {
  const Debug = cards['homeems-debug-card'];
  const Base = [Object.getPrototypeOf(Debug.prototype)].map(function up(p) { return Object.hasOwn(p, '_render') ? p : up(Object.getPrototypeOf(p)); })[0], render = Base._render;
  let built = 0;
  Base._render = function () { built++; this._card = { isConnected: true }; };
  try {
    const c = new Debug();
    Object.assign(c, { _hass: home(), _config: {}, isConnected: true });
    const after = change => { change(); c._render(); return built; };
    delete Store.data._;
    assert.equal(after(() => 0), 1);
    assert.equal(after(() => { Store.data._ = { error: 'not_found' }; }), 2);
    assert.equal(after(() => { Store.data._ = plan(); }), 3);
    assert.equal(after(() => { Store.data._ = plan({ grid_w: 1 }); }), 3); // values are painted in place
    assert.equal(after(() => { c._full = true; }), 4);
    assert.equal(after(() => { c._full = false; }), 5);
  } finally { Base._render = render; delete Store.data._; }
});

test('the debug card gets its full-screen button once its drawing is there, and one only', () => {
  const c = card('homeems-debug-card'), made = [];
  let drawn = false;
  const made1 = () => { const b = { classList: { add() {} }, addEventListener() {}, setAttribute() {} }; return b; };
  global.document.createElement = made1;
  c._card = { querySelector: q => q === '.fsb' ? made[0] || null : /svg\[role/.test(q) && drawn ? {} : null, prepend: b => made.push(b), classList: { add() {} } };
  const rest = { querySelector: () => null, querySelectorAll: () => [], contains: () => false, set innerHTML(x) { this.html = x; } };
  c.shadowRoot = { getElementById: id => ({ rest, sch: { innerHTML: '', querySelector: () => ({}) }, upd: {} })[id], getSelection: () => null };
  c._schematic = () => { drawn = true; };
  c._fullButton(new Store.Fmt(c._hass, plan())); // the first drawing of the card: nothing to show yet
  c._paint();
  assert.equal(made.length, 0);
  c._dbg = debugData();
  c._paint(); c._paint();
  assert.equal(made.length, 1);
  c._fullButton(new Store.Fmt(c._hass, plan()));
  assert.equal(made.length, 1);
  delete global.document.createElement;
});

test('the debug drawing: a flow between battery and grid only for what the battery gives or takes', () => {
  const on = nodes => [...picture(nodes).svg.matchAll(/<path id="fl-([a-z]+-[a-z]+)"[^>]*stroke-width="2"/g)].map(m => m[1]).sort();
  assert.deepEqual(on({ grid: { value: -3000 } }), []); // a car that sells: not the battery
  assert.deepEqual(on({ battery: { value: 3000 } }), []);
  assert.deepEqual(on({ grid: { value: -3000 }, battery: { value: -3000 } }), ['battery-grid']);
  assert.deepEqual(on({ grid: { value: 3000 }, battery: { value: 3000 } }), ['grid-battery']);
  assert.deepEqual(on({ grid: { value: -1000 }, battery: { value: -3000 } }), ['battery-grid', 'battery-house']);
});

test('the debug drawing: every device has its name in the clear, however many there are', () => {
  for (let n = 1; n <= 14; n++) {
    const { svg } = picture({ devices: Array.from({ length: n }, (_, k) => ({ id: 'd' + k, name: 'Device ' + k, value: 0 })) });
    const [, W, H0] = svg.match(/viewBox="0 0 (\d+) (\d+)"/).map(Number);
    const rings = [...svg.matchAll(/<circle cx="([\d.]+)" cy="([\d.]+)" r="(\d+)"/g)].map(m => m.slice(1).map(Number)).filter(x => x[2] > 20); // not those of the icons
    const names = [...svg.matchAll(/<text x="([\d.]+)" y="([\d.]+)"[^>]*>Device \d+</g)].map(m => m.slice(1).map(Number));
    assert.ok(W === 1000 && rings.length === n + 4 && names.length === n);
    for (const [x, y] of names) { assert.ok(y < H0); for (const [cx, cy, r] of rings) if (cx === x) assert.ok(Math.abs(y - 5 - cy) > r + 5, `${n} devices`); }
    for (const [, cy, r] of rings) assert.ok(cy - r >= 0 && cy + r <= H0);
  }
});

test('the debug drawing: names outside the dark circles follow the theme', () => {
  const { svg } = picture({ devices: [{ id: 'd', name: 'Boiler', value: 10 }] });
  for (const name of ['Grid', 'Solar', 'Battery', 'House', 'Boiler']) assert.match(svg.match(new RegExp(`<text [^>]*>${name}</text>`))[0], /fill="var\(--secondary-text-color\)"/, name);
});

test('the debug drawing calls the sum of the meters what it is', () => {
  for (const [lang, text] of [['en', 'sum of the meters'], ['nl', 'som van de meters']]) {
    const x = picture({ house: { value: 0, raw: -312, issues: [] } }, home(lang));
    assert.deepEqual([x.text('house-main'), x.text('house-l1'), x.text('house-l2')], ['0 W', text, '-312 W']);
    assert.deepEqual([picture({ house: { value: 500, raw: 500 } }, home(lang)).text('house-l1')], ['']);
  }
});

test('the debug log and tables: the clock of the house, and a table that stays where it was scrolled to', () => {
  const tz = process.env.TZ;
  process.env.TZ = 'America/New_York';
  try { assert.match(card('homeems-debug-card')._sections(debugData({}, { log: [{ t: T0 / 1000 + 5, level: 'info', src: 's', msg: 'm' }] }), new Store.Fmt(home(), plan())), /09:00:05 AM/); }
  finally { if (tz === undefined) delete process.env.TZ; else process.env.TZ = tz; }
  // the tables are made anew at every refresh, and one can come or go
  const c = card('homeems-debug-card', home(), { _dbg: debugData() });
  let tables = [];
  const table = (fold, scrollLeft) => ({ scrollLeft, closest: () => ({ dataset: { fold } }) });
  const next = [[table('sensors', 0), table('meters', 0)], [table('sensors', 0), table('checks', 0), table('meters', 0)]];
  const rest = { querySelector: () => null, querySelectorAll: q => q === '.tw' ? tables : [], contains: () => false, set innerHTML(_x) { tables = next.shift(); } };
  c.shadowRoot = { getElementById: id => ({ rest, sch: { innerHTML: '', querySelector: () => ({}) }, upd: {} })[id], getSelection: () => null };
  c._fullButton = () => {};
  c._paint();
  tables[0].scrollLeft = 300; tables[1].scrollLeft = 40;
  c._paint();
  assert.deepEqual(tables.map(t => t.scrollLeft), [300, 0, 40]);
});

/* ---- why it does what it does ---- */
const whyLines = (items, d = {}, lang = 'en') => {
  const c = card('homeems-why-card', home(lang, { callWS: async () => ({}) }), { _log: { day: 'today', t: 1, items: items.map((x, i) => ({ t: T0, end: T0 + H, dev: 'x' + i, name: 'N', reason: null, v: {}, ...x })) } });
  const html = draw(c, plan({ extras: { decisions: true }, ...d }));
  return [...html.matchAll(/<p>(.*?)<\/p><small>(.*?)<\/small>/g)].map(m => m.slice(1));
};

test('every reason a load can have says what it is, not what its level would do', () => {
  const reasons = new Set(), levels = new Set(['off', 'on', 'free', 'surplus', 'normal', 'boost', 'eco', 'legionella']);
  for (const p of ['parts/loads.py', 'sun_only.py']) for (const [, x] of py(p).matchAll(/load\.reason(?:, load\.target)? = (?:load\.sun_goal\(\)\[1\] or )?"(\w+)"/g)) reasons.add(x);
  const sw = py('core/flexload.py').match(/def switch_decision[^]*?\n(?=\S|$)/)[0];
  for (const [, x] of sw.matchAll(/return (?:True|False), "(\w+)"/g)) reasons.add(x);
  for (const x of ['no_room', 'no_temperature', 'waiting_interval', 'below_min']) assert.ok(reasons.has(x), x);
  for (const lang of ['en', 'nl']) assert.deepEqual([...reasons].filter(x => x && !levels.has(x) && !TEXTS[lang]['lr_' + x]), [], lang);
  const f = new Store.Fmt(home(), plan());
  for (const [reason, text] of [['no_room', /no room on the grid connection/], ['no_temperature', /temperature is not known/]]) for (const [level, kind] of [['on', 'switched'], ['boost', 'heating'], ['free', 'switched']]) {
    assert.match(f.load({ enabled: true, level, kind, thermal: kind === 'heating', reason }), text);
    assert.match(whyLines([{ dev: 'l', kind: 'load', act: level, reason }], { loads: [{ id: 'l', kind }] })[0][0], text);
  }
});

test('the timeline says which decisions were only worked out, and which price limits the panels', () => {
  const [[, control], [, shadow]] = whyLines([{ kind: 'charger', act: 'charge', reason: 'price_ok', v: { a: 16, price: 0.1, shadow: false } }, { kind: 'charger', act: 'charge', reason: 'price_ok', v: { a: 16, price: 0.1, shadow: true } }]);
  assert.equal(control, '16 A · price €0.100');
  assert.equal(shadow, 'Shadow mode · 16 A · price €0.100');
  assert.match(whyLines([{ kind: 'battery', act: 'hold', reason: 'plan_hold', v: { shadow: true } }], {}, 'nl')[0][1], /Schaduwmodus/);
  const solar = v => whyLines([{ kind: 'solar', act: 'limited', v }])[0][1];
  assert.equal(solar({ price: 0.12, export: -0.03 }), 'export price -€0.030');
  assert.equal(solar({ price: 0.12, export: null }), '');
});

/* ---- the report, one day and the heatmap ---- */
const waiting = () => new Promise(r => setImmediate(r));
const euros = s => [...s.matchAll(/€(-?[\d.]+)/g)].map(m => Number(m[1]));

test('the report counts smart charging in what was saved, and every part of it adds up', () => {
  const x = { year: 2026, month: 11, kind: 'month', length: 30, days: 30, imp: 1, exp: 1, cost: 1, rev: 1, net_cost: 1, sol: 5, sav: 10, ssav: 8, evsav: 12.5, evn: 4, evkwh: 80, tsav: 30.5, stv: 2, bin: 40, bout: 36, rows: [] };
  const saved = (has, data = {}, lang = 'en') => {
    const t = words(draw(card('homeems-report-card', home(lang), { _rep: { t: Date.now(), period: '2026-11', ...has, data: { ...x, ...data } } }), plan()));
    return t.match(/\|((?:Saved|Bespaard|Saved by battery|Bespaard door accu)\|[^|]*\|[^|]*)\|/)[1];
  };
  assert.equal(saved({ has_solar: true, has_battery: true }), 'Saved|€30.50|battery €10.00 · solar €8.00 · smart charging €12.50 · €2.00 of it still in the battery');
  assert.match(saved({ has_solar: true, has_battery: true }, {}, 'nl'), /^Bespaard\|.*30,50\|accu .*10,00 · zon .*8,00 · slim laden .*12,50 · waarvan/);
  assert.match(saved({ has_solar: true }, { sav: 0, stv: 0, tsav: 20.5 }), /^Saved\|€20\.50\|solar €8\.00 · smart charging €12\.50$/);
  assert.match(saved({ has_battery: true }, { ssav: 0, tsav: 22.5 }), /^Saved\|€22\.50\|battery €10\.00 · smart charging €12\.50 · €2\.00 of it/);
  assert.match(saved({ has_battery: true }, { ssav: 0, evsav: 0, evn: 0, tsav: 10 }), /\|€10\.00\|.*40.* · €2\.00 of it/); // the battery alone: what went in and out
});

const DAY_X = { imp: 1, exp: 0, cost: 0, rev: 0, net_cost: 0, sol: 2, use: 3, bin: 0, bout: 0, stv: 0 };
const dayCard = (day, data, f = {}, more = {}) => card('homeems-day-card', home('en', f), { _sel: day, _today: () => more.today || '2026-12-31', _days: { [day]: { t: Date.now(), has_solar: true, has_battery: true, devices: [], data: { ...DAY_X, ...data }, ...more.rep } } });

test('one day: the parts of what was saved add up to it', () => {
  for (const [has, data] of [[{}, { sav: 10, ssav: 8, evsav: 12.5, evn: 1, tsav: 30.5 }], [{ has_solar: false }, { sav: 10, evsav: 12.5, evn: 1, tsav: 22.5 }], [{}, { sav: 10, ssav: 8, tsav: 18 }]]) {
    const [, total, split] = words(draw(dayCard('2026-12-20', data, {}, { rep: has }), plan())).match(/\|Saved\|([^|]*)\|([^|]*)\|/);
    assert.equal(euros(split).reduce((a, b) => a + b, 0), euros(total)[0]);
  }
  assert.doesNotMatch(words(draw(dayCard('2026-12-20', { sav: 10, tsav: 10 }, {}, { rep: { has_solar: false } }), plan())).match(/\|Saved\|.*/)[0], /\|battery €10/);
});

test('one day: an hour that is still to come, or was not measured, is unknown and not zero', () => {
  const now = Date.now, hours = n => Object.fromEntries(['imp', 'exp', 'sol', 'use', 'bin', 'bout', 't'].map(k => [k, Array.from({ length: 24 }, (_, h) => n(h) ? (k === 't' ? 3600 : 0.5) : 0)]).concat([['dev', {}]]));
  const drawn = (day, h, today) => {
    const c = dayCard(day, { hours: h }, {}, { today }), html = draw(c, plan());
    const sun = html.match(/<path d="([^"]*)" fill="none" stroke="#[^"]*"/)[1];
    return { tip: c._tipRows, sun, points: (sun.match(/[ML]/g) || []).length, pieces: (sun.match(/M/g) || []).length };
  };
  try {
    Date.now = () => MID + 12.5 * H; // half past twelve
    for (const t of [true, false]) { // with and without the seconds measured per hour (made from quarters)
      const h = hours(k => k < 13); if (!t) delete h.t;
      const x = drawn('2026-12-24', h, '2026-12-24');
      assert.deepEqual([x.points, x.pieces], [13, 1]);
      assert.ok(x.tip[20].every(r => r[3] ? r[3] === '—' : r[1] === null) && x.tip[12][0][1] === 0.5);
    }
    const gap = drawn('2026-12-20', hours(k => k < 8 || k > 10));
    assert.deepEqual([gap.points, gap.pieces, gap.tip[9][0][1]], [21, 2, null]);
    const old = hours(k => k < 8); delete old.t;
    assert.equal(drawn('2026-12-20', old).points, 24); // a past day without them: nothing is known to be missing
    const spring = drawn('2026-03-29', hours(k => k !== 2)); // there is no hour 2 on that day: the line goes on
    assert.deepEqual([spring.points, spring.pieces], [23, 1]);
    // the only hour measured is drawn too: a line without length, with round ends
    assert.match(drawn('2026-12-20', hours(k => k === 12)).sun, /^M[\d.]+ [\d.]+h0$/);
  } finally { Date.now = now; }
});

test('one day: the power goes on in time on the days the clock changes', () => {
  for (const [day, mid, n, last] of [['2026-10-25', Date.UTC(2026, 9, 24, 22), 300, '23:55'], ['2026-03-29', Date.UTC(2026, 2, 28, 23), 276, '23:55'], ['2026-12-20', Date.UTC(2026, 11, 19, 23), 288, '23:55']]) {
    const t = Array.from({ length: n }, (_, i) => mid + i * 300000), flat = t.map(() => 100);
    const c = dayCard(day, {}, {}, { rep: {} });
    c._pw = { [day]: { at: Date.now(), t, step: 300, use: flat, sol: flat, grid: flat, bat: flat, dev: {} } };
    c._mode = 'power';
    const svg = draw(c, plan()), path1 = svg.match(/<path d="M([^"Z]*)" fill="none"/)[1].split('L').map(p => Number(p.split(' ')[0]));
    assert.equal(path1.length, n);
    assert.ok(path1.every((x, i) => !i || x >= path1[i - 1]), day);
    const labels = [...svg.match(/<svg[^]*?<\/svg>/)[0].matchAll(/<text x="([\d.]+)"[^>]*text-anchor="middle"[^>]*>(\d\d)</g)].map(m => [Number(m[1]), m[2]]);
    assert.ok(labels.every((l, i) => !i || l[0] > labels[i - 1][0]) && labels.length === (day === '2026-03-29' ? 11 : 12), day);
    const noon = t.findIndex(x => new Store.Fmt(home(), plan()).hm(x) === '12:00');
    assert.ok(Math.abs(labels.find(l => l[1] === '12')[0] - path1[noon]) < 3); // the label stands at its moment
    assert.equal(c._pwTip.rows[n - 1][0], last);
    // the pointer reaches both hours of 02:00
    const on = {}, line = { setAttribute() {} }, tip = { style: {}, offsetWidth: 10 };
    const wrap = { querySelector: q => q === '.tip' ? tip : { clientWidth: 600, querySelector: () => line, getBoundingClientRect: () => ({ left: 0, width: 600 }) }, addEventListener: (k, fn) => { on[k] = fn; } };
    c._pwHover([wrap], new Store.Fmt(home(), plan()));
    for (const i of [24, 36, n - 1]) { on.pointermove({ clientX: path1[i] / c._pwTip.W * 600 }); assert.ok(tip.innerHTML.startsWith(`<b>${c._pwTip.rows[i][0]}</b>`), `${day} ${i}`); }
  }
  const c = dayCard('2026-10-25', {}), t = Array.from({ length: 25 }, (_, i) => Date.UTC(2026, 9, 24, 22) + i * H), v = t.map(() => 100);
  c._pw = { '2026-10-25': { at: Date.now(), t, step: 3600, use: v, sol: v, grid: v, bat: v, dev: {} } };
  c._mode = 'power'; draw(c, plan());
  assert.deepEqual([1, 2, 3, 24].map(i => c._pwTip.rows[i][0]), ['01:00 – 02:00', '02:00 – 02:00', '02:00 – 03:00', '23:00 – 00:00']);
});

test('the report shows the newest month until another one is chosen', async () => {
  let periods = ['2026-11'];
  const asked = [], c = card('homeems-report-card', home('en', { callWS: async m => { asked.push(m.period); return { period: m.period || periods[0], periods, data: {} }; } }));
  const next = async () => { if (c._rep) c._rep.t = 0; draw(c, plan()); await waiting(); return c._rep.period; };
  assert.equal(await next(), '2026-11');
  periods = ['2026-12', '2026-11'];
  assert.equal(await next(), '2026-12');
  const on = {}, sel = { value: '2026-11', addEventListener: (k, fn) => { on[k] = fn; }, blur() {} };
  c.shadowRoot = { querySelector: q => q === '.rp-sel' ? sel : null, querySelectorAll: () => [], getElementById: () => null };
  c.afterRender(plan(), new Store.Fmt(c._hass, plan()));
  on.change(); await waiting();
  periods = ['2027-01', '2026-12', '2026-11'];
  assert.equal(await next(), '2026-11');
  assert.deepEqual(asked, [undefined, undefined, '2026-11', '2026-11']);
});

test('the price heatmap in a time zone that is not a whole number of hours from UTC', () => {
  for (const zone of ['Europe/Amsterdam', 'Australia/Adelaide', 'Asia/Kathmandu', 'America/St_Johns']) {
    const hass = home('en', { config: { time_zone: zone, currency: 'EUR' } }), mid = new Store.Fmt(hass, plan()).midnight(T0);
    const day = quarters(mid, mid + 24 * H, {}).map(q => ({ ...q, ip: 0.1 + Math.floor((q.s - mid) / H) / 100 }));
    const html = draw(card('homeems-price-heatmap-card', hass), plan({ history: day.filter(q => q.s < T0), slots: day.filter(q => q.s >= T0) }));
    const cells = [...html.matchAll(/<div class="c([^"]*)"[^>]*title="([^"]*)"/g)];
    assert.equal(cells.length, 24, zone);
    assert.equal(cells.filter(m => m[1] === ' now').length, 1, zone);
    assert.deepEqual(cells.map(m => m[2].match(/€([\d.]+)/)[1]), Array.from({ length: 24 }, (_, h) => (0.1 + h / 100).toFixed(3)), zone);
  }
});

/* ---- looking back and the smart functions ---- */
test('looking back: a price that was emptied is asked for, not counted as zero', async () => {
  const asked = [], ask = { contract: 'fixed', battery: 'current', price: 0.3, low: 0.2, low_start: '23:00', low_end: '07:00', export: '', net_metering: '', add: '', fixed_year: '', days: 365 };
  for (const [lang, text] of [['en', /Fill in the price first/], ['nl', /Vul eerst de prijs in/]]) {
    const go = async (more, answer = { error: 'busy' }) => {
      const c = card('homeems-backtest-card', home(lang, { callWS: async m => { asked.push(m); return answer; } }), { _ask: { ...ask, ...more }, _fold: (k, t, x) => t + x });
      asked.length = 0;
      await c._go();
      return [asked.length, text.test(draw(c, plan({ extras: { lookback: true } })))];
    };
    for (const more of [{ price: '' }, { price: 'x' }, { contract: 'day_night', price: '' }, { contract: 'day_night', low: '' }]) assert.deepEqual(await go(more), [0, true], JSON.stringify(more));
    // a price of nothing or below it is a price, and a field the contract does not use may be empty
    for (const more of [{ price: 0 }, { price: '-0.01' }, { low: '' }, { contract: 'current', price: '' }, { contract: 'dynamic', price: '', low: '' }]) assert.deepEqual(await go(more), [1, false], JSON.stringify(more));
    assert.deepEqual(await go({}, { error: 'price_missing' }), [1, true]);
  }
});

test('the smart functions: the carbon forecast that is still learned says so', () => {
  const text = (source, x) => words(draw(card('homeems-smart-card'), plan({ extras: { co2: { source, now_g: null, plan_g: null, mean_g: null, ...x } } })));
  for (const source of ['none', 'learning', undefined]) assert.match(text(source), /CO₂\|—\|Learning the daily pattern/);
  assert.doesNotMatch(text('forecast'), /Learning the daily pattern/); // known, but there is no plan
  assert.match(text('history', { plan_g: 100, mean_g: 200 }), /Planned use: 100 g\/kWh/);
});

test('the smart functions: the weather in the degrees of the home', () => {
  const text = (unit, x) => words(draw(card('homeems-smart-card', home('en', { config: { time_zone: 'Europe/Amsterdam', currency: 'EUR', unit_system: { temperature: unit } } })),
    plan({ temperature_unit: unit, extras: { weather: { used: true, gain: 0.1, days: 50, need_days: 21, heat_base: 15, heat_kwh_per_k: 0.9, cool_kwh_per_k: 0.2, outdoor: 4, ...x } } })));
  assert.match(text('°C'), /4(\.0)? °C outside\|.*\|0\.9 kWh a day more per degree colder than 15(\.0)? °C\.\|0\.2 kWh a day more per degree warmer/);
  assert.match(text('°F'), /39\.2 °F outside\|.*\|0\.5 kWh a day more per degree colder than 59(\.0)? °F\.\|0\.1 kWh a day more per degree warmer/);
  assert.doesNotMatch(text('°F'), /°C/);
});

/* ---- the texts ---- */
test('every text that is asked for by its name exists', () => {
  const asked = (file, call, only = x => x) => {
    const all = only(py(`frontend/${file}.js`));
    return [...new Set([...all.matchAll(new RegExp(`\\b${call}\\('(\\w+)'\\s*[,)]`, 'g'))].map(m => m[1])
      .concat([...all.matchAll(new RegExp(`\\b${call}\\([^'"\`()]*\\? '(\\w+)' : '(\\w+)'\\s*[,)]`, 'g'))].flatMap(m => [m[1], m[2]])))];
  };
  const table = (file, name) => Function(`${py(`frontend/${file}.js`).replace(/\r/g, '').match(new RegExp(`^const ${name} = \\{\\n[^]*?^\\};`, 'm'))[0]} return ${name};`)();
  for (const [file, call, texts, only] of [['homeems-cards', 'f\\.s', TEXTS], ['homeems-cards', 'this\\.s', table('homeems-cards', 'DBG_STR'), x => x.match(/^class HomeEMSDebugCard [^]*?^\}/m)[0]], ['homeems-settings', 'this\\.t', table('homeems-settings', 'TEXT')]]) {
    const keys = asked(file, call, only);
    assert.ok(keys.length > 30, `${file} ${call}: ${keys.length}`);
    for (const lang of ['en', 'nl']) assert.deepEqual(keys.filter(k => !(k in texts[lang])), [], `${file} ${call} ${lang}`);
  }
});

test('every text of the cards and the settings is shown somewhere, in both languages', () => {
  const unused = (file, name, texts) => {
    const all = py(`frontend/${file}.js`).replace(/\r/g, '');
    const code = all.replace(/^const (?:I18N|TEXT|DBG_STR) = \{\n[^]*?^\};/gm, '').replace(/^Object\.assign\(I18N\.(?:en|nl), \{\n[^]*?^\}\);/gm, '');
    const t = texts || Function(`${all.match(new RegExp(`^const ${name} = \\{\\n[^]*?^\\};`, 'm'))[0]} return ${name};`)();
    // a key is written out, or put together from a first part that is written out ('lr_' + reason, `st_by_${x}`)
    const said = new Set([...code.matchAll(/['"`]([a-zA-Z]\w*)['"`]/g)].map(m => m[1]));
    const parts = [...new Set([...code.matchAll(/['"]([a-zA-Z]\w*_)['"]\s*\+|`([a-zA-Z]\w*_)\$\{|\? '([a-zA-Z]\w*_)'/g)].map(m => m[1] || m[2] || m[3]))];
    const ends = [...new Set([...code.matchAll(/\+ '(_[a-z]+)'/g)].map(m => m[1]))]; // k + '_sub'
    // the numbered lines of looking back, and in the settings a 'g' before a key for the order of the grid connection
    const shown = k => said.has(k) || parts.some(p => k.startsWith(p)) || ends.some(e => k.endsWith(e) && said.has(k.slice(0, -e.length))) || /^bt_a\d$/.test(k) || (/^gorder/.test(k) && said.has(k.slice(1)));
    assert.deepEqual(Object.keys(t.en).filter(k => !(k in t.nl)).concat(Object.keys(t.nl).filter(k => !(k in t.en))), [], file);
    return Object.keys(t.en).filter(k => !shown(k)).map(k => `${file}: ${k}`);
  };
  assert.deepEqual([...unused('homeems-cards', 'I18N', TEXTS), ...unused('homeems-cards', 'DBG_STR'), ...unused('homeems-settings', 'TEXT'),
    ...unused('homeems-graphics', 'TEXT'), ...unused('homeems-calendar-card', 'TEXT')], []);
});

// a function of the cards by itself
const own = (name, ...names) => Function(`${[...names, name].map(n => source.match(new RegExp(`^(?:function ${n}\\(|const ${n} = )[^]*?^\\};?$`, 'm'))[0]).join('\n')} return ${name};`)();

test('a plan kept while the prices are missing does not take the place of what was measured', () => {
  const clamp = 'const clamp = (v, a, b) => Math.min(b, Math.max(a, v));', now = T0 + 5 * H + 60000;
  const timeline = Function(`${clamp} ${source.match(/^function timeline\([^]*?^\}$/m)[0]} return timeline;`)();
  const history = Array.from({ length: 48 }, (_, i) => ({ s: T0 - 7 * H + i * H / 4, e: T0 - 7 * H + (i + 1) * H / 4, bat: 0, grid: 300 }));
  const back = t => t.slots.filter(s => s.e <= now);
  const kept = timeline({ now, slots, ahead: [], history }, 24), fresh = timeline({ now, slots: slots.slice(20), ahead: [], history }, 24);
  assert.ok(back(kept).length > 15 && back(kept).every(s => s.m));
  assert.deepEqual(kept.slots.map(s => [s.s, !!s.m]), fresh.slots.map(s => [s.s, !!s.m]));
  // a hole in the measurements stays one
  const holed = timeline({ now, slots, ahead: [], history: history.filter(h => h.s < T0 || h.s >= T0 + 2 * H) }, 24);
  assert.ok(back(holed).every(s => s.m));
});

test('the totals of a day count what was measured of a quarter with a hole in it', () => {
  const totals = own('todayTotals', 'seenW'), d = plan({ now: T0 + 2 * H });
  const q = (i, x) => ({ s: T0 + i * H / 4, e: T0 + (i + 1) * H / 4, grid: -1500, bat: 0, loads: {}, ...x });
  const f = [[-1500, null, null, 0, 0], [-1500, 500, 2000, 0, 0], [-1500, 500, 2000, 0, 0]];
  const t = totals({ ...d, history: [0, 1, 2, 3].map(i => q(i, { solar: null, house: null, f })) }, new Store.Fmt(home(), d));
  assert.ok(Math.abs(t.solar - 2) < 1e-9 && Math.abs(t.house - 0.5) < 1e-9, JSON.stringify(t));
  const whole = totals({ ...d, history: [q(0, { solar: 1000, house: 200, f })] }, new Store.Fmt(home(), d));
  assert.ok(Math.abs(whole.solar - 0.25) < 1e-9 && Math.abs(whole.house - 0.05) < 1e-9);
  assert.equal(totals({ ...d, history: [q(0, { solar: null, house: null })] }, new Store.Fmt(home(), d)).solar, 0);
});
