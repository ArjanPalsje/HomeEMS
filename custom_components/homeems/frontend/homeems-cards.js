/*!
 * HomeEMS cards — part of the HomeEMS integration for Home Assistant.
 *   custom:homeems-status-card    what HomeEMS does now, and why
 *   custom:homeems-plan-card      price, power and battery over the planning horizon
 *   custom:homeems-schedule-card  when each device is planned to run
 * Data: websocket command "homeems/plan" (one call for the whole plan).
 */
(() => {
'use strict';
const VERSION = '0.1.0';

/* ------------------------------------------------------------------ texts */
const I18N = {
  en: {
    status_title: 'HomeEMS', plan_title: 'Energy plan', schedule_title: 'Schedule',
    shadow: 'Shadow mode — calculating only, devices are not controlled', active: 'Controlling devices',
    starting: 'Starting', no_grid_measurement: 'No grid measurement — devices in safe state', error: 'Error',
    price_now: 'Price now', grid: 'Grid', free: 'Free capacity', battery: 'Battery', savings: 'Saved so far',
    importing: 'import', exporting: 'export', cheap: 'cheap', normal: 'average', expensive: 'expensive',
    rank: '{q} of the next 24 h', updated: 'Plan of {t}', invalid: 'No valid plan', no_data: 'Waiting for HomeEMS…',
    not_found: 'HomeEMS is not set up or not loaded.',
    next: 'Coming up', nothing_next: 'Nothing planned', plan_saves: 'The plan saves {v} over the next {h} h compared to no battery.',
    import_price: 'Import price', export_price: 'Export price', price: 'Price', power: 'Power', soc: 'Battery charge',
    house: 'House', devices: 'Car & appliances', battery_series: 'Battery (+ charge / − discharge)', solar: 'Solar',
    now: 'now', min: 'min', table: 'Table', chart: 'Chart', time: 'Time', grid_flow: 'Grid',
    a_charge_grid: 'charge from grid', a_charge_solar: 'charge from solar', a_discharge: 'discharge', a_hold: 'hold', a_idle: 'idle',
    departure: 'departure', ready_by: 'ready by', planned: 'planned', cost_now: 'now: {v}', cost_planned: 'planned: {v}',
    ev_charge_at: 'charges from {t}', ev_need: '{v} kWh needed', ev_short: '{v} kWh short before departure',
    soc_est: 'estimated', target: 'target {v}%',
    // battery reasons
    r_plan_grid_charge: 'Charging from the grid: this is one of the cheapest moments in the plan.',
    r_plan_discharge: 'Supplying the house: the price is high now, the stored energy is worth more now than later.',
    r_plan_hold: 'Saving the stored energy for a more expensive moment later.',
    r_economic_hold: 'Not discharging: the price now is below what the stored energy cost.',
    r_zero_grid: 'Keeping the grid at zero: charging with surplus, supplying the house when needed.',
    r_no_plan: 'No plan yet: keeping the grid at zero.', r_full: 'Battery is full.', r_manual_charge: 'Charging (manual mode).',
    r_hold: 'Holding (manual mode).', r_mode_off: 'Battery control is off.', r_soc_unknown: 'Battery charge unknown: standing by.',
    // charger reasons
    c_not_connected: 'No car connected.', c_mode_off: 'Charging is off.', c_below_min_soc: 'Below the minimum charge: charging at full power.',
    c_full: 'Car is full.', c_solar: 'Charging with solar surplus.', c_min_solar: 'Charging at minimum current plus solar surplus.',
    c_target_reached: 'Target reached.', c_normal: 'Charging (normal).', c_fast: 'Charging at full power.',
    c_planned: 'Charging now: a planned cheap slot.', c_waiting_for_cheap_slot: 'Waiting for a cheaper slot.',
    // appliance status
    s_idle: 'Idle', s_waiting: 'Planned', s_starting: 'Starting', s_running: 'Running', s_done: 'Done', s_uncertain: 'Uncertain',
    s_expired: 'Expired', s_failed: 'Failed', s_cancelled: 'Cancelled',
    m_auto: 'automatic', m_zero_grid: 'zero on the meter', m_charge: 'charge', m_hold: 'hold', m_off: 'off',
    e_off: 'off', e_solar: 'solar', e_min_solar: 'min + solar', e_normal: 'normal', e_fast: 'fast', e_smart: 'smart',
    cheap_exp: 'cheap → expensive',
  },
  nl: {
    status_title: 'HomeEMS', plan_title: 'Energieplanning', schedule_title: 'Planning per apparaat',
    shadow: 'Schaduwmodus — alleen berekenen, apparaten worden niet aangestuurd', active: 'Stuurt apparaten aan',
    starting: 'Opstarten', no_grid_measurement: 'Geen netmeting — apparaten in veilige stand', error: 'Fout',
    price_now: 'Prijs nu', grid: 'Net', free: 'Vrije capaciteit', battery: 'Accu', savings: 'Tot nu bespaard',
    importing: 'afname', exporting: 'teruglevering', cheap: 'goedkoop', normal: 'gemiddeld', expensive: 'duur',
    rank: '{q} van de komende 24 uur', updated: 'Planning van {t}', invalid: 'Geen geldige planning', no_data: 'Wachten op HomeEMS…',
    not_found: 'HomeEMS is niet ingesteld of niet geladen.',
    next: 'Wat komt er', nothing_next: 'Niets gepland', plan_saves: 'De planning bespaart {v} over de komende {h} uur ten opzichte van geen accu.',
    import_price: 'Afnameprijs', export_price: 'Terugleverprijs', price: 'Prijs', power: 'Vermogen', soc: 'Lading accu',
    house: 'Huis', devices: 'Auto & apparaten', battery_series: 'Accu (+ laden / − ontladen)', solar: 'Zon',
    now: 'nu', min: 'min', table: 'Tabel', chart: 'Grafiek', time: 'Tijd', grid_flow: 'Net',
    a_charge_grid: 'laden van net', a_charge_solar: 'laden met zon', a_discharge: 'ontladen', a_hold: 'vasthouden', a_idle: 'rust',
    departure: 'vertrek', ready_by: 'klaar om', planned: 'gepland', cost_now: 'nu: {v}', cost_planned: 'gepland: {v}',
    ev_charge_at: 'laadt vanaf {t}', ev_need: '{v} kWh nodig', ev_short: '{v} kWh tekort voor vertrek',
    soc_est: 'geschat', target: 'doel {v}%',
    r_plan_grid_charge: 'Laden van het net: dit is een van de goedkoopste momenten in de planning.',
    r_plan_discharge: 'Levert aan het huis: de prijs is nu hoog, de opgeslagen energie is nu meer waard dan later.',
    r_plan_hold: 'Bewaart de opgeslagen energie voor een duurder moment straks.',
    r_economic_hold: 'Ontlaadt niet: de prijs is nu lager dan wat de opgeslagen energie kostte.',
    r_zero_grid: 'Houdt het net op nul: laadt met overschot, levert aan het huis als dat nodig is.',
    r_no_plan: 'Nog geen planning: houdt het net op nul.', r_full: 'Accu is vol.', r_manual_charge: 'Laadt (handmatige modus).',
    r_hold: 'Houdt vast (handmatige modus).', r_mode_off: 'Accusturing staat uit.', r_soc_unknown: 'Lading accu onbekend: wacht.',
    c_not_connected: 'Geen auto aangesloten.', c_mode_off: 'Laden staat uit.', c_below_min_soc: 'Onder de minimale lading: laadt op vol vermogen.',
    c_full: 'Auto is vol.', c_solar: 'Laadt met zonne-overschot.', c_min_solar: 'Laadt met minimale stroom plus zonne-overschot.',
    c_target_reached: 'Doel bereikt.', c_normal: 'Laadt (normaal).', c_fast: 'Laadt op vol vermogen.',
    c_planned: 'Laadt nu: een gepland goedkoop moment.', c_waiting_for_cheap_slot: 'Wacht op een goedkoper moment.',
    s_idle: 'Inactief', s_waiting: 'Gepland', s_starting: 'Starten', s_running: 'Bezig', s_done: 'Klaar', s_uncertain: 'Onzeker',
    s_expired: 'Verlopen', s_failed: 'Mislukt', s_cancelled: 'Geannuleerd',
    m_auto: 'automatisch', m_zero_grid: 'nul op de meter', m_charge: 'laden', m_hold: 'vasthouden', m_off: 'uit',
    e_off: 'uit', e_solar: 'zon', e_min_solar: 'min + zon', e_normal: 'normaal', e_fast: 'snel', e_smart: 'slim',
    cheap_exp: 'goedkoop → duur',
  },
};

/* ------------------------------------------------------------------ colors (validated set, see README) */
const PALETTE = {
  light: { house: '#257de0', devices: '#f47230', battery: '#00b894', solar: '#f2a600',
           grid: '#e7e7e7', axis: '#c2c2c2', ink: '#191919', ink2: '#666666' },
  dark: { house: '#338ced', devices: '#e76624', battery: '#00a888', solar: '#d28e05',
          grid: '#303030', axis: '#474747', ink: '#efefef', ink2: '#9c9c9c' },
};
const PRICE_RAMP = { // neutral sequential ramp for the price strip: cheap (light) -> expensive (dark)
  light: ['#f2f2f2', '#d9d9d9', '#bdbdbd', '#969696', '#6e6e6e'],
  dark: ['#2b2b2b', '#404040', '#5c5c5c', '#808080', '#a8a8a8'],
};

/* ------------------------------------------------------------------ shared data store */
const Store = {
  data: {}, pending: {}, lastCreated: {}, listeners: new Set(),
  key(entryId) { return entryId || '_' },
  async fetch(hass, entryId) {
    const k = this.key(entryId);
    if (this.pending[k]) return this.pending[k];
    const msg = { type: 'homeems/plan' };
    if (entryId) msg.entry_id = entryId;
    this.pending[k] = hass.callWS(msg).then(d => { this.data[k] = d; this.emit(); return d; })
      .catch(e => { this.data[k] = { error: (e && (e.code || e.message)) || 'error' }; this.emit(); })
      .finally(() => { delete this.pending[k]; });
    return this.pending[k];
  },
  // Refetch when the plan sensor reports a new plan (cheap: compares one attribute).
  check(hass, entryId) {
    const k = this.key(entryId);
    const ent = Object.keys(hass.entities || {}).find(i => hass.entities[i].platform === 'homeems' && hass.entities[i].translation_key === 'plan');
    const created = ent && hass.states[ent] ? hass.states[ent].attributes.created + '|' + hass.states[ent].state : null;
    if (!this.data[k] || created !== this.lastCreated[k]) {
      this.lastCreated[k] = created;
      this.fetch(hass, entryId);
    }
  },
  emit() { for (const l of this.listeners) l(); },
};

/* ------------------------------------------------------------------ helpers */
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const sum = o => Object.values(o || {}).reduce((a, b) => a + b, 0);

function niceTicks(min, max, count = 4) {
  if (!(max > min)) { max = min + 1; }
  const raw = (max - min) / count, mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map(f => f * mag).find(s => s >= raw) || raw;
  const lo = Math.floor(min / step) * step, hi = Math.ceil(max / step) * step, out = [];
  for (let v = lo; v <= hi + step / 2; v += step) out.push(Math.round(v / step) * step);
  return out;
}

class Fmt {
  constructor(hass, data) {
    const lang = ((hass.locale && hass.locale.language) || hass.language || 'en').toLowerCase();
    this.t = I18N[lang.startsWith('nl') ? 'nl' : 'en'];
    this.locale = lang;
    this.tz = (hass.config && hass.config.time_zone) || undefined;
    this.cur = (data && data.currency) || (hass.config && hass.config.currency) || 'EUR';
    this._time = new Intl.DateTimeFormat(lang, { hour: '2-digit', minute: '2-digit', timeZone: this.tz });
    this._day = new Intl.DateTimeFormat(lang, { weekday: 'short', day: 'numeric', month: 'short', timeZone: this.tz });
    this._hour = new Intl.DateTimeFormat(lang, { hour: '2-digit', hourCycle: 'h23', timeZone: this.tz });
    this._money = new Intl.NumberFormat(lang, { style: 'currency', currency: this.cur, minimumFractionDigits: 2, maximumFractionDigits: 2 });
    this._price = new Intl.NumberFormat(lang, { style: 'currency', currency: this.cur, minimumFractionDigits: 3, maximumFractionDigits: 3 });
    this._n1 = new Intl.NumberFormat(lang, { maximumFractionDigits: 1 });
    this._n0 = new Intl.NumberFormat(lang, { maximumFractionDigits: 0 });
  }
  s(key, vars) { let s = this.t[key] ?? I18N.en[key] ?? key; for (const k in vars || {}) s = s.replace('{' + k + '}', vars[k]); return s; }
  time(ms) { return ms ? this._time.format(new Date(ms)) : '—'; }
  day(ms) { return this._day.format(new Date(ms)); }
  hour(ms) { return this._hour.format(new Date(ms)); }
  money(v) { return v == null ? '—' : this._money.format(v); }
  price(v) { return v == null ? '—' : this._price.format(v); }
  kw(w) { return w == null ? '—' : this._n1.format(w / 1000) + ' kW'; }
  watt(w) { return w == null ? '—' : Math.abs(w) >= 1000 ? this.kw(w) : this._n0.format(w) + ' W'; }
  pct(v) { return v == null ? '—' : this._n0.format(v) + '%'; }
  n1(v) { return v == null ? '—' : this._n1.format(v); }
  when(ms, now) { // "14:15" today, "ma 14:15" otherwise
    if (!ms) return '—';
    return this.day(ms) === this.day(now) ? this.time(ms) : this.day(ms) + ' ' + this.time(ms);
  }
}

const BASE_CSS = `
  :host{display:block}
  ha-card{padding:16px;overflow:hidden}
  .hdr{display:flex;align-items:baseline;justify-content:space-between;gap:8px;margin-bottom:8px}
  .title{font-size:1.15em;font-weight:500;color:var(--primary-text-color)}
  .sub{font-size:.85em;color:var(--secondary-text-color)}
  .chip{display:inline-flex;align-items:center;gap:6px;font-size:.8em;padding:2px 10px;border-radius:12px;
        background:var(--secondary-background-color,rgba(127,127,127,.1));color:var(--primary-text-color)}
  .dot{width:8px;height:8px;border-radius:50%;background:var(--secondary-text-color)}
  .dot.on{background:var(--success-color,#0aac23)} .dot.warn{background:var(--warning-color,#fbb315)}
  .msg{color:var(--secondary-text-color);padding:12px 0}
  .legend{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:.8em;color:var(--secondary-text-color);margin:4px 0}
  .legend span{display:inline-flex;align-items:center;gap:6px}
  .sw{width:10px;height:10px;border-radius:2px;display:inline-block}
  .swl{width:14px;height:0;border-top:2px solid;display:inline-block}
  .tip{position:absolute;pointer-events:none;z-index:2;background:var(--card-background-color,#fff);color:var(--primary-text-color);
       border:1px solid var(--divider-color,rgba(0,0,0,.12));border-radius:8px;padding:8px 10px;font-size:.8em;line-height:1.45;
       box-shadow:0 4px 12px rgba(0,0,0,.15);white-space:nowrap;display:none}
  .tip b{font-weight:500} .tip .k{color:var(--secondary-text-color)}
  .tip .row{display:flex;justify-content:space-between;gap:16px}
  .tip .sw{margin-right:6px}
  table{border-collapse:collapse;width:100%;font-size:.8em}
  th,td{padding:3px 6px;text-align:right;border-bottom:1px solid var(--divider-color,rgba(0,0,0,.08))}
  th:first-child,td:first-child{text-align:left}
  th{color:var(--secondary-text-color);font-weight:500}
  button.lnk{background:none;border:none;color:var(--primary-color);cursor:pointer;font:inherit;font-size:.85em;padding:0}
`;

class HomeEMSBase extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._onStore = () => this._render();
  }
  setConfig(config) { this._config = Object.assign({}, config || {}); this._render(); }
  set hass(h) {
    this._hass = h;
    Store.check(h, this._config && this._config.entry_id);
    this._render();
  }
  get hass() { return this._hass; }
  connectedCallback() {
    Store.listeners.add(this._onStore);
    // live values (price, grid, SOC) change between plans: refresh every 30 s while visible
    this._timer = setInterval(() => { if (this._hass) Store.fetch(this._hass, this._config && this._config.entry_id); }, 30000);
    if (!this._ro) {
      this._ro = new ResizeObserver(() => { const w = this.clientWidth; if (w && w !== this._w) { this._w = w; this._render(); } });
    }
    this._ro.observe(this);
  }
  disconnectedCallback() { Store.listeners.delete(this._onStore); clearInterval(this._timer); if (this._ro) this._ro.disconnect(); }
  get data() { return Store.data[Store.key(this._config && this._config.entry_id)]; }
  get dark() { return !!(this._hass && this._hass.themes && this._hass.themes.darkMode); }
  get pal() { return PALETTE[this.dark ? 'dark' : 'light']; }
  _render() {
    if (!this._hass || !this._config) return;
    const d = this.data, f = new Fmt(this._hass, d);
    let body;
    if (!d) body = `<div class="msg">${esc(f.s('no_data'))}</div>`;
    else if (d.error) body = `<div class="msg">${esc(f.s('not_found'))}</div>`;
    else body = this.body(d, f);
    this.shadowRoot.innerHTML = `<style>${BASE_CSS}${this.css || ''}</style><ha-card>${body}</ha-card>`;
    if (d && !d.error && this.afterRender) this.afterRender(d, f);
  }
  // true when an hour label at t would overlap the day label of the midnight before it
  _nearDay(t, X, f) {
    for (let k = 1; k <= 6; k++) {
      const m = t - k * 3600000;
      if (Number(f.hour(m)) === 0) return X(t) - X(m) < 8 + f.day(m).length * 6.2 + 10;
    }
    return false;
  }
  getCardSize() { return 4; }
}

