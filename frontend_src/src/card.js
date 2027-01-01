/* ==========================================================================
 * CARD — <homeems-ev-report-card>
 * ========================================================================== */
const CARD_VERSION = 'dev'; // build.js fills in the version of the integration

const HistoryLoader = (() => {
  'use strict';
  const DB = 'homeems-ev-report-cache', STORE = 'chunks';
  let dbp = null;
  function db() {
    if (dbp) return dbp;
    dbp = new Promise(res => {
      try {
        const r = indexedDB.open(DB, 1);
        r.onupgradeneeded = () => r.result.createObjectStore(STORE);
        r.onsuccess = () => res(r.result);
        r.onerror = () => res(null);
      } catch (e) { res(null); }
    });
    return dbp;
  }
  async function cacheGet(key) {
    const d = await db(); if (!d) return null;
    return new Promise(res => { try { const q = d.transaction(STORE).objectStore(STORE).get(key); q.onsuccess = () => res(q.result || null); q.onerror = () => res(null); } catch (e) { res(null); } });
  }
  async function cachePut(key, val) {
    const d = await db(); if (!d) return;
    try { d.transaction(STORE, 'readwrite').objectStore(STORE).put(val, key); } catch (e) { /* quota: ignore */ }
  }
  async function clear() {
    const d = await db(); if (!d) return;
    try { d.transaction(STORE, 'readwrite').objectStore(STORE).clear(); } catch (e) { /* ignore */ }
  }

  /**
   * Fetch history for one entity between from..to in chunks.
   * withAttributes: needed for the price block timestamp.
   * Returns rows in compressed HA format {s, lu, a?}.
   */
  async function fetchEntity(hass, entity, from, to, opt, onChunk) {
    const chunkMs = (opt.chunkDays || 7) * 86400000;
    const chunks = [];
    const now = Date.now();
    const starts = [];
    for (let s = from; s < to; s += chunkMs) starts.push(s);
    // newest first: the recorder purges old states, and a chunk without any state (not even the one before its
    // start) means nothing older is kept either; the rest then comes from the long-term statistics
    for (let k = starts.length - 1; k >= 0; k--) {
      const s = starts[k], e = Math.min(to, s + chunkMs);
      const key = `${entity}|${opt.withAttributes ? 'a' : 'm'}|${s}|${e}`;
      let chunk = e < now - 2 * 3600000 ? await cacheGet(key) : null;
      if (!chunk) {
        const msg = {
          type: 'history/history_during_period',
          start_time: new Date(s).toISOString(), end_time: new Date(e).toISOString(),
          entity_ids: [entity], include_start_time_state: true,
          significant_changes_only: false,
          minimal_response: !opt.withAttributes, no_attributes: !opt.withAttributes,
        };
        const res = await hass.callWS(msg);
        chunk = (res && res[entity]) || [];
        if (opt.withAttributes) {
          // keep only what the engine needs to keep cache and archives small
          chunk = chunk.map(r => ({ s: r.s ?? r.state, lu: r.lu ?? (Date.parse(r.last_updated) / 1000),
            a: (r.a || r.attributes) ? { timestamp: (r.a || r.attributes).timestamp, unit_of_measurement: (r.a || r.attributes).unit_of_measurement } : undefined }));
        } else {
          chunk = chunk.map(r => ({ s: r.s ?? r.state, lu: r.lu ?? r.lc ?? (Date.parse(r.last_updated) / 1000) }));
        }
        if (e < now - 2 * 3600000) cachePut(key, chunk);
      }
      chunks.unshift(chunk);
      if (onChunk) onChunk(1);
      if (!chunk.length && opt.stopWhenEmpty) { if (onChunk) onChunk(k); break; }
    }
    return [].concat(...chunks);
  }
  /**
   * Hourly long-term statistics (kept for ever) for the part of the period the state history no longer has:
   * a meter's reading at the end of each period, or a sensor's mean. The 5-minute statistics first (kept as long
   * as the recorder keeps its history), the hourly ones before those. Rows carry h: the period's length in ms.
   */
  async function fetchStatsPeriod(hass, entity, from, to, type, period) {
    const key = `${entity}|st|${type}|${period}|${from}|${to}`;
    const old = to < Date.now() - 2 * 3600000;
    let rows = old ? await cacheGet(key) : null;
    if (rows) return rows;
    const res = await hass.callWS({ type: 'recorder/statistics_during_period', start_time: new Date(from).toISOString(),
      end_time: new Date(to).toISOString(), statistic_ids: [entity], period, types: [type] });
    const ms = x => typeof x === 'number' ? x : Date.parse(x), len = period === 'hour' ? 3600000 : 300000;
    rows = ((res && res[entity]) || []).filter(r => r[type] != null && isFinite(r[type]))
      .map(r => ({ s: r[type], lu: (type === 'state' ? ms(r.end) : ms(r.start)) / 1000, h: len }));
    if (old) cachePut(key, rows);
    return rows;
  }
  async function fetchStats(hass, entity, from, to, kind) {
    const type = kind === 'energy' ? 'state' : 'mean';
    const five = await fetchStatsPeriod(hass, entity, from, to, type, '5minute').catch(() => []);
    const first = five.length ? five[0].lu * 1000 - (type === 'state' ? 300000 : 0) : to;
    if (first <= from + 300000) return five;
    const hours = await fetchStatsPeriod(hass, entity, from, first, type, 'hour').catch(() => []);
    return hours.filter(r => r.lu * 1000 <= first).concat(five);
  }
  function chunkCount(from, to, days) { return Math.ceil((to - from) / ((days || 7) * 86400000)); }
  return { fetchEntity, fetchStats, chunkCount, clear };
})();

const PERIOD_KEYS = ['mode', 'year', 'month', 'fromDate', 'fromTime', 'toDate', 'toTime'];

