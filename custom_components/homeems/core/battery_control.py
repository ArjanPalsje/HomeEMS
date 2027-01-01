"""Real-time home-battery control.

:class:`ZeroGridController` is a PI controller that steers the battery
setpoint so the grid power reaches a target (normally 0 W: "zero on the
meter"). It keeps the safety features of the proven Node-RED version:

* bumpless (re)start from what the battery is doing now;
* rate limit (W per second) and saturation at the SOC-dependent limits;
* anti-windup by back-calculation, and no artificial bias at a one-sided
  limit (empty battery while importing, full battery while exporting);
* **settling**: after a large setpoint step the integral is frozen for
  ``settle_s`` seconds (battery response + meter delay), so a lagging meter
  does not wind the controller up and cause oscillation;
* **fast step** (with a fast grid meter): a *fresh* jump of at least
  ``fast_step_w`` (the error changed that much since the previous sample) is
  answered at once with the whole correction. That is the one path that is
  not bound by ``max_step_w_per_s`` (only by ``fast_max_w`` when set); every
  other correction is. The command is then outstanding: the output is held
  for the wait time (a few times ``fast_hold_s``) and, while the answer has
  not shown on the meter, the part of the error the command will remove is
  not corrected again. Past the wait time that expectation is let go
  gradually (``fast_fallback_s``), so a lost command is still corrected, but
  bounded by the ramp, and an answer that arrives late is recognised as the
  answer, not as a new jump. A reading between "not answered yet" and
  "answered" is the battery reacting; only a change beyond that band (a load
  rising over several readings of a 10 Hz meter, or another load) is
  answered too, and only that part.

Time: ``now`` must be a monotonic clock in seconds (``time.monotonic()``).
Integration, ramps and wait times use the real time since the previous
sample: a sample at the same moment (or slightly earlier) is a duplicate and
changes nothing, a gap is integrated for at most :data:`MAX_DT_S`, and a gap
longer than ``restart_gap_s`` (or a clock that jumps back) restarts the
controller bumplessly.

:func:`decide` turns the user mode, the plan and the economics into one
instruction for this second.
"""

from __future__ import annotations

from dataclasses import dataclass, field

MODE_AUTO = "auto"
MODE_ZERO_GRID = "zero_grid"
MODE_CHARGE = "charge"
MODE_HOLD = "hold"
MODE_OFF = "off"
BATTERY_MODES = [MODE_AUTO, MODE_ZERO_GRID, MODE_CHARGE, MODE_HOLD, MODE_OFF]

FIRST_DT_S = 1.0  # the first step after a (re)start at the same moment may move one nominal sample's worth
MAX_DT_S = 3.0  # at most this much time is integrated / ramped in one step (a longer gap is not trusted)
BACKWARD_S = 1.0  # a clock this far back restarts the controller; less is a duplicate/out-of-order sample


@dataclass(slots=True)
class PIConfig:
    kp: float = 0.7
    ki: float = 0.09
    max_step_w_per_s: float = 1200.0
    target_w: float = 0.0
    deadband_w: float = 0.0
    settle_s: float = 3.0
    settle_step_w: float = 300.0  # moving this much within a second starts settling
    restart_gap_s: float = 5.0
    fast_step_w: float = 0.0  # 0: off (no fast meter: the measurement lags, a jump would overshoot)
    fast_hold_s: float = 1.0  # the battery's reaction time; a fast step waits for its answer at most a few times this
    fast_max_w: float = 0.0  # the most one fast step may change the output (0: the whole fresh jump)
    # past the wait time an unanswered fast step is let go over this long (0: max(10 s, 4 x fast_hold_s)); until
    # then a late answer is still recognised as the answer
    fast_fallback_s: float = 0.0


@dataclass(slots=True)
class PIState:
    integral: float = 0.0
    output: float = 0.0
    t: float = 0.0
    settle_until: float = 0.0
    hold_until: float = 0.0  # the wait for a fast step's answer (output held) ends here
    hold_error: float = 0.0  # the error the outstanding fast steps answer (the meter shows it until the battery has reacted)
    prev_error: float = 0.0  # the error of the previous sample: a fast step needs a fresh change from it
    pending_until: float = 0.0  # the outstanding fast step is let go gradually until here
    sent_w: float = 0.0  # the outstanding fast step: the output sent and when
    sent_t: float = 0.0
    move_ref: float = 0.0  # the output at move_t: a move of settle_step_w within a second starts settling
    move_t: float = 0.0
    restarted: bool = True  # just (re)started: the first sample may come at the same moment


class ZeroGridController:
    def __init__(self, config: PIConfig) -> None:
        self.config = config
        self.state: PIState | None = None
        self.last_error = 0.0
        self.saturated = False
        self.fast = False  # the last step was a fast step

    def reset(self, now: float, start_w: float, error_w: float = 0.0) -> None:
        c = self.config
        # prev_error 0: an error present at the restart is new to the controller (a fast step may answer it)
        self.state = PIState(start_w + c.kp * error_w, start_w, now, now + c.settle_s, move_ref=start_w, move_t=now)

    @property
    def pending(self) -> bool:
        """A fast step is outstanding: its answer has not shown on the meter yet."""
        return self.state is not None and self.state.hold_error != 0.0

    def set_gains(self, kp: float | None = None, ki: float | None = None, settle_s: float | None = None,
                  output_w: float | None = None, error_w: float | None = None) -> None:
        """Change the gains without a jump in the output.

        The integral is re-anchored so that, at the current error, the new gains give the same output as now:
        ``output_w`` (default: the last output; pass the confirmed battery power when known) and ``error_w``
        (default: the error of the last step). Only later changes of the error act through the new ``kp``."""
        c = self.config
        if kp is not None:
            c.kp = kp
        if ki is not None:
            c.ki = ki
        if settle_s is not None:
            c.settle_s = settle_s
        s = self.state
        if s is None:
            return
        if output_w is not None:
            s.output = output_w
        e = self.last_error if error_w is None else error_w
        s.integral = s.output + c.kp * e

    def step(
        self,
        now: float,
        grid_w: float,
        feedback_w: float,
        max_charge_w: float,
        max_discharge_w: float,
        target_w: float | None = None,
        fresh: bool = True,
    ) -> float:
        """New battery setpoint (W, + = charge).

        ``now``: monotonic time (s).
        ``grid_w``: grid power (+ import) as best known now.
        ``feedback_w``: what the battery is doing / was last told (signed).
        ``fresh``: ``grid_w`` is a new reading of a fresh (fast) meter; only then may a fast step answer it.
        """
        c = self.config
        target = c.target_w if target_w is None else target_w
        error = grid_w - target
        if abs(error) <= c.deadband_w:
            error = 0.0
        self.last_error = error
        self.fast = False
        s = self.state
        if s is None or now - s.t > c.restart_gap_s or now < s.t - BACKWARD_S:
            self.reset(now, max(-max_discharge_w, min(max_charge_w, feedback_w)), error)
            s = self.state
        assert s is not None
        dt = now - s.t
        lo_w, hi_w = -max_discharge_w, max_charge_w
        restarted, s.restarted = s.restarted, False
        if dt <= 0 and not restarted:
            # the same moment again (or slightly back): a duplicate sample, nothing new to integrate or ramp
            s.prev_error = error
            s.output = min(hi_w, max(lo_w, s.output))
            return s.output
        dt = min(MAX_DT_S, max(0.0, dt))
        # started this very moment: nothing to integrate yet, but the ramp lets one sample's worth through
        ramp_dt = FIRST_DT_S if restarted and dt <= 0 else dt
        fresh_jump = fresh and abs(error - s.prev_error) >= c.fast_step_w / 2
        s.prev_error = error

        # an outstanding fast step: within the wait its whole error is expected to go; past it, that expectation
        # is let go gradually, so a lost command is still corrected (ramped), but a late answer is not a new jump
        waiting = s.hold_error != 0.0 and now < s.hold_until
        expect = s.hold_error
        if s.hold_error != 0.0 and not waiting:
            span = max(1e-6, s.pending_until - s.hold_until)
            expect = s.hold_error * min(1.0, max(0.0, (s.pending_until - now) / span))
            if expect == 0.0:
                s.hold_error = 0.0
        lo, hi = sorted((0.0, expect))
        new_error = error - min(hi, max(lo, error))

        if c.fast_step_w > 0 and fresh_jump and abs(new_error) >= c.fast_step_w:
            move = -new_error
            if c.fast_max_w > 0:
                move = max(-c.fast_max_w, min(c.fast_max_w, move))
            out = min(hi_w, max(lo_w, s.output + move))
            if abs(out - s.output) >= c.fast_step_w / 2:  # not when the battery is at its limit already
                self.fast = True
                self.saturated = False
                hold = max(2 * c.fast_hold_s, c.fast_hold_s + 3.0)
                fallback = c.fast_fallback_s or max(10.0, 4 * c.fast_hold_s)
                if s.hold_error != 0.0 and not waiting:
                    s.hold_error = expect  # what is still expected of the earlier step
                s.hold_until = max(s.hold_until, now + hold) if waiting else now + hold
                s.pending_until = s.hold_until + fallback
                s.hold_error += s.output - out
                s.integral = s.output = out
                s.sent_w, s.sent_t = out, now
                s.t = now
                s.move_ref, s.move_t = out, now
                s.settle_until = s.hold_until + c.settle_s
                return out
        if s.hold_error != 0.0:
            if abs(error) <= max(c.fast_step_w / 2, 0.2 * abs(s.hold_error)):
                # answered: normal control again, the integral frozen while the battery settles
                s.hold_until, s.hold_error, s.pending_until = 0.0, 0.0, 0.0
                s.settle_until = now + c.settle_s
            elif waiting:
                # the meter does not show the answer yet: hold, no second correction on top
                s.output = min(hi_w, max(lo_w, s.output))
                s.integral, s.t = s.output, now
                s.move_ref, s.move_t = s.output, now
                return s.output
            else:
                # past the wait: only what lies beyond the (shrinking) expectation is corrected, ramped
                error = new_error
        settling = now < s.settle_until
        integral = s.integral if settling else s.integral - c.ki * error * dt
        raw = integral - c.kp * error
        bounded = min(hi_w, max(lo_w, raw))
        step = c.max_step_w_per_s * ramp_dt
        out = min(hi_w, max(lo_w, min(s.output + step, max(s.output - step, bounded))))
        self.saturated = abs(out - raw) > 0.5
        if abs(bounded - raw) > 0.5:
            # at a power limit: back-calculate, so the integral does not wind up beyond it
            integral = bounded + c.kp * error
            if bounded == 0 and ((max_discharge_w == 0 and error > 0) or (max_charge_w == 0 and error < 0)):
                integral = 0.0
        elif self.saturated:
            # only the ramp holds it back: keep the demand (the next steps ramp on at the same rate, whatever the
            # step rate), but integrate nothing meanwhile
            integral = s.integral
        if now - s.move_t >= 1.0:
            s.move_ref, s.move_t = s.output, now
        if abs(out - s.move_ref) >= c.settle_step_w:
            s.settle_until = now + c.settle_s
            s.move_ref, s.move_t = out, now
        s.integral = integral
        s.output = out
        s.t = now
        return out


@dataclass(slots=True)
class SteadyRoom:
    """What a limit of the grid connection leaves the battery (W), steady although its meters are never equal in time.

    That room is what the grid meter shows with the battery's own power taken out. The two meters tell at different
    moments: right after a change of the battery the sum is off by that change, and a setpoint that follows it at
    once swings between nothing and everything. So it is averaged, over new readings of the grid meter only: between
    two of them the battery's newer power would be held against an old grid. More room comes gradually; less at once
    when the grid meter itself is over the limit (``over``), or when more is kept for something else (``kept_w``,
    e.g. a car that was sent a current the meters do not show yet)."""

    smooth_s: float = 12.0  # steady with meters up to 5 s apart, and with a grid meter that reports every 10 s
    settled_s: float = 30.0  # a reading this old was followed by nothing new: the meters agree by now
    value: float | None = None
    kept: float = 0.0
    t: float = 0.0
    read_t: float | None = None

    def step(self, now: float, raw_w: float, over: bool, kept_w: float = 0.0, read_t: float | None = None) -> float:
        """``now``: monotonic (s); ``raw_w``: the room as the meters give it now, ``kept_w`` not taken off yet;
        ``read_t``: when the grid's reading came in (None: each step is a new one)."""
        dt = now - self.t
        if self.value is None or not 0 <= dt <= 2 * self.settled_s:
            self.value, self.kept, self.t, self.read_t = raw_w - kept_w, kept_w, now, read_t
            return self.value
        seen = raw_w - kept_w
        if kept_w > self.kept:
            # not below what the meters say now: one that goes up and down (a car's meter does) is not taken off each time
            self.value = max(self.value - (kept_w - self.kept), min(self.value, seen))
        self.kept = kept_w
        if read_t is None or read_t != self.read_t or dt >= self.settled_s:
            mean = self.value + (seen - self.value) * dt / (dt + self.smooth_s)
            self.value = min(seen, mean) if over else mean
            self.t, self.read_t = now, read_t
        return self.value


@dataclass(slots=True)
class BatteryInputs:
    """Everything :func:`decide` needs for one control step."""

    mode: str
    soc: float
    min_soc: float
    max_soc: float
    max_charge_w: float
    max_discharge_w: float
    plan_action: str | None = None  # from the plan slot: charge_grid/charge_solar/discharge/hold/idle
    plan_battery_w: float | None = None
    plan_valid: bool = False
    grid_headroom_w: float = 0.0  # import still allowed before the connection limit (excl. battery)
    current_import_price: float | None = None
    current_export_price: float | None = None
    avg_charge_cost: float | None = None  # cost of the energy in the battery per kWh (incl. losses)
    roundtrip_efficiency: float = 0.9
    wear_cost: float = 0.0  # per kWh discharged: what using the battery costs in lifetime
    economic_gate: bool = True
    protected_load_w: float = 0.0  # load the battery may not supply (EV, protected appliances)
    sun_first_w: float = 0.0  # the part of it that gets the sun before the battery (a car, see ``SunHold``)
    trade_reserve_soc: float = 0.0  # never sell to the grid below this state of charge
    keep_reserve_soc: float = 0.0  # after a sale: the house may not use the battery below this until it is recharged
    trading: bool = True  # selling to the grid allowed now (a plan made before it was turned off may still sell)
    # a surplus load runs with the battery making up what the sun lacks: it may discharge this much, whatever the
    # plan (the sun refills it the same day)
    bridge_w: float = 0.0
    # grid charging: the part the plan takes from the grid, and the solar surplus measured now (battery − grid, W;
    # no solar sensor needed). The battery charges the planned grid part plus the surplus that is really there,
    # not a fixed power that counted on forecast sun the meter does not see
    plan_grid_charge_w: float | None = None
    surplus_w: float | None = None
    # Battery Care Mode: the band for now (None: off) and the state of charge the plan expects at the end of the
    # slot. At an edge the battery stops there, unless the plan means to go past it (it pays, or the sun refills it)
    care_min_soc: float | None = None
    care_max_soc: float | None = None
    plan_soc: float | None = None


@dataclass(slots=True)
class BatteryDecision:
    kind: str  # "pi", "fixed", "off"
    setpoint_w: float = 0.0
    max_charge_w: float = 0.0
    max_discharge_w: float = 0.0
    target_w: float = 0.0
    reason: str = ""
    details: dict = field(default_factory=dict)


def decide(i: BatteryInputs) -> BatteryDecision:
    """What the battery should do right now."""
    d = _decide(i)
    if d.kind == "pi" and i.sun_first_w > 0 and i.surplus_w is not None:
        _sun_first(i, d)
    if (i.bridge_w > 0 and d.kind == "pi" and i.mode in (MODE_AUTO, MODE_ZERO_GRID) and i.soc > i.min_soc
            and d.max_discharge_w < i.bridge_w):
        d.max_discharge_w = min(i.max_discharge_w, i.bridge_w)
        d.details["bridge"] = True
    return d


def _sun_first(i: BatteryInputs, d: BatteryDecision) -> None:
    """A car that goes before the battery charges. What it takes may come from the grid, but that is no room for the
    battery to charge: it would take the sun, and leave the car to the grid. Only what the car leaves is for it."""
    others = max(0.0, i.protected_load_w - i.sun_first_w)
    if (i.surplus_w or 0.0) + others > 0:
        # the sun covers the house and the car: the battery takes the rest, down to nothing from the grid
        d.target_w, d.max_discharge_w = others, 0.0
        return
    d.max_charge_w = 0.0
    if d.reason == "plan_hold":
        d.reason = "sun_to_car"


def _decide(i: BatteryInputs) -> BatteryDecision:
    can_charge = i.soc < i.max_soc
    can_discharge = i.soc > i.min_soc
    max_ch = i.max_charge_w if can_charge else 0.0
    max_dis = i.max_discharge_w if can_discharge else 0.0
    buffer_hold = i.keep_reserve_soc > 0 and i.soc <= i.keep_reserve_soc
    if buffer_hold:
        max_dis = 0.0  # energy was sold: the last part stays as a buffer until the next charge
    target = i.protected_load_w  # import the protected load from the grid, cover the rest
    care_floor = (i.care_min_soc is not None and i.soc <= i.care_min_soc
                  and (i.plan_soc is None or i.plan_soc >= i.care_min_soc - 1))
    care_full = (i.care_max_soc is not None and i.soc >= i.care_max_soc
                 and (i.plan_soc is None or i.plan_soc <= i.care_max_soc + 1))

    if i.mode == MODE_OFF:
        return BatteryDecision("off", 0.0, reason="mode_off")
    if i.mode == MODE_CHARGE:
        if not can_charge:
            return BatteryDecision("pi", max_charge_w=0, max_discharge_w=0, target_w=target, reason="full")
        sp = max(0.0, min(i.max_charge_w, i.grid_headroom_w))
        return BatteryDecision("fixed", sp, reason="manual_charge")
    if i.mode == MODE_HOLD:
        return BatteryDecision("pi", max_charge_w=max_ch, max_discharge_w=0.0, target_w=target, reason="hold")

    gate_blocked = False
    if i.economic_gate and i.current_import_price is not None and i.avg_charge_cost is not None:
        # discharging is only worth it when grid energy now costs more than the stored energy
        # (with the wear of discharging: the charging wear is paid already)
        gate_blocked = i.current_import_price <= i.avg_charge_cost / max(0.01, i.roundtrip_efficiency) + i.wear_cost

    if i.mode == MODE_ZERO_GRID or not i.plan_valid:
        reason = "zero_grid" if i.mode == MODE_ZERO_GRID else "no_plan"
        if buffer_hold:
            reason = "trade_buffer"
        if care_floor:
            max_dis, reason = 0.0, "care_floor"
        if care_full:
            max_ch = 0.0
        return BatteryDecision(
            "pi", max_charge_w=max_ch, max_discharge_w=0.0 if gate_blocked else max_dis,
            target_w=target, reason="economic_hold" if gate_blocked and not buffer_hold else reason,
        )

    # MODE_AUTO with a valid plan
    action = i.plan_action or "idle"
    if action == "export" and not i.trading:
        action = "discharge"  # trading turned off since the plan: cover the house, sell nothing
    if action == "charge_grid" and can_charge:
        planned = max(0.0, i.plan_battery_w or 0.0)
        if i.plan_grid_charge_w is not None and i.surplus_w is not None:
            grid_part = max(0.0, min(i.plan_grid_charge_w, planned, i.grid_headroom_w))
            sp = max(0.0, min(i.max_charge_w, grid_part + max(0.0, i.surplus_w)))
            return BatteryDecision("fixed", sp, reason="plan_grid_charge", details={"grid_part": grid_part})
        sp = max(0.0, min(i.max_charge_w, planned, i.grid_headroom_w))
        return BatteryDecision("fixed", sp, reason="plan_grid_charge")
    if action == "export" and can_discharge:
        if i.current_export_price is not None and i.current_export_price <= 0:
            # the export price turned negative: never pay to deliver, just cover the house
            return BatteryDecision("pi", max_charge_w=max_ch, max_discharge_w=max_dis, target_w=target, reason="export_price_negative")
        if i.soc <= max(i.trade_reserve_soc, i.keep_reserve_soc):
            # reached the trading reserve: keep the rest for the house
            return BatteryDecision("pi", max_charge_w=max_ch, max_discharge_w=max_dis, target_w=target, reason="trade_reserve")
        sp = -min(i.max_discharge_w, abs(i.plan_battery_w or 0.0))
        return BatteryDecision("fixed", sp, reason="plan_export")
    if action == "discharge":
        if care_floor:
            return BatteryDecision("pi", max_charge_w=max_ch, max_discharge_w=0.0, target_w=target, reason="care_floor")
        if buffer_hold:
            return BatteryDecision("pi", max_charge_w=max_ch, max_discharge_w=0.0, target_w=target, reason="trade_buffer")
        # no economic gate here: the plan already weighed this slot against refilling later (losses and wear
        # included). The gate compares with what the stored energy once cost, which says nothing when tonight's
        # charge is cheaper, and it would leave a planned discharge undone
        return BatteryDecision("pi", max_charge_w=max_ch, max_discharge_w=max_dis, target_w=target,
                               reason="plan_discharge")
    # hold / idle / charge_solar: store surplus, keep the energy for later
    if care_full:
        return BatteryDecision("pi", max_charge_w=0.0, max_discharge_w=0.0, target_w=target, reason="care_full")
    return BatteryDecision("pi", max_charge_w=max_ch, max_discharge_w=0.0, target_w=target, reason="plan_hold")


