"""The parts of a charger's control step apart: what the car should have, the sun for it, its session's cost."""

from __future__ import annotations

from dataclasses import fields
from types import SimpleNamespace

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homeems.core.phases import FULL, KEEP, POWER, SUN
from custom_components.homeems.parts.chargers import CHARGING_W, CarSun, ChargerReading, ChargerWant
from custom_components.homeems.parts.common import CHARGE_ON_DONE_S, FIRST_PLAN_WAIT_S, HOLD_SETTLE_S
from test_init import _setup, entry  # noqa: F401 - the fixture

NOW = 1_796_700_000.0
AMP_W = 230.0
IDLE = ChargerReading(power=0.0, kwh=100.0, by_counter=True, session_kwh=0.0)
DRAWS = ChargerReading(power=3680.0, kwh=100.0, by_counter=True, session_kwh=0.001)
NO_SUN = CarSun(surplus_w=-500.0, current_a=0.0, alone_a=0.0, start_s=60.0, stop_s=60.0)
WEAK_SUN = CarSun(surplus_w=900.0, current_a=900 / AMP_W, alone_a=0.0, start_s=60.0, stop_s=60.0)
MUCH_SUN = CarSun(surplus_w=2300.0, current_a=10.0, alone_a=10.0, start_s=60.0, stop_s=60.0)


