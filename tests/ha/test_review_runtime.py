"""Regressions from the code review: control paths of the runtime (stop conditions, budgets, fallbacks)."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed, async_mock_service

import time

import pytest
from homeassistant.config_entries import ConfigSubentryData

from custom_components.homeems.const import DOMAIN
from custom_components.homeems.core.measurement import SignalBuffer
from test_init import APPLIANCE, BATTERY, CHARGER, MONITOR, OPTIONS, _entity, _set_states, _setup


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """The same set of devices as test_init's: a battery, a charger, an appliance and a monitor."""
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type="battery", title="Battery", data=BATTERY, unique_id=None),
        ConfigSubentryData(subentry_type="ev_charger", title="Driveway", data=CHARGER, unique_id=None),
        ConfigSubentryData(subentry_type="appliance", title="Dishwasher", data=APPLIANCE, unique_id=None),
        ConfigSubentryData(subentry_type="appliance", title="Washer", data=MONITOR, unique_id=None),
    ])
    e.add_to_hass(hass)
    return e


async def _tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory, n: int = 1, **states) -> None:
    for _ in range(n):
        freezer.tick(timedelta(seconds=1))
        _set_states(hass, **states)
        for k, v in states.get("extra", {}).items():
            hass.states.async_set(k, v)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()


async def test_battery_off_stops_at_once_while_the_soc_is_gone(hass: HomeAssistant, entry: MockConfigEntry,
                                                               freezer: FrozenDateTimeFactory) -> None:
    """Point 23: charging at 1000 W, the state of charge goes unavailable, the user picks "off" within the grace
    period: the next step writes 0 W, it does not hold the old power until the state of charge comes back."""
    await _setup(hass, entry, freezer)
    writes = async_mock_service(hass, "number", "set_value")
    await hass.services.async_call("switch", "turn_on", {"entity_id": _entity(hass, "control_active")}, blocking=True)
    await hass.services.async_call("select", "select_option", {"entity_id": _entity(hass, "battery_mode"),
                                                               "option": "charge"}, blocking=True)
    await _tick(hass, freezer, 3)
    bat = entry.runtime_data.battery
    assert bat.setpoint_w > 0
    writes.clear()
    hass.states.async_set("sensor.bat_soc", "unavailable")
    freezer.tick(timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    await hass.services.async_call("select", "select_option", {"entity_id": _entity(hass, "battery_mode"),
                                                               "option": "off"}, blocking=True)
    freezer.tick(timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert bat.setpoint_w == 0 and bat.decision.reason == "mode_off"
    assert [float(c.data["value"]) for c in writes if c.data["entity_id"] == "number.bat_setpoint"][-1:] == [0.0]


def _own(ch, watts: float, t: float, max_age: float = 120) -> None:
    buf = SignalBuffer(max_age=max_age)
    buf.add(t, watts)
    ch.power_buffer = buf


async def _three_phase(hass, freezer, options: dict, chargers: int = 1, charger: dict | None = None) -> MockConfigEntry:
    subs = [ConfigSubentryData(subentry_type="ev_charger", title=f"Charger {i}",
                               data={**CHARGER, "name": f"Charger {i}",
                                     "current_entity": "number.charger_current" + (f"_{i}" if i else ""), **(charger or {})},
                               unique_id=None) for i in range(chargers)]
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={**OPTIONS, "phases": 3, **options}, subentries_data=subs)
    e.add_to_hass(hass)
    await _setup(hass, e, freezer)
    return e


def _amps(hass, values: dict[str, str]) -> None:
    for ent, v in values.items():
        hass.states.async_set(ent, v, {"unit_of_measurement": "A", "device_class": "current"})


async def test_only_fast_phase_meters_guard_their_phases(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Point 33: three fast phase sensors and no calibrated ones are three phase channels (23, 2, 2 A on L1-L3),
    not an even estimate from the grid power; a partial list keeps its phases and marks the rest unknown."""
    fast = ["sensor.f1", "sensor.f2", "sensor.f3"]
    e = await _three_phase(hass, freezer, {"phase_current_fast_entities": fast})
    rt = e.runtime_data
    _amps(hass, dict(zip(fast, ["23", "2", "2"])))
    await hass.async_block_till_done()
    now = time.time()
    rt._sample(now)
    assert rt._phase_currents(now, 6200) == [23.0, 2.0, 2.0]
    assert rt.phase_quality == ["measured"] * 3 and rt.phases_measured


async def test_partial_phase_meters_keep_the_known_phases(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    fast = ["sensor.f1", "sensor.f2"]
    e = await _three_phase(hass, freezer, {"phase_current_fast_entities": fast})
    rt = e.runtime_data
    _amps(hass, dict(zip(fast, ["10", "3"])))
    await hass.async_block_till_done()
    now = time.time()
    rt._sample(now)
    i = rt._phase_currents(now, 4600)
    assert i[:2] == [10.0, 3.0] and i[2] == pytest.approx(4600 / 230)
    assert rt.phase_quality == ["measured", "measured", "unknown"] and not rt.phases_measured


async def test_phase_meter_out_frees_no_unmeasured_room(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Point 1: 24 A per phase, 23 A on the charger's phase (L1), the meter of L2 out: at most 1 A more for the car
    (was 16.33 A from the net power spread evenly). Its own phase out: no room at all from an estimate."""
    meters = ["sensor.l1", "sensor.l2", "sensor.l3"]
    e = await _three_phase(hass, freezer, {"phase_current_entities": meters})
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    now = time.time()
    _own(ch, 0.0, now)
    _amps(hass, {"sensor.l1": "23", "sensor.l3": "1"})
    hass.states.async_set("sensor.l2", "unavailable")
    await hass.async_block_till_done()
    rt._sample(now)
    rt.grid_w = 23 * 230 + 230.0
    phase_i = rt._phase_currents(now, rt.grid_w)
    assert rt.phase_quality == ["measured", "unknown", "measured"]
    assert rt._free_room(now, ch, phase_i) <= 1.0 + 1e-6
    # the charger's own phase out (L1): the worst case there, nothing to give
    hass.states.async_set("sensor.l1", "unavailable")
    _amps(hass, {"sensor.l2": "1"})
    await hass.async_block_till_done()
    rt._sample(now)
    phase_i = rt._phase_currents(now, rt.grid_w)
    assert phase_i[0] == pytest.approx(rt.grid_w / 230) and rt._free_room(now, ch, phase_i) <= 0.0


async def test_two_chargers_share_one_phase_budget(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Point 3: two chargers on L1 (24 A, 13 A background): together at most 11 A more. What one was sent and does
    not show yet is not offered to the other; once its meter shows it, it counts once (in the measurement)."""
    e = await _three_phase(hass, freezer, {}, chargers=2)
    rt = e.runtime_data
    a, b = rt.chargers.values()
    now = time.time()
    _own(a, 0.0, now)
    _own(b, 0.0, now)
    rt.phases_measured = True
    rt.phase_channels = [object()]  # measured phases (not the even estimate)
    phase_i = [13.0, 0.0, 0.0]
    assert rt._free_room(now, a, phase_i) == pytest.approx(11.0)
    a.current_a = a.controller.current_a = 11.0
    a.raise_t = now  # sent, not yet seen
    assert rt._free_room(now, b, phase_i) == pytest.approx(0.0)
    # a's meter shows it now (and so does the phase): counted once
    _own(a, 11 * 230.0, now)
    assert rt._free_room(now, b, [24.0, 0.0, 0.0]) == pytest.approx(0.0)
    # a reduction frees nothing until it is measured
    a.current_a = a.controller.current_a = 6.0
    assert rt._free_room(now, b, [24.0, 0.0, 0.0]) == pytest.approx(0.0)


async def test_another_load_is_not_the_cars_without_a_recent_raise(hass: HomeAssistant, entry: MockConfigEntry,
                                                                   freezer: FrozenDateTimeFactory) -> None:
    """Point 25: 16 A offered, the car takes 6 A; a house load of 12 A comes without HomeEMS having raised the
    current: it stays house load (free 24 - 18 + 6 = 12... minus the new load), not up to 10 A of the car's."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers.values()))
    now = time.time()
    _own(ch, 6 * 230.0, now - 30)
    ch.current_a = ch.controller.current_a = 16.0
    ch.raise_t = None
    assert rt._free_room(now, ch, [6.0]) == pytest.approx(24.0)  # steady: the 6 A are the car's
    free = rt._free_room(now + 1, ch, [18.0])  # +12 A, the charger's reading unchanged
    assert free == pytest.approx(12.0)
    # a real raise just sent: the rise up to what it was offered is the car's for a short while
    ch.own_ref_t = None
    ch.raise_t = now
    rt._free_room(now, ch, [6.0])
    assert rt._free_room(now + 1, ch, [18.0]) == pytest.approx(22.0)  # 10 A of the 12 A is the car still starting


async def test_stale_charger_reading_is_not_subtracted(hass: HomeAssistant, entry: MockConfigEntry,
                                                      freezer: FrozenDateTimeFactory) -> None:
    """Point 2: the charger's own power from a reading that went quiet frees no room; fresh again, it counts."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers.values()))
    now = time.time()
    ch.current_a = ch.controller.current_a = 0.0
    _own(ch, 10 * 230.0, now - 500)  # last said 10 A, long ago
    assert rt._free_room(now, ch, [20.0]) == pytest.approx(4.0)
    _own(ch, 10 * 230.0, now - 1)
    ch.own_ref_t = None
    assert rt._free_room(now, ch, [20.0]) == pytest.approx(14.0)


async def test_two_devices_on_one_actuator_are_not_controlled(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Point 35: two chargers on the same current setting give it no opposite commands: neither is controlled (a
    repair issue names them); a third device on its own actuator and a shared read-only sensor stay usable."""
    from homeassistant.helpers import issue_registry as ir

    subs = [ConfigSubentryData(subentry_type="ev_charger", title=f"Charger {i}", data={**CHARGER, "name": f"Charger {i}"},
                               unique_id=None) for i in range(2)]
    subs.append(ConfigSubentryData(subentry_type="battery", title="Battery", data=BATTERY, unique_id=None))
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=subs)
    e.add_to_hass(hass)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    assert not rt.chargers and rt.battery is not None
    assert len(rt.conflicts) == 2 and all(v == ["number.charger_current"] for v in rt.conflicts.values())
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"{e.entry_id}_actuator_conflict") is not None


async def test_services_check_the_callers_rights(hass: HomeAssistant, entry: MockConfigEntry,
                                                 freezer: FrozenDateTimeFactory, hass_admin_user,
                                                 hass_read_only_user) -> None:
    """Point 17: an admin and an automation (no user) may act; a user without control over the device may not, and
    nothing changes for that refused call."""
    from homeassistant.core import Context
    from homeassistant.exceptions import Unauthorized
    from homeassistant.helpers import device_registry as dr

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    devs = {d.name: d.id for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)}
    ch = next(iter(rt.chargers.values()))
    before = ch.target_soc
    with pytest.raises(Unauthorized):
        await hass.services.async_call(DOMAIN, "set_ev_target", {"device_id": devs["Driveway"], "target_soc": 55},
                                       blocking=True, context=Context(user_id=hass_read_only_user.id))
    assert ch.target_soc == before
    with pytest.raises(Unauthorized):
        await hass.services.async_call(DOMAIN, "replan", {}, blocking=True,
                                       context=Context(user_id=hass_read_only_user.id))
    await hass.services.async_call(DOMAIN, "set_ev_target", {"device_id": devs["Driveway"], "target_soc": 55},
                                   blocking=True, context=Context(user_id=hass_admin_user.id))
    assert ch.target_soc == 55
    await hass.services.async_call(DOMAIN, "set_ev_target", {"device_id": devs["Driveway"], "target_soc": 60},
                                   blocking=True)  # an automation
    assert ch.target_soc == 60


