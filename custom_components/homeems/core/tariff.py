"""Electricity tariffs: dynamic (price blocks) and fixed (single / day-night rate).

A tariff answers two questions for any moment: what does importing one kWh
cost, and what does exporting one kWh earn. Net metering ("salderen") is a
rule on top: while it applies, exported energy is valued at the import price
(an approximation that holds as long as yearly export stays below import).
Export costs (a fee per kWh delivered, as some suppliers charge) come off the
export price always, also while net metering applies.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from .prices import Block

HOUR = 3600.0


@dataclass(slots=True)
class PriceComposition:
    """How a raw market price becomes a consumer price.

    With ``all_in`` the source already is the consumer price. Otherwise:
    ``(raw * (1 + markup_pct/100) + markup_fixed + energy_tax) * (1 + vat_pct/100)``.
    """

    all_in: bool = True
    markup_pct: float = 0.0
    markup_fixed: float = 0.0
    energy_tax: float = 0.0
    vat_pct: float = 0.0

    def apply(self, raw: float) -> float:
        if self.all_in:
            return raw
        return (raw * (1 + self.markup_pct / 100) + self.markup_fixed + self.energy_tax) * (1 + self.vat_pct / 100)


@dataclass(slots=True)
class ExportRule:
    """How export is paid when no separate export price source is used.

    ``mode``: ``fixed`` (``fixed_price``), ``market`` (raw market price plus
    ``adjust``, optionally with VAT), ``import`` (same as the import price) or
    ``import_minus`` (the import price minus ``below``, e.g. 0.02 for 2 ct).
    """

    mode: str = "fixed"
    fixed_price: float = 0.0
    adjust: float = 0.0
    include_vat: bool = False
    vat_pct: float = 0.0
    floor_zero: bool = False
    below: float = 0.0

    def apply(self, raw: float | None, import_price: float) -> float:
        if self.mode == "import":
            value = import_price
        elif self.mode == "import_minus":
            value = import_price - self.below
        elif self.mode == "market" and raw is not None:
            value = raw + self.adjust
            if self.include_vat:
                value *= 1 + self.vat_pct / 100
        else:
            value = self.fixed_price
        return max(0.0, value) if self.floor_zero else value


@dataclass(slots=True)
class NetMetering:
    """Net metering: export valued at the import price until ``end_ts``."""

    enabled: bool = False
    end_ts: float | None = None

    def active(self, ts: float) -> bool:
        return self.enabled and (self.end_ts is None or ts < self.end_ts)


class Tariff:
    """Base class."""

    kind = "base"

    def prices(self, ts: float, netting: bool = True) -> tuple[float, float] | None:
        """(import, export) price at ``ts`` or None when unknown; ``netting=False``: as if net metering had ended
        (what export would earn without it)."""
        raise NotImplementedError

    def horizon_end(self, now: float) -> float:
        """Until when prices are known, starting at ``now``."""
        raise NotImplementedError

    def known_end(self, now: float) -> float:
        """Until when prices are known for sure (after that: predicted, see ``forecast_from``)."""
        end = self.horizon_end(now)
        fc = getattr(self, "forecast_from", None)
        return min(end, fc) if fc is not None else end

    def blocks(self, start: float, end: float) -> list[tuple[float, float, float, float]]:
        """(start, end, import, export) blocks covering [start, end)."""
        raise NotImplementedError


@dataclass
class DynamicTariff(Tariff):
    """Prices from a forecast of time blocks."""

    import_blocks: list[Block] = field(default_factory=list)
    export_blocks: list[Block] | None = None
    # raw market prices (excl. taxes) for ExportRule mode "market"; defaults to import_blocks
    market_blocks: list[Block] | None = None
    composition: PriceComposition = field(default_factory=PriceComposition)
    export_rule: ExportRule = field(default_factory=ExportRule)
    net_metering: NetMetering = field(default_factory=NetMetering)
    export_cost: float = 0.0  # per kWh delivered
    # from here on the prices are predicted (core.price_forecast), not known; None: all known
    forecast_from: float | None = None
    forecast_margin: float = 0.0  # the caution added to a predicted import price when planning
    # the export price has a sensor of its own: without its value it is not known (``export_known``), and planning
    # uses the last known distance to the market (or import) price
    export_own: bool = False
    kind = "dynamic"

    def export_known(self, ts: float) -> bool:
        """Whether the export price at ``ts`` is a real one (not an estimate for a sensor that has none)."""
        return not self.export_own or self.net_metering.active(ts) or self._find(self.export_blocks, ts) is not None

    def _export_estimate(self, ts: float, ref: float | None) -> float | None:
        """The export price where its own sensor has none: as far from the market (or import) price as in the known
        block nearest in time."""
        refs = self.market_blocks or self.import_blocks
        near = [(abs(b0 - ts), v - r) for b0, _b1, v in self.export_blocks or []
                if (r := self._find(refs, b0)) is not None]
        return ref + min(near)[1] if near and ref is not None else None

    def _find(self, blocks: list[Block] | None, ts: float) -> float | None:
        if not blocks:
            return None
        for b0, b1, value in blocks:
            if b0 <= ts < b1:
                return value
        return None

    def prices(self, ts: float, netting: bool = True) -> tuple[float, float] | None:
        raw = self._find(self.import_blocks, ts)
        if raw is None:
            return None
        imp = self.composition.apply(raw)
        if netting and self.net_metering.active(ts):
            return imp, imp - self.export_cost
        exp_raw = self._find(self.export_blocks, ts)
        if exp_raw is not None:
            return imp, exp_raw - self.export_cost
        market = self._find(self.market_blocks, ts) if self.market_blocks else raw
        if self.export_own:
            estimate = self._export_estimate(ts, market)
            if estimate is not None:
                return imp, estimate - self.export_cost
        return imp, self.export_rule.apply(market, imp) - self.export_cost

    def horizon_end(self, now: float) -> float:
        t = now
        for b0, b1, _ in sorted(self.import_blocks):
            if b1 <= t:
                continue
            if b0 > t + 1:
                break
            t = b1
        return t

    def blocks(self, start: float, end: float) -> list[tuple[float, float, float, float]]:
        """Split at every boundary that changes a price: the import blocks, but also the export and market blocks
        (a 15-minute export price inside an hourly import price) and the end of net metering. A stretch without an
        import price is left out (unknown), as before."""
        cuts: set[float] = set()
        for blocks in (self.export_blocks, self.market_blocks):
            for b0, b1, _ in blocks or []:
                cuts.update((b0, b1))
        nm_end = self.net_metering.end_ts
        if self.net_metering.enabled and nm_end is not None:
            cuts.add(nm_end)
        out = []
        for b0, b1, _ in sorted(self.import_blocks):
            s, e = max(start, b0), min(end, b1)
            if e <= s:
                continue
            edges = [s, *sorted(c for c in cuts if s < c < e), e]
            for a, z in zip(edges, edges[1:]):
                p = self.prices(a)
                if p is None:
                    continue
                out.append((a, z, p[0], p[1]))
        return out

def _parse_hhmm(text: str) -> time:
    hh, mm = (text or "00:00").split(":")[:2]
    return time(int(hh), int(mm))


@dataclass
class FixedTariff(Tariff):
    """Single or dual rate (normal / low) with a fixed export price.

    The low rate applies between ``low_start`` and ``low_end`` (local time,
    may wrap past midnight) and, when ``weekend_low`` is set, all weekend.
    Without ``low_price`` it is a single rate.
    """

    normal_price: float = 0.30
    low_price: float | None = None
    low_start: str = "23:00"
    low_end: str = "07:00"
    weekend_low: bool = True
    export_price: float = 0.0
    net_metering: NetMetering = field(default_factory=NetMetering)
    timezone: str = "UTC"
    # export: ``fixed`` (export_price) or ``import_minus`` (import price minus ``export_below``)
    export_mode: str = "fixed"
    export_below: float = 0.0
    export_floor_zero: bool = False
    export_cost: float = 0.0  # per kWh delivered
    kind = "fixed"

    def _is_low(self, ts: float) -> bool:
        if self.low_price is None:
            return False
        local = datetime.fromtimestamp(ts, ZoneInfo(self.timezone))
        if self.weekend_low and local.weekday() >= 5:
            return True
        start, end, now = _parse_hhmm(self.low_start), _parse_hhmm(self.low_end), local.time()
        if start == end:
            return False
        if start < end:
            return start <= now < end
        return now >= start or now < end

    def prices(self, ts: float, netting: bool = True) -> tuple[float, float]:
        imp = self.low_price if self._is_low(ts) and self.low_price is not None else self.normal_price
        if netting and self.net_metering.active(ts):
            return imp, imp - self.export_cost
        exp = imp - self.export_below if self.export_mode == "import_minus" else self.export_price
        return imp, (max(0.0, exp) if self.export_floor_zero else exp) - self.export_cost

    def horizon_end(self, now: float) -> float:
        return now + 48 * HOUR

    def _walls(self) -> list[time]:
        """The times of the day at which the price may change."""
        if self.low_price is None:
            return [time(0, 0)]
        return [time(0, 0), _parse_hhmm(self.low_start), _parse_hhmm(self.low_end)]

    def _cuts(self, start: float, end: float) -> list[float]:
        """The moments in [start, end] at which the price may change: local midnight (weekend), the start and
        end of the low rate (both readings of a wall time around a clock change) and the end of net metering."""
        tz = ZoneInfo(self.timezone)
        cuts = {start, end}
        walls = self._walls()
        day = datetime.fromtimestamp(start, tz).date() - timedelta(days=1)
        last = datetime.fromtimestamp(end, tz).date() + timedelta(days=1)
        while day <= last:
            for wall in walls:
                for fold in (0, 1):
                    ts = datetime.combine(day, wall, tz).replace(fold=fold).timestamp()
                    if start < ts < end:
                        cuts.add(ts)
            day += timedelta(days=1)
        nm_end = self.net_metering.end_ts
        if self.net_metering.enabled and nm_end is not None and start < nm_end < end:
            cuts.add(nm_end)
        return sorted(cuts)

    def blocks(self, start: float, end: float) -> list[tuple[float, float, float, float]]:
        """Blocks split exactly where the price changes (e.g. a low rate from 23:07), the same moment ``prices``
        switches at; equal neighbours are merged."""
        out: list[tuple[float, float, float, float]] = []

        def add(s: float, e: float) -> None:
            imp, exp = self.prices(s)
            if out and out[-1][2] == imp and out[-1][3] == exp and out[-1][1] == s:
                out[-1] = (out[-1][0], e, imp, exp)
            else:
                out.append((s, e, imp, exp))

        cuts = self._cuts(start, end)
        for s, e in zip(cuts, cuts[1:]):
            # a wall time inside a skipped hour switches when the clock jumps: find that moment (to the second)
            while e - s > 1 and self.prices(e - 1e-3) != self.prices(s):
                lo, hi = s, e
                while hi - lo > 1:
                    mid = (lo + hi) / 2
                    if self.prices(mid) == self.prices(s):
                        lo = mid
                    else:
                        hi = mid
                whole = float(round(hi))
                if lo < whole <= hi and self.prices(whole) != self.prices(s):
                    hi = whole
                add(s, hi)
                s = hi
            add(s, e)
        return out


_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@dataclass(slots=True)
class PricePeriod:
    """A price for part of the day (``start`` to ``end``, may go past midnight; the same time: all day), on the
    ``days`` (empty: every day) and in the months ``first`` to ``last`` (may go past the new year)."""

    price: float
    start: time = time(0, 0)
    end: time = time(0, 0)
    days: tuple[int, ...] = ()
    first: int = 1
    last: int = 12
    export: float | None = None  # its own export price (None: that of the tariff)

    @classmethod
    def from_dict(cls, row: dict) -> PricePeriod:
        def month(key: str, default: int) -> int:
            return min(12, max(1, int(float(row.get(key) or default))))

        exp = row.get("export")
        return cls(float(row["price"]), _parse_hhmm(str(row.get("start") or "00:00")), _parse_hhmm(str(row.get("end") or "00:00")),
                   tuple(_DAYS.index(d) for d in row.get("days") or [] if d in _DAYS),
                   month("from_month", 1), month("to_month", 12), float(exp) if exp not in (None, "") else None)

    def covers(self, local: datetime) -> bool:
        now, day = local.time(), local.date()
        if self.start != self.end:
            if self.start < self.end:
                if not self.start <= now < self.end:
                    return False
            elif now < self.end:
                day -= timedelta(days=1)  # past midnight it is still the evening's period
            elif now < self.start:
                return False
        if self.days and day.weekday() not in self.days:
            return False
        if self.first <= self.last:
            return self.first <= day.month <= self.last
        return day.month >= self.first or day.month <= self.last


@dataclass
class PeriodTariff(FixedTariff):
    """Prices per part of the day, the week and the year: the first period that covers the moment, else the normal
    price."""

    periods: Sequence[PricePeriod] = ()
    kind = "periods"

    def prices(self, ts: float, netting: bool = True) -> tuple[float, float]:
        local = datetime.fromtimestamp(ts, ZoneInfo(self.timezone))
        p = next((p for p in self.periods if p.covers(local)), None)
        imp = p.price if p is not None else self.normal_price
        if netting and self.net_metering.active(ts):
            return imp, imp - self.export_cost
        if p is not None and p.export is not None:
            exp = p.export
        else:
            exp = imp - self.export_below if self.export_mode == "import_minus" else self.export_price
        return imp, (max(0.0, exp) if self.export_floor_zero else exp) - self.export_cost

    def _walls(self) -> list[time]:
        return sorted({time(0, 0), *(t for p in self.periods for t in (p.start, p.end))})
