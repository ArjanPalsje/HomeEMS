import itertools
import random

import pytest

from core.battery_control import (
    MODE_AUTO, MODE_CHARGE, MODE_HOLD, MODE_OFF, MODE_ZERO_GRID, BatteryInputs, ChargeCostLedger, PIConfig,
    ZeroGridController, decide,
)
from core.battery_plan import BatterySpec, optimise
from core.timeline import Slot

H = 3600.0


def slots_from(prices, load=500.0, solar=None, export=None, fixed=0.0):
    out = []
    for i, p in enumerate(prices):
        out.append(Slot(i * H, (i + 1) * H, p, export[i] if export else 0.0, load_w=load, fixed_load_w=fixed,
                        solar_w=solar[i] if solar else 0.0))
    return out


def spec(**kw):
    base = dict(capacity_kwh=5.0, soc=0.0, min_soc=0, max_soc=100, max_charge_w=2000, max_discharge_w=2000,
                charge_efficiency=1.0, discharge_efficiency=((0, 1.0),), terminal_factor=0.0, energy_step_kwh=0.1)
    base.update(kw)
    return BatterySpec(**base)


def test_arbitrage_charges_cheap_and_discharges_expensive():
    prices = [0.10, 0.10, 0.40, 0.40]
    plan = optimise(slots_from(prices, load=2000), spec(), 10000, 10000)
    assert plan.valid
    acts = [d.action for d in plan.dispatch]
    assert acts[:2] == ["charge_grid", "charge_grid"]
    assert acts[2:] == ["discharge", "discharge"]
    # 2 kWh needed per expensive hour; the battery covers both
    assert abs(plan.dispatch[2].grid_w) < 1 and abs(plan.dispatch[3].grid_w) < 1
    assert plan.cost < plan.cost_without_battery
    assert abs(plan.saving - (4 * 0.40 - 4 * 0.10)) < 0.01


def test_no_arbitrage_when_losses_eat_the_spread():
    prices = [0.30, 0.31]
    plan = optimise(slots_from(prices), spec(charge_efficiency=0.9, discharge_efficiency=((0, 0.9),)), 10000, 10000)
    assert all(d.grid_charge_w < 1 for d in plan.dispatch)


def test_battery_never_supplies_protected_load_or_exports():
    prices = [0.40, 0.40]
    plan = optimise(slots_from(prices, load=300, fixed=3000), spec(soc=100), 10000, 10000)
    for d in plan.dispatch:
        assert d.battery_w >= -300 - 1e-6  # only the normal load
        assert d.grid_w >= 3000 - 1e-6


def test_solar_surplus_is_stored_for_the_evening():
    prices = [0.25, 0.25, 0.40]
    plan = optimise(slots_from(prices, load=500, solar=[2500, 2500, 0], export=[0.05, 0.05, 0.05]), spec(), 10000, 10000)
    assert "charge_solar" in [d.action for d in plan.dispatch[:2]]
    assert plan.dispatch[2].action == "discharge" and abs(plan.dispatch[2].grid_w) < 1
    assert all(d.grid_charge_w < 1 for d in plan.dispatch)


def test_grid_charge_respects_connection_limit():
    prices = [0.05, 0.50]
    plan = optimise(slots_from(prices, load=2500), spec(max_charge_w=3000), 4000, 4000)
    assert plan.dispatch[0].grid_w <= 4000 + 1e-6


def test_no_grid_charge_when_disallowed():
    plan = optimise(slots_from([0.1, 0.5]), spec(allow_grid_charge=False), 10000, 10000)
    assert all(d.grid_charge_w < 1 for d in plan.dispatch)


def test_pi_converges_to_zero_grid_and_respects_limits():
    pi = ZeroGridController(PIConfig(kp=0.7, ki=0.09, max_step_w_per_s=1200, settle_s=0))
    house = 800.0
    setpoint = 0.0
    for t in range(1, 200):
        grid = house + setpoint  # battery + = charge adds to grid
        setpoint = pi.step(float(t), grid, setpoint, 3000, 3000)
    assert abs(house + setpoint) < 5
    # empty battery: no discharge allowed -> setpoint 0, integral not wound up
    for t in range(200, 210):
        setpoint = pi.step(float(t), house + setpoint, setpoint, 3000, 0)
    assert setpoint == 0.0
    assert pi.state.integral == 0.0


def test_pi_settling_freezes_integral_after_big_step():
    pi = ZeroGridController(PIConfig(kp=0.5, ki=0.5, settle_s=5, settle_step_w=100, max_step_w_per_s=5000))
    pi.reset(0.0, 0.0)
    pi.state.settle_until = 0.0
    out1 = pi.step(1.0, 2000, 0, 3000, 3000)
    assert out1 < -100  # big step -> settling starts
    integral_after = pi.state.integral
    pi.step(2.0, 2000, out1, 3000, 3000)  # meter has not seen the step yet
    assert pi.state.integral == integral_after


