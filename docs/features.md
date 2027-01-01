[‹ Back to the main page](../README.md)

# What HomeEMS does

## Overview

| Area | What HomeEMS does |
|---|---|
| **Prices** | There are five ways to give the price. **From an integration**: HomeEMS asks Nord Pool, EnergyZero, easyEnergy, Tibber, OMIE, Green Planet Energy or Amber Electric itself, without a sensor or template. **Current price** is one sensor with the price now; the rest of the horizon is learned from that sensor's history, or kept flat. **Price blocks** are 24 or 96 values for today in a sensor attribute, optionally with a second sensor or attribute for tomorrow; lists of `start`/`value` objects such as Nord Pool and ENTSO-e also work. The others are **one fixed price** and a **day/night tariff** (or your own periods). Taxes, markup and VAT can be added. Export compensation can be fixed, **a number of cents below the import price**, the market price, the import price or read from a sensor. **Net metering** can be switched on with an end date; after that date the export compensation applies. A price predicted beyond the known prices is fine for planning, but HomeEMS never acts on it now, for example by selling or charging at a negative price. The import price sensor shows this in its attribute `price_quality`: `known`, `predicted` or `unknown`. |
| **Forecasts** | House use is learned from the recorder history and **tunes itself**. Every day HomeEMS checks which weighting would have predicted your own recent days best: how many days back, same weekday or workday/weekend, and older days counting less. It also checks whether following the use of the last quarter improves the next hours. Solar forecasts can come from **several sources at once**: integrations that feed the Energy dashboard (Forecast.Solar, Open-Meteo Solar, …) and sensors with forecast attributes (e.g. Solcast). They are combined by mean, median, min, max or first available. |
| **Solar in the plan** | You choose per solar installation. **Self-consumption** counts your own solar power as free, so the plan uses as much of it at home as it can. With **Cheap**, solar is worth what the grid pays for it, so the plan exports when that pays more and charges from the grid when the grid is cheaper. |
| **Home battery** | An optimiser over the whole price horizon (dynamic programming) decides when to charge from the grid, store solar, hold or discharge. Between plan updates a PI controller keeps the grid at zero ("zero on the meter"). An economic gate stops discharging when the current price is below what the stored energy cost. Optionally the battery **trades**: it sells to the grid when that pays (see [below](#trading-and-negative-export-prices)). It never feeds in at a negative export price. |
| **EV charging** | Modes: *off*, *solar*, *normal*, *fast* and *smart*. *Smart* charges in the cheapest slots before the departure time. The goal is a **fixed target** or it **follows a calendar**: the next appointment sets the departure and, from its location, the charge needed for the trip there and back. The charging current always stays within the free capacity of the grid connection. |
| **Phases** | On a multi-phase connection without phase meters, HomeEMS by default assumes the house use it cannot place may all be on one phase (*Safe*, `worst_case`). A charger or battery then never takes room on a phase that may be full. *Evenly spread* is only right when your loads are known to be balanced. |
| **Appliances** | HomeEMS plans the cheapest start so the run is finished by a chosen time, and starts the appliance remotely. It learns the power profile from earlier runs that were measured in full. You can add as many appliances as you like. With *Plan automatically when ready*, HomeEMS plans a run as soon as the entity *Ready for remote start* says so. If the usual finish time can no longer be met, the run is planned for the next day; a time you ask for yourself is kept. |
| **Heating, cooling, hot water** | Thermostats (climate / water heater) get a higher setpoint when power is cheap or the sun shines, and a lower one when it is expensive, always within your limits. Devices on a plain switch use hysteresis, minimum on/off times and hard temperature limits. |
| **Degrees on solar surplus** | For a thermostat, or a `number` / `input_number` with the set temperature (a freezer, for example). HomeEMS remembers the value it finds, adds the degrees you choose while there is solar surplus (or takes them off, for cooling), and writes exactly the old value back when the surplus is gone. It stays within your lower and upper limit. A thermostat that is off stays off, and a value you change by hand is yours. |
| **Against legionella** | A boiler gets a hot run every so many days, planned at the cheapest or sunniest moment of the two days before it is due. If the water already got hot enough on solar surplus, the run is skipped. Needs a sensor for the water temperature. It helps, but it is no guarantee: follow the advice of the maker and your installer. |
| **Hybrid heat pump** | HomeEMS compares the cost of heat from gas (price, boiler efficiency) and from electricity (price, solar surplus, and the heat pump's efficiency at the outdoor temperature) for every hour, and sets the source: an option of a select, or a switch. It keeps a minimum time between changes and does not switch for a small difference. |
| **Switched loads** | Pumps, dehumidifiers and the like run a set number of hours per day, in the cheapest hours before a "ready by" time, and on solar surplus. The solar surplus in the plan is a forecast: the device only starts when the surplus is really there. |
| **Overloaded connection** | The chargers and the battery make room first. If a phase then still stays above the main fuse, HomeEMS switches off the devices it switched on itself (see [below](#when-the-connection-is-overloaded)). |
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

<details>
<summary><b>When the prices are missing</b></summary>

The prices HomeEMS has read stay in use while their sensor or integration is away, until they are past (not over a restart), and a plan made with them is followed on, the home battery's part of it for at most six hours. Without a usable plan a car in *smart* mode starts at full power at the last moment that still gets it to its goal before the departure (with about a quarter of an hour to spare), and charges on at once when the departure has passed. With a price limit set it does not charge from the grid while the price is unknown. After half an hour without prices to plan with there is a notice.

</details>

## When the connection is overloaded

HomeEMS starts a device only when its power fits on the connection. The house can still ask for more afterwards, for example when the hob and the oven go on. Then room is made in this order:

1. **The chargers** go down and pause if needed. **The battery** helps when its connection guard is on. Both react at once.
2. **Heating, hot water and switched devices** follow when a phase stays above the main fuse for 10 seconds. The chargers and the battery get their reaction time first, so with those it takes longer. So it does with a meter that is slow: one reading is not enough. The device that uses the most goes first, and the next one only if the meter shows after 15 seconds or more that it is still too much.

What happens to a device:

- A device on a switch goes off, **also within its minimum on time**. A thermostat gets the setpoint it had before HomeEMS raised it. A device that only runs on solar surplus gets back what it had.
- It comes back when there has been room for it for **5 minutes on end**, and not before its minimum off time (a thermostat: the time between two changes of its setpoint) has passed. So it does not follow a hob that goes on and off.
- A hot run against legionella is interrupted and does not count as done. It is planned again when it is due; one you started yourself before that you start again yourself.
- A device **you switched on yourself** stays on, and a dishwasher or washing machine finishes its run.

On a three-phase connection HomeEMS does not know which phase a device is on. If switching it off does not help the overloaded phase, the next device follows, and the first one may come back as soon as there is room. If that happens twice, the device stays on for the next hour when that phase is overloaded. Without phase meters, HomeEMS cannot see a single overloaded phase: devices are then switched off only when the total is more than the three phases can carry together.

## Charging on the sun

**How the car follows the solar surplus** is a setting of the charger (*Settings → the charger → Car*):

| | Starts | With too little sun |
|---|---|---|
| **Standard** | after the start delay | goes on at the lowest current, and stops after the stop delay |
| **Pure sun** | after a minute of enough sun without a break | stops at once (it takes a few seconds to tell a cloud from a kettle) |
| **Hybrid** | after a minute of enough sun without a break | goes on at the lowest current with some grid power: the more it is short, the sooner it stops |

For *Hybrid* you set the curve yourself: a graph with four points you can drag, on the *Settings* page, with the values of each point below it. Standard: 50 W short for 600 s, 100 W for 200 s, 300 W for 60 s, 800 W or more for 20 s. When the shortfall changes along the way, the time left changes with it. For *Pure sun* and *Hybrid* a shortfall of up to 50 W does not count, and that limit and the minute can be changed too. This is about charging on surplus: grid charging that *smart* mode planned goes on as planned.

An orange dot on the axis shows how much it is short now, and the line that rises from it how long already. Where that meets the curve the charging stops. The *Today* tab counts down to it.

A charger before the home battery in the order of the solar surplus keeps the sun while the car charges, also when it charges for another reason (planned, normal, fast): the battery does not charge meanwhile, and only takes what the car leaves. With too little sun for the lowest current the battery gets it, after the time of the way chosen here (for *Hybrid* the curve).

Several cars on the sun share it while there is enough for the lowest current of each. With less, the first in the order of the solar surplus takes what it can use and the next one gets what is left. When you have not set an order yourself it goes the same way, in the order that is shown, but a car that is already charging is not stopped for one that is not.

## Trading and negative export prices

The switch **Trading (sell to the grid)** is off by default. You find it on the battery device and on the *Devices* tab. The settings are under **Reconfigure** on the battery, section *Trading*:

| Setting | What it does |
|---|---|
| Trading | on/off (also a switch on the dashboard) |
| Minimum profit per kWh sold | selling must earn at least this much per kWh on top of what the energy cost (charging, losses, wear); higher = only at real peaks (default 2 ct) |
| Buffer on top of house use | a buffer (state of charge) kept on top of the expected house use until the next charge (default 30 %) |
| Maximum power to the grid | the most power delivered to the grid while selling; 0 = the battery's maximum |

The amount that can be sold is the stored energy, minus the expected house use until the next charge, minus the buffer. For example, take a full 10 kWh battery, 5 kWh of expected house use until the next charge and a 20 % buffer: 3 kWh can be sold. After a sale the house does not use the buffer until the battery is charged again. When the house has used more than forecast in the last 3 hours, HomeEMS adds extra buffer on its own: the extra use times the forecast until the next charge, at most half the battery.

The [battery budget card](cards.md) shows this split as a picture, with each part in % and kWh. The current charge level is the tick below the picture. Hatched means not used: the tradable part while trading is off, and the zone above the charge limit.

The minimum profit and the reserve are also number entities on the battery. You can change them on the *Devices* tab while trading is on. A change made there stays until you change the same setting in the form.

* **Off:** the battery discharges only to cover the house.
* **On:** the optimiser may also discharge to the grid when the house needs little and the export price is high enough to pay for charging, conversion losses and battery wear. The plan shows those hours as *sell* (€).

When the export price is **zero or negative**, HomeEMS never sells, even with trading on. The battery then only covers the house and stores solar surplus instead of exporting it. If the export price turns negative while a sale is running, the controller drops back to "zero on the meter" at once.

HomeEMS can limit the solar inverter when delivering costs money, if you set the entity of its power limit (a number, or a switch for on/off only) under *Solar panels*. Without one, surplus solar is still exported when the battery is full and the export price is negative.

What can use the sun goes before limiting it. When a car or a device on solar surplus waits for sun while the panels are held back, HomeEMS lets them produce for a few minutes, so that it can start; if it does not (too little sun for it, or a car that is full), the limit comes back and there is another try half an hour later. While a car on solar surplus charges below its maximum, about one step of its current (some 300 W on one phase) is still exported: from that the car sees that it can go up. This is for a power limit as a number, and not when taking power from the grid is paid for as well: then the panels go off.

The price chart's scale follows the import price instead of starting from zero, so cheap and expensive hours stand out. The import price line runs from green (cheap) to red (expensive), on the same scale as the schedule. An export price far below the import price (e.g. a fixed 0) is not drawn, so it does not flatten the chart; the legend names it instead. In the power and battery charts, measured values are solid lines and expected values dashed.

## Self-tuning

The switch **Self-tuning** is on by default. HomeEMS then learns from normal operation, without test steps:

* **The control loop of the battery.** It fits how the grid meter follows a change of the battery setpoint (gain, dead time, time constant) and derives the PI settings from that (SIMC rules). New settings are adopted gradually, at most every five minutes. When the grid power starts to swing around zero, the settings are lowered at once.
* **The battery efficiency.** It measures energy in and out per percent of charge, over at least 8 % of charge, and uses the result after three runs.
* **The real power of devices.** A heat pump or pump is planned with the power it really draws while it runs. A charger is planned with the power it really delivers per ampere, so a car that charges on one phase of a three-phase charger is recognised.

The values you entered under **Configure** are the starting point and stay as a fallback: switch self-tuning off and HomeEMS uses them again. **Reset what was learned** starts over, e.g. after replacing the battery or the meter. Everything learned is shown on the *Insights* tab and in the attributes of the *Self-tuning* sensor. Learning only happens while **Control devices** is on, because only then are the setpoints HomeEMS's own.
