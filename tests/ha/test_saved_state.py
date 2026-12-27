"""The saved state survives a start that fails, and one bad value costs that part only (review B-02 and V-04)."""

from __future__ import annotations

import copy
from datetime import timedelta
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState, ConfigSubentryData
from homeassistant.core import HomeAssistant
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


def test_a_job_that_is_none() -> None:
    good = Job("a", 1.0, 2.0, 60.0, 0.5).to_dict()
    assert Job.from_dict(good).status == "waiting"
    for bad in ({"status": "?"}, {"duration_s": 0}, {"finish_by": None}, {"planned_start": "x"}, {"curve_w": 5},
                {"energy_kwh": float("nan")}):
        with pytest.raises(ValueError):
            Job.from_dict({**good, **bad})
