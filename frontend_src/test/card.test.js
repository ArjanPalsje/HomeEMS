// The EV report card itself (card.js) with a fake Home Assistant: sources per charger, tariff forms and price units
// (point 42), whole custom days on the clock changes (point 15) and exports bound to the loaded report (point 16).
// Run: node --test frontend_src/test/card.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const NOW = Date.UTC(2026, 11, 17, 12, 0);
class FixedDate extends Date { static now() { return NOW; } }
class FakeElement {
  attachShadow() { this.shadowRoot = { innerHTML: '', querySelector: () => null, querySelectorAll: () => [] }; return this.shadowRoot; }
  dispatchEvent() { return true; }
  appendChild() {}
}
const saved = [];
const ctx = {
  Intl, TextEncoder, Date: FixedDate, Math, Number, Uint8Array, Uint32Array, DataView, ArrayBuffer, String, Object, Array, JSON, isFinite,
  Promise, Set, Map, Error, RegExp, setTimeout, clearTimeout, console,
  HTMLElement: FakeElement, navigator: { language: 'en' }, localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  Blob: class { constructor(parts, opt) { this.parts = parts; this.type = opt && opt.type; } },
};
vm.createContext(ctx);
for (const f of ['i18n.js', 'engine.js', 'pdf.js', 'xlsx.js', 'report.js', 'card.js'])
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../src', f), 'utf8'), ctx, { filename: f });
vm.runInContext('this.Engine = Engine; this.ReportOut = ReportOut; this.Card = MidEvChargingReportCard; this.I18n = I18n;', ctx);
ctx.saveBlob = (blob, name) => saved.push({ blob, name });
const E = ctx.Engine, R = ctx.ReportOut, Card = ctx.Card;
const TZ = 'Europe/Amsterdam';
const H = 3600000;

/* ------------------------------------------------------------ fake hass */
// A charging session of 7.2 kW: `days` of a month, `h` o'clock, `hours` long, a meter row every 5 minutes.
function meterRows(y, mo, sessions, start = 1000) {
  const rows = [{ s: String(start), lu: E.zonedToUtc(y, mo, 1, 0, 0, TZ) / 1000 - 86400 }];
  let v = start;
  for (const [d, h, hours] of sessions) {
    const s = E.zonedToUtc(y, mo, d, h, 0, TZ);
    for (let t = s + 300000; t <= s + hours * H; t += 300000) { v += 7.2 * 300000 / H; rows.push({ s: v.toFixed(4), lu: t / 1000 }); }
  }
  return rows;
}
function priceRows(from, to, value, unitAttr) {
  const rows = [];
  for (let t = from; t < to; t += 900000) rows.push({ s: String(value), lu: t / 1000, ...(unitAttr ? { a: { unit_of_measurement: unitAttr } } : {}) });
  return rows;
}
function fakeHass({ states, entities = {}, series = {}, gate = null, lang = 'en', vehicles = null, stats = {}, user = {}, currency = 'EUR' }) {
  const calls = [];
  return {
    calls,
    states, entities,
    config: { time_zone: TZ, currency },
    locale: { language: lang },
    async callWS(msg) {
      calls.push(msg);
      if (msg.type === 'frontend/get_user_data') return { value: user[msg.key] || null };
      if (msg.type === 'frontend/set_user_data') { user[msg.key] = JSON.parse(JSON.stringify(msg.value)); return {}; }
      if (msg.type === 'homeems/vehicles') { if (!vehicles) throw new Error('unknown command'); return { vehicles }; }
      if (msg.type === 'recorder/statistics_during_period') {
        const id = msg.statistic_ids[0], rows = (stats[id] || {})[msg.period] || [];
        return { [id]: rows.filter(r => r.start >= Date.parse(msg.start_time) && r.start < Date.parse(msg.end_time)) };
      }
      if (msg.type === 'history/history_during_period') {
        if (gate) await gate(msg);
        const id = msg.entity_ids[0], s = Date.parse(msg.start_time) / 1000, e = Date.parse(msg.end_time) / 1000;
        const all = series[id] || [];
        const before = all.filter(r => r.lu < s).pop();
        const rows = all.filter(r => r.lu >= s && r.lu < e);
        return { [id]: (before ? [Object.assign({}, before, { lu: s })] : []).concat(rows) };
      }
      return {};
    },
  };
}
const kwh = { attributes: { unit_of_measurement: 'kWh', state_class: 'total_increasing', device_class: 'energy' }, state: '1000' };
const price = unit => ({ attributes: { unit_of_measurement: unit }, state: '0.25' });
const setpoint = (name, energy, power) => ({ state: '16', attributes: { friendly_name: name, energy_entity: energy, power_entity: power || null } });
const reg = id => ({ platform: 'homeems', translation_key: id.includes('setpoint') ? 'ev_current_setpoint' : 'import_price' });

async function settle(card) {
  for (let i = 0; i < 200 && (card._loading || !card._s); i++) await new Promise(r => setImmediate(r));
  await new Promise(r => setImmediate(r));
}
async function makeCard(config, hassOpts) {
  const card = new Card();
  card.setConfig(Object.assign({ type: 'custom:homeems-ev-report-card' }, { open: true }, config));
  const hass = fakeHass(hassOpts);
  card.hass = hass;
  await settle(card);
  return { card, hass };
}

