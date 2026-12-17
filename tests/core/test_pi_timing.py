"""The battery PI in real time (review points 18, 28 and 29): integration, ramps and waits follow the elapsed
(monotonic) time, a fast step answers only a fresh jump and waits for its answer, gains change without a jump."""

from core.battery_control import MAX_DT_S, PIConfig, ZeroGridController


def _integral_after_one_second(hz: int) -> float:
    pi = ZeroGridController(PIConfig(kp=0.0, ki=0.1, settle_s=0.0, max_step_w_per_s=1e6))
    out = 0.0
    for i in range(hz + 1):
        out = pi.step(i / hz, 1000.0, out, 1e6, 1e6)
    return out


def test_integration_follows_elapsed_time_not_calls():
    """1000 W constant error, ki=0.1, one second: 100 W, whether in 1 or 10 steps (it was 200 W at 10 Hz)."""
    assert abs(_integral_after_one_second(1) + 100.0) < 1e-6
    assert abs(_integral_after_one_second(10) + 100.0) < 1e-6
    assert abs(_integral_after_one_second(50) + 100.0) < 1e-6


def test_duplicate_and_backward_samples_change_nothing():
    pi = ZeroGridController(PIConfig(kp=0.0, ki=0.1, settle_s=0.0, max_step_w_per_s=1e6))
    pi.step(0.0, 1000.0, 0.0, 1e6, 1e6)
    out = pi.step(1.0, 1000.0, 0.0, 1e6, 1e6)
    integral = pi.state.integral
    assert pi.step(1.0, 1000.0, out, 1e6, 1e6) == out  # the same moment twice
    assert pi.step(0.95, 1000.0, out, 1e6, 1e6) == out  # out of order
    assert pi.state.integral == integral and pi.state.t == 1.0
    # the next real sample integrates only the time since the last real one
    assert abs(pi.step(2.0, 1000.0, out, 1e6, 1e6) - (out - 100.0)) < 1e-6


def test_long_gap_is_capped_and_a_longer_one_restarts():
    cfg = PIConfig(kp=0.0, ki=0.1, settle_s=0.0, max_step_w_per_s=1e6, restart_gap_s=5.0)
    pi = ZeroGridController(cfg)
    pi.step(0.0, 1000.0, 0.0, 1e6, 1e6)
    # 4 s without a sample (e.g. CPU stall): at most MAX_DT_S is integrated
    assert abs(pi.step(4.0, 1000.0, 0.0, 1e6, 1e6) + 100.0 * MAX_DT_S) < 1e-6
    # beyond restart_gap_s: a bumpless restart from what the battery does, nothing integrated over the gap
    assert pi.step(20.0, 1000.0, -123.0, 1e6, 1e6) == -123.0
    # a clock that jumps back more than a second: a restart too
    assert pi.step(10.0, 1000.0, -50.0, 1e6, 1e6) == -50.0


def test_ramp_follows_elapsed_time():
    pi = ZeroGridController(PIConfig(kp=1.0, ki=0.0, settle_s=0.0, max_step_w_per_s=100.0))
    pi.step(0.0, 0.0, 0.0, 3000, 3000)
    outs = [pi.step(i / 10, 2000.0, 0.0, 3000, 3000) for i in range(1, 11)]
    assert abs(outs[0] + 10.0) < 1e-6 and abs(outs[-1] + 100.0) < 1e-6  # 100 W/s, at 10 Hz too


def test_normal_correction_after_the_wait_stays_ramped():
    """An unanswered fast step: when the wait is over, the same error is not answered again with a jump; a step
    0.2 s later is bound by the ramp (100 W/s: 20 W). Before, it jumped another 1500 W."""
    pi = ZeroGridController(PIConfig(kp=0.7, ki=0.09, settle_s=0.0, max_step_w_per_s=100.0, fast_step_w=300,
                                     fast_hold_s=1.0))
    pi.step(0.0, 0.0, 0.0, 3000, 3000)
    assert pi.step(1.0, 1500.0, 0.0, 3000, 3000) == -1500.0 and pi.fast
    fast = 0
    out = -1500.0
    for i in range(2, 60):  # the battery never answers (lost write)
        t = 1.0 + i * 0.2
        new = pi.step(t, 1500.0, out, 3000, 3000)
        fast += pi.fast
        assert abs(new - out) <= 100.0 * 0.2 + 1e-6, (t, out, new)
        out = new
    assert fast == 0
    assert out < -1500.0  # but a lost command is still corrected, ramped


