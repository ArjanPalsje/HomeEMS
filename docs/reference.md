[‹ Back to the main page](../README.md)

# Entities, services and privacy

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

Name a car or a charger when there is more than one ("Charge the Kona now"). A command for a car that is not the one plugged in changes nothing: the answer tells which car is there. The same goes for a car with settings of its own that is not plugged in yet, unless it was the last one there. Without a name, *stop charging* is for the charger that charges and *resume charging* for the one that is paused.

An AI model behind Assist gets the same as two tools, so it also understands other wordings. Commands follow the rights of the Home Assistant user, and only car charging can be commanded.

## Services

| Service | Purpose |
|---|---|
| `homeems.schedule_appliance` | Plan a run (optionally: ready by, earliest start, duration, energy). Returns the job. |
| `homeems.cancel_appliance` | Cancel the planned run. |
| `homeems.set_ev_target` | Set the target SOC, departure and/or mode of a charger. |
| `homeems.set_ev_soc` | Enter the car's current SOC, also just before plugging it in. It holds until the car reports another value or has been unplugged for a minute. |
| `homeems.replan` | Recalculate now. |
| `homeems.save_report` | Write the energy report of a month (`2026-11`) or year as PDF into `homeems/reports` in your configuration folder; without a period: last month. Returns the path, e.g. to mail it from an automation. |

Events are fired as `homeems_event` (for example when an appliance's status changes), so you can build notifications on them.

## Diagnostics and privacy

*Download diagnostics* on the integration gives the configuration and the live state without personal data. An allowlist decides what goes out:

- A setting keeps its value only when it is a number, a yes/no, an entity id (not of a person, tracker, calendar, notifier or zone), a short code or a time of day.
- Keys that hold personal data are always replaced by `REDACTED`: calendar addresses and filters, tags, people, addresses, notification targets and names.
- Of a solar forecast source that failed: its integration and only the technical part of the reason, such as `HTTP 500`.
- Histories, notifications, the address cache and the plans are reduced to how many entries they hold.

*Keep a technical log* (HomeEMS settings, off by default) writes one file per day on your own system, meant to find a fault without knowing the installation. It holds:

- the settings, the defaults that apply and what HomeEMS learned;
- of every entity in use: unit, limits, the names and form of its attributes, its integration, and the make, model and firmware of its device;
- what HomeEMS measured, decided and sent, and what each plan was made from;
- what happened at a charger, in order (plugged in, card there or gone, charging or not), with the seconds in between, the last command and what the charger says itself: search for `card gone` to find out when a charger lost its card (followed by `unplugged` within seconds, the car just left);
- the other status entities of the same devices, warnings of their integrations, and actions by people or automations on these devices.

Names, addresses, cards, calendars and people are left out. Entity ids, the time zone and the language are in it, so look through a file before you share it in public. Nothing is sent anywhere: you download the file yourself.