/* ======================================================================= status card */
class HomeEMSStatusCard extends HomeEMSBase {
  static getStubConfig() { return {}; }
  get css() {
    return `
    .hero{font-size:1.05em;color:var(--primary-text-color);margin:6px 0 12px;line-height:1.4}
    .tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:8px;margin-bottom:12px}
    .tile{background:var(--secondary-background-color,rgba(127,127,127,.08));border-radius:10px;padding:8px 10px}
    .tile .k{font-size:.75em;color:var(--secondary-text-color)}
    .tile .v{font-size:1.35em;color:var(--primary-text-color);font-weight:500;line-height:1.3}
    .tile .x{font-size:.75em;color:var(--secondary-text-color)}
    .dev{display:grid;grid-template-columns:auto 1fr auto;gap:2px 10px;align-items:baseline;padding:8px 0;border-top:1px solid var(--divider-color,rgba(0,0,0,.08))}
    .dev .n{font-weight:500;color:var(--primary-text-color)} .dev .r{color:var(--primary-text-color);font-size:.9em}
    .dev .m{color:var(--secondary-text-color);font-size:.8em;text-align:right;white-space:nowrap}
    .dev .d{grid-column:2/4;color:var(--secondary-text-color);font-size:.8em}
    .bar{height:6px;border-radius:3px;background:var(--divider-color,rgba(127,127,127,.2));position:relative;margin-top:4px}
    .bar i{position:absolute;left:0;top:0;bottom:0;border-radius:3px}
    .bar b{position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--primary-text-color)}
    .next{margin:0;padding:0;list-style:none;font-size:.9em}
    .next li{display:flex;gap:10px;padding:2px 0;color:var(--primary-text-color)} .next .w{color:var(--secondary-text-color);min-width:84px}
    h4{margin:10px 0 4px;font-size:.8em;font-weight:500;color:var(--secondary-text-color);text-transform:uppercase;letter-spacing:.04em}`;
  }
  body(d, f) {
    const p = this.pal;
    const statusKey = d.status === 'shadow' ? 'shadow' : d.status === 'active' ? 'active' : d.status;
    const dotCls = d.status === 'active' ? 'on' : d.status === 'shadow' ? '' : 'warn';
    const hero = this._hero(d, f);
    const tiles = [];
    // price, with its rank among the next 24 h
    const day = d.slots.filter(s => s.e > d.now && s.s < d.now + 86400000).map(s => s.ip).filter(v => v != null).sort((a, b) => a - b);
    let rank = '';
    if (d.import_price != null && day.length > 4) {
      const below = day.filter(v => v < d.import_price - 1e-9).length / day.length;
      rank = below < 0.25 ? f.s('cheap') : below > 0.75 ? f.s('expensive') : f.s('normal');
      rank = f.s('rank', { q: rank });
    }
    tiles.push(this._tile(f.s('price_now'), f.price(d.import_price), rank));
    if (d.grid_w != null) tiles.push(this._tile(f.s('grid'), f.watt(Math.abs(d.grid_w)), d.grid_w >= 0 ? f.s('importing') : f.s('exporting')));
    if (d.free_current_a != null) tiles.push(this._tile(f.s('free'), f.n1(d.free_current_a) + ' A', ''));
    if (d.battery) tiles.push(this._tile(f.s('battery'), f.pct(d.battery.soc), d.battery.setpoint_w ? f.watt(d.battery.setpoint_w) : ''));
    tiles.push(this._tile(f.s('savings'), f.money(d.savings_total), ''));

    const devs = [];
    if (d.battery) {
      const b = d.battery;
      devs.push(`<div class="dev"><span class="sw" style="background:${p.battery}"></span><span class="n">${esc(b.name)}</span>
        <span class="m">${esc(f.s('m_' + b.mode))}</span>
        <span class="d">${esc(f.s('r_' + (b.reason || 'no_plan')))}${this._socBar(b.soc, b.min_soc, null, p.battery)}</span></div>`);
    }
    for (const c of d.chargers) {
      const extra = [];
      if (c.connected && c.needed_kwh > 0.05) extra.push(f.s('ev_need', { v: f.n1(c.needed_kwh) }));
      if (c.next_start && c.next_start > d.now) extra.push(f.s('ev_charge_at', { t: f.when(c.next_start, d.now) }));
      if (c.shortfall_kwh > 0.1) extra.push(f.s('ev_short', { v: f.n1(c.shortfall_kwh) }));
      const soc = c.soc != null ? f.pct(c.soc) + (c.soc_estimated ? ' (' + f.s('soc_est') + ')' : '') : '';
      devs.push(`<div class="dev"><span class="sw" style="background:${p.devices}"></span><span class="n">${esc(c.name)}</span>
        <span class="m">${esc(f.s('e_' + c.mode))}${c.current_a ? ' · ' + f.n1(c.current_a) + ' A' : ''}</span>
        <span class="d">${esc(f.s('c_' + (c.reason || 'mode_off')))} ${esc(extra.join(' · '))}
        ${c.soc != null ? `<div class="sub">${esc(soc)} · ${esc(f.s('target', { v: f.n1(c.target_soc) }))} · ${esc(f.s('departure'))} ${esc(f.time(c.departure))}</div>
        ${this._socBar(c.soc, null, c.target_soc, p.devices)}` : ''}</span></div>`);
    }
    for (const a of d.appliances) {
      const extra = [];
      if (a.status === 'waiting' && a.planned_start) extra.push(f.s('planned') + ' ' + f.when(a.planned_start, d.now));
      if (a.finish_by && ['waiting', 'starting', 'running'].includes(a.status)) extra.push(f.s('ready_by') + ' ' + f.when(a.finish_by, d.now));
      if (a.status === 'waiting' && a.planned_cost != null && a.cost_if_now != null)
        extra.push(f.s('cost_planned', { v: f.money(a.planned_cost) }) + ', ' + f.s('cost_now', { v: f.money(a.cost_if_now) }));
      devs.push(`<div class="dev"><span class="sw" style="background:${p.devices}"></span><span class="n">${esc(a.name)}</span>
        <span class="m">${esc(f.s('s_' + a.status))}</span><span class="d">${esc(extra.join(' · '))}</span></div>`);
    }
    const next = this._next(d, f);
    return `<div class="hdr"><span class="title">${esc(this._config.title || d.title || f.s('status_title'))}</span>
        <span class="chip"><span class="dot ${dotCls}"></span>${esc(f.s(statusKey))}</span></div>
      <div class="hero">${esc(hero)}</div>
      <div class="tiles">${tiles.join('')}</div>
      ${devs.join('')}
      <h4>${esc(f.s('next'))}</h4>
      ${next.length ? `<ul class="next">${next.map(n => `<li><span class="w">${esc(f.when(n.t, d.now))}</span><span>${esc(n.text)}</span></li>`).join('')}</ul>`
        : `<div class="sub">${esc(f.s('nothing_next'))}</div>`}`;
  }
  _hero(d, f) {
    if (!d.valid && d.status !== 'no_grid_measurement') return f.s('invalid') + (d.reason ? ' (' + d.reason + ')' : '');
    if (d.status === 'no_grid_measurement') return f.s('no_grid_measurement');
    if (d.battery) return f.s('r_' + (d.battery.reason || 'no_plan'));
    const ch = d.chargers.find(c => c.connected);
    if (ch) return f.s('c_' + (ch.reason || 'mode_off'));
    return f.s(d.status === 'active' ? 'active' : 'shadow');
  }
  _tile(k, v, x) { return `<div class="tile"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div><div class="x">${esc(x)}</div></div>`; }
  _socBar(soc, min, target, color) {
    if (soc == null) return '';
    return `<div class="bar"><i style="width:${Math.max(0, Math.min(100, soc))}%;background:${color}"></i>
      ${target != null ? `<b style="left:calc(${Math.min(100, target)}% - 1px)"></b>` : ''}
      ${min != null && min > 0 ? `<b style="left:calc(${min}% - 1px);opacity:.4"></b>` : ''}</div>`;
  }
  _next(d, f) {
    const out = [];
    if (d.battery) for (const w of d.battery.windows || []) if (w.e > d.now) out.push({ t: Math.max(w.s, d.now), text: `${d.battery.name}: ${f.s('a_charge_grid')} → ${f.time(w.e)} (${f.n1(w.kwh)} kWh)` });
    for (const c of d.chargers) if (c.next_start && c.next_start > d.now) out.push({ t: c.next_start, text: `${c.name}: ${f.s('ev_charge_at', { t: f.time(c.next_start) })}` });
    for (const a of d.appliances) if (a.status === 'waiting' && a.planned_start) out.push({ t: a.planned_start, text: `${a.name}: ${f.s('planned')}` });
    return out.sort((a, b) => a.t - b.t).slice(0, 5);
  }
  getCardSize() { return 6; }
}

