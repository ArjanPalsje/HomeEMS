'use strict';
// The settings that are drawn (homeems-graphics.js): which fields they take, and what dragging gives.
const test = require('node:test');
const assert = require('node:assert');
const path = require('node:path');
const fs = require('node:fs');

global.window = {};
global.HTMLElement = class {};
const elements = {};
global.customElements = { get: () => false, define: (name, cls) => { elements[name] = cls; } };
// eslint-disable-next-line no-eval
eval(fs.readFileSync(path.join(__dirname, '../../custom_components/homeems/frontend/homeems-graphics.js'), 'utf8'));
const { GRAPHS, TEXT, withGraphics, curveAt, curveMove, curvePoints, secs, isLow, priceAt, shareAt } = window.__homeemsGraphics;
const FORMS = JSON.parse(fs.readFileSync(path.join(__dirname, 'forms.json'), 'utf8'));
const opt = { data: () => ({}), label: f => f.name, help: () => '', errors: {}, error: x => x };
const all = list => list.flatMap(f => f.type === 'expandable' ? all(f.schema) : [f]);

test('the curve of too little sun: as the control follows it, and dragged within bounds', () => {
  const D = curvePoints({});
  assert.deepStrictEqual(D, [[50, 600], [100, 200], [300, 60], [800, 20]]); // the defaults of const.py
  assert.deepStrictEqual([20, 50, 100, 300, 800, 1400].map(w => Math.round(curveAt(w, D))), [600, 600, 200, 60, 20, 20]);
  assert.strictEqual(curveAt(200, D), curveAt(200, [...D].reverse()));
  assert.strictEqual(Math.round(curveAt(200, D)), 94); // tests/ha/test_sun_charging.py: the same number
  assert.deepStrictEqual(curveMove(D, 1, 152, 143), [150, 140]); // whole steps
  assert.deepStrictEqual(curveMove(D, 1, 9000, 1), [295, 60]); // not past the next point
  assert.deepStrictEqual(curveMove(D, 1, 1, 9000), [55, 600]); // nor past the one before
  assert.deepStrictEqual(curveMove(D, 3, 9000, 1), [5000, 5]);
  assert.deepStrictEqual(curvePoints({ ev_sun_short_w_2: 120, ev_sun_short_s_2: '' })[1], [120, 200]);
  assert.deepStrictEqual([20, 60, 95, 600, 3600, 3700].map(s => secs(s, 'h')), ['20 s', '1 min', '1 min 35 s', '10 min', '1 h', '1 h 1 min']);
});

test('what goes on now in the curve: a dot on the axis at the shortfall, and the time used up to the line', () => {
  const g = GRAPHS.curve, v = g.defaults, c = g.scale(v, 600), t = (k, x = {}) => TEXT.en[k].replace(/\{(\w+)\}/g, (_, n) => x[n]);
  const dot = l => g.now({ state: 'short', then: 'stop', left: 45, ...l }, v, c, t).mark.match(/class="nu" d="M([\d.]+),[\d.]+V([\d.]+)".*class="nd" cx="([\d.]+)" cy="([\d.]+)"/).slice(1).map(Number);
  const [x, y, dx, dy] = dot({ w: 300, used: .5 });
  assert.ok(dx === x && Math.abs(dy - c.B) < .1);
  assert.ok(Math.abs(c.w(x) - 300) < 3 && Math.abs(c.s(y) - 30) < 1);
  assert.ok(Math.abs(c.s(dot({ w: 300, used: 1 })[1]) - 60) < 1);
  assert.ok(dot({ w: 9000, used: 0 })[0] <= c.R && dot({ w: 1, used: 0 })[1] <= c.B); // never outside the drawing
  assert.match(g.now({ state: 'short', then: 'stop', w: 300, used: .5, left: 45 }, v, c, t).say, /300 W.*stops in.*45 s/);
  assert.strictEqual(g.now({ state: 'ok' }, v, c, t).mark, '');
  assert.strictEqual(g.now(null, v, c, t), null);
});

test('every drawing takes its fields out of the real forms, and none gets lost', () => {
  const seen = new Set();
  for (const [name, form] of Object.entries(FORMS)) {
    const was = all(form).map(f => f.name), out = all(withGraphics(form, opt)), items = out.filter(f => f.type === 'homeems_graphic');
    items.forEach(i => { seen.add(i.graph); assert.strictEqual(i.name, ''); assert.deepStrictEqual(Object.keys(i.helps).sort(), [...i.fields].sort()); });
    assert.deepStrictEqual(out.flatMap(f => f.type === 'homeems_graphic' ? f.fields : [f.name]).sort(), [...was].sort(), name);
  }
  assert.deepStrictEqual([...seen].sort(), Object.keys(GRAPHS).sort());
  // only with the fields it needs: without the upper limit no battery is drawn
  assert.deepStrictEqual(withGraphics([{ name: 'min_soc' }], opt), [{ name: 'min_soc' }]);
  assert.deepStrictEqual(withGraphics(FORMS.ev_charger, { ...opt, errors: { min_current_a: 'min_above_max' } }).find(f => f.graph === 'current').errors, { min_current_a: 'min_above_max' });
  assert.deepStrictEqual(Object.keys(TEXT.en), Object.keys(TEXT.nl));
});