LEDGER_SLACK = 0.03  # share of the capacity the ledger may be off before it follows the measured energy
LEDGER_RESTATE = 0.10  # further off than this is not a loss of the running use


class ChargeCostLedger:
    """Average cost of the energy currently stored in the battery.

    Charging adds energy at the price paid (grid) or the export price missed
    (solar); discharging removes energy at the running average.
    """

    def __init__(self, energy_kwh: float = 0.0, cost: float = 0.0) -> None:
        self.energy_kwh = max(0.0, energy_kwh)
        self.cost = max(0.0, cost)

    @property
    def average(self) -> float | None:
        return self.cost / self.energy_kwh if self.energy_kwh > 0.05 else None

    def charge(self, kwh: float, price: float) -> None:
        if kwh <= 0:
            return
        self.energy_kwh += kwh
        self.cost += kwh * max(0.0, price)

    def discharge(self, kwh: float) -> None:
        if kwh <= 0 or self.energy_kwh <= 0:
            return
        avg = self.cost / self.energy_kwh
        take = min(kwh, self.energy_kwh)
        self.energy_kwh -= take
        self.cost = max(0.0, self.cost - take * avg)

    def sync(self, stored_kwh: float) -> None:
        """Keep the ledger consistent with the measured stored energy."""
        if stored_kwh <= 0:
            self.energy_kwh = 0.0
            self.cost = 0.0
            return
        if self.energy_kwh > 0:
            self.cost *= stored_kwh / self.energy_kwh
        self.energy_kwh = stored_kwh

    def follow(self, stored_kwh: float, capacity_kwh: float) -> float:
        """Bring the ledger back to the measured stored energy once they are clearly apart: what charging and
        discharging lost leaves it here (else it would only grow). Small differences stay: a state of charge comes in
        whole percents. Returns the change in cost that belongs to the running use; a large difference (the first time,
        a recalibrated battery, energy that moved while HomeEMS was off) says nothing about now: 0."""
        apart = abs(self.energy_kwh - stored_kwh)
        if capacity_kwh <= 0 or apart <= LEDGER_SLACK * capacity_kwh or (self.energy_kwh <= 0.05 and stored_kwh > 0):
            return 0.0  # nothing in the ledger: what the stored energy cost is not known
        before = self.cost
        self.sync(stored_kwh)
        return self.cost - before if apart <= LEDGER_RESTATE * capacity_kwh else 0.0

    def as_dict(self) -> dict:
        return {"energy_kwh": self.energy_kwh, "cost": self.cost}