/* ------------------------------------------------------- point 15: DST days */
test('15: a whole custom day is 23 h on 29 March and 25 h on 25 October 2026 (Europe/Amsterdam)', () => {
  const mar = E.customRange('2026-03-29', '00:00', '2026-03-29', '00:00', TZ);
  assert.equal((mar.to - mar.from) / H, 23);
  assert.equal(mar.to, E.zonedToUtc(2026, 3, 30, 0, 0, TZ));
  const oct = E.customRange('2026-10-25', '00:00', '2026-10-25', '00:00', TZ);
  assert.equal((oct.to - oct.from) / H, 25);
  assert.equal(oct.to, E.zonedToUtc(2026, 10, 26, 0, 0, TZ));
  const week = E.customRange('2026-03-23', '00:00', '2026-03-29', '', TZ);   // no end time: end of the end date
  assert.equal((week.to - week.from) / H, 7 * 24 - 1);
  // an explicit end time is that wall time on the end date
  const part = E.customRange('2026-10-25', '00:00', '2026-10-25', '12:00', TZ);
  assert.equal((part.to - part.from) / H, 13);
  // policy: a wall time that occurs twice is its first occurrence, one in the gap moves forward by the gap
  assert.equal(new Date(E.zonedToUtc(2026, 10, 25, 2, 30, TZ)).toISOString(), '2026-10-25T00:30:00.000Z');
  assert.equal(new Date(E.zonedToUtc(2026, 3, 29, 2, 30, TZ)).toISOString(), '2026-03-29T01:30:00.000Z');
  assert.deepEqual(JSON.parse(JSON.stringify(E.nextLocalDate(2026, 12, 31))), { y: 2027, mo: 1, d: 1 });
});

test('15: the card uses the local calendar for a custom day and its file name', async () => {
  const { card } = await makeCard({ entities: { energy: 'sensor.e', price: 'sensor.p' } },
    { states: { 'sensor.e': kwh, 'sensor.p': price('EUR/kWh') } });
  Object.assign(card._s, { mode: 'custom', fromDate: '2026-10-25', fromTime: '00:00', toDate: '2026-10-25', toTime: '00:00' });
  const p = card._period();
  assert.equal((p.to - p.from) / H, 25);
  assert.equal(card._fileStem(), 'EV_Charging_Report_2026-10-25_2026-10-25');
  Object.assign(card._s, { fromDate: '2026-03-29', toDate: '2026-03-29' });
  assert.equal((card._period().to - card._period().from) / H, 23);
});

/* -------------------------------------------- point 42: sources and tariffs */
function twoChargers(extra = {}) {
  return {
    states: Object.assign({
      'sensor.wb_a_setpoint': setpoint('Garage go-e', 'sensor.goe_a_eto', 'sensor.goe_a_power'),
      'sensor.wb_b_setpoint': setpoint('Carport Alfen', 'sensor.alfen_b_energy'),
      'sensor.goe_a_eto': kwh, 'sensor.alfen_b_energy': Object.assign({}, kwh, { attributes: Object.assign({}, kwh.attributes, { unit_of_measurement: 'Wh' }) }),
      'sensor.goe_a_power': { state: '0', attributes: { unit_of_measurement: 'W' } },
      'sensor.homeems_import_price': price('EUR/kWh'),
    }, extra),
    entities: { 'sensor.wb_a_setpoint': reg('setpoint'), 'sensor.wb_b_setpoint': reg('setpoint'), 'sensor.homeems_import_price': reg('price') },
  };
}

test('42: with two chargers nothing is chosen silently; the chosen charger gives its own meters', async () => {
  const h = twoChargers();
  const hass = fakeHass(h);
  const none = Card.resolveSources(hass, {}, '');
  assert.equal(none.charger, null);
  assert.equal(none.entities.energy, '');
  assert.match(none.error, /2 chargers: choose/);
  const stub = Card.getStubConfig(hass);
  assert.equal(stub.entities.energy, undefined);    // the stub does not take the first charger's meter either
  const b = Card.resolveSources(hass, { charger: 'sensor.wb_b_setpoint' }, '');
  assert.equal(b.entities.energy, 'sensor.alfen_b_energy');
  assert.equal(b.entities.power, '');                // not the other charger's power sensor
  assert.equal(b.error, null);
  const a = Card.resolveSources(hass, {}, 'sensor.wb_a_setpoint');   // chosen on the card
  assert.equal(a.entities.energy, 'sensor.goe_a_eto');
  assert.equal(a.entities.power, 'sensor.goe_a_power');
  // an explicit energy meter overrides the charger's
  assert.equal(Card.resolveSources(hass, { charger: 'sensor.wb_a_setpoint', entities: { energy: 'sensor.x' } }, '').entities.energy, 'sensor.x');
  // the card reports the missing choice for this report only and loads nothing
  const { card, hass: h2 } = await makeCard({}, h);
  assert.match(card._error, /choose the charger/);
  assert.equal(h2.calls.filter(c => c.type === 'history/history_during_period').length, 0);
  // choosing a charger on the card loads that charger's meter
  card._s.charger = 'sensor.wb_b_setpoint'; card._afterChange('charger'); await settle(card);
  assert.equal(card._error, null);
  const ids = new Set(h2.calls.filter(c => c.type === 'history/history_during_period').map(c => c.entity_ids[0]));
  assert.ok(ids.has('sensor.alfen_b_energy') && !ids.has('sensor.goe_a_eto'));
});

test('42: a charger without a reporting energy meter is reported for that report only', async () => {
  const h = twoChargers({ 'sensor.wb_b_setpoint': setpoint('Carport Alfen', null) });
  const hass = fakeHass(h);
  assert.match(Card.resolveSources(hass, { charger: 'sensor.wb_b_setpoint' }, '').error, /"Carport Alfen" has no energy meter/);
  assert.equal(Card.resolveSources(hass, { charger: 'sensor.wb_a_setpoint' }, '').error, null);
  const { card } = await makeCard({ charger: 'sensor.wb_b_setpoint' }, h);
  assert.match(card._error, /Carport Alfen/);
  const { card: other } = await makeCard({ charger: 'sensor.wb_a_setpoint' }, h);
  assert.equal(other._error, null);
});

test('42: a fixed compensation needs only the energy meter, no price entity or price history', async () => {
  const meter = meterRows(2026, 11, [[3, 18, 2], [10, 20, 1]]);
  const { card, hass } = await makeCard({ entities: { energy: 'sensor.e' }, settings: { default_tariff: 'fixed', fixed_price: 0.25 } },
    { states: { 'sensor.e': kwh }, series: { 'sensor.e': meter } });
  card._s.mode = 'month'; card._s.year = 2026; card._s.month = 11; card._afterChange('month'); await settle(card);
  assert.equal(card._error, null);
  assert.ok(!hass.calls.some(c => c.type === 'history/history_during_period' && c.entity_ids[0] !== 'sensor.e'));
  const T = card._report.totals;
  assert.equal(card._report.sessions.length, 2);
  assert.ok(Math.abs(T.kwh - 21.6) < 0.01);
  assert.equal(T.cost, E.round(21.6 * 0.25, 2));
  assert.ok(!card._data.historyNote, 'no "price history" note for a fixed tariff');
  // switching to Variable needs prices: without a price entity that is an error for this report
  card._s.tariff.model = 'variable'; card._afterChange('tariff.model'); await settle(card);
  assert.match(card._error, /need a price entity/);
});

