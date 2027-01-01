"""The solar inverter's limit: less power, or none, while delivering (or even producing) costs money."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import time

from homeassistant.core import State

from ..adapters import call_service
from ..adapters.charger import CHARGING_W
from ..const import (
    CONF_MIN_OFF_MIN, CONF_PV_LIMIT_ENTITY, CONF_PV_LIMIT_ON, CONF_PV_LIMIT_SWITCH, CONF_PV_PEAK_W, CONF_SURPLUS_DELAY_S,
)
from ..core.curtail import FREE, CurtailInputs, SolarLimiter
from .common import PV_OFF_RETRY_S, PV_RELEASE_TRIES, _f

_LOGGER = logging.getLogger(__name__)

LOAD_SUN_SLACK_S = 60.0  # a device that starts on the surplus gets this much longer than its own delay
CAR_SUN_SLACK_W = 70.0  # more than a step of the current: the limiter is only so precise


@dataclass(slots=True, frozen=True)
class LimitEntity:
    """The entity the inverter is limited with, as it shows now: a number in W, kW or % of the peak power, or a switch.
    Its attributes are only read when they are asked for: an odd one does no harm where it is not used."""

    entity_id: str
    state: State

    @property
    def domain(self) -> str:
        return self.entity_id.split(".", 1)[0]

    @property
    def is_switch(self) -> bool:
        return self.domain == "switch"

    @property
    def is_on(self) -> bool:
        return self.state.state == "on"

    @property
    def unit(self) -> str:
        return str(self.state.attributes.get("unit_of_measurement") or "W")

    @property
    def top(self) -> float | None:
        """Its maximum; None: not known."""
        return float(self.state.attributes.get("max") or 0) or None

    @property
    def step(self) -> float:
        """0: not known."""
        return float(self.state.attributes.get("step") or 0)

    def value(self) -> float | None:
        try:
            return float(self.state.state)
        except ValueError:
            return None

    def shows(self, value: float) -> bool:
        """It stands at ``value`` already, to within a step."""
        now_v = self.value()
        try:
            return now_v is not None and abs(now_v - value) < max(self.step, 1e-6)
        except ValueError:  # a step that is no number
            return False

    def value_for(self, limit_w: float, peak_w: float, outer: float | None) -> float:
        """``limit_w`` in the entity's unit, on its step and within its range, and never above ``outer`` (a limit
        someone else set)."""
        value = limit_w / 1000 if self.unit == "kW" else 100 * limit_w / peak_w if self.unit == "%" else limit_w
        top = self.top
        value = min(value, top) if top is not None else value
        value = max(value, float(self.state.attributes.get("min") or 0))
        if outer is not None:
            value = min(value, outer)
        return round(value / self.step) * self.step if self.step else value


class SolarLimitPart:
    """The solar inverter's limit. A part of :class:`..runtime.HomeEMSRuntime`."""

    # ------------------------------------------------------------- limiting
    async def _control_solar(self, now: float, grid_w: float, battery_w: float) -> None:
        """Limit the solar inverter when delivering (or at a negative import price even producing) costs money."""
        if not self.active and self.pv_limited:
            # switched off with a limit of ours still there (the inverter was out, or did not show it yet)
            await self._release_solar()
        solar_w = self.solar_w()
        if solar_w is not None and solar_w > self.pv_peak_w and self.limiter.state == FREE:
            self.pv_peak_w = solar_w
        ent = self.conf.get(CONF_PV_LIMIT_ENTITY)
        if not ent:
            return
        testing = (t := self.response_tests.get("solar")) is not None and t.running
        if not self.conf.get(CONF_PV_LIMIT_ON, True) and not testing:
            if self.active and self.pv_limited:
                await self._release_solar()  # switched off while limited: the inverter gets its power back
            return
        inverter = self._limit_entity(ent)
        if inverter is None:
            return
        i = self._curtail_inputs(now, inverter, grid_w, battery_w, solar_w)
        if inverter.is_switch:
            await self._switch_inverter(inverter, i)
        elif i.peak_w:  # without the peak power the limit cannot be put in the entity's unit
            await self._limit_inverter(now, inverter, i)

    def _limit_entity(self, entity_id: str) -> LimitEntity | None:
        """What limits the inverter, as it shows now; None: it is not available."""
        state = self.hass.states.get(entity_id)
        return None if state is None or state.state in ("unavailable", "unknown") else LimitEntity(entity_id, state)

    def _solar_peak_w(self) -> float:
        """The most the panels give: as set, else the most they gave. 0: not known yet."""
        return _f(self.conf, CONF_PV_PEAK_W) or self.pv_peak_w

    def _curtail_inputs(
        self, now: float, inverter: LimitEntity, grid_w: float, battery_w: float, solar_w: float | None,
    ) -> CurtailInputs:
        """What the limiter decides on. Moves the probe that lets the sun through for what waits for it on a step."""
        expected = self._expected_surplus_w(now)
        room, takes_w = self._battery_takes(battery_w, expected, inverter.is_switch)
        peak, top = self._solar_peak_w(), inverter.top
        if not peak and top and inverter.unit in ("W", "kW"):
            peak = top * (1000 if inverter.unit == "kW" else 1)
        i = CurtailInputs(now, self.import_price, self.export_price, grid_w, solar_w, room, peak or 0.0,
                          use_w=max(0.0, grid_w + (solar_w or 0.0) - battery_w),
                          surplus_w=None if expected is None else max(0.0, expected - takes_w))
        if not inverter.is_switch and self.active and (self.export_price or 0.0) < 0 and (self.import_price or 0.0) >= 0:
            i.awaited = self.sun_probe.step(now, self._waits_for_sun(now), grid_w < -self.limiter.export_w)
            i.target_w = -self._sun_step_w()
        else:
            self.sun_probe.reset()
        return i

    def _expected_surplus_w(self, now: float) -> float | None:
        """The plan's surplus now. Only with a solar forecast behind it: without one it is unknown (None), not 0."""
        slot = self.plan.slot_at(now) if self.plan is not None else None
        if slot is None or self._solar_raw is None or not self._solar_raw.available:
            return None
        return max(0.0, slot.solar_w - slot.load_w - slot.fixed_load_w)

    def _battery_takes(self, battery_w: float, expected_w: float | None, on_off: bool) -> tuple[bool, float]:
        """Whether the battery could take more of the sun now, and what it takes of it (W) once the panels give it, also
        while they are off now: that is not sold. ``on_off``: the inverter is on a switch."""
        bat = self.battery
        if bat is None or not self.active or bat.mode == "off":
            return False, 0.0
        r = bat.adapter.reading()
        d = bat.decision
        max_ch = d.max_charge_w if d is not None and d.max_charge_w is not None else (r.max_charge_w or 0.0)
        room = r.soc is not None and r.soc < r.max_soc - 1
        can_w = r.max_charge_w if d is None or d.kind == "fixed" else max_ch
        takes_w = max(0.0, battery_w, float(can_w or 0.0) if room else 0.0)
        # a number limit follows the battery: room while it can take more. A switch is all or nothing: judged
        # on the expected surplus, else switching off empties the room and the next check switches on again
        return room and ((expected_w or 0.0) <= 0.85 * max_ch if on_off else battery_w < 0.85 * max_ch), takes_w

    async def _switch_inverter(self, inverter: LimitEntity, i: CurtailInputs) -> None:
        """An inverter on a switch: off while that pays, asked again when it goes on, and back on afterwards."""
        ent = inverter.entity_id
        want = self.limiter.switch(i)
        if not self.active:
            return
        if want:
            self._pv_off_asked, self._pv_off_t = False, -1e9
            if self.pv_limited:
                await self._release_solar()
        elif inverter.is_on:
            t = time.monotonic()
            if t - self._pv_off_t < PV_OFF_RETRY_S:
                return  # asked: the inverter gets the time to follow
            if self._pv_off_asked:
                self._log_failure("solar", "The solar inverter did not switch off")
                if self.pv_limited:
                    self.pv_limited = False  # it goes on: nothing is limited
                    self._schedule_save()
            self._pv_off_t = t
            if not self._pv_off_asked:
                self._pv_off_asked = self.pv_limited = True  # kept before the call: a restart gives it back
                self.pv_restore, self.pv_restore_for = None, {"entity": ent, "unit": None}
                self._schedule_save()
            await call_service(self.hass, "switch", "turn_off", {"entity_id": ent}, blocking=False)
        elif self._pv_off_asked and not self.pv_limited:
            self.pv_limited = True  # it followed after all
            self.pv_restore, self.pv_restore_for = None, {"entity": ent, "unit": None}
            self._schedule_save()

    async def _limit_inverter(self, now: float, inverter: LimitEntity, i: CurtailInputs) -> None:
        """An inverter with a power limit: the limit that is needed now (or the one of the reaction test), or its own
        one back when none is."""
        test_cmd = self._response_step(now, "solar")
        if test_cmd is not None:
            limit = i.peak_w if test_cmd < 0 else test_cmd  # the reaction test: a fixed limit, or the full power
        else:
            limit = self.limiter.number(i)
        if limit is None:
            # free: give back only a limit of our own (a limit the user or the grid operator set stays)
            if self.active and self.pv_limited:
                await self._release_solar()
            return
        found = inverter.value()
        # a limit someone else set (the user, the grid operator) stays the upper bound, also in a test: ours only ever
        # goes lower
        value = inverter.value_for(limit, i.peak_w, self.pv_restore if self.pv_limited else found)
        same = inverter.shows(value)
        test = self.response_tests.get("solar") if test_cmd is not None else None
        if test is not None and test.unsent and same:
            test.sent(time.time())  # the inverter has this limit already
        if not self.active:
            return
        ent, unit = inverter.entity_id, inverter.unit
        if same:
            await self._pv_limit_counts(ent, unit, found)
            return
        if not self.pv_limited:
            # the value before our first limit (one the user or the grid operator set): given back on release
            self.pv_restore = found
            self.pv_restore_for = {"entity": ent, "unit": unit}
        sent_t = time.time()
        await call_service(self.hass, inverter.domain, "set_value", {"entity_id": ent, "value": value}, blocking=False)
        if test is not None:
            test.sent(sent_t)  # the step's clock starts when the limit is really sent
        if not self.pv_limited:
            self.pv_limited = True
            self._schedule_save()
        await self._pv_limit_counts(ent, unit, found)

    async def _pv_limit_counts(self, ent: str, unit: str, before: float | None) -> None:
        """Turn on the switch an inverter needs before it follows the limit (after the number, so never a wrong one).

        One that was on already is not ours: it stays on afterwards."""
        sw = self.conf.get(CONF_PV_LIMIT_SWITCH)
        st = self.hass.states.get(sw or "")
        if st is None or st.state != "off" or time.monotonic() - self._pv_switch_t < 30:
            return
        self._pv_switch_t = time.monotonic()
        if not self.pv_limited:  # the number stood right already: only the switch makes it a limit of ours
            self.pv_limited, self.pv_restore, self.pv_restore_for = True, before, {"entity": ent, "unit": unit}
        self.pv_restore_for = {**(self.pv_restore_for or {}), "switch": sw}
        self._schedule_save()
        await call_service(self.hass, sw.split(".", 1)[0], "turn_on", {"entity_id": sw}, blocking=False)

    # ------------------------------------------------------------- who waits for the sun
    def _waits_for_sun(self, now: float) -> dict[str, float]:
        """The cars and devices that would start on solar surplus if there were any to see, with how long they need to
        see it (s) before they do. A car waits until it really charges: one that is full is offered current and takes
        none, and is no new one each time the charger tries."""
        out: dict[str, float] = {}
        for ch in self.chargers.values():
            power = ch.adapter.power_w()
            idle = power <= CHARGING_W if power is not None else (
                ch.current_a < ch.controller.limits.min_current_a or self.charger_starting(ch))
            if idle and self._charger_takes_sun(ch):
                out[ch.subentry_id] = ch.sun_delays()[0] + ch.controller.config.response_s + _f(self.conf, "tune_car_wake_s")
        for load in self.loads.values():
            if (load.uses_sun and not load.surplus_active and load.adapter.is_on() is False and self._load_takes_sun(load)
                    and now - load.sw.changed_t >= _f(load.conf, CONF_MIN_OFF_MIN) * 60):
                out[load.subentry_id] = _f(load.conf, CONF_SURPLUS_DELAY_S) + LOAD_SUN_SLACK_S
        return out

    def _sun_step_w(self) -> float:
        """What a car that charges on the sun, and can still take more, has to see delivered before it goes up a step."""
        out = 0.0
        for ch in self.chargers.values():
            lim = ch.controller.limits
            if self._charger_takes_sun(ch) and lim.min_current_a <= ch.current_a < lim.max_current_a - 0.5 \
                    and ch.draw_limit.takes_a is None:
                out = max(out, lim.current_step_a * self._voltage() * ch.phases * self.charger_ratio(ch) + CAR_SUN_SLACK_W)
        return out

    # ------------------------------------------------------------- giving back
    async def _release_solar(self, entity: str | None = None, force: bool = False) -> None:
        """Give the inverter its full power back after a limit of our own (also when control stops)."""
        ent = entity or self.conf.get(CONF_PV_LIMIT_ENTITY)
        if not self.pv_limited or not ent:
            return
        inverter = self._limit_entity(ent)
        if inverter is None:
            return  # try again when it is back
        if inverter.is_switch:
            target, done = None, inverter.is_on
        else:
            target = self._full_power(inverter)
            done = inverter.shows(target)
        sw = (self.pv_restore_for or {}).get("switch")  # the switch we turned on for our limit
        sw_state = self.hass.states.get(sw or "")
        sw_on = sw_state is not None and sw_state.state == "on"
        if not self.active and self._pv_release_n >= PV_RELEASE_TRIES:
            done, sw_on = True, False  # sent often enough: what it shows now is someone else's choice
        if done and not sw_on:  # the inverter shows it: only now is the limit given back
            self.pv_limited = False
            self.pv_restore = self.pv_restore_for = None
            self._pv_release_n = 0
            self.limiter = self.new_limiter()
            self._schedule_save()
            return
        if time.monotonic() - self._pv_release_t < 30 and not force:
            return  # sent a moment ago: wait for the inverter to show it before sending again
        try:
            if inverter.is_switch:
                await call_service(self.hass, "switch", "turn_on", {"entity_id": ent}, blocking=False)
            elif not done:
                await call_service(self.hass, inverter.domain, "set_value", {"entity_id": ent, "value": target}, blocking=False)
            if sw_on:
                await call_service(self.hass, sw.split(".", 1)[0], "turn_off", {"entity_id": sw}, blocking=False)
        except Exception as err:  # noqa: BLE001 - try again next time
            _LOGGER.warning("Giving the solar inverter its power back failed: %s", err)
            return
        self._pv_release_t = time.monotonic()
        self._pv_release_n += 1

    def _full_power(self, inverter: LimitEntity) -> float:
        """What the limit goes back to, in the entity's unit: what it was before ours (also 0 %), else its maximum."""
        top, peak = inverter.top, self._solar_peak_w()
        if self.pv_restore is not None:
            return self.pv_restore
        if top is not None:
            return top
        return 100.0 if inverter.unit == "%" else peak / 1000 if inverter.unit == "kW" else peak

    # ------------------------------------------------------------- the limiter and the dashboard
    def new_limiter(self) -> SolarLimiter:
        c = self.conf
        return SolarLimiter(_f(c, "tune_curtail_export_w"), _f(c, "tune_curtail_start_s"), _f(c, "tune_curtail_write_s"),
                            _f(c, "tune_curtail_switch_min") * 60)

    def solar_limit_info(self) -> dict | None:
        """For the dashboard: is the inverter limited now, why, and to how much."""
        if not self.conf.get(CONF_PV_LIMIT_ENTITY) or not self.conf.get(CONF_PV_LIMIT_ON, True):
            return None
        lim = self.limiter
        return {"state": lim.state, "reason": lim.reason, "limit_w": round(lim.limit_w) if lim.limit_w is not None else None,
                "entity": self.conf.get(CONF_PV_LIMIT_ENTITY), "peak_w": round(self._solar_peak_w())}
