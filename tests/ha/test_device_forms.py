"""The settings page hides the fields of a device that do nothing with the choices made (``shown`` in
homeems-settings.js). It goes by the names of the fields, so the forms it is tested with must be the real ones:
frontend_src/test/device-forms.json. After a change of a form: HOMEEMS_WRITE_FORMS=1 pytest tests/ha/test_device_forms.py"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest
import probatio  # the forms as Home Assistant sends them to the browser
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homeems.const import DOMAIN
from test_init import OPTIONS

ROOT = Path(__file__).parents[2]
FORMS = ROOT / "frontend_src/test/device-forms.json"
KINDS = ["program", "heating", "cooling", "hot_water", "switched", "monitor"]


async def _start(hass: HomeAssistant, kind: str) -> dict:
    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS)
    entry.add_to_hass(hass)
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "appliance"), context={"source": "user"})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"kind": kind})
    if kind == "program":  # first the kind of machine
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"preset": "generic"})
    return result


async def test_the_forms_of_the_settings_page_are_the_real_ones(hass: HomeAssistant) -> None:
    forms = {}
    for kind in KINDS:
        result = await _start(hass, kind)
        assert result["type"] == "form", result
        forms[kind] = json.loads(json.dumps(probatio.to_field_list(result["data_schema"], custom_serializer=cv.custom_serializer)))
    if os.environ.get("HOMEEMS_WRITE_FORMS"):
        FORMS.write_text(json.dumps(forms, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    assert json.loads(FORMS.read_text(encoding="utf-8")) == forms
    names = {g["name"] for form in forms.values() for f in form for g in (f["schema"] if f.get("type") == "expandable" else [f])}
    code = (ROOT / "custom_components/homeems/frontend/homeems-settings.js").read_text(encoding="utf-8")
    body = code[code.index("function shown("):code.index("class HomeEMSSettings")]
    ruled = set(re.findall(r"([a-z_]+): \(\) =>", body))
    assert len(ruled) > 20 and ruled <= names, ruled - names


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
