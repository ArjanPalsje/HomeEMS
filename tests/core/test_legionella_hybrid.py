"""The hot run against legionella, gas or electricity for a hybrid heat pump, and the numbers of a spoken command."""

from __future__ import annotations

import pytest
from core.flexload import (
    KIND_HOT_WATER, LEVEL_LEGIONELLA, FlexSpec, SwitchInputs, SwitchState, ThermalSettings, plan_flex, switch_decision,
    target_temperature,
)
from core.hybrid_heat import ELECTRIC, GAS, HeatHour, HybridSpec, cop_at, decide, gas_heat_cost, plan_hours
from core.legionella import DAY_S, GIVE_UP_S, HEAT_S, RETRY_S, LegionellaGuard, LegionellaSpec, cheapest_run
from core.spoken import percent, sayable
from core.timeline import Slot

H = 3600.0


def _slots(prices, solar=None):
    return [Slot(i * H, (i + 1) * H, p, 0.05, load_w=300.0, solar_w=(solar or {}).get(i, 0.0)) for i, p in enumerate(prices)]


def _guard(**kw):
    return LegionellaGuard(**{"temp": 60.0, "hold_s": 1800.0, "interval_s": 7 * DAY_S, "since": 0.0, **kw})


def test_hot_long_enough_counts_however_it_came():
    g, t = _guard(last_t=0.0), 6 * DAY_S
    assert g.may_run(t) and not g.may_run(4 * DAY_S)
    for _ in range(1800):
        t += 1
        assert g.step(t, 1.0, 61.0) is None  # on the sun: no run of its own
    assert g.last_t == t and not g.may_run(t + 1)
    # the next time counts from zero again, also when it never cooled down far
    assert g.step(t + 1, 1.0, 58.0) is None and g.held_s == 0
    assert g.step(t + 2, 1.0, 60.5) is None and g.last_t == t


def test_a_run_ends_done_and_learns_its_time():
    g = _guard(last_t=0.0)
    g.start(1000.0)
    assert g.step(1000 + H, 5.0, 59.9) is None
    t = 1000 + H
    end = None
    while end is None:
        t += 5
        end = g.step(t, 5.0, 60.0)
    assert end == "done" and not g.active and t == pytest.approx(1000 + H + 1800, abs=10)
    assert g.heat_s == pytest.approx((HEAT_S + H) / 2, abs=10)


def test_the_time_at_temperature_survives_a_short_dip_not_a_cold_one():
    g = _guard()
    g.start(0.0)
    g.step(1, 600.0, 60.0)
    g.step(2, 600.0, 57.0)
    assert g.held_s == 600
    g.step(3, 5.0, 54.0)
    assert g.held_s == 0


def test_a_run_that_does_not_get_there_fails_and_waits_a_day():
    g = _guard(last_t=0.0)
    now = 7 * DAY_S
    g.start(now)
    assert g.step(now + GIVE_UP_S - 1, 1.0, 50.0) is None
    end = now + max(GIVE_UP_S, 2.5 * g.run_s()) + 1
    assert g.step(end, 1.0, 50.0) == "failed" and g.failed_t == end
    assert not g.may_run(end + RETRY_S - 1) and g.may_run(end + RETRY_S)
    assert g.last_t == 0.0


def test_it_is_kept_over_a_restart():
    g = _guard(last_t=5.0)
    g.start(10.0)
    g.held_s = 300.0
    h = _guard(since=None)
    h.load(g.to_dict())
    assert (h.since, h.last_t, h.active, h.started, h.held_s) == (0.0, 5.0, True, 10.0, 300.0)
    h.load(None)
    assert h.last_t is None and not h.active


def test_the_time_home_assistant_was_away_is_no_heating_time():
    g = _guard(last_t=0.0)
    now = 7 * DAY_S
    g.start(now)
    assert g.step(now + H, 5.0, 45.0) is None
    kept = g.to_dict()
    g = _guard()
    g.load(kept)
    back = now + H + 9 * H
    assert g.step(back, 5.0, 42.0) is None and g.active
    left = g.spec(back, 2000.0).run_s
    assert left == pytest.approx(g.run_s() - H, abs=10)  # an hour of it was done
    # hot at last: how long it took says nothing about an ordinary run
    assert g.step(back + H, 1.0, 60.0) is None
    assert g.step(back + H + 1800, 1800.0, 60.0) == "done" and g.heat_s == HEAT_S
    # controlled all the time and still not there: failed as ever
    g.start(back + DAY_S)
    end = back + DAY_S + max(GIVE_UP_S, 2.5 * g.run_s()) + 1
    assert g.step(end, 5.0, 42.0) == "failed"


def test_the_cheapest_run_before_the_deadline():
    slots = _slots([0.30, 0.25, 0.10, 0.12, 0.40, 0.02, 0.02])
    leg = LegionellaSpec(2 * H, 2000.0, 5 * H)
    plan = plan_flex(slots, FlexSpec(KIND_HOT_WATER, 2000), 0, 1e9)
    hot = plan_flex(slots, FlexSpec(KIND_HOT_WATER, 2000, legionella=leg), 0, 1e9)
    assert [i for i, lv in enumerate(hot.levels) if lv == LEVEL_LEGIONELLA] == [2, 3]
    assert hot.power_w[2] == 2000 and hot.levels[5:] == plan.levels[5:]


