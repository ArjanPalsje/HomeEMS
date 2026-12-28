<img src="custom_components/homeems/brand/icon.png" alt="HomeEMS" width="96" align="right">

# HomeEMS

**Home energy management for Home Assistant.** HomeEMS plans your **home battery**, **EV chargers**, **appliances**, **heating** and **switched loads** against the electricity price, the solar forecast and the expected house use, and keeps the grid connection within its fuse limit.

Everything is set up from the UI. Nothing is tied to one brand or one country: any battery, charger or appliance that Home Assistant can control can be used. For a few integrations the entities are filled in automatically.

![The HomeEMS page: what happens now, the house as a live picture, prices and the plan](docs/images/overview.png)

<p align="center"><sub>All screenshots come from the test harness in this repository (simulated data), not from a real home.</sub></p>

## Highlights

- 🔋 **Battery that plans ahead.** An optimiser looks at the whole price horizon and picks when to charge, store solar, hold or discharge. Between plans a PI loop keeps the meter at zero. Optional **trading** sells to the grid when that pays.
- 🚗 **Smart EV charging.** The car is ready by the departure time in the cheapest hours, never above the fuse limit. The departure can **follow a calendar**, with the distance to each appointment worked out.
- 🧺 **Appliances, heating, hot water, pumps.** HomeEMS gives each a start time or setpoint. It uses the cheapest hours and solar surplus, and stays within your limits.
- ☀️ **Solar surplus in your order.** You drag your devices into the order you want. The same can be set for a **full grid connection**.
- ❄️ **Degrees on the sun.** A freezer gets some degrees colder on solar surplus, a room or boiler some degrees warmer. Afterwards exactly the old set temperature comes back.
- 🔥 **Gas or electricity.** A hybrid heat pump runs on whichever makes the cheapest heat this hour. A boiler gets its hot run against legionella at the cheapest or sunniest moment.
- 🗣️ **Ask it.** "When is the car full?", "Charge the car to 80 percent": questions and commands through Home Assistant's voice assistant.
- 🧠 **Self-tuning.** HomeEMS learns its control loop, the battery efficiency, the real power of each device and the house use pattern. It shows what it learned.
- 🛡️ **Shadow mode first.** After setup HomeEMS calculates everything but writes nothing until you turn on **Control devices**.
- 📊 **A complete dashboard with nothing to set up.** A sidebar page with tabs and notifications, plus more than 20 cards for your own dashboards.

<table>
<tr>
<td width="33%"><img src="docs/images/flow-day.png" alt="Flow card on a sunny day"></td>
<td width="33%"><img src="docs/images/flow-night.png" alt="Flow card at night, dark mode: the house on the battery"></td>
<td width="33%"><img src="docs/images/flow-rain.png" alt="Flow card in the rain, a terraced house"></td>
</tr>
<tr>
<td align="center"><sub>Sunny, detached house</sub></td>
<td align="center"><sub>Night, semi-detached, dark mode</sub></td>
<td align="center"><sub>Rain, terraced house, car charging</sub></td>
</tr>
</table>

### Choose the picture of your house

The live picture on the *Now* tab and on the flow card comes in thirteen kinds: the detached, semi-detached (two views) and terraced house shown above, and these. You choose one under *Settings → Display*; a card can have its own.

<table>
<tr>
<td width="33%" align="center"><img src="docs/images/house-modern.png" alt="Modern villa"><br><sub>Modern villa (<code>modern</code>)</sub></td>
<td width="33%" align="center"><img src="docs/images/house-barn.png" alt="Barn house"><br><sub>Barn house (<code>barn</code>)</sub></td>
<td width="33%" align="center"><img src="docs/images/house-brick.png" alt="Brick house, with more detail"><br><sub>Brick house, with more detail (<code>brick</code>)</sub></td>
</tr>
<tr>
<td width="33%" align="center"><img src="docs/images/house-small.png" alt="Small cottage"><br><sub>Small cottage (<code>small</code>)</sub></td>
<td width="33%" align="center"><img src="docs/images/house-semi_brick.png" alt="Semi-detached, brick"><br><sub>Semi-detached, brick (<code>semi_brick</code>)</sub></td>
<td width="33%" align="center"><img src="docs/images/house-semi_modern.png" alt="Semi-detached, modern"><br><sub>Semi-detached, modern (<code>semi_modern</code>)</sub></td>
</tr>
<tr>
<td width="33%" align="center"><img src="docs/images/house-terraced_brick.png" alt="Terraced, brick"><br><sub>Terraced, brick (<code>terraced_brick</code>)</sub></td>
<td width="33%" align="center"><img src="docs/images/house-terraced_modern.png" alt="Terraced, modern"><br><sub>Terraced, modern (<code>terraced_modern</code>)</sub></td>
<td width="33%" align="center"><img src="docs/images/house-apartment.png" alt="Apartment"><br><sub>Apartment (<code>apartment</code>)</sub></td>
</tr>
</table>

