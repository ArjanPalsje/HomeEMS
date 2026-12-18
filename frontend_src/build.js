// Bundles src/*.js into custom_components/homeems/frontend/homeems-ev-report-card.js
// (single file, no dependencies). Run: node frontend_src/build.js
const fs = require('fs');
const path = require('path');
const parts = ['i18n.js', 'engine.js', 'pdf.js', 'xlsx.js', 'report.js', 'card.js'];
const src = parts.map(f => `/* ---- ${f} ---- */\n` + fs.readFileSync(path.join(__dirname, 'src', f), 'utf8')).join('\n');
const header = `/*!
 * homeems-ev-report-card — part of the HomeEMS integration for Home Assistant
 * EV charging reimbursement reports (PDF / Excel) from Home Assistant history.
 * Single file, no external dependencies. Generated from frontend_src/ — do not edit.
 */
`;
const out = header + '(() => {\n\'use strict\';\n' + src + '\n})();\n';
const dir = path.join(__dirname, '..', 'custom_components', 'homeems', 'frontend');
fs.mkdirSync(dir, { recursive: true });
fs.writeFileSync(path.join(dir, 'homeems-ev-report-card.js'), out);
console.log('homeems-ev-report-card.js', (out.length / 1024).toFixed(1), 'kB');
