'use strict';
// The calendar card: repeating rules to the dialog's choices and back, and events of the calendar API.
const test = require('node:test');
const assert = require('node:assert');
const path = require('node:path');
const fs = require('node:fs');

global.window = {};
global.HTMLElement = class {};
global.customElements = { get: () => false, define: () => {} };
// eslint-disable-next-line no-eval
eval(fs.readFileSync(path.join(__dirname, '../../custom_components/homeems/frontend/homeems-calendar-card.js'), 'utf8'));
const { parseRule, buildRule, normalize, isoWeek } = window.__homeemsCalendar;
const start = new Date(2026, 11, 22, 14, 0);

test('the presets are read back as presets', () => {
  assert.equal(parseRule('').preset, 'none');
  assert.equal(parseRule('FREQ=DAILY').preset, 'daily');
  assert.equal(parseRule('FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR').preset, 'weekdays');
  assert.equal(parseRule('FREQ=WEEKLY;BYDAY=TU').preset, 'weekly');
  assert.equal(parseRule('FREQ=MONTHLY').preset, 'monthly');
  assert.equal(parseRule('RRULE:FREQ=YEARLY').preset, 'yearly');
});

test('a custom rule round-trips, with its end', () => {
  const r = parseRule('FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,FR;COUNT=6');
  assert.equal(r.preset, 'custom');
  assert.deepEqual([r.freq, r.interval, r.byday, r.end, r.count], ['WEEKLY', 2, ['TU', 'FR'], 'count', 6]);
  assert.equal(buildRule(r, start, false), 'FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,FR;COUNT=6');
});

test('an end date: a date for all-day events, the end of that day in UTC otherwise', () => {
  const r = { preset: 'daily', end: 'until', until: '2027-01-31', byday: [] };
  assert.equal(buildRule(r, start, true), 'FREQ=DAILY;UNTIL=20270131');
  const z = buildRule(r, start, false);
  assert.match(z, /^FREQ=DAILY;UNTIL=2027013[01]T\d{6}Z$/);
  assert.equal(parseRule(z).until, '2027-01-31');
});

test('a rule it does not know is kept as it is', () => {
  const r = parseRule('FREQ=MONTHLY;BYDAY=1MO');
  assert.equal(r.preset, 'raw');
  assert.equal(buildRule(r, start, false), 'FREQ=MONTHLY;BYDAY=1MO');
  assert.equal(buildRule({ preset: 'none' }, start, false), '');
});

test('events of the API: all-day ends are not included, a missing end gets one', () => {
  const a = normalize({ summary: 'Weg', start: { date: '2026-12-25' }, end: { date: '2026-12-27' }, uid: 'x' });
  assert.ok(a.allDay);
  assert.equal(a.s.getDate(), 25);
  assert.equal(Math.round((a.e - a.s) / 864e5), 2);
  const b = normalize({ summary: 'Kort', start: { dateTime: '2026-12-22T10:00:00+01:00' }, end: { dateTime: '2026-12-22T10:00:00+01:00' } });
  assert.ok(!b.allDay && b.e > b.s);
});

test('ISO week numbers', () => {
  assert.equal(isoWeek(new Date(2026, 11, 21)), 52);
  assert.equal(isoWeek(new Date(2027, 0, 1)), 53);
  assert.equal(isoWeek(new Date(2027, 0, 4)), 1);
});
