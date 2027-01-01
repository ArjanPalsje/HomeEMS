/*!
 * homeems-settings — part of the HomeEMS integration for Home Assistant
 * The settings of HomeEMS in its own app: the same forms as Settings › Devices & services › HomeEMS (the
 * integration's own options and its devices), run through Home Assistant's own flows and drawn with its own
 * form fields, so every check, entity picker and translation is the integration's. One tab per part.
 * Opened from the gear in the HomeEMS panel; needs an administrator (Home Assistant's rule for settings).
 */
(() => {
'use strict';

const TEXT = {
  en: {
    devices: 'Devices', add: 'Add', add_t: 'Add a device', add_hint: 'Choose what to add. You can change everything later.',
    save: 'Save', next: 'Next', reset: 'Undo changes', del: 'Remove', del_q: 'Remove {n}? Its settings are removed too; this cannot be undone.',
    saved: 'Saved. HomeEMS goes on with the new settings.', added: 'Added.', removed: 'Removed.', loading: 'Loading…',
    err: 'Something went wrong: {e}', leave_q: 'Your changes are not saved. Go on without saving?', admin: 'Only an administrator can change the settings.',
    refused: 'Not saved yet: look at the marked fields.', refused_empty: 'Fill this in.', refused_range: 'Fill in a value of {r}.',
    nohub: 'HomeEMS was not found.', again: 'Open again', aborted: 'Stopped: {r}',
    t_battery: 'Home battery', t_ev_charger: 'EV charger', t_vehicle: 'Car', t_appliance: 'Device', t_solar: 'Solar panels', t_profile: 'Profile',
    order: 'Solar surplus order', order_hint: 'Who gets the solar surplus first. Drag to change the order (or use the arrows): the top one takes what it can use, what is left goes to the next. Devices show here once "Use solar surplus" is on. Who goes first on a full grid connection is set apart, under "Full connection order".',
    gorder: 'Full connection order', gorder_hint: 'Who gets the room of the grid connection first when it is full: the home battery charging from the grid, or a car. Drag to change the order (or use the arrows). A car above the home battery charges first and the battery gets what is left; below it, the other way round. In the fast mode a car always comes first. The grid connection settings hold a switch that lets the battery wait when a car would miss its charging goal.',
    gorder_none: 'Add a home battery and an EV charger to set this order.', gorder_auto: 'Not set: this follows the solar surplus order (the home battery above every car there: the battery first here).',
    order_default: 'Back to the default', order_none: 'Nothing uses the solar surplus yet: a home battery, an EV charger, or a device with "Use solar surplus" on.',
    order_auto: 'Default order: cars with solar priority, the home battery, the other cars, then the devices.', order_saved: 'Saved. The new order counts right away.',
    ex_name: 'Detailed setup', ex_card: 'For who wants to know and tune everything: each device apart, every field with its default and range, the measurements, the control and an overview of what you changed.',
    ex_welcome: 'Setting up HomeEMS in every detail', ex_welcome_d: 'In {n} steps you go through every setting, device by device. Under each field stand its default, the range and the name it has in HomeEMS. Nothing changes until you save a step, and you can stop and go on later.',
    ex_dev_d: 'All settings of this device, with every part opened.', ex_test: 'Measure: {n}', ex_test_d: 'Measure instead of guess: how fast it reacts, and for a battery its efficiency and capacity too. What comes out can be taken over in the settings. A test really switches the device, only when you start it.',
    ex_control: 'Control and planning', ex_control_d: 'How often and how strongly HomeEMS controls the battery (Kp, Ki, fastest change) and how fine it plans. HomeEMS tunes itself around these values where it can.',
    ex_tuning: 'Fine-tuning', ex_tuning_d: 'How long HomeEMS averages and waits, and what it tolerates. These stand nowhere else.',
    ex_changed: 'What differs from the defaults', ex_changed_d: 'Everything you set differently. Press one to go to it.', ex_same: 'Everything is at its default.', ex_dflt: 'All back to default',
    ex_def: 'Default: {v}', ex_go: 'Set every detail', ex_more: 'Rather set everything yourself?', a_tuning: 'Averaging, waiting times and limits inside the control',
    gd_name: 'Step-by-step setup', gd_card: 'HomeEMS goes through everything with you: your connection, meters, contract, devices and wishes. You can stop and go on later.', gd_begin: 'Start', gd_go: 'Go on', gd_again: 'Go through it again',
    gd_n: 'Step {a} of {b}', gd_back: 'Back', gd_skip: 'Skip', gd_next: 'Next', gd_savenext: 'Save and go on', gd_stop: 'Stop for now', gd_all: 'All steps', gd_yes: 'Yes, add', gd_more: 'Add another', gd_no: 'No, next', gd_have: 'Set up already. Press one to look at it or change it.', gd_ready: 'done', gd_skipped: 'skipped', gd_open: 'not done yet', gd_busy: 'HomeEMS is taking over the settings…',
    gd_welcome: 'Setting up HomeEMS together', gd_welcome_d: 'In about {n} steps you go through everything. Each step says what it is for, and what is already filled in is kept. A step that does not apply to you can be skipped, and everything can be changed later. Have your contract and the size of your main fuse at hand; the devices must already be in Home Assistant.',
    gd_grid: 'Your grid connection', gd_grid_d: 'HomeEMS never plans more than your connection can take. The number of phases and the main fuse are on the meter cupboard or in your contract, for example 3 x 25 A.',
    gd_meters: 'Your meters', gd_meters_d: 'The meter of the grid connection is what HomeEMS steers by. Choose the sensor of your smart meter with the power now. Meters per phase are optional, but make guarding the connection more precise.',
    gd_tariff: 'Your energy contract', gd_tariff_d: 'With the prices HomeEMS chooses the cheapest moments. Choose the kind of contract first; the next page asks for the details.',
    gd_solar: 'Do you have solar panels?', gd_solar_d: 'With the sensor of the inverter HomeEMS sees what the panels give, and with one or more solar forecasts it plans ahead for the sun.',
    gd_battery: 'Do you have a home battery?', gd_battery_d: 'HomeEMS then charges and discharges it at the best moments. You need its state of charge and the number (or script) that sets its power.',
    gd_ev_charger: 'Do you have an EV charger?', gd_ev_charger_d: 'HomeEMS then charges the car in cheap or sunny hours and has it ready in time, within your connection.',
    gd_vehicle: 'Do you want to add your car?', gd_vehicle_d: 'With several cars on one charger, or a car with its own sensors, each car gets its own battery, target and limits. With one car this can also be set with the charger.',
    gd_appliance: 'Are there other devices to plan or measure?', gd_appliance_d: 'For example a washing machine, dishwasher, heat pump, air conditioning, boiler or freezer. Add them one by one.',
    gd_forecast: 'The expected use of your house', gd_forecast_d: 'HomeEMS learns from the past what your house uses per hour. The choice made here is right for most homes.',
    gd_planning: 'How HomeEMS plans', gd_planning_d: 'How much is kept in reserve, and whether the weather, a monthly peak or CO₂ counts too. The defaults are a good start.',
    gd_order: 'Who gets the sun first?', gd_order_d: '', gd_gorder: 'Who goes first when the connection is full?', gd_gorder_d: '',
    gd_smart: 'Which smart functions do you want?', gd_smart_d: 'Turn on what you like; each works on its own. A switch is saved at once.',
    gd_notify: 'Messages', gd_notify_d: 'Choose who gets a message on their phone, and about what.',
    gd_profile: 'Do you want profiles?', gd_profile_d: 'A profile changes several settings at once, for example when you are on holiday or have guests. You can also do this later.',
    gd_display: 'What the dashboard shows', gd_display_d: 'The kind of house in the picture, the weather and the roller shutters.',
    gd_control: 'Control (advanced)', gd_control_d: 'How fast and how strongly HomeEMS controls. The defaults suit nearly every home: you can skip this step.',
    gd_done: 'All set', gd_done_d: 'HomeEMS works with these settings from now on. Check below whether the values are right; press a step to change it.', gd_live: 'What HomeEMS measures now', gd_live_n: 'A value that is not right? Then go back to that step. A minus for the grid means you are exporting now.',
    gd_l_grid: 'Grid', gd_l_solar: 'Solar', gd_l_battery: 'Home battery', gd_l_price: 'Price per kWh', gd_l_plan: 'Plan', gd_l_ok: 'made', gd_l_wait: 'not yet', gd_l_none: 'no value', gd_close: 'Finish', gd_tests: 'Tip: under a device you find "Measure and test", to measure how fast it reacts.',
home: 'Overview', smart: 'Smart functions', smart_d: 'Everything here works on its own and can be turned on and off separately. Press a name for its settings.', all: 'All settings', as_charger: 'as the charger', on: 'On', off: 'Off',
    g_house: 'House and connection', g_plan: 'Planning', g_msg: 'Messages', g_adv: 'Display and advanced', settings_t: 'Settings', tests: 'Measure and test', tests_w: 'reaction test, battery efficiency, capacity',
    tests_d: 'Measure how this device behaves. HomeEMS uses the result in the plan and the control.', find: 'Search all settings', f_none: 'Nothing found for “{q}”.', f_new: 'With a new device: {t}', choose: 'Choose “{f}” and save: then it is on.', f_hidden: '“{f}” does not apply to the choices made here now, so it is not shown.',
    a_grid: 'Phases, main fuse and the most you may use', a_meters: 'The meters HomeEMS steers by', a_tariff_type: 'Contract, prices, export and net metering', a_gorder: 'Who goes first when the connection is full', a_order: 'Who gets the solar surplus first',
    a_forecast: 'Where the expected use comes from', a_planning: 'Reserve, weather, monthly peak and CO₂', a_notify: 'Who gets messages, week report, standby use, looking back', a_control: 'How fast and how strongly it controls', a_display: 'What the dashboard shows', a_add: 'Battery, charger, car, solar panels, device or profile',
    f_reserve: 'Learning evening reserve', f_reserve_d: 'Keeps enough in the battery for evenings that turn out busier than expected, learned from your own use.', f_reserve_n: 'Needs a home battery.',
    f_weather: 'Use follows the weather', f_weather_d: 'Expects more use on cold or hot days. Counts only when the forecast demonstrably improves.', f_peak: 'Guard the monthly peak', f_peak_d: 'Keeps the highest quarter of the month low, for a capacity tariff as in Belgium.',
    f_co2: 'Plan on CO₂', f_co2_d: 'Prefers clean hours, next to the price.', f_buttons: 'Buttons in messages', f_buttons_d: 'Charge now, not until tomorrow or skip an appointment, from your phone.', f_buttons_n: 'Needs an EV charger.',
    f_week: 'Week report', f_week_d: 'Use, costs, savings and at most one tip, once a week.', f_standby: 'Watch standby use', f_standby_d: 'Tells when your house uses more at night or a device uses more than normal.',
    f_tech: 'Technical log', f_tech_d: 'Writes everything it measures, decides and sends to a file per day, to find out afterwards what happened.',
    log_h: 'Technical log: files', log_d: 'One file per day. The top of each file explains what is in it.', log_dl: 'Download', log_today: 'today, so far', log_none: 'No files yet.', log_e: 'The download failed: {e}',
    f_why: 'Why does it do this?', f_why_d: 'Keeps every decision with its reason for a week, under History.', f_back: 'Look back', f_back_d: 'Works out what another contract or battery would have saved, under History.',
    f_hard_limit: 'Hard charge limit', f_hard_limit_d: 'Never charges above it, whatever the price. Set per car or charger.', f_hard_limit_n: 'Needs an EV charger.', f_thermal: 'Learn the thermal behaviour', f_thermal_d: 'Heats ahead in cheap hours for as long as the warmth stays. Set per room or boiler.', f_thermal_n: 'Needs a heating, air conditioning or hot water device.',
    up: 'Up', down: 'Down', drag: 'Drag to move', k_heating: 'Heating', k_cooling: 'Air conditioning', k_hot_water: 'Hot water', k_switched: 'Switched device',
  },
  nl: {
    devices: 'Apparaten', add: 'Toevoegen', add_t: 'Een apparaat toevoegen', add_hint: 'Kies wat je wilt toevoegen. Alles is later nog aan te passen.',
    save: 'Opslaan', next: 'Volgende', reset: 'Wijzigingen ongedaan maken', del: 'Verwijderen', del_q: '{n} verwijderen? De instellingen ervan gaan ook weg; dit kan niet ongedaan worden gemaakt.',
    saved: 'Opgeslagen. HomeEMS gaat verder met de nieuwe instellingen.', added: 'Toegevoegd.', removed: 'Verwijderd.', loading: 'Laden…',
    err: 'Er ging iets mis: {e}', leave_q: 'Je wijzigingen zijn niet opgeslagen. Doorgaan zonder op te slaan?', admin: 'Alleen een beheerder kan de instellingen wijzigen.',
    refused: 'Nog niet opgeslagen: kijk naar de gemarkeerde velden.', refused_empty: 'Vul dit in.', refused_range: 'Vul een waarde in van {r}.',
    nohub: 'HomeEMS is niet gevonden.', again: 'Opnieuw openen', aborted: 'Gestopt: {r}',
    t_battery: 'Thuisbatterij', t_ev_charger: 'Laadpaal', t_vehicle: 'Auto', t_appliance: 'Apparaat', t_solar: 'Zonnepanelen', t_profile: 'Profiel',
    order: 'Volgorde zonne-overschot', order_hint: 'Wie het zonne-overschot het eerst krijgt. Sleep om de volgorde te wijzigen (of gebruik de pijltjes): de bovenste neemt wat hij kan gebruiken, wat overblijft gaat naar de volgende. Apparaten staan hier zodra "Zonne-overschot gebruiken" aan staat. Wie voorgaat als de aansluiting vol is, stel je apart in bij "Volgorde volle aansluiting".',
    gorder: 'Volgorde volle aansluiting', gorder_hint: 'Wie de ruimte van de aansluiting het eerst krijgt als die vol is: de thuisaccu die uit het net laadt, of een auto. Sleep om de volgorde te wijzigen (of gebruik de pijltjes). Een auto boven de thuisaccu laadt eerst en de accu krijgt wat overblijft; eronder andersom. In de modus Snel gaat een auto altijd voor. Bij de instellingen van de netaansluiting kun je kiezen of de accu wacht als een auto anders zijn laaddoel niet haalt.',
    gorder_none: 'Voeg een thuisaccu en een laadpaal toe om deze volgorde in te stellen.', gorder_auto: 'Niet ingesteld: dit volgt de volgorde van het zonne-overschot (staat de thuisaccu daar boven alle auto\'s, dan gaat hij hier voor).',
    order_default: 'Standaard herstellen', order_none: 'Nog niets gebruikt het zonne-overschot: een thuisaccu, een laadpaal of een apparaat met "Zonne-overschot gebruiken" aan.',
    order_auto: 'Standaardvolgorde: auto\'s met zonvoorrang, de thuisaccu, de andere auto\'s en dan de apparaten.', order_saved: 'Opgeslagen. De nieuwe volgorde geldt meteen.',
    ex_name: 'Uitgebreid instellen', ex_card: 'Voor wie alles wil weten en afstellen: elk apparaat apart, elk veld met standaardwaarde en bereik, de metingen, de regeling en een overzicht van wat je hebt gewijzigd.',
    ex_welcome: 'HomeEMS tot in detail instellen', ex_welcome_d: 'In {n} stappen loop je elke instelling door, apparaat voor apparaat. Onder elk veld staan de standaardwaarde, het bereik en de naam die het in HomeEMS heeft. Er verandert niets totdat je een stap opslaat, en je kunt tussendoor stoppen en later verdergaan.',
    ex_dev_d: 'Alle instellingen van dit apparaat, met elk onderdeel opengeklapt.', ex_test: 'Meten: {n}', ex_test_d: 'Meten in plaats van schatten: hoe snel het reageert, en bij een batterij ook het rendement en de capaciteit. Wat eruit komt kun je overnemen in de instellingen. Een test schakelt het apparaat echt, en alleen als jij hem start.',
    ex_control: 'Regeling en planning', ex_control_d: 'Hoe vaak en hoe sterk HomeEMS de batterij bijstuurt (Kp, Ki, snelste verandering) en hoe fijn er wordt gepland. Waar dat kan, stelt HomeEMS zichzelf rond deze waarden af.',
    ex_tuning: 'Fijnafstelling', ex_tuning_d: 'Hoe lang HomeEMS middelt en wacht, en wat het door de vingers ziet. Dit staat nergens anders.',
    ex_changed: 'Wat afwijkt van de standaard', ex_changed_d: 'Alles wat jij anders hebt ingesteld. Druk op een regel om erheen te gaan.', ex_same: 'Alles staat op de standaardwaarde.', ex_dflt: 'Alles terug naar standaard',
    ex_def: 'Standaard: {v}', ex_go: 'Alles instellen', ex_more: 'Liever alles zelf instellen?', a_tuning: 'Middelen, wachttijden en grenzen binnenin de regeling',
    gd_name: 'Stap voor stap instellen', gd_card: 'HomeEMS loopt alles met je door: je aansluiting, meters, contract, apparaten en wensen. Je kunt tussendoor stoppen en later verdergaan.', gd_begin: 'Beginnen', gd_go: 'Verdergaan', gd_again: 'Opnieuw doorlopen',
    gd_n: 'Stap {a} van {b}', gd_back: 'Terug', gd_skip: 'Overslaan', gd_next: 'Volgende', gd_savenext: 'Opslaan en verder', gd_stop: 'Nu stoppen', gd_all: 'Alle stappen', gd_yes: 'Ja, toevoegen', gd_more: 'Nog een toevoegen', gd_no: 'Nee, verder', gd_have: 'Al ingesteld. Druk erop om het te bekijken of te wijzigen.', gd_ready: 'klaar', gd_skipped: 'overgeslagen', gd_open: 'nog niet gedaan', gd_busy: 'HomeEMS neemt de instellingen over…',
    gd_welcome: 'HomeEMS samen instellen', gd_welcome_d: 'In ongeveer {n} stappen loop je alles door. Bij elke stap staat waar het voor is, en wat al is ingevuld blijft staan. Een stap die niet voor jou geldt sla je over, en alles is later nog te wijzigen. Houd je energiecontract en de grootte van je hoofdzekering bij de hand; de apparaten moeten al in Home Assistant staan.',
    gd_grid: 'Je netaansluiting', gd_grid_d: 'HomeEMS plant nooit meer dan je aansluiting aankan. Het aantal fasen en de hoofdzekering staan in de meterkast of in je contract, bijvoorbeeld 3 x 25 A.',
    gd_meters: 'Je meters', gd_meters_d: 'Op de meter van de netaansluiting stuurt HomeEMS. Kies de sensor van je slimme meter met het vermogen van dit moment. Meters per fase hoeven niet, maar maken het bewaken van de aansluiting nauwkeuriger.',
    gd_tariff: 'Je energiecontract', gd_tariff_d: 'Met de prijzen kiest HomeEMS de goedkoopste momenten. Kies eerst het soort contract; op de volgende pagina vul je de details in.',
    gd_solar: 'Heb je zonnepanelen?', gd_solar_d: 'Met de sensor van de omvormer ziet HomeEMS wat de panelen leveren, en met een of meer zonvoorspellingen plant hij vooruit op de zon.',
    gd_battery: 'Heb je een thuisbatterij?', gd_battery_d: 'HomeEMS laadt en ontlaadt die dan op de beste momenten. Je hebt de laadtoestand nodig en het getal (of script) waarmee het vermogen wordt ingesteld.',
    gd_ev_charger: 'Heb je een laadpaal?', gd_ev_charger_d: 'HomeEMS laadt de auto dan in goedkope of zonnige uren en zorgt dat hij op tijd klaar is, binnen je aansluiting.',
    gd_vehicle: 'Wil je je auto toevoegen?', gd_vehicle_d: 'Met meerdere auto\'s op één laadpaal, of een auto met eigen sensoren, krijgt elke auto zijn eigen accu, doel en grenzen. Bij één auto kan dit ook bij de laadpaal.',
    gd_appliance: 'Zijn er andere apparaten om te plannen of te meten?', gd_appliance_d: 'Bijvoorbeeld een wasmachine, vaatwasser, warmtepomp, airco, boiler of vriezer. Voeg ze een voor een toe.',
    gd_forecast: 'Het verwachte verbruik van je huis', gd_forecast_d: 'HomeEMS leert uit het verleden wat je huis per uur gebruikt. De keuze die hier staat is voor de meeste huizen goed.',
    gd_planning: 'Hoe HomeEMS plant', gd_planning_d: 'Hoeveel reserve er wordt gehouden, en of het weer, een maandpiek of CO₂ meetelt. De standaardwaarden zijn een goed begin.',
    gd_order: 'Wie krijgt de zon het eerst?', gd_order_d: '', gd_gorder: 'Wie gaat voor als de aansluiting vol is?', gd_gorder_d: '',
    gd_smart: 'Welke slimme functies wil je?', gd_smart_d: 'Zet aan wat je wilt; alles werkt los van elkaar. Een schakelaar wordt meteen opgeslagen.',
    gd_notify: 'Meldingen', gd_notify_d: 'Kies wie een bericht op de telefoon krijgt, en waarover.',
    gd_profile: 'Wil je profielen gebruiken?', gd_profile_d: 'Een profiel wijzigt meerdere instellingen tegelijk, bijvoorbeeld als je op vakantie bent of gasten hebt. Dit kan ook later.',
    gd_display: 'Wat het dashboard laat zien', gd_display_d: 'Het soort huis op de afbeelding, het weer en de rolluiken.',
    gd_control: 'Regeling (geavanceerd)', gd_control_d: 'Hoe snel en hoe sterk HomeEMS bijstuurt. De standaardwaarden passen bij bijna elk huis: je kunt deze stap overslaan.',
    gd_done: 'Klaar', gd_done_d: 'HomeEMS werkt vanaf nu met deze instellingen. Kijk hieronder of de waarden kloppen; druk op een stap om die te wijzigen.', gd_live: 'Wat HomeEMS nu meet', gd_live_n: 'Klopt er een waarde niet? Ga dan terug naar die stap. Een min bij het net betekent dat je nu teruglevert.',
    gd_l_grid: 'Net', gd_l_solar: 'Zon', gd_l_battery: 'Thuisbatterij', gd_l_price: 'Prijs per kWh', gd_l_plan: 'Planning', gd_l_ok: 'gemaakt', gd_l_wait: 'nog niet', gd_l_none: 'geen waarde', gd_close: 'Afronden', gd_tests: 'Tip: bij een apparaat vind je "Meten en testen", om te meten hoe snel het reageert.',
home: 'Overzicht', smart: 'Slimme functies', smart_d: 'Alles hier werkt los van elkaar en kun je apart aan- en uitzetten. Druk op een naam voor de instellingen erbij.', all: 'Alle instellingen', as_charger: 'als de laadpaal', on: 'Aan', off: 'Uit',
    g_house: 'Huis en aansluiting', g_plan: 'Planning', g_msg: 'Meldingen', g_adv: 'Weergave en geavanceerd', settings_t: 'Instellingen', tests: 'Meten en testen', tests_w: 'reactietest, rendement van de accu, capaciteitstest',
    tests_d: 'Meet hoe dit apparaat zich gedraagt. HomeEMS gebruikt de uitkomst in de planning en de regeling.', find: 'Zoek in alle instellingen', f_none: 'Niets gevonden voor “{q}”.', f_new: 'Bij een nieuw apparaat: {t}', choose: 'Kies “{f}” en sla op: dan staat het aan.', f_hidden: '“{f}” is bij de keuzes die hier nu staan niet van toepassing en staat er daarom niet.',
    a_grid: 'Fasen, hoofdzekering en hoeveel je maximaal mag gebruiken', a_meters: 'De meters waar HomeEMS op stuurt', a_tariff_type: 'Contract, prijzen, teruglevering en salderen', a_gorder: 'Wie voorgaat als de aansluiting vol is', a_order: 'Wie het zonne-overschot het eerst krijgt',
    a_forecast: 'Waar het verwachte verbruik vandaan komt', a_planning: 'Reserve, weer, maandpiek en CO₂', a_notify: 'Wie berichten krijgt, weekbericht, sluipverbruik, terugkijken', a_control: 'Hoe snel en hoe sterk er wordt bijgestuurd', a_display: 'Wat het dashboard laat zien', a_add: 'Accu, laadpaal, auto, zonnepanelen, apparaat of profiel',
    f_reserve: 'Lerende avondreserve', f_reserve_d: 'Houdt genoeg in de accu voor avonden die drukker uitvallen dan verwacht, geleerd uit je eigen verbruik.', f_reserve_n: 'Heeft een thuisbatterij nodig.',
    f_weather: 'Verbruik volgt het weer', f_weather_d: 'Verwacht meer verbruik op koude of warme dagen. Telt alleen mee als de voorspelling er aantoonbaar beter van wordt.', f_peak: 'Maandpiek bewaken', f_peak_d: 'Houdt het hoogste kwartier van de maand laag, voor een capaciteitstarief zoals in België.',
    f_co2: 'Plannen op CO₂', f_co2_d: 'Geeft schone uren voorrang, naast de prijs.', f_buttons: 'Knoppen in meldingen', f_buttons_d: 'Nu laden, morgen pas of een afspraak overslaan, vanaf je telefoon.', f_buttons_n: 'Heeft een laadpaal nodig.',
    f_week: 'Weekbericht', f_week_d: 'Eens per week je verbruik, kosten, besparing en hooguit één tip.', f_standby: 'Sluipverbruik bewaken', f_standby_d: 'Meldt als je huis \'s nachts meer gebruikt, of een apparaat meer dan normaal.',
    f_tech: 'Technisch logboek', f_tech_d: 'Schrijft alles wat hij meet, besluit en verstuurt in een bestand per dag, om achteraf uit te zoeken wat er gebeurde.',
    log_h: 'Technisch logboek: bestanden', log_d: 'Eén bestand per dag. Bovenaan elk bestand staat (in het Engels) wat erin zit.', log_dl: 'Downloaden', log_today: 'vandaag, tot nu toe', log_none: 'Nog geen bestanden.', log_e: 'Downloaden is niet gelukt: {e}',
    f_why: 'Waarom doet hij dit?', f_why_d: 'Bewaart een week lang elke beslissing met de reden, te zien bij Historie.', f_back: 'Terugrekenen', f_back_d: 'Rekent uit wat een ander contract of een andere accu had gescheeld, te zien bij Historie.',
    f_hard_limit: 'Harde laadgrens', f_hard_limit_d: 'Laadt nooit boven deze grens, wat de prijs ook is. Per auto of laadpaal in te stellen.', f_hard_limit_n: 'Heeft een laadpaal nodig.', f_thermal: 'Warmtegedrag leren', f_thermal_d: 'Verwarmt vooraf in goedkope uren zolang de warmte blijft hangen. Per ruimte of boiler in te stellen.', f_thermal_n: 'Heeft een verwarming, airco of warm water nodig.',
    up: 'Omhoog', down: 'Omlaag', drag: 'Sleep om te verplaatsen', k_heating: 'Verwarming', k_cooling: 'Airco', k_hot_water: 'Warm water', k_switched: 'Geschakeld apparaat',
  },
};
const DOMAIN = 'homeems';
// the integration's own options, in the order of its menu
const GENERAL = ['grid', 'meters', 'tariff_type', 'forecast', 'planning', 'notify', 'control', 'tuning', 'display'];
const TYPES = ['solar', 'battery', 'ev_charger', 'vehicle', 'appliance', 'profile'];
// forms with nothing of the home itself: they can go back to the defaults as a whole
const ALL_DEFAULT = new Set(['control', 'tuning']);
// steps after which more follow (the button says Next)
const MORE = new Set(['user', 'program', 'tariff_type', 'tariff_integration', 'tariff_current', 'tariff_blocks']);
const ICON = {
  grid: 'M11 2h2v3h3l-1 4h-2v3h4l1 4h-5v6h-2v-6H6l1-4h4V9H9L8 5h3z',
  meters: 'M12 4a9 9 0 0 0-9 9c0 2.4.9 4.6 2.5 6.2l1.4-1.4A7 7 0 1 1 19 13c0 1.9-.8 3.7-2 5l1.4 1.4A9 9 0 0 0 12 4zm4.2 4.4-5 5a1.5 1.5 0 1 0 2.1 2.1l3.6-6.4z',
  tariff_type: 'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm1 15.9V19h-2v-1.1c-1.6-.3-3-1.3-3.1-3.1h1.9c.1 1 .8 1.7 2.2 1.7 1.5 0 1.9-.8 1.9-1.3 0-.7-.4-1.3-2.2-1.7-2.1-.5-3.5-1.4-3.5-3.1 0-1.5 1.2-2.5 2.8-2.8V6h2v1.1c1.7.4 2.5 1.7 2.6 3h-1.9c-.1-1-.6-1.6-2-1.6-1.3 0-2.1.6-2.1 1.4 0 .7.6 1.2 2.2 1.6 1.6.4 3.5 1.1 3.5 3.2 0 1.6-1.2 2.5-2.7 2.8z',
  forecast: 'M3 17h2v-4H3zm4 0h2V9H7zm4 0h2v-6h-2zm4 0h2V5h-2zm4 0h2v-9h-2zM3 19h18v2H3z',
  control: 'M3 17v2h6v-2zm0-12v2h10V5zm10 16v-2h8v-2h-8v-2h-2v6zM7 9v2H3v2h4v2h2V9zm14 4v-2H11v2zm-6-4h2V7h4V5h-4V3h-2z',
  display: 'M21 3H3a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5v2h8v-2h5a2 2 0 0 0 2-2V5a2 2 0 0 0-2-2zm0 14H3V5h18z',
  solar: 'M3.5 13h17l-2 8h-13zm2.3 2-.8 4h3.2l.4-4zm4.8 0-.3 4h3.4l-.3-4zm4.8 0 .4 4H19l-.8-4zM11 1h2v3h-2zm7.4 2.2 1.4 1.4-2.1 2.1-1.4-1.4zM5.6 3.2 7.7 5.3 6.3 6.7 4.2 4.6zM12 6a4 4 0 0 1 4 4v1H8v-1a4 4 0 0 1 4-4z',
  battery: 'M16 4h-2V2h-4v2H8a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2zm-3 14h-2v-3H9l4-7v4h2z',
  ev_charger: 'M5 3h8a2 2 0 0 1 2 2v6h1a2 2 0 0 1 2 2v4a1 1 0 0 0 2 0V9l-2-2 1.4-1.4L22 8.2V17a3 3 0 0 1-6 0v-4h-1v8H3V5a2 2 0 0 1 2-2zm1 3v5h6V6zm3 7-2 4h2v3l2-4H9z',
  vehicle: 'M5 11l1.6-4.2A2 2 0 0 1 8.5 5.5h7a2 2 0 0 1 1.9 1.3L19 11a2 2 0 0 1 1.5 2v3.5a1 1 0 0 1-1 1H19a2 2 0 0 1-4 0H9a2 2 0 0 1-4 0h-.5a1 1 0 0 1-1-1V13A2 2 0 0 1 5 11zm2.2-.2h9.6l-1.1-3a.8.8 0 0 0-.7-.5H9a.8.8 0 0 0-.7.5z',
  appliance: 'M18 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2zM8 4a1 1 0 1 1 0 2 1 1 0 0 1 0-2zm4 16a6 6 0 1 1 0-12 6 6 0 0 1 0 12zm-2.8-3.2a4 4 0 0 0 5.6 0z',
  heating: 'M15 13V5a3 3 0 0 0-6 0v8a5 5 0 1 0 6 0zm-3-9a1 1 0 0 1 1 1v3h-2V5a1 1 0 0 1 1-1z',
  cooling: 'M11 2h2v8.3l7.2-4.2 1 1.7L14 12l7.2 4.2-1 1.7L13 13.7V22h-2v-8.3l-7.2 4.2-1-1.7L10 12 2.8 7.8l1-1.7L11 10.3z',
  hot_water: 'M12 20a6 6 0 0 1-6-6c0-4 6-10.75 6-10.75S18 10 18 14a6 6 0 0 1-6 6z',
  switched: 'M16.56 5.44 15.11 6.89A6 6 0 1 1 8.88 6.88L7.44 5.44a8 8 0 1 0 9.12 0zM13 3h-2v10h2z',
  profile: 'M12 2 1 9l11 7 9-5.7V17h2V9zM5 13.2V17c0 1.7 3.1 4 7 4s7-2.3 7-4v-3.8l-7 4.5z',
  add: 'M19 13h-6v6h-2v-6H5v-2h6V5h2v6h6z',
  home: 'M10 20v-6h4v6h5v-8h3L12 3 2 12h3v8z',
  planning: 'M9 21c0 .6.4 1 1 1h4c.6 0 1-.4 1-1v-1H9zm3-19a7 7 0 0 0-4 12.7V17c0 .6.4 1 1 1h6c.6 0 1-.4 1-1v-2.3A7 7 0 0 0 12 2z',
  notify: 'M12 22a2 2 0 0 0 2-2h-4a2 2 0 0 0 2 2zm6-6v-5c0-3.1-1.6-5.6-4.5-6.3V4a1.5 1.5 0 0 0-3 0v.7C7.6 5.4 6 7.9 6 11v5l-2 2v1h16v-1z',
  order: 'M3 13h2v-2H3zm0 4h2v-2H3zm0-8h2V7H3zm4 4h14v-2H7zm0 4h14v-2H7zM7 7v2h14V7z',
};
// the parts in groups, as in the menu; the devices come after the third
const GROUPS = [['g_house', ['g:grid', 'g:meters', 'g:tariff_type', 'gorder']], ['g_plan', ['g:planning', 'g:forecast', 'order']], ['g_msg', ['g:notify']], ['g_adv', ['g:display', 'g:control', 'g:tuning']]];
// the smart functions with a switch: the form and field each belongs to, when it is on, what on and off set, and the
// field that must be chosen first
const flag = (key, step, field, when) => ({ key, step, field, is: v => !!v[field], on: { [field]: true }, off: { [field]: false }, when });
const SMART = [
  { key: 'reserve', step: 'planning', field: 'reserve_mode', is: v => v.reserve_mode !== 'fixed', on: { reserve_mode: 'by_part' }, off: { reserve_mode: 'fixed' }, when: c => c.has('battery') },
  { key: 'weather', step: 'planning', field: 'weather_learn', is: v => v.weather_learn !== 'off', on: { weather_learn: 'entities' }, off: { weather_learn: 'off' }, need: 'outdoor_temperature_entity' },
  flag('peak', 'planning', 'peak_guard'),
  { key: 'co2', step: 'planning', field: 'co2_mode', is: v => v.co2_mode !== 'off', on: { co2_mode: 'mix' }, off: { co2_mode: 'off' }, need: 'co2_entity' },
  flag('why', 'notify', 'decision_log'), flag('back', 'notify', 'lookback'), flag('week', 'notify', 'week_report'), flag('standby', 'notify', 'anomaly_notice'),
  flag('tech', 'notify', 'tech_log'),
  flag('buttons', 'notify', 'notify_buttons', c => c.has('ev_charger')),
];
const norm = s => String(s || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/₂/g, '2');
// every field of every form out of the integration's texts: {kind, step or type, field, section, label, help}
function indexOf(res) {
  const out = [], get = k => String(res[`component.${DOMAIN}.${k}`] || '');
  for (const full of Object.keys(res)) {
    const k = full.replace(`component.${DOMAIN}.`, '');
    const m = k.match(/^(?:options|config_subentries\.(\w+))\.step\.(\w+)(?:\.sections\.(\w+))?\.data\.(\w+)$/);
    if (!m) continue;
    const [, type, step, sec, field] = m, at = k.slice(0, k.length - `data.${field}`.length), part = type ? null : step.startsWith('tariff') ? 'tariff_type' : step;
    if (type ? step === 'user' || step === 'program' : !GENERAL.includes(part)) continue; // asked only when adding
    out.push({ kind: type ? 'sub' : 'options', type, step: !type ? `g:${part}` : type === 'appliance' && step === 'details' ? 'program' : step, field, label: get(k), help: get(`${at}data_description.${field}`), section: sec ? get(`${at}name`) : '' });
  }
  return out;
}
// the element of a field in Home Assistant's form (its parts sit in shadow roots of their own)
function fieldIn(root, name, depth = 0) {
  for (const base of [root.shadowRoot, root]) {
    if (!base) continue;
    for (const el of base.querySelectorAll('*')) {
      if (el.name === name && !el.schema?.schema && el.localName !== 'ha-form') return el;
      if (el.shadowRoot && depth < 6) { const x = fieldIn(el, name, depth + 1); if (x) return x; }
    }
  }
  return null;
}
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const svg = p => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${p}"/></svg>`;

// what the form starts with: the values the flow suggests or defaults (sections nested, as Home Assistant sends them back)
function initialData(schema) {
  const out = {};
  for (const f of schema || []) {
    if (f.type === 'expandable') { out[f.name] = initialData(f.schema); continue; }
    const sv = f.description && f.description.suggested_value;
    if (sv !== undefined && sv !== null) out[f.name] = sv;
    else if (f.default !== undefined) out[f.name] = f.default;
  }
  return out;
}
// which section each field sits in (field names are unique within a form)
function sectionsOf(schema) {
  const m = {};
  for (const f of schema || []) if (f.type === 'expandable') for (const g of f.schema || []) m[g.name] = f.name;
  return m;
}

// Every form shows only what does something with the choices made in it and with what is set up. What is hidden keeps its
// value (it comes back with the choice), and a field the server has a remark on always shows.
//
// RULES: per form (a step of the general settings, or the type of a device) the fields that do not always apply, each
// with when it does. ``v``: the values of the form, sections flattened; ``c``: what is set up: ``has(type)`` a device of
// that type, and ``phases``, ``fast`` (a fast grid meter), ``v2x`` (a charger that gives back), ``thermal`` (heating,
// cooling or hot water) and ``export_mode``. A field that holds a value of its own is not hidden for another field it
// could replace.
const domain = e => String(e || '').split('.')[0];
const some = (...x) => x.some(y => Array.isArray(y) ? y.length : y);
// how a device counts its energy: with one of its ``meters``, or while it still asks for one that was removed
const counts = (v, ...meters) => some(...meters) || !!v.energy_source && v.energy_source !== 'auto';
const isSelect = e => /select$/.test(domain(e));
const exportRules = v => ({
  export_fixed_price: () => ['fixed', 'entity', 'integration'].includes(v.export_mode), // next to a sensor: when it has no price
  export_below_import: () => v.export_mode === 'import_minus',
  export_adjust: () => v.export_mode === 'market', export_include_vat: () => v.export_mode === 'market',
  export_entities: () => v.export_mode === 'entity', export_value_key: () => v.export_mode === 'entity',
  net_metering_end: () => !!v.net_metering,
});
const priceRules = v => ({ markup_pct: () => !v.price_all_in, markup_fixed: () => !v.price_all_in, energy_tax: () => !v.price_all_in });
const RULES = {
  grid: (v, c) => ({
    negative_price_loads: () => c.has('appliance') || c.has('ev_charger'),
    car_goal_first: () => c.has('battery') && c.has('ev_charger'),
  }),
  meters: (v, c) => ({
    grid_fast_invert: () => !!v.grid_fast_power_entity,
    grid_fast_delay_s: () => some(v.grid_fast_power_entity, v.phase_current_fast_entities),
    phase_estimate: () => c.phases > 1 && !some(v.phase_current_entities, v.phase_current_fast_entities),
  }),
  tariff_current: v => ({ price_history_days: () => v.price_forecast === 'history', ...priceRules(v) }),
  tariff_blocks: priceRules,
  // what each integration gives (adapters/price_source.py): only the market price, or only the full price
  tariff_integration: (v, c) => {
    const from = String(v.price_source || '').split(':')[0], market = ['nordpool', 'omie'].includes(from);
    const both = ['energyzero', 'easyenergy'].includes(from), parts = () => market || (both && !v.price_all_in);
    return { price_area: () => ['nordpool', 'omie', 'tibber'].includes(from), price_interval: () => market || both, price_all_in: () => both,
      markup_pct: parts, markup_fixed: parts, energy_tax: parts, vat_pct: () => parts() || (both && c.export_mode === 'market') };
  },
  tariff_export: exportRules, tariff_fixed: exportRules, tariff_day_night: exportRules, tariff_periods: exportRules,
  forecast: v => ({ house_entity: () => v.house_source === 'sensor' }),
  planning: (v, c) => {
    const peak = () => !!v.peak_guard, co2 = () => v.co2_mode && v.co2_mode !== 'off', wx = () => v.weather_learn === 'entities' || c.thermal;
    return { reserve_mode: () => c.has('battery'), outdoor_temperature_entity: wx, weather_entity: wx,
      peak_floor_w: peak, peak_price: peak, co2_entity: co2, co2_price: () => v.co2_mode === 'mix' };
  },
  notify: (v, c) => ({ notify_buttons: () => c.has('ev_charger'), week_report_day: () => !!v.week_report, week_report_time: () => !!v.week_report,
    anomaly_sensitivity: () => !!v.anomaly_notice, tech_log_days: () => !!v.tech_log }),
  control: (v, c) => {
    const bat = () => c.has('battery');
    return { pi_kp: bat, pi_ki: bat, pi_max_step_w_per_s: bat, pi_target_w: bat, pi_deadband_w: bat, settle_s: bat,
      pi_fast_step_w: () => bat() && c.fast, economic_gate: bat, terminal_factor: bat };
  },
  tuning: (v, c) => {
    const bat = () => c.has('battery'), ev = () => c.has('ev_charger'), sun = () => c.has('solar'), both = () => bat() && ev(), car = () => ev() && sun();
    return { tune_sun_window_s: car, tune_sun_quick_s: car, tune_car_wake_s: car, tune_car_retry_min: car, tune_phase_wait_s: () => car() && c.phases > 1, tune_restart_first_s: ev,
      tune_charger_settle_s: both, tune_sun_left_slack_w: both, tune_battery_idle_s: both, tune_bridge_pct: () => bat() && c.has('appliance'),
      tune_curtail_export_w: sun, tune_curtail_start_s: sun, tune_curtail_write_s: sun, tune_curtail_switch_min: sun };
  },
  display: (v, c) => ({ display_solar: () => c.has('solar'), solar_paths: () => c.has('solar'), solar_color: () => c.has('solar'), battery_paths: () => c.has('battery'), battery_color: () => c.has('battery') && v.battery_paths !== false, display_battery: () => c.has('battery') }),
  solar: v => {
    const n = ['solar_forecast_entries', 'solar_forecast_entities', 'solar_models'].reduce((k, x) => k + (v[x] || []).length, 0);
    const pv = !!v.solar_power_entity, src = () => pv || n > 0, model = () => some(v.solar_models), lim = () => v.pv_limit_on !== false;
    return { solar_forecast_entries: src, solar_forecast_entities: src, solar_models: src,
      solar_kwp: model, solar_tilt: model, solar_azimuth: model, solar_planes: model,
      solar_combine: () => n > 1, solar_scale: () => n > 0, solar_learn: () => n > 0,
      pv_limit_entity: lim, pv_limit_switch_entity: () => lim() && !!v.pv_limit_entity, pv_peak_w: () => lim() && !!v.pv_limit_entity,
      solar_delay_s: () => pv, solar_fast_power_entity: () => pv, solar_fast_delay_s: () => pv && !!v.solar_fast_power_entity };
  },
  battery: v => {
    const dir = () => v.control_type === 'number_direction', care = () => !!v.care_mode, trade = () => !!v.allow_export;
    const mode = () => !!v.mode_entity, fast = () => !!v.battery_fast_power_entity;
    const two = some(v.charge_power_entity, v.discharge_power_entity), priced = Number(v.battery_price) > 0;
    const refill = v.allow_grid_charge !== false;
    return { keep_sun_room: () => refill, sun_room_level: () => refill && !!v.keep_sun_room, care_min_soc: care, care_max_soc: care, grid_guard_a: () => !!v.grid_guard,
      guard_refill: () => !!v.grid_guard && refill, guard_refill_low: () => !!v.grid_guard && refill && !!v.guard_refill,
      guard_refill_to: () => !!v.grid_guard && refill && !!v.guard_refill,
      trade_min_margin: trade, trade_reserve_soc: trade, trade_max_export_w: trade,
      battery_power_invert: () => !!v.battery_power_entity, battery_delay_s: () => some(v.battery_power_entity, two),
      battery_fast_invert: fast, battery_fast_delay_s: fast,
      charge_power_entity: () => !v.battery_power_entity || two, discharge_power_entity: () => !v.battery_power_entity || two,
      energy_source: () => counts(v, v.battery_power_entity, two, v.ac_power_entity, v.battery_fast_power_entity, v.charge_energy_entity, v.discharge_energy_entity),
      setpoint_invert: () => !dir(), direction_entity: dir, direction_charge_option: dir, direction_discharge_option: dir, discharge_setpoint_entity: dir,
      mode_option: mode, stop_option: mode, mode_restore_s: () => mode() && !!v.mode_option, stall_kick_option: () => mode() && !!v.mode_option,
      battery_cycles: () => priced, wear_cost: () => !(priced && Number(v.battery_cycles) > 0) };
  },
  ev_charger: (v, c) => {
    const meter = () => some(v.charger_power_entity, v.charger_energy_entity), cal = () => some(v.ev_calendar, v.ev_calendar_url);
    const sun = () => c.has('solar') && !!v.ev_surplus_notify, sw = () => !!v.phase_switch_entity;
    const words = () => sw() && !/^(switch|input_boolean)$/.test(domain(v.phase_switch_entity)), give = () => (v.v2x_mode || 'off') !== 'off';
    const how = v.ev_sun_mode || 'standard', std = () => how === 'standard';
    const out = { ev_sun_mode: () => c.has('solar'), ev_sun_back_s: () => c.has('solar') && !std(), ev_sun_slack_w: () => c.has('solar') && !std(),
      start_delay_s: std, stop_delay_s: std, charger_phase: () => Number(v.charger_phases) < c.phases || sw(),
      energy_source: () => counts(v, meter()), charger_house_exclude: meter, ev_hard_limit_trip: () => cal() && Number(v.ev_hard_limit) < 100,
      ev_plug_reminder_time: () => !!v.ev_plug_reminder, ev_plug_reminder_people: () => !!v.ev_plug_reminder || sun(),
      ev_surplus_notify: () => c.has('solar'), ev_surplus_notify_w: sun, ev_surplus_notify_kwh: sun,
      ev_calendar_filter: cal, ev_calendar_lead_min: cal, ev_calendar_distance: cal, ev_trip_reserve_km: cal,
      ev_calendar_route: () => cal() && !!v.ev_calendar_distance, ev_calendar_geocode: () => cal() && !!v.ev_calendar_distance,
      enable_on_option: () => isSelect(v.enable_entity), enable_off_option: () => isSelect(v.enable_entity), enable_invert: () => !!v.enable_entity && !isSelect(v.enable_entity),
      connected_states: () => !!v.connected_entity && (domain(v.connected_entity) !== 'binary_sensor' || some(v.connected_states)),
      phase_switch_entity: () => Number(v.charger_phases) > 1 || sw(), phase_option_one: words, phase_option_many: words, phase_interval_min: sw,
      v2x_option_discharge: () => give() && !!v.v2x_option_entity, v2x_option_charge: () => give() && !!v.v2x_option_entity };
    for (const i of [1, 2, 3, 4]) out['ev_sun_short_w_' + i] = out['ev_sun_short_s_' + i] = () => c.has('solar') && how === 'hybrid';
    for (const k of ['v2x_setpoint_entity', 'v2x_setpoint_invert', 'v2x_option_entity', 'v2x_power_entity', 'v2x_max_w', 'v2x_min_soc', 'v2x_margin', 'v2x_wear_cost', 'v2x_efficiency']) out[k] = give;
    return out;
  },
  vehicle: v => ({ vehicle_tag: () => some(v.vehicle_tag_entity, v.vehicle_tag), vehicle_v2x_min_soc: () => !!v.vehicle_v2x }),
  profile: (v, c) => {
    const bat = () => c.has('battery'), ev = () => c.has('ev_charger');
    return { profile_battery_mode: bat, profile_reserve_soc: bat, profile_trading: bat, profile_solar_value: () => c.has('solar'),
      profile_ev_mode: ev, profile_ev_target_soc: ev, profile_no_v2x: () => c.v2x, profile_setback: () => c.thermal,
      profile_trigger_states: () => !!v.profile_trigger };
  },
  appliance: (v, c, inForm) => {
    const out = {
      hvac_on_mode: () => domain(v.control_entity) === 'climate',
      energy_source: () => counts(v, v.power_entity, v.energy_entity),
      running_threshold_w: () => !!v.power_entity, protected: () => c.has('battery'),
    };
    if (inForm.has('hybrid_invert')) {
      const list = () => ['select', 'input_select'].includes(domain(v.control_entity));
      Object.assign(out, { hybrid_electric_option: list, hybrid_gas_option: list, hybrid_invert: () => !!v.control_entity && !list(), gas_price: () => !v.gas_price_entity });
    }
    if (inForm.has('legionella')) for (const k of ['legionella_temperature', 'legionella_hold_min', 'legionella_days']) out[k] = () => !!v.legionella;
    if (inForm.has('surplus_only')) {
      const thermal = inForm.has('comfort_temperature'), sun = !!v.surplus_only, uses = () => sun || !!v.use_solar_surplus;
      const sw = inForm.has('flex_control') ? v.flex_control === 'switch' : true; // switched on and off (else: gets a setpoint)
      const daily = !sun && Number(v.daily_hours) > 0 && sw; // a number of hours a day in the cheapest hours
      const levels = () => !sun && !(thermal && daily); // the setpoint follows the price
      Object.assign(out, {
        comfort_temperature: () => !sun, comfort_entity: () => !sun,
        cheap_share_pct: levels, boost_offset: levels, expensive_share_pct: levels,
        learn_thermal: () => thermal && levels(),
        eco_offset: () => levels() && Number(v.expensive_share_pct) > 0,
        use_solar_surplus: () => !sun, surplus_offset: () => uses() && thermal && !sw,
        surplus_temperature: () => uses() && !(thermal && daily) && !(thermal && !sw && Number(v.surplus_offset) > 0),
        surplus_threshold_w: uses, surplus_delay_s: uses, battery_bridge_w: () => uses() && c.has('battery'),
        daily_hours: () => !sun && sw, ready_by_time: () => daily,
        hysteresis: () => sw && !(thermal && daily), min_on_min: () => sw, min_off_min: () => sw,
        setpoint_interval_min: () => !sw && !sun,
      });
    }
    if (inForm.has('actuator')) Object.assign(out, {
      start_entity: () => v.actuator !== 'none', start_option: () => v.actuator !== 'none' && isSelect(v.start_entity),
      ready_states: () => !!v.ready_entity, running_states: () => !!v.state_entity,
      switch_off_after_run: () => v.actuator === 'switch',
    });
    return out;
  },
};
// what is set up, from the devices and what the integration tells; not told: everything may apply
function setup(subs, told) {
  const types = new Set((subs || []).map(x => x.subentry_type));
  return { has: t => types.has(t), phases: 3, fast: true, v2x: true, thermal: true, ...(told || {}) };
}
function shown(form, schema, data, errors, c) {
  const v = {}, inForm = new Set();
  for (const f of schema || []) for (const g of f.type === 'expandable' ? f.schema || [] : [f]) {
    inForm.add(g.name);
    v[g.name] = f.type === 'expandable' ? ((data || {})[f.name] || {})[g.name] : (data || {})[g.name];
  }
  const rules = RULES[form] ? RULES[form](v, c, inForm) : {};
  const on = g => (errors && errors[g.name]) || !rules[g.name] || rules[g.name]();
  return (schema || []).map(f => f.type === 'expandable' ? { ...f, schema: (f.schema || []).filter(on) } : f)
    .filter(f => f.type === 'expandable' ? f.schema.length : on(f));
}

// the steps of the step-by-step setup, for what is set up now: ``sel`` a form or list of this page, ``type`` a question
// about a kind of device; the others have a page of their own
function guideSteps(subs) {
  const has = t => (subs || []).some(x => x.subentry_type === t), form = (key, step) => ({ key, sel: 'g:' + (step || key) }), dev = type => ({ key: type, type });
  return [{ key: 'welcome' }, form('grid'), form('meters'), form('tariff', 'tariff_type'), dev('solar'), dev('battery'), dev('ev_charger'), ...(has('ev_charger') ? [dev('vehicle')] : []), dev('appliance'),
    form('forecast'), form('planning'), ...(has('solar') && ['battery', 'ev_charger', 'appliance'].some(has) ? [{ key: 'order', sel: 'order' }] : []),
    ...(has('battery') && has('ev_charger') ? [{ key: 'gorder', sel: 'gorder' }] : []), { key: 'smart' }, form('notify'), dev('profile'), form('display'), form('control'), { key: 'done' }];
}
// the steps of the detailed setup: every device apart (and its measurements, ``tests(id)``), the tuning, and what differs
function expertSteps(subs, tests) {
  const quick = guideSteps(subs), out = [];
  for (const s of quick) {
    if (s.key === 'done') out.push({ key: 'changed' });
    if (s.key === 'control') continue;
    if (s.key === 'smart') { out.push(s, { key: 'control', sel: 'g:control' }, { key: 'tuning', sel: 'g:tuning' }); continue; }
    out.push(s);
    if (s.type) for (const x of (subs || []).filter(y => y.subentry_type === s.type)) {
      out.push({ key: `dev:${x.subentry_id}`, sel: `s:${x.subentry_id}:${s.type}`, title: x.title });
      if (tests && tests(x.subentry_id)) out.push({ key: `test:${x.subentry_id}`, sel: `t:${x.subentry_id}:${s.type}`, title: x.title, test: true });
    }
  }
  return out;
}
// a field that must be filled in and is empty
function lacking(schema, data) {
  return (schema || []).some(f => f.type === 'expandable' ? lacking(f.schema, (data || {})[f.name]) : f.required && [undefined, null, ''].includes((data || {})[f.name]));
}

class HomeEMSSettings extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._subs = [];
    this._sel = 'home';
    this._flow = null; // {kind: 'options'|'sub', type, sub, id, step, schema, data, start, errors, placeholders, last}
    this._msg = null;
  }
  set hass(h) {
    const first = !this._hass;
    this._hass = h;
    for (const c of this._testEls || []) c.hass = h;
    if (this._form) this._form.hass = h;
    if (first) this._start();
    else if (this._lang !== this.lang) { this._lang = this.lang; this._loc = null; this._loadText().then(() => this._render()); }
  }
  get hass() { return this._hass; }
  set entryId(v) { this._entryId = v; }
  set start(sel) { this._sel = sel; }
  // opened from elsewhere in the app at one of its parts
  show(sel) { if (this._starting) this._sel = sel; else this._pick(sel); }
  connectedCallback() { if (this._hass && !this._busy && !this._flow) this._open(this._sel); }
  disconnectedCallback() { this._abort(); }
  get lang() {
    const h = this._hass || {}, l = (h.locale && h.locale.language) || h.language || 'en';
    return String(l).toLowerCase().startsWith('nl') ? 'nl' : 'en';
  }
  t(k, v) {
    let s = (TEXT[this.lang] || TEXT.en)[k] ?? TEXT.en[k] ?? k;
    if (v) for (const [a, b] of Object.entries(v)) s = s.split(`{${a}}`).join(String(b));
    return s;
  }
  // a text of the integration (its translations), or '' when it has none
  L(key, ph) {
    if (!this._loc) return '';
    const s = this._loc(`component.${DOMAIN}.${key}`, ph || {});
    return s && !s.startsWith('component.') ? s : '';
  }
  get dirty() {
    if ((this._sel === 'order' || this._sel === 'gorder') && this._order) return this._order.keys.join(',') !== this._order.start;
    return this._changed || !!(this._flow && this._flow.id && this._flow.sent);
  }
  // this page of the form differs from how it opened (``dirty``: that, or an earlier page that is saved with the last one)
  get _changed() { return !!(this._flow && this._flow.schema && JSON.stringify(this._flow.data) !== this._flow.start); }

  async _loadText() {
    const h = this._hass;
    if (!h || !h.loadBackendTranslation) { this._loc = h && h.localize; return; }
    let loc = h.localize;
    for (const cat of ['options', 'config_subentries', 'selector', 'config']) {
      try { loc = (await h.loadBackendTranslation(cat, DOMAIN)) || loc; } catch (e) { /* the names show instead */ }
    }
    this._loc = loc;
  }
  async _start() {
    this._lang = this.lang;
    if (!this._hass.user || !this._hass.user.is_admin) { this._fatal = this.t('admin'); this._render(); return; }
    this._busy = this._starting = true; this._render();
    try {
      if (!this._entryId) {
        const entries = await this._hass.callWS({ type: 'config_entries/get', domain: DOMAIN });
        this._entryId = entries && entries[0] && entries[0].entry_id;
      }
      if (!this._entryId) { this._fatal = this.t('nohub'); this._busy = this._starting = false; this._render(); return; }
      await Promise.all([this._loadText(), this._loadSubs()]);
    } catch (e) { this._fatal = this.t('err', { e: this._why(e) }); this._busy = this._starting = false; this._render(); return; }
    this._busy = this._starting = false;
    // the first time, with nothing set up yet: the step-by-step setup
    if (this._sel === 'home' && !this._subs.length && !this._gLoad() && !this._gLoad(true)) { this._gStart(true); return; }
    await this._open(this._sel);
  }
  async _loadSubs() {
    const list = await this._hass.callWS({ type: 'config_entries/subentries/list', entry_id: this._entryId });
    this._subs = (list || []).slice().sort((a, b) => TYPES.indexOf(a.subentry_type) - TYPES.indexOf(b.subentry_type) || String(a.title).localeCompare(String(b.title)));
  }
  // what is set up (see RULES), asked with each form: saving may have changed it; while the integration reloads the last
  // answer holds, and one that does not know the question: everything shows
  async _tell() { try { this._told = await this._ws('settings_context'); } catch (e) { /* kept */ } }
  _why(e) { return (e && (e.body && (e.body.message || e.body.error) || e.message || e.error)) || String(e); }
  _api(method, path, body) { return this._hass.callApi(method, path, body); }
  _base(f) { return f.kind === 'options' ? 'config/config_entries/options/flow' : 'config/config_entries/subentries/flow'; }

  // leave the flow that is open (Home Assistant keeps it until it is finished or stopped)
  _abort() {
    const f = this._flow;
    this._flow = null; this._form = null;
    if (f && f.id && this._hass) this._api('DELETE', `${this._base(f)}/${f.id}`).catch(() => {});
  }
  _pick(sel) {
    if (sel === this._sel && this._flow) return;
    if (this._guide) { // chosen outside the setup
      if (this.dirty && !window.confirm(this.t('leave_q'))) return;
      this._gKeep(); this._guide = null; this._msg = null; this._form = null; this._open(sel); return;
    }
    if (sel.split('#')[0] === this._sel && this._flow) { this._focus = sel.split('#')[1]; this._form = null; this._render(); return; }
    if (this.dirty && !window.confirm(this.t('leave_q'))) return;
    this._msg = null;
    this._open(sel);
  }
  // Home Assistant loads its form element when a page first needs it: opened directly, this page asks for it
  async _needForm() {
    if (customElements.get('ha-form') || !window.loadCardHelpers) return;
    try {
      const h = await window.loadCardHelpers(), c = await h.createCardElement({ type: 'entities', entities: [] });
      if (c && c.constructor.getConfigElement) await c.constructor.getConfigElement();
    } catch (e) { /* the form shows once Home Assistant has it */ }
  }
  async _open(sel) {
    this._abort();
    this._busy = false; // what the page before was waiting for no longer matters
    [sel, this._focus] = sel.split('#');
    if (sel.startsWith('tests:')) { // of a device by what it is (the battery, the solar panels) or its id
      const w = sel.slice(6), s = this._subs.find(x => x.subentry_id === w) || this._subs.find(x => x.subentry_type === w);
      sel = s ? `t:${s.subentry_id}:${s.subentry_type}` : 'home';
    }
    this._sel = sel;
    if (sel === 'guide' && this._guide && this._guide.at === 'done') { this._live = null; this._gLive(); }
    if (sel === 'home' || sel === 'guide' || sel.startsWith('t:')) { this._render(); await this._tell(); if (this._sel === sel) this._render(); return; }
    if (sel === 'add') { this._render(); return; }
    if (sel === 'order' || sel === 'gorder') { await this._openOrder(); return; }
    const [kind, arg, extra] = sel.split(':');
    const flow = kind === 'g' ? { kind: 'options', target: arg } : kind === 'new' ? { kind: 'sub', type: arg } : { kind: 'sub', sub: arg, type: extra };
    this._flow = flow;
    this._busy = true; this._render();
    try {
      await Promise.all([this._needForm(), this._tell()]);
      let r;
      if (flow.kind === 'options') {
        r = await this._api('POST', this._base(flow), { handler: this._entryId, show_advanced_options: true });
        if (r.type === 'menu' && flow.target) { flow.id = r.flow_id; r = await this._api('POST', `${this._base(flow)}/${r.flow_id}`, { next_step_id: flow.target }); }
      } else {
        const body = { handler: [this._entryId, flow.type], show_advanced_options: true };
        if (flow.sub) body.subentry_id = flow.sub;
        r = await this._api('POST', this._base(flow), body);
      }
      if (this._flow !== flow) { this._api('DELETE', `${this._base(flow)}/${r.flow_id}`).catch(() => {}); return; } // picked another meanwhile
      this._result(r);
    } catch (e) {
      if (this._flow !== flow) return;
      this._flow = null;
      this._msg = { bad: true, text: this.t('err', { e: this._why(e) }) };
    }
    this._busy = false;
    this._render();
  }
  _result(r) {
    const f = this._flow;
    f.id = r.flow_id || f.id;
    if (r.type === 'form') {
      Object.assign(f, { step: r.step_id, schema: r.data_schema || [], errors: r.errors || {}, placeholders: r.description_placeholders || {}, last: r.last_step });
      if (!f.keep) { f.data = initialData(f.schema); f.start = JSON.stringify(f.data); }
      f.keep = false;
      this._form = null;
      return;
    }
    if (r.type === 'menu') {
      Object.assign(f, { step: r.step_id, schema: null, menu: r.menu_options || [], placeholders: r.description_placeholders || {} });
      return;
    }
    // finished: saved (create_entry, or the update-and-abort of a device), or stopped
    f.id = null;
    const done = r.type === 'create_entry' || (r.type === 'abort' && /successful$/.test(r.reason || ''));
    if (done) {
      this._msg = { text: f.kind === 'sub' && !f.sub ? this.t('added') : this.t('saved') };
      this._after(f);
    } else {
      const why = this.L(f.kind === 'options' ? `options.abort.${r.reason}` : `config_subentries.${f.type}.abort.${r.reason}`, r.description_placeholders) || r.reason;
      this._msg = { bad: true, text: this.t('aborted', { r: why }) };
      this._flow = null;
    }
  }
  // after saving: the list of devices read again, and the same part opened again with what is saved now
  async _after(f) {
    const before = new Set(this._subs.map(s => s.subentry_id));
    try { await this._loadSubs(); } catch (e) { /* the old list stays */ }
    let sel = this._sel;
    if (f.kind === 'sub' && !f.sub) {
      const added = this._subs.find(s => !before.has(s.subentry_id));
      sel = added ? `s:${added.subentry_id}:${added.subentry_type}` : 'add';
    }
    const msg = this._msg;
    if (this._guide) { // the next step, the question the device belongs to, or back to the list of switches
      const at = this._guide.at, step = this._gSteps.find(s => s.key === at);
      this._flow = null; this._form = null; this._busy = true; this._render();
      setTimeout(() => {
        if (!this._guide || this._guide.at !== at) return;
        this._busy = false;
        if (step && step.type) this._guide.done[at] = 'ok';
        else if (at !== 'smart') { this._gNext('ok', true); return; }
        this._gTo(at, true); this._msg = msg;
      }, 900);
      return;
    }
    // the integration reloads with the new settings: a moment before the form is read again
    setTimeout(async () => { if (this._sel === this._selAtSave) { await this._open(sel); this._msg = msg; this._render(); } }, 900);
    this._selAtSave = this._sel;
    this._flow = null;
    this._render();
  }
  async _submit() {
    const f = this._flow;
    if (!f || !f.id || this._busy) return;
    this._busy = true; this._msg = null; this._render();
    try {
      const r = await this._api('POST', `${this._base(f)}/${f.id}`, f.data || {});
      if (this._flow !== f) return;
      const same = r.type === 'form' && r.step_id === f.step;
      f.keep = same; // errors on the same step: keep what was typed
      if (r.type === 'form' && !same) f.sent = true;
      this._result(r);
      if (same && Object.keys(f.errors || {}).length) this._msg = null;
    } catch (e) {
      if (this._flow !== f) return;
      const refused = e && e.body && e.body.errors;
      if (refused) { f.errors = this._refused(f, refused); this._form = null; }
      this._msg = { bad: true, text: refused ? this.t('refused') : this.t('err', { e: this._why(e) }) };
      // Home Assistant restarted meanwhile and no longer knows this form: a new one, with what was typed in it
      if (e && (e.status_code === 404 || e.status === 404)) {
        const data = f.data, sel = this._sel, step = f.step;
        this._flow = null; this._busy = false;
        await this._open(sel);
        const n = this._flow;
        if (n && n.step === step) { n.data = data; this._form = null; }
        this._msg = { bad: true, text: this.t('again') };
        this._render();
        return;
      }
    }
    this._busy = false;
    this._render();
    if (this._flow && this._flow.errors && Object.keys(this._flow.errors).length) {
      const err = this.shadowRoot.querySelector('.form');
      if (err) err.scrollIntoView({ block: 'start', behavior: 'smooth' });
    }
  }
  // the values Home Assistant refused, as remarks per field. It names a field of a section only at the end of its text
  // ("... at 'limits.peak'"), and its form shows no remark inside a section: those are said above the form as well.
  _refused(f, errors) {
    const secs = sectionsOf(f.schema), fields = {}, out = {}, said = [];
    for (const x of f.schema || []) for (const y of x.type === 'expandable' ? x.schema || [] : [x]) fields[y.name] = y;
    for (const [key, texts] of Object.entries(errors)) for (const text of [].concat(texts)) {
      const [, short, path] = /^(.*) at '([^']*)'$/.exec(text) || [], name = fields[key] ? key : (path || '').split('.').reverse().find(p => fields[p]);
      if (!name) { said.push(text); continue; }
      const v = ((secs[name] ? (f.data || {})[secs[name]] : f.data) || {})[name], n = (fields[name].selector || {}).number || {}, num = x => x.toLocaleString(this.lang);
      out[name] = v === undefined || v === null || v === '' ? this.t('refused_empty')
        : v < n.min || v > n.max ? this.t('refused_range', { r: `${num(n.min)} – ${num(n.max)}` }) : short || text;
      if (secs[name]) said.push(`${this._label(f, name, secs[name])}: ${out[name]}`);
    }
    return said.length ? { ...out, base: said.join(' ') } : out;
  }
  async _menu(step) {
    const f = this._flow;
    if (!f || !f.id) return;
    this._busy = true; this._render();
    try { this._result(await this._api('POST', `${this._base(f)}/${f.id}`, { next_step_id: step })); } catch (e) { this._msg = { bad: true, text: this.t('err', { e: this._why(e) }) }; }
    this._busy = false; this._render();
  }
  async _delete() {
    const f = this._flow, s = f && this._subs.find(x => x.subentry_id === f.sub);
    if (!s || !window.confirm(this.t('del_q', { n: s.title }))) return;
    this._busy = true; this._render();
    try {
      this._abort();
      await this._hass.callWS({ type: 'config_entries/subentries/delete', entry_id: this._entryId, subentry_id: s.subentry_id });
      await this._loadSubs();
      this._busy = false;
      await this._open('home');
      this._msg = { text: this.t('removed') };
    } catch (e) { this._msg = { bad: true, text: this.t('err', { e: this._why(e) }) }; this._busy = false; }
    this._render();
  }

  // the integration's texts for the open step
  _prefix(f) { return f.kind === 'options' ? `options.step.${f.step}` : `config_subentries.${f.type}.step.${f.step}`; }
  _label(f, name, section) { const p = this._prefix(f); return (section && this.L(`${p}.sections.${section}.data.${name}`)) || this.L(`${p}.data.${name}`) || name; }
  _typeName(type) { return this.L(`config_subentries.${type}.entry_type`) || this.t('t_' + type); }
  _generalName(step) { return this.L(`options.step.init.menu_options.${step}`) || this.L(`options.step.${step}.title`) || step; }

  // the order of the solar surplus: read from HomeEMS, saved with its own command (no reload needed)
  _ws(type, extra) { return this._hass.callWS(Object.assign({ type: `${DOMAIN}/${type}` }, this._entryId ? { entry_id: this._entryId } : {}, extra || {})); }
  _setOrder(info) {
    const items = info.order || [];
    this._order = { items, keys: items.map(i => i.key), start: items.map(i => i.key).join(','), custom: !!info.custom };
  }
  async _openOrder() {
    this._order = null; this._busy = true; this._render();
    const sel = this._sel, ask = () => this._ws(sel === 'gorder' ? 'grid_order' : 'surplus_order');
    // straight after a saved step the integration is still loading: asked again for a moment
    for (let n = 0; this._guide && n < 8; n++) { try { await ask(); break; } catch (e) { await new Promise(r => setTimeout(r, 750)); if (this._sel !== sel) return; } }
    let info, err;
    try { info = await ask(); } catch (e) { err = e; }
    if (this._sel !== sel) return; // another page meanwhile, maybe the other order
    if (err) this._msg = { bad: true, text: this.t('err', { e: this._why(err) }) }; else this._setOrder(info);
    this._busy = false; this._render();
  }
  async _saveOrder(reset) {
    if (!this._order || this._busy) return;
    const sel = this._sel;
    this._busy = true; this._msg = null; this._render();
    try {
      const info = await this._ws(sel === 'gorder' ? 'grid_order_set' : 'surplus_order_set', { order: reset ? null : this._order.keys });
      if (this._sel !== sel) return;
      this._setOrder(info);
      this._msg = { text: this.t('order_saved') };
    } catch (e) {
      if (this._sel !== sel) return;
      this._msg = { bad: true, text: this.t('err', { e: this._why(e) }) };
    }
    this._busy = false; this._render();
  }
  _move(key, by) {
    const k = this._order.keys, i = k.indexOf(key), j = i + by;
    if (i < 0 || j < 0 || j >= k.length) return;
    [k[i], k[j]] = [k[j], k[i]];
    this._render();
    const b = this.shadowRoot.querySelector(`.row[data-key="${key}"] [data-mv="${by}"]`);
    if (b && !b.disabled) b.focus();
  }
  _orderPane() {
    const o = this._order;
    // the same list for both orders: the solar surplus ('order') and the full connection ('gorder')
    const T = k => this.t((this._sel === 'gorder' ? 'g' : '') + k);
    if (!o) return `<h2>${esc(T('order'))}</h2><p class="desc">${esc(this.t('loading'))}</p>`;
    const by = Object.fromEntries(o.items.map(i => [i.key, i]));
    const kind = i => i.kind === 'battery' ? this.t('t_battery') : i.kind === 'ev_charger' ? this.t('t_ev_charger') : this.t('k_' + i.kind);
    const icon = i => ICON[i.kind] || (i.kind === 'battery' ? ICON.battery : ICON.appliance);
    const n = o.keys.length;
    const rows = o.keys.map((k, idx) => { const i = by[k] || { key: k, name: k, kind: '' }; return `<li class="row" data-key="${esc(k)}">
        <span class="hd" title="${esc(this.t('drag'))}" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M9 4a2 2 0 1 1 0 4 2 2 0 0 1 0-4zm6 0a2 2 0 1 1 0 4 2 2 0 0 1 0-4zM9 10a2 2 0 1 1 0 4 2 2 0 0 1 0-4zm6 0a2 2 0 1 1 0 4 2 2 0 0 1 0-4zM9 16a2 2 0 1 1 0 4 2 2 0 0 1 0-4zm6 0a2 2 0 1 1 0 4 2 2 0 0 1 0-4z"/></svg></span>
        <span class="no">${idx + 1}</span><span class="ic">${svg(icon(i))}</span>
        <span class="nm"><b>${esc(i.name)}</b><small>${esc(kind(i))}</small></span>
        <button class="mv" data-mv="-1" aria-label="${esc(this.t('up') + ': ' + i.name)}"${idx === 0 ? ' disabled' : ''}><svg viewBox="0 0 24 24"><path d="M7.4 15.4 12 10.8l4.6 4.6L18 14l-6-6-6 6z"/></svg></button>
        <button class="mv" data-mv="1" aria-label="${esc(this.t('down') + ': ' + i.name)}"${idx === n - 1 ? ' disabled' : ''}><svg viewBox="0 0 24 24"><path d="M7.4 8.6 12 13.2l4.6-4.6L18 10l-6 6-6-6z"/></svg></button>
      </li>`; }).join('');
    const none = this._sel === 'gorder' ? n < 2 : !n;
    return `<h2>${esc(T('order'))}</h2><p class="desc">${esc(T('order_hint'))}</p>
      ${!none ? `<ol class="ord">${rows}</ol>${o.custom ? '' : `<p class="desc sm">${esc(T('order_auto'))}</p>`}` : `<p class="desc">${esc(T('order_none'))}</p>`}
      ${!none ? `<div class="acts"><button class="btn ghost" data-act="odefault"${o.custom ? '' : ' disabled'}>${esc(this.t('order_default'))}</button><span class="sp"></span>
        <button class="btn ghost" data-act="oreset"${this.dirty ? '' : ' disabled'}>${esc(this.t('reset'))}</button>
        <button class="btn pri" data-act="osave"${this.dirty && !this._busy ? '' : ' disabled'}>${esc(this.t('save'))}</button></div>` : ''}`;
  }
  // dragging a row by its handle (mouse, pen and touch alike): the row moves past the middle of its neighbours
  _wireOrder() {
    const list = this.shadowRoot.querySelector('.ord');
    if (!list) return;
    list.querySelectorAll('[data-mv]').forEach(b => b.addEventListener('click', () => this._move(b.closest('.row').dataset.key, Number(b.dataset.mv))));
    list.querySelectorAll('.hd').forEach(h => h.addEventListener('pointerdown', ev => {
      if (ev.button !== undefined && ev.button > 0) return;
      const row = h.closest('.row');
      ev.preventDefault();
      try { h.setPointerCapture(ev.pointerId); } catch (e) { /* the window still hears it */ }
      row.classList.add('drag'); list.classList.add('dragging');
      const y0 = ev.clientY, top0 = row.offsetTop;
      const place = () => (row.style.transform = `translateY(${this._dragY - y0 - (row.offsetTop - top0)}px)`);
      const move = e => {
        this._dragY = e.clientY;
        // past the middle of a neighbour: it changes places (as often as needed for a fast move)
        for (let n = 0; n < 50; n++) {
          const prev = row.previousElementSibling, next = row.nextElementSibling;
          if (prev && e.clientY < prev.getBoundingClientRect().top + prev.offsetHeight / 2) list.insertBefore(row, prev);
          else if (next && e.clientY > next.getBoundingClientRect().top + next.offsetHeight / 2) list.insertBefore(next, row);
          else break;
        }
        place();
      };
      const up = () => {
        window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up);
        this._order.keys = [...list.querySelectorAll('.row')].map(r => r.dataset.key);
        this._render();
      };
      this._dragY = ev.clientY;
      window.addEventListener('pointermove', move); window.addEventListener('pointerup', up); window.addEventListener('pointercancel', up);
    }));
  }
  // the parts, grouped by what they are about; every one of them is on the start page too
  _groups() {
    const g = GROUPS.map(([key, items]) => ({ key, title: this.t(key), items: items.map(x => x.startsWith('g:')
      ? { sel: x, icon: x.slice(2), label: this._generalName(x.slice(2)), about: this.t('a_' + x.slice(2)) }
      : { sel: x, icon: 'order', label: this.t(x), about: this.t('a_' + x) }) }));
    const devs = this._subs.map(s => ({ sel: `s:${s.subentry_id}:${s.subentry_type}`, icon: s.subentry_type, label: s.title, about: this._typeName(s.subentry_type), small: true }));
    g.splice(3, 0, { key: 'devices', title: this.t('devices'), items: [...devs, { sel: 'add', icon: 'add', label: this.t('add'), about: this.t('a_add') }] });
    return g;
  }
  _nav() {
    const on = sel => this._sel === sel || (sel.startsWith('s:') && this._sel.split(':')[1] === sel.split(':')[1] && /^[st]:/.test(this._sel));
    const item = x => `<button class="it${on(x.sel) ? ' on' : ''}" data-sel="${esc(x.sel)}"${on(x.sel) ? ' aria-current="page"' : ''}>
      <span class="ic">${svg(ICON[x.icon] || ICON.appliance)}</span><span class="nm">${esc(x.label)}${x.small ? `<small>${esc(x.about)}</small>` : ''}</span></button>`;
    return `<nav class="side">${item({ sel: 'home', icon: 'home', label: this.t('home') })}
      ${this._groups().map(g => `<div class="grp">${esc(g.title)}</div>${g.items.map(item).join('')}`).join('')}</nav>`;
  }

  // ---- the start page: the smart functions with a switch each, and every part with what is in it
  _smartRows() {
    const T = this._told || {}, v = T.smart, c = setup(this._subs, T);
    if (!v) return null;
    const rows = SMART.map(x => ({ ...x, on: x.is(v), able: !x.when || x.when(c) }));
    const per = (key, list, value, sel) => ({ key, list: (list || []).map(d => ({ name: d.name, sel: sel(d), text: value(d) })) });
    return { rows, devs: [
      per('hard_limit', T.limits, d => d.value == null ? this.t('as_charger') : d.value < 100 ? `${Math.round(d.value)}%` : this.t('off'), d => `s:${d.id}:${d.type}#ev_hard_limit`),
      per('thermal', T.thermals, d => this.t(d.on ? 'on' : 'off'), d => `s:${d.id}:appliance#learn_thermal`)] };
  }
  _smartList() {
    const S = this._smartRows();
    return !S ? `<p class="desc">${esc(this.t('loading'))}</p>` : `<ul class="fn">${S.rows.map(x => `<li class="${x.able ? '' : 'dis'}"><button class="ft" data-sel="g:${x.step}#${x.field}"><b>${esc(this.t('f_' + x.key))}</b><small>${esc(this.t(x.able ? 'f_' + x.key + '_d' : 'f_' + x.key + '_n'))}</small></button>
        <button class="sw${x.on ? ' on' : ''}" role="switch" aria-checked="${x.on}" aria-label="${esc(this.t('f_' + x.key))}" data-smart="${x.key}"${x.able && !this._busy ? '' : ' disabled'}><i></i></button></li>`).join('')}
      ${S.devs.map(g => `<li class="${g.list.length ? '' : 'dis'}"><div class="ft"><b>${esc(this.t('f_' + g.key))}</b><small>${esc(this.t('f_' + g.key + (g.list.length ? '_d' : '_n')))}</small>
        ${g.list.length ? `<span class="chips">${g.list.map(d => `<button class="chip" data-sel="${esc(d.sel)}">${esc(d.name)} <em>${esc(d.text)}</em></button>`).join('')}</span>` : ''}</div></li>`).join('')}</ul>`;
  }
  _homePane() {
    const smart = this._smartList();
    return `${this._gCard()}${this._gCard(true)}<h2>${esc(this.t('smart'))}</h2><p class="desc">${esc(this.t('smart_d'))}</p>${smart}
      <h2 class="sec">${esc(this.t('all'))}</h2>
      ${this._groups().map(g => `<h3>${esc(g.title)}</h3><div class="types">${g.items.map(x => `<button class="ty" data-sel="${esc(x.sel)}"><span class="ic">${svg(ICON[x.icon] || ICON.appliance)}</span><span class="tx">${esc(x.label)}<small>${esc(x.about)}</small></span></button>`).join('')}</div>`).join('')}`;
  }
  // a switch: saved at once with the form it belongs to. What needs a choice first opens that form, with the switch already on.
  async _toggle(key) {
    const x = SMART.find(y => y.key === key), v = this._told && this._told.smart;
    if (!x || !v || this._busy) return;
    const change = x.is(v) ? x.off : x.on;
    this._busy = true; this._msg = null; this._render();
    const flow = { kind: 'options', target: x.step };
    try {
      let r = await this._api('POST', this._base(flow), { handler: this._entryId, show_advanced_options: true });
      flow.id = r.flow_id;
      r = await this._api('POST', `${this._base(flow)}/${flow.id}`, { next_step_id: x.step });
      const data = { ...initialData(r.data_schema), ...change }, need = !x.is(v) && x.need && !data[x.need] ? x.need : null;
      if (!need) {
        const saved = await this._api('POST', `${this._base(flow)}/${flow.id}`, data);
        if (saved.type === 'create_entry') {
          Object.assign(v, change);
          this._msg = { text: this.t('saved') };
          this._busy = false; this._render();
          setTimeout(() => this._tell().then(() => { if (this._sel === 'home' || this._sel === 'guide') this._render(); }), 1500); // reloaded by then
          return;
        }
        r = saved;
      }
      // the form itself, for what is still missing
      this._sel = 'g:' + x.step; this._flow = flow; this._focus = need || x.field;
      await this._needForm();
      this._result(r);
      flow.data = data;
      if (need) this._msg = { text: this.t('choose', { f: this.L(`options.step.${x.step}.data.${need}`) || need }) };
    } catch (e) {
      if (flow.id) this._api('DELETE', `${this._base(flow)}/${flow.id}`).catch(() => {});
      this._flow = null; this._sel = this._guide ? 'guide' : 'home';
      this._msg = { bad: true, text: this.t('err', { e: this._why(e) }) };
    }
    this._busy = false; this._render();
  }

  // ---- the step-by-step setup: the same forms, one after the other, each with its question. How far it is, is kept in
  // this browser; what was filled in is saved per step, as always.
  _gKey(x) { return `homeems-guide-${x ? 'x-' : ''}${this._entryId || ''}`; }
  _gLoad(x) { try { return JSON.parse(localStorage.getItem(this._gKey(x))) || null; } catch (e) { return null; } }
  _gKeep() { try { localStorage.setItem(this._gKey(this._guide.expert), JSON.stringify({ at: this._guide.at, done: this._guide.done })); } catch (e) { /* private window: from the start next time */ } }
  _gAll(x) { return x ? expertSteps(this._subs, id => this._tests(id)) : guideSteps(this._subs); }
  get _gSteps() { return this._gAll(this._guide && this._guide.expert); }
  // the name of a step, and what it is for
  _gName(s) {
    if (s.title) return s.test ? this.t('ex_test', { n: s.title }) : s.title;
    return this._gText(s.key);
  }
  _gText(k, v) { return this.t(this._guide.expert && TEXT.en['ex_' + k] ? 'ex_' + k : 'gd_' + k, v); }
  _gStart(again, expert) {
    if (this.dirty && !window.confirm(this.t('leave_q'))) return;
    const k = !again && this._gLoad(expert);
    if (this._guide) this._gKeep();
    this._guide = { at: 'welcome', done: {}, ...(k || {}), expert: !!expert };
    if (!this._gSteps.some(s => s.key === this._guide.at)) this._guide.at = 'welcome';
    this._gTo(this._guide.at, true);
  }
  _gStop() {
    if (this.dirty && !window.confirm(this.t('leave_q'))) return;
    this._gKeep(); this._guide = null; this._msg = null; this._form = null;
    this._open('home');
  }
  _gTo(key, sure) {
    if (!sure && this.dirty && !window.confirm(this.t('leave_q'))) return;
    const s = this._gSteps.find(x => x.key === key);
    if (!s) return;
    this._guide.at = key; this._gKeep();
    this._msg = null; this._form = null; this._gTop = true;
    this._open(s.sel || 'guide');
  }
  // on to the next step; ``how``: 'ok' (looked at, saved) or 'skip'
  _gNext(how, sure) {
    const g = this._guide, list = this._gSteps, i = list.findIndex(s => s.key === g.at);
    if (!sure && this.dirty && !window.confirm(this.t('leave_q'))) return;
    if (how && !(how === 'skip' && g.done[g.at] === 'ok')) g.done[g.at] = how;
    this._gTo((list[i + 1] || list[i]).key, true);
  }
  _gBack() {
    const list = this._gSteps, i = list.findIndex(s => s.key === this._guide.at);
    // out of the form of a device: to the question it belongs to
    this._gTo(list[list[i].type && this._sel !== 'guide' ? i : Math.max(0, i - 1)].key);
  }
  // the form's button: saved when something changed (or it has a next page, or a field that must be filled is empty)
  _gSubmit() {
    const f = this._flow;
    if (!f || !f.schema) return;
    const more = f.last === false || (f.last == null && MORE.has(f.step));
    if ((f.kind === 'options' ? f.step === f.target : f.sub && this._guide.at.startsWith('dev:')) && !more && !this.dirty && !lacking(f.schema, f.data)) { this._gNext('ok', true); return; }
    this._submit();
  }
  async _gLive() {
    try { this._live = await this._ws('plan'); } catch (e) { this._live = null; }
    if (this._guide && this._guide.at === 'done' && this._sel === 'guide') this._render();
  }
  _gCard(x) {
    const k = this._gLoad(x), all = this._gAll(x), n = all.length - 2, d = k ? Object.keys(k.done || {}).length : 0, fin = k && k.at === 'done';
    return `<div class="gcard"><div><b>${esc(this.t(x ? 'ex_name' : 'gd_name'))}</b><small>${esc(this.t(x ? 'ex_card' : 'gd_card'))}${k && !fin && d ? ' ' + esc(this.t('gd_n', { a: Math.min(n, Math.max(1, all.findIndex(s => s.key === k.at))), b: n })) + '.' : ''}</small></div>
      <button class="btn ${x ? 'ghost' : 'pri'}" data-guide="${fin ? 'again' : 'go'}"${x ? ' data-x="1"' : ''}>${esc(this.t(fin ? 'gd_again' : k && d ? 'gd_go' : 'gd_begin'))}</button></div>`;
  }
  // around every step: how far you are, the question and what it is for
  _gHead() {
    const g = this._guide, list = this._gSteps, i = list.findIndex(s => s.key === g.at), n = list.length - 2, s = list[i];
    const desc = s.title ? this.t(s.test ? 'ex_test_d' : 'ex_dev_d') : this._gText(`${s.key}_d`, { n }), name = this._gText('name');
    const jump = `<details class="gall"><summary>${esc(this.t('gd_all'))}</summary><div>${this._gList()}</div></details>`;
    return `<div class="gtop"><span class="stp">${esc(i > 0 && i <= n ? this.t('gd_n', { a: i, b: n }) : name)}</span><button class="btn ghost" data-guide="stop">${esc(this.t(g.at === 'done' ? 'gd_close' : 'gd_stop'))}</button></div>
      <div class="gbar" role="progressbar" aria-valuemin="0" aria-valuemax="${n}" aria-valuenow="${Math.min(i, n)}" aria-label="${esc(name)}"><i style="width:${(Math.min(i, n + 1) / (n + 1) * 100).toFixed(0)}%"></i></div>
      ${i > 0 && g.at !== 'done' ? jump : ''}<h2 class="gq" tabindex="-1">${esc(this._gName(s))}</h2>${desc ? `<p class="desc">${esc(desc)}</p>` : ''}`;
  }
  _gList() {
    const g = this._guide;
    return this._gSteps.slice(1, -1).map((s, k) => { const v = g.done[s.key] || (s.type && this._subs.some(x => x.subentry_type === s.type) ? 'ok' : '');
      return `<button class="gst ${v}${s.key === g.at ? ' on' : ''}" data-gto="${s.key}"><span class="no">${v === 'ok' ? '✓' : k + 1}</span><span class="nm">${esc(this._gName(s))}</span><small>${esc(this.t(v === 'ok' ? 'gd_ready' : v ? 'gd_skipped' : 'gd_open'))}</small></button>`; }).join('');
  }
  _gActs(right, skip) {
    return `<div class="acts gacts">${this._guide.at === 'welcome' ? '' : `<button class="btn ghost" data-guide="back"${this._busy ? ' disabled' : ''}>‹ ${esc(this.t('gd_back'))}</button>`}<span class="sp"></span>
      ${skip ? `<button class="btn ghost" data-guide="skip"${this._busy ? ' disabled' : ''}>${esc(this.t('gd_skip'))}</button>` : ''}${right}</div>`;
  }
  // under a form or an order of this page
  _gFormActs() {
    const f = this._flow, step = this._gSteps.find(s => s.key === this._guide.at), off = this._busy ? ' disabled' : '', b = (a, l) => `<button class="btn pri" ${a}${off}>${esc(this.t(l))}</button>`;
    if (this._sel === 'order' || this._sel === 'gorder') return [b(this.dirty ? 'data-act="osave"' : 'data-guide="next"', this.dirty ? 'save' : 'gd_next'), false];
    if (this._sel.startsWith('t:')) return [b('data-guide="next"', 'gd_next'), true];
    if (!f || !f.schema) return ['', !step.type];
    const more = f.last === false || (f.last == null && MORE.has(f.step));
    return [b('data-act="save"', more ? 'gd_next' : step.type ? 'save' : 'gd_savenext'), !step.type];
  }
  // the steps without a form of their own: the welcome, a question about a kind of device, the smart functions, the end
  _gPane() {
    const s = this._gSteps.find(x => x.key === this._guide.at), off = this._busy ? ' disabled' : '';
    const go = (what, label, ghost) => `<button class="btn ${ghost ? 'ghost' : 'pri'}" data-guide="${what}"${off}>${esc(this.t(label))}</button>`;
    if (s.key === 'welcome') return `${this._guide.expert ? '' : `<p class="desc">${esc(this.t('ex_more'))} <button class="lnk" data-guide="go" data-x="1">${esc(this.t('ex_go'))}</button></p>`}${this._gActs(go('next', 'gd_begin'))}`;
    if (s.key === 'changed') return this._gChanged() + this._gActs(go('next', 'gd_next'));
    if (s.key === 'smart') return this._smartList() + this._gActs(go('next', 'gd_next'));
    if (s.key === 'done') return this._gDone() + this._gActs(go('stop', 'gd_close'));
    const have = this._subs.filter(x => x.subentry_type === s.type), one = s.type === 'solar' && have.length;
    return `${have.length ? `<p class="desc sm">${esc(this.t('gd_have'))}</p><div class="types">${have.map(x => `<button class="ty" data-gopen="s:${esc(x.subentry_id)}:${esc(s.type)}"${off}><span class="ic">${svg(ICON[s.type])}</span><span class="tx">${esc(x.title)}<small>${esc(this._typeName(s.type))}</small></span></button>`).join('')}${one ? '' : `<button class="ty" data-gopen="new:${s.type}"${off}><span class="ic">${svg(ICON.add || ICON[s.type])}</span><span class="tx">${esc(this.t('gd_more'))}</span></button>`}</div>` : ''}
      ${this._gActs(have.length ? go('next', 'gd_next')
        : `${go('skip', 'gd_no', true)}<button class="btn pri" data-gopen="new:${s.type}"${off}>${esc(this.t('gd_yes'))}</button>`)}`;
  }
  // a value as it reads: on and off, a choice by its name, a number in the user's way
  _value(v, name, select) {
    if (typeof v === 'boolean') return this.t(v ? 'on' : 'off');
    const key = (select && select.translation_key) || name, own = this.L(`selector.${key}.options.${v}`);
    if (own) return own;
    return typeof v === 'number' ? v.toLocaleString(this.lang, { maximumFractionDigits: 4 }) : String(v);
  }
  // under a field of the detailed setup: its default, what it may be, and its own name
  _spec(s) {
    const d = ((this._told || {}).defaults || {})[s.name], n = (s.selector || {}).number, unit = n && n.unit_of_measurement ? ` ${n.unit_of_measurement}` : '', num = v => Number(v).toLocaleString(this.lang);
    return [d !== undefined && d !== null && !Array.isArray(d) ? this.t('ex_def', { v: this._value(d, s.name, (s.selector || {}).select) + unit }) : '',
      n && n.min !== undefined && n.max !== undefined ? `${num(n.min)} – ${num(n.max)}${unit}` : '', s.name].filter(Boolean).join(' · ');
  }
  // everything that differs from its default, per part
  _changedList() {
    const T = this._told || {}, out = [];
    for (const c of T.changed || []) {
      const sub = c.id && this._subs.find(s => s.subentry_id === c.id);
      if (c.id && !sub) continue;
      const kind = (T.kinds || {})[c.id], hits = (this._idx || []).filter(x => x.field === c.field && (sub ? x.type === sub.subentry_type && (x.type !== 'appliance' || !kind || x.step === kind) : x.kind === 'options'));
      if (!hits.length || Array.isArray(c.value)) continue; // no field of a form (any more), or a colour
      const x = hits[0], at = sub ? `s:${c.id}:${sub.subentry_type}` : x.step;
      out.push({ at, part: sub ? sub.title : this._generalName(x.step.slice(2)), field: c.field, label: x.label, value: this._value(c.value, c.field), def: this._value(c.default, c.field) });
    }
    return out;
  }
  _gChanged() {
    if (!this._idx || this._idxLang !== this.lang) {
      const again = () => { if (this._guide && this._guide.at === 'changed') this._render(); };
      this._loadIndex().then(() => (this._idxLang === this.lang ? again() : setTimeout(again, 3000))); // not all of it was read: tried again
      return `<p class="desc">${esc(this.t('loading'))}</p>`;
    }
    const list = this._changedList(), parts = [...new Set(list.map(x => x.at))];
    if (!list.length) return `<p class="desc">${esc(this.t('ex_same'))}</p>`;
    return parts.map(p => { const rows = list.filter(x => x.at === p);
      return `<h3>${esc(rows[0].part)}</h3><div class="glist">${rows.map(x => `<button class="gst" data-gchg="${esc(`${x.at}#${x.field}`)}"><span class="nm">${esc(x.label)}<small class="df">${esc(this.t('ex_def', { v: x.def }))}</small></span><b>${esc(x.value)}</b></button>`).join('')}</div>`; }).join('');
  }
  _gDone() {
    const d = this._live, L = (d && d.live) || {}, num = (v, dig = 0) => Number(v).toLocaleString(this.lang, { maximumFractionDigits: dig }), W = v => v == null ? null : `${num(v)} W`;
    const row = (step, label, v) => `<button class="gst" data-gto="${step}"><span class="nm">${esc(this.t(label))}</span><b class="${v == null ? 'none' : ''}">${esc(v ?? this.t('gd_l_none'))}</b></button>`;
    const has = t => this._subs.some(x => x.subentry_type === t);
    const rows = !d ? '' : row('meters', 'gd_l_grid', W(L.grid_w ?? d.grid_w)) + (has('solar') ? row('solar', 'gd_l_solar', W(L.solar_w)) : '')
      + (has('battery') ? row('battery', 'gd_l_battery', d.battery && d.battery.soc != null ? `${num(d.battery.soc)}%` : null) : '')
      + row('tariff', 'gd_l_price', d.import_price == null ? null : `${num(d.import_price, 3)} ${d.currency || ''}`) + row('planning', 'gd_l_plan', this.t(d.valid ? 'gd_l_ok' : 'gd_l_wait'));
    return `<h3>${esc(this.t('gd_live'))}</h3>${rows ? `<div class="glist">${rows}</div><p class="desc sm">${esc(this.t('gd_live_n'))}</p>` : `<p class="desc sm">${esc(this.t('gd_busy'))}</p>`}
      <h3>${esc(this.t('gd_all'))}</h3><div class="glist">${this._gList()}</div><p class="desc sm">${esc(this.t('gd_tests'))}</p>`;
  }
  _gWire(root) {
    root.querySelectorAll('[data-guide]').forEach(b => b.addEventListener('click', () => ({ go: () => this._gStart(false, !!b.dataset.x), again: () => this._gStart(true, !!b.dataset.x), stop: () => this._gStop(),
      back: () => this._gBack(), next: () => this._gNext('ok'), skip: () => this._gNext('skip') })[b.dataset.guide]()));
    root.querySelectorAll('[data-gto]').forEach(b => b.addEventListener('click', () => this._gTo(b.dataset.gto)));
    root.querySelectorAll('[data-gchg]').forEach(b => b.addEventListener('click', () => {
      const s = this._gSteps.find(x => x.sel === b.dataset.gchg.split('#')[0]);
      if (!s) return;
      this._guide.at = s.key; this._gKeep(); this._msg = null; this._form = null; this._open(b.dataset.gchg);
    }));
    root.querySelectorAll('[data-gopen]').forEach(b => b.addEventListener('click', () => { this._msg = null; this._gTop = true; this._open(b.dataset.gopen); }));
    if (this._gTop && this._guide && !this._busy) { // a new step starts at its top, also for who does not see the screen
      this._gTop = false;
      const q = root.querySelector('.gq'); if (q) q.focus({ preventScroll: true });
      const y = this.getBoundingClientRect().top; if (y < 0) window.scrollBy(0, y - 90);
    }
  }

  // ---- search: every field of every form, by its name, its explanation and its section
  _loadIndex() {
    if (this._idxLang !== this.lang) { this._idxLang = this.lang; this._idxRead = this._readIndex(); }
    return this._idxRead;
  }
  async _readIndex() {
    const all = {};
    let failed = false;
    for (const category of ['options', 'config_subentries']) {
      try { Object.assign(all, (await this._hass.callWS({ type: 'frontend/get_translations', language: this.lang, category, integration: [DOMAIN] })).resources); } catch (e) { failed = true; }
    }
    const idx = indexOf(all);
    if (idx.length || !failed) this._idx = idx;
    if (failed) this._idxLang = null; // the next search reads it again; until then there is less to find
  }
  _find(q) {
    const T = this._told || {}, out = [], words = norm(q).split(/\s+/).filter(Boolean);
    if (!words.length) return out;
    const add = (sel, label, where, help) => {
      const a = norm(label), b = norm(where), c = norm(help);
      if (!words.every(w => a.includes(w) || b.includes(w) || c.includes(w))) return;
      out.push({ sel, label, where, n: words.reduce((k, w) => k + (a.startsWith(w) ? 5 : a.includes(w) ? 3 : b.includes(w) ? 1 : 0), 0) });
    };
    for (const g of this._groups()) for (const x of g.items) add(x.sel, x.label, g.title, x.about);
    for (const s of this._subs) if (this._tests(s.subentry_id)) add(`t:${s.subentry_id}:${s.subentry_type}`, this.t('tests'), s.title, this.t('tests_w'));
    for (const x of this._idx || []) {
      if (x.kind === 'options') { add(`${x.step}#${x.field}`, x.label, this._generalName(x.step.slice(2)) + (x.section ? ` › ${x.section}` : ''), x.help); continue; }
      const devs = this._subs.filter(s => s.subentry_type === x.type && (x.type !== 'appliance' || !(T.kinds || {})[s.subentry_id] || T.kinds[s.subentry_id] === x.step));
      for (const s of devs) add(`s:${s.subentry_id}:${x.type}#${x.field}`, x.label, s.title + (x.section ? ` › ${x.section}` : ''), x.help);
      if (!devs.length && !this._subs.some(s => s.subentry_type === x.type)) add(`new:${x.type}`, x.label, this.t('f_new', { t: this._typeName(x.type) }), x.help);
    }
    const seen = new Set();
    return out.sort((a, b) => b.n - a.n || a.label.localeCompare(b.label)).filter(x => { const k = `${x.sel}|${x.label}|${x.where}`; return seen.has(k) ? false : seen.add(k); }).slice(0, 40);
  }
  _drawFound() {
    const box = this.shadowRoot.querySelector('.res'), q = this._q || '';
    if (!box) return;
    box.hidden = !q.trim();
    if (box.hidden) { box.innerHTML = ''; return; }
    const list = this._find(q);
    box.innerHTML = list.length ? list.map(x => `<button data-hit="${esc(x.sel)}"><b>${esc(x.label)}</b><small>${esc(x.where)}</small></button>`).join('') : `<p>${esc(this._idx ? this.t('f_none', { q }) : this.t('loading'))}</p>`;
    box.querySelectorAll('[data-hit]').forEach(b => b.addEventListener('click', () => { this._q = ''; this._pick(b.dataset.hit); }));
  }
  _wireFind() {
    const i = this.shadowRoot.querySelector('.find input');
    if (!i) return;
    i.addEventListener('focus', () => this._loadIndex().then(() => this._drawFound()));
    i.addEventListener('input', () => { this._q = i.value; this._drawFound(); if (!this._idx) this._loadIndex().then(() => this._drawFound()); });
    i.addEventListener('keydown', ev => {
      if (ev.key === 'Escape') { this._q = i.value = ''; this._drawFound(); }
      const first = this.shadowRoot.querySelector('.res button');
      if (ev.key === 'Enter' && first) first.click();
      if (ev.key === 'ArrowDown' && first) { ev.preventDefault(); first.focus(); }
    });
    if (this._q) this._drawFound();
  }
  // the field that was looked for: brought into view and marked for a moment (the form may still be drawing)
  _toField(n = 0) {
    const name = this._focus, form = this._form;
    if (!name || !form) return;
    const el = fieldIn(form, name);
    if (el) {
      this._focus = null;
      el.scrollIntoView({ block: 'center', behavior: 'smooth' });
      el.style.borderRadius = '10px'; el.style.transition = 'box-shadow .4s'; el.style.boxShadow = '0 0 0 3px var(--primary-color)';
      setTimeout(() => { el.style.boxShadow = 'none'; }, 2200);
    } else if (n < 12) setTimeout(() => this._toField(n + 1), 150);
    else this._focus = null;
  }

  // ---- measuring and testing a device: with its settings, as it changes how HomeEMS uses it
  _tests(id) {
    const s = this._subs.find(x => x.subentry_id === id), T = (this._told || {}).tests;
    if (!s || !T) return null;
    const dev = s.subentry_type === 'battery' || s.subentry_type === 'solar' ? s.subentry_type : id;
    return T.includes(dev) ? dev : null;
  }
  _tabs(id, type, tests) {
    if (this._guide || !this._tests(id)) return '';
    return `<div class="tabs" role="tablist">${[['s', 'settings_t'], ['t', 'tests']].map(([k, l]) => `<button role="tab" aria-selected="${tests === (k === 't')}" class="${tests === (k === 't') ? 'on' : ''}" data-sel="${k}:${esc(id)}:${esc(type)}">${esc(this.t(l))}</button>`).join('')}</div>`;
  }
  _testPane() {
    const [, id, type] = this._sel.split(':'), s = this._subs.find(x => x.subentry_id === id);
    if (!s) return '';
    return `<h2><span class="ic">${svg(ICON[type] || ICON.appliance)}</span>${esc(s.title)}<small>${esc(this._typeName(type))}</small></h2>${this._tabs(id, type, true)}
      <p class="desc">${esc(this.t('tests_d'))}</p><div class="tst"></div>`;
  }
  _testCards(host) {
    const id = this._sel.split(':')[1], dev = this._tests(id);
    if (!dev) return;
    if (this._testFor !== id) {
      this._testFor = id;
      const make = (tag, conf) => {
        if (!customElements.get(tag)) return null;
        const el = document.createElement(tag);
        el._navy = this._navy; el._inPanel = true;
        el.setConfig({ ...(this._entryId ? { entry_id: this._entryId } : {}), ...conf });
        el.hass = this._hass;
        return el;
      };
      this._testEls = [dev === 'battery' && make('homeems-efficiency-card', { details: true, hide_missing: true, open: true }), make('homeems-response-card', { device: dev, open: true })].filter(Boolean);
    }
    host.append(...this._testEls);
  }

  _pane() {
    if (this._sel === 'guide') return this._guide ? this._gPane() : '';
    if (this._sel === 'home') return this._homePane();
    if (this._sel.startsWith('t:')) return this._testPane();
    if (this._sel === 'order' || this._sel === 'gorder') return this._orderPane();
    if (this._sel === 'add') {
      // one of each kind for solar and battery: not offered again once there
      const one = new Set(['solar']), have = new Set(this._subs.map(s => s.subentry_type));
      return `<h2>${esc(this.t('add_t'))}</h2><p class="desc">${esc(this.t('add_hint'))}</p>
        <div class="types">${TYPES.filter(t => !(one.has(t) && have.has(t))).map(t => `<button class="ty" data-sel="new:${t}"><span class="ic">${svg(ICON[t])}</span>${esc(this._typeName(t))}</button>`).join('')}</div>`;
    }
    const f = this._flow;
    if (!f) return this._msg ? '' : `<p class="desc">${esc(this.t('loading'))}</p>`;
    if (!f.step) return `<p class="desc">${esc(this.t('loading'))}</p>`;
    const p = this._prefix(f), ph = f.placeholders;
    const sub = f.sub && this._subs.find(s => s.subentry_id === f.sub);
    const title = sub ? sub.title : (f.kind === 'options' ? (this.L(`${p}.title`) || this._generalName(f.step)) : (this.L(`${p}.title`) || this._typeName(f.type)));
    const desc = this.L(`${p}.description`, ph), tabs = sub ? this._tabs(sub.subentry_id, f.type, false) : '';
    let body;
    if (f.menu && !f.schema) {
      body = `<div class="types">${f.menu.map(o => `<button class="ty" data-menu="${esc(o)}">${esc(this.L(`${p}.menu_options.${o}`) || o)}</button>`).join('')}</div>`;
    } else {
      const next = f.last === false || (f.last == null && MORE.has(f.step));
      body = `<div class="form"></div>${ALL_DEFAULT.has(f.step) && f.kind === 'options' && (this._told || {}).defaults ? `<button class="btn ghost dflt" data-act="defaults">${esc(this.t('ex_dflt'))}</button>` : ''}
        <div class="acts">
          ${sub && !this._guide ? `<button class="btn del" data-act="del">${esc(this.t('del'))}</button>` : ''}
          <span class="sp"></span>
          <button class="btn ghost" data-act="reset"${this._changed ? '' : ' disabled'}>${esc(this.t('reset'))}</button>
          <button class="btn pri" data-act="save"${this._busy ? ' disabled' : ''}>${esc(this.t(next ? 'next' : 'save'))}</button>
        </div>`;
    }
    return `<h2>${sub ? `<span class="ic">${svg(ICON[f.type] || ICON.appliance)}</span>` : ''}${esc(title)}${sub ? `<small>${esc(this._typeName(f.type))}</small>` : ''}</h2>
      ${f.kind === 'options' && f.step !== f.target && f.step !== 'init' ? `<div class="stp">${esc(this.L(`${p}.title`) || f.step)}</div>` : ''}
      ${tabs}${desc ? `<div class="desc md"></div>` : ''}${body}${f.kind === 'options' && f.step === 'notify' ? '<div class="logs"></div>' : ''}`;
  }
  // the files of the technical log, under the form it is turned on with
  async _logs(host) {
    let r = null;
    try { r = await this._ws('tech_log'); } catch (e) { return; } // an older HomeEMS still running
    if (!host.isConnected || !(r.on || r.days.length)) return;
    const l = this.lang === 'nl' ? 'nl' : 'en', now = new Date(), today = new Date(now - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    const name = d => new Date(`${d}T12:00:00`).toLocaleDateString(l, { weekday: 'long', day: 'numeric', month: 'long' });
    const size = b => b < 1e6 ? `${Math.max(1, Math.round(b / 1000))} kB` : `${(b / 1e6).toLocaleString(l, { maximumFractionDigits: 1 })} MB`;
    host.innerHTML = `<h2 class="sec">${esc(this.t('log_h'))}</h2><p class="desc">${esc(this.t(r.days.length ? 'log_d' : 'log_none'))}</p>
      <ul class="fn">${r.days.map(d => `<li><span class="ft"><b>${esc(name(d.day))}</b><small>${esc(size(d.bytes))}${d.day === today ? ` · ${esc(this.t('log_today'))}` : ''}</small></span>
        <button class="btn ghost" data-log="${esc(d.day)}" aria-label="${esc(`${this.t('log_dl')}: ${name(d.day)}`)}">${esc(this.t('log_dl'))}</button></li>`).join('')}</ul><div class="lmsg" role="status"></div>`;
    host.querySelectorAll('[data-log]').forEach(b => b.addEventListener('click', async () => {
      const day = b.dataset.log, msg = host.querySelector('.lmsg');
      b.disabled = true; msg.innerHTML = '';
      try {
        const res = await this._hass.fetchWithAuth(`/api/homeems/log/${r.entry_id}/${day}.log`);
        if (!res.ok) throw new Error(String(res.status));
        const url = URL.createObjectURL(await res.blob()), a = document.createElement('a');
        a.href = url; a.download = `homeems-${day}.log`; document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 10000);
      } catch (e) { msg.innerHTML = `<div class="msg bad">${esc(this.t('log_e', { e: this._why(e) }))}</div>`; }
      b.disabled = false;
    }));
  }
  _render() {
    const root = this.shadowRoot;
    const keepScroll = root.querySelector('.pane') ? root.querySelector('.pane').scrollTop : 0;
    const keepSide = root.querySelector('.side') ? root.querySelector('.side').scrollLeft : 0;
    if (this._fatal) {
      root.innerHTML = `<style>${CSS}</style><div class="wrap"><div class="card msg bad">${esc(this._fatal)}</div></div>`;
      return;
    }
    root.innerHTML = `<style>${CSS}</style><div class="wrap">
      ${this._guide ? '' : `<div class="find"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15.5 14h-.8l-.3-.3a6.5 6.5 0 1 0-.7.7l.3.3v.8l5 5 1.5-1.5zm-6 0a4.5 4.5 0 1 1 0-9 4.5 4.5 0 0 1 0 9z"/></svg>
        <input type="search" autocomplete="off" placeholder="${esc(this.t('find'))}" aria-label="${esc(this.t('find'))}" value="${esc(this._q || '')}"><div class="res" hidden></div></div>`}
      <div class="lay${this._guide ? ' gd' : ''}">${this._guide ? '' : this._nav()}<section class="card pane">
        ${this._guide ? this._gHead() : ''}
        ${this._msg ? `<div class="msg${this._msg.bad ? ' bad' : ' ok'}" role="status">${esc(this._msg.text)}</div>` : ''}
        ${this._busy ? '<div class="prog"><i></i></div>' : ''}
        ${this._pane()}${this._guide && this._sel !== 'guide' ? this._gActs(...this._gFormActs()) : ''}
      </section></div></div>`;
    root.querySelectorAll('[data-sel]').forEach(b => b.addEventListener('click', () => this._pick(b.dataset.sel)));
    root.querySelectorAll('[data-menu]').forEach(b => b.addEventListener('click', () => this._menu(b.dataset.menu)));
    root.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', () => {
      const a = b.dataset.act;
      if (a === 'save') { if (this._guide) this._gSubmit(); else this._submit(); }
      else if (a === 'del') this._delete();
      else if (a === 'reset') { const f = this._flow; if (f) { f.data = JSON.parse(f.start); this._form = null; this._render(); } }
      else if (a === 'defaults') this._toDefaults();
      else if (a === 'osave') this._saveOrder(false);
      else if (a === 'odefault') this._saveOrder(true);
      else if (a === 'oreset') { this._order.keys = this._order.start.split(','); this._render(); }
    }));
    root.querySelectorAll('[data-smart]').forEach(b => b.addEventListener('click', () => this._toggle(b.dataset.smart)));
    this._wireOrder(); this._wireFind(); this._gWire(root);
    const tst = root.querySelector('.tst');
    if (tst) this._testCards(tst);
    const logs = root.querySelector('.logs');
    if (logs) this._logs(logs);
    const f = this._flow;
    const md = root.querySelector('.desc.md');
    if (md && f) {
      const text = this.L(`${this._prefix(f)}.description`, f.placeholders);
      if (customElements.get('ha-markdown')) { const m = document.createElement('ha-markdown'); m.breaks = true; m.content = text; md.appendChild(m); }
      else md.textContent = text;
    }
    const host = root.querySelector('.form');
    if (host && f && f.schema) {
      host.appendChild(this._makeForm(f));
      if (this._focus && !this._form._has(this._focus)) { // hidden by a choice in this form (or in a later step)
        const at = f.kind === 'options' ? `options.step.${f.step}` : null, name = this._focus, x = (this._idx || []).find(y => y.field === name);
        const label = (at && this.L(`${at}.data.${name}`)) || (x && x.label);
        this._focus = null;
        if (label && !MORE.has(f.step)) host.insertAdjacentHTML('beforebegin', `<div class="msg ok">${esc(this.t('f_hidden', { f: label }))}</div>`);
      } else if (this._focus) this._toField();
    }
    const pane = root.querySelector('.pane');
    if (pane) pane.scrollTop = keepScroll;
    // narrow: the tabs scroll sideways; the chosen one stays in view
    const side = root.querySelector('.side'), on = root.querySelector('.it.on');
    if (side) {
      side.scrollLeft = keepSide;
      if (on && side.scrollWidth > side.clientWidth + 1) {
        const l = on.offsetLeft - side.offsetLeft, r = l + on.offsetWidth;
        if (l < side.scrollLeft || r > side.scrollLeft + side.clientWidth) side.scrollLeft = Math.max(0, l - (side.clientWidth - on.offsetWidth) / 2);
      }
    }
  }
  // the charger this form is about (or the one its car is at): too little sun now, for the curve
  _sunNow(id) {
    const S = window.__homeemsStore;
    if (!id || !S || !this._hass) return null;
    if (Date.now() - (S.lastFetch[S.key(this._entryId)] || 0) > 1900) S.fetch(this._hass, this._entryId); // it may be over in 20 seconds
    const d = S.data[S.key(this._entryId)], c = ((d && d.chargers) || []).find(x => x.id === id || x.car_id === id), x = c && c.sun_low;
    if (!c || c.sun_has === undefined) return null;
    return x ? { state: 'short', w: x.w, used: x.used, then: x.then, left: (x.until - d.now - (Date.now() - S.lastFetch[S.key(this._entryId)])) / 1000 } : { state: c.sun_has ? 'ok' : 'off' };
  }
  // every field of the form shown to its default (saved only with the button, as any change)
  _toDefaults() {
    const f = this._flow, D = (this._told || {}).defaults;
    if (!f || !f.schema || !D) return;
    const set = (list, data) => { const out = { ...data }; for (const x of list) {
      if (x.type === 'expandable') out[x.name] = set(x.schema || [], out[x.name] || {});
      else if (D[x.name] !== undefined && D[x.name] !== null) out[x.name] = x.selector && x.selector.select ? String(D[x.name]) : D[x.name]; } return out; };
    f.data = set(f.schema, f.data); this._form = null; this._render();
  }
  _makeForm(f) {
    if (this._form && this._form._flow === f) { this._form.data = f.data; this._form.error = f.errors; this._form._fit(); return this._form; }
    const form = document.createElement('ha-form');
    const p = this._prefix(f), secs = sectionsOf(f.schema);
    const errBase = f.kind === 'options' ? 'options.error' : `config_subentries.${f.type}.error`;
    const all = this._guide && this._guide.expert; // the detailed setup: every section open, every field with its details
    form._flow = f;
    form.hass = this._hass;
    // opened: the section of the field looked for, and those of the fields with a remark
    const open = this._focus && secs[this._focus], bad = Object.keys(f.errors || {}).map(k => secs[k]);
    form._has = n => (form._fields || []).some(x => x.name === n || (x.schema || []).some(y => y.name === n));
    const names = s => JSON.stringify(s.map(x => [x.name, (x.schema || []).map(y => y.name)]));
    // what is clearer to see than to read is drawn (homeems-graphics.js); not loaded: plain fields
    const subs = new Set(), G = window.__homeemsGraphics, own = this;
    const drawn = s => G ? G.withGraphics(s, { subs, live: () => this._sunNow(f.sub), step: f.step, data: () => f.data, errors: f.errors, error: x => own.L(`${errBase}.${x}`, f.placeholders) || x, label: x => form.computeLabel(x), help: x => form.computeHelper(x) }) : s;
    const fit = () => { // only when the fields change: a new schema draws the form again
      const s = shown(f.kind === 'options' ? f.step : f.type, f.schema, f.data, f.errors, setup(this._subs, this._told)), k = names(s) + JSON.stringify(f.errors || {});
      if (k !== form._shown) { form._shown = k; form._fields = s; form.schema = drawn(s.map(x => x.type === 'expandable' && (all || x.name === open || bad.includes(x.name)) ? { ...x, expanded: true } : x)); }
    };
    form.data = f.data;
    form.error = f.errors;
    form.disabled = false;
    form.computeLabel = (s) => {
      if (s.type === 'expandable') return this.L(`${p}.sections.${s.name}.name`) || s.name;
      return this._label(f, s.name, secs[s.name]);
    };
    form.computeHelper = (s) => {
      if (s.type === 'expandable') return this.L(`${p}.sections.${s.name}.description`);
      const sec = secs[s.name], help = (sec && this.L(`${p}.sections.${sec}.data_description.${s.name}`)) || this.L(`${p}.data_description.${s.name}`);
      return all ? [help, this._spec(s)].filter(Boolean).join(' — ') : help;
    };
    form.computeError = (err) => this.L(`${errBase}.${err}`, f.placeholders) || err;
    form.localizeValue = (key) => this.L(`selector.${key}`);
    form._fit = fit;
    fit();
    form.addEventListener('value-changed', ev => {
      f.data = ev.detail.value;
      form.data = f.data;
      fit();
      subs.forEach(draw => draw());
      const reset = this.shadowRoot.querySelector('[data-act=reset]');
      if (reset) reset.disabled = !this._changed;
    });
    this._form = form;
    return form;
  }
}

