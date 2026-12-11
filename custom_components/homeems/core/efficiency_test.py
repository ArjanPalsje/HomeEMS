"""Battery efficiency tests: charging and discharging a fixed share of the state of charge at a few powers.

Two kinds, at the test powers (100, 350, 800, 2500 and 3500 W, as far as the
battery goes):

* the round-trip test (``roundtrip``): at each power the battery charges
  ``pct`` percent and then discharges the same ``pct`` (or the other way round
  when it is too full to start charging): the round trip per power;
* the charge and discharge curve test (``curve``): every charging power with
  every discharging power, twice over: first each charging power four times
  with the discharging powers in between, then each discharging power four
  times with the charging powers in between. It gives the round trip of every
  combination, and how charging and discharging each change with the power.
  Which share of the loss is charging and which discharging stays unknown (it
  hangs on the true capacity): they are taken as equal at the middle power.
  The two halves measure the same, in another order: how far they agree shows
  how good the measurement is. It takes a day or more.

Each part counts from one change of the state of charge to the change ``pct``
further, so the whole percents most batteries report do not bias it. The round
trip at that power is the energy that came out per percent against the energy
that went in per percent: the capacity drops out, only the round trip is known.

The energy comes from one source only: a smart plug in front of the battery when
there is one, else the battery itself (its power added up, else its energy
counters); never the two mixed, so a meter that reads a little off against the other
cannot skew it. Afterwards the totals in and out over the whole test show the
energy lost.

Charging takes energy from the grid and discharging above what the house uses
gives it back: the test is started by the user only.

A test can be paused and resumed later (also over a restart): the part that was
going on starts again on resuming, what was measured before stays.

Pure logic: the runtime asks :meth:`EfficiencyTest.setpoint` every control tick
and passes the measurements to :meth:`EfficiencyTest.observe`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields

TEST_POWERS = (100.0, 350.0, 800.0, 2500.0, 3500.0)  # W; above the battery's maximum: its maximum
TEST_PCT = 10.0  # % state of charge charged and discharged per part (2-20 may be chosen)
KIND_ROUNDTRIP, KIND_CURVE = "roundtrip", "curve"
TEST_MIN_W = 100.0
TEST_WAIT_S = 180.0  # most time a battery gets to respond to a new power (some wake up slowly from standby)
TEST_NO_RESPONSE_S = 600.0  # still not following after this (beyond the wait): below its minimum, given up
TEST_SLOW = 3.0  # a part that takes this many times longer than expected (plus half an hour) is given up
TEST_RUN_DELTA = 3.0  # % state of charge per learner run while the test runs (learning goes on meanwhile)
FOLLOW_OK = 0.9  # the battery follows when it reaches this share of the power asked
TRACE_EVERY_S = 10.0  # a point of the test's trace (state of charge, setpoint, measured power) this often
TRACE_MAX = 3000


class TestRefused(Exception):
    """The test cannot start; ``reason`` says why (``no_power``, ``no_room``)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def test_powers(max_charge_w: float, max_discharge_w: float) -> list[float]:
    """The powers tested: the standard ones, capped at what the battery can do both ways."""
    top = min(max_charge_w, max_discharge_w)
    out: list[float] = []
    for p in TEST_POWERS:
        w = float(round(min(p, top)))
        if w >= TEST_MIN_W and all(abs(w - x) > 50 for x in out):
            out.append(w)
    return out


def _part_s(capacity_kwh: float, pct: float, w: float) -> float:
    """Expected time of one part: half a percent to the first change of the state of charge, then ``pct``."""
    return capacity_kwh * (pct + 0.5) / 100 / w * 3_600_000 + 60


