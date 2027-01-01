"""WebSocket API for the bundled cards: the whole plan in one message.

``{"type": "homeems/plan", "entry_id": "..."}`` (entry_id optional: the first
HomeEMS entry). Times are epoch milliseconds, powers W, prices per kWh.
"""

from __future__ import annotations

import re
import time
import zlib
from typing import Any

import voluptuous as vol

from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.json import json_bytes
from homeassistant.util import dt as dt_util

from .core.backtest import CONTRACTS
from .core.battery_plan import BatteryPlan
from .core.ev import SUN_MODES
from .core.planner import PlanResult
from .core.report import PERIOD_RE
from .core.response_test import ResponseRefused
from .core.timeline import Slot
from .core.wording import is_dutch
from .ev_notify import EVENTS as EV_EVENTS
from .const import (
    CONF_ANOMALY_NOTICE, CONF_CO2_MODE, CONF_DECISION_LOG, CONF_TECH_LOG, CONF_EV_HARD_LIMIT, CONF_KIND, CONF_LEARN_THERMAL, CONF_LOOKBACK,
    CONF_EXPORT_MODE, CONF_NOTIFY_BUTTONS, CONF_PEAK_GUARD, CONF_RESERVE_MODE, CONF_WEATHER_LEARN, CONF_WEEK_REPORT,
)
from .const import KIND_COOLING, CONF_EV_SUN_CURVE, CONF_SOLAR_PATHS, CONF_BATTERY_PATHS, CONF_SOLAR_COLOR, CONF_BATTERY_COLOR, TRIP_KEYS, CONF_EV_PLUG_REMINDER_TIME, CONF_EV_CALENDAR_LEAD_MIN, CONF_EV_TRIP_RESERVE_KM, CONF_EV_CONSUMPTION, DEPARTURE_MAX_DAYS, CONF_CONTROL_INTERVAL_S, CONF_COVERS, CONF_EV_EFFICIENCY, CONF_MAX_A, CONF_RESPONSE_S, DEFAULTS, CONF_SOLAR_POWER, CONF_HOUSE_STYLE, CONF_WEATHER_ENTITY, DOMAIN, kind_defaults
from .parts.common import ApplianceRuntime, ChargerRuntime, FlexRuntime, MonitorRuntime
from .runtime import HomeEMSRuntime


def _entries(hass: HomeAssistant, msg: dict[str, Any]) -> list[Any]:
    """The loaded entries a message is about: the one it names, else all."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    return [e for e in entries if e.entry_id == msg["entry_id"]] if msg.get("entry_id") else entries


def _entry_rt(hass: HomeAssistant, msg: dict[str, Any]) -> HomeEMSRuntime | None:
    entries = _entries(hass, msg)
    return entries[0].runtime_data if entries else None


def _rt_or_error(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> HomeEMSRuntime | None:
    """The entry a message is about (the first one by default); without one the error is sent already."""
    rt = _entry_rt(hass, msg)
    if rt is None:
        connection.send_error(msg["id"], "not_found", "No loaded HomeEMS entry")
    return rt


def _tag_info(rt, ch) -> dict:
    """The charger's tag now and the car that has it."""
    ent, tag = rt.charger_tag(ch)
    if ent is None:
        return {"tag_entity": None, "tag": None, "tag_car": None}
    car = next((v for v in rt.vehicles.values() if (v.charger_id in (None, ch.subentry_id)) and tag and v.has_tag(tag)), None)
    return {"tag_entity": ent, "tag": tag, "tag_car": car.name if car else None}

def _ms(ts: float | None) -> int | None:
    return int(ts * 1000) if ts else None


def _budget(b: dict | None) -> dict | None:
    if b is None:
        return None
    out = {k: (_r(v, 2) if isinstance(v, float) else v) for k, v in b.items() if k != "recharge"}
    out["recharge"] = _ms(b["recharge"])
    return out


def _legionella(fl) -> dict | None:
    g = fl.legionella
    if g is None:
        return None
    return {"temp": g.temp, "last": _ms(g.last_t), "due": _ms(g.deadline(time.time())), "active": g.active,
            "planned": _ms(g.planned), "failed": g.failed_t is not None, "held_min": round(g.held_s / 60) if g.active else None,
            "hold_min": round(g.hold_s / 60)}


def _hybrid(hp) -> dict:
    return {"id": hp.subentry_id, "name": hp.name, "enabled": hp.enabled, "source": hp.source(), "wanted": hp.wanted,
            "reason": hp.reason, "gas_price": _r(hp.gas_price(), 3),
            "hours": [{"s": _ms(h.start), "e": _ms(h.end), "src": h.source, "el": _r(h.cost_electric, 4), "gas": _r(h.cost_gas, 4),
                       "cop": _r(h.cop, 2), "c": _r(h.outdoor_c, 1)} for h in hp.hours]}


def _f_conf(conf: dict) -> bool:
    """The battery may help this load run on surplus."""
    return bool(conf.get("battery_bridge_w"))


def _r(value: float | None, digits: int = 0) -> float | None:
    return None if value is None else round(value, digits)


def _house_w(s: Slot) -> float:
    """The house use expected in a slot, without the planning margin."""
    return s.expected_w if s.expected_w is not None else s.loads.get("house", 0.0)


def _loads_w(s: Slot) -> dict[str, float | None]:
    """What each device takes in a slot (not the house itself, nor a car that gives power)."""
    return {k: _r(v) for k, v in s.loads.items() if k != "house" and v > 0.5}


def _ev_costs(plan: PlanResult | None) -> dict[float, dict[str, float | None]]:
    """What the charging planned costs, per quarter and car (sun at what selling it would bring)."""
    costs: dict[float, dict[str, float | None]] = {}
    for sid, ev in plan.ev.items() if plan else []:
        for k, (s, cost) in enumerate(zip(plan.slots + plan.ahead, ev.cost_by_slot)):
            # a car that stops by itself before the target takes less than it is offered: the cost of what it takes
            if (takes := s.loads.get(sid, 0.0)) > 0.5 and (offered := ev.mean_power(k, s)) > 0:
                costs.setdefault(s.start, {})[sid] = _r(cost * min(1.0, takes / offered), 4)
    return costs


