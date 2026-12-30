"""Other integrations: prices they only give through an action, and the entities of whatever device is chosen."""

from __future__ import annotations

from datetime import timedelta
import time
from types import SimpleNamespace

import pytest
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homeems.adapters import price_source
from custom_components.homeems.adapters.appliance import ApplianceAdapter
from custom_components.homeems.adapters.charger import ChargerAdapter
from custom_components.homeems.adapters.sources import build_tariff, price_entity_ids
from custom_components.homeems.config_flow import export_schema
from custom_components.homeems.const import DOMAIN
from custom_components.homeems.presets import detect, device_preset, suggestions
from test_init import OPTIONS
from test_presets import _device


def _entry(hass: HomeAssistant, domain: str) -> MockConfigEntry:
    entry = MockConfigEntry(domain=domain, title=domain, entry_id=f"{domain}_1")
    entry.add_to_hass(hass)
    return entry


def _midnight(days: int = 0):
    return dt_util.start_of_local_day(dt_util.now().date() + timedelta(days=days))


def _service(hass: HomeAssistant, domain: str, service: str, answer) -> list[dict]:
    calls: list[dict] = []

    async def handle(call: ServiceCall):
        calls.append(dict(call.data))
        return answer(call.data)

    hass.services.async_register(domain, service, handle, supports_response=SupportsResponse.ONLY)
    return calls


def _rows(day, n: int, value, start="start", end="end", key="price"):
    t0 = dt_util.start_of_local_day(day)
    step = timedelta(days=1) / n
    return [{start: (t0 + step * i).isoformat(), **({end: (t0 + step * (i + 1)).isoformat()} if end else {}), key: value(i)}
            for i in range(n)]


def _conf(domain: str, **more) -> dict:
    return {**OPTIONS, "price_entity": None, "tariff_type": "integration", "price_source": f"{domain}:{domain}_1", "price_all_in": False, **more}


async def test_nordpool_market_price_per_hour(hass: HomeAssistant) -> None:
    """Per MWh and per quarter; HomeEMS adds the rest, and makes hours of it."""
    _entry(hass, "nordpool")

    def answer(data):
        day = dt_util.parse_date(str(data["date"]))
        rows = _rows(day, 96, lambda i: 100.0 + i % 4) if day == _midnight().date() else []  # tomorrow: not out yet
        return {"NL": rows, "BE": _rows(day, 96, lambda i: 500.0)}

    calls = _service(hass, "nordpool", "get_prices_for_date", answer)
    conf = _conf("nordpool", energy_tax=0.1, vat_pct=21, price_all_in=True)  # an old choice "all-in" has no meaning here
    await price_source.refresh(hass, conf)
    assert len(calls) == 2 and calls[0]["config_entry"] == "nordpool_1"
    blocks = price_source.cached(hass, conf).imp
    assert len(blocks) == 24 and blocks[0][2] == pytest.approx(0.1015)
    price = build_tariff(hass, conf).prices(blocks[3][0] + 60)
    assert price is not None and price[0] == pytest.approx((0.1015 + 0.1) * 1.21)
    # another area, per quarter
    other = {**conf, "price_area": "be", "price_interval": "quarter"}
    await price_source.refresh(hass, other)
    assert calls[-1]["areas"] == ["BE"] and price_source.cached(hass, other).imp[0][2] == pytest.approx(0.5)
    assert price_entity_ids(conf) == []


async def test_energyzero_full_and_market_price(hass: HomeAssistant) -> None:
    _entry(hass, "energyzero")

    def answer(data):
        day = dt_util.parse_date(data["start"])
        if day != _midnight().date():
            raise HomeAssistantError("no data")  # tomorrow
        return {"prices": _rows(day, 24, lambda i: 0.30 if data["price_type"] == "all_in" else 0.08, "timestamp", None)}

    calls = _service(hass, "energyzero", "get_energy_prices", answer)
    conf = _conf("energyzero", price_all_in=True, export_mode="market")
    await price_source.refresh(hass, conf)
    assert {(c["price_type"], c["incl_vat"], c["interval"]) for c in calls} == {("all_in", True, "hour"), ("market", False, "hour")}
    tariff = build_tariff(hass, conf)
    now = time.time()
    assert tariff.prices(now) == (pytest.approx(0.30), pytest.approx(0.08))
    assert tariff.horizon_end(now) == _midnight(1).timestamp()  # the last hour lasts an hour too


