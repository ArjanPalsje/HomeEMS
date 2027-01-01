"""What is switched on under "Smart planning" and "Messages", through the real control loop with made-up devices."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
import pytest
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed, async_mock_service

from custom_components.homeems.const import DOMAIN
from custom_components.homeems.core.report import EnergyLedger
from custom_components.homeems.core.thermal_model import ThermalModel
from custom_components.homeems.extras import PEAK_FREE
from test_init import BATTERY, CHARGER, MONITOR, OPTIONS, _set_states

START = "2026-12-07 20:00:00+00:00"


def _entry(hass: HomeAssistant, options: dict | None = None, charger: dict | None = None, battery: bool = True,
           subs: tuple = ()) -> MockConfigEntry:
    devices = [ConfigSubentryData(subentry_type="ev_charger", title="Driveway", data={**CHARGER, **(charger or {})}, unique_id=None),
               ConfigSubentryData(subentry_type="appliance", title="Washer", data=MONITOR, unique_id=None), *subs]
    if battery:
        devices.append(ConfigSubentryData(subentry_type="battery", title="Battery", data=BATTERY, unique_id=None))
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={**OPTIONS, **(options or {})}, subentries_data=devices)
    e.add_to_hass(hass)
    return e


async def _start(hass: HomeAssistant, e: MockConfigEntry, freezer: FrozenDateTimeFactory, **states):
    freezer.move_to(START)
    _states(hass, **states)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    await _run(hass, freezer, 3, **states)
    return e.runtime_data


def _states(hass: HomeAssistant, grid: float = 500, **states) -> None:
    _set_states(hass, grid)
    for k, v in states.items():
        value, attrs = v if isinstance(v, tuple) else (v, {"unit_of_measurement": "%"})
        hass.states.async_set(k.replace("__", "."), str(value), attrs)


async def _run(hass, freezer, steps: int, each_s: float = 1, **states) -> None:
    for _ in range(steps):
        freezer.tick(timedelta(seconds=each_s))
        _states(hass, **states)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()


async def test_all_off_by_default(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    rt = await _start(hass, _entry(hass), freezer)
    x = rt.extras
    assert x.peak is None and x.log is None and not x.models and x.co2_mode == "off" and x.weather_mode == "off"
    assert rt.grid.import_limit_w is None and rt.consumption.weather is None and rt.consumption.reserve_mode == "learned"
    info = x.info()
    assert not any(info[k] for k in ("peak", "co2", "weather", "models", "decisions", "lookback", "watch", "week"))


# ------------------------------------------------------------- the month's highest quarter
async def test_the_battery_keeps_the_quarter_down(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    rt = await _start(hass, _entry(hass, {"peak_guard": True, "peak_floor_w": 2500}), freezer)
    assert rt.grid.import_limit_w and rt.grid.import_limit_w <= 2500
    rt.battery.mode = "hold"
    await _run(hass, freezer, 5, grid=1500)
    assert rt.battery.setpoint_w == 0  # below the limit: nothing to do
    await _run(hass, freezer, 30, grid=4500)
    assert rt.battery.decision.reason == "peak_guard" and rt.battery.setpoint_w < -500
    await _run(hass, freezer, 60, grid=500)
    assert rt.battery.setpoint_w == 0


async def test_a_short_peak_of_the_house_does_not_stop_a_car(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    rt = await _start(hass, _entry(hass, {"peak_guard": True}), freezer)
    ch, extras, now = next(iter(rt.chargers.values())), rt.extras, time.time()
    rt.grid_w, ch.reason, extras.own_limit_w = 3000.0, "solar", None
    # the quarter leaves 2000 W for all of its rest, and more for two minutes
    for hold, may in ((5000.0, 2500.0), (2600.0, 2100.0), (2100.0, 1600.0), (2000.0, 1500.0)):
        extras.peak = SimpleNamespace(room_w=lambda _now: 2000.0, hold_w=lambda _now, _s, hold=hold: hold)
        assert extras.charger_room_w(now, ch, 2500.0) == may, hold  # never more than it takes already
    assert "no_plan" in PEAK_FREE  # it starts at the last moment, counted with its full power
    for reason in PEAK_FREE:  # asked for at once: goes before the month's highest quarter
        ch.reason, extras.own_limit_w = reason, None
        assert extras.charger_room_w(now, ch, 2500.0) is None
        extras.own_limit_w = 4000.0
        assert extras.charger_room_w(now, ch, 2500.0) == 3500.0


async def test_the_battery_is_not_emptied_for_a_car_that_goes_first(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    rt = await _start(hass, _entry(hass, {"peak_guard": True}), freezer)
    ch, extras = next(iter(rt.chargers.values())), rt.extras
    extras.peak = SimpleNamespace(room_w=lambda _now: 4000.0)

    def helps() -> bool:
        extras.peak_help_w = 0.0
        return extras.battery_setpoint(time.time(), 0.0, 6000.0, 50.0, 10.0, 2000.0, 0.0)[1]

    with patch.object(rt, "_ev_w", lambda _ch: 3680.0), patch.object(rt, "battery_may_charge_car", lambda _ch: True):
        ch.reason = "fast"
        assert not helps()
        ch.reason = "plan"
        assert helps()


async def test_a_new_peak_is_told_and_kept(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    e = _entry(hass, {"peak_guard": True, "peak_floor_w": 2500, "peak_price": 4.0}, battery=False)
    rt = await _start(hass, e, freezer)
    await _run(hass, freezer, 400, each_s=5, grid=5000)
    note = next(n for n in rt.notice_list() if n["kind"] == "peak")
    assert note["params"]["w"] == pytest.approx(5000, abs=20) and note["params"]["cost"] == pytest.approx(10, abs=0.1)
    assert rt.extras.peak.limit_w() == pytest.approx(5000, abs=20)
    await hass.config_entries.async_unload(e.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    assert e.runtime_data.extras.peak.peak_w("2026-12") == pytest.approx(5000, abs=20)


async def test_a_car_that_must_leave_raises_the_limit(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    conf = {"charger_phases": 3, "ev_soc_entity": "sensor.car_soc", "default_departure": "20:00:00"}
    e = _entry(hass, {"peak_guard": True, "peak_floor_w": 2500, "phases": 3}, conf, battery=False)
    rt = await _start(hass, e, freezer, sensor__car_soc=30)
    ch = next(iter(rt.chargers.values()))
    await rt.async_plan()  # with the state of charge known
    assert ch.connected and ch.planned_kwh > 20 and ch.shortfall_kwh < 1  # 6 A on three phases is above 2500 W
    assert rt.extras.peak.limit_w() > 4000
    await _run(hass, freezer, 2, sensor__car_soc=80)
    await rt.async_plan()
    assert rt.extras.peak.limit_w() == 2500


# ------------------------------------------------------------- the hard limit
@pytest.mark.parametrize("mode", ["smart", "solar", "fast"])
async def test_never_above_the_hard_limit(hass: HomeAssistant, freezer: FrozenDateTimeFactory, mode: str) -> None:
    conf = {"ev_soc_entity": "sensor.car_soc", "ev_hard_limit": 80, "default_target_soc": 95}
    rt = await _start(hass, _entry(hass, charger=conf, battery=False), freezer, sensor__car_soc=81, grid=-4000)
    ch = next(iter(rt.chargers.values()))
    ch.mode, ch.charge_on = mode, True
    rt.import_price = -0.2
    await _run(hass, freezer, 3, sensor__car_soc=81, grid=-4000)
    assert ch.goal_soc == 80 and ch.reason == "hard_limit" and ch.wanted_a == 0
    await _run(hass, freezer, 3, sensor__car_soc=79.5, grid=-4000)
    assert ch.reason == "hard_limit"  # not on and off around it
    await _run(hass, freezer, 3, sensor__car_soc=78, grid=-4000)
    assert ch.wanted_a > 0


async def test_a_long_trip_may_go_above_it(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    conf = {"ev_soc_entity": "sensor.car_soc", "ev_hard_limit": 80}
    rt = await _start(hass, _entry(hass, charger=conf, battery=False), freezer, sensor__car_soc=50)
    ch = next(iter(rt.chargers.values()))
    ch.trip, ch.trip_applies = {"at": time.time() + 9e4, "km": 220}, True
    assert ch.trip_soc() > 85 and ch.goal_soc == ch.trip_soc()
    ch.conf["ev_hard_limit_trip"] = False
    assert ch.goal_soc == 80


# ------------------------------------------------------------- CO₂
async def test_clean_hours(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    t0 = datetime(2026, 12, 7, 20, tzinfo=timezone.utc)
    fc = [{"start": (t0 + timedelta(hours=k)).isoformat(), "end": (t0 + timedelta(hours=k + 1)).isoformat(),
           "value": 50 if 3 <= k < 6 else 450} for k in range(34)]
    co2 = (450, {"unit_of_measurement": "g/kWh", "forecast": fc})
    conf = {"ev_soc_entity": "sensor.car_soc", "default_departure": "20:00:00"}
    e = _entry(hass, {"co2_mode": "clean", "co2_entity": "sensor.co2"}, conf, battery=False)
    rt = await _start(hass, e, freezer, sensor__car_soc=70, sensor__co2=co2)
    assert rt.extras.co2_steers and rt.extras.co2_info()["source"] == "forecast"
    ch = next(iter(rt.chargers.values()))
    hours = {int((s - t0.timestamp()) // 3600) for s, _e, _w in ch.plan_power}
    assert hours and hours <= {3, 4, 5}  # not in the cheap hours of the night
    assert {round(s.import_price, 2) for s in rt.plan.slots} == {0.10, 0.35}
    assert rt.extras.co2_info()["plan_g"] < rt.extras.co2_info()["mean_g"]


# ------------------------------------------------------------- the weather
async def test_open_meteo_gets_a_rounded_place_only(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    hass.config.latitude, hass.config.longitude = 52.123456, 5.987654
    first = datetime(2026, 9, 6, tzinfo=timezone.utc).timestamp()
    rows = {"hourly": {"time": [first + 3600 * k for k in range(99 * 24)], "temperature_2m": [8.0] * (99 * 24)}}
    with patch("custom_components.homeems.adapters.outdoor._fetch", AsyncMock(return_value=rows)) as fetch:
        rt = await _start(hass, _entry(hass, {"weather_learn": "open_meteo"}, battery=False), freezer)
    sent = fetch.await_args_list[0].args[1]
    assert sent["latitude"] == "52.12" and sent["longitude"] == "5.99"
    assert rt.extras.outdoor_c(time.time()) == 8.0 and fetch.await_count == 1  # not with every plan
    assert rt.extras.info()["weather"]["used"] is False


async def test_a_weather_service_that_is_out(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    with patch("custom_components.homeems.adapters.outdoor._fetch", AsyncMock(side_effect=ValueError("HTTP 500"))):
        rt = await _start(hass, _entry(hass, {"weather_learn": "open_meteo"}, battery=False), freezer)
    assert rt.plan.valid and rt.extras.info()["weather"]["error"] == "HTTP 500"


# ------------------------------------------------------------- rooms
async def test_a_learned_room_plans_with_its_model(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    heat = {"kind": "heating", "name": "Heater", "flex_control": "thermostat", "control_entity": "climate.room",
            "comfort_temperature": 20, "min_temperature": 16, "max_temperature": 23, "boost_offset": 1, "eco_offset": 1,
            "rated_power_w": 1500, "learn_thermal": True}
    room = ("heat", {"temperature": 20, "current_temperature": 20.0, "hvac_action": "idle", "hvac_modes": ["heat", "off"],
                     "min_temp": 5, "max_temp": 30})
    e = _entry(hass, battery=False, subs=(ConfigSubentryData(subentry_type="appliance", title="Heater", data=heat, unique_id=None),))
    rt = await _start(hass, e, freezer, climate__room=room)
    load = next(iter(rt.loads.values()))
    model = rt.extras.models[load.subentry_id]
    assert rt.extras.thermal_input(load) is None and not load.temps  # nothing learned: as before
    await _run(hass, freezer, 3, each_s=61, climate__room=room)
    assert model._run is not None and model._run["on"] is False
    learned = ThermalModel()
    learned.off.extend([[-0.3, 20.0, None]] * 6)
    learned.on.extend([[1.2, 20.0, None]] * 6)
    model.restore(learned.to_dict())
    await rt.async_plan()
    assert load.temps and min(t for _s, t in load.temps) > 18.8
    assert rt.extras.info()["models"][load.subentry_id]["ready"]


# ------------------------------------------------------------- why, and looking back
async def _early_client(hass: HomeAssistant, hass_ws_client):
    """A client from before the clock is set back (its token is of today). HomeEMS adds its pages to the web server
    first: once the test server runs it may take no more."""
    assert await async_setup_component(hass, DOMAIN, {})
    return await hass_ws_client(hass)


async def test_the_timeline(hass: HomeAssistant, freezer: FrozenDateTimeFactory, hass_ws_client) -> None:
    ws = await _early_client(hass, hass_ws_client)
    rt = await _start(hass, _entry(hass, {"decision_log": True}), freezer)
    await _run(hass, freezer, 80)
    now = int(time.time() * 1000)
    await ws.send_json({"id": 1, "type": "homeems/decisions", "start": now - 3_600_000, "end": now + 1000})
    r = (await ws.receive_json())["result"]
    assert r["on"] and {"battery", "charger"} <= {x["kind"] for x in r["items"]}
    assert {x["name"] for x in r["items"]} >= {"Battery", "Driveway"}
    assert len(rt.extras.log.items) < 12  # a line per change, not per step


async def test_what_another_contract_would_have_cost(hass: HomeAssistant, freezer: FrozenDateTimeFactory, hass_ws_client) -> None:
    ws = await _early_client(hass, hass_ws_client)
    e = _entry(hass)
    rt = await _start(hass, e, freezer)
    for d in range(1, 7):
        day = f"2026-12-{d:02d}"
        for h in range(24):
            for _ in range(2):
                rt.ledger.add(day, 1800, 600, 0, None, 0.10 if 1 <= h < 5 else 0.35, 0.05, 0.05, hour=h)
    await ws.send_json({"id": 1, "type": "homeems/backtest", "contract": "fixed", "price": 0.2, "export": 0.05})
    assert (await ws.receive_json())["error"]["code"] == "disabled"
    rt.conf["lookback"] = True
    await ws.send_json({"id": 2, "type": "homeems/backtest", "contract": "fixed", "price": 0.2, "export": 0.05, "battery": "none"})
    r = (await ws.receive_json())["result"]
    assert r["days"] == 6 and r["alt"]["cost"] == pytest.approx(6 * 24 * 0.6 * 0.2, abs=0.05)
    assert r["measured"] == pytest.approx(6 * 0.6 * (4 * 0.1 + 20 * 0.35), abs=0.05)
    assert r["base"]["cost"] < r["measured"]  # the battery, worked out
    await ws.send_json({"id": 3, "type": "homeems/backtest", "battery": "custom", "capacity_kwh": 15, "power_w": 3000})
    assert (await ws.receive_json())["result"]["saves"] > 0
    await ws.send_json({"id": 4, "type": "homeems/backtest", "battery": "custom", "capacity_kwh": 0})
    assert (await ws.receive_json())["result"]["error"] == "battery_size"
    # without the price of the contract there is no answer (never one that counts it as nothing)
    for k, ask in enumerate(({"contract": "fixed"}, {"contract": "day_night", "low": 0.1}, {"contract": "day_night", "price": 0.3}), 5):
        await ws.send_json({"id": k, "type": "homeems/backtest", **ask})
        assert (await ws.receive_json())["result"] == {"error": "price_missing"}
    for k, ask in enumerate(({"contract": "fixed", "price": 0}, {"contract": "day_night", "price": 0.2, "low": -0.01}), 8):
        await ws.send_json({"id": k, "type": "homeems/backtest", **ask})
        assert (await ws.receive_json())["result"]["days"] == 6


# ------------------------------------------------------------- messages
def _trip_calendar(hass: HomeAssistant, start: datetime) -> None:
    async def get_events(call):
        return {"calendar.cars": {"events": [
            {"start": (start + timedelta(days=k)).isoformat(), "end": (start + timedelta(days=k, hours=1)).isoformat(), "summary": f"Trip {k}"}
            for k in range(2)]}}
    hass.services.async_register("calendar", "get_events", get_events, supports_response=SupportsResponse.ONLY)


async def test_buttons_under_a_message(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    _trip_calendar(hass, datetime(2026, 12, 8, 9, tzinfo=timezone.utc))
    conf = {"ev_soc_entity": "sensor.car_soc", "ev_calendar_entity": "calendar.cars", "ev_calendar": "calendar.cars"}
    e = _entry(hass, {"notify_buttons": True}, conf, battery=False)
    rt = await _start(hass, e, freezer, sensor__car_soc=40)
    ch = next(iter(rt.chargers.values()))
    await rt.async_refresh_trips()
    rt.charger_deadline(ch, time.time())
    assert ch.trip["title"] == "Trip 0"
    actions = rt.extras.buttons(ch.subentry_id)
    assert [a["action"].split("|")[2] for a in actions] == ["now", "skip"]
    calls = async_mock_service(hass, "notify", "mobile_app_phone")
    await rt.notifier._call("mobile_app_phone", "t", "m", ch.subentry_id)
    assert calls[0].data["data"]["actions"] == actions

    hass.bus.async_fire("mobile_app_notification_action", {"action": actions[1]["action"]})
    await hass.async_block_till_done()
    await rt.async_refresh_trips()
    assert ch.trip["title"] == "Trip 1" and rt.extras.skips[ch.subentry_id]["title"] == "Trip 0"
    rt.extras.skip_trip(ch, False)
    await rt.async_refresh_trips()
    assert ch.trip["title"] == "Trip 0"

    ch.paused = True
    hass.bus.async_fire("mobile_app_notification_action", {"action": actions[0]["action"]})
    await hass.async_block_till_done()
    await rt.async_plan()
    assert not ch.paused and ch.plan_power and ch.plan_power[0][0] <= time.time() + 60  # at once, in the dear hour
    for bad in ("HOMEEMS|other|now|x", "something", f"HOMEEMS|{e.entry_id}|fly|{ch.subentry_id}", None):
        hass.bus.async_fire("mobile_app_notification_action", {"action": bad})
    await hass.async_block_till_done()


async def test_later(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    rt = await _start(hass, _entry(hass, {"notify_buttons": True}, {"ev_soc_entity": "sensor.car_soc"}, battery=False), freezer, sensor__car_soc=40)
    ch = next(iter(rt.chargers.values()))
    before = rt.charger_deadline(ch, time.time())
    assert "09-12" in rt.extras.do("later", ch)
    assert rt.charger_deadline(ch, time.time()) == before + 86400
    assert [a["action"].split("|")[2] for a in rt.extras.buttons(ch.subentry_id)] == ["now"]


def _measured_days(rt, days: int, last_w: float = 0.0, washer: float = 1.0) -> None:
    today = dt_util.now().date()
    for k in range(days, 0, -1):
        day = (today - timedelta(days=k)).isoformat()
        for h in range(24):
            rt.ledger.add(day, 3600, 500, 0, None, 0.35 if h > 16 else 0.15, 0.05, 0.05, hour=h,
                          devices={m: 1000 * (washer * 2 if k <= 3 and last_w else washer) if h == 10 else 0.0 for m in rt.monitors})
            rt.consumption._hours[(day, h)] = 130.0 + k % 3 + (last_w if k <= 3 else 0.0)


async def test_the_standby_cost_of_a_year_goes_by_what_was_paid(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    rt = await _start(hass, _entry(hass, {"anomaly_notice": True}, battery=False), freezer)
    _measured_days(rt, 30, last_w=120.0)
    paid = (17 * 0.15 + 7 * 0.35) / 24
    rt.import_price = -0.02  # the look is just after midnight: that price is no price of a year
    rt.extras._watch_day = None
    rt.extras._watch(time.time())
    assert rt.extras.standby["year"] == pytest.approx(120 * 8.76 * paid, rel=0.05)
    rt.ledger.days.clear()
    assert rt.extras._paid_price() == 0.25


async def test_standby_and_a_device_that_uses_more(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    rt = await _start(hass, _entry(hass, {"anomaly_notice": True, "notify_people": ["person.a"]}, battery=False), freezer)
    _measured_days(rt, 30)
    rt.extras._watch_day = None
    rt.extras._watch(time.time())
    assert not [n for n in rt.notice_list() if n["kind"] in ("standby", "device_use")]
    rt.ledger.days.clear()
    _measured_days(rt, 30, last_w=120.0)
    rt.extras._watch_day = None
    rt.extras._watch(time.time())
    notes = {n["kind"]: n["params"] for n in rt.notice_list()}
    assert notes["standby"]["more_w"] == pytest.approx(120, abs=3)
    assert notes["device_use"]["name"] == "Washer" and notes["device_use"]["kwh"] == 2.0
    for kind in ("standby", "device_use"):
        assert all(rt.extras.text(kind, notes[kind]))


@pytest.mark.parametrize("language", ["en", "nl"])
async def test_the_week(hass: HomeAssistant, freezer: FrozenDateTimeFactory, language: str) -> None:
    hass.config.language = language
    opts = {"week_report": True, "week_report_day": "mon", "week_report_time": "08:00:00"}
    rt = await _start(hass, _entry(hass, opts, battery=False), freezer)
    _measured_days(rt, 14, last_w=300.0)
    x = rt.extras
    x.week_sent = None  # nothing measured yet at the start
    x._week_report(time.time())  # Monday noon: due
    assert x.week["use"] == 84.0 and x.week["days"] == 7 and x.week["note"]["name"] == "Washer"
    assert x.week["advice"]["key"] == "dear_hours"
    title, text = x.text("week", x.week)
    assert "84 kWh" in text and "Washer" in text and ("Tip" in text) and ("," in text if language == "nl" else "." in text)
    x.week = None
    x._week_report(time.time())
    assert x.week is None  # once
    rt.ledger.days.clear()
    assert x.build_week(dt_util.now().date()) is None


async def test_no_tip_to_use_your_own_sun_while_net_metering_with_a_fee(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """With net metering a kWh delivered gives the import price less the supplier's fee: using more of the sun saves
    only that fee, not the whole difference with the price without net metering."""
    opts = {"export_mode": "fixed", "export_price_fixed": 0.05, "export_cost": 0.02, "solar_power_entity": "sensor.pv"}
    for netting in (True, False):
        rt = await _start(hass, _entry(hass, {**opts, "net_metering": netting, "net_metering_end": "2030-01-01"}, battery=False), freezer)
        end = dt_util.now().date()
        rt.ledger = EnergyLedger()
        for k in range(7 * 24):
            sun = 10 <= k % 24 < 15
            rt.ledger.add((end - timedelta(days=1 + k // 24)).isoformat(), 3600, -3000.0 if sun else 400.0, 0, 3400.0 if sun else 0.0,
                          0.25, 0.23 if netting else 0.03, 0.03, {}, hour=k % 24)
        tip = rt.extras.build_week(end)["advice"]
        assert tip is None if netting else tip["key"] == "use_sun"
        await hass.config_entries.async_unload(rt.entry.entry_id)


@pytest.mark.parametrize("sensor", [True, False])
async def test_a_battery_that_charges_goes_down_first(hass: HomeAssistant, freezer: FrozenDateTimeFactory, sensor: bool) -> None:
    """A kettle while the battery charges from the grid: it charges with less, it does not swing to giving power (also
    when only what it was asked tells what it takes)."""
    rt = await _start(hass, _entry(hass, {"peak_guard": True, "peak_floor_w": 2500}), freezer)
    bat, house, seen = rt.battery, 400.0, []
    async_mock_service(hass, "number", "set_value")
    bat.mode, rt.active = "charge", True
    for k in range(90):
        if k == 40:
            house = 2000.0
        freezer.tick(timedelta(seconds=1))
        power = bat.setpoint_w
        _states(hass, grid=house + power)
        hass.states.async_set("sensor.bat_power", str(power) if sensor else "unavailable", {"unit_of_measurement": "W"})
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        seen.append(round(bat.setpoint_w))
    assert max(seen[20:40]) > 1000  # it charged
    assert min(seen[40:]) >= 0 and 0 < seen[-1] <= 600, seen[38:]


# ------------------------------------------------------------- charging between peaks, and a charger without a card
async def _peaks(hass, freezer, conf: dict, minutes: int = 12):
    """The real control loop with a battery that follows its setpoint 3 s later, and a cook on the same phase."""
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[ConfigSubentryData(
        subentry_type="battery", title="Battery", unique_id=None,
        data={**BATTERY, "capacity_kwh": 1.2, "min_soc": 0, "max_charge_w": 3500, "max_discharge_w": 3500, "grid_guard": True, **conf})])
    e.add_to_hass(hass)
    rt = await _start(hass, e, freezer, sensor__bat_soc=4)
    bat, soc, sent, reasons, covered = rt.battery, 4.0, [0.0] * 3, set(), 0
    mono = [time.monotonic()]
    with patch("time.monotonic", lambda: mono[0]):
        for t in range(minutes * 60):
            mono[0] += 1
            w = sent.pop(0)
            w = max(0.0, w) if soc <= 0 else w
            soc = max(0.0, soc + w / 3.6e6 / 1.2 * 100)
            house = 7500 if t % 300 < 90 else 1500
            await _run(hass, freezer, 1, grid=house + w, sensor__bat_soc=round(soc, 1),
                       sensor__bat_power=(round(w), {"unit_of_measurement": "W"}))
            sent.append(bat.setpoint_w)
            reasons.add(bat.decision.reason)
            covered += t % 300 in range(30, 90) and house + w < 27.5 * 230
    return rt, soc, reasons, covered


async def test_a_nearly_empty_battery_charges_between_the_peaks(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    rt, soc, reasons, covered = await _peaks(hass, freezer, {"guard_refill": True})
    assert "guard_refill" in reasons and "grid_guard" in reasons
    assert covered > 0.9 * 60 * 3, covered  # each of the three peaks (what was in it covers one)


async def test_without_the_setting_nothing_changes(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    rt, _soc, reasons, _covered = await _peaks(hass, freezer, {}, minutes=3)
    assert rt.battery.refill is None and "guard_refill" not in reasons


async def test_no_charging_between_peaks_when_grid_charging_is_off(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    rt, _soc, reasons, _covered = await _peaks(hass, freezer, {"guard_refill": True, "allow_grid_charge": False}, minutes=1)
    assert rt.battery.refill is None and "guard_refill" not in reasons


async def test_never_asked_for_more_than_the_battery_can(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    from custom_components.homeems.websocket import plan_payload

    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[ConfigSubentryData(
        subentry_type="battery", title="Battery", unique_id=None,
        data={**BATTERY, "min_soc": 0, "max_charge_w": 3500, "max_discharge_w": 3500, "grid_guard": True})])
    e.add_to_hass(hass)
    rt = await _start(hass, e, freezer)
    bat, power = rt.battery, {"unit_of_measurement": "W"}
    most = 2000  # set up for 3500 W, but the device's own number goes no further
    rt.set_battery_mode("charge")
    mono = [time.monotonic()]
    with patch("time.monotonic", lambda: mono[0]):
        for house in [500] * 5 + [15000] * 40:  # charging by hand, then far more than the connection takes
            mono[0] += 1
            await _run(hass, freezer, 1, grid=house, sensor__bat_power=("0", power))
            shown = plan_payload(rt)["battery"]
            assert abs(bat.setpoint_w) <= most and (shown["guard_w"] or 0) <= max(0, -shown["setpoint_w"])
        assert bat.setpoint_w == -most and shown["guard_w"] == most
        bat.guard.help_w = 2.0 * most  # counted from full charging: what stopped charging is no discharge
        assert plan_payload(rt)["battery"]["guard_w"] == most
        with patch.object(bat, "setpoint_w", 500.0):
            assert plan_payload(rt)["battery"]["guard_w"] is None
        # whatever a function asks for: the last limit holds
        for ask, limit in ((-10000.0, -most), (10000.0, most)):
            with patch.object(rt.extras, "battery_setpoint", lambda *_a, ask=ask: (ask, False)):
                bat.guard.reset()
                mono[0] += 1
                await _run(hass, freezer, 1, grid=500, sensor__bat_power=("0", power))
                assert bat.setpoint_w == limit


async def test_the_power_shown_is_what_the_battery_can_do(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """A battery that turns round while its two meters are out of step (it showed -10 kW for a battery of 3.5 kW)."""
    from custom_components.homeems.websocket import plan_payload

    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[ConfigSubentryData(
        subentry_type="battery", title="Battery", unique_id=None,
        data={**BATTERY, "max_charge_w": 3500, "max_discharge_w": 3500, "battery_delay_s": 3, "battery_fast_delay_s": 0,
              "battery_power_entity": "sensor.bat_own", "battery_fast_power_entity": "sensor.bat_plug"})])
    e.add_to_hass(hass)
    w = {"unit_of_measurement": "W"}
    rt = await _start(hass, e, freezer, sensor__bat_own=("0", w), sensor__bat_plug=("0", w))
    seen, sums = [], []
    for k in range(40):  # the plug turns round every 5 s, the battery's own meter at the same moment (thought 3 s late)
        p = str(3500 if k // 5 % 2 else -3500)
        await _run(hass, freezer, 1, sensor__bat_own=(p, w), sensor__bat_plug=(p, w))
        seen.append(plan_payload(rt)["battery"]["power_w"])
        ch = rt.battery.adapter.channel
        sums.append(ch.accurate_value() + ch.change_since_accurate(time.time()))
    assert max(map(abs, sums)) > 10000  # the plain sum: what it showed
    assert max(map(abs, seen)) <= 3500


@pytest.mark.parametrize(("period", "seconds", "turns", "charges"), [(20, 120, 1, False), (90, 200, 5, True)])
async def test_a_pulsing_plate_does_not_turn_the_battery_round(hass: HomeAssistant, freezer: FrozenDateTimeFactory,
                                                               period: int, seconds: int, turns: int, charges: bool) -> None:
    """Charging by hand while a cooking plate goes on and off: it turned round at every pulse. Now it charges only in
    a real pause."""
    e = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS, subentries_data=[ConfigSubentryData(
        subentry_type="battery", title="Battery", unique_id=None, data={**BATTERY, "min_soc": 0, "grid_guard": True})])
    e.add_to_hass(hass)
    rt = await _start(hass, e, freezer)
    bat, sent, asked, mono = rt.battery, [0.0] * 3, [], [time.monotonic()]
    rt.set_battery_mode("charge")
    with patch("time.monotonic", lambda: mono[0]):
        for t in range(seconds):
            mono[0] += 1
            w, house = sent.pop(0), 1000 if t < 10 else 9000 if t % period < period / 2 else 3000
            await _run(hass, freezer, 1, grid=house + w, sensor__bat_power=(round(w), {"unit_of_measurement": "W"}))
            sent.append(bat.setpoint_w)
            asked.append(bat.setpoint_w)
    assert max(asked[:10]) == 2000 and min(asked) == -2000  # charges at once, and helps when needed
    ways = [x > 0 for x in asked if abs(x) > 50]
    assert sum(a != b for a, b in zip(ways, ways[1:])) <= turns
    assert (max(asked[20:]) == 2000) is charges


async def test_told_when_the_charger_waits_for_a_card(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    from custom_components.homeems.websocket import plan_payload

    car = ConfigSubentryData(subentry_type="vehicle", title="Car", unique_id=None, data={
        "name": "Car", "vehicle_tag_entity": "select.goe_trx", "vehicle_tag": ["1"], "ev_capacity_kwh": 50})
    text = {"unit_of_measurement": ""}
    rt = await _start(hass, _entry(hass, battery=False, subs=(car,)), freezer, select__goe_trx=("1", text))
    ch = next(iter(rt.chargers.values()))
    rt.notifier.link(ch.subentry_id, "1", "person.someone", True)
    rt.notifier.set_prefs("person.someone", ch.subentry_id, "1", ["connect"])
    told = []
    rt.notifier.push = lambda *a: told.append(a)
    kinds = lambda: [n["kind"] for n in rt.notice_list()]
    await _run(hass, freezer, 20, 10, select__goe_trx=("1", text))
    assert "tag" not in kinds() and not told
    await _run(hass, freezer, 6, 10, select__goe_trx=("null", text))
    assert "tag" not in kinds()  # a moment without it is nothing
    await _run(hass, freezer, 30, 10, select__goe_trx=("null", text))
    assert "tag" not in kinds()  # a card was held to it: it may only not show it
    await _run(hass, freezer, 32, 10, select__goe_trx=("null", text))
    assert "no longer shows the card" in told[0][2]
    assert "tag" in kinds() and [t[0] for t in told] == ["person.someone"]  # once
    assert plan_payload(rt)["chargers"][0]["limitation"] == "no_tag"
    await _run(hass, freezer, 3, 10, select__goe_trx=("1", text))
    assert "tag" not in kinds() and plan_payload(rt)["chargers"][0]["limitation"] != "no_tag"
