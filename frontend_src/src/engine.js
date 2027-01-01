/* ==========================================================================
 * ENGINE — pure calculation code (no DOM, no Home Assistant).
 * All times are epoch milliseconds (UTC). Energy in kWh, power in W,
 * prices in EUR/kWh. Nothing in here rounds except the explicit
 * report-level rounding in buildReport().
 * ========================================================================== */
const Engine = (() => {
  'use strict';

  const Q = 15 * 60 * 1000;           // one price quarter
  const MIN = 60 * 1000;
  const EPS_KWH = 0.0005;             // below half a Wh counts as "no energy"

  const DEFAULTS = {
    session_pause_minutes: 10,        // pauses shorter than this do not split a session
    power_threshold_w: 100,           // power above this = actively charging
    max_spread_minutes: 5,            // meter step spread window when nothing better is known
    max_power_kw: 25,                 // a meter step implying more than this is implausible
    min_session_kwh: 0.05,            // smaller clusters are reported as stray energy
    stale_price_minutes: 60,          // a price older than this for a quarter is suspicious
    large_gap_minutes: 30,            // meter gaps longer than this are reported
    charging_states: ['charging', 'laden', 'lädt', 'laedt', 'ladend', 'charge', '2'],
    // a status in this list means no car is plugged in; any other known status means one is (a session runs
    // from plugging in to unplugging, pauses included)
    unplugged_states: ['idle', '1', 'disconnected', 'not connected', 'not_connected', 'unplugged', 'no car', 'nocar',
      'available', 'ready', 'standby', 'niet verbonden', 'geen auto', 'off', 'false'],
    plug_merge_minutes: 2,            // a status blip shorter than this does not end a plugged-in session
  };

  const floorQ = t => Math.floor(t / Q) * Q;

  /* ---------------------------------------------------------------- units */
  function energyFactor(unit) {
    const u = String(unit || '').trim().toLowerCase();
    if (u === 'kwh') return 1;
    if (u === 'wh') return 0.001;
    if (u === 'mwh') return 1000;
    return null;
  }
  function powerFactor(unit) {
    const u = String(unit || '').trim().toLowerCase();
    if (u === 'w') return 1;
    if (u === 'kw') return 1000;
    return null;
  }
  const isNum = v => v !== null && v !== '' && isFinite(Number(v));
  // Price units -> factor to <currency>/kWh. Accepts EUR/kWh, €/kWh, ct/kWh, c/kWh, cent/kWh, EUR/MWh, €/MWh, EUR/Wh
  // (and the same with the configured currency code or symbol). null: not a price per energy we know; '' (no unit)
  // is not guessed either.
  const CUR_SYMBOLS = { EUR: '€', USD: '$', GBP: '£', CHF: 'chf', SEK: 'kr', NOK: 'kr', DKK: 'kr', PLN: 'zł', CZK: 'kč', HUF: 'ft', JPY: '¥', INR: '₹', RON: 'lei', BGN: 'лв' };
  function priceUnitFactor(unit, currency) {
    const u = String(unit || '').trim().toLowerCase().replace(/\s+/g, '').replace(/^€/, 'eur').replace(/^\u20ac/, 'eur');
    const m = /^([^/]+)\/(k?wh|mwh)$/.exec(u);
    if (!m) return null;
    const cur = String(currency || 'EUR').toLowerCase(), sym = String(CUR_SYMBOLS[String(currency || 'EUR').toUpperCase()] || '').toLowerCase();
    const money = m[1];
    let mf = null;
    if (money === cur || money === 'eur' && cur === 'eur' || (sym && money === sym)) mf = 1;
    else if (['ct', 'c', 'cent', 'cents', 'eurocent', 'eurct', 'p', 'pence', 'öre', 'øre', 'ore', 'gr', 'rp', 'haléř'].includes(money)) mf = 0.01;
    if (mf === null) return null;
    const ef = { wh: 1000, kwh: 1, mwh: 0.001 }[m[2]];
    return mf * ef;
  }
  // Which series a tariff form needs: the fixed compensation is kWh x a fixed price, without a price entity.
  function requiredSeries(model) {
    return { energy: true, price: model === 'variable' || model === 'fixed_plus' };
  }

  /* ------------------------------------------------- normalise HA history */
  // HA history rows: {s|state, lu|last_updated, lc|last_changed, a|attributes}
  function rowTime(r) {
    const v = r.lu ?? r.last_updated ?? r.lc ?? r.last_changed;
    if (typeof v === 'number') return v * 1000;
    return Date.parse(v);
  }
  function rowState(r) { return r.s ?? r.state; }
  function rowAttr(r) { return r.a ?? r.attributes ?? null; }

  function normalizeEnergy(rows, factor) {
    const out = [];
    for (const r of rows || []) {
      const t = rowTime(r), s = rowState(r);
      if (!isFinite(t)) continue;
      const x = isNum(s) ? { t, v: Number(s) * factor } : { t, v: null };
      if (r.h) x.h = r.h === 1 ? 3600000 : r.h;   // from statistics: the length of its period (ms)
      out.push(x);
    }
    return dedupe(out);
  }
  // One car charging with more than one tag (card), each with its own cumulative meter: one meter of them all, each
  // reading the sum of the latest of every meter, labelled with the tag whose meter moved. A step of this meter is the
  // step of that one tag, so every piece (and so every session) knows which tag charged it. `meters`: [{tag, series}]
  // (normalised). A meter before its first reading counts as its first reading; an unavailable reading of one meter
  // of several is skipped (the others go on).
  function mergeMeters(meters) {
    const list = (meters || []).filter(m => m && m.series);
    if (list.length === 1) return list[0].series.map(p => Object.assign({}, p, { tag: list[0].tag }));
    const last = list.map(m => { const f = m.series.find(p => p.v !== null); return f ? f.v : 0; });
    const all = [];
    list.forEach((m, k) => m.series.forEach(p => { if (p.v !== null) all.push({ k, p }); }));
    all.sort((a, b) => a.p.t - b.p.t || a.k - b.k);
    const out = [];
    for (const { k, p } of all) {
      last[k] = p.v;
      const x = { t: p.t, v: last.reduce((a, v) => a + v, 0), tag: list[k].tag };
      if (p.h) x.h = p.h;
      if (out.length && out[out.length - 1].t === p.t) out[out.length - 1] = x; else out.push(x);
    }
    return out;
  }
  function normalizePower(rows, factor) {
    return normalizeEnergy(rows, factor);
  }
  function normalizeStatus(rows, chargingStates) {
    const set = (chargingStates || DEFAULTS.charging_states).map(s => String(s).toLowerCase());
    const out = [];
    for (const r of rows || []) {
      const t = rowTime(r), s = String(rowState(r) ?? '').toLowerCase();
      if (!isFinite(t)) continue;
      const unknown = s === 'unavailable' || s === 'unknown' || s === '';
      out.push({ t, v: unknown ? null : set.includes(s) });
    }
    return dedupe(out);
  }
  // The same status as plugged in (true) / not (false); null when unknown. Only of use when the status says both.
  function normalizePlug(rows, unpluggedStates) {
    const set = (unpluggedStates || DEFAULTS.unplugged_states).map(s => String(s).toLowerCase());
    const out = [];
    for (const r of rows || []) {
      const t = rowTime(r), s = String(rowState(r) ?? '').toLowerCase();
      if (!isFinite(t)) continue;
      const unknown = s === 'unavailable' || s === 'unknown' || s === '';
      out.push({ t, v: unknown ? null : !set.includes(s) });
    }
    const res = dedupe(out);
    return res.some(p => p.v === true) && res.some(p => p.v === false) ? res : null;
  }
  // Prices: the effective start of a price is the block timestamp attribute
  // when present, otherwise the change time snapped back to the quarter
  // boundary when the change happened within 5 minutes after it.
  // opts (optional): { factor: default factor to <currency>/kWh, currency }; a row that carries its own unit is
  // converted with that unit, a row whose unit is unknown has no price (v null, unit_error true).
  function normalizePrice(rows, opts) {
    const out = [];
    const conv = opts ? (opts.factor ?? 1) : 1;
    // in order of time; ``gap``: the moment it became unknown, after a known value (null: known)
    let gap = null, known = null;
    for (const r of (rows || []).slice().sort((x, y) => rowTime(x) - rowTime(y))) {
      const t = rowTime(r), s = rowState(r), a = rowAttr(r) || {};
      if (!isFinite(t)) continue;
      let k = conv, unitError = false;
      if (opts && opts.rowUnits !== false && a.unit_of_measurement) {
        const rf = priceUnitFactor(a.unit_of_measurement, opts.currency);
        if (rf === null) unitError = true; else k = rf;
      }
      let start = null;
      const ts = a.timestamp || (a.full_block && a.full_block.from);
      if (ts && isFinite(Date.parse(ts))) start = Date.parse(ts);
      if (start === null || Math.abs(start - t) > 2 * Q) {
        // a value just after the quarter began counts for the whole quarter; a drop-out from the moment it came, and
        // the value after one from the moment it was back, so neither wipes the price the quarter had
        const f = floorQ(t), has = isNum(s) && !unitError;
        start = !has ? t : (t - f) <= 5 * MIN && !(gap !== null && known !== null && gap >= f) ? f : t;
      }
      if (isNum(s) && !unitError) { known = t; gap = null; } else if (gap === null) gap = t;
      const p = { t: start, v: isNum(s) && !unitError ? Number(s) * k : null, raw_t: t };
      if (unitError) p.unit_error = true;
      out.push(p);
    }
    out.sort((a, b) => a.t - b.t || a.raw_t - b.raw_t);
    // keep the last record per effective start
    const res = [];
    for (const p of out) {
      if (res.length && res[res.length - 1].t === p.t) res[res.length - 1] = p; else res.push(p);
    }
    return res;
  }
  function dedupe(arr) {
    arr.sort((a, b) => a.t - b.t);
    const res = [];
    for (const p of arr) {
      const last = res[res.length - 1];
      if (last && last.t === p.t) { res[res.length - 1] = p; continue; }
      if (last && last.v === p.v) continue;            // unchanged value
      res.push(p);
    }
    return res;
  }

  /* -------------------------------------------- interval helpers (masks) */
  // series of {t, v:bool|null} -> [{s,e}] where v===true
  function boolIntervals(series, endT) {
    const out = [];
    for (let i = 0; i < series.length; i++) {
      if (series[i].v !== true) continue;
      const s = series[i].t;
      const e = i + 1 < series.length ? series[i + 1].t : endT;
      if (e > s) out.push({ s, e });
    }
    return mergeIntervals(out, 0);
  }
  function powerIntervals(series, thresholdW, endT) {
    return boolIntervals(series.map(p => ({ t: p.t, v: p.v === null ? null : p.v > thresholdW })), endT);
  }
  function mergeIntervals(list, gap) {
    const l = list.slice().sort((a, b) => a.s - b.s);
    const out = [];
    for (const iv of l) {
      const last = out[out.length - 1];
      if (last && iv.s - last.e <= gap) last.e = Math.max(last.e, iv.e);
      else out.push({ s: iv.s, e: iv.e });
    }
    return out;
  }
  function clipIntervals(list, s, e) {
    const out = [];
    for (const iv of list) {
      const a = Math.max(iv.s, s), b = Math.min(iv.e, e);
      if (b > a) out.push({ s: a, e: b });
    }
    return out;
  }
  // the integral of power (W·ms) over any [s,e], from a running sum: it is asked for every stretch of charging in a
  // history of many thousands of values
  function powerIntegrator(series) {
    const watts = i => Math.max(0, series[i].v || 0), sums = [0];
    for (let i = 1; i < series.length; i++) sums.push(sums[i - 1] + watts(i - 1) * (series[i].t - series[i - 1].t));
    const until = t => {
      let lo = 0, hi = series.length;   // the last value at or before t
      while (lo < hi) { const mid = (lo + hi) >> 1; if (series[mid].t <= t) lo = mid + 1; else hi = mid; }
      return lo ? sums[lo - 1] + watts(lo - 1) * (t - series[lo - 1].t) : 0;
    };
    return (s, e) => until(e) - until(s);
  }

  /* ------------------------------------------------ energy pieces model
   * A "piece" is energy known to have been delivered within [s,e] with a
   * uniform density. Each meter increment becomes one or more pieces.
   *   kind: 'measured'     consecutive meter readings close together
   *         'interpolated' spread over a longer gap using power/status data
   *         'assumed'      spread over a default window (no supporting data)
   * ------------------------------------------------------------------- */
  // the increments of a finer meter within [s,e]: only steps of at most `spread` (where it measured closely)
  function meterSteps(meter, s, e, spread) {
    const out = [];
    if (!meter || !meter.length) return out;
    // the first reading that can end a step inside [s,e] (the readings are in time order)
    let lo = 0, hi = meter.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (meter[mid].t <= s) lo = mid + 1; else hi = mid; }
    let prev = lo > 0 && meter[lo - 1].v !== null ? meter[lo - 1] : null;
    for (let i = lo; i < meter.length; i++) {
      const m = meter[i];
      if (m.v === null) { prev = null; continue; }
      if (m.t > e + spread) break;
      if (prev && m.v > prev.v && m.t - prev.t <= spread) {
        const a = Math.max(prev.t, s), b = Math.min(m.t, e);
        if (b > a) out.push({ s: a, e: b, kwh: (m.v - prev.v) * (b - a) / (m.t - prev.t) });
      }
      prev = m;
    }
    return out;
  }
  function buildPieces(energy, power, active, opts, issues, meter) {
    const o = Object.assign({}, DEFAULTS, opts);
    const spread = o.max_spread_minutes * MIN;
    const largeGap = o.large_gap_minutes * MIN;
    const pieces = [];
    const byPower = power && power.length ? { on: powerIntervals(power, o.power_threshold_w, Infinity), energy: powerIntegrator(power) } : null;
    let prev = null;
    let lastRateKw = null;             // implied power of the last measured step
    // implied power of the step following index i, when it is a short step
    const nextRate = i => {
      for (let j = i + 1; j < energy.length; j++) {
        if (energy[j].v === null) return null;
        const dt = energy[j].t - energy[j - 1].t, dv = energy[j].v - (energy[j - 1].v ?? NaN);
        if (!(dt > 0) || !(dv > 0)) { if (dv === 0) continue; return null; }
        return dt <= spread ? dv / (dt / 3600000) : null;
      }
      return null;
    };
    // place `dur` ms of charging backwards from `t`, inside the mask when given
    const backFill = (t, from, dur, mask) => {
      const ivs = mask ? clipIntervals(mask, from, t) : [{ s: from, e: t }];
      const out = [];
      let left = dur;
      for (let k = ivs.length - 1; k >= 0 && left > 0; k--) {
        const take = Math.min(left, ivs[k].e - ivs[k].s);
        out.push({ s: ivs[k].e - take, e: ivs[k].e });
        left -= take;
      }
      return left > 1 ? null : out.reverse();
    };
    for (let i = 0; i < energy.length; i++) {
      const p = energy[i];
      if (p.v === null) {
        // a short drop-out loses nothing (the next reading carries the energy); only a long one is worth a note
        let j = i + 1;
        while (j < energy.length && energy[j].v === null) j++;
        const back = j < energy.length ? energy[j].t : null;
        if (prev && (back === null ? true : back - p.t > largeGap) && (i === 0 || energy[i - 1].v !== null))
          issues.push({ level: 'warning', code: 'meter_unavailable', t: p.t,
            msg: 'Energy meter unavailable from ' + iso(p.t) + (back === null ? '' : ' to ' + iso(back)) });
        continue;
      }
      if (!prev) { prev = p; continue; }
      const d = p.v - prev.v;
      if (d < -EPS_KWH && -d < 0.5 * prev.v) {
        // a reading a little low for a moment (some chargers' meters do that): skip it, the meter goes on from prev
        const next = energy.slice(i + 1).find(x => x.v !== null);
        if (next && next.v >= prev.v - EPS_KWH) continue;
      }
      if (d < -EPS_KWH) {
        issues.push({ level: 'error', code: 'meter_decrease', t: p.t,
          msg: `Meter reading decreased by ${(-d).toFixed(3)} kWh at ${iso(p.t)} (reset or replaced meter). The step is ignored.` });
        prev = p; continue;
      }
      if (d <= 0) { prev = p; continue; }
      const gap = p.t - prev.t;
      let made = null;
      // hourly statistics: a meter reading at the end of each hour (unchanged hours dropped), so the step lies in
      // the hour before the reading
      const hourly = !!p.h;
      // timed by a finer meter (the charger's own, while this one counts a tag): the energy of this step where
      // that meter saw it, looking back up to half an hour when this meter reports late or in bursts
      if (!hourly && meter && meter.length) {
        let from = prev.t, fine = meterSteps(meter, from, p.t, spread), fineKwh = fine.reduce((a, x) => a + x.kwh, 0);
        for (let k = 0; k < 30 && fineKwh < 0.9 * d; k++) {
          from -= MIN; fine = meterSteps(meter, from, p.t, spread); fineKwh = fine.reduce((a, x) => a + x.kwh, 0);
        }
        if (fineKwh >= 0.5 * d) made = fine.map(x => ({ s: x.s, e: x.e, kwh: d * x.kwh / fineKwh, kind: 'measured', basis: 'meter' }));
      }
      if (made) {
        // timed above
      } else if (hourly) {
        made = [{ s: Math.max(prev.t, p.t - p.h), e: p.t, kwh: d, kind: 'hourly' }];
      } else if (gap <= spread) {
        made = [{ s: prev.t, e: p.t, kwh: d, kind: 'measured' }];
        lastRateKw = d / (gap / 3600000);
      } else {
        // Large gap. Preference: power history > local charging rate > status mask > assumed.
        if (byPower) {
          const inside = clipIntervals(byPower.on, prev.t, p.t).map(iv => ({ s: iv.s, e: iv.e, share: byPower.energy(iv.s, iv.e) }));
          const total = inside.reduce((s, iv) => s + iv.share, 0);
          if (total > 0) {
            made = inside.map(iv => ({ s: iv.s, e: iv.e, kwh: d * iv.share / total, kind: 'interpolated', basis: 'power' }))
                         .filter(x => x.kwh > 0);
          }
        }
        if (!made) {
          // The meter only logs changes: a long gap followed by a small step
          // usually means "idle, then charging resumed just before p.t".
          // Use the charging rate seen right after (or right before) the gap.
          const rate = nextRate(i) || lastRateKw;
          if (rate && rate > 0.05) {
            const dur = d / rate * 3600000;
            const parts = dur < gap ? backFill(p.t, prev.t, dur, active && active.length ? active : null) : null;
            if (parts && parts.length) {
              const tot = parts.reduce((a, x) => a + x.e - x.s, 0);
              made = parts.map(x => ({ s: x.s, e: x.e, kwh: d * (x.e - x.s) / tot, kind: 'interpolated' }));
            }
          }
        }
        if (!made && active && active.length) {
          const inside = clipIntervals(active, prev.t, p.t);
          const dur = inside.reduce((s, iv) => s + iv.e - iv.s, 0);
          if (dur > 0) made = inside.map(iv => ({ s: iv.s, e: iv.e, kwh: d * (iv.e - iv.s) / dur, kind: 'interpolated' }));
        }
        if (!made) {
          made = [{ s: Math.max(prev.t, p.t - spread), e: p.t, kwh: d, kind: 'assumed' }];
          if (d > 0.01) issues.push({ level: gap > largeGap ? 'warning' : 'info', code: 'gap_assumed', t: p.t,
            msg: `${d.toFixed(3)} kWh between ${iso(prev.t)} and ${iso(p.t)} without charging data; placed in the last ${o.max_spread_minutes} min before the reading.` });
        } else if (gap > largeGap && d > 0.1 && !hourly) {
          issues.push({ level: 'info', code: 'gap_interpolated', t: p.t,
            msg: `${d.toFixed(3)} kWh across a ${Math.round(gap / MIN)} min meter gap distributed using ${power && power.length ? 'power' : 'status'} history.` });
        }
      }
      // plausibility: a meter that reports in bursts (a few seconds apart) gives steps that, taken on their own,
      // imply far more power than the charger can give. The energy is right, only its timing is not: such a
      // piece is stretched back (never before the previous reading) to the charger's maximum power, quietly.
      for (const m of made) {
        if (p.tag) m.tag = p.tag;   // the tag whose meter made this step (one car with more tags)
        const h = (m.e - m.s) / 3600000;
        const kw = h > 0 ? m.kwh / h : Infinity;
        if (kw > o.max_power_kw && m.kwh > 0.05) {
          // back over the readings just before (a burst comes seconds after the one before it), at most the spread
          m.s = Math.max(m.e - o.max_spread_minutes * MIN, Math.min(m.s, m.e - m.kwh / o.max_power_kw * 3600000));
          const kw2 = m.kwh / Math.max(1e-9, (m.e - m.s) / 3600000);
          // still impossible within the spread: a real jump of the meter
          if (kw2 > o.max_power_kw * 1.05) {
            m.implausible = true;
            issues.push({ level: 'error', code: 'implausible_step', t: m.e,
              msg: `Meter step of ${m.kwh.toFixed(3)} kWh at ${iso(m.e)} implies ${kw2.toFixed(1)} kW (> ${o.max_power_kw} kW).` });
          }
        }
        pieces.push(m);
      }
      prev = p;
    }
    return pieces;
  }

  /* ------------------------------------------------------ sessions */
  const lastEnd = (pieces, from) => pieces.reduce((a, p) => Math.max(a, p.e), from);
  function detectSessions(pieces, activity, opts, issues, plugged) {
    const o = Object.assign({}, DEFAULTS, opts);
    const pause = o.session_pause_minutes * MIN;
    let windows;
    if (plugged && plugged.length) {
      // plugged in to unplugged is one session, however often the charging pauses in between
      windows = mergeIntervals(plugged, o.plug_merge_minutes * MIN).map(w => ({ s: w.s, e: w.e, pieces: [], source: 'activity', plug: true }));
    } else if (activity && activity.length) {
      windows = mergeIntervals(activity, pause).map(w => ({ s: w.s, e: w.e, pieces: [], source: 'activity' }));
    } else {
      windows = [];
    }
    const stray = [];
    for (const pc of pieces) {
      const mid = (pc.s + pc.e) / 2;
      const dist = x => mid < x.s ? x.s - mid : mid > x.e ? mid - x.e : 0;
      let w = null;
      for (const x of windows) if (dist(x) <= pause && (!w || dist(x) < dist(w))) w = x;
      if (w) w.pieces.push(pc); else stray.push(pc);
    }
    // stray energy (or everything when no activity source) -> meter-only clusters
    const clusters = [];
    for (const pc of stray.sort((a, b) => a.s - b.s)) {
      const last = clusters[clusters.length - 1];
      if (last && pc.s - last.e <= pause) { last.e = Math.max(last.e, pc.e); last.pieces.push(pc); }
      else clusters.push({ s: pc.s, e: pc.e, pieces: [pc], source: 'meter' });
    }
    const all = windows.concat(clusters).filter(w => w.pieces.length);
    all.sort((a, b) => a.s - b.s);
    const sessions = [];
    for (const w of all) {
      const kwh = w.pieces.reduce((s, p) => s + p.kwh, 0);
      if (kwh < o.min_session_kwh) {
        if (kwh > 0.005) issues.push({ level: 'info', code: 'small_cluster', t: w.s,
          msg: `Ignored ${kwh.toFixed(3)} kWh around ${iso(w.s)} (below minimum session size of ${o.min_session_kwh} kWh).` });
        continue;
      }
      if (w.source === 'meter' && activity && activity.length && !w.pieces.every(p => p.kind === 'hourly')) {
        issues.push({ level: 'warning', code: 'meter_only_session', t: w.s,
          msg: `Energy at ${iso(w.s)} was not matched to a charging status/power period; session built from meter readings only.` });
      }
      const s = w.pieces.reduce((a, p) => Math.min(a, p.s), w.s);
      sessions.push({ start: s, end: lastEnd(w.pieces, w.e), pieces: w.pieces.sort((a, b) => a.s - b.s), source: w.source });
    }
    return sessions;
  }

  /* ---------------------------------------------------- quarter binning */
  // distribute pieces over quarters, optionally clipped to [from,to]
  function toQuarters(pieces, from, to) {
    const map = new Map();
    for (const p of pieces) {
      const dur = p.e - p.s;
      const s = Math.max(p.s, from ?? -Infinity), e = Math.min(p.e, to ?? Infinity);
      if (dur <= 0) {                               // instantaneous: attribute to its quarter
        if (p.e >= (from ?? -Infinity) && p.e <= (to ?? Infinity)) add(map, floorQ(p.e - 1), p.kwh, p.basis || p.kind);
        continue;
      }
      if (e <= s) continue;
      for (let q = floorQ(s); q < e; q += Q) {
        const a = Math.max(q, s), b = Math.min(q + Q, e);
        if (b > a) add(map, q, p.kwh * (b - a) / dur, p.basis || p.kind);
      }
    }
    return [...map.values()].sort((a, b) => a.start - b.start);
  }
  function add(map, q, kwh, kind) {
    let r = map.get(q);
    if (!r) { r = { start: q, end: q + Q, kwh: 0, measured_kwh: 0, interpolated_kwh: 0 }; map.set(q, r); }
    r.kwh += kwh;
    if (kind === 'measured' || kind === 'meter') r.measured_kwh += kwh; else r.interpolated_kwh += kwh;  // meter: timed by a finer meter
    if (kind === 'power') r.by_power_kwh = (r.by_power_kwh || 0) + kwh;
  }

  /* ------------------------------------------------------- pricing */
  function priceAt(prices, q, opts) {
    // last price whose effective start <= q (+1s tolerance)
    let lo = 0, hi = prices.length - 1, idx = -1;
    while (lo <= hi) {
      const m = (lo + hi) >> 1;
      if (prices[m].t <= q + 1000) { idx = m; lo = m + 1; } else hi = m - 1;
    }
    if (idx < 0) return { price: null, status: 'missing' };
    const p = prices[idx];
    if (p.v === null) return { price: null, status: 'unavailable' };
    const staleMin = (opts && opts.stale_price_minutes) || DEFAULTS.stale_price_minutes;
    if (q - p.t > staleMin * MIN) return { price: p.v, status: 'stale', since: p.t };
    return { price: p.v, status: 'ok' };
  }

  // Converts the price entity value into the full consumer price per kWh.
  // price_type 'consumer' : entity already includes everything that is not
  //                         explicitly marked as excluded below.
  // Flags *_included=false add the component on top; VAT is applied last
  // over (base + additions) only when vat_included is false.
  function consumerPrice(base, pc) {
    if (base === null) return null;
    let p = base;
    if (pc.energy_tax_included === false) p += Number(pc.energy_tax_eur_kwh || 0);
    if (pc.supplier_markup_included === false) p += Number(pc.supplier_markup_eur_kwh || 0);
    if (pc.vat_included === false) p *= 1 + Number(pc.vat_percent || 0) / 100;
    return p;
  }

  // Variable-tariff markup. Percentage markup is applied to the absolute
  // value of the price so that it always *raises* the price; for negative
  // prices this reduces the credit instead of enlarging it.
  function applyVariableMarkup(p, pct, fixed) {
    if (p === null) return null;
    return p + Math.abs(p) * (Number(pct) || 0) / 100 + (Number(fixed) || 0);
  }

  /* ------------------------------------------------------ the report */
  function round(v, d) { const f = Math.pow(10, d); return Math.round((v + Number.EPSILON * Math.sign(v)) * f) / f; }

  function priceSession(session, prices, tariff, pc, opts) {
    const quarters = toQuarters(session.pieces);   // full session (for VAST+ max)
    for (const q of quarters) {
      const r = priceAt(prices, q.start, opts);
      q.base_raw = r.price; q.price_status = r.status;
      q.base = consumerPrice(r.price, pc);
    }
    const charged = quarters.filter(q => q.kwh > EPS_KWH);
    const known = charged.filter(q => q.base !== null);
    const maxPrice = known.length ? Math.max(...known.map(q => q.base)) : null;
    return { quarters, maxPrice, missingMax: known.length !== charged.length };
  }

  function costQuarter(q, tariff, sessionTariff) {
    if (tariff.model === 'fixed') return { eff: Number(tariff.fixed_price), cost: q.kwh * Number(tariff.fixed_price) };
    if (tariff.model === 'fixed_plus') return { eff: sessionTariff, cost: sessionTariff === null ? null : q.kwh * sessionTariff };
    let base = q.base;
    if (base === null) return { eff: null, cost: null };
    if (tariff.negative_prices === 'zero' && base < 0) base = 0;
    const eff = applyVariableMarkup(base, tariff.variable_markup_percent, tariff.variable_markup_fixed);
    return { eff, cost: q.kwh * eff };
  }

  /**
   * buildReport — the single entry point.
   * input = { energy, power, status, price } normalised series
   * period = { from, to } epoch ms
   * tariff = { model:'fixed'|'fixed_plus'|'variable', fixed_price, fixed_plus_margin,
   *            variable_markup_percent, variable_markup_fixed, negative_prices:'pass'|'zero' }
   * pc = price composition flags (see consumerPrice)
   */
  function buildReport(input, period, tariff, pc, opts, excluded) {
    const o = Object.assign({}, DEFAULTS, opts);
    const issues = [];
    const lastE = (input.energy || [])[(input.energy || []).length - 1];
    const endT = Math.max(period.to, lastE ? lastE.t : 0);
    let activity = null, activitySource = 'meter';
    if (input.status && input.status.some(p => p.v === true)) {
      activity = boolIntervals(input.status, endT); activitySource = 'status';
    } else if (input.power && input.power.length) {
      activity = powerIntervals(input.power, o.power_threshold_w, endT); activitySource = 'power';
    }
    const pieces = buildPieces(input.energy || [], input.power, activity, o, issues, input.meter);
    const plugged = input.plug && input.plug.some(p => p.v === true) ? boolIntervals(input.plug, endT) : null;
    const sessionsAll = detectSessions(pieces, activity, o, issues, plugged);
    // still plugged in, or still charging: the session runs to its last energy so far, not to the end of the data
    const byPlug = !!(plugged && plugged.length), runs = byPlug ? plugged : activity || [], open = runs[runs.length - 1];
    const series = byPlug ? input.plug : activitySource === 'status' ? input.status : input.power, last = series && series[series.length - 1];
    const on = last && (last.v === true || last.v > o.power_threshold_w);
    const lastS = sessionsAll[sessionsAll.length - 1];
    if (open && on && open.e === endT && lastS && lastS.end >= open.s && lastS.start <= open.e) lastS.end = lastEnd(lastS.pieces, lastS.start);
    const prices = input.price || [];
    const sessions = [];
    for (const s of sessionsAll) {
      if (s.end <= period.from || s.start >= period.to) continue;
      const id = sessionId(s);
      const priced = priceSession(s, prices, tariff, pc, o);
      const margin = Number(tariff.fixed_plus_margin ?? 0.05);
      const sessionTariff = tariff.model === 'fixed_plus'
        ? (priced.maxPrice === null ? null : Math.max(Number(tariff.fixed_price), priced.maxPrice + margin))
        : null;
      // quarters inside the report period only
      const inQ = toQuarters(s.pieces, period.from, period.to);
      const qIndex = new Map(priced.quarters.map(q => [q.start, q]));
      const qs = inQ.map(q => {
        const full = qIndex.get(q.start) || {};
        const r = Object.assign({}, q, { base_raw: full.base_raw ?? null, base: full.base ?? null, price_status: full.price_status || 'missing' });
        const c = costQuarter(r, tariff, sessionTariff);
        r.effective = c.eff; r.cost = c.cost;
        r.markup_percent = tariff.model === 'variable' ? Number(tariff.variable_markup_percent || 0) : 0;
        r.markup_fixed = tariff.model === 'variable' ? Number(tariff.variable_markup_fixed || 0) : 0;
        return r;
      });
      const kwhFull = s.pieces.reduce((a, p) => a + p.kwh, 0);
      const kwh = qs.reduce((a, q) => a + q.kwh, 0);
      const sumCheck = Math.abs(toQuarters(s.pieces).reduce((a, q) => a + q.kwh, 0) - kwhFull);
      const missing = qs.filter(q => q.kwh > EPS_KWH && q.cost === null);
      const stale = qs.filter(q => q.kwh > EPS_KWH && q.price_status === 'stale');
      const negative = qs.filter(q => q.kwh > EPS_KWH && q.base !== null && q.base < 0);
      const interpolated = qs.reduce((a, q) => a + q.interpolated_kwh, 0);
      const byPower = qs.reduce((a, q) => a + (q.by_power_kwh || 0), 0);
      const flags = [];
      if (missing.length) flags.push({ level: 'error', code: 'missing_price', msg: `${missing.length} charged quarter(s) without a price.` });
      if (tariff.model === 'fixed_plus' && priced.missingMax) flags.push({ level: 'error', code: 'missing_price_max', msg: 'Highest session price incomplete: price missing for at least one charged quarter.' });
      if (stale.length) flags.push({ level: 'info', code: 'stale_price', msg: `${stale.length} quarter(s) priced with a value older than ${o.stale_price_minutes} min.` });
      if (negative.length) flags.push({ level: 'info', code: 'negative_price', msg: `${negative.length} quarter(s) with a negative price.` });
      // spread by the measured power is as good as measured for the quarters: a note, not a warning
      if (interpolated > 0.01) flags.push({ level: (interpolated - byPower) / Math.max(kwh, 1e-9) > 0.1 ? 'warning' : 'info', code: 'interpolated', msg: `${interpolated.toFixed(3)} kWh (${(100 * interpolated / Math.max(kwh, 1e-9)).toFixed(1)}%) distributed over quarters by interpolation.` });
      if (s.pieces.some(p => p.implausible)) flags.push({ level: 'error', code: 'implausible', msg: 'Contains an implausible meter step.' });
      if (sumCheck > 1e-6) flags.push({ level: 'error', code: 'sum_check', msg: `Quarter sum differs from meter total by ${sumCheck.toFixed(6)} kWh.` });
      const partial = Math.abs(kwhFull - kwh) > EPS_KWH;
      if (partial && kwh <= EPS_KWH) continue; // all of its energy came in the other period
      if (partial) flags.push({ level: 'info', code: 'partial', msg: `Session crosses the report period boundary; ${(kwhFull - kwh).toFixed(3)} kWh falls outside this period and is not counted here.` });

      // meter readings of the counted part
      // the tags that charged it (a report per car: its tags each have their own meter); the readings are those of
      // its tag's own meter, none when it charged with more than one
      const tags = [...new Set(s.pieces.map(p => p.tag).filter(Boolean))];
      const own = input.tagMeters ? (tags.length === 1 ? input.tagMeters[tags[0]] : null) : input.energy;
      const startReading = own ? meterAt(own, Math.max(s.start, period.from), 'before') : null;
      const meterStart = startReading;
      const kwhR = round(kwh, 3);
      const meterEnd = meterStart === null ? null : meterStart + kwh;
      const costRaw = qs.some(q => q.kwh > EPS_KWH && q.cost === null) ? null : qs.reduce((a, q) => a + (q.cost || 0), 0);
      const cost = costRaw === null ? null : round(costRaw, 2);
      const peakBase = qs.filter(q => q.kwh > EPS_KWH && q.base !== null).reduce((m, q) => Math.max(m, q.base), -Infinity);
      sessions.push({
        id,
        start: Math.max(s.start, period.from), end: Math.min(s.end, period.to),
        session_start: s.start, session_end: s.end,
        source: s.source, tags,
        kwh, kwh_rounded: kwhR, kwh_full_session: kwhFull,
        meter_start: meterStart, meter_end: meterEnd,
        max_price: isFinite(peakBase) ? peakBase : null,
        max_price_session: priced.maxPrice,
        session_tariff: sessionTariff,
        cost_raw: costRaw, cost,
        avg_price: cost === null || kwh <= EPS_KWH ? null : costRaw / kwh,
        quarters: qs, flags, partial,
        excluded: !!(excluded && excluded.includes(id)),
      });
    }
    // Totals: sum of rounded session costs so the report adds up line by line.
    const included = sessions.filter(s => !s.excluded);
    const totalKwh = included.reduce((a, s) => a + s.kwh, 0);
    const complete = included.every(s => s.cost !== null);
    const totalCost = round(included.reduce((a, s) => a + (s.cost || 0), 0), 2);
    // coverage: the energy with a known price, and the energy that was measured rather than interpolated
    const qsum = fn => included.reduce((a, s) => a + s.quarters.reduce((b, q) => b + fn(q), 0), 0);
    const kwhPriced = qsum(q => (q.cost === null ? 0 : q.kwh));
    const kwhInterp = qsum(q => Math.max(0, Math.min(q.kwh, q.interpolated_kwh || 0)));
    // of which spread by the measured charging power (readings seconds apart): its timing is measured too
    const kwhByPower = qsum(q => Math.max(0, Math.min(q.kwh, q.interpolated_kwh || 0, q.by_power_kwh || 0)));
    const kwhEstimated = Math.max(0, kwhInterp - kwhByPower);
    // Gather severity
    const sessionErrors = included.flatMap(s => s.flags.filter(f => f.level === 'error').map(f => Object.assign({ session: s.id }, f)));
    const level = (issues.some(i => i.level === 'error') || sessionErrors.length) ? 'error'
      : (issues.some(i => i.level === 'warning') || included.some(s => s.flags.some(f => f.level === 'warning'))) ? 'warning' : 'ok';
    return {
      period, tariff, price_composition: pc, options: o,
      activity_source: plugged ? 'plug' : activitySource,
      sessions,
      totals: {
        sessions: included.length,
        kwh: totalKwh,
        kwh_rounded: round(totalKwh, 3),
        cost: complete ? totalCost : null,
        cost_partial: totalCost,
        avg_price: complete && totalKwh > EPS_KWH ? totalCost / totalKwh : null,
        kwh_priced: kwhPriced,
        kwh_interpolated: kwhInterp, kwh_by_power: kwhByPower, kwh_estimated: kwhEstimated,
        price_coverage: totalKwh > EPS_KWH ? Math.max(0, Math.min(1, kwhPriced / totalKwh)) : null,
        // the share of the energy whose timing (quarter, price) comes from measurements: a meter or the charging power
        measured_coverage: totalKwh > EPS_KWH ? Math.max(0, Math.min(1, 1 - kwhEstimated / totalKwh)) : null,
        cost_complete: complete,
      },
      issues, quality: level,
    };
  }

  function meterAt(series, t, mode) {
    let v = null;
    for (const p of series || []) { if (p.t <= t) { if (p.v !== null) v = p.v; } else break; }
    if (v === null && mode === 'before') {
      const first = (series || []).find(p => p.v !== null);
      v = first ? first.v : null;
    }
    return v;
  }

  function sessionId(s) {
    // stable id: start rounded to minute, base36
    return 'S' + Math.round(s.start / MIN).toString(36).toUpperCase();
  }

  function iso(t) { return new Date(t).toISOString().replace('.000Z', 'Z'); }

  /* ------------------------------------------------------- time zones */
  // Offset (ms) of a zone at a UTC instant.
  function tzOffset(t, tz) {
    const dtf = new Intl.DateTimeFormat('en-GB', { timeZone: tz, hourCycle: 'h23',
      year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' });
    const parts = Object.fromEntries(dtf.formatToParts(new Date(t)).map(p => [p.type, p.value]));
    const asUtc = Date.UTC(+parts.year, +parts.month - 1, +parts.day, +parts.hour, +parts.minute, +parts.second);
    return asUtc - Math.floor(t / 1000) * 1000;
  }
  // Local wall time in tz -> UTC epoch ms (handles DST). Policy for the clock changes: a wall time that occurs
  // twice (autumn, 02:30 in Amsterdam) is its first occurrence; a wall time that does not exist (spring, 02:30) moves
  // forward by the length of the gap (03:30 summer time).
  function zonedToUtc(y, mo, d, h, mi, tz) {
    const guess = Date.UTC(y, mo - 1, d, h || 0, mi || 0);
    const offs = [tzOffset(guess - 86400000, tz), tzOffset(guess + 86400000, tz), tzOffset(guess, tz)];
    const hits = [...new Set(offs)].map(o => guess - o).filter(t => {
      const p = localParts(t, tz);
      return Date.UTC(p.y, p.mo - 1, p.d, p.h, p.mi) === guess;
    });
    if (hits.length) return Math.min(...hits);
    return guess - Math.min(...offs);   // in the gap: the offset from before it
  }
  // The local calendar date after y-mo-d (no 86 400 s steps: days of 23 and 25 hours).
  function nextLocalDate(y, mo, d) {
    const n = new Date(Date.UTC(y, mo - 1, d + 1));
    return { y: n.getUTCFullYear(), mo: n.getUTCMonth() + 1, d: n.getUTCDate() };
  }
  // A custom report period from local dates and times; an end time of 00:00 (or none) means the end of the end
  // date, i.e. midnight starting the next local date.
  function customRange(fromDate, fromTime, toDate, toTime, tz) {
    if (!fromDate || !toDate) return null;
    const ymd = x => String(x).split('-').map(Number), hm = x => String(x || '00:00').split(':').map(Number);
    const [fy, fmo, fd] = ymd(fromDate), [fh, fmi] = hm(fromTime);
    let [ty, tmo, td] = ymd(toDate);
    const [th, tmi] = hm(toTime);
    if (![fy, fmo, fd, fh, fmi, ty, tmo, td, th, tmi].every(Number.isFinite)) return null;
    if (!toTime || (th === 0 && tmi === 0)) ({ y: ty, mo: tmo, d: td } = nextLocalDate(ty, tmo, td));
    const from = zonedToUtc(fy, fmo, fd, fh, fmi, tz), to = zonedToUtc(ty, tmo, td, th, tmi, tz);
    return to > from ? { from, to } : null;
  }
  function localParts(t, tz) {
    const dtf = new Intl.DateTimeFormat('en-GB', { timeZone: tz, hourCycle: 'h23',
      year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' });
    const p = Object.fromEntries(dtf.formatToParts(new Date(t)).map(x => [x.type, x.value]));
    return { y: +p.year, mo: +p.month, d: +p.day, h: +p.hour, mi: +p.minute, s: +p.second };
  }
  function monthRange(y, mo, tz) {
    const from = zonedToUtc(y, mo, 1, 0, 0, tz);
    const ny = mo === 12 ? y + 1 : y, nm = mo === 12 ? 1 : mo + 1;
    return { from, to: zonedToUtc(ny, nm, 1, 0, 0, tz) };
  }

  /* ---------------------------------------------------------- SHA-256
   * crypto.subtle is unavailable on plain-http Home Assistant, so a small
   * implementation is included for archive integrity hashes. */
  function sha256(str) {
    const bytes = new TextEncoder().encode(str);
    const K = [0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];
    let h0=0x6a09e667,h1=0xbb67ae85,h2=0x3c6ef372,h3=0xa54ff53a,h4=0x510e527f,h5=0x9b05688c,h6=0x1f83d9ab,h7=0x5be0cd19;
    const l = bytes.length, nBlocks = ((l + 9 + 63) >> 6);
    const w = new Uint32Array(nBlocks * 16);
    for (let i = 0; i < l; i++) w[i >> 2] |= bytes[i] << (24 - (i % 4) * 8);
    w[l >> 2] |= 0x80 << (24 - (l % 4) * 8);
    w[nBlocks * 16 - 1] = (l * 8) >>> 0;
    w[nBlocks * 16 - 2] = Math.floor(l * 8 / 0x100000000);
    const W = new Uint32Array(64);
    const r = (x, n) => (x >>> n) | (x << (32 - n));
    for (let b = 0; b < nBlocks; b++) {
      for (let i = 0; i < 16; i++) W[i] = w[b * 16 + i];
      for (let i = 16; i < 64; i++) {
        const s0 = r(W[i-15],7) ^ r(W[i-15],18) ^ (W[i-15] >>> 3);
        const s1 = r(W[i-2],17) ^ r(W[i-2],19) ^ (W[i-2] >>> 10);
        W[i] = (W[i-16] + s0 + W[i-7] + s1) >>> 0;
      }
      let a=h0,b2=h1,c=h2,d=h3,e=h4,f=h5,g=h6,h=h7;
      for (let i = 0; i < 64; i++) {
        const S1 = r(e,6) ^ r(e,11) ^ r(e,25), ch = (e & f) ^ (~e & g);
        const t1 = (h + S1 + ch + K[i] + W[i]) >>> 0;
        const S0 = r(a,2) ^ r(a,13) ^ r(a,22), maj = (a & b2) ^ (a & c) ^ (b2 & c);
        const t2 = (S0 + maj) >>> 0;
        h=g; g=f; f=e; e=(d + t1) >>> 0; d=c; c=b2; b2=a; a=(t1 + t2) >>> 0;
      }
      h0=(h0+a)>>>0; h1=(h1+b2)>>>0; h2=(h2+c)>>>0; h3=(h3+d)>>>0; h4=(h4+e)>>>0; h5=(h5+f)>>>0; h6=(h6+g)>>>0; h7=(h7+h)>>>0;
    }
    return [h0,h1,h2,h3,h4,h5,h6,h7].map(x => x.toString(16).padStart(8, '0')).join('');
  }

  return {
    Q, MIN, EPS_KWH, DEFAULTS,
    energyFactor, powerFactor, priceUnitFactor, requiredSeries,
    normalizeEnergy, mergeMeters, normalizePower, normalizeStatus, normalizePlug, normalizePrice,
    buildPieces, detectSessions, toQuarters, priceAt, consumerPrice, applyVariableMarkup,
    buildReport, round, tzOffset, zonedToUtc, nextLocalDate, customRange, localParts, monthRange, sha256, floorQ,
  };
})();