def test_decide_modes():
    base = dict(soc=50, min_soc=10, max_soc=100, max_charge_w=3000, max_discharge_w=3000, grid_headroom_w=2000)
    assert decide(BatteryInputs(MODE_OFF, **base)).kind == "off"
    d = decide(BatteryInputs(MODE_CHARGE, **base))
    assert d.kind == "fixed" and d.setpoint_w == 2000
    assert decide(BatteryInputs(MODE_HOLD, **base)).max_discharge_w == 0
    d = decide(BatteryInputs(MODE_AUTO, plan_valid=True, plan_action="discharge", **base))
    assert d.kind == "pi" and d.max_discharge_w == 3000
    d = decide(BatteryInputs(MODE_AUTO, plan_valid=True, plan_action="hold", **base))
    assert d.max_discharge_w == 0
    d = decide(BatteryInputs(MODE_AUTO, plan_valid=True, plan_action="charge_grid", plan_battery_w=2500, **base))
    assert d.kind == "fixed" and d.setpoint_w == 2000  # limited by headroom
    # economic gate: price 0.20 below stored cost 0.20/0.9 blocks only without a plan or in zero-grid mode
    gate = dict(current_import_price=0.20, avg_charge_cost=0.20, **base)
    d = decide(BatteryInputs(MODE_AUTO, plan_valid=False, **gate))
    assert d.max_discharge_w == 0 and d.reason == "economic_hold"
    d = decide(BatteryInputs(MODE_ZERO_GRID, **gate))
    assert d.max_discharge_w == 0 and d.reason == "economic_hold"
    # a planned discharge goes ahead: the plan already compared it with refilling later
    d = decide(BatteryInputs(MODE_AUTO, plan_valid=True, plan_action="discharge", **gate))
    assert d.max_discharge_w == 3000 and d.reason == "plan_discharge"
    d = decide(BatteryInputs(MODE_AUTO, plan_valid=True, plan_action="discharge", protected_load_w=3500, **base))
    assert d.target_w == 3500


def test_charge_cost_ledger():
    led = ChargeCostLedger()
    led.charge(2, 0.10)
    led.charge(2, 0.30)
    assert abs(led.average - 0.20) < 1e-9
    led.discharge(1)
    assert abs(led.average - 0.20) < 1e-9 and abs(led.energy_kwh - 3) < 1e-9
    led.sync(1.5)
    assert abs(led.average - 0.20) < 1e-9


def test_the_ledger_follows_the_battery():
    """What charging loses leaves the ledger: it never holds more than the battery, and the price stays right."""
    led, cap, soc, lost = ChargeCostLedger(), 7.0, 0.0, 0.0
    for price in (0.30, 0.30, 0.15, 0.15):  # days: full at this price, empty again
        for k in range(700):
            led.charge(0.01 / 0.9, price)
            soc += 0.01
            lost += led.follow(round(soc / cap * 100) / 100 * cap, cap)
        assert abs(led.energy_kwh - cap) <= 0.03 * cap and abs(led.average - price) < 0.01
        for k in range(700):
            led.discharge(0.01 * 0.9)
            soc -= 0.01
            lost += led.follow(round(soc / cap * 100) / 100 * cap, cap)
        assert led.energy_kwh <= 0.03 * cap
    # booked as lost: the tenth of the charge; giving back too little finds the ledger empty with the battery
    assert -1.5 < lost < -0.9
    led = ChargeCostLedger(23.8, 5.2)  # grown for weeks by an older version
    assert led.follow(3.85, 7.0) == 0.0 and abs(led.energy_kwh - 3.85) < 1e-9 and abs(led.average - 5.2 / 23.8) < 1e-9
    led = ChargeCostLedger()
    assert led.follow(3.5, 7.0) == 0.0 and led.average is None  # stored before HomeEMS: at what price is not known


def test_expected_roundtrip():
    from core.timeline import expected_roundtrip

    cc, dc = [(500, 0.8), (3000, 0.95)], [(500, 0.85), (3000, 0.95)]
    assert abs(expected_roundtrip(cc, dc, [3000, 3000, 0, 20, -3000, -3000]) - 0.95 * 0.95) < 1e-9
    assert abs(expected_roundtrip(cc, dc, [3000, 3000] + [-500] * 8) - 0.95 * 0.85) < 1e-9
    assert expected_roundtrip(cc, dc, [3000, 3000]) is None and expected_roundtrip(cc, dc, []) is None


