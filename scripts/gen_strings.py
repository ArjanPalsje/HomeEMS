"""Generate strings.json and translations/{en,nl}.json for HomeEMS.

Run from the repository root:  python scripts/gen_strings.py
Both languages are built from one table, so they always have the same keys.
"""

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent / "custom_components" / "homeems"

# key: (en label, nl label, en description, nl description)
F = {
    "name": ("Name", "Naam", None, None),
    "phases": ("Grid phases", "Fasen aansluiting", None, None),
    "fuse_a": ("Main fuse per phase", "Hoofdzekering per fase", None, None),
    "voltage": ("Nominal voltage", "Nominale spanning", None, None),
    "safety_margin_a": ("Safety margin", "Veiligheidsmarge", "Kept free below the main fuse.", "Wordt vrijgehouden onder de hoofdzekering."),
    "export_limit_w": ("Export limit", "Terugleverlimiet", "Leave empty when there is no limit.", "Leeg laten als er geen limiet is."),
    "grid_power_entity": ("Grid power (accurate meter)", "Netvermogen (geijkte meter)", "Calibrated meter such as the P1 / smart meter. Positive = import.", "Geijkte meter, zoals de P1-meter. Positief = afname."),
    "grid_power_invert": ("Invert grid power sign", "Teken netvermogen omdraaien", "Enable when the meter reports export as positive.", "Aanzetten als de meter teruglevering positief meldt."),
    "grid_delay_s": ("Delay of the accurate meter", "Vertraging geijkte meter", "Time between a real change and the meter reporting it.", "Tijd tussen een echte verandering en de melding van de meter."),
    "grid_max_age_s": ("Maximum age of a reading", "Maximale leeftijd meting", "Older readings are stale: batteries and chargers go to a safe state.", "Oudere metingen gelden als verouderd: accu en laadpalen gaan naar een veilige stand."),
    "grid_fast_power_entity": ("Grid power (fast meter)", "Netvermogen (snelle meter)", "Optional meter on the same connection that updates quickly (e.g. 10×/s). Used to detect changes; the accurate meter stays the reference.", "Optionele meter op dezelfde aansluiting die snel bijwerkt (bijv. 10×/s). Wordt gebruikt om veranderingen te zien; de geijkte meter blijft de referentie."),
    "grid_fast_delay_s": ("Delay of the fast meter", "Vertraging snelle meter", None, None),
    "phase_current_entities": ("Phase currents (accurate)", "Fasestromen (geijkt)", "One sensor per phase, in phase order.", "Eén sensor per fase, in volgorde van de fasen."),
    "phase_current_fast_entities": ("Phase currents (fast)", "Fasestromen (snel)", "Same order as the accurate phase currents.", "Zelfde volgorde als de geijkte fasestromen."),
    "voltage_entity": ("Voltage sensor", "Spanningssensor", None, None),
    "tariff_type": ("Tariff type", "Soort tarief", None, None),
    "price_entities": ("Price sensors", "Prijssensoren", "Sensors with the price forecast in their attributes (Nord Pool, ENTSO-e, energy suppliers, …). Several sensors are merged, e.g. today and tomorrow.", "Sensoren met de prijsverwachting in hun attributen (Nord Pool, ENTSO-e, energieleveranciers, …). Meerdere sensoren worden samengevoegd, bijv. vandaag en morgen."),
    "price_entity": ("Price sensor", "Prijssensor", None, None),
    "price_attribute": ("Attribute with today's prices", "Attribuut met prijzen van vandaag", "A list of 24 or 96 prices (hour / quarter), or a list with times. Leave empty to detect lists with times automatically.", "Een lijst met 24 of 96 prijzen (uur / kwartier), of een lijst met tijden. Leeg laten om lijsten met tijden automatisch te vinden."),
    "price_tomorrow_entity": ("Sensor with tomorrow's prices", "Sensor met prijzen van morgen", "Only needed when tomorrow's prices are on another sensor.", "Alleen nodig als de prijzen van morgen op een andere sensor staan."),
    "price_tomorrow_attribute": ("Attribute with tomorrow's prices", "Attribuut met prijzen van morgen", "E.g. 'tomorrow'. Leave empty when there is no separate list for tomorrow.", "Bijv. 'tomorrow'. Leeg laten als er geen aparte lijst voor morgen is."),
    "price_forecast": ("Prices for the coming hours", "Prijzen voor de komende uren", None, None),
    "price_history_days": ("Learn from the last", "Leren van de laatste", "Days of price history used for the expected daily pattern.", "Dagen prijshistorie voor het verwachte dagpatroon."),
    "export_below_import": ("Below the import price, per kWh", "Onder de afnameprijs, per kWh", "E.g. 0.02 when you get 2 ct/kWh less for export than you pay for import.", "Bijv. 0,02 als je voor teruglevering 2 ct/kWh minder krijgt dan je voor afname betaalt."),
    "price_value_key": ("Price field", "Prijsveld", "Field within each forecast item. Leave empty for automatic detection.", "Veld binnen elk item van de verwachting. Leeg laten voor automatische herkenning."),
    "price_scale": ("Price scale factor", "Schaalfactor prijs", "E.g. 0.001 for prices per MWh, 0.01 for cents.", "Bijv. 0,001 voor prijzen per MWh, 0,01 voor centen."),
    "price_all_in": ("Prices are all-in", "Prijzen zijn all-in", "On: the sensor already includes tax, VAT and markup.", "Aan: de sensor bevat al belasting, btw en opslag."),
    "markup_pct": ("Markup (percent)", "Opslag (procent)", None, None),
    "markup_fixed": ("Markup per kWh", "Opslag per kWh", None, None),
    "energy_tax": ("Energy tax per kWh", "Energiebelasting per kWh", None, None),
    "vat_pct": ("VAT", "Btw", None, None),
    "export_mode": ("Export compensation", "Terugleververgoeding", None, None),
    "export_entities": ("Export price sensors", "Sensoren terugleverprijs", None, None),
    "export_value_key": ("Export price field", "Veld terugleverprijs", None, None),
    "market_value_key": ("Market price field", "Veld marktprijs", None, None),
    "export_fixed_price": ("Export price per kWh", "Terugleverprijs per kWh", "Used when the export compensation is fixed.", "Gebruikt bij een vaste terugleververgoeding."),
    "export_adjust": ("Export adjustment per kWh", "Correctie teruglevering per kWh", "Added to the export price (negative for a feed-in cost).", "Opgeteld bij de terugleverprijs (negatief voor terugleverkosten)."),
    "export_include_vat": ("Add VAT to export price", "Btw over terugleverprijs", None, None),
    "export_floor_zero": ("Never below zero", "Nooit onder nul", None, None),
    "fixed_normal_price": ("Price per kWh (normal)", "Prijs per kWh (normaal)", None, None),
    "fixed_dual": ("Dual rate", "Dubbel tarief", "Normal and low rate.", "Normaal- en daltarief."),
    "fixed_low_price": ("Price per kWh (low)", "Prijs per kWh (dal)", None, None),
    "low_start": ("Low rate starts", "Daltarief begint", None, None),
    "low_end": ("Low rate ends", "Daltarief eindigt", None, None),
    "weekend_low": ("Low rate all weekend", "Hele weekend daltarief", None, None),
    "net_metering": ("Net metering", "Salderen", "Exported energy offsets imported energy at the import price.", "Teruggeleverde energie wordt verrekend tegen de afnameprijs."),
    "net_metering_end": ("Net metering ends on", "Salderen stopt op", "From this date the export compensation applies.", "Vanaf deze datum geldt de terugleververgoeding."),
    "house_source": ("House consumption", "Huisverbruik", None, None),
    "house_entity": ("House consumption sensor", "Sensor huisverbruik", None, None),
    "house_exclude_planned": ("Exclude planned devices", "Geplande apparaten uitsluiten", "Subtract EV chargers and planned appliances from the history, so they are not counted twice.", "EV-laadpalen en geplande apparaten van de historie aftrekken, zodat ze niet dubbel tellen."),
    "history_days": ("History", "Historie", None, None),
    "weekday_weight": ("Weight of same weekday", "Gewicht zelfde weekdag", None, None),
    "recent_weight": ("Weight of recent days", "Gewicht recente dagen", None, None),
    "extra_pct": ("Extra margin", "Extra marge", None, None),
    "fallback_w": ("Fallback consumption", "Standaardverbruik", "Used when there is no history.", "Gebruikt als er geen historie is."),
    "solar_power_entity": ("Solar power", "Zonnevermogen", None, None),
    "solar_forecast_entries": ("Solar forecast integrations", "Integraties zonnevoorspelling", "Integrations that provide a forecast to the Energy dashboard.", "Integraties die een voorspelling aan het Energie-dashboard leveren."),
    "solar_forecast_entities": ("Solar forecast sensors", "Sensoren zonnevoorspelling", "Sensors with a forecast in their attributes (e.g. Solcast).", "Sensoren met een voorspelling in hun attributen (bijv. Solcast)."),
    "solar_combine": ("Combine sources", "Bronnen combineren", None, None),
    "solar_scale": ("Solar correction factor", "Correctiefactor zon", None, None),
    "control_interval_s": ("Control interval", "Regelinterval", None, None),
    "plan_interval_s": ("Planning interval", "Planningsinterval", None, None),
    "slot_minutes": ("Planning slot", "Planningsblok", None, None),
    "horizon_h": ("Planning horizon", "Planningshorizon", None, None),
    "pi_kp": ("Proportional gain (Kp)", "Proportionele versterking (Kp)", None, None),
    "pi_ki": ("Integral gain (Ki)", "Integrerende versterking (Ki)", None, None),
    "pi_max_step_w_per_s": ("Maximum change", "Maximale verandering", None, None),
    "pi_target_w": ("Grid target", "Doel netvermogen", "Usually 0 W.", "Meestal 0 W."),
    "pi_deadband_w": ("Deadband", "Dode zone", None, None),
    "settle_s": ("Settle time", "Insteltijd", "After a change, wait this long before correcting again.", "Na een wijziging zo lang wachten voor een nieuwe correctie."),
    "economic_gate": ("Only discharge when profitable", "Alleen ontladen als het loont", "Compare the current price with the cost of the stored energy.", "Vergelijk de huidige prijs met de kosten van de opgeslagen energie."),
    "terminal_factor": ("Value of energy left at the end", "Waarde resterende energie", "Fraction of the average price that energy still in the battery is worth at the end of the horizon.", "Deel van de gemiddelde prijs dat de energie aan het eind van de horizon nog waard is."),
    "preset": ("Device type", "Soort apparaat", "Known integrations fill in the entities for you.", "Bij bekende integraties worden de entiteiten automatisch ingevuld."),
    "device_id": ("Device", "Apparaat", None, None),
    "soc_entity": ("State of charge", "Laadtoestand (SOC)", "Sensor with the battery's state of charge in %.", "Sensor met de laadtoestand van de accu in %."),
    "capacity_kwh": ("Usable capacity", "Bruikbare capaciteit", "Energy between empty and full. Not needed when you choose a capacity sensor.", "Energie tussen leeg en vol. Niet nodig als je een capaciteitssensor kiest."),
    "capacity_entity": ("Capacity from a sensor", "Capaciteit uit sensor", "When set, this sensor is used instead of the fixed capacity.", "Als je deze kiest, wordt deze sensor gebruikt in plaats van de vaste capaciteit."),
    "min_soc": ("Lowest state of charge", "Laagste laadtoestand", "HomeEMS never discharges below this.", "HomeEMS ontlaadt de accu nooit verder dan dit."),
    "min_soc_entity": ("Lowest state of charge from the battery", "Laagste laadtoestand uit de accu", "Optional: follow the discharge limit set in the battery itself. Overrides the value above.", "Optioneel: volg de ontlaadgrens die in de accu zelf staat. Gaat boven de waarde hierboven."),
    "max_soc": ("Highest state of charge", "Hoogste laadtoestand", "HomeEMS never charges above this.", "HomeEMS laadt de accu nooit verder dan dit."),
    "max_soc_entity": ("Highest state of charge from the battery", "Hoogste laadtoestand uit de accu", "Optional: follow the charge limit set in the battery itself. Overrides the value above.", "Optioneel: volg de laadgrens die in de accu zelf staat. Gaat boven de waarde hierboven."),
    "battery_power_entity": ("Battery power", "Accuvermogen", "One sensor with a sign: positive = charging, negative = discharging.", "Eén sensor met plus en min: positief = laden, negatief = ontladen."),
    "battery_power_invert": ("Sensor shows discharging as positive", "Sensor toont ontladen als positief", None, None),
    "charge_power_entity": ("Charging power (separate sensor)", "Laadvermogen (aparte sensor)", "Only when there is no battery power sensor with a sign.", "Alleen als er geen accuvermogen met plus en min is."),
    "discharge_power_entity": ("Discharging power (separate sensor)", "Ontlaadvermogen (aparte sensor)", "Only when there is no battery power sensor with a sign.", "Alleen als er geen accuvermogen met plus en min is."),
    "control_type": ("Control", "Aansturing", "How HomeEMS tells the battery what to do.", "Hoe HomeEMS de accu vertelt wat hij moet doen."),
    "setpoint_entity": ("Power setting", "Vermogensinstelling", "Number entity HomeEMS writes the desired power to.", "Getal-entiteit waarin HomeEMS het gewenste vermogen zet."),
    "setpoint_invert": ("Setting: discharging is positive", "Instelling: ontladen is positief", None, None),
    "direction_entity": ("Direction (select)", "Richting (keuzelijst)", "Only for control with a setting plus a direction.", "Alleen bij aansturing met een instelling plus een richting."),
    "direction_charge_option": ("Option for charging", "Keuze voor laden", None, None),
    "direction_discharge_option": ("Option for discharging", "Keuze voor ontladen", None, None),
    "max_charge_w": ("Maximum charging power", "Maximaal laadvermogen", None, None),
    "max_discharge_w": ("Maximum discharging power", "Maximaal ontlaadvermogen", None, None),
    "roundtrip_efficiency": ("Round trip efficiency", "Rendement heen en terug", 'Share of the energy taken in that comes back out (charged and given back). Only a starting value: HomeEMS measures the real round trip at every power itself (with a smart plug when there is one, else with the battery).', 'Deel van de opgenomen energie dat er weer uit komt (geladen en teruggegeven). Alleen een beginwaarde: HomeEMS meet de echte round-trip op elk vermogen zelf (met een slimme stekker als die er is, anders met de accu).'),
    "allow_grid_charge": ("Charge from the grid when cheap", "Laden van het net als het goedkoop is", None, None),
    "allow_export": ("Trading: sell to the grid when it pays", "Handelen: verkopen aan het net als dat loont", "The battery may also discharge to the grid when the plan expects the house to need less than is stored and the export price pays for it (after losses and wear). Never at a negative export price. Can also be switched on the dashboard.", "De accu mag ook naar het net ontladen als de planning verwacht dat het huis minder nodig heeft dan er opgeslagen is en de terugleverprijs dat (na verliezen en slijtage) waard maakt. Nooit bij een negatieve terugleverprijs. Ook aan/uit te zetten op het dashboard."),
    "trade_min_margin": ("Minimum profit per kWh sold", "Minimale winst per verkochte kWh", "Selling must earn at least this much per kWh on top of what the energy cost (charging, losses, wear). Higher = sells less often, only at real peaks.", "Verkopen moet per kWh minstens dit opleveren bovenop wat de energie kostte (laden, verliezen, slijtage). Hoger = verkoopt minder vaak, alleen bij echte pieken."),
    "trade_reserve_soc": ("Buffer on top of house use", "Buffer bovenop huisverbruik", "Only energy beyond the expected house use until the next charge plus this buffer is sold. After a sale the house does not use this buffer until the battery is charged again. When the house uses more than expected, HomeEMS adds extra buffer on its own.", "Alleen energie boven het verwachte huisverbruik tot het volgende laden plus deze buffer wordt verkocht. Na een verkoop gebruikt het huis deze buffer niet tot de accu weer geladen is. Verbruikt het huis meer dan verwacht, dan neemt HomeEMS vanzelf extra buffer."),
    "trade_max_export_w": ("Maximum power to the grid", "Maximaal vermogen naar het net", "Most power the battery delivers to the grid while selling. 0 = the battery's maximum.", "Hoeveel de accu maximaal aan het net levert tijdens verkopen. 0 = het maximum van de accu."),
    "wear_cost": ("Wear cost per kWh", "Slijtagekosten per kWh", "Cost of cycling the battery; a cycle must save more than this.", "Kosten van het gebruik van de accu; een laadcyclus moet meer opleveren dan dit."),
    "write_min_delta_w": ("Minimum change before writing", "Minimale wijziging voor schrijven", None, None),
    "write_min_interval_s": ("Minimum time between writes", "Minimale tijd tussen schrijfacties", None, None),
    "response_s": ("Response time", "Reactietijd", "Time the device needs to reach a new setpoint.", "Tijd die het apparaat nodig heeft om een nieuwe instelling te bereiken."),
    "measure_delay_s": ("Measurement delay", "Meetvertraging", "Time before the device's own power sensor shows a change.", "Tijd voordat de eigen vermogenssensor een wijziging laat zien."),
    "discharge_setpoint_entity": ("Separate setting for discharging", "Aparte instelling voor ontladen", "Only for devices with one number for charging and another for discharging. Leave empty otherwise.", "Alleen voor apparaten met een getal voor laden en een ander voor ontladen. Laat anders leeg."),
    "mode_entity": ("Operating mode (select or switch)", "Bedrijfsmodus (keuzelijst of schakelaar)", "Mode the battery must be in to accept settings from HomeEMS. For a switch the mode is on or off.", "Modus waarin de accu instellingen van HomeEMS accepteert. Bij een schakelaar is de modus on of off."),
    "mode_option": ("Mode for control by HomeEMS", "Modus voor sturing door HomeEMS", None, None),
    "mode_restore_s": ("Check the mode every", "Modus controleren elke", None, None),
    "current_entity": ("Charging current setting", "Instelling laadstroom", "Number entity for the charging current in A.", "Getal-entiteit voor de laadstroom in A."),
    "enable_entity": ("Charging on / off", "Laden aan / uit", "Switch or select that allows or stops charging. Optional.", "Schakelaar of keuzelijst die laden toestaat of stopt. Optioneel."),
    "enable_on_option": ("Option for charging", "Keuze voor laden", None, None),
    "enable_off_option": ("Option for stopping", "Keuze voor stoppen", None, None),
    "charger_power_entity": ("Charging power", "Laadvermogen", None, None),
    "charger_energy_entity": ("Energy meter", "Energiemeter", "Cumulative kWh; used for the SOC estimate and charging reports.", "Cumulatieve kWh; gebruikt voor de SOC-schatting en laadrapporten."),
    "charger_house_exclude": ("Take off house consumption", "Van huisverbruik aftrekken", "On (default): the charging power is subtracted from the house consumption and its forecast. Off: it counts as part of the house.", "Aan (standaard): het laadvermogen wordt van het huisverbruik en de verbruiksvoorspelling afgetrokken. Uit: de laadpaal telt mee als huisverbruik."),
    "connected_entity": ("Car connected", "Auto aangesloten", "Sensor that shows whether a car is plugged in.", "Sensor die laat zien of er een auto is aangesloten."),
    "connected_states": ("States that mean 'connected'", "Toestanden voor 'aangesloten'", "Leave empty for on / true.", "Leeg laten voor on / true."),
    "charger_phases": ("Charger phases", "Fasen laadpaal", None, None),
    "charger_phase": ("Phase (1-phase charger)", "Fase (1-fase laadpaal)", None, None),
    "min_current_a": ("Minimum current", "Minimale stroom", None, None),
    "max_current_a": ("Maximum current", "Maximale stroom", None, None),
    "safety_band_a": ("Safety band", "Veiligheidsband", "Coming closer than this to the limit counts as 'tight'.", "Dichter dan dit bij de grens komen geldt als 'krap'."),
    "upscale_delay_s": ("Calm time before increasing", "Rustige tijd voor verhogen", "The current only goes up after this long without being in the safety band. Short peaks (e.g. an induction hob) are ignored; decreases are always immediate.", "De stroom gaat pas omhoog na zo lang niet in de veiligheidsband te zijn geweest. Korte pieken (bijv. een inductieplaat) worden genegeerd; verlagen gebeurt altijd direct."),
    "max_up_step_a": ("Maximum increase per step", "Maximale verhoging per stap", None, None),
    "start_delay_s": ("Start delay", "Startvertraging", None, None),
    "stop_delay_s": ("Stop delay", "Stopvertraging", None, None),
    "current_write_interval_s": ("Minimum time between writes", "Minimale tijd tussen schrijfacties", None, None),
    "ev_capacity_kwh": ("Car battery capacity", "Accucapaciteit auto", None, None),
    "ev_soc_entity": ("Car state of charge", "Laadtoestand auto", "Optional. When it does not update while charging, the SOC is estimated from the energy added since the last real value.", "Optioneel. Als deze tijdens het laden niet bijwerkt, wordt de SOC geschat uit de energie die sinds de laatste echte waarde is toegevoegd."),
    "ev_charge_efficiency": ("Charging efficiency", "Laadrendement", None, None),
    "default_target_soc": ("Default target", "Standaarddoel", None, None),
    "default_departure": ("Default departure", "Standaard vertrektijd", None, None),
    "battery_may_supply": ("Home battery may charge the car", "Thuisaccu mag de auto laden", None, None),
    "ev_solar_priority": ("Solar surplus to the car first", "Zonne-overschot eerst naar de auto", None, None),
    "actuator": ("How to start", "Hoe starten", None, None),
    "start_entity": ("Start button or switch", "Startknop of schakelaar", None, None),
    "stop_entity": ("Stop button or switch", "Stopknop of schakelaar", "Optional, to stop a running program.", "Optioneel, om een lopend programma te stoppen."),
    "switch_off_after_run": ("Switch off after the run", "Uitschakelen na afloop", None, None),
    "ready_entity": ("Ready for remote start", "Klaar voor starten op afstand", "Entity that shows the device is ready to be started remotely.", "Entiteit die laat zien dat het apparaat op afstand gestart kan worden."),
    "ready_states": ("States that mean 'ready'", "Toestanden voor 'klaar'", None, None),
    "power_entity": ("Power", "Vermogen", "Measured power of this device. Optional, improves detection and learning.", "Gemeten vermogen van dit apparaat. Optioneel, verbetert herkenning en leren."),
    "running_threshold_w": ("Running above", "Draait boven", "Power above which the device counts as running.", "Vermogen waarboven het apparaat als 'bezig' geldt."),
    "state_entity": ("Program status", "Programmastatus", None, None),
    "running_states": ("States that mean 'running'", "Toestanden voor 'bezig'", None, None),
    "duration_min": ("Usual run time", "Gebruikelijke looptijd", None, None),
    "energy_kwh": ("Energy per run", "Energie per keer", None, None),
    "profile_shape": ("Power profile", "Vermogensprofiel", None, None),
    "learn_profile": ("Learn from previous runs", "Leren van eerdere keren", None, None),
    "default_finish_time": ("Ready by (default)", "Standaard klaar om", None, None),
    "max_ahead_h": ("Plan at most ahead", "Maximaal vooruit plannen", None, None),
    "confirm_timeout_s": ("Start confirmation timeout", "Wachttijd startbevestiging", None, None),
    "end_debounce_s": ("End detection delay", "Vertraging einde-detectie", None, None),
    "protected": ("Not from the home battery", "Niet uit de thuisaccu", "This device uses grid or solar power only; the home battery does not supply it.", "Dit apparaat gebruikt alleen net- of zonnestroom; de thuisaccu levert er niet aan."),
    "auto_schedule_when_ready": ("Plan automatically when ready", "Automatisch plannen zodra klaar", "As soon as the device reports it is ready for a remote start.", "Zodra het apparaat meldt dat het klaar is om op afstand te starten."),
    "kind": ("Type of device", "Soort apparaat", None, None),
    "flex_control": ("Control via", "Aansturen via", None, None),
    "control_entity": ("Thermostat or switch", "Thermostaat of schakelaar", "A climate or water heater entity for thermostat control, or a switch.", "Een klimaat- of boilerentiteit bij thermostaatsturing, of een schakelaar."),
    "temperature_entity": ("Temperature sensor", "Temperatuursensor", "Optional with a thermostat (its own reading is used); needed with a switch.", "Optioneel bij een thermostaat (die meet zelf); nodig bij een schakelaar."),
    "comfort_temperature": ("Comfort temperature", "Comforttemperatuur", "The normal setting. You can also change it later on the device page.", "De normale instelling. Later ook aan te passen op de apparaatpagina."),
    "rated_power_w": ("Power when running", "Vermogen tijdens draaien", "Estimate used for the plan.", "Schatting voor de planning."),
    "min_temperature": ("Never below", "Nooit lager dan", None, None),
    "max_temperature": ("Never above", "Nooit hoger dan", None, None),
    "comfort_entity": ("Comfort temperature from an entity", "Comforttemperatuur uit entiteit", "Optional, for example a helper you change by schedule. Overrides the comfort temperature.", "Optioneel, bijvoorbeeld een helper die je via een schema aanpast. Gaat boven de comforttemperatuur."),
    "cheap_share_pct": ("Extra in the cheapest", "Extra in de goedkoopste", "Share of the coming 24 hours in which the device may go a bit further (pre-heat, pre-cool, hotter water).", "Deel van de komende 24 uur waarin het apparaat iets verder mag (voorverwarmen, voorkoelen, heter water)."),
    "boost_offset": ("Extra by", "Extra met", None, None),
    "expensive_share_pct": ("Save in the most expensive", "Zuinig in de duurste", "Share of the coming 24 hours in which the device may use less.", "Deel van de komende 24 uur waarin het apparaat minder mag gebruiken."),
    "eco_offset": ("Save by", "Zuinig met", None, None),
    "use_solar_surplus": ("Use solar surplus", "Zonne-overschot gebruiken", "Run or go further while more solar power is exported than this device uses.", "Draaien of verder gaan zolang er meer zonnestroom wordt teruggeleverd dan dit apparaat gebruikt."),
    "surplus_threshold_w": ("Surplus needed", "Benodigd overschot", "Leave empty to use the power when running.", "Leeg laten om het vermogen tijdens draaien te gebruiken."),
    "daily_hours": ("Running time per day", "Draaitijd per dag", "Planned in the cheapest hours before 'ready by'. 0 = only on price and solar.", "Wordt gepland in de goedkoopste uren voor 'klaar om'. 0 = alleen op prijs en zon."),
    "ready_by_time": ("Ready by", "Klaar om", None, None),
    "hysteresis": ("Switching band", "Schakelband", "With a switch: on below the target minus this, off above the target plus this.", "Bij een schakelaar: aan onder het doel min dit, uit boven het doel plus dit."),
    "min_on_min": ("Minimum on time", "Minimale aan-tijd", "Protects compressors and pumps.", "Beschermt compressoren en pompen."),
    "min_off_min": ("Minimum off time", "Minimale uit-tijd", None, None),
    "setpoint_interval_min": ("Change the setting at most every", "Instelling hooguit wijzigen elke", None, None),
    "surplus_delay_s": ("Surplus delay", "Vertraging overschot", "The surplus must last this long before starting or stopping.", "Het overschot moet zo lang duren voordat er gestart of gestopt wordt."),
}
L = {"en": 0, "nl": 1}

