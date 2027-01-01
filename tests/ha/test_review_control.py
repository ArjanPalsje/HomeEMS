"""Faults found in the review of the whole integration (December 2026): each test failed before its repair."""

from __future__ import annotations

from datetime import timedelta
import time
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed, async_mock_service

import custom_components.homeems.parts.history as history
import custom_components.homeems.parts.planning as planning
from custom_components.homeems.const import DOMAIN
from custom_components.homeems.core.appliance import JOB_DONE, JOB_RUNNING, Job
from custom_components.homeems.core.battery_control import ChargeCostLedger
from test_flexloads import HEATING
import test_init
from test_init import BATTERY, CHARGER, OPTIONS, _entity, _set_states, _setup

entry = test_init.entry  # the fixture

W = {"unit_of_measurement": "W"}
C = {"unit_of_measurement": "°C"}
KWH = {"unit_of_measurement": "kWh"}
GONE = ("unavailable",)


def _sub(kind: str, title: str, data: dict) -> ConfigSubentryData:
    return ConfigSubentryData(subentry_type=kind, title=title, data=data, unique_id=None)


async def _make(hass, freezer, subs, before: dict | None = None) -> MockConfigEntry:
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=subs)
    e.add_to_hass(hass)
    for k, v in (before or {}).items():
        hass.states.async_set(k, *v)
    await _setup(hass, e, freezer)
    return e


async def _tick(hass, freezer, n: int = 1, grid: float = 500, extra: dict | None = None, s: float = 1) -> None:
    for _ in range(n):
        freezer.tick(timedelta(seconds=s))
        _set_states(hass, grid_w=grid)
        for k, v in (extra or {}).items():
            hass.states.async_set(k, *v)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()


async def _on(hass) -> None:
    await hass.services.async_call("switch", "turn_on", {"entity_id": _entity(hass, "control_active")}, blocking=True)


async def test_a_battery_that_is_off_or_unknown_keeps_no_room(hass, freezer) -> None:
    """What the battery once wanted no longer takes the car's share of the connection."""
    e = await _make(hass, freezer, [_sub("battery", "Battery", {**BATTERY, "max_charge_w": 5000}), _sub("ev_charger", "Driveway", CHARGER)])
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    ch.mode = "normal"
    async_mock_service(hass, "number", "set_value")
    await _on(hass)
    rt.battery.mode = "charge"
    big = {"number.bat_setpoint": ("0", {"min": -5000, "max": 5000})}
    await _tick(hass, freezer, 3, extra=big)
    assert rt.battery.want_w == 5000
    await _tick(hass, freezer, 60, extra={**big, "sensor.bat_soc": GONE})
    assert rt.battery.decision.reason == "soc_unknown" and rt.battery.want_w == 0
    rt.set_battery_mode("off")
    await _tick(hass, freezer, 40, extra=big, s=5)
    assert rt.battery.want_w == 0 and ch.current_a >= 6


async def test_the_session_survives_a_drop_out(hass, freezer) -> None:
    """One second without the charger's sensors is not a new session."""
    con = {"binary_sensor.plug": ("on",)}
    e = await _make(hass, freezer, [_sub("ev_charger", "Driveway", {**CHARGER, "connected_entity": "binary_sensor.plug"})], con)
    ch = next(iter(e.runtime_data.chargers.values()))
    ch.mode, ch.energy_target_kwh, ch.session_kwh, ch.departure_day = "normal", 10, 9.9, "day_later"
    ch.charge_on = False
    await _tick(hass, freezer, 1, extra=con)
    await _tick(hass, freezer, 1, extra=dict.fromkeys(("binary_sensor.plug", "sensor.charger_power", "sensor.charger_energy", "number.charger_current"), GONE))
    await _tick(hass, freezer, 2, extra=con)
    assert ch.session_kwh == pytest.approx(9.9) and ch.departure_day == "day_later"
    assert ch.energy_needed_kwh() == pytest.approx(0.1)


@pytest.mark.parametrize("what", ["off", "paused"])
async def test_a_reload_does_not_start_the_charger(hass, freezer, what) -> None:
    """Off or paused stays off through a change of the settings."""
    e = await _make(hass, freezer, [_sub("ev_charger", "Driveway", {**CHARGER, "enable_entity": "switch.chg"})], {"switch.chg": ("off",)})
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    num = async_mock_service(hass, "number", "set_value")
    await _on(hass)
    ch = next(iter(e.runtime_data.chargers.values()))
    ch.mode, ch.paused = ("off", False) if what == "off" else ("fast", True)
    await _tick(hass, freezer, 5)
    ons.clear()
    num.clear()
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    assert not ons and not num


