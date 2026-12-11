"""Sensor checks (sign, unit, speed) and the battery's health over months."""

from custom_components.homeems.core.battery_health import BatteryHealth
from custom_components.homeems.core.sensor_check import (
    BatterySignCheck, ChargerCheck, GridResponseCheck, SetpointCheck,
)

DAY = 86400.0


def _grid_run(gain: float, delay_s: int, steps: int = 4) -> GridResponseCheck:
    """The battery steps between 0 and 1500 W every 200 s on a fixed power; the meter shows gain x it after delay_s."""
    c = GridResponseCheck()
    hist = []
    for t in range(steps * 2 * 200 + 100):
        bat = 1500.0 if (t // 200) % 2 else 0.0
        hist.append(bat)
        seen = hist[t - delay_s] if t >= delay_s else 0.0
        c.observe(1000.0 + t, bat, 400.0 + gain * seen, True)
    return c


def test_grid_check_verdicts():
    code, det = _grid_run(1.0, 2).verdict()
    assert code == "ok" and det["delay_s"] == 5
    assert _grid_run(-1.0, 2).verdict()[0] == "grid_sign"
    assert _grid_run(0.33, 2).verdict()[0] == "grid_part"  # one phase of three
    assert _grid_run(0.001, 2).verdict()[0] == "grid_blind"  # kW shown as W
    assert _grid_run(1000.0, 2).verdict()[0] == "grid_scale"
    assert _grid_run(1.0, 50).verdict()[0] == "grid_slow"
    assert _grid_run(1.0, 75).verdict()[0] == "grid_slow"
    assert _grid_run(0.33, 50).verdict()[0] != "ok"
    assert _grid_run(1.0, 2, steps=1).verdict()[0] is None  # not enough steps yet


def test_grid_check_ignores_the_control_loop_and_restores():
    c = GridResponseCheck()
    for t in range(2000):  # the loop holds the grid at zero whatever the battery does: no evidence
        c.observe(float(t), 1500.0 if (t // 200) % 2 else 0.0, 0.0, False)
    assert c.verdict()[0] is None and c.steps == 0
    d = _grid_run(1.0, 2)
    r = GridResponseCheck()
    r.restore(d.to_dict())
    assert r.verdict() == d.verdict()


def _soc_run(sign: float, unit: float, cap_kwh: float = 10.0) -> BatterySignCheck:
    """Charging at 2 kW: a percent of 10 kWh every 180 s; the sensor shows sign x unit x the power."""
    c = BatterySignCheck()
    soc = 30.0
    for t in range(1, 2000):
        if t % 180 == 0:
            soc += 1
        c.observe(soc, sign * unit * 2000.0, 1.0)
    return c


def test_battery_sign_and_unit():
    assert _soc_run(1, 1).verdict(10.0)[0] == "ok"
    assert _soc_run(-1, 1).verdict(10.0)[0] == "battery_sign"
    assert _soc_run(1, 1000).verdict(10.0)[0] == "battery_unit"  # a sensor in mW, read as W
    assert BatterySignCheck().verdict(10.0)[0] is None
    r = BatterySignCheck()
    r.restore(_soc_run(-1, 1).to_dict())
    assert r.verdict(10.0)[0] == "battery_sign"


def _sp_run(sign: float, lag_s: int) -> SetpointCheck:
    c = SetpointCheck()
    hist = []
    for t in range(5 * 240):
        sp = 1000.0 if (t // 120) % 2 else 0.0
        hist.append(sp)
        bat = sign * (hist[t - lag_s] if t >= lag_s else 0.0)
        c.observe(float(t), sp, bat, True)
    return c


def test_setpoint_follows_the_right_way_and_fast_enough():
    code, det = _sp_run(1, 3).verdict()
    assert code == "ok" and det["delay_s"] <= 5
    assert _sp_run(-1, 3).verdict()[0] == "setpoint_sign"
    code, det = _sp_run(1, 40).verdict()
    assert code == "battery_slow" and det["delay_s"] >= 30


def test_charger_check():
    for power, want in ((3680.0, "ok"), (-3680.0, "charger_sign"), (3.68, "charger_unit"), (11040.0, "charger_scale")):
        c = ChargerCheck()
        for _ in range(1200):
            c.observe(power, 3680.0, 1.0)
        assert c.verdict()[0] == want, (power, c.verdict())
    c = ChargerCheck()
    for _ in range(1200):
        c.observe(0.0, 3680.0, 1.0)  # the car takes nothing: no verdict
    assert c.verdict()[0] is None


def test_battery_health_points_and_warning():
    h = BatteryHealth()
    t0 = 1_000_000.0
    assert h.add(t0, 0.1, 0.09, "power", 6)
    assert not h.add(t0 + 3600, 0.1, 0.09, "power", 7)  # one a day
    assert not h.add(t0 + DAY, 0.1, 0.09, "power", 6)  # nothing new
    assert abs(h.points[0][1] - 100 * (0.1 * 0.09) ** 0.5) < 1e-3
    for k in range(1, 30):  # the capacity drops 20 % over 120 days
        h.add(t0 + k * 4 * DAY, 0.1 * (1 - 0.2 * k / 29), 0.09 * (1 - 0.2 * k / 29), "power", 6 + k)
    s = h.summary(10.0)
    assert s["warn"] and s["health"] < 0.9 and s["trend_year"] < -0.3 and len(s["points"]) == 30
    # another meter starts over: its points are not compared with the old ones
    h.add(t0 + 200 * DAY, 0.1, 0.09, "plug", 100)
    s = h.summary()
    assert s["source"] == "plug" and len(s["points"]) == 1 and not s["warn"] and s["health"] == 1.0
    r = BatteryHealth()
    r.restore(h.to_dict())
    assert r.points == h.points


def test_steady_battery_gives_no_warning():
    h = BatteryHealth()
    for k in range(40):
        h.add(k * 3 * DAY, 0.1 + (k % 3) * 0.001, 0.09, "counter", k + 1)
    s = h.summary()
    assert not s["warn"] and 0.97 < s["health"] < 1.03 and abs(s["trend_year"]) < 0.05