def test_the_sunniest_moment_and_a_run_going_on():
    slots = _slots([0.10] * 6, {4: 3000.0, 5: 3000.0})
    spec = FlexSpec(KIND_HOT_WATER, 2000, legionella=LegionellaSpec(2 * H, 2000.0, 9 * DAY_S))
    assert [i for i, lv in enumerate(plan_flex(slots, spec, 0).levels) if lv == LEVEL_LEGIONELLA] == [4, 5]
    spec.legionella = LegionellaSpec(2 * H, 2000.0, 9 * DAY_S, running=True)
    assert [i for i, lv in enumerate(plan_flex(slots, spec, 0).levels) if lv == LEVEL_LEGIONELLA] == [0, 1]


def test_too_late_starts_now_and_room_on_the_connection_goes_first():
    s = [(i * H, (i + 1) * H) for i in range(4)]
    assert cheapest_run(s, [5, 1, 1, 1], [True] * 4, 2 * H, -5.0) == {0, 1}
    assert cheapest_run(s, [1, 1, 5, 5], [False, False, True, True], 2 * H, 9 * H) == {2, 3}
    assert cheapest_run(s, [1, 1, 5, 5], [False] * 4, 2 * H, 9 * H) == {0, 1}
    assert cheapest_run(s, [1] * 4, [True] * 4, 9 * H, 99 * H) == {0, 1, 2, 3}


def test_the_setpoint_of_a_hot_run_and_the_upper_limit():
    st = ThermalSettings(KIND_HOT_WATER, 50.0, min_temp=45.0, max_temp=65.0, legionella_temp=60.5)
    assert target_temperature(LEVEL_LEGIONELLA, st) == 61.0
    st.max_temp = 60.0
    assert target_temperature(LEVEL_LEGIONELLA, st) == 60.0
    st.max_temp, st.hysteresis = 65.0, 3.0
    assert switch_decision(KIND_HOT_WATER, SwitchState(False), SwitchInputs(0, LEVEL_LEGIONELLA, 57.0, 62.0), 0, 0, st)[0]


SPEC = HybridSpec(cop_cold=2.8, cop_mild=4.2, gas_kwh_m3=10.0, boiler_eff=1.0, margin=0.05)


def test_the_cop_follows_the_outdoor_temperature():
    assert cop_at(SPEC, -7) == pytest.approx(2.8) and cop_at(SPEC, 7) == pytest.approx(4.2) and cop_at(SPEC, 0) == pytest.approx(3.5)
    assert cop_at(SPEC, -40) == 1.0 and cop_at(SPEC, 60) == 8.0
    assert gas_heat_cost(SPEC, 1.2) == pytest.approx(0.12)


def _hour(price, c):
    return HeatHour(0, H, price, c)


def test_the_cheapest_source_with_a_margin():
    # gas: 0.12 per kWh of heat
    assert decide(_hour(0.30, 7), SPEC, 1.2, None).source == ELECTRIC  # 0.071
    assert decide(_hour(0.40, -7), SPEC, 1.2, ELECTRIC).source == GAS  # 0.143
    near = decide(_hour(0.343, -7), SPEC, 1.2, ELECTRIC)  # 0.1225: a little dearer
    assert near.source == ELECTRIC and near.reason == "small_difference"
    assert decide(_hour(0.343, -7), SPEC, 1.2, None).source == GAS
    assert decide(_hour(-0.05, -7), SPEC, 1.2, GAS).source == ELECTRIC


def test_what_is_not_known_changes_nothing_and_cold_is_gas():
    assert decide(_hour(0.3, None), SPEC, 1.2, GAS).source == GAS
    assert decide(_hour(0.3, 5), SPEC, None, ELECTRIC).reason == "no_gas_price"
    assert decide(_hour(None, 5), SPEC, 1.2, None).source is None
    cold = HybridSpec(2.8, 4.2, min_outdoor_c=-5.0)
    h = decide(_hour(0.01, -6), cold, 1.2, ELECTRIC)
    assert (h.source, h.reason) == (GAS, "too_cold")


def test_the_hours_follow_each_other():
    got = plan_hours([_hour(p, 7) for p in (0.10, 0.51, 0.70, 0.49, 0.10)], SPEC, 1.2, None)
    assert [h.source for h in got] == [ELECTRIC, ELECTRIC, GAS, GAS, ELECTRIC]


@pytest.mark.parametrize(("text", "n"), [
    ("80", 80), ("80%", 80), ("80 procent", 80), ("tachtig", 80), ("vijfentachtig procent", 85), ("tweeëntachtig", 82),
    ("eighty-five percent", 85), ("one hundred", 100), ("honderd", 100), ("zevenennegentig", 97), ("80.0", 80), ("101", None),
    ("morgen", None), ("", None), (None, None)])
def test_a_spoken_percentage(text, n):
    assert percent(text) == n


def test_a_name_that_can_be_said():
    assert sayable("Vaat-wasser (Miele)") == "vaat wasser miele" and sayable("Eén_auto") == "eén auto" and sayable("{}") is None