def _slots(rt: HomeEMSRuntime, bat_plan: BatteryPlan | None,
           ev_costs: dict[float, dict[str, float | None]]) -> list[dict[str, Any]]:
    """The plan per quarter, as far as the prices are known."""
    disp = {d.start: d for d in (bat_plan.dispatch if bat_plan else [])}
    levels = {sid: {s0: lv for s0, _s1, lv in fl.levels} for sid, fl in rt.loads.items()}
    slots = []
    for s in rt.plan.slots if rt.plan else []:
        d = disp.get(s.start)
        lv = {sid: by_start[s.start] for sid, by_start in levels.items() if s.start in by_start}
        slots.append({
            "s": _ms(s.start), "e": _ms(s.end),
            "ip": _r(s.import_price, 5), "ep": _r(s.export_price, 5),
            "house": _r(_house_w(s)), "house_plan": _r(s.loads.get("house", 0.0)), "solar": _r(s.solar_w), "loads": _loads_w(s),
            **({"cost": ev_costs[s.start]} if s.start in ev_costs else {}),
            **({"giv": given} if (given := _r(-sum(v for k, v in s.loads.items() if v < 0))) else {}),  # from the cars
            "bat": _r(d.battery_w) if d else None, "grid": _r(d.grid_w) if d else None,
            "soc": _r(d.soc, 1) if d else None, "action": d.action if d else None,
            **({"sc": _r(d.solar_charge_w)} if d and d.battery_w > 0 else {}),
            **({"lv": lv} if lv else {}),
        })
    return slots


def _ahead(plan: PlanResult | None, ev_costs: dict[float, dict[str, float | None]]) -> list[dict[str, Any]]:
    """Beyond the known prices: the predicted price (and what the cars plan there)."""
    return [{"s": _ms(s.start), "e": _ms(s.end), "ip": _r(s.predicted, 5), "ep": _r(s.export_price, 5),
             "house": _r(_house_w(s)), "solar": _r(s.solar_w), "loads": _loads_w(s),
             **({"cost": ev_costs[s.start]} if s.start in ev_costs else {}),
             # no battery plan out there: the grid is what the house and the cars take less the sun
             "grid": _r(_house_w(s) + sum(v for k, v in s.loads.items() if k != "house") - (s.solar_w or 0.0))}
            for s in (plan.ahead if plan else [])]


def _battery(rt: HomeEMSRuntime, bat_plan: BatteryPlan | None) -> dict[str, Any] | None:
    """The home battery (or several as one): as it is, and what the plan does with it."""
    b, plan = rt.battery, rt.plan
    if b is None:
        return None
    r = b.adapter.reading()
    return {
        "id": b.subentry_id, "name": b.name, "mode": b.mode, "trading": b.trading, "trade_margin": b.trade_margin, "trade_reserve": b.trade_reserve, "soc": _r(r.soc, 1),
        "capacity_kwh": _r(r.capacity_kwh, 2), "min_soc": r.min_soc, "max_soc": r.max_soc,
        "max_charge_w": _r(r.max_charge_w), "power_w": _r(r.power_w), "setpoint_w": _r(b.setpoint_w),
        "reason": b.decision.reason if b.decision else None,
        # the grid connection: charging held below what it wants, or extra discharge to protect it (what it
        # really gives: charging that stopped is no discharge; and the time until that is given back, at the rate it goes back now)
        "grid_capped": b.grid_capped, "want_w": _r(b.want_w),
        "guard_w": _r(min(b.guard.help_w, max(0.0, -b.setpoint_w))) or None if b.guard is not None and b.guard.active else None,
        "guard_back_s": (round(b.guard.help_w / b.guard.release_w * max(0.5, float(rt.conf.get(CONF_CONTROL_INTERVAL_S) or 1))) if b.guard is not None and b.guard.active
                         and b.guard.release_w > 0 else None),
        "budget": _budget(rt.battery_budget(time.time())),
        # several batteries: each one of them
        "members": ([{k: (_r(v, 1) if isinstance(v, float) else v) for k, v in m.items()} for m in rt.fleet.info()]
                    if rt.fleet is not None else None),
        "reserve_soc": _r(b.adapter.reserve_soc) or None,  # what the profile keeps in it
        "charge_cost": _r(b.ledger.average, 4),
        # what the plan leaves free for sun the forecast does not promise
        "sun_room": ({**plan.sun_room, "start": _ms(plan.sun_room["start"]), "end": _ms(plan.sun_room["end"])}
                     if plan and plan.valid and plan.sun_room else None),
        "efficiency": rt.battery_efficiency_info(),
        "efficiency_test": b.test.info(time.time(), b.energy.progress()) if b.test is not None else None,
        "cost": _r(bat_plan.cost, 2) if bat_plan else None,
        "cost_without": _r(bat_plan.cost_without_battery, 2) if bat_plan else None,
        "windows": [{"s": _ms(w["start"]), "e": _ms(w["end"]), "kwh": _r(w["energy_kwh"], 2)}
                    for w in (bat_plan.charge_windows() if bat_plan else [])],
    }


def _trips_conf(ch: ChargerRuntime) -> dict[str, Any]:
    """The reminders and trips as set; of the calendar's address only the host."""
    return {**{k: ch.conf.get(k, DEFAULTS.get(k)) for k in TRIP_KEYS},
           "ev_calendar_url": None, "ev_calendar_url_host": _feed_host(ch.conf.get("ev_calendar_url")),
           "ev_calendar_geocode_consent": ch.conf.get("ev_calendar_geocode_consent")}


def _trip(ch: ChargerRuntime) -> dict[str, Any] | None:
    """The next trip in the calendar."""
    if not ch.trip:
        return None
    return {"at": _ms(ch.trip["at"]), "start": _ms(ch.trip.get("start")), "title": ch.trip.get("title"), "location": ch.trip.get("location"),
            "km": ch.trip.get("km"), "found": ch.trip.get("found"), "applies": ch.trip_applies,
            "soc": _r(ch.trip_soc(), 1),
            # all events of that day as one trip: each part from the place before, and the way back
            "stops": [{**x, "start": _ms(x["start"])} for x in ch.trip["stops"]] if ch.trip.get("stops") else None,
            "back_km": ch.trip.get("back_km")}


def _v2x(ch: ChargerRuntime) -> dict[str, Any] | None:
    """Giving power back from the car."""
    if ch.v2x is None:
        return None
    return {**ch.v2x.info(), "next_start": _ms(ch.v2x.info()["next_start"]),
            "planned": [{"s": _ms(s), "e": _ms(e), "w": _r(w)} for s, e, w in ch.v2x.planned]}


def _phase_switch(ch: ChargerRuntime) -> dict[str, Any] | None:
    """Switching between one and more phases."""
    if ch.phase_switch is None:
        return None
    return {"auto": ch.phase_auto, "many": ch.phase_switch.many, "switching": ch.phase_switch.target is not None,
            "fault": ch.phase_switch.fault}


