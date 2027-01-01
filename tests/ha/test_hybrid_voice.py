"""A hybrid heat pump set to gas or electricity, and questions and commands through the voice assistant."""

from __future__ import annotations

from datetime import timedelta
from types import MappingProxyType

import pytest
from homeassistant.config_entries import ConfigSubentry, ConfigSubentryData
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import intent, llm
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.homeems.const import CONF_VEHICLE_OWN_SETTINGS, CONF_VEHICLE_PLUG_ENTITY, DOMAIN
from custom_components.homeems.voice import Say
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


async def test_no_switching_to_and_fro_within_the_interval(hass: HomeAssistant, freezer) -> None:
    h = Pump(hass, freezer, {"hybrid_interval_min": 60})
    await h.start()
    await h.tick(20, 30)
    h.outdoor = -10.0
    h.pump.conf["hybrid_min_outdoor"] = 0.0  # ten minutes later the boiler is the one to use
    await h.tick(40, 30)
    assert h.pump.wanted == "gas" and h.calls == ["Pump"] and h.pump.reason == "waiting_interval"
    await h.tick(70, 30)
    assert h.calls == ["Pump", "Boiler"]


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


async def test_chosen_by_hand_stays_while_the_choice_of_homeems_is_the_same(hass: HomeAssistant, freezer) -> None:
    """Electricity is a little cheaper than gas and stays that: a dearer gas is no reason to undo the choice."""
    h = Pump(hass, freezer)
    await h.start()
    assert h.state == "Pump"
    cost = h.pump.hours[0].cost_electric / h.pump.hours[0].cost_gas
    h.pump.conf["gas_price"] *= cost * 1.02
    await h.tick(20, 10)
    h.state = "Boiler"
    await h.tick(40, 10)
    assert h.pump.reason == "by_hand"
    h.pump.conf["gas_price"] *= 1.2
    await h.tick(60, 10)
    assert h.state == "Boiler" and h.calls == ["Pump"]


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


# ------------------------------------------------------------- which charger, which car
def _charger(i: int, name: str, **more) -> ConfigSubentryData:
    return ConfigSubentryData(subentry_type="ev_charger", title=name, unique_id=None, data={
        **CHARGER, "name": name, "current_entity": f"number.amps_{i}", "charger_power_entity": f"sensor.power_{i}",
        "ev_soc_entity": f"sensor.soc_{i}", "connected_entity": f"binary_sensor.plug_{i}", **more})


async def _chargers(hass: HomeAssistant, *subs: ConfigSubentryData):
    """These chargers, each with a car plugged in."""
    hass.config.language = "nl"
    for name in ("homeassistant", "conversation"):
        assert await async_setup_component(hass, name, {})
    st = hass.states
    st.async_set("sensor.grid_power", "500", {"unit_of_measurement": "W"})
    st.async_set("sensor.prices", "0.35", {"prices": _prices(dt_util.now())})
    for i in range(1, len(subs) + 1):
        st.async_set(f"sensor.power_{i}", "0", {"unit_of_measurement": "W"})
        st.async_set(f"sensor.soc_{i}", "40", {"unit_of_measurement": "%"})
        st.async_set(f"number.amps_{i}", "6", {"min": 0, "max": 32, "step": 1})
        st.async_set(f"binary_sensor.plug_{i}", "on")
    entry = MockConfigEntry(domain=DOMAIN, title="HomeEMS", options={**OPTIONS, "voice": True}, subentries_data=list(subs))
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await _later(hass, 2)
    return entry.runtime_data


async def _later(hass: HomeAssistant, seconds: float) -> None:
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done()


async def _add_cars(hass: HomeAssistant, *names: str):
    """Cars of the first charger that say themselves whether they are plugged in: the last one is."""
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    sid = next(iter(entry.runtime_data.chargers))
    for i, name in enumerate(names):
        hass.states.async_set(f"binary_sensor.car_{i}", "on" if i == len(names) - 1 else "off")
        hass.states.async_set(f"sensor.car_{i}_soc", str(30 + 20 * i), {"unit_of_measurement": "%"})
        hass.config_entries.async_add_subentry(entry, ConfigSubentry(subentry_type="vehicle", title=name, unique_id=None, data=MappingProxyType({
            "name": name, "vehicle_charger": sid, "ev_soc_entity": f"sensor.car_{i}_soc", "ev_capacity_kwh": 60, CONF_VEHICLE_OWN_SETTINGS: True,
            CONF_VEHICLE_PLUG_ENTITY: f"binary_sensor.car_{i}"})))
    await _later(hass, 4)
    return entry.runtime_data


async def _tool(hass: HomeAssistant, kind: str, language: str = "nl", **slots) -> str:
    out = await intent.async_handle(hass, "test", kind, {k: {"value": v} for k, v in slots.items()}, language=language)
    return out.speech["plain"]["speech"]


