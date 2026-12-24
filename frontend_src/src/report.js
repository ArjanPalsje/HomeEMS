/* ==========================================================================
 * REPORT — turns an Engine report into a PDF (PdfDoc) or XLSX (XlsxDoc).
 * ctx = { tz, locale, currency, info:{...}, options:{...}, logo:{jpeg,w,h}|null,
 *         estimate:bool, entities:{...}, hash, tariffText }
 * ========================================================================== */
const ReportOut = (() => {
  'use strict';
  const C = { navy: '#0F3D57', teal: '#0E7C86', ink: '#1F2937', mute: '#6B7280', line: '#E5E7EB', zebra: '#F6F8FA',
    soft: '#EEF5F7', amber: '#B45309', amberBg: '#FEF3C7', green: '#047857', greenBg: '#ECFDF5', red: '#B91C1C', bar: '#0E7C86', bar2: '#2F6FB0', price: '#D97706' };

  // One line on what share of the energy was priced and measured, when not all of it.
  function coverageText(report, L) {
    L = L || I18n.make('en');
    const t = report.totals, parts = [];
    if (t.price_coverage != null && t.price_coverage < 0.9995 && report.tariff.model !== 'fixed')
      parts.push(L('a price was known for {p}% of the energy ({k} kWh without a price; the total cost is a lower bound)', { p: Engine.round(t.price_coverage * 100, 1), k: Engine.round(t.kwh - t.kwh_priced, 3) }));
    if (t.measured_coverage != null && t.measured_coverage < 0.9995)
      parts.push(L('{p}% of the energy was timed by measurements (the meter or the charging power); {k} kWh was spread over meter gaps without them', { p: Engine.round(t.measured_coverage * 100, 1), k: Engine.round(t.kwh_estimated ?? t.kwh_interpolated, 3) }));
    return parts.length ? L('Coverage: ') + parts.join('; ') + '.' : '';
  }
  // the sign of a currency in the texts and formats
  const sign = c => (!c || c === 'EUR' ? '€' : { USD: '$', GBP: '£', JPY: '¥', INR: '₹' }[c] || c);
  // texts are written with €: another currency takes its place
  const inCurrency = (L, c) => (sign(c) === '€' ? L : (k, v) => String(L(k, v)).replace(/€ ?/g, sign(c).length > 1 ? sign(c) + ' ' : sign(c)).replace(/ (?=[/)])/g, ''));
  const unit = c => inCurrency(() => '€/kWh', c)();
  function fmt(ctx) {
    const loc = ctx.locale || 'en', tz = ctx.tz;
    const nf = (d) => new Intl.NumberFormat(loc, { minimumFractionDigits: d, maximumFractionDigits: d });
    const n2 = nf(2), n3 = nf(3), n4 = nf(4), n1 = nf(1);
    const cur = sign(ctx.currency).length > 1 ? sign(ctx.currency) + ' ' : sign(ctx.currency);
    const dDate = new Intl.DateTimeFormat(loc, { timeZone: tz, day: '2-digit', month: '2-digit', year: 'numeric' });
    const dTime = new Intl.DateTimeFormat(loc, { timeZone: tz, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
    return {
      kwh: v => v === null || v === undefined ? '—' : n2.format(v) + ' kWh',
      kwh3: v => v === null || v === undefined ? '—' : n3.format(v),
      kwhN: v => v === null || v === undefined ? '—' : n2.format(v),
      eur: v => v === null || v === undefined ? '—' : (v < 0 ? '-' : '') + cur + ' ' + n2.format(Math.abs(v)),
      price: v => v === null || v === undefined ? '—' : (v < 0 ? '-' : '') + cur + ' ' + n3.format(Math.abs(v)),
      price4: v => v === null || v === undefined ? '—' : (v < 0 ? '-' : '') + cur + ' ' + n4.format(Math.abs(v)),
      pct: v => n1.format(v) + '%',
      date: t => dDate.format(new Date(t)),
      time: t => dTime.format(new Date(t)),
      dt: t => dDate.format(new Date(t)) + ' ' + dTime.format(new Date(t)),
      n2: v => n2.format(v),
    };
  }

  function tariffText(report, F, L) {
    L = L || I18n.make('en');
    const t = report.tariff;
    if (t.model === 'fixed') return L('Tariff model: FIXED. Every kWh is reimbursed at {p}/kWh. Cost = energy × fixed tariff.', { p: F.price(Number(t.fixed_price)) });
    if (t.model === 'fixed_plus') return L('Tariff model: FIXED+. Per session the tariff is the fixed tariff of {p}/kWh, but at least the highest consumer electricity price in any quarter-hour in which energy was charged during that session plus {m}/kWh. Each session is evaluated independently.', { p: F.price(Number(t.fixed_price)), m: F.price(Number(t.fixed_plus_margin ?? 0.05)) });
    return L('Tariff model: VARIABLE.') + ' ' + variableText(report, F, L);
  }

  // Calculation text for VARIABLE exports (no model name).
  function variableText(report, F, L) {
    L = L || I18n.make('en');
    const t = report.tariff;
    const pct = Number(t.variable_markup_percent || 0), fx = Number(t.variable_markup_fixed || 0);
    return L('Cost = sum over all quarter-hours of (energy in that quarter-hour × price of that quarter-hour)')
      + (pct || fx ? L(', with markup: effective price = price + |price| × {p} + {f}/kWh', { p: F.pct(pct), f: F.price(fx) }) : '')
      + L('. The average price is energy-weighted (total cost ÷ total energy).')
      + ' ' + L(t.negative_prices === 'zero' ? 'Negative prices are counted as zero.' : 'Negative prices are passed on as credit.');
  }

  /* ------------------------------------------------- tariff presentation
   * Exports never name the tariff model. Only VARIABLE shows dynamic prices
   * and an average price; FIXED and FIXED+ show one price per kWh (per
   * session for FIXED+), without the dynamic price behind it.            */
  const isVariable = report => report.tariff.model === 'variable';
  const sessionPrice = (report, s) => report.tariff.model === 'fixed' ? Number(report.tariff.fixed_price)
    : report.tariff.model === 'fixed_plus' ? s.session_tariff : s.avg_price;
  // Price shown for the whole report: VARIABLE = energy-weighted average,
  // FIXED = the fixed price, FIXED+ = total ÷ energy (one price per kWh).
  const reportPrice = report => report.tariff.model === 'fixed' ? Number(report.tariff.fixed_price) : report.totals.avg_price;
  const priceLabel = (report, L) => L(isVariable(report) ? 'Average price' : 'Price');
  // Data-quality messages, worded without revealing the dynamic price for FIXED / FIXED+.
  function noteMsg(report, f, L) {
    if (isVariable(report)) return L.msg(f.msg);
    if (f.code === 'negative_price') return null;
    if (/price/.test(f.code)) return report.tariff.model === 'fixed' ? null : L('Price data incomplete for this session; the price shown is an estimate.');
    return L.msg(f.msg);
  }
  // Meter-level issues are listed only when they fall inside a reported session,
  // so the report says nothing about energy charged outside those sessions.
  const reportIssues = (report, sessions) => report.issues.filter(i => i.t !== undefined && sessions.some(s => i.t >= s.start - 60000 && i.t <= s.end + 60000));
  const sessionNotes = (report, s, levels, L) => s.flags.filter(f => levels.includes(f.level)).map(f => noteMsg(report, f, L)).filter(Boolean);
  // Entities listed as sources: the price entity only for VARIABLE.
  const sourceEntities = (report, ctx) => Object.entries(ctx.entities || {}).filter(([k, v]) => v && (k !== 'price' || isVariable(report)));

  /* ================================================================ PDF */
  function pdf(report, ctx) {
    const F = fmt(ctx), L = inCurrency(I18n.make(ctx.lang), ctx.currency);
    const info = ctx.info || {}, opt = ctx.options || {};
    const variable = isVariable(report);
    const TITLE = L('EV CHARGING REIMBURSEMENT REPORT');
    const doc = new PdfDoc({ title: L('EV Charging Reimbursement Report') + ' ' + (info.report_number || ''), author: info.employee || '', currency: sign(ctx.currency) });
    const M = 40, W = doc.W - 2 * M, BOTTOM = doc.H - 54;
    let y = 0;
    const sessions = report.sessions.filter(s => !s.excluded);

    const header = (first) => {
      if (first) {
        doc.rect(0, 0, doc.W, 104, { fill: C.navy });
        let titleW = W, right = doc.W - M;
        // the company logo on the right, the charger's (its integration) left of it; each on a white plate
        for (const lg of [ctx.logo, ctx.brand]) {
          if (!lg) continue;
          const maxW = ctx.logo && ctx.brand ? 100 : 120, maxH = 56;
          const sc = Math.min(maxW / lg.w, maxH / lg.h);
          const w = lg.w * sc, h = lg.h * sc;
          doc.rect(right - w - 12, 24, w + 12, h + 12, { fill: '#FFFFFF', radius: 6 });
          doc.image(lg.jpeg, lg.w, lg.h, right - w - 6, 30, w, h);
          right -= w + 12 + 8;
          titleW = right - M - 8;
        }
        // Shrink the title so it never runs under the logo.
        const title = TITLE;
        let ts = 19;
        while (ts > 12 && doc.textWidth(title, ts, true) > titleW) ts -= 0.5;
        doc.text(title, M, 46, { size: ts, bold: true, color: '#FFFFFF' });
        doc.text(info.period_label || '', M, 68, { size: 11, color: '#CFE3EA' });
        doc.text(info.report_number ? L('Report') + ' ' + info.report_number : '', M, 86, { size: 9, color: '#9FC3CF' });
        y = 126;
      } else {
        doc.rect(0, 0, doc.W, 34, { fill: C.navy });
        doc.text(TITLE, M, 22, { size: 9, bold: true, color: '#FFFFFF' });
        doc.text((info.period_label || '') + (info.report_number ? '  ·  ' + info.report_number : ''), doc.W - M, 22, { size: 9, color: '#CFE3EA', align: 'right' });
        y = 54;
      }
    };
    const newPage = () => { doc.addPage(); header(false); };
    const ensure = h => { if (y + h > BOTTOM) newPage(); };
    // keepWith: height of the first block that must stay on the same page as the title
    const sectionTitle = (t, keepWith) => { ensure(26 + (keepWith || 40)); doc.text(t.toUpperCase(), M, y + 10, { size: 9, bold: true, color: C.teal }); doc.line(M, y + 15, M + W, y + 15, { color: C.teal, lw: 0.8 }); y += 26; };

    header(true);

    // MID statement
    if (ctx.meter_certified) {
      doc.rect(M, y, W, 30, { fill: C.greenBg, radius: 6 });
      const mid = L('MID Certified'), bw = Math.max(82, doc.textWidth(mid, 9, true) + 16);
      doc.rect(M + 10, y + 7, bw, 16, { fill: C.green, radius: 8 });
      doc.text(mid, M + 10 + bw / 2, y + 18.5, { size: 9, bold: true, color: '#FFFFFF', align: 'center' });
      doc.text(L('Energy measured using a MID Certified Meter'), M + 20 + bw, y + 19, { size: 10, bold: true, color: C.green });
      y += 40;
    } else {
      doc.rect(M, y, W, 26, { fill: C.zebra, radius: 6 });
      doc.text(L("Energy measured by the charger's energy meter (MID certification not confirmed)."), M + 12, y + 16.5, { size: 9, color: C.mute });
      y += 36;
    }
    if (ctx.estimate) {
      const lines = doc.wrap(L(variable ? 'ESTIMATE — this report contains data quality issues (missing prices, meter gaps or incomplete history). Amounts marked with * are estimates. See "Data quality" at the end of this report.' : 'ESTIMATE — this report contains data quality issues (meter gaps or incomplete history). Amounts marked with * are estimates. See "Data quality" at the end of this report.'), 9, true, W - 24);
      const h = 14 + lines.length * 12;
      doc.rect(M, y, W, h, { fill: C.amberBg, radius: 6 });
      lines.forEach((l, i) => doc.text(l, M + 12, y + 16 + i * 12, { size: 9, bold: true, color: C.amber }));
      y += h + 10;
    }

    // Report information grid
    const rows = [
      ['Employee', info.employee], ['Employer', info.employer],
      ['Charging location', info.location], ['Report period', info.period_label],
      ['Report number', info.report_number], ['Generated', info.generated],
      ['Charger', info.charger_id], ['Charging tag', info.tag], ['Meter', [info.meter_manufacturer, info.meter_model].filter(Boolean).join(' ')],
      ['Meter serial number', info.meter_serial], ['Vehicle', info.vehicle],
    ].filter(r => r[1]).map(([k, v]) => [L(k), v]);
    const colW = W / 2;
    for (let i = 0; i < rows.length; i += 2) {
      ensure(30);
      for (let j = 0; j < 2 && i + j < rows.length; j++) {
        const [k, v] = rows[i + j], x = M + j * colW;
        doc.text(k.toUpperCase(), x, y + 8, { size: 7, bold: true, color: C.mute });
        doc.text(doc.fit(v, 10, false, colW - 12), x, y + 21, { size: 10, color: C.ink });
      }
      y += 30;
    }
    y += 6;

    // Summary tiles
    ensure(80);
    const tiles = [
      [L('Total Charging Sessions'), String(report.totals.sessions)],
      [L('Total Energy'), F.kwh(report.totals.kwh)],
      [priceLabel(report, L), reportPrice(report) === null ? '—' : F.price(reportPrice(report)) + '/kWh'],
      [L('Total Reimbursement'), (report.totals.cost === null ? F.eur(report.totals.cost_partial) + ' *' : F.eur(report.totals.cost))],
    ];
    const tw = (W - 3 * 10) / 4;
    tiles.forEach(([k, v], i) => {
      const x = M + i * (tw + 10), hl = i === 3;
      doc.rect(x, y, tw, 64, { fill: hl ? C.navy : C.soft, radius: 8 });
      doc.text(k.toUpperCase(), x + 12, y + 20, { size: 7, bold: true, color: hl ? '#CFE3EA' : C.mute });
      doc.text(doc.fit(v, 15, true, tw - 20), x + 12, y + 45, { size: 15, bold: true, color: hl ? '#FFFFFF' : C.navy });
    });
    y += 84;

    // Sessions table
    if (!opt.summary_only) {
      sectionTitle(L('Charging sessions'));
      const cols = [{ h: '#', w: 22, a: 'left', v: (s, i) => String(i + 1) }, { h: L('Date'), w: 62, a: 'left', v: s => F.date(s.start) }];
      // a report per car: the tag that charged each session
      if (sessions.some(s => s.tags && s.tags.length)) cols.push({ h: L('Charging tag'), w: 56, a: 'left', v: s => (s.tags || []).join(', ') });
      if (opt.times) { cols.push({ h: L('Start'), w: 38, a: 'left', v: s => F.time(s.start) }, { h: L('End'), w: 38, a: 'left', v: s => F.time(s.end) }); }
      const energyHead = L('Energy (kWh)'), costHead = L('Cost');
      cols.push({ h: energyHead, w: 64, a: 'right', v: s => F.kwhN(s.kwh) });
      if (opt.price_calc && variable) cols.push({ h: L('Max price'), w: 58, a: 'right', v: s => F.price(s.max_price) });
      const priceHead = L(variable ? 'Avg €/kWh' : 'Price €/kWh');
      cols.push({ h: priceHead, w: 58, a: 'right', v: s => F.price(sessionPrice(report, s)) });
      cols.push({ h: costHead, w: 62, a: 'right', v: s => s.cost === null ? '*' : F.eur(s.cost) });
      // stretch columns to full width
      const sum = cols.reduce((a, c) => a + c.w, 0);
      cols.forEach(c => c.w = c.w * W / sum);
      const drawHead = () => {
        doc.rect(M, y, W, 18, { fill: C.navy, radius: 3 });
        let x = M;
        for (const c of cols) { doc.text(c.h, c.a === 'right' ? x + c.w - 6 : x + 6, y + 12, { size: 7.5, bold: true, color: '#FFFFFF', align: c.a }); x += c.w; }
        y += 18;
      };
      drawHead();
      sessions.forEach((s, i) => {
        if (y + 16 > BOTTOM - 24) { newPage(); drawHead(); }
        if (i % 2) doc.rect(M, y, W, 16, { fill: C.zebra });
        let x = M;
        const flagged = sessionNotes(report, s, ['warning', 'error'], L).length > 0;
        for (const c of cols) {
          const v = c.v(s, i);
          doc.text(doc.fit(v, 8.5, false, c.w - 8), c.a === 'right' ? x + c.w - 6 : x + 6, y + 11, { size: 8.5, color: C.ink, align: c.a });
          x += c.w;
        }
        if (flagged || s.partial) doc.text(s.partial ? '¹' : '!', M + W + 4, y + 11, { size: 8, bold: true, color: flagged ? C.amber : C.mute });
        y += 16;
      });
      // totals row
      ensure(26);
      doc.line(M, y + 1, M + W, y + 1, { color: C.navy, lw: 1 });
      doc.rect(M, y + 2, W, 20, { fill: C.soft });
      let x = M; const energyIdx = cols.findIndex(c => c.h === energyHead);
      cols.forEach((c, i) => {
        let v = '';
        if (i === 0) v = L('Total');
        else if (i === energyIdx) v = F.kwhN(report.totals.kwh);
        else if (c.h === priceHead) v = F.price(reportPrice(report));
        else if (c.h === costHead) v = report.totals.cost === null ? F.eur(report.totals.cost_partial) + ' *' : F.eur(report.totals.cost);
        if (v) doc.text(v, c.a === 'right' ? x + c.w - 6 : x + 6, y + 15, { size: 9, bold: true, color: C.navy, align: c.a });
        x += c.w;
      });
      y += 30;
      if (sessions.some(s => s.partial)) { ensure(14); doc.text(L('¹ Session crosses the report period boundary; only the energy charged within this period is included.'), M, y, { size: 7.5, color: C.mute }); y += 12; }
    }

    // Charts
    if (opt.graphs && !opt.summary_only && sessions.length) {
      sectionTitle(L('Charts'), 176);
      const labels = sessions.map(s => F.date(s.start).slice(0, 5));
      ensure(170); barChart(doc, M, y, W, 150, labels, sessions.map(s => s.kwh), { title: L('Energy charged per session (kWh)'), color: C.bar, fmt: v => F.n2(v) }); y += 176;
      ensure(170); barChart(doc, M, y, W, 150, labels, sessions.map(s => s.cost ?? 0), { title: L('Charging cost per session (€)'), color: C.bar2, fmt: v => F.n2(v) }); y += 176;
    }

    // Quarter-hour details
    if (opt.quarters && !opt.summary_only) {
      sectionTitle(L('Quarter-hour details'), opt.graphs ? 160 : 80);
      for (const [i, s] of sessions.entries()) {
        ensure(60);
        doc.text(`${L('Session')} ${i + 1} · ${F.date(s.start)} ${F.time(s.start)}–${F.time(s.end)} · ${F.kwh(s.kwh)} · ${s.cost === null ? L('cost incomplete') : F.eur(s.cost)}`, M, y + 8, { size: 9, bold: true, color: C.navy });
        y += 16;
        if (opt.graphs && s.quarters.length > 1) {
          ensure(130); sessionChart(doc, M, y, W, 110, s, F, variable, L); y += 128;
        }
        const sp = sessionPrice(report, s);
        const qc = variable
          ? [['Quarter', 0.2, 'left'], ['Energy (kWh)', 0.14, 'right'], ['Base price', 0.15, 'right'], ['Markup %', 0.1, 'right'], ['Markup €', 0.11, 'right'], ['Effective', 0.15, 'right'], ['Cost', 0.15, 'right']]
          : [['Quarter', 0.4, 'left'], ['Energy (kWh)', 0.2, 'right'], ['Price €/kWh', 0.2, 'right'], ['Cost', 0.2, 'right']];
        qc.forEach(c => { c[0] = L(c[0]); });
        const head = () => { doc.rect(M, y, W, 15, { fill: C.soft }); let x = M; qc.forEach(([h, w, a]) => { doc.text(h, a === 'right' ? x + w * W - 5 : x + 5, y + 10.5, { size: 7, bold: true, color: C.navy, align: a }); x += w * W; }); y += 15; };
        head();
        for (const q of s.quarters) {
          if (y + 12 > BOTTOM - 10) { newPage(); head(); }
          const qLabel = F.time(q.start) + '–' + F.time(q.end) + (q.interpolated_kwh > 0.01 ? ' ~' : '');
          const qCost = variable ? q.cost : (sp === null || sp === undefined ? null : q.kwh * sp);
          const vals = variable
            ? [qLabel, F.kwh3(q.kwh), F.price4(q.base), q.markup_percent ? F.pct(q.markup_percent) : '—', q.markup_fixed ? F.price(q.markup_fixed) : '—', F.price4(q.effective), q.cost === null ? L('missing') : F.price4(q.cost)]
            : [qLabel, F.kwh3(q.kwh), F.price4(sp), qCost === null ? '—' : F.price4(qCost)];
          let x = M;
          qc.forEach(([h, w, a], k) => { doc.text(vals[k], a === 'right' ? x + w * W - 5 : x + 5, y + 9, { size: 7.5, color: qCost === null ? C.red : C.ink, align: a }); x += w * W; });
          y += 12;
        }
        y += 10;
      }
      ensure(14); doc.text(L('~ quarter contains energy distributed by interpolation (see Data quality).'), M, y, { size: 7.5, color: C.mute }); y += 14;
    }

    // Calculation method
    if (opt.price_calc) {
      sectionTitle(L('Calculation method'));
      const txt = [
        L('Energy source: cumulative meter readings recorded by Home Assistant. Each increase of the meter reading is assigned to the time between two consecutive readings; consecutive readings less than {m} minutes apart are treated as measured.', { m: report.options.max_spread_minutes }),
        L('Longer gaps between readings are distributed using recorded charging power (or charging status) and are marked as interpolated. Quarter-hour energies always add up exactly to the meter difference.'),
        ...(variable ? [
          L('Prices: {p}. The price of a quarter-hour is the price valid at the start of that quarter-hour.', { p: (ctx.priceText || L('dynamic quarter-hour price from Home Assistant')).replace(/\.?\s*$/, '') }),
          variableText(report, F, L),
        ] : [
          L('Cost: energy (kWh) × price per kWh') + (report.tariff.model === 'fixed' ? ' (' + F.price(Number(report.tariff.fixed_price)) + '/kWh)' : '') + '.',
        ]),
        L('Rounding: calculations use full precision; each session cost is rounded to cents and the total is the sum of the rounded session costs.'),
      ];
      for (const p of txt) {
        const ls = doc.wrap(p, 8.5, false, W);
        ensure(ls.length * 11 + 4);
        ls.forEach(l => { doc.text(l, M, y + 8, { size: 8.5, color: C.ink }); y += 11; });
        y += 4;
      }
    }

    // Data quality
    const notes = [];
    for (const i of reportIssues(report, sessions)) if (i.level !== 'info') notes.push(L.msg(i.msg));
    sessions.forEach((s, i) => [...new Set(sessionNotes(report, s, ['warning', 'error'], L))].forEach(m => notes.push(`${L('Session')} ${i + 1} (${F.date(s.start)}): ${m}`)));
    if (ctx.historyNote) notes.unshift(L.msg(ctx.historyNote));
    const cov = coverageText(report, L);
    if (cov) notes.unshift(cov);
    sectionTitle(L('Data quality'));
    if (!notes.length) { doc.text(L(variable ? 'No data quality issues detected. All charged quarter-hours have a recorded price and meter readings are continuous.' : 'No data quality issues detected. Meter readings are continuous.'), M, y + 8, { size: 8.5, color: C.green }); y += 18; }
    for (const n of notes.slice(0, 60)) {
      const ls = doc.wrap('• ' + n, 8, false, W);
      ensure(ls.length * 10 + 2);
      ls.forEach(l => { doc.text(l, M, y + 8, { size: 8, color: C.ink }); y += 10; });
    }
    if (notes.length > 60) { doc.text(L('… and {n} more (see Excel export).', { n: notes.length - 60 }), M, y + 8, { size: 8, color: C.mute }); y += 12; }
    y += 6;
    const src = `${L('Sources')}: ${sourceEntities(report, ctx).map(([k, v]) => k + ' = ' + v).join(', ')}. ${L('Data fingerprint (SHA-256)')}: ${ctx.hash || '—'}`;
    const sl = doc.wrap(src, 7, false, W);
    ensure(sl.length * 9 + 4);
    sl.forEach(l => { doc.text(l, M, y + 8, { size: 7, color: C.mute }); y += 9; });

    // footers
    const total = doc.pages.length;
    doc.pages.forEach((ops, i) => {
      doc.cur = ops;
      doc.line(M, doc.H - 34, doc.W - M, doc.H - 34, { color: C.line });
      doc.text(L('Generated with Home Assistant') + ' · ' + (info.generated || ''), M, doc.H - 22, { size: 7.5, color: C.mute });
      doc.text(L('Page {i} of {n}', { i: i + 1, n: total }), doc.W - M, doc.H - 22, { size: 7.5, color: C.mute, align: 'right' });
    });
    return doc.output();
  }

  function niceMax(v) {
    if (v <= 0) return 1;
    const p = Math.pow(10, Math.floor(Math.log10(v))), n = v / p;
    return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
  }
  function barChart(doc, x, y, w, h, labels, values, o) {
    doc.text(o.title, x, y + 8, { size: 9, bold: true, color: C.ink });
    const top = y + 18, ch = h - 36, left = x + 34, cw = w - 40;
    const maxV = niceMax(Math.max(0, ...values)), minV = Math.min(0, ...values) < 0 ? -niceMax(-Math.min(...values)) : 0;
    const span = maxV - minV || 1;
    const Y = v => top + ch - (v - minV) / span * ch;
    for (let k = 0; k <= 4; k++) {
      const v = minV + span * k / 4, yy = Y(v);
      doc.line(left, yy, left + cw, yy, { color: C.line, lw: 0.4 });
      doc.text(o.fmt(v), left - 4, yy + 3, { size: 6.5, color: C.mute, align: 'right' });
    }
    const n = values.length, slot = cw / Math.max(n, 1), bw = Math.min(26, slot * 0.7);
    const every = Math.ceil(n / Math.floor(cw / 30));
    values.forEach((v, i) => {
      const cx = left + slot * i + slot / 2;
      const y0 = Y(Math.max(0, minV)), y1 = Y(v);
      doc.rect(cx - bw / 2, Math.min(y0, y1), bw, Math.max(0.6, Math.abs(y1 - y0)), { fill: o.color, radius: Math.min(2, bw / 4) });
      if (n <= 24 && bw > 14) doc.text(o.fmt(v), cx, Math.min(y0, y1) - 3, { size: 6, color: C.mute, align: 'center' });
      if (i % every === 0) doc.text(labels[i], cx, top + ch + 11, { size: 6.5, color: C.mute, align: 'center' });
    });
  }
  function sessionChart(doc, x, y, w, h, s, F, showPrice, L) {
    const qs = s.quarters;
    const top = y + 14, ch = h - 30, left = x + 34, cw = w - (showPrice ? 74 : 40);
    const maxE = niceMax(Math.max(...qs.map(q => q.kwh)));
    const prices = qs.map(q => q.base).filter(v => v !== null);
    const pMax = niceMax(Math.max(0.01, ...prices)), pMin = Math.min(0, ...prices) < 0 ? -niceMax(-Math.min(...prices)) : 0;
    const slot = cw / qs.length, bw = Math.max(1.5, slot * 0.72);
    for (let k = 0; k <= 4; k++) {
      const yy = top + ch - ch * k / 4;
      doc.line(left, yy, left + cw, yy, { color: C.line, lw: 0.4 });
      doc.text(F.n2(maxE * k / 4), left - 4, yy + 3, { size: 6, color: C.bar, align: 'right' });
      if (showPrice) doc.text(F.price(pMin + (pMax - pMin) * k / 4), left + cw + 4, yy + 3, { size: 6, color: C.price });
    }
    qs.forEach((q, i) => {
      const hh = q.kwh / maxE * ch;
      doc.rect(left + slot * i + (slot - bw) / 2, top + ch - hh, bw, Math.max(0.4, hh), { fill: q.interpolated_kwh > q.measured_kwh ? '#7FB8BD' : C.bar });
    });
    const pts = []; qs.forEach((q, i) => { if (q.base !== null) pts.push([left + slot * i + slot / 2, top + ch - (q.base - pMin) / (pMax - pMin) * ch]); });
    if (showPrice) doc.polyline(pts, { color: C.price, lw: 1.2 });
    const every = Math.ceil(qs.length / 12);
    qs.forEach((q, i) => { if (i % every === 0) doc.text(F.time(q.start), left + slot * i + slot / 2, top + ch + 10, { size: 6, color: C.mute, align: 'center' }); });
    doc.text(L('kWh per quarter'), x, y + 2, { size: 6.5, color: C.bar });
    if (showPrice) doc.text(L('price €/kWh'), left + cw + 4, y + 2, { size: 6.5, color: C.price });
  }

  /* =============================================================== XLSX */
  function xlsx(report, ctx) {
    const F = fmt(ctx), L = inCurrency(I18n.make(ctx.lang), ctx.currency);
    const info = ctx.info || {}, opt = ctx.options || {};
    const sessions = report.sessions.filter(s => !s.excluded);
    const withTags = sessions.some(s => s.tags && s.tags.length);   // a report per car: the tag of each session
    const t = report.tariff;
    const variable = isVariable(report);
    const r5 = v => v === null || v === undefined || isNaN(v) ? null : Engine.round(v, 5);
    const kv = (k, v, st) => { const r = [k ? L(k) : k, v]; r.__styles = ['bold', st || 'text']; return r; };
    const col = c => Object.assign({}, c, c.header ? { header: L(c.header) } : {});
    const summary = {
      name: L('Summary'), title: L('EV Charging Reimbursement Report'), kv: true,
      columns: [{ width: 30 }, { width: 46 }],
      rows: [
        kv('Report period', info.period_label), kv('Period start', { t: report.period.from }, 'datetime'), kv('Period end', { t: report.period.to }, 'datetime'),
        kv('Report number', info.report_number), kv('Employee', info.employee), kv('Employer', info.employer), kv('Charging location', info.location), kv('Vehicle', info.vehicle || ''), kv('Charging tag', info.tag || ''),
        kv('Total charging sessions', report.totals.sessions, 'int'),
        kv('Total energy (kWh)', Engine.round(report.totals.kwh, 3), 'kwh'),
        kv('Total costs', report.totals.cost ?? report.totals.cost_partial, 'eur'),
        kv('Costs complete', L(report.totals.cost === null ? 'No: price missing for part of the energy (total is a lower bound)' : 'Yes')),
        kv('Energy with a known price', report.totals.price_coverage == null ? '—' : Engine.round(report.totals.price_coverage * 100, 1) + '%'),
        kv('Energy measured (not interpolated)', report.totals.measured_coverage == null ? '—' : Engine.round(report.totals.measured_coverage * 100, 1) + '%'),
        kv(priceLabel(report, L) + ' (€/kWh)', r5(reportPrice(report)), 'eur5'),
        kv('Status', L(ctx.estimate ? 'ESTIMATE — see Report Information for data quality notes' : 'Complete')),
        kv('Energy measurement', L(ctx.meter_certified ? 'Energy measured using a MID Certified Meter' : 'MID certification not confirmed')),
      ],
    };
    const sesSheet = {
      name: L('Charging Sessions'), filter: true, freeze: true,
      // start and end times only when asked for (the date always)
      columns: [
        { header: 'Session ID', width: 14 }, { header: 'Date', width: 12, style: 'date' },
        ...(withTags ? [{ header: 'Charging tag', width: 16 }] : []),
        ...(opt.times ? [{ header: 'Start time', width: 17, style: 'datetime' }, { header: 'End time', width: 17, style: 'datetime' }] : []),
        { header: 'Energy (kWh)', width: 13, style: 'kwh' },
        ...(variable ? [{ header: 'Highest price (€/kWh)', width: 16, style: 'eur5' }, { header: 'Average price (€/kWh)', width: 16, style: 'eur5' }]
          : [{ header: 'Price (€/kWh)', width: 16, style: 'eur5' }]),
        { header: 'Total cost', width: 13, style: 'eur' },
        { header: 'Interpolated (kWh)', width: 14, style: 'kwh' }, { header: 'Partial period', width: 12 }, { header: 'Detection', width: 11 }, { header: 'Notes', width: 60, style: 'wrap' },
      ].map(col),
      rows: sessions.map(s => [s.id, { t: s.start }, ...(withTags ? [(s.tags || []).join(', ')] : []), ...(opt.times ? [{ t: s.start }, { t: s.end }] : []), Engine.round(s.kwh, 3),
        ...(variable ? [r5(s.max_price), r5(s.avg_price)] : [r5(sessionPrice(report, s))]), s.cost,
        Engine.round(s.quarters.reduce((a, q) => a + q.interpolated_kwh, 0), 3), L(s.partial ? 'yes' : 'no'), s.source,
        [...new Set(sessionNotes(report, s, ['info', 'warning', 'error'], L))].join(' ')]),
    };
    const tot = [L('Total'), null, ...(withTags ? [null] : []), ...(opt.times ? [null, null] : []), Engine.round(report.totals.kwh, 3), ...(variable ? [null] : []),
      r5(reportPrice(report)), report.totals.cost ?? report.totals.cost_partial];
    tot.__total = true; sesSheet.rows.push(tot);
    // "summary only": the summary and the report information, no list of sessions
    const sheets = opt.summary_only ? [summary] : [summary, sesSheet];
    if (opt.quarters && !opt.summary_only) {
      if (!variable) sheets.push({
        name: L('Quarter Details'), filter: true, freeze: true,
        columns: [{ header: 'Session ID', width: 14 }, { header: 'Quarter start', width: 17, style: 'datetime' }, { header: 'Quarter end', width: 17, style: 'datetime' },
          { header: 'Energy (kWh)', width: 13, style: 'kwh' }, { header: 'of which interpolated', width: 14, style: 'kwh' }, { header: 'Price (€/kWh)', width: 16, style: 'eur5' }, { header: 'Cost', width: 12, style: 'eur5' }].map(col),
        rows: sessions.flatMap(s => { const sp = sessionPrice(report, s); return s.quarters.map(q => [s.id, { t: q.start }, { t: q.end }, Engine.round(q.kwh, 6), Engine.round(q.interpolated_kwh, 6),
          r5(sp), sp === null || sp === undefined ? null : Engine.round(q.kwh * sp, 6)]); })
          .map(r => { r.__styles = ['text', 'datetime', 'datetime', 'kwh', 'kwh', 'eur5', 'eur5']; return r; }),
      });
      else sheets.push({
        name: L('Quarter Details'), filter: true, freeze: true,
        columns: [{ header: 'Session ID', width: 14 }, { header: 'Quarter start', width: 17, style: 'datetime' }, { header: 'Quarter end', width: 17, style: 'datetime' },
          { header: 'Energy (kWh)', width: 13, style: 'kwh' }, { header: 'of which interpolated', width: 14, style: 'kwh' }, { header: 'Base price (€/kWh)', width: 16, style: 'eur5' },
          { header: 'Markup %', width: 10, style: 'text' }, { header: 'Markup (€/kWh)', width: 14, style: 'eur5' }, { header: 'Effective price (€/kWh)', width: 18, style: 'eur5' },
          { header: 'Cost', width: 12, style: 'eur5' }, { header: 'Price status', width: 12 }].map(col),
        rows: sessions.flatMap(s => s.quarters.map(q => [s.id, { t: q.start }, { t: q.end }, Engine.round(q.kwh, 6), Engine.round(q.interpolated_kwh, 6),
          q.base === null ? null : q.base, q.markup_percent ? q.markup_percent / 100 : 0, q.markup_fixed, q.effective, q.cost === null ? null : Engine.round(q.cost, 6), q.price_status]))
          .map(r => { r.__styles = ['text', 'datetime', 'datetime', 'kwh', 'kwh', 'eur5', 'pct', 'eur5', 'eur5', 'eur5', 'text']; return r; }),
      });
    }
    const notes = [];
    const lvl = v => L({ error: 'error', warning: 'warning', info: 'info' }[v] || v);
    if (ctx.historyNote) notes.push([L('History'), L.msg(ctx.historyNote)]);
    { const cov = coverageText(report, L); if (cov) notes.push([L('Coverage'), cov]); }
    reportIssues(report, sessions).forEach(i => notes.push([lvl(i.level), L.msg(i.msg)]));
    sessions.forEach(s => s.flags.forEach(f => { const m = noteMsg(report, f, L); if (m) notes.push([lvl(f.level), s.id + ': ' + m]); }));
    const infoRows = [
      kv('Generated', info.generated), kv('Card version', ctx.version),
      ...Object.entries(ctx.entities || {}).filter(([k]) => k !== 'price' || variable).map(([k, v]) => { const r = kv('', v || '—'); r[0] = L('Entity') + ': ' + k; return r; }),
      kv('Charger', info.charger_id), kv('Meter manufacturer', info.meter_manufacturer), kv('Meter model', info.meter_model), kv('Meter serial', info.meter_serial),
      kv('MID certified (confirmed by user)', L(ctx.meter_certified ? 'yes' : 'no')),
      ...(variable ? [
        kv('Price markup %', Number(t.variable_markup_percent || 0)), kv('Price markup (€/kWh)', Number(t.variable_markup_fixed || 0), 'eur5'),
        kv('Negative prices', L(t.negative_prices === 'zero' ? 'counted as zero' : 'passed on')),
        kv('Price composition', ctx.priceText || ''),
      ] : t.model === 'fixed' ? [kv('Price (€/kWh)', Number(t.fixed_price), 'eur5')] : []),
      kv('Session pause (min)', report.options.session_pause_minutes), kv('Activity source', report.activity_source),
      kv('Data fingerprint (SHA-256)', ctx.hash || ''),
      kv('Overall data quality', report.quality.toUpperCase()),
    ];
    const infoSheet = { name: L('Report Information'), columns: [{ width: 34 }, { width: 110 }], kv: true, title: L('Report information'), rows: infoRows.concat([kv('', '')], notes.map(n => { const r = [n[0].toUpperCase(), n[1]]; r.__styles = ['bold', 'wrap']; return r; })) };
    sheets.push(infoSheet);
    return XlsxDoc.build(sheets, ctx.tz, { title: L('EV Charging Report') + ' ' + (info.period_label || ''), author: info.employee || '', currency: sign(ctx.currency) });
  }

  return { inCurrency, unit, pdf, xlsx, fmt, tariffText, coverageText };
})();
