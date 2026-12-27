"""What version 1.0.0 stored still sets up: its settings (names and values as they were then) and its saved state, which
that version wrote itself (fixtures/stored_1_0.json: a car on 72%, a dishwasher running, a measured battery)."""

from __future__ import annotations

import json
from pathlib import Path

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState, ConfigSubentryData
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.homeems.const import DOMAIN
from test_init import APPLIANCE, BATTERY, CHARGER, MONITOR, OPTIONS, _setup

STORED = json.loads((Path(__file__).parent / "fixtures/stored_1_0.json").read_text(encoding="utf-8"))
# the efficiencies as they were set apart until 1.0
OLD_BATTERY = {**BATTERY, "charge_efficiency": 0.95, "discharge_efficiency_high": 0.94, "discharge_efficiency_low": 0.8}


async def test_the_settings_and_the_state_of_1_0(
        hass: HomeAssistant, freezer: FrozenDateTimeFactory, hass_storage: dict) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", version=1, options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type=kind, title=title, data=data, unique_id=None, subentry_id=sid) for kind, title, data, sid in (
            ("battery", "Battery", OLD_BATTERY, "sub_battery"), ("ev_charger", "Driveway", CHARGER, "sub_charger"),
            ("appliance", "Dishwasher", APPLIANCE, "sub_dish"), ("appliance", "Washer", MONITOR, "sub_washer"))])
    entry.add_to_hass(hass)
    key = f"{DOMAIN}.{entry.entry_id}"
    hass_storage[key] = {"version": 1, "minor_version": 1, "key": key, "data": STORED}
    presses = async_mock_service(hass, "button", "press")
    await _setup(hass, entry, freezer)
    assert entry.state is ConfigEntryState.LOADED
    rt = entry.runtime_data
    assert rt.active and rt.plan is not None and rt.plan.valid
    bat, ch, app = rt.battery, rt.chargers["sub_charger"], rt.appliances["sub_dish"]
    assert bat.mode == "zero_grid" and bat.trade_margin == pytest.approx(0.05)
    assert bat.eff_mode == "roundtrip" and bat.test_results["roundtrip"]["points"] == [[500, 0.8], [2000, 0.87]]
    assert ch.mode == "smart" and ch.target_soc == 72
    assert app.job.job_id == "job1" and app.job.status == "running" and not presses
    assert f"{key}.unreadable" not in hass_storage  # nothing of it was refused
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass_storage[key]["data"]["chargers"]["sub_charger"]["target_soc"] == 72