async def test_easyenergy_price_for_delivery(hass: HomeAssistant) -> None:
    _entry(hass, "easyenergy")
    _service(hass, "easyenergy", "get_energy_usage_prices",
             lambda d: {"prices": _rows(dt_util.parse_date(d["start"]), 24, lambda i: 0.25, "timestamp", None)})
    _service(hass, "easyenergy", "get_energy_return_prices",
             lambda d: {"prices": _rows(dt_util.parse_date(d["start"]), 24, lambda i: 0.05, "timestamp", None)})
    conf = _conf("easyenergy", price_all_in=True, export_mode="integration")
    await price_source.refresh(hass, conf)
    tariff = build_tariff(hass, conf)
    assert tariff.prices(time.time()) == (pytest.approx(0.25), pytest.approx(0.05))
    assert tariff.horizon_end(time.time()) == _midnight(2).timestamp() and tariff.export_known(time.time())


async def test_the_other_price_integrations(hass: HomeAssistant) -> None:
    for name in ("tibber", "omie", "green_planet_energy", "amberelectric"):
        _entry(hass, name)
    today = _midnight().date()
    _service(hass, "tibber", "get_prices", lambda d: {"prices": {
        "Shed": [], "Home": _rows(dt_util.parse_datetime(d["start"]).date(), 24, lambda i: 0.31, "start_time", None)}})
    omie = _service(hass, "omie", "get_prices_for_date", lambda d: {d["countries"][0]: _rows(dt_util.parse_date(str(d["date"])), 96, lambda i: 0.06)})
    _service(hass, "green_planet_energy", "get_prices", lambda d: {"prices": _rows(today, 96, lambda i: 0.29)})
    amber = _service(hass, "amberelectric", "get_forecasts", lambda d: {"forecasts": [
        {**r, "start_time": (dt_util.parse_datetime(r["start_time"]) + timedelta(seconds=1)).isoformat()}
        for r in _rows(today, 48, lambda i: 0.4 if d["channel_type"] == "general" else 0.02, "start_time", "end_time", "per_kwh")]})
    now = time.time()
    for name, price, more in (("tibber", 0.31, {}), ("omie", 0.06, {"price_area": "PT"}), ("green_planet_energy", 0.29, {}),
                              ("amberelectric", 0.4, {"export_mode": "integration"})):
        conf = _conf(name, **more)
        await price_source.refresh(hass, conf)
        assert build_tariff(hass, conf).prices(now)[0] == pytest.approx(price), name
    assert omie[0]["countries"] == ["pt"] and [c["channel_type"] for c in amber] == ["general", "feed_in"]
    assert build_tariff(hass, conf).prices(now)[1] == pytest.approx(0.02)


async def test_a_failure_keeps_the_prices_and_is_told_once(hass: HomeAssistant, monkeypatch) -> None:
    _entry(hass, "nordpool")
    fail, told = False, []
    monkeypatch.setattr(price_source._LOGGER, "warning", lambda *a: told.append(a))  # noqa: SLF001

    def answer(data):
        if fail:
            raise HomeAssistantError("offline")
        return {"NL": _rows(dt_util.parse_date(str(data["date"])), 24, lambda i: 90.0)}

    calls = _service(hass, "nordpool", "get_prices_for_date", answer)
    conf, now = _conf("nordpool"), time.time()
    await price_source.refresh(hass, conf, now)
    await price_source.refresh(hass, conf, now + 60)
    assert len(calls) == 2  # not asked again yet
    fail = True
    for i in (1, 2):
        await price_source.refresh(hass, conf, now + i * 4000)
    assert len(calls) == 6 and len(price_source.cached(hass, conf).imp) == 48
    assert told == [("Asking %s for the prices failed: %s", "Nord Pool", "offline")]
    assert not price_source.due(hass, conf, now + 8100) and price_source.due(hass, conf, now + 8700)