async def test_a_new_end_time_reaches_the_waiting_job_and_replans(hass: HomeAssistant, entry: MockConfigEntry,
                                                                 freezer: FrozenDateTimeFactory) -> None:
    """Point 44: a changed end time of a waiting job lands in that job and asks for a new plan; the same value
    again asks for nothing."""
    from homeassistant.util import dt as dt_util

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    sid = next(s for s, a in rt.appliances.items() if a.name == "Dishwasher")
    job = await rt.async_schedule(sid)
    rt._replan_requested = False
    new = dt_util.now() + timedelta(hours=10)
    rt.update_appliance(sid, finish_by=new)
    assert rt.appliances[sid].job is job and job.finish_by == new.timestamp()
    assert rt._replan_requested
    rt._replan_requested = False
    rt.update_appliance(sid, finish_by=new)
    assert not rt._replan_requested


async def test_battery_without_a_power_sensor_books_no_energy_from_its_setpoint(hass: HomeAssistant,
                                                                               freezer: FrozenDateTimeFactory) -> None:
    """Point 38: no power sensor, a setpoint of 1200 W shown in shadow mode: no battery energy in the report."""
    conf = {k: v for k, v in BATTERY.items()
            if k not in ("battery_power_entity", "charge_energy_entity", "discharge_energy_entity")}
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type="battery", title="Battery", data=conf, unique_id=None)])
    e.add_to_hass(hass)
    await _setup(hass, e, freezer)
    hass.states.async_set("number.bat_setpoint", "1200", {"min": -2000, "max": 2000})
    for _ in range(20):
        freezer.tick(timedelta(seconds=1))
        _set_states(hass)
        hass.states.async_set("number.bat_setpoint", "1200", {"min": -2000, "max": 2000})
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    rt = e.runtime_data
    day = max(rt.ledger.days)
    assert rt.ledger.days[day]["bin"] == 0 and rt.ledger.days[day]["bout"] == 0