async def test_a_charger_with_only_a_meter_counts_once(hass, freezer) -> None:
    e = await _make(hass, freezer, [_sub("ev_charger", "Driveway", {k: v for k, v in CHARGER.items() if k != "charger_power_entity"})])
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    for i in range(1, 21):
        await _tick(hass, freezer, 1, grid=4000, extra={"sensor.charger_energy": (str(1000 + 0.1 * i), KWH)})
    rt._book_ev_session(time.time(), ch)
    assert ch.session_kwh == pytest.approx(2.0)
    assert ch.session_cost == pytest.approx(2.0 * rt.import_price)
    assert sum(d["evkwh"] for d in rt.ledger.days.values()) == pytest.approx(2.0)


async def test_the_battery_stops_with_home_assistant(hass, freezer) -> None:
    e = await _make(hass, freezer, [_sub("battery", "Battery", BATTERY)])
    rt = e.runtime_data
    writes = async_mock_service(hass, "number", "set_value")
    await _on(hass)
    rt.battery.mode = "charge"
    await _tick(hass, freezer, 3)
    assert writes and writes[-1].data["value"] > 0
    writes.clear()
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    assert [c.data["value"] for c in writes] == [0]


BOILER = {"kind": "hot_water", "name": "Boiler", "flex_control": "switch", "control_entity": "switch.boiler", "temperature_entity": "sensor.boiler_t",
          "comfort_temperature": 50.0, "min_temperature": 40.0, "max_temperature": 60.0, "rated_power_w": 2000, "use_solar_surplus": False,
          "min_on_min": 0, "min_off_min": 0}


async def test_a_boiler_never_stays_on(hass, freezer) -> None:
    """Above its limit it goes off, also without the grid meter and when control is switched off."""
    e = await _make(hass, freezer, [_sub("appliance", "Boiler", BOILER)], {"switch.boiler": ("off",), "sensor.boiler_t": ("35", C)})

    async def turn(call) -> None:
        hass.states.async_set("switch.boiler", "on" if call.service == "turn_on" else "off")

    hass.services.async_register("homeassistant", "turn_on", turn)
    hass.services.async_register("homeassistant", "turn_off", turn)
    rt = e.runtime_data
    await rt.async_set_active(True)
    cold = {"sensor.boiler_t": ("35", C)}
    await _tick(hass, freezer, 3, extra=cold)
    assert hass.states.get("switch.boiler").state == "on"
    await _tick(hass, freezer, 20, extra={"sensor.boiler_t": ("75", C), "sensor.grid_power": GONE}, s=5)
    assert hass.states.get("switch.boiler").state == "off"
    await _tick(hass, freezer, 3, extra=cold)
    assert hass.states.get("switch.boiler").state == "on"
    await rt.async_set_active(False)
    assert hass.states.get("switch.boiler").state == "off"


async def test_a_thermostat_out_of_reach_gets_its_own_target_back(hass, freezer) -> None:
    sp = {"t": 19.0, "s": "heat"}

    def climate() -> dict:
        return {"climate.living": (sp["s"], {"temperature": sp["t"], "current_temperature": 19.6, "hvac_action": "idle"} if sp["s"] == "heat" else {})}

    async def set_t(call) -> None:
        sp["t"] = call.data["temperature"]
        hass.states.async_set("climate.living", *climate()["climate.living"])

    freezer.move_to("2026-12-07 09:30:00+00:00")  # heating ahead of the expensive hours
    _set_states(hass)
    hass.states.async_set("climate.living", *climate()["climate.living"])
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[_sub("appliance", HEATING["name"], HEATING)])
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    hass.services.async_register("climate", "set_temperature", set_t)
    rt = e.runtime_data
    await rt.async_set_active(True)
    for _ in range(3):
        await _tick(hass, freezer, extra=climate())
    assert sp["t"] > 19.0
    sp["s"] = "unavailable"
    hass.states.async_set("climate.living", "unavailable")
    await rt.async_set_active(False)
    sp["s"] = "heat"
    for _ in range(30):
        await _tick(hass, freezer, extra=climate(), s=5)
    assert sp["t"] == 19.0