def test_trading_sells_when_house_needs_little():
    # full battery, low house load, a high export price now and nothing expensive later: sell
    prices = [0.40, 0.20, 0.20]
    export = [0.30, 0.05, 0.05]
    plan = optimise(slots_from(prices, load=200, export=export), spec(soc=100, allow_export=True), 10000, 10000)
    assert plan.dispatch[0].action == "export"
    assert plan.dispatch[0].grid_w < -1500  # sells well beyond the 200 W house load
    without = optimise(slots_from(prices, load=200, export=export), spec(soc=100), 10000, 10000)
    assert all(d.grid_w >= -1e-6 for d in without.dispatch)  # trading off: never to the grid
    assert plan.cost < without.cost


def test_trading_never_sells_at_negative_export_price():
    prices = [0.40, 0.40]
    plan = optimise(slots_from(prices, load=200, export=[-0.05, -0.02]), spec(soc=100, allow_export=True), 10000, 10000)
    assert all(d.grid_w >= -1e-6 for d in plan.dispatch)
    assert all(d.action != "export" for d in plan.dispatch)


def test_negative_export_price_stores_solar_instead_of_exporting():
    # surplus at a negative export price: fill the battery rather than pay to deliver
    prices = [0.10, 0.10, 0.10]
    plan = optimise(slots_from(prices, load=500, solar=[2500, 2500, 0], export=[-0.05, -0.05, 0.0]),
                    spec(soc=0), 10000, 10000)
    assert plan.dispatch[0].action == "charge_solar" and plan.dispatch[0].grid_w > -1


def test_decide_export():
    base = dict(soc=80, min_soc=10, max_soc=100, max_charge_w=3000, max_discharge_w=2500, grid_headroom_w=2000)
    d = decide(BatteryInputs(MODE_AUTO, plan_valid=True, plan_action="export", plan_battery_w=-3000,
                             current_export_price=0.25, **base))
    assert d.kind == "fixed" and d.setpoint_w == -2500 and d.reason == "plan_export"
    d = decide(BatteryInputs(MODE_AUTO, plan_valid=True, plan_action="export", plan_battery_w=-3000,
                             current_export_price=-0.01, **base))
    assert d.kind == "pi" and d.reason == "export_price_negative"  # cover the house only, no delivery
    d = decide(BatteryInputs(MODE_AUTO, plan_valid=True, plan_action="export", plan_battery_w=-3000,
                             current_export_price=0.25, **dict(base, soc=10)))
    assert d.kind == "pi"  # empty: nothing to sell
    d = decide(BatteryInputs(MODE_AUTO, plan_valid=True, plan_action="export", plan_battery_w=-3000,
                             current_export_price=0.25, trading=False, **base))
    assert d.kind == "pi" and d.reason == "plan_discharge"  # trading turned off since the plan: no sale


def test_trading_keeps_the_reserve():
    prices = [0.40, 0.20, 0.20]
    export = [0.30, 0.05, 0.05]
    plan = optimise(slots_from(prices, load=200, export=export),
                    spec(soc=100, allow_export=True, trade_reserve_soc=60), 10000, 10000)
    assert plan.dispatch[0].action == "export"
    assert plan.dispatch[0].soc >= 60 - 0.5  # selling stops at the reserve
    # below the reserve the battery only covers the house, nothing goes to the grid
    assert all(d.grid_w >= -1 for d in plan.dispatch if d.soc < 60 - 0.5)


def test_trading_minimum_margin_and_export_limit():
    prices = [0.40, 0.20, 0.20]
    export = [0.30, 0.05, 0.05]
    greedy = optimise(slots_from(prices, load=200, export=export),
                      spec(soc=100, allow_export=True, trade_min_margin=1.0), 10000, 10000)
    assert all(d.action != "export" for d in greedy.dispatch)  # a margin this high is never earned
    capped = optimise(slots_from(prices, load=200, export=export),
                      spec(soc=100, allow_export=True, trade_max_export_w=800), 10000, 10000)
    assert capped.dispatch[0].action == "export"
    assert all(d.grid_w >= -800 - 1 for d in capped.dispatch)


def test_decide_export_stops_at_the_reserve():
    base = dict(min_soc=10, max_soc=100, max_charge_w=3000, max_discharge_w=2500, grid_headroom_w=2000,
                plan_valid=True, plan_action="export", plan_battery_w=-2000, current_export_price=0.25,
                trade_reserve_soc=40)
    assert decide(BatteryInputs(MODE_AUTO, soc=60, **base)).reason == "plan_export"
    d = decide(BatteryInputs(MODE_AUTO, soc=40, **base))
    assert d.kind == "pi" and d.reason == "trade_reserve"


