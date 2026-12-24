from datetime import date, timedelta

from core.battery_plan import BatterySpec
from core.consumption import ConsumptionForecast
from core.ev import EVPlanRequest
from core.grid import GridConnection
from core.planner import EVInput, make_plan
from core.report import EnergyLedger
from core.solar import SolarForecast, SolarLearner
from core.tariff import DynamicTariff

H = 3600.0


def _sunny_plan(priority: bool):
    # 0-2 h sun (3 kW): about enough for the home battery alone; import 0.30 by day, 0.20 later; export 0.05
    prices = [0.30] * 6 + [0.20] * 6
    tariff = DynamicTariff(import_blocks=[(i * H, (i + 1) * H, p) for i, p in enumerate(prices)],
                           export_blocks=[(i * H, (i + 1) * H, 0.05) for i in range(len(prices))])
    cons = ConsumptionForecast(timezone="UTC", extra_pct=0, fallback_w=300)
    grid = GridConnection(phases=1, fuse_a=25, voltage=230, safety_margin_a=0)
    sun = SolarForecast([[(0.0, 2 * H, 3000.0)]])
    bat = BatterySpec(capacity_kwh=5, soc=10, max_charge_w=2500, max_discharge_w=2500, charge_efficiency=0.95,
                      discharge_efficiency=((0, 0.95),), energy_step_kwh=0.1, allow_grid_charge=False)
    ev = EVInput("ev", EVPlanRequest(energy_kwh=6, deadline=12 * H, min_power_w=1400, max_power_w=3700),
                 solar_priority=priority)
    return make_plan(0.0, tariff, cons, sun, grid, bat, [ev])


def test_solar_surplus_goes_to_the_home_battery_first():
    plan = _sunny_plan(False)
    assert plan.valid and plan.battery.valid
    def stored(p):
        return sum(d.solar_charge_w for d in p.battery.dispatch if d.start < 2 * H) * 0.25 / 1000

    def car_sun(p):
        return sum(w for s, w in zip(p.slots, p.ev["ev"].power_by_slot) if s.start < 2 * H) * 0.25 / 1000

    assert stored(plan) > 4.0  # the battery is (nearly) filled by the sun
    assert car_sun(plan) < 1.5  # the car gets what is left
    assert abs(sum(plan.ev["ev"].power_by_slot) * 0.25 / 1000 - 6) < 1e-6  # and still gets its energy
    # the car's own priority takes the sun first
    prio = _sunny_plan(True)
    assert car_sun(prio) > 4.0 and stored(prio) < 1.5

def test_learner_lasting_factor_and_nowcast():
    sl = SolarLearner()
    d0 = date(2026, 6, 1)
    for k in range(8):  # the panels give 20 % more than forecast, every day
        day = (d0 + timedelta(days=k)).isoformat()
        for q in range(24):
            sl.observe(day, k * 86400 + q * 900, 2000.0, 2400.0)
    assert abs(sl.factor() - 1.2) < 1e-6
    assert abs(sl.factor(today=(d0 + timedelta(days=7)).isoformat()) - 1.2) < 1e-6
    # today it is much darker than forecast: the next hours follow, later fades back to the lasting factor
    now = 9 * 86400 + 12 * H
    for q in range(6):
        sl.observe("2026-06-10", now - (6 - q) * 900, 2000.0, 1000.0)
    n = sl.nowcast(now)
    assert abs(n - 0.5) < 1e-6
    f = sl.factor("2026-06-10")
    assert abs(sl.scale_at(now, now, f, n) - 0.5) < 1e-6
    assert abs(sl.scale_at(now + 2 * H, now, f, n) - (f + (0.5 - f) / 2)) < 1e-6
    assert abs(sl.scale_at(now + 24 * H, now, f, n) - f) < 0.01
    back = SolarLearner()
    back.restore(sl.to_dict())
    assert back.factor("2026-06-10") == f and back.nowcast(now) == n


def test_learner_needs_sun_and_days():
    sl = SolarLearner()
    sl.observe("2026-01-01", 0.0, 100.0, 50.0)
    assert sl.factor() == 1.0 and sl.nowcast(900.0) is None
    for k in range(2):  # two days: halfway is trusted less than a week
        for q in range(16):
            sl.observe(f"2026-01-0{k + 2}", k * 86400 + q * 900, 1000.0, 2000.0)
    assert 1.0 < sl.factor() < 2.0


