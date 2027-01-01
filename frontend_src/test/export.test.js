// Generates a sample PDF and XLSX from synthetic data into out/ and checks basic structure.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ctx = { Intl, TextEncoder, Date, Math, Number, Uint8Array, Uint32Array, DataView, ArrayBuffer, String, Object, Array, JSON, isFinite };
vm.createContext(ctx);
for (const f of ['i18n.js', 'engine.js', 'pdf.js', 'xlsx.js', 'report.js'])
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../src', f), 'utf8'), ctx, { filename: f });
vm.runInContext('this.Engine = Engine; this.ReportOut = ReportOut; this.I18n = I18n;', ctx);
const E = ctx.Engine, R = ctx.ReportOut;
const TZ = 'Europe/Amsterdam';
const out = path.join(__dirname, '../out');
fs.mkdirSync(out, { recursive: true });

function sample() {
  const energy = [{ t: E.zonedToUtc(2026, 10, 31, 12, 0, TZ), v: 1520.25 }], status = [{ t: energy[0].t, v: false }];
  let v = 1520.25;
  const days = [[3, 18, 5, 3.2], [7, 22, 30, 6.5], [12, 1, 10, 2.5], [15, 19, 0, 4], [21, 23, 40, 3], [30, 23, 20, 1.5]];
  for (const [d, h, mi, hours] of days) {
    const s = E.zonedToUtc(2026, 11, d, h, mi, TZ), e = s + hours * 3600000;
    status.push({ t: s, v: true }, { t: e, v: false });
    for (let t = s + 20000; t <= e; t += 20000) { v += 7.2 * 20000 / 3600000; energy.push({ t, v }); }
  }
  const price = [];
  for (let t = E.zonedToUtc(2026, 10, 31, 0, 0, TZ); t < E.zonedToUtc(2026, 12, 2, 0, 0, TZ); t += E.Q) {
    const h = E.localParts(t, TZ).h;
    price.push({ t, v: +(0.22 + 0.18 * Math.sin((h - 6) / 24 * 2 * Math.PI) + 0.02 * Math.cos(t / 3.6e6)).toFixed(5) });
  }
  return { energy, status, price };
}
const period = E.monthRange(2026, 11, TZ);
const PC = { vat_included: true, energy_tax_included: true, supplier_markup_included: true };
const info = { employee: 'Test Employee', employer: 'Example B.V.', location: 'Home', period_label: 'November 2026', report_number: 'EV-202611-TEST',
  generated: '04-12-2026 12:00', charger_id: 'go-e 123456', meter_manufacturer: 'go-e', meter_model: 'Charger', meter_serial: '123456' };

for (const model of ['fixed', 'fixed_plus', 'variable']) {
  test(`export ${model}: PDF and XLSX are produced and well-formed`, () => {
    const rep = E.buildReport(sample(), period, { model, fixed_price: 0.30, fixed_plus_margin: 0.05, variable_markup_percent: 10, variable_markup_fixed: 0.03 }, PC, {});
    assert.equal(rep.sessions.length, 6);
    const c = { tz: TZ, locale: 'nl-NL', currency: 'EUR', info, meter_certified: true, estimate: model === 'variable',
      options: { graphs: true, quarters: true, times: true, meter: true, price_calc: true, summary_only: false },
      entities: { energy: 'sensor.charger_energy', price: 'sensor.electricity_price' }, hash: 'abc', version: 'test', priceText: 'consumer price incl. everything' };
    const pdf = R.pdf(rep, c);
    const s = Buffer.from(pdf).toString('latin1');
    assert.ok(s.startsWith('%PDF-1.4'));
    assert.ok(s.trimEnd().endsWith('%%EOF'));
    // xref offsets point at "n 0 obj"
    const xrefAt = +s.match(/startxref\n(\d+)/)[1];
    const entries = s.slice(xrefAt).split('\n').slice(3).filter(l => / n $/.test(l)).map(l => +l.slice(0, 10));
    entries.forEach((off, i) => assert.ok(s.slice(off, off + 12).startsWith(`${i + 1} 0 obj`), `obj ${i + 1} offset`));
    fs.writeFileSync(path.join(out, `sample_${model}.pdf`), pdf);
    const x = R.xlsx(rep, c);
    assert.equal(Buffer.from(x.slice(0, 2)).toString(), 'PK');
    fs.writeFileSync(path.join(out, `sample_${model}.xlsx`), x);
  });
}

test('PDF header: the company logo and the charger integration logo side by side', () => {
  const rep = E.buildReport(sample(), period, { model: 'fixed', fixed_price: 0.30 }, PC, {});
  const img = { jpeg: new Uint8Array([0xff, 0xd8, 0xff, 0xd9]), w: 200, h: 100 };
  const base = { tz: TZ, locale: 'nl-NL', currency: 'EUR', info, options: { quarters: true }, entities: {}, hash: 'abc', version: 'test' };
  const both = Buffer.from(R.pdf(rep, Object.assign({}, base, { logo: img, brand: Object.assign({}, img, { w: 400 }) }))).toString('latin1');
  assert.ok(both.includes('/Im1 ') && both.includes('/Im2 '));
  // the brand plate sits left of the company logo: two image draws at different x
  const xs = [...both.matchAll(/q [\d.]+ 0 0 [\d.]+ ([\d.]+) [\d.]+ cm \/Im\d Do Q/g)].map(m => +m[1]);
  assert.equal(xs.length, 2); assert.ok(xs[1] < xs[0]);
  const one = Buffer.from(R.pdf(rep, Object.assign({}, base, { brand: img }))).toString('latin1');
  assert.ok(one.includes('/Im1 ') && !one.includes('/Im2 '));
  assert.ok(one.includes('QUARTER-HOUR DETAILS'));
});

test('PDF properties: a name with letters outside ASCII is written in full', () => {
  const rep = E.buildReport(sample(), period, { model: 'fixed', fixed_price: 0.30 }, PC, {});
  const author = employee => Buffer.from(R.pdf(rep, { tz: TZ, locale: 'nl-NL', currency: 'EUR', info: { ...info, employee }, options: {}, entities: {}, hash: 'abc', version: 'test' }))
    .toString('latin1').match(/\/Author (\((?:\\.|[^)])*\)|<[^>]*>)/)[1];
  assert.equal(author('Zoë Łuk'), '<FEFF005A006F00EB002001410075006B>');
  assert.equal(author('Jan (A)'), '(Jan \\(A\\))');
});

test('Excel: a wide sheet is printed on the width of one page', () => {
  const rep = E.buildReport(sample(), period, { model: 'fixed', fixed_price: 0.30 }, PC, {});
  const xl = Buffer.from(R.xlsx(rep, { tz: TZ, locale: 'nl-NL', currency: 'EUR', info, options: {}, entities: {}, hash: 'abc', version: 'test' })).toString('latin1');
  assert.match(xl, /<worksheet [^>]*><sheetPr><pageSetUpPr fitToPage="1"\/><\/sheetPr><sheetViews>/);
  assert.ok(xl.includes('fitToWidth="1"') && !xl.includes('<definedNames>'));
});
