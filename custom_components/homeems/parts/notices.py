"""Sensor checks, repairs and the notices of the dashboard's bell."""

from __future__ import annotations

from datetime import timedelta
import logging
import time

from homeassistant.util import dt as dt_util

from ..adapters.charger import CHARGING_W
from ..const import (
    CONF_EV_SURPLUS_NOTIFY, CONF_EV_SURPLUS_NOTIFY_W, CONF_EV_SURPLUS_NOTIFY_KWH, CONF_EV_NEGATIVE_CHARGE,
    CONF_EV_PLUG_REMINDER, CONF_EV_PLUG_REMINDER_TIME, CONF_EV_PLUG_REMINDER_PEOPLE, CONF_CAPACITY_KWH,
    CONF_BATTERY_POWER, CONF_CHARGER_POWER, CONF_EXPORT_COST, CONF_NET_METERING_END, CONF_NEGATIVE_LOADS,
    CONF_GRID_POWER, CONF_SOLAR_POWER, DOMAIN, EFF_MODE_MANUAL, CONF_SETPOINT_ENTITY,
)
from ..core.curtail import FREE
from ..core.report import month_back
from ..core.ev import EV_MODE_OFF
from ..core.timeline import expected_roundtrip
from ..core.wording import is_dutch
from .common import CAR_HAS_ENOUGH, CARD_LOST_S, TAG_AGAIN_S, TAG_MISSING_S, _f, _parse_time

_LOGGER = logging.getLogger(__name__)


