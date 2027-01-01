"""The input of the plan, price forecast, the order of the devices, planning and following the plan."""

from __future__ import annotations

from collections.abc import Callable, Sequence
import copy
from dataclasses import replace
from datetime import datetime, timedelta
import logging
import math
import time
from typing import Any

from homeassistant.util import dt as dt_util

from ..adapters import price_source
from ..adapters.sources import all_in, build_solar, build_tariff, hourly_means, price_hours, price_signature, tariff_type
from ..const import (
    KIND_COOLING, CONF_SURPLUS_ORDER, CONF_GRID_ORDER, SURPLUS_BATTERY, CONF_CONTROL_ENTITY, DEPARTURE_DATE,
    DEPARTURE_DAY_LATER, DEPARTURE_NEXT, DEPARTURE_NONE, CONF_SOLAR_LEARN, CONF_SOLAR_VALUE, SOLAR_SELF,
    CONF_TRADE_MAX_EXPORT_W, CONF_ALLOW_GRID_CHARGE, CONF_KEEP_SUN_ROOM, CONF_SUN_ROOM_LEVEL, CONF_CARE_MAX_SOC, CONF_CARE_MIN_SOC, CONF_CARE_MODE,
    CONF_ECONOMIC_GATE, CONF_EV_EFFICIENCY, CONF_EV_SOLAR_PRIORITY, CONF_NEGATIVE_LOADS,
    CONF_CAR_GOAL_FIRST, CONF_BATTERY_FIRST, CONF_HORIZON_H, CONF_PRICE_ENTITIES, CONF_PRICE_ENTITY, CONF_PRICE_PREDICT_H, TARIFF_BLOCKS, TARIFF_CURRENT, TARIFF_SERVICE,
    CONF_PROTECTED, CONF_SLOT_MINUTES, CONF_SOLAR_POWER, CONF_TERMINAL_FACTOR, DOMAIN, CONF_CHEAP_PCT,
    CONF_EXPENSIVE_PCT, CONF_MIN_ON_MIN, CONF_RATED_POWER_W,
)
from ..core.appliance import ACTIVE_STATES, JOB_RUNNING, JOB_STARTING, JOB_WAITING, RunProfile
from ..core.solar import SolarForecast
from ..core.battery_plan import BatterySpec
from ..core.sun_room import Curve, curves, past_ratios
from ..core.timeline import Slot, average_over
from ..core.flexload import LEVEL_BOOST, LEVEL_LEGIONELLA, LEVEL_SURPLUS, FlexSpec, target_temperature
from ..core.ev import EV_MODE_FAST, EV_MODE_NORMAL, EV_MODE_OFF, EV_MODE_SMART, EV_MODE_SOLAR, EVPlanRequest
from ..core.price_forecast import PriceForecaster
from ..core.planner import ApplianceInput, EVInput, FlexInput, PlannerConfig, PlanResult
from ..core.tariff import DynamicTariff
from .common import (
    BAT_PLAN_SOC_KEEP_S, CHARGER_RATIO_MIN_S, CONNECTION_LOST_S, ChargerRuntime, FlexRuntime, NO_PRICES_NOTICE_S,
    PLAN_MAX_AGE_S, START_LAG_DEFAULT_S, TARGET_SLACK_PCT, _f, next_occurrence,
)

_LOGGER = logging.getLogger(__name__)


