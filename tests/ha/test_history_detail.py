"""The measured past per minute: the time-weighted mean and median of the control steps."""

from datetime import timedelta
from unittest.mock import patch

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homeems.const import DOMAIN
from custom_components.homeems.parts.common import _minute_medians, _wmedian, battery_power_terms, house_rows
from test_init import BATTERY, OPTIONS, _setup
from test_notices_trips import _entry

HISTORY = "custom_components.homeems.parts.history."


def test_weighted_median():
    assert _wmedian([1, 2, 3], [1, 1, 1]) == 2
    assert _wmedian([100, 5000], [55, 5]) == 100  # a short peak does not move it
    assert _wmedian([100, 5000], [5, 55]) == 5000


def test_minute_medians_leave_a_short_peak_out():
    samples = []
    for k in range(60):  # minute 0: 500 W from the grid, a 3-second kettle peak of 3 kW
        g = 3500.0 if k < 3 else 500.0
        samples.append((0, 1.0, g, 0.0, 200.0, 0.0))
    for k in range(5):  # minute 1: too little measured
        samples.append((1, 1.0, 400.0, 0.0, 0.0, 0.0))
    out, n = _minute_medians(samples)
    assert len(out) == 15 and out[1] is None and out[2] is None
    assert n[0] == 2 and n[1] == 1 and n[2] == 0  # the readings: the peak and back; one in minute 1
    grid, house, solar, bat, dev = out[0]
    assert grid == 500 and house == 700 and solar == 200 and bat == 0 and dev == 0


def test_house_rows_keep_grid_hours_without_solar():
    """A solar sensor with a shorter history (or unavailable at night) must not drop the hours the grid measured."""
    stats = {"grid": {0: 500.0, 3600: 300.0, 7200: -200.0}, "pv": {7200: 900.0}, "bat": {3600: 100.0}}
    assert house_rows("grid", ["grid", "pv"], ["bat"], stats) == [(0, 500.0), (3600, 200.0), (7200, 700.0)]
    # an inverted grid meter is subtracted, but still decides which hours count
    inv = {"grid": {0: -500.0}}
    assert house_rows("grid", [], ["grid"], inv) == [(0, 500.0)]
    assert house_rows("grid", ["pv"], [], {"pv": {0: 1.0}}) == []


def test_an_hour_more_went_out_than_is_known_to_have_come_in_is_not_learned():
    """The inverter's sensor was out at noon: 2.5 kW to the grid is no house that uses nothing."""
    stats = {"grid": {0: -2500.0, 3600: -2500.0, 7200: -40.0}, "pv": {0: 2900.0}}
    assert house_rows("grid", ["grid", "pv"], [], stats) == [(0, 400.0), (7200, 0.0)]
    # all sources known: a small difference between the meters, no hole
    both = {"grid": {0: -2500.0}, "pv": {0: 2300.0}}
    assert house_rows("grid", ["grid", "pv"], [], both) == [(0, 0.0)]


def test_which_sensors_give_the_power_of_a_battery_and_with_which_sign():
    signed = {"battery_power_entity": "sensor.p", "charge_power_entity": "sensor.c"}
    assert battery_power_terms(signed) == [("sensor.p", 1)]  # the signed one goes before separate ones
    assert battery_power_terms({**signed, "battery_power_invert": True}) == [("sensor.p", -1)]
    apart = {"charge_power_entity": "sensor.c", "discharge_power_entity": "sensor.d"}
    assert battery_power_terms(apart) == [("sensor.c", 1), ("sensor.d", -1)]
    assert battery_power_terms({"charge_power_entity": "sensor.c"}) == [("sensor.c", 1)] and battery_power_terms({}) == []


@pytest.mark.parametrize("statistics", [True, False], ids=["soc-statistics", "soc-states"])
@pytest.mark.parametrize("cycle_days", [1, 3])
async def test_the_round_trip_of_the_counters_is_of_one_period(hass: HomeAssistant, freezer, cycle_days: int,
                                                               statistics: bool) -> None:
    """A battery with a true round trip of 0.90: the counters go back 30 days, the states of its state of charge only
    10. Its hourly statistics, when it has them, go back as far as the counters."""
    e = _entry(hass)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    now = dt_util.now()
    end = dt_util.start_of_local_day(now)
    start, kept = end - timedelta(days=30), (end - timedelta(days=10)).timestamp() + 14 * 3600
    e_in, e_out, states, means, soc = {}, {}, [], {}, 10.0  # 5 kWh: filled from 12:00 to 14:00, then slowly used
    for h in range(720):
        ts, at = start.timestamp() + h * 3600, h % (24 * cycle_days)
        into, out = (2.0 / 0.9 ** 0.5, 0.0) if 12 <= at < 14 else (0.0, 0.0)
        if not into and soc > 10.01:
            out = min(4.0 / (24 * cycle_days - 8), (soc - 10) / 100 * 5) * 0.9 ** 0.5
        before, soc = soc, soc + (into * 0.9 ** 0.5 - out / 0.9 ** 0.5) / 5 * 100
        e_in[ts], e_out[ts], means[ts] = into, out, (before + soc) / 2
        if ts >= kept:
            states.append((ts + 3600, soc))

    async def energy(_hass, ids, a, b):
        return {ids[0]: e_in, ids[1]: e_out}

    async def series(_hass, ids, a, b, kind=None):
        return {ids[0]: states}

    async def hourly(_hass, ids, a, b, period="hour"):
        return {ids[0]: means} if statistics else {}

    with patch(HISTORY + "hourly_energy", energy), patch(HISTORY + "state_series", series), patch(HISTORY + "hourly_means", hourly):
        await rt._battery_counter_stats(now)
        got = rt.battery.counter_stats
        assert got["roundtrip"] == pytest.approx(0.90, abs=0.01)
        assert got["days"] == pytest.approx(30 if statistics else 9.4, abs=0.1)
        assert got["in_kwh"] == pytest.approx((got["days"] / cycle_days) * 4.216, abs=4.3)  # the energy of that same period
        # a state of charge of a day or two says too little: the energy, no round trip
        means.clear()
        del states[:-48]
        await rt._battery_counter_stats(now)
    assert "roundtrip" not in rt.battery.counter_stats and rt.battery.counter_stats["days"] == 30


async def test_the_round_trip_of_counters_newer_than_the_state_of_charge(hass: HomeAssistant, freezer) -> None:
    """The counters were added ten days ago, the state of charge goes back 30 days and was much higher then: what left
    the battery before the counters were there is not theirs."""
    e = _entry(hass)
    await _setup(hass, e, freezer)
    rt = e.runtime_data
    now = dt_util.now()
    end = dt_util.start_of_local_day(now).timestamp()
    old, new = [end - k * 3600 for k in range(720, 240, -1)], [end - k * 3600 for k in range(240, 0, -1)]

    async def energy(_hass, ids, a, b):
        return {ids[0]: {ts: 0.1 for ts in new}, ids[1]: {ts: 0.09 for ts in new}}

    async def hourly(_hass, ids, a, b, period="hour"):
        return {ids[0]: {ts: 90.0 for ts in old} | {ts: 20.0 for ts in new}}

    with patch(HISTORY + "hourly_energy", energy), patch(HISTORY + "hourly_means", hourly):
        await rt._battery_counter_stats(now)
    got = rt.battery.counter_stats
    assert got["roundtrip"] == pytest.approx(0.90, abs=0.01) and got["days"] == pytest.approx(10, abs=0.1)


async def test_a_battery_switched_off_for_homeems_stays_out_of_the_house_use_of_the_past(hass: HomeAssistant, freezer) -> None:
    """The grid meter saw every battery: 1.5 kW into the second one at night was no use of the house, also not after
    it is switched off."""
    second = {**BATTERY, "name": "B2", "soc_entity": "sensor.b2_soc", "battery_power_entity": "sensor.b2_power",
              "setpoint_entity": "number.b2_sp"}
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type="battery", title=c["name"], data=c, unique_id=None) for c in (BATTERY, second)])
    e.add_to_hass(hass)
    await _setup(hass, e, freezer)
    rt = e.runtime_data

    async def hourly(_hass, ids, start, end, period="hour"):
        out: dict = {i: {} for i in ids}
        for k in range(int((end - start).total_seconds() // 3600)):
            ts = start.timestamp() + k * 3600
            w = 1500.0 if dt_util.as_local(dt_util.utc_from_timestamp(ts)).hour in (2, 3) else 0.0
            for i in ids:
                out[i][ts] = 400.0 + w if i == "sensor.grid_power" else w if i == "sensor.b2_power" else 0.0
        return out

    day = dt_util.now().date().isoformat()
    for on in (True, False):
        await rt.async_use_battery(rt.fleet.members[1].subentry_id, on)
        with patch(HISTORY + "hourly_means", hourly):
            await rt.async_refresh_history(quick=True)
        assert [round(w or 0) for w in rt.consumption.profile(day)[:6]] == [400] * 6
