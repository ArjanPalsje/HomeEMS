"""An appliance's run is followed whatever else is out, and only what was measured is learned."""

from __future__ import annotations

import time

import pytest
from pytest_homeassistant_custom_component.common import async_mock_service

from test_init import APPLIANCE
from test_review_control import _make, _on, _sub, _tick

W = {"unit_of_measurement": "W"}
GONE = ("unavailable",)
WASHER = {**APPLIANCE, "name": "Washer", "power_entity": "sensor.wash_w", "duration_min": 60, "energy_kwh": 1.5}


async def _washer(hass, freezer):
    e = await _make(hass, freezer, [_sub("appliance", "Washer", WASHER)], {"sensor.wash_w": ("0", W)})
    presses = async_mock_service(hass, "button", "press")
    await _on(hass)
    rt = e.runtime_data
    app = next(iter(rt.appliances.values()))
    rt._new_job(app)
    app.job.planned_start = time.time()
    return rt, app, presses


async def _run(hass, freezer, minutes: int, watts: float | None, grid: bool = True) -> None:
    states = {"sensor.wash_w": GONE if watts is None else (str(watts), W)}
    if not grid:
        states["sensor.grid_power"] = GONE
    await _tick(hass, freezer, minutes * 2, extra=states, s=30)


@pytest.mark.parametrize("out", ["nothing", "grid"])
async def test_a_run_is_followed_without_the_grid_meter(hass, freezer, out) -> None:
    """One hour of 1000 W, the grid meter gone from a quarter of an hour in until after its end."""
    _rt, app, presses = await _washer(hass, freezer)
    await _run(hass, freezer, 1, 0)
    assert len(presses) == 1
    await _run(hass, freezer, 1, 1000)
    assert app.job.status == "running"
    began = app.job.started_t
    await _run(hass, freezer, 14, 1000)
    await _run(hass, freezer, 45, 1000, grid=out != "grid")
    await _run(hass, freezer, 5, 0, grid=out != "grid")
    assert app.job.status == "done"
    assert app.job.measured_kwh == pytest.approx(1.0, abs=0.03) and app.job.ended_t - began == pytest.approx(3600, abs=60)
    await _run(hass, freezer, 1, 0)
    assert [round(r["energy_kwh"], 1) for r in app.learned.runs] == [1.0]


async def test_nothing_new_starts_without_the_grid_meter(hass, freezer) -> None:
    rt, app, presses = await _washer(hass, freezer)
    app.job.planned_start = time.time() + 120
    await _run(hass, freezer, 5, 0, grid=False)
    assert rt.status == "no_grid_measurement" and not presses
    assert (app.job.status, app.job.message) == ("waiting", "no_grid_measurement")
    await _run(hass, freezer, 1, 0)
    assert len(presses) == 1


async def test_a_run_its_own_meter_missed_a_part_of_is_not_learned(hass, freezer) -> None:
    _rt, app, _presses = await _washer(hass, freezer)
    await _run(hass, freezer, 15, 1000)
    await _run(hass, freezer, 30, None)
    await _run(hass, freezer, 15, 1000)
    await _run(hass, freezer, 5, 0)
    assert app.job.status == "done" and not app.learned.runs
