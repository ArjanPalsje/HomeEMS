"""WebSocket API for the bundled cards: the whole plan in one message.

``{"type": "homeems/plan", "entry_id": "..."}`` (entry_id optional: the first
HomeEMS entry). Times are epoch milliseconds, powers W, prices per kWh.
"""

from __future__ import annotations

import time
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .const import CONF_EV_CAPACITY_KWH, DOMAIN
from .runtime import HomeEMSRuntime, next_occurrence


def _ms(ts: float | None) -> int | None:
    return int(ts * 1000) if ts else None


def _r(value: float | None, digits: int = 0) -> float | None:
    return None if value is None else round(value, digits)


def plan_payload(rt: HomeEMSRuntime) -> dict[str, Any]:
    from homeassistant.util import dt as dt_util

    now = time.time()
    plan = rt.plan
    bat_plan = plan.battery if plan and plan.battery and plan.battery.valid else None
    disp = {d.start: d for d in (bat_plan.dispatch if bat_plan else [])}
    slots = []
    for s in plan.slots if plan else []:
        d = disp.get(s.start)
        slots.append({
            "s": _ms(s.start), "e": _ms(s.end),
            "ip": _r(s.import_price, 5), "ep": _r(s.export_price, 5),
            "house": _r(s.loads.get("house", 0.0)), "solar": _r(s.solar_w),
            "loads": {k: _r(v) for k, v in s.loads.items() if k != "house" and v > 0.5},
            "bat": _r(d.battery_w) if d else None, "grid": _r(d.grid_w) if d else None,
            "soc": _r(d.soc, 1) if d else None, "action": d.action if d else None,
        })

    battery = None
    if rt.battery is not None:
        b = rt.battery
        r = b.adapter.reading()
        battery = {
            "id": b.subentry_id, "name": b.name, "mode": b.mode, "soc": _r(r.soc, 1),
            "capacity_kwh": _r(r.capacity_kwh, 2), "min_soc": r.min_soc, "max_soc": r.max_soc,
            "power_w": _r(r.power_w), "setpoint_w": _r(b.setpoint_w),
            "reason": b.decision.reason if b.decision else None,
            "charge_cost": _r(b.ledger.average, 4),
            "cost": _r(bat_plan.cost, 2) if bat_plan else None,
            "cost_without": _r(bat_plan.cost_without_battery, 2) if bat_plan else None,
            "windows": [{"s": _ms(w["start"]), "e": _ms(w["end"]), "kwh": _r(w["energy_kwh"], 2)}
                        for w in (bat_plan.charge_windows() if bat_plan else [])],
        }

    chargers = []
    for ch in rt.chargers.values():
        departure = next_occurrence(ch.departure, dt_util.now()).timestamp()
        chargers.append({
            "id": ch.subentry_id, "name": ch.name, "mode": ch.mode, "connected": ch.connected,
            "soc": _r(ch.soc.soc, 1), "soc_estimated": bool(ch.soc.estimated),
            "target_soc": ch.target_soc, "min_soc": ch.min_soc, "departure": _ms(departure),
            "capacity_kwh": ch.conf.get(CONF_EV_CAPACITY_KWH),
            "current_a": _r(ch.current_a, 1), "wanted_a": _r(ch.wanted_a, 1), "reason": ch.reason,
            "power_w": _r(ch.adapter.power_w()), "needed_kwh": _r(ch.energy_needed_kwh(), 2),
            "planned_kwh": _r(ch.planned_kwh, 2), "shortfall_kwh": _r(ch.shortfall_kwh, 2),
            "next_start": _ms(ch.next_start),
        })

    appliances = []
    for app in rt.appliances.values():
        job = app.job
        prof = app.profile()
        appliances.append({
            "id": app.subentry_id, "name": app.name, "status": app.status,
            "planned_start": _ms(job.planned_start) if job else None,
            "finish_by": _ms(job.finish_by) if job else None,
            "duration_s": job.duration_s if job else prof.duration_s,
            "energy_kwh": _r(job.energy_kwh if job else prof.energy_kwh, 2),
            "planned_cost": _r(job.planned_cost, 3) if job else None,
            "cost_if_now": _r(job.cost_if_now, 3) if job else None,
            "started": _ms(job.started_t) if job else None,
            "message": job.message if job else None,
        })

    return {
        "entry_id": rt.entry.entry_id, "title": rt.entry.title, "now": _ms(now),
        "currency": rt.hass.config.currency, "status": rt.status, "active": rt.active,
        "valid": bool(plan and plan.valid), "reason": (plan.reason if plan else None) or rt.plan_error,
        "created": _ms(plan.created) if plan else None, "horizon_end": _ms(plan.horizon_end) if plan else None,
        "import_price": _r(rt.import_price, 5), "export_price": _r(rt.export_price, 5),
        "grid_w": _r(rt.grid_w), "free_current_a": _r(rt.free_current_a, 1),
        "max_import_w": _r(rt.grid.max_import_w), "savings_total": _r(rt.savings_total, 2),
        "battery": battery, "chargers": chargers, "appliances": appliances, "slots": slots,
    }


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/plan", vol.Optional("entry_id"): str})
@callback
def ws_plan(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if msg.get("entry_id"):
        entries = [e for e in entries if e.entry_id == msg["entry_id"]]
    if not entries:
        connection.send_error(msg["id"], "not_found", "No loaded HomeEMS entry")
        return
    connection.send_result(msg["id"], plan_payload(entries[0].runtime_data))


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_plan)
