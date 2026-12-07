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
    "soc_entity": ("State of charge", "Laadtoestand", None, None),
    "capacity_kwh": ("Usable capacity", "Bruikbare capaciteit", None, None),
    "capacity_entity": ("Capacity sensor", "Sensor capaciteit", "Overrides the fixed capacity.", "Gaat voor de vaste capaciteit."),
    "min_soc": ("Minimum state of charge", "Minimale laadtoestand", None, None),
    "min_soc_entity": ("Minimum state of charge (entity)", "Minimale laadtoestand (entiteit)", None, None),
    "max_soc": ("Maximum state of charge", "Maximale laadtoestand", None, None),
    "max_soc_entity": ("Maximum state of charge (entity)", "Maximale laadtoestand (entiteit)", None, None),
    "battery_power_entity": ("Battery power", "Accuvermogen", "Positive = charging.", "Positief = laden."),
    "battery_power_invert": ("Invert battery power sign", "Teken accuvermogen omdraaien", None, None),
    "charge_power_entity": ("Charging power", "Laadvermogen", "Use when there is no signed battery power sensor.", "Gebruiken als er geen accuvermogen met teken is."),
    "discharge_power_entity": ("Discharging power", "Ontlaadvermogen", None, None),
    "control_type": ("Control method", "Aansturing", None, None),
    "setpoint_entity": ("Power setpoint", "Vermogensinstelling", None, None),
    "setpoint_invert": ("Invert setpoint sign", "Teken instelling omdraaien", None, None),
    "direction_entity": ("Direction select", "Keuzelijst richting", None, None),
    "direction_charge_option": ("Option for charging", "Optie voor laden", None, None),
    "direction_discharge_option": ("Option for discharging", "Optie voor ontladen", None, None),
    "max_charge_w": ("Maximum charging power", "Maximaal laadvermogen", None, None),
    "max_discharge_w": ("Maximum discharging power", "Maximaal ontlaadvermogen", None, None),
    "charge_efficiency": ("Charging efficiency", "Rendement laden", None, None),
    "discharge_efficiency_low": ("Discharging efficiency (low power)", "Rendement ontladen (laag vermogen)", None, None),
    "discharge_efficiency_high": ("Discharging efficiency (high power)", "Rendement ontladen (hoog vermogen)", None, None),
    "allow_grid_charge": ("Allow charging from the grid", "Laden van het net toestaan", None, None),
    "allow_export": ("Allow discharging to the grid", "Ontladen naar het net toestaan", None, None),
    "wear_cost": ("Wear cost per kWh", "Slijtagekosten per kWh", None, None),
    "write_min_delta_w": ("Minimum change before writing", "Minimale wijziging voor schrijven", None, None),
    "write_min_interval_s": ("Minimum time between writes", "Minimale tijd tussen schrijfacties", None, None),
    "response_s": ("Response time", "Reactietijd", "Time the device needs to reach a new setpoint.", "Tijd die het apparaat nodig heeft om een nieuwe instelling te bereiken."),
    "measure_delay_s": ("Measurement delay", "Meetvertraging", "Time before the device's own power sensor shows a change.", "Tijd voordat de eigen vermogenssensor een wijziging laat zien."),
    "mode_entity": ("Operating mode select", "Keuzelijst bedrijfsmodus", "Mode the battery must be in to accept setpoints.", "Modus waarin de accu instellingen accepteert."),
    "mode_option": ("Required mode", "Vereiste modus", None, None),
    "mode_restore_s": ("Restore mode after", "Modus herstellen na", None, None),
    "current_entity": ("Charging current", "Laadstroom", None, None),
    "enable_entity": ("Enable charging", "Laden inschakelen", "Switch or select that allows / stops charging.", "Schakelaar of keuzelijst die laden toestaat of stopt."),
    "enable_on_option": ("Option to charge", "Optie voor laden", None, None),
    "enable_off_option": ("Option to stop", "Optie voor stoppen", None, None),
    "charger_power_entity": ("Charging power", "Laadvermogen", None, None),
    "charger_energy_entity": ("Energy meter", "Energiemeter", "Cumulative kWh; used for the SOC estimate and charging reports.", "Cumulatieve kWh; gebruikt voor de SOC-schatting en laadrapporten."),
    "connected_entity": ("Car connected", "Auto aangesloten", None, None),
    "connected_states": ("States that mean connected", "Toestanden voor aangesloten", None, None),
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
    "actuator": ("Start method", "Startmethode", None, None),
    "start_entity": ("Start entity", "Start-entiteit", None, None),
    "stop_entity": ("Stop entity", "Stop-entiteit", None, None),
    "switch_off_after_run": ("Switch off after the run", "Uitschakelen na afloop", None, None),
    "ready_entity": ("Ready entity", "Gereed-entiteit", "Shows that the appliance is ready for a remote start.", "Geeft aan dat het apparaat klaar is voor starten op afstand."),
    "ready_states": ("Ready states", "Gereed-toestanden", None, None),
    "power_entity": ("Power", "Vermogen", None, None),
    "running_threshold_w": ("Running above", "Draait boven", None, None),
    "state_entity": ("Status entity", "Status-entiteit", None, None),
    "running_states": ("Running states", "Draai-toestanden", None, None),
    "duration_min": ("Run duration", "Looptijd", None, None),
    "energy_kwh": ("Energy per run", "Energie per keer", None, None),
    "profile_shape": ("Power profile", "Vermogensprofiel", None, None),
    "learn_profile": ("Learn from previous runs", "Leren van eerdere keren", None, None),
    "default_finish_time": ("Default ready by", "Standaard klaar om", None, None),
    "max_ahead_h": ("Plan at most ahead", "Maximaal vooruit plannen", None, None),
    "confirm_timeout_s": ("Start confirmation timeout", "Wachttijd startbevestiging", None, None),
    "end_debounce_s": ("End detection delay", "Vertraging einde-detectie", None, None),
    "protected": ("Protected", "Beschermd", "Never stop this appliance once it runs.", "Dit apparaat nooit stoppen als het eenmaal draait."),
    "auto_schedule_when_ready": ("Plan automatically when ready", "Automatisch plannen als gereed", None, None),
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
BAT = ["name", "soc_entity", "capacity_kwh", "capacity_entity", "min_soc", "min_soc_entity", "max_soc", "max_soc_entity",
       "battery_power_entity", "battery_power_invert", "charge_power_entity", "discharge_power_entity", "control_type",
       "setpoint_entity", "setpoint_invert", "direction_entity", "direction_charge_option", "direction_discharge_option",
       "max_charge_w", "max_discharge_w", "charge_efficiency", "discharge_efficiency_low", "discharge_efficiency_high",
       "allow_grid_charge", "allow_export", "wear_cost", "write_min_delta_w", "write_min_interval_s", "response_s",
       "measure_delay_s", "mode_entity", "mode_option", "mode_restore_s"]
