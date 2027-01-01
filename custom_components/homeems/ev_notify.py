"""Push notifications about the chargers, per person.

A tag (the card a charge is started with) is linked to one or more Home Assistant persons. Each person chooses, per
tag linked to them, what they want to hear of: the car plugged in, unplugged, or its charging power adjusted. The
messages go to the person's phones with the Companion app (the mobile_app notify services of their device trackers).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import slugify

from .core.wording import is_dutch

_LOGGER = logging.getLogger(__name__)

EVENTS = ("connect", "disconnect", "power")
TAG_WAIT_S = 120.0  # after plugging in: how long to wait for the tag (it is set when the card is held to the charger)
POWER_STEADY_S = 60.0  # a new current must hold this long before it is told (the control steps often)
POWER_MIN_STEP_A = 1.0
POWER_EVERY_S = 300.0  # at most one power message per charger in this time

TEXT = {
    "nl": {
        "connect_t": "{charger}: auto aangesloten",
        "connect": "{who} is aangesloten op {charger}.",
        "disconnect_t": "{charger}: auto losgekoppeld",
        "disconnect": "{who} is losgekoppeld van {charger}: {kwh} kWh geladen{cost}.",
        "cost": ", kosten {v}",
        "power_t": "{charger}: laadvermogen aangepast",
        "power": "{who} laadt nu met {a} A (ca. {kw} kW){why}.",
        "paused": "{who}: laden gepauzeerd{why}.",
        "tag": "tag {tag}",
        "car_tag": "{car} (tag {tag})",
        "unknown": "Een auto",
    },
    "en": {
        "connect_t": "{charger}: car plugged in",
        "connect": "{who} is plugged in at {charger}.",
        "disconnect_t": "{charger}: car unplugged",
        "disconnect": "{who} is unplugged from {charger}: {kwh} kWh charged{cost}.",
        "cost": ", cost {v}",
        "power_t": "{charger}: charging power adjusted",
        "power": "{who} now charges at {a} A (about {kw} kW){why}.",
        "paused": "{who}: charging paused{why}.",
        "tag": "tag {tag}",
        "car_tag": "{car} (tag {tag})",
        "unknown": "A car",
    },
}
WHY = {
    "nl": {"planned": "volgens de planning", "solar": "op zonne-overschot", "grid": "om de aansluiting te beschermen",
           "price_above_cap": "de prijs is boven de grens", "waiting_for_cheap_slot": "wacht op een goedkoper moment",
           "no_plan": "zonder planning, om op tijd klaar te zijn",
           "target_reached": "het doel is bereikt", "car_full": "de auto is zelf gestopt", "paused": "met de hand gepauzeerd", "fast": "snel laden",
           "normal": "normaal laden", "below_min_soc": "onder de minimale laadtoestand", "charge_on": "doorladen",
           "negative_price": "de prijs is onder nul", "identifying_car": "wacht op de laadpas", "card_settling": "net aangesloten, begint zo",
           "unreachable": "de laadpaal is niet bereikbaar"},
    "en": {"planned": "as planned", "solar": "on solar surplus", "grid": "to protect the grid connection",
           "price_above_cap": "the price is above the limit", "waiting_for_cheap_slot": "waiting for a cheaper moment",
           "no_plan": "without a plan, to be ready in time",
           "target_reached": "the target is reached", "car_full": "the car stopped by itself", "paused": "paused by hand", "fast": "fast charging",
           "normal": "normal charging", "below_min_soc": "below the minimum state of charge", "charge_on": "charging on",
           "negative_price": "the price is below zero", "identifying_car": "waiting for the charging tag", "card_settling": "just plugged in, starts in a moment",
           "unreachable": "the charger cannot be reached"},
}


@dataclass
class _Session:
    connected: bool = False
    since: float = 0.0
    tag: str | None = None
    car: str | None = None
    connect_sent: bool = False
    told_a: float | None = None  # the current last told (or at the start)
    cand_a: float | None = None  # a new current, and since when it holds
    cand_t: float = 0.0
    power_t: float = -1e9


def tag_key(charger_id: str, tag: Any) -> str:
    return f"{charger_id}|{str(tag).strip().lower()}"


class EvNotifier:
    """Which persons hear of which tag, what they want to hear, and the charging sessions it follows."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.tag_people: dict[str, list[str]] = {}  # tag_key -> person entity ids
        self.prefs: dict[str, dict[str, list[str]]] = {}  # person -> tag_key -> events
        self.seen: dict[str, list[str]] = {}  # charger id -> tags seen there (to link them before any car has them)
        self._sessions: dict[str, _Session] = {}
        self.buttons: Callable[[str], list[dict]] = lambda _charger_id: []  # set by the runtime: the buttons under a message
        self.sent: list[tuple[str, str, str]] = []  # (service, title, message), the last few: for tests and diagnostics

    # ------------------------------------------------------------- settings
    def restore(self, data: dict | None) -> None:
        data = data or {}
        self.tag_people = {k: [p for p in v if isinstance(p, str)] for k, v in (data.get("tag_people") or {}).items()}
        self.prefs = {p: {k: [e for e in ev if e in EVENTS] for k, ev in (t or {}).items()}
                      for p, t in (data.get("prefs") or {}).items()}
        self.seen = {k: [str(t) for t in v][:50] for k, v in (data.get("seen") or {}).items()}

    def to_dict(self) -> dict:
        return {"tag_people": self.tag_people, "prefs": self.prefs, "seen": self.seen}

    def link(self, charger_id: str, tag: str, person: str, linked: bool) -> None:
        """A person links a tag to themselves, or unlinks it (and with that, their choices of it)."""
        key = tag_key(charger_id, tag)
        people = set(self.tag_people.get(key, []))
        (people.add if linked else people.discard)(person)
        if people:
            self.tag_people[key] = sorted(people)
        else:
            self.tag_people.pop(key, None)
        if not linked:
            self.prefs.get(person, {}).pop(key, None)

    def set_prefs(self, person: str, charger_id: str, tag: str, events: list[str]) -> None:
        key = tag_key(charger_id, tag)
        if person not in self.tag_people.get(key, []):
            raise ValueError("not_linked")
        self.prefs.setdefault(person, {})[key] = [e for e in EVENTS if e in events]

    def note_tag(self, charger_id: str, tag: str | None) -> bool:
        """A tag seen at a charger: remembered for the list of tags (True: new)."""
        if not tag:
            return False
        tags = self.seen.setdefault(charger_id, [])
        if tag in tags:
            return False
        tags.append(tag)
        del tags[:-50]
        return True

    def recipients(self, charger_id: str, tag: str | None, event: str) -> list[str]:
        if not tag:
            return []
        key = tag_key(charger_id, tag)
        return [p for p in self.tag_people.get(key, []) if event in self.prefs.get(p, {}).get(key, [])]

    def people_of(self, charger_id: str, tags: list[str]) -> list[str]:
        """Who hears of the car plugged in now (its tag this session, else ``tags``), whatever they chose to hear."""
        s = self._sessions.get(charger_id)
        keys = [tag_key(charger_id, t) for t in ([s.tag] if s is not None and s.tag else tags)]
        return sorted({p for k in keys for p in self.tag_people.get(k, []) if self.prefs.get(p, {}).get(k)})

    # ------------------------------------------------------------- sessions
    def step(self, now: float, charger_id: str, charger: str, connected: bool, tag: str | None, car: str | None,
             amps: float, kw: float, reason: str | None, grid_limited: bool, kwh: float, cost: str | None) -> list[tuple[str, str, str, str]]:
        """Follow a charger; what to tell, as (event, tag, title, message): for the persons of that tag."""
        s = self._sessions.setdefault(charger_id, _Session(connected=connected, since=now, connect_sent=connected))
        out: list[tuple[str, str, str, str]] = []
        lang = "nl" if is_dutch(self.hass.config.language) else "en"
        tx = TEXT[lang]
        if connected and not s.connected:
            self._sessions[charger_id] = s = _Session(connected=True, since=now)
        if connected and tag:
            s.tag = tag
        if connected and car:
            s.car = car

        def who() -> str:
            if s.tag and s.car:
                return tx["car_tag"].format(car=s.car, tag=s.tag)
            if s.car:
                return s.car
            return tx["tag"].format(tag=s.tag) if s.tag else tx["unknown"]

        why = self._why(lang, reason, grid_limited)
        if not connected and s.connected:
            if s.connect_sent and s.tag:
                out.append(("disconnect", s.tag, tx["disconnect_t"].format(charger=charger),
                            tx["disconnect"].format(who=who(), charger=charger, kwh=f"{kwh:.1f}".replace(".", "," if lang == "nl" else "."),
                                                    cost=tx["cost"].format(v=cost) if cost else "")))
            self._sessions[charger_id] = _Session(connected=False, since=now)
            return out
        if not connected:
            return out
        if not s.connect_sent and (s.tag or now - s.since >= TAG_WAIT_S):
            s.connect_sent = True
            s.told_a = amps
            if s.tag:
                out.append(("connect", s.tag, tx["connect_t"].format(charger=charger), tx["connect"].format(who=who(), charger=charger)))
            return out
        if not s.connect_sent or not s.tag:
            return out
        # the charging power: a new current that holds, a whole amp or more from the last one told, not too often
        if s.told_a is None:
            s.told_a = amps
        if abs(amps - s.told_a) < POWER_MIN_STEP_A:
            s.cand_a = None
            return out
        if s.cand_a is None or abs(amps - s.cand_a) >= 0.5:
            s.cand_a, s.cand_t = amps, now
            return out
        if now - s.cand_t >= POWER_STEADY_S and now - s.power_t >= POWER_EVERY_S:
            s.told_a, s.cand_a, s.power_t = amps, None, now
            msg = (tx["paused"].format(who=who(), why=why) if amps <= 0 else
                   tx["power"].format(who=who(), a=f"{amps:g}", kw=f"{kw:.1f}".replace(".", "," if lang == "nl" else "."), why=why))
            out.append(("power", s.tag, tx["power_t"].format(charger=charger), msg))
        return out

    @staticmethod
    def _why(lang: str, reason: str | None, grid_limited: bool) -> str:
        key = "grid" if grid_limited else reason
        text = WHY[lang].get(key or "")
        return f" ({text})" if text else ""

    # ------------------------------------------------------------- sending
    def push(self, person: str, title: str, message: str, tag: str, buttons: bool = False) -> None:
        """A message to someone's phones, in the place of an earlier one with the same ``tag``; with ``buttons`` (the
        tag is a charger's id then) those of that charger under it."""
        for service in self.phones(person):
            self.sent.append((service, title, message))
            del self.sent[:-20]
            self.hass.async_create_task(self._call(service, title, message, tag, buttons))

    def devices(self, person: str) -> set[str]:
        """The ids their phones give themselves (as in the event of a button)."""
        st = self.hass.states.get(person)
        ent_reg, dev_reg = er.async_get(self.hass), dr.async_get(self.hass)
        out: set[str] = set()
        for tracker in (st.attributes.get("device_trackers") or []) if st is not None else []:
            ent = ent_reg.async_get(tracker)
            dev = dev_reg.async_get(ent.device_id) if ent is not None and ent.device_id else None
            if dev is not None:
                out |= {dev.id, *(x[1] for x in dev.identifiers)}
        return out

    def phones(self, person: str) -> list[str]:
        """The person's notify services: the Companion app on each of their phones (device trackers of mobile_app)."""
        st = self.hass.states.get(person)
        if st is None:
            return []
        ent_reg, dev_reg = er.async_get(self.hass), dr.async_get(self.hass)
        out = []
        for tracker in st.attributes.get("device_trackers") or []:
            ent = ent_reg.async_get(tracker)
            if ent is None or ent.platform != "mobile_app" or not ent.device_id:
                continue
            dev = dev_reg.async_get(ent.device_id)
            if dev is None:
                continue
            # the app names its service after the phone's own name; a new name given in Home Assistant does not change it
            for name in (dev.name, dev.name_by_user):
                service = f"mobile_app_{slugify(name or '')}"
                if self.hass.services.has_service("notify", service):
                    if service not in out:
                        out.append(service)
                    break
        return out

    def send(self, charger_id: str, tag: str | None, event: str, title: str, message: str) -> None:
        for person in self.recipients(charger_id, tag, event):
            self.push(person, title, message, charger_id, buttons=True)

    async def _call(self, service: str, title: str, message: str, tag: str, buttons: bool = True) -> None:
        actions = self.buttons(tag) if buttons else []
        try:
            await self.hass.services.async_call("notify", service, {
                "title": title, "message": message,
                # one notification per charger on the phone: a newer one replaces the older
                "data": {"tag": f"homeems_{tag}", "group": "homeems", **({"actions": actions} if actions else {})},
            }, blocking=True)
        except Exception as err:  # noqa: BLE001 - a phone that is gone must not stop the control
            _LOGGER.warning("Sending a HomeEMS notification via notify.%s failed: %s", service, err)
