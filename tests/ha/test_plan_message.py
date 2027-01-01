"""The parts of the message the cards get (websocket ``homeems/plan``), each from its own function."""

from __future__ import annotations

from types import SimpleNamespace

from custom_components.homeems import websocket as ws
from custom_components.homeems.core.battery_plan import BatteryPlan, DispatchSlot
from custom_components.homeems.core.ev import EVPlan
from custom_components.homeems.core.planner import PlanResult
from custom_components.homeems.core.timeline import Slot

H = 3600.0


def _plan() -> PlanResult:
    """Two hours with a known price, one with a predicted one; the car charges in the last two, in the last at half of
    what it is offered, and gives power back in the first."""
    slots = [Slot(H, 2 * H, 0.30, 0.1, solar_w=400, loads={"house": 500.0, "car": -700.0, "pump": 0.2}, expected_w=450.0),
             Slot(2 * H, 3 * H, 0.10, 0.1, loads={"house": 300.0, "car": 2000.0})]
    ahead = [Slot(3 * H, 4 * H, 0.22, 0.1, solar_w=100, loads={"house": 300.0, "car": 1000.0}, predicted=0.2)]
    charging = DispatchSlot(H, 2 * H, 0.30, 0.1, 500, 0, 400, 1000.4, 1100.0, 1000.4, 0.0, 61.26, "charge_grid")
    return PlanResult(True, None, H, horizon_end=4 * H, slots=slots, ahead=ahead, battery=BatteryPlan(True, None, [charging]),
                      ev={"car": EVPlan(True, power_by_slot=[0.0, 2000.0, 2000.0], cost_by_slot=[0.0, 0.2, 0.4])})


async def test_what_the_charging_costs_per_quarter() -> None:
    assert ws._ev_costs(None) == {}
    assert ws._ev_costs(_plan()) == {2 * H: {"car": 0.2}, 3 * H: {"car": 0.2}}  # the cost of what the car takes


async def test_the_quarters_of_the_plan() -> None:
    plan = _plan()
    rt = SimpleNamespace(plan=plan, loads={"heat": SimpleNamespace(levels=[(2 * H, 3 * H, "boost")])})
    first, second = ws._slots(rt, plan.battery, ws._ev_costs(plan))
    assert first == {"s": 3_600_000, "e": 7_200_000, "ip": 0.3, "ep": 0.1, "house": 450, "house_plan": 500, "solar": 400,
                     "loads": {}, "giv": 700, "bat": 1000, "grid": 1100, "soc": 61.3, "action": "charge_grid", "sc": 0}
    assert second["loads"] == {"car": 2000} and second["cost"] == {"car": 0.2} and second["lv"] == {"heat": "boost"}
    assert second["house"] == 300 and second["bat"] is second["soc"] is second["action"] is None  # not in the battery plan
    assert "giv" not in second and "sc" not in second
    rt.plan = None
    assert ws._slots(rt, None, {}) == []


async def test_beyond_the_known_prices() -> None:
    plan = _plan()
    assert ws._ahead(None, {}) == []
    assert ws._ahead(plan, ws._ev_costs(plan)) == [
        {"s": 10_800_000, "e": 14_400_000, "ip": 0.2, "ep": 0.1, "house": 300, "solar": 100, "loads": {"car": 1000},
         "cost": {"car": 0.2}, "grid": 1200}]


async def test_what_is_not_there() -> None:
    rt = SimpleNamespace(battery=None, plan=None, busy=None, _replan_requested=False)
    assert ws._battery(rt, None) is None and ws._busy(rt) is None
    rt._replan_requested = True
    assert ws._busy(rt)["step"] == "plan" and ws._busy(rt)["expected_s"] is None
    rt.busy = {"step": "history", "since": 5.0}
    assert ws._busy(rt) == {"step": "history", "since": 5000, "expected_s": None}
    ch = SimpleNamespace(trip=None, v2x=None, phase_switch=None)
    assert ws._trip(ch) is ws._v2x(ch) is ws._phase_switch(ch) is None


async def test_the_address_of_a_calendar_stays_here() -> None:
    conf = ws._trips_conf(SimpleNamespace(conf={"ev_calendar_url": "https://x.example/secret.ics"}))
    assert conf["ev_calendar_url"] is None and conf["ev_calendar_url_host"] == "x.example"
