"""The saved state survives a start that fails, and one bad value costs that part only (review B-02 and V-04)."""

from __future__ import annotations

import copy
from datetime import timedelta
import time
from types import MappingProxyType
from unittest.mock import AsyncMock, patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState, ConfigSubentry, ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.homeems.const import DOMAIN
from custom_components.homeems.core.appliance import Job
from custom_components.homeems.runtime import HomeEMSRuntime
from test_init import APPLIANCE, BATTERY, CHARGER, OPTIONS, _setup


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type=kind, title=title, data=data, unique_id=None)
        for kind, title, data in (("battery", "Battery", BATTERY), ("ev_charger", "Driveway", CHARGER),
                                  ("appliance", "Dishwasher", APPLIANCE))])
    e.add_to_hass(hass)
    return e


async def _saved(hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory, storage: dict) -> tuple[str, dict]:
    """A HomeEMS that ran, with something to lose; unloaded. The key and what it saved."""
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    rt.savings_battery, rt.savings_solar, rt.battery.mode = 123.0, 7.0, "hold"
    rt._new_job(next(iter(rt.appliances.values())))
    key = rt.store.key
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    return key, copy.deepcopy(storage[key]["data"])


@pytest.mark.parametrize("where", ["_restore", "_watched_entities", "platforms"])
async def test_a_failed_start_keeps_the_saved_state(
        hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory, hass_storage: dict, where: str) -> None:
    key, before = await _saved(hass, entry, freezer, hass_storage)

    async def fail_async(*_a, **_k):
        raise OSError("disk away for a moment")

    def fail(*_a, **_k):
        raise OSError("no")

    broken = {"_restore": lambda: patch.object(HomeEMSRuntime, "_restore", fail_async),
              "_watched_entities": lambda: patch.object(HomeEMSRuntime, "_watched_entities", fail),
              "platforms": lambda: patch.object(hass.config_entries, "async_forward_entry_setups", fail_async)}[where]
    with broken():
        assert not await hass.config_entries.async_setup(entry.entry_id)
    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    after = hass_storage[key]["data"]
    assert after["savings_battery"] == before["savings_battery"] == 123.0
    assert after["battery"]["mode"] == "hold" and after["appliances"] == before["appliances"]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.savings_total == 130.0 and entry.runtime_data.battery.mode == "hold"


async def test_any_bad_value_costs_only_its_own_part(
        hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory, hass_storage: dict) -> None:
    """Every value that is saved, replaced by something it never is: HomeEMS reads the rest and the control runs."""
    key, good = await _saved(hass, entry, freezer, hass_storage)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    rt = entry.runtime_data

    def places(d: dict, path: tuple = (), depth: int = 0):
        for k, v in d.items():
            yield (*path, k)
            if isinstance(v, dict) and depth < 2:
                yield from places(v, (*path, k), depth + 1)

    seen = 0
    for path in list(places(good)):
        for bad in (None, "x", [1], {"a": []}, -1):
            data = copy.deepcopy(good)
            at = data
            for k in path[:-1]:
                at = at[k]
            at[path[-1]] = bad
            hass_storage[key]["data"] = data
            with patch.object(rt.store, "async_load", return_value=data):
                await rt._restore()
            if path[0] not in ("savings_battery", "savings_solar", "savings_total", "active"):
                assert rt.savings_total == 130.0, path
            if path[0] != "battery":
                assert rt.battery.mode == "hold", path
            rt._data()  # and it can be saved again
            seen += 1
    assert seen > 500
    with patch.object(rt.store, "async_load", return_value=good):
        await rt._restore()
    assert rt._restore_failed == []


async def test_what_could_not_be_read_is_kept_aside(
        hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory, hass_storage: dict) -> None:
    key, _good = await _saved(hass, entry, freezer, hass_storage)
    hass_storage[key]["data"]["battery"]["test_pct"] = "broken"
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED and entry.runtime_data._restore_failed == ["battery"]
    assert hass_storage[f"{key}.unreadable"]["data"]["battery"]["test_pct"] == "broken"


async def test_any_bad_value_beside_the_state_costs_only_its_own_part(
        hass: HomeAssistant, freezer: FrozenDateTimeFactory, hass_storage: dict) -> None:
    """The month's highest quarter, the CO₂ forecast, the models, the log and what was passed over: a bad value in there
    is no reason not to start (nothing would guard the connection)."""
    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={
        **OPTIONS, "peak_guard": True, "decision_log": True, "co2_mode": "mix", "co2_entity": "sensor.co2"}, subentries_data=[
        ConfigSubentryData(subentry_type="ev_charger", title="Driveway", data=CHARGER, unique_id=None)])
    entry.add_to_hass(hass)
    await _setup(hass, entry, freezer)
    extras = entry.runtime_data.extras
    assert extras.peak is not None and extras.log is not None
    sid = next(iter(entry.runtime_data.chargers))
    good = {**extras.data(), "week_sent": "2026-W49", "skips": {sid: {"at": 1.0}},
            "co2": {"entity": "sensor.co2", "fc": extras.co2_fc.to_dict()}}
    for part in (None, *good):
        for bad in (None, "x", [1], {"a": []}, -1, {"peaks": [1]}, {"entity": "sensor.co2", "fc": [1]},
                    {"allow_w": "x", "allow_month": dt_util.now().strftime("%Y-%m")}, {sid: {"start": "x"}}):
            data = bad if part is None else {**good, part: bad}
            with patch.object(extras.store, "async_load", return_value=data):
                await extras.async_start()
            if part == "peak":
                assert extras.peak.allow_w is None
            if part not in (None, "week_sent"):
                assert extras.week_sent == "2026-W49", (part, bad)
            if part == "skips":
                assert extras.filter_events(entry.runtime_data.chargers[sid], [], time.time()) == []
            if part not in (None, "skips"):
                assert extras.skips == {sid: {"at": 1.0}}, (part, bad)
            extras.before_control(time.time(), 1.0, 500.0)  # the step before the chargers, which guard the connection
            extras.data()  # and it can be saved again
    key = extras.store.key
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass_storage[key]["data"] = {**good, "skips": [1]}
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data._restore_failed == ["extras.skips"]
    assert hass_storage[f"{key}.unreadable"]["data"]["skips"] == [1]
    assert f"{entry.runtime_data.store.key}.unreadable" not in hass_storage  # that name is of the main state


