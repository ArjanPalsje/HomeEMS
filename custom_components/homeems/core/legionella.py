"""The weekly hot run of a boiler against legionella: when it is due, when it is cheapest, and when it is done.

A run is done once the water has been at the set temperature for the set time, however that came about: a boiler that
gets that hot on the sun needs no run of its own that week. In the last ``WINDOW_S`` before it is due the cheapest
moment is looked for (the sun counts at what it would earn on the grid); past that it runs at once.

Pure Python; the temperatures are in the unit of the thermostat.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

DAY_S = 86400.0
WINDOW_S = 2 * DAY_S  # this long before it is due a cheap moment is taken
HEAT_S = 2 * 3600.0  # how long the heating up takes until that was measured
HEAT_MIN_S, HEAT_MAX_S = 900.0, 8 * 3600.0
GIVE_UP_S = 6 * 3600.0  # a run that does not get there within this (or 2.5 times what it usually takes) failed
RETRY_S = DAY_S
COOL_BACK = 5.0  # cooled down this far below the temperature: the time at temperature counts again from zero


@dataclass(slots=True)
class LegionellaSpec:
    """What the planning needs: how long a run takes, its power and when it has to be done."""

    run_s: float
    power_w: float
    deadline: float
    running: bool = False


@dataclass
class LegionellaGuard:
    temp: float  # the water must get this hot ...
    hold_s: float  # ... for this long
    interval_s: float  # and at least this often
    since: float | None = None  # when the guarding began (nothing is known of before)
    last_t: float | None = None  # last done
    held_s: float = 0.0  # time at temperature so far
    active: bool = False
    started: float | None = None
    reached: float | None = None
    failed_t: float | None = None  # the last run did not get there
    heat_s: float = HEAT_S
    planned: float | None = None  # the start in the plan, to show
    seen: float | None = None  # the last step
    away_from: float | None = None  # loaded after a restart: the last step before it
    cut: bool = False  # this run was interrupted: how long it took says nothing about the heating up

    def deadline(self, now: float) -> float:
        if self.last_t is not None:
            return self.last_t + self.interval_s
        # nothing known: within the first days
        return (self.since if self.since is not None else now) + min(WINDOW_S, self.interval_s)

    def overdue(self, now: float) -> bool:
        return now > self.deadline(now)

    def may_run(self, now: float) -> bool:
        """The window in which a run is planned is open (a day later after one that failed)."""
        if self.failed_t is not None and now - self.failed_t < RETRY_S:
            return False
        return now >= self.deadline(now) - min(WINDOW_S, self.interval_s / 2)

    def run_s(self) -> float:
        return self.heat_s + self.hold_s

    def spec(self, now: float, power_w: float) -> LegionellaSpec | None:
        if self.active:
            left = max(900.0, self.run_s() - (now - (self.started or now)))
            return LegionellaSpec(left, power_w, self.deadline(now), True)
        return LegionellaSpec(self.run_s(), power_w, self.deadline(now)) if self.may_run(now) else None

    def start(self, now: float) -> None:
        self.active, self.started, self.reached, self.failed_t, self.cut = True, now, None, None, False

    def stop(self) -> None:
        self.active, self.started, self.reached, self.cut = False, None, None, False

    def step(self, now: float, dt: float, temp: float | None) -> str | None:
        """Measure; "done" when the water has been hot long enough, "failed" when a run does not get there."""
        if self.since is None:
            self.since = now
        self._after_restart(now)
        if temp is not None:
            if temp >= self.temp - 1e-6:
                self.held_s += max(0.0, dt)
                self.reached = self.reached or now
                if self.held_s >= self.hold_s:
                    if self.active and self.started is not None and not self.cut:
                        took = min(HEAT_MAX_S, max(HEAT_MIN_S, self.reached - self.started))
                        self.heat_s = 0.5 * self.heat_s + 0.5 * took
                    # kept hot: done until now, and the counting goes on without starting again each time
                    self.last_t, self.held_s, self.failed_t = now, self.hold_s, None
                    was = self.active
                    self.stop()
                    return "done" if was else None
            elif temp < self.temp - COOL_BACK or self.held_s >= self.hold_s:
                self.held_s, self.reached = 0.0, None  # cooled down, or the last time was done: counted anew
        if self.active and self.started is not None and now - self.started > max(GIVE_UP_S, 2.5 * self.run_s()):
            self.stop()
            self.held_s, self.failed_t = 0.0, now
            return "failed"
        return None

    def _after_restart(self, now: float) -> None:
        """Nothing was heated while Home Assistant was away: that time does not count for the run going on."""
        if self.away_from is not None and self.started is not None and (gap := now - self.away_from) > 0:
            self.started += gap
            self.cut = self.cut or gap > HEAT_MIN_S
        self.away_from, self.seen = None, now

    def to_dict(self) -> dict[str, Any]:
        return {"since": self.since, "last_t": self.last_t, "held_s": round(self.held_s), "active": self.active,
                "started": self.started, "reached": self.reached, "failed_t": self.failed_t, "heat_s": round(self.heat_s),
                "seen": self.seen}

    def load(self, data: dict[str, Any] | None) -> None:
        for key in ("since", "last_t", "started", "reached", "failed_t", "seen"):
            value = (data or {}).get(key)
            setattr(self, key, float(value) if isinstance(value, int | float) else None)
        self.active = bool((data or {}).get("active")) and self.started is not None
        self.away_from = self.seen
        if data:
            self.held_s = float(data.get("held_s") or 0.0)
            self.heat_s = min(HEAT_MAX_S, max(HEAT_MIN_S, float(data.get("heat_s") or HEAT_S)))


def cheapest_run(starts: Sequence[tuple[float, float]], costs: Sequence[float], fits: Sequence[bool], run_s: float,
                 deadline: float) -> set[int]:
    """The slots (``starts``: start and end of each) of the cheapest run of ``run_s`` that ends by ``deadline``:
    with room on the connection when there is such a run. Too late for that: from the first slot on."""
    best: tuple[bool, float, set[int]] | None = None
    for i in range(len(starts)):
        need, cost, k, ok = run_s, 0.0, i, True
        while need > 1 and k < len(starts):
            t = min(need, starts[k][1] - starts[k][0])
            cost += t * costs[k]
            ok = ok and fits[k]
            need -= t
            k += 1
        if need > 1 or i > 0 and starts[i][0] + run_s > deadline + 1:
            break
        if best is None or (not ok, cost) < (best[0], best[1] - 1e-6):
            best = (not ok, cost, set(range(i, k)))
    if best is not None:
        return best[2]
    out, need = set(), run_s
    for k, (a, b) in enumerate(starts):
        if need <= 1:
            break
        out.add(k)
        need -= b - a
    return out