for (const [unit, value] of [['EUR/kWh', 0.25], ['ct/kWh', 25], ['EUR/MWh', 250], ['€/kWh', 0.25], ['c/kWh', 25]]) {
  test(`42: the same price in ${unit} gives the same money`, async () => {
    const meter = meterRows(2026, 11, [[3, 18, 2]]);
    const from = E.zonedToUtc(2026, 10, 25, 0, 0, TZ), to = E.zonedToUtc(2026, 12, 5, 0, 0, TZ);
    const { card } = await makeCard({ entities: { energy: 'sensor.e', price: 'sensor.p' }, settings: { default_tariff: 'variable' } },
      { states: { 'sensor.e': kwh, 'sensor.p': price(unit) }, series: { 'sensor.e': meter, 'sensor.p': priceRows(from, to, value) } });
    card._s.year = 2026; card._s.month = 11; card._afterChange('month'); await settle(card);
    assert.equal(card._error, null);
    assert.ok(card._data.price.every(p => Math.abs(p.v - 0.25) < 1e-12));
    assert.equal(card._report.totals.cost, E.round(14.4 * 0.25, 2));
  });
}

test('42: price units are validated before money is computed', async () => {
  assert.equal(E.priceUnitFactor('EUR/kWh', 'EUR'), 1);
  assert.equal(E.priceUnitFactor('ct/kWh', 'EUR'), 0.01);
  assert.equal(E.priceUnitFactor('EUR/MWh', 'EUR'), 0.001);
  assert.equal(E.priceUnitFactor('EUR/Wh', 'EUR'), 1000);
  assert.equal(E.priceUnitFactor('USD/kWh', 'EUR'), null);   // another currency is not converted
  assert.equal(E.priceUnitFactor('', 'EUR'), null);
  assert.equal(E.priceUnitFactor('EUR', 'EUR'), null);
  const meter = meterRows(2026, 11, [[3, 18, 2]]);
  const { card } = await makeCard({ entities: { energy: 'sensor.e', price: 'sensor.p' }, settings: { default_tariff: 'variable' } },
    { states: { 'sensor.e': kwh, 'sensor.p': price('') }, series: { 'sensor.e': meter } });
  assert.match(card._error, /unit ""; expected EUR\/kWh, ct\/kWh or EUR\/MWh/);
  assert.equal(card._report, null);
  // settings.price_unit names the unit of a sensor without one
  const from = E.zonedToUtc(2026, 10, 25, 0, 0, TZ), to = E.zonedToUtc(2026, 12, 5, 0, 0, TZ);
  const { card: c2 } = await makeCard({ entities: { energy: 'sensor.e', price: 'sensor.p' }, settings: { default_tariff: 'variable', price_unit: 'ct/kWh' } },
    { states: { 'sensor.e': kwh, 'sensor.p': price('') }, series: { 'sensor.e': meter, 'sensor.p': priceRows(from, to, 25) } });
  c2._s.year = 2026; c2._s.month = 11; c2._afterChange('month'); await settle(c2);
  assert.equal(c2._report.totals.cost, E.round(14.4 * 0.25, 2));
  // a recorded state in another unit than the entity has now: converted with its own unit
  const rows = E.normalizePrice([{ s: '25', lu: 1000, a: { unit_of_measurement: 'ct/kWh' } }, { s: '0.3', lu: 2000 }, { s: '7', lu: 3000, a: { unit_of_measurement: 'GBP/kWh' } }],
    { factor: 1, currency: 'EUR' });
  assert.deepEqual(JSON.parse(JSON.stringify(rows.map(r => r.v))), [0.25, 0.3, null]);
  assert.equal(rows[2].unit_error, true);
});

/* ------------------------------------------- point 16: coverage and export */
test('16: price coverage of the report: part of the energy without a price', () => {
  const energy = meterRows(2026, 11, [[3, 18, 2]]).map(r => ({ t: r.lu * 1000, v: Number(r.s) }));
  const s = E.zonedToUtc(2026, 11, 3, 18, 0, TZ);
  const prices = priceRows(s - 86400000, s + H, 0.25).map(r => ({ t: r.lu * 1000, v: Number(r.s) }));
  prices.push({ t: s + H, v: null });   // the price sensor went unavailable after the first hour
  const rep = E.buildReport({ energy, price: prices }, E.monthRange(2026, 11, TZ), { model: 'variable' }, { vat_included: true, energy_tax_included: true, supplier_markup_included: true }, {});
  assert.equal(rep.totals.cost, null);
  assert.equal(rep.totals.cost_complete, false);
  assert.ok(Math.abs(rep.totals.price_coverage - 0.5) < 1e-6);
  assert.ok(Math.abs(rep.totals.kwh_priced - 7.2) < 1e-6);
  assert.ok(rep.totals.measured_coverage > 0.9 && rep.totals.measured_coverage <= 1);   // the first meter step is spread over its 5 minutes
  assert.match(R.coverageText(rep), /price was known for 50% of the energy/);
  const x = Buffer.from(R.xlsx(rep, { tz: TZ, locale: 'en', currency: 'EUR', info: {}, options: {}, entities: {}, hash: 'h', version: 't', priceText: '' }));
  assert.equal(x.slice(0, 2).toString(), 'PK');
});

