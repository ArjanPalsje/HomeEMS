"""The measured past survives a restart: the quarter that just ended and the one running are kept."""

from __future__ import annotations

from datetime import timedelta
import json
import time

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant

from custom_components.homeems.const import DOMAIN
from test_init import _entry_with, _setup


async def test_the_running_quarter_survives_a_restart(hass: HomeAssistant, freezer: FrozenDateTimeFactory,
                                                     hass_storage) -> None:
    e = _entry_with(hass)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    now = time.time()
    rt._record(now, 60.0, 500.0, 0.0)
    h = rt._hist
    assert h is not None and h["t"] >= 60
    # Home Assistant stops: saved, with the quarter running now
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    saved = next(v["data"] for k, v in hass_storage.items() if k.startswith(DOMAIN) and "hist_now" in (v.get("data") or {}))
    data = json.loads(json.dumps(saved["hist_now"]))
    assert data["s"] == h["s"] and data["t"] == h["t"]
    # started again in the same quarter: it goes on from there
    t_before, grid_before = h["t"], h["grid"]
    rt._hist = None
    rt._restore_running_quarter(data)
    assert rt._hist is not None and rt._hist["t"] == t_before
    rt._record(time.time(), 30.0, 500.0, 0.0)
    assert rt._hist["t"] == t_before + 30 and rt._hist["grid"] == grid_before + 500 * 30
    # an earlier quarter (stopped before it ended): finished by the next step, nothing lost
    n = len(rt.history)
    old = rt._hist
    freezer.tick(timedelta(minutes=16))
    rt._hist = None
    rt._restore_running_quarter(json.loads(json.dumps(old)))
    assert rt._hist["e0"] == {}
    rt._record(time.time(), 5.0, 400.0, 0.0)
    assert len(rt.history) == n + 1 and rt.history[-1]["s"] == old["s"]
    # once in the history it is not restored again; nor anything older than an hour or malformed
    rt._hist = None
    rt._restore_running_quarter(json.loads(json.dumps(old)))
    assert rt._hist is None
    rt._restore_running_quarter({"s": time.time() - 7200, "t": 1, "grid": 0, "bat": 0, "solar": 0, "loads": {},
                                 "f": [[0] * 5] * 3, "mm": [[0] * 5] * 15})
    assert rt._hist is None
    rt._restore_running_quarter({"s": "x"})
    assert rt._hist is None
