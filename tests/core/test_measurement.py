from core.measurement import FusedChannel, PeakHold, SignalBuffer, aligned


def test_buffer_delay_and_mean():
    b = SignalBuffer(delay=2.0)
    b.add(10, 100)
    b.add(20, 200)
    assert b.at(9) == 100  # received at 11 -> describes 9
    assert b.at(17) == 100  # received at 19 still old value
    assert b.at(18) == 200
    assert abs(b.mean(10, 30) - 150) < 1e-9
    assert b.max(12, 25) == 200


def test_fused_channel_follows_fast_steps_with_accurate_level():
    slow = SignalBuffer(delay=5.0, max_age=30)
    fast = SignalBuffer(delay=0.0, max_age=5)
    ch = FusedChannel(slow, fast)
    # fast meter reads 10 % low (uncalibrated), slow meter is correct
    for t in range(0, 20):
        fast.add(t, 900)
    slow.add(10, 1000)  # describes t=5
    assert ch.value(19) == 1000
    # a 2 kW step at t=20: fast sees it now, slow only later
    fast.add(20, 2700)  # true 3000 W, fast reads 0.9x
    assert abs(ch.value(20) - 2800) < 1e-9  # 1000 + (2700 - 900)
    # once the slow meter reports the new level, the estimate is accurate again
    fast.add(26, 2700)
    slow.add(26, 3000)  # describes 21
    assert ch.value(26) == 3000


def test_fused_channel_without_fast_meter():
    slow = SignalBuffer(max_age=10)
    slow.add(0, 500)
    ch = FusedChannel(slow)
    assert ch.value(5) == 500
    assert ch.fresh(5) and not ch.fresh(11)


def test_peak_hold_window():
    p = PeakHold(window=60)
    p.add(0, 5)
    p.add(10, 15)
    p.add(20, 5)
    assert p.value(30) == 15
    assert p.value(69) == 15  # value 15 was active until t=20, within 60 s of 69
    assert p.value(81) == 5


def test_aligned_reads_same_moment():
    a = SignalBuffer(delay=1.0)
    b = SignalBuffer(delay=4.0)
    for t in range(0, 11):
        a.add(t, t)
        b.add(t, t * 10)
    moment, values = aligned({"a": a, "b": b}, 10)
    assert moment == 6
    assert values == {"a": 7, "b": 100}