CHG = ["name", "current_entity", "enable_entity", "enable_on_option", "enable_off_option", "charger_power_entity",
       "charger_energy_entity", "connected_entity", "connected_states", "charger_phases", "charger_phase", "min_current_a",
       "max_current_a", "safety_band_a", "upscale_delay_s", "max_up_step_a", "response_s", "measure_delay_s",
       "start_delay_s", "stop_delay_s", "current_write_interval_s", "ev_capacity_kwh", "ev_soc_entity",
       "ev_charge_efficiency", "default_target_soc", "default_departure", "battery_may_supply", "ev_solar_priority"]
APP = ["name", "actuator", "start_entity", "stop_entity", "switch_off_after_run", "ready_entity", "ready_states",
       "power_entity", "running_threshold_w", "state_entity", "running_states", "duration_min", "energy_kwh",
       "profile_shape", "learn_profile", "default_finish_time", "max_ahead_h", "confirm_timeout_s", "end_debounce_s",
       "protected", "auto_schedule_when_ready"]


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
    "control_type": {"signed_number": T("One setpoint (+ charge / − discharge)", "Eén instelling (+ laden / − ontladen)"),
                     "number_direction": T("Setpoint plus direction select", "Instelling plus keuzelijst richting")},
    "preset": {"generic": T("Other / manual", "Overig / handmatig"), "anker_solix_official": T("Anker SOLIX", "Anker SOLIX"),
               "goecharger_api2": T("go-e Charger", "go-e Charger"), "miele_lan": T("Miele", "Miele")},
    "actuator": {"button": T("Button", "Knop"), "switch": T("Switch", "Schakelaar"), "script": T("Script", "Script"),
                 "none": T("None (plan and notify only)", "Geen (alleen plannen en melden)")},
    "ev_mode": {"off": T("Off", "Uit"), "solar": T("Solar only", "Alleen zon"), "min_solar": T("Minimum + solar", "Minimum + zon"),
                "normal": T("Normal", "Normaal"), "fast": T("Fast", "Snel"), "smart": T("Smart (cheapest)", "Slim (goedkoopst)")},
    "profile_shape": {"uniform": T("Even", "Gelijkmatig"), "heat_first": T("Heating first (washers, dishwashers)", "Eerst verwarmen (wasmachine, vaatwasser)")},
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
    },
    "time": {"ev_departure": (T("Departure", "Vertrek"), None)},
    "datetime": {"appliance_finish_by": (T("Ready by", "Klaar om"), None)},
    "switch": {"control_active": (T("Control devices", "Apparaten aansturen"), None),
               "appliance_auto_schedule": (T("Plan automatically", "Automatisch plannen"), None)},
    "button": {"replan": (T("Plan now", "Nu plannen"), None), "appliance_schedule": (T("Plan run", "Inplannen"), None),
               "appliance_cancel": (T("Cancel", "Annuleren"), None)},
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
}


def step(keys, lang, title, desc=None):
    i = L[lang]
    out = {"title": title[i], "data": {k: F[k][i] for k in keys}}
    d = {k: F[k][i + 2] for k in keys if F[k][i + 2]}
    if d:
        out["data_description"] = d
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

    def sub(name, fields, extra_abort=None):
        user = step(["preset", "device_id"], lang, name,
                    ("Choose a known device to fill in the entities automatically, or 'Other / manual'.",
                     "Kies een bekend apparaat om de entiteiten automatisch in te vullen, of 'Overig / handmatig'."))
        d = {
            "initiate_flow": {"user": t(("Add " + name[0].lower(), name[1] + " toevoegen")),
                              "reconfigure": t(("Edit " + name[0].lower(), name[1] + " wijzigen"))},
            "entry_type": t(name),
            "step": {"user": user, "details": step(fields, lang, name)},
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
            "appliance": sub(("Appliance", "Apparaat"), APP),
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
