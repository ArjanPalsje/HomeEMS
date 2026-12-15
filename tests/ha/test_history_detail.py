"""The measured past per minute: the time-weighted mean and median of the control steps."""

from custom_components.homeems.runtime import _minute_medians, _wmedian


def test_weighted_median():
    assert _wmedian([1, 2, 3], [1, 1, 1]) == 2
    assert _wmedian([100, 5000], [55, 5]) == 100  # a short peak does not move it
    assert _wmedian([100, 5000], [5, 55]) == 5000


def test_minute_medians_leave_a_short_peak_out():
    samples = []
    for k in range(60):  # minute 0: 500 W from the grid, a 3-second kettle peak of 3 kW
        g = 3500.0 if k < 3 else 500.0
        samples.append((0, 1.0, g, 0.0, 200.0, 0.0))
    for k in range(5):  # minute 1: too little measured
        samples.append((1, 1.0, 400.0, 0.0, 0.0, 0.0))
    out, n = _minute_medians(samples)
    assert len(out) == 15 and out[1] is None and out[2] is None
    assert n[0] == 2 and n[1] == 1 and n[2] == 0  # the readings: the peak and back; one in minute 1
    grid, house, solar, bat, dev = out[0]
    assert grid == 500 and house == 700 and solar == 200 and bat == 0 and dev == 0