// each handle of each drawing: where it is drawn is the value it has, anywhere it is dragged stays within the field
const START = { battery: { min_soc: 10, care_min_soc: 20, care_max_soc: 80, max_soc: 100 }, refill: { guard_refill_low: 5, guard_refill_to: 15 }, trade: { trade_reserve_soc: 30 }, car: { default_target_soc: 80, ev_hard_limit: 90 }, current: { min_current_a: 6, max_current_a: 16 },
  comfort: { min_temperature: 18, max_temperature: 22 }, tariff: { fixed_normal_price: 0.3, fixed_low_price: 0.25, low_start: '23:00:00', low_end: '07:00:00' }, price: { cheap_share_pct: 25, boost_offset: 1, expensive_share_pct: 25, eco_offset: 1 }, sun: { solar_tilt: 35, solar_azimuth: 180 },
  history: { history_days: 14, weekday_weight: 2, recent_weight: 2 }, curve: GRAPHS.curve.defaults };
test('dragging: a handle that is let go where it is keeps its value, and one dragged away stays within bounds', () => {
  for (const [g, G] of Object.entries(GRAPHS)) for (const W of [286, 720]) for (const cooling of [false, true]) {
    const v = START[g], env = { data: v, lang: 'nl', cooling, unit: '°C' }, form = Object.values(FORMS).find(f => (G.need || G.keys).every(k => all(f).some(x => x.name === k))), lim = withGraphics(form, opt).flatMap(f => f.graph ? [f] : f.schema || []).find(f => f.graph === g).limits, c = G.scale(v, W, env, lim), t = (k, x = {}) => (TEXT.nl[k] ?? k).replace(/\{(\w+)\}/g, (_, y) => x[y] ?? '');
    const { bg, hs } = G.draw(v, c, t, env);
    assert.ok(!/NaN|undefined|Infinity/.test(bg + JSON.stringify(hs)), g + ': ' + (bg.match(/.{60}(NaN|undefined|Infinity).{20}/) || [''])[0]);
    for (const h of hs) {
      const same = { ...v, ...G.move(h.id, h.x, h.y, v, c, env, lim) };
      for (const k of Object.keys(v)) assert.ok(typeof v[k] === 'string' ? same[k] === v[k] : Math.abs(same[k] - v[k]) <= (k.endsWith('_pct') ? 2.5 : 0.011 * Math.max(1, v[k])), `${g} ${h.id} ${k}: ${v[k]} -> ${same[k]}`);
      for (const [x, y] of [[-500, -500], [2000, 2000], [-500, 2000], [2000, -500], [W / 2, 90]]) {
        const n = { ...v, ...G.move(h.id, x, y, v, c, env, lim) };
        for (const k of Object.keys(n)) if (typeof n[k] === 'number') assert.ok(isFinite(n[k]) && (!lim[k] || (n[k] >= lim[k][0] && n[k] <= lim[k][1])), `${g} ${k} = ${n[k]}`); else assert.match(n[k], /^([01]\d|2[0-3]):[0-5]\d:00$/);
        if (g === 'battery') assert.ok(n.min_soc <= n.care_min_soc && n.care_min_soc <= n.care_max_soc && n.care_max_soc <= n.max_soc);
        if (g === 'current') assert.ok(n.min_current_a < n.max_current_a);
        if (g === 'price') assert.ok(n.cheap_share_pct + n.expensive_share_pct <= 100);
        assert.ok(!/NaN|undefined/.test(G.draw(n, c, t, env).bg + G.say(n, t, h.id, undefined, env, k => k)), g);
      }
    }
  }
});

test('the low tariff over midnight, and the share of cheap hours', () => {
  assert.deepStrictEqual([0, 420, 1379, 1380].map(m => isLow(m, 1380, 420)), [true, false, false, true]);
  assert.deepStrictEqual([0, 60, 300].map(m => isLow(m, 60, 300)), [false, true, false]);
  for (const s of [0, 25, 50, 75, 100]) assert.strictEqual(shareAt(priceAt(s)), s);
});
test('a drawing nobody sees does not ask what goes on now', () => {
  const el = Object.assign(new elements['homeems-graphic'](), { _svg: {}, _g: GRAPHS.curve });
  let asked = 0;
  el._s = { live: () => { asked++; throw new Error('asked'); } };
  global.document = { hidden: false };
  el.clientWidth = 0; el._now(); // on a tab that is not shown
  el.clientWidth = 600; document.hidden = true; el._now();
  assert.strictEqual(asked, 0);
  document.hidden = false;
  assert.throws(() => el._now(), /asked/);
});