def test_trading_reserve_is_a_buffer_on_top_of_the_house():
    # 10 kWh full; a high export price now; then 5 h of 1 kW house use at a lower import price; then cheap charging.
    # The house's 5 kWh + the 20 % buffer stay in the battery: at most 3 kWh is sold.
    prices = [0.40] + [0.45] * 5 + [0.10] * 2
    export = [0.30] + [0.05] * 7  # sale beats the cheap refill (0.10) but not the house price (0.45)
    load = [0.0] + [1000.0] * 5 + [0.0] * 2
    slots = [Slot(i * H, (i + 1) * H, p, export[i], load_w=load[i], fixed_load_w=0.0, solar_w=0.0) for i, p in enumerate(prices)]
    plan = optimise(slots, spec(capacity_kwh=10.0, soc=100, max_discharge_w=10000, allow_export=True,
                                trade_reserve_soc=20), 10000, 10000)
    assert plan.dispatch[0].action == "export"
    assert plan.dispatch[0].soc == pytest.approx(70, abs=1.5)  # 3 kWh sold
    assert all(d.grid_w <= 1 for d in plan.dispatch[1:6])  # the house is covered by the battery
    assert min(d.soc for d in plan.dispatch[:6]) >= 20 - 1


def test_buffer_holds_after_an_earlier_sale():
    # already sold before this plan: the house may not use the last 20 % until the battery is charged again
    slots = [Slot(i * H, (i + 1) * H, 0.45, 0.05, load_w=1000.0, fixed_load_w=0.0, solar_w=0.0) for i in range(4)]
    plan = optimise(slots, spec(capacity_kwh=10.0, soc=30, allow_export=True, trade_reserve_soc=20,
                                sold_since_charge=True), 10000, 10000)
    assert min(d.soc for d in plan.dispatch) >= 20 - 0.5


def test_decide_keeps_the_buffer_after_a_sale():
    base = dict(min_soc=10, max_soc=100, max_charge_w=3000, max_discharge_w=2500, grid_headroom_w=2000,
                plan_valid=True, plan_action="discharge", plan_battery_w=-800, keep_reserve_soc=30)
    d = decide(BatteryInputs(MODE_AUTO, soc=29, **base))
    assert d.reason == "trade_buffer" and d.max_discharge_w == 0
    assert decide(BatteryInputs(MODE_AUTO, soc=50, **base)).reason == "plan_discharge"
    d = decide(BatteryInputs(MODE_ZERO_GRID, soc=29, **base))
    assert d.reason == "trade_buffer" and d.max_discharge_w == 0
    # without a sale the house may use the battery down to the minimum
    assert decide(BatteryInputs(MODE_AUTO, soc=29, **{**base, "keep_reserve_soc": 0})).reason == "plan_discharge"


def test_short_battery_covers_the_peak_with_a_power_dependent_efficiency():
    """Too little energy for the whole evening: the most expensive hours are covered in full, the grid fills the
    cheapest. With trading on, covering the house exactly must not count as selling a few watts."""
    prices = [0.56, 0.56, 0.50, 0.45, 0.40]
    s = spec(capacity_kwh=3.0, soc=100, max_discharge_w=3500, discharge_efficiency=((700, 0.82), (3500, 0.87)),
             allow_export=True, trade_reserve_soc=20, trade_min_margin=0.02, energy_step_kwh=0.0)
    plan = optimise(slots_from(prices, load=1000, export=[0.3] * 5), s, 10000, 10000)
    grid = [round(d.grid_w) for d in plan.dispatch]
    assert grid[0] == 0 and grid[1] == 0, grid
    assert grid[-1] > 0
    assert all(g >= -1 for g in grid)


def test_charges_slower_when_that_loses_less():
    # charging at full power loses so much that it does not pay; spread over the cheap hours at a lower
    # power it does: the plan charges at that lower power
    prices = [0.20] * 4 + [0.40] * 4
    curve = ((500, 0.97), (1500, 0.95), (3000, 0.70))
    s = spec(capacity_kwh=3.0, soc=0, max_charge_w=3000, max_discharge_w=3000, charge_efficiency=curve,
             discharge_efficiency=((0, 0.97),))
    plan = optimise(slots_from(prices, load=800.0), s, 10000, 10000)
    charging = [d.battery_w for d in plan.dispatch[:4] if d.battery_w > 25]
    assert charging and max(charging) < 2000
    stored = sum(d.battery_w * 0.95 for d in plan.dispatch[:4] if d.battery_w > 25) / 1000
    assert stored > 1.5


def test_plan_never_exceeds_the_battery_power_whatever_the_efficiency_curve():
    """A rugged learned curve (very low at one power) must not turn into more power than the battery takes."""
    import random

    random.seed(3)
    prices = [random.uniform(0.05, 0.40) for _ in range(24)]
    rugged = [(200, 0.30), (1000, 0.95), (2000, 0.40), (3300, 0.97)]
    plan = optimise(slots_from(prices, load=400), spec(capacity_kwh=10, soc=20, max_charge_w=3300, max_discharge_w=3300,
                                                        charge_efficiency=rugged, discharge_efficiency=rugged,
                                                        energy_step_kwh=0.05), 17000, 17000)
    assert plan.valid
    assert all(-3300 - 1e-6 <= d.battery_w <= 3300 + 1e-6 for d in plan.dispatch)


