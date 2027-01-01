/* ==========================================================================
 * PDF — minimal PDF 1.4 writer (A4, Helvetica, vector graphics, JPEG images).
 * Coordinates are in points with the origin at the TOP-LEFT of the page.
 * ========================================================================== */
const PdfDoc = (() => {
  'use strict';
  const W = 595.28, H = 841.89;

  // Helvetica / Helvetica-Bold AFM widths for 32..126
  const HV = [278,278,355,556,556,889,667,191,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,278,278,584,584,584,556,1015,667,667,722,722,667,611,778,722,278,500,667,556,833,722,778,667,778,722,667,611,722,667,944,667,667,611,278,278,278,469,556,333,556,556,500,556,556,278,556,556,222,222,500,222,833,556,556,556,556,333,500,278,556,500,722,500,500,500,334,260,334,584];
  const HB = [278,333,474,556,556,889,722,238,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,333,333,584,584,584,611,975,722,722,722,722,667,611,778,722,278,556,722,611,833,722,778,667,778,722,667,611,722,667,944,667,667,611,333,278,333,584,556,333,556,611,556,611,556,333,611,611,278,278,556,278,889,611,611,611,611,389,556,333,611,556,778,556,556,500,389,280,389,584];
  const EXTRA = { 0x80: [556, 556], 0x95: [350, 350], 0x96: [556, 556], 0x97: [1000, 1000], 0x85: [1000, 1000],
    0x91: [222, 278], 0x92: [222, 278], 0x93: [333, 500], 0x94: [333, 500], 0xB7: [278, 278], 0xB0: [400, 400], 0xA0: [278, 278] };
  const WIN = { 0x20AC: 0x80, 0x201A: 0x82, 0x201E: 0x84, 0x2026: 0x85, 0x2018: 0x91, 0x2019: 0x92, 0x201C: 0x93,
    0x201D: 0x94, 0x2022: 0x95, 0x2013: 0x96, 0x2014: 0x97, 0x2122: 0x99, 0x2265: 0x3E, 0x2264: 0x3C, 0x00D7: 0xD7,
    // as Intl writes numbers: the narrow space of French, the minus of Swedish and Norwegian
    0x202F: 0xA0, 0x2009: 0xA0, 0x2212: 0x2D, 0x2010: 0x2D, 0x2011: 0x2D,
    0x0160: 0x8A, 0x0161: 0x9A, 0x017D: 0x8E, 0x017E: 0x9E, 0x0152: 0x8C, 0x0153: 0x9C, 0x0178: 0x9F, 0x0192: 0x83, 0x2030: 0x89 };
  // letters outside the font: the plain letter without its accent
  const PLAIN = { ł: 'l', Ł: 'L', đ: 'd', Đ: 'D', ı: 'i', ħ: 'h', Ħ: 'H', ŧ: 't', Ŧ: 'T' };

  function encode(str) {
    const out = [];
    for (const ch of String(str)) {
      const c = ch.codePointAt(0);
      if (c >= 32 && c < 127) out.push(c);
      else if (WIN[c] !== undefined) out.push(WIN[c]);
      else if (c >= 0xA0 && c <= 0xFF) out.push(c);
      else if (c === 10 || c === 9) out.push(32);
      else {
        const plain = PLAIN[ch] || ch.normalize('NFD').replace(/[\u0300-\u036f]/g, '');
        if (/^[ -~]+$/.test(plain)) for (const p of plain) out.push(p.charCodeAt(0)); else out.push(63); // '?'
      }
    }
    return out;
  }
  function charWidth(code, bold) {
    if (code >= 32 && code < 127) return (bold ? HB : HV)[code - 32];
    if (EXTRA[code]) return EXTRA[code][bold ? 1 : 0];
    return 556;
  }
  const hex = c => {
    const m = /^#?([0-9a-f]{6})$/i.exec(c || '');
    if (!m) return [0, 0, 0];
    const n = parseInt(m[1], 16);
    return [(n >> 16) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
  };
  const f = n => (Math.round(n * 100) / 100).toString();

  class Pdf {
    constructor(meta) {
      this.meta = meta || {};
      this.pages = [];
      this.images = [];
      this.W = W; this.H = H;
      this.addPage();
    }
    addPage() { this.cur = []; this.pages.push(this.cur); return this; }
    get pageNo() { return this.pages.length; }
    op(s) { this.cur.push(s); }

    textWidth(str, size, bold) {
      return encode(str).reduce((a, c) => a + charWidth(c, bold), 0) * size / 1000;
    }
    // truncate with ellipsis to fit width
    fit(str, size, bold, maxW) {
      str = String(str ?? '');
      if (this.textWidth(str, size, bold) <= maxW) return str;
      while (str.length > 1 && this.textWidth(str + '…', size, bold) > maxW) str = str.slice(0, -1);
      return str + '…';
    }
    wrap(str, size, bold, maxW) {
      const words = String(str ?? '').split(/\s+/);
      const lines = []; let line = '';
      for (const w of words) {
        const t = line ? line + ' ' + w : w;
        if (this.textWidth(t, size, bold) > maxW && line) { lines.push(line); line = w; } else line = t;
      }
      if (line) lines.push(line);
      return lines;
    }
    text(str, x, y, o) {
      o = o || {};
      const size = o.size || 10, bold = !!o.bold;
      const bytes = encode(str);
      let tx = x;
      const w = bytes.reduce((a, c) => a + charWidth(c, bold), 0) * size / 1000;
      if (o.align === 'right') tx = x - w; else if (o.align === 'center') tx = x - w / 2;
      const [r, g, b] = hex(o.color || '#1f2937');
      const esc = bytes.map(c => (c === 40 || c === 41 || c === 92) ? '\\' + String.fromCharCode(c)
        : c < 32 || c > 126 ? '\\' + c.toString(8).padStart(3, '0') : String.fromCharCode(c)).join('');
      this.op(`BT ${f(r)} ${f(g)} ${f(b)} rg /${bold ? 'F2' : 'F1'} ${f(size)} Tf ${f(tx)} ${f(H - y)} Td (${esc}) Tj ET`);
      return w;
    }
    rect(x, y, w, h, o) {
      o = o || {};
      const parts = [];
      if (o.fill) { const [r, g, b] = hex(o.fill); parts.push(`${f(r)} ${f(g)} ${f(b)} rg`); }
      if (o.stroke) { const [r, g, b] = hex(o.stroke); parts.push(`${f(r)} ${f(g)} ${f(b)} RG ${f(o.lw || 0.5)} w`); }
      const rad = Math.min(o.radius || 0, w / 2, h / 2);
      if (rad > 0) {
        const k = 0.5523 * rad, X = x, Y = H - y - h;
        parts.push(`${f(X + rad)} ${f(Y)} m ${f(X + w - rad)} ${f(Y)} l ${f(X + w - rad + k)} ${f(Y)} ${f(X + w)} ${f(Y + rad - k)} ${f(X + w)} ${f(Y + rad)} c`
          + ` ${f(X + w)} ${f(Y + h - rad)} l ${f(X + w)} ${f(Y + h - rad + k)} ${f(X + w - rad + k)} ${f(Y + h)} ${f(X + w - rad)} ${f(Y + h)} c`
          + ` ${f(X + rad)} ${f(Y + h)} l ${f(X + rad - k)} ${f(Y + h)} ${f(X)} ${f(Y + h - rad + k)} ${f(X)} ${f(Y + h - rad)} c`
          + ` ${f(X)} ${f(Y + rad)} l ${f(X)} ${f(Y + rad - k)} ${f(X + rad - k)} ${f(Y)} ${f(X + rad)} ${f(Y)} c h`);
      } else parts.push(`${f(x)} ${f(H - y - h)} ${f(w)} ${f(h)} re`);
      parts.push(o.fill && o.stroke ? 'B' : o.fill ? 'f' : 'S');
      this.op(parts.join(' '));
    }
    line(x1, y1, x2, y2, o) {
      o = o || {};
      const [r, g, b] = hex(o.color || '#d1d5db');
      this.op(`${f(r)} ${f(g)} ${f(b)} RG ${f(o.lw || 0.5)} w ${o.dash ? '[2 2] 0 d ' : ''}${f(x1)} ${f(H - y1)} m ${f(x2)} ${f(H - y2)} l S${o.dash ? ' [] 0 d' : ''}`);
    }
    polyline(pts, o) {
      if (pts.length < 2) return;
      o = o || {};
      const [r, g, b] = hex(o.color || '#2563eb');
      const path = pts.map((p, i) => `${f(p[0])} ${f(H - p[1])} ${i ? 'l' : 'm'}`).join(' ');
      this.op(`${f(r)} ${f(g)} ${f(b)} RG ${f(o.lw || 1)} w 1 j 1 J ${path} S`);
    }
    // jpeg: Uint8Array of a baseline JPEG, pxW/pxH its pixel size
    image(jpeg, pxW, pxH, x, y, w, h) {
      const name = 'Im' + (this.images.length + 1);
      this.images.push({ name, data: jpeg, w: pxW, h: pxH });
      this.op(`q ${f(w)} 0 0 ${f(h)} ${f(x)} ${f(H - y - h)} cm /${name} Do Q`);
    }

    output() {
      const chunks = []; let len = 0;
      const enc = new TextEncoder();
      const push = s => { const b = typeof s === 'string' ? latin1(s) : s; chunks.push(b); len += b.length; };
      const latin1 = s => { const b = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) b[i] = s.charCodeAt(i) & 255; return b; };
      const offsets = [];
      let n = 0;
      const obj = body => { n++; offsets[n] = len; push(`${n} 0 obj\n`); if (typeof body === 'function') body(); else push(body); push('\nendobj\n'); return n; };
      push('%PDF-1.4\n%\xE2\xE3\xCF\xD3\n');
      const catalogId = 1, pagesId = 2;
      n = 2; // reserve 1 & 2
      const f1 = obj('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>');
      const f2 = obj('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>');
      const imgIds = {};
      for (const im of this.images) {
        imgIds[im.name] = obj(() => {
          push(`<< /Type /XObject /Subtype /Image /Width ${im.w} /Height ${im.h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${im.data.length} >>\nstream\n`);
          push(im.data); push('\nendstream');
        });
      }
      const xobj = this.images.length ? `/XObject << ${this.images.map(im => `/${im.name} ${imgIds[im.name]} 0 R`).join(' ')} >>` : '';
      const pageIds = [];
      for (const ops of this.pages) {
        const content = ops.join('\n');
        const cBytes = enc.encode(content).length === content.length ? content : content; // content is ASCII only
        const cid = obj(`<< /Length ${cBytes.length} >>\nstream\n${cBytes}\nendstream`);
        pageIds.push(obj(`<< /Type /Page /Parent ${pagesId} 0 R /MediaBox [0 0 ${f(W)} ${f(H)}] /Resources << /Font << /F1 ${f1} 0 R /F2 ${f2} 0 R >> ${xobj} >> /Contents ${cid} 0 R >>`));
      }
      // plain ASCII as it is, any other text as UTF-16 (in hex, so the file stays ASCII)
      const pdfStr = s => (/[^\x20-\x7e]/.test(s) ? '<FEFF' + Array.from({ length: s.length }, (_, i) => s.charCodeAt(i).toString(16).toUpperCase().padStart(4, '0')).join('') + '>'
        : '(' + s.replace(/[\\()]/g, m => '\\' + m) + ')');
      const infoId = obj(`<< /Producer (HomeEMS EV report card) /Title ${pdfStr(String(this.meta.title || 'Report'))} /Author ${pdfStr(String(this.meta.author || ''))} /CreationDate (D:${new Date().toISOString().replace(/[-:T]/g, '').slice(0, 14)}Z) >>`);
      // catalog and pages tree
      offsets[catalogId] = len; push(`${catalogId} 0 obj\n<< /Type /Catalog /Pages ${pagesId} 0 R >>\nendobj\n`);
      offsets[pagesId] = len; push(`${pagesId} 0 obj\n<< /Type /Pages /Kids [${pageIds.map(i => i + ' 0 R').join(' ')}] /Count ${pageIds.length} >>\nendobj\n`);
      const xref = len;
      let x = `xref\n0 ${n + 1}\n0000000000 65535 f \n`;
      for (let i = 1; i <= n; i++) x += String(offsets[i]).padStart(10, '0') + ' 00000 n \n';
      push(x);
      push(`trailer\n<< /Size ${n + 1} /Root ${catalogId} 0 R /Info ${infoId} 0 R >>\nstartxref\n${xref}\n%%EOF\n`);
      const out = new Uint8Array(len); let o = 0;
      for (const c of chunks) { out.set(c, o); o += c.length; }
      return out;
    }
  }
  return Pdf;
})();