def _charger(rt: HomeEMSRuntime, ch: ChargerRuntime) -> dict[str, Any]:
    """A charger with the car at it. ``charger_deadline`` comes first: it also works out whether the trip applies."""
    departure = rt.charger_deadline(ch, time.time())
    return {
        "id": ch.subentry_id, "name": ch.name, "mode": ch.mode, "connected": ch.connected,
        "in_house": not rt._charger_off_house(ch),  # its power counts as house use as well
        # it does not answer (off the network): since when, and what is shown is from before that
        "offline": ch.offline, "offline_since": _ms(ch.offline_since) if ch.offline else None,
        "waits_tag": rt.waits_for_tag(ch, time.time()),  # plugged in, no tag (card) held to it yet
        "soc": _r(ch.soc.soc, 1), "soc_estimated": bool(ch.soc.estimated),
        "soc_manual": bool(ch.soc.manual_anchor),  # entered by hand: holds while the car stays plugged in
        "target_soc": ch.target_soc, "min_soc": ch.min_soc, "departure": _ms(departure),
        "departure_day": ch.departure_day, "departure_time": ch.departure.strftime("%H:%M"), "departure_max_days": DEPARTURE_MAX_DAYS,
        "efficiency": ch.car_conf.get(CONF_EV_EFFICIENCY),
        "session_cost": _r(ch.session_cost, 3), "session_solar_kwh": _r(ch.session_solar_kwh, 2),
        "session_start": _ms(ch.session_start) if ch.connected else None,
        "capacity_kwh": _r(ch.soc.capacity_kwh, 1),  # the car's own sensor when it has one, else as set
        # the range now (estimated with the state of charge between the car's reports) and at the target
        "range_km": _r(ch.range.at(ch.soc.soc)),
        "range_target_km": _r(ch.goal_soc * ch.km_per_pct()) if ch.km_ready and ch.goal_soc is not None else None,
        # what it charges to: the target, as range when set in km, at least what the calendar's next trip needs
        "goal_soc": _r(ch.goal_soc, 1), "target_km": ch.target_km, "target_unit": ch.target_unit,
        "hard_limit": _r(ch.hard_limit, 1) if ch.hard_limit < 100 else None, "trip_skipped": rt.extras.skips.get(ch.subentry_id),
        "goal_source": ch.goal_source, "has_calendar": ch.has_calendar, "follows_calendar": ch.follows_calendar,
        "km_ready": ch.km_ready,
        # which car is plugged in is known; else a % for km (the calendar's trip) is an estimate for estimate_car
        "car_known": ch.car_known, "estimate_car": None if ch.car_known else ch.estimate_car,
        # reminders and trips, as set: changed on the dashboard (homeems/charger_trips)
        "trips_conf": _trips_conf(ch), "km_per_pct": _r(ch.km_per_pct(), 2) if ch.km_ready else None,
        "trip": _trip(ch),
        # the car charging now, when cars are set up by their tag (None: the charger's own car)
        "car": ch.car.name if ch.car else None, "car_id": ch.car.subentry_id if ch.car else None,
        # the tag (card) that started the charging now, and the car it belongs to (None: no car has it)
        **_tag_info(rt, ch),
        "cars": [{"id": v.subentry_id, "name": v.name, "soc": _r(v.soc.soc, 1), "soc_estimated": bool(v.soc.estimated),
                  "capacity_kwh": _r(v.soc.capacity_kwh, 1), "range_km": _r(v.range.at(v.soc.soc)), "tags": v.tags}
                 for v in rt.vehicles.values() if v.charger_id == ch.subentry_id],
        "car_manual": ch.car_manual, "own_settings": ch.values_of is not None,
        "v2x": _v2x(ch),
        "phases": ch.phases,
        "phase_switch": _phase_switch(ch),
        "current_a": _r(ch.current_a, 1), "wanted_a": _r(ch.wanted_a, 1),
        # what it would charge at without the connection: never above the maximum set for the charger
        "want_a": _r(ch.controller.want_a, 1),
        "grid_limited": ch.controller.grid_limited, "up_at": _ms(ch.controller.up_at), "sun_bridge_until": _ms(ch.sun_bridge.until),
        "sun_has": ch.sun_run or ch.sun_hold.has, "sun_low": _sun_low(rt, ch), "reason": ch.reason, "paused": ch.paused, "charge_on": ch.charge_on,
        # the car stopped by itself (True), and at which state of charge it did so the last time (its own limit)
        "car_done": ch.car_stop.done, "car_stop_soc": _r(ch.stop_soc, 0),
        "reaction_s": ch.reaction.value, "response_s": _r(ch.controller.config.response_s, 1),
        # switched on and the car not drawing power yet; how long a start takes it (learned)
        "starting": rt.charger_starting(ch), "starting_since": _ms(ch.start_sent_t), "start_lag_s": _r(ch.start_lag_s, 0),
        "power_w": _r(ch.adapter.power_w()), "needed_kwh": _r(ch.energy_needed_kwh(), 2),
        "planned_kwh": _r(ch.planned_kwh, 2), "shortfall_kwh": _r(ch.shortfall_kwh, 2),
        "planned_cost": _r(ch.planned_cost, 3),
        "next_start": _ms(ch.next_start),
        "max_current_a": _r(ch.controller.limits.max_current_a, 1), "min_current_a": _r(ch.controller.limits.min_current_a, 1),
        "max_current_conf": _r(float(ch.conf.get(CONF_MAX_A) or 0), 1), "price_cap": ch.price_cap, "priority_kwh": ch.priority_kwh,
        "energy_target_kwh": ch.energy_target_kwh,
        "session_kwh": _r(ch.session_kwh, 2), "battery_helps": rt.battery_may_charge_car(ch),
        # why HomeEMS cannot do all it wants with this charger (None: nothing), and what proves the energy
        # without any proof of energy a kWh target never shows as reached: only the departure ends charging
        "limitation": ("no_tag" if ch.tag_missing else getattr(ch, "limitation", None)) or ("no_energy_proof" if ch.energy_proof is None else None),
        "energy_proof": ch.energy_proof,
        "energy_source": ch.session_energy.source,
    }


def _appliance(app: ApplianceRuntime) -> dict[str, Any]:
    """An appliance and the run planned or going on."""
    job = app.job
    prof = app.profile()
    return {
        "id": app.subentry_id, "name": app.name, "status": app.status,
        "planned_start": _ms(job.planned_start) if job else None,
        "finish_by": _ms(job.finish_by) if job else None,
        "duration_s": job.duration_s if job else prof.duration_s,
        "energy_kwh": _r(job.energy_kwh if job else prof.energy_kwh, 2),
        "planned_cost": _r(job.planned_cost, 3) if job else None,
        "cost_if_now": _r(job.cost_if_now, 3) if job else None,
        "started": _ms(job.started_t) if job else None,
        "message": job.message if job else None,
    }


