"""Energy and money per day, kept for years, and the totals of a month or a year.

Each control step adds what was measured: energy from and to the grid with
what it cost and earned, the solar production, the battery in and out and
what it saved, the energy per device, what net metering gave compared with
the export price without it, and the energy at prices below zero. A month or
a year is the sum of its days; days that were not measured simply miss.
"""

from __future__ import annotations

from datetime import date, timedelta

MAX_DAYS = 800  # a little over two years: this year and the whole of last year
KEYS = ("t", "imp", "exp", "cost", "rev", "sol", "use", "bin", "bout", "sav", "ssav", "net", "nimp", "nearn", "nexp", "ncost",
        "neg_s", "cut_s")
H = 3_600_000.0  # W·s per kWh


class EnergyLedger:
    """``days``: ISO date -> totals (kWh, money, seconds) and ``dev``: device id -> kWh."""

    def __init__(self) -> None:
        self.days: dict[str, dict] = {}
        self.has_solar = False

    def add(self, day: str, dt: float, grid_w: float, battery_w: float, solar_w: float | None,
            import_price: float | None, export_price: float | None, export_nonet: float | None,
            devices: dict[str, float] | None = None, curtailed: bool = False) -> None:
        """One step of ``dt`` seconds. Powers in W: grid + import, battery + charging, solar produced."""
        if dt <= 0:
            return
        d = self.days.get(day)
        if d is None:
            d = self.days[day] = {k: 0.0 for k in KEYS}
            d["dev"] = {}
            if len(self.days) > MAX_DAYS:
                for k in sorted(self.days)[:len(self.days) - MAX_DAYS]:
                    del self.days[k]
        if solar_w is not None:
            self.has_solar = True
        sol = max(0.0, solar_w or 0.0)
        imp_kwh = max(0.0, grid_w) * dt / H
        exp_kwh = max(0.0, -grid_w) * dt / H
        d["t"] += dt
        d["imp"] += imp_kwh
        d["exp"] += exp_kwh
        d["sol"] += sol * dt / H
        d["use"] += max(0.0, grid_w + sol - battery_w) * dt / H
        d["bin"] += max(0.0, battery_w) * dt / H
        d["bout"] += max(0.0, -battery_w) * dt / H
        if curtailed:
            d["cut_s"] += dt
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

    # ------------------------------------------------------------- totals
    @staticmethod
    def _sum(days: list[dict]) -> dict:
        tot = {k: 0.0 for k in KEYS}
        dev: dict[str, float] = {}
        for d in days:
            for k in KEYS:
                tot[k] += d.get(k, 0.0)
            for sid, v in (d.get("dev") or {}).items():
                dev[sid] = dev.get(sid, 0.0) + v
        tot["dev"] = dev
        tot["days"] = len(days)
        return _derived(tot)

    def period(self, start: date, end: date) -> dict:
        """Totals over the days in [start, end), with the days themselves."""
        keys = [k for k in sorted(self.days) if start.isoformat() <= k < end.isoformat()]
        days = [self.days[k] for k in keys]
        out = self._sum(days)
        out["first"] = keys[0] if keys else None
        out["last"] = keys[-1] if keys else None
        out["rows"] = [{"day": k, **_derived({**self.days[k]})} for k in keys]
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
        return {"days": {k: rnd(v) for k, v in self.days.items()}, "solar": self.has_solar}

    def restore(self, data: dict) -> None:
        self.has_solar = bool(data.get("solar"))
        for k, v in (data.get("days") or {}).items():
            if isinstance(v, dict):
                d = {key: float(v.get(key, 0.0)) for key in KEYS}
                d["dev"] = {s: float(x) for s, x in (v.get("dev") or {}).items()}
                self.days[k] = d

    def seed(self, history: list[dict], tz_day) -> None:
        """Fill the days from the quarter hours of the last two days, when nothing was kept yet (first start)."""
        if self.days:
            return
        for q in history:
            if q.get("grid") is None:
                continue
            self.add(tz_day(q["s"]), 900.0, q["grid"], q.get("bat") or 0.0, q.get("solar"),
                     q.get("ip"), q.get("ep"), None, q.get("loads") or {})


def _derived(t: dict) -> dict:
    """Net cost, self-sufficiency and the share of the solar energy used at home."""
    t["net_cost"] = t.get("cost", 0.0) - t.get("rev", 0.0)
    t["tsav"] = t.get("sav", 0.0) + t.get("ssav", 0.0)  # saved in all: battery and solar panels
    use, sol, imp, exp = t.get("use", 0.0), t.get("sol", 0.0), t.get("imp", 0.0), t.get("exp", 0.0)
    t["self_suff"] = max(0.0, min(1.0, 1 - imp / use)) if use > 0.05 else None
    t["self_use"] = max(0.0, min(1.0, 1 - exp / sol)) if sol > 0.05 else None
    t["avg_imp"] = t.get("cost", 0.0) / imp if imp > 0.05 else None
    t["avg_exp"] = t.get("rev", 0.0) / exp if exp > 0.05 else None
    t["bat_rt"] = t.get("bout", 0.0) / t.get("bin", 0.0) if t.get("bin", 0.0) > 1 else None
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