@dataclass
class EfficiencyTest:
    plan_steps: list[tuple[int, float]]  # (direction +1 charge / -1 discharge, power W), in order
    kind: str = KIND_ROUNDTRIP
    pct: float = TEST_PCT
    capacity_kwh: float = 10.0
    has_plug: bool = False
    source: str = "power"  # where the energy comes from: plug, counter or power
    index: int = 0
    step_start: float = 0.0
    state: str = "running"  # running, paused, done, stopped
    paused_s: float = 0.0  # time spent paused
    paused_at: float = 0.0
    started: float = 0.0
    expected_s: float = 0.0
    results: list[dict] = field(default_factory=list)  # per finished part
    no_response: list = field(default_factory=list)  # [direction, W] the battery did not follow: skipped from then on
    trace: list[list] = field(default_factory=list)  # [t, soc, setpoint W, battery W, plug W]
    phase: str = "wait"  # wait (for the battery to follow), start (for the state of charge to change), measure
    _last: float | None = None
    _resp_t: float | None = None
    _from_w: float = 0.0
    _now_w: float = 0.0
    _soc_prev: float | None = None
    _soc0: float | None = None
    _e0: float | None = None
    _t0: float = 0.0
    _energy: tuple = (None, None)  # the source's energy in and out (kWh, cumulative)
    _soc: float | None = None

    # ------------------------------------------------------------------ setup
    @classmethod
    def plan(cls, now: float, soc: float, min_soc: float, max_soc: float, max_charge_w: float,
             max_discharge_w: float, capacity_kwh: float | None = None, has_plug: bool = False,
             pct: float = TEST_PCT, source: str = "power", kind: str = KIND_ROUNDTRIP) -> EfficiencyTest:
        """Charges and discharges of ``pct`` each, in turn, starting in the direction there is room for."""
        powers = test_powers(max_charge_w, max_discharge_w)
        if not powers:
            raise TestRefused("no_power")
        need = pct + 2  # the first change of the state of charge, the part itself and a margin
        if max_soc - soc >= need:
            first = 1  # charge first, then back down: each pair ends about where it began
        elif soc - min_soc >= need:
            first = -1
        else:
            raise TestRefused("no_room")
        if kind == KIND_CURVE:
            # first each charging power with every discharging power, then each discharging power with every
            # charging power: (charge W, discharge W) pairs
            combos = [(c, d) for c in powers for d in powers] + [(c, d) for d in powers for c in powers]
        else:
            combos = [(w, w) for w in powers]
        steps = [s for c, d in combos for s in (((1, c), (-1, d)) if first > 0 else ((-1, d), (1, c)))]
        cap = capacity_kwh if capacity_kwh and capacity_kwh > 0 else 10.0
        expected = sum(_part_s(cap, pct, w) for _d, w in steps)
        return cls(plan_steps=steps, kind=kind, pct=pct, capacity_kwh=cap, has_plug=has_plug, source=source, step_start=now,
                   started=now, expected_s=expected)

    # ------------------------------------------------------------------ running
    @property
    def running(self) -> bool:
        return self.state == "running"

    @property
    def step(self) -> tuple[int, float] | None:
        return self.plan_steps[self.index] if self.running and self.index < len(self.plan_steps) else None

    @property
    def active(self) -> bool:
        """Running or paused: not finished."""
        return self.state in ("running", "paused")

    def stop(self) -> None:
        if self.active:
            self.state = "stopped"

    def pause(self, now: float) -> None:
        """Hold the test: the part going on is dropped and starts again on resuming."""
        if self.running:
            self.state, self.paused_at = "paused", now
            self._restart_part(now)

    def resume(self, now: float) -> None:
        if self.state == "paused":
            self.paused_s += max(0.0, now - self.paused_at)
            self.state = "running"
            self._restart_part(now)
            self._from_w = 0.0

    def _restart_part(self, now: float) -> None:
        self.step_start, self.phase = now, "wait"
        self._resp_t = None
        self._soc_prev = self._soc0 = self._e0 = None

    def to_dict(self) -> dict:
        """To keep an unfinished test over a restart."""
        d = asdict(self)
        d["trace"] = self.trace[-500:]
        return d

    @classmethod
    def from_dict(cls, d: dict, now: float) -> EfficiencyTest:
        """A kept test, paused (the battery went on meanwhile: the part going on starts again)."""
        names = {f.name for f in fields(cls)}
        t = cls(**{k: v for k, v in d.items() if k in names})
        t.plan_steps = [(int(a), float(b)) for a, b in t.plan_steps]
        t.no_response = [[int(a), float(b)] for a, b in t.no_response]
        t._energy = tuple(t._energy) if t._energy else (None, None)
        if t.state == "running":
            t.state, t.paused_at = "paused", now
        if t.state == "paused":
            t._restart_part(now)
        return t

    def observe(self, now: float, setpoint_w: float | None, battery_w: float | None, plug_w: float | None,
                soc: float | None = None, e_in: float | None = None, e_out: float | None = None) -> None:
        """This tick's measurements: the powers (to see whether the battery follows), the state of charge and the
        source's energy in and out (kWh, cumulative)."""
        self._last = now
        self._soc = soc
        self._energy = (e_in, e_out)
        step = self.step
        if step is None:
            return
        seen = battery_w if battery_w is not None else (step[0] * abs(plug_w) if plug_w is not None else None)
        if seen is not None:
            self._now_w = seen
            # what was asked: the setpoint sent (the grid connection may hold it back), when it is in this part's
            # direction; before the first one is sent, the part's own power
            target = setpoint_w if setpoint_w is not None and setpoint_w * step[0] > 0 else step[0] * step[1]
            if self._resp_t is None and seen * step[0] > 0 and abs(seen - target) <= 0.5 * abs(target - self._from_w):
                self._resp_t = now

    def _expected(self, i: int) -> float:
        return _part_s(self.capacity_kwh, self.pct, self.plan_steps[i][1])

    def setpoint(self, now: float, soc: float | None, min_soc: float, max_soc: float) -> float | None:
        """The battery setpoint (W, + charging) for now, or None once the test is over."""
        while self.running:
            if self.index >= len(self.plan_steps):
                self.state = "done"
                return None
            d, w = self.plan_steps[self.index]
            at_limit = soc is not None and (soc >= max_soc - 0.5 if d > 0 else soc <= min_soc + 0.5)
            if at_limit:
                self._skip("soc_limit", now)
                continue
            if now - self.step_start > TEST_SLOW * self._expected(self.index) + 1800:
                self._skip("too_slow", now)  # held back (grid connection, export limit) or not following
                continue
            if [d, w] in self.no_response:
                self._skip("no_response", now)  # did not follow this power before: no use waiting again
                continue
            if self._resp_t is None and now > self.step_start + TEST_WAIT_S + TEST_NO_RESPONSE_S and (
                    abs(self._now_w) < 0.3 * w or self._now_w * d < 0):
                self.no_response.append([d, w])  # e.g. 100 W below what the battery can do
                self._skip("no_response", now)
                continue
            energy = self._energy[0] if d > 0 else self._energy[1]
            if self.phase == "wait":
                if self._resp_t is None and now < self.step_start + TEST_WAIT_S:
                    return d * w
                self.phase, self._soc_prev = "start", soc
            if self.phase == "start":
                if soc is None or energy is None:
                    if now > self.step_start + TEST_WAIT_S + 900:
                        self._skip("no_data", now)
                        continue
                    return d * w
                if self._soc_prev is not None and (soc - self._soc_prev) * d > 0:
                    self.phase, self._soc0, self._e0, self._t0 = "measure", soc, energy, now
                self._soc_prev = soc
                return d * w
            # measuring: until the state of charge is pct further
            if soc is not None and energy is not None and self._soc0 is not None and (soc - self._soc0) * d >= self.pct - 1e-6:
                self._finish(now, soc, energy)
                continue
            return d * w
        return None

    def _skip(self, state: str, now: float) -> None:
        d, w = self.plan_steps[self.index]
        self.results.append({"i": self.index, "dir": d, "w": w, "state": state, "s": self.step_start, "e": now})
        self._next(now)

    def _next(self, now: float) -> None:
        self.index += 1
        self.step_start = now
        self.phase = "wait"
        self._resp_t, self._from_w = None, self._now_w
        self._soc_prev = self._soc0 = self._e0 = None

    def _finish(self, now: float, soc: float, energy: float) -> None:
        d, w = self.plan_steps[self.index]
        kwh = energy - (self._e0 or 0.0)
        delta = abs(soc - (self._soc0 or 0.0))
        secs = max(1.0, now - self._t0)
        row = {"i": self.index, "dir": d, "w": w, "s": self.step_start, "e": now, "soc0": self._soc0, "soc1": soc, "delta": delta,
               "kwh": round(kwh, 4), "got_w": round(kwh / secs * 3_600_000), "min": round(secs / 60, 1)}
        row["state"] = "measured" if kwh > 0 else "no_data"
        if row["state"] == "measured" and row["got_w"] < FOLLOW_OK * w:
            row["state"] = "measured_low"  # held back: what it got still counts, at the power it really had
        self.results.append(row)
        self._next(now)

    def sample(self, now: float, soc: float | None, setpoint: float | None, power_w: float | None,
               plug_w: float | None) -> None:
        """Keep a point of the trace, at most every ``TRACE_EVERY_S``."""
        if self.trace and now - self.trace[-1][0] < TRACE_EVERY_S:
            return
        r = lambda v: None if v is None else round(v, 1)  # noqa: E731
        self.trace = (self.trace + [[round(now), r(soc), r(setpoint), r(power_w), r(plug_w)]])[-TRACE_MAX:]

    # ------------------------------------------------------------------ results
    def _measured(self, direction: int, half: int | None = None) -> list[dict]:
        n = len(self.plan_steps)
        return [r for r in self.results if r["dir"] == direction and r["state"] in ("measured", "measured_low")
                and r.get("delta") and (half is None or (r.get("i", 0) >= n // 2) == bool(half))]

    def per_pct(self, half: int | None = None) -> tuple[dict, dict]:
        """Energy per percent of the state of charge, by power: (charging {W: kWh}, discharging {W: kWh}), as the
        average of every part measured at that power; and the power each really had."""
        out = []
        for direction in (1, -1):
            rows = self._measured(direction, half)
            by: dict = {}
            for r in rows:
                by.setdefault(r["w"], []).append(r)
            out.append({w: (sum(r["kwh"] for r in rs) / sum(r["delta"] for r in rs),
                            sum(r["got_w"] for r in rs) / len(rs)) for w, rs in by.items()})
        return out[0], out[1]

    def pairs(self) -> list[dict]:
        """Per power: energy in and out per percent and the round trip, where both ways were measured."""
        p_in, p_out = self.per_pct()
        out = []
        for w in sorted(set(p_in) & set(p_out)):
            (e_in, w_in), (e_out, w_out) = p_in[w], p_out[w]
            if e_in > 0:
                out.append({"w": w, "got_w": round((w_in + w_out) / 2), "in_kwh_pct": round(e_in, 5),
                            "out_kwh_pct": round(e_out, 5), "roundtrip": round(e_out / e_in, 4)})
        return out

    def matrix(self) -> list[list] | None:
        """The curve test: the round trip of every combination, [[charge W, discharge W, round trip], ...]."""
        if self.kind != KIND_CURVE:
            return None
        p_in, p_out = self.per_pct()
        return [[c, d, round(p_out[d][0] / p_in[c][0], 4)] for c in sorted(p_in) for d in sorted(p_out) if p_in[c][0] > 0]

    def curves(self) -> dict | None:
        """The curve test: charging and discharging efficiency against power, each with its own shape. Only their
        product is measured: they are taken as equal at the middle power both were measured at."""
        if self.kind != KIND_CURVE:
            return None
        p_in, p_out = self.per_pct()
        both = sorted(set(p_in) & set(p_out))
        if len(p_in) < 2 or len(p_out) < 2 or not both:
            return None
        ref = both[(len(both) - 1) // 2]
        half = (p_out[ref][0] / p_in[ref][0]) ** 0.5
        # charging: the less it takes per percent, the better; discharging: the more it gives
        charge = sorted([round(v[1]), round(half * p_in[ref][0] / v[0], 4)] for v in p_in.values())
        discharge = sorted([round(v[1]), round(half * v[0] / p_out[ref][0], 4)] for v in p_out.values())
        return {"charge": charge, "discharge": discharge, "ref_w": ref}

    def agreement(self) -> float | None:
        """The curve test: how far its two halves differ (largest difference of the energy per percent at one power,
        as a share); None until both halves measured the same powers."""
        if self.kind != KIND_CURVE:
            return None
        diffs = []
        for a, b in zip(self.per_pct(0), self.per_pct(1)):
            for w in set(a) & set(b):
                if a[w][0] > 0 and b[w][0] > 0:
                    diffs.append(abs(a[w][0] - b[w][0]) / ((a[w][0] + b[w][0]) / 2))
        return round(max(diffs), 4) if diffs else None

    def totals(self) -> dict | None:
        """Over the whole test: energy in and out, what was lost, and the round trip (per percent both ways)."""
        ins, outs = self._measured(1), self._measured(-1)
        if not ins or not outs:
            return None
        e_in, e_out = sum(r["kwh"] for r in ins), sum(r["kwh"] for r in outs)
        d_in, d_out = sum(r["delta"] for r in ins), sum(r["delta"] for r in outs)
        rt = (e_out / d_out) / (e_in / d_in) if e_in > 0 and d_out > 0 else None
        return {"in_kwh": round(e_in, 3), "out_kwh": round(e_out, 3), "lost_kwh": round(e_in - e_out, 3),
                "pct_in": d_in, "pct_out": d_out, "roundtrip": round(rt, 4) if rt is not None else None}

    def result(self, now: float) -> dict | None:
        """What a test measured, to keep: the round trip per power (at the power it really had), and for the curve
        test the round trip of every combination and the curves of charging and discharging."""
        pairs = self.pairs()
        if not pairs:
            return None
        return {"at": now, "kind": self.kind, "source": self.source, "pct": self.pct, "pairs": pairs,
                "total": self.totals(), "points": sorted([p["got_w"], p["roundtrip"]] for p in pairs),
                "matrix": self.matrix(), "curves": self.curves(), "agreement": self.agreement(),
                "complete": self.state == "done"}

    def info(self, now: float, progress: dict | None = None) -> dict:
        step = self.step
        rows = [dict(r) for r in self.results]
        for i in range(self.index, len(self.plan_steps)):
            d, w = self.plan_steps[i]
            if i == self.index and self.running:
                row = {"dir": d, "w": w, "state": "current", "s": self.step_start, "phase": self.phase,
                       "phase_s": round(max(0.0, now - (self._t0 if self.phase == "measure" else self.step_start)))}
                if self.phase == "measure" and self._soc0 is not None and self._soc is not None:
                    row["done_pct"] = round(max(0.0, (self._soc - self._soc0) * d), 1)
                    e = self._energy[0] if d > 0 else self._energy[1]
                    if e is not None and self._e0 is not None:
                        row["kwh"] = round(e - self._e0, 4)
                rows.append(row)
            else:
                here = i == self.index and self.state in ("stopped", "paused")
                rows.append({"dir": d, "w": w, "state": self.state if here else "pending"})
        left = 0.0
        if self.state == "paused" and self.index < len(self.plan_steps):
            left = sum(self._expected(i) for i in range(self.index, len(self.plan_steps)))
        elif step:
            left = max(0.0, self._expected(self.index) - (now - self.step_start))
            left += sum(self._expected(i) for i in range(self.index + 1, len(self.plan_steps)))
        return {
            "rows": rows, "trace": self.trace, "run": progress if self.running else None,
            "state": self.state, "step": min(self.index + 1, len(self.plan_steps)), "steps": len(self.plan_steps),
            "direction": "charge" if step and step[0] > 0 else "discharge" if step else None,
            "power_w": step[1] if step else None, "paused_at": self.paused_at if self.state == "paused" else None, "step_s": round(now - self.step_start) if step else None,
            "skipped": sum(1 for r in self.results if r["state"] in ("no_data", "soc_limit", "too_slow", "no_response")),
            "started": self.started, "expected_s": round(self.expected_s),
            "elapsed_s": round(now - self.started - self.paused_s - (now - self.paused_at if self.state == "paused" else 0.0)),
            "left_s": round(left), "pct": self.pct, "source": self.source, "has_plug": self.has_plug,
            "kind": self.kind, "pairs": self.pairs(), "total": self.totals(), "matrix": self.matrix(),
            "agreement": self.agreement(),
        }
