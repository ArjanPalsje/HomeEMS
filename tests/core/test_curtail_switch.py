"""Review point 39: an inverter on a switch at a negative export price, with and without a solar forecast."""

from core.curtail import FREE, HOLD_S, LIMIT, MIN_SWITCH_S, OFF, PROBE_AGAIN_S, START_S, CurtailInputs, SolarLimiter, SunProbe

EXPORT = -0.20  # per kWh
IMPORT = 0.25


def _ci(now, grid_w, solar_w=2300.0, surplus=None, room=False, use=500.0, ep=EXPORT, ip=IMPORT):
    return CurtailInputs(now, ip, ep, grid_w, solar_w, room, 4000.0, use_w=use, surplus_w=surplus)


def test_switch_without_forecast_goes_off_on_the_measured_export():
    """2300 W production, 1800 W export at -0.20: off on the measurement, though no forecast (was: kept on)."""
    lim = SolarLimiter()
    assert lim.switch(_ci(0, -1800.0))  # not at once: the export must hold for START_S
    assert not lim.switch(_ci(START_S + 1, -1800.0)) and lim.state == OFF and lim.reason == "export_negative"
    # off: no export to measure. Without a forecast the surplus measured before switching off holds for a while
    t = START_S + 1 + MIN_SWITCH_S
    assert not lim.switch(_ci(t, 500.0, solar_w=0.0)) and lim.limitation is None
    # then the evidence is too old: back on to measure, with the reason
    t2 = START_S + 1 + HOLD_S + 1
    assert lim.switch(_ci(t2, 500.0, solar_w=0.0)) and lim.limitation == "surplus_unknown" and lim.state == FREE


def test_switch_unknown_surplus_is_not_zero_but_a_zero_forecast_is():
    # a forecast of no surplus while off: on again (a known zero)
    lim = SolarLimiter()
    lim.switch(_ci(0, -1800.0))
    lim.switch(_ci(START_S + 1, -1800.0))
    assert not lim.on
    assert lim.switch(_ci(START_S + 1 + MIN_SWITCH_S, 500.0, solar_w=0.0, surplus=0.0))
    assert lim.limitation is None


def test_switch_hysteresis_near_break_even():
    # break-even: 500 W x 0.25 / 0.20 = 625 W of surplus. 700 W export is within the margin: stays on
    lim = SolarLimiter()
    for t in range(0, 100, 5):
        assert lim.switch(_ci(t, -700.0))
    # 1800 W: off; a forecast just under break-even (within the margin) keeps it off
    for t in range(100, 130, 5):
        lim.switch(_ci(t, -1800.0))
    assert not lim.on
    assert not lim.switch(_ci(130 + MIN_SWITCH_S, 500.0, solar_w=0.0, surplus=600.0))
    assert lim.switch(_ci(131 + MIN_SWITCH_S, 500.0, solar_w=0.0, surplus=400.0))


def test_switch_with_a_battery_that_takes_the_surplus_or_becomes_full():
    lim = SolarLimiter()
    for t in range(0, 60, 5):
        assert lim.switch(_ci(t, -1800.0, room=True))  # the battery can take it: on
    for t in range(60, 100, 5):
        lim.switch(_ci(t, -1800.0, room=False))  # full (or unavailable: no room): off on the measured export
    assert not lim.on


def test_switch_temporarily_lost_forecast_uses_the_measurement():
    lim = SolarLimiter()
    lim.switch(_ci(0, -1800.0, surplus=1800.0))
    lim.switch(_ci(START_S + 1, -1800.0, surplus=None))  # the forecast went away: the measurement decides
    assert not lim.on


def test_what_waits_for_sun_gets_to_see_it_for_its_time_and_again_later():
    probe = SunProbe()
    assert all(probe.step(t, {"car": 60.0}, False) for t in range(0, 300))  # nothing delivered yet: no time used
    seen = [probe.step(t, {"car": 60.0}, True) for t in range(300, 400)]
    assert 58 <= sum(seen) <= 62 and not seen[-1]  # it did not start
    assert probe.step(400, {"car": 60.0, "boiler": 120.0}, True)  # another one that waits
    assert not probe.step(401, {"car": 60.0}, False)
    assert probe.step(360 + PROBE_AGAIN_S + 5, {"car": 60.0}, False)
    assert not probe.step(5000, {}, True)  # nobody waits


def test_number_limiter_lets_go_for_what_waits_and_leaves_a_step_for_a_car():
    lim = SolarLimiter()
    lim.number(_ci(0, -1800.0))
    assert lim.number(_ci(START_S + 1, -1800.0)) is not None and lim.state == LIMIT
    i = _ci(START_S + 2, 0.0)
    i.awaited = True
    assert lim.number(i) is None and lim.state == FREE
    lim.number(_ci(100, -1800.0))
    was = lim.number(_ci(101 + START_S, -1800.0))
    i = _ci(200, 0.0)
    i.target_w = -300.0
    assert lim.number(i) == was + 150  # nothing delivered, while the car has to see 300 W
    i = _ci(210, -300.0)
    i.target_w = -300.0
    assert lim.number(i) == was + 150


def test_number_limiter_without_forecast_follows_the_grid():
    """The numeric limiter needs no forecast (unchanged): it limits on the measured export."""
    lim = SolarLimiter()
    assert lim.number(_ci(0, -1800.0)) is None
    limit = lim.number(_ci(START_S + 1, -1800.0))
    assert limit is not None and limit < 2300.0