def _load(fl: FlexRuntime) -> dict[str, Any]:
    """A heater, cooler, boiler or other load that can wait."""
    return {
        "id": fl.subentry_id, "name": fl.name, "kind": fl.kind, "level": fl.level, "reason": fl.reason,
        "sun_only": fl.sun_only, "held": fl.held is not None,
        "setback": fl.setback or None, "thermal": fl.thermal, "daily": fl.daily, "switch": fl.adapter.is_switch,
        "target": _r(fl.target, 1), "temperature": _r(fl.adapter.temperature(), 1), "comfort": _r(fl.comfort_now(), 1),
        "enabled": fl.enabled, "on": fl.adapter.is_on(), "power_w": _r(fl.adapter.power_w()),
        "run_today_h": _r(fl.run_today_s / 3600, 2), "daily_hours": fl.daily_hours,
        "planned_h": _r(fl.planned_s / 3600, 2), "shortfall_h": _r(fl.shortfall_s / 3600, 2),
        "period_end": _ms(fl.period_end), "temps": [[_ms(s), t] for s, t in fl.temps] or None,
        "offset": fl.sun_offset or None, "found": _r((fl.held or {}).get("temp"), 1), "cooling": fl.kind == KIND_COOLING,
        "legionella": _legionella(fl),
        "bridge": fl.bridge.state if _f_conf(fl.conf) else None, "bridge_w": _r(fl.bridge.help_w),
    }


def _monitor(rt: HomeEMSRuntime, m: MonitorRuntime) -> dict[str, Any]:
    """A device that is only measured."""
    return {"id": m.subentry_id, "name": m.name, "power_w": _r(rt.monitor_power(m)),
            "today_kwh": _r(rt.monitor_today_kwh(m), 2), "energy_meter": m.energy_entity is not None,
            "apart": m.subentry_id in rt.consumption.part_settings}


def _entity_ids(rt: HomeEMSRuntime) -> dict[str, dict[str, str]]:
    """Entity ids per device (subentry id, or "hub"), keyed by translation key: the cards use them for controls."""
    entities: dict[str, dict[str, str]] = {}
    for ent in er.async_entries_for_config_entry(er.async_get(rt.hass), rt.entry.entry_id):
        if ent.translation_key:
            owner = ent.config_subentry_id or "hub"
            entities.setdefault(owner, {})[ent.translation_key] = ent.entity_id
    return entities


def _response_tests(rt: HomeEMSRuntime) -> dict[str, dict[str, Any]]:
    """Reaction tests per device: whether one can be done, the one running, the last result, the setting now."""
    response = {}
    devices = ([("battery", rt.battery.conf)] if rt.battery is not None else []) + (
        [("solar", None)] if rt.conf.get(CONF_SOLAR_POWER) else []) + [(sid, c.conf) for sid, c in rt.chargers.items()]
    for dev, conf in devices:
        test = rt.response_tests.get(dev)
        response[dev] = {
            "unavailable": rt.response_unavailable(dev),
            "running": test.as_dict() if test is not None and test.running else None,
            "last": rt.response_results.get(dev),
            "response_s": float(conf.get(CONF_RESPONSE_S, DEFAULTS[CONF_RESPONSE_S])) if conf is not None else None,
        }
    return response


def _busy(rt: HomeEMSRuntime) -> dict[str, Any] | None:
    """A step before the (first) plan is there: for a progress bar."""
    if rt.busy:
        return {"step": rt.busy["step"], "since": _ms(rt.busy["since"]), "expected_s": rt.busy.get("expected_s")}
    if rt._replan_requested:  # a plan asked for (newer input) that has not started yet: the bar goes on
        return {"step": "plan", "since": _ms(time.time()), "expected_s": None}
    return None


def plan_payload(rt: HomeEMSRuntime) -> dict[str, Any]:
    """Everything the cards show, in one message: a part per subject, each from its own function above."""
    now = time.time()
    plan = rt.plan
    bat_plan = plan.battery if plan and plan.battery and plan.battery.valid else None
    ev_costs = _ev_costs(plan)
    slots = _slots(rt, bat_plan, ev_costs)
    history = [{**{k: v for k, v in h.items() if k not in ("mm", "mmd", "mmn")}, "s": _ms(h["s"]), "e": _ms(h["e"])} for h in rt.history]
    ahead = _ahead(plan, ev_costs)
    fc = rt.price_forecast_info()
    battery = _battery(rt, bat_plan)
    chargers = [_charger(rt, ch) for ch in rt.chargers.values()]
    appliances = [_appliance(app) for app in rt.appliances.values()]
    loads = [_load(fl) for fl in rt.loads.values()]
    monitors = [_monitor(rt, m) for m in rt.monitors.values()]
    entities = _entity_ids(rt)
    response = _response_tests(rt)

    return {
        "response": response, "profiles": rt.profiles.info(), "extras": rt.extras.info(),
        "entities": entities,
        "weather_entity": rt.conf.get(CONF_WEATHER_ENTITY),
        "house_style": rt.conf.get(CONF_HOUSE_STYLE),
        "solar_paths": bool(rt.conf.get(CONF_SOLAR_PATHS, True)), "battery_paths": bool(rt.conf.get(CONF_BATTERY_PATHS, True)),
        "line_colors": {k: "#" + "".join(f"{int(x):02x}" for x in rt.conf.get(key) or DEFAULTS[key])
                        for k, key in (("sun", CONF_SOLAR_COLOR), ("bat", CONF_BATTERY_COLOR))},
        "covers": {k.removeprefix("cover_"): rt.conf[k] for k in CONF_COVERS if rt.conf.get(k)},
        "entry_id": rt.entry.entry_id, "temperature_unit": rt.hass.config.units.temperature_unit, "title": rt.entry.title, "now": _ms(now),
        "currency": rt.hass.config.currency, "status": rt.status, "active": rt.active,
        "valid": bool(plan and plan.valid), "reason": (plan.reason if plan else None) or rt.plan_error,
        "busy": _busy(rt),
        "plan_runs": rt.plan_runs, "phase_quality": list(rt.phase_quality), "price_quality": rt.price_quality, "conflicts": dict(rt.conflicts),
        "sun_room_released": rt.sun_room_released, "solar_failed": list(getattr(rt, "solar_failed", []) or []),
        "created": _ms(plan.created) if plan else None, "horizon_end": _ms(plan.horizon_end) if plan else None,
        "import_price": _r(rt.import_price, 5), "export_price": _r(rt.export_price, 5),
        "grid_w": _r(rt.grid_w), "free_current_a": _r(rt.free_current_a, 1),
        "max_import_w": _r(rt.grid.max_import_w), "savings_total": _r(rt.savings_total, 2), "savings_battery": _r(rt.savings_battery, 2), "savings_solar": _r(rt.savings_solar, 2),
        "net_metering": rt.net_metering_info(), "solar_limit": rt.solar_limit_info(),
        "battery": battery, "chargers": chargers, "appliances": appliances, "loads": loads, "monitors": monitors,
        "hybrids": [_hybrid(hp) for hp in rt.hybrids.values()],
        "slots": slots, "ahead": ahead, "history": history, "tuning": rt.tuning_info(),
        "price_forecast": {**fc, "from": _ms(fc["from"])} if fc else None,
        "live": {**{k: _r(v) for k, v in rt.live_power().items()}, "has_solar": bool(rt.conf.get(CONF_SOLAR_POWER))},
        "debug": rt.debug is not None,
        "notices": [{**n, "since": _ms(n["since"]), "until": _ms(n["until"]) if n.get("until") else None}
                    for n in rt.notice_list()],
    }


