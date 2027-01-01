"""The price sensor drops out, or never had prices: what is known keeps counting, and a car is still charged in time."""

from __future__ import annotations

from datetime import timedelta
import time
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

import custom_components.homeems.parts.planning as planning
from custom_components.homeems.adapters import price_source
from custom_components.homeems.adapters.sources import build_tariff
from custom_components.homeems.const import DOMAIN
from custom_components.homeems.core.tariff import DynamicTariff
from test_init import BATTERY, CHARGER, _prices
from test_review_control import _make, _on, _sub

W = {"unit_of_measurement": "W"}


class Home:
    """A charger that does what it is told, with its meter; the price sensor there or not."""

    def __init__(self, hass, freezer) -> None:
        self.hass, self.freezer, self.gone, self.kwh = hass, freezer, False, 1000.0
        self.amps: list[float] = []

    async def start(self, *subs, **options):
        e = await _make(self.hass, self.freezer, [_sub("ev_charger", "Driveway", CHARGER), *subs])
        self.rt = e.runtime_data
        self.rt.conf.update(options)
        self.ch = next(iter(self.rt.chargers.values()))
        async_mock_service(self.hass, "number", "set_value")
        await _on(self.hass)
        return self.rt, self.ch

    async def run(self, seconds: float, step: float = 30) -> None:
        for _ in range(round(seconds / step)):
            self.freezer.tick(timedelta(seconds=step))
            power = self.ch.current_a * 230
            self.kwh += power * step / 3_600_000
            for ent, value, attrs in (
                ("sensor.grid_power", 500 + power, {**W, "device_class": "power"}),
                ("sensor.charger_power", power, W), ("sensor.charger_energy", self.kwh, {"unit_of_measurement": "kWh"}),
                ("number.charger_current", self.ch.current_a, {"min": 0, "max": 16}),
            ):
                self.hass.states.async_set(ent, str(value), attrs)
            now = dt_util.now()
            if self.gone:
                self.hass.states.async_set("sensor.prices", "unavailable")
            else:
                self.hass.states.async_set("sensor.prices", "0.35", {"unit_of_measurement": "EUR/kWh", "prices": _prices(now)})
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done()
            self.amps.append(self.ch.current_a)


def _leave(ch, hours: float) -> None:
    ch.departure = (dt_util.now() + timedelta(hours=hours)).time().replace(microsecond=0)
    ch.last_deadline = None


async def test_known_prices_count_until_they_are_past_when_the_sensor_goes_away(hass, freezer) -> None:
    home = Home(hass, freezer)
    rt, _ch = await home.start(_sub("battery", "Battery", BATTERY))
    await home.run(120)
    known = rt.tariff.horizon_end(time.time())
    home.gone = True
    await home.run(1200)
    assert rt.plan.valid and rt.plan_error is None and rt.plan.created > time.time() - 900
    assert rt.import_price == pytest.approx(0.35) and rt.price_quality == "known"
    assert rt.tariff.horizon_end(time.time()) == known
    freezer.move_to(dt_util.utc_from_timestamp(known + 60))
    await home.run(600, step=60)
    assert rt.import_price is None and rt.plan_error == "no_prices"


async def test_a_planned_quarter_goes_on_while_the_price_sensor_is_away(hass, freezer) -> None:
    home = Home(hass, freezer)
    rt, ch = await home.start()
    rt.update_charger(ch.subentry_id, mode="smart", manual_soc=10, target_soc=100)
    _leave(ch, 3)
    await home.run(900)
    assert ch.reason == "planned" and ch.current_a >= 6
    home.gone, home.amps = True, []
    await home.run(3600)
    assert min(home.amps) >= 6 and ch.reason == "planned"


async def test_a_valid_plan_is_followed_on_when_a_new_one_finds_no_prices(hass, freezer) -> None:
    """Prices of the day ahead do not change: the quarters of the car stay. The battery's part, made for a state of
    charge of long ago, is not followed for more than some hours."""
    home = Home(hass, freezer)
    rt, ch = await home.start(_sub("battery", "Battery", BATTERY))
    rt.update_charger(ch.subentry_id, mode="smart", manual_soc=60, target_soc=80)
    await home.run(300)
    planned, plan = list(ch.plan_power), rt.plan
    assert plan.valid and planned and planned[0][0] > time.time() + 6 * 3600  # in the cheap night
    with patch.object(planning, "build_tariff", return_value=DynamicTariff()):
        await home.run(1200)
        assert rt.plan is plan and rt.plan_error == "no_prices" and ch.plan_power == planned
        await home.run(6 * 3600, step=300)
        assert rt.plan.valid and rt.plan.battery is None and ch.plan_power == planned
        freezer.move_to(dt_util.utc_from_timestamp(planned[0][0] + 5))
        await home.run(900)
        assert ch.reason == "planned" and ch.current_a >= 6
        freezer.move_to(dt_util.utc_from_timestamp(plan.slots[-1].end + 60))
        await home.run(600, step=60)
        assert not rt.plan.valid and not ch.plan_power  # it says nothing about now any more