test('16: an export is bound to the loaded report: changing period or tag during load or export does not mix them', async () => {
  const novMeter = meterRows(2026, 11, [[3, 18, 2]]);
  const decRows = meterRows(2026, 12, [[2, 18, 1]], Number(novMeter[novMeter.length - 1].s));
  const meter = novMeter.concat(decRows.slice(1));
  let hold = null;
  const gate = () => (hold ? hold.promise : null);
  const tagState = { state: '3', attributes: { unit_of_measurement: 'kWh', state_class: 'total_increasing', friendly_name: 'Card 1' } };
  const { card } = await makeCard({ entities: { energy: 'sensor.e' }, settings: { default_tariff: 'fixed', fixed_price: 0.25 },
    tags: [{ entity: 'sensor.goe_x_cards_0_energy', name: 'Work car' }] },
  { states: { 'sensor.e': kwh, 'sensor.goe_x_cards_0_energy': tagState }, series: { 'sensor.e': meter, 'sensor.goe_x_cards_0_energy': meter }, gate });
  Object.assign(card._s, { mode: 'month', year: 2026, month: 11 }); card._afterChange('month'); await settle(card);
  const nov = card._bound;
  assert.equal(nov.periodLabel, 'November 2026');
  assert.equal(nov.fileStem, 'EV_Charging_Report_2026-11');
  assert.ok(card._exportable());

  // 1. the selection changes while the new report loads: nothing of November is exportable under December's name
  hold = {}; hold.promise = new Promise(r => { hold.release = r; });
  card._s.month = 12; card._afterChange('month');
  await new Promise(r => setImmediate(r));
  assert.ok(card._loading);
  assert.equal(card._exportable(), null);
  assert.equal(card._report, null);
  await card._download('pdf'); card._exportArchive();
  assert.equal(saved.length, 0, 'no export while loading');

  // 2. a superseded load that ends late does not overwrite the newer selection
  const decHold = hold;
  hold = {}; hold.promise = new Promise(r => { hold.release = r; });
  card._s.tag = 'sensor.goe_x_cards_0_energy'; card._afterChange('tag');
  const tagHold = hold; hold = null;
  tagHold.release(); await settle(card);
  decHold.release(); await settle(card);
  assert.equal(card._bound.sel.tag, 'sensor.goe_x_cards_0_energy');
  assert.equal(card._bound.sel.month, 12);
  assert.equal(card._bound.fileStem, 'EV_Charging_Report_2026-12_Work-car');
  assert.equal(card._bound.tagLabel, 'Work car');
  const decReport = card._bound.report;

  // 3. the selection changes while an export is being built: the file keeps the report it was asked for
  let seen = null;
  const pdf = R.pdf;
  R.pdf = (rep, c) => { seen = { rep, c }; return new Uint8Array([37, 80, 68, 70]); };
  try {
    const pending = card._download('pdf');          // takes the bound report now, builds after an await
    card._s.month = 11; card._s.tag = ''; card._afterChange('month');
    await pending; await settle(card);
  } finally { R.pdf = pdf; }
  assert.equal(saved.length, 1);
  assert.equal(saved[0].name, 'EV_Charging_Report_2026-12_Work-car.pdf');
  assert.equal(seen.rep, decReport);
  assert.equal(seen.c.info.period_label, 'December 2026');
  assert.equal(seen.c.info.tag, 'Work car');
  assert.equal(seen.c.entities.energy, 'sensor.goe_x_cards_0_energy');
  // and the card now holds November without a tag, exported under that name
  assert.equal(card._bound.fileStem, 'EV_Charging_Report_2026-11');
  card._exportArchive();
  assert.equal(saved[1].name, 'EV_Charging_Report_2026-11_data.json');
  const body = JSON.parse(saved[1].blob.parts[0]);
  assert.equal(body.period_label, 'November 2026');
  assert.equal(body.period.from, E.monthRange(2026, 11, TZ).from);
  assert.equal(body.entities.energy, 'sensor.e');
});

test('A tag report keeps the charger meter to time the tag energy, and loads its history', async () => {
  const h = twoChargers({ 'sensor.goe_a_cards_0_energy': kwh });
  const { card, hass } = await makeCard({ charger: 'sensor.wb_a_setpoint', entities: { price: 'sensor.homeems_import_price' } }, h);
  card._s.tag = 'sensor.goe_a_cards_0_energy';
  const ent = card._cfg().entities;
  assert.equal(ent.energy, 'sensor.goe_a_cards_0_energy');
  assert.equal(ent.meter, 'sensor.goe_a_eto');
  await card._load(); await settle(card);
  assert.ok(hass.calls.some(m => m.type === 'history/history_during_period' && m.entity_ids[0] === 'sensor.goe_a_eto'));
  card._s.tag = '';
  assert.equal(card._cfg().entities.meter, undefined);
});

test('A report per car: the meters of its tags together, each session with its tag, in the card, the PDF and Excel', async () => {
  const card0 = meterRows(2026, 11, [[10, 20, 1]], 100), card1 = meterRows(2026, 11, [[12, 20, 1]], 40);
  const h = twoChargers({ 'sensor.goe_a_cards_0_energy': kwh, 'sensor.goe_a_cards_1_energy': kwh, 'sensor.goe_a_cards_2_energy': kwh });
  h.vehicles = [{ id: 'v1', name: 'ID.7', tags: ['1', '2'], charger: 'sensor.wb_a_setpoint' },
    { id: 'v2', name: 'Other', tags: ['1'], charger: 'sensor.wb_b_setpoint' }, { id: 'v3', name: 'No meter', tags: ['abc'], charger: null }];
  h.series = { 'sensor.goe_a_cards_0_energy': card0, 'sensor.goe_a_cards_1_energy': card1,
    'sensor.homeems_import_price': priceRows(Date.UTC(2026, 9, 25), Date.UTC(2026, 11, 2), 0.25) };
  const { card, hass } = await makeCard({ charger: 'sensor.wb_a_setpoint', entities: { price: 'sensor.homeems_import_price' } }, h);
  // the cars at this charger whose tags have a meter here (go-e card N is tag N + 1)
  assert.deepEqual(Array.from(card._cars(), c => [c.name, c.meters.map(m => m.entity).join()]),
    [['ID.7', 'sensor.goe_a_cards_0_energy,sensor.goe_a_cards_1_energy']]);
  Object.assign(card._s, { car: 'v1', tag: '', mode: 'month', year: 2026, month: 11 });
  const ent = card._cfg().entities;
  assert.equal(ent.tags.length, 2);
  assert.equal(ent.meter, 'sensor.goe_a_eto');
  await card._load(); await settle(card);
  for (const id of ['sensor.goe_a_cards_0_energy', 'sensor.goe_a_cards_1_energy'])
    assert.ok(hass.calls.some(m => m.type === 'history/history_during_period' && m.entity_ids[0] === id));
  const r = card._report;
  assert.deepEqual(Array.from(r.sessions, x => x.tags.join()), ['Tag 1', 'Tag 2']);
  assert.ok(Math.abs(r.totals.kwh - 14.4) < 1e-6);
  assert.match(card._bound.fileStem, /_ID-7$/);
  const b = card._exportable(); assert.ok(b);
  const c = await card._ctx(b, false);
  assert.equal(c.info.vehicle, 'ID.7'); assert.equal(c.info.tag, 'Tag 1, Tag 2');
  const xl = Buffer.from(R.xlsx(b.report, c)).toString('latin1');
  for (const t of ['Charging tag', 'Tag 1', 'Tag 2', 'ID.7']) assert.ok(xl.includes(t), t);
  const pdf = Buffer.from(R.pdf(b.report, c)).toString('latin1');
  assert.ok(pdf.includes('Charging tag') && pdf.includes('Tag 2'), 'the PDF has the tag column');
  // the old way still works: a report of one tag, without a tag column
  Object.assign(card._s, { car: '', tag: 'sensor.goe_a_cards_0_energy' });
  assert.equal(card._cfg().entities.tags, undefined);
});