async def test_green_planet_is_not_asked_just_after_midnight(hass: HomeAssistant, monkeypatch) -> None:
    """It puts its last answer on today until it has asked its supplier again: then those are yesterday's prices."""
    entry = _entry(hass, "green_planet_energy")
    calls = _service(hass, "green_planet_energy", "get_prices", lambda d: {"prices": [
        r for day in (0, 1) for r in _rows(_midnight(day).date(), 96, lambda i: 0.29)]})
    conf, base = _conf("green_planet_energy"), _midnight(1)
    clock = [base - timedelta(minutes=5)]
    monkeypatch.setattr(price_source.dt_util, "now", lambda *a: clock[0])
    await price_source.refresh(hass, conf, clock[0].timestamp())
    for minutes, asked in ((10, 1), (60, 1), (70, 2)):
        clock[0] = base + timedelta(minutes=minutes)
        await price_source.refresh(hass, conf, clock[0].timestamp() + 1)
        assert len(calls) == asked, minutes
    entry.runtime_data = SimpleNamespace(last_update_success=False)
    clock[0] = base + timedelta(hours=5)
    await price_source.refresh(hass, conf, clock[0].timestamp())
    assert len(calls) == 2


async def test_amber_the_interval_that_runs_now(hass: HomeAssistant) -> None:
    entry = _entry(hass, "amberelectric")
    now = dt_util.utcnow().replace(second=0, microsecond=0)

    def interval(cents):
        return SimpleNamespace(per_kwh=cents, start_time=now - timedelta(minutes=10, seconds=-1), end_time=now + timedelta(minutes=20))
    entry.runtime_data = SimpleNamespace(data={"current": {"general": interval(950.0), "feed_in": interval(-800.0)}})
    _service(hass, "amberelectric", "get_forecasts", lambda d: {"forecasts": [
        {"start_time": (now + timedelta(minutes=20 + 30 * i, seconds=1)).isoformat(), "end_time": (now + timedelta(minutes=50 + 30 * i)).isoformat(),
         "per_kwh": 0.3} for i in range(20)]})
    conf = _conf("amberelectric", export_mode="integration")
    t = time.time()
    await price_source.refresh(hass, conf, t)
    tariff = build_tariff(hass, conf)
    assert tariff.prices(t) == (pytest.approx(9.5), pytest.approx(8.0)) and tariff.prices(t + 1800)[0] == pytest.approx(0.3)
    assert price_source.due(hass, conf, t + 301)


async def test_no_market_price_is_not_the_full_price(hass: HomeAssistant) -> None:
    _entry(hass, "tibber")
    _service(hass, "tibber", "get_prices", lambda d: {"prices": {
        "Home": _rows(dt_util.parse_datetime(d["start"]).date(), 24, lambda i: 0.31, "start_time", None)}})
    conf = _conf("tibber", export_mode="market", export_fixed_price=0)
    await price_source.refresh(hass, conf)
    tariff = build_tariff(hass, conf)
    assert not tariff.export_known(time.time()) and tariff.prices(time.time())[1] == 0
    modes = next(v for k, v in export_schema(conf).schema.items() if k == "export_mode").config["options"]
    assert "market" not in modes and "integration" not in modes


async def test_nordpool_further_east(hass: HomeAssistant) -> None:
    """The day of Nord Pool starts an hour later there: the first hour is in the day before."""
    _entry(hass, "nordpool")
    hour = dt_util.now().replace(minute=0, second=0, microsecond=0)
    calls = _service(hass, "nordpool", "get_prices_for_date", lambda d: {"FI": [
        {"start": (hour + timedelta(hours=i + (1 if str(d["date"]) >= _midnight().date().isoformat() else 0))).isoformat(),
         "end": (hour + timedelta(hours=i + (2 if str(d["date"]) >= _midnight().date().isoformat() else 1))).isoformat(),
         "price": 50.0} for i in range(1 if str(d["date"]) < _midnight().date().isoformat() else 20)]})
    conf = _conf("nordpool")
    await price_source.refresh(hass, conf)
    assert len(calls) == 3 and build_tariff(hass, conf).prices(time.time()) is not None


async def test_two_homes_keep_their_own_prices(hass: HomeAssistant) -> None:
    _entry(hass, "nordpool")
    calls = _service(hass, "nordpool", "get_prices_for_date", lambda d: {d["areas"][0]: _rows(dt_util.parse_date(str(d["date"])), 24, lambda i: 90.0)})
    one, two = _conf("nordpool", price_area="NL"), _conf("nordpool", price_area="BE")
    for conf in (one, two, one, two):
        await price_source.refresh(hass, conf)
    assert len(calls) == 4 and price_source.cached(hass, one).imp and price_source.cached(hass, two).imp


async def test_never_the_start_of_another_appliance(hass: HomeAssistant) -> None:
    """One account holds every machine: a dishwasher without a program list does not get the washer's."""
    entry = _entry(hass, "home_connect")
    washer, dish = _device(hass, entry, "washer"), _device(hass, entry, "dish")
    _add(hass, entry, washer, "select.washer_program", key="active_program")
    _add(hass, entry, dish, "sensor.dish_state", key="operation_state")
    out = suggestions(hass, "home_connect", dish)
    assert "start_entity" not in out and out["state_entity"] == "sensor.dish_state"


async def test_odd_answers(hass: HomeAssistant) -> None:
    assert price_source.parse(None) == [] and price_source.parse([{"price": 1}, "x", {"start": "no", "price": 2}]) == []
    _entry(hass, "nordpool")
    _service(hass, "nordpool", "get_prices_for_date", lambda d: {"NL": []})
    with pytest.raises(ValueError, match="no prices"):
        await price_source.fetch(hass, _conf("nordpool"))
    conf = _conf("nordpool")
    await price_source.refresh(hass, conf)
    assert build_tariff(hass, conf).prices(time.time()) is None  # no price is no price, not 0


async def test_the_form(hass: HomeAssistant, monkeypatch) -> None:
    """Only to be chosen with such an integration; the prices are asked for before it is saved."""
    hass.states.async_set("sensor.grid_power", "0", {"unit_of_measurement": "W"})
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"name": "HomeEMS", "grid_power_entity": "sensor.grid_power"})
    assert flow["step_id"] == "tariff_type" and flow["data_schema"]({}) == {"tariff_type": "blocks"}
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"tariff_type": "integration"})
    assert flow["errors"] == {"tariff_type": "no_price_integration"}
    _entry(hass, "nordpool")
    prices: list = []
    _service(hass, "nordpool", "get_prices_for_date", lambda d: {"NL": prices})
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"tariff_type": "integration"})
    assert flow["step_id"] == "tariff_integration"
    monkeypatch.setattr(price_source, "loaded", lambda hass, conf: True)
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"price_source": "nordpool:nordpool_1"})
    assert flow["errors"] == {"price_source": "no_prices_integration"} and flow["description_placeholders"]["reason"] == "no prices"
    prices += _rows(_midnight().date(), 24, lambda i: 80.0)
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"price_source": "nordpool:nordpool_1"})
    assert flow["step_id"] == "tariff_export"


async def test_the_plan_uses_it(hass: HomeAssistant) -> None:
    for name in ("sensor.grid_power",):
        hass.states.async_set(name, "500", {"unit_of_measurement": "W"})
    _entry(hass, "tibber")
    calls = _service(hass, "tibber", "get_prices", lambda d: {"prices": {
        "Home": _rows(dt_util.parse_datetime(d["start"]).date(), 24, lambda i: 0.31, "start_time", None)}})
    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=_conf("tibber"))
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    rt = entry.runtime_data
    await rt.async_plan()
    assert len(calls) == 2 and rt.tariff.prices(time.time())[0] == pytest.approx(0.31)
    assert rt._prices_due() is False  # noqa: SLF001


# ------------------------------------------------------------------ devices


def _add(hass, entry, dev, entity: str, unit=None, cls=None, key=None, options=None, platform=None):
    dom, name = entity.split(".")
    return er.async_get(hass).async_get_or_create(
        dom, platform or entry.domain, f"id_{name}", config_entry=entry, device_id=dev, suggested_object_id=name, translation_key=key,
        unit_of_measurement=unit, original_device_class=cls, capabilities={"options": options} if options else None).entity_id


