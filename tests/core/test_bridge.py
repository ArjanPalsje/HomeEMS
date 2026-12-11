"""A surplus load with the battery making up what the sun lacks, and the battery full again at the end."""

from custom_components.homeems.core.battery_control import MODE_AUTO, MODE_HOLD, BatteryInputs, decide
from custom_components.homeems.core.bridge import BAND_PCT, BRIDGING, IDLE, RECHARGING, BatteryBridge, BridgeInputs


def _day(solar_until_s: float, rest_kwh_at, cap=10.0, seconds=6 * 3600):
    """The panels give 700 W, the house uses 200 W, the heater 700 W; the battery starts full (100 %).
    Returns the heater's on-time, the lowest and the last state of charge."""
    br, soc, on_s, low = BatteryBridge(), 100.0, 0.0, 100.0
    for t in range(seconds):
        solar = 700.0 if t < solar_until_s else 0.0
        surplus = solar - 200.0  # without the heater
        run = br.step(BridgeInputs(float(t), soc, 100.0, cap, surplus, 700.0, 250.0, rest_kwh_at(t), 120.0))
        # the battery: supplies the shortfall while the heater runs, takes the surplus otherwise
        bat_w = -(700.0 - surplus) if run else max(0.0, surplus)
        soc = min(100.0, soc + bat_w / 1000 / 3600 / cap * 100)
        on_s += run
        low = min(low, soc)
    return on_s, low, soc, br


def test_the_heater_runs_and_the_battery_ends_full():
    # sunny all afternoon, plenty of sun still expected: the heater runs in turns, the battery dips a few percent
    on_s, low, soc, br = _day(6 * 3600, lambda t: 3.0 * (1 - t / (6 * 3600)) + 0.5, seconds=5 * 3600)
    assert on_s > 3600 and low >= 100 - BAND_PCT - 0.1
    # the sun sets after 5, 3 or 1 hours (the forecast knows): it lends only what the rest of the sun refills, so
    # the battery is full at the end every time; with too little sun left it lends nothing at all
    for hours, runs in ((5, True), (3, True), (1, False)):
        until = hours * 3600
        on_s, low, soc, br = _day(until, lambda t, u=until: max(0.0, 0.5 * (u - t) / 3600))
        assert soc >= 99.9 and br.state == IDLE and (on_s > 1800) == runs, (hours, on_s, soc)


def test_nothing_is_lent_when_the_sun_cannot_refill_it():
    br = BatteryBridge()
    for t in range(300):
        assert not br.step(BridgeInputs(float(t), 100.0, 100.0, 10.0, 500.0, 700.0, 250.0, 0.2, 120.0))
    assert br.state == IDLE
    # not full: wait
    for t in range(300):
        assert not br.step(BridgeInputs(float(t), 95.0, 100.0, 10.0, 500.0, 700.0, 250.0, 5.0, 120.0))
    # too far short (only 300 W surplus for a 700 W heater with 250 W help): wait
    for t in range(300):
        assert not br.step(BridgeInputs(float(t), 100.0, 100.0, 10.0, 300.0, 700.0, 250.0, 5.0, 120.0))
    # within reach: starts after the delay
    assert not br.step(BridgeInputs(0.0, 100.0, 100.0, 10.0, 500.0, 700.0, 250.0, 5.0, 120.0))
    assert br.step(BridgeInputs(130.0, 100.0, 100.0, 10.0, 500.0, 700.0, 250.0, 5.0, 120.0))
    assert br.state == BRIDGING and br.help_w == 200.0
    # a cloud: stops after the delay, the battery not full any more -> waits for it to fill
    assert br.step(BridgeInputs(200.0, 99.0, 100.0, 10.0, 0.0, 700.0, 250.0, 5.0, 120.0))
    assert not br.step(BridgeInputs(330.0, 99.0, 100.0, 10.0, 0.0, 700.0, 250.0, 5.0, 120.0))
    assert br.state == RECHARGING


def test_the_battery_may_discharge_for_it_whatever_the_plan():
    base = dict(soc=100.0, min_soc=10.0, max_soc=100.0, max_charge_w=2000.0, max_discharge_w=2000.0)
    d = decide(BatteryInputs(MODE_AUTO, plan_valid=True, plan_action="charge_solar", **base))
    assert d.max_discharge_w == 0  # storing solar: no discharging
    d = decide(BatteryInputs(MODE_AUTO, plan_valid=True, plan_action="charge_solar", bridge_w=300.0, **base))
    assert d.max_discharge_w == 300.0 and d.details.get("bridge")
    # a manual hold stays a hold
    assert decide(BatteryInputs(MODE_HOLD, bridge_w=300.0, **base)).max_discharge_w == 0


def test_grid_charging_takes_only_the_planned_grid_part_plus_real_sun():
    base = dict(soc=80.0, min_soc=10.0, max_soc=100.0, max_charge_w=2000.0, max_discharge_w=2000.0, plan_valid=True,
                plan_action="charge_grid", plan_battery_w=960.0, grid_headroom_w=5000.0, plan_grid_charge_w=321.0)
    # the plan counted on 640 W of sun; the meter sees none (house 514 W, battery at 960 W -> grid 1474 W)
    assert decide(BatteryInputs(MODE_AUTO, surplus_w=960.0 - 1474.0, **base)).setpoint_w == 321.0
    # the sun is really there: grid part plus the real surplus
    assert decide(BatteryInputs(MODE_AUTO, surplus_w=700.0, **base)).setpoint_w == 1021.0
    # nothing measured: the planned power as before
    assert decide(BatteryInputs(MODE_AUTO, **base)).setpoint_w == 960.0
