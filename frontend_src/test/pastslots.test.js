// The measured past at a chosen detail (homeems-cards.js: pastSlots). Run: node --test test/
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const src = fs.readFileSync(path.join(__dirname, '../../custom_components/homeems/frontend/homeems-cards.js'), 'utf8');
const a = src.indexOf('const RESOLUTIONS'), b = src.indexOf('// a short bar across a measured quarter');
const ctx = { Math, Object, Array, Number };
vm.createContext(ctx);
vm.runInContext('const sum = o => Object.values(o || {}).reduce((x, y) => x + (y || 0), 0);\n' + src.slice(a, b) + '\nthis.pastSlots = pastSlots;', ctx);
const pastSlots = (...a) => JSON.parse(JSON.stringify(ctx.pastSlots(...a)));
const Q = 900000;
const q = (s, f, extra = {}) => Object.assign({ s, e: s + Q, m: true, grid: 600, house: 400, solar: 0, bat: 0, loads: {}, f }, extra);
const f5 = [[300, 300, 0, 0, 0], [600, 600, 0, 0, 0], [900, 900, 0, 0, 0]];

test('15 minutes and the mean: the quarters as they are', () => {
  const slots = [q(0, f5), { s: Q, e: 2 * Q, grid: 1 }];
  assert.deepEqual(pastSlots(slots, 15, null, false), slots);
});

test('5 and 10 minutes from the 5-minute parts, clock-aligned', () => {
  const s5 = pastSlots([q(0, f5), q(Q, f5)], 5, null, false);
  assert.deepEqual(s5.map(x => x.grid), [300, 600, 900, 300, 600, 900]);
  const s10 = pastSlots([q(0, f5), q(Q, f5)], 10, null, false);
  assert.deepEqual(s10.map(x => [x.s / 60000, x.grid]), [[0, 450], [10, 600], [20, 750]]);
  // a quarter without parts is spread over its bins; the plan after it stays per quarter
  const mixed = pastSlots([q(0, null), { s: Q, e: 2 * Q, grid: 7 }], 5, null, false);
  assert.deepEqual(mixed.map(x => x.grid), [600, 600, 600, 7]);
});

test('1 minute and the median from the minutes', () => {
  const mm = Array.from({ length: 15 }, (_, k) => [k === 3 ? 5000 : 500, 0, 0, 0, 0]);
  const mmd = Array.from({ length: 15 }, () => [500, 0, 0, 0, 0]);
  const mins = { 0: { mm, mmd } };
  const s1 = pastSlots([q(0, f5)], 1, mins, false);
  assert.equal(s1.length, 15); assert.equal(s1[3].grid, 5000);
  // the median: the peak minute is left out, also over 15 minutes
  const med = pastSlots([q(0, f5)], 15, mins, true);
  assert.equal(med.length, 1); assert.equal(med[0].grid, 500);
  // auto: the median only for minutes with enough readings (a fast meter)
  const mmn = Array.from({ length: 15 }, (_, k) => (k === 3 ? 2 : 60));
  assert.equal(pastSlots([q(0, f5)], 1, { 0: { mm, mmd, mmn } }, 'auto')[3].grid, 5000); // two readings: the mean
  mmn[3] = 60;
  assert.equal(pastSlots([q(0, f5)], 1, { 0: { mm, mmd, mmn } }, 'auto')[3].grid, 500);
  // without minutes (older data): the 5-minute parts
  assert.deepEqual(pastSlots([q(0, f5)], 1, {}, false).map(x => x.grid).length, 15);
});

test('a car that gives power is taken off the devices once', () => {
  const part = [[0, 1000, 0, 0, -1000], [0, 1000, 0, 0, -1000], [0, 1000, 0, 0, -1000]];
  assert.deepEqual(pastSlots([q(0, part, { giv: 1000 })], 5, null, false).map(x => x.dev), [-1000, -1000, -1000]);
  assert.deepEqual(pastSlots([q(0, null, { giv: 1000 })], 5, null, false).map(x => x.dev), [-1000, -1000, -1000]);
});
