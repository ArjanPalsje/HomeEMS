"""Energy and money per day, kept for years, and the totals of a month or a year.

Each control step adds what was measured: energy from and to the grid with
what it cost and earned, the solar production, the battery in and out and
what it saved, the energy per device, what net metering gave compared with
the export price without it, and the energy at prices below zero. A month or
a year is the sum of its days; days that were not measured simply miss.

What the battery saved (``sav``) is booked as money: charging costs now, the energy earns when it is used. ``stv`` is
what the energy left in the battery is worth more (or less) than before, at what it cost; the totals count it with
the savings, so a day that ends with a fuller battery is not a loss. Days kept before that have ``stv`` 0.

Coverage: every step also says how long it was not measured before it (``gap_s``), so a day knows how much of the
time it tracked was really measured (``el_s`` elapsed, ``gap_s`` not measured), and how much of the measured time and
energy had no price (``nop_s``, ``nop_imp``, ``nop_exp``). The money of such a day is a lower bound: it is flagged
incomplete instead of silently missing a part. Days kept before the coverage was tracked have ``el_s`` 0: their
coverage is unknown (``None``), not complete.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

MAX_DAYS = 800  # a little over two years: this year and the whole of last year
KEYS = ("t", "imp", "exp", "cost", "rev", "sol", "use", "bin", "bout", "sav", "stv", "ssav", "net", "nimp", "nearn", "nexp", "ncost",
        "neg_s", "cut_s", "el_s", "gap_s", "nop_s", "nop_imp", "nop_exp", "evkwh", "evsav", "evn",
        "gbin")  # gbin: what of the import went into the battery
H = 3_600_000.0  # W·s per kWh
HOUR_KEYS = ("imp", "exp", "sol", "bin", "bout", "use")  # kWh per hour of the day, for the history of a day
HOUR_COV_KEYS = ("t", "gap")  # seconds measured and not measured per hour (only in profiles kept since coverage)
CNT_KEYS = ("cbin", "cbout", "c_s")  # the battery's own counters: kWh in, kWh out and the seconds they cover
# the same counters per hour from the recorder's statistics (the whole day, also before HomeEMS ran or was updated):
# kWh in and out with the power for the hours they miss, the hours they know and the hours with energy they miss
REC_KEYS = ("rbin", "rbout", "r_n", "r_u")
PRICE_HOUR_KEYS = ("ip", "ep", "en")  # per hour the import and export price, and the export price without net metering (None: not known)
REC_HOUR_KEYS = ("rcin", "rcout")  # per hour: kWh, or -1 for an hour the statistics do not know
UNKNOWN_HOUR_KWH = 0.05  # an hour without statistics that had less battery energy than this does not matter
COUNTER_COVER = 0.9  # the battery's own counters must cover this share of the measured time to be the source
EPS_KWH = 0.0005  # energy without a price below this does not make the money incomplete


class EnergyLedger:
    """``days``: ISO date -> totals (kWh, money, seconds) and ``dev``: device id -> kWh."""

    def __init__(self) -> None:
        self.days: dict[str, dict] = {}
        self.has_solar = False
        # per day the energy per local hour (0-23): {"imp": [24 kWh], ..., "dev": {id: [24 kWh]}}; kept apart (saved
        # less often) and as long as the days
        self.hours: dict[str, dict] = {}
        # the battery's energy from its own counters where they are known (else from its power, as measured): False
        # when the energy is to be counted from its power (a choice of the user)
        self.use_counters = True
        self.hours_changed = False
        # every device ever counted: id -> {"name", "kind"}, so a device removed later keeps its name in the history
        self.names: dict[str, dict] = {}

    def add(self, day: str, dt: float, grid_w: float, battery_w: float, solar_w: float | None,
            import_price: float | None, export_price: float | None, export_nonet: float | None,
            devices: dict[str, float] | None = None, curtailed: bool = False, hour: int | None = None,
            gap_s: float = 0.0, stored: float = 0.0) -> None:
        """One step of ``dt`` seconds. Powers in W: grid + import, battery + charging, solar produced. ``hour``: the
        local hour of the day, for the profile of the day. ``gap_s``: the time before this step that was not measured
        (no fresh grid meter, a stalled loop, a restart); it counts as elapsed but not measured, on ``day`` and
        ``hour``. A gap over midnight or an hour boundary is split by the caller: ``add(day, 0, ..., gap_s=part)``
        books only a gap. ``stored``: how much more the energy in the battery cost than at the step before."""
        dt = max(0.0, dt or 0.0)
        gap_s = max(0.0, gap_s or 0.0)
        if dt <= 0 and gap_s <= 0:
            return
        if hour is not None:
            self._add_hour(day, min(23, max(0, hour)), dt, grid_w, battery_w, solar_w, devices, gap_s)
            if dt > 0:
                self._add_hour_price(day, min(23, max(0, hour)), dt, import_price, export_price, export_nonet)
        d = self.days.get(day)
        if d is None:
            d = self.days[day] = {k: 0.0 for k in KEYS}
            d["dev"] = {}
            if len(self.days) > MAX_DAYS:
                for k in sorted(self.days)[:len(self.days) - MAX_DAYS]:
                    del self.days[k]
        d["el_s"] += dt + gap_s
        d["gap_s"] += gap_s
        if dt <= 0:
            return
        if solar_w is not None:
            self.has_solar = True
        sol = max(0.0, solar_w or 0.0)
        imp_kwh = max(0.0, grid_w) * dt / H
        exp_kwh = max(0.0, -grid_w) * dt / H
        d["t"] += dt
        d["stv"] += stored
        d["imp"] += imp_kwh
        d["exp"] += exp_kwh
        d["sol"] += sol * dt / H
        d["use"] += max(0.0, grid_w + sol - battery_w) * dt / H
        d["bin"] += max(0.0, battery_w) * dt / H
        d["gbin"] += max(0.0, min(battery_w, grid_w)) * dt / H
        d["bout"] += max(0.0, -battery_w) * dt / H
        if curtailed:
            d["cut_s"] += dt
        # energy whose price is not known: no import price at all, or energy exported without an export price
        if import_price is None:
            d["nop_imp"] += imp_kwh
            d["nop_exp"] += exp_kwh
        elif export_price is None:
            d["nop_exp"] += exp_kwh
        if import_price is None or (export_price is None and exp_kwh > 0):
            d["nop_s"] += dt
        if import_price is not None:
            ep = export_price if export_price is not None else 0.0
            d["cost"] += imp_kwh * import_price
            d["rev"] += exp_kwh * ep
            # the battery: what the grid would have cost without it, minus what it cost
            without = grid_w - battery_w

            def cost(g: float) -> float:
                return g * (import_price if g > 0 else ep)

            d["sav"] += (cost(without) - cost(grid_w)) * dt / H
            # the solar panels: what the grid would have cost without them (and the battery), minus without the battery
            if solar_w is not None:
                d["ssav"] += (cost(without + sol) - cost(without)) * dt / H
            if export_nonet is not None:
                d["net"] += exp_kwh * (ep - export_nonet)  # what net metering gave above the export price without it
            if import_price < 0 or ep < 0:
                d["neg_s"] += dt
            if import_price < 0:
                d["nimp"] += imp_kwh
                d["nearn"] += -imp_kwh * import_price
            if ep < 0:
                d["nexp"] += exp_kwh
                d["ncost"] += -exp_kwh * ep
        for sid, w in (devices or {}).items():
            if w and w > 0:
                d["dev"][sid] = d["dev"].get(sid, 0.0) + w * dt / H

    def add_ev_session(self, day: str, kwh: float, saved: float) -> None:
        """A charging session that ended on ``day``: its kWh and what smart charging saved against charging at once."""
        d = self.days.get(day)
        if d is None:
            d = self.days[day] = {k: 0.0 for k in KEYS}
            d["dev"] = {}
        d["evkwh"] += max(0.0, kwh)
        d["evsav"] += saved
        d["evn"] += 1

    def _add_hour(self, day: str, hour: int, dt: float, grid_w: float, battery_w: float, solar_w: float | None,
                  devices: dict[str, float] | None, gap_s: float = 0.0, coverage: bool = True) -> None:
        h = self.hours.get(day)
        if h is None:
            h = self.hours[day] = {k: [0.0] * 24 for k in HOUR_KEYS}
            h["dev"] = {}
            if coverage:  # a profile seeded from the quarter hours afterwards does not know its gaps
                for k in HOUR_COV_KEYS:
                    h[k] = [0.0] * 24
            if len(self.hours) > MAX_DAYS:
                for k in sorted(self.hours)[:len(self.hours) - MAX_DAYS]:
                    del self.hours[k]
        if coverage and "t" in h:
            h["t"][hour] += dt
            h["gap"][hour] += gap_s
        self.hours_changed = True
        if dt <= 0:
            return
        sol = max(0.0, solar_w or 0.0)
        for k, w in (("imp", max(0.0, grid_w)), ("exp", max(0.0, -grid_w)), ("sol", sol), ("bin", max(0.0, battery_w)),
                     ("bout", max(0.0, -battery_w)), ("use", max(0.0, grid_w + sol - battery_w))):
            h[k][hour] += w * dt / H
        for sid, w in (devices or {}).items():
            if w and w > 0:
                h["dev"].setdefault(sid, [0.0] * 24)[hour] += w * dt / H

    def _add_hour_price(self, day: str, hour: int, dt: float, *prices: float | None) -> None:
        """The mean price of the hour, over the time it was known."""
        h = self.hours[day]
        for k, v in zip(PRICE_HOUR_KEYS, prices):
            if v is None:
                continue
            row, n = h.setdefault(k, [None] * 24), h.setdefault("_" + k, [0.0] * 24)
            n[hour] += dt
            row[hour] = v if row[hour] is None else row[hour] + (v - row[hour]) * dt / n[hour]

    def add_battery_counters(self, day: str, hour: int | None, dt: float, kin: float, kout: float) -> None:
        """What the battery's own energy counters say went in and out in a step of ``dt`` seconds (kWh): the
        battery's energy of the day comes from these (its own measurement) once they cover the day, not from its
        power summed up (a slow or offset power reading, a sample missed: off by several percent a day)."""
        d = self.days.get(day)
        if d is None or dt <= 0:
            return
        d["cbin"] = d.get("cbin", 0.0) + max(0.0, kin)
        d["cbout"] = d.get("cbout", 0.0) + max(0.0, kout)
        d["c_s"] = d.get("c_s", 0.0) + dt
        h = self.hours.get(day)
        if h is not None and hour is not None:
            for k, v in (("cbin", kin), ("cbout", kout)):
                h.setdefault(k, [0.0] * 24)[min(23, max(0, hour))] += max(0.0, v)

    def set_counter_hours(self, day: str, kin: dict[int, float], kout: dict[int, float]) -> None:
        """The battery's own counters per local hour of ``day`` (kWh, from the recorder's hourly statistics). An hour
        they do not know keeps the battery energy from its power."""
        d, h = self.days.get(day), self.hours.get(day)
        if d is None or h is None or not (kin or kout):
            return
        h["rcin"] = [max(0.0, kin[i]) if i in kin else -1.0 for i in range(24)]
        h["rcout"] = [max(0.0, kout[i]) if i in kout else -1.0 for i in range(24)]
        self._merge_counter_hours(d, h)
        self.hours_changed = True

    @staticmethod
    def _merge_counter_hours(d: dict, h: dict) -> tuple[list[float], list[float]] | None:
        """Per hour the counter where known, else the power; the day's totals of that in ``d`` (REC_KEYS)."""
        if "rcin" not in h:
            return None
        known = [h["rcin"][i] >= 0 and h["rcout"][i] >= 0 for i in range(24)]
        last = max((i for i in range(24) if known[i]), default=-1)
        # after the last hour in the statistics (the running hour): the counters as HomeEMS reads them live
        live = d.get("c_s", 0.0) > 0 and "cbin" in h
        def pick(i: int, rec: str, cnt: str, pw: str) -> float:
            if known[i]:
                return h[rec][i]
            return h[cnt][i] if live and i > last else h[pw][i]
        bi = [pick(i, "rcin", "cbin", "bin") for i in range(24)]
        bo = [pick(i, "rcout", "cbout", "bout") for i in range(24)]
        d["rbin"], d["rbout"] = sum(bi), sum(bo)
        d["r_n"] = float(sum(known))
        d["r_u"] = float(sum(1 for i in range(24) if not known[i] and not (live and i > last)
                             and h["bin"][i] + h["bout"][i] >= UNKNOWN_HOUR_KWH))  # hours from the power after all
        return bi, bo

    def day(self, day: str) -> dict | None:
        """One day: its totals and, when kept, its energy per hour."""
        d = self.days.get(day)
        if d is None:
            return None
        h = self.hours.get(day)
        merged = self._merge_counter_hours(d, h) if h else None  # today: the power of the running hour is newer
        counted = _counters_cover(d) and self.use_counters
        out = _derived(_battery_energy({k: v for k, v in d.items() if k != "dev"}, self.use_counters))
        out["dev"] = dict(d.get("dev") or {})
        out["hours"] = {k: list(v) for k, v in h.items() if k != "dev" and k[0] != "_"} | {"dev": {s: list(v) for s, v in h["dev"].items()}} if h else None
        if out["hours"] is not None and merged is not None and out["bat_src"] == "counter" and _recorder_covers(d) \
                and self.use_counters:
            out["hours"]["bin"], out["hours"]["bout"] = list(merged[0]), list(merged[1])
        elif out["hours"] is not None and counted and "cbin" in out["hours"]:
            out["hours"]["bin"], out["hours"]["bout"] = out["hours"]["cbin"], out["hours"]["cbout"]
        return out

    def coverage(self, day: str) -> dict | None:
        """How complete one day is: see :func:`coverage`."""
        d = self.days.get(day)
        return coverage(d) if d is not None else None

    def seed_hours(self, history: list[dict], tz_day, tz_hour) -> None:
        """The hours of the days still in the quarter hours that have no profile yet (after an update)."""
        missing = {tz_day(q["s"]) for q in history if q.get("grid") is not None} - set(self.hours)
        for q in history:
            if q.get("grid") is not None and tz_day(q["s"]) in missing:
                self._add_hour(tz_day(q["s"]), tz_hour(q["s"]), 900.0, q["grid"], q.get("bat") or 0.0, q.get("solar"),
                               q.get("loads") or {}, coverage=False)

    def hours_dict(self) -> dict:
        def rnd(v: list[float]) -> list[float]:
            return [round(x, 4) for x in v]
        return {day: {**{k: rnd(h[k]) for k in HOUR_KEYS + HOUR_COV_KEYS + ("cbin", "cbout") + REC_HOUR_KEYS if k in h},
                      **{k: [None if v is None else round(v, 5) for v in h[k]] for k in PRICE_HOUR_KEYS if k in h},
                      "dev": {s: rnd(v) for s, v in h["dev"].items()}}
                for day, h in self.hours.items()}

    def restore_hours(self, data: dict) -> None:
        for day, h in (data or {}).items():
            if isinstance(h, dict):
                row: dict[str, Any] = {k: [float(x) for x in (h.get(k) or [0.0] * 24)][:24] for k in HOUR_KEYS}
                row["dev"] = {s: [float(x) for x in v][:24] for s, v in (h.get("dev") or {}).items()}
                for k in HOUR_COV_KEYS + ("cbin", "cbout") + REC_HOUR_KEYS:  # kept before the coverage: unknown, so left out
                    if isinstance(h.get(k), list) and len(h[k]) == 24:
                        row[k] = [float(x) for x in h[k]]
                for k in PRICE_HOUR_KEYS:
                    if isinstance(h.get(k), list) and len(h[k]) == 24:
                        row[k] = [None if x is None else float(x) for x in h[k]]
                        row["_" + k] = [0.0 if x is None else 3600.0 for x in row[k]]  # weighed as a whole hour
                self.hours[day] = row

    # ------------------------------------------------------------- totals
    def _sum(self, days: list[dict]) -> dict:
        tot: dict[str, Any] = {k: 0.0 for k in KEYS}
        dev: dict[str, float] = {}
        for d in days:
            d = _battery_energy(d, self.use_counters)
            for k in KEYS:
                tot[k] += d.get(k, 0.0)
            for sid, v in (d.get("dev") or {}).items():
                dev[sid] = dev.get(sid, 0.0) + v
        tot["dev"] = dev
        tot["days"] = sum(1 for d in days if d.get("t", 0.0) > 0)  # a day with only a gap is not a measured day
        return _derived(tot)

    def period(self, start: date, end: date) -> dict:
        """Totals over the days in [start, end), with the days themselves."""
        keys = [k for k in sorted(self.days) if start.isoformat() <= k < end.isoformat()]
        days = [self.days[k] for k in keys]
        out = self._sum(days)
        out["first"] = keys[0] if keys else None
        out["last"] = keys[-1] if keys else None
        out["rows"] = [{"day": k, **_derived(_battery_energy({**self.days[k]}, self.use_counters))} for k in keys]
        return out

    def month(self, year: int, month: int) -> dict:
        start = date(year, month, 1)
        end = date(year + month // 12, month % 12 + 1, 1)
        out = self.period(start, end)
        out.update(kind="month", year=year, month=month, length=(end - start).days)
        return out

    def year(self, year: int) -> dict:
        out = self.period(date(year, 1, 1), date(year + 1, 1, 1))
        rows = []
        for m in range(1, 13):
            mm = self.month(year, m)
            rows.append({"month": m, **{k: v for k, v in mm.items() if k not in ("rows", "dev")}})
        out.update(kind="year", year=year, rows=rows, length=(date(year + 1, 1, 1) - date(year, 1, 1)).days)
        return out

    def periods(self) -> list[str]:
        """The months and years with measured days, newest first: ``2026-11``, ``2026``."""
        months = sorted({k[:7] for k in self.days}, reverse=True)
        years = sorted({k[:4] for k in self.days}, reverse=True)
        return months + years

    # ------------------------------------------------------------- storage
    def to_dict(self) -> dict:
        def rnd(d: dict) -> dict:
            out = {k: round(v, 4) for k, v in d.items() if k != "dev" and v}
            if d.get("dev"):
                out["dev"] = {s: round(v, 4) for s, v in d["dev"].items()}
            return out
        return {"days": {k: rnd(v) for k, v in self.days.items()}, "solar": self.has_solar, "names": self.names}

    def restore(self, data: dict) -> None:
        self.has_solar = bool(data.get("solar"))
        self.names = {k: dict(v) for k, v in (data.get("names") or {}).items() if isinstance(v, dict) and v.get("name")}
        for k, v in (data.get("days") or {}).items():
            if isinstance(v, dict):
                d: dict[str, Any] = {key: float(v.get(key, 0.0)) for key in KEYS}
                d.update({key: float(v[key]) for key in CNT_KEYS + REC_KEYS if key in v})
                d["dev"] = {s: float(x) for s, x in (v.get("dev") or {}).items()}
                self.days[k] = d

    def seed(self, history: list[dict], tz_day, tz_hour=None) -> None:
        """Fill the days from the quarter hours of the last two days, when nothing was kept yet (first start)."""
        if self.days:
            return
        for q in history:
            if q.get("grid") is None:
                continue
            self.add(tz_day(q["s"]), 900.0, q["grid"], q.get("bat") or 0.0, q.get("solar"),
                     q.get("ip"), q.get("ep"), None, q.get("loads") or {}, hour=tz_hour(q["s"]) if tz_hour else None)


def coverage(t: dict) -> dict:
    """The measured and the priced share of a day or a period, as far as it was tracked.

    ``measured``: share of the elapsed time that was measured; ``priced``: share of the measured time with a known
    price; ``priced_energy``: share of the grid energy with a known price; ``money_complete``: whether the money
    totals hold all the energy. All ``None`` when nothing of it was tracked (days from before the coverage)."""
    el, gap, nop = t.get("el_s", 0.0), t.get("gap_s", 0.0), t.get("nop_s", 0.0)
    nop_kwh = t.get("nop_imp", 0.0) + t.get("nop_exp", 0.0)
    if el <= 0:
        return {"tracked_s": 0.0, "measured_s": None, "gap_s": None, "unpriced_s": None, "measured": None,
                "priced": None, "priced_energy": None, "unpriced_kwh": None, "money_complete": None}
    meas = max(0.0, el - gap)
    grid = t.get("imp", 0.0) + t.get("exp", 0.0)
    return {
        "tracked_s": el, "measured_s": meas, "gap_s": gap, "unpriced_s": nop,
        "measured": max(0.0, min(1.0, meas / el)),
        "priced": max(0.0, min(1.0, 1 - nop / meas)) if meas > 0 else None,
        "priced_energy": max(0.0, min(1.0, 1 - nop_kwh / grid)) if grid > EPS_KWH else None,
        "unpriced_kwh": nop_kwh,
        "money_complete": nop_kwh <= EPS_KWH,
    }


def _counters_cover(d: dict) -> bool:
    return d.get("c_s", 0.0) > 0 and d.get("c_s", 0.0) >= COUNTER_COVER * max(1.0, d.get("t", 0.0))


def _recorder_covers(d: dict) -> bool:
    # the battery's own counters are the source as soon as their hourly statistics know the day; an hour they miss
    # (a recorder gap) keeps the power for that hour only (``r_u`` counts those)
    return d.get("r_n", 0.0) > 0


def _battery_energy(d: dict, counters: bool = True) -> dict:
    """The day with its battery energy from the battery's own counters when they cover it (``bat_src``): first the
    recorder's hourly statistics of them (the whole day), else the counters as HomeEMS read them live. ``counters``
    False: from its power (as booked), whatever the counters say."""
    if not counters:
        return {**d, "bat_src": "power" if d.get("bin", 0.0) or d.get("bout", 0.0) else None}
    if _recorder_covers(d):
        return {**d, "bin": d.get("rbin", 0.0), "bout": d.get("rbout", 0.0), "bat_src": "counter"}
    if not _counters_cover(d):
        return {**d, "bat_src": "power" if d.get("bin", 0.0) or d.get("bout", 0.0) else None}
    return {**d, "bin": d.get("cbin", 0.0), "bout": d.get("cbout", 0.0), "bat_src": "counter"}


def _derived(t: dict) -> dict:
    """Net cost, self-sufficiency and the share of the solar energy used at home, and the coverage."""
    t["net_cost"] = t.get("cost", 0.0) - t.get("rev", 0.0)
    t["sav"] = t.get("sav", 0.0) + t.get("stv", 0.0)  # with what is still in the battery
    # saved in all: battery, solar panels and charging the car at the right moments
    t["tsav"] = t.get("sav", 0.0) + t.get("ssav", 0.0) + t.get("evsav", 0.0)
    use, sol, imp, exp = t.get("use", 0.0), t.get("sol", 0.0), t.get("imp", 0.0), t.get("exp", 0.0)
    # what the grid gave to the use: its import, less what of it went into the battery, plus that part of what the
    # battery gave back (what was lost, or is still in it, was not used in the house)
    gbin, b_in = min(t.get("gbin", 0.0), imp), t.get("bin", 0.0)
    from_grid = imp - gbin + (t.get("bout", 0.0) * min(1.0, gbin / b_in) if b_in > 0.05 else 0.0)
    t["self_suff"] = max(0.0, min(1.0, 1 - from_grid / use)) if use > 0.05 else None
    t["self_use"] = max(0.0, min(1.0, 1 - exp / sol)) if sol > 0.05 else None
    t["avg_imp"] = t.get("cost", 0.0) / imp if imp > 0.05 else None
    t["avg_exp"] = t.get("rev", 0.0) / exp if exp > 0.05 else None
    t["bat_rt"] = t.get("bout", 0.0) / t.get("bin", 0.0) if t.get("bin", 0.0) > 1 else None
    t["coverage"] = coverage(t)
    t["money_complete"] = t["coverage"]["money_complete"]  # None: not known (kept before the coverage)
    return t


def month_back(today: date) -> tuple[int, int]:
    """The month before ``today``'s month."""
    first = today.replace(day=1) - timedelta(days=1)
    return first.year, first.month


PERIOD_RE = r"^(19|20|21)\d{2}(-(0[1-9]|1[0-2]))?$"


def valid_period(period: str) -> bool:
    """A year ``2026`` or a month ``2026-11`` (months 01-12, years 1900-2199)."""
    import re  # noqa: PLC0415

    return bool(re.match(PERIOD_RE, period or ""))