test('No history note for a meter that only exists since later in the period (nothing older, not even statistics)', async () => {
  const from = E.zonedToUtc(2026, 12, 14, 15, 0, TZ);
  const rows = [{ s: '0', lu: from / 1000 }, { s: '1.5', lu: from / 1000 + 3600 }];
  const { card } = await makeCard({ entities: { energy: 'sensor.e', price: 'sensor.p' } },
    { states: { 'sensor.e': kwh, 'sensor.p': price('EUR/kWh') }, series: { 'sensor.e': rows, 'sensor.p': priceRows(E.zonedToUtc(2026, 11, 29, 0, 0, TZ), NOW, 0.25) } });
  assert.ok(card._data && card._data.newer && card._data.newer.energy);
  assert.equal(card._data.historyNote, null);
});

/* ------------------------------------------------------------ report options and translation */
const monthRows = () => meterRows(2026, 12, [[3, 18, 3], [9, 22, 4]]);
async function decemberCard(lang) {
  return makeCard({ entities: { energy: 'sensor.e' }, settings: { default_tariff: 'fixed', fixed_price: 0.3 } },
    { states: { 'sensor.e': kwh }, series: { 'sensor.e': monthRows() }, lang });
}

test('A changed report option goes into the export at once (not only after the next computation)', async () => {
  const { card } = await decemberCard('en');
  assert.ok(card._exportable());
  assert.equal(card._exportable().settings.options.quarters, false);
  // what the checkbox does: the option, then the computation the export is bound to
  card._s.options.quarters = true; card._compute();
  assert.equal(card._exportable().settings.options.quarters, true);
  const ctx = await card._ctx(card._exportable(), false);
  const pdf = Buffer.from(R.pdf(card._exportable().report, ctx)).toString('latin1');
  assert.ok(pdf.includes('QUARTER-HOUR DETAILS'));
});

test('Summary only: no session list, no quarters and no charts, in the PDF and in Excel', () => {
  const s = E.zonedToUtc(2026, 12, 3, 18, 0, TZ), energy = [{ t: s - H, v: 10 }];
  for (let t = s, v = 10; t <= s + 2 * H; t += 20000) { v += 7.2 * 20000 / H; energy.push({ t, v }); }
  const rep = E.buildReport({ energy, price: [] }, E.monthRange(2026, 12, TZ), { model: 'fixed', fixed_price: 0.3 }, { vat_included: true, energy_tax_included: true, supplier_markup_included: true }, {});
  const base = { tz: TZ, locale: 'en', currency: 'EUR', info: {}, entities: {}, hash: 'x', version: 't' };
  const pdf = o => Buffer.from(R.pdf(rep, Object.assign({}, base, { options: o }))).toString('latin1');
  const full = pdf({ graphs: true, quarters: true, times: true }), summary = pdf({ graphs: true, quarters: true, summary_only: true });
  for (const t of ['CHARGING SESSIONS', 'QUARTER-HOUR DETAILS', 'CHARTS']) { assert.ok(full.includes(t), t); assert.ok(!summary.includes('(' + t + ')'), t); }
  const xl = o => Buffer.from(R.xlsx(rep, Object.assign({}, base, { options: o }))).toString('latin1');
  assert.ok(xl({ quarters: true }).includes('Quarter Details'));
  const sx = xl({ quarters: true, summary_only: true });
  assert.ok(!sx.includes('Quarter Details') && !sx.includes('name="Charging Sessions"'));
  // start and end times only when asked for
  assert.ok(xl({ times: true }).includes('Start time') && !xl({}).includes('Start time'));
});

test('Dutch: the card, the PDF and the Excel speak Dutch, with every text translated', async () => {
  // every text that goes through the translation has a Dutch one
  const src = ['card.js', 'report.js'].map(f => fs.readFileSync(path.join(__dirname, '../src', f), 'utf8')).join('\n');
  const NL = ctx.I18n.DICT.nl.text, missing = [];
  const lit = `(['"])((?:\\\\.|(?!\\1).)*)\\1`;
  for (const re of [new RegExp(`(?:\\bL|\\))\\(\\s*${lit}`, 'g'), new RegExp(`\\bkv\\(\\s*${lit}`, 'g'), new RegExp(`header:\\s*${lit}`, 'g')])
    for (const m of src.matchAll(re)) { const k = m[2].replace(/\\(.)/g, '$1'); if (k && !(k in NL)) missing.push(k); }
  assert.deepEqual([...new Set(missing)], []);
  const { card } = await decemberCard('nl');
  const html = card.shadowRoot.innerHTML;
  for (const t of ['EV-laadrapporten', 'Totale energie', 'Rapportopties', 'Kwartierdetails opnemen', 'Taal van het rapport', 'december'])
    assert.ok(html.includes(t), t);
  for (const t of ['Total Energy', 'Report Options', 'Download Excel', '${']) assert.ok(!html.includes(t), t);
  // the exports in the report language: Dutch as Home Assistant, or English when chosen
  card._s.options.quarters = true; card._compute();
  let b = card._exportable(), c = await card._ctx(b, false);
  assert.equal(b.lang, 'nl'); assert.match(b.fileStem, /^EV_Laadrapport_2026-12/); assert.match(b.periodLabel, /^december 2026/);
  const pdf = Buffer.from(R.pdf(b.report, c)).toString('latin1');
  for (const t of ['DECLARATIE LAADKOSTEN EV', 'KWARTIERDETAILS', 'LAADSESSIES', 'Pagina 1 van']) assert.ok(pdf.includes(t), t);
  assert.ok(!pdf.includes('Page 1 of'));
  const xl = Buffer.from(R.xlsx(b.report, c)).toString('latin1');
  assert.ok(xl.includes('Samenvatting') && xl.includes('Kwartierdetails') && !xl.includes('name="Summary"'));
  card._s.options.lang = 'en'; card._compute();
  b = card._exportable(); c = await card._ctx(b, false);
  assert.equal(b.lang, 'en'); assert.match(b.fileStem, /^EV_Charging_Report_/);
  assert.ok(Buffer.from(R.pdf(b.report, c)).toString('latin1').includes('EV CHARGING REIMBURSEMENT REPORT'));
  // the notes of the engine are translated by pattern; an unknown one stays as it is
  const L = ctx.I18n.make('nl');
  assert.equal(L.msg('3 charged quarter(s) without a price.'), '3 geladen kwartier(en) zonder prijs.');
  assert.equal(L.msg('Something new.'), 'Something new.');
  assert.equal(ctx.I18n.make('en')('Total'), 'Total');
});

/* ------------------------------------------------------------ an archive */
const pick = (card, what) => { Object.assign(card._s, what); card._afterChange('month'); return settle(card); };
const archiveOf = card => { card._exportArchive(); return saved.pop().blob.parts[0]; };
const openArchive = (card, text) => card._importArchive({ name: 'a.json', text: async () => text });
const outcome = card => ({ totals: card._report.totals, quality: card._report.quality, hash: card._hash, sessions: card._report.sessions.map(s => [s.start, s.end, s.kwh, s.cost]) });
const same = (a, b) => assert.deepEqual(JSON.parse(JSON.stringify(a)), JSON.parse(JSON.stringify(b)));

test('An archive of a custom period opens with exactly that period, and another part of it can be chosen', async () => {
  const h = { states: { 'sensor.e': kwh }, series: { 'sensor.e': meterRows(2026, 11, [[6, 18, 1], [10, 18, 2], [11, 18, 2]]) } };
  const conf = { entities: { energy: 'sensor.e' }, settings: { default_tariff: 'fixed', fixed_price: 0.25 } };
  let { card } = await makeCard(conf, h);
  const november = { mode: 'custom', fromDate: '2026-11-05', fromTime: '00:00', toDate: '2026-11-10', toTime: '00:00' };
  await pick(card, november);
  const before = outcome(card), label = card._bound.periodLabel;
  assert.equal(before.sessions.length, 2);
  const text = archiveOf(card);
  ({ card } = await makeCard(conf, h));
  await openArchive(card, text);
  assert.equal(card._error, null);
  same(outcome(card), before);
  assert.equal(card._bound.periodLabel, label);
  same(Object.fromEntries(Object.keys(november).map(k => [k, card._s[k]])), november);
  // another part of the archive
  await pick(card, { toDate: '2026-11-08' });
  assert.equal(card._report.sessions.length, 1);
  assert.equal(card._bound.periodLabel, card._periodLabel());
  assert.ok(!card._report.issues.some(i => i.code === 'archive_window'));
  card._openState = false; card._render();
  assert.ok(card.shadowRoot.innerHTML.includes(card._bound.periodLabel));
  // what is not in it is said
  await pick(card, { mode: 'month', year: 2026, month: 12 });
  assert.equal(card._bound.periodLabel, 'December 2026');
  assert.ok(card._report.issues.some(i => i.code === 'archive_window'));
  await pick(card, { mode: 'custom', fromDate: '2026-11-09', toDate: '2026-11-01' });
  assert.match(card._error, /valid period/); assert.equal(card._exportable(), null);
  await pick(card, { toDate: '2026-11-10' });
  assert.equal(card._error, null); assert.equal(card._report.sessions.length, 1);
});

test('With an archive open the charger and the tag are those of the archive, on the card and in the exports', async () => {
  const h = twoChargers({ 'sensor.goe_a_cards_0_energy': kwh });
  h.states['sensor.goe_a_cards_1_energy'] = kwh;
  h.series = Object.fromEntries(['sensor.goe_a_eto', 'sensor.goe_a_cards_0_energy', 'sensor.goe_a_cards_1_energy'].map(id => [id, meterRows(2026, 12, [[3, 18, 2]])]));
  h.vehicles = [{ id: 'v', name: 'Blue car', tags: ['2'], charger: null }];
  const open = async (mine, archive) => {
    const { card } = await makeCard({ settings: { default_tariff: 'fixed' } }, h);
    await pick(card, { charger: 'sensor.wb_a_setpoint', ...mine });
    if (archive) await openArchive(card, archive);
    return card;
  };
  const controls = card => ['data-path="charger"', 'data-subject'].map(x => card.shadowRoot.innerHTML.includes(x));
  const printed = async card => { const i = (await card._ctx(card._exportable(), false)).info; return [i.tag, i.vehicle, card._bound.fileStem]; };
  const tag = await open({ tag: 'sensor.goe_a_cards_0_energy' }), car = await open({ car: 'v' }), all = await open({});
  same(controls(tag), [true, true]);
  for (const [was, is] of [[tag, car], [car, tag], [all, car]]) {
    const text = archiveOf(was), card = await open({ tag: is._s.tag, car: is._s.car }, text);
    same(controls(card), [false, false]);
    same(await printed(card), await printed(was));
    assert.ok(card.shadowRoot.innerHTML.match(/<div class="sub">[^]*?<\/div>/)[0].includes(was._bound.entities.energy));
    // one of an older version, which does not say whose it is: from its meters, not from the live card
    const old = JSON.parse(text); delete old.subject;
    const again = await open({ tag: is._s.tag, car: is._s.car }, JSON.stringify(old));
    assert.equal((await printed(again))[0], (await printed(was))[0]);
  }
});

test('An archive of one tag gives the same times, costs and fingerprint as the report it was made from', async () => {
  const meter = meterRows(2026, 11, [[10, 18, 2]], 500), at = (mo, d, h) => E.zonedToUtc(2026, mo, d, h, 0, TZ);
  const prices = [];
  for (let t = at(10, 25, 0); t < at(12, 5, 0); t += 900000) { const l = E.localParts(t, TZ).h; prices.push({ s: l >= 18 && l < 20 ? '0.40' : '0.10', lu: t / 1000 }); }
  const h = twoChargers({ 'sensor.goe_a_cards_0_energy': kwh });
  h.series = { 'sensor.goe_a_eto': meter, 'sensor.homeems_import_price': prices,
    'sensor.goe_a_cards_0_energy': [{ s: '10', lu: at(10, 20, 0) / 1000 }, { s: '24.4', lu: at(11, 10, 23) / 1000 }] };
  let { card } = await makeCard({ charger: 'sensor.wb_a_setpoint' }, h);
  await pick(card, { tag: 'sensor.goe_a_cards_0_energy', year: 2026, month: 11 });
  const before = outcome(card), text = archiveOf(card);
  assert.equal(before.totals.cost, 5.76);
  ({ card } = await makeCard({ charger: 'sensor.wb_a_setpoint' }, h));
  await openArchive(card, text);
  same(outcome(card), before);
  assert.equal(card._s.archive.integrity, true);
  // the fingerprint is of all the data the report was made from
  card._data.meter[1].v += 0.001; card._data.hash = null; card._compute();
  assert.notEqual(card._hash, before.hash);
});

/* ------------------------------------------------ settings and what is kept */
const persisted = () => new Promise(r => setTimeout(r, 700));
test('A setting changed in the dashboard counts, also after the card was used; what was chosen on the card stays', async () => {
  const h = { states: { 'sensor.e': kwh }, series: { 'sensor.e': meterRows(2026, 12, [[10, 18, 2]]) }, user: {} };
  const conf = settings => ({ entities: { energy: 'sensor.e' }, settings: { default_tariff: 'fixed', fixed_price: 0.25, ...settings } });
  let { card } = await makeCard(conf({ session_pause_minutes: 10 }), h);
  card._s.tariff.variable_markup_percent = 5; card._s.info.employee = 'A. Name'; card._s.options.quarters = true;
  await pick(card, { year: 2026, month: 11 });
  await persisted();
  const changed = conf({ fixed_price: 0.35, session_pause_minutes: 45, meter_certified: true });
  ({ card } = await makeCard(changed, h));
  assert.equal(card._s.tariff.fixed_price, 0.35); assert.equal(card._s.engine.session_pause_minutes, 45); assert.equal(card._s.info.meter_certified, true);
  assert.equal(card._s.tariff.variable_markup_percent, 5); assert.equal(card._s.info.employee, 'A. Name'); assert.equal(card._s.options.quarters, true);
  assert.equal(card._s.month, 12); // the month of today, not the one last looked at
  assert.equal(card._report.sessions.length, 1);
  // a price chosen on the card after that stays, as long as the dashboard does not change
  card._s.tariff.fixed_price = 0.40; card._afterChange('tariff.fixed_price'); await persisted();
  ({ card } = await makeCard(changed, h));
  assert.equal(card._s.tariff.fixed_price, 0.40);
});

test('What an older version kept: the own choices stay, the detection and the month follow the dashboard', async () => {
  const kept = { mode: 'custom', year: 2025, month: 2, fromDate: '2025-02-01', toDate: '2025-02-10', tariff: { model: 'fixed', fixed_price: 0.5 }, engine: { session_pause_minutes: 10 }, info: { employee: 'A. Name' } };
  const h = { states: { 'sensor.e': kwh }, user: { 'homeems_ev_report:default:sensor_e': kept } };
  const { card } = await makeCard({ entities: { energy: 'sensor.e' }, settings: { default_tariff: 'variable', session_pause_minutes: 45 } }, h);
  same([card._s.mode, card._s.year, card._s.month, card._s.fromDate], ['month', 2026, 12, '']);
  assert.equal(card._s.engine.session_pause_minutes, 45);
  same([card._s.tariff.model, card._s.tariff.fixed_price, card._s.info.employee], ['fixed', 0.5, 'A. Name']);
  // a change in the dashboard after that counts, also when nothing was touched on the card in between
  await persisted();
  const next = await makeCard({ entities: { energy: 'sensor.e' }, settings: { default_tariff: 'variable', fixed_price: 0.35 } }, h);
  same([next.card._s.tariff.model, next.card._s.tariff.fixed_price], ['fixed', 0.35]);
});

test('A card added with two chargers loads the charger that is chosen on it, also when it was saved with empty entities', async () => {
  const h = twoChargers();
  h.series = { 'sensor.alfen_b_energy': meterRows(2026, 12, [[10, 18, 2]]) };
  const stub = Card.getStubConfig(fakeHass(h));
  for (const entities of [stub.entities, { energy: '', price: '', power: '', status: '' }]) {
    const { card } = await makeCard(Object.assign({}, stub, { entities }), h);
    assert.match(card._error, /choose the charger/);
    await pick(card, { charger: 'sensor.wb_b_setpoint' });
    assert.equal(card._error, null);
    assert.equal(card._cfg().entities.energy, 'sensor.alfen_b_energy');
    assert.equal(card._cfg().entities.price, 'sensor.homeems_import_price');
  }
  // without a HomeEMS charger the sensors found are filled in, and nothing empty
  same(Card.getStubConfig(fakeHass({ states: { 'sensor.goe_x_eto': kwh } })).entities, { energy: 'sensor.goe_x_eto' });
});

