"""The settings page hides the fields that do nothing with the choices made (``RULES`` in homeems-settings.js). It goes by
the names of the fields, so the forms it is tested with must be the real ones: frontend_src/test/forms.json. After a
change of a form: HOMEEMS_WRITE_FORMS=1 pytest tests/ha/test_settings_forms.py"""

from __future__ import annotations

import json
import os
from pathlib import Path

import probatio  # the forms as Home Assistant sends them to the browser
import pytest
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homeems.const import DOMAIN
from test_init import OPTIONS

FORMS = Path(__file__).parents[2] / "frontend_src/test/forms.json"
KINDS = ["program", "heating", "cooling", "freezer", "hot_water", "hybrid", "switched", "monitor"]
TARIFFS = {"integration": "tariff_integration", "current": "tariff_current", "blocks": "tariff_blocks", "fixed": "tariff_fixed", "day_night": "tariff_day_night",
           "periods": "tariff_periods"}


async def _forms(hass: HomeAssistant) -> dict:
    """Every form of the settings page, with everything set up that adds fields to them."""
    from custom_components.homeems import config_flow as cf

    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={**OPTIONS, "phases": 3}, subentries_data=[
        ConfigSubentryData(subentry_type="ev_charger", title=f"Charger {n}", unique_id=None, subentry_id=f"charger{n}",
                           data={"name": f"Charger {n}", "v2x_mode": "home"}) for n in (1, 2)] + [
        ConfigSubentryData(subentry_type="appliance", title="Heater", unique_id=None, subentry_id="heater",
                           data={"kind": "heating", "name": "Heater"})])
    entry.add_to_hass(hass)
    MockConfigEntry(domain="energyzero", title="EnergyZero", entry_id="prices").add_to_hass(hass)
    options, subs = hass.config_entries.options, hass.config_entries.subentries
    out = {}

    def keep(key: str, result: dict, step: str | None = None) -> None:
        assert result["type"] == "form" and (step is None or result["step_id"] == step), result
        out[key] = json.loads(json.dumps(probatio.to_field_list(result["data_schema"], custom_serializer=cv.custom_serializer)))

    async def menu(step: str) -> dict:
        flow = await options.async_init(entry.entry_id)
        return await options.async_configure(flow["flow_id"], {"next_step_id": step})

    for step in ("grid", "meters", "forecast", "planning", "notify", "control", "tuning", "display", "tariff_type"):
        keep(step, await menu(step), step)
    for kind, step in TARIFFS.items():
        flow = await menu("tariff_type")
        keep(step, await options.async_configure(flow["flow_id"], {"tariff_type": kind}), step)
    out["tariff_export"] = json.loads(json.dumps(probatio.to_field_list(cf.export_schema({}), custom_serializer=cv.custom_serializer)))

    async def start(kind: str) -> dict:
        return await subs.async_init((entry.entry_id, kind), context={"source": "user"})

    for kind in ("solar", "battery", "ev_charger"):
        flow = await start(kind)
        keep(kind, await subs.async_configure(flow["flow_id"], {"preset": "generic"}), "details")
    keep("vehicle", await subs.async_configure((await start("vehicle"))["flow_id"], {}), "details")
    keep("profile", await subs.async_configure((await start("profile"))["flow_id"], {"profile_kind": "away"}), "details")
    for kind in KINDS:
        result = await subs.async_configure((await start("appliance"))["flow_id"], {"kind": kind})
        if kind == "program":  # first the kind of machine
            result = await subs.async_configure(result["flow_id"], {"preset": "generic"})
        keep(f"appliance:{kind}", result)
    return out


async def test_the_forms_of_the_settings_page_are_the_real_ones(hass: HomeAssistant) -> None:
    forms = await _forms(hass)
    if os.environ.get("HOMEEMS_WRITE_FORMS"):
        FORMS.write_text(json.dumps(forms, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    assert json.loads(FORMS.read_text(encoding="utf-8")) == forms


async def test_what_is_set_up(hass: HomeAssistant, hass_ws_client) -> None:
    """The settings page asks what is set up that its own list of devices does not tell."""
    for name in ("sensor.grid_power", "sensor.fast"):
        hass.states.async_set(name, "500", {"unit_of_measurement": "W"})
    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={**OPTIONS, "phases": 3, "grid_fast_power_entity": "sensor.fast"},
                            subentries_data=[ConfigSubentryData(
                                subentry_type="appliance", title="Heater", unique_id=None,
                                data={"kind": "heating", "name": "Heater", "control_entity": "climate.x", "comfort_temperature": 20})])
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "homeems/settings_context", "entry_id": entry.entry_id})
    r = (await ws.receive_json())["result"]
    assert {k: r[k] for k in ("phases", "fast", "v2x", "thermal")} == {"phases": 3, "fast": True, "v2x": False, "thermal": True}
    assert r["export_mode"] == OPTIONS["export_mode"]
    # the start page: every smart function off but the reserve, which always learned
    assert {k: v for k, v in r["smart"].items() if v not in (False, "off")} == {"reserve_mode": "learned"} and len(r["smart"]) == 10
    sid = next(iter(entry.subentries))
    assert r["thermals"] == [{"id": sid, "name": "Heater", "on": False}] and r["kinds"] == {sid: "heating"}
    assert r["limits"] == [] and r["tests"] == []


async def test_planning_by_itself_needs_the_ready_entity(hass: HomeAssistant) -> None:
    from custom_components.homeems.config_flow import ApplianceSubentryFlow

    data = {"kind": "program", "actuator": "none", "auto_schedule_when_ready": True}
    assert ApplianceSubentryFlow._validate_kind(None, data) == {"auto_schedule_when_ready": "ready_entity_required"}
    assert ApplianceSubentryFlow._validate_kind(None, {**data, "ready_entity": "binary_sensor.x"}) == {}
    assert ApplianceSubentryFlow._validate_kind(None, {**data, "auto_schedule_when_ready": False}) == {}


@pytest.mark.parametrize(("change", "errors"), [
    ({}, {"surplus_temperature": "surplus_temperature_required"}),
    ({"surplus_temperature": 22.0}, {}),
    ({"surplus_temperature": 22.0, "comfort": 5.0}, {}),  # the comfort temperature is not shown: no remark on it
])
async def test_only_on_surplus_needs_its_setpoint(hass: HomeAssistant, change, errors) -> None:
    from custom_components.homeems.config_flow import ApplianceSubentryFlow

    data = {"kind": "heating", "flex_control": "thermostat", "control_entity": "climate.x", "min_temperature": 18.0,
            "max_temperature": 23.0, "comfort_temperature": change.pop("comfort", 20.0), "surplus_only": True, **change}
    assert ApplianceSubentryFlow._validate_kind(None, data) == errors
    boiler = {"kind": "hot_water", "flex_control": "switch", "control_entity": "switch.x", "daily_hours": 3}
    assert ApplianceSubentryFlow._validate_kind(None, boiler) == {}
    assert "temperature_entity" in ApplianceSubentryFlow._validate_kind(None, {**boiler, "surplus_only": True, "surplus_temperature": 55})
