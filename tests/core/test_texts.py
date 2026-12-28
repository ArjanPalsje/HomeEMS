"""Every field of a form, and every error a form can give, has its text (Home Assistant shows the bare key otherwise)."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import subprocess
import sys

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


def test_the_languages_are_in_step():
    run = subprocess.run([sys.executable, str(ROOT / "scripts/gen_strings.py"), "--check"], capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout
