"""Saving and restoring what must survive a restart."""

from __future__ import annotations

import copy
from collections.abc import Callable
from datetime import datetime
import logging
import time
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from ..adapters import price_source
from ..adapters.sources import tariff_type
from ..const import (
    CONF_CHARGER_ENERGY, CONF_CHARGER_PHASES, CONF_EV_CALENDAR_GEOCODE, CONF_MAX_A, TARGET_PERCENT, TARGET_UNITS,
    GOAL_CALENDAR, GOAL_SOURCES, DEPARTURE_DAYS, TARIFF_SERVICE, CONF_AUTO_SCHEDULE, CONF_AC_POWER, CONF_PV_LIMIT_ENTITY, SUBENTRY_BATTERY,
    EFF_MODE_INTERNET, EFF_MODE_ROUNDTRIP, EFF_MODES, check_roundtrip_table,
)
from ..core.appliance import Job
from ..core.battery_control import BATTERY_MODES, MODE_AUTO, ChargeCostLedger
from ..core.ev import EV_MODE_SMART, EV_MODES, reaction_key
from ..core.efficiency_test import KIND_ROUNDTRIP, TEST_PCT, EfficiencyTest
from .common import ApplianceRuntime, ChargerRuntime, FlexRuntime, VehicleRuntime, _f, _parse_time

_LOGGER = logging.getLogger(__name__)

# what the user chose for the battery, whichever one it is; the rest was learned or measured of it
BATTERY_SETTINGS = ("mode", "trading", "trade_margin", "trade_reserve", "trade_conf", "eff_mode", "eff_learning")


