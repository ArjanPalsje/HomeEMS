"""Appliances, flexible loads and thermostats, and sharing the sun."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import logging
import time
import uuid

from homeassistant.util import dt as dt_util

from ..adapters.charger import CHARGING_W
from ..adapters.flexload import HvacModeUnsupported
from ..const import (
    KIND_COOLING, CONF_CURRENT_ENTITY, CONF_SURPLUS_ORDER, SURPLUS_BATTERY, CONF_CAPACITY_KWH,
    CONF_DEFAULT_FINISH, CONF_EV_SOLAR_PRIORITY, CONF_EV_SUN_SLACK_W, CONF_BRIDGE_W, CONF_NEGATIVE_LOADS, CONF_MAX_AHEAD_H,
    DOMAIN, CONF_MIN_OFF_MIN, CONF_MIN_ON_MIN, CONF_READY_BY, CONF_READY_ENTITY, CONF_SETPOINT_INTERVAL_MIN, CONF_SURPLUS_DELAY_S,
    CONF_CONTROL_ENTITY, CONF_FLEX_CONTROL, CONF_KIND, CONF_SUN_ONLY,
)
from ..core.appliance import (
    ACTIVE_STATES, JOB_CANCELLED, JOB_DONE, JOB_RUNNING, JOB_STARTING, JOB_WAITING, Job, JobTracker, TrackerInputs,
    replaceable,
)
from ..core.bridge import BridgeInputs
from ..core.flexload import (
    LEVEL_BOOST, LEVEL_LEGIONELLA, LEVEL_NORMAL, LEVEL_OFF, LEVEL_ON, LEVEL_SURPLUS, RUN_LEVELS, SwitchInputs, ThermalSettings,
    switch_decision, target_temperature,
)
from ..core.ev import EV_MODE_OFF, EV_MODE_SMART, EV_MODE_SOLAR, SUN_STANDARD
from .common import (
    ApplianceRuntime, ChargerRuntime, FlexRuntime, LOAD_SHOWS_S, SHOWS_S, TARGET_SLACK_PCT,
    THERMO_CONFIRM_S, _f, _parse_time, next_occurrence,
)

_LOGGER = logging.getLogger(__name__)

LOAD_KEYS = (CONF_KIND, CONF_CONTROL_ENTITY, CONF_FLEX_CONTROL, CONF_SUN_ONLY)  # another one of these: another way to steer it


class LoadPart:
    """Appliances, flexible loads and thermostats, and sharing the sun. A part of :class:`..runtime.HomeEMSRuntime`."""

    # ------------------------------------------------------------- appliances
    async def _control_appliance(self, now: float, app: ApplianceRuntime, may_start: bool = True) -> None:
        ready = app.adapter.ready()
        if app.adapter.ready_known():  # an entity that drops out and comes back is not a machine made ready again
            # without a ready entity it always counts as ready: that is no machine just filled
            if app.auto_schedule and app.conf.get(CONF_READY_ENTITY) and ready and not app.last_ready and (
                    app.job is None or app.job.status not in ACTIVE_STATES):
                self._new_job(app)  # the plan follows beside the control, which must not wait for it
            app.last_ready = ready
        if app.finish_retry_t is not None and self.active and now >= app.finish_retry_t \
                and (app.job is None or app.job.status not in ACTIVE_STATES):
            await self._finish_appliance(now, app)
        job = app.job
        if job is None or job.status not in ACTIVE_STATES:
            return
        before, planned = job.status, job.planned_start
        command = app.tracker.step(job, TrackerInputs(now, ready, app.adapter.running(), app.adapter.power_w()))
        if planned is not None and job.planned_start is None:
            self.request_replan()  # it missed its start
        if command == "start":
            # the job is starting only once the command went out: in shadow mode, not ready or refused it is not
            if not self.active:
                app.tracker.mark_not_sent(job, "shadow_mode_not_started")
            elif not may_start:
                app.tracker.mark_not_sent(job, "no_grid_measurement")
            elif not (app.adapter.ready() and app.job is job):  # re-check right before writing
                app.tracker.mark_not_sent(job, "not_ready")
            else:
                try:
                    await app.adapter.async_start()
                except Exception as err:  # noqa: BLE001
                    app.tracker.mark_failed(job, str(err))
                else:
                    app.tracker.mark_sent(job, time.time())
        elif command == "stop" and self.active:
            await self._finish_appliance(now, app)
        if job.status == JOB_DONE and before != JOB_DONE and job.started_t and job.ended_t and job.well_measured:
            app.learned.add(job.measured_kwh, job.ended_t - job.started_t, job.curve_w)
        if job.status != before:
            self.hass.bus.async_fire(f"{DOMAIN}_event", {
                "type": "appliance_status", "appliance": app.name, "status": job.status, "message": job.message,
            })
            self.request_replan()
            self._schedule_save()

    async def _finish_appliance(self, now: float, app: ApplianceRuntime) -> None:
        """Switch off after the run; refused (the plug is out for a moment): again every minute until it is done."""
        try:
            await app.adapter.async_finish()
        except Exception as err:  # noqa: BLE001
            app.finish_retry_t = now + 60
            self._log_failure(f"finish:{app.subentry_id}", f"Switching {app.name} off after its run failed: {err}")
        else:
            app.finish_retry_t = None

    # ------------------------------------------------------------- flexible loads
    def _own_w(self, now: float, load: FlexRuntime) -> float:
        """What this load uses now (W): as measured. Its usual power while it is on without a measurement, or was
        switched on a moment ago and a slow meter still shows 0 W; a measured 0 W later on is real (warm enough)."""
        power = load.adapter.power_w()
        if power is not None and power > 0:
            return power
        if not load.adapter.is_on() or power is not None and not self._just_on(now, load):
            return 0.0
        return self.load_power(load)

    @staticmethod
    def _just_on(now: float, load: FlexRuntime) -> bool:
        return load.on_t is not None and now - load.on_t < LOAD_SHOWS_S

    def _negative_for(self, load: FlexRuntime, grid_w: float) -> bool:
        """Running this load now earns money: the import price is below zero, or the export price is and the load
        would use power that is delivered now."""
        if not self.conf.get(CONF_NEGATIVE_LOADS, True) or self.import_price is None:
            return False
        if self.import_price < 0:
            return True
        return self.export_price is not None and self.export_price < 0 \
            and -grid_w + self._own_w(time.time(), load) >= 0.5 * self.load_power(load)

    def _surplus_state(self, now: float, load: FlexRuntime, grid_w: float) -> bool:
        """Live solar surplus (export plus what this load already uses), with a start/stop delay."""
        if not load.uses_sun:
            load.surplus_active = False
            return False
        threshold = load.surplus_threshold_w
        own = self._own_w(now, load)
        # a battery that discharges is not surplus: else a load would keep running on the battery behind a cloud
        # (charging is: the battery goes first, surplus loads get what it leaves)
        available = -grid_w + own + min(0.0, self._bat_shown_w)
        shared = self._sun_avail.get(load.subentry_id) if self._sun_avail is not None else None
        if shared is not None:  # the order set: what those before it left
            # (the shared pool has a discharging battery taken off already)
            available = shared + (0.0 if load.subentry_id in self._sun_counted else own)
        delay = _f(load.conf, CONF_SURPLUS_DELAY_S)
        bridged = self._bridge_state(now, load, available, threshold, delay)
        if available >= threshold > 0:
            load.surplus_low_since = None
            load.surplus_since = load.surplus_since or now
            if now - load.surplus_since >= delay:
                load.surplus_active = True
        else:
            load.surplus_since = None
            if available < threshold * 0.5:
                load.surplus_low_since = load.surplus_low_since or now
                if now - load.surplus_low_since >= delay:
                    load.surplus_active = False
        return load.surplus_active or bridged

    def surplus_order(self) -> list[str]:
        """Who gets the solar surplus first: the order set, with a device not in it (added later) where it goes by
        default. The default is the behaviour without an order: cars with solar priority, the home battery, the other
        cars, then the devices that run on surplus."""
        default = [c.subentry_id for c in self.chargers.values() if c.conf.get(CONF_EV_SOLAR_PRIORITY)]
        default += [SURPLUS_BATTERY] if self.battery is not None else []
        default += [c.subentry_id for c in self.chargers.values() if not c.conf.get(CONF_EV_SOLAR_PRIORITY)]
        default += [x.subentry_id for x in self.loads.values() if x.uses_sun]
        saved = [k for k in self.conf.get(CONF_SURPLUS_ORDER) or [] if k in default]
        out = list(dict.fromkeys(saved))
        for i, key in enumerate(default):
            if key in out:
                continue
            before = next((k for k in reversed(default[:i]) if k in out), None)
            out.insert(out.index(before) + 1 if before is not None else 0, key)
        return out

    def _share_sun(self, now: float, grid_w: float, battery_w: float) -> dict[str, float] | None:
        """With an order set: the solar surplus handed out in that order. The pool is what goes to the grid plus what
        the sun-takers use now (a charging battery, a car on the sun, a device switched on by the surplus); each
        takes what it can use, the next one sees the rest. Without an order: None (each goes by the meter), but for
        several cars with too little sun for all of them: those in the usual order, or they would all start on the
        same sun and stop again together. Nobody chose that order, so a car that charges keeps the sun it needs at
        least: one that does not yet only gets what is left, as by the meter."""
        ordered = bool(self.conf.get(CONF_SURPLUS_ORDER))
        cars = [ch for ch in self.chargers.values() if self._charger_takes_sun(ch)]
        if not ordered and len(cars) < 2:
            self._sun_counted, self._sun_short = set(), False
            return None
        # a discharging battery is not sun: its export (a sale, a car it helps) is taken off, never handed out
        pool = -grid_w + battery_w
        counted: set[str] = set()
        for ch in cars:
            # every car that takes the sun now and may go on (solar, or smart charging below its target): its own
            # use is in the pool once, and its claim below covers it, so it is not counted twice
            if ch.mode == EV_MODE_SOLAR or (ch.adapter.power_w() or 0.0) > CHARGING_W:
                pool += max(0.0, ch.adapter.power_w() or 0.0)
                counted.add(ch.subentry_id)
        running: dict[str, float] = {}  # without an order: what the cars that charge need at least
        if not ordered:
            least = {ch.subentry_id: ch.controller.limits.min_current_a * self._car_amp_w(ch) for ch in cars}
            running = {ch.subentry_id: least[ch.subentry_id] for ch in cars if (ch.adapter.power_w() or 0.0) > CHARGING_W
                       or ch.current_a >= ch.controller.limits.min_current_a}
            self._sun_short = pool < sum(least.values()) * (1.1 if self._sun_short else 1.0)
            if not self._sun_short:
                self._sun_counted = set()
                return None
        for load in self.loads.values():
            if ordered and load.uses_sun and load.surplus_active and load.adapter.is_on() \
                    and self._load_takes_sun(load):
                pool += self._own_w(now, load)
                counted.add(load.subentry_id)
        self._sun_counted = counted
        out: dict[str, float] = {}
        for key in self.surplus_order():
            if not ordered and key in self.loads:
                continue  # by the meter, as always without an order
            runs = running.pop(key, None) is not None
            out[key] = pool if runs or key not in self.chargers else pool - sum(running.values())
            take = self._sun_claim(now, key, out[key], battery_w)
            pool -= max(0.0, min(take, max(0.0, out[key])))
        return out

    def _charger_takes_sun(self, ch: ChargerRuntime) -> bool:
        """This car may take solar surplus now: plugged in, not paused, on solar or smart, and not done (solar: full;
        smart: its goal or energy target reached), unless charging on was asked by hand."""
        if not ch.connected or ch.paused or ch.mode == EV_MODE_OFF:
            return False
        # past its target; below it, normal and fast charging go on with or without the sun: no surplus to share
        soc = ch.soc.soc
        past = self._sun_past_goal(ch) and (soc >= ch.goal_soc - TARGET_SLACK_PCT if soc is not None
                                            else 0 < ch.energy_target_kwh <= ch.session_kwh)
        if ch.mode not in (EV_MODE_SOLAR, EV_MODE_SMART) and not past:
            return False
        st = self.hass.states.get(ch.conf.get(CONF_CURRENT_ENTITY) or "")
        if st is None or st.state in ("unavailable", "unknown"):
            return False  # its current cannot be set now: what it would claim goes to the next one
        if ch.charge_on:
            return True
        if ch.car_stop.done:
            return False  # it stopped by itself: the next one gets the sun
        if past:
            return True
        if ch.mode == EV_MODE_SOLAR:
            return soc is None or soc < min(99.5, ch.hard_limit - 0.2)
        if soc is not None:
            return soc < ch.goal_soc - 0.2
        return not (ch.energy_target_kwh > 0 and ch.session_kwh >= ch.energy_target_kwh)

    def _car_amp_w(self, ch: ChargerRuntime) -> float:
        """What the car takes per ampere, on the phases in use."""
        return self._voltage() * ch.phases * self.charger_ratio(ch)

    def _load_takes_sun(self, load: FlexRuntime) -> bool:
        """This device can use solar surplus now: HomeEMS may steer it, it is available, and a thermal one is not
        at the temperature the surplus heats it to (or cools it to) already."""
        if not load.enabled or not load.adapter.available() or load.shed_t is not None:
            return False
        settings = load.settings()
        temp = load.adapter.temperature() if settings is not None else None
        if settings is None or temp is None:
            return True
        goal = load.sun_goal()[0] if load.sun_only else target_temperature(LEVEL_SURPLUS, settings)
        if goal is None:
            return False  # degrees to add, and no value to add them to
        return temp > goal if load.kind == KIND_COOLING else temp < goal

    def _sun_claim(self, now: float, key: str, pool: float, battery_w: float) -> float:
        """What one sun-taker in the order would take from ``pool`` (W)."""
        if key == SURPLUS_BATTERY:
            return max(0.0, battery_w) + self._battery_sun_room(now, battery_w)
        ch = self.chargers.get(key)
        if ch is not None:
            if not self._charger_takes_sun(ch):
                return 0.0
            lim = ch.controller.limits
            per_amp_w = self._car_amp_w(ch)
            charging = (ch.adapter.power_w() or 0.0) > CHARGING_W
            # a car that charges keeps its room; one that does not yet only claims when its minimum fits (as it starts:
            # other ways than the standard one may be a little short)
            slack = 0.0 if ch.sun_mode == SUN_STANDARD else _f(ch.conf, CONF_EV_SUN_SLACK_W)
            return lim.max_current_a * per_amp_w if charging or pool >= lim.min_current_a * per_amp_w - slack else 0.0
        load = self.loads.get(key)
        if load is not None:
            if not self._load_takes_sun(load):
                return 0.0  # switched off for HomeEMS, unavailable or at its top temperature: the next one gets it
            threshold = load.surplus_threshold_w
            if load.surplus_active:
                own = load.adapter.power_w()
                if own is not None and load.adapter.is_on() and (own > 0 or not self._just_on(now, load)):
                    return own  # one that is on and takes nothing leaves the sun to the next one
                return self.load_power(load) or threshold
            return threshold if threshold > 0 and pool >= threshold else 0.0
        return 0.0

    def _measured_surplus(self, now: float, battery_w: float | None, grid_w: float | None) -> float | None:
        """Solar surplus measured now: battery − grid (= solar − house), with no solar sensor needed. Smoothed over
        a while (~30 s): the battery and the meter report at different moments, so one sample may mix old and new."""
        if battery_w is None or grid_w is None:
            self._surplus_last.clear()
            return None
        raw = battery_w - grid_w
        self._surplus_last.append(raw)
        last = self._surplus_est
        if last is None or now - last[0] > 120:
            self._surplus_est = (now, raw)
        else:
            dt = max(0.0, now - last[0])
            self._surplus_est = (now, last[1] + (raw - last[1]) * dt / (dt + _f(self.conf, "tune_surplus_smooth_s")))
        return self._surplus_est[1]

    def _bridge_state(self, now: float, load: FlexRuntime, surplus_w: float, power_w: float, delay: float) -> bool:
        """The sun gives a little too little for this load: may the full battery make up the difference?"""
        help_w = _f(load.conf, CONF_BRIDGE_W)
        bat = self.battery
        if help_w <= 0 or bat is None or not self.active or bat.mode not in ("auto", "zero_grid"):
            load.bridge.state, load.bridge.help_w = "idle", 0.0
            return False
        r = bat.adapter.reading()
        cap = r.capacity_kwh or _f(bat.conf, CONF_CAPACITY_KWH)
        return load.bridge.step(BridgeInputs(now, r.soc, r.max_soc, cap or 0.0, surplus_w, power_w, help_w,
                                             self._rest_surplus_kwh(now), delay))

    def _rest_surplus_kwh(self, now: float) -> float:
        """The solar surplus the plan still expects today (after the house and the planned loads)."""
        if self.plan is None:
            return 0.0
        end = dt_util.start_of_local_day(dt_util.as_local(dt_util.utc_from_timestamp(now)) + timedelta(days=1)).timestamp()
        out = 0.0
        for s in self.plan.slots:
            a, b = max(now, s.start), min(end, s.end)
            if b > a:
                out += max(0.0, s.solar_w - s.load_w - s.fixed_load_w) * (b - a) / 3_600_000
        return out

    @staticmethod
    def _load_period(now: float, load: FlexRuntime) -> None:
        """Start a new daily period at the "ready by" time (the running time counts again from zero)."""
        if load.period_end is None or now >= load.period_end:
            if load.period_end is not None:
                load.run_today_s = 0.0
            load.period_end = next_occurrence(
                _parse_time(load.conf.get(CONF_READY_BY), "07:00:00"), dt_util.as_local(dt_util.utc_from_timestamp(now))
            ).timestamp()

    async def _control_load(self, now: float, dt: float, load: FlexRuntime, grid_w: float) -> None:
        self._load_period(now, load)
        on = load.adapter.is_on()
        if on and dt > 0:
            load.run_today_s += dt
        pw = load.adapter.power_w()
        load.power.observe(pw if on and pw and pw > 30 else None, 1.0, dt, settle_s=120)
        await self._leave_late(now, load)
        level = load.planned_level(now)
        sun = self._surplus_state(now, load, grid_w)
        ended = self._legionella_step(now, dt, load, level)
        if load.sun_only or load.held is not None:
            # a hot run takes the device as the sun does, and gives it back the same way
            await self.sun_only.control(now, load, (sun or load.hot_run) and not ended)
            return
        if level == LEVEL_LEGIONELLA and not load.hot_run:
            level = LEVEL_OFF if load.daily else LEVEL_NORMAL  # done sooner than planned
        if load.daily and load.run_today_s >= load.daily_hours * 3600 and level == LEVEL_ON:
            level = LEVEL_OFF  # done for today (the sun may keep it on)
        if level == LEVEL_SURPLUS and not (sun or self.pv_limited or self._negative_for(load, grid_w)):
            level = LEVEL_OFF  # the plan only expects the sun (a limited inverter hides it from the meter)
        if load.thermal and not load.daily and sun and level != LEVEL_ON \
                and (st := load.settings()) is not None and st.surplus_temp is not None:
            level = LEVEL_SURPLUS  # its own setpoint on the surplus, also over a boost planned for a cheap price
        elif (sun or self._negative_for(load, grid_w)) and level not in RUN_LEVELS:
            level = LEVEL_BOOST if load.thermal and not load.daily else LEVEL_SURPLUS
        if load.hot_run:
            level = LEVEL_LEGIONELLA
        load.level = level
        settings = load.settings()
        if not load.adapter.is_switch:
            await self._control_thermostat(now, load, settings)
            return
        if on is not None:
            load.see_switch(now, on)
        load.target = target = self._switch_target(load, level, settings)
        want, reason = switch_decision(
            load.kind, load.sw, SwitchInputs(now, level, load.adapter.temperature(), target),
            _f(load.conf, CONF_MIN_ON_MIN) * 60, _f(load.conf, CONF_MIN_OFF_MIN) * 60, settings)
        load.reason = "no_room" if load.shed_t is not None and reason == "min_off_time" else reason
        if not (self.active and load.enabled) or on is None:
            return
        if want == on:
            if on and load.thermal and load.kind != KIND_COOLING:
                load.ours = True  # on already (a restart): HomeEMS is its thermostat all the same, see _leave_switch
            return
        if want and (load.shed_t is not None or not self._load_fits(now, load)):
            load.reason = "no_room"  # the connection has no room for it now (others started, a load came)
            return
        pending = load.on_t
        if want:
            load.on_t = now  # it counts as pending in the budget until its power shows, also while the call is on its way
        load.ours_t = now
        try:
            await load.adapter.async_switch(want)
        except HvacModeUnsupported as err:
            load.on_t = pending
            load.reason = "hvac_mode_unsupported"
            self._log_failure(f"hvac:{load.subentry_id}", f"Not switching {load.name} on: {err}")
            return
        except (TimeoutError, asyncio.CancelledError):  # (cancelled: HomeEMS lets go while the call hangs)
            load.ours, load.by_user = want, False  # it may still do it: then it is ours to switch back
            raise
        except Exception:
            load.on_t = pending
            raise
        load.sw.on, load.sw.changed_t = want, now
        load.ours, load.by_user = want, False
        self._schedule_save()

    @staticmethod
    def _switch_target(load: FlexRuntime, level: str, settings: ThermalSettings | None) -> float | None:
        """The temperature a device on a switch is steered on; None: the level alone says on or off. So it is in the
        planned hours of the day; on the sun such a device stops at the setpoint set for it (when it is measured)."""
        if settings is None:
            return None
        on_the_sun = level == LEVEL_SURPLUS and settings.surplus_temp is not None and load.adapter.temperature() is not None
        return target_temperature(level, settings) if not load.daily or load.hot_run or on_the_sun else None

    def _legionella_step(self, now: float, dt: float, load: FlexRuntime, planned: str) -> bool:
        """The hot run against legionella: measured always, started when the plan says so (or when it is overdue and
        there is no plan). True: a run ended just now."""
        g = load.legionella
        if g is None:
            return False
        end = g.step(now, dt, load.adapter.temperature())
        if end is not None:
            _LOGGER.info("Hot run of %s against legionella: %s", load.name, end)
            self.request_replan()
            self._schedule_save()
            return True
        if g.active and not (self.active and load.enabled):
            g.stop()  # HomeEMS may not steer it any more
            self.request_replan()
            return True
        if g.active or not (self.active and load.enabled) or not load.adapter.available() or not g.may_run(now) \
                or load.shed_t is not None:
            return False
        if planned == LEVEL_LEGIONELLA or g.overdue(now) and (self.plan is None or not load.levels):
            g.start(now)
            self._schedule_save()
        return False

    async def _control_thermostat(self, now: float, load: FlexRuntime, settings: ThermalSettings | None) -> None:
        if settings is None:
            load.reason, load.target = "no_comfort_temperature", None
            return
        # what the device will really get: on its step and within the set minimum and maximum after the rounding
        target = load.adapter.setpoint_for(target_temperature(load.level, settings), settings.min_temp, settings.max_temp)
        load.target, load.reason = target, load.level
        if not (self.active and load.enabled):
            if not load.restored and now - load.give_back_t >= 60:
                await self._give_back(load)  # it was out when HomeEMS let go: its setpoint is given back now
            return
        if not load.adapter.available():
            return
        current = load.adapter.device_setpoint()
        load.see_setpoint(now, current)
        same = load.written_target is not None and abs(target - load.written_target) < 0.05
        if current is not None and (abs(current - target) < 0.05 or same and load.shows_ours(current)):
            if not load.restored and load.shed_t is None:  # (it may not show yet that it made room)
                load.written_target = target  # still ours; one that only happens to match was never taken over
            return
        if not load.restored and current is not None and load.by_hand(current) and load.last_write_t \
                and now - load.last_write_t > THERMO_CONFIRM_S:
            # changed by hand (or by the device) since HomeEMS wrote it: that is the new setpoint to give back later
            load.before_target = current
        cooling = load.kind == KIND_COOLING
        raises = current is not None and (target < current if cooling else target > current)
        if load.shed_t is not None and (raises or current is None) \
                or raises and not load.adapter.is_on() and not self._load_fits(now, load):
            load.reason = "no_room"  # the higher setpoint would start it: its power must fit on the connection first
            return
        interval = _f(load.conf, CONF_SETPOINT_INTERVAL_MIN) * 60
        if same and current is not None and abs(current - target) < 1:
            interval = max(interval, THERMO_CONFIRM_S + 1)  # it may round: first see what it makes of this one
        if load.last_write_t and now - load.last_write_t < interval and load.written_target is not None:
            load.reason = "waiting_interval"
            return
        if load.write_failed_t and now - load.write_failed_t < max(interval, 60.0):
            return  # refused a moment ago: not again every second
        if load.restored:
            load.before_target = current  # the device's own setpoint, to give back when HomeEMS lets go
        pending = load.on_t
        if raises:
            load.on_t = now  # it may start now: pending in the budget until its power shows
        try:
            await load.adapter.async_set_temperature(target, settings.min_temp, settings.max_temp)
        except Exception as err:  # noqa: BLE001 - refused (a mode without a setpoint, ...): the next try waits
            _LOGGER.warning("Could not set the temperature of %s to %s: %s", load.name, target, err or type(err).__name__)
            load.on_t = pending
            load.write_failed_t = now
            return
        load.write_failed_t = 0.0
        load.written_n = load.written_n + 1 if same and current is not None and load.unmoved(current) else 1
        load.last_write_t, load.written_target, load.restored = now, target, False
        load.over_target, load.shown_target = current, None

    async def _restore_thermostats(self) -> None:
        """Hand the thermostats back when HomeEMS stops controlling: only those HomeEMS changed, to the setpoint
        they had before (else comfort), and not one that was changed by hand since HomeEMS wrote it."""
        await self._let_go_each(self.loads.values(), self._restore_thermostat)

    async def _restore_thermostat(self, load: FlexRuntime) -> None:
        if load.held is not None:
            await self.sun_only.release(load)
        if not (load.adapter.is_switch or load.restored):
            await self._give_back(load)

    async def _let_go_load(self, load: FlexRuntime) -> None:
        """HomeEMS lets go of this device only: no longer controlled, or paused by a profile."""
        await self._restore_thermostat(load)
        await self._leave_switch(load)

    async def _leave_switches(self, reload: bool = False, stopping: bool = False) -> None:
        """The devices on a switch, see ``_leave_switch``. At a reload one that is steered again stays as it is (a
        compressor must not go off and on for every setting saved); when Home Assistant stops, a pump and the like may
        run on: only heating and cooling need their thermostat meanwhile."""
        await self._let_go_each(
            [x for x in self.loads.values()
             if not (x.enabled and (reload and self._steered_again(x, LOAD_KEYS) or stopping and not x.thermal))],
            self._leave_switch)

    async def _leave_switch(self, load: FlexRuntime) -> None:
        """What HomeEMS switched on goes off when it lets go: of heating and hot water it is the thermostat, so nobody
        would switch it off at its maximum temperature any more, and nobody counts the hours of a pump. A cooler it
        held off goes on, and one told a moment ago may not show that yet. Refused or out: ``ours`` is kept, and
        ``_leave_late`` tries it again."""
        if not load.adapter.is_switch or load.ours is None:
            return
        load.give_back_t = time.time()
        on, want = load.adapter.is_on(), load.kind == KIND_COOLING
        if on is None:
            return
        if load.ours is (not want) and (on is (not want) or time.time() - load.ours_t < SHOWS_S):
            await load.adapter.async_switch(want)
            load.sw.on, load.sw.changed_t = want, time.time()
        load.ours = None
        self._schedule_save()

    async def _leave_late(self, now: float, load: FlexRuntime) -> None:
        """A device on a switch that refused, or was out, when HomeEMS let go of it."""
        if load.ours is None or self.active and load.enabled and not load.sun_only or now - load.give_back_t < 60:
            return
        try:
            await self._leave_switch(load)
        except Exception:  # noqa: BLE001 - tried again
            self._log_failure(f"leave:{load.subentry_id}", f"Letting go of {load.name} failed")

    async def _give_back(self, load: FlexRuntime) -> None:
        settings = load.settings()
        load.give_back_t = time.time()
        current = load.adapter.device_setpoint()
        manual = current is not None and load.by_hand(current)
        if settings is not None and not manual:
            if not load.adapter.available():
                return  # tried again when it is back
            back = load.before_target if load.before_target is not None else target_temperature(LEVEL_NORMAL, settings)
            try:
                if load.before_target is not None:
                    await load.adapter.async_set_temperature(back, exact=True)  # as found, also outside the limits
                else:
                    await load.adapter.async_set_temperature(back, settings.min_temp, settings.max_temp)
            except Exception:  # noqa: BLE001
                _LOGGER.warning("Could not restore the setpoint of %s", load.name)
                return
        load.restored, load.written_target, load.before_target = True, None, None

    async def async_schedule(
        self, subentry_id: str, finish_by: datetime | None = None, earliest: datetime | None = None,
        duration_min: float | None = None, energy_kwh: float | None = None,
    ) -> Job:
        app = self.appliances[subentry_id]
        if not replaceable(app.job, app.tracker):
            return app.job  # a cycle that runs (or was just started) keeps its job and tracker: no new plan for it
        job = self._new_job(app, finish_by, earliest, duration_min, energy_kwh)
        await self.async_plan()
        self._notify()
        return job

    def _new_job(
        self, app: ApplianceRuntime, finish_by: datetime | None = None, earliest: datetime | None = None,
        duration_min: float | None = None, energy_kwh: float | None = None,
    ) -> Job:
        """A run to plan, by default ready at the appliance's own time; the next plan gives it its start."""
        now = dt_util.now()
        max_ahead = timedelta(hours=_f(app.conf, CONF_MAX_AHEAD_H))
        if finish_by is None:
            finish_by = app.finish_by if app.finish_by and app.finish_by > now else None
        prof = app.profile()
        duration_s = duration_min * 60 if duration_min else prof.duration_s
        if finish_by is None:
            usual = _parse_time(app.conf.get(CONF_DEFAULT_FINISH), "07:00:00")
            finish_by, days = next_occurrence(usual, now), 0
            while finish_by < now + max_ahead and finish_by.timestamp() - duration_s < max(now, earliest or now).timestamp():
                days += 1  # too late for it, and nobody asked for that one
                finish_by = next_occurrence(usual, now, days_later=days)
        finish_by = min(finish_by, now + max_ahead)
        job = Job(
            job_id=uuid.uuid4().hex[:8],
            earliest_start=(earliest or now).timestamp(),
            finish_by=finish_by.timestamp(),
            duration_s=duration_s,
            energy_kwh=energy_kwh or prof.energy_kwh,
            status=JOB_WAITING,
        )
        app.job = job
        app.tracker = JobTracker(app.tracker.config)
        self.request_replan()
        self._schedule_save()
        return job

    async def async_cancel(self, subentry_id: str) -> None:
        app = self.appliances[subentry_id]
        if app.job and app.job.status in ACTIVE_STATES:
            if app.job.status in (JOB_RUNNING, JOB_STARTING) and self.active:
                await app.adapter.async_cancel_running()
            app.job.status = JOB_CANCELLED
        self.request_replan()
        self._schedule_save()
        self._notify()
