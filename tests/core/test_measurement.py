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


def test_fused_channel_falls_back_to_fast_when_the_calibration_is_stale():
    """An accurate reading too old (or a fast buffer that no longer holds the moment it describes) must not hold the
    level: 2 kW accurate long ago, the fast meter now 6 kW -> 6 kW and quality "fast", not 2 kW."""
    slow = SignalBuffer(delay=2.0, max_age=None)
    fast = SignalBuffer(delay=0.0, max_age=5, keep=60)
    ch = FusedChannel(slow, fast, cal_max_age=120)
    fast.add(0, 2000)
    slow.add(2, 2000)
    assert ch.value(3) == 2000 and ch.quality(3) == "fused"
    for t in range(10, 400, 2):
        fast.add(t, 6000)
    assert ch.value(399) == 6000 and ch.quality(399) == "fast"
    # the fast buffer lost the calibration moment although the accurate reading is young enough
    slow2 = SignalBuffer(delay=100.0)
    fast2 = SignalBuffer(max_age=5, keep=30)
    ch2 = FusedChannel(slow2, fast2, cal_max_age=1000)
    for t in range(0, 300, 2):
        fast2.add(t, 2000 if t < 200 else 6000)
    slow2.add(290, 2000)  # describes t=190: long gone from the fast buffer
    assert ch2.value(299) == 6000 and ch2.quality(299) == "fast"
    # calibration again: the fused value
    slow2.add(298, 6100)  # describes 198 -> still gone; a fresh accurate value describing a kept moment:
    slow3 = SignalBuffer(delay=1.0, max_age=30)
    ch3 = FusedChannel(slow3, fast2, cal_max_age=1000)
    slow3.add(296, 6100)  # describes 295, fast read 6000 then
    assert ch3.value(299) == 6100 and ch3.quality(299) == "fused"
    # nothing fresh at all: quality none
    assert ch3.quality(2000) == "none"


def test_a_battery_that_swings_never_shows_more_than_it_can():
    def channel(limits):
        slow, fast = SignalBuffer(1.0), SignalBuffer(0.0)
        fast.add(0, 3500)  # charging
        fast.add(10, -3500)  # turned round; the slow meter (thought 1 s late) had it first
        slow.add(10.5, -3500)
        ch = FusedChannel(slow, fast)
        ch.limits = limits
        return ch

    assert channel((None, None)).value(11) == -10500  # what it was
    assert channel((-3500, 3500)).value(11) == -3500
    ch = channel((-3000, 3000))
    assert ch.value(11) == -3500  # a meter really reads more: that is what it does
    ch.fast.add(12, -2500)
    assert ch.value(12) == -3500


def test_the_limit_leaves_an_ordinary_change_alone():
    slow, fast = SignalBuffer(1.0), SignalBuffer(0.0)
    fast.add(0, -900)
    slow.add(5, -1000)
    fast.add(6, -1900)
    ch = FusedChannel(slow, fast)
    ch.limits = (-3500, 3500)
    assert ch.value(6) == -2000
