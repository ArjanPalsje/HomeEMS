from dataclasses import replace
from datetime import datetime, timezone

import pytest

from core.appliance import (
    JOB_DONE, JOB_EXPIRED, JOB_FAILED, JOB_RUNNING, JOB_STARTING, JOB_UNCERTAIN, JOB_WAITING, PROFILE_HEAT_FIRST, Job,
    JobTracker, LearnedProfile, RunProfile, TrackerConfig, TrackerInputs, best_start, replaceable,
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
    tr.mark_sent(job, 100)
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


@pytest.mark.parametrize(("away", "restart", "enough"), [
    ((), False, True), ((600, 700), False, True), ((600, 700), True, True),  # a hiccup, a quick restart
    ((600, 1800), False, False), ((600, 1800), True, False),                 # half the run: with a restart in it as well
    ((3000, 9999), False, False), ((0, 1200), False, False),                 # not seen at its end, or at its start
])
def test_a_run_not_measured_in_full_is_known_as_such(away: tuple, restart: bool, enough: bool):
    config = TrackerConfig(end_debounce_s=120)
    tr = JobTracker(config)
    job = Job("j1", earliest_start=0, finish_by=10 * H, duration_s=H, energy_kwh=1, status=JOB_RUNNING, started_t=0)
    for t in range(0, 4000, 10):
        out = bool(away) and away[0] <= t < away[1]
        if restart and t == (away[0] + away[1]) // 2:
            tr, job = JobTracker(config), Job.from_dict(job.to_dict())
        tr.step(job, TrackerInputs(t, ready=True, running=t < 3600, power_w=None if out else 1000.0 if t < 3600 else 0.0))
        if job.status == JOB_DONE:
            break
    assert job.status == JOB_DONE and job.well_measured is enough


def test_a_run_goes_on_over_a_restart_while_its_sensor_is_still_away():
    """Longer than planned, and after the restart the appliance tells nothing for a while: that is no end of the run."""
    tr = JobTracker(TrackerConfig())
    job = Job("j", 0, 10 * H, H, 1, status=JOB_RUNNING, started_t=0)
    for t in range(0, 4000, 10):
        tr.step(job, TrackerInputs(t, ready=True, running=True, power_w=1000.0))
    tr, job = JobTracker(TrackerConfig()), Job.from_dict(job.to_dict())
    assert tr.step(job, TrackerInputs(4060, ready=True, running=None)) is None and job.status == JOB_RUNNING
    assert tr.step(job, TrackerInputs(4060 + 700, ready=True, running=None)) == "stop" and job.status == JOB_DONE


def test_the_time_a_restart_took_is_not_measured():
    """Two minutes of a run of half an hour: too much to learn from it."""
    tr = JobTracker(TrackerConfig())
    job = Job("j", 0, 10 * H, H / 2, 1, status=JOB_RUNNING, started_t=0)
    for t in range(0, 2200, 10):
        if 600 < t < 720:
            continue
        if t == 720:
            tr, job = JobTracker(TrackerConfig()), Job.from_dict(job.to_dict())
        tr.step(job, TrackerInputs(t, ready=True, running=t < 1800, power_w=2000.0 if t < 1800 else 0.0))
    assert job.status == JOB_DONE and job.unmeasured_s == pytest.approx(120, abs=20) and not job.well_measured
    assert job.measured_kwh == pytest.approx((1800 - 120) * 2 / 3600, abs=0.02)


def test_job_tracker_uncertain_and_expired():
    tr = JobTracker(TrackerConfig(confirm_timeout_s=60, start_window_s=300))
    job = Job("j", 0, 5 * H, H, 1, planned_start=0)
    tr.step(job, TrackerInputs(0, ready=True, running=False))
    tr.mark_sent(job, 0)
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
    tr.mark_sent(job, 0)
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


def test_consumption_forecast_older_days_weigh_less():
    fc = ConsumptionForecast(timezone="UTC", group="none", recent_weight=1, extra_pct=0, half_life_days=7,
                             window_days=28)
    monday = datetime.fromisoformat("2026-12-07T00:00:00+00:00").timestamp()
    # 7 days ago: 1000 W (weight 0.5); 14 days ago: 0 W (weight 0.25)
    fc.load_history([(monday - 7 * 86400 + 12 * H, 1000.0), (monday - 14 * 86400 + 12 * H, 0.0)])
    assert abs(fc.profile("2026-12-07")[12] - 1000 * 0.5 / 0.75) < 1e-9


def test_consumption_forecast_follows_live_use():
    fc = ConsumptionForecast(timezone="UTC", extra_pct=0, fallback_w=300, persist_half_life_h=1)
    t = datetime.fromisoformat("2026-12-07T17:00:00+00:00").timestamp()
    assert fc.power_at(t + 900) == 300
    # the last quarter used 1300 W instead of 300: the next hours follow, halving every hour
    fc.observe(t, t + 900, 1300)
    assert abs(fc.power_at(t + 900) - 1300) < 1e-9
    assert abs(fc.power_at(t + 900 + H) - 800) < 1e-9
    assert abs(fc.power_at(t + 900 + 2 * H) - 550) < 1e-9
    assert fc.power_at(t + 900 + 12 * H) == 300
    assert fc.power_at(t - H) == 300  # the past is not changed
    fc.observe(t, t + 900, 0)  # less than expected never goes below zero
    assert fc.power_at(t + 900) == 0
    fc.persist_half_life_h = 0  # not learned: no live correction
    fc.observe(t, t + 900, 1300)
    assert fc.power_at(t + 900) == 300


def _household(days: int, weekend_morning: bool, events: bool, seed: int = 1):
    """Synthetic hourly history: base load, a morning peak at 7 on workdays and at 10 at weekends,
    a level that steps up halfway, and (optionally) random blocks of 2 kW lasting 3 hours."""
    import random

    rnd = random.Random(seed)
    start = datetime.fromisoformat("2026-09-01T00:00:00+00:00").timestamp()
    rows = []
    for d in range(days):
        day = start + d * 86400
        weekend = datetime.fromtimestamp(day).weekday() >= 5
        level = 1.0 if d < days // 2 else 1.6
        event = rnd.randrange(8, 20) if events and rnd.random() < 0.6 else None
        for h in range(24):
            w = 200.0 * level + rnd.uniform(-30, 30)
            peak = 10 if (weekend and weekend_morning) else 7
            if h == peak:
                w += 900
            if event is not None and event <= h < event + 3:
                w += 2000
            rows.append((day + h * H, w))
    return rows


def test_consumption_forecast_learns_weekend_and_trend():
    fc = ConsumptionForecast(timezone="UTC", extra_pct=0)
    fc.load_history(_household(70, weekend_morning=True, events=False))
    settings, info = fc.learn()
    assert settings.group in ("kind", "weekday") and settings.group_weight > 1
    assert settings.half_life_days > 0 or settings.window_days < 56  # the level stepped up: recent days count most
    assert info["mae_w"] < info["mae_start_w"]
    assert info["tested_days"] == 28


def test_consumption_forecast_learns_live_correction_from_events():
    fc = ConsumptionForecast(timezone="UTC", extra_pct=0)
    fc.load_history(_household(70, weekend_morning=False, events=True))
    settings, info = fc.learn()
    assert settings.persist_half_life_h > 0  # a block of extra use keeps going for a while
    assert info["next3h_wh"] < info["next3h_start_wh"]
    quiet = ConsumptionForecast(timezone="UTC", extra_pct=0)
    quiet.load_history(_household(70, weekend_morning=False, events=False))
    assert quiet.learn()[0].persist_half_life_h <= 0.5  # only noise: little or nothing to follow


def test_consumption_reserve_follows_prices_and_learned_spread():
    from core.consumption import ConsumptionSettings, reserve_quantile

    # a big gap between cheap and expensive hours: running short is costly, cover most blocks
    spread = reserve_quantile([0.30] * 8 + [0.45] * 8 + [0.65] * 8, 0.88)
    flat = reserve_quantile([0.30] * 24, 0.88)
    assert spread > 0.8 and flat == 0.5
    assert reserve_quantile([0.3, 0.4], 0.9) is None  # too few prices
    fc = ConsumptionForecast(timezone="UTC", extra_pct=10, fallback_w=1000)
    t = datetime.fromisoformat("2026-12-07T17:00:00+00:00").timestamp()
    assert abs(fc.power_at(t) - 1100) < 1e-9  # not learned: the configured margin
    fc.apply(ConsumptionSettings(reserve_ratios=(0.8, 0.9, 1.0, 1.0, 1.1, 1.2, 1.3, 1.5, 1.7)))
    fc.reserve_q = 0.25
    assert fc.power_at(t) == 1000  # a low share needs no extra (never below the expectation)
    fc.reserve_q = 0.875
    assert abs(fc.margin_factor - 1.5) < 1e-9 and abs(fc.power_at(t) - 1500) < 1e-9
    assert fc.expected_power_at(t) == 1000  # the expectation itself has no margin
    assert fc.mean_power(t, t + 3600, margin=False) == 1000


def test_consumption_learn_measures_block_spread():
    fc = ConsumptionForecast(timezone="UTC", extra_pct=0)
    fc.load_history(_household(70, weekend_morning=False, events=True))
    settings, info = fc.learn()
    assert info["reserve_blocks"] > 50 and settings.reserve_ratios == tuple(sorted(settings.reserve_ratios))
    assert info["reserve"]["q90"] > info["reserve"]["q50"]


def test_consumption_forecast_needs_history_to_learn():
    fc = ConsumptionForecast(timezone="UTC")
    fc.load_history(_household(10, weekend_morning=True, events=False))
    assert fc.learn() is None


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


def test_consumption_learns_a_measured_device_apart_when_that_forecasts_better():
    """A sauna on Saturday evenings inside a house whose level steps up: the house wants recent days, the sauna
    wants the same weekday. Learnt apart and added up, both fit; the whole house as one cannot."""
    house = _household(84, weekend_morning=False, events=False)
    sauna = []
    for ts, _w in house:
        t = datetime.fromtimestamp(ts, timezone.utc)
        sauna.append((ts, 3000.0 if t.weekday() == 5 and 18 <= t.hour < 21 else 0.0))
    total = [(ts, w + s) for (ts, w), (_t, s) in zip(house, sauna)]
    fc = ConsumptionForecast(timezone="UTC", extra_pct=0)
    fc.load_history(total, parts={"sauna": sauna})
    settings, info = fc.learn()
    assert info["split"]["used"] and info["mae_w"] <= info["mae_whole_w"]
    assert dict(settings.parts)["sauna"].group == "weekday"
    fc.apply(settings)
    sat = next(ts for ts, _ in total[-8 * 24:] if datetime.fromtimestamp(ts, timezone.utc).weekday() == 5) + 7 * 86400
    assert fc.base_power_at(sat + 19 * H) > fc.base_power_at(sat + 15 * H) + 2000
    # without the device history the split cannot be used, and the settings fall back to the whole house
    fc.load_history(total)
    fc.apply(settings)
    assert fc.part_settings == {}


def _seasons(years: float, level2: float = 1.3, seed: int = 2):
    """Two-plus years: more use in winter, and two holiday weeks at the end of every year with much more use;
    from the second year on everything is ``level2`` times higher."""
    import math
    import random

    rnd = random.Random(seed)
    start = datetime.fromisoformat("2024-01-04T00:00:00+00:00")
    rows = []
    for d in range(int(years * 365)):
        day = start.timestamp() + d * 86400
        doy = datetime.fromtimestamp(day, timezone.utc).timetuple().tm_yday
        level = 1.0 if d < 365 else level2
        holiday = doy >= 352 or doy <= 2
        for h in range(24):
            w = (300 + 150 * math.cos(2 * math.pi * doy / 365)) * level + rnd.uniform(-30, 30)
            if holiday and 9 <= h < 22:
                w += 1200 * level
            rows.append((day + h * H, w))
    return rows


def test_consumption_learns_the_season_from_earlier_years():
    fc = ConsumptionForecast(timezone="UTC", extra_pct=0)
    fc.load_history(_seasons(2.0))  # ends early January: the last test days are the holidays
    settings, info = fc.learn()
    assert settings.year_weight > 0 and info["year_weight"] == settings.year_weight
    without = ConsumptionForecast(timezone="UTC", extra_pct=0)
    without.load_history(_seasons(2.0))
    fc.apply(settings)
    # the first holiday: the days before were ordinary, but last year's holidays began on this date
    day = datetime.fromisoformat("2025-12-19").date().isoformat()
    without.apply(replace(settings, year_weight=0.0))
    assert fc.profile(day)[14] > without.profile(day)[14] + 200


def test_consumption_without_a_year_of_history_ignores_the_years():
    fc = ConsumptionForecast(timezone="UTC", extra_pct=0)
    fc.load_history(_seasons(0.9))
    settings, _info = fc.learn()
    assert settings.year_weight == 0


def test_battery_first_on_a_full_connection():
    """With the battery first, its grid charging gets the room of the connection, the car the rest; without it the
    car takes its full power and the battery what is left."""
    from core.planner import PlannerConfig
    prices = [0.10, 0.10, 0.45, 0.45, 0.45, 0.45]
    tariff = DynamicTariff(import_blocks=[(i * H, (i + 1) * H, p) for i, p in enumerate(prices)])
    cons = ConsumptionForecast(timezone="UTC", extra_pct=0, fallback_w=500)
    grid = GridConnection(phases=1, fuse_a=24, voltage=230, safety_margin_a=0)
    bat = BatterySpec(capacity_kwh=7, soc=10, max_charge_w=3500, max_discharge_w=3500, charge_efficiency=1.0,
                      discharge_efficiency=((0, 1.0),), energy_step_kwh=0.1)
    ev = EVInput("ev1", EVPlanRequest(energy_kwh=30, deadline=6 * H, min_power_w=1400, max_power_w=3700), protected=True)

    def cheap(plan):
        """(battery grid charge, car) per slot of the cheap hours"""
        by = {d.start: d.grid_charge_w for d in plan.battery.dispatch}
        return [(by[s.start], w) for s, w in zip(plan.slots, plan.ev["ev1"].power_by_slot) if s.start < 2 * H]

    pf = make_plan(0.0, tariff, cons, SolarForecast(), grid, bat, [ev], config=PlannerConfig(battery_first=True))
    first = cheap(pf)
    assert all(b + e <= 5520 - 500 + 1 for b, e in first)  # together up to the connection
    assert any(b >= 3500 - 1 and abs(e - (5520 - 500 - 3500)) < 1 for b, e in first)  # battery full power, car the rest
    later = cheap(make_plan(0.0, tariff, cons, SolarForecast(), grid, bat, [ev], config=PlannerConfig(battery_first=False)))
    assert all(e >= 3700 - 1 and b <= 5520 - 500 - 3700 + 1 for b, e in later)
    # the order of a full connection per car: this car above the battery goes first, though the battery is first
    ev.grid_priority = True
    mine = cheap(make_plan(0.0, tariff, cons, SolarForecast(), grid, bat, [ev], config=PlannerConfig(battery_first=True)))
    assert all(e >= 3700 - 1 and b <= 5520 - 500 - 3700 + 1 for b, e in mine)


def test_the_battery_waits_when_a_car_would_miss_its_goal():
    """The battery first, but not when the car then leaves short; with time enough the order simply applies."""
    from core.planner import PlannerConfig
    prices = [0.10, 0.10, 0.45, 0.45, 0.45, 0.45]
    tariff = DynamicTariff(import_blocks=[(i * H, (i + 1) * H, p) for i, p in enumerate(prices)])
    cons = ConsumptionForecast(timezone="UTC", extra_pct=0, fallback_w=500)
    grid = GridConnection(phases=1, fuse_a=24, voltage=230, safety_margin_a=0)
    bat = BatterySpec(capacity_kwh=7, soc=10, max_charge_w=3500, max_discharge_w=3500, charge_efficiency=1.0,
                      discharge_efficiency=((0, 1.0),), energy_step_kwh=0.1)

    def run(kwh, on=True, goal=True):
        ev = EVInput("ev1", EVPlanRequest(energy_kwh=kwh, deadline=6 * H, min_power_w=1400, max_power_w=3700), goal=goal)
        return make_plan(0.0, tariff, cons, SolarForecast(), grid, bat, [ev],
                         config=PlannerConfig(battery_first=True, car_goal_first=on))

    off, on = run(22, on=False), run(22)
    assert off.ev["ev1"].shortfall_kwh > 0.3 and not off.car_first
    assert on.ev["ev1"].shortfall_kwh < 0.05 and on.car_first == {"ev1"}
    by = {d.start: d.grid_charge_w for d in on.battery.dispatch}
    assert 0 < max(by.values())  # the battery still takes what is left
    assert all(by[s.start] + w <= 5520 - 500 + 1 for s, w in zip(on.slots, on.ev["ev1"].power_by_slot))
    easy = run(8)
    assert not easy.car_first and easy.ev["ev1"].power_by_slot == run(8, on=False).ev["ev1"].power_by_slot
    assert not run(22, goal=False).car_first  # charging at once: no goal to miss, the order applies


# --- review point 12: simulated and executed appliance jobs kept apart -----------------------------------------------


def _tracker(**kw):
    return JobTracker(TrackerConfig(confirm_timeout_s=60, **kw))


def test_job_is_starting_only_after_the_command_was_sent():
    tr = _tracker()
    job = Job("j", 0, 10 * H, H, 1, planned_start=100)
    assert tr.step(job, TrackerInputs(100, ready=True, running=None)) == "start"
    assert job.status == JOB_WAITING  # asked, not yet sent
    assert tr.step(job, TrackerInputs(101, ready=True, running=None)) is None  # never asked twice meanwhile
    assert not replaceable(job, tr)
    tr.mark_sent(job, 102)
    assert job.status == JOB_STARTING and job.command_t == 102
    tr.step(job, TrackerInputs(108, ready=True, running=None))
    assert job.status == JOB_RUNNING  # no running detection: running after a sent command
    # a device that confirms the start itself
    tr2 = _tracker()
    job2 = Job("k", 0, 10 * H, H, 1, planned_start=0)
    assert tr2.step(job2, TrackerInputs(0, ready=True, running=False)) == "start"
    assert tr2.step(job2, TrackerInputs(3, ready=True, running=True)) is None
    assert job2.status == JOB_RUNNING and job2.started_t == 3 and job2.message is None


def test_job_in_shadow_mode_never_runs_without_feedback():
    tr = _tracker()
    job = Job("j", 0, 2 * H, H, 1, planned_start=0)
    for t in range(0, int(2 * H), 60):
        if tr.step(job, TrackerInputs(t, ready=True, running=None)) == "start":
            tr.mark_not_sent(job, "shadow_mode_not_started")  # shadow mode: nothing written
        assert job.status in (JOB_WAITING, JOB_EXPIRED)
    assert job.status == JOB_EXPIRED
    # with running detection, a start by hand is still followed (feedback from the device)
    tr2 = _tracker()
    job2 = Job("k", 0, 2 * H, H, 1, planned_start=0)
    assert tr2.step(job2, TrackerInputs(0, ready=True, running=False)) == "start"
    tr2.mark_not_sent(job2, "shadow_mode_not_started")
    tr2.step(job2, TrackerInputs(60, ready=True, running=True))
    assert job2.status == JOB_RUNNING and job2.message == "started_externally"


def test_job_refused_start_fails_and_is_not_retried():
    tr = _tracker()
    job = Job("j", 0, 10 * H, H, 1, planned_start=0)
    assert tr.step(job, TrackerInputs(0, ready=True, running=False)) == "start"
    tr.mark_failed(job, "service refused")
    assert job.status == JOB_FAILED and job.message == "service refused"
    assert tr.step(job, TrackerInputs(10, ready=True, running=False)) is None


def test_job_never_starts_after_its_latest_start():
    """Planned close to the latest start, ready only after it: the start window does not stretch the latest start."""
    tr = JobTracker(TrackerConfig(start_window_s=600))
    job = Job("j", 0, finish_by=2 * H, duration_s=H, energy_kwh=1, planned_start=H - 60)  # latest start: H
    assert tr.step(job, TrackerInputs(H - 60, ready=False, running=False)) is None
    assert tr.step(job, TrackerInputs(H + 120, ready=True, running=False)) is None  # within the window, too late
    assert job.status == JOB_EXPIRED and job.command_t is None


def test_replanning_keeps_a_running_job_and_its_tracker():
    tr = _tracker()
    job = Job("j", 0, 10 * H, 2 * H, 1.5, planned_start=0)
    tr.step(job, TrackerInputs(0, ready=True, running=False))
    tr.mark_sent(job, 1)
    tr.step(job, TrackerInputs(10, ready=True, running=True, power_w=1000))
    tr.step(job, TrackerInputs(70, ready=True, running=True, power_w=1000))
    tr.step(job, TrackerInputs(130, ready=True, running=True, power_w=1000))
    assert job.status == JOB_RUNNING and not replaceable(job, tr)
    assert replaceable(Job("old", 0, H, 60, 0.1, status=JOB_DONE)) and replaceable(None)
    # a replan during the cycle keeps the running job where it is (locked at its real start)
    start = 0.0
    tariff = DynamicTariff(import_blocks=[(start + i * H, start + (i + 1) * H, p) for i, p in enumerate([0.4, 0.1] * 4)])
    cons = ConsumptionForecast(timezone="UTC", extra_pct=0, fallback_w=300)
    grid = GridConnection(phases=1, fuse_a=25, voltage=230, safety_margin_a=0)
    job.planned_start = job.started_t
    run = ApplianceInput("washer", job, RunProfile(2 * H, 1.5), locked=True)
    plan = make_plan(600.0, tariff, cons, SolarForecast(), grid, None, appliances=[run])
    assert job.planned_start == 10 and "washer" not in plan.appliances
    assert plan.slots[0].loads.get("washer", 0) > 0
    assert job.measured_kwh > 0  # the tracker's measurement goes on with the same tracker


# --- review point 10 (planner side): the slot with the departure carries only the charging time as load ------------


def test_planner_counts_the_departure_slot_load_until_the_departure():
    tariff = DynamicTariff(import_blocks=[(i * 900.0, (i + 1) * 900.0, 0.1) for i in range(8)])
    cons = ConsumptionForecast(timezone="UTC", extra_pct=0, fallback_w=0)
    grid = GridConnection(phases=1, fuse_a=25, voltage=230, safety_margin_a=0)
    ev = EVInput("ev1", EVPlanRequest(energy_kwh=0.5, deadline=600.0, min_power_w=1380, max_power_w=3680))
    plan = make_plan(0.0, tariff, cons, SolarForecast(), grid, None, [ev])
    assert abs(plan.ev["ev1"].power_by_slot[0] - 3000) < 1e-6
    assert abs(plan.slots[0].loads["ev1"] - 2000) < 1e-6  # 3 kW for 10 of the 15 minutes


# --- what own solar power is worth: self-consumption (free) or cheap (the export price) -------------------------------


def test_solar_mode_self_consumption_charges_the_car_on_the_sun():
    """The sun earns 0.30 exported, the grid costs 0.20 later: cheap exports and charges from the grid, self-consumption
    charges on the sun."""
    from core.ev import plan_ev

    def run(free):
        slots = [Slot(0, H, 0.35, 0.30, load_w=500, solar_w=4500, solar_free=free),
                 Slot(H, 2 * H, 0.20, 0.05, load_w=500, solar_free=free)]
        plan = plan_ev(slots, EVPlanRequest(energy_kwh=3.5, deadline=2 * H, min_power_w=1400, max_power_w=3700), 10000)
        return plan.power_by_slot

    sun, grid = run(True)
    assert sun > 3000 and grid < 600
    sun, grid = run(False)
    assert sun < 1 and grid >= 3500 - 1


def test_solar_mode_self_consumption_stores_the_sun_and_shows_the_real_cost():
    """Exporting the sun at 0.30 pays more than using it in the evening at 0.25: cheap exports, self-consumption keeps
    it in the battery. The costs shown stay what is really paid."""
    from core.battery_plan import optimise

    def run(free):
        slots = [Slot(0, H, 0.30, 0.30, load_w=500, solar_w=2500, solar_free=free),
                 Slot(H, 2 * H, 0.25, 0.05, load_w=2000, solar_free=free)]
        bat = BatterySpec(capacity_kwh=5, soc=0, max_charge_w=2000, max_discharge_w=2000, charge_efficiency=1.0,
                          discharge_efficiency=((0, 1.0),), energy_step_kwh=0.1, terminal_factor=0.0)
        return optimise(slots, bat, 10000, 10000)

    cheap, own = run(False), run(True)
    assert cheap.dispatch[0].solar_charge_w < 1 and cheap.dispatch[0].grid_w < -1900
    assert own.dispatch[0].solar_charge_w > 1900 and own.dispatch[1].battery_w < -1900
    # real money: exporting 2 kWh at 0.30 and buying 2 at 0.25, or neither
    assert abs(cheap.cost - (-2 * 0.30 + 2 * 0.25)) < 0.01
    assert abs(own.cost - 0.0) < 0.01
    assert abs(own.cost_without_battery - cheap.cost_without_battery) < 1e-9


def test_solar_mode_reaches_every_slot_of_the_plan():
    from core.planner import PlannerConfig
    tariff = DynamicTariff(import_blocks=[(i * H, (i + 1) * H, 0.2) for i in range(4)])
    cons = ConsumptionForecast(timezone="UTC", extra_pct=0, fallback_w=500)
    grid = GridConnection(phases=1, fuse_a=25, voltage=230, safety_margin_a=0)
    for free in (True, False):
        plan = make_plan(0.0, tariff, cons, SolarForecast(), grid, None, config=PlannerConfig(solar_free=free))
        assert plan.valid and all(s.solar_free is free for s in plan.slots)
    s = Slot(0, H, 0.3, -0.05, solar_free=True)
    assert s.solar_price == -0.05  # a negative export price still counts: using the sun saves paying to export
    assert replace(s, export_price=0.1).solar_price == 0.0
