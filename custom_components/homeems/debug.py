"""The debug view: every sensor HomeEMS reads, what looks wrong, the control's settings and state, and a log.

Turned on with "Show the debug tab" (HomeEMS → Configure → Display). Then:

* every entity in the settings of the hub, the solar panels and each device is listed with its state, its value
  (in W / A where it is a power or a current), how long ago it reported, whether it is the calibrated ("slow") or
  the fast meter, and what looks wrong: missing, unavailable, not a number, a unit HomeEMS cannot convert, no report
  for a long time, a fast meter that does not agree with its calibrated meter, or a sensor check that failed;
* the measured values are summed into the flow of energy (grid, solar, battery, house, devices): a house that
  comes out below zero means the meters do not add up (a sign or a missing meter);
* the control: the battery's decision, controller settings and state, the chargers' limits and state, the grid;
* a log: the log records of HomeEMS (as far as the logger level lets them through) and the changes HomeEMS
  noticed itself (decisions, sensors going away and coming back, checks, plans).
"""

from __future__ import annotations

from collections import deque
from dataclasses import fields, is_dataclass
import logging
import os
import time
import traceback
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN

from .adapters import _CURRENT, _POWER, as_float, reported_at, state_value
from .const import (
    CONF_BATTERY_FAST_POWER, CONF_BATTERY_POWER, CONF_GRID_FAST_POWER, CONF_GRID_POWER, CONF_PHASE_CURRENTS,
    CONF_PHASE_CURRENTS_FAST, CONF_SOLAR_FAST_POWER, CONF_SOLAR_POWER,
)

if TYPE_CHECKING:
    from .runtime import HomeEMSRuntime

LOGGER_NAME = __name__.rsplit(".", 1)[0]  # custom_components.homeems
LOG_MAX = 400
FAST_STALE_S = 30.0  # a fast meter that has not reported for this long is not fast
SLOW_STALE_S = 900.0
BALANCE_W = 150.0  # the house may come out this far below zero before the meters "do not add up"
MISMATCH_W = 150.0
MISMATCH_SHARE = 0.25
TICK_S = 2.0

# keys that hold entities but say nothing about power (shown, never judged on their value)
_SOLAR_KEYS = (CONF_SOLAR_POWER, CONF_SOLAR_FAST_POWER)
_HUB_KEYS = (CONF_GRID_POWER, CONF_GRID_FAST_POWER)


def _num(v: Any, digits: int = 3) -> Any:
    if isinstance(v, float):
        return round(v, digits) if v == v and v not in (float("inf"), float("-inf")) else None
    return v


def plain(obj: Any, depth: int = 0) -> Any:
    """A dataclass, dict or list as plain JSON values (floats rounded); anything else as text."""
    if depth > 4:
        return None
    if obj is None or isinstance(obj, bool | int | str):
        return obj
    if isinstance(obj, float):
        return _num(obj)
    if is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: plain(getattr(obj, f.name, None), depth + 1) for f in fields(obj) if not f.name.startswith("_")}
    if isinstance(obj, dict):
        return {str(k): plain(v, depth + 1) for k, v in obj.items()}
    if isinstance(obj, list | tuple | set | deque):
        return [plain(v, depth + 1) for v in list(obj)[:50]]
    return str(obj)


class LogBuffer(logging.Handler):
    """Keeps the last log records of HomeEMS."""

    def __init__(self, sink: deque) -> None:
        super().__init__(logging.DEBUG)
        self.sink = sink

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.getMessage()
            where = None
            if record.exc_info and record.exc_info[1] is not None:
                msg += f" — {type(record.exc_info[1]).__name__}: {record.exc_info[1]}"
                where = [f"{os.path.basename(f.filename)}:{f.lineno} {f.name}" for f in traceback.extract_tb(record.exc_info[2])[-4:]]
            self.sink.append({"t": record.created, "level": record.levelname.lower(),
                              "src": record.name.removeprefix(LOGGER_NAME).lstrip(".") or "homeems", "msg": msg[:1000], **({"where": where} if where else {})})
        except Exception:  # noqa: BLE001 - logging must never fail
            self.handleError(record)


