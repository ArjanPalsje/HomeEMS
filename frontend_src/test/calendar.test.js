'use strict';
// The calendar card: repeating rules to the dialog's choices and back, and events of the calendar API.
const test = require('node:test');
const assert = require('node:assert');
const path = require('node:path');
const fs = require('node:fs');

// a page just large enough for the touch handlers: elements by selector, and events that pass the shadow root first
class FakeEl {
  constructor() { this.on = []; this.classList = { contains: () => false, add() {}, remove() {} }; this.dataset = {}; }
  addEventListener(type, fn, opt) { this.on.push([type, fn, opt === true]); }
  querySelector(q) { return (this.els || {})[q] || null; }
  querySelectorAll(q) { return [this.querySelector(q)].filter(Boolean); }
}
const elements = {};
global.window = {};
global.HTMLElement = class { attachShadow() { this.shadowRoot = new FakeEl(); return this.shadowRoot; } };
global.customElements = { get: () => false, define: (name, cls) => { elements[name] = cls; } };
// eslint-disable-next-line no-eval
eval(fs.readFileSync(path.join(__dirname, '../../custom_components/homeems/frontend/homeems-calendar-card.js'), 'utf8'));
const { parseRule, buildRule, normalize, isoWeek, isoLocal, wall, instant, setZone, addDays, savedRule } = window.__homeemsCalendar;
const Card = elements['homeems-calendar-card'];
function fire(card, target, type, props = {}) {
  let stopped = false;
  const ev = { type, target, stopPropagation() { stopped = true; }, preventDefault() {}, ...props };
  for (const [t, fn, capture] of card.shadowRoot.on) if (t === type && capture && !stopped) fn(ev);
  for (const [t, fn] of target.on) if (t === type && !stopped) fn(ev);
}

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
  assert.equal(buildRule(r, false), 'FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,FR;COUNT=6');
});

test('an end date: a date for all-day events, the end of that day in UTC otherwise', () => {
  const r = { preset: 'daily', end: 'until', until: '2027-01-31', byday: [] };
  assert.equal(buildRule(r, true), 'FREQ=DAILY;UNTIL=20270131');
  for (const [tz, until] of [['Europe/Amsterdam', '20270131T225959Z'], ['America/New_York', '20270201T045959Z']]) {
    setZone(tz); // the home's day, whatever zone the browser is in
    const z = buildRule(r, false);
    assert.equal(z, `FREQ=DAILY;UNTIL=${until}`);
    assert.equal(parseRule(z).until, '2027-01-31');
  }
});

test('a rule it does not know is kept as it is', () => {
  const r = parseRule('FREQ=MONTHLY;BYDAY=1MO');
  assert.equal(r.preset, 'raw');
  assert.equal(buildRule(r, false), 'FREQ=MONTHLY;BYDAY=1MO');
  assert.equal(buildRule({ preset: 'none' }, false), '');
});

test('events of the API: all-day ends are not included, a missing end gets one', () => {
  const a = normalize({ summary: 'Weg', start: { date: '2026-12-25' }, end: { date: '2026-12-27' }, uid: 'x' });
  assert.ok(a.allDay);
  assert.equal(a.s.getUTCDate(), 25);
  assert.equal(Math.round((a.e - a.s) / 864e5), 2);
  const b = normalize({ summary: 'Kort', start: { dateTime: '2026-12-22T10:00:00+01:00' }, end: { dateTime: '2026-12-22T10:00:00+01:00' } });
  assert.ok(!b.allDay && b.e > b.s);
});

test('ISO week numbers', () => {
  assert.equal(isoWeek(new Date(Date.UTC(2026, 11, 21))), 52);
  assert.equal(isoWeek(new Date(Date.UTC(2027, 0, 1))), 53);
  assert.equal(isoWeek(new Date(Date.UTC(2027, 0, 4))), 1);
});

test('the time of the home, whatever zone the browser is in', () => {
  for (const tz of ['Europe/Amsterdam', 'America/New_York', 'Australia/Lord_Howe', 'UTC']) {
    setZone(tz);
    const e = normalize({ summary: 'x', start: { dateTime: '2026-12-22T10:00:00+01:00' }, end: { dateTime: '2026-12-22T11:30:00+01:00' } });
    const clock = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: tz }).format(new Date('2026-12-22T09:00:00Z'));
    assert.equal(e.s.toISOString().slice(11, 16), clock);
    assert.equal(new Date(isoLocal(e.s)).toISOString(), '2026-12-22T09:00:00.000Z'); // and it is saved as that moment
    for (let k = 0; k < 400; k++) { // back and forth, over both clock changes
      const m = Date.UTC(2026, 0, 1, 12, 30) + k * 864e5;
      assert.equal(instant(wall(m)).getTime(), m);
    }
  }
  setZone('Europe/Amsterdam');
  assert.equal(isoLocal(new Date(Date.UTC(2026, 6, 1, 7, 30))), '2026-07-01T07:30:00+02:00');
  const d = addDays(new Date(Date.UTC(2026, 2, 28, 7, 30)), 1); // the clock goes forward that night
  assert.equal(isoLocal(d), '2026-03-29T07:30:00+02:00');
  assert.equal(buildRule({ preset: 'daily', end: 'until', until: '2027-01-31', byday: [] }, false), 'FREQ=DAILY;UNTIL=20270131T225959Z');
});

