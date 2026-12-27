"""The measured past per minute: the time-weighted mean and median of the control steps."""

from custom_components.homeems.parts.common import _minute_medians, _wmedian, house_rows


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


def test_house_rows_keep_grid_hours_without_solar():
    """A solar sensor with a shorter history (or unavailable at night) must not drop the hours the grid measured."""
    stats = {"grid": {0: 500.0, 3600: 300.0, 7200: -200.0}, "pv": {7200: 900.0}, "bat": {3600: 100.0}}
    assert house_rows("grid", ["grid", "pv"], ["bat"], stats) == [(0, 500.0), (3600, 200.0), (7200, 700.0)]
    # an inverted grid meter is subtracted, but still decides which hours count
    inv = {"grid": {0: -500.0}}
    assert house_rows("grid", [], ["grid"], inv) == [(0, 500.0)]
    assert house_rows("grid", ["pv"], [], {"pv": {0: 1.0}}) == []
