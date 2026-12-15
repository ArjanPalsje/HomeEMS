"""Stall detection of the battery adapter: re-select the control mode when the battery ignores a setpoint."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.core import HomeAssistant, ServiceCall

from custom_components.homeems.adapters.battery import BatteryAdapter, BatteryReading

MODE = "select.bat_mode"
CONF = {
    "control_type": "number_direction",
    "setpoint_entity": "number.bat_power",
    "direction_entity": "select.bat_dir",
    "direction_charge_option": "charge",
    "direction_discharge_option": "discharge",
    "mode_entity": MODE,
    "mode_option": "third_party_control",
    "stall_kick_option": "custom_mode",
    "stall_s": 90,
}


def _reading(power: float, soc: float = 10.0) -> BatteryReading:
    return BatteryReading(soc=soc, capacity_kwh=7, min_soc=2, max_soc=100, power_w=power, setpoint_w=None,
                          max_charge_w=3500, max_discharge_w=3500)


async def _setup(hass: HomeAssistant) -> list[tuple[str, dict]]:
    calls: list[tuple[str, dict]] = []
    hass.states.async_set(MODE, "third_party_control", {"options": ["custom_mode", "third_party_control"]})
    hass.states.async_set("select.bat_dir", "charge")
    hass.states.async_set("number.bat_power", "3000")

    async def record(call: ServiceCall) -> None:
        calls.append((f"{call.domain}.{call.service}", dict(call.data)))

    hass.services.async_register("select", "select_option", record)
    hass.services.async_register("number", "set_value", record)
    return calls


async def test_kick_after_stall(hass: HomeAssistant) -> None:
    calls = await _setup(hass)
    ad = BatteryAdapter(hass, CONF)
    with patch("custom_components.homeems.adapters.battery.asyncio.sleep"):
        assert await ad.async_check_stall(1000, 3000, _reading(0)) is None
        assert await ad.async_check_stall(1080, 3000, _reading(0)) is None
        msg = await ad.async_check_stall(1091, 3000, _reading(0))
    assert msg and "custom_mode" in msg
    options = [c[1]["option"] for c in calls if c[0] == "select.select_option" and c[1]["entity_id"] == MODE]
    assert options == ["custom_mode", "third_party_control"]
    assert ("number.set_value", {"entity_id": "number.bat_power", "value": 3000}) in calls


async def test_no_kick_when_following_or_small(hass: HomeAssistant) -> None:
    calls = await _setup(hass)
    ad = BatteryAdapter(hass, CONF)
    for t in range(0, 400, 30):
        assert await ad.async_check_stall(t, 3000, _reading(2900)) is None  # follows
        assert await ad.async_check_stall(t, 100, _reading(0)) is None  # too small to judge
    assert await ad.async_check_stall(0, 3000, _reading(0, soc=99.5)) is None  # full
    assert await ad.async_check_stall(200, 3000, _reading(0, soc=99.5)) is None
    assert calls == []


async def test_backoff_and_disabled(hass: HomeAssistant) -> None:
    calls = await _setup(hass)
    ad = BatteryAdapter(hass, CONF)
    with patch("custom_components.homeems.adapters.battery.asyncio.sleep"):
        await ad.async_check_stall(0, -2000, _reading(0))
        assert await ad.async_check_stall(100, -2000, _reading(0))
        assert await ad.async_check_stall(250, -2000, _reading(0)) is None  # backoff 300 s
        assert await ad.async_check_stall(410, -2000, _reading(0))
    # no kick option and no direction select: nothing to try; a long stall is reported once
    off = BatteryAdapter(hass, {**CONF, "stall_kick_option": "", "control_type": "number"})
    n = len(calls)
    assert await off.async_check_stall(0, 3000, _reading(0)) is None
    assert await off.async_check_stall(500, 3000, _reading(0)) is None
    msg = await off.async_check_stall(601, 3000, _reading(0))
    assert msg and msg.startswith("battery_stalled")
    assert await off.async_check_stall(700, 3000, _reading(0)) is None  # once
    assert len(calls) == n


async def test_direction_kick_without_kick_option(hass: HomeAssistant) -> None:
    """An Anker SOLIX in standby wakes up when its direction goes the other way for a moment."""
    calls = await _setup(hass)
    hass.states.async_set("select.bat_dir", "discharge")
    ad = BatteryAdapter(hass, {**CONF, "stall_kick_option": ""})
    with patch("custom_components.homeems.adapters.battery.asyncio.sleep"):
        assert await ad.async_check_stall(0, -800, _reading(0, soc=76)) is None
        msg = await ad.async_check_stall(91, -800, _reading(0, soc=76))
    assert msg and "charge" in msg
    dirs = [c[1]["option"] for c in calls if c[0] == "select.select_option" and c[1]["entity_id"] == "select.bat_dir"]
    assert dirs[:2] == ["charge", "discharge"]
    assert not [c for c in calls if c[0] == "select.select_option" and c[1]["entity_id"] == MODE]
    sets = [c[1]["value"] for c in calls if c[0] == "number.set_value"]
    assert sets[0] == 0 and sets[-1] == 800  # first to 0 W, the asked power last


async def test_restart_while_charging_sends_stop(hass: HomeAssistant) -> None:
    """After a restart the power entity shows 0 W while the battery still charges at the last command: the first
    write goes out anyway, and a battery that keeps doing more than asked gets the setpoint again."""
    calls = await _setup(hass)
    hass.states.async_set("number.bat_power", "0")
    ad = BatteryAdapter(hass, CONF)
    assert await ad.async_set(0.0)  # the first write after a start always goes out
    stops = lambda: [c for c in calls if c == ("number.set_value", {"entity_id": "number.bat_power", "value": 0})]
    assert len(stops()) == 1
    assert not await ad.async_set(0.0)  # after that only changes
    # the battery ignored it and still charges at 1050 W
    assert await ad.async_check_runaway(1000, 0.0, _reading(1050)) is None
    msg = await ad.async_check_runaway(1046, 0.0, _reading(1050))
    assert msg and "1050" in msg and len(stops()) == 2
    assert await ad.async_check_runaway(1080, 0.0, _reading(1050)) is None  # waits before trying again
    assert await ad.async_check_runaway(1110, 0.0, _reading(1050))
    # following (or doing less, e.g. a full battery) is fine
    assert await ad.async_check_runaway(1200, 0.0, _reading(0)) is None
    assert await ad.async_check_runaway(1300, 800.0, _reading(820)) is None
    assert await ad.async_check_runaway(1400, 800.0, _reading(0)) is None
    for t in range(1500, 1700, 20):  # the wrong way round
        msg = await ad.async_check_runaway(t, 800.0, _reading(-600)) or msg
    assert "-600" in msg
