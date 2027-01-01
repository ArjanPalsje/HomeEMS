[‹ Back to the main page](../README.md)

# Setup

Go to *Settings → Devices & services → Add integration → HomeEMS* and enter your grid connection and price. After that, everything is set up on the **Settings** page of the HomeEMS dashboard. No YAML is needed, and every setting is part of the step-by-step setup.

## Step by step

When nothing is set up yet, the step-by-step setup opens by itself. You can also start it from *Settings*, stop at any moment and go on later. Each step says what it is for, and a step that does not apply to you can be skipped.

<table>
<tr>
<td width="50%" valign="top"><b>1. Your grid connection.</b> The phases, the main fuse and the sensor of your smart meter.<br><img src="images/setup-grid.png" alt="Step 1: the grid connection"></td>
<td width="50%" valign="top"><b>2. Your energy contract.</b> Prices from an integration such as Nord Pool or Tibber, from a sensor, a day/night tariff or one fixed price.<br><img src="images/setup-tariff.png" alt="Step 3: prices from an integration"></td>
</tr>
<tr>
<td valign="top"><b>3. What do you have?</b> Solar panels, a battery, a charger, a car, other devices: one question each.<br><img src="images/setup-question.png" alt="A question: do you have a home battery?"></td>
<td valign="top"><b>4. The device itself.</b> After <i>Yes, add</i> you choose its entities. What HomeEMS recognises is filled in for you.<br><img src="images/setup-battery.png" alt="The form of the home battery"></td>
</tr>
<tr>
<td valign="top"><b>5. Who gets the sun first?</b> Drag the devices into your order.<br><img src="images/setup-order.png" alt="Dragging the devices into the solar surplus order"></td>
<td valign="top"><b>6. Smart functions.</b> Turn on what you like; each works on its own.<br><img src="images/setup-smart.png" alt="Switches for the smart functions"></td>
</tr>
<tr>
<td valign="top"><b>7. Check.</b> At the end you see what HomeEMS measures now, so a wrong sensor stands out.<br><img src="images/setup-done.png" alt="The end: the live values and all steps"></td>
<td valign="top" align="center"><b>On your phone too.</b><br><img src="images/setup-phone.png" alt="The step-by-step setup on a phone" width="260"></td>
</tr>
</table>

### Every detail yourself

For who wants to tune everything there is a second route, *Settings → Detailed setup*. It goes through the same forms, and more:

- every device has a step of its own, with all its sections open, followed by its measurements (reaction time; for a battery also efficiency and capacity);
- under each field stand its default, its range and its name in HomeEMS;
- *Control and planning* and *Fine-tuning* hold the control itself: the gains, averaging and waiting times, limits for the inverter, and the memory of the price forecast. Both can go back to the defaults in one press;
- the last step lists everything that differs from the defaults. Press a line to go to it.

What you leave alone works as it always did. The values that guard your connection when it is overloaded are fixed.

## Change it later

Everything you set stays available on the **Settings** page, with a search box and with explanations. Fields appear only when they apply: *How much room* (normal, more or much more), for example, shows only while *Keep room for unexpected sun* is on.

<img src="images/settings.png" alt="The Settings page: search, smart functions and everything by subject">

<img src="images/settings-battery.png" alt="Charge limits of the home battery, with the choice how much room is kept for unexpected sun">

Settings that are clearer to see than to read are drawn, and you drag the points to change them. The values are below the drawing, so you can type them too:

* **Battery**: the charge limits, Battery Care Mode, the reserve for grid peaks and the buffer for trading, as a battery
* **EV charger**: the lowest and highest current (with the power that gives), the charge target and the hard limit, and the curve of *Hybrid*
* **Heating, cooling and hot water**: the temperature limits, and what happens in cheap and expensive hours on an example day
* **Solar panels**: a compass for the direction and a roof for the slope
* **Day/night tariff**: the day with its low hours and both prices
* **Forecast**: how heavily each past day counts

<img src="images/settings-drawn.png" alt="Drawn settings: the charge limits as a battery, and extra or less heating in cheap and expensive hours">

The same forms are also in Home Assistant itself, with plain fields, under **Configure** (grid & meters, tariff, forecasts, control tuning) and under **Reconfigure** on each device.

## Which devices

Add devices with **Add home battery**, **Add EV charger** and **Add appliance**. Choose the device: HomeEMS fills in the entities of the integrations below, and for any other integration it looks at what the entities measure. Without a device you choose the entities yourself.

<img src="images/setup-device.png" alt="Choosing the device: HomeEMS fills in its entities" width="640">

