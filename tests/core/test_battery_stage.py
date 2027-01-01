"""The parts of the battery plan apart: the losses, the stored energy, and what the battery may do in one slot."""

from __future__ import annotations

import pytest

from core.battery_plan import BatterySpec, Efficiency, Stage, Store, candidates, make_stage, sold_after
from core.timeline import Slot

H = 3600.0


def _battery(**kw) -> BatterySpec:
    return BatterySpec(**{**dict(capacity_kwh=10.0, soc=50.0, min_soc=10, max_soc=90, max_charge_w=2000, max_discharge_w=3000,
                                 charge_efficiency=0.9, discharge_efficiency=((0, 0.8),), energy_step_kwh=1.0), **kw})


def _stage(b: BatterySpec, blocked: bool = False, care=None, **slot) -> tuple[Stage, Store, Efficiency]:
    store, eff = Store.of(b), Efficiency(b.charge_efficiency, b.discharge_efficiency)
    s = Slot(0, H, **{**dict(import_price=0.30, export_price=0.10), **slot})
    return make_stage(0, s, b, store, eff, blocked, care), store, eff


def _powers(e: float, stage: Stage, store: Store, eff: Efficiency) -> dict[float, float]:
    """End energy -> battery power of every candidate."""
    return {round(end, 6): round(bw, 1) for end, bw, _below in candidates(e, stage, store, eff)}


def test_the_ac_power_that_goes_with_a_dc_power():
    eff = Efficiency([(3000, 0.9), (0, 0.6), (1000, 0.95)], ((2000, 0.95), (0, 0.5)))  # in any order
    assert eff.charge(0) == 0.6 and eff.charge(500) == pytest.approx(0.775) and eff.charge(9000) == 0.9
    for dc in (1.0, 250.0, 1800.0, 4000.0):
        ac = eff.ac_to_store(dc)
        assert ac * eff.charge(ac) == pytest.approx(dc, abs=0.01)
        ac = eff.ac_given(dc)
        assert ac / eff.discharge(ac) == pytest.approx(dc, abs=0.01)
    assert eff.ac_to_store(0) == eff.ac_given(-5) == 0.0
    assert Efficiency(0.9, []).charge(700) == 0.9 and Efficiency([], []).discharge(700) == 0.95
    assert Efficiency([(0, 0.0)], [(0, 1.4)]).charge(1) == 0.01 and Efficiency(1, [(0, 1.4)]).discharge(1) == 1.0


def test_the_stored_energy_counts_from_the_minimum():
    store = Store.of(_battery(trade_reserve_soc=30))
    assert (store.low_kwh, store.capacity_kwh, store.steps, store.step_kwh) == (1.0, 8.0, 8, 1.0)
    assert (store.reserve_kwh, store.refilled_kwh) == (2.0, 5.0)
    assert [store.above_minimum(x) for x in (0.5, 4.0, 9.9)] == [0.0, 3.0, 8.0]
    values = [float(i * i) for i in range(9)]
    assert store.value_at(values, 3.0) == 9.0 and store.value_at(values, 3.5) == 12.5 and store.value_at(values, 20) == 64.0
    none = Store.of(_battery(min_soc=50, max_soc=50))  # no room at all
    assert none.steps == 0 and none.value_at([7.0], 1.0) == 7.0


def test_what_the_battery_may_do_in_a_slot():
    b = _battery()
    stage, *_ = _stage(b, load_w=800, fixed_load_w=1500)
    assert (stage.net_w, stage.supply_w, stage.max_charge_w, stage.max_discharge_w) == (2300, 800, 2000, 800)  # not the fixed load
    assert stage.gain_kwh == pytest.approx(1.8) and stage.loss_kwh == stage.cover_kwh == stage.house_kwh == pytest.approx(1.0)
    assert stage.sun_kwh is None
    stage, *_ = _stage(b, blocked=True, load_w=800)
    assert stage.max_discharge_w == stage.loss_kwh == stage.house_kwh == 0 and stage.cover_kwh is None
    stage, *_ = _stage(_battery(allow_grid_charge=False), load_w=300, solar_w=1000)
    assert stage.max_charge_w == 700 and stage.sun_kwh == pytest.approx(0.63)  # only the sun


def test_when_it_may_sell():
    b = _battery(allow_export=True)
    assert _stage(b, load_w=800)[0].max_discharge_w == 3000
    assert _stage(b, load_w=800, export_price=-0.01)[0].max_discharge_w == 800
    assert _stage(b, load_w=800, fixed_load_w=2000)[0].max_discharge_w == 800  # it would go to the car
    assert _stage(b, load_w=800, fixed_load_w=2000, after_battery_w=2000)[0].max_discharge_w == 800
    assert _stage(_battery(allow_export=True, trade_max_export_w=500), load_w=800)[0].max_discharge_w == 1300


def test_the_candidates_of_a_slot():
    stage, store, eff = _stage(_battery(), load_w=1000)
    # as full and as empty as an hour allows, just the house (the same here), nothing, and the steps of the grid between
    assert _powers(3.5, stage, store, eff) == {2.25: -1000.0, 3.0: -400.0, 3.5: 0.0, 4.0: 555.6, 5.0: 1666.7, 5.3: 2000.0}
    assert max(_powers(7.5, stage, store, eff)) == 8.0 and min(_powers(0.5, stage, store, eff)) == 0.0  # the ends of the store
    assert candidates(3.5, make_stage(0, Slot(0, 0, 0.3, 0.1), _battery(), store, eff), store, eff) == [(3.5, 0.0, False)]


def test_selling_stops_at_the_reserve_and_the_house_may_go_below_it():
    stage, store, eff = _stage(_battery(allow_export=True, trade_reserve_soc=30), load_w=800)
    found = candidates(2.6, stage, store, eff)
    assert min(end for end, _bw, below in found if not below) == store.reserve_kwh
    under = [(end, bw) for end, bw, below in found if below]
    assert under and all(bw >= -801 for _end, bw in under)  # what it covers of the house, never a sale


def test_before_a_car_it_takes_the_sun_first_up_to_the_care_band():
    slot = dict(load_w=200, solar_w=1200, fixed_load_w=3000, after_battery_w=3000)
    stage, store, eff = _stage(_battery(), **slot)
    assert min(_powers(3.5, stage, store, eff)) == pytest.approx(4.4)  # leaving that sun to the car is no choice
    stage, store, eff = _stage(_battery(), care=(30, 50), **slot)
    assert stage.care_kwh == (2.0, 4.0)
    assert min(_powers(3.5, stage, store, eff)) == 4.0
    assert 5.0 in _powers(4.5, stage, store, eff) and 4.5 in _powers(4.5, stage, store, eff)  # above the band: free to stop


def test_sold_until_it_is_charged_again():
    store = Store.of(_battery(trade_reserve_soc=30))
    assert sold_after(False, -1500, 800, 4.0, store) and not sold_after(False, -800, 800, 4.0, store)
    assert sold_after(True, 1000, 0, 4.9, store) and not sold_after(True, 1000, 0, 5.0, store)
    assert sold_after(True, 0, 800, 7.0, store)  # full, but not charged in this slot