test('letting go of an event that was held puts no copy where the card moved under the finger', () => {
  const card = new Card(), col = new FakeEl(), made = [];
  col.dataset.slot = '2026-12-22';
  col.getBoundingClientRect = () => ({ top: 0 });
  card.shadowRoot.els = { '.col[data-slot]': col };
  card.can = () => true;
  card._newAt = at => made.push(at.toISOString());
  card._wire();
  card._held = true; // a long press just ended: the event is on the clipboard and the card was drawn again
  fire(card, col, 'click', { clientY: 400 });
  assert.deepEqual(made, []);
  fire(card, col, 'click', { clientY: 0 }); // the next tap is one of the user's own
  assert.deepEqual(made, ['2026-12-22T00:00:00.000Z']);
});

test('dragging an event sideways does not also turn to another week', () => {
  const card = new Card(), week = new FakeEl(), went = [], touch = x => ({ touches: [{ clientX: x, clientY: 0 }], changedTouches: [{ clientX: x, clientY: 0 }] });
  card.shadowRoot.els = { '[data-swipe]': week };
  card._go = n => went.push(n);
  card._wire();
  for (const state of ['_held', '_dragging']) {
    fire(card, week, 'touchstart', touch(100));
    card[state] = true;
    fire(card, week, 'touchend', touch(400));
    card[state] = false;
  }
  assert.deepEqual(went, []);
  fire(card, week, 'touchstart', touch(100)); fire(card, week, 'touchend', touch(400));
  assert.deepEqual(went, [-1]); // a swipe still does
  card._dragging = true; // left behind: the held event was drawn anew and never heard the finger leave
  fire(card, week, 'touchstart', touch(400)); fire(card, week, 'touchend', touch(100));
  assert.deepEqual(went, [-1, 1]);
});

test('a rule the choices of the dialog cannot hold is kept as it is', () => {
  for (const rule of ['FREQ=DAILY;BYDAY=MO,TU,WE,TH,FR', 'FREQ=MONTHLY;BYDAY=MO', 'FREQ=WEEKLY;INTERVAL=2;BYDAY=SU,MO;WKST=SU'])
    assert.equal(buildRule(parseRule(rule), false), rule);
  for (const [rule, preset] of [['FREQ=WEEKLY;BYDAY=TU;WKST=SU', 'weekly'], ['FREQ=WEEKLY;INTERVAL=2;BYDAY=TU;WKST=MO', 'custom']])
    assert.equal(parseRule(rule).preset, preset); // here the start of the week changes nothing
});

test('an event of which only the text changed keeps its repetition to the letter', () => {
  setZone('Europe/Amsterdam');
  const rrule = 'FREQ=WEEKLY;BYDAY=TU;UNTIL=20270131T100000Z', was = { s: new Date(Date.UTC(2026, 11, 22, 7, 30)), allDay: false, rrule };
  const same = { s: was.s, allDay: false }, cur = parseRule(rrule), later = { s: addDays(was.s, 1), allDay: false };
  assert.equal(savedRule(was, same, cur, false), rrule);
  assert.equal(savedRule(was, same, { ...cur, preset: 'daily' }, true), 'FREQ=DAILY;UNTIL=20270131T225959Z');
  assert.equal(savedRule(was, later, cur, false), 'FREQ=WEEKLY;UNTIL=20270131T225959Z'); // moved: the weekday moves along
  assert.equal(savedRule(was, { ...same, allDay: true }, cur, false), 'FREQ=WEEKLY;UNTIL=20270131');
  assert.equal(savedRule({ ...was, rrule: '' }, same, parseRule(''), false), '');
});

test('the 12 or 24-hour clock chosen in Home Assistant goes before that of the language', () => {
  const t = new Date(Date.UTC(2026, 11, 24, 15, 5)), at = (language, time_format) => {
    const c = Object.assign(Object.create(Card.prototype), { _hass: { locale: { language, time_format }, states: {} }, _events: [], _anchor: t, _config: {} });
    return [c._time(t), c._weekGrid().match(/top:660px"><span>(.*?)</)[1]];
  };
  assert.deepEqual(at('en', '24'), ['15:05', '15:00']);
  assert.match(at('nl', '12').join(' '), /^0?3:05\sp\.?m\.? 3\sp\.?m\.?$/i);
  for (const own of ['language', 'system', undefined]) {
    assert.match(at('en', own).join(' '), /^03:05\sPM 3\sPM$/);
    assert.deepEqual(at('nl', own), ['15:05', '15:00']);
  }
});