The line to the house, the car or the battery turns yellow while the sun gives 80% or more of its power, and the line to the grid when you export solar power. A line turns blue while more than half of its power comes from the home battery, and the battery's own line while it discharges. Under **Settings → Display** you choose both colours, or switch either of them off. For one card there is *Lines always green*.

---

## Contents

[What it does](#what-it-does) · [Screens](#screens) · [Cards](#cards) · [Installation](#installation) · [Setup](#setup) · [Shadow mode](#shadow-mode-start-here) · [Entities](#entities) · [Services](#services) · [Trading](#trading-and-negative-export-prices) · [Self-tuning](#self-tuning) · [Development](#development)

## What it does

| Area | What HomeEMS does |
|---|---|
| **Prices** | You can enter the price in four ways. **Current price** is one sensor with the price now; the rest of the horizon is learned from that sensor's history, or kept flat. **Price blocks** are 24 or 96 values for today in a sensor attribute, optionally with a second sensor or attribute for tomorrow; lists of `start`/`value` objects such as Nord Pool and ENTSO-e also work. The other two are **one fixed price** and a **day/night tariff**. Taxes, markup and VAT can be added. Export compensation can be fixed, **a number of cents below the import price**, the market price, the import price or read from a sensor. **Net metering** can be switched on with an end date; after that date the export compensation applies. A price predicted beyond the known prices is fine for planning, but HomeEMS never acts on it now, for example by selling or charging at a negative price. The import price sensor shows this in its attribute `price_quality`: `known`, `predicted` or `unknown`. |
| **Forecasts** | House use is learned from the recorder history and **tunes itself**. Every day HomeEMS checks which weighting would have predicted your own recent days best: how many days back, same weekday or workday/weekend, and older days counting less. It also checks whether following the use of the last quarter improves the next hours. Solar forecasts can come from **several sources at once**: integrations that feed the Energy dashboard (Forecast.Solar, Open-Meteo Solar, …) and sensors with forecast attributes (e.g. Solcast). They are combined by mean, median, min, max or first available. |
| **Solar in the plan** | You choose per solar installation. **Self-consumption** counts your own solar power as free, so the plan uses as much of it at home as it can. With **Cheap**, solar is worth what the grid pays for it, so the plan exports when that pays more and charges from the grid when the grid is cheaper. |
| **Home battery** | An optimiser over the whole price horizon (dynamic programming) decides when to charge from the grid, store solar, hold or discharge. Between plan updates a PI controller keeps the grid at zero ("zero on the meter"). An economic gate stops discharging when the current price is below what the stored energy cost. Optionally the battery **trades**: it sells to the grid when that pays (see [below](#trading-and-negative-export-prices)). It never feeds in at a negative export price. |
| **EV charging** | Modes: *off*, *solar*, *normal*, *fast* and *smart*. *Smart* charges in the cheapest slots before the departure time. The goal is a **fixed target** or it **follows a calendar**: the next appointment sets the departure and, from its location, the charge needed for the trip there and back. The charging current always stays within the free capacity of the grid connection. |
| **Phases** | On a multi-phase connection without phase meters, HomeEMS by default assumes the house use it cannot place may all be on one phase (*Safe*, `worst_case`). A charger or battery then never takes room on a phase that may be full. *Evenly spread* is only right when your loads are known to be balanced. |
| **Appliances** | HomeEMS plans the cheapest start so the run is finished by a chosen time, and starts the appliance remotely. It learns the power profile from earlier runs. You can add as many appliances as you like. |
| **Heating, cooling, hot water** | Thermostats (climate / water heater) get a higher setpoint when power is cheap or the sun shines, and a lower one when it is expensive, always within your limits. Devices on a plain switch use hysteresis, minimum on/off times and hard temperature limits. |
| **Degrees on solar surplus** | For a thermostat, or a `number` / `input_number` with the set temperature (a freezer, for example). HomeEMS remembers the value it finds, adds the degrees you choose while there is solar surplus (or takes them off, for cooling), and writes exactly the old value back when the surplus is gone. It stays within your lower and upper limit. A thermostat that is off stays off, and a value you change by hand is yours. |
| **Against legionella** | A boiler gets a hot run every so many days, planned at the cheapest or sunniest moment of the two days before it is due. If the water already got hot enough on solar surplus, the run is skipped. Needs a sensor for the water temperature. It helps, but it is no guarantee: follow the advice of the maker and your installer. |
| **Hybrid heat pump** | HomeEMS compares the cost of heat from gas (price, boiler efficiency) and from electricity (price, solar surplus, and the heat pump's efficiency at the outdoor temperature) for every hour, and sets the source: an option of a select, or a switch. It keeps a minimum time between changes and does not switch for a small difference. |
| **Switched loads** | Pumps, dehumidifiers and the like run a set number of hours per day, in the cheapest hours before a "ready by" time, and on solar surplus. |
| **Self-tuning** | HomeEMS learns how fast the battery and the meter respond and tunes its own control loop; a guard damps any swinging at once. It also learns the real battery efficiency, the real power of each device and the real charging power per ampere (e.g. a car that charges on one phase), and plans with those values. |
| **Dashboard** | A **HomeEMS** page in the sidebar with tabs, notifications and settings. Nothing to set up. |
| **Report card** | A Lovelace card for EV charging reimbursement reports (PDF / Excel) is included and loaded automatically. |

<details>
<summary><b>Charging without following every peak</b></summary>

Turning an induction hob on and off makes the free current jump up and down. HomeEMS does not let the charger follow that:

- **Decreases are immediate.** When the free current drops, the charging current drops at once.
- **Increases wait for calm.** The current only goes up after *Calm time before increasing* has passed without the margin getting smaller than the *Safety band*. The highest recent load is also kept in mind (peak hold).
- **Steps are limited.** Each increase is at most *Maximum increase per step*. The next change waits until the charger has had time to respond (*Response time* + *Measurement delay*).

</details>

<details>
<summary><b>Two meters on one channel</b></summary>

Many homes have a calibrated but slow meter (e.g. the P1 smart meter) next to a fast one (a CT clamp, or an energy monitor that reports 10× per second). HomeEMS can use both:

```
estimate = accurate value + (fast value now − fast value at the moment of the accurate reading)
```

The fast meter detects changes quickly, and the accurate meter stays the reference, so the result does not drift. Each meter has its own delay setting, so readings line up in time and the control does not oscillate. The same works for per-phase currents.

Many phase meters give a current without its direction, so a phase that exports counts as loaded (the safe side). When the phases together match the grid meter only with their sign, HomeEMS recognises within a minute of exporting that the meter does show the direction, and an exporting phase then leaves its full room.

</details>

<details>
<summary><b>State of charge of the car</b></summary>

Many cars do not report their state of charge (SOC) while charging, or not at all, so HomeEMS keeps its own estimate. It starts from the last real SOC value and adds the energy delivered since then. For that it uses the charger's energy meter (or its power, as a fallback), the charging efficiency and the car's battery capacity. When a new real value arrives, the estimate starts again from there. Without any SOC sensor, you enter the SOC yourself with a number entity or a service call.

</details>

---

## Screens

The integration adds a **HomeEMS** page to the sidebar; there is no YAML and no resource to add. The tabs follow your setup; for example, *EV charger* only shows when you have a charger. The bell opens the notifications, and the gear opens the settings. The header shows whether HomeEMS is in **shadow mode** or controls the devices, and has a button to plan again.

### Now

What HomeEMS does now and why, in plain language. It shows the house as a live picture, the electricity price, the battery budget and what comes next. In dark mode the page follows Home Assistant's theme.

<img src="docs/images/overview-dark.png" alt="The Now tab in dark mode">

### Plan

The **energy plan** over the coming hours. The import price runs from green (cheap) to red (expensive). Power is shown per flow (house, car and appliances, solar, battery, grid), with the battery's charge below. The left part is **measured**, as solid lines; the right part is **planned**, as dashed lines. Below the plan is the **schedule**: one row per device over a price strip. A table view, time zoom (3 h – 72 h) and peak/mean modes are at the top.

<img src="docs/images/planning.png" alt="The Plan tab: energy plan and schedule">

### Devices

Every device with its controls. For the battery that is the mode and trading; for a charger the mode, target and departure; for heating the comfort temperature; for a switched load its hours per day; for an appliance *plan* and *cancel*.

<img src="docs/images/devices.png" alt="The Devices tab">

### EV charger

The charger as a large live display: state, charge and target, charging speed, ready time, cost of this session, and the plan for the next 24 hours with the car's charge and charging power over the price.

The **charging calendar** sits below it and is folded by default. The folded line shows the next appointment. Open it to see the week or the month:

- **Drag** an appointment to move it.
- **Double-click** an appointment to put a copy **2 hours later**, which you can then drag.
- **Alt-drag** copies instead of moves.
- **Right-click** or **press and hold** to copy it to the clipboard, then paste it on another day.

An appointment with a **location** makes HomeEMS charge for the distance there and back.

<img src="docs/images/charging.png" alt="The EV charger tab with the charging calendar">

<table>
<tr>
<td width="68%"><img src="docs/images/calendar.png" alt="The charging calendar, week view"></td>
<td width="32%"><img src="docs/images/calendar-event.png" alt="Editing an appointment with a location"></td>
</tr>
<tr>
<td align="center"><sub>Week view: recurring and all-day appointments, the "now" line</sub></td>
<td align="center"><sub>Edit, copy or delete an appointment</sub></td>
</tr>
</table>

**How the car follows the solar surplus** is a setting of the charger (on this tab, or under *Settings → the charger → Car*):

| | Starts | With too little sun |
|---|---|---|
| **Standard** | after the start delay | goes on at the lowest current, and stops after the stop delay |
| **Pure sun** | after a minute of enough sun without a break | stops at once (it takes a few seconds to tell a cloud from a kettle) |
| **Hybrid** | after a minute of enough sun without a break | goes on at the lowest current with some grid power: the more it is short, the sooner it stops |

For *Hybrid* you set the curve yourself: a graph with four points you can drag, with the values of each point below it. Standard: 50 W short for 600 s, 100 W for 200 s, 300 W for 60 s, 800 W or more for 20 s. When the shortfall changes along the way, the time left changes with it. For *Pure sun* and *Hybrid* a shortfall of up to 50 W does not count, and that limit and the minute can be changed too. This is about charging on surplus: grid charging that *smart* mode planned goes on as planned.

### History

**Day in review** for any day. It shows solar, house use (with the car apart), what went into the car, import and export with their cost, battery charge with the part from the sun, net cost and savings. The day is drawn per hour (energy) or per minute (power), and every device gets its share.

<img src="docs/images/history.png" alt="The History tab: day in review">

### Insights

**Looking back:** the plan against what really happened, and use per device. **Self-learning and sensors:** what self-tuning has learned (control loop, round-trip efficiency, forecast accuracy, planning reserve, real device power) and a check of every sensor. Below that comes one section per device with its technical details.

<img src="docs/images/insight.png" alt="The Insights tab">

### Notifications

The bell in the header turns orange and shows how many notifications are waiting. They include:

- a negative price now or soon;
- a car to plug in before a trip;
- the charge planned for a calendar trip;
- a calendar that cannot be read;
- the monthly savings;
- Home Assistant repair notices from HomeEMS.

<img src="docs/images/notifications.png" alt="The notifications page">

### Settings

The gear opens the settings: grid connection, meters, tariff, forecast, control and display, plus every device. You can also add devices there. Two pages set **who goes first**:

- **Solar surplus order:** drag the devices that use solar surplus (cars, the home battery, switched devices) into order. The top one takes what it can use, and the rest goes to the next.
- **Full connection order:** set apart which device gets room first when the grid connection is full.

<img src="docs/images/settings-order.png" alt="Settings: the solar surplus order">

---

## Cards

All cards are loaded automatically and have their own settings form in the dashboard editor. Every card takes an optional `title` and, with more than one HomeEMS entry, `entry_id`. Cards for one device take `device` (its name or id); without it they show the first device of that kind. Hover a chart for the details of a time slot. The cards follow Home Assistant's language (English/Dutch), currency, time zone and dark mode.

<table>
<tr>
<td width="33%" valign="top"><img src="docs/images/status-card.png" alt="Status card"><br><code>custom:homeems-status-card</code><br><sub>What HomeEMS does now, in plain language, with prices and what comes next.</sub></td>
<td width="33%" valign="top"><img src="docs/images/charger-card.png" alt="Charger card"><br><code>custom:homeems-charger-card</code><br><sub>One EV charger: the car's charge and target, why it charges or waits, the energy still needed, planned energy and cost, the coming hours, mode, target, minimum and departure.</sub></td>
<td width="33%" valign="top"><img src="docs/images/compact-card.png" alt="Compact charger card"><br><code>custom:homeems-charger-compact-card</code><br><sub>The same charger, compact for a wall panel: state, charge against the target, ready time and cost. Large buttons for mode, <b>follow calendar / fixed target</b>, target, departure and pause.</sub></td>
</tr>
<tr>
<td valign="top"><img src="docs/images/battery-card.png" alt="Battery card"><br><code>custom:homeems-battery-card</code><br><sub>The home battery: charge, power, why, what it does next, savings, the cost of the stored energy, the coming hours, mode and trading.</sub></td>
<td valign="top"><img src="docs/images/battery-budget.png" alt="Battery budget card"><br><code>custom:homeems-battery-budget-card</code><br><sub>The battery as a picture, split into discharge limit, house until the next charge, buffer, tradable part and charge limit. Below it, what is planned: selling, supplying the house, charging (% solar).</sub></td>
<td valign="top"><img src="docs/images/flow-day.png" alt="Flow card"><br><code>custom:homeems-flow-card</code><br><sub>Right now as a picture: house, solar panels, battery, charger and car. The cables light up where power flows; the weather is in the sky.</sub></td>
</tr>
<tr>
<td valign="top"><img src="docs/images/price-card.png" alt="Price card"><br><code>custom:homeems-price-card</code><br><sub>The price now, the coming hours from green to red, the cheapest and most expensive hour, the average, and the cheapest block of <code>window</code> hours.</sub></td>
<td valign="top"><img src="docs/images/price-heatmap.png" alt="Price heatmap card"><br><code>custom:homeems-price-heatmap-card</code><br><sub>The price per hour for today and tomorrow as a heatmap.</sub></td>
<td valign="top"><img src="docs/images/usage-card.png" alt="Usage card"><br><code>custom:homeems-usage-card</code><br><sub>Use per device today or yesterday, with the rest of the house.</sub></td>
</tr>
<tr>
<td valign="top"><img src="docs/images/plan-card.png" alt="Plan card"><br><code>custom:homeems-plan-card</code><br><sub>Price, power and battery charge over the horizon.</sub></td>
<td valign="top"><img src="docs/images/schedule-card.png" alt="Schedule card"><br><code>custom:homeems-schedule-card</code><br><sub>One row per device over a price strip.</sub></td>
<td valign="top"><img src="docs/images/appliance-card.png" alt="Appliance card"><br><code>custom:homeems-appliance-card</code><br><sub>One appliance: planned start, ready-by time (editable), duration, energy, cost now against planned, plan / cancel, plan automatically.</sub></td>
</tr>
</table>

Also available: `homeems-devices-card` (every device with its controls), `homeems-stats-card` (one tile per part, power now and today), `homeems-energy-card` (energy today or tomorrow), `homeems-day-card` (day in review), `homeems-calendar-card` (the charging calendar) and `homeems-ev-report-card` (see [below](#ev-charging-report-card)).

<details>
<summary><b>Card YAML</b></summary>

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
```yaml
type: custom:homeems-charger-card     # one EV charger: car charge and target, why it charges or waits, energy still needed,
device: Driveway                      #   planned energy and expected cost, the coming hours over a price strip, mode, target,
hours: 12                             #   minimum and departure. device = the charger's name or id (default: the first charger)
```
```yaml
type: custom:homeems-charger-compact-card  # the same charger, compact for a wall panel: state (with power while charging),
device: Driveway                           #   state of charge against the target, when it is ready and what it costs, and
                                           #   large buttons for mode, goal (follow calendar / fixed target), target,
                                           #   departure and pause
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
house: semi_detached                     #   optional, default: the house under Settings → Display. detached, semi_detached (seen from
                                         #   the street), semi_detached_front, semi_brick, semi_modern, terraced, terraced_brick,
                                         #   terraced_modern, modern, barn, brick, small or apartment
scroll_still: true                       #   optional, for every card: no new values and no movement while the page scrolls;
                                         #   only useful when a page scrolls unevenly (default: false)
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
```yaml
type: custom:homeems-calendar-card    # the charging calendar: week or month, drag to move, double-click to copy 2 h later,
entity: calendar.trips                #   Alt-drag to copy, right-click / hold to copy to the clipboard
view: week                            #   optional: week (default) or month
open: false                           #   optional: unfolded at first (default folded; a click on the title is remembered)
```

The plan card also has a table view. The data comes from the websocket command `homeems/plan` (optional `entry_id`), which you can also use in your own cards.

</details>

---

## Installation

### HACS (custom repository)

1. In HACS, open ⋮ → *Custom repositories* and add the URL of this repository with type **Integration**.
2. Install **HomeEMS** and restart Home Assistant.

### Manual

Copy `custom_components/homeems` to `<config>/custom_components/homeems` and restart Home Assistant.

## Setup

Go to *Settings → Devices & services → Add integration → HomeEMS* and enter your grid connection and price. After that, everything is set up on the **Settings** page of the HomeEMS dashboard. No YAML is needed.

### Step by step

When nothing is set up yet, the step-by-step setup opens by itself. You can also start it from *Settings*, stop at any moment and go on later. Each step says what it is for, and a step that does not apply to you can be skipped.

<table>
<tr>
<td width="50%" valign="top"><b>1. Your grid connection.</b> The phases, the main fuse and the sensor of your smart meter.<br><img src="docs/images/setup-grid.png" alt="Step 1: the grid connection"></td>
<td width="50%" valign="top"><b>2. Your energy contract.</b> Price blocks, a day/night tariff, one fixed price, or the current price only.<br><img src="docs/images/setup-tariff.png" alt="Step 3: the energy contract"></td>
</tr>
<tr>
<td valign="top"><b>3. What do you have?</b> Solar panels, a battery, a charger, a car, other devices: one question each.<br><img src="docs/images/setup-question.png" alt="A question: do you have a home battery?"></td>
<td valign="top"><b>4. The device itself.</b> After <i>Yes, add</i> you choose its entities. Known brands are filled in for you.<br><img src="docs/images/setup-battery.png" alt="The form of the home battery"></td>
</tr>
<tr>
<td valign="top"><b>5. Who gets the sun first?</b> Drag the devices into your order.<br><img src="docs/images/setup-order.png" alt="Dragging the devices into the solar surplus order"></td>
<td valign="top"><b>6. Smart functions.</b> Turn on what you like; each works on its own.<br><img src="docs/images/setup-smart.png" alt="Switches for the smart functions"></td>
</tr>
<tr>
<td valign="top"><b>7. Check.</b> At the end you see what HomeEMS measures now, so a wrong sensor stands out.<br><img src="docs/images/setup-done.png" alt="The end: the live values and all steps"></td>
<td valign="top" align="center"><b>On your phone too.</b><br><img src="docs/images/setup-phone.png" alt="The step-by-step setup on a phone" width="260"></td>
</tr>
</table>

### Change it later

Everything you set stays available on the **Settings** page, with a search box and with explanations. Fields appear only when they apply: *How much room* (normal, more or much more), for example, shows only while *Keep room for unexpected sun* is on.

<img src="docs/images/settings.png" alt="The Settings page: search, smart functions and everything by subject">

<img src="docs/images/settings-battery.png" alt="Charge limits of the home battery, with the choice how much room is kept for unexpected sun">

Settings that are clearer to see than to read are drawn, and you drag the points to change them. The values are below the drawing, so you can type them too:

* **Battery**: the charge limits, Battery Care Mode, the reserve for grid peaks and the buffer for trading, as a battery
* **EV charger**: the lowest and highest current (with the power that gives), the charge target and the hard limit, and the curve of *Hybrid*
* **Heating, cooling and hot water**: the temperature limits, and what happens in cheap and expensive hours on an example day
* **Solar panels**: a compass for the direction and a roof for the slope
* **Day/night tariff**: the day with its low hours and both prices
* **Forecast**: how heavily each past day counts

<img src="docs/images/settings-drawn.png" alt="Drawn settings: the charge limits as a battery, and extra or less heating in cheap and expensive hours">

The same forms are also in Home Assistant itself, with plain fields, under **Configure** (grid & meters, tariff, forecasts, control tuning) and under **Reconfigure** on each device.

### Which devices

Add devices with **Add home battery**, **Add EV charger** and **Add appliance**. Pick a known device to have the entities filled in, or choose *Other / manual*. An appliance can be:

| Type | Examples | How HomeEMS controls it |
|---|---|---|
| Appliance with a program | dishwasher, washing machine, dryer | plans the cheapest start before a "ready by" time |
| Heating | heat pump, electric heating, thermostat | comfort temperature, extra when cheap or sunny, a bit cooler when expensive |
| Cooling | air conditioning | the same, the other way round |
| Freezer or fridge | a freezer with an adjustable set temperature | some degrees colder on solar surplus, then its own value back |
| Hot water | boiler, heat-pump water heater | heats further when cheap or sunny, optionally a number of hours per day, optionally a regular hot run against legionella |
| Hybrid heat pump | heat pump with a gas boiler | gas or electricity, whichever makes the cheapest heat |
| Switched load | pool pump, dehumidifier, heating element | a number of hours per day, cheapest first, and on solar surplus |

The forms are split into sections. The advanced settings are folded away and have sensible defaults.

<details>
<summary><b>Presets for known integrations</b></summary>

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

The newer presets were mapped from each integration's source code and not tested on the devices, so check the suggested entities and the sign settings before saving. These are not covered, because their integrations have no power setting HomeEMS can write: Growatt (only percentage limits and time slots), Huawei (forced charging only through services), Easee (current only through services) and EcoFlow.

</details>

### Shadow mode (start here)

After setup the switch **Control devices** is **off**. HomeEMS then calculates everything and shows its decisions in the sensors, but writes nothing to any device. Compare its plan with your current setup, and turn the switch on when you are happy with it. When the grid measurement goes stale, the battery goes to 0 W and chargers go to their minimum current.

<details>
<summary><b>Battery that stands still</b></summary>

Some batteries accept a new setpoint but stay at 0 W until their control mode is selected again. To handle this, open **Reconfigure** on the battery, section *Control details*, and set *Kick option when the battery stands still* (Anker SOLIX: `custom_mode`, filled in by the preset). This kicks in when HomeEMS asks for at least 200 W and the battery stays near 0 W for the *stand-still time* (default 90 s) while it is not full or empty. HomeEMS then selects that option for 2 seconds, selects the control mode again, and repeats the setpoint. If that does not help, it waits longer before each next try (5 minutes, doubling up to 30 minutes). Each kick is logged and fires a `homeems_event` of type `battery_stall_kick`. Leave the option empty to switch this off.

</details>

### When Home Assistant is down

HomeEMS guards the main fuse only while Home Assistant runs. On a normal stop or restart the battery is set to 0 W. A charger keeps the current it has, unless you set *Highest current while Home Assistant is down* (charger, *Current control*): then it goes down to that first. After a crash or a power cut nothing can be sent. If your charger or inverter has its own fallback (a failsafe current, a timeout of its external control or load balancing of its own), set that as well: it is the only protection that does not depend on Home Assistant.

While it runs, a device that does not answer never holds up the control of the others. When the battery's own control keeps failing the battery is stopped, and when the control as a whole keeps failing everything goes to its safe state.

### Replacing an existing automation (e.g. Node-RED)

1. Install HomeEMS and leave it in shadow mode next to the existing flow for a few days.
2. Compare *Plan*, *Setpoint*, *Reason* and the charging current with what your flow does.
3. Disable the flow, then turn on **Control devices**. To go back, do it the other way round.

Only one system should write to a device at a time.

## Entities

| Device | Entities |
|---|---|
| HomeEMS | status, plan, import/export price (the import price has the attribute `price_quality`), savings, expected consumption today, next charge window, *control devices*, *plan now*, *self-tuning* (switch, status, *reset what was learned*); disabled by default: grid power, free current |
| Home battery | mode (*automatic*, *zero on the meter*, *charge*, *hold*, *off*), *trading*, trading: minimum profit and reserve, setpoint, reason, cost of stored energy |
| EV charger | mode, target SOC, minimum SOC, departure, energy to charge, car SOC (estimated), charging current setpoint, energy needed / planned, next charge, car connected |
| Appliance | status, ready by, planned start, expected energy, *plan run*, *cancel*, *plan automatically* |
| Heating / cooling / hot water / switched load | status (*extra*, *normal*, *saving*, *on*, *off*), target temperature, running time, comfort temperature, hours per day, *controlled by HomeEMS*; hot water: last hot enough against legionella, *hot run now* |
| Hybrid heat pump | heat source, *controlled by HomeEMS* |

## Voice assistant

Turn on **Voice assistant** under *Settings → Display*. Home Assistant's Assist then knows these sentences, in English and Dutch:

| Ask or say | |
|---|---|
| "When is the car full?" · "How full is the car?" | the car's charge and when it reaches its goal |
| "How full is the battery?" | the home battery and what it does now |
| "What does electricity cost now?" · "When is electricity cheapest?" | the price now and the cheapest moment |
| "When does the dishwasher start?" | any appliance by its name |
| "Charge the car to 80 percent" | sets a fixed goal |
| "Stop charging" · "Resume charging" | pauses the charger and lets it go on |

An AI model behind Assist gets the same as two tools, so it also understands other wordings. Commands follow the rights of the Home Assistant user, and only car charging can be commanded.

## Services

| Service | Purpose |
|---|---|
| `homeems.schedule_appliance` | Plan a run (optionally: ready by, earliest start, duration, energy). Returns the job. |
| `homeems.cancel_appliance` | Cancel the planned run. |
| `homeems.set_ev_target` | Set the target SOC, departure and/or mode of a charger. |
| `homeems.set_ev_soc` | Enter the car's current SOC. |
| `homeems.replan` | Recalculate now. |
| `homeems.save_report` | Write the energy report of a month (`2026-11`) or year as PDF into `homeems/reports` in your configuration folder; without a period: last month. Returns the path, e.g. to mail it from an automation. |

Events are fired as `homeems_event` (for example when an appliance's status changes), so you can build notifications on them.

## Trading and negative export prices

The switch **Trading (sell to the grid)** is off by default. You find it on the battery device and on the *Devices* tab. The settings are under **Reconfigure** on the battery, section *Trading*:

| Setting | What it does |
|---|---|
| Trading | on/off (also a switch on the dashboard) |
| Minimum profit per kWh sold | selling must earn at least this much per kWh on top of what the energy cost (charging, losses, wear); higher = only at real peaks (default 2 ct) |
| Buffer on top of house use | a buffer (state of charge) kept on top of the expected house use until the next charge (default 30 %) |
| Maximum power to the grid | the most power delivered to the grid while selling; 0 = the battery's maximum |

The amount that can be sold is the stored energy, minus the expected house use until the next charge, minus the buffer. For example, take a full 10 kWh battery, 5 kWh of expected house use until the next charge and a 20 % buffer: 3 kWh can be sold. After a sale the house does not use the buffer until the battery is charged again. When the house has used more than forecast in the last 3 hours, HomeEMS adds extra buffer on its own: the extra use times the forecast until the next charge, at most half the battery.

The [battery budget card](#cards) shows this split as a picture, with each part in % and kWh. The current charge level is the tick below the picture. Hatched means not used: the tradable part while trading is off, and the zone above the charge limit.

The minimum profit and the reserve are also number entities on the battery. You can change them on the *Devices* tab while trading is on. A change made there stays until you change the same setting in the form.

* **Off:** the battery discharges only to cover the house.
* **On:** the optimiser may also discharge to the grid when the house needs little and the export price is high enough to pay for charging, conversion losses and battery wear. The plan shows those hours as *sell* (€).

When the export price is **zero or negative**, HomeEMS never sells, even with trading on. The battery then only covers the house and stores solar surplus instead of exporting it. If the export price turns negative while a sale is running, the controller drops back to "zero on the meter" at once.

HomeEMS can limit the solar inverter when delivering costs money, if you set the entity of its power limit (a number, or a switch for on/off only) under *Solar panels*. Without one, surplus solar is still exported when the battery is full and the export price is negative.

The price chart's scale follows the import price instead of starting from zero, so cheap and expensive hours stand out. The import price line runs from green (cheap) to red (expensive), on the same scale as the schedule. An export price far below the import price (e.g. a fixed 0) is not drawn, so it does not flatten the chart; the legend names it instead. In the power and battery charts, measured values are solid lines and expected values dashed.

## Self-tuning

The switch **Self-tuning** is on by default. HomeEMS then learns from normal operation, without test steps:

* **The control loop of the battery.** It fits how the grid meter follows a change of the battery setpoint (gain, dead time, time constant) and derives the PI settings from that (SIMC rules). New settings are adopted gradually, at most every five minutes. When the grid power starts to swing around zero, the settings are lowered at once.
* **The battery efficiency.** It measures energy in and out per percent of charge, over at least 8 % of charge, and uses the result after three runs.
* **The real power of devices.** A heat pump or pump is planned with the power it really draws while it runs. A charger is planned with the power it really delivers per ampere, so a car that charges on one phase of a three-phase charger is recognised.

The values you entered under **Configure** are the starting point and stay as a fallback: switch self-tuning off and HomeEMS uses them again. **Reset what was learned** starts over, e.g. after replacing the battery or the meter. Everything learned is shown on the *Insights* tab and in the attributes of the *Self-tuning* sensor. Learning only happens while **Control devices** is on, because only then are the setpoints HomeEMS's own.

## EV charging report card

The card is loaded automatically. Add it to a dashboard with:

```yaml
type: custom:homeems-ev-report-card
title: EV Charging Reports
```

It finds the charger's energy meter, power and status, and the import price, through HomeEMS. Time zone, language and currency follow Home Assistant. Everything else (tariff model, report details, options) can be set in the card editor or in the card itself. The card is folded by default, like the calendar. It reads the recorder history, so keep those entities in the recorder.

## Diagnostics and privacy

*Download diagnostics* on the integration gives the configuration and the live state without personal data. An allowlist decides what goes out:

- A setting keeps its value only when it is a number, a yes/no, an entity id, a short code or a time of day.
- Keys that hold personal data are always replaced by `REDACTED`: calendar addresses and filters, tags, people, addresses, notification targets and names.
- Histories, notifications, the address cache and the plans are reduced to how many entries they hold.

*Keep a technical log* (HomeEMS settings, off by default) writes one file per day on your own system, meant to find a fault without knowing the installation. It holds:

- the settings, the defaults that apply and what HomeEMS learned;
- of every entity in use: unit, limits, the names and form of its attributes, its integration, and the make, model and firmware of its device;
- what HomeEMS measured, decided and sent, and what each plan was made from;
- the other status entities of the same devices, warnings of their integrations, and actions by people or automations on these devices.

Names, addresses, cards, calendars and people are left out. Entity ids, the time zone and the language are in it, so look through a file before you share it in public. Nothing is sent anywhere: you download the file yourself.

## Development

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
docs/images/   the screenshots in this README
```

```bash
pip install pytest-homeassistant-custom-component
python -m pytest tests                       # Linux / macOS
PYTHONPATH="tests/ha;." python -m pytest -p fcntl_shim tests   # Windows (stubs Unix-only modules)
node --test frontend_src/test/                # front end
```

Texts: edit `strings.json` (English) and `translations/nl.json`, then run `python scripts/gen_strings.py`: it copies the English texts to `translations/en.json` and tells which keys or placeholders are missing in a language.

**Screenshots.** The images in `docs/images/` come from the test harness `frontend_src/test/plan-harness.html`, which uses simulated data. To make them again:

1. Serve the folder that contains this repository, e.g. `python -m http.server 8765 --bind 127.0.0.1` one level above `HomeEMS/`.
2. Run `node frontend_src/test/screenshots.mjs` (Node 22+ and Chrome or Edge).

Add names to remake only some shots, e.g. `node frontend_src/test/screenshots.mjs overview charging`. Set `HARNESS` to use another URL and `CHROME` to use another browser.
