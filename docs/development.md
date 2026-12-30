[‹ Back to the main page](../README.md)

# Development

```
custom_components/homeems/
  core/        pure Python: tariffs, prices, measurement, planning, control (no Home Assistant imports)
  adapters/    reading and writing Home Assistant entities
  runtime.py   ties it together: start and stop, sampling, the control loop and the writes
  parts/       the rest of the runtime by subject: battery, chargers, loads, planning, history, notices, trips, storage
  frontend/    the panel and the cards
  *.py         config flow and entity platforms
frontend_src/  source of the report card (node frontend_src/build.js) and the front-end tests
scripts/       gen_strings.py keeps the translations in step with strings.json
tests/core     unit tests of the core
tests/ha       tests inside Home Assistant (pytest-homeassistant-custom-component)
images/   the screenshots; docs/*.md: the manual
```

```bash
pip install pytest-homeassistant-custom-component
python -m pytest tests                       # Linux / macOS
PYTHONPATH="tests/ha;." python -m pytest -p fcntl_shim tests   # Windows (stubs Unix-only modules)
node --test frontend_src/test/                # front end
```

Texts: edit `strings.json` (English) and `translations/nl.json`, then run `python scripts/gen_strings.py`: it copies the English texts to `translations/en.json` and tells which keys or placeholders are missing in a language.

**Screenshots.** The images in `images/` come from the test harness `frontend_src/test/plan-harness.html`, which uses simulated data. To make them again:

1. Serve the folder that contains this repository, e.g. `python -m http.server 8765 --bind 127.0.0.1` one level above `HomeEMS/`.
2. Run `node frontend_src/test/screenshots.mjs` (Node 22+ and Chrome or Edge).

Add names to remake only some shots, e.g. `node frontend_src/test/screenshots.mjs overview charging`. Set `HARNESS` to use another URL and `CHROME` to use another browser.