An appliance can be:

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
| Miele (LAN) | `miele_lan` | Remote start button, "ready" and "running" states; heating-first power profile. |
| Marstek Venus | `marstek_modbus` | Separate charge and discharge power plus the force-mode select; keeps *RS485 control mode* switched on. Its controls are disabled by default in that integration: enable them first. |
| Sessy | `sessy` | One power setpoint (positive = discharging) and the `api` strategy. |
| Zendure | `zendure_ha` | `manual_power` (positive = discharging) and the `manual` operation, found on the integration's manager device. |
| SolarEdge | `solaredge_modbus_multi`, `solaredge_modbus` | Needs *storage control* enabled in that integration. Charge/discharge limits with the storage command mode, in `Remote Control`; mind its command timeout. |
| Wallbox, Zaptec, Peblar, OCPP | `wallbox`, `zaptec`, `peblar`, `ocpp` | Charging current, on/off switch, plug status (with the states that mean a car is connected), power and session energy. |
| V2C, Lektrico, NRGkick, OpenEVSE | `v2c`, `lektrico`, `nrgkick`, `openevse` | Charging current, on/off or pause, plug status and power. |
| Cars | `tesla_fleet`, `teslemetry`, `tessie`, `renault`, `volvo` | Charge, range and what else the car reports. |
| Appliances | `miele`, `home_connect`, `smartthings`, `lg_thinq` | Remote start and the states "ready" and "running". Remote start must be allowed on the appliance. |
| Solar | `goodwe`, `enphase_envoy`, `solaredge`, `sma`, `fronius`, `apsystems`, `huawei_solar`, `growatt_server`, `kostal_plenticore`, `solarlog`, `zeversolar`, `imeon_inverter` | The power of the panels. |

The newer presets were mapped from each integration's source code and not tested on the devices, so check the suggested entities and the sign settings before saving. These are not covered, because their integrations have no power setting HomeEMS can write: Growatt (only percentage limits and time slots), Huawei (forced charging only through services), Easee (current only through services) and EcoFlow.

</details>

## Shadow mode (start here)

After setup the switch **Control devices** is **off**. HomeEMS then calculates everything and shows its decisions in the sensors, but writes nothing to any device. Compare its plan with your current setup, and turn the switch on when you are happy with it. When the grid measurement goes stale, the battery goes to 0 W and chargers go to their minimum current. A device that runs on solar surplus goes back to how it was, after its own delay for the surplus.

Turn the switch **off** again and HomeEMS lets go of everything: the battery goes to 0 W, thermostats, a hybrid heat pump and the inverter get back what they had, and what HomeEMS switched on (heating, hot water, a pump) goes off, because nobody would switch it off later. A cooler it held off goes on. A car that was waiting for a cheaper hour or for the sun charges on at the lowest current, so it is not empty in the morning; one that is paused, switched off, or at its target or charge limit stays off. The same goes for a single device when you turn off *Controlled by HomeEMS* or a profile pauses it, and when you remove the device or HomeEMS itself. A device that refuses or is unavailable at that moment is tried again later. Saving a setting restarts HomeEMS: chargers, hybrid heat pumps, and heating and pumps on a switch stay as they are meanwhile; a device taken on solar surplus is given back first.

<details>
<summary><b>Battery that stands still</b></summary>

Some batteries accept a new setpoint but stay at 0 W until their control mode is selected again. To handle this, open **Reconfigure** on the battery, section *Control details*, and set *Kick option when the battery stands still* (Anker SOLIX: `custom_mode`, filled in by the preset). This kicks in when HomeEMS asks for at least 200 W and the battery stays near 0 W for the *stand-still time* (default 90 s) while it is not full or empty. HomeEMS then selects that option for 2 seconds, selects the control mode again, and repeats the setpoint. If that does not help, it waits longer before each next try (5 minutes, doubling up to 30 minutes). Each kick is logged and fires a `homeems_event` of type `battery_stall_kick`. Leave the option empty to switch this off.

</details>

## When Home Assistant is down

HomeEMS guards the main fuse only while Home Assistant runs. On a normal stop or restart the battery is set to 0 W, and heating, hot water and cooling on a switch are left as when you turn **Control devices** off; a pump or another switched load that runs keeps running. After the start the minimum off time still counts. A charger keeps the current it has, unless you set *Highest current while Home Assistant is down* (charger, *Current control*): then it goes down to that first. After a crash or a power cut nothing can be sent. If your charger or inverter has its own fallback (a failsafe current, a timeout of its external control or load balancing of its own), set that as well: it is the only protection that does not depend on Home Assistant.

While it runs, a device that does not answer never holds up the control of the others. When the battery's own control keeps failing the battery is stopped, and when the control as a whole keeps failing everything goes to its safe state.

## Replacing an existing automation (e.g. Node-RED)

1. Install HomeEMS and leave it in shadow mode next to the existing flow for a few days.
2. Compare *Plan*, *Setpoint*, *Reason* and the charging current with what your flow does.
3. Disable the flow, then turn on **Control devices**. To go back, do it the other way round.

Only one system should write to a device at a time.