async def test_nothing_of_it_stays_after_removal(
        hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory, hass_storage: dict) -> None:
    """Also the copies of what could not be read: they hold trips, addresses and tags."""
    key, _good = await _saved(hass, entry, freezer, hass_storage)
    hass_storage[key]["data"]["battery"]["test_pct"] = "broken"
    hass_storage[f"{key}.extras"]["data"] = [1]
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert f"{key}.unreadable" in hass_storage
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert [k for k in hass_storage if k.startswith(DOMAIN)] == []


async def test_what_was_found_out_or_chosen_goes_on_after_a_restart(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """A battery left alone, a car that stopped by itself, and prices learned: only of the kind they are now."""
    from test_profiles_v2x import BATTERY2

    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type=k, title=t, data=d, unique_id=None)
        for k, t, d in (("battery", "Battery", BATTERY), ("battery", "Second", BATTERY2), ("ev_charger", "Driveway", CHARGER))])
    e.add_to_hass(hass)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    second, sid = rt.fleet.members[1].subentry_id, next(iter(rt.chargers))
    hour = int(time.time() // 3600) - 30
    data = copy.deepcopy(rt._data())
    data["batteries_off"], data["chargers"][sid]["car_done_t"] = [second], 1234.5
    data["price_fc"] = {"imp": {"hours": {str(hour): 0.123}}}
    for kind, known in ((None, True), ("nordpool:market", False)):
        assert await hass.config_entries.async_unload(e.entry_id)
        with patch.object(HomeEMSRuntime, "async_plan", AsyncMock()), \
                patch("custom_components.homeems.runtime.Store.async_load", AsyncMock(side_effect=[{**data, "price_fc_of": kind}, None, None])):
            assert await hass.config_entries.async_setup(e.entry_id)
            await hass.async_block_till_done()
        rt = e.runtime_data
        assert [m.enabled for m in rt.fleet.members] == [True, False]
        stop = rt.chargers[sid].car_stop
        assert stop.done and stop.done_t == 1234.5
        assert (rt.price_fc["imp"].hours.get(hour) == 0.123) is known, kind


async def test_devices_left_out_for_a_clash_keep_what_was_saved(
        hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Two devices on the same entity are both left alone until that is solved: what they knew is still there then."""
    from test_profiles_v2x import BATTERY2
    from test_slow_devices import HEATER

    hass.states.async_set("sensor.bat2_soc", "50", {"unit_of_measurement": "%"})
    kinds = (("battery", "Battery", BATTERY), ("battery", "Second", BATTERY2), ("ev_charger", "Driveway", CHARGER),
             ("appliance", "Dishwasher", APPLIANCE), ("appliance", "Heater", HEATER))
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type=k, title=t, data=d, unique_id=None) for k, t, d in kinds])
    e.add_to_hass(hass)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    ch, app, load = (next(iter(x.values())) for x in (rt.chargers, rt.appliances, rt.loads))
    rt.battery.mode, rt.battery.eff_table, rt.battery.trade_margin = "hold", [(500.0, 0.8), (1000.0, 0.85)], 0.07
    rt.battery.energy.restore({"charge_kwh": 1.0})
    ch.mode, ch.target_soc, load.comfort = "solar", 63, 47.0
    app.learned.runs = [{"energy_kwh": 0.9, "duration_s": 3600.0, "curve_w": [900.0] * 60}]
    await rt.async_use_battery(rt.fleet.members[1].subentry_id, False)
    before = rt._data()

    async def with_copies(which: tuple) -> None:
        copies = [ConfigSubentry(data=MappingProxyType({**d, "name": f"{t} 2"}), subentry_type=k, title=f"{t} 2", unique_id=None)
                  for k, t, d in which]
        for c in copies:
            hass.config_entries.async_add_subentry(e, c)
        await hass.async_block_till_done()
        assert set(e.runtime_data.conflicts) >= {c.subentry_id for c in copies}
        assert await hass.config_entries.async_reload(e.entry_id)  # and over a restart meanwhile
        for c in copies:
            hass.config_entries.async_remove_subentry(e, c.subentry_id)
        await hass.async_block_till_done()
        assert not e.runtime_data.conflicts

    await with_copies(kinds)
    after = e.runtime_data._data()
    for part in ("battery", "batteries_off", "chargers", "appliances", "loads"):
        assert after[part] == before[part], part
    assert after["tuning"] == before["tuning"]
    # one of the batteries left out: the other goes on, and what they learned together is there again after it
    await with_copies(kinds[1:2])
    after = e.runtime_data._data()
    assert after["battery"] == before["battery"] and after["batteries_off"] == before["batteries_off"]


def test_a_job_that_is_none() -> None:
    good = Job("a", 1.0, 2.0, 60.0, 0.5).to_dict()
    assert Job.from_dict(good).status == "waiting"
    for bad in ({"status": "?"}, {"duration_s": 0}, {"finish_by": None}, {"planned_start": "x"}, {"curve_w": 5},
                {"energy_kwh": float("nan")}):
        with pytest.raises(ValueError):
            Job.from_dict({**good, **bad})