GRID = ["phases", "fuse_a", "voltage", "safety_margin_a", "grid_power_entity", "grid_power_invert", "export_limit_w"]
METERS = ["grid_delay_s", "grid_max_age_s", "grid_fast_power_entity", "grid_fast_delay_s", "phase_current_entities",
          "phase_current_fast_entities", "voltage_entity"]
COMPOSITION = ["price_scale", "price_all_in", "markup_pct", "markup_fixed", "energy_tax", "vat_pct"]
CURRENT = ["price_entity", "price_forecast", "price_history_days"] + COMPOSITION
BLOCKS = ["price_entity", "price_attribute", "price_tomorrow_entity", "price_tomorrow_attribute", "price_value_key",
          "market_value_key"] + COMPOSITION
EXPORT = ["export_mode", "export_fixed_price", "export_below_import", "export_adjust", "export_entities", "export_value_key",
          "export_include_vat", "export_floor_zero", "net_metering", "net_metering_end"]
FIXED_EXPORT = ["export_mode", "export_fixed_price", "export_below_import", "export_floor_zero", "net_metering", "net_metering_end"]
FIX = ["fixed_normal_price"] + FIXED_EXPORT
DAY_NIGHT = ["fixed_normal_price", "fixed_low_price", "low_start", "low_end", "weekend_low"] + FIXED_EXPORT
FC = ["house_source", "house_entity", "house_exclude_planned", "history_days", "weekday_weight", "recent_weight", "extra_pct",
      "fallback_w", "solar_power_entity", "solar_forecast_entries", "solar_forecast_entities", "solar_combine", "solar_scale"]