def test_an_empty_battery_does_not_jump_to_the_trading_reserve_in_one_slot():
    """Below the trading reserve, 'up to the reserve' is no end point when it is more than one slot can charge."""
    prices = [0.30] * 4 + [0.05] * 4 + [0.40] * 8
    exports = [p - 0.02 for p in prices]
    quarters = [Slot(i * 900, (i + 1) * 900, p, exports[i], load_w=250) for i, p in enumerate(prices)]
    plan = optimise(quarters,
                    spec(capacity_kwh=7, soc=0, max_charge_w=3344, max_discharge_w=3344, allow_export=True,
                         trade_reserve_soc=20, trade_min_margin=0.1), 17000, 17000)
    assert all(d.battery_w <= 3344 + 1e-6 for d in plan.dispatch)
    socs = [0.0] + [d.soc for d in plan.dispatch]
    assert all(b - a <= 3344 * 0.25 / 1000 / 7 * 100 + 1e-6 for a, b in zip(socs, socs[1:]))


def test_plan_economic_gate_follows_the_stored_cost():
    """With the gate on the plan shows no discharge the control would refuse: evening prices below what the stored
    energy cost (bought at 0.315, round trip 0.79 → 0.399 per kWh back) stay unused until the cheap night charge;
    after it the cheaper energy covers the next evening."""
    eve, night = [0.38, 0.385, 0.37], [0.26, 0.26]
    prices = eve + night + eve
    sl = slots_from(prices, load=900)
    for x in sl[5:]:
        x.load_w = 2500  # a busy second evening: worth charging for at night
    gate = dict(soc=45, capacity_kwh=7.0, max_charge_w=3500, max_discharge_w=3500, charge_efficiency=0.89,
                discharge_efficiency=((0, 0.89),), energy_step_kwh=0.05, terminal_factor=0.0)
    free = optimise(sl, spec(**gate), 10000, 10000)
    assert [d.action for d in free.dispatch[:3]] == ["discharge"] * 3  # the plain plan uses it tonight
    stored = 7.0 * 0.45
    plan = optimise(sl, spec(**gate, gate_energy_kwh=stored, gate_cost=stored * 0.315, gate_roundtrip=0.79), 10000, 10000)
    assert all(d.battery_w > -1 for d in plan.dispatch[:3]) and plan.dispatch[0].action == "hold"
    assert any(d.action == "charge_grid" for d in plan.dispatch[3:5])
    assert any(d.action == "discharge" for d in plan.dispatch[5:])  # after the charge the average is low enough
    # cheap stored energy: no gate effect
    cheap = optimise(sl, spec(**gate, gate_energy_kwh=stored, gate_cost=stored * 0.20, gate_roundtrip=0.79), 10000, 10000)
    assert [d.action for d in cheap.dispatch[:3]] == ["discharge"] * 3


def test_care_mode_keeps_the_band_unless_it_pays():
    """Battery Care Mode: a tiny spread is not worth sitting above 80 % for hours; a big one is."""
    sl = slots_from([0.30] * 2 + [0.315] * 6 + [0.31] * 3, load=500)
    for x in sl[2:8]:
        x.load_w = 0.0  # nobody home during the day
    for x in sl[8:]:
        x.load_w = 2000  # the evening needs the whole battery (3 x 2 kWh)
    base = dict(soc=50, wear_cost=0.0)
    plain = optimise(sl, spec(**base), 10000, 10000)
    assert max(d.soc for d in plain.dispatch) > 95  # without care: fill up for a cent
    cared = optimise(sl, spec(**base, care_min_soc=20, care_max_soc=80), 10000, 10000)
    assert max(d.soc for d in cared.dispatch) <= 80 + 1e-6
    assert all(d.care_lo == 20 and d.care_hi == 80 for d in cared.dispatch)
    big = slots_from([0.10] * 2 + [0.40] * 3, load=2000)
    cared = optimise(big, spec(soc=50, care_min_soc=20, care_max_soc=80), 10000, 10000)
    assert max(d.soc for d in cared.dispatch) > 95  # 30 cents a kWh: worth leaving the band
    assert min(d.soc for d in cared.dispatch) < 5


