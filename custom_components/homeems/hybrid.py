"""A hybrid heat pump: HomeEMS sets its source, gas or electricity, by what the heat costs this hour.

The source is an option of a select, or a switch (on: electricity). HomeEMS remembers how it found it and gives that
back when it lets go. A source chosen by hand stays until HomeEMS would choose another one than it did then.
"""

from __future__ import annotations

from collections.abc import Iterable
import logging
import time
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant

from .adapters import as_float, call_service, domain_of
from .const import (
    CONF_BOILER_EFF, CONF_CONTROL_ENTITY, CONF_COP_COLD, CONF_COP_MILD, CONF_GAS_KWH, CONF_GAS_PRICE,
    CONF_GAS_PRICE_ENTITY, CONF_HYBRID_ELECTRIC, CONF_HYBRID_GAS, CONF_HYBRID_INTERVAL_MIN, CONF_HYBRID_INVERT,
    CONF_HYBRID_MARGIN, CONF_HYBRID_MIN_TEMP, CONF_RATED_POWER_W, KIND_DEFAULTS, KIND_HYBRID,
)
from .core.flexload import effective_price
from .core.hybrid_heat import ELECTRIC, GAS, HeatHour, HybridSpec, plan_hours

if TYPE_CHECKING:
    from .runtime import HomeEMSRuntime

_LOGGER = logging.getLogger(__name__)

STEER_KEYS = (CONF_CONTROL_ENTITY, CONF_HYBRID_ELECTRIC, CONF_HYBRID_GAS, CONF_HYBRID_INVERT)  # what a source is on the device

SELECTS = ("select", "input_select")
CONFIRM_S = 120.0  # it shows a command within this; after it a difference is by hand
RETRY_S = 60.0
HOURS = 36
UNKNOWN = ("unavailable", "unknown")