def test_forecast_correction_and_empty_source_left_out():
    good = [(0.0, 4 * H, 2000.0)]
    dead = [(0.0, 4 * H, 0.0)]
    fc = SolarForecast([good, dead], names=["A", "B"])
    assert fc.mean_power(0, 900) == 1000.0
    assert fc.drop_empty(0, 24 * H) == ["B"]
    assert fc.mean_power(0, 900) == 2000.0 and fc.names == ["A"]
    fc.correction = lambda t: 0.5
    assert fc.mean_power(0, 900) == 1000.0
    assert fc.raw().mean_power(0, 900) == 2000.0
    # nothing to compare: nothing dropped
    assert SolarForecast([dead, dead]).drop_empty(0, 24 * H) == []


def test_ledger_counts_what_the_panels_saved():
    led = EnergyLedger()
    # 1 h: house 500 W, panels 2000 W, battery charging 1000 W, 500 W exported
    led.add("2026-06-01", 3600, -500.0, 1000.0, 2000.0, 0.30, 0.05, None)
    d = led.days["2026-06-01"]
    # without battery: 1500 W exported; without panels as well: 500 W imported
    assert abs(d["sav"] - (-1.5 * 0.05 - (-0.5 * 0.05))) < 1e-9
    assert abs(d["ssav"] - (0.5 * 0.30 + 1.5 * 0.05)) < 1e-9
    tot = led.period(date(2026, 6, 1), date(2026, 6, 2))
    assert abs(tot["tsav"] - (d["sav"] + d["ssav"])) < 1e-9


def _day(k):
    return (date(2026, 12, 1) + timedelta(days=k)).isoformat()


def test_the_closest_solar_source_is_found_and_used():
    """A source that says the same every day is further off than one that follows the weather but reads a third low:
    that one is easy to correct. The combination "best" uses it, with its own correction; the mean until then."""
    from core.solar import SourceTracker

    tr = SourceTracker()
    made = [5.0, 0.6, 3.0, 0.8, 4.0, 1.5, 2.5, 0.5]
    for k, m in enumerate(made):
        if k == 2:
            assert all(r["error_kwh"] is None for r in tr.rank(["flat", "low"]))  # two days: too early to tell
        tr.forecast(_day(k), "flat", 1.6)
        tr.forecast(_day(k), "low", m / 1.5)
        tr.measured(_day(k), m, 24)
    # a day HomeEMS limited the inverter, a half measured one and today say nothing
    for k, (hours, cut) in enumerate([(24, True), (10, False)], 8):
        tr.forecast(_day(k), "low", 9)
        tr.forecast(_day(k), "flat", 1)
        tr.measured(_day(k), 1, hours, cut)
    tr.measured(_day(10), 1, 24)
    tr.forecast(_day(10), "low", 9)
    rank = tr.rank(["flat", "low", "new"], today=_day(10))
    assert [r["name"] for r in rank] == ["low", "flat", "new"] and rank[0]["days"] == 8
    assert rank[0]["error_kwh"] < 0.2 < 1 < rank[1]["error_kwh"] and rank[2]["error_kwh"] is None
    assert abs(rank[0]["factor"] - 1.5) < 0.01
    again = SourceTracker()
    again.restore(tr.to_dict())
    assert again.rank(["flat", "low"], _day(10)) == tr.rank(["flat", "low"], _day(10))

    fc = SolarForecast([[(0, H, 1600)], [(0, H, 1000), (H, 2 * H, 1000)]], "best", 1.0, ["flat", "low"])
    assert fc.mean_power(0, H) == 1300  # nothing known yet: the mean
    fc.ranking = [("low", 1.5), ("flat", 1.0)]
    assert fc.mean_power(0, H) == 1500 and fc.raw().mean_power(0, H) == 1500
    fc.ranking = [("flat", 1.0), ("low", 1.5)]
    assert fc.mean_power(H, 2 * H) == 1500  # the closest one does not cover this hour: the next
