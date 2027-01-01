"""The form "Fine-tuning": values inside the control. Untouched they are what they always were, set they are used."""

from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homeems.const import DEFAULTS, DOMAIN, TUNING
from custom_components.homeems.core import bridge, co2, curtail, ev, phases, price_forecast
from custom_components.homeems.core.battery_control import BatteryDecision
from test_flexloads import HEATING
from test_init import BATTERY, CHARGER, OPTIONS, _set_states

FIELDS = {key: rest for fields in TUNING.values() for key, *rest in fields}


def test_the_defaults_are_what_the_control_always_did() -> None:
    d = DEFAULTS
    assert (d["tune_car_retry_min"] * 60, d["tune_restart_first_s"], d["tune_phase_wait_s"]) == (ev.CAR_RETRY_S, ev.RESTART_FIRST_S, phases.SUN_WAIT_S)
    assert (d["tune_curtail_export_w"], d["tune_curtail_start_s"], d["tune_curtail_write_s"], d["tune_curtail_switch_min"] * 60) == (
        curtail.START_EXPORT_W, curtail.START_S, curtail.MIN_WRITE_S, curtail.MIN_SWITCH_S)
    assert (d["tune_price_half_life_d"], d["tune_price_fade_h"], d["tune_co2_factor"], d["tune_bridge_pct"]) == (
        price_forecast.HALF_LIFE_D, price_forecast.LEVEL_FADE_H, co2.CLEAN_FACTOR, bridge.BAND_PCT)
    assert (d["tune_sun_window_s"], d["tune_sun_quick_s"], d["tune_car_wake_s"], d["tune_surplus_smooth_s"], d["tune_charger_settle_s"],
            d["tune_sun_left_slack_w"], d["tune_battery_idle_s"]) == (30, 10, 90, 30, 12, 100, 90)
    assert all(lo <= default <= hi for default, lo, hi, *_ in FIELDS.values())


async def _entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[
        ConfigSubentryData(subentry_type="battery", title="Battery", data=BATTERY, unique_id=None),
        ConfigSubentryData(subentry_type="ev_charger", title="Driveway", unique_id=None,
                           data={**CHARGER, "charger_phases": 3, "phase_switch_entity": "switch.phases"}),
        ConfigSubentryData(subentry_type="appliance", title="Heating", data=HEATING, unique_id=None)])
    entry.add_to_hass(hass)
    _set_states(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _battery_values(rt, want: dict[str, float]) -> None:
    """How long the battery may leave the sun reserved for it, and what it leaves for a car that has the sun first."""
    now, bat = time.time(), rt.battery
    bat.mode = "auto"
    bat.decision = follow = BatteryDecision("pi", max_charge_w=2000, max_discharge_w=2000, reason="self_consumption")
    rt.active = True
    rt._sun_idle_t = now - want["tune_battery_idle_s"] + 1
    assert rt._battery_sun_room(now, 0.0) == 2000
    rt._sun_idle_t = now - want["tune_battery_idle_s"] - 1
    assert rt._battery_sun_room(now, 0.0) == 0
    rt.active = False

    def more(*_a, **_k) -> float:
        bat.pi.reset(time.monotonic(), 1500.0)
        return 1500.0

    bat.pi.state = None
    with patch.object(rt, "_sun_left_w", lambda _i: 300.0), patch.object(bat.pi, "step", more), \
            patch("custom_components.homeems.parts.battery.decide", lambda _i: follow):
        await rt._control_battery(now, 500.0, [2.0])
    assert bat.setpoint_w == 300 + want["tune_sun_left_slack_w"]


async def _sun_values(rt, ch, want: dict[str, float]) -> None:
    """What the car's surplus is taken over, and how long a car that was started may take to begin."""
    ch.mode, ch.connected, ch.adopted, now = "solar", True, True, time.time()

    async def step(mode: str, started_s: float = 0.0) -> bool:
        """One control step; whether the car still counted as on its way."""
        counted = []
        ch.conf["ev_sun_mode"] = mode
        ch.current_a = ch.controller.current_a = 10.0
        ch.controller.started_t, ch.controller.last_change_t, ch.power_jump_t = now - started_s, now - 1e5, now - 1e5
        with patch("custom_components.homeems.parts.chargers.sun_with_car", lambda s, *_a: counted.append(s) or s):
            await rt._control_charger(now, ch, -3000.0, [0.0], 0.0)
        return bool(counted)

    await step(ev.SUN_STANDARD)
    assert ch.sun.window_s == want["tune_sun_window_s"]
    assert await step(ev.SUN_PURE, want["tune_car_wake_s"] - 1) and ch.sun.window_s == want["tune_sun_quick_s"]
    assert not await step(ev.SUN_PURE, want["tune_car_wake_s"] + 1)


def _co2_value(rt, want: dict[str, float]) -> None:
    now, seen = time.time(), []
    rt.extras.co2_mode, rt.extras.co2_blocks = co2.MODE_CLEAN, [(now, now + 3600, 300.0)]
    tariff = SimpleNamespace(blocks=lambda a, b: [(a, b, 0.30, 0.10)], known_end=lambda _now: now + 3600)
    with patch.object(co2, "weight", lambda *args: seen.append(args[-1]) or 0.0):
        rt.extras.surcharge(now, tariff, now + 3600)
    assert seen == [want["tune_co2_factor"]]


async def test_every_value_at_its_ends_is_saved_and_used(hass: HomeAssistant) -> None:
    entry = await _entry(hass)
    for side in (1, 2):  # the least, then the most
        want = {key: float(f[side]) for key, f in FIELDS.items()}
        flow = await hass.config_entries.options.async_init(entry.entry_id)
        form = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "tuning"})
        assert form["type"] == "form" and form["step_id"] == "tuning"
        done = await hass.config_entries.options.async_configure(
            form["flow_id"], {name: {key: want[key] for key, *_ in fields} for name, fields in TUNING.items()})
        assert done["type"] == "create_entry"
        await hass.async_block_till_done()
        assert {k: entry.options[k] for k in FIELDS} == want and entry.options["fuse_a"] == OPTIONS["fuse_a"]
        rt = entry.runtime_data
        ch = next(iter(rt.chargers.values()))
        assert ch.car_stop.retry_s == want["tune_car_retry_min"] * 60 and ch.controller.config.restart_first_s == want["tune_restart_first_s"]
        assert ch.phase_switch.sun_wait_s == want["tune_phase_wait_s"]
        lim = rt.limiter
        assert (lim.export_w, lim.start_s, lim.write_s, lim.switch_s) == (
            want["tune_curtail_export_w"], want["tune_curtail_start_s"], want["tune_curtail_write_s"], want["tune_curtail_switch_min"] * 60)
        fc = rt.price_fc["imp"]
        assert (fc.half_life_d, fc.fade_h) == (want["tune_price_half_life_d"], want["tune_price_fade_h"])
        rt._surplus_est = None
        rt._measured_surplus(1000.0, 0.0, 0.0)
        tau = want["tune_surplus_smooth_s"]
        assert abs(rt._measured_surplus(1010.0, 1000.0, 0.0) - 1000 * 10 / (10 + tau)) < 1e-6
        ch.power_jump_t = 1000.0
        assert rt._charger_settling(1000.0 + want["tune_charger_settle_s"] - 1) and not rt._charger_settling(1000.0 + want["tune_charger_settle_s"] + 1)
        assert next(iter(rt.loads.values())).bridge.band_pct == want["tune_bridge_pct"]
        await rt._async_tick()
        _co2_value(rt, want)
        await _sun_values(rt, ch, want)
        await _battery_values(rt, want)


async def test_what_differs_from_the_defaults(hass: HomeAssistant, hass_ws_client) -> None:
    entry = await _entry(hass)
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "homeems/settings_context", "entry_id": entry.entry_id})
    r = (await ws.receive_json())["result"]
    assert r["defaults"]["pi_kp"] == DEFAULTS["pi_kp"]
    got = {(c["id"], c["field"]): (c["value"], c["default"]) for c in r["changed"]}
    battery = next(k for k, s in entry.subentries.items() if s.subentry_type == "battery")
    assert got[(battery, "max_charge_w")] == (2000, 2500.0) and (None, "export_mode") in got
    assert (None, "fuse_a") not in got and (None, "voltage") not in got  # 25 and 25.0 are the same
    assert not any(field.endswith("_entity") for _id, field in got)