class HybridHeat:
    kind = KIND_HYBRID

    def __init__(self, hass: HomeAssistant, subentry_id: str, name: str, data: dict[str, Any]) -> None:
        self.hass, self.subentry_id, self.name = hass, subentry_id, name
        self.conf = {**KIND_DEFAULTS[KIND_HYBRID], **data}
        self.enabled = True
        self.hours: list[HeatHour] = []
        self.wanted: str | None = None
        self.reason: str | None = None
        self.found: str | None = None  # the state before HomeEMS first changed it
        self.set: str | None = None  # the source HomeEMS set
        self.set_t = 0.0
        self.tried_t = 0.0
        self.by_hand: str | None = None  # what HomeEMS wanted when somebody chose another source
        self._calc_t = 0.0
        self._calc_plan: Any = None

    def _num(self, key: str) -> float:
        return float(self.conf.get(key) or 0)

    # ------------------------------------------------------------- the device
    @property
    def entity(self) -> str | None:
        return self.conf.get(CONF_CONTROL_ENTITY)

    def state(self) -> str | None:
        st = self.hass.states.get(self.entity) if self.entity else None
        return None if st is None or st.state in UNKNOWN else st.state

    def source(self) -> str | None:
        """What it heats with now; None: not known, or an option of its own (the heat pump chooses)."""
        state = self.state()
        if state is None:
            return None
        if domain_of(self.entity or "") in SELECTS:
            return {self.conf.get(CONF_HYBRID_ELECTRIC): ELECTRIC, self.conf.get(CONF_HYBRID_GAS): GAS}.get(state)
        return ELECTRIC if (state == "on") != bool(self.conf.get(CONF_HYBRID_INVERT)) else GAS

    def _state_for(self, source: str) -> str:
        if domain_of(self.entity or "") in SELECTS:
            return str(self.conf.get(CONF_HYBRID_ELECTRIC if source == ELECTRIC else CONF_HYBRID_GAS))
        return "on" if (source == ELECTRIC) != bool(self.conf.get(CONF_HYBRID_INVERT)) else "off"

    async def _write(self, state: str) -> None:
        domain = domain_of(self.entity or "")
        if domain in SELECTS:
            await call_service(self.hass, domain, "select_option", {"entity_id": self.entity, "option": state})
        else:
            await call_service(self.hass, "homeassistant", "turn_on" if state == "on" else "turn_off", {"entity_id": self.entity})

    # ------------------------------------------------------------- what the heat costs
    def spec(self) -> HybridSpec:
        low = self.conf.get(CONF_HYBRID_MIN_TEMP)
        return HybridSpec(self._num(CONF_COP_COLD), self._num(CONF_COP_MILD), self._num(CONF_GAS_KWH) or 9.77,
                          (self._num(CONF_BOILER_EFF) or 95.0) / 100, self._num(CONF_HYBRID_MARGIN) / 100,
                          self._celsius(float(low)) if low is not None else None)

    def _celsius(self, value: float) -> float:
        return (value - 32) / 1.8 if "F" in str(self.hass.config.units.temperature_unit) else value

    def gas_price(self) -> float | None:
        """Per m³: the price entity when there is one (also one per kWh), else the fixed price."""
        entity = self.conf.get(CONF_GAS_PRICE_ENTITY)
        if not entity:
            return self._num(CONF_GAS_PRICE) or None
        st = self.hass.states.get(entity)
        value = as_float(st.state) if st is not None else None
        if value is None or st is None:
            return None
        per_kwh = str(st.attributes.get("unit_of_measurement") or "").lower().endswith("kwh")
        return value * (self._num(CONF_GAS_KWH) or 9.77) if per_kwh else value

    def calculate(self, rt: HomeEMSRuntime, now: float) -> None:
        """The source per hour for the coming hours, from the prices and the sun in the plan."""
        first = now // 3600 * 3600
        now_c = rt.extras.outdoor_c(now)
        temps = rt.extras.temps
        slots = rt.plan.slots if rt.plan is not None else []
        power = self._num(CONF_RATED_POWER_W)
        hours, last_c = [], now_c
        for n in range(HOURS):
            a = first + n * 3600
            h = HeatHour(a, a + 3600)
            parts = [(max(0.0, min(s.end, h.end) - max(s.start, a)), effective_price(s, power)) for s in slots
                     if s.start < h.end and s.end > a]
            secs = sum(t for t, _p in parts)
            if secs > 0:
                h.power_price = sum(t * p for t, p in parts) / secs
            elif n == 0:
                h.power_price = rt.import_price
            else:
                break
            last_c = h.outdoor_c = now_c if n == 0 and now_c is not None else temps.get(int(a), last_c)
            hours.append(h)
        # one chosen by hand is not where HomeEMS stands: a small difference must not make it HomeEMS's own choice
        current = self.set or self.by_hand or self.source()
        self.hours = plan_hours(hours, self.spec(), self.gas_price(), current)
        self.wanted = self.hours[0].source if self.hours else None
        self.reason = self.hours[0].reason if self.hours else "no_price"

    # ------------------------------------------------------------- control
    async def control(self, rt: HomeEMSRuntime, now: float) -> None:
        if now - self._calc_t >= 30 or rt.plan is not self._calc_plan or not self.hours or now >= self.hours[0].end:
            self._calc_t, self._calc_plan = now, rt.plan
            self.calculate(rt, now)
        if not (rt.active and self.enabled):
            if self.set is not None and now - self.tried_t >= RETRY_S:
                self.tried_t = now
                await self.release()
            return
        state, source = self.state(), self.source()
        if state is None:
            self.reason = "unavailable"
            return
        if self.set is not None and source != self.set and now - self.set_t > CONFIRM_S:
            _LOGGER.info("%s was set to another source by hand: left alone until the choice changes", self.name)
            self.by_hand, self.set, self.found = self.wanted, None, None
            rt._schedule_save()
        if self.by_hand is not None:
            if self.wanted is None or self.wanted == self.by_hand:
                self.reason = "by_hand"
                return
            self.by_hand = None
        if self.wanted is None or source == self.wanted:
            return
        if self.set == self.wanted and now - self.set_t <= CONFIRM_S:
            return  # sent, not shown yet
        if now - self.tried_t < RETRY_S:
            return
        if self.set_t and now - self.set_t < self._num(CONF_HYBRID_INTERVAL_MIN) * 60:
            self.reason = "waiting_interval"
            return
        self.tried_t = now
        try:
            await self._write(self._state_for(self.wanted))
        except Exception as err:  # noqa: BLE001 - refused: tried again later
            _LOGGER.warning("%s refused the source %s: %s", self.name, self.wanted, err or type(err).__name__)
            return
        if self.found is None:
            self.found = state
        self.set, self.set_t = self.wanted, now
        rt._schedule_save()

    async def release(self) -> None:
        """HomeEMS lets go: the source it was found with, unless somebody chose another one since."""
        ours = self.source() == self.set or time.time() - self.set_t < CONFIRM_S
        if self.found is not None and self.set is not None and ours:
            try:
                await self._write(self.found)
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Could not give %s its own source back: %s", self.name, err or type(err).__name__)
                return
        if self.state() is not None:
            self.set = self.found = None

    # ------------------------------------------------------------- kept and shown
    def to_dict(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "entity": self.entity, "found": self.found, "set": self.set, "set_t": self.set_t,
                "by_hand": self.by_hand}

    def load(self, data: dict[str, Any]) -> None:
        self.enabled = bool(data.get("enabled", True))
        if data.get("entity") not in (None, self.entity):
            data = {}  # found and set on another entity than the one chosen since
        self.found, self.set, self.by_hand = data.get("found"), data.get("set"), data.get("by_hand")
        self.set_t = float(data.get("set_t") or 0.0)

    def runs(self) -> Iterable[tuple[float, float, str]]:
        """The coming hours put together per source."""
        run: list[Any] | None = None
        for h in self.hours:
            if h.source is None:
                continue
            if run is not None and run[2] == h.source and run[1] == h.start:
                run[1] = h.end
                continue
            if run is not None:
                yield (run[0], run[1], run[2])
            run = [h.start, h.end, h.source]
        if run is not None:
            yield (run[0], run[1], run[2])
