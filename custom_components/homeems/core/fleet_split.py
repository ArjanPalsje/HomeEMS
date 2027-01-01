"""Dividing one power over several batteries.

Each gets a part in proportion to what it still can do: charging by the room up to its highest state of charge,
discharging by the energy above its lowest, so they are full and empty at about the same time. None gets more than its
own limits; what one cannot take goes to the others. A part too small to run efficiently is not given: then fewer
batteries do the work, and one that runs keeps running a little longer than one that stands still would start.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

START_W = 150.0  # a battery that stands still only joins from this power
KEEP_W = 100.0  # and one that runs drops out below this


@dataclass(slots=True)
class Unit:
    """One battery as the division sees it. Not usable (no state of charge, switched off): it gets nothing."""

    soc: float
    min_soc: float
    max_soc: float
    capacity_kwh: float
    max_charge_w: float
    max_discharge_w: float
    phase: int | None = None  # index of its phase; None: all phases
    running: bool = False
    usable: bool = True

    def limit(self, charge: bool) -> float:
        if not self.usable:
            return 0.0
        if charge:
            return max(0.0, self.max_charge_w) if self.soc < self.max_soc else 0.0
        return max(0.0, self.max_discharge_w) if self.soc > self.min_soc else 0.0

    def weight(self, charge: bool) -> float:
        room = self.max_soc - self.soc if charge else self.soc - self.min_soc
        return max(0.05, room) * max(0.1, self.capacity_kwh)


def _fill(total: float, weights: list[float], limits: list[float]) -> list[float]:
    """``total`` over the weights, nobody above its limit; what one leaves goes to the others."""
    out = [0.0] * len(weights)
    open_ = [i for i, lim in enumerate(limits) if lim > 0]
    left = min(total, sum(limits))
    while open_ and left > 1e-6:
        w = sum(weights[i] for i in open_)
        full = [i for i in open_ if out[i] + left * weights[i] / w >= limits[i] - 1e-9]
        if not full:
            for i in open_:
                out[i] += left * weights[i] / w
            break
        for i in full:
            left -= limits[i] - out[i]
            out[i] = limits[i]
        open_ = [i for i in open_ if i not in full]
    return out


def _phase_limits(units: Sequence[Unit], limits: list[float], weights: list[float], room_w: Sequence[float]) -> list[float]:
    """Charging within the room of each phase: the batteries on a phase share it; one on all phases takes a third of
    its power from each."""
    room = [max(0.0, r) for r in room_w]
    out = list(limits)
    n = len(room)
    three = [i for i, u in enumerate(units) if u.phase is None and limits[i] > 0]
    for i in three:
        out[i] = min(out[i], n * min(room))
        room = [r - out[i] / n for r in room]
    for p in range(n):
        here = [i for i, u in enumerate(units) if u.phase is not None and min(u.phase, n - 1) == p and limits[i] > 0]
        if here and sum(limits[i] for i in here) > room[p]:
            for i, w in zip(here, _fill(room[p], [weights[i] for i in here], [limits[i] for i in here])):
                out[i] = w
    return out


def charge_room_w(units: Sequence[Unit], room_w: Sequence[float]) -> float:
    """What the batteries may charge together within the room of each phase (W per phase)."""
    limits = [u.limit(True) for u in units]
    return sum(_phase_limits(units, limits, [u.weight(True) for u in units], room_w))


def split(total: float, units: Sequence[Unit], room_w: Sequence[float] | None = None, guard_phase: int | None = None,
          guard_w: float = 0.0) -> list[float]:
    """The power of each battery (W, + charging) for ``total``. ``room_w``: what each phase still takes for charging.
    ``guard_w`` is the part of ``total`` meant to relieve ``guard_phase``: it comes from the batteries that feed it only."""
    guard_w = guard_w if guard_phase is not None else 0.0
    base = total + guard_w
    out = [0.0] * len(units)
    if abs(base) >= 1:
        charge = base > 0
        weights = [u.weight(charge) for u in units]
        limits = [u.limit(charge) for u in units]
        if charge and room_w:
            limits = _phase_limits(units, limits, weights, room_w)
        while True:
            parts = _fill(abs(base), weights, limits)
            small = [i for i, w in enumerate(parts) if 0 < w < (KEEP_W if units[i].running else START_W)]
            # the smallest drops out first, one that stands still before one that runs, as long as the rest can do it
            small.sort(key=lambda i: (units[i].running, parts[i]))
            drop = next((i for i in small if sum(1 for lim in limits if lim > 0) > 1
                         and sum(limits) - limits[i] >= min(abs(base), sum(limits)) - 1), None)
            if drop is None:
                break
            limits[drop] = 0.0
        out = parts if charge else [-w for w in parts]
    for here in _relieving(units, guard_phase) if guard_w > 0 else ():
        room = [out[i] + units[i].limit(False) for i in here]  # from what it does now to its full discharge
        for i, w in zip(here, _fill(guard_w, [max(1.0, r) for r in room], [max(0.0, r) for r in room])):
            out[i] -= w
            guard_w -= w
    return out


def _relieving(units: Sequence[Unit], phase: int | None) -> tuple[list[int], list[int]]:
    """The batteries that relieve a phase: the ones on it first, then, for the rest, the ones on all phases (only a
    third of what those give helps; the guard measures the phase again every step)."""
    return ([i for i, u in enumerate(units) if u.phase is not None and u.phase == phase],
            [i for i, u in enumerate(units) if u.phase is None])


def guard_room_w(units: Sequence[Unit], phase: int) -> float:
    """How much the batteries that relieve ``phase`` can discharge together."""
    return sum(units[i].limit(False) for here in _relieving(units, phase) for i in here)