/* ======================================================================= plan card (time series) */
class HomeEMSPlanCard extends HomeEMSBase {
  static getStubConfig() { return { hours: 24 }; }
  get css() { return `.wrap{position:relative} svg{display:block;width:100%;overflow:visible} .saves{font-size:.85em;color:var(--secondary-text-color);margin-top:6px}`; }
  _slots(d) {
    const hours = Number(this._config.hours) || 24;
    const until = d.now + hours * 3600000;
    return d.slots.filter(s => s.e > d.now - 900000 && s.s < until);
  }
  body(d, f) {
    const p = this.pal, slots = this._slots(d);
    const updated = d.created ? f.s('updated', { t: f.time(d.created) }) : f.s('invalid');
    const hasDev = slots.some(s => sum(s.loads) > 0), hasBat = slots.some(s => s.bat != null), hasSolar = slots.some(s => s.solar > 0);
    const legend = [
      `<span><i class="sw" style="background:${p.house}"></i>${esc(f.s('house'))}</span>`,
      hasDev ? `<span><i class="sw" style="background:${p.devices}"></i>${esc(f.s('devices'))}</span>` : '',
      hasBat ? `<span><i class="sw" style="background:${p.battery}"></i>${esc(f.s('battery_series'))}</span>` : '',
      hasSolar ? `<span><i class="swl" style="border-color:${p.solar}"></i>${esc(f.s('solar'))}</span>` : '',
    ].join('');
    const saves = d.battery && d.battery.cost != null && d.battery.cost_without != null && d.battery.cost_without - d.battery.cost > 0.005
      ? `<div class="saves">${esc(f.s('plan_saves', { v: f.money(d.battery.cost_without - d.battery.cost), h: Math.round((d.horizon_end - d.now) / 3600000) }))}</div>` : '';
    const table = this._table ? this._tableHtml(slots, d, f) : '';
    return `<div class="hdr"><span class="title">${esc(this._config.title || f.s('plan_title'))}</span>
        <span class="sub">${esc(updated)} · <button class="lnk" id="tbl">${esc(f.s(this._table ? 'chart' : 'table'))}</button></span></div>
      ${this._table ? table : `<div class="legend">
          <span><i class="swl" style="border-color:${p.ink}"></i>${esc(f.s('import_price'))}</span>
          <span><i class="swl" style="border-color:${p.ink2}"></i>${esc(f.s('export_price'))}</span>${legend}</div>
        <div class="wrap"><svg id="svg"></svg><div class="tip" id="tip"></div></div>${saves}`}`;
  }
  afterRender(d, f) {
    const btn = this.shadowRoot.getElementById('tbl');
    if (btn) btn.onclick = () => { this._table = !this._table; this._render(); };
    if (!this._table) this._draw(d, f);
  }
  _tableHtml(slots, d, f) {
    const rows = slots.map(s => `<tr><td>${esc(f.when(s.s, d.now))}</td><td>${f.price(s.ip)}</td><td>${f.price(s.ep)}</td>
      <td>${f.watt(s.house)}</td><td>${f.watt(sum(s.loads))}</td><td>${f.watt(s.solar)}</td><td>${f.watt(s.bat)}</td>
      <td>${s.action ? esc(f.s('a_' + s.action)) : ''}</td><td>${f.pct(s.soc)}</td><td>${f.watt(s.grid)}</td></tr>`).join('');
    return `<div style="max-height:420px;overflow:auto"><table><thead><tr><th>${esc(f.s('time'))}</th><th>${esc(f.s('import_price'))}</th>
      <th>${esc(f.s('export_price'))}</th><th>${esc(f.s('house'))}</th><th>${esc(f.s('devices'))}</th><th>${esc(f.s('solar'))}</th>
      <th>${esc(f.s('battery'))}</th><th></th><th>${esc(f.s('soc'))}</th><th>${esc(f.s('grid_flow'))}</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }
  _draw(d, f) {
    const svg = this.shadowRoot.getElementById('svg'), tip = this.shadowRoot.getElementById('tip');
    const slots = this._slots(d);
    if (!svg || !slots.length) return;
    const p = this.pal, W = Math.max(280, this.clientWidth - 32);
    const hasBat = slots.some(s => s.soc != null);
    const L = 48, R = 12, gap = 30, hP = 96, hW = 150, hS = hasBat ? 70 : 0, axisH = 20;
    const top = 18, yP0 = top, yW0 = yP0 + hP + gap, yS0 = yW0 + hW + gap, H = (hasBat ? yS0 + hS : yW0 + hW) + axisH;
    const x0 = slots[0].s, x1 = slots[slots.length - 1].e, iw = W - L - R;
    const X = t => L + (t - x0) / (x1 - x0) * iw;
    const parts = [];
    const hline = (y, x_a = L, x_b = W - R, c = p.grid) => `<line x1="${x_a}" x2="${x_b}" y1="${y}" y2="${y}" stroke="${c}" stroke-width="1" shape-rendering="crispEdges"/>`;
    const text = (x, y, s, anchor = 'end', c = p.ink2, extra = '') => `<text x="${x}" y="${y}" fill="${c}" font-size="11" text-anchor="${anchor}" ${extra}>${esc(s)}</text>`;

    // ---- price panel
    const prices = slots.flatMap(s => [s.ip, s.ep]).filter(v => v != null);
    const pt = niceTicks(Math.min(0, ...prices), Math.max(...prices), 3);
    const YP = v => yP0 + hP - (v - pt[0]) / (pt[pt.length - 1] - pt[0]) * hP;
    parts.push(text(0, yP0 - 10, f.s('price') + (f.cur === 'EUR' ? ' (ct/kWh)' : ' (/kWh)'), 'start', p.ink2, 'font-weight="500"'));
    for (const v of pt) { parts.push(hline(YP(v))); parts.push(text(L - 6, YP(v) + 4, (f.cur === 'EUR' ? f._n1.format(v * 100) : f.n1(v)))); }
    const step = key => { let dd = ''; for (const s of slots) if (s[key] != null) dd += `${dd ? 'L' : 'M'}${X(s.s)},${YP(s[key])}L${X(s.e)},${YP(s[key])}`; return dd; };
    parts.push(`<path d="${step('ep')}" fill="none" stroke="${p.ink2}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`);
    parts.push(`<path d="${step('ip')}" fill="none" stroke="${p.ink}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`);

    // ---- power panel (stacked columns; battery discharge below zero; solar as line)
    const pos = slots.map(s => (s.house || 0) + sum(s.loads) + Math.max(0, s.bat || 0));
    const neg = slots.map(s => Math.min(0, s.bat || 0));
    const wt = niceTicks(Math.min(0, ...neg) / 1000, Math.max(0.5, ...pos.map(v => v / 1000), ...slots.map(s => (s.solar || 0) / 1000)), 4);
    const YW = kw => yW0 + hW - (kw - wt[0]) / (wt[wt.length - 1] - wt[0]) * hW;
    parts.push(text(0, yW0 - 10, f.s('power'), 'start', p.ink2, 'font-weight="500"'));
    for (const v of wt) { parts.push(hline(YW(v), L, W - R, v === 0 ? p.axis : p.grid)); parts.push(text(L - 6, YW(v) + 4, f._n1.format(v) + ' kW')); }
    const slotW = iw / slots.length, bw = Math.max(1, Math.min(24, slotW - 2)), rad = Math.min(4, bw / 3);
    const col = (x, yBase, yEnd, color, roundEnd) => { // column from yBase to yEnd; round the data end only
      const h = Math.abs(yEnd - yBase);
      if (h < 0.5) return '';
      const yTop = Math.min(yBase, yEnd), up = yEnd < yBase, r = roundEnd ? Math.min(rad, h) : 0;
      if (!r) return `<rect x="${x}" y="${yTop}" width="${bw}" height="${h}" fill="${color}"/>`;
      return up
        ? `<path d="M${x},${yBase}V${yEnd + r}Q${x},${yEnd} ${x + r},${yEnd}H${x + bw - r}Q${x + bw},${yEnd} ${x + bw},${yEnd + r}V${yBase}Z" fill="${color}"/>`
        : `<path d="M${x},${yBase}V${yEnd - r}Q${x},${yEnd} ${x + r},${yEnd}H${x + bw - r}Q${x + bw},${yEnd} ${x + bw},${yEnd - r}V${yBase}Z" fill="${color}"/>`;
    };
    slots.forEach((s, i) => {
      const x = X(s.s) + (slotW - bw) / 2;
      const segs = [[s.house || 0, p.house], [sum(s.loads), p.devices], [Math.max(0, s.bat || 0), p.battery]].filter(g => g[0] > 0.5);
      let acc = 0;
      segs.forEach((g, j) => {
        const y0 = YW(acc / 1000) - (j ? 1 : 0), y1 = YW((acc + g[0]) / 1000) + (j < segs.length - 1 ? 1 : 0); // 2px surface gap
        parts.push(col(x, y0, Math.min(y0, y1), g[1], j === segs.length - 1));
        acc += g[0];
      });
      if (neg[i] < -0.5) parts.push(col(x, YW(0), YW(neg[i] / 1000), p.battery, true));
    });
    if (slots.some(s => s.solar > 0)) {
      let dd = '', area = '';
      slots.forEach((s, i) => { const xm = X(s.s) + slotW / 2, y = YW((s.solar || 0) / 1000); dd += `${i ? 'L' : 'M'}${xm},${y}`; });
      area = dd + `L${X(slots[slots.length - 1].s) + slotW / 2},${YW(0)}L${X(slots[0].s) + slotW / 2},${YW(0)}Z`;
      parts.push(`<path d="${area}" fill="${p.solar}" fill-opacity=".10" stroke="none"/>`);
      parts.push(`<path d="${dd}" fill="none" stroke="${p.solar}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`);
      let peak = 0; slots.forEach((s, i) => { if ((s.solar || 0) > (slots[peak].solar || 0)) peak = i; });
      parts.push(text(X(slots[peak].s) + slotW / 2, YW(slots[peak].solar / 1000) - 6, f.s('solar'), 'middle', p.ink2));
    }

    // ---- battery charge panel
    if (hasBat) {
      const YS = v => yS0 + hS - v / 100 * hS;
      parts.push(text(0, yS0 - 10, f.s('soc'), 'start', p.ink2, 'font-weight="500"'));
      for (const v of [0, 50, 100]) { parts.push(hline(YS(v))); parts.push(text(L - 6, YS(v) + 4, v + '%')); }
      if (d.battery && d.battery.min_soc > 0) { parts.push(hline(YS(d.battery.min_soc), L, W - R, p.axis)); parts.push(text(W - R, YS(d.battery.min_soc) - 3, f.s('min'), 'end')); }
      let dd = ''; slots.forEach(s => { if (s.soc != null) dd += `${dd ? 'L' : 'M'}${X(s.e)},${YS(s.soc)}`; });
      if (d.battery && d.battery.soc != null) dd = `M${X(Math.max(d.now, x0))},${YS(d.battery.soc)}` + dd.replace(/^M/, 'L');
      parts.push(`<path d="${dd}" fill="none" stroke="${p.battery}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`);
    }

    // ---- time axis: hours, day boundaries, now
    const yAxis = H - axisH + 14;
    const stepH = iw / ((x1 - x0) / 3600000) < 28 ? (iw / ((x1 - x0) / 3600000) < 14 ? 6 : 3) : 1;
    for (let t = Math.ceil(x0 / 3600000) * 3600000; t <= x1; t += 3600000) {
      const hr = Number(f.hour(t));
      if (hr === 0) {
        parts.push(`<line x1="${X(t)}" x2="${X(t)}" y1="${top}" y2="${H - axisH + 2}" stroke="${p.axis}" stroke-width="1"/>`);
        parts.push(text(X(t) + 4, yAxis, f.day(t), 'start', p.ink2, 'font-weight="500"'));
      } else if (hr % stepH === 0 && X(t) > L + 10 && X(t) < W - R - 10 && !this._nearDay(t, X, f) && Math.abs(X(t) - X(d.now)) > 24) parts.push(text(X(t), yAxis, f.hour(t), 'middle'));
    }
    if (d.now >= x0 && d.now <= x1) {
      parts.push(`<line x1="${X(d.now)}" x2="${X(d.now)}" y1="${top}" y2="${H - axisH + 2}" stroke="${p.ink}" stroke-width="1"/>`);
      parts.push(text(X(d.now), yAxis, f.s('now'), 'middle', p.ink, 'font-weight="500"'));
    }
    parts.push(`<line id="cross" x1="0" x2="0" y1="${top}" y2="${H - axisH + 2}" stroke="${p.ink2}" stroke-width="1" visibility="hidden"/>`);
    parts.push(`<rect id="hit" x="${L}" y="${top}" width="${iw}" height="${H - axisH - top}" fill="transparent"/>`);
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    svg.setAttribute('height', H);
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', f.s('plan_title'));
    svg.innerHTML = parts.join('');

    // ---- hover: crosshair + tooltip for the slot under the pointer
    const hit = svg.querySelector('#hit'), cross = svg.querySelector('#cross'), names = this._names(d);
    const show = ev => {
      const r = svg.getBoundingClientRect(), mx = (ev.clientX - r.left) * W / r.width;
      const i = Math.max(0, Math.min(slots.length - 1, Math.floor((mx - L) / slotW))), s = slots[i];
      const cx = X(s.s) + slotW / 2;
      cross.setAttribute('x1', cx); cross.setAttribute('x2', cx); cross.setAttribute('visibility', 'visible');
      const row = (k, v, c) => `<div class="row"><span class="k">${c ? `<i class="sw" style="background:${c}"></i>` : ''}${esc(k)}</span><b>${esc(v)}</b></div>`;
      const loads = Object.entries(s.loads || {}).map(([id, w]) => row(names[id] || id, f.watt(w), p.devices)).join('');
      tip.innerHTML = `<div><b>${esc(f.when(s.s, d.now))}–${esc(f.time(s.e))}</b></div>
        ${row(f.s('import_price'), f.price(s.ip))}${row(f.s('export_price'), f.price(s.ep))}
        ${row(f.s('house'), f.watt(s.house), p.house)}${loads}
        ${s.bat != null ? row(f.s('battery') + (s.action ? ' · ' + f.s('a_' + s.action) : ''), f.watt(s.bat), p.battery) : ''}
        ${s.solar ? row(f.s('solar'), f.watt(s.solar), p.solar) : ''}
        ${s.grid != null ? row(f.s('grid_flow'), f.watt(s.grid)) : ''}${s.soc != null ? row(f.s('soc'), f.pct(s.soc)) : ''}`;
      tip.style.display = 'block';
      const px = cx * r.width / W, tw = tip.offsetWidth;
      tip.style.left = (px + 12 + tw > r.width ? px - tw - 12 : px + 12) + 'px';
      tip.style.top = '8px';
    };
    hit.addEventListener('mousemove', show);
    hit.addEventListener('mouseleave', () => { tip.style.display = 'none'; cross.setAttribute('visibility', 'hidden'); });
  }
  _names(d) {
    const out = {};
    for (const c of d.chargers) out[c.id] = c.name;
    for (const a of d.appliances) out[a.id] = a.name;
    return out;
  }
  getCardSize() { return 7; }
}

