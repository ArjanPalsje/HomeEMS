// HomeEMS: settings as something to look at and to drag, with the values to type next to it. Used by the settings page
// (as a part of Home Assistant's form) and by the charger tab. Without this file the same fields show as plain fields.
(() => {
'use strict';
const TEXT = {
  en: {
    hint: 'Drag a point, or type the values.', reset: 'Default curve', h: 'h',
    curve: 'How long the charging goes on, for each shortfall of solar power', short: 'Shortfall', stop: 'Stops after', on: 'charges on', off: 'stops', at: '{w} short: stops after {s}', now: 'now', now_stop: 'Now {w} short: stops in {s}', now_battery: 'Now {w} short: the battery gets the sun in {s}', now_ok: 'Now: enough sun', now_off: 'Now: not charging on the sun',
    never: 'never used', use: 'in use', pays: 'only when it pays', full: 'never charged', empty: 'too empty', refill: 'refills', enough: 'enough', keep: 'for the house', sell: 'may be sold', over: 'above the lowest state of charge',
    goal: 'charges up to the target', extra: 'extra only', hard: 'never', pause: 'pause', range: 'HomeEMS chooses in here', high: 'never', cold: 'never', stay: 'stays in here', wish: 'set',
    night: 'low', day: 'normal', nowe: 'Weekends: low all day.', cheap: 'cheap: extra', dear: 'expensive: economical', price: 'example of a day: price', temp: 'temperature', hours: 'about {h} hours a day',
    n: 'N', e: 'E', s: 'S', w: 'W', flat: 'flat', up: 'upright', dirs: 'north,northeast,east,southeast,south,southwest,west,northwest', weigh: 'How heavily each past day counts (as a start; HomeEMS tunes it further)', yest: 'yesterday', ago: '{n} days ago', same: 'same weekday', recent: 'last 7 days', times: '{n}×',
  },
  nl: {
    hint: 'Versleep een punt, of typ de waarden.', reset: 'Standaardcurve', h: 'u',
    curve: 'Hoe lang het laden doorgaat, per tekort aan zonnestroom', short: 'Tekort', stop: 'Stopt na', on: 'laadt door', off: 'stopt', at: '{w} tekort: stopt na {s}', now: 'nu', now_stop: 'Nu {w} tekort: stopt over {s}', now_battery: 'Nu {w} tekort: de accu krijgt de zon over {s}', now_ok: 'Nu: genoeg zon', now_off: 'Nu: laadt niet op de zon',
    never: 'nooit gebruikt', use: 'in gebruik', pays: 'alleen als het loont', full: 'nooit geladen', empty: 'te leeg', refill: 'laadt bij', enough: 'genoeg', keep: 'voor het huis', sell: 'mag verkocht worden', over: 'boven de laagste laadtoestand',
    goal: 'laadt tot het doel', extra: 'alleen extra', hard: 'nooit', pause: 'pauze', range: 'HomeEMS kiest hierbinnen', high: 'nooit', cold: 'nooit', stay: 'blijft hierbinnen', wish: 'ingesteld',
    night: 'dal', day: 'normaal', nowe: 'Weekend: de hele dag dal.', cheap: 'goedkoop: extra', dear: 'duur: zuinig', price: 'voorbeeld van een dag: prijs', temp: 'temperatuur', hours: 'ongeveer {h} uur per dag',
    n: 'N', e: 'O', s: 'Z', w: 'W', flat: 'plat', up: 'rechtop', dirs: 'noord,noordoost,oost,zuidoost,zuid,zuidwest,west,noordwest', weigh: 'Hoe zwaar elke dag meetelt (als begin; HomeEMS stelt het zelf verder bij)', yest: 'gisteren', ago: '{n} dagen terug', same: 'zelfde weekdag', recent: 'laatste 7 dagen', times: '{n}×',
  },
};
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const near = (v, k) => Math.round(Math.round(v / k) * k * 1e6) / 1e6;
const f1 = v => (Math.round(v * 10) / 10).toFixed(1);
const line = pts => pts.map(([x, y], i) => `${i ? 'L' : 'M'}${f1(x)},${f1(y)}`).join('');
const txt = (x, y, s, a = 'start', c = 'ax') => `<text class="${c}" x="${f1(x)}" y="${f1(y)}" text-anchor="${a}">${esc(s)}</text>`;
const rect = (x, y, w, h, c, r = 0) => w > 0 ? `<rect class="${c}" x="${f1(x)}" y="${f1(y)}" width="${f1(w)}" height="${f1(h)}" rx="${r}"/>` : '';
const secs = (s, h) => { s = Math.round(s); return s >= 3600 ? `${Math.floor(s / 3600)} ${h}` + (s % 3600 >= 60 ? ` ${Math.floor(s % 3600 / 60)} min` : '') : s < 60 ? `${s} s` : `${Math.floor(s / 60)} min` + (s % 60 ? ` ${s % 60} s` : ''); };

// ---- the curve of too little sun (Hybrid)
const CURVE = [[50, 600], [100, 200], [300, 60], [800, 20]], CURVE_W = [5, 5000], CURVE_S = [5, 3600];
const curveKeys = i => [`ev_sun_short_w_${i + 1}`, `ev_sun_short_s_${i + 1}`];
const curvePoints = v => CURVE.map((p, i) => curveKeys(i).map((k, j) => Number((v || {})[k]) > 0 ? Number(v[k]) : p[j]));
const sorted = p => [...p].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
// as the control follows it (core/ev.py bridge_s): straight between the points on two logarithmic scales
function curveAt(w, points) {
  const p = sorted(points);
  if (w <= p[0][0]) return p[0][1];
  for (let i = 1; i < p.length; i++) if (w <= p[i][0]) {
    const [a, b] = [p[i - 1], p[i]];
    return b[0] <= a[0] ? b[1] : Math.exp(Math.log(a[1]) + Math.log(w / a[0]) / Math.log(b[0] / a[0]) * Math.log(b[1] / a[1]));
  }
  return p[p.length - 1][1];
}
// a point dragged to (w, s): whole steps, and never past its neighbours (more short is never longer)
function curveMove(points, i, w, s) {
  w = clamp(w, ...CURVE_W); s = clamp(s, ...CURVE_S);
  w = near(w, w < 100 ? 5 : w < 1000 ? 10 : 50); s = near(s, s < 120 ? 5 : s < 600 ? 10 : 30);
  const rest = points.map((p, j) => [...p, j]).sort((a, b) => a[0] - b[0] || b[1] - a[1] || a[2] - b[2]), at = rest.findIndex(p => p[2] === i), lo = rest[at - 1], hi = rest[at + 1];
  if (hi) { w = Math.min(w, hi[0] - 5); s = Math.max(s, hi[1]); }
  if (lo) { w = Math.max(w, lo[0] + 5); s = Math.min(s, lo[1]); }
  return [clamp(w, ...CURVE_W), clamp(s, ...CURVE_S)];
}
const curve = {
  keys: [0, 1, 2, 3].flatMap(curveKeys), pairs: true, defaults: Object.fromEntries(CURVE.flatMap((p, i) => curveKeys(i).map((k, j) => [k, p[j]]))),
  title: t => t('curve'), label: (k, t) => t(k.includes('_w_') ? 'short' : 'stop'),
  scale(v, W) {
    const p = curvePoints(v), ws = p.map(x => x[0]), ss = p.map(x => x[1]), H = 250, L = 58, R = W - 14, T = 12, B = H - 40;
    const x0 = Math.max(5, Math.min(20, Math.min(...ws) / 2)), x1 = Math.min(5000, Math.max(2000, Math.max(...ws) * 1.6)), y0 = Math.max(5, Math.min(10, Math.min(...ss) / 1.5)), y1 = Math.min(3600, Math.max(1200, Math.max(...ss) * 1.6));
    const lx = Math.log(x1 / x0), ly = Math.log(y1 / y0);
    return { W, H, L, R, T, B, x0, x1, y0, y1, x: w => L + Math.log(w / x0) / lx * (R - L), y: s => B - Math.log(s / y0) / ly * (B - T), w: x => x0 * Math.exp((x - L) / (R - L) * lx), s: y => y0 * Math.exp((B - y) / (B - T) * ly) };
  },
  draw(v, c, t) {
    const pts = curvePoints(v), p = sorted(pts), d = line([[c.x0, p[0][1]], ...p, [c.x1, p[3][1]]].map(([w, s]) => [c.x(w), c.y(s)]));
    const xt = (c.W < 460 ? [20, 100, 500, 2000] : [10, 20, 50, 100, 200, 500, 1000, 2000, 5000]).filter(w => w >= c.x0 && w <= c.x1), yt = [10, 30, 60, 120, 300, 600, 1200, 3600].filter(s => s >= c.y0 && s <= c.y1);
    return { bg: yt.map(s => `<path class="gr" d="M${c.L},${f1(c.y(s))}H${c.R}"/>` + txt(c.L - 8, c.y(s) + 4, secs(s, t('h')), 'end')).join('') + xt.map(w => txt(c.x(w), c.B + 18, w, 'middle')).join('') + txt(c.R, c.B + 35, t('short') + ' (W)', 'end')
        + `<path class="ar" d="${d}L${c.R},${c.B}L${c.L},${c.B}Z"/><path class="ln" d="${d}"/>` + txt(c.L + 14, c.B - 12, t('on'), 'start', 'rg') + txt(c.R - 10, c.T + 20, t('off'), 'end', 'rg'),
      hs: pts.map(([w, s], i) => ({ id: i, x: c.x(w), y: c.y(s), n: i + 1 })) };
  },
  move: (i, x, y, v, c) => { const p = curveMove(curvePoints(v), i, c.w(x), c.s(y)); return Object.fromEntries(curveKeys(i).map((k, j) => [k, p[j]])); },
  // the situation now: a dot on the axis at the shortfall, and from there the time used of what the line allows
  now(l, v, c, t) {
    if (!l) return null;
    if (l.state !== 'short') return { mark: '', say: t('now_' + l.state) };
    const top = curveAt(l.w, curvePoints(v)), x = c.x(clamp(l.w, c.x0, c.x1)), y = c.y(clamp(l.used * top, c.y0, c.y1)), left = x > c.R - 40;
    return { mark: `<path class="nl" d="M${f1(x)},${f1(c.B)}V${f1(c.y(top))}"/><path class="nu" d="M${f1(x)},${f1(c.B)}V${f1(y)}"/><circle class="nh" cx="${f1(x)}" cy="${f1(c.B)}" r="11"/><circle class="nd" cx="${f1(x)}" cy="${f1(c.B)}" r="6"/>` + txt(x + (left ? -15 : 15), c.B - 8, t('now'), left ? 'end' : 'start', 'nt'),
      say: t('now_' + l.then, { w: `<b>${Math.round(l.w)} W</b>`, s: `<b>${secs(Math.max(0, l.left), t('h'))}</b>` }) };
  },
  hover(x, y, v, c) { if (x < c.L || x > c.R) return null; const w = c.w(x), s = curveAt(w, curvePoints(v)); return { mark: `<path class="cur" d="M${f1(x)},${f1(c.y(s))}V${c.B}"/><circle class="cd" cx="${f1(x)}" cy="${f1(c.y(s))}" r="4"/>`, at: [w, s] }; },
  say: (v, t, i, at) => { const p = at || (i != null ? curvePoints(v)[i] : null); return p && t('at', { w: `<b>${Math.round(p[0])} W</b>`, s: `<b>${secs(p[1] >= 120 ? near(p[1], 5) : p[1], t('h'))}</b>` }); },
};

// ---- a bar with a handle for each limit: a battery, a car, a current, a temperature
// ``rows``: which limits have their handle above (0) and which below (1); in ``keys`` they go from low to high
function bar({ keys, below = [], need = keys, unit, step = 1, gap = 1, span, zones, body, ticks, note, marks }) {
  return {
    keys, need,
    scale(v, W, env) {
      const ks = keys.filter(k => v[k] !== undefined), two = ks.some(k => below.includes(k)), T = 40, bh = body === 'battery' ? 64 : 46, L = 16, R = W - (body === 'battery' ? 26 : 16), [lo, hi] = span(v, env);
      return { W, L, R, T, B: T + bh, H: T + bh + (two ? 62 : 26) + (note ? 0 : 0), two, lo, hi, ks, x: a => L + (a - lo) / (hi - lo) * (R - L), a: x => lo + (x - L) / (R - L) * (hi - lo) };
    },
    draw(v, c, t, env) {
      const h = c.B - c.T, zs = zones(v, env, c).filter(z => z && z[1] > z[0]);
      let bg = `<clipPath id="bb"><rect x="${c.L}" y="${c.T}" width="${c.R - c.L}" height="${h}" rx="12"/></clipPath><g clip-path="url(#bb)">` + rect(c.L, c.T, c.R - c.L, h, 'z0')
        + zs.map(([a, b, k]) => rect(c.x(clamp(a, c.lo, c.hi)), c.T, c.x(clamp(b, c.lo, c.hi)) - c.x(clamp(a, c.lo, c.hi)), h, k)).join('') + '</g>';
      bg += `<rect class="bd" x="${c.L}" y="${c.T}" width="${c.R - c.L}" height="${h}" rx="12"/>` + (body === 'battery' ? rect(c.R + 3, c.T + h / 2 - 11, 7, 22, 'nub', 3) : '');
      for (const [a, b, , s] of zs) { const m = c.x(clamp(b, c.lo, c.hi)) - c.x(clamp(a, c.lo, c.hi)); if (s && m > t(s).length * 7 + 12) bg += txt((c.x(clamp(a, c.lo, c.hi)) + c.x(clamp(b, c.lo, c.hi))) / 2, c.T + h / 2 + 5, t(s), 'middle', 'zt'); }
      for (const m of (marks ? marks(v, env) : [])) if (m[0] >= c.lo && m[0] <= c.hi) bg += `<path class="cur" d="M${f1(c.x(m[0]))},${c.T}V${c.B}"/>` + `<text class="zt mk" x="${f1(c.x(m[0]))}" y="${c.T + h / 2 + 5}" text-anchor="middle">${esc(`${m[0]} ${unit(env)} ${t(m[1])}`)}</text>`;
      bg += ticks(c.lo, c.hi, c.W).map((a, i, l) => txt(c.x(a), c.B + (c.two ? 54 : 18), a + (i === l.length - 1 ? ' ' + unit(env) : ''), i === l.length - 1 && c.x(a) > c.R - 20 ? 'end' : 'middle')).join('');
      return { bg, hs: c.ks.map(k => { const dn = below.includes(k); return { id: k, x: c.x(clamp(v[k], c.lo, c.hi)), y: dn ? c.B + 22 : c.T - 20, s: `${v[k]} ${unit(env)}`, d: dn ? `M0,${-22 - h}V-12` : `M0,12V${20 + h}`, c: 'ew' }; }) };
    },
    move(k, x, y, v, c, env, lim) {
      const i = c.ks.indexOf(k), [lo, hi] = lim[k] || [c.lo, c.hi], a = i ? Number(v[c.ks[i - 1]]) + gap : lo, b = i < c.ks.length - 1 ? Number(v[c.ks[i + 1]]) - gap : hi;
      return { [k]: near(clamp(near(c.a(x), step), Math.max(lo, a), Math.max(Math.max(lo, a), Math.min(hi, b, c.hi))), step) };
    },
    say: (v, t, k, at, env, label) => k ? `${esc(label(k))}: <b>${v[k]} ${esc(unit(env))}</b>` + (note && note(v, k, env, t) || '') : note && note.idle ? note.idle(v, env, t) : null,
  };
}
const pct = () => '%', by = (...st) => (lo, hi, W) => { const s = st.find(k => (hi - lo) / k <= (W < 460 ? 5 : 11)) || st[st.length - 1], out = []; for (let a = Math.ceil(lo / s) * s; a <= hi + 1e-9; a += s) out.push(near(a, s)); return out; };
const GRAPHS = {
  curve,
  battery: bar({
    keys: ['min_soc', 'care_min_soc', 'care_max_soc', 'max_soc'], need: ['min_soc', 'max_soc'], below: ['care_min_soc', 'care_max_soc'], unit: pct, gap: 0, body: 'battery', span: () => [0, 100], ticks: by(10, 25),
    zones: v => v.care_min_soc === undefined ? [[0, v.min_soc, 'zx', 'never'], [v.min_soc, v.max_soc, 'z1', 'use'], [v.max_soc, 100, 'zx', 'full']]
      : [[0, v.min_soc, 'zx', 'never'], [v.min_soc, v.care_min_soc, 'z2', 'pays'], [Math.max(v.min_soc, v.care_min_soc), Math.min(v.max_soc, v.care_max_soc), 'z1', 'use'], [v.care_max_soc, v.max_soc, 'z2', 'pays'], [v.max_soc, 100, 'zx', 'full']],
  }),
  refill: bar({
    keys: ['guard_refill_low', 'guard_refill_to'], unit: pct, body: 'battery', span: v => [0, Math.min(100, Math.max(40, Math.ceil(v.guard_refill_to * 1.4 / 10) * 10))], ticks: by(5, 10, 20, 25),
    zones: (v, e, c) => [[0, v.guard_refill_low, 'zw', 'empty'], [v.guard_refill_low, v.guard_refill_to, 'z2', 'refill'], [v.guard_refill_to, c.hi, 'z1', 'enough']],
  }),
  trade: bar({ keys: ['trade_reserve_soc'], unit: pct, body: 'battery', span: () => [0, 100], ticks: by(10, 25), zones: v => [[0, v.trade_reserve_soc, 'z2', 'keep'], [v.trade_reserve_soc, 100, 'z1', 'sell']] }),
  car: bar({
    keys: ['default_target_soc', 'ev_hard_limit'], need: ['default_target_soc'], below: ['ev_hard_limit'], unit: pct, gap: 0, body: 'battery', span: () => [0, 100], ticks: by(10, 25),
    zones: v => [[0, v.default_target_soc, 'z1', 'goal'], [v.default_target_soc, v.ev_hard_limit ?? 100, 'z2', 'extra'], [v.ev_hard_limit ?? 100, 100, 'zx', 'hard']],
  }),
  current: bar({
    keys: ['min_current_a', 'max_current_a'], unit: () => 'A', span: v => [0, Math.min(80, Math.max(20, Math.ceil(v.max_current_a * 1.25 / 4) * 4))], ticks: by(2, 4, 5, 10, 20),
    zones: (v, e, c) => [[0, v.min_current_a, 'zx', 'pause'], [v.min_current_a, v.max_current_a, 'z1', 'range'], [v.max_current_a, c.hi, 'zx', 'high']],
    note: Object.assign((v, k, env) => ` ≈ ${kw(v[k], env)}`, { idle: (v, env) => `<b>${v.min_current_a} A</b> ≈ ${kw(v.min_current_a, env)} · <b>${v.max_current_a} A</b> ≈ ${kw(v.max_current_a, env)}` }),
  }),
  comfort: bar({
    keys: ['min_temperature', 'max_temperature'], unit: env => env.unit || '°C', step: 0.5, gap: 0.5, ticks: by(1, 2, 5, 10),
    span: v => { const w = Math.max(4, (v.max_temperature - v.min_temperature) * 0.6); return [Math.max(v.min_temperature < 0 ? -60 : 0, Math.floor(v.min_temperature - w)), Math.ceil(v.max_temperature + w)]; },
    zones: (v, e, c) => [[c.lo, v.min_temperature, 'zb', 'cold'], [v.min_temperature, v.max_temperature, 'z1', wished(e) ? '' : 'stay'], [v.max_temperature, c.hi, 'zr', 'high']],
    marks: (v, env) => wished(env) ? [[Number(env.data.comfort_temperature), 'wish']] : [],
  }),
};
function wished(env) { const d = env.data || {}, c = d.comfort_temperature; return !(d.price || {}).surplus_only && c != null && c !== '' && Number(c) !== 0; }
const kw = (a, env) => `${(a * 230 * (Number((env.data || {}).charger_phases) || 1) / 1000).toLocaleString(env.lang, { maximumFractionDigits: 1 })} kW`;

// ---- a day with a low and a normal tariff
const mins = s => { const m = /^(\d+):(\d+)/.exec(s || ''); return m ? Number(m[1]) * 60 + Number(m[2]) : 0; }, clock = m => { m = ((Math.round(m) % 1440) + 1440) % 1440; return `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}:00`; };
const isLow = (m, a, b) => a <= b ? m >= a && m < b : m >= a || m < b;
const midOf = (a, b) => { const d = ((b - a) + 1440) % 1440 || 1440; // the middle of a stretch, on its longest part within the day
  if (a + d <= 1440) return a + d / 2; return 1440 - a >= a + d - 1440 ? (a + 1440) / 2 : (a + d - 1440) / 2; };
GRAPHS.tariff = {
  keys: ['fixed_normal_price', 'fixed_low_price', 'low_start', 'low_end'],
  scale(v, W) { const H = 230, L = 48, R = W - 16, T = 26, B = H - 28, top = Math.max(0.01, Math.max(v.fixed_normal_price, v.fixed_low_price) * 1.35); return { W, H, L, R, T, B, top, x: m => L + m / 1440 * (R - L), y: p => B - p / top * (B - T), m: x => (x - L) / (R - L) * 1440, p: y => (B - y) / (B - T) * top }; },
  draw(v, c, t, env) {
    const a = mins(v.low_start), b = mins(v.low_end), edges = [...new Set([0, a, b, 1440])].sort((p, q) => p - q), pts = []; let bg = '';
    const st = c.top / 4 > 0.1 ? near(c.top / 4, 0.1) : c.top / 4 > 0.02 ? near(c.top / 4, 0.02) : c.top / 4;
    for (let p = 0; p <= c.top && st > 0; p += st) bg += `<path class="gr" d="M${c.L},${f1(c.y(p))}H${c.R}"/>` + txt(c.L - 8, c.y(p) + 4, p.toLocaleString(env.lang, { minimumFractionDigits: 2, maximumFractionDigits: 3 }), 'end');
    for (let i = 1; i < edges.length; i++) {
      const [p, q] = [edges[i - 1], edges[i]], low = isLow((p + q) / 2, a, b), y = c.y(low ? v.fixed_low_price : v.fixed_normal_price);
      bg += rect(c.x(p), y, c.x(q) - c.x(p), c.B - y, low ? 'z1' : 'zo'); pts.push([c.x(p), y], [c.x(q), y]);
      const s = t(low ? 'night' : 'day'); if (c.x(q) - c.x(p) > s.length * 8 + 6) bg += txt((c.x(p) + c.x(q)) / 2, c.B - 10, s, 'middle', 'zt');
    }
    bg += `<path class="ln" d="${line(pts)}"/>` + (c.W < 460 ? [0, 6, 12, 18, 24] : [0, 3, 6, 9, 12, 15, 18, 21, 24]).map(h => txt(c.x(h * 60), c.B + 18, `${h}:00`, 'middle')).join('');
    const mid = (c.y(v.fixed_low_price) + c.y(v.fixed_normal_price)) / 2;
    return { bg, hs: [
      { id: 'fixed_normal_price', x: c.x(midOf(b, a)), y: c.y(v.fixed_normal_price), i: 'ns' }, { id: 'fixed_low_price', x: c.x(midOf(a, b)), y: c.y(v.fixed_low_price), i: 'ns' },
      { id: 'low_start', x: c.x(a), y: mid, i: 'ew', d: `M0,${f1(c.T - mid)}V${f1(c.B - mid)}` }, { id: 'low_end', x: c.x(b), y: mid, i: 'ew', d: `M0,${f1(c.T - mid)}V${f1(c.B - mid)}` }] };
  },
  move(k, x, y, v, c) {
    if (k.startsWith('low_')) { const m = clamp(near(c.m(x), 15), 0, 1425), other = mins(v[k === 'low_start' ? 'low_end' : 'low_start']); return m === other ? {} : { [k]: clock(m) }; }
    return { [k]: near(clamp(c.p(y), 0, c.top), c.top > 5 ? 0.05 : 0.005) };
  },
  say: (v, t, k, at, env, label) => k ? `${esc(label(k))}: <b>${k.startsWith('low_') ? v[k].slice(0, 5) : v[k].toLocaleString(env.lang, { maximumFractionDigits: 4 })}</b>` : (env.data || {}).weekend_low ? esc(t('nowe')) : null,
};

// ---- extra in the cheap hours, economical in the expensive ones: an example of a day's prices, with the temperature it gives
const DAY = Array.from({ length: 48 }, (_, i) => { const h = i / 2, g = (m, s, a) => a * Math.exp(-(((h - m) / s) ** 2)); return 0.26 + g(8, 1.9, 0.09) + g(19, 2.3, 0.16) - g(13.2, 2.7, 0.13) - g(3, 3, 0.05) + i * 1e-5; });
const RANKED = [...DAY].sort((a, b) => a - b), priceAt = share => { const r = clamp(share, 0, 100) / 100 * 48; return r <= 0 ? RANKED[0] - 0.012 : r >= 48 ? RANKED[47] + 0.012 : (RANKED[Math.ceil(r) - 1] + RANKED[Math.min(47, Math.ceil(r))]) / 2; };
const shareAt = p => RANKED.filter(x => x < p).length / 48 * 100;
GRAPHS.price = {
  keys: ['cheap_share_pct', 'boost_offset', 'expensive_share_pct', 'eco_offset'], need: ['cheap_share_pct', 'boost_offset', 'expensive_share_pct'], pairs: true,
  scale(v, W, env, lim) {
    const H = 290, L = 44, R = W - 22, T = 22, B = 142, T2 = 176, B2 = H - 26, lo = RANKED[0] - 0.03, hi = RANKED[47] + 0.03, m = Math.max(1, v.boost_offset, v.eco_offset || 0), top = Math.min(Math.max((lim.boost_offset || [0, 5])[1], 1), Math.max(2, m * 1.6));
    return { W, H, L, R, T, B, T2, B2, top, x: h => L + h / 24 * (R - L), y: p => B - (p - lo) / (hi - lo) * (B - T), p: y => lo + (B - y) / (B - T) * (hi - lo), z: d => (T2 + B2) / 2 - d / top * (B2 - T2) / 2, d: y => ((T2 + B2) / 2 - y) / ((B2 - T2) / 2) * top };
  },
  draw(v, c, t, env) {
    const pc = priceAt(v.cheap_share_pct), pe = priceAt(100 - v.expensive_share_pct), eco = v.eco_offset || 0, sg = env.cooling ? -1 : 1, w = (c.R - c.L) / 48, base = Number((env.data || {}).comfort_temperature) || 0, u = env.unit || '°C';
    const kind = DAY.map(p => p < pc ? 1 : p > pe ? -1 : 0), pts = [];
    let bg = DAY.map((p, i) => rect(c.x(i / 2) + 0.5, c.y(p), w - 1, c.B - c.y(p), kind[i] > 0 ? 'b1' : kind[i] < 0 ? 'bo' : 'b0', 1)).join('') + txt(c.L, c.T - 9, t('price')) + txt(c.L, c.T2 - 12, t('temp'));
    kind.forEach((k, i) => { const y = c.z(sg * (k > 0 ? v.boost_offset : k < 0 ? -eco : 0)); bg += k ? rect(c.x(i / 2), Math.min(y, c.z(0)), w + 0.4, Math.abs(y - c.z(0)), k > 0 ? 'z1' : 'zo') : ''; pts.push([c.x(i / 2), y], [c.x((i + 1) / 2), y]); });
    bg += [sg * v.boost_offset, 0, -sg * eco].filter((d, i) => i === 1 || Math.abs(c.z(d) - c.z(0)) > 13).map(d => `<path class="gr" d="M${c.L},${f1(c.z(d))}H${c.R}"/>` + txt(c.L - 6, c.z(d) + 4, base ? `${near(base + d, 0.1)}°` : `${d > 0 ? '+' : ''}${near(d, 0.1)}°`, 'end')).join('');
    bg += `<path class="ln" d="${line(pts)}"/>` + (c.W < 460 ? [0, 6, 12, 18, 24] : [0, 3, 6, 9, 12, 15, 18, 21, 24]).map(h => txt(c.x(h), c.H - 6, `${h}:00`, 'middle')).join('');
    const at = (k, d) => { let b = -1, n = 0, run = 0; kind.forEach((q, i) => { run = q === k ? run + 1 : 0; if (run > n) { n = run; b = i - run / 2 + 1; } }); return b < 0 ? d : b / 2 + 0; }; // the middle of the longest such stretch
    const hs = [{ id: 'cheap_share_pct', x: c.x(24) - 4, y: c.y(pc), n: '1', d: `M${f1(c.L - c.x(24) + 4)},0H-12`, k: 'g', c: 'ns' }, { id: 'expensive_share_pct', x: c.x(0) + 8, y: c.y(pe), n: '2', d: `M12,0H${f1(c.R - c.x(0) - 8)}`, k: 'o', c: 'ns' }];
    hs.push({ id: 'boost_offset', x: c.x(at(1, 13)), y: c.z(sg * v.boost_offset), n: '1', k: 'g', c: 'ns' });
    if (v.eco_offset !== undefined) hs.push({ id: 'eco_offset', x: c.x(at(-1, 19)), y: c.z(-sg * eco), n: '2', k: 'o', c: 'ns' });
    return { bg, hs };
  },
  move(k, x, y, v, c, env, lim) {
    if (k === 'cheap_share_pct') return { [k]: near(clamp(shareAt(c.p(y)), 0, 100 - v.expensive_share_pct), 1) };
    if (k === 'expensive_share_pct') return { [k]: near(clamp(100 - shareAt(c.p(y)), 0, 100 - v.cheap_share_pct), 1) };
    const sg = (env.cooling ? -1 : 1) * (k === 'boost_offset' ? 1 : -1);
    return { [k]: near(clamp(sg * c.d(y), 0, Math.min(c.top, (lim[k] || [0, 5])[1])), c.top > 8 ? 0.5 : 0.1) };
  },
  say: (v, t, k, at, env, label) => k && `${esc(label(k))}: <b>${v[k]} ${k.endsWith('_pct') ? '%' : esc(env.unit || '°C')}</b>` + (k.endsWith('_pct') ? ` · ${t('hours', { h: near(v[k] * 0.24, 0.5).toLocaleString(env.lang) })}` : ''),
};

// ---- the solar panels: a compass for the direction, a roof for the slope
GRAPHS.sun = {
  keys: ['solar_azimuth', 'solar_tilt'],
  scale(v, W) { const H = 220, r = Math.min(76, W / 4 - 26), a = W >= 520 ? W / 2 - 150 : W / 4; return { W, H, r, cx: a, cy: 110, px: (W >= 520 ? W / 2 + 70 : W / 2 + 14), py: 170, l: Math.min(120, W / 2 - 44) }; },
  draw(v, c, t) {
    const at = (d, r) => [c.cx + Math.sin(d * Math.PI / 180) * r, c.cy - Math.cos(d * Math.PI / 180) * r], [ax, ay] = at(v.solar_azimuth, c.r), q = v.solar_tilt * Math.PI / 180, [x2, y2] = [c.px + Math.cos(q) * c.l, c.py - Math.sin(q) * c.l];
    const fan = [at(v.solar_azimuth - 32, c.r - 3), at(v.solar_azimuth + 32, c.r - 3)];
    let bg = `<circle class="z0" cx="${c.cx}" cy="${c.cy}" r="${c.r}"/><path class="zy" d="M${c.cx},${c.cy}L${fan[0].map(f1)}A${c.r - 3},${c.r - 3} 0 0 1 ${fan[1].map(f1)}Z"/><circle class="bd" cx="${c.cx}" cy="${c.cy}" r="${c.r}"/>`;
    for (let d = 0; d < 360; d += 15) { const [p, s] = [at(d, c.r), at(d, c.r - (d % 45 ? 4 : 8))]; bg += `<path class="gr" d="M${p.map(f1)}L${s.map(f1)}"/>`; }
    [['n', 0], ['e', 90], ['s', 180], ['w', 270]].forEach(([k, d]) => { const [x, y] = at(d, c.r + 26); bg += txt(x, y + 5, t(k), 'middle', 'rg'); });
    bg += `<path class="ln" d="M${c.cx},${c.cy}L${f1(ax)},${f1(ay)}"/><circle class="cd" cx="${c.cx}" cy="${c.cy}" r="4"/>`;
    const ar = 34, [qx, qy] = [c.px + Math.cos(q) * ar, c.py - Math.sin(q) * ar];
    bg += `<path class="bd" d="M${c.px - 6},${c.py}H${c.px + c.l + 14}"/><path class="gr" d="M${c.px + c.l},${c.py}A${c.l},${c.l} 0 0 0 ${c.px},${c.py - c.l}"/>` + txt(c.px + c.l + 14, c.py + 18, t('flat'), 'end') + txt(c.px, c.py - c.l - 10, t('up'), 'middle')
      + `<path class="zy" d="M${c.px},${c.py}L${c.px + ar},${c.py}A${ar},${ar} 0 0 0 ${f1(qx)},${f1(qy)}Z"/><path class="pan" d="M${c.px},${c.py}L${f1(x2)},${f1(y2)}"/>` + txt(c.px + 44, c.py - 8, `${v.solar_tilt}°`, 'start', 'rg');
    return { bg, hs: [{ id: 'solar_azimuth', x: ax, y: ay, i: 'all' }, { id: 'solar_tilt', x: x2, y: y2, i: 'all' }] };
  },
  move(k, x, y, v, c) {
    if (k === 'solar_tilt') return { [k]: near(clamp(Math.atan2(c.py - y, x - c.px) * 180 / Math.PI, 0, 90), 1) };
    return { [k]: near((Math.atan2(x - c.cx, c.cy - y) * 180 / Math.PI + 360) % 360, 5) % 360 };
  },
  say: (v, t, k, at, env, label) => { const dir = t('dirs').split(',')[Math.round(v.solar_azimuth / 45) % 8]; return k === 'solar_tilt' ? `${esc(label(k))}: <b>${v[k]}°</b>` : `${k ? esc(label(k)) + ': ' : ''}<b>${v.solar_azimuth}°</b> · ${dir}`; },
};

// ---- the consumption forecast: how heavily each past day counts
GRAPHS.history = {
  keys: ['history_days', 'weekday_weight', 'recent_weight'], title: t => t('weigh'),
  scale(v, W) { const H = 220, L = 36, R = W - 14, T = 24, B = H - 28, n = Math.min(60, Math.max(28, Math.ceil(v.history_days * 1.3 / 7) * 7)), top = Math.max(5, v.weekday_weight * v.recent_weight * 1.25); return { W, H, L, R, T, B, n, top, x: d => R - (d - 0.5) / n * (R - L), y: w => B - w / top * (B - T), d: x => (R - x) / (R - L) * n + 0.5, w: y => (B - y) / (B - T) * top }; },
  draw(v, c, t) {
    const bw = (c.R - c.L) / c.n, edge = c.R - v.history_days * bw, of = d => (d <= 7 ? v.recent_weight : 1) * (d % 7 ? 1 : v.weekday_weight); let bg = '';
    const st = c.top > 40 ? 20 : c.top > 16 ? 5 : c.top > 8 ? 2 : 1;
    for (let w = 0; w <= c.top; w += st) bg += `<path class="gr" d="M${c.L},${f1(c.y(w))}H${c.R}"/>` + txt(c.L - 6, c.y(w) + 4, t('times', { n: w }), 'end');
    for (let d = 1; d <= c.n; d++) bg += d <= v.history_days ? rect(c.x(d) - bw / 2 + 0.75, c.y(of(d)), bw - 1.5, c.B - c.y(of(d)), d % 7 ? (d <= 7 ? 'b2' : 'b0') : 'b1', 2) : '';
    bg += txt(c.R, c.B + 18, t('yest'), 'end') + [7, 14, 28, 42, 56].filter(d => d <= c.n && (c.W >= 460 || d !== 7)).map(d => c.x(d) < c.R - 96 || d > 14 ? txt(Math.max(c.L + 30, c.x(d)), c.B + 18, c.W < 460 ? `-${d}` : t('ago', { n: d }), 'middle') : '').join('');
    return { bg, hs: [{ id: 'history_days', x: edge, y: (c.T + c.B) / 2, i: 'ew', d: `M0,${(c.T - c.B) / 2}V${(c.B - c.T) / 2}` }, ...(v.history_days >= 7 ? [{ id: 'weekday_weight', x: c.x(7), y: c.y(v.recent_weight * v.weekday_weight), i: 'ns', k: 'g' }] : []), { id: 'recent_weight', x: c.x(Math.min(3, v.history_days)), y: c.y(v.recent_weight), i: 'ns' }] };
  },
  move(k, x, y, v, c) {
    if (k === 'history_days') return { [k]: clamp(Math.round(c.d(x) - 0.5), 1, c.n) };
    return { [k]: near(clamp(k === 'recent_weight' ? c.w(y) : c.w(y) / v.recent_weight, 1, 10), 0.1) };
  },
  say: (v, t, k, at, env, label) => k ? `${esc(label(k))}: <b>${k === 'history_days' ? v[k] + ' d' : t('times', { n: v[k] })}</b>` : `<i class="q g"></i>${esc(t('same'))} <i class="q b"></i>${esc(t('recent'))}`,
};

const CSS = `
  :host{display:block;margin:4px 0 20px;color:var(--primary-text-color);--g:var(--success-color,#34a853);--o:#f28c28;--p:var(--primary-color,#03a9f4)} *{box-sizing:border-box}
  h4{margin:0 0 10px;font-size:14px;font-weight:500;color:var(--secondary-text-color)} h4:empty{display:none}
  .g{position:relative} svg{display:block;width:100%;overflow:visible;font-family:inherit;font-size:12px;-webkit-user-select:none;user-select:none}
  .ax{fill:var(--secondary-text-color)} .gr{stroke:var(--divider-color,rgba(127,127,127,.25));fill:none} .rg{fill:var(--secondary-text-color);font-size:13px} .zt{fill:var(--primary-text-color);font-size:13px;opacity:.85}
  .mk{paint-order:stroke;stroke:var(--ha-card-background,var(--card-background-color,#fff));stroke-width:4px;stroke-linejoin:round;opacity:1} .ln{fill:none;stroke:var(--p);stroke-width:2.5;stroke-linejoin:round} .ar{fill:var(--p);opacity:.13} .bd{fill:none;stroke:var(--secondary-text-color);stroke-opacity:.55;stroke-width:1.5} .nub{fill:var(--secondary-text-color);opacity:.55} .pan{stroke:var(--p);stroke-width:8;stroke-linecap:round}
  .z0{fill:rgba(127,127,127,.08)} .z1{fill:var(--g);opacity:.32} .z2{fill:var(--g);opacity:.14} .zx{fill:rgba(127,127,127,.28)} .zw,.zo{fill:var(--o);opacity:.3} .zb{fill:#4a90e2;opacity:.25} .zr{fill:#e5533d;opacity:.25} .zy{fill:#f5c542;opacity:.4}
  .b0{fill:var(--secondary-text-color);opacity:.35} .b1{fill:var(--g);opacity:.85} .bo{fill:var(--o);opacity:.9} .b2{fill:var(--p);opacity:.7}
  .pt{cursor:grab;touch-action:none} .pt .hit{fill:transparent} .pt path.st{stroke:var(--p);stroke-width:2;fill:none} .pt .dot{fill:var(--p);stroke:var(--ha-card-background,var(--card-background-color,#fff));stroke-width:2}
  .pt text{fill:var(--text-primary-color,#fff);font-weight:700;pointer-events:none} .pt .ic{stroke:var(--text-primary-color,#fff);stroke-width:1.8;fill:none;stroke-linecap:round;stroke-linejoin:round;pointer-events:none} .pt.ew{cursor:ew-resize} .pt.ns{cursor:ns-resize}
  .pt.kg .dot{fill:var(--g)} .pt.kg path.st{stroke:var(--g);stroke-dasharray:4 3} .pt.ko .dot{fill:var(--o)} .pt.ko path.st{stroke:var(--o);stroke-dasharray:4 3} .pt:hover .dot,.pt.on .dot{stroke-width:0;filter:brightness(1.12)} .pt.on{cursor:grabbing} .no .pt{pointer-events:none;opacity:.6}
  .cur{stroke:var(--secondary-text-color);stroke-dasharray:3 3;fill:none} .cd{fill:var(--primary-text-color)}
  .nl{stroke:var(--o);stroke-width:2;stroke-dasharray:3 3;fill:none} .nu{stroke:var(--o);stroke-width:4;stroke-linecap:round;fill:none} .nd{fill:var(--o);stroke:var(--ha-card-background,var(--card-background-color,#fff));stroke-width:2} .nh{fill:var(--o);opacity:.25} .nt{fill:var(--o);font-weight:600;font-size:13px} .nw{pointer-events:none}
  .nowl{font-size:14px;color:var(--primary-text-color);padding:6px 0 0} .nowl:empty{display:none} .nowl::before{content:'';display:inline-block;width:10px;height:10px;border-radius:50%;background:var(--o);margin-right:7px} .nowl.idle::before{background:var(--secondary-text-color);opacity:.5}
  .say{min-height:38px;padding:4px 0;font-size:14px;color:var(--secondary-text-color);display:flex;align-items:center;justify-content:space-between;gap:12px} .say b{font-weight:600;color:var(--primary-text-color)}
  .say button{flex:none;border:0;background:none;color:var(--p);font:inherit;padding:6px 0;cursor:pointer} .say button[hidden]{display:none} .q{display:inline-block;width:10px;height:10px;border-radius:3px;margin:0 6px 0 0} .q.g{background:var(--g)} .q.b{background:var(--p);opacity:.7;margin-left:12px}
  .ps{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,270px),1fr));gap:10px 24px;align-items:start} .ps.two{grid-template-columns:1fr 1fr;gap:10px} .p{display:grid;grid-template-columns:24px 1fr 1fr;gap:8px;align-items:stretch;min-width:0} .p .f{display:flex;flex-direction:column} .p label{flex:1;display:flex;flex-direction:column;justify-content:space-between}
  .p>small{grid-column:2/-1;padding:0 11px;font-size:12px;line-height:1.4;color:var(--secondary-text-color)} input[type=time]{min-width:0} label.tm{padding-right:9px} .n{width:22px;height:22px;margin-top:17px;border-radius:50%;background:var(--p);color:var(--text-primary-color,#fff);font-size:12px;font-weight:700;display:flex;align-items:center;justify-content:center} .n.g{background:var(--g)} .n.o{background:var(--o)}
  .f{min-width:0} .f small{display:block;padding:5px 11px 0;font-size:12px;line-height:1.4;color:var(--secondary-text-color)} .f small.e{color:var(--error-color,#db4437)}
  label{display:block;position:relative;min-width:0;background:var(--secondary-background-color,rgba(127,127,127,.12));border-radius:10px;padding:6px 34px 6px 11px;font-size:12px;color:var(--secondary-text-color)} label span{display:block;overflow-wrap:break-word;hyphens:auto;margin-right:-24px}
  label:focus-within{box-shadow:0 0 0 2px var(--p)} .bad label{box-shadow:0 0 0 2px var(--error-color,#db4437)} label i{position:absolute;right:11px;bottom:8px;font-style:normal;font-size:14px}
  input{display:block;width:100%;border:0;outline:0;background:none;padding:0;margin:1px 0 0;font:inherit;font-size:16px;line-height:22px;color:var(--primary-text-color);-moz-appearance:textfield;appearance:textfield}
  input::-webkit-inner-spin-button,input::-webkit-outer-spin-button{-webkit-appearance:none;margin:0}`;
const ICON = { ew: 'M-3,-4L-7,0L-3,4M3,-4L7,0L3,4', ns: 'M-4,-3L0,-7L4,-3M-4,3L0,7L4,3', all: 'M-3,0H3M0,-3V3' };

const Base = typeof HTMLElement === 'undefined' ? class {} : HTMLElement;
// ``schema``: {graph, labels, helps, errors, limits, units, env()} (see ``withGraphics``); ``data``: the values of the form
class HomeEMSGraphic extends Base {
  constructor() { super(); this._lang = 'en'; this._again = () => this._draw(); }
  set schema(s) {
    if (s === this._s) return;
    this._leave(); this._s = s; this._g = GRAPHS[s.graph]; this._built = false; this._join(); this._take(); this._draw();
  }
  get schema() { return this._s; }
  // the form hands everything over again with each change in Home Assistant: only what is new is drawn
  set data(v) { this._data = v || {}; const was = JSON.stringify(this._v); if (this._drag) return; this._take(); if (was !== JSON.stringify(this._v)) this._draw(); }
  get data() { return this._data; }
  set hass(h) { const l = String((h && h.language) || 'en').startsWith('nl') ? 'nl' : 'en'; if (l !== this._lang) { this._lang = l; this._built = false; this._draw(); } }
  set disabled(v) { if (!!this._off === !!v) return; this._off = !!v; this._built = false; this._draw(); }
  get busy() { return !!this._drag; }
  connectedCallback() {
    if (typeof ResizeObserver !== 'undefined') { this._ro = new ResizeObserver(() => { if (this.clientWidth !== this._w && !this._drag) this._draw(); }); this._ro.observe(this); }
    this._join(); this._draw(); clearInterval(this._tm); this._tm = setInterval(() => this._now(), 1000);
  }
  disconnectedCallback() { clearInterval(this._tm); if (this._ro) this._ro.disconnect(); this._leave(); this._drag = null; }
  _join() { if (this._s && this._s.subs && this.isConnected) this._s.subs.add(this._again); }
  _leave() { if (this._s && this._s.subs) this._s.subs.delete(this._again); }
  focus() { const i = this.shadowRoot && this.shadowRoot.querySelector('input'); if (i) i.focus(); }
  t(k, v = {}) { return (TEXT[this._lang][k] ?? k).replace(/\{(\w+)\}/g, (_, x) => v[x] ?? ''); }
  _env() { const e = this._s.env ? this._s.env() : {}; return { ...e, data: { ...e.data, ...this._data }, lang: this._lang, unit: (this._s.units || {})[this._g.keys.find(k => k.includes('temperature') || k.endsWith('offset'))] }; }
  _label(k) { return ((this._s.labels || {})[k]) || (this._g.label ? this._g.label(k, (x, v) => this.t(x, v)) : k); }
  // the values, as numbers (or a time); one that is not set is left out, or stands at its default
  _take() {
    if (!this._g) return;
    const has = this._s.fields, out = {}; // in the order of the drawing
    for (const k of this._g.keys) {
      if (has && !has.includes(k)) continue;
      const v = (this._data || {})[k], d = (this._s.defaults || this._g.defaults || {})[k], x = v === undefined || v === null || v === '' ? d : v;
      if (x !== undefined && x !== null) out[k] = typeof x === 'string' && x.includes(':') ? x : Number(x);
    }
    this._v = out;
  }
  _tell(part) {
    this._v = { ...this._v, ...part }; const value = { ...this._data, ...this._v }; this._data = value;
    this.dispatchEvent(new CustomEvent('value-changed', { detail: { value }, bubbles: true, composed: true }));
  }
  _build() {
    this._built = true;
    if (!this.shadowRoot) this.attachShadow({ mode: 'open' });
    const root = this.shadowRoot, s = this._s, dis = this._off ? ' disabled' : '', t = (k, v) => this.t(k, v), keys = Object.keys(this._v), L = s.limits || {};
    const inp = (k, solo) => { const time = String(this._v[k]).includes(':'), e = (s.errors || {})[k], h = (s.helps || {})[k], u = (s.units || {})[k] || (k.includes('_short_w_') ? 'W' : k.includes('_short_s_') ? 's' : '');
      return `<div class="f${e ? ' bad' : ''}"><label${time ? ' class="tm"' : ''} title="${esc(this._label(k))}"><span>${esc(this._label(k))}</span><input type="${time ? 'time' : 'number'}" name="${k}" data-k="${k}"${time ? '' : ` inputmode="decimal" step="any"${L[k] ? ` min="${L[k][0]}" max="${L[k][1]}"` : ''}`}${dis}>${u ? `<i>${esc(u)}</i>` : ''}</label>${e ? `<small class="e">${esc(e)}</small>` : ''}${h && solo !== false ? `<small>${esc(h)}</small>` : ''}</div>`; };
    const sets = this._g.pairs ? this._pairs(keys).map(([n, c, ks]) => `<div class="p" role="group"><span class="n ${c}" aria-hidden="true">${n}</span>${ks.map(k => inp(k, false)).join('')}${ks.map(k => (s.helps || {})[k]).filter(Boolean).map(h => `<small>${esc(h)}</small>`).join('')}</div>`) : keys.map(k => inp(k));
    root.innerHTML = `<style>${CSS}</style><h4>${esc(this._g.title && s.graph !== 'curve' ? this._g.title(t) : '')}</h4><div class="g${this._off ? ' no' : ''}"></div><div class="nowl idle"></div><div class="say"><span aria-live="polite"></span>${this._g.defaults ? `<button type="button"${dis}>${esc(t('reset'))}</button>` : ''}</div>
      <div class="ps${!this._g.pairs && keys.length > 1 ? ' two' : ''}">${sets.join('')}</div>`;
    root.querySelectorAll('input').forEach(el => el.addEventListener('change', ev => {
      ev.stopPropagation();
      const k = el.dataset.k, v = el.type === 'time' ? el.value && el.value.slice(0, 5) + ':00' : el.value !== '' && isFinite(Number(el.value)) ? clamp(Number(el.value), ...(L[k] || (k.includes('_short_w_') ? CURVE_W : k.includes('_short_s_') ? CURVE_S : [-Infinity, Infinity]))) : null;
      if (v !== null && v !== '') this._tell({ [k]: v });
      this._draw(); this._values(true);
    }));
    const b = root.querySelector('button'); if (b) b.addEventListener('click', () => { this._tell(this._g.defaults); this._draw(); });
    this._svg = null; this._wire(root.querySelector('.g'));
  }
  _pairs(keys) {
    if (this._s.graph === 'curve') return [0, 1, 2, 3].map(i => [i + 1, '', curveKeys(i)]);
    return [['1', 'g', ['cheap_share_pct', 'boost_offset']], ['2', 'o', ['expensive_share_pct', 'eco_offset']]].map(([n, c, ks]) => [n, c, ks.filter(k => keys.includes(k))]);
  }
  _values(all) {
    const root = this.shadowRoot;
    root.querySelectorAll('input').forEach(el => { const x = this._v[el.dataset.k], v = el.type === 'time' ? String(x).slice(0, 5) : String(x); if (el.value !== v && (all || this._drag || root.activeElement !== el)) el.value = v; });
    const b = root.querySelector('button'); if (b) b.hidden = Object.entries(this._g.defaults).every(([k, v]) => this._v[k] === v);
  }
  _draw() {
    if (!this.isConnected || !this._s || !this._v) return;
    if (!this._built) this._build();
    const g = this.shadowRoot.querySelector('.g'), env = this._env(), t = (k, v) => this.t(k, v), d = this._drag;
    // the scales stand still while something is dragged
    if (!d) { this._w = this.clientWidth || 600; this._c = this._g.scale(this._v, this._w, env, this._s.limits || {}); }
    const c = this._c, { bg, hs } = this._g.draw(this._v, c, t, env), sig = hs.map(h => h.id).join() + c.W + ':' + c.H;
    // the handles stay the same elements: a finger loses what it holds when that is drawn anew
    if (!this._svg || (this._sig !== sig && !d)) {
      this._sig = sig;
      g.innerHTML = `<svg viewBox="0 0 ${c.W} ${c.H}" style="height:${c.H}px" role="img" aria-label="${esc(this._g.title ? this._g.title(t) : Object.keys(this._v).map(k => this._label(k)).join(', '))}"><g class="bg"></g><g class="nw"></g><g class="hv"></g>${hs.map(h => `<g class="pt ${h.c || h.i || ''} ${h.k ? 'k' + h.k : ''}" data-h="${esc(h.id)}"><path class="st"/>${h.s !== undefined ? '<rect class="hit" x="-34" y="-20" width="68" height="40"/><rect class="dot" rx="12" height="24" y="-12"/>' : '<circle class="hit" r="22"/><circle class="dot" r="11.5"/>'}${h.i ? `<path class="ic" d="${ICON[h.i]}"/>` : '<text text-anchor="middle" y="4.5"></text>'}</g>`).join('')}</svg>`;
      this._svg = g.firstElementChild;
    }
    this._svg.querySelector('.bg').innerHTML = bg; if (d) this._svg.querySelector('.hv').innerHTML = '';
    for (const h of hs) {
      const el = this._svg.querySelector(`[data-h="${h.id}"]`); if (!el) continue;
      el.setAttribute('transform', `translate(${f1(h.x)},${f1(h.y)})`); el.querySelector('.st').setAttribute('d', h.d || '');
      const x = el.querySelector('text'); if (x) x.textContent = h.s ?? h.n ?? '';
      if (h.s !== undefined) { const w = Math.max(38, h.s.length * 7.4 + 14), r = el.querySelector('.dot'); r.setAttribute('width', f1(w)); r.setAttribute('x', f1(-w / 2)); }
    }
    this._at = Object.fromEntries(hs.map(h => [h.id, [h.x, h.y]]));
    this._values(); this._say(d ? d.id : null); this._now();
  }
  // what goes on now, in the drawing (each second)
  _now() {
    if (!this._svg || !this._g.now || !this._s.live) return;
    const l = this._s.live(), n = this._g.now(l, this._v, this._c, (k, v) => this.t(k, v)), g = this._svg.querySelector('.nw'), el = this.shadowRoot.querySelector('.nowl');
    if (g.innerHTML !== (n ? n.mark : '')) g.innerHTML = n ? n.mark : '';
    el.innerHTML = n ? n.say : ''; el.classList.toggle('idle', !l || l.state !== 'short');
  }
  _say(id, at) { const el = this.shadowRoot.querySelector('.say span'), s = this._g.say(this._v, (k, v) => this.t(k, v), id, at, this._env(), k => this._label(k)); if (s) el.innerHTML = s; else el.textContent = this._off ? '' : this.t('hint'); }
  _wire(g) {
    // the pointer is held by the box around the drawing, so a point is not lost when the finger runs ahead of it
    const at = ev => { const r = g.getBoundingClientRect(), k = this._c.W / (r.width || 1); return [(ev.clientX - r.left) * k, (ev.clientY - r.top) * k]; }, num = id => this._s.graph === 'curve' ? Number(id) : id;
    g.addEventListener('pointerdown', ev => {
      const pt = ev.target.closest && ev.target.closest('.pt');
      if (!pt || this._off || ev.button) return;
      ev.preventDefault();
      const id = num(pt.dataset.h), [x, y] = at(ev), p = this._at[id];
      this._drag = { id, el: pt, dx: p[0] - x, dy: p[1] - y, was: this._v, p: ev.pointerId };
      pt.classList.add('on');
      try { g.setPointerCapture(ev.pointerId); } catch (e) { /* the pointer is gone already */ }
      this._draw();
    });
    g.addEventListener('pointermove', ev => {
      const [x, y] = at(ev), d = this._drag;
      if (d) {
        if (ev.pointerId !== d.p) return;
        this._v = { ...this._v, ...this._g.move(d.id, x + d.dx, y + d.dy, this._v, this._c, this._env(), this._s.limits || {}) }; this._draw(); return;
      }
      if (!this._svg) return;
      const over = ev.target.closest && ev.target.closest('.pt'), h = this._g.hover && this._g.hover(x, y, this._v, this._c);
      this._svg.querySelector('.hv').innerHTML = h && !over ? h.mark : ''; this._say(over ? num(over.dataset.h) : null, h && !over ? h.at : undefined);
    });
    const end = keep => ev => {
      const d = this._drag; if (!d || ev.pointerId !== d.p) return;
      this._drag = null; d.el.classList.remove('on');
      if (!keep) this._v = d.was; else if (JSON.stringify(d.was) !== JSON.stringify(this._v)) this._tell({});
      this._draw();
    };
    g.addEventListener('pointerup', end(true)); g.addEventListener('pointercancel', end(false));
    g.addEventListener('pointerleave', () => { if (this._drag || !this._svg) return; this._svg.querySelector('.hv').innerHTML = ''; this._say(null); });
  }
}

// in Home Assistant's form: the fields a drawing shows go into one part of the form (its ``name`` empty: it gets and
// gives the values of the whole section). ``o``: {label(f), help(f), errors, data(), step}
function withGraphics(fields, o) {
  const subs = o.subs || new Set();
  const make = list => {
    let out = list;
    for (const [graph, g] of Object.entries(GRAPHS)) {
      const mine = out.filter(f => g.keys.includes(f.name)), names = mine.map(f => f.name);
      if (!(g.need || g.keys).every(k => names.includes(k))) continue;
      const get = fn => Object.fromEntries(mine.map(f => [f.name, fn(f)])), num = f => (f.selector || {}).number || {};
      const item = { name: '', type: 'homeems_graphic', graph, fields: names, subs, live: o.live, env: () => ({ data: o.data(), cooling: o.step === 'cooling' }), labels: graph === 'curve' ? {} : get(o.label), helps: get(o.help), errors: Object.fromEntries(names.filter(k => (o.errors || {})[k]).map(k => [k, o.error(o.errors[k])])),
        units: get(f => num(f).unit_of_measurement || ''), limits: Object.fromEntries(mine.filter(f => num(f).max !== undefined).map(f => [f.name, [num(f).min, num(f).max]])), defaults: get(f => f.default ?? (f.description || {}).suggested_value) };
      const at = out.findIndex(f => names.includes(f.name));
      out = out.filter(f => !names.includes(f.name)); out.splice(at, 0, item);
    }
    return out;
  };
  return make(fields).map(f => f.type === 'expandable' ? { ...f, ...(f.name === 'sun_curve' ? { expanded: true } : {}), schema: make(f.schema || []) } : f);
}

if (!customElements.get('homeems-graphic')) {
  customElements.define('homeems-graphic', HomeEMSGraphic);
  customElements.define('ha-form-homeems_graphic', class extends HomeEMSGraphic {}); // the name Home Assistant's form looks for
}
window.__homeemsGraphics = { GRAPHS, TEXT, withGraphics, curveAt, curveMove, curvePoints, secs, isLow, priceAt, shareAt };
})();
