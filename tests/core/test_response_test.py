from core.measurement import SignalBuffer
from core.response_test import ResponseTest


def _run(test, buf, plant, t_end=200.0, dt=0.5):
    """Drive the test: the plant gives the meter value for the command history."""
    t, cmds = 0.0, [(0.0, test.command())]
    while t < t_end and test.running:
        buf.add(t, plant(t, cmds))
        test.step(t, buf.samples)
        if test.command() != cmds[-1][1]:
            cmds.append((t, test.command()))
        t += dt
    return test


def _first_order(dead, tau):
    """A device that starts reacting after ``dead`` s and then follows with time constant ``tau``."""
    import math

    def plant(t, cmds):
        w = cmds[0][1]
        for k in range(1, len(cmds)):
            t0, c = cmds[k]
            prev = cmds[k - 1][1]
            if t >= t0 + dead:
                w += (c - prev) * (1 - math.exp(-(t - t0 - dead) / tau))
        return w
    return plant


def test_reaction_times_of_a_slow_device():
    buf = SignalBuffer(0.0)
    test = ResponseTest.begin(0.0, "battery", 0.0, [("charge", 1000.0), ("idle", 0.0), ("discharge", -1000.0), ("idle", 0.0)])
    _run(test, buf, _first_order(4.0, 2.0))
    assert test.state == "done" and len(test.results) == 4
    s = test.summary()
    assert all(r["state"] == "ok" for r in test.results)
    assert 3.5 <= s["dead_s"] <= 5.0  # 4 s dead time + the first 10 %
    assert 7.5 <= s["t90_s"] <= 9.5  # 4 s + 2.3 tau
    assert s["advice_s"] >= s["t90_max_s"]


def test_meter_delay_is_taken_off():
    buf = SignalBuffer(0.0)
    test = ResponseTest.begin(0.0, "battery", 0.0, [("charge", 1000.0)], meter_delay=2.0)
    _run(test, buf, _first_order(4.0, 0.5))
    assert 2.0 <= test.results[0]["dead_s"] <= 3.0


def test_no_reaction():
    buf = SignalBuffer(0.0)
    test = ResponseTest.begin(0.0, "charger", 6.0, [("up", 12.0)], timeout_s=30.0)
    _run(test, buf, lambda t, cmds: 0.0)
    assert test.state == "done" and test.results[0]["state"] == "no_response" and test.summary()["advice_s"] is None


def test_no_meter_fails():
    buf = SignalBuffer(0.0)
    test = ResponseTest.begin(0.0, "solar", 0.0, [("limit", 500.0)], timeout_s=20.0)
    t = 0.0
    while test.running and t < 60:
        test.step(t, buf.samples)
        t += 1
    assert test.state == "failed" and test.reason == "no_meter"


def test_the_clock_starts_when_the_setpoint_is_sent():
    """The step begins at once, but the setpoint goes out 1 s later (a write interval, a cloud): the device and the
    meter are timed from sending, not from the step beginning. Without sending noted the old way applies."""
    def run(note_sending: bool):
        buf = SignalBuffer(0.0)
        test = ResponseTest.begin(0.0, "battery", 0.0, [("charge", 1000.0)], settle_s=3.0, stable_s=2.0)
        t, sent_at, cmd = 0.0, None, 0.0
        while t < 30 and test.running:
            # the device follows what was really sent, 0.4 s later, at 10 Hz on the meter
            buf.add(t, 0.0 if sent_at is None or t < sent_at + 0.4 else cmd)
            test.step(t, buf.samples)
            if sent_at is None and test.i >= 0 and t >= test.phase_t + 1.0:  # sent a second after the step began
                cmd, sent_at = 1000.0, t
                if note_sending:
                    test.sent(t)
            t = round(t + 0.1, 1)
        return test.results[0]

    row = run(True)
    assert row["dead_s"] == 0.4 and row["t90_s"] == 0.4 and row["send_s"] == 1.0
    old = run(False)
    assert old["dead_s"] == 1.4 and old["send_s"] is None


def test_a_jump_of_the_meter_from_before_the_setpoint_is_no_reaction():
    """The meter tells 1 s late: what comes in within a second of the sending happened before it."""
    buf = SignalBuffer(0.0)
    test = ResponseTest.begin(0.0, "battery", 0.0, [("charge", 1000.0)], meter_delay=1.0)
    device = _first_order(4.0, 0.5)

    def plant(t, cmds):
        kettle = 1000.0 if len(cmds) > 1 and cmds[1][0] < t <= cmds[1][0] + 0.5 else 0.0
        return device(t, cmds) + kettle

    _run(test, buf, plant)
    assert test.results[0]["dead_s"] >= 2.0 and test.results[0]["t90_s"] >= 3.0
