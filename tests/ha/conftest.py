"""Fixtures for HomeEMS tests that run inside Home Assistant.

Linux:   python -m pytest tests/ha
Windows: PYTHONPATH=tests/ha python -m pytest -p fcntl_shim tests/ha
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """Load custom_components/ in every test. HomeEMS depends on the recorder,
    which must be set up before ``hass``."""
    yield
