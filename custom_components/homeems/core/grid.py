"""Grid connection limits (main fuse per phase)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class GridConnection:
    phases: int = 1
    fuse_a: float = 25.0
    voltage: float = 230.0
    safety_margin_a: float = 1.0
    export_limit_w: float | None = None
    import_limit_w: float | None = None  # chosen below what the fuse allows (a tariff on the highest peak)

    @property
    def limit_a(self) -> float:
        """Allowed current per phase including the safety margin."""
        return max(0.0, self.fuse_a - self.safety_margin_a)

    @property
    def max_import_w(self) -> float:
        """Allowed power over all phases (assuming a balanced load), or the chosen limit when lower."""
        return min(self.fuse_w, self.import_limit_w) if self.import_limit_w else self.fuse_w

    @property
    def fuse_w(self) -> float:
        return self.phases * self.voltage * self.limit_a

    def import_room_w(self, grid_w: float | None) -> float:
        """What may still be taken before the chosen import limit (no limit: endless; the fuse is per phase)."""
        if not self.import_limit_w:
            return float("inf")
        return self.import_limit_w - (grid_w or 0.0)

    @property
    def max_export_w(self) -> float:
        limit = self.fuse_w
        if self.export_limit_w is not None:
            limit = min(limit, self.export_limit_w)
        return limit

    def phase_currents_from_power(self, power_w: float, voltage: float | None = None) -> list[float]:
        """Estimate per-phase currents when only total power is known.

        Without per-phase measurements the worst case is assumed for a
        single-phase home; for multi-phase homes the load is assumed balanced.
        """
        v = voltage or self.voltage
        per_phase = power_w / (v * self.phases)  # signed: exporting gives room to take, it is not load
        return [per_phase] * self.phases

    def headroom_a(self, phase_currents: list[float]) -> list[float]:
        """Remaining current per phase before the safety limit (for taking power: an exporting phase, negative,
        has its export on top of the limit)."""
        return [self.limit_a - i for i in phase_currents]


class PhaseSign:
    """Whether the phase meters show the direction (negative is exporting). Many only give a size, so a phase that
    exports 15 A looks like one loaded with 15 A. A negative value alone proves nothing (some meters have it turned
    around): the phases together must give the power of the grid meter, a number of times. Until then their size
    counts, which is the safe side."""

    SURE = 30
    MOST = 600

    def __init__(self) -> None:
        self.score = 0

    @property
    def signed(self) -> bool:
        return self.score >= self.SURE

    def observe(self, currents: list[float], grid_w: float, voltage: float) -> None:
        """One step with every phase measured (A as the meters give them) and the grid power (W, + import)."""
        if min(currents) > -0.5:
            return
        total = sum(currents) * voltage
        size = sum(abs(c) for c in currents) * voltage
        others = min(abs(-total - grid_w), abs(size - grid_w))
        if abs(total - grid_w) < 0.15 * size and others > 0.3 * size:
            self.score = min(self.MOST, self.score + 1)
        elif abs(total - grid_w) > 0.3 * size:
            self.score = max(0, self.score - 10)
