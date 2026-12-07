from datetime import datetime

from core.appliance import (
    JOB_DONE, JOB_EXPIRED, JOB_RUNNING, JOB_STARTING, JOB_UNCERTAIN, PROFILE_HEAT_FIRST, Job, JobTracker,
    LearnedProfile, RunProfile, TrackerConfig, TrackerInputs, best_start,
)
from core.battery_plan import BatterySpec
from core.consumption import ConsumptionForecast
from core.ev import EVPlanRequest
from core.grid import GridConnection
from core.planner import ApplianceInput, EVInput, make_plan
from core.solar import SolarForecast, blocks_from_attributes, blocks_from_energy_platform
from core.tariff import DynamicTariff
from core.timeline import Slot

H = 3600.0


def test_heat_first_profile_energy_is_conserved():
    p = RunProfile(duration_s=7200, energy_kwh=1.0, shape=PROFILE_HEAT_FIRST)
    total = sum(p.power_between(0, t, t + 60) * 60 for t in range(0, 7200, 60)) / 3_600_000
    assert abs(total - 1.0) < 1e-9
    assert p.peak_w > 3000


def test_best_start_finds_cheap_window_and_honours_deadline():
    slots = [Slot(i * H, (i + 1) * H, p, 0.0, load_w=300) for i, p in enumerate([0.4, 0.4, 0.1, 0.1, 0.05, 0.05])]
    prof = RunProfile(duration_s=2 * H, energy_kwh=2.0)
    best, first = best_start(slots, prof, earliest=0, finish_by=4 * H, max_import_w=10000)
    assert best.start == 2 * H
    assert abs(best.cost - 0.2) < 1e-9 and abs(first.cost - 0.8) < 1e-9
    none, _ = best_start(slots, prof, earliest=0, finish_by=1 * H, max_import_w=10000)
    assert none is None


def test_best_start_skips_overload():
    slots = [Slot(i * H, (i + 1) * H, p, 0.0, load_w=w) for i, (p, w) in enumerate([(0.4, 300), (0.1, 5000), (0.3, 300)])]
    prof = RunProfile(duration_s=H, energy_kwh=2.0)
    best, _ = best_start(slots, prof, earliest=0, finish_by=3 * H, max_import_w=5750, step_s=H)
    assert best.start == 2 * H


def test_job_tracker_happy_path_and_learning():
    tr = JobTracker(TrackerConfig(confirm_timeout_s=60, end_debounce_s=120))
    job = Job("j1", earliest_start=0, finish_by=10 * H, duration_s=H, energy_kwh=1, planned_start=100)
    assert tr.step(job, TrackerInputs(50, ready=True, running=False)) is None
    assert tr.step(job, TrackerInputs(100, ready=True, running=False)) == "start"
    assert job.status == JOB_STARTING
    tr.step(job, TrackerInputs(110, ready=True, running=True, power_w=2000))
    assert job.status == JOB_RUNNING
    for t in range(111, 111 + 1800, 10):
        tr.step(job, TrackerInputs(t, ready=True, running=True, power_w=2000))
    for t in range(1911, 1911 + 200, 10):
        tr.step(job, TrackerInputs(t, ready=True, running=False, power_w=0))
    assert job.status == JOB_DONE
    assert 0.9 < job.measured_kwh < 1.1
    lp = LearnedProfile()
    lp.add(job.measured_kwh, job.ended_t - job.started_t, job.curve_w)
    prof = lp.profile(RunProfile(3600, 2.0))
    assert abs(prof.energy_kwh - job.measured_kwh) < 1e-9 and prof.curve_w


def test_job_tracker_uncertain_and_expired():
    tr = JobTracker(TrackerConfig(confirm_timeout_s=60, start_window_s=300))
    job = Job("j", 0, 5 * H, H, 1, planned_start=0)
    tr.step(job, TrackerInputs(0, ready=True, running=False))
    tr.step(job, TrackerInputs(61, ready=True, running=False))
    assert job.status == JOB_UNCERTAIN
    job2 = Job("k", 0, 2 * H, H, 1, planned_start=0)
    tr.step(job2, TrackerInputs(10, ready=False, running=False))
    tr.step(job2, TrackerInputs(H + 1, ready=False, running=False))
    assert job2.status == JOB_EXPIRED