async def test_battery_energy_follows_its_counters(hass: HomeAssistant, entry: MockConfigEntry,
                                                  freezer: FrozenDateTimeFactory) -> None:
    """Point 38: with its own kWh counters the battery's energy of the day is their increase."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    for i in range(30):
        freezer.tick(timedelta(seconds=1))
        _set_states(hass)
        hass.states.async_set("sensor.bat_in", str(round(10 + 0.01 * i, 3)), {"unit_of_measurement": "kWh"})
        hass.states.async_set("sensor.bat_out", "5", {"unit_of_measurement": "kWh"})
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    day = rt.ledger.day(max(rt.ledger.days))
    assert day["bat_src"] == "counter"
    assert 0.2 <= day["bin"] <= 0.3 and day["bout"] == 0


async def test_solar_limit_keeps_an_outer_limit_and_its_actuator(hass: HomeAssistant, entry: MockConfigEntry,
                                                                 freezer: FrozenDateTimeFactory) -> None:
    """Points 14 and 36: a 40 % limit set by someone else stays the upper bound; a give-back of 0 % is a real value;
    a give-back kept for a replaced inverter is never written to the new one."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    writes = async_mock_service(hass, "number", "set_value")
    attrs = {"unit_of_measurement": "%", "min": 0, "max": 100, "step": 1}
    hass.states.async_set("number.pv_limit", "40", attrs)
    rt.conf = {**rt.conf, "pv_limit_entity": "number.pv_limit", "pv_peak_w": 4000}
    rt.active = True
    rt.import_price, rt.export_price = 0.25, -0.05
    rt.limiter.number = lambda i: 3200.0  # HomeEMS asks for 80 %
    await rt._control_solar(time.time(), -1000.0, 0.0)
    assert all(float(w.data["value"]) <= 40 for w in writes)
    # a restart with a give-back kept for another inverter: nothing is written to the new one
    writes.clear()
    data = {"pv_limited": True, "pv_restore": 42.0, "pv_restore_for": {"entity": "number.old_inverter", "unit": "%"}}
    hass.states.async_set("number.pv_limit", "100", attrs)
    rt._restore_pv(data)
    assert not rt.pv_limited and rt.pv_restore is None
    await rt._release_solar(force=True)
    assert not writes
    # 0 % was the original setting: it is given back as 0, not skipped
    rt.pv_limited, rt.pv_restore, rt.pv_restore_for = True, 0.0, {"entity": "number.pv_limit", "unit": "%"}
    hass.states.async_set("number.pv_limit", "10", attrs)
    await rt._release_solar(force=True)
    assert float(writes[-1].data["value"]) == 0 and rt.pv_limited  # sent, not yet shown
    hass.states.async_set("number.pv_limit", "0", attrs)
    await rt._release_solar()
    assert not rt.pv_limited


async def test_discharge_floor_keeps_the_export_limit(hass: HomeAssistant, entry: MockConfigEntry,
                                                      freezer: FrozenDateTimeFactory) -> None:
    """Point 21: 800 W exported already and a 1000 W export limit leave 200 W of extra discharge; a limit of 0 W
    leaves none beyond the house; one rule for normal, manual and test discharges."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    rt.grid.export_limit_w = 1000.0
    assert rt._discharge_floor(-800.0, 0.0) == -200.0
    rt.grid.export_limit_w = 0.0
    assert rt._discharge_floor(-800.0, 0.0) == 0.0
    assert rt._discharge_floor(500.0, 0.0) == -500.0  # the house's own use may be covered


async def test_guard_sees_an_importing_phase_on_net_export(hass: HomeAssistant, entry: MockConfigEntry,
                                                           freezer: FrozenDateTimeFactory) -> None:
    """Point 21: three phases, net export of 1000 W, the battery's phase imports 27 A while the others export:
    the guard still sees 27 A; a phase whose current can only be export is not import."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    rt.phase_quality = ["measured"] * 3
    # L1 imports 27 A (6210 W), L2 and L3 export 7300 W together: net about -1090 W
    assert rt._phase_import_a(0, [27.0, 16.0, 16.0], -1150.0) == 27.0
    # 27 A on L1 with the others nearly idle cannot be import on a net export: it exports itself
    assert rt._phase_import_a(0, [27.0, 1.0, 1.0], -5800.0) == 0.0
    rt.phase_quality = ["estimated"] * 3
    assert rt._phase_import_a(0, [9.0, 9.0, 9.0], -1000.0) == 0.0


async def test_battery_that_takes_no_sun_gives_its_room_to_the_car(hass: HomeAssistant, entry: MockConfigEntry,
                                                                   freezer: FrozenDateTimeFactory) -> None:
    """Point 41: 1800 W exported, a battery that could take 2000 W but takes 0 W: after the confirmation window the
    car gets the room; a battery that really charges keeps its priority."""
    from custom_components.homeems.const import DEFAULTS

    BAT_SUN_CONFIRM_S = DEFAULTS["tune_battery_idle_s"]

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    rt.active = True
    bat = rt.battery
    bat.mode = "auto"
    from custom_components.homeems.core.battery_control import BatteryDecision
    bat.decision = BatteryDecision("pi", 0.0, max_charge_w=2000.0)
    t0 = 1000.0
    assert rt._battery_sun_room(t0, 0.0) == 2000.0
    assert rt._battery_sun_room(t0 + BAT_SUN_CONFIRM_S - 1, 0.0) == 2000.0
    assert rt._battery_sun_room(t0 + BAT_SUN_CONFIRM_S + 1, 0.0) == 0.0 and rt.sun_room_released
    # it takes the sun again: its room is reserved again
    assert rt._battery_sun_room(t0 + BAT_SUN_CONFIRM_S + 2, 1500.0) == 500.0 and not rt.sun_room_released


async def test_a_hanging_battery_call_does_not_hold_up_a_charger_reduction(hass: HomeAssistant, entry: MockConfigEntry,
                                                                           freezer: FrozenDateTimeFactory) -> None:
    """Point 4: the battery's call hangs; the next control step still sends the charger's reduction, and on the
    battery only the newest command follows the hanging one."""
    import asyncio

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    rt.active = False  # only this test's writes (the control loop writes nothing in shadow mode)
    gate = asyncio.Event()
    sent: list = []

    async def hanging(value):
        sent.append(("battery", value))
        await gate.wait()
        return True

    async def charger(value):
        sent.append(("charger", value))
        return True

    async def write(key, factory):
        # the frozen test clock does not run on its own: let the write's wait time pass
        task = asyncio.ensure_future(rt._write_latest(key, factory, wait=0.5))
        for _ in range(20):
            if task.done():
                break
            freezer.tick(timedelta(seconds=0.1))
            await asyncio.sleep(0)
        return await task

    assert await write("battery", lambda: hanging(1000)) is None  # on its way
    assert await write("battery", lambda: hanging(800)) is None   # waits (replaced below)
    assert await write("battery", lambda: hanging(0)) is None     # the newest wins
    assert await write("charger:x", lambda: charger(6)) is True   # not held up
    assert sent == [("battery", 1000), ("charger", 6)]
    gate.set()
    await rt._writes["battery"]
    assert sent == [("battery", 1000), ("charger", 6), ("battery", 0)]  # 800 was never sent


