[‹ Back to the main page](../README.md)

# Development

```
custom_components/homeems/
  core/        pure Python: tariffs, prices, measurement, planning, control (no Home Assistant imports)
  adapters/    reading and writing Home Assistant entities
  runtime.py   ties it together: start and stop, sampling, the control loop and the writes
  parts/       the rest of the runtime by subject: battery, chargers, loads, the solar inverter's limit, overload, planning,
               history, notices, trips, storage
  frontend/    the panel and the cards
  extras.py    what is switched on apart: the month's highest quarter, CO2, the weather, learned rooms, the week report
  profiles.py  settings put over the normal ones for a while
  sun_only.py, hybrid.py, v2x.py   the control of a device only on solar surplus, a hybrid heat pump, a car that gives power back
  ownership.py one writer per actuator: which entities a device writes to
  presets.py   the entity choices known per integration
  voice.py, llm.py   questions and commands through Assist
  ev_notify.py the messages to phones
  debug.py, techlog.py, logfacts.py, diagnostics.py   the debug view, the technical log and the diagnostics
  websocket.py what the cards ask and get: the message with the whole plan (plan_payload) has a function per subject
  *.py         the config flow, the entity platforms and the HTTP API of the cards
frontend_src/  source of the report card (node frontend_src/build.js) and the front-end tests
scripts/       gen_strings.py keeps the translations in step with strings.json
tests/core     unit tests of the core
tests/ha       tests inside Home Assistant (pytest-homeassistant-custom-component)
images/   the screenshots; docs/*.md: the manual
```

A charger's control step (`_control_charger` in `parts/chargers.py`) goes through: who is plugged in and its session, the meters (`ChargerReading`), the sun it may have (`CarSun`), what the car should have and why (`ChargerWant`, from `_charger_wants`), the switch between one and all phases, and the command within the room on the connection. A new reason to charge belongs in `_charger_wants`, which also says what it asks of the phases.

**The home battery's step.** `parts/battery.py`, `_control_battery`: the reading (`_with_soc_grace`), what the connection leaves it (`_battery_limits`, one `BatteryLimits` per step, which the reaction and efficiency tests use too), what it should do (`_battery_inputs`, `_battery_decision`), the power for that (`_battery_setpoint`), then the guard, the month's peak and the battery's own maximum over it, and the write (`_send_battery`).

```bash
pip install pytest-homeassistant-custom-component
python -m pytest tests                       # Linux / macOS
PYTHONPATH="tests/ha;." python -m pytest -p fcntl_shim tests   # Windows (stubs Unix-only modules)
node --test frontend_src/test/                # front end
```

The report card is built with `node frontend_src/build.js`, which also puts the version of `manifest.json` in it: build it again after a change in `frontend_src/src/` and after a new version number. With `--check` it writes nothing and tells whether that is still to be done.

Texts: edit `strings.json` (English) and `translations/nl.json`, then run `python scripts/gen_strings.py`: it copies the English texts to `translations/en.json` and tells which keys or placeholders are missing in a language.

**Screenshots.** The images in `images/` come from the test harness `frontend_src/test/plan-harness.html`, which uses simulated data. To make them again:

1. Serve the folder that contains this repository, e.g. `python -m http.server 8765 --bind 127.0.0.1` one level above `HomeEMS/`.
2. Run `node frontend_src/test/screenshots.mjs` (Node 22+ and Chrome or Edge).

Add names to remake only some shots, e.g. `node frontend_src/test/screenshots.mjs overview charging`. Set `HARNESS` to use another URL and `CHROME` to use another browser.
