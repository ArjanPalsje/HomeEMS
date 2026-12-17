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


async def _three_phase(hass, freezer, options: dict, chargers: int = 1) -> MockConfigEntry:
    subs = [ConfigSubentryData(subentry_type="ev_charger", title=f"Charger {i}",
                               data={**CHARGER, "name": f"Charger {i}",
                                     "current_entity": "number.charger_current" + (f"_{i}" if i else "")},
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
    from custom_components.homeems.runtime import BAT_SUN_CONFIRM_S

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
    import custom_components.homeems.runtime as runtime_mod
    real = runtime_mod.make_plan

    def spy(now, tariff, consumption, *a, **kw):
        seen.append(consumption)
        return real(now, tariff, consumption, *a, **kw)

    with patch.object(runtime_mod, "make_plan", spy):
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
