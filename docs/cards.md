[‹ Back to the main page](../README.md)

# Cards

All cards are loaded automatically and have their own settings form in the dashboard editor. Every card takes an optional `title` and, with more than one HomeEMS entry, `entry_id`. Cards for one device take `device` (its name or id); without it they show the first device of that kind. Hover a chart for the details of a time slot. The cards follow Home Assistant's language (English/Dutch), currency, time zone, 12 or 24-hour clock and dark mode.

<table>
<tr>
<td width="33%" valign="top"><img src="images/status-card.png" alt="Status card"><br><code>custom:homeems-status-card</code><br><sub>What HomeEMS does now, in plain language, with prices and what comes next.</sub></td>
<td width="33%" valign="top"><img src="images/charger-card.png" alt="Charger card"><br><code>custom:homeems-charger-card</code><br><sub>One EV charger: the car's charge and target, why it charges or waits, the energy still needed, planned energy and cost, the coming hours, mode, target, minimum and departure.</sub></td>
<td width="33%" valign="top"><img src="images/compact-card.png" alt="Compact charger card"><br><code>custom:homeems-charger-compact-card</code><br><sub>The same charger, compact for a wall panel: state, charge against the target, ready time and cost. Large buttons for mode, <b>follow calendar / fixed target</b>, target, departure and pause.</sub></td>
</tr>
<tr>
<td valign="top"><img src="images/battery-card.png" alt="Battery card"><br><code>custom:homeems-battery-card</code><br><sub>The home battery: charge, power, why, what it does next, savings, the cost of the stored energy, the coming hours, mode and trading.</sub></td>
<td valign="top"><img src="images/battery-budget.png" alt="Battery budget card"><br><code>custom:homeems-battery-budget-card</code><br><sub>The battery as a picture, split into discharge limit, house until the next charge, buffer, tradable part and charge limit. Below it, what is planned: selling, supplying the house, charging (% solar).</sub></td>
<td valign="top"><img src="images/flow-day.png" alt="Flow card"><br><code>custom:homeems-flow-card</code><br><sub>Right now as a picture: house, solar panels, battery, charger and car. The cables light up where power flows; the weather is in the sky.</sub></td>
</tr>
<tr>
<td valign="top"><img src="images/price-card.png" alt="Price card"><br><code>custom:homeems-price-card</code><br><sub>The price now, the coming hours from green to red, the cheapest and most expensive hour, the average, and the cheapest block of <code>window</code> hours.</sub></td>
<td valign="top"><img src="images/price-heatmap.png" alt="Price heatmap card"><br><code>custom:homeems-price-heatmap-card</code><br><sub>The price per hour for today and tomorrow as a heatmap.</sub></td>
<td valign="top"><img src="images/usage-card.png" alt="Usage card"><br><code>custom:homeems-usage-card</code><br><sub>Use per device today or yesterday, with the rest of the house.</sub></td>
</tr>
<tr>
<td valign="top"><img src="images/plan-card.png" alt="Plan card"><br><code>custom:homeems-plan-card</code><br><sub>Price, power and battery charge over the horizon.</sub></td>
<td valign="top"><img src="images/schedule-card.png" alt="Schedule card"><br><code>custom:homeems-schedule-card</code><br><sub>One row per device over a price strip.</sub></td>
<td valign="top"><img src="images/appliance-card.png" alt="Appliance card"><br><code>custom:homeems-appliance-card</code><br><sub>One appliance: planned start, ready-by time (editable), duration, energy, cost now against planned, plan / cancel, plan automatically.</sub></td>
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
                                         #   powers the house now (sun, battery, a car that gives power, grid) and the battery's next step
                                         #   (for example "Discharging at 17:45")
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
                                         #   measured solid and expected dashed, with a "now" line and the value under the pointer;
                                         #   tomorrow goes on with the predicted prices, there without the battery (not planned yet)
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

## EV charging report card

The card is loaded automatically. Add it to a dashboard with:

```yaml
type: custom:homeems-ev-report-card
title: EV Charging Reports
```

It finds the charger's energy meter, power and status, and the import price, through HomeEMS. Time zone, language and currency follow Home Assistant. Everything else (tariff model, report details, options) can be set in the card editor or in the card itself. The card remembers what you choose on it, until you change that same setting in the editor. It always opens on the current month. The card is folded by default, like the calendar. It reads the recorder history, so keep those entities in the recorder.

The dates and numbers in the PDF and Excel files follow the report language. An archive (JSON) holds all the data of a report: open it later to make the same report again, or a report of a shorter period inside it.
