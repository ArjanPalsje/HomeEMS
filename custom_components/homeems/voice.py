"""Questions and commands through Home Assistant's voice assistant (Assist), when that is switched on.

* sentences in Dutch and English that Assist knows by heart: they work with any assistant, also without an AI model;
* two intents an AI model behind Assist can use as tools, for everything asked in other words.

Only what the dashboard can do as well: how the car charges and up to where. What is asked is answered from the numbers
HomeEMS has already; nothing leaves the house.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta
import logging
import time
from typing import TYPE_CHECKING, Any

import voluptuous as vol

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.core import CALLBACK_TYPE, Context, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er, intent
from homeassistant.setup import async_when_setup
from homeassistant.util import dt as dt_util

from .const import DOMAIN, GOAL_FIXED, TARGET_PERCENT
from .core.ev import EV_MODE_FAST, EV_MODE_OFF, EV_MODE_SMART, EV_MODE_SOLAR
from .core.spoken import percent, sayable

if TYPE_CHECKING:
    from .parts.common import ApplianceRuntime, ChargerRuntime
    from .runtime import HomeEMSRuntime

_LOGGER = logging.getLogger(__name__)

SUBJECTS = ("car", "battery", "solar", "price", "usage", "savings", "appliances")
ACTIONS = ("charge_now", "charge_smart", "charge_solar", "pause", "resume", "set_target")
INTENT_STATUS, INTENT_CHARGE = "HomeEMSGetStatus", "HomeEMSChargeCar"

# what is listened for; {car}, {bat} and {device} are filled in with the names set up, {homeems_percent} is what was said
QUESTIONS: dict[str, tuple[str, ...]] = {
    "car": (
        "(wanneer|hoe laat) is {car} (vol|klaar|opgeladen|geladen)", "hoe (vol|ver) is {car} [opgeladen|geladen]",
        "(when|what time) (is|will) {car} [be] (full|ready|charged|done)", "how (full|far) is {car} [charged]",
    ),
    "battery": (
        "hoe vol is {bat}", "wat doet {bat} [nu]", "how full is {bat}", "what is {bat} doing [now]",
    ),
    "solar": (
        "hoeveel zon[ne energie] (hebben we|is er) [nu]", "hoeveel (stroom|energie) wekken we [nu] op",
        "hoeveel zon[ne energie] (komt er|verwachten we) vandaag [nog]",
        "how much solar [power|energy] (do we have|is there) [now|today]", "how much solar [power|energy] is expected today",
    ),
    "price": (
        "wat (kost|is de prijs van) [de] stroom [nu]", "wanneer is [de] stroom het goedkoopst",
        "what (does electricity cost|is the electricity price) [now]", "when is electricity [the] cheapest",
    ),
    "usage": (
        "hoeveel (stroom|energie) (verbruiken|gebruiken) we [nu]", "how much (power|electricity|energy) are we using [now]",
    ),
    "savings": (
        "hoeveel hebben we [vandaag|deze maand] bespaard", "how much (did|have) we (save|saved) [today|this month]",
    ),
}
DEVICE_QUESTION = ("(wanneer|hoe laat) (start|begint|draait|gaat) [de|het] {device} [aan]", "(when|what time) does [the] {device} (start|run)")
COMMANDS: dict[str, tuple[str, ...]] = {
    "set_target": ("laad {car} [op|vol] tot {homeems_percent}", "charge {car} [up] to {homeems_percent}"),
    "now_target": ("laad {car} nu [op|vol] tot {homeems_percent}", "laad nu [op] tot {homeems_percent}",
                   "charge {car} now [up] to {homeems_percent}", "charge now [up] to {homeems_percent}"),
    "charge_now": ("laad {car} nu [op|vol]", "begin [nu] met [het] laden [van {car}]", "charge {car} now", "start charging {car} [now]"),
    "charge_smart": ("laad {car} slim [op]", "charge {car} smart[ly]"),
    "charge_solar": ("laad {car} [alleen] (op|met) [de] zon", "charge {car} [only] (on|with) [the] (sun|solar)"),
    "pause": ("(stop|pauzeer) [met] [het] laden [van {car}]", "(stop|pause) charging [{car}]"),
    "resume": ("(hervat|ga verder met) [het] laden [van {car}]", "(resume|continue) charging [{car}]"),
}


class Say:
    """The answers, with numbers and times as they are said."""

    def __init__(self, rt: HomeEMSRuntime, language: str | None) -> None:
        self.rt = rt
        self.nl = (language or rt.hass.config.language or "").lower().startswith("nl")

    def t(self, nl: str, en: str) -> str:
        return nl if self.nl else en

    def num(self, value: float, digits: int = 1) -> str:
        text = f"{value:.{digits}f}"
        if digits and text.endswith("0" * digits):
            text = text[:-digits - 1]
        return text.replace(".", ",") if self.nl else text

    def power(self, watt: float) -> str:
        w = abs(watt)
        return f"{self.num(w / 1000)} kW" if w >= 1000 else f"{round(w / 10) * 10} W"

    def when(self, ts: float) -> str:
        local, today = dt_util.as_local(dt_util.utc_from_timestamp(ts)), dt_util.now().date()
        days = (local.date() - today).days
        clock = f"{local:%H:%M}"
        if days <= 0:
            return self.t(f"om {clock}", f"at {clock}")
        if days == 1:
            return self.t(f"morgen om {clock}", f"tomorrow at {clock}")
        return self.t(f"op {local.day}-{local.month} om {clock}", f"on {local:%d %B} at {clock}")

    def money(self, value: float, digits: int = 2) -> str:
        return f"{self.num(value, digits) if value % 1 else self.num(value, 0)} {self.rt.hass.config.currency}"

    # ------------------------------------------------------------- questions
    def car(self, ch: ChargerRuntime | None) -> str:
        if ch is None:
            return self.t("Er is geen laadpaal ingesteld.", "No charger is set up.")
        name = ch.car.name if ch.car else self.t("De auto", "The car")
        if not ch.connected:
            return self.t(f"{name} is niet aangesloten.", f"{name} is not plugged in.")
        soc = ch.soc.soc
        head = self.t(f"{name} is aangesloten", f"{name} is plugged in") if soc is None else \
            self.t(f"{name} is {self.num(soc, 0)} procent vol", f"{name} is {self.num(soc, 0)} percent full")
        if ch.paused:
            return head + self.t(" en het laden is gepauzeerd.", " and charging is paused.")
        if ch.mode == EV_MODE_OFF:
            return head + self.t(" en het laden staat uit.", " and charging is off.")
        need, goal = ch.energy_needed_kwh(), self.num(ch.goal_soc, 0)
        if need < 0.1:
            return head + self.t(". Het laaddoel is bereikt.", ". The charging goal is reached.")
        to = self.t(f"{goal} procent", f"{goal} percent") if soc is not None else self.t("het laaddoel", "the charging goal")
        ready, start = ready_at(ch, time.time(), need), ch.next_start
        busy = (ch.adapter.power_w() or 0.0) > 200
        if ready is None:
            if ch.mode == EV_MODE_SOLAR:
                return head + self.t(". Hij laadt alleen op zonne-energie, dus een tijd is niet te geven.",
                                     ". It only charges on solar power, so there is no time to give.")
            return head + self.t(f". Hij laadt tot {to}, maar wanneer hij klaar is weet ik nog niet.",
                                 f". It charges to {to}, but I do not know yet when it will be done.")
        tail = self.t(f" en {self.when(ready)} op {to}.", f" and reaches {to} {self.when(ready)}.")
        if not busy and start is not None and start > time.time() + 60:
            return head + self.t(f". Hij begint {self.when(start)} met laden en is {self.when(ready)} op {to}.",
                                 f". It starts charging {self.when(start)} and reaches {to} {self.when(ready)}.")
        return head + tail

    def battery(self) -> str:
        bat = self.rt.battery
        if bat is None:
            return self.t("Er is geen thuisbatterij ingesteld.", "No home battery is set up.")
        r = bat.adapter.reading()
        if r.soc is None:
            return self.t("De thuisbatterij geeft geen lading door.", "The home battery does not report its charge.")
        w = r.power_w or 0.0
        does = self.t("staat stil", "is idle") if abs(w) < 50 else \
            self.t(f"laadt met {self.power(w)}", f"is charging at {self.power(w)}") if w > 0 else \
            self.t(f"ontlaadt met {self.power(w)}", f"is discharging at {self.power(w)}")
        return self.t(f"De thuisbatterij is {self.num(r.soc, 0)} procent vol en {does}.",
                      f"The home battery is {self.num(r.soc, 0)} percent full and {does}.")

    def solar(self) -> str:
        rt, now = self.rt, time.time()
        w = rt.solar_w()
        out = [] if w is None else [self.t(f"De zonnepanelen leveren nu {self.power(max(0.0, w))}.",
                                           f"The solar panels give {self.power(max(0.0, w))} now.")]
        if rt.plan is not None and any(s.solar_w > 0 for s in rt.plan.slots):
            end = dt_util.start_of_local_day(dt_util.now() + timedelta(days=1)).timestamp()
            kwh = sum(s.solar_w * max(0.0, min(s.end, end) - max(s.start, now)) for s in rt.plan.slots if s.start < end) / 3.6e6
            out.append(self.t(f"Vandaag komt er nog ongeveer {self.num(kwh)} kWh bij.", f"About {self.num(kwh)} kWh more is expected today."))
        return " ".join(out) or self.t("Er zijn geen zonnepanelen ingesteld.", "No solar panels are set up.")

    def price(self) -> str:
        rt, now, out = self.rt, time.time(), []
        if rt.import_price is not None:
            out.append(self.t(f"Stroom kost nu {self.money(rt.import_price, 3)} per kWh.",
                              f"Electricity costs {self.money(rt.import_price, 3)} per kWh now."))
        if rt.tariff is not None:
            ahead = [b for b in rt.tariff.blocks(now, min(rt.tariff.known_end(now), now + 36 * 3600)) if b[1] > now]
            if ahead and max(b[2] for b in ahead) - min(b[2] for b in ahead) > 1e-6:
                low = min(ahead, key=lambda b: (b[2], b[0]))
                out.append(self.t("Nu is het goedkoopst.", "It is cheapest right now.") if low[0] <= now else
                           self.t(f"Het goedkoopst is het {self.when(low[0])}: {self.money(low[2], 3)}.",
                                  f"It is cheapest {self.when(low[0])}: {self.money(low[2], 3)}."))
        return " ".join(out) or self.t("De stroomprijs is nu niet bekend.", "The electricity price is not known now.")

    def usage(self) -> str:
        live, grid = self.rt.live_power(), self.rt.grid_w
        if grid is None:
            return self.t("De netmeter geeft nu niets door.", "The grid meter reports nothing now.")
        house = live.get("house_w")
        out = [] if house is None else [self.t(f"Het huis gebruikt nu {self.power(house)}.", f"The house uses {self.power(house)} now.")]
        out.append(self.t(f"Er {'komt' if grid >= 0 else 'gaat'} {self.power(grid)} {'van' if grid >= 0 else 'naar'} het net.",
                          f"{self.power(grid)} {'comes from' if grid >= 0 else 'goes to'} the grid."))
        return " ".join(out)

    def savings(self) -> str:
        led, today = self.rt.ledger, dt_util.now().date()
        month = led.month(today.year, today.month)
        day = led.day(today.isoformat())
        if day is None or not month.get("days"):
            return self.t("Er is nog niets bijgehouden.", "Nothing has been recorded yet.")
        total = sum(float(day.get(k) or 0.0) for k in ("sav", "ssav", "evsav"))
        return self.t(f"Vandaag is er {self.money(total)} bespaard en deze maand {self.money(month.get('tsav', 0.0))}.",
                      f"{self.money(total)} was saved today and {self.money(month.get('tsav', 0.0))} this month.")

    def appliance(self, app: ApplianceRuntime) -> str:
        job = app.job
        if job is not None and job.status in ("starting", "running"):
            return self.t(f"{app.name} draait nu.", f"{app.name} is running now.")
        if job is not None and job.status == "waiting" and job.planned_start:
            return self.t(f"{app.name} start {self.when(job.planned_start)}.", f"{app.name} starts {self.when(job.planned_start)}.")
        return self.t(f"{app.name} is niet gepland.", f"{app.name} is not planned.")

    def appliances(self) -> str:
        if not self.rt.appliances:
            return self.t("Er zijn geen apparaten met een programma ingesteld.", "No appliances with a program are set up.")
        return " ".join(self.appliance(a) for a in self.rt.appliances.values())

    def status(self, subject: str, ch: ChargerRuntime | None) -> str:
        return self.car(ch) if subject == "car" else getattr(self, subject)()


def ready_at(ch: ChargerRuntime, now: float, need_kwh: float) -> float | None:
    """When the car has what it needs: from the plan, else from its power now. None: not to say."""
    left = need_kwh
    for a, b, w in ch.plan_power:
        a = max(a, now)
        if b <= a or w <= 0:
            continue
        kwh = w * (b - a) / 3.6e6
        if kwh >= left - 0.05:
            return min(b, a + left * 3.6e6 / w)
        left -= kwh
    power = ch.adapter.power_w() or 0.0
    return now + need_kwh * 3.6e6 / power if not ch.plan_power and power > 500 else None


class Voice:
    def __init__(self, rt: HomeEMSRuntime) -> None:
        self.rt, self.hass = rt, rt.hass
        self._undo: list[CALLBACK_TYPE] = []
        self._stopped = False

    @callback
    def start(self) -> CALLBACK_TYPE:
        for handler in (StatusIntent(self), ChargeIntent(self)):
            if handler.intent_type == INTENT_CHARGE and not self.rt.chargers:
                continue
            intent.async_register(self.hass, handler)
            self._undo.append(lambda kind=handler.intent_type: intent.async_remove(self.hass, kind))
        async_when_setup(self.hass, "conversation", self._listen)
        return self.stop

    @callback
    def stop(self) -> None:
        self._stopped = True
        for undo in self._undo:
            undo()
        self._undo.clear()

    async def _listen(self, hass: HomeAssistant, _component: str) -> None:
        if self._stopped:
            return
        try:
            from homeassistant.components.conversation import get_agent_manager  # noqa: PLC0415

            manager = get_agent_manager(hass)
            for sentences, answer in self._sentences():
                self._undo.append(manager.register_trigger(sentences, self._callback(answer)))
        except Exception:  # noqa: BLE001 - another version of Assist: the rest of HomeEMS goes on
            _LOGGER.exception("The sentences for the voice assistant could not be registered")

    @staticmethod
    def _callback(answer: Callable[..., Awaitable[str]]) -> Callable[[Any, Any], Awaitable[str | None]]:
        async def reply(user_input: Any, result: Any) -> str | None:
            said = {name: entity.text for name, entity in (getattr(result, "entities", None) or {}).items()}
            return await answer(user_input.text, user_input.language, user_input.context, said)

        return reply

    def _names(self) -> dict[str, str]:
        cars = [v.name for v in self.rt.vehicles.values()] + [c.name for c in self.rt.chargers.values()]
        said = list(dict.fromkeys(n for n in map(sayable, cars) if n))
        bat = sayable(self.rt.battery.name) if self.rt.battery is not None else None
        return {"car": "([de|mijn|the|my] (" + "|".join(["auto", "car", *(n for n in said if n not in ("auto", "car"))]) + "))",
                "bat": "([de|the] (" + "|".join(dict.fromkeys(["thuisbatterij", "batterij", "accu", "thuisaccu", "home battery", "battery",
                                                              *([bat] if bat else [])])) + "))"}

    def _sentences(self) -> list[tuple[list[str], Callable[..., Awaitable[str]]]]:
        names = self._names()

        def fill(sentences: tuple[str, ...], **more: str) -> list[str]:
            out = []
            for s in sentences:
                for key, value in {**names, **more}.items():
                    s = s.replace("{" + key + "}", value)
                out.append(s)
            return out

        found: list[tuple[list[str], Callable[..., Awaitable[str]]]] = []
        has = {"car": bool(self.rt.chargers), "battery": self.rt.battery is not None,
               "solar": self.rt.solar_channel is not None}
        for subject, sentences in QUESTIONS.items():
            if has.get(subject, True):
                found.append((fill(sentences), self._question(subject)))
        for app in self.rt.appliances.values():
            if name := sayable(app.name):
                found.append((fill(DEVICE_QUESTION, device=name), self._device_question(app)))
        if self.rt.chargers:
            found += [(fill(sentences), self._command(action)) for action, sentences in COMMANDS.items()]
        return found

    # ------------------------------------------------------------- answering
    def charger(self, text: str) -> ChargerRuntime | None:
        """The charger meant: the one (or whose car) is named, else the one with a car plugged in, else the first."""
        said = f" {sayable(text) or ''} "
        for ch in self.rt.chargers.values():
            names = [ch.name, *([ch.car.name] if ch.car else [])]
            if any((n := sayable(x)) and n not in ("auto", "car") and f" {n} " in said for x in names):
                return ch
        for v in self.rt.vehicles.values():
            if (n := sayable(v.name)) and f" {n} " in said and v.charger_id in self.rt.chargers:
                return self.rt.chargers[v.charger_id]
        found = list(self.rt.chargers.values())
        return next((c for c in found if c.connected), found[0] if found else None)

    def _question(self, subject: str) -> Callable[..., Awaitable[str]]:
        async def answer(text: str, language: str | None, _context: Context, _said: dict[str, str]) -> str:
            return Say(self.rt, language).status(subject, self.charger(text))

        return answer

    def _device_question(self, app: ApplianceRuntime) -> Callable[..., Awaitable[str]]:
        async def answer(_text: str, language: str | None, _context: Context, _said: dict[str, str]) -> str:
            return Say(self.rt, language).appliance(app)

        return answer

    def _command(self, action: str) -> Callable[..., Awaitable[str]]:
        async def answer(text: str, language: str | None, context: Context, said: dict[str, str]) -> str:
            target = percent(said.get("homeems_percent")) if "target" in action else None
            if "target" in action and target is None:
                return Say(self.rt, language).t("Ik heb niet verstaan tot hoeveel procent.", "I did not hear up to how many percent.")
            return await self.charge("charge_now" if action == "now_target" else action, target, self.charger(text), language, context)

        return answer

    async def _allowed(self, ch: ChargerRuntime, context: Context) -> bool:
        """Who may use the charger's own controls may also say it. A voice satellite has no user: Assist itself lets it."""
        if not context.user_id:
            return True
        user = await self.hass.auth.async_get_user(context.user_id)
        if user is None:
            return False
        ids = [e.entity_id for e in er.async_get(self.hass).entities.values()
               if e.platform == DOMAIN and e.config_subentry_id == ch.subentry_id]
        return user.is_admin or any(user.permissions.check_entity(eid, POLICY_CONTROL) for eid in ids)

    async def charge(self, action: str, target: int | None, ch: ChargerRuntime | None, language: str | None,
                     context: Context) -> str:
        say = Say(self.rt, language)
        if ch is None:
            return say.car(None)
        if not await self._allowed(ch, context):
            return say.t("Je mag de laadpaal niet bedienen.", "You are not allowed to use the charger.")
        values: dict[str, Any] = {}
        if target is not None:
            if target < 10:
                return say.t("Het laaddoel moet minstens 10 procent zijn.", "The charging goal must be at least 10 percent.")
            values.update(target_soc=float(target), target_unit=TARGET_PERCENT, goal_source=GOAL_FIXED)
        mode = {"charge_now": EV_MODE_FAST, "charge_smart": EV_MODE_SMART, "charge_solar": EV_MODE_SOLAR}.get(action)
        if mode is not None:
            values.update(mode=mode, paused=False)
        elif action in ("pause", "resume"):
            values["paused"] = action == "pause"
        elif not values:
            return say.t("Ik heb niet verstaan tot hoeveel procent.", "I did not hear up to how many percent.")
        self.rt.update_charger(ch.subentry_id, **values)
        goal = "" if target is None else say.t(f" tot {target} procent", f" to {target} percent")
        done = {
            "charge_now": (f"{ch.name} laadt nu{goal}, op vol vermogen.", f"{ch.name} charges now{goal}, at full power."),
            "charge_smart": (f"{ch.name} laadt slim{goal}, op de goedkoopste momenten.", f"{ch.name} charges smart{goal}, at the cheapest moments."),
            "charge_solar": (f"{ch.name} laadt alleen op zonne-energie{goal}.", f"{ch.name} charges on solar power only{goal}."),
            "pause": (f"Het laden bij {ch.name} is gepauzeerd.", f"Charging at {ch.name} is paused."),
            "resume": (f"Het laden bij {ch.name} gaat verder.", f"Charging at {ch.name} goes on."),
            "set_target": (f"Het laaddoel van {ch.name} is {target} procent.", f"The charging goal of {ch.name} is {target} percent."),
        }[action]
        out = say.t(*done)
        if action != "pause" and not ch.connected:
            out += say.t(" Er is nu geen auto aangesloten.", " No car is plugged in now.")
        elif not self.rt.active:
            out += say.t(" HomeEMS stuurt nu niets aan.", " HomeEMS does not control anything now.")
        return out


