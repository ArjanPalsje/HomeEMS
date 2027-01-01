"""The EV chargers: which car, how much current, phases and starts."""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import partial
import logging
import math
import time
from typing import Any

from homeassistant.util import dt as dt_util

from ..adapters import read, reported_at
from ..adapters.charger import CHARGING_W
from ..const import (
    CONF_EV_NEGATIVE_CHARGE, CONF_EV_SUN_PAST_GOAL, CONF_EV_SUN_SLACK_W, CONF_EV_CALENDAR_GEOCODE, ENERGY_COUNTER, DEPARTURE_DAY_LATER,
    DEPARTURE_NEXT, CONF_BATTERY_MAY_SUPPLY, CONF_V2X_EFFICIENCY, CONF_BATTERY_CHARGES_CAR, CONF_CHARGER_POWER, CONF_ENABLE_ENTITY,
    CONF_CHARGER_ENERGY, CONF_EV_SOLAR_PRIORITY, CONF_NEGATIVE_LOADS, CONF_MAX_A, CONF_MIN_A, CONF_EV_SOC_ENTITY,
)
from ..core.ev import (
    EV_MODE_FAST, EV_MODE_NORMAL, EV_MODE_OFF, EV_MODE_SOLAR, METER_LATE_S, STOP_SOC_LEAST, STOP_SOC_PAST,
    SUN_HYBRID, SUN_STANDARD, immediate_cost, sun_with_car,
)
from ..core.phases import FULL, KEEP, POWER, ROOM, SUN
from ..core.wording import is_dutch, money_sign
from ..ev_notify import TAG_WAIT_S
from .common import (
    ADOPT_WAIT_S, BAT_RAISE_WINDOW_S, CAR_ID_WAIT_S, CAR_PLUG_MATCH_S, CAR_HAS_ENOUGH, CAR_RESUME_S, CARD_SETTLE_S, CHARGER_JUMP_W,
    CHARGER_RAISE_WINDOW_S, CHARGER_RATIO_MIN_S, CHARGER_RISE_GRACE_S, CHARGE_ON_DONE_S, CHARGE_ON_METER_S,
    CONNECTION_LOST_S, FIRST_PLAN_WAIT_S, OFFLINE_SHOW_S, PLUG_FLICKER_S, TAG_BEFORE_PLUG_S, TARGET_SLACK_PCT,
    ChargerRuntime, HOLD_SETTLE_S, LOAD_PENDING_S, START_LAG_DEFAULT_S, START_LEAD_MAX_S, START_WATCH_S,
    UNPLUG_FORGET_S, VehicleRuntime, _f, _norm_tag,
)

_LOGGER = logging.getLogger(__name__)


# charging from the grid for the price or the mode: what a price limit holds back
PRICE_REASONS = (EV_MODE_NORMAL, EV_MODE_FAST, "planned", "no_plan")
# a start that is planned or asked for, not one on the sun
ASKED_REASONS = (*PRICE_REASONS, "charge_on", "below_min_soc", "priority_kwh")


@dataclass(frozen=True)
class ChargerReading:
    """What the charger's meters say in this step."""

    power: float | None  # W (below zero: the car gives power back); None: not known
    kwh: float | None  # its kWh meter
    by_counter: bool  # the session's energy comes from that meter
    session_kwh: float  # what went into the car since the last step

    @property
    def watts(self) -> float:
        return self.power or 0.0

    @property
    def charging(self) -> bool:
        return self.watts > CHARGING_W


@dataclass(frozen=True)
class CarSun:
    """What the sun gives a car in this step."""

    surplus_w: float  # the surplus it may have, without the blips
    current_a: float  # the current that comes to, also when it is too little to charge on
    alone_a: float  # what charging on the sun alone would be (0: not enough for it)
    start_s: float  # how long there must be enough before it starts
    stop_s: float  # how long it goes on with too little


@dataclass(frozen=True)
class ChargerWant:
    """What a car should have now, before the room on the connection."""

    current_a: float
    reason: str
    phases: str  # what that asks of a charger that can switch phases (``core.phases``: FULL, POWER, SUN or KEEP)


