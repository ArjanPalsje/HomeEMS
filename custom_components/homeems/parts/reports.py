"""Names of the devices, day and month reports, and the overview of what was learned."""

from __future__ import annotations

import copy
from datetime import timedelta

from homeassistant.util import dt as dt_util

from ..adapters.sources import hourly_energy, hourly_means
from ..const import (
    ENERGY_COUNTER, CONF_BAT_CHARGE_ENERGY, CONF_BAT_DISCHARGE_ENERGY, CONF_BATTERY_POWER, CONF_BATTERY_POWER_INVERT,
    CONF_CHARGE_POWER, CONF_CHARGER_POWER, CONF_DISCHARGE_POWER, CONF_GRID_POWER, CONF_GRID_POWER_INVERT,
    CONF_POWER_ENTITY, CONF_SOLAR_POWER,
)
from ..core.autotune import BatteryEnergyLearner, PowerLearner
from ..core.ev import ReactionLearners
from ..core.timeline import interp_curve


class ReportPart:
    """Names of the devices, day and month reports, and the overview of what was learned. A part of :class:`..runtime.HomeEMSRuntime`."""

    def device_kinds(self) -> dict[str, str]:
        return {sid: kind for kind, group in (("charger", self.chargers), ("appliance", self.appliances), ("load", self.loads),
                                              ("monitor", self.monitors)) for sid in group}

    def remember_names(self) -> None:
        """Keep the name of every device in the ledger: one removed later is still named in the history."""
        kinds = self.device_kinds()
        for sid, name in self.device_names(current=True).items():
            self.ledger.names[sid] = {"name": name, "kind": kinds.get(sid)}

    def device_names(self, current: bool = False) -> dict[str, str]:
        """The name per device id: the devices there are now, and (unless ``current``) the ones removed since."""
        names: dict[str, str] = {} if current else {k: v["name"] for k, v in self.ledger.names.items()}
        for group in (self.chargers, self.appliances, self.loads, self.monitors):
            for sid, dev in group.items():
                names[sid] = dev.name
        return names

    def report_data(self, period: str) -> dict:
        """A month (``2026-11``) or a year (``2026``) of the energy ledger."""
        if len(period) == 7:
            return self.ledger.month(int(period[:4]), int(period[5:7]))
        return self.ledger.year(int(period[:4]))

    async def day_report(self, day: str) -> dict:
        """One day for the history tab: the totals HomeEMS counted and its energy per hour. A day HomeEMS has no hours
        of (before it kept them, or before it was installed) is read from the recorder's hourly statistics of the
        configured sensors, as far as they go back: then without money, and an hour nets import and export."""
        from ..core.report import HOUR_KEYS, _derived  # noqa: PLC0415

        out = self.ledger.day(day)
        source = "ems" if out and out.get("hours") else None
        if source is None:
            rec = await self._day_from_recorder(day)
            if rec is not None:
                source = "recorder"
                if out is None:  # nothing counted that day: the totals are the sum of the hours
                    out = _derived({k: sum(rec[k]) for k in HOUR_KEYS} | {"t": 0.0})
                    out["dev"] = {sid: sum(v) for sid, v in rec["dev"].items()}
                out["hours"] = rec
        names, kinds, now = self.device_names(), self.device_kinds(), self.device_names(current=True)
        kinds = {k: v.get("kind") for k, v in self.ledger.names.items()} | kinds
        days = sorted(self.ledger.days)
        return {"day": day, "first": days[0] if days else None, "source": source, "data": out,
                "devices": [{"id": sid, "name": names.get(sid), "kind": kinds.get(sid), "removed": sid not in now}
                            for sid in (out or {}).get("dev") or {}],
                "has_solar": self.ledger.has_solar or bool(self.conf.get(CONF_SOLAR_POWER)), "has_battery": self.battery is not None}

    async def _day_series(self, day: str, period: str) -> list[tuple[float, dict]] | None:
        """The configured sensors' mean power per ``period`` (``5minute`` or ``hour``) over a local day, with HomeEMS's
        signs: ``[(ts, {"grid": + import, "sol", "bat": + charging, "use", "dev": {id: W}})]``."""
        from datetime import date as _date  # noqa: PLC0415

        try:
            d0 = _date.fromisoformat(day)
        except ValueError:
            return None
        start, end = dt_util.start_of_local_day(d0), dt_util.start_of_local_day(d0 + timedelta(days=1))
        grid = self.conf.get(CONF_GRID_POWER)
        if not grid:
            return None
        solar = self.conf.get(CONF_SOLAR_POWER)
        bats = self._battery_confs()
        devs = {c.subentry_id: c.conf.get(CONF_CHARGER_POWER) for c in self.chargers.values()}
        devs |= {x.subentry_id: x.conf.get(CONF_POWER_ENTITY) for g in (self.appliances, self.loads, self.monitors) for x in g.values()}
        devs = {k: v for k, v in devs.items() if v}
        ids = [grid, solar, *devs.values(), *(bc.get(k) for bc in bats
                                              for k in (CONF_BATTERY_POWER, CONF_CHARGE_POWER, CONF_DISCHARGE_POWER))]
        stats = await hourly_means(self.hass, [i for i in ids if i], start, end, period)
        if not stats.get(grid):
            return None

        def at(ent: str | None, ts: float) -> float:
            return (stats.get(ent) or {}).get(ts, 0.0) if ent else 0.0

        out = []
        for ts in sorted(stats[grid]):
            g = stats[grid][ts] * (-1 if self.conf.get(CONF_GRID_POWER_INVERT) else 1)
            sol = max(0.0, at(solar, ts))
            b = 0.0
            for bc in bats:
                if bc.get(CONF_BATTERY_POWER):
                    b += at(bc[CONF_BATTERY_POWER], ts) * (-1 if bc.get(CONF_BATTERY_POWER_INVERT) else 1)
                else:
                    b += at(bc.get(CONF_CHARGE_POWER), ts) - at(bc.get(CONF_DISCHARGE_POWER), ts)
            out.append((ts, {"grid": g, "sol": sol, "bat": b, "use": max(0.0, g + sol - b),
                             "dev": {sid: max(0.0, at(e, ts)) for sid, e in devs.items() if stats.get(e)}}))
        return out

    async def _day_from_recorder(self, day: str) -> dict | None:
        rows = await self._day_series(day, "hour")
        if not rows:
            return None
        hours: dict = {k: [0.0] * 24 for k in ("imp", "exp", "sol", "bin", "bout", "use")}
        hours["dev"] = {}
        counted = await self._counter_hours_of(day)  # the battery's own counters, where it has them
        for ts, r in rows:
            h = dt_util.as_local(dt_util.utc_from_timestamp(ts)).hour
            for k, w in (("imp", max(0.0, r["grid"])), ("exp", max(0.0, -r["grid"])), ("sol", r["sol"]), ("bin", max(0.0, r["bat"])),
                         ("bout", max(0.0, -r["bat"])), ("use", r["use"])):
                hours[k][h] += w / 1000
            for sid, w in r["dev"].items():
                hours["dev"].setdefault(sid, [0.0] * 24)[h] += w / 1000
        if counted and self.battery_energy_source() == ENERGY_COUNTER:
            kin, kout = counted
            for h in set(kin) & set(kout):
                hours["bin"][h], hours["bout"][h] = kin[h], kout[h]
        return hours

    async def _counter_hours_of(self, day: str) -> tuple[dict[int, float], dict[int, float]] | None:
        """The battery's own counters per local hour of ``day`` (kWh in, kWh out), from the recorder's statistics."""
        from datetime import date as _date  # noqa: PLC0415

        bat = self.battery
        if bat is None or self._has_plug(bat):
            return None
        c, d = bat.conf.get(CONF_BAT_CHARGE_ENERGY), bat.conf.get(CONF_BAT_DISCHARGE_ENERGY)
        if not c or not d:
            return None
        try:
            d0 = _date.fromisoformat(day)
        except ValueError:
            return None
        start = dt_util.start_of_local_day(d0)
        stats = await hourly_energy(self.hass, [c, d], start, dt_util.start_of_local_day(d0 + timedelta(days=1)))
        out: tuple[dict[int, float], dict[int, float]] = ({}, {})
        for ent, i in ((c, 0), (d, 1)):
            for ts, kwh in (stats.get(ent) or {}).items():
                t = dt_util.as_local(dt_util.utc_from_timestamp(ts))
                if t.date() == d0:
                    out[i][t.hour] = out[i].get(t.hour, 0.0) + kwh
        return out if out[0] or out[1] else None

    async def day_power(self, day: str) -> dict:
        """The power over a day for the history tab: per 5 minutes while the recorder still has those (about 10
        days), else per hour; mean W with HomeEMS's signs."""
        step, rows = 300, await self._day_series(day, "5minute")
        if not rows:
            # the sensors keep no statistics (or the recorder is off): HomeEMS's own quarters of the last two days
            rows = [(q["s"], {"grid": q["grid"], "sol": max(0.0, q.get("solar") or 0.0), "bat": q.get("bat") or 0.0,
                              "use": max(0.0, q["grid"] + max(0.0, q.get("solar") or 0.0) - (q.get("bat") or 0.0)),
                              "dev": {k: max(0.0, v) for k, v in (q.get("loads") or {}).items()}})
                    for q in self.history if q.get("grid") is not None
                    and dt_util.as_local(dt_util.utc_from_timestamp(q["s"])).date().isoformat() == day]
            step = 900
        if not rows:
            step, rows = 3600, await self._day_series(day, "hour")
        rows = rows or []
        devs = sorted({sid for _ts, r in rows for sid in r["dev"]})
        r1 = lambda v: round(v, 1)  # noqa: E731
        return {"day": day, "step": step, "t": [int(ts * 1000) for ts, _r in rows],
                **{k: [r1(r[k]) for _ts, r in rows] for k in ("grid", "sol", "bat", "use")},
                "dev": {sid: [r1(r["dev"].get(sid, 0.0)) for _ts, r in rows] for sid in devs}}

    def report_pdf(self, period: str) -> bytes:
        return self.report_job(period)()

    def report_job(self, period: str):
        """Take the report's numbers now (on the event loop: the ledger changes while the loop runs) and return
        the PDF builder, safe to run in an executor."""
        from datetime import date as _date
        from functools import partial as _partial

        from ..core.report_pdf import ReportContext, build_report

        info = self.net_metering_info()
        ctx = ReportContext(
            lang="nl" if str(self.hass.config.language or "").startswith("nl") else "en",
            currency=self.hass.config.currency or "EUR", title=self.entry.title or "HomeEMS",
            today=dt_util.now().date(), devices=self.device_names(), has_battery=self.battery is not None,
            has_solar=self.ledger.has_solar or bool(self.conf.get(CONF_SOLAR_POWER)),
            net_end=_date.fromisoformat(info["end"]) if info and info["end"] else None, net_enabled=info is not None)
        return _partial(build_report, copy.deepcopy(self.report_data(period)), ctx)

    def tuning_info(self) -> dict:
        """What self-tuning has learned so far (for the sensor and the dashboard)."""
        out: dict = {"enabled": self.self_tuning}
        bat = self.battery
        if bat is not None and bat.tuner is not None:
            g, m = bat.pi.config, bat.tuner.model
            curve, seen = self.battery_rt_curve()
            out["battery"] = {
                "kp": round(g.kp, 3), "ki": round(g.ki, 3), "settle_s": round(g.settle_s, 1),
                "fits": bat.tuner.fits, "oscillations": bat.tuner.oscillations,
                "fast_step": ("off" if not bat.fast_step_w else "on" if bat.pi.config.fast_step_w else "paused"),
                "fast_trips": bat.tuner.fast_trips, "last_action": bat.tuner.last_action,
                "last_action_t": bat.tuner.last_action_t or None,
                "gain": round(m.gain, 2) if m else None, "dead_time_s": round(m.dead_time_s, 1) if m else None,
                "time_constant_s": round(m.time_constant_s, 1) if m else None,
                "roundtrip_efficiency": round(interp_curve(curve, (curve[0][0] + curve[-1][0]) / 2), 3),
                "charge_runs": bat.energy.charge_runs, "discharge_runs": bat.energy.discharge_runs,
                # the round trip against power: [[W, efficiency], ...] once learned
                "roundtrip_curve": [[round(w), round(e, 3)] for w, e in curve] if seen else [],
            }
        out["autoconf"] = self.autoconf_info()
        out["chargers"] = {
            sid: {"ratio": round(ch.power_ratio.value, 3) if ch.power_ratio.value is not None else None,
                  "ready": ch.power_ratio.ready}
            for sid, ch in self.chargers.items()
        }
        out["loads"] = {
            sid: {"power_w": round(fl.power.value) if fl.power.value is not None else None, "ready": fl.power.ready}
            for sid, fl in self.loads.items()
        }
        sun = self.solar_info()
        if sun is not None:
            out["solar"] = sun
        if self._cons_learned:
            out["consumption"] = {**self._cons_learned[1], "used": self.self_tuning}
            if self.consumption.reserve_q is not None:
                out["consumption"]["reserve_q"] = round(self.consumption.reserve_q, 2)
                out["consumption"]["margin_factor"] = round(self.consumption.margin_factor, 2)
        check = self.consumption_check()
        if check:
            out.setdefault("consumption", {})["check"] = check
        learned = (bool(bat and bat.tuner and bat.tuner.fits) or bool(self._cons_learned)
                   or any(c.power_ratio.ready for c in self.chargers.values())
                   or any(fl.power.ready for fl in self.loads.values()))
        out["checks"] = self.sensor_checks()
        out["state"] = "off" if not self.self_tuning else ("tuned" if learned else "learning")
        return out

    async def async_set_self_tuning(self, on: bool) -> None:
        self.self_tuning = on
        self._apply_gains()
        self._apply_consumption()
        self.request_replan()
        self._schedule_save()
        self._notify()

    async def async_reset_tuning(self) -> None:
        """Forget everything learned and go back to the configured values."""
        if self.battery is not None and self.battery.tuner is not None:
            self.battery.tuner.clear()  # what was learned goes; the guard's damping (a safety state) stays
            # learn the efficiency from the history again, but not from before a "forget" (that stays forgotten)
            self.battery.energy = BatteryEnergyLearner(reset_at=self.battery.energy.reset_at)
            self._fits_seeded = False
            self._apply_gains()
        for ch in self.chargers.values():
            ch.power_ratio = PowerLearner(0.2, 1.15, min_s=900)
            ch.other_ratio = PowerLearner(0.2, 1.15, min_s=900)
            ch.reactions = ReactionLearners()
        for fl in self.loads.values():
            fl.power = PowerLearner(30.0, 100_000.0, min_s=1800)
        self.request_replan()
        self._schedule_save()
        self._notify()
