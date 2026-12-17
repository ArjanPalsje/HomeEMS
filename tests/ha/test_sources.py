"""Reading prices from Home Assistant sensors."""

from __future__ import annotations

from datetime import datetime, time as dtime

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.homeems.adapters.sources import build_tariff, price_signature


def _midnight(hass: HomeAssistant) -> float:
    return datetime.combine(dt_util.now().date(), dtime(0, 0), dt_util.get_default_time_zone()).timestamp()


CONF = {"tariff_type": "blocks", "price_entity": "sensor.prices", "price_attribute": "today", "price_all_in": True,
        "export_mode": "entity", "export_entities": ["sensor.feed_in"]}


async def test_export_sensor_with_only_the_current_price(hass: HomeAssistant) -> None:
    """A 'current feed-in price' sensor without a list: use it now, follow the import shape later."""
    day = _midnight(hass)
    today = [0.30 if q < 48 else 0.50 for q in range(96)]  # cheaper in the morning, dearer in the afternoon
    hass.states.async_set("sensor.prices", "0.30", {"today": today})
    hass.states.async_set("sensor.feed_in", "0.12", {"unit_of_measurement": "EUR/kWh"})
    now = day + 2 * 3600 + 60  # 02:01
    tariff = build_tariff(hass, CONF, now)
    assert tariff.prices(now)[1] == pytest.approx(0.12)  # not 0: the sensor's value now
    assert tariff.prices(day + 14 * 3600)[1] == pytest.approx(0.32)  # same distance to the import price later


