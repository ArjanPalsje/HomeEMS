"""The car as a battery: when giving power back pays, and what it takes to charge it again."""

from __future__ import annotations

from dataclasses import replace

import pytest

from core.battery_plan import BatterySpec
from core.ev import EVPlanRequest, SocEstimator, plan_ev
from core.timeline import Slot
from core.v2x import V2XSpec, give, give_now_w, plan_v2x

H = 3600.0


def _slots(cheap=0.10, dear=0.45, n=96, load=600.0):
    out = []
    for k in range(n):
        h = (12 + k / 4) % 24  # from noon
        price = cheap if h < 6 else dear if 17 <= h < 21 else 0.25
        out.append(Slot(k * 900.0, (k + 1) * 900.0, price, price - 0.1, load_w=load, loads={"house": load}))
    return out


def _run(slots, spec, battery=None, energy=10.0, deadline=19 * H, export=17000):
    req = EVPlanRequest(energy, deadline, 1400, 11000)

    def charge(r, shut):
        return plan_ev([replace(s, fixed_load_w=s.fixed_load_w + (1e9 if k in shut else 0)) for k, s in enumerate(slots)], r, 17000)

    base = charge(req, set())
    ev, back = plan_v2x(slots, [], req, spec, base, charge, "car", True, battery, 17000, export)
    return base, ev, back


SPEC = V2XSpec(5000, 70, 30, 80, 75, cost_kwh=0.05)


def _soc_line(slots, ev, back, spec):
    soc, line = spec.soc, []
    for k, s in enumerate(slots):
        soc += ev.mean_power(k, s) * s.hours / 1000 * spec.charge_efficiency / spec.capacity_kwh * 100
        soc -= back.power_w[k] * s.hours / 1000 / spec.discharge_efficiency / spec.capacity_kwh * 100
        line.append(soc)
    return line


def test_gives_in_the_dear_hours_and_is_ready_in_time() -> None:
    slots = _slots()
    base, ev, back = _run(slots, SPEC)
    dear = [w for s, w in zip(slots, back.power_w) if s.import_price == 0.45]
    assert back.kwh > 2 and back.saving > 0.4
    assert all(w == pytest.approx(600) for w in dear)  # exactly what the house takes, nothing to the grid
    assert not any(w and ev.power_by_slot[k] for k, w in enumerate(back.power_w))  # never both at once
    assert ev.energy_kwh > base.energy_kwh and ev.shortfall_kwh <= 0.05
    line = _soc_line(slots, ev, back, SPEC)
    assert min(line) >= SPEC.min_soc - 0.1 and line[int(19 * 4) - 1] >= SPEC.goal_soc - 0.3


def test_does_nothing_when_it_does_not_pay() -> None:
    _, ev, back = _run(_slots(cheap=0.24, dear=0.27), SPEC)
    assert back.kwh == 0 and not any(back.power_w) and ev.energy_kwh == pytest.approx(10, abs=0.1)


def test_the_house_only_gets_what_it_uses_and_selling_is_a_choice() -> None:
    _, _, home = _run(_slots(), SPEC)
    _, _, grid = _run(_slots(), replace(SPEC, export=True))
    assert max(home.power_w) <= 600 and max(grid.power_w) > 3000
    _, _, limited = _run(_slots(), replace(SPEC, export=True), export=1000)
    assert max(limited.power_w) <= 1601


def test_never_below_the_minimum() -> None:
    spec = replace(SPEC, soc=33, goal_soc=40, export=True)
    slots = _slots()
    _, ev, back = _run(slots, spec, energy=6)
    assert min(_soc_line(slots, ev, back, spec)) >= spec.min_soc - 0.1


def test_no_time_to_charge_again() -> None:
    """Leaving at the end of the dear hours: what it gave could not be charged again."""
    _, _, back = _run(_slots(), replace(SPEC, soc=78), energy=2, deadline=9 * H)
    assert back.saving >= 0
    assert _run(_slots(), replace(SPEC, export=True), energy=60, deadline=6 * H)[2].kwh == 0


def test_a_home_battery_that_covers_the_house_leaves_the_car_alone() -> None:
    battery = BatterySpec(10, 90, 10, 100, 3000, 3000)
    assert _run(_slots(), SPEC, battery)[2].kwh < _run(_slots(), SPEC)[2].kwh


def test_give_takes_the_load_first() -> None:
    s = Slot(0, 900, 0.3, 0.1, load_w=500, fixed_load_w=300)
    give(s, 1000, "car")
    assert (s.load_w, s.fixed_load_w, s.loads["car"]) == (-200, 0, -1000)


def test_the_power_now() -> None:
    assert give_now_w(600, 5000, 900, False, 9000, 0) == 900  # the house as it is, not as it was planned
    assert give_now_w(600, 5000, -300, False, 9000, 0) == 0
    assert give_now_w(3000, 5000, 400, True, 1000, 0) == 1400  # what may go to the grid
    assert give_now_w(0, 5000, 900, True, 9000, 0) == 0
    assert give_now_w(600, 5000, 300, False, 9000, 1000) == 300 and give_now_w(600, 5000, 2000, False, 9000, 1000) == 1600


def test_the_state_of_charge_goes_down() -> None:
    est = SocEstimator(50, 0.9)
    est.manual(0, 60)
    est.meter(100)  # a meter that only counts charging
    for t in range(0, 3601, 60):
        est.power(t, -4500)
    assert est.soc == pytest.approx(50, abs=0.1) and est.estimated
    back = SocEstimator(50, 0.9)
    back.restore(est.to_dict())
    assert back.soc == pytest.approx(est.soc)
    est.reading(4000, 55, 4000)
    assert est.soc == 55


def test_selling_counts_the_sun_that_goes_to_the_grid_already() -> None:
    assert give_now_w(3000, 5000, -4000, True, 5000, 0) == 1000
    assert give_now_w(3000, 5000, -6000, True, 5000, 0) == 0
    assert give_now_w(3000, 5000, 500, True, 5000, 0) == 3000
