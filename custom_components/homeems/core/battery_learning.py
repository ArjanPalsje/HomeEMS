"""What the battery teaches about itself while it is used.

* :class:`BatteryEnergyLearner` measures the energy that goes in and comes out
  per percent of charge; charging against discharging gives the round trip.
* :class:`RoundTripLearner` measures the round trip with energy meters, over
  whole cycles.
* :class:`PlugDirectionCheck` finds out whether a smart plug in front of the
  battery can be such a meter.

Pure Python, fed from the control loop.
"""

from __future__ import annotations

from dataclasses import dataclass

RT_CLOSE_PCT = 3.0  # a cycle closes back within this many percent of the state of charge it began at
RT_MIN_CYCLE = 0.5  # ... once at least this share of the capacity went in and came out
RT_MAX_CYCLE = 4.0  # a cycle that never comes back after this many capacities in starts again
RT_MAX_MISSED = 0.01  # share of the capacity that may go by unmeasured in a cycle


@dataclass
class BatteryEnergyLearner:
    """Energy in and out per percent of charge, measured between SOC changes.

    A run starts at the moment the SOC value changes and ends at a later SOC
    change in the same direction, at least ``min_delta`` percent further, so
    the integer SOC of most batteries does not bias the result.
    """

    min_delta: float = 8.0
    charge_kwh_per_pct: float | None = None
    discharge_kwh_per_pct: float | None = None
    charge_runs: int = 0
    discharge_runs: int = 0
    _soc: float | None = None
    _start_soc: float | None = None
    _dir: int = 0
    _energy: float = 0.0
    _idle_s: float = 0.0
    _t_h: float = 0.0
    # runs measured with a smart plug's energy meter (AC, at the socket), and when the learned values were last wiped
    meter_runs: int = 0
    reset_at: float = 0.0
    _meter0: float | None = None
    counter_runs: int = 0  # runs measured with the battery's own energy counters
    _cnt0: float | None = None
    _cnt_now: tuple = (None, None)
    last_run: dict | None = None  # the last finished run (not stored): to show what a test measured

    def progress(self) -> dict:
        """The run in progress: waiting for the first change of the state of charge, or how far it is."""
        if self._start_soc is None:
            return {"running": False, "soc": self._soc, "target": self.min_delta}
        return {"running": True, "dir": self._dir, "start_soc": self._start_soc, "soc": self._soc,
                "target": self.min_delta, "kwh": round(self._energy, 4), "min": round(self._t_h * 60, 1)}

    def observe(self, soc: float | None, power_w: float | None, dt: float,
                ac_w: float | None = None, ac_kwh: float | None = None,
                in_kwh: float | None = None, out_kwh: float | None = None) -> None:
        """``power_w``: the battery's own power (+ charging), which gives the direction. With a smart plug in front
        of it, ``ac_w`` (its power, either sign) and ``ac_kwh`` (its energy meter) measure the energy instead;
        without its meter, the battery's own counters of energy charged (``in_kwh``) and discharged (``out_kwh``)
        do, which beats adding up the power."""
        if soc is None or power_w is None or dt <= 0:
            return
        self._cnt_now = (in_kwh, out_kwh)
        flow_w = abs(ac_w) if ac_w is not None else abs(power_w)
        direction = 1 if power_w > 100 else -1 if power_w < -100 else 0
        if direction == 0:
            self._idle_s += dt
            if self._idle_s > 900:
                self._abort()
        else:
            self._idle_s = 0.0
        if self._dir and direction and direction != self._dir:
            self._abort()
        if self._start_soc is not None:
            self._energy += flow_w * dt / 3_600_000
            if direction:
                self._t_h += dt / 3600
        if self._soc is not None and soc != self._soc:
            if self._start_soc is None:
                if direction:
                    self._start_soc, self._dir, self._energy, self._t_h = soc, direction, 0.0, 0.0
                    self._meter0, self._cnt0 = ac_kwh, self._counter()
            elif (soc - self._start_soc) * self._dir >= self.min_delta:
                self._finish(abs(soc - self._start_soc), ac_kwh, self._counter())
                self._start_soc, self._energy, self._t_h = soc, 0.0, 0.0
                self._meter0, self._cnt0 = ac_kwh, self._counter()
            elif (soc - self._start_soc) * self._dir < 0:
                self._abort()
        self._soc = soc

    def restart(self) -> None:
        """Forget the run in progress: the next run starts at the next change of the state of charge. A
        change while nothing was measured does not count as one: it may be well past the edge of a percent."""
        self._abort()
        self._soc = None

    def forget(self, now: float) -> None:
        """Wipe what was learned (after a test gone wrong, or a new battery); history before ``now`` no longer counts."""
        self.charge_kwh_per_pct = self.discharge_kwh_per_pct = None
        self.charge_runs = self.discharge_runs = self.meter_runs = self.counter_runs = 0
        self.reset_at = now
        self._abort()

    def _counter(self) -> float | None:
        """The battery's own counter for the direction of the run in progress."""
        c = self._cnt_now
        return c[0] if self._dir > 0 else c[1] if self._dir < 0 else None

    def _abort(self) -> None:
        self._start_soc, self._dir, self._energy, self._t_h = None, 0, 0.0, 0.0
        self._meter0 = self._cnt0 = None

    def _finish(self, delta: float, ac_kwh: float | None = None, cnt: float | None = None) -> None:
        # the plug's energy meter counts what really went through the socket: trust it over the summed power,
        # unless it is far off (a meter that only counts one way, or was reset); else the battery's own counter
        source = None
        for start, end, kind in ((self._meter0, ac_kwh, "meter"), (self._cnt0, cnt, "counter")):
            if start is None or end is None:
                continue
            metered = end - start
            if self._energy > 0 and 0.6 * self._energy <= metered <= 1.4 * self._energy:
                self._energy, source = metered, kind
                break
        if source == "meter":
            self.meter_runs += 1
        elif source == "counter":
            self.counter_runs += 1
        per = self._energy / delta
        self.last_run = {"dir": self._dir, "delta": delta, "kwh": round(self._energy, 4), "h": round(self._t_h, 4),
                         "w": round(self._energy / self._t_h * 1000) if self._t_h > 0 else None,
                         "kwh_per_pct": per, "meter": source == "meter", "source": source or "power"}
        if self._dir > 0:
            self.charge_kwh_per_pct = per if self.charge_kwh_per_pct is None else 0.75 * self.charge_kwh_per_pct + 0.25 * per
            self.charge_runs += 1
        else:
            self.discharge_kwh_per_pct = per if self.discharge_kwh_per_pct is None else 0.75 * self.discharge_kwh_per_pct + 0.25 * per
            self.discharge_runs += 1

    def to_dict(self) -> dict:
        return {"charge": self.charge_kwh_per_pct, "discharge": self.discharge_kwh_per_pct,
                "charge_runs": self.charge_runs, "discharge_runs": self.discharge_runs,
                "meter_runs": self.meter_runs, "counter_runs": self.counter_runs, "reset_at": self.reset_at}

    def restore(self, d: dict) -> None:
        self.charge_kwh_per_pct = d.get("charge")
        self.discharge_kwh_per_pct = d.get("discharge")
        self.charge_runs = int(d.get("charge_runs", 0))
        self.discharge_runs = int(d.get("discharge_runs", 0))
        self.meter_runs = int(d.get("meter_runs", 0))
        self.counter_runs = int(d.get("counter_runs", 0))
        self.reset_at = float(d.get("reset_at", 0.0))