class ChargerPart:
    """The EV chargers: which car, how much current, phases and starts. A part of :class:`..runtime.HomeEMSRuntime`."""

    # ------------------------------------------------------------- chargers
    def _watch_reachable(self, now: float, ch: ChargerRuntime) -> None:
        """Whether the charger answers at all (a network failure, its power gone)."""
        if ch.adapter.reachable():
            if ch.offline:
                _LOGGER.info("%s answers again after %.0f s", ch.name, now - (ch.offline_since or now))
                self.request_replan()
            ch.offline_since, ch.offline = None, False
            return
        ch.offline_since = ch.offline_since or now
        if not ch.offline and now - ch.offline_since >= OFFLINE_SHOW_S:
            ch.offline = True
            _LOGGER.warning("%s does not answer: its session is kept until it does", ch.name)

    async def _control_charger(
        self, now: float, ch: ChargerRuntime, grid_w: float, phase_i: list[float], battery_w: float,
        battery_sun_w: float | None = None,
    ) -> None:
        """One control step: what is plugged in and measured, what the car may have now, and the command for that.

        ``battery_w``: the battery's measured power, for what is booked; ``battery_sun_w``: what it takes from the sun
        or gives now, also when only its setpoint tells (None: the same)."""
        if battery_sun_w is None:
            battery_sun_w = battery_w
        self._watch_connection(now, ch)
        self._turn_session(now, ch)
        self._sync_charger_range(ch)
        self._apply_charger_max(ch)
        ps = ch.phase_switch
        if ps is not None and ps.target is None and (shown := ch.adapter.phases_shown()) is not None and shown != ps.active:
            ch.use_phases(shown)  # switched elsewhere (its app, a restart): before anything counts with them
        ch.km_ready = self.km_ready(ch)
        ch.car_known = self.car_known(ch)
        seen = self._read_charger(now, ch, grid_w, battery_w)
        if ch.v2x is not None:
            ch.v2x.meter(now, grid_w)
            ch.v2x.want_w = ch.v2x.export_w = 0.0  # decided again below, when it may
        self._learn_reaction(now, ch, seen.power)
        if ch.offline_since is not None and not ch.adapter.writable() and not (ch.v2x is not None and ch.adapter.discharging):
            self._let_go_unreachable(now, ch)
            return
        if not ch.adopted:
            ch.first_t = ch.first_t or now
            if seen.power is None and ch.conf.get(CONF_CHARGER_POWER) and now - ch.first_t < ADOPT_WAIT_S:
                return  # just started, the charger is not there yet: a car that charges must not be paused for it
            ch.adopted = True
            self._adopt_charging(now, ch, seen.power)
        # a reaction test only under the normal stop conditions: off, paused or unplugged stop it (below)
        if ch.connected and ch.mode != EV_MODE_OFF and not ch.paused and await self._response_test_charger(now, ch, phase_i):
            return
        self._stop_response_test(now, ch)
        if not ch.connected or ch.mode == EV_MODE_OFF or ch.paused:
            if ch.phase_switch is not None:
                ch.phase_switch.cancel()
            await self._charge_nothing(
                now, ch, phase_i, "not_connected" if not ch.connected else "paused" if ch.paused else "mode_off")
            return
        v = self._voltage()
        dt = now - ch.last_t if ch.last_t else 0.0
        ch.last_t = now
        if self.active and ch.current_a > 0 and dt < 10:
            ch.power_ratio.observe(seen.power, ch.current_a * v * ch.phases, dt, settle_s=60)
            ch.check.observe(seen.power, ch.current_a * v * ch.phases, dt)
        per_amp_w = v * ch.phases * self.charger_ratio(ch)
        ch.adapter.watts_per_amp = v * ch.phases
        surplus = self._steady_surplus(now, ch, self._surplus_for_car(now, ch, grid_w, battery_sun_w, seen.watts), seen, per_amp_w)
        self._watch_car_stop(now, ch, seen.power, dt if dt < 10 else 0.0)
        sun = self._sun_for_car(now, ch, surplus, per_amp_w)
        if self.identifying_car(ch, now):
            # which car is plugged in is not known yet (its tag comes a moment later): nothing yet, also no
            # fallback charging of the charger; the plan follows once the car is known
            await self._charge_nothing(now, ch, phase_i, "identifying_car")
            return
        if not self.active and seen.charging:
            ch.settle_t = now - CARD_SETTLE_S  # it started by itself while the control is off: no start to hold back
        if self.card_settling(ch, now):
            await self._charge_nothing(now, ch, phase_i, "card_settling")
            return
        target_reached = self._target_reached(ch)
        if ch.charge_on and dt < 10:
            self._watch_charge_on(now, ch, seen, dt)
        want = self._charger_wants(now, ch, seen, sun, target_reached, per_amp_w)
        if ch.phase_switch is not None and await self._phase_step(now, ch, want, sun.surplus_w, seen.power):
            return
        await self._steer_charger(now, ch, want, sun, seen, grid_w, battery_w, phase_i)

    def _watch_connection(self, now: float, ch: ChargerRuntime) -> None:
        """Whether a car is plugged in (``ch.connected``); as it was while the charger or its sensor does not tell."""
        ch.connected = ch.adapter.connected()
        self._watch_reachable(now, ch)
        if ch.offline_since is not None:
            # off the network: nothing tells that the car left, so it, its session and its departure stay until the
            # charger answers again
            ch.connected, ch.unknown_since = ch.was_connected or ch.connected, now
        elif ch.adapter.connection_known():
            ch.unknown_since = None
        elif ch.was_connected:
            # only the connection sensor says nothing: the car is still there, its session goes on (for a while)
            ch.unknown_since = ch.unknown_since or now
            ch.connected = now - ch.unknown_since < CONNECTION_LOST_S

    def _turn_session(self, now: float, ch: ChargerRuntime) -> None:
        """A car plugged in or unplugged since the last step: the session that ended is booked, a new one begins, and
        what was asked for the car that was there is forgotten. Then which car it is."""
        if not ch.connected and ch.was_connected:
            self._book_ev_session(now, ch)
            ch.session_prices = []
        if ch.connected and not ch.was_connected:
            ch.session_kwh = ch.session_cost = ch.session_solar_kwh = 0.0  # a new charging session
            ch.session_prices = []
            ch.session_energy.start()
            ch.slot_hold = None  # a quarter held is of the session it was given to
            ch.session_start = now
            if not self._card_stayed(now, ch):
                ch.settle_t = now
            ch.tag_held = None
            ch.adapter.plugged_in()
            self._set_car(ch, None)  # which car: its tag tells (often a moment after plugging in)
        if ch.connected != ch.was_connected:
            ch.car_manual = None  # chosen for the car that was there
            ch.charge_on, ch.charge_on_idle_s = False, 0.0  # charging on is for the car plugged in when asked
            ch.car_stop.reset()
            ch.draw_limit.reset()
            ch.no_sun()
            if not ch.connected and ch.departure_day == DEPARTURE_DAY_LATER:  # 'a day later' was for that charge
                ch.departure_day, ch.departure_at = DEPARTURE_NEXT, None
            ch.unplugged_t = None if ch.connected else now
            ch.forget_departure()
        # a state of charge entered by hand was for this charge: once the car has been away a minute (not a
        # flicker of the plug sensor) back to the energy target, until a new one is entered (also before it is back)
        if (not ch.connected and ch.unplugged_t is not None and now - ch.unplugged_t >= UNPLUG_FORGET_S
                and ch.soc.left(ch.unplugged_t)):
            self.request_replan()
            self._schedule_save()
        ch.was_connected = ch.plug_seen = ch.connected
        if ch.connected:
            self._pick_car(ch)

    def _read_charger(self, now: float, ch: ChargerRuntime, grid_w: float, battery_w: float) -> ChargerReading:
        """The charger's meters and the cars' own sensors, into everything that follows them: each car's state of
        charge, the start under way, what the car takes at most, and the session with its cost."""
        soc, reported = ch.adapter.soc()
        ch.own_soc.reading(now, soc, reported)
        self._car_sensors(ch.conf, ch.own_soc, ch.own_range, soc)
        cars = self._cars_of(ch)
        for car in cars:
            car_soc = None
            if car.conf.get(CONF_EV_SOC_ENTITY):  # each car's own reading, also while it is away
                car_soc = read(self.hass, car.conf[CONF_EV_SOC_ENTITY])
                car.soc.reading(now, car_soc, reported_at(self.hass.states.get(car.conf[CONF_EV_SOC_ENTITY])))
            self._car_sensors(car.conf, car.soc, car.range, car_soc)
        kwh = ch.adapter.energy_kwh()
        power = ch.adapter.power_w()
        if power is not None:
            if ch.last_power_w is not None and abs(power - ch.last_power_w) >= CHARGER_JUMP_W:
                ch.power_jump_t = now
            ch.last_power_w = power
        self._watch_start(now, ch, power)
        ch.draw_limit.step(now, ch.current_a, self._car_draws_a(ch),
                           ch.controller.config.response_s + _f(self.conf, "tune_car_wake_s"))
        if power is not None and power > CHARGING_W:
            ch.draw_t = now
        for est in [ch.own_soc] + [car.soc for car in cars]:
            if est is ch.soc:
                est.discharge_efficiency = _f(ch.conf, CONF_V2X_EFFICIENCY)
                est.meter(kwh)
                est.power(now, power)
            else:
                est.idle_meter(kwh)  # the energy goes to the car charging now, not to this one
        # this session's energy: from the charger's kWh meter when it has one (a reset or a gap counts once), else
        # from its power; counted also while paused (a car that charges anyway)
        by_counter = self._session_by_counter(ch)
        kwh_now = 0.0
        if ch.connected:
            kwh_now = ch.session_energy.update(now, kwh if by_counter else None,
                                               power if not by_counter or kwh is None else None)
        else:
            ch.session_energy.idle(kwh if by_counter else None)
        if ch.connected and self.import_price is not None and (
                not ch.session_prices or ch.session_prices[-1][1] != self.import_price):
            ch.session_prices.append((now, self.import_price))
            del ch.session_prices[:-3000]
        if kwh_now > 0:
            self._add_to_session(ch, kwh_now, grid_w, battery_w)
        return ChargerReading(power, kwh, by_counter, kwh_now)

    def _add_to_session(self, ch: ChargerRuntime, kwh: float, grid_w: float, battery_w: float) -> None:
        """Energy that went into the car: onto its session, with what it cost by where it came from (the grid, the home
        battery, the sun)."""
        ch.session_kwh += kwh
        # what all chargers use together: two cars do not each pay for the same power from the grid. Without a
        # power meter: what the current given comes to
        v = self._voltage()
        used = sum(max(0.0, w) if (w := c.adapter.power_w()) is not None
                   else max(c.current_a, c.controller.limits.min_current_a) * v * c.phases
                   for c in self.chargers.values() if c.connected)
        from_grid = min(1.0, max(0.0, grid_w) / max(1.0, used))
        from_bat = min(1.0 - from_grid, max(0.0, -battery_w) / max(1.0, used))  # the rest came from the sun
        price = self.import_price
        if ch.session_energy.caught_up:
            # charged while Home Assistant was away: from what is not known, so from the grid, at the last price
            from_grid, from_bat = 1.0, 0.0
            price = price if price is not None or not ch.session_prices else ch.session_prices[-1][1]
        sun = 1.0 - from_grid - from_bat
        sun_price = max(0.0, self.export_price or 0.0)
        bat_price = self.battery.ledger.average if self.battery is not None else None
        ch.session_solar_kwh += kwh * sun
        ch.session_cost += kwh * (from_grid * (price or 0.0) + sun * sun_price
                                  + from_bat * (bat_price if bat_price is not None else sun_price))

    def _let_go_unreachable(self, now: float, ch: ChargerRuntime) -> None:
        """Nothing arrives at the charger, and what it does is not known: no commands and no decisions until it
        answers; what it does then is taken over (as after a start)."""
        self._stop_response_test(now, ch)
        ch.adopted, ch.first_t, ch.start_sent_t, ch.wanted_a = False, None, None, 0.0
        ch.no_sun()
        if ch.offline:
            ch.reason = "unreachable"

    async def _charge_nothing(self, now: float, ch: ChargerRuntime, phase_i: list[float], reason: str) -> None:
        """No charging now, for this reason: the planned quarter and the sun are let go, and the charger is paused."""
        ch.slot_hold = None
        ch.no_sun()
        ch.wanted_a, ch.reason = 0.0, reason
        new = ch.controller.step(now, free_a=self._free_for_charger(now, ch, phase_i), wanted_a=0.0)
        await self._apply_charger(ch, new)

    def _surplus_for_car(self, now: float, ch: ChargerRuntime, grid_w: float, battery_sun_w: float, charger_w: float) -> float:
        """The solar surplus this car may have at this moment (W), its own power counted in: what those before it in
        the order set left, else the meter, with or without what the home battery takes or could take."""
        # (what another car gives back is no sun)
        grid_without_car = grid_w - charger_w + sum(c.v2x.power_w for c in self.chargers.values()
                                                    if c is not ch and c.v2x is not None)
        surplus = -grid_without_car
        shared = self._sun_avail.get(ch.subentry_id) if self._sun_avail is not None else None
        if shared is not None:
            # the order set: what those before it left (the car's own power counted in when it runs on the sun)
            surplus = shared + (0.0 if ch.subentry_id in self._sun_counted else charger_w)
        elif ch.conf.get(CONF_EV_SOLAR_PRIORITY):
            surplus += max(0.0, battery_sun_w)
        else:
            surplus -= self._battery_sun_room(now, battery_sun_w)  # the home battery takes the sun first
        if battery_sun_w < 0 and shared is not None:
            if self.battery_may_charge_car(ch):
                surplus += -battery_sun_w  # the shared pool left the discharge out; this car may have the battery's help
        elif battery_sun_w < 0 and not self.battery_may_charge_car(ch):
            surplus -= -battery_sun_w  # export from a discharging battery is not sun for the car
        return surplus

    def _steady_surplus(self, now: float, ch: ChargerRuntime, surplus: float, seen: ChargerReading, per_amp_w: float) -> float:
        """That surplus without the blips: over the window of the way the car follows the sun (``ch.sun``), and with a
        car that was just given another current counted at what it will take."""
        lim = ch.controller.limits
        sun_mode = ch.sun_mode
        ch.sun.window_s = _f(self.conf, "tune_sun_window_s" if sun_mode == SUN_STANDARD else "tune_sun_quick_s")
        if sun_mode != SUN_STANDARD and seen.power is not None and ch.current_a >= lim.min_current_a:
            started = ch.controller.started_t
            if (now - ch.power_jump_t < METER_LATE_S or now - ch.controller.last_change_t < max(METER_LATE_S, ch.controller.config.response_s)
                    or (not seen.charging and started is not None and now - started < _f(self.conf, "tune_car_wake_s"))):
                surplus = sun_with_car(surplus, ch.current_a * per_amp_w, seen.watts)
        steady = ch.sun.add(now, surplus)
        if sun_mode != SUN_STANDARD and ch.current_a < lim.min_current_a:
            steady = min(steady, surplus)  # waiting for the sun: any moment without enough of it starts the wait again
        return steady

    def _sun_for_car(self, now: float, ch: ChargerRuntime, surplus: float, per_amp_w: float) -> CarSun:
        """The current the sun gives the car, as the way chosen to follow it says. Keeps the clocks of a dip
        (``ch.sun_bridge``) and of whose the sun is, the car's or the home battery's (``ch.sun_hold``)."""
        lim = ch.controller.limits
        sun_mode = ch.sun_mode
        quick_s = _f(self.conf, "tune_sun_quick_s")
        solar_a = max(0.0, surplus) / per_amp_w
        # how little the sun may be short of the current it charges at (or needs to start) and still be enough
        slack_a = 0.5 if sun_mode == SUN_STANDARD else _f(ch.conf, CONF_EV_SUN_SLACK_W) / per_amp_w
        if sun_mode != SUN_STANDARD and 0 < lim.min_current_a - solar_a <= slack_a:
            solar_a = lim.min_current_a
        running = ch.sun_run and ch.current_a >= lim.min_current_a
        if not running or sun_mode != SUN_HYBRID:
            ch.sun_bridge.reset()
        elif ch.sun_bridge.step(now, lim.min_current_a * per_amp_w - surplus, slack_a * per_amp_w, ch.sun_curve(),
                                ch.sun_delays()[0], quick_s / 2):
            ch.sun_bridge.reset()
            solar_a, running = 0.0, False  # too little sun for longer than it may last
            ch.sun_hold.has = False  # the battery's now, also when it charges on for another reason
        # the battery leaves the sun to a car before it in the order, whatever it charges for
        start_s, stop_s = ch.sun_delays()
        ch.sun_hold.step(now, ch.current_a >= lim.min_current_a and self._sun_before_battery(ch.subentry_id), running,
                         lim.min_current_a * per_amp_w - surplus, slack_a * per_amp_w,
                         ch.sun_curve() if sun_mode == SUN_HYBRID else None, start_s, stop_s, quick_s / 2)
        if ch.car_stop.no_sun(now):
            solar_a, running = 0.0, False  # full by its own limit: the sun is for the others
        elif running:
            if ch.current_a - slack_a <= solar_a < ch.current_a:
                solar_a = ch.current_a  # around a whole amp: not up and down all the time
            # too little sun now: down to the minimum, and a stop only after the stop delay (or as the way chosen says)
            solar_a = max(solar_a, 0.1)
        return CarSun(surplus, solar_a, solar_a if running or solar_a >= lim.min_current_a else 0.0, start_s, stop_s)

    @staticmethod
    def _target_reached(ch: ChargerRuntime) -> bool:
        """At its goal: the state of charge, or without one the energy asked for in this session."""
        soc = ch.soc.soc
        return (soc >= ch.goal_soc - TARGET_SLACK_PCT if soc is not None
                else ch.energy_target_kwh > 0 and ch.session_kwh >= ch.energy_target_kwh)

    def _watch_charge_on(self, now: float, ch: ChargerRuntime, seen: ChargerReading, dt: float) -> None:
        """Charging on by hand ends (``ch.charge_on``) once the car stops taking power while offered current: it is
        full (its own limit)."""
        offered = (ch.current_a >= ch.controller.limits.min_current_a
                   and now - ch.controller.last_change_t > ch.controller.config.response_s)
        if not offered or (seen.power >= CHARGING_W if seen.power is not None else seen.session_kwh > 0):
            ch.charge_on_idle_s = 0.0
        elif seen.power is not None:
            ch.charge_on_idle_s += dt
        elif seen.by_counter and seen.kwh is not None:
            # only the kWh meter tells, in steps that can take minutes: the time counts for less
            ch.charge_on_idle_s += dt * CHARGE_ON_DONE_S / CHARGE_ON_METER_S
        if ch.charge_on_idle_s >= CHARGE_ON_DONE_S:
            ch.charge_on, ch.charge_on_idle_s = False, 0.0
            self._schedule_save()

    def _charger_wants(self, now: float, ch: ChargerRuntime, seen: ChargerReading, sun: CarSun, target_reached: bool,
                       per_amp_w: float) -> ChargerWant:
        """What the car should have now and why, before the room on the connection. Commands nothing; it does keep
        ``ch.limit_hold`` (at the hard limit) and ``ch.slot_hold`` (the planned quarter it charges in)."""
        lim = ch.controller.limits
        soc = ch.soc.soc
        # just (re)started and it charges: it goes on until what decides about it (a plan, the price) is there
        resumed = seen.charging and ch.current_a >= lim.min_current_a and now - self._start_t < FIRST_PLAN_WAIT_S
        if ch.hard_limit_reached():
            want = ChargerWant(0.0, "hard_limit", KEEP)
        elif soc is not None and ch.min_soc > 0 and soc < ch.min_soc:
            want = ChargerWant(lim.max_current_a, "below_min_soc", FULL)
        elif ch.charge_on:
            # asked by hand: the estimate may be off, so charge at full power until the car itself stops
            want = ChargerWant(lim.max_current_a, "charge_on", FULL)
        elif soc is None and ch.priority_kwh > 0 and ch.session_kwh < ch.priority_kwh:
            # without a state of charge: the first kWh of a session right away
            want = ChargerWant(lim.max_current_a, "priority_kwh", FULL)
        elif (neg_a := self._ev_negative_a(ch, soc, sun.alone_a)) > 0:
            want = ChargerWant(neg_a, "negative_price", FULL if (self.import_price or 0.0) < 0 else SUN)
        elif ch.mode == EV_MODE_SOLAR:
            want = (ChargerWant(0.0, "full", KEEP) if soc is not None and soc >= 99.5
                    else ChargerWant(sun.current_a, "solar", SUN))
        elif target_reached:
            past = self._sun_past_goal(ch)
            want = (ChargerWant(sun.alone_a, "solar", SUN) if past and sun.alone_a > 0
                    else ChargerWant(0.0, "target_reached", SUN if past else KEEP))
        elif ch.mode in (EV_MODE_NORMAL, EV_MODE_FAST):
            want = ChargerWant(lim.max_current_a, ch.mode, FULL)
        else:
            want = self._wants_by_plan(now, ch, seen, sun, resumed, per_amp_w)
        if (ch.price_cap > 0 and (not resumed if self.import_price is None else self.import_price > ch.price_cap)
                and want.reason in PRICE_REASONS):
            # above the price limit, or the price unknown (missing, expired): only what the sun gives; the limit
            # lets grid charging through only on a price known to be under it
            want = ChargerWant(sun.alone_a, "solar" if sun.alone_a else "price_above_cap", SUN)
        return replace(want, current_a=min(want.current_a, lim.max_current_a))  # the sun can give more than is set for it

    def _wants_by_plan(self, now: float, ch: ChargerRuntime, seen: ChargerReading, sun: CarSun, resumed: bool,
                       per_amp_w: float) -> ChargerWant:
        """Smart charging: the planned quarter, with the sun when that gives more, and without a plan at full power from
        the last moment to be ready in time. Keeps ``ch.slot_hold``."""
        lim = ch.controller.limits
        planned_w = self._planned_w(now, ch, seen, resumed, per_amp_w)
        # up to whole amps, but not for a rounding difference: the plan's maximum (16 A in W) back to amps can come
        # out a hair above 16 (the learned charger ratio moves a little between plan and now), which is not 17 A
        planned_a = min(lim.max_current_a, math.ceil(planned_w / per_amp_w - 0.05)) if planned_w > 0 else 0.0
        if planned_a and planned_a < lim.min_current_a:
            planned_a = lim.min_current_a
        if self.plan_error is not None and ch.latest_start is not None and now >= ch.latest_start:
            return ChargerWant(lim.max_current_a, "no_plan", FULL)  # waiting for prices any longer: not ready in time
        if planned_a:
            return ChargerWant(max(planned_a, sun.alone_a), "planned", POWER)
        return ChargerWant(sun.alone_a, "solar" if sun.alone_a else "waiting_for_cheap_slot", SUN)

    def _planned_w(self, now: float, ch: ChargerRuntime, seen: ChargerReading, resumed: bool, per_amp_w: float) -> float:
        """The power planned for now (W), also in a quarter that a new plan dropped halfway (``ch.slot_hold``, kept
        here) and in the lead before the next one."""
        planned_w = next((w for s, e, w in ch.plan_power if s <= now < e), 0.0)
        if resumed and not ch.plan_power and not (
                self.plan is not None and self.plan.valid and ch.subentry_id in self.plan.ev):
            # no plan for this car yet (the first one often finds no prices: their sensor starts later)
            planned_w = ch.current_a * per_amp_w
        # charging in a planned quarter: a new plan halfway (a price, a forecast, a reading changed) does not stop
        # it until the quarter ends; stopping and starting again costs more than the rest of the quarter saves
        hold = ch.slot_hold
        if hold is not None and (not hold[0] <= now < hold[1] or hold[3] != ch.session_start):
            hold = ch.slot_hold = None  # its quarter is over, or it was given to another session
        settled = (ch.session_start is not None and now - ch.session_start >= HOLD_SETTLE_S
                   and now - self._start_t >= HOLD_SETTLE_S)
        if planned_w > 0 and seen.charging and settled:
            slot = next(((s, e, w) for s, e, w in ch.plan_power if s <= now < e), None)
            if slot is not None:
                ch.slot_hold = (*slot, ch.session_start)
        elif planned_w <= 0 and hold is not None:
            planned_w = hold[2]
        if planned_w <= 0 and not seen.charging:
            # the next planned quarter is about to begin: switched on a little earlier (what a start took the last
            # times), so the car draws power from the quarter's start and not half a minute later
            lead = self._start_lead_s(ch)
            planned_w = next((w for s, e, w in ch.plan_power if now < s <= now + lead and w > 0), 0.0)
        return planned_w

    async def _steer_charger(self, now: float, ch: ChargerRuntime, want: ChargerWant, sun: CarSun, seen: ChargerReading,
                             grid_w: float, battery_w: float, phase_i: list[float]) -> None:
        """What is wanted, within the room on the connection, to the charger; a car that is not to charge may give power
        instead (``ch.v2x``). Sets ``ch.wanted_a``, ``ch.reason`` and ``ch.sun_run``."""
        lim = ch.controller.limits
        ch.wanted_a, ch.reason = want.current_a, want.reason
        if ch.car_stop.done and not seen.charging and want.reason not in ("target_reached", "hard_limit", "full", "charge_on"):
            ch.reason = "car_full"  # still offered what was planned, for when it goes on
        if (ch.v2x is not None and want.current_a <= 0
                and want.reason in ("waiting_for_cheap_slot", "target_reached", "hard_limit")):
            if ch.v2x.decide(now, grid_w, battery_w, phase_i) > 0:
                ch.reason, ch.v2x.instead_of = "discharging", want.reason
        free = self._free_for_charger(now, ch, phase_i)
        fuse_free = self._free_for_charger(now, ch, phase_i, limited=False) if ch.current_a < lim.min_current_a else None
        own = ch.power_buffer.last()
        own_a = (max(0.0, own.value) / (self._voltage() * ch.phases * self.charger_ratio(ch))
                 if own is not None and ch.power_buffer.fresh(now) else None)
        # a start that is planned or asked for (not the sun): no waiting time to see the room stays (that guards
        # against a passing cloud); the connection's own checks (calm grid, the wait after a stop) still apply
        new = ch.controller.step(now, free_a=free, wanted_a=want.current_a, charger_a_measured=own_a,
                                 quick=want.reason in ASKED_REASONS, start_delay_s=sun.start_s, stop_delay_s=sun.stop_s,
                                 fuse_free_a=fuse_free)
        ch.sun_run = new >= lim.min_current_a and (
            want.reason == "solar" or (want.reason == "negative_price" and want.current_a <= sun.alone_a))
        await self._apply_charger(ch, new)

    async def _phase_step(self, now: float, ch: ChargerRuntime, want: ChargerWant, surplus: float, power: float | None) -> bool:
        """One phase or all of them, for what is wanted now. True: a switch is going on, which pauses the charger and is
        all that happens in this step."""
        ps = ch.phase_switch
        assert ps is not None
        if not (self.active and ch.phase_auto):
            ps.cancel()
        shown = ch.adapter.phases_shown()
        if ps.target is None:
            if not (self.active and ch.phase_auto) or shown is None or not ch.adapter.can_pause() or (
                    ch.v2x is not None and ch.v2x.giving):
                return False
            lim = ch.controller.limits
            v = self._voltage()
            kind, watts = want.phases, 0.0
            if kind == POWER:
                watts = max(next((w for s, e, w in ch.plan_power if s <= now < e), 0.0),
                            ch.slot_hold[2] if ch.slot_hold else 0.0) or next((w for s, _e, w in ch.plan_power if s > now), 0.0)
                kind = POWER if watts > 0 else KEEP  # no plan yet (a restart): what charges goes on as it is
            elif kind == SUN:
                watts = max(0.0, surplus)
            asked, low = math.inf if kind == FULL else watts, lim.min_current_a * v * ps.many
            if kind in (POWER, FULL) and asked >= low * 0.97 and (ps.active != 1 or asked > lim.max_current_a * v + 1):
                # meant for all phases: when the import limit leaves too little for them, one phase still charges
                room = self.extras.charger_room_w(now, ch, max(0.0, power) if power is not None else ch.current_a * v * ch.phases)
                if room is not None and (room < low * 1.05 or (ps.room_short and ps.active == 1)):
                    kind, watts = ROOM, room
            phases = ps.wanted(now, kind, watts, lim.min_current_a, lim.max_current_a, v)
            ps.room_short = kind == ROOM and 1 in (ps.active, phases)
            charging = (power or 0.0) > CHARGING_W
            if phases == ps.active or not ps.may_start(now, charging):
                return False
            ps.begin(now, phases)
        ch.wanted_a, ch.reason = 0.0, "switching_phases"
        ch.controller.current_a = 0.0
        await self._apply_charger(ch, 0.0)
        step = ps.step(now, power > CHARGING_W if power is not None else None, shown)
        if step == "write":
            key = f"phases:{ch.subentry_id}"
            if not self._write_busy(key):
                await self._write_latest(key, partial(self._write_phases, ch, ps.target))
        elif step == "done" and ps.fault is None:
            ch.use_phases(ps.active)
            ch.controller.last_change_t = now
        if ps.fault:
            _LOGGER.warning("%s: switching between one and all phases failed (%s)", ch.name, ps.fault)
        return True

    @staticmethod
    async def _write_phases(ch: ChargerRuntime, target: int) -> bool:
        ok = bool(await ch.adapter.async_set_phases(target))
        ps = ch.phase_switch
        if ps is not None and ps.target == target and ps.sent_t is None:  # still the switch that is going on
            ps.written(time.time(), ok)
        return ok

    def set_charger_trips(self, subentry_id: str, values: dict[str, Any], consent: bool = False) -> None:
        """Reminders and trips set on the dashboard: into the charger's settings (Home Assistant then reloads
        HomeEMS, as after the settings form). An empty calendar, word or list of persons removes the setting.

        Looking addresses up at OpenStreetMap sends the location of an event there: it is switched on only with the
        user's explicit consent (`consent`), kept with its time; switched off, the consent and the addresses looked
        up are removed."""
        from ..const import CONF_EV_CALENDAR_GEOCODE_CONSENT, TRIP_KEYS  # noqa: PLC0415

        if subentry_id not in self.chargers:
            raise ValueError("unknown_charger")
        sub = self.entry.subentries[subentry_id]
        data = dict(sub.data)
        for key, value in values.items():
            if key not in TRIP_KEYS:
                raise ValueError("unknown_setting")
            if value in (None, "", []):
                data.pop(key, None)
            else:
                data[key] = value
        was = bool(sub.data.get(CONF_EV_CALENDAR_GEOCODE))
        if data.get(CONF_EV_CALENDAR_GEOCODE) and not was:
            if not consent:
                raise ValueError("consent_required")
            data[CONF_EV_CALENDAR_GEOCODE_CONSENT] = dt_util.utcnow().isoformat(timespec="seconds")
        elif not data.get(CONF_EV_CALENDAR_GEOCODE):
            data.pop(CONF_EV_CALENDAR_GEOCODE, None)
            data.pop(CONF_EV_CALENDAR_GEOCODE_CONSENT, None)
            if was:
                self.forget_addresses(but=subentry_id)
        if data != dict(sub.data):
            self.hass.config_entries.async_update_subentry(self.entry, sub, data=data)

    def forget_addresses(self, but: str | None = None) -> None:
        """Remove the addresses looked up at OpenStreetMap, unless another charger (than `but`) still has that
        consent."""
        if self._geo and not any(c.conf.get(CONF_EV_CALENDAR_GEOCODE) for sid, c in self.chargers.items() if sid != but):
            self._geo = {}
            self._schedule_save()

    def identifying_car(self, ch: ChargerRuntime, now: float) -> bool:
        """Just plugged in and the car not recognised yet, while its tag can tell (cars set up with a tag entity):
        waiting a moment for it (at most CAR_ID_WAIT_S), rather than planning for a guessed car."""
        if not ch.connected or ch.car is not None or ch.session_start is None or now - ch.session_start >= CAR_ID_WAIT_S:
            return False
        return any(v.tag_entity or v.plug_entity for v in self._cars_of(ch))

    def car_known(self, ch: ChargerRuntime) -> bool:
        """Which car is plugged in is known: plugged in, and recognised by its tag, or no cars set up (the charger's
        own car is the only one). Not plugged in: any car may come, so what a trip needs in % is an estimate."""
        return ch.connected and (ch.car is not None or not self._cars_of(ch))

    def km_ready(self, ch: ChargerRuntime) -> bool:
        """The target can be a range: the car plugged in is known (by its tag, or the charger's own car when no
        cars are set up), and its state of charge and its range (how far a percent goes) are known."""
        # how far a percent goes: learned from the car's range, else from the consumption set (the car's
        # integration may be out for a while)
        if not ch.connected or ch.soc.soc is None or not ch.km_per_pct() or ch.soc.capacity_kwh <= 0:
            return False
        return ch.car is not None or not self._cars_of(ch)

    def _ev_negative_a(self, ch: ChargerRuntime, cur_soc: float | None, solar_a: float) -> float:
        """The current for charging on at a price below zero, past the target: all it can at an import price below
        zero (taking is paid for), what would be delivered at an export price below zero; 0: not now."""
        if not ch.conf.get(CONF_EV_NEGATIVE_CHARGE, True) or not self.conf.get(CONF_NEGATIVE_LOADS, True):
            return 0.0
        if cur_soc is not None and cur_soc >= 99.5:
            return 0.0
        if cur_soc is None and ch.hard_limit < 100 and 0 < ch.energy_target_kwh <= ch.session_kwh:
            return 0.0  # a limit that cannot be seen: nothing extra past the energy asked for
        lim = ch.controller.limits
        if self.import_price is not None and self.import_price < 0:
            return lim.max_current_a
        if self.export_price is not None and self.export_price < 0 and (
                solar_a >= lim.min_current_a or (ch.sun_run and ch.current_a >= lim.min_current_a)):
            return solar_a
        return 0.0

    def _sun_past_goal(self, ch: ChargerRuntime) -> bool:
        """Solar surplus goes on to this car past its target, whatever the mode (when set): until it is full or at
        its hard limit. A limit that cannot be seen (no state of charge): not past the energy asked for."""
        if not ch.conf.get(CONF_EV_SUN_PAST_GOAL) or ch.mode == EV_MODE_OFF:
            return False
        soc = ch.soc.soc
        return ch.hard_limit >= 100 if soc is None else soc < min(99.5, ch.hard_limit - 0.2)

    def _watch_car_stop(self, now: float, ch: ChargerRuntime, power: float | None, dt: float) -> None:
        """A car that takes nothing any more of what it is offered stopped by itself: the plan no longer counts on
        it, and where it stopped is remembered for the nights to come. Charging past that point, it is forgotten."""
        if power is None or not self.active:
            return
        soc = ch.soc.soc
        drawing = power > CHARGING_W
        offered = (ch.current_a >= ch.controller.limits.min_current_a
                   and now - ch.controller.last_change_t > ch.controller.config.response_s
                   # waiting for a card, a charger that is away or refuses: that is not the car
                   and ch.tag_wait_t is None and ch.unknown_since is None and ch.limitation is None)
        took = ch.session_kwh >= 0.2 or (
            ch.draw_t is not None and ch.session_start is not None and ch.draw_t >= ch.session_start)
        change = ch.car_stop.step(now, dt, drawing, offered, took)
        if change == "done" and soc is not None and soc >= STOP_SOC_LEAST and ch.session_kwh >= 0.5:
            ch.keep_stop_soc(round(soc, 1) if soc < 98 else None)
        elif drawing and ch.stop_soc is not None and soc is not None and soc > ch.stop_soc + STOP_SOC_PAST:
            ch.keep_stop_soc(None)
            change = "past"
        if change is not None:
            _LOGGER.debug("%s: the car %s at %s %%", ch.name, change, soc)
            self.request_replan()
            self._schedule_save()

    def _session_by_counter(self, ch: ChargerRuntime) -> bool:
        """The session's energy comes from the charger's kWh meter."""
        return self._energy_choice(ch.conf, bool(ch.conf.get(CONF_CHARGER_ENERGY))) == ENERGY_COUNTER

    def _book_ev_session(self, now: float, ch: ChargerRuntime) -> None:
        """A session that ended: what charging at the right moments saved against charging at once at full power."""
        if ch.session_start is None or ch.session_kwh < 0.5 or not ch.session_prices:
            return
        lim = ch.controller.limits
        max_kw = lim.max_current_a * self._voltage() * ch.phases * self.charger_ratio(ch) / 1000
        at_once = immediate_cost(ch.session_prices, ch.session_start, ch.session_kwh, max_kw)
        if at_once is None:
            return
        day = dt_util.as_local(dt_util.utc_from_timestamp(now)).date().isoformat()
        self.ledger.add_ev_session(day, ch.session_kwh, at_once - ch.session_cost)

    def _notify_charger(self, now: float, ch: ChargerRuntime) -> None:
        """Push notifications of plugging in, unplugging and power changes, to the persons of the session's tag."""
        _, tag = self.charger_tag(ch)
        tag = str(tag).strip() if tag else None
        if self.notifier.note_tag(ch.subentry_id, tag):
            self._schedule_save()
        if tag and ch.connected and (ch.tag_wait_t is not None or ch.tag_missing) and (
                self.asks_for_card(ch) is False or self.card_entity(ch) is None):
            # a card again: at once, not at the next look of the minute, or a card lost again before it is not told
            ch.tag_wait_t, ch.tag_missing = None, False
            self.notices.clear(f"tag_{ch.subentry_id}")
        tag = self._session_tag(now, ch, tag)
        car = next((v for v in self._cars_of(ch) if tag and v.has_tag(tag)), None) or ch.car
        v = self._voltage() * ch.phases * self.charger_ratio(ch)
        cost = f"{money_sign(self.hass.config.currency)} {ch.session_cost:.2f}".replace(
            ".", "," if is_dutch(self.hass.config.language) else ".")
        for event, sess_tag, title, message in self.notifier.step(
                now, ch.subentry_id, ch.name, ch.connected, tag, car.name if car else None, ch.current_a,
                ch.current_a * v / 1000, ch.reason, ch.controller.grid_limited, ch.session_kwh,
                cost if ch.session_kwh > 0.01 else None):
            self.notifier.send(ch.subentry_id, sess_tag, event, title, message)

    def _session_tag(self, now: float, ch: ChargerRuntime, tag: str | None) -> str | None:
        """The tag shown, when it is of this session: just after plugging in a charger may still show the last one's.
        Remembered in ``ch.tag_held`` until the car is unplugged, as some show a tag only for a moment."""
        if not ch.connected:
            ch.tag_held = None
            return tag
        if tag is None or tag == ch.tag_held:
            return tag
        st = self.hass.states.get(self.charger_tag(ch)[0] or "")
        start = ch.session_start
        if st is not None and start is not None and now - start < TAG_WAIT_S \
                and st.last_changed.timestamp() < start - TAG_BEFORE_PLUG_S:
            return None
        ch.tag_held = tag
        self._schedule_save()
        return tag

    def _cars_of(self, ch: ChargerRuntime) -> list[VehicleRuntime]:
        return [v for v in self.vehicles.values() if v.charger_id == ch.subentry_id]

    def charger_tag(self, ch: ChargerRuntime) -> tuple[str | None, str | None]:
        """(entity, tag now) of the charger's tag (the card that started the charging): from the cars set up for it,
        else an entity of the charger's own device whose id ends in "_trx" (go-e) or "_id_tag" (OCPP). (None, None): not known."""
        ent = next((v.tag_entity for v in self._cars_of(ch) if v.tag_entity), None)
        if ent is None:
            from homeassistant.helpers import entity_registry as er
            reg = er.async_get(self.hass)
            src = reg.async_get(ch.conf.get(CONF_CHARGER_POWER) or "")
            if src is not None and src.device_id:
                ent = next((e.entity_id for e in er.async_entries_for_device(reg, src.device_id)
                            if e.entity_id.endswith(("_trx", "_id_tag"))), None)
        if ent is None:
            return None, None
        st = self.hass.states.get(ent)
        tag = _norm_tag(st.state) if st is not None else ""
        return ent, (st.state if tag and tag != "0" else None)

    def card_settling(self, ch: ChargerRuntime, now: float) -> bool:
        """Just plugged in at a go-e that asks for a card: a start this soon can cost it the card (``CARD_SETTLE_S``).
        Not for a session without a card ("0"), nor for a car that was charging already when it was first seen."""
        since = ch.session_start if ch.settle_t is None else ch.settle_t
        if not ch.connected or since is None or not 0 <= now - since < CARD_SETTLE_S:
            return False
        st = self.hass.states.get(self.card_entity(ch) or "")
        return st is not None and st.state.strip() != "0"

    def _card_stayed(self, now: float, ch: ChargerRuntime) -> bool:
        """The plug sensor said unplugged for a moment, while the charger kept the card it had: a go-e forgets the card
        of a car that really leaves."""
        st = self.hass.states.get(self.card_entity(ch) or "")
        return (ch.settle_t is not None and ch.unplugged_t is not None and now - ch.unplugged_t <= PLUG_FLICKER_S
                and st is not None and st.state.strip().lower() not in ("null", "none", "", "0", "unknown", "unavailable")
                and st.last_changed.timestamp() < ch.unplugged_t)

    def card_entity(self, ch: ChargerRuntime) -> str | None:
        """The go-e's own entity of the card that started the session. A car may be recognised by another one (a template
        with the card's name), which says nothing about whether the charger still has the card."""
        ent, _tag = self.charger_tag(ch)
        if ent and ent.endswith("_trx"):
            return ent
        from homeassistant.helpers import entity_registry as er
        reg = er.async_get(self.hass)
        for key in (CONF_ENABLE_ENTITY, CONF_CHARGER_POWER):  # the power may come from a meter of its own
            own = reg.async_get(ch.conf.get(key) or "")
            for e in er.async_entries_for_device(reg, own.device_id) if own is not None and own.device_id else ():
                if e.entity_id.endswith("_trx"):
                    return e.entity_id
        return None

    def asks_for_card(self, ch: ChargerRuntime) -> bool | None:
        """Whether the charger itself says that it waits for a card (go-e: its status "access control wait"). None: it
        does not tell."""
        st = self.hass.states.get(self.card_entity(ch) or "")
        if st is not None and st.state.strip().lower() not in ("null", "none", "", "unknown", "unavailable"):
            return False  # it has one: its status may be a moment behind
        says = self.charger_says(ch)
        return None if says is None else "accesscontrol" in "".join(c for c in says.lower() if c.isalpha())

    def charger_says(self, ch: ChargerRuntime) -> str | None:
        """Why a go-e charges or not, in its own words."""
        ent = self.card_entity(ch)
        if ent is None:
            return None
        from homeassistant.helpers import entity_registry as er
        reg = er.async_get(self.hass)
        own = reg.async_get(ent)
        if own is None or not own.device_id:
            return None
        for e in er.async_entries_for_device(reg, own.device_id):
            st = self.hass.states.get(e.entity_id) if e.entity_id.endswith(("_modelstatus_value", "_modelstatus")) else None
            if st is not None and any(c.isalpha() for c in st.state) and st.state not in ("unavailable", "unknown"):
                return st.state
        return None

    def waits_for_tag(self, ch: ChargerRuntime, now: float) -> bool:
        """Plugged in, and no tag (card) held to the charger for it yet. A go-e says so itself ("null"; "0" is a
        session without a card); elsewhere the tag may be empty between two charging runs, so there only just after
        plugging in, or once charging was asked and did not start."""
        if not ch.connected or ch.offline or (ch.adapter.power_w() or 0.0) > CHARGING_W:
            return False
        if ch.reason not in CAR_HAS_ENOUGH and self.asks_for_card(ch):
            return True
        ent, _tag = self.charger_tag(ch)
        st = self.hass.states.get(ent) if ent else None
        value = st.state.strip().lower() if st is not None else None
        if value in ("null", "none", ""):
            if ch.tag_held:
                return ch.tag_missing  # a card was held to it: it only waits for one again when nothing happens
            return str(ent).endswith("_trx") or ch.tag_wait_t is not None or self.identifying_car(ch, now)
        return value == "unknown" and self.identifying_car(ch, now)

    def _pick_car(self, ch: ChargerRuntime) -> None:
        """The car plugged in: chosen by hand, else by the tag it charges with, else the car that says it is plugged
        in; none of these: the one known stays."""
        cars = self._cars_of(ch)
        car = next((v for v in cars if v.subentry_id == ch.car_manual), None)
        car = car or next((v for v in cars if v.charges_now(self.hass)), None)
        if car is None and ch.car is None:
            # one that is plugged in somewhere; more than one: the one that said so when this charger got its car
            plugged = [(v, st) for v in cars if v.plug_entity and (st := self.hass.states.get(v.plug_entity)) is not None
                       and st.state == "on"]
            if len(plugged) > 1 and ch.session_start is not None:
                near = [(abs(st.last_changed.timestamp() - ch.session_start), v) for v, st in plugged]
                near = [x for x in near if x[0] <= CAR_PLUG_MATCH_S]
                car = min(near, key=lambda x: x[0])[1] if near else None
            elif plugged:
                car = plugged[0][0]
        if car is not None:
            self._set_car(ch, car)

    def set_v2x(self, subentry_id: str, on: bool) -> None:
        """The car may give power back, or not for now."""
        ch = self.chargers[subentry_id]
        if ch.v2x is not None and ch.v2x.enabled != on:
            ch.v2x.enabled = on
            self.request_replan()
            self._schedule_save()
            self._notify()

    def set_phase_auto(self, subentry_id: str, on: bool) -> None:
        """HomeEMS chooses between one and all phases, or leaves them as they are."""
        ch = self.chargers[subentry_id]
        if ch.phase_auto != on:
            ch.phase_auto = on
            self.request_replan()
            self._schedule_save()
            self._notify()

    def set_charger_car(self, subentry_id: str, vehicle_id: str | None) -> None:
        """Which car is at the charger, chosen by hand (None: HomeEMS finds out)."""
        ch = self.chargers[subentry_id]
        if vehicle_id is not None and all(v.subentry_id != vehicle_id for v in self._cars_of(ch)):
            raise ValueError("unknown_car")
        ch.car_manual = vehicle_id
        if vehicle_id is None:
            self._set_car(ch, None)
        self._pick_car(ch)
        self._schedule_save()
        self._notify()

    def _set_car(self, ch: ChargerRuntime, car: VehicleRuntime | None) -> None:
        if ch.car is car:
            return
        ch.car = car
        ch.car_stop.reset()
        ch.soc = car.soc if car is not None else ch.own_soc
        if car is not None:
            ch.last_car = car
        self._car_values(ch, car if car is not None and car.own_settings else None)
        self.request_replan()
        self._schedule_save()

    def _car_values(self, ch: ChargerRuntime, car: VehicleRuntime | None) -> None:
        """A car with settings of its own brings its mode, target, departure and so on; the ones of the car (or of
        the charger) before it are kept for the next time. Changed on the dashboard, they are that car's."""
        to = car.subentry_id if car is not None else None
        if to == ch.values_of:
            return
        self.profiles.charger_off(ch.subentry_id)  # what a profile laid over them is not the car's
        was = self.vehicles.get(ch.values_of or "")
        if ch.values_of is None:
            ch.own_values = ch.values()
        elif was is not None:
            was.values = ch.values()
        # a car that charges here for the first time starts with the charger's values
        ch.load_values((car.values or ch.own_values) if car is not None else ch.own_values)
        ch.values_of = to
        self._apply_charger_max(ch)
        self.profiles.charger_on(ch.subentry_id)

    def set_charger_value(self, subentry_id: str, key: str, value: Any) -> None:
        """One value as it is, without what goes with a change by hand (see ``update_charger``)."""
        ch = self.chargers[subentry_id]
        setattr(ch, key, value)
        ch.forget_departure()
        self.request_replan()

    def _adopt_charging(self, now: float, ch: ChargerRuntime, power: float | None) -> None:
        """A car charging when HomeEMS starts (a restart, a reload, an update): carry on at the current it has,
        instead of starting from 0 A, which pauses it for the start delay (and some chargers take long to resume)."""
        if not ch.connected or power is None or power <= CHARGING_W:
            return
        lim = ch.controller.limits
        setting = ch.adapter.current_setting()
        amps = setting if setting and setting > 0 else power / (self._voltage() * ch.phases)
        amps = max(lim.min_current_a, min(lim.max_current_a, float(round(amps))))
        ch.controller.current_a = ch.current_a = amps
        ch.controller.last_change_t = now
        ch.settle_t = now - CARD_SETTLE_S  # its card has held

    def _sync_charger_range(self, ch: ChargerRuntime) -> None:
        """The controller decides within what the charger's setting takes now: its lowest positive current (a
        budget below it means pause, not a write the setting clamps up) and its step."""
        lo, hi, step = ch.adapter.device_range()
        lim = ch.controller.limits
        lim.min_current_a = max(_f(ch.conf, CONF_MIN_A), lo if lo and lo > 0 else 0.0)
        ch.device_max_a = hi if hi and hi > 0 else None
        if step and step > 0:
            lim.current_step_a = max(1.0, step)

    def _apply_charger_max(self, ch: ChargerRuntime) -> None:
        """The user's maximum charging current, within what the charger allows (from its settings)."""
        top = _f(ch.conf, CONF_MAX_A)
        if ch.device_max_a is not None:
            top = min(top, ch.device_max_a)
        lim = ch.controller.limits
        lim.max_current_a = max(lim.min_current_a, min(top, ch.max_current_a)) if ch.max_current_a > 0 else top

    def battery_may_charge_car(self, ch: ChargerRuntime) -> bool:
        """The battery may help charge this car (the battery's setting, else the charger's older one)."""
        bat = self.battery
        if bat is not None and CONF_BATTERY_CHARGES_CAR in bat.conf:
            return bool(bat.conf[CONF_BATTERY_CHARGES_CAR])
        return bool(ch.conf.get(CONF_BATTERY_MAY_SUPPLY))

    def charger_ratio(self, ch: ChargerRuntime) -> float:
        """Share of the nominal charging power the car really takes (the car's own limit, the real voltage, one of
        three phases): as soon as a few minutes of steady charging showed it, else 1.0."""
        lr = ch.power_ratio
        if not self.self_tuning or lr.value is None or lr.seconds < CHARGER_RATIO_MIN_S:
            return 1.0
        return lr.value

    def _free_for_charger(self, now: float, ch: ChargerRuntime, phase_i: list[float], limited: bool = True) -> float:
        """Free current for the charger, less the room the battery still wants when it charges first. ``limited``:
        also under the chosen import limit, not only what the fuse allows."""
        # the battery: the room it wants (charging first), or at least the charging it was sent and does not show
        # yet; one of the two, not both (they are the same current)
        n = len(phase_i)
        bat_pending = 0.0
        if n:
            per = self._pending_a(now, n, exclude=ch)
            others = self._pending_a(now, n, exclude=ch, battery=False)
            bat_pending = max((a - b for a, b, p in zip(per, others, range(n)) if self._charger_on_phase(ch, p, n)),
                              default=0.0)
        return self._free_room(now, ch, phase_i, limited) - max(self._battery_reserve_a(ch, phase_i), bat_pending)

    def _battery_reserve_a(self, ch: ChargerRuntime, phase_i: list[float]) -> float:
        """The battery charges first (the default): the grid charging it wants and does not do yet, as a current on
        the charger's phase. The charger goes down first, then the battery takes the room. Not in fast mode: then the
        car comes first, as asked."""
        bat = self.battery
        if bat is None or not bat.want_w or self._grid_before_battery(ch.subentry_id) or ch.mode == EV_MODE_FAST \
                or self._goal_before_battery(ch):
            return 0.0
        shown = bat.adapter.reading().power_w
        doing = max(0.0, bat.setpoint_w if shown is None else shown)  # without a power sensor: what it was asked
        missing = max(0.0, bat.want_w - doing)
        if not missing or not phase_i:
            return 0.0
        n = len(phase_i)
        if n > 1 and self.fleet is not None:
            shares = self.fleet.phase_shares(n)
            return missing / self._voltage() * max(
                (s for p, s in enumerate(shares) if self._charger_on_phase(ch, p, n)), default=0.0)
        if n > 1 and self._battery_three_phase(n):
            return missing / (self._voltage() * n)
        if n > 1 and ch.phases < n and not self._charger_on_phase(ch, self._battery_phase(n), n):
            return 0.0  # the battery is on another phase
        return missing / self._voltage()

    def _free_room(self, now: float, ch: ChargerRuntime, phase_i: list[float], limited: bool = True) -> float:
        """Free current on the charger's phases, excluding what the charger draws itself.

        The charger's own current is read at the moment the grid meter
        describes (delay compensation), so a lagging meter does not create
        a phantom load step.
        """
        if not phase_i:
            return 0.0
        moment = now - self.grid_accurate.delay
        # the charger's own power only from a fresh reading of it: a meter that went quiet (or is out) explains
        # nothing, so nothing is subtracted (its last value could free room for a car that is no longer the load)
        own_w = ch.power_buffer.at(moment) if ch.power_buffer.fresh(now) else None
        own_w = max(0.0, own_w or 0.0) if ch.v2x is None else own_w or 0.0
        own_a = own_w / (self._voltage() * ch.phases)
        one = self._car_phase(ch, phase_i, own_w)
        if one is not None:
            own_a = own_w / self._voltage()  # a one-phase car on a multi-phase charger: all of it on that phase
        # spread evenly only without any phase meter; a phase meter that is out counts as fully loaded (above), the
        # others keep their real values: an even spread of the net power would free room nobody measured
        estimated = (self._phase_even() and len(phase_i) > 1 and self.grid_w is not None)
        if estimated:
            load = self.grid_w / (self._voltage() * len(phase_i))  # per phase, evenly
        else:
            phases = [p for p in range(len(phase_i)) if self._charger_on_phase(ch, p, len(phase_i))]
            if one is not None:
                phases = range(one, one + 1)
            load = max(phase_i[p] for p in phases)
        measured_a = own_a
        own_a += self._charger_rise_a(now, moment, ch, max(0.0, own_a), load * (len(phase_i) / ch.phases if estimated else 1.0))
        # what the other chargers were sent and do not show yet (the battery's part: in _free_for_charger)
        pending, pending_w = self._pending(now, len(phase_i), exclude=ch, battery=False)
        if estimated:
            # no phase meters: the rest of the house spread evenly over the phases, the charger on its own
            # (subtracting a one-phase charger's whole current from an even share would free far too much)
            rest_a = max(0.0, self.grid_w / self._voltage() - own_a * ch.phases) / len(phase_i)
            free = self.grid.limit_a - rest_a - max(pending)
        else:
            free = min(self.grid.limit_a - (phase_i[p] - own_a) - pending[p] for p in phases)
        per_a = self._voltage() * (1 if one is not None else ch.phases)
        room = self.extras.charger_room_w(now, ch, measured_a * per_a) if limited else None
        if room is not None:
            # the chosen limit counts all phases together: what is left of it, with what the car takes itself
            free = min(free, (room - pending_w) / per_a)
        return free

    def _car_phase(self, ch: ChargerRuntime, phase_i: list[float], own_w: float) -> int | None:
        """The one phase a car on a multi-phase charger proves to use: it takes about a third of the nominal power
        and exactly one measured phase carries its whole current. Else None (spread over its phases: subtracting
        less of its own current per phase is the safe side)."""
        n = len(phase_i)
        if ch.phases < 2 or n < 2 or own_w <= CHARGING_W or not self.phases_measured:
            return None
        ratio = ch.power_ratio.value
        if ratio is None or ratio > 0.5:
            return None
        own_one = own_w / self._voltage()
        carrying = [p for p in range(n) if self._charger_on_phase(ch, p, n) and phase_i[p] >= own_one - 1.0]
        return carrying[0] if len(carrying) == 1 else None

    def _pending_a(self, now: float, phases: int, exclude: object = None, battery: bool = True) -> list[float]:
        """Per phase: what :meth:`_pending` gives."""
        return self._pending(now, phases, exclude, battery)[0]

    def _fast_car_a(self, ch: ChargerRuntime) -> float:
        """In fast mode the car goes before the battery: the current it may still come to take (A, per phase)."""
        if ch.mode != EV_MODE_FAST or not ch.connected:
            return 0.0
        missing = ch.draw_limit.missing_a(ch.wanted_a, self._car_draws_a(ch))
        if missing <= 0 and ch.wanted_a > 0 and ch.draw_limit.takes_a is not None and not ch.car_stop.done \
                and (ch.adapter.power_w() or 0.0) <= CHARGING_W:
            missing = ch.controller.limits.min_current_a  # a pause of its own: it can still go on
        elif missing <= 0 or ch.current_a >= ch.wanted_a - 0.5:
            return missing
        return missing + ch.controller.config.safety_band_a  # without it free as well the charger does not go up

    def _car_draws_a(self, ch: ChargerRuntime) -> float:
        """The current per phase the car takes (without a power meter: what it was given)."""
        power = ch.adapter.power_w()
        if power is None:
            return ch.current_a
        one = self._car_phase(ch, self._phase_i, power) is not None
        return max(0.0, power) / (self._voltage() * (1 if one else ch.phases))

    def _pending(self, now: float, phases: int, exclude: object = None, battery: bool = True,
                 fast_first: bool = False) -> tuple[list[float], float]:
        """Per phase (A), and in all (W): current HomeEMS sent devices (more charging current, battery charging) that
        the meters do not show yet. Room taken by one device is not offered again to another before it shows; what has
        shown is in the measurement and counts once. A reduction frees nothing here: only when the meter shows it.
        ``fast_first``: with what a car in fast mode may still come to take."""
        out = [0.0] * max(1, phases)
        total = 0.0
        v = self._voltage()
        for c in self.chargers.values():
            if c is exclude:
                continue
            missing = self._fast_car_a(c) if fast_first else 0.0
            window = max(CHARGER_RAISE_WINDOW_S, 4 * c.controller.config.response_s)
            if c.raise_t is not None and now - c.raise_t <= window:
                own = c.power_buffer.last()
                seen_a = max(0.0, own.value) / (v * c.phases) if own is not None and c.power_buffer.fresh(now) else 0.0
                missing = max(missing, c.current_a * self.charger_ratio(c) - seen_a)
            total += missing * v * c.phases
            for p in range(len(out)):
                if self._charger_on_phase(c, p, len(out)):
                    out[p] += missing
        for fl in self.loads.values():
            if fl is exclude or fl.on_t is None or now - fl.on_t > LOAD_PENDING_S or not fl.adapter.is_switch:
                continue
            seen = fl.adapter.power_w() or 0.0
            missing_w = max(0.0, self.load_power(fl) - seen)
            total += missing_w
            out = [x + missing_w / v for x in out]  # its phase is not known: on each one
        bat = self.battery
        if battery and bat is not None and bat is not exclude and bat.setpoint_w > 0 and self._bat_raise_t is not None \
                and now - self._bat_raise_t <= BAT_RAISE_WINDOW_S:
            missing_w = max(0.0, bat.setpoint_w - max(0.0, bat.adapter.reading().power_w or 0.0))
            total += missing_w
            if self.fleet is not None:
                out = [x + missing_w * s / v for x, s in zip(out, self.fleet.phase_shares(len(out)))]
            elif self._battery_three_phase(len(out)):
                out = [x + missing_w / (v * len(out)) for x in out]
            else:
                out[self._battery_phase(len(out))] += missing_w / v
        return out, total

    def _charger_rise_a(self, now: float, moment: float, ch: ChargerRuntime, own_a: float, load_a: float) -> float:
        """The part of a rise on the charger's phase that is the car starting (or going up) before the charger's own
        meter, often slower than the grid's, shows it: up to the current the charger may give, for a short while.
        Without this the start of every charge looks like another load and the safety cut takes the current down,
        then it may only go up again after the calm time. A rise the charger's meter does not confirm within the
        grace time is another load after all, and the cut follows (well within what a fuse takes)."""
        # the charger's reading that describes ``moment`` (the one ``own_a`` comes from)
        t = ch.power_buffer.received_time(moment + ch.power_buffer.delay)
        room = ch.controller.current_a - own_a  # what the car may still start to draw
        if t != ch.own_ref_t:  # a new reading of the charger: it explains what came before
            if ch.own_ref_t is None or room <= 0.5 or ch.controller.current_a <= 0:
                ch.own_ref_load = load_a  # steady (or off): all of the load is explained
            else:
                # still going up (a reading taken halfway the car's start): it explains only the part it shows,
                # the rest of the rise stays the car's for the grace time. Taking the whole load as explained
                # here made the rest of the start look like another load, and the safety cut stopped the charge.
                ch.own_ref_load = min(load_a, ch.own_ref_load + max(0.0, own_a - ch.own_ref_a))
            ch.own_ref_t, ch.own_ref_a = t, own_a
            if load_a - ch.own_ref_load < 0.5:
                ch.rise_since = None
                return 0.0
        grace = max(CHARGER_RISE_GRACE_S, 2 * ch.controller.config.response_s)
        if own_a < 0.5 and room >= ch.controller.limits.min_current_a:
            # the car takes nothing (yet) of what it is offered, and a meter at 0 W may say nothing more: what the
            # house does meanwhile is no start of the car. Else a kettle uses up the grace time, and the car that
            # starts a moment later (its card was shown) is stopped as an overload
            if load_a < ch.own_ref_load:
                ch.own_ref_load, ch.rise_since = load_a, None
            elif ch.rise_since is not None and load_a >= ch.rise_load + ch.controller.limits.min_current_a / 2:
                ch.rise_since = now  # up again: this may be the car
            elif ch.rise_since is not None and now - ch.rise_since > grace:
                ch.own_ref_load, ch.rise_since = load_a, None  # it was the house
            ch.rise_load = load_a
        rise = load_a - ch.own_ref_load
        window = max(CHARGER_RAISE_WINDOW_S, 4 * ch.controller.config.response_s)
        # the car's own: a higher current was just sent, or the car drew power a moment ago and stopped by itself
        # (a pause of its own, balancing): it starts again on the current it is offered, without a command
        recent = ((ch.raise_t is not None and now - ch.raise_t <= window)
                  or (ch.draw_t is not None and now - ch.draw_t <= CAR_RESUME_S))
        if rise < 0.5 or room <= 0.5 or not recent:
            # a rise without a recent higher current sent to it is not the car: another load (a car taking less
            # than offered for long does not explain a new load on the phase)
            ch.rise_since = None
            return 0.0
        if ch.rise_since is None:
            ch.rise_since = now
        return min(rise, room) if now - ch.rise_since <= grace else 0.0

    async def _apply_charger(self, ch: ChargerRuntime, amps: float, force: bool = False) -> bool:
        # a raise held back by the write interval goes out a few steps later: still a raise, from what the charger has
        before = ch.current_a if ch.held_from_a is None else ch.held_from_a
        ch.current_a = amps
        if not self.active:
            ch.held_from_a = None
            return False
        if ch.v2x is not None and await ch.v2x.step(time.time(), amps):
            return False  # the car gives power, or that is being stopped first
        sent_t = time.time()
        before_w = ch.adapter.power_w()  # the baseline before the command (a fast charger answers before the write returns)
        self._write_release(f"charger:{ch.subentry_id}")  # the control steers it again (fresh data, active)
        sent = await self._write_latest(f"charger:{ch.subentry_id}", partial(ch.adapter.async_apply, amps, force=force))
        ch.held_from_a = before if sent is False and ch.adapter.deferred else None
        if sent is None or ch.held_from_a is not None:
            # still on its way (a slow charger: the newest command follows when it is done), or it goes out in a moment
            if amps > before:
                ch.raise_t = sent_t  # reserved as pending meanwhile: the room is not given to another device
            lo = ch.controller.limits.min_current_a
            if amps >= lo > before:
                ch.start_sent_t = sent_t  # a start on its way: "starting" already
            return False
        # a pause the charger cannot do (no on/off, its lowest current above 0): it charges at its minimum
        ch.limitation = "cannot_pause" if amps <= 0 and ch.connected and not ch.adapter.can_pause() else (
            None if sent else (ch.adapter.last_error and "write_failed"))
        if amps <= 0 and ch.adapter.pause_ignored:
            ch.limitation = "pause_ignored"  # it shows the pause, sent again and again, and still charges
        if sent and amps > before:
            ch.raise_t = sent_t
        lo = ch.controller.limits.min_current_a
        if amps < lo:
            ch.start_sent_t = None
        elif sent and before < lo:
            ch.start_sent_t = sent_t  # started: "starting" until the car draws power
        if sent and abs(amps - before) * self._voltage() * ch.phases >= CHARGER_JUMP_W:
            ch.power_jump_t = sent_t  # switched on or off, or a big step: the battery holds while it settles
        if sent and amps != before and min(amps, before) >= lo:
            power = ch.adapter.power_w()
            if power is not None and power > CHARGING_W:
                ratio = ch.power_ratio.value or 1.0
                ch.reaction.sent(sent_t, power, (amps - before) * self._voltage() * ch.phases * ratio, before_w=before_w)
        return sent

    def _watch_start(self, now: float, ch: ChargerRuntime, power: float | None) -> None:
        """A start under way: once the car draws power, how long that took is learned (the lead for the next
        planned start); a start not answered for long, or the car unplugged, is no longer one."""
        if ch.start_sent_t is None:
            return
        if power is not None and power > CHARGING_W:
            lag = now - ch.start_sent_t
            if 1.0 <= lag <= START_WATCH_S:
                ch.start_lag_s = lag if ch.start_lag_s is None else 0.7 * ch.start_lag_s + 0.3 * lag
                self._schedule_save()
            ch.start_sent_t = None
        elif not ch.adapter.connected() or now - ch.start_sent_t > START_WATCH_S:
            ch.start_sent_t = None

    def charger_starting(self, ch: ChargerRuntime) -> bool:
        """Switched on by HomeEMS and the car not drawing power yet (the charger and car are starting)."""
        return bool(ch.connected and ch.start_sent_t is not None and not ch.paused and not ch.car_stop.done
                    and ch.current_a >= ch.controller.limits.min_current_a)

    def _start_lead_s(self, ch: ChargerRuntime) -> float:
        lag = ch.start_lag_s if ch.start_lag_s is not None else START_LAG_DEFAULT_S
        return max(0.0, min(START_LEAD_MAX_S, lag))

    def _learn_reaction(self, now: float, ch: ChargerRuntime, power: float | None) -> None:
        """The reaction time seen in normal control: the control waits at least that long after a step (self-tuning)."""
        st = self.hass.states.get(ch.conf.get(CONF_CHARGER_POWER) or "")
        ch.reaction.seen(now, power, measured_t=reported_at(st) if st is not None else None)
        learned = ch.reaction.value if self.self_tuning else None
        ch.controller.config.response_s = min(60.0, max(ch.base_response_s, (learned or 0.0) + 1.0))
