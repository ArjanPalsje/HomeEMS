"""Room in the battery for sun the forecast did not see coming."""

import math

from core.battery_plan import BatterySpec, optimise
from core.planner import PlannerConfig, make_plan
from core.consumption import ConsumptionForecast
from core.grid import GridConnection
from core.solar import SolarForecast, SourceTracker
from core.sun_room import SunRun, curves, past_ratios, sun_runs
from core.tariff import DynamicTariff
from core.timeline import Slot

Q = 900.0
WILD = [2.8, 0.6, 1.1, 0.4, 1.9, 2.4, 0.8, 1.3]


def _slots(day_price=0.16, sun=600.0, export=-0.005, n=96):
    """From 22:00: a cheap night, a winter day with hardly any surplus forecast, a dear evening."""
    out = []
    for i in range(n):
        h = (i / 4 + 22) % 24
        price = 0.13 if h < 6 or h >= 23 else day_price if h < 16 else 0.30
        solar = max(0.0, sun * math.sin((h - 8) / 8 * math.pi)) if 8 < h < 16 else 0.0
        out.append(Slot(i * Q, (i + 1) * Q, price, export, load_w=450, solar_w=solar))
    return out


def _bat(**kw):
    return BatterySpec(**{"capacity_kwh": 7, "soc": 48, "max_charge_w": 3500, "max_discharge_w": 3500, **kw})


def _morning(slots, ratios, battery=None):
    """The state of charge when the sun comes up, without and with the ways the day can go."""
    runs = sun_runs(slots, curves(slots, SolarForecast(), {}, ratios)) if ratios is not None else []
    plan = optimise(slots, battery or _bat(), 17000, 17000, runs)
    assert plan.valid
    return plan.dispatch[40].soc  # 08:00


def test_room_follows_how_uncertain_the_sun_is_and_what_waiting_costs():
    plain, wild, steady = (_morning(_slots(), r) for r in (None, WILD, [1.0, 0.95, 1.05, 1.0, 1.0, 0.98, 1.02]))
    assert wild < plain - 15 and wild < steady  # power by day costs little more: wait and see
    dear = _morning(_slots(day_price=0.29), WILD)
    assert dear > wild + 15  # by day nearly as dear as in the evening: buy more at night


def test_no_room_when_the_grid_pays_as_much_as_the_night_costs():
    slots = _slots(day_price=0.25, export=0.129)
    assert _morning(slots, WILD) >= _morning(slots, None) - 5


def test_the_sun_that_comes_is_taken_and_a_grey_day_still_fills_the_battery():
    slots = _slots()
    runs = sun_runs(slots, curves(slots, SolarForecast(), {}, WILD))
    plan = optimise(slots, _bat(), 17000, 17000, runs)
    room = 7 * (100 - plan.dispatch[40].soc) / 100
    assert room > 2.5
    # it stays away: bought by day for the evening after all, never at the evening price
    evening = sum(d.grid_w * 0.25 / 1000 for d in plan.dispatch if d.import_price > 0.25)
    assert evening < 0.3


def test_every_level_keeps_more_room_than_the_one_before():
    noticed = []
    for price, sun in ((0.16, 1200.0), (0.18, 600.0), (0.21, 1200.0), (0.25, 1200.0)):
        slots = _slots(day_price=price, sun=sun)
        ways = curves(slots, SolarForecast(), {}, WILD)
        soc = [optimise(slots, _bat(), 17000, 17000, runs).dispatch[40].soc
               for runs in ([], *(sun_runs(slots, ways, level=k) for k in ("normal", "more", "much_more")))]
        assert soc[0] >= soc[1] >= soc[2] >= soc[3] and soc[0] > soc[3] + 15
        noticed.append((soc[1] - soc[2], soc[2] - soc[3]))
    assert max(a for a, _b in noticed) > 5 and max(b for _a, b in noticed) > 5  # choices that are noticed
    for level in ("normal", "more", "much_more"):
        assert abs(sum(p for p, _c in sun_runs(slots, ways, level=level)[0].cases) - 1) < 1e-9
    assert sun_runs(slots, ways, level="normal") == sun_runs(slots, ways) == sun_runs(slots, ways, level="little")


