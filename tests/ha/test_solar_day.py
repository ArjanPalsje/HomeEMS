"""Room for unexpected sun and the solar forecasts next to what was measured, in Home Assistant."""

from datetime import timedelta

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.homeems.core.solar import SolarForecast
from test_init import _setup
from test_notices_trips import _entry


def _day(offset: int = 0):
    return dt_util.start_of_local_day(dt_util.start_of_local_day() + timedelta(days=offset, hours=12)).timestamp()


def _forecast(method="mean"):
    out = []
    for w in (1000.0, 3000.0):
        out.append([(_day(k) + 9 * 3600, _day(k) + 15 * 3600, w) for k in (0, 1)])
    return SolarForecast(out, method, 1.0, ["A", "B"])


async def _runtime(hass, freezer):
    e = _entry(hass)
    await _setup(hass, e, freezer)
    e.runtime_data.conf.update(solar_power_entity="sensor.sun")
    return e.runtime_data


async def test_the_solar_day(hass: HomeAssistant, freezer) -> None:
    rt = await _runtime(hass, freezer)
    assert (await rt.solar_day())["sources"] == []  # no plan with a forecast yet
    freezer.move_to(dt_util.utc_from_timestamp(_day() + 12 * 3600))
    now = dt_util.utcnow().timestamp()
    rt._prepare_solar(_forecast(), now)
    d0 = _day()
    rt.history = [{"s": d0 + k * 900, "e": d0 + (k + 1) * 900, "grid": 0, "bat": 0, "solar": 1600, "loads": {}} for k in range(40, 48)]
    x = await rt.solar_day()
    assert len(x["t"]) == 96 and x["t"][0] == d0
    a, b = x["sources"]
    assert (a["name"], a["kwh"], a["so_far"]) == ("A", 6.0, 2.0) and b["kwh"] == 18.0  # so far: only the quarters measured
    assert a["w"][30] is None and a["w"][40] == 1000
    assert x["measured"]["kwh"] == 3.2 and x["measured"]["w"][48] is None
    assert x["used"]["kwh"] == pytest.approx(12.0, abs=0.2)
    assert x["expected_kwh"] == pytest.approx(3.2 + 6.0, abs=0.2)  # what was measured and the rest of the forecast
    y = await rt.solar_day(1)
    assert y["measured"] is None and y["sources"][1]["kwh"] == 18.0 and y["t"][0] == _day(1)


async def test_the_ways_of_the_sun_only_when_asked(hass: HomeAssistant, freezer) -> None:
    from custom_components.homeems.core.timeline import Slot

    rt = await _runtime(hass, freezer)
    now = dt_util.utcnow().timestamp()
    solar = rt._prepare_solar(_forecast(), now)
    assert rt._sun_ways(solar, now) is None  # off by default
    rt.battery.conf["keep_sun_room"] = True
    for k in range(1, 5):
        day = (dt_util.now() - timedelta(days=k)).date().isoformat()
        rt.solar_sources.forecast(day, "A", 2.0)
        rt.solar_sources.forecast(day, "B", 6.0)
        rt.solar_sources.measured(day, 4.0 * k, 24)
    noon = _day(1) + 12 * 3600
    slots = [Slot(noon, noon + 900, 0.2, 0.0, solar_w=2000.0)]
    ways = rt._sun_ways(solar, now)(slots)
    assert len(ways) == 2 + 4 + 5  # both sources, the past days, and the usual spread while there are few of those
    assert min(c[0] for _p, c in ways) < 2000 < max(c[0] for _p, c in ways)
    # the level chosen reaches the plan
    asked = []
    real = rt.extras.make_plan
    rt.extras.make_plan = lambda args, *a: (asked.append(args[-1]), real(args, *a))[1]
    for level in (None, "much_more"):
        rt.battery.conf["sun_room_level"] = level
        await rt.async_plan()
    assert [c.sun_room_level for c in asked][-2:] == ["normal", "much_more"]
    rt.battery.conf["allow_grid_charge"] = False
    assert rt._sun_ways(solar, now) is None  # nothing is bought at night: nothing to keep room from
    rt.battery.conf["allow_grid_charge"] = True
    assert rt._sun_ways(SolarForecast(), now) is None


@pytest.mark.parametrize("method", ["mean", "best"])
async def test_the_correction_factor_gives_way_to_what_was_learned(hass: HomeAssistant, freezer, method: str) -> None:
    """The sources are right, the user set 0.8: once that is learned the plan takes the sun as it is, whatever way the
    sources are combined; with learning off the user's factor always counts."""
    from custom_components.homeems.core.timeline import Slot

    rt = await _runtime(hass, freezer)
    rt.battery.conf["keep_sun_room"] = True
    now, noon = dt_util.utcnow().timestamp(), _day(1) + 12 * 3600

    def forecast():
        return SolarForecast([[(_day(1) + 9 * 3600, _day(1) + 15 * 3600, 3000.0)]] * 2, method, 0.8, ["A", "B"])

    assert rt._prepare_solar(forecast(), now).mean_power(noon, noon + 900) == 2400
    for k in range(1, 11):
        day = (dt_util.now() - timedelta(days=k)).date().isoformat()
        for name in ("A", "B"):
            rt.solar_sources.forecast(day, name, 18.0)
        rt.solar_sources.measured(day, 18.0, 24)
        rt.solar_learner.observe(day, 0.0, 2400.0, 3000.0, 6.0)
    solar = rt._prepare_solar(forecast(), now)
    assert solar.mean_power(noon, noon + 900) == pytest.approx(3000)
    ways = rt._sun_ways(solar, now)([Slot(noon, noon + 900, 0.2, 0.0, solar_w=3000.0)])
    assert [round(c[0]) for _p, c in ways] == [3000] * (2 + 10)  # both sources, and the past days: as forecast
    rt.conf["solar_learn"] = False
    assert rt._prepare_solar(forecast(), now).mean_power(noon, noon + 900) == 2400


async def test_the_correction_factor_goes_over_into_what_is_learned_bit_by_bit(hass: HomeAssistant, freezer) -> None:
    """The user's 0.5 is right. After three days, with little learned yet, the plan does not go back to the forecast."""
    rt = await _runtime(hass, freezer)
    now, noon = dt_util.utcnow().timestamp(), _day(1) + 12 * 3600
    for k in range(1, 4):
        day = (dt_util.now() - timedelta(days=k)).date().isoformat()
        rt.solar_sources.forecast(day, "A", 18.0)
        rt.solar_sources.measured(day, 9.0, 24)
    solar = SolarForecast([[(_day(1) + 9 * 3600, _day(1) + 15 * 3600, 3000.0)]], "best", 0.5, ["A"])
    solar = rt._prepare_solar(solar, now)
    assert solar.ranking and solar.mean_power(noon, noon + 900) == pytest.approx(1500)


async def test_the_question_over_the_websocket(hass: HomeAssistant, freezer) -> None:
    from unittest.mock import MagicMock

    from custom_components.homeems.websocket import ws_solar_day

    rt = await _runtime(hass, freezer)
    rt._prepare_solar(_forecast(), dt_util.utcnow().timestamp())
    conn = MagicMock()
    ws_solar_day(hass, conn, {"id": 1, "type": "homeems/solar_day", "offset": 1})
    await hass.async_block_till_done()
    assert conn.send_result.called, conn.send_error.call_args
    r = conn.send_result.call_args[0][1]
    assert [s["name"] for s in r["sources"]] == ["A", "B"] and r["t"][0] == _day(1) * 1000
