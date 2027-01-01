[‹ Back to the main page](../README.md)

# The HomeEMS page

The integration adds a **HomeEMS** page to the sidebar; there is no YAML and no resource to add. The first three tabs follow the time: **Today**, **Upcoming** and **History**. After those come the devices. The tabs follow your setup; for example, *EV charger* only shows when you have a charger. The bell opens the notifications, and the gear opens the settings. The header shows whether HomeEMS is in **shadow mode** or controls the devices, and has a button to plan again.

## Today

What HomeEMS does now and why, in plain language. It shows the house as a live picture, the electricity price, the battery budget and what comes next. In dark mode the page follows Home Assistant's theme.

<img src="images/overview-dark.png" alt="The Today tab in dark mode">

## Upcoming

The **energy plan** over the coming hours. The import price runs from green (cheap) to red (expensive). Power is shown per flow (house, car and appliances, solar, battery, grid), with the battery's charge below. The left part is **measured**, as solid lines; the right part is **planned**, as dashed lines. Below the plan is the **schedule**: one row per device over a price strip. A table view, time zoom (3 h – 72 h) and peak/mean modes are at the top.

<img src="images/planning.png" alt="The Upcoming tab: energy plan and schedule">

## History

**Day in review** for any day. It shows solar, house use (with the car apart), what went into the car, import and export with their cost, battery charge with the part from the sun, net cost and savings. The day is drawn per hour (energy) or per minute (power), and every device gets its share. An hour that is still to come, or in which nothing was measured, shows no value instead of zero.

<img src="images/history.png" alt="The History tab: day in review">

## Devices

Every device with its controls. For the battery that is the mode and trading; for a charger the mode, target and departure; for heating the comfort temperature; for a switched load its hours per day; for an appliance *plan* and *cancel*.

<img src="images/devices.png" alt="The Devices tab">

## EV charger

The charger as a large live display: state, charge and target, charging speed, ready time, cost of this session, and the plan for the next 24 hours with the car's charge and charging power over the price.

The **charging calendar** sits below it and is folded by default. The folded line shows the next appointment. Open it to see the week or the month:

- **Drag** an appointment to move it.
- **Double-click** an appointment to put a copy **2 hours later**, which you can then drag.
- **Alt-drag** copies instead of moves.
- **Right-click** or **press and hold** to copy it to the clipboard, then paste it on another day.

An appointment with a **location** makes HomeEMS charge for the distance there and back.

<img src="images/charging.png" alt="The EV charger tab with the charging calendar">

<table>
<tr>
<td width="68%"><img src="images/calendar.png" alt="The charging calendar, week view"></td>
<td width="32%"><img src="images/calendar-event.png" alt="Editing an appointment with a location"></td>
</tr>
<tr>
<td align="center"><sub>Week view: recurring and all-day appointments, the "now" line</sub></td>
<td align="center"><sub>Edit, copy or delete an appointment</sub></td>
</tr>
</table>

## Insights

**Looking back:** the plan against what really happened, and use per device. **Self-learning and sensors:** what self-tuning has learned (control loop, round-trip efficiency, forecast accuracy, planning reserve, real device power) and a check of every sensor. Below that comes one section per device with its technical details.

<img src="images/insight.png" alt="The Insights tab">

## Notifications

The bell in the header turns orange and shows how many notifications are waiting. They include:

- a negative price now or soon;
- a car to plug in before a trip;
- the charge planned for a calendar trip;
- a calendar that cannot be read;
- the monthly savings;
- Home Assistant repair notices from HomeEMS.

<img src="images/notifications.png" alt="The notifications page">

## Settings

The gear opens the settings: grid connection, meters, tariff, forecast, control and display, plus every device. You can also add devices there. Two pages set **who goes first**:

- **Solar surplus order:** drag the devices that use solar surplus (cars, the home battery, switched devices) into order. The top one takes what it can use, and the rest goes to the next.
- **Full connection order:** set apart which device gets room first when the grid connection is full.

<img src="images/settings-order.png" alt="Settings: the solar surplus order">

## The picture of your house

The live picture on the *Today* tab and on the flow card comes in thirteen kinds, among them these. You choose one under *Settings → Display*; a card can have its own.

<table>
<tr>
<td width="33%" align="center"><img src="images/flow-day.png" alt="Flow card on a sunny day"><br><sub>Detached (<code>detached</code>), sunny</sub></td>
<td width="33%" align="center"><img src="images/flow-night.png" alt="Flow card at night"><br><sub>Semi-detached (<code>semi_detached</code>, <code>semi_detached_front</code>), night</sub></td>
<td width="33%" align="center"><img src="images/flow-rain.png" alt="Flow card in the rain"><br><sub>Terraced (<code>terraced</code>), rain</sub></td>
</tr>
</table>

<table>
<tr>
<td width="33%" align="center"><img src="images/house-modern.png" alt="Modern villa"><br><sub>Modern villa (<code>modern</code>)</sub></td>
<td width="33%" align="center"><img src="images/house-barn.png" alt="Barn house"><br><sub>Barn house (<code>barn</code>)</sub></td>
<td width="33%" align="center"><img src="images/house-brick.png" alt="Brick house, with more detail"><br><sub>Brick house, with more detail (<code>brick</code>)</sub></td>
</tr>
<tr>
<td width="33%" align="center"><img src="images/house-small.png" alt="Small cottage"><br><sub>Small cottage (<code>small</code>)</sub></td>
<td width="33%" align="center"><img src="images/house-semi_brick.png" alt="Semi-detached, brick"><br><sub>Semi-detached, brick (<code>semi_brick</code>)</sub></td>
<td width="33%" align="center"><img src="images/house-semi_modern.png" alt="Semi-detached, modern"><br><sub>Semi-detached, modern (<code>semi_modern</code>)</sub></td>
</tr>
<tr>
<td width="33%" align="center"><img src="images/house-terraced_brick.png" alt="Terraced, brick"><br><sub>Terraced, brick (<code>terraced_brick</code>)</sub></td>
<td width="33%" align="center"><img src="images/house-terraced_modern.png" alt="Terraced, modern"><br><sub>Terraced, modern (<code>terraced_modern</code>)</sub></td>
<td width="33%" align="center"><img src="images/house-apartment.png" alt="Apartment"><br><sub>Apartment (<code>apartment</code>)</sub></td>
</tr>
</table>

The line to the house, the car or the battery turns yellow while the sun gives 80% or more of its power, and the line to the grid when you export solar power. A line turns blue while more than half of its power comes from the home battery, and the battery's own line while it discharges. Under **Settings → Display** you choose both colours, or switch either of them off. For one card there is *Lines always green*.