@dataclass
class PlugDirectionCheck:
    """Does the smart plug in front of the battery see the power going back out of it?

    Many plugs only measure power flowing into a device: when the battery discharges through them they show
    nothing, or the same power as positive. Then they cannot measure what comes out, and the battery is measured
    on its own. Compared with the battery's own power: charging, the plug should show about the same power;
    discharging, about the same power as negative. Judged over at least ``NEED_S`` of each, as the share of time
    the two agree; the oldest time counts less after ``CAP_S``, so a plug set up again is judged again.
    """

    MIN_W = 150.0  # below this the two are too close to the plug's own use and their noise
    NEED_S = 600.0
    CAP_S = 3600.0

    def __init__(self) -> None:
        self.secs = [0.0, 0.0, 0.0, 0.0]  # charging agrees / not, discharging agrees / not
        self.status = "unknown"  # unknown, ok, one_way

    def observe(self, battery_w: float | None, plug_w: float | None, dt: float) -> bool:
        """One tick; True when the verdict changed."""
        if battery_w is None or plug_w is None or not 0 < dt < 10 or abs(battery_w) < self.MIN_W:
            return False
        ok = 0.5 <= plug_w / battery_w <= 1.6  # same sign, about the same size (the conversion loss between)
        base = 0 if battery_w > 0 else 2
        self.secs[base + (0 if ok else 1)] += dt
        tot = self.secs[base] + self.secs[base + 1]
        if tot > self.CAP_S:
            self.secs[base] *= self.CAP_S / tot
            self.secs[base + 1] *= self.CAP_S / tot
        old = self.status
        c_tot, d_tot = self.secs[0] + self.secs[1], self.secs[2] + self.secs[3]
        if c_tot >= self.NEED_S and d_tot >= self.NEED_S:
            c_ok, d_ok = self.secs[0] / c_tot, self.secs[2] / d_tot
            if d_ok >= 0.6:
                self.status = "ok"
            elif c_ok >= 0.6 and d_ok <= 0.2:
                self.status = "one_way"  # right while charging, not while discharging: it misses the way out
        return self.status != old

    def to_dict(self) -> dict:
        return {"secs": [round(v, 1) for v in self.secs], "status": self.status}

    def restore(self, d: dict) -> None:
        secs = d.get("secs")
        if isinstance(secs, list) and len(secs) == 4:
            self.secs = [float(v) for v in secs]
        if d.get("status") in ("unknown", "ok", "one_way"):
            self.status = d["status"]