def _sun_low(rt: HomeEMSRuntime, ch: Any) -> dict[str, Any] | None:
    """Too little sun for the car, filled up from the grid for a while: how much, which part of the time is used up,
    and what happens then (the charging stops, or the car charges on and the sun is for the battery)."""
    for bridge, then in ((ch.sun_bridge, "stop"), (ch.sun_hold.bridge, "battery")):
        if bridge.until is not None and (then == "stop" or rt.battery_takes_sun()):
            return {"w": _r(bridge.short_w), "used": _r(min(1.0, bridge.used), 3), "until": _ms(bridge.until), "then": then}
    return None


def _plan_answer(payload: dict[str, Any], have: str | None) -> dict[str, Any]:
    """The answer for a card: ``rev`` names the plan and the measurements (nearly all of the size, changed about once per
    quarter); a card that has them already gets the rest only."""
    big = {k: payload[k] for k in ("slots", "ahead", "history")}
    rev = f"{zlib.crc32(json_bytes(big)):08x}"
    if have and have == rev:
        return {**{k: v for k, v in payload.items() if k not in big}, "rev": rev}
    return {**payload, "rev": rev}


def _hide_calendar(payload: dict[str, Any], user: Any) -> dict[str, Any]:
    """An appointment's title and place (and what the calendar is filtered on) only for who may read that calendar in Home
    Assistant. A calendar feed (an address) has no permissions there: then for administrators only."""
    if user is None or user.is_admin:
        return payload
    hidden = False
    for c in payload["chargers"]:
        trip, conf = c.get("trip"), c.get("trips_conf") or {}
        ent, feed = conf.get("ev_calendar"), conf.get("ev_calendar_url_host")
        if not (ent or feed or trip or c.get("trip_skipped")):
            continue  # no calendar at all
        if ent and not feed and user.permissions.check_entity(ent, POLICY_READ):
            continue
        hidden = True
        # what the calendar is filtered on and who is reminded: administrators set it, nobody else needs it
        c["trips_conf"] = {**conf, "ev_calendar_filter": None, "ev_plug_reminder_people": []}
        if c.get("trip_skipped"):
            c["trip_skipped"] = {**c["trip_skipped"], "title": None}
        if not trip:
            continue
        c["trip"] = {**trip, "title": None, "location": None,
                     **({"stops": [{**s, "title": None, "location": None} for s in trip["stops"]]} if trip.get("stops") else {})}
    if hidden:  # the notices tell of the same appointments
        payload["notices"] = [{**n, "params": {k: v for k, v in (n.get("params") or {}).items() if k not in ("title", "location", "trip")}}
                              if n["kind"] in ("trip", "plug") else n for n in payload["notices"]]
    return payload


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/plan", vol.Optional("entry_id"): str, vol.Optional("have"): str})
@callback
def ws_plan(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    payload = _hide_calendar(plan_payload(rt), connection.user)
    connection.send_result(msg["id"], _plan_answer(payload, msg["have"]) if "have" in msg else payload)


def vehicles_payload(rt: HomeEMSRuntime) -> list[dict[str, Any]]:
    """The cars with their tags (cards) and the charger they charge at, by its setpoint entity (the report card names a
    charger by that): for a charging report per car."""
    reg = er.async_get(rt.hass)
    setpoint = {e.config_subentry_id: e.entity_id for e in er.async_entries_for_config_entry(reg, rt.entry.entry_id)
                if e.translation_key == "ev_current_setpoint" and e.config_subentry_id}
    return [{"id": v.subentry_id, "name": v.name, "tags": [str(t) for t in v.tags if str(t).strip()],
             "charger": setpoint.get(v.charger_id) if v.charger_id else None}
            for v in rt.vehicles.values()]


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/vehicles", vol.Optional("entry_id"): str})
@callback
def ws_vehicles(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    connection.send_result(msg["id"], {"vehicles": [v for e in _entries(hass, msg) for v in vehicles_payload(e.runtime_data)]})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/history_minutes", vol.Optional("entry_id"): str,
                                  vol.Optional("since"): vol.Coerce(int)})
@callback
def ws_history_minutes(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The measured quarters per minute: ``[{"s": ms, "mm": [[grid, house, solar, battery, devices] | None] * 15,
    "mmd": the same as medians, "mmn": readings of the grid meter per minute}]``,
    from ``since`` (ms) on; for the plan chart at its finest setting."""
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    since = (msg.get("since") or 0) / 1000
    connection.send_result(msg["id"], [{"s": _ms(h["s"]), "mm": h["mm"], "mmd": h.get("mmd"), "mmn": h.get("mmn")} for h in rt.history
                                       if h.get("mm") and h["s"] >= since])


@websocket_api.require_admin  # every sensor, the control's log: for an administrator, not every dashboard user
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/debug", vol.Optional("entry_id"): str})
@callback
def ws_debug(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The debug view (sensors, flow, control, log); only with the debug tab turned on."""
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    if rt.debug is None:
        connection.send_error(msg["id"], "disabled", "The debug tab is off (HomeEMS → Configure → Display)")
        return
    connection.send_result(msg["id"], rt.debug.payload())


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/report", vol.Optional("entry_id"): str,
                                  vol.Optional("period"): vol.Match(PERIOD_RE)})
@callback
def ws_report(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The totals of a month or year (the newest month by default) and the periods there are."""
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    periods = rt.ledger.periods()
    period = msg.get("period") or (periods[0] if periods else dt_util.now().strftime("%Y-%m"))
    data = rt.report_data(period)
    names = rt.device_names()
    removed = "Verwijderd apparaat" if is_dutch(hass.config.language) else "Removed device"
    dev: dict[str, float] = {}
    for k, v in (data.get("dev") or {}).items():  # a device removed before its name was kept: no internal id
        dev[names.get(k) or removed] = dev.get(names.get(k) or removed, 0.0) + v
    data["dev"] = {k: round(v, 3) for k, v in dev.items()}
    connection.send_result(msg["id"], {"period": period, "periods": periods, "data": data,
                                       "has_solar": rt.ledger.has_solar, "has_battery": rt.battery is not None,
                                       "net_metering": rt.net_metering_info(), "solar_limit": rt.solar_limit_info()})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/day", vol.Optional("entry_id"): str,
                                  vol.Required("day"): vol.Match(r"^\d{4}-\d{2}-\d{2}$")})
@websocket_api.async_response
async def ws_day(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """One day: its totals and its energy per hour (the history tab)."""
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    connection.send_result(msg["id"], await rt.day_report(msg["day"]))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/day_power", vol.Optional("entry_id"): str,
                                  vol.Required("day"): vol.Match(r"^\d{4}-\d{2}-\d{2}$")})
@websocket_api.async_response
async def ws_day_power(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The power over one day (the history tab)."""
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    connection.send_result(msg["id"], await rt.day_power(msg["day"]))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/solar_day", vol.Optional("entry_id"): str,
                                  vol.Optional("offset", default=0): vol.All(vol.Coerce(int), vol.Range(min=0, max=1))})
@websocket_api.async_response
async def ws_solar_day(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Every solar forecast of today or tomorrow next to what was measured."""
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    out = await rt.solar_day(msg["offset"])
    connection.send_result(msg["id"], {**out, "now": _ms(out["now"]), "t": [_ms(t) for t in out["t"]]})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/decisions", vol.Optional("entry_id"): str,
                                  vol.Required("start"): vol.Coerce(int), vol.Required("end"): vol.Coerce(int)})
@callback
def ws_decisions(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """What HomeEMS decided between two moments (ms), newest first, with the reason."""
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    out = rt.extras.decisions(msg["start"] / 1000, msg["end"] / 1000)
    connection.send_result(msg["id"], {**out, "items": [{**x, "t": _ms(x["t"]), "end": _ms(x["end"])} for x in out["items"]]})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/tech_log", vol.Optional("entry_id"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_tech_log(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Which days of the technical log there are to download."""
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    if rt.tech is not None:
        await rt.tech.async_write()
    days = await hass.async_add_executor_job(rt.log_folder.days)
    connection.send_result(msg["id"], {"on": rt.tech is not None, "entry_id": rt.entry.entry_id, "days": days})


# what the switches on the settings page show
SMART_KEYS = (CONF_RESERVE_MODE, CONF_WEATHER_LEARN, CONF_PEAK_GUARD, CONF_CO2_MODE, CONF_DECISION_LOG, CONF_TECH_LOG, CONF_LOOKBACK, CONF_WEEK_REPORT,
              CONF_ANOMALY_NOTICE, CONF_NOTIFY_BUTTONS)

_AMOUNT = vol.All(vol.Coerce(float), vol.Range(min=-100000, max=100000))


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/backtest", vol.Optional("entry_id"): str,
    vol.Optional("days"): vol.All(vol.Coerce(int), vol.Range(min=3, max=800)),
    vol.Optional("contract"): vol.In(CONTRACTS), vol.Optional("battery"): vol.In(["current", "none", "custom"]),
    **{vol.Optional(k): vol.Any(None, _AMOUNT) for k in ("price", "low", "export", "add", "fixed_year")},
    vol.Optional("low_start"): str, vol.Optional("low_end"): str, vol.Optional("weekend_low"): bool,
    vol.Optional("net_metering"): vol.Any(None, bool), vol.Optional("trading"): vol.Any(None, bool),
    vol.Optional("capacity_kwh"): vol.All(vol.Coerce(float), vol.Range(min=0, max=1000)),
    vol.Optional("power_w"): vol.All(vol.Coerce(float), vol.Range(min=0, max=100000)),
})
@websocket_api.async_response
async def ws_backtest(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The measured days worked out again with another contract or battery. One at a time: it takes some computing."""
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    if not rt.conf.get(CONF_LOOKBACK):
        connection.send_error(msg["id"], "disabled", "Looking back is off (HomeEMS settings)")
        return
    if rt.extras.busy:
        connection.send_error(msg["id"], "busy", "Another one is being worked out")
        return
    rt.extras.busy = True
    try:
        connection.send_result(msg["id"], await rt.extras.async_backtest(msg))
    finally:
        rt.extras.busy = False


def _may_control(hass: HomeAssistant, connection: websocket_api.ActiveConnection, rt: HomeEMSRuntime, sid: str) -> bool:
    """An administrator, or a user who may control one of the device's entities."""
    user = connection.user
    return user.is_admin or any(
        user.permissions.check_entity(e.entity_id, POLICY_CONTROL)
        for e in er.async_entries_for_config_entry(er.async_get(hass), rt.entry.entry_id) if e.config_subentry_id == sid)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/trip_skip", vol.Optional("entry_id"): str,
                                  vol.Required("charger"): str, vol.Required("skip"): bool})
