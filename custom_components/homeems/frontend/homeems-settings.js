/*!
 * homeems-settings — part of the HomeEMS integration for Home Assistant
 * The settings of HomeEMS in its own app: the same forms as Settings › Devices & services › HomeEMS (the
 * integration's own options and its devices), run through Home Assistant's own flows and drawn with its own
 * form fields, so every check, entity picker and translation is the integration's. One tab per part.
 * Opened from the gear in the HomeEMS panel; needs an administrator (Home Assistant's rule for settings).
 */
(() => {
'use strict';

const TEXT = {
  en: {
    title: 'Settings', general: 'General', devices: 'Devices', add: 'Add', add_t: 'Add a device', add_hint: 'Choose what to add. You can change everything later.',
    save: 'Save', next: 'Next', reset: 'Undo changes', del: 'Remove', del_q: 'Remove {n}? Its settings are removed too; this cannot be undone.',
    saved: 'Saved. HomeEMS goes on with the new settings.', added: 'Added.', removed: 'Removed.', loading: 'Loading…',
    err: 'Something went wrong: {e}', leave_q: 'Your changes are not saved. Go on without saving?', admin: 'Only an administrator can change the settings.',
    nohub: 'HomeEMS was not found.', again: 'Open again', aborted: 'Stopped: {r}', close: 'Back to HomeEMS',
    t_battery: 'Home battery', t_ev_charger: 'EV charger', t_vehicle: 'Car', t_appliance: 'Device', t_solar: 'Solar panels', t_profile: 'Profile',
    order: 'Solar surplus order', order_hint: 'Who gets the solar surplus first. Drag to change the order (or use the arrows): the top one takes what it can use, what is left goes to the next. Devices show here once "Use solar surplus" is on. Who goes first on a full grid connection is set apart, under "Full connection order".',
    gorder: 'Full connection order', gorder_hint: 'Who gets the room of the grid connection first when it is full: the home battery charging from the grid, or a car. Drag to change the order (or use the arrows). A car above the home battery charges first and the battery gets what is left; below it, the other way round. In the fast mode a car always comes first. The grid connection settings hold a switch that lets the battery wait when a car would miss its charging goal.',
    gorder_none: 'Add a home battery and an EV charger to set this order.', gorder_auto: 'Not set: this follows the solar surplus order (the home battery above every car there: the battery first here).',
    order_default: 'Back to the default', order_none: 'Nothing uses the solar surplus yet: a home battery, an EV charger, or a device with "Use solar surplus" on.',
    order_auto: 'Default order: cars with solar priority, the home battery, the other cars, then the devices.', order_saved: 'Saved. The new order counts right away.',
    up: 'Up', down: 'Down', drag: 'Drag to move', k_heating: 'Heating', k_cooling: 'Air conditioning', k_hot_water: 'Hot water', k_switched: 'Switched device',
  },
  nl: {
    title: 'Instellingen', general: 'Algemeen', devices: 'Apparaten', add: 'Toevoegen', add_t: 'Een apparaat toevoegen', add_hint: 'Kies wat je wilt toevoegen. Alles is later nog aan te passen.',
    save: 'Opslaan', next: 'Volgende', reset: 'Wijzigingen ongedaan maken', del: 'Verwijderen', del_q: '{n} verwijderen? De instellingen ervan gaan ook weg; dit kan niet ongedaan worden gemaakt.',
    saved: 'Opgeslagen. HomeEMS gaat verder met de nieuwe instellingen.', added: 'Toegevoegd.', removed: 'Verwijderd.', loading: 'Laden…',
    err: 'Er ging iets mis: {e}', leave_q: 'Je wijzigingen zijn niet opgeslagen. Doorgaan zonder op te slaan?', admin: 'Alleen een beheerder kan de instellingen wijzigen.',
    nohub: 'HomeEMS is niet gevonden.', again: 'Opnieuw openen', aborted: 'Gestopt: {r}', close: 'Terug naar HomeEMS',
    t_battery: 'Thuisbatterij', t_ev_charger: 'Laadpaal', t_vehicle: 'Auto', t_appliance: 'Apparaat', t_solar: 'Zonnepanelen', t_profile: 'Profiel',
    order: 'Volgorde zonne-overschot', order_hint: 'Wie het zonne-overschot het eerst krijgt. Sleep om de volgorde te wijzigen (of gebruik de pijltjes): de bovenste neemt wat hij kan gebruiken, wat overblijft gaat naar de volgende. Apparaten staan hier zodra "Zonne-overschot gebruiken" aan staat. Wie voorgaat als de aansluiting vol is, stel je apart in bij "Volgorde volle aansluiting".',
    gorder: 'Volgorde volle aansluiting', gorder_hint: 'Wie de ruimte van de aansluiting het eerst krijgt als die vol is: de thuisaccu die uit het net laadt, of een auto. Sleep om de volgorde te wijzigen (of gebruik de pijltjes). Een auto boven de thuisaccu laadt eerst en de accu krijgt wat overblijft; eronder andersom. In de modus Snel gaat een auto altijd voor. Bij de instellingen van de netaansluiting kun je kiezen of de accu wacht als een auto anders zijn laaddoel niet haalt.',
    gorder_none: 'Voeg een thuisaccu en een laadpaal toe om deze volgorde in te stellen.', gorder_auto: 'Niet ingesteld: dit volgt de volgorde van het zonne-overschot (staat de thuisaccu daar boven alle auto\'s, dan gaat hij hier voor).',
    order_default: 'Standaard herstellen', order_none: 'Nog niets gebruikt het zonne-overschot: een thuisaccu, een laadpaal of een apparaat met "Zonne-overschot gebruiken" aan.',
    order_auto: 'Standaardvolgorde: auto\'s met zonvoorrang, de thuisaccu, de andere auto\'s en dan de apparaten.', order_saved: 'Opgeslagen. De nieuwe volgorde geldt meteen.',
    up: 'Omhoog', down: 'Omlaag', drag: 'Sleep om te verplaatsen', k_heating: 'Verwarming', k_cooling: 'Airco', k_hot_water: 'Warm water', k_switched: 'Geschakeld apparaat',
  },
};
const DOMAIN = 'homeems';
// the integration's own options, in the order of its menu
const GENERAL = ['grid', 'meters', 'tariff_type', 'forecast', 'control', 'display'];
const TYPES = ['solar', 'battery', 'ev_charger', 'vehicle', 'appliance', 'profile'];
// steps after which more follow (the button says Next)
const MORE = new Set(['user', 'tariff_type', 'tariff_current', 'tariff_blocks']);
const ICON = {
  grid: 'M11 2h2v3h3l-1 4h-2v3h4l1 4h-5v6h-2v-6H6l1-4h4V9H9L8 5h3z',
  meters: 'M12 4a9 9 0 0 0-9 9c0 2.4.9 4.6 2.5 6.2l1.4-1.4A7 7 0 1 1 19 13c0 1.9-.8 3.7-2 5l1.4 1.4A9 9 0 0 0 12 4zm4.2 4.4-5 5a1.5 1.5 0 1 0 2.1 2.1l3.6-6.4z',
  tariff_type: 'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm1 15.9V19h-2v-1.1c-1.6-.3-3-1.3-3.1-3.1h1.9c.1 1 .8 1.7 2.2 1.7 1.5 0 1.9-.8 1.9-1.3 0-.7-.4-1.3-2.2-1.7-2.1-.5-3.5-1.4-3.5-3.1 0-1.5 1.2-2.5 2.8-2.8V6h2v1.1c1.7.4 2.5 1.7 2.6 3h-1.9c-.1-1-.6-1.6-2-1.6-1.3 0-2.1.6-2.1 1.4 0 .7.6 1.2 2.2 1.6 1.6.4 3.5 1.1 3.5 3.2 0 1.6-1.2 2.5-2.7 2.8z',
  forecast: 'M3 17h2v-4H3zm4 0h2V9H7zm4 0h2v-6h-2zm4 0h2V5h-2zm4 0h2v-9h-2zM3 19h18v2H3z',
  control: 'M3 17v2h6v-2zm0-12v2h10V5zm10 16v-2h8v-2h-8v-2h-2v6zM7 9v2H3v2h4v2h2V9zm14 4v-2H11v2zm-6-4h2V7h4V5h-4V3h-2z',
  display: 'M21 3H3a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5v2h8v-2h5a2 2 0 0 0 2-2V5a2 2 0 0 0-2-2zm0 14H3V5h18z',
  solar: 'M3.5 13h17l-2 8h-13zm2.3 2-.8 4h3.2l.4-4zm4.8 0-.3 4h3.4l-.3-4zm4.8 0 .4 4H19l-.8-4zM11 1h2v3h-2zm7.4 2.2 1.4 1.4-2.1 2.1-1.4-1.4zM5.6 3.2 7.7 5.3 6.3 6.7 4.2 4.6zM12 6a4 4 0 0 1 4 4v1H8v-1a4 4 0 0 1 4-4z',
  battery: 'M16 4h-2V2h-4v2H8a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2zm-3 14h-2v-3H9l4-7v4h2z',
  ev_charger: 'M5 3h8a2 2 0 0 1 2 2v6h1a2 2 0 0 1 2 2v4a1 1 0 0 0 2 0V9l-2-2 1.4-1.4L22 8.2V17a3 3 0 0 1-6 0v-4h-1v8H3V5a2 2 0 0 1 2-2zm1 3v5h6V6zm3 7-2 4h2v3l2-4H9z',
  vehicle: 'M5 11l1.6-4.2A2 2 0 0 1 8.5 5.5h7a2 2 0 0 1 1.9 1.3L19 11a2 2 0 0 1 1.5 2v3.5a1 1 0 0 1-1 1H19a2 2 0 0 1-4 0H9a2 2 0 0 1-4 0h-.5a1 1 0 0 1-1-1V13A2 2 0 0 1 5 11zm2.2-.2h9.6l-1.1-3a.8.8 0 0 0-.7-.5H9a.8.8 0 0 0-.7.5z',
  appliance: 'M18 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2zM8 4a1 1 0 1 1 0 2 1 1 0 0 1 0-2zm4 16a6 6 0 1 1 0-12 6 6 0 0 1 0 12zm-2.8-3.2a4 4 0 0 0 5.6 0z',
  profile: 'M12 2 1 9l11 7 9-5.7V17h2V9zM5 13.2V17c0 1.7 3.1 4 7 4s7-2.3 7-4v-3.8l-7 4.5z',
  add: 'M19 13h-6v6h-2v-6H5v-2h6V5h2v6h6z',
  order: 'M3 13h2v-2H3zm0 4h2v-2H3zm0-8h2V7H3zm4 4h14v-2H7zm0 4h14v-2H7zM7 7v2h14V7z',
};
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const svg = p => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${p}"/></svg>`;

// what the form starts with: the values the flow suggests or defaults (sections nested, as Home Assistant sends them back)
function initialData(schema) {
  const out = {};
  for (const f of schema || []) {
    if (f.type === 'expandable') { out[f.name] = initialData(f.schema); continue; }
    const sv = f.description && f.description.suggested_value;
    if (sv !== undefined && sv !== null) out[f.name] = sv;
    else if (f.default !== undefined) out[f.name] = f.default;
  }
  return out;
}
// which section each field sits in (field names are unique within a form)
function sectionsOf(schema) {
  const m = {};
  for (const f of schema || []) if (f.type === 'expandable') for (const g of f.schema || []) m[g.name] = f.name;
  return m;
}

// Every form shows only what does something with the choices made in it and with what is set up. What is hidden keeps its
// value (it comes back with the choice), and a field the server has a remark on always shows.
//
// RULES: per form (a step of the general settings, or the type of a device) the fields that do not always apply, each
// with when it does. ``v``: the values of the form, sections flattened; ``c``: what is set up: ``has(type)`` a device of
// that type, and ``phases``, ``fast`` (a fast grid meter), ``v2x`` (a charger that gives back), ``thermal`` (heating,
// cooling or hot water). A field that holds a value of its own is not hidden for another field it could replace.
const domain = e => String(e || '').split('.')[0];
const some = (...x) => x.some(y => Array.isArray(y) ? y.length : y);
const isSelect = e => /select$/.test(domain(e));
const exportRules = v => ({
  export_fixed_price: () => v.export_mode === 'fixed' || v.export_mode === 'entity', // next to a sensor: when it has no price
  export_below_import: () => v.export_mode === 'import_minus',
  export_adjust: () => v.export_mode === 'market', export_include_vat: () => v.export_mode === 'market',
  export_entities: () => v.export_mode === 'entity', export_value_key: () => v.export_mode === 'entity',
  net_metering_end: () => !!v.net_metering,
});
const priceRules = v => ({ markup_pct: () => !v.price_all_in, markup_fixed: () => !v.price_all_in, energy_tax: () => !v.price_all_in });
const RULES = {
  grid: (v, c) => ({
    negative_price_loads: () => c.has('appliance') || c.has('ev_charger'),
    car_goal_first: () => c.has('battery') && c.has('ev_charger'),
  }),
  meters: (v, c) => ({
    grid_fast_invert: () => !!v.grid_fast_power_entity,
    grid_fast_delay_s: () => some(v.grid_fast_power_entity, v.phase_current_fast_entities),
    phase_estimate: () => c.phases > 1 && !some(v.phase_current_entities, v.phase_current_fast_entities),
  }),
  tariff_current: v => ({ price_history_days: () => v.price_forecast === 'history', ...priceRules(v) }),
  tariff_blocks: priceRules,
  tariff_export: exportRules, tariff_fixed: exportRules, tariff_day_night: exportRules, tariff_periods: exportRules,
  forecast: v => ({ house_entity: () => v.house_source === 'sensor' }),
  control: (v, c) => {
    const bat = () => c.has('battery');
    return { pi_kp: bat, pi_ki: bat, pi_max_step_w_per_s: bat, pi_target_w: bat, pi_deadband_w: bat, settle_s: bat,
      pi_fast_step_w: () => bat() && c.fast, economic_gate: bat, terminal_factor: bat };
  },
  display: (v, c) => ({ display_solar: () => c.has('solar'), display_battery: () => c.has('battery') }),
  solar: v => {
    const n = ['solar_forecast_entries', 'solar_forecast_entities', 'solar_models'].reduce((k, x) => k + (v[x] || []).length, 0);
    const pv = !!v.solar_power_entity, src = () => pv || n > 0, model = () => some(v.solar_models), lim = () => v.pv_limit_on !== false;
    return { solar_forecast_entries: src, solar_forecast_entities: src, solar_models: src,
      solar_kwp: model, solar_tilt: model, solar_azimuth: model, solar_planes: model,
      solar_combine: () => n > 1, solar_scale: () => n > 0, solar_learn: () => n > 0,
      pv_limit_entity: lim, pv_limit_switch_entity: () => lim() && !!v.pv_limit_entity, pv_peak_w: () => lim() && !!v.pv_limit_entity,
      solar_delay_s: () => pv, solar_fast_power_entity: () => pv, solar_fast_delay_s: () => pv && !!v.solar_fast_power_entity };
  },
  battery: v => {
    const dir = () => v.control_type === 'number_direction', care = () => !!v.care_mode, trade = () => !!v.allow_export;
    const mode = () => !!v.mode_entity, fast = () => !!v.battery_fast_power_entity;
    const two = some(v.charge_power_entity, v.discharge_power_entity), priced = Number(v.battery_price) > 0;
    return { care_min_soc: care, care_max_soc: care, grid_guard_a: () => !!v.grid_guard,
      trade_min_margin: trade, trade_reserve_soc: trade, trade_max_export_w: trade,
      battery_power_invert: () => !!v.battery_power_entity, battery_delay_s: () => some(v.battery_power_entity, two),
      battery_fast_invert: fast, battery_fast_delay_s: fast,
      charge_power_entity: () => !v.battery_power_entity || two, discharge_power_entity: () => !v.battery_power_entity || two,
      energy_source: () => some(v.battery_power_entity, two, v.ac_power_entity, v.battery_fast_power_entity, v.charge_energy_entity, v.discharge_energy_entity),
      setpoint_invert: () => !dir(), direction_entity: dir, direction_charge_option: dir, direction_discharge_option: dir, discharge_setpoint_entity: dir,
      mode_option: mode, stop_option: mode, mode_restore_s: () => mode() && !!v.mode_option, stall_kick_option: () => mode() && !!v.mode_option,
      battery_cycles: () => priced, wear_cost: () => !(priced && Number(v.battery_cycles) > 0) };
  },
  ev_charger: (v, c) => {
    const meter = () => some(v.charger_power_entity, v.charger_energy_entity), cal = () => some(v.ev_calendar, v.ev_calendar_url);
    const sun = () => c.has('solar') && !!v.ev_surplus_notify, sw = () => !!v.phase_switch_entity;
    const words = () => sw() && !/^(switch|input_boolean)$/.test(domain(v.phase_switch_entity)), give = () => (v.v2x_mode || 'off') !== 'off';
    const out = { charger_phase: () => Number(v.charger_phases) < c.phases || sw(),
      energy_source: meter, charger_house_exclude: meter,
      ev_plug_reminder_time: () => !!v.ev_plug_reminder, ev_plug_reminder_people: () => !!v.ev_plug_reminder || sun(),
      ev_surplus_notify: () => c.has('solar'), ev_surplus_notify_w: sun, ev_surplus_notify_kwh: sun,
      ev_calendar_filter: cal, ev_calendar_lead_min: cal, ev_calendar_distance: cal, ev_trip_reserve_km: cal,
      ev_calendar_route: () => cal() && !!v.ev_calendar_distance, ev_calendar_geocode: () => cal() && !!v.ev_calendar_distance,
      enable_on_option: () => isSelect(v.enable_entity), enable_off_option: () => isSelect(v.enable_entity),
      connected_states: () => !!v.connected_entity && (domain(v.connected_entity) !== 'binary_sensor' || some(v.connected_states)),
      phase_switch_entity: () => Number(v.charger_phases) > 1 || sw(), phase_option_one: words, phase_option_many: words, phase_interval_min: sw,
      v2x_option_discharge: () => give() && !!v.v2x_option_entity, v2x_option_charge: () => give() && !!v.v2x_option_entity };
    for (const k of ['v2x_setpoint_entity', 'v2x_setpoint_invert', 'v2x_option_entity', 'v2x_power_entity', 'v2x_max_w', 'v2x_min_soc', 'v2x_margin', 'v2x_wear_cost', 'v2x_efficiency']) out[k] = give;
    return out;
  },
  vehicle: v => ({ vehicle_tag: () => some(v.vehicle_tag_entity, v.vehicle_tag), vehicle_v2x_min_soc: () => !!v.vehicle_v2x }),
  profile: (v, c) => {
    const bat = () => c.has('battery'), ev = () => c.has('ev_charger');
    return { profile_battery_mode: bat, profile_reserve_soc: bat, profile_trading: bat, profile_solar_value: () => c.has('solar'),
      profile_ev_mode: ev, profile_ev_target_soc: ev, profile_no_v2x: () => c.v2x, profile_setback: () => c.thermal,
      profile_trigger_states: () => !!v.profile_trigger };
  },
  appliance: (v, c, inForm) => {
    const out = {
      hvac_on_mode: () => domain(v.control_entity) === 'climate',
      energy_source: () => some(v.power_entity, v.energy_entity),
      running_threshold_w: () => !!v.power_entity, protected: () => c.has('battery'),
    };
    if (inForm.has('surplus_only')) {
      const thermal = inForm.has('comfort_temperature'), sun = !!v.surplus_only, uses = () => sun || !!v.use_solar_surplus;
      const sw = inForm.has('flex_control') ? v.flex_control === 'switch' : true; // switched on and off (else: gets a setpoint)
      const daily = !sun && Number(v.daily_hours) > 0 && sw; // a number of hours a day in the cheapest hours
      const levels = () => !sun && !(thermal && daily); // the setpoint follows the price
      Object.assign(out, {
        comfort_temperature: () => !sun, comfort_entity: () => !sun,
        cheap_share_pct: levels, boost_offset: levels, expensive_share_pct: levels,
        eco_offset: () => levels() && Number(v.expensive_share_pct) > 0,
        use_solar_surplus: () => !sun, surplus_temperature: () => uses() && !(thermal && daily),
        surplus_threshold_w: uses, surplus_delay_s: uses, battery_bridge_w: () => uses() && c.has('battery'),
        daily_hours: () => !sun && sw, ready_by_time: () => daily,
        hysteresis: () => sw && !(thermal && daily), min_on_min: () => sw, min_off_min: () => sw,
        setpoint_interval_min: () => !sw && !sun,
      });
    }
    if (inForm.has('actuator')) Object.assign(out, {
      start_entity: () => v.actuator !== 'none',
      ready_states: () => !!v.ready_entity, running_states: () => !!v.state_entity,
      switch_off_after_run: () => v.actuator === 'switch',
    });
    return out;
  },
};
// what is set up, from the devices and what the integration tells; not told: everything may apply
function setup(subs, told) {
  const types = new Set((subs || []).map(x => x.subentry_type));
  return { has: t => types.has(t), phases: 3, fast: true, v2x: true, thermal: true, ...(told || {}) };
}
function shown(form, schema, data, errors, c) {
  const v = {}, inForm = new Set();
  for (const f of schema || []) for (const g of f.type === 'expandable' ? f.schema || [] : [f]) {
    inForm.add(g.name);
    v[g.name] = f.type === 'expandable' ? ((data || {})[f.name] || {})[g.name] : (data || {})[g.name];
  }
  const rules = RULES[form] ? RULES[form](v, c, inForm) : {};
  const on = g => (errors && errors[g.name]) || !rules[g.name] || rules[g.name]();
  return (schema || []).map(f => f.type === 'expandable' ? { ...f, schema: (f.schema || []).filter(on) } : f)
    .filter(f => f.type === 'expandable' ? f.schema.length : on(f));
}

class HomeEMSSettings extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._subs = [];
    this._sel = 'g:grid';
    this._flow = null; // {kind: 'options'|'sub', type, sub, id, step, schema, data, start, errors, placeholders, last}
    this._msg = null;
  }
  set hass(h) {
    const first = !this._hass;
    this._hass = h;
    if (this._form) this._form.hass = h;
    if (first) this._start();
    else if (this._lang !== this.lang) { this._lang = this.lang; this._loc = null; this._loadText().then(() => this._render()); }
  }
  get hass() { return this._hass; }
  set entryId(v) { this._entryId = v; }
  connectedCallback() { if (this._hass && !this._busy && !this._flow) this._open(this._sel); }
  disconnectedCallback() { this._abort(); }
  get lang() {
    const h = this._hass || {}, l = (h.locale && h.locale.language) || h.language || 'en';
    return String(l).toLowerCase().startsWith('nl') ? 'nl' : 'en';
  }
  t(k, v) {
    let s = (TEXT[this.lang] || TEXT.en)[k] ?? TEXT.en[k] ?? k;
    if (v) for (const [a, b] of Object.entries(v)) s = s.split(`{${a}}`).join(String(b));
    return s;
  }
  // a text of the integration (its translations), or '' when it has none
  L(key, ph) {
    if (!this._loc) return '';
    const s = this._loc(`component.${DOMAIN}.${key}`, ph || {});
    return s && !s.startsWith('component.') ? s : '';
  }
  get dirty() {
    if ((this._sel === 'order' || this._sel === 'gorder') && this._order) return this._order.keys.join(',') !== this._order.start;
    return !!(this._flow && this._flow.schema && JSON.stringify(this._flow.data) !== this._flow.start);
  }

  async _loadText() {
    const h = this._hass;
    if (!h || !h.loadBackendTranslation) { this._loc = h && h.localize; return; }
    let loc = h.localize;
    for (const cat of ['options', 'config_subentries', 'selector', 'config']) {
      try { loc = (await h.loadBackendTranslation(cat, DOMAIN)) || loc; } catch (e) { /* the names show instead */ }
    }
    this._loc = loc;
  }
  async _start() {
    this._lang = this.lang;
    if (!this._hass.user || !this._hass.user.is_admin) { this._fatal = this.t('admin'); this._render(); return; }
    this._busy = true; this._render();
    try {
      if (!this._entryId) {
        const entries = await this._hass.callWS({ type: 'config_entries/get', domain: DOMAIN });
        this._entryId = entries && entries[0] && entries[0].entry_id;
      }
      if (!this._entryId) { this._fatal = this.t('nohub'); this._busy = false; this._render(); return; }
      await Promise.all([this._loadText(), this._loadSubs()]);
    } catch (e) { this._fatal = this.t('err', { e: this._why(e) }); this._busy = false; this._render(); return; }
    this._busy = false;
    await this._open(this._sel);
  }
  async _loadSubs() {
    const list = await this._hass.callWS({ type: 'config_entries/subentries/list', entry_id: this._entryId });
    this._subs = (list || []).slice().sort((a, b) => TYPES.indexOf(a.subentry_type) - TYPES.indexOf(b.subentry_type) || String(a.title).localeCompare(String(b.title)));
  }
  // what is set up (see RULES), asked with each form: saving may have changed it; while the integration reloads the last
  // answer holds, and one that does not know the question: everything shows
  async _tell() { try { this._told = await this._ws('settings_context'); } catch (e) { /* kept */ } }
  _why(e) { return (e && (e.body && (e.body.message || e.body.error) || e.message || e.error)) || String(e); }
  _api(method, path, body) { return this._hass.callApi(method, path, body); }
  _base(f) { return f.kind === 'options' ? 'config/config_entries/options/flow' : 'config/config_entries/subentries/flow'; }

  // leave the flow that is open (Home Assistant keeps it until it is finished or stopped)
  _abort() {
    const f = this._flow;
    this._flow = null; this._form = null;
    if (f && f.id && this._hass) this._api('DELETE', `${this._base(f)}/${f.id}`).catch(() => {});
  }
  _pick(sel) {
    if (sel === this._sel && this._flow) return;
    if (this.dirty && !window.confirm(this.t('leave_q'))) return;
    this._msg = null;
    this._open(sel);
  }
  // Home Assistant loads its form element when a page first needs it: opened directly, this page asks for it
  async _needForm() {
    if (customElements.get('ha-form') || !window.loadCardHelpers) return;
    try {
      const h = await window.loadCardHelpers(), c = await h.createCardElement({ type: 'entities', entities: [] });
      if (c && c.constructor.getConfigElement) await c.constructor.getConfigElement();
    } catch (e) { /* the form shows once Home Assistant has it */ }
  }
  async _open(sel) {
    this._abort();
    this._sel = sel;
    if (sel === 'add') { this._render(); return; }
    if (sel === 'order' || sel === 'gorder') { await this._openOrder(); return; }
    const [kind, arg, extra] = sel.split(':');
    const flow = kind === 'g' ? { kind: 'options', target: arg } : kind === 'new' ? { kind: 'sub', type: arg } : { kind: 'sub', sub: arg, type: extra };
    this._flow = flow;
    this._busy = true; this._render();
    try {
      await Promise.all([this._needForm(), this._tell()]);
      let r;
      if (flow.kind === 'options') {
        r = await this._api('POST', this._base(flow), { handler: this._entryId, show_advanced_options: true });
        if (r.type === 'menu' && flow.target) { flow.id = r.flow_id; r = await this._api('POST', `${this._base(flow)}/${r.flow_id}`, { next_step_id: flow.target }); }
      } else {
        const body = { handler: [this._entryId, flow.type], show_advanced_options: true };
        if (flow.sub) body.subentry_id = flow.sub;
        r = await this._api('POST', this._base(flow), body);
      }
      if (this._flow !== flow) { this._api('DELETE', `${this._base(flow)}/${r.flow_id}`).catch(() => {}); return; } // picked another meanwhile
      this._result(r);
    } catch (e) {
      if (this._flow !== flow) return;
      this._flow = null;
      this._msg = { bad: true, text: this.t('err', { e: this._why(e) }) };
    }
    this._busy = false;
    this._render();
  }
  _result(r) {
    const f = this._flow;
    f.id = r.flow_id || f.id;
    if (r.type === 'form') {
      Object.assign(f, { step: r.step_id, schema: r.data_schema || [], errors: r.errors || {}, placeholders: r.description_placeholders || {}, last: r.last_step });
      if (!f.keep) { f.data = initialData(f.schema); f.start = JSON.stringify(f.data); }
      f.keep = false;
      this._form = null;
      return;
    }
    if (r.type === 'menu') {
      Object.assign(f, { step: r.step_id, schema: null, menu: r.menu_options || [], placeholders: r.description_placeholders || {} });
      return;
    }
    // finished: saved (create_entry, or the update-and-abort of a device), or stopped
    f.id = null;
    const done = r.type === 'create_entry' || (r.type === 'abort' && /successful$/.test(r.reason || ''));
    if (done) {
      this._msg = { text: f.kind === 'sub' && !f.sub ? this.t('added') : this.t('saved') };
      this._after(f);
    } else {
      const why = this.L(f.kind === 'options' ? `options.abort.${r.reason}` : `config_subentries.${f.type}.abort.${r.reason}`, r.description_placeholders) || r.reason;
      this._msg = { bad: true, text: this.t('aborted', { r: why }) };
      this._flow = null;
    }
  }
  // after saving: the list of devices read again, and the same part opened again with what is saved now
  async _after(f) {
    const before = new Set(this._subs.map(s => s.subentry_id));
    try { await this._loadSubs(); } catch (e) { /* the old list stays */ }
    let sel = this._sel;
    if (f.kind === 'sub' && !f.sub) {
      const added = this._subs.find(s => !before.has(s.subentry_id));
      sel = added ? `s:${added.subentry_id}:${added.subentry_type}` : 'add';
    }
    const msg = this._msg;
    // the integration reloads with the new settings: a moment before the form is read again
    setTimeout(async () => { if (this._sel === this._selAtSave) { await this._open(sel); this._msg = msg; this._render(); } }, 900);
    this._selAtSave = this._sel;
    this._flow = null;
    this._render();
  }
  async _submit() {
    const f = this._flow;
    if (!f || !f.id || this._busy) return;
    this._busy = true; this._msg = null; this._render();
    try {
      const r = await this._api('POST', `${this._base(f)}/${f.id}`, f.data || {});
      if (this._flow !== f) return;
      const same = r.type === 'form' && r.step_id === f.step;
      f.keep = same; // errors on the same step: keep what was typed
      this._result(r);
      if (same && Object.keys(f.errors || {}).length) this._msg = null;
    } catch (e) {
      if (this._flow !== f) return;
      this._msg = { bad: true, text: this.t('err', { e: this._why(e) }) };
      // Home Assistant restarted meanwhile and no longer knows this form: a new one, with what was typed in it
      if (e && (e.status_code === 404 || e.status === 404)) {
        const data = f.data, sel = this._sel, step = f.step;
        this._flow = null; this._busy = false;
        await this._open(sel);
        const n = this._flow;
        if (n && n.step === step) { n.data = data; this._form = null; }
        this._msg = { bad: true, text: this.t('again') };
        this._render();
        return;
      }
    }
    this._busy = false;
    this._render();
    if (this._flow && this._flow.errors && Object.keys(this._flow.errors).length) {
      const err = this.shadowRoot.querySelector('.form');
      if (err) err.scrollIntoView({ block: 'start', behavior: 'smooth' });
    }
  }
  async _menu(step) {
    const f = this._flow;
    if (!f || !f.id) return;
    this._busy = true; this._render();
    try { this._result(await this._api('POST', `${this._base(f)}/${f.id}`, { next_step_id: step })); } catch (e) { this._msg = { bad: true, text: this.t('err', { e: this._why(e) }) }; }
    this._busy = false; this._render();
  }
  async _delete() {
    const f = this._flow, s = f && this._subs.find(x => x.subentry_id === f.sub);
    if (!s || !window.confirm(this.t('del_q', { n: s.title }))) return;
    this._busy = true; this._render();
    try {
      this._abort();
      await this._hass.callWS({ type: 'config_entries/subentries/delete', entry_id: this._entryId, subentry_id: s.subentry_id });
      await this._loadSubs();
      this._busy = false;
      await this._open('g:grid');
      this._msg = { text: this.t('removed') };
    } catch (e) { this._msg = { bad: true, text: this.t('err', { e: this._why(e) }) }; this._busy = false; }
    this._render();
  }

  // the integration's texts for the open step
  _prefix(f) { return f.kind === 'options' ? `options.step.${f.step}` : `config_subentries.${f.type}.step.${f.step}`; }
  _typeName(type) { return this.L(`config_subentries.${type}.entry_type`) || this.t('t_' + type); }
  _generalName(step) { return this.L(`options.step.init.menu_options.${step}`) || this.L(`options.step.${step}.title`) || step; }

  // the order of the solar surplus: read from HomeEMS, saved with its own command (no reload needed)
  _ws(type, extra) { return this._hass.callWS(Object.assign({ type: `${DOMAIN}/${type}` }, this._entryId ? { entry_id: this._entryId } : {}, extra || {})); }
  _setOrder(info) {
    const items = info.order || [];
    this._order = { items, keys: items.map(i => i.key), start: items.map(i => i.key).join(','), custom: !!info.custom };
  }
  async _openOrder() {
    this._order = null; this._busy = true; this._render();
    try { this._setOrder(await this._ws(this._sel === 'gorder' ? 'grid_order' : 'surplus_order')); } catch (e) { this._msg = { bad: true, text: this.t('err', { e: this._why(e) }) }; }
    this._busy = false; this._render();
  }
  async _saveOrder(reset) {
    if (!this._order || this._busy) return;
    this._busy = true; this._msg = null; this._render();
    try {
      this._setOrder(await this._ws(this._sel === 'gorder' ? 'grid_order_set' : 'surplus_order_set', { order: reset ? null : this._order.keys }));
      this._msg = { text: this.t('order_saved') };
    } catch (e) { this._msg = { bad: true, text: this.t('err', { e: this._why(e) }) }; }
    this._busy = false; this._render();
  }
  _move(key, by) {
    const k = this._order.keys, i = k.indexOf(key), j = i + by;
    if (i < 0 || j < 0 || j >= k.length) return;
    [k[i], k[j]] = [k[j], k[i]];
    this._render();
    const b = this.shadowRoot.querySelector(`.row[data-key="${key}"] [data-mv="${by}"]`);
    if (b && !b.disabled) b.focus();
  }
  _orderPane() {
    const o = this._order;
    // the same list for both orders: the solar surplus ('order') and the full connection ('gorder')
    const T = k => this.t((this._sel === 'gorder' ? 'g' : '') + k);
    if (!o) return `<h2>${esc(T('order'))}</h2><p class="desc">${esc(this.t('loading'))}</p>`;
    const by = Object.fromEntries(o.items.map(i => [i.key, i]));
    const kind = i => i.kind === 'battery' ? this.t('t_battery') : i.kind === 'ev_charger' ? this.t('t_ev_charger') : this.t('k_' + i.kind);
    const icon = i => ICON[i.kind] || (i.kind === 'battery' ? ICON.battery : ICON.appliance);
    const n = o.keys.length;
    const rows = o.keys.map((k, idx) => { const i = by[k] || { key: k, name: k, kind: '' }; return `<li class="row" data-key="${esc(k)}">
        <span class="hd" title="${esc(this.t('drag'))}" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M9 4a2 2 0 1 1 0 4 2 2 0 0 1 0-4zm6 0a2 2 0 1 1 0 4 2 2 0 0 1 0-4zM9 10a2 2 0 1 1 0 4 2 2 0 0 1 0-4zm6 0a2 2 0 1 1 0 4 2 2 0 0 1 0-4zM9 16a2 2 0 1 1 0 4 2 2 0 0 1 0-4zm6 0a2 2 0 1 1 0 4 2 2 0 0 1 0-4z"/></svg></span>
        <span class="no">${idx + 1}</span><span class="ic">${svg(icon(i))}</span>
        <span class="nm"><b>${esc(i.name)}</b><small>${esc(kind(i))}</small></span>
        <button class="mv" data-mv="-1" aria-label="${esc(this.t('up') + ': ' + i.name)}"${idx === 0 ? ' disabled' : ''}><svg viewBox="0 0 24 24"><path d="M7.4 15.4 12 10.8l4.6 4.6L18 14l-6-6-6 6z"/></svg></button>
        <button class="mv" data-mv="1" aria-label="${esc(this.t('down') + ': ' + i.name)}"${idx === n - 1 ? ' disabled' : ''}><svg viewBox="0 0 24 24"><path d="M7.4 8.6 12 13.2l4.6-4.6L18 10l-6 6-6-6z"/></svg></button>
      </li>`; }).join('');
    const none = this._sel === 'gorder' ? n < 2 : !n;
    return `<h2>${esc(T('order'))}</h2><p class="desc">${esc(T('order_hint'))}</p>
      ${!none ? `<ol class="ord">${rows}</ol>${o.custom ? '' : `<p class="desc sm">${esc(T('order_auto'))}</p>`}` : `<p class="desc">${esc(T('order_none'))}</p>`}
      ${!none ? `<div class="acts"><button class="btn ghost" data-act="odefault"${o.custom ? '' : ' disabled'}>${esc(this.t('order_default'))}</button><span class="sp"></span>
        <button class="btn ghost" data-act="oreset"${this.dirty ? '' : ' disabled'}>${esc(this.t('reset'))}</button>
        <button class="btn pri" data-act="osave"${this.dirty && !this._busy ? '' : ' disabled'}>${esc(this.t('save'))}</button></div>` : ''}`;
  }
  // dragging a row by its handle (mouse, pen and touch alike): the row moves past the middle of its neighbours
  _wireOrder() {
    const list = this.shadowRoot.querySelector('.ord');
    if (!list) return;
    list.querySelectorAll('[data-mv]').forEach(b => b.addEventListener('click', () => this._move(b.closest('.row').dataset.key, Number(b.dataset.mv))));
    list.querySelectorAll('.hd').forEach(h => h.addEventListener('pointerdown', ev => {
      if (ev.button !== undefined && ev.button > 0) return;
      const row = h.closest('.row');
      ev.preventDefault();
      try { h.setPointerCapture(ev.pointerId); } catch (e) { /* the window still hears it */ }
      row.classList.add('drag'); list.classList.add('dragging');
      const y0 = ev.clientY, top0 = row.offsetTop;
      const place = () => (row.style.transform = `translateY(${this._dragY - y0 - (row.offsetTop - top0)}px)`);
      const move = e => {
        this._dragY = e.clientY;
        // past the middle of a neighbour: it changes places (as often as needed for a fast move)
        for (let n = 0; n < 50; n++) {
          const prev = row.previousElementSibling, next = row.nextElementSibling;
          if (prev && e.clientY < prev.getBoundingClientRect().top + prev.offsetHeight / 2) list.insertBefore(row, prev);
          else if (next && e.clientY > next.getBoundingClientRect().top + next.offsetHeight / 2) list.insertBefore(next, row);
          else break;
        }
        place();
      };
      const up = () => {
        window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up);
        this._order.keys = [...list.querySelectorAll('.row')].map(r => r.dataset.key);
        this._render();
      };
      this._dragY = ev.clientY;
      window.addEventListener('pointermove', move); window.addEventListener('pointerup', up); window.addEventListener('pointercancel', up);
    }));
  }
  _nav() {
    const item = (sel, icon, label, sub) => `<button class="it${this._sel === sel || (sel !== 'add' && this._sel.startsWith(sel + ':')) ? ' on' : ''}" data-sel="${esc(sel)}">
      <span class="ic">${svg(ICON[icon] || ICON.appliance)}</span><span class="nm">${esc(label)}${sub ? `<small>${esc(sub)}</small>` : ''}</span></button>`;
    const gen = GENERAL.map(s => item('g:' + s, s, this._generalName(s))).join('') + item('order', 'order', this.t('order')) + item('gorder', 'order', this.t('gorder'));
    const devs = this._subs.map(s => item(`s:${s.subentry_id}:${s.subentry_type}`, s.subentry_type, s.title, this._typeName(s.subentry_type))).join('');
    return `<nav class="side"><div class="grp">${esc(this.t('general'))}</div>${gen}
      <div class="grp">${esc(this.t('devices'))}</div>${devs}${item('add', 'add', this.t('add'))}</nav>`;
  }
  _pane() {
    if (this._sel === 'order' || this._sel === 'gorder') return this._orderPane();
    if (this._sel === 'add') {
      // one of each kind for solar and battery: not offered again once there
      const one = new Set(['solar']), have = new Set(this._subs.map(s => s.subentry_type));
      return `<h2>${esc(this.t('add_t'))}</h2><p class="desc">${esc(this.t('add_hint'))}</p>
        <div class="types">${TYPES.filter(t => !(one.has(t) && have.has(t))).map(t => `<button class="ty" data-sel="new:${t}"><span class="ic">${svg(ICON[t])}</span>${esc(this._typeName(t))}</button>`).join('')}</div>`;
    }
    const f = this._flow;
    if (!f) return this._msg ? '' : `<p class="desc">${esc(this.t('loading'))}</p>`;
    if (!f.step) return `<p class="desc">${esc(this.t('loading'))}</p>`;
    const p = this._prefix(f), ph = f.placeholders;
    const sub = f.sub && this._subs.find(s => s.subentry_id === f.sub);
    const title = sub ? sub.title : (f.kind === 'options' ? (this.L(`${p}.title`) || this._generalName(f.step)) : (this.L(`${p}.title`) || this._typeName(f.type)));
    const desc = this.L(`${p}.description`, ph);
    let body;
    if (f.menu && !f.schema) {
      body = `<div class="types">${f.menu.map(o => `<button class="ty" data-menu="${esc(o)}">${esc(this.L(`${p}.menu_options.${o}`) || o)}</button>`).join('')}</div>`;
    } else {
      const next = f.last === false || (f.last == null && MORE.has(f.step));
      body = `<div class="form"></div>
        <div class="acts">
          ${sub ? `<button class="btn del" data-act="del">${esc(this.t('del'))}</button>` : ''}
          <span class="sp"></span>
          <button class="btn ghost" data-act="reset"${this.dirty ? '' : ' disabled'}>${esc(this.t('reset'))}</button>
          <button class="btn pri" data-act="save"${this._busy ? ' disabled' : ''}>${esc(this.t(next ? 'next' : 'save'))}</button>
        </div>`;
    }
    return `<h2>${sub ? `<span class="ic">${svg(ICON[f.type] || ICON.appliance)}</span>` : ''}${esc(title)}${sub ? `<small>${esc(this._typeName(f.type))}</small>` : ''}</h2>
      ${f.kind === 'options' && f.step !== f.target && f.step !== 'init' ? `<div class="stp">${esc(this.L(`${p}.title`) || f.step)}</div>` : ''}
      ${desc ? `<div class="desc md"></div>` : ''}${body}`;
  }
  _render() {
    const root = this.shadowRoot;
    const keepScroll = root.querySelector('.pane') ? root.querySelector('.pane').scrollTop : 0;
    const keepSide = root.querySelector('.side') ? root.querySelector('.side').scrollLeft : 0;
    if (this._fatal) {
      root.innerHTML = `<style>${CSS}</style><div class="wrap"><div class="card msg bad">${esc(this._fatal)}</div></div>`;
      return;
    }
    root.innerHTML = `<style>${CSS}</style><div class="wrap">
      <div class="lay">${this._nav()}<section class="card pane">
        ${this._msg ? `<div class="msg${this._msg.bad ? ' bad' : ' ok'}" role="status">${esc(this._msg.text)}</div>` : ''}
        ${this._busy ? '<div class="prog"><i></i></div>' : ''}
        ${this._pane()}
      </section></div></div>`;
    root.querySelectorAll('[data-sel]').forEach(b => b.addEventListener('click', () => this._pick(b.dataset.sel)));
    root.querySelectorAll('[data-menu]').forEach(b => b.addEventListener('click', () => this._menu(b.dataset.menu)));
    root.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', () => {
      const a = b.dataset.act;
      if (a === 'save') this._submit();
      else if (a === 'del') this._delete();
      else if (a === 'reset') { const f = this._flow; if (f) { f.data = JSON.parse(f.start); this._form = null; this._render(); } }
      else if (a === 'osave') this._saveOrder(false);
      else if (a === 'odefault') this._saveOrder(true);
      else if (a === 'oreset') { this._order.keys = this._order.start.split(','); this._render(); }
    }));
    this._wireOrder();
    const f = this._flow;
    const md = root.querySelector('.desc.md');
    if (md && f) {
      const text = this.L(`${this._prefix(f)}.description`, f.placeholders);
      if (customElements.get('ha-markdown')) { const m = document.createElement('ha-markdown'); m.breaks = true; m.content = text; md.appendChild(m); }
      else md.textContent = text;
    }
    const host = root.querySelector('.form');
    if (host && f && f.schema) host.appendChild(this._makeForm(f));
    const pane = root.querySelector('.pane');
    if (pane) pane.scrollTop = keepScroll;
    // narrow: the tabs scroll sideways; the chosen one stays in view
    const side = root.querySelector('.side'), on = root.querySelector('.it.on');
    if (side) {
      side.scrollLeft = keepSide;
      if (on && side.scrollWidth > side.clientWidth + 1) {
        const l = on.offsetLeft - side.offsetLeft, r = l + on.offsetWidth;
        if (l < side.scrollLeft || r > side.scrollLeft + side.clientWidth) side.scrollLeft = Math.max(0, l - (side.clientWidth - on.offsetWidth) / 2);
      }
    }
  }
  _makeForm(f) {
    if (this._form && this._form._flow === f) { this._form.data = f.data; this._form.error = f.errors; this._form._fit(); return this._form; }
    const form = document.createElement('ha-form');
    const p = this._prefix(f), secs = sectionsOf(f.schema);
    const errBase = f.kind === 'options' ? 'options.error' : `config_subentries.${f.type}.error`;
    form._flow = f;
    form.hass = this._hass;
    const names = s => JSON.stringify(s.map(x => [x.name, (x.schema || []).map(y => y.name)]));
    const fit = () => { // only when the fields change: a new schema draws the form again
      const s = shown(f.kind === 'options' ? f.step : f.type, f.schema, f.data, f.errors, setup(this._subs, this._told)), k = names(s);
      if (k !== form._shown) { form._shown = k; form.schema = s; }
    };
    form._fit = fit;
    fit();
    form.data = f.data;
    form.error = f.errors;
    form.disabled = false;
    form.computeLabel = (s) => {
      if (s.type === 'expandable') return this.L(`${p}.sections.${s.name}.name`) || s.name;
      const sec = secs[s.name];
      return (sec && this.L(`${p}.sections.${sec}.data.${s.name}`)) || this.L(`${p}.data.${s.name}`) || s.name;
    };
    form.computeHelper = (s) => {
      if (s.type === 'expandable') return this.L(`${p}.sections.${s.name}.description`);
      const sec = secs[s.name];
      return (sec && this.L(`${p}.sections.${sec}.data_description.${s.name}`)) || this.L(`${p}.data_description.${s.name}`);
    };
    form.computeError = (err) => this.L(`${errBase}.${err}`, f.placeholders) || err;
    form.localizeValue = (key) => this.L(`selector.${key}`);
    form.addEventListener('value-changed', ev => {
      f.data = ev.detail.value;
      form.data = f.data;
      fit();
      const reset = this.shadowRoot.querySelector('[data-act=reset]');
      if (reset) reset.disabled = !this.dirty;
    });
    this._form = form;
    return form;
  }
}

