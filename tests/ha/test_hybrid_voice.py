"""A hybrid heat pump set to gas or electricity, and questions and commands through the voice assistant."""

from __future__ import annotations

from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import intent, llm
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.homeems.const import DOMAIN
from test_init import OPTIONS, _entity, _prices

PUMP = {"kind": "hybrid", "name": "Heat pump", "control_entity": "select.source", "hybrid_electric_option": "Pump",
        "hybrid_gas_option": "Boiler", "gas_price": 1.30, "hybrid_interval_min": 5}


class Pump:
    def __init__(self, hass, freezer, conf=None, state="Auto") -> None:
        self.hass, self.freezer, self.conf, self.state = hass, freezer, {**PUMP, **(conf or {})}, state
        self.outdoor, self.calls, self.scale = 7.0, [], 1.0
        freezer.move_to("2026-12-07 09:30:00+00:00")

    def show(self) -> None:
        st = self.hass.states
        st.async_set("sensor.grid_power", "500", {"unit_of_measurement": "W"})
        st.async_set("sensor.prices", "0.35", {"prices": [{**p, "total_price_eur_kwh": p["total_price_eur_kwh"] * self.scale} for p in _prices(dt_util.now())]})
        st.async_set("sensor.outdoor", str(self.outdoor), {"unit_of_measurement": "°C"})
        st.async_set(self.conf["control_entity"], self.state, {"options": ["Auto", "Pump", "Boiler"]})

    async def start(self, active=True):
        async def act(call) -> None:
            self.state = call.data.get("option") or ("on" if call.service == "turn_on" else "off")
            self.calls.append(self.state)
            self.show()

        self.entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={**OPTIONS, "outdoor_temperature_entity": "sensor.outdoor"},
                                     subentries_data=[ConfigSubentryData(subentry_type="appliance", title="Heat pump", data=self.conf, unique_id=None)])
        self.entry.add_to_hass(self.hass)
        self.show()
        assert await self.hass.config_entries.async_setup(self.entry.entry_id)
        await self.hass.async_block_till_done()
        for domain, service in (("select", "select_option"), ("homeassistant", "turn_on"), ("homeassistant", "turn_off")):
            self.hass.services.async_register(domain, service, act)
        await self.tick(3)
        if active:
            await self.rt.async_set_active(True)
            await self.tick(3)
        return self.rt

    @property
    def rt(self):
        return self.entry.runtime_data

    @property
    def pump(self):
        return next(iter(self.rt.hybrids.values()))

    async def tick(self, n=1, s=1.0) -> None:
        for _ in range(n):
            self.freezer.tick(timedelta(seconds=s))
            self.show()
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done()


async def test_the_cheapest_source_and_its_own_back(hass: HomeAssistant, freezer) -> None:
    h = Pump(hass, freezer)
    rt = await h.start(active=False)
    assert h.calls == [] and h.pump.wanted == "electricity" and h.pump.source() is None  # shown only
    await rt.async_set_active(True)
    await h.tick(3)
    assert h.state == "Pump" and h.pump.found == "Auto"
    state = hass.states.get(_entity(hass, "hybrid_source"))
    assert state.state == "electricity" and state.attributes["cop"] == 4.5 and state.attributes["hours"]
    h.outdoor, h.scale = -10.0, 6.0  # cold and dear
    await h.tick(1)
    await rt.async_plan()
    await h.tick(20, 30)
    assert h.state == "Boiler" and h.calls == ["Pump", "Boiler"]
    await rt.async_set_active(False)
    assert h.state == "Auto" and h.pump.found is None


async def test_too_cold_is_gas_and_a_switch(hass: HomeAssistant, freezer) -> None:
    h = Pump(hass, freezer, {"control_entity": "switch.source", "hybrid_min_outdoor": 2.0}, state="on")
    h.outdoor = -1.0
    await h.start()
    assert h.state == "off" and h.pump.reason == "too_cold" and h.pump.source() == "gas"
    await hass.services.async_call("switch", "turn_off", {"entity_id": _entity(hass, "load_control")}, blocking=True)
    await h.tick(10, 10)
    assert h.state == "on"