class RoundTripLearner:
    """The round trip (energy out against energy in) measured with energy meters: a smart plug in front of the
    battery, else the battery's own counters of energy charged and discharged.

    It measures over whole cycles: a cycle closes when the battery is back at about the state of charge it began
    with, after at least half its capacity went in and came out. The state of charge only says when, and corrects
    for the little that is still stored: a percent off weighs little against a whole cycle. The planner takes the
    level of the efficiency from this; its shape against power comes from the published table or a test.
    """

    source: str | None = None  # "plug" or "counter"
    roundtrip: float | None = None
    cycles: int = 0
    last: dict | None = None  # the last closed cycle
    e_in: float = 0.0  # the open cycle (kWh)
    e_out: float = 0.0
    _soc0: float | None = None
    _prev: tuple | None = None  # the last (in, out) readings
    _soc_rise: float | None = None  # the state of charge when one of them last changed
    _missed: float = 0.0  # energy that went by unmeasured in the open cycle (kWh)

    def observe(self, soc: float | None, capacity_kwh: float | None, in_kwh: float | None, out_kwh: float | None,
                source: str) -> None:
        """Cumulative energy in and out (kWh) by ``source``, and the state of charge."""
        if source != self.source:
            if self.source is not None:
                self.roundtrip, self.cycles, self.last = None, 0, None  # another meter: measure again
            self.source = source
            self._restart(soc)
            self._prev = None
        if in_kwh is None or out_kwh is None:
            self._prev = None
            return
        if soc is None or not capacity_kwh:
            return  # the meters add up meanwhile: the next step with a state of charge takes the whole difference
        if self._prev is None:
            self._prev, self._soc_rise = (in_kwh, out_kwh), soc
            if self._soc0 is None:
                self._restart(soc)
            return
        still = self._soc_rise is not None and abs(soc - self._soc_rise) <= 1.0
        (d_in, in_kwh), (d_out, out_kwh) = (self._rise(a, b, capacity_kwh, still) for a, b in zip(self._prev, (in_kwh, out_kwh)))
        if self._prev != (in_kwh, out_kwh):
            self._prev, self._soc_rise = (in_kwh, out_kwh), soc
        if d_in is None or d_out is None:
            self._restart(soc)  # a meter that was reset or jumped: what the open cycle misses is not known
            return
        if self._soc0 is None:
            self._restart(soc)
            return
        self.e_in += d_in
        self.e_out += d_out
        if self.e_in > RT_MAX_CYCLE * capacity_kwh:
            self._restart(soc)
            return
        need = RT_MIN_CYCLE * capacity_kwh
        if self.e_in >= need and self.e_out >= need and abs(soc - self._soc0) <= RT_CLOSE_PCT:
            stored = (soc - self._soc0) / 100 * capacity_kwh  # still in the battery, compared with the start
            eta_in = (self.roundtrip or 0.9) ** 0.5
            used = self.e_in - stored / eta_in
            if used > 0:
                rt = self.e_out / used
                if 0.5 <= rt <= 1.0:
                    self.roundtrip = rt if self.roundtrip is None else 0.7 * self.roundtrip + 0.3 * rt
                    self.cycles += 1
                    self.last = {"in_kwh": round(self.e_in, 3), "out_kwh": round(self.e_out, 3),
                                 "stored_kwh": round(stored, 3), "roundtrip": round(rt, 4)}
            self._restart(soc)

    @staticmethod
    def _rise(prev: float, now: float, capacity_kwh: float, still: bool) -> tuple[float | None, float]:
        """How much a meter went up (None: not known), and the reading to go on from. A meter that counts per day
        begins again at zero every night, and one that wobbles goes back a little: no reason to drop a cycle, as long
        as it did not miss anything before that (``still``: the state of charge is that of the last reading)."""
        small = RT_MAX_MISSED * capacity_kwh
        if 0 <= now - prev < capacity_kwh:
            return now - prev, now
        if now < prev and 0 <= now <= small and still:
            return now, now
        if -small <= now - prev < 0:
            return 0.0, prev
        return None, now

    def missed(self, kwh: float, capacity_kwh: float | None) -> None:
        """Energy that went by while it was not measured. A little does not matter over a whole cycle; the
        open cycle is dropped once it is more than ``RT_MAX_MISSED`` of the capacity."""
        self._missed += kwh
        if self._missed > RT_MAX_MISSED * (capacity_kwh or 0.0):
            self._restart(None)

    def _restart(self, soc: float | None) -> None:
        self.e_in = self.e_out = self._missed = 0.0
        self._soc0 = soc

    def forget(self) -> None:
        self.roundtrip, self.cycles, self.last = None, 0, None
        self._restart(None)
        self._prev = None

    def to_dict(self) -> dict:
        return {"source": self.source, "roundtrip": self.roundtrip, "cycles": self.cycles, "last": self.last}

    def restore(self, d: dict) -> None:
        self.source = d.get("source")
        rt = d.get("roundtrip")
        self.roundtrip = float(rt) if rt is not None else None
        self.cycles = int(d.get("cycles", 0))
        self.last = d.get("last")
