// Bundles src/*.js into custom_components/homeems/frontend/homeems-ev-report-card.js
// (single file, no dependencies). Run: node frontend_src/build.js; with --check it only tells whether that is needed
const fs = require('fs');
const path = require('path');
const args = process.argv.slice(2);
if (args.some(a => a !== '--check')) {
  console.error('usage: node frontend_src/build.js [--check]');
  process.exit(2);
}
const parts = ['i18n.js', 'engine.js', 'pdf.js', 'xlsx.js', 'report.js', 'card.js'];
const src = parts.map(f => `/* ---- ${f} ---- */\n` + fs.readFileSync(path.join(__dirname, 'src', f), 'utf8')).join('\n');
const header = `/*!
 * homeems-ev-report-card — part of the HomeEMS integration for Home Assistant
 * EV charging reimbursement reports (PDF / Excel) from Home Assistant history.
 * Single file, no external dependencies. Generated from frontend_src/ — do not edit.
 */
`;
const dir = path.join(__dirname, '..', 'custom_components', 'homeems', 'frontend');
// a report says which version made it: that of the integration
const { version } = JSON.parse(fs.readFileSync(path.join(dir, '..', 'manifest.json'), 'utf8'));
const out = header + '(() => {\n\'use strict\';\n' + src.replace("CARD_VERSION = 'dev'", `CARD_VERSION = '${version}'`) + '\n})();\n';
const file = path.join(dir, 'homeems-ev-report-card.js');
if (args.length) {
  const lf = s => s.replace(/\r\n/g, '\n'); // git may have changed the line ends
  if (!fs.existsSync(file) || lf(fs.readFileSync(file, 'utf8')) !== lf(out)) {
    console.error('homeems-ev-report-card.js is not the one of the source; run: node frontend_src/build.js');
    process.exit(1);
  }
} else {
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(file, out);
  console.log('homeems-ev-report-card.js', (out.length / 1024).toFixed(1), 'kB');
}
