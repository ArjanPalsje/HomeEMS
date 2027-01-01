"""The month's highest quarter hour, for a grid tariff that charges it (as the Belgian capacity tariff does).

What counts is the mean import over a clock quarter. Once a quarter of 4 kW has been used, staying under 4 kW for the
rest of the month costs nothing extra: so the limit is the highest quarter so far, never less than what is charged
anyway (``floor_w``). Within a quarter the room left is what keeps its mean at the limit.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math

QUARTER = 900.0
KEEP_MONTHS = 25
MIN_MEASURED_S = 600.0  # a quarter mostly not measured does not set a peak


@dataclass
class MonthPeak:
    floor_w: float = 2500.0
    peaks: dict[str, list[float]] = field(default_factory=dict)  # month -> [W, start of that quarter]
    allow_w: float | None = None  # raised by the plan for this month: a goal cannot be met below it
    allow_month: str = ""
    _q: float | None = None  # the running quarter
    _ws: float = 0.0
    _s: float = 0.0
    month: str = ""

    def peak_w(self, month: str) -> float | None:
        return self.peaks[month][0] if month in self.peaks else None

    def limit_w(self, month: str | None = None) -> float:
        """The quarter mean to stay under now."""
        m = month or self.month
        raised = self.allow_w if self.allow_w is not None and self.allow_month == m else 0.0
        return max(self.floor_w, self.peak_w(m) or 0.0, raised)

    def step(self, now: float, dt: float, grid_w: float, month: str) -> dict | None:
        """Count this step. A finished quarter that raised the month's peak above the floor: what it was."""
        q = math.floor(now / QUARTER) * QUARTER
        out = None
        if self._q is not None and q != self._q:
            out = self._finish()
        if self._q != q:
            self._q, self._ws, self._s = q, 0.0, 0.0
        self.month = month
        self._ws += max(0.0, grid_w) * dt
        self._s += dt
        return out

    def _finish(self) -> dict | None:
        if self._s < MIN_MEASURED_S or self._q is None:
            return None
        w = self._ws / self._s
        old = self.peak_w(self.month)
        if old is not None and w <= old:
            return None
        self.peaks[self.month] = [round(w, 1), self._q]
        for m in sorted(self.peaks)[:-KEEP_MONTHS]:
            del self.peaks[m]
        if w <= max(self.floor_w, old or 0.0) + 50:
            return None  # below what is charged anyway, or hardly more
        return {"w": round(w), "before_w": round(max(self.floor_w, old or 0.0)), "at": self._q, "month": self.month}

    def room_w(self, now: float) -> float:
        """The most the grid may give now: the limit, and less when this quarter already took more than its share."""
        limit = self.limit_w()
        if self._q is None or now >= self._q + QUARTER:
            return limit
        left = self._q + QUARTER - now
        return max(0.0, min(limit, (limit * QUARTER - self._ws) / max(60.0, left)))

    def hold_w(self, now: float, over_s: float) -> float:
        """The most that may go on for ``over_s`` when the rest of the quarter can go down to half the limit."""
        limit = self.limit_w()
        if self._q is None or now >= self._q + QUARTER:
            return limit
        left = self._q + QUARTER - now
        first = min(max(60.0, left), over_s)
        return max(0.0, (limit * QUARTER - self._ws - 0.5 * limit * max(0.0, left - over_s)) / first)

    def quarter_w(self) -> float:
        """The mean of the running quarter so far."""
        return self._ws / self._s if self._s > 0 else 0.0

    def to_dict(self) -> dict:
        return {"peaks": self.peaks, "allow_w": self.allow_w, "allow_month": self.allow_month,
                "q": self._q, "ws": round(self._ws, 1), "s": round(self._s, 1), "month": self.month}

    def restore(self, data: dict | None, now: float) -> None:
        data = data or {}
        self.peaks = {str(m): [float(v[0]), float(v[1])] for m, v in (data.get("peaks") or {}).items()
                      if isinstance(v, (list, tuple)) and len(v) == 2}
        allow = data.get("allow_w")
        self.allow_w, self.allow_month = None if allow is None else float(allow), str(data.get("allow_month") or "")
        if data.get("q") == math.floor(now / QUARTER) * QUARTER:  # a restart within the quarter: it goes on
            self._q, self._ws, self._s = data["q"], float(data.get("ws") or 0), float(data.get("s") or 0)
            self.month = str(data.get("month") or "")