async def test_the_device_tells_its_preset(hass: HomeAssistant) -> None:
    entry = _entry(hass, "v2c")
    dev = _device(hass, entry, "trydan")
    _add(hass, entry, dev, "number.trydan_intensity", "A", "current", "intensity")
    _add(hass, entry, dev, "switch.trydan_pause", key="paused")
    _add(hass, entry, dev, "sensor.trydan_power", "W", "power", "charge_power")
    assert device_preset(hass, dev, ["generic", "v2c"]) == "v2c" and device_preset(hass, dev, ["generic"]) is None
    out = suggestions(hass, "v2c", dev)
    assert (out["current_entity"], out["enable_entity"], out["enable_invert"]) == ("number.trydan_intensity", "switch.trydan_pause", True)


@pytest.mark.parametrize(("domain", "kind", "entities", "want"), [
    ("teslemetry", "vehicle", [("sensor.car_battery", "charge_state_battery_level"), ("sensor.car_range", "charge_state_battery_range"),
                               ("binary_sensor.car_cable", "charge_state_conn_charge_cable")],
     {"ev_soc_entity": "sensor.car_battery", "ev_range_entity": "sensor.car_range", "vehicle_plug_entity": "binary_sensor.car_cable"}),
    ("renault", "vehicle", [("sensor.zoe_battery_level", None), ("sensor.zoe_range", "battery_autonomy")],
     {"ev_soc_entity": "sensor.zoe_battery_level", "ev_range_entity": "sensor.zoe_range"}),
    ("home_connect", None, [("select.dw_program", "active_program"), ("binary_sensor.dw_remote", "remote_start"), ("sensor.dw_state", "operation_state")],
     {"actuator": "select", "start_entity": "select.dw_program", "ready_entity": "binary_sensor.dw_remote", "state_entity": "sensor.dw_state",
      "running_states": ["run"]}),
    ("miele", None, [("button.w_start", "start"), ("sensor.w_status", "status")],
     {"actuator": "button", "start_entity": "button.w_start", "running_states": ["in_use"]}),
    ("openevse", None, [("number.evse_rate", "charge_rate"), ("select.evse_override", "override_state")],
     {"current_entity": "number.evse_rate", "enable_entity": "select.evse_override", "enable_on_option": "active", "enable_off_option": "disabled"}),
    ("solaredge_modbus", None, [("number.inv_charge_limit", "charge_limit"), ("select.inv_command", "storage_command_mode")],
     {"setpoint_entity": "number.inv_charge_limit", "direction_entity": "select.inv_command", "mode_option": "remote_control"}),
    ("kostal_plenticore", "solar", [("sensor.x_devices_local_dc_p", None)], {"solar_power_entity": "sensor.x_devices_local_dc_p"}),
])
async def test_new_presets(hass: HomeAssistant, domain, kind, entities, want) -> None:
    entry = _entry(hass, domain)
    dev = _device(hass, entry, "x")
    for ent, key in entities:
        _add(hass, entry, dev, ent, key=key)
    hass.states.async_set("number.inv_charge_limit", "0", {"max": 1_000_000, "unit_of_measurement": "W"})
    out = suggestions(hass, domain, dev, kind)
    assert {k: out.get(k) for k in want} == want
    assert "max_charge_w" not in out  # a megawatt is no limit


