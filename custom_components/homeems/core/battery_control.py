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
* **fast step** (with a fast grid meter): a jump of at least ``fast_step_w``
  is answered at once with the whole correction, past the rate limit. The
  output is then held until the meter shows the answer (most of the error
  gone), at most a few times ``fast_hold_s``: batteries answer sooner or later
  than their set reaction time, and the answer arriving must never be taken
  for a new jump. While waiting, a reading between "not answered yet" and
  "answered" is the battery reacting; only a change beyond that band (a load
  rising over several readings of a 10 Hz meter, or another load) is
  answered too, and only that part.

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


@dataclass(slots=True)
class PIConfig:
    kp: float = 0.7
    ki: float = 0.09
    max_step_w_per_s: float = 1200.0
    target_w: float = 0.0
    deadband_w: float = 0.0
    settle_s: float = 3.0
    settle_step_w: float = 300.0
    restart_gap_s: float = 5.0
    fast_step_w: float = 0.0  # 0: off (no fast meter: the measurement lags, a jump would overshoot)
    fast_hold_s: float = 1.0  # the battery's reaction time; a fast step waits for its answer at most a few times this


@dataclass(slots=True)
class PIState:
    integral: float = 0.0
    output: float = 0.0
    t: float = 0.0
    settle_until: float = 0.0
    hold_until: float = 0.0
    hold_error: float = 0.0  # the error the fast steps answered (the meter shows it until the battery has reacted)


class ZeroGridController:
    def __init__(self, config: PIConfig) -> None:
        self.config = config
        self.state: PIState | None = None
        self.last_error = 0.0
        self.saturated = False
        self.fast = False  # the last step was a fast step

    def reset(self, now: float, start_w: float, error_w: float = 0.0) -> None:
        c = self.config
        self.state = PIState(start_w + c.kp * error_w, start_w, now, now + c.settle_s)

    def step(
        self,
        now: float,
        grid_w: float,
        feedback_w: float,
        max_charge_w: float,
        max_discharge_w: float,
        target_w: float | None = None,
    ) -> float:
        """New battery setpoint (W, + = charge).

        ``grid_w``: grid power (+ import) as best known now.
        ``feedback_w``: what the battery is doing / was last told (signed).
        """
        c = self.config
        target = c.target_w if target_w is None else target_w
        error = grid_w - target
        if abs(error) <= c.deadband_w:
            error = 0.0
        self.last_error = error
        self.fast = False
        s = self.state
        if s is None or now - s.t > c.restart_gap_s or now <= s.t - 1:
            self.reset(now, max(-max_discharge_w, min(max_charge_w, feedback_w)), error)
            s = self.state
        assert s is not None
        holding = now < s.hold_until and s.hold_error != 0.0
        if not holding:
            s.hold_error = 0.0
        # waiting for a fast step's answer: anything between "not answered" (the whole hold_error) and "answered"
        # (0) is the battery reacting; only what lies beyond that band is new
        lo, hi = sorted((0.0, s.hold_error))
        new_error = error - min(hi, max(lo, error))
        if c.fast_step_w > 0 and abs(new_error) >= c.fast_step_w:
            out = min(max_charge_w, max(-max_discharge_w, s.output - new_error))
            if abs(out - s.output) >= c.fast_step_w / 2:  # not when the battery is at its limit already
                self.fast = True
                self.saturated = False
                if not holding:
                    s.hold_until = now + max(2 * c.fast_hold_s, c.fast_hold_s + 3.0)
                s.hold_error += s.output - out
                s.integral = s.output = out
                s.t = now
                s.settle_until = s.hold_until + c.settle_s
                return out
        if holding:
            if abs(error) > max(c.fast_step_w / 2, 0.2 * abs(s.hold_error)):
                # the meter does not show the answer yet: hold, no second correction on top
                s.output = min(max_charge_w, max(-max_discharge_w, s.output))
                s.integral, s.t = s.output, now
                return s.output
            # answered: normal control again, the integral frozen while the battery settles
            s.hold_until, s.hold_error = 0.0, 0.0
            s.settle_until = now + c.settle_s
        dt = min(3.0, max(0.2, now - s.t))
        settling = now < s.settle_until
        integral = s.integral if settling else s.integral - c.ki * error * dt
        raw = integral - c.kp * error
        bounded = min(max_charge_w, max(-max_discharge_w, raw))
        step = c.max_step_w_per_s * dt
        out = min(max_charge_w, max(-max_discharge_w, min(s.output + step, max(s.output - step, bounded))))
        self.saturated = abs(out - raw) > 0.5
        if self.saturated:
            integral = out + c.kp * error
            if bounded == 0 and ((max_discharge_w == 0 and error > 0) or (max_charge_w == 0 and error < 0)):
                integral = 0.0
        if abs(out - s.output) >= c.settle_step_w:
            s.settle_until = now + c.settle_s
        s.integral = integral
        s.output = out
        s.t = now
        return out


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
    if (i.bridge_w > 0 and d.kind == "pi" and i.mode in (MODE_AUTO, MODE_ZERO_GRID) and i.soc > i.min_soc
            and d.max_discharge_w < i.bridge_w):
        d.max_discharge_w = min(i.max_discharge_w, i.bridge_w)
        d.details["bridge"] = True
    return d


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

    def as_dict(self) -> dict:
        return {"energy_kwh": self.energy_kwh, "cost": self.cost}