async def test_chosen_by_hand_is_left_alone(hass: HomeAssistant, freezer) -> None:
    h = Pump(hass, freezer)
    await h.start()
    await h.tick(20, 10)
    h.state = "Auto"
    await h.tick(40, 10)
    assert h.state == "Auto" and h.pump.reason == "by_hand" and h.calls == ["Pump"]
    h.outdoor = -10.0
    h.pump.conf["hybrid_min_outdoor"] = 0.0  # now HomeEMS would choose another one
    await h.tick(20, 10)
    assert h.state == "Boiler"


async def test_the_source_stays_over_a_reload(hass: HomeAssistant, freezer) -> None:
    h = Pump(hass, freezer)
    rt = await h.start()
    kept = rt._data()["hybrids"][h.pump.subentry_id]
    assert kept["found"] == "Auto" and kept["set"] == "electricity"
    assert await hass.config_entries.async_unload(h.entry.entry_id)
    assert h.state == "Pump"  # a reload starts again at once; removing it gives it back
    await hass.config_entries.async_remove(h.entry.entry_id)
    await hass.async_block_till_done()
    assert h.state == "Auto"


async def test_the_form_of_the_pump(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options=OPTIONS)
    entry.add_to_hass(hass)
    hass.states.async_set("select.source", "Auto", {"options": ["Auto", "Pump", "Boiler"]})
    subs = hass.config_entries.subentries
    flow = await subs.async_init((entry.entry_id, "appliance"), context={"source": "user"})
    form = await subs.async_configure(flow["flow_id"], {"kind": "hybrid"})
    rest = {"gas": {}, "heat_pump": {}, "advanced": {}}
    out = await subs.async_configure(form["flow_id"], {"control_entity": "select.source", "hybrid_electric_option": "Pump", **rest})
    assert out["errors"] == {"hybrid_gas_option": "hybrid_options_required"}
    out = await subs.async_configure(form["flow_id"], {
        "control_entity": "select.source", "hybrid_electric_option": "Pump", "hybrid_gas_option": "Ketel", **rest})
    assert out["errors"] == {"hybrid_gas_option": "hybrid_unknown_option"}
    out = await subs.async_configure(form["flow_id"], {
        "control_entity": "select.source", "hybrid_electric_option": "Pump", "hybrid_gas_option": "Boiler", **rest, "gas": {"gas_price": 1.4}})
    assert out["type"] == "create_entry"
    data = next(iter(entry.subentries.values())).data
    assert data["gas_price"] == 1.4 and data["cop_mild"] == 4.5


# ------------------------------------------------------------- the voice assistant
CHARGER = {"name": "Garage", "current_entity": "number.amps", "charger_power_entity": "sensor.car_power", "min_current_a": 6,
           "max_current_a": 16, "ev_soc_entity": "sensor.car_soc", "ev_capacity_kwh": 60, "connected_entity": "binary_sensor.plug"}


async def _home(hass: HomeAssistant, language="nl", voice=True):
    hass.config.language = language
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    st = hass.states
    st.async_set("sensor.grid_power", "500", {"unit_of_measurement": "W"})
    st.async_set("sensor.prices", "0.35", {"prices": _prices(dt_util.now())})
    st.async_set("sensor.car_power", "0", {"unit_of_measurement": "W"})
    st.async_set("sensor.car_soc", "50", {"unit_of_measurement": "%"})
    st.async_set("number.amps", "6", {"min": 0, "max": 32, "step": 1})
    st.async_set("binary_sensor.plug", "on")
    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={**OPTIONS, "voice": voice}, subentries_data=[
        ConfigSubentryData(subentry_type="ev_charger", title="Garage", data=CHARGER, unique_id=None),
        ConfigSubentryData(subentry_type="appliance", title="Vaatwasser", unique_id=None,
                           data={"kind": "program", "name": "Vaatwasser", "actuator": "none", "duration_min": 60, "energy_kwh": 1})])
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done()
    return entry


async def _ask(hass, text, language="nl", user_id=None):
    from homeassistant.components.conversation import async_converse

    result = await async_converse(hass, text, None, Context(user_id=user_id), language=language)
    return result.response.speech["plain"]["speech"], result.response.response_type


