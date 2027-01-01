/*!
 * homeems-ev-report-card — part of the HomeEMS integration for Home Assistant
 * EV charging reimbursement reports (PDF / Excel) from Home Assistant history.
 * Single file, no external dependencies. Generated from frontend_src/ — do not edit.
 */
(() => {
'use strict';
/* ---- i18n.js ---- */
/* ==========================================================================
 * I18N — the texts of the card and its exports. The English text is the key;
 * a language without a translation of a text shows the English. {name} is a
 * placeholder. The notes of the engine (English, with numbers in them) are
 * translated by pattern (L.msg).
 * ========================================================================== */
const I18n = (() => {
  'use strict';
  const NL = {
    // file name and titles
    'EV_Charging_Report': 'EV_Laadrapport',
    'EV Charging Reports': 'EV-laadrapporten',
    'EV CHARGING REIMBURSEMENT REPORT': 'DECLARATIE LAADKOSTEN EV',
    'EV Charging Reimbursement Report': 'Declaratie laadkosten EV',
    'EV Charging Report': 'EV-laadrapport',
    'Report': 'Rapport',
    // loading and errors
    'Select a valid period.': 'Kies een geldige periode.',
    'Could not load history: ': 'Geschiedenis laden mislukt: ',
    'No energy meter for this report. Choose the charger, or set entities.energy in the card configuration.': 'Geen energiemeter voor dit rapport. Kies de laadpaal, of stel entities.energy in de kaartconfiguratie in.',
    'The Variable and Fixed+ tariffs need a price entity. Set entities.price in the card configuration, or use the Fixed tariff.': 'De tarieven Variabel en Vast+ hebben een prijsentiteit nodig. Stel entities.price in de kaartconfiguratie in, of gebruik het vaste tarief.',
    'Entity {e} ({k}) does not exist.': 'Entiteit {e} ({k}) bestaat niet.',
    'Entity {e} ({k}) does not exist and is ignored.': 'Entiteit {e} ({k}) bestaat niet en wordt genegeerd.',
    'Energy entity {e} has unit "{u}"; expected kWh, Wh or MWh.': 'Energie-entiteit {e} heeft eenheid "{u}"; verwacht kWh, Wh of MWh.',
    'Power entity unit "{u}" not supported (W or kW); power is ignored.': 'Eenheid "{u}" van de vermogensentiteit wordt niet ondersteund (W of kW); het vermogen wordt genegeerd.',
    'Price entity {e} has unit "{u}"; expected {c}/kWh, ct/kWh or {c}/MWh. Set settings.price_unit if the sensor has no or another unit.': 'Prijsentiteit {e} heeft eenheid "{u}"; verwacht {c}/kWh, ct/kWh of {c}/MWh. Stel settings.price_unit in als de sensor geen of een andere eenheid heeft.',
    'Energy entity has state_class "{s}"; a cumulative (total_increasing) meter is expected.': 'De energie-entiteit heeft state_class "{s}"; verwacht wordt een oplopende meter (total_increasing).',
    'Some recorded prices have an unknown unit and are treated as missing.': 'Sommige opgeslagen prijzen hebben een onbekende eenheid en tellen als ontbrekend.',
    'The prices are around {p} {c}/kWh after conversion: check the price unit (ct/kWh?).': 'De prijzen liggen na omrekening rond {p} {c}/kWh: controleer de prijseenheid (ct/kWh?).',
    'No energy history in this period.': 'Geen energiegeschiedenis in deze periode.',
    "Before {a} only Home Assistant's hourly statistics exist: session times there are rounded to the hour and the price is the hourly mean. Up to {b} the 5-minute statistics are used (times to 5 minutes).": 'Vóór {a} bestaan alleen de uurstatistieken van Home Assistant: sessietijden zijn daar op het uur afgerond en de prijs is het uurgemiddelde. Tot {b} worden de 5-minutenstatistieken gebruikt (tijden op 5 minuten).',
    'Before {a} the 5-minute statistics are used (the detailed history starts later): session times there are rounded to 5 minutes.': 'Vóór {a} worden de 5-minutenstatistieken gebruikt (de gedetailleerde geschiedenis begint later): sessietijden zijn daar op 5 minuten afgerond.',
    'Selected period extends beyond the data contained in the imported archive.': 'De gekozen periode valt deels buiten de gegevens in het geïmporteerde archief.',
    'Loading history… {a}/{b}': 'Geschiedenis laden… {a}/{b}',
    'Loading…': 'Laden…',
    'Export failed: ': 'Exporteren mislukt: ',
    'Not a charging report archive.': 'Dit is geen laadrapport-archief.',
    'Archive integrity check FAILED: the data was modified after export. Reports from this archive are marked as estimate.': 'Integriteitscontrole van het archief MISLUKT: de gegevens zijn na het exporteren gewijzigd. Rapporten uit dit archief worden als schatting gemarkeerd.',
    'Archive integrity check failed.': 'Integriteitscontrole van het archief mislukt.',
    'Import failed: ': 'Importeren mislukt: ',
    'Logo too large (max 400 kB).': 'Logo te groot (max. 400 kB).',
    // header, tiles
    'Archive': 'Archief',
    'Live': 'Live',
    'Reload history': 'Geschiedenis opnieuw laden',
    'Export data archive (JSON)': 'Gegevensarchief exporteren (JSON)',
    'Import data archive (JSON)': 'Gegevensarchief importeren (JSON)',
    'Total Energy': 'Totale energie',
    'Total Costs': 'Totale kosten',
    'price known for {p}% of the kWh': 'prijs bekend voor {p}% van de kWh',
    'Average Price': 'Gemiddelde prijs',
    'Charging Sessions': 'Laadsessies',
    // period
    'Charger': 'Laadpaal',
    'Choose a charger…': 'Kies een laadpaal…',
    'Report period': 'Rapportperiode',
    'Month': 'Maand',
    'Custom period': 'Eigen periode',
    'Year': 'Jaar',
    'Current month': 'Deze maand',
    'Previous month': 'Vorige maand',
    'Start date': 'Begindatum',
    'Start time': 'Begintijd',
    'End date': 'Einddatum',
    'End time': 'Eindtijd',
    '00:00 = end of day': '00:00 = einde van de dag',
    'Charging tag': 'Laadpas',
    'Report for': 'Rapport voor',
    'Cars': "Auto's",
    'Charging tags': 'Laadpassen',
    "Only the energy counted on the meters of this car's tags ({t}); each session shows its tag.": 'Alleen de energie op de meters van de laadpassen van deze auto ({t}); bij elke laadbeurt staat met welke laadpas.',
    'All sessions': 'Alle sessies',
    'Name of this tag': 'Naam van deze laadpas',
    "Only the energy counted on this tag's own meter ({t}).": 'Alleen de energie op de eigen teller van deze laadpas ({t}).',
    // tariff
    'Tariff': 'Tarief',
    'Fixed': 'Vast',
    'Fixed+': 'Vast+',
    'Variable': 'Variabel',
    'Fixed tariff': 'Vast tarief',
    'Minimum above session peak': 'Minimaal boven de sessiepiek',
    'Markup': 'Opslag',
    'Fixed markup': 'Vaste opslag',
    'Negative prices': 'Negatieve prijzen',
    'Pass on as credit': 'Verrekenen als tegoed',
    'Count as €0': 'Tellen als € 0',
    'Cost = kWh × €{p}. The dynamic price is not used.': 'Kosten = kWh × € {p}. De dynamische prijs wordt niet gebruikt.',
    'Per session: tariff = max(€{p}, highest quarter price while charging + €{m}).': 'Per sessie: tarief = max(€ {p}, hoogste kwartierprijs tijdens het laden + € {m}).',
    'Per quarter: effective price = price + |price| × {p}% + €{f}. Average is energy-weighted.': 'Per kwartier: effectieve prijs = prijs + |prijs| × {p}% + € {f}. Het gemiddelde is gewogen naar energie.',
    // price composition
    'Price composition': 'Prijsopbouw',
    'All-in consumer price': 'All-in consumentenprijs',
    'Market / partial price': 'Markt- / deelprijs',
    'Includes VAT': 'Inclusief btw',
    'VAT': 'Btw',
    'Includes energy tax': 'Inclusief energiebelasting',
    'Energy tax (excl. VAT)': 'Energiebelasting (excl. btw)',
    'Includes supplier markup': 'Inclusief opslag leverancier',
    'Supplier markup (excl. VAT)': 'Opslag leverancier (excl. btw)',
    'The price entity is treated as the full consumer price (incl. VAT, energy tax and supplier markup). Nothing is added.': 'De prijsentiteit geldt als de volledige consumentenprijs (incl. btw, energiebelasting en opslag leverancier). Er wordt niets bij opgeteld.',
    '+ supplier markup €{v}': '+ opslag leverancier € {v}',
    '+ energy tax €{v}': '+ energiebelasting € {v}',
    'then × (1 + {v}% VAT)': 'dan × (1 + {v}% btw)',
    'Consumer price = entity price {x}.': 'Consumentenprijs = prijs van de entiteit {x}.',
    '(all components included)': '(alle onderdelen inbegrepen)',
    // report details
    'Report details': 'Rapportgegevens',
    'Employee name': 'Naam werknemer',
    'Employee': 'Werknemer',
    'Employer': 'Werkgever',
    'Charging location': 'Laadlocatie',
    'Report number': 'Rapportnummer',
    'Charger identification': 'Identificatie laadpaal',
    'Vehicle': 'Voertuig',
    'Meter manufacturer': 'Fabrikant meter',
    'Meter model': 'Type meter',
    'Meter serial number': 'Serienummer meter',
    'Meter serial': 'Serienummer meter',
    'Meter': 'Meter',
    'Company logo URL': 'URL bedrijfslogo',
    'Energy meter is MID certified (I confirm)': 'Energiemeter is MID-gecertificeerd (ik bevestig dit)',
    'Show the logo of the charger integration': 'Logo van de laadpaal-integratie tonen',
    'Replace uploaded logo': 'Geüpload logo vervangen',
    'Upload logo': 'Logo uploaden',
    'Remove logo': 'Logo verwijderen',
    // options
    'Report Options': 'Rapportopties',
    'Include Charging Graphs': 'Laadgrafieken opnemen',
    'Include Quarter-Hour Details': 'Kwartierdetails opnemen',
    'Include Session Start/End Times': 'Begin- en eindtijden van sessies opnemen',
    'Include Price Calculations': 'Prijsberekening opnemen',
    'Summary Only': 'Alleen samenvatting',
    'Report language': 'Taal van het rapport',
    'As Home Assistant ({l})': 'Als Home Assistant ({l})',
    // data quality in the card
    'Data quality: not suitable for a definitive report': 'Datakwaliteit: niet geschikt voor een definitief rapport',
    'Data quality notes': 'Opmerkingen over de datakwaliteit',
    '{n} item(s)': '{n} punt(en)',
    '… {n} more (all listed in the exports)': '… nog {n} (allemaal in de exports)',
    // sessions
    'Date': 'Datum',
    'Energy': 'Energie',
    'Avg. price': 'Gem. prijs',
    'Cost': 'Kosten',
    'No charging sessions found in this period.': 'Geen laadsessies gevonden in deze periode.',
    'Total ({n} included)': 'Totaal ({n} meegenomen)',
    'Include in report': 'Opnemen in rapport',
    'partial': 'gedeeltelijk',
    'missing price': 'prijs ontbreekt',
    'I understand the data issues above and accept the report as it is (the notes stay under "Data quality" at the end).': 'Ik begrijp de bovenstaande datakwesties en accepteer het rapport zoals het is (de opmerkingen blijven onder "Datakwaliteit" aan het eind).',
    'Preview': 'Voorbeeld',
    'Download PDF': 'PDF downloaden',
    'Download Excel': 'Excel downloaden',
    'detection': 'detectie',
    'data': 'gegevens',
    'Report preview': 'Voorbeeld van het rapport',
    'Open in new tab': 'Openen in nieuw tabblad',
    'Close': 'Sluiten',
    'Session': 'Sessie',
    'Start – end': 'Begin – einde',
    'Meter start': 'Meterstand begin',
    'Meter end': 'Meterstand einde',
    'Highest price': 'Hoogste prijs',
    'Session tariff (Fixed+)': 'Sessietarief (Vast+)',
    'Detected from': 'Herkend aan',
    'plugged in to unplugged + meter': 'aansluiten tot loskoppelen + meter',
    'charging status + meter': 'laadstatus + meter',
    'charging power + meter': 'laadvermogen + meter',
    'meter readings only': 'alleen meterstanden',
    'Quarter': 'Kwartier',
    'Price': 'Prijs',
    'Effective': 'Effectief',
    'interpolated': 'geïnterpoleerd',
    'missing': 'ontbreekt',
    'Energy per session (kWh)': 'Energie per sessie (kWh)',
    'Energy and price per quarter': 'Energie en prijs per kwartier',
    'kWh per quarter': 'kWh per kwartier',
    'price': 'prijs',
    'power': 'vermogen',
    // editor
    'Empty = automatic ({a}).': 'Leeg = automatisch ({a}).',
    'The HomeEMS charger this report is for (its charging current setpoint sensor): its energy, power and status meters are used. Needed with more than one charger.': 'De HomeEMS-laadpaal waar dit rapport over gaat (de sensor met zijn ingestelde laadstroom): de meters voor energie, vermogen en status daarvan worden gebruikt. Nodig bij meer dan één laadpaal.',
    'Energy meter (kWh, cumulative)': 'Energiemeter (kWh, oplopend)',
    "Total energy meter of the charger (cumulative kWh). Overrides the charger's own meter.": 'Totale energiemeter van de laadpaal (oplopend, kWh). Gaat voor de eigen meter van de laadpaal.',
    'Electricity price': 'Stroomprijs',
    'Price sensor (e.g. the HomeEMS import price), only used for the Variable and Fixed+ tariffs. Units: EUR/kWh, ct/kWh or EUR/MWh.': 'Prijssensor (bijv. de afnameprijs van HomeEMS), alleen gebruikt voor de tarieven Variabel en Vast+. Eenheden: EUR/kWh, ct/kWh of EUR/MWh.',
    'Price unit (when the sensor has none or a wrong one)': 'Prijseenheid (als de sensor er geen of een verkeerde heeft)',
    'From the sensor': 'Van de sensor',
    'Charging power (W) — optional': 'Laadvermogen (W) — optioneel',
    'Improves session detection and gap interpolation.': 'Verbetert het herkennen van sessies en het opvullen van gaten.',
    'Charging status — optional': 'Laadstatus — optioneel',
    'Car / charging state, used when no power sensor is set.': 'Status van auto / laden, gebruikt als er geen vermogenssensor is.',
    'Title': 'Titel',
    'Data sources': 'Gegevensbronnen',
    'Default tariff': 'Standaardtarief',
    'Tariff model': 'Tariefmodel',
    'Fixed price (€/kWh)': 'Vaste prijs (€/kWh)',
    'Energy meter is MID-certified': 'Energiemeter is MID-gecertificeerd',
    // texts of the exports
    'a price was known for {p}% of the energy ({k} kWh without a price; the total cost is a lower bound)': 'een prijs was bekend voor {p}% van de energie ({k} kWh zonder prijs; de totale kosten zijn een ondergrens)',
    '{p}% of the energy was timed by measurements (the meter or the charging power); {k} kWh was spread over meter gaps without them': '{p}% van de energie is in de tijd geplaatst met metingen (de meter of het laadvermogen); {k} kWh is zonder metingen over gaten in de meter verdeeld',
    'Coverage: ': 'Dekking: ',
    'Cost = sum over all quarter-hours of (energy in that quarter-hour × price of that quarter-hour)': 'Kosten = som over alle kwartieren van (energie in dat kwartier × prijs van dat kwartier)',
    ', with markup: effective price = price + |price| × {p} + {f}/kWh': ', met opslag: effectieve prijs = prijs + |prijs| × {p} + {f}/kWh',
    '. The average price is energy-weighted (total cost ÷ total energy).': '. De gemiddelde prijs is gewogen naar energie (totale kosten ÷ totale energie).',
    'Negative prices are counted as zero.': 'Negatieve prijzen tellen als nul.',
    'Negative prices are passed on as credit.': 'Negatieve prijzen worden als tegoed verrekend.',
    'Price data incomplete for this session; the price shown is an estimate.': 'Prijsgegevens onvolledig voor deze sessie; de getoonde prijs is een schatting.',
    'MID Certified': 'MID-gecertificeerd',
    'Energy measured using a MID Certified Meter': 'Energie gemeten met een MID-gecertificeerde meter',
    "Energy measured by the charger's energy meter (MID certification not confirmed).": 'Energie gemeten met de energiemeter van de laadpaal (MID-certificering niet bevestigd).',
    'ESTIMATE — this report contains data quality issues (missing prices, meter gaps or incomplete history). Amounts marked with * are estimates. See "Data quality" at the end of this report.': 'SCHATTING — dit rapport bevat datakwesties (ontbrekende prijzen, gaten in de meter of onvolledige geschiedenis). Bedragen met * zijn schattingen. Zie "Datakwaliteit" aan het eind van dit rapport.',
    'ESTIMATE — this report contains data quality issues (meter gaps or incomplete history). Amounts marked with * are estimates. See "Data quality" at the end of this report.': 'SCHATTING — dit rapport bevat datakwesties (gaten in de meter of onvolledige geschiedenis). Bedragen met * zijn schattingen. Zie "Datakwaliteit" aan het eind van dit rapport.',
    'Generated': 'Gemaakt op',
    'Total Charging Sessions': 'Aantal laadsessies',
    'Total Reimbursement': 'Totale vergoeding',
    'Average price': 'Gemiddelde prijs',
    'Charging sessions': 'Laadsessies',
    'Start': 'Begin',
    'End': 'Einde',
    'Energy (kWh)': 'Energie (kWh)',
    'Max price': 'Max. prijs',
    'Avg €/kWh': 'Gem. €/kWh',
    'Price €/kWh': 'Prijs €/kWh',
    'Total': 'Totaal',
    '¹ Session crosses the report period boundary; only the energy charged within this period is included.': '¹ Sessie loopt over de grens van de rapportperiode; alleen de energie die binnen deze periode is geladen, telt mee.',
    'Charts': 'Grafieken',
    'Energy charged per session (kWh)': 'Geladen energie per sessie (kWh)',
    'Charging cost per session (€)': 'Laadkosten per sessie (€)',
    'Quarter-hour details': 'Kwartierdetails',
    'cost incomplete': 'kosten onvolledig',
    'Base price': 'Basisprijs',
    'Markup %': 'Opslag %',
    'Markup €': 'Opslag €',
    '~ quarter contains energy distributed by interpolation (see Data quality).': '~ kwartier bevat energie die door interpolatie is verdeeld (zie Datakwaliteit).',
    'Calculation method': 'Berekeningswijze',
    'Energy source: cumulative meter readings recorded by Home Assistant. Each increase of the meter reading is assigned to the time between two consecutive readings; consecutive readings less than {m} minutes apart are treated as measured.': 'Energiebron: oplopende meterstanden, vastgelegd door Home Assistant. Elke toename van de meterstand hoort bij de tijd tussen twee opeenvolgende standen; standen die minder dan {m} minuten uit elkaar liggen, gelden als gemeten.',
    'Longer gaps between readings are distributed using recorded charging power (or charging status) and are marked as interpolated. Quarter-hour energies always add up exactly to the meter difference.': 'Langere gaten tussen standen worden verdeeld met het vastgelegde laadvermogen (of de laadstatus) en zijn gemarkeerd als geïnterpoleerd. De energie per kwartier telt altijd precies op tot het verschil in meterstand.',
    'Prices: {p}. The price of a quarter-hour is the price valid at the start of that quarter-hour.': 'Prijzen: {p}. De prijs van een kwartier is de prijs die aan het begin van dat kwartier gold.',
    'dynamic quarter-hour price from Home Assistant': 'dynamische kwartierprijs uit Home Assistant',
    'Cost: energy (kWh) × price per kWh': 'Kosten: energie (kWh) × prijs per kWh',
    'Rounding: calculations use full precision; each session cost is rounded to cents and the total is the sum of the rounded session costs.': 'Afronding: er wordt met volle precisie gerekend; de kosten per sessie worden op centen afgerond en het totaal is de som van de afgeronde sessiekosten.',
    'Data quality': 'Datakwaliteit',
    'No data quality issues detected. All charged quarter-hours have a recorded price and meter readings are continuous.': 'Geen datakwesties gevonden. Alle kwartieren waarin geladen is, hebben een vastgelegde prijs en de meterstanden zijn doorlopend.',
    'No data quality issues detected. Meter readings are continuous.': 'Geen datakwesties gevonden. De meterstanden zijn doorlopend.',
    '… and {n} more (see Excel export).': '… en nog {n} (zie de Excel-export).',
    'Sources': 'Bronnen',
    'Data fingerprint (SHA-256)': 'Vingerafdruk van de gegevens (SHA-256)',
    'Generated with Home Assistant': 'Gemaakt met Home Assistant',
    'Page {i} of {n}': 'Pagina {i} van {n}',
    'price €/kWh': 'prijs €/kWh',
    // Excel
    'Summary': 'Samenvatting',
    'Quarter Details': 'Kwartierdetails',
    'Report Information': 'Rapportinformatie',
    'Report information': 'Rapportinformatie',
    'History': 'Geschiedenis',
    'Coverage': 'Dekking',
    'Entity': 'Entiteit',
    'Period start': 'Begin periode',
    'Period end': 'Einde periode',
    'Total charging sessions': 'Aantal laadsessies',
    'Total energy (kWh)': 'Totale energie (kWh)',
    'Total costs': 'Totale kosten',
    'Costs complete': 'Kosten volledig',
    'No: price missing for part of the energy (total is a lower bound)': 'Nee: prijs ontbreekt voor een deel van de energie (het totaal is een ondergrens)',
    'Yes': 'Ja',
    'yes': 'ja',
    'no': 'nee',
    'Energy with a known price': 'Energie met een bekende prijs',
    'Energy measured (not interpolated)': 'Energie gemeten (niet geïnterpoleerd)',
    'Status': 'Status',
    'ESTIMATE — see Report Information for data quality notes': 'SCHATTING — zie Rapportinformatie voor de opmerkingen over de datakwaliteit',
    'Complete': 'Volledig',
    'Energy measurement': 'Energiemeting',
    'MID certification not confirmed': 'MID-certificering niet bevestigd',
    'Card version': 'Versie kaart',
    'MID certified (confirmed by user)': 'MID-gecertificeerd (bevestigd door gebruiker)',
    'Price markup %': 'Prijsopslag %',
    'Price markup (€/kWh)': 'Prijsopslag (€/kWh)',
    'counted as zero': 'tellen als nul',
    'passed on': 'verrekend',
    'Price (€/kWh)': 'Prijs (€/kWh)',
    'Session pause (min)': 'Pauze tussen sessies (min)',
    'Activity source': 'Bron van activiteit',
    'Overall data quality': 'Datakwaliteit totaal',
    'Session ID': 'Sessie-ID',
    'Highest price (€/kWh)': 'Hoogste prijs (€/kWh)',
    'Average price (€/kWh)': 'Gemiddelde prijs (€/kWh)',
    'Total cost': 'Totale kosten',
    'Interpolated (kWh)': 'Geïnterpoleerd (kWh)',
    'Partial period': 'Gedeeltelijke periode',
    'Detection': 'Herkenning',
    'Notes': 'Opmerkingen',
    'Quarter start': 'Begin kwartier',
    'Quarter end': 'Einde kwartier',
    'of which interpolated': 'waarvan geïnterpoleerd',
    'Base price (€/kWh)': 'Basisprijs (€/kWh)',
    'Markup (€/kWh)': 'Opslag (€/kWh)',
    'Effective price (€/kWh)': 'Effectieve prijs (€/kWh)',
    'Price status': 'Prijsstatus',
    'error': 'fout',
    'warning': 'waarschuwing',
    'info': 'info',
  };
  // the notes of the engine and of the choice of sources: English with numbers, so translated by pattern
  const NL_MSG = [
    [/^Energy meter unavailable from (\S+)(?: to (\S+))?$/, m => `Energiemeter niet beschikbaar vanaf ${m[1]}${m[2] ? ' tot ' + m[2] : ''}`],
    [/^Meter reading decreased by ([\d.]+) kWh at (\S+) \(reset or replaced meter\)\. The step is ignored\.$/, m => `Meterstand ${m[1]} kWh gedaald op ${m[2]} (meter gereset of vervangen). Deze stap wordt genegeerd.`],
    [/^([\d.]+) kWh between (\S+) and (\S+) without charging data; placed in the last (\d+) min before the reading\.$/, m => `${m[1]} kWh tussen ${m[2]} en ${m[3]} zonder laadgegevens; geplaatst in de laatste ${m[4]} min vóór de meterstand.`],
    [/^([\d.]+) kWh across a (\d+) min meter gap distributed using (power|status) history\.$/, m => `${m[1]} kWh over een gat van ${m[2]} min in de meter verdeeld met de geschiedenis van het ${m[3] === 'power' ? 'laadvermogen' : 'laadstatus'}.`],
    [/^Meter step of ([\d.]+) kWh at (\S+) implies ([\d.]+) kW \(> ([\d.]+) kW\)\.$/, m => `Meterstap van ${m[1]} kWh op ${m[2]} betekent ${m[3]} kW (> ${m[4]} kW).`],
    [/^Ignored ([\d.]+) kWh around (\S+) \(below minimum session size of ([\d.]+) kWh\)\.$/, m => `${m[1]} kWh rond ${m[2]} genegeerd (onder de minimale sessiegrootte van ${m[3]} kWh).`],
    [/^Energy at (\S+) was not matched to a charging status\/power period; session built from meter readings only\.$/, m => `Energie op ${m[1]} past niet bij een periode van laadstatus/-vermogen; de sessie is alleen uit meterstanden opgebouwd.`],
    [/^(\d+) charged quarter\(s\) without a price\.$/, m => `${m[1]} geladen kwartier(en) zonder prijs.`],
    [/^Highest session price incomplete: price missing for at least one charged quarter\.$/, () => 'Hoogste sessieprijs onvolledig: de prijs ontbreekt voor minstens één geladen kwartier.'],
    [/^(\d+) quarter\(s\) priced with a value older than (\d+) min\.$/, m => `${m[1]} kwartier(en) geprijsd met een waarde ouder dan ${m[2]} min.`],
    [/^(\d+) quarter\(s\) with a negative price\.$/, m => `${m[1]} kwartier(en) met een negatieve prijs.`],
    [/^([\d.]+) kWh \(([\d.]+)%\) distributed over quarters by interpolation\.$/, m => `${m[1]} kWh (${m[2]}%) door interpolatie over kwartieren verdeeld.`],
    [/^Contains an implausible meter step\.$/, () => 'Bevat een onwaarschijnlijke meterstap.'],
    [/^Quarter sum differs from meter total by ([\d.]+) kWh\.$/, m => `Som van de kwartieren wijkt ${m[1]} kWh af van het metertotaal.`],
    [/^Session crosses the report period boundary; ([\d.]+) kWh falls outside this period and is not counted here\.$/, m => `Sessie loopt over de grens van de rapportperiode; ${m[1]} kWh valt buiten deze periode en telt hier niet mee.`],
    [/^Charger (\S+) \(configured for this report\) does not exist\.$/, m => `Laadpaal ${m[1]} (ingesteld voor dit rapport) bestaat niet.`],
    [/^There are (\d+) chargers: choose the charger for this report\.$/, m => `Er zijn ${m[1]} laadpalen: kies de laadpaal voor dit rapport.`],
    [/^Charger "(.*)" has no energy meter in HomeEMS: set an energy meter \(entities\.energy\) for this report\.$/, m => `Laadpaal "${m[1]}" heeft geen energiemeter in HomeEMS: stel een energiemeter (entities.energy) in voor dit rapport.`],
  ];
  const DICT = { nl: { text: NL, msg: NL_MSG } };

  function lang(code) { return /^nl\b/i.test(String(code || '')) ? 'nl' : 'en'; }
  function make(code) {
    const d = DICT[lang(code)] || null;
    const L = (s, vars) => {
      let t = (d && Object.prototype.hasOwnProperty.call(d.text, s)) ? d.text[s] : s;
      if (vars) t = t.replace(/\{(\w+)\}/g, (all, k) => (vars[k] === undefined || vars[k] === null ? all : String(vars[k])));
      return t;
    };
    // a note made elsewhere (in English): its translation if one of the patterns knows it, else as it is
    L.msg = m => {
      if (!d || typeof m !== 'string') return m;
      if (Object.prototype.hasOwnProperty.call(d.text, m)) return d.text[m];
      for (const [re, f] of d.msg) { const x = re.exec(m); if (x) return f(x); }
      return m;
    };
    L.lang = lang(code);
    return L;
  }
  return { make, lang, DICT };
})();

/* ---- engine.js ---- */
/* ==========================================================================
 * ENGINE — pure calculation code (no DOM, no Home Assistant).
 * All times are epoch milliseconds (UTC). Energy in kWh, power in W,
 * prices in EUR/kWh. Nothing in here rounds except the explicit
 * report-level rounding in buildReport().
 * ========================================================================== */
const Engine = (() => {
  'use strict';

  const Q = 15 * 60 * 1000;           // one price quarter
  const MIN = 60 * 1000;
  const EPS_KWH = 0.0005;             // below half a Wh counts as "no energy"

  const DEFAULTS = {
    session_pause_minutes: 10,        // pauses shorter than this do not split a session
    power_threshold_w: 100,           // power above this = actively charging
    max_spread_minutes: 5,            // meter step spread window when nothing better is known
    max_power_kw: 25,                 // a meter step implying more than this is implausible
    min_session_kwh: 0.05,            // smaller clusters are reported as stray energy
    stale_price_minutes: 60,          // a price older than this for a quarter is suspicious
    large_gap_minutes: 30,            // meter gaps longer than this are reported
    charging_states: ['charging', 'laden', 'lädt', 'laedt', 'ladend', 'charge', '2'],
    // a status in this list means no car is plugged in; any other known status means one is (a session runs
    // from plugging in to unplugging, pauses included)
    unplugged_states: ['idle', '1', 'disconnected', 'not connected', 'not_connected', 'unplugged', 'no car', 'nocar',
      'available', 'ready', 'standby', 'niet verbonden', 'geen auto', 'off', 'false'],
    plug_merge_minutes: 2,            // a status blip shorter than this does not end a plugged-in session
  };

  const floorQ = t => Math.floor(t / Q) * Q;

  /* ---------------------------------------------------------------- units */
  function energyFactor(unit) {
    const u = String(unit || '').trim().toLowerCase();
    if (u === 'kwh') return 1;
    if (u === 'wh') return 0.001;
    if (u === 'mwh') return 1000;
    return null;
  }
  function powerFactor(unit) {
    const u = String(unit || '').trim().toLowerCase();
    if (u === 'w') return 1;
    if (u === 'kw') return 1000;
    return null;
  }
  const isNum = v => v !== null && v !== '' && isFinite(Number(v));
  // Price units -> factor to <currency>/kWh. Accepts EUR/kWh, €/kWh, ct/kWh, c/kWh, cent/kWh, EUR/MWh, €/MWh, EUR/Wh
  // (and the same with the configured currency code or symbol). null: not a price per energy we know; '' (no unit)
  // is not guessed either.
  const CUR_SYMBOLS = { EUR: '€', USD: '$', GBP: '£', CHF: 'chf', SEK: 'kr', NOK: 'kr', DKK: 'kr', PLN: 'zł', CZK: 'kč', HUF: 'ft', JPY: '¥', INR: '₹', RON: 'lei', BGN: 'лв' };
  function priceUnitFactor(unit, currency) {
    const u = String(unit || '').trim().toLowerCase().replace(/\s+/g, '').replace(/^€/, 'eur').replace(/^\u20ac/, 'eur');
    const m = /^([^/]+)\/(k?wh|mwh)$/.exec(u);
    if (!m) return null;
    const cur = String(currency || 'EUR').toLowerCase(), sym = String(CUR_SYMBOLS[String(currency || 'EUR').toUpperCase()] || '').toLowerCase();
    const money = m[1];
    let mf = null;
    if (money === cur || money === 'eur' && cur === 'eur' || (sym && money === sym)) mf = 1;
    else if (['ct', 'c', 'cent', 'cents', 'eurocent', 'eurct', 'p', 'pence', 'öre', 'øre', 'ore', 'gr', 'rp', 'haléř'].includes(money)) mf = 0.01;
    if (mf === null) return null;
    const ef = { wh: 1000, kwh: 1, mwh: 0.001 }[m[2]];
    return mf * ef;
  }
  // Which series a tariff form needs: the fixed compensation is kWh x a fixed price, without a price entity.
  function requiredSeries(model) {
    return { energy: true, price: model === 'variable' || model === 'fixed_plus' };
  }

  /* ------------------------------------------------- normalise HA history */
  // HA history rows: {s|state, lu|last_updated, lc|last_changed, a|attributes}
  function rowTime(r) {
    const v = r.lu ?? r.last_updated ?? r.lc ?? r.last_changed;
    if (typeof v === 'number') return v * 1000;
    return Date.parse(v);
  }
  function rowState(r) { return r.s ?? r.state; }
  function rowAttr(r) { return r.a ?? r.attributes ?? null; }

  function normalizeEnergy(rows, factor) {
    const out = [];
    for (const r of rows || []) {
      const t = rowTime(r), s = rowState(r);
      if (!isFinite(t)) continue;
      const x = isNum(s) ? { t, v: Number(s) * factor } : { t, v: null };
      if (r.h) x.h = r.h === 1 ? 3600000 : r.h;   // from statistics: the length of its period (ms)
      out.push(x);
    }
    return dedupe(out);
  }
  // One car charging with more than one tag (card), each with its own cumulative meter: one meter of them all, each
  // reading the sum of the latest of every meter, labelled with the tag whose meter moved. A step of this meter is the
  // step of that one tag, so every piece (and so every session) knows which tag charged it. `meters`: [{tag, series}]
  // (normalised). A meter before its first reading counts as its first reading; an unavailable reading of one meter
  // of several is skipped (the others go on).
  function mergeMeters(meters) {
    const list = (meters || []).filter(m => m && m.series);
    if (list.length === 1) return list[0].series.map(p => Object.assign({}, p, { tag: list[0].tag }));
    const last = list.map(m => { const f = m.series.find(p => p.v !== null); return f ? f.v : 0; });
    const all = [];
    list.forEach((m, k) => m.series.forEach(p => { if (p.v !== null) all.push({ k, p }); }));
    all.sort((a, b) => a.p.t - b.p.t || a.k - b.k);
    const out = [];
    for (const { k, p } of all) {
      last[k] = p.v;
      const x = { t: p.t, v: last.reduce((a, v) => a + v, 0), tag: list[k].tag };
      if (p.h) x.h = p.h;
      if (out.length && out[out.length - 1].t === p.t) out[out.length - 1] = x; else out.push(x);
    }
    return out;
  }
  function normalizePower(rows, factor) {
    return normalizeEnergy(rows, factor);
  }
  function normalizeStatus(rows, chargingStates) {
    const set = (chargingStates || DEFAULTS.charging_states).map(s => String(s).toLowerCase());
    const out = [];
    for (const r of rows || []) {
      const t = rowTime(r), s = String(rowState(r) ?? '').toLowerCase();
      if (!isFinite(t)) continue;
      const unknown = s === 'unavailable' || s === 'unknown' || s === '';
      out.push({ t, v: unknown ? null : set.includes(s) });
    }
    return dedupe(out);
  }
  // The same status as plugged in (true) / not (false); null when unknown. Only of use when the status says both.
  function normalizePlug(rows, unpluggedStates) {
    const set = (unpluggedStates || DEFAULTS.unplugged_states).map(s => String(s).toLowerCase());
    const out = [];
    for (const r of rows || []) {
      const t = rowTime(r), s = String(rowState(r) ?? '').toLowerCase();
      if (!isFinite(t)) continue;
      const unknown = s === 'unavailable' || s === 'unknown' || s === '';
      out.push({ t, v: unknown ? null : !set.includes(s) });
    }
    const res = dedupe(out);
    return res.some(p => p.v === true) && res.some(p => p.v === false) ? res : null;
  }
  // Prices: the effective start of a price is the block timestamp attribute
  // when present, otherwise the change time snapped back to the quarter
  // boundary when the change happened within 5 minutes after it.
  // opts (optional): { factor: default factor to <currency>/kWh, currency }; a row that carries its own unit is
  // converted with that unit, a row whose unit is unknown has no price (v null, unit_error true).
  function normalizePrice(rows, opts) {
    const out = [];
    const conv = opts ? (opts.factor ?? 1) : 1;
    // in order of time; ``gap``: the moment it became unknown, after a known value (null: known)
    let gap = null, known = null;
    for (const r of (rows || []).slice().sort((x, y) => rowTime(x) - rowTime(y))) {
      const t = rowTime(r), s = rowState(r), a = rowAttr(r) || {};
      if (!isFinite(t)) continue;
      let k = conv, unitError = false;
      if (opts && opts.rowUnits !== false && a.unit_of_measurement) {
        const rf = priceUnitFactor(a.unit_of_measurement, opts.currency);
        if (rf === null) unitError = true; else k = rf;
      }
      let start = null;
      const ts = a.timestamp || (a.full_block && a.full_block.from);
      if (ts && isFinite(Date.parse(ts))) start = Date.parse(ts);
      if (start === null || Math.abs(start - t) > 2 * Q) {
        // a value just after the quarter began counts for the whole quarter; a drop-out from the moment it came, and
        // the value after one from the moment it was back, so neither wipes the price the quarter had
        const f = floorQ(t), has = isNum(s) && !unitError;
        start = !has ? t : (t - f) <= 5 * MIN && !(gap !== null && known !== null && gap >= f) ? f : t;
      }
      if (isNum(s) && !unitError) { known = t; gap = null; } else if (gap === null) gap = t;
      const p = { t: start, v: isNum(s) && !unitError ? Number(s) * k : null, raw_t: t };
      if (unitError) p.unit_error = true;
      out.push(p);
    }
    out.sort((a, b) => a.t - b.t || a.raw_t - b.raw_t);
    // keep the last record per effective start
    const res = [];
    for (const p of out) {
      if (res.length && res[res.length - 1].t === p.t) res[res.length - 1] = p; else res.push(p);
    }
    return res;
  }
  function dedupe(arr) {
    arr.sort((a, b) => a.t - b.t);
    const res = [];
    for (const p of arr) {
      const last = res[res.length - 1];
      if (last && last.t === p.t) { res[res.length - 1] = p; continue; }
      if (last && last.v === p.v) continue;            // unchanged value
      res.push(p);
    }
    return res;
  }

  /* -------------------------------------------- interval helpers (masks) */
  // series of {t, v:bool|null} -> [{s,e}] where v===true
  function boolIntervals(series, endT) {
    const out = [];
    for (let i = 0; i < series.length; i++) {
      if (series[i].v !== true) continue;
      const s = series[i].t;
      const e = i + 1 < series.length ? series[i + 1].t : endT;
      if (e > s) out.push({ s, e });
    }
    return mergeIntervals(out, 0);
  }
  function powerIntervals(series, thresholdW, endT) {
    return boolIntervals(series.map(p => ({ t: p.t, v: p.v === null ? null : p.v > thresholdW })), endT);
  }
  function mergeIntervals(list, gap) {
    const l = list.slice().sort((a, b) => a.s - b.s);
    const out = [];
    for (const iv of l) {
      const last = out[out.length - 1];
      if (last && iv.s - last.e <= gap) last.e = Math.max(last.e, iv.e);
      else out.push({ s: iv.s, e: iv.e });
    }
    return out;
  }
  function clipIntervals(list, s, e) {
    const out = [];
    for (const iv of list) {
      const a = Math.max(iv.s, s), b = Math.min(iv.e, e);
      if (b > a) out.push({ s: a, e: b });
    }
    return out;
  }
  // the integral of power (W·ms) over any [s,e], from a running sum: it is asked for every stretch of charging in a
  // history of many thousands of values
  function powerIntegrator(series) {
    const watts = i => Math.max(0, series[i].v || 0), sums = [0];
    for (let i = 1; i < series.length; i++) sums.push(sums[i - 1] + watts(i - 1) * (series[i].t - series[i - 1].t));
    const until = t => {
      let lo = 0, hi = series.length;   // the last value at or before t
      while (lo < hi) { const mid = (lo + hi) >> 1; if (series[mid].t <= t) lo = mid + 1; else hi = mid; }
      return lo ? sums[lo - 1] + watts(lo - 1) * (t - series[lo - 1].t) : 0;
    };
    return (s, e) => until(e) - until(s);
  }

  /* ------------------------------------------------ energy pieces model
   * A "piece" is energy known to have been delivered within [s,e] with a
   * uniform density. Each meter increment becomes one or more pieces.
   *   kind: 'measured'     consecutive meter readings close together
   *         'interpolated' spread over a longer gap using power/status data
   *         'assumed'      spread over a default window (no supporting data)
   * ------------------------------------------------------------------- */
  // the increments of a finer meter within [s,e]: only steps of at most `spread` (where it measured closely)
  function meterSteps(meter, s, e, spread) {
    const out = [];
    if (!meter || !meter.length) return out;
    // the first reading that can end a step inside [s,e] (the readings are in time order)
    let lo = 0, hi = meter.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (meter[mid].t <= s) lo = mid + 1; else hi = mid; }
    let prev = lo > 0 && meter[lo - 1].v !== null ? meter[lo - 1] : null;
    for (let i = lo; i < meter.length; i++) {
      const m = meter[i];
      if (m.v === null) { prev = null; continue; }
      if (m.t > e + spread) break;
      if (prev && m.v > prev.v && m.t - prev.t <= spread) {
        const a = Math.max(prev.t, s), b = Math.min(m.t, e);
        if (b > a) out.push({ s: a, e: b, kwh: (m.v - prev.v) * (b - a) / (m.t - prev.t) });
      }
      prev = m;
    }
    return out;
  }
  function buildPieces(energy, power, active, opts, issues, meter) {
    const o = Object.assign({}, DEFAULTS, opts);
    const spread = o.max_spread_minutes * MIN;
    const largeGap = o.large_gap_minutes * MIN;
    const pieces = [];
    const byPower = power && power.length ? { on: powerIntervals(power, o.power_threshold_w, Infinity), energy: powerIntegrator(power) } : null;
    let prev = null;
    let lastRateKw = null;             // implied power of the last measured step
    // implied power of the step following index i, when it is a short step
    const nextRate = i => {
      for (let j = i + 1; j < energy.length; j++) {
        if (energy[j].v === null) return null;
        const dt = energy[j].t - energy[j - 1].t, dv = energy[j].v - (energy[j - 1].v ?? NaN);
        if (!(dt > 0) || !(dv > 0)) { if (dv === 0) continue; return null; }
        return dt <= spread ? dv / (dt / 3600000) : null;
      }
      return null;
    };
    // place `dur` ms of charging backwards from `t`, inside the mask when given
    const backFill = (t, from, dur, mask) => {
      const ivs = mask ? clipIntervals(mask, from, t) : [{ s: from, e: t }];
      const out = [];
      let left = dur;
      for (let k = ivs.length - 1; k >= 0 && left > 0; k--) {
        const take = Math.min(left, ivs[k].e - ivs[k].s);
        out.push({ s: ivs[k].e - take, e: ivs[k].e });
        left -= take;
      }
      return left > 1 ? null : out.reverse();
    };
    for (let i = 0; i < energy.length; i++) {
      const p = energy[i];
      if (p.v === null) {
        // a short drop-out loses nothing (the next reading carries the energy); only a long one is worth a note
        let j = i + 1;
        while (j < energy.length && energy[j].v === null) j++;
        const back = j < energy.length ? energy[j].t : null;
        if (prev && (back === null ? true : back - p.t > largeGap) && (i === 0 || energy[i - 1].v !== null))
          issues.push({ level: 'warning', code: 'meter_unavailable', t: p.t,
            msg: 'Energy meter unavailable from ' + iso(p.t) + (back === null ? '' : ' to ' + iso(back)) });
        continue;
      }
      if (!prev) { prev = p; continue; }
      const d = p.v - prev.v;
      if (d < -EPS_KWH && -d < 0.5 * prev.v) {
        // a reading a little low for a moment (some chargers' meters do that): skip it, the meter goes on from prev
        const next = energy.slice(i + 1).find(x => x.v !== null);
        if (next && next.v >= prev.v - EPS_KWH) continue;
      }
      if (d < -EPS_KWH) {
        issues.push({ level: 'error', code: 'meter_decrease', t: p.t,
          msg: `Meter reading decreased by ${(-d).toFixed(3)} kWh at ${iso(p.t)} (reset or replaced meter). The step is ignored.` });
        prev = p; continue;
      }
      if (d <= 0) { prev = p; continue; }
      const gap = p.t - prev.t;
      let made = null;
      // hourly statistics: a meter reading at the end of each hour (unchanged hours dropped), so the step lies in
      // the hour before the reading
      const hourly = !!p.h;
      // timed by a finer meter (the charger's own, while this one counts a tag): the energy of this step where
      // that meter saw it, looking back up to half an hour when this meter reports late or in bursts
      if (!hourly && meter && meter.length) {
        let from = prev.t, fine = meterSteps(meter, from, p.t, spread), fineKwh = fine.reduce((a, x) => a + x.kwh, 0);
        for (let k = 0; k < 30 && fineKwh < 0.9 * d; k++) {
          from -= MIN; fine = meterSteps(meter, from, p.t, spread); fineKwh = fine.reduce((a, x) => a + x.kwh, 0);
        }
        if (fineKwh >= 0.5 * d) made = fine.map(x => ({ s: x.s, e: x.e, kwh: d * x.kwh / fineKwh, kind: 'measured', basis: 'meter' }));
      }
      if (made) {
        // timed above
      } else if (hourly) {
        made = [{ s: Math.max(prev.t, p.t - p.h), e: p.t, kwh: d, kind: 'hourly' }];
      } else if (gap <= spread) {
        made = [{ s: prev.t, e: p.t, kwh: d, kind: 'measured' }];
        lastRateKw = d / (gap / 3600000);
      } else {
        // Large gap. Preference: power history > local charging rate > status mask > assumed.
        if (byPower) {
          const inside = clipIntervals(byPower.on, prev.t, p.t).map(iv => ({ s: iv.s, e: iv.e, share: byPower.energy(iv.s, iv.e) }));
          const total = inside.reduce((s, iv) => s + iv.share, 0);
          if (total > 0) {
            made = inside.map(iv => ({ s: iv.s, e: iv.e, kwh: d * iv.share / total, kind: 'interpolated', basis: 'power' }))
                         .filter(x => x.kwh > 0);
          }
        }
        if (!made) {
          // The meter only logs changes: a long gap followed by a small step
          // usually means "idle, then charging resumed just before p.t".
          // Use the charging rate seen right after (or right before) the gap.
          const rate = nextRate(i) || lastRateKw;
          if (rate && rate > 0.05) {
            const dur = d / rate * 3600000;
            const parts = dur < gap ? backFill(p.t, prev.t, dur, active && active.length ? active : null) : null;
            if (parts && parts.length) {
              const tot = parts.reduce((a, x) => a + x.e - x.s, 0);
              made = parts.map(x => ({ s: x.s, e: x.e, kwh: d * (x.e - x.s) / tot, kind: 'interpolated' }));
            }
          }
        }
        if (!made && active && active.length) {
          const inside = clipIntervals(active, prev.t, p.t);
          const dur = inside.reduce((s, iv) => s + iv.e - iv.s, 0);
          if (dur > 0) made = inside.map(iv => ({ s: iv.s, e: iv.e, kwh: d * (iv.e - iv.s) / dur, kind: 'interpolated' }));
        }
        if (!made) {
          made = [{ s: Math.max(prev.t, p.t - spread), e: p.t, kwh: d, kind: 'assumed' }];
          if (d > 0.01) issues.push({ level: gap > largeGap ? 'warning' : 'info', code: 'gap_assumed', t: p.t,
            msg: `${d.toFixed(3)} kWh between ${iso(prev.t)} and ${iso(p.t)} without charging data; placed in the last ${o.max_spread_minutes} min before the reading.` });
        } else if (gap > largeGap && d > 0.1 && !hourly) {
          issues.push({ level: 'info', code: 'gap_interpolated', t: p.t,
            msg: `${d.toFixed(3)} kWh across a ${Math.round(gap / MIN)} min meter gap distributed using ${power && power.length ? 'power' : 'status'} history.` });
        }
      }
      // plausibility: a meter that reports in bursts (a few seconds apart) gives steps that, taken on their own,
      // imply far more power than the charger can give. The energy is right, only its timing is not: such a
      // piece is stretched back (never before the previous reading) to the charger's maximum power, quietly.
      for (const m of made) {
        if (p.tag) m.tag = p.tag;   // the tag whose meter made this step (one car with more tags)
        const h = (m.e - m.s) / 3600000;
        const kw = h > 0 ? m.kwh / h : Infinity;
        if (kw > o.max_power_kw && m.kwh > 0.05) {
          // back over the readings just before (a burst comes seconds after the one before it), at most the spread
          m.s = Math.max(m.e - o.max_spread_minutes * MIN, Math.min(m.s, m.e - m.kwh / o.max_power_kw * 3600000));
          const kw2 = m.kwh / Math.max(1e-9, (m.e - m.s) / 3600000);
          // still impossible within the spread: a real jump of the meter
          if (kw2 > o.max_power_kw * 1.05) {
            m.implausible = true;
            issues.push({ level: 'error', code: 'implausible_step', t: m.e,
              msg: `Meter step of ${m.kwh.toFixed(3)} kWh at ${iso(m.e)} implies ${kw2.toFixed(1)} kW (> ${o.max_power_kw} kW).` });
          }
        }
        pieces.push(m);
      }
      prev = p;
    }
    return pieces;
  }

  /* ------------------------------------------------------ sessions */
  const lastEnd = (pieces, from) => pieces.reduce((a, p) => Math.max(a, p.e), from);
  function detectSessions(pieces, activity, opts, issues, plugged) {
    const o = Object.assign({}, DEFAULTS, opts);
    const pause = o.session_pause_minutes * MIN;
    let windows;
    if (plugged && plugged.length) {
      // plugged in to unplugged is one session, however often the charging pauses in between
      windows = mergeIntervals(plugged, o.plug_merge_minutes * MIN).map(w => ({ s: w.s, e: w.e, pieces: [], source: 'activity', plug: true }));
    } else if (activity && activity.length) {
      windows = mergeIntervals(activity, pause).map(w => ({ s: w.s, e: w.e, pieces: [], source: 'activity' }));
    } else {
      windows = [];
    }
    const stray = [];
    for (const pc of pieces) {
      const mid = (pc.s + pc.e) / 2;
      const dist = x => mid < x.s ? x.s - mid : mid > x.e ? mid - x.e : 0;
      let w = null;
      for (const x of windows) if (dist(x) <= pause && (!w || dist(x) < dist(w))) w = x;
      if (w) w.pieces.push(pc); else stray.push(pc);
    }
    // stray energy (or everything when no activity source) -> meter-only clusters
    const clusters = [];
    for (const pc of stray.sort((a, b) => a.s - b.s)) {
      const last = clusters[clusters.length - 1];
      if (last && pc.s - last.e <= pause) { last.e = Math.max(last.e, pc.e); last.pieces.push(pc); }
      else clusters.push({ s: pc.s, e: pc.e, pieces: [pc], source: 'meter' });
    }
    const all = windows.concat(clusters).filter(w => w.pieces.length);
    all.sort((a, b) => a.s - b.s);
    const sessions = [];
    for (const w of all) {
      const kwh = w.pieces.reduce((s, p) => s + p.kwh, 0);
      if (kwh < o.min_session_kwh) {
        if (kwh > 0.005) issues.push({ level: 'info', code: 'small_cluster', t: w.s,
          msg: `Ignored ${kwh.toFixed(3)} kWh around ${iso(w.s)} (below minimum session size of ${o.min_session_kwh} kWh).` });
        continue;
      }
      if (w.source === 'meter' && activity && activity.length && !w.pieces.every(p => p.kind === 'hourly')) {
        issues.push({ level: 'warning', code: 'meter_only_session', t: w.s,
          msg: `Energy at ${iso(w.s)} was not matched to a charging status/power period; session built from meter readings only.` });
      }
      const s = w.pieces.reduce((a, p) => Math.min(a, p.s), w.s);
      sessions.push({ start: s, end: lastEnd(w.pieces, w.e), pieces: w.pieces.sort((a, b) => a.s - b.s), source: w.source });
    }
    return sessions;
  }

  /* ---------------------------------------------------- quarter binning */
  // distribute pieces over quarters, optionally clipped to [from,to]
  function toQuarters(pieces, from, to) {
    const map = new Map();
    for (const p of pieces) {
      const dur = p.e - p.s;
      const s = Math.max(p.s, from ?? -Infinity), e = Math.min(p.e, to ?? Infinity);
      if (dur <= 0) {                               // instantaneous: attribute to its quarter
        if (p.e >= (from ?? -Infinity) && p.e <= (to ?? Infinity)) add(map, floorQ(p.e - 1), p.kwh, p.basis || p.kind);
        continue;
      }
      if (e <= s) continue;
      for (let q = floorQ(s); q < e; q += Q) {
        const a = Math.max(q, s), b = Math.min(q + Q, e);
        if (b > a) add(map, q, p.kwh * (b - a) / dur, p.basis || p.kind);
      }
    }
    return [...map.values()].sort((a, b) => a.start - b.start);
  }
  function add(map, q, kwh, kind) {
    let r = map.get(q);
    if (!r) { r = { start: q, end: q + Q, kwh: 0, measured_kwh: 0, interpolated_kwh: 0 }; map.set(q, r); }
    r.kwh += kwh;
    if (kind === 'measured' || kind === 'meter') r.measured_kwh += kwh; else r.interpolated_kwh += kwh;  // meter: timed by a finer meter
    if (kind === 'power') r.by_power_kwh = (r.by_power_kwh || 0) + kwh;
  }

  /* ------------------------------------------------------- pricing */
  function priceAt(prices, q, opts) {
    // last price whose effective start <= q (+1s tolerance)
    let lo = 0, hi = prices.length - 1, idx = -1;
    while (lo <= hi) {
      const m = (lo + hi) >> 1;
      if (prices[m].t <= q + 1000) { idx = m; lo = m + 1; } else hi = m - 1;
    }
    if (idx < 0) return { price: null, status: 'missing' };
    const p = prices[idx];
    if (p.v === null) return { price: null, status: 'unavailable' };
    const staleMin = (opts && opts.stale_price_minutes) || DEFAULTS.stale_price_minutes;
    if (q - p.t > staleMin * MIN) return { price: p.v, status: 'stale', since: p.t };
    return { price: p.v, status: 'ok' };
  }

  // Converts the price entity value into the full consumer price per kWh.
  // price_type 'consumer' : entity already includes everything that is not
  //                         explicitly marked as excluded below.
  // Flags *_included=false add the component on top; VAT is applied last
  // over (base + additions) only when vat_included is false.
  function consumerPrice(base, pc) {
    if (base === null) return null;
    let p = base;
    if (pc.energy_tax_included === false) p += Number(pc.energy_tax_eur_kwh || 0);
    if (pc.supplier_markup_included === false) p += Number(pc.supplier_markup_eur_kwh || 0);
    if (pc.vat_included === false) p *= 1 + Number(pc.vat_percent || 0) / 100;
    return p;
  }

  // Variable-tariff markup. Percentage markup is applied to the absolute
  // value of the price so that it always *raises* the price; for negative
  // prices this reduces the credit instead of enlarging it.
  function applyVariableMarkup(p, pct, fixed) {
    if (p === null) return null;
    return p + Math.abs(p) * (Number(pct) || 0) / 100 + (Number(fixed) || 0);
  }

  /* ------------------------------------------------------ the report */
  function round(v, d) { const f = Math.pow(10, d); return Math.round((v + Number.EPSILON * Math.sign(v)) * f) / f; }

  function priceSession(session, prices, tariff, pc, opts) {
    const quarters = toQuarters(session.pieces);   // full session (for VAST+ max)
    for (const q of quarters) {
      const r = priceAt(prices, q.start, opts);
      q.base_raw = r.price; q.price_status = r.status;
      q.base = consumerPrice(r.price, pc);
    }
    const charged = quarters.filter(q => q.kwh > EPS_KWH);
    const known = charged.filter(q => q.base !== null);
    const maxPrice = known.length ? Math.max(...known.map(q => q.base)) : null;
    return { quarters, maxPrice, missingMax: known.length !== charged.length };
  }

  function costQuarter(q, tariff, sessionTariff) {
    if (tariff.model === 'fixed') return { eff: Number(tariff.fixed_price), cost: q.kwh * Number(tariff.fixed_price) };
    if (tariff.model === 'fixed_plus') return { eff: sessionTariff, cost: sessionTariff === null ? null : q.kwh * sessionTariff };
    let base = q.base;
    if (base === null) return { eff: null, cost: null };
    if (tariff.negative_prices === 'zero' && base < 0) base = 0;
    const eff = applyVariableMarkup(base, tariff.variable_markup_percent, tariff.variable_markup_fixed);
    return { eff, cost: q.kwh * eff };
  }

  /**
   * buildReport — the single entry point.
   * input = { energy, power, status, price } normalised series
   * period = { from, to } epoch ms
   * tariff = { model:'fixed'|'fixed_plus'|'variable', fixed_price, fixed_plus_margin,
   *            variable_markup_percent, variable_markup_fixed, negative_prices:'pass'|'zero' }
   * pc = price composition flags (see consumerPrice)
   */
  function buildReport(input, period, tariff, pc, opts, excluded) {
    const o = Object.assign({}, DEFAULTS, opts);
    const issues = [];
    const lastE = (input.energy || [])[(input.energy || []).length - 1];
    const endT = Math.max(period.to, lastE ? lastE.t : 0);
    let activity = null, activitySource = 'meter';
    if (input.status && input.status.some(p => p.v === true)) {
      activity = boolIntervals(input.status, endT); activitySource = 'status';
    } else if (input.power && input.power.length) {
      activity = powerIntervals(input.power, o.power_threshold_w, endT); activitySource = 'power';
    }
    const pieces = buildPieces(input.energy || [], input.power, activity, o, issues, input.meter);
    const plugged = input.plug && input.plug.some(p => p.v === true) ? boolIntervals(input.plug, endT) : null;
    const sessionsAll = detectSessions(pieces, activity, o, issues, plugged);
    // still plugged in, or still charging: the session runs to its last energy so far, not to the end of the data
    const byPlug = !!(plugged && plugged.length), runs = byPlug ? plugged : activity || [], open = runs[runs.length - 1];
    const series = byPlug ? input.plug : activitySource === 'status' ? input.status : input.power, last = series && series[series.length - 1];
    const on = last && (last.v === true || last.v > o.power_threshold_w);
    const lastS = sessionsAll[sessionsAll.length - 1];
    if (open && on && open.e === endT && lastS && lastS.end >= open.s && lastS.start <= open.e) lastS.end = lastEnd(lastS.pieces, lastS.start);
    const prices = input.price || [];
    const sessions = [];
    for (const s of sessionsAll) {
      if (s.end <= period.from || s.start >= period.to) continue;
      const id = sessionId(s);
      const priced = priceSession(s, prices, tariff, pc, o);
      const margin = Number(tariff.fixed_plus_margin ?? 0.05);
      const sessionTariff = tariff.model === 'fixed_plus'
        ? (priced.maxPrice === null ? null : Math.max(Number(tariff.fixed_price), priced.maxPrice + margin))
        : null;
      // quarters inside the report period only
      const inQ = toQuarters(s.pieces, period.from, period.to);
      const qIndex = new Map(priced.quarters.map(q => [q.start, q]));
      const qs = inQ.map(q => {
        const full = qIndex.get(q.start) || {};
        const r = Object.assign({}, q, { base_raw: full.base_raw ?? null, base: full.base ?? null, price_status: full.price_status || 'missing' });
        const c = costQuarter(r, tariff, sessionTariff);
        r.effective = c.eff; r.cost = c.cost;
        r.markup_percent = tariff.model === 'variable' ? Number(tariff.variable_markup_percent || 0) : 0;
        r.markup_fixed = tariff.model === 'variable' ? Number(tariff.variable_markup_fixed || 0) : 0;
        return r;
      });
      const kwhFull = s.pieces.reduce((a, p) => a + p.kwh, 0);
      const kwh = qs.reduce((a, q) => a + q.kwh, 0);
      const sumCheck = Math.abs(toQuarters(s.pieces).reduce((a, q) => a + q.kwh, 0) - kwhFull);
      const missing = qs.filter(q => q.kwh > EPS_KWH && q.cost === null);
      const stale = qs.filter(q => q.kwh > EPS_KWH && q.price_status === 'stale');
      const negative = qs.filter(q => q.kwh > EPS_KWH && q.base !== null && q.base < 0);
      const interpolated = qs.reduce((a, q) => a + q.interpolated_kwh, 0);
      const byPower = qs.reduce((a, q) => a + (q.by_power_kwh || 0), 0);
      const flags = [];
      if (missing.length) flags.push({ level: 'error', code: 'missing_price', msg: `${missing.length} charged quarter(s) without a price.` });
      if (tariff.model === 'fixed_plus' && priced.missingMax) flags.push({ level: 'error', code: 'missing_price_max', msg: 'Highest session price incomplete: price missing for at least one charged quarter.' });
      if (stale.length) flags.push({ level: 'info', code: 'stale_price', msg: `${stale.length} quarter(s) priced with a value older than ${o.stale_price_minutes} min.` });
      if (negative.length) flags.push({ level: 'info', code: 'negative_price', msg: `${negative.length} quarter(s) with a negative price.` });
      // spread by the measured power is as good as measured for the quarters: a note, not a warning
      if (interpolated > 0.01) flags.push({ level: (interpolated - byPower) / Math.max(kwh, 1e-9) > 0.1 ? 'warning' : 'info', code: 'interpolated', msg: `${interpolated.toFixed(3)} kWh (${(100 * interpolated / Math.max(kwh, 1e-9)).toFixed(1)}%) distributed over quarters by interpolation.` });
      if (s.pieces.some(p => p.implausible)) flags.push({ level: 'error', code: 'implausible', msg: 'Contains an implausible meter step.' });
      if (sumCheck > 1e-6) flags.push({ level: 'error', code: 'sum_check', msg: `Quarter sum differs from meter total by ${sumCheck.toFixed(6)} kWh.` });
      const partial = Math.abs(kwhFull - kwh) > EPS_KWH;
      if (partial && kwh <= EPS_KWH) continue; // all of its energy came in the other period
      if (partial) flags.push({ level: 'info', code: 'partial', msg: `Session crosses the report period boundary; ${(kwhFull - kwh).toFixed(3)} kWh falls outside this period and is not counted here.` });

      // meter readings of the counted part
      // the tags that charged it (a report per car: its tags each have their own meter); the readings are those of
      // its tag's own meter, none when it charged with more than one
      const tags = [...new Set(s.pieces.map(p => p.tag).filter(Boolean))];
      const own = input.tagMeters ? (tags.length === 1 ? input.tagMeters[tags[0]] : null) : input.energy;
      const startReading = own ? meterAt(own, Math.max(s.start, period.from), 'before') : null;
      const meterStart = startReading;
      const kwhR = round(kwh, 3);
      const meterEnd = meterStart === null ? null : meterStart + kwh;
      const costRaw = qs.some(q => q.kwh > EPS_KWH && q.cost === null) ? null : qs.reduce((a, q) => a + (q.cost || 0), 0);
      const cost = costRaw === null ? null : round(costRaw, 2);
      const peakBase = qs.filter(q => q.kwh > EPS_KWH && q.base !== null).reduce((m, q) => Math.max(m, q.base), -Infinity);
      sessions.push({
        id,
        start: Math.max(s.start, period.from), end: Math.min(s.end, period.to),
        session_start: s.start, session_end: s.end,
        source: s.source, tags,
        kwh, kwh_rounded: kwhR, kwh_full_session: kwhFull,
        meter_start: meterStart, meter_end: meterEnd,
        max_price: isFinite(peakBase) ? peakBase : null,
        max_price_session: priced.maxPrice,
        session_tariff: sessionTariff,
        cost_raw: costRaw, cost,
        avg_price: cost === null || kwh <= EPS_KWH ? null : costRaw / kwh,
        quarters: qs, flags, partial,
        excluded: !!(excluded && excluded.includes(id)),
      });
    }
    // Totals: sum of rounded session costs so the report adds up line by line.
    const included = sessions.filter(s => !s.excluded);
    const totalKwh = included.reduce((a, s) => a + s.kwh, 0);
    const complete = included.every(s => s.cost !== null);
    const totalCost = round(included.reduce((a, s) => a + (s.cost || 0), 0), 2);
    // coverage: the energy with a known price, and the energy that was measured rather than interpolated
    const qsum = fn => included.reduce((a, s) => a + s.quarters.reduce((b, q) => b + fn(q), 0), 0);
    const kwhPriced = qsum(q => (q.cost === null ? 0 : q.kwh));
    const kwhInterp = qsum(q => Math.max(0, Math.min(q.kwh, q.interpolated_kwh || 0)));
    // of which spread by the measured charging power (readings seconds apart): its timing is measured too
    const kwhByPower = qsum(q => Math.max(0, Math.min(q.kwh, q.interpolated_kwh || 0, q.by_power_kwh || 0)));
    const kwhEstimated = Math.max(0, kwhInterp - kwhByPower);
    // Gather severity
    const sessionErrors = included.flatMap(s => s.flags.filter(f => f.level === 'error').map(f => Object.assign({ session: s.id }, f)));
    const level = (issues.some(i => i.level === 'error') || sessionErrors.length) ? 'error'
      : (issues.some(i => i.level === 'warning') || included.some(s => s.flags.some(f => f.level === 'warning'))) ? 'warning' : 'ok';
    return {
      period, tariff, price_composition: pc, options: o,
      activity_source: plugged ? 'plug' : activitySource,
      sessions,
      totals: {
        sessions: included.length,
        kwh: totalKwh,
        kwh_rounded: round(totalKwh, 3),
        cost: complete ? totalCost : null,
        cost_partial: totalCost,
        avg_price: complete && totalKwh > EPS_KWH ? totalCost / totalKwh : null,
        kwh_priced: kwhPriced,
        kwh_interpolated: kwhInterp, kwh_by_power: kwhByPower, kwh_estimated: kwhEstimated,
        price_coverage: totalKwh > EPS_KWH ? Math.max(0, Math.min(1, kwhPriced / totalKwh)) : null,
        // the share of the energy whose timing (quarter, price) comes from measurements: a meter or the charging power
        measured_coverage: totalKwh > EPS_KWH ? Math.max(0, Math.min(1, 1 - kwhEstimated / totalKwh)) : null,
        cost_complete: complete,
      },
      issues, quality: level,
    };
  }

  function meterAt(series, t, mode) {
    let v = null;
    for (const p of series || []) { if (p.t <= t) { if (p.v !== null) v = p.v; } else break; }
    if (v === null && mode === 'before') {
      const first = (series || []).find(p => p.v !== null);
      v = first ? first.v : null;
    }
    return v;
  }

  function sessionId(s) {
    // stable id: start rounded to minute, base36
    return 'S' + Math.round(s.start / MIN).toString(36).toUpperCase();
  }

  function iso(t) { return new Date(t).toISOString().replace('.000Z', 'Z'); }

  /* ------------------------------------------------------- time zones */
  // Offset (ms) of a zone at a UTC instant.
  function tzOffset(t, tz) {
    const dtf = new Intl.DateTimeFormat('en-GB', { timeZone: tz, hourCycle: 'h23',
      year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' });
    const parts = Object.fromEntries(dtf.formatToParts(new Date(t)).map(p => [p.type, p.value]));
    const asUtc = Date.UTC(+parts.year, +parts.month - 1, +parts.day, +parts.hour, +parts.minute, +parts.second);
    return asUtc - Math.floor(t / 1000) * 1000;
  }
  // Local wall time in tz -> UTC epoch ms (handles DST). Policy for the clock changes: a wall time that occurs
  // twice (autumn, 02:30 in Amsterdam) is its first occurrence; a wall time that does not exist (spring, 02:30) moves
  // forward by the length of the gap (03:30 summer time).
  function zonedToUtc(y, mo, d, h, mi, tz) {
    const guess = Date.UTC(y, mo - 1, d, h || 0, mi || 0);
    const offs = [tzOffset(guess - 86400000, tz), tzOffset(guess + 86400000, tz), tzOffset(guess, tz)];
    const hits = [...new Set(offs)].map(o => guess - o).filter(t => {
      const p = localParts(t, tz);
      return Date.UTC(p.y, p.mo - 1, p.d, p.h, p.mi) === guess;
    });
    if (hits.length) return Math.min(...hits);
    return guess - Math.min(...offs);   // in the gap: the offset from before it
  }
  // The local calendar date after y-mo-d (no 86 400 s steps: days of 23 and 25 hours).
  function nextLocalDate(y, mo, d) {
    const n = new Date(Date.UTC(y, mo - 1, d + 1));
    return { y: n.getUTCFullYear(), mo: n.getUTCMonth() + 1, d: n.getUTCDate() };
  }
  // A custom report period from local dates and times; an end time of 00:00 (or none) means the end of the end
  // date, i.e. midnight starting the next local date.
  function customRange(fromDate, fromTime, toDate, toTime, tz) {
    if (!fromDate || !toDate) return null;
    const ymd = x => String(x).split('-').map(Number), hm = x => String(x || '00:00').split(':').map(Number);
    const [fy, fmo, fd] = ymd(fromDate), [fh, fmi] = hm(fromTime);
    let [ty, tmo, td] = ymd(toDate);
    const [th, tmi] = hm(toTime);
    if (![fy, fmo, fd, fh, fmi, ty, tmo, td, th, tmi].every(Number.isFinite)) return null;
    if (!toTime || (th === 0 && tmi === 0)) ({ y: ty, mo: tmo, d: td } = nextLocalDate(ty, tmo, td));
    const from = zonedToUtc(fy, fmo, fd, fh, fmi, tz), to = zonedToUtc(ty, tmo, td, th, tmi, tz);
    return to > from ? { from, to } : null;
  }
  function localParts(t, tz) {
    const dtf = new Intl.DateTimeFormat('en-GB', { timeZone: tz, hourCycle: 'h23',
      year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' });
    const p = Object.fromEntries(dtf.formatToParts(new Date(t)).map(x => [x.type, x.value]));
    return { y: +p.year, mo: +p.month, d: +p.day, h: +p.hour, mi: +p.minute, s: +p.second };
  }
  function monthRange(y, mo, tz) {
    const from = zonedToUtc(y, mo, 1, 0, 0, tz);
    const ny = mo === 12 ? y + 1 : y, nm = mo === 12 ? 1 : mo + 1;
    return { from, to: zonedToUtc(ny, nm, 1, 0, 0, tz) };
  }

  /* ---------------------------------------------------------- SHA-256
   * crypto.subtle is unavailable on plain-http Home Assistant, so a small
   * implementation is included for archive integrity hashes. */
  function sha256(str) {
    const bytes = new TextEncoder().encode(str);
    const K = [0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];
    let h0=0x6a09e667,h1=0xbb67ae85,h2=0x3c6ef372,h3=0xa54ff53a,h4=0x510e527f,h5=0x9b05688c,h6=0x1f83d9ab,h7=0x5be0cd19;
    const l = bytes.length, nBlocks = ((l + 9 + 63) >> 6);
    const w = new Uint32Array(nBlocks * 16);
    for (let i = 0; i < l; i++) w[i >> 2] |= bytes[i] << (24 - (i % 4) * 8);
    w[l >> 2] |= 0x80 << (24 - (l % 4) * 8);
    w[nBlocks * 16 - 1] = (l * 8) >>> 0;
    w[nBlocks * 16 - 2] = Math.floor(l * 8 / 0x100000000);
    const W = new Uint32Array(64);
    const r = (x, n) => (x >>> n) | (x << (32 - n));
    for (let b = 0; b < nBlocks; b++) {
      for (let i = 0; i < 16; i++) W[i] = w[b * 16 + i];
      for (let i = 16; i < 64; i++) {
        const s0 = r(W[i-15],7) ^ r(W[i-15],18) ^ (W[i-15] >>> 3);
        const s1 = r(W[i-2],17) ^ r(W[i-2],19) ^ (W[i-2] >>> 10);
        W[i] = (W[i-16] + s0 + W[i-7] + s1) >>> 0;
      }
      let a=h0,b2=h1,c=h2,d=h3,e=h4,f=h5,g=h6,h=h7;
      for (let i = 0; i < 64; i++) {
        const S1 = r(e,6) ^ r(e,11) ^ r(e,25), ch = (e & f) ^ (~e & g);
        const t1 = (h + S1 + ch + K[i] + W[i]) >>> 0;
        const S0 = r(a,2) ^ r(a,13) ^ r(a,22), maj = (a & b2) ^ (a & c) ^ (b2 & c);
        const t2 = (S0 + maj) >>> 0;
        h=g; g=f; f=e; e=(d + t1) >>> 0; d=c; c=b2; b2=a; a=(t1 + t2) >>> 0;
      }
      h0=(h0+a)>>>0; h1=(h1+b2)>>>0; h2=(h2+c)>>>0; h3=(h3+d)>>>0; h4=(h4+e)>>>0; h5=(h5+f)>>>0; h6=(h6+g)>>>0; h7=(h7+h)>>>0;
    }
    return [h0,h1,h2,h3,h4,h5,h6,h7].map(x => x.toString(16).padStart(8, '0')).join('');
  }

  return {
    Q, MIN, EPS_KWH, DEFAULTS,
    energyFactor, powerFactor, priceUnitFactor, requiredSeries,
    normalizeEnergy, mergeMeters, normalizePower, normalizeStatus, normalizePlug, normalizePrice,
    buildPieces, detectSessions, toQuarters, priceAt, consumerPrice, applyVariableMarkup,
    buildReport, round, tzOffset, zonedToUtc, nextLocalDate, customRange, localParts, monthRange, sha256, floorQ,
  };
})();

/* ---- pdf.js ---- */
/* ==========================================================================
 * PDF — minimal PDF 1.4 writer (A4, Helvetica, vector graphics, JPEG images).
 * Coordinates are in points with the origin at the TOP-LEFT of the page.
 * ========================================================================== */
const PdfDoc = (() => {
  'use strict';
  const W = 595.28, H = 841.89;

  // Helvetica / Helvetica-Bold AFM widths for 32..126
  const HV = [278,278,355,556,556,889,667,191,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,278,278,584,584,584,556,1015,667,667,722,722,667,611,778,722,278,500,667,556,833,722,778,667,778,722,667,611,722,667,944,667,667,611,278,278,278,469,556,333,556,556,500,556,556,278,556,556,222,222,500,222,833,556,556,556,556,333,500,278,556,500,722,500,500,500,334,260,334,584];
  const HB = [278,333,474,556,556,889,722,238,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,333,333,584,584,584,611,975,722,722,722,722,667,611,778,722,278,556,722,611,833,722,778,667,778,722,667,611,722,667,944,667,667,611,333,278,333,584,556,333,556,611,556,611,556,333,611,611,278,278,556,278,889,611,611,611,611,389,556,333,611,556,778,556,556,500,389,280,389,584];
  const EXTRA = { 0x80: [556, 556], 0x95: [350, 350], 0x96: [556, 556], 0x97: [1000, 1000], 0x85: [1000, 1000],
    0x91: [222, 278], 0x92: [222, 278], 0x93: [333, 500], 0x94: [333, 500], 0xB7: [278, 278], 0xB0: [400, 400], 0xA0: [278, 278] };
  const WIN = { 0x20AC: 0x80, 0x201A: 0x82, 0x201E: 0x84, 0x2026: 0x85, 0x2018: 0x91, 0x2019: 0x92, 0x201C: 0x93,
    0x201D: 0x94, 0x2022: 0x95, 0x2013: 0x96, 0x2014: 0x97, 0x2122: 0x99, 0x2265: 0x3E, 0x2264: 0x3C, 0x00D7: 0xD7,
    // as Intl writes numbers: the narrow space of French, the minus of Swedish and Norwegian
    0x202F: 0xA0, 0x2009: 0xA0, 0x2212: 0x2D, 0x2010: 0x2D, 0x2011: 0x2D,
    0x0160: 0x8A, 0x0161: 0x9A, 0x017D: 0x8E, 0x017E: 0x9E, 0x0152: 0x8C, 0x0153: 0x9C, 0x0178: 0x9F, 0x0192: 0x83, 0x2030: 0x89 };
  // letters outside the font: the plain letter without its accent
  const PLAIN = { ł: 'l', Ł: 'L', đ: 'd', Đ: 'D', ı: 'i', ħ: 'h', Ħ: 'H', ŧ: 't', Ŧ: 'T' };

  function encode(str) {
    const out = [];
    for (const ch of String(str)) {
      const c = ch.codePointAt(0);
      if (c >= 32 && c < 127) out.push(c);
      else if (WIN[c] !== undefined) out.push(WIN[c]);
      else if (c >= 0xA0 && c <= 0xFF) out.push(c);
      else if (c === 10 || c === 9) out.push(32);
      else {
        const plain = PLAIN[ch] || ch.normalize('NFD').replace(/[\u0300-\u036f]/g, '');
        if (/^[ -~]+$/.test(plain)) for (const p of plain) out.push(p.charCodeAt(0)); else out.push(63); // '?'
      }
    }
    return out;
  }
  function charWidth(code, bold) {
    if (code >= 32 && code < 127) return (bold ? HB : HV)[code - 32];
    if (EXTRA[code]) return EXTRA[code][bold ? 1 : 0];
    return 556;
  }
  const hex = c => {
    const m = /^#?([0-9a-f]{6})$/i.exec(c || '');
    if (!m) return [0, 0, 0];
    const n = parseInt(m[1], 16);
    return [(n >> 16) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
  };
  const f = n => (Math.round(n * 100) / 100).toString();

  class Pdf {
    constructor(meta) {
      this.meta = meta || {};
      this.pages = [];
      this.images = [];
      this.W = W; this.H = H;
      this.addPage();
    }
    addPage() { this.cur = []; this.pages.push(this.cur); return this; }
    get pageNo() { return this.pages.length; }
    op(s) { this.cur.push(s); }

    textWidth(str, size, bold) {
      return encode(str).reduce((a, c) => a + charWidth(c, bold), 0) * size / 1000;
    }
    // truncate with ellipsis to fit width
    fit(str, size, bold, maxW) {
      str = String(str ?? '');
      if (this.textWidth(str, size, bold) <= maxW) return str;
      while (str.length > 1 && this.textWidth(str + '…', size, bold) > maxW) str = str.slice(0, -1);
      return str + '…';
    }
    wrap(str, size, bold, maxW) {
      const words = String(str ?? '').split(/\s+/);
      const lines = []; let line = '';
      for (const w of words) {
        const t = line ? line + ' ' + w : w;
        if (this.textWidth(t, size, bold) > maxW && line) { lines.push(line); line = w; } else line = t;
      }
      if (line) lines.push(line);
      return lines;
    }
    text(str, x, y, o) {
      o = o || {};
      const size = o.size || 10, bold = !!o.bold;
      const bytes = encode(str);
      let tx = x;
      const w = bytes.reduce((a, c) => a + charWidth(c, bold), 0) * size / 1000;
      if (o.align === 'right') tx = x - w; else if (o.align === 'center') tx = x - w / 2;
      const [r, g, b] = hex(o.color || '#1f2937');
      const esc = bytes.map(c => (c === 40 || c === 41 || c === 92) ? '\\' + String.fromCharCode(c)
        : c < 32 || c > 126 ? '\\' + c.toString(8).padStart(3, '0') : String.fromCharCode(c)).join('');
      this.op(`BT ${f(r)} ${f(g)} ${f(b)} rg /${bold ? 'F2' : 'F1'} ${f(size)} Tf ${f(tx)} ${f(H - y)} Td (${esc}) Tj ET`);
      return w;
    }
    rect(x, y, w, h, o) {
      o = o || {};
      const parts = [];
      if (o.fill) { const [r, g, b] = hex(o.fill); parts.push(`${f(r)} ${f(g)} ${f(b)} rg`); }
      if (o.stroke) { const [r, g, b] = hex(o.stroke); parts.push(`${f(r)} ${f(g)} ${f(b)} RG ${f(o.lw || 0.5)} w`); }
      const rad = Math.min(o.radius || 0, w / 2, h / 2);
      if (rad > 0) {
        const k = 0.5523 * rad, X = x, Y = H - y - h;
        parts.push(`${f(X + rad)} ${f(Y)} m ${f(X + w - rad)} ${f(Y)} l ${f(X + w - rad + k)} ${f(Y)} ${f(X + w)} ${f(Y + rad - k)} ${f(X + w)} ${f(Y + rad)} c`
          + ` ${f(X + w)} ${f(Y + h - rad)} l ${f(X + w)} ${f(Y + h - rad + k)} ${f(X + w - rad + k)} ${f(Y + h)} ${f(X + w - rad)} ${f(Y + h)} c`
          + ` ${f(X + rad)} ${f(Y + h)} l ${f(X + rad - k)} ${f(Y + h)} ${f(X)} ${f(Y + h - rad + k)} ${f(X)} ${f(Y + h - rad)} c`
          + ` ${f(X)} ${f(Y + rad)} l ${f(X)} ${f(Y + rad - k)} ${f(X + rad - k)} ${f(Y)} ${f(X + rad)} ${f(Y)} c h`);
      } else parts.push(`${f(x)} ${f(H - y - h)} ${f(w)} ${f(h)} re`);
      parts.push(o.fill && o.stroke ? 'B' : o.fill ? 'f' : 'S');
      this.op(parts.join(' '));
    }
    line(x1, y1, x2, y2, o) {
      o = o || {};
      const [r, g, b] = hex(o.color || '#d1d5db');
      this.op(`${f(r)} ${f(g)} ${f(b)} RG ${f(o.lw || 0.5)} w ${o.dash ? '[2 2] 0 d ' : ''}${f(x1)} ${f(H - y1)} m ${f(x2)} ${f(H - y2)} l S${o.dash ? ' [] 0 d' : ''}`);
    }
    polyline(pts, o) {
      if (pts.length < 2) return;
      o = o || {};
      const [r, g, b] = hex(o.color || '#2563eb');
      const path = pts.map((p, i) => `${f(p[0])} ${f(H - p[1])} ${i ? 'l' : 'm'}`).join(' ');
      this.op(`${f(r)} ${f(g)} ${f(b)} RG ${f(o.lw || 1)} w 1 j 1 J ${path} S`);
    }
    // jpeg: Uint8Array of a baseline JPEG, pxW/pxH its pixel size
    image(jpeg, pxW, pxH, x, y, w, h) {
      const name = 'Im' + (this.images.length + 1);
      this.images.push({ name, data: jpeg, w: pxW, h: pxH });
      this.op(`q ${f(w)} 0 0 ${f(h)} ${f(x)} ${f(H - y - h)} cm /${name} Do Q`);
    }

    output() {
      const chunks = []; let len = 0;
      const enc = new TextEncoder();
      const push = s => { const b = typeof s === 'string' ? latin1(s) : s; chunks.push(b); len += b.length; };
      const latin1 = s => { const b = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) b[i] = s.charCodeAt(i) & 255; return b; };
      const offsets = [];
      let n = 0;
      const obj = body => { n++; offsets[n] = len; push(`${n} 0 obj\n`); if (typeof body === 'function') body(); else push(body); push('\nendobj\n'); return n; };
      push('%PDF-1.4\n%\xE2\xE3\xCF\xD3\n');
      const catalogId = 1, pagesId = 2;
      n = 2; // reserve 1 & 2
      const f1 = obj('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>');
      const f2 = obj('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>');
      const imgIds = {};
      for (const im of this.images) {
        imgIds[im.name] = obj(() => {
          push(`<< /Type /XObject /Subtype /Image /Width ${im.w} /Height ${im.h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${im.data.length} >>\nstream\n`);
          push(im.data); push('\nendstream');
        });
      }
      const xobj = this.images.length ? `/XObject << ${this.images.map(im => `/${im.name} ${imgIds[im.name]} 0 R`).join(' ')} >>` : '';
      const pageIds = [];
      for (const ops of this.pages) {
        const content = ops.join('\n');
        const cBytes = enc.encode(content).length === content.length ? content : content; // content is ASCII only
        const cid = obj(`<< /Length ${cBytes.length} >>\nstream\n${cBytes}\nendstream`);
        pageIds.push(obj(`<< /Type /Page /Parent ${pagesId} 0 R /MediaBox [0 0 ${f(W)} ${f(H)}] /Resources << /Font << /F1 ${f1} 0 R /F2 ${f2} 0 R >> ${xobj} >> /Contents ${cid} 0 R >>`));
      }
      // plain ASCII as it is, any other text as UTF-16 (in hex, so the file stays ASCII)
      const pdfStr = s => (/[^\x20-\x7e]/.test(s) ? '<FEFF' + Array.from({ length: s.length }, (_, i) => s.charCodeAt(i).toString(16).toUpperCase().padStart(4, '0')).join('') + '>'
        : '(' + s.replace(/[\\()]/g, m => '\\' + m) + ')');
      const infoId = obj(`<< /Producer (HomeEMS EV report card) /Title ${pdfStr(String(this.meta.title || 'Report'))} /Author ${pdfStr(String(this.meta.author || ''))} /CreationDate (D:${new Date().toISOString().replace(/[-:T]/g, '').slice(0, 14)}Z) >>`);
      // catalog and pages tree
      offsets[catalogId] = len; push(`${catalogId} 0 obj\n<< /Type /Catalog /Pages ${pagesId} 0 R >>\nendobj\n`);
      offsets[pagesId] = len; push(`${pagesId} 0 obj\n<< /Type /Pages /Kids [${pageIds.map(i => i + ' 0 R').join(' ')}] /Count ${pageIds.length} >>\nendobj\n`);
      const xref = len;
      let x = `xref\n0 ${n + 1}\n0000000000 65535 f \n`;
      for (let i = 1; i <= n; i++) x += String(offsets[i]).padStart(10, '0') + ' 00000 n \n';
      push(x);
      push(`trailer\n<< /Size ${n + 1} /Root ${catalogId} 0 R /Info ${infoId} 0 R >>\nstartxref\n${xref}\n%%EOF\n`);
      const out = new Uint8Array(len); let o = 0;
      for (const c of chunks) { out.set(c, o); o += c.length; }
      return out;
    }
  }
  return Pdf;
})();

/* ---- xlsx.js ---- */
/* ==========================================================================
 * XLSX — minimal Office Open XML spreadsheet writer (stored ZIP, no deps).
 *
 * sheet = { name, title?, columns:[{header, width, style}], rows:[[...]],
 *           filter?:bool, freeze?:bool, kv?:bool }
 * style: 'text' | 'int' | 'kwh' | 'eur' | 'eur5' | 'pct' | 'datetime' | 'date' | 'time'
 * Date/time cells are passed as {t: epochMs} and written in the given time zone.
 * ========================================================================== */
const XlsxDoc = (() => {
  'use strict';
  const STYLE = { text: 0, header: 1, eur: 2, kwh: 3, eur5: 4, datetime: 5, date: 6, time: 7, bold: 8, title: 9, pct: 10, int: 11, wrap: 12, boldEur: 13, boldKwh: 14, eur3: 15 };

  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]))
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, '');
  const colName = i => { let s = ''; i++; while (i > 0) { const m = (i - 1) % 26; s = String.fromCharCode(65 + m) + s; i = Math.floor((i - 1) / 26); } return s; };

  function serial(t, tz) {
    const p = Engine.localParts(t, tz);
    return (Date.UTC(p.y, p.mo - 1, p.d, p.h, p.mi, p.s) - Date.UTC(1899, 11, 30)) / 86400000;
  }

  function sheetXml(sh, tz) {
    const rows = [];
    let r = 1;
    const cell = (c, v, style) => {
      const ref = colName(c) + r;
      const st = STYLE[style] ?? 0;
      if (v === null || v === undefined || v === '') return st ? `<c r="${ref}" s="${st}"/>` : '';
      if (typeof v === 'object' && v.t !== undefined) {
        if (v.t === null) return '';
        return `<c r="${ref}" s="${st}"><v>${serial(v.t, tz)}</v></c>`;
      }
      if (typeof v === 'number' && isFinite(v)) return `<c r="${ref}" s="${st}"><v>${v}</v></c>`;
      if (typeof v === 'boolean') return `<c r="${ref}" s="${st}" t="b"><v>${v ? 1 : 0}</v></c>`;
      return `<c r="${ref}" s="${st}" t="inlineStr"><is><t xml:space="preserve">${esc(v)}</t></is></c>`;
    };
    let headerRow = 0;
    if (sh.title) { rows.push(`<row r="${r}" ht="22" customHeight="1">${cell(0, sh.title, 'title')}</row>`); r++; r++; }
    if (sh.columns && !sh.kv) {
      headerRow = r;
      rows.push(`<row r="${r}">${sh.columns.map((c, i) => cell(i, c.header, 'header')).join('')}</row>`); r++;
    }
    const firstData = r;
    for (const row of sh.rows) {
      const isTotal = row.__total;
      const cells = row.map((v, i) => {
        let st = row.__styles ? row.__styles[i] : (sh.columns && sh.columns[i] ? sh.columns[i].style : 'text');
        if (isTotal) st = st === 'eur' ? 'boldEur' : st === 'kwh' ? 'boldKwh' : 'bold';
        return cell(i, v, st);
      }).join('');
      rows.push(`<row r="${r}">${cells}</row>`); r++;
    }
    const lastCol = colName(Math.max(0, (sh.columns || []).length - 1));
    const cols = (sh.columns || []).map((c, i) => `<col min="${i + 1}" max="${i + 1}" width="${c.width || 14}" customWidth="1"/>`).join('');
    const pane = sh.freeze && headerRow ? `<sheetViews><sheetView workbookViewId="0"><pane ySplit="${headerRow}" topLeftCell="A${headerRow + 1}" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>`
      : '<sheetViews><sheetView workbookViewId="0"/></sheetViews>';
    const dataRows = sh.rows.filter(x => !x.__total).length;
    const filter = sh.filter && headerRow && dataRows ? `<autoFilter ref="A${headerRow}:${lastCol}${headerRow + dataRows}"/>` : '';
    return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>${pane}<sheetFormatPr defaultRowHeight="15"/>${cols ? `<cols>${cols}</cols>` : ''}<sheetData>${rows.join('')}</sheetData>${filter}<pageMargins left="0.5" right="0.5" top="0.6" bottom="0.6" header="0.3" footer="0.3"/><pageSetup paperSize="9" orientation="landscape" fitToWidth="1" fitToHeight="0"/></worksheet>`;
  }

  const stylesXml = cur => `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="7">
<numFmt numFmtId="164" formatCode="&quot;${esc(cur)}&quot;\\ #,##0.00;[Red]&quot;${esc(cur)}&quot;\\ -#,##0.00"/>
<numFmt numFmtId="165" formatCode="#,##0.000"/>
<numFmt numFmtId="166" formatCode="&quot;${esc(cur)}&quot;\\ #,##0.00000"/>
<numFmt numFmtId="167" formatCode="dd-mm-yyyy hh:mm"/>
<numFmt numFmtId="168" formatCode="dd-mm-yyyy"/>
<numFmt numFmtId="169" formatCode="hh:mm"/>
<numFmt numFmtId="170" formatCode="&quot;${esc(cur)}&quot;\\ #,##0.000"/>
</numFmts>
<fonts count="3"><font><sz val="11"/><name val="Calibri"/><family val="2"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/><family val="2"/></font><font><b/><sz val="14"/><color rgb="FF0F3D57"/><name val="Calibri"/><family val="2"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF0F3D57"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border><border><left/><right/><top style="thin"><color rgb="FF0F3D57"/></top><bottom style="double"><color rgb="FF0F3D57"/></bottom><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="16">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"><alignment vertical="center" wrapText="1"/></xf>
<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="166" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="167" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="168" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="169" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"><alignment vertical="top"/></xf>
<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="10" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="1" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"><alignment wrapText="1" vertical="top"/></xf>
<xf numFmtId="164" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"/>
<xf numFmtId="165" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"/>
<xf numFmtId="170" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>`;

  /* ---------------------------------------------------------------- ZIP */
  const CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
  const crc32 = b => { let c = 0xFFFFFFFF; for (let i = 0; i < b.length; i++) c = CRC[(c ^ b[i]) & 255] ^ (c >>> 8); return (c ^ 0xFFFFFFFF) >>> 0; };
  function zip(files) {
    const enc = new TextEncoder();
    const parts = [], central = [];
    let off = 0;
    const d = new Date();
    const dosTime = (d.getHours() << 11) | (d.getMinutes() << 5) | (d.getSeconds() >> 1);
    const dosDate = ((d.getFullYear() - 1980) << 9) | ((d.getMonth() + 1) << 5) | d.getDate();
    for (const fl of files) {
      const name = enc.encode(fl.name), data = typeof fl.data === 'string' ? enc.encode(fl.data) : fl.data;
      const crc = crc32(data);
      const lh = new DataView(new ArrayBuffer(30));
      lh.setUint32(0, 0x04034b50, true); lh.setUint16(4, 20, true); lh.setUint16(6, 0x0800, true); lh.setUint16(8, 0, true);
      lh.setUint16(10, dosTime, true); lh.setUint16(12, dosDate, true); lh.setUint32(14, crc, true);
      lh.setUint32(18, data.length, true); lh.setUint32(22, data.length, true); lh.setUint16(26, name.length, true); lh.setUint16(28, 0, true);
      parts.push(new Uint8Array(lh.buffer), name, data);
      const ch = new DataView(new ArrayBuffer(46));
      ch.setUint32(0, 0x02014b50, true); ch.setUint16(4, 20, true); ch.setUint16(6, 20, true); ch.setUint16(8, 0x0800, true); ch.setUint16(10, 0, true);
      ch.setUint16(12, dosTime, true); ch.setUint16(14, dosDate, true); ch.setUint32(16, crc, true); ch.setUint32(20, data.length, true);
      ch.setUint32(24, data.length, true); ch.setUint16(28, name.length, true); ch.setUint32(42, off, true);
      central.push(new Uint8Array(ch.buffer), name);
      off += 30 + name.length + data.length;
    }
    const cdSize = central.reduce((a, b) => a + b.length, 0);
    const end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true); end.setUint16(8, files.length, true); end.setUint16(10, files.length, true);
    end.setUint32(12, cdSize, true); end.setUint32(16, off, true);
    const all = parts.concat(central, [new Uint8Array(end.buffer)]);
    const out = new Uint8Array(all.reduce((a, b) => a + b.length, 0));
    let o = 0; for (const p of all) { out.set(p, o); o += p.length; }
    return out;
  }

  function build(sheets, tz, meta) {
    const names = sheets.map(s => s.name.replace(/[\\/?*[\]:]/g, ' ').slice(0, 31));
    const files = [
      { name: '[Content_Types].xml', data: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>${sheets.map((s, i) => `<Override PartName="/xl/worksheets/sheet${i + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>`).join('')}<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/><Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/><Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/></Types>` },
      { name: '_rels/.rels', data: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/><Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/></Relationships>` },
      { name: 'docProps/core.xml', data: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>${esc(meta && meta.title)}</dc:title><dc:creator>${esc(meta && meta.author)}</dc:creator><dcterms:created xsi:type="dcterms:W3CDTF">${new Date().toISOString().slice(0, 19)}Z</dcterms:created></cp:coreProperties>` },
      { name: 'docProps/app.xml', data: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"><Application>HomeEMS EV report card</Application></Properties>` },
      { name: 'xl/workbook.xml', data: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><bookViews><workbookView/></bookViews><sheets>${names.map((n, i) => `<sheet name="${esc(n)}" sheetId="${i + 1}" r:id="rId${i + 1}"/>`).join('')}</sheets></workbook>` },
      { name: 'xl/_rels/workbook.xml.rels', data: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">${sheets.map((s, i) => `<Relationship Id="rId${i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet${i + 1}.xml"/>`).join('')}<Relationship Id="rId${sheets.length + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>` },
      { name: 'xl/styles.xml', data: stylesXml((meta && meta.currency) || '€') },
    ];
    sheets.forEach((s, i) => files.push({ name: `xl/worksheets/sheet${i + 1}.xml`, data: sheetXml(s, tz) }));
    return zip(files);
  }
  return { build, crc32, zip };
})();

/* ---- report.js ---- */
/* ==========================================================================
 * REPORT — turns an Engine report into a PDF (PdfDoc) or XLSX (XlsxDoc).
 * ctx = { tz, locale, currency, info:{...}, options:{...}, logo:{jpeg,w,h}|null,
 *         estimate:bool, entities:{...}, hash }
 * ========================================================================== */
const ReportOut = (() => {
  'use strict';
  const C = { navy: '#0F3D57', teal: '#0E7C86', ink: '#1F2937', mute: '#6B7280', line: '#E5E7EB', zebra: '#F6F8FA',
    soft: '#EEF5F7', amber: '#B45309', amberBg: '#FEF3C7', green: '#047857', greenBg: '#ECFDF5', red: '#B91C1C', bar: '#0E7C86', bar2: '#2F6FB0', price: '#D97706' };

  // One line on what share of the energy was priced and measured, when not all of it.
  function coverageText(report, L) {
    L = L || I18n.make('en');
    const t = report.totals, parts = [];
    if (t.price_coverage != null && t.price_coverage < 0.9995 && report.tariff.model !== 'fixed')
      parts.push(L('a price was known for {p}% of the energy ({k} kWh without a price; the total cost is a lower bound)', { p: Engine.round(t.price_coverage * 100, 1), k: Engine.round(t.kwh - t.kwh_priced, 3) }));
    if (t.measured_coverage != null && t.measured_coverage < 0.9995)
      parts.push(L('{p}% of the energy was timed by measurements (the meter or the charging power); {k} kWh was spread over meter gaps without them', { p: Engine.round(t.measured_coverage * 100, 1), k: Engine.round(t.kwh_estimated ?? t.kwh_interpolated, 3) }));
    return parts.length ? L('Coverage: ') + parts.join('; ') + '.' : '';
  }
  // the sign of a currency in the texts and formats
  const sign = c => (!c || c === 'EUR' ? '€' : { USD: '$', GBP: '£', JPY: '¥', INR: '₹' }[c] || c);
  // texts are written with €: another currency takes its place
  const inCurrency = (L, c) => (sign(c) === '€' ? L : Object.assign((k, v) => String(L(k, v)).replace(/€ ?/g, sign(c).length > 1 ? sign(c) + ' ' : sign(c)).replace(/ (?=[/)])/g, ''),
    { msg: L.msg, lang: L.lang }));
  const unit = c => inCurrency(() => '€/kWh', c)();
  function fmt(ctx) {
    const loc = ctx.locale || 'en', tz = ctx.tz;
    const nf = (d) => new Intl.NumberFormat(loc, { minimumFractionDigits: d, maximumFractionDigits: d });
    const n2 = nf(2), n3 = nf(3), n4 = nf(4), n1 = nf(1);
    const cur = sign(ctx.currency).length > 1 ? sign(ctx.currency) + ' ' : sign(ctx.currency);
    const dDate = new Intl.DateTimeFormat(loc, { timeZone: tz, day: '2-digit', month: '2-digit', year: 'numeric' });
    const dTime = new Intl.DateTimeFormat(loc, { timeZone: tz, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
    const dDm = new Intl.DateTimeFormat(loc, { timeZone: tz, day: '2-digit', month: '2-digit' });
    const dt = t => dDate.format(new Date(t)) + ' ' + dTime.format(new Date(t));
    return {
      kwh: v => v === null || v === undefined ? '—' : n2.format(v) + ' kWh',
      kwh3: v => v === null || v === undefined ? '—' : n3.format(v),
      kwhN: v => v === null || v === undefined ? '—' : n2.format(v),
      eur: v => v === null || v === undefined ? '—' : (v < 0 ? '-' : '') + cur + ' ' + n2.format(Math.abs(v)),
      price: v => v === null || v === undefined ? '—' : (v < 0 ? '-' : '') + cur + ' ' + n3.format(Math.abs(v)),
      price4: v => v === null || v === undefined ? '—' : (v < 0 ? '-' : '') + cur + ' ' + n4.format(Math.abs(v)),
      pct: v => n1.format(v) + '%',
      date: t => dDate.format(new Date(t)),
      time: t => dTime.format(new Date(t)),
      dt, dm: t => dDm.format(new Date(t)),
      // a note of the engine, translated by ``L``: the engine writes its times in UTC
      note: (L, m) => String(L.msg(m)).replace(/\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z/g, x => dt(Date.parse(x))),
      n2: v => n2.format(v),
    };
  }

  // Calculation text for VARIABLE exports (no model name).
  function variableText(report, F, L) {
    L = L || I18n.make('en');
    const t = report.tariff;
    const pct = Number(t.variable_markup_percent || 0), fx = Number(t.variable_markup_fixed || 0);
    return L('Cost = sum over all quarter-hours of (energy in that quarter-hour × price of that quarter-hour)')
      + (pct || fx ? L(', with markup: effective price = price + |price| × {p} + {f}/kWh', { p: F.pct(pct), f: F.price(fx) }) : '')
      + L('. The average price is energy-weighted (total cost ÷ total energy).')
      + ' ' + L(t.negative_prices === 'zero' ? 'Negative prices are counted as zero.' : 'Negative prices are passed on as credit.');
  }

  /* ------------------------------------------------- tariff presentation
   * Exports never name the tariff model. Only VARIABLE shows dynamic prices
   * and an average price; FIXED and FIXED+ show one price per kWh (per
   * session for FIXED+), without the dynamic price behind it.            */
  const isVariable = report => report.tariff.model === 'variable';
  const sessionPrice = (report, s) => report.tariff.model === 'fixed' ? Number(report.tariff.fixed_price)
    : report.tariff.model === 'fixed_plus' ? s.session_tariff : s.avg_price;
  // Price shown for the whole report: VARIABLE = energy-weighted average,
  // FIXED = the fixed price, FIXED+ = total ÷ energy (one price per kWh).
  const reportPrice = report => report.tariff.model === 'fixed' ? Number(report.tariff.fixed_price) : report.totals.avg_price;
  const priceLabel = (report, L) => L(isVariable(report) ? 'Average price' : 'Price');
  // Data-quality messages, worded without revealing the dynamic price for FIXED / FIXED+.
  function noteMsg(report, f, L, F) {
    if (isVariable(report)) return F.note(L, f.msg);
    if (f.code === 'negative_price') return null;
    if (/price/.test(f.code)) return report.tariff.model === 'fixed' ? null : L('Price data incomplete for this session; the price shown is an estimate.');
    return F.note(L, f.msg);
  }
  // Meter-level issues are listed only when they fall inside a reported session,
  // so the report says nothing about energy charged outside those sessions.
  const reportIssues = (report, sessions) => report.issues.filter(i => i.t !== undefined && sessions.some(s => i.t >= s.start - 60000 && i.t <= s.end + 60000));
  const sessionNotes = (report, s, levels, L, F) => s.flags.filter(f => levels.includes(f.level)).map(f => noteMsg(report, f, L, F)).filter(Boolean);
  // Entities listed as sources: the price entity only for VARIABLE.
  const sourceEntities = (report, ctx) => Object.entries(ctx.entities || {}).filter(([k, v]) => v && (k !== 'price' || isVariable(report)));

  /* ================================================================ PDF */
  function pdf(report, ctx) {
    const F = fmt(ctx), L = inCurrency(I18n.make(ctx.lang), ctx.currency);
    const info = ctx.info || {}, opt = ctx.options || {};
    const variable = isVariable(report);
    const TITLE = L('EV CHARGING REIMBURSEMENT REPORT');
    const doc = new PdfDoc({ title: L('EV Charging Reimbursement Report') + ' ' + (info.report_number || ''), author: info.employee || '', currency: sign(ctx.currency) });
    const M = 40, W = doc.W - 2 * M, BOTTOM = doc.H - 54;
    let y = 0;
    const sessions = report.sessions.filter(s => !s.excluded);

    const header = (first) => {
      if (first) {
        doc.rect(0, 0, doc.W, 104, { fill: C.navy });
        let titleW = W, right = doc.W - M;
        // the company logo on the right, the charger's (its integration) left of it; each on a white plate
        for (const lg of [ctx.logo, ctx.brand]) {
          if (!lg) continue;
          const maxW = ctx.logo && ctx.brand ? 100 : 120, maxH = 56;
          const sc = Math.min(maxW / lg.w, maxH / lg.h);
          const w = lg.w * sc, h = lg.h * sc;
          doc.rect(right - w - 12, 24, w + 12, h + 12, { fill: '#FFFFFF', radius: 6 });
          doc.image(lg.jpeg, lg.w, lg.h, right - w - 6, 30, w, h);
          right -= w + 12 + 8;
          titleW = right - M - 8;
        }
        // Shrink the title so it never runs under the logo.
        const title = TITLE;
        let ts = 19;
        while (ts > 12 && doc.textWidth(title, ts, true) > titleW) ts -= 0.5;
        doc.text(title, M, 46, { size: ts, bold: true, color: '#FFFFFF' });
        doc.text(info.period_label || '', M, 68, { size: 11, color: '#CFE3EA' });
        doc.text(info.report_number ? L('Report') + ' ' + info.report_number : '', M, 86, { size: 9, color: '#9FC3CF' });
        y = 126;
      } else {
        doc.rect(0, 0, doc.W, 34, { fill: C.navy });
        doc.text(TITLE, M, 22, { size: 9, bold: true, color: '#FFFFFF' });
        doc.text((info.period_label || '') + (info.report_number ? '  ·  ' + info.report_number : ''), doc.W - M, 22, { size: 9, color: '#CFE3EA', align: 'right' });
        y = 54;
      }
    };
    const newPage = () => { doc.addPage(); header(false); };
    const ensure = h => { if (y + h > BOTTOM) newPage(); };
    // keepWith: height of the first block that must stay on the same page as the title
    const sectionTitle = (t, keepWith) => { ensure(26 + (keepWith || 40)); doc.text(t.toUpperCase(), M, y + 10, { size: 9, bold: true, color: C.teal }); doc.line(M, y + 15, M + W, y + 15, { color: C.teal, lw: 0.8 }); y += 26; };

    header(true);

    // MID statement
    if (ctx.meter_certified) {
      doc.rect(M, y, W, 30, { fill: C.greenBg, radius: 6 });
      const mid = L('MID Certified'), bw = Math.max(82, doc.textWidth(mid, 9, true) + 16);
      doc.rect(M + 10, y + 7, bw, 16, { fill: C.green, radius: 8 });
      doc.text(mid, M + 10 + bw / 2, y + 18.5, { size: 9, bold: true, color: '#FFFFFF', align: 'center' });
      doc.text(L('Energy measured using a MID Certified Meter'), M + 20 + bw, y + 19, { size: 10, bold: true, color: C.green });
      y += 40;
    } else {
      doc.rect(M, y, W, 26, { fill: C.zebra, radius: 6 });
      doc.text(L("Energy measured by the charger's energy meter (MID certification not confirmed)."), M + 12, y + 16.5, { size: 9, color: C.mute });
      y += 36;
    }
    if (ctx.estimate) {
      const lines = doc.wrap(L(variable ? 'ESTIMATE — this report contains data quality issues (missing prices, meter gaps or incomplete history). Amounts marked with * are estimates. See "Data quality" at the end of this report.' : 'ESTIMATE — this report contains data quality issues (meter gaps or incomplete history). Amounts marked with * are estimates. See "Data quality" at the end of this report.'), 9, true, W - 24);
      const h = 14 + lines.length * 12;
      doc.rect(M, y, W, h, { fill: C.amberBg, radius: 6 });
      lines.forEach((l, i) => doc.text(l, M + 12, y + 16 + i * 12, { size: 9, bold: true, color: C.amber }));
      y += h + 10;
    }

    // Report information grid
    const rows = [
      ['Employee', info.employee], ['Employer', info.employer],
      ['Charging location', info.location], ['Report period', info.period_label],
      ['Report number', info.report_number], ['Generated', info.generated],
      ['Charger', info.charger_id], ['Charging tag', info.tag], ['Meter', [info.meter_manufacturer, info.meter_model].filter(Boolean).join(' ')],
      ['Meter serial number', info.meter_serial], ['Vehicle', info.vehicle],
    ].filter(r => r[1]).map(([k, v]) => [L(k), v]);
    const colW = W / 2;
    for (let i = 0; i < rows.length; i += 2) {
      ensure(30);
      for (let j = 0; j < 2 && i + j < rows.length; j++) {
        const [k, v] = rows[i + j], x = M + j * colW;
        doc.text(k.toUpperCase(), x, y + 8, { size: 7, bold: true, color: C.mute });
        doc.text(doc.fit(v, 10, false, colW - 12), x, y + 21, { size: 10, color: C.ink });
      }
      y += 30;
    }
    y += 6;

    // Summary tiles
    ensure(80);
    const tiles = [
      [L('Total Charging Sessions'), String(report.totals.sessions)],
      [L('Total Energy'), F.kwh(report.totals.kwh)],
      [priceLabel(report, L), reportPrice(report) === null ? '—' : F.price(reportPrice(report)) + '/kWh'],
      [L('Total Reimbursement'), (report.totals.cost === null ? F.eur(report.totals.cost_partial) + ' *' : F.eur(report.totals.cost))],
    ];
    const tw = (W - 3 * 10) / 4;
    tiles.forEach(([k, v], i) => {
      const x = M + i * (tw + 10), hl = i === 3;
      doc.rect(x, y, tw, 64, { fill: hl ? C.navy : C.soft, radius: 8 });
      doc.text(k.toUpperCase(), x + 12, y + 20, { size: 7, bold: true, color: hl ? '#CFE3EA' : C.mute });
      doc.text(doc.fit(v, 15, true, tw - 20), x + 12, y + 45, { size: 15, bold: true, color: hl ? '#FFFFFF' : C.navy });
    });
    y += 84;

    // Sessions table
    if (!opt.summary_only) {
      sectionTitle(L('Charging sessions'));
      const cols = [{ h: '#', w: 22, a: 'left', v: (s, i) => String(i + 1) }, { h: L('Date'), w: 62, a: 'left', v: s => F.date(s.start) }];
      // a report per car: the tag that charged each session
      if (sessions.some(s => s.tags && s.tags.length)) cols.push({ h: L('Charging tag'), w: 56, a: 'left', v: s => (s.tags || []).join(', ') });
      if (opt.times) { cols.push({ h: L('Start'), w: 38, a: 'left', v: s => F.time(s.start) }, { h: L('End'), w: 38, a: 'left', v: s => F.time(s.end) }); }
      const energyHead = L('Energy (kWh)'), costHead = L('Cost');
      cols.push({ h: energyHead, w: 64, a: 'right', v: s => F.kwhN(s.kwh) });
      if (opt.price_calc && variable) cols.push({ h: L('Max price'), w: 58, a: 'right', v: s => F.price(s.max_price) });
      const priceHead = L(variable ? 'Avg €/kWh' : 'Price €/kWh');
      cols.push({ h: priceHead, w: 58, a: 'right', v: s => F.price(sessionPrice(report, s)) });
      cols.push({ h: costHead, w: 62, a: 'right', v: s => s.cost === null ? '*' : F.eur(s.cost) });
      // stretch columns to full width
      const sum = cols.reduce((a, c) => a + c.w, 0);
      cols.forEach(c => c.w = c.w * W / sum);
      const drawHead = () => {
        doc.rect(M, y, W, 18, { fill: C.navy, radius: 3 });
        let x = M;
        for (const c of cols) { doc.text(c.h, c.a === 'right' ? x + c.w - 6 : x + 6, y + 12, { size: 7.5, bold: true, color: '#FFFFFF', align: c.a }); x += c.w; }
        y += 18;
      };
      drawHead();
      sessions.forEach((s, i) => {
        if (y + 16 > BOTTOM - 24) { newPage(); drawHead(); }
        if (i % 2) doc.rect(M, y, W, 16, { fill: C.zebra });
        let x = M;
        const flagged = sessionNotes(report, s, ['warning', 'error'], L, F).length > 0;
        for (const c of cols) {
          const v = c.v(s, i);
          doc.text(doc.fit(v, 8.5, false, c.w - 8), c.a === 'right' ? x + c.w - 6 : x + 6, y + 11, { size: 8.5, color: C.ink, align: c.a });
          x += c.w;
        }
        if (flagged || s.partial) doc.text(s.partial ? '¹' : '!', M + W + 4, y + 11, { size: 8, bold: true, color: flagged ? C.amber : C.mute });
        y += 16;
      });
      // totals row
      ensure(26);
      doc.line(M, y + 1, M + W, y + 1, { color: C.navy, lw: 1 });
      doc.rect(M, y + 2, W, 20, { fill: C.soft });
      let x = M; const energyIdx = cols.findIndex(c => c.h === energyHead);
      cols.forEach((c, i) => {
        let v = '';
        if (i === 0) v = L('Total');
        else if (i === energyIdx) v = F.kwhN(report.totals.kwh);
        else if (c.h === priceHead) v = F.price(reportPrice(report));
        else if (c.h === costHead) v = report.totals.cost === null ? F.eur(report.totals.cost_partial) + ' *' : F.eur(report.totals.cost);
        if (v) doc.text(v, c.a === 'right' ? x + c.w - 6 : x + 6, y + 15, { size: 9, bold: true, color: C.navy, align: c.a });
        x += c.w;
      });
      y += 30;
      if (sessions.some(s => s.partial)) { ensure(14); doc.text(L('¹ Session crosses the report period boundary; only the energy charged within this period is included.'), M, y, { size: 7.5, color: C.mute }); y += 12; }
    }

    // Charts
    if (opt.graphs && !opt.summary_only && sessions.length) {
      sectionTitle(L('Charts'), 176);
      const labels = sessions.map(s => F.dm(s.start));
      ensure(170); barChart(doc, M, y, W, 150, labels, sessions.map(s => s.kwh), { title: L('Energy charged per session (kWh)'), color: C.bar, fmt: v => F.n2(v) }); y += 176;
      ensure(170); barChart(doc, M, y, W, 150, labels, sessions.map(s => s.cost ?? 0), { title: L('Charging cost per session (€)'), color: C.bar2, fmt: v => F.n2(v) }); y += 176;
    }

    // Quarter-hour details
    if (opt.quarters && !opt.summary_only) {
      sectionTitle(L('Quarter-hour details'), opt.graphs ? 160 : 80);
      for (const [i, s] of sessions.entries()) {
        ensure(60);
        doc.text(`${L('Session')} ${i + 1} · ${F.date(s.start)} ${F.time(s.start)}–${F.time(s.end)} · ${F.kwh(s.kwh)} · ${s.cost === null ? L('cost incomplete') : F.eur(s.cost)}`, M, y + 8, { size: 9, bold: true, color: C.navy });
        y += 16;
        if (opt.graphs && s.quarters.length > 1) {
          ensure(130); sessionChart(doc, M, y, W, 110, s, F, variable, L); y += 128;
        }
        const sp = sessionPrice(report, s);
        const qc = variable
          ? [['Quarter', 0.2, 'left'], ['Energy (kWh)', 0.14, 'right'], ['Base price', 0.15, 'right'], ['Markup %', 0.1, 'right'], ['Markup €', 0.11, 'right'], ['Effective', 0.15, 'right'], ['Cost', 0.15, 'right']]
          : [['Quarter', 0.4, 'left'], ['Energy (kWh)', 0.2, 'right'], ['Price €/kWh', 0.2, 'right'], ['Cost', 0.2, 'right']];
        qc.forEach(c => { c[0] = L(c[0]); });
        const head = () => { doc.rect(M, y, W, 15, { fill: C.soft }); let x = M; qc.forEach(([h, w, a]) => { doc.text(h, a === 'right' ? x + w * W - 5 : x + 5, y + 10.5, { size: 7, bold: true, color: C.navy, align: a }); x += w * W; }); y += 15; };
        head();
        for (const q of s.quarters) {
          if (y + 12 > BOTTOM - 10) { newPage(); head(); }
          const qLabel = F.time(q.start) + '–' + F.time(q.end) + (q.interpolated_kwh > 0.01 ? ' ~' : '');
          const qCost = variable ? q.cost : (sp === null || sp === undefined ? null : q.kwh * sp);
          const vals = variable
            ? [qLabel, F.kwh3(q.kwh), F.price4(q.base), q.markup_percent ? F.pct(q.markup_percent) : '—', q.markup_fixed ? F.price(q.markup_fixed) : '—', F.price4(q.effective), q.cost === null ? L('missing') : F.price4(q.cost)]
            : [qLabel, F.kwh3(q.kwh), F.price4(sp), qCost === null ? '—' : F.price4(qCost)];
          let x = M;
          qc.forEach(([h, w, a], k) => { doc.text(vals[k], a === 'right' ? x + w * W - 5 : x + 5, y + 9, { size: 7.5, color: qCost === null ? C.red : C.ink, align: a }); x += w * W; });
          y += 12;
        }
        y += 10;
      }
      ensure(14); doc.text(L('~ quarter contains energy distributed by interpolation (see Data quality).'), M, y, { size: 7.5, color: C.mute }); y += 14;
    }

    // Calculation method
    if (opt.price_calc) {
      sectionTitle(L('Calculation method'));
      const txt = [
        L('Energy source: cumulative meter readings recorded by Home Assistant. Each increase of the meter reading is assigned to the time between two consecutive readings; consecutive readings less than {m} minutes apart are treated as measured.', { m: report.options.max_spread_minutes }),
        L('Longer gaps between readings are distributed using recorded charging power (or charging status) and are marked as interpolated. Quarter-hour energies always add up exactly to the meter difference.'),
        ...(variable ? [
          L('Prices: {p}. The price of a quarter-hour is the price valid at the start of that quarter-hour.', { p: (ctx.priceText || L('dynamic quarter-hour price from Home Assistant')).replace(/\.?\s*$/, '') }),
          variableText(report, F, L),
        ] : [
          L('Cost: energy (kWh) × price per kWh') + (report.tariff.model === 'fixed' ? ' (' + F.price(Number(report.tariff.fixed_price)) + '/kWh)' : '') + '.',
        ]),
        L('Rounding: calculations use full precision; each session cost is rounded to cents and the total is the sum of the rounded session costs.'),
      ];
      for (const p of txt) {
        const ls = doc.wrap(p, 8.5, false, W);
        ensure(ls.length * 11 + 4);
        ls.forEach(l => { doc.text(l, M, y + 8, { size: 8.5, color: C.ink }); y += 11; });
        y += 4;
      }
    }

    // Data quality
    const notes = [];
    for (const i of reportIssues(report, sessions)) if (i.level !== 'info') notes.push(F.note(L, i.msg));
    sessions.forEach((s, i) => [...new Set(sessionNotes(report, s, ['warning', 'error'], L, F))].forEach(m => notes.push(`${L('Session')} ${i + 1} (${F.date(s.start)}): ${m}`)));
    if (ctx.historyNote) notes.unshift(L.msg(ctx.historyNote));
    const cov = coverageText(report, L);
    if (cov) notes.unshift(cov);
    sectionTitle(L('Data quality'));
    if (!notes.length) { doc.text(L(variable ? 'No data quality issues detected. All charged quarter-hours have a recorded price and meter readings are continuous.' : 'No data quality issues detected. Meter readings are continuous.'), M, y + 8, { size: 8.5, color: C.green }); y += 18; }
    for (const n of notes.slice(0, 60)) {
      const ls = doc.wrap('• ' + n, 8, false, W);
      ensure(ls.length * 10 + 2);
      ls.forEach(l => { doc.text(l, M, y + 8, { size: 8, color: C.ink }); y += 10; });
    }
    if (notes.length > 60) { doc.text(L('… and {n} more (see Excel export).', { n: notes.length - 60 }), M, y + 8, { size: 8, color: C.mute }); y += 12; }
    y += 6;
    const src = `${L('Sources')}: ${sourceEntities(report, ctx).map(([k, v]) => k + ' = ' + v).join(', ')}. ${L('Data fingerprint (SHA-256)')}: ${ctx.hash || '—'}`;
    const sl = doc.wrap(src, 7, false, W);
    ensure(sl.length * 9 + 4);
    sl.forEach(l => { doc.text(l, M, y + 8, { size: 7, color: C.mute }); y += 9; });

    // footers
    const total = doc.pages.length;
    doc.pages.forEach((ops, i) => {
      doc.cur = ops;
      doc.line(M, doc.H - 34, doc.W - M, doc.H - 34, { color: C.line });
      doc.text(L('Generated with Home Assistant') + ' · ' + (info.generated || ''), M, doc.H - 22, { size: 7.5, color: C.mute });
      doc.text(L('Page {i} of {n}', { i: i + 1, n: total }), doc.W - M, doc.H - 22, { size: 7.5, color: C.mute, align: 'right' });
    });
    return doc.output();
  }

  function niceMax(v) {
    if (v <= 0) return 1;
    const p = Math.pow(10, Math.floor(Math.log10(v))), n = v / p;
    return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
  }
  function barChart(doc, x, y, w, h, labels, values, o) {
    doc.text(o.title, x, y + 8, { size: 9, bold: true, color: C.ink });
    const top = y + 18, ch = h - 36, left = x + 34, cw = w - 40;
    const maxV = niceMax(Math.max(0, ...values)), minV = Math.min(0, ...values) < 0 ? -niceMax(-Math.min(...values)) : 0;
    const span = maxV - minV || 1;
    const Y = v => top + ch - (v - minV) / span * ch;
    for (let k = 0; k <= 4; k++) {
      const v = minV + span * k / 4, yy = Y(v);
      doc.line(left, yy, left + cw, yy, { color: C.line, lw: 0.4 });
      doc.text(o.fmt(v), left - 4, yy + 3, { size: 6.5, color: C.mute, align: 'right' });
    }
    const n = values.length, slot = cw / Math.max(n, 1), bw = Math.min(26, slot * 0.7);
    const every = Math.ceil(n / Math.floor(cw / 30));
    values.forEach((v, i) => {
      const cx = left + slot * i + slot / 2;
      const y0 = Y(Math.max(0, minV)), y1 = Y(v);
      doc.rect(cx - bw / 2, Math.min(y0, y1), bw, Math.max(0.6, Math.abs(y1 - y0)), { fill: o.color, radius: Math.min(2, bw / 4) });
      if (n <= 24 && bw > 14) doc.text(o.fmt(v), cx, Math.min(y0, y1) - 3, { size: 6, color: C.mute, align: 'center' });
      if (i % every === 0) doc.text(labels[i], cx, top + ch + 11, { size: 6.5, color: C.mute, align: 'center' });
    });
  }
  function sessionChart(doc, x, y, w, h, s, F, showPrice, L) {
    const qs = s.quarters;
    const top = y + 14, ch = h - 30, left = x + 34, cw = w - (showPrice ? 74 : 40);
    const maxE = niceMax(Math.max(...qs.map(q => q.kwh)));
    const prices = qs.map(q => q.base).filter(v => v !== null);
    const pMax = niceMax(Math.max(0.01, ...prices)), pMin = Math.min(0, ...prices) < 0 ? -niceMax(-Math.min(...prices)) : 0;
    const slot = cw / qs.length, bw = Math.max(1.5, slot * 0.72);
    for (let k = 0; k <= 4; k++) {
      const yy = top + ch - ch * k / 4;
      doc.line(left, yy, left + cw, yy, { color: C.line, lw: 0.4 });
      doc.text(F.n2(maxE * k / 4), left - 4, yy + 3, { size: 6, color: C.bar, align: 'right' });
      if (showPrice) doc.text(F.price(pMin + (pMax - pMin) * k / 4), left + cw + 4, yy + 3, { size: 6, color: C.price });
    }
    qs.forEach((q, i) => {
      const hh = q.kwh / maxE * ch;
      doc.rect(left + slot * i + (slot - bw) / 2, top + ch - hh, bw, Math.max(0.4, hh), { fill: q.interpolated_kwh > q.measured_kwh ? '#7FB8BD' : C.bar });
    });
    const pts = []; qs.forEach((q, i) => { if (q.base !== null) pts.push([left + slot * i + slot / 2, top + ch - (q.base - pMin) / (pMax - pMin) * ch]); });
    if (showPrice) doc.polyline(pts, { color: C.price, lw: 1.2 });
    const every = Math.ceil(qs.length / 12);
    qs.forEach((q, i) => { if (i % every === 0) doc.text(F.time(q.start), left + slot * i + slot / 2, top + ch + 10, { size: 6, color: C.mute, align: 'center' }); });
    doc.text(L('kWh per quarter'), x, y + 2, { size: 6.5, color: C.bar });
    if (showPrice) doc.text(L('price €/kWh'), left + cw + 4, y + 2, { size: 6.5, color: C.price });
  }

  /* =============================================================== XLSX */
  function xlsx(report, ctx) {
    const F = fmt(ctx), L = inCurrency(I18n.make(ctx.lang), ctx.currency);
    const info = ctx.info || {}, opt = ctx.options || {};
    const sessions = report.sessions.filter(s => !s.excluded);
    const withTags = sessions.some(s => s.tags && s.tags.length);   // a report per car: the tag of each session
    const t = report.tariff;
    const variable = isVariable(report);
    const r5 = v => v === null || v === undefined || isNaN(v) ? null : Engine.round(v, 5);
    const kv = (k, v, st) => { const r = [k ? L(k) : k, v]; r.__styles = ['bold', st || 'text']; return r; };
    const col = c => Object.assign({}, c, c.header ? { header: L(c.header) } : {});
    const summary = {
      name: L('Summary'), title: L('EV Charging Reimbursement Report'), kv: true,
      columns: [{ width: 30 }, { width: 46 }],
      rows: [
        kv('Report period', info.period_label), kv('Period start', { t: report.period.from }, 'datetime'), kv('Period end', { t: report.period.to }, 'datetime'),
        kv('Report number', info.report_number), kv('Employee', info.employee), kv('Employer', info.employer), kv('Charging location', info.location), kv('Vehicle', info.vehicle || ''), kv('Charging tag', info.tag || ''),
        kv('Total charging sessions', report.totals.sessions, 'int'),
        kv('Total energy (kWh)', Engine.round(report.totals.kwh, 3), 'kwh'),
        kv('Total costs', report.totals.cost ?? report.totals.cost_partial, 'eur'),
        kv('Costs complete', L(report.totals.cost === null ? 'No: price missing for part of the energy (total is a lower bound)' : 'Yes')),
        kv('Energy with a known price', report.totals.price_coverage == null ? '—' : Engine.round(report.totals.price_coverage * 100, 1) + '%'),
        kv('Energy measured (not interpolated)', report.totals.measured_coverage == null ? '—' : Engine.round(report.totals.measured_coverage * 100, 1) + '%'),
        kv(priceLabel(report, L) + ' (€/kWh)', r5(reportPrice(report)), 'eur5'),
        kv('Status', L(ctx.estimate ? 'ESTIMATE — see Report Information for data quality notes' : 'Complete')),
        kv('Energy measurement', L(ctx.meter_certified ? 'Energy measured using a MID Certified Meter' : 'MID certification not confirmed')),
      ],
    };
    const sesSheet = {
      name: L('Charging Sessions'), filter: true, freeze: true,
      // start and end times only when asked for (the date always)
      columns: [
        { header: 'Session ID', width: 14 }, { header: 'Date', width: 12, style: 'date' },
        ...(withTags ? [{ header: 'Charging tag', width: 16 }] : []),
        ...(opt.times ? [{ header: 'Start time', width: 17, style: 'datetime' }, { header: 'End time', width: 17, style: 'datetime' }] : []),
        { header: 'Energy (kWh)', width: 13, style: 'kwh' },
        ...(variable ? [{ header: 'Highest price (€/kWh)', width: 16, style: 'eur5' }, { header: 'Average price (€/kWh)', width: 16, style: 'eur5' }]
          : [{ header: 'Price (€/kWh)', width: 16, style: 'eur5' }]),
        { header: 'Total cost', width: 13, style: 'eur' },
        { header: 'Interpolated (kWh)', width: 14, style: 'kwh' }, { header: 'Partial period', width: 12 }, { header: 'Detection', width: 11 }, { header: 'Notes', width: 60, style: 'wrap' },
      ].map(col),
      rows: sessions.map(s => [s.id, { t: s.start }, ...(withTags ? [(s.tags || []).join(', ')] : []), ...(opt.times ? [{ t: s.start }, { t: s.end }] : []), Engine.round(s.kwh, 3),
        ...(variable ? [r5(s.max_price), r5(s.avg_price)] : [r5(sessionPrice(report, s))]), s.cost,
        Engine.round(s.quarters.reduce((a, q) => a + q.interpolated_kwh, 0), 3), L(s.partial ? 'yes' : 'no'), s.source,
        [...new Set(sessionNotes(report, s, ['info', 'warning', 'error'], L, F))].join(' ')]),
    };
    const tot = [L('Total'), null, ...(withTags ? [null] : []), ...(opt.times ? [null, null] : []), Engine.round(report.totals.kwh, 3), ...(variable ? [null] : []),
      r5(reportPrice(report)), report.totals.cost ?? report.totals.cost_partial];
    tot.__total = true; sesSheet.rows.push(tot);
    // "summary only": the summary and the report information, no list of sessions
    const sheets = opt.summary_only ? [summary] : [summary, sesSheet];
    if (opt.quarters && !opt.summary_only) {
      if (!variable) sheets.push({
        name: L('Quarter Details'), filter: true, freeze: true,
        columns: [{ header: 'Session ID', width: 14 }, { header: 'Quarter start', width: 17, style: 'datetime' }, { header: 'Quarter end', width: 17, style: 'datetime' },
          { header: 'Energy (kWh)', width: 13, style: 'kwh' }, { header: 'of which interpolated', width: 14, style: 'kwh' }, { header: 'Price (€/kWh)', width: 16, style: 'eur5' }, { header: 'Cost', width: 12, style: 'eur5' }].map(col),
        rows: sessions.flatMap(s => { const sp = sessionPrice(report, s); return s.quarters.map(q => [s.id, { t: q.start }, { t: q.end }, Engine.round(q.kwh, 6), Engine.round(q.interpolated_kwh, 6),
          r5(sp), sp === null || sp === undefined ? null : Engine.round(q.kwh * sp, 6)]); })
          .map(r => { r.__styles = ['text', 'datetime', 'datetime', 'kwh', 'kwh', 'eur5', 'eur5']; return r; }),
      });
      else sheets.push({
        name: L('Quarter Details'), filter: true, freeze: true,
        columns: [{ header: 'Session ID', width: 14 }, { header: 'Quarter start', width: 17, style: 'datetime' }, { header: 'Quarter end', width: 17, style: 'datetime' },
          { header: 'Energy (kWh)', width: 13, style: 'kwh' }, { header: 'of which interpolated', width: 14, style: 'kwh' }, { header: 'Base price (€/kWh)', width: 16, style: 'eur5' },
          { header: 'Markup %', width: 10, style: 'text' }, { header: 'Markup (€/kWh)', width: 14, style: 'eur5' }, { header: 'Effective price (€/kWh)', width: 18, style: 'eur5' },
          { header: 'Cost', width: 12, style: 'eur5' }, { header: 'Price status', width: 12 }].map(col),
        rows: sessions.flatMap(s => s.quarters.map(q => [s.id, { t: q.start }, { t: q.end }, Engine.round(q.kwh, 6), Engine.round(q.interpolated_kwh, 6),
          q.base === null ? null : q.base, q.markup_percent ? q.markup_percent / 100 : 0, q.markup_fixed, q.effective, q.cost === null ? null : Engine.round(q.cost, 6), q.price_status]))
          .map(r => { r.__styles = ['text', 'datetime', 'datetime', 'kwh', 'kwh', 'eur5', 'pct', 'eur5', 'eur5', 'eur5', 'text']; return r; }),
      });
    }
    const notes = [];
    const lvl = v => L({ error: 'error', warning: 'warning', info: 'info' }[v] || v);
    if (ctx.historyNote) notes.push([L('History'), L.msg(ctx.historyNote)]);
    { const cov = coverageText(report, L); if (cov) notes.push([L('Coverage'), cov]); }
    reportIssues(report, sessions).forEach(i => notes.push([lvl(i.level), F.note(L, i.msg)]));
    sessions.forEach(s => s.flags.forEach(f => { const m = noteMsg(report, f, L, F); if (m) notes.push([lvl(f.level), s.id + ': ' + m]); }));
    const infoRows = [
      kv('Generated', info.generated), kv('Card version', ctx.version),
      ...Object.entries(ctx.entities || {}).filter(([k]) => k !== 'price' || variable).map(([k, v]) => { const r = kv('', v || '—'); r[0] = L('Entity') + ': ' + k; return r; }),
      kv('Charger', info.charger_id), kv('Meter manufacturer', info.meter_manufacturer), kv('Meter model', info.meter_model), kv('Meter serial', info.meter_serial),
      kv('MID certified (confirmed by user)', L(ctx.meter_certified ? 'yes' : 'no')),
      ...(variable ? [
        kv('Price markup %', Number(t.variable_markup_percent || 0)), kv('Price markup (€/kWh)', Number(t.variable_markup_fixed || 0), 'eur5'),
        kv('Negative prices', L(t.negative_prices === 'zero' ? 'counted as zero' : 'passed on')),
        kv('Price composition', ctx.priceText || ''),
      ] : t.model === 'fixed' ? [kv('Price (€/kWh)', Number(t.fixed_price), 'eur5')] : []),
      kv('Session pause (min)', report.options.session_pause_minutes), kv('Activity source', report.activity_source),
      kv('Data fingerprint (SHA-256)', ctx.hash || ''),
      kv('Overall data quality', report.quality.toUpperCase()),
    ];
    const infoSheet = { name: L('Report Information'), columns: [{ width: 34 }, { width: 110 }], kv: true, title: L('Report information'), rows: infoRows.concat([kv('', '')], notes.map(n => { const r = [n[0].toUpperCase(), n[1]]; r.__styles = ['bold', 'wrap']; return r; })) };
    sheets.push(infoSheet);
    return XlsxDoc.build(sheets, ctx.tz, { title: L('EV Charging Report') + ' ' + (info.period_label || ''), author: info.employee || '', currency: sign(ctx.currency) });
  }

  return { inCurrency, unit, pdf, xlsx, fmt, coverageText };
})();

/* ---- card.js ---- */
/* ==========================================================================
 * CARD — <homeems-ev-report-card>
 * ========================================================================== */
const CARD_VERSION = '2.0.0'; // build.js fills in the version of the integration

const HistoryLoader = (() => {
  'use strict';
  const DB = 'homeems-ev-report-cache', STORE = 'chunks';
  let dbp = null;
  function db() {
    if (dbp) return dbp;
    dbp = new Promise(res => {
      try {
        const r = indexedDB.open(DB, 1);
        r.onupgradeneeded = () => r.result.createObjectStore(STORE);
        r.onsuccess = () => res(r.result);
        r.onerror = () => res(null);
      } catch (e) { res(null); }
    });
    return dbp;
  }
  async function cacheGet(key) {
    const d = await db(); if (!d) return null;
    return new Promise(res => { try { const q = d.transaction(STORE).objectStore(STORE).get(key); q.onsuccess = () => res(q.result || null); q.onerror = () => res(null); } catch (e) { res(null); } });
  }
  async function cachePut(key, val) {
    const d = await db(); if (!d) return;
    try { d.transaction(STORE, 'readwrite').objectStore(STORE).put(val, key); } catch (e) { /* quota: ignore */ }
  }
  async function clear() {
    const d = await db(); if (!d) return;
    try { d.transaction(STORE, 'readwrite').objectStore(STORE).clear(); } catch (e) { /* ignore */ }
  }

  /**
   * Fetch history for one entity between from..to in chunks.
   * withAttributes: needed for the price block timestamp.
   * Returns rows in compressed HA format {s, lu, a?}.
   */
  async function fetchEntity(hass, entity, from, to, opt, onChunk) {
    const chunkMs = (opt.chunkDays || 7) * 86400000;
    const chunks = [];
    const now = Date.now();
    const starts = [];
    for (let s = from; s < to; s += chunkMs) starts.push(s);
    // newest first: the recorder purges old states, and a chunk without any state (not even the one before its
    // start) means nothing older is kept either; the rest then comes from the long-term statistics
    for (let k = starts.length - 1; k >= 0; k--) {
      const s = starts[k], e = Math.min(to, s + chunkMs);
      const key = `${entity}|${opt.withAttributes ? 'a' : 'm'}|${s}|${e}`;
      let chunk = e < now - 2 * 3600000 ? await cacheGet(key) : null;
      if (!chunk) {
        const msg = {
          type: 'history/history_during_period',
          start_time: new Date(s).toISOString(), end_time: new Date(e).toISOString(),
          entity_ids: [entity], include_start_time_state: true,
          significant_changes_only: false,
          minimal_response: !opt.withAttributes, no_attributes: !opt.withAttributes,
        };
        const res = await hass.callWS(msg);
        chunk = (res && res[entity]) || [];
        if (opt.withAttributes) {
          // keep only what the engine needs to keep cache and archives small
          chunk = chunk.map(r => ({ s: r.s ?? r.state, lu: r.lu ?? (Date.parse(r.last_updated) / 1000),
            a: (r.a || r.attributes) ? { timestamp: (r.a || r.attributes).timestamp, unit_of_measurement: (r.a || r.attributes).unit_of_measurement } : undefined }));
        } else {
          chunk = chunk.map(r => ({ s: r.s ?? r.state, lu: r.lu ?? r.lc ?? (Date.parse(r.last_updated) / 1000) }));
        }
        if (e < now - 2 * 3600000) cachePut(key, chunk);
      }
      chunks.unshift(chunk);
      if (onChunk) onChunk(1);
      if (!chunk.length && opt.stopWhenEmpty) { if (onChunk) onChunk(k); break; }
    }
    return [].concat(...chunks);
  }
  /**
   * Hourly long-term statistics (kept for ever) for the part of the period the state history no longer has:
   * a meter's reading at the end of each period, or a sensor's mean. The 5-minute statistics first (kept as long
   * as the recorder keeps its history), the hourly ones before those. Rows carry h: the period's length in ms.
   */
  async function fetchStatsPeriod(hass, entity, from, to, type, period) {
    const key = `${entity}|st|${type}|${period}|${from}|${to}`;
    const old = to < Date.now() - 2 * 3600000;
    let rows = old ? await cacheGet(key) : null;
    if (rows) return rows;
    const res = await hass.callWS({ type: 'recorder/statistics_during_period', start_time: new Date(from).toISOString(),
      end_time: new Date(to).toISOString(), statistic_ids: [entity], period, types: [type] });
    const ms = x => typeof x === 'number' ? x : Date.parse(x), len = period === 'hour' ? 3600000 : 300000;
    rows = ((res && res[entity]) || []).filter(r => r[type] != null && isFinite(r[type]))
      .map(r => ({ s: r[type], lu: (type === 'state' ? ms(r.end) : ms(r.start)) / 1000, h: len }));
    if (old) cachePut(key, rows);
    return rows;
  }
  async function fetchStats(hass, entity, from, to, kind) {
    const type = kind === 'energy' ? 'state' : 'mean';
    const five = await fetchStatsPeriod(hass, entity, from, to, type, '5minute').catch(() => []);
    const first = five.length ? five[0].lu * 1000 - (type === 'state' ? 300000 : 0) : to;
    if (first <= from + 300000) return five;
    const hours = await fetchStatsPeriod(hass, entity, from, first, type, 'hour').catch(() => []);
    return hours.filter(r => r.lu * 1000 <= first).concat(five);
  }
  function chunkCount(from, to, days) { return Math.ceil((to - from) / ((days || 7) * 86400000)); }
  return { fetchEntity, fetchStats, chunkCount, clear };
})();

const PERIOD_KEYS = ['mode', 'year', 'month', 'fromDate', 'fromTime', 'toDate', 'toTime'];

class MidEvChargingReportCard extends HTMLElement {
  // The HomeEMS chargers: each one's setpoint sensor names its source meters (energy, power, connected).
  static chargers(hass) {
    const reg = (hass && hass.entities) || {}, st = (hass && hass.states) || {};
    return Object.keys(reg).filter(i => reg[i].platform === 'homeems' && reg[i].translation_key === 'ev_current_setpoint' && st[i]).sort()
      .map(i => { const a = st[i].attributes || {};
        return { id: i, name: a.friendly_name || i, energy: a.energy_entity || '', power: a.power_entity || '', status: a.connected_entity || '' }; });
  }
  // The sources of one report, explicitly: configured entities first, then the chosen charger's meters. With more
  // than one HomeEMS charger nothing is picked silently: the charger must be chosen (config `charger` or the card).
  static resolveSources(hass, config, uiCharger) {
    const ids = Object.keys((hass && hass.states) || {}), reg = (hass && hass.entities) || {};
    const find = re => ids.find(i => re.test(i)) || '';
    const own = key => Object.keys(reg).find(i => reg[i].platform === 'homeems' && reg[i].translation_key === key && hass.states[i]) || '';
    const conf = Object.assign({}, (config && config.entities) || {});
    const chargers = MidEvChargingReportCard.chargers(hass);
    const fixed = !!(config && config.charger);
    const wanted = (config && config.charger) || uiCharger || (chargers.length === 1 ? chargers[0].id : '');
    const charger = chargers.find(c => c.id === wanted) || null;
    const out = { entities: {}, chargers, charger, chargerFixed: fixed, error: null };
    let base = {};
    if (charger) base = charger;
    else if (!chargers.length) base = { energy: find(/^sensor\.goe_(wan_)?\w+_eto$/), power: find(/^sensor\.goe_(wan_)?\w+_nrg_11$/),
      status: find(/^sensor\.goe_(wan_)?\w+_car(_value)?$/) };   // no HomeEMS charger: well-known charger sensors (go-e)
    // an empty one counts as not set: cards added from the picker were saved with those
    for (const k of ['energy', 'power', 'status']) out.entities[k] = conf[k] || base[k] || '';
    out.entities.price = conf.price || own('import_price');
    if (!conf.energy) {
      if (wanted && !charger) out.error = `Charger ${wanted} (configured for this report) does not exist.`;
      else if (!charger && chargers.length > 1) out.error = `There are ${chargers.length} chargers: choose the charger for this report.`;
      else if (charger && !charger.energy) out.error = `Charger "${charger.name}" has no energy meter in HomeEMS: set an energy meter (entities.energy) for this report.`;
    }
    return out;
  }
  static getStubConfig(hass) {
    const src = MidEvChargingReportCard.resolveSources(hass, {}, '');
    return {
      type: 'custom:homeems-ev-report-card',
      title: 'EV Charging Reports',
      ...(src.charger && src.chargers.length > 1 ? { charger: src.charger.id } : {}),
      // a HomeEMS charger gives them itself, also when its meters change later
      entities: src.chargers.length ? {} : Object.fromEntries(Object.entries(src.entities).filter(([, v]) => v)),
      settings: { default_tariff: 'variable', fixed_price: 0.30, meter_certified: false },
    };
  }
  static getConfigElement() { return document.createElement('homeems-ev-report-card-editor'); }

  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._s = null;           // UI state
    this._data = null;        // normalised series for the loaded window
    this._report = null;
    this._open = new Set();   // expanded sessions
    this._loading = null;
    this._ack = false;
  }

  setConfig(config) {
    if (!config) throw new Error('Invalid configuration');
    this._config = JSON.parse(JSON.stringify(config));
    this._config.entities = this._config.entities || {};
    this._config.settings = this._config.settings || {};
    this._config.report = this._config.report || {};
    const slug = x => String(x).toLowerCase().replace(/[^a-z0-9]+/g, '_');
    this._keyOld = 'homeems_ev_report:' + slug(this._config.storage_key || this._config.title || 'default');
    // a card for its own charger keeps its own choices (the title is often the same)
    const own = !this._config.storage_key && (this._config.charger || this._config.entities.energy);
    this._key = this._keyOld + (own ? ':' + slug(own) : '');
    this._s = null; this._data = null; this._report = null;
    if (this._hass) this._init();
  }

  set hass(h) {
    const first = !this._hass;
    this._hass = h;
    if (first && this._config) this._init();
  }
  get hass() { return this._hass; }
  // the card speaks the language of Home Assistant; the exports the language chosen for them (default the same)
  _uiLang() { const h = this._hass; return I18n.lang((h && h.locale && h.locale.language) || (h && h.language) || (typeof navigator !== 'undefined' ? navigator.language : 'en')); }
  _L() { return ReportOut.inCurrency(I18n.make(this._uiLang()), (this._config && this._config.settings.currency) || (this._hass && this._hass.config && this._hass.config.currency)); }
  _reportLang() { const o = this._s && this._s.options && this._s.options.lang; return o ? I18n.lang(o) : this._uiLang(); }
  getCardSize() { return this._isOpen ? 14 : 1; }
  // folded by default (config open: true unfolds it); a click on the title opens or closes it, remembered
  get _isOpen() {
    if (this._openState === undefined) {
      let saved = null;
      try { saved = localStorage.getItem('homeems-evreport-open'); } catch (e) { /* private mode */ }
      this._openState = saved != null ? saved === '1' : !!(this._config && this._config.open);
    }
    return this._openState;
  }
  // Sections view: full section width by default (24/36/48 columns in a wider
  // section), resizable down to 3 columns; height follows the content. The layout adapts to the card width.
  getGridOptions() { return { columns: 'full', min_columns: 3, rows: 'auto' }; }
  getLayoutOptions() { return { grid_columns: 4, grid_min_columns: 1 }; }   // HA < 2024.11

  /* ------------------------------------------------------- config/state */
  _cfg() {
    const c = this._config, st = c.settings;
    const src = MidEvChargingReportCard.resolveSources(this._hass, c, this._s && this._s.charger);
    const ent = src.entities;
    // a report for one charging tag: that tag's own energy meter counts only its sessions
    const tag = this._s && this._s.tag, car = this._car();
    if (car) {
      // a report for one car: the meters of its tags together (each step knows its tag); the charger's own meter
      // (fine steps) gives when that energy came
      if (ent.energy && !car.meters.some(m => m.entity === ent.energy) && this._hass.states[ent.energy]) ent.meter = ent.energy;
      ent.energy = car.meters[0].entity;
      ent.tags = car.meters.map(m => ({ entity: m.entity, name: m.name }));
    } else if (tag && this._hass && this._hass.states[tag]) {
      // the tag's meter counts its energy, but often updates only now and then: the charger's own meter (fine
      // steps) gives when that energy came, so each quarter gets its own energy and price
      if (ent.energy && ent.energy !== tag && this._hass.states[ent.energy]) ent.meter = ent.energy;
      ent.energy = tag;
    }
    return {
      entities: ent, charger: src.charger, chargers: src.chargers, chargerFixed: src.chargerFixed, sourceError: src.error,
      tz: st.timezone || (this._hass && this._hass.config && this._hass.config.time_zone) || Intl.DateTimeFormat().resolvedOptions().timeZone,
      locale: st.locale || (this._hass && this._hass.locale && this._hass.locale.language) || navigator.language || 'en',
      currency: st.currency || (this._hass && this._hass.config && this._hass.config.currency) || 'EUR',
    };
  }
  // Charging tags (RFID cards) with their own cumulative energy meter: the go-e cards (sensor.goe_*_cards_N_energy),
  // or the list in the card configuration (tags: [entity] or [{entity, name}]).
  _tags() {
    const h = this._hass, st = (h && h.states) || {}, conf = this._config.tags;
    const idx = i => { const m = /_cards_(\d+)_energy$/.exec(i); return m ? Number(m[1]) : null; };
    const list = Array.isArray(conf) ? conf.map(t => (typeof t === 'string' ? { entity: t } : t))
      : Object.keys(st).filter(i => /^sensor\.goe_(wan_)?\w+_cards_\d+_energy$/.test(i)).sort((a, b) => idx(a) - idx(b)).map(i => ({ entity: i }));
    const names = (this._s && this._s.tagNames) || {};
    return list.filter(t => t && st[t.entity]).map(t => {
      const n = idx(t.entity);
      // the tag's value as the charger reports it (go-e: card N is tag N + 1), to find the tags of a car
      return { entity: t.entity, kwh: Number(st[t.entity].state), tag: t.tag != null ? String(t.tag) : n !== null ? String(n + 1) : null,
        name: names[t.entity] || t.name || (n !== null ? `Tag ${n + 1}` : (st[t.entity].attributes.friendly_name || t.entity)) };
    });
  }
  // The HomeEMS cars at this report's charger (or at any) whose tags have a meter here: a report per car.
  _cars() {
    const src = MidEvChargingReportCard.resolveSources(this._hass, this._config, this._s && this._s.charger);
    const tags = this._tags(), ch = src.charger ? src.charger.id : '';
    const norm = v => String(v ?? '').trim().toLowerCase();
    return (this._vehicles || []).filter(v => !v.charger || !ch || v.charger === ch).map(v => ({
      id: v.id, name: v.name,
      meters: tags.filter(t => t.tag !== null && (v.tags || []).some(x => norm(x) === norm(t.tag))),
    })).filter(v => v.meters.length);
  }
  _car(sel) {
    const id = sel ? sel.car : this._s && this._s.car;
    return (id && this._cars().find(c => c.id === id)) || null;
  }
  _tagLabel(sel) {
    if (sel ? sel.carName : this._car()) return sel ? sel.carName : this._car().name;
    if (sel && sel.tagName !== undefined) return sel.tagName; // of an archive
    const tag = sel ? sel.tag : this._s && this._s.tag;
    const t = tag && this._tags().find(x => x.entity === tag);
    return t ? t.name : (tag || '');
  }
  _defaults() {
    const st = this._config.settings, rp = this._config.report, now = Engine.localParts(Date.now(), this._cfg().tz);
    const inc = st.price_includes || {};
    return {
      mode: 'month', year: now.y, month: now.mo, tag: '', car: '', tagNames: {}, charger: '',
      fromDate: '', fromTime: '00:00', toDate: '', toTime: '00:00',
      tariff: {
        model: st.default_tariff || 'variable',
        fixed_price: Number(st.fixed_price ?? 0.30),
        fixed_plus_margin: Number(st.fixed_plus_margin ?? 0.05),
        variable_markup_percent: Number(st.variable_markup_percent ?? 0),
        variable_markup_fixed: Number(st.variable_markup_fixed ?? 0),
        negative_prices: st.negative_prices || 'pass',
      },
      pc: {
        price_type: st.price_type || 'consumer',
        vat_included: inc.vat ?? true, vat_percent: Number(st.vat_percent ?? 21),
        energy_tax_included: inc.energy_tax ?? true, energy_tax_eur_kwh: Number(st.energy_tax_eur_kwh ?? 0),
        supplier_markup_included: inc.supplier_markup ?? true, supplier_markup_eur_kwh: Number(st.supplier_markup_eur_kwh ?? 0),
      },
      engine: {
        session_pause_minutes: Number(st.session_pause_minutes ?? 10),
        power_threshold_w: Number(st.power_threshold_w ?? 100),
        min_session_kwh: Number(st.min_session_kwh ?? 0.05),
        max_power_kw: Number(st.max_power_kw ?? 25),
        charging_states: st.charging_states || Engine.DEFAULTS.charging_states,
        unplugged_states: st.unplugged_states || Engine.DEFAULTS.unplugged_states,
      },
      info: {
        employee: rp.employee || '', employer: rp.employer || '', location: rp.location || '',
        report_number: '', charger_id: st.charger_id || rp.charger_id || '', vehicle: rp.vehicle || '',
        meter_manufacturer: st.meter_manufacturer || '', meter_model: st.meter_model || '', meter_serial: st.meter_serial || '',
        meter_certified: !!st.meter_certified, logo: rp.logo || '', charger_logo: !!rp.charger_logo,
      },
      options: Object.assign({ graphs: false, quarters: false, times: false, price_calc: false, summary_only: false }, c_opts(this._config.options)),
      excluded: [],
    };
    function c_opts(o) {
      if (!o) return {};
      return { graphs: o.include_graphs, quarters: o.include_quarter_details, times: o.include_times,
        price_calc: o.include_price_calculations, summary_only: o.summary_only };
    }
  }
  // Kept for the user: what was chosen on the card, with the values the dashboard gave at that moment. Not the period
  // (the card opens on this month) nor the session detection (the card has no fields for it, only the dashboard).
  _toKeep() {
    const s = Object.assign({}, this._s), { tariff, pc, info, options } = this._defaults();
    for (const k of ['archive', 'engine', ...PERIOD_KEYS]) delete s[k];
    return Object.assign(s, { defaults: { tariff, pc, info, options } });
  }
  // What was kept, on the defaults ``d`` of now: a value changed in the dashboard since then counts again.
  _withKept(d, saved) {
    const s = JSON.parse(JSON.stringify(saved)), was = s.defaults || {};
    for (const k of ['defaults', 'archive', 'engine', ...PERIOD_KEYS]) delete s[k];
    for (const g of Object.keys(was)) for (const k of Object.keys(was[g]))
      if (s[g] && (was[g][k] ?? false) !== (d[g][k] ?? false)) delete s[g][k];
    return deepMerge(d, s);
  }
  async _init() {
    const d = this._defaults();
    let saved = null;
    try { const r = await this._hass.callWS({ type: 'frontend/get_user_data', key: this._key }); saved = r && r.value;
      if (!saved && this._key !== this._keyOld) { const o = await this._hass.callWS({ type: 'frontend/get_user_data', key: this._keyOld }); saved = o && o.value; }
    } catch (e) { /* older HA */ }
    if (!saved) { try { saved = JSON.parse(localStorage.getItem(this._key) || 'null'); } catch (e) { saved = null; } }
    this._s = saved ? this._withKept(d, saved) : d;
    // the cars with their tags (HomeEMS): for a report per car; none without HomeEMS
    try { const r = await this._hass.callWS({ type: 'homeems/vehicles' }); this._vehicles = (r && r.vehicles) || []; } catch (e) { this._vehicles = []; }
    // these are never persisted
    this._s.archive = null;
    try { this._logoLocal = localStorage.getItem(this._key + ':logo') || ''; } catch (e) { this._logoLocal = ''; }
    if (saved && !saved.defaults) this._persist(); // kept by an older version: from now on a change in the dashboard shows
    this._render();
    this._load();
  }
  _persist() {
    if (this._s.archive) return; // what an archive brought along is not this card's own setting
    const s = this._toKeep();
    clearTimeout(this._pt);
    this._pt = setTimeout(async () => {
      try { await this._hass.callWS({ type: 'frontend/set_user_data', key: this._key, value: s }); }
      catch (e) { try { localStorage.setItem(this._key, JSON.stringify(s)); } catch (e2) { /* ignore */ } }
    }, 600);
  }

  // The period in the local calendar: a whole custom day runs to midnight of the next local date (23 or 25 hours on
  // the clock changes), never +86 400 s. See Engine.zonedToUtc for wall times that occur twice or not at all.
  _period(sel) {
    const s = sel || this._s, tz = sel ? sel.tz : this._cfg().tz;
    if (s.mode === 'month') return Engine.monthRange(s.year, s.month, tz);
    return Engine.customRange(s.fromDate, s.fromTime, s.toDate, s.toTime, tz);
  }
  // The selection a report is made for, fixed when its load starts: period, tag, charger and sources. Everything an
  // export says about the report (label, file name, number) comes from this, never from the live controls.
  _selection() {
    const s = this._s, cfg = this._cfg();
    const sel = { mode: s.mode, year: s.year, month: s.month, fromDate: s.fromDate, fromTime: s.fromTime, toDate: s.toDate,
      toTime: s.toTime, tag: s.tag || '', car: this._car() ? s.car : '', carName: this._car() ? this._car().name : '', tz: cfg.tz, locale: cfg.locale, charger: cfg.charger ? cfg.charger.id : '',
      entities: Object.assign({}, cfg.entities), model: s.tariff.model };
    sel.period = this._period(sel);
    sel.key = JSON.stringify([sel.mode, sel.year, sel.month, sel.fromDate, sel.fromTime, sel.toDate, sel.toTime, sel.tag, sel.tz,
      sel.entities.energy, sel.entities.price, sel.entities.power, sel.entities.status, sel.entities.meter || '',
      sel.car, (sel.entities.tags || []).map(t => t.entity).join(',')]);
    return sel;
  }
  // dates and numbers of the exports: those of the report language when one is chosen
  _exportLocale() {
    const o = this._s.options.lang;
    return this._config.settings.locale || (o ? { nl: 'nl-NL', en: 'en-GB' }[I18n.lang(o)] : this._cfg().locale);
  }
  _periodLabel(sel, lang) {
    const s = sel || this._s, cfg = sel || this._cfg();
    if (s.mode === 'month') {
      const name = new Intl.DateTimeFormat((lang || this._uiLang()) === 'nl' ? 'nl-NL' : 'en-GB', { month: 'long', timeZone: 'UTC' }).format(new Date(Date.UTC(2000, s.month - 1, 1)));
      return `${name} ${s.year}`;
    }
    const p = sel ? sel.period : this._period(); if (!p) return '';
    const F = ReportOut.fmt({ tz: cfg.tz, locale: cfg.locale });
    return `${F.dt(p.from)} – ${F.dt(p.to - 60000)}`;
  }
  _fileStem(sel) {
    const tag = this._tagLabel(sel).replace(/[^A-Za-z0-9]+/g, '-').replace(/^-|-$/g, '');
    return this._fileStemPeriod(sel) + (tag ? `_${tag}` : '');
  }
  _fileStemPeriod(sel) {
    const s = sel || this._s, p = sel ? sel.period : this._period(), tz = sel ? sel.tz : this._cfg().tz;
    const stem = I18n.make(this._reportLang())('EV_Charging_Report');
    if (s.mode === 'month') return `${stem}_${s.year}-${String(s.month).padStart(2, '0')}`;
    const lp = Engine.localParts(p.from, tz), lq = Engine.localParts(p.to - 1, tz);
    const d = x => `${x.y}-${String(x.mo).padStart(2, '0')}-${String(x.d).padStart(2, '0')}`;
    return `${stem}_${d(lp)}_${d(lq)}`;
  }

  /* --------------------------------------------------------- data load */
  async _load(force) {
    // every load supersedes the one before, whatever way it ends; the report and its export belong to `sel`
    const seq = this._seq = (this._seq || 0) + 1;
    const live = () => this._seq === seq;
    if (this._s.archive) {
      // its data is all here: another period is another part of it
      const s = this._s, d = this._data;
      if (PERIOD_KEYS.some(k => s[k] !== d.sel[k])) {
        const now = Object.fromEntries(PERIOD_KEYS.map(k => [k, s[k]]));
        d.sel = Object.assign({}, d.sel, now, { period: this._period(Object.assign({ tz: d.sel.tz }, now)) });
      }
      this._error = d.sel.period ? null : this._L()('Select a valid period.');
      if (this._error) { this._report = null; this._bound = null; }
      this._compute(); return;
    }
    const sel = this._selection(), period = sel.period;
    if (!this._bound || this._bound.sel.key !== sel.key) { this._report = null; this._bound = null; }
    this._loading = null;
    if (!period) { this._error = this._L()('Select a valid period.'); this._data = null; this._render(); return; }
    const cfg = this._cfg(), ent = sel.entities, hass = this._hass;
    this._error = null;
    if (cfg.sourceError) { this._error = cfg.sourceError; this._data = null; this._report = null; this._bound = null; this._render(); return; }
    const need = Engine.requiredSeries(this._s.tariff.model);
    const check = this._checkEntities(ent, need);
    if (check.fatal) { this._error = check.fatal; this._data = null; this._report = null; this._bound = null; this._render(); return; }
    const margin = 36 * 3600000;                         // reconstruct sessions crossing the period edges
    const from = period.from - margin, to = Math.min(period.to + margin, Date.now() + 60000);
    if (to <= from) { this._data = { raw: {}, energy: [], price: [], window: { from, to }, units: check.units, sel, withPrice: need.price }; this._normalize(); this._compute(); return; }
    // a report per car: the meters of its tags (merged in _normalize) are its energy
    const tagKeys = (ent.tags || []).map((t, i) => 'tag:' + i);
    const entityOf = k => (k.startsWith('tag:') ? ent.tags[Number(k.slice(4))].entity : ent[k]);
    const plan = tagKeys.length ? tagKeys.map(k => [k, 7, false]) : [['energy', 7, false]];
    if (need.price) plan.push(['price', 14, true]);   // a fixed compensation needs no price history
    if (ent.status) plan.push(['status', 14, false]);
    if (ent.power) plan.push(['power', 2, false]);
    if (ent.meter) plan.push(['meter', 7, false]);
    const token = {}; this._loading = { token, done: 0, total: plan.reduce((a, p) => a + HistoryLoader.chunkCount(from, to, p[1]), 0) };
    if (force) await HistoryLoader.clear();
    if (!live()) return;
    this._render();
    try {
      const raw = {};
      let statsUntil = 0, hourlyUntil = 0;
      const newer = {};
      for (const [k, days, attrs] of plan) {
        const isEnergy = k === 'energy' || k.startsWith('tag:');
        raw[k] = await HistoryLoader.fetchEntity(hass, entityOf(k), from, to, { chunkDays: days, withAttributes: attrs, stopWhenEmpty: true }, n => {
          if (live() && this._loading && this._loading.token === token) { this._loading.done += n; this._progress(); }
        });
        if (!live()) return;     // superseded: a newer selection or load owns the card now
        // older than the recorder keeps: hourly statistics (no status there; sessions then come from the meter)
        const first = raw[k].reduce((m, r) => Math.min(m, r.lu * 1000), Infinity);
        if (k !== 'status' && k !== 'meter' && first > from + 3600000) {
          const end = Math.min(first, to);
          const st = await HistoryLoader.fetchStats(hass, entityOf(k), from, end, isEnergy ? 'energy' : k).catch(() => null);
          if (!live()) return;
          // nothing older kept at all, not even in the statistics: the meter did not exist yet (nothing is missing)
          if (st && !st.length) newer[k] = true;
          // only whole periods before the first state: the period the history starts in is no older data
          const older = (st || []).filter(r => (r.lu * 1000) + (isEnergy ? 0 : r.h) <= end);
          if (older.length) {
            raw[k] = older.concat(raw[k]); statsUntil = Math.max(statsUntil, end);
            const hr = older.filter(r => r.h === 3600000);
            if (hr.length) hourlyUntil = Math.max(hourlyUntil, hr[hr.length - 1].lu * 1000);
          }
        }
      }
      this._data = { raw, window: { from, to }, units: check.units, priceFactor: check.priceFactor, loaded: Date.now(), statsUntil, hourlyUntil, newer,
        sel, withPrice: need.price };
      this._normalize();
      this._loading = null;
      this._compute();
    } catch (e) {
      if (!live()) return;
      this._loading = null;
      this._error = this._L()('Could not load history: ') + (e && (e.message || e.code) || e);
      this._render();
    }
  }
  // validates (and clears unusable optional entities in) the given entity map; `need` (Engine.requiredSeries) says
  // which series the chosen tariff form needs. Units are checked before any money is computed.
  _checkEntities(ent, need) {
    const st = this._hass.states, cfg = this._cfg(), settings = this._config.settings || {};
    need = need || Engine.requiredSeries(this._s.tariff.model);
    const msgs = [], units = {}, L = this._L();
    if (!ent.energy) return { fatal: L('No energy meter for this report. Choose the charger, or set entities.energy in the card configuration.') };
    if (need.price && !ent.price) return { fatal: L('The Variable and Fixed+ tariffs need a price entity. Set entities.price in the card configuration, or use the Fixed tariff.') };
    for (const k of ['energy', 'price', 'power', 'status']) {
      if (!ent[k] || (k === 'price' && !need.price)) continue;
      if (!st[ent[k]]) { if (k === 'energy' || k === 'price') return { fatal: L('Entity {e} ({k}) does not exist.', { e: ent[k], k }) }; msgs.push(L('Entity {e} ({k}) does not exist and is ignored.', { e: ent[k], k })); ent[k] = ''; continue; }
      units[k] = st[ent[k]].attributes.unit_of_measurement || '';
    }
    if (Engine.energyFactor(units.energy) === null) return { fatal: L('Energy entity {e} has unit "{u}"; expected kWh, Wh or MWh.', { e: ent.energy, u: units.energy }) };
    if (ent.meter) {   // the charger's own meter, for when a tag's energy came: only a usable energy meter
      units.meter = st[ent.meter] ? st[ent.meter].attributes.unit_of_measurement || '' : null;
      if (units.meter === null || Engine.energyFactor(units.meter) === null) { ent.meter = ''; delete units.meter; }
    }
    if (ent.power && Engine.powerFactor(units.power) === null) { msgs.push(L('Power entity unit "{u}" not supported (W or kW); power is ignored.', { u: units.power })); ent.power = ''; }
    let priceFactor = null;
    if (need.price) {
      const unit = settings.price_unit || units.price;
      priceFactor = Engine.priceUnitFactor(unit, cfg.currency);
      if (priceFactor === null) return { fatal: L('Price entity {e} has unit "{u}"; expected {c}/kWh, ct/kWh or {c}/MWh. Set settings.price_unit if the sensor has no or another unit.', { e: ent.price, u: unit, c: cfg.currency }) };
      units.price = unit;
    }
    const sc = st[ent.energy].attributes.state_class;
    if (sc && !/total/.test(sc)) msgs.push(L('Energy entity has state_class "{s}"; a cumulative (total_increasing) meter is expected.', { s: sc }));
    this._entityMsgs = msgs;
    return { units, priceFactor };
  }
  _normalize() {
    const d = this._data, s = this._s, u = d.units || {}, cfg = this._cfg();
    if (!d.raw) return;   // an imported archive: its series are normalised already
    d.hash = null;
    const tagsEnt = (d.sel && d.sel.entities.tags) || [];
    if (tagsEnt.length) {
      // one car: its tags' meters as one, each step labelled with its tag; each tag's own readings for its sessions
      const meters = tagsEnt.map((t, i) => ({ tag: t.name, series: Engine.normalizeEnergy(d.raw['tag:' + i] || [], Engine.energyFactor(u.energy) ?? 1) }));
      d.energy = Engine.mergeMeters(meters);
      d.tagMeters = Object.fromEntries(meters.map(m => [m.tag, m.series]));
    } else {
      d.energy = Engine.normalizeEnergy((d.raw && d.raw.energy) || [], Engine.energyFactor(u.energy) ?? 1);
      d.tagMeters = null;
    }
    d.power = d.raw && d.raw.power ? Engine.normalizePower(d.raw.power, Engine.powerFactor(u.power) ?? 1) : null;
    d.meter = d.raw && d.raw.meter && d.raw.meter.length ? Engine.normalizeEnergy(d.raw.meter, Engine.energyFactor(u.meter) ?? 1) : null;
    d.status = d.raw && d.raw.status ? Engine.normalizeStatus(d.raw.status, s.engine.charging_states) : null;
    d.plug = d.raw && d.raw.status ? Engine.normalizePlug(d.raw.status, s.engine.unplugged_states) : null;
    // prices in <currency>/kWh: the unit of each recorded state where known (a sensor can change unit), else the
    // entity's unit; a configured settings.price_unit overrides both
    const override = !!(this._config.settings || {}).price_unit;
    const prices = Engine.normalizePrice((d.raw && d.raw.price) || [], { factor: d.priceFactor ?? 1, currency: cfg.currency, rowUnits: !override });
    const bad = prices.some(p => p.unit_error);
    d.price = prices.map(p => ({ t: p.t, v: p.v }));
    const known = d.price.filter(p => p.v !== null).map(p => Math.abs(p.v)).sort((a, b) => a - b);
    const median = known.length ? known[Math.floor(known.length / 2)] : null;
    const L = I18n.make(this._reportLang());
    d.priceNote = bad ? L('Some recorded prices have an unknown unit and are treated as missing.')
      : median !== null && median > 5 ? L('The prices are around {p} {c}/kWh after conversion: check the price unit (ct/kWh?).', { p: median.toFixed(2), c: cfg.currency }) : null;
    // a history that starts later than the period is no note: a meter starts at its first reading, and sessions
    // before it are not known anyway; only no energy history at all is worth saying
    d.historyNote = d.energy.some(p => p.v !== null) ? null : L('No energy history in this period.');
  }
  _compute() {
    if (!this._data) { this._render(); return; }
    const d = this._data, s = this._s;
    if (!d.sel) d.sel = this._selection();
    const period = d.sel.period; if (!period) { this._render(); return; }
    // a tariff form that needs prices, on data loaded without them: load again (the report waits for it)
    if (Engine.requiredSeries(s.tariff.model).price && d.withPrice === false && !s.archive) { this._report = null; this._bound = null; this._load(); return; }
    const pc = Object.assign({}, s.pc);
    if (pc.price_type === 'consumer') { pc.vat_included = pc.energy_tax_included = pc.supplier_markup_included = true; }
    this._report = Engine.buildReport({ energy: d.energy, power: d.power, status: d.status, plug: d.plug, price: d.price, meter: d.meter,
      tagMeters: d.tagMeters || null }, period, s.tariff, pc, s.engine, s.excluded);
    if (d.statsUntil > period.from) {
      const F = ReportOut.fmt(Object.assign(this._cfg(), { locale: this._exportLocale() })), L = I18n.make(this._reportLang());
      this._report.issues.unshift({ level: d.hourlyUntil > period.from ? 'warning' : 'info', code: 'hourly_statistics', t: period.from,
        msg: d.hourlyUntil > period.from
          ? L("Before {a} only Home Assistant's hourly statistics exist: session times there are rounded to the hour and the price is the hourly mean. Up to {b} the 5-minute statistics are used (times to 5 minutes).", { a: F.dt(d.hourlyUntil), b: F.dt(d.statsUntil) })
          : L('Before {a} the 5-minute statistics are used (the detailed history starts later): session times there are rounded to 5 minutes.', { a: F.dt(d.statsUntil) }) });
    }
    if (s.archive && (period.from < d.window.from + 36 * 3600000 - 60000 || period.to > d.window.to)) {
      this._report.issues.unshift({ level: 'warning', code: 'archive_window', msg: I18n.make(this._reportLang())('Selected period extends beyond the data contained in the imported archive.') });
    }
    if (d.priceNote) this._report.issues.unshift({ level: 'warning', code: 'price_unit', t: period.from, msg: d.priceNote });
    // once per load: a month of a busy power sensor is millions of characters
    d.hash = d.hash || Engine.sha256(JSON.stringify([d.energy, d.price, d.status, d.power, d.plug, d.meter, d.tagMeters].map(x => x || null)));
    this._hash = d.hash;
    // the export is bound to this: the report, its data and its selection, with the metadata taken now
    const sel = d.sel, locale = this._exportLocale();
    this._bound = Object.freeze({
      sel, report: this._report, data: d, hash: this._hash,
      periodLabel: this._periodLabel(Object.assign({}, sel, { locale }), this._reportLang()), lang: this._reportLang(), locale, fileStem: this._fileStem(sel), tagLabel: this._tagLabel(sel),
      reportNumber: this._reportNumber(false, sel), priceText: this._priceText(I18n.make(this._reportLang())),
      entities: s.archive ? s.archive.entities : sel.entities,
      settings: JSON.parse(JSON.stringify({ tariff: s.tariff, pc: s.pc, engine: s.engine, info: s.info, options: s.options, excluded: s.excluded })),
    });
    this._render();
  }
  // The bound report may be exported only while it still is the report of the current selection.
  _exportable() {
    const b = this._bound;
    if (!b || this._loading || b.report !== this._report) return null;
    if (!this._s.archive && b.sel.key !== this._selection().key) return null;
    return b;
  }

  /* -------------------------------------------------------- rendering */
  _progress() {
    const el = this.shadowRoot.querySelector('.progress > i');
    if (el && this._loading) el.style.width = (100 * this._loading.done / Math.max(1, this._loading.total)).toFixed(1) + '%';
    const t = this.shadowRoot.querySelector('.progress-label');
    if (t && this._loading) t.textContent = this._L()('Loading history… {a}/{b}', { a: this._loading.done, b: this._loading.total });
  }
  _render() {
    // not while someone types in a field: rebuilding the card would drop the focus and swallow the click that leaves
    // the field; it follows a moment after leaving it
    const ae = this.shadowRoot.activeElement;
    if (ae && ae.tagName === 'INPUT' && !['checkbox', 'radio', 'file', 'button'].includes(ae.type)) {
      if (!ae._wait) {
        ae._wait = true;
        ae.addEventListener('blur', () => setTimeout(() => { ae._wait = false; if (ae.isConnected) this._render(); }, 300), { once: true });
      }
      return;
    }
    const L = this._L();
    if (!this._s) { this.shadowRoot.innerHTML = `<ha-card><div class="pad">${L('Loading…')}</div></ha-card>`; return; }
    const cfg = this._cfg(), s = this._s, r = this._report, kwhU = ReportOut.unit(cfg.currency), F = ReportOut.fmt(cfg);
    const esc = x => String(x ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const T = r ? r.totals : null;
    const years = []; const ny = Engine.localParts(Date.now(), cfg.tz).y; for (let y = ny - 5; y <= ny; y++) years.push(y);
    const months = Array.from({ length: 12 }, (_, i) => new Intl.DateTimeFormat(this._uiLang() === 'nl' ? 'nl-NL' : 'en-GB', { month: 'long', timeZone: 'UTC' }).format(new Date(Date.UTC(2000, i, 1))));
    const tags = this._tags(), cars = this._cars(), car = this._car();
    const tm = s.tariff.model;
    // the data of an archive is of one charger and tag: shown, not chosen
    const from = s.archive ? s.archive.entities || {} : cfg.entities, subject = s.archive ? this._tagLabel(this._data.sel) : '';
    const errors = r ? r.issues.filter(i => i.level !== 'info').concat(r.sessions.filter(x => !x.excluded).flatMap(x => x.flags.filter(f => f.level !== 'info').map(f => Object.assign({ sid: x.id, date: F.date(x.start) }, f)))) : [];
    const hasError = r && r.quality === 'error' || !!(this._data && this._data.historyNote);
    const canExport = !!this._exportable() && r && T.sessions > 0 && (!hasError || this._ack);
    const covText = r ? ReportOut.coverageText(r, L) : '';
    const brand = this._chargerBrand((this._data && this._data.sel && this._data.sel.entities) || (this._cfg().entities));
    const chk = (k, label) => `<label class="chk"><input type="checkbox" data-opt="${k}" ${s.options[k] ? 'checked' : ''}><span>${label}</span></label>`;
    const num = (path, v, step, label, suffix) => `<label class="fld"><span>${label}</span><div class="inp"><input type="number" step="${step}" data-path="${path}" value="${esc(v)}">${suffix ? `<em>${suffix}</em>` : ''}</div></label>`;
    const txt = (path, v, label, ph) => `<label class="fld"><span>${label}</span><div class="inp"><input type="text" data-path="${path}" value="${esc(v)}" placeholder="${esc(ph || '')}"></div></label>`;
    const sessionsHtml = !r ? '' : r.sessions.map((x, i) => {
      const open = this._open.has(x.id);
      const sev = x.flags.some(f => f.level === 'error') ? 'err' : x.flags.some(f => f.level === 'warning') ? 'warn' : '';
      return `<div class="row ${x.excluded ? 'excl' : ''} ${open ? 'open' : ''}" data-sid="${x.id}">
        <label class="cb" title="${L('Include in report')}"><input type="checkbox" data-incl="${x.id}" ${x.excluded ? '' : 'checked'}></label>
        <button class="rowmain" data-toggle="${x.id}">
          <span class="c-date">${F.date(x.start)}<small>${F.time(x.start)}–${F.time(x.end)}${x.partial ? ' · ' + L('partial') : ''}${x.tags && x.tags.length ? ' · ' + esc(x.tags.join(', ')) : ''}</small></span>
          <span class="c-num">${F.kwh(x.kwh)}</span>
          <span class="c-num">${F.price(x.avg_price)}</span>
          <span class="c-num strong">${x.cost === null ? `<span class="bad">${L('missing price')}</span>` : F.eur(x.cost)}</span>
          <span class="c-flag">${sev ? `<i class="dot ${sev}" title="${esc(x.flags.map(f => F.note(L, f.msg)).join('\n'))}"></i>` : ''}<svg viewBox="0 0 24 24" class="chev"><path d="M7 10l5 5 5-5z"/></svg></span>
        </button>
        ${open ? this._detail(x, F, esc) : ''}
      </div>`;
    }).join('');

    const title = esc(this._config.title && this._config.title !== 'EV Charging Reports' ? this._config.title : L('EV Charging Reports'));
    const chev = open => `<span class="fchev${open ? ' up' : ''}" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M8.6 16.6 13.2 12 8.6 7.4 10 6l6 6-6 6z"/></svg></span>`;
    const ricon = '<span class="fic" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zm-1 7V3.5L18.5 9zM8 17h2v-5H8zm3 0h2V10h-2zm3 0h2v-3h-2z"/></svg></span>';
    if (!this._isOpen) {
      // folded: one line with the period shown and its totals; a click opens it
      const sum = T ? `${this._periodLabel(this._bound && this._bound.sel)} · ${F.kwh(T.kwh)}${T.cost !== null ? ' · ' + F.eur(T.cost) : ''}` : this._periodLabel();
      this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card class="folded"><div class="fold">
        <button class="ftitle" data-act="fold" aria-expanded="false">${ricon}<span class="ft">${title}</span>${chev(false)}</button>
        ${sum ? `<button class="fsum" data-act="fold">${esc(sum)}</button>` : ''}</div></ha-card>`;
      this._bind();
      return;
    }
    this.shadowRoot.innerHTML = `<style>${STYLE}</style>
<ha-card>
  <div class="head">
    <div>
      <button class="ftitle" data-act="fold" aria-expanded="true">${ricon}<span class="title">${title}</span>${chev(true)}</button>
      <div class="sub">${s.archive ? `<span class="chip arch">${L('Archive')} · ${esc(s.archive.name)}</span>` : `<span class="chip live">${L('Live')}</span>`}
        ${cfg.charger && !s.archive ? esc(cfg.charger.name) + ' · ' : ''}${esc(from.energy || '—')}${Engine.requiredSeries(s.tariff.model).price ? ' · ' + esc(from.price || '—') : ''}</div>
    </div>
    <div class="headbtns">
      <button class="icon" data-act="refresh" title="${L('Reload history')}"><svg viewBox="0 0 24 24"><path d="M17.65 6.35A7.96 7.96 0 0 0 12 4a8 8 0 1 0 7.73 10h-2.08A6 6 0 1 1 12 6c1.66 0 3.14.69 4.22 1.78L13 11h7V4z"/></svg></button>
      <button class="icon" data-act="export-archive" title="${L('Export data archive (JSON)')}"><svg viewBox="0 0 24 24"><path d="M5 20h14v-2H5zm7-18-5.5 5.5 1.41 1.41L11 5.83V16h2V5.83l3.09 3.08 1.41-1.41z"/></svg></button>
      <button class="icon" data-act="import-archive" title="${L('Import data archive (JSON)')}"><svg viewBox="0 0 24 24"><path d="M5 20h14v-2H5zm7-2 5.5-5.5-1.41-1.41L13 14.17V4h-2v10.17l-3.09-3.08L6.5 12.5z"/></svg></button>
      <input type="file" accept="application/json,.json" class="hidden" data-file="archive">
    </div>
  </div>
  ${this._loading ? `<div class="loading"><div class="progress"><i style="width:${(100 * this._loading.done / Math.max(1, this._loading.total)).toFixed(1)}%"></i></div><div class="progress-label">${L('Loading history… {a}/{b}', { a: this._loading.done, b: this._loading.total })}</div></div>` : ''}
  ${this._error ? `<div class="banner error">${esc(L.msg(this._error))}</div>` : ''}
  ${(this._entityMsgs || []).map(m => `<div class="banner warn">${esc(m)}</div>`).join('')}

  <div class="tiles">
    <div class="tile"><span>${L('Total Energy')}</span><b>${T ? F.kwh(T.kwh) : '—'}</b></div>
    <div class="tile"><span>${L('Total Costs')}</span><b>${T ? (T.cost === null ? F.eur(T.cost_partial) + '*' : F.eur(T.cost)) : '—'}</b>${T && T.cost === null && T.price_coverage != null ? `<small>${L('price known for {p}% of the kWh', { p: (T.price_coverage * 100).toFixed(1) })}</small>` : ''}</div>
    <div class="tile"><span>${L('Average Price')}</span><b>${T && T.avg_price !== null ? F.price(T.avg_price) + '<small>/kWh</small>' : '—'}</b></div>
    <div class="tile"><span>${L('Charging Sessions')}</span><b>${T ? T.sessions : '—'}</b></div>
  </div>

  ${covText ? `<div class="banner warn">${esc(covText)}</div>` : ''}
  <div class="panel">
    <div class="group">
      ${cfg.chargers.length > 1 && !cfg.chargerFixed && !s.archive ? `<label class="fld"><span>${L('Charger')}</span><div class="inp"><select data-path="charger"><option value="" ${cfg.charger ? '' : 'selected'}>${L('Choose a charger…')}</option>${cfg.chargers.map(c => `<option value="${esc(c.id)}" ${cfg.charger && cfg.charger.id === c.id ? 'selected' : ''}>${esc(c.name)}</option>`).join('')}</select></div></label>` : ''}
      <div class="gtitle">${L('Report period')}</div>
      <div class="seg" role="tablist">
        <button class="${s.mode === 'month' ? 'on' : ''}" data-set="mode" data-val="month">${L('Month')}</button>
        <button class="${s.mode === 'custom' ? 'on' : ''}" data-set="mode" data-val="custom">${L('Custom period')}</button>
      </div>
      ${s.mode === 'month' ? `
      <div class="grid2">
        <label class="fld"><span>${L('Month')}</span><div class="inp"><select data-path="month">${months.map((m, i) => `<option value="${i + 1}" ${s.month === i + 1 ? 'selected' : ''}>${m}</option>`).join('')}</select></div></label>
        <label class="fld"><span>${L('Year')}</span><div class="inp"><select data-path="year">${years.map(y => `<option ${s.year === y ? 'selected' : ''}>${y}</option>`).join('')}</select></div></label>
      </div>
      <div class="quick"><button data-act="this-month">${L('Current month')}</button><button data-act="last-month">${L('Previous month')}</button></div>`
      : `<div class="grid2">
        <label class="fld"><span>${L('Start date')}</span><div class="inp"><input type="date" data-path="fromDate" value="${esc(s.fromDate)}"></div></label>
        <label class="fld"><span>${L('Start time')}</span><div class="inp"><input type="time" data-path="fromTime" value="${esc(s.fromTime)}"></div></label>
        <label class="fld"><span>${L('End date')}</span><div class="inp"><input type="date" data-path="toDate" value="${esc(s.toDate)}"></div></label>
        <label class="fld"><span>${L('End time')} <small>(${L('00:00 = end of day')})</small></span><div class="inp"><input type="time" data-path="toTime" value="${esc(s.toTime)}"></div></label>
      </div>`}
      <div class="hint">${esc(this._periodLabel(s.archive ? this._data.sel : null))} · ${esc(s.archive ? this._data.sel.tz : cfg.tz)}</div>
      ${s.archive ? (subject ? `<div class="hint">${L('Report for')}: ${esc(subject)}</div>` : '') : tags.length ? `<div class="grid2">
        <label class="fld"><span>${L(cars.length ? 'Report for' : 'Charging tag')}</span><div class="inp"><select data-subject><option value="">${L('All sessions')}</option>${cars.length ? `<optgroup label="${esc(L('Cars'))}">${cars.map(c => `<option value="car:${esc(c.id)}" ${car && car.id === c.id ? 'selected' : ''}>${esc(c.name)} · ${esc(c.meters.map(m => m.name).join(', '))}</option>`).join('')}</optgroup><optgroup label="${esc(L('Charging tags'))}">` : ''}${tags.map(t => `<option value="${esc(t.entity)}" ${!car && s.tag === t.entity ? 'selected' : ''}>${esc(t.name)}${isFinite(t.kwh) ? ` · ${esc(t.kwh.toFixed(1))} kWh` : ''}</option>`).join('')}${cars.length ? '</optgroup>' : ''}</select></div></label>
        ${s.tag && !car ? `<label class="fld"><span>${L('Name of this tag')}</span><div class="inp"><input type="text" data-tagname="${esc(s.tag)}" value="${esc((s.tagNames || {})[s.tag] || '')}" placeholder="${esc(this._tagLabel())}"></div></label>` : ''}
      </div>
      ${car ? `<div class="hint">${esc(L("Only the energy counted on the meters of this car's tags ({t}); each session shows its tag.", { t: car.meters.map(m => m.name).join(', ') }))}</div>`
        : s.tag ? `<div class="hint">${esc(L("Only the energy counted on this tag's own meter ({t}).", { t: s.tag }))}</div>` : ''}` : ''}
    </div>

    <div class="group">
      <div class="gtitle">${L('Tariff')}</div>
      <div class="seg three">
        <button class="${tm === 'fixed' ? 'on' : ''}" data-set="tariff.model" data-val="fixed">${L('Fixed')}</button>
        <button class="${tm === 'fixed_plus' ? 'on' : ''}" data-set="tariff.model" data-val="fixed_plus">${L('Fixed+')}</button>
        <button class="${tm === 'variable' ? 'on' : ''}" data-set="tariff.model" data-val="variable">${L('Variable')}</button>
      </div>
      <div class="grid2">
        ${tm !== 'variable' ? num('tariff.fixed_price', s.tariff.fixed_price, '0.001', L('Fixed tariff'), kwhU) : ''}
        ${tm === 'fixed_plus' ? num('tariff.fixed_plus_margin', s.tariff.fixed_plus_margin, '0.001', L('Minimum above session peak'), kwhU) : ''}
        ${tm === 'variable' ? num('tariff.variable_markup_percent', s.tariff.variable_markup_percent, '0.1', L('Markup'), '%') + num('tariff.variable_markup_fixed', s.tariff.variable_markup_fixed, '0.001', L('Fixed markup'), kwhU) : ''}
        ${tm === 'variable' ? `<label class="fld"><span>${L('Negative prices')}</span><div class="inp"><select data-path="tariff.negative_prices"><option value="pass" ${s.tariff.negative_prices !== 'zero' ? 'selected' : ''}>${L('Pass on as credit')}</option><option value="zero" ${s.tariff.negative_prices === 'zero' ? 'selected' : ''}>${L('Count as €0')}</option></select></div></label>` : ''}
      </div>
      <div class="hint">${esc(this._tariffHint(L))}</div>
    </div>

    <details class="group" ${this._openGroups && this._openGroups.pc ? 'open' : ''} data-grp="pc">
      <summary class="gtitle">${L('Price composition')}</summary>
      <div class="seg">
        <button class="${s.pc.price_type === 'consumer' ? 'on' : ''}" data-set="pc.price_type" data-val="consumer">${L('All-in consumer price')}</button>
        <button class="${s.pc.price_type === 'market' ? 'on' : ''}" data-set="pc.price_type" data-val="market">${L('Market / partial price')}</button>
      </div>
      ${s.pc.price_type === 'market' ? `<div class="grid2">
        <label class="chk"><input type="checkbox" data-bool="pc.vat_included" ${s.pc.vat_included ? 'checked' : ''}><span>${L('Includes VAT')}</span></label>
        ${s.pc.vat_included ? '<span></span>' : num('pc.vat_percent', s.pc.vat_percent, '0.1', L('VAT'), '%')}
        <label class="chk"><input type="checkbox" data-bool="pc.energy_tax_included" ${s.pc.energy_tax_included ? 'checked' : ''}><span>${L('Includes energy tax')}</span></label>
        ${s.pc.energy_tax_included ? '<span></span>' : num('pc.energy_tax_eur_kwh', s.pc.energy_tax_eur_kwh, '0.00001', L('Energy tax (excl. VAT)'), kwhU)}
        <label class="chk"><input type="checkbox" data-bool="pc.supplier_markup_included" ${s.pc.supplier_markup_included ? 'checked' : ''}><span>${L('Includes supplier markup')}</span></label>
        ${s.pc.supplier_markup_included ? '<span></span>' : num('pc.supplier_markup_eur_kwh', s.pc.supplier_markup_eur_kwh, '0.00001', L('Supplier markup (excl. VAT)'), kwhU)}
      </div>` : ''}
      <div class="hint">${esc(this._priceText(L))}</div>
    </details>

    <details class="group" ${this._openGroups && this._openGroups.info ? 'open' : ''} data-grp="info">
      <summary class="gtitle">${L('Report details')}</summary>
      <div class="grid2">
        ${txt('info.employee', s.info.employee, L('Employee name'))}
        ${txt('info.employer', s.info.employer, L('Employer'))}
        ${txt('info.location', s.info.location, L('Charging location'))}
        ${txt('info.report_number', s.info.report_number, L('Report number'), this._reportNumber(true))}
        ${txt('info.charger_id', s.info.charger_id, L('Charger identification'))}
        ${txt('info.vehicle', s.info.vehicle, L('Vehicle'))}
        ${txt('info.meter_manufacturer', s.info.meter_manufacturer, L('Meter manufacturer'))}
        ${txt('info.meter_model', s.info.meter_model, L('Meter model'))}
        ${txt('info.meter_serial', s.info.meter_serial, L('Meter serial number'))}
        ${txt('info.logo', s.info.logo, L('Company logo URL'), '/local/logo.png')}
      </div>
      <div class="quick">
        <label class="chk"><input type="checkbox" data-bool="info.meter_certified" ${s.info.meter_certified ? 'checked' : ''}><span>${L('Energy meter is MID certified (I confirm)')}</span></label>
        ${brand ? `<label class="chk"><input type="checkbox" data-bool="info.charger_logo" ${s.info.charger_logo ? 'checked' : ''}><span>${L('Show the logo of the charger integration')}</span><img class="brand" src="${esc(this._brandUrl(brand))}" alt="${esc(brand)}" title="${esc(brand)}"></label>` : ''}
        <button data-act="logo-upload">${L(this._logoLocal ? 'Replace uploaded logo' : 'Upload logo')}</button>${this._logoLocal ? `<button data-act="logo-clear">${L('Remove logo')}</button>` : ''}
        <input type="file" accept="image/*" class="hidden" data-file="logo">
      </div>
    </details>

    <div class="group">
      <div class="gtitle">${L('Report Options')}</div>
      <div class="opts">
        ${chk('graphs', L('Include Charging Graphs'))}${chk('quarters', L('Include Quarter-Hour Details'))}${chk('times', L('Include Session Start/End Times'))}
        ${chk('price_calc', L('Include Price Calculations'))}${chk('summary_only', L('Summary Only'))}
      </div>
      <div class="grid2"><label class="fld"><span>${L('Report language')}</span><div class="inp"><select data-optsel="lang">
        <option value="" ${!s.options.lang ? 'selected' : ''}>${L('As Home Assistant ({l})', { l: this._uiLang() === 'nl' ? 'Nederlands' : 'English' })}</option>
        <option value="en" ${s.options.lang === 'en' ? 'selected' : ''}>English</option><option value="nl" ${s.options.lang === 'nl' ? 'selected' : ''}>Nederlands</option>
      </select></div></label></div>
    </div>
  </div>

  ${errors.length || (this._data && this._data.historyNote) ? `<div class="quality ${hasError ? 'error' : 'warn'}">
    <div class="qhead"><b>${L(hasError ? 'Data quality: not suitable for a definitive report' : 'Data quality notes')}</b><span>${L('{n} item(s)', { n: errors.length + (this._data && this._data.historyNote ? 1 : 0) })}</span></div>
    <ul>${this._data && this._data.historyNote ? `<li>${esc(L.msg(this._data.historyNote))}</li>` : ''}${errors.slice(0, 8).map(e => `<li>${e.date ? `<b>${esc(e.date)}</b> ` : ''}${esc(F.note(L, e.msg))}</li>`).join('')}${errors.length > 8 ? `<li>${L('… {n} more (all listed in the exports)', { n: errors.length - 8 })}</li>` : ''}</ul>
  </div>` : ''}

  <div class="sessions">
    <div class="shead"><span></span><span>${L('Date')}</span><span class="c-num">${L('Energy')}</span><span class="c-num">${L('Avg. price')}</span><span class="c-num">${L('Cost')}</span><span></span></div>
    ${r && r.sessions.length ? sessionsHtml : `<div class="empty">${this._loading ? L('Loading…') : r ? L('No charging sessions found in this period.') : ''}</div>`}
    ${r && r.sessions.length ? `<div class="srow-total"><span></span><span>${L('Total ({n} included)', { n: T.sessions })}</span><span class="c-num">${F.kwh(T.kwh)}</span><span class="c-num">${F.price(T.avg_price)}</span><span class="c-num strong">${T.cost === null ? F.eur(T.cost_partial) + '*' : F.eur(T.cost)}</span><span></span></div>` : ''}
    ${r && r.sessions.length > 1 ? `<div class="mini">${this._barsSvg(r.sessions.filter(x => !x.excluded), F)}</div>` : ''}
  </div>

  <div class="actions">
    ${hasError && r && T.sessions ? `<label class="chk ack"><input type="checkbox" data-act="ack" ${this._ack ? 'checked' : ''}><span>${L('I understand the data issues above and accept the report as it is (the notes stay under "Data quality" at the end).')}</span></label>` : ''}
    <div class="btns">
      <button class="sec" data-act="preview" ${canExport ? '' : 'disabled'}>${L('Preview')}</button>
      <button class="pri" data-act="pdf" ${canExport ? '' : 'disabled'}><svg viewBox="0 0 24 24"><path d="M5 20h14v-2H5zm7-2 5.5-5.5-1.41-1.41L13 14.17V4h-2v10.17l-3.09-3.08L6.5 12.5z"/></svg>${L('Download PDF')}</button>
      <button class="pri" data-act="xlsx" ${canExport ? '' : 'disabled'}><svg viewBox="0 0 24 24"><path d="M5 20h14v-2H5zm7-2 5.5-5.5-1.41-1.41L13 14.17V4h-2v10.17l-3.09-3.08L6.5 12.5z"/></svg>${L('Download Excel')}</button>
    </div>
    <div class="foot">v${CARD_VERSION} · ${r ? `${L('detection')}: ${r.activity_source}` : ''}${this._hash ? ` · ${L('data')} ${this._hash.slice(0, 12)}` : ''}</div>
  </div>
</ha-card>
  ${this._preview ? `<div class="overlay" data-act="close-preview"><div class="sheet" onclick="event.stopPropagation()"><div class="sheethead"><b>${L('Report preview')}</b><span class="sheetbtns"><a class="lnk" href="${this._preview}" target="_blank" rel="noopener">${L('Open in new tab')}</a><button class="icon" data-act="close-preview" title="${L('Close')}"><svg viewBox="0 0 24 24"><path d="M19 6.41 17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></svg></button></span></div><iframe src="${this._preview}#view=FitH&pagemode=none" title="PDF preview"></iframe></div></div>` : ''}`;
    this._bind();
  }

  _detail(x, F, esc) {
    const q = x.quarters, L = this._L();
    const showQ = q.length <= 200;
    return `<div class="detail">
      <div class="kv">
        <div><span>${L('Session')}</span><b>${esc(x.id)}</b></div>
        <div><span>${L('Start – end')}</span><b>${F.dt(x.start)} – ${F.time(x.end)}</b></div>
        ${x.tags && x.tags.length ? `<div><span>${L('Charging tag')}</span><b>${esc(x.tags.join(', '))}</b></div>` : ''}
        <div><span>${L('Meter start')}</span><b>${F.kwh3(x.meter_start)} kWh</b></div>
        <div><span>${L('Meter end')}</span><b>${F.kwh3(x.meter_end)} kWh</b></div>
        <div><span>${L('Highest price')}</span><b>${F.price(x.max_price_session)}</b></div>
        ${x.session_tariff !== null ? `<div><span>${L('Session tariff (Fixed+)')}</span><b>${F.price(x.session_tariff)}</b></div>` : ''}
        <div><span>${L('Detected from')}</span><b>${esc(L(x.source === 'activity' ? (this._report.activity_source === 'plug' ? 'plugged in to unplugged + meter' : this._report.activity_source === 'status' ? 'charging status + meter' : 'charging power + meter') : 'meter readings only'))}</b></div>
      </div>
      ${x.flags.length ? `<ul class="flags">${x.flags.map(f => `<li class="${f.level}">${esc(F.note(L, f.msg))}</li>`).join('')}</ul>` : ''}
      ${q.length > 1 ? this._sessionSvg(x, F) : ''}
      ${showQ ? `<div class="qtable"><div class="qh"><span>${L('Quarter')}</span><span>kWh</span><span>${L('Price')}</span><span>${L('Effective')}</span><span>${L('Cost')}</span></div>
        ${q.map(z => `<div class="${z.cost === null ? 'bad' : ''}"><span>${F.time(z.start)}–${F.time(z.end)}${z.interpolated_kwh > 0.01 ? ` <i title="${L('interpolated')}">~</i>` : ''}</span><span>${F.kwh3(z.kwh)}</span><span>${F.price4(z.base)}</span><span>${F.price4(z.effective)}</span><span>${z.cost === null ? L('missing') : F.price4(z.cost)}</span></div>`).join('')}</div>` : ''}
    </div>`;
  }
  // Charts as HTML columns (bars and labels keep their shape at any width); only the price and power lines are SVG,
  // stretched to the plot with a fixed line width.
  _barsSvg(list, F) {
    const max = Math.max(...list.map(s => s.kwh), 0.001);
    const every = Math.ceil(list.length / 10);
    return `<div class="sc mini-sc" role="img" aria-label="${this._L()('Energy per session (kWh)')}">
      <div class="sc-y l"><span>${F.kwh(max)}</span><span>0</span></div>
      <div class="sc-plot"><div class="sc-bars">${list.map(s => `<div class="col"><i style="height:${(s.kwh / max * 100).toFixed(1)}%" title="${F.date(s.start)}: ${F.kwh(s.kwh)}"></i></div>`).join('')}</div></div>
      <div class="sc-y r"></div>
      <div class="sc-x">${list.map((s, i) => `<span>${i % every === 0 ? F.dm(s.start) : ''}</span>`).join('')}</div>
    </div><div class="minilabel">${this._L()('Energy per session (kWh)')}</div>`;
  }
  _sessionSvg(x, F) {
    const q = x.quarters, n = q.length;
    const maxE = Math.max(...q.map(z => z.kwh), 0.001);
    const ps = q.map(z => z.base).filter(v => v !== null);
    const pMax = Math.max(0.01, ...ps), pMin = Math.min(0, ...ps), Y = v => (100 - (v - pMin) / (pMax - pMin) * 92).toFixed(2);
    // the price per quarter as steps
    let pr = '', open = false;
    q.forEach((z, i) => {
      if (z.base === null) { open = false; return; }
      const x0 = (i / n * 1000).toFixed(1), x1 = ((i + 1) / n * 1000).toFixed(1), y = Y(z.base);
      pr += `${open ? 'L' : 'M'}${x0} ${y}L${x1} ${y}`; open = true;
    });
    let powerPath = '';
    if (this._data && this._data.power && this._data.power.length) {
      const pw = this._data.power.filter(p => p.t >= q[0].start && p.t <= q[n - 1].end && p.v !== null);
      if (pw.length > 1) {
        const step = Math.ceil(pw.length / 400), maxW = pw.reduce((a, p) => Math.max(a, p.v), 1), t0 = q[0].start, span = q[n - 1].end - t0;
        powerPath = `<polyline class="pw" points="${pw.filter((_, i) => i % step === 0).map(p => `${((p.t - t0) / span * 1000).toFixed(1)},${(100 - p.v / maxW * 92).toFixed(2)}`).join(' ')}"/>`;
      }
    }
    const every = Math.ceil(n / 8);
    return `<div class="sc" role="img" aria-label="${this._L()('Energy and price per quarter')}">
      <div class="sc-y l"><span>${F.kwh3(maxE)} kWh</span><span>0</span></div>
      <div class="sc-plot">
        <div class="sc-bars">${q.map(z => `<div class="col"><i class="${z.interpolated_kwh > z.measured_kwh ? 'ip' : ''}" style="height:${(z.kwh / maxE * 92).toFixed(1)}%" title="${F.time(z.start)} ${F.kwh3(z.kwh)} kWh · ${F.price4(z.base)}"></i></div>`).join('')}</div>
        <svg class="sc-lines" viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true">${powerPath}<path class="pr" d="${pr}"/></svg>
      </div>
      <div class="sc-y r"><span class="p">${F.price(pMax)}</span><span class="p">${F.price(pMin)}</span></div>
      <div class="sc-x">${q.map((z, i) => `<span>${i % every === 0 ? F.time(z.start) : ''}</span>`).join('')}</div>
    </div><div class="legend"><i class="lb"></i>${this._L()('kWh per quarter')} <i class="lp"></i>${this._L()('price')} ${this._data && this._data.power ? '<i class="lw"></i>' + this._L()('power') : ''}</div>`;
  }


  _tariffHint(L) {
    const t = this._s.tariff;
    if (t.model === 'fixed') return L('Cost = kWh × €{p}. The dynamic price is not used.', { p: Number(t.fixed_price).toFixed(3) });
    if (t.model === 'fixed_plus') return L('Per session: tariff = max(€{p}, highest quarter price while charging + €{m}).', { p: Number(t.fixed_price).toFixed(3), m: Number(t.fixed_plus_margin).toFixed(3) });
    return L('Per quarter: effective price = price + |price| × {p}% + €{f}. Average is energy-weighted.', { p: Number(t.variable_markup_percent), f: Number(t.variable_markup_fixed).toFixed(3) });
  }
  _priceText(L) {
    L = L || this._L();
    const p = this._s.pc;
    if (p.price_type === 'consumer') return L('The price entity is treated as the full consumer price (incl. VAT, energy tax and supplier markup). Nothing is added.');
    const parts = [];
    if (!p.supplier_markup_included) parts.push(L('+ supplier markup €{v}', { v: p.supplier_markup_eur_kwh }));
    if (!p.energy_tax_included) parts.push(L('+ energy tax €{v}', { v: p.energy_tax_eur_kwh }));
    if (!p.vat_included) parts.push(L('then × (1 + {v}% VAT)', { v: p.vat_percent }));
    return L('Consumer price = entity price {x}.', { x: parts.length ? parts.join(' ') : L('(all components included)') });
  }
  _reportNumber(placeholderOnly, sel) {
    if (this._s.info.report_number && !placeholderOnly) return this._s.info.report_number;
    const p = sel ? sel.period : this._period(); if (!p) return '';
    const lp = Engine.localParts(p.from, sel ? sel.tz : this._cfg().tz);
    const h = Engine.sha256(this._s.info.employee + '|' + p.from + '|' + p.to).slice(0, 4).toUpperCase();
    return `EV-${lp.y}${String(lp.mo).padStart(2, '0')}-${h}`;
  }

  /* ----------------------------------------------------------- events */
  _bind() {
    const root = this.shadowRoot;
    root.querySelectorAll('details[data-grp]').forEach(d => d.addEventListener('toggle', () => {
      this._openGroups = this._openGroups || {}; this._openGroups[d.dataset.grp] = d.open;
    }));
    root.querySelectorAll('[data-set]').forEach(b => b.addEventListener('click', () => {
      this._setPath(b.dataset.set, b.dataset.val);
      if (b.dataset.set === 'mode' && b.dataset.val === 'custom' && !this._s.fromDate) this._seedCustom();
      this._afterChange(b.dataset.set);
    }));
    root.querySelectorAll('input').forEach(inp => inp.addEventListener('keydown', e => { if (e.key === 'Enter' && !inp.closest('dialog')) inp.blur(); }));
    const get = path => path.split('.').reduce((o, k) => (o || {})[k], this._s);
    const commit = inp => {
      clearTimeout(inp._t);
      let v = inp.value;
      if (/^(date|time)$/.test(inp.type) && (!v || v === get(inp.dataset.path))) return;
      if (inp.type === 'number') {
        v = Number(String(inp.value).replace(',', '.'));
        // emptied or not a number: the value it had, never silently 0 (a price of 0 is typed as 0)
        if (inp.value === '' || !isFinite(v)) { inp.value = get(inp.dataset.path) ?? ''; return; }
      }
      if (inp.tagName === 'SELECT' && /^(year|month)$/.test(inp.dataset.path)) v = Number(v);
      this._setPath(inp.dataset.path, v);
      this._afterChange(inp.dataset.path);
    };
    root.querySelectorAll('[data-path]').forEach(inp => {
      if (!/^(date|time)$/.test(inp.type)) { inp.addEventListener('change', () => commit(inp)); return; }
      // a date is typed in parts, each a "change" of its own: taken when the field is left, or after a pause
      inp.addEventListener('change', () => { clearTimeout(inp._t); inp._t = setTimeout(() => { if (inp.isConnected) commit(inp); }, 1500); });
      inp.addEventListener('blur', () => commit(inp));
    });
    root.querySelector('[data-subject]')?.addEventListener('change', e => {
      const v = e.target.value;
      if (v.startsWith('car:')) Object.assign(this._s, { car: v.slice(4), tag: '' }); else Object.assign(this._s, { car: '', tag: v });
      this._afterChange('tag');
    });
    root.querySelectorAll('[data-bool]').forEach(inp => inp.addEventListener('change', () => { this._setPath(inp.dataset.bool, inp.checked); this._afterChange(inp.dataset.bool); }));
    root.querySelectorAll('[data-opt]').forEach(inp => inp.addEventListener('change', () => {
      const k = inp.dataset.opt, o = this._s.options;
      o[k] = inp.checked;
      // "summary only" and the details exclude each other: the last one ticked wins
      if (k === 'summary_only' && inp.checked) Object.assign(o, { quarters: false, graphs: false, times: false });
      if (k !== 'summary_only' && k !== 'price_calc' && inp.checked) o.summary_only = false;
      // the export is bound to the settings of the last computation: compute again, so it takes these options
      this._persist(); this._compute();
    }));
    root.querySelectorAll('[data-optsel]').forEach(sel => sel.addEventListener('change', () => {
      this._s.options[sel.dataset.optsel] = sel.value; this._persist(); this._compute();
    }));
    root.querySelectorAll('[data-incl]').forEach(inp => inp.addEventListener('change', () => {
      const id = inp.dataset.incl, ex = new Set(this._s.excluded);
      if (inp.checked) ex.delete(id); else ex.add(id);
      this._s.excluded = [...ex]; this._persist(); this._compute();
    }));
    root.querySelectorAll('[data-toggle]').forEach(b => b.addEventListener('click', () => {
      const id = b.dataset.toggle; if (this._open.has(id)) this._open.delete(id); else this._open.add(id); this._render();
    }));
    // the preview: the page behind it does not scroll along (the wheel over the PDF itself scrolls the PDF)
    const ov = root.querySelector('.overlay');
    if (ov) ov.addEventListener('wheel', e => e.preventDefault(), { passive: false });
    root.querySelectorAll('[data-act]').forEach(b => b.addEventListener(b.type === 'checkbox' ? 'change' : 'click', e => this._action(b.dataset.act, b, e)));
    const af = root.querySelector('[data-file="archive"]');
    if (af) af.addEventListener('change', () => this._importArchive(af.files[0]));
    root.querySelectorAll('[data-tagname]').forEach(inp => inp.addEventListener('change', () => {
      this._s.tagNames = Object.assign({}, this._s.tagNames, { [inp.dataset.tagname]: inp.value.trim() });
      if (!this._s.tagNames[inp.dataset.tagname]) delete this._s.tagNames[inp.dataset.tagname];
      this._persist(); this._compute();
    }));
    const lf = root.querySelector('[data-file="logo"]');
    if (lf) lf.addEventListener('change', () => this._uploadLogo(lf.files[0]));
  }
  _seedCustom() {
    const tz = this._cfg().tz, p = Engine.monthRange(this._s.year, this._s.month, tz);
    const a = Engine.localParts(p.from, tz), b = Engine.localParts(p.to - 1, tz);
    const d = x => `${x.y}-${String(x.mo).padStart(2, '0')}-${String(x.d).padStart(2, '0')}`;
    this._s.fromDate = d(a); this._s.toDate = d(b); this._s.fromTime = '00:00'; this._s.toTime = '00:00';
  }
  _setPath(path, v) {
    const ks = path.split('.'); let o = this._s;
    for (let i = 0; i < ks.length - 1; i++) o = o[ks[i]];
    o[ks[ks.length - 1]] = v;
  }
  _afterChange(path) {
    this._persist(); this._ack = false;
    if (/^(mode|year|month|fromDate|fromTime|toDate|toTime|tag|charger)$/.test(path)) { this._open.clear(); this._load(); return; }
    if (/^engine\.charging_states/.test(path)) { this._normalize(); }
    this._compute();
  }
  async _action(act, el) {
    const tz = this._cfg().tz, now = Engine.localParts(Date.now(), tz);
    switch (act) {
      case 'fold':
        this._openState = !this._isOpen;
        try { localStorage.setItem('homeems-evreport-open', this._openState ? '1' : '0'); } catch (e) { /* private mode */ }
        this._render();
        break;
      case 'refresh': this._load(true); break;
      case 'this-month': Object.assign(this._s, { mode: 'month', year: now.y, month: now.mo }); this._afterChange('month'); break;
      case 'last-month': Object.assign(this._s, { mode: 'month', year: now.mo === 1 ? now.y - 1 : now.y, month: now.mo === 1 ? 12 : now.mo - 1 }); this._afterChange('month'); break;
      case 'ack': this._ack = el.checked; this._render(); break;
      case 'pdf': this._download('pdf'); break;
      case 'xlsx': this._download('xlsx'); break;
      case 'preview': this._showPreview(); break;
      case 'close-preview': if (this._preview) URL.revokeObjectURL(this._preview); this._preview = null; this._render(); break;
      case 'export-archive': this._exportArchive(); break;
      case 'import-archive': if (this._s.archive) { this._s = this._beforeArchive || this._s; this._beforeArchive = null; this._s.archive = null; this._data = null; this._load(); } else this.shadowRoot.querySelector('[data-file="archive"]').click(); break;
      case 'logo-upload': this.shadowRoot.querySelector('[data-file="logo"]').click(); break;
      case 'logo-clear': this._logoLocal = ''; try { localStorage.removeItem(this._key + ':logo'); } catch (e) { /* ignore */ } this._render(); break;
    }
  }

  /* ---------------------------------------------------------- exports */
  // Everything here comes from the bound report `b` (and `estimate`, taken when the export was asked for).
  async _ctx(b, estimate) {
    const cfg = this._cfg(), st = b.settings, F = ReportOut.fmt({ tz: b.sel.tz, locale: b.locale });
    return {
      tz: b.sel.tz, locale: b.locale, lang: b.lang, currency: cfg.currency, version: CARD_VERSION,
      meter_certified: !!st.info.meter_certified,
      info: Object.assign({}, st.info, { period_label: b.periodLabel, report_number: b.reportNumber, generated: F.dt(Date.now()),
        // a report per car: the car, and its tags as the charging tag
        tag: b.sel.car ? (b.sel.entities.tags || []).map(t => t.name).join(', ') : b.tagLabel,
        vehicle: b.sel.car ? b.sel.carName : st.info.vehicle }),
      options: st.options, estimate,
      logo: await this._logo(),
      brand: st.info.charger_logo ? await this._logo(this._brandUrl(this._chargerBrand(b.entities))) : null,
      entities: b.entities,
      hash: b.hash, priceText: b.priceText,
      historyNote: b.data && b.data.historyNote,
    };
  }
  // The integration that measures the charging (go-e, Wallbox, ...): the platform of the meter entities, not
  // HomeEMS or a helper that only passes them on. Its logo comes from the Home Assistant brands server.
  _chargerBrand(entities) {
    const reg = (this._hass && this._hass.entities) || {}, skip = /^(homeems|template|utility_meter|integration|derivative|statistics|group|min_max|filter|sensor)$/;
    for (const id of [entities && entities.meter, entities && entities.energy, entities && entities.power, entities && entities.status]) {
      const p = id && reg[id] && reg[id].platform;
      if (p && !skip.test(p) && /^[a-z0-9_]+$/.test(p)) return p;
    }
    return '';
  }
  _brandUrl(domain) { return domain ? `https://brands.home-assistant.io/_/${domain}/logo.png` : ''; }
  async _logo(src) {
    if (src === undefined) src = this._logoLocal || this._s.info.logo;
    if (!src) return null;
    try {
      const img = await new Promise((res, rej) => { const i = new Image(); i.crossOrigin = 'anonymous'; i.onload = () => res(i); i.onerror = rej; i.src = src; });
      const scale = Math.min(1, 600 / img.naturalWidth);
      const c = document.createElement('canvas'); c.width = Math.round(img.naturalWidth * scale); c.height = Math.round(img.naturalHeight * scale);
      const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height);
      const b64 = c.toDataURL('image/jpeg', 0.92).split(',')[1];
      const bin = atob(b64), bytes = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      return { jpeg: bytes, w: c.width, h: c.height };
    } catch (e) { return null; }
  }
  // marked as an estimate (banner, status, file name): data issues the user did not accept, or an archive that
  // was changed after its export (that one always)
  _estimate(b) {
    const r = b ? b.report : this._report, d = b ? b.data : this._data;
    const issues = (r && r.quality === 'error') || !!(d && d.historyNote);
    const tampered = !!(this._s.archive && this._s.archive.integrity === false);
    return tampered || (issues && !this._ack);
  }
  async _build(kind, b, estimate) {
    const ctx = await this._ctx(b, estimate);
    return kind === 'pdf' ? ReportOut.pdf(b.report, ctx) : ReportOut.xlsx(b.report, ctx);
  }
  async _download(kind) {
    // taken now: a selection changed while the file is built does not change what is in it or its name
    const b = this._exportable(); if (!b) return;
    const estimate = this._estimate(b);
    try {
      const bytes = await this._build(kind, b, estimate);
      const type = kind === 'pdf' ? 'application/pdf' : 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
      saveBlob(new Blob([bytes], { type }), `${b.fileStem}${estimate ? '_ESTIMATE' : ''}.${kind}`);
    } catch (e) { this._error = this._L()('Export failed: ') + (e.message || e); this._render(); }
  }
  async _showPreview() {
    const b = this._exportable(); if (!b) return;
    let bytes;
    try { bytes = await this._build('pdf', b, this._estimate(b)); }
    catch (e) { this._error = this._L()('Export failed: ') + (e.message || e); this._render(); return; }
    if (this._preview) URL.revokeObjectURL(this._preview);
    this._preview = URL.createObjectURL(new Blob([bytes], { type: 'application/pdf' }));
    this._render();
  }
  _exportArchive() {
    const b = this._exportable(); if (!b) return;
    const d = b.data;
    const series = { energy: d.energy, power: d.power, status: d.status, price: d.price };
    if (d.plug) series.plug = d.plug;  // only when known, so older archives still check out
    if (d.meter) series.meter = d.meter;  // times the energy of a tag
    if (d.tagMeters) series.tag_meters = d.tagMeters;  // a report per car: each tag's own meter (its readings)
    const body = {
      format: 'mid-ev-charging-report-archive', format_version: 1, card_version: CARD_VERSION,
      created: new Date().toISOString(), tz: b.sel.tz,
      entities: b.entities, units: d.units,
      subject: { car: b.sel.carName, tag: b.sel.carName ? '' : b.tagLabel },  // whose energy it is
      window: d.window, period: b.sel.period, period_label: b.periodLabel,
      history_note: d.historyNote,
      settings: b.settings,
      totals: b.report && b.report.totals,
      series,
    };
    body.sha256 = Engine.sha256(JSON.stringify(series));
    saveBlob(new Blob([JSON.stringify(body)], { type: 'application/json' }), `${b.fileStem}_data.json`);
  }
  async _importArchive(file) {
    if (!file) return;
    try {
      const j = JSON.parse(await file.text());
      if (j.format !== 'mid-ev-charging-report-archive') throw new Error(this._L()('Not a charging report archive.'));
      const ok = Engine.sha256(JSON.stringify(j.series)) === j.sha256;
      if (!this._s.archive) this._beforeArchive = JSON.parse(JSON.stringify(this._s)); // back when the archive is closed
      Object.assign(this._s.tariff, j.settings.tariff); Object.assign(this._s.pc, j.settings.pc);
      Object.assign(this._s.engine, j.settings.engine); Object.assign(this._s.options, j.settings.options);
      Object.assign(this._s.info, j.settings.info);
      this._s.excluded = j.settings.excluded || [];
      const tz = j.tz || this._cfg().tz, a = Engine.localParts(j.period.from, tz), z = Engine.localParts(j.period.to, tz);
      const isMonth = (() => { const m = Engine.monthRange(a.y, a.mo, tz); return m.from === j.period.from && m.to === j.period.to; })();
      if (isMonth) Object.assign(this._s, { mode: 'month', year: a.y, month: a.mo });
      else {
        const end = z.h || z.mi ? z : Engine.localParts(j.period.to - 1, tz); // an end time of 00:00 is the end of that day
        const p2 = x => String(x).padStart(2, '0'), d = x => `${x.y}-${p2(x.mo)}-${p2(x.d)}`, t = x => `${p2(x.h)}:${p2(x.mi)}`;
        Object.assign(this._s, { mode: 'custom', fromDate: d(a), fromTime: t(a), toDate: d(end), toTime: t(z) });
      }
      // whose energy it is, never what is chosen on the live card; older archives name only the meters
      const ent = j.entities || {}, who = j.subject || { car: '', tag: ent.tags ? ent.tags.map(t => t.name).join(', ') : (this._tags().find(t => t.entity === ent.energy) || {}).name || '' };
      this._s.archive = { name: file.name, entities: j.entities, integrity: ok };
      this._seq = (this._seq || 0) + 1; this._loading = null;   // a load still running for the live data is void now
      this._data = { sel: Object.assign(this._selection(), { entities: ent, period: j.period, tz, car: who.car, carName: who.car, tag: '', tagName: who.tag }), energy: j.series.energy, meter: j.series.meter || null, power: j.series.power, status: j.series.status, plug: j.series.plug || null, tagMeters: j.series.tag_meters || null, price: j.series.price, window: j.window, units: j.units, historyNote: j.history_note };
      this._entityMsgs = ok ? [] : [this._L()('Archive integrity check FAILED: the data was modified after export. Reports from this archive are marked as estimate.')];
      if (!ok) this._data.historyNote = (this._data.historyNote ? this._data.historyNote + ' ' : '') + I18n.make(this._reportLang())('Archive integrity check failed.');
      this._error = null;
      this._compute();
    } catch (e) { this._error = this._L()('Import failed: ') + (e.message || e); this._render(); }
  }
  async _uploadLogo(file) {
    if (!file) return;
    if (file.size > 400000) { this._error = this._L()('Logo too large (max 400 kB).'); this._render(); return; }
    const url = await new Promise(res => { const r = new FileReader(); r.onload = () => res(r.result); r.readAsDataURL(file); });
    this._logoLocal = url; try { localStorage.setItem(this._key + ':logo', url); } catch (e) { /* ignore */ }
    this._render();
  }
}

function deepMerge(a, b) {
  const out = Array.isArray(a) ? a.slice() : Object.assign({}, a);
  for (const k of Object.keys(b || {})) {
    if (b[k] && typeof b[k] === 'object' && !Array.isArray(b[k]) && a[k] && typeof a[k] === 'object') out[k] = deepMerge(a[k], b[k]);
    else if (b[k] !== undefined) out[k] = b[k];
  }
  return out;
}
function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a'); a.href = url; a.download = name; a.rel = 'noopener';
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

const STYLE = `
:host{--mev-accent:var(--primary-color,#03a9f4);--mev-ok:var(--success-color,#2e7d32);--mev-warn:var(--warning-color,#f59e0b);--mev-err:var(--error-color,#db4437);--mev-soft:var(--secondary-background-color,rgba(127,127,127,.08));--mev-line:var(--divider-color,rgba(127,127,127,.2));--mev-text:var(--primary-text-color);--mev-mute:var(--secondary-text-color)}
:host{display:block}
ha-card{display:block;container-type:inline-size;padding:0;overflow:hidden;color:var(--mev-text)}
.pad{padding:16px}
button{font:inherit;color:inherit;cursor:pointer}
.hidden{display:none}
.head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;padding:16px 16px 8px}
.fold{display:flex;align-items:center;gap:10px;padding:12px 16px}
.ftitle{flex:1;display:flex;align-items:center;gap:8px;border:0;background:none;padding:4px 0;text-align:left;min-width:0;color:var(--primary-text-color)}
.ft{font-size:1.05em;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.head .ftitle{flex:none}
.fic{display:flex;color:var(--primary-color)} .fic svg{width:20px;height:20px;fill:currentColor}
.fchev{display:flex;color:var(--secondary-text-color);transition:transform .2s} .fchev svg{width:20px;height:20px;fill:currentColor} .fchev.up{transform:rotate(90deg)}
.fsum{border:0;background:var(--secondary-background-color,rgba(127,127,127,.12));color:var(--secondary-text-color);border-radius:999px;padding:4px 12px;font-size:.88em;
  max-width:60%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
@media (prefers-reduced-motion:reduce){.fchev{transition:none}}
.title{font-size:20px;font-weight:500;line-height:1.3}
.sub{font-size:12px;color:var(--mev-mute);margin-top:4px;word-break:break-all}
.chip{display:inline-block;padding:1px 8px;border-radius:10px;font-size:11px;font-weight:600;margin-right:6px}
.chip.live{background:color-mix(in srgb,var(--mev-ok) 15%,transparent);color:var(--mev-ok)}
.chip.arch{background:color-mix(in srgb,var(--mev-warn) 18%,transparent);color:var(--mev-warn)}
.headbtns{display:flex;gap:2px;flex-shrink:0}
.icon{background:none;border:0;width:36px;height:36px;border-radius:50%;display:grid;place-items:center;color:var(--mev-mute)}
.icon:hover{background:var(--mev-soft);color:var(--mev-text)}
.icon svg,.pri svg{width:20px;height:20px;fill:currentColor}
.loading{padding:4px 16px 8px}
.progress{height:4px;border-radius:2px;background:var(--mev-soft);overflow:hidden}
.progress>i{display:block;height:100%;background:var(--mev-accent);transition:width .2s}
.progress-label{font-size:12px;color:var(--mev-mute);margin-top:4px}
.banner{margin:4px 16px 8px;padding:10px 12px;border-radius:8px;font-size:13px}
.banner.error{background:color-mix(in srgb,var(--mev-err) 12%,transparent);color:var(--mev-err)}
.banner.warn{background:color-mix(in srgb,var(--mev-warn) 14%,transparent)}
.tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;padding:8px 16px 12px}
.tile{background:var(--mev-soft);border-radius:12px;padding:12px 14px;min-width:0}
.tile span{display:block;font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--mev-mute)}
.tile b{display:block;font-size:22px;font-weight:600;margin-top:6px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-variant-numeric:tabular-nums}
.tile b small{font-size:12px;font-weight:400;color:var(--mev-mute)}
.panel{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;padding:0 16px 12px}
.group{border:1px solid var(--mev-line);border-radius:12px;padding:12px;min-width:0}
details.group>summary{cursor:pointer;list-style:none}
details.group>summary::-webkit-details-marker{display:none}
details.group>summary::after{content:'＋';float:right;color:var(--mev-mute)}
details.group[open]>summary::after{content:'－'}
.gtitle{font-size:13px;font-weight:600;margin-bottom:10px}
details.group:not([open]) .gtitle{margin-bottom:0}
.seg{display:flex;background:var(--mev-soft);border-radius:10px;padding:3px;gap:3px;margin-bottom:10px}
.seg button{flex:1;border:0;background:none;padding:7px 8px;border-radius:8px;font-size:13px;color:var(--mev-mute)}
.seg button.on{background:var(--card-background-color,#fff);color:var(--mev-text);box-shadow:0 1px 3px rgba(0,0,0,.15);font-weight:600}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:8px 10px}
.fld{display:block;min-width:0}
.fld>span{display:block;font-size:11px;color:var(--mev-mute);margin-bottom:3px}
.inp{display:flex;align-items:center;border:1px solid var(--mev-line);border-radius:8px;background:var(--card-background-color,transparent);padding:0 8px}
.inp:focus-within{border-color:var(--mev-accent)}
.inp input,.inp select{flex:1;min-width:0;border:0;background:none;color:inherit;font:inherit;font-size:14px;padding:7px 0;outline:none}
.inp select option{color:#000}
.inp em{font-style:normal;font-size:12px;color:var(--mev-mute);padding-left:6px;white-space:nowrap}
.quick{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px;align-items:center}
.quick button{border:1px solid var(--mev-line);background:none;border-radius:16px;padding:5px 12px;font-size:12px}
.quick button:hover{border-color:var(--mev-accent);color:var(--mev-accent)}
.hint{font-size:12px;color:var(--mev-mute);margin-top:8px;line-height:1.4}
.opts{display:grid;grid-template-columns:1fr 1fr;gap:6px 10px}
.opts+.grid2{margin-top:12px}
.chk{display:flex;gap:8px;align-items:flex-start;font-size:13px;cursor:pointer;line-height:1.35}
.chk input{margin:2px 0 0;accent-color:var(--mev-accent);width:16px;height:16px;flex-shrink:0}
.quality{margin:0 16px 12px;border-radius:12px;padding:10px 14px;font-size:13px}
.quality.warn{background:color-mix(in srgb,var(--mev-warn) 12%,transparent)}
.quality.error{background:color-mix(in srgb,var(--mev-err) 10%,transparent)}
.qhead{display:flex;justify-content:space-between;gap:8px}
.quality.error .qhead b{color:var(--mev-err)}
.qhead span{color:var(--mev-mute);font-size:12px}
.quality ul{margin:6px 0 0;padding-left:18px}
.quality li{margin:2px 0}
.sessions{padding:0 16px 8px}
.shead,.rowmain,.srow-total{display:grid;grid-template-columns:minmax(0,1.6fr) 1fr 1fr 1fr 44px;align-items:center;gap:8px}
.shead{grid-template-columns:28px minmax(0,1.6fr) 1fr 1fr 1fr 44px;font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--mev-mute);padding:6px 0;border-bottom:1px solid var(--mev-line)}
.srow-total{grid-template-columns:28px minmax(0,1.6fr) 1fr 1fr 1fr 44px;padding:10px 0;font-weight:600;border-top:2px solid var(--mev-line)}
.row{display:grid;grid-template-columns:28px 1fr;border-bottom:1px solid var(--mev-line)}
.row.excl .rowmain{opacity:.45;text-decoration:line-through}
.cb{display:grid;place-items:center}
.cb input{accent-color:var(--mev-accent);width:16px;height:16px}
.rowmain{border:0;background:none;text-align:left;padding:9px 0;font-size:14px;font-variant-numeric:tabular-nums}
.rowmain:hover{background:var(--mev-soft)}
.c-date small{display:block;font-size:11px;color:var(--mev-mute)}
.c-num{text-align:right}
.strong{font-weight:600}
.c-flag{display:flex;align-items:center;justify-content:flex-end;gap:4px}
.chev{width:20px;height:20px;fill:var(--mev-mute);transition:transform .15s}
.row.open .chev{transform:rotate(180deg)}
.dot{width:8px;height:8px;border-radius:50%;display:inline-block}
.dot.warn{background:var(--mev-warn)}.dot.err{background:var(--mev-err)}
.bad{color:var(--mev-err)}
.chk img.brand{height:18px;max-width:90px;object-fit:contain;margin-left:8px;vertical-align:middle;background:#fff;border-radius:3px;padding:2px 4px}
.detail{grid-column:1/-1;padding:4px 0 14px 28px}
.kv{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px;margin-bottom:8px}
.kv span{display:block;font-size:11px;color:var(--mev-mute)}
.kv b{font-size:13px;font-weight:500;font-variant-numeric:tabular-nums}
.flags{margin:4px 0 8px;padding-left:18px;font-size:12px}
.flags li.error{color:var(--mev-err)}.flags li.warning{color:var(--mev-warn)}.flags li.info{color:var(--mev-mute)}
.sc{display:grid;grid-template-columns:auto minmax(0,1fr) auto;grid-template-rows:150px auto;column-gap:8px;margin-top:6px}
.mini-sc{grid-template-rows:100px auto}
.sc-y{display:flex;flex-direction:column;justify-content:space-between;font-size:10.5px;color:var(--mev-mute);font-variant-numeric:tabular-nums;padding:2px 0}
.sc-y.l{text-align:right}.sc-y .p{color:var(--mev-warn)}
.sc-plot{position:relative;border-bottom:1px solid var(--mev-line);
  background:repeating-linear-gradient(to top,transparent 0,transparent calc(25% - 1px),var(--mev-line) calc(25% - 1px),var(--mev-line) 25%)}
.sc-bars{position:absolute;inset:0;display:flex;align-items:flex-end}
.sc-bars .col{flex:1;min-width:0;height:100%;display:flex;align-items:flex-end;justify-content:center}
.sc-bars i{display:block;width:min(64%,34px);min-height:1px;background:var(--mev-accent);border-radius:4px 4px 1px 1px}
.sc-bars i.ip{background:color-mix(in srgb,var(--mev-accent) 45%,transparent)}
.sc-lines{position:absolute;inset:0;width:100%;height:100%;overflow:visible;pointer-events:none}
.sc-lines .pr{fill:none;stroke:var(--mev-warn);stroke-width:2;stroke-linejoin:round;vector-effect:non-scaling-stroke}
.sc-lines .pw{fill:none;stroke:var(--mev-mute);stroke-width:1;stroke-dasharray:3 3;vector-effect:non-scaling-stroke}
.sc-x{grid-column:2;display:flex;font-size:10.5px;color:var(--mev-mute);font-variant-numeric:tabular-nums;padding-top:4px}
.sc-x span{flex:1;min-width:0;text-align:center;white-space:nowrap;overflow:visible}
.axis{stroke:var(--mev-line)}
.legend,.minilabel{font-size:11px;color:var(--mev-mute);display:flex;gap:6px;align-items:center;margin-top:2px}
.legend i{width:10px;height:10px;border-radius:2px;display:inline-block;margin-left:8px}
.lb{background:var(--mev-accent)}.lp{background:var(--mev-warn)}.lw{background:var(--mev-mute)}
.mini{margin-top:10px}
.qtable{margin-top:8px;font-size:12px;font-variant-numeric:tabular-nums;max-height:320px;overflow:auto;border:1px solid var(--mev-line);border-radius:8px}
.qtable>div{display:grid;grid-template-columns:1.3fr 1fr 1fr 1fr 1fr;gap:6px;padding:4px 8px}
.qtable>div:nth-child(even){background:var(--mev-soft)}
.qtable span:not(:first-child){text-align:right}
.qh{font-weight:600;position:sticky;top:0;background:var(--card-background-color,#fff)}
.empty{padding:24px 0;text-align:center;color:var(--mev-mute);font-size:14px}
.actions{padding:8px 16px 16px;border-top:1px solid var(--mev-line);margin-top:4px}
.ack{margin:6px 0 10px;padding:8px 10px;border-radius:8px;background:color-mix(in srgb,var(--mev-err) 8%,transparent)}
.btns{display:flex;gap:10px;justify-content:flex-end;flex-wrap:wrap}
.btns button{display:inline-flex;align-items:center;gap:6px;border-radius:10px;padding:10px 18px;font-size:14px;font-weight:600}
.pri{background:var(--mev-accent);color:var(--text-primary-color,#fff)!important;border:0}
.sec{background:none;border:1px solid var(--mev-line)}
.btns button:disabled{opacity:.4;cursor:not-allowed}
.foot{font-size:11px;color:var(--mev-mute);margin-top:10px;text-align:right}
.overlay{position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:10;display:grid;place-items:center;padding:16px;overscroll-behavior:contain}
.sheetbtns{display:flex;align-items:center;gap:8px}.sheetbtns .lnk{font-size:13px;color:var(--mev-accent);text-decoration:none}
.sheet{background:var(--card-background-color,#fff);border-radius:12px;width:min(900px,100%);height:min(92vh,1100px);display:flex;flex-direction:column;overflow:hidden}
.sheethead{display:flex;justify-content:space-between;align-items:center;padding:6px 8px 6px 16px;border-bottom:1px solid var(--mev-line)}
.sheet iframe{flex:1;border:0;width:100%;background:#525659}
/* layout follows the card width (resizable in sections view), not the screen */
@container (max-width:760px){
  .tiles{grid-template-columns:1fr 1fr}
  .panel{grid-template-columns:1fr}
  .tile b{font-size:18px}
}
@container (max-width:420px){
  .grid2,.opts{grid-template-columns:1fr}
  .shead,.srow-total{grid-template-columns:24px minmax(0,1.3fr) 1fr 1fr 26px}
  .rowmain{grid-template-columns:minmax(0,1.3fr) 1fr 1fr 26px}
  .shead>span:nth-child(4),.srow-total>span:nth-child(4),.rowmain>span:nth-child(3){display:none}
  .detail{padding-left:0}
  .btns button{flex:1;justify-content:center;padding:10px 8px}
}
`;

/* ------------------------------------------------------------ visual editor
 * Uses Home Assistant's own <ha-form> with entity selectors. The form is flat;
 * values are mapped to/from config.entities.* and config.settings.*.        */
const EDITOR_SOURCES = [
  { name: 'charger', label: 'Charger', selector: { entity: { integration: 'homeems', domain: 'sensor' } },
    helper: 'The HomeEMS charger this report is for (its charging current setpoint sensor): its energy, power and status meters are used. Needed with more than one charger.' },
  { name: 'energy', label: 'Energy meter (kWh, cumulative)', selector: { entity: { domain: 'sensor', device_class: 'energy' } },
    helper: 'Total energy meter of the charger (cumulative kWh). Overrides the charger\'s own meter.' },
  { name: 'price', label: 'Electricity price', selector: { entity: { domain: 'sensor' } },
    helper: 'Price sensor (e.g. the HomeEMS import price), only used for the Variable and Fixed+ tariffs. Units: EUR/kWh, ct/kWh or EUR/MWh.' },
  { name: 'price_unit', label: 'Price unit (when the sensor has none or a wrong one)', selector: { select: { mode: 'dropdown', options: [
    { value: '', label: 'From the sensor' }, { value: 'EUR/kWh', label: 'EUR/kWh' }, { value: 'ct/kWh', label: 'ct/kWh' }, { value: 'EUR/MWh', label: 'EUR/MWh' }] } } },
  { name: 'power', label: 'Charging power (W) — optional', selector: { entity: { domain: 'sensor', device_class: 'power' } },
    helper: 'Improves session detection and gap interpolation.' },
  { name: 'status', label: 'Charging status — optional', selector: { entity: { domain: ['sensor', 'binary_sensor'] } },
    helper: 'Car / charging state, used when no power sensor is set.' },
];
const EDITOR_SCHEMA = [
  { name: 'title', label: 'Title', selector: { text: {} } },
  { name: 'sources', type: 'expandable', flatten: true, expanded: true, title: 'Data sources', icon: 'mdi:database', schema: EDITOR_SOURCES },
  { name: 'tariff', type: 'expandable', flatten: true, title: 'Default tariff', icon: 'mdi:currency-eur', schema: [
    { name: 'default_tariff', label: 'Tariff model', selector: { select: { mode: 'dropdown', options: [
      { value: 'variable', label: 'Variable' }, { value: 'fixed', label: 'Fixed' }, { value: 'fixed_plus', label: 'Fixed+' }] } } },
    { name: 'fixed_price', label: 'Fixed price (€/kWh)', selector: { number: { min: 0, max: 5, step: 0.001, mode: 'box' } } },
    { name: 'meter_certified', label: 'Energy meter is MID-certified', selector: { boolean: {} } },
  ] },
];
const ENTITY_KEYS = ['energy', 'price', 'power', 'status'];
const SETTING_KEYS = ['default_tariff', 'fixed_price', 'meter_certified', 'price_unit'];

async function ensureHaForm() {
  if (customElements.get('ha-form') && customElements.get('ha-selector')) return;
  // ha-form is lazy-loaded by the frontend; loading a built-in card editor pulls it in.
  try {
    const helpers = await window.loadCardHelpers();
    const c = await helpers.createCardElement({ type: 'entities', entities: [] });
    if (c && c.constructor.getConfigElement) await c.constructor.getConfigElement();
  } catch (e) { /* fall through: wait for definition */ }
  await Promise.race([customElements.whenDefined('ha-form'), new Promise(r => setTimeout(r, 5000))]);
}

class MidEvChargingReportCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = JSON.parse(JSON.stringify(config || {}));
    this._update();
  }
  set hass(h) { this._hass = h; this._update(); }

  _data() {
    const c = this._config, e = c.entities || {}, s = c.settings || {}, d = { title: c.title || '' };
    if (c.charger) d.charger = c.charger;
    for (const k of ENTITY_KEYS) if (e[k]) d[k] = e[k];
    for (const k of SETTING_KEYS) if (s[k] !== undefined) d[k] = s[k];
    return d;
  }
  async _update() {
    if (!this._hass || !this._config) return;
    if (!this._form) {
      if (this._building) return;
      this._building = true;
      await ensureHaForm();
      const f = document.createElement('ha-form');
      const L = () => I18n.make(I18n.lang((this._hass.locale && this._hass.locale.language) || this._hass.language));
      f.computeLabel = s => L()(s.label || s.title || s.name);
      f.computeHelper = s => {
        if (!ENTITY_KEYS.includes(s.name)) return s.helper ? L()(s.helper) : '';
        const auto = MidEvChargingReportCard.resolveSources(this._hass, { charger: this._config.charger }, '').entities[s.name];
        const e = this._config.entities || {};
        return (s.helper ? L()(s.helper) : '') + (!e[s.name] && auto ? ' ' + L()('Empty = automatic ({a}).', { a: auto }) : '');
      };
      f.addEventListener('value-changed', ev => this._changed(ev.detail.value));
      this.appendChild(f);
      this._form = f;
      this._building = false;
    }
    this._form.hass = this._hass;
    // titles of the sections and the options of the selects in the language of Home Assistant
    const L = I18n.make(I18n.lang((this._hass.locale && this._hass.locale.language) || this._hass.language));
    const tr = sc => sc.map(x => Object.assign({}, x, x.title ? { title: L(x.title) } : {}, x.schema ? { schema: tr(x.schema) } : {},
      x.selector && x.selector.select ? { selector: { select: Object.assign({}, x.selector.select, { options: x.selector.select.options.map(o => ({ value: o.value, label: L(o.label) })) }) } } : {}));
    this._form.schema = tr(EDITOR_SCHEMA);
    this._form.data = this._data();
  }
  _changed(v) {
    const c = JSON.parse(JSON.stringify(this._config));
    if (v.title) c.title = v.title; else delete c.title;
    if (v.charger) c.charger = v.charger; else delete c.charger;
    c.entities = Object.assign({}, c.entities);
    for (const k of ENTITY_KEYS) { if (v[k]) c.entities[k] = v[k]; else delete c.entities[k]; }
    c.settings = Object.assign({}, c.settings);
    for (const k of SETTING_KEYS) { if (v[k] !== undefined && v[k] !== '') c.settings[k] = v[k]; else delete c.settings[k]; }
    this._config = c;
    this._form.data = this._data();
    this.dispatchEvent(new CustomEvent('config-changed', { detail: { config: c }, bubbles: true, composed: true }));
  }
}

if (typeof customElements !== 'undefined' && !customElements.get('homeems-ev-report-card-editor')) {
  customElements.define('homeems-ev-report-card-editor', MidEvChargingReportCardEditor);
}

if (typeof customElements !== 'undefined' && !customElements.get('homeems-ev-report-card')) {
  customElements.define('homeems-ev-report-card', MidEvChargingReportCard);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: 'homeems-ev-report-card', name: 'HomeEMS EV Charging Report', description: 'EV charging reimbursement reports (PDF/Excel) from Home Assistant history.', preview: false });
  console.info(`%c HOMEEMS-EV-REPORT %c v${CARD_VERSION} `, 'background:#0F3D57;color:#fff;font-weight:600', 'background:#0E7C86;color:#fff');
}

})();