CTRL = ["control_interval_s", "plan_interval_s", "slot_minutes", "horizon_h", "pi_kp", "pi_ki", "pi_max_step_w_per_s",
        "pi_target_w", "pi_deadband_w", "settle_s", "economic_gate", "terminal_factor"]
# (main fields, {section: ((en title, nl title), [fields])})
BAT = (["name", "soc_entity", "capacity_kwh", "capacity_entity", "control_type", "setpoint_entity", "max_charge_w",
        "max_discharge_w"], {
    "limits": (("Charge limits", "Laadgrenzen"), ["min_soc", "min_soc_entity", "max_soc", "max_soc_entity",
                                                  "allow_grid_charge"]),
    "trading": (("Trading", "Handelen"), ["allow_export", "trade_min_margin", "trade_reserve_soc", "trade_max_export_w"]),
    "measurement": (("Measurement", "Metingen"), ["battery_power_entity", "battery_power_invert", "charge_power_entity",
                                                  "discharge_power_entity"]),
    "control": (("Control details", "Details aansturing"), ["setpoint_invert", "direction_entity", "direction_charge_option",
                                                           "direction_discharge_option", "discharge_setpoint_entity", "mode_entity", "mode_option",
                                                           "mode_restore_s"]),
    "advanced": (("Advanced", "Geavanceerd"), ["roundtrip_efficiency",
                                              "wear_cost", "write_min_delta_w", "write_min_interval_s", "response_s",
                                              "measure_delay_s"]),
})
CHG = (["name", "current_entity", "charger_phases", "charger_phase", "min_current_a", "max_current_a",
        "charger_power_entity", "charger_energy_entity", "charger_house_exclude", "connected_entity"], {
    "car": (("Car", "Auto"), ["ev_capacity_kwh", "ev_soc_entity", "default_target_soc", "default_departure",
                              "ev_charge_efficiency", "ev_solar_priority", "battery_may_supply"]),
    "switching": (("Switching and connection", "Schakelen en aansluiting"), ["enable_entity", "enable_on_option",
                                                                           "enable_off_option", "connected_states"]),
    "control": (("Current control", "Stroomregeling"), ["safety_band_a", "upscale_delay_s", "max_up_step_a", "start_delay_s",
                                                       "stop_delay_s", "response_s", "measure_delay_s",
                                                       "current_write_interval_s"]),
})
APP = (["name", "actuator", "start_entity", "power_entity", "duration_min", "energy_kwh", "default_finish_time",
        "auto_schedule_when_ready"], {
    "detection": (("Detection", "Herkenning"), ["ready_entity", "ready_states", "state_entity", "running_states",
                                               "running_threshold_w", "stop_entity", "switch_off_after_run"]),
    "advanced": (("Advanced", "Geavanceerd"), ["profile_shape", "learn_profile", "max_ahead_h", "confirm_timeout_s",
                                              "end_debounce_s", "protected"]),
})
_FLEX_ADV = ["hysteresis", "min_on_min", "min_off_min", "setpoint_interval_min", "surplus_delay_s", "running_threshold_w",
             "protected"]
