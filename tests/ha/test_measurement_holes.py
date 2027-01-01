"""A meter that was out, or Home Assistant that was stopped: what was not measured is not learned from, nor hidden."""

from __future__ import annotations

from datetime import datetime, timedelta
import time
import types
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.homeems.core.solar import SolarForecast
from test_init import _entry_with, _set_states, _setup
from test_notices_trips import _entry

POWER = {"unit_of_measurement": "W", "device_class": "power"}


async def _runtime(hass, freezer, e):
    await _setup(hass, e, freezer)
    return e.runtime_data


async def _step(hass, freezer, rt, t: float, grid: float | str = 500, **states) -> None:
    freezer.move_to(dt_util.utc_from_timestamp(t))
    _set_states(hass, grid)
    for key, value in states.items():
        hass.states.async_set(f"sensor.{key}", value, POWER)
    await rt._tick(t)


# ------------------------------------------------------------- the sun
def _sunny(watts: float = 3000.0) -> SolarForecast:
    d0 = dt_util.start_of_local_day().timestamp()
    return SolarForecast([[(d0 + 8 * 3600, d0 + 18 * 3600, watts)]], "mean", 1.0, ["A"])


async def _three_quarters(hass, freezer, sun: str, solar: str, forecast_w: float = 3000.0):
    """Three whole quarters while the panels deliver 2.5 kW to the grid; ``solar``: what their sensor says."""
    rt = await _runtime(hass, freezer, _entry_with(hass, solar_power_entity="sensor.pv"))
    hass.states.async_set("sun.sun", sun)
    start = (time.time() // 900 + 1) * 900
    rt._prepare_solar(_sunny(forecast_w), start)
    for k in range(3 * 60 + 1):
        t = start + 15 * k
        await _step(hass, freezer, rt, t, -2500, pv=solar)
    again = _sunny(forecast_w)
    rt._prepare_solar(again, t)
    return rt, t, again


async def test_a_solar_sensor_out_by_day_is_not_taken_for_no_sun(hass: HomeAssistant, freezer) -> None:
    rt, t, forecast = await _three_quarters(hass, freezer, "above_horizon", "unavailable")
    assert rt.solar_learner.nowcast(t) is None and not rt.solar_learner.days
    assert round(forecast.mean_power(t, t + 3600)) == 3000  # the plan still reckons with the sun
    assert not any(d["h"] for d in rt.solar_sources.days.values())  # no measured hours for the comparison of sources
    q = rt.history[-1]
    assert q["solar"] is None and q["house"] is None and q["fc_meas"] is None and q["grid"] == -2500
    assert rt.consumption._deviation is None  # nor a house that uses nothing
    day = await rt.solar_day()  # nor drawn as measured
    at = [k for k, s in enumerate(day["t"]) if s in [x["s"] for x in rt.history]]
    assert at and (day["measured"] is None or all(day["measured"]["w"][k] is None for k in at))


async def test_an_inverter_that_is_off_after_sunset_still_counts_as_no_sun(hass: HomeAssistant, freezer) -> None:
    rt, _t, _fc = await _three_quarters(hass, freezer, "below_horizon", "unavailable")
    q = rt.history[-1]
    assert q["solar"] == 0 and q["fc_meas"] == 0
    assert sum(d["h"] for d in rt.solar_sources.days.values()) > 0.2


async def test_an_inverter_that_switches_off_at_dusk_keeps_the_day_whole(hass: HomeAssistant, freezer) -> None:
    """The sun is just above the horizon and hardly any is forecast: the sensor that went is one that gives nothing."""
    rt, _t, _fc = await _three_quarters(hass, freezer, "above_horizon", "unavailable", forecast_w=20.0)
    assert rt.history[-1]["solar"] == 0
    assert sum(d["h"] for d in rt.solar_sources.days.values()) > 0.2


# ------------------------------------------------------------- time that was not measured
def _gaps(rt, day: str) -> tuple[float, dict[int, float]]:
    hours = (rt.ledger.hours.get(day) or {}).get("gap") or []
    return (rt.ledger.days.get(day) or {}).get("gap_s", 0.0), {h: round(s) for h, s in enumerate(hours) if s > 60}


async def test_the_time_home_assistant_was_stopped_is_not_measured(hass: HomeAssistant, freezer) -> None:
    e = _entry(hass)
    rt = await _runtime(hass, freezer, e)
    midnight = dt_util.start_of_local_day(dt_util.now() + timedelta(days=1)).timestamp()
    for k in range(20):
        await _step(hass, freezer, rt, midnight - 2 * 3600 - 100 + 5 * k)
    first = dt_util.now().date().isoformat()
    assert await hass.config_entries.async_unload(e.entry_id)
    await hass.async_block_till_done()
    freezer.move_to(dt_util.utc_from_timestamp(midnight + 3 * 3600))
    _set_states(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    rt = e.runtime_data
    for k in range(10):
        await _step(hass, freezer, rt, midnight + 3 * 3600 + 1 + 5 * k)
    second = dt_util.now().date().isoformat()
    # stopped from 22:00 to 3:00
    gap, hours = _gaps(rt, first)
    assert hours[22] == pytest.approx(3600, abs=30) and hours[23] == 3600
    gap, hours = _gaps(rt, second)
    assert gap == pytest.approx(3 * 3600, abs=5) and set(hours) == {0, 1, 2}
    assert rt.ledger.day(second)["coverage"]["measured"] < 0.05


async def test_a_grid_meter_out_over_midnight_is_missing_on_both_days(hass: HomeAssistant, freezer) -> None:
    rt = await _runtime(hass, freezer, _entry(hass))
    midnight = dt_util.start_of_local_day(dt_util.now() + timedelta(days=1)).timestamp()
    await _step(hass, freezer, rt, midnight - 2 * 3600)
    rt.ledger.days.clear()
    rt.ledger.hours.clear()
    first = dt_util.now().date().isoformat()
    for t in range(int(midnight) - 2 * 3600 + 5, int(midnight) + 6 * 3600, 1800):
        await _step(hass, freezer, rt, t, "unavailable")
    for t in (midnight + 6 * 3600, midnight + 6 * 3600 + 1):
        await _step(hass, freezer, rt, t)
    second = dt_util.now().date().isoformat()
    gap, hours = _gaps(rt, first)
    assert gap == pytest.approx(7200, abs=6) and set(hours) == {22, 23}
    gap, hours = _gaps(rt, second)
    assert gap == pytest.approx(6 * 3600, abs=6) and hours == {h: pytest.approx(3600, abs=6) for h in range(6)}


async def test_a_gap_in_the_night_the_clock_goes_back_fills_the_hour_that_comes_twice(hass: HomeAssistant, freezer) -> None:
    rt = await _runtime(hass, freezer, _entry(hass))
    tz = dt_util.get_default_time_zone()
    until = datetime(2026, 11, 1, 3, 30, tzinfo=tz).timestamp()
    rt._book_gap(until, until - datetime(2026, 11, 1, 0, 0, tzinfo=tz).timestamp())
    assert _gaps(rt, "2026-11-01") == (16200, {0: 3600, 1: 7200, 2: 3600, 3: 1800})


async def test_a_day_without_any_measurement_is_still_read_from_the_recorder(hass: HomeAssistant, freezer) -> None:
    rt = await _runtime(hass, freezer, _entry(hass))
    midnight = dt_util.start_of_local_day().timestamp()
    rt._book_gap(midnight, 86400)
    day = (dt_util.now() - timedelta(days=1)).date().isoformat()

    async def means(_hass, ids, start, end, period="hour"):
        return {"sensor.grid_power": {midnight - 86400 + k * 3600: 500.0 for k in range(24)}}

    with patch("custom_components.homeems.parts.reports.hourly_means", means):
        out = await rt.day_report(day)
    assert out["source"] == "recorder" and out["data"]["imp"] == pytest.approx(12.0)


# ------------------------------------------------------------- the battery's efficiency
def _reading(soc, power, capacity=5.0):
    return types.SimpleNamespace(soc=soc, power_w=power, capacity_kwh=capacity)


@pytest.mark.parametrize("what", ["plug", "battery", "both"])
@pytest.mark.parametrize("out_s", [5, 3600])
async def test_a_plug_that_drops_out_does_not_teach_a_wrong_round_trip(hass: HomeAssistant, freezer, out_s: int, what: str) -> None:
    """A battery with a true round trip of 0.90 behind a plug that gives nothing for a while as it discharges (or the
    battery's own power, which says the way the energy goes): a short drop-out costs nothing, after a long one the
    cycle is not used."""
    rt = await _runtime(hass, freezer, _entry(hass))
    bat = rt.battery
    bat.tuner, bat.conf["ac_power_entity"] = None, "sensor.plug"
    soc, t, seen = 20.0, 1e9, []
    for cycle in range(3):
        for w, steps in ((1000.0, 1500), (-1000.0, 1354)):
            for k in range(steps):
                t += 5
                soc += (w * 0.95 if w > 0 else w / 0.95) * 5 / 3.6e6 / 2.5 * 100
                out = cycle == 0 and w < 0 and 300 <= k < 300 + out_s // 5
                hass.states.async_set("sensor.plug", "unavailable" if out and what != "battery" else str(w), POWER)
                rt._learn_battery(t, bat, _reading(soc, None if out and what != "plug" else w, 2.5), 0, 0, None)
        seen.append(bat.roundtrip.roundtrip)
    assert seen[-1] is not None and all(v is None or v == pytest.approx(0.9025, abs=0.01) for v in seen)
    assert (seen[0] is None) == (out_s == 3600)


@pytest.mark.parametrize("missing", ["power", "state of charge", "steps"])
async def test_a_run_with_a_hole_in_it_is_not_counted(hass: HomeAssistant, freezer, missing: str) -> None:
    rt = await _runtime(hass, freezer, _entry(hass))
    bat = rt.battery
    bat.energy.forget(0)
    bat.tuner = None
    soc, runs = 10.0, []
    with patch.object(rt, "_battery_counters", return_value=(None, None)):
        for n in range(3 * 3600):
            soc += 1500 / 3.6e6 * 0.95 / 5 * 100
            if soc > 95:
                break
            hole = 1000 <= n < 1300
            if hole and missing == "steps":
                continue
            r = _reading(None if hole and missing == "state of charge" else float(int(soc)),
                         None if hole and missing == "power" else 1500.0)
            before = bat.energy.charge_runs
            rt._learn_battery(1e9 + n, bat, r, 0, 0, None)
            if bat.energy.charge_runs > before:
                runs.append(bat.energy.last_run["kwh_per_pct"])
    assert len(runs) >= 5 and all(v == pytest.approx(0.05 / 0.95, rel=0.01) for v in runs)