async def test_a_setup_that_fails_halfway_leaves_nothing_running(hass: HomeAssistant, entry: MockConfigEntry,
                                                                 freezer: FrozenDateTimeFactory) -> None:
    """Point 13: a platform fails to set up after the runtime started: its timers and listeners are gone."""
    from unittest.mock import patch

    freezer.move_to("2026-12-07 20:00:00+00:00")
    _set_states(hass)
    with patch.object(hass.config_entries, "async_forward_entry_setups", side_effect=RuntimeError("platform")):
        assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    rt = entry.runtime_data
    assert rt._stopping and not rt._unsubs


async def test_the_planner_gets_a_snapshot_of_the_consumption(hass: HomeAssistant, entry: MockConfigEntry,
                                                             freezer: FrozenDateTimeFactory) -> None:
    """Point 13: the plan computes on its own copy of the house use: the runtime may change it meanwhile."""
    from unittest.mock import patch

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    seen = []
    import custom_components.homeems.extras as extras_mod
    real = extras_mod.make_plan

    def spy(now, tariff, consumption, *a, **kw):
        seen.append(consumption)
        return real(now, tariff, consumption, *a, **kw)

    with patch.object(extras_mod, "make_plan", spy):
        rt.request_replan()
        await rt.async_plan()
    assert seen and seen[0] is not rt.consumption


