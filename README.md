<img src="custom_components/homeems/brand/icon.png" alt="HomeEMS" width="96" align="right">

# HomeEMS

**Home energy management for Home Assistant.** HomeEMS runs your home battery, EV charger, heating and appliances on the cheapest power and your own sun, and never asks more of your grid connection than it can take.

**✅ Every setting has step-by-step help** · **✅ No YAML** · **✅ Any brand** · **✅ English and Dutch**

![The Today tab: the house as a live picture, what HomeEMS does now and the battery budget](docs/images/overview.png)

## Set up step by step

You don't have to know where anything is. HomeEMS asks one question at a time, says what it is for, and skips what you don't have. Stop whenever you like and go on later.

<table>
<tr>
<td width="33%" valign="top"><b>1. Your connection</b><br><sub>The fuse and your smart meter.</sub><br><img src="docs/images/setup-grid.png" alt="Step: the grid connection"></td>
<td width="33%" valign="top"><b>2. Your energy contract</b><br><sub>Pick your price integration: no sensor or template needed.</sub><br><img src="docs/images/setup-tariff.png" alt="Step: prices from an integration"></td>
<td width="33%" valign="top"><b>3. Your devices</b><br><sub>Choose the device; HomeEMS fills in what it recognises.</sub><br><img src="docs/images/setup-battery.png" alt="Step: the home battery, filled in"></td>
</tr>
<tr>
<td valign="top"><b>4. Who gets the sun first?</b><br><sub>Drag your devices into order.</sub><br><img src="docs/images/setup-order.png" alt="Step: dragging devices into order"></td>
<td valign="top"><b>5. Smart functions</b><br><sub>Switch on what you like.</sub><br><img src="docs/images/setup-smart.png" alt="Step: switches for the smart functions"></td>
<td valign="top"><b>6. Check</b><br><sub>Live values, so a wrong sensor stands out.</sub><br><img src="docs/images/setup-done.png" alt="Step: the live values at the end"></td>
</tr>
</table>

Many settings are **drawings you drag** instead of numbers to guess:

<p align="center"><img src="docs/images/settings-drawn.png" alt="Drawn settings: charge limits as a battery, and heating in cheap and expensive hours" width="760"></p>

HomeEMS starts in **shadow mode**: it shows what it would do and touches nothing, until you turn on **Control devices**.

[More about the setup ›](docs/setup.md)

## What it does

| | |
|---|---|
| 🔋 **Battery** | Charges when power is cheap or the sun shines, covers the house when it is expensive. Can sell to the grid. |
| 🚗 **EV charging** | Full by departure, in the cheapest hours. Can follow your calendar, with the distance to each appointment. |
| ☀️ **Solar surplus** | Goes to your devices in the order you choose. |
| 🔥 **Heating and hot water** | A bit warmer when power is cheap, a bit cooler when it is not. Gas or electricity for a hybrid heat pump. |
| 🧺 **Appliances** | Start at the cheapest moment, ready when you want. |
| 🛡️ **Main fuse** | Everything together stays within your connection, per phase. |
| 🧠 **Self-tuning** | Learns your use, your devices and the solar forecast. |
| 🗣️ **Voice** | "When is the car full?" |

[All functions ›](docs/features.md)

## The HomeEMS page

A page in the sidebar, ready to use.

<table>
<tr>
<td width="50%" valign="top"><b>Upcoming</b>: prices and the plan<br><img src="docs/images/planning.png" alt="The Upcoming tab"></td>
<td width="50%" valign="top"><b>History</b>: any day looked back on<br><img src="docs/images/history.png" alt="The History tab"></td>
</tr>
<tr>
<td valign="top"><b>Devices</b>: everything with its controls<br><img src="docs/images/devices.png" alt="The Devices tab"></td>
<td valign="top"><b>EV charger</b>: with its calendar<br><img src="docs/images/calendar.png" alt="The charging calendar"></td>
</tr>
</table>

The picture can look like your own house, in thirteen kinds, with the weather and the time of day:

<table>
<tr>
<td width="25%"><img src="docs/images/house-modern.png" alt="Modern villa"></td>
<td width="25%"><img src="docs/images/house-barn.png" alt="Barn house at night"></td>
<td width="25%"><img src="docs/images/house-semi_brick.png" alt="Semi-detached, brick"></td>
<td width="25%"><img src="docs/images/house-terraced_brick.png" alt="Terraced, brick"></td>
</tr>
</table>

There are also more than 20 cards for your own dashboards.

[All screens ›](docs/screens.md) · [All cards ›](docs/cards.md)

## Works with

Anything Home Assistant can read and control. These are recognised and filled in for you:

| | |
|---|---|
| **Prices** | Nord Pool, EnergyZero, easyEnergy, Tibber, OMIE, Green Planet Energy, Amber Electric, or any price sensor |
| **Batteries** | Anker SOLIX, Marstek, Sessy, Zendure, SolarEdge |
| **Chargers** | go-e, Wallbox, Zaptec, Peblar, V2C, Lektrico, NRGkick, OpenEVSE, OCPP |
| **Cars** | Tesla, Renault, Volvo |
| **Appliances** | Miele, Home Connect, SmartThings, LG ThinQ |
| **Solar** | GoodWe, Enphase, SolarEdge, SMA, Fronius, APsystems, Huawei, Growatt, Kostal, Solar-Log, Zeversolar, Imeon |

Another brand? Choose its device and HomeEMS suggests the entities by what they measure. Most of these were made from the source of each integration and not tried on the device itself, so check what was filled in.

## Install

1. In HACS, open ⋮ → *Custom repositories* and add `https://github.com/ArjanPalsje/HomeEMS` as an **Integration**.
2. Install **HomeEMS** and restart Home Assistant.
3. *Settings → Devices & services → Add integration → HomeEMS*. The step-by-step setup then opens on the HomeEMS page.

Needs Home Assistant 2026.10 or newer.

## Read more

[Setup](docs/setup.md) · [Functions](docs/features.md) · [Screens](docs/screens.md) · [Cards](docs/cards.md) · [Entities, services and privacy](docs/reference.md) · [Development](docs/development.md)

<sub>All pictures come from the test environment in this repository, with made-up data. MIT license.</sub>