def test_job_without_running_detection_ends_after_duration():
    tr = JobTracker(TrackerConfig())
    job = Job("j", 0, 5 * H, 600, 1, planned_start=0)
    assert tr.step(job, TrackerInputs(0, ready=True, running=None)) == "start"
    tr.step(job, TrackerInputs(6, ready=True, running=None))
    assert job.status == JOB_RUNNING
    assert tr.step(job, TrackerInputs(700, ready=True, running=None)) == "stop"
    assert job.status == JOB_DONE


def test_consumption_forecast_weights():
    fc = ConsumptionForecast(timezone="UTC", weekday_weight=2, recent_weight=1, extra_pct=0, fallback_w=111)
    monday = datetime.fromisoformat("2026-12-07T00:00:00+00:00").timestamp()
    rows = []
    for d in range(1, 15):
        day = monday - d * 86400
        weekday_same = d % 7 == 0
        rows.append((day + 18 * H, 1000.0 if weekday_same else 400.0))
    fc.load_history(rows)
    prof = fc.profile("2026-12-07")
    # 2 same-weekday days (weight 2) at 1000, 12 others at 400
    assert abs(prof[18] - (2 * 2 * 1000 + 12 * 400) / 16) < 1e-9
    assert prof[3] is None
    assert fc.power_at(monday + 3 * H) == 111


def test_solar_sources_and_combination():
    a = blocks_from_energy_platform({"wh_hours": {"2026-06-01T12:00:00+00:00": 3000, "2026-06-01T13:00:00+00:00": 2000}})
    b = blocks_from_attributes({"detailedForecast": [
        {"period_start": "2026-06-01T12:00:00+00:00", "pv_estimate": 2.0},
        {"period_start": "2026-06-01T12:30:00+00:00", "pv_estimate": 2.0},
    ]})
    t = datetime.fromisoformat("2026-06-01T12:00:00+00:00").timestamp()
    assert SolarForecast([a, b], "mean").mean_power(t, t + 1800) == 2500
    assert SolarForecast([a, b], "min").mean_power(t, t + 1800) == 2000
    assert SolarForecast([a, b], "first").mean_power(t, t + 1800) == 3000
    assert SolarForecast([a, b], "mean", scale=0.5).mean_power(t, t + 1800) == 1250
    c = blocks_from_attributes({"wh_period": {"2026-06-01T12:00:00+00:00": 500, "2026-06-01T12:15:00+00:00": 250}})
    assert c[0][2] == 2000 and c[0][1] - c[0][0] == 900


def test_make_plan_end_to_end():
    start = 0.0
    prices = [0.40, 0.40, 0.10, 0.10, 0.10, 0.45, 0.45, 0.45]
    tariff = DynamicTariff(import_blocks=[(start + i * H, start + (i + 1) * H, p) for i, p in enumerate(prices)])
    cons = ConsumptionForecast(timezone="UTC", extra_pct=0, fallback_w=500)
    grid = GridConnection(phases=1, fuse_a=25, voltage=230, safety_margin_a=0)
    bat = BatterySpec(capacity_kwh=5, soc=10, max_charge_w=2500, max_discharge_w=2500, charge_efficiency=0.95,
                      discharge_efficiency=((0, 0.95),), energy_step_kwh=0.1)
    ev = EVInput("ev1", EVPlanRequest(energy_kwh=7, deadline=5 * H, min_power_w=1400, max_power_w=3700), protected=True)
    washer = ApplianceInput("washer", Job("w", 0, 8 * H, 2 * H, 1.5), RunProfile(2 * H, 1.5))
    plan = make_plan(10.0, tariff, cons, SolarForecast(), grid, bat, [ev], [washer])
    assert plan.valid and plan.battery.valid
    ev = dict(zip([s.start for s in plan.slots], plan.ev["ev1"].power_by_slot))
    cheap = [w for t, w in ev.items() if 2 * H <= t < 5 * H]
    assert sum(w for t, w in ev.items() if t >= 5 * H) == 0
    assert sum(w for t, w in ev.items() if t < 2 * H) == 0
    assert abs(sum(cheap) * 0.25 / 1000 - 7) < 1e-6
    best, first = plan.appliances["washer"]
    assert 2 * H <= best.start <= 3 * H
    # battery charges in the cheap hours and never feeds the EV
    for s, d in zip(plan.slots, plan.battery.dispatch):
        assert d.grid_w >= s.fixed_load_w - 1e-6
    acts = {d.start: d.action for d in plan.battery.dispatch}
    assert any(a == "charge_grid" for t, a in acts.items() if 2 * H <= t < 5 * H)
    assert any(a == "discharge" for t, a in acts.items() if t >= 5 * H)
    assert plan.battery.cost < plan.battery.cost_without_battery
