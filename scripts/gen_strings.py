"""Keep the texts of HomeEMS in step.

``custom_components/homeems/strings.json`` is where the English texts are written. Run from anywhere:

    python scripts/gen_strings.py           # copies them to translations/en.json, then checks every language
    python scripts/gen_strings.py --check   # changes nothing (the CI)

Every language must have the same keys, with the same placeholders ({name}) in each text.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent / "custom_components" / "homeems"


def flat(texts: dict, path: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in texts.items():
        if isinstance(value, dict):
            out.update(flat(value, f"{path}{key}."))
        else:
            out[path + key] = value
    return out


def problems(root: Path = ROOT) -> list[str]:
    """What is not in step, as readable lines."""
    out = []
    source = json.loads((root / "strings.json").read_text(encoding="utf-8"))
    if source != json.loads((root / "translations" / "en.json").read_text(encoding="utf-8")):
        out.append("translations/en.json differs from strings.json (run scripts/gen_strings.py)")
    english = flat(source)
    for file in sorted((root / "translations").glob("*.json")):
        texts = flat(json.loads(file.read_text(encoding="utf-8")))
        out += [f"{file.name}: missing {k}" for k in english if k not in texts]
        out += [f"{file.name}: not in strings.json: {k}" for k in texts if k not in english]
        for key in english.keys() & texts.keys():
            if not str(texts[key]).strip():
                out.append(f"{file.name}: empty {key}")
            if set(re.findall(r"{(\w+)}", english[key])) != set(re.findall(r"{(\w+)}", texts[key])):
                out.append(f"{file.name}: other placeholders in {key}")
    return out


def main() -> int:
    if "--check" not in sys.argv[1:]:
        (ROOT / "translations" / "en.json").write_bytes((ROOT / "strings.json").read_bytes())
    found = problems()
    print("\n".join(found) if found else "every language is in step")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