async def test_a_command_for_a_car_that_is_not_there_changes_nothing(hass: HomeAssistant) -> None:
    await _chargers(hass, _charger(1, "Garage"))
    rt = await _add_cars(hass, "Tesla", "Kona")
    ch = next(iter(rt.chargers.values()))
    assert ch.car.name == "Kona" and ch.connected
    before = (ch.mode, ch.target_soc, ch.paused)
    for text in ("Laad de Tesla nu tot 100 procent", "Laad de Tesla slim", "Stop met laden van Tesla", "Laad de Tesla tot 95 procent"):
        said, _ = await _ask(hass, text)
        assert "Tesla" in said and "niet aan de laadpaal" in said and "Kona" in said, said
        assert (ch.mode, ch.target_soc, ch.paused) == before
    assert "Tesla is not at the charger" in await _tool(hass, "HomeEMSChargeCar", "en", action="charge_now", name="Tesla")
    assert (ch.mode, ch.target_soc, ch.paused) == before
    # the one that is there, by its name, the charger's or none
    await _ask(hass, "Laad de Kona nu tot 90 procent")
    assert ch.mode == "fast" and ch.target_soc == 90
    await _ask(hass, "Laad de Garage slim")
    assert ch.mode == "smart"
    await _ask(hass, "Laad de auto nu")
    assert ch.mode == "fast"


async def test_a_question_about_a_car_that_is_not_there_is_answered_from_that_car(hass: HomeAssistant) -> None:
    await _chargers(hass, _charger(1, "Garage"))
    rt = await _add_cars(hass, "Tesla", "Kona")
    said, _ = await _ask(hass, "Hoe vol is de Tesla?")
    assert said == "Tesla staat niet aan de laadpaal en is 30 procent vol."
    assert "Kona is 50 procent vol" in (await _ask(hass, "Hoe vol is de Kona?"))[0]
    assert await _tool(hass, "HomeEMSGetStatus", "en", subject="car", name="Tesla") == "Tesla is not at the charger and is 30 percent full."
    next(iter(rt.chargers.values())).connected = False
    assert (await _ask(hass, "Hoe vol is de Tesla?"))[0] == "Tesla is niet aangesloten."


async def test_a_command_for_a_car_that_is_away_is_not_for_the_car_that_left(hass: HomeAssistant) -> None:
    """Cars with settings of their own: after unplugging the values at the charger are still those of the last one."""
    await _chargers(hass, _charger(1, "Garage"))
    rt = await _add_cars(hass, "Tesla", "Kona")
    ch = next(iter(rt.chargers.values()))
    hass.states.async_set("binary_sensor.plug_1", "off")
    await _later(hass, 4)
    assert not ch.connected and ch.car.name == "Kona" and ch.values_of == ch.car.subentry_id
    before = ch.values()
    for text in ("Laad de Tesla nu tot 100 procent", "Laad de Tesla op zon", "Laad de Tesla tot 95 procent"):
        assert (await _ask(hass, text))[0] == "Tesla is niet aangesloten. Er is niets veranderd."
        assert ch.values() == before
    said, _ = await _ask(hass, "Laad de Kona tot 90 procent")  # its own values are the ones there
    assert "90 procent" in said and ch.target_soc == 90
    # the charger's own values: for a car without settings of its own, or one that starts with them
    tesla = next(v for v in rt.vehicles.values() if v.name == "Tesla")
    ch.values_of = None
    await _ask(hass, "Laad de Tesla tot 85 procent")
    assert tesla.values is None and ch.target_soc == 85
    tesla.values = ch.values()
    assert "niets veranderd" in (await _ask(hass, "Laad de Tesla tot 70 procent"))[0] and ch.target_soc == 85


async def test_a_command_for_a_named_car_while_it_is_not_known_which_one_is_there(hass: HomeAssistant) -> None:
    await _chargers(hass, _charger(1, "Garage"))
    rt = await _add_cars(hass, "Tesla", "Kona")
    ch = next(iter(rt.chargers.values()))
    ch.car = None
    await _ask(hass, "Laad de Tesla nu")
    assert ch.mode == "fast"


async def test_a_car_that_is_called_car_is_just_the_car(hass: HomeAssistant) -> None:
    await _chargers(hass, _charger(1, "Garage"))
    rt = await _add_cars(hass, "Auto", "Kona")
    ch = next(iter(rt.chargers.values()))
    await _ask(hass, "Laad de auto nu")
    assert ch.car.name == "Kona" and ch.mode == "fast"