_THERMAL_MAIN = ["name", "flex_control", "control_entity", "temperature_entity", "comfort_temperature", "rated_power_w",
                 "power_entity"]
_PRICE = ["cheap_share_pct", "boost_offset", "expensive_share_pct", "eco_offset", "use_solar_surplus", "surplus_threshold_w"]
THERMAL = (_THERMAL_MAIN, {
    "comfort": (("Comfort limits", "Comfortgrenzen"), ["min_temperature", "max_temperature", "comfort_entity"]),
    "price": (("Price and solar", "Prijs en zon"), _PRICE),
    "advanced": (("Advanced", "Geavanceerd"), _FLEX_ADV),
})
HOT_WATER = (_THERMAL_MAIN, {**THERMAL[1], "price": (("Price, solar and running time", "Prijs, zon en draaitijd"),
                                                   _PRICE + ["daily_hours", "ready_by_time"])})
SWITCHED = (["name", "control_entity", "rated_power_w", "power_entity", "daily_hours", "ready_by_time"], {
    "price": (("Solar", "Zon"), ["use_solar_surplus", "surplus_threshold_w"]),
    "advanced": (("Advanced", "Geavanceerd"), ["min_on_min", "min_off_min", "surplus_delay_s", "running_threshold_w",
                                              "protected"]),
})