class NoticePart:
    """Sensor checks, repairs and the notices of the dashboard's bell. A part of :class:`..runtime.HomeEMSRuntime`."""

    def sensor_checks(self) -> list[dict]:
        """What the sensor checks found: per check its sensor, and ``state`` None (not judged yet), ``ok`` or a
        problem code, with details (the ratio seen, the delay)."""
        out: list[dict] = []
        bat = self.battery
        if bat is not None:
            r = bat.adapter.reading()
            b_code, b_det = bat.sign_check.verdict(r.capacity_kwh)
            g_code, g_det = self.grid_check.verdict()
            if b_code == "battery_sign" and g_code == "grid_sign":
                g_code, g_det = None, {}  # the battery's own sign explains it
            s_code, s_det = bat.sp_check.verdict()
            out += [
                {"check": "grid", "name": None, "entity": self.conf.get(CONF_GRID_POWER), "state": g_code, **g_det},
                {"check": "battery_power", "name": bat.name, "entity": bat.conf.get(CONF_BATTERY_POWER), "state": b_code, **b_det},
                {"check": "setpoint", "name": bat.name, "entity": bat.conf.get(CONF_SETPOINT_ENTITY), "state": s_code, **s_det},
            ]
        hs = self.battery_health() if bat is not None else None
        if hs is not None:
            out.append({"check": "health", "name": bat.name, "entity": None,
                        "state": "battery_health" if hs["warn"] else "ok" if len(hs["points"]) >= 14 else None,
                        "ratio": round(hs["health"] * 100) if hs["health"] else None, "start": hs["start_kwh"],
                        "now": hs["now_kwh"]})
        for ch in self.chargers.values():
            c_code, c_det = ch.check.verdict()
            out.append({"check": "charger", "name": ch.name, "entity": ch.conf.get(CONF_CHARGER_POWER), "state": c_code, **c_det})
        return out

    def _track_health(self, now: float) -> None:
        """A point a day for the battery's health, from the energy per percent learned with the meter in use."""
        bat = self.battery
        if bat is None:
            return
        e = bat.energy
        if e.charge_runs < 3 or e.discharge_runs < 3:
            return
        src = "plug" if self._has_plug(bat) else "counter" if all(v is not None for v in self._battery_counters(bat)) else "power"
        if bat.health.add(now, e.charge_kwh_per_pct, e.discharge_kwh_per_pct, src, e.charge_runs + e.discharge_runs):
            self._schedule_save()

    def battery_health(self) -> dict | None:
        bat = self.battery
        if bat is None:
            return None
        return bat.health.summary(bat.adapter.reading().capacity_kwh or _f(bat.conf, CONF_CAPACITY_KWH) or None)

    def _update_issues(self) -> None:
        """Turn what the sensor checks found into repair notices in Home Assistant; gone once it is right."""
        from homeassistant.helpers import issue_registry as ir

        now_ids: set[str] = set()
        for c in self.sensor_checks():
            code = c["state"]
            if not code or code == "ok":
                continue
            iid = f"{self.entry.entry_id}_{code}_{c['entity'] or c['check']}".replace(".", "_")
            now_ids.add(iid)
            if iid in self._issues:
                continue
            ph = {"entity": c["entity"] or "-", "name": c["name"] or "-", "ratio": str(c.get("ratio", "-")),
                  "delay": str(c.get("delay_s", "-")), "start": str(c.get("start", "-")), "now": str(c.get("now", "-"))}
            ir.async_create_issue(
                self.hass, DOMAIN, iid, is_fixable=False, translation_key=f"check_{code}", translation_placeholders=ph,
                severity=ir.IssueSeverity.ERROR if code == "setpoint_sign" else ir.IssueSeverity.WARNING)
            _LOGGER.warning("Sensor check: %s (%s)", code, c["entity"])
        for iid in self._issues - now_ids:
            ir.async_delete_issue(self.hass, DOMAIN, iid)
        self._issues = now_ids

    # ------------------------------------------------------------- net metering and reports
    def net_metering_info(self) -> dict | None:
        """Whether net metering applies, until when, and what export earns without it now."""
        nm = getattr(self.tariff, "net_metering", None)
        if nm is None or not nm.enabled:
            return None
        end = dt_util.as_local(dt_util.utc_from_timestamp(nm.end_ts)).date() if nm.end_ts else None
        days = (end - dt_util.now().date()).days if end else None
        return {"end": end.isoformat() if end else None, "days": days, "active": nm.active(time.time()),
                "export_after": self.export_price_nonet, "export_cost": _f(self.conf, CONF_EXPORT_COST),
                "by_law": not self.conf.get(CONF_NET_METERING_END) and end is not None}

    def _net_metering_issue(self) -> None:
        """A notice in the month before net metering ends: check the export compensation and costs."""
        from homeassistant.helpers import issue_registry as ir

        info = self.net_metering_info()
        iid = f"{self.entry.entry_id}_net_metering_ending"
        if info and info["days"] is not None and 0 < info["days"] <= 31:
            cur = self.hass.config.currency
            fmt = (lambda v: f"{v:.3f} {cur}") if info["export_after"] is not None else (lambda v: "-")
            ir.async_create_issue(self.hass, DOMAIN, iid, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                                  translation_key="net_metering_ending", translation_placeholders={
                                      "days": str(info["days"]), "date": info["end"],
                                      "price": fmt(info["export_after"]) if info["export_after"] is not None else "-",
                                      "cost": f"{info['export_cost']:.3f} {cur}"})
        else:
            ir.async_delete_issue(self.hass, DOMAIN, iid)

    def negative_price_now(self) -> bool:
        return any(p is not None and p < 0 for p in (self.import_price, self.export_price))

    def negative_price_info(self) -> dict:
        """The next (or current) stretch with a price below zero in the known prices, and the lowest prices then."""
        if self.tariff is None:
            return {}
        now = time.time()
        start = end = None
        low_imp = low_exp = None
        for b0, b1, imp, exp in self.tariff.blocks(now, self.tariff.known_end(now)):
            neg = imp < 0 or exp < 0
            if neg and (end is None or abs(b0 - end) < 1):
                start = b0 if start is None else start
                end = b1
                low_imp = imp if low_imp is None else min(low_imp, imp)
                low_exp = exp if low_exp is None else min(low_exp, exp)
            elif start is not None:
                break
        iso = lambda ts: dt_util.as_local(dt_util.utc_from_timestamp(ts)).isoformat() if ts else None  # noqa: E731
        return {"next_start": iso(start), "next_end": iso(end), "lowest_import_price": low_imp,
                "lowest_export_price": low_exp, "solar_limited": self.limiter.state != FREE}

    # ------------------------------------------------------------- notices (the bell on the dashboard)
    def notice_list(self) -> list[dict]:
        """What the dashboard shows under the bell: HomeEMS's own notices and its repair notices in Home Assistant."""
        from homeassistant.helpers import issue_registry as ir

        out = self.notices.active(time.time())
        for issue in ir.async_get(self.hass).issues.values():
            if issue.domain != DOMAIN or issue.dismissed_version is not None or not issue.active:
                continue
            sev = str(getattr(issue.severity, "value", issue.severity) or "warning")
            out.append({"id": "issue:" + issue.issue_id, "kind": "issue",
                        "level": "error" if sev in ("error", "critical") else "warning",
                        "since": issue.created.timestamp() if issue.created else 0.0, "until": None,
                        "params": {"key": issue.translation_key or "", **(issue.translation_placeholders or {})}})
        levels = ("error", "warning", "info")
        out.sort(key=lambda n: (levels.index(n["level"]), -n["since"]))
        return out

    def dismiss_notice(self, nid: str) -> bool:
        if not self.notices.dismiss(nid):
            return False
        self._schedule_save()
        self._notify()
        return True

    def _price_notices(self, now: float) -> None:
        """A price below zero now, or coming: what HomeEMS does then."""
        if self.negative_price_now():
            self.notices.post("negative_now", "negative_now", now, "info", {
                "import": self.import_price, "export": self.export_price, "solar_limited": self.limiter.state != FREE,
                "cars": [ch.name for ch in self.chargers.values() if ch.reason == "negative_price"],
                "loads": bool(self.conf.get(CONF_NEGATIVE_LOADS, True))})
        else:
            self.notices.clear("negative_now")
        info = self.negative_price_info()
        start = dt_util.parse_datetime(info["next_start"]) if info.get("next_start") else None
        if start is not None and start.timestamp() > now:
            self.notices.post("negative_soon", "negative_soon", now, "info", {
                "start": info["next_start"], "end": info.get("next_end"), "import": info.get("lowest_import_price"),
                "export": info.get("lowest_export_price"), "limit": self.solar_limit_info() is not None,
                "cars": [ch.name for ch in self.chargers.values() if ch.conf.get(CONF_EV_NEGATIVE_CHARGE, True)]
                if self.conf.get(CONF_NEGATIVE_LOADS, True) else []},
                until=start.timestamp(), key=info["next_start"])
        else:
            self.notices.clear("negative_soon")

    def _plug_reminders(self, now: float) -> None:
        """Once a day at the time set: the car is not plugged in while the next departure needs a charge. And the
        next trip from the calendar, while it is the departure planned for."""
        local = dt_util.now()
        today = local.date().isoformat()
        nl = is_dutch(self.hass.config.language)
        for sid, ch in self.chargers.items():
            deadline = self.charger_deadline(ch, now, local)
            trip = ch.trip if ch.trip_applies else None
            if trip is not None:
                self.notices.post(f"trip_{sid}", "trip", now, "info", {
                    "charger": ch.name, "title": trip.get("title"), "at": trip["at"], "km": trip.get("km"),
                    "location": trip.get("location"), "found": trip.get("found"),
                    "soc": round(ch.goal_soc), "need_soc": round(ch.trip_soc()) if ch.trip_soc() else None,
                    "car_known": ch.car_known},
                    until=trip["at"], key=(trip["at"], trip.get("title")))
            else:
                self.notices.clear_prefix(f"trip_{sid}")
            nid = f"plug_{sid}"
            if not ch.conf.get(CONF_EV_PLUG_REMINDER) or ch.connected or deadline is None or deadline <= now:
                self.notices.clear(nid)
                continue
            at = _parse_time(ch.conf.get(CONF_EV_PLUG_REMINDER_TIME), "21:00:00")
            if ch.remind_day == today or local.time() < at or nid in self.notices.items:
                continue
            ch.remind_day = today
            if deadline - now > 36 * 3600:
                continue
            need = ch.energy_needed_kwh() if ch.soc.soc is not None else ch.energy_target_kwh
            if need < 1.0:
                continue
            when = dt_util.as_local(dt_util.utc_from_timestamp(deadline))
            self.notices.post(nid, "plug", now, "warning", {
                "charger": ch.name, "at": deadline, "kwh": round(need, 1), "soc": ch.soc.soc, "goal": round(ch.goal_soc),
                "trip": trip.get("title") if trip else None}, until=deadline)
            self._schedule_save()
            title = f"{ch.name}: " + ("stekker erin?" if nl else "plug in?")
            ahead = (when.date() - local.date()).days  # at most two: see the 36 hours above
            day = "" if ahead <= 0 else ("morgen " if nl else "tomorrow ") if ahead == 1 else ("overmorgen " if nl else "the day after tomorrow ")
            kwh = f"{need:.1f}".replace(".", ",") if nl else f"{need:.1f}"
            msg = (f"De auto is niet aangesloten. Vertrek {day}{when:%H:%M}: nog {kwh} kWh nodig." if nl
                   else f"The car is not plugged in. Departure {day}{when:%H:%M}: {kwh} kWh still needed.")
            for person in ch.conf.get(CONF_EV_PLUG_REMINDER_PEOPLE) or []:
                self.notifier.push(person, title, msg, sid, buttons=True)

    def _legionella_notices(self, now: float) -> None:
        """A hot run against legionella that did not get there, or one that is long overdue (the boiler not steered)."""
        for sid, load in self.loads.items():
            g, nid = load.legionella, f"legionella_{sid}"
            late = g is not None and g.since is not None and now - g.deadline(now) > 86400
            if g is None or g.active or g.failed_t is None and not late:
                self.notices.clear(nid)
                continue
            self.notices.post(nid, "legionella", now, "warning", {
                "name": load.name, "failed": g.failed_t is not None, "temp": g.temp, "last": g.last_t},
                key="failed" if g.failed_t is not None else "late")

    def _tag_notices(self, now: float) -> None:
        """Plugged in and the charger waits for a tag (card): told at once, not found out the next morning."""
        nl = is_dutch(self.hass.config.language)
        for sid, ch in self.chargers.items():
            nid = f"tag_{sid}"
            own = self.hass.states.get(self.card_entity(ch) or "")
            if ch.tag_missing and ch.connected and own is not None and own.state == "unavailable":
                continue  # off the network for a moment: told already, and not again when it is back
            ent, _tag = self.charger_tag(ch)
            st = self.hass.states.get(ent) if ent else None
            empty = st is not None and st.state.strip().lower() in ("null", "none", "")
            on = ch.current_a >= ch.controller.limits.min_current_a
            # a go-e has no tag only when it asks for one; elsewhere it may be gone between two charging runs, so
            # there only when it was switched on and nothing happens. So it is with a charger that is known to charge
            # on without showing the card that was held to it
            charges = (ch.adapter.power_w() or 0.0) > CHARGING_W
            if empty and charges and ch.tag_held and not ch.tag_hides and now - st.last_changed.timestamp() >= TAG_MISSING_S:
                ch.tag_hides = True
                self._schedule_save()
            says = ch.connected and self.asks_for_card(ch)  # its own word counts for more than all this
            waits = ((empty or says) and ch.connected and not ch.paused and ch.mode != EV_MODE_OFF
                     and (says or on or str(ent).endswith("_trx") and not (ch.tag_held and ch.tag_hides))
                     and not charges and ch.reason not in CAR_HAS_ENOUGH)
            if not waits:
                ch.tag_wait_t, ch.tag_missing = None, False
                self.notices.clear(nid)
                continue
            ch.tag_wait_t = ch.tag_wait_t or now
            if now - ch.tag_wait_t < (
                    TAG_MISSING_S if not ch.tag_held else CARD_LOST_S if says else TAG_AGAIN_S):
                continue
            ch.tag_missing = True
            if not self.notices.post(nid, "tag", now, "warning", {"charger": ch.name, "car": ch.car.name if ch.car else None}):
                continue
            self._schedule_save()
            people = self.notifier.people_of(sid, ch.car.tags if ch.car else []) or (
                ch.conf.get(CONF_EV_PLUG_REMINDER_PEOPLE) or [] if ch.conf.get(CONF_EV_PLUG_REMINDER) else [])
            title = f"{ch.name}: " + ("laadpas nodig" if nl else "charging card needed")
            msg = ("De auto is aangesloten, maar de laadpaal wacht op een laadpas. Houd de pas ervoor, anders laadt hij niet." if nl
                   else "The car is plugged in, but the charger waits for a card. Hold the card to it, or it will not charge.")
            if ch.tag_held and says:
                msg = ("De laadpaal is de laadpas kwijt die ervoor is gehouden, en wacht er opnieuw op. Houd de pas er nog een "
                       "keer voor, anders laadt hij niet." if nl else "The charger lost the card that was held to it, and waits "
                       "for it again. Hold the card to it once more, or it will not charge.")
            elif ch.tag_held:
                msg = ("De laadpaal toont de laadpas niet meer die ervoor is gehouden. Mogelijk wacht hij opnieuw op de pas: "
                       "kijk even op de laadpaal." if nl else "The charger no longer shows the card that was held to it. It may "
                       "be waiting for the card again: have a look at the charger.")
            for person in people:
                self.notifier.push(person, title, msg, nid)

    def _surplus_expected(self, now: float, min_w: float, max_w: float, seen_w: float) -> float:
        """What a car could still take of the solar surplus today (kWh): the quarters with enough of it to charge."""
        fc = self._solar_now
        if fc is None or not fc.available:
            return seen_w / 1000  # no forecast: as if it holds for one hour more
        end = dt_util.start_of_local_day(dt_util.now() + timedelta(days=1)).timestamp()
        total, t = 0.0, now
        while t < end:
            e = min(end, t + 900)
            w = fc.mean_power(t, e) - self.consumption.base_power_at((t + e) / 2)
            if t < now + 1800:
                w = max(w, seen_w)  # the first half hour: what is measured now counts, not only the forecast
            if w >= min_w:
                total += min(w, max_w) * (e - t) / 3_600_000
            t = e
        return total

    def _surplus_notices(self, now: float) -> None:
        """The home battery is full, much solar power goes to the grid and the car is not plugged in: say so, once a
        day, when plugging in is still worth it and to the people who are at home."""
        nl = is_dutch(self.hass.config.language)
        today = dt_util.now().date().isoformat()
        r = self.battery.adapter.reading() if self.battery is not None else None
        full = r is None or (r.soc is not None and r.soc >= r.max_soc - 1)
        for sid, ch in self.chargers.items():
            nid = f"surplus_{sid}"
            if not ch.conf.get(CONF_EV_SURPLUS_NOTIFY) or not self.conf.get(CONF_SOLAR_POWER) or ch.connected:
                ch.surplus_w.clear()
                self.notices.clear(nid)
                continue
            # only what the panels give: a battery that sells is no solar surplus
            out = min(max(0.0, -(self.grid_w or 0.0)), max(0.0, self.solar_w() or 0.0)) if full else 0.0
            ch.surplus_w.append(out)
            seen = sum(ch.surplus_w) / len(ch.surplus_w)
            if nid in self.notices.items:
                if len(ch.surplus_w) == ch.surplus_w.maxlen and seen < 200:
                    self.notices.clear(nid)  # the sun is gone
                continue
            if ch.surplus_day == today or not full or len(ch.surplus_w) < ch.surplus_w.maxlen:
                continue
            lim = ch.controller.limits
            used = ch.power_ratio.value if ch.power_ratio.ready and ch.power_ratio.value else 1.0  # a one-phase car
            per_a = self._voltage() * ch.phases * min(1.0, used)
            min_w = 0.9 * lim.min_current_a * per_a
            if seen < max(_f(ch.conf, CONF_EV_SURPLUS_NOTIFY_W), min_w):
                continue
            kwh = self._surplus_expected(now, min_w, lim.max_current_a * per_a, seen)
            if ch.soc.soc is not None and ch.soc.capacity_kwh > 0:
                kwh = min(kwh, ch.soc.capacity_kwh * max(0.0, ch.hard_limit - ch.soc.soc) / 100)  # what still fits in the car
            if kwh < _f(ch.conf, CONF_EV_SURPLUS_NOTIFY_KWH):
                continue
            people = ch.conf.get(CONF_EV_PLUG_REMINDER_PEOPLE) or []
            home = [p for p in people if (st := self.hass.states.get(p)) is not None
                    and st.state in ("home", "unknown", "unavailable")]
            if people and not home:
                continue  # nobody there to plug it in; later today perhaps
            ch.surplus_day = today
            midnight = dt_util.start_of_local_day(dt_util.now() + timedelta(days=1)).timestamp()
            self.notices.post(nid, "surplus", now, "info", {
                "charger": ch.name, "w": round(seen), "kwh": round(kwh, 1), "battery": r is not None}, until=midnight, key=today)
            self._schedule_save()
            kw, e = f"{seen / 1000:.1f}", f"{kwh:.1f}"
            if nl:
                kw, e = kw.replace(".", ","), e.replace(".", ",")
                title = f"{ch.name}: zon over, stekker erin?"
                msg = (("De thuisbatterij is vol en er" if r is not None else "Er") + f" gaat {kw} kW zonne-energie naar het net. "
                       f"De auto is niet aangesloten; er kan vandaag nog zo'n {e} kWh in.")
            else:
                title = f"{ch.name}: solar to spare, plug in?"
                msg = (("The home battery is full and " if r is not None else "") + f"{kw} kW of solar power goes to the grid. "
                       f"The car is not plugged in; it could still take about {e} kWh today.")
            for person in home:
                self.notifier.push(person, title, msg, sid, buttons=True)

    def _efficiency_notice(self, now: float) -> None:
        """The plan counts with another round trip than the energy meters measured: then charging can look like it
        earns while it costs, or the other way round. Not while the efficiency follows what everyday use measures."""
        bat, nid = self.battery, "efficiency"
        meas = self.battery_proven_roundtrip()
        if bat is None or meas is None or (bat.eff_learning and bat.eff_mode != EFF_MODE_MANUAL):
            self.notices.clear(nid)
            return
        plan = expected_roundtrip(*self.battery_eff_curves(), [q["bat"] for q in self.history if q.get("bat") is not None])
        if plan is None:
            return  # hardly used these days: nothing to compare the power with
        off = plan - meas
        if abs(off) < (0.03 if nid in self.notices.items else 0.05):
            self.notices.clear(nid)
            return
        self.notices.post(nid, "efficiency", now, "warning" if off > 0 else "info",
                          {"plan": round(plan, 3), "measured": round(meas, 3), "mode": bat.eff_mode},
                          key=[bat.eff_mode, bat.eff_table if bat.eff_mode == EFF_MODE_MANUAL else None])

    def _month_notice(self, now: float) -> None:
        """In the first week of a month: what the month before saved."""
        local = dt_util.now()
        if local.day > 7:
            return
        y, m = month_back(local.date())
        nid = f"month_{y}-{m:02d}"
        if nid in self.notices.items:
            return
        tot = self.ledger.month(y, m)
        if not tot.get("days"):
            return
        end = local.replace(day=8, hour=0, minute=0, second=0, microsecond=0).timestamp()
        self.notices.post(nid, "month", now, "info", {
            "period": f"{y}-{m:02d}", "tsav": tot.get("tsav", 0.0), "sav": tot.get("sav", 0.0),
            "ssav": tot.get("ssav", 0.0), "evsav": tot.get("evsav", 0.0), "evkwh": tot.get("evkwh", 0.0),
            "net": tot.get("cost", 0.0) - tot.get("rev", 0.0)}, until=end)
        self._schedule_save()
