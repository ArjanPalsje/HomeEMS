"""Every field of a form, and every error a form can give, has its text (Home Assistant shows the bare key otherwise)."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

ROOT = Path(__file__).parents[2]
HOMEEMS = ROOT / "custom_components/homeems"
TEXTS = json.loads((HOMEEMS / "strings.json").read_text(encoding="utf-8"))
FLOWS = {"SolarSubentryFlow": "solar", "BatterySubentryFlow": "battery", "ChargerSubentryFlow": "ev_charger",
         "VehicleSubentryFlow": "vehicle", "ProfileSubentryFlow": "profile", "ApplianceSubentryFlow": "appliance"}


def _keys(node: ast.AST) -> tuple[set[str], set[str]]:
    """The error and abort keys used in a class or function."""
    errors, aborts = set(), set()
    for n in ast.walk(node):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            if any(isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) and t.value.id == "errors" for t in n.targets):
                errors.add(n.value.value)
        elif isinstance(n, ast.Return) and isinstance(n.value, ast.Dict):
            errors |= {v.value for v in n.value.values if isinstance(v, ast.Constant) and isinstance(v.value, str)}
        elif isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "async_abort":
            aborts |= {k.value.value for k in n.keywords if k.arg == "reason" and isinstance(k.value, ast.Constant)}
    return errors, aborts


def test_every_error_of_a_form_has_a_text():
    tree = ast.parse((HOMEEMS / "config_flow.py").read_text(encoding="utf-8"))
    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
    shared = _keys(classes["_DeviceSubentryFlow"])
    assert "actuator_in_use" in shared[0]
    missing = []
    for name, kind in FLOWS.items():
        errors, aborts = _keys(classes[name])
        texts = TEXTS["config_subentries"][kind]
        missing += [(kind, e) for e in (errors | shared[0]) - set(texts["error"])]
        missing += [(kind, a) for a in (aborts | shared[1]) - set(texts["abort"])]
    for name, section in (("HomeEMSConfigFlow", "config"), ("HomeEMSOptionsFlow", "options")):
        missing += [(section, e) for e in _keys(classes[name])[0] - set(TEXTS[section]["error"])]
    missing += [(kind, "energy_source_missing") for kind in ("battery", "ev_charger")
                if "energy_source_missing" not in TEXTS["config_subentries"][kind]["error"]]
    assert not missing


def test_every_field_of_a_form_has_a_text():
    forms = json.loads((ROOT / "frontend_src/test/forms.json").read_text(encoding="utf-8"))
    subs, missing = TEXTS["config_subentries"], []
    for form, fields in forms.items():
        kind, _, step = form.partition(":")
        if kind in subs:
            text = subs[kind]["step"][{"": "details", "program": "details", "freezer": "cooling"}.get(step, step)]
        else:
            text = TEXTS["options"]["step"][form]
        for f in fields:
            if f.get("type") == "expandable":
                part = text.get("sections", {}).get(f["name"], {})
                missing += [(form, f["name"])] if not part.get("name") else []
                missing += [(form, f["name"], x["name"]) for x in f["schema"] if x["name"] not in part.get("data", {})]
            elif f["name"] not in text.get("data", {}):
                missing.append((form, f["name"]))
    assert not missing


def test_every_text_of_a_form_belongs_to_a_field():
    """A field that left the form takes its texts along: nobody sees them, and they go on telling how it used to work."""
    forms = json.loads((ROOT / "frontend_src/test/forms.json").read_text(encoding="utf-8"))

    def names(form: str) -> set[str]:
        return {x["name"] for f in forms[form] for x in (f["schema"] if f.get("type") == "expandable" else [f])}

    fields: dict[tuple[str, str], set[str]] = {}  # forms that share their texts count together
    for form in forms:
        kind, _, step = form.partition(":")
        if kind in TEXTS["config_subentries"]:
            step = {"": "details", "program": "details", "freezer": "cooling"}.get(step, step)
            fields.setdefault((kind, step), set()).update(names(form))
        else:
            fields["options", form] = names(form)
            if form in TEXTS["config"]["step"]:  # the setup asks (part of) the same
                fields["config", form] = names(form)
    fields["config", "user"] = names("grid") | names("meters") | {"name"}
    left = []
    for (kind, step), known in fields.items():
        text = (TEXTS["config_subentries"][kind] if kind in TEXTS["config_subentries"] else TEXTS[kind])["step"][step]
        for part in (text, *text.get("sections", {}).values()):
            left += [(kind, step, k) for k in {*part.get("data", {}), *part.get("data_description", {})} - known]
    assert not left


@pytest.mark.parametrize(("language", "word"), [("en", "Configure"), ("nl", "Configureren")])
def test_a_text_sends_the_user_to_a_menu_that_exists(language, word):
    raw = (HOMEEMS / f"translations/{language}.json").read_text(encoding="utf-8")
    menu = tuple(json.loads(raw)["options"]["step"]["init"]["menu_options"].values())
    places = re.findall(rf"{word} → ([^\"]*)", raw)
    assert places and [p[:60] for p in places if not p.startswith(menu)] == []


@pytest.mark.parametrize("language", ["en", "nl"])
def test_the_notice_of_an_unused_solar_forecast_names_the_button_as_it_is_called(language):
    texts = json.loads((HOMEEMS / f"translations/{language}.json").read_text(encoding="utf-8"))
    solar = texts["config_subentries"]["solar"]
    place = f"HomeEMS → {solar['entry_type']} → {solar['initiate_flow']['reconfigure']}."
    assert place in texts["issues"]["solar_forecast_unused"]["description"]


def test_every_entity_without_a_device_class_has_an_icon():
    """Home Assistant shows the plain icon of the platform otherwise. The ones named here have a device class."""
    by_class = {"load_target_temperature", "load_run_today", "legionella_last", "vehicle_soc", "ev_given_power", "ev_given_energy",
                "load_comfort_temperature", "load_daily_hours", "battery_trade_reserve", "vehicle_manual_soc"}
    icons = json.loads((HOMEEMS / "icons.json").read_text(encoding="utf-8"))["entity"]
    assert [(platform, key) for platform, keys in TEXTS["entity"].items() for key in keys
            if key not in by_class and key not in icons.get(platform, {})] == []


def test_the_languages_are_in_step():
    run = subprocess.run([sys.executable, str(ROOT / "scripts/gen_strings.py"), "--check"], capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout
