// Run: node --test test/
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

// Load the engine exactly as it ships inside the card.
const ctx = { Intl, TextEncoder, Date, Math, Number };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, '../src/engine.js'), 'utf8') + '\nthis.Engine = Engine;', ctx);
const E = ctx.Engine;

const TZ = 'Europe/Amsterdam';
const MIN = 60000;
const at = (y, mo, d, h, mi) => E.zonedToUtc(y, mo, d, h, mi, TZ);
const close = (a, b, eps = 1e-9, msg) => assert.ok(Math.abs(a - b) <= eps, `${msg || ''} expected ${b}, got ${a}`);

// Build a meter that charges at constant kW between s and e, reporting every `step` ms.
function meter(segments, startValue = 1000, step = 10000) {
  const pts = [{ t: segments[0].s - 3600000, v: startValue }];
  let v = startValue;
  for (const seg of segments) {
    for (let t = seg.s + step; t <= seg.e; t += step) {
      v += seg.kw * step / 3600000;
      pts.push({ t, v });
    }
    if ((seg.e - seg.s) % step) { v += seg.kw * ((seg.e - seg.s) % step) / 3600000; pts.push({ t: seg.e, v }); }
  }
  return pts;
}
function status(segments) {
  const pts = [{ t: segments[0].s - 3600000, v: false }];
  for (const seg of segments) { pts.push({ t: seg.s, v: true }); pts.push({ t: seg.e, v: false }); }
  return pts;
}
function flatPrices(from, to, fn) {
  const out = [];
  for (let t = E.floorQ(from); t < to; t += E.Q) out.push({ t, v: fn(t) });
  return out;
}
const PC = { vat_included: true, energy_tax_included: true, supplier_markup_included: true };
const month = E.monthRange(2026, 11, TZ);

test('VAST: 40 kWh × €0,30 = €12,00', () => {
  const s = at(2026, 11, 12, 18, 0), e = s + 4 * 3600000;           // 10 kW × 4 h
  const input = { energy: meter([{ s, e, kw: 10 }]), status: status([{ s, e }]), price: flatPrices(s - 3600000, e + 3600000, () => 0.9) };
  const r = E.buildReport(input, month, { model: 'fixed', fixed_price: 0.30 }, PC, {});
  assert.equal(r.sessions.length, 1);
  close(r.sessions[0].kwh, 40, 1e-6);
  assert.equal(r.sessions[0].cost, 12.00);
  assert.equal(r.totals.cost, 12.00);
});

test('VAST+: three examples from the specification', () => {
  for (const [peak, expected] of [[0.40, 0.50], [0.55, 0.60], [0.62, 0.67]]) {
    const s = at(2026, 11, 3, 10, 0), e = s + 3600000;
    const input = { energy: meter([{ s, e, kw: 10 }]), status: status([{ s, e }]),
      price: flatPrices(s - 7200000, e + 7200000, t => (t === s + 30 * MIN ? peak : 0.20)) };
    const r = E.buildReport(input, month, { model: 'fixed_plus', fixed_price: 0.50, fixed_plus_margin: 0.05 }, PC, {});
    close(r.sessions[0].session_tariff, expected, 1e-9, `peak ${peak}`);
    assert.equal(r.sessions[0].cost, E.round(10 * expected, 2));
  }
});

test('VAST+: each session uses only its own highest price', () => {
  const a = at(2026, 11, 3, 10, 0), b = at(2026, 11, 4, 10, 0);
  const input = { energy: meter([{ s: a, e: a + 3600000, kw: 10 }, { s: b, e: b + 3600000, kw: 10 }]),
    status: status([{ s: a, e: a + 3600000 }, { s: b, e: b + 3600000 }]),
    price: flatPrices(a - 7200000, b + 7200000, t => (t >= a && t < a + 3600000 ? 0.80 : 0.20)) };
  const r = E.buildReport(input, month, { model: 'fixed_plus', fixed_price: 0.50, fixed_plus_margin: 0.05 }, PC, {});
  assert.equal(r.sessions.length, 2);
  close(r.sessions[0].session_tariff, 0.85);
  close(r.sessions[1].session_tariff, 0.50);
});

test('VAST+: a high price in a quarter without energy is ignored', () => {
  const s = at(2026, 11, 5, 10, 0), e = s + 3600000;
  // charging pauses (status on, no energy) during 10:30-10:45 where price spikes
  const input = { energy: meter([{ s, e: s + 30 * MIN, kw: 10 }, { s: s + 45 * MIN, e, kw: 10 }]),
    status: status([{ s, e }]),
    price: flatPrices(s - 3600000, e + 3600000, t => (t === s + 30 * MIN ? 2.00 : 0.30)) };
  const r = E.buildReport(input, month, { model: 'fixed_plus', fixed_price: 0.20, fixed_plus_margin: 0.05 }, PC, {});
  close(r.sessions[0].session_tariff, 0.35);
});

test('VARIABEL: €0,25 + 10% + €0,03 = €0,305', () => {
  close(E.applyVariableMarkup(0.25, 10, 0.03), 0.305, 1e-12);
});

test('VARIABEL: negative price — percentage markup never becomes a discount', () => {
  close(E.applyVariableMarkup(-0.10, 10, 0.03), -0.06, 1e-12);   // -0.10 + 0.01 + 0.03
  close(E.applyVariableMarkup(-0.10, 0, 0), -0.10, 1e-12);
  assert.ok(E.applyVariableMarkup(-0.10, 10, 0) > -0.10);
});

test('VARIABEL: negative_prices = zero clamps the base price', () => {
  const s = at(2026, 11, 8, 13, 0), e = s + 3600000;
  const input = { energy: meter([{ s, e, kw: 4 }]), status: status([{ s, e }]), price: flatPrices(s - 3600000, e + 3600000, () => -0.05) };
  const pass = E.buildReport(input, month, { model: 'variable', variable_markup_percent: 0, variable_markup_fixed: 0, negative_prices: 'pass' }, PC, {});
  const zero = E.buildReport(input, month, { model: 'variable', variable_markup_percent: 0, variable_markup_fixed: 0, negative_prices: 'zero' }, PC, {});
  assert.equal(pass.sessions[0].cost, -0.20);
  assert.equal(zero.sessions[0].cost, 0);
});

test('VARIABEL: energy-weighted average, not the mean of quarter prices', () => {
  const s = at(2026, 11, 9, 20, 0);
  // 30 min at 11 kW (price 0.20) then 30 min at 1 kW (price 0.60)
  const input = { energy: meter([{ s, e: s + 30 * MIN, kw: 11 }, { s: s + 30 * MIN, e: s + 60 * MIN, kw: 1 }]),
    status: status([{ s, e: s + 60 * MIN }]),
    price: flatPrices(s - 3600000, s + 7200000, t => (t < s + 30 * MIN ? 0.20 : 0.60)) };
  const r = E.buildReport(input, month, { model: 'variable', variable_markup_percent: 0, variable_markup_fixed: 0 }, PC, {});
  const ses = r.sessions[0];
  close(ses.kwh, 6, 1e-6);
  close(ses.cost_raw, 5.5 * 0.20 + 0.5 * 0.60, 1e-6);          // 1.40
  close(ses.avg_price, 1.40 / 6, 1e-6);                         // 0.2333, not 0.40
});

test('Quarter split: 12:07–12:38 over three quarters, sum equals meter total', () => {
  const s = at(2026, 11, 10, 12, 7), e = at(2026, 11, 10, 12, 38);
  const input = { energy: meter([{ s, e, kw: 7.75 }], 500, 5000), status: status([{ s, e }]), price: flatPrices(s - 3600000, e + 3600000, () => 0.3) };
  const r = E.buildReport(input, month, { model: 'variable', variable_markup_percent: 0, variable_markup_fixed: 0 }, PC, {});
  const q = r.sessions[0].quarters;
  assert.deepEqual(Array.from(q, x => x.start), [at(2026, 11, 10, 12, 0), at(2026, 11, 10, 12, 15), at(2026, 11, 10, 12, 30)]);
  close(q[0].kwh, 7.75 * 8 / 60, 1e-6);
  close(q[1].kwh, 7.75 * 15 / 60, 1e-6);
  close(q[2].kwh, 7.75 * 8 / 60, 1e-6);
  close(q.reduce((a, x) => a + x.kwh, 0), r.sessions[0].meter_end - r.sessions[0].meter_start, 1e-9);
});

test('Midnight and month boundary: no double counting between months', () => {
  const s = at(2026, 11, 30, 23, 30), e = at(2026, 12, 1, 0, 30);   // 1 h at 6 kW
  const input = { energy: meter([{ s, e, kw: 6 }]), status: status([{ s, e }]), price: flatPrices(s - 3600000, e + 3600000, () => 0.25) };
  const T = { model: 'variable', variable_markup_percent: 0, variable_markup_fixed: 0 };
  const nov = E.buildReport(input, E.monthRange(2026, 11, TZ), T, PC, {});
  const dec = E.buildReport(input, E.monthRange(2026, 12, TZ), T, PC, {});
  close(nov.totals.kwh, 3, 1e-6);
  close(dec.totals.kwh, 3, 1e-6);
  assert.ok(nov.sessions[0].partial && dec.sessions[0].partial);
  close(nov.sessions[0].meter_end, dec.sessions[0].meter_start, 1e-9);
});

test('DST: October 2026 has 745 hours and a session across 03:00→02:00 is complete', () => {
  const oct = E.monthRange(2026, 10, TZ);
  assert.equal((oct.to - oct.from) / 3600000, 745);
  const s = at(2026, 10, 25, 1, 30), e = s + 3 * 3600000;           // real 3 hours
  const input = { energy: meter([{ s, e, kw: 4 }]), status: status([{ s, e }]), price: flatPrices(s - 3600000, e + 3600000, () => 0.2) };
  const r = E.buildReport(input, oct, { model: 'fixed', fixed_price: 0.3 }, PC, {});
  close(r.sessions[0].kwh, 12, 1e-6);
  assert.equal(r.sessions[0].quarters.length, 12);
});

test('Pause handling: short pause merges, long pause splits', () => {
  const s = at(2026, 11, 14, 9, 0);
  const mk = gapMin => ({ energy: meter([{ s, e: s + 30 * MIN, kw: 7 }, { s: s + (30 + gapMin) * MIN, e: s + (60 + gapMin) * MIN, kw: 7 }]),
    status: status([{ s, e: s + 30 * MIN }, { s: s + (30 + gapMin) * MIN, e: s + (60 + gapMin) * MIN }]),
    price: flatPrices(s - 3600000, s + 4 * 3600000, () => 0.3) });
  const T = { model: 'fixed', fixed_price: 0.3 };
  assert.equal(E.buildReport(mk(5), month, T, PC, { session_pause_minutes: 10 }).sessions.length, 1);
  assert.equal(E.buildReport(mk(25), month, T, PC, { session_pause_minutes: 10 }).sessions.length, 2);
});

test('Missing price: session cost is null and flagged as error', () => {
  const s = at(2026, 11, 15, 9, 0), e = s + 3600000;
  const input = { energy: meter([{ s, e, kw: 7 }]), status: status([{ s, e }]),
    price: [{ t: s - 3600000, v: 0.3 }, { t: s + 15 * MIN, v: null }, { t: s + 30 * MIN, v: 0.3 }] };
  const r = E.buildReport(input, month, { model: 'variable', variable_markup_percent: 0, variable_markup_fixed: 0 }, PC, {});
  assert.equal(r.sessions[0].cost, null);
  assert.ok(r.sessions[0].flags.some(f => f.code === 'missing_price'));
  assert.equal(r.totals.cost, null);
  assert.equal(r.quality, 'error');
});

test('Meter reset is detected and not counted as negative energy', () => {
  const s = at(2026, 11, 16, 9, 0), e = s + 3600000;
  const m = meter([{ s, e, kw: 7 }]);
  m.push({ t: e + 60 * MIN, v: 0 });
  const input = { energy: m, status: status([{ s, e }]), price: flatPrices(s - 3600000, e + 7200000, () => 0.3) };
  const r = E.buildReport(input, month, { model: 'fixed', fixed_price: 0.3 }, PC, {});
  assert.ok(r.issues.some(i => i.code === 'meter_decrease'));
  close(r.totals.kwh, 7, 1e-6);
});

test('Meter only: sessions detected without status or power', () => {
  const s = at(2026, 11, 17, 9, 0), e = s + 3600000;
  const input = { energy: meter([{ s, e, kw: 7 }]), price: flatPrices(s - 3600000, e + 3600000, () => 0.3) };
  const r = E.buildReport(input, month, { model: 'fixed', fixed_price: 0.3 }, PC, {});
  assert.equal(r.activity_source, 'meter');
  assert.equal(r.sessions.length, 1);
  close(r.sessions[0].kwh, 7, 1e-6);
});

test('Gap in meter readings: distributed by power history and marked interpolated', () => {
  const s = at(2026, 11, 18, 9, 0);
  // meter only reports at s and s+60min (7 kWh), power shows charging only 09:30-10:00 at 14 kW
  const energy = [{ t: s - 3600000, v: 100 }, { t: s + 60 * MIN, v: 107 }];
  const power = [{ t: s - 3600000, v: 0 }, { t: s + 30 * MIN, v: 14000 }, { t: s + 60 * MIN, v: 0 }];
  const r = E.buildReport({ energy, power, price: flatPrices(s - 3600000, s + 7200000, () => 0.3) }, month,
    { model: 'fixed', fixed_price: 0.3 }, PC, {});
  const q = r.sessions[0].quarters;
  assert.deepEqual(Array.from(q, x => x.start), [s + 30 * MIN, s + 45 * MIN]);
  close(q[0].kwh, 3.5, 1e-9);
  close(q[0].interpolated_kwh, 3.5, 1e-9);
  assert.ok(r.sessions[0].flags.some(f => f.code === 'interpolated'));
});

test('Implausible meter jump is flagged as error', () => {
  const s = at(2026, 11, 19, 9, 0);
  const energy = [{ t: s - 3600000, v: 100 }, { t: s, v: 100 }, { t: s + 10000, v: 150 }];
  const r = E.buildReport({ energy, price: flatPrices(s - 3600000, s + 7200000, () => 0.3) }, month, { model: 'fixed', fixed_price: 0.3 }, PC, {});
  assert.ok(r.issues.some(i => i.code === 'implausible_step'));
  assert.equal(r.quality, 'error');
});

test('Price snapping: change logged seconds after the quarter starts applies to that quarter', () => {
  const q0 = at(2026, 11, 20, 12, 0);
  const rows = [{ s: '0.40', lu: (q0 + 3200) / 1000 }, { s: '0.50', lu: (q0 + E.Q + 2500) / 1000 }];
  const p = E.normalizePrice(rows);
  assert.equal(p[0].t, q0);
  assert.equal(E.priceAt(p, q0 + E.Q).price, 0.50);
  // attribute timestamp wins when present
  const p2 = E.normalizePrice([{ s: '0.7', lu: (q0 + 90000) / 1000, a: { timestamp: new Date(q0).toISOString() } }]);
  assert.equal(p2[0].t, q0);
});

test('Price composition: market price + markup + tax + VAT, no double counting', () => {
  const pc = { vat_included: false, vat_percent: 21, energy_tax_included: false, energy_tax_eur_kwh: 0.11085 / 1.21,
               supplier_markup_included: false, supplier_markup_eur_kwh: 0.01815 / 1.21 };
  close(E.consumerPrice(0.57075, pc), 0.57075 * 1.21 + 0.11085 + 0.01815, 1e-9);
  close(E.consumerPrice(0.81961, PC), 0.81961, 1e-12);
});

test('Exclusion: excluded sessions are listed but not totalled', () => {
  const a = at(2026, 11, 21, 9, 0), b = at(2026, 11, 22, 9, 0);
  const input = { energy: meter([{ s: a, e: a + 3600000, kw: 5 }, { s: b, e: b + 3600000, kw: 5 }]),
    status: status([{ s: a, e: a + 3600000 }, { s: b, e: b + 3600000 }]), price: flatPrices(a - 3600000, b + 7200000, () => 0.3) };
  const first = E.buildReport(input, month, { model: 'fixed', fixed_price: 0.3 }, PC, {});
  const r = E.buildReport(input, month, { model: 'fixed', fixed_price: 0.3 }, PC, {}, [first.sessions[0].id]);
  assert.equal(r.sessions.length, 2);
  assert.equal(r.totals.sessions, 1);
  close(r.totals.kwh, 5, 1e-6);
});

test('SHA-256 matches a known vector', () => {
  assert.equal(E.sha256('abc'), 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad');
  assert.equal(E.sha256(''), 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855');
});

test('a session runs from plugging in to unplugging, pauses included; meter dips and blips are no errors', () => {
  const t0 = at(2026, 11, 14, 20, 0), m = x => t0 + x * MIN;
  // go-e car status: Idle, Wait for car, Charging, Complete (paused), Charging, ..., Idle
  const rows = [[0, 'Idle'], [2, 'Wait for car'], [5, 'Charging'], [20, 'Complete'], [21, 'Charging'], [27, 'Idle'],
    [57, 'unavailable'], [57.02, 'Idle'], [61, 'Wait for car'], [62, 'Charging'], [66, 'Complete'], [67, 'Charging'],
    [80, 'Complete'], [90, 'Charging'], [114, 'Idle'], [135, 'Wait for car'], [136, 'Charging'], [140, 'Complete'],
    [165, 'Charging'], [180, 'Complete']].map(([x, s]) => ({ lu: m(x) / 1000, s }));
  const segs = [[5, 20], [21, 27], [62, 66], [67, 80], [90, 114], [136, 140], [165, 180]].map(([a, b]) => ({ s: m(a), e: m(b), kw: 3.3 }));
  const energy = meter(segs, 10);
  const i = energy.findIndex(p => p.t >= m(100));
  energy.splice(i + 1, 0, { t: energy[i].t + 2000, v: energy[i].v - 0.06 });  // a reading a little low for a moment
  energy.splice(5, 0, { t: m(57), v: null });                                   // the meter gone for a second
  const input = { energy, status: E.normalizeStatus(rows), plug: E.normalizePlug(rows),
    price: flatPrices(m(-60), m(240), () => 0.3) };
  const r = E.buildReport(input, { from: m(-60), to: m(240) }, { model: 'fixed', fixed_price: 0.30 }, PC, {});
  assert.equal(r.activity_source, 'plug');
  assert.equal(r.sessions.length, 3);
  close(r.sessions[0].start, m(2), 1, 'plugged in');
  close(r.sessions[1].end, m(114), 1, 'unplugged');
  assert.ok(r.sessions[2].end <= m(180) + 1000, 'still plugged in: to its last energy');
  const kwh = segs.reduce((a, s) => a + 3.3 * (s.e - s.s) / 3600000, 0);
  close(r.totals.kwh, kwh, 1e-6, 'the dip counts nothing twice');
  assert.equal(JSON.stringify(r.issues.filter(x => x.level !== 'info').map(x => x.code)), '[]');
  assert.equal(JSON.stringify(r.sessions.flatMap(s => s.flags.filter(f => f.level !== 'info').map(f => f.code))), '[]');
});

test('without a plug status the charging status still makes the sessions', () => {
  assert.equal(E.normalizePlug([{ lu: 0, s: 'on' }, { lu: 1, s: 'on' }]), null);
});

test('hourly statistics (history purged): sessions from hourly meter readings, recent part from status', () => {
  // Nov 3: two hours of charging, only hourly statistics (meter state at the end of each hour, rows h: 1)
  const h0 = at(2026, 11, 3, 18, 0), H = 3600000;
  const rows = [];
  let v = 500;
  for (let i = 0; i < 6; i++) { if (i === 2 || i === 3) v += 7.4; rows.push({ s: String(v), lu: (h0 + (i + 1) * H) / 1000, h: 1 }); }
  // Nov 20: detailed history with status
  const s = at(2026, 11, 20, 18, 0), e = s + 2 * H;
  const recent = meter([{ s, e, kw: 11 }], v);
  const energy = E.normalizeEnergy(rows, 1).concat(recent);
  const price = flatPrices(h0, h0 + 7 * H, () => 0.25).concat(flatPrices(s - H, e + H, () => 0.30));
  const r = E.buildReport({ energy, status: status([{ s, e }]), price }, month, { model: 'variable', negative_prices: 'pass' }, PC, {});
  assert.equal(r.sessions.length, 2);
  close(r.sessions[0].kwh, 14.8, 1e-6);
  assert.equal(r.sessions[0].start, h0 + 2 * H);                       // to the hour
  assert.equal(r.sessions[0].end, h0 + 4 * H);
  close(r.sessions[0].cost, 14.8 * 0.25, 0.01);
  close(r.sessions[1].kwh, 22, 1e-6);
  assert.ok(!r.issues.some(i => /meter_only|gap_/.test(i.code)), JSON.stringify(r.issues.map(i => i.code)));
});

test('5-minute statistics: session times to 5 minutes', () => {
  // 18:00-18:35 at 11 kW: a reading at the end of each 5 minutes (rows h: 300000 ms)
  const t0 = at(2026, 11, 3, 18, 0), M = 300000;
  const rows = [];
  let v = 500;
  for (let i = 0; i < 12; i++) { if (i >= 1 && i < 8) v += 11 / 12; rows.push({ s: String(v), lu: (t0 + (i + 1) * M) / 1000, h: M }); }
  const energy = E.normalizeEnergy(rows, 1);
  const price = flatPrices(t0 - 3600000, t0 + 2 * 3600000, () => 0.25);
  const r = E.buildReport({ energy, status: null, price }, month, { model: 'variable', negative_prices: 'pass' }, PC, {});
  assert.equal(r.sessions.length, 1);
  close(r.sessions[0].kwh, 7 * 11 / 12, 1e-6);
  assert.equal(r.sessions[0].start, t0 + M);
  assert.equal(r.sessions[0].end, t0 + 8 * M);
});

test('Tag meter with long gaps: timed by the charger meter, counted as measured', () => {
  const s = at(2026, 11, 20, 9, 0);
  // the tag's meter only reports at s-1h and s+2h (6 kWh); the charger's own meter steps every minute, charging
  // 10:00-11:00 at 6 kW
  const energy = [{ t: s - 3600000, v: 10 }, { t: s + 120 * MIN, v: 16 }];
  const meter = [{ t: s - 3600000, v: 500 }];
  for (let k = 0; k <= 60; k++) meter.push({ t: s + 60 * MIN + k * MIN, v: 500 + 0.1 * k });
  meter.push({ t: s + 130 * MIN, v: 506 });
  const r = E.buildReport({ energy, meter, price: flatPrices(s - 3600000, s + 4 * 3600000, () => 0.3) }, month,
    { model: 'fixed', fixed_price: 0.3 }, PC, {});
  const q = r.sessions[0].quarters;
  assert.deepEqual(Array.from(q, x => x.start), [s + 60 * MIN, s + 75 * MIN, s + 90 * MIN, s + 105 * MIN]);
  for (const x of q) close(x.kwh, 1.5, 1e-9);
  close(r.totals.measured_coverage, 1, 1e-9);
  assert.ok(!r.issues.some(i => i.code === 'gap_interpolated'));
});

test('Energy spread by the charging power counts as measured; by status only it does not', () => {
  const s = at(2026, 11, 21, 9, 0);
  const energy = [{ t: s - 3600000, v: 100 }, { t: s + 60 * MIN, v: 107 }];
  const power = [{ t: s - 3600000, v: 0 }, { t: s + 30 * MIN, v: 14000 }, { t: s + 60 * MIN, v: 0 }];
  const price = flatPrices(s - 3600000, s + 7200000, () => 0.3);
  const byPower = E.buildReport({ energy, power, price }, month, { model: 'fixed', fixed_price: 0.3 }, PC, {});
  close(byPower.totals.measured_coverage, 1, 1e-9);
  const status = [{ t: s - 3600000, v: false }, { t: s + 30 * MIN, v: true }, { t: s + 60 * MIN, v: false }];
  const byStatus = E.buildReport({ energy, status, price }, month, { model: 'fixed', fixed_price: 0.3 }, PC, {});
  close(byStatus.totals.measured_coverage, 0, 1e-9);
});

test('Tag meter reporting in bursts (seconds apart): no implausible steps when the charger meter times it', () => {
  const s = at(2026, 11, 22, 1, 0);
  // charging 7.2 kW from 01:00 to 02:00: the charger meter steps 0.02 kWh every 10 s; the tag meter reports every
  // ~7 minutes, each report followed 5 s later by a second one (0.06 kWh in 5 s: 43 kW on its own)
  const meter = [{ t: s - 3600000, v: 100 }];
  for (let k = 0; k <= 360; k++) meter.push({ t: s + k * 10000, v: 100 + 0.02 * k });
  const energy = [{ t: s - 3600000, v: 5 }];
  let v = 5;
  for (let m = 7; m < 60; m += 7) {
    const t = s + m * MIN, total = 5 + 7.2 * m / 60;
    energy.push({ t, v: total - 0.06 }, { t: t + 5000, v: total });
    v = total;
  }
  energy.push({ t: s + 61 * MIN, v: 5 + 7.2 });
  const price = flatPrices(s - 3600000, s + 4 * 3600000, () => 0.3);
  // without the charger meter the bursts are re-timed quietly (stretched back to at most 25 kW): no notes
  const without = E.buildReport({ energy, price }, month, { model: 'fixed', fixed_price: 0.3 }, PC, {});
  assert.ok(!without.issues.some(i => i.code === 'implausible_step'));
  assert.ok(!without.sessions.some(x => x.flags.some(f => f.code === 'implausible')));
  close(without.totals.kwh, 7.2, 1e-6);
  const r = E.buildReport({ energy, meter, price }, month, { model: 'fixed', fixed_price: 0.3 }, PC, {});
  assert.ok(!r.issues.some(i => i.code === 'implausible_step'), JSON.stringify(r.issues.map(i => i.msg)));
  assert.equal(r.quality, 'ok');
  close(r.totals.kwh, 7.2, 1e-6);
  close(r.totals.measured_coverage, 1, 1e-9);
  // each quarter of the hour 1.8 kWh, as the charger meter saw it
  for (const q of r.sessions[0].quarters) close(q.kwh, 1.8, 0.05);
});

test('One car with two tags: their meters as one, each session knows its tag and has its own meter readings', () => {
  const a = at(2026, 11, 10, 20, 0), b = at(2026, 11, 12, 20, 0);
  // tag 1 charges 7.2 kWh on the 10th, tag 2 3.6 kWh on the 12th; each meter reports every 5 minutes while charging
  const t1 = meter([{ s: a, e: a + 3600000, kw: 7.2 }], 100, 300000);
  const t2 = meter([{ s: b, e: b + 1800000, kw: 7.2 }], 40, 300000);
  const merged = E.mergeMeters([{ tag: 'Tag 1', series: t1 }, { tag: 'Tag 2', series: t2 }]);
  // the sum of both, from the first reading of each on
  close(merged[merged.length - 1].v, 100 + 7.2 + 40 + 3.6, 1e-9);
  const r = E.buildReport({ energy: merged, tagMeters: { 'Tag 1': t1, 'Tag 2': t2 }, price: flatPrices(a - 7200000, b + 7200000, () => 0.3) },
    month, { model: 'fixed', fixed_price: 0.3 }, PC, {});
  assert.equal(r.sessions.length, 2);
  assert.deepEqual(Array.from(r.sessions, s => s.tags.join()), ['Tag 1', 'Tag 2']);
  close(r.sessions[0].kwh, 7.2, 1e-6); close(r.sessions[1].kwh, 3.6, 1e-6);
  // the readings of the tag's own meter, not of the sum
  close(r.sessions[0].meter_start, 100, 1e-6); close(r.sessions[1].meter_start, 40, 1e-6); close(r.sessions[1].meter_end, 43.6, 1e-6);
  // one meter: labelled as it is
  assert.equal(E.mergeMeters([{ tag: 'Tag 1', series: t1 }])[1].tag, 'Tag 1');
  // without tags (a report of the charger or one tag): no tags on the sessions
  const plain = E.buildReport({ energy: t1, price: flatPrices(a - 7200000, b + 7200000, () => 0.3) }, month, { model: 'fixed', fixed_price: 0.3 }, PC, {});
  assert.deepEqual(Array.from(plain.sessions[0].tags), []);
});
test('Charging now, seen by its power only: the session ends at its last energy, not at the end of the month', () => {
  const now = at(2026, 11, 17, 13, 0), s = now - 3600000;
  const energy = meter([{ s, e: now, kw: 7.2 }], 10, 60000), power = [{ t: s - 3600000, v: 0 }, { t: s, v: 7200 }];
  const report = () => E.buildReport({ energy, power, price: [] }, month, { model: 'fixed', fixed_price: 0.3 }, PC, {});
  const [x] = report().sessions;
  assert.equal(x.start, s); assert.equal(x.end, now);
  close(x.kwh, 7.2, 1e-6);
  // a session that did end keeps its end
  power.push({ t: now, v: 0 });
  assert.equal(report().sessions[0].end, now);
});

test('A meter with very many readings, and a coarse one next to a busy power sensor, are no trouble', () => {
  const s = at(2026, 11, 3, 0, 0), many = [];
  for (let i = 0; i < 300000; i++) many.push({ t: s + i * 1000, v: 1000 + i * 0.002 });
  const r = E.buildReport({ energy: many, price: [] }, month, { model: 'fixed', fixed_price: 0.3 }, PC, {});
  close(r.totals.kwh, 299999 * 0.002, 1e-6);
  // whole kWh, 40 minutes apart; the power is 10 s on and 10 s off, and twice as high in the second half of a step
  const energy = [], power = [], step = 40 * MIN;
  for (let i = 0; i <= 100; i++) energy.push({ t: s + i * step, v: 100 + i });
  for (let t = s, k = 0; t < s + 100 * step; t += 10000, k++) power.push({ t, v: k % 2 ? 0 : (t - s) % step < step / 2 ? 1000 : 2000 });
  const t0 = Date.now(), pieces = E.buildPieces(energy, power, null, {}, []);
  assert.ok(Date.now() - t0 < 3000, `took ${Date.now() - t0} ms`);
  close(pieces.reduce((a, p) => a + p.kwh, 0), 100, 1e-6);
  const first = pieces.filter(p => p.e <= s + step / 2), second = pieces.filter(p => p.s >= s + step / 2 && p.e <= s + step);
  close(first.reduce((a, p) => a + p.kwh, 0), 1 / 3, 1e-6); close(second.reduce((a, p) => a + p.kwh, 0), 2 / 3, 1e-6);
});
