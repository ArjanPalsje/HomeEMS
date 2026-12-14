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

    @property
    def limit_a(self) -> float:
        """Allowed current per phase including the safety margin."""
        return max(0.0, self.fuse_a - self.safety_margin_a)

    @property
    def max_import_w(self) -> float:
        """Allowed power over all phases (assuming a balanced load)."""
        return self.phases * self.voltage * self.limit_a

    @property
    def max_export_w(self) -> float:
        limit = self.max_import_w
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
