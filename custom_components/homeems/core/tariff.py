"""Electricity tariffs: dynamic (price blocks) and fixed (single / day-night rate).

A tariff answers two questions for any moment: what does importing one kWh
cost, and what does exporting one kWh earn. Net metering ("salderen") is a
rule on top: while it applies, exported energy is valued at the import price
(an approximation that holds as long as yearly export stays below import).
Export costs (a fee per kWh delivered, as some suppliers charge) come off the
export price always, also while net metering applies.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time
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
    kind = "dynamic"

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
        out = []
        for b0, b1, _ in sorted(self.import_blocks):
            s, e = max(start, b0), min(end, b1)
            if e <= s:
                continue
            p = self.prices(s)
            if p is None:
                continue
            # net metering may end inside a block: split there
            nm_end = self.net_metering.end_ts
            if self.net_metering.enabled and nm_end is not None and s < nm_end < e:
                p2 = self.prices(nm_end)
                out.append((s, nm_end, p[0], p[1]))
                if p2:
                    out.append((nm_end, e, p2[0], p2[1]))
                continue
            out.append((s, e, p[0], p[1]))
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

    def blocks(self, start: float, end: float) -> list[tuple[float, float, float, float]]:
        out: list[tuple[float, float, float, float]] = []
        t = start
        step = 900.0
        while t < end:
            nxt = min(end, (t // step) * step + step)
            imp, exp = self.prices(t)
            if out and out[-1][2] == imp and out[-1][3] == exp and out[-1][1] == t:
                out[-1] = (out[-1][0], nxt, imp, exp)
            else:
                out.append((t, nxt, imp, exp))
            t = nxt
        return out