class PlanningPart:
    """The input of the plan, price forecast, the order of the devices, planning and following the plan. A part of :class:`..runtime.HomeEMSRuntime`."""

    # ------------------------------------------------------------- price forecast
    def _local_hour(self):
        tz = dt_util.get_time_zone(self.hass.config.time_zone) or dt_util.DEFAULT_TIME_ZONE

        def local(ts: float) -> tuple[int, int]:
            d = datetime.fromtimestamp(ts, tz)
            return d.weekday(), d.hour

        return local

    def _predict_prices(self, now: float, solar: SolarForecast | None) -> None:
        """Learn from the known prices; then extend the tariff with the predicted price up to the set hours ahead
        (only a price list tariff: the current-price type has its own profile, fixed prices need none)."""
        t = self.tariff
        if not isinstance(t, DynamicTariff) or tariff_type(self.conf) == TARIFF_CURRENT:
            return
        series = {"imp": t.import_blocks, "mkt": t.market_blocks, "exp": t.export_blocks}
        for key, blocks in series.items():
            if blocks:
                self.price_fc[key].learn(blocks, now)
        hours = _f(self.conf, CONF_PRICE_PREDICT_H)
        known = t.horizon_end(now)
        end = now + hours * 3600
        if hours <= 0 or end <= known + 3600:
            return
        # the panels' own production per hour (kept in the day ledger): what the sun did to the price
        tz = dt_util.get_time_zone(self.hass.config.time_zone) or dt_util.DEFAULT_TIME_ZONE
        imp = self.price_fc["imp"]
        for day, h in list(self.ledger.hours.items())[-45:]:
            try:
                d0 = datetime.fromisoformat(day).replace(tzinfo=tz)
            except ValueError:
                continue
            seen = h.get("t") or []
            for hr, kwh in enumerate(h.get("sol") or []):
                at = int((d0 + timedelta(hours=hr)).timestamp())
                # an hour that is not over, or mostly not measured, would tell the price followed a dark hour
                whole = at + 3600 <= now and (hr >= len(seen) or seen[hr] >= 1800)
                imp.observe_sun(at, kwh if whole else None)

        def sun_kwh(a: float, b: float) -> float | None:
            if solar is None or not solar.available or all(v is None for v in solar.per_source(a, b)):
                return None
            return solar.energy_kwh(a, b)

        local = self._local_hour()
        fc = imp.predict(known, end, now, local, sun_kwh if self.ledger.hours else None)
        if not fc:
            return
        t.import_blocks = sorted(t.import_blocks + fc)
        for key, attr in (("mkt", "market_blocks"), ("exp", "export_blocks")):
            blocks = getattr(t, attr)
            if blocks:  # a series of its own: its own forecast (or none, then the export rule)
                more = self.price_fc[key].predict(known, end, now, local)
                setattr(t, attr, sorted(blocks + more))
        t.forecast_from = known
        t.forecast_margin = imp.margin()

    def learns_bare_prices(self) -> bool:
        """The prices learned are a list's own, to which tax, VAT and markup are still to be added."""
        return tariff_type(self.conf) in (TARIFF_BLOCKS, TARIFF_SERVICE) and not all_in(self.conf)

    async def _seed_price_history(self) -> None:
        """The weeks before HomeEMS kept the prices itself: the price sensor's own history in the recorder, put on
        the scale of the price list by the hours both know (a sensor may show the price in cents, or with taxes)."""
        fc = self.price_fc["imp"]
        if fc.days() >= 28:
            return
        if not self.learns_bare_prices():  # else HomeEMS's own sensor has tax and VAT in it that the list has not
            await self._seed_own_price_stats(fc)
        if fc.days() >= 28:
            return
        if tariff_type(self.conf) == TARIFF_SERVICE:
            return  # no sensor: a price sensor chosen before belongs to another contract
        pts = await price_hours(self.hass, self.conf.get(CONF_PRICE_ENTITY), 35)
        both = [(pts[h], fc.hours[h]) for h in pts if h in fc.hours]
        if len(both) < 8:
            return
        n = len(both)
        mx, my = sum(x for x, _ in both) / n, sum(y for _, y in both) / n
        sxx = sum((x - mx) ** 2 for x, _ in both)
        syy = sum((y - my) ** 2 for _, y in both)
        if sxx <= 0 or syy <= 0:
            return
        sxy = sum((x - mx) * (y - my) for x, y in both)
        if sxy / math.sqrt(sxx * syy) < 0.9:
            return  # the sensor is not the same price as the list: better nothing than a wrong history
        a = sxy / sxx
        b = my - a * mx
        fc.seed({h: a * v + b for h, v in pts.items()}, time.time())

    async def _seed_own_price_stats(self, fc: PriceForecaster) -> None:
        """HomeEMS's own import price sensor keeps hourly mean statistics in the recorder: the price as HomeEMS used
        it, on the same scale as the price list. Those hours fill the forecaster right away (after an update or a
        restore without stored prices) instead of waiting days for it to learn them live."""
        from homeassistant.helpers import entity_registry as er
        entity = er.async_get(self.hass).async_get_entity_id("sensor", DOMAIN, f"{self.entry.entry_id}_import_price")
        if not entity:
            return
        end = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
        stats = await hourly_means(self.hass, [entity], end - timedelta(days=35), end)
        pts = {int(h): float(v) for h, v in (stats.get(entity) or {}).items() if v is not None and math.isfinite(v)}
        if pts:
            # a wrong reading far outside the rest is left out, whatever the currency (0.25 euro, 90 forint)
            size = sorted(abs(v) for v in pts.values())[len(pts) // 2]
            pts = {h: v for h, v in pts.items() if size <= 0 or abs(v) <= 30 * size}
        if pts:
            fc.seed(pts, time.time())

    def price_forecast_info(self) -> dict | None:
        t = self.tariff
        if not isinstance(t, DynamicTariff) or tariff_type(self.conf) == TARIFF_CURRENT or _f(self.conf, CONF_PRICE_PREDICT_H) <= 0:
            return None
        info = self.price_fc["imp"].info()
        info["from"] = t.forecast_from
        info["hours"] = _f(self.conf, CONF_PRICE_PREDICT_H)
        return info

    # ------------------------------------------------------------- planning
    def _battery_spec(self) -> BatterySpec | None:
        bat = self.battery
        if bat is None:
            return None
        r = bat.adapter.reading()
        if (r.soc is None or not r.capacity_kwh) and self._bat_good is not None \
                and time.time() - self._bat_good[0] < BAT_PLAN_SOC_KEEP_S:
            r = self._bat_good[1]  # a moment without data: plan with the last good reading, not without battery
        if r.soc is None or not r.capacity_kwh:
            return None
        if self.fleet is not None:
            full = self.fleet.nominal()
            r = replace(r, max_charge_w=full.max_charge_w, max_discharge_w=full.max_discharge_w)
        cc, dc = self.battery_eff_curves()
        return BatterySpec(
            capacity_kwh=r.capacity_kwh, soc=r.soc, min_soc=r.min_soc, max_soc=r.max_soc,
            max_charge_w=r.max_charge_w, max_discharge_w=r.max_discharge_w,
            charge_efficiency=cc, discharge_efficiency=dc,
            allow_grid_charge=bool(bat.conf.get(CONF_ALLOW_GRID_CHARGE, True)),
            allow_export=bat.trading,
            trade_min_margin=bat.trade_margin,
            trade_reserve_soc=self.trade_buffer(time.time())[0],
            sold_since_charge=bat.sold,
            trade_max_export_w=_f(bat.conf, CONF_TRADE_MAX_EXPORT_W),
            wear_cost=self.battery_wear()[0],
            # the same check the control makes before discharging: the plan shows no discharge it would not do
            gate_energy_kwh=bat.ledger.energy_kwh, gate_cost=bat.ledger.cost,
            care_min_soc=_f(bat.conf, CONF_CARE_MIN_SOC) if bat.conf.get(CONF_CARE_MODE) else None,
            care_max_soc=_f(bat.conf, CONF_CARE_MAX_SOC),
            gate_roundtrip=self.battery_roundtrip() if self.conf.get(CONF_ECONOMIC_GATE) and not self.extras.co2_steers else None,
            terminal_factor=_f(self.conf, CONF_TERMINAL_FACTOR),
        )

    def charger_deadline(self, ch: ChargerRuntime, now: float, local_now: datetime | None = None) -> float | None:
        """When the car must be charged. Following the calendar: the next event (less the time to leave before it);
        without one, and with the fixed target: the departure set (the next departure time, the day after it, a
        date, or none)."""
        at = ch.trip.get("at") if ch.trip and ch.follows_calendar else None
        ch.trip_applies = at is not None and at > now
        return at if ch.trip_applies else self._set_deadline(ch, now, local_now)

    def _set_deadline(self, ch: ChargerRuntime, now: float, local_now: datetime | None = None) -> float | None:
        if ch.departure_day == DEPARTURE_NONE:
            return None
        local_now = local_now or dt_util.as_local(dt_util.utc_from_timestamp(now))  # the moment asked about
        nxt = next_occurrence(ch.departure, local_now).timestamp()
        if ch.departure_day == DEPARTURE_DATE:
            if ch.departure_at is None:  # chosen without a date: two days after the next departure time
                ch.departure_at = next_occurrence(ch.departure, local_now, days_later=2).timestamp()
            if ch.departure_at > now:
                return ch.departure_at
            ch.departure_day, ch.departure_at = DEPARTURE_NEXT, None  # that departure has passed
            return nxt
        if ch.departure_day == DEPARTURE_DAY_LATER:
            if ch.departure_at is None:
                ch.departure_at = next_occurrence(ch.departure, local_now, days_later=1).timestamp()
            if ch.departure_at > now:
                return ch.departure_at
            ch.departure_day, ch.departure_at = DEPARTURE_NEXT, None  # that departure has passed
        return nxt

    def _ev_inputs(self, now: float) -> list[EVInput]:
        out = []
        local_now = dt_util.now()
        sun_order = self.surplus_order()
        for ch in self.chargers.values():
            if not ch.connected or ch.mode == EV_MODE_OFF or ch.paused:
                continue  # paused by hand: nothing to plan until it is resumed
            if ch.offline_since is not None and now - ch.offline_since >= CONNECTION_LOST_S:
                continue  # it cannot be switched, for longer than a hiccup: planned again when it answers
            if self.identifying_car(ch, now):
                continue  # which car is not known yet: planned once its tag tells (the car set asks a new plan)
            lim = ch.controller.limits
            v = self._voltage() * self.charger_ratio(ch)
            phases = ch.phases
            min_w, max_w = lim.min_current_a * v * phases, lim.max_current_a * v * phases
            if ch.phase_switch is not None and ch.phase_auto:
                # from the least on one phase to the most on all of them
                v, phases = self._voltage(), 1
                full = ch.full_ratio.value if self.self_tuning and ch.full_ratio.seconds >= CHARGER_RATIO_MIN_S else None
                min_w = lim.min_current_a * v
                max_w = max(lim.max_current_a * v, lim.max_current_a * v * ch.phase_switch.many * (full or 1.0))
            # first the departure: whether a trip applies now decides which goal counts
            departs = self.charger_deadline(ch, now, local_now) if ch.mode == EV_MODE_SMART else None
            needed = ch.energy_needed_kwh()
            in_time_s = needed / max(0.1, max_w / 1000) * 3600 * 1.05 + 900  # at full power, with some to spare
            solar_only = ch.mode in (EV_MODE_SOLAR,)
            if ch.mode in (EV_MODE_NORMAL, EV_MODE_FAST):
                deadline = now + in_time_s
            elif ch.mode == EV_MODE_SMART:
                deadline = departs
                # as the control sees it, which stops a hair below the goal: of a large battery that is over 0.1 kWh
                soc = ch.soc.soc
                enough = needed <= 0.1 or soc is not None and soc >= ch.goal_soc - TARGET_SLACK_PCT
                # the departure passed and the car is still here, not yet at the target it had then: no waiting for
                # tomorrow's cheap hours, it charges on now
                if ch.last_deadline is not None and now >= ch.last_deadline and not ch.had_enough and not enough:
                    ch.overdue = True
                if ch.overdue and enough:
                    ch.overdue = False
                begun = (self.plan_error is not None and ch.latest_start is not None and now >= ch.latest_start
                         and ch.last_deadline == deadline)
                if ch.overdue:
                    ch.latest_start = now
                elif enough or deadline is None:
                    ch.latest_start = None
                elif not begun:  # charging makes what is needed less: once begun it goes on, not off and on
                    ch.latest_start = deadline - in_time_s
                ch.last_deadline, ch.had_enough = deadline, enough and soc is not None
                if ch.overdue:
                    deadline = now + in_time_s
                    ch.last_deadline = None
            else:
                deadline = None
            if ch.mode == EV_MODE_SOLAR:
                needed = max(0.0 if ch.hard_limit < 100 else needed, (ch.hard_limit - (ch.soc.soc or 0)) / 100 * ch.soc.capacity_kwh)
            goal = ch.mode == EV_MODE_SMART and deadline is not None
            if needed <= 0.1 and ch.soc.soc is not None and ch.soc.capacity_kwh > 0 and self._sun_past_goal(ch):
                # at its target: what the sun may still add
                eff = max(0.5, min(1.0, _f(ch.car_conf, CONF_EV_EFFICIENCY)))
                needed = max(0.0, (ch.hard_limit - ch.soc.soc) / 100 * ch.soc.capacity_kwh / eff)
                solar_only, deadline, goal = True, None, False
            out.append(EVInput(
                ch.subentry_id, EVPlanRequest(
                    needed, deadline, min_w, max_w, solar_only, price_cap=ch.price_cap if ch.price_cap > 0 else None,
                    # what the charger can really be given: whole current steps, and a pause costs its start delay:
                    # by the sun the waiting time set; a planned start is switched on early by what a start takes
                    # (only what is beyond that early start is lost), then it goes up to its power
                    volts=v, phases=phases, current_step_a=lim.current_step_a,
                    start_delay_s=(ch.sun_delays()[0] if solar_only else max(
                        0.0, (ch.start_lag_s if ch.start_lag_s is not None else START_LAG_DEFAULT_S) - self._start_lead_s(ch)))
                    + ch.controller.config.response_s,
                    charging=ch.current_a > 0),
                protected=not self.battery_may_charge_car(ch),
                solar_priority=self._sun_before_battery(ch.subentry_id),
                grid_priority=self._grid_before_battery(ch.subentry_id),
                sun_rank=sun_order.index(ch.subentry_id),
                goal=goal,
                takes_kwh=ch.car_takes_kwh(needed),
                v2x=ch.v2x.spec() if ch.v2x is not None else None,
            ))
        return out

    def _appliance_inputs(self, now: float) -> list[ApplianceInput]:
        out = []
        for app in self.appliances.values():
            job = app.job
            if job is None or job.status not in ACTIVE_STATES:
                continue
            prof = app.profile()
            # the learned curve is that of the learned run: a run asked with another time or energy goes by its shape
            learned = abs(job.duration_s - prof.duration_s) < 1 and abs(job.energy_kwh - prof.energy_kwh) < 0.001
            prof = RunProfile(job.duration_s, job.energy_kwh, prof.shape, prof.curve_w if learned else None)
            locked = job.status in (JOB_RUNNING, JOB_STARTING) or (
                job.planned_start is not None
                and -app.tracker.config.start_window_s <= job.planned_start - now < 300  # missed: planned again
            )
            if job.status in (JOB_RUNNING, JOB_STARTING) and job.started_t:
                job.planned_start = job.started_t
            out.append(ApplianceInput(app.subentry_id, job, prof, bool(app.conf.get(CONF_PROTECTED)), locked))
        return out

    def _load_fits(self, now: float, load: FlexRuntime) -> bool:
        """Switching this load on stays within the connection: its power on the fullest phase (its phase is not
        known), with what others were sent and do not show yet; one that runs already (a thermostat to be set further)
        only needs what it does not take yet. Unknown phases leave no room to prove."""
        phase_i = self._phase_i
        if not phase_i or self.grid_w is None:
            return False
        need_w = max(0.0, self.load_power(load) - (self._own_w(now, load) if load.adapter.is_on() else 0.0))
        pending, pending_w = self._pending(now, len(phase_i), exclude=load)
        room = min(h - p for h, p in zip(self.grid.headroom_a(phase_i), pending))
        return need_w / self._voltage() <= room and need_w <= self.grid.import_room_w(self.grid_w) - pending_w

    def load_power(self, load: FlexRuntime) -> float:
        """Power while running: learned from the measurement, else the rated power."""
        learned = load.power.get() if self.self_tuning else None
        return learned if learned is not None else _f(load.conf, CONF_RATED_POWER_W)

    def _battery_sun_room(self, now: float, battery_w: float) -> float:
        """What the home battery could still take from the sun on top of what it takes now (W).

        A car without solar priority only gets the surplus beyond this: otherwise the battery, which follows the
        grid meter, would give way to the car and stay empty. Nothing while the battery may not charge now."""
        bat = self.battery
        if bat is None or not self.active or bat.mode == "off":
            return 0.0
        r = bat.adapter.reading()
        d = bat.decision
        if r.soc is None or r.soc >= r.max_soc - 1 or d is None or d.kind == "off":
            return 0.0
        max_ch = d.max_charge_w if d.max_charge_w is not None else (r.max_charge_w or 0.0)
        room = max(0.0, max_ch - max(0.0, battery_w))
        # kept only while the battery shows it takes the sun: one that stays at (nearly) 0 W while offered room (it
        # refuses, lags far behind or is full in its own way) gives the room back after a confirmation window
        if room > 100 and battery_w < 50:
            if self._sun_idle_t is None:
                self._sun_idle_t = now
            if now - self._sun_idle_t >= _f(self.conf, "tune_battery_idle_s"):
                self.sun_room_released = True
                return 0.0
        else:
            self._sun_idle_t = None
        self.sun_room_released = False
        return room

    def _prepare_solar(self, solar: SolarForecast, now: float) -> SolarForecast:
        """Leave out a source that forecasts nothing, and correct the forecast by what the panels did."""
        from homeassistant.helpers import issue_registry as ir

        start = dt_util.start_of_local_day().timestamp()
        self._track_sources(solar)  # before one is left out: that one is compared too
        dropped = solar.drop_empty(start, start + 2 * 86400)
        iid = f"{self.entry.entry_id}_solar_source_empty"
        if dropped:
            if dropped != self._solar_dropped:
                _LOGGER.warning("Solar forecast source(s) left out, they forecast nothing: %s", ", ".join(dropped))
            ir.async_create_issue(self.hass, DOMAIN, iid, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                                  translation_key="solar_source_empty", translation_placeholders={"names": ", ".join(dropped)})
        else:
            ir.async_delete_issue(self.hass, DOMAIN, iid)
        self._solar_dropped = dropped
        learn = bool(self.conf.get(CONF_SOLAR_LEARN, True) and self.conf.get(CONF_SOLAR_POWER))
        if solar.method == "best":
            # what was learned of a source takes the place of the user's own factor, as it does for the forecast as a whole
            solar.ranking = [(r["name"], r["factor"] / solar.scale if learn else 1.0) for r in self.source_ranking(solar.names, solar.scale)
                             if r["error_kwh"] is not None]
        self._solar_raw = solar.raw()
        self._solar_now = solar
        if self.conf.get(CONF_SOLAR_LEARN, True) and self.conf.get(CONF_SOLAR_POWER):
            today = dt_util.now().date().isoformat()
            factor, nowcast = self.solar_learner.factor(today), self.solar_learner.nowcast(now)
            learner = self.solar_learner
            if solar.ranking:
                factor = 1.0  # the source used has its own lasting correction already
            solar.correction = lambda t: learner.scale_at(t, now, factor, nowcast)
        return solar

    def _own_factors(self, names: list[str], scale: float) -> dict[str, float]:
        """Per source its own lasting correction, on top of the user's factor (``scale``); until enough days are
        compared, that of the forecast as a whole."""
        if not (self.conf.get(CONF_SOLAR_LEARN, True) and self.conf.get(CONF_SOLAR_POWER)):
            return dict.fromkeys(names, 1.0)
        whole = self.solar_learner.factor(dt_util.now().date().isoformat())
        return {r["name"]: r["factor"] / scale if r["error_kwh"] is not None else whole for r in self.source_ranking(names, scale)}

    def _sun_ways(self, solar: SolarForecast, now: float) -> Callable[[Sequence[Slot]], list[Curve]] | None:
        """The ways the sun can go, for a battery that charges from the grid and keeps room for it; None: not wanted."""
        bat = self.battery
        if bat is None or not solar.available or not bat.conf.get(CONF_KEEP_SUN_ROOM) or not bat.conf.get(CONF_ALLOW_GRID_CHARGE, True):
            return None
        own = self._own_factors(solar.names, solar.scale)
        today, ratios, settled = dt_util.now().date().isoformat(), [], None
        if self.conf.get(CONF_SOLAR_POWER):
            learn = bool(self.conf.get(CONF_SOLAR_LEARN, True))
            whole = self.solar_learner.factor(today) if learn else 1.0
            days = {k: (v[0] * whole, v[1]) for k, v in self.solar_learner.days.items()}
            days |= self.solar_sources.outcomes({k: v * solar.scale for k, v in own.items()}, solar.ranking[0][0] if solar.ranking else None, solar.method)
            ratios = past_ratios(days, today)
            if learn and self.solar_learner.nowcast(now) is not None:
                settled = lambda t: 0.5 ** (max(0.0, t - now) / self.solar_learner.HALF_S)  # noqa: E731
        fixed = solar.raw()
        return lambda slots: curves(slots, fixed, own, ratios, settled)

    def _track_sources(self, solar: SolarForecast) -> None:
        """Keep what each source says of tomorrow (until midnight), and early in the morning of today when missing."""
        if not self.conf.get(CONF_SOLAR_POWER):
            return
        today = dt_util.start_of_local_day()
        days = [dt_util.start_of_local_day(today + timedelta(days=k, hours=12)) for k in (0, 1, 2)]
        for name, blocks in zip(solar.names, solar.sources):
            for k in (0, 1):
                if k == 0 and dt_util.now().hour >= 6:
                    continue
                a, b = days[k].timestamp(), days[k + 1].timestamp()
                inside = [(max(s, a), min(e, b), w) for s, e, w in blocks if e > a and s < b]
                if inside:
                    self.solar_sources.forecast(days[k].date().isoformat(), name,
                                                sum((e - s) * w for s, e, w in inside) / 3_600_000, replace=k == 1)

    def source_ranking(self, names: list[str], scale: float) -> list[dict]:
        return self.solar_sources.rank(names, dt_util.now().date().isoformat(), scale)

    def solar_info(self) -> dict | None:
        """How the solar forecast compares with what the panels produced, and how it is corrected."""
        if not self.conf.get(CONF_SOLAR_POWER) or self._solar_raw is None:
            return None
        return {**self.solar_learner.info(time.time(), dt_util.now().date().isoformat()),
                "learning": bool(self.conf.get(CONF_SOLAR_LEARN, True)), "dropped": self._solar_dropped,
                "sources": self._solar_raw.names, "method": self._solar_raw.method,
                "ranking": self.source_ranking([*self._solar_raw.names, *self._solar_dropped], self._solar_raw.scale)}

    async def solar_day(self, offset: int = 0) -> dict:
        """Per quarter of today (or tomorrow): what every solar forecast says, what the plan uses and what was measured."""
        noon = dt_util.start_of_local_day() + timedelta(days=offset, hours=12)
        d0 = dt_util.start_of_local_day(noon)
        start, end = d0.timestamp(), dt_util.start_of_local_day(noon + timedelta(days=1)).timestamp()
        day, now = d0.date().isoformat(), time.time()
        times = [start + k * 900 for k in range(round((end - start) / 900))]
        solar = self._solar_now
        out: dict[str, Any] = {"day": day, "now": now, "step": 900, "t": times, "sources": [], "used": None, "measured": None,
                               "power_w": self.solar_w() if self.conf.get(CONF_SOLAR_POWER) else None,
                               "method": solar.method if solar else None, "dropped": self._solar_dropped}
        if solar is None or not solar.available:
            return out
        measured: list[float | None] = [None] * len(times)
        if self.conf.get(CONF_SOLAR_POWER) and offset <= 0:
            found: dict[int, list[float]] = {}
            series = await self.day_power(day)
            for ms, w in zip(series["t"], series["sol"]):
                for k in range(int((ms / 1000 - start) // 900), max(1, series["step"] // 900) + int((ms / 1000 - start) // 900)):
                    found.setdefault(k, []).append(w)
            for q in self.history:  # HomeEMS's own quarters come first: with the fast meter, and there at once
                if q.get("solar") is not None and start <= q["s"] < end:
                    found[int((q["s"] - start) // 900)] = [max(0.0, q["solar"])]
                elif q.get("solar") is None and q.get("grid") is not None and start <= q["s"] < end:
                    found.pop(int((q["s"] - start) // 900), None)  # the meter was out by day: not known, not 0 W
            for k, v in found.items():
                if 0 <= k < len(times) and times[k] < now:
                    measured[k] = sum(v) / len(v)
        last = max((k for k, v in enumerate(measured) if v is not None), default=-1)
        lasting = self.solar_learner.factor(day) if solar.correction and not solar.ranking else 1.0
        raw = solar.raw()
        # what has passed without today's correction, which was made of it
        used = [raw.mean_power(t, t + 900) * lasting if t + 900 <= now else solar.mean_power(t, t + 900) for t in times]
        kwh = lambda values: round(sum(v or 0.0 for v in values) / 4000, 2)  # noqa: E731
        so_far = lambda values: round(sum(w or 0.0 for w, m in zip(values, measured) if m is not None) / 4000, 2)  # noqa: E731
        ranks = {r["name"]: r for r in self.source_ranking(solar.names, solar.scale)}
        before = (self.solar_sources.days.get(day) or {}).get("f") or {}
        for name, blocks in zip(solar.names, solar.sources):
            w = [average_over(blocks, t, t + 900) for t in times]
            r = ranks.get(name) or {}
            out["sources"].append({"name": name, "w": [None if v is None else round(v) for v in w], "kwh": kwh(w), "so_far": so_far(w),
                                   "before": before.get(name), "error_kwh": r.get("error_kwh"), "days": r.get("days", 0),
                                   "used": bool(solar.ranking) and solar.ranking[0][0] == name})
        out["used"] = {"w": [round(v) for v in used], "kwh": kwh(used), "so_far": so_far(used)}
        if last >= 0:
            out["measured"] = {"w": [None if v is None else round(v) for v in measured], "kwh": kwh(measured)}
            out["expected_kwh"] = round(kwh(measured) + kwh(used[last + 1:]), 2)
        return out

    def _usable_solar(self, solar: SolarForecast) -> SolarForecast:
        """The solar forecast the plan may use.

        Without a sensor for what the panels produce, the house use is learned from the meter and the battery
        (grid − battery): any solar power behind the meter is already in it. Adding a forecast on top would count
        that sun twice, or invent sun the meter never sees (a forecast set up for panels that are not on this
        connection). Then the forecast is left out, with a notice.
        """
        from homeassistant.helpers import issue_registry as ir

        iid = f"{self.entry.entry_id}_solar_forecast_unused"
        if solar.available and not self.conf.get(CONF_SOLAR_POWER):
            ir.async_create_issue(self.hass, DOMAIN, iid, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                                  translation_key="solar_forecast_unused")
            return SolarForecast([], solar.method, solar.scale)
        ir.async_delete_issue(self.hass, DOMAIN, iid)
        return solar

    @staticmethod
    def _load_satisfied(load: FlexRuntime) -> bool:
        """Already well beyond the furthest temperature HomeEMS would set (a room of 16 °C with 6 °C to reach): the
        plan expects no power for it."""
        settings = load.settings()
        if settings is None or load.daily:
            return False
        temp = load.adapter.temperature()
        if temp is None:
            return False
        goals = [target_temperature(lv, settings) for lv in (LEVEL_BOOST, LEVEL_SURPLUS)]
        return temp < min(goals) - 2 if load.kind == KIND_COOLING else temp > max(goals) + 2

    def _flex_inputs(self, now: float) -> list[FlexInput]:
        out = []
        for load in self.loads.values():
            if not load.enabled:
                continue
            self._load_period(now, load)
            c = load.conf
            surplus = load.surplus_threshold_w if load.uses_sun else None
            out.append(FlexInput(load.subentry_id, FlexSpec(
                kind=load.kind, power_w=0.0 if self._load_satisfied(load) else self.load_power(load), sun_only=load.sun_only, cheap_pct=_f(c, CONF_CHEAP_PCT),
                expensive_pct=_f(c, CONF_EXPENSIVE_PCT), surplus_w=surplus,
                daily_s=load.daily_hours * 3600 if load.daily else 0.0, ready_by=load.period_end,
                done_today_s=load.run_today_s, min_block_s=_f(c, CONF_MIN_ON_MIN) * 60,
                run_negative=bool(self.conf.get(CONF_NEGATIVE_LOADS, True)), model=self.extras.thermal_input(load),
                legionella=load.legionella.spec(now, self.load_power(load)) if load.legionella is not None else None,
            ), protected=bool(c.get(CONF_PROTECTED)), before_ev=self._sun_before_cars(load.subentry_id),
                after_battery=self.battery is not None and not self._sun_before_battery(load.subentry_id)))
        return out

    def surplus_order_info(self) -> dict:
        """The order of the solar surplus for the settings: each sun-taker with its name and what it is."""
        items = []
        for key in self.surplus_order():
            if key == SURPLUS_BATTERY and self.battery is not None:
                items.append({"key": key, "name": self.battery.name, "kind": "battery"})
            elif key in self.chargers:
                items.append({"key": key, "name": self.chargers[key].name, "kind": "ev_charger"})
            elif key in self.loads:
                load = self.loads[key]
                items.append({"key": key, "name": load.name, "kind": load.kind,
                              "entity": load.conf.get(CONF_CONTROL_ENTITY)})
        return {"order": items, "custom": bool(self.conf.get(CONF_SURPLUS_ORDER))}

    def set_surplus_order(self, keys: list[str] | None) -> None:
        """A new order (None or empty: the default); saved in the options, used from the next control step on (no
        reload: nothing else changes)."""
        known = set(self.surplus_order())
        order = [k for k in dict.fromkeys(keys or []) if k in known]
        options = {**self.entry.options, CONF_SURPLUS_ORDER: order}
        if not order:
            options.pop(CONF_SURPLUS_ORDER, None)
        self.conf[CONF_SURPLUS_ORDER] = order
        self._save_options(options)
        self.request_replan()

    def _sun_battery_first(self) -> bool:
        """How it went before the order of the connection could be set apart: with an order of the solar surplus
        set, the battery first when it stands above every car in it; without one, the old setting (on by default)."""
        if not self.conf.get(CONF_SURPLUS_ORDER):
            return bool(self.conf.get(CONF_BATTERY_FIRST, True))
        order = self.surplus_order()
        cars = [order.index(k) for k in self.chargers if k in order]
        return SURPLUS_BATTERY in order and (not cars or order.index(SURPLUS_BATTERY) < min(cars))

    def grid_order(self) -> list[str]:
        """Who gets the room of a full connection first: the home battery's grid charging and the cars. The order
        set (``CONF_GRID_ORDER``), with a charger added later after the others; unset: as before, from the order of
        the solar surplus (the battery before all cars, or after them)."""
        cars = list(self.chargers)
        default = ([SURPLUS_BATTERY] + cars if self._sun_battery_first() else cars + [SURPLUS_BATTERY]) \
            if self.battery is not None else cars
        saved = [k for k in dict.fromkeys(self.conf.get(CONF_GRID_ORDER) or []) if k in default]
        if not saved:
            return default
        return saved + [k for k in default if k not in saved]

    def _grid_before_battery(self, key: str) -> bool:
        """This car gets the room of a full connection before the home battery's grid charging."""
        order = self.grid_order()
        return key in order and (SURPLUS_BATTERY not in order or order.index(key) < order.index(SURPLUS_BATTERY))

    def _goal_before_battery(self, ch: ChargerRuntime) -> bool:
        """The plan found that this car misses its charging goal when the home battery takes the room first."""
        return ch.mode == EV_MODE_SMART and self.plan is not None and self.plan.valid and ch.subentry_id in self.plan.car_first

    def battery_first(self) -> bool:
        """On a full connection the home battery's grid charging before (at least one of) the cars."""
        order = self.grid_order()
        if SURPLUS_BATTERY not in order:
            return False
        cars = [k for k in self.chargers if k in order]
        return not cars or any(not self._grid_before_battery(k) for k in cars)

    def grid_order_info(self) -> dict:
        """The order of a full connection for the settings."""
        items = []
        for key in self.grid_order():
            if key == SURPLUS_BATTERY and self.battery is not None:
                items.append({"key": key, "name": self.battery.name, "kind": "battery"})
            elif key in self.chargers:
                items.append({"key": key, "name": self.chargers[key].name, "kind": "ev_charger"})
        return {"order": items, "custom": bool(self.conf.get(CONF_GRID_ORDER))}

    def _save_options(self, options: dict[str, Any]) -> None:
        """Save options HomeEMS uses already, without the reload a change in the settings gives. Nothing changed: no
        update comes, so nothing to skip (else the next real change would be taken for this one)."""
        if options == dict(self.entry.options):
            return
        self.quiet_options = options
        self.hass.config_entries.async_update_entry(self.entry, options=options)

    def set_grid_order(self, keys: list[str] | None) -> None:
        """A new order of the connection (None or empty: as the solar surplus); saved in the options, no reload."""
        known = set(self.grid_order())
        order = [k for k in dict.fromkeys(keys or []) if k in known]
        options = {**self.entry.options, CONF_GRID_ORDER: order}
        if not order:
            options.pop(CONF_GRID_ORDER, None)
        self.conf[CONF_GRID_ORDER] = order
        self._save_options(options)
        self.request_replan()

    def _sun_before_battery(self, key: str) -> bool:
        """In the order set (or by the charger's own setting without one): before the home battery."""
        ch = self.chargers.get(key)
        if not self.conf.get(CONF_SURPLUS_ORDER):
            return bool(ch.conf.get(CONF_EV_SOLAR_PRIORITY)) if ch is not None else False
        order = self.surplus_order()
        return key in order and (SURPLUS_BATTERY not in order or order.index(key) < order.index(SURPLUS_BATTERY))

    def _sun_before_cars(self, key: str) -> bool:
        """A device placed before every car in the order set: the plan gives it the sun before the cars."""
        if not self.conf.get(CONF_SURPLUS_ORDER):
            return False
        order = self.surplus_order()
        cars = [order.index(k) for k in self.chargers if k in order]
        return key in order and bool(cars) and order.index(key) < min(cars)

    async def async_plan(self) -> None:
        if self._planning:
            # a plan is being made (perhaps with older inputs): wait for it, then plan again, so whoever asks (a
            # service, a changed setting) gets a plan made after the change
            self._replan_requested = True
            await self._plan_done.wait()
            if self._planning or not self._replan_requested:
                return  # made meanwhile by the control loop
        self._planning = True
        self._plan_done.clear()
        self._replan_requested = False
        self._begin("plan")
        try:
            now = time.time()
            if self._history_day != dt_util.now().date().isoformat() and now >= self._history_retry_t:
                # a new day: the history is read again beside the planning, which goes on with what it has
                self._history_day = dt_util.now().date().isoformat()
                self.entry.async_create_background_task(self.hass, self._async_daily_history(), f"{DOMAIN}_history")
            if tariff_type(self.conf) == TARIFF_SERVICE:
                await price_source.refresh(self.hass, self.conf, now)
            self.tariff = build_tariff(self.hass, self.conf, now, self.price_profile, self._prices_kept)
            jobs = {sid: app.job.job_id for sid, app in self.appliances.items() if app.job is not None}
            self._price_sig = price_signature(self.hass, self.conf)
            fetched = await build_solar(self.hass, self.conf)
            # a forecast source that hung, failed or answered nonsense: the plan goes on without it, and says so
            self.solar_failed = list(getattr(fetched, "failed", None) or [])
            self.solar_failed_reasons = dict(getattr(fetched, "failed_reasons", None) or {})
            solar = self._prepare_solar(self._usable_solar(fetched), now)
            try:
                self._predict_prices(now, solar)
            except Exception:  # noqa: BLE001 - the plan goes on with the known prices
                _LOGGER.exception("Predicting the prices failed")
            for ch in self.chargers.values():
                if ch.adapter.connection_known():  # else the control knows: it keeps the car for a while
                    ch.connected = ch.adapter.connected()
            await self.extras.async_before_plan(now)
            surcharge = self.extras.surcharge(now, self.tariff, now + 5 * 86400)
            cfg = PlannerConfig(
                surcharge=surcharge,
                slot_s=_f(self.conf, CONF_SLOT_MINUTES) * 60, max_horizon_s=_f(self.conf, CONF_HORIZON_H) * 3600,
                battery_first=self.battery_first(), car_goal_first=bool(self.conf.get(CONF_CAR_GOAL_FIRST, True)),
                solar_free=(self.profiles.solar_value or self.conf.get(CONF_SOLAR_VALUE)) == SOLAR_SELF,
                ahead_s=_f(self.conf, CONF_PRICE_PREDICT_H) * 3600 if getattr(self.tariff, "forecast_from", None) else 0.0,
                sun_ways=self._sun_ways(solar, now),
                sun_room_level=str((self.battery.conf if self.battery else {}).get(CONF_SUN_ROOM_LEVEL) or "normal"),
            )
            spec = self._battery_spec()
            # how much reserve to plan with: from the prices ahead (only matters with a battery)
            self.consumption.reserve_q = self._reserve_quantile(now) if spec is not None else None
            # the battery has not reported yet (e.g. right after a restart): plan again as soon as it does
            self._plan_without_battery = self.battery is not None and spec is None
            # a fixed snapshot for the executor: the history and settings may change while it computes
            args = (now, self.tariff, copy.deepcopy(self.consumption), solar, self.grid, spec,
                    self._ev_inputs(now), self._appliance_inputs(now), cfg)
            flex = self._flex_inputs(now)
            self.plan_inputs = {"battery": spec, "cars": args[6], "loads": flex}  # for the technical log
            result: PlanResult
            result, need = await self.hass.async_add_executor_job(self.extras.make_plan, args, flex)
        except Exception as err:  # noqa: BLE001
            _LOGGER.exception("Planning failed")
            self.plan_error = str(err)
            if self.plan is not None and time.time() - self.plan.created > PLAN_MAX_AGE_S:
                self.plan = None  # made for a state of charge and a forecast of long ago: rather by the meter
                self._notify()
            return
        finally:
            self._planning = False
            self._plan_done.set()
            self.last_plan_t = time.time()
            self.plan_runs += 1
            self._end("plan")
        if self._stopping:
            return  # unloaded meanwhile: this result belongs to nothing any more
        self.plan_error = None if result.valid else result.reason
        self._no_prices_t = (self._no_prices_t or time.time()) if self.plan_error == "no_prices" else None
        if self.plan_error == "no_prices" and self._keep_plan(time.time()):
            self._notify()
            return
        self.extras.after_plan(time.time(), need)
        self.plan = result
        self._remember_plan(result, time.time())
        self._apply_plan(result, jobs)
        self._notify()

    def _keep_plan(self, now: float) -> bool:
        """No prices for a new plan: the one there is goes on while it says something about now. The prices it was made
        with do not change, so the quarters of the cars and the devices stay right; the battery's part was made for a
        state of charge that is not true for long."""
        plan = self.plan
        if plan is None or not plan.valid or plan.slot_at(now) is None:
            return False
        if plan.battery is not None and now - plan.created > PLAN_MAX_AGE_S:
            self.plan = replace(plan, battery=None)
        for ch in self.chargers.values():
            if ch.plan_for != (ch.mode, ch.session_start):
                ch.plan_power, ch.next_start = [], None  # for another car, or for charging at once
                if ch.v2x is not None:
                    ch.v2x.apply_plan([], None)
        return True

    def _prices_issue(self, now: float) -> None:
        """A notice while there have been no prices to plan with for a while."""
        from homeassistant.helpers import issue_registry as ir

        iid = f"{self.entry.entry_id}_no_prices"
        if self._no_prices_t is None or now - self._no_prices_t < NO_PRICES_NOTICE_S:
            ir.async_delete_issue(self.hass, DOMAIN, iid)
            return
        source = (price_source.SOURCES.get(price_source.domain(self.conf)) if tariff_type(self.conf) == TARIFF_SERVICE
                  else ", ".join(filter(None, [self.conf.get(CONF_PRICE_ENTITY), *(self.conf.get(CONF_PRICE_ENTITIES) or [])])))
        ir.async_create_issue(self.hass, DOMAIN, iid, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                              translation_key="no_prices", translation_placeholders={"source": source or "-"})

    def _begin(self, step: str) -> None:
        self.busy = {"step": step, "since": time.time(), "expected_s": self._step_s.get(step)}
        self._notify()

    def _end(self, step: str) -> None:
        if self.busy is None or self.busy.get("step") != step:
            return
        took = time.time() - self.busy["since"]
        old = self._step_s.get(step)
        self._step_s[step] = round(took if old is None else 0.5 * old + 0.5 * took, 2)
        self.busy = None
        self._notify()

    def _remember_plan(self, plan: PlanResult, now: float) -> None:
        """Keep, per coming quarter, what this plan intends: for the look-back of plan against reality."""
        if not plan.valid:
            return
        bat = plan.battery if plan.battery and plan.battery.valid else None
        disp = {d.start: d for d in (bat.dispatch if bat else [])}
        for sl in plan.slots:
            key = int(sl.start)
            if key % 900 or sl.start < now:
                continue  # only whole quarters that have not begun
            d = disp.get(sl.start)
            snap = {
                "h": round(sl.expected_w if sl.expected_w is not None else sl.loads.get("house", 0.0)),
                "ip": round(sl.import_price, 5),
                "g": round(d.grid_w) if d else round(sl.load_w + sl.fixed_load_w - sl.solar_w),
            }
            if d:
                snap.update({"b": round(d.battery_w), "soc": round(d.soc, 1), "a": d.action})
            self._plan_first.setdefault(key, {**snap, "t": int(now)})
            self._plan_last[key] = snap
        self._prune_plans(now)

    def _prune_plans(self, now: float) -> None:
        cutoff = now - 48 * 3600
        for store in (self._plan_first, self._plan_last):
            for k in [k for k in store if k < cutoff]:
                del store[k]

    def _apply_plan(self, plan: PlanResult, jobs: dict[str, str] | None = None) -> None:
        """The plan to the devices. ``jobs``: the runs it was made for (one asked for meanwhile waits for its own)."""
        for load in self.loads.values():
            fp = plan.flex.get(load.subentry_id)
            if fp is None:
                load.levels, load.planned_s, load.shortfall_s = [], 0.0, 0.0
                continue
            load.levels = [(s.start, s.end, lv) for s, lv in zip(plan.slots, fp.levels)]
            if load.legionella is not None:
                load.legionella.planned = next((a for a, _b, lv in load.levels if lv == LEVEL_LEGIONELLA), None)
            load.planned_s, load.shortfall_s = fp.planned_s, fp.shortfall_s
            load.temps = [(s.start, t) for s, t in zip(plan.slots, fp.temps)]
        for ch in self.chargers.values():
            evp = plan.ev.get(ch.subentry_id)
            ch.plan_for = (ch.mode, ch.session_start)
            if ch.v2x is not None:
                ch.v2x.apply_plan(plan.slots, plan.v2x.get(ch.subentry_id))
            if evp is None:
                ch.plan_power, ch.planned_kwh, ch.shortfall_kwh, ch.next_start, ch.planned_cost = [], 0.0, 0.0, None, None
                continue
            ch.plan_power = [(s.start, s.end, w) for s, w in zip(plan.slots + plan.ahead, evp.power_by_slot) if w > 0]
            ch.planned_kwh, ch.shortfall_kwh, ch.planned_cost = evp.energy_kwh, evp.shortfall_kwh, evp.cost
            ch.next_start = ch.plan_power[0][0] if ch.plan_power else None
        for app in self.appliances.values():
            job = app.job
            if job is None or job.status != JOB_WAITING or (jobs is not None and jobs.get(app.subentry_id) != job.job_id):
                continue
            result = plan.appliances.get(app.subentry_id)
            if result is None:
                continue  # locked: keep the planned start
            best, first = result
            if best is None:
                job.planned_start, job.message = None, "no_feasible_start"
            else:
                job.planned_start, job.planned_cost = best.start, best.cost
                job.cost_if_now = first.cost if first else None
                job.message = None