@callback
def ws_trip_skip(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Leave the next appointment out of a charger's planning, or take it in again."""
    rt = _entry_rt(hass, msg)
    ch = rt.chargers.get(msg["charger"]) if rt is not None else None
    if ch is None:
        connection.send_error(msg["id"], "not_found", "Unknown charger")
        return
    if not _may_control(hass, connection, rt, ch.subentry_id):
        connection.send_error(msg["id"], "unauthorized", "Not allowed for this charger")
        return
    rt.extras.skip_trip(ch, msg["skip"])
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/battery_table", vol.Optional("entry_id"): str,
    vol.Required("points"): vol.All([vol.ExactSequence([vol.Coerce(float), vol.Coerce(float)])], vol.Length(max=20)),
})
@callback
def ws_battery_table(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Store the user's own round trip per power ([[W, %], ...]; empty: none) and use it."""
    rt = _entry_rt(hass, msg)
    if rt is None or rt.battery is None:
        connection.send_error(msg["id"], "not_found", "No loaded HomeEMS entry with a battery")
        return
    try:
        rt.set_battery_table(msg["points"])
    except ValueError:
        connection.send_error(msg["id"], "invalid_format", "Power above 0 W, percentage 30-100, each power once")
        return
    connection.send_result(msg["id"], {"table": [[round(w), round(v * 100, 1)] for w, v in rt.battery.eff_table]})


@websocket_api.require_admin
@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/response_test", vol.Optional("entry_id"): str,
    vol.Required("device"): str, vol.Required("action"): vol.In(["start", "stop", "apply"]),
})
@websocket_api.async_response
async def ws_response_test(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Start or stop a device's reaction test, or put its advised reaction time in the device's settings."""
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    dev = msg["device"]
    if dev not in ("battery", "solar") and dev not in rt.chargers:
        connection.send_error(msg["id"], "not_found", "Unknown device")
        return
    try:
        if msg["action"] == "start":
            rt.start_response_test(dev)
            connection.send_result(msg["id"], {"started": True})
        elif msg["action"] == "stop":
            rt.stop_response_test(dev)
            connection.send_result(msg["id"], {"stopped": True})
        else:
            connection.send_result(msg["id"], {"response_s": await rt.async_apply_response(dev)})
    except ResponseRefused as err:
        connection.send_error(msg["id"], err.reason, err.reason)


# ------------------------------------------------------------------ notifications per person and tag
def _person_of(hass: HomeAssistant, user_id: str | None) -> str | None:
    """The person (person.*) a Home Assistant user is."""
    return next((s.entity_id for s in hass.states.async_all("person") if user_id and s.attributes.get("user_id") == user_id), None)


def notify_payload(rt: HomeEMSRuntime, user_id: str | None) -> dict:
    """Per charger its tags (of its cars, seen there, or linked) and, for the person of this user only, whether a tag is
    theirs and what they want to hear of it: nobody sees who else is linked to a tag or what they chose."""
    from .ev_notify import tag_key  # noqa: PLC0415

    n = rt.notifier
    me = _person_of(rt.hass, user_id)
    st = rt.hass.states.get(me) if me else None
    name = (st.attributes.get("friendly_name") if st else None) or me
    chargers = []
    for cid, ch in rt.chargers.items():
        cars = [v for v in rt.vehicles.values() if v.charger_id in (None, cid)]
        tags: list[str] = []
        for t in [t for v in cars for t in v.tags] + n.seen.get(cid, []) + [
                k.split("|", 1)[1] for k in n.tag_people if k.startswith(cid + "|")]:
            if t and t.strip().lower() not in (x.strip().lower() for x in tags) and t.strip().lower() not in ("0", "null"):
                tags.append(t)
        rows = []
        for t in tags:
            key = tag_key(cid, t)
            car = next((v.name for v in cars if v.has_tag(t)), None)
            linked = bool(me) and me in n.tag_people.get(key, [])
            rows.append({"tag": t, "car": car, "linked": linked, "mine": n.prefs.get(me, {}).get(key, []) if linked else None})
        chargers.append({"id": cid, "name": ch.name, "tags": rows})
    return {"me": me, "name": name, "phones": n.phones(me) if me else [], "chargers": chargers, "events": list(EV_EVENTS)}


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/notice_dismiss", vol.Optional("entry_id"): str,
                                  vol.Required("notice_id"): str})
@callback
def ws_notice_dismiss(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    connection.send_result(msg["id"], {"dismissed": rt.dismiss_notice(msg["notice_id"])})


def _clock(value: str) -> str:
    """A time of day as HH:MM:SS."""
    parts = str(value).strip().split(":")
    if len(parts) not in (2, 3) or not all(p.isdigit() for p in parts):
        raise vol.Invalid("time")
    h, m, s = (int(p) for p in (parts + ["0"])[:3])
    if not (0 <= h < 24 and 0 <= m < 60 and 0 <= s < 60):
        raise vol.Invalid("time")
    return f"{h:02d}:{m:02d}:{s:02d}"


def _feed_url(value: str) -> str:
    """The address of an iCalendar feed: https://, http:// or webcal://."""
    v = value.strip()
    if not re.match(r"^(https?|webcal)://[^\s/]+\S*$", v, re.IGNORECASE):
        raise vol.Invalid("url")
    return v


def _feed_host(value: str | None) -> str | None:
    """Only the host of a feed: its address gives access to the calendar, so it is not shown to everybody."""
    if not value:
        return None
    m = re.match(r"^[a-z]+://([^/?#]+)", value.strip(), re.IGNORECASE)
    return m.group(1).rsplit("@", 1)[-1] if m else "?"


def _of(domain: str):
    def check(value: Any) -> str:
        if not isinstance(value, str) or not value.startswith(domain + "."):
            raise vol.Invalid(domain)
        return value
    return check


TRIP_VALUES = vol.Schema({
    vol.Optional(k): bool for k in TRIP_KEYS if k in (
        "ev_negative_charge", "ev_sun_past_goal", "ev_plug_reminder", "ev_surplus_notify", "ev_calendar_distance", "ev_calendar_route", "ev_calendar_geocode")
} | {
    vol.Optional(CONF_EV_PLUG_REMINDER_TIME): _clock,
    vol.Optional("ev_sun_mode"): vol.In(SUN_MODES),
    vol.Optional("ev_sun_back_s"): vol.All(vol.Coerce(float), vol.Range(min=0, max=1800)),
    vol.Optional("ev_sun_slack_w"): vol.All(vol.Coerce(float), vol.Range(min=0, max=500)),
    vol.Optional("ev_surplus_notify_w"): vol.All(vol.Coerce(float), vol.Range(min=100, max=20000)),
    vol.Optional("ev_surplus_notify_kwh"): vol.All(vol.Coerce(float), vol.Range(min=0.5, max=50)),
    vol.Optional("ev_plug_reminder_people"): [_of("person")],
    vol.Optional("ev_calendar"): vol.Any(None, "", _of("calendar")),
    vol.Optional("ev_calendar_url"): vol.Any(None, "", vol.All(str, vol.Length(max=2000), _feed_url)),
    vol.Optional("ev_calendar_filter"): vol.All(str, vol.Length(max=100)),
    vol.Optional(CONF_EV_CALENDAR_LEAD_MIN): vol.All(vol.Coerce(float), vol.Range(min=0, max=240)),
    vol.Optional(CONF_EV_TRIP_RESERVE_KM): vol.All(vol.Coerce(float), vol.Range(min=0, max=500)),
    vol.Optional(CONF_EV_CONSUMPTION): vol.All(vol.Coerce(float), vol.Range(min=5, max=50)),
} | {vol.Optional(w): vol.All(vol.Coerce(float), vol.Range(min=5, max=5000)) for w, _s in CONF_EV_SUN_CURVE}
  | {vol.Optional(s): vol.All(vol.Coerce(float), vol.Range(min=5, max=3600)) for _w, s in CONF_EV_SUN_CURVE})


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/charger_trips", vol.Optional("entry_id"): str,
                                  vol.Required("charger_id"): str, vol.Required("values"): TRIP_VALUES,
                                  vol.Optional("consent", default=False): bool})
