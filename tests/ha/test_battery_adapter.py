"""Battery adapter write results (review point 24), SOC validity (23) and measured vs. requested power (38).

The service calls are mocks that record the order of the commands; a refusal raises like a real integration."""

from __future__ import annotations

import asyncio

from homeassistant.core import HomeAssistant, ServiceCall

from custom_components.homeems.adapters.battery import BatteryAdapter

DIRECTION = {
    "control_type": "number_direction",
    "setpoint_entity": "number.bat_power",
    "direction_entity": "select.bat_dir",
    "direction_charge_option": "charge",
    "direction_discharge_option": "discharge",
}


def _mock(hass: HomeAssistant, refuse: dict[tuple[str, str], str] | None = None) -> list[tuple[str, str, object]]:
    """Record (service, entity, value); refuse = {(service, entity): error} raises for that call."""
    calls: list[tuple[str, str, object]] = []
    refuse = refuse or {}

    async def handle(call: ServiceCall) -> None:
        service = f"{call.domain}.{call.service}"
        entity = call.data["entity_id"]
        calls.append((service, entity, call.data.get("value", call.data.get("option"))))
        if (service, entity) in refuse:
            raise ValueError(refuse[(service, entity)])

    for domain, service in (("number", "set_value"), ("select", "select_option"),
                            ("switch", "turn_on"), ("switch", "turn_off")):
        hass.services.async_register(domain, service, handle)
    return calls


# ---------------------------------------------------------------- point 24: direction


async def test_missing_direction_entity_is_no_successful_discharge(hass: HomeAssistant) -> None:
    calls = _mock(hass)
    hass.states.async_set("number.bat_power", "0", {"min": 0, "max": 2000})
    ad = BatteryAdapter(hass, {**DIRECTION, "direction_entity": ""})
    res = await ad.async_set(-1500, force=True)
    assert not res and res.status == "failed" and "direction_entity_missing" in res.reason
    assert calls == []  # no power into an unknown direction
    assert ad.last_error and "direction" in ad.last_error


async def test_direction_change_order_zero_direction_power(hass: HomeAssistant) -> None:
    calls = _mock(hass)
    hass.states.async_set("number.bat_power", "800", {"min": 0, "max": 2000})
    hass.states.async_set("select.bat_dir", "charge")
    ad = BatteryAdapter(hass, DIRECTION)
    res = await ad.async_set(-1500, force=True)
    assert res and res.status == "ok"
    assert calls == [("number.set_value", "number.bat_power", 0),
                     ("select.select_option", "select.bat_dir", "discharge"),
                     ("number.set_value", "number.bat_power", 1500)]
    assert [s.service for s in res.steps] == [c[0] for c in calls] and all(s.ok for s in res.steps)


async def test_an_old_power_does_not_run_when_the_direction_leaves_standby(hass: HomeAssistant) -> None:
    calls = _mock(hass)
    hass.states.async_set("number.bat_power", "2400", {"min": 0, "max": 2400})  # left by the maker's app
    hass.states.async_set("select.bat_dir", "standby")
    ad = BatteryAdapter(hass, DIRECTION)
    assert await ad.async_set(-100, force=True)
    assert calls == [("number.set_value", "number.bat_power", 0),
                     ("select.select_option", "select.bat_dir", "discharge"),
                     ("number.set_value", "number.bat_power", 100)]
    calls.clear()
    hass.states.async_set("number.bat_power", "0", {"min": 0, "max": 2400})  # nothing left there: no extra write
    assert await ad.async_set(-100, force=True)
    assert [c[0] for c in calls] == ["select.select_option", "number.set_value"]


