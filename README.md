<img src="custom_components/homeems/brand/icon.png" alt="HomeEMS" width="96" align="right">

# HomeEMS

Home energy management for Home Assistant. HomeEMS plans a **home battery**, **EV chargers** and **deferrable appliances** (washing machine, dishwasher, …) against the electricity price, the solar forecast and the expected house consumption. It also keeps the grid connection within its fuse limit.

Everything is set up from the UI. Nothing in the integration is tied to one brand or one country: any battery, charger or appliance that Home Assistant can control can be used. For a few integrations the entities are filled in automatically.

## What it does

| Area | What HomeEMS does |
|---|---|
| **Prices** | Four ways to enter the price: **current price** (one sensor with the price now; the rest of the horizon is learned from that sensor's history, or kept flat), **price blocks** (24 or 96 values for today in a sensor attribute, optionally a second sensor or attribute for tomorrow; also lists of `start`/`value` objects such as Nord Pool and ENTSO-e), **one fixed price**, and **day/night tariff**. Taxes, markup and VAT can be added. Export compensation can be fixed, **a number of cents below the import price**, the market price, the import price or read from a sensor. **Net metering** can be switched on, with an end date: after that date the export compensation applies. |
| **Forecasts** | House consumption is learned from the recorder history and **tunes itself**: every day HomeEMS checks which weighting (how many days back, same weekday or workday/weekend, older days less) would have predicted the household's own recent days best, and whether following the use of the last quarter improves the next hours. It also compares every quarter with what it expected beforehand and shows both on the dashboard. Solar forecast can come from **several sources at once**: integrations that feed the Energy dashboard (Forecast.Solar, Open-Meteo Solar, …) and sensors with forecast attributes (e.g. Solcast). They are combined by mean, median, min, max or first available. |
| **Home battery** | An optimiser over the whole price horizon (dynamic programming) decides when to charge from the grid, store solar, hold or discharge. Between plan updates a PI controller keeps the grid at zero ("zero on the meter"). An economic gate stops discharging when the current price is below what the stored energy cost. Optionally the battery **trades**: it sells to the grid when that pays (see below). It never feeds in at a negative export price. |
| **EV charging** | Modes: *off*, *solar*, *minimum + solar*, *normal*, *fast* and *smart*. *Smart* charges in the cheapest slots before the departure time. The charging current always stays within the free capacity of the grid connection. |
| **Appliances** | Plans the cheapest start so the run is finished by a chosen time, starts the appliance remotely, and learns the power profile from earlier runs. Appliances can be added by hand, as many as you like. |
| **Heating, cooling, hot water** | Thermostats (climate / water heater) get a higher setpoint when power is cheap or the sun shines and a lower one when it is expensive, always within your limits. Devices on a plain switch are switched with hysteresis, minimum on/off times and hard temperature limits. |
| **Switched loads** | Pumps, dehumidifiers and the like run a set number of hours per day in the cheapest hours before a "ready by" time, and on solar surplus. |
| **Self-tuning** | HomeEMS learns how fast the battery and the meter respond and tunes its control loop itself, with a guard that damps swinging at once. It also learns the real battery efficiency, the real power of each device and the real charging power per ampere (e.g. a car that charges on one phase), and plans with those values. |
| **Dashboard** | A **HomeEMS** page in the sidebar with tabs *Overview*, *Planning*, *Devices* and *Charging sessions*. Nothing to set up. |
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

Then add devices on the integration page with **Add home battery**, **Add EV charger** and **Add appliance**. Pick a known device to have the entities filled in, or choose *Other / manual*. An appliance can be:

| Type | Examples | How HomeEMS controls it |
|---|---|---|
| Appliance with a program | dishwasher, washing machine, dryer | plans the cheapest start before a "ready by" time |
| Heating | heat pump, electric heating, thermostat | comfort temperature, extra when cheap or sunny, a bit cooler when expensive |
| Cooling | air conditioning | the same, the other way round |
| Hot water | boiler, heat-pump water heater | heats further when cheap or sunny, optionally a number of hours per day |
| Switched load | pool pump, dehumidifier, heating element | a number of hours per day, cheapest first, and on solar surplus |

The forms are split into sections; the advanced settings are folded away and have sensible defaults.

| Preset | Integration | Notes |
|---|---|---|
| Anker SOLIX | `anker_solix_official` | Setpoint + direction select; keeps the battery in third-party-control mode, and selects that mode again when the battery stands still. |
| go-e Charger | `goecharger_api2` | Mapped by entity suffix (`_amp`, `_frc`, `_car_value`, `_nrg_11`, `_eto`). **Not yet verified on a real charger**: check the suggested entities before saving. |
| Miele | `miele_lan` | Remote start button, "ready" and "running" states; heating-first power profile. |
| Marstek Venus | `marstek_modbus` | Separate charge and discharge power plus the force-mode select; keeps *RS485 control mode* switched on. Its controls are disabled by default in that integration: enable them first. |
| Sessy | `sessy` | One power setpoint (positive = discharging) and the `api` strategy. |
| Zendure | `zendure_ha` | `manual_power` (positive = discharging) and the `manual` operation, found on the integration's manager device. |
| SolarEdge | `solaredge_modbus_multi` | Needs *storage control* enabled in that integration. Charge/discharge limits with the storage command mode, in `Remote Control`; mind its command timeout. |
| Wallbox, Zaptec, Peblar, OCPP | `wallbox`, `zaptec`, `peblar`, `ocpp` | Charging current, on/off switch, plug status (with the states that mean a car is connected), power and session energy. |

The new presets were mapped from each integration's source code, not tested on the devices: check the suggested entities and the sign settings before saving. Not covered, because their integrations have no power setting HomeEMS can write: Growatt (only percentage limits and time slots), Huawei (forced charging only through services), Easee (current only through services), EcoFlow.

Everything can be changed later under **Configure** (grid & meters, tariff, forecasts, control tuning) or **Reconfigure** on each device.

### Shadow mode (start here)

**Battery that stands still.** Some batteries accept a new setpoint but keep standing at 0 W until their control mode is selected again. Under **Reconfigure** on the battery, section *Control details*, set *Kick option when the battery stands still* (Anker SOLIX: `custom_mode`, filled in by the preset). When HomeEMS asks for at least 200 W and the battery stays near 0 W for the *stand-still time* (default 90 s), while it is not full or empty, HomeEMS selects that option for 2 seconds, then the control mode again, and repeats the setpoint. If that does not help, it waits longer before each next try (5 minutes, doubling up to 30 minutes). Each kick is logged and fires a `homeems_event` of type `battery_stall_kick`. Leave the option empty to switch this off.

After setup the switch **Control devices** is **off**. HomeEMS then calculates everything and shows its decisions in the sensors, but writes nothing to any device. Compare its plan with your current setup. When you are happy with it, turn the switch on. When the grid measurement goes stale, the battery goes to 0 W and chargers go to their minimum current.

### Replacing an existing automation (e.g. Node-RED)

1. Install HomeEMS and leave it in shadow mode next to the existing flow for a few days.
2. Compare *Plan*, *Setpoint*, *Reason* and the charging current with what your flow does.
3. Disable the flow, then turn on **Control devices**. Do it the other way round to go back.

Only one system should write to a device at a time.

## Entities

| Device | Entities |
|---|---|
| HomeEMS | status, plan, import/export price, savings, expected consumption today, next charge window, *control devices*, *plan now*, *self-tuning* (switch, status, *reset what was learned*); disabled by default: grid power, free current |
| Home battery | mode (*automatic*, *zero on the meter*, *charge*, *hold*, *off*), *trading*, trading: minimum profit and reserve, setpoint, reason, cost of stored energy |
| EV charger | mode, target SOC, minimum SOC, departure, energy to charge, car SOC (estimated), charging current setpoint, energy needed / planned, next charge, car connected |
| Appliance | status, ready by, planned start, expected energy, *plan run*, *cancel*, *plan automatically* |
| Heating / cooling / hot water / switched load | status (*extra*, *normal*, *saving*, *on*, *off*), target temperature, running time, comfort temperature, hours per day, *controlled by HomeEMS* |

## Services

| Service | Purpose |
|---|---|
| `homeems.schedule_appliance` | Plan a run (optionally: ready by, earliest start, duration, energy). Returns the job. |
| `homeems.cancel_appliance` | Cancel the planned run. |
| `homeems.set_ev_target` | Set target SOC, departure and/or mode of a charger. |
| `homeems.set_ev_soc` | Enter the car's current SOC. |
| `homeems.replan` | Recalculate now. |

Events are fired as `homeems_event` (for example appliance status changes), so you can build notifications on them.

## Trading and negative export prices

The switch **Trading (sell to the grid)** on the battery device, also on the *Devices* tab, is off by default. The settings are under **Reconfigure** on the battery, section *Trading*:

| Setting | What it does |
|---|---|
| Trading | on/off (also a switch on the dashboard) |
| Minimum profit per kWh sold | selling must earn at least this much per kWh on top of what the energy cost (charging, losses, wear); higher = only at real peaks (default 2 ct) |
| Buffer on top of house use | a buffer (state of charge) kept on top of the expected house use until the next charge (default 30 %) |
| Maximum power to the grid | most power delivered to the grid while selling; 0 = the battery's maximum |

How much can be sold: the stored energy, minus the expected house use until the next charge, minus the buffer. Example: a 10 kWh battery that is full, 5 kWh expected house use until the next charge and a 20 % buffer: 3 kWh can be sold. After a sale the house does not use the buffer until the battery is charged again. When the house has used more than forecast in the last 3 hours, HomeEMS adds extra buffer on its own (the extra use times the forecast until the next charge, at most half the battery).

The *battery budget* card (`custom:homeems-battery-budget-card`, also on the *Overview* tab) draws the battery as a picture with this split: the discharge limit, the house until the next charge, the buffer, the tradable part and the zone above the charge limit. Each part shows its share in % and kWh. The picture shows how the battery is divided; the current charge level is the tick below it. Under the picture the card lists what is planned for the coming hours (`hours`, default 24): selling to the grid (energy, when, earnings), supplying the house, and charging with the share of solar and grid. Hatched means not used: the tradable part while trading is off, and the zone above the charge limit.

The minimum profit and the reserve are also number entities on the battery, and can be changed on the *Devices* tab while trading is on. A change made there stays until you change the same setting in the form.

* **Off:** the battery discharges only to cover the house.
* **On:** the optimiser may also discharge to the grid when the house needs little and the export price is high enough to pay for charging, conversion losses and battery wear. The plan shows those hours as *sell* (€).

When the export price is **zero or negative**, HomeEMS never sells, even with trading on. The battery then only covers the house and stores solar surplus instead of exporting it. If the export price turns negative while a sale is running, the controller drops back to "zero on the meter" at once.

HomeEMS cannot curtail the solar inverter. When the battery is full and the export price is negative, surplus solar is still exported.

The price chart's scale follows the import price (not from zero), so cheap and expensive hours stand out. The import price line is coloured from green (cheap) to red (expensive), the same scale as the schedule. An export price far below the import price (e.g. a fixed 0) is not drawn but named in the legend, so it does not flatten the chart. In the power and battery charts, measured values are solid lines and expected values dashed.

## Self-tuning

The switch **Self-tuning** is on by default. HomeEMS then learns, from normal operation and without test steps:

* **The control loop of the battery.** It fits how the grid meter follows a change of the battery setpoint (gain, dead time, time constant) and derives the PI settings from that (SIMC rules). New settings are adopted gradually, every five minutes at most. When the grid power starts to swing around zero, the settings are lowered at once.
* **The battery efficiency.** Energy in and out per percent of charge, measured over at least 8 % of charge; used after three runs.
* **The real power of devices.** A heat pump or pump is planned with the power it really draws while it runs, and a charger with the power it really delivers per ampere (a car that charges on one phase of a three-phase charger is recognised).

The values you entered under **Configure** are the starting point and stay as a fallback: switch self-tuning off and HomeEMS uses them again. **Reset what was learned** starts over (e.g. after replacing the battery or the meter). Everything learned is shown on the *Devices* tab and in the attributes of the *Self-tuning* sensor. Learning only happens while **Control devices** is on, because only then are the setpoints HomeEMS's own.

## Dashboard

The integration adds a **HomeEMS** page to the sidebar (no YAML, no resources):

| Tab | Shows |
|---|---|
| Overview | what HomeEMS does now and why, the electricity price for the next 24 hours, coming up; the energy plan for the next 12 hours |
| Planning | the energy plan and the schedule per device over the next 24 hours |
| Devices | every device with its controls: battery mode and trading, charging mode, target and departure, comfort temperature, hours per day, plan / cancel; and what self-tuning has learned |
| Charging sessions | the EV charging report (only with a charger) |

The switch in the header turns **Control devices** on and off. In the charts the left part shows what was **measured** (kept for 48 hours) and the right part the **plan**. The time window follows the data: it ends where the plan ends (often midnight, until the prices for tomorrow are known) and looks back half as far, as far as there are measurements.

## Planning cards

The same cards can be put on any dashboard. They are loaded automatically:

```yaml
type: custom:homeems-status-card      # what HomeEMS does now, in plain language, with prices and what comes next
```
```yaml
type: custom:homeems-plan-card        # price, power (house, car & appliances, battery, solar) and battery charge over the horizon
hours: 12                             # optional, at most this many hours ahead (default 12)
```
```yaml
type: custom:homeems-schedule-card    # one row per device: when the battery, chargers and appliances are planned, over a price strip
hours: 12
```
```yaml
type: custom:homeems-devices-card     # every device with its controls
```

### Cards for one device

```yaml
type: custom:homeems-charger-card     # one EV charger: car charge and target, why it charges or waits, energy still needed,
device: Driveway                      #   planned energy and expected cost, the coming hours over a price strip, mode, target,
hours: 12                             #   minimum and departure. device = the charger's name or id (default: the first charger)
```
```yaml
type: custom:homeems-charger-compact-card  # the same charger, compact for a wall panel: state (with power while charging),
device: Driveway                           #   state of charge against the target, when it is ready and what it costs, and
                                           #   large buttons for mode, target, departure and pause
```
```yaml
type: custom:homeems-battery-card     # the home battery: charge, power, why, what it does next, savings, cost of the stored
hours: 12                             #   energy, the coming hours (height = charge, colour = charging / discharging), mode, trading
```
```yaml
type: custom:homeems-flow-card           # right now as a picture: a house at dusk seen from the front, solar panels on the roof, the
                                         #   home battery on the wall, a garage with the charger and the car on the driveway in front
                                         #   (each only when configured); the cables light up where power flows (solar yellow). Below it: what
                                         #   powers the house now and the battery's next step (for example "Discharging at 17:45")
status: false                            #   optional: only the picture
weather: weather.home                    #   optional: the weather in the sky (sun, moon and stars, clouds, rain, snow, fog,
                                         #   lightning); default: the weather entity under Configure → Display
house: semi_detached                     #   optional: detached (default), semi_detached (a pair under one roof, yours on the
                                         #   right with an open carport; the meter cupboard on the front wall, the charger
                                         #   right of the big window with the car beside it, the battery in the carport,
                                         #   the grid from the street) or terraced (yours in
                                         #   the middle of a row; the battery and charger by the front door, the car on the
                                         #   paved front garden); default: the house under Configure → Display
```
```yaml
type: custom:homeems-stats-card          # one tile per part (solar, battery, house, grid, charger): power now and today's energy;
                                         #   a tap opens the matching tab of the HomeEMS page
```
```yaml
type: custom:homeems-energy-card         # energy today (or tomorrow, expected): solar, house use and battery charging as areas,
                                         #   measured solid and expected dashed, with a "now" line and the value under the pointer
```
```yaml
type: custom:homeems-battery-budget-card  # the battery as a picture: discharge limit, house until the next charge, buffer,
hours: 24                                 #   tradable part and charge limit, in % and kWh (hatched = not used), the charge level
                                          #   as a tick, and what is planned: selling, supplying the house, charging (% solar)
```
```yaml
type: custom:homeems-price-card       # the price now (cheap / average / expensive), the coming hours from green to red,
hours: 24                             #   cheapest, most expensive, average and the cheapest block of `window` hours in a row
window: 3
```
```yaml
type: custom:homeems-appliance-card   # one appliance: planned start, ready-by time (editable), duration, energy, cost now vs
device: Dishwasher                    #   planned, the planned run over a price strip, plan / cancel, plan automatically
```

In the dashboard editor these cards have their own settings form. Without `device` they show the first device of that kind.

All take an optional `title` and, with more than one HomeEMS entry, `entry_id`. Hover a chart for the details of a time slot; the plan card also has a table view. They follow the Home Assistant language (English/Dutch), currency, time zone and dark mode. The data comes from the websocket command `homeems/plan` (optional `entry_id`), which you can also use in your own cards.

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