/* ======================================================================= schedule card (rows per device) */
class HomeEMSScheduleCard extends HomeEMSBase {
  static getStubConfig() { return { hours: 24 }; }
  get css() { return `.wrap{position:relative} svg{display:block;width:100%}`; }
  body(d, f) {
    const p = this.pal, ramp = PRICE_RAMP[this.dark ? 'dark' : 'light'];
    return `<div class="hdr"><span class="title">${esc(this._config.title || f.s('schedule_title'))}</span>
      <span class="sub">${d.created ? esc(f.s('updated', { t: f.time(d.created) })) : ''}</span></div>
      <div class="legend"><span>${esc(f.s('price'))}: ${ramp.map(c => `<i class="sw" style="background:${c}"></i>`).join('')} ${esc(f.s('cheap_exp'))}</span>
        ${d.battery ? `<span><i class="sw" style="background:${p.battery}"></i>${esc(f.s('a_charge_grid'))} / ${esc(f.s('a_charge_solar'))}</span>
        <span><i class="sw" style="background:${p.battery};opacity:.35"></i>${esc(f.s('a_discharge'))}</span>` : ''}
        <span><i class="sw" style="background:${p.devices}"></i>${esc(f.s('devices'))}</span></div>
      <div class="wrap"><svg id="svg"></svg><div class="tip" id="tip"></div></div>`;
  }
  afterRender(d, f) {
    const svg = this.shadowRoot.getElementById('svg'), tip = this.shadowRoot.getElementById('tip');
    const hours = Number(this._config.hours) || 24, until = d.now + hours * 3600000;
    const slots = d.slots.filter(s => s.e > d.now - 900000 && s.s < until);
    if (!svg || !slots.length) return;
    const p = this.pal, ramp = PRICE_RAMP[this.dark ? 'dark' : 'light'];
    const W = Math.max(280, this.clientWidth - 32), labelW = Math.min(130, W * 0.28), R = 8, iw = W - labelW - R;
    const x0 = slots[0].s, x1 = slots[slots.length - 1].e, X = t => labelW + (Math.max(x0, Math.min(x1, t)) - x0) / (x1 - x0) * iw;
    const rows = [], items = [];
    const rowH = 30, barH = 18;
    // price strip
    const sorted = slots.map(s => s.ip).filter(v => v != null).sort((a, b) => a - b);
    const q = v => { const k = sorted.filter(x => x < v - 1e-9).length / Math.max(1, sorted.length); return Math.min(4, Math.floor(k * 5)); };
    rows.push({ label: f.s('price'), draw: y => slots.map(s => {
      const x = X(s.s), w = Math.max(1, X(s.e) - x - (slots.length > 60 ? 0 : 1));
      items.push({ x, w, y, h: barH, html: `<b>${esc(f.when(s.s, d.now))}–${esc(f.time(s.e))}</b><br>${esc(f.s('import_price'))}: ${esc(f.price(s.ip))}` });
      return `<rect x="${x}" y="${y + (rowH - barH) / 2}" width="${w}" height="${barH}" fill="${ramp[q(s.ip)]}"/>`;
    }).join('') });
    // battery actions, merged into runs
    if (d.battery) {
      const runs = [];
      for (const s of slots) {
        const a = s.action && s.action !== 'idle' ? s.action : null;
        const last = runs[runs.length - 1];
        if (last && last.a === a && last.e === s.s) { last.e = s.e; last.w.push(s.bat || 0); } else runs.push({ a, s: s.s, e: s.e, w: [s.bat || 0] });
      }
      rows.push({ label: d.battery.name, draw: y => runs.filter(r => r.a && r.a !== 'hold').map(r => {
        const x = X(r.s), w = Math.max(2, X(r.e) - x - 2), op = r.a === 'discharge' ? 0.35 : 1;
        const avg = r.w.reduce((a, b) => a + b, 0) / r.w.length;
        const label = r.a === 'charge_grid' ? '↑' : r.a === 'charge_solar' ? '☀' : '↓';
        items.push({ x, w, y, h: barH, html: `<b>${esc(d.battery.name)}: ${esc(f.s('a_' + r.a))}</b><br>${esc(f.when(r.s, d.now))}–${esc(f.time(r.e))} · ${esc(f.watt(avg))}` });
        return `<rect x="${x}" y="${y + (rowH - barH) / 2}" width="${w}" height="${barH}" rx="4" fill="${p.battery}" fill-opacity="${op}"/>`
          + (w > 18 ? `<text x="${x + w / 2}" y="${y + rowH / 2 + 4}" font-size="11" text-anchor="middle" fill="${p.ink}">${label}</text>` : '');
      }).join('') });
    }
    // chargers: planned charging, departure marker
    for (const c of d.chargers) {
      const runs = [];
      for (const s of slots) {
        const w = (s.loads || {})[c.id] || 0, last = runs[runs.length - 1];
        if (w <= 0) continue;
        if (last && last.e === s.s) { last.e = s.e; last.kwh += w * (s.e - s.s) / 3.6e9; } else runs.push({ s: s.s, e: s.e, kwh: w * (s.e - s.s) / 3.6e9 });
      }
      rows.push({ label: c.name, draw: y => runs.map(r => {
        const x = X(r.s), w = Math.max(2, X(r.e) - x - 2);
        items.push({ x, w, y, h: barH, html: `<b>${esc(c.name)}</b><br>${esc(f.when(r.s, d.now))}–${esc(f.time(r.e))} · ${esc(f.n1(r.kwh))} kWh` });
        return `<rect x="${x}" y="${y + (rowH - barH) / 2}" width="${w}" height="${barH}" rx="4" fill="${p.devices}"/>`;
      }).join('') + this._marker(X, x0, x1, c.departure, y, rowH, f.s('departure'), p) });
    }
    // appliances: planned run, ready-by marker
    for (const a of d.appliances) {
      const start = a.status === 'running' && a.started ? a.started : a.planned_start;
      rows.push({ label: a.name, draw: y => {
        let out = '';
        if (start && ['waiting', 'starting', 'running'].includes(a.status)) {
          const e = start + a.duration_s * 1000, x = X(start), w = Math.max(2, X(e) - x - 2);
          items.push({ x, w, y, h: barH, html: `<b>${esc(a.name)}: ${esc(f.s('s_' + a.status))}</b><br>${esc(f.when(start, d.now))}–${esc(f.time(e))} · ${esc(f.n1(a.energy_kwh))} kWh`
            + (a.planned_cost != null ? `<br>${esc(f.s('cost_planned', { v: f.money(a.planned_cost) }))}${a.cost_if_now != null ? ', ' + esc(f.s('cost_now', { v: f.money(a.cost_if_now) })) : ''}` : '') });
          out += `<rect x="${x}" y="${y + (rowH - barH) / 2}" width="${w}" height="${barH}" rx="4" fill="${p.devices}"/>`;
        }
        return out + this._marker(X, x0, x1, a.finish_by, y, rowH, f.s('ready_by'), p);
      } });
    }
    const axisH = 18, H = rows.length * rowH + axisH;
    const parts = [];
    rows.forEach((r, i) => {
      const y = i * rowH;
      parts.push(`<text x="0" y="${y + rowH / 2 + 4}" font-size="12" fill="${p.ink}">${esc(r.label.length > 18 ? r.label.slice(0, 17) + '…' : r.label)}</text>`);
      parts.push(`<line x1="${labelW}" x2="${W - R}" y1="${y + rowH - 0.5}" y2="${y + rowH - 0.5}" stroke="${p.grid}" stroke-width="1"/>`);
      parts.push(r.draw(y));
    });
    const stepH = iw / ((x1 - x0) / 3600000) < 28 ? (iw / ((x1 - x0) / 3600000) < 14 ? 6 : 3) : 1;
    for (let t = Math.ceil(x0 / 3600000) * 3600000; t <= x1; t += 3600000) {
      const hr = Number(f.hour(t));
      if (hr === 0) {
        parts.push(`<line x1="${X(t)}" x2="${X(t)}" y1="0" y2="${H - axisH}" stroke="${p.axis}" stroke-width="1"/>`);
        parts.push(`<text x="${X(t) + 4}" y="${H - 4}" font-size="11" fill="${p.ink2}" font-weight="500">${esc(f.day(t))}</text>`);
      } else if (hr % stepH === 0 && X(t) > labelW + 8 && X(t) < W - R - 8 && !this._nearDay(t, X, f)) parts.push(`<text x="${X(t)}" y="${H - 4}" font-size="11" text-anchor="middle" fill="${p.ink2}">${esc(f.hour(t))}</text>`);
    }
    if (d.now >= x0) parts.push(`<line x1="${X(d.now)}" x2="${X(d.now)}" y1="0" y2="${H - axisH}" stroke="${p.ink}" stroke-width="1"/>`);
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    svg.setAttribute('height', H);
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', f.s('schedule_title'));
    svg.innerHTML = parts.join('');
    svg.addEventListener('mousemove', ev => {
      const r = svg.getBoundingClientRect(), mx = (ev.clientX - r.left) * W / r.width, my = (ev.clientY - r.top) * H / r.height;
      const it = items.find(o => mx >= o.x - 3 && mx <= o.x + o.w + 3 && my >= o.y && my <= o.y + rowH);
      if (!it) { tip.style.display = 'none'; return; }
      tip.innerHTML = it.html; tip.style.display = 'block';
      const px = mx * r.width / W, tw = tip.offsetWidth;
      tip.style.left = (px + 12 + tw > r.width ? px - tw - 12 : px + 12) + 'px';
      tip.style.top = (it.y * r.height / H + rowH) + 'px';
    });
    svg.addEventListener('mouseleave', () => { tip.style.display = 'none'; });
  }
  _marker(X, x0, x1, t, y, rowH, label, p) {
    if (!t || t < x0 || t > x1) return '';
    const x = X(t);
    return `<line x1="${x}" x2="${x}" y1="${y + 3}" y2="${y + rowH - 3}" stroke="${p.ink}" stroke-width="2" stroke-linecap="round"/>`
      + `<text x="${x - 4}" y="${y + 11}" font-size="10" text-anchor="end" fill="${p.ink2}">${label}</text>`;
  }
  getCardSize() { return 4; }
}

/* ------------------------------------------------------------------ register */
const CARDS = [
  ['homeems-status-card', HomeEMSStatusCard, 'HomeEMS status', 'What HomeEMS does now, and why.'],
  ['homeems-plan-card', HomeEMSPlanCard, 'HomeEMS plan', 'Price, power and battery over the planning horizon.'],
  ['homeems-schedule-card', HomeEMSScheduleCard, 'HomeEMS schedule', 'When the battery, chargers and appliances are planned.'],
];
window.customCards = window.customCards || [];
for (const [tag, cls, name, description] of CARDS) {
  if (!customElements.get(tag)) {
    customElements.define(tag, cls);
    window.customCards.push({ type: tag, name, description, preview: true });
  }
}
window.__homeemsStore = Store; // for debugging
console.info(`%c HOMEEMS-CARDS %c v${VERSION} `, 'background:#191919;color:#fff', 'background:#00b894;color:#fff');
})();