const CSS = `
  :host{display:block}
  .wrap{max-width:1200px;margin:0 auto}
  .find{position:relative;margin:0 0 14px} .find>svg{position:absolute;left:14px;top:12px;width:22px;height:22px;fill:var(--secondary-text-color);pointer-events:none}
  .find input{width:100%;box-sizing:border-box;font:inherit;font-size:16px;color:var(--primary-text-color);background:var(--ha-card-background,var(--card-background-color,#fff));
    border:1px solid var(--divider-color,rgba(127,127,127,.2));border-radius:14px;padding:12px 14px 12px 46px;outline:none} .find input:focus{border-color:var(--primary-color)}
  .res{position:absolute;z-index:5;left:0;right:0;top:calc(100% + 6px);max-height:min(60vh,460px);overflow:auto;border-radius:14px;padding:6px;box-shadow:0 12px 36px rgba(0,0,0,.35);
    background:var(--ha-card-background,var(--card-background-color,#fff));border:1px solid var(--divider-color,rgba(127,127,127,.2))} .res[hidden]{display:none}
  .res button{display:block;width:100%;border:0;background:none;color:var(--primary-text-color);font:inherit;font-size:15px;text-align:left;padding:9px 12px;border-radius:10px;cursor:pointer}
  .res button:hover,.res button:focus{background:var(--secondary-background-color,rgba(127,127,127,.12));outline:none} .res b{font-weight:600;display:block} .res small{color:var(--secondary-text-color);font-size:13px} .res p{margin:10px 12px;color:var(--secondary-text-color)}
  h2.sec{margin-top:28px} h3{margin:18px 0 0;font-size:13px;font-weight:600;color:var(--secondary-text-color)}
  .fn{list-style:none;margin:6px 0 0;padding:0} .fn li{display:flex;align-items:center;gap:16px;padding:12px 0;border-top:1px solid var(--divider-color,rgba(127,127,127,.2))} .fn li:first-child{border-top:0}
  .ft{flex:1;min-width:0;border:0;background:none;padding:0;color:inherit;font:inherit;text-align:left} button.ft{cursor:pointer} button.ft:hover b{color:var(--primary-color)}
  .ft b{display:block;font-size:15.5px;font-weight:600;color:var(--primary-text-color)} .ft small{display:block;font-size:13.5px;line-height:1.4;color:var(--secondary-text-color);margin-top:2px} .fn .dis b{opacity:.55}
  .sw{flex:none;width:51px;height:31px;border-radius:999px;border:0;background:rgba(127,127,127,.35);position:relative;cursor:pointer;padding:0;transition:background .2s} .sw i{position:absolute;left:2px;top:2px;width:27px;height:27px;border-radius:50%;background:#fff;box-shadow:0 2px 5px rgba(0,0,0,.25);transition:transform .2s}
  .sw.on{background:var(--success-color,#34c759)} .sw.on i{transform:translateX(20px)} .sw[disabled]{opacity:.45;cursor:default} .sw:focus-visible,.ft:focus-visible,.chip:focus-visible{outline:2px solid var(--primary-color);outline-offset:2px}
  .chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:9px} .chip{border:0;border-radius:999px;background:var(--secondary-background-color,rgba(127,127,127,.12));color:var(--primary-text-color);font:inherit;font-size:13.5px;padding:7px 13px;cursor:pointer} .chip em{font-style:normal;color:var(--primary-color);font-weight:600;margin-left:4px}
  .tabs{display:inline-flex;padding:2px;border-radius:10px;background:var(--secondary-background-color,rgba(127,127,127,.14));margin:8px 0 14px} .tabs button{border:0;background:none;color:var(--primary-text-color);font:inherit;font-size:14px;padding:7px 16px;border-radius:8px;cursor:pointer}
  .tabs button.on{background:var(--ha-card-background,var(--card-background-color,#fff));font-weight:600;box-shadow:0 1px 4px rgba(0,0,0,.2)} .tst{display:flex;flex-direction:column;gap:16px;--ha-card-background:var(--secondary-background-color)}
  .ty .tx{min-width:0} .ty small{display:block;font-weight:400;font-size:12.5px;line-height:1.35;color:var(--secondary-text-color);margin-top:2px}
  .lay{display:grid;grid-template-columns:260px minmax(0,1fr);gap:16px;align-items:start}
  .card{background:var(--ha-card-background,var(--card-background-color,#fff));border-radius:var(--ha-card-border-radius,16px);
    border:var(--ha-card-border-width,1px) solid var(--ha-card-border-color,var(--divider-color,rgba(127,127,127,.2)));box-shadow:var(--ha-card-box-shadow,none)}
  .side{position:sticky;top:12px;display:flex;flex-direction:column;gap:2px;padding:8px;
    background:var(--ha-card-background,var(--card-background-color,#fff));border-radius:var(--ha-card-border-radius,16px);
    border:var(--ha-card-border-width,1px) solid var(--ha-card-border-color,var(--divider-color,rgba(127,127,127,.2)))}
  .grp{font-size:11.5px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--secondary-text-color);padding:12px 10px 4px}
  .grp:first-child{padding-top:4px}
  .it{display:flex;align-items:center;gap:10px;width:100%;border:0;background:none;color:var(--primary-text-color);font:inherit;font-size:14.5px;
    text-align:left;padding:8px 10px;border-radius:10px;cursor:pointer;min-height:40px}
  .it:hover{background:var(--secondary-background-color,rgba(127,127,127,.1))}
  .it.on{background:rgba(var(--rgb-primary-color,3,169,244),.14);color:var(--primary-color);font-weight:600}
  .it .nm{display:flex;flex-direction:column;min-width:0}
  .it .nm small{font-size:12px;font-weight:400;color:var(--secondary-text-color)}
  .it .nm{line-height:1.25;overflow-wrap:anywhere} .it .nm small{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .ic{display:inline-flex;flex:none}
  .ic svg{width:20px;height:20px;fill:currentColor}
  .it .ic{width:32px;height:32px;border-radius:9px;align-items:center;justify-content:center;background:var(--secondary-background-color,rgba(127,127,127,.12))}
  .it.on .ic{background:rgba(var(--rgb-primary-color,3,169,244),.18)}
  .pane{padding:20px 24px 24px;min-height:300px;position:relative}
  h2{display:flex;align-items:center;gap:10px;margin:0 0 6px;font-size:20px;font-weight:600;color:var(--primary-text-color);flex-wrap:wrap}
  h2 small{font-size:13px;font-weight:500;color:var(--secondary-text-color);background:var(--secondary-background-color,rgba(127,127,127,.12));padding:2px 9px;border-radius:999px}
  .stp{font-size:13px;font-weight:600;color:var(--primary-color);margin:-2px 0 6px}
  .desc{color:var(--secondary-text-color);font-size:14px;line-height:1.5;margin:0 0 14px}
  .form{margin-top:8px}
  .acts{display:flex;align-items:center;gap:10px;margin-top:20px;padding-top:16px;border-top:1px solid var(--divider-color,rgba(127,127,127,.2));flex-wrap:wrap}
  .acts .sp{flex:1}
  .btn{font:inherit;font-size:14px;font-weight:600;border-radius:999px;padding:9px 18px;cursor:pointer;border:0}
  .btn.pri{background:var(--primary-color);color:var(--text-primary-color,#fff)}
  .btn.ghost{background:none;color:var(--primary-color)} .btn.ghost[disabled]{color:var(--disabled-text-color,#999);cursor:default}
  .btn.del{background:none;color:var(--error-color,#db4437);padding-left:4px}
  .btn[disabled]{opacity:.6;cursor:default}
  .ord{list-style:none;margin:8px 0 0;padding:0;display:flex;flex-direction:column;gap:8px}
  .row{display:flex;align-items:center;gap:10px;padding:8px 8px 8px 4px;border-radius:12px;background:var(--secondary-background-color,rgba(127,127,127,.1));
    border:1px solid transparent;position:relative}
  .row.drag{z-index:2;border-color:var(--primary-color);box-shadow:0 6px 20px rgba(0,0,0,.25);background:var(--ha-card-background,var(--card-background-color,#fff))}
  .ord.dragging .row:not(.drag){transition:transform .12s}
  .hd{display:flex;align-items:center;justify-content:center;width:32px;height:40px;cursor:grab;touch-action:none;color:var(--secondary-text-color);flex:none}
  .row.drag .hd{cursor:grabbing}
  .hd svg{width:20px;height:20px;fill:currentColor}
  .row .no{width:22px;height:22px;border-radius:999px;background:var(--primary-color);color:var(--text-primary-color,#fff);font-size:12px;font-weight:700;
    display:flex;align-items:center;justify-content:center;flex:none}
  .row .ic{color:var(--primary-color)}
  .row .nm{flex:1;min-width:0;display:flex;flex-direction:column}
  .row .nm b{font-weight:600;color:var(--primary-text-color);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .row .nm small{font-size:12.5px;color:var(--secondary-text-color)}
  .mv{border:0;background:none;color:var(--primary-text-color);width:36px;height:36px;border-radius:999px;cursor:pointer;display:flex;align-items:center;justify-content:center;flex:none}
  .mv:hover:not([disabled]){background:rgba(127,127,127,.15)} .mv[disabled]{opacity:.3;cursor:default}
  .mv svg{width:22px;height:22px;fill:currentColor}
  .desc.sm{font-size:13px;margin-top:10px}
  .types{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,230px),1fr));gap:10px;margin-top:8px}
  .ty{display:flex;align-items:center;gap:10px;font:inherit;font-size:14.5px;font-weight:600;color:var(--primary-text-color);text-align:left;
    background:var(--secondary-background-color,rgba(127,127,127,.1));border:1px solid transparent;border-radius:12px;padding:14px;cursor:pointer}
  .ty:hover{border-color:var(--primary-color)}
  .ty .ic{color:var(--primary-color)}
  .msg{border-radius:10px;padding:10px 14px;margin:0 0 14px;font-size:14px}
  .msg.ok{background:rgba(52,199,89,.14);color:var(--primary-text-color)}
  .msg.bad{background:rgba(219,68,55,.14);color:var(--primary-text-color)}
  .wrap>.msg{margin:0}
  .prog{position:absolute;left:0;right:0;top:0;height:3px;overflow:hidden;border-radius:16px 16px 0 0}
  .prog i{position:absolute;inset:0;width:40%;background:var(--primary-color);animation:prog 1.1s ease-in-out infinite}
  @keyframes prog{from{transform:translateX(-100%)}to{transform:translateX(250%)}}
  @media (prefers-reduced-motion:reduce){.prog i{animation:none;width:100%;opacity:.5}}
  .lay.gd{grid-template-columns:minmax(0,760px);justify-content:center} .gd .pane>.acts:not(.gacts){display:none}
  .gd .pane>h2:not(.gq),.gd .pane>.desc.dup{display:none}
  .gtop{display:flex;align-items:center;justify-content:space-between;gap:10px;margin:-6px 0 6px} .gtop .stp{margin:0} .gtop .btn{padding:8px 0}
  .gbar{height:6px;border-radius:3px;background:var(--secondary-background-color,rgba(127,127,127,.2));overflow:hidden;margin-bottom:14px} .gbar i{display:block;height:100%;border-radius:3px;background:var(--primary-color);transition:width .3s}
  .gq{font-size:24px;outline:none;margin-top:12px} .gd .desc{font-size:15px}
  .gall{font-size:14px;color:var(--secondary-text-color)} .gall summary{cursor:pointer;padding:4px 0}
  .gst .df{display:block;font-weight:400} .lnk{border:0;background:none;padding:6px 2px;font:inherit;color:var(--primary-color);cursor:pointer;text-decoration:underline} .dflt{margin:0 0 6px;padding-left:0}
  .glist{display:flex;flex-direction:column}
  .gst{display:flex;align-items:center;gap:12px;width:100%;border:0;border-top:1px solid var(--divider-color,rgba(127,127,127,.2));background:none;color:var(--primary-text-color);font:inherit;font-size:15px;text-align:left;padding:10px 4px;cursor:pointer;min-height:44px}
  .gst:first-child{border-top:0} .gst:hover .nm{color:var(--primary-color)} .gst.on .nm{font-weight:600} .gst .nm{flex:1;min-width:0} .gst small{color:var(--secondary-text-color);font-size:13px} .gst b{font-weight:600;font-variant-numeric:tabular-nums} .gst b.none{color:var(--error-color,#db4437)}
  .gst .no{width:24px;height:24px;border-radius:50%;flex:none;display:flex;align-items:center;justify-content:center;font-size:12.5px;font-weight:700;background:var(--secondary-background-color,rgba(127,127,127,.2))} .gst.ok .no{background:var(--success-color,#34c759);color:#fff}
  .gcard{display:flex;align-items:center;gap:16px;flex-wrap:wrap;border-radius:14px;padding:16px 18px;margin-bottom:22px;background:rgba(var(--rgb-primary-color,3,169,244),.12)} .gcard>div{flex:1 1 260px;min-width:0} .gcard b{font-size:16px} .gcard small{display:block;font-size:13.5px;line-height:1.45;color:var(--secondary-text-color);margin-top:3px}
  .gd .gacts{position:sticky;bottom:0;z-index:3;background:var(--ha-card-background,var(--card-background-color,#fff));padding-bottom:12px;margin-bottom:-12px}
  .btn:focus-visible,.gst:focus-visible,.ty:focus-visible{outline:2px solid var(--primary-color);outline-offset:2px}
  @media (prefers-reduced-motion:reduce){.gbar i{transition:none}}
  @media (max-width:860px){
    .lay{grid-template-columns:minmax(0,1fr);gap:12px}
    .side{position:relative;top:0;flex-direction:row;overflow-x:auto;gap:6px;padding:6px;scrollbar-width:none}
    .side::-webkit-scrollbar{display:none}
    .grp{display:none}
    .it{width:auto;flex:none;padding:6px 12px 6px 6px;min-height:36px;border-radius:999px}
    .it .ic{width:26px;height:26px;border-radius:999px} .it .ic svg{width:16px;height:16px}
    .it .nm small{display:none} .it .nm{white-space:nowrap}
    .pane{padding:16px}
  }
`;

if (!customElements.get('homeems-settings')) customElements.define('homeems-settings', HomeEMSSettings);
window.__homeemsSettings = { initialData, sectionsOf, shown, setup, RULES, GENERAL, GROUPS, SMART, TEXT, indexOf, norm, guideSteps, expertSteps, lacking };
})();