def test_care_mode_opens_up_for_a_sunny_day():
    from core.battery_plan import care_bands

    # night, then a day whose surplus (5 h x 3 kW = 15 kWh) clearly fills 5 kWh, then the evening
    night, day, eve = [0.0] * 6, [3500.0] * 5, [0.0] * 4
    sl = slots_from([0.30] * 15, load=500, solar=night + day + eve, export=[0.05] * 15)
    bands = care_bands(sl, spec(soc=50, care_min_soc=20, care_max_soc=80), 1.0)
    assert all(b == (0, 80) for b in bands[:6])  # the night before: down to the minimum
    assert all(b == (0, 100) for b in bands[6:11])  # the sun fills it to the top
    assert all(b == (20, 80) for b in bands[11:])  # after it: the band again (no sunny day follows)
    # a grey day (1 kWh of surplus) opens nothing
    grey = slots_from([0.30] * 15, load=500, solar=night + [700.0] * 5 + eve)
    assert all(b == (20, 80) for b in care_bands(grey, spec(soc=50, care_min_soc=20, care_max_soc=80), 1.0))
    assert care_bands(sl, spec(soc=50), 1.0) is None


def test_care_mode_in_the_control():
    base = dict(soc=20, min_soc=10, max_soc=100, max_charge_w=3000, max_discharge_w=3000, grid_headroom_w=2000,
                care_min_soc=20, care_max_soc=80)
    d = decide(BatteryInputs(MODE_AUTO, plan_valid=True, plan_action="discharge", plan_soc=19.5, **base))
    assert d.max_discharge_w == 0 and d.reason == "care_floor"
    d = decide(BatteryInputs(MODE_AUTO, plan_valid=True, plan_action="discharge", plan_soc=12, **base))
    assert d.max_discharge_w == 3000  # the plan means to go lower: it pays
    full = {**base, "soc": 80}
    d = decide(BatteryInputs(MODE_AUTO, plan_valid=True, plan_action="hold", plan_soc=80, **full))
    assert d.max_charge_w == 0 and d.reason == "care_full"
    d = decide(BatteryInputs(MODE_AUTO, plan_valid=True, plan_action="charge_solar", plan_soc=90, **full))
    assert d.max_charge_w == 3000  # the sun fills it: allowed
    d = decide(BatteryInputs(MODE_ZERO_GRID, **base))
    assert d.max_discharge_w == 0 and d.reason == "care_floor"


def _run_step(fast_step_w: float) -> list[float]:
    """A 2000 W load switches on; the battery follows its setpoint 1 s later. Grid power per second."""
    pi = ZeroGridController(PIConfig(kp=0.7, ki=0.09, max_step_w_per_s=1200, settle_s=2, fast_step_w=fast_step_w,
                                     fast_hold_s=1.5))
    setpoint, actual, grid = 0.0, 0.0, []
    for t in range(1, 40):
        house = 2400.0 if t >= 5 else 400.0
        g = house + actual
        grid.append(g)
        new = pi.step(float(t), g, setpoint, 3000, 3000)
        actual, setpoint = setpoint, new  # one second of reaction time
    return grid


def test_pi_fast_step_answers_a_jump_at_once():
    slow, fast = _run_step(0), _run_step(300)
    # without a fast step the rate limit and the integral take seconds; with it the jump is gone after the reaction time
    assert abs(fast[6]) < 50 and abs(slow[6]) > 500
    # and it stays at zero: no overshoot, no oscillation
    assert max(abs(g) for g in fast[6:]) < 50
    assert sum(abs(g) for g in fast[4:20]) < sum(abs(g) for g in slow[4:20]) / 2


def test_pi_fast_step_holds_while_the_battery_reacts():
    pi = ZeroGridController(PIConfig(fast_step_w=300, fast_hold_s=2, settle_s=0))
    assert pi.step(1.0, 1000, 0, 3000, 3000) == -1000 and pi.fast
    # the meter does not show the answer yet: no second correction on top, also past the reaction time
    assert pi.step(2.0, 1000, -1000, 3000, 3000) == -1000 and not pi.fast
    assert pi.step(3.5, 1000, -1000, 3000, 3000) == -1000 and not pi.fast
    # answered; small errors: normal control
    assert -1100 < pi.step(4.0, 50, -1000, 3000, 3000) < -1000 and not pi.fast


def test_pi_fast_step_follows_a_rise_over_several_readings():
    """A fast meter at 10 Hz: the load rises over three readings; each part is answered, nothing twice."""
    pi = ZeroGridController(PIConfig(fast_step_w=300, fast_hold_s=1.5, settle_s=0))
    pi.step(0.0, 0, 0, 3000, 3000)
    assert pi.step(1.0, 400, 0, 3000, 3000) == -400  # first reading of the rise
    assert pi.step(1.1, 650, -400, 3000, 3000) == -400  # +250 on top: below the step, held
    assert pi.step(1.2, 1500, -400, 3000, 3000) == -1500  # +1100 on top of what was answered
    assert pi.step(1.4, 1500, -1500, 3000, 3000) == -1500  # the battery has not answered yet: no second time
    # the meter shows the answer: that is not a jump the other way
    assert pi.step(1.6, 0, -1500, 3000, 3000) == -1500 and not pi.fast
    # export beyond the answered band is a new jump (a load switched off)
    assert pi.step(1.8, -1200, -1500, 3000, 3000) == -300 and pi.fast


def _sim_fast_meter(react_s: float, hold_s: float, seconds: float = 20.0) -> list[tuple[float, float, float]]:
    """A 10 Hz grid meter and a battery that follows its setpoint after ``react_s``; the control runs every second
    and at once when the meter jumps 300 W or more since its last step (as the runtime does)."""
    pi = ZeroGridController(PIConfig(kp=0.7, ki=0.09, max_step_w_per_s=1200, settle_s=3, fast_step_w=300,
                                     fast_hold_s=hold_s))
    sent: list[tuple[float, float]] = [(0.0, 0.0)]
    setpoint, last_step_t, last_grid = 0.0, -1.0, 0.0
    out = []
    for i in range(int(seconds * 10)):
        t = round(i * 0.1, 1)
        house = 1700.0 if t >= 2.0 else 200.0
        actual = next(w for ts, w in reversed(sent) if ts <= t - react_s) if t >= react_s else 0.0
        grid = house + actual
        if t - last_step_t >= 1.0 or (abs(grid - last_grid) >= 300 and t - last_step_t >= 0.2):
            setpoint = pi.step(t, grid, setpoint, 3000, 3000)
            sent.append((t, setpoint))
            last_step_t, last_grid = t, grid
        out.append((t, grid, actual))
    return out


def test_pi_fast_step_does_not_undo_an_early_answer():
    """The battery answers sooner than the hold expects (0.4 s against 3 s): the meter then shows the answer, which
    is not a new jump. Before this fix the controller undid its own step and swung by kilowatts every 2 s."""
    run = _sim_fast_meter(react_s=0.4, hold_s=3.1)
    after = [g for t, g, _a in run if t >= 3.0]
    assert max(abs(g) for g in after) < 150, max(after, key=abs)
    # the battery switched direction at most once (to discharging) and stayed there
    actual = [a for t, _g, a in run if t >= 2.5]
    assert min(actual) < -1300 and max(actual) <= 0


def test_pi_fast_step_with_a_slow_battery():
    """The battery answers later than the hold (2 s against 1 s): no double correction either."""
    run = _sim_fast_meter(react_s=2.0, hold_s=1.0)
    assert max(abs(g) for t, g, _a in run if t >= 6.0) < 150
    assert min(a for _t, _g, a in run) > -1900  # never much more than the 1500 W jump


def test_no_selling_while_the_car_takes_from_the_grid():
    """The car is a load the battery may not supply: what the battery gives beyond the house would go to the car,
    not to the grid. So no sale is planned while it charges, only the house is covered."""
    prices = [0.40, 0.20, 0.20]
    export = [0.30, 0.05, 0.05]
    plan = optimise(slots_from(prices, load=200, export=export, fixed=3300), spec(soc=100, allow_export=True),
                    10000, 10000)
    assert plan.dispatch[0].action != "export"
    assert plan.dispatch[0].battery_w >= -200 - 1  # the house, not the car


def quarters(rows, after_battery=True):
    """Quarters of (import price, export price, house, solar, car): the car after the battery in the order."""
    return [Slot(k * 900.0, (k + 1) * 900.0, ip, ep, load_w=house, solar_w=sun, fixed_load_w=car,
                 after_battery_w=car if after_battery else 0.0) for k, (ip, ep, house, sun, car) in enumerate(rows)]


def paid(slots, powers):
    """What the grid really costs with these battery powers: the car's use counts, whatever the order."""
    grid = [s.load_w + s.fixed_load_w - s.solar_w + w for s, w in zip(slots, powers)]
    return sum(g * s.hours / 1000 * (s.import_price if g > 0 else s.export_price) for s, g in zip(slots, grid))


def test_sun_a_later_car_would_use_is_worth_the_import_price():
    """Review: battery first, a car that charges in quarter 2 on 1 kW of sun and 1 kW from the grid. Storing that sun
    makes the car buy 1 kW more at 0.40: charging from the grid at 0.10 before it is cheaper."""
    slots = quarters([(0.10, 0.05, 0, 0, 0), (0.40, 0.05, 0, 1000, 2000), (0.50, 0.05, 1000, 0, 0)])
    b = spec(capacity_kwh=0.25, soc=0.0, max_charge_w=1000, max_discharge_w=1000, energy_step_kwh=0.0)
    assert paid(slots, [1000, 0, -1000]) == pytest.approx(0.125)
    assert paid(slots, [0, 1000, -1000]) == pytest.approx(0.200)
    plan = optimise(slots, b, 17250, 17250)
    assert plan.cost == pytest.approx(paid(slots, [d.battery_w for d in plan.dispatch]))
    assert [round(d.battery_w) for d in plan.dispatch] == [1000, 0, -1000]
    assert plan.cost == pytest.approx(0.125)