class MidEvChargingReportCard extends HTMLElement {
  // The HomeEMS chargers: each one's setpoint sensor names its source meters (energy, power, connected).
  static chargers(hass) {
    const reg = (hass && hass.entities) || {}, st = (hass && hass.states) || {};
    return Object.keys(reg).filter(i => reg[i].platform === 'homeems' && reg[i].translation_key === 'ev_current_setpoint' && st[i]).sort()
      .map(i => { const a = st[i].attributes || {};
        return { id: i, name: a.friendly_name || i, energy: a.energy_entity || '', power: a.power_entity || '', status: a.connected_entity || '' }; });
  }
  // The sources of one report, explicitly: configured entities first, then the chosen charger's meters. With more
  // than one HomeEMS charger nothing is picked silently: the charger must be chosen (config `charger` or the card).
  static resolveSources(hass, config, uiCharger) {
    const ids = Object.keys((hass && hass.states) || {}), reg = (hass && hass.entities) || {};
    const find = re => ids.find(i => re.test(i)) || '';
    const own = key => Object.keys(reg).find(i => reg[i].platform === 'homeems' && reg[i].translation_key === key && hass.states[i]) || '';
    const conf = Object.assign({}, (config && config.entities) || {});
    const chargers = MidEvChargingReportCard.chargers(hass);
    const fixed = !!(config && config.charger);
    const wanted = (config && config.charger) || uiCharger || (chargers.length === 1 ? chargers[0].id : '');
    const charger = chargers.find(c => c.id === wanted) || null;
    const out = { entities: {}, chargers, charger, chargerFixed: fixed, error: null };
    let base = {};
    if (charger) base = charger;
    else if (!chargers.length) base = { energy: find(/^sensor\.goe_(wan_)?\w+_eto$/), power: find(/^sensor\.goe_(wan_)?\w+_nrg_11$/),
      status: find(/^sensor\.goe_(wan_)?\w+_car(_value)?$/) };   // no HomeEMS charger: well-known charger sensors (go-e)
    // an empty one counts as not set: cards added from the picker were saved with those
    for (const k of ['energy', 'power', 'status']) out.entities[k] = conf[k] || base[k] || '';
    out.entities.price = conf.price || own('import_price');
    if (!conf.energy) {
      if (wanted && !charger) out.error = `Charger ${wanted} (configured for this report) does not exist.`;
      else if (!charger && chargers.length > 1) out.error = `There are ${chargers.length} chargers: choose the charger for this report.`;
      else if (charger && !charger.energy) out.error = `Charger "${charger.name}" has no energy meter in HomeEMS: set an energy meter (entities.energy) for this report.`;
    }
    return out;
  }
  static getStubConfig(hass) {
    const src = MidEvChargingReportCard.resolveSources(hass, {}, '');
    return {
      type: 'custom:homeems-ev-report-card',
      title: 'EV Charging Reports',
      ...(src.charger && src.chargers.length > 1 ? { charger: src.charger.id } : {}),
      // a HomeEMS charger gives them itself, also when its meters change later
      entities: src.chargers.length ? {} : Object.fromEntries(Object.entries(src.entities).filter(([, v]) => v)),
      settings: { default_tariff: 'variable', fixed_price: 0.30, meter_certified: false },
    };
  }
  static getConfigElement() { return document.createElement('homeems-ev-report-card-editor'); }

  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._s = null;           // UI state
    this._data = null;        // normalised series for the loaded window
    this._report = null;
    this._open = new Set();   // expanded sessions
    this._loading = null;
    this._ack = false;
  }

  setConfig(config) {
    if (!config) throw new Error('Invalid configuration');
    this._config = JSON.parse(JSON.stringify(config));
    this._config.entities = this._config.entities || {};
    this._config.settings = this._config.settings || {};
    this._config.report = this._config.report || {};
    const slug = x => String(x).toLowerCase().replace(/[^a-z0-9]+/g, '_');
    this._keyOld = 'homeems_ev_report:' + slug(this._config.storage_key || this._config.title || 'default');
    // a card for its own charger keeps its own choices (the title is often the same)
    const own = !this._config.storage_key && (this._config.charger || this._config.entities.energy);
    this._key = this._keyOld + (own ? ':' + slug(own) : '');
    this._s = null; this._data = null; this._report = null;
    if (this._hass) this._init();
  }

  set hass(h) {
    const first = !this._hass;
    this._hass = h;
    if (first && this._config) this._init();
  }
  get hass() { return this._hass; }
  // the card speaks the language of Home Assistant; the exports the language chosen for them (default the same)
  _uiLang() { const h = this._hass; return I18n.lang((h && h.locale && h.locale.language) || (h && h.language) || (typeof navigator !== 'undefined' ? navigator.language : 'en')); }
  _L() { return ReportOut.inCurrency(I18n.make(this._uiLang()), (this._config && this._config.settings.currency) || (this._hass && this._hass.config && this._hass.config.currency)); }
  _reportLang() { const o = this._s && this._s.options && this._s.options.lang; return o ? I18n.lang(o) : this._uiLang(); }
  getCardSize() { return this._isOpen ? 14 : 1; }
  // folded by default (config open: true unfolds it); a click on the title opens or closes it, remembered
  get _isOpen() {
    if (this._openState === undefined) {
      let saved = null;
      try { saved = localStorage.getItem('homeems-evreport-open'); } catch (e) { /* private mode */ }
      this._openState = saved != null ? saved === '1' : !!(this._config && this._config.open);
    }
    return this._openState;
  }
  // Sections view: full section width by default (24/36/48 columns in a wider
  // section), resizable down to 3 columns; height follows the content. The layout adapts to the card width.
  getGridOptions() { return { columns: 'full', min_columns: 3, rows: 'auto' }; }
  getLayoutOptions() { return { grid_columns: 4, grid_min_columns: 1 }; }   // HA < 2024.11

  /* ------------------------------------------------------- config/state */
  _cfg() {
    const c = this._config, st = c.settings;
    const src = MidEvChargingReportCard.resolveSources(this._hass, c, this._s && this._s.charger);
    const ent = src.entities;
    // a report for one charging tag: that tag's own energy meter counts only its sessions
    const tag = this._s && this._s.tag, car = this._car();
    if (car) {
      // a report for one car: the meters of its tags together (each step knows its tag); the charger's own meter
      // (fine steps) gives when that energy came
      if (ent.energy && !car.meters.some(m => m.entity === ent.energy) && this._hass.states[ent.energy]) ent.meter = ent.energy;
      ent.energy = car.meters[0].entity;
      ent.tags = car.meters.map(m => ({ entity: m.entity, name: m.name }));
    } else if (tag && this._hass && this._hass.states[tag]) {
      // the tag's meter counts its energy, but often updates only now and then: the charger's own meter (fine
      // steps) gives when that energy came, so each quarter gets its own energy and price
      if (ent.energy && ent.energy !== tag && this._hass.states[ent.energy]) ent.meter = ent.energy;
      ent.energy = tag;
    }
    return {
      entities: ent, charger: src.charger, chargers: src.chargers, chargerFixed: src.chargerFixed, sourceError: src.error,
      tz: st.timezone || (this._hass && this._hass.config && this._hass.config.time_zone) || Intl.DateTimeFormat().resolvedOptions().timeZone,
      locale: st.locale || (this._hass && this._hass.locale && this._hass.locale.language) || navigator.language || 'en',
      currency: st.currency || (this._hass && this._hass.config && this._hass.config.currency) || 'EUR',
    };
  }
  // Charging tags (RFID cards) with their own cumulative energy meter: the go-e cards (sensor.goe_*_cards_N_energy),
  // or the list in the card configuration (tags: [entity] or [{entity, name}]).
  _tags() {
    const h = this._hass, st = (h && h.states) || {}, conf = this._config.tags;
    const idx = i => { const m = /_cards_(\d+)_energy$/.exec(i); return m ? Number(m[1]) : null; };
    const list = Array.isArray(conf) ? conf.map(t => (typeof t === 'string' ? { entity: t } : t))
      : Object.keys(st).filter(i => /^sensor\.goe_(wan_)?\w+_cards_\d+_energy$/.test(i)).sort((a, b) => idx(a) - idx(b)).map(i => ({ entity: i }));
    const names = (this._s && this._s.tagNames) || {};
    return list.filter(t => t && st[t.entity]).map(t => {
      const n = idx(t.entity);
      // the tag's value as the charger reports it (go-e: card N is tag N + 1), to find the tags of a car
      return { entity: t.entity, kwh: Number(st[t.entity].state), tag: t.tag != null ? String(t.tag) : n !== null ? String(n + 1) : null,
        name: names[t.entity] || t.name || (n !== null ? `Tag ${n + 1}` : (st[t.entity].attributes.friendly_name || t.entity)) };
    });
  }
  // The HomeEMS cars at this report's charger (or at any) whose tags have a meter here: a report per car.
  _cars() {
    const src = MidEvChargingReportCard.resolveSources(this._hass, this._config, this._s && this._s.charger);
    const tags = this._tags(), ch = src.charger ? src.charger.id : '';
    const norm = v => String(v ?? '').trim().toLowerCase();
    return (this._vehicles || []).filter(v => !v.charger || !ch || v.charger === ch).map(v => ({
      id: v.id, name: v.name,
      meters: tags.filter(t => t.tag !== null && (v.tags || []).some(x => norm(x) === norm(t.tag))),
    })).filter(v => v.meters.length);
  }
  _car(sel) {
    const id = sel ? sel.car : this._s && this._s.car;
    return (id && this._cars().find(c => c.id === id)) || null;
  }
  _tagLabel(sel) {
    if (sel ? sel.carName : this._car()) return sel ? sel.carName : this._car().name;
    if (sel && sel.tagName !== undefined) return sel.tagName; // of an archive
    const tag = sel ? sel.tag : this._s && this._s.tag;
    const t = tag && this._tags().find(x => x.entity === tag);
    return t ? t.name : (tag || '');
  }
  _defaults() {
    const st = this._config.settings, rp = this._config.report, now = Engine.localParts(Date.now(), this._cfg().tz);
    const inc = st.price_includes || {};
    return {
      mode: 'month', year: now.y, month: now.mo, tag: '', car: '', tagNames: {}, charger: '',
      fromDate: '', fromTime: '00:00', toDate: '', toTime: '00:00',
      tariff: {
        model: st.default_tariff || 'variable',
        fixed_price: Number(st.fixed_price ?? 0.30),
        fixed_plus_margin: Number(st.fixed_plus_margin ?? 0.05),
        variable_markup_percent: Number(st.variable_markup_percent ?? 0),
        variable_markup_fixed: Number(st.variable_markup_fixed ?? 0),
        negative_prices: st.negative_prices || 'pass',
      },
      pc: {
        price_type: st.price_type || 'consumer',
        vat_included: inc.vat ?? true, vat_percent: Number(st.vat_percent ?? 21),
        energy_tax_included: inc.energy_tax ?? true, energy_tax_eur_kwh: Number(st.energy_tax_eur_kwh ?? 0),
        supplier_markup_included: inc.supplier_markup ?? true, supplier_markup_eur_kwh: Number(st.supplier_markup_eur_kwh ?? 0),
      },
      engine: {
        session_pause_minutes: Number(st.session_pause_minutes ?? 10),
        power_threshold_w: Number(st.power_threshold_w ?? 100),
        min_session_kwh: Number(st.min_session_kwh ?? 0.05),
        max_power_kw: Number(st.max_power_kw ?? 25),
        charging_states: st.charging_states || Engine.DEFAULTS.charging_states,
        unplugged_states: st.unplugged_states || Engine.DEFAULTS.unplugged_states,
      },
      info: {
        employee: rp.employee || '', employer: rp.employer || '', location: rp.location || '',
        report_number: '', charger_id: st.charger_id || rp.charger_id || '', vehicle: rp.vehicle || '',
        meter_manufacturer: st.meter_manufacturer || '', meter_model: st.meter_model || '', meter_serial: st.meter_serial || '',
        meter_certified: !!st.meter_certified, logo: rp.logo || '', charger_logo: !!rp.charger_logo,
      },
      options: Object.assign({ graphs: false, quarters: false, times: false, price_calc: false, summary_only: false }, c_opts(this._config.options)),
      excluded: [],
    };
    function c_opts(o) {
      if (!o) return {};
      return { graphs: o.include_graphs, quarters: o.include_quarter_details, times: o.include_times,
        price_calc: o.include_price_calculations, summary_only: o.summary_only };
    }
  }
  // Kept for the user: what was chosen on the card, with the values the dashboard gave at that moment. Not the period
  // (the card opens on this month) nor the session detection (the card has no fields for it, only the dashboard).
  _toKeep() {
    const s = Object.assign({}, this._s), { tariff, pc, info, options } = this._defaults();
    for (const k of ['archive', 'engine', ...PERIOD_KEYS]) delete s[k];
    return Object.assign(s, { defaults: { tariff, pc, info, options } });
  }
  // What was kept, on the defaults ``d`` of now: a value changed in the dashboard since then counts again.
  _withKept(d, saved) {
    const s = JSON.parse(JSON.stringify(saved)), was = s.defaults || {};
    for (const k of ['defaults', 'archive', 'engine', ...PERIOD_KEYS]) delete s[k];
    for (const g of Object.keys(was)) for (const k of Object.keys(was[g]))
      if (s[g] && (was[g][k] ?? false) !== (d[g][k] ?? false)) delete s[g][k];
    return deepMerge(d, s);
  }
  async _init() {
    const d = this._defaults();
    let saved = null;
    try { const r = await this._hass.callWS({ type: 'frontend/get_user_data', key: this._key }); saved = r && r.value;
      if (!saved && this._key !== this._keyOld) { const o = await this._hass.callWS({ type: 'frontend/get_user_data', key: this._keyOld }); saved = o && o.value; }
    } catch (e) { /* older HA */ }
    if (!saved) { try { saved = JSON.parse(localStorage.getItem(this._key) || 'null'); } catch (e) { saved = null; } }
    this._s = saved ? this._withKept(d, saved) : d;
    // the cars with their tags (HomeEMS): for a report per car; none without HomeEMS
    try { const r = await this._hass.callWS({ type: 'homeems/vehicles' }); this._vehicles = (r && r.vehicles) || []; } catch (e) { this._vehicles = []; }
    // these are never persisted
    this._s.archive = null;
    try { this._logoLocal = localStorage.getItem(this._key + ':logo') || ''; } catch (e) { this._logoLocal = ''; }
    if (saved && !saved.defaults) this._persist(); // kept by an older version: from now on a change in the dashboard shows
    this._render();
    this._load();
  }
  _persist() {
    if (this._s.archive) return; // what an archive brought along is not this card's own setting
    const s = this._toKeep();
    clearTimeout(this._pt);
    this._pt = setTimeout(async () => {
      try { await this._hass.callWS({ type: 'frontend/set_user_data', key: this._key, value: s }); }
      catch (e) { try { localStorage.setItem(this._key, JSON.stringify(s)); } catch (e2) { /* ignore */ } }
    }, 600);
  }

  // The period in the local calendar: a whole custom day runs to midnight of the next local date (23 or 25 hours on
  // the clock changes), never +86 400 s. See Engine.zonedToUtc for wall times that occur twice or not at all.
  _period(sel) {
    const s = sel || this._s, tz = sel ? sel.tz : this._cfg().tz;
    if (s.mode === 'month') return Engine.monthRange(s.year, s.month, tz);
    return Engine.customRange(s.fromDate, s.fromTime, s.toDate, s.toTime, tz);
  }
  // The selection a report is made for, fixed when its load starts: period, tag, charger and sources. Everything an
  // export says about the report (label, file name, number) comes from this, never from the live controls.
  _selection() {
    const s = this._s, cfg = this._cfg();
    const sel = { mode: s.mode, year: s.year, month: s.month, fromDate: s.fromDate, fromTime: s.fromTime, toDate: s.toDate,
      toTime: s.toTime, tag: s.tag || '', car: this._car() ? s.car : '', carName: this._car() ? this._car().name : '', tz: cfg.tz, locale: cfg.locale, charger: cfg.charger ? cfg.charger.id : '',
      entities: Object.assign({}, cfg.entities), model: s.tariff.model };
    sel.period = this._period(sel);
    sel.key = JSON.stringify([sel.mode, sel.year, sel.month, sel.fromDate, sel.fromTime, sel.toDate, sel.toTime, sel.tag, sel.tz,
      sel.entities.energy, sel.entities.price, sel.entities.power, sel.entities.status, sel.entities.meter || '',
      sel.car, (sel.entities.tags || []).map(t => t.entity).join(',')]);
    return sel;
  }
  // dates and numbers of the exports: those of the report language when one is chosen
  _exportLocale() {
    const o = this._s.options.lang;
    return this._config.settings.locale || (o ? { nl: 'nl-NL', en: 'en-GB' }[I18n.lang(o)] : this._cfg().locale);
  }
  _periodLabel(sel, lang) {
    const s = sel || this._s, cfg = sel || this._cfg();
    if (s.mode === 'month') {
      const name = new Intl.DateTimeFormat((lang || this._uiLang()) === 'nl' ? 'nl-NL' : 'en-GB', { month: 'long', timeZone: 'UTC' }).format(new Date(Date.UTC(2000, s.month - 1, 1)));
      return `${name} ${s.year}`;
    }
    const p = sel ? sel.period : this._period(); if (!p) return '';
    const F = ReportOut.fmt({ tz: cfg.tz, locale: cfg.locale });
    return `${F.dt(p.from)} – ${F.dt(p.to - 60000)}`;
  }
  _fileStem(sel) {
    const tag = this._tagLabel(sel).replace(/[^A-Za-z0-9]+/g, '-').replace(/^-|-$/g, '');
    return this._fileStemPeriod(sel) + (tag ? `_${tag}` : '');
  }
  _fileStemPeriod(sel) {
    const s = sel || this._s, p = sel ? sel.period : this._period(), tz = sel ? sel.tz : this._cfg().tz;
    const stem = I18n.make(this._reportLang())('EV_Charging_Report');
    if (s.mode === 'month') return `${stem}_${s.year}-${String(s.month).padStart(2, '0')}`;
    const lp = Engine.localParts(p.from, tz), lq = Engine.localParts(p.to - 1, tz);
    const d = x => `${x.y}-${String(x.mo).padStart(2, '0')}-${String(x.d).padStart(2, '0')}`;
    return `${stem}_${d(lp)}_${d(lq)}`;
  }

  /* --------------------------------------------------------- data load */
  async _load(force) {
    // every load supersedes the one before, whatever way it ends; the report and its export belong to `sel`
    const seq = this._seq = (this._seq || 0) + 1;
    const live = () => this._seq === seq;
    if (this._s.archive) {
      // its data is all here: another period is another part of it
      const s = this._s, d = this._data;
      if (PERIOD_KEYS.some(k => s[k] !== d.sel[k])) {
        const now = Object.fromEntries(PERIOD_KEYS.map(k => [k, s[k]]));
        d.sel = Object.assign({}, d.sel, now, { period: this._period(Object.assign({ tz: d.sel.tz }, now)) });
      }
      this._error = d.sel.period ? null : this._L()('Select a valid period.');
      if (this._error) { this._report = null; this._bound = null; }
      this._compute(); return;
    }
    const sel = this._selection(), period = sel.period;
    if (!this._bound || this._bound.sel.key !== sel.key) { this._report = null; this._bound = null; }
    this._loading = null;
    if (!period) { this._error = this._L()('Select a valid period.'); this._data = null; this._render(); return; }
    const cfg = this._cfg(), ent = sel.entities, hass = this._hass;
    this._error = null;
    if (cfg.sourceError) { this._error = cfg.sourceError; this._data = null; this._report = null; this._bound = null; this._render(); return; }
    const need = Engine.requiredSeries(this._s.tariff.model);
    const check = this._checkEntities(ent, need);
    if (check.fatal) { this._error = check.fatal; this._data = null; this._report = null; this._bound = null; this._render(); return; }
    const margin = 36 * 3600000;                         // reconstruct sessions crossing the period edges
    const from = period.from - margin, to = Math.min(period.to + margin, Date.now() + 60000);
    if (to <= from) { this._data = { raw: {}, energy: [], price: [], window: { from, to }, units: check.units, sel, withPrice: need.price }; this._normalize(); this._compute(); return; }
    // a report per car: the meters of its tags (merged in _normalize) are its energy
    const tagKeys = (ent.tags || []).map((t, i) => 'tag:' + i);
    const entityOf = k => (k.startsWith('tag:') ? ent.tags[Number(k.slice(4))].entity : ent[k]);
    const plan = tagKeys.length ? tagKeys.map(k => [k, 7, false]) : [['energy', 7, false]];
    if (need.price) plan.push(['price', 14, true]);   // a fixed compensation needs no price history
    if (ent.status) plan.push(['status', 14, false]);
    if (ent.power) plan.push(['power', 2, false]);
    if (ent.meter) plan.push(['meter', 7, false]);
    const token = {}; this._loading = { token, done: 0, total: plan.reduce((a, p) => a + HistoryLoader.chunkCount(from, to, p[1]), 0) };
    if (force) await HistoryLoader.clear();
    if (!live()) return;
    this._render();
    try {
      const raw = {};
      let statsUntil = 0, hourlyUntil = 0;
      const newer = {};
      for (const [k, days, attrs] of plan) {
        const isEnergy = k === 'energy' || k.startsWith('tag:');
        raw[k] = await HistoryLoader.fetchEntity(hass, entityOf(k), from, to, { chunkDays: days, withAttributes: attrs, stopWhenEmpty: true }, n => {
          if (live() && this._loading && this._loading.token === token) { this._loading.done += n; this._progress(); }
        });
        if (!live()) return;     // superseded: a newer selection or load owns the card now
        // older than the recorder keeps: hourly statistics (no status there; sessions then come from the meter)
        const first = raw[k].reduce((m, r) => Math.min(m, r.lu * 1000), Infinity);
        if (k !== 'status' && k !== 'meter' && first > from + 3600000) {
          const end = Math.min(first, to);
          const st = await HistoryLoader.fetchStats(hass, entityOf(k), from, end, isEnergy ? 'energy' : k).catch(() => null);
          if (!live()) return;
          // nothing older kept at all, not even in the statistics: the meter did not exist yet (nothing is missing)
          if (st && !st.length) newer[k] = true;
          // only whole periods before the first state: the period the history starts in is no older data
          const older = (st || []).filter(r => (r.lu * 1000) + (isEnergy ? 0 : r.h) <= end);
          if (older.length) {
            raw[k] = older.concat(raw[k]); statsUntil = Math.max(statsUntil, end);
            const hr = older.filter(r => r.h === 3600000);
            if (hr.length) hourlyUntil = Math.max(hourlyUntil, hr[hr.length - 1].lu * 1000);
          }
        }
      }
      this._data = { raw, window: { from, to }, units: check.units, priceFactor: check.priceFactor, loaded: Date.now(), statsUntil, hourlyUntil, newer,
        sel, withPrice: need.price };
      this._normalize();
      this._loading = null;
      this._compute();
    } catch (e) {
      if (!live()) return;
      this._loading = null;
      this._error = this._L()('Could not load history: ') + (e && (e.message || e.code) || e);
      this._render();
    }
  }
  // validates (and clears unusable optional entities in) the given entity map; `need` (Engine.requiredSeries) says
  // which series the chosen tariff form needs. Units are checked before any money is computed.
  _checkEntities(ent, need) {
    const st = this._hass.states, cfg = this._cfg(), settings = this._config.settings || {};
    need = need || Engine.requiredSeries(this._s.tariff.model);
    const msgs = [], units = {}, L = this._L();
    if (!ent.energy) return { fatal: L('No energy meter for this report. Choose the charger, or set entities.energy in the card configuration.') };
    if (need.price && !ent.price) return { fatal: L('The Variable and Fixed+ tariffs need a price entity. Set entities.price in the card configuration, or use the Fixed tariff.') };
    for (const k of ['energy', 'price', 'power', 'status']) {
      if (!ent[k] || (k === 'price' && !need.price)) continue;
      if (!st[ent[k]]) { if (k === 'energy' || k === 'price') return { fatal: L('Entity {e} ({k}) does not exist.', { e: ent[k], k }) }; msgs.push(L('Entity {e} ({k}) does not exist and is ignored.', { e: ent[k], k })); ent[k] = ''; continue; }
      units[k] = st[ent[k]].attributes.unit_of_measurement || '';
    }
    if (Engine.energyFactor(units.energy) === null) return { fatal: L('Energy entity {e} has unit "{u}"; expected kWh, Wh or MWh.', { e: ent.energy, u: units.energy }) };
    if (ent.meter) {   // the charger's own meter, for when a tag's energy came: only a usable energy meter
      units.meter = st[ent.meter] ? st[ent.meter].attributes.unit_of_measurement || '' : null;
      if (units.meter === null || Engine.energyFactor(units.meter) === null) { ent.meter = ''; delete units.meter; }
    }
    if (ent.power && Engine.powerFactor(units.power) === null) { msgs.push(L('Power entity unit "{u}" not supported (W or kW); power is ignored.', { u: units.power })); ent.power = ''; }
    let priceFactor = null;
    if (need.price) {
      const unit = settings.price_unit || units.price;
      priceFactor = Engine.priceUnitFactor(unit, cfg.currency);
      if (priceFactor === null) return { fatal: L('Price entity {e} has unit "{u}"; expected {c}/kWh, ct/kWh or {c}/MWh. Set settings.price_unit if the sensor has no or another unit.', { e: ent.price, u: unit, c: cfg.currency }) };
      units.price = unit;
    }
    const sc = st[ent.energy].attributes.state_class;
    if (sc && !/total/.test(sc)) msgs.push(L('Energy entity has state_class "{s}"; a cumulative (total_increasing) meter is expected.', { s: sc }));
    this._entityMsgs = msgs;
    return { units, priceFactor };
  }
  _normalize() {
    const d = this._data, s = this._s, u = d.units || {}, cfg = this._cfg();
    if (!d.raw) return;   // an imported archive: its series are normalised already
    d.hash = null;
    const tagsEnt = (d.sel && d.sel.entities.tags) || [];
    if (tagsEnt.length) {
      // one car: its tags' meters as one, each step labelled with its tag; each tag's own readings for its sessions
      const meters = tagsEnt.map((t, i) => ({ tag: t.name, series: Engine.normalizeEnergy(d.raw['tag:' + i] || [], Engine.energyFactor(u.energy) ?? 1) }));
      d.energy = Engine.mergeMeters(meters);
      d.tagMeters = Object.fromEntries(meters.map(m => [m.tag, m.series]));
    } else {
      d.energy = Engine.normalizeEnergy((d.raw && d.raw.energy) || [], Engine.energyFactor(u.energy) ?? 1);
      d.tagMeters = null;
    }
    d.power = d.raw && d.raw.power ? Engine.normalizePower(d.raw.power, Engine.powerFactor(u.power) ?? 1) : null;
    d.meter = d.raw && d.raw.meter && d.raw.meter.length ? Engine.normalizeEnergy(d.raw.meter, Engine.energyFactor(u.meter) ?? 1) : null;
    d.status = d.raw && d.raw.status ? Engine.normalizeStatus(d.raw.status, s.engine.charging_states) : null;
    d.plug = d.raw && d.raw.status ? Engine.normalizePlug(d.raw.status, s.engine.unplugged_states) : null;
    // prices in <currency>/kWh: the unit of each recorded state where known (a sensor can change unit), else the
    // entity's unit; a configured settings.price_unit overrides both
    const override = !!(this._config.settings || {}).price_unit;
    const prices = Engine.normalizePrice((d.raw && d.raw.price) || [], { factor: d.priceFactor ?? 1, currency: cfg.currency, rowUnits: !override });
    const bad = prices.some(p => p.unit_error);
    d.price = prices.map(p => ({ t: p.t, v: p.v }));
    const known = d.price.filter(p => p.v !== null).map(p => Math.abs(p.v)).sort((a, b) => a - b);
    const median = known.length ? known[Math.floor(known.length / 2)] : null;
    const L = I18n.make(this._reportLang());
    d.priceNote = bad ? L('Some recorded prices have an unknown unit and are treated as missing.')
      : median !== null && median > 5 ? L('The prices are around {p} {c}/kWh after conversion: check the price unit (ct/kWh?).', { p: median.toFixed(2), c: cfg.currency }) : null;
    // a history that starts later than the period is no note: a meter starts at its first reading, and sessions
    // before it are not known anyway; only no energy history at all is worth saying
    d.historyNote = d.energy.some(p => p.v !== null) ? null : L('No energy history in this period.');
  }
  _compute() {
    if (!this._data) { this._render(); return; }
    const d = this._data, s = this._s;
    if (!d.sel) d.sel = this._selection();
    const period = d.sel.period; if (!period) { this._render(); return; }
    // a tariff form that needs prices, on data loaded without them: load again (the report waits for it)
    if (Engine.requiredSeries(s.tariff.model).price && d.withPrice === false && !s.archive) { this._report = null; this._bound = null; this._load(); return; }
    const pc = Object.assign({}, s.pc);
    if (pc.price_type === 'consumer') { pc.vat_included = pc.energy_tax_included = pc.supplier_markup_included = true; }
    this._report = Engine.buildReport({ energy: d.energy, power: d.power, status: d.status, plug: d.plug, price: d.price, meter: d.meter,
      tagMeters: d.tagMeters || null }, period, s.tariff, pc, s.engine, s.excluded);
    if (d.statsUntil > period.from) {
      const F = ReportOut.fmt(Object.assign(this._cfg(), { locale: this._exportLocale() })), L = I18n.make(this._reportLang());
      this._report.issues.unshift({ level: d.hourlyUntil > period.from ? 'warning' : 'info', code: 'hourly_statistics', t: period.from,
        msg: d.hourlyUntil > period.from
          ? L("Before {a} only Home Assistant's hourly statistics exist: session times there are rounded to the hour and the price is the hourly mean. Up to {b} the 5-minute statistics are used (times to 5 minutes).", { a: F.dt(d.hourlyUntil), b: F.dt(d.statsUntil) })
          : L('Before {a} the 5-minute statistics are used (the detailed history starts later): session times there are rounded to 5 minutes.', { a: F.dt(d.statsUntil) }) });
    }
    if (s.archive && (period.from < d.window.from + 36 * 3600000 - 60000 || period.to > d.window.to)) {
      this._report.issues.unshift({ level: 'warning', code: 'archive_window', msg: I18n.make(this._reportLang())('Selected period extends beyond the data contained in the imported archive.') });
    }
    if (d.priceNote) this._report.issues.unshift({ level: 'warning', code: 'price_unit', t: period.from, msg: d.priceNote });
    // once per load: a month of a busy power sensor is millions of characters
    d.hash = d.hash || Engine.sha256(JSON.stringify([d.energy, d.price, d.status, d.power, d.plug, d.meter, d.tagMeters].map(x => x || null)));
    this._hash = d.hash;
    // the export is bound to this: the report, its data and its selection, with the metadata taken now
    const sel = d.sel, locale = this._exportLocale();
    this._bound = Object.freeze({
      sel, report: this._report, data: d, hash: this._hash,
      periodLabel: this._periodLabel(Object.assign({}, sel, { locale }), this._reportLang()), lang: this._reportLang(), locale, fileStem: this._fileStem(sel), tagLabel: this._tagLabel(sel),
      reportNumber: this._reportNumber(false, sel), priceText: this._priceText(I18n.make(this._reportLang())),
      entities: s.archive ? s.archive.entities : sel.entities,
      settings: JSON.parse(JSON.stringify({ tariff: s.tariff, pc: s.pc, engine: s.engine, info: s.info, options: s.options, excluded: s.excluded })),
    });
    this._render();
  }
  // The bound report may be exported only while it still is the report of the current selection.
  _exportable() {
    const b = this._bound;
    if (!b || this._loading || b.report !== this._report) return null;
    if (!this._s.archive && b.sel.key !== this._selection().key) return null;
    return b;
  }

  /* -------------------------------------------------------- rendering */
  _progress() {
    const el = this.shadowRoot.querySelector('.progress > i');
    if (el && this._loading) el.style.width = (100 * this._loading.done / Math.max(1, this._loading.total)).toFixed(1) + '%';
    const t = this.shadowRoot.querySelector('.progress-label');
    if (t && this._loading) t.textContent = this._L()('Loading history… {a}/{b}', { a: this._loading.done, b: this._loading.total });
  }
  _render() {
    // not while someone types in a field: rebuilding the card would drop the focus and swallow the click that leaves
    // the field; it follows a moment after leaving it
    const ae = this.shadowRoot.activeElement;
    if (ae && ae.tagName === 'INPUT' && !['checkbox', 'radio', 'file', 'button'].includes(ae.type)) {
      if (!ae._wait) {
        ae._wait = true;
        ae.addEventListener('blur', () => setTimeout(() => { ae._wait = false; if (ae.isConnected) this._render(); }, 300), { once: true });
      }
      return;
    }
    const L = this._L();
    if (!this._s) { this.shadowRoot.innerHTML = `<ha-card><div class="pad">${L('Loading…')}</div></ha-card>`; return; }
    const cfg = this._cfg(), s = this._s, r = this._report, kwhU = ReportOut.unit(cfg.currency), F = ReportOut.fmt(cfg);
    const esc = x => String(x ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const T = r ? r.totals : null;
    const years = []; const ny = Engine.localParts(Date.now(), cfg.tz).y; for (let y = ny - 5; y <= ny; y++) years.push(y);
    const months = Array.from({ length: 12 }, (_, i) => new Intl.DateTimeFormat(this._uiLang() === 'nl' ? 'nl-NL' : 'en-GB', { month: 'long', timeZone: 'UTC' }).format(new Date(Date.UTC(2000, i, 1))));
    const tags = this._tags(), cars = this._cars(), car = this._car();
    const tm = s.tariff.model;
    // the data of an archive is of one charger and tag: shown, not chosen
    const from = s.archive ? s.archive.entities || {} : cfg.entities, subject = s.archive ? this._tagLabel(this._data.sel) : '';
    const errors = r ? r.issues.filter(i => i.level !== 'info').concat(r.sessions.filter(x => !x.excluded).flatMap(x => x.flags.filter(f => f.level !== 'info').map(f => Object.assign({ sid: x.id, date: F.date(x.start) }, f)))) : [];
    const hasError = r && r.quality === 'error' || !!(this._data && this._data.historyNote);
    const canExport = !!this._exportable() && r && T.sessions > 0 && (!hasError || this._ack);
    const covText = r ? ReportOut.coverageText(r, L) : '';
    const brand = this._chargerBrand((this._data && this._data.sel && this._data.sel.entities) || (this._cfg().entities));
    const chk = (k, label) => `<label class="chk"><input type="checkbox" data-opt="${k}" ${s.options[k] ? 'checked' : ''}><span>${label}</span></label>`;
    const num = (path, v, step, label, suffix) => `<label class="fld"><span>${label}</span><div class="inp"><input type="number" step="${step}" data-path="${path}" value="${esc(v)}">${suffix ? `<em>${suffix}</em>` : ''}</div></label>`;
    const txt = (path, v, label, ph) => `<label class="fld"><span>${label}</span><div class="inp"><input type="text" data-path="${path}" value="${esc(v)}" placeholder="${esc(ph || '')}"></div></label>`;
    const sessionsHtml = !r ? '' : r.sessions.map((x, i) => {
      const open = this._open.has(x.id);
      const sev = x.flags.some(f => f.level === 'error') ? 'err' : x.flags.some(f => f.level === 'warning') ? 'warn' : '';
      return `<div class="row ${x.excluded ? 'excl' : ''} ${open ? 'open' : ''}" data-sid="${x.id}">
        <label class="cb" title="${L('Include in report')}"><input type="checkbox" data-incl="${x.id}" ${x.excluded ? '' : 'checked'}></label>
        <button class="rowmain" data-toggle="${x.id}">
          <span class="c-date">${F.date(x.start)}<small>${F.time(x.start)}–${F.time(x.end)}${x.partial ? ' · ' + L('partial') : ''}${x.tags && x.tags.length ? ' · ' + esc(x.tags.join(', ')) : ''}</small></span>
          <span class="c-num">${F.kwh(x.kwh)}</span>
          <span class="c-num">${F.price(x.avg_price)}</span>
          <span class="c-num strong">${x.cost === null ? `<span class="bad">${L('missing price')}</span>` : F.eur(x.cost)}</span>
          <span class="c-flag">${sev ? `<i class="dot ${sev}" title="${esc(x.flags.map(f => F.note(L, f.msg)).join('\n'))}"></i>` : ''}<svg viewBox="0 0 24 24" class="chev"><path d="M7 10l5 5 5-5z"/></svg></span>
        </button>
        ${open ? this._detail(x, F, esc) : ''}
      </div>`;
    }).join('');

    const title = esc(this._config.title && this._config.title !== 'EV Charging Reports' ? this._config.title : L('EV Charging Reports'));
    const chev = open => `<span class="fchev${open ? ' up' : ''}" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M8.6 16.6 13.2 12 8.6 7.4 10 6l6 6-6 6z"/></svg></span>`;
    const ricon = '<span class="fic" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zm-1 7V3.5L18.5 9zM8 17h2v-5H8zm3 0h2V10h-2zm3 0h2v-3h-2z"/></svg></span>';
    if (!this._isOpen) {
      // folded: one line with the period shown and its totals; a click opens it
      const sum = T ? `${this._periodLabel(this._bound && this._bound.sel)} · ${F.kwh(T.kwh)}${T.cost !== null ? ' · ' + F.eur(T.cost) : ''}` : this._periodLabel();
      this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card class="folded"><div class="fold">
        <button class="ftitle" data-act="fold" aria-expanded="false">${ricon}<span class="ft">${title}</span>${chev(false)}</button>
        ${sum ? `<button class="fsum" data-act="fold">${esc(sum)}</button>` : ''}</div></ha-card>`;
      this._bind();
      return;
    }
    this.shadowRoot.innerHTML = `<style>${STYLE}</style>
<ha-card>
  <div class="head">
    <div>
      <button class="ftitle" data-act="fold" aria-expanded="true">${ricon}<span class="title">${title}</span>${chev(true)}</button>
      <div class="sub">${s.archive ? `<span class="chip arch">${L('Archive')} · ${esc(s.archive.name)}</span>` : `<span class="chip live">${L('Live')}</span>`}
        ${cfg.charger && !s.archive ? esc(cfg.charger.name) + ' · ' : ''}${esc(from.energy || '—')}${Engine.requiredSeries(s.tariff.model).price ? ' · ' + esc(from.price || '—') : ''}</div>
    </div>
    <div class="headbtns">
      <button class="icon" data-act="refresh" title="${L('Reload history')}"><svg viewBox="0 0 24 24"><path d="M17.65 6.35A7.96 7.96 0 0 0 12 4a8 8 0 1 0 7.73 10h-2.08A6 6 0 1 1 12 6c1.66 0 3.14.69 4.22 1.78L13 11h7V4z"/></svg></button>
      <button class="icon" data-act="export-archive" title="${L('Export data archive (JSON)')}"><svg viewBox="0 0 24 24"><path d="M5 20h14v-2H5zm7-18-5.5 5.5 1.41 1.41L11 5.83V16h2V5.83l3.09 3.08 1.41-1.41z"/></svg></button>
      <button class="icon" data-act="import-archive" title="${L('Import data archive (JSON)')}"><svg viewBox="0 0 24 24"><path d="M5 20h14v-2H5zm7-2 5.5-5.5-1.41-1.41L13 14.17V4h-2v10.17l-3.09-3.08L6.5 12.5z"/></svg></button>
      <input type="file" accept="application/json,.json" class="hidden" data-file="archive">
    </div>
  </div>
  ${this._loading ? `<div class="loading"><div class="progress"><i style="width:${(100 * this._loading.done / Math.max(1, this._loading.total)).toFixed(1)}%"></i></div><div class="progress-label">${L('Loading history… {a}/{b}', { a: this._loading.done, b: this._loading.total })}</div></div>` : ''}
  ${this._error ? `<div class="banner error">${esc(L.msg(this._error))}</div>` : ''}
  ${(this._entityMsgs || []).map(m => `<div class="banner warn">${esc(m)}</div>`).join('')}

  <div class="tiles">
    <div class="tile"><span>${L('Total Energy')}</span><b>${T ? F.kwh(T.kwh) : '—'}</b></div>
    <div class="tile"><span>${L('Total Costs')}</span><b>${T ? (T.cost === null ? F.eur(T.cost_partial) + '*' : F.eur(T.cost)) : '—'}</b>${T && T.cost === null && T.price_coverage != null ? `<small>${L('price known for {p}% of the kWh', { p: (T.price_coverage * 100).toFixed(1) })}</small>` : ''}</div>
    <div class="tile"><span>${L('Average Price')}</span><b>${T && T.avg_price !== null ? F.price(T.avg_price) + '<small>/kWh</small>' : '—'}</b></div>
    <div class="tile"><span>${L('Charging Sessions')}</span><b>${T ? T.sessions : '—'}</b></div>
  </div>

  ${covText ? `<div class="banner warn">${esc(covText)}</div>` : ''}
  <div class="panel">
    <div class="group">
      ${cfg.chargers.length > 1 && !cfg.chargerFixed && !s.archive ? `<label class="fld"><span>${L('Charger')}</span><div class="inp"><select data-path="charger"><option value="" ${cfg.charger ? '' : 'selected'}>${L('Choose a charger…')}</option>${cfg.chargers.map(c => `<option value="${esc(c.id)}" ${cfg.charger && cfg.charger.id === c.id ? 'selected' : ''}>${esc(c.name)}</option>`).join('')}</select></div></label>` : ''}
      <div class="gtitle">${L('Report period')}</div>
      <div class="seg" role="tablist">
        <button class="${s.mode === 'month' ? 'on' : ''}" data-set="mode" data-val="month">${L('Month')}</button>
        <button class="${s.mode === 'custom' ? 'on' : ''}" data-set="mode" data-val="custom">${L('Custom period')}</button>
      </div>
      ${s.mode === 'month' ? `
      <div class="grid2">
        <label class="fld"><span>${L('Month')}</span><div class="inp"><select data-path="month">${months.map((m, i) => `<option value="${i + 1}" ${s.month === i + 1 ? 'selected' : ''}>${m}</option>`).join('')}</select></div></label>
        <label class="fld"><span>${L('Year')}</span><div class="inp"><select data-path="year">${years.map(y => `<option ${s.year === y ? 'selected' : ''}>${y}</option>`).join('')}</select></div></label>
      </div>
      <div class="quick"><button data-act="this-month">${L('Current month')}</button><button data-act="last-month">${L('Previous month')}</button></div>`
      : `<div class="grid2">
        <label class="fld"><span>${L('Start date')}</span><div class="inp"><input type="date" data-path="fromDate" value="${esc(s.fromDate)}"></div></label>
        <label class="fld"><span>${L('Start time')}</span><div class="inp"><input type="time" data-path="fromTime" value="${esc(s.fromTime)}"></div></label>
        <label class="fld"><span>${L('End date')}</span><div class="inp"><input type="date" data-path="toDate" value="${esc(s.toDate)}"></div></label>
        <label class="fld"><span>${L('End time')} <small>(${L('00:00 = end of day')})</small></span><div class="inp"><input type="time" data-path="toTime" value="${esc(s.toTime)}"></div></label>
      </div>`}
      <div class="hint">${esc(this._periodLabel(s.archive ? this._data.sel : null))} · ${esc(s.archive ? this._data.sel.tz : cfg.tz)}</div>
      ${s.archive ? (subject ? `<div class="hint">${L('Report for')}: ${esc(subject)}</div>` : '') : tags.length ? `<div class="grid2">
        <label class="fld"><span>${L(cars.length ? 'Report for' : 'Charging tag')}</span><div class="inp"><select data-subject><option value="">${L('All sessions')}</option>${cars.length ? `<optgroup label="${esc(L('Cars'))}">${cars.map(c => `<option value="car:${esc(c.id)}" ${car && car.id === c.id ? 'selected' : ''}>${esc(c.name)} · ${esc(c.meters.map(m => m.name).join(', '))}</option>`).join('')}</optgroup><optgroup label="${esc(L('Charging tags'))}">` : ''}${tags.map(t => `<option value="${esc(t.entity)}" ${!car && s.tag === t.entity ? 'selected' : ''}>${esc(t.name)}${isFinite(t.kwh) ? ` · ${esc(t.kwh.toFixed(1))} kWh` : ''}</option>`).join('')}${cars.length ? '</optgroup>' : ''}</select></div></label>
        ${s.tag && !car ? `<label class="fld"><span>${L('Name of this tag')}</span><div class="inp"><input type="text" data-tagname="${esc(s.tag)}" value="${esc((s.tagNames || {})[s.tag] || '')}" placeholder="${esc(this._tagLabel())}"></div></label>` : ''}
      </div>
      ${car ? `<div class="hint">${esc(L("Only the energy counted on the meters of this car's tags ({t}); each session shows its tag.", { t: car.meters.map(m => m.name).join(', ') }))}</div>`
        : s.tag ? `<div class="hint">${esc(L("Only the energy counted on this tag's own meter ({t}).", { t: s.tag }))}</div>` : ''}` : ''}
    </div>

    <div class="group">
      <div class="gtitle">${L('Tariff')}</div>
      <div class="seg three">
        <button class="${tm === 'fixed' ? 'on' : ''}" data-set="tariff.model" data-val="fixed">${L('Fixed')}</button>
        <button class="${tm === 'fixed_plus' ? 'on' : ''}" data-set="tariff.model" data-val="fixed_plus">${L('Fixed+')}</button>
        <button class="${tm === 'variable' ? 'on' : ''}" data-set="tariff.model" data-val="variable">${L('Variable')}</button>
      </div>
      <div class="grid2">
        ${tm !== 'variable' ? num('tariff.fixed_price', s.tariff.fixed_price, '0.001', L('Fixed tariff'), kwhU) : ''}
        ${tm === 'fixed_plus' ? num('tariff.fixed_plus_margin', s.tariff.fixed_plus_margin, '0.001', L('Minimum above session peak'), kwhU) : ''}
        ${tm === 'variable' ? num('tariff.variable_markup_percent', s.tariff.variable_markup_percent, '0.1', L('Markup'), '%') + num('tariff.variable_markup_fixed', s.tariff.variable_markup_fixed, '0.001', L('Fixed markup'), kwhU) : ''}
        ${tm === 'variable' ? `<label class="fld"><span>${L('Negative prices')}</span><div class="inp"><select data-path="tariff.negative_prices"><option value="pass" ${s.tariff.negative_prices !== 'zero' ? 'selected' : ''}>${L('Pass on as credit')}</option><option value="zero" ${s.tariff.negative_prices === 'zero' ? 'selected' : ''}>${L('Count as €0')}</option></select></div></label>` : ''}
      </div>
      <div class="hint">${esc(this._tariffHint(L))}</div>
    </div>

    <details class="group" ${this._openGroups && this._openGroups.pc ? 'open' : ''} data-grp="pc">
      <summary class="gtitle">${L('Price composition')}</summary>
      <div class="seg">
        <button class="${s.pc.price_type === 'consumer' ? 'on' : ''}" data-set="pc.price_type" data-val="consumer">${L('All-in consumer price')}</button>
        <button class="${s.pc.price_type === 'market' ? 'on' : ''}" data-set="pc.price_type" data-val="market">${L('Market / partial price')}</button>
      </div>
      ${s.pc.price_type === 'market' ? `<div class="grid2">
        <label class="chk"><input type="checkbox" data-bool="pc.vat_included" ${s.pc.vat_included ? 'checked' : ''}><span>${L('Includes VAT')}</span></label>
        ${s.pc.vat_included ? '<span></span>' : num('pc.vat_percent', s.pc.vat_percent, '0.1', L('VAT'), '%')}
        <label class="chk"><input type="checkbox" data-bool="pc.energy_tax_included" ${s.pc.energy_tax_included ? 'checked' : ''}><span>${L('Includes energy tax')}</span></label>
        ${s.pc.energy_tax_included ? '<span></span>' : num('pc.energy_tax_eur_kwh', s.pc.energy_tax_eur_kwh, '0.00001', L('Energy tax (excl. VAT)'), kwhU)}
        <label class="chk"><input type="checkbox" data-bool="pc.supplier_markup_included" ${s.pc.supplier_markup_included ? 'checked' : ''}><span>${L('Includes supplier markup')}</span></label>
        ${s.pc.supplier_markup_included ? '<span></span>' : num('pc.supplier_markup_eur_kwh', s.pc.supplier_markup_eur_kwh, '0.00001', L('Supplier markup (excl. VAT)'), kwhU)}
      </div>` : ''}
      <div class="hint">${esc(this._priceText(L))}</div>
    </details>

    <details class="group" ${this._openGroups && this._openGroups.info ? 'open' : ''} data-grp="info">
      <summary class="gtitle">${L('Report details')}</summary>
      <div class="grid2">
        ${txt('info.employee', s.info.employee, L('Employee name'))}
        ${txt('info.employer', s.info.employer, L('Employer'))}
        ${txt('info.location', s.info.location, L('Charging location'))}
        ${txt('info.report_number', s.info.report_number, L('Report number'), this._reportNumber(true))}
        ${txt('info.charger_id', s.info.charger_id, L('Charger identification'))}
        ${txt('info.vehicle', s.info.vehicle, L('Vehicle'))}
        ${txt('info.meter_manufacturer', s.info.meter_manufacturer, L('Meter manufacturer'))}
        ${txt('info.meter_model', s.info.meter_model, L('Meter model'))}
        ${txt('info.meter_serial', s.info.meter_serial, L('Meter serial number'))}
        ${txt('info.logo', s.info.logo, L('Company logo URL'), '/local/logo.png')}
      </div>
      <div class="quick">
        <label class="chk"><input type="checkbox" data-bool="info.meter_certified" ${s.info.meter_certified ? 'checked' : ''}><span>${L('Energy meter is MID certified (I confirm)')}</span></label>
        ${brand ? `<label class="chk"><input type="checkbox" data-bool="info.charger_logo" ${s.info.charger_logo ? 'checked' : ''}><span>${L('Show the logo of the charger integration')}</span><img class="brand" src="${esc(this._brandUrl(brand))}" alt="${esc(brand)}" title="${esc(brand)}"></label>` : ''}
        <button data-act="logo-upload">${L(this._logoLocal ? 'Replace uploaded logo' : 'Upload logo')}</button>${this._logoLocal ? `<button data-act="logo-clear">${L('Remove logo')}</button>` : ''}
        <input type="file" accept="image/*" class="hidden" data-file="logo">
      </div>
    </details>

    <div class="group">
      <div class="gtitle">${L('Report Options')}</div>
      <div class="opts">
        ${chk('graphs', L('Include Charging Graphs'))}${chk('quarters', L('Include Quarter-Hour Details'))}${chk('times', L('Include Session Start/End Times'))}
        ${chk('price_calc', L('Include Price Calculations'))}${chk('summary_only', L('Summary Only'))}
      </div>
      <div class="grid2"><label class="fld"><span>${L('Report language')}</span><div class="inp"><select data-optsel="lang">
        <option value="" ${!s.options.lang ? 'selected' : ''}>${L('As Home Assistant ({l})', { l: this._uiLang() === 'nl' ? 'Nederlands' : 'English' })}</option>
        <option value="en" ${s.options.lang === 'en' ? 'selected' : ''}>English</option><option value="nl" ${s.options.lang === 'nl' ? 'selected' : ''}>Nederlands</option>
      </select></div></label></div>
    </div>
  </div>

  ${errors.length || (this._data && this._data.historyNote) ? `<div class="quality ${hasError ? 'error' : 'warn'}">
    <div class="qhead"><b>${L(hasError ? 'Data quality: not suitable for a definitive report' : 'Data quality notes')}</b><span>${L('{n} item(s)', { n: errors.length + (this._data && this._data.historyNote ? 1 : 0) })}</span></div>
    <ul>${this._data && this._data.historyNote ? `<li>${esc(L.msg(this._data.historyNote))}</li>` : ''}${errors.slice(0, 8).map(e => `<li>${e.date ? `<b>${esc(e.date)}</b> ` : ''}${esc(F.note(L, e.msg))}</li>`).join('')}${errors.length > 8 ? `<li>${L('… {n} more (all listed in the exports)', { n: errors.length - 8 })}</li>` : ''}</ul>
  </div>` : ''}

  <div class="sessions">
    <div class="shead"><span></span><span>${L('Date')}</span><span class="c-num">${L('Energy')}</span><span class="c-num">${L('Avg. price')}</span><span class="c-num">${L('Cost')}</span><span></span></div>
    ${r && r.sessions.length ? sessionsHtml : `<div class="empty">${this._loading ? L('Loading…') : r ? L('No charging sessions found in this period.') : ''}</div>`}
    ${r && r.sessions.length ? `<div class="srow-total"><span></span><span>${L('Total ({n} included)', { n: T.sessions })}</span><span class="c-num">${F.kwh(T.kwh)}</span><span class="c-num">${F.price(T.avg_price)}</span><span class="c-num strong">${T.cost === null ? F.eur(T.cost_partial) + '*' : F.eur(T.cost)}</span><span></span></div>` : ''}
    ${r && r.sessions.length > 1 ? `<div class="mini">${this._barsSvg(r.sessions.filter(x => !x.excluded), F)}</div>` : ''}
  </div>

  <div class="actions">
    ${hasError && r && T.sessions ? `<label class="chk ack"><input type="checkbox" data-act="ack" ${this._ack ? 'checked' : ''}><span>${L('I understand the data issues above and accept the report as it is (the notes stay under "Data quality" at the end).')}</span></label>` : ''}
    <div class="btns">
      <button class="sec" data-act="preview" ${canExport ? '' : 'disabled'}>${L('Preview')}</button>
      <button class="pri" data-act="pdf" ${canExport ? '' : 'disabled'}><svg viewBox="0 0 24 24"><path d="M5 20h14v-2H5zm7-2 5.5-5.5-1.41-1.41L13 14.17V4h-2v10.17l-3.09-3.08L6.5 12.5z"/></svg>${L('Download PDF')}</button>
      <button class="pri" data-act="xlsx" ${canExport ? '' : 'disabled'}><svg viewBox="0 0 24 24"><path d="M5 20h14v-2H5zm7-2 5.5-5.5-1.41-1.41L13 14.17V4h-2v10.17l-3.09-3.08L6.5 12.5z"/></svg>${L('Download Excel')}</button>
    </div>
    <div class="foot">v${CARD_VERSION} · ${r ? `${L('detection')}: ${r.activity_source}` : ''}${this._hash ? ` · ${L('data')} ${this._hash.slice(0, 12)}` : ''}</div>
  </div>
</ha-card>
  ${this._preview ? `<div class="overlay" data-act="close-preview"><div class="sheet" onclick="event.stopPropagation()"><div class="sheethead"><b>${L('Report preview')}</b><span class="sheetbtns"><a class="lnk" href="${this._preview}" target="_blank" rel="noopener">${L('Open in new tab')}</a><button class="icon" data-act="close-preview" title="${L('Close')}"><svg viewBox="0 0 24 24"><path d="M19 6.41 17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></svg></button></span></div><iframe src="${this._preview}#view=FitH&pagemode=none" title="PDF preview"></iframe></div></div>` : ''}`;
    this._bind();
  }

  _detail(x, F, esc) {
    const q = x.quarters, L = this._L();
    const showQ = q.length <= 200;
    return `<div class="detail">
      <div class="kv">
        <div><span>${L('Session')}</span><b>${esc(x.id)}</b></div>
        <div><span>${L('Start – end')}</span><b>${F.dt(x.start)} – ${F.time(x.end)}</b></div>
        ${x.tags && x.tags.length ? `<div><span>${L('Charging tag')}</span><b>${esc(x.tags.join(', '))}</b></div>` : ''}
        <div><span>${L('Meter start')}</span><b>${F.kwh3(x.meter_start)} kWh</b></div>
        <div><span>${L('Meter end')}</span><b>${F.kwh3(x.meter_end)} kWh</b></div>
        <div><span>${L('Highest price')}</span><b>${F.price(x.max_price_session)}</b></div>
        ${x.session_tariff !== null ? `<div><span>${L('Session tariff (Fixed+)')}</span><b>${F.price(x.session_tariff)}</b></div>` : ''}
        <div><span>${L('Detected from')}</span><b>${esc(L(x.source === 'activity' ? (this._report.activity_source === 'plug' ? 'plugged in to unplugged + meter' : this._report.activity_source === 'status' ? 'charging status + meter' : 'charging power + meter') : 'meter readings only'))}</b></div>
      </div>
      ${x.flags.length ? `<ul class="flags">${x.flags.map(f => `<li class="${f.level}">${esc(F.note(L, f.msg))}</li>`).join('')}</ul>` : ''}
      ${q.length > 1 ? this._sessionSvg(x, F) : ''}
      ${showQ ? `<div class="qtable"><div class="qh"><span>${L('Quarter')}</span><span>kWh</span><span>${L('Price')}</span><span>${L('Effective')}</span><span>${L('Cost')}</span></div>
        ${q.map(z => `<div class="${z.cost === null ? 'bad' : ''}"><span>${F.time(z.start)}–${F.time(z.end)}${z.interpolated_kwh > 0.01 ? ` <i title="${L('interpolated')}">~</i>` : ''}</span><span>${F.kwh3(z.kwh)}</span><span>${F.price4(z.base)}</span><span>${F.price4(z.effective)}</span><span>${z.cost === null ? L('missing') : F.price4(z.cost)}</span></div>`).join('')}</div>` : ''}
    </div>`;
  }
  // Charts as HTML columns (bars and labels keep their shape at any width); only the price and power lines are SVG,
  // stretched to the plot with a fixed line width.
  _barsSvg(list, F) {
    const max = Math.max(...list.map(s => s.kwh), 0.001);
    const every = Math.ceil(list.length / 10);
    return `<div class="sc mini-sc" role="img" aria-label="${this._L()('Energy per session (kWh)')}">
      <div class="sc-y l"><span>${F.kwh(max)}</span><span>0</span></div>
      <div class="sc-plot"><div class="sc-bars">${list.map(s => `<div class="col"><i style="height:${(s.kwh / max * 100).toFixed(1)}%" title="${F.date(s.start)}: ${F.kwh(s.kwh)}"></i></div>`).join('')}</div></div>
      <div class="sc-y r"></div>
      <div class="sc-x">${list.map((s, i) => `<span>${i % every === 0 ? F.dm(s.start) : ''}</span>`).join('')}</div>
    </div><div class="minilabel">${this._L()('Energy per session (kWh)')}</div>`;
  }
  _sessionSvg(x, F) {
    const q = x.quarters, n = q.length;
    const maxE = Math.max(...q.map(z => z.kwh), 0.001);
    const ps = q.map(z => z.base).filter(v => v !== null);
    const pMax = Math.max(0.01, ...ps), pMin = Math.min(0, ...ps), Y = v => (100 - (v - pMin) / (pMax - pMin) * 92).toFixed(2);
    // the price per quarter as steps
    let pr = '', open = false;
    q.forEach((z, i) => {
      if (z.base === null) { open = false; return; }
      const x0 = (i / n * 1000).toFixed(1), x1 = ((i + 1) / n * 1000).toFixed(1), y = Y(z.base);
      pr += `${open ? 'L' : 'M'}${x0} ${y}L${x1} ${y}`; open = true;
    });
    let powerPath = '';
    if (this._data && this._data.power && this._data.power.length) {
      const pw = this._data.power.filter(p => p.t >= q[0].start && p.t <= q[n - 1].end && p.v !== null);
      if (pw.length > 1) {
        const step = Math.ceil(pw.length / 400), maxW = pw.reduce((a, p) => Math.max(a, p.v), 1), t0 = q[0].start, span = q[n - 1].end - t0;
        powerPath = `<polyline class="pw" points="${pw.filter((_, i) => i % step === 0).map(p => `${((p.t - t0) / span * 1000).toFixed(1)},${(100 - p.v / maxW * 92).toFixed(2)}`).join(' ')}"/>`;
      }
    }
    const every = Math.ceil(n / 8);
    return `<div class="sc" role="img" aria-label="${this._L()('Energy and price per quarter')}">
      <div class="sc-y l"><span>${F.kwh3(maxE)} kWh</span><span>0</span></div>
      <div class="sc-plot">
        <div class="sc-bars">${q.map(z => `<div class="col"><i class="${z.interpolated_kwh > z.measured_kwh ? 'ip' : ''}" style="height:${(z.kwh / maxE * 92).toFixed(1)}%" title="${F.time(z.start)} ${F.kwh3(z.kwh)} kWh · ${F.price4(z.base)}"></i></div>`).join('')}</div>
        <svg class="sc-lines" viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true">${powerPath}<path class="pr" d="${pr}"/></svg>
      </div>
      <div class="sc-y r"><span class="p">${F.price(pMax)}</span><span class="p">${F.price(pMin)}</span></div>
      <div class="sc-x">${q.map((z, i) => `<span>${i % every === 0 ? F.time(z.start) : ''}</span>`).join('')}</div>
    </div><div class="legend"><i class="lb"></i>${this._L()('kWh per quarter')} <i class="lp"></i>${this._L()('price')} ${this._data && this._data.power ? '<i class="lw"></i>' + this._L()('power') : ''}</div>`;
  }


  _tariffHint(L) {
    const t = this._s.tariff;
    if (t.model === 'fixed') return L('Cost = kWh × €{p}. The dynamic price is not used.', { p: Number(t.fixed_price).toFixed(3) });
    if (t.model === 'fixed_plus') return L('Per session: tariff = max(€{p}, highest quarter price while charging + €{m}).', { p: Number(t.fixed_price).toFixed(3), m: Number(t.fixed_plus_margin).toFixed(3) });
    return L('Per quarter: effective price = price + |price| × {p}% + €{f}. Average is energy-weighted.', { p: Number(t.variable_markup_percent), f: Number(t.variable_markup_fixed).toFixed(3) });
  }
  _priceText(L) {
    L = L || this._L();
    const p = this._s.pc;
    if (p.price_type === 'consumer') return L('The price entity is treated as the full consumer price (incl. VAT, energy tax and supplier markup). Nothing is added.');
    const parts = [];
    if (!p.supplier_markup_included) parts.push(L('+ supplier markup €{v}', { v: p.supplier_markup_eur_kwh }));
    if (!p.energy_tax_included) parts.push(L('+ energy tax €{v}', { v: p.energy_tax_eur_kwh }));
    if (!p.vat_included) parts.push(L('then × (1 + {v}% VAT)', { v: p.vat_percent }));
    return L('Consumer price = entity price {x}.', { x: parts.length ? parts.join(' ') : L('(all components included)') });
  }
  _reportNumber(placeholderOnly, sel) {
    if (this._s.info.report_number && !placeholderOnly) return this._s.info.report_number;
    const p = sel ? sel.period : this._period(); if (!p) return '';
    const lp = Engine.localParts(p.from, sel ? sel.tz : this._cfg().tz);
    const h = Engine.sha256(this._s.info.employee + '|' + p.from + '|' + p.to).slice(0, 4).toUpperCase();
    return `EV-${lp.y}${String(lp.mo).padStart(2, '0')}-${h}`;
  }

  /* ----------------------------------------------------------- events */
  _bind() {
    const root = this.shadowRoot;
    root.querySelectorAll('details[data-grp]').forEach(d => d.addEventListener('toggle', () => {
      this._openGroups = this._openGroups || {}; this._openGroups[d.dataset.grp] = d.open;
    }));
    root.querySelectorAll('[data-set]').forEach(b => b.addEventListener('click', () => {
      this._setPath(b.dataset.set, b.dataset.val);
      if (b.dataset.set === 'mode' && b.dataset.val === 'custom' && !this._s.fromDate) this._seedCustom();
      this._afterChange(b.dataset.set);
    }));
    root.querySelectorAll('input').forEach(inp => inp.addEventListener('keydown', e => { if (e.key === 'Enter' && !inp.closest('dialog')) inp.blur(); }));
    const get = path => path.split('.').reduce((o, k) => (o || {})[k], this._s);
    const commit = inp => {
      clearTimeout(inp._t);
      let v = inp.value;
      if (/^(date|time)$/.test(inp.type) && (!v || v === get(inp.dataset.path))) return;
      if (inp.type === 'number') {
        v = Number(String(inp.value).replace(',', '.'));
        // emptied or not a number: the value it had, never silently 0 (a price of 0 is typed as 0)
        if (inp.value === '' || !isFinite(v)) { inp.value = get(inp.dataset.path) ?? ''; return; }
      }
      if (inp.tagName === 'SELECT' && /^(year|month)$/.test(inp.dataset.path)) v = Number(v);
      this._setPath(inp.dataset.path, v);
      this._afterChange(inp.dataset.path);
    };
    root.querySelectorAll('[data-path]').forEach(inp => {
      if (!/^(date|time)$/.test(inp.type)) { inp.addEventListener('change', () => commit(inp)); return; }
      // a date is typed in parts, each a "change" of its own: taken when the field is left, or after a pause
      inp.addEventListener('change', () => { clearTimeout(inp._t); inp._t = setTimeout(() => { if (inp.isConnected) commit(inp); }, 1500); });
      inp.addEventListener('blur', () => commit(inp));
    });
    root.querySelector('[data-subject]')?.addEventListener('change', e => {
      const v = e.target.value;
      if (v.startsWith('car:')) Object.assign(this._s, { car: v.slice(4), tag: '' }); else Object.assign(this._s, { car: '', tag: v });
      this._afterChange('tag');
    });
    root.querySelectorAll('[data-bool]').forEach(inp => inp.addEventListener('change', () => { this._setPath(inp.dataset.bool, inp.checked); this._afterChange(inp.dataset.bool); }));
    root.querySelectorAll('[data-opt]').forEach(inp => inp.addEventListener('change', () => {
      const k = inp.dataset.opt, o = this._s.options;
      o[k] = inp.checked;
      // "summary only" and the details exclude each other: the last one ticked wins
      if (k === 'summary_only' && inp.checked) Object.assign(o, { quarters: false, graphs: false, times: false });
      if (k !== 'summary_only' && k !== 'price_calc' && inp.checked) o.summary_only = false;
      // the export is bound to the settings of the last computation: compute again, so it takes these options
      this._persist(); this._compute();
    }));
    root.querySelectorAll('[data-optsel]').forEach(sel => sel.addEventListener('change', () => {
      this._s.options[sel.dataset.optsel] = sel.value; this._persist(); this._compute();
    }));
    root.querySelectorAll('[data-incl]').forEach(inp => inp.addEventListener('change', () => {
      const id = inp.dataset.incl, ex = new Set(this._s.excluded);
      if (inp.checked) ex.delete(id); else ex.add(id);
      this._s.excluded = [...ex]; this._persist(); this._compute();
    }));
    root.querySelectorAll('[data-toggle]').forEach(b => b.addEventListener('click', () => {
      const id = b.dataset.toggle; if (this._open.has(id)) this._open.delete(id); else this._open.add(id); this._render();
    }));
    // the preview: the page behind it does not scroll along (the wheel over the PDF itself scrolls the PDF)
    const ov = root.querySelector('.overlay');
    if (ov) ov.addEventListener('wheel', e => e.preventDefault(), { passive: false });
    root.querySelectorAll('[data-act]').forEach(b => b.addEventListener(b.type === 'checkbox' ? 'change' : 'click', e => this._action(b.dataset.act, b, e)));
    const af = root.querySelector('[data-file="archive"]');
    if (af) af.addEventListener('change', () => this._importArchive(af.files[0]));
    root.querySelectorAll('[data-tagname]').forEach(inp => inp.addEventListener('change', () => {
      this._s.tagNames = Object.assign({}, this._s.tagNames, { [inp.dataset.tagname]: inp.value.trim() });
      if (!this._s.tagNames[inp.dataset.tagname]) delete this._s.tagNames[inp.dataset.tagname];
      this._persist(); this._compute();
    }));
    const lf = root.querySelector('[data-file="logo"]');
    if (lf) lf.addEventListener('change', () => this._uploadLogo(lf.files[0]));
  }
  _seedCustom() {
    const tz = this._cfg().tz, p = Engine.monthRange(this._s.year, this._s.month, tz);
    const a = Engine.localParts(p.from, tz), b = Engine.localParts(p.to - 1, tz);
    const d = x => `${x.y}-${String(x.mo).padStart(2, '0')}-${String(x.d).padStart(2, '0')}`;
    this._s.fromDate = d(a); this._s.toDate = d(b); this._s.fromTime = '00:00'; this._s.toTime = '00:00';
  }
  _setPath(path, v) {
    const ks = path.split('.'); let o = this._s;
    for (let i = 0; i < ks.length - 1; i++) o = o[ks[i]];
    o[ks[ks.length - 1]] = v;
  }
  _afterChange(path) {
    this._persist(); this._ack = false;
    if (/^(mode|year|month|fromDate|fromTime|toDate|toTime|tag|charger)$/.test(path)) { this._open.clear(); this._load(); return; }
    if (/^engine\.charging_states/.test(path)) { this._normalize(); }
    this._compute();
  }
  async _action(act, el) {
    const tz = this._cfg().tz, now = Engine.localParts(Date.now(), tz);
    switch (act) {
      case 'fold':
        this._openState = !this._isOpen;
        try { localStorage.setItem('homeems-evreport-open', this._openState ? '1' : '0'); } catch (e) { /* private mode */ }
        this._render();
        break;
      case 'refresh': this._load(true); break;
      case 'this-month': Object.assign(this._s, { mode: 'month', year: now.y, month: now.mo }); this._afterChange('month'); break;
      case 'last-month': Object.assign(this._s, { mode: 'month', year: now.mo === 1 ? now.y - 1 : now.y, month: now.mo === 1 ? 12 : now.mo - 1 }); this._afterChange('month'); break;
      case 'ack': this._ack = el.checked; this._render(); break;
      case 'pdf': this._download('pdf'); break;
      case 'xlsx': this._download('xlsx'); break;
      case 'preview': this._showPreview(); break;
      case 'close-preview': if (this._preview) URL.revokeObjectURL(this._preview); this._preview = null; this._render(); break;
      case 'export-archive': this._exportArchive(); break;
      case 'import-archive': if (this._s.archive) { this._s = this._beforeArchive || this._s; this._beforeArchive = null; this._s.archive = null; this._data = null; this._load(); } else this.shadowRoot.querySelector('[data-file="archive"]').click(); break;
      case 'logo-upload': this.shadowRoot.querySelector('[data-file="logo"]').click(); break;
      case 'logo-clear': this._logoLocal = ''; try { localStorage.removeItem(this._key + ':logo'); } catch (e) { /* ignore */ } this._render(); break;
    }
  }

  /* ---------------------------------------------------------- exports */
  // Everything here comes from the bound report `b` (and `estimate`, taken when the export was asked for).
  async _ctx(b, estimate) {
    const cfg = this._cfg(), st = b.settings, F = ReportOut.fmt({ tz: b.sel.tz, locale: b.locale });
    return {
      tz: b.sel.tz, locale: b.locale, lang: b.lang, currency: cfg.currency, version: CARD_VERSION,
      meter_certified: !!st.info.meter_certified,
      info: Object.assign({}, st.info, { period_label: b.periodLabel, report_number: b.reportNumber, generated: F.dt(Date.now()),
        // a report per car: the car, and its tags as the charging tag
        tag: b.sel.car ? (b.sel.entities.tags || []).map(t => t.name).join(', ') : b.tagLabel,
        vehicle: b.sel.car ? b.sel.carName : st.info.vehicle }),
      options: st.options, estimate,
      logo: await this._logo(),
      brand: st.info.charger_logo ? await this._logo(this._brandUrl(this._chargerBrand(b.entities))) : null,
      entities: b.entities,
      hash: b.hash, priceText: b.priceText,
      historyNote: b.data && b.data.historyNote,
    };
  }
  // The integration that measures the charging (go-e, Wallbox, ...): the platform of the meter entities, not
  // HomeEMS or a helper that only passes them on. Its logo comes from the Home Assistant brands server.
  _chargerBrand(entities) {
    const reg = (this._hass && this._hass.entities) || {}, skip = /^(homeems|template|utility_meter|integration|derivative|statistics|group|min_max|filter|sensor)$/;
    for (const id of [entities && entities.meter, entities && entities.energy, entities && entities.power, entities && entities.status]) {
      const p = id && reg[id] && reg[id].platform;
      if (p && !skip.test(p) && /^[a-z0-9_]+$/.test(p)) return p;
    }
    return '';
  }
  _brandUrl(domain) { return domain ? `https://brands.home-assistant.io/_/${domain}/logo.png` : ''; }
  async _logo(src) {
    if (src === undefined) src = this._logoLocal || this._s.info.logo;
    if (!src) return null;
    try {
      const img = await new Promise((res, rej) => { const i = new Image(); i.crossOrigin = 'anonymous'; i.onload = () => res(i); i.onerror = rej; i.src = src; });
      const scale = Math.min(1, 600 / img.naturalWidth);
      const c = document.createElement('canvas'); c.width = Math.round(img.naturalWidth * scale); c.height = Math.round(img.naturalHeight * scale);
      const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height);
      const b64 = c.toDataURL('image/jpeg', 0.92).split(',')[1];
      const bin = atob(b64), bytes = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      return { jpeg: bytes, w: c.width, h: c.height };
    } catch (e) { return null; }
  }
  // marked as an estimate (banner, status, file name): data issues the user did not accept, or an archive that
  // was changed after its export (that one always)
  _estimate(b) {
    const r = b ? b.report : this._report, d = b ? b.data : this._data;
    const issues = (r && r.quality === 'error') || !!(d && d.historyNote);
    const tampered = !!(this._s.archive && this._s.archive.integrity === false);
    return tampered || (issues && !this._ack);
  }
  async _build(kind, b, estimate) {
    const ctx = await this._ctx(b, estimate);
    return kind === 'pdf' ? ReportOut.pdf(b.report, ctx) : ReportOut.xlsx(b.report, ctx);
  }
  async _download(kind) {
    // taken now: a selection changed while the file is built does not change what is in it or its name
    const b = this._exportable(); if (!b) return;
    const estimate = this._estimate(b);
    try {
      const bytes = await this._build(kind, b, estimate);
      const type = kind === 'pdf' ? 'application/pdf' : 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
      saveBlob(new Blob([bytes], { type }), `${b.fileStem}${estimate ? '_ESTIMATE' : ''}.${kind}`);
    } catch (e) { this._error = this._L()('Export failed: ') + (e.message || e); this._render(); }
  }
  async _showPreview() {
    const b = this._exportable(); if (!b) return;
    let bytes;
    try { bytes = await this._build('pdf', b, this._estimate(b)); }
    catch (e) { this._error = this._L()('Export failed: ') + (e.message || e); this._render(); return; }
    if (this._preview) URL.revokeObjectURL(this._preview);
    this._preview = URL.createObjectURL(new Blob([bytes], { type: 'application/pdf' }));
    this._render();
  }
  _exportArchive() {
    const b = this._exportable(); if (!b) return;
    const d = b.data;
    const series = { energy: d.energy, power: d.power, status: d.status, price: d.price };
    if (d.plug) series.plug = d.plug;  // only when known, so older archives still check out
    if (d.meter) series.meter = d.meter;  // times the energy of a tag
    if (d.tagMeters) series.tag_meters = d.tagMeters;  // a report per car: each tag's own meter (its readings)
    const body = {
      format: 'mid-ev-charging-report-archive', format_version: 1, card_version: CARD_VERSION,
      created: new Date().toISOString(), tz: b.sel.tz,
      entities: b.entities, units: d.units,
      subject: { car: b.sel.carName, tag: b.sel.carName ? '' : b.tagLabel },  // whose energy it is
      window: d.window, period: b.sel.period, period_label: b.periodLabel,
      history_note: d.historyNote,
      settings: b.settings,
      totals: b.report && b.report.totals,
      series,
    };
    body.sha256 = Engine.sha256(JSON.stringify(series));
    saveBlob(new Blob([JSON.stringify(body)], { type: 'application/json' }), `${b.fileStem}_data.json`);
  }
  async _importArchive(file) {
    if (!file) return;
    try {
      const j = JSON.parse(await file.text());
      if (j.format !== 'mid-ev-charging-report-archive') throw new Error(this._L()('Not a charging report archive.'));
      const ok = Engine.sha256(JSON.stringify(j.series)) === j.sha256;
      if (!this._s.archive) this._beforeArchive = JSON.parse(JSON.stringify(this._s)); // back when the archive is closed
      Object.assign(this._s.tariff, j.settings.tariff); Object.assign(this._s.pc, j.settings.pc);
      Object.assign(this._s.engine, j.settings.engine); Object.assign(this._s.options, j.settings.options);
      Object.assign(this._s.info, j.settings.info);
      this._s.excluded = j.settings.excluded || [];
      const tz = j.tz || this._cfg().tz, a = Engine.localParts(j.period.from, tz), z = Engine.localParts(j.period.to, tz);
      const isMonth = (() => { const m = Engine.monthRange(a.y, a.mo, tz); return m.from === j.period.from && m.to === j.period.to; })();
      if (isMonth) Object.assign(this._s, { mode: 'month', year: a.y, month: a.mo });
      else {
        const end = z.h || z.mi ? z : Engine.localParts(j.period.to - 1, tz); // an end time of 00:00 is the end of that day
        const p2 = x => String(x).padStart(2, '0'), d = x => `${x.y}-${p2(x.mo)}-${p2(x.d)}`, t = x => `${p2(x.h)}:${p2(x.mi)}`;
        Object.assign(this._s, { mode: 'custom', fromDate: d(a), fromTime: t(a), toDate: d(end), toTime: t(z) });
      }
      // whose energy it is, never what is chosen on the live card; older archives name only the meters
      const ent = j.entities || {}, who = j.subject || { car: '', tag: ent.tags ? ent.tags.map(t => t.name).join(', ') : (this._tags().find(t => t.entity === ent.energy) || {}).name || '' };
      this._s.archive = { name: file.name, entities: j.entities, integrity: ok };
      this._seq = (this._seq || 0) + 1; this._loading = null;   // a load still running for the live data is void now
      this._data = { sel: Object.assign(this._selection(), { entities: ent, period: j.period, tz, car: who.car, carName: who.car, tag: '', tagName: who.tag }), energy: j.series.energy, meter: j.series.meter || null, power: j.series.power, status: j.series.status, plug: j.series.plug || null, tagMeters: j.series.tag_meters || null, price: j.series.price, window: j.window, units: j.units, historyNote: j.history_note };
      this._entityMsgs = ok ? [] : [this._L()('Archive integrity check FAILED: the data was modified after export. Reports from this archive are marked as estimate.')];
      if (!ok) this._data.historyNote = (this._data.historyNote ? this._data.historyNote + ' ' : '') + I18n.make(this._reportLang())('Archive integrity check failed.');
      this._error = null;
      this._compute();
    } catch (e) { this._error = this._L()('Import failed: ') + (e.message || e); this._render(); }
  }
  async _uploadLogo(file) {
    if (!file) return;
    if (file.size > 400000) { this._error = this._L()('Logo too large (max 400 kB).'); this._render(); return; }
    const url = await new Promise(res => { const r = new FileReader(); r.onload = () => res(r.result); r.readAsDataURL(file); });
    this._logoLocal = url; try { localStorage.setItem(this._key + ':logo', url); } catch (e) { /* ignore */ }
    this._render();
  }
}

function deepMerge(a, b) {
  const out = Array.isArray(a) ? a.slice() : Object.assign({}, a);
  for (const k of Object.keys(b || {})) {
    if (b[k] && typeof b[k] === 'object' && !Array.isArray(b[k]) && a[k] && typeof a[k] === 'object') out[k] = deepMerge(a[k], b[k]);
    else if (b[k] !== undefined) out[k] = b[k];
  }
  return out;
}
function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a'); a.href = url; a.download = name; a.rel = 'noopener';
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

const STYLE = `
:host{--mev-accent:var(--primary-color,#03a9f4);--mev-ok:var(--success-color,#2e7d32);--mev-warn:var(--warning-color,#f59e0b);--mev-err:var(--error-color,#db4437);--mev-soft:var(--secondary-background-color,rgba(127,127,127,.08));--mev-line:var(--divider-color,rgba(127,127,127,.2));--mev-text:var(--primary-text-color);--mev-mute:var(--secondary-text-color)}
:host{display:block}
ha-card{display:block;container-type:inline-size;padding:0;overflow:hidden;color:var(--mev-text)}
.pad{padding:16px}
button{font:inherit;color:inherit;cursor:pointer}
.hidden{display:none}
.head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;padding:16px 16px 8px}
.fold{display:flex;align-items:center;gap:10px;padding:12px 16px}
.ftitle{flex:1;display:flex;align-items:center;gap:8px;border:0;background:none;padding:4px 0;text-align:left;min-width:0;color:var(--primary-text-color)}
.ft{font-size:1.05em;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.head .ftitle{flex:none}
.fic{display:flex;color:var(--primary-color)} .fic svg{width:20px;height:20px;fill:currentColor}
.fchev{display:flex;color:var(--secondary-text-color);transition:transform .2s} .fchev svg{width:20px;height:20px;fill:currentColor} .fchev.up{transform:rotate(90deg)}
.fsum{border:0;background:var(--secondary-background-color,rgba(127,127,127,.12));color:var(--secondary-text-color);border-radius:999px;padding:4px 12px;font-size:.88em;
  max-width:60%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
@media (prefers-reduced-motion:reduce){.fchev{transition:none}}
.title{font-size:20px;font-weight:500;line-height:1.3}
.sub{font-size:12px;color:var(--mev-mute);margin-top:4px;word-break:break-all}
.chip{display:inline-block;padding:1px 8px;border-radius:10px;font-size:11px;font-weight:600;margin-right:6px}
.chip.live{background:color-mix(in srgb,var(--mev-ok) 15%,transparent);color:var(--mev-ok)}
.chip.arch{background:color-mix(in srgb,var(--mev-warn) 18%,transparent);color:var(--mev-warn)}
.headbtns{display:flex;gap:2px;flex-shrink:0}
.icon{background:none;border:0;width:36px;height:36px;border-radius:50%;display:grid;place-items:center;color:var(--mev-mute)}
.icon:hover{background:var(--mev-soft);color:var(--mev-text)}
.icon svg,.pri svg{width:20px;height:20px;fill:currentColor}
.loading{padding:4px 16px 8px}
.progress{height:4px;border-radius:2px;background:var(--mev-soft);overflow:hidden}
.progress>i{display:block;height:100%;background:var(--mev-accent);transition:width .2s}
.progress-label{font-size:12px;color:var(--mev-mute);margin-top:4px}
.banner{margin:4px 16px 8px;padding:10px 12px;border-radius:8px;font-size:13px}
.banner.error{background:color-mix(in srgb,var(--mev-err) 12%,transparent);color:var(--mev-err)}
.banner.warn{background:color-mix(in srgb,var(--mev-warn) 14%,transparent)}
.tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;padding:8px 16px 12px}
.tile{background:var(--mev-soft);border-radius:12px;padding:12px 14px;min-width:0}
.tile span{display:block;font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--mev-mute)}
.tile b{display:block;font-size:22px;font-weight:600;margin-top:6px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-variant-numeric:tabular-nums}
.tile b small{font-size:12px;font-weight:400;color:var(--mev-mute)}
.panel{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;padding:0 16px 12px}
.group{border:1px solid var(--mev-line);border-radius:12px;padding:12px;min-width:0}
details.group>summary{cursor:pointer;list-style:none}
details.group>summary::-webkit-details-marker{display:none}
details.group>summary::after{content:'＋';float:right;color:var(--mev-mute)}
details.group[open]>summary::after{content:'－'}
.gtitle{font-size:13px;font-weight:600;margin-bottom:10px}
details.group:not([open]) .gtitle{margin-bottom:0}
.seg{display:flex;background:var(--mev-soft);border-radius:10px;padding:3px;gap:3px;margin-bottom:10px}
.seg button{flex:1;border:0;background:none;padding:7px 8px;border-radius:8px;font-size:13px;color:var(--mev-mute)}
.seg button.on{background:var(--card-background-color,#fff);color:var(--mev-text);box-shadow:0 1px 3px rgba(0,0,0,.15);font-weight:600}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:8px 10px}
.fld{display:block;min-width:0}
.fld>span{display:block;font-size:11px;color:var(--mev-mute);margin-bottom:3px}
.inp{display:flex;align-items:center;border:1px solid var(--mev-line);border-radius:8px;background:var(--card-background-color,transparent);padding:0 8px}
.inp:focus-within{border-color:var(--mev-accent)}
.inp input,.inp select{flex:1;min-width:0;border:0;background:none;color:inherit;font:inherit;font-size:14px;padding:7px 0;outline:none}
.inp select option{color:#000}
.inp em{font-style:normal;font-size:12px;color:var(--mev-mute);padding-left:6px;white-space:nowrap}
.quick{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px;align-items:center}
.quick button{border:1px solid var(--mev-line);background:none;border-radius:16px;padding:5px 12px;font-size:12px}
.quick button:hover{border-color:var(--mev-accent);color:var(--mev-accent)}
.hint{font-size:12px;color:var(--mev-mute);margin-top:8px;line-height:1.4}
.opts{display:grid;grid-template-columns:1fr 1fr;gap:6px 10px}
.opts+.grid2{margin-top:12px}
.chk{display:flex;gap:8px;align-items:flex-start;font-size:13px;cursor:pointer;line-height:1.35}
.chk input{margin:2px 0 0;accent-color:var(--mev-accent);width:16px;height:16px;flex-shrink:0}
.quality{margin:0 16px 12px;border-radius:12px;padding:10px 14px;font-size:13px}
.quality.warn{background:color-mix(in srgb,var(--mev-warn) 12%,transparent)}
.quality.error{background:color-mix(in srgb,var(--mev-err) 10%,transparent)}
.qhead{display:flex;justify-content:space-between;gap:8px}
.quality.error .qhead b{color:var(--mev-err)}
.qhead span{color:var(--mev-mute);font-size:12px}
.quality ul{margin:6px 0 0;padding-left:18px}
.quality li{margin:2px 0}
.sessions{padding:0 16px 8px}
.shead,.rowmain,.srow-total{display:grid;grid-template-columns:minmax(0,1.6fr) 1fr 1fr 1fr 44px;align-items:center;gap:8px}
.shead{grid-template-columns:28px minmax(0,1.6fr) 1fr 1fr 1fr 44px;font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--mev-mute);padding:6px 0;border-bottom:1px solid var(--mev-line)}
.srow-total{grid-template-columns:28px minmax(0,1.6fr) 1fr 1fr 1fr 44px;padding:10px 0;font-weight:600;border-top:2px solid var(--mev-line)}
.row{display:grid;grid-template-columns:28px 1fr;border-bottom:1px solid var(--mev-line)}
.row.excl .rowmain{opacity:.45;text-decoration:line-through}
.cb{display:grid;place-items:center}
.cb input{accent-color:var(--mev-accent);width:16px;height:16px}
.rowmain{border:0;background:none;text-align:left;padding:9px 0;font-size:14px;font-variant-numeric:tabular-nums}
.rowmain:hover{background:var(--mev-soft)}
.c-date small{display:block;font-size:11px;color:var(--mev-mute)}
.c-num{text-align:right}
.strong{font-weight:600}
.c-flag{display:flex;align-items:center;justify-content:flex-end;gap:4px}
.chev{width:20px;height:20px;fill:var(--mev-mute);transition:transform .15s}
.row.open .chev{transform:rotate(180deg)}
.dot{width:8px;height:8px;border-radius:50%;display:inline-block}
.dot.warn{background:var(--mev-warn)}.dot.err{background:var(--mev-err)}
.bad{color:var(--mev-err)}
.chk img.brand{height:18px;max-width:90px;object-fit:contain;margin-left:8px;vertical-align:middle;background:#fff;border-radius:3px;padding:2px 4px}
.detail{grid-column:1/-1;padding:4px 0 14px 28px}
.kv{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px;margin-bottom:8px}
.kv span{display:block;font-size:11px;color:var(--mev-mute)}
.kv b{font-size:13px;font-weight:500;font-variant-numeric:tabular-nums}
.flags{margin:4px 0 8px;padding-left:18px;font-size:12px}
.flags li.error{color:var(--mev-err)}.flags li.warning{color:var(--mev-warn)}.flags li.info{color:var(--mev-mute)}
.sc{display:grid;grid-template-columns:auto minmax(0,1fr) auto;grid-template-rows:150px auto;column-gap:8px;margin-top:6px}
.mini-sc{grid-template-rows:100px auto}
.sc-y{display:flex;flex-direction:column;justify-content:space-between;font-size:10.5px;color:var(--mev-mute);font-variant-numeric:tabular-nums;padding:2px 0}
.sc-y.l{text-align:right}.sc-y .p{color:var(--mev-warn)}
.sc-plot{position:relative;border-bottom:1px solid var(--mev-line);
  background:repeating-linear-gradient(to top,transparent 0,transparent calc(25% - 1px),var(--mev-line) calc(25% - 1px),var(--mev-line) 25%)}
.sc-bars{position:absolute;inset:0;display:flex;align-items:flex-end}
.sc-bars .col{flex:1;min-width:0;height:100%;display:flex;align-items:flex-end;justify-content:center}
.sc-bars i{display:block;width:min(64%,34px);min-height:1px;background:var(--mev-accent);border-radius:4px 4px 1px 1px}
.sc-bars i.ip{background:color-mix(in srgb,var(--mev-accent) 45%,transparent)}
.sc-lines{position:absolute;inset:0;width:100%;height:100%;overflow:visible;pointer-events:none}
.sc-lines .pr{fill:none;stroke:var(--mev-warn);stroke-width:2;stroke-linejoin:round;vector-effect:non-scaling-stroke}
.sc-lines .pw{fill:none;stroke:var(--mev-mute);stroke-width:1;stroke-dasharray:3 3;vector-effect:non-scaling-stroke}
.sc-x{grid-column:2;display:flex;font-size:10.5px;color:var(--mev-mute);font-variant-numeric:tabular-nums;padding-top:4px}
.sc-x span{flex:1;min-width:0;text-align:center;white-space:nowrap;overflow:visible}
.axis{stroke:var(--mev-line)}
.legend,.minilabel{font-size:11px;color:var(--mev-mute);display:flex;gap:6px;align-items:center;margin-top:2px}
.legend i{width:10px;height:10px;border-radius:2px;display:inline-block;margin-left:8px}
.lb{background:var(--mev-accent)}.lp{background:var(--mev-warn)}.lw{background:var(--mev-mute)}
.mini{margin-top:10px}
.qtable{margin-top:8px;font-size:12px;font-variant-numeric:tabular-nums;max-height:320px;overflow:auto;border:1px solid var(--mev-line);border-radius:8px}
.qtable>div{display:grid;grid-template-columns:1.3fr 1fr 1fr 1fr 1fr;gap:6px;padding:4px 8px}
.qtable>div:nth-child(even){background:var(--mev-soft)}
.qtable span:not(:first-child){text-align:right}
.qh{font-weight:600;position:sticky;top:0;background:var(--card-background-color,#fff)}
.empty{padding:24px 0;text-align:center;color:var(--mev-mute);font-size:14px}
.actions{padding:8px 16px 16px;border-top:1px solid var(--mev-line);margin-top:4px}
.ack{margin:6px 0 10px;padding:8px 10px;border-radius:8px;background:color-mix(in srgb,var(--mev-err) 8%,transparent)}
.btns{display:flex;gap:10px;justify-content:flex-end;flex-wrap:wrap}
.btns button{display:inline-flex;align-items:center;gap:6px;border-radius:10px;padding:10px 18px;font-size:14px;font-weight:600}
.pri{background:var(--mev-accent);color:var(--text-primary-color,#fff)!important;border:0}
.sec{background:none;border:1px solid var(--mev-line)}
.btns button:disabled{opacity:.4;cursor:not-allowed}
.foot{font-size:11px;color:var(--mev-mute);margin-top:10px;text-align:right}
.overlay{position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:10;display:grid;place-items:center;padding:16px;overscroll-behavior:contain}
.sheetbtns{display:flex;align-items:center;gap:8px}.sheetbtns .lnk{font-size:13px;color:var(--mev-accent);text-decoration:none}
.sheet{background:var(--card-background-color,#fff);border-radius:12px;width:min(900px,100%);height:min(92vh,1100px);display:flex;flex-direction:column;overflow:hidden}
.sheethead{display:flex;justify-content:space-between;align-items:center;padding:6px 8px 6px 16px;border-bottom:1px solid var(--mev-line)}
.sheet iframe{flex:1;border:0;width:100%;background:#525659}
/* layout follows the card width (resizable in sections view), not the screen */
@container (max-width:760px){
  .tiles{grid-template-columns:1fr 1fr}
  .panel{grid-template-columns:1fr}
  .tile b{font-size:18px}
}
@container (max-width:420px){
  .grid2,.opts{grid-template-columns:1fr}
  .shead,.srow-total{grid-template-columns:24px minmax(0,1.3fr) 1fr 1fr 26px}
  .rowmain{grid-template-columns:minmax(0,1.3fr) 1fr 1fr 26px}
  .shead>span:nth-child(4),.srow-total>span:nth-child(4),.rowmain>span:nth-child(3){display:none}
  .detail{padding-left:0}
  .btns button{flex:1;justify-content:center;padding:10px 8px}
}
`;

/* ------------------------------------------------------------ visual editor
 * Uses Home Assistant's own <ha-form> with entity selectors. The form is flat;
 * values are mapped to/from config.entities.* and config.settings.*.        */
const EDITOR_SOURCES = [
  { name: 'charger', label: 'Charger', selector: { entity: { integration: 'homeems', domain: 'sensor' } },
    helper: 'The HomeEMS charger this report is for (its charging current setpoint sensor): its energy, power and status meters are used. Needed with more than one charger.' },
  { name: 'energy', label: 'Energy meter (kWh, cumulative)', selector: { entity: { domain: 'sensor', device_class: 'energy' } },
    helper: 'Total energy meter of the charger (cumulative kWh). Overrides the charger\'s own meter.' },
  { name: 'price', label: 'Electricity price', selector: { entity: { domain: 'sensor' } },
    helper: 'Price sensor (e.g. the HomeEMS import price), only used for the Variable and Fixed+ tariffs. Units: EUR/kWh, ct/kWh or EUR/MWh.' },
  { name: 'price_unit', label: 'Price unit (when the sensor has none or a wrong one)', selector: { select: { mode: 'dropdown', options: [
    { value: '', label: 'From the sensor' }, { value: 'EUR/kWh', label: 'EUR/kWh' }, { value: 'ct/kWh', label: 'ct/kWh' }, { value: 'EUR/MWh', label: 'EUR/MWh' }] } } },
  { name: 'power', label: 'Charging power (W) — optional', selector: { entity: { domain: 'sensor', device_class: 'power' } },
    helper: 'Improves session detection and gap interpolation.' },
  { name: 'status', label: 'Charging status — optional', selector: { entity: { domain: ['sensor', 'binary_sensor'] } },
    helper: 'Car / charging state, used when no power sensor is set.' },
];
const EDITOR_SCHEMA = [
  { name: 'title', label: 'Title', selector: { text: {} } },
  { name: 'sources', type: 'expandable', flatten: true, expanded: true, title: 'Data sources', icon: 'mdi:database', schema: EDITOR_SOURCES },
  { name: 'tariff', type: 'expandable', flatten: true, title: 'Default tariff', icon: 'mdi:currency-eur', schema: [
    { name: 'default_tariff', label: 'Tariff model', selector: { select: { mode: 'dropdown', options: [
      { value: 'variable', label: 'Variable' }, { value: 'fixed', label: 'Fixed' }, { value: 'fixed_plus', label: 'Fixed+' }] } } },
    { name: 'fixed_price', label: 'Fixed price (€/kWh)', selector: { number: { min: 0, max: 5, step: 0.001, mode: 'box' } } },
    { name: 'meter_certified', label: 'Energy meter is MID-certified', selector: { boolean: {} } },
  ] },
];
const ENTITY_KEYS = ['energy', 'price', 'power', 'status'];
const SETTING_KEYS = ['default_tariff', 'fixed_price', 'meter_certified', 'price_unit'];

async function ensureHaForm() {
  if (customElements.get('ha-form') && customElements.get('ha-selector')) return;
  // ha-form is lazy-loaded by the frontend; loading a built-in card editor pulls it in.
  try {
    const helpers = await window.loadCardHelpers();
    const c = await helpers.createCardElement({ type: 'entities', entities: [] });
    if (c && c.constructor.getConfigElement) await c.constructor.getConfigElement();
  } catch (e) { /* fall through: wait for definition */ }
  await Promise.race([customElements.whenDefined('ha-form'), new Promise(r => setTimeout(r, 5000))]);
}

class MidEvChargingReportCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = JSON.parse(JSON.stringify(config || {}));
    this._update();
  }
  set hass(h) { this._hass = h; this._update(); }

  _data() {
    const c = this._config, e = c.entities || {}, s = c.settings || {}, d = { title: c.title || '' };
    if (c.charger) d.charger = c.charger;
    for (const k of ENTITY_KEYS) if (e[k]) d[k] = e[k];
    for (const k of SETTING_KEYS) if (s[k] !== undefined) d[k] = s[k];
    return d;
  }
  async _update() {
    if (!this._hass || !this._config) return;
    if (!this._form) {
      if (this._building) return;
      this._building = true;
      await ensureHaForm();
      const f = document.createElement('ha-form');
      const L = () => I18n.make(I18n.lang((this._hass.locale && this._hass.locale.language) || this._hass.language));
      f.computeLabel = s => L()(s.label || s.title || s.name);
      f.computeHelper = s => {
        if (!ENTITY_KEYS.includes(s.name)) return s.helper ? L()(s.helper) : '';
        const auto = MidEvChargingReportCard.resolveSources(this._hass, { charger: this._config.charger }, '').entities[s.name];
        const e = this._config.entities || {};
        return (s.helper ? L()(s.helper) : '') + (!e[s.name] && auto ? ' ' + L()('Empty = automatic ({a}).', { a: auto }) : '');
      };
      f.addEventListener('value-changed', ev => this._changed(ev.detail.value));
      this.appendChild(f);
      this._form = f;
      this._building = false;
    }
    this._form.hass = this._hass;
    // titles of the sections and the options of the selects in the language of Home Assistant
    const L = I18n.make(I18n.lang((this._hass.locale && this._hass.locale.language) || this._hass.language));
    const tr = sc => sc.map(x => Object.assign({}, x, x.title ? { title: L(x.title) } : {}, x.schema ? { schema: tr(x.schema) } : {},
      x.selector && x.selector.select ? { selector: { select: Object.assign({}, x.selector.select, { options: x.selector.select.options.map(o => ({ value: o.value, label: L(o.label) })) }) } } : {}));
    this._form.schema = tr(EDITOR_SCHEMA);
    this._form.data = this._data();
  }
  _changed(v) {
    const c = JSON.parse(JSON.stringify(this._config));
    if (v.title) c.title = v.title; else delete c.title;
    if (v.charger) c.charger = v.charger; else delete c.charger;
    c.entities = Object.assign({}, c.entities);
    for (const k of ENTITY_KEYS) { if (v[k]) c.entities[k] = v[k]; else delete c.entities[k]; }
    c.settings = Object.assign({}, c.settings);
    for (const k of SETTING_KEYS) { if (v[k] !== undefined && v[k] !== '') c.settings[k] = v[k]; else delete c.settings[k]; }
    this._config = c;
    this._form.data = this._data();
    this.dispatchEvent(new CustomEvent('config-changed', { detail: { config: c }, bubbles: true, composed: true }));
  }
}

if (typeof customElements !== 'undefined' && !customElements.get('homeems-ev-report-card-editor')) {
  customElements.define('homeems-ev-report-card-editor', MidEvChargingReportCardEditor);
}

if (typeof customElements !== 'undefined' && !customElements.get('homeems-ev-report-card')) {
  customElements.define('homeems-ev-report-card', MidEvChargingReportCard);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: 'homeems-ev-report-card', name: 'HomeEMS EV Charging Report', description: 'EV charging reimbursement reports (PDF/Excel) from Home Assistant history.', preview: false });
  console.info(`%c HOMEEMS-EV-REPORT %c v${CARD_VERSION} `, 'background:#0F3D57;color:#fff;font-weight:600', 'background:#0E7C86;color:#fff');
}
