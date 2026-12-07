"""Load ``core`` as a top-level package without importing Home Assistant.

The integration folder is not put on ``sys.path``: its ``time.py`` and
``datetime.py`` platforms would shadow the standard library.
"""

import importlib.util
import pathlib
import sys

_CORE = pathlib.Path(__file__).resolve().parents[2] / "custom_components" / "homeems" / "core"

if "core" not in sys.modules:
    spec = importlib.util.spec_from_file_location("core", _CORE / "__init__.py", submodule_search_locations=[str(_CORE)])
    module = importlib.util.module_from_spec(spec)
    sys.modules["core"] = module
    spec.loader.exec_module(module)