def test_the_order_battery_first_holds_also_when_it_costs_more():
    """The order is the user's: with room in the battery it takes the sun, though leaving it to the car (0.40 now for
    0.30 later) would be cheaper. The control does so too, and the cost shown is the real one."""
    slots = quarters([(0.40, 0.05, 0, 1000, 2000), (0.30, 0.05, 1000, 0, 0)])
    b = spec(capacity_kwh=0.25, soc=0.0, max_charge_w=1000, max_discharge_w=1000, energy_step_kwh=0.0)
    plan = optimise(slots, b, 17250, 17250)
    assert [round(d.battery_w) for d in plan.dispatch] == [1000, -1000]
    assert plan.cost == pytest.approx(paid(slots, [1000, -1000])) == pytest.approx(0.2)
    # the car first in the order: the sun is the car's
    first = optimise(quarters([(0.40, 0.05, 0, 1000, 2000), (0.30, 0.05, 1000, 0, 0)], after_battery=False), b, 17250, 17250)
    assert first.dispatch[0].solar_charge_w == 0 and first.cost == pytest.approx(0.175)


def test_battery_first_plans_against_every_combination():
    """Real cost with the order as a condition: no combination that keeps the order (the sun into the battery while it
    has room, nothing from the battery to the car) is cheaper than the plan."""
    for seed in range(40):
        r = random.Random(seed)
        slots = quarters([(r.choice((0.08, 0.15, 0.25, 0.40, 0.55)), 0.05, r.choice((0, 500, 1000)), r.choice((0, 1000, 2000)),
                           r.choice((0, 2000, 4000))) for _ in range(5)])
        b = spec(capacity_kwh=0.5, soc=r.choice((0, 50, 100)), max_charge_w=1000, max_discharge_w=1000, energy_step_kwh=0.025)
        best = None
        for powers in itertools.product((-1000, -500, 0, 500, 1000), repeat=5):
            e, ok = b.soc / 100 * 0.5, True
            for s, w in zip(slots, powers):
                sun = max(0.0, s.solar_w - s.load_w)
                room = (0.5 - e) * 4000
                ok = ok and -max(0.0, s.load_w - s.solar_w) <= w <= room + 1e-6
                ok = ok and not (s.after_battery_w and w < min(sun, 1000, room) - 1e-6)
                e += w / 4000
                ok = ok and e >= -1e-9
            if ok:
                cost = paid(slots, powers)
                best = cost if best is None else min(best, cost)
        plan = optimise(slots, b, 17250, 17250)
        assert plan.cost == pytest.approx(paid(slots, [d.battery_w for d in plan.dispatch]))
        assert best is not None and plan.cost <= best + 1e-6, (seed, plan.cost, best)
        assert all(d.battery_w >= -max(0.0, s.load_w - s.solar_w) - 1e-6 for s, d in zip(slots, plan.dispatch))


def test_the_steady_room_goes_up_gradually_and_down_at_once_on_the_grid_meter():
    from core.battery_control import SteadyRoom

    room = SteadyRoom()
    assert room.step(0, 2000, False) == 2000
    assert 2000 < room.step(1, 3000, False) < 2100
    for t in range(2, 80):
        room.step(t, 3000, False)
    assert abs(room.value - 3000) < 10
    assert room.step(80, 1000, False) > 2800  # the meters may only be apart
    assert room.step(81, 1000, True) == 1000  # the grid meter shows it is too much
    assert room.step(300, 2500, False) == 2500  # nothing asked for long: it starts again


def test_the_steady_room_waits_for_a_new_reading_of_the_grid():
    from core.battery_control import SteadyRoom

    room = SteadyRoom()
    room.step(0, 1000, False, read_t=5.0)
    assert all(room.step(t, 4000, False, read_t=5.0) == 1000 for t in range(1, 30))
    assert room.step(30, 4000, False, read_t=5.0) > 2500  # nothing new for so long: it holds still


def test_the_steady_room_keeps_what_is_promised_to_others_at_once():
    from core.battery_control import SteadyRoom

    room = SteadyRoom()
    room.step(0, 3000, False, read_t=1.0)
    assert room.step(1, 3000, False, 2300, read_t=1.0) == 700  # a car was sent 10 A
    assert room.step(2, 700, False, 0, read_t=2.0) == 700  # and now the meter shows it
    assert room.step(3, 700, False, 600, read_t=2.0) == 100  # the next one, right after it


def test_the_steady_room_takes_a_promise_that_goes_up_and_down_off_once():
    from core.battery_control import SteadyRoom

    room = SteadyRoom()
    for t in range(120):
        room.step(t, 2000, False, 300 * (t % 2), read_t=float(t))  # what is kept for a car, by a meter with noise
    assert 1690 <= room.value <= 2000