test('A report per car and one of the charger agree on the last hour before the history starts', async () => {
  const start = E.zonedToUtc(2026, 11, 20, 0, 0, TZ), hour = [];
  for (let t = E.zonedToUtc(2026, 10, 30, 0, 0, TZ), v = 100; t < start; t += H) { if (t === start - H) v += 11; hour.push({ start: t, end: t + H, state: v }); }
  const rows = [{ s: '111', lu: (start + 60000) / 1000 }, { s: '111.0001', lu: (start + 5 * H) / 1000 }];
  const sessions = [];
  for (const car of ['', 'v']) {
    const id = car ? 'sensor.goe_a_cards_0_energy' : 'sensor.e';
    const { card } = await makeCard({ entities: { energy: 'sensor.e' }, settings: { default_tariff: 'fixed' } }, { states: { 'sensor.e': kwh, 'sensor.goe_a_cards_0_energy': kwh },
      series: { [id]: rows }, stats: { [id]: { hour } }, vehicles: [{ id: 'v', name: 'Car', tags: ['1'], charger: null }] });
    await pick(card, { car, year: 2026, month: 11 });
    assert.ok(!card._report.sessions[0].flags.some(f => f.level === 'error'));
    sessions.push(outcome(card).sessions);
  }
  same(sessions[0][0].slice(0, 2), [start - H, start]);
  same(sessions[1], sessions[0]);
});

test('A session still charging ends now, not at the end of the month', async () => {
  const s = NOW - H, energy = [{ s: '10', lu: (s - H) / 1000 }];
  for (let t = s + 60000, v = 10; t <= NOW; t += 60000) { v += 0.12; energy.push({ s: v.toFixed(2), lu: t / 1000 }); }
  const { card } = await makeCard({ entities: { energy: 'sensor.e', power: 'sensor.p' }, settings: { default_tariff: 'fixed' } }, {
    states: { 'sensor.e': kwh, 'sensor.p': { state: '7200', attributes: { unit_of_measurement: 'W' } } },
    series: { 'sensor.e': energy, 'sensor.p': [{ s: '0', lu: (s - H) / 1000 }, { s: '7200', lu: s / 1000 }] } });
  assert.equal(card._report.sessions[0].end, NOW);
  // a session with very many power values can be opened
  for (let i = 0; i < 200000; i++) card._data.power.push({ t: s + i * 17, v: 7200 });
  card._openState = true; card._open.add(card._report.sessions[0].id); card._render();
  assert.match(card.shadowRoot.innerHTML, /<polyline class="pw"/);
});

/* ------------------------------------------------------ language and times */
test('Dates and numbers of the exports follow the report language; the card keeps those of Home Assistant', async () => {
  const h = { states: { 'sensor.e': kwh }, series: { 'sensor.e': meterRows(2026, 4, [[3, 18, 2]]) } };
  const texts = async (settings, lang) => {
    const { card } = await makeCard({ entities: { energy: 'sensor.e' }, settings: { default_tariff: 'fixed', ...settings } }, h);
    card._s.options.lang = lang; card._s.options.graphs = true;
    await pick(card, { mode: 'custom', fromDate: '2026-04-01', toDate: '2026-04-30' });
    const b = card._exportable();
    return { pdf: Buffer.from(R.pdf(b.report, await card._ctx(b, false))).toString('latin1'), html: card.shadowRoot.innerHTML, label: b.periodLabel };
  };
  const nl = await texts({}, 'nl');
  assert.ok(nl.pdf.includes('(03-04-2026)') && nl.pdf.includes('14,40') && !nl.pdf.includes('04/03/2026'));
  assert.ok(nl.pdf.includes('(03-04)')); // the label of a chart
  assert.match(nl.label, /^01-04-2026 00:00/);
  assert.ok(nl.html.includes('04/03/2026'));
  assert.ok((await texts({}, '')).pdf.includes('(04/03/2026)'));
  assert.ok((await texts({}, 'en')).pdf.includes('(03/04/2026)'));
  assert.ok((await texts({ locale: 'de' }, 'nl')).pdf.includes('(03.04.2026)'));
});

test('The bars of a chart are labelled with the day and month, also where a date starts with the year', () => {
  assert.equal(R.fmt({ tz: TZ, locale: 'sv' }).dm(Date.UTC(2026, 3, 3)), '03/04');
  assert.equal(R.fmt({ tz: TZ, locale: 'nl-NL' }).dm(Date.UTC(2026, 3, 3)), '03-04');
});

test('The times in the data quality notes are local, in the card, the PDF and Excel, in any currency', async () => {
  const s = E.zonedToUtc(2026, 12, 3, 18, 0, TZ);
  const rows = [{ s: '10', lu: (s - H) / 1000 }, { s: '20', lu: s / 1000 }, { s: '2', lu: (s + 60000) / 1000 }, { s: '4', lu: (s + 30 * 60000) / 1000 }];
  for (const currency of ['EUR', 'USD']) {
    const { card } = await makeCard({ entities: { energy: 'sensor.e' }, settings: { default_tariff: 'fixed' } }, { states: { 'sensor.e': kwh }, series: { 'sensor.e': rows }, lang: 'nl', currency });
    const b = card._exportable(), c = await card._ctx(b, false);
    const all = { card: card.shadowRoot.innerHTML, xlsx: Buffer.from(R.xlsx(b.report, c)).toString('latin1'), pdf: Buffer.from(R.pdf(b.report, c)).toString('latin1').replace(/\) Tj ET[^(]*\(/g, ' ') };
    for (const [k, t] of Object.entries(all)) {
      assert.ok(t.includes('03-12-2026 18:01'), `${currency} ${k}`);
      assert.ok(!/T\d\d:\d\d:\d\dZ[^<]/.test(t.replace(/<dcterms.*?<\/dcterms:created>/, '')), `${currency} ${k}`);
    }
  }
});
