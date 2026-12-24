"""Fixtures for HomeEMS tests that run inside Home Assistant.

Linux:   python -m pytest tests/ha
Windows: PYTHONPATH=tests/ha python -m pytest -p fcntl_shim tests/ha
"""

from __future__ import annotations

import pytest
from homeassistant.config_entries import ConfigEntry


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """Load custom_components/ in every test. HomeEMS depends on the recorder,
    which must be set up before ``hass``."""
    yield


@pytest.fixture(autouse=True)
def wait_for_the_plan(monkeypatch):
    """Home Assistant's ``async_block_till_done`` does not wait for background tasks, and HomeEMS plans in one: a test
    that looks at the plan would pass or fail with the speed of the computer. Here it waits for the planning too."""
    create = ConfigEntry.async_create_background_task

    def tracked(self, hass, target, name, eager_start=True):
        task = create(self, hass, target, name, eager_start)
        if name in ("homeems_initial", "homeems_plan", "homeems_history") and not task.done():
            hass._tasks.add(task)  # noqa: SLF001 - still a background task for the rest: cancelled at the unload
            task.add_done_callback(hass._tasks.discard)  # noqa: SLF001
        return task

    monkeypatch.setattr(ConfigEntry, "async_create_background_task", tracked)
