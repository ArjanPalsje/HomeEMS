"""The home battery: its control step, limits and the reactions of the phase guard."""

from __future__ import annotations

from functools import partial
from dataclasses import replace
from statistics import median
import time

from ..adapters.fleet import BatteryFleet
from ..adapters.charger import CHARGING_W
from ..const import (
    CONF_TRADE_MAX_EXPORT_W, CONF_CHARGER_PHASE, CONF_BATTERY_PHASE, CONF_CARE_MAX_SOC, CONF_CARE_MIN_SOC,
    CONF_CARE_MODE, CONF_ECONOMIC_GATE, CONF_BRIDGE_W, CONF_PROTECTED,
)
from ..core.appliance import JOB_RUNNING
from ..core.battery_control import MODE_AUTO, MODE_ZERO_GRID, BatteryDecision, BatteryInputs, decide
from ..core.bridge import BRIDGING
from ..core.ev import EV_MODE_FAST
from .common import (
    BAT_SOC_GRACE_S, BAT_SOC_STALE_S, BatteryRuntime, CHARGER_SETTLE_S, ChargerRuntime, GRID_CHARGING, _f,
)

SUN_LEFT_SLACK_W = 100.0  # the meters differ a little: the control on the grid meter settles the last bit


class BatteryPart:
    """The home battery: its control step, limits and the reactions of the phase guard. A part of :class:`..runtime.HomeEMSRuntime`."""

    # ------------------------------------------------------------- battery
    def _fresh_fast_grid(self, now: float) -> bool:
        """The grid's fast meter is fresh and has a new reading since the last control step (no fast meter: the
        calibrated one decides, as always)."""
        fast = self.grid_fast
        if fast is None:
            return True
        last = fast.last()
        if last is None or not fast.fresh(now) or last.t == self._fast_seen_t:
            return False
        self._fast_seen_t = last.t
        return True

    def _charger_settling(self, now: float) -> bool:
        """A charger was switched on or off or given a much other current, or its car started or stopped, a moment
        ago (small steps, as when following the sun, do not count)."""
        return any(now - ch.power_jump_t < CHARGER_SETTLE_S for ch in self.chargers.values())

    def _sold_by_cars_w(self) -> float:
        return sum(min(ch.v2x.export_w, ch.v2x.power_w) for ch in self.chargers.values() if ch.v2x is not None)

    def battery_takes_sun(self) -> bool:
        """The home battery would charge on solar surplus now: it is there, on, and not full."""
        bat = self.battery
        if bat is None or bat.mode == "off":
            return False
        r = bat.adapter.reading()
        return r.soc is not None and r.soc < r.max_soc

    def _sun_left_w(self, inputs: BatteryInputs) -> float:
        """The most to charge at when a car has the sun first: what it leaves, as measured the last moments. The battery
        gives way at once, where its control on the grid meter would take half a minute."""
        if inputs.sun_first_w <= 0 or len(self._surplus_last) < 3:
            return float("inf")
        return max(0.0, median(self._surplus_last) + inputs.protected_load_w - inputs.sun_first_w)

    def _sun_first_w(self) -> float:
        """What the cars use that have the sun before the battery now."""
        return sum(max(0.0, ch.adapter.power_w() or 0.0) for ch in self.chargers.values()
                   if ch.sun_hold.has and not self.battery_may_charge_car(ch))

    def _protected_load_w(self) -> float:
        load = 0.0
        for ch in self.chargers.values():
            if not self.battery_may_charge_car(ch):
                load += max(0.0, ch.adapter.power_w() or 0.0) if ch.v2x is not None else ch.adapter.power_w() or 0.0
        for app in self.appliances.values():
            if app.conf.get(CONF_PROTECTED) and app.status == JOB_RUNNING:
                load += app.adapter.power_w() or 0.0
        for fl in self.loads.values():
            if fl.conf.get(CONF_PROTECTED) and fl.adapter.is_on():
                load += fl.adapter.power_w() or 0.0
        return load

    async def _control_battery(self, now: float, grid_w: float, phase_i: list[float]) -> float:
        bat = self.battery
        if bat is None:
            return 0.0
        r = bat.adapter.reading()
        # only a real measurement: a setpoint (asked, maybe never done) is no proof of power for the accounting,
        # the current budget or the self-tuning
        measured = r.power_w if r.power_w is not None and getattr(r, "power_measured", True) else 0.0
        if now - bat.last_watchdog > 30:
            bat.last_watchdog = now
            if self.active and bat.mode != "off":
                await self._battery_check(partial(bat.adapter.async_watchdog, now), "battery_mode_restored")
        if bat.mode == "off":
            # switched off: stop now, whatever the state of charge says (no grace period, no test, no plan)
            was = bat.setpoint_w
            self._response_test_decision(now, r, 0.0, grid_w)  # a test that runs ends
            self._efficiency_test_decision(now, bat, r, 0.0, grid_w)  # and one over days goes on hold
            bat.decision = BatteryDecision("off", 0.0, reason="mode_off")
            self._battery_idle(bat)
            if self.active:
                # at once when it still had a power (past the write interval); after that only when it drifts
                await self._write_safe("battery", partial(bat.adapter.async_set, 0.0, force=bool(was)))
            return measured
        if r.soc is not None and self._soc_is_new(bat, r):
            self._bat_good = (now, r)
        elif r.soc is not None and self._bat_good is not None and now - self._bat_good[0] > BAT_SOC_STALE_S:
            r = replace(r, soc=None)  # a number nobody has reported for long: unknown, not the truth
        if r.soc is None and self._bat_good is not None and now - self._bat_good[0] < BAT_SOC_GRACE_S:
            return measured  # a moment without a state of charge (a missed poll): hold what it does
        if r.soc is None:
            bat.decision = BatteryDecision("off", 0.0, reason="soc_unknown")
            self._battery_idle(bat)
            if self.active:
                await self._write_safe("battery", partial(bat.adapter.async_set, 0.0))
            return measured
        if self._plan_without_battery and r.capacity_kwh:
            self._plan_without_battery = False
            self.request_replan()
        slot = self.plan.battery.slot_at(now) if self.plan and self.plan.battery and self.plan.battery.valid else None
        free_w = self._battery_headroom_w(phase_i)
        fast_ev_w = sum(
            ch.controller.power_for_amps(ch.wanted_a) - (ch.adapter.power_w() or 0.0)
            for ch in self.chargers.values() if ch.mode == EV_MODE_FAST and ch.connected
        )
        headroom = max(0.0, free_w + max(0.0, measured) - max(0.0, fast_ev_w))
        inputs = BatteryInputs(
            mode=bat.mode, soc=r.soc, min_soc=r.min_soc, max_soc=r.max_soc,
            max_charge_w=r.max_charge_w, max_discharge_w=r.max_discharge_w,
            plan_action=slot.action if slot else None, plan_battery_w=slot.battery_w if slot else None,
            plan_valid=slot is not None, grid_headroom_w=headroom,
            current_import_price=self.import_price, current_export_price=self.export_price,
            avg_charge_cost=bat.ledger.average,
            roundtrip_efficiency=self.battery_roundtrip(
                -slot.battery_w if slot and slot.battery_w is not None and slot.battery_w < 0 else None),
            economic_gate=bool(self.conf.get(CONF_ECONOMIC_GATE)) and not self.extras.co2_steers, protected_load_w=self._protected_load_w(),
            sun_first_w=self._sun_first_w(), wear_cost=self.battery_wear()[0],
            trade_reserve_soc=self.trade_buffer(now)[0],
            keep_reserve_soc=self.trade_buffer(now)[0] if bat.sold else 0.0,
            trading=bat.trading,
            plan_grid_charge_w=slot.grid_charge_w if slot else None,
            surplus_w=self._measured_surplus(now, r.power_w, grid_w + self.cars_give_w()),
            **self._care_inputs(bat, slot),
            bridge_w=sum(1.2 * _f(fl.conf, CONF_BRIDGE_W) for fl in self.loads.values() if fl.bridge.state == BRIDGING),
        )
        decision = (self._response_test_decision(now, r, headroom, grid_w)
                    or self._efficiency_test_decision(now, bat, r, headroom, grid_w) or decide(inputs))
        # what it would charge with the whole connection: the chargers leave that room (the battery first)
        want = decide(replace(inputs, grid_headroom_w=1e9)) if decision.reason in (
            "plan_grid_charge", "manual_charge") else None
        bat.want_w = want.setpoint_w if want is not None and want.kind == "fixed" and want.setpoint_w > 0 else 0.0
        decision = self._refill_decision(bat, r, decision, headroom)
        if bat.guard is not None and decision.reason in GRID_CHARGING:
            decision = replace(decision, setpoint_w=bat.pause.step(time.monotonic(), max(0.0, decision.setpoint_w)))
        else:
            bat.pause.idle(time.monotonic())
        guarding = bat.guard is not None and bat.guard.active and bat.guard_base is not None
        bat.pi.fast = False  # set by this step's PI only
        if decision.kind == "off":
            setpoint = 0.0
            bat.pi.state = None
        elif decision.kind == "fixed":
            setpoint = decision.setpoint_w
            if setpoint < 0 and decision.reason not in ("efficiency_test", "response_test"):  # the tests clamp it
                # a fixed discharge (a planned sale, manual): no more than the house uses plus what may go to the grid,
                # whatever the plan expected of the house and the sun
                # (net: with sun the house may give power itself, then the battery may give that much less)
                own = _f(bat.conf, CONF_TRADE_MAX_EXPORT_W) if decision.reason == "plan_export" else 0.0
                setpoint = min(0.0, max(setpoint, self._discharge_floor(grid_w, measured, own)))
            bat.pi.state = None  # restart bumpless from 0 when leaving forced charging
        elif guarding:
            setpoint = bat.guard_base  # the guard helps the grid connection: the PI waits, it would work against it
        elif bat.pi.state is not None and self._charger_settling(now):
            # a charger was just switched, or its car started or stopped: the grid meter shows that at once, the
            # charger's own (slower) meter, which the battery leaves to the grid, a few seconds later. Answering
            # that gap would swing the battery from full discharge to charging: it holds until both agree
            setpoint = max(-decision.max_discharge_w, min(decision.max_charge_w, bat.setpoint_w))
            setpoint = min(setpoint, self._sun_left_w(inputs))
            st = bat.pi.state
            st.output = st.integral = setpoint  # the PI goes on from here, as if it had held itself
            st.t, st.hold_until, st.hold_error, st.pending_until = time.monotonic(), 0.0, 0.0, 0.0
            bat.pi.fast = False
        else:
            feedback = r.setpoint_w if r.setpoint_w is not None else measured
            if bat.pi.state is None and bat.setpoint_w != 0:
                # leaving a fixed power (grid charging, a planned sale): start the PI from 0 W, not from that power
                bat.pi.reset(time.monotonic(), 0.0)
            # while a car charges, a jump of the grid meter may be the car (its own meter tells a few seconds later):
            # no fast step then, only the normal, ramped control
            fast_step = bat.pi.config.fast_step_w
            if any((ch.last_power_w or 0.0) > CHARGING_W for ch in self.chargers.values()):
                bat.pi.config.fast_step_w = 0.0
            try:
                # the PI on the monotonic clock (real elapsed time, a wall clock jump does not count); a fast step
                # only on a fresh, new fast reading
                setpoint = bat.pi.step(
                    # what a car sells is not for the battery to take in
                    time.monotonic(), grid_w + self._sold_by_cars_w(), feedback, decision.max_charge_w, decision.max_discharge_w,
                    decision.target_w, fresh=self._fresh_fast_grid(now),
                )
            finally:
                bat.pi.config.fast_step_w = fast_step
            left = self._sun_left_w(inputs) + SUN_LEFT_SLACK_W
            if setpoint > left:
                setpoint = bat.pi.state.output = bat.pi.state.integral = left
        setpoint, decision = self._guard_battery(now, bat, r, setpoint, decision, grid_w, phase_i)
        if decision.kind != "off" and decision.reason not in ("grid_guard", "efficiency_test", "response_test"):
            setpoint, helps = self.extras.battery_setpoint(now, setpoint, grid_w, r.soc, r.min_soc, r.max_discharge_w,
                                                             measured)
            if helps:
                decision = replace(decision, reason="peak_guard")
        # the last word, whatever asked for it: never more than the battery can do
        setpoint = max(-float(r.max_discharge_w or 0.0), min(float(r.max_charge_w or 0.0), setpoint))
        # held back only while it wants to charge from the grid (want_w 0: not charging from the grid at all, e.g. it
        # supplies the house; a discharge setpoint is no "charging less than it wants")
        bat.grid_capped = bat.want_w > 50 and bat.want_w > max(0.0, setpoint) + 50 and (
            decision.reason != "grid_guard" or setpoint >= 0)
        bat.decision = decision
        self._track_sale(bat, r, decision)
        if self.active and setpoint > max(0.0, bat.setpoint_w) + 50:
            self._bat_raise_t = now  # more charging asked: the chargers leave room until the meter shows it
        bat.setpoint_w = setpoint
        # a fixed power (plan, test, manual charging) does not react to the grid: then the meter's answer shows
        fixed = self.active and decision.kind == "fixed"
        # what the grid meter shows of the battery alone: without the devices HomeEMS steers, which react to the grid
        # themselves (a charger turned down when the battery starts would make the meter seem to see only part of it)
        steered: list[float | None] = [a.adapter.power_w() for a in self.appliances.values()] + [f.adapter.power_w() for f in self.loads.values()]
        self.grid_check.observe(now, r.power_w, grid_w - sum(self._ev_w(c) for c in self.chargers.values())
                                - sum(max(0.0, w or 0.0) for w in steered), fixed)
        bat.sp_check.observe(now, setpoint, r.power_w, fixed)
        if self.active:
            # a fast step goes out at once, past the minimum interval between writes (a hold follows it); so does a
            # reaction test's new step, whose clock starts when it is really sent
            test = self.response_tests.get("battery") if decision.reason == "response_test" else None
            first = test is not None and test.unsent
            sent_t = time.time()
            force = (decision.kind == "pi" and bat.pi.fast) or first
            # a slow or hanging battery call does not hold up the control step (a charger may have to go down now):
            # it runs on, and the newest setpoint follows it (older ones it would have sent are dropped)
            self._write_release("battery")  # fresh data and a battery that is on: the control has it again
            wrote = await self._write_latest("battery", partial(bat.adapter.async_set, setpoint, force=force))
            bat.last_write = wrote
            if first and wrote:
                test.sent(sent_t)
            # its own resends (runaway, stall) only with no command on its way: never a setpoint past a newer one
            if bat.mode != "off":
                async def follows() -> str | None:
                    return (await bat.adapter.async_check_runaway(now, setpoint, r)
                            or await bat.adapter.async_check_stall(now, setpoint, r))

                await self._battery_check(follows, "battery_stall_kick")
        self._learn_battery(now, bat, r, setpoint, grid_w, decision)
        return measured

    @staticmethod
    def _battery_idle(bat: BatteryRuntime) -> None:
        """The battery at 0 W without a decision: nothing it wants or helps with counts any more."""
        bat.setpoint_w = bat.want_w = 0.0
        if isinstance(bat.adapter, BatteryFleet):
            bat.adapter.guard = None
        bat.grid_capped = False
        bat.pi.state = None
        if bat.guard is not None:
            bat.guard.reset()
        bat.guard_base = None

    def _soc_is_new(self, bat: BatteryRuntime, r) -> bool:
        """The state of charge was really received again (not the last value of a sensor that went quiet): the
        grace period after it is lost counts from the last real report, not from the last tick that saw a number."""
        received = getattr(r, "soc_received_at", None)
        if received is None:
            return True  # an adapter without the timestamps: as before
        if self._bat_good is not None and received <= self._bat_soc_t:
            return False  # nothing new: keep the time of the last report
        self._bat_soc_t = received
        return True

    def _care_inputs(self, bat: BatteryRuntime, slot) -> dict:
        """Battery Care Mode for now: the plan's band for this slot (it knows the sun), else the set band."""
        if not bat.conf.get(CONF_CARE_MODE):
            return {}
        if slot is not None:
            return {"care_min_soc": slot.care_lo, "care_max_soc": slot.care_hi, "plan_soc": slot.soc}
        return {"care_min_soc": _f(bat.conf, CONF_CARE_MIN_SOC), "care_max_soc": _f(bat.conf, CONF_CARE_MAX_SOC)}

    def _battery_three_phase(self, phases: int) -> bool:
        """The battery feeds all phases (a three-phase hybrid inverter): battery phase "0"."""
        bat = self.battery
        if self.fleet is not None:
            return phases > 1 and all(m.phase is None for m in self.fleet.used)
        return phases > 1 and bat is not None and str(bat.conf.get(CONF_BATTERY_PHASE, 1)) == "0"

    def _battery_phase(self, phases: int, phase_i: list[float] | None = None) -> int:
        """Index of the phase the battery is on (0 with one phase coming in); a three-phase battery: the busiest."""
        bat = self.battery
        if phases <= 1 or bat is None:
            return 0
        if self.fleet is not None:  # the busiest phase one of them can relieve
            here = [p for p in range(phases) if self.fleet.covers(p, phases)] or [0]
            return max(here, key=lambda i: phase_i[i]) if phase_i else here[0]
        if self._battery_three_phase(phases):
            return max(range(phases), key=lambda i: phase_i[i]) if phase_i else 0
        return max(0, min(phases - 1, int(bat.conf.get(CONF_BATTERY_PHASE) or 1) - 1))

    def _battery_headroom_w(self, phase_i: list[float]) -> float:
        """What the battery may still take: the room on the connection, and below the chosen import limit."""
        room = self._battery_phase_room_w(phase_i)
        if not self.grid.import_limit_w or not phase_i:
            return room
        pending = max(self._pending_a(time.time(), len(phase_i), exclude=self.battery))
        return min(room, self.grid.import_room_w(self.grid_w) - pending * self._voltage())

    def _battery_phase_room_w(self, phase_i: list[float]) -> float:
        """What the battery may still take from the grid: the room on its own phase (all three for a three-phase
        battery, evenly spread: as much as the fullest phase allows)."""
        if not phase_i:
            return 0.0
        pending = self._pending_a(time.time(), len(phase_i), exclude=self.battery)
        room = [r - p for r, p in zip(self.grid.headroom_a(phase_i), pending)]
        fleet = self.fleet
        if fleet is not None:
            # each battery within the room of its own phase, what it charges with now counted in
            v = self._voltage()
            if len(room) <= 1:
                room = [room[0] * self.grid.phases]
            now_w = [max(0.0, w) for w in fleet.phase_power_w(len(room))]
            fleet.phase_room_w = [r * v + w for r, w in zip(room, now_w)]
            return fleet.charge_room_w(fleet.phase_room_w) - max(0.0, fleet.measured_power() or 0.0)
        if len(room) <= 1:
            return room[0] * self._voltage() * self.grid.phases
        if self._battery_three_phase(len(room)):
            return min(room) * self._voltage() * len(room)
        return room[self._battery_phase(len(room))] * self._voltage()

    def _charger_on_phase(self, ch: ChargerRuntime, p: int, phases: int) -> bool:
        if phases <= 1 or ch.phases >= phases:
            return True
        first = max(0, min(phases - 1, int(ch.conf.get(CONF_CHARGER_PHASE) or 1) - 1))
        return (p - first) % phases < ch.phases  # two of three: its phase and the next

    def _charger_can_reduce(self, now: float, p: int, phases: int) -> bool:
        """A car charging on phase ``p``: it can still go lower or stop (it charges on later), or is still reacting."""
        for ch in self.chargers.values():
            c = ch.controller
            if not ch.connected or not self._charger_on_phase(ch, p, phases):
                continue
            if c.current_a > 0 or now - c.last_change_t < c.config.response_s:
                return True
        return False

    def _refill_decision(self, bat: BatteryRuntime, r, decision: BatteryDecision, headroom_w: float) -> BatteryDecision:
        """Nearly empty after helping the connection: charge in the quiet moments, so the next peak is covered too.
        Meanwhile the house gets nothing from it. Not when it charges by the plan already, nor in a mode or a test
        that says what the battery does."""
        f = bat.refill
        if f is None:
            return decision
        if bat.mode not in (MODE_AUTO, MODE_ZERO_GRID) or r.soc >= r.max_soc or decision.kind == "off" or decision.reason in (
                "plan_grid_charge", "efficiency_test", "response_test"):
            f.filling, f.power_w = False, 0.0
            return decision
        max_w = float(r.max_charge_w or 0.0)
        power = f.step(time.monotonic(), r.soc - r.min_soc, headroom_w, max_w)
        if power is None:
            return decision
        bat.want_w = max_w  # the chargers leave the room to it, as for other grid charging
        return BatteryDecision("fixed", power, reason="guard_refill", details={"to_soc": min(r.max_soc, r.min_soc + f.target_pct)})

    def _guard_battery(self, now: float, bat: BatteryRuntime, r, setpoint: float, decision: BatteryDecision,
                       grid_w: float, phase_i: list[float]) -> tuple[float, BatteryDecision]:
        """The grid connection guard: when the current on the battery's phase goes above the limit (and the car
        cannot go lower), the battery discharges extra, also when that does not pay or the plan holds."""
        if self.fleet is not None:
            self.fleet.guard = None
        g = bat.guard
        if g is None:
            return setpoint, decision
        if bat.mode == "off" or not phase_i:
            if g.active and decision.kind == "pi":
                bat.pi.reset(time.monotonic(), setpoint)
            g.reset()
            bat.guard_base = None
            return setpoint, decision
        g.voltage = self._voltage()
        p = self._battery_phase(len(phase_i), phase_i)
        phase_a = self._phase_import_a(p, phase_i, grid_w)
        if self._sun_guess_w > 0 and (not self.phase_quality or p >= len(self.phase_quality)
                                      or self.phase_quality[p] in ("unknown", "worst_case")):
            # the sun not measured now counts at its highest for the room of a charger; a guess is no overload to
            # empty the battery for
            phase_a -= self._sun_guess_w / self._voltage()
        cut = (bat.refill if decision.reason == "guard_refill" else bat.pause if decision.reason in GRID_CHARGING else None)
        if cut is not None:
            phase_a -= cut.leaving_w(time.monotonic(), self._bat_measured(r), setpoint) / self._voltage() / (
                len(phase_i) if self._battery_three_phase(len(phase_i)) else 1)
        if bat.refill is not None and (phase_a > g.limit_a or g.active):
            bat.refill.peak(time.monotonic())
        can_dis = r.soc is not None and r.soc > r.min_soc
        max_dis = float(r.max_discharge_w or 0.0) if can_dis else 0.0
        fleet = self.fleet
        if fleet is not None:
            max_dis = min(max_dis, fleet.guard_room_w(p))
        # a three-phase battery spreads what it gives over all phases: a third of it relieves the busiest one
        share = len(phase_i) if self._battery_three_phase(len(phase_i)) else 1
        was = g.active
        help_w = share * g.step(time.monotonic(), phase_a, self._charger_can_reduce(now, p, len(phase_i)),
                                (max(0.0, setpoint) + max_dis) / share)
        if g.active:
            bat.pause.peak(time.monotonic())
        if not g.active:
            if was:
                bat.guard_base = None
                if decision.kind == "pi":
                    bat.pi.reset(time.monotonic(), setpoint)  # carry on smoothly from where the guard leaves it
            return setpoint, decision
        if not was or bat.guard_base is None:
            bat.guard_base = setpoint
        new = max(-max_dis, setpoint - help_w)
        if fleet is not None:
            new = setpoint - help_w  # the batteries on that phase give it, each within its limits
            fleet.guard = (p, help_w)
        details = {**decision.details, "guard_w": round(help_w), "phase": p + 1, "limit_a": g.limit_a}
        return new, replace(decision, reason="grid_guard", details=details)

    @staticmethod
    def _bat_measured(r) -> float:
        return r.power_w if r.power_w is not None and getattr(r, "power_measured", True) else 0.0

    def _discharge_floor(self, grid_w: float, battery_w: float, own_limit_w: float = 0.0) -> float:
        """The most the battery may discharge (as a negative setpoint) without the grid exporting more than allowed:
        the house's own net use (grid − battery; negative when the sun already exports) plus the export limit. With
        800 W exported already and a 1000 W limit that is 200 W; with a limit of 0 W, nothing beyond the house.
        ``own_limit_w``: the owner's own limit for selling, when lower (0: none)."""
        limit = min(self.grid.max_export_w, own_limit_w) if own_limit_w > 0 else self.grid.max_export_w
        return -max(0.0, (grid_w - battery_w) + limit)

    def _phase_import_a(self, p: int, phase_i: list[float], grid_w: float) -> float:
        """The import current on phase ``p`` the guard must bring down. Net export does not mean every phase
        exports: a measured phase still counts, unless it cannot be importing (its current is more than the other
        phases could export beside the net export: it is exporting itself). An estimated phase on net export: 0."""
        q = self.phase_quality[p] if p < len(self.phase_quality) else "estimated"
        if grid_w > 0 or q == "worst_case":
            return phase_i[p]  # worst_case: already a bound on what this phase may import, whatever the net
        if q != "measured" or phase_i[p] <= 0:
            return 0.0
        if self._phase_sign.signed:
            return phase_i[p]  # the meter shows the direction: it imports
        v = self._voltage()
        others = sum(abs(x) for i, x in enumerate(phase_i) if i != p) * v
        return phase_i[p] if others >= phase_i[p] * v + abs(grid_w) else 0.0