@pytest.mark.parametrize("names", [("Laadpaal", "Laadpaal 2"), ("Laadpaal 2", "Laadpaal")])
async def test_a_name_that_starts_with_another_name(hass: HomeAssistant, names) -> None:
    rt = await _chargers(hass, *(_charger(i, n) for i, n in enumerate(names, 1)))
    by_name = {c.name: c for c in rt.chargers.values()}
    said, _ = await _ask(hass, "Laad laadpaal 2 nu tot 95 procent")
    assert said.startswith("Laadpaal 2 laadt nu") and by_name["Laadpaal 2"].mode == "fast" and by_name["Laadpaal"].mode != "fast"
    await _ask(hass, "Laad laadpaal op zon")
    assert by_name["Laadpaal"].mode == "solar" and by_name["Laadpaal 2"].mode == "fast"


async def test_stop_and_go_on_without_a_name(hass: HomeAssistant) -> None:
    rt = await _chargers(hass, _charger(1, "Oprit"), _charger(2, "Garage"))
    drive, garage = rt.chargers.values()
    hass.states.async_set("sensor.power_2", "7000", {"unit_of_measurement": "W"})
    drive.wanted_a = garage.wanted_a = 0.0
    assert "Garage" in (await _ask(hass, "Stop met laden"))[0]
    assert garage.paused and not drive.paused  # the one that charges
    assert "Garage" in (await _ask(hass, "Hervat het laden"))[0]
    assert not garage.paused  # the one that is paused
    hass.states.async_set("sensor.power_2", "0", {"unit_of_measurement": "W"})
    drive.wanted_a, garage.wanted_a = 0.0, 10.0
    await _ask(hass, "Stop met laden")
    assert garage.paused and not drive.paused  # the one that is about to
    drive.paused, garage.paused, garage.wanted_a = True, False, 0.0
    assert "Garage" in (await _ask(hass, "Stop met laden"))[0]
    assert garage.paused  # nothing charges yet: the one that is not paused already
    drive.paused, garage.paused, drive.mode = False, False, "off"
    await _ask(hass, "Stop met laden")
    assert garage.paused and not drive.paused  # nor the one that is off


async def test_a_name_nobody_has_with_more_than_one_charger(hass: HomeAssistant) -> None:
    rt = await _chargers(hass, _charger(1, "Oprit"), _charger(2, "Garage"))
    drive, garage = rt.chargers.values()
    before = [(c.mode, c.paused) for c in (drive, garage)]
    said = await _tool(hass, "HomeEMSChargeCar", action="charge_now", name="carport")
    assert "carport" in said and "Oprit" in said and "Garage" in said
    assert "carport" in await _tool(hass, "HomeEMSGetStatus", "en", subject="car", name="carport")
    assert [(c.mode, c.paused) for c in (drive, garage)] == before
    # words that name nothing in particular are no name; another subject has names of its own
    assert "Oprit" in await _tool(hass, "HomeEMSChargeCar", action="charge_now", name="mijn auto")
    assert drive.mode == "fast"
    assert "carport" not in await _tool(hass, "HomeEMSGetStatus", subject="price", name="carport")


async def test_a_name_nobody_has_with_one_charger_is_that_charger(hass: HomeAssistant) -> None:
    entry = await _home(hass)
    ch = next(iter(entry.runtime_data.chargers.values()))
    assert "Garage" in await _tool(hass, "HomeEMSChargeCar", action="charge_now", name="BMW")
    assert ch.mode == "fast"


async def test_the_answer_tells_what_will_not_happen(hass: HomeAssistant) -> None:
    rt = await _chargers(hass, _charger(1, "Garage", ev_hard_limit=80))
    ch = next(iter(rt.chargers.values()))
    said, _ = await _ask(hass, "Laad de auto nu tot 100 procent")
    assert ch.hard_limit == 80 and "Maar niet verder dan de laadgrens van 80 procent" in said
    assert "not above the charge limit of 80 percent" in await _tool(hass, "HomeEMSChargeCar", "en", action="set_target", target_percent=90)
    assert "laadgrens" not in (await _ask(hass, "Laad de auto nu tot 80 procent"))[0]
    assert "limit" not in await _tool(hass, "HomeEMSChargeCar", "en", action="pause", target_percent=90)  # no goal in that answer
    rt.update_charger(ch.subentry_id, mode="off")
    assert (await _ask(hass, "Hervat het laden"))[0] == "Het laden bij Garage staat uit."
    assert ch.mode == "off"


async def test_an_amount_that_rounds_to_nothing_has_no_minus(hass: HomeAssistant) -> None:
    say = Say((await _home(hass)).runtime_data, "nl")
    assert [say.money(x) for x in (-0.004, -0.0, 0.0, -0.4)] == ["0 EUR", "0 EUR", "0 EUR", "-0,40 EUR"]
    assert say.money(-0.0001, 3) == "0 EUR"