@pytest.fixture
async def rt(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory):  # noqa: F811
    """A charger of 6 to 16 A on one phase, smart, long since started, at a normal price, without a plan."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers.values()))
    rt.import_price, rt.export_price, rt.plan_error, rt._start_t = 0.25, 0.10, None, NOW - 1e5
    ch.conf = {**ch.conf, "ev_sun_past_goal": False, "ev_hard_limit": 100}
    ch.mode, ch.price_cap, ch.priority_kwh, ch.min_soc, ch.charge_on, ch.trip = "smart", 0.0, 0.0, 0.0, False, None
    ch.plan_power, ch.slot_hold, ch.latest_start, ch.session_start, ch.current_a = [], None, None, NOW - 7200, 0.0
    ch.controller.limits.min_current_a, ch.controller.limits.max_current_a = 6.0, 16.0
    _soc(ch, 50.0)
    return rt


def _soc(ch, pct: float | None) -> None:
    ch.soc.anchor_soc = pct


def _wants(rt, seen=IDLE, sun=NO_SUN, target_reached=False) -> tuple[float, str, str]:
    want = rt._charger_wants(NOW, next(iter(rt.chargers.values())), seen, sun, target_reached, AMP_W)
    return want.current_a, want.reason, want.phases


async def test_every_reason_with_its_current_and_what_it_asks_of_the_phases(rt) -> None:
    ch = next(iter(rt.chargers.values()))
    quarter = [(NOW - 60, NOW + 840, 2300.0)]

    def case(expected, *, seen=IDLE, sun=NO_SUN, target_reached=False, soc=50.0, rt_values=(), conf=(), **values) -> None:
        keep = {k: getattr(ch, k) for k in values}, ch.conf, {k: getattr(rt, k) for k, _v in rt_values}
        for k, v in values.items():
            setattr(ch, k, v)
        for k, v in rt_values:
            setattr(rt, k, v)
        ch.conf = {**ch.conf, **dict(conf)}
        _soc(ch, soc)
        try:
            assert _wants(rt, seen, sun, target_reached) == expected, (expected, values)
        finally:
            for k, v in keep[0].items():
                setattr(ch, k, v)
            for k, v in keep[2].items():
                setattr(rt, k, v)
            ch.conf, ch.slot_hold, ch.limit_hold = keep[1], None, False

    case((0.0, "hard_limit", KEEP), soc=85.0, conf={"ev_hard_limit": 80}.items())
    case((16.0, "below_min_soc", FULL), min_soc=60.0)
    case((16.0, "charge_on", FULL), charge_on=True, target_reached=True)
    case((16.0, "priority_kwh", FULL), soc=None, priority_kwh=2.0, session_kwh=1.0)
    case((16.0, "negative_price", FULL), rt_values=[("import_price", -0.01)])
    # only what would be delivered costs money: that much, on the phases it takes
    case((10.0, "negative_price", SUN), sun=MUCH_SUN, rt_values=[("export_price", -0.01)])
    case((0.0, "full", KEEP), mode="solar", soc=99.6, sun=MUCH_SUN)
    case((10.0, "solar", SUN), mode="solar", sun=MUCH_SUN)
    case((WEAK_SUN.current_a, "solar", SUN), mode="solar", sun=WEAK_SUN)
    case((0.0, "target_reached", KEEP), target_reached=True, sun=MUCH_SUN)
    past = {"ev_sun_past_goal": True}.items()
    case((10.0, "solar", SUN), target_reached=True, sun=MUCH_SUN, conf=past)
    case((0.0, "target_reached", SUN), target_reached=True, conf=past)  # the sun that may come: on which phases
    case((16.0, "normal", FULL), mode="normal")
    case((16.0, "fast", FULL), mode="fast")
    case((10.0, "planned", POWER), plan_power=quarter)
    case((16.0, "planned", POWER), plan_power=[(NOW - 60, NOW + 840, 16 * AMP_W + 5)])  # a rounding difference
    case((6.0, "planned", POWER), plan_power=[(NOW - 60, NOW + 840, 300.0)])  # never under the charger's least
    case((10.0, "solar", SUN), sun=MUCH_SUN)
    case((0.0, "waiting_for_cheap_slot", SUN))
    late = {"rt_values": [("plan_error", "no prices")], "latest_start": NOW - 1}
    case((16.0, "no_plan", FULL), **late)
    # a price limit: only the sun, and no charging from the grid at a price that is not known
    for values in ({"mode": "normal"}, {"mode": "fast"}, {"plan_power": quarter}):
        case((0.0, "price_above_cap", SUN), price_cap=0.20, **values)
        case((10.0, "solar", SUN), price_cap=0.20, sun=MUCH_SUN, **values)
        case((0.0, "price_above_cap", SUN), price_cap=0.50, rt_values=[("import_price", None)], **values)
    case((16.0, "charge_on", FULL), price_cap=0.20, charge_on=True)
    # the sun can give more than is set for the charger
    case((16.0, "solar", SUN), mode="solar", sun=CarSun(9000.0, 39.0, 39.0, 60.0, 60.0))


def test_a_decision_always_says_what_it_asks_of_the_phases() -> None:
    with pytest.raises(TypeError):
        ChargerWant(0.0, "a new reason")  # type: ignore[call-arg]
    assert [f.name for f in fields(ChargerWant)] == ["current_a", "reason", "phases"]


async def test_just_started_what_charges_goes_on_until_there_is_a_plan_or_a_price(rt) -> None:
    ch = next(iter(rt.chargers.values()))
    rt._start_t, rt.plan, ch.current_a = NOW - FIRST_PLAN_WAIT_S + 1, None, 12.0
    assert _wants(rt, DRAWS) == (12.0, "planned", POWER)
    ch.price_cap, rt.import_price = 0.20, None
    assert _wants(rt, DRAWS) == (12.0, "planned", POWER)
    rt._start_t -= 2
    assert _wants(rt, DRAWS) == (0.0, "waiting_for_cheap_slot", SUN)


async def test_the_quarter_it_charges_in_is_kept_for_its_session_only(rt) -> None:
    ch = next(iter(rt.chargers.values()))
    quarter = (NOW - 60, NOW + 840, 2300.0)
    ch.plan_power = [quarter]
    assert rt._planned_w(NOW, ch, IDLE, False, AMP_W) == 2300.0 and ch.slot_hold is None  # it does not charge yet
    assert rt._planned_w(NOW, ch, DRAWS, False, AMP_W) == 2300.0 and ch.slot_hold == (*quarter, ch.session_start)
    ch.plan_power = []
    assert rt._planned_w(NOW + 800, ch, DRAWS, False, AMP_W) == 2300.0
    assert rt._planned_w(NOW + 840, ch, DRAWS, False, AMP_W) == 0.0 and ch.slot_hold is None
    ch.slot_hold, ch.session_start = (*quarter, ch.session_start), NOW - HOLD_SETTLE_S - 5
    assert rt._planned_w(NOW, ch, DRAWS, False, AMP_W) == 0.0 and ch.slot_hold is None


async def test_the_lead_before_a_planned_quarter(rt) -> None:
    ch = next(iter(rt.chargers.values()))
    ch.start_lag_s, ch.plan_power = 20.0, [(NOW + 20, NOW + 920, 2300.0)]
    assert rt._planned_w(NOW - 1, ch, IDLE, False, AMP_W) == 0.0
    assert rt._planned_w(NOW, ch, IDLE, False, AMP_W) == 2300.0
    assert rt._planned_w(NOW, ch, DRAWS, False, AMP_W) == 0.0  # it charges already: nothing to start


async def test_the_surplus_a_car_may_have(rt) -> None:
    """On the meter: 1000 W delivered while the car takes 2000 W; the battery takes 500 W of the sun, or gives it."""
    ch, sid = next(iter(rt.chargers.values())), next(iter(rt.chargers))
    rt._sun_avail, rt._battery_sun_room = None, lambda _now, _w: 300.0

    def surplus(battery_w: float, *, first: bool, helps: bool = False) -> float:
        ch.conf = {**ch.conf, "ev_solar_priority": first}
        rt.battery.conf = {**rt.battery.conf, "battery_charges_car": helps}
        return rt._surplus_for_car(NOW, ch, -1000.0, battery_w, 2000.0)

    assert surplus(500.0, first=True) == 3500.0
    assert surplus(500.0, first=False) == 2700.0  # less what the battery can still take
    assert surplus(-500.0, first=True) == 2500.0  # what the battery gives is no sun
    assert surplus(-500.0, first=True, helps=True) == 3000.0
    # the order set: what those before it left, its own power once
    rt._sun_avail, rt._sun_counted = {sid: 1200.0}, set()
    assert surplus(0.0, first=False) == 3200.0
    rt._sun_counted = {sid}
    assert surplus(0.0, first=False) == 1200.0
    assert surplus(-500.0, first=False, helps=True) == 1700.0


async def test_what_a_session_costs_by_where_its_energy_came_from(rt) -> None:
    ch = next(iter(rt.chargers.values()))
    ch.connected, ch.adapter.power_w = True, lambda: 4000.0
    ch.session_kwh = ch.session_cost = ch.session_solar_kwh = 0.0
    rt.battery.ledger = SimpleNamespace(average=0.15)
    rt._add_to_session(ch, 1.0, 2000.0, -1000.0)  # half from the grid, a quarter from the battery, a quarter sun
    assert ch.session_kwh == 1.0 and ch.session_solar_kwh == pytest.approx(0.25)
    assert ch.session_cost == pytest.approx(0.5 * 0.25 + 0.25 * 0.15 + 0.25 * 0.10)
    # charged while Home Assistant was away: all from the grid, at the last price known
    ch.session_energy.caught_up, ch.session_prices, rt.import_price = True, [(NOW - 900, 0.30)], None
    ch.session_cost = ch.session_solar_kwh = 0.0
    rt._add_to_session(ch, 2.0, -3000.0, 0.0)
    assert ch.session_cost == pytest.approx(0.60) and ch.session_solar_kwh == 0.0


async def test_charging_on_ends_when_the_car_takes_nothing_more(rt) -> None:
    ch = next(iter(rt.chargers.values()))
    ch.charge_on, ch.charge_on_idle_s, ch.current_a = True, CHARGE_ON_DONE_S - 1, 16.0
    ch.controller.last_change_t = NOW - 1000
    rt._watch_charge_on(NOW, ch, ChargerReading(None, 100.0, True, 0.0), 1.0)
    assert ch.charge_on and CHARGE_ON_DONE_S - 1 < ch.charge_on_idle_s < CHARGE_ON_DONE_S  # only a meter in steps: slower
    rt._watch_charge_on(NOW, ch, IDLE, 1.0)
    assert not ch.charge_on and ch.charge_on_idle_s == 0.0
    ch.charge_on, ch.charge_on_idle_s = True, CHARGE_ON_DONE_S - 1
    rt._watch_charge_on(NOW, ch, ChargerReading(CHARGING_W, None, False, 0.0), 1.0)
    assert ch.charge_on and ch.charge_on_idle_s == 0.0