async def test_questions_and_commands_in_dutch(hass: HomeAssistant) -> None:
    entry = await _home(hass)
    rt = entry.runtime_data
    ch = next(iter(rt.chargers.values()))
    assert "50 procent" in (await _ask(hass, "Wanneer is de auto vol?"))[0]
    for question, word in (("Hoe vol is mijn auto?", "50 procent"), ("Wat kost de stroom nu?", "Stroom kost nu"),
                           ("Wanneer is stroom het goedkoopst?", "goedkoopst"), ("Hoeveel stroom verbruiken we?", "van het net"),
                           ("Wanneer start de vaatwasser?", "niet gepland"), ("Hoe laat gaat de vaatwasser aan?", "niet gepland")):
        said, kind = await _ask(hass, question)
        assert word in said and kind != intent.IntentResponseType.ERROR, (question, said)
    assert "80 procent" in (await _ask(hass, "Laad nu tot 80%"))[0]
    assert ch.mode == "fast" and ch.target_soc == 80 and ch.target_unit == "percent" and ch.goal_source == "fixed"
    await _ask(hass, "Laad de auto tot negentig procent")
    assert ch.target_soc == 90 and ch.mode == "fast"
    await _ask(hass, "Laad de auto slim")
    assert ch.mode == "smart"
    await _ask(hass, "Laad mijn auto alleen op zon")
    assert ch.mode == "solar"
    await _ask(hass, "Stop met laden")
    assert ch.paused
    await _ask(hass, "Hervat het laden van Garage")
    assert not ch.paused and ch.mode == "solar"
    await _ask(hass, "Laad de auto tot morgen")
    assert ch.target_soc == 90


async def test_in_english_and_nothing_left_after_the_unload(hass: HomeAssistant) -> None:
    entry = await _home(hass, "en")
    ch = next(iter(entry.runtime_data.chargers.values()))
    assert "50 percent" in (await _ask(hass, "When is the car full?", "en"))[0]
    assert "70 percent" in (await _ask(hass, "Charge the car to seventy percent", "en"))[0]
    assert ch.target_soc == 70
    await _ask(hass, "pause charging", "en")
    assert ch.paused
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert (await _ask(hass, "When is the car full?", "en"))[1] == intent.IntentResponseType.ERROR
    assert not [h for h in intent.async_get(hass) if h.intent_type.startswith("HomeEMS")]


async def test_off_by_default(hass: HomeAssistant) -> None:
    await _home(hass, voice=False)
    assert (await _ask(hass, "Wanneer is de auto vol?"))[1] == intent.IntentResponseType.ERROR
    assert not [h for h in intent.async_get(hass) if h.intent_type.startswith("HomeEMS")]


async def test_who_may_not_use_the_charger_may_not_say_it(hass: HomeAssistant, hass_read_only_user) -> None:
    entry = await _home(hass)
    ch = next(iter(entry.runtime_data.chargers.values()))
    said, _ = await _ask(hass, "stop met laden", user_id=hass_read_only_user.id)
    assert "mag" in said and not ch.paused


async def test_an_ai_model_gets_it_as_tools(hass: HomeAssistant) -> None:
    entry = await _home(hass)
    ch = next(iter(entry.runtime_data.chargers.values()))
    ctx = llm.LLMContext(platform="test", context=Context(), language="nl", assistant="conversation", device_id=None)
    api = await llm.async_get_api(hass, "assist", ctx)
    assert {"homeems__HomeEMSGetStatus", "homeems__HomeEMSChargeCar"} <= {t.name for t in api.tools}
    out = await intent.async_handle(hass, "test", "HomeEMSChargeCar", {
        "action": {"value": "charge_now"}, "target_percent": {"value": 85}}, language="en")
    assert ch.target_soc == 85 and ch.mode == "fast" and "85 percent" in out.speech["plain"]["speech"]
    out = await intent.async_handle(hass, "test", "HomeEMSGetStatus", {"subject": {"value": "car"}}, language="nl")
    assert "50 procent" in out.speech["plain"]["speech"]
    for subject in ("battery", "solar", "price", "usage", "savings", "appliances"):
        out = await intent.async_handle(hass, "test", "HomeEMSGetStatus", {"subject": {"value": subject}}, language="nl")
        assert out.speech["plain"]["speech"]
    with pytest.raises(intent.IntentError):
        await intent.async_handle(hass, "test", "HomeEMSChargeCar", {"action": {"value": "explode"}}, language="en")
