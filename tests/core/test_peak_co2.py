"""The month's highest quarter, planning on clean power and the import limit a car's goal needs."""

from core.appliance import Job, RunProfile
from core.battery_plan import BatterySpec
from core.co2 import mean_g, surcharge, weight
from core.consumption import ConsumptionForecast
from core.ev import EVPlanRequest
from core.grid import GridConnection
from core.month_peak import MonthPeak
from core.planner import ApplianceInput, EVInput, PlannerConfig, goal_import_w, make_plan
from core.tariff import DynamicTariff

H = 3600.0
T0 = 1_760_000_400.0 // 3600 * 3600


def test_a_quarter_above_the_floor_becomes_the_peak():
    p = MonthPeak(floor_w=2500)
    found = []
    for s in range(0, 1800, 5):
        w = 4000 if s < 900 else 1000
        if (x := p.step(T0 + s, 5, w, "2026-01")) is not None:
            found.append(x)
    p.step(T0 + 1800, 5, 1000, "2026-01")
    assert [x["w"] for x in found] == [4000] and found[0]["before_w"] == 2500
    assert p.limit_w() == 4000  # staying under it costs nothing more
    assert p.limit_w("2026-02") == 2500  # a new month starts over
    q = MonthPeak(floor_w=2500)
    q.restore(p.to_dict(), T0 + 1800)
    assert q.limit_w() == 4000


def test_room_shrinks_after_a_kettle():
    p = MonthPeak(floor_w=2500)
    for s in range(0, 300, 5):
        p.step(T0 + s, 5, 2000, "2026-01")
    assert p.room_w(T0 + 300) == 2500  # on track: the limit itself, never more
    for s in range(300, 600, 5):
        p.step(T0 + s, 5, 5000, "2026-01")
    assert 0 < p.room_w(T0 + 600) < 1000


def test_a_quarter_hardly_measured_is_no_peak():
    p = MonthPeak(floor_w=2500)
    p.step(T0, 5, 9000, "2026-01")
    assert p.step(T0 + 900, 5, 100, "2026-01") is None and p.peak_w("2026-01") is None


def _plan(cfg: PlannerConfig, limit: float | None = None, battery: BatterySpec | None = None, **kw):
    blocks = [(T0 + k * H, T0 + (k + 1) * H, 0.30 if k % 2 else 0.25) for k in range(24)]
    return make_plan(T0, DynamicTariff(import_blocks=blocks, export_blocks=[(a, b, 0.05) for a, b, _ in blocks]),
                     ConsumptionForecast(fallback_w=300, extra_pct=0), None,
                     GridConnection(phases=3, fuse_a=25, import_limit_w=limit), battery, config=cfg, **kw)


def test_the_limit_a_goal_needs():
    ev = [EVInput("car", EVPlanRequest(30.0, T0 + 8 * H, 1400, 11000), goal=True)]
    need = goal_import_w(lambda w: _plan(PlannerConfig(slot_s=3600), w, evs=ev), 2500, 17250)
    assert 30 / 8 * 1000 <= need <= 30 / 8 * 1000 + 700  # spread over the night: no more than it takes
    small = [EVInput("car", EVPlanRequest(8.0, T0 + 8 * H, 1400, 11000), goal=True)]
    assert goal_import_w(lambda w: _plan(PlannerConfig(slot_s=3600), w, evs=small), 2500, 17250) is None


def test_clean_hours_win_and_the_costs_stay_real():
    grams = [(T0 + k * H, T0 + (k + 1) * H, 100.0 if 10 <= k < 14 else 450.0) for k in range(24)]
    ev = [EVInput("car", EVPlanRequest(20.0, T0 + 20 * H, 1400, 5500))]
    job = ApplianceInput("dish", Job("j", T0, T0 + 23 * H, H, 1.0), RunProfile(H, 1.0))
    plain = _plan(PlannerConfig(slot_s=3600), evs=ev)
    per_kg = weight("clean", 0, [0.25, 0.30], [v for _a, _b, v in grams])
    clean = _plan(PlannerConfig(slot_s=3600, surcharge=surcharge(grams, per_kg)), evs=ev, appliances=[job],
                  battery=BatterySpec(10, 50))
    on = [k for k, w in enumerate(clean.ev["car"].power_by_slot) if w > 0]
    assert on == [10, 11, 12, 13] and on != [k for k, w in enumerate(plain.ev["car"].power_by_slot) if w > 0]
    assert {round(s.import_price, 4) for s in clean.slots} == {0.25, 0.30}
    assert {round(d.import_price, 4) for d in clean.battery.dispatch} == {0.25, 0.30}
    assert clean.ev["car"].cost <= 20.0 * 0.30 + 0.01
    best, first = clean.appliances["dish"]
    assert 10 <= (best.start - T0) / H < 14 and best.cost <= 0.30 and first.cost <= 0.30
    assert clean.battery.cost < 40 * 0.30


def test_weights():
    assert weight("off", 0.1, [0.2, 0.3], [100, 400]) == 0
    assert weight("mix", 0.1, [0.2, 0.3], [100, 400]) == 0.1
    assert weight("clean", 0.1, [0.2, 0.3], [100, 102]) == 0  # equally clean: the price decides
    assert weight("clean", 0, [0.3, 0.3], [100, 400]) > 0  # a fixed price too
    assert [round(v, 4) for _a, _b, v in surcharge([(0, 1, 200.0), (1, 2, 300.0)], 0.1)] == [0.0, 0.01]
    assert mean_g([(0, H, 100.0), (H, 2 * H, 300.0)], [(0, 2 * H, 1000.0)]) == 200.0