async def test_the_inverter_out_of_reach_gets_its_power_back(hass, entry, freezer) -> None:
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    writes = async_mock_service(hass, "number", "set_value")
    attrs = {**W, "min": 0, "max": 4000, "step": 1}

    def sent() -> list[float]:
        return [float(x.data["value"]) for x in writes if x.data["entity_id"] == "number.pv_limit"]

    hass.states.async_set("number.pv_limit", "4000", attrs)
    rt.conf = {**rt.conf, "pv_limit_entity": "number.pv_limit", "pv_peak_w": 4000}
    rt.active, rt.import_price = True, -0.01
    await rt._control_solar(time.time(), 300.0, 0.0)
    assert rt.pv_limited
    hass.states.async_set("number.pv_limit", "unavailable")
    n = len(sent())
    await rt.async_set_active(False)
    assert len(sent()) == n  # nothing to send it to
    hass.states.async_set("number.pv_limit", "0", attrs)
    for _ in range(3):
        await _tick(hass, freezer)
    assert sent()[n:] == [4000.0]


async def test_a_slow_forecast_does_not_hold_up_the_control(hass, entry, freezer) -> None:
    """Planning an appliance by itself waits for its forecast apart from the control of battery and chargers."""
    import asyncio  # noqa: PLC0415

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    app = next(iter(rt.appliances.values()))
    real, gate = planning.build_solar, asyncio.Event()

    async def slow(*a, **k):
        await gate.wait()
        return await real(*a, **k)

    app.auto_schedule, app.last_ready = True, False
    app.conf["ready_entity"] = app.adapter.conf["ready_entity"] = "binary_sensor.rdy"
    hass.states.async_set("binary_sensor.rdy", "on")
    with patch.object(planning, "build_solar", slow):
        first = asyncio.ensure_future(rt._async_tick())
        for _ in range(50):
            await asyncio.sleep(0)
        t0 = rt.last_tick
        for _ in range(12):
            freezer.tick(1)
            await rt._async_tick()
        assert rt.last_tick - t0 >= 11 and app.job is not None
        gate.set()
        await first


async def test_ready_again_after_a_drop_out_is_not_a_new_run(hass, entry, freezer) -> None:
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    app = next(iter(rt.appliances.values()))
    app.conf["ready_entity"] = app.adapter.conf["ready_entity"] = "binary_sensor.rdy"
    now = time.time()
    app.auto_schedule = app.last_ready = True
    app.job = Job("old", now - 9000, now, 7200, 1.2, status=JOB_DONE)
    for k, st in enumerate(("on", "unavailable", "on")):
        hass.states.async_set("binary_sensor.rdy", st)
        await rt._control_appliance(now + k, app)
    assert app.job.job_id == "old"