def test_one_certain_way_gives_the_same_plan_as_the_forecast():
    slots = _slots()
    sun = tuple(s.solar_w for s in slots[41:72])
    a, b = optimise(slots, _bat(), 17000, 17000), optimise(slots, _bat(), 17000, 17000, [SunRun(41, 72, ((0.5, sun), (0.5, sun)))])
    assert abs(a.cost - b.cost) < 1e-6 and [round(d.soc, 6) for d in a.dispatch] == [round(d.soc, 6) for d in b.dispatch]


def test_the_ways_a_day_can_go_keep_their_mean_and_their_order():
    slots = _slots(n=192)
    ways = curves(slots, SolarForecast(), {}, WILD)
    runs = sun_runs(slots, ways)
    assert len(runs) == 2  # today and tomorrow apart
    for run in runs:
        assert abs(sum(p for p, _c in run.cases) - 1) < 1e-9
        sums = [sum(c) for _p, c in run.cases]
        assert sums == sorted(sums) and sums[0] < sums[-1]
        total = sum(p for p, _c in ways)
        mean = sum(p * sum(c[run.first:run.last]) for p, c in ways) / total
        assert abs(sum(sums) / len(sums) - mean) < 1e-6 * mean


def test_every_source_is_a_way_and_what_is_measured_now_brings_them_together():
    slots = _slots()
    a = [(s.start, s.end, 1000.0) for s in slots[44:68]]
    b = [(s.start, s.end, 3000.0) for s in slots[44:68]]
    fc = SolarForecast([a, b], names=["A", "B"], scale=0.5)
    ways = curves(slots, fc, {"A": 1.0, "B": 0.5}, [1.0] * 7)
    assert [w[1][50] for w in ways[:2]] == [500.0, 750.0]  # with its own correction and the scale
    known = curves(slots, fc, {}, [1.0] * 7, lambda t: 1.0)
    assert all(abs(c[50] - slots[50].solar_w) < 1e-9 for _p, c in known)
    parts = curves(slots, SolarForecast([a, b], "sum", names=["A", "B"]), {}, [1.0] * 7)
    assert len(parts) == 7  # a roof each: one of them is not a way the day can go


def test_past_days():
    days = {"2026-12-01": (3.0, 8.4), "2026-12-02": (4.0, 2.0), "2026-12-03": (0.1, 0.1), "2026-12-04": (1.0, 1.0)}
    r = past_ratios(days, "2026-12-04")
    assert len(r) == 2 and r[0] > 2.5 and r[1] < 0.6
    t = SourceTracker()
    for day, m, cut in (("a", 5.0, False), ("b", 5.0, True)):
        t.forecast(day, "A", 2.0), t.forecast(day, "B", 4.0), t.measured(day, m, 24, cut)
    assert t.outcomes({"A": 1.0, "B": 0.5}) == {"a": (2.0, 5.0)}  # a day with the inverter limited says nothing
    assert t.outcomes({"A": 1.5, "B": 1.0}, "A")["a"][0] == 3.0
    assert t.outcomes({"A": 1.0, "B": 1.0}, None, "sum")["a"][0] == 6.0


def test_in_the_whole_plan():
    prices = [(s.start, s.end, s.import_price) for s in _slots()]
    tariff = DynamicTariff(import_blocks=prices, export_blocks=[(a, b, -0.005) for a, b, _p in prices])
    solar = SolarForecast([[(s.start, s.end, s.solar_w) for s in _slots()]])
    cons = ConsumptionForecast(timezone="UTC", extra_pct=0, fallback_w=450)
    grid = GridConnection(phases=3, fuse_a=25, voltage=230, safety_margin_a=0)

    def plan(ways):
        return make_plan(0.0, tariff, cons, solar, grid, _bat(), config=PlannerConfig(sun_ways=ways))

    off, on = plan(None), plan(lambda slots: curves(slots, solar, {}, WILD))
    assert off.sun_room is None and on.sun_room["room_kwh"] > 2
    assert on.sun_room["high_kwh"] > on.sun_room["expected_kwh"]
