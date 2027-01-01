/*!
 * homeems-calendar-card — part of the HomeEMS integration for Home Assistant
 * A calendar of Home Assistant to look at and edit: week and month, events added, changed and removed in a
 * dialog, repeating events too. The chargers' departures come from it. Single file, no dependencies.
 *
 *   type: custom:homeems-calendar-card
 *   entity: calendar.trips
 */
(() => {
'use strict';

const TEXT = {
  en: {
    title: 'Calendar', today: 'Today', week: 'Week', month: 'Month', prev: 'Previous', next: 'Next', add: 'New event',
    more: '+{n} more', all_day: 'All day', none: 'No events', next_none: 'Nothing planned', today_l: 'today', tomorrow_l: 'tomorrow', now_l: 'now', loading: 'Loading…', err_load: 'The calendar could not be read: {e}',
    no_cal: 'No calendar chosen: set one in the card (entity), or under the charger settings (Departures from a calendar).',
    gone: 'Calendar {e} does not exist (any more).', readonly: 'This calendar cannot be changed from Home Assistant (only read).',
    week_n: 'week {n}', add_on: 'Add an event on {d}', trip: 'HomeEMS charges the car for this event',
    t_new: 'New event', t_edit: 'Edit event', t_view: 'Event', f_title: 'Title', f_title_ph: 'E.g. to the office',
    f_allday: 'All day', f_start: 'Starts', f_end: 'Ends', f_loc: 'Location', f_loc_ph: 'Address or town',
    f_loc_hint: 'With a location HomeEMS charges for the distance there and back (when set at the charger).',
    f_desc: 'Description', f_repeat: 'Repeat', r_none: 'Never', r_daily: 'Every day', r_weekdays: 'Every weekday (Mon–Fri)',
    r_weekly: 'Every week', r_monthly: 'Every month', r_yearly: 'Every year', r_custom: 'Custom…', r_raw: 'As set ({r})',
    r_every: 'Every', u_day: 'day(s)', u_week: 'week(s)', u_month: 'month(s)', u_year: 'year(s)', r_on: 'On',
    r_end: 'Ends', e_never: 'Never', e_until: 'On date', e_count: 'After', e_times: 'times',
    save: 'Save', cancel: 'Cancel', delete: 'Delete', close: 'Close', saving: 'Saving…',
    scope_save: 'This is a repeating event. Change:', scope_del: 'This is a repeating event. Delete:',
    scope_one: 'Only this event', scope_future: 'This and all following events', del_q: 'Delete this event?',
    err_title: 'Give the event a title.', err_end: 'The end must be after the start.', err_save: 'Not saved: {e}',
    repeats: 'Repeats', where: 'Location', what: 'Description',
    clip: 'Copying “{s}”: click a day or time to put a copy there.', clip_day: 'Copying “{s}”: tap a day (+) to put a copy there.', clip_x: 'Stop', copied: 'Copied to {d}',
    copy_how: 'Drag to move · double-click: a copy 2 hours later · Alt-drag: copy · right-click or hold: copy to other days',
    leg: '{km} km from the place before', leg_s: '{km} km', leg_home: '{km} km back home',
    copy: 'Copy', copy_t: 'Copy this event to another day', t_copy: 'Copy event', copy_hint: 'A copy: pick the new date (and time), then save. The original stays as it is.',
  },
  nl: {
    title: 'Agenda', today: 'Vandaag', week: 'Week', month: 'Maand', prev: 'Vorige', next: 'Volgende', add: 'Nieuwe afspraak',
    more: '+{n} meer', all_day: 'Hele dag', none: 'Geen afspraken', next_none: 'Niets gepland', today_l: 'vandaag', tomorrow_l: 'morgen', now_l: 'nu', loading: 'Laden…', err_load: 'De agenda kon niet worden gelezen: {e}',
    no_cal: 'Geen agenda gekozen: stel er een in bij de kaart (entity) of bij de instellingen van de laadpaal (Vertrektijden uit een agenda).',
    gone: 'Agenda {e} bestaat niet (meer).', readonly: 'Deze agenda kan niet vanuit Home Assistant worden gewijzigd (alleen lezen).',
    week_n: 'week {n}', add_on: 'Afspraak toevoegen op {d}', trip: 'HomeEMS laadt de auto voor deze afspraak',
    t_new: 'Nieuwe afspraak', t_edit: 'Afspraak wijzigen', t_view: 'Afspraak', f_title: 'Titel', f_title_ph: 'Bijv. naar kantoor',
    f_allday: 'Hele dag', f_start: 'Begin', f_end: 'Einde', f_loc: 'Locatie', f_loc_ph: 'Adres of plaats',
    f_loc_hint: 'Met een locatie laadt HomeEMS voor de afstand heen en terug (als dat bij de laadpaal aan staat).',
    f_desc: 'Beschrijving', f_repeat: 'Herhalen', r_none: 'Nooit', r_daily: 'Elke dag', r_weekdays: 'Elke werkdag (ma–vr)',
    r_weekly: 'Elke week', r_monthly: 'Elke maand', r_yearly: 'Elk jaar', r_custom: 'Aangepast…', r_raw: 'Zoals ingesteld ({r})',
    r_every: 'Elke', u_day: 'dag(en)', u_week: 'week/weken', u_month: 'maand(en)', u_year: 'jaar', r_on: 'Op',
    r_end: 'Eindigt', e_never: 'Nooit', e_until: 'Op datum', e_count: 'Na', e_times: 'keer',
    save: 'Opslaan', cancel: 'Annuleren', delete: 'Verwijderen', close: 'Sluiten', saving: 'Opslaan…',
    scope_save: 'Dit is een herhalende afspraak. Wijzig:', scope_del: 'Dit is een herhalende afspraak. Verwijder:',
    scope_one: 'Alleen deze afspraak', scope_future: 'Deze en alle volgende', del_q: 'Deze afspraak verwijderen?',
    err_title: 'Geef de afspraak een titel.', err_end: 'Het einde moet na het begin liggen.', err_save: 'Niet opgeslagen: {e}',
    repeats: 'Herhaalt', where: 'Locatie', what: 'Beschrijving',
    clip: 'Kopie van “{s}”: klik op een dag of tijd om er een kopie te zetten.', clip_day: 'Kopie van “{s}”: tik op een dag (+) om er een kopie te zetten.', clip_x: 'Stoppen', copied: 'Gekopieerd naar {d}',
    copy_how: 'Slepen: verplaatsen · dubbelklik: kopie 2 uur later · Alt+slepen: kopiëren · rechtsklik of vasthouden: kopiëren naar andere dagen',
    leg: '{km} km vanaf de vorige plek', leg_s: '{km} km', leg_home: '{km} km terug naar huis',
    copy: 'Kopiëren', copy_t: 'Deze afspraak naar een andere dag kopiëren', t_copy: 'Afspraak kopiëren', copy_hint: 'Een kopie: kies de nieuwe datum (en tijd) en sla op. Het origineel blijft zoals het is.',
  },
};
const FEATURE = { create: 1, delete: 2, update: 4 };
const DAYS = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'];
const DAY_MS = 86400000;
const HOUR_H = 44; // px per hour in the week view

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
// the length in whole days (a day of a clock change is 23 or 25 hours long)
const daysBetween = (a, b) => Math.round((dayStart(b) - dayStart(a)) / DAY_MS);
// the hour of the day on the clock, as the grid shows it
const clockH = (t, day) => { const d = new Date(t); return sameDay(d, day) ? d.getUTCHours() + d.getUTCMinutes() / 60 : d < day ? 0 : 24; };
const pad = n => String(n).padStart(2, '0');
// Every date in this card is the time on the clock at home (Home Assistant's time zone, as the other cards), kept in the
// UTC fields of a Date: the browser may be in another zone. ``wall``: a moment to that clock, ``instant``: back.
let ZONE, CLOCK;
function setZone(tz) {
  if (CLOCK && tz === ZONE) return;
  const o = { hourCycle: 'h23', year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric', second: 'numeric' };
  try { CLOCK = new Intl.DateTimeFormat('en-US', { ...o, timeZone: tz }); } catch (e) { CLOCK = new Intl.DateTimeFormat('en-US', o); }
  ZONE = tz;
}
function wall(moment) {
  const m = new Date(moment);
  if (isNaN(m)) return m;
  if (!CLOCK) setZone(undefined);
  const p = {};
  for (const x of CLOCK.formatToParts(m)) p[x.type] = Number(x.value);
  return new Date(Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second));
}
function instant(w) {
  let t = w.getTime();
  for (let i = 0; i < 2; i++) t += w - wall(t);
  return new Date(t);
}
const wallNow = () => wall(Date.now());
const clockDate = (...a) => new Date(Date.UTC(...a));
const dayStart = d => clockDate(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate());
const addDays = (d, n) => clockDate(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate() + n, d.getUTCHours(), d.getUTCMinutes());
const sameDay = (a, b) => a.getUTCFullYear() === b.getUTCFullYear() && a.getUTCMonth() === b.getUTCMonth() && a.getUTCDate() === b.getUTCDate();
const monday = d => addDays(dayStart(d), -((d.getUTCDay() + 6) % 7));
const ymd = d => `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
const hm = d => `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
const parseYmd = s => { const [y, m, d] = String(s).split('-').map(Number); return clockDate(y, m - 1, d); };
// a moment with the offset of the home: Home Assistant keeps the time as meant
function isoLocal(d) {
  const off = Math.round((d - instant(d)) / 60000), sign = off >= 0 ? '+' : '-', a = Math.abs(off);
  return `${ymd(d)}T${hm(d)}:00${sign}${pad(Math.floor(a / 60))}:${pad(a % 60)}`;
}
function isoWeek(d) {
  const t = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()));
  const n = (t.getUTCDay() + 6) % 7;
  t.setUTCDate(t.getUTCDate() - n + 3);
  const first = new Date(Date.UTC(t.getUTCFullYear(), 0, 4));
  return 1 + Math.round(((t - first) / DAY_MS - 3 + ((first.getUTCDay() + 6) % 7)) / 7);
}
// an event of the calendar API: all-day events have a date (the end not included), others a moment
function normalize(raw) {
  const allDay = !!(raw.start && raw.start.date && !raw.start.dateTime);
  const s = allDay ? parseYmd(raw.start.date) : wall(raw.start.dateTime || raw.start);
  const end = (raw.end && raw.end.dateTime) || raw.end;
  let e = allDay ? parseYmd((raw.end && raw.end.date) || raw.start.date) : end ? wall(end) : s;
  if (allDay && e <= s) e = addDays(s, 1);
  if (!allDay && !(e > s)) e = new Date(s.getTime() + 30 * 60000);
  return { s, e, allDay, summary: raw.summary || '', description: raw.description || '', location: raw.location || '',
    uid: raw.uid || null, rid: raw.recurrence_id || null, rrule: raw.rrule || '' };
}