@callback
def ws_charger_trips(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Reminders and trips of a charger, set on the charger tab: saved in its settings."""
    rt = _entry_rt(hass, msg)
    if rt is None or msg["charger_id"] not in rt.chargers:
        connection.send_error(msg["id"], "not_found", "No such charger")
        return
    try:
        rt.set_charger_trips(msg["charger_id"], msg["values"], consent=msg["consent"])
    except ValueError as err:   # looking addresses up without the user's consent
        connection.send_error(msg["id"], str(err), "Looking addresses up needs your consent")
        return
    connection.send_result(msg["id"], {"saved": True})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/trips_refresh", vol.Optional("entry_id"): str,
                                  vol.Optional("calendar"): str})
@websocket_api.async_response
async def ws_trips_refresh(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """An event changed in the calendar on the dashboard: read the chargers' calendars again now."""
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    n = await rt.async_refresh_trips(msg.get("calendar"))
    connection.send_result(msg["id"], {"chargers": n})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/surplus_order", vol.Optional("entry_id"): str})
@websocket_api.require_admin
@callback
def ws_surplus_order(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Who gets the solar surplus first (for the settings)."""
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    connection.send_result(msg["id"], rt.surplus_order_info())


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/surplus_order_set", vol.Optional("entry_id"): str,
                                  vol.Required("order"): vol.Any(None, [str])})
@websocket_api.require_admin
@callback
def ws_surplus_order_set(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """A new order of the solar surplus (None or []: the default)."""
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    rt.set_surplus_order(msg["order"])
    connection.send_result(msg["id"], rt.surplus_order_info())


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/ev_notify", vol.Optional("entry_id"): str})
@callback
def ws_ev_notify(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    connection.send_result(msg["id"], notify_payload(rt, connection.user.id if connection.user else None))


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/ev_tag_people", vol.Optional("entry_id"): str,
    vol.Required("charger"): str, vol.Required("tag"): vol.All(str, vol.Length(min=1, max=64)),
    vol.Required("linked"): bool,
})
@callback
def ws_ev_tag_people(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """This user's person: this tag is theirs (or no longer)."""
    rt = _entry_rt(hass, msg)
    if rt is None or msg["charger"] not in rt.chargers:
        connection.send_error(msg["id"], "not_found", "Unknown charger")
        return
    me = _person_of(hass, connection.user.id if connection.user else None)
    if me is None:
        connection.send_error(msg["id"], "no_person", "This user is not a person in Home Assistant")
        return
    # each person links or unlinks only themselves: nobody switches someone else's notifications on or off
    rt.notifier.link(msg["charger"], msg["tag"], me, msg["linked"])
    rt._schedule_save()
    connection.send_result(msg["id"], notify_payload(rt, connection.user.id if connection.user else None))


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/ev_notify_prefs", vol.Optional("entry_id"): str,
    vol.Required("charger"): str, vol.Required("tag"): str, vol.Required("events"): [vol.In(EV_EVENTS)],
})
@callback
def ws_ev_notify_prefs(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """What the person of this user wants to hear of a tag linked to them."""
    rt = _entry_rt(hass, msg)
    user = connection.user.id if connection.user else None
    me = _person_of(hass, user)
    if rt is None or msg["charger"] not in rt.chargers:
        connection.send_error(msg["id"], "not_found", "Unknown charger")
        return
    if me is None:
        connection.send_error(msg["id"], "no_person", "This user is not a person in Home Assistant")
        return
    try:
        rt.notifier.set_prefs(me, msg["charger"], msg["tag"], msg["events"])
    except ValueError:
        connection.send_error(msg["id"], "not_linked", "This tag is not linked to you")
        return
    rt._schedule_save()
    connection.send_result(msg["id"], notify_payload(rt, user))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/grid_order", vol.Optional("entry_id"): str})
@websocket_api.require_admin
@callback
def ws_grid_order(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Who gets the room of a full connection first: the home battery or each car."""
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    connection.send_result(msg["id"], rt.grid_order_info())


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/grid_order_set", vol.Optional("entry_id"): str,
                                  vol.Required("order"): vol.Any(None, [str])})
@websocket_api.require_admin
@callback
def ws_grid_order_set(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    rt.set_grid_order(msg["order"])
    connection.send_result(msg["id"], rt.grid_order_info())


def _changed(rt: HomeEMSRuntime) -> list[dict[str, Any]]:
    """Every setting that is not at its default: ``id`` of the device (None: the general settings)."""
    def same(a: Any, b: Any) -> bool:
        if isinstance(a, bool) or isinstance(b, bool) or not isinstance(b, int | float):
            return a == b
        try:
            return abs(float(a) - b) < 1e-9
        except (TypeError, ValueError):
            return False

    def own(data: Any) -> dict[str, Any]:
        """The defaults of an appliance: those of its kind go first. The kind itself was chosen, not changed."""
        kind = kind_defaults(data.get(CONF_KIND), "F" in str(rt.hass.config.units.temperature_unit))
        return {**DEFAULTS, **kind, CONF_KIND: None}

    parts = [(None, rt.entry.options, DEFAULTS), *((sid, sub.data, own(sub.data) if sub.subentry_type == "appliance" else DEFAULTS)
                                                   for sid, sub in rt.entry.subentries.items())]
    return [{"id": sid, "field": key, "value": value, "default": defaults[key]} for sid, data, defaults in parts
            for key, value in data.items() if defaults.get(key) is not None and value is not None and not same(value, defaults[key])]


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/settings_context", vol.Optional("entry_id"): str})
@websocket_api.require_admin
@callback
def ws_settings_context(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """What is set up, for the settings page: it shows only the fields that apply to it."""
    rt = _rt_or_error(hass, connection, msg)
    if rt is None:
        return
    connection.send_result(msg["id"], {
        "phases": rt.grid.phases, "fast": rt.grid_fast is not None,
        "export_mode": rt.conf.get(CONF_EXPORT_MODE, DEFAULTS[CONF_EXPORT_MODE]),
        "v2x": any(ch.v2x is not None for ch in rt.chargers.values()),
        "thermal": any(load.thermal for load in rt.loads.values()),
        # for its start page: which smart functions are on, per car or room too, and what can be measured
        "smart": {k: rt.conf.get(k, DEFAULTS.get(k)) for k in SMART_KEYS},
        "limits": [{"id": ch.subentry_id, "type": "ev_charger", "name": ch.name,
                    "value": float(ch.conf.get(CONF_EV_HARD_LIMIT) or 100)} for ch in rt.chargers.values()] + [
                   {"id": v.subentry_id, "type": "vehicle", "name": v.name, "value": v.hard_limit}
                   for v in rt.vehicles.values()],
        "thermals": [{"id": x.subentry_id, "name": x.name, "on": bool(x.conf.get(CONF_LEARN_THERMAL))}
                     for x in rt.loads.values() if x.thermal],
        "kinds": {sid: sub.data.get(CONF_KIND, DEFAULTS[CONF_KIND]) for sid, sub in rt.entry.subentries.items()
                  if sub.subentry_type == "appliance"},
        "defaults": DEFAULTS, "changed": _changed(rt),
        "tests": [*(["battery"] if rt.battery is not None else []), *(["solar"] if rt.conf.get(CONF_SOLAR_POWER) else []), *rt.chargers],
    })


COMMANDS = (
    ws_plan, ws_vehicles, ws_debug, ws_history_minutes, ws_report, ws_day, ws_decisions, ws_solar_day, ws_tech_log,
    ws_backtest, ws_trip_skip, ws_day_power, ws_battery_table, ws_response_test, ws_ev_notify, ws_notice_dismiss,
    ws_charger_trips, ws_trips_refresh, ws_surplus_order, ws_surplus_order_set, ws_grid_order, ws_grid_order_set,
    ws_settings_context, ws_ev_tag_people, ws_ev_notify_prefs,
)


@callback
def async_register(hass: HomeAssistant) -> None:
    for command in COMMANDS:
        websocket_api.async_register_command(hass, command)