async def test_any_other_device(hass: HomeAssistant) -> None:
    """An integration HomeEMS does not know: by what the entities measure and are called."""
    entry = _entry(hass, "unknown_brand")

    def device(name: str, rows) -> str:
        dev = _device(hass, entry, name)
        for row in rows:
            _add(hass, entry, dev, *row)
        return dev

    car = device("car", [("sensor.car_12v_battery", "%", "battery"), ("sensor.car_target_soc", "%", "battery"), ("sensor.car_soc", "%", "battery"),
                         ("sensor.car_odometer", "km", "distance"), ("sensor.car_electric_range", "km", "distance"),
                         ("binary_sensor.car_plug", None, "plug"), ("binary_sensor.car_doors_lock", None, "lock")])
    assert detect(hass, car, "vehicle") == {"ev_soc_entity": "sensor.car_soc", "ev_range_entity": "sensor.car_electric_range",
                                            "vehicle_plug_entity": "binary_sensor.car_plug"}
    pole = device("pole", [("number.pole_min_current", "A"), ("number.pole_charge_current", "A"), ("switch.pole_child_lock",), ("switch.pole_charging",),
                           ("sensor.pole_max_power", "W", "power"), ("sensor.pole_charging_power", "kW", "power"),
                           ("sensor.pole_session_energy", "kWh", "energy"), ("sensor.pole_total_energy", "kWh", "energy"),
                           ("binary_sensor.pole_cloud_connected", None, "connectivity"), ("binary_sensor.pole_cable_connected", None, "connectivity")])
    assert detect(hass, pole, "ev_charger") == {
        "current_entity": "number.pole_charge_current", "enable_entity": "switch.pole_charging", "connected_entity": "binary_sensor.pole_cable_connected",
        "charger_power_entity": "sensor.pole_charging_power", "charger_energy_entity": "sensor.pole_total_energy"}
    inverter = device("inv", [("sensor.inv_grid_power", "W", "power"), ("sensor.inv_pv1_power", "W", "power"), ("sensor.inv_pv_power", "W", "power"),
                              ("sensor.inv_battery_soc", "%", "battery"), ("sensor.inv_battery_power", "W", "power"), ("sensor.inv_battery_soh", "%")])
    assert detect(hass, inverter, "solar") == {"solar_power_entity": "sensor.inv_pv_power"}
    assert detect(hass, inverter, "battery") == {"soc_entity": "sensor.inv_battery_soc", "battery_power_entity": "sensor.inv_battery_power"}
    dryer = device("dryer", [("select.dryer_operation", None, None, None, ["start", "stop"]), ("binary_sensor.dryer_remote_start",),
                             ("sensor.dryer_state", None, "enum", None, ["idle", "running", "end"]), ("sensor.dryer_power", "W", "power")])
    assert detect(hass, dryer, "appliance") == {
        "start_entity": "select.dryer_operation", "actuator": "select", "start_option": "start", "ready_entity": "binary_sensor.dryer_remote_start",
        "ready_states": ["on"], "state_entity": "sensor.dryer_state", "running_states": ["running"], "power_entity": "sensor.dryer_power"}


async def test_the_device_step_fills_the_form(hass: HomeAssistant) -> None:
    hub = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS)
    hub.add_to_hass(hass)
    entry = _entry(hass, "unknown_brand")
    dev = _device(hass, entry, "car")
    _add(hass, entry, dev, "sensor.car_soc", "%", "battery")
    subs = hass.config_entries.subentries
    flow = await subs.async_init((hub.entry_id, "vehicle"), context={"source": "user"})
    assert [str(k) for k in flow["data_schema"].schema] == ["device_id"]
    flow = await subs.async_configure(flow["flow_id"], {"device_id": dev})
    assert flow["step_id"] == "details"
    field = next(k for k in flow["data_schema"].schema if str(k) == "ev_soc_entity")
    assert field.description["suggested_value"] == "sensor.car_soc"


async def test_pause_switch_and_start_by_list(hass: HomeAssistant) -> None:
    calls = []

    async def record(call: ServiceCall) -> None:
        calls.append((call.service, call.data.get("option")))

    for dom, service in (("homeassistant", "turn_on"), ("homeassistant", "turn_off"), ("select", "select_option"), ("number", "set_value")):
        hass.services.async_register(dom, service, record)
    hass.states.async_set("switch.pause", "on")
    hass.states.async_set("number.amps", "6", {"min": 6, "max": 16})
    ch = ChargerAdapter(hass, {"current_entity": "number.amps", "enable_entity": "switch.pause", "enable_invert": True})
    assert ch._enabled_now() is False  # noqa: SLF001 - on: paused
    await ch._set_enabled(True)  # noqa: SLF001
    await ch._switch(False)  # noqa: SLF001
    assert calls == [("turn_off", None), ("turn_on", None)]
    calls.clear()
    await ApplianceAdapter(hass, {"actuator": "select", "start_entity": "select.dw", "start_option": "eco_50"}).async_start()
    assert calls == [("select_option", "eco_50")]