def T(en, nl):
    return (en, nl)


SEL = {
    "phases": {"1": T("1 phase", "1 fase"), "3": T("3 phases", "3 fasen")},
    "charger_phase": {"1": T("L1", "L1"), "2": T("L2", "L2"), "3": T("L3", "L3")},
    "slot_minutes": {"15": T("15 minutes", "15 minuten"), "30": T("30 minutes", "30 minuten"), "60": T("1 hour", "1 uur")},
    "tariff_type": {"current": T("Current price (a sensor with only the price right now)", "Huidige prijs (een sensor met alleen de prijs van nu)"),
                    "blocks": T("Price blocks (24 / 96 prices for today, optionally tomorrow)", "Prijsblokken (24 / 96 prijzen voor vandaag, eventueel morgen)"),
                    "fixed": T("One price", "Eén prijs"),
                    "day_night": T("Day / night rate", "Dag- / nachttarief")},
    "export_mode": {"fixed": T("Fixed price", "Vaste prijs"),
                    "import_minus": T("Import price minus an amount", "Afnameprijs min een bedrag"),
                    "import": T("Same as import price", "Gelijk aan afnameprijs"),
                    "market": T("Market price", "Marktprijs"),
                    "entity": T("From price sensor", "Uit prijssensor")},
    "price_forecast": {"history": T("Expected from the price history", "Verwacht uit de prijshistorie"),
                       "flat": T("Same as the current price", "Gelijk aan de huidige prijs")},
    "house_source": {"derived": T("Calculated from grid, solar and battery", "Berekend uit net, zon en accu"),
                     "sensor": T("From a sensor", "Uit een sensor")},
    "solar_combine": {"mean": T("Average", "Gemiddelde"), "median": T("Median", "Mediaan"), "min": T("Lowest (cautious)", "Laagste (voorzichtig)"),
                      "max": T("Highest", "Hoogste"), "first": T("First available", "Eerste beschikbare")},
    "control_type": {"signed_number": T("One setting (+ charge / − discharge)", "Eén instelling (+ laden / − ontladen)"),
                     "number_direction": T("Setting plus a direction", "Instelling plus richting")},
    "preset": {"generic": T("Other / manual", "Overig / handmatig"), "anker_solix_official": T("Anker SOLIX", "Anker SOLIX"),
               "goecharger_api2": T("go-e Charger", "go-e Charger"), "miele_lan": T("Miele", "Miele"),
               "marstek_modbus": T("Marstek Venus (Modbus)", "Marstek Venus (Modbus)"), "sessy": T("Sessy", "Sessy"),
               "zendure_ha": T("Zendure", "Zendure"),
               "solaredge_modbus_multi": T("SolarEdge (Modbus, storage control)", "SolarEdge (Modbus, opslagsturing)"),
               "wallbox": T("Wallbox", "Wallbox"), "zaptec": T("Zaptec", "Zaptec"), "peblar": T("Peblar", "Peblar"),
               "ocpp": T("OCPP charger", "OCPP-laadpaal")},
    "actuator": {"button": T("Button", "Knop"), "switch": T("Switch", "Schakelaar"), "script": T("Script", "Script"),
                 "none": T("None (plan and notify only)", "Geen (alleen plannen en melden)")},
    "ev_mode": {"off": T("Off", "Uit"), "solar": T("Solar only", "Alleen zon"), "min_solar": T("Minimum + solar", "Minimum + zon"),
                "normal": T("Normal", "Normaal"), "fast": T("Fast", "Snel"), "smart": T("Smart (cheapest)", "Slim (goedkoopst)")},
    "profile_shape": {"uniform": T("Even", "Gelijkmatig"), "heat_first": T("Heating first (washers, dishwashers)", "Eerst verwarmen (wasmachine, vaatwasser)")},
    "appliance_kind": {"program": T("Program device: dishwasher, washing machine, dryer", "Programma-apparaat: vaatwasser, wasmachine, droger"),
                       "heating": T("Heating or heat pump", "Verwarming of warmtepomp"),
                       "cooling": T("Air conditioning or cooling", "Airco of koeling"),
                       "hot_water": T("Boiler or hot water", "Boiler of warm water"),
                       "switched": T("Switchable load: pump, smart plug, dehumidifier", "Schakelbare verbruiker: pomp, slimme stekker, ontvochtiger")},
    "flex_control": {"thermostat": T("Thermostat (HomeEMS changes the setting)", "Thermostaat (HomeEMS past de instelling aan)"),
                     "switch": T("Switch (HomeEMS switches on and off)", "Schakelaar (HomeEMS zet aan en uit)")},
    "default_name": {"battery": T("Home battery", "Thuisaccu"), "ev_charger": T("EV charger", "Laadpaal"),
                     "program": T("Appliance", "Apparaat"), "heating": T("Heating", "Verwarming"),
                     "cooling": T("Air conditioning", "Airco"), "hot_water": T("Boiler", "Boiler"),
                     "switched": T("Switched load", "Schakelbare verbruiker")},
}
ENT = {
    "sensor": {
        "status": (T("Status", "Status"), {"starting": T("Starting", "Opstarten"), "active": T("Active", "Actief"), "shadow": T("Shadow mode", "Schaduwmodus"),
                                           "no_grid_measurement": T("No grid measurement", "Geen netmeting"), "error": T("Error", "Fout")}),
        "plan": (T("Plan", "Planning"), None),
        "import_price": (T("Import price", "Afnameprijs"), None),
        "export_price": (T("Export price", "Terugleverprijs"), None),
        "grid_power": (T("Grid power", "Netvermogen"), None),
        "free_current": (T("Free current", "Vrije stroom"), None),
        "savings_total": (T("Savings", "Besparing"), None),
        "consumption_forecast_today": (T("Expected consumption today", "Verwacht verbruik vandaag"), None),
        "next_charge_window_start": (T("Next charge window start", "Volgend laadvenster begin"), None),
        "next_charge_window_end": (T("Next charge window end", "Volgend laadvenster eind"), None),
        "battery_setpoint": (T("Setpoint", "Instelling"), None),
        "battery_reason": (T("Reason", "Reden"), None),
        "battery_charge_cost": (T("Cost of stored energy", "Kosten opgeslagen energie"), None),
        "ev_soc": (T("Car state of charge", "Laadtoestand auto"), None),
        "ev_current_setpoint": (T("Charging current setpoint", "Ingestelde laadstroom"), None),
        "ev_energy_needed": (T("Energy needed", "Benodigde energie"), None),
        "ev_planned_energy": (T("Planned energy", "Geplande energie"), None),
        "ev_next_charge": (T("Next charge", "Volgende laadbeurt"), None),
        "appliance_status": (T("Status", "Status"), {
            "idle": T("Idle", "Inactief"), "waiting": T("Planned", "Gepland"), "starting": T("Starting", "Starten"),
            "running": T("Running", "Bezig"), "done": T("Done", "Klaar"), "uncertain": T("Uncertain", "Onzeker"),
            "expired": T("Expired", "Verlopen"), "failed": T("Failed", "Mislukt"), "cancelled": T("Cancelled", "Geannuleerd")}),
        "appliance_planned_start": (T("Planned start", "Geplande start"), None),
        "appliance_expected_energy": (T("Expected energy", "Verwachte energie"), None),
        "load_status": (T("Status", "Status"), {
            "boost": T("Extra (cheap or sunny)", "Extra (goedkoop of zon)"), "normal": T("Normal", "Normaal"),
            "eco": T("Saving (expensive)", "Zuinig (duur)"), "on": T("On (planned)", "Aan (gepland)"),
            "off": T("Off", "Uit"), "surplus": T("On (solar surplus)", "Aan (zonne-overschot)")}),
        "load_target_temperature": (T("Target temperature", "Doeltemperatuur"), None),
        "load_run_today": (T("Running time this period", "Draaitijd deze periode"), None),
        "self_tuning_status": (T("Self-tuning", "Zelflerend"), {
            "learning": T("Learning", "Aan het leren"), "tuned": T("Tuned", "Afgesteld"), "off": T("Off", "Uit")}),
    },
    "select": {
        "battery_mode": (T("Battery mode", "Accumodus"), {
            "auto": T("Automatic (plan)", "Automatisch (planning)"), "zero_grid": T("Zero on the meter", "Nul op de meter"),
            "charge": T("Charge", "Laden"), "hold": T("Hold", "Vasthouden"), "off": T("Off", "Uit")}),
        "ev_mode": (T("Charging mode", "Laadmodus"), {
            "off": T("Off", "Uit"), "solar": T("Solar only", "Alleen zon"), "min_solar": T("Minimum + solar", "Minimum + zon"),
            "normal": T("Normal", "Normaal"), "fast": T("Fast", "Snel"), "smart": T("Smart (cheapest)", "Slim (goedkoopst)")}),
    },
    "number": {
        "ev_target_soc": (T("Target state of charge", "Doel laadtoestand"), None),
        "ev_min_soc": (T("Minimum state of charge", "Minimale laadtoestand"), None),
        "ev_energy_target": (T("Energy to charge", "Te laden energie"), None),
        "ev_manual_soc": (T("Current state of charge", "Huidige laadtoestand"), None),
        "load_comfort_temperature": (T("Comfort temperature", "Comforttemperatuur"), None),
        "load_daily_hours": (T("Running time per day", "Draaitijd per dag"), None),
        "battery_trade_margin": (T("Trading: minimum profit per kWh", "Handelen: minimale winst per kWh"), None),
        "battery_trade_reserve": (T("Trading: buffer on top of house use", "Handelen: buffer bovenop huisverbruik"), None),
    },
    "time": {"ev_departure": (T("Departure", "Vertrek"), None)},
    "datetime": {"appliance_finish_by": (T("Ready by", "Klaar om"), None)},
    "switch": {"control_active": (T("Control devices", "Apparaten aansturen"), None),
               "self_tuning": (T("Self-tuning", "Zelflerend afstellen"), None),
               "battery_trading": (T("Trading (sell to the grid)", "Handelen (verkopen aan het net)"), None),
               "appliance_auto_schedule": (T("Plan automatically", "Automatisch plannen"), None),
               "load_control": (T("Controlled by HomeEMS", "Gestuurd door HomeEMS"), None)},
    "button": {"replan": (T("Plan now", "Nu plannen"), None), "appliance_schedule": (T("Plan run", "Inplannen"), None),
               "appliance_cancel": (T("Cancel", "Annuleren"), None),
               "reset_tuning": (T("Reset what was learned", "Geleerde waarden wissen"), None)},
    "binary_sensor": {"plan_valid": (T("Plan valid", "Planning geldig"), None),
                      "grid_measurement_ok": (T("Grid measurement OK", "Netmeting in orde"), None),
                      "charge_window_active": (T("Charge window active", "Laadvenster actief"), None),
                      "ev_connected": (T("Car connected", "Auto aangesloten"), None)},
}
SERV = {
    "schedule_appliance": (T("Plan appliance", "Apparaat inplannen"), T("Plans the cheapest start for an appliance.", "Plant de goedkoopste start voor een apparaat."),
                           {"device_id": T("Appliance", "Apparaat"), "finish_by": T("Ready by", "Klaar om"), "earliest_start": T("Earliest start", "Vroegste start"),
                            "duration": T("Duration (minutes)", "Duur (minuten)"), "energy_kwh": T("Energy (kWh)", "Energie (kWh)")}),
    "cancel_appliance": (T("Cancel appliance", "Apparaat annuleren"), T("Cancels the planned run.", "Annuleert de geplande run."),
                         {"device_id": T("Appliance", "Apparaat")}),
    "set_ev_target": (T("Set charging target", "Laaddoel instellen"), T("Sets target, departure and/or mode of an EV charger.", "Stelt doel, vertrektijd en/of modus van een laadpaal in."),
                      {"device_id": T("EV charger", "Laadpaal"), "target_soc": T("Target state of charge", "Doel laadtoestand"),
                       "departure": T("Departure", "Vertrek"), "mode": T("Mode", "Modus")}),
    "set_ev_soc": (T("Set car state of charge", "Laadtoestand auto instellen"), T("Enter the current state of charge when the car does not report it.", "Voer de huidige laadtoestand in als de auto die niet doorgeeft."),
                   {"device_id": T("EV charger", "Laadpaal"), "soc": T("State of charge", "Laadtoestand")}),
    "replan": (T("Plan now", "Nu plannen"), T("Recalculates the plan.", "Berekent de planning opnieuw."), {}),
}
ERR = {
    "price_not_numeric": T("This sensor has no numeric price right now.", "Deze sensor heeft nu geen prijs als getal."),
    "no_prices_found": T("No prices found for today. Attributes with lists on this sensor: {attributes}.", "Geen prijzen voor vandaag gevonden. Attributen met lijsten op deze sensor: {attributes}."),
    "house_entity_required": T("Choose a house consumption sensor.", "Kies een sensor voor het huisverbruik."),
    "capacity_required": T("Enter a capacity or a capacity sensor.", "Vul een capaciteit of een capaciteitssensor in."),
    "direction_required": T("A direction select with both options is required.", "Een keuzelijst voor de richting met beide opties is nodig."),
    "min_above_max": T("Minimum is above maximum.", "Minimum ligt boven maximum."),
    "enable_options_required": T("Enter the options for charging and stopping.", "Vul de opties voor laden en stoppen in."),
    "start_entity_required": T("Choose an entity to start the appliance.", "Kies een entiteit om het apparaat te starten."),
    "control_entity_required": T("Choose the thermostat or switch to control.", "Kies de thermostaat of schakelaar om aan te sturen."),
    "control_needs_switch": T("With switch control, choose a switch (not a thermostat).", "Kies bij sturing via een schakelaar een schakelaar (geen thermostaat)."),
    "control_needs_thermostat": T("With thermostat control, choose a climate or water heater entity.", "Kies bij thermostaatsturing een klimaat- of boilerentiteit."),
    "temperature_required": T("With a switch, HomeEMS needs a temperature sensor.", "Bij een schakelaar heeft HomeEMS een temperatuursensor nodig."),
    "comfort_outside_limits": T("The comfort temperature must lie between the lower and upper limit.", "De comforttemperatuur moet tussen de onder- en bovengrens liggen."),
}


