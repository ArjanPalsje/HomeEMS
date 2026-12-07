# HomeEMS

Home energy management for Home Assistant. HomeEMS plans a **home battery**, **EV chargers** and **deferrable appliances** (washing machine, dishwasher, …) against the electricity price, the solar forecast and the expected house consumption. It also keeps the grid connection within its fuse limit.

Everything is set up from the UI. Nothing in the integration is tied to one brand or one country: any battery, charger or appliance that Home Assistant can control can be used. For a few integrations the entities are filled in automatically.

## What it does

| Area | What HomeEMS does |
|---|---|
| **Prices** | Four ways to enter the price: **current price** (one sensor with the price now; the rest of the horizon is learned from that sensor's history, or kept flat), **price blocks** (24 or 96 values for today in a sensor attribute, optionally a second sensor or attribute for tomorrow; also lists of `start`/`value` objects such as Nord Pool and ENTSO-e), **one fixed price**, and **day/night tariff**. Taxes, markup and VAT can be added. Export compensation can be fixed, **a number of cents below the import price**, the market price, the import price or read from a sensor. **Net metering** can be switched on, with an end date: after that date the export compensation applies. |
| **Forecasts** | House consumption is learned from the recorder history, with weekday and recent days weighted more. Solar forecast can come from **several sources at once**: integrations that feed the Energy dashboard (Forecast.Solar, Open-Meteo Solar, …) and sensors with forecast attributes (e.g. Solcast). They are combined by mean, median, min, max or first available. |
| **Home battery** | An optimiser over the whole price horizon (dynamic programming) decides when to charge from the grid, store solar, hold or discharge. Between plan updates a PI controller keeps the grid at zero ("zero on the meter"). An economic gate stops discharging when the current price is below what the stored energy cost. |
| **EV charging** | Modes: *off*, *solar*, *minimum + solar*, *normal*, *fast* and *smart*. *Smart* charges in the cheapest slots before the departure time. The charging current always stays within the free capacity of the grid connection. |
| **Appliances** | Plans the cheapest start so the run is finished by a chosen time, starts the appliance remotely, and learns the power profile from earlier runs. Appliances can be added by hand, as many as you like. |
| **Report card** | A Lovelace card for EV charging reimbursement reports (PDF / Excel) is included and loaded automatically. |

### Charging without following every peak

Turning an induction hob on and off makes the free current jump up and down. HomeEMS does not let the charger follow that:

- **Decreases are immediate.** When the free current drops, the charging current drops at once.
- **Increases wait for calm.** The current only goes up after *Calm time before increasing* has passed without the margin being smaller than the *Safety band*. The highest recent load is also kept in mind (peak hold).
- **Steps are limited.** Each increase is at most *Maximum increase per step*, and the next change waits until the charger has had time to respond (*Response time* + *Measurement delay*).

### Two meters on one channel

Many homes have a calibrated but slow meter (e.g. the P1 smart meter) next to a fast one (a CT clamp, an energy monitor that reports 10× per second). HomeEMS can use both:

```
estimate = accurate value + (fast value now − fast value at the moment of the accurate reading)
```

The fast meter detects changes quickly; the accurate meter stays the reference, so the result does not drift. Each meter has its own delay setting, so readings are aligned in time and the control does not oscillate. The same works for per-phase currents.

### State of charge of the car

Many cars do not report their state of charge (SOC) while charging, or not at all. HomeEMS keeps its own estimate. It starts from the last real SOC value and adds the energy delivered since then, using the charger's energy meter (or its power, as a fallback), the charging efficiency and the car's battery capacity. When a new real value arrives, the estimate starts again from there. Without any SOC sensor, you enter the SOC yourself with a number entity or a service call.

## Installation

### HACS (custom repository)

1. HACS → ⋮ → *Custom repositories* → add the URL of this repository, type **Integration**.
2. Install **HomeEMS** and restart Home Assistant.

### Manual

Copy `custom_components/homeems` to `<config>/custom_components/homeems` and restart Home Assistant.

## Setup

*Settings → Devices & services → Add integration → HomeEMS*

1. **Grid connection**: number of phases, main fuse, safety margin, and the grid power sensor (positive = import).
2. **Electricity price**: current price, price blocks (today and optionally tomorrow), one fixed price or day/night tariff; then the export compensation, net metering and its end date. The wizard checks that the sensor delivers prices and, if not, shows which attributes contain lists.
3. **Consumption and solar forecast**: how the house consumption is determined, and the solar forecast sources.

Then add devices on the integration page with **Add home battery**, **Add EV charger** and **Add appliance**. Pick a known device to have the entities filled in, or choose *Other / manual*.

| Preset | Integration | Notes |
|---|---|---|
| Anker SOLIX | `anker_solix_official` | Setpoint + direction select; keeps the battery in third-party-control mode. |
| go-e Charger | `goecharger_api2` | Mapped by entity suffix (`_amp`, `_frc`, `_car_value`, `_nrg_11`, `_eto`). **Not yet verified on a real charger**: check the suggested entities before saving. |
| Miele | `miele_lan` | Remote start button, "ready" and "running" states; heating-first power profile. |

Everything can be changed later under **Configure** (grid & meters, tariff, forecasts, control tuning) or **Reconfigure** on each device.

### Shadow mode (start here)

After setup the switch **Control devices** is **off**. HomeEMS then calculates everything and shows its decisions in the sensors, but writes nothing to any device. Compare its plan with your current setup. When you are happy with it, turn the switch on. When the grid measurement goes stale, the battery goes to 0 W and chargers go to their minimum current.

### Replacing an existing automation (e.g. Node-RED)

1. Install HomeEMS and leave it in shadow mode next to the existing flow for a few days.
2. Compare *Plan*, *Setpoint*, *Reason* and the charging current with what your flow does.
3. Disable the flow, then turn on **Control devices**. Do it the other way round to go back.

Only one system should write to a device at a time.

## Entities

| Device | Entities |
|---|---|
| HomeEMS | status, plan, import/export price, savings, expected consumption today, next charge window, *control devices*, *plan now*; disabled by default: grid power, free current |
| Home battery | mode (*automatic*, *zero on the meter*, *charge*, *hold*, *off*), setpoint, reason, cost of stored energy |
| EV charger | mode, target SOC, minimum SOC, departure, energy to charge, car SOC (estimated), charging current setpoint, energy needed / planned, next charge, car connected |
| Appliance | status, ready by, planned start, expected energy, *plan run*, *cancel*, *plan automatically* |

## Services

| Service | Purpose |
|---|---|
| `homeems.schedule_appliance` | Plan a run (optionally: ready by, earliest start, duration, energy). Returns the job. |
| `homeems.cancel_appliance` | Cancel the planned run. |
| `homeems.set_ev_target` | Set target SOC, departure and/or mode of a charger. |
| `homeems.set_ev_soc` | Enter the car's current SOC. |
| `homeems.replan` | Recalculate now. |

Events are fired as `homeems_event` (for example appliance status changes), so you can build notifications on them.

## Planning cards

Three cards show what HomeEMS does and why. They are loaded automatically:

```yaml
type: custom:homeems-status-card      # what HomeEMS does now, in plain language, with prices and what comes next
```
```yaml
type: custom:homeems-plan-card        # price, power (house, car & appliances, battery, solar) and battery charge over the horizon
hours: 24                             # optional, default 24
```
```yaml
type: custom:homeems-schedule-card    # one row per device: when the battery, chargers and appliances are planned, over a price strip
hours: 24
```

All three take an optional `title` and, with more than one HomeEMS entry, `entry_id`. Hover a chart for the details of a time slot; the plan card also has a table view. They follow the Home Assistant language (English/Dutch), currency, time zone and dark mode. The data comes from the websocket command `homeems/plan` (optional `entry_id`), which you can also use in your own cards.

## EV charging report card

The card is loaded automatically; add it to a dashboard with:

```yaml
type: custom:homeems-ev-report-card
title: EV Charging Reports
```

It finds the charger's energy meter, power and status, and the import price, through HomeEMS. Time zone, language and currency follow Home Assistant. Everything else (tariff model, report details, options) can be set in the card editor or in the card itself. The card uses the recorder history, so keep those entities in the recorder.

## Development

```
custom_components/homeems/
  core/        pure Python: tariffs, prices, measurement, planning, control (no Home Assistant imports)
  adapters/    reading and writing Home Assistant entities
  runtime.py   ties it together: sampling, control loop, planning, storage
  *.py         config flow and entity platforms
frontend_src/  source of the report card (node frontend_src/build.js)
scripts/       gen_strings.py builds strings.json and translations (en, nl)
tests/core     unit tests of the core
tests/ha       tests inside Home Assistant (pytest-homeassistant-custom-component)
```

```bash
pip install pytest-homeassistant-custom-component
python -m pytest tests                       # Linux / macOS
PYTHONPATH="tests/ha;." python -m pytest -p fcntl_shim tests   # Windows (stubs Unix-only modules)
node --test frontend_src/test/                # report card
```

Translations: edit `scripts/gen_strings.py` and run `python scripts/gen_strings.py`.