/* ---- repeating: the choices of the dialog to an RRULE and back ---- */
function parseRule(rule) {
  const out = { preset: 'none', freq: 'WEEKLY', interval: 1, byday: [], end: 'never', until: '', count: 10, raw: '' };
  if (!rule) return out;
  const parts = {};
  for (const p of String(rule).replace(/^RRULE:/i, '').split(';')) {
    const [k, v] = p.split('=');
    if (k) parts[k.toUpperCase()] = (v || '').toUpperCase();
  }
  const known = ['FREQ', 'INTERVAL', 'BYDAY', 'UNTIL', 'COUNT', 'WKST'];
  out.freq = parts.FREQ || 'WEEKLY';
  out.interval = Math.max(1, Number(parts.INTERVAL) || 1);
  out.byday = parts.BYDAY ? parts.BYDAY.split(',').filter(x => DAYS.includes(x)) : [];
  if (parts.UNTIL) {
    const u = parts.UNTIL;
    const d = /Z$/.test(u) ? wall(Date.UTC(+u.slice(0, 4), +u.slice(4, 6) - 1, +u.slice(6, 8), +u.slice(9, 11) || 0, +u.slice(11, 13) || 0))
      : clockDate(+u.slice(0, 4), +u.slice(4, 6) - 1, +u.slice(6, 8));
    out.end = 'until'; out.until = ymd(d);
  } else if (parts.COUNT) { out.end = 'count'; out.count = Number(parts.COUNT) || 10; }
  // what the dialog has no choice for: days of a rule that is not weekly, and another start of the week where it counts
  const other = Object.keys(parts).some(k => !known.includes(k)) || (parts.BYDAY && (out.freq !== 'WEEKLY' || out.byday.length !== parts.BYDAY.split(',').length))
    || (parts.WKST && parts.WKST !== 'MO' && out.freq === 'WEEKLY' && out.interval > 1);
  if (other || !['DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY'].includes(out.freq)) { out.preset = 'raw'; out.raw = rule; return out; }
  const wk = ['MO', 'TU', 'WE', 'TH', 'FR'];
  if (out.interval === 1 && out.freq === 'WEEKLY' && out.byday.length === 5 && wk.every(x => out.byday.includes(x))) out.preset = 'weekdays';
  else if (out.interval === 1 && out.freq !== 'WEEKLY' && !out.byday.length) out.preset = out.freq.toLowerCase();
  else if (out.interval === 1 && out.freq === 'WEEKLY' && out.byday.length <= 1) out.preset = 'weekly';
  else out.preset = 'custom';
  return out;
}
function buildRule(r, allDay) {
  if (r.preset === 'none') return '';
  if (r.preset === 'raw') return r.raw;
  let rule;
  if (r.preset === 'weekdays') rule = 'FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR';
  else if (r.preset === 'custom') {
    rule = `FREQ=${r.freq}`;
    if (r.interval > 1) rule += `;INTERVAL=${r.interval}`;
    if (r.freq === 'WEEKLY' && r.byday.length) rule += `;BYDAY=${DAYS.filter(x => r.byday.includes(x)).join(',')}`;
  } else rule = `FREQ=${r.preset.toUpperCase()}`;
  if (r.end === 'count') rule += `;COUNT=${Math.max(1, Math.round(r.count) || 1)}`;
  else if (r.end === 'until' && r.until) {
    const u = parseYmd(r.until);
    if (allDay) rule += `;UNTIL=${r.until.replace(/-/g, '')}`;
    else {
      const end = clockDate(u.getUTCFullYear(), u.getUTCMonth(), u.getUTCDate(), 23, 59, 59);
      const z = instant(end).toISOString().replace(/[-:]/g, '').replace(/\.\d+Z$/, 'Z');
      rule += `;UNTIL=${z}`;
    }
  }
  return rule;
}
// the rule to save with an event: with the repetition and the start left alone the one it had, to the letter; else the
// choices of the dialog ``cur`` (an end date then counts to the end of its day, and a weekday moves along with the start)
function savedRule(was, now, cur, touched) {
  if (was.rrule && !touched && now.allDay === was.allDay && Math.abs(now.s - was.s) < 60000) return was.rrule;
  return buildRule(cur, now.allDay);
}

class HomeEMSCalendarCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._view = 'week';
    this._anchor = dayStart(wallNow());
    this._sel = dayStart(wallNow());
    this._events = [];
    this._range = '';
    this._busy = false;
    this._err = '';
    this._narrow = false;
    this._scrolled = false;
    this.trips = [];
    // the click that ends a long press or a drag does nothing, wherever it lands: the card may have been drawn again
    // under the finger, and then it is a click on an empty hour
    this.shadowRoot.addEventListener('click', ev => {
      if (!this._held) return;
      this._held = false;
      ev.stopPropagation(); ev.preventDefault();
    }, true);
  }
  static getStubConfig(hass) {
    const cal = Object.keys((hass && hass.states) || {}).find(e => e.startsWith('calendar.'));
    return { entity: cal || '' };
  }
  static getConfigForm() {
    return { schema: [{ name: 'entity', selector: { entity: { domain: 'calendar' } } },
      { name: 'view', selector: { select: { mode: 'dropdown', options: [{ value: 'week', label: 'Week' }, { value: 'month', label: 'Month / Maand' }] } } },
      { name: 'open', selector: { boolean: {} } }] };
  }
  setConfig(config) {
    this._config = Object.assign({}, config || {});
    if (this._config.view === 'month' || this._config.view === 'week') this._view = this._config.view;
    this._range = '';
    if (this._hass) this._load();
  }
  getCardSize() { return this.open ? 9 : 1; }
  // folded by default (config open: true unfolds it); a click on the title opens or closes it, remembered
  get open() {
    if (this._isOpen === undefined) {
      let saved = null;
      try { saved = localStorage.getItem('homeems-calendar-open'); } catch (e) { /* private mode */ }
      this._isOpen = saved != null ? saved === '1' : !!(this._config && this._config.open);
    }
    return this._isOpen;
  }
  _toggle() {
    this._isOpen = !this.open;
    try { localStorage.setItem('homeems-calendar-open', this._isOpen ? '1' : '0'); } catch (e) { /* private mode */ }
    this._scrolled = false;
    if (this._isOpen) { this._range = ''; this._load(); }
    else this._loadNext();
    this._render();
  }
  set entity(v) { if (v !== (this._config || {}).entity) { this._config = Object.assign({}, this._config, { entity: v }); this._range = ''; if (this._hass) this._load(); } }
  get entity() { return (this._config || {}).entity || ''; }
  set hass(h) {
    const first = !this._hass, tz = h && h.config && h.config.time_zone;
    this._hass = h;
    if (tz && tz !== ZONE) { // known only now: what "today" is depends on it
      setZone(tz);
      if (first) { this._anchor = dayStart(wallNow()); this._sel = dayStart(wallNow()); }
    }
    // drawn again only when what it shows changes: the language, or what the calendar can do
    const st = h && h.states[this.entity], sig = `${this.lang}|${this._clock.hourCycle || ''}|${st ? st.attributes.supported_features : '-'}|${st ? st.attributes.friendly_name : ''}`;
    if (first) { this._sig = sig; this._load(); this._render(); }
    else if (sig !== this._sig) {
      const came = st && /\|-\|/.test(this._sig || '');
      this._sig = sig;
      if (came) { this._range = ''; this._load(); } // the calendar appeared after the card (Home Assistant starting)
      this._render();
    }
  }
  get hass() { return this._hass; }
  connectedCallback() {
    if (!this._ro && window.ResizeObserver) {
      this._ro = new ResizeObserver(() => {
        const n = this.clientWidth > 0 && this.clientWidth < 600;
        if (n !== this._narrow) { this._narrow = n; this.toggleAttribute('narrow', n); this._render(); }
        else this._scrollStart();
      });
      this._ro.observe(this);
    }
    if (!this._timer) this._timer = setInterval(() => { if (!document.hidden) this._load(true); }, 5 * 60000);
  }
  disconnectedCallback() {
    if (this._ro) { this._ro.disconnect(); this._ro = null; }
    if (this._esc) { document.removeEventListener('keydown', this._esc); this._esc = null; }
    clearInterval(this._timer); this._timer = null;
  }
  get lang() {
    const h = this._hass || {}, l = (h.locale && h.locale.language) || h.language || navigator.language || 'en';
    return String(l).toLowerCase().startsWith('nl') ? 'nl' : 'en';
  }
  t(k, v) {
    let s = (TEXT[this.lang] || TEXT.en)[k] ?? TEXT.en[k] ?? k;
    if (v) for (const [a, b] of Object.entries(v)) s = s.split(`{${a}}`).join(String(b));
    return s;
  }
  get features() {
    const st = this._hass && this._hass.states[this.entity];
    return st ? Number(st.attributes.supported_features) || 0 : 0;
  }
  can(what) { return !!(this.features & FEATURE[what]); }
  // the days shown: a week from Monday, or the weeks that hold the month
  get span() {
    if (this._view === 'week') { const a = monday(this._anchor); return [a, addDays(a, 7)]; }
    const first = clockDate(this._anchor.getUTCFullYear(), this._anchor.getUTCMonth(), 1);
    const a = monday(first), last = clockDate(first.getUTCFullYear(), first.getUTCMonth() + 1, 0);
    const weeks = Math.ceil((Math.round((dayStart(last) - a) / DAY_MS) + 1) / 7);
    return [a, addDays(a, weeks * 7)];
  }
  // the first event not yet over, for the folded line (8 weeks ahead)
  async _loadNext() {
    const ent = this.entity;
    if (!this._hass || !ent || !this._hass.states[ent]) return;
    const now = wallNow(), end = addDays(now, 56);
    try {
      const raw = await this._hass.callApi('GET', `calendars/${ent}?start=${encodeURIComponent(instant(now).toISOString())}&end=${encodeURIComponent(instant(end).toISOString())}`);
      const evs = (raw || []).map(normalize).filter(e => e.e > now).sort((x, y) => x.s - y.s);
      // an all-day event of today is no news once the day has begun: a timed one that is still coming goes first
      this._next = evs.find(e => !(e.allDay && e.s <= now)) || evs[0] || null;
    } catch (err) { this._next = undefined; }
    if (!this.open) this._render();
  }
  _nextText(e) {
    const now = wallNow(), today = dayStart(now);
    let day;
    if (e.s <= now) day = this.t('now_l');
    else if (sameDay(e.s, today)) day = this.t('today_l');
    else if (sameDay(e.s, addDays(today, 1))) day = this.t('tomorrow_l');
    else day = this._fmt(e.s, { weekday: 'short', day: 'numeric', month: 'short' });
    const at = e.allDay || e.s <= now ? '' : ' ' + this._time(e.s);
    return `${day}${at}`;
  }
  async _load(quiet) {
    const ent = this.entity;
    if (!this.open) { this._loadNext(); this._render(); return; }
    if (!this._hass || !ent || !this._hass.states[ent]) { this._render(); return; }
    const [a, b] = this.span, key = `${ent}|${a.getTime()}|${b.getTime()}`;
    if (key === this._range && !quiet) return;
    this._range = key;
    if (!quiet) { this._busy = true; this._render(); }
    try {
      const raw = await this._hass.callApi('GET', `calendars/${ent}?start=${encodeURIComponent(instant(a).toISOString())}&end=${encodeURIComponent(instant(b).toISOString())}`);
      if (key !== this._range) return; // navigated on meanwhile
      this._events = (raw || []).map(normalize).sort((x, y) => x.s - y.s || (y.e - y.s) - (x.e - x.s));
      this._err = '';
    } catch (err) {
      if (key !== this._range) return;
      this._err = this.t('err_load', { e: (err && (err.message || err.body || err.error)) || String(err) });
    }
    this._busy = false;
    this._render();
  }
  _go(step) {
    const today = dayStart(wallNow());
    if (step === 0) { this._anchor = today; this._sel = today; }
    else if (this._view === 'week') { this._anchor = addDays(this._anchor, 7 * step); this._sel = monday(this._anchor); }
    else {
      this._anchor = clockDate(this._anchor.getUTCFullYear(), this._anchor.getUTCMonth() + step, 1);
      this._sel = this._anchor.getUTCMonth() === today.getUTCMonth() && this._anchor.getUTCFullYear() === today.getUTCFullYear() ? today : this._anchor;
    }
    this._scrolled = false;
    this._load();
    this._render();
  }
  _setView(v) {
    if (v === this._view) return;
    this._view = v;
    this._anchor = dayStart(this._sel || this._anchor);
    this._scrolled = false;
    this._load();
    this._render();
  }
  _on(day) { const a = dayStart(day), b = addDays(a, 1); return this._events.filter(e => e.s < b && e.e > a); }
  _isTrip(e) {
    return (this.trips || []).some(t => t && (t.start || t.at) && Math.abs(wall(t.start || t.at) - e.s) < 60000
      && (!t.title || t.title === e.summary)) || !!this._leg(e);
  }
  // an event in the trip of that day (all events as one trip): its distance from the place before, and for the last
  // one the way back home
  _leg(e) {
    for (const t of this.trips || []) {
      const st = t && t.stops;
      if (!st || st.length < 2) continue;
      const i = st.findIndex(x => x.start && Math.abs(wall(x.start) - e.s) < 60000 && (!x.title || x.title === e.summary));
      if (i >= 0) return { km: st[i].km, back: i === st.length - 1 ? t.back_km : null };
    }
    return null;
  }
  _legText(e, short) {
    const l = this._leg(e);
    if (!l || (l.km == null && l.back == null)) return '';
    const n = v => new Intl.NumberFormat(this.lang === 'nl' ? 'nl-NL' : 'en', { maximumFractionDigits: 1 }).format(v);
    return [l.km != null ? this.t(short ? 'leg_s' : 'leg', { km: n(l.km) }) : '', l.back != null ? this.t('leg_home', { km: n(l.back) }) : ''].filter(Boolean).join(' · ');
  }
  _fmt(d, o) { return new Intl.DateTimeFormat(this.lang === 'nl' ? 'nl-NL' : (this._hass && this._hass.locale && this._hass.locale.language) || 'en', { ...o, timeZone: 'UTC' }).format(d); }
  // the 12 or 24-hour clock chosen in Home Assistant; else as the language has it
  get _clock() { const c = { 12: 'h12', 24: 'h23' }[((this._hass && this._hass.locale) || {}).time_format]; return c ? { hourCycle: c } : {}; }
  _time(d) { return this._fmt(d, { hour: '2-digit', minute: '2-digit', ...this._clock }); }
  _title() {
    const [a, b] = this.span;
    if (this._view === 'month') return this._fmt(this._anchor, { month: 'long', year: 'numeric' });
    const z = addDays(b, -1), sameM = a.getUTCMonth() === z.getUTCMonth();
    const left = this._fmt(a, sameM ? { day: 'numeric' } : { day: 'numeric', month: 'short' });
    return `${left} – ${this._fmt(z, { day: 'numeric', month: 'short', year: 'numeric' })}`;
  }

  _render() {
    const root = this.shadowRoot;
    if (!this._config) return;
    if (this.clientWidth > 0) { // phone-sized: a list instead of the hour grid, dots in the month
      const n = this.clientWidth < 600;
      if (n !== this._narrow) { this._narrow = n; this.toggleAttribute('narrow', n); }
    }
    const ent = this.entity, st = this._hass && this._hass.states[ent];
    const name = st ? (st.attributes.friendly_name || ent) : this.t('title');
    let body;
    if (!ent) body = `<div class="msg">${esc(this.t('no_cal'))}</div>`;
    else if (this._hass && !st) body = `<div class="msg">${esc(this.t('gone', { e: ent }))}</div>`;
    else body = this._view === 'week' ? (this._narrow ? this._weekList() : this._weekGrid()) : this._monthGrid();
    const [a] = this.span;
    const sub = this._view === 'week' ? this.t('week_n', { n: isoWeek(a) }) : '';
    const scrollTop = root.querySelector('.hours') ? root.querySelector('.hours').scrollTop : null;
    root.innerHTML = `<style>${CSS}</style><ha-card>
      <div class="hdr">
        <button class="nm" data-act="toggle" aria-expanded="${this.open}"><span class="cal-ic" aria-hidden="true">${ICON_CAL}</span><span class="nmt">${esc(this._config.title || name)}</span><span class="chev${this.open ? ' up' : ''}" aria-hidden="true">${CHEV_R}</span></button>
        ${!this.open && ent && st && this._next !== undefined ? (this._next
          ? `<button class="nxt" data-act="nextev" title="${esc(this._tip(this._next))}"><span class="nxw">${esc(this._nextText(this._next))}</span>${this._isTrip(this._next) ? CAR : ''}<span class="nxs">${esc(this._next.summary)}</span></button>`
          : `<span class="nxt none">${esc(this.t('next_none'))}</span>`) : ''}
        ${this.open && ent && st && this.can('create') ? `<button class="add" data-act="new" title="${esc(this.t('add'))}"><span aria-hidden="true">+</span><span class="lbl">${esc(this.t('add'))}</span></button>` : ''}
      </div>
      ${!this.open ? '' : `${ent && st ? `<div class="bar">
        <div class="nav">
          <button class="ic" data-act="prev" aria-label="${esc(this.t('prev'))}" title="${esc(this.t('prev'))}">${CHEV_L}</button>
          <button class="ic" data-act="next" aria-label="${esc(this.t('next'))}" title="${esc(this.t('next'))}">${CHEV_R}</button>
          <button class="today" data-act="today">${esc(this.t('today'))}</button>
        </div>
        <div class="ttl"><b>${esc(this._title())}</b>${sub ? `<small>${esc(sub)}</small>` : ''}${this._busy ? `<span class="spin" aria-label="${esc(this.t('loading'))}"></span>` : ''}</div>
        <div class="seg" role="tablist">
          <button role="tab" aria-selected="${this._view === 'week'}" class="${this._view === 'week' ? 'on' : ''}" data-act="view|week">${esc(this.t('week'))}</button>
          <button role="tab" aria-selected="${this._view === 'month'}" class="${this._view === 'month' ? 'on' : ''}" data-act="view|month">${esc(this.t('month'))}</button>
        </div>
      </div>` : ''}
      ${this._err ? `<div class="err">${esc(this._err)}</div>` : ''}
      ${this._clip ? `<div class="clip" role="status"><span>${esc(this._clipMsg ? this._clipMsg + ' · ' : '')}${esc(this.t(this._narrow ? 'clip_day' : 'clip', { s: this._clip.summary }))}</span>
        <button data-act="clipx">${esc(this.t('clip_x'))}</button></div>` : ''}
      ${ent && st && !this.can('create') && !this.can('update') ? `<div class="note">${esc(this.t('readonly'))}</div>` : ''}
      <div class="body">${body}</div>`}
    </ha-card>`;
    this._wire();
    // the hours keep where they were scrolled to (once laid out: the new content has no size yet)
    const hrs = root.querySelector('.hours');
    if (hrs) {
      const put = () => { if (!this._scrolled) this._scrollStart(); else if (scrollTop != null) hrs.scrollTop = scrollTop; };
      put();
      requestAnimationFrame(put);
    }
  }
  // the week opens around now (this week) or at the first event: once it is shown (a hidden tab has no size yet)
  _scrollStart() {
    const hrs = this.shadowRoot.querySelector('.hours');
    if (!hrs || this._scrolled || !hrs.clientHeight || !hrs.scrollHeight) return;
    const now = wallNow(), [a, b] = this.span, inView = now >= a && now < b;
    const first = this._events.filter(e => !e.allDay).reduce((m, e) => Math.min(m, e.s.getUTCHours()), 24);
    const h = inView ? Math.max(0, now.getUTCHours() - 2) : Math.min(first, 8);
    hrs.scrollTop = Math.max(0, h) * HOUR_H;
    this._scrolled = true;
  }
  _chip(e, day, cls = '') {
    const time = e.allDay || (!sameDay(e.s, day) && e.s < dayStart(day)) ? '' : `<span class="tm">${esc(this._time(e.s))}</span>`;
    return `<button class="chip ${e.allDay ? 'ad' : ''} ${cls}" data-ev="${this._events.indexOf(e)}" title="${esc(this._tip(e, true))}">${this._isTrip(e) ? CAR : ''}${time}<span class="sm">${esc(e.summary)}</span></button>`;
  }
  _tip(e, how) {
    const when = e.allDay ? this.t('all_day') : `${this._time(e.s)} – ${this._time(e.e)}`;
    return [e.summary, when, e.location, this._legText(e)].filter(Boolean).join(' · ') + (how && (this.can('create') || this.can('update')) ? '\n' + this.t('copy_how') : '');
  }
  _clipOf(e) {
    return { summary: e.summary, description: e.description || '', location: e.location || '', s: new Date(e.s), e: new Date(e.e), allDay: !!e.allDay };
  }
  // dragging in the week: 'move' puts the event (this occurrence of a repeating one) at the time where it is let go,
  // 'copy' (Alt/Ctrl/Cmd) puts a copy there; on quarters, the length stays
  _drag(ev, b, e, mode, y0) {
    const root = this.shadowRoot, r0 = b.getBoundingClientRect(), grab = (y0 ?? ev.clientY) - r0.top;
    const ghost = b.cloneNode(true);
    ghost.classList.add('ghost'); ghost.classList.remove('picked'); ghost.removeAttribute('data-ev');
    ghost.style.left = '2px'; ghost.style.width = 'calc(100% - 4px)';
    if (mode === 'move') b.classList.add('moving');
    this._dragging = true;
    const ownCol = b.closest('.col'), own = ownCol ? parseYmd(ownCol.dataset.slot) : dayStart(e.s), later = e.s < own;
    let spot = null;
    const at = m => {
      const col = root.elementsFromPoint(m.clientX, m.clientY).find(x => x.classList && x.classList.contains('col'));
      if (!col) return null;
      const r = col.getBoundingClientRect();
      const mins = Math.max(0, Math.min(24 * 60 - 15, Math.round((m.clientY - grab - r.top) / HOUR_H * 4) * 15));
      const d = parseYmd(col.dataset.slot);
      if (later) { // the part after midnight of an event that began before: moved by as much as it was dragged
        const by = daysBetween(own, d) * 1440 + mins;
        const w = clockDate(e.s.getUTCFullYear(), e.s.getUTCMonth(), e.s.getUTCDate(), e.s.getUTCHours(), e.s.getUTCMinutes() + by);
        return { col, mins, when: w };
      }
      return { col, mins, when: clockDate(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate(), Math.floor(mins / 60), mins % 60) };
    };
    const move = m => {
      if (m.cancelable && m.pointerType !== 'mouse') m.preventDefault();
      spot = at(m);
      if (!spot) { ghost.remove(); return; }
      if (ghost.parentNode !== spot.col) spot.col.appendChild(ghost);
      ghost.style.top = `${(spot.mins / 60 * HOUR_H).toFixed(1)}px`;
      const tm = ghost.querySelector('.bt'); if (tm) tm.textContent = this._time(spot.when);
    };
    const end = () => {
      window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', end);
      ghost.remove(); b.classList.remove('moving', 'picked'); this._dragging = false;
      this._held = true; setTimeout(() => { this._held = false; }, 50); // the click that ends the drag opens nothing
    };
    const up = m => {
      end();
      spot = at(m);
      if (!spot || Math.abs(spot.when - e.s) < 60000) return;
      if (mode === 'copy') this._paste(spot.when, false, Object.assign(this._clipOf(e), { allDay: false }));
      else this._move(e, spot.when);
    };
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', up); window.addEventListener('pointercancel', end);
    move(ev);
  }
  // an event moved to another start (the same length); of a repeating one only this occurrence
  async _move(e, start) {
    if (!this._hass || !e.uid) return;
    const end = new Date(start.getTime() + (e.e - e.s));
    const event = { summary: e.summary, description: e.description || '', location: e.location || '', dtstart: isoLocal(start), dtend: isoLocal(end) };
    if (e.rrule && !e.rid) event.rrule = e.rrule; // a series without occurrences of its own: the series moves
    try {
      await this._hass.callWS(Object.assign({ type: 'calendar/event/update', entity_id: this.entity, uid: e.uid, event },
        e.rid ? { recurrence_id: e.rid, recurrence_range: '' } : {}));
      this._err = null;
      await this._changed();
    } catch (err) {
      this._err = this.t('err_save', { e: (err && (err.message || err.code)) || String(err) });
    }
    this._render();
  }
  _monthGrid() {
    const [a, b] = this.span, today = wallNow(), month = this._anchor.getUTCMonth();
    const heads = DAYS.map((_, i) => `<div class="wd">${esc(this._fmt(addDays(a, i), { weekday: this._narrow ? 'narrow' : 'short' }))}</div>`).join('');
    let cells = '';
    for (let d = a; d < b; d = addDays(d, 1)) {
      const evs = this._on(d), other = d.getUTCMonth() !== month, sel = this._narrow && this._sel && sameDay(d, this._sel);
      const max = 3, shown = evs.slice(0, this._narrow ? 0 : max);
      const inner = this._narrow
        ? `<div class="dots">${evs.slice(0, 4).map(e => `<i class="${this._isTrip(e) ? 'tr' : ''}"></i>`).join('')}</div>`
        : shown.map(e => this._chip(e, d)).join('') + (evs.length > max ? `<button class="more" data-act="week|${ymd(d)}">${esc(this.t('more', { n: evs.length - max }))}</button>` : '');
      cells += `<div class="cell${other ? ' oth' : ''}${sel ? ' sel' : ''}${sameDay(d, today) ? ' now' : ''}" data-day="${ymd(d)}">
        <span class="dn">${d.getUTCDate()}</span>${inner}</div>`;
    }
    let list = '';
    if (this._narrow && this._sel) {
      const evs = this._on(this._sel);
      list = `<div class="daylist"><div class="dlh"><b>${esc(this._fmt(this._sel, { weekday: 'long', day: 'numeric', month: 'long' }))}</b>
        ${this.can('create') ? `<button class="ic plus" data-act="newon|${ymd(this._sel)}" aria-label="${esc(this.t('add_on', { d: this._fmt(this._sel, { day: 'numeric', month: 'long' }) }))}">+</button>` : ''}</div>
        ${evs.length ? evs.map(e => this._row(e, this._sel)).join('') : `<div class="empty">${esc(this.t('none'))}</div>`}</div>`;
    }
    return `<div class="month" data-swipe><div class="wds">${heads}</div><div class="cells">${cells}</div></div>${list}`;
  }
  _row(e, day) {
    const when = e.allDay ? this.t('all_day') : `${sameDay(e.s, day) || e.s >= dayStart(day) ? this._time(e.s) : '…'} – ${sameDay(e.e, day) ? this._time(e.e) : '…'}`;
    return `<button class="row" data-ev="${this._events.indexOf(e)}"><span class="bar1${this._isTrip(e) ? ' tr' : ''}"></span>
      <span class="rw"><span class="rt">${esc(when)}</span><span class="rs">${this._isTrip(e) ? CAR : ''}${esc(e.summary)}</span>${e.location ? `<span class="rl">${esc(e.location)}</span>` : ''}${this._legText(e) ? `<span class="rl km">${CAR}${esc(this._legText(e))}</span>` : ''}</span></button>`;
  }
  _weekList() {
    const [a] = this.span, today = wallNow();
    let out = '';
    for (let i = 0; i < 7; i++) {
      const d = addDays(a, i), evs = this._on(d);
      out += `<div class="wl${sameDay(d, today) ? ' now' : ''}"><div class="dlh"><span class="wdl"><b>${esc(this._fmt(d, { weekday: 'short' }))}</b> ${esc(this._fmt(d, { day: 'numeric', month: 'short' }))}</span>
        ${this.can('create') ? `<button class="ic plus" data-act="newon|${ymd(d)}" aria-label="${esc(this.t('add_on', { d: this._fmt(d, { day: 'numeric', month: 'long' }) }))}">+</button>` : ''}</div>
        ${evs.length ? evs.map(e => this._row(e, d)).join('') : `<div class="empty">${esc(this.t('none'))}</div>`}</div>`;
    }
    return `<div class="wlist" data-swipe>${out}</div>`;
  }
  _weekGrid() {
    const [a] = this.span, today = wallNow();
    const days = [...Array(7)].map((_, i) => addDays(a, i));
    const heads = days.map(d => `<div class="dh${sameDay(d, today) ? ' now' : ''}" data-day="${ymd(d)}"><span>${esc(this._fmt(d, { weekday: 'short' }))}</span><b>${d.getUTCDate()}</b></div>`).join('');
    const allDay = days.map(d => `<div class="adc" data-day="${ymd(d)}">${this._on(d).filter(e => e.allDay).map(e => this._chip(e, d)).join('')}</div>`).join('');
    const hasAll = this._events.some(e => e.allDay);
    const own = this._clock, h24 = own.hourCycle ? own.hourCycle === 'h23' : this.lang === 'nl';
    const hourLbl = h => h24 ? `${pad(h)}:00` : this._fmt(clockDate(2000, 0, 1, h), { hour: 'numeric', ...own });
    const hours = [...Array(24)].map((_, h) => `<div class="hl" style="top:${h * HOUR_H}px"><span>${h ? esc(hourLbl(h)) : ''}</span></div>`).join('');
    const cols = days.map(d => {
      const ds = dayStart(d), de = addDays(ds, 1);
      const segs = this._events.filter(e => !e.allDay && e.s < de && e.e > ds)
        .map(e => ({ e, s: Math.max(e.s, ds), f: Math.min(e.e, de) }))
        .sort((x, y) => x.s - y.s || y.f - x.f);
      // side by side where they overlap
      const lanes = [], groups = [];
      let group = null, groupEnd = 0;
      for (const g of segs) {
        if (!group || g.s >= groupEnd) { group = []; groups.push(group); groupEnd = 0; lanes.length = 0; }
        let lane = lanes.findIndex(end => end <= g.s);
        if (lane < 0) { lane = lanes.length; lanes.push(0); }
        lanes[lane] = g.f; g.lane = lane; group.push(g); groupEnd = Math.max(groupEnd, g.f);
        group.n = Math.max(group.n || 0, lanes.length);
      }
      const blocks = groups.flatMap(gr => gr.map(g => {
        const y0 = clockH(g.s, d), top = y0 * HOUR_H, hgt = Math.max(HOUR_H / 2.4, (clockH(g.f, d) - y0) * HOUR_H - 2);
        // as wide as the lanes to its right that hold nothing at its time
        let span = 1;
        while (g.lane + span < gr.n && !gr.some(o => o !== g && o.lane === g.lane + span && o.s < g.f && o.f > g.s)) span++;
        const w = 100 / gr.n, short = hgt < HOUR_H * 0.9;
        return `<button class="blk${this._isTrip(g.e) ? ' tr' : ''}${short ? ' short' : ''}" data-ev="${this._events.indexOf(g.e)}" title="${esc(this._tip(g.e, true))}"
          style="top:${top.toFixed(1)}px;height:${hgt.toFixed(1)}px;left:calc(${(g.lane * w).toFixed(3)}% + 2px);width:calc(${(w * span).toFixed(3)}% - 4px)">
          <span class="bs">${this._isTrip(g.e) ? CAR : ''}${esc(g.e.summary)}</span><span class="bt">${esc(this._time(g.e.s))}${short ? '' : ' – ' + esc(this._time(g.e.e))}</span>${!short && g.e.location ? `<span class="bt">${esc(g.e.location)}</span>` : ''}${!short && this._legText(g.e, true) ? `<span class="bt km">${CAR}${esc(this._legText(g.e, true))}</span>` : ''}</button>`;
      })).join('');
      const nowLine = sameDay(d, today) ? `<div class="nowl" style="top:${(clockH(today, d) * HOUR_H).toFixed(1)}px"></div>` : '';
      return `<div class="col${sameDay(d, today) ? ' now' : ''}" data-slot="${ymd(d)}">${blocks}${nowLine}</div>`;
    }).join('');
    return `<div class="week" data-swipe>
      <div class="wh"><div class="gut"></div>${heads}</div>
      ${hasAll ? `<div class="wa"><div class="gut"><small>${esc(this.t('all_day'))}</small></div>${allDay}</div>` : ''}
      <div class="hours"><div class="grid" style="height:${24 * HOUR_H}px"><div class="gut">${hours}</div>${cols}</div></div>
    </div>`;
  }
  _wire() {
    const root = this.shadowRoot;
    root.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', ev => {
      ev.stopPropagation();
      const [act, arg] = b.dataset.act.split('|');
      if (act === 'toggle') this._toggle();
      else if (act === 'nextev') { if (this._next) this._open(this._next); }
      else if (act === 'prev') this._go(-1);
      else if (act === 'next') this._go(1);
      else if (act === 'today') this._go(0);
      else if (act === 'view') this._setView(arg);
      else if (act === 'week') { this._sel = parseYmd(arg); this._anchor = this._sel; this._view = 'week'; this._scrolled = false; this._load(); this._render(); }
      else if (act === 'new') this._newAt(null);
      else if (act === 'newon') this._newAt(parseYmd(arg), true);
      else if (act === 'clipx') this._drop();
    }));
    root.querySelectorAll('[data-ev]').forEach(b => {
      const e = this._events[Number(b.dataset.ev)];
      const edit = this.can('create') || this.can('update');
      b.addEventListener('click', ev => {
        ev.stopPropagation();
        if (!e) return;
        // a double click copies: the single click waits a moment to know which it is
        if (!this.can('create')) { this._open(e); return; }
        clearTimeout(this._clickT);
        this._clickT = setTimeout(() => this._open(e), 260);
      });
      if (!edit) return;
      b.addEventListener('dblclick', ev => {
        ev.stopPropagation(); ev.preventDefault();
        clearTimeout(this._clickT);
        if (!e || !this.can('create')) return;
        // a copy two hours later (all day: the next day), to drag where it belongs
        this._paste(e.allDay ? addDays(dayStart(e.s), 1) : new Date(e.s.getTime() + 2 * 3600000), false, this._clipOf(e));
      });
      // copy to the clipboard: a right click
      b.addEventListener('contextmenu', ev => { if (!this.can('create')) return; ev.preventDefault(); ev.stopPropagation(); this._held = false; this._hold(e); });
      const grid = b.classList.contains('blk');
      if (grid) b.addEventListener('touchmove', ev => { if (this._dragging) ev.preventDefault(); }, { passive: false });
      b.addEventListener('pointerdown', ev => {
        if (ev.button > 0) return;
        const x0 = ev.clientX, y0 = ev.clientY, mouse = ev.pointerType === 'mouse';
        const copy = mouse && (ev.altKey || ev.ctrlKey || ev.metaKey);
        if (mouse) {
          // the mouse: moving it a little with the button down drags (Alt/Ctrl/Cmd: a copy), else it is a click
          if (!grid || (copy ? !this.can('create') : !this.can('update'))) return;
          if (copy) ev.preventDefault();
          const mv = m => { if (Math.abs(m.clientX - x0) > 5 || Math.abs(m.clientY - y0) > 5) { off(); this._drag(m, b, e, copy ? 'copy' : 'move', y0); } };
          const off = () => { window.removeEventListener('pointermove', mv); window.removeEventListener('pointerup', off); };
          window.addEventListener('pointermove', mv); window.addEventListener('pointerup', off);
          return;
        }
        // touch: hold it; then drag to move it, or let go to put it on the clipboard (a copy on the next tap)
        let picked = false;
        const stop = () => { clearTimeout(timer); b.removeEventListener('pointermove', mv); b.removeEventListener('pointerup', up); b.removeEventListener('pointercancel', stop); };
        const mv = m => {
          if (!picked) { if (Math.abs(m.clientX - x0) > 8 || Math.abs(m.clientY - y0) > 8) stop(); return; }
          if (grid && this.can('update') && (Math.abs(m.clientX - x0) > 6 || Math.abs(m.clientY - y0) > 6)) { stop(); this._drag(m, b, e, 'move', y0); }
        };
        const up = () => {
          stop();
          if (!picked) return;
          this._dragging = false; b.classList.remove('picked');
          this._held = true; setTimeout(() => { this._held = false; }, 400); // only the click of this very touch
          this._hold(e);
        };
        const timer = setTimeout(() => {
          picked = true; this._dragging = grid; b.classList.add('picked');
          if (navigator.vibrate) navigator.vibrate(15);
          try { b.setPointerCapture(ev.pointerId); } catch (x) { /* still heard */ }
        }, 500);
        b.addEventListener('pointermove', mv); b.addEventListener('pointerup', up); b.addEventListener('pointercancel', () => { stop(); this._dragging = false; b.classList.remove('picked'); });
      });
    });
    // month: a day picked (narrow) or an event added on it
    root.querySelectorAll('.cell[data-day]').forEach(c => c.addEventListener('click', () => {
      const d = parseYmd(c.dataset.day);
      if (this._narrow) { this._sel = d; if (d.getUTCMonth() !== this._anchor.getUTCMonth()) { this._anchor = clockDate(d.getUTCFullYear(), d.getUTCMonth(), 1); this._load(); } this._render(); }
      else if (this.can('create')) this._newAt(d, true);
    }));
    root.querySelectorAll('.dh[data-day], .adc[data-day]').forEach(c => c.addEventListener('click', () => {
      if (this.can('create')) this._newAt(parseYmd(c.dataset.day), true, true);
    }));
    // week: a click in an hour adds an event at that half hour
    root.querySelectorAll('.col[data-slot]').forEach(c => c.addEventListener('click', ev => {
      if (!this.can('create') || ev.target !== c) return;
      const r = c.getBoundingClientRect(), y = ev.clientY - r.top;
      const mins = Math.max(0, Math.min(23.5 * 60, Math.floor(y / HOUR_H * 2) * 30));
      const d = parseYmd(c.dataset.slot);
      this._newAt(clockDate(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate(), Math.floor(mins / 60), mins % 60));
    }));
    // swipe to the previous or next week or month
    const sw = root.querySelector('[data-swipe]');
    if (sw) {
      let x0 = null, y0 = 0;
      sw.addEventListener('touchstart', ev => {
        // a held event that was drawn anew never heard the finger leave: with a new touch nothing is dragged yet
        if (ev.touches.length === 1) this._dragging = false;
        const t = ev.touches[0]; x0 = t.clientX; y0 = t.clientY;
      }, { passive: true });
      sw.addEventListener('touchend', ev => {
        if (x0 == null) return;
        if (this._held || this._dragging) { x0 = null; return; } // an event was held or dragged
        const t = ev.changedTouches[0], dx = t.clientX - x0, dy = t.clientY - y0;
        x0 = null;
        if (Math.abs(dx) > 60 && Math.abs(dy) < Math.abs(dx) * 0.6) this._go(dx < 0 ? 1 : -1);
      }, { passive: true });
    }
  }
  // a new event: at a moment, or on a day (the next whole hour today, else 09:00), or all day
  _newAt(at, isDay, allDay) {
    if (!this.can('create')) return;
    if (this._clip && at) { this._paste(at, isDay); return; }
    const now = wallNow();
    let s;
    if (at && !isDay) s = at;
    else {
      const d = at || (this._view === 'month' ? this._sel || this._anchor : (now >= this.span[0] && now < this.span[1] ? now : this.span[0]));
      s = sameDay(d, now) ? clockDate(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate(), now.getUTCHours() + 1) : clockDate(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate(), 9);
    }
    const e = allDay ? { s: dayStart(s), e: addDays(dayStart(s), 1), allDay: true } : { s, e: new Date(s.getTime() + 3600000), allDay: false };
    this._open(Object.assign({ summary: '', description: '', location: '', uid: null, rid: null, rrule: '' }, e), true);
  }
  _open(ev, isNew, copy) {
    eventDialog(this, ev, !!isNew, !!copy);
  }
  // a copy of an event (one occurrence of a repeating one): the same title, time, location and description as a new
  // single event, to put on another day; the repetition is not copied (a copy of a series would double it)
  _copy(ev) {
    if (!this.can('create')) return;
    this._open({ summary: ev.summary, description: ev.description || '', location: ev.location || '', uid: null, rid: null,
      rrule: '', s: new Date(ev.s), e: new Date(ev.e), allDay: !!ev.allDay }, true, true);
  }
  // copying from the week or month: the event is held ("on the clipboard") and every click on a day or a time puts a
  // copy there, until stopped (Esc or the Stop button); a single copy, the repetition is not copied
  _hold(ev) {
    if (!this.can('create') || !ev) return;
    this._clip = { summary: ev.summary, description: ev.description || '', location: ev.location || '',
      s: new Date(ev.s), e: new Date(ev.e), allDay: !!ev.allDay };
    this._clipMsg = null;
    if (!this._esc) {
      this._esc = e => { if (e.key === 'Escape' && this._clip && !document.querySelector('homeems-calendar-dialog')) this._drop(); };
      document.addEventListener('keydown', this._esc);
    }
    this._render();
  }
  _drop() {
    this._clip = null; this._clipMsg = null;
    if (this._esc) { document.removeEventListener('keydown', this._esc); this._esc = null; }
    this._render();
  }
  // a copy at a moment (a time in the week) or on a day (at the event's own time)
  async _paste(at, isDay, clip) {
    const c = clip || this._clip;
    if (!c || !this._hass) return;
    const s = c.allDay ? dayStart(at)
      : isDay ? clockDate(at.getUTCFullYear(), at.getUTCMonth(), at.getUTCDate(), c.s.getUTCHours(), c.s.getUTCMinutes()) : at;
    const e = c.allDay ? addDays(s, Math.max(1, daysBetween(c.s, c.e))) : new Date(s.getTime() + (c.e - c.s));
    const event = { summary: c.summary, description: c.description, location: c.location,
      dtstart: c.allDay ? ymd(s) : isoLocal(s), dtend: c.allDay ? ymd(e) : isoLocal(e) };
    try {
      await this._hass.callWS({ type: 'calendar/event/create', entity_id: this.entity, event });
      this._err = null;
      this._clipMsg = this.t('copied', { d: this._fmt(s, c.allDay ? { weekday: 'long', day: 'numeric', month: 'long' }
        : { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit', ...this._clock }) });
      await this._changed();
    } catch (err) {
      this._err = this.t('err_save', { e: (err && (err.message || err.code)) || String(err) });
    }
    this._render();
  }
  async _changed() {
    this._range = '';
    if (!this.open) this._loadNext();
    await this._load(true);
    try { await this._hass.callWS(Object.assign({ type: 'homeems/trips_refresh', calendar: this.entity }, this._config.entry_id ? { entry_id: this._config.entry_id } : {})); } catch (e) { /* HomeEMS reads it at its next round */ }
  }
}

const ICON_CAL = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/></svg>';
const CHEV_L = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 5l-7 7 7 7"/></svg>';
const CHEV_R = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 5l7 7-7 7"/></svg>';
const CAR = '<svg class="car" viewBox="0 0 24 24" width="12" height="12" fill="currentColor" aria-hidden="true"><path d="M5 11l1.6-4.2A2 2 0 0 1 8.5 5.5h7a2 2 0 0 1 1.9 1.3L19 11a2 2 0 0 1 1.5 2v3.5a1 1 0 0 1-1 1H19a2 2 0 0 1-4 0H9a2 2 0 0 1-4 0h-.5a1 1 0 0 1-1-1V13A2 2 0 0 1 5 11zm2.2-.2h9.6l-1.1-3a.8.8 0 0 0-.7-.5H9a.8.8 0 0 0-.7.5z"/></svg>';

const CSS = `
  :host{display:block}
  ha-card{padding:14px 14px 12px;overflow:hidden}
  button{font:inherit;color:inherit;cursor:pointer}
  button:focus-visible{outline:2px solid var(--primary-color);outline-offset:2px}
  .hdr{display:flex;align-items:center;gap:10px;margin-bottom:10px}
  .nm{flex:1;display:flex;align-items:center;gap:8px;font-size:1.05em;font-weight:600;color:var(--primary-text-color);min-width:0;border:0;background:none;padding:4px 0;text-align:left}
  .nmt{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .nxt{display:flex;align-items:center;gap:6px;min-width:0;max-width:60%;border:0;background:var(--secondary-background-color,rgba(127,127,127,.12));color:var(--primary-text-color);border-radius:999px;padding:4px 12px;font:inherit;font-size:.88em;cursor:pointer}
  .nxt.none{background:none;color:var(--secondary-text-color);cursor:default}
  .nxw{color:var(--secondary-text-color);white-space:nowrap;flex:none}
  .nxs{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .nxt svg{width:14px;height:14px;flex:none}
  .chev{display:flex;color:var(--secondary-text-color);transition:transform .2s} .chev.up{transform:rotate(90deg)}
  ha-card:has(.nm[aria-expanded=false]) .hdr{margin-bottom:0}
  @media (prefers-reduced-motion:reduce){.chev{transition:none}}
  .cal-ic{color:var(--primary-color);display:flex}
  .add{display:flex;align-items:center;gap:6px;border:0;background:var(--primary-color);color:var(--text-primary-color,#fff);border-radius:999px;padding:7px 14px;font-weight:600;font-size:.9em}
  .add span:first-child{font-size:1.25em;line-height:1;margin-top:-1px}
  .bar{display:grid;grid-template-columns:auto 1fr auto;align-items:center;gap:10px;margin-bottom:10px}
  .nav{display:flex;align-items:center;gap:4px}
  .ic{display:flex;align-items:center;justify-content:center;width:34px;height:34px;border-radius:50%;border:0;background:none;color:var(--primary-text-color)}
  .ic:hover,.today:hover{background:var(--secondary-background-color,rgba(127,127,127,.12))}
  .today{border:1px solid var(--divider-color,rgba(127,127,127,.3));background:none;border-radius:999px;padding:5px 12px;font-size:.88em;margin-left:4px}
  .ttl{display:flex;align-items:baseline;gap:8px;min-width:0;justify-content:center}
  .ttl b{font-size:1.02em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;text-transform:capitalize}
  .ttl small{color:var(--secondary-text-color);white-space:nowrap}
  .spin{width:12px;height:12px;border:2px solid var(--divider-color,rgba(127,127,127,.3));border-top-color:var(--primary-color);border-radius:50%;animation:sp .8s linear infinite;align-self:center}
  @keyframes sp{to{transform:rotate(360deg)}}
  .seg{display:flex;background:var(--secondary-background-color,rgba(127,127,127,.12));border-radius:9px;padding:2px}
  .seg button{border:0;background:none;border-radius:7px;padding:5px 12px;font-size:.88em;color:var(--secondary-text-color)}
  .seg button.on{background:var(--card-background-color,#fff);color:var(--primary-text-color);font-weight:600;box-shadow:0 1px 3px rgba(0,0,0,.15)}
  .msg,.note,.err{color:var(--secondary-text-color);font-size:.9em;padding:6px 2px;line-height:1.4}
  .err{color:var(--error-color,#db4437)}
  /* month */
  .wds,.cells{display:grid;grid-template-columns:repeat(7,minmax(0,1fr))}
  .wd{font-size:.75em;color:var(--secondary-text-color);text-align:center;padding:2px 0 6px;text-transform:capitalize}
  .cells{border-top:1px solid var(--divider-color,rgba(127,127,127,.25));border-left:1px solid var(--divider-color,rgba(127,127,127,.25))}
  .cell{min-height:96px;border-right:1px solid var(--divider-color,rgba(127,127,127,.25));border-bottom:1px solid var(--divider-color,rgba(127,127,127,.25));padding:3px;display:flex;flex-direction:column;gap:2px;cursor:pointer;min-width:0}
  .cell:hover{background:var(--secondary-background-color,rgba(127,127,127,.06))}
  .cell.oth{background:rgba(127,127,127,.05)} .cell.oth .dn{color:var(--disabled-text-color,#999)}
  .dn{font-size:.8em;font-weight:600;align-self:flex-end;width:22px;height:22px;display:flex;align-items:center;justify-content:center;border-radius:50%;flex:none}
  .cell.now .dn,.dh.now b{background:var(--primary-color);color:var(--text-primary-color,#fff)}
  .chip{display:flex;align-items:center;gap:4px;border:0;text-align:left;width:100%;border-radius:5px;padding:2px 5px;font-size:.74em;line-height:1.3;
    background:color-mix(in srgb,var(--primary-color) 14%,transparent);color:var(--primary-text-color);min-width:0}
  .chip.ad{background:var(--primary-color);color:var(--text-primary-color,#fff)}
  .chip:hover{filter:brightness(.95)}
  .chip .tm{color:var(--secondary-text-color);flex:none;font-variant-numeric:tabular-nums} .chip.ad .tm{color:inherit}
  .chip .sm{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .more{border:0;background:none;font-size:.72em;color:var(--secondary-text-color);text-align:left;padding:0 5px}
  .more:hover{color:var(--primary-color)}
  .car{flex:none;color:var(--success-color,#2e7d32)}
  .dots{display:flex;gap:3px;justify-content:center;margin-top:2px;min-height:6px}
  .dots i{width:5px;height:5px;border-radius:50%;background:var(--primary-color)} .dots i.tr{background:var(--success-color,#2e7d32)}
  .cell.sel{background:color-mix(in srgb,var(--primary-color) 10%,transparent)}
  :host([narrow]) .cell{min-height:46px;padding:2px}
  :host([narrow]) .dn{align-self:center}
  :host([narrow]) ha-card{padding:12px 10px 10px}
  .daylist,.wlist{margin-top:12px}
  .dlh{display:flex;align-items:center;justify-content:space-between;padding:4px 2px;text-transform:capitalize}
  .plus{font-size:1.3em;color:var(--primary-color)}
  .row{display:flex;gap:10px;width:100%;border:0;background:none;text-align:left;padding:7px 4px;border-radius:8px;align-items:stretch}
  .row:hover{background:var(--secondary-background-color,rgba(127,127,127,.08))}
  .bar1{width:4px;border-radius:2px;background:var(--primary-color);flex:none} .bar1.tr{background:var(--success-color,#2e7d32)}
  .rw{display:flex;flex-direction:column;gap:1px;min-width:0}
  .rt{font-size:.8em;color:var(--secondary-text-color);font-variant-numeric:tabular-nums}
  .rs{font-weight:500;display:flex;align-items:center;gap:5px} .rl{font-size:.8em;color:var(--secondary-text-color);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .empty{color:var(--secondary-text-color);font-size:.85em;padding:4px 18px 8px}
  .wl{border-top:1px solid var(--divider-color,rgba(127,127,127,.2));padding:4px 0}
  .wl.now .wdl b{color:var(--primary-color)}
  /* week */
  .wh,.wa,.grid{display:grid;grid-template-columns:44px repeat(7,minmax(0,1fr))}
  .dh{display:flex;flex-direction:column;align-items:center;gap:2px;padding:2px 0 6px;cursor:pointer;font-size:.78em;color:var(--secondary-text-color);text-transform:capitalize}
  .dh b{font-size:1.35em;color:var(--primary-text-color);width:30px;height:30px;display:flex;align-items:center;justify-content:center;border-radius:50%}
  .wa{border-top:1px solid var(--divider-color,rgba(127,127,127,.25))}
  .wa .gut small{font-size:.62em;color:var(--secondary-text-color);display:block;padding:6px 5px 0 0;text-align:right;white-space:nowrap}
  .adc{display:flex;flex-direction:column;gap:2px;padding:3px 2px;border-left:1px solid var(--divider-color,rgba(127,127,127,.25));cursor:pointer;min-width:0}
  .hours{max-height:min(560px,62vh);overflow-y:auto;border-top:1px solid var(--divider-color,rgba(127,127,127,.25));overscroll-behavior:contain}
  .grid{position:relative}
  .gut{position:relative}
  .hl{position:absolute;left:0;right:0;pointer-events:none}
  .hl span{position:absolute;top:-7px;right:6px;font-size:.68em;color:var(--secondary-text-color);font-variant-numeric:tabular-nums}
  .col{position:relative;border-left:1px solid var(--divider-color,rgba(127,127,127,.25));cursor:copy;
    background-image:repeating-linear-gradient(to bottom,var(--divider-color,rgba(127,127,127,.2)) 0 1px,transparent 1px ${HOUR_H / 2}px,rgba(127,127,127,.07) ${HOUR_H / 2}px ${HOUR_H / 2 + 1}px,transparent ${HOUR_H / 2 + 1}px ${HOUR_H}px)}
  .col.now{background-color:color-mix(in srgb,var(--primary-color) 4%,transparent)}
  .blk{position:absolute;border:0;border-left:3px solid var(--primary-color);border-radius:6px;padding:3px 5px;text-align:left;overflow:hidden;display:flex;flex-direction:column;gap:1px;
    background:color-mix(in srgb,var(--primary-color) 18%,var(--card-background-color,#fff));color:var(--primary-text-color);font-size:.74em;line-height:1.25;cursor:pointer;z-index:1}
  .blk:hover{z-index:2;box-shadow:0 2px 8px rgba(0,0,0,.18)}
  .blk.tr{border-left-color:var(--success-color,#2e7d32);background:color-mix(in srgb,var(--success-color,#2e7d32) 16%,var(--card-background-color,#fff))}
  .blk.short{flex-direction:row;gap:5px;align-items:center}
  .bs{font-weight:600;display:flex;align-items:center;gap:4px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
  .bt{color:var(--secondary-text-color);font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .bt.km,.rl.km{display:flex;align-items:center;gap:4px;color:var(--success-color,#2e7d32);font-weight:500}
  .bt.km svg,.rl.km svg{flex:none}
  .blk.ghost{opacity:.8;z-index:4;pointer-events:none;outline:2px dashed var(--primary-color);outline-offset:-1px}
  .blk.moving{opacity:.35} .blk.picked{box-shadow:0 0 0 2px var(--primary-color),0 4px 14px rgba(0,0,0,.25);z-index:3}
  .blk{touch-action:pan-y;user-select:none;-webkit-user-select:none;-webkit-touch-callout:none}
  .clip{display:flex;align-items:center;gap:10px;margin:0 0 8px;padding:8px 10px;border-radius:10px;font-size:.88em;line-height:1.35;
    background:color-mix(in srgb,var(--primary-color) 12%,transparent);color:var(--primary-text-color)}
  .clip span{flex:1;min-width:0}
  .clip button{flex:none;border:0;border-radius:999px;padding:5px 12px;background:var(--primary-color);color:var(--text-primary-color,#fff);font-size:.95em}
  .nowl{position:absolute;left:-1px;right:0;height:2px;background:var(--error-color,#e53935);z-index:3;pointer-events:none}
  .nowl::before{content:'';position:absolute;left:-4px;top:-4px;width:10px;height:10px;border-radius:50%;background:var(--error-color,#e53935)}
  @media (max-width:600px){.add .lbl{display:none}.add{padding:7px 11px}.bar{grid-template-columns:auto 1fr;}.seg{grid-column:1/-1;justify-self:stretch}.seg button{flex:1}.ttl{justify-content:flex-end}}
  @media (prefers-reduced-motion:reduce){.spin{animation:none}}
`;

// dark or light as the card looks (the HomeEMS panel has its own dark theme): from its background colour
function darkBehind(el) {
  const c = getComputedStyle(el).getPropertyValue('--card-background-color').trim() || getComputedStyle(el).getPropertyValue('--ha-card-background').trim();
  const m = c.match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i), r = c.match(/rgba?\(([^)]+)\)/i);
  let rgb = null;
  if (m) { const h = m[1].length === 3 ? m[1].split('').map(x => x + x).join('') : m[1]; rgb = [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16)); }
  else if (r) rgb = r[1].split(',').slice(0, 3).map(Number);
  if (!rgb) return !!(el._hass && el._hass.themes && el._hass.themes.darkMode);
  return (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255 < 0.5;
}

/* ---- the dialog: view, add, change or delete an event ---- */
function eventDialog(card, ev, isNew, copy) {
  const t = (k, v) => card.t(k, v);
  const canEdit = isNew ? card.can('create') : card.can('update');
  const canDel = !isNew && card.can('delete') && ev.uid;
  const canCopy = !isNew && card.can('create');
  const dark = darkBehind(card);
  document.querySelectorAll('homeems-calendar-dialog').forEach(x => x.remove());
  const host = document.createElement('homeems-calendar-dialog'), root = host.attachShadow({ mode: 'open' });
  const rule = parseRule(ev.rrule);
  if (rule.preset === 'weekly' && !rule.byday.length) rule.byday = [DAYS[(ev.s.getUTCDay() + 6) % 7]];
  if (rule.preset === 'none') { rule.byday = [DAYS[(ev.s.getUTCDay() + 6) % 7]]; rule.until = ymd(addDays(ev.s, 90)); }
  const endShown = ev.allDay ? addDays(ev.e, -1) : ev.e; // an all-day event ends the day before (in the API: not included)
  const ink = dark ? '#f5f5f7' : '#1d1d1f', sub = dark ? 'rgba(235,235,245,.62)' : 'rgba(60,60,67,.62)';
  const bg = dark ? '#1c1c1e' : '#fff', fill = dark ? 'rgba(118,118,128,.24)' : 'rgba(118,118,128,.12)', line = dark ? 'rgba(84,84,88,.6)' : 'rgba(60,60,67,.18)';
  const blue = getComputedStyle(card).getPropertyValue('--primary-color').trim() || (dark ? '#0a84ff' : '#007aff');
  const red = dark ? '#ff453a' : '#ff3b30';
  const opt = (v, l, cur) => `<option value="${v}"${v === cur ? ' selected' : ''}>${esc(l)}</option>`;
  const dayNames = DAYS.map((_, i) => card._fmt(clockDate(2024, 0, 1 + i), { weekday: 'short' }));
  const view = !canEdit;
  const when = ev.allDay
    ? (sameDay(ev.s, endShown) ? card._fmt(ev.s, { weekday: 'long', day: 'numeric', month: 'long' }) : `${card._fmt(ev.s, { day: 'numeric', month: 'long' })} – ${card._fmt(endShown, { day: 'numeric', month: 'long' })}`) + ` · ${t('all_day')}`
    : `${card._fmt(ev.s, { weekday: 'long', day: 'numeric', month: 'long' })} · ${card._time(ev.s)} – ${sameDay(ev.s, ev.e) ? '' : card._fmt(ev.e, { day: 'numeric', month: 'short' }) + ' '}${card._time(ev.e)}`;
  root.innerHTML = `<style>
    .back{position:fixed;inset:0;z-index:10000;background:rgba(0,0,0,.42);display:flex;align-items:center;justify-content:center;
      font-family:var(--paper-font-body1_-_font-family,-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif);animation:fd .18s ease-out}
    .sheet{background:${bg};color:${ink};width:min(440px,calc(100vw - 24px));max-height:calc(100dvh - 32px);overflow:auto;border-radius:16px;padding:18px 18px 14px;
      box-shadow:0 20px 60px rgba(0,0,0,.35);animation:up .22s cubic-bezier(.2,.9,.3,1);box-sizing:border-box}
    @media (max-width:520px){.back{align-items:flex-end}.sheet{width:100vw;border-radius:16px 16px 0 0;max-height:92dvh;padding-bottom:calc(14px + env(safe-area-inset-bottom))}}
    h2{margin:0 0 12px;font-size:17px;font-weight:600;display:flex;align-items:center;gap:8px}
    h2 .x{margin-left:auto;border:0;background:${fill};color:${sub};width:28px;height:28px;border-radius:50%;font-size:16px;line-height:1;cursor:pointer}
    label{display:block;font-size:12px;color:${sub};margin:10px 0 4px}
    input,select,textarea{box-sizing:border-box;width:100%;font:inherit;font-size:15px;color:${ink};background:${fill};border:1px solid transparent;border-radius:10px;padding:9px 11px;outline:none;color-scheme:${dark ? 'dark' : 'light'}}
    input:focus,select:focus,textarea:focus{border-color:${blue}}
    textarea{min-height:64px;resize:vertical}
    .title{font-size:18px;font-weight:600}
    .two{display:grid;grid-template-columns:1.25fr 1fr;gap:8px}
    .two.ad{grid-template-columns:1fr}
    .sw{display:flex;align-items:center;justify-content:space-between;margin-top:12px;font-size:15px}
    .tg{appearance:none;-webkit-appearance:none;width:46px;height:28px;border-radius:14px;background:${fill};position:relative;cursor:pointer;padding:0;border:0;flex:none}
    .tg::after{content:'';position:absolute;top:2px;left:2px;width:24px;height:24px;border-radius:50%;background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.3);transition:left .18s}
    .tg:checked{background:#34c759} .tg:checked::after{left:20px}
    .rep{background:${fill};border-radius:12px;padding:4px 10px 10px;margin-top:8px}
    .rep label{margin-top:8px}
    .inl{display:flex;align-items:center;gap:8px}
    .inl input[type=number]{width:72px;flex:none} .inl select{flex:1}
    .days{display:flex;gap:4px;flex-wrap:wrap}
    .days button{flex:1;min-width:36px;border:0;border-radius:8px;padding:7px 0;background:${bg};color:${ink};font:inherit;font-size:12px;cursor:pointer;text-transform:capitalize}
    .days button.on{background:${blue};color:#fff}
    .hint{font-size:12px;color:${sub};margin:4px 2px 0;line-height:1.35}
    .err{color:${red};font-size:13px;margin-top:10px;min-height:0}
    .btns{display:flex;gap:8px;margin-top:16px}
    .btns button{flex:1;border:0;border-radius:12px;padding:12px;font:inherit;font-size:15px;font-weight:600;cursor:pointer}
    .cancel{background:${fill};color:${blue}} .save{background:${blue};color:#fff} .save:disabled{opacity:.6;cursor:default}
    .del{background:none;color:${red};flex:0 0 auto!important;padding:12px 6px!important}
    .cpy{background:none;color:${blue};flex:0 0 auto!important;padding:12px 6px!important}
    .cphint{font-size:13px;color:${sub};margin:-4px 0 10px;line-height:1.35}
    .scope{display:flex;flex-direction:column;gap:8px;margin-top:14px}
    .scope p{margin:0 0 2px;font-size:14px;color:${sub}}
    .scope button{border:0;border-radius:12px;padding:12px;font:inherit;font-size:15px;font-weight:600;background:${fill};color:${ink};cursor:pointer}
    .scope .go{background:${blue};color:#fff} .scope .go.red{background:${red}}
    .vw p{margin:4px 0;font-size:15px;line-height:1.4} .vw .k{font-size:12px;color:${sub};margin-top:10px}
    .trip{display:flex;gap:6px;align-items:center;font-size:13px;color:#2e9e4f;margin:-4px 0 8px}
    button:focus-visible,select:focus-visible,input:focus-visible{outline:2px solid ${blue};outline-offset:2px}
    [hidden]{display:none!important}
    @keyframes fd{from{opacity:0}} @keyframes up{from{transform:translateY(14px) scale(.985);opacity:0}}
    @media (prefers-reduced-motion:reduce){.back,.sheet{animation:none}.tg::after{transition:none}}
  </style>
  <div class="back"><div class="sheet" role="dialog" aria-modal="true" aria-labelledby="h">
    <h2 id="h">${esc(t(view ? 't_view' : copy ? 't_copy' : isNew ? 't_new' : 't_edit'))}<button class="x" aria-label="${esc(t('close'))}">✕</button></h2>
    ${copy ? `<div class="cphint">${esc(t('copy_hint'))}</div>` : ''}
    ${!isNew && card._isTrip(ev) ? `<div class="trip">${CAR}<span>${esc(t('trip'))}</span></div>` : ''}
    ${view ? `<div class="vw"><p><b>${esc(ev.summary)}</b></p><p>${esc(when)}</p>
      ${ev.rrule ? `<div class="k">${esc(t('repeats'))}</div><p>${esc(ruleText(card, rule))}</p>` : ''}
      ${ev.location ? `<div class="k">${esc(t('where'))}</div><p>${esc(ev.location)}</p>` : ''}
      ${ev.description ? `<div class="k">${esc(t('what'))}</div><p>${esc(ev.description)}</p>` : ''}</div>
      <div class="err" id="err"></div>
      <div class="btns" id="btns">${canDel ? `<button class="del" id="del">${esc(t('delete'))}</button>` : ''}${canCopy ? `<button class="cpy" id="cpy" title="${esc(t('copy_t'))}">${esc(t('copy'))}</button>` : ''}<button class="cancel" id="cancel">${esc(t('close'))}</button></div>`
    : `<input class="title" id="sum" type="text" maxlength="250" placeholder="${esc(t('f_title_ph'))}" aria-label="${esc(t('f_title'))}" value="${esc(ev.summary)}">
    <div class="sw"><span>${esc(t('f_allday'))}</span><input class="tg" id="ad" type="checkbox" role="switch"${ev.allDay ? ' checked' : ''} aria-label="${esc(t('f_allday'))}"></div>
    <label>${esc(t('f_start'))}</label><div class="two${ev.allDay ? ' ad' : ''}" id="r-s"><input id="sd" type="date" value="${ymd(ev.s)}"><input id="st" type="time" step="300" value="${hm(ev.s)}"${ev.allDay ? ' hidden' : ''}></div>
    <label>${esc(t('f_end'))}</label><div class="two${ev.allDay ? ' ad' : ''}" id="r-e"><input id="ed" type="date" value="${ymd(endShown)}"><input id="et" type="time" step="300" value="${hm(ev.e)}"${ev.allDay ? ' hidden' : ''}></div>
    <label for="rp">${esc(t('f_repeat'))}</label>
    <select id="rp">${opt('none', t('r_none'), rule.preset)}${opt('daily', t('r_daily'), rule.preset)}${opt('weekdays', t('r_weekdays'), rule.preset)}${opt('weekly', t('r_weekly'), rule.preset)}${opt('monthly', t('r_monthly'), rule.preset)}${opt('yearly', t('r_yearly'), rule.preset)}${opt('custom', t('r_custom'), rule.preset)}${rule.preset === 'raw' ? opt('raw', t('r_raw', { r: rule.raw }), 'raw') : ''}</select>
    <div class="rep" id="rep" hidden>
      <div id="cu" hidden><label>${esc(t('r_every'))}</label><div class="inl"><input id="iv" type="number" min="1" max="99" value="${rule.interval}">
        <select id="fq">${opt('DAILY', t('u_day'), rule.freq)}${opt('WEEKLY', t('u_week'), rule.freq)}${opt('MONTHLY', t('u_month'), rule.freq)}${opt('YEARLY', t('u_year'), rule.freq)}</select></div>
        <div id="wd" hidden><label>${esc(t('r_on'))}</label><div class="days">${DAYS.map((d, i) => `<button type="button" data-d="${d}" class="${rule.byday.includes(d) ? 'on' : ''}" aria-pressed="${rule.byday.includes(d)}">${esc(dayNames[i])}</button>`).join('')}</div></div></div>
      <label for="en">${esc(t('r_end'))}</label>
      <div class="inl"><select id="en">${opt('never', t('e_never'), rule.end)}${opt('until', t('e_until'), rule.end)}${opt('count', t('e_count'), rule.end)}</select>
        <input id="un" type="date" value="${esc(rule.until)}" hidden><input id="cn" type="number" min="1" max="999" value="${rule.count}" hidden><span id="cnl" hidden>${esc(t('e_times'))}</span></div>
    </div>
    <label for="loc">${esc(t('f_loc'))}</label><input id="loc" type="text" maxlength="250" placeholder="${esc(t('f_loc_ph'))}" value="${esc(ev.location)}">
    <div class="hint">${esc(t('f_loc_hint'))}</div>
    <label for="desc">${esc(t('f_desc'))}</label><textarea id="desc" maxlength="2000">${esc(ev.description)}</textarea>
    <div class="err" id="err" role="alert"></div>
    <div class="btns" id="btns">${canDel ? `<button class="del" id="del">${esc(t('delete'))}</button>` : ''}${canCopy ? `<button class="cpy" id="cpy" title="${esc(t('copy_t'))}">${esc(t('copy'))}</button>` : ''}<button class="cancel" id="cancel">${esc(t('cancel'))}</button><button class="save" id="save">${esc(t('save'))}</button></div>`}
    <div class="scope" id="scope" hidden></div>
  </div></div>`;
  document.body.appendChild(host);
  const $ = id => root.getElementById(id);
  const close = () => { host.remove(); document.removeEventListener('keydown', key, true); };
  const key = e => { if (e.key === 'Escape') { e.stopPropagation(); close(); } };
  document.addEventListener('keydown', key, true);
  root.querySelector('.back').addEventListener('mousedown', e => { if (e.target === e.currentTarget) close(); });
  root.querySelector('.x').addEventListener('click', close);
  $('cancel').addEventListener('click', close);
  // copied: the same as the event shown (unsaved changes in the form included), as a new one
  if (canCopy) $('cpy').addEventListener('click', () => {
    let src = ev;
    if (!view) {
      const allDay = $('ad').checked;
      const s = allDay ? parseYmd($('sd').value) : new Date(`${$('sd').value}T${$('st').value || '00:00'}Z`);
      const e = allDay ? addDays(parseYmd($('ed').value), 1) : new Date(`${$('ed').value}T${$('et').value || '00:00'}Z`);
      src = { summary: $('sum').value.trim() || ev.summary, location: $('loc').value.trim(), description: $('desc').value,
        allDay, s: isNaN(s) ? ev.s : s, e: isNaN(e) || e < s ? ev.e : e };
    }
    close();
    card._copy(src);
  });
  const fail = err => { const m = (err && (err.message || err.code)) || String(err); $('err').textContent = t('err_save', { e: m }); busy(false); };
  const busy = on => { const s = $('save'); if (s) { s.disabled = on; s.textContent = t(on ? 'saving' : 'save'); }
    root.querySelectorAll('#scope button').forEach(b => { b.disabled = on; }); }; // not twice
  const call = msg => card._hass.callWS(Object.assign({ entity_id: card.entity }, msg));
  const done = async () => { close(); await card._changed(); };
  // a repeating event (one of its occurrences): this one only, or this and the ones after it
  const askScope = (title, danger, run) => {
    const sc = $('scope');
    $('btns').hidden = true;
    sc.hidden = false;
    sc.innerHTML = `<p>${esc(title)}</p><button class="go${danger ? ' red' : ''}" data-r="">${esc(t('scope_one'))}</button>
      <button class="go${danger ? ' red' : ''}" data-r="THISANDFUTURE">${esc(t('scope_future'))}</button><button data-r="x">${esc(t('cancel'))}</button>`;
    sc.querySelectorAll('button').forEach(b => b.addEventListener('click', () => {
      if (b.dataset.r === 'x') { sc.hidden = true; $('btns').hidden = false; return; }
      run(b.dataset.r);
    }));
    sc.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    sc.querySelector('button').focus({ preventScroll: true });
  };
  if (canDel) $('del').addEventListener('click', () => {
    const run = range => busy(true) || call(Object.assign({ type: 'calendar/event/delete', uid: ev.uid },
      ev.rid ? { recurrence_id: ev.rid, recurrence_range: range } : {})).then(done, fail);
    if (ev.rid || ev.rrule) askScope(t('scope_del'), true, run);
    else {
      const sc = $('scope');
      $('btns').hidden = true; sc.hidden = false;
      sc.innerHTML = `<p>${esc(t('del_q'))}</p><button class="go red" data-r="y">${esc(t('delete'))}</button><button data-r="x">${esc(t('cancel'))}</button>`;
      sc.querySelector('[data-r=y]').addEventListener('click', () => run(''));
      sc.querySelector('[data-r=x]').addEventListener('click', () => { sc.hidden = true; $('btns').hidden = false; });
      sc.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }
  });
  if (view) return;
  const ad = $('ad'), sd = $('sd'), st = $('st'), ed = $('ed'), et = $('et');
  const read = () => {
    const allDay = ad.checked;
    const s = allDay ? parseYmd(sd.value) : new Date(`${sd.value}T${st.value || '00:00'}Z`);
    const e = allDay ? parseYmd(ed.value) : new Date(`${ed.value}T${et.value || '00:00'}Z`);
    return { allDay, s, e };
  };
  let dur = ev.allDay ? daysBetween(ev.s, ev.e) * DAY_MS : ev.e - ev.s;
  const keep = () => { // the start moved: the end moves along (the same length)
    const r = read();
    if (isNaN(r.s)) return;
    const e = r.allDay ? addDays(r.s, Math.max(0, Math.round(dur / DAY_MS) - 1)) : new Date(r.s.getTime() + dur);
    ed.value = ymd(e); if (!r.allDay) et.value = hm(e);
  };
  const remember = () => { const r = read(); if (!isNaN(r.s) && !isNaN(r.e)) dur = r.allDay ? (daysBetween(r.s, r.e) + 1) * DAY_MS : r.e - r.s; };
  sd.addEventListener('change', keep); st.addEventListener('change', keep);
  ed.addEventListener('change', remember); et.addEventListener('change', remember);
  ad.addEventListener('change', () => {
    const on = ad.checked;
    st.hidden = et.hidden = on;
    $('r-s').classList.toggle('ad', on); $('r-e').classList.toggle('ad', on);
    if (!on && (et.value <= st.value && ed.value === sd.value)) { const s = read().s; et.value = hm(new Date(s.getTime() + 3600000)); }
    remember();
  });
  const rp = $('rp'), fq = $('fq'), en = $('en');
  let touched = false;
  const sync = () => {
    const p = rp.value;
    $('rep').hidden = p === 'none' || p === 'raw';
    $('cu').hidden = p !== 'custom';
    $('wd').hidden = !(p === 'custom' && fq.value === 'WEEKLY');
    $('un').hidden = en.value !== 'until';
    $('cn').hidden = $('cnl').hidden = en.value !== 'count';
  };
  [rp, fq, en].forEach(x => x.addEventListener('change', () => { touched = true; sync(); }));
  [$('iv'), $('un'), $('cn')].forEach(x => x.addEventListener('input', () => { touched = true; }));
  root.querySelectorAll('.days button').forEach(b => b.addEventListener('click', () => {
    b.classList.toggle('on'); b.setAttribute('aria-pressed', b.classList.contains('on')); touched = true;
  }));
  sync();
  setTimeout(() => { if (copy) $('sd').focus(); else if (isNew) $('sum').focus(); }, 30);
  root.querySelector('.sheet').addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.id === 'sum') { e.preventDefault(); $('save').click(); } });
  $('save').addEventListener('click', () => {
    $('err').textContent = '';
    const summary = $('sum').value.trim();
    if (!summary) { $('err').textContent = t('err_title'); $('sum').focus(); return; }
    const r = read();
    if (isNaN(r.s) || isNaN(r.e) || (r.allDay ? r.e < r.s : r.e <= r.s)) { $('err').textContent = t('err_end'); return; }
    const cur = { preset: rp.value, freq: fq.value, interval: Math.max(1, Number($('iv').value) || 1), raw: rule.raw,
      byday: [...root.querySelectorAll('.days button.on')].map(b => b.dataset.d), end: en.value, until: $('un').value, count: Number($('cn').value) || 1 };
    if (cur.preset === 'custom' && cur.freq === 'WEEKLY' && !cur.byday.length) cur.byday = [DAYS[(r.s.getUTCDay() + 6) % 7]];
    const rrule = savedRule(ev, r, cur, touched);
    const event = {
      summary, description: $('desc').value, location: $('loc').value.trim(),
      dtstart: r.allDay ? ymd(r.s) : isoLocal(r.s),
      dtend: r.allDay ? ymd(addDays(r.e, 1)) : isoLocal(r.e),
    };
    if (rrule) event.rrule = rrule;
    busy(true);
    if (isNew) { call({ type: 'calendar/event/create', event }).then(done, fail); return; }
    const run = range => {
      // one occurrence on its own carries no repetition; this one and the following keep (or change) it
      const one = ev.rid && !range ? Object.assign({}, event, { rrule: undefined }) : event;
      if (!one.rrule) delete one.rrule;
      return call(Object.assign({ type: 'calendar/event/update', uid: ev.uid, event: one },
        ev.rid ? { recurrence_id: ev.rid, recurrence_range: range } : {})).then(done, fail);
    };
    if (ev.rid) {
      // a changed repetition applies from this one on (as in Home Assistant's own calendar)
      if (touched && rrule !== (ev.rrule || '')) run('THISANDFUTURE');
      else { busy(false); askScope(t('scope_save'), false, x => { busy(true); run(x); }); }
    } else run('');
  });
}
function ruleText(card, r) {
  const t = k => card.t(k);
  if (r.preset === 'raw') return r.raw;
  const base = r.preset === 'custom' ? `${t('r_every')} ${r.interval} ${t({ DAILY: 'u_day', WEEKLY: 'u_week', MONTHLY: 'u_month', YEARLY: 'u_year' }[r.freq])}`
    + (r.freq === 'WEEKLY' && r.byday.length ? ' · ' + r.byday.map(d => card._fmt(clockDate(2024, 0, 1 + DAYS.indexOf(d)), { weekday: 'short' })).join(', ') : '')
    : t('r_' + r.preset);
  const end = r.end === 'until' && r.until ? ` · ${t('r_end').toLowerCase()} ${card._fmt(parseYmd(r.until), { day: 'numeric', month: 'long', year: 'numeric' })}`
    : r.end === 'count' ? ` · ${r.count} ${t('e_times')}` : '';
  return base + end;
}

if (!customElements.get('homeems-calendar-card')) {
  customElements.define('homeems-calendar-card', HomeEMSCalendarCard);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: 'homeems-calendar-card', name: 'HomeEMS calendar', description: 'A calendar to look at and edit, per week or month: the departures the chargers follow.', preview: false });
}
window.__homeemsCalendar = { parseRule, buildRule, savedRule, normalize, isoWeek, isoLocal, wall, instant, setZone, addDays };
})();
