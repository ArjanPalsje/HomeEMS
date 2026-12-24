"""Chargers, batteries and connections of other makes and countries."""

from __future__ import annotations

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homeems.adapters import open_meteo
from custom_components.homeems.adapters.battery import BatteryAdapter
from custom_components.homeems.adapters.charger import ChargerAdapter
from custom_components.homeems.adapters.sources import build_tariff
from custom_components.homeems.const import DOMAIN
from test_adapter_limits import _record
from test_init import CHARGER, OPTIONS, _setup


async def test_charging_current_from_a_list(hass: HomeAssistant) -> None:
    calls = _record(hass, "select.select_option")
    opts = {"options": ["Auto", "6 A", "10 A", "13 A", "16 A"]}
    hass.states.async_set("select.amps", "16 A", opts)
    ad = ChargerAdapter(hass, {"current_entity": "select.amps"})
    assert ad.device_range()[:2] == (6.0, 16.0) and ad.current_setting() == 16.0
    assert await ad.async_apply(12, force=True)
    assert calls == [("select.select_option", {"entity_id": "select.amps", "option": "10 A"})]  # never above what was decided
    hass.states.async_set("select.amps", "10 A", opts)
    assert await ad.async_apply(12, force=True)
    assert len(calls) == 1  # it shows what was sent: not again
    hass.states.async_set("select.amps", "16 A", opts)
    assert await ad.async_apply(12, force=True)
    assert len(calls) == 2  # the charger went back: again


@pytest.mark.parametrize(("unit", "value"), [("W", 11040), ("kW", 11.04)])
async def test_charging_as_a_power(hass: HomeAssistant, unit: str, value: float) -> None:
    calls = _record(hass, "number.set_value")
    k = 1000 if unit == "kW" else 1
    hass.states.async_set("number.p", str(4140 / k), {"min": 4140 / k, "max": 22080 / k, "unit_of_measurement": unit})
    ad = ChargerAdapter(hass, {"current_entity": "number.p", "charger_phases": 3})
    assert ad.device_range()[0] == pytest.approx(6) and ad.current_setting() == pytest.approx(6)
    assert await ad.async_apply(16, force=True)
    assert calls[-1][1]["value"] == pytest.approx(value)


async def test_a_script_sets_the_charger_and_the_battery(hass: HomeAssistant) -> None:
    calls = _record(hass, "script.set_amps", "script.set_power")
    hass.states.async_set("script.set_amps", "off")
    hass.states.async_set("script.set_power", "off")
    ch = ChargerAdapter(hass, {"current_entity": "script.set_amps"})
    assert ch.device_range() == (None, None, None) and ch.current_setting() is None
    assert await ch.async_apply(10, force=True) and await ch.async_apply(0, force=True)
    assert calls == [("script.set_amps", {"value": 10}), ("script.set_amps", {"value": 0.0})]
    calls.clear()
    bat = BatteryAdapter(hass, {"control_type": "signed_number", "setpoint_entity": "script.set_power",
                                "max_charge_w": 3000, "max_discharge_w": 3000})
    assert bat.current_setpoint() is None and bat.reading().max_charge_w == 3000
    await bat._write_number(-1200)
    assert calls == [("script.set_power", {"value": -1200})]


async def test_the_price_periods_of_the_settings(hass: HomeAssistant) -> None:
    t = build_tariff(hass, {"tariff_type": "periods", "fixed_normal_price": 0.2, "price_periods": [
        {"name": "Peak", "price": 0.5, "start": "00:00:00", "end": "00:00:00"}, {"name": "broken", "price": "x"}]})
    assert t.kind == "periods" and len(t.periods) == 1 and t.prices(1.8e9)[0] == 0.5


async def test_roof_planes_are_added_up(hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch) -> None:
    asked = []

    async def fetch(_hass, params):
        asked.append((params["tilt"], params["azimuth"]))
        return {"minutely_15": {"time": [900, 1800], "global_tilted_irradiance_ecmwf_ifs025": [100, 200]}}

    monkeypatch.setattr(open_meteo, "_fetch", fetch)
    model = next(iter(open_meteo.SOLAR_MODELS))
    monkeypatch.setattr(open_meteo, "parse", lambda _d, _m, kwp: {model: [(0.0, 900.0, 100 * kwp)]})
    out = await open_meteo.forecasts(hass, {"solar_models": [model], "solar_kwp": 2, "solar_tilt": 30, "solar_azimuth": 90,
                                            "solar_planes": [{"kwp": 3, "tilt": 30, "azimuth": 270}]})
    assert next(iter(out.values())) == [(0.0, 900.0, 500.0)]
    assert sorted(asked) == [("30", "-90"), ("30", "90")]


async def _one_charger(hass, freezer, options, **charger) -> MockConfigEntry:
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={**OPTIONS, **options}, subentries_data=[
        ConfigSubentryData(subentry_type="ev_charger", title="Car", data={**CHARGER, **charger}, unique_id=None)])
    e.add_to_hass(hass)
    await _setup(hass, e, freezer)
    return e


async def test_the_import_limit_leaves_the_car_less(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    import time
    e = await _one_charger(hass, freezer, {"fuse_a": 40})
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    now = time.time()
    before = rt._free_room(now, ch, rt._phase_i)
    rt.grid.import_limit_w = 2500.0
    room = rt._free_room(now, ch, rt._phase_i)
    assert room < before
    assert room == pytest.approx((2500 - rt.grid_w) / rt._voltage(), abs=0.1)


async def test_split_phase_120_240(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    e = await _one_charger(hass, freezer, {"phases": 2, "voltage": 120, "fuse_a": 200}, charger_phases=2)
    rt = e.runtime_data
    ch = next(iter(rt.chargers.values()))
    assert rt.grid.max_import_w > 40000 and rt._voltage() == 120
    assert ch.phases == 2 and rt._charger_on_phase(ch, 0, 2) and rt._charger_on_phase(ch, 1, 2)
    assert ch.phases * rt._voltage() == 240
