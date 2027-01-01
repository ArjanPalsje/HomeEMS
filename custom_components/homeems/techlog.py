"""The technical log: everything HomeEMS measures, decides and sends, kept in a file per day.

Turned on with "Keep a technical log" (HomeEMS → Configure → Messages and looking back). The files are in
``<configuration folder>/homeems/logs`` and can be downloaded on that same page. What is in them is explained at the
top of each file (``core/logfiles.py``).

To keep it small, measurements are written when they changed enough to matter and otherwise once a minute; decisions,
commands and messages always are. Lines are collected and written every half minute, off the event loop.

It must be enough to find a fault in an installation nobody here has seen: how every entity in use looks (its attributes
and their form), the integration and device behind it, what else that device shows, what others do with it, the messages
of those integrations and what each plan was made from (see ``logfacts.py``).

Personal data stays out: devices go by a code (battery, charger1) instead of their name, settings pass the filter of
the diagnostics, and of a sensor that holds something personal (a card, a calendar) only whether it has a value.
"""

from __future__ import annotations

import asyncio
from collections import deque
from datetime import timedelta
from functools import partial
import logging
import platform
import re
import time
from typing import TYPE_CHECKING, Any

from homeassistant.const import ATTR_DOMAIN, ATTR_SERVICE, ATTR_SERVICE_DATA, EVENT_CALL_SERVICE
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, __version__ as HA_VERSION
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from . import logfacts
from .adapters import CALL_WATCHERS, OWN_CALL, as_float, state_value
from .adapters.charger import CHARGING_W
from .adapters.sources import price_entity_ids
from .const import CONF_CHARGER_POWER, CONF_CONTROL_INTERVAL_S, CONF_ENABLE_ENTITY, CONF_KIND, CONF_TECH_LOG_DAYS, DEFAULTS, DOMAIN, VERSION
from .core.logfiles import LogFolder, line
from .debug import LOGGER_NAME, DebugMonitor, LogBuffer, plain

if TYPE_CHECKING:
    from .parts.common import ChargerRuntime
    from .runtime import HomeEMSRuntime

_LOGGER = logging.getLogger(__name__)

WRITE_S = 30.0
MAX_WAITING = 50_000  # lines kept while the disk takes none
MINUTE_S = 60.0
GAP_S = 5.0
CHECK_S = 10.0
STEP_W = 50.0  # a step is written when a power moved this much
STEP_A = 0.5

_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+", re.I)
_MAIL = re.compile(r"\S+@\S+\.\S+")
_IP = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
_MAC = re.compile(r"\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b", re.I)
_SECRET = re.compile(r"\b(?=[0-9a-f]*\d)[0-9a-f]{24,}\b|\beyJ[\w.-]{20,}", re.I)
_PLACE = re.compile(r"-?\d{1,3}\.\d{4,}\s*[,;/ ]\s*-?\d{1,3}\.\d{4,}")
RELATED_PER_DAY = 1000  # changes of one entity of a device: one that changes all the time tells nothing
REPEAT_S = 60.0  # the same message again within this time is counted, not written
_PRESENCE = {"tag"}  # private keys of which it matters whether there is a value


def log_folder(hass: HomeAssistant, conf: dict) -> LogFolder:
    days = as_float(conf.get(CONF_TECH_LOG_DAYS)) or DEFAULTS[CONF_TECH_LOG_DAYS]
    return LogFolder(hass.config.path("homeems", "logs"), int(days))


def _r(v: Any, digits: int = 0) -> Any:
    return None if v is None else round(v, digits) if digits else round(v)