const CSS = `
  :host{display:block}
  .wrap{max-width:1200px;margin:0 auto}
  .lay{display:grid;grid-template-columns:260px minmax(0,1fr);gap:16px;align-items:start}
  .card{background:var(--ha-card-background,var(--card-background-color,#fff));border-radius:var(--ha-card-border-radius,16px);
    border:var(--ha-card-border-width,1px) solid var(--ha-card-border-color,var(--divider-color,rgba(127,127,127,.2)));box-shadow:var(--ha-card-box-shadow,none)}
  .side{position:sticky;top:12px;display:flex;flex-direction:column;gap:2px;padding:8px;
    background:var(--ha-card-background,var(--card-background-color,#fff));border-radius:var(--ha-card-border-radius,16px);
    border:var(--ha-card-border-width,1px) solid var(--ha-card-border-color,var(--divider-color,rgba(127,127,127,.2)))}
  .grp{font-size:11.5px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--secondary-text-color);padding:12px 10px 4px}
  .grp:first-child{padding-top:4px}
  .it{display:flex;align-items:center;gap:10px;width:100%;border:0;background:none;color:var(--primary-text-color);font:inherit;font-size:14.5px;
    text-align:left;padding:8px 10px;border-radius:10px;cursor:pointer;min-height:40px}
  .it:hover{background:var(--secondary-background-color,rgba(127,127,127,.1))}
  .it.on{background:rgba(var(--rgb-primary-color,3,169,244),.14);color:var(--primary-color);font-weight:600}
  .it .nm{display:flex;flex-direction:column;min-width:0}
  .it .nm small{font-size:12px;font-weight:400;color:var(--secondary-text-color)}
  .it .nm,.it .nm small{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .ic{display:inline-flex;flex:none}
  .ic svg{width:20px;height:20px;fill:currentColor}
  .it .ic{width:32px;height:32px;border-radius:9px;align-items:center;justify-content:center;background:var(--secondary-background-color,rgba(127,127,127,.12))}
  .it.on .ic{background:rgba(var(--rgb-primary-color,3,169,244),.18)}
  .pane{padding:20px 24px 24px;min-height:300px;position:relative}
  h2{display:flex;align-items:center;gap:10px;margin:0 0 6px;font-size:20px;font-weight:600;color:var(--primary-text-color);flex-wrap:wrap}
  h2 small{font-size:13px;font-weight:500;color:var(--secondary-text-color);background:var(--secondary-background-color,rgba(127,127,127,.12));padding:2px 9px;border-radius:999px}
  .stp{font-size:13px;font-weight:600;color:var(--primary-color);margin:-2px 0 6px}
  .desc{color:var(--secondary-text-color);font-size:14px;line-height:1.5;margin:0 0 14px}
  .form{margin-top:8px}
  .acts{display:flex;align-items:center;gap:10px;margin-top:20px;padding-top:16px;border-top:1px solid var(--divider-color,rgba(127,127,127,.2));flex-wrap:wrap}
  .acts .sp{flex:1}
  .btn{font:inherit;font-size:14px;font-weight:600;border-radius:999px;padding:9px 18px;cursor:pointer;border:0}
  .btn.pri{background:var(--primary-color);color:var(--text-primary-color,#fff)}
  .btn.ghost{background:none;color:var(--primary-color)} .btn.ghost[disabled]{color:var(--disabled-text-color,#999);cursor:default}
  .btn.del{background:none;color:var(--error-color,#db4437);padding-left:4px}
  .btn[disabled]{opacity:.6;cursor:default}
  .ord{list-style:none;margin:8px 0 0;padding:0;display:flex;flex-direction:column;gap:8px}
  .row{display:flex;align-items:center;gap:10px;padding:8px 8px 8px 4px;border-radius:12px;background:var(--secondary-background-color,rgba(127,127,127,.1));
    border:1px solid transparent;position:relative}
  .row.drag{z-index:2;border-color:var(--primary-color);box-shadow:0 6px 20px rgba(0,0,0,.25);background:var(--ha-card-background,var(--card-background-color,#fff))}
  .ord.dragging .row:not(.drag){transition:transform .12s}
  .hd{display:flex;align-items:center;justify-content:center;width:32px;height:40px;cursor:grab;touch-action:none;color:var(--secondary-text-color);flex:none}
  .row.drag .hd{cursor:grabbing}
  .hd svg{width:20px;height:20px;fill:currentColor}
  .row .no{width:22px;height:22px;border-radius:999px;background:var(--primary-color);color:var(--text-primary-color,#fff);font-size:12px;font-weight:700;
    display:flex;align-items:center;justify-content:center;flex:none}
  .row .ic{color:var(--primary-color)}
  .row .nm{flex:1;min-width:0;display:flex;flex-direction:column}
  .row .nm b{font-weight:600;color:var(--primary-text-color);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .row .nm small{font-size:12.5px;color:var(--secondary-text-color)}
  .mv{border:0;background:none;color:var(--primary-text-color);width:36px;height:36px;border-radius:999px;cursor:pointer;display:flex;align-items:center;justify-content:center;flex:none}
  .mv:hover:not([disabled]){background:rgba(127,127,127,.15)} .mv[disabled]{opacity:.3;cursor:default}
  .mv svg{width:22px;height:22px;fill:currentColor}
  .desc.sm{font-size:13px;margin-top:10px}
  .types{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:10px;margin-top:8px}
  .ty{display:flex;align-items:center;gap:10px;font:inherit;font-size:14.5px;font-weight:600;color:var(--primary-text-color);text-align:left;
    background:var(--secondary-background-color,rgba(127,127,127,.1));border:1px solid transparent;border-radius:12px;padding:14px;cursor:pointer}
  .ty:hover{border-color:var(--primary-color)}
  .ty .ic{color:var(--primary-color)}
  .msg{border-radius:10px;padding:10px 14px;margin:0 0 14px;font-size:14px}
  .msg.ok{background:rgba(52,199,89,.14);color:var(--primary-text-color)}
  .msg.bad{background:rgba(219,68,55,.14);color:var(--primary-text-color)}
  .wrap>.msg{margin:0}
  .prog{position:absolute;left:0;right:0;top:0;height:3px;overflow:hidden;border-radius:16px 16px 0 0}
  .prog i{position:absolute;inset:0;width:40%;background:var(--primary-color);animation:prog 1.1s ease-in-out infinite}
  @keyframes prog{from{transform:translateX(-100%)}to{transform:translateX(250%)}}
  @media (prefers-reduced-motion:reduce){.prog i{animation:none;width:100%;opacity:.5}}
  @media (max-width:860px){
    .lay{grid-template-columns:minmax(0,1fr);gap:12px}
    .side{position:relative;top:0;flex-direction:row;overflow-x:auto;gap:6px;padding:6px;scrollbar-width:none}
    .side::-webkit-scrollbar{display:none}
    .grp{display:none}
    .it{width:auto;flex:none;padding:6px 12px 6px 6px;min-height:36px;border-radius:999px}
    .it .ic{width:26px;height:26px;border-radius:999px} .it .ic svg{width:16px;height:16px}
    .it .nm small{display:none}
    .pane{padding:16px}
  }
`;

if (!customElements.get('homeems-settings')) customElements.define('homeems-settings', HomeEMSSettings);
window.__homeemsSettings = { initialData, sectionsOf, shown, setup, RULES };
})();