async def test_the_other_directions_old_power_is_cleared_too(hass: HomeAssistant) -> None:
    calls = _mock(hass)
    hass.states.async_set("number.bat_charge", "800", {"min": 0, "max": 2000})
    hass.states.async_set("number.bat_discharge", "1900", {"min": 0, "max": 2000})
    hass.states.async_set("select.bat_dir", "charge")
    ad = BatteryAdapter(hass, {**DIRECTION, "setpoint_entity": "number.bat_charge",
                               "discharge_setpoint_entity": "number.bat_discharge"})
    assert await ad.async_set(-300, force=True)
    assert calls == [("number.set_value", "number.bat_charge", 0), ("number.set_value", "number.bat_discharge", 0),
                     ("select.select_option", "select.bat_dir", "discharge"),
                     ("number.set_value", "number.bat_discharge", 300)]


async def test_direction_unavailable_is_selected_before_the_power(hass: HomeAssistant) -> None:
    """An unavailable direction is not assumed right: it is selected (with 0 W first, the setpoint being unknown)."""
    calls = _mock(hass)
    hass.states.async_set("number.bat_power", "300", {"min": 0, "max": 2000})
    hass.states.async_set("select.bat_dir", "unavailable")
    ad = BatteryAdapter(hass, DIRECTION)
    assert await ad.async_set(-1000, force=True)
    assert calls == [("number.set_value", "number.bat_power", 0),
                     ("select.select_option", "select.bat_dir", "discharge"),
                     ("number.set_value", "number.bat_power", 1000)]


async def test_failed_direction_step_is_partial_and_writes_no_power(hass: HomeAssistant) -> None:
    calls = _mock(hass, {("select.select_option", "select.bat_dir"): "device busy"})
    hass.states.async_set("number.bat_power", "800", {"min": 0, "max": 2000})
    hass.states.async_set("select.bat_dir", "charge")
    ad = BatteryAdapter(hass, DIRECTION)
    res = await ad.async_set(-1500, force=True)
    assert not res and res.status == "partial"  # 0 W went out, the direction did not
    assert "direction_failed" in res.reason and "device busy" in res.reason
    assert calls == [("number.set_value", "number.bat_power", 0),
                     ("select.select_option", "select.bat_dir", "discharge")]
    assert [s.ok for s in res.steps] == [True, False]


async def test_failed_zero_before_direction_change_stops_the_transition(hass: HomeAssistant) -> None:
    calls = _mock(hass, {("number.set_value", "number.bat_power"): "refused"})
    hass.states.async_set("number.bat_power", "800", {"min": 0, "max": 2000})
    hass.states.async_set("select.bat_dir", "charge")
    ad = BatteryAdapter(hass, DIRECTION)
    res = await ad.async_set(-1500, force=True)
    assert not res and res.status == "failed" and "zero_before_direction_failed" in res.reason
    assert calls == [("number.set_value", "number.bat_power", 0)]  # no direction switch at full power


async def test_failed_power_after_direction_is_partial(hass: HomeAssistant) -> None:
    calls = _mock(hass, {("number.set_value", "number.bat_dis"): "refused"})
    hass.states.async_set("number.bat_power", "0", {"min": 0, "max": 2000})
    hass.states.async_set("number.bat_dis", "0", {"min": 0, "max": 2000})
    hass.states.async_set("select.bat_dir", "charge")
    ad = BatteryAdapter(hass, {**DIRECTION, "discharge_setpoint_entity": "number.bat_dis"})
    res = await ad.async_set(-1200, force=True)
    assert not res and res.status == "partial" and "power_write_failed" in res.reason
    assert calls == [("select.select_option", "select.bat_dir", "discharge"),
                     ("number.set_value", "number.bat_dis", 1200)]


# ---------------------------------------------------------------- point 24: stop


