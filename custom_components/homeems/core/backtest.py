"""Looking back: what would another contract, another battery or another setting have given on the days measured?

The energy of every hour is what was measured: the use of the house (cars and devices at the moment they really ran) and
the sun. Only the battery and the prices are worked out again, with the same planner that runs the real battery. Both the
situation as it was and the alternative are worked out this way, so the difference does not come from the method.

What it cannot know, it says: the planner knows these days in advance, so both sides come out a little better than a real
day (``measured`` next to ``base`` shows how much), the hours that are not measured are left out, and a yearly amount
from a few weeks says little about the other seasons.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, time
import math
from zoneinfo import ZoneInfo

from .battery_plan import BatterySpec, DispatchSlot, optimise
from .timeline import Slot

HOUR = 3600.0
MIN_DAYS = 3
MIN_HOURS = 20  # measured hours before a day counts
AHEAD_H = 12  # the battery's plan of a day looks this much further
STEPS = 24  # steps of the battery's charge: coarser than the real plan (a year must not take minutes), same outcome

CURRENT, FIXED, DAY_NIGHT, DYNAMIC = "current", "fixed", "day_night", "dynamic"
CONTRACTS = [CURRENT, FIXED, DAY_NIGHT, DYNAMIC]


@dataclass(slots=True)
class HourRow:
    start: float
    use: float  # kWh
    sun: float
    imp: float | None = None  # the import price then
    exp: float | None = None  # the export price then, as it was paid (with net metering)
    exp_plain: float | None = None  # and without net metering
    kept: float = 0.0  # the part of ``use`` the battery may not supply (a car, a device protected from it)


@dataclass(slots=True)
class Contract:
    kind: str = CURRENT
    price: float = 0.0
    low: float = 0.0
    low_start: time = time(23, 0)
    low_end: time = time(7, 0)
    weekend_low: bool = True
    export: float | None = None  # its own export price (None: as it was)
    net_metering: bool | None = None  # None: as it was
    add: float = 0.0  # dynamic: tax and markup on top of the hourly price given
    fixed_year: float = 0.0  # difference in fixed costs per year

    def prices(self, row: HourRow, local: datetime, hourly: float | None) -> tuple[float, float] | None:
        """(import, export) in this hour, or None: not known."""
        if self.kind == CURRENT:
            imp = row.imp
        elif self.kind == FIXED:
            imp = self.price
        elif self.kind == DAY_NIGHT:
            t = local.time()
            night = (self.low_start <= t < self.low_end if self.low_start < self.low_end
                     else t >= self.low_start or t < self.low_end)
            imp = self.low if night or (self.weekend_low and local.weekday() >= 5) else self.price
        else:
            imp = None if hourly is None else hourly + self.add
        if imp is None:
            return None
        if self.net_metering:
            return imp, imp
        exp = self.export
        if exp is None:
            exp = row.exp_plain if self.net_metering is False or self.kind != CURRENT else row.exp
        if exp is None:
            exp = row.exp
        return None if exp is None else (imp, exp)


def _flows(row: HourRow) -> float:
    return row.use - row.sun


def _by_day(rows: Sequence[HourRow], tz: ZoneInfo) -> list[tuple[str, list[HourRow]]]:
    out: dict[str, list[HourRow]] = {}
    for r in sorted(rows, key=lambda r: r.start):
        out.setdefault(datetime.fromtimestamp(r.start, tz).date().isoformat(), []).append(r)
    return [(d, v) for d, v in out.items() if len(v) >= MIN_HOURS]


def _stretches(slots: Sequence[Slot]) -> list[list[Slot]]:
    """The slots cut where an hour is missing (not measured, no price, the double hour of the clock change): the battery
    is planned over each part, with what is left in it."""
    out: list[list[Slot]] = []
    for s in slots:
        if out and abs(s.start - out[-1][-1].end) <= 1:
            out[-1].append(s)
        else:
            out.append([s])
    return out


def simulate(days: Sequence[tuple[str, list[HourRow]]], price: Callable[[HourRow], tuple[float, float] | None],
             battery: BatterySpec | None, max_import_w: float, max_export_w: float,
             stop: Callable[[], bool] = lambda: False) -> dict[str, dict]:
    """Per day: cost, energy in and out, and through the battery."""
    out: dict[str, dict] = {}
    soc = battery.soc if battery is not None else 0.0
    if battery is not None:
        usable = battery.capacity_kwh * (battery.max_soc - battery.min_soc) / 100
        battery = replace(battery, energy_step_kwh=max(0.05, usable / STEPS))
    for k, (day, rows) in enumerate(days):
        if stop():
            break
        now = [(r, p) for r in rows if (p := price(r)) is not None]
        if len(now) < MIN_HOURS:
            continue
        tot = {"cost": 0.0, "imp": 0.0, "exp": 0.0, "bin": 0.0, "bout": 0.0, "hours": len(now)}
        bat: dict[float, DispatchSlot] = {}
        if battery is not None:
            more = [(r, p) for r in (days[k + 1][1][:AHEAD_H] if k + 1 < len(days) else []) if (p := price(r)) is not None]
            slots = [Slot(r.start, r.start + HOUR, p[0], p[1], load_w=(r.use - r.kept) * 1000,
                          fixed_load_w=r.kept * 1000, solar_w=r.sun * 1000)
                     for r, p in now + more]
            left, end = soc, now[-1][0].start
            for part in _stretches(slots):
                if part[0].start > end:
                    break  # after a gap the next day says nothing about this one
                plan = optimise(part, replace(battery, soc=left), max_import_w, max_export_w)
                if plan.valid:
                    bat |= {d.start: d for d in plan.dispatch}
                    left = plan.dispatch[-1].soc
        for r, (imp, exp) in now:
            d = bat.get(r.start)
            w = d.battery_w / 1000 if d is not None else 0.0
            if d is not None:
                soc = d.soc
            grid = _flows(r) + w
            tot["cost"] += grid * (imp if grid > 0 else exp)
            tot["imp"] += max(0.0, grid)
            tot["exp"] += max(0.0, -grid)
            tot["bin"] += max(0.0, w)
            tot["bout"] += max(0.0, -w)
        tot["soc"] = soc
        out[day] = tot
    return out


def compare(rows: Sequence[HourRow], timezone: str, base_battery: BatterySpec | None, battery: BatterySpec | None,
            contract: Contract, hourly: dict[int, float] | None = None, max_import_w: float = math.inf,
            max_export_w: float = math.inf, measured: dict[str, float] | None = None,
            stop: Callable[[], bool] = lambda: False) -> dict:
    """The days as they were against the same days with ``battery`` and ``contract``. ``hourly``: hour start -> price, for
    a dynamic contract. ``measured``: day -> what it really cost."""
    tz = ZoneInfo(timezone)
    days = _by_day(rows, tz)
    at = lambda r: datetime.fromtimestamp(r.start, tz)  # noqa: E731
    now = Contract()
    base = simulate(days, lambda r: now.prices(r, at(r), None), base_battery, max_import_w, max_export_w, stop)
    alt = simulate(days, lambda r: contract.prices(r, at(r), (hourly or {}).get(int(r.start))), battery,
                   max_import_w, max_export_w, stop)
    both = [d for d in base if d in alt]
    if len(both) < MIN_DAYS:
        return {"error": "too_few_days", "days": len(both), "need": MIN_DAYS, "known": len(days)}
    n = len(both)

    def total(side: dict[str, dict]) -> dict:
        t = {k: sum(side[d][k] for d in both) for k in ("cost", "imp", "exp", "bin", "bout")}
        return {k: round(v, 3) for k, v in t.items()}

    fixed = contract.fixed_year / 365
    diffs = [base[d]["cost"] - alt[d]["cost"] - fixed for d in both]
    mean = sum(diffs) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in diffs) / (n - 1)) if n > 1 else 0.0
    err = 1.96 * sd / math.sqrt(n)
    meas = [measured[d] for d in both if measured and d in measured]
    return {
        "days": n, "first": both[0], "last": both[-1], "known": len(days),
        "base": total(base), "alt": {**total(alt), "fixed": round(fixed * n, 3)},
        "measured": round(sum(meas), 3) if len(meas) == n else None,
        "saves": round(mean * n, 2), "year": round(mean * 365), "year_low": round((mean - err) * 365),
        "year_high": round((mean + err) * 365), "seasons": n >= 330,
        "rows": [{"day": d, "base": round(base[d]["cost"], 3), "alt": round(alt[d]["cost"] + fixed, 3)} for d in both],
    }