class DebugMonitor:
    """Collects the debug view of one HomeEMS entry."""

    def __init__(self, rt: HomeEMSRuntime) -> None:
        self.rt = rt
        self.log: deque = deque(maxlen=LOG_MAX)
        self.handler: LogBuffer | None = None
        self._prev: dict[str, Any] = {}
        self._tick_t = 0.0

    # ------------------------------------------------------------- lifecycle
    def start(self) -> None:
        self.handler = LogBuffer(self.log)
        logging.getLogger(LOGGER_NAME).addHandler(self.handler)
        self.note("info", "homeems", "Debug view on")

    def stop(self) -> None:
        if self.handler is not None:
            logging.getLogger(LOGGER_NAME).removeHandler(self.handler)
            self.handler = None

    def note(self, level: str, src: str, msg: str, t: float | None = None) -> None:
        self.log.append({"t": t or time.time(), "level": level, "src": src, "msg": msg, "event": True})

    # ------------------------------------------------------------- changes HomeEMS notices itself
    def tick(self, now: float) -> None:
        if now - self._tick_t < TICK_S:
            return
        self._tick_t = now
        rt = self.rt
        watch: dict[str, tuple[str, str, Any]] = {  # key -> (source, label, value)
            "status": ("homeems", "Status", rt.status),
            "active": ("homeems", "Control", "on" if rt.active else "off (shadow)"),
            "plan": ("plan", "Plan", "valid" if rt.plan is not None and rt.plan.valid
                     else f"not valid ({rt.plan_error or (rt.plan.reason if rt.plan is not None else 'none')})"),
        }
        bat = rt.battery
        if bat is not None:
            d = bat.decision
            watch["bat_mode"] = (bat.name, "Mode", bat.mode)
            watch["bat_decision"] = (bat.name, "Decision", f"{d.kind} · {d.reason}" if d is not None else None)
        for ch in rt.chargers.values():
            watch[f"ch_{ch.subentry_id}"] = (ch.name, "Charger", f"{ch.reason} · {'charging' if ch.current_a > 0 else 'not charging'}")
        for row in self.sensors(now):
            if row["entity"]:
                bad = [i["code"] for i in row["issues"] if i["code"] in ("missing", "unavailable", "not_number")]
                watch[f"s_{row['entity']}"] = (row["device"], row["entity"], bad[0] if bad else "ok")
        for c in rt.sensor_checks():
            watch[f"c_{c['check']}_{c.get('entity')}"] = (c.get("name") or "homeems", f"Check {c['check']}", c.get("state"))
        for key, (src, label, value) in watch.items():
            if key in self._prev and self._prev[key] != value:
                level = "warning" if key.startswith(("s_", "c_")) and value not in ("ok", None) else "info"
                self.note(level, src, f"{label}: {self._prev[key]} → {value}", now)
            self._prev[key] = value

    # ------------------------------------------------------------- sensors
    def _batteries(self) -> list[str]:
        """The device ids of the home batteries: "battery", and of the others their own."""
        fleet = self.rt.fleet
        return ["battery", *(m.subentry_id for m in fleet.members[1:])] if fleet is not None else ["battery"]

    def _entities(self) -> list[tuple[str, str, str, str]]:
        """(device id, device name, settings key, entity) for every entity in the settings."""
        rt = self.rt
        out: list[tuple[str, str, str, str]] = []

        def add(dev: str, name: str, conf: dict, only: tuple[str, ...] | None = None) -> None:
            for key, val in conf.items():
                if only is not None and key not in only:
                    continue
                if isinstance(val, str) and key.endswith("_entity") and "." in val:
                    out.append((dev, name, key, val))
                elif isinstance(val, list | tuple) and key.endswith("_entities"):
                    for k, v in enumerate(val):
                        if isinstance(v, str) and "." in v:
                            out.append((dev, name, f"{key}[{k + 1}]", v))

        add("grid", "grid", rt.conf, (*_HUB_KEYS, CONF_PHASE_CURRENTS, CONF_PHASE_CURRENTS_FAST))
        add("solar", "solar", rt.conf, _SOLAR_KEYS + ("pv_limit_entity",))
        if rt.fleet is not None:  # the whole has no sensors of its own
            for dev, m in zip(self._batteries(), rt.fleet.members):
                add(dev, m.name, m.conf)
        elif rt.battery is not None:
            add("battery", rt.battery.name, rt.battery.conf)
        for group in (rt.chargers, rt.appliances, rt.loads, rt.monitors, rt.hybrids):
            for sid, x in group.items():
                add(sid, x.name, x.conf)
        return out

    @staticmethod
    def _kind(key: str) -> tuple[str, str | None]:
        """(meter: "slow", "fast" or "other", what it measures: "power", "current" or None)."""
        k = key.split("[")[0]
        what = "power" if "power" in k and "limit" not in k else "current" if "current" in k and k != "current_entity" else None
        if what is None:
            return "other", None
        return ("fast" if "fast" in k else "slow"), what

    def _channel(self, dev: str):
        rt = self.rt
        if dev == "grid":
            return rt.grid_channel
        if dev == "solar":
            return rt.solar_channel
        if dev == "battery" and rt.battery is not None:
            return rt.battery.adapter.channel
        return None

    def sensors(self, now: float) -> list[dict]:
        rt = self.rt
        checks = {c.get("entity"): c for c in rt.sensor_checks() if c.get("entity")}
        rows = []
        for dev, name, key, ent in self._entities():
            st = rt.hass.states.get(ent)
            meter, what = self._kind(key)
            issues: list[dict] = []
            value = None
            unit = str(st.attributes.get("unit_of_measurement") or "") if st is not None else ""
            age = None
            if st is None:
                issues.append({"code": "missing", "sev": "error"})
            elif st.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                issues.append({"code": "unavailable", "sev": "error"})
            else:
                rep = reported_at(st)
                age = now - rep if rep is not None else None
                if what is not None:
                    value = state_value(st, what)
                    if as_float(st.state) is None:
                        issues.append({"code": "not_number", "sev": "error"})
                    elif unit and unit not in (_POWER if what == "power" else _CURRENT) and \
                            unit.lower() not in {u.lower() for u in (_POWER if what == "power" else _CURRENT)}:
                        issues.append({"code": "unit", "sev": "error", "unit": unit})
                    limit = FAST_STALE_S if meter == "fast" else SLOW_STALE_S
                    if age is not None and age > limit:
                        issues.append({"code": "stale", "sev": "warn", "age": round(age)})
                else:
                    value = as_float(st.state)
            if dev == "grid" and key == CONF_GRID_POWER and st is not None and not rt.grid_channel.fresh(now):
                issues.append({"code": "grid_stale", "sev": "error"})
            chk = checks.get(ent)
            if chk is not None and chk.get("state") not in (None, "ok"):
                issues.append({"code": "check", "sev": "error", "check": chk["check"], "state": chk["state"],
                               **{k: _num(v) for k, v in chk.items() if k not in ("check", "name", "entity", "state")}})
            rows.append({"device": dev, "name": name, "key": key, "entity": ent, "meter": meter, "measures": what,
                         "state": st.state if st is not None else None, "unit": unit, "value": _num(value, 1),
                         "age_s": _num(age, 1), "friendly": st.name if st is not None else None, "issues": issues})
        # a fast meter that does not follow its calibrated meter
        for dev in ("grid", "solar", "battery"):
            ch = self._channel(dev)
            if ch is None or ch.fast is None:
                continue
            last = ch.accurate.last()
            if last is None or not ch.fast.fresh(now):
                continue
            fast_then = ch.fast.at(last.t - ch.accurate.delay)
            if fast_then is None:
                continue
            diff = fast_then - last.value
            if abs(diff) > max(MISMATCH_W, MISMATCH_SHARE * max(abs(last.value), abs(fast_then))):
                for row in rows:
                    if row["device"] == dev and row["meter"] == "fast" and row["measures"] == "power":
                        row["issues"].append({"code": "mismatch", "sev": "warn", "slow": round(last.value),
                                              "fast": round(fast_then), "diff": round(diff)})
        return rows

    # ------------------------------------------------------------- the flow
    def nodes(self, now: float, rows: list[dict]) -> dict:
        rt = self.rt
        live = rt.live_power()

        def meters(dev: str) -> dict:
            ch = self._channel(dev)
            out: dict[str, Any] = {"value": None, "slow": None, "fast": None}
            if ch is not None:
                out["value"] = _num(ch.value(now), 0)
                out["slow"] = _num(ch.accurate_value(), 0)
                last = ch.fast.last() if ch.fast is not None else None
                out["fast"] = _num(last.value, 0) if last is not None else None
            return out

        def issues(*devs: str) -> list[dict]:
            return [{"entity": r["entity"], **i} for r in rows if r["device"] in devs for i in r["issues"]]

        out: dict[str, Any] = {"grid": {**meters("grid"), "issues": issues("grid")}}
        if rt.conf.get(CONF_SOLAR_POWER):
            sol = meters("solar")
            if sol["value"] is None:
                sol["value"] = _num(rt.solar_w(), 0)
                sol["slow"] = sol["value"]
            out["solar"] = {**sol, "issues": issues("solar")}
        bat = rt.battery
        if bat is not None:
            r = bat.adapter.reading()
            b = meters("battery")
            if b["value"] is None:
                b["value"] = _num(r.power_w, 0)
                b["slow"] = _num(bat.adapter.raw_power(), 0)
            out["battery"] = {**b, "soc": _num(r.soc, 1), "name": bat.name, "setpoint": _num(bat.setpoint_w, 0),
                              "has_fast": bool(bat.conf.get(CONF_BATTERY_FAST_POWER)),
                              "has_power": bool(bat.conf.get(CONF_BATTERY_POWER)), "issues": issues(*self._batteries())}
        devs = []
        for group, kind in ((rt.chargers, "charger"), (rt.appliances, "appliance"), (rt.loads, "load")):
            for sid, x in group.items():
                devs.append({"id": sid, "name": x.name, "kind": kind, "value": _num(x.adapter.power_w(), 0), "issues": issues(sid)})
        for sid, m in rt.monitors.items():
            devs.append({"id": sid, "name": m.name, "kind": "monitor", "value": _num(rt.monitor_power(m), 0), "issues": issues(sid)})
        out["devices"] = devs
        # the house as the rest of the sum: below zero, the meters do not add up
        g, s, b = live.get("grid_w"), live.get("solar_w"), live.get("battery_w")
        house_raw = None if g is None else g + (s or 0.0) - (b or 0.0) - (live.get("ev_w", 0.0) - live.get("ev_in_house_w", 0.0)) \
            + live.get("ev_given_w", 0.0) - live.get("devices_w", 0.0)
        house_issues = []
        if house_raw is not None and house_raw < -BALANCE_W:
            house_issues.append({"code": "balance", "sev": "warn", "house": round(house_raw)})
        measured = sum(max(0.0, d["value"] or 0.0) for d in devs if d["kind"] == "monitor")
        if house_raw is not None and measured > max(0.0, house_raw) + BALANCE_W:
            house_issues.append({"code": "monitors_exceed", "sev": "warn", "monitors": round(measured),
                                 "house": round(max(0.0, house_raw))})
        out["house"] = {"value": _num(live.get("house_w"), 0), "raw": _num(house_raw, 0), "issues": house_issues}
        return out

    # ------------------------------------------------------------- the control
    def control(self, now: float) -> dict:
        rt = self.rt
        out: dict[str, Any] = {
            "homeems": {"status": rt.status, "active": rt.active, "import_price": _num(rt.import_price, 4),
                        "export_price": _num(rt.export_price, 4), "self_tuning": rt.self_tuning},
            "grid": {"max_import_w": _num(rt.grid.max_import_w, 0), "max_export_w": _num(rt.grid.max_export_w, 0),
                     "free_current_a": _num(rt.free_current_a, 2), "phases_measured": getattr(rt, "phases_measured", None),
                     "phase_currents_a": [_num(c.value(now), 2) for c in rt.phase_channels],
                     "accurate_delay_s": rt.grid_accurate.delay,
                     "fast_delay_s": rt.grid_fast.delay if rt.grid_fast is not None else None,
                     "connection": plain(rt.grid)},
        }
        plan = rt.plan
        out["plan"] = {"valid": plan.valid if plan is not None else None, "reason": plan.reason if plan is not None else None,
                       "error": rt.plan_error, "created": plan.created if plan is not None else None,
                       "horizon_end": plan.horizon_end if plan is not None else None,
                       "slots": len(plan.slots) if plan is not None else 0,
                       "cost": _num(plan.energy_cost, 2) if plan is not None else None}
        bat = rt.battery
        if bat is not None:
            out["battery"] = {
                "name": bat.name, "mode": bat.mode, "setpoint_w": _num(bat.setpoint_w, 0), "want_w": _num(bat.want_w, 0),
                "trading": bat.trading, "decision": plain(bat.decision), "reading": plain(bat.adapter.reading()),
                "pi_config": plain(bat.pi.config), "pi_state": plain(bat.pi.state),
                "tuner": (rt.tuning_info().get("battery") or {}),
                "guard": plain(bat.guard) if bat.guard is not None else None,
            }
        out["chargers"] = [{
            "name": ch.name, "mode": ch.mode, "reason": ch.reason, "connected": ch.connected, "paused": ch.paused,
            "wanted_a": _num(ch.wanted_a, 2), "current_a": _num(ch.current_a, 2), "power_w": _num(ch.adapter.power_w(), 0),
            "ratio": _num(ch.power_ratio.value, 3), "limits": plain(ch.controller.limits),
            "controller": plain(ch.controller.config), "target_soc": ch.target_soc,
        } for ch in rt.chargers.values()]
        return out

    def payload(self) -> dict:
        now = time.time()
        rows = self.sensors(now)
        nodes = self.nodes(now, rows)
        return {
            "now": now, "nodes": nodes, "sensors": rows, "checks": self.rt.sensor_checks(),
            "control": self.control(now), "log": list(self.log)[::-1], "meters": self.rt.autoconf_info(),
            "logger_level": logging.getLevelName(logging.getLogger(LOGGER_NAME).getEffectiveLevel()).lower(),
        }