class _HomeEMSIntent(intent.IntentHandler):
    def __init__(self, voice: Voice) -> None:
        self.voice = voice

    @staticmethod
    def _respond(obj: intent.Intent, text: str) -> intent.IntentResponse:
        out = obj.create_response()
        out.async_set_speech(text)
        return out


class StatusIntent(_HomeEMSIntent):
    intent_type = INTENT_STATUS
    description = ("Tells about the home's energy: the electric car (state of charge, when it is full), the home battery, the "
                   "solar panels, the electricity price now and when it is cheapest, the use of the house, the savings, or when "
                   "the planned appliances start")

    @property
    def slot_schema(self) -> dict:
        return {vol.Required("subject"): vol.In(SUBJECTS), vol.Optional("name"): intent.non_empty_string}

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        slots = self.async_validate_slots(intent_obj.slots)
        name = str((slots.get("name") or {}).get("value") or "")
        text = Say(self.voice.rt, intent_obj.language).status(slots["subject"]["value"], self.voice.charger(name))
        return self._respond(intent_obj, text)


class ChargeIntent(_HomeEMSIntent):
    intent_type = INTENT_CHARGE
    description = ("Sets how the electric car charges: charge_now (full power), charge_smart (cheapest moments), charge_solar "
                   "(only solar power), pause, resume, or set_target (only the charging goal). target_percent is the state of "
                   "charge to charge to")

    @property
    def slot_schema(self) -> dict:
        return {vol.Required("action"): vol.In(ACTIONS),
                vol.Optional("target_percent"): vol.All(vol.Coerce(int), vol.Range(min=10, max=100)),
                vol.Optional("name"): intent.non_empty_string}

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        slots = self.async_validate_slots(intent_obj.slots)
        name = str((slots.get("name") or {}).get("value") or "")
        text = await self.voice.charge(slots["action"]["value"], (slots.get("target_percent") or {}).get("value"),
                                       self.voice.charger(name), intent_obj.language, intent_obj.context)
        return self._respond(intent_obj, text)