async def test_planning_by_itself_needs_a_machine_that_tells_it_is_ready(hass, entry, freezer) -> None:
    """Without that entity nobody knows a machine was filled: nothing is planned that nobody asked for."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    app = next(iter(rt.appliances.values()))
    app.auto_schedule, app.last_ready = True, False
    await rt._control_appliance(time.time(), app)
    assert app.job is None
    app.conf["ready_entity"] = app.adapter.conf["ready_entity"] = "binary_sensor.rdy"
    for state in ("off", "on"):
        hass.states.async_set("binary_sensor.rdy", state)
        await rt._control_appliance(time.time(), app)
    assert app.job is not None and app.job.status == "waiting"


async def test_ready_too_late_for_the_usual_time_is_planned_for_the_next_day(hass, entry, freezer) -> None:
    """Two hours, ready by 07:00, filled at 05:30: nobody asked for this morning, so it is tomorrow's. A time that was
    asked for this run stays as it is."""
    await hass.config.async_set_time_zone("Europe/Amsterdam")
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    app = next(iter(rt.appliances.values()))
    at = lambda job: dt_util.as_local(dt_util.utc_from_timestamp(job.finish_by)).strftime("%d %H:%M")  # noqa: E731
    freezer.move_to("2026-12-07 05:30:00+01:00")
    assert at(rt._new_job(app)) == "08 07:00"
    assert at(rt._new_job(app, duration_min=60)) == "07 07:00"
    assert at(rt._new_job(app, earliest=dt_util.now() + timedelta(hours=1), duration_min=60)) == "08 07:00"
    app.conf["max_ahead_h"] = 72
    later = dt_util.now() + timedelta(hours=26)  # not before 07:30 tomorrow: tomorrow's 07:00 is too early as well
    assert at(rt._new_job(app, earliest=later)) == "09 07:00"
    asked = dt_util.now().replace(hour=7, minute=0)
    assert at(rt._new_job(app, finish_by=asked)) == "07 07:00"
    app.finish_by = asked
    assert at(rt._new_job(app)) == "07 07:00"
    app.finish_by = None
    freezer.move_to("2027-03-27 05:30:00+01:00")  # the clock goes forward that night
    assert at(rt._new_job(app)) == "28 07:00"


async def test_the_energy_asked_for_a_run_goes_before_the_learned_curve(hass, entry, freezer) -> None:
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    app = next(iter(rt.appliances.values()))
    app.learned.add(0.1, 3600.0, [100.0] * 60)
    rt._new_job(app, duration_min=60, energy_kwh=2.0)
    asked = rt._appliance_inputs(time.time())[0].profile
    assert asked.peak_w >= 2000 and asked.power_between(0.0, 0.0, 3600.0) == pytest.approx(2000)
    rt._new_job(app)
    assert rt._appliance_inputs(time.time())[0].profile.curve_w  # nothing asked: as it was learned


async def test_a_running_machine_survives_a_drop_out_of_its_meter(hass, entry, freezer) -> None:
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    rt.active = True
    app = next(iter(rt.appliances.values()))
    now = time.time()
    app.conf["start_entity"] = "switch.h"
    app.adapter.conf.update(actuator="switch", start_entity="switch.h", switch_off_after=True, power_entity="sensor.hp", running_threshold_w=10)
    offs = async_mock_service(hass, "homeassistant", "turn_off")
    hass.states.async_set("switch.h", "on")
    hass.states.async_set("sensor.hp", "500", W)
    app.job = Job("j", now - 7300, now + 7200, 7200, 1.2, status=JOB_RUNNING, started_t=now - 7201)
    await rt._control_appliance(now, app)
    hass.states.async_set("sensor.hp", "unavailable")
    for k in range(5):
        await rt._control_appliance(now + 1 + k, app)
    assert app.job.status == JOB_RUNNING and not offs


async def test_an_unreadable_recorder_does_not_plan_in_a_loop(hass, entry, freezer) -> None:
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    reads = 0

    async def none(*a, **k):
        nonlocal reads
        reads += 1
        return {}

    with patch.object(history, "hourly_means", none):
        rt._history_day = None
        rt.request_replan()
        runs = rt.plan_runs
        await _tick(hass, freezer, 30)
    assert rt.plan_runs - runs <= 4 and reads <= 4


async def test_another_battery_starts_with_a_clean_book(hass, entry, freezer) -> None:
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    b = rt.battery
    b.ledger = ChargeCostLedger(9.0, 3.0)
    b.test_results = {"roundtrip": {"x": 1}}
    data = rt._data()
    data["tuning"]["battery_id"] = "removed-battery"
    b.ledger, b.test_results = ChargeCostLedger(), {}
    with patch.object(rt.store, "async_load", AsyncMock(return_value=data)):
        await rt._restore()
    assert b.ledger.as_dict() == {"energy_kwh": 0.0, "cost": 0.0} and b.test_results == {}


async def test_a_missed_departure_is_remembered(hass, entry, freezer) -> None:
    """Overdue survives a restart, and a new departure ends it."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers.values()))
    ch.connected, ch.mode, ch.target_soc = True, "smart", 80
    ch.soc.manual(time.time(), 40)
    now = time.time()
    ch.last_deadline = now - 60
    rt._ev_inputs(now)
    assert ch.overdue and "overdue" in rt._data()["chargers"][ch.subentry_id]
    nl = dt_util.now() + timedelta(hours=20)
    rt.update_charger(ch.subentry_id, departure=nl.time().replace(microsecond=0))
    assert (rt._ev_inputs(now)[0].request.deadline - now) / 3600 == pytest.approx(20, abs=0.1)


async def test_planning_by_itself_cannot_be_switched_on_without_a_ready_entity(hass, entry, freezer) -> None:
    await _setup(hass, entry, freezer)
    app = next(iter(entry.runtime_data.appliances.values()))
    switch = {"entity_id": _entity(hass, "appliance_auto_schedule")}
    app.auto_schedule = False
    app.conf.pop("ready_entity", None)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("switch", "turn_on", switch, blocking=True)
    assert not app.auto_schedule
    app.conf["ready_entity"] = "binary_sensor.rdy"
    await hass.services.async_call("switch", "turn_on", switch, blocking=True)
    assert app.auto_schedule