def _fields(keys, i):
    out = {"data": {k: F[k][i] for k in keys}}
    d = {k: F[k][i + 2] for k in keys if F[k][i + 2]}
    if d:
        out["data_description"] = d
    return out


def step(keys, lang, title, desc=None):
    """``keys`` is a list of fields, or (main fields, {section: (title, fields)})."""
    i = L[lang]
    sections = {}
    if isinstance(keys, tuple):
        keys, sections = keys
    out = {"title": title[i], **_fields(keys, i)}
    if sections:
        out["sections"] = {k: {"name": t[i], **_fields(f, i)} for k, (t, f) in sections.items()}
    if desc:
        out["description"] = desc[i]
    return out


def build(lang):
    i = L[lang]

    def t(p):
        return p[i]

    cfg_steps = {
        "user": step(["name"] + GRID, lang, ("Grid connection", "Netaansluiting"),
                     ("Set up the connection to the grid. Devices (battery, EV chargers, appliances) are added afterwards on the integration page.",
                      "Stel de netaansluiting in. Apparaten (accu, laadpalen, apparaten) voeg je daarna toe op de integratiepagina.")),
        "tariff_type": step(["tariff_type"], lang, ("Electricity price", "Stroomprijs")),
        "tariff_current": step(CURRENT, lang, ("Current price", "Huidige prijs"),
                               ("The sensor only shows the price of this moment. For planning, HomeEMS expects the coming hours from the price pattern of the last days, or keeps the current price.",
                                "De sensor toont alleen de prijs van dit moment. Voor de planning verwacht HomeEMS de komende uren uit het prijspatroon van de laatste dagen, of houdt de huidige prijs aan.")),
        "tariff_blocks": step(BLOCKS, lang, ("Price blocks", "Prijsblokken"),
                              ("Prices per hour or quarter for today and, when published, tomorrow. A list of plain numbers is read in order from midnight (24 = hours, 96 = quarters).",
                               "Prijzen per uur of kwartier voor vandaag en, zodra bekend, morgen. Een lijst met alleen getallen wordt op volgorde vanaf middernacht gelezen (24 = uren, 96 = kwartieren).")),
        "tariff_export": step(EXPORT, lang, ("Export compensation", "Terugleververgoeding")),
        "tariff_fixed": step(FIX, lang, ("One price", "Eén prijs")),
        "tariff_day_night": step(DAY_NIGHT, lang, ("Day / night rate", "Dag- / nachttarief")),
        "forecast": step(FC, lang, ("Consumption and solar forecast", "Verbruik en zonnevoorspelling")),
    }
    opt_steps = {
        "init": {"title": t(("HomeEMS options", "HomeEMS-opties")), "menu_options": {
            "grid": t(("Grid connection", "Netaansluiting")), "meters": t(("Meters and delays", "Meters en vertragingen")),
            "tariff_type": t(("Electricity price", "Stroomprijs")),
            "forecast": t(("Consumption and solar forecast", "Verbruik en zonnevoorspelling")),
            "control": t(("Control and planning", "Regeling en planning"))}},
        "grid": step(GRID, lang, ("Grid connection", "Netaansluiting")),
        "meters": step(METERS, lang, ("Meters and delays", "Meters en vertragingen"),
                       ("Optionally add a fast meter next to the accurate one. HomeEMS uses the fast meter to detect changes and the accurate meter for precise control.",
                        "Voeg eventueel een snelle meter toe naast de geijkte meter. HomeEMS gebruikt de snelle meter om veranderingen te zien en de geijkte meter om precies te regelen.")),
        **{k: cfg_steps[k] for k in ("tariff_type", "tariff_current", "tariff_blocks", "tariff_export", "tariff_fixed",
                                     "tariff_day_night", "forecast")},
        "control": step(CTRL, lang, ("Control and planning", "Regeling en planning")),
    }
    errors = {k: t(v) for k, v in ERR.items()}

    preset_desc = ("Choose a known device to fill in the entities automatically, or 'Other / manual'.",
                   "Kies een bekend apparaat om de entiteiten automatisch in te vullen, of 'Overig / handmatig'.")

    def sub(name, fields, extra_abort=None, steps=None):
        user = step(["preset", "device_id"], lang, name, preset_desc)
        d = {
            "initiate_flow": {"user": t(("Add " + name[0].lower(), name[1] + " toevoegen")),
                              "reconfigure": t(("Edit " + name[0].lower(), name[1] + " wijzigen"))},
            "entry_type": t(name),
            "step": steps or {"user": user, "details": step(fields, lang, name)},
            "error": errors,
            "abort": {"reconfigure_successful": t(("Saved.", "Opgeslagen."))},
        }
        if extra_abort:
            d["abort"].update({k: t(v) for k, v in extra_abort.items()})
        return d

    return {
        "config": {"step": cfg_steps, "error": errors},
        "options": {"step": opt_steps, "error": errors},
        "config_subentries": {
            "battery": sub(("Home battery", "Thuisaccu"), BAT,
                           {"battery_exists": ("A home battery is already configured.", "Er is al een thuisaccu ingesteld.")}),
            "ev_charger": sub(("EV charger", "Laadpaal"), CHG),
            "appliance": sub(("Appliance", "Apparaat"), APP, steps={
                "user": step(["kind"], lang, ("Add an appliance", "Apparaat toevoegen"),
                             ("What kind of device do you want HomeEMS to plan?",
                              "Wat voor apparaat wil je door HomeEMS laten plannen?")),
                "program": step(["preset", "device_id"], lang, ("Program device", "Programma-apparaat"), preset_desc),
                "details": step(APP, lang, ("Program device", "Programma-apparaat"),
                                ("HomeEMS starts the program at the cheapest moment before 'ready by'. Only the top fields are usually needed.",
                                 "HomeEMS start het programma op het goedkoopste moment voor 'klaar om'. Meestal zijn alleen de bovenste velden nodig.")),
                "heating": step(THERMAL, lang, ("Heating or heat pump", "Verwarming of warmtepomp"),
                                ("In cheap or sunny hours HomeEMS raises the setting a little (pre-heating), in expensive hours it lowers it a little. Always between the limits you set.",
                                 "In goedkope of zonnige uren zet HomeEMS de instelling iets hoger (voorverwarmen), in dure uren iets lager. Altijd binnen de grenzen die je instelt.")),
                "cooling": step(THERMAL, lang, ("Air conditioning or cooling", "Airco of koeling"),
                                ("In cheap or sunny hours HomeEMS cools a little further (pre-cooling), in expensive hours a little less. Always between the limits you set.",
                                 "In goedkope of zonnige uren koelt HomeEMS iets verder (voorkoelen), in dure uren iets minder. Altijd binnen de grenzen die je instelt.")),
                "hot_water": step(HOT_WATER, lang, ("Boiler or hot water", "Boiler of warm water"),
                                  ("Heat the water further when power is cheap or the sun shines, a bit less when it is expensive. With a switch you can also plan a running time per day.",
                                   "Water verder opwarmen als stroom goedkoop is of de zon schijnt, iets minder als het duur is. Met een schakelaar kun je ook een draaitijd per dag plannen.")),
                "switched": step(SWITCHED, lang, ("Switchable load", "Schakelbare verbruiker"),
                                 ("For a pump, a boiler on a smart plug, a dehumidifier, … HomeEMS plans the running time per day in the cheapest hours and can run it extra on solar surplus.",
                                  "Voor een pomp, een boiler op een slimme stekker, een ontvochtiger, … HomeEMS plant de draaitijd per dag in de goedkoopste uren en kan extra draaien op zonne-overschot.")),
            }),
        },
        "selector": {k: {"options": {o: t(v) for o, v in opts.items()}} for k, opts in SEL.items()},
        "entity": {plat: {k: ({"name": t(n)} | ({"state": {s: t(v) for s, v in st.items()}} if st else {}))
                          for k, (n, st) in ents.items()} for plat, ents in ENT.items()},
        "services": {k: {"name": t(n), "description": t(d),
                         "fields": {f: {"name": t(v), "description": t(v)} for f, v in fl.items()}}
                     for k, (n, d, fl) in SERV.items()},
        "exceptions": {
            "unknown_device": {"message": t(("Not a HomeEMS device.", "Geen HomeEMS-apparaat."))},
            "not_an_appliance": {"message": t(("This device is not an appliance.", "Dit apparaat is geen in te plannen apparaat."))},
            "not_a_charger": {"message": t(("This device is not an EV charger.", "Dit apparaat is geen laadpaal."))},
        },
    }


def main():
    targets = (("en", ROOT / "strings.json"), ("en", ROOT / "translations" / "en.json"), ("nl", ROOT / "translations" / "nl.json"))
    for lang, path in targets:
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(build(lang), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("wrote", path.relative_to(ROOT.parent.parent))


if __name__ == "__main__":
    main()
