"""The smaller findings of the code review, in the calculations."""

from __future__ import annotations

import pytest

from core.curtail import CurtailInputs, SolarLimiter
from core.measurement import SignalBuffer
from core.report import EnergyLedger
from test_ev import make_ctrl


# ---------------------------------------------------------------- B-18: limiting the panels by what pays
def _inputs(now: float, ip: float, ep: float, grid: float = -2500.0, solar: float = 3000.0, use: float = 500.0, surplus: float | None = 2500.0):
    return CurtailInputs(now, ip, ep, grid, solar, False, 5000.0, use_w=use, surplus_w=surplus)


@pytest.mark.parametrize(("ip", "ep", "limited"), [
    (0.25, 0.05, False), (0.25, -0.20, True), (-0.05, -0.05, True),
    (-0.01, 0.05, False),  # 2.5 kW sold at 0.05 earns more than 0.5 kW bought at -0.01
    (-0.30, 0.01, True)])  # and here being paid for 0.5 kW earns more
@pytest.mark.parametrize("kind", ["number", "switch"])
def test_the_panels_are_limited_only_when_that_pays(ip, ep, limited, kind):
    lim, out = SolarLimiter(), None
    for t in range(0, 700):
        out = getattr(lim, kind)(_inputs(float(t), ip, ep))
    assert (out is not None and out < 5000 if kind == "number" else not out) is limited


@pytest.mark.parametrize("kind", ["number", "switch"])
def test_a_negative_import_price_does_not_flap_without_a_forecast(kind):
    """Off, the surplus cannot be measured: it goes by what was measured just before, and does not go back and forth."""
    lim, states, off = SolarLimiter(), [], False
    for t in range(0, 1700):
        grid, solar = (500.0, 0.0) if off else (-300.0, 800.0)
        out = getattr(lim, kind)(_inputs(float(t), -0.05, 0.05, grid, solar, 500.0, None))
        off = out == 0.0 if kind == "number" else not out
        states.append(off)
    assert states[-1] and sum(a != b for a, b in zip(states, states[1:])) <= 1


# ---------------------------------------------------------------- B-23: self-sufficiency with grid charging
def _day(steps) -> dict:
    r = EnergyLedger()
    for grid, sun, bat in steps:
        for _ in range(60):
            r.add("2026-12-01", 60.0, grid, bat, sun, 0.25, 0.05, 0.05)
    return r.month(2026, 12)


def test_self_sufficiency_with_a_battery_charged_from_the_grid():
    # 2 kW from the grid into the battery (and 1 kW used), then the battery supplies 1.8 kWh of it: nothing of its own
    only_grid = _day([(3000, 0, 2000), (0, 0, -1000), (200, 0, -800)])
    assert only_grid["self_suff"] == pytest.approx(0.0, abs=0.01)
    # one more hour with 1 kW of sun used at once: 1 of the 4 kWh used
    assert _day([(3000, 0, 2000), (0, 0, -1000), (200, 0, -800), (0, 1000, 0)])["self_suff"] == pytest.approx(0.25, abs=0.01)
    # still in the battery at the end of the day: not used, so it says nothing about the use
    assert _day([(3000, 0, 2000), (0, 1000, 0)])["self_suff"] == pytest.approx(0.5, abs=0.01)
    # charged from the sun: its own
    assert _day([(0, 3000, 2000), (0, 0, -1000)])["self_suff"] == pytest.approx(1.0)


# ---------------------------------------------------------------- V-05: the system clock goes back
def test_a_clock_that_goes_back_does_not_hold_up_the_protection():
    c, t = make_ctrl(), 1000.0
    while c.current_a < 16 and t < 3000:
        t += 1
        c.step(t, free_a=20, wanted_a=16)
    c.step(t + 1, free_a=12, wanted_a=16)  # an overload begins, the clock goes five minutes back
    seen = [c.step(t - 300 + k, free_a=12, wanted_a=16) for k in range(8)]
    assert seen[-1] <= 12
    for k in range(400):
        c.step(t - 290 + k, free_a=20, wanted_a=16)
    assert c.current_a == 16  # nor does it wait five minutes longer to go up


def test_a_meter_goes_on_after_the_clock_went_back():
    b = SignalBuffer(max_age=30)
    for k in range(20):
        b.add(1000.0 + k, 500.0)
    b.add(1018.0, 9.0)  # a moment out of order: not looked at
    assert b.last().value == 500.0
    assert not b.fresh(719.0)  # a reading from the future says nothing
    b.add(720.0, 7000.0)
    assert b.last().value == 7000.0 and b.fresh(721.0) and b.received_at(721.0) == 7000.0


def test_nothing_to_sell_at_a_negative_import_price_is_off():
    """B-18, the other side: the house takes all the panels give (importing 300 W), so there is no surplus to sell and
    every kWh of the panels only replaces one that is paid for: off, also with little use and a good export price."""
    from core.curtail import CurtailInputs, SolarLimiter
    import inspect
    names = inspect.signature(CurtailInputs).parameters
    given = dict(now=1000.0, grid_w=300.0, import_price=-0.01, export_price=0.05, use_w=200.0, peak_w=4000.0, solar_w=0.0,
                 battery_room=False, surplus_w=None)
    i = CurtailInputs(**{k: v for k, v in given.items() if k in names})
    assert SolarLimiter().number(i) == 0.0