async def test_export_sensor_change_triggers_a_new_plan(hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.prices", "0.30", {"today": [0.3] * 96})
    hass.states.async_set("sensor.feed_in", "0.12", {})
    before = price_signature(hass, CONF)
    hass.states.async_set("sensor.feed_in", "0.15", {})
    assert price_signature(hass, CONF) != before


# --------------------------------------------------------------------- point 7: price corrections


PLAIN = {"tariff_type": "blocks", "price_entity": "sensor.prices", "price_attribute": "today", "price_all_in": True}


async def test_one_corrected_price_in_a_list_of_the_same_length_gives_a_new_signature(hass: HomeAssistant) -> None:
    today = [0.30] * 96
    hass.states.async_set("sensor.prices", "0.30", {"today": today})
    before = price_signature(hass, PLAIN)
    hass.states.async_set("sensor.prices", "0.30", {"today": today})  # the same again: no new plan
    assert price_signature(hass, PLAIN) == before
    corrected = list(today)
    corrected[37] = 0.31
    hass.states.async_set("sensor.prices", "0.30", {"today": corrected})
    assert price_signature(hass, PLAIN) != before


def _rows(ends: dict[int, str] | None = None, prices: dict[int, float] | None = None) -> list[dict]:
    rows = []
    for h in range(24):
        rows.append({"from": f"2026-12-07T{h:02d}:00:00+01:00",
                     "till": (ends or {}).get(h, f"2026-12-07T{h + 1:02d}:00:00+01:00" if h < 23
                                              else "2026-12-08T00:00:00+01:00"),
                     "price": (prices or {}).get(h, 0.25)})
    return rows


async def test_moved_block_boundary_gives_a_new_signature(hass: HomeAssistant) -> None:
    conf = {**PLAIN, "price_attribute": "prices"}
    hass.states.async_set("sensor.prices", "0.25", {"prices": _rows()})
    before = price_signature(hass, conf)
    hass.states.async_set("sensor.prices", "0.25", {"prices": _rows(prices={5: 0.26})})
    changed_price = price_signature(hass, conf)
    assert changed_price != before
    hass.states.async_set("sensor.prices", "0.25", {"prices": _rows(ends={5: "2026-12-07T05:45:00+01:00"})})
    moved = price_signature(hass, conf)
    assert moved != before and moved != changed_price


async def test_tomorrow_attribute_correction_gives_a_new_signature(hass: HomeAssistant) -> None:
    conf = {**PLAIN, "price_tomorrow_attribute": "tomorrow"}
    hass.states.async_set("sensor.prices", "0.30", {"today": [0.3] * 24, "tomorrow": [0.2] * 24})
    before = price_signature(hass, conf)
    hass.states.async_set("sensor.prices", "0.30", {"today": [0.3] * 24, "tomorrow": [0.2] * 23 + [0.4]})
    assert price_signature(hass, conf) != before


async def test_price_sensor_outage_and_malformed_list_do_not_break_the_signature(hass: HomeAssistant) -> None:
    conf = {**PLAIN, "price_attribute": "prices"}
    hass.states.async_set("sensor.prices", "0.25", {"prices": _rows()})
    before = price_signature(hass, conf)
    hass.states.async_set("sensor.prices", "unavailable", {})
    gone = price_signature(hass, conf)
    assert gone != before
    hass.states.async_set("sensor.prices", "0.25", {"prices": [{"from": "nonsense", "price": "x"}, 3, None]})
    assert price_signature(hass, conf) not in (before, gone)


async def test_positional_list_of_95_on_a_normal_day_is_left_out(hass: HomeAssistant) -> None:
    day = _midnight(hass)
    hass.states.async_set("sensor.prices", "0.30", {"today": [0.30] * 95})
    now = day + 3600
    tz = dt_util.get_default_time_zone()
    tomorrow = datetime.fromtimestamp(day, tz).date().toordinal() + 1
    if datetime.combine(datetime.fromordinal(tomorrow).date(), dtime(0, 0), tz).timestamp() - day != 86400:
        pytest.skip("not a 24-hour day")
    tariff = build_tariff(hass, PLAIN, now)
    assert tariff.import_blocks == [] and tariff.prices(now) is None


# --------------------------------------------------------------------- point 40: independent solar sources


class _Platform:
    def __init__(self, behaviour):
        self.behaviour = behaviour

    async def async_get_solar_forecast(self, hass, entry_id):
        return await self.behaviour()


class _Integration:
    def __init__(self, name, platform):
        self.name = name
        self._platform = platform

    async def async_get_platform(self, name):
        return self._platform


def _wh_hours(start: float, wh: float) -> dict:
    return {"wh_hours": {datetime.fromtimestamp(start + h * 3600, dt_util.UTC).isoformat(): wh for h in range(24)}}


async def test_hanging_and_malformed_solar_sources_do_not_block_a_working_one(hass: HomeAssistant, monkeypatch) -> None:
    import asyncio

    from homeassistant.config_entries import ConfigEntryState
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.homeems.adapters import sources

    start = _midnight(hass)
    never = asyncio.Event()

    async def good():
        return _wh_hours(start, 500.0)

    async def hangs():
        await never.wait()

    async def malformed():
        return {"wh_hours": "garbage"}

    async def not_a_dict():
        return ["x"]

    behaviours = {"good_dom": good, "hang_dom": hangs, "bad_dom": malformed, "list_dom": not_a_dict}
    ids = []
    for domain in behaviours:
        entry = MockConfigEntry(domain=domain, title=domain.split("_")[0])
        entry.add_to_hass(hass)
        entry.mock_state(hass, ConfigEntryState.LOADED)
        ids.append(entry.entry_id)

    async def fake_integration(hass_, domain):
        return _Integration(f"Int {domain}", _Platform(behaviours[domain]))

    monkeypatch.setattr(sources, "async_get_integration", fake_integration)
    hass.states.async_set("sensor.bad_solar", "1", {"forecast": [{"period_start": "2026-12-17T10:00:00+00:00", "watts": 1}, 5]})
    hass.states.async_set("sensor.solar_attr", "1", {"wh_period": {
        datetime.fromtimestamp(start + h * 3600, dt_util.UTC).isoformat(): 300.0 for h in range(24)}})
    conf = {"solar_forecast_entries": ids, "solar_forecast_entities": ["sensor.bad_solar", "sensor.solar_attr"]}

    loop = asyncio.get_running_loop()
    t0 = loop.time()
    solar = await asyncio.wait_for(sources.build_solar(hass, conf, timeout=0.2), 5)
    assert loop.time() - t0 < 2  # bounded by one source timeout, not by the hanging provider
    assert solar.available
    assert solar.names == ["Int good_dom (good)", "solar attr"]
    assert any("hang" in n for n in solar.failed)
    assert any("bad (" in n for n in solar.failed) and any("list" in n for n in solar.failed)
    assert "bad solar" in solar.failed  # malformed sensor attributes: left out and named, not raised
    assert all("good" not in n for n in solar.failed)
    assert "0.2" in solar.failed_reasons[next(n for n in solar.failed if "hang" in n)]
    assert solar.sources[0][0][2] == pytest.approx(500.0)
    never.set()

    # recovery: the hanging provider answers again, the next build uses it and no longer reports it
    async def recovered():
        return _wh_hours(start, 700.0)

    behaviours["hang_dom"] = recovered
    solar = await sources.build_solar(hass, conf, timeout=0.2)
    assert not any("hang" in n for n in solar.failed)
    assert len(solar.sources) == 3 and "Int hang_dom (hang)" in solar.names


async def test_solar_forecast_entries_skips_a_hanging_integration(hass: HomeAssistant, monkeypatch) -> None:
    import asyncio

    from homeassistant.config_entries import ConfigEntryState
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.homeems.adapters import sources

    never = asyncio.Event()
    for domain in ("slow_dom", "fast_dom"):
        entry = MockConfigEntry(domain=domain, title=domain)
        entry.add_to_hass(hass)
        entry.mock_state(hass, ConfigEntryState.LOADED)

    async def has_platform(hass_, domain):
        if domain == "slow_dom":
            await never.wait()
        return domain == "fast_dom"

    monkeypatch.setattr(sources, "_has_solar_platform", has_platform)
    found = await asyncio.wait_for(sources.solar_forecast_entries(hass, timeout=0.2), 5)
    assert list(found.values()) == ["fast_dom (fast_dom)"]
    never.set()
