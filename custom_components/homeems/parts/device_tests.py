"""The reaction and efficiency tests of battery, solar inverter and chargers."""

from __future__ import annotations

import logging
import math
import time

from ..adapters import read
from ..const import (
    CONF_ALLOW_GRID_CHARGE, CONF_AC_POWER, CONF_PV_LIMIT_ENTITY, CONF_PV_PEAK_W, CONF_RESPONSE_S, DOMAIN, EFF_MODES,
)
from ..core.battery_control import MODE_OFF, BatteryDecision
from ..core.ev import EV_MODE_OFF
from ..core.measurement import SignalBuffer
from ..core.response_test import ResponseRefused, ResponseTest
from ..core.efficiency_test import TEST_RUN_DELTA, EfficiencyTest, TestRefused
from .common import BatteryRuntime, ChargerRuntime, _f

_LOGGER = logging.getLogger(__name__)


class DeviceTestPart:
    """The reaction and efficiency tests of battery, solar inverter and chargers. A part of :class:`..runtime.HomeEMSRuntime`."""

    def _efficiency_test_decision(self, now: float, bat: BatteryRuntime, r, headroom_w: float,
                                  grid_w: float | None) -> BatteryDecision | None:
        """While an efficiency test runs: its fixed power, within the grid connection: charging no more than its
        headroom, discharging no more than the house uses plus what may go to the grid."""
        test = bat.test
        normal = type(bat.energy).min_delta
        if test is None or not test.running:
            bat.energy.min_delta = normal  # the test's shorter runs end with the test
            return None
        if not self.active or bat.mode == MODE_OFF:
            test.pause(now)  # back in shadow mode, or the battery turned off: on hold until resumed
            bat.energy.min_delta = normal
            self._schedule_save()
            self._notify()
            return None
        bat.energy.min_delta = TEST_RUN_DELTA  # many short runs at many powers, for the loss fit
        ac_id = bat.conf.get(CONF_AC_POWER)
        plug_w = read(self.hass, ac_id, "power") if ac_id else None
        e_in, e_out, _src = self._test_energy(bat, test.source)
        test.observe(now, bat.setpoint_w, r.power_w, plug_w, r.soc, e_in, e_out)
        done = len(test.results)
        sp = test.setpoint(now, r.soc, r.min_soc, r.max_soc)
        for row in test.results[done:]:
            if row["state"] in ("skipped",):
                continue
            _LOGGER.info("Battery %s test: %s %s W -> %s (%s kWh for %s%%, %s W)", test.kind, "charge" if row["dir"] > 0
                         else "discharge", row["w"], row["state"], row.get("kwh"), row.get("delta"), row.get("got_w"))
            self.hass.bus.async_fire(f"{DOMAIN}_event", {
                "type": "efficiency_test_step", "test": test.kind, "direction": "charge" if row["dir"] > 0 else "discharge",
                "power_w": row["w"], "state": row["state"], "measured_w": row.get("got_w"), "kwh": row.get("kwh"),
                "soc_pct": row.get("delta")})
        if len(test.results) > done:
            self._schedule_save()  # a long test survives a restart
            self._notify()
        test.sample(now, r.soc, sp, r.power_w, plug_w)
        if sp is None:
            bat.energy.min_delta = normal
            self._keep_test_result(bat, test, now)
            _LOGGER.info("Battery %s test %s: %s", test.kind, test.state, test.pairs())
            self.hass.bus.async_fire(f"{DOMAIN}_event", {"type": "efficiency_test", "test": test.kind, "state": test.state,
                                                         "roundtrip": test.pairs(), "total": test.totals()})
            self._schedule_save()
            self._notify()
            return None
        if sp > 0:
            sp = min(sp, headroom_w)
        elif sp < 0 and grid_w is not None:
            sp = max(sp, self._discharge_floor(grid_w, self._bat_measured(r)))
        return BatteryDecision("fixed", sp, reason="efficiency_test")

    # ------------------------------------------------------------- reaction test
    def response_meter(self, device: str) -> SignalBuffer | None:
        """The fast meter a reaction test of ``device`` reads ("battery", "solar" or a charger's id), or None."""
        if device == "battery" and self.battery is not None:
            ch = self.battery.adapter.channel
            return ch.fast if ch is not None else self.grid_fast
        if device == "solar":
            return self.solar_channel.fast if self.solar_channel is not None else None
        if device in self.chargers:
            return self.grid_fast
        return None

    def response_unavailable(self, device: str) -> str | None:
        """Why a reaction test of ``device`` cannot be done at all (None: it can)."""
        if self.response_meter(device) is None:
            return "no_fast_meter"
        if device == "solar":
            ent = self.conf.get(CONF_PV_LIMIT_ENTITY)
            if not ent or ent.split(".", 1)[0] == "switch":
                return "no_pv_limit"  # a switch cannot be put at half
        return None

    def start_response_test(self, device: str) -> None:
        """Start a reaction test; raises :class:`ResponseRefused` with the reason it cannot."""
        why = self.response_unavailable(device)
        if why:
            raise ResponseRefused(why)
        if not self.active:
            raise ResponseRefused("shadow")
        if any(t.running for t in self.response_tests.values()):
            raise ResponseRefused("running")
        now = time.time()
        buf = self.response_meter(device)
        assert buf is not None
        if device == "battery":
            bat = self.battery
            if bat.mode == MODE_OFF:
                raise ResponseRefused("mode_off")
            if bat.test is not None and bat.test.running:
                raise ResponseRefused("efficiency_test")
            r = bat.adapter.reading()
            if r.soc is None:
                raise ResponseRefused("soc_unknown")
            if r.soc < r.min_soc + 3 or r.soc > r.max_soc - 3:
                raise ResponseRefused("soc_edge")
            x = round(min(1000.0, 0.5 * (r.max_charge_w or 0.0), 0.5 * (r.max_discharge_w or 0.0)) / 50) * 50
            if x < 200:
                raise ResponseRefused("too_small")
            test = ResponseTest.begin(now, device, 0.0, [("charge", x), ("idle", 0.0), ("discharge", -x), ("idle", 0.0)],
                                      meter_delay=buf.delay, min_change=max(100.0, 0.25 * x))
        elif device == "solar":
            solar = self.solar_w() or 0.0
            state = self.hass.states.get(self.conf.get(CONF_PV_LIMIT_ENTITY) or "")
            if state is None or state.state in ("unavailable", "unknown"):
                raise ResponseRefused("no_pv_limit")
            if not (_f(self.conf, CONF_PV_PEAK_W) or self.pv_peak_w or float(state.attributes.get("max") or 0)):
                raise ResponseRefused("no_pv_peak")
            if solar < 600:
                raise ResponseRefused("too_little_sun")
            test = ResponseTest.begin(now, device, -1.0, [("limit", float(round(0.5 * solar))), ("release", -1.0)],
                                      meter_delay=buf.delay, min_change=max(100.0, 0.2 * solar))
        else:
            ch = self.chargers[device]
            if not ch.adapter.connected():
                raise ResponseRefused("not_connected")
            lim = ch.controller.limits
            lo = lim.min_current_a
            phase_i = self._phase_currents(now, self.grid_w or 0.0)
            free = self._free_for_charger(now, ch, phase_i) if phase_i else lim.max_current_a
            hi = float(min(lim.max_current_a, lo + 6, math.floor(free)))
            if hi - lo < 2:
                raise ResponseRefused("no_room")
            test = ResponseTest.begin(now, device, lo, [("up", hi), ("down", lo)], meter_delay=buf.delay,
                                      min_change=max(100.0, 0.5 * (hi - lo) * self._voltage() * ch.phases))
        self.response_tests[device] = test
        _LOGGER.info("Reaction test of %s started: %s", device, test.steps)
        self._notify()

    def stop_response_test(self, device: str) -> None:
        test = self.response_tests.get(device)
        if test is not None and test.running:
            test.stop(time.time())
            self._keep_response(test)

    def _keep_response(self, test: ResponseTest) -> None:
        self.response_results[test.device] = test.as_dict()
        _LOGGER.info("Reaction test of %s %s: %s", test.device, test.state, test.summary())
        self.hass.bus.async_fire(f"{DOMAIN}_event", {"type": "response_test", "device": test.device, "state": test.state,
                                                     "summary": test.summary()})
        self._schedule_save()
        self._notify()

    def _response_step(self, now: float, device: str) -> float | None:
        """The command a running reaction test of ``device`` gives now (None: no test, normal control)."""
        test = self.response_tests.get(device)
        if test is None or not test.running:
            return None
        if not self.active:
            test.stop(now, "shadow", failed=True)
            self._keep_response(test)
            return None
        buf = self.response_meter(device)
        if buf is None:
            test.stop(now, "no_fast_meter", failed=True)
            self._keep_response(test)
            return None
        before = (test.i, len(test.results))
        test.step(now, buf.samples)
        if not test.running:
            self._keep_response(test)
            return None
        if (test.i, len(test.results)) != before:
            self._notify()
        return test.command()

    def _response_test_decision(self, now: float, r, headroom_w: float, grid_w: float | None) -> BatteryDecision | None:
        """While the battery's reaction test runs: its fixed power, within the grid connection."""
        bat = self.battery
        cmd = self._response_step(now, "battery")
        if cmd is None or bat is None:
            return None
        if bat.mode == MODE_OFF:
            self.response_tests["battery"].stop(now, "mode_off", failed=True)
            self._keep_response(self.response_tests["battery"])
            return None
        sp = cmd
        if sp > 0:
            sp = min(sp, headroom_w)
        elif sp < 0 and grid_w is not None:
            sp = max(sp, self._discharge_floor(grid_w, self._bat_measured(r)))
        return BatteryDecision("fixed", sp, reason="response_test")

    async def _response_test_charger(self, now: float, ch: ChargerRuntime, phase_i: list[float]) -> bool:
        """While this charger's reaction test runs: its fixed current (True: the test drove the charger)."""
        test = self.response_tests.get(ch.subentry_id)
        if test is None or not test.running:
            return False
        if not ch.connected:
            test.stop(now, "not_connected", failed=True)
            self._keep_response(test)
            return False
        if phase_i and min(self.grid.headroom_a(phase_i)) < 0:
            test.stop(now, "overload", failed=True)  # the connection comes first: normal control takes over
            self._keep_response(test)
            return False
        if not phase_i or self.grid_w is None or (self.phase_channels and not self.phases_measured):
            test.stop(now, "no_measurement", failed=True)  # no reliable meters: no test steps
            self._keep_response(test)
            return False
        cmd = self._response_step(now, ch.subentry_id)
        if cmd is None:
            return False
        # the same budget as normal control: a step the connection has no room for ends the test
        free = self._free_for_charger(now, ch, phase_i)
        if cmd > ch.current_a and cmd > free:
            test.stop(now, "no_room", failed=True)
            self._keep_response(test)
            return False
        ch.wanted_a, ch.reason = cmd, "response_test"
        if cmd != ch.controller.current_a:
            ch.controller.current_a, ch.controller.last_change_t = cmd, now
        test = self.response_tests[ch.subentry_id]
        first = test.unsent
        sent_t = time.time()
        if await self._apply_charger(ch, cmd, force=first) and first:
            test.sent(sent_t)  # the step's clock starts when the current is really sent
        return True

    def _stop_response_test(self, now: float, ch: ChargerRuntime) -> None:
        """A running reaction test of a charger that is off, paused or unplugged ends (failed)."""
        test = self.response_tests.get(ch.subentry_id)
        if test is None or not test.running:
            return
        if not ch.connected or ch.mode == EV_MODE_OFF or ch.paused:
            test.stop(now, "not_connected" if not ch.connected else "paused" if ch.paused else "mode_off", failed=True)
            self._keep_response(test)

    async def async_apply_response(self, device: str) -> float:
        """Put the reaction time the last test advises in the device's settings (battery or charger)."""
        res = self.response_results.get(device) or {}
        advice = (res.get("summary") or {}).get("advice_s")
        if advice is None:
            raise ResponseRefused("no_result")
        if device == "battery" and self.battery is not None:
            sid, step, top = self.battery.subentry_id, 0.5, 60.0
        elif device in self.chargers:
            sid, step, top = device, 1.0, 120.0
        else:
            raise ResponseRefused("no_setting")
        value = min(top, math.ceil(float(advice) / step) * step)
        sub = self.entry.subentries[sid]
        self.hass.config_entries.async_update_subentry(self.entry, sub, data={**sub.data, CONF_RESPONSE_S: value})
        return value

    def _keep_test_result(self, bat: BatteryRuntime, test: EfficiencyTest, now: float) -> None:
        """A test that ended (done or stopped): keep what it measured, when it measured at least one power both
        ways. A test stopped half-way replaces an earlier result only when that one was not complete either."""
        res = test.result(now)
        prev = bat.test_results.get(test.kind)
        if res is not None and not res["complete"] and prev and prev.get("complete"):
            res = None  # a test stopped half-way does not replace a whole one done before
        if res is not None:
            bat.test_results[test.kind] = res
            if test.state == "done":
                bat.eff_mode = test.kind  # a finished test is used from now on (the user may choose otherwise)
            self.request_replan()
            self._schedule_save()

    def _test_energy(self, bat: BatteryRuntime, source: str | None = None) -> tuple[float | None, float | None, str]:
        """The energy in and out (kWh, cumulative) a test counts, from one source only: the smart plug, else the
        battery's own power added up (one sensor both ways), else its energy counters. The counters come last: some
        count charging on the cell side and discharging at the socket, which hides the loss of charging. A running
        test keeps the ``source`` it began with."""
        if source == "plug" or (source is None and self._has_plug(bat)):
            return bat.plug_io[0], bat.plug_io[1], "plug"
        if source == "power" or (source is None and bat.adapter.measured_power() is not None):
            return bat.power_io[0], bat.power_io[1], "power"
        c_in, c_out = self._battery_counters(bat)
        if c_in is not None and c_out is not None:
            return c_in, c_out, "counter"
        return bat.power_io[0], bat.power_io[1], "power"

    def start_efficiency_test(self) -> None:
        """Start the round-trip test; raises :class:`TestRefused` (``shadow``, ``no_battery``, ...)."""
        bat = self.battery
        if bat is None:
            raise TestRefused("no_battery")
        if not self.active:
            raise TestRefused("shadow")
        if bat.mode == MODE_OFF:
            raise TestRefused("mode_off")
        if not bat.conf.get(CONF_ALLOW_GRID_CHARGE, True):
            raise TestRefused("no_grid_charge")  # the test charges from the grid
        r = bat.adapter.reading()
        if r.soc is None:
            raise TestRefused("soc_unknown")
        if bat.test is not None and bat.test.state == "paused":
            bat.test.resume(time.time())  # turning a paused test on again: it goes on
            self._schedule_save()
            self._notify()
            return
        if bat.test is not None and bat.test.active:
            raise TestRefused("running")
        bat.test = EfficiencyTest.plan(time.time(), r.soc, r.min_soc, r.max_soc, r.max_charge_w or 0.0,
                                       r.max_discharge_w or 0.0, r.capacity_kwh, self._has_plug(bat),
                                       pct=bat.test_pct,
                                       source=self._test_energy(bat)[2])
        _LOGGER.info("Battery round-trip test started: %s", bat.test.plan_steps)
        self._schedule_save()
        self._notify()

    async def async_forget_efficiency(self) -> None:
        """Wipe the learned battery efficiency (runs and curves); learning starts again from now."""
        bat = self.battery
        if bat is None:
            return
        if bat.test is not None and bat.test.active:
            bat.test.stop()  # running or paused: what it measured is forgotten too
        bat.energy.forget(time.time())
        bat.roundtrip.forget()
        bat.test_results = {}
        bat.counter_stats = None  # the counters' round trip covers the time before too: again from the next refresh
        self._fits_seeded = True  # and not again from the history before now
        self.request_replan()
        self._schedule_save()
        self._notify()

    def set_efficiency_mode(self, mode: str) -> None:
        """Which efficiency the plan uses: the published curve, or what a test measured."""
        bat = self.battery
        if bat is None or mode not in EFF_MODES:
            return
        bat.eff_mode = mode
        self.request_replan()
        self._schedule_save()
        self._notify()

    def set_efficiency_learning(self, on: bool) -> None:
        """Adjust the efficiency with what everyday use measures (or not)."""
        bat = self.battery
        if bat is None:
            return
        bat.eff_learning = bool(on)
        self.request_replan()
        self._schedule_save()
        self._notify()

    def set_test_pct(self, pct: float) -> None:
        """How much state of charge each part of the test charges or discharges (%)."""
        bat = self.battery
        if bat is None:
            return
        bat.test_pct = min(20.0, max(2.0, float(pct)))
        self._schedule_save()
        self._notify()

    def stop_efficiency_test(self) -> None:
        bat = self.battery
        if bat is not None and bat.test is not None and bat.test.active:
            bat.test.stop()
            self._keep_test_result(bat, bat.test, time.time())
            self._schedule_save()
            self._notify()

    def pause_efficiency_test(self) -> None:
        """Hold the running test; resume it later (the part going on then starts again)."""
        bat = self.battery
        if bat is not None and bat.test is not None and bat.test.running:
            bat.test.pause(time.time())
            self._schedule_save()
            self._notify()

    def resume_efficiency_test(self) -> None:
        """Go on with a paused test; raises :class:`TestRefused` when HomeEMS may not drive the battery."""
        bat = self.battery
        if bat is None or bat.test is None or bat.test.state != "paused":
            raise TestRefused("not_paused")
        self.start_efficiency_test()