def test_no_fast_step_on_a_stale_reading():
    pi = ZeroGridController(PIConfig(kp=0.7, ki=0.0, settle_s=0.0, max_step_w_per_s=100.0, fast_step_w=300))
    pi.step(0.0, 0.0, 0.0, 3000, 3000)
    out = pi.step(0.2, 1500.0, 0.0, 3000, 3000, fresh=False)
    assert not pi.fast and abs(out) <= 20.0 + 1e-6
    # a duplicate sample of the same jump is no fresh jump either
    out2 = pi.step(0.4, 1500.0, out, 3000, 3000)
    assert not pi.fast and abs(out2 - out) <= 20.0 + 1e-6


def test_gain_change_without_a_jump():
    """kp 0.5 -> 1.0 at a fixed 500 W error: set_gains() re-anchors the integral, the output does not jump."""
    def run(retune: bool) -> tuple[float, float]:
        pi = ZeroGridController(PIConfig(kp=0.5, ki=0.02, settle_s=0.0, max_step_w_per_s=5000.0))
        pi.step(0.0, 500.0, 0.0, 3000, 3000)
        before = pi.step(1.0, 500.0, 0.0, 3000, 3000)
        if retune:
            pi.set_gains(kp=1.0)
        else:
            pi.config.kp = 1.0
        return before, pi.step(2.0, 500.0, before, 3000, 3000)

    before, after = run(retune=False)
    assert after - before < -200  # the old way: kp x error jumps by 250 W
    before, after = run(retune=True)
    assert abs((after - before) - (-0.02 * 500)) < 1e-6  # only the integral moves (ki x error x 1 s)
    pi = ZeroGridController(PIConfig())
    pi.set_gains(kp=0.3, ki=0.01, settle_s=5.0)  # no state yet: only the gains
    assert (pi.config.kp, pi.config.ki, pi.config.settle_s) == (0.3, 0.01, 5.0)


def _closed_loop(delay_s: float, minutes: float = 8.0, every_sample: bool = False, house_w: float = 1700.0,
                 hold_s: float = 3.2):
    """A 10 Hz grid meter, a battery that carries out each setpoint ``delay_s`` later, a constant house load. The
    control runs every second and at once when the meter moved a fast step since its last step (as the runtime
    does), or on every sample. Returns (t, grid) per sample, the number of fast steps and their times."""
    pi = ZeroGridController(PIConfig(kp=0.7, ki=0.09, max_step_w_per_s=1200, settle_s=4.0, fast_step_w=300,
                                     fast_hold_s=hold_s))
    sent = [(-1e9, 0.0)]
    setpoint, last_t, last_grid = 0.0, -10.0, None
    out, fast_t = [], []
    for i in range(int(minutes * 600)):
        t = i / 10
        actual = next(w for ts, w in reversed(sent) if ts <= t - delay_s)
        grid = house_w + actual
        if (every_sample or t - last_t >= 1.0 - 1e-9
                or (abs(grid - last_grid) >= 300 and t - last_t >= 0.2 - 1e-9)):
            setpoint = pi.step(t, grid, setpoint, 3000, 3000)
            if pi.fast:
                fast_t.append(t)
            sent.append((t, setpoint))
            last_t, last_grid = t, grid
        out.append((t, grid))
    return out, fast_t


def test_fast_step_with_a_battery_slower_than_the_wait():
    """Review 18: 10 Hz meter, battery 8 s late, fast-step wait 3.2 s, 1700 W house, 8 minutes. Before this fix the
    grid kept swinging between -1300 and +1300 W; the target is under 500 W peak to peak in the last minute."""
    for every_sample in (False, True):
        run, fast_t = _closed_loop(8.0, every_sample=every_sample)
        last = [g for t, g in run if t >= 7 * 60]
        assert max(last) - min(last) < 500, (every_sample, min(last), max(last))
        # one fast step for the one jump (the start); the unanswered error is not answered again
        assert fast_t == [0.0], fast_t
        assert max(abs(g) for t, g in run if t >= 20) < 100


def test_fast_step_closed_loop_other_delays():
    for delay in (0.5, 2.0, 5.0, 12.0):
        run, fast_t = _closed_loop(delay, minutes=3)
        last = [g for t, g in run if t >= 120]
        assert max(last) - min(last) < 500, (delay, min(last), max(last))
        assert len(fast_t) <= 2, (delay, fast_t)