async def test_session_energy_from_a_kwh_meter_only(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Points 11 and 37: a charger with only a kWh meter (no power sensor) still counts its session energy."""
    conf = {k: v for k, v in CHARGER.items() if k != "charger_power_entity"}
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type="ev_charger", title="Driveway", data=conf, unique_id=None)])
    e.add_to_hass(hass)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    assert ch.energy_proof in ("meter", "soc")
    start = ch.session_kwh
    for i in range(1, 6):
        freezer.tick(timedelta(seconds=1))
        _set_states(hass)
        hass.states.async_set("sensor.charger_energy", str(1000 + 0.1 * i), {"unit_of_measurement": "kWh"})
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert abs(ch.session_kwh - start - 0.5) < 0.11


async def test_departure_on_a_chosen_date(hass: HomeAssistant, entry: MockConfigEntry,
                                          freezer: FrozenDateTimeFactory) -> None:
    """A departure further away than tomorrow: any moment up to DEPARTURE_MAX_DAYS ahead, set through its date-time
    entity. It holds for this charge, a moment past is refused, beyond the maximum it is capped, and once it has
    passed it is the next departure again."""
    from homeassistant.exceptions import HomeAssistantError
    from homeassistant.util import dt as dt_util

    from custom_components.homeems.const import DEPARTURE_MAX_DAYS

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers.values()))
    ent = _entity(hass, "ev_departure_at")
    now = time.time()
    when = dt_util.as_local(dt_util.utc_from_timestamp(now + 5 * 86400)).replace(hour=18, minute=30, second=0, microsecond=0)
    plans = rt.plan_runs
    await hass.services.async_call("datetime", "set_value", {"entity_id": ent, "datetime": when}, blocking=True)
    await hass.async_block_till_done()
    assert ch.departure_day == "date" and rt.charger_deadline(ch, now) == when.timestamp()
    assert hass.states.get(_entity(hass, "ev_departure_day")).state == "date"
    assert dt_util.parse_datetime(hass.states.get(ent).state).timestamp() == when.timestamp()
    assert rt.plan_runs > plans or rt._replan_requested  # a new departure asks for a new plan

    # a moment past is refused, the chosen date stays
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("datetime", "set_value", {"entity_id": ent,
                                       "datetime": dt_util.as_local(dt_util.utc_from_timestamp(now - 3600))}, blocking=True)
    assert rt.charger_deadline(ch, now) == when.timestamp()

    # further than the planner looks: capped
    far = dt_util.as_local(dt_util.utc_from_timestamp(now + (DEPARTURE_MAX_DAYS + 10) * 86400))
    await hass.services.async_call("datetime", "set_value", {"entity_id": ent, "datetime": far}, blocking=True)
    assert rt.charger_deadline(ch, now) <= now + DEPARTURE_MAX_DAYS * 86400 + 1

    # once passed: the usual next departure again
    await hass.services.async_call("datetime", "set_value", {"entity_id": ent, "datetime": when}, blocking=True)
    later = when.timestamp() + 60
    nxt = rt.charger_deadline(ch, later)
    assert ch.departure_day == "next" and nxt is not None and later < nxt <= later + 86400


async def test_price_forecaster_starts_from_its_own_price_statistics(hass: HomeAssistant, entry: MockConfigEntry,
                                                                      freezer: FrozenDateTimeFactory,
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """HomeEMS's own import price sensor has hourly statistics in the recorder: they fill the price forecaster at
    once (the list sensor's attribute with all prices is not recorded), so a forecast is there without waiting days."""
    from custom_components.homeems.parts import planning as rt_mod
    from custom_components.homeems.core.price_forecast import MIN_DAYS

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    own = _entity(hass, "import_price")
    end = int(time.time() // 3600 * 3600)
    asked = {}

    async def means(_hass, ids, start, stop, period="hour"):
        asked["ids"] = ids
        return {own: {float(end - i * 3600): 0.20 + 0.05 * ((end - i * 3600) // 3600 % 24 > 16) for i in range(1, 10 * 24)}}

    monkeypatch.setattr(rt_mod, "hourly_means", means)
    fc = rt.price_fc["imp"]
    fc.hours.clear()
    await rt._seed_own_price_stats(fc)
    assert asked["ids"] == [own]
    assert fc.days() >= MIN_DAYS and fc.info()["ready"]


async def test_battery_energy_of_a_day_from_the_counters_hourly_statistics(hass: HomeAssistant, entry: MockConfigEntry,
                                                                           freezer: FrozenDateTimeFactory,
                                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    """The day counted 8.7 kWh charged from the battery's power (AC side) while the battery's own counters say
    8.0 kWh: the counters' hourly statistics replace the power for every hour they know, also the hours before
    HomeEMS read the counters live; the running hour keeps its power."""
    from homeassistant.util import dt as dt_util

    from custom_components.homeems.parts import history as rt_mod

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    now = dt_util.now()
    day = now.date().isoformat()
    d0 = dt_util.start_of_local_day(now)
    led = rt.ledger
    led.add(day, 1.0, 0.0, 0.0, None, 0.25, 0.1, None, hour=0)  # the day exists
    h = led.hours[day]
    h["bin"][0], h["bin"][1] = 5.35, 3.34
    led.days[day]["bin"] = 8.69
    counters = {"sensor.bat_in": {(d0 + timedelta(hours=0)).timestamp(): 4.9, (d0 + timedelta(hours=1)).timestamp(): 3.1,
                                  (d0 + timedelta(hours=6)).timestamp(): 0.0},
                "sensor.bat_out": {(d0 + timedelta(hours=0)).timestamp(): 0.0, (d0 + timedelta(hours=1)).timestamp(): 0.0,
                                   (d0 + timedelta(hours=6)).timestamp(): 0.0}}

    async def energy(_hass, ids, start, end):
        return counters

    monkeypatch.setattr(rt_mod, "hourly_energy", energy)
    await rt._fill_battery_counter_hours()
    out = led.day(day)
    assert out["bat_src"] == "counter" and abs(out["bin"] - 8.0) < 1e-9
    assert out["hours"]["bin"][:2] == [4.9, 3.1]
    # saved and restored: the same
    from custom_components.homeems.core.report import EnergyLedger
    again = EnergyLedger()
    again.restore(led.to_dict())
    again.restore_hours(led.hours_dict())
    assert again.day(day)["bat_src"] == "counter" and abs(again.day(day)["bin"] - 8.0) < 1e-6
    # an hour the statistics miss (a recorder gap) keeps its power for that hour only; still the counters' day
    h["bin"][5] = 1.0
    out = led.day(day)
    assert out["bat_src"] == "counter" and abs(out["bin"] - 9.0) < 1e-9 and led.days[day]["r_u"] == 1
    # the running hour, after the last hour in the statistics: the counters as read live, not the power
    led.add_battery_counters(day, 7, 60.0, 0.4, 0.0)
    h["bin"][7] = 0.47
    assert abs(led.day(day)["bin"] - 9.4) < 1e-9


async def test_day_from_the_recorder_takes_the_battery_counters(hass: HomeAssistant, entry: MockConfigEntry,
                                                                freezer: FrozenDateTimeFactory,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    """A day from before HomeEMS counted, built from the recorder: the battery's energy per hour comes from its own
    counters where they have the hour, not from its mean power."""
    from homeassistant.util import dt as dt_util

    from custom_components.homeems.parts import history, reports

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    d0 = dt_util.start_of_local_day(dt_util.now()) - timedelta(days=3)
    day = d0.date().isoformat()
    t0, t1 = d0.timestamp(), (d0 + timedelta(hours=1)).timestamp()

    async def means(_hass, ids, start, end, period="hour"):
        return {"sensor.grid_power": {t0: 2500.0, t1: 300.0}, "sensor.bat_power": {t0: 2000.0, t1: -500.0}}

    async def energy(_hass, ids, start, end):
        return {"sensor.bat_in": {t0: 1.8, t1: 0.0}, "sensor.bat_out": {t0: 0.0, t1: 0.6}}

    monkeypatch.setattr(reports, "hourly_means", means)
    monkeypatch.setattr(history, "hourly_energy", energy)
    hours = await rt._day_from_recorder(day)
    assert hours["bin"][:2] == [1.8, 0.0] and hours["bout"][:2] == [0.0, 0.6]  # the power said 2.0 and 0.5


async def test_energy_counted_as_chosen_per_device(hass: HomeAssistant, entry: MockConfigEntry,
                                                   freezer: FrozenDateTimeFactory) -> None:
    """Per device the user picks how its energy is counted: the automatic choice is its own kWh counter when it has
    one; "power" counts its power whatever counters it has; a choice whose meter is gone falls back to power."""
    from custom_components.homeems.const import (CONF_ENERGY_SOURCE, ENERGY_AUTO, ENERGY_COUNTER, ENERGY_FAST,
                                                 ENERGY_POWER)

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    choose = rt._energy_choice
    assert choose({CONF_ENERGY_SOURCE: ENERGY_AUTO}, True) == ENERGY_COUNTER
    assert choose({}, False) == ENERGY_POWER
    assert choose({CONF_ENERGY_SOURCE: ENERGY_POWER}, True) == ENERGY_POWER
    assert choose({CONF_ENERGY_SOURCE: ENERGY_COUNTER}, False) == ENERGY_POWER
    assert choose({CONF_ENERGY_SOURCE: ENERGY_FAST}, True, has_fast=False) == ENERGY_POWER
    assert choose({CONF_ENERGY_SOURCE: ENERGY_FAST}, True, has_fast=True) == ENERGY_FAST
    assert rt.battery_energy_source() == ENERGY_COUNTER  # it has both counters

    # the washer counted with its own counter: what the counter went up, not its power
    sid = next(s for s, m in rt.monitors.items())
    hass.states.async_set("sensor.washer_energy", "10.00", {"unit_of_measurement": "kWh"})
    assert rt._ledger_devices({sid: 2000.0}, 1.0)[sid] == 0.0  # the baseline
    hass.states.async_set("sensor.washer_energy", "10.01", {"unit_of_measurement": "kWh"})
    assert abs(rt._ledger_devices({sid: 2000.0}, 10.0)[sid] - 3600.0) < 1e-6  # 0.01 kWh in 10 s
    # counted by power when chosen so
    rt.monitors[sid].conf = {**rt.monitors[sid].conf, CONF_ENERGY_SOURCE: ENERGY_POWER}
    assert rt._ledger_devices({sid: 2000.0}, 10.0)[sid] == 2000.0

    # the battery by its power: the day ledger leaves its counters
    rt.battery.conf = {**rt.battery.conf, CONF_ENERGY_SOURCE: ENERGY_POWER}
    assert rt.battery_energy_source() == ENERGY_POWER
    await _tick(hass, freezer, 2)
    assert rt.ledger.use_counters is False


async def test_car_capacity_and_range_from_its_own_sensors(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """The car's integration reports its battery capacity and its range: the capacity replaces the one set (and
    is kept while the sensor has no value), the range is shown with the state of charge and, per percent, at the
    target."""
    from custom_components.homeems.websocket import plan_payload

    data = {**CHARGER, "ev_soc_entity": "sensor.car_soc", "ev_capacity_entity": "sensor.car_capacity",
            "ev_range_entity": "sensor.car_range"}
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type="battery", title="Battery", data=BATTERY, unique_id=None),
        ConfigSubentryData(subentry_type="ev_charger", title="Driveway", data=data, unique_id=None),
    ])
    e.add_to_hass(hass)
    hass.states.async_set("sensor.car_soc", "50", {"unit_of_measurement": "%"})
    hass.states.async_set("sensor.car_capacity", "77000", {"unit_of_measurement": "Wh"})
    hass.states.async_set("sensor.car_range", "200", {"unit_of_measurement": "km"})
    await _setup(hass, e, freezer)
    await _tick(hass, freezer, 2)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    assert ch.soc.capacity_kwh == pytest.approx(77.0)
    ch.target_soc = 80
    assert ch.energy_needed_kwh() == pytest.approx(0.3 * 77.0 / ch.car_conf["ev_charge_efficiency"])
    c = plan_payload(rt)["chargers"][0]
    assert c["capacity_kwh"] == 77.0 and c["range_km"] == 200 and c["range_target_km"] == 320

    # no value for a while: the last capacity holds; a range in miles is converted
    hass.states.async_set("sensor.car_capacity", "unavailable")
    await _tick(hass, freezer, 1)
    assert ch.soc.capacity_kwh == pytest.approx(77.0)
    hass.states.async_set("sensor.car_range", "150", {"unit_of_measurement": "mi"})
    await _tick(hass, freezer, 1)
    assert ch.own_range.km == pytest.approx(241.4, abs=0.1)


async def _drive(rt, freezer, coro):
    """Run a write while the frozen test clock moves on (its bounded wait must be able to pass)."""
    import asyncio

    task = asyncio.ensure_future(coro)
    for _ in range(40):
        if task.done():
            break
        freezer.tick(timedelta(seconds=0.1))
        await asyncio.sleep(0)
    return await task


async def test_a_safe_stop_is_the_last_word_after_a_slow_raise(hass: HomeAssistant, entry: MockConfigEntry,
                                                                freezer: FrozenDateTimeFactory) -> None:
    """TODO P0-1: 1000 W on its way (a slow battery), 800 W waiting, then the safe 0 W stop. The review saw 0 → 1000 →
    800 W (the stop went out past the queue). Now: 1000 (cannot be called back), then the stop; 800 is never sent,
    and raises asked while held are refused until the control releases the battery."""
    import asyncio

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    rt.active = False  # only this test's writes
    gate = asyncio.Event()
    sent: list = []

    async def slow(value):
        sent.append(value)
        await gate.wait()
        return True

    assert await _drive(rt, freezer, rt._write_latest("battery", lambda: slow(1000), wait=0.5)) is None
    assert await _drive(rt, freezer, rt._write_latest("battery", lambda: slow(800), wait=0.5)) is None
    assert await _drive(rt, freezer, rt._write_safe("battery", lambda: slow(0), wait=0.5)) is None  # after the 1000
    assert await _drive(rt, freezer, rt._write_latest("battery", lambda: slow(900), wait=0.5)) is None  # refused
    assert sent == [1000]
    gate.set()
    assert await rt._writes["battery"] is True
    assert sent == [1000, 0]  # the stop is the last command; 800 and 900 never went out
    assert rt.write_state["battery"]["safe"] and rt.write_state["battery"]["confirmed"]
    # still held: nothing normal goes out until the control takes it back
    assert await _drive(rt, freezer, rt._write_latest("battery", lambda: slow(700), wait=0.5)) is None
    assert sent == [1000, 0]
    rt._write_release("battery")
    assert await _drive(rt, freezer, rt._write_latest("battery", lambda: slow(700), wait=0.5)) is True
    assert sent == [1000, 0, 700]


async def test_a_refused_stop_stays_reported_and_does_not_release(hass: HomeAssistant, entry: MockConfigEntry,
                                                                  freezer: FrozenDateTimeFactory) -> None:
    """TODO P0-1: a stop the device refuses (or that raises): reported as not confirmed, the actuator stays held."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    rt.active = False

    async def refused():
        return False

    async def boom():
        raise TimeoutError("device timeout")

    assert await _drive(rt, freezer, rt._write_safe("charger:x", refused, wait=0.5)) is False
    assert rt.write_state["charger:x"]["confirmed"] is False and "charger:x" in rt._write_hold
    import pytest as _pytest
    with _pytest.raises(TimeoutError):
        await _drive(rt, freezer, rt._write_safe("charger:x", boom, wait=0.5))
    assert rt.write_state["charger:x"]["confirmed"] is False and "charger:x" in rt._write_hold


async def test_the_safe_state_stops_again_when_the_battery_keeps_its_power(hass: HomeAssistant, entry: MockConfigEntry,
                                                                           freezer: FrozenDateTimeFactory) -> None:
    """TODO P0-1: the stop was confirmed, but the battery still runs (a late command a slow device carried out after
    it): the safe state sends the stop again, a bounded number of times, and then says so."""
    from unittest.mock import AsyncMock, patch

    from custom_components.homeems.parts.common import SAFE_BAT_RETRIES

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    rt.active = True
    bat = rt.battery
    stop = AsyncMock(return_value=True)
    reading = bat.adapter.reading()
    from dataclasses import replace as _replace
    with patch.object(bat.adapter, "async_stop", stop), \
            patch.object(bat.adapter, "reading", return_value=_replace(reading, power_w=0.0)), \
            patch.object(rt, "_release_solar", AsyncMock()):
        await rt._safe_state()
    assert stop.await_count == 1 and rt._safe_bat_done
    with patch.object(bat.adapter, "async_stop", stop), \
            patch.object(bat.adapter, "reading", return_value=_replace(reading, power_w=1000.0)), \
            patch.object(rt, "_release_solar", AsyncMock()):
        for _ in range(SAFE_BAT_RETRIES + 3):
            await rt._safe_state()
    assert stop.await_count == 1 + SAFE_BAT_RETRIES  # bounded
    assert "still 1000 W" in (bat.last_message or "")


async def test_the_safe_state_reduces_the_chargers_before_a_hanging_battery(hass: HomeAssistant, entry: MockConfigEntry,
                                                                            freezer: FrozenDateTimeFactory) -> None:
    """TODO P0-1: a hanging battery stop does not hold up the charger's reduction in the safe state."""
    import asyncio
    from unittest.mock import AsyncMock, patch

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    rt.active = True
    ch = next(iter(rt.chargers.values()))
    ch.controller.current_a = ch.current_a = 16.0
    order: list = []
    gate = asyncio.Event()

    async def bat_stop():
        order.append("battery")
        await gate.wait()
        return True

    async def apply(amps, force=False):
        order.append(("charger", amps))
        return True

    with patch.object(rt.battery.adapter, "async_stop", bat_stop), patch.object(ch.adapter, "async_apply", apply), \
            patch.object(ch.adapter, "connected", return_value=True), patch.object(rt, "_release_solar", AsyncMock()):
        await _drive(rt, freezer, rt._safe_state())
    assert order[0][0] == "charger" and "battery" in order
    gate.set()
    await rt._writes["battery"]


async def test_mode_off_and_shadow_go_through_the_queue(hass: HomeAssistant, entry: MockConfigEntry,
                                                        freezer: FrozenDateTimeFactory) -> None:
    """TODO P0-1: the battery switched off, or HomeEMS to shadow mode, while a raise waits behind a slow call: the
    waiting raise is dropped and the stop follows the call on its way."""
    import asyncio

    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    rt.active = False
    gate = asyncio.Event()
    sent: list = []

    async def slow(value, force=False):
        sent.append(value)
        await gate.wait()
        return True

    from unittest.mock import patch
    assert await _drive(rt, freezer, rt._write_latest("battery", lambda: slow(1000), wait=0.5)) is None
    assert await _drive(rt, freezer, rt._write_latest("battery", lambda: slow(800), wait=0.5)) is None
    with patch.object(rt.battery.adapter, "async_stop", lambda: slow(0)):
        rt.active = True
        task = asyncio.ensure_future(rt.async_set_active(False))
        for _ in range(5):
            await asyncio.sleep(0)
        gate.set()
        await task
        await rt._writes["battery"]  # the stop follows the call on its way (the shadow switch need not wait for it)
    assert sent == [1000, 0] and "battery" in rt._write_hold


async def test_without_phase_meters_the_total_power_proves_no_room(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """TODO P0-2: 3 × 25 A, margin 1 A, really L1 = 25 A and L2 = L3 = 0 A: the meter only says 5750 W. Spread
    evenly that looked like 8.33 A per phase and 15.67 A of room; the safe estimate puts the 25 A on every phase:
    no room for a raise anywhere. "Even" stays available as an explicit choice."""
    e = await _three_phase(hass, freezer, {})
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    now = time.time()
    _own(ch, 0.0, now)
    rt.grid_w = 5750.0
    phase_i = rt._phase_currents(now, 5750.0)
    assert phase_i == [pytest.approx(25.0)] * 3 and rt.phase_quality == ["worst_case"] * 3
    assert rt._free_room(now, ch, phase_i) <= 0.0
    assert rt.phase_info()["fallback"] == "no_phase_meters_worst_case"
    rt.conf["phase_estimate"] = "even"
    phase_i = rt._phase_currents(now, 5750.0)
    assert phase_i == [pytest.approx(5750 / 690)] * 3 and rt.phase_quality == ["estimated"] * 3
    assert rt._free_room(now, ch, phase_i) == pytest.approx(24 - 5750 / 690)


@pytest.mark.parametrize("phases", [1, 3])
async def test_without_phase_meters_a_car_is_on_its_own_phases(hass: HomeAssistant, freezer: FrozenDateTimeFactory,
                                                               phases: int) -> None:
    """TODO P0-2: the car's own 3 × 16 A is known (its meter, its phases): only the house's 1150 W is unplaced. The
    safe estimate is 16 + 5 A per phase, and the room for the car 24 − 5 = 19 A (not a false overload)."""
    e = await _three_phase(hass, freezer, {}, charger={"charger_phases": phases})
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    assert ch.phases == ch.controller.limits.phases == phases
    now = time.time()
    own = 16 * 230.0 * ch.phases
    _own(ch, own, now - 30)  # its reading covers the moment the grid meter describes
    ch.current_a = ch.controller.current_a = 16.0
    grid = own + 1150.0
    rt.grid_w = grid
    from unittest.mock import patch
    with patch.object(ch.adapter, "power_w", return_value=own):
        phase_i = rt._phase_currents(now, grid)
        on = [p for p in range(3) if rt._charger_on_phase(ch, p, 3)]
        assert len(on) == phases
        for p in range(3):
            assert phase_i[p] == pytest.approx(5.0 + (own / (230 * len(on)) if p in on else 0.0))
        assert rt._free_room(now, ch, phase_i) == pytest.approx(24 - 5.0)


async def test_net_zero_from_opposite_phases_is_not_free_room(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """TODO P0-2: L1 imports 25 A, L2 exports 25 A of sun: the grid meter says 0 W. A phase meter that is out counts
    as carrying all the house uses (here 5750 W), not the net 0 W."""
    meters = ["sensor.l1", "sensor.l2", "sensor.l3"]
    e = await _three_phase(hass, freezer, {"phase_current_entities": meters, "solar_power_entity": "sensor.solar"})
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    now = time.time()
    _own(ch, 0.0, now)
    hass.states.async_set("sensor.solar", "5750", {"unit_of_measurement": "W", "device_class": "power"})
    hass.states.async_set("sensor.l1", "unavailable")
    _amps(hass, {"sensor.l2": "25", "sensor.l3": "0"})
    await hass.async_block_till_done()
    rt._sample(now)
    rt.grid_w = 0.0
    phase_i = rt._phase_currents(now, 0.0)
    assert rt.phase_quality[0] == "unknown"
    assert phase_i[0] == pytest.approx(25.0)  # the 5750 W the house uses, all of it on L1
    assert rt._free_room(now, ch, phase_i) <= 0.0
    assert rt.phase_info()["fallback"] == "phase_meter_out"


async def test_without_phase_meters_no_sun_credit_and_stale_sun_counts_at_its_peak(hass: HomeAssistant,
                                                                                   freezer: FrozenDateTimeFactory) -> None:
    """TODO P0-2: exporting 2 kW with 5 kW of sun: the house uses 3 kW, which may all be on one phase (13 A), not
    the net export. A solar meter that went unknown counts at the most the panels gave (the bound must hold)."""
    e = await _three_phase(hass, freezer, {"solar_power_entity": "sensor.solar"})
    rt = e.runtime_data
    now = time.time()
    hass.states.async_set("sensor.solar", "5000", {"unit_of_measurement": "W", "device_class": "power"})
    await hass.async_block_till_done()
    rt._sample(now)
    assert rt._phase_currents(now, -2000.0) == [pytest.approx(3000 / 230)] * 3
    rt.pv_peak_w = 6000.0
    hass.states.async_set("sensor.solar", "unavailable")
    await hass.async_block_till_done()
    assert rt._phase_currents(now, -2000.0) == [pytest.approx(4000 / 230)] * 3


async def test_a_stale_or_predicted_price_is_not_acted_on(hass: HomeAssistant, entry: MockConfigEntry,
                                                          freezer: FrozenDateTimeFactory) -> None:
    """TODO P1-5: a "price now" sensor that stopped updating at -0.10 is not the price now after 2 hours (no
    negative-price action on it); a predicted price (past the known ones) is for the plan, not for acting now."""
    from custom_components.homeems.adapters.sources import _current_blocks, _follow_current
    from custom_components.homeems.core.tariff import DynamicTariff

    await _setup(hass, entry, freezer)
    now = time.time()
    hass.states.async_set("sensor.price_now", "-0.10")
    assert _current_blocks(hass, "sensor.price_now", 1.0, now, None)[0][2] == -0.10
    freezer.tick(timedelta(hours=3))
    later = time.time()
    assert _current_blocks(hass, "sensor.price_now", 1.0, later, None) == []
    assert _follow_current(hass, "sensor.price_now", 1.0, later, None) == []
    rt = entry.runtime_data
    t0 = later - 60
    rt.tariff = DynamicTariff(import_blocks=[(t0, t0 + 7200, -0.10)], forecast_from=t0)
    await _tick(hass, freezer)
    assert rt.price_quality == "predicted" and rt.import_price is None and not rt.negative_price_now()
    rt.tariff = DynamicTariff(import_blocks=[(t0, t0 + 7200, -0.10)])
    await _tick(hass, freezer)
    assert rt.price_quality == "known" and rt.import_price == -0.10


async def test_diagnostics_hold_no_personal_data(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """TODO P1-6: a private calendar address with its token, a filter, tags, people, an address in the geo cache,
    the history and the ledger: none of these unique values is anywhere in the diagnostics; the technical settings
    (entity ids, numbers, modes) still are."""
    import json

    from custom_components.homeems.diagnostics import async_get_config_entry_diagnostics

    secrets = ["https://cal.example/private/SECRET-TOKEN-8F3A.ics", "Client Zwolle 42", "04A1B2C3D4", "Jansen-Familie",
               "Dorpsstraat 7, Ergens", "person.someone_x", "PLATE-XY-99"]
    charger = {**CHARGER, "ev_calendar_url": secrets[0], "ev_calendar_filter": secrets[1],
               "ev_plug_reminder_people": [secrets[5]], "name": secrets[3]}
    car = {"name": secrets[6], "vehicle_tag_entity": "sensor.charger_tag", "vehicle_tag": [secrets[2]],
           "charger": "x", "capacity_kwh": 60}
    e = MockConfigEntry(domain=DOMAIN, title=secrets[3], options={**OPTIONS, "phases": 3}, subentries_data=[
        ConfigSubentryData(subentry_type="ev_charger", title=secrets[3], data=charger, unique_id=None),
        ConfigSubentryData(subentry_type="vehicle", title=secrets[6], data=car, unique_id=None),
    ])
    e.add_to_hass(hass)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    rt._geo[secrets[4]] = {"lat": 52.1, "lon": 5.1, "km": 12}
    rt.history.append({"s": time.time(), "mm": {"note": secrets[1]}})
    out = json.dumps(await async_get_config_entry_diagnostics(hass, e), default=str)
    for s in secrets:
        assert s not in out, s
    assert "sensor.grid_power" in out and '"fuse_a": 25' in out and '"phases": 3' in out


async def test_only_an_administrator_reads_the_debug_view(hass: HomeAssistant, entry: MockConfigEntry,
                                                          freezer: FrozenDateTimeFactory) -> None:
    """TODO P1-6: the debug view (every sensor, the control's log) is for an administrator; the report view and the
    services already need a signed-in (admin) user."""
    from unittest.mock import MagicMock

    import pytest
    from homeassistant.exceptions import Unauthorized

    from custom_components.homeems.http import ReportView
    from custom_components.homeems.websocket import ws_debug

    await _setup(hass, entry, freezer)
    conn = MagicMock()
    conn.user.is_admin = False
    with pytest.raises(Unauthorized):
        ws_debug(hass, conn, {"id": 1, "type": "homeems/debug"})
    conn.user.is_admin = True
    ws_debug(hass, conn, {"id": 2, "type": "homeems/debug"})
    assert conn.send_result.called or conn.send_error.called
    assert ReportView.requires_auth is True


async def test_solar_limit_with_a_switch_that_makes_it_count(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory) -> None:
    """GoodWe follows the limit (in %) only while its own switch is on: on after our number, off again with the
    limit given back; one that was on already stays on; and the whole limiting can be turned off."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    calls = []

    async def note(call):
        calls.append((call.service, call.data["entity_id"], call.data.get("value")))
        if call.service == "set_value" and call.data["entity_id"] == "number.pv":
            hass.states.async_set("number.pv", str(call.data["value"]), attrs)
        elif call.service != "set_value":
            hass.states.async_set(call.data["entity_id"], call.service[5:])

    attrs = {"unit_of_measurement": "%", "min": 0, "max": 200, "step": 1}
    for domain, name in (("number", "set_value"), ("switch", "turn_on"), ("switch", "turn_off")):
        hass.services.async_register(domain, name, note)
    hass.states.async_set("number.pv", "200", attrs)
    hass.states.async_set("switch.pv_limit", "off")
    rt.conf = {**rt.conf, "pv_limit_entity": "number.pv", "pv_limit_switch_entity": "switch.pv_limit", "pv_peak_w": 4000}
    rt.active = True
    now = time.time()

    async def run(t, ip, grid=300.0):
        calls.clear()
        rt.import_price, rt.export_price = ip, 0.05
        rt._pv_release_t = rt._pv_switch_t = -1e9
        await rt._control_solar(now + t, grid, 0.0)
        await hass.async_block_till_done()
        return [c for c in calls if "pv" in c[1]]

    assert await run(0, 0.25) == []  # delivering pays: nothing touched
    assert await run(20, -0.01) == [("set_value", "number.pv", 0), ("turn_on", "switch.pv_limit", None)]
    assert await run(40, 0.25) == [("set_value", "number.pv", 200), ("turn_off", "switch.pv_limit", None)]
    await run(60, 0.25)
    assert not rt.pv_limited
    # the switch was on before: not ours to turn off
    hass.states.async_set("switch.pv_limit", "on")
    assert await run(80, -0.01) == [("set_value", "number.pv", 0)]
    assert await run(100, 0.25) == [("set_value", "number.pv", 200)]
    await run(120, 0.25)
    # turned off while it limits: the inverter gets its power back, and is left alone
    hass.states.async_set("switch.pv_limit", "off")
    await run(140, -0.01)
    rt.conf = {**rt.conf, "pv_limit_on": False}
    assert await run(160, -0.01) == [("set_value", "number.pv", 200), ("turn_off", "switch.pv_limit", None)]
    await run(180, -0.01)
    assert not rt.pv_limited and await run(200, -0.01) == [] and rt.solar_limit_info() is None


async def test_a_counter_that_reports_once_an_hour_is_booked_in_full(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """A charger's lifetime counter that goes up 11 kWh at once after an hour at 11 kW; a jump no charger can make
    is still nothing."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    sid = next(iter(rt.chargers))
    kwh, booked = 1000.0, 0.0
    for n in range(3 * 360 + 1):
        if n and n % 360 == 0:
            kwh += 11.0
        hass.states.async_set("sensor.charger_energy", str(kwh), {"unit_of_measurement": "kWh"})
        booked += rt._ledger_devices({sid: 11000.0}, 10.0)[sid] * 10 / 3.6e6
        freezer.tick(10)
    assert abs(booked - 33.0) < 1e-6
    hass.states.async_set("sensor.charger_energy", str(kwh + 5000), {"unit_of_measurement": "kWh"})
    assert rt._ledger_devices({sid: 11000.0}, 1.0)[sid] == 0.0