class TechLog:
    def __init__(self, rt: HomeEMSRuntime, folder: LogFolder) -> None:
        self.rt = rt
        self.hass = rt.hass
        self.folder = folder
        self.lines: deque[tuple[float, str, str, Any]] = deque(maxlen=MAX_WAITING)
        self._records: deque[dict] = deque(maxlen=2000)  # filled by the log handler, from any thread
        self._handler: LogBuffer | None = None
        self._unsubs: list[CALLBACK_TYPE] = []
        self._writing = asyncio.Lock()
        self._headed: str | None = None  # the day whose file has the settings in it
        self._write_failed = False
        self._step: dict[str, Any] = {}
        self._step_t = 0.0
        self._last_t = 0.0
        self._gap_s = max(GAP_S, 3 * (as_float(rt.conf.get(CONF_CONTROL_INTERVAL_S)) or 1.0))
        self._check_t = 0.0
        self._facts: dict[str, dict] = {}
        self._checks: dict[str, Any] = {}
        self._sessions: dict[str, dict[str, Any]] = {}  # per charger: how it was, and since when
        self._plan: Any = None
        self._plan_slots: Any = None
        self.codes = self._make_codes()
        self._names = sorted(((n, c) for n, c in self._make_names() if len(n) > 2), key=lambda x: -len(x[0]))
        # entity -> [(device code, settings key, what it measures)]; and what was last written of it
        self._entities: dict[str, list[tuple[str, str, str | None]]] = {}
        self._shown: dict[str, tuple[Any, float]] = {}
        self._find_entities()
        self._forms: dict[str, tuple | None] = {}
        self._related: dict[str, str] = {}  # entity -> the device it is of: what else the devices in use show
        self._related_n: dict[str, int] = {}
        self._others: list[tuple[logging.Logger, LogBuffer]] = []  # the integrations' loggers listened to
        self._said: dict[tuple[str, str], list[float]] = {}  # message -> [when written, how often since]
        self._entries: dict[str, Any] = {}

    # ------------------------------------------------------------- who is who, without names
    def _make_codes(self) -> dict[str, str]:
        short = {"ev_charger": "charger", "vehicle": "car", "appliance": "device"}
        out: dict[str, str] = {}
        count: dict[str, int] = {}
        for sid, sub in self.rt.entry.subentries.items():
            kind = short.get(sub.subentry_type, sub.subentry_type)
            count[kind] = count.get(kind, 0) + 1
            out[sid] = kind if kind in ("battery", "solar") and count[kind] == 1 else f"{kind}{count[kind]}"
        return out

    def _make_names(self) -> list[tuple[str, str]]:
        out = []
        for sid, sub in self.rt.entry.subentries.items():
            out += [(str(n), self.codes[sid]) for n in {sub.title, sub.data.get("name")} if n]
        return out

    def code(self, dev: str) -> str:
        return self.codes.get(dev, dev)

    def text(self, msg: str) -> str:
        """A message without the names of devices, web addresses and mail addresses."""
        msg = _MAIL.sub("<mail>", _URL.sub("<url>", msg))
        for pattern, put in ((_MAC, "<mac>"), (_PLACE, "<place>"), (_IP, "<ip>"), (_SECRET, "<key>")):
            msg = pattern.sub(put, msg)
        for name, code in self._names:
            msg = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", code, msg)
        return msg

    def _find_entities(self) -> None:
        from .diagnostics import PEOPLE_DOMAINS, _private  # noqa: PLC0415 - it imports the package

        def add(dev: str, key: str, ent: str, what: str | None) -> None:
            if ent.split(".", 1)[0] in PEOPLE_DOMAINS:
                return
            if _private(key):
                if not _PRESENCE & set(key.split("_")):
                    return
                what = "presence"
            rows = self._entities.setdefault(ent, [])
            if (dev, key, what) not in rows:
                rows.append((dev, key, what))

        for dev, _name, key, ent in DebugMonitor(self.rt)._entities():  # noqa: SLF001 - the list of the debug view
            add(self.code(dev), key, ent, DebugMonitor._kind(key)[1])  # noqa: SLF001
        for v in self.rt.vehicles.values():
            for key, ent in v.conf.items():
                if isinstance(ent, str) and key.endswith("_entity") and "." in ent:
                    add(self.code(v.subentry_id), key, ent, None)
        for ent in price_entity_ids(self.rt.conf):
            add("price", "price", ent, None)

    # ------------------------------------------------------------- lifecycle
    def start(self) -> None:
        self._handler = LogBuffer(self._records)
        logging.getLogger(LOGGER_NAME).addHandler(self._handler)
        CALL_WATCHERS.add(self._sent)
        now = time.time()
        self.add("start", "homeems", self._about("start"), now)
        self._headed = self._day(now)
        self._about_entities(now)
        for ent in self._entities:
            self._state(ent, self.hass.states.get(ent), now)
        if self._entities:
            self._unsubs.append(async_track_state_change_event(self.hass, list(self._entities), self._on_state))
        self._unsubs.append(self.hass.bus.async_listen(EVENT_CALL_SERVICE, self._on_call))
        if not self.hass.is_running:
            self._unsubs.append(async_at_started(self.hass, self._on_started))
        else:
            self._watch_devices(now)
        self._unsubs.append(async_track_time_interval(self.hass, self.async_write, timedelta(seconds=WRITE_S)))

    async def async_stop(self) -> None:
        if self._handler is None:
            return
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        for log, handler in self._others:
            log.removeHandler(handler)
        self._others.clear()
        self.add("stop", "homeems", {})
        CALL_WATCHERS.discard(self._sent)
        logging.getLogger(LOGGER_NAME).removeHandler(self._handler)
        self._handler = None
        await self.async_write()

    def add(self, kind: str, dev: str, data: Any, t: float | None = None) -> None:
        self.lines.append((time.time() if t is None else t, kind, dev, data))

    @staticmethod
    def _day(t: float) -> str:
        return dt_util.as_local(dt_util.utc_from_timestamp(t)).date().isoformat()

    async def async_write(self, _now: Any = None) -> None:
        """What was collected goes into the files, in the order it happened."""
        async with self._writing:
            while self._records:
                r = self._records.popleft()
                self._message(r)
            rows = sorted(self.lines, key=lambda x: x[0])
            self.lines.clear()
            if not rows:
                return
            tz = dt_util.get_default_time_zone()
            days: dict[str, list[tuple[float, str, str, Any]]] = {}
            for row in rows:
                day = self._day(row[0])
                if self._headed is not None and day > self._headed:  # a new file starts with the settings as well
                    self._headed = day
                    days.setdefault(day, []).append((row[0], "start", "homeems", self._about("day")))
                    self._related_n.clear()
                    days[day] += [(row[0], "entity", d, x) for d, x in self._entity_rows()]
                days.setdefault(day, []).append(row)
            today = self._day(time.time())
            written: set[str] = set()

            def job() -> None:
                for day, items in days.items():
                    self.folder.write(day, [(kind, line(t, kind, dev, data, tz)) for t, kind, dev, data in items])
                    written.add(day)
                self.folder.tidy(today)

            try:
                await self.hass.async_add_executor_job(job)
                self._write_failed = False
            except OSError as err:
                if not self._write_failed:  # once, not every half minute
                    self._write_failed = True
                    _LOGGER.warning("The technical log could not be written: %s", err)
                # what is not in a file goes back in front; when it does not all fit, the oldest are lost
                lost = [row for day, items in days.items() if day not in written for row in items]
                room = MAX_WAITING - len(self.lines)
                self.lines.extendleft(reversed(lost[max(0, len(lost) - room):]))

    # ------------------------------------------------------------- the settings
    def _about(self, why: str) -> dict:
        rt, cfg = self.rt, self.hass.config
        settings = partial(logfacts.settings, clean=self.text)
        devices = {}
        for sid, sub in rt.entry.subentries.items():
            devices[self.codes[sid]] = {"type": sub.subentry_type, "kind": sub.data.get(CONF_KIND), "settings": settings(dict(sub.data))}
        chargers = {self.code(c.subentry_id): {
            "phases": c.phases, "min_a": c.controller.limits.min_current_a, "max_a": c.controller.limits.max_current_a,
            "device_max_a": c.device_max_a, "ratio": _r(c.power_ratio.value, 3), "response_s": _r(c.controller.config.response_s, 1),
            "start_lag_s": _r(c.start_lag_s, 1)} for c in rt.chargers.values()}
        return {"why": why, "version": VERSION, "home_assistant": HA_VERSION, "ha_state": self.hass.state.value,
                "python": platform.python_version(), "system": f"{platform.system()} {platform.machine()}",
                "time_zone": str(cfg.time_zone), "language": cfg.language, "currency": cfg.currency,
                "temperature_unit": str(cfg.units.temperature_unit), "active": rt.active,
                "settings": settings(dict(rt.entry.options)), "devices": devices,
                # what counts for a setting that is not in the lists above
                "defaults": settings({k: v for k, v in DEFAULTS.items() if k not in rt.entry.options}),
                "learned": self._learned(), "chargers": chargers,
                "integrations": logfacts.integrations(self.hass, self._entities),
                "sensors": {ent: [f"{dev}.{key}" for dev, key, _ in rows] for ent, rows in self._entities.items()}}

    def _learned(self) -> Any:
        from .diagnostics import _STORED_KEEP, redact  # noqa: PLC0415

        try:
            stored = self.rt._data()  # noqa: SLF001
        except Exception:  # noqa: BLE001 - the rest of the log goes on
            return None
        return plain(redact({k: stored[k] for k in _STORED_KEEP if k in stored}))

    def _entity_rows(self) -> list[tuple[str, dict]]:
        out = []
        for ent, rows in self._entities.items():
            private = any(what == "presence" for _, _, what in rows)
            self._forms[ent] = logfacts.form(self.hass.states.get(ent))
            out.append((rows[0][0], {**logfacts.entity(self.hass, ent, self.text, private), "used_as": [f"{d}.{k}" for d, k, _ in rows]}))
        return out

    def _about_entities(self, now: float) -> None:
        for dev, row in self._entity_rows():
            self.add("entity", dev, row, now)

    @callback
    def _on_started(self, _hass: HomeAssistant) -> None:
        now = time.time()
        self.add("log", "homeassistant", {"level": "info", "msg": "Home Assistant started"}, now)
        self._watch_devices(now)

    def _watch_devices(self, now: float) -> None:
        """Once everything is loaded: what else the devices in use show, and the messages of their integrations."""
        used: dict[str, list[str]] = {}
        for ent, rows in self._entities.items():
            dev = rows[0][0]
            if not dev.startswith("car"):  # a car has much of its own that is nobody's business
                used.setdefault(dev, []).append(ent)
        for dev, ents in used.items():
            for ent in logfacts.related(self.hass, ents, [*self._entities, *self._related]):
                self._related[ent] = dev
        for dev in used:
            row = {ent: logfacts.related_state(self.hass.states.get(ent), self.text) for ent, d in self._related.items() if d == dev}
            if row:
                self.add("related", dev, row, now)
        if self._related:
            self._unsubs.append(async_track_state_change_event(self.hass, list(self._related), self._on_related))
        self._note_entries(now)
        for name, info in logfacts.integrations(self.hass, self._entities).items():
            if name == DOMAIN or not info.get("logger"):
                continue
            log, handler = logging.getLogger(info["logger"]), LogBuffer(self._records)
            handler.setLevel(logging.WARNING)
            log.addHandler(handler)
            self._others.append((log, handler))

    def _note_entries(self, now: float) -> None:
        """An integration whose connection fails, or that is being set up again."""
        states = {k: v["entries"] for k, v in logfacts.integrations(self.hass, self._entities).items() if v["entries"]}
        changed = {k: v for k, v in states.items() if self._entries.get(k) != v}
        if changed:
            self.add("related", "homeassistant", {"integrations": changed}, now)
        self._entries = states

    def _message(self, r: dict) -> None:
        msg = self.text(r["msg"])
        said = self._said.get((r["src"], msg))
        if said is not None and r["t"] - said[0] < REPEAT_S:
            said[1] += 1
            return
        row = {"level": r["level"], "msg": msg, **({"where": r["where"]} if r.get("where") else {}),
               **({"times_since": int(said[1])} if said is not None and said[1] else {})}
        if len(self._said) > 500:
            self._said.clear()
        self._said[(r["src"], msg)] = [r["t"], 0]
        self.add("log", r["src"], row, r["t"])

    # ------------------------------------------------------------- what Home Assistant tells
    @callback
    def _on_state(self, event: Event[EventStateChangedData]) -> None:
        ent, st, now = event.data["entity_id"], event.data["new_state"], time.time()
        self._state(ent, st, now)
        looks = logfacts.form(st)
        if looks is not None and looks != self._forms.get(ent):
            self._forms[ent] = looks
            rows = self._entities[ent]
            self.add("entity", rows[0][0], logfacts.entity(self.hass, ent, self.text, any(w == "presence" for _, _, w in rows)), now)

    @callback
    def _on_related(self, event: Event[EventStateChangedData]) -> None:
        ent, old, st = event.data["entity_id"], event.data["old_state"], event.data["new_state"]
        value = logfacts.related_state(st, self.text)
        if old is not None and logfacts.related_state(old, self.text) == value:
            return
        n = self._related_n[ent] = self._related_n.get(ent, 0) + 1
        if n > RELATED_PER_DAY:
            return
        row: dict[str, Any] = {ent: value, **self._by(st)}
        if n == RELATED_PER_DAY:
            row["note"] = "changes too often: no more of it today"
        self.add("related", self._related[ent], row)

    @staticmethod
    def _by(st: State | None) -> dict[str, bool]:
        """Who changed it, when it was not the device itself or HomeEMS."""
        if st is None:
            return {}
        return {"hand": True} if st.context.user_id is not None else {"automation": True} if st.context.parent_id is not None else {}

    @callback
    def _on_call(self, event: Event) -> None:
        """An action of somebody else (a person, an automation) on something HomeEMS uses or shows."""
        if OWN_CALL.get():
            return
        data = event.data.get(ATTR_SERVICE_DATA) or {}
        ents = data.get("entity_id")
        for ent in [ents] if isinstance(ents, str) else ents if isinstance(ents, (list, tuple, set)) else ():
            if ent in self._entities:
                dev, what = self._entities[ent][0][0], {"entity_id": ent}
            elif ent in self._related:
                dev, what = self._related[ent], {"entity_id": ent}
            elif (row := er.async_get(self.hass).async_get(ent)) is not None and row.platform == DOMAIN:
                # its own entities by what they are: their ids have the names of the devices in them
                dev, what = self.code(row.config_subentry_id or "homeems"), {"setting": row.translation_key or row.domain}
            else:
                continue
            by = "person" if event.context.user_id else "automation" if event.context.parent_id else "unknown"
            rest = {k: self._value(k, v) for k, v in data.items() if k != "entity_id"}
            self.add("other", dev, {"action": f"{event.data.get(ATTR_DOMAIN)}.{event.data.get(ATTR_SERVICE)}", **what, **rest, "by": by})

    def _value(self, key: str, v: Any) -> Any:
        from .diagnostics import REDACTED  # noqa: PLC0415

        if logfacts.hidden(key):
            return REDACTED
        return self.text(v)[:100] if isinstance(v, str) else logfacts.shape(v, key, self.text, private=logfacts.hidden)

    def _state(self, ent: str, st: State | None, now: float) -> None:
        for dev, key, what in self._entities[ent]:
            digits, least = 3, 0.0
            if st is None:
                value: Any = "missing"
            elif what == "presence":
                value = "no value" if st.state in ("", STATE_UNKNOWN, STATE_UNAVAILABLE, "null", "None") else "has a value"
                if st.state == STATE_UNAVAILABLE:
                    value = STATE_UNAVAILABLE
            else:
                value = state_value(st, what)
                if value is None:
                    value = self.text(st.state)[:60]
                elif what == "power":
                    digits, least = 0, max(25.0, 0.02 * abs(value))
                elif what == "current":
                    digits, least = 2, 0.3
                else:
                    least = 0.005 * abs(value)
            shown, t = self._shown.get(f"{ent} {dev} {key}", (None, 0.0))
            if value == shown:
                continue
            if isinstance(value, float) and isinstance(shown, float) and abs(value - shown) < least and now - t < MINUTE_S:
                continue
            self._shown[f"{ent} {dev} {key}"] = (value, now)
            row: dict[str, Any] = {key: round(value, digits) if isinstance(value, float) else value}
            self.add("state", dev, row | self._by(st), now)

    # ------------------------------------------------------------- what HomeEMS sends
    def _sent(self, hass: HomeAssistant, domain: str, service: str, data: dict, t: float, took: float, err: BaseException | None) -> None:
        if hass is not self.hass:
            return
        ent = data.get("entity_id")
        if isinstance(ent, list):
            ent = ent[0] if ent else None
        dev = next((d for d, _, _ in self._entities.get(ent or "", ())), "homeems")
        what = {k: self._value(k, v) for k, v in data.items()}
        row: dict[str, Any] = {"action": f"{domain}.{service}", **what, "ms": round(took * 1000)}
        if err is not None:
            row["error"] = self.text(f"{type(err).__name__}: {err}")[:300]
        self.add("sent", dev, row, t)

    # ------------------------------------------------------------- what HomeEMS works out
    def tick(self, now: float) -> None:
        """After every control step."""
        if self._last_t and now - self._last_t > self._gap_s:
            self.add("gap", "homeems", {"s": round(now - self._last_t, 1)}, now)
        self._last_t = now
        self._note_step(now)
        self._note_sessions(now)
        for dev, facts, extra in self._decisions(now):
            if self._facts.get(dev) != facts:
                before = self._facts.get(dev, {})
                changed = [k for k, v in facts.items() if before.get(k) != v] if before else []
                self._facts[dev] = facts
                self.add("decide", dev, {**facts, **extra, **({"changed": changed} if changed else {})}, now)
        if self.rt.plan is not self._plan:
            self._plan = self.rt.plan
            self._note_plan(now)
        if now - self._check_t >= CHECK_S:
            self._check_t = now
            if self._entries:
                self._note_entries(now)
            for c in self.rt.sensor_checks():
                key, state = f"{c['check']} {c.get('entity')}", c.get("state")
                if self._checks.get(key) != state:
                    self._checks[key] = state
                    self.add("check", "homeems", {k: plain(v) for k, v in c.items() if k != "name"}, now)

    def _note_step(self, now: float) -> None:
        rt = self.rt
        live = rt.live_power()
        row: dict[str, Any] = {"grid": _r(rt.grid_w), "solar": _r(live["solar_w"]), "house": _r(live["house_w"]),
                               "phases": [round(x, 1) for x in rt._phase_i]}  # noqa: SLF001
        if rt.battery is not None:
            bat, ch = rt.battery, rt.battery.adapter.channel
            row |= {"battery": _r(ch.value(now) if ch is not None else bat.adapter.reading().power_w), "sp": _r(bat.setpoint_w),
                    "soc": _r(bat.adapter.reading().soc, 1), "guard": _r(bat.guard.help_w) if bat.guard is not None else None}
        for c in rt.chargers.values():
            row[self.code(c.subentry_id)] = _r(c.adapter.power_w())
            row[f"{self.code(c.subentry_id)}_a"] = round(c.wanted_a, 1)
        for group in (rt.appliances, rt.loads):
            for x in group.values():
                row[self.code(x.subentry_id)] = _r(x.adapter.power_w())
        old = self._step

        def moved(key: str, v: Any) -> bool:
            was = old.get(key)
            if key == "phases":
                return was is None or len(was) != len(v) or any(abs(a - b) >= STEP_A for a, b in zip(was, v))
            if v is None or was is None:
                return v is not was
            return abs(v - was) >= (STEP_A if key.endswith("_a") else 1.0 if key == "soc" else STEP_W)

        if now - self._step_t >= MINUTE_S or any(moved(k, v) for k, v in row.items()):
            self._step, self._step_t = row, now
            self.add("step", "homeems", {k: v for k, v in row.items() if v is not None}, now)

    def _note_sessions(self, now: float) -> None:
        """What happened at a charger, each with the times since what came before: enough to see why a charger lost its
        card or did not start, without searching for it in all the other lines."""
        for c in self.rt.chargers.values():
            old = self._sessions.get(c.subentry_id)
            new = self._session_now(c, old["is"] if old else {})
            sent = c.adapter.last_command
            # a command of this very step came after what is told here, or caused it: it stands apart
            before = old["sent"] if old else sent
            since: dict[str, float | None] = dict(old["since"]) if old else {
                "plug": c.session_start if new["plug"] and c.was_connected else None, "card": None, "charging": None}
            events = [] if old else ["start of the log"]
            for key, value in new.items():
                was = old["is"][key] if old else value
                if value == was or value is None:
                    continue
                if was is None:  # not known until now (the charger's integration came later): nothing happened
                    events = events or ["now known"]
                    continue
                if key == "plug" and value:
                    since = {"plug": now, "card": since["card"] if new["card"] else None, "charging": None}
                elif value and key in since:
                    since[key] = now
                events += {("plug", True): ["plugged in"], ("plug", False): ["unplugged"],
                           ("card", True): ["card there"], ("card", False): ["card gone" if new["plug"] else "card cleared"],
                           ("waits", True): ["waits for card"], ("charging", True): ["charging"],
                           ("charging", False): ["not charging"]}.get((key, value), [])
            self._sessions[c.subentry_id] = {"is": new, "since": since, "sent": sent}
            if not events:
                continue
            row: dict[str, Any] = {"event": events, "plugged_in": new["plug"], "card": new["card"], "charging": new["charging"]}
            row |= {f"since_{k}_s": round(now - t) for k, t in since.items() if t is not None}
            row |= {"w": _r(c.adapter.power_w()), "a": round(c.current_a, 1), "reason": c.reason}
            if before is not None:
                row |= {"last_sent": "start" if before[0] else "pause", "last_sent_s": round(now - before[1])}
            if sent is not None and sent != before:
                row["sent_now"] = "start" if sent[0] else "pause"
            switch = self.hass.states.get(c.conf.get(CONF_ENABLE_ENTITY) or "")
            says = self.rt.charger_says(c)
            row |= {"switch": self.text(switch.state)[:40] if switch is not None else None, "says": self.text(says)[:80] if says else None}
            self.add("session", self.code(c.subentry_id), row, now)

    def _session_now(self, c: ChargerRuntime, was: dict[str, bool | None]) -> dict[str, bool | None]:
        """Plugged in, a card there, waiting for one, charging. What the charger does not tell for a moment (off the
        network) is as it was; None: not known yet."""
        own, (ent, tag) = self.rt.card_entity(c), self.rt.charger_tag(c)
        st, power, asks = self.hass.states.get(own or ent or ""), c.adapter.power_w(), self.rt.asks_for_card(c)
        # from the sensor: without a grid meter the control does not look, and after a start it has not looked yet
        plug = c.adapter.connected() if c.adapter.connection_known() else was.get("plug", c.connected or c.was_connected)
        card = was.get("card")
        if st is not None and st.state == STATE_UNKNOWN:  # with some: no card
            card = False if not plug or (card is not None and power is not None) else card
        elif st is not None and st.state != STATE_UNAVAILABLE:
            card = tag is not None if own is None else st.state.strip().lower() not in ("null", "none", "", "0")
        charging = was.get("charging") if power is None and plug else power is not None and power > CHARGING_W
        return {"plug": plug, "card": card, "waits": plug and (was.get("waits") if asks is None else asks),
                "charging": charging if c.conf.get(CONF_CHARGER_POWER) else None}

    def _decisions(self, now: float) -> list[tuple[str, dict, dict]]:
        """(device, what is written when it changes, numbers that go along)."""
        rt = self.rt
        out: list[tuple[str, dict, dict]] = [("homeems", {
            "status": rt.status, "active": rt.active, "price": rt.import_price, "export": rt.export_price,
            "price_quality": rt.price_quality, "plan_error": rt.plan_error and self.text(str(rt.plan_error)),
            "grid_meter": rt.grid_channel.quality(now), "phase_quality": list(rt.phase_quality),
            "held": sorted(":".join(self.code(p) for p in k.split(":")) for k in rt._write_hold)}, {})]  # noqa: SLF001
        bat = rt.battery
        if bat is not None:
            d = bat.decision
            out.append(("battery", {
                "mode": bat.mode, "kind": d.kind if d else None, "reason": d.reason if d else None,
                "guard": bat.guard is not None and bat.guard.active, "refill": bat.refill is not None and bat.refill.filling,
                "pause": bat.pause.peak_t is not None, "capped": bat.grid_capped, "message": bat.last_message},
                {"sp": _r(bat.setpoint_w), "want": _r(bat.want_w), "details": plain(d.details) if d else None}))
        for c in rt.chargers.values():
            out.append((self.code(c.subentry_id), {
                "mode": c.mode, "connected": c.connected, "charge": c.wanted_a > 0, "reason": c.reason, "paused": c.paused,
                "charge_on": c.charge_on, "overdue": c.overdue, "limitation": c.limitation, "car_stopped": c.car_stop.done, "waits_for_card": c.tag_missing,
                "no_card_yet": c.tag_wait_t is not None, "car_starting": c.rise_since is not None,
                "start_sent": c.start_sent_t is not None, "car": self.code(c.car.subentry_id) if c.car is not None else None,
                "next_start": c.next_start, "not_reachable": c.offline, "waits_for_tag": rt.waits_for_tag(c, now), "phases": c.phases,
                "grid_limited": c.controller.grid_limited, "departure": rt.charger_deadline(c, now), "departure_day": c.departure_day,
                "session_start": c.session_start},
                {"a": round(c.wanted_a, 1), "sent_a": round(c.current_a, 1), "w": _r(c.adapter.power_w()), "needed_kwh": _r(c.energy_needed_kwh(), 2), "soc": _r(c.soc.soc, 1), "goal": _r(c.goal_soc, 1), "session_kwh": round(c.session_kwh, 3),
                 "error": self.text(str(c.adapter.last_error)) if c.adapter.last_error else None}))
        for load in rt.loads.values():
            out.append((self.code(load.subentry_id), {"on": load.enabled, "level": load.level, "reason": load.reason,
                                                      "target": load.target}, {}))
        for app in rt.appliances.values():
            out.append((self.code(app.subentry_id), {"status": app.status, "start": app.job.planned_start if app.job else None}, {}))
        if rt.solar_limit_info() is not None:
            out.append(("solar", {"limited": bool(rt.pv_limited)}, {}))
        return out

    def _input(self, v: Any) -> Any:
        """What a plan was made from, with the devices by their code."""
        if isinstance(v, (list, tuple)):
            return [self._input(x) for x in v]
        row = plain(v)
        if isinstance(row, dict) and "key" in row:
            row["key"] = self.code(row["key"])
        return row

    def _note_plan(self, now: float) -> None:
        plan = self._plan
        if plan is None:
            return
        slots = []
        battery = {d.start: d.battery_w for d in plan.battery.dispatch} if plan.battery is not None and plan.battery.valid else {}
        for i, s in enumerate(plan.slots):
            cars = [_r(p.power_by_slot[i]) if i < len(p.power_by_slot) else 0 for p in plan.ev.values()]
            slots.append([dt_util.as_local(dt_util.utc_from_timestamp(s.start)).strftime("%d %H:%M"), _r((s.end - s.start) / 60),
                          round(s.import_price, 4), round(s.export_price, 4), _r(s.load_w + s.fixed_load_w), _r(s.solar_w),
                          _r(battery.get(s.start)), cars])
        row: dict[str, Any] = {"valid": plan.valid, "reason": plan.reason, "cost": _r(plan.energy_cost, 3),
                               "cars": [self.code(k) for k in plan.ev],
                               "short_kwh": {self.code(k): round(p.shortfall_kwh, 2) for k, p in plan.ev.items() if p.shortfall_kwh > 0}}
        row["inputs"] = {k: self._input(v) for k, v in self.rt.plan_inputs.items()}
        t = self.rt.tariff
        row["sources"] = {"prices_until": t.horizon_end(now) if t is not None else None,
                          "predicted_from": t.forecast_from if t is not None else None, "solar_failed": self.text(str(self.rt.solar_failed))}
        if slots != self._plan_slots:
            self._plan_slots = slots
            row["slots"] = slots
        else:
            row["slots"] = "as before"
        self.add("plan", "homeems", row, now)
