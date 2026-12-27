"""The corrections of the review, through the running integration."""

from __future__ import annotations

from datetime import timedelta
import time

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.homeems.const import DOMAIN
from test_init import APPLIANCE, CHARGER, OPTIONS, _set_states, _setup


def _entry(hass: HomeAssistant, options: dict, *subs: tuple[str, str, dict]) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={**OPTIONS, **options}, subentries_data=[
        ConfigSubentryData(subentry_type=k, title=t, data=d, unique_id=None) for k, t, d in subs])
    entry.add_to_hass(hass)
    return entry


@pytest.mark.parametrize(("signed", "free"), [(True, 22.0), (False, 9.0)])
async def test_an_exporting_phase_is_no_load(hass: HomeAssistant, freezer: FrozenDateTimeFactory, signed: bool, free: float) -> None:
    """B-09: L1 exports 15 A. With a meter that shows the direction the charger keeps its room."""
    ids = [f"sensor.l{i}" for i in (1, 2, 3)]
    entry = _entry(hass, {"phases": 3, "fuse_a": 25, "safety_margin_a": 1, "phase_current_entities": ids})
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    for _ in range(45):
        freezer.tick(timedelta(seconds=1))
        _set_states(hass, grid_w=-11 * 230)
        for e, a in zip(ids, (-15.0 if signed else 15.0, 2.0, 2.0)):
            hass.states.async_set(e, str(a), {"unit_of_measurement": "A"})
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert rt.phases_measured and rt.free_current_a == pytest.approx(free, abs=0.2)


async def test_a_program_missed_while_away_still_runs(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """B-05: planned within a minute, nothing happened for a quarter of an hour, hours left: it is planned again."""
    entry = _entry(hass, {}, ("appliance", "Dishwasher", APPLIANCE))
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    rt.active = True
    app = next(iter(rt.appliances.values()))
    started = []

    async def start():
        started.append(time.time())

    app.adapter.ready = lambda: True
    app.adapter.async_start = start
    rt._new_job(app)
    job = app.job
    job.finish_by = time.time() + 9 * 3600
    job.planned_start = time.time() + 60
    freezer.tick(timedelta(minutes=16))
    for _ in range(int(9 * 60)):
        _set_states(hass, grid_w=300)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        if started or job.status == "expired":
            break
        freezer.tick(timedelta(seconds=60))
    assert started and app.job is job and started[0] <= job.finish_by - job.duration_s


async def test_the_look_back_keeps_the_car_apart(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = _entry(hass, {}, ("ev_charger", "Driveway", CHARGER))
    await _setup(hass, entry, freezer)
    rt = entry.runtime_data
    sid = next(iter(rt.chargers))
    day = "2026-12-01"
    for h in range(24):
        rt.ledger.add(day, 3600.0, 4500.0 if h == 20 else 500.0, 0.0, None, 0.30, 0.05, 0.05, {sid: 4000.0 if h == 20 else 0.0}, hour=h)
    rows = [r for r in rt.extras._hour_rows(30) if r.use > 1]
    assert len(rows) == 1 and rows[0].kept == pytest.approx(4.0) and rows[0].use == pytest.approx(4.5)
    rt.chargers[sid].conf["battery_may_supply"] = True
    assert not any(r.kept for r in rt.extras._hour_rows(30))


@pytest.mark.parametrize("flow", ["options", "charger"])
async def test_a_list_can_be_emptied(hass: HomeAssistant, flow: str) -> None:
    """B-08: the form gives an empty list when the last one is taken away."""
    import voluptuous as vol

    from custom_components.homeems import config_flow as cf

    schema = vol.Schema({vol.Optional("people"): list, vol.Optional("limit"): int, vol.Required("name"): str})
    old = {"people": ["person.a"], "limit": 5, "name": "x", "other": 1}
    for given in ({"people": [], "limit": 5, "name": "x"}, {"limit": 5, "name": "x"}, {"people": None, "limit": 5, "name": "x"}):
        if flow == "charger":
            out = cf._merged(old, schema, given)
        else:
            entry = MockConfigEntry(domain=DOMAIN, options=old)
            entry.add_to_hass(hass)
            handler = cf.HomeEMSOptionsFlow()
            handler.hass, handler.handler = hass, entry.entry_id
            handler._store(given, schema)
            out = handler._conf
        assert out == {"limit": 5, "name": "x", "other": 1}


@pytest.mark.parametrize(("conf", "may_read", "seen"), [
    ({"ev_calendar": "calendar.a"}, True, True), ({"ev_calendar": "calendar.a"}, False, False),
    ({"ev_calendar_url_host": "calendar.example"}, True, False),
    ({"ev_calendar": "calendar.a", "ev_calendar_url_host": "calendar.example"}, True, False)])
def test_an_appointment_from_a_feed_is_for_administrators(conf: dict, may_read: bool, seen: bool) -> None:
    """B-13."""
    from unittest.mock import MagicMock

    from custom_components.homeems.websocket import _hide_calendar

    def payload() -> dict:
        return {"chargers": [{"trip": {"title": "Doctor", "location": "Main St 1", "km": 12, "stops": [{"title": "Doctor", "location": "Main St 1"}]},
                              "trip_skipped": {"title": "Dentist"}, "trips_conf": conf}, {"trip": None, "trips_conf": {}}],
                "notices": [{"kind": "trip", "params": {"title": "Doctor", "km": 12}}, {"kind": "peak", "params": {"title": "x"}}]}

    user = MagicMock(is_admin=False)
    user.permissions.check_entity.return_value = may_read
    text = str(_hide_calendar(payload(), user))
    assert ("Doctor" in text and "Dentist" in text and "Main St" in text) is seen
    assert ("Doctor" in text or "Dentist" in text or "Main St" in text) is seen
    assert "'km': 12" in text and "'title': 'x'" in text
    assert _hide_calendar(payload(), MagicMock(is_admin=True)) == payload()


async def test_nothing_is_written_every_second_for_nothing(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """B-12: what the recorder gets of a quiet minute (the meters move a little, as they do)."""
    from collections import Counter

    from homeassistant.core import callback

    from test_init import BATTERY

    entry = _entry(hass, {}, ("battery", "Battery", BATTERY), ("ev_charger", "Driveway", CHARGER), ("appliance", "Dishwasher", APPLIANCE))
    await _setup(hass, entry, freezer)
    seen: Counter = Counter()

    @callback
    def count(event) -> None:
        if hass.states.get(event.data["entity_id"]) and event.data["entity_id"] in ours:
            seen[event.data["entity_id"]] += 1

    from homeassistant.helpers import entity_registry as er

    ours = {e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}
    hass.bus.async_listen("state_changed", count)
    for k in range(60):
        freezer.tick(timedelta(seconds=1))
        _set_states(hass, grid_w=500 + k % 7 * 13)
        hass.states.async_set("sensor.bat_power", str(-300 + k % 5 * 11), {"unit_of_measurement": "W"})
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    tuning = next(e for e in ours if "tuning" in e and e.startswith("sensor."))
    assert seen[tuning] <= 2
    state = hass.states.get(tuning)
    assert "battery" in state.attributes and state.state_info is not None
    from homeassistant.const import MATCH_ALL
    assert MATCH_ALL in state.state_info["unrecorded_attributes"]