async def test_stop_below_the_number_minimum_uses_the_stop_option(hass: HomeAssistant) -> None:
    calls = _mock(hass)
    hass.states.async_set("number.bat_power", "1000", {"min": 100, "max": 2000})
    hass.states.async_set("select.bat_dir", "charge")
    hass.states.async_set("select.bat_mode", "control", {"options": ["control", "standby"]})
    ad = BatteryAdapter(hass, {**DIRECTION, "mode_entity": "select.bat_mode", "mode_option": "control",
                               "stop_option": "standby"})
    res = await ad.async_stop()
    assert res and res.status == "ok"
    assert calls == [("select.select_option", "select.bat_mode", "standby")]  # never 100 W as a "stop"
    hass.states.async_set("select.bat_mode", "standby", {"options": ["control", "standby"]})
    # the watchdog leaves a stop HomeEMS made itself
    assert await ad.async_watchdog(1000) is None and await ad.async_watchdog(5000) is None
    # an unchanged stop is not written again although the number still shows its minimum
    assert (await ad.async_set(0)).status == "skipped"
    # the next power selects the control option first, then the power
    calls.clear()
    assert await ad.async_set(800, force=True)
    assert calls == [("select.select_option", "select.bat_mode", "control"),
                     ("number.set_value", "number.bat_power", 800)]


async def test_stop_below_the_number_minimum_without_stop_option_is_not_executable(hass: HomeAssistant) -> None:
    calls = _mock(hass)
    hass.states.async_set("number.bat_power", "1000", {"min": 100, "max": 2000})
    hass.states.async_set("select.bat_dir", "charge")
    ad = BatteryAdapter(hass, DIRECTION)
    res = await ad.async_stop()
    assert not res and res.status == "partial"
    assert "stop_not_executable" in res.reason and "number.bat_power" in res.reason
    assert calls == [("number.set_value", "number.bat_power", 100)]  # as low as it goes, reported as such
    assert ad.last_error == res.reason


async def test_stop_signed_number_with_zero_in_range(hass: HomeAssistant) -> None:
    calls = _mock(hass)
    hass.states.async_set("number.bat", "1500", {"min": -2000, "max": 2000})
    ad = BatteryAdapter(hass, {"control_type": "signed_number", "setpoint_entity": "number.bat"})
    res = await ad.async_stop()
    assert res and calls == [("number.set_value", "number.bat", 0)]


async def test_stop_failure_on_first_number_still_zeroes_the_second(hass: HomeAssistant) -> None:
    calls = _mock(hass, {("number.set_value", "number.bat_power"): "timeout"})
    hass.states.async_set("number.bat_power", "0", {"min": 0, "max": 2000})
    hass.states.async_set("number.bat_dis", "900", {"min": 0, "max": 2000})
    hass.states.async_set("select.bat_dir", "discharge")
    ad = BatteryAdapter(hass, {**DIRECTION, "discharge_setpoint_entity": "number.bat_dis"})
    res = await ad.async_stop()
    assert not res and res.status == "partial" and "stop_write_failed" in res.reason
    assert calls == [("number.set_value", "number.bat_power", 0), ("number.set_value", "number.bat_dis", 0)]
    assert [s.ok for s in res.steps] == [False, True]


async def test_stop_failure_falls_back_to_the_stop_option(hass: HomeAssistant) -> None:
    calls = _mock(hass, {("number.set_value", "number.bat"): "refused"})
    hass.states.async_set("number.bat", "1500", {"min": -2000, "max": 2000})
    hass.states.async_set("switch.bat_run", "on")
    ad = BatteryAdapter(hass, {"control_type": "signed_number", "setpoint_entity": "number.bat",
                               "mode_entity": "switch.bat_run", "mode_option": "on", "stop_option": "off"})
    res = await ad.async_stop()
    assert res and res.status == "ok"
    assert calls == [("number.set_value", "number.bat", 0), ("switch.turn_off", "switch.bat_run", None)]


async def test_skipped_write_is_falsy_and_says_why(hass: HomeAssistant) -> None:
    _mock(hass)
    hass.states.async_set("number.bat", "500", {"min": -2000, "max": 2000})
    ad = BatteryAdapter(hass, {"control_type": "signed_number", "setpoint_entity": "number.bat",
                               "write_min_delta_w": 50, "write_min_interval_s": 0})
    assert await ad.async_set(500, force=True)
    res = await ad.async_set(510)
    assert not res and res.status == "skipped" and res.reason == "unchanged" and not res.written


