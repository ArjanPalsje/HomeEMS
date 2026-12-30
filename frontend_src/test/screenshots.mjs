// Screenshots for the README, taken from the test harness (plan-harness.html with made-up data), never from a real
// Home Assistant. Needs Chrome or Edge and a static server in the folder above the repository:
//   python -m http.server 8765 --bind 127.0.0.1        (in the folder that holds HomeEMS/)
//   node frontend_src/test/screenshots.mjs [name ...]  (from the repository; no name: all of them)
// No packages: it drives the browser over the DevTools protocol (Node 22+ has fetch and WebSocket built in).
import { spawn } from 'node:child_process';
import { mkdirSync, writeFileSync, existsSync, mkdtempSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const OUT = join(here, '..', '..', 'docs', 'images');
const BASE = process.env.HARNESS || 'http://127.0.0.1:8765/HomeEMS/frontend_src/test/plan-harness.html';
const PORT = Number(process.env.PORT) || 9333; // another one for each run at the same time
const BROWSERS = [
  process.env.CHROME,
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/usr/bin/google-chrome', '/usr/bin/chromium',
].filter(Boolean);

const sleep = ms => new Promise(r => setTimeout(r, ms));

// in the page: find an element through the shadow roots
const FIND = `window.__find = (pred) => { let hit = null; const walk = r => { for (const e of r.querySelectorAll('*')) {
  if (!hit && pred(e)) hit = e; if (e.shadowRoot) walk(e.shadowRoot); } }; walk(document); return hit; };
window.__tag = (t, i = 0) => { const all = []; const walk = r => { for (const e of r.querySelectorAll('*')) {
  if (e.tagName === t.toUpperCase()) all.push(e); if (e.shadowRoot) walk(e.shadowRoot); } }; walk(document); return all[i] || null; };`;

// each shot: the page (query), the width, what to do first (in the page), and what to capture (an element or the page)
const PANEL = sel => `(async () => { const p = document.querySelector('homeems-panel');
  const b = [...p.shadowRoot.querySelectorAll('button')].find(b => b.dataset && (b.dataset.tab === '${sel}'));
  if (b) b.click(); else location.hash = '${sel}'; await new Promise(r => setTimeout(r, 1500)); })()`;
// the step-by-step setup at one of its steps, ``more`` afterwards (in there: s = the settings, r = its shadow root)
const GUIDE = (step, more = '', done = {}) => PANEL('settings') + `.then(async () => { const s = __tag('homeems-settings'), r = s.shadowRoot, wait = ms => new Promise(x => setTimeout(x, ms));
  for (let i = 0; i < 30 && s._busy; i++) await wait(100);
  s._guide = { at: 'welcome', done: ${JSON.stringify(done)} }; s._gTo('${step}', true); await wait(900); ${more} await wait(500); })`;
const NEXT = `[...r.querySelectorAll('button')].find(b => /^(Next|Save and go on|Save)$/.test(b.textContent.trim())).click(); await wait(1000);`;
const ADD = `r.querySelector('[data-gopen="new:battery"]').click(); await wait(1200);`;
const READY = Object.fromEntries(['grid', 'meters', 'tariff', 'solar', 'battery', 'ev_charger', 'vehicle', 'appliance', 'forecast', 'planning', 'order', 'gorder', 'smart', 'notify', 'display'].map(k => [k, 'ok']));
const UNTIL = n => Object.fromEntries(Object.entries(READY).slice(0, n)), WIDE = { w: 1000, page: true, dsf: 1.5 };
const HOUSES = ['modern', 'barn', 'brick', 'apartment', 'small', 'semi_brick', 'semi_modern', 'terraced_brick', 'terraced_modern'];
const SHOTS = [
  { name: 'setup-grid', q: '?panel&set&guide&empty', ...WIDE, before: GUIDE('grid'), maxH: 900 },
  { name: 'setup-tariff', q: '?panel&set&guide&empty', ...WIDE, before: GUIDE('tariff', NEXT, UNTIL(2)), maxH: 900 },
  { name: 'setup-question', q: '?panel&set&guide&empty', ...WIDE, before: GUIDE('battery', '', UNTIL(4)), maxH: 560 },
  { name: 'setup-device', q: '?panel&set&guide&empty', ...WIDE, before: GUIDE('battery', ADD, UNTIL(4)), maxH: 620 },
  { name: 'setup-battery', q: '?panel&set&guide&empty', ...WIDE, before: GUIDE('battery', ADD + NEXT, UNTIL(4)), maxH: 900 },
  { name: 'setup-order', q: '?panel&set&guide', ...WIDE, before: GUIDE('order', '', UNTIL(10)), maxH: 760 },
  { name: 'setup-smart', q: '?panel&set&guide', ...WIDE, before: GUIDE('smart', '', UNTIL(12)), maxH: 900 },
  { name: 'setup-done', q: '?panel&set&guide', ...WIDE, before: GUIDE('done', '', READY), maxH: 900 },
  { name: 'setup-phone', q: '?panel&set&guide&empty', w: 390, h: 800, dsf: 2, page: true, before: GUIDE('ev_charger', '', UNTIL(5)), maxH: 800 },
  { name: 'settings-battery', q: '?panel&set&guide', w: 1100, h: 2600, before: PANEL('settings') + `.then(async () => { const s = __tag('homeems-settings');
      s.shadowRoot.querySelector('[data-sel^="s:b1"]').click(); await new Promise(r => setTimeout(r, 1200));
      s.shadowRoot.querySelector('ha-form details[data-s="limits"]').open = true; await new Promise(r => setTimeout(r, 300)); })`,
    el: `__tag('homeems-settings').shadowRoot.querySelector('ha-form details[data-s="limits"]')`, pad: 0 },
  ...HOUSES.map(h => ({ name: 'house-' + h, q: `?cards&house=${h}&wx=${h === 'barn' ? 'clear-night&night&charging' : 'sunny'}`, w: 1300, dark: h === 'barn', el: `__tag('homeems-flow-card').shadowRoot.querySelector('.scene')`, pad: 0 })),
  { name: 'overview', q: '?panel', w: 1440, before: PANEL('overview'), page: true, maxH: 1480 },
  { name: 'overview-dark', q: '?panel', w: 1440, dark: true, before: PANEL('overview'), page: true, maxH: 1100 },
  { name: 'planning', q: '?panel', w: 1440, before: PANEL('planning'), page: true, maxH: 1400 },
  { name: 'devices', q: '?panel', w: 1440, before: PANEL('devices'), page: true },
  { name: 'charging', q: '?panel&cal', w: 1440, before: PANEL('charging') + `.then(async () => { const c = __tag('homeems-calendar-card');
      if (c && !c.open) c._toggle(); await new Promise(r => setTimeout(r, 1200)); })`, page: true, maxH: 1480 },
  { name: 'history', q: '?panel', w: 1440, before: PANEL('history'), page: true },
  { name: 'insight', q: '?panel', w: 1440, before: PANEL('advanced'), page: true, maxH: 1400 },
  { name: 'notifications', q: '?panel&notices', w: 1440, before: PANEL('notices'), page: true, maxH: 560 },
  { name: 'settings', q: '?panel&set&guide', w: 1440, before: PANEL('settings'), page: true, maxH: 1000 },
  { name: 'settings-order', q: '?panel&set&guide', w: 1440, before: PANEL('settings') + `.then(async () => { const s = __tag('homeems-settings');
      s.shadowRoot.querySelector('[data-sel="order"]').click(); await new Promise(r => setTimeout(r, 900)); })`, page: true, maxH: 900 },
  { name: 'calendar', q: '?panel&cal', w: 1440, before: PANEL('charging') + `.then(async () => { const c = __tag('homeems-calendar-card');
      if (c && !c.open) c._toggle(); await new Promise(r => setTimeout(r, 1200)); c.scrollIntoView(); })`, el: `__tag('homeems-calendar-card')` },
  { name: 'calendar-event', q: '?panel&cal', w: 1100, h: 900, before: PANEL('charging') + `.then(async () => { const c = __tag('homeems-calendar-card');
      if (c && !c.open) c._toggle(); await new Promise(r => setTimeout(r, 1200));
      c._open(c._events.find(e => e.location && !e.rrule) || c._events[0]); await new Promise(r => setTimeout(r, 900)); })`,
    el: `document.querySelector('homeems-calendar-dialog').shadowRoot.querySelector('.sheet')`, pad: 0 },
  { name: 'flow-day', q: '?cards&wx=sunny', w: 1300, el: `__tag('homeems-flow-card')` },
  { name: 'flow-night', q: '?cards&wx=clear-night&night&semi', w: 1300, dark: true, el: `__tag('homeems-flow-card')` },
  { name: 'flow-rain', q: '?cards&wx=rainy&terraced&charging', w: 1300, el: `__tag('homeems-flow-card')` },
  { name: 'charger-card', q: '?cards', w: 1300, el: `__tag('homeems-charger-card')` },
  { name: 'battery-budget', q: '?cards', w: 1300, el: `__tag('homeems-battery-budget-card')` },
  { name: 'battery-card', q: '?cards', w: 1300, el: `__tag('homeems-battery-card')` },
  { name: 'price-card', q: '?cards', w: 1300, el: `__tag('homeems-price-card')` },
  { name: 'price-heatmap', q: '?cards', w: 1300, el: `__tag('homeems-price-heatmap-card')` },
  { name: 'appliance-card', q: '?cards', w: 1300, el: `__tag('homeems-appliance-card')` },
  { name: 'usage-card', q: '?cards', w: 1300, el: `__tag('homeems-usage-card')` },
  { name: 'status-card', q: '', w: 1300, el: `__tag('homeems-status-card')` },
  { name: 'plan-card', q: '', w: 1300, el: `__tag('homeems-plan-card')` },
  { name: 'schedule-card', q: '', w: 1300, el: `__tag('homeems-schedule-card')` },
  { name: 'compact-card', q: '?compact', w: 1300, el: `document.getElementById('cc360')`, pad: 0 },
  // the EV report card is left out: it reads Home Assistant's recorder, which the harness does not imitate
];

async function cdp(wsUrl) {
  const ws = new WebSocket(wsUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let id = 0; const wait = new Map();
  ws.onmessage = m => { const d = JSON.parse(m.data); if (d.id && wait.has(d.id)) { wait.get(d.id)(d); wait.delete(d.id); } };
  const send = (method, params = {}) => new Promise((res, rej) => { const i = ++id; wait.set(i, d => d.error ? rej(new Error(method + ': ' + d.error.message)) : res(d.result)); ws.send(JSON.stringify({ id: i, method, params })); });
  return { send, close: () => ws.close() };
}

async function main() {
  const only = process.argv.slice(2);
  const exe = BROWSERS.find(p => existsSync(p));
  if (!exe) throw new Error('No Chrome or Edge found: set CHROME to its path');
  mkdirSync(OUT, { recursive: true });
  const profile = mkdtempSync(join(tmpdir(), 'homeems-shots-'));
  const br = spawn(exe, ['--headless=new', `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`, '--hide-scrollbars',
    '--no-first-run', '--no-default-browser-check', '--force-color-profile=srgb', '--lang=en-US', 'about:blank'], { stdio: 'ignore' });
  try {
    let ver;
    for (let i = 0; i < 50 && !ver; i++) { try { ver = await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json(); } catch { await sleep(200); } }
    if (!ver) throw new Error('The browser did not start');
    const tab = await (await fetch(`http://127.0.0.1:${PORT}/json/new?about:blank`, { method: 'PUT' })).json();
    const c = await cdp(tab.webSocketDebuggerUrl);
    await c.send('Page.enable'); await c.send('Runtime.enable');
    await c.send('Emulation.setTimezoneOverride', { timezoneId: 'Europe/Amsterdam' });
    for (const s of SHOTS) {
      if (only.length && !only.includes(s.name)) continue;
      const dsf = s.dsf || (s.page ? 1 : 2);
      await c.send('Emulation.setDeviceMetricsOverride', { width: s.w, height: s.h || 1000, deviceScaleFactor: dsf, mobile: false });
      await c.send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: s.dark ? 'dark' : 'light' }] });
      await c.send('Page.navigate', { url: BASE + s.q + (s.q ? '&' : '?') + 'shot=' + Date.now() });
      await sleep(2500);
      const ev = async expr => (await c.send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true })).result.value;
      await ev(FIND);
      if (s.dark) { await ev(`document.getElementById('dark').click()`); await sleep(500); }
      if (s.before) { await ev(s.before); await sleep(800); }
      // the harness' own buttons stay out of the picture
      await ev(`(() => { const b = document.querySelector('.bar'); if (b) b.style.display = 'none'; })()`);
      await sleep(600);
      let clip;
      if (s.page) {
        const h = await ev(`Math.max(document.documentElement.scrollHeight, document.body.scrollHeight,
          (() => { const p = document.querySelector('homeems-panel'); return p ? p.scrollHeight : 0; })())`);
        clip = { x: 0, y: 0, width: s.w, height: Math.min(h, s.maxH || 4000), scale: 1 };
        await c.send('Emulation.setDeviceMetricsOverride', { width: s.w, height: clip.height, deviceScaleFactor: dsf, mobile: false });
        await sleep(900);
      } else {
        const r = await ev(`(() => { const e = ${s.el}; if (!e) return null; e.scrollIntoView({ block: 'start' }); const r = e.getBoundingClientRect();
          return { x: r.left + scrollX, y: r.top + scrollY, w: r.width, h: r.height }; })()`);
        if (!r || !r.w) { console.log('skip (not found):', s.name); continue; }
        const pad = s.pad ?? 8;
        clip = { x: Math.max(0, r.x - pad), y: Math.max(0, r.y - pad), width: r.w + 2 * pad, height: r.h + 2 * pad, scale: 1 };
      }
      const shot = await c.send('Page.captureScreenshot', { format: 'png', clip, captureBeyondViewport: true });
      writeFileSync(join(OUT, s.name + '.png'), Buffer.from(shot.data, 'base64'));
      console.log('saved', s.name, `${Math.round(clip.width)}x${Math.round(clip.height)}`);
    }
    c.close();
  } finally { br.kill(); }
}
main().catch(e => { console.error(e); process.exit(1); });
