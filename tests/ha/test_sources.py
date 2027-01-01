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


async def test_weather_models_as_solar_sources(hass: HomeAssistant, monkeypatch) -> None:
    """Every model chosen is a source; radiation is the mean of the quarter before its time; only a rounded location
    is sent; asked once an hour, and the last answer is used when the service fails."""
    from custom_components.homeems.adapters import open_meteo, sources

    asked = []
    t0 = 1_800_000_000

    async def fetch(hass, params):
        asked.append(params)
        if len(asked) > 1:
            raise ValueError("HTTP 500")
        return {"minutely_15": {"time": [t0, t0 + 900, t0 + 1800],
                                "global_tilted_irradiance_ecmwf_ifs025": [100, 200, None],
                                "global_tilted_irradiance_icon_seamless": [50, 50, 50]}}

    monkeypatch.setattr(open_meteo, "_fetch", fetch)
    hass.config.latitude, hass.config.longitude = 52.123456, 5.987654
    clock = [1_800_000_000.0]
    monkeypatch.setattr(open_meteo.time, "time", lambda: clock[0])
    assert not (await sources.build_solar(hass, {})).available and not asked  # off by default: nothing is sent
    conf = {"solar_models": ["ecmwf_ifs025", "icon_seamless"], "solar_kwp": 4.0, "solar_tilt": 30, "solar_azimuth": 270}
    fc = await sources.build_solar(hass, conf)
    assert fc.names == ["Open-Meteo ECMWF", "Open-Meteo DWD ICON"]
    assert fc.sources[0] == [(t0 - 900, t0, pytest.approx(360)), (t0, t0 + 900, pytest.approx(720))]
    assert asked[0]["latitude"] == "52.12" and asked[0]["longitude"] == "5.99" and asked[0]["azimuth"] == "90"
    await sources.build_solar(hass, conf)
    assert len(asked) == 1
    clock[0] += 3700
    assert (await sources.build_solar(hass, conf)).available and len(asked) == 2  # failed: the last answer
    clock[0] += 13 * 3600
    fc = await sources.build_solar(hass, conf)
    assert not fc.available and fc.failed == ["Open-Meteo"] and "500" in fc.failed_reasons["Open-Meteo"]


async def test_the_runtime_keeps_track_of_every_solar_source(hass: HomeAssistant, freezer) -> None:
    from datetime import timedelta
    from custom_components.homeems.core.solar import SolarForecast
    from test_init import _setup
    from test_notices_trips import _entry

    e = _entry(hass)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    rt.conf.update(solar_power_entity="sensor.sun", solar_combine="best")
    noon = dt_util.start_of_local_day(dt_util.now() + timedelta(days=1)).timestamp() + 12 * 3600
    fc = lambda: SolarForecast([[(noon, noon + 3600, 2000.0)], [(noon, noon + 3600, 500.0)]], "best", 1.0, ["A", "B"])
    rt._prepare_solar(fc(), dt_util.utcnow().timestamp())
    tomorrow = dt_util.as_local(dt_util.utc_from_timestamp(noon)).date().isoformat()
    assert rt.solar_sources.days[tomorrow]["f"] == {"A": 2.0, "B": 0.5}
    for k in range(1, 6):
        day = (dt_util.now() - timedelta(days=k)).date().isoformat()
        rt.solar_sources.forecast(day, "A", 1.0 + k % 2)
        rt.solar_sources.forecast(day, "B", 0.5)
        rt.solar_sources.measured(day, 1.0 + k % 2, 24)
    out = rt._prepare_solar(fc(), dt_util.utcnow().timestamp())
    assert out.ranking[0][0] == "A" and out.mean_power(noon, noon + 3600) == pytest.approx(2000, rel=0.02)
    assert rt.solar_info()["ranking"][0]["name"] == "A"


async def test_the_price_history_per_hour_and_per_quarter_of_the_day(hass: HomeAssistant, freezer) -> None:
    from unittest.mock import patch

    from homeassistant.core import State

    from custom_components.homeems.adapters.sources import price_hours, price_profile

    freezer.move_to("2026-12-07 12:00:00+00:00")
    day = dt_util.utcnow().replace(hour=0)

    def at(value: str, *hm: int) -> State:
        t = day.replace(hour=hm[0], minute=hm[1])
        return State("sensor.price", value, last_changed=t, last_updated=t)

    history = "homeassistant.components.recorder.history.state_changes_during_period"
    # out of order, and one that is no price: the one before it goes on
    states = {"sensor.price": [at("0.30", 9, 30), at("0.10", 9, 0), at("unavailable", 9, 45)]}
    with patch(history, return_value=states):
        hours = await price_hours(hass, "sensor.price", 1)
        quarters = await price_profile(hass, "sensor.price", 1)
    nine = int(day.replace(hour=9).timestamp())
    assert hours == {nine: pytest.approx(0.2), nine + 3600: pytest.approx(0.3), nine + 7200: pytest.approx(0.3)}
    assert sorted(quarters.values()) == [pytest.approx(0.1)] * 2 + [pytest.approx(0.3)] * 10
    with patch(history, side_effect=RuntimeError("no database")):
        assert await price_hours(hass, "sensor.price", 1) == {} == await price_profile(hass, "sensor.price", 1)
    assert await price_hours(hass, None, 1) == {} == await price_profile(hass, None, 1)


async def test_diagnostics_tell_why_a_solar_source_failed_without_private_data(hass: HomeAssistant, freezer, monkeypatch) -> None:
    import json
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    from custom_components.homeems.core.solar import SolarForecast
    from custom_components.homeems.diagnostics import async_get_config_entry_diagnostics
    from custom_components.homeems.parts import planning
    from test_init import _setup
    from test_notices_trips import _entry

    e = _entry(hass)
    await _setup(hass, e, freezer)
    MockConfigEntry(domain="forecast_dom", title="Dorpsstraat 12").add_to_hass(hass)
    url = "https://api.example.com/v1?latitude=52.1234&longitude=5.9876&key=s3cretkey"
    reasons = {"Dorpsstraat 12 (forecast_dom)": f"429, message='Too Many Requests', url='{url}'",
               "Open-Meteo": "HTTP 500", "Zon Jansen": "no answer within 10 s", "Zon (jansen)": f"cannot read {url} of Jansen"}

    async def failing(*_args, **_kw):
        fc = SolarForecast([], "mean", 1.0, [])
        fc.failed, fc.failed_reasons = list(reasons), dict(reasons)
        return fc

    monkeypatch.setattr(planning, "build_solar", failing)
    await e.runtime_data.async_plan()
    out = (await async_get_config_entry_diagnostics(hass, e))["state"]["solar_failed"]
    assert out == [{"source": "forecast_dom", "reason": "429"}, {"source": "Open-Meteo", "reason": "HTTP 500"},
                   {"source": "sensor", "reason": "no answer within 10 s"}, {"source": "sensor", "reason": "**REDACTED**"}]
    assert not any(x in json.dumps(out) for x in ("52.1", "5.98", "s3cret", "Dorps", "ansen"))