class StoragePart:
    """Saving and restoring what must survive a restart. A part of :class:`..runtime.HomeEMSRuntime`."""

    async def _restore(self) -> None:
        """The saved state. Every part on its own: one that cannot be read (written by a broken version, edited by
        hand) starts afresh, the rest is used; what was stored is then kept aside, see ``_keep_unreadable``."""
        data = await self.store.async_load() or {}
        days = await self.day_store.async_load() or {}
        self._restore_failed = []
        if not isinstance(data, dict):
            self._restore_failed.append("all")
            await self._keep_unreadable(data)
            data = {}

        def of(part: str, sid: str) -> dict:
            return (data.get(part) or {}).get(sid) or {}

        part = self._restore_part
        part("active", self._restore_money, data)
        part("history", self._restore_history, data, days)
        part("solar", self._restore_solar, data)
        part("plans", self._restore_plans, data)
        part("autoconf", self._restore_autoconf, data)
        part("tuning", self._restore_tuning, data)
        part("notices", self._restore_notices, data)
        part("consumption", self._apply_consumption)
        part("loop", self._restore_loop, data)
        part("learned", self._restore_learned, data)
        if self.battery is not None:
            part("battery", self._restore_battery, data)
        part("batteries_off", self._restore_fleet, data)
        part("solar_learn", self._restore_solar_learn, data)
        for sid, v in self.vehicles.items():
            part(f"vehicles.{sid}", lambda sid=sid, v=v: self._restore_vehicle(v, of("vehicles", sid)))
        for sid, ch in self.chargers.items():
            part(f"chargers.{sid}", lambda sid=sid, ch=ch: self._restore_charger(sid, ch, of("chargers", sid)))
        for sid, app in self.appliances.items():
            part(f"appliances.{sid}", lambda sid=sid, app=app: self._restore_appliance(app, of("appliances", sid)))
        for sid, load in self.loads.items():
            part(f"loads.{sid}", lambda sid=sid, load=load: self._restore_load(load, of("loads", sid)))
        for sid, hp in self.hybrids.items():
            part(f"hybrids.{sid}", lambda sid=sid, hp=hp: hp.load(of("hybrids", sid)))
        part("profile", self.profiles.restore, data.get("profile"))
        part("conflicts", self._keep_left_out, data)
        if self._restore_failed and data:
            await self._keep_unreadable(data)

    def _restore_part(self, name: str, restore: Callable[..., None], *args: Any) -> None:
        try:
            restore(*args)
        except Exception as err:  # noqa: BLE001 - whatever is in there: the rest must still be used, and HomeEMS start
            self._restore_failed.append(name)
            _LOGGER.warning("The saved state of %s could not be used and starts afresh: %r", name, err)

    def _unreadable_store(self, key: str) -> Store:
        return Store(self.hass, 1, f"{key}.unreadable")

    async def _keep_unreadable(self, data: Any, key: str = "") -> None:
        """What was stored (under ``key``, else the state), beside it: the next save writes over the parts that could
        not be used."""
        try:
            await self._unreadable_store(key or self.store.key).async_save(data)
        except Exception:  # noqa: BLE001 - only a copy
            _LOGGER.exception("Keeping a copy of the saved state failed")

    def _keep_left_out(self, data: dict) -> None:
        """Devices left out because they write the same entity (see ``_build_devices``): what was saved of them is
        saved again as it is, for when that is solved."""
        self._left_out, self._batteries_off = {}, []
        if not self.conflicts:
            return
        tune, kept = data.get("tuning") or {}, {}
        checks = tune.get("checks") or {}
        for path, stored in ((("chargers",), data), (("appliances",), data), (("loads",), data), (("hybrids",), data),
                             (("tuning", "chargers"), tune), (("tuning", "loads"), tune), (("tuning", "checks", "chargers"), checks)):
            kept[path] = {k: v for k, v in (stored.get(path[-1]) or {}).items() if k in self.conflicts}
        types = {self.entry.subentries[sid].subentry_type for sid in self.conflicts}
        # what was learned is of all batteries together: also when only some of them are left out
        if SUBENTRY_BATTERY in types and (self.battery is None or not self._same_battery(data)):
            own = BATTERY_SETTINGS if self.battery is not None else ()  # those go on with the ones still used
            kept[("battery",)] = {k: v for k, v in (data.get("battery") or {}).items() if k not in own}
            kept[("tuning",)] = {k: tune[k] for k in ("battery_id", "loop", "battery_energy", "battery_roundtrip") if k in tune}
            kept[("tuning", "checks")] = {k: checks[k] for k in ("battery_power", "setpoint") if k in checks}
        self._left_out = kept
        # also of one that is on its own now, and so has no switch
        used = {m.subentry_id for m in self.fleet.members} if self.fleet is not None else set()
        self._batteries_off = [sid for sid in data.get("batteries_off") or []
                               if sid in self.entry.subentries and sid not in used]

    def _with_left_out(self, data: dict) -> dict:
        for path, kept in self._left_out.items():
            at = data
            for key in path:
                at = at[key]
            at.update(kept)
        data["batteries_off"] += self._batteries_off
        return data

    def _same_battery(self, data: dict) -> bool:
        # what was learned of another battery (replaced: removed and added again) does not apply to this one; saved
        # before this was kept (no id): it is this battery's
        tune = data.get("tuning") or {}
        return tune.get("battery_id") in (None, self._battery_key())

    def _restore_money(self, data: dict) -> None:
        self.active = bool(data.get("active", False))
        self.savings_total = float(data.get("savings_total", 0.0))
        # older versions counted only the battery
        self.savings_battery = float(data.get("savings_battery", self.savings_total))
        self.savings_solar = float(data.get("savings_solar", 0.0))
        self.savings_total = self.savings_battery + self.savings_solar

    def _restore_history(self, data: dict, days: dict) -> None:
        self.history = [x for x in data.get("history") or [] if x.get("s", 0) > time.time() - 48 * 3600]
        self._restore_running_quarter(data.get("hist_now"))
        self.ledger.restore(data.get("ledger") or {})
        self.remember_names()
        self.ledger.restore_hours(days)
        if data.get("ledger_t"):  # the time since then was not measured
            self._ledger_gap = max(0.0, time.time() - float(data["ledger_t"]))
        tz_day = lambda ts: dt_util.as_local(dt_util.utc_from_timestamp(ts)).date().isoformat()  # noqa: E731
        tz_hour = lambda ts: dt_util.as_local(dt_util.utc_from_timestamp(ts)).hour  # noqa: E731
        self.ledger.seed(self.history, tz_day, tz_hour)
        self.ledger.seed_hours(self.history, tz_day, tz_hour)

    def _restore_solar(self, data: dict) -> None:
        self.pv_peak_w = float(data.get("pv_peak_w", 0.0))
        self._restore_pv(data)
        self.response_results = dict(data.get("response_results") or {})

    def _restore_pv(self, data: dict) -> None:
        """The solar limit kept from before a restart, for the actuator it was taken from only."""
        self.pv_limited = bool(data.get("pv_limited", False))
        self.pv_restore = data.get("pv_restore") if self.pv_limited else None
        self.pv_restore_for = data.get("pv_restore_for") if self.pv_limited else None
        if self.pv_limited:
            # a give-back belongs to the actuator it was taken from: another entity or unit (a replaced inverter)
            # or a record without that identity gets no write; the user sees the inverter as it is
            ent = self.conf.get(CONF_PV_LIMIT_ENTITY)
            st = self.hass.states.get(ent or "")
            unit = str(st.attributes.get("unit_of_measurement") or "W") if st is not None else None
            mine = self.pv_restore_for or {}
            if (not ent or mine.get("entity") != ent
                    or (mine.get("unit") is not None and unit is not None and mine.get("unit") != unit)):
                _LOGGER.warning("A solar limit kept for %s is not given back to %s: another actuator",
                                mine.get("entity") or "an unknown inverter", ent or "none")
                self.pv_limited, self.pv_restore, self.pv_restore_for = False, None, None

    def _restore_plans(self, data: dict) -> None:
        plans = data.get("plans") or {}
        self._plan_first = {int(k): v for k, v in (plans.get("first") or {}).items()}
        self._plan_last = {int(k): v for k, v in (plans.get("last") or {}).items()}
        self._prune_plans(time.time())

    def _restore_autoconf(self, data: dict) -> None:
        auto = data.get("autoconf") or {}
        self._lag_saved = auto.get("lags") or {}
        for key, learner in self.lag_learners.items():
            learner.restore(self._lag_saved.get(key))
        self.house_judge.restore(auto.get("house"))
        if data.get("price_fc_of") != self._price_kind():
            return  # learned from prices of another kind (with tax, without): start again
        for key, fc in self.price_fc.items():
            fc.restore((data.get("price_fc") or {}).get(key))

    def _price_kind(self) -> str | None:
        """What the learned prices are; None for a sensor with the price that is paid, as it always was."""
        if tariff_type(self.conf) != TARIFF_SERVICE:
            return "blocks:market" if self.learns_bare_prices() else None
        return f"{price_source.domain(self.conf)}:{'all_in' if price_source.all_in(self.conf) else 'market'}"

    def _restore_tuning(self, data: dict) -> None:
        tune = data.get("tuning") or {}
        self.self_tuning = bool(tune.get("enabled", True))
        self._step_s = {k: float(v) for k, v in (data.get("step_s") or {}).items() if isinstance(v, (int, float))}

    def _restore_notices(self, data: dict) -> None:
        self.notifier.restore(data.get("notify"))
        self.notices.restore(data.get("notices"))
        # addresses looked up are kept only while a charger has the consent to look them up
        self._geo = {str(k): v for k, v in (data.get("geo") or {}).items()} if any(
            c.conf.get(CONF_EV_CALENDAR_GEOCODE) for c in self.chargers.values()) else {}

    def _restore_loop(self, data: dict) -> None:
        if self.battery is not None and self.battery.tuner is not None and self._same_battery(data):
            tune = data.get("tuning") or {}
            self.battery.tuner.restore(tune.get("loop") or {})
            self.battery.energy.restore(tune.get("battery_energy") or {})
            self.battery.roundtrip.restore(tune.get("battery_roundtrip") or {})
            chk = tune.get("checks") or {}
            self.grid_check.restore(chk.get("grid") or {})
            self.battery.sign_check.restore(chk.get("battery_power") or {})
            self.battery.sp_check.restore(chk.get("setpoint") or {})
            self._apply_gains()

    def _restore_learned(self, data: dict) -> None:
        tune = data.get("tuning") or {}
        for sid, ch in self.chargers.items():
            ch.full_ratio.restore((tune.get("chargers") or {}).get(sid) or {})
            ch.check.restore(((tune.get("checks") or {}).get("chargers") or {}).get(sid) or {})
        for sid, fl in self.loads.items():
            fl.power.restore((tune.get("loads") or {}).get(sid) or {})

    def _restore_battery(self, data: dict) -> None:
        b = data.get("battery") or {}
        self.battery.mode = b["mode"] if b.get("mode") in BATTERY_MODES else MODE_AUTO
        # changes made on the dashboard win, until the settings form changes the same values
        if b.get("trade_conf") == self._trade_conf():
            self.battery.trading = bool(b.get("trading", self.battery.trading))
            self.battery.trade_margin = float(b.get("trade_margin", self.battery.trade_margin))
            self.battery.trade_reserve = float(b.get("trade_reserve", self.battery.trade_reserve))
        mode = EFF_MODE_ROUNDTRIP if b.get("eff_mode") == "curve" else b.get("eff_mode")  # "curve": see below
        mode = mode if mode in EFF_MODES else EFF_MODE_INTERNET
        if not self._same_battery(data):
            b = {}  # another battery than these were measured of: its health, its tests, what its energy cost
            self.battery.test = None
        self.battery.test_results = dict(b.get("test_results") or {})
        # the separate charge and discharge test is gone: the round trip per power it measured stays
        old = self.battery.test_results.pop("curve", None)
        if old and old.get("points") and KIND_ROUNDTRIP not in self.battery.test_results:
            self.battery.test_results[KIND_ROUNDTRIP] = {
                k: v for k, v in old.items() if k not in ("matrix", "curves", "agreement")} | {"kind": KIND_ROUNDTRIP}
        if b.get("test") and b["test"].get("kind", KIND_ROUNDTRIP) == KIND_ROUNDTRIP:
            try:
                self.battery.test = EfficiencyTest.from_dict(b["test"], time.time())
            except (TypeError, ValueError, KeyError):
                _LOGGER.warning("Could not restore the unfinished battery test")
        self.battery.test_pct = float(b.get("test_pct") or TEST_PCT)
        self.battery.health.restore(b.get("health") or {})
        pc = b.get("plug_check") or {}
        if pc.get("entity") == self.battery.conf.get(CONF_AC_POWER):  # judged again for another plug
            self.battery.plug_check.restore(pc)
        self.battery.eff_mode = mode
        try:
            self.battery.eff_table = check_roundtrip_table([(w, v * 100) for w, v in b.get("eff_table") or []])
        except (TypeError, ValueError, IndexError):
            self.battery.eff_table = []
        self.battery.eff_learning = bool(b.get("eff_learning", True))
        self.battery.sold = bool(b.get("sold", False))
        self.battery.buffer = None
        led = b.get("ledger") or {}
        self.battery.ledger = ChargeCostLedger(led.get("energy_kwh", 0.0), led.get("cost", 0.0))

    def _restore_fleet(self, data: dict) -> None:
        for m in self.fleet.members if self.fleet is not None else ():
            m.enabled = m.subentry_id not in (data.get("batteries_off") or [])

    def _restore_solar_learn(self, data: dict) -> None:
        self.solar_learner.restore(data.get("solar_learn") or {})
        self.solar_sources.restore(data.get("solar_sources") or {})

    @staticmethod
    def _restore_vehicle(v: VehicleRuntime, saved: dict) -> None:
        v.soc.restore(saved.get("soc") or {})
        v.range.restore(saved.get("range") or {})
        v.values = saved.get("values") if isinstance(saved.get("values"), dict) else None
        v.stop_soc = float(saved["stop_soc"]) if saved.get("stop_soc") else None

    def _restore_charger(self, sid: str, ch: ChargerRuntime, c: dict) -> None:
        mode = c.get("mode", ch.mode)
        ch.mode = mode if mode in EV_MODES else EV_MODE_SMART  # also one that is gone (minimum + solar)
        # a value changed on the dashboard wins, until the settings form changes that same value
        form = c.get("form") if isinstance(c.get("form"), dict) else None
        now_form = self._charger_form(ch)
        ch.form = now_form
        if form is None or form.get("target_soc") == now_form["target_soc"]:
            ch.target_soc = c.get("target_soc", ch.target_soc)
        ch.min_soc = c.get("min_soc", ch.min_soc)
        ch.energy_target_kwh = c.get("energy_target_kwh", ch.energy_target_kwh)
        ch.max_current_a = float(c.get("max_current_a") or 0.0)
        ch.paused = bool(c.get("paused", False))
        ch.overdue = bool(c.get("overdue", False))
        ch.charge_on = bool(c.get("charge_on", False))
        ch.own_stop_soc = float(c["stop_soc"]) if c.get("stop_soc") else None
        ch.car_stop.done_t = float(c.get("car_done_t") or 0.0)
        ch.car_stop.done = ch.car_stop.done_t > 0
        ch.start_lag_s = float(c["start_lag_s"]) if c.get("start_lag_s") else None
        ch.own_range.restore(c.get("range") or {})
        ch.reactions.restore(c.get("reaction") or {}, legacy_key=reaction_key(None, ch.phases))
        ch.price_cap = float(c.get("price_cap") or 0.0)
        ch.priority_kwh = float(c.get("priority_kwh") or 0.0)
        ch.session_kwh = float(c.get("session_kwh") or 0.0)
        ch.was_connected = bool(c.get("was_connected", False))
        ch.tag_hides = bool(c.get("tag_hides", False))
        ch.tag_held = str(c["tag_held"]) if c.get("tag_held") and ch.was_connected else None
        ch.unplugged_t = float(c["unplugged_t"]) if c.get("unplugged_t") and not ch.was_connected else None
        meter = c.get("session_meter")
        if ch.was_connected and isinstance(meter, dict) and self._session_by_counter(ch) \
                and meter.get("entity") == ch.conf.get(CONF_CHARGER_ENERGY):
            most_w = _f(ch.conf, CONF_MAX_A) * self._voltage() * int(ch.conf.get(CONF_CHARGER_PHASES) or 1)
            ch.session_energy.restore(meter, most_w)
        self._apply_charger_max(ch)
        if c.get("departure") and (form is None or form.get("departure") == now_form["departure"]):
            ch.departure = _parse_time(c["departure"], "07:00:00")
        if c.get("departure_day") in DEPARTURE_DAYS:
            ch.departure_day = c["departure_day"]
        ch.departure_at = c.get("departure_at")
        ch.session_cost = float(c.get("session_cost") or 0.0)
        ch.session_solar_kwh = float(c.get("session_solar_kwh") or 0.0)
        ch.session_start = c.get("session_start")
        ch.settle_t = ch.session_start if ch.was_connected else None
        ch.target_km = float(c.get("target_km") or 0.0)
        ch.target_unit = c.get("target_unit") if c.get("target_unit") in TARGET_UNITS else TARGET_PERCENT
        ch.goal_source = c.get("goal_source") if c.get("goal_source") in GOAL_SOURCES else GOAL_CALENDAR
        ch.session_prices = [(float(t), float(p)) for t, p in (c.get("session_prices") or [])][-3000:]
        ch.remind_day = c.get("remind_day")
        ch.surplus_day = c.get("surplus_day")
        ch.own_soc.restore(c.get("soc") or {})
        car = self.vehicles.get(c.get("car") or "")
        if car is not None and car.charger_id == sid:
            ch.car, ch.soc = car, car.soc
        ch.car_manual = c.get("car_manual") if c.get("car_manual") in self.vehicles else None
        ch.own_values = c.get("own_values") if isinstance(c.get("own_values"), dict) else None
        ch.values_of = c.get("values_of")
        ch.phase_auto = bool(c.get("phase_auto", True))
        if ch.v2x is not None and isinstance(c.get("v2x"), dict):
            ch.v2x.restore(c["v2x"])
        owner = self.vehicles.get(ch.values_of or "")
        if ch.values_of and (owner is None or not owner.own_settings):
            ch.load_values(ch.own_values)  # that car is gone, or keeps no settings of its own any more
            ch.values_of = None
            self._apply_charger_max(ch)
        elif ch.values_of is None and ch.car is not None and ch.car.own_settings:
            self._car_values(ch, ch.car)  # switched on in its settings while it is here
        trip = c.get("trip")
        if isinstance(trip, dict) and isinstance(trip.get("at"), (int, float)) and trip["at"] > time.time():
            ch.trip = trip  # until the calendar is read again (trip_checked is 0: at the first tick)
        last = self.vehicles.get(c.get("last_car") or "") or ch.car
        if last is not None and last.charger_id == sid:
            ch.last_car = last

    @staticmethod
    def _restore_appliance(app: ApplianceRuntime, a: dict) -> None:
        if a.get("job"):
            app.job = Job.from_dict(a["job"])
        app.learned.runs = a.get("learned", [])
        # changed on the dashboard: until the settings form changes it
        if a.get("auto_schedule_conf") in (None, bool(app.conf.get(CONF_AUTO_SCHEDULE))):
            app.auto_schedule = a.get("auto_schedule", app.auto_schedule)
        app.last_ready = bool(a.get("last_ready", False))
        if a.get("finish_by"):
            app.finish_by = dt_util.parse_datetime(a["finish_by"])

    @staticmethod
    def _restore_load(load: FlexRuntime, fl: dict) -> None:
        form = fl.get("form") if isinstance(fl.get("form"), dict) else None
        load.form = {"comfort": load.comfort, "daily_hours": load.daily_hours}
        if fl.get("comfort") is not None and (form is None or form.get("comfort") == load.form["comfort"]):
            load.comfort = float(fl["comfort"])
        if fl.get("daily_hours") is not None and (form is None or form.get("daily_hours") == load.form["daily_hours"]):
            load.daily_hours = float(fl["daily_hours"])
        load.enabled = bool(fl.get("enabled", True))
        if fl.get("period_end") and fl["period_end"] > time.time():
            load.period_end, load.run_today_s = fl["period_end"], float(fl.get("run_today_s", 0.0))
        if fl.get("entity") in (None, load.adapter.entity):  # else found and set on another device than this one
            load.restored = bool(fl.get("restored", True))
            load.held = fl.get("held") if isinstance(fl.get("held"), dict) else None
            load.before_target = fl.get("before_target")
            load.ours = fl.get("ours") if isinstance(fl.get("ours"), bool) else None
            load.by_user = bool(fl.get("by_user"))
            load.sw.changed_t = min(float(fl.get("off_t") or 0.0), time.time())  # its minimum off time goes on
        if load.legionella is not None:
            load.legionella.load(fl.get("legionella") if isinstance(fl.get("legionella"), dict) else None)

    @staticmethod
    def _charger_form(ch: ChargerRuntime) -> dict:
        """What the settings form gives these values, before the dashboard's own are put over them."""
        return {"target_soc": ch.target_soc, "departure": ch.departure.isoformat()}

    def _data(self) -> dict:
        return self._with_left_out({
            "active": self.active,
            "profile": self.profiles.to_dict(),
            "step_s": self._step_s,
            "notify": self.notifier.to_dict(),
            "notices": self.notices.to_dict(),
            "geo": dict(list(self._geo.items())[-200:]),
            "savings_total": self.savings_total, "savings_battery": self.savings_battery, "savings_solar": self.savings_solar,
            "history": self.history,
            # the quarter running now: after a restart in the same quarter it goes on, an older one is finished
            "hist_now": copy.deepcopy(self._hist) if self._hist is not None else None,
            "ledger": self.ledger.to_dict(),
            # up to when that is booked: what is still waiting to be booked as not measured comes after it
            "ledger_t": (self.last_tick or time.time()) - self._ledger_gap,
            "pv_peak_w": self.pv_peak_w,
            "pv_limited": self.pv_limited,
            "pv_restore": self.pv_restore,
            "pv_restore_for": self.pv_restore_for,
            "response_results": self.response_results,
            "plans": {"first": {str(k): v for k, v in self._plan_first.items()},
                      "last": {str(k): v for k, v in self._plan_last.items()}},
            "autoconf": {"lags": {k: v.to_dict() for k, v in self.lag_learners.items()}, "house": self.house_judge.to_dict()},
            "price_fc": {k: v.to_dict() for k, v in self.price_fc.items() if v.hours},
            "price_fc_of": self._price_kind(),
            "tuning": {
                "enabled": self.self_tuning,
                "battery_id": self._battery_key(),  # what was learned is of this battery
                "loop": self.battery.tuner.to_dict() if self.battery and self.battery.tuner else {},
                "battery_energy": self.battery.energy.to_dict() if self.battery else {},
                "battery_roundtrip": self.battery.roundtrip.to_dict() if self.battery else {},
                "checks": {"grid": self.grid_check.to_dict(),
                           "battery_power": self.battery.sign_check.to_dict() if self.battery else {},
                           "setpoint": self.battery.sp_check.to_dict() if self.battery else {},
                           "chargers": {sid: ch.check.to_dict() for sid, ch in self.chargers.items()}},
                "chargers": {sid: ch.full_ratio.to_dict() for sid, ch in self.chargers.items()},
                "loads": {sid: fl.power.to_dict() for sid, fl in self.loads.items()},
            },
            "battery": {"mode": self.battery.mode, "trading": self.battery.trading,
                        "test_results": self.battery.test_results, "test_pct": self.battery.test_pct,
                        "test": self.battery.test.to_dict() if self.battery.test and self.battery.test.active else None,
                        "plug_check": {**self.battery.plug_check.to_dict(), "entity": self.battery.conf.get(CONF_AC_POWER)},
                        "health": self.battery.health.to_dict(),
                        "eff_mode": self.battery.eff_mode, "eff_learning": self.battery.eff_learning,
                        "eff_table": [[w, v] for w, v in self.battery.eff_table],
                        "trade_margin": self.battery.trade_margin, "trade_reserve": self.battery.trade_reserve,
                        "trade_conf": self._trade_conf(), "sold": self.battery.sold,
                        "ledger": self.battery.ledger.as_dict()} if self.battery else {},
            "batteries_off": [m.subentry_id for m in self.fleet.members if not m.enabled] if self.fleet else [],
            "chargers": {
                sid: {"mode": ch.mode, "form": ch.form, "target_soc": ch.target_soc, "min_soc": ch.min_soc,
                      "energy_target_kwh": ch.energy_target_kwh, "departure": ch.departure.isoformat(),
                      "departure_day": ch.departure_day, "departure_at": ch.departure_at,
                      "session_cost": ch.session_cost, "session_solar_kwh": ch.session_solar_kwh, "session_start": ch.session_start,
                      "max_current_a": ch.max_current_a, "price_cap": ch.price_cap, "priority_kwh": ch.priority_kwh,
                      "session_kwh": ch.session_kwh, "was_connected": ch.was_connected, "tag_held": ch.tag_held, "tag_hides": ch.tag_hides, "unplugged_t": ch.unplugged_t,
                      "session_meter": {**ch.session_energy.to_dict(), "entity": ch.conf.get(CONF_CHARGER_ENERGY)},
                      "paused": ch.paused, "overdue": ch.overdue, "charge_on": ch.charge_on,
                      "stop_soc": ch.own_stop_soc, "car_done_t": ch.car_stop.done_t if ch.car_stop.done else None,
                      "start_lag_s": ch.start_lag_s, "range": ch.own_range.to_dict(),
                      "soc": ch.own_soc.to_dict(), "car": ch.car.subentry_id if ch.car else None,
                      "last_car": ch.last_car.subentry_id if ch.last_car else None,
                      # the calendar's next trip: known at once after a restart (read again soon after)
                      "trip": ch.trip if ch.trip and ch.trip.get("at") else None,
                      "reaction": ch.reactions.to_dict(), "target_km": ch.target_km, "target_unit": ch.target_unit,
                      "goal_source": ch.goal_source, "car_manual": ch.car_manual, "values_of": ch.values_of,
                      "own_values": ch.own_values, "phase_auto": ch.phase_auto,
                      "v2x": ch.v2x.to_dict() if ch.v2x is not None else None,
                      "session_prices": [[round(t, 1), p] for t, p in ch.session_prices], "remind_day": ch.remind_day,
                      "surplus_day": ch.surplus_day}
                for sid, ch in self.chargers.items()
            },
            "vehicles": {sid: {"soc": v.soc.to_dict(), "range": v.range.to_dict(), "values": v.values, "stop_soc": v.stop_soc} for sid, v in self.vehicles.items()},
            "solar_learn": self.solar_learner.to_dict(),
            "solar_sources": self.solar_sources.to_dict(),
            "appliances": {
                sid: {"job": app.job.to_dict() if app.job else None, "learned": app.learned.runs,
                      "auto_schedule": app.auto_schedule, "auto_schedule_conf": bool(app.conf.get(CONF_AUTO_SCHEDULE)), "last_ready": app.last_ready,
                      "finish_by": app.finish_by.isoformat() if app.finish_by else None}
                for sid, app in self.appliances.items()
            },
            "hybrids": {sid: hp.to_dict() for sid, hp in self.hybrids.items()},
            "loads": {
                sid: {"form": fl.form, "comfort": fl.comfort, "daily_hours": fl.daily_hours, "enabled": fl.enabled,
                      "period_end": fl.period_end, "run_today_s": round(fl.run_today_s), "restored": fl.restored,
                      "before_target": fl.before_target, "held": fl.held, "ours": fl.ours, "by_user": fl.by_user,
                      "entity": fl.adapter.entity,
                      "off_t": 0.0 if fl.sw.on else fl.sw.changed_t,
                      "legionella": fl.legionella.to_dict() if fl.legionella is not None else None}
                for sid, fl in self.loads.items()
            },
        })

    @callback
    def _schedule_save(self) -> None:
        if self._stopping or not self._restored:
            return  # the last save is made by the stop itself: a later one would write over the next start's
        self.store.async_delay_save(self._data, 10)

    async def _save(self) -> None:
        if not self._restored:
            return  # the start failed before the saved state was in use: what is stored stays as it is
        await self.store.async_save(self._data())
        await self._save_days(force=True)
        await self.extras.async_save(force=True)

    async def _save_days(self, force: bool = False) -> None:
        """The hours of the days: at most every 15 minutes (and when stopping)."""
        if not self.ledger.hours_changed or (not force and time.time() - self._days_saved < 900):
            return
        self.ledger.hours_changed = False
        self._days_saved = time.time()
        await self.day_store.async_save(self.ledger.hours_dict())

    async def _async_save_periodic(self, _now: datetime | None = None) -> None:
        local = dt_util.now()
        if local.hour != self._counter_hour and local.minute >= 10:  # the hour's statistics are in by then
            self._counter_hour = local.hour
            try:
                await self._fill_battery_counter_hours()
            except Exception:  # noqa: BLE001 - the next hour tries again
                _LOGGER.exception("Reading the battery counters failed")
        self._schedule_save()
        await self._save_days()
        await self.extras.async_save()