async def test_a_smart_car_without_prices_charges_just_in_time(hass, freezer) -> None:
    home = Home(hass, freezer)
    home.gone = True
    rt, ch = await home.start()
    rt._prices_kept.clear()  # never read
    rt.update_charger(ch.subentry_id, mode="smart", manual_soc=70, target_soc=80)
    _leave(ch, 6)
    leaves = time.time() + 6 * 3600
    need_h = ch.energy_needed_kwh() / (16 * 0.23)
    await home.run((6 - need_h * 1.05 - 0.25) * 3600 - 900, step=60)
    assert max(home.amps) == 0 and ch.reason == "waiting_for_cheap_slot"
    home.amps = []
    await home.run(leaves - time.time(), step=60)
    on = [k for k, a in enumerate(home.amps) if a >= 6]
    assert on and ch.reason == "target_reached" and not ch.overdue
    assert on == list(range(on[0], on[-1] + 1))  # one go, not off and on with every new plan
    assert ("homeems", f"{rt.entry.entry_id}_no_prices") in ir.async_get(hass).issues


async def test_a_car_still_here_after_its_departure_charges_on_without_prices(hass, freezer) -> None:
    home = Home(hass, freezer)
    home.gone = True
    rt, ch = await home.start()
    rt._prices_kept.clear()
    rt.update_charger(ch.subentry_id, mode="smart", manual_soc=20, target_soc=80)
    _leave(ch, 0.5)
    await home.run(3600)
    assert ch.overdue and ch.reason == "no_plan" and ch.current_a >= 6


async def test_a_price_limit_still_stops_the_grid_when_the_price_is_not_known(hass, freezer) -> None:
    home = Home(hass, freezer)
    home.gone = True
    rt, ch = await home.start()
    rt._prices_kept.clear()
    rt.update_charger(ch.subentry_id, mode="smart", manual_soc=20, target_soc=80, price_cap=0.30)
    _leave(ch, 0.5)
    await home.run(1800)
    assert ch.reason == "price_above_cap" and max(home.amps) == 0


async def test_the_notice_of_missing_prices_waits_a_while_and_goes_away(hass, freezer) -> None:
    home = Home(hass, freezer)
    rt, _ch = await home.start()
    key = (DOMAIN, f"{rt.entry.entry_id}_no_prices")
    with patch.object(planning, "build_tariff", return_value=DynamicTariff()):
        rt.request_replan()
        await home.run(600)
        assert rt.plan_error == "no_prices" and key not in ir.async_get(hass).issues  # a hiccup is no news
        await home.run(3600, step=60)
        assert key in ir.async_get(hass).issues
    rt.request_replan()
    await home.run(400)
    assert rt.plan_error is None and key not in ir.async_get(hass).issues


async def test_the_quarters_of_a_plan_kept_are_not_for_the_next_car(hass, freezer) -> None:
    """Another car came meanwhile, or another mode was chosen: the plan kept says nothing about that."""
    home = Home(hass, freezer)
    rt, ch = await home.start()
    rt.update_charger(ch.subentry_id, mode="smart", manual_soc=60, target_soc=80)
    await home.run(300)
    assert ch.plan_power
    given = []
    ch.v2x = SimpleNamespace(apply_plan=lambda slots, plan: given.append((slots, plan)), spec=lambda: None)
    with patch.object(planning, "build_tariff", return_value=DynamicTariff()):
        await rt.async_plan()
        assert rt.plan.valid and ch.plan_power and not given
        ch.session_start = time.time()
        await rt.async_plan()
    ch.v2x = None
    assert rt.plan.valid and rt.plan_error == "no_prices" and not ch.plan_power
    assert given == [([], None)]  # nor does it give power by the plan of the car before


async def test_the_export_price_next_to_a_price_integration_is_kept_too(hass, freezer) -> None:
    now = time.time()
    hour = now // 3600 * 3600
    got = price_source.Prices(imp=[(hour + k * 3600, hour + (k + 1) * 3600, 0.30) for k in range(12)])
    conf = {"tariff_type": "integration", "price_source": "tibber:x", "export_mode": "entity", "export_entities": ["sensor.feed_in"]}
    rows = [{"start": dt_util.utc_from_timestamp(a).isoformat(), "end": dt_util.utc_from_timestamp(b).isoformat(), "value": 0.07}
            for a, b, _v in got.imp]
    kept: dict = {}
    with patch.object(price_source, "cached", return_value=got):
        hass.states.async_set("sensor.feed_in", "0.07", {"prices": rows})
        assert build_tariff(hass, conf, now, kept=kept).prices(now + 7200)[1] == pytest.approx(0.07)
        hass.states.async_set("sensor.feed_in", "unavailable")
        tariff = build_tariff(hass, conf, now + 60, kept=kept)
        assert tariff.export_known(now + 7200) and tariff.prices(now + 7200)[1] == pytest.approx(0.07)
        assert not build_tariff(hass, conf, now + 60).export_known(now + 7200)