# ---------------------------------------------------------------- point 23: SOC validity


async def test_soc_plausibility_and_availability(hass: HomeAssistant) -> None:
    ad = BatteryAdapter(hass, {"soc_entity": "sensor.soc"})
    assert ad.soc_reading().status == "missing" and ad.reading().soc is None
    hass.states.async_set("sensor.soc", "unavailable")
    assert ad.soc_reading().status == "unavailable" and ad.reading().soc is None
    hass.states.async_set("sensor.soc", "150", {"unit_of_measurement": "%"})
    s = ad.soc_reading()
    assert s.status == "implausible" and s.value is None and s.raw == 150 and s.received_at is None
    assert ad.reading().soc is None
    hass.states.async_set("sensor.soc", "-3", {"unit_of_measurement": "%"})
    assert ad.soc_reading().status == "implausible"
    hass.states.async_set("sensor.soc", "55", {"unit_of_measurement": "%"})
    s = ad.soc_reading()
    assert s.status == "ok" and s.value == 55 and s.received_at is not None
    r = ad.reading()
    assert r.soc == 55 and r.soc_received_at == s.received_at
    assert BatteryAdapter(hass, {}).soc_reading().status == "not_configured"


async def test_soc_received_at_is_the_report_time_not_the_read_time(hass: HomeAssistant) -> None:
    """A silent sensor keeps its number but not its freshness; a repeated report of the same value refreshes it."""
    ad = BatteryAdapter(hass, {"soc_entity": "sensor.soc"})
    hass.states.async_set("sensor.soc", "60", {"unit_of_measurement": "%"})
    first = ad.soc_reading().received_at
    await asyncio.sleep(0.02)
    assert ad.soc_reading().received_at == first  # reading again does not make it fresh
    assert ad.soc_reading().age(first + 600) == 600
    hass.states.async_set("sensor.soc", "60", {"unit_of_measurement": "%"})  # same value reported again
    assert ad.soc_reading().received_at > first


# ---------------------------------------------------------------- point 38: measured vs. requested


async def test_no_power_sensor_is_no_measurement(hass: HomeAssistant) -> None:
    _mock(hass)
    hass.states.async_set("number.bat", "1200", {"min": -2000, "max": 2000})
    ad = BatteryAdapter(hass, {"control_type": "signed_number", "setpoint_entity": "number.bat"})
    r = ad.reading()
    assert r.power_w is None and not r.power_measured and r.power_received_at is None
    assert r.setpoint_w == 1200 and r.requested_w is None
    await ad.async_set(-700, force=True)
    r = ad.reading()
    assert r.power_w is None and r.requested_w == -700  # asked, not measured


async def test_power_sensor_is_a_measurement(hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.bat_w", "950", {"unit_of_measurement": "W"})
    ad = BatteryAdapter(hass, {"battery_power_entity": "sensor.bat_w"})
    r = ad.reading()
    assert r.power_w == 950 and r.power_measured and r.power_received_at is not None


async def test_one_of_two_power_meters_out(hass: HomeAssistant) -> None:
    ad = BatteryAdapter(hass, {"charge_power_entity": "sensor.ch_w", "discharge_power_entity": "sensor.dis_w"})
    hass.states.async_set("sensor.ch_w", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.dis_w", "unavailable")
    r = ad.reading()
    assert r.power_w is None and not r.power_measured  # 0 W charging says nothing about discharging
    hass.states.async_set("sensor.ch_w", "1500", {"unit_of_measurement": "W"})
    assert ad.reading().power_w == 1500  # a flow one way: the other way is 0
    hass.states.async_set("sensor.ch_w", "unavailable")
    hass.states.async_set("sensor.dis_w", "800", {"unit_of_measurement": "W"})
    assert ad.reading().power_w == -800
    hass.states.async_set("sensor.ch_w", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.dis_w", "0", {"unit_of_measurement": "W"})
    assert ad.reading().power_w == 0 and ad.reading().power_measured
