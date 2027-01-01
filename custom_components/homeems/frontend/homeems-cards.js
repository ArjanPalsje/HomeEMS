/*!
 * HomeEMS cards — part of the HomeEMS integration for Home Assistant.
 *   custom:homeems-status-card    what HomeEMS does now, and why
 *   custom:homeems-plan-card      price, power and battery: measured (left) and planned (right)
 *   custom:homeems-schedule-card  when each device runs
 *   custom:homeems-devices-card   every device with its controls
 *   custom:homeems-charger-card   one EV charger (option device: name or id)
 *   custom:homeems-battery-card   the home battery
 *   custom:homeems-price-card     the price now and in the coming hours
 *   custom:homeems-efficiency-card the battery's efficiency against power (charge, discharge, round trip)
 *   custom:homeems-appliance-card one appliance (option device: name or id)
 *   custom:homeems-solar-card     every solar forecast of today or tomorrow next to what was measured
 *   custom:homeems-usage-card     kWh per device today / yesterday
 *   custom:homeems-price-heatmap-card  the price per hour: yesterday, today, tomorrow
 *   custom:homeems-lite-card      light cards for wall panels: overview; also homeems-lite-power-card and homeems-lite-price-card
 *   homeems-panel                 the "HomeEMS" sidebar dashboard (tabs), registered by the integration
 * Data: websocket command "homeems/plan" (one call for everything).
 */
(() => {
'use strict';
const VERSION = '2.0.1';
// the logo is served next to this file (/homeems_frontend/ in Home Assistant)
const ASSET_BASE = ((document.currentScript && document.currentScript.src) || '/homeems_frontend/x').replace(/[^/?#]*([?#].*)?$/, '');

/* ------------------------------------------------------------------ texts */
const I18N = {
  en: {
    status_title: 'HomeEMS', plan_title: 'Energy plan', schedule_title: 'Schedule', devices_title: 'Devices',
    dy_cov: 'Measured {p} of the time: gaps (no grid meter, a restart) are not in these totals.', dy_money: 'Not all energy had a known price: the amounts are incomplete.', dy_bat_src: 'Battery energy from the battery\'s own counters.', lim_cannot_pause: 'This charger cannot pause: at its minimum instead', lim_pause_ignored: 'The charger keeps charging despite the pause: it is sent again', lim_write_failed: 'The charger did not take the last command', lim_safe_state_failed: 'The safe setting was not confirmed', lim_no_tag: 'The charger waits for a charging card: hold it to the charger', lim_no_energy_proof: 'No state of charge, kWh meter or power: charging ends at the departure', tab_overview: 'Today', tab_planning: 'Upcoming', tab_devices: 'Devices', tab_charging: 'EV charger', tab_history: 'History', tab_advanced: 'Insights', tab_debug: 'Debug', dy_title: 'Day in review', dy_prev: 'Previous day', dy_next: 'Next day', dy_today: 'Today', dy_pick: 'Choose a day', dy_none: 'No measurements for this day: HomeEMS was not running yet and the recorder has nothing of it either.', dy_rec: 'Read from the recorder\'s hourly statistics (HomeEMS was not counting yet): without costs, and per hour import and export are netted.', dy_sol: 'Solar', dy_use: 'House use', dy_ev: 'Charged into the car', dy_bat: 'Battery', dy_self: '{v} self-sufficient', dy_selfuse: '{v} used at home', dy_c1: 'Use and solar per hour', dy_c2: 'Grid per hour', dy_house: 'House (without car)', dy_car: 'Car', dy_devs: 'Per device', dy_rest: 'Rest of the house', dy_loading: 'Loading…', dy_partial: 'Measured {h} of 24 hours.', dy_sav: 'Saved', dy_removed: 'Removed device', dy_removed_n: '{n} (removed)', dy_use_x: 'House use (without car)', dy_tot: '{v} with the car', dy_m_energy: 'Energy', dy_m_power: 'Power', dy_p1: 'Use and solar', dy_p2: 'Grid and battery', dy_bat_l: 'Battery (+ charging)', dy_grid_l: 'Grid (+ import)', dy_p_none: 'No power measurements of this day: the sensors keep no statistics in the recorder.', dy_p_hour: 'Per hour: the recorder keeps the power per 5 minutes for about 10 days.', dy_bat_in: 'Battery charged', dy_bat_out: 'discharged {v}', dy_bat_sun: 'of which solar {v} ({p})',
    ins_review: 'Looking back', ins_review_sub: 'plan against what really happened', ins_learn: 'Self-learning and sensors',
    ins_learn_sub: 'what HomeEMS learned about this home and how the meters behave', ins_devices: 'Per device',
    ins_devices_sub: 'efficiency and reaction as measured', fold_settings: 'Settings', fold_tests: 'Settings and tests', fold_eff: 'Efficiency by power and capacity', rt_not_yet: 'Not measured yet.', rt_not_avail: 'Not available for this device.', sect_goal: 'Goal', sect_plan: 'Plan',
    st_charging: 'Charging', t_ev_react: '{n}: reaction', t_ev_react_v: '{v} s (learned)', adv_battery: 'Home battery', adv_solar: 'Solar panels', adv_charger: 'EV charger', adv_appliance: 'Appliance', adv_load: 'Controlled device', adv_monitor: 'Measured device', adv_none: 'No technical details for this device yet.', adv_empty: 'No devices yet: add them in the HomeEMS settings.',
    live: 'Live', today_v: 'Today: {v}', today_imp: 'Today: {i} import', today_exp: ' · {e} export',
    en_today: 'Energy today', en_tomorrow: 'Energy tomorrow', en_tab_today: 'Today', en_tab_tomorrow: 'Tomorrow',
    en_expect: 'Expected: {g} generated · {u} used', en_solar: 'Solar', en_use: 'Use', en_bat: 'Battery (charging)',
    en_none: 'No forecast for tomorrow yet', en_until: ' (until {t})',
    en_sofar: 'So far: {g} generated · {u} used', en_sofar_u: 'So far: {u} used', en_day_u: ' · expected for the whole day: {u}', en_expect_u: 'Expected: {u} used',
    us_title: 'Use per device', us_rest: 'Rest of the house', us_total: '{v} used', us_now: 'now {v}',
    us_none: 'No measurements for this day yet.', us_hint: 'Add a measured device (Devices → Measured device) to split the rest of the house further.',
    us_apart: 'forecast apart',
    hm_title: 'Price per hour', hm_yesterday: 'Yesterday', hm_today: 'Today', hm_tomorrow: 'Tomorrow', hm_none: 'No prices yet.',
    hm_cheap: 'cheap', hm_dear: 'expensive', hm_avg: 'avg {v}',
    sd_title: 'Solar forecasts', sd_now: 'Now', sd_meas: 'Measured so far', sd_used: 'Used in the plan', sd_exp: 'Expected for the day', sd_fc: 'Forecast used', sd_measured: 'Measured', sd_models: 'Forecasts',
    sd_none: 'No solar forecast is set up.', sd_sofar: '{v} so far', sd_off: '{p} against measured', sd_same: 'as measured', sd_before: 'the evening before: {v}', sd_err: 'usually {v} off ({d} days)', sd_plan: 'the plan uses this one',
    sd_tap: 'Choose a forecast to see it in the chart. These are the forecasts as the sources give them; the one used in the plan is corrected with what your panels gave before.', sd_drop: 'Left out, it forecasts nothing: {n}', sd_spread: '{a} to {b}',
    sr_room: 'Until {t} the plan leaves {r} kWh free for the sun: {e} kWh of surplus is expected, it can become {h} kWh.',
    rv_title: 'Look-back: plan vs reality', rv_today: 'Today', rv_yesterday: 'Yesterday', rv_none: 'Nothing to look back on yet: HomeEMS keeps the plan of each quarter from now on.',
    rv_charge: 'Battery charged', rv_discharge: 'Battery discharged', rv_use: 'House use', rv_cost: 'Grid cost',
    rv_pm: 'planned {p} · done {m}', rv_pm_cost: 'planned {p} · real {m}', rv_pm_use: 'expected {p} · measured {m}', rv_soc_plan: 'charge as planned beforehand', rv_soc_real: 'charge measured',
    rv_ok: 'Everything went as planned.', rv_empty: 'Battery at its minimum at {t}; the plan still had {v} left then.',
    rv_extra_charge: '{a}–{b}: charged {v} that was not planned (manual, or the battery itself).',
    rv_missed_charge: '{a}–{b}: planned charging of {v} did not happen.', rv_more_use: '{a}–{b}: the house used {v} more than expected.',
    rv_less_use: '{a}–{b}: the house used {v} less than expected.', rv_cov: 'Compared over {h} h with a plan.',
    fl_today: 'Today {v}', fl_grid_today: '{i} in · {e} out', fl_bat_today: '{c} in · {d} out',
    en_measured: 'measured', en_expected: 'expected', en_now: 'Now',
    shadow: 'Shadow mode', shadow_long: 'Calculating only — devices are not controlled', active: 'Controlling', active_long: 'HomeEMS controls the devices',
    starting: 'Starting', no_grid_measurement: 'No grid measurement', error: 'Error',
    price_now: 'Price now', grid: 'Grid', free: 'Free capacity', battery: 'Battery', savings: 'Saved so far',
    importing: 'import', exporting: 'export', cheap: 'cheap', normal: 'average', expensive: 'expensive',
    rank: '{q} for the next 24 h', updated: 'Plan of {t}', invalid: 'No valid plan', no_data: 'Waiting for HomeEMS…',
    not_found: 'HomeEMS is not set up or not loaded.', no_devices: 'No devices yet. Add a battery, charger or appliance on the HomeEMS integration page.',
    next: 'Coming up', nothing_next: 'Nothing planned',
    import_price: 'Import price', price_predicted: 'Predicted price', price_pred_v: '{v} (predicted)', export_price: 'Export price', price: 'Price', power: 'Power', soc: 'Battery charge',
    house: 'House', devices: 'Car & appliances', bat_charge: 'Battery charging', bat_discharge: 'Battery discharging', solar: 'Solar',
    now: 'now', min: 'min', table: 'Table', chart: 'Chart', pan_back: 'Earlier', pan_fwd: 'Later', pan_now: 'Now', zoom: 'Zoom', zoom_h: 'Show {h} hours', res_l: 'Past', res_t: 'Detail of the measured past (minutes per point)', agg_t: 'How the measurements are put together', agg_auto: 'auto', agg_auto_t: 'Per minute: the median when the meter measures often (at least every 10 s), else the mean', agg_mean: 'mean', agg_median: 'median', agg_mean_t: 'Time-weighted mean: every peak counts', agg_median_t: 'Median: short peaks of the fast meter are left out', h_short: 'h', hide_series: 'Hide', show_series: 'Show', time: 'Time', grid_flow: 'Grid',
    measured: 'Measured', expected: 'Planned', measured_tag: 'measured', no_history: 'measurements appear here',
    a_charge_grid: 'charge from grid', a_charge_solar: 'charge from solar', a_discharge: 'discharge', a_export: 'sell to the grid', a_hold: 'hold', a_idle: 'idle',
    departure: 'departure', ready_by: 'ready by', planned: 'planned', cost_now: 'now: {v}', cost_planned: 'planned: {v}',
    ev_charge_at: 'charges from {t}', ev_need: '{v} kWh needed', ev_short: '{v} kWh short before departure',
    soc_est: 'estimated', comfort: 'Comfort', target_temp: 'Target',
    run_today: '{a} of {b} h done', run_left: 'ready by {t}', hours_day: 'Hours per day', controlled: 'Controlled by HomeEMS',
    plan_run: 'Plan', cancel: 'Cancel', auto_plan: 'Plan automatically when ready', target_soc: 'Charge target', dep: 'Departure',
    extra: 'extra', eco: 'saving', on_lbl: 'on',
    grid_series: 'Grid (+ import / − export)', saves_short: 'Saves over the next {h} h:', why_solar: 'with solar surplus',
    why_price: 'power is {l} then ({p})', st_spread: 'spread over {h} h, {k} kWh', st_charge_grid: '{n} charges from the grid', st_charge_solar: '{n} stores solar power',
    st_discharge: '{n} supplies the house', st_export: '{n} sells to the grid', why_sell: 'the grid pays {p}',
    band_export: 'sell', trading: 'Trading (sell to the grid)', st_ev: '{n} charges', st_none: 'Nothing special planned: the battery keeps the grid at zero.',
    st_none_nobat: 'Nothing planned.', band_charge: 'charge', band_charge_sun: 'charge with solar', band_discharge: 'discharge', lowest: 'lowest {p} · {t}',
    highest: 'highest {p} · {t}',
    // battery reasons
    r_plan_grid_charge: 'Charging from the grid: one of the cheapest moments in the plan.',
    r_plan_discharge: 'Supplying the house: the price is high now, so the stored energy is worth most now.',
    sun_low_stop: '{w} too little sun · charging stops in {t}', sun_low_battery: '{w} too little sun · the battery gets it in {t}', c_sun_low: 'Too little sun: charging as low as possible with some power from the grid.',
    r_sun_to_car: 'The car gets the solar power first.',
    r_plan_hold: 'Saving the stored energy for a more expensive moment later.',
    r_care_floor: 'Battery Care Mode: at its lower limit; it keeps the rest unless using it pays.',
    r_care_full: 'Battery Care Mode: at its upper limit; it stores more only when that pays or the sun will fill it anyway.',
    r_response_test: 'Reaction test running: the battery follows fixed steps.', c_response_test: 'Reaction test running: the current follows fixed steps.', r_grid_guard: 'Helping the grid connection: the current on its phase went above the limit, so it discharges extra.',
    r_economic_hold: 'Not discharging: the price now is below what the stored energy cost.',
    r_plan_export: 'Selling to the grid: the house needs little and the export price is high now.',
    r_trade_reserve: 'Stopped selling: the buffer on top of the house use is reached.',
    r_efficiency_test: 'Efficiency test: charging or discharging at a fixed power to measure the losses.',
    r_trade_buffer: 'Keeps the buffer: energy was sold, the rest stays until the battery is charged again.',
    r_export_price_negative: 'The export price is negative: only supplying the house, nothing to the grid.',
    r_zero_grid: 'Keeping the grid at zero: charging with surplus, supplying the house when needed.',
    r_no_plan: 'No plan yet: keeping the grid at zero.', r_full: 'Battery is full.', r_manual_charge: 'Charging (manual mode).',
    r_hold: 'Holding (manual mode).', r_mode_off: 'Battery control is off.', r_soc_unknown: 'Battery charge unknown: standing by.',
    // charger reasons
    // profiles, a car that gives power back, phases, several batteries
    c_discharging: 'The car gives power back to the house: that pays now.', c_switching_phases: 'Switching between 1 and 3 phases: charging pauses for a moment.', prof_l: 'Profile', prof_normal: 'Normal', prof_t: 'Choose a profile: other settings for a while', car_auto: 'Detect', v2_l: 'Gives power back', v2_t: 'Power from the car', v2_now: 'Now {w}', v2_today: 'Today {k}, worth {m}', v2_plan: '{k} from {t}, saves about {m}', v2_none: 'Nothing planned: it does not pay', v2_min: 'Keeps at least {s} in the car', v2w_switched_off: 'Switched off.', v2w_profile: 'Not in this profile.', v2w_not_smart: 'Only in the mode Smart.', v2w_not_connected: 'No car connected.', v2w_paused: 'Charging is paused.', v2w_car_unknown: 'It is not known which car this is.', v2w_car_not_allowed: 'Not allowed for this car.', v2w_soc_unknown: 'The state of charge of the car is unknown.', v2w_charging_first: 'The car has to charge first.', v2w_blocked: 'Paused for half an hour.', v2w_min_soc: 'The car is at its minimum.', v2w_price_unknown: 'The price is unknown.', v2w_no_house_use: 'The house needs nothing now.', v2f_v2x_no_answer: 'The car gave no power when asked. Not tried again for half an hour.', v2f_v2x_charges: 'The car charged when asked for power. Not tried again for half an hour.', ph_l: 'Phases now', ph_auto: 'Switch phases automatically', ph_phase_no_pause: 'Switching phases failed: charging did not stop.', ph_phase_not_taken: 'Switching phases failed: the charger stayed as it was.', ph_phase_write_failed: 'Switching phases failed: the setting could not be changed.', st_giving: 'Gives power back', scr_giving: 'Gives power back', fl_giving: 'gives back', from_car: 'From the car', bats_t: 'Batteries', bat_off: 'not used', bat_away: 'no answer', bat_use: 'Use {n}', bat_reserve: 'The profile keeps {s} in the battery',
    c_not_connected: 'No car connected.', c_paused: 'Charging is paused. Resume to charge on in the chosen mode.', ev_pause: 'Pause charging', ev_paused_l: 'Paused', ev_pause_l: 'Pause', ev_resume: 'Resume charging', c_mode_off: 'Charging is off.', c_below_min_soc: 'Priority charging: full power up to the priority charge, whatever the price.', c_priority_kwh: 'Priority charging: the first kWh of this session at full power, whatever the price.', c_price_above_cap: 'Waiting: the price is above your limit (sun still charges).', prio_soc: 'Priority charge to', rt_title: 'Reaction test', rt_start: 'Start reaction test', rt_stop: 'Stop', rt_apply: 'Use {v} s as reaction time', rt_applied: 'Reaction time set to {v} s.', rt_about_battery: 'Sends the battery a fixed charge step, back to 0, a discharge step and back to 0, and measures on the fast meter how long it takes to follow. Takes 1–3 minutes.', rt_about_solar: 'Limits the inverter to half of what it produces now and then releases it, and measures on the fast meter how long it takes to follow. Needs at least 600 W of sun.', rt_about_charger: 'Raises the charging current a few amps from the minimum and lowers it again, and measures on the grid\'s fast meter how long the car takes to follow. A car must be charging.', rt_busy: 'Running: step {i} of {n} ({l})…', rt_step: 'Step', rt_change: 'Change', rt_dead: 'Dead time', rt_t90: 'To 90 %', rt_none: 'no reaction', rt_l_start: 'steady start', rt_l_charge: 'charge', rt_l_idle: 'back to 0', rt_l_discharge: 'discharge', rt_l_limit: 'limit', rt_l_release: 'release', rt_l_up: 'current up', rt_l_down: 'current down', rt_res_dead: 'Dead time (median)', rt_res_t90: 'Reaction time to 90 % (median)', rt_setting: 'Reaction time set now', rt_advice: 'Advised reaction time', rt_when: 'Measured {t}.', rt_end_failed: 'The test stopped: {r}', rt_end_stopped: 'The test was stopped.', rt_why_no_fast_meter: 'Only available with a fast meter: set one in the settings (battery: Battery power (fast meter); solar: Solar power (fast meter); charger: the grid\'s fast meter).', rt_why_no_pv_limit: 'Needs a limit entity (a number) for the inverter.', rt_why_no_pv_peak: 'Needs the inverter\'s peak power.', rt_why_shadow: 'Turn HomeEMS control on first (now in shadow mode).', rt_why_running: 'Another reaction test is running.', rt_why_mode_off: 'The battery is off.', rt_why_efficiency_test: 'An efficiency test is running.', rt_why_soc_unknown: 'The battery\'s state of charge is unknown.', rt_why_soc_edge: 'The battery is (nearly) empty or full.', rt_why_too_small: 'The battery\'s power is too small for the test.', rt_why_too_little_sun: 'Too little sun now (at least 600 W).', rt_why_not_connected: 'No car connected.', rt_why_no_room: 'Not enough room on the grid connection for the step.', rt_why_overload: 'The grid connection reached its limit.', rt_why_no_meter: 'The fast meter gave no values.', rt_why_no_result: 'No result to apply.', rt_why_no_measurement: 'The grid was not measured any more.', rt_why_paused: 'Charging was paused.', rt_why_no_setting: 'This device has no reaction time to set.', rt_why_other: 'something went wrong ({e}).', rt_why_stopped: 'stopped', rt_why_timeout: 'it took too long (the device stopped following).', rt_timed: 'Timed from the moment the setpoint was sent to the device.', rt_send: 'Sending took up to {v} s after the step began.', target_kwh: 'Charge target (no state of charge)', prio_kwh: 'Priority charge without state of charge', max_current: 'Max charging current', price_cap: 'Only charge below', no_limit: 'no limit', session_kwh: 'Charged this session', bat_helps: 'Battery helps charge', ev_off: 'off', ev_yes: 'yes', ev_no: 'no', ev_settings_about: 'Priority charging always goes first, whatever the price. Above the price limit only the sun charges. Whether the battery helps is set in the battery settings (Charge car using battery).',
    c_full: 'Car is full.', c_car_full: 'The car stopped charging by itself, at its own limit.', c_car_full_v: 'The car stopped charging by itself at {v}: its own limit.', c_sun_bridge: 'Too little sun: charging as low as possible with some power from the grid. Without more sun it stops at {t}.', c_solar: 'Charging with solar surplus.',
    c_no_plan: 'Charging now, not waiting for cheap hours: planning does not work (no prices, for instance) and the car would not be ready in time otherwise.', c_target_reached: 'Target reached.', c_unreachable: 'Charger not reachable.', st_offline: 'Not reachable', st_offline_l: 'Charger not reachable', offline_since: 'No contact since {t}. Session and departure are kept.', c_waits_tag: 'Plugged in, waiting for tag', tag_wait_hint: 'Hold your charging card or tag to the charger.', st_wait_tag: 'Waiting for tag', car_now: 'Car', dep_next: 'Next departure', st_ready: 'Ready', st_starting: 'Starting to charge', st_starting_s: 'Starting…', scr_starting: 'Starting to charge', starting_note: 'The charger is switched on; the car usually draws power within about {s} s.', starting_note0: 'The charger is switched on; the car starts drawing power in a moment.', scr_idle: 'Not plugged in', scr_charging: 'Charging', scr_charging_sub: 'Your car is charging at home.', scr_waiting: 'Plugged in', scr_paused: 'Paused', scr_done: 'Ready', scr_ring_idle: 'No car', soc_unknown_s: 'Unknown', prot_ev: 'Held at {a} A to protect the grid connection (wants {w} A)', prot_ev_up: 'goes up in {t}', prot_ev_room: 'goes up when the house uses less', prot_bat_charge: 'Charging at {a} instead of {w} to protect the grid connection; goes up as soon as there is room', prot_bat_guard: 'Discharging {w} extra to protect the grid connection', prot_bat_back: 'given back in about {t}', prot_bat_hold: 'as long as needed', cd_s: '{s} s', cd_ms: '{m} min {s} s', soc_l: 'State of charge', soc_enter: 'Enter', soc_change: 'Change', soc_manual: 'entered', soc_dlg_t: 'State of charge of {n}', soc_dlg_hint: 'What the car shows now. HomeEMS goes on from it with the energy charged, until the car is unplugged; after that the energy target counts again.', soc_save: 'Save', soc_cancel: 'Cancel', scr_target: 'target {v}', scr_est: 'estimated', scr_speed: 'Charging speed', scr_left: 'Time remaining', scr_cost: 'Cost this session', scr_plan_idle: 'Smart charging', scr_plan_from: 'Planned from {t}', scr_plan_now: 'Charging now', scr_plan_none: 'Nothing planned', scr_rate: 'Electricity price', not_connected_t: 'Not plugged in', plug_in_hint: 'Plug in a car to charge', connected_t: 'Plugged in', ses_sun_l: 'Sun', ses_ready: 'Ready', ses_ready_now: 'Now', ev_mode_t: 'Charging mode', pc_peak: 'up to {v}', dep_day_later: 'A day later', dep_date: 'Choose a date', dep_date_l: 'Departure on', dep_none: 'No departure', dep_at: 'Charged by {t}.', dep_none_l: 'No departure time: charges at the cheapest moments in the known prices.', ses_kwh: 'Charged', dur_hm: '{h} h {m} min', dur_m: '{m} min', pc_soc: 'State of charge', pc_kwh: 'Charged (kWh)', pc_power: 'Charging power', pc_target: 'target {v}', pc_title: 'Plan: charging power and state of charge', pc_open: 'Click for details', pc_close: 'Close', fs_open: 'Full screen', pc_quarters: 'Per quarter', pc_col_time: 'Time', pc_col_cost: 'Cost', pc_charged: 'charged', pc_planned: 'planned', pc_none_q: 'Nothing charged or planned in this window.', car_unknown: 'Unknown (no tag recognised)', t_pfc: 'Price forecast', t_pfc_learn: 'learning ({d} of 5 days of prices)', t_pfc_v: 'off by ±{v} on average ({n} hours checked)', t_pfc_wait: 'up to {h} h ahead; its error is known once the real prices come', t_meter_grid: 'Grid meter', t_meter_solar: 'Solar meter', t_meter_battery: 'Battery meter', t_delay_v: 'lags {v} s (learned)', t_dev_v: 'fast meter {v}', t_house_m: 'House use computed with', t_house_fast: 'the fast meters (automatic)', t_house_combined: 'hybrid meters (automatic)', t_house_accurate: 'the calibrated meters (automatic)', nt_t: 'Notifications', nt_ev_connect: 'Plugged in', nt_ev_disconnect: 'Unplugged', nt_ev_power: 'Charging power adjusted', nt_noperson: 'Your user is not a person in Home Assistant (Settings › People), so notifications cannot be set.', nt_nophone: 'No phone with the Home Assistant app found for you: notifications go to the Companion app of your device trackers.', nt_to: 'To: {p}', nt_tag: 'Tag {t}', nt_notags: 'No tags known yet: hold a card to the charger, or add a car with its tags.', nt_err: 'Saving failed: {e}', nt_hint: 'Switch on the tags you charge with ({p}), then choose what you want to hear. Only you see this.', nt_mytag: 'My tag', replan_b: 'Plan again', replan_busy: 'Planning…', busy_history: 'Reading the recent history', busy_plan: 'Making the plan', busy_left: 'about {t} left', busy_almost: 'almost ready', busy_wait: 'one moment', tag_l: 'Tag', tag_none: 'None (no card used)', tag_free: 'not linked to a car', tag_hint: 'Link this tag to a car: Settings › Devices & services › HomeEMS › add a car (a car can have several tags).', c_charge_on: 'Charging on at full power until the car stops by itself (the estimated state of charge is set aside).', ev_charge_on: 'Charge on anyway', ev_charge_on_stop: 'Stop charging on', ev_charge_on_t: 'The estimated state of charge may be off: charge on until the car itself is full.', c_normal: 'Charging (normal).', c_fast: 'Charging at full power.',
    c_planned: 'Charging now: a planned cheap moment.', c_waiting_for_cheap_slot: 'Waiting for a cheaper moment.', c_identifying_car: 'Just plugged in: waiting for the charging tag to tell which car it is.', c_card_settling: 'Just plugged in: charging can start two minutes after plugging in, so the charger does not lose the card.',
    // appliance status
    s_idle: 'Idle', s_waiting: 'Planned', s_starting: 'Starting', s_running: 'Running', s_done: 'Done', s_uncertain: 'Uncertain',
    s_expired: 'Expired', s_failed: 'Failed', s_cancelled: 'Cancelled',
    m_auto: 'Automatic', m_zero_grid: 'Zero on the meter', m_charge: 'Charge', m_hold: 'Hold', m_off: 'Off',
    e_off: 'Off', e_solar: 'Solar', e_normal: 'Normal', e_fast: 'Fast', e_smart: 'Smart', md_off: 'Off: the car is not charged, not even the priority charge.', md_solar: 'Solar: charges only on surplus solar power, up to a full battery.', md_smart: 'Smart: reaches the target by the departure time in the cheapest hours, and uses surplus solar power on top.', md_normal: 'Normal: charges right away at full current up to the target.', md_fast: 'Fast: charges right away at full current up to the target; the home battery gives way to the car on the grid connection.',
    cheap_exp: 'cheap → expensive', measured_line: 'measured', expected_line: 'expected', off_scale: 'below the scale', trade_margin: 'Min. profit per kWh', trade_reserve: 'Buffer on top of house use',
    fl_title: 'Right now', fl_solar: 'Solar', fl_grid: 'Grid', fl_bat: 'Battery', fl_house: 'House', fl_ev: 'Car', fl_charger: 'Charger',
    fl_import: 'import', fl_export: 'export', fl_charging: 'charging', fl_discharging: 'discharging', fl_idle: 'idle',
    st_by_solar: 'Powered by solar', st_by_battery: 'Powered by the battery', st_by_grid: 'Powered by the grid', st_by_car: 'Powered by the car', st_quiet: 'Little use right now',
    nx_charge_grid: 'Charging from the grid at {t}', nx_charge_solar: 'Charging with solar at {t}', nx_discharge: 'Discharging at {t}', nx_export: 'Selling at {t}',
    nxt_charge_grid: 'The battery charges from the grid around {t}, when power costs {p} per kWh.',
    nxt_charge_solar: 'The battery stores the solar surplus from around {t}.',
    nxt_discharge: 'The battery starts powering your home around {t} to avoid grid prices of {p} per kWh.',
    nxt_export: 'The battery sells to the grid around {t}, for {p} per kWh.',
    bb_title: 'Battery budget', bb_limit: 'Discharge limit', bb_house: 'House until the next charge', bb_house_open: 'House, coming hours',
    bb_buffer: 'Buffer', bb_trade: 'Tradable', bb_top: 'Above the charge limit', bb_until: 'until {t}',
    bb_extra: '+{v} kWh extra: use is {p} above the forecast', bb_trade_full: 'up to {r} kWh when full', bb_short: '{v} kWh short: from the grid',
    bb_of: 'of {v} kWh', bb_empty: 'Empty: room to charge', bb_trade_off: 'trading is off',
    bb_now: 'now {p}', pl_title: 'Planned, next {h} hours', pl_sell: 'Sell to the grid', pl_discharge: 'Supply the house', pl_charge: 'Charge',
    pl_none: 'not planned', pl_none_sell: 'not planned: it does not pay now', pl_more: '(+{n} more)', pl_earns: 'earns {v}',
    pl_split: '{s} solar ({sk} kWh) · {g} grid ({gk} kWh)',
    bb_hatched: 'hatched = not used', bb_held: 'held after a sale', bb_stored: 'charged now: {p} ({v} kWh)',
    // flexible loads
    k_heating: 'Heating', k_cooling: 'Cooling', k_hot_water: 'Hot water', k_switched: 'Switched load',
    l_heating_boost: 'Pre-heating: power is cheap or the sun shines.', l_heating_eco: 'A bit cooler: power is expensive now.',
    l_heating_normal: 'At the comfort temperature.',
    l_cooling_boost: 'Pre-cooling: power is cheap or the sun shines.', l_cooling_eco: 'A bit warmer: power is expensive now.',
    l_cooling_normal: 'At the comfort temperature.',
    l_hot_water_boost: 'Heating the water further: power is cheap or the sun shines.', l_hot_water_eco: 'Saving: power is expensive now.',
    l_hot_water_normal: 'At the normal temperature.',
    l_on: 'Running: a planned cheap moment.', l_surplus: 'Running on solar surplus.', l_free: 'Left alone: only used when there is solar surplus.', lr_no_room: 'Waiting: no room on the grid connection now.', lr_no_temperature: 'Off: the temperature is not known, check its sensor.',
    lr_other_mode: 'In use in another mode: left alone.', l_off: 'Off until the next planned moment.',
    lr_min_on_time: 'Stays on for its minimum on time.', lr_min_off_time: 'Stays off for its minimum off time.',
    lr_below_min: 'On: below the lower limit.', lr_above_max: 'Off: above the upper limit.',
    lr_waiting_interval: 'Waiting a moment before changing the setting again.', lr_hvac_mode_unsupported: 'Not switched on: the device has not got the chosen mode (see its settings).', lr_no_comfort_temperature: 'No comfort temperature set.',
    lr_no_setpoint: 'Left alone: the device does not tell which temperature it is set to.', lr_outside_limits: 'Left alone: its set temperature lies outside the lower and upper limit (see its settings).', lr_is_off: 'Off: HomeEMS only adds degrees while it is on.',
    l_legionella: 'Hot run against legionella: {a} of {b} min hot enough.', l_warmer: 'Solar surplus: {n} warmer than the {t} it was set to. After that the old value comes back.', l_colder: 'Solar surplus: {n} colder than the {t} it was set to. After that the old value comes back.',
    lg_row: 'Against legionella', lg_last: 'last {t}', lg_never: 'not yet', lg_due: 'before {t}', lg_plan: 'planned {t}', lg_now: 'Heat now',
    k_hybrid: 'Gas or electricity', hy_electricity: 'Electricity', hy_gas: 'Gas', hy_unknown: 'Other setting', hy_cost: 'Heat now: electricity {e}, gas {g} per kWh.', hy_strip: 'Coming hours', hy_out: '{t} outside, COP {c}',
    hy_cheapest: 'The cheapest this hour.', hy_small_difference: 'Hardly any difference: it stays as it is.', hy_too_cold: 'Too cold outside for the heat pump alone: gas.', hy_no_temperature: 'The outdoor temperature is not known (see Settings, Forecast): it stays as it is.',
    hy_no_gas_price: 'The gas price is not known: it stays as it is.', hy_no_price: 'The electricity price is not known: it stays as it is.', hy_by_hand: 'Chosen by hand: left alone until another source becomes cheapest.', hy_waiting_interval: 'Waiting a while before changing the source again.', hy_unavailable: 'The source of the heat pump cannot be reached.',
    l_not_controlled: 'Not controlled by HomeEMS.',
    tuning: 'Self-tuning', t_learning: 'Learning', t_tuned: 'Tuned', t_off: 'Off',
    t_intro: 'HomeEMS watches how your devices respond and adjusts its control to match.',
    t_response: 'Battery response', t_response_v: '{v} s', t_strength: 'Control', t_strength_v: 'P {p} · I {i}',
    eff_title: 'Efficiency by power', et_show: 'View measurements', et_hide: 'Hide measurements', et_rt_meas: 'Round trip measured with {src} over {n} whole cycle(s): {v}. This sets the level of the curve; the state of charge only closes a cycle.', et_rt_open: 'Round trip with {src}: a cycle is measured once at least half the battery went in and out and it is back at about the same state of charge (now {i} in, {o} out).', et_rt_src_plug: 'the smart plug', et_rt_src_counter: 'the battery’s counters', et_counters: 'Battery counters: charged {i} · discharged {o}', et_counter_rt: 'Round trip by the battery’s own counters over {d} days: {v} ({i} in, {o} out, {s} still stored).', et_source_counter: 'Measured with the battery’s own energy counters ({n} runs), otherwise with its power.', et_monitor: 'Test progress', et_col_step: 'Part', et_col_got: 'Measured', et_col_state: 'Result', et_s_measured: 'follows', et_s_measured_low: 'measured (held back to {w})', et_s_no_response: 'does not follow (below its minimum)', et_s_limit: 'maximum reached', et_s_skipped: 'not needed (beyond the maximum)', et_s_soc_limit: 'battery full or empty', et_s_no_data: 'no measurement', et_s_stopped: 'stopped', et_s_paused: 'paused', et_s_grid_limited: 'limited by the grid connection', et_s_wait: 'waiting for the battery {s} s', et_s_settle: 'settling {s} s', et_s_measure: 'measuring {s} / 60 s', et_now: 'Now: SoC {soc} · setpoint {sp} · battery {bw}', et_now_plug: ' · plug {pw}', et_chart_power: 'Power (kW)', et_chart_soc: 'State of charge (%)', et_setpoint: 'Setpoint', et_battery: 'Battery', et_plug_line: 'Smart plug', et_min: 'Minutes since the start', et_forget: 'Forget learned values', et_forget_confirm: 'Forget the learned battery efficiency? The curves start again from the settings and learn from what is measured from now on.', et_plug: 'Smart plug: {w} · meter {k}', et_source_plug: 'Measured with the smart plug only ({n} runs with its energy meter).', et_source_bat: 'Measured with the battery itself.', et_runs: '{c} charge and {d} discharge runs measured.', et_stop: 'Stop test', et_about: 'The round-trip test charges and discharges {p}% of the battery (the step you set; smaller is quicker, larger more accurate) at 100, 350, 800, 2500 and 3500 W, at most what the battery can do. That gives the round trip per power. It counts from one change of the state of charge to the next, with one meter: the smart plug, else the battery itself. Charging takes power from the grid; discharging above your use gives it back.', et_confirm: 'Start the round-trip test now? For about {t} the battery charges and discharges at {n} powers, also from and to the grid.', et_running: '{k} running: part {n} of {m}, {d} at {w} ({t}), about {l} left', et_charge: 'charging', et_discharge: 'discharging', et_done: 'Last test finished.', et_done_skip: 'Last test finished; {n} step(s) could not be measured.', et_stopped: 'Last test was stopped.', et_need_control: 'The test needs HomeEMS to control the devices (not shadow mode).', eff_rt: 'Round trip', eff_key: 'solid: measured · dashed: assumed', eff_rt_note: 'Round trip: charged and given back at this power. Only the round trip is measured, with one meter (the smart plug, else the battery itself). Now (charged at full power, given back at what the house uses) about {v}.', eff_power: 'Power', peak_lbl: 'peak (highest minute)', t_eff: 'Round trip efficiency', t_eff_span: '{a} at {p} – {b} at {q}', t_phases: '{n}: charges at {v} of nominal', et_s_start: 'waiting for the state of charge to change', et_s_progress: '{a} of {b}% · {m} min', et_s_too_slow: 'too slow (held back)', et_pairs: 'Round trip so far: {v}', em_title: 'Efficiency used for the plan', em_internet: 'Published curve', em_roundtrip: 'Round-trip test', em_at: '{v} at {w}', em_src_internet: 'Now: the published curve of {m}: {v}.', em_src_setting: 'No published values for this battery ({m}): the round trip from the settings is used.', em_src_test: 'Now: what the {k} measured on {t}.', em_not_tested: 'The {k} has not been done yet: the published curve is used until then.', em_model: 'Published for {m}: {v}.', em_learn_on: 'Learning from use: on; everyday use measures a round trip of {v}, which sets the level.', em_learn_wait: 'Learning from use: on; not enough measured yet.', em_manual: 'Own table', em_src_manual: 'Your own table: {v}.', em_no_table: 'No table saved yet: fill it in below and save. Until then the published curve is used.', em_tbl_about: 'Your own round trip (charged and given back) per power. Between the rows it is interpolated, beyond them held flat. Learning from use does not change it.', em_tbl_w: 'Power (W)', em_tbl_p: 'Round trip (%)', em_tbl_add: '+ Row', em_tbl_del: 'Remove row', em_tbl_save: 'Save table', em_tbl_clear: 'Clear table', em_tbl_clear_confirm: 'Clear your own table? The published curve is used again.', em_tbl_saved: 'Saved: the plan uses your table from now on.', em_tbl_cleared: 'Table cleared: the published curve is used again.', em_tbl_bad: 'Check the table: every power above 0 W and only once, every percentage between 30 and 100.', em_learn_manual: 'Your table is used as entered: learning from use does not change it.', em_learn_off: 'Learning from use: off.', em_learn_btn_on: 'Learning from use: on', em_learn_btn_off: 'Learning from use: off', em_res: '{k} of {t} ({p}% per part): {v}. In total {i} in, {o} out, {l} lost: {r}.', em_partial: '(stopped early: what was measured)', em_step: 'Round-trip test: step (state of charge per part)', em_start_rt: '▶ Start round-trip test (~{t})', em_hdr_internet: 'published', em_hdr_setting: 'from the settings', em_hdr_manual: 'own table', em_hdr_roundtrip: 'round-trip test', et_pause: 'Pause', et_resume: 'Resume', et_paused: '{k} paused at part {n} of {m}, about {l} left. Resume to go on: the part that was going on starts again.', info_more: 'More information', info_less: 'Less information', em_tests: 'Battery test', plug_one_way: 'The smart plug shows no negative power while the battery discharges, so it cannot measure what comes out. HomeEMS does not use it and measures with the battery itself. Check whether the plug can measure power in both directions.', ck_title: 'Sensor check', ck_about: 'HomeEMS checks its sensors while it works: whether the grid meter sees the battery (right sign, right size, fast enough), whether the battery\'s power has the right sign and unit, whether the battery follows its setpoint the right way, and whether the charger shows the power its current gives. It judges only at clear moments (a fixed battery power, charging at a known current), so a verdict can take a few days. A problem also shows as a repair notice under Settings.', ck_grid: 'Grid meter', ck_battery: '{n}: power', ck_setpoint: '{n}: setpoint', ck_charger: '{n}: power', ck_health: '{n}: capacity', ck_unknown: 'not judged yet', ck_ok: 'ok', ck_ok_delay: 'ok · {s} s', ck_grid_blind: 'does not see the battery', ck_grid_sign: 'wrong sign', ck_grid_part: 'sees only part', ck_grid_scale: 'shows too much', ck_grid_slow: 'slow', ck_battery_sign: 'wrong sign', ck_battery_unit: 'wrong unit', ck_setpoint_sign: 'works the other way round', ck_battery_slow: 'responds slowly', ck_charger_sign: 'wrong sign', ck_charger_unit: 'wrong unit', ck_charger_scale: 'too much power', ck_battery_health: 'going down', wear_title: 'Wear', wear_v: '{v} per kWh', wear_from_price: 'What each kWh into or out of the battery costs in lifetime: the purchase price {p} over {c} cycles of the whole capacity in and out. The plan only charges and discharges when the price difference pays for the losses plus this.', wear_from_setting: 'What each kWh into or out of the battery costs in lifetime, as set. Fill in the purchase price and the number of cycles in the battery\'s settings to have it worked out.', health_title: 'Capacity', health_v: '{k} kWh · {p}', health_about: 'Measured from the energy per percent charging and discharging, a point a day when there is something new; {s} kWh at the start ({t}). The share shows how much is left of that start.', health_trend: 'Trend: {v}% a year.', rp_title: 'Report', rp_loading: 'Loading…', rp_error: 'The report could not be loaded.', rp_period: 'Period', rp_pdf: 'Download PDF', rp_busy: 'Making PDF…', rp_none: 'No measurements in this period yet: HomeEMS keeps the totals from now on.', rp_imp: 'From the grid', rp_exp: 'To the grid', rp_net: 'Net cost', rp_avg: 'avg {v}/kWh', rp_sol: 'Solar', rp_self_use: '{v} used at home', rp_sav: 'Saved by battery', rp_tsav: 'Saved', sav_stored: '{a} (+ {v} stored)', stored_v: '{k} · {v} ({p}/kWh)', sav_split: 'battery {a} · solar {b}', sav_stored: '{a} (+ {v} stored)', stored_v: '{k} · {v} ({p}/kWh)', rp_bat_io: '{a} in · {b} out', rp_chart_d: 'Per day: from and to the grid', rp_chart_m: 'Per month: from and to the grid', rp_net_law: 'Net metering ends by law on {d} (in {n} days).', rp_net_end: 'Net metering ends on {d} (in {n} days).', rp_net_gave: 'Net metering gave {v} more than export without it.', rp_neg: '{h} h with a price below zero: earned {a} on use, delivering cost {c}.', rp_cut: 'The panels were limited {h} h.', rp_partial: 'Measured on {n} of {l} days.', pv_name: 'Solar panels', pv_off: 'off', pv_limited: 'limited to {w}', pv_export_negative: 'Delivering costs money now (export price below zero): the panels give only what the house and battery use.', pv_import_negative: 'The price is below zero: you are paid for what you take from the grid, so the panels are off.', l_bridging: 'Runs on solar surplus; the full battery supplies the {w} the sun lacks.', l_bridge_wait: 'Paused so the sun fills the battery again; then it may run on surplus again.',
    t_one_phase: '{n}: charges on 1 phase', t_power: '{n}: {v} while running', t_osc: 'Swinging detected and damped {v}×',
    t_fast_paused: 'Fast step paused: the control was swinging with it. It is tried again after 6 hours of calm.',
    t_fast_off: 'Fast step off: the control swung with it 3 times. Reset the tuning to try it again.',
    t_reset: 'Forget', t_wait: 'Still learning: needs a few hours of control.',
    t_src: 'Solar source: {n}', t_src_v: '{e} kWh off per day on average ({p}, {d} days)', t_src_wait: 'comparing: {d} of 3 days', t_src_best: 'closest', t_src_used: 'closest, used for the plan',
    t_sun: 'Solar forecast', t_sun_v: 'measured {p} of the forecast ({d} days)', t_sun_now: 'today so far {p} of the forecast', t_sun_off: 'not corrected (learning is off)', t_sun_drop: '{n} left out: it forecasts no sun',
    t_cons: 'Consumption forecast', t_cons_v: '{p} more accurate than standard ({d} days)', t_cons_same: 'standard settings fit best ({d} days)',
    t_cons_how: 'Learned: {g}, {w} days of history{h}{y}{c}.', t_cons_year: ', the same season in earlier years counts too', t_g_weekday: 'same weekday counts most', t_g_kind: 'workdays and weekends apart', t_g_none: 'every day alike',
    t_cons_hl: ', older days count less', t_cons_live: ', follows the use of the last quarter',
    t_reserve: 'Planning reserve', t_reserve_v: '{f}× expected use (covers {q} of the time blocks)', t_check: 'Expected vs measured (last {h} h)', t_check_v: '{e} vs {m} ({p})', en_expect_line: 'expected beforehand', en_dev: 'devices (part of use)', en_price: 'price',
    no_device: 'Device not found. Check "device" in the card settings.', am_no_feasible_start: 'No start possible before the ready-by time.', am_not_ready_in_time: 'Could not be ready in time.', am_start_not_confirmed: 'The start was not confirmed: check the appliance.', am_started_externally: 'Started on the appliance itself.', am_waiting_for_ready: 'Waiting until the appliance is ready to start.', am_shadow_mode_not_started: 'Not started: HomeEMS is in shadow mode.', am_no_grid_measurement: 'Not started: the grid meter gives no value.', am_not_ready: 'Not started: the appliance is no longer ready.', k_charger: 'EV charger', k_appliance: 'Appliance',
    connected: 'connected', not_connected: 'not connected', still_needed: 'Still needed', cc_ready: 'Ready {t}', cc_target: 'Target', cc_no_appt: 'No appointment: the fixed target applies', planned_e: 'Planned', from_t: 'from {t}',
    exp_cost: 'Expected cost', next_hours: 'Next {h} hours', until_v: 'until {t}', charging: 'charging', discharging: 'discharging',
    next_up: 'Next', saves_plan: 'Saves in this plan', stored_cost: 'Stored energy (bought at)', bar_is_soc: 'height = charge',
    price_title: 'Electricity price', no_prices: 'No prices yet.', per_kwh_now: 'per kWh now', export_short: 'export',
    cheapest: 'Cheapest', dearest: 'Most expensive', average: 'Average', best_block: 'Cheapest {h} h in a row',
    starts_at: 'Starts {t}', ready_by_l: 'Ready by', duration: 'Duration', energy: 'Energy', cost_l: 'Cost',
    saves_v: 'Saves {v} compared to starting now.', planned_run: 'planned run',
  },
  nl: {
    status_title: 'HomeEMS', plan_title: 'Energieplanning', schedule_title: 'Planning per apparaat', devices_title: 'Apparaten',
    dy_cov: '{p} van de tijd gemeten: gaten (geen netmeter, een herstart) zitten niet in deze totalen.', dy_money: 'Niet alle energie had een bekende prijs: de bedragen zijn onvolledig.', dy_bat_src: 'Batterij-energie uit de eigen tellers van de batterij.', lim_cannot_pause: 'Deze laadpaal kan niet pauzeren: in plaats daarvan op zijn minimum', lim_pause_ignored: 'De laadpaal laadt door ondanks de pauze: die wordt opnieuw gestuurd', lim_write_failed: 'De laadpaal nam de laatste opdracht niet over', lim_safe_state_failed: 'De veilige stand is niet bevestigd', lim_no_tag: 'De laadpaal wacht op een laadpas: houd de pas ervoor', lim_no_energy_proof: 'Geen laadstand, kWh-meter of vermogen: het laden stopt bij vertrek', tab_overview: 'Vandaag', tab_planning: 'Toekomst', tab_devices: 'Apparaten', tab_charging: 'Laadpaal', tab_history: 'Historie', tab_advanced: 'Inzicht', tab_debug: 'Debug', dy_title: 'Dag terugkijken', dy_prev: 'Vorige dag', dy_next: 'Volgende dag', dy_today: 'Vandaag', dy_pick: 'Kies een dag', dy_none: 'Geen metingen van deze dag: HomeEMS draaide toen nog niet en de recorder heeft er ook niets van.', dy_rec: 'Gelezen uit de uurstatistiek van de recorder (HomeEMS telde toen nog niet): zonder kosten, en per uur worden afname en teruglevering verrekend.', dy_sol: 'Zonopwek', dy_use: 'Huisverbruik', dy_ev: 'Geladen in de auto', dy_bat: 'Batterij', dy_self: '{v} zelfvoorzienend', dy_selfuse: '{v} zelf gebruikt', dy_c1: 'Verbruik en zon per uur', dy_c2: 'Net per uur', dy_house: 'Huis (zonder auto)', dy_car: 'Auto', dy_devs: 'Per apparaat', dy_rest: 'Rest van het huis', dy_loading: 'Laden…', dy_partial: '{h} van de 24 uur gemeten.', dy_sav: 'Bespaard', dy_removed: 'Verwijderd apparaat', dy_removed_n: '{n} (verwijderd)', dy_use_x: 'Huisverbruik (zonder auto)', dy_tot: '{v} met auto', dy_m_energy: 'Energie', dy_m_power: 'Vermogen', dy_p1: 'Verbruik en zon', dy_p2: 'Net en batterij', dy_bat_l: 'Batterij (+ laden)', dy_grid_l: 'Net (+ afname)', dy_p_none: 'Geen vermogensmetingen van deze dag: de sensoren houden geen statistiek bij in de recorder.', dy_p_hour: 'Per uur: de recorder bewaart het vermogen per 5 minuten zo’n 10 dagen.', dy_bat_in: 'Batterij geladen', dy_bat_out: 'ontladen {v}', dy_bat_sun: 'waarvan zon {v} ({p})',
    ins_review: 'Terugblik', ins_review_sub: 'het plan tegenover wat er echt gebeurde', ins_learn: 'Zelflerend en sensoren',
    ins_learn_sub: 'wat HomeEMS van dit huis leerde en hoe de meters zich gedragen', ins_devices: 'Per apparaat',
    ins_devices_sub: 'rendement en reactie zoals gemeten', fold_settings: 'Instellingen', fold_tests: 'Instellingen en tests', fold_eff: 'Rendement per vermogen en capaciteit', rt_not_yet: 'Nog niet gemeten.', rt_not_avail: 'Niet beschikbaar voor dit apparaat.', sect_goal: 'Doel', sect_plan: 'Plan',
    st_charging: 'Laadt', t_ev_react: '{n}: reactie', t_ev_react_v: '{v} s (geleerd)', adv_battery: 'Thuisbatterij', adv_solar: 'Zonnepanelen', adv_charger: 'Laadpaal', adv_appliance: 'Apparaat', adv_load: 'Gestuurd apparaat', adv_monitor: 'Gemeten apparaat', adv_none: 'Nog geen technische details voor dit apparaat.', adv_empty: 'Nog geen apparaten: voeg ze toe in de instellingen van HomeEMS.',
    live: 'Live', today_v: 'Vandaag: {v}', today_imp: 'Vandaag: {i} afname', today_exp: ' · {e} terug',
    en_today: 'Energie vandaag', en_tomorrow: 'Energie morgen', en_tab_today: 'Vandaag', en_tab_tomorrow: 'Morgen',
    en_expect: 'Verwacht: {g} opgewekt · {u} verbruik', en_solar: 'Zon', en_use: 'Verbruik', en_bat: 'Accu (laden)',
    en_none: 'Nog geen verwachting voor morgen', en_until: ' (tot {t})',
    en_sofar: 'Tot nu: {g} opgewekt · {u} verbruikt', en_sofar_u: 'Tot nu: {u} verbruikt', en_day_u: ' · verwacht hele dag: {u}', en_expect_u: 'Verwacht: {u} verbruik',
    us_title: 'Verbruik per apparaat', us_rest: 'Rest van het huis', us_total: '{v} verbruikt', us_now: 'nu {v}',
    us_none: 'Nog geen metingen voor deze dag.', us_hint: 'Voeg een gemeten apparaat toe (Apparaten → Gemeten apparaat) om de rest van het huis verder op te splitsen.',
    us_apart: 'apart voorspeld',
    hm_title: 'Prijs per uur', hm_yesterday: 'Gisteren', hm_today: 'Vandaag', hm_tomorrow: 'Morgen', hm_none: 'Nog geen prijzen.',
    hm_cheap: 'goedkoop', hm_dear: 'duur', hm_avg: 'gem. {v}',
    sd_title: 'Zonvoorspellingen', sd_now: 'Nu', sd_meas: 'Tot nu gemeten', sd_used: 'Gebruikt in het plan', sd_exp: 'Verwacht over de hele dag', sd_fc: 'Gebruikte voorspelling', sd_measured: 'Gemeten', sd_models: 'Voorspellingen',
    sd_none: 'Er is geen zonvoorspelling ingesteld.', sd_sofar: '{v} tot nu', sd_off: '{p} t.o.v. gemeten', sd_same: 'gelijk aan gemeten', sd_before: 'de avond ervoor: {v}', sd_err: 'zit er meestal {v} naast ({d} dagen)', sd_plan: 'deze gebruikt het plan',
    sd_tap: 'Kies een voorspelling om die in de grafiek te zien. Dit zijn de voorspellingen zoals de bronnen ze geven; die in het plan is gecorrigeerd met wat je panelen eerder leverden.', sd_drop: 'Weggelaten, voorspelt niets: {n}', sd_spread: '{a} tot {b}',
    sr_room: 'Tot {t} laat het plan {r} kWh vrij voor de zon: er wordt {e} kWh overschot verwacht, het kan {h} kWh worden.',
    rv_title: 'Terugblik: plan tegen werkelijkheid', rv_today: 'Vandaag', rv_yesterday: 'Gisteren', rv_none: 'Nog niets om op terug te kijken: HomeEMS bewaart vanaf nu het plan van elk kwartier.',
    rv_charge: 'Accu geladen', rv_discharge: 'Accu ontladen', rv_use: 'Huisverbruik', rv_cost: 'Netkosten',
    rv_pm: 'gepland {p} · gedaan {m}', rv_pm_cost: 'gepland {p} · werkelijk {m}', rv_pm_use: 'verwacht {p} · gemeten {m}', rv_soc_plan: 'lading zoals vooraf gepland', rv_soc_real: 'lading gemeten',
    rv_ok: 'Alles ging volgens plan.', rv_empty: 'Accu op zijn minimum om {t}; volgens het plan zat er toen nog {v} in.',
    rv_extra_charge: '{a}–{b}: {v} geladen zonder plan (handmatig, of de accu zelf).',
    rv_missed_charge: '{a}–{b}: gepland laden van {v} is niet gebeurd.', rv_more_use: '{a}–{b}: het huis gebruikte {v} meer dan verwacht.',
    rv_less_use: '{a}–{b}: het huis gebruikte {v} minder dan verwacht.', rv_cov: 'Vergeleken over {h} u met een plan.',
    fl_today: 'Vandaag {v}', fl_grid_today: 'afname {i} · terug {e}', fl_bat_today: 'in {c} · uit {d}',
    en_measured: 'gemeten', en_expected: 'verwacht', en_now: 'Nu',
    shadow: 'Schaduwmodus', shadow_long: 'Alleen berekenen — apparaten worden niet aangestuurd', active: 'Stuurt aan', active_long: 'HomeEMS stuurt de apparaten aan',
    starting: 'Opstarten', no_grid_measurement: 'Geen netmeting', error: 'Fout',
    price_now: 'Prijs nu', grid: 'Net', free: 'Vrije capaciteit', battery: 'Accu', savings: 'Tot nu bespaard',
    importing: 'afname', exporting: 'teruglevering', cheap: 'goedkoop', normal: 'gemiddeld', expensive: 'duur',
    rank: '{q} voor de komende 24 uur', updated: 'Planning van {t}', invalid: 'Geen geldige planning', no_data: 'Wachten op HomeEMS…',
    not_found: 'HomeEMS is niet ingesteld of niet geladen.', no_devices: 'Nog geen apparaten. Voeg een accu, laadpaal of apparaat toe op de integratiepagina van HomeEMS.',
    next: 'Wat komt er', nothing_next: 'Niets gepland',
    import_price: 'Afnameprijs', price_predicted: 'Verwachte prijs', price_pred_v: '{v} (verwacht)', export_price: 'Terugleverprijs', price: 'Prijs', power: 'Vermogen', soc: 'Lading accu',
    house: 'Huis', devices: 'Auto & apparaten', bat_charge: 'Accu laden', bat_discharge: 'Accu ontladen', solar: 'Zon',
    now: 'nu', min: 'min', table: 'Tabel', chart: 'Grafiek', pan_back: 'Eerder', pan_fwd: 'Later', pan_now: 'Nu', zoom: 'Zoomen', zoom_h: '{h} uur tonen', res_l: 'Verleden', res_t: 'Detail van het gemeten verleden (minuten per punt)', agg_t: 'Hoe de metingen worden samengenomen', agg_auto: 'auto', agg_auto_t: 'Per minuut: de mediaan als de meter vaak meet (minstens elke 10 s), anders het gemiddelde', agg_mean: 'gemiddeld', agg_median: 'mediaan', agg_mean_t: 'Tijdgewogen gemiddelde: elke piek telt mee', agg_median_t: 'Mediaan: korte pieken van de snelle meter vallen weg', h_short: 'u', hide_series: 'Verbergen', show_series: 'Tonen', time: 'Tijd', grid_flow: 'Net',
    measured: 'Gemeten', expected: 'Planning', measured_tag: 'gemeten', no_history: 'hier verschijnen de metingen',
    a_charge_grid: 'laden van net', a_charge_solar: 'laden met zon', a_discharge: 'ontladen', a_export: 'verkopen aan het net', a_hold: 'vasthouden', a_idle: 'rust',
    departure: 'vertrek', ready_by: 'klaar om', planned: 'gepland', cost_now: 'nu: {v}', cost_planned: 'gepland: {v}',
    ev_charge_at: 'laadt vanaf {t}', ev_need: '{v} kWh nodig', ev_short: '{v} kWh tekort voor vertrek',
    soc_est: 'geschat', comfort: 'Comfort', target_temp: 'Doel',
    run_today: '{a} van {b} uur gedraaid', run_left: 'klaar om {t}', hours_day: 'Uren per dag', controlled: 'Gestuurd door HomeEMS',
    plan_run: 'Inplannen', cancel: 'Annuleren', auto_plan: 'Automatisch plannen zodra klaar', target_soc: 'Laaddoel', dep: 'Vertrek',
    extra: 'extra', eco: 'zuinig', on_lbl: 'aan',
    grid_series: 'Net (+ afname / − teruglevering)', saves_short: 'Bespaart de komende {h} uur:', why_solar: 'met zonne-overschot',
    why_price: 'stroom is dan {l} ({p})', st_spread: 'verspreid, samen {h} uur, {k} kWh', st_charge_grid: '{n} laadt van het net', st_charge_solar: '{n} slaat zonnestroom op',
    st_discharge: '{n} levert aan het huis', st_export: '{n} verkoopt aan het net', why_sell: 'het net betaalt {p}',
    band_export: 'verkopen', trading: 'Handelen (verkopen aan het net)', st_ev: '{n} laadt', st_none: 'Niets bijzonders gepland: de accu houdt het net op nul.',
    st_none_nobat: 'Niets gepland.', band_charge: 'laden', band_charge_sun: 'laden met zon', band_discharge: 'ontladen', lowest: 'laagst {p} · {t}',
    highest: 'hoogst {p} · {t}',
    r_plan_grid_charge: 'Laden van het net: een van de goedkoopste momenten in de planning.',
    r_plan_discharge: 'Levert aan het huis: de prijs is nu hoog, de opgeslagen energie is nu het meest waard.',
    sun_low_stop: '{w} tekort aan zon · laden stopt over {t}', sun_low_battery: '{w} tekort aan zon · de accu krijgt de zon over {t}', c_sun_low: 'Te weinig zon: laadt zo laag mogelijk met wat stroom van het net.',
    r_sun_to_car: 'De auto krijgt eerst de zonnestroom.',
    r_plan_hold: 'Bewaart de opgeslagen energie voor een duurder moment straks.',
    r_care_floor: 'Battery Care Mode: op de ondergrens; de rest blijft staan tenzij gebruiken loont.',
    r_care_full: 'Battery Care Mode: op de bovengrens; meer opslaan alleen als dat loont of de zon hem toch vol laadt.',
    r_response_test: 'Reactietest bezig: de accu volgt vaste stappen.', c_response_test: 'Reactietest bezig: de stroom volgt vaste stappen.', r_grid_guard: 'Helpt de netaansluiting: de stroom op zijn fase kwam boven de grens, dus ontlaadt hij extra.',
    r_economic_hold: 'Ontlaadt niet: de prijs is nu lager dan wat de opgeslagen energie kostte.',
    r_plan_export: 'Verkoopt aan het net: het huis heeft weinig nodig en de terugleverprijs is nu hoog.',
    r_trade_reserve: 'Stopt met verkopen: de buffer bovenop het huisverbruik is bereikt.',
    r_efficiency_test: 'Rendementstest: laadt of ontlaadt op een vast vermogen om de verliezen te meten.',
    r_trade_buffer: 'Houdt de buffer vast: er is verkocht, de rest blijft tot de accu weer geladen is.',
    r_export_price_negative: 'De terugleverprijs is negatief: levert alleen aan het huis, niets aan het net.',
    r_zero_grid: 'Houdt het net op nul: laadt met overschot, levert aan het huis als dat nodig is.',
    r_no_plan: 'Nog geen planning: houdt het net op nul.', r_full: 'Accu is vol.', r_manual_charge: 'Laadt (handmatige modus).',
    r_hold: 'Houdt vast (handmatige modus).', r_mode_off: 'Accusturing staat uit.', r_soc_unknown: 'Lading accu onbekend: wacht.',
    // profiles, a car that gives power back, phases, several batteries
    c_discharging: 'De auto levert stroom terug aan het huis: dat loont nu.', c_switching_phases: 'Wisselt tussen 1 en 3 fasen: het laden pauzeert even.', prof_l: 'Profiel', prof_normal: 'Normaal', prof_t: 'Kies een profiel: tijdelijk andere instellingen', car_auto: 'Zelf herkennen', v2_l: 'Levert terug', v2_t: 'Stroom uit de auto', v2_now: 'Nu {w}', v2_today: 'Vandaag {k}, waard {m}', v2_plan: '{k} vanaf {t}, scheelt ongeveer {m}', v2_none: 'Niets gepland: het loont niet', v2_min: 'Houdt minstens {s} in de auto', v2w_switched_off: 'Uitgeschakeld.', v2w_profile: 'Niet in dit profiel.', v2w_not_smart: 'Alleen in de modus Slim.', v2w_not_connected: 'Geen auto aangesloten.', v2w_paused: 'Laden is gepauzeerd.', v2w_car_unknown: 'Onbekend welke auto dit is.', v2w_car_not_allowed: 'Niet toegestaan voor deze auto.', v2w_soc_unknown: 'De laadtoestand van de auto is onbekend.', v2w_charging_first: 'De auto moet eerst laden.', v2w_blocked: 'Een half uur gepauzeerd.', v2w_min_soc: 'De auto zit op zijn minimum.', v2w_price_unknown: 'De prijs is onbekend.', v2w_no_house_use: 'Het huis heeft nu niets nodig.', v2f_v2x_no_answer: 'De auto gaf geen stroom toen dat werd gevraagd. Een half uur niet opnieuw geprobeerd.', v2f_v2x_charges: 'De auto ging laden terwijl om stroom werd gevraagd. Een half uur niet opnieuw geprobeerd.', ph_l: 'Fasen nu', ph_auto: 'Automatisch fasen wisselen', ph_phase_no_pause: 'Fasen wisselen mislukt: het laden stopte niet.', ph_phase_not_taken: 'Fasen wisselen mislukt: de laadpaal bleef zoals hij was.', ph_phase_write_failed: 'Fasen wisselen mislukt: de instelling kon niet worden gewijzigd.', st_giving: 'Levert terug', scr_giving: 'Levert terug', fl_giving: 'levert terug', from_car: 'Uit de auto', bats_t: 'Batterijen', bat_off: 'niet gebruikt', bat_away: 'geen antwoord', bat_use: '{n} gebruiken', bat_reserve: 'Het profiel houdt {s} in de accu',
    c_not_connected: 'Geen auto aangesloten.', c_paused: 'Laden is gepauzeerd. Hervat om verder te laden in de gekozen modus.', ev_pause: 'Laden pauzeren', ev_paused_l: 'Gepauzeerd', ev_pause_l: 'Pauze', ev_resume: 'Laden hervatten', c_mode_off: 'Laden staat uit.', c_below_min_soc: 'Voorrang laden: vol vermogen tot de voorranglading, wat de prijs ook is.', c_priority_kwh: 'Voorrang laden: de eerste kWh van deze sessie op vol vermogen, wat de prijs ook is.', c_price_above_cap: 'Wacht: de prijs is hoger dan je grens (de zon laadt wel).', prio_soc: 'Voorrang laden tot', rt_title: 'Reactietest', rt_start: 'Reactietest starten', rt_stop: 'Stoppen', rt_apply: '{v} s als reactietijd gebruiken', rt_applied: 'Reactietijd ingesteld op {v} s.', rt_about_battery: 'Geeft de accu een vaste laadstap, terug naar 0, een ontlaadstap en terug naar 0, en meet op de snelle meter hoe lang het volgen duurt. Duurt 1–3 minuten.', rt_about_solar: 'Begrenst de omvormer tot de helft van wat hij nu levert en geeft hem daarna weer vrij, en meet op de snelle meter hoe lang het volgen duurt. Vraagt minstens 600 W zon.', rt_about_charger: 'Zet de laadstroom een paar ampère boven het minimum en weer terug, en meet op de snelle netmeter hoe lang de auto erover doet. Er moet een auto laden.', rt_busy: 'Bezig: stap {i} van {n} ({l})…', rt_step: 'Stap', rt_change: 'Verandering', rt_dead: 'Dode tijd', rt_t90: 'Tot 90 %', rt_none: 'geen reactie', rt_l_start: 'rustige start', rt_l_charge: 'laden', rt_l_idle: 'terug naar 0', rt_l_discharge: 'ontladen', rt_l_limit: 'begrenzen', rt_l_release: 'vrijgeven', rt_l_up: 'stroom omhoog', rt_l_down: 'stroom omlaag', rt_res_dead: 'Dode tijd (mediaan)', rt_res_t90: 'Reactietijd tot 90 % (mediaan)', rt_setting: 'Ingestelde reactietijd', rt_advice: 'Geadviseerde reactietijd', rt_when: 'Gemeten {t}.', rt_end_failed: 'De test is gestopt: {r}', rt_end_stopped: 'De test is gestopt.', rt_why_no_fast_meter: 'Alleen beschikbaar met een snelle meter: stel er een in bij de instellingen (accu: Accuvermogen (snelle meter); zon: Zonnevermogen (snelle meter); laadpaal: de snelle netmeter).', rt_why_no_pv_limit: 'Vraagt een begrenzingsentiteit (een getal) voor de omvormer.', rt_why_no_pv_peak: 'Vraagt het piekvermogen van de omvormer.', rt_why_shadow: 'Zet eerst de HomeEMS-sturing aan (nu schaduwmodus).', rt_why_running: 'Er loopt al een andere reactietest.', rt_why_mode_off: 'De accu staat uit.', rt_why_efficiency_test: 'Er loopt een rendementstest.', rt_why_soc_unknown: 'De laadtoestand van de accu is onbekend.', rt_why_soc_edge: 'De accu is (bijna) leeg of vol.', rt_why_too_small: 'Het vermogen van de accu is te klein voor de test.', rt_why_too_little_sun: 'Nu te weinig zon (minstens 600 W).', rt_why_not_connected: 'Geen auto aangesloten.', rt_why_no_room: 'Te weinig ruimte op de netaansluiting voor de stap.', rt_why_overload: 'De netaansluiting bereikte zijn grens.', rt_why_no_meter: 'De snelle meter gaf geen waarden.', rt_why_no_result: 'Geen resultaat om toe te passen.', rt_why_no_measurement: 'Het net werd niet meer gemeten.', rt_why_paused: 'Het laden is gepauzeerd.', rt_why_no_setting: 'Dit apparaat heeft geen reactietijd om in te stellen.', rt_why_other: 'er ging iets mis ({e}).', rt_why_stopped: 'gestopt', rt_why_timeout: 'het duurde te lang (het apparaat volgde niet meer).', rt_timed: 'Gemeten vanaf het moment dat het setpoint naar het apparaat is verzonden.', rt_send: 'Het verzenden duurde tot {v} s na het begin van de stap.', target_kwh: 'Laaddoel (zonder laadtoestand)', prio_kwh: 'Voorrang laden zonder laadtoestand', max_current: 'Maximale laadstroom', price_cap: 'Alleen laden onder', no_limit: 'geen grens', session_kwh: 'Geladen deze sessie', bat_helps: 'Accu helpt laden', ev_off: 'uit', ev_yes: 'ja', ev_no: 'nee', ev_settings_about: 'Voorrang laden gaat altijd eerst, wat de prijs ook is. Boven de prijsgrens laadt alleen de zon. Of de accu helpt stel je in bij de accu (Auto laden met accu).',
    c_full: 'Auto is vol.', c_car_full: 'De auto is zelf gestopt met laden, bij zijn eigen grens.', c_car_full_v: 'De auto is zelf gestopt met laden bij {v}: zijn eigen grens.', c_sun_bridge: 'Te weinig zon: laadt zo laag mogelijk met wat stroom van het net. Komt er niet meer zon, dan stopt het om {t}.', c_solar: 'Laadt met zonne-overschot.',
    c_no_plan: 'Laadt nu en wacht niet op goedkope uren: plannen lukt niet (bijvoorbeeld zonder prijzen) en anders is de auto niet op tijd klaar.', c_target_reached: 'Doel bereikt.', c_unreachable: 'Laadpaal niet bereikbaar.', st_offline: 'Niet bereikbaar', st_offline_l: 'Laadpaal niet bereikbaar', offline_since: 'Geen contact sinds {t}. Sessie en vertrektijd blijven bewaard.', c_waits_tag: 'Aangesloten, wachten op tag', tag_wait_hint: 'Houd je laadpas of tag voor de laadpaal.', st_wait_tag: 'Wachten op tag', car_now: 'Auto', dep_next: 'Eerstvolgende', st_ready: 'Klaar', st_starting: 'Laden wordt gestart', st_starting_s: 'Starten…', scr_starting: 'Laden wordt gestart', starting_note: 'De laadpaal staat aan; de auto begint meestal binnen zo’n {s} s met laden.', starting_note0: 'De laadpaal staat aan; de auto begint zo met laden.', scr_idle: 'Niet aangesloten', scr_charging: 'Laden', scr_charging_sub: 'Je auto laadt thuis.', scr_waiting: 'Aangesloten', scr_paused: 'Gepauzeerd', scr_done: 'Klaar', scr_ring_idle: 'Geen auto', soc_unknown_s: 'Onbekend', prot_ev: 'Begrensd op {a} A om de aansluiting te beschermen (wil {w} A)', prot_ev_up: 'schaalt op over {t}', prot_ev_room: 'schaalt op wanneer het huisverbruik vermindert', prot_bat_charge: 'Laadt met {a} i.p.v. {w} om de aansluiting te beschermen; schaalt op zodra er ruimte is', prot_bat_guard: 'Ontlaadt {w} extra om de aansluiting te beschermen', prot_bat_back: 'teruggegeven over ca. {t}', prot_bat_hold: 'zolang het nodig is', cd_s: '{s} s', cd_ms: '{m} min {s} s', soc_l: 'Laadtoestand', soc_enter: 'Invullen', soc_change: 'Wijzigen', soc_manual: 'ingevuld', soc_dlg_t: 'Laadtoestand van {n}', soc_dlg_hint: 'Wat de auto nu aangeeft. HomeEMS rekent hiermee door met de geladen energie, tot de auto wordt losgekoppeld; daarna telt het laaddoel in kWh weer.', soc_save: 'Opslaan', soc_cancel: 'Annuleren', scr_target: 'doel {v}', scr_est: 'geschat', scr_speed: 'Laadsnelheid', scr_left: 'Resterende tijd', scr_cost: 'Kosten deze sessie', scr_plan_idle: 'Slim laden', scr_plan_from: 'Gepland vanaf {t}', scr_plan_now: 'Laadt nu', scr_plan_none: 'Niets gepland', scr_rate: 'Stroomprijs', not_connected_t: 'Niet aangesloten', plug_in_hint: 'Sluit een auto aan om te laden', connected_t: 'Aangesloten', ses_sun_l: 'Zon', ses_ready: 'Klaar om', ses_ready_now: 'Nu', ev_mode_t: 'Laadmodus', pc_peak: 'tot {v}', dep_day_later: 'Een dag later', dep_date: 'Kies een datum', dep_date_l: 'Vertrek op', dep_none: 'Geen vertrek', dep_at: 'Geladen vóór {t}.', dep_none_l: 'Geen vertrektijd: laadt op de goedkoopste momenten binnen de bekende prijzen.', ses_kwh: 'Geladen', dur_hm: '{h} u {m} min', dur_m: '{m} min', pc_soc: 'Laadtoestand', pc_kwh: 'Geladen (kWh)', pc_power: 'Laadvermogen', pc_target: 'doel {v}', pc_title: 'Planning: laadvermogen en laadtoestand', pc_open: 'Klik voor details', pc_close: 'Sluiten', fs_open: 'Volledig scherm', pc_quarters: 'Per kwartier', pc_col_time: 'Tijd', pc_col_cost: 'Kosten', pc_charged: 'geladen', pc_planned: 'gepland', pc_none_q: 'Niets geladen of gepland in deze periode.', car_unknown: 'Onbekend (geen tag herkend)', t_pfc: 'Prijsvoorspelling', t_pfc_learn: 'aan het leren ({d} van 5 dagen prijzen)', t_pfc_v: 'gemiddeld ±{v} ernaast ({n} uur nagekeken)', t_pfc_wait: 'tot {h} uur vooruit; de fout is bekend zodra de echte prijzen komen', t_meter_grid: 'Netmeter', t_meter_solar: 'Zonmeter', t_meter_battery: 'Accumeter', t_delay_v: 'loopt {v} s achter (geleerd)', t_dev_v: 'snelle meter {v}', t_house_m: 'Huisverbruik berekend met', t_house_fast: 'de snelle meters (automatisch)', t_house_combined: 'hybride meters (automatisch)', t_house_accurate: 'de geijkte meters (automatisch)', nt_t: 'Meldingen', nt_ev_connect: 'Aansluiten', nt_ev_disconnect: 'Loskoppelen', nt_ev_power: 'Vermogen aangepast', nt_noperson: 'Je gebruiker is geen persoon in Home Assistant (Instellingen › Personen), dus meldingen kun je niet instellen.', nt_nophone: 'Geen telefoon met de Home Assistant-app gevonden bij jou: meldingen gaan naar de Companion-app van je apparaattrackers.', nt_to: 'Naar: {p}', nt_tag: 'Tag {t}', nt_notags: 'Nog geen tags bekend: houd een pas voor de laadpaal, of voeg een auto toe met zijn tags.', nt_err: 'Opslaan mislukt: {e}', nt_hint: 'Zet de tags aan waarmee jij laadt ({p}) en kies wat je wilt horen. Alleen jij ziet dit.', nt_mytag: 'Mijn tag', replan_b: 'Opnieuw plannen', replan_busy: 'Bezig met plannen…', busy_history: 'Recente historie lezen', busy_plan: 'Planning maken', busy_left: 'nog ca. {t}', busy_almost: 'bijna klaar', busy_wait: 'even geduld', tag_l: 'Tag', tag_none: 'Geen (zonder pas gestart)', tag_free: 'niet gekoppeld aan een auto', tag_hint: 'Koppel deze tag aan een auto: Instellingen › Apparaten en diensten › HomeEMS › auto toevoegen (een auto kan meerdere tags hebben).', c_charge_on: 'Laadt door op vol vermogen tot de auto zelf stopt (de geschatte laadtoestand wordt genegeerd).', ev_charge_on: 'Toch doorladen', ev_charge_on_stop: 'Doorladen stoppen', ev_charge_on_t: 'De geschatte laadtoestand kan ernaast zitten: laad door tot de auto zelf vol is.', c_normal: 'Laadt (normaal).', c_fast: 'Laadt op vol vermogen.',
    c_planned: 'Laadt nu: een gepland goedkoop moment.', c_waiting_for_cheap_slot: 'Wacht op een goedkoper moment.', c_identifying_car: 'Net aangesloten: wacht tot de laadpas laat zien welke auto het is.', c_card_settling: 'Net aangesloten: laden kan vanaf twee minuten na het aansluiten, zodat de laadpaal de laadpas niet kwijtraakt.',
    s_idle: 'Inactief', s_waiting: 'Gepland', s_starting: 'Starten', s_running: 'Bezig', s_done: 'Klaar', s_uncertain: 'Onzeker',
    s_expired: 'Verlopen', s_failed: 'Mislukt', s_cancelled: 'Geannuleerd',
    m_auto: 'Automatisch', m_zero_grid: 'Nul op de meter', m_charge: 'Laden', m_hold: 'Vasthouden', m_off: 'Uit',
    e_off: 'Uit', e_solar: 'Zon', e_normal: 'Normaal', e_fast: 'Snel', e_smart: 'Slim', md_off: 'Uit: de auto wordt niet geladen, ook niet de voorranglading.', md_solar: 'Zon: laadt alleen op overschot aan zonnestroom, tot een volle accu.', md_smart: 'Slim: haalt het doel vóór de vertrektijd in de goedkoopste uren en gebruikt daarnaast overschot aan zonnestroom.', md_normal: 'Normaal: laadt direct op volle stroom tot het doel.', md_fast: 'Snel: laadt direct op volle stroom tot het doel; de thuisaccu maakt ruimte op de netaansluiting voor de auto.',
    cheap_exp: 'goedkoop → duur', measured_line: 'gemeten', expected_line: 'verwacht', off_scale: 'onder de schaal', trade_margin: 'Min. winst per kWh', trade_reserve: 'Buffer bovenop huisverbruik',
    fl_title: 'Nu', fl_solar: 'Zon', fl_grid: 'Net', fl_bat: 'Accu', fl_house: 'Huis', fl_ev: 'Auto', fl_charger: 'Laadpaal',
    fl_import: 'afname', fl_export: 'teruglevering', fl_charging: 'laadt', fl_discharging: 'ontlaadt', fl_idle: 'rust',
    st_by_solar: 'Gevoed door de zon', st_by_battery: 'Gevoed door de accu', st_by_grid: 'Gevoed door het net', st_by_car: 'Gevoed door de auto', st_quiet: 'Nu weinig verbruik',
    nx_charge_grid: 'Laden van het net om {t}', nx_charge_solar: 'Laden met zon om {t}', nx_discharge: 'Ontladen om {t}', nx_export: 'Verkopen om {t}',
    nxt_charge_grid: 'De accu laadt rond {t} van het net, als stroom {p} per kWh kost.',
    nxt_charge_solar: 'De accu slaat vanaf ongeveer {t} het zonne-overschot op.',
    nxt_discharge: 'De accu gaat rond {t} je huis voeden om netstroom van {p} per kWh te vermijden.',
    nxt_export: 'De accu verkoopt rond {t} aan het net, voor {p} per kWh.',
    bb_title: 'Accuverdeling', bb_limit: 'Ontlaadlimiet', bb_house: 'Huis tot het volgende laden', bb_house_open: 'Huis, komende uren',
    bb_buffer: 'Buffer', bb_trade: 'Te handelen', bb_top: 'Boven de laadlimiet', bb_until: 'tot {t}',
    bb_extra: '+{v} kWh extra: verbruik ligt {p} boven de verwachting', bb_trade_full: 'tot {r} kWh bij een volle accu', bb_short: '{v} kWh tekort: van het net',
    bb_of: 'van {v} kWh', bb_empty: 'Leeg: ruimte om te laden', bb_trade_off: 'handelen staat uit',
    bb_now: 'nu {p}', pl_title: 'Gepland, komende {h} uur', pl_sell: 'Verkopen aan het net', pl_discharge: 'Huis voeden', pl_charge: 'Laden',
    pl_none: 'niet gepland', pl_none_sell: 'niet gepland: het loont nu niet', pl_more: '(+{n} keer)', pl_earns: 'levert {v} op',
    pl_split: '{s} zon ({sk} kWh) · {g} net ({gk} kWh)',
    bb_hatched: 'gestreept = niet in gebruik', bb_held: 'vastgehouden na verkoop', bb_stored: 'nu geladen: {p} ({v} kWh)',
    k_heating: 'Verwarming', k_cooling: 'Koeling', k_hot_water: 'Warm water', k_switched: 'Schakelbare verbruiker',
    l_heating_boost: 'Voorverwarmen: stroom is goedkoop of de zon schijnt.', l_heating_eco: 'Iets koeler: stroom is nu duur.',
    l_heating_normal: 'Op comforttemperatuur.',
    l_cooling_boost: 'Voorkoelen: stroom is goedkoop of de zon schijnt.', l_cooling_eco: 'Iets warmer: stroom is nu duur.',
    l_cooling_normal: 'Op comforttemperatuur.',
    l_hot_water_boost: 'Water verder opwarmen: stroom is goedkoop of de zon schijnt.', l_hot_water_eco: 'Zuinig: stroom is nu duur.',
    l_hot_water_normal: 'Op normale temperatuur.',
    l_on: 'Draait: een gepland goedkoop moment.', l_surplus: 'Draait op zonne-overschot.', l_free: 'Met rust gelaten: alleen bij zonne-overschot in gebruik.', lr_no_room: 'Wacht: nu geen ruimte op de netaansluiting.', lr_no_temperature: 'Uit: de temperatuur is niet bekend, controleer de sensor.',
    lr_other_mode: 'In gebruik in een andere stand: met rust gelaten.', l_off: 'Uit tot het volgende geplande moment.',
    lr_min_on_time: 'Blijft aan voor de minimale aan-tijd.', lr_min_off_time: 'Blijft uit voor de minimale uit-tijd.',
    lr_below_min: 'Aan: onder de ondergrens.', lr_above_max: 'Uit: boven de bovengrens.',
    lr_waiting_interval: 'Wacht even voordat de instelling weer verandert.', lr_hvac_mode_unsupported: 'Niet aangezet: het apparaat heeft de gekozen modus niet (zie zijn instellingen).', lr_no_comfort_temperature: 'Geen comforttemperatuur ingesteld.',
    lr_no_setpoint: 'Met rust gelaten: het apparaat meldt niet op welke temperatuur het staat.', lr_outside_limits: 'Met rust gelaten: de ingestelde temperatuur ligt buiten de onder- en bovengrens (zie zijn instellingen).', lr_is_off: 'Uit: HomeEMS telt alleen graden op als het aan staat.',
    l_legionella: 'Heet tegen legionella: {a} van {b} min heet genoeg.', l_warmer: 'Zonne-overschot: {n} warmer dan de {t} waarop het stond. Daarna komt de oude waarde terug.', l_colder: 'Zonne-overschot: {n} kouder dan de {t} waarop het stond. Daarna komt de oude waarde terug.',
    lg_row: 'Tegen legionella', lg_last: 'laatst {t}', lg_never: 'nog niet', lg_due: 'vóór {t}', lg_plan: 'gepland {t}', lg_now: 'Nu heet stoken',
    k_hybrid: 'Gas of stroom', hy_electricity: 'Stroom', hy_gas: 'Gas', hy_unknown: 'Andere stand', hy_cost: 'Warmte nu: stroom {e}, gas {g} per kWh.', hy_strip: 'Komende uren', hy_out: '{t} buiten, COP {c}',
    hy_cheapest: 'Dit uur het goedkoopst.', hy_small_difference: 'Nauwelijks verschil: blijft zoals het is.', hy_too_cold: 'Te koud buiten voor alleen de warmtepomp: gas.', hy_no_temperature: 'De buitentemperatuur is niet bekend (zie Instellingen, Voorspelling): blijft zoals het is.',
    hy_no_gas_price: 'De gasprijs is niet bekend: blijft zoals het is.', hy_no_price: 'De stroomprijs is niet bekend: blijft zoals het is.', hy_by_hand: 'Met de hand gekozen: met rust gelaten tot een andere bron het goedkoopst wordt.', hy_waiting_interval: 'Wacht even voordat de bron weer wisselt.', hy_unavailable: 'De bron van de warmtepomp is niet bereikbaar.',
    l_not_controlled: 'Niet gestuurd door HomeEMS.',
    tuning: 'Zelflerend', t_learning: 'Aan het leren', t_tuned: 'Afgesteld', t_off: 'Uit',
    t_intro: 'HomeEMS kijkt hoe je apparaten reageren en stemt de regeling daarop af.',
    t_response: 'Reactie accu', t_response_v: '{v} s', t_strength: 'Regeling', t_strength_v: 'P {p} · I {i}',
    eff_title: 'Rendement per vermogen', et_show: 'Meetwaarden bekijken', et_hide: 'Meetwaarden verbergen', et_rt_meas: 'Heen en terug gemeten met {src} over {n} hele cyclus/cycli: {v}. Dit bepaalt het niveau van de curve; de SoC sluit alleen een cyclus af.', et_rt_open: 'Heen en terug met {src}: een cyclus telt zodra minstens een halve accu erin en eruit is gegaan en hij weer op ongeveer dezelfde SoC staat (nu {i} in, {o} uit).', et_rt_src_plug: 'de slimme stekker', et_rt_src_counter: 'de accutellers', et_counters: 'Accutellers: geladen {i} · ontladen {o}', et_counter_rt: 'Heen en terug volgens de eigen tellers van de accu over {d} dagen: {v} ({i} in, {o} uit, {s} nog opgeslagen).', et_source_counter: 'Gemeten met de eigen energietellers van de accu ({n} runs), anders met zijn vermogen.', et_monitor: 'Voortgang van de test', et_col_step: 'Deel', et_col_got: 'Gemeten', et_col_state: 'Uitkomst', et_s_measured: 'volgt', et_s_measured_low: 'gemeten (begrensd op {w})', et_s_no_response: 'volgt niet (onder zijn minimum)', et_s_limit: 'maximum bereikt', et_s_skipped: 'niet nodig (boven het maximum)', et_s_soc_limit: 'accu vol of leeg', et_s_no_data: 'geen meting', et_s_stopped: 'gestopt', et_s_paused: 'gepauzeerd', et_s_grid_limited: 'begrensd door de aansluiting', et_s_wait: 'wacht op de accu {s} s', et_s_settle: 'inregelen {s} s', et_s_measure: 'meten {s} / 60 s', et_now: 'Nu: SoC {soc} · doel {sp} · accu {bw}', et_now_plug: ' · stekker {pw}', et_chart_power: 'Vermogen (kW)', et_chart_soc: 'Laadtoestand (%)', et_setpoint: 'Doel', et_battery: 'Accu', et_plug_line: 'Slimme stekker', et_min: 'Minuten sinds de start', et_forget: 'Geleerde waarden wissen', et_forget_confirm: 'Het geleerde accurendement wissen? De curves beginnen weer bij de instellingen en leren vanaf nu opnieuw van wat er gemeten wordt.', et_plug: 'Slimme stekker: {w} · meter {k}', et_source_plug: 'Alleen gemeten met de slimme stekker ({n} runs met zijn energiemeter).', et_source_bat: 'Gemeten met de accu zelf.', et_runs: '{c} laad- en {d} ontlaadruns gemeten.', et_stop: 'Test stoppen', et_about: 'De round-trip-test laadt en ontlaadt {p}% van de accu (de stap die je instelt; kleiner is sneller, groter nauwkeuriger) op 100, 350, 800, 2500 en 3500 W, hooguit wat de accu kan. Dat geeft het rendement per vermogen. Er wordt geteld van de ene verandering van de laadtoestand tot de volgende, met één meter: de slimme stekker, anders de accu zelf. Laden haalt stroom uit het net; ontladen boven je verbruik levert terug.', et_confirm: 'De round-trip-test nu starten? De accu laadt en ontlaadt dan zo’n {t} op {n} vermogens, ook uit en naar het net.', et_running: '{k} loopt: deel {n} van {m}, {d} op {w} ({t}), nog ongeveer {l}', et_charge: 'laden', et_discharge: 'ontladen', et_done: 'Laatste test klaar.', et_done_skip: 'Laatste test klaar; {n} stap(pen) konden niet gemeten worden.', et_stopped: 'Laatste test is gestopt.', et_need_control: 'De test moet de apparaten kunnen aansturen (niet in schaduwmodus).', eff_rt: 'Heen en terug', eff_key: 'doorgetrokken: gemeten · gestippeld: aangenomen', eff_rt_note: 'Heen en terug: geladen en teruggegeven op dit vermogen. Alleen de round-trip wordt gemeten, met één meter (de slimme stekker, anders de accu zelf). Nu (geladen op vol vermogen, teruggegeven op wat het huis gebruikt) ongeveer {v}.', eff_power: 'Vermogen', peak_lbl: 'piek (hoogste minuut)', t_eff: 'Rendement heen en terug', t_eff_span: '{a} bij {p} – {b} bij {q}', t_phases: '{n}: laadt met {v} van nominaal', et_s_start: 'wacht tot de laadtoestand verandert', et_s_progress: '{a} van {b}% · {m} min', et_s_too_slow: 'te traag (begrensd)', et_pairs: 'Round-trip tot nu toe: {v}', em_title: 'Rendement voor de planning', em_internet: 'Gepubliceerde curve', em_roundtrip: 'Round-trip-test', em_at: '{v} bij {w}', em_src_internet: 'Nu: de gepubliceerde curve van {m}: {v}.', em_src_setting: 'Geen gepubliceerde waarden voor deze accu ({m}): de round-trip uit de instellingen wordt gebruikt.', em_src_test: 'Nu: wat de {k} op {t} gemeten heeft.', em_not_tested: 'De {k} is nog niet gedaan: tot dan wordt de gepubliceerde curve gebruikt.', em_model: 'Gepubliceerd voor {m}: {v}.', em_learn_on: 'Bijleren uit gebruik: aan; dagelijks gebruik meet een round-trip van {v}, die het niveau bepaalt.', em_learn_wait: 'Bijleren uit gebruik: aan; nog niet genoeg gemeten.', em_manual: 'Eigen tabel', em_src_manual: 'Je eigen tabel: {v}.', em_no_table: 'Nog geen tabel opgeslagen: vul hem hieronder in en sla op. Tot dan wordt de gepubliceerde curve gebruikt.', em_tbl_about: 'Je eigen rendement heen en terug (laden en teruggeven) per vermogen. Tussen de rijen wordt geïnterpoleerd, daarbuiten vlak gehouden. Bijleren uit gebruik past hem niet aan.', em_tbl_w: 'Vermogen (W)', em_tbl_p: 'Rendement (%)', em_tbl_add: '+ Rij', em_tbl_del: 'Rij verwijderen', em_tbl_save: 'Tabel opslaan', em_tbl_clear: 'Tabel wissen', em_tbl_clear_confirm: 'Je eigen tabel wissen? Dan wordt de gepubliceerde curve weer gebruikt.', em_tbl_saved: 'Opgeslagen: de planning gebruikt vanaf nu je tabel.', em_tbl_cleared: 'Tabel gewist: de gepubliceerde curve wordt weer gebruikt.', em_tbl_bad: 'Controleer de tabel: elk vermogen boven 0 W en maar één keer, elk percentage tussen 30 en 100.', em_learn_manual: 'Je tabel wordt gebruikt zoals ingevuld: bijleren uit gebruik past hem niet aan.', em_learn_off: 'Bijleren uit gebruik: uit.', em_learn_btn_on: 'Bijleren uit gebruik: aan', em_learn_btn_off: 'Bijleren uit gebruik: uit', em_res: '{k} van {t} ({p}% per deel): {v}. In totaal {i} erin, {o} eruit, {l} verloren: {r}.', em_partial: '(eerder gestopt: wat gemeten is)', em_step: 'Round-trip-test: stap (laadtoestand per deel)', em_start_rt: '▶ Round-trip-test starten (~{t})', em_hdr_internet: 'gepubliceerd', em_hdr_setting: 'uit de instellingen', em_hdr_manual: 'eigen tabel', em_hdr_roundtrip: 'round-trip-test', et_pause: 'Pauzeren', et_resume: 'Hervatten', et_paused: '{k} gepauzeerd bij deel {n} van {m}, nog ongeveer {l}. Hervat om verder te gaan: het deel dat bezig was begint opnieuw.', info_more: 'Meer informatie', info_less: 'Minder informatie', em_tests: 'Accutest', plug_one_way: 'De slimme stekker laat geen negatief vermogen zien als de accu ontlaadt, dus kan hij niet meten wat eruit komt. HomeEMS gebruikt hem niet en meet met de accu zelf. Kijk of de stekker vermogen in beide richtingen kan meten.', ck_title: 'Sensorcontrole', ck_about: 'HomeEMS controleert zijn sensoren terwijl hij werkt: of de netmeter de accu ziet (goed teken, goede grootte, snel genoeg), of het vermogen van de accu het goede teken en de goede eenheid heeft, of de accu zijn instelpunt de goede kant op volgt, en of de laadpaal het vermogen toont dat bij zijn stroom hoort. Hij oordeelt alleen op duidelijke momenten (een vast accuvermogen, laden met een bekende stroom), dus een oordeel kan een paar dagen duren. Een probleem staat ook als reparatiemelding onder Instellingen.', ck_grid: 'Netmeter', ck_battery: '{n}: vermogen', ck_setpoint: '{n}: instelpunt', ck_charger: '{n}: vermogen', ck_health: '{n}: capaciteit', ck_unknown: 'nog niet beoordeeld', ck_ok: 'in orde', ck_ok_delay: 'in orde · {s} s', ck_grid_blind: 'ziet de accu niet', ck_grid_sign: 'verkeerd teken', ck_grid_part: 'ziet maar een deel', ck_grid_scale: 'toont te veel', ck_grid_slow: 'traag', ck_battery_sign: 'verkeerd teken', ck_battery_unit: 'verkeerde eenheid', ck_setpoint_sign: 'werkt omgekeerd', ck_battery_slow: 'reageert traag', ck_charger_sign: 'verkeerd teken', ck_charger_unit: 'verkeerde eenheid', ck_charger_scale: 'te veel vermogen', ck_battery_health: 'loopt terug', wear_title: 'Slijtage', wear_v: '{v} per kWh', wear_from_price: 'Wat elke kWh de accu in of uit kost aan levensduur: de aanschafprijs {p} over {c} cycli van de hele capaciteit erin en eruit. De planning laadt en ontlaadt alleen als het prijsverschil de verliezen plus dit betaalt.', wear_from_setting: 'Wat elke kWh de accu in of uit kost aan levensduur, zoals ingesteld. Vul de aanschafprijs en het aantal cycli in bij de instellingen van de accu om het uit te laten rekenen.', health_title: 'Capaciteit', health_v: '{k} kWh · {p}', health_about: 'Gemeten uit de energie per procent bij laden en ontladen, één punt per dag als er iets nieuws is; {s} kWh bij het begin ({t}). Het percentage is wat er over is van dat begin.', health_trend: 'Trend: {v}% per jaar.', rp_title: 'Overzicht', rp_loading: 'Laden…', rp_error: 'Het overzicht kon niet worden geladen.', rp_period: 'Periode', rp_pdf: 'PDF downloaden', rp_busy: 'PDF maken…', rp_none: 'Nog geen metingen in deze periode: HomeEMS houdt de totalen vanaf nu bij.', rp_imp: 'Afgenomen', rp_exp: 'Teruggeleverd', rp_net: 'Netto kosten', rp_avg: 'gem. {v}/kWh', rp_sol: 'Zonne-opwek', rp_self_use: '{v} zelf gebruikt', rp_sav: 'Bespaard door accu', rp_tsav: 'Bespaard', sav_stored: '{a} (+ {v} in de accu)', stored_v: '{k} · {v} ({p}/kWh)', sav_split: 'accu {a} · zon {b}', sav_stored: '{a} (+ {v} in de accu)', stored_v: '{k} · {v} ({p}/kWh)', rp_bat_io: '{a} in · {b} uit', rp_chart_d: 'Per dag: afgenomen en teruggeleverd', rp_chart_m: 'Per maand: afgenomen en teruggeleverd', rp_net_law: 'Salderen stopt wettelijk op {d} (over {n} dagen).', rp_net_end: 'Salderen stopt op {d} (over {n} dagen).', rp_net_gave: 'Salderen leverde {v} meer op dan teruglevering zonder salderen.', rp_neg: '{h} uur met een prijs onder nul: {a} verdiend met verbruik, terugleveren kostte {c}.', rp_cut: 'De panelen zijn {h} uur beperkt.', rp_partial: 'Gemeten op {n} van {l} dagen.', pv_name: 'Zonnepanelen', pv_off: 'uit', pv_limited: 'beperkt tot {w}', pv_export_negative: 'Terugleveren kost nu geld (terugleverprijs onder nul): de panelen leveren alleen wat huis en accu gebruiken.', pv_import_negative: 'De prijs is onder nul: je krijgt betaald voor wat je afneemt, dus de panelen staan uit.', l_bridging: 'Draait op zonne-overschot; de volle accu vult de {w} aan die de zon tekortkomt.', l_bridge_wait: 'Pauzeert zodat de zon de accu weer vult; daarna mag het weer op overschot draaien.',
    t_one_phase: '{n}: laadt op 1 fase', t_power: '{n}: {v} als hij draait', t_osc: 'Slingeren gezien en gedempt: {v}×',
    t_fast_paused: 'Snel bijregelen gepauzeerd: de regeling slingerde ermee. Na 6 uur rust wordt het opnieuw geprobeerd.',
    t_fast_off: 'Snel bijregelen uit: de regeling slingerde er 3× mee. Reset de zelf-tuning om het opnieuw te proberen.',
    t_src: 'Zonbron: {n}', t_src_v: 'zit er gemiddeld {e} kWh per dag naast ({p}, {d} dagen)', t_src_wait: 'vergelijken: {d} van 3 dagen', t_src_best: 'dichtst bij', t_src_used: 'dichtst bij, gebruikt voor het plan',
    t_sun: 'Zonvoorspelling', t_sun_v: 'gemeten {p} van de voorspelling ({d} dagen)', t_sun_now: 'vandaag tot nu {p} van de voorspelling', t_sun_off: 'niet bijgesteld (leren staat uit)', t_sun_drop: '{n} weggelaten: voorspelt geen zon',
    t_cons: 'Verbruiksverwachting', t_cons_v: '{p} nauwkeuriger dan standaard ({d} dagen)', t_cons_same: 'standaardinstelling past het best ({d} dagen)',
    t_cons_how: 'Geleerd: {g}, {w} dagen historie{h}{y}{c}.', t_cons_year: ', dezelfde tijd van het jaar telt ook mee', t_g_weekday: 'zelfde weekdag telt het zwaarst', t_g_kind: 'werkdagen en weekend apart', t_g_none: 'elke dag gelijk',
    t_cons_hl: ', oudere dagen tellen minder', t_cons_live: ', volgt het verbruik van het laatste kwartier',
    t_reserve: 'Planningsreserve', t_reserve_v: '{f}× verwacht verbruik (dekt {q} van de tijdblokken)', t_check: 'Verwacht vs gemeten (laatste {h} u)', t_check_v: '{e} vs {m} ({p})', en_expect_line: 'vooraf verwacht', en_dev: 'apparaten (deel van verbruik)', en_price: 'prijs',
    t_reset: 'Wissen', t_wait: 'Nog aan het leren: heeft een paar uur sturen nodig.',
    no_device: 'Apparaat niet gevonden. Controleer "device" in de kaartinstellingen.', am_no_feasible_start: 'Geen start mogelijk vóór de klaar-tijd.', am_not_ready_in_time: 'Kon niet op tijd klaar zijn.', am_start_not_confirmed: 'De start is niet bevestigd: controleer het apparaat.', am_started_externally: 'Op het apparaat zelf gestart.', am_waiting_for_ready: 'Wacht tot het apparaat klaar is om te starten.', am_shadow_mode_not_started: 'Niet gestart: HomeEMS staat in schaduwmodus.', am_no_grid_measurement: 'Niet gestart: de netmeter geeft geen waarde.', am_not_ready: 'Niet gestart: het apparaat staat niet meer klaar.', k_charger: 'Laadpaal', k_appliance: 'Apparaat',
    connected: 'aangesloten', not_connected: 'niet aangesloten', still_needed: 'Nog nodig', cc_ready: 'Klaar {t}', cc_target: 'Doel', cc_no_appt: 'Geen afspraak: het vaste laaddoel geldt', planned_e: 'Gepland', from_t: 'vanaf {t}',
    exp_cost: 'Verwachte kosten', next_hours: 'Komende {h} uur', until_v: 'tot {t}', charging: 'laadt', discharging: 'ontlaadt',
    next_up: 'Hierna', saves_plan: 'Bespaart in deze planning', stored_cost: 'Opgeslagen energie (inkoop)', bar_is_soc: 'hoogte = lading',
    price_title: 'Stroomprijs', no_prices: 'Nog geen prijzen.', per_kwh_now: 'per kWh nu', export_short: 'teruglevering',
    cheapest: 'Goedkoopst', dearest: 'Duurst', average: 'Gemiddeld', best_block: 'Goedkoopste {h} uur achter elkaar',
    starts_at: 'Start {t}', ready_by_l: 'Klaar om', duration: 'Duur', energy: 'Energie', cost_l: 'Kosten',
    saves_v: 'Bespaart {v} ten opzichte van nu starten.', planned_run: 'geplande run',
  },
};
// notices (the bell), the target in km, a trip from the calendar and smart charging in the report
Object.assign(I18N.en, {
  tab_notices: 'Notifications', tab_settings: 'Settings', gear_t: 'Settings', nb_bell: 'Notifications', nb_empty: 'No notifications. HomeEMS shows here what you should know: prices below zero, a car to plug in, a trip from the calendar, sensor problems.',
  nb_dismiss: 'Dismiss', nb_issue: 'Repair notice', nb_open: 'Open in Settings',
  nb_negative_now: 'Price below zero now', nb_negative_now_b: 'Import {i} · export {e}.',
  nb_neg_pv: 'The solar panels are limited.', nb_neg_cars: 'Charging on: {v}.', nb_neg_loads: 'Controlled devices run on it.',
  nb_negative_soon: 'Price below zero {a} – {b}', nb_negative_soon_b: 'Lowest import {i}, export {e}.',
  nb_soon_pv: 'The solar panels will be limited then.', nb_soon_cars: 'Charges on then: {v}.',
  nb_surplus: '{c}: solar power to spare', nb_surplus_b: '{b}{w} goes to the grid. The car could still take about {k} kWh today: plug it in.', nb_surplus_bat: 'The home battery is full. ',
  tr_surplus: 'Solar power to spare', tr_surplus_on: 'Tell me when the home battery is full, much solar power goes to the grid and the car is not plugged in', tr_surplus_w: 'From this much to the grid', tr_surplus_kwh: 'Only when it can still take', tr_surplus_about: 'At most once a day, on the phones of those who are at home.',
  nb_plug: '{c}: plug the car in', nb_plug_b: 'Departure {t}: {k} kWh still needed{x}.', nb_plug_trip: ' for {v}',
  nb_trip: '{c}: trip {v}', nb_trip_km: 'Departure {t} · about {km} km there and back · charges to {s}.',
  nb_trip_nf: 'Departure {t} · location “{l}” not found: charges to the target ({s}).', nb_trip_plain: 'Departure {t} · charges to {s}.',
  nb_month: 'Saved in {m}: {v}', nb_month_b: 'Net cost {n}.', nb_eff: 'The efficiency of the battery is off', nb_eff_b: 'The plan counts with {a}, the battery\'s energy meters say {b}.', nb_eff_high: 'Charging can then look like it earns while it costs money.', nb_eff_low: 'The battery is then used less than would pay.', nb_eff_do: 'Choose a measured efficiency for the battery, or correct your table.', sav_more: '{v} of it still in the battery', sav_less: '{v} came from what was stored before', nb_m_bat: 'battery {v}', nb_m_sol: 'solar {v}', nb_m_ev: 'smart charging {v}',
  unit_pct: 'Percent', unit_km: 'Kilometres',
  tr_title: 'Reminders and trips', tr_sm: 'Charging on solar surplus', tr_sm_l: 'How', tr_sm_standard: 'Standard', tr_sm_pure: 'Pure sun', tr_sm_hybrid: 'Hybrid',
  tr_sm_about_standard: 'With the start and stop delay from the settings of the charger.', tr_sm_about_pure: 'Sun only: with too little surplus the charging stops at once. It starts again once there is enough without a break.',
  tr_sm_about_hybrid: 'Too little sun is filled up from the grid for a while, at the lowest charging power. The more it is short, the sooner the charging stops. How soon is set in the settings of HomeEMS, at the charger.', tr_sm_back: 'Enough sun without a break before starting', tr_sm_slack: 'A shortfall that does not count, up to',
  tr_sun: 'Solar surplus to the car in every mode, also past its target', tr_negative: 'Charge on at a price below zero', tr_reminder: 'Reminder to plug in',
  tr_reminder_on: 'Remind me when the car is not plugged in and the next departure needs a charge', tr_time: 'At', tr_people: 'Also on the phone of',
  tr_calendar: 'Departures from a calendar', tr_cal: 'Calendar', tr_none: 'None', tr_no_cal: 'No calendar in Home Assistant: use a calendar link.',
  tr_url: 'Calendar link (iCal)', tr_url_ph: 'https://… or webcal://… (.ics)', tr_url_set: 'Set ({h}): type a new link to replace it', tr_url_clear: 'Remove link',
  tr_url_about: 'Next to or instead of the calendar of Home Assistant: the address of an .ics calendar, e.g. the secret address of Google, Outlook or iCloud. Keep it private: it gives access to the calendar.',
  tr_url_removed: 'Link removed: saved with Save.',
  nb_ical: '{c}: calendar link cannot be read', nb_ical_b: 'HomeEMS cannot read the calendar link ({e}) for an hour now. Check the link in the charger settings; the last departure found is kept meanwhile.',
  tr_filter: 'Only events with', tr_filter_ph: 'a word, e.g. car (empty: all)', tr_lead: 'Leave before the event',
  tr_distance: 'Charge for the distance to the location', tr_geocode: 'Addresses', tr_geo_off: 'Only zones of Home Assistant and coordinates are recognised. The distance is computed in Home Assistant itself.',
  tr_geo_ask: 'Also look addresses up…', tr_geo_title: 'Consent to look addresses up',
  tr_geo_text: 'To turn the location of an event (for example “Main Street 1, Springfield”) into a place, HomeEMS sends that location text to OpenStreetMap (nominatim.openstreetmap.org), once per address. Nothing else is sent: not your home, not the title or time of the event. The places found are kept in Home Assistant. You can withdraw the consent at any time; they are then removed.',
  tr_geo_yes: 'I consent', tr_geo_no: 'Cancel', tr_geo_on: 'Addresses are looked up at OpenStreetMap, with your consent{d}.', tr_geo_new: 'Consent given: saved with Save.',
  tr_geo_revoke: 'Withdraw consent', tr_geo_revoked: 'Consent withdrawn: saved with Save.',
  tr_reserve: 'Reserve on return', tr_consumption: 'Consumption (until learned)', tr_save: 'Save', tr_saving: 'Saving…',
  tr_saved: 'Saved: HomeEMS reloads with it.', tr_nothing: 'Nothing changed.', tr_error: 'Not saved: {e}', tr_admin: 'Only an administrator can change this.', c_negative_price: 'Charging on: the price is below zero.', target_km_l: 'Target in km', target_km_note: 'Charges to {s} for {km} km.',
  trip_v: '{t} · {v}',
  goal_src_cal: 'Follow calendar', goal_src_fixed: 'Fixed target', appt_l: 'Next event', appt_loc_l: 'Location',
  appt_ret_l: 'There and back', appt_ret_v: 'about {km} km', appt_dep_l: 'At departure', appt_leave_l: 'Departure',
  appt_leave_v: '{t} ({m} min before)', appt_note: 'Charges to {s} before {t}: {km} km there and back plus {r} km reserve.',
  appt_dep_unknown: 'follows once the car is known',
  appt_note_est: 'Before {t}: {km} km there and back plus {r} km reserve. How far to charge depends on the car: the percentage follows once it is known which car is plugged in{e}.',
  appt_est_car: ' (until then the planning assumes {s} for {c})', appt_est_own: " (until then the planning assumes {s}, from the charger's settings)",
  nb_trip_km_est: 'Departure {t} · about {km} km there and back · the percentage follows once the car is known.',
  appt_no_loc: 'The event has no location: charges to the fixed target ({s}) before departure.',
  appt_nf: 'Location “{l}” not found: charges to the fixed target ({s}) before departure.',
  appt_route_l: 'Trip that day', appt_route_v: '{n} events · about {km} km', rt_home: 'Home', rt_km: '{km} km', rt_nf: 'location not found: skipped', rt_noloc: 'no location: skipped',
  appt_note_route: 'Charges to {s} before {t}: {km} km for the whole trip of that day plus {r} km reserve.', tr_route: 'All events of that day as one trip',
  appt_no_dist: 'Charging for the distance is off (Settings): charges to the fixed target ({s}) before departure.',
  appt_none: 'No event in the next 14 days: the fixed target ({s}) and the departure time apply.', appt_fixed_l: 'Fixed target',
  rp_ev: 'Smart charging', rp_ev_n: '{n} sessions · {k} · against charging at once',
});
Object.assign(I18N.nl, {
  tab_notices: 'Meldingen', tab_settings: 'Instellingen', gear_t: 'Instellingen', nb_bell: 'Meldingen', nb_empty: 'Geen meldingen. HomeEMS laat hier zien wat je moet weten: prijzen onder nul, een auto die aan de stekker moet, een rit uit de agenda, sensorproblemen.',
  nb_dismiss: 'Wegdoen', nb_issue: 'Reparatiemelding', nb_open: 'Openen in Instellingen',
  nb_negative_now: 'Prijs nu onder nul', nb_negative_now_b: 'Afname {i} · teruglevering {e}.',
  nb_neg_pv: 'De zonnepanelen zijn beperkt.', nb_neg_cars: 'Doorladen: {v}.', nb_neg_loads: 'Gestuurde apparaten draaien erop.',
  nb_negative_soon: 'Prijs onder nul {a} – {b}', nb_negative_soon_b: 'Laagste afname {i}, teruglevering {e}.',
  nb_soon_pv: 'De zonnepanelen worden dan beperkt.', nb_soon_cars: 'Laadt dan door: {v}.',
  nb_surplus: '{c}: zonne-energie over', nb_surplus_b: '{b}Er gaat {w} naar het net. De auto kan vandaag nog zo\'n {k} kWh laden: steek de stekker erin.', nb_surplus_bat: 'De thuisbatterij is vol. ',
  tr_surplus: 'Zonne-energie over', tr_surplus_on: 'Meld het als de thuisbatterij vol is, er veel zonne-energie naar het net gaat en de auto niet is aangesloten', tr_surplus_w: 'Vanaf zoveel naar het net', tr_surplus_kwh: 'Alleen als er nog bij kan', tr_surplus_about: 'Hoogstens één keer per dag, op de telefoons van wie thuis is.',
  nb_plug: '{c}: stekker erin', nb_plug_b: 'Vertrek {t}: nog {k} kWh nodig{x}.', nb_plug_trip: ' voor {v}',
  nb_trip: '{c}: rit {v}', nb_trip_km: 'Vertrek {t} · ca. {km} km heen en terug · laadt tot {s}.',
  nb_trip_nf: 'Vertrek {t} · locatie “{l}” niet gevonden: laadt tot het doel ({s}).', nb_trip_plain: 'Vertrek {t} · laadt tot {s}.',
  nb_month: 'Bespaard in {m}: {v}', nb_month_b: 'Netto kosten {n}.', nb_eff: 'Het rendement van de accu klopt niet', nb_eff_b: 'De planning rekent met {a}, de energiemeters van de accu geven {b}.', nb_eff_high: 'Laden kan daardoor winst lijken terwijl het geld kost.', nb_eff_low: 'De accu wordt daardoor minder gebruikt dan loont.', nb_eff_do: 'Kies een gemeten accurendement, of pas je tabel aan.', sav_more: 'waarvan {v} nog in de accu', sav_less: '{v} kwam uit eerder opgeslagen stroom', nb_m_bat: 'accu {v}', nb_m_sol: 'zon {v}', nb_m_ev: 'slim laden {v}',
  unit_pct: 'Procent', unit_km: 'Kilometers',
  tr_title: 'Herinneringen en ritten', tr_sm: 'Laden op zonoverschot', tr_sm_l: 'Manier', tr_sm_standard: 'Standaard', tr_sm_pure: 'Puur zon', tr_sm_hybrid: 'Hybride',
  tr_sm_about_standard: 'Met de start- en stopvertraging uit de instellingen van de laadpaal.', tr_sm_about_pure: 'Alleen zon: bij te weinig overschot stopt het laden direct. Het begint weer als er onafgebroken genoeg is.',
  tr_sm_about_hybrid: 'Te weinig zon wordt een tijdje aangevuld uit het net, op het laagste laadvermogen. Hoe groter het tekort, hoe eerder het laden stopt. Hoe snel stel je in bij de instellingen van HomeEMS, bij de laadpaal.', tr_sm_back: 'Onafgebroken genoeg zon voor het starten', tr_sm_slack: 'Tekort dat niet meetelt, tot',
  tr_sun: 'Zonneoverschot in elke laadmodus naar de auto, ook voorbij het doel', tr_negative: 'Doorladen bij een prijs onder nul', tr_reminder: 'Herinnering om de stekker in te steken',
  tr_reminder_on: 'Herinner me als de auto niet aangesloten is en het volgende vertrek lading nodig heeft', tr_time: 'Om', tr_people: 'Ook op de telefoon van',
  tr_calendar: 'Vertrektijden uit een agenda', tr_cal: 'Agenda', tr_none: 'Geen', tr_no_cal: 'Geen agenda in Home Assistant: gebruik een agenda-link.',
  tr_url: 'Agenda-link (iCal)', tr_url_ph: 'https://… of webcal://… (.ics)', tr_url_set: 'Ingesteld ({h}): typ een nieuwe link om te vervangen', tr_url_clear: 'Link verwijderen',
  tr_url_about: 'Naast of in plaats van de agenda van Home Assistant: het adres van een .ics-agenda, bijv. het geheime adres van Google, Outlook of iCloud. Houd het privé: het geeft toegang tot de agenda.',
  tr_url_removed: 'Link verwijderd: wordt bewaard met Opslaan.',
  nb_ical: '{c}: agenda-link niet te lezen', nb_ical_b: 'HomeEMS kan de agenda-link al een uur niet lezen ({e}). Controleer de link bij de instellingen van de laadpaal; het laatst gevonden vertrek blijft zolang staan.',
  tr_filter: 'Alleen afspraken met', tr_filter_ph: 'een woord, bijv. auto (leeg: alle)', tr_lead: 'Vertrekken voor de afspraak',
  tr_distance: 'Laden voor de afstand naar de locatie', tr_geocode: 'Adressen', tr_geo_off: 'Alleen zones uit Home Assistant en coördinaten worden herkend. De afstand wordt in Home Assistant zelf berekend.',
  tr_geo_ask: 'Ook adressen opzoeken…', tr_geo_title: 'Toestemming om adressen op te zoeken',
  tr_geo_text: 'Om de locatie van een afspraak (bijv. “Stationsplein 1, Utrecht”) om te zetten naar een plaats, stuurt HomeEMS die locatietekst naar OpenStreetMap (nominatim.openstreetmap.org), één keer per adres. Verder gaat er niets heen: niet je thuisadres, niet de titel of tijd van de afspraak. De gevonden plaatsen blijven in Home Assistant. Je kunt de toestemming altijd intrekken; dan worden ze gewist.',
  tr_geo_yes: 'Ik geef toestemming', tr_geo_no: 'Annuleren', tr_geo_on: 'Adressen worden opgezocht bij OpenStreetMap, met je toestemming{d}.', tr_geo_new: 'Toestemming gegeven: wordt bewaard met Opslaan.',
  tr_geo_revoke: 'Toestemming intrekken', tr_geo_revoked: 'Toestemming ingetrokken: wordt bewaard met Opslaan.',
  tr_reserve: 'Reserve bij terugkomst', tr_consumption: 'Verbruik (tot het geleerd is)', tr_save: 'Opslaan', tr_saving: 'Opslaan…',
  tr_saved: 'Opgeslagen: HomeEMS laadt opnieuw.', tr_nothing: 'Niets gewijzigd.', tr_error: 'Niet opgeslagen: {e}', tr_admin: 'Alleen een beheerder kan dit wijzigen.', c_negative_price: 'Doorladen: de prijs is onder nul.', target_km_l: 'Laaddoel in km', target_km_note: 'Laadt tot {s} voor {km} km.',
  trip_v: '{t} · {v}',
  goal_src_cal: 'Volg agenda', goal_src_fixed: 'Vast laaddoel', appt_l: 'Eerstvolgende afspraak', appt_loc_l: 'Locatie',
  appt_ret_l: 'Retour', appt_ret_v: 'ca. {km} km', appt_dep_l: 'Bij vertrek', appt_leave_l: 'Vertrek',
  appt_leave_v: '{t} ({m} min ervoor)', appt_note: 'Laadt tot {s} vóór {t}: {km} km heen en terug plus {r} km reserve.',
  appt_dep_unknown: 'volgt als de auto bekend is',
  appt_note_est: 'Vóór {t}: {km} km heen en terug plus {r} km reserve. Hoe ver er geladen moet worden hangt af van de auto: het percentage volgt zodra bekend is welke auto er aan de laadpaal staat{e}.',
  appt_est_car: ' (tot dan rekent de planning met {s} voor de {c})', appt_est_own: ' (tot dan rekent de planning met {s}, volgens de instellingen van de laadpaal)',
  nb_trip_km_est: 'Vertrek {t} · ca. {km} km heen en terug · het percentage volgt als de auto bekend is.',
  appt_no_loc: 'De afspraak heeft geen locatie: laadt tot het vaste doel ({s}) vóór vertrek.',
  appt_nf: 'Locatie “{l}” niet gevonden: laadt tot het vaste doel ({s}) vóór vertrek.',
  appt_route_l: 'Rit die dag', appt_route_v: '{n} afspraken · ca. {km} km', rt_home: 'Thuis', rt_km: '{km} km', rt_nf: 'locatie niet gevonden: overgeslagen', rt_noloc: 'geen locatie: overgeslagen',
  appt_note_route: 'Laadt tot {s} vóór {t}: {km} km voor de hele rit van die dag plus {r} km reserve.', tr_route: 'Alle afspraken van die dag als één rit',
  appt_no_dist: 'Laden voor de afstand staat uit (Instellingen): laadt tot het vaste doel ({s}) vóór vertrek.',
  appt_none: 'Geen afspraak in de komende 14 dagen: het vaste laaddoel ({s}) en de vertrektijd gelden.', appt_fixed_l: 'Vast doel',
  rp_ev: 'Slim laden', rp_ev_n: '{n} sessies · {k} · t.o.v. direct laden',
});

/* ------------------------------------------------------------------ colors (validated set, see README) */
const PALETTE = {
  light: { house: '#257de0', devices: '#f47230', battery: '#00b894', solar: '#f2a600', discharge: '#6a4ce2',
           grid: '#e7e7e7', axis: '#c2c2c2', ink: '#191919', ink2: '#666666', past: 'rgba(0,0,0,.035)' },
  dark: { house: '#338ced', devices: '#e76624', battery: '#00a888', solar: '#d28e05', discharge: '#9887ef',
          grid: '#303030', axis: '#474747', ink: '#efefef', ink2: '#9c9c9c', past: 'rgba(255,255,255,.04)' },
};
PALETTE.navy = { house: '#5b8def', devices: '#fb923c', battery: '#34d399', solar: '#fbbf24', discharge: '#a78bfa',
  grid: 'rgba(255,255,255,.07)', axis: 'rgba(255,255,255,.24)', ink: '#eef1f6', ink2: '#94a0b4', past: 'rgba(255,255,255,.035)' };
// line icons (24 x 24, stroked)
const LINE_ICONS = {
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
  battery: '<rect x="2.5" y="7" width="17" height="10" rx="2.2"/><path d="M21.5 10.5v3"/>',
  home: '<path d="M3 11.5L12 4l9 7.5"/><path d="M5.5 9.8V20h13V9.8"/><path d="M10 20v-5h4v5"/>',
  grid: '<path d="M12 3L8 21M12 3l4 18M6.5 8h11M5.5 13h13M8.6 8l6.2 5M15.4 8l-6.2 5"/>',
  car: '<path d="M4 15.5V12l2.1-4.6c.3-.6.8-.9 1.5-.9h8.8c.7 0 1.2.3 1.5.9L20 12v3.5"/><path d="M3.5 15.5h17v2.5h-17z"/><path d="M5 18v1.5h2.5V18M16.5 18v1.5H19V18M4.5 12h15"/>',
  chevron: '<path d="M9 6l6 6-6 6"/>',
  heating: '<path d="M10 14.2V5.5a2 2 0 0 1 4 0v8.7a4 4 0 1 1-4 0z"/><path d="M12 9v8.5"/>',
  cooling: '<path d="M12 3v18M4.2 7.5l15.6 9M19.8 7.5l-15.6 9"/><path d="M9.8 4.6L12 6.5l2.2-1.9M9.8 19.4l2.2-1.9 2.2 1.9"/>',
  hot_water: '<path d="M12 3.5s6 6.3 6 10.5a6 6 0 0 1-12 0c0-4.2 6-10.5 6-10.5z"/><path d="M9.2 14.3a2.8 2.8 0 0 0 2.3 2.5"/>',
  switched: '<path d="M12 3.5v8"/><path d="M7.2 6.8a7 7 0 1 0 9.6 0"/>',
  washer: '<rect x="4.5" y="3" width="15" height="18" rx="2.2"/><circle cx="12" cy="13.5" r="4.3"/><path d="M7.5 6.3h2M15 6.3h1.5"/>',
  hybrid: '<path d="M12 3.5c.6 3.2 4.8 5 4.8 9.7a4.8 4.8 0 0 1-9.6 0c0-2.2 1.2-3.4 2-4.7.5 1 1 1.5 1.7 1.8.2-2.6-.2-4.7 1.1-6.8z"/>',
  tune: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
  plug: '<path d="M9 3v4.5M15 3v4.5"/><path d="M6.5 7.5h11v3.2a5.5 5.5 0 0 1-11 0z"/><path d="M12 16.2V21"/>',
};
const lineIcon = (name, size = 24, color = 'currentColor', width = 1.7) =>
  `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="${color}" stroke-width="${width}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${LINE_ICONS[name]}</svg>`;
// the windows of the house picture that can have a linked roller shutter (cover entity)
const COVER_WINDOWS = ['down', 'up1', 'up2', 'up3'];
const PRICE_RAMP = { // cheap (green) -> expensive (red)
  light: ['#1a9850', '#91cf60', '#f6d860', '#fc8d59', '#d73027'],
  dark: ['#1f8a4c', '#7db356', '#d9bd4a', '#e07a4c', '#c9393a'],
};
// battery budget: discharge limit, house, buffer, tradable
const BUDGET_COLORS = {
  light: { limit: '#e5484d', house: '#3e63dd', buffer: '#f5b301', trade: '#8e4ec6' },
  dark: { limit: '#ec5d5e', house: '#5b7ff0', buffer: '#e0a800', trade: '#a970e0' },
};
const BATTERY_MODES = ['auto', 'zero_grid', 'charge', 'hold', 'off'];
const EV_MODES = ['off', 'solar', 'smart', 'normal', 'fast'];

/* ------------------------------------------------------------------ shared data store */
// Values that move all the time: a change in only these is no new plan or setting (``_v`` stays the same).
const LIVE_KEYS = new Set(['now', 'live', 'tuning', 'rev', 'slots', 'ahead', 'history', 'power_w', 'grid_w', 'free_current_a', 'current_a', 'setpoint_w', 'wanted_a',
  'want_w', 'want_a', 'guard_w', 'guard_back_s', 'limit_w', 'temperature', 'session_kwh', 'session_cost', 'session_solar_kwh', 'needed_kwh', 'soc', 'stored_kwh', 'today_kwh', 'up_at', 'sun_bridge_until', 'sun_low', 'run_today_h', 'busy']);
const steady = (k, v) => (LIVE_KEYS.has(k) ? undefined : v);
const REV_KEYS = ['slots', 'ahead', 'history'];
// a slow screen as a whole: with ?homeems_low=1 in the address every card runs in its light mode
const LOW_ALL = /[?&]homeems_low=1\b/.test((typeof location !== 'undefined' && location.search) || '');
const notifyFailed = err => {
  const ha = document.querySelector('home-assistant');
  if (ha) ha.dispatchEvent(new CustomEvent('hass-notification', { detail: { message: `HomeEMS: ${(err && err.message) || err}` }, bubbles: true, composed: true }));
};
const Store = {
  data: {}, sig: {}, pending: {}, again: {}, soon: {}, lastCreated: {}, lastFetch: {}, listeners: new Set(),
  LIVE_MS: 1000, KEEP_MS: 120000, failed: {}, stv: {}, cards: new Set(), noHave: false, ver: 0,
  // one clock for all cards: ask for new values as often as the fastest card on screen wants them
  join(card) {
    this.cards.add(card);
    if (!this.timer) this.timer = setInterval(() => this.tick(), this.LIVE_MS);
  },
  leave(card) { this.cards.delete(card); if (!this.cards.size) { clearInterval(this.timer); this.timer = null; } },
  tick() {
    if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return;
    const seen = new Set();
    for (const c of [...this.cards]) {
      if (c._hass && !seen.has(c.entryId || '')) { seen.add(c.entryId || ''); this.check(c._hass, c.entryId); }
      try { c._tick1(); } catch (e) { console.error('HomeEMS card:', e); }
    }
  },
  every(entryId) {
    let ms = Infinity;
    for (const c of this.cards) if ((c.entryId || '') === (entryId || '') && !c._out) ms = Math.min(ms, c.pollMs);
    return ms === Infinity ? 5000 : ms; // none on screen: slowly
  },
  key(entryId) { return entryId || '_'; },
  fetch(hass, entryId, force = false) {
    const k = this.key(entryId);
    if (this.pending[k]) { if (force) this.again[k] = true; return this.pending[k]; }
    this.lastFetch[k] = Date.now();
    const msg = { type: 'homeems/plan' };
    if (entryId) msg.entry_id = entryId;
    // the plan and the measurements are the bulk of the answer and change about once per quarter: with ``have`` they
    // are left out while they are the same
    const had = this.data[k];
    if (!this.noHave) msg.have = (had && had.rev) || '';
    this.pending[k] = hass.callWS(msg).then(d => {
      const old = this.data[k], known = old && !old.error;
      delete this.failed[k];
      if (d.rev && !d.slots) {
        if (!known || old.rev !== d.rev) { this.again[k] = true; if (known) old.rev = null; return old; } // ask for all of it
        for (const x of REV_KEYS) d[x] = old[x];
      }
      const light = d.rev ? Object.assign({}, d, { now: 0, slots: 0, ahead: 0, history: 0 }) : Object.assign({}, d, { now: 0 });
      const sig = JSON.stringify(light);
      if (known && sig === this.sig[k]) { old.now = d.now; return old; } // nothing new: no redraw
      const st = JSON.stringify(d, steady) + (d.rev || JSON.stringify([d.slots, d.ahead, d.history]));
      Object.defineProperty(d, '_v', { value: known && st === this.stv[k] ? old._v : ++this.ver, enumerable: false });
      this.stv[k] = st;
      this.sig[k] = sig; this.data[k] = d; this.emit(); return d;
    })
      .catch(e => {
        // an integration from before this file (updated, not restarted yet) does not know ``have``
        if (msg.have != null && e && e.code === 'invalid_format') { this.noHave = true; this.again[k] = true; return; }
        // a phone changing networks, HomeEMS loading again after a changed setting: what is shown stays for a while (all
        // cards at one line would make the page short, and the browser jumps to the top)
        const old = this.data[k];
        if (old && !old.error && Date.now() - (this.failed[k] = this.failed[k] || Date.now()) < this.KEEP_MS) { old.rev = null; return; }
        this.data[k] = { error: (e && (e.code || e.message)) || 'error' }; this.emit();
      })
      .finally(() => { delete this.pending[k]; if (this.again[k]) { delete this.again[k]; this.fetch(hass, entryId); } });
    return this.pending[k];
  },
  // refetch when the plan sensor reports a new plan
  check(hass, entryId) {
    const k = this.key(entryId);
    // Home Assistant hands over its state many times per second: look the sensor up once per list of entities
    if (hass.entities !== this.entities) {
      this.entities = hass.entities;
      this.planEnt = Object.keys(hass.entities || {}).find(i => hass.entities[i].platform === 'homeems' && hass.entities[i].translation_key === 'plan');
    }
    const ent = this.planEnt;
    const created = ent && hass.states[ent] ? hass.states[ent].attributes.created + '|' + hass.states[ent].state : null;
    const stale = Date.now() - (this.lastFetch[k] || 0) > this.every(entryId) - 250 && document.visibilityState !== 'hidden';
    if (!this.data[k] || created !== this.lastCreated[k] || stale) {
      this.lastCreated[k] = created;
      this.fetch(hass, entryId);
    }
  },
  // call a service, then refresh soon so the change shows; false: refused
  async act(hass, entryId, domain, service, data) {
    try {
      await hass.callService(domain, service, data);
    } catch (err) { // shown as Home Assistant's own notice, not lost in the console
      notifyFailed(err);
      if (data && data.entity_id) delete Optim.m[data.entity_id]; // show what it really is, not what was asked
      return false;
    }
    this.fetch(hass, entryId, true); // the new value is in the data at once; the new plan follows a moment later
    setTimeout(() => this.fetch(hass, entryId, true), 1200);
    setTimeout(() => this.fetch(hass, entryId, true), 3000);
    return true;
  },
  // quick clicks on + or −: shown at once, sent once the clicking stops (one change, one new plan)
  actSoon(hass, entryId, key, domain, service, data, refused = () => {}) {
    clearTimeout(this.soon[key]);
    this.soon[key] = setTimeout(() => { delete this.soon[key]; this.act(hass, entryId, domain, service, data).then(ok => { if (!ok) refused(); }); }, 350);
  },
  // one card that fails must not keep the others from their update
  emit() { for (const l of [...this.listeners]) try { l(); } catch (e) { console.error('HomeEMS card:', e); } },
};

// a value just chosen on a card, shown until the data has it (or a few seconds have passed)
const Optim = {
  m: {}, TTL: 8000,
  set(id, v) { this.m[id] = { v, t: Date.now() }; },
  has(id) { const o = this.m[id]; if (o && Date.now() - o.t > this.TTL) delete this.m[id]; return !!this.m[id]; },
  pick(id, actual) {
    if (!this.has(id)) return actual;
    const v = this.m[id].v, same = typeof v === 'number' ? Math.abs(v - Number(actual)) < 1e-6 : String(v) === String(actual);
    if (same && Date.now() - this.m[id].t > 1500) { delete this.m[id]; return actual; } // the data has it: done
    return v;
  },
};

/* ------------------------------------------------------------------ helpers */
// a date or time field tells of a change after every digit typed: sent once, on leaving the field, with Enter, or
// when nothing was typed for a moment (a time picked with the mouse)
function sendWhenDone(el, send, wait = 1200) {
  let timer = null;
  const now = () => { if (timer == null) return; clearTimeout(timer); timer = null; if (el.value) send(el.value); };
  el.addEventListener('change', () => { clearTimeout(timer); timer = setTimeout(now, wait); });
  el.addEventListener('keydown', ev => { if (ev.key === 'Enter') now(); });
  el.addEventListener('blur', now);
}
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const sum = o => Object.values(o || {}).reduce((a, b) => a + b, 0);
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

function niceTicks(min, max, count = 4) {
  if (!(max > min)) { max = min + 1; }
  const raw = (max - min) / count, mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map(f => f * mag).find(s => s >= raw) || raw;
  const lo = Math.floor(min / step) * step, hi = Math.ceil(max / step) * step, out = [];
  for (let v = lo; v <= hi + step / 2; v += step) out.push(Math.round(v / step) * step);
  return out;
}

/** Measured quarters (left of now) followed by the plan (right of now).
 *  The window follows the data: at most ``hours`` ahead and never past the end of the plan,
 *  half of that back (now at 1/3), but not further back than there are measurements.
 *  ``pan`` (ms) scrolls the window: back through the measurements, forward to the end of the plan
 *  (the end of tomorrow once its prices are known). */
function timeline(d, hours, pan = 0) {
  // beyond the known prices: the predicted price (pf), to scroll to; the cars may plan there already
  const plan = d.slots.concat((d.ahead || []).filter(a => a.ip != null).map(a => ({ ...a, pf: 1 })));
  const HOUR = 3600000, planEnd = plan.length ? plan[plan.length - 1].e : d.now + hours * HOUR;
  let x1 = Math.max(d.now + 2 * HOUR, Math.min(d.now + hours * HOUR, planEnd));
  const hist = d.history || [], first = hist.length ? hist[0].s : d.now;
  let x0 = Math.min(d.now - HOUR, Math.max(d.now - (x1 - d.now) / 2, first));
  const back = Math.max(0, x0 - first), fwd = Math.max(0, planEnd - x1), shift = clamp(pan || 0, -back, fwd);
  x0 += shift; x1 += shift;
  // a plan kept from before (no prices since) begins long ago: what was measured goes before what was planned
  const planStart = (d.slots.find(s => s.e > d.now) || { s: d.now }).s;
  const past = (d.history || []).filter(h => h.e > x0 && h.e <= planStart + 1000).map(h => Object.assign({}, h, {
    m: true, action: h.bat > 50 ? (h.grid > 50 ? 'charge_grid' : 'charge_solar') : h.bat < -50 ? 'discharge' : 'idle',
  }));
  const after = past.length ? past[past.length - 1].e : x0;
  const fut = plan.filter(s => s.e > Math.max(x0, after, d.now) && s.s < x1);
  return { x0, x1, slots: past.concat(fut), pan: shift, back, fwd };
}

// The battery's round trip against power (charged and given back at that power): only the round trip is
// measured. Solid where it was measured, dashed where it is held flat or comes from the options.
function effChart(e, f, p, bare = false) {
  if (!e || !e.points || !e.points.length) return '';
  const W = 320, H = 168, L = 34, R = 10, T = 10, B = 24, iw = W - L - R, ih = H - T - B;
  const pts = e.points, top = pts[pts.length - 1][0] / 1000;
  const vals = pts.flatMap(q => q.slice(1)).filter(v => v != null);
  const lo = Math.max(0, Math.floor((Math.min(...vals) - 0.02) * 20) / 20), hi = 1;
  const X = kw => L + kw / top * iw, Y = v => T + (hi - v) / (hi - lo) * ih;
  const xt = niceTicks(0, top, 4).filter(v => v <= top + 1e-9), yt = niceTicks(lo, hi, 4).filter(v => v >= lo - 1e-9 && v <= hi + 1e-9);
  const out = [];
  for (const v of yt) out.push(`<line x1="${L}" x2="${W - R}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}" stroke="${p.grid}"/>`,
    `<text x="${L - 5}" y="${(Y(v) + 3.5).toFixed(1)}" font-size="10" text-anchor="end" fill="${p.ink2}">${Math.round(v * 100)}%</text>`);
  for (const v of xt) out.push(`<text x="${X(v).toFixed(1)}" y="${H - 8}" font-size="10" text-anchor="middle" fill="${p.ink2}">${f.n1(v)}</text>`);
  const line = (k, color, seen, w) => {
    const inSeen = q => !!seen && q[0] >= seen[0] - 1 && q[0] <= seen[1] + 1;
    let solid = '', dash = '', prev = null;
    for (const q of pts) {
      if (q[k] == null) { prev = null; continue; }
      const pt = `${X(q[0] / 1000).toFixed(1)},${Y(q[k]).toFixed(1)}`;
      if (prev) { const seg = `M${prev.pt}L${pt}`; if (inSeen(q) && prev.seen) solid += seg; else dash += seg; }
      prev = { pt, seen: inSeen(q) };
    }
    return (dash ? `<path d="${dash}" fill="none" stroke="${color}" stroke-width="${w}" stroke-dasharray="4 3" stroke-linecap="round" opacity=".9"/>` : '')
      + (solid ? `<path d="${solid}" fill="none" stroke="${color}" stroke-width="${w}" stroke-linecap="round"/>` : '');
  };
  out.push(line(1, p.ink, e.seen, 2));
  out.push(`<line class="ex" x1="0" x2="0" y1="${T}" y2="${T + ih}" stroke="${p.ink2}" stroke-width="1" visibility="hidden"/>`);
  const key = (c, t) => `<span><i class="swl" style="border-color:${c}"></i>${esc(t)}</span>`;
  const data = esc(JSON.stringify({ pts, L, iw, top: pts[pts.length - 1][0], W }));
  return `<div class="effc">${bare ? '' : `<div class="sect">${esc(f.s('eff_title'))}</div>`}
    <div class="legend">${key(p.ink, f.s('eff_rt'))}${e.roundtrip_now != null ? infoBtn('eff_chart', f) : ''}</div>
    <div style="position:relative"><svg viewBox="0 0 ${W} ${H}" style="display:block;width:100%;max-width:520px" data-eff="${data}" role="img"
      aria-label="${esc(f.s('eff_title'))}">${out.join('')}</svg><div class="tip"></div></div>
    <div class="why" style="font-size:.8em">${esc(f.s('eff_power'))} (kW) · ${esc(f.s('eff_key'))}</div>
    ${e.roundtrip_now != null ? infoText('eff_chart', esc(f.s('eff_rt_note', { v: f.pct(e.roundtrip_now * 100) })), 'font-size:.8em') : ''}</div>`;
}

function healthChart(pts, f, p) {
  if (!pts || pts.length < 2) return '';
  const W = 320, H = 70, L = 34, R = 8, T = 6, B = 16, t0 = pts[0][0], t1 = pts[pts.length - 1][0];
  const vs = pts.map(q => q[1]), lo = Math.min(...vs) * 0.98, hi = Math.max(...vs) * 1.02;
  const X = t => L + (t - t0) / Math.max(1, t1 - t0) * (W - L - R), Y = v => T + (hi - v) / Math.max(1e-6, hi - lo) * (H - T - B);
  const d = pts.map((q, i) => `${i ? 'L' : 'M'}${X(q[0]).toFixed(1)},${Y(q[1]).toFixed(1)}`).join('');
  const day = t => new Date(t * 1000).toLocaleDateString(f.lang, { month: 'short', year: '2-digit', timeZone: f.tz });
  const dots = pts.map(q => `<circle cx="${X(q[0]).toFixed(1)}" cy="${Y(q[1]).toFixed(1)}" r="6" fill="transparent"><title>${esc(day(q[0]))}: ${esc(f.n1(q[1]))} kWh</title></circle>`).join('');
  return `<svg viewBox="0 0 ${W} ${H}" style="display:block;width:100%;max-width:520px" role="img" aria-label="${esc(f.s('health_title'))}">
    <line x1="${L}" x2="${W - R}" y1="${Y(hi).toFixed(1)}" y2="${Y(hi).toFixed(1)}" stroke="${p.grid}"/><line x1="${L}" x2="${W - R}" y1="${Y(lo).toFixed(1)}" y2="${Y(lo).toFixed(1)}" stroke="${p.grid}"/>
    <text x="${L - 4}" y="${(Y(hi) + 3).toFixed(1)}" font-size="9" text-anchor="end" fill="${p.ink2}">${esc(f.n1(hi))}</text>
    <text x="${L - 4}" y="${(Y(lo) + 3).toFixed(1)}" font-size="9" text-anchor="end" fill="${p.ink2}">${esc(f.n1(lo))}</text>
    <text x="${L}" y="${H - 3}" font-size="9" fill="${p.ink2}">${esc(day(t0))}</text><text x="${W - R}" y="${H - 3}" font-size="9" text-anchor="end" fill="${p.ink2}">${esc(day(t1))}</text>
    <path d="${d}" fill="none" stroke="${p.ink}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>${dots}</svg>`;
}

function wireEffCharts(root, f, p) {
  for (const svg of root.querySelectorAll('svg[data-eff]')) {
    const cfg = JSON.parse(svg.dataset.eff), tip = svg.parentElement.querySelector('.tip'), ex = svg.querySelector('.ex');
    const pc = v => v == null ? '—' : f.pct(v * 100);
    svg.addEventListener('mousemove', ev => {
      const r = svg.getBoundingClientRect(), x = (ev.clientX - r.left) / r.width * cfg.W;
      const w = clamp((x - cfg.L) / cfg.iw, 0, 1) * cfg.top;
      const q = cfg.pts.reduce((a, b) => Math.abs(b[0] - w) < Math.abs(a[0] - w) ? b : a);
      const qx = cfg.L + q[0] / cfg.top * cfg.iw;
      ex.setAttribute('x1', qx); ex.setAttribute('x2', qx); ex.setAttribute('visibility', 'visible');
      const row = (c, k, v) => `<div class="row"><span class="k"><i class="sw" style="background:${c}"></i>${esc(f.s(k))}</span><b>${esc(pc(v))}</b></div>`;
      tip.innerHTML = `<div><b>${esc(f.watt(q[0]))}</b></div>${row(p.ink, 'eff_rt', q[1])}`;
      tip.style.display = 'block';
      const px = qx / cfg.W * r.width;
      tip.style.left = `${px > r.width / 2 ? px - tip.offsetWidth - 10 : px + 10}px`; tip.style.top = '8px';
    });
    svg.addEventListener('mouseleave', () => { tip.style.display = 'none'; ex.setAttribute('visibility', 'hidden'); });
  }
}

// The efficiency test's trace: power (setpoint, battery, plug) above, state of charge below, steps shaded.
function effTestChart(t, f, p) {
  const tr = (t && t.trace) || [];
  if (tr.length < 2) return '';
  const W = 320, L = 34, R = 10, iw = W - L - R, t0 = tr[0][0], t1 = Math.max(tr[tr.length - 1][0], t0 + 60);
  const X = s => L + (s - t0) / (t1 - t0) * iw;
  const kw = tr.flatMap(q => [q[2], q[3], q[4]]).filter(v => v != null).map(v => v / 1000);
  const pHi = Math.max(0.5, ...kw), pLo = Math.min(0, ...kw);
  const socs = tr.map(q => q[1]).filter(v => v != null);
  const sLo = Math.floor(Math.min(...socs) - 1), sHi = Math.ceil(Math.max(...socs) + 1);
  const mins = (t1 - t0) / 60, xt = niceTicks(0, mins, 5).filter(v => v <= mins + 1e-9);
  const panel = (T, ih, lo, hi, fmt, lines) => {
    const Y = v => T + (hi - v) / (hi - lo) * ih, out = [];
    (t.rows || []).forEach((r, i) => {
      if (r.s == null) return;
      const a = X(Math.max(r.s, t0)), b = X(Math.min(r.e || t1, t1));
      if (b > a) out.push(`<rect x="${a.toFixed(1)}" y="${T}" width="${(b - a).toFixed(1)}" height="${ih}" fill="${r.dir > 0 ? p.battery : p.discharge}" opacity="${i % 2 ? .07 : .12}"/>`);
    });
    for (const v of niceTicks(lo, hi, 3).filter(v => v >= lo - 1e-9 && v <= hi + 1e-9))
      out.push(`<line x1="${L}" x2="${W - R}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}" stroke="${p.grid}"/>`,
        `<text x="${L - 5}" y="${(Y(v) + 3.5).toFixed(1)}" font-size="10" text-anchor="end" fill="${p.ink2}">${fmt(v)}</text>`);
    for (const [k, color, w, dash, scale] of lines) {
      let d = '', pen = false;
      for (const q of tr) {
        if (q[k] == null) { pen = false; continue; }
        d += `${pen ? 'L' : 'M'}${X(q[0]).toFixed(1)},${Y(q[k] * scale).toFixed(1)}`; pen = true;
      }
      if (d) out.push(`<path d="${d}" fill="none" stroke="${color}" stroke-width="${w}" stroke-linejoin="round" stroke-linecap="round"${dash ? ` stroke-dasharray="${dash}"` : ''}/>`);
    }
    return out.join('');
  };
  const hasPlug = tr.some(q => q[4] != null);
  const top = panel(8, 96, pLo, pHi, v => f.n1(v), [[2, p.ink2, 1.5, '4 3', .001], [3, p.battery, 2, '', .001], ...(hasPlug ? [[4, p.discharge, 1.5, '', .001]] : [])]);
  const bot = panel(124, 52, sLo, sHi, v => `${Math.round(v)}%`, [[1, p.ink, 2, '', 1]]);
  const H = 200, ticks = xt.map(v => `<text x="${X(t0 + v * 60).toFixed(1)}" y="${H - 6}" font-size="10" text-anchor="middle" fill="${p.ink2}">${Math.round(v)}</text>`).join('');
  const key = (c, txt, dash) => `<span><i class="swl" style="border-color:${c};${dash ? 'border-top-style:dashed' : ''}"></i>${esc(txt)}</span>`;
  const data = esc(JSON.stringify({ tr, t0, t1, L, iw, W }));
  return `<div class="effc"><div class="legend">${key(p.ink2, f.s('et_setpoint'), true)}${key(p.battery, f.s('et_battery'))}${hasPlug ? key(p.discharge, f.s('et_plug_line')) : ''}${key(p.ink, f.s('et_chart_soc'))}${infoBtn('et_chart', f)}</div>
    <div style="position:relative"><svg viewBox="0 0 ${W} ${H}" style="display:block;width:100%;max-width:520px" data-ett="${data}" role="img" aria-label="${esc(f.s('et_monitor'))}">
      <text x="${L}" y="6" font-size="9" fill="${p.ink2}">${esc(f.s('et_chart_power'))}</text>${top}
      <text x="${L}" y="120" font-size="9" fill="${p.ink2}">${esc(f.s('et_chart_soc'))}</text>${bot}${ticks}
      <line class="ex" x1="0" x2="0" y1="8" y2="176" stroke="${p.ink2}" stroke-width="1" visibility="hidden"/></svg><div class="tip"></div></div>
    ${infoText('et_chart', esc(f.s('et_min')), 'font-size:.8em')}</div>`;
}

function wireEffTestCharts(root, f, p) {
  for (const svg of root.querySelectorAll('svg[data-ett]')) {
    const cfg = JSON.parse(svg.dataset.ett), tip = svg.parentElement.querySelector('.tip'), ex = svg.querySelector('.ex');
    const w = v => v == null ? '—' : f.watt(v);
    svg.addEventListener('mousemove', ev => {
      const r = svg.getBoundingClientRect(), x = (ev.clientX - r.left) / r.width * cfg.W;
      const at = cfg.t0 + clamp((x - cfg.L) / cfg.iw, 0, 1) * (cfg.t1 - cfg.t0);
      const q = cfg.tr.reduce((a, b) => Math.abs(b[0] - at) < Math.abs(a[0] - at) ? b : a);
      const qx = cfg.L + (q[0] - cfg.t0) / (cfg.t1 - cfg.t0) * cfg.iw;
      ex.setAttribute('x1', qx); ex.setAttribute('x2', qx); ex.setAttribute('visibility', 'visible');
      const row = (c, k, v) => `<div class="row"><span class="k"><i class="sw" style="background:${c}"></i>${esc(f.s(k))}</span><b>${esc(v)}</b></div>`;
      tip.innerHTML = `<div><b>${Math.round((q[0] - cfg.t0) / 60)} min</b></div>${row(p.ink2, 'et_setpoint', w(q[2]))}${row(p.battery, 'et_battery', w(q[3]))}`
        + (q[4] != null ? row(p.discharge, 'et_plug_line', w(q[4])) : '') + row(p.ink, 'et_chart_soc', q[1] == null ? '—' : `${f.n1(q[1])}%`);
      tip.style.display = 'block';
      const px = qx / cfg.W * r.width;
      tip.style.left = `${px > r.width / 2 ? px - tip.offsetWidth - 10 : px + 10}px`; tip.style.top = '8px';
    });
    svg.addEventListener('mouseleave', () => { tip.style.display = 'none'; ex.setAttribute('visibility', 'hidden'); });
  }
}

// Measured quarters in their 5-minute parts (``f``: [grid, house, solar, battery, devices]), so a short peak is not
// averaged away; a part that was not measured keeps the quarter's value. The rest is passed on unchanged.
// the measured past at a chosen detail (minutes: 1, 5, 10 or 15): the measured parts (per minute from ``mins``,
// else the 5-minute parts, else the quarter) put together over clock-aligned bins, as a time-weighted mean or, with
// ``median``, as the time-weighted median of the minutes (short peaks of the fast meter do not pull it along);
// the plan itself stays per quarter
const RESOLUTIONS = [1, 5, 10, 15];
const wMedian = list => {
  const s = list.slice().sort((a, b) => a[0] - b[0]), half = s.reduce((a, q) => a + q[1], 0) / 2;
  let acc = 0;
  for (const [v, w] of s) { acc += w; if (acc >= half) return v; }
  return s.length ? s[s.length - 1][0] : null;
};
// ``median``: true, false, or 'auto' (per minute: the median when the meter gave at least AUTO_READINGS readings
// in it, else the mean: a median of a few readings says little)
const AUTO_READINGS = 6;
function pastSlots(slots, res, mins, median) {
  if (res >= 15 && !median) return slots;
  const KEYS = ['grid', 'house', 'solar', 'bat', 'dev'], out = [], bin = res * 60000;
  let cur = null;
  const flush = () => {
    if (!cur) return;
    const o = Object.assign({}, cur.q, { s: cur.s, e: cur.s + bin, _f: res < 15, pk: res < 15 ? null : cur.q.pk });
    for (const k of KEYS) o[k] = cur.l[k].length ? (median === true ? wMedian(cur.l[k]) : cur.l[k].reduce((a, q) => a + q[0] * q[1], 0) / cur.l[k].reduce((a, q) => a + q[1], 0)) : (k === 'dev' ? 0 : null);
    out.push(o); cur = null;
  };
  for (const s of slots) {
    if (!s.m) { flush(); out.push(s); continue; }
    const m = mins && mins[s.s];
    const fine = !m ? null : median === 'auto' && m.mmd && m.mm ? m.mm.map((v, k) => ((m.mmn || [])[k] || 0) >= AUTO_READINGS ? m.mmd[k] : v)
      : median ? m.mmd || m.mm : res < 5 ? m.mm : null;
    const src = Array.isArray(fine) ? fine : Array.isArray(s.f) ? s.f : [null];
    const len = (s.e - s.s) / src.length;
    src.forEach((v, k) => {
      const a = s.s + k * len, e = a + len;
      const vals = v ? { grid: v[0], house: v[1], solar: v[2], bat: v[3], dev: v[4] }
        : src.length === 1 ? { grid: s.grid, house: s.house, solar: s.solar, bat: s.bat, dev: sum(s.loads || {}) - (s.giv || 0) } : null;
      // a part may span several bins (a quarter without parts at 5 minutes): spread over them
      for (let t = a; t < e - 1;) {
        const b0 = Math.floor(t / bin) * bin, b1 = Math.min(e, b0 + bin), w = b1 - t;
        if (!cur || cur.s !== b0) { flush(); cur = { s: b0, q: s, l: {} }; for (const kk of KEYS) cur.l[kk] = []; }
        if (vals) for (const kk of KEYS) if (vals[kk] != null) cur.l[kk].push([vals[kk], w]);
        t = b1;
      }
    });
  }
  flush();
  return out;
}

// a short bar across a measured quarter at its highest (or lowest) minute: where a peak went beyond the line
function peakCap(x0, x1, y, color) {
  return `<line x1="${(x0 + 1.5).toFixed(1)}" x2="${Math.max(x0 + 2.5, x1 - 1.5).toFixed(1)}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" stroke="${color}" stroke-width="2" stroke-linecap="round" opacity=".55"/>`
    + `<line x1="${((x0 + x1) / 2).toFixed(1)}" x2="${((x0 + x1) / 2).toFixed(1)}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" stroke="${color}"/>`;
}
const PEAK_MIN_W = 150; // a peak shows only when it goes this far beyond the 5-minute line

const Kept = { // what this browser keeps; one that keeps nothing (private mode, storage blocked) is no error
  get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); return true; } catch (e) { return false; } },
};
// earlier / now / later buttons for a scrollable time chart (none when everything fits)
// what the plan and schedule show: the zoom (hours) and the series and devices that are hidden; kept in this
// browser and shared by the plan and the schedule, so their time axes stay the same
const ZOOMS = [3, 6, 12, 24, 48, 72];
const PlanView = {
  get() { try { return JSON.parse(Kept.get('homeems-plan-view')) || {}; } catch (e) { return {}; } },
  set(v) { Kept.set('homeems-plan-view', JSON.stringify(v)); window.dispatchEvent(new CustomEvent('homeems-view')); },
  hidden() { return new Set(this.get().hide || []); },
  toggle(k) { const v = this.get(), h = new Set(v.hide || []); if (h.has(k)) h.delete(k); else h.add(k); v.hide = [...h]; this.set(v); },
  zoom() { return Number(this.get().zoom) || null; },
  res() { const r = Number(this.get().res); return RESOLUTIONS.includes(r) ? r : 5; },
  agg() { const a = this.get().agg; return ['mean', 'median'].includes(a) ? a : 'auto'; },
  setAgg(a) { const v = this.get(); v.agg = a; this.set(v); },
  setRes(r) { const v = this.get(); v.res = r; this.set(v); },
  setZoom(h) { const v = this.get(); v.zoom = h || null; this.set(v); },
  key() { return Kept.get('homeems-plan-view') || ''; },
};
const PLANVIEW_CSS = `
  .legend button.lt{all:unset;display:inline-flex;align-items:center;gap:6px;cursor:pointer;border-radius:6px;padding:1px 5px;margin:-1px -5px}
  .legend button.lt:hover{background:rgba(127,127,127,.12)} .legend button.lt.off{opacity:.4;text-decoration:line-through}
  .legend button.lt:focus-visible{outline:2px solid var(--a-blue,#0a84ff)}
  .zm{display:inline-flex;gap:2px;margin-left:8px;padding:2px;border-radius:9px;background:var(--a-fill,rgba(118,118,128,.16));vertical-align:middle}
  .zm button{border:none;background:none;color:var(--primary-text-color);font:inherit;font-size:.85em;font-weight:500;padding:1px 8px;border-radius:7px;cursor:pointer}
  .zm button.on{background:var(--a-knob,#fff);color:#000;font-weight:600;box-shadow:0 1px 3px rgba(0,0,0,.15)}
  .x-dark .zm button.on{background:#636366;color:#fff}
  .zm .zl{font-size:.8em;color:var(--secondary-text-color);padding:1px 4px 1px 6px;align-self:center}
  .devs{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:.82em;color:var(--secondary-text-color);margin:0 0 6px}
`;
// the zoom buttons: hours on the time axis (the card's own setting when none is chosen)
function resNav(f, res) {
  return `<span class="zm" role="group" title="${esc(f.s('res_t'))}" aria-label="${esc(f.s('res_t'))}"><span class="zl">${esc(f.s('res_l'))}</span>${RESOLUTIONS.map(r => `<button data-res="${r}" class="${r === res ? 'on' : ''}">${r}m</button>`).join('')}</span>`
    + `<span class="zm" role="group" aria-label="${esc(f.s('agg_t'))}" title="${esc(f.s('agg_t'))}">${['auto', 'mean', 'median'].map(a => `<button data-agg="${a}" class="${a === PlanView.agg() ? 'on' : ''}" title="${esc(f.s('agg_' + a + '_t'))}">${esc(f.s('agg_' + a))}</button>`).join('')}</span>`;
}
// a departure on any day: a date-time field, from now up to the furthest day HomeEMS plans for
function depInput(c, d, entity, f) {
  const loc = ms => f.local(ms), q = 900000;
  const max = d.now + (c.departure_max_days || 14) * 86400000;
  return `<input type="datetime-local" min="${loc(Math.floor(d.now / q) * q)}" max="${loc(max)}" step="900" value="${c.departure ? loc(c.departure) : ''}" data-act="datetime|${esc(entity)}">`;
}
function zoomNav(f, hours, own) {
  return `<span class="zm" role="group" aria-label="${esc(f.s('zoom'))}">${ZOOMS.map(h => `<button data-zoom="${h}" class="${h === hours ? 'on' : ''}" title="${esc(f.s('zoom_h', { h }))}">${h}${esc(f.s('h_short'))}</button>`).join('')}</span>`;
}
// zoom and hide controls of a plan or schedule card: the buttons, ctrl + wheel / pinch on the chart, the legend toggles
function wireView(card) {
  const sr = card.shadowRoot;
  for (const b of sr.querySelectorAll('.zm button[data-zoom]')) b.onclick = () => PlanView.setZoom(Number(b.dataset.zoom));
  for (const b of sr.querySelectorAll('.zm button[data-res]')) b.onclick = () => PlanView.setRes(Number(b.dataset.res));
  for (const b of sr.querySelectorAll('.zm button[data-agg]')) b.onclick = () => PlanView.setAgg(b.dataset.agg);
  for (const b of sr.querySelectorAll('button.lt')) b.onclick = () => PlanView.toggle(b.dataset.hide);
  const svg = sr.getElementById('svg');
  if (svg && !svg._zoomWired) {
    svg._zoomWired = true;
    svg.addEventListener('wheel', ev => {
      if (!ev.ctrlKey || !ev.deltaY) return; // ctrl + wheel, and a pinch on a touchpad (sent as ctrl + wheel)
      ev.preventDefault();
      const k = ZOOMS.indexOf(card.hours), now = k < 0 ? ZOOMS.findIndex(h => h >= card.hours) : k;
      const next = ZOOMS[clamp(now + (ev.deltaY > 0 ? 1 : -1), 0, ZOOMS.length - 1)];
      if (next !== card.hours) PlanView.setZoom(next);
    }, { passive: false });
  }
}
// the scroll position (ms from the standard window), shared by the plan and the schedule while the page is open
const PanSync = {
  v: 0,
  set(src, v, final) { this.v = v; window.dispatchEvent(new CustomEvent('homeems-pan', { detail: { src, final } })); },
};
const viewMixin = cls => class extends cls {
  connectedCallback() {
    this._pan = PanSync.v;
    super.connectedCallback();
    this._onView = () => this.rerender(); window.addEventListener('homeems-view', this._onView);
    this._onPan = ev => {
      if (ev.detail.src === this || !this.data) return;
      this._pan = PanSync.v;
      if (ev.detail.final) this.rerender();
      else if (!this._panRaf) this._panRaf = requestAnimationFrame(() => { this._panRaf = 0; if (this.data && !this._table) this._draw(this.data, new Fmt(this._hass, this.data)); });
    };
    window.addEventListener('homeems-pan', this._onPan);
  }
  disconnectedCallback() { super.disconnectedCallback(); window.removeEventListener('homeems-view', this._onView); window.removeEventListener('homeems-pan', this._onPan); }
  get hours() { return PlanView.zoom() || Number(this._config.hours) || 12; }
  extraKey() { return PlanView.key(); }
};
function panNav(f, t) {
  if (t.back < 60000 && t.fwd < 60000) return '';
  const b = (k, txt, title, off) => `<button data-pan="${k}" title="${esc(title)}" aria-label="${esc(title)}"${off ? ' disabled' : ''}>${esc(txt)}</button>`;
  return `<span class="pan">${b(-1, '‹', f.s('pan_back'), t.pan <= -t.back + 60000)}${b(0, f.s('pan_now'), f.s('pan_now'), Math.abs(t.pan) < 60000)}${b(1, '›', f.s('pan_fwd'), t.pan >= t.fwd - 60000)}</span>`;
}

class Fmt {
  constructor(hass, data) {
    const lang = ((hass.locale && hass.locale.language) || hass.language || 'en').toLowerCase();
    const tz = (hass.config && hass.config.time_zone) || undefined, cur = (data && data.currency) || (hass.config && hass.config.currency) || 'EUR';
    const tu = (data && data.temperature_unit) || '°C', clock = { 12: 'h12', 24: 'h23' }[(hass.locale || {}).time_format]; // the user's choice; else as the language has it
    const key = [lang, tz, cur, tu, clock].join('|'), hourCycle = clock ? { hourCycle: clock } : {};
    if (Fmt.made && Fmt.made.key === key) return Fmt.made; // the formats are costly to make: the same ones every time
    this.key = key;
    this.lang = lang.startsWith('nl') ? 'nl' : 'en';
    this.t = I18N[this.lang];
    this.tz = tz; this.cur = cur; this.tu = tu;
    this._time = new Intl.DateTimeFormat(lang, { hour: '2-digit', minute: '2-digit', timeZone: this.tz, ...hourCycle });
    this._timeS = new Intl.DateTimeFormat(lang, { hour: '2-digit', minute: '2-digit', second: '2-digit', timeZone: this.tz, ...hourCycle });
    this._day = new Intl.DateTimeFormat(lang, { weekday: 'short', day: 'numeric', month: 'short', timeZone: this.tz });
    this._hm = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: this.tz });
    this._ymd = new Intl.DateTimeFormat('en-CA', { year: 'numeric', month: '2-digit', day: '2-digit', timeZone: this.tz });
    this._money = new Intl.NumberFormat(lang, { style: 'currency', currency: this.cur, minimumFractionDigits: 2, maximumFractionDigits: 2 });
    this._price = new Intl.NumberFormat(lang, { style: 'currency', currency: this.cur, minimumFractionDigits: 3, maximumFractionDigits: 3 });
    this._n1 = new Intl.NumberFormat(lang, { maximumFractionDigits: 1 });
    this._n0 = new Intl.NumberFormat(lang, { maximumFractionDigits: 0 });
    this._n3 = new Intl.NumberFormat(lang, { maximumFractionDigits: 3 });
    Fmt.made = this;
  }
  s(key, vars) { let s = this.t[key] ?? I18N.en[key] ?? key; for (const k in vars || {}) s = s.split('{' + k + '}').join(vars[k]); return s; }
  has(key) { return key in this.t || key in I18N.en; }
  time(ms) { return ms ? this._time.format(new Date(ms)) : '—'; }
  hm(ms) { // HH:MM (24 h) for <input type=time>
    const p = Object.fromEntries(this._hm.formatToParts(new Date(ms)).map(x => [x.type, x.value]));
    return `${p.hour}:${p.minute}`;
  }
  day(ms) { return this._day.format(new Date(ms)); }
  hour(ms) { return this.hm(ms).slice(0, 2); } // two digits in every language ("09 h", "09 Uhr" are no numbers)
  // the start of the day (in Home Assistant's time zone) that holds ``ms``, also on the day of a clock change
  midnight(ms) {
    const min = t => { const [h, m] = this.hm(t).split(':').map(Number); return h * 60 + m; };
    const t = ms - min(ms) * 60000 - ms % 60000, off = min(t);
    return off ? t + (off > 720 ? 1440 - off : -off) * 60000 : t;
  }
  // the moment the clock shows ``hr``:00 on the day that starts at ``mid`` (24: its end), also on the day of a clock change
  atHour(mid, hr) {
    if (hr >= 24) return this.midnight(mid + 129600000);
    const t = mid + hr * 3600000, off = Number(this.hour(t)) - hr;
    return t - (off < -12 ? off + 24 : off) * 3600000;
  }
  // the hours of that day: per hour on the clock the moments it starts (none or two on the day of a clock change)
  hoursOf(mid) {
    const out = Array.from({ length: 24 }, () => []), end = this.midnight(mid + 129600000);
    for (let t = mid; t < end; t += 3600000) out[Number(this.hour(t))].push(t);
    return out;
  }
  yesterday(ms) { return this.ymd(this.midnight(ms) - 3600000); }
  local(ms) { return ms ? `${this.ymd(ms)}T${this.hm(ms)}` : ''; } // for <input type=datetime-local>, in Home Assistant's time zone
  money(v) { return v == null ? '—' : this._money.format(v); }
  price(v) { return v == null ? '—' : this._price.format(v); }
  kw(w) { return w == null ? '—' : this._n1.format(w / 1000) + ' kW'; }
  watt(w) { return w == null ? '—' : Math.abs(w) >= 1000 ? this.kw(w) : this._n0.format(w) + ' W'; }
  ymd(ms) { return this._ymd.format(new Date(ms)); }
  pct(v) { return v == null ? '—' : this._n0.format(v) + '%'; }
  n1(v) { return v == null ? '—' : this._n1.format(v); }
  temp(v) { return v == null ? '—' : this._n1.format(v) + ' ' + this.tu; }
  when(ms, now) { return !ms ? '—' : this.day(ms) === this.day(now) ? this.time(ms) : this.day(ms) + ' ' + this.time(ms); }
  /** One sentence on what a flexible load does now. */
  load(l, active) {
    if (!l.enabled) return this.s('l_not_controlled');
    if (l.bridge === 'bridging') return this.s('l_bridging', { w: this.watt(l.bridge_w) });
    if (l.bridge === 'recharging') return this.s('l_bridge_wait');
    if (l.reason && this.t['lr_' + l.reason]) return this.s('lr_' + l.reason);
    if (l.level === 'free') return this.s('l_free');
    if (l.level === 'legionella') return this.s('l_legionella', { a: (l.legionella || {}).held_min || 0, b: (l.legionella || {}).hold_min || 0 });
    if (l.level === 'surplus' && l.sun_only && l.offset && l.found != null && l.target != null) return this.s(l.cooling ? 'l_colder' : 'l_warmer', { n: this.temp(Math.abs(l.target - l.found)), t: this.temp(l.found) });
    if (l.thermal && !l.daily && !l.sun_only) return this.s('l_' + l.kind + '_' + (['boost', 'eco'].includes(l.level) ? l.level : 'normal'));
    return this.s(l.level === 'on' ? 'l_on' : l.level === 'surplus' ? 'l_surplus' : 'l_off');
  }
}

// A small (i) that shows or hides an explanation, so the pages are not full of text. What is open stays open when
// the card is drawn again (on every refresh).
const INFO_OPEN = new Set();
const infoBtn = (id, f) => {
  const on = INFO_OPEN.has(id), t = esc(f.s(on ? 'info_less' : 'info_more'));
  return `<button class="ib${on ? ' on' : ''}" data-info="${esc(id)}" aria-expanded="${on}" aria-label="${t}" title="${t}">i</button>`;
};
const infoText = (id, html, style) => `<div class="why info-t" data-info-t="${esc(id)}"${INFO_OPEN.has(id) ? '' : ' hidden'}${style ? ` style="${style}"` : ''}>${html}</div>`;
function wireInfo(root, f) {
  for (const b of root.querySelectorAll('button[data-info]')) b.addEventListener('click', ev => {
    ev.stopPropagation();
    const id = b.dataset.info, on = !INFO_OPEN.has(id);
    if (on) INFO_OPEN.add(id); else INFO_OPEN.delete(id);
    for (const x of root.querySelectorAll('[data-info-t]')) if (x.dataset.infoT === id) x.hidden = !on;
    for (const y of root.querySelectorAll('button[data-info]')) if (y.dataset.info === id) {
      const t = f.s(on ? 'info_less' : 'info_more');
      y.classList.toggle('on', on); y.setAttribute('aria-expanded', String(on)); y.setAttribute('aria-label', t); y.title = t;
    }
  });
}

// bring ``a`` to what ``b`` is, writing only what differs; false when they are built differently (nothing certain then)
function patchDom(a, b) {
  const kids = n => [...n.childNodes].filter(x => !(x.classList && x.classList.contains('fsb')));
  const same = (x, y) => {
    if (x.nodeType !== y.nodeType || x.nodeName !== y.nodeName) return false;
    const p = kids(x), q = kids(y);
    return p.length === q.length && p.every((n, i) => same(n, q[i]));
  };
  const put = (x, y) => {
    if (x.nodeType !== 1) { if (x.nodeValue !== y.nodeValue) x.nodeValue = y.nodeValue; return; }
    for (const { name, value } of [...y.attributes]) {
      const was = x.getAttribute(name);
      // an animation keeps running: only its start moment differs
      if (was !== value && !(name === 'style' && was && was.replace(/animation-delay:[^;]+;?/, '') === value.replace(/animation-delay:[^;]+;?/, ''))) x.setAttribute(name, value);
    }
    for (const { name } of [...x.attributes]) if (!y.hasAttribute(name)) x.removeAttribute(name);
    const p = kids(x), q = kids(y);
    p.forEach((n, i) => put(n, q[i]));
  };
  if (!same(a, b)) return false;
  const p = kids(a), q = kids(b);
  p.forEach((n, i) => put(n, q[i]));
  return true;
}
const BASE_CSS = `
  .x-low,.x-low *{animation:none!important;transition:none!important;filter:none!important;backdrop-filter:none!important;-webkit-backdrop-filter:none!important}
  .x-still,.x-still *{animation-play-state:paused!important}
  :host{display:block}
  ha-card{padding:18px 20px;overflow:hidden;height:100%;box-sizing:border-box;border-radius:var(--ha-card-border-radius,16px)}
  .hdr{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:12px;flex-wrap:wrap}
  .title{font-size:1.18em;font-weight:600;color:var(--primary-text-color);letter-spacing:.005em}
  .sub{font-size:.82em;color:var(--secondary-text-color)}
  .chip{display:inline-flex;align-items:center;gap:6px;font-size:.78em;padding:3px 10px;border-radius:999px;
        background:var(--secondary-background-color,rgba(127,127,127,.1));color:var(--primary-text-color);white-space:nowrap}
  .dot{width:8px;height:8px;border-radius:50%;background:var(--secondary-text-color);flex:none}
  .dot.on{background:var(--success-color,#0aac23)} .dot.warn{background:var(--warning-color,#fbb315)}
  .msg{color:var(--secondary-text-color);padding:12px 0}
  .x-notitle .hdr>.title,.x-notitle .eh .title{display:none}
  .x-notitle .hdr:not(:has(>:not(.title))){display:none}
  .fsb{display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;padding:0;margin:-4px -6px -4px 0;border:none;border-radius:50%;
       background:none;color:var(--secondary-text-color);cursor:pointer;flex:none}
  .fsb:hover{background:var(--secondary-background-color,rgba(127,127,127,.12));color:var(--primary-text-color)}
  .fsb.x{width:38px;height:38px;background:var(--secondary-background-color,rgba(127,127,127,.14));color:var(--primary-text-color)}
  .fsb.abs{position:absolute;top:10px;right:12px;z-index:2} ha-card{position:relative}
  .has-fsb>.hdr:first-of-type,.has-fsb>.eh:first-of-type,.has-fsb>.ev>.head{padding-right:34px}
  dialog.emsfull .fsb.abs{position:fixed;top:max(10px,env(safe-area-inset-top));right:max(14px,env(safe-area-inset-right));z-index:5}
  dialog.emsfull .has-fsb>.hdr:first-of-type,dialog.emsfull .has-fsb>.eh:first-of-type,dialog.emsfull .has-fsb>.ev>.head{padding-right:48px}
  dialog.emsfull{position:fixed;inset:0;width:100vw;height:100vh;height:100dvh;max-width:none;max-height:none;margin:0;padding:0;border:none;
       overflow:auto;overscroll-behavior:contain;color:var(--primary-text-color);
       background:var(--ha-card-background,var(--card-background-color,var(--primary-background-color,#fff)))}
  dialog.emsfull .strip .cells{height:clamp(58px,34vh,300px)}
  dialog.emsfull::backdrop{background:rgba(0,0,0,.6)}
  dialog.emsfull>ha-card{display:block;box-sizing:border-box;max-width:1200px;min-height:100%;height:auto;margin:0 auto;border:none;border-radius:0;box-shadow:none;background:none;
       padding:max(14px,env(safe-area-inset-top)) max(16px,env(safe-area-inset-right)) max(24px,env(safe-area-inset-bottom)) max(16px,env(safe-area-inset-left))}
  dialog.emsfull>ha-card>.hdr:first-child,dialog.emsfull>ha-card>.eh:first-child,dialog.emsfull .ev>.head:first-child{position:sticky;top:calc(-1 * max(14px,env(safe-area-inset-top)));z-index:3;
       padding:10px 0;margin-top:-10px;background:inherit}
  .x-nolegend .legend,.x-nolegend .lg,.x-nolegend .key{display:none}
  .ib{display:inline-flex;align-items:center;justify-content:center;box-sizing:border-box;width:20px;height:20px;margin:-2px 0 -2px 6px;
      padding:0;border-radius:50%;border:1.5px solid var(--secondary-text-color);background:none;color:var(--secondary-text-color);
      font:italic 700 12px/1 Georgia,'Times New Roman',serif;cursor:pointer;vertical-align:middle;flex:none;position:relative}
  .ib::after{content:'';position:absolute;inset:-8px}
  .ib:hover{border-color:var(--primary-color);color:var(--primary-color)}
  .ib.on{background:var(--primary-color);border-color:var(--primary-color);color:var(--text-primary-color,#fff)}
  [data-info-t][hidden]{display:none!important}
  details.fold{border-top:1px solid var(--divider-color,rgba(127,127,127,.15));margin-top:4px;padding-top:2px}
  details.fold>summary{list-style:none;cursor:pointer;display:flex;align-items:center;gap:8px;padding:8px 0 4px;font-size:.78em;font-weight:500;
    color:var(--secondary-text-color);text-transform:uppercase;letter-spacing:.06em;user-select:none}
  details.fold>summary::-webkit-details-marker{display:none}
  details.fold>summary::before{content:'';width:6px;height:6px;border-right:1.5px solid currentColor;border-bottom:1.5px solid currentColor;
    transform:rotate(-45deg);transition:transform .15s;margin:0 2px}
  details.fold[open]>summary::before{transform:rotate(45deg)}
  details.fold>summary:hover{color:var(--primary-text-color)}
  details.fold>.fb{display:flex;flex-direction:column;gap:10px;padding:4px 0 2px}
  .x-nodetail .sub,.x-nodetail .why,.x-nodetail .bnote,.x-nodetail small,.x-nodetail .s{display:none}
  .legend{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:.85em;color:var(--secondary-text-color);margin:2px 0 6px}
  .legend span{display:inline-flex;align-items:center;gap:6px} .legend .sep{width:1px;height:12px;background:var(--divider-color,rgba(0,0,0,.15))}
  .sw{width:10px;height:10px;border-radius:3px;display:inline-block;flex:none}
  .swl{width:14px;height:0;border-top:2px solid;display:inline-block}
  .tip{position:absolute;pointer-events:none;z-index:2;background:var(--card-background-color,#fff);color:var(--primary-text-color);
       border:1px solid var(--divider-color,rgba(0,0,0,.12));border-radius:10px;padding:8px 10px;font-size:.78em;line-height:1.5;
       box-shadow:0 6px 18px rgba(0,0,0,.18);white-space:nowrap;display:none}
  .tip b{font-weight:500} .tip .k{color:var(--secondary-text-color)}
  .tip .row{display:flex;justify-content:space-between;gap:16px;align-items:center}
  .tip .sw{margin-right:6px}
  .tag{font-size:.85em;color:var(--secondary-text-color);margin-left:6px}
  table{border-collapse:collapse;width:100%;font-size:.8em}
  th,td{padding:4px 6px;text-align:right;border-bottom:1px solid var(--divider-color,rgba(0,0,0,.08))}
  th:first-child,td:first-child{text-align:left}
  th{color:var(--secondary-text-color);font-weight:500;position:sticky;top:0;background:var(--card-background-color)}
  button.lnk{background:none;border:none;color:var(--primary-color);cursor:pointer;font:inherit;font-size:1em;padding:0}
  .effc .sect{font-size:.78em;text-transform:uppercase;letter-spacing:.05em;color:var(--secondary-text-color);margin:6px 0 2px}
  .effc .legend{font-size:.8em;margin:2px 0 4px}
  .etwrap{max-height:240px;overflow:auto;margin:4px 0;border:1px solid var(--divider-color,rgba(127,127,127,.25));border-radius:8px}
  .ettab{width:100%;border-collapse:collapse;font-size:.8em;font-variant-numeric:tabular-nums}
  .ettab th{position:sticky;top:0;z-index:1;background:var(--ha-card-background,var(--card-background-color,#1c1c1c));text-align:right;font-weight:500;color:var(--secondary-text-color);padding:4px 6px}
  .ettab td{text-align:right;padding:2px 6px;white-space:nowrap}
  .ettab td.ico{text-align:center;width:1.2em}.ettab td.res{text-align:left;color:var(--secondary-text-color);white-space:normal}
  .ettab th:last-child{text-align:left}
  .ettab tr.dirh td{text-align:left;font-weight:600;padding-top:6px;color:var(--primary-text-color)}
  .ettab tr.current{background:rgba(127,127,127,.12);font-weight:600}.ettab tr.current td.res{color:var(--primary-color)}
  .ettab tr.pending,.ettab tr.skipped,.ettab tr.no_response{opacity:.55}
  .ettab tr.measured td.ico{color:var(--success-color,#43a047)}.ettab tr.limit td.ico,.ettab tr.no_data td.ico{color:var(--warning-color,#ffa600)}
  .etbar{height:6px;border-radius:3px;background:var(--divider-color,rgba(127,127,127,.25));overflow:hidden;margin:3px 0 6px}
  .etbar i{display:block;height:100%;background:var(--primary-color);border-radius:3px}
  .pan{display:inline-flex;gap:3px;margin-left:8px;vertical-align:middle}
  .pan button{border:1px solid var(--divider-color,rgba(127,127,127,.3));background:none;color:var(--primary-text-color);font:inherit;font-size:.92em;
    line-height:1.3;padding:1px 8px;border-radius:8px;cursor:pointer} .pan button:hover:not(:disabled){background:rgba(127,127,127,.12)}
  .pan button:disabled{opacity:.35;cursor:default}
  .bar{height:6px;border-radius:3px;background:var(--divider-color,rgba(127,127,127,.2));position:relative;margin-top:6px}
  .bar i{position:absolute;left:0;top:0;bottom:0;border-radius:3px}
  .bar b{position:absolute;top:-3px;bottom:-3px;width:2px;border-radius:1px;background:var(--primary-text-color)}
  /* ---- the look of a native app: system font, grouped surfaces, segmented controls, switches and pill buttons ---- */
  ha-card{--a-ink:#1d1d1f;--a-label:rgba(60,60,67,.6);--a-fill:rgba(118,118,128,.12);--a-fill2:rgba(118,118,128,.075);--a-sep:rgba(60,60,67,.14);
    --a-knob:#fff;--a-blue:#007aff;--a-green:#34c759;--a-orange:#ff9500;--a-red:#ff3b30;
    font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","SF Pro Display","Inter","Segoe UI Variable","Segoe UI",Roboto,sans-serif;
    -webkit-font-smoothing:antialiased;letter-spacing:-.01em;border-radius:var(--ha-card-border-radius,22px);padding:18px}
  ha-card.x-dark{--a-ink:#f5f5f7;--a-label:rgba(235,235,245,.6);--a-fill:rgba(118,118,128,.24);--a-fill2:rgba(118,118,128,.14);--a-sep:rgba(84,84,88,.55);
    --a-knob:#636366;--a-blue:#0a84ff;--a-green:#30d158;--a-orange:#ff9f0a;--a-red:#ff453a}
  .title{font-size:1.32em;font-weight:700;letter-spacing:-.022em}
  .hdr{margin-bottom:14px}
  .chip{font-weight:600;padding:5px 11px;background:var(--a-fill)}
  .sub,.why,.legend,.tag{color:var(--a-label)}
  .dv{border:none!important;background:var(--a-fill2);border-radius:18px!important}
  .top .n{font-weight:600;letter-spacing:-.015em}
  .top .k,.sect,.gh{font-weight:600;letter-spacing:.04em;color:var(--a-label)}
  .big .v{font-weight:300!important;letter-spacing:-.035em;font-size:2.1em!important;font-variant-numeric:tabular-nums}
  .seg{background:var(--a-fill)!important;border-radius:9px!important;padding:2px!important;gap:0!important;flex-wrap:wrap!important}
  .seg button{flex:1 1 auto;border-radius:7px!important;font-weight:500;color:var(--a-ink)!important;padding:6px 6px!important;max-width:100%;transition:background .2s,box-shadow .2s;min-width:0;overflow:hidden;text-overflow:ellipsis}
  .seg button.on{background:var(--a-knob)!important;box-shadow:0 3px 8px rgba(0,0,0,.12),0 3px 1px rgba(0,0,0,.04)!important;font-weight:600}
  .seg button:hover:not(.on){background:transparent!important;opacity:.7}
  .step{border:none!important;background:var(--a-fill);border-radius:9px!important;gap:0!important}
  .step button{width:38px!important;color:var(--a-ink)!important}
  .step button:first-child{border-right:.5px solid var(--a-sep)} .step button:last-child{border-left:.5px solid var(--a-sep)}
  .step span{font-weight:600}
  .tg{width:51px!important;height:31px!important;border-radius:16px!important;background:var(--a-fill)!important;transition:background .25s!important}
  .tg::after{top:2px!important;left:2px!important;width:27px!important;height:27px!important;transition:left .25s cubic-bezier(.3,.7,.4,1.2)!important;
    box-shadow:0 3px 8px rgba(0,0,0,.15),0 3px 1px rgba(0,0,0,.06)!important}
  .tg.on{background:var(--a-green)!important} .tg.on::after{left:22px!important}
  .btn{border:none!important;border-radius:999px!important;background:var(--a-fill)!important;color:var(--a-blue)!important;font-weight:600;padding:9px 16px!important;transition:transform .12s}
  .btn:active{transform:scale(.97)}
  .btn.pri{background:var(--a-blue)!important;color:#fff!important}
  input[type=time],input[type=datetime-local],input[type=number],select{border:none!important;background:var(--a-fill)!important;border-radius:8px!important;font-weight:600;color:var(--a-ink)!important}
  .bar{height:6px;background:var(--a-fill)}
  details.fold{border-top:none;margin-top:2px;background:var(--a-fill2);border-radius:14px;padding:0 14px}
  details.fold>summary{text-transform:none;letter-spacing:-.01em;font-size:.92em;font-weight:500;color:var(--a-ink);padding:12px 0;justify-content:space-between;flex-direction:row-reverse}
  details.fold>summary::before{transform:rotate(-45deg);color:var(--a-label);width:7px;height:7px}
  details.fold[open]>summary::before{transform:rotate(45deg)}
  details.fold>.fb{padding:0 0 12px}
  .tip,.stip{border:none!important;border-radius:12px!important;box-shadow:0 8px 24px rgba(0,0,0,.16),0 0 0 .5px var(--a-sep)!important;
    background:color-mix(in srgb,var(--card-background-color,#fff) 86%,transparent)!important;-webkit-backdrop-filter:blur(20px) saturate(1.8);backdrop-filter:blur(20px) saturate(1.8)}
  .ib{border-width:1.2px;font:600 11px/1 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;font-style:normal}
  .ib.on{background:var(--a-blue);border-color:var(--a-blue)}
  table th{font-weight:600;color:var(--a-label)} th,td{border-bottom:.5px solid var(--a-sep)}
  .tile{border:none!important;background:var(--a-fill2);border-radius:16px!important;padding:10px 12px!important}
  .etwrap{border:none!important;background:var(--a-fill2);border-radius:12px!important}
  .pan button{border:none!important;background:var(--a-fill)!important;border-radius:999px!important;font-weight:600}
`;

// Options every card has: hide the title, the legend or the explanations, and scale the text.
const COMMON_LABELS = {
  en: { title: 'Title', hours: 'Hours ahead', window: 'Cheapest block (hours)', device: 'Device', weather: 'Weather entity', house: 'House',
    hide_title: 'Hide the title', details: 'Technical details and the efficiency test', hide_legend: 'Hide the legend', hide_details: 'Hide explanations and sub-lines',
    hide_labels: 'Hide the labels on the picture', text_scale: 'Text size', low_power: 'Light mode (slow screen or wall panel)', scroll_still: 'Hold still while scrolling',
    green_paths: 'Lines always green', parts: 'What to show', refresh: 'New values every', tap_path: 'Open on tap',
    cover_down: 'Roller shutter: big window downstairs', cover_up1: 'Roller shutter: left window upstairs',
    cover_up2: 'Roller shutter: middle window upstairs', cover_up3: 'Roller shutter: right window upstairs',
    hide_devices: 'Hide the devices layer', hide_price: 'Hide the price stripe' },
  nl: { title: 'Titel', hours: 'Uren vooruit', window: 'Goedkoopste blok (uren)', device: 'Apparaat', weather: 'Weer-entiteit', house: 'Huis',
    hide_title: 'Titel verbergen', details: 'Technische details en de rendementstest', hide_legend: 'Legenda verbergen', hide_details: 'Toelichting en onderschriften verbergen',
    hide_labels: 'Labels op de afbeelding verbergen', text_scale: 'Tekstgrootte', low_power: 'Lichte modus (traag scherm of wandpaneel)', scroll_still: 'Stilstaan tijdens het scrollen',
    green_paths: 'Lijnen altijd groen', parts: 'Wat tonen', refresh: 'Nieuwe waarden elke', tap_path: 'Openen bij tikken',
    cover_down: 'Rolluik: groot raam beneden', cover_up1: 'Rolluik: linker raam boven',
    cover_up2: 'Rolluik: middelste raam boven', cover_up3: 'Rolluik: rechter raam boven',
    hide_devices: 'Apparatenlaag verbergen', hide_price: 'Prijsstrook verbergen' },
};
const COMMON_HELP = {
  en: { text_scale: '1 = normal; 0.8 is smaller, 1.3 larger', low_power: 'No animations, glow or blur, live values every 5 seconds and charts every minute.', scroll_still: 'No new values and no movement while the page scrolls. Only useful when a page scrolls unevenly.',
    green_paths: 'Off: a line turns yellow while the sun gives 80 % or more of its power, and blue while more than half comes from the battery (the settings of HomeEMS have both, with the colours).', parts: 'Empty: everything.' },
  nl: { text_scale: '1 = normaal; 0,8 is kleiner, 1,3 groter', low_power: 'Geen animaties, gloed of vervaging, live waarden elke 5 seconden en grafieken elke minuut.', scroll_still: 'Geen nieuwe waarden en geen beweging zolang de pagina scrolt. Alleen nuttig als een pagina schokkerig scrolt.',
    green_paths: 'Uit: een lijn wordt geel zolang de zon 80 % of meer van het vermogen levert, en blauw zolang meer dan de helft uit de accu komt (beide staan met hun kleur in de instellingen van HomeEMS).', parts: 'Leeg: alles.' },
};
const formLang = () => (document.documentElement.lang || navigator.language || 'en').toLowerCase().startsWith('nl') ? 'nl' : 'en';
function withCommon(form, picture = false) {
  const schema = (form.schema || []).slice();
  if (!schema.some(x => x.name === 'title')) schema.unshift({ name: 'title', selector: { text: {} } });
  schema.push({ type: 'grid', name: '', schema: [
    { name: 'hide_title', selector: { boolean: {} } },
    { name: 'hide_legend', selector: { boolean: {} } },
    { name: 'hide_details', selector: { boolean: {} } },
    ...(picture ? [{ name: 'hide_labels', selector: { boolean: {} } }] : []),
    { name: 'low_power', selector: { boolean: {} } },
    { name: 'scroll_still', selector: { boolean: {} } },
  ] });
  schema.push({ name: 'text_scale', selector: { number: { min: 0.6, max: 2, step: 0.05, mode: 'slider' } } });
  return { ...form, schema,
    computeLabel: x => COMMON_LABELS[formLang()][x.name] || x.name,
    computeHelper: x => COMMON_HELP[formLang()][x.name] };
}

// For cards with the option ``scroll_still`` (off by default): while the page scrolls nothing is redrawn and nothing moves. On a phone the scrolling itself goes on beside the page's
// own work; when that work changes the picture meanwhile (a new value, a moving cable) the page can be put back where it
// was when the work began, again and again. What was held back is drawn a moment after the page stands still.
const Scrolling = {
  REST_MS: 250, on: false, timer: null, last: 0,
  seen() {
    this.last = Date.now();
    if (this.on) return;
    this.on = true;
    for (const c of Store.cards) if (c._card && c.still) c._card.classList.add('x-still');
    this.timer = setTimeout(() => this.rest(), this.REST_MS);
  },
  rest() {
    const left = this.last + this.REST_MS - Date.now();
    if (left > 5) { this.timer = setTimeout(() => this.rest(), left); return; } // one timer, not one per scroll event
    this.on = false;
    for (const c of [...Store.cards]) {
      if (c._card) c._card.classList.remove('x-still');
      try { if (c._late) c._render(); if (c._onSeen) c._onSeen(); } catch (e) { console.error('HomeEMS card:', e); }
    }
  },
};
if (typeof window !== 'undefined' && window.addEventListener) for (const ev of ['scroll', 'touchstart', 'touchmove']) window.addEventListener(ev, () => Scrolling.seen(), { passive: true, capture: true });

class HomeEMSBase extends HTMLElement {
  static getConfigForm() { return withCommon({ schema: [{ name: 'title', selector: { text: {} } }] }); }
  get textScale() { return clamp(Number(this._config && this._config.text_scale) || 1, 0.6, 2); }
  // the common options on the rendered card: classes for what is hidden, the text size
  _applyCommon() {
    const o = this._config || {}, c = this._card, k = this.textScale;
    c.classList.toggle('x-notitle', !!o.hide_title);
    c.classList.toggle('x-nolegend', !!o.hide_legend);
    c.classList.toggle('x-nodetail', !!o.hide_details);
    c.classList.toggle('x-dark', this.dark);
    c.classList.toggle('x-low', this.low);
    c.style.fontSize = k === 1 ? '' : `${k}em`;
    if (k === 1) return;
    // text inside charts has its own sizes: scale those too (a picture that sizes its own text opts out)
    for (const el of c.querySelectorAll('svg:not([data-own-scale]) [font-size]')) {
      if (el.closest('svg[data-own-scale]')) continue;
      const base = el.dataset.fs || el.getAttribute('font-size');
      el.dataset.fs = base;
      el.setAttribute('font-size', (parseFloat(base) * k).toFixed(2));
    }
  }
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._onStore = () => this._render();
  }
  setConfig(config) { this._config = Object.assign({}, config || {}); this._key = null; this._render(); }
  set hass(h) {
    this._hass = h;
    Store.check(h, this._config && this._config.entry_id);
    this._render(); // re-renders only when data, theme, language or size changed
  }
  get hass() { return this._hass; }
  connectedCallback() {
    Store.listeners.add(this._onStore);
    // live values (price, grid, SOC) change between plans: refresh while the page is visible
    Store.join(this);
    // a card that is not on the screen is not redrawn until it is
    if (!this._io && typeof IntersectionObserver === 'function') this._io = new IntersectionObserver(l => {
      this._out = !l[l.length - 1].isIntersecting;
      if (!this._out) { this._render(); if (this._onSeen) this._onSeen(); }
    }, { rootMargin: '200px' });
    if (this._io) this._io.observe(this);
    this._onVisible = () => { if (document.visibilityState === 'visible' && this._hass) Store.check(this._hass, this.entryId); };
    document.addEventListener('visibilitychange', this._onVisible);
    if (!this._ro) this._ro = new ResizeObserver(() => this._render());
    this._ro.observe(this);
    this._key = null;
    this._render();
  }
  disconnectedCallback() {
    if (this._full) this.closeFull();
    Store.listeners.delete(this._onStore); Store.leave(this); if (this._io) { this._io.disconnect(); this._out = false; } if (this._ro) this._ro.disconnect();
    document.removeEventListener('visibilitychange', this._onVisible);
  }
  // once per second: what was held back, and the countdowns between redraws (a redraw only comes when the data changes)
  _tick1() {
    if (this._late) this._render();
    if (this._out) return;
    const cds = this.shadowRoot.querySelectorAll('.cd[data-until]');
    if (cds.length) { const f = new Fmt(this._hass, this.data || {}); cds.forEach(el => { el.textContent = fmtLeft(Number(el.dataset.until) - Date.now(), f); }); }
  }
  get still() { return Scrolling.on && !!(this._config && this._config.scroll_still); }
  get low() { return LOW_ALL || !!(this._config && this._config.low_power); }
  get pollMs() { return this.low ? 5000 : Store.LIVE_MS; }
  // how long live values alone may wait for a redraw (a new plan, setting or theme is drawn at once)
  get holdMs() { return this.slow ? (this.low ? 60000 : 15000) : this.low ? 5000 : 0; }
  get data() { return Store.data[Store.key(this._config && this._config.entry_id)]; }
  // in full screen the charts are drawn for the width of the screen
  get clientWidth() { return this._full && this._dlg ? this._dlg.card.clientWidth : super.clientWidth; }
  get dark() { return !!this._navy || !!(this._hass && this._hass.themes && this._hass.themes.darkMode); }
  get pal() { return this._navy ? PALETTE.navy : PALETTE[this.dark ? 'dark' : 'light']; }
  get entryId() { return this._config && this._config.entry_id; }
  // time left, counting down (see _countdowns)
  _cd(until, d, f) {
    return `<span class="cd" data-until="${until - d.now + Date.now()}">${esc(fmtLeft(until - d.now, f))}</span>`;
  }
  // too little sun for the car: how much, and how long until it stops (as the curve in the settings says)
  _sunLow(c, d, f) {
    const x = c.sun_low;
    if (!x || !c.connected) return '';
    return `<span class="sunlow">${SUN_I}${esc(f.s('sun_low_' + x.then, { w: f.watt(x.w), t: '\u0000' })).replace('\u0000', this._cd(x.until, d, f))}</span>`;
  }
  _render() {
    if (!this._hass || !this._config || !this.isConnected) return;
    const d = this.data, f = new Fmt(this._hass, d);
    const key = [d, this.dark, f.key, this.clientWidth, this._table, !!this._full, this.extraKey ? this.extraKey() : ''].map(x => typeof x === 'object' ? x : String(x));
    const old = this._key, others = old && key.every((v, i) => !i || v === old[i]), was = old && old[0];
    if (others && d === was) return;
    // not on the screen (a card that hides itself is never "on screen")
    if (old && this._out && !this._full && this.style.display !== 'none') { this._late = true; return; }
    if (old && was && this.still && !this._full) { this._late = true; return; } // drawn when the page stands still
    const live = others && d && was && !d.error && d._v != null && d._v === was._v; // only live values changed
    if (live && Date.now() - this._drawnAt < this.holdMs - 100) { this._late = true; return; }
    this._late = false;
    // not while typing in a field or with a drop-down open: rebuilding the card would replace (and close) it
    const ae = this.shadowRoot.activeElement, editing = ae && (ae.tagName === 'INPUT' || ae.tagName === 'SELECT');
    if (this._hovering || editing) {
      this._pendingRender = true;
      if (editing && !ae._emsWait) {
        ae._emsWait = true;
        // a moment later: leaving a field by clicking a button must let that click land before the card is rebuilt
        ae.addEventListener('blur', () => setTimeout(() => {
          ae._emsWait = false;
          if (this._pendingRender && !this._hovering) { this._pendingRender = false; this._render(); }
        }, 300), { once: true });
      }
      return;
    }
    this._key = key; this._drawnAt = Date.now();
    let body;
    if (!d) body = `<div class="msg" data-hold>${esc(f.s('no_data'))}</div>`;
    else if (d.error) body = `<div class="msg" data-hold>${esc(f.s('not_found'))}</div>`;
    else body = this._full && this.fullBody ? this.fullBody(d, f) : this.body(d, f);
    // the same picture, or one built the same: no new elements (much less work for the browser)
    const plain = body.replace(/animation-delay:[^;"]+/g, '');
    if (live && !this.slow && this._card && this._card.isConnected && !this._full) {
      if (plain === this._plain) return;
      if (this.patches) {
        const t = document.createElement('template');
        t.innerHTML = body;
        if (patchDom(this._card, t.content)) { this._plain = plain; this._applyCommon(); if (this._onPatch) this._onPatch(d, f); return; }
      }
    }
    this._plain = plain;
    // keep the card's height while it is rebuilt: otherwise the page is briefly shorter (empty chart) and
    // browsers without scroll anchoring (Safari, the iOS app) jump back up on every refresh
    const h = this.offsetHeight, above = !this._full && this._isAbove();
    if (h) this.style.minHeight = h + 'px';
    const fh = this._full && this._dlg ? this._dlg.card.offsetHeight : 0;
    if (fh) this._dlg.card.style.minHeight = fh + 'px';
    // keep the same <ha-card> and only replace what is in it: a new ha-card draws its content a moment later
    // (Lit renders asynchronously), so the page is briefly too short and the browser scrolls back to the top
    const css = `${BASE_CSS}${this.css || ''}`;
    if (!this._main || !this._main.isConnected) {
      this.shadowRoot.innerHTML = '<style></style><ha-card></ha-card>';
      this._style = this.shadowRoot.querySelector('style');
      this._main = this.shadowRoot.querySelector('ha-card');
      this._dlg = null;
      if (this._full) { this._full = false; this.style.minHeight = ''; }
    }
    // in full screen the card is drawn in the dialog (and the card on the page stays empty: one copy of every id)
    this._card = this._full && this._dlg ? this._dlg.card : this._main;
    if (this._style.textContent !== css) this._style.textContent = css;
    this._card.innerHTML = body;
    // folded sections keep their state when the card is rebuilt
    this._folds = this._folds || {};
    for (const el of this._card.querySelectorAll('details[data-fold]')) {
      if (this._folds[el.dataset.fold] ?? this._config.open) el.open = true;
      el.addEventListener('toggle', () => { this._folds[el.dataset.fold] = el.open; });
    }
    if (d && !d.error && this.afterRender) this.afterRender(d, f);
    if (d && !d.error) wireEffCharts(this.shadowRoot, f, this.pal);
    wireInfo(this.shadowRoot, f);
    if (d && !d.error) this._fullButton(f);
    this._applyCommon();
    // while there is only a line to show (loading, an error) the card keeps the height it had
    if (h) this.style.minHeight = this._full ? this._fullH + 'px' : body.includes(' data-hold') ? h + 'px' : '';
    if (fh) this._dlg.card.style.minHeight = '';
    if (h && above) this._keepPlace(h);
  }
  // a card above what is on the screen that gets another height moves what is being read: browsers with scroll anchoring
  // make up for it themselves, the others (Safari, the iOS app) are helped
  _isAbove() {
    return !('overflowAnchor' in document.documentElement.style) && !!this.getBoundingClientRect && this.getBoundingClientRect().bottom <= 0;
  }
  _keepPlace(h) { const by = this.offsetHeight - h; if (by) window.scrollBy(0, by); }
  rerender() { this._key = null; this._render(); }
  // Full screen: a card with a chart gets a button (top right) that shows it over the whole screen, in a modal
  // <dialog> (the browser's top layer: always the whole screen, wherever the page is scrolled and whatever is
  // around the card). The card is drawn in it at the screen's width, with all of its hover and buttons; the
  // cross, Escape or the back gesture closes it.
  get fullable() { return true; }
  // a chart's height: in full screen taller (up to about 60% of the screen), on the page as it is
  _tall(h, k = 1.8) { return this._full ? Math.round(clamp(h * k, h, ((typeof window !== 'undefined' && window.innerHeight) || 800) * 0.6)) : h; }
  _fullButton(f) {
    const c = this._card;
    if (!this.fullable || c.querySelector('.fsb') || (!this._full && !c.querySelector('svg[role="img"], svg#svg, .strip, .hm, .evplan, .us .track'))) return;
    const b = document.createElement('button'), lbl = f.s(this._full ? 'pc_close' : 'fs_open');
    b.type = 'button'; b.className = 'fsb' + (this._full ? ' x' : ''); b.title = lbl; b.setAttribute('aria-label', lbl);
    b.innerHTML = this._full
      ? '<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>'
      : '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
    // on press: leaving a chart lets a waiting refresh rebuild the card, which would swallow a click
    const act = () => { if (this._full) this.closeFull(); else this.openFull(); };
    b.addEventListener('pointerdown', ev => { if (ev.button) return; ev.preventDefault(); ev.stopPropagation(); act(); });
    b.addEventListener('click', ev => { ev.stopPropagation(); if (ev.detail === 0) act(); }); // the keyboard
    // top right in the card's corner (the header keeps room for it); in full screen it stays in view
    b.classList.add('abs'); c.prepend(b); c.classList.add('has-fsb');
  }
  openFull() {
    if (this._full || !this._main) return;
    if (!this._dlg) {
      const dl = document.createElement('dialog');
      dl.className = 'emsfull';
      dl.innerHTML = '<ha-card></ha-card>';
      dl.card = dl.firstElementChild;
      dl.addEventListener('cancel', ev => { ev.preventDefault(); this.closeFull(); });
      dl.addEventListener('close', () => { if (this._full) this.closeFull(); });
      this.shadowRoot.appendChild(dl);
      this._dlg = dl;
      if (this._ro) this._ro.observe(dl.card);
    }
    // the same background as the card (a theme or the panel may give cards their own)
    const bg = getComputedStyle(this._main).backgroundColor;
    this._dlg.style.background = bg && !/^rgba\(.*,\s*0\)$|transparent/.test(bg) ? bg : '';
    this._fullH = this.offsetHeight;
    this.style.minHeight = this._fullH + 'px';
    this._full = true; this._hovering = false; this._pendingRender = false;
    this._main.innerHTML = '';
    this._dlg.scrollTop = 0;
    if (!this._dlg.open) this._dlg.showModal();
    this.rerender();
  }
  closeFull() {
    if (!this._full) return;
    this._full = false; this._hovering = false; this._pendingRender = false;
    if (this._dlg) { this._dlg.card.innerHTML = ''; if (this._dlg.open) this._dlg.close(); }
    this.rerender();
    this.style.minHeight = '';
  }
  // scroll a time chart: the buttons move half a window, dragging (or swiping) and a sideways wheel follow the pointer
  // scroll a time chart: the buttons move half a window; dragging (or swiping) and a sideways wheel move the chart
  // along with the pointer, redrawn as it goes (``redraw``); the plan and the schedule scroll together
  _wirePan(d, hours, redraw) {
    const sr = this.shadowRoot, t = timeline(d, hours, this._pan), span = t.x1 - t.x0;
    const setPan = (v, final) => {
      const pan = timeline(d, hours, v).pan;
      this._pan = final ? Math.round(pan / 900000) * 900000 : pan;
      PanSync.set(this, this._pan, final);
      if (final) { this._hovering = false; this.rerender(); return; }
      if (!this._panRaf) this._panRaf = requestAnimationFrame(() => { this._panRaf = 0; if (redraw) redraw(); });
    };
    for (const b of sr.querySelectorAll('.pan button')) b.onclick = () => { const k = Number(b.dataset.pan); setPan(k ? t.pan + k * span / 2 : 0, true); };
    const svg = sr.getElementById('svg');
    if (!svg || svg._panWired || (t.back < 60000 && t.fwd < 60000)) return;
    svg._panWired = true;
    svg.style.touchAction = 'pan-y';
    svg.style.userSelect = 'none';
    // the drawing area is about 90% of the width: a pixel dragged is that much time
    const msPerPx = () => (timeline(d, hours, this._pan).x1 - timeline(d, hours, this._pan).x0) / Math.max(1, svg.getBoundingClientRect().width * 0.9);
    let sx = null, p0 = 0, pid = null, moved = false;
    svg.addEventListener('pointerdown', ev => { if (ev.button) return; sx = ev.clientX; p0 = this._pan || 0; pid = ev.pointerId; moved = false; });
    svg.addEventListener('pointermove', ev => {
      if (sx == null || ev.pointerId !== pid) return;
      const dx = ev.clientX - sx;
      if (!moved && Math.abs(dx) <= 6) return;
      if (!moved) { moved = true; this._panning = true; this._hovering = true; try { svg.setPointerCapture(pid); } catch (e) { /* pointer already gone */ } svg.style.cursor = 'grabbing'; }
      setPan(p0 - dx * msPerPx(), false);
    });
    const end = ev => {
      if (sx == null || ev.pointerId !== pid) return;
      sx = null; svg.style.cursor = ''; this._panning = false;
      if (moved) setPan(this._pan, true);
    };
    svg.addEventListener('pointerup', end); svg.addEventListener('pointercancel', end);
    let timer = null;
    svg.addEventListener('wheel', ev => {
      // sideways only (a touchpad, shift + wheel): the page keeps its vertical scroll; ctrl + wheel zooms
      const dxw = ev.deltaX || (ev.shiftKey ? ev.deltaY : 0);
      if (ev.ctrlKey || !dxw || Math.abs(ev.deltaX) < Math.abs(ev.deltaY) && !ev.shiftKey) return;
      ev.preventDefault();
      // a mouse wheel moves a notch (about 100 px) at a time: a tenth of the window per notch, a touchpad follows the finger
      const px = ev.deltaMode === 1 ? dxw * 16 : dxw;
      const step = Math.abs(px) >= 50 ? Math.sign(px) * span / 10 : px * msPerPx();
      setPan((this._pan || 0) + step, false);
      clearTimeout(timer);
      timer = setTimeout(() => setPan(this._pan, true), 250);
    }, { passive: false });
  }
  hover(on) { if (!on && this._panning) return; this._hovering = on; if (!on && this._pendingRender) { this._pendingRender = false; this._render(); } }
  // true when an hour label at t would overlap the day label of the midnight before it
  _nearDay(t, X, f) {
    for (let k = 1; k <= 24; k++) {
      const m = t - k * 3600000;
      if (Number(f.hour(m)) === 0) return X(t) - X(m) < 8 + f.day(m).length * 6.2 + 10;
    }
    return false;
  }
  _axis(parts, f, X, x0, x1, now, y0, y1, yText, iwLeft, iwRight, p) {
    const span = (x1 - x0) / 3600000, pxh = (iwRight - iwLeft) / span;
    const stepH = pxh < 14 ? 6 : pxh < 28 ? 3 : 1;
    for (let t = Math.ceil(x0 / 3600000) * 3600000; t <= x1; t += 3600000) {
      const hr = Number(f.hour(t)), x = X(t);
      if (hr === 0) {
        parts.push(`<line x1="${x}" x2="${x}" y1="${y0}" y2="${y1}" stroke="${p.axis}" stroke-width="1"/>`);
        const dx = X(now) - x, w = 8 + f.day(t).length * 6.2;
        if (!(dx > -20 && dx < w + 14) && x + w < iwRight + 4)
          parts.push(`<text x="${x + 4}" y="${yText}" font-size="11" fill="${p.ink2}" font-weight="500">${esc(f.day(t))}</text>`);
      } else if (hr % stepH === 0 && x > iwLeft + 10 && x < iwRight - 10 && !this._nearDay(t, X, f) && Math.abs(x - X(now)) > 24) {
        parts.push(`<text x="${x}" y="${yText}" font-size="11" text-anchor="middle" fill="${p.ink2}">${esc(f.hour(t))}</text>`);
      }
    }
    parts.push(`<line x1="${X(now)}" x2="${X(now)}" y1="${y0 - 14}" y2="${y1}" stroke="${p.ink}" stroke-width="1.5"/>`);
    parts.push(`<text x="${X(now)}" y="${yText}" font-size="11" text-anchor="middle" fill="${p.ink}" font-weight="600">${esc(f.s('now'))}</text>`);
  }
  _regionLabels(parts, f, X, x0, now, y, hasPast, p) {
    if (X(now) - X(x0) > 90) // only when the measured part is wide enough for its label
      parts.push(`<text x="${X(now) - 8}" y="${y}" font-size="11" text-anchor="end" fill="${p.ink2}">◂ ${esc(f.s('measured'))}</text>`);
    // (X clamps to the window: scrolled away from now, a side may be missing)
    if (X(now + 6 * 3600000) - X(now) > 90) parts.push(`<text x="${X(now) + 8}" y="${y}" font-size="11" fill="${p.ink2}">${esc(f.s('expected'))} ▸</text>`);
    if (!hasPast && X(now) - X(x0) > 90) parts.push(`<text x="${(X(x0) + X(now)) / 2}" y="${y + 40}" font-size="11" text-anchor="middle" fill="${p.ink2}" font-style="italic">${esc(f.s('no_history'))}</text>`);
  }
  getCardSize() { return 4; }
}

/* ======================================================================= status card */
// the select of the profiles (status card, header of the app): its value follows the data unless it is being used
function wireProfile(el, d, act, hold) {
  if (!el.matches(':focus')) el.value = d.profiles.active || '';
  el.onfocus = () => hold && hold(true);
  el.onblur = () => hold && setTimeout(() => hold(false), 0);
  el.onchange = () => {
    const name = el.value ? (d.profiles.list.find(x => x.id === el.value) || {}).name : 'normal';
    if (name && el.dataset.e) act('select', 'select_option', { entity_id: el.dataset.e, option: name });
    el.blur();
  };
}
class HomeEMSStatusCard extends HomeEMSBase {
  static getStubConfig() { return {}; }
  get css() {
    return `
    .hero{display:flex;gap:12px;align-items:flex-start;margin:2px 0 14px;padding:12px 14px;border-radius:12px;
          background:var(--secondary-background-color,rgba(127,127,127,.08))}
    .hero .ic{width:10px;height:10px;border-radius:50%;margin-top:6px;flex:none}
    .hero .tx{font-size:1.02em;line-height:1.45;color:var(--primary-text-color)}
    .tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:8px;margin-bottom:14px}
    .tile{border:1px solid var(--divider-color,rgba(0,0,0,.08));border-radius:12px;padding:8px 10px}
    .tile .k{font-size:.72em;color:var(--secondary-text-color);text-transform:uppercase;letter-spacing:.04em}
    .tile .v{font-size:1.3em;color:var(--primary-text-color);font-weight:500;line-height:1.35}
    .tile .x{font-size:.74em;color:var(--secondary-text-color)}
    .dev{display:grid;grid-template-columns:auto 1fr auto;gap:2px 10px;align-items:baseline;padding:9px 0;border-top:1px solid var(--divider-color,rgba(0,0,0,.08))}
    .dev .n{font-weight:500;color:var(--primary-text-color)}
    .dev .m{color:var(--secondary-text-color);font-size:.8em;text-align:right;white-space:nowrap}
    .dev .d{grid-column:2/4;color:var(--secondary-text-color);font-size:.85em;line-height:1.4}
    .dev .sunlow{display:block;color:var(--warning-color,#ff9f0a);font-weight:500;margin-top:2px}
    .dev .prot{display:block;color:var(--warning-color,#ff9f0a);font-weight:500;margin-top:2px}
    .dev .cd{font-variant-numeric:tabular-nums}
    .next{margin:0;padding:0;list-style:none;font-size:.88em}
    .next li{display:flex;gap:10px;padding:3px 0;color:var(--primary-text-color)} .next .w{color:var(--secondary-text-color);min-width:88px}
    h4{margin:14px 0 4px;font-size:.72em;font-weight:500;color:var(--secondary-text-color);text-transform:uppercase;letter-spacing:.06em}`;
  }
  body(d, f) {
    const p = this.pal;
    const dotCls = d.status === 'active' ? 'on' : d.status === 'shadow' ? '' : 'warn';
    const tiles = [];
    const day = d.slots.filter(s => s.e > d.now && s.s < d.now + 86400000).map(s => s.ip).filter(v => v != null).sort((a, b) => a - b);
    let rank = '', heroColor = p.house;
    if (d.import_price != null && day.length > 4) {
      const below = day.filter(v => v < d.import_price - 1e-9).length / day.length;
      rank = f.s('rank', { q: below < 0.25 ? f.s('cheap') : below > 0.75 ? f.s('expensive') : f.s('normal') });
    }
    tiles.push(this._tile(f.s('price_now'), f.price(d.import_price), rank));
    if (!this._config.compact) {
      if (d.grid_w != null) tiles.push(this._tile(f.s('grid'), f.watt(Math.abs(d.grid_w)), d.grid_w >= 0 ? f.s('importing') : f.s('exporting')));
      if (d.battery) tiles.push(this._tile(f.s('battery'), f.pct(d.battery.soc), d.battery.setpoint_w ? f.watt(d.battery.setpoint_w) : ''));
      if (d.free_current_a != null) tiles.push(this._tile(f.s('free'), f.n1(d.free_current_a) + ' A', ''));
    }
    tiles.push(this._tile(f.s('savings'), f.money(d.savings_total),
      (() => {
        const st = batteryStored(d.battery), bat = f.money(d.savings_battery || 0);
        const a = st && st.value >= 0.01 ? f.s('sav_stored', { a: bat, v: f.money(st.value) }) : bat;
        return d.savings_solar ? f.s('sav_split', { a, b: f.money(d.savings_solar) }) : st && st.value >= 0.01 && d.battery ? a : '';
      })()));

    const devs = [];
    if (d.battery) {
      const b = d.battery;
      heroColor = p.battery;
      devs.push(`<div class="dev"><span class="sw" style="background:${p.battery}"></span><span class="n">${esc(b.name)}</span>
        <span class="m">${esc(f.s('m_' + b.mode))}</span>
        <span class="d">${esc(f.s('r_' + (b.reason || 'no_plan')))}${this._protBat(b, d, f)}${this._socBar(b.soc, b.min_soc, null, p.battery)}</span></div>`);
    }
    const sl = d.solar_limit;
    if (sl && sl.state && sl.state !== 'free') {
      const what = sl.state === 'off' ? f.s('pv_off') : f.s('pv_limited', { w: f.watt(sl.limit_w) });
      devs.push(`<div class="dev"><span class="sw" style="background:${p.solar}"></span><span class="n">${esc(f.s('pv_name'))}</span>
        <span class="m">${esc(what)}</span><span class="d">${esc(f.s('pv_' + (sl.reason || 'export_negative')))}</span></div>`);
    }
    for (const c of d.chargers) {
      const extra = [];
      if (c.connected && c.needed_kwh > 0.05) extra.push(f.s('ev_need', { v: f.n1(c.needed_kwh) }));
      if (c.next_start && c.next_start > d.now) extra.push(f.s('ev_charge_at', { t: f.when(c.next_start, d.now) }));
      if (c.shortfall_kwh > 0.1) extra.push(f.s('ev_short', { v: f.n1(c.shortfall_kwh) }));
      devs.push(`<div class="dev"><span class="sw" style="background:${p.devices}"></span><span class="n">${esc(c.name)}</span>
        <span class="m">${esc(f.s('e_' + c.mode))}${c.current_a ? ' · ' + f.n1(c.current_a) + ' A' : ''}</span>
        <span class="d">${esc(evWhyShort(c, f))}${extra.length ? ' ' + esc(extra.join(' · ')) : ''}${this._sunLow(c, d, f)}${this._protEv(c, d, f)}${c.limitation ? `<span class="prot">${SHIELD}${esc(f.s('lim_' + c.limitation))}</span>` : ''}
        ${c.soc != null && c.connected ? this._socBar(c.soc, null, c.target_soc, p.devices) : ''}</span></div>`);
    }
    for (const l of d.loads || []) {
      const right = l.thermal && l.temperature != null ? f.temp(l.temperature) + (l.target != null ? ' → ' + f.temp(l.target) : '')
        : l.daily ? f.s('run_today', { a: f.n1(l.run_today_h), b: f.n1(l.daily_hours) }) : '';
      devs.push(`<div class="dev"><span class="sw" style="background:${p.devices}"></span><span class="n">${esc(l.name)}</span>
        <span class="m">${esc(right)}</span><span class="d">${esc(f.load(l, d.active))}</span></div>`);
    }
    for (const a of d.appliances) {
      const extra = [];
      if (a.status === 'waiting' && a.planned_start) extra.push(f.s('planned') + ' ' + f.when(a.planned_start, d.now));
      if (a.finish_by && ['waiting', 'starting', 'running'].includes(a.status)) extra.push(f.s('ready_by') + ' ' + f.when(a.finish_by, d.now));
      if (a.status === 'waiting' && a.planned_cost != null && a.cost_if_now != null)
        extra.push(f.s('cost_planned', { v: f.money(a.planned_cost) }) + ', ' + f.s('cost_now', { v: f.money(a.cost_if_now) }));
      devs.push(`<div class="dev"><span class="sw" style="background:${p.devices}"></span><span class="n">${esc(a.name)}</span>
        <span class="m">${esc(f.s('s_' + a.status))}</span><span class="d">${esc(extra.join(' · '))}</span></div>`);
    }
    const next = this._next(d, f);
    return `<div class="hdr"><span class="title">${esc(this._config.title || d.title || f.s('status_title'))}</span>
        ${this._profile(d, f)}<span class="chip" title="${esc(f.s(d.status === 'active' ? 'active_long' : 'shadow_long'))}"><span class="dot ${dotCls}"></span>${esc(f.s(d.status))}</span></div>
      <div class="hero"><span class="ic" style="background:${heroColor}"></span><span class="tx">${esc(this._hero(d, f))}</span></div>
      <div class="tiles">${tiles.join('')}</div>
      ${devs.join('')}
      <h4>${esc(f.s('next'))}</h4>
      ${next.length ? `<ul class="next">${next.map(n => `<li><span class="w">${esc(f.when(n.t, d.now))}</span><span>${esc(n.text)}</span></li>`).join('')}</ul>`
        : `<div class="sub">${esc(f.s('nothing_next'))}</div>`}`;
  }
  // which profile lies over the settings; chosen here (only with profiles)
  _profile(d, f) {
    const ent = ((d.entities || {}).hub || {}).profile, pr = d.profiles;
    if (!pr) return '';
    const opts = [['', f.s('prof_normal')], ...pr.list.map(x => [x.id, x.name])];
    return `<label class="prof" style="margin-left:auto;font-size:.82em;color:var(--secondary-text-color)">${esc(f.s('prof_l'))} <select id="prof" data-e="${esc(ent || '')}"${ent ? '' : ' disabled'} style="font:inherit;color:var(--primary-text-color);background:var(--secondary-background-color,rgba(127,127,127,.1));border:none;border-radius:8px;padding:4px 6px;max-width:150px">${
      opts.map(([v, l]) => `<option value="${esc(v)}"${v === (pr.active || '') ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select></label>`;
  }
  afterRender(d) {
    const el = this.shadowRoot.getElementById('prof');
    if (el && d.profiles) wireProfile(el, d, (dom, s, data) => Store.act(this._hass, this.entryId, dom, s, data), on => this.hover(on));
  }
  _hero(d, f) {
    if (d.status === 'no_grid_measurement') return f.s('no_grid_measurement');
    if (!d.valid) return f.s('invalid') + (d.reason ? ' (' + d.reason + ')' : '');
    if (d.battery) return f.s('r_' + (d.battery.reason || 'no_plan'));
    const ch = d.chargers.find(c => c.connected);
    if (ch) return evWhy(ch, f);
    const l = (d.loads || [])[0];
    if (l) return l.name + ': ' + f.load(l, d.active);
    return f.s(d.status === 'active' ? 'active_long' : 'shadow_long');
  }
  // the grid connection holds a device back: how, and when it goes up again (a countdown, see _countdowns)
  _protEv(c, d, f) {
    if (!c.grid_limited || !c.connected) return '';
    const head = esc(f.s('prot_ev', { a: f.n1(c.current_a || 0), w: f.n1(c.want_a ?? Math.min(c.wanted_a || 0, c.max_current_a || Infinity)) }));
    const up = c.up_at && c.up_at > d.now ? esc(f.s('prot_ev_up', { t: '\u0000' })).replace('\u0000', this._cd(c.up_at, d, f)) : esc(f.s('prot_ev_room'));
    return `<span class="prot">${SHIELD}${head} · ${up}</span>`;
  }
  _protBat(b, d, f) {
    if (b.guard_w) {
      const back = b.guard_back_s ? esc(f.s('prot_bat_back', { t: '\u0000' })).replace('\u0000', this._cd(d.now + b.guard_back_s * 1000, d, f)) : esc(f.s('prot_bat_hold'));
      return `<span class="prot">${SHIELD}${esc(f.s('prot_bat_guard', { w: f.watt(b.guard_w) }))} · ${back}</span>`;
    }
    if (b.grid_capped && b.want_w > 50 && b.want_w > Math.max(0, b.setpoint_w || 0) + 50) return `<span class="prot">${SHIELD}${esc(f.s('prot_bat_charge', { a: f.watt(Math.max(0, b.setpoint_w || 0)), w: f.watt(b.want_w) }))}</span>`;
    return '';
  }
  _tile(k, v, x) { return `<div class="tile"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div><div class="x">${esc(x)}</div></div>`; }
  _socBar(soc, min, target, color) {
    if (soc == null) return '';
    return `<div class="bar"><i style="width:${clamp(soc, 0, 100)}%;background:${color}"></i>
      ${target != null ? `<b style="left:calc(${Math.min(100, target)}% - 1px)"></b>` : ''}
      ${min != null && min > 0 ? `<b style="left:calc(${min}% - 1px);opacity:.35"></b>` : ''}</div>`;
  }
  _next(d, f) {
    const out = [];
    if (d.battery && planFollowed(d.battery)) for (const w of d.battery.windows || []) if (w.e > d.now) out.push({ t: Math.max(w.s, d.now), text: `${d.battery.name}: ${f.s('a_charge_grid')} → ${f.time(w.e)} (${f.n1(w.kwh)} kWh)` });
    for (const c of d.chargers) if (c.next_start && c.next_start > d.now) out.push({ t: c.next_start, text: `${c.name}: ${f.s('ev_charge_at', { t: f.time(c.next_start) })}` });
    for (const a of d.appliances) if (a.status === 'waiting' && a.planned_start) out.push({ t: a.planned_start, text: `${a.name}: ${f.s('planned')}` });
    for (const l of d.loads || []) {
      const s = d.slots.find(x => x.s > d.now && x.lv && ['on', 'boost'].includes(x.lv[l.id]) && !['on', 'boost'].includes(l.level));
      if (s) out.push({ t: s.s, text: `${l.name}: ${s.lv[l.id] === 'on' ? f.s('on_lbl') : f.s('extra')}` });
      const g = l.legionella;
      if (g && !g.active && g.planned > d.now) out.push({ t: g.planned, text: `${l.name}: ${f.s('lg_row')}` });
    }
    return out.sort((a, b) => a.t - b.t).slice(0, 6);
  }
  getCardSize() { return 6; }
  get patches() { return true; }
}

/* ======================================================================= plan card (time series) */
class HomeEMSPlanCard extends viewMixin(HomeEMSBase) {
  get slow() { return true; } // a chart: live values alone redraw it less often
  static getStubConfig() { return { hours: 12 }; }
  get css() {
    return `.wrap{position:relative} svg{display:block;width:100%;overflow:visible}
    .story{display:flex;flex-direction:column;gap:6px;margin:2px 0 12px}
    .st{display:flex;align-items:center;gap:10px;font-size:.92em;line-height:1.35;color:var(--primary-text-color)}
    .st .ic{width:26px;height:26px;border-radius:8px;display:inline-flex;align-items:center;justify-content:center;flex:none;font-size:14px;font-weight:600}
    .st .w{color:var(--secondary-text-color);white-space:nowrap}
    .st .why{color:var(--secondary-text-color)}
    .kpi{margin-left:auto;font-size:.82em;color:var(--secondary-text-color);white-space:nowrap}
    .kpi b{color:var(--primary-text-color);font-weight:500}` + PLANVIEW_CSS;
  }
  body(d, f) {
    const p = this.pal, tl = timeline(d, this.hours, this._pan), { slots } = tl;
    const updated = d.created ? f.s('updated', { t: f.time(d.created) }) : f.s('invalid');
    const hasDev = slots.some(s => sum(s.loads) > 0 || s.giv), hasBat = !!d.battery, hasSolar = slots.some(s => s.solar > 0);
    const line = (c, label, dash) => `<span><i class="swl" style="border-color:${c};${dash ? 'border-top-style:dashed' : ''}"></i>${esc(label)}</span>`;
    const hide = PlanView.hidden();
    const tog = (k, c, label, c2, label2) => `<button class="lt${hide.has(k) ? ' off' : ''}" data-hide="${k}" aria-pressed="${!hide.has(k)}" title="${esc(f.s(hide.has(k) ? 'show_series' : 'hide_series'))}"><i class="swl" style="border-color:${c}"></i>${esc(label)}${c2 ? `<i class="swl" style="border-color:${c2};margin-left:6px"></i>${esc(label2)}` : ''}</button>`;
    const legend = [
      tog('house', p.house, f.s('house')), hasDev ? tog('devices', p.devices, f.s('devices')) : '',
      hasSolar ? tog('solar', p.solar, f.s('solar')) : '', hasBat ? tog('battery', p.battery, f.s('bat_charge'), p.discharge, f.s('bat_discharge')) : '',
      tog('grid', p.ink, f.s('grid_series')),
      `<span class="sep"></span>`, line(p.ink2, f.s('measured_line')), line(p.ink2, f.s('expected_line'), true),
      slots.some(s => s.m && s.pk) ? `<span><i class="swl" style="border-color:${p.ink2};border-top-width:2px;width:9px;opacity:.7"></i>${esc(f.s('peak_lbl'))}</span>` : '',
    ].join('');
    const saving = d.battery && d.battery.cost != null && d.battery.cost_without != null ? d.battery.cost_without - d.battery.cost : null;
    const kpi = saving != null && saving > 0.005
      ? `<span class="kpi">${esc(f.s('saves_short', { h: Math.round((d.horizon_end - d.now) / 3600000) }))} <b>${esc(f.money(saving))}</b></span>` : '';
    return `<div class="hdr"><span class="title">${esc(this._config.title || f.s('plan_title'))}</span>
        <span class="sub">${esc(updated)} · <button class="lnk" id="tbl">${esc(f.s(this._table ? 'chart' : 'table'))}</button>${this._table ? '' : resNav(f, PlanView.res()) + zoomNav(f, this.hours) + panNav(f, tl)}</span></div>
      ${this._story(d, f, kpi)}
      ${this._table ? this._tableHtml(slots, d, f) : `<div class="legend">${legend}</div>${this._devChips(d, f, slots, hide)}
        <div class="wrap"><svg id="svg"></svg><div class="tip" id="tip"></div></div>`}`;
  }
  // the past per minute: fetched apart (too much for every refresh), the new quarters once a minute
  _fetchMinutes(d) {
    if (this._mmBusy || (this._mmT && Date.now() - this._mmT < 60000) || !this._hass) return;
    this._mmBusy = true;
    const have = Object.keys(this._minutes || {}).map(Number), since = have.length ? Math.max(...have) + 1 : 0;
    this._hass.callWS({ type: 'homeems/history_minutes', ...(d.entry_id ? { entry_id: d.entry_id } : {}), since })
      .then(rows => {
        const mm = Object.assign({}, this._minutes || {}), first = d.history && d.history.length ? d.history[0].s : 0;
        for (const r of rows || []) mm[r.s] = { mm: r.mm, mmd: r.mmd, mmn: r.mmn };
        for (const k of Object.keys(mm)) if (Number(k) < first) delete mm[k];
        this._minutes = mm; this._mmT = Date.now();
        if ((rows || []).length) this.rerender();
      })
      .catch(() => { this._mmT = Date.now(); })
      .finally(() => { this._mmBusy = false; });
  }
  // the devices in the plan, each to hide on its own (from the devices line, the tooltip and the schedule)
  _devChips(d, f, slots, hide) {
    const ids = new Set(); for (const s of [...(d.history || []), ...d.slots]) for (const [id, w] of Object.entries(s.loads || {})) if (w > 0) ids.add(id);
    const names = this._names(d), devs = [...ids].filter(id => names[id]);
    if (!devs.length) return '';
    return `<div class="legend devs">${devs.map(id => `<button class="lt${hide.has('dev:' + id) ? ' off' : ''}" data-hide="dev:${esc(id)}" aria-pressed="${!hide.has('dev:' + id)}"><i class="sw" style="background:${this.pal.devices}"></i>${esc(names[id])}</button>`).join('')}</div>`;
  }
  /** The plan in plain words: what happens when, and why. */
  _story(d, f, kpi) {
    const p = this.pal, fut = d.slots.filter(s => s.e > d.now), rows = [];
    const avg = run => { const v = run.ps.filter(x => x != null); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null; };
    // runs of the same action; pauses up to ``gap`` are taken in (a battery charging in loose quarters during the
    // night reads as one window, with how long and how much it really charges)
    const runs = (pick, gap = 15 * 60000, watt = null) => {
      const out = [];
      for (const s of fut) {
        const v = pick(s), last = out[out.length - 1];
        if (!v) continue;
        const ms = s.e - Math.max(s.s, d.now), kwh = watt ? Math.max(0, watt(s)) * ms / 3600000 / 1000 : 0;
        if (last && last.v === v && s.s - last.e < gap + 1000) { last.e = s.e; last.ps.push(s.ip); last.on += ms; last.kwh += kwh; }
        else out.push({ v, s: s.s, e: s.e, ps: [s.ip], on: ms, kwh });
      }
      // a short run only when it is going on now (else it is noise)
      return out.filter(r => r.on >= 30 * 60000 || r.s <= d.now);
    };
    const spread = r => r.on < r.e - Math.max(r.s, d.now) - 1000
      ? ' · ' + f.s('st_spread', { h: f.n1(r.on / 3600000), k: f.n1(r.kwh) }) : '';
    const all = fut.map(s => s.ip).filter(v => v != null).sort((a, b) => a - b);
    const level = v => { if (v == null || all.length < 4) return ''; const q = all.filter(x => x < v - 1e-9).length / all.length; return q < 0.33 ? f.s('cheap') : q > 0.67 ? f.s('expensive') : f.s('normal'); };
    const ct = v => v == null ? '' : f.cur === 'EUR' ? f._n0.format(v * 100) + ' ct' : f.price(v);
    if (d.battery) {
      for (const r of runs(s => ['charge_grid', 'charge_solar', 'discharge', 'export'].includes(s.action) ? s.action : null, 75 * 60000, s => Math.abs(s.bat || 0))) {
        const a = avg(r);
        const eps = fut.filter(s => s.s >= r.s && s.e <= r.e && s.ep != null).map(s => s.ep);
        const why = r.v === 'charge_solar' ? f.s('why_solar')
          : r.v === 'export' ? f.s('why_sell', { p: ct(eps.length ? eps.reduce((x, y) => x + y, 0) / eps.length : null) })
          : f.s('why_price', { l: level(a), p: ct(a) }) + spread(r);
        const out = ['discharge', 'export'].includes(r.v);
        rows.push({ t: r.s, icon: r.v === 'export' ? (f.cur === 'EUR' ? '€' : '$') : r.v === 'discharge' ? '↓' : r.v === 'charge_solar' ? '☀' : '↑', color: out ? p.discharge : r.v === 'charge_solar' ? p.solar : p.battery,
          text: f.s('st_' + r.v, { n: d.battery.name }), when: `${f.when(Math.max(r.s, d.now), d.now)}–${f.time(r.e)}`, why });
      }
    }
    for (const c of d.chargers) {
      for (const r of runs(s => ((s.loads || {})[c.id] || 0) > 0 ? 'on' : null, 75 * 60000, s => (s.loads || {})[c.id] || 0)) {
        const a = avg(r);
        rows.push({ t: r.s, icon: '⚡', color: p.devices, text: f.s('st_ev', { n: c.name }),
          when: `${f.when(Math.max(r.s, d.now), d.now)}–${f.time(r.e)}`, why: f.s('why_price', { l: level(a), p: ct(a) }) + spread(r) });
      }
    }
    for (const c of d.chargers) {
      const first = ((c.v2x && c.v2x.planned) || []).filter(x => x.e > d.now).reduce((a, x) => !a ? { ...x } : x.s - a.e < 1000 ? { ...a, e: x.e } : a, null);
      if (first) rows.push({ t: first.s, icon: '↓', color: p.devices, text: `${c.car || c.name} ${f.s('fl_giving')}`,
        when: `${f.when(Math.max(first.s, d.now), d.now)}–${f.time(first.e)}`, why: f.s('why_price', (a => ({ l: level(a), p: ct(a) }))((fut.find(s => s.s >= first.s) || {}).ip)) });
    }
    rows.sort((a, b) => a.t - b.t);
    const shown = rows.slice(0, 4);
    const html = shown.length ? shown.map(r => `<div class="st"><span class="ic" style="background:${r.color}26;color:${r.color}">${r.icon}</span>
        <span>${esc(r.text)} <span class="w">${esc(r.when)}</span> <span class="why">· ${esc(r.why)}</span></span></div>`).join('')
      : `<div class="st"><span class="ic" style="background:${p.battery}26;color:${p.battery}">=</span><span>${esc(f.s(d.battery ? 'st_none' : 'st_none_nobat'))}</span></div>`;
    return `<div class="story">${html}${kpi ? `<div class="st">${kpi}</div>` : ''}</div>`;
  }
  afterRender(d, f) {
    const btn = this.shadowRoot.getElementById('tbl');
    if (btn) btn.onclick = () => { this._table = !this._table; this.rerender(); };
    if (!this._table) { this._draw(d, f); this._wirePan(d, this.hours, () => this._draw(d, f)); wireView(this); }
  }
  _tableHtml(slots, d, f) {
    const rows = slots.map(s => `<tr><td>${esc(f.when(s.s, d.now))}${s.m ? `<span class="tag">${esc(f.s('measured_tag'))}</span>` : ''}</td>
      <td>${f.price(s.ip)}</td><td>${f.price(s.ep)}</td><td>${f.watt(s.house)}</td><td>${f.watt(sum(s.loads) - (s.giv || 0))}</td><td>${f.watt(s.solar)}</td>
      <td>${f.watt(s.bat)}</td><td>${s.action ? esc(f.s('a_' + s.action)) : ''}</td><td>${f.pct(s.soc)}</td><td>${f.watt(s.grid)}</td></tr>`).join('');
    return `<div style="max-height:460px;overflow:auto"><table><thead><tr><th>${esc(f.s('time'))}</th><th>${esc(f.s('import_price'))}</th>
      <th>${esc(f.s('export_price'))}</th><th>${esc(f.s('house'))}</th><th>${esc(f.s('devices'))}</th><th>${esc(f.s('solar'))}</th>
      <th>${esc(f.s('battery'))}</th><th></th><th>${esc(f.s('soc'))}</th><th>${esc(f.s('grid_flow'))}</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }
  _draw(d, f) {
    const svg = this.shadowRoot.getElementById('svg'), tip = this.shadowRoot.getElementById('tip');
    const res = PlanView.res(), agg = PlanView.agg(), med = agg === 'median' ? true : agg === 'auto' ? 'auto' : false, { x0, x1, slots: quarters } = timeline(d, this.hours, this._pan);
    const slots = pastSlots(quarters, res, this._minutes, med);
    if (res < 5 || med) this._fetchMinutes(d);
    if (!svg) return;
    const p = this.pal, W = Math.max(280, this.clientWidth - 32), narrow = W < 520;
    const hasBat = !!d.battery;
    const L = 46, R = 12, gap = 34, hP = narrow ? 100 : Math.round(clamp(W * 0.09, 130, 180)), hW = Math.round(clamp(W * 0.4, 200, 420)), hS = hasBat ? (narrow ? 52 : 60) : 0, axisH = 20;
    const top = 56, yP0 = top, yW0 = yP0 + hP + gap, yS0 = yW0 + hW + gap, H = (hasBat ? yS0 + hS : yW0 + hW) + axisH;
    const iw = W - L - R, X = t => L + (clamp(t, x0, x1) - x0) / (x1 - x0) * iw;
    const bottom = H - axisH + 2, parts = [];
    const hline = (y, c = p.grid) => `<line x1="${L}" x2="${W - R}" y1="${y}" y2="${y}" stroke="${c}" stroke-width="1" shape-rendering="crispEdges"/>`;
    const text = (x, y, s, anchor = 'end', c = p.ink2, extra = '') => `<text x="${x}" y="${y}" fill="${c}" font-size="11" text-anchor="${anchor}" ${extra}>${esc(s)}</text>`;
    const title = (y, s) => text(L, y, s, 'start', p.ink2, 'font-weight="600" letter-spacing=".02em"');

    // measured part: faint background so measurement and plan are told apart at a glance
    parts.push(`<rect x="${L}" y="${top - 18}" width="${X(d.now) - L}" height="${bottom - top + 18}" fill="${p.past}"/>`);
    this._regionLabels(parts, f, X, x0, d.now, 12, slots.some(s => s.m), p);

    // battery action bands across all panels: you see at once *when* the battery charges or discharges
    if (hasBat) {
      const bands = [];
      for (const s of slots) {
        const a = s.action === 'charge_solar' ? 'charge_sun' : s.action === 'charge_grid' ? 'charge' : ['discharge', 'export'].includes(s.action) ? s.action : null;
        const last = bands[bands.length - 1];
        if (!a) continue;
        if (last && last.a === a && Math.abs(last.e - s.s) < 1000) last.e = s.e;
        else bands.push({ a, s: s.s, e: s.e });
      }
      for (const b of bands) {
        const bx = X(b.s), bw = X(b.e) - bx;
        if (bw < 2) continue;
        const bc = b.a === 'charge_sun' ? p.solar : b.a === 'charge' ? p.battery : p.discharge;
        parts.push(`<rect x="${bx}" y="${top - 18}" width="${bw}" height="${bottom - top + 18}" fill="${bc}" fill-opacity="${this.dark ? 0.13 : 0.09}"/>`);
        // the word only where it fits in its own band, else just the sign
        const word = f.s('band_' + b.a), fits = bw > 24 + word.length * 6.2;
        if (bw > 14) parts.push(text(fits ? bx + 4 : bx + bw / 2, top - 6, ({ charge: '↑ ', charge_sun: '☀ ', discharge: '↓ ', export: f.cur === 'EUR' ? '€ ' : '$ ' })[b.a] + (fits ? word : ''), fits ? 'start' : 'middle', bc, 'font-weight="600"'));
      }
    }

    // ---- price panel (block prices: stepped)
    // a slot without a price (e.g. a gap in the history) keeps the previous price, so the line does not break
    const held = key => { let last = null, lastE = 0; return slots.map(s => {
      if (s[key] != null) { last = s[key]; lastE = s.e; return last; }
      return last != null && s.s - lastE < 2 * 3600000 ? last : null; }); };
    const ipv = held('ip'), epv = held('ep');
    // the scale: every price in the whole chart (history, plan and the prices ahead), not only what is in view, so
    // it stays the same while scrolling (as the power scale does)
    const whole = [...(d.history || []), ...(d.slots || []), ...(d.ahead || [])];
    const num = v => v != null && Number.isFinite(v);
    const ips = ipv.concat(whole.map(s => s.ip)).filter(num), eps = epv.concat(whole.map(s => s.ep)).filter(num);
    const eur = f.cur === 'EUR';
    // the scale follows the import price; the export price only joins when it is close (a fixed 0 would flatten everything)
    const iMin = Math.min(...ips), iMax = Math.max(...ips), eMin = Math.min(...eps), eMax = Math.max(...eps);
    const epIn = eps.length > 0 && eMin >= iMin - Math.max(0.03, (iMax - iMin) * 0.5);
    const prices = epIn ? ips.concat(eps) : ips.length ? ips : eps;
    const pMin = Math.min(...prices), pMax = Math.max(...prices), pad = Math.max(0.01, (pMax - pMin) * 0.12);
    // the axis follows the prices (not from 0), so the difference between cheap and expensive is visible
    const pLo = pMin >= 0 ? Math.max(0, pMin - pad) : pMin - pad, pHi = pMax + pad;
    const pt = niceTicks(pLo, pHi, 4).filter(v => v >= pLo - 1e-9 && v <= pHi + 1e-9);
    const YP = v => yP0 + hP - (v - pLo) / (pHi - pLo) * hP;
    // euros in cents, another currency as it is; on the axis every line has its own number, also between two cents
    const ctxt = (v, cents = f._n0) => eur ? cents.format(v * 100) : f._n3.format(v);
    const pTitle = f.s('price') + (eur ? ' (ct/kWh)' : ' (/kWh)'), ty = yP0 - 28;
    parts.push(title(ty, pTitle));
    { // the price legend sits next to the panel title, away from the power lines
      let lx = L + pTitle.length * 6.6 + 18;
      const ramp = PRICE_RAMP[this.dark ? 'dark' : 'light'];
      parts.push(`<defs><linearGradient id="pg"><stop offset="0" stop-color="${ramp[0]}"/><stop offset=".5" stop-color="${ramp[2]}"/><stop offset="1" stop-color="${ramp[4]}"/></linearGradient></defs>`);
      const epLbl = f.s('export_price') + (epIn || !eps.length ? '' : `: ${ctxt(eMin)}${eMax - eMin > 0.005 ? '–' + ctxt(eMax) : ''}${eur ? ' ct' : ''} (${f.s('off_scale')})`);
      const keys = [[f.s('import_price'), 'url(#pg)', ''], [epLbl, p.ink2, '5 3']];
      if (slots.some(s => s.pf)) keys.splice(1, 0, [f.s('price_predicted'), p.ink, '2 4']);
      for (const [lbl, c, dash] of keys) {
        parts.push(dash ? `<line x1="${lx}" x2="${lx + 16}" y1="${ty - 4}" y2="${ty - 4}" stroke="${c}" stroke-width="2" stroke-dasharray="${dash}" stroke-linecap="round"/>`
          : `<rect x="${lx}" y="${ty - 5.5}" width="16" height="3" rx="1.5" fill="${c}"/>`);
        parts.push(text(lx + 21, ty, lbl, 'start'));
        lx += 21 + lbl.length * 6.2 + 16;
      }
    }
    for (const v of pt) { parts.push(hline(YP(v), v === 0 ? p.axis : p.grid)); parts.push(text(L - 6, YP(v) + 4, ctxt(v, f._n1))); }
    if (epIn) {
      let dd = '';
      slots.forEach((s, i) => { if (epv[i] != null) dd += `${dd ? 'L' : 'M'}${X(s.s).toFixed(1)},${YP(epv[i]).toFixed(1)}L${X(s.e).toFixed(1)},${YP(epv[i]).toFixed(1)}`; });
      parts.push(`<path d="${dd}" fill="none" stroke="${p.ink2}" stroke-width="1.5" stroke-dasharray="5 3"/>`);
    }
    { // import price: stepped line coloured by price level (same green -> red scale as the schedule)
      const ramp = PRICE_RAMP[this.dark ? 'dark' : 'light'], lvl = priceLevel(allPrices(d));
      let prev = null;
      slots.forEach((s, i) => {
        const v = ipv[i];
        if (v == null) { prev = null; return; }
        const y = YP(v), xs = X(s.s).toFixed(1);
        // join from where the previous block ended, so small gaps between slots do not show as holes
        const start = prev != null ? `M${prev.x.toFixed(1)},${prev.y.toFixed(1)}L${xs},${prev.y.toFixed(1)}L${xs},${y.toFixed(1)}` : `M${xs},${y.toFixed(1)}`;
        // a predicted price (no known price yet): dotted, a little lighter
        parts.push(`<path d="${start}L${X(s.e).toFixed(1)},${y.toFixed(1)}" fill="none" stroke="${ramp[lvl(v)]}" stroke-width="${s.pf ? 2.5 : 3}" stroke-linecap="round" stroke-linejoin="round"${s.pf ? ' stroke-dasharray="1 5" opacity=".85"' : ''}/>`);
        prev = { x: X(s.e), y };
      });
    }
    // lowest and highest upcoming price, labelled
    const fut = slots.filter(s => !s.m && !s.pf && s.e > d.now && s.ip != null);
    if (fut.length > 3) {
      const lo = fut.reduce((a, b) => (b.ip < a.ip ? b : a)), hi = fut.reduce((a, b) => (b.ip > a.ip ? b : a));
      for (const [s, key, dy] of [[lo, 'lowest', 14], [hi, 'highest', -7]]) {
        const cx = (X(s.s) + X(s.e)) / 2, cy = YP(s.ip);
        const lbl = f.s(key, { p: eur ? f._n0.format(s.ip * 100) + ' ct' : f.price(s.ip), t: f.time(s.s) });
        const anchor = cx > W - R - 90 ? 'end' : cx < L + 90 ? 'start' : 'middle';
        parts.push(`<circle cx="${cx}" cy="${cy}" r="3.5" fill="${p.ink}" stroke="var(--card-background-color,#fff)" stroke-width="2"/>`);
        parts.push(text(cx, clamp(cy + dy, yP0 + 10, yP0 + hP + 12), lbl, anchor, p.ink, 'font-weight="500" paint-order="stroke" stroke="var(--card-background-color,#fff)" stroke-width="3"'));
      }
    }

    // ---- power panel: one line per flow
    // display values: lightly smoothed (1-2-1), the tooltip keeps the exact numbers
    const smooth = (vals, passes = 1) => {
      let v = vals.slice();
      for (let k = 0; k < passes; k++) {
        v = v.map((x, i) => {
          if (x == null) return null;
          if (slots[i] && slots[i]._f) return x; // measured in 5-minute parts: shown as it was
          const a = v[i - 1] ?? x, b = v[i + 1] ?? x;
          return (a + 2 * x + b) / 4;
        });
      }
      return v;
    };
    const quiet = vals => vals.map((v, i) => // no line along the axis while the battery rests
      v != null && Math.abs(v) < 1 && Math.abs(vals[i - 1] ?? 0) < 1 && Math.abs(vals[i + 1] ?? 0) < 1 ? null : v);
    const bat = slots.map(s => s.bat);
    const fillB = this.dark ? 0.28 : 0.22, hide = PlanView.hidden();
    const hidDev = [...hide].filter(k => k.startsWith('dev:')).map(k => k.slice(4));
    const devW = s => hidDev.length ? Object.entries(s.loads || {}).filter(([id]) => !hidDev.includes(id)).reduce((a, [, w]) => a + (w || 0), 0) : (s.dev ?? sum(s.loads) - (s.giv || 0)) || 0; // below zero: a car gives (the parts of a quarter have that in them)
    const series = [
      { key: 'house', color: p.house, w: 2.5, vals: smooth(slots.map(s => s.house), 2) },
      { key: 'devices', color: p.devices, w: 2, vals: smooth(slots.map(devW)), show: slots.some(s => (s.dev ?? sum(s.loads)) > 0 || s.giv) },
      { key: 'solar', color: p.solar, w: 2, fill: 0.12, vals: smooth(slots.map(s => s.solar)), show: slots.some(s => s.solar > 0) },
      { key: 'charge', color: p.battery, w: 2.5, fill: fillB, vals: quiet(smooth(bat.map(v => v == null ? null : Math.max(0, v)))), show: hasBat },
      { key: 'discharge', color: p.discharge, w: 2.5, fill: fillB, vals: quiet(smooth(bat.map(v => v == null ? null : Math.min(0, v)))), show: hasBat },
      { key: 'grid', color: p.ink, w: 2.5, vals: smooth(slots.map(s => s.grid)) },
    ].filter(sr => sr.show !== false && !hide.has(['charge', 'discharge'].includes(sr.key) ? 'battery' : sr.key));
    // the scale covers all data of the chart (measured and planned, also what is scrolled away), so it stays the
    // same while scrolling; what is drawn now is added in case it peaks higher (measured per 5 minutes)
    const pick = { house: s => s.house, devices: devW, solar: s => s.solar, charge: s => s.bat > 0 ? s.bat : 0,
      discharge: s => s.bat < 0 ? s.bat : 0, grid: s => s.grid };
    const every = [...(d.history || []), ...d.slots, ...(d.ahead || [])];
    const allW = series.flatMap(sr => sr.vals.concat(every.map(pick[sr.key]))).filter(v => v != null && Number.isFinite(v)).map(v => v / 1000);
    const wt = niceTicks(Math.min(0, ...allW), Math.max(0.5, ...allW), 4);
    const YW = kw => yW0 + hW - (kw - wt[0]) / (wt[wt.length - 1] - wt[0]) * hW;
    parts.push(title(yW0 - 12, f.s('power') + ' (kW)'));
    for (const v of wt) { parts.push(hline(YW(v), v === 0 ? p.axis : p.grid)); parts.push(text(L - 6, YW(v) + 4, f._n1.format(v))); }
    const DASH = '7 4';
    const segs = vals => { // polyline through the middle of each quarter; a gap breaks the line
      // measured and expected become separate pieces (sharing the joining point), so the expected part can be dashed
      // planned quarters that already passed but are not measured yet are left out, and the change from measured
      // to expected is put exactly at "now": solid up to the now line, dashed after it
      const out = []; let cur = [], m = null;
      const xNow = X(d.now), hasMeasured = slots.some(s => s.m);
      slots.forEach((s, i) => {
        const v = vals[i];
        if (hasMeasured && !s.m && (s.s + s.e) / 2 <= d.now) return;
        if (v == null) { if (cur.length) out.push({ pts: cur, m }); cur = []; return; }
        const pt = [(X(s.s) + X(s.e)) / 2, YW(v / 1000)];
        if (cur.length && m !== !!s.m) {
          const last = cur[cur.length - 1];
          if (m && last[0] < xNow && xNow < pt[0]) {
            const k = (xNow - last[0]) / (pt[0] - last[0]), mid = [xNow, last[1] + (pt[1] - last[1]) * k];
            cur.push(mid); out.push({ pts: cur, m }); cur = [mid];
          } else { out.push({ pts: cur, m }); cur = [last]; }
        }
        m = !!s.m; cur.push(pt);
      });
      if (cur.length) out.push({ pts: cur, m });
      return out;
    };
    const pathOf = pts => { // monotone cubic (Fritsch-Carlson): smooth, without overshoot
      const n = pts.length, P = q => `${q[0].toFixed(1)},${q[1].toFixed(1)}`;
      if (n < 3) return pts.map((q, i) => `${i ? 'L' : 'M'}${P(q)}`).join('');
      const dx = [], m = [], t = [];
      for (let i = 0; i < n - 1; i++) { dx[i] = pts[i + 1][0] - pts[i][0] || 1e-6; m[i] = (pts[i + 1][1] - pts[i][1]) / dx[i]; }
      t[0] = m[0]; t[n - 1] = m[n - 2];
      for (let i = 1; i < n - 1; i++) {
        t[i] = m[i - 1] * m[i] <= 0 ? 0 : 3 * (dx[i - 1] + dx[i]) / ((2 * dx[i] + dx[i - 1]) / m[i - 1] + (dx[i] + 2 * dx[i - 1]) / m[i]);
      }
      let out = `M${P(pts[0])}`;
      for (let i = 0; i < n - 1; i++) {
        const h = dx[i] / 3;
        out += `C${P([pts[i][0] + h, pts[i][1] + t[i] * h])} ${P([pts[i + 1][0] - h, pts[i + 1][1] - t[i + 1] * h])} ${P(pts[i + 1])}`;
      }
      return out;
    };
    for (const sr of series) {
      for (const { pts, m } of segs(sr.vals)) {
        if (sr.fill) parts.push(`<path d="${pathOf(pts)}L${pts[pts.length - 1][0].toFixed(1)},${YW(0)}L${pts[0][0].toFixed(1)},${YW(0)}Z" fill="${sr.color}" fill-opacity="${m ? sr.fill : sr.fill * 0.7}"/>`);
        parts.push(`<path d="${pathOf(pts)}" fill="none" stroke="${sr.color}" stroke-width="${sr.w}" ${m ? '' : `stroke-dasharray="${DASH}"`} stroke-linejoin="round" stroke-linecap="${m ? 'round' : 'butt'}"/>`);
      }
    }
    // grid peaks: the highest (and lowest) minute of a measured quarter, where it went beyond the line
    for (const s of quarters) {
      if (!s.m || !s.pk || s.e <= x0 || s.s >= x1) continue;
      const parts5 = slots.filter(q => q._f && q.s >= s.s && q.e <= s.e).map(q => q.grid);
      const hi = Math.max(s.grid, ...parts5), lo = Math.min(s.grid, ...parts5);
      if (s.pk[1] > hi + PEAK_MIN_W) parts.push(peakCap(X(s.s), X(s.e), YW(s.pk[1] / 1000), p.ink));
      if (s.pk[2] < lo - PEAK_MIN_W) parts.push(peakCap(X(s.s), X(s.e), YW(s.pk[2] / 1000), p.ink));
    }

    // ---- battery charge panel
    if (hasBat) {
      const YS = v => yS0 + hS - v / 100 * hS;
      parts.push(title(yS0 - 12, f.s('soc') + ' (%)'));
      for (const v of [0, 50, 100]) { parts.push(hline(YS(v))); parts.push(text(L - 6, YS(v) + 4, String(v))); }
      if (d.battery.min_soc > 0) { parts.push(`<line x1="${L}" x2="${W - R}" y1="${YS(d.battery.min_soc)}" y2="${YS(d.battery.min_soc)}" stroke="${p.axis}" stroke-dasharray="3 3"/>`); parts.push(text(W - R, YS(d.battery.min_soc) - 3, f.s('min'), 'end')); }
      const pp = [];
      for (const s of slots) {
        if (s.soc == null || (!s.m && s.e <= d.now && slots.some(q => q.m))) continue; // past planned quarters: not measured, leave out
        if (!s.m && d.battery.soc != null && !pp.some(q => q.now)) pp.push({ x: X(d.now), y: YS(d.battery.soc), now: true });
        pp.push({ x: X(s.e), y: YS(s.soc) });
      }
      if (pp.length > 1) {
        const dd = pp.map((q, i) => `${i ? 'L' : 'M'}${q.x.toFixed(1)},${q.y.toFixed(1)}`).join('');
        parts.push(`<path d="${dd}L${pp[pp.length - 1].x.toFixed(1)},${YS(0)}L${pp[0].x.toFixed(1)},${YS(0)}Z" fill="${p.battery}" fill-opacity="${this.dark ? 0.22 : 0.16}"/>`);
        const k = pp.findIndex(q => q.now);
        const line = (qs, dash) => qs.length > 1 ? parts.push(`<path d="${qs.map((q, i) => `${i ? 'L' : 'M'}${q.x.toFixed(1)},${q.y.toFixed(1)}`).join('')}" fill="none" stroke="${p.battery}" stroke-width="2" stroke-linejoin="round" ${dash ? `stroke-dasharray="${DASH}"` : ''}/>`) : 0;
        if (k < 0) line(pp, !slots.some(s => s.m));
        else { line(pp.slice(0, k + 1), false); line(pp.slice(k), true); }
      }
      if (d.battery.soc != null) {
        parts.push(`<circle cx="${X(d.now)}" cy="${YS(d.battery.soc)}" r="4" fill="${p.battery}" stroke="var(--card-background-color,#fff)" stroke-width="2"/>`);
        parts.push(text(X(d.now) + 7, YS(d.battery.soc) - 6, f.pct(d.battery.soc), 'start', p.ink, 'font-weight="600" paint-order="stroke" stroke="var(--card-background-color,#fff)" stroke-width="3"'));
      }
    }

    this._axis(parts, f, X, x0, x1, d.now, top - 18, bottom, H - axisH + 15, L, W - R, p);
    parts.push(`<line id="cross" x1="0" x2="0" y1="${top}" y2="${bottom}" stroke="${p.ink2}" stroke-width="1" stroke-dasharray="3 3" visibility="hidden"/>`);
    parts.push(`<g id="dots"></g>`);
    parts.push(`<rect id="hit" x="${L}" y="${top}" width="${iw}" height="${bottom - top}" fill="transparent"/>`);
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    svg.setAttribute('height', H);
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', f.s('plan_title'));
    svg.innerHTML = parts.join('');

    // ---- hover: crosshair, a dot on each line and a tooltip for the quarter under the pointer
    const hit = svg.querySelector('#hit'), cross = svg.querySelector('#cross'), dots = svg.querySelector('#dots'), names = this._names(d);
    hit.addEventListener('mousemove', ev => {
      const r = svg.getBoundingClientRect(), mx = (ev.clientX - r.left) * W / r.width;
      const t = x0 + (mx - L) / iw * (x1 - x0), i = slots.findIndex(q => q.s <= t && t < q.e), s = slots[i];
      if (!s) { tip.style.display = 'none'; cross.setAttribute('visibility', 'hidden'); dots.innerHTML = ''; return; }
      const cx = (X(s.s) + X(s.e)) / 2;
      cross.setAttribute('x1', cx); cross.setAttribute('x2', cx); cross.setAttribute('visibility', 'visible');
      dots.innerHTML = series.filter(sr => sr.vals[i] != null).map(sr => `<circle cx="${cx}" cy="${YW(sr.vals[i] / 1000)}" r="3.5" fill="${sr.color}" stroke="var(--card-background-color,#fff)" stroke-width="1.5"/>`).join('');
      const row = (k, v, c) => `<div class="row"><span class="k">${c ? `<i class="sw" style="background:${c}"></i>` : ''}${esc(k)}</span><b>${esc(v)}</b></div>`;
      const loads = hide.has('devices') ? '' : Object.entries(s.loads || {}).filter(([id]) => !hidDev.includes(id)).map(([id, w]) => row(names[id] || id, f.watt(w), p.devices)).join('') + (s.giv ? row(f.s('from_car'), f.watt(s.giv), p.devices) : '');
      const g = s.grid == null || hide.has('grid') ? '' : row(f.s('grid_flow') + ' · ' + f.s(s.grid >= 0 ? 'importing' : 'exporting'), f.watt(Math.abs(s.grid)), p.ink);
      tip.innerHTML = `<div><b>${esc(f.when(s.s, d.now))}–${esc(f.time(s.e))}</b><span class="tag">${esc(f.s(s.m ? 'measured_tag' : 'planned'))}</span></div>
        ${s.ip != null ? row(f.s('import_price'), s.pf ? f.s('price_pred_v', { v: f.price(s.ip) }) : f.price(s.ip)) : ''}${s.ep != null ? row(f.s('export_price'), f.price(s.ep)) : ''}
        ${hide.has('house') ? '' : row(f.s('house'), f.watt(s.house), p.house)}${loads}
        ${s.solar && !hide.has('solar') ? row(f.s('solar'), f.watt(s.solar), p.solar) : ''}
        ${s.bat != null && !hide.has('battery') ? row(f.s('battery') + (s.action && !['idle', 'hold'].includes(s.action) ? ' · ' + f.s('a_' + s.action) : ''), f.watt(s.bat), p.battery) : ''}
        ${g}${s.soc != null ? row(f.s('soc'), f.pct(s.soc)) : ''}`;
      tip.style.display = 'block';
      const px = cx * r.width / W, tw = tip.offsetWidth;
      tip.style.left = (px + 14 + tw > r.width ? px - tw - 14 : px + 14) + 'px';
      tip.style.top = '24px';
    });
    hit.addEventListener('pointerenter', () => this.hover(true));
    hit.addEventListener('pointerleave', () => { tip.style.display = 'none'; cross.setAttribute('visibility', 'hidden'); dots.innerHTML = ''; this.hover(false); });
  }
  _names(d) {
    const out = {};
    for (const x of [...d.chargers, ...d.appliances, ...(d.loads || [])]) out[x.id] = x.name;
    return out;
  }
  getCardSize() { return 8; }
}

/* ======================================================================= schedule card (rows per device) */
class HomeEMSScheduleCard extends viewMixin(HomeEMSBase) {
  get slow() { return true; } // a chart: live values alone redraw it less often
  static getStubConfig() { return { hours: 24 }; }
  get css() { return `.wrap{position:relative} svg{display:block;width:100%}` + PLANVIEW_CSS; }
  body(d, f) {
    const p = this.pal, ramp = PRICE_RAMP[this.dark ? 'dark' : 'light'];
    const hasLoads = (d.loads || []).some(l => l.thermal && !l.daily);
    return `<div class="hdr"><span class="title">${esc(this._config.title || f.s('schedule_title'))}</span>
      <span class="sub">${d.created ? esc(f.s('updated', { t: f.time(d.created) })) : ''}${zoomNav(f, this.hours)}${panNav(f, timeline(d, this.hours, this._pan))}</span></div>
      <div class="legend"><span>${esc(f.s('price'))}: ${ramp.map(c => `<i class="sw" style="background:${c};border-radius:1px"></i>`).join('')} ${esc(f.s('cheap_exp'))}</span>
        ${d.battery ? `<span><i class="sw" style="background:${p.battery}"></i>${esc(f.s('a_charge_grid'))}</span>
        <span><i class="sw" style="background:${p.solar}"></i>${esc(f.s('a_charge_solar'))}</span>
        <span><i class="sw" style="background:${p.discharge}"></i>${esc(f.s('a_discharge'))}</span>` : ''}
        <span><i class="sw" style="background:${p.devices}"></i>${esc(hasLoads ? f.s('on_lbl') + ' / ' + f.s('extra') : f.s('devices'))}</span>
        ${hasLoads ? `<span><i class="sw" style="background:${p.devices};opacity:.35"></i>${esc(f.s('eco'))}</span>` : ''}</div>
      <div class="wrap"><svg id="svg"></svg><div class="tip" id="tip"></div></div>`;
  }
  afterRender(d, f) {
    this._draw(d, f);
    this._wirePan(d, this.hours, () => this._draw(d, f));
    wireView(this);
  }
  _draw(d, f) {
    const svg = this.shadowRoot.getElementById('svg'), tip = this.shadowRoot.getElementById('tip');
    const { x0, x1, slots } = timeline(d, this.hours, this._pan);
    if (!svg) return;
    const hide = PlanView.hidden(), shown = id => !hide.has('dev:' + id);
    const p = this.pal, ramp = PRICE_RAMP[this.dark ? 'dark' : 'light'];
    const W = Math.max(280, this.clientWidth - 32), labelW = Math.min(130, W * 0.28), R = 8, iw = W - labelW - R;
    const X = t => labelW + (clamp(t, x0, x1) - x0) / (x1 - x0) * iw;
    const rows = [], items = [], rowH = 32, barH = 18, top = 18;
    const bar = (x, w, y, color, op = 1) => `<rect x="${x.toFixed(1)}" y="${y + (rowH - barH) / 2}" width="${Math.max(2, w).toFixed(1)}" height="${barH}" rx="4" fill="${color}" fill-opacity="${op}"/>`;
    const span = (r, extra = '') => `${esc(f.when(r.s, d.now))}–${esc(f.time(r.e))}${extra}`;
    const runsOf = (pick) => { // merge consecutive quarters with the same value
      const runs = [];
      for (const s of slots) {
        const v = pick(s); const last = runs[runs.length - 1];
        if (v == null) continue;
        if (last && last.v === v && Math.abs(last.e - s.s) < 1000) { last.e = s.e; last.n += 1; last.w += (s.bat || 0); last.m = last.m && !!s.m; }
        else runs.push({ v, s: s.s, e: s.e, n: 1, w: s.bat || 0, m: !!s.m });
      }
      return runs;
    };
    // price strip (coloured against all known prices: the same while scrolling)
    const q = priceLevel(allPrices(d));
    rows.push({ label: f.s('price'), draw: y => slots.filter(s => s.ip != null).map(s => {
      const x = X(s.s), w = Math.max(1, X(s.e) - x);
      items.push({ x, w, y, html: `<b>${span(s)}</b><br>${esc(f.s('import_price'))}: ${esc(f.price(s.ip))}` });
      return `<rect x="${x.toFixed(1)}" y="${y + (rowH - barH) / 2}" width="${(w + 0.3).toFixed(1)}" height="${barH}" fill="${ramp[q(s.ip)]}"/>`;
    }).join('') });
    if (d.battery && !hide.has('battery')) {
      const runs = runsOf(s => s.action && !['idle', 'hold'].includes(s.action) ? s.action : null);
      rows.push({ label: d.battery.name, draw: y => runs.map(r => {
        const x = X(r.s), w = X(r.e) - x - 2;
        const icon = r.v === 'charge_grid' ? '↑' : r.v === 'charge_solar' ? '☀' : r.v === 'export' ? (f.cur === 'EUR' ? '€' : '$') : '↓';
        items.push({ x, w, y, html: `<b>${esc(d.battery.name)}: ${esc(f.s('a_' + r.v))}</b>${r.m ? `<span class="tag">${esc(f.s('measured_tag'))}</span>` : ''}<br>${span(r, ' · ' + f.watt(r.w / r.n))}` });
        return bar(x, w, y, ['discharge', 'export'].includes(r.v) ? p.discharge : r.v === 'charge_solar' ? p.solar : p.battery)
          + (w > 18 ? `<text x="${x + w / 2}" y="${y + rowH / 2 + 4}" font-size="11" text-anchor="middle" fill="${['discharge', 'export'].includes(r.v) ? '#fff' : p.ink}">${icon}</text>` : '');
      }).join('') });
    }
    for (const c of d.chargers.filter(x => shown(x.id))) {
      const runs = runsOf(s => ((s.loads || {})[c.id] || 0) > 0 ? 'on' : null);
      rows.push({ label: c.name, draw: y => runs.map(r => {
        const x = X(r.s), w = X(r.e) - x - 2;
        items.push({ x, w, y, html: `<b>${esc(c.name)}</b>${r.m ? `<span class="tag">${esc(f.s('measured_tag'))}</span>` : ''}<br>${span(r)}` });
        return bar(x, w, y, p.devices);
      }).join('') + this._marker(X, x0, x1, c.departure, y, rowH, f.s('departure'), p) });
    }
    for (const l of (d.loads || []).filter(x => shown(x.id))) {
      const runs = runsOf(s => s.m ? (((s.loads || {})[l.id] || 0) > 0 ? 'on' : null)
        : (s.lv && ['boost', 'eco', 'on', 'surplus'].includes(s.lv[l.id]) ? s.lv[l.id] : null));
      rows.push({ label: l.name, draw: y => runs.map(r => {
        const x = X(r.s), w = X(r.e) - x - 2;
        const lbl = r.v === 'eco' ? f.s('eco') : r.v === 'boost' ? f.s('extra') : r.v === 'surplus' ? f.s('solar') : f.s('on_lbl');
        items.push({ x, w, y, html: `<b>${esc(l.name)}: ${esc(lbl)}</b>${r.m ? `<span class="tag">${esc(f.s('measured_tag'))}</span>` : ''}<br>${span(r)}` });
        return bar(x, w, y, p.devices, r.v === 'eco' ? 0.35 : 1);
      }).join('') + (l.daily ? this._marker(X, x0, x1, l.period_end, y, rowH, f.s('ready_by'), p) : '') });
    }
    for (const a of d.appliances.filter(x => shown(x.id))) {
      const start = a.status === 'running' && a.started ? a.started : a.planned_start;
      const past = runsOf(s => s.m && ((s.loads || {})[a.id] || 0) > 0 ? 'on' : null);
      rows.push({ label: a.name, draw: y => {
        let out = past.map(r => { const x = X(r.s), w = X(r.e) - x - 2; items.push({ x, w, y, html: `<b>${esc(a.name)}</b><span class="tag">${esc(f.s('measured_tag'))}</span><br>${span(r)}` }); return bar(x, w, y, p.devices); }).join('');
        if (start && ['waiting', 'starting', 'running'].includes(a.status)) {
          const e = start + a.duration_s * 1000, x = X(start), w = X(e) - x - 2;
          items.push({ x, w, y, html: `<b>${esc(a.name)}: ${esc(f.s('s_' + a.status))}</b><br>${esc(f.when(start, d.now))}–${esc(f.time(e))} · ${esc(f.n1(a.energy_kwh))} kWh`
            + (a.planned_cost != null ? `<br>${esc(f.s('cost_planned', { v: f.money(a.planned_cost) }))}${a.cost_if_now != null ? ', ' + esc(f.s('cost_now', { v: f.money(a.cost_if_now) })) : ''}` : '') });
          out += bar(x, w, y, p.devices);
        }
        return out + this._marker(X, x0, x1, a.finish_by, y, rowH, f.s('ready_by'), p);
      } });
    }
    const axisH = 20, bodyH = rows.length * rowH, H = top + bodyH + axisH;
    const parts = [`<rect x="${labelW}" y="${top - 4}" width="${X(d.now) - labelW}" height="${bodyH + 4}" fill="${p.past}"/>`];
    this._regionLabels(parts, f, X, x0, d.now, 11, true, p); // no "measurements appear here" note in this compact chart
    rows.forEach((r, i) => {
      const y = top + i * rowH;
      parts.push(`<text x="0" y="${y + rowH / 2 + 4}" font-size="12" fill="${p.ink}">${esc(r.label.length > 18 ? r.label.slice(0, 17) + '…' : r.label)}</text>`);
      parts.push(`<line x1="${labelW}" x2="${W - R}" y1="${y + rowH - 0.5}" y2="${y + rowH - 0.5}" stroke="${p.grid}" stroke-width="1"/>`);
      parts.push(r.draw(y));
    });
    this._axis(parts, f, X, x0, x1, d.now, top, top + bodyH, H - 4, labelW, W - R, p);
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    svg.setAttribute('height', H);
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', f.s('schedule_title'));
    svg.innerHTML = parts.join('');
    this._tipState = { W, H, items, rowH };
    if (svg._tipWired) return; // the listeners stay on the svg; each drawing leaves what they need in _tipState
    svg._tipWired = true;
    svg.addEventListener('mousemove', ev => {
      const { W, H, items, rowH } = this._tipState;
      const r = svg.getBoundingClientRect(), mx = (ev.clientX - r.left) * W / r.width, my = (ev.clientY - r.top) * H / r.height;
      const it = items.find(o => mx >= o.x - 3 && mx <= o.x + o.w + 3 && my >= o.y && my <= o.y + rowH);
      if (!it) { tip.style.display = 'none'; return; }
      tip.innerHTML = it.html; tip.style.display = 'block';
      const px = mx * r.width / W, tw = tip.offsetWidth;
      tip.style.left = (px + 14 + tw > r.width ? px - tw - 14 : px + 14) + 'px';
      tip.style.top = ((it.y + rowH) * r.height / H) + 'px';
    });
    svg.addEventListener('pointerenter', () => this.hover(true));
    svg.addEventListener('pointerleave', () => { tip.style.display = 'none'; this.hover(false); });
  }
  _marker(X, x0, x1, t, y, rowH, label, p) {
    if (!t || t < x0 || t > x1) return '';
    const x = X(t);
    return `<line x1="${x}" x2="${x}" y1="${y + 4}" y2="${y + rowH - 4}" stroke="${p.ink}" stroke-width="2" stroke-linecap="round"/>`
      + `<text x="${x - 4}" y="${y + 12}" font-size="10" text-anchor="end" fill="${p.ink2}">${esc(label)}</text>`;
  }
  getCardSize() { return 4; }
}

/* ======================================================================= devices card (controls) */
class HomeEMSDevicesCard extends HomeEMSBase {
  static getStubConfig() { return {}; }
  get css() {
    return `
    .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:12px}
    .dv{border:1px solid var(--divider-color,rgba(0,0,0,.1));border-radius:14px;padding:14px;display:flex;flex-direction:column;gap:10px}
    .top{display:flex;align-items:center;gap:10px}
    .dic{width:32px;height:32px;border-radius:10px;display:inline-flex;align-items:center;justify-content:center;flex:none;color:var(--c);background:color-mix(in srgb,var(--c) 16%,transparent)}
    .top .n{font-weight:500;font-size:1.02em;color:var(--primary-text-color);flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .top .k{font-size:.74em;color:var(--secondary-text-color);text-transform:uppercase;letter-spacing:.05em}
    .why{font-size:.88em;line-height:1.45;color:var(--secondary-text-color)} .sunlow{display:block;color:var(--warning-color,#ff9f0a);font-weight:500;margin-top:2px}
    .big{display:flex;align-items:baseline;gap:10px;color:var(--primary-text-color)}
    .big .v{font-size:1.6em;font-weight:500} .big .s{font-size:.85em;color:var(--secondary-text-color)}
    .seg{display:flex;flex-wrap:wrap;gap:4px;background:var(--secondary-background-color,rgba(127,127,127,.1));padding:3px;border-radius:10px}
    .seg button{flex:1 1 auto;border:none;background:none;color:var(--primary-text-color);font:inherit;font-size:.8em;padding:6px 8px;border-radius:8px;cursor:pointer;white-space:nowrap}
    .seg button.on{background:var(--card-background-color,#fff);box-shadow:0 1px 3px rgba(0,0,0,.18);font-weight:500}
    .seg button:hover:not(.on){background:rgba(127,127,127,.12)}
    .row{display:flex;align-items:center;justify-content:space-between;gap:10px;font-size:.88em;color:var(--primary-text-color)}
    .row .l{color:var(--secondary-text-color)}
    .step{display:inline-flex;align-items:center;gap:2px;border:1px solid var(--divider-color,rgba(0,0,0,.12));border-radius:10px;overflow:hidden}
    .step button{border:none;background:none;color:var(--primary-text-color);width:32px;height:30px;font-size:1.1em;cursor:pointer}
    .step button:hover{background:rgba(127,127,127,.12)}
    .step span{min-width:64px;text-align:center;font-weight:500}
    .tg{position:relative;width:40px;height:22px;border-radius:11px;background:var(--divider-color,rgba(127,127,127,.35));border:none;cursor:pointer;flex:none;transition:background .15s}
    .tg::after{content:'';position:absolute;top:3px;left:3px;width:16px;height:16px;border-radius:50%;background:#fff;transition:left .15s;box-shadow:0 1px 2px rgba(0,0,0,.3)}
    .tg.on{background:var(--primary-color)} .tg.on::after{left:21px}
    .btns{display:flex;gap:8px;flex-wrap:wrap}
    .btn{border:1px solid var(--divider-color,rgba(0,0,0,.15));background:none;color:var(--primary-text-color);font:inherit;font-size:.85em;padding:7px 14px;border-radius:10px;cursor:pointer}
    .btn.pri{background:var(--primary-color);border-color:var(--primary-color);color:var(--text-primary-color,#fff)}
    .btn:hover{filter:brightness(1.05)}
    select.pk{font:inherit;font-size:.9em;color:var(--primary-text-color);background:var(--secondary-background-color,rgba(127,127,127,.1));border:none;border-radius:8px;padding:6px 8px;max-width:210px}
    input[type=time],input[type=datetime-local]{font:inherit;font-size:.9em;color:var(--primary-text-color);background:var(--secondary-background-color,rgba(127,127,127,.1));
      border:1px solid var(--divider-color,rgba(0,0,0,.12));border-radius:8px;padding:4px 8px;color-scheme:light dark}
    .empty{color:var(--secondary-text-color);font-size:.9em;padding:8px 0}`;
  }
  body(d, f) {
    const p = this.pal, tiles = [];
    const ent = id => (d.entities || {})[id] || {};
    if (d.battery) {
      const b = d.battery, e = ent(b.id);
      tiles.push(`<div class="dv"><div class="top"><span class="dic" style="--c:${p.battery}">${lineIcon('battery', 19)}</span><span class="n">${esc(b.name)}</span><span class="k">${esc(f.s('battery'))}</span></div>
        <div class="big"><span class="v">${esc(f.pct(b.soc))}</span><span class="s">${b.power_w ? esc(f.watt(b.power_w)) : ''}</span></div>
        ${this._bar(b.soc, null, p.battery)}
        <div class="why">${esc(f.s('r_' + (b.reason || 'no_plan')))}</div>
        ${e.battery_mode ? this._seg(BATTERY_MODES.map(m => [m, f.s('m_' + m)]), b.mode, `select|${e.battery_mode}`) : ''}
        ${this._fold('bat-' + b.id, f.s('fold_settings'), this._tradeRows(b, e, f))}</div>`);
    }
    for (const c of d.chargers) {
      const e = ent(c.id);
      const dep = !!c.departure;
      const depVal = c.departure_time || (dep ? f.hm(c.departure) : '');
      tiles.push(`<div class="dv"><div class="top"><span class="dic" style="--c:${p.devices}">${lineIcon('car', 19)}</span><span class="n">${esc(c.name)}</span><span class="k">${c.connected ? lineIcon('plug', 17) : ''}</span></div>
        ${c.connected ? `<div class="big"><span class="v">${esc(f.pct(c.soc))}</span><span class="s">${esc([c.range_km != null ? f._n0.format(c.range_km) + ' km' : '', c.soc_estimated ? f.s('soc_est') : '', c.power_w ? f.watt(c.power_w) : ''].filter(Boolean).join(' · '))}</span></div>
        ${this._bar(c.soc, c.target_soc, p.devices)}` : ''}
        <div class="why">${esc(evWhyShort(c, f))}${this._sunLow(c, d, f)}</div>
        ${e.ev_mode ? this._seg(EV_MODES.map(m => [m, f.s('e_' + m)]), c.mode, `select|${e.ev_mode}`) : ''}
        ${e.ev_paused && c.connected ? `<div class="row"><span class="l">${esc(f.s(c.paused ? 'ev_paused_l' : 'ev_pause_l'))}</span><button class="btn" data-act="toggle|${e.ev_paused}|${!!c.paused}">${esc(f.s(c.paused ? 'ev_resume' : 'ev_pause'))}</button></div>` : ''}
        ${this._fold('ev-' + c.id, f.s('sect_goal'), `<div class="row"><span class="l">${esc(f.s('target_soc'))}</span>${e.ev_target_soc ? this._stepper(f.pct(c.target_soc), `num|${e.ev_target_soc}|${c.target_soc}|5|0|100`, v => f.pct(v), f.s('target_soc')) : esc(f.pct(c.target_soc))}</div>
        <div class="row"><span class="l">${esc(f.s('dep'))}</span>${e.ev_departure ? `<input type="time" value="${esc(depVal)}" data-act="time|${e.ev_departure}">` : esc(depVal)}</div>
        ${e.ev_departure_day ? this._seg([['next', f.s('dep_next')], ['day_later', f.s('dep_day_later')], ['date', f.s('dep_date')], ['none', f.s('dep_none')]], c.departure_day || 'next', `select|${e.ev_departure_day}`) : ''}${Optim.pick(e.ev_departure_day, c.departure_day) === 'date' && e.ev_departure_at ? depInput(c, d, e.ev_departure_at, f) : ''}`)}</div>`);
    }
    for (const l of d.loads || []) {
      const e = ent(l.id);
      const main = l.thermal ? f.temp(l.temperature) : l.on == null ? '—' : (l.on ? f.s('on_lbl') : f.s('e_off'));
      const sub = l.thermal && l.target != null ? `${f.s('target_temp')} ${f.temp(l.target)}` : l.power_w ? f.watt(l.power_w) : '';
      tiles.push(`<div class="dv"><div class="top"><span class="dic" style="--c:${p.devices}">${lineIcon(LINE_ICONS[l.kind] ? l.kind : 'plug', 19)}</span><span class="n">${esc(l.name)}</span><span class="k">${esc(f.s('k_' + l.kind))}</span></div>
        <div class="big"><span class="v">${esc(main)}</span><span class="s">${esc(sub)}</span></div>
        <div class="why">${esc(f.load(l, d.active))}</div>
        ${l.thermal && e.load_comfort_temperature && l.comfort != null ? `<div class="row"><span class="l">${esc(f.s('comfort'))}</span>${this._stepper(f.temp(l.comfort), `num|${e.load_comfort_temperature}|${l.comfort}|0.5|-50|100`, v => f.temp(v), f.s('comfort'))}</div>` : ''}
        ${l.daily ? `<div class="row"><span class="l">${esc(f.s('run_today', { a: f.n1(l.run_today_h), b: f.n1(l.daily_hours) }))}</span><span class="l">${esc(f.s('run_left', { t: f.time(l.period_end) }))}</span></div>
          ${this._bar(l.daily_hours ? l.run_today_h / l.daily_hours * 100 : 0, null, p.devices)}
          ${e.load_daily_hours ? `<div class="row"><span class="l">${esc(f.s('hours_day'))}</span>${this._stepper(f.n1(l.daily_hours) + ' h', `num|${e.load_daily_hours}|${l.daily_hours}|0.5|0|24`, v => f.n1(v) + ' h', f.s('hours_day'))}</div>` : ''}` : ''}
        ${l.legionella ? this._legionella(l, e, d, f) : ''}
        ${e.load_control ? `<div class="row"><span class="l">${esc(f.s('controlled'))}</span>${this._toggle(e.load_control, l.enabled, `${l.name} · ${f.s('controlled')}`)}</div>` : ''}</div>`);
    }
    for (const h of d.hybrids || []) tiles.push(this._hybrid(h, ent(h.id), d, f, p));
    for (const a of d.appliances) {
      const e = ent(a.id), busy = ['waiting', 'starting', 'running'].includes(a.status);
      const info = a.status === 'waiting' && a.planned_start ? `${f.s('planned')} ${f.when(a.planned_start, d.now)}${a.finish_by ? ' · ' + f.s('ready_by') + ' ' + f.when(a.finish_by, d.now) : ''}` : '';
      tiles.push(`<div class="dv"><div class="top"><span class="dic" style="--c:${p.devices}">${lineIcon('washer', 19)}</span><span class="n">${esc(a.name)}</span><span class="k">${esc(f.s('s_' + a.status))}</span></div>
        <div class="why">${esc(info)}${a.status === 'waiting' && a.planned_cost != null && a.cost_if_now != null ? '<br>' + esc(f.s('cost_planned', { v: f.money(a.planned_cost) }) + ' · ' + f.s('cost_now', { v: f.money(a.cost_if_now) })) : ''}</div>
        <div class="btns">${e.appliance_schedule && !busy ? `<button class="btn pri" data-act="press|${e.appliance_schedule}">${esc(f.s('plan_run'))}</button>` : ''}
          ${e.appliance_cancel && busy ? `<button class="btn" data-act="press|${e.appliance_cancel}">${esc(f.s('cancel'))}</button>` : ''}</div>
        ${e.appliance_auto_schedule ? `<div class="row"><span class="l">${esc(f.s('auto_plan'))}</span>${this._toggle(e.appliance_auto_schedule, this._isOn(e.appliance_auto_schedule), `${a.name} · ${f.s('auto_plan')}`)}</div>` : ''}</div>`);
    }
    if (d.tuning && this._config.tuning !== false) tiles.push(this._tuning(d, f));
    return `${this._config.title === false ? '' : `<div class="hdr"><span class="title">${esc(this._config.title || f.s('devices_title'))}</span></div>`}
      ${tiles.length ? `<div class="grid">${tiles.join('')}</div>` : `<div class="empty">${esc(f.s('no_devices'))}</div>`}`;
  }
  _legionella(l, e, d, f) {
    const g = l.legionella, on = l.enabled && d.active && !g.active, t = v => f.when(v, d.now);
    const when = g.active ? f.s('l_legionella', { a: g.held_min || 0, b: g.hold_min }) : [g.last ? f.s('lg_last', { t: t(g.last) }) : f.s('lg_never'), g.planned > d.now ? f.s('lg_plan', { t: t(g.planned) }) : g.due ? f.s('lg_due', { t: t(g.due) }) : ''].filter(Boolean).join(' · ');
    return `<div class="row"><span class="l">${esc(f.s('lg_row'))} · ${esc(f.temp(g.temp))}<br><small>${esc(when)}</small></span>${e.legionella_now && on ? `<button class="btn" data-act="press|${e.legionella_now}">${esc(f.s('lg_now'))}</button>` : ''}</div>`;
  }
  // the source of a hybrid heat pump now and in the hours to come, with what a kWh of heat costs either way
  _hybrid(h, e, d, f, p) {
    const now = h.hours.find(x => x.s <= d.now && d.now < x.e) || h.hours[0], col = { electricity: p.devices, gas: p.muted || '#8a8f98' }, src = s => f.s('hy_' + (s || 'unknown'));
    const out = c => f.temp(f.tu === '°F' ? c * 1.8 + 32 : c), hours = h.hours.filter(x => x.e > d.now && x.src).slice(0, 24);
    const cells = hours.map(x => `<i title="${esc(`${f.time(x.s)} · ${src(x.src)}${x.el != null && x.gas != null ? ` · ${src('electricity')} ${f.price(x.el)} · ${src('gas')} ${f.price(x.gas)}` : ''}${x.c != null ? ' · ' + f.s('hy_out', { t: out(x.c), c: x.cop == null ? '—' : f.n1(x.cop) }) : ''}`)}" style="flex:1;height:14px;border-radius:2px;background:${col[x.src]}"></i>`).join('');
    const used = [...new Set(hours.map(x => x.src))];
    return `<div class="dv"><div class="top"><span class="dic" style="--c:${col[h.source] || p.devices}">${lineIcon('hybrid', 19)}</span><span class="n">${esc(h.name)}</span><span class="k">${esc(f.s('k_hybrid'))}</span></div>
      <div class="big"><span class="v">${esc(src(h.source))}</span><span class="s">${esc(!d.active && h.wanted && h.wanted !== h.source ? `→ ${src(h.wanted)}` : now && now.c != null ? out(now.c) : '')}</span></div>
      <div class="why">${esc([h.enabled ? (h.reason ? f.s('hy_' + h.reason) : '') : f.s('l_not_controlled'), now && now.el != null && now.gas != null ? f.s('hy_cost', { e: f.price(now.el), g: f.price(now.gas) }) : ''].filter(Boolean).join(' '))}</div>
      ${hours.length > 1 ? `<div class="row" style="display:block"><span class="l">${esc(f.s('hy_strip'))}</span><div style="display:flex;gap:2px;margin:6px 0 4px">${cells}</div>
        <div class="l" style="display:flex;justify-content:space-between"><small>${esc(f.time(Math.max(d.now, hours[0].s)))}</small><small>${used.map(s => `<span class="sw" style="background:${col[s]};display:inline-block;margin:0 4px 0 8px"></span>${esc(src(s))}`).join('')}</small><small>${esc(f.time(hours[hours.length - 1].e))}</small></div></div>` : ''}
      ${e.load_control ? `<div class="row"><span class="l">${esc(f.s('controlled'))}</span>${this._toggle(e.load_control, h.enabled, `${h.name} · ${f.s('controlled')}`)}</div>` : ''}</div>`;
  }
  _tuning(d, f, withEff = true) {
    const t = d.tuning, hub = (d.entities || {}).hub || {}, rows = [], names = {};
    for (const x of [...d.chargers, ...(d.loads || [])]) names[x.id] = x.name;
    const pc = v => Math.round(v * 100) + '%';
    if (t.battery && t.battery.fits) {
      const b = t.battery;
      if (b.dead_time_s != null) rows.push([f.s('t_response'), f.s('t_response_v', { v: f.n1(b.dead_time_s + b.time_constant_s) })]);
      rows.push([f.s('t_strength'), f.s('t_strength_v', { p: b.kp.toFixed(2), i: b.ki.toFixed(2) })]);
    }
    if (t.battery && t.battery.roundtrip_curve && t.battery.roundtrip_curve.length) {
      // with a learned curve: the round trip at the lowest and highest power seen, e.g. "78% at 270 W – 88% at 3.4 kW"
      const span = (curve, fallback) => {
        if (!curve || curve.length < 2) return pc(fallback);
        const [w0, e0] = curve[0], [w1, e1] = curve[curve.length - 1];
        return Math.abs(e1 - e0) < 0.01 ? pc((e0 + e1) / 2) : f.s('t_eff_span', { a: pc(e0), p: f.watt(w0), b: pc(e1), q: f.watt(w1) });
      };
      rows.push([f.s('t_eff'), span(t.battery.roundtrip_curve, t.battery.roundtrip_efficiency)]);
    }
    for (const c of d.chargers || []) if (c.reaction_s != null) rows.push([f.s('t_ev_react', { n: c.name }), f.s('t_ev_react_v', { v: f.n1(c.reaction_s) })]);
    // what HomeEMS set itself: each slow meter's delay, how far its fast meter is off, and the meters for the house
    const ac = t.autoconf;
    for (const [k, v] of Object.entries((ac && ac.delays) || {})) {
      const dv = v.deviation || {}, parts = [];
      if (ac.auto_delays && v.learned != null) parts.push(f.s('t_delay_v', { v: f.n1(v.learned) }));
      if (dv.pct != null) parts.push(f.s('t_dev_v', { v: `${dv.pct > 0 ? '+' : ''}${f.n1(dv.pct)}%` }));
      if (parts.length) rows.push([f.s('t_meter_' + k), parts.join(' · ')]);
    }
    if (ac && ac.house_setting === 'auto' && ac.house_meters) rows.push([f.s('t_house_m'), f.s('t_house_' + ac.house_meters)]);
    // the price forecast beyond the known prices: how far off it was (per how far ahead), or still learning
    const pfc = d.price_forecast;
    if (pfc) {
      const ct = v => f.cur === 'EUR' ? `${f.n1(v * 100)} ct` : f.price(v);
      const hz = Object.entries(pfc.by_horizon || {}).map(([k, v]) => `${k}: ±${ct(v.mae)}`);
      rows.push([f.s('t_pfc'), !pfc.ready ? f.s('t_pfc_learn', { d: f.n1(pfc.days) }) : pfc.mae != null ? f.s('t_pfc_v', { v: ct(pfc.mae), n: pfc.scored }) + (hz.length > 1 ? ` (${hz.join(' · ')})` : '')
        : f.s('t_pfc_wait', { h: Math.round(pfc.hours) })]);
    }
    const notes = [];
    for (const [id, c] of Object.entries(t.chargers || {})) if (c.ready && c.ratio != null && c.ratio < 0.9)
      notes.push(c.ratio < 0.45 ? f.s('t_one_phase', { n: names[id] || id }) : f.s('t_phases', { n: names[id] || id, v: pc(c.ratio) }));
    for (const [id, l] of Object.entries(t.loads || {})) if (l.ready && l.power_w != null) notes.push(f.s('t_power', { n: names[id] || id, v: f.watt(l.power_w) }));
    if (t.battery && t.battery.oscillations) notes.push(f.s('t_osc', { v: t.battery.oscillations }));
    if (t.battery && t.battery.fast_step === 'paused') notes.push(f.s(t.battery.fast_trips >= 3 ? 't_fast_off' : 't_fast_paused'));
    // the solar forecast against what the panels produced
    const sn = t.solar;
    if (sn && sn.days >= 2) rows.push([f.s('t_sun'), f.s('t_sun_v', { p: pc(sn.measured_kwh / Math.max(0.1, sn.forecast_kwh)), d: sn.days })]);
    // every source against what the panels gave, the closest first
    ((sn && sn.ranking) || []).forEach((r, i, a) => rows.push([f.s('t_src', { n: r.name }), r.error_kwh == null ? f.s('t_src_wait', { d: r.days })
      : f.s('t_src_v', { e: f.n1(r.error_kwh), p: r.error_pct + '%', d: r.days }) + (i === 0 && a.length > 1 ? ' · ' + f.s(sn.method === 'best' ? 't_src_used' : 't_src_best') : '')]));
    if (sn && sn.nowcast != null) notes.push(f.s('t_sun_now', { p: pc(sn.nowcast) }));
    if (sn && !sn.learning && sn.days >= 2) notes.push(f.s('t_sun_off'));
    for (const n of (sn && sn.dropped) || []) notes.push(f.s('t_sun_drop', { n }));
    // the consumption forecast: what it learned from this home's history, and how it matched reality
    const cn = t.consumption;
    if (cn && cn.mae_w != null) {
      const gain = cn.mae_start_w > 0 ? 1 - cn.mae_w / cn.mae_start_w : 0;
      rows.push([f.s('t_cons'), gain >= 0.01 ? f.s('t_cons_v', { p: pc(gain), d: cn.days }) : f.s('t_cons_same', { d: cn.days })]);
      notes.push(f.s('t_cons_how', { g: f.s('t_g_' + cn.group), w: cn.window_days, h: cn.half_life_days > 0 ? f.s('t_cons_hl') : '', y: cn.year_weight > 0 ? f.s('t_cons_year') : '',
        c: cn.persist_half_life_h > 0 ? f.s('t_cons_live') : '' }));
    }
    if (cn && cn.margin_factor != null && cn.reserve_q != null)
      rows.push([f.s('t_reserve'), f.s('t_reserve_v', { f: f.n1(cn.margin_factor), q: pc(cn.reserve_q) })]);
    if (cn && cn.check) {
      const k = cn.check, kwh = v => `${f.n1(v)} kWh`;
      rows.push([f.s('t_check', { h: Math.round(k.hours) }), f.s('t_check_v', { e: kwh(k.expected_kwh), m: kwh(k.measured_kwh),
        p: k.diff_pct == null ? '–' : (k.diff_pct > 0 ? '+' : '') + k.diff_pct + '%' })]);
    }
    return `<div class="dv"><div class="top"><span class="dic" style="--c:var(--primary-color)">${lineIcon('tune', 19)}</span><span class="n">${esc(f.s('tuning'))}</span>
        ${infoBtn('tuning', f)}<span class="k">${esc(f.s('t_' + t.state))}</span></div>
      ${infoText('tuning', esc(f.s('t_intro')))}
      ${rows.map(([k, v]) => `<div class="row"><span class="l">${esc(k)}</span><span>${esc(v)}</span></div>`).join('')}
      ${d.battery && withEff ? effChart(d.battery.efficiency, f, this.pal) : ''}
      ${notes.length ? `<div class="why">${notes.map(esc).join('<br>')}</div>` : t.state === 'learning' ? `<div class="why">${esc(f.s('t_wait'))}</div>` : ''}
      ${this._checkRows(t.checks, f)}
      ${this._fold('tune', f.s('fold_settings'), [hub.self_tuning ? `<div class="row"><span class="l">${esc(f.s('tuning'))}</span>${this._toggle(hub.self_tuning, t.enabled, f.s('tuning'))}</div>` : '',
        hub.reset_tuning && t.state !== 'off' ? `<div class="btns"><button class="btn" data-act="press|${hub.reset_tuning}">${esc(f.s('t_reset'))}</button></div>` : ''].join(''))}</div>`;
  }
  // what the sensor checks found: per sensor ok, not judged yet, or the problem (the details are a repair notice)
  _checkRows(checks, f) {
    if (!checks || !checks.length) return '';
    const label = c => c.check === 'grid' ? f.s('ck_grid') : c.check === 'battery_power' ? f.s('ck_battery', { n: c.name })
      : c.check === 'setpoint' ? f.s('ck_setpoint', { n: c.name }) : c.check === 'health' ? f.s('ck_health', { n: c.name }) : f.s('ck_charger', { n: c.name });
    const val = c => !c.state ? f.s('ck_unknown') : c.state === 'ok'
      ? (c.delay_s != null ? f.s('ck_ok_delay', { s: c.delay_s }) : f.s('ck_ok')) : f.s('ck_' + c.state);
    const rows = checks.map(c => {
      const bad = c.state && c.state !== 'ok';
      return `<div class="row"><span class="l">${esc(label(c))}</span><span${bad ? ' style="color:var(--warning-color,#f4b400)"' : ''}>${bad ? '⚠ ' : ''}${esc(val(c))}</span></div>`;
    }).join('');
    return `<div class="row"><span class="l" style="font-weight:500">${esc(f.s('ck_title'))}${infoBtn('checks', f)}</span></div>
      ${infoText('checks', esc(f.s('ck_about')))}${rows}`;
  }
  _tradeRows(b, e, f) {
    return `${e.battery_trading ? `<div class="row"><span class="l">${esc(f.s('trading'))}</span>${this._toggle(e.battery_trading, b.trading, f.s('trading'))}</div>` : ''}
      ${b.trading && e.battery_trade_margin ? `<div class="row"><span class="l">${esc(f.s('trade_margin'))}</span>${this._stepper(f.cur === 'EUR' ? f._n0.format(b.trade_margin * 100) + ' ct' : f.price(b.trade_margin), `num|${e.battery_trade_margin}|${b.trade_margin}|0.01|0|1`, v => f.cur === 'EUR' ? f._n0.format(v * 100) + ' ct' : f.price(v), f.s('trade_margin'))}</div>` : ''}
      ${b.trading && e.battery_trade_reserve ? `<div class="row"><span class="l">${esc(f.s('trade_reserve'))}</span>${this._stepper(f.pct(b.trade_reserve), `num|${e.battery_trade_reserve}|${b.trade_reserve}|5|0|100`, v => f.pct(v), f.s('trade_reserve'))}</div>` : ''}`;
  }
  _isOn(entityId) { const st = this._hass.states[entityId]; return !!st && st.state === 'on'; }
  _fold(key, title, inner) { return inner ? `<details class="fold" data-fold="${esc(key)}"><summary>${esc(title)}</summary><div class="fb">${inner}</div></details>` : ''; }
  _bar(v, target, color) {
    if (v == null) return '';
    return `<div class="bar"><i style="width:${clamp(v, 0, 100)}%;background:${color}"></i>${target != null ? `<b style="left:calc(${clamp(target, 0, 100)}% - 1px)"></b>` : ''}</div>`;
  }
  _seg(options, current, act) {
    current = Optim.pick(act.split('|')[1], current);
    return `<div class="seg" role="group">${options.map(([v, label]) => `<button class="${v === current ? 'on' : ''}" aria-pressed="${v === current}" data-act="${act}|${v}">${esc(label)}</button>`).join('')}</div>`;
  }
  _pick(options, current, entity, label) {
    current = Optim.pick(entity, current);
    return `<select class="pk" data-act="choose|${entity}" aria-label="${esc(label || '')}">${options.map(([v, l]) => `<option value="${esc(v)}"${v === current ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select>`;
  }
  _toggle(entity, on, label) { return `<button class="tg ${on ? 'on' : ''}" aria-pressed="${!!on}" aria-label="${esc(label || '')}" data-act="toggle|${entity}|${!!on}"></button>`; }
  _stepper(label, act, fmt, name) { // name: what is set, for a screen reader
    const a = act.split('|'), cur = Number(a[2]), v = Optim.pick(a[1], cur);
    if (fmt && v !== cur) { a[2] = v; act = a.join('|'); label = fmt(v); }
    return `<span class="step" role="group" aria-label="${esc(name || '')}"><button data-act="${act}|-" aria-label="−">−</button><span>${esc(label)}</span><button data-act="${act}|+" aria-label="+">+</button></span>`;
  }
  afterRender() {
    const refused = () => this.rerender();
    const run = (domain, service, data) => Store.act(this._hass, this.entryId, domain, service, data).then(ok => { if (!ok) refused(); });
    const show = (id, v) => { Optim.set(id, v); this.rerender(); };
    this.shadowRoot.querySelectorAll('[data-act]').forEach(el => {
      const a = el.dataset.act.split('|');
      if (a[0] === 'toggle' && Optim.has(a[1])) { // a toggle just clicked: show its new state until the data has it
        const on = String(Optim.pick(a[1], a[2] === 'true')) === 'true';
        a[2] = String(on); el.dataset.act = a.join('|');
        if (el.classList.contains('tg')) { el.classList.toggle('on', on); el.setAttribute('aria-pressed', String(on)); }
      }
      if (el.tagName === 'SELECT') {
        el.addEventListener('focus', () => this.hover(true));
        el.addEventListener('change', () => { show(a[1], el.value); run('select', 'select_option', { entity_id: a[1], option: el.value }); el.blur(); });
        el.addEventListener('blur', () => setTimeout(() => this.hover(false), 0));
        return;
      }
      if (el.tagName === 'INPUT') {
        sendWhenDone(el, v => {
          if (a[0] === 'datetime') run('datetime', 'set_value', { entity_id: a[1], datetime: v.replace('T', ' ') + ':00' });
          else run('time', 'set_value', { entity_id: a[1], time: v + ':00' });
        });
        el.addEventListener('blur', () => setTimeout(() => this.hover(false), 0));
        return;
      }
      el.addEventListener('click', () => {
        if (a[0] === 'select') { show(a[1], a[2]); run('select', 'select_option', { entity_id: a[1], option: a[2] }); }
        else if (a[0] === 'press') run('button', 'press', { entity_id: a[1] });
        else if (a[0] === 'socdlg') socDialog(this, a[1], a[2] === '' ? null : Number(a[2]), a.slice(3).join('|'));
        else if (a[0] === 'toggle') { const was = a[2] === 'true'; show(a[1], !was); run('switch', was ? 'turn_off' : 'turn_on', { entity_id: a[1] }); }
        else if (a[0] === 'num') {
          const [, id, cur, st, , , dir] = a;
          // the entity's own limits (another currency or unit has others than the ones written here)
          const at = ((this._hass.states || {})[id] || {}).attributes || {}, lo = at.min ?? a[4], hi = at.max ?? a[5];
          const v = Math.round(clamp(Number(cur) + (dir === '+' ? 1 : -1) * Number(st), Number(lo), Number(hi)) * 100) / 100;
          show(id, v);
          Store.actSoon(this._hass, this.entryId, id, 'number', 'set_value', { entity_id: id, value: v }, refused);
        }
      });
    });
  }
  getCardSize() { return 6; }
}

/* ======================================================================= single-device cards */
// homeems-charger-card, homeems-battery-card, homeems-price-card, homeems-appliance-card.
// They build on the devices card (same controls and actions) and add a strip of the coming hours.
// only the automatic mode follows the plan: in every other mode what the plan has for the battery will not happen
const planFollowed = b => !b.mode || b.mode === 'auto';
const pickDevice = (list, cfg) => {
  const want = String((cfg && cfg.device) || '').trim().toLowerCase();
  if (!want) return list[0] || null;
  return list.find(x => x.id.toLowerCase() === want || String(x.name).toLowerCase() === want) || null;
};
// quintile level (0 = cheapest .. 4 = most expensive) of a price among the given prices
// The price colour (0 cheap .. 4 expensive) by how far a price is from the middle of all known prices. Only a wide
// spread reaches full green and full red: the scale is at least 30% of the price level wide on either side
// (and 0.04 in the currency), so prices that differ a few cents stay in the middle colours. One spike (the top and
// bottom 5% are left out of the spread) does not wash the rest out.
// The energy in the battery and what it cost to put there (bought at the average price of what it holds): the
// savings count charging as a cost at once and its use only later, so this is shown beside them.
const batteryStored = b => {
  if (!b || b.charge_cost == null || b.soc == null || !b.capacity_kwh) return null;
  const kwh = Math.max(0, b.soc - (b.min_soc || 0)) / 100 * b.capacity_kwh;
  return { kwh, value: kwh * b.charge_cost };
};
// what of the battery's savings is still in it (or was taken out of what an earlier day stored)
// what the saved amount (``tsav``) is made of: by the devices the home has, or that saved something
const savedParts = (x, f, has = {}) => [has.has_battery || x.sav ? f.s('nb_m_bat', { v: f.money(x.sav || 0) }) : '', has.has_solar || x.ssav ? f.s('nb_m_sol', { v: f.money(x.ssav || 0) }) : '',
  x.evn || x.evsav ? f.s('nb_m_ev', { v: f.money(x.evsav || 0) }) : ''].filter(Boolean);
const savedSplit = (x, f, has) => { const parts = savedParts(x, f, has); return parts.length > 1 ? parts.join(' · ') : ''; }; // one part is the amount itself
const storedNote = (x, f) => Math.abs(x.stv || 0) < 0.01 ? '' : f.s(x.stv > 0 ? 'sav_more' : 'sav_less', { v: f.money(Math.abs(x.stv)) });
const priceLevel = prices => {
  const v0 = prices.filter(v => v != null && Number.isFinite(v)).sort((a, b) => a - b);
  if (!v0.length) return () => null;
  const at = q => v0[Math.round(q * (v0.length - 1))], lo = at(0.05), hi = at(0.95), mid = (lo + hi) / 2;
  const half = Math.max((hi - lo) / 2, Math.abs(mid) * 0.3, 0.04);
  return v => v == null ? null : clamp(Math.round(2 + 2 * (v - mid) / half), 0, 4);
};
// all prices the data holds (measured, planned and predicted): the colours stay the same while a chart scrolls
const allPrices = d => [...(d.history || []), ...(d.slots || []), ...(d.ahead || [])].map(s => s.ip);
const SINGLE_CSS = `
  .strip{margin-top:2px}
  .strip .cells{display:flex;align-items:stretch;gap:1px;height:58px;position:relative}
  .strip .gl{position:absolute;top:0;bottom:0;width:0;border-left:1px dashed var(--divider-color,rgba(127,127,127,.3));pointer-events:none}
  .strip .c{flex:1;display:flex;flex-direction:column;justify-content:flex-end;min-width:0;position:relative}
  .strip .c b{display:block;border-radius:2px 2px 0 0;min-height:0}
  .strip .c u{display:block;height:6px;margin-top:2px;border-radius:1px}
  .strip .cells{touch-action:pan-y;cursor:crosshair}
  .strip .c.hv b,.strip .c.hv u{filter:brightness(1.12) saturate(1.1);outline:1.5px solid var(--primary-text-color);outline-offset:0}
  .strip .stip{display:none;position:absolute;bottom:calc(100% + 6px);z-index:3;pointer-events:none;white-space:nowrap;
    background:var(--card-background-color,#fff);color:var(--primary-text-color);border:1px solid var(--divider-color,rgba(127,127,127,.3));
    border-radius:8px;padding:5px 9px;box-shadow:0 2px 8px rgba(0,0,0,.18);font-size:.8em;line-height:1.35}
  .strip .stip .th{color:var(--secondary-text-color)} .strip .stip .tv{font-weight:600;font-variant-numeric:tabular-nums}
  .strip .c.mk::before{content:'';position:absolute;left:-1px;top:0;bottom:0;border-left:2px solid var(--primary-text-color)}
  .strip .ticks{position:relative;height:1.4em;font-size:.72em;color:var(--secondary-text-color);margin-top:4px}
  .strip .ticks span{position:absolute;top:0;transform:translateX(-50%);white-space:nowrap}
  .strip .ticks span.first{transform:none} .strip .ticks span.day{font-weight:600;color:var(--primary-text-color)}
  .strip .key{display:flex;flex-wrap:wrap;gap:4px 12px;font-size:.75em;color:var(--secondary-text-color);margin-top:6px}
  .strip .key span{display:inline-flex;align-items:center;gap:5px}
  .chip{font-size:.72em;font-weight:500;padding:2px 8px;border-radius:999px;color:#fff;letter-spacing:.02em}
  .warn{font-size:.85em;color:var(--warning-color,#b26a00)}
  .sect{font-size:.74em;color:var(--secondary-text-color);text-transform:uppercase;letter-spacing:.05em;margin-top:2px}
  .one{display:flex;flex-direction:column;gap:10px;min-width:0}`;

class HomeEMSSingleCard extends HomeEMSDevicesCard {
  static getStubConfig() { return {}; }
  get css() { return super.css + SINGLE_CSS; }
  get hours() { return clamp(Number(this._config.hours) || 12, 3, 72); }
  _future(d) { const end = d.now + this.hours * 3600000; return (d.slots || []).filter(s => s.e > d.now && s.s < end); }
  _head(title, right) {
    return this._config.title === false ? '' : `<div class="hdr"><span class="title">${esc(this._config.title || title)}</span>${right || ''}</div>`;
  }
  _missing(f) { return `<div class="empty">${esc(f.s('no_device'))}</div>`; }
  // the coming hours as small columns: a bar per quarter (value 0..1) on top of a price stripe (green -> red)
  _strip(d, f, slots, { val, color, stripe = true, mark = null, key = [], tip = null, part = 1 }) {
    if (!slots.length) return '';
    const ramp = PRICE_RAMP[this.dark ? 'dark' : 'light'], lvl = priceLevel(allPrices(d));
    const cells = slots.map(s => {
      const v = val ? val(s) : null, c = color ? color(s) : null, l = lvl(s.ip);
      const h = v == null ? 0 : clamp(v, 0, 1) * 100;
      const lines = tip ? tip(s) : [f.price(s.ip) + '/kWh'];
      const label = [`${f.when(s.s, d.now)}–${f.time(s.e)}`, ...lines].join('\n');
      return `<span class="c${mark && s.s <= mark && mark < s.e ? ' mk' : ''}" data-tip="${esc(label)}"><b style="height:${h}%;background:${c || 'transparent'}"></b>${stripe ? `<u style="background:${l == null ? 'transparent' : ramp[l]}"></u>` : ''}</span>`;
    }).join('');
    // hour labels at whole hours, as many as fit (every 1, 2, 3 or 6 hours), the weekday at midnight
    const t0 = slots[0].s, t1 = slots[slots.length - 1].e, span = (t1 - t0) / 3600000;
    const wpx = Math.max(120, (this.clientWidth - 40) * part - (part < 1 ? 18 : 0)), pxh = wpx / span, step = [1, 2, 3, 6].find(h => h * pxh >= 36) || 12;
    const lang = (this._hass.locale && this._hass.locale.language) || this._hass.language || 'en';
    const wd = new Intl.DateTimeFormat(lang, { weekday: 'short', timeZone: f.tz });
    const pos = t => (t - t0) / (t1 - t0) * 100;
    const ticks = [`<span class="first" style="left:0">${esc(f.s('now'))}</span>`], lines = [];
    for (const sl of slots) {
      const t = sl.s, hh = Number(f.hour(t)), x = pos(t);
      // keep clear of the "now" label on the left and of the right edge
      if (t <= t0 || f.hm(t).slice(3) !== '00' || hh % step || x / 100 * wpx < 40 || (100 - x) / 100 * wpx < 18) continue;
      lines.push(`<i class="gl" style="left:${x.toFixed(2)}%"></i>`);
      ticks.push(hh === 0 ? `<span class="day" style="left:${x.toFixed(2)}%">${esc(wd.format(new Date(t)))}</span>`
        : `<span style="left:${x.toFixed(2)}%">${esc(f.hour(t))}:00</span>`);
    }
    const keys = [...key, stripe ? `<span>${ramp.map(c => `<i class="sw" style="background:${c};width:8px;height:8px;border-radius:2px"></i>`).join('')} ${esc(f.s('cheap_exp'))}</span>` : ''];
    return `<div class="strip"><div class="cells">${lines.join('')}${cells}<div class="stip"></div></div>
      <div class="ticks">${ticks.join('')}</div>
      <div class="key">${keys.join('')}</div></div>`;
  }
  _row(label, value) { return `<div class="row"><span class="l">${esc(label)}</span><span>${value}</span></div>`; }
  afterRender(d, f) {
    if (super.afterRender) super.afterRender(d, f);
    // hover (or touch) a quarter: show its time and price above it
    for (const cells of this.shadowRoot.querySelectorAll('.strip .cells')) {
      const tipEl = cells.querySelector('.stip');
      let cur = null;
      const show = ev => {
        const r = cells.getBoundingClientRect();
        const x = clamp(ev.clientX - r.left, 0, r.width - 1);
        const list = cells.querySelectorAll('.c'), c = list[Math.floor(x / r.width * list.length)];
        if (!c) return;
        if (cur !== c) {
          if (cur) cur.classList.remove('hv');
          cur = c; c.classList.add('hv');
          const [head, ...rest] = (c.dataset.tip || '').split('\n');
          tipEl.innerHTML = `<div class="th">${esc(head)}</div>${rest.map(l => `<div class="tv">${esc(l)}</div>`).join('')}`;
          tipEl.style.display = 'block';
        }
        const cx = c.offsetLeft + c.offsetWidth / 2, tw = tipEl.offsetWidth;
        tipEl.style.left = clamp(cx - tw / 2, 0, Math.max(0, r.width - tw)) + 'px';
      };
      const hide = () => { tipEl.style.display = 'none'; if (cur) cur.classList.remove('hv'); cur = null; this.hover(false); };
      cells.addEventListener('pointerenter', () => this.hover(true));
      cells.addEventListener('pointerdown', ev => { this.hover(true); show(ev); });
      cells.addEventListener('pointermove', show);
      cells.addEventListener('pointerleave', hide);
      cells.addEventListener('pointercancel', hide);
    }
  }
  getCardSize() { return 5; }
}

// The battery as a picture: from left to right the discharge limit, the house until the next charge, the buffer
// and the tradable part, up to the charge limit: how the battery is divided, not how full it is now.
// Solid = in use, hatched = not used (trading off, above the charge limit).
function batteryFigure(b, f, dark, p) {
  const u = b && b.budget;
  if (!u || !u.capacity_kwh) return '';
  const c = BUDGET_COLORS[dark ? 'dark' : 'light'], cap = u.capacity_kwh, pc = v => v / cap * 100;
  // what is in the battery now, divided over its uses; the part still to be charged is shown empty
  const stored = Math.max(0, u.stored_kwh != null ? u.stored_kwh : cap * (u.soc - u.min_soc) / 100);
  const inHouse = Math.min(u.house_kwh, stored), inBuffer = Math.min(u.buffer_kwh, stored - inHouse);
  const inTrade = Math.max(0, stored - inHouse - inBuffer), empty = Math.max(0, cap * (u.max_soc - Math.max(u.soc, u.min_soc)) / 100);
  const segs = [
    { k: 'limit', w: u.min_soc, kwh: cap * u.min_soc / 100 },
    { k: 'house', w: pc(inHouse), kwh: inHouse },
    { k: 'buffer', w: pc(inBuffer), kwh: inBuffer },
    { k: 'trade', w: pc(inTrade), kwh: inTrade, off: !b.trading },
    { k: 'empty', w: pc(empty), kwh: empty, off: true },
    { k: 'top', w: Math.max(0, 100 - u.max_soc), kwh: cap * Math.max(0, 100 - u.max_soc) / 100, off: true },
  ];
  let acc = 0;
  for (const s of segs) { s.a = acc; acc += s.w; s.b = acc; }
  const W = 320, x0 = 8, iw = 288, y0 = 8, ih = 56, X = v => x0 + iw * clamp(v, 0, 100) / 100;
  const col = k => k === 'top' || k === 'empty' ? p.axis : c[k], surface = 'var(--ha-card-background,var(--card-background-color,#fff))';
  const pat = Object.keys(c).concat('top').map(k => `<pattern id="bb-${k}" patternUnits="userSpaceOnUse" width="7" height="7" patternTransform="rotate(45)"><rect width="7" height="7" fill="${col(k)}" opacity="${k === 'top' ? .12 : .16}"/><rect width="2.6" height="7" fill="${col(k)}" opacity="${k === 'top' ? .55 : .7}"/></pattern>`).join('')
    + `<pattern id="bb-empty" patternUnits="userSpaceOnUse" width="7" height="7"><rect width="7" height="7" fill="${p.axis}" opacity=".08"/></pattern>`;
  const parts = [], labels = [];
  for (const s of segs) {
    if (s.w <= 0.05) continue;
    const xa = X(s.a), xb = X(s.b);
    parts.push(`<rect x="${xa}" y="${y0}" width="${xb - xa}" height="${ih}" fill="${s.off ? `url(#bb-${s.k})` : col(s.k)}"/>`);
    if (s.a > 0) parts.push(`<rect x="${xa - 1}" y="${y0}" width="2" height="${ih}" style="fill:${surface}"/>`);
    // the share of the battery (%) inside the segment, the amount (kWh) below it when there is room
    const pctTxt = f.pct(s.w), kwhTxt = s.k === 'top' || s.k === 'empty' ? '' : `${f.n1(s.kwh)} kWh`, room = xb - xa, cx = (xa + xb) / 2;
    const txt = (y, t, size, weight) => `<text x="${cx}" y="${y}" text-anchor="middle" font-size="${size}" font-weight="${weight}" fill="${p.ink}" stroke-width="3.5" paint-order="stroke" stroke-linejoin="round" style="stroke:${surface}">${esc(t)}</text>`;
    const two = kwhTxt && room >= kwhTxt.length * 5.6 + 8;
    if (s.k !== 'empty' && room >= pctTxt.length * 7 + 6) labels.push(txt(y0 + ih / 2 + (two ? -2 : 4), pctTxt, 12.5, 700));
    if (two) labels.push(txt(y0 + ih / 2 + 13, kwhTxt, 10, 500));
  }
  const xs = X(u.soc), near = v => Math.abs(X(v) - xs) < 26;
  const svg = `<svg class="bb" viewBox="0 0 ${W} 100" role="img" aria-label="${esc(f.s('bb_title'))}">
    <defs>${pat}<clipPath id="bb-clip"><rect x="${x0}" y="${y0}" width="${iw}" height="${ih}" rx="6"/></clipPath></defs>
    <g clip-path="url(#bb-clip)">${parts.join('')}</g>${labels.join('')}
    <rect x="${x0 - 5}" y="${y0 - 5}" width="${iw + 10}" height="${ih + 10}" rx="10" fill="none" stroke="${p.ink2}" stroke-width="2.5"/>
    <rect x="${x0 + iw + 7}" y="${y0 + ih / 2 - 12}" width="9" height="24" rx="3" fill="${p.ink2}"/>
    ${u.max_soc < 100 && !near(u.max_soc) ? `<text x="${X(u.max_soc)}" y="${y0 + ih + 18}" text-anchor="middle" font-size="10" fill="${p.ink2}">${esc(f.pct(u.max_soc))}</text>` : ''}
    ${u.min_soc > 0 && !near(u.min_soc) ? `<text x="${X(u.min_soc)}" y="${y0 + ih + 18}" text-anchor="middle" font-size="10" fill="${p.ink2}">${esc(f.pct(u.min_soc))}</text>` : ''}
    <line x1="${xs}" x2="${xs}" y1="${y0 + ih + 6}" y2="${y0 + ih + 14}" stroke="${p.ink}" stroke-width="2.5" stroke-linecap="round"/>
    <text x="${clamp(xs, x0 + 22, x0 + iw - 22)}" y="${y0 + ih + 27}" text-anchor="middle" font-size="11" font-weight="700" fill="${p.ink}">${esc(f.s('bb_now', { p: f.pct(u.soc) }))}</text>
  </svg>`;
  const sw = (k, h) => k === 'empty' ? `<i class="bsw" style="background:transparent;box-shadow:inset 0 0 0 1px ${p.axis}"></i>` : h ? `<i class="bsw" style="background:repeating-linear-gradient(45deg,${col(k)} 0 2px,transparent 2px 5px);box-shadow:inset 0 0 0 1px ${col(k)}"></i>`
    : `<i class="bsw" style="background:${col(k)}"></i>`;
  const kwh = v => `${f.n1(v)} kWh`;
  const row = (k, h, label, value, note) => `<div class="brow">${sw(k, h)}<span class="bl">${esc(label)}${note ? `<small>${esc(note)}</small>` : ''}</span><span class="bv">${esc(value)}</span></div>`;
  const extra = u.extra_kwh > 0.05 ? f.s('bb_extra', { v: f.n1(u.extra_kwh), p: Math.round((u.trend - 1) * 100) + '%' }) : '';
  const rows = [
    row('limit', false, f.s('bb_limit'), `${f.pct(u.min_soc)} · ${kwh(cap * u.min_soc / 100)}`),
    row('house', false, f.s(u.recharge ? 'bb_house' : 'bb_house_open'), kwh(inHouse), [u.recharge ? f.s('bb_until', { t: f.when(u.recharge, Date.now()) }) : '',
      u.house_kwh - inHouse > 0.05 ? f.s('bb_short', { v: f.n1(u.house_kwh - inHouse) }) : ''].filter(Boolean).join(' · ')),
    row('buffer', false, f.s('bb_buffer'), kwh(inBuffer), [extra, u.sold ? f.s('bb_held') : '', u.buffer_kwh - inBuffer > 0.05 ? f.s('bb_of', { v: f.n1(u.buffer_kwh) }) : ''].filter(Boolean).join(' · ')),
    row('trade', !b.trading, f.s('bb_trade'), b.trading ? kwh(inTrade) : '—', b.trading ? f.s('bb_trade_full', { r: f.n1(u.trade_room_kwh) }) : f.s('bb_trade_off')),
    empty > 0.05 ? row('empty', true, f.s('bb_empty'), kwh(empty)) : '',
    u.max_soc < 100 ? row('top', true, f.s('bb_top'), f.pct(u.max_soc)) : '',
  ].join('');
  return `<div class="bfig">${svg}<div class="blist">${rows}</div>
    <div class="bnote">${esc(f.s('bb_stored', { p: f.pct(u.soc), v: f.n1(cap * u.soc / 100) }))} · ${esc(f.s('bb_hatched'))}</div></div>`;
}

// What the battery plan does in the coming hours: selling, supplying the house, charging (and how much of it is solar).
function plannedOverview(d, b, f, p, hours) {
  const end = d.now + hours * 3600000;
  const slots = (d.slots || []).filter(s => s.e > d.now && s.s < end && s.bat != null);
  if (!slots.length) return '';
  const h = s => (s.e - Math.max(s.s, d.now)) / 3600000;
  const loads = s => Object.values(s.loads || {}).reduce((a, v) => a + v, 0);
  const sell = s => s.action === 'export' ? Math.max(0, -(s.grid || 0)) : 0;
  const parts = {
    sell: s => sell(s),
    house: s => s.bat < 0 ? Math.max(0, -s.bat - sell(s)) : 0,
    charge: s => Math.max(0, s.bat),
  };
  const solarOf = s => s.bat <= 0 ? 0 : s.sc != null ? Math.min(s.bat, s.sc) : clamp((s.solar || 0) - (s.house || 0) - loads(s), 0, s.bat);
  const sum = fn => slots.reduce((a, s) => a + fn(s) * h(s) / 1000, 0);
  // the first run of slots in which fn is active, and how many separate runs there are
  const runs = fn => {
    const out = [];
    for (const s of slots) {
      if (fn(s) <= 25) continue;
      const last = out[out.length - 1];
      if (last && Math.abs(s.s - last.e) < 1000) last.e = s.e; else out.push({ s: Math.max(s.s, d.now), e: s.e });
    }
    return out;
  };
  const when = r => `${f.when(r[0].s, d.now)}–${f.time(r[0].e)}${r.length > 1 ? ' ' + f.s('pl_more', { n: r.length - 1 }) : ''}`;
  const row = (color, hatched, label, value, note, extra) => `<div class="brow">${hatched
    ? `<i class="bsw" style="background:repeating-linear-gradient(45deg,${color} 0 2px,transparent 2px 5px);box-shadow:inset 0 0 0 1px ${color}"></i>`
    : `<i class="bsw" style="background:${color}"></i>`}<span class="bl">${esc(label)}${note ? `<small>${esc(note)}</small>` : ''}${extra || ''}</span><span class="bv">${esc(value)}</span></div>`;
  // selling
  const sellKwh = sum(parts.sell), sellRuns = runs(parts.sell);
  const revenue = slots.reduce((a, s) => a + sell(s) * h(s) / 1000 * (s.ep || 0), 0);
  const sellRow = !b.trading ? row(p.discharge, true, f.s('pl_sell'), '—', f.s('bb_trade_off'))
    : sellRuns.length ? row(p.discharge, false, f.s('pl_sell'), `${f.n1(sellKwh)} kWh`, `${when(sellRuns)} · ${f.s('pl_earns', { v: f.money(revenue) })}`)
    : row(p.discharge, true, f.s('pl_sell'), '—', f.s('pl_none_sell'));
  // supplying the house
  const houseKwh = sum(parts.house), houseRuns = runs(parts.house);
  const houseRow = houseRuns.length ? row(p.house, false, f.s('pl_discharge'), `${f.n1(houseKwh)} kWh`, when(houseRuns))
    : row(p.house, true, f.s('pl_discharge'), '—', f.s('pl_none'));
  // charging, split in solar and grid
  const chKwh = sum(parts.charge), solarKwh = sum(solarOf), chRuns = runs(parts.charge);
  const share = chKwh > 0.05 ? solarKwh / chKwh : 0;
  const split = chKwh > 0.05 ? `<span class="split"><b style="width:${(share * 100).toFixed(1)}%;background:${p.solar}"></b><b style="width:${((1 - share) * 100).toFixed(1)}%;background:${p.battery}"></b></span>
    <small>${esc(f.s('pl_split', { s: f.pct(share * 100), g: f.pct((1 - share) * 100), sk: f.n1(solarKwh), gk: f.n1(chKwh - solarKwh) }))}</small>` : '';
  const chRow = chRuns.length ? row(p.battery, false, f.s('pl_charge'), `${f.n1(chKwh)} kWh`, when(chRuns), split)
    : row(p.battery, true, f.s('pl_charge'), '—', f.s('pl_none'));
  return `<div class="sect">${esc(f.s('pl_title', { h: hours }))}</div><div class="blist">${sellRow}${houseRow}${chRow}</div>`;
}
const BUDGET_CSS = `
  .bfig{display:flex;flex-direction:column;gap:8px;margin:4px 0 2px;color:var(--primary-text-color)}
  .bfig svg.bb{width:100%;height:auto;max-height:160px;display:block}
  .blist{display:flex;flex-direction:column;gap:6px}
  .brow{display:flex;align-items:flex-start;gap:8px;font-size:.92em}
  .brow .bl{flex:1;display:flex;flex-direction:column;min-width:0}
  .brow .bl small{color:var(--secondary-text-color);font-size:.85em;line-height:1.3}
  .brow .bv{font-variant-numeric:tabular-nums;font-weight:500;white-space:nowrap}
  .bsw{display:inline-block;width:12px;height:12px;border-radius:3px;flex:none;margin-top:3px;box-sizing:border-box}
  .bnote{font-size:.8em;color:var(--secondary-text-color)}
  .split{display:flex;gap:2px;height:6px;margin:4px 0 2px;max-width:220px}
  .split b{display:block;height:100%;border-radius:2px;min-width:0}
`;

// What HomeEMS learned and how the sensors behave (the Insights tab).
class HomeEMSTuningCard extends HomeEMSDevicesCard {
  get slow() { return true; } // a chart: live values alone redraw it less often
  body(d, f) {
    if (!d.tuning) { this.style.display = 'none'; return ''; }
    this.style.display = '';
    return this._tuning(d, f, false).replace('<div class="dv">', '<div class="dv" style="border:none;padding:0">');
  }
  getCardSize() { return 5; }
}

class HomeEMSBatteryBudgetCard extends HomeEMSSingleCard {
  get slow() { return true; } // a chart: live values alone redraw it less often
  static getConfigForm() { return withCommon({ schema: [{ name: 'title', selector: { text: {} } }, { name: 'hours', selector: { number: { min: 3, max: 72, mode: 'box' } } }] }); }
  get hours() { return clamp(Number(this._config.hours) || 24, 3, 72); }
  get css() { return super.css + BUDGET_CSS; }
  body(d, f) {
    const b = d.battery;
    if (!b) { if (this._config.hide_missing) { this.style.display = 'none'; return ''; } return this._head(f.s('bb_title')) + this._missing(f); }
    this.style.display = '';
    const fig = batteryFigure(b, f, this.dark, this.pal);
    return `${this._head(f.s('bb_title'), `<span class="k" style="font-size:.8em;color:var(--secondary-text-color)">${esc(b.name)}</span>`)}<div class="one">
      ${fig || `<div class="empty">${esc(f.s('no_data'))}</div>`}
      ${plannedOverview(d, b, f, this.pal, this.hours)}
      ${b.sun_room && b.sun_room.start > d.now ? `<div class="why">${esc(f.s('sr_room', { t: f.when(b.sun_room.start, d.now), r: f.n1(b.sun_room.room_kwh), e: f.n1(b.sun_room.expected_kwh), h: f.n1(b.sun_room.high_kwh) }))}</div>` : ''}
      ${b.reason === 'trade_buffer' || b.reason === 'trade_reserve' ? `<div class="why">${esc(f.s('r_' + b.reason))}</div>` : ''}
    </div>`;
  }
  getCardSize() { return 4; }
}

// The charger card in the style of a native app: a large picture of the wall box and the car (lit while it
// charges), widgets for this session, a grouped list for the goal and a chart of the plan.
const EV_SYS = {
  light: { green: '#34c759', orange: '#ff9f0a', blue: '#0a84ff', red: '#ff3b30', gray: '#8e8e93', fill: 'rgba(118,118,128,.12)', fill2: 'rgba(118,118,128,.08)',
           hero: 'linear-gradient(180deg,#fbfbfd 0%,#eef0f4 100%)', sep: 'rgba(60,60,67,.14)', label: 'rgba(60,60,67,.6)', ink: '#1d1d1f' },
  dark: { green: '#30d158', orange: '#ff9f0a', blue: '#0a84ff', red: '#ff453a', gray: '#8e8e93', fill: 'rgba(118,118,128,.24)', fill2: 'rgba(118,118,128,.16)',
          hero: 'linear-gradient(180deg,#232326 0%,#141416 100%)', sep: 'rgba(84,84,88,.6)', label: 'rgba(235,235,245,.6)', ink: '#f5f5f7' },
};
const EV_CSS = `
  .ev{font-family:-apple-system,BlinkMacSystemFont,"SF Pro Display","SF Pro Text","Inter","Segoe UI Variable","Segoe UI",Roboto,sans-serif;
    -webkit-font-smoothing:antialiased;display:flex;flex-direction:column;gap:14px;color:var(--ev-ink);letter-spacing:-.01em}
  .ev .head{display:flex;align-items:center;justify-content:space-between;gap:12px}
  .ev .socbtn{padding:5px 12px;margin-left:10px;font-size:.82em}
  .ev .socv{color:var(--ev-label)}
  .ev .head .tt{font-size:1.35em;font-weight:700;letter-spacing:-.02em;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .ev .head .tt small{display:block;font-size:.58em;font-weight:500;color:var(--ev-label);letter-spacing:0;margin-top:1px}
  .ev .pill{display:inline-flex;align-items:center;gap:6px;font-size:.78em;font-weight:600;padding:5px 11px;border-radius:999px;background:var(--ev-fill);white-space:nowrap}
  .ev .pill i{width:7px;height:7px;border-radius:50%;background:currentColor}
  .ev .pill.starting i{animation:evstart 1.1s ease-in-out infinite} @keyframes evstart{50%{opacity:.25;transform:scale(.7)}}
  @media (prefers-reduced-motion:reduce){.ev .pill.starting i{animation:none}}
  .ev .cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:14px 22px;align-items:start}
  .ev .col{display:flex;flex-direction:column;gap:10px;min-width:0}
  .ev .gh{font-size:.74em;font-weight:600;color:var(--ev-label);text-transform:uppercase;letter-spacing:.04em;margin:4px 4px -4px}
  .ev .grp{background:var(--ev-fill2);border-radius:14px;padding:0 14px}
  .ev .grp .row{min-height:44px;border-bottom:.5px solid var(--ev-sep);font-size:.92em;color:var(--ev-ink);padding:4px 0}
  .ev .grp .row:last-child{border-bottom:none}
  .ev .grp .row .l{color:var(--ev-ink)}
  .ev .grp .row > span:last-child{color:var(--ev-label);font-variant-numeric:tabular-nums}
  .ev .note{font-size:.8em;color:var(--ev-label);line-height:1.4;margin:0 4px}
  .ev .grp .row.route{display:block;padding:8px 0 10px}
  .ev .route .rp{display:flex;align-items:flex-start;gap:10px;min-height:22px;color:var(--ev-ink)}
  .ev .route .rp.off{opacity:.55}
  .ev .route .rw{display:flex;flex-direction:column;min-width:0}
  .ev .route .rw small{color:var(--ev-label);font-size:.86em;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .ev .route .rt{font-variant-numeric:tabular-nums;color:var(--ev-label)}
  .ev .route .dot{flex:none;width:10px;height:10px;border-radius:50%;margin-top:5px;background:var(--success-color,#34c759)}
  .ev .route .dot.home{background:var(--ev-label)}
  .ev .route .rl{margin:1px 0 1px 4px;padding:3px 0 3px 15px;border-left:2px dashed var(--ev-sep);color:var(--ev-label);font-size:.86em;font-variant-numeric:tabular-nums}
  .ev .seg{background:var(--ev-fill);border-radius:9px;padding:2px;gap:0;flex-wrap:nowrap}
  .ev .seg button{border-radius:7px;font-size:.8em;font-weight:500;padding:6px 4px;color:var(--ev-ink);transition:background .2s,box-shadow .2s;min-width:0;overflow:hidden;text-overflow:ellipsis}
  .ev .seg button.on{background:var(--ev-knob);box-shadow:0 3px 8px rgba(0,0,0,.12),0 3px 1px rgba(0,0,0,.04);font-weight:600}
  .ev .seg button:hover:not(.on){background:transparent;opacity:.7}
  .ev .step{border:none;background:var(--ev-fill);border-radius:9px;gap:0}
  .ev .step button{width:38px;height:30px;color:var(--ev-ink);font-size:1.15em}
  .ev .step button:first-child{border-right:.5px solid var(--ev-sep)} .ev .step button:last-child{border-left:.5px solid var(--ev-sep)}
  .ev .step span{min-width:62px;font-weight:600;font-size:.92em;color:var(--ev-ink)}
  .ev input[type=time]{background:var(--ev-fill);border:none;border-radius:8px;font-weight:600;padding:5px 9px;color:var(--ev-ink)}
  .ev input[disabled]{opacity:.4}
  .ev .btns{gap:8px}
  .ev .btn{border:none;border-radius:999px;background:var(--ev-fill);color:var(--ev-blue);font-weight:600;font-size:.88em;padding:9px 16px;transition:transform .12s,filter .12s}
  .ev .btn:active{transform:scale(.97)}
  .ev .btn.pri{background:var(--ev-blue);color:#fff}
  .ev .why{color:var(--ev-label);font-size:.86em;line-height:1.45;margin:0 4px} .ev .sunlow{display:block;color:var(--warning-color,#ff9f0a);font-weight:500;margin-top:2px}
  .ev .warn{margin:0 4px}
  .ev .chart{background:var(--ev-fill2);border-radius:16px;padding:12px 12px 10px;position:relative;touch-action:pan-y}
  .ev .chart[data-full]{cursor:zoom-in}
  .ev .evfull-sum{margin-bottom:4px}
  .ev .evfull-t{overflow-x:auto}
  .ev .evq{width:100%;border-collapse:collapse;font-size:.85em;font-variant-numeric:tabular-nums}
  .ev .evq th{text-align:left;font-weight:600;color:var(--ev-label);padding:6px 8px;border-bottom:.5px solid var(--ev-sep);position:sticky;top:0;background:var(--ev-bg,var(--card-background-color,#1c1c1e))}
  .ev .evq td{padding:6px 8px;border-bottom:.5px solid var(--ev-sep);white-space:nowrap}
  .ev .evq .n{text-align:right} .ev .evq .k{color:var(--ev-label)} .ev .evq tr.past td{opacity:.6}
  .ev .chart svg{display:block;width:100%;height:auto;overflow:visible}
  .ev .chart .evtip{display:none;position:absolute;top:8px;z-index:3;pointer-events:none;white-space:nowrap;background:var(--ev-knob);color:var(--ev-ink);
    border-radius:12px;padding:7px 11px;box-shadow:0 8px 24px rgba(0,0,0,.16),0 0 0 .5px var(--ev-sep);font-size:.78em;line-height:1.45}
  .ev .chart .evtip .th{color:var(--ev-label);font-weight:500} .ev .chart .evtip .tv{font-weight:600;font-variant-numeric:tabular-nums}
  .ev .chart .key{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:.72em;font-weight:500;color:var(--ev-label);margin-top:6px}
  .ev .chart .key span{display:inline-flex;align-items:center;gap:5px}
  .ev .chart .key i{display:inline-block;width:9px;height:9px;border-radius:3px}
  .evflow{stroke-dasharray:.1 13;animation:evflow 1.1s linear infinite}
  @keyframes evflow{to{stroke-dashoffset:-13.1}}
  .evbreath{animation:evbreath 2.6s ease-in-out infinite}
  @keyframes evbreath{0%,100%{opacity:1}50%{opacity:.35}}
  .evspin{animation:evspin 2.6s linear infinite;transform-box:fill-box;transform-origin:center}
  @keyframes evspin{to{transform:rotate(360deg)}}
  @media (prefers-reduced-motion:reduce){.ev *{animation:none!important;transition:none!important}}`;

const evIcon = (d, color, size = 13) => `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="${color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
const EV_ICONS = {
  bolt: '<path d="M13 2L4.5 13.5H11L10 22l8.5-11.5H12L13 2z"/>',
  leaf: '<path d="M5 19c0-8 5-13 15-14-1 10-6 15-14 15"/><path d="M5 19l7-7"/>',
  euro: '<path d="M17.5 6.5A7 7 0 1 0 17.5 17.5"/><path d="M4 10h9M4 14h9"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  battery: '<rect x="2.5" y="7" width="17" height="10" rx="2.5"/><path d="M21.5 10.5v3"/>',
};

// where the state of charge goes with the plan (or the energy, without a state of charge), and when the car is ready
// what the car is planned to give back in this slot (W)
const evGives = (c, s) => (((c.v2x && c.v2x.planned) || []).find(p => p.s <= s.s && p.e >= s.e) || {}).w || 0;
function evProjection(c, d) {
  const kw = s => ((s.loads || {})[c.id] || 0);
  // beyond the known prices (predicted, pf): only as far as the car plans there, or up to its departure
  const ahead = (d.ahead || []).filter(a => a.ip != null).map(a => ({ ...a, pf: 1 }));
  const lastAhead = ahead.reduce((t, a) => kw(a) > 1 ? a.e : t, 0), until = Math.max(lastAhead, c.departure || 0);
  const slots = (d.slots || []).concat(ahead.filter(a => a.s < until)).filter(s => s.e > d.now);
  const cap = Number(c.capacity_kwh) || 0, eff = Number(c.efficiency) || 0.9, useSoc = c.soc != null && cap > 0;
  let acc = useSoc ? c.soc : 0, ready = null, last = null;
  const rows = [];
  for (const s of slots) {
    const h = (s.e - Math.max(s.s, d.now)) / 3600000, kwh = kw(s) / 1000 * h, g = evGives(c, s);
    acc = useSoc ? clamp(acc + (kwh * eff - g / 1000 * h / eff) / cap * 100, 0, 100) : acc + kwh;
    if (kw(s) > 1) last = s.e;
    if (useSoc && ready == null && kw(s) > 1 && acc >= (c.goal_soc ?? c.target_soc ?? 100) - 0.5) ready = s.e;
    // what this quarter costs as planned (the part still to come); an integration from before that: at the import price
    const planned = (s.cost || {})[c.id], cost = planned != null ? planned * h * 3600000 / (s.e - s.s) : s.ip != null ? kwh * s.ip : null;
    rows.push({ s: Math.max(s.s, d.now), e: s.e, w: kw(s), v: acc, ip: s.ip, cost, ...(s.pf ? { pf: 1 } : {}), ...(g > 1 ? { g } : {}) });
  }
  return { rows, useSoc, ready: ready || last };
}

// The charger as a device on the wall: a brushed-aluminium box with a glass screen that shows the session,
// and below it the socket with a ring of light (and, with a car plugged in, the plug and its cable).
const EV_DEV_CSS = `
  .ev .wall{position:relative;border-radius:22px;overflow:hidden;padding:26px 14px 0;display:flex;justify-content:center;
    background:var(--ev-wall);box-shadow:inset 0 0 0 .5px var(--ev-sep)}
  .ev .wall::before{content:'';position:absolute;inset:0;pointer-events:none;
    background:linear-gradient(115deg,rgba(255,255,255,.35) 0%,rgba(255,255,255,0) 38%,rgba(0,0,0,.05) 70%,rgba(255,255,255,0) 100%)}
  .ev .dev{position:relative;width:100%;max-width:430px;border-radius:46px;padding:12px 12px 0;background:var(--ev-alu);
    box-shadow:0 30px 50px -18px rgba(0,0,0,.45),0 10px 20px -10px rgba(0,0,0,.25),inset 0 1.5px 0 rgba(255,255,255,.75),inset 0 -2px 3px rgba(0,0,0,.12),0 0 0 1px rgba(0,0,0,.06)}
  .ev .scr{border-radius:36px;padding:18px 20px 20px;color:#f5f5f7;
    background:radial-gradient(120% 70% at 30% 0%,#26272b 0%,#121315 55%,#0b0c0d 100%);
    box-shadow:inset 0 0 0 1.5px #050506,inset 0 2px 14px rgba(255,255,255,.05)}
  .ev .scr .bar{display:flex;align-items:center;justify-content:space-between;font-size:.8em;font-weight:500;color:rgba(255,255,255,.85);margin:0 2px 12px}
  .ev .scr .bar span{display:inline-flex;align-items:center;gap:8px}
  .ev .scr h3{margin:0;font-size:1.85em;font-weight:500;letter-spacing:-.025em;line-height:1.1}
  .ev .scr .sub{font-size:.86em;color:rgba(235,235,245,.6);margin-top:4px;line-height:1.35;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
  .ev .scr .mid{display:flex;flex-wrap:wrap;gap:14px 18px;margin-top:16px;align-items:center}
  .ev .scr .ringbox{flex:1 1 150px;display:flex;flex-direction:column;align-items:center;gap:8px;min-width:0}
  .ev .scr .ring{position:relative;width:min(150px,100%);aspect-ratio:1}
  .ev .scr .ring > svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
  .ev .scr .ring .in{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px}
  .ev .scr .ring .pct{font-size:2.6em;font-weight:500;letter-spacing:-.04em;line-height:1;font-variant-numeric:tabular-nums}
  .ev .scr .ring .pct small{font-size:.5em;font-weight:500;margin-left:1px;letter-spacing:0}
  .ev .scr .ring .st{display:inline-flex;align-items:center;gap:4px;font-size:.8em;color:rgba(235,235,245,.75)}
  .ev .scr .under{display:flex;flex-direction:column;align-items:center;gap:1px;font-size:.84em;font-variant-numeric:tabular-nums}
  .ev .scr .under span{display:inline-flex;align-items:center;gap:6px}
  .ev .scr .under small{font-size:.86em;color:rgba(235,235,245,.55)}
  .ev .scr .stats{flex:1 1 160px;display:flex;flex-direction:column;gap:12px;min-width:0}
  .ev .scr .stat{display:flex;align-items:center;gap:11px;min-width:0}
  .ev .scr .stat .ic{flex:none;width:34px;height:34px;border-radius:10px;background:rgba(255,255,255,.09);display:flex;align-items:center;justify-content:center;
    box-shadow:inset 0 .5px 0 rgba(255,255,255,.12)}
  .ev .scr .stat .tx{display:flex;flex-direction:column;min-width:0}
  .ev .scr .stat .l{font-size:.74em;color:rgba(235,235,245,.6);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .ev .scr .stat .v{font-size:1.18em;font-weight:500;letter-spacing:-.01em;font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .ev .scr .cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-top:18px}
  .ev .scr .cd{display:flex;align-items:center;gap:10px;border-radius:16px;padding:11px 13px;background:rgba(255,255,255,.08);min-width:0;
    box-shadow:inset 0 .5px 0 rgba(255,255,255,.08)}
  .ev .scr .cd .tx{display:flex;flex-direction:column;min-width:0;flex:1}
  .ev .scr .cd .l{font-size:.84em;font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .ev .scr .cd .s{font-size:.74em;color:rgba(235,235,245,.55);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .ev .scr .acts{display:flex;gap:10px;margin-top:12px}
  .ev .scr .pillbtn{flex:1;display:inline-flex;align-items:center;justify-content:center;gap:10px;border:none;border-radius:999px;padding:13px 16px;cursor:pointer;
    font:inherit;font-size:.95em;font-weight:500;background:#ececee;color:#111;box-shadow:inset 0 1px 0 #fff;transition:transform .12s,filter .12s}
  .ev .scr .pillbtn:hover{filter:brightness(1.04)} .ev .scr .pillbtn:active{transform:scale(.98)}
  .ev .scr .pillbtn.dark{background:rgba(255,255,255,.12);color:#f5f5f7;box-shadow:inset 0 .5px 0 rgba(255,255,255,.12)}
  .ev .scr .pillbtn.on{background:var(--ev-green);color:#05210d}
  .ev .low{position:relative;height:150px;display:flex;justify-content:center}
  .ev .sock{position:absolute;top:30px;left:50%;width:104px;height:104px;margin-left:-52px;border-radius:50%;
    background:radial-gradient(circle at 50% 40%,#2a2b2e 0%,#141517 60%,#0a0a0b 100%);
    box-shadow:inset 0 6px 14px rgba(0,0,0,.65),0 1px 0 rgba(255,255,255,.7)}
  .ev .sock .glow{position:absolute;inset:-5px;border-radius:50%;border:3px solid var(--ev-led);opacity:var(--ev-led-o);
    box-shadow:0 0 14px 2px var(--ev-led),inset 0 0 10px var(--ev-led)}
  .ev .sock .glow.breath{animation:evbreath 2.8s ease-in-out infinite}
  .ev .sock .glow.slow{animation:evbreath 5.5s ease-in-out infinite}
  .ev .sock .hole{position:absolute;inset:26px;border-radius:50%;background:#050506;box-shadow:inset 0 3px 6px rgba(0,0,0,.9)}
  .ev .sock .t2{position:absolute;inset:7px;width:90px;height:90px;filter:drop-shadow(0 1px 0 rgba(255,255,255,.08))}
  .ev .plug{position:absolute;top:44px;left:50%;width:52px;margin-left:-26px;height:68px;border-radius:24px 24px 18px 18px;
    background:linear-gradient(90deg,#1a1b1d 0%,#3b3d41 45%,#1f2022 100%);box-shadow:0 6px 10px rgba(0,0,0,.45),inset 0 1px 0 rgba(255,255,255,.12)}
  .ev .plug::before{content:'';position:absolute;top:6px;left:50%;width:22px;height:13px;margin-left:-11px;border-radius:4px;
    background:linear-gradient(180deg,#4a4c50,#2a2b2e);box-shadow:inset 0 1px 0 rgba(255,255,255,.15)}
  .ev .cable{position:absolute;top:104px;bottom:0;left:50%;width:30px;margin-left:-15px;
    background:linear-gradient(90deg,#141516 0%,#34363a 45%,#18191b 100%)}`;

// an empty Type 2 socket (no car plugged in): the round face with the flat top and its seven holes,
// two small ones (signal) at the top, three in the middle and two below
const TYPE2_SOCKET = (() => {
  const pin = (x, y, r) => `<circle cx="${x}" cy="${y}" r="${r + 1.3}" fill="#44474d"/><circle cx="${x}" cy="${y}" r="${r}" fill="#030304"/>`;
  return `<svg class="t2" viewBox="0 2.8 60 60" aria-hidden="true"><defs><radialGradient id="t2f" cx="50%" cy="35%" r="70%">
      <stop offset="0" stop-color="#232427"/><stop offset="1" stop-color="#101113"/></radialGradient></defs>
    <path d="M17.4 9.5H42.6A25 25 0 1 1 17.4 9.5Z" fill="#060607" stroke="#5a5d63" stroke-width="1.4"/>
    <path d="M19.2 12.5H40.8A22 22 0 1 1 19.2 12.5Z" fill="url(#t2f)"/>
    ${pin(23.5, 19.5, 2.4)}${pin(36.5, 19.5, 2.4)}${pin(16.5, 31, 3.6)}${pin(30, 31, 3.6)}${pin(43.5, 31, 3.6)}${pin(23.5, 43, 3.6)}${pin(36.5, 43, 3.6)}</svg>`;
})();

// the state of charge of a car, entered by hand: a small sheet over the page (outside the card, which redraws
// every second), a slider with the value large above it, a few common values, Cancel and Save
// a small shield before a line about protecting the grid connection
const SUN_I = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" style="vertical-align:-2px;margin-right:4px" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6L7 7M17 17l1.4 1.4M5.6 18.4L7 17M17 7l1.4-1.4"/></svg>';
const SHIELD = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" style="vertical-align:-2px;margin-right:4px" aria-hidden="true"><path d="M12 3l7 3v5.5c0 4.3-3 8-7 9.5-4-1.5-7-5.2-7-9.5V6z"/></svg>';
// time left, as "45 s" or "2 min 05 s"
function fmtLeft(ms, f) {
  const t = Math.max(0, Math.round(ms / 1000));
  return t < 60 ? f.s('cd_s', { s: t }) : f.s('cd_ms', { m: Math.floor(t / 60), s: String(t % 60).padStart(2, '0') });
}

function socDialog(card, entity, value, name) {
  const f = new Fmt(card._hass, card.data || {}), dark = card.dark;
  document.querySelectorAll('homeems-soc-dialog').forEach(x => x.remove());
  const host = document.createElement('homeems-soc-dialog'), root = host.attachShadow({ mode: 'open' });
  let v = Math.round(value ?? 50);
  const ink = dark ? '#f5f5f7' : '#1d1d1f', sub = dark ? 'rgba(235,235,245,.6)' : 'rgba(60,60,67,.6)';
  const bg = dark ? '#1c1c1e' : '#fff', fill = dark ? 'rgba(118,118,128,.24)' : 'rgba(118,118,128,.12)', blue = dark ? '#0a84ff' : '#007aff';
  root.innerHTML = `<style>
    .back{position:fixed;inset:0;z-index:10000;background:rgba(0,0,0,.4);display:flex;align-items:center;justify-content:center;
      font-family:-apple-system,BlinkMacSystemFont,'SF Pro Text','Segoe UI',Roboto,sans-serif;animation:fd .18s ease-out}
    .sheet{background:${bg};color:${ink};width:min(340px,calc(100vw - 32px));border-radius:16px;padding:22px 20px 16px;
      box-shadow:0 20px 60px rgba(0,0,0,.35);animation:up .22s cubic-bezier(.2,.9,.3,1)}
    h2{margin:0 0 4px;font-size:17px;font-weight:600;text-align:center}
    p{margin:0 0 14px;font-size:13px;line-height:1.35;color:${sub};text-align:center}
    .val{display:flex;align-items:baseline;justify-content:center;gap:2px;margin:6px 0 10px}
    .val input{width:2.6ch;font-family:inherit;font-size:48px;font-weight:600;line-height:1;font-variant-numeric:tabular-nums;color:${ink};background:none;border:0;text-align:right;padding:0;outline:none;-moz-appearance:textfield}
    .val input::-webkit-outer-spin-button,.val input::-webkit-inner-spin-button{-webkit-appearance:none;margin:0}
    .val span{font-size:28px;font-weight:600;line-height:1;color:${sub}}
    input[type=range]{width:100%;accent-color:${blue};margin:4px 0 12px}
    .chips{display:flex;gap:6px;justify-content:center;margin-bottom:18px}
    .chips button{border:0;background:${fill};color:${ink};border-radius:14px;padding:6px 13px;font-family:inherit;font-size:13px;font-weight:500;cursor:pointer}
    .btns{display:flex;gap:10px}
    .btns button{flex:1;border:0;border-radius:12px;padding:12px;font-family:inherit;font-size:15px;font-weight:600;cursor:pointer}
    .cancel{background:${fill};color:${blue}} .save{background:${blue};color:#fff}
    button:focus-visible,input:focus-visible{outline:2px solid ${blue};outline-offset:2px}
    @keyframes fd{from{opacity:0}} @keyframes up{from{transform:translateY(12px) scale(.98);opacity:0}}
    @media (prefers-reduced-motion:reduce){.back,.sheet{animation:none}}
  </style>
  <div class="back"><div class="sheet" role="dialog" aria-modal="true" aria-labelledby="t">
    <h2 id="t">${esc(f.s('soc_dlg_t', { n: name }))}</h2><p>${esc(f.s('soc_dlg_hint'))}</p>
    <div class="val"><input id="num" type="number" min="0" max="100" step="1" inputmode="numeric" aria-label="${esc(f.s('soc_l'))}"><span>%</span></div>
    <input id="rng" type="range" min="0" max="100" step="1" aria-label="${esc(f.s('soc_l'))}">
    <div class="chips">${[20, 40, 60, 80].map(x => `<button data-v="${x}">${x}%</button>`).join('')}</div>
    <div class="btns"><button class="cancel">${esc(f.s('soc_cancel'))}</button><button class="save">${esc(f.s('soc_save'))}</button></div>
  </div></div>`;
  const num = root.getElementById('num'), rng = root.getElementById('rng');
  const set = x => { v = Math.round(clamp(Number(x) || 0, 0, 100)); num.value = v; rng.value = v; };
  set(v);
  const close = () => { host.remove(); document.removeEventListener('keydown', key, true); card.hover(false); };
  const save = () => {
    if (num.value === '') { num.focus(); return; } // emptied: not 0%
    set(num.value);
    Store.act(card._hass, card.entryId, 'number', 'set_value', { entity_id: entity, value: v });
    close();
  };
  const key = ev => { if (ev.key === 'Escape') { ev.stopPropagation(); close(); }
    else if (ev.key === 'Enter' && (root.activeElement || {}).tagName !== 'BUTTON') { ev.preventDefault(); save(); } }; // on a button: that button
  rng.addEventListener('input', () => set(rng.value));
  num.addEventListener('input', () => { if (num.value !== '') rng.value = clamp(Number(num.value), 0, 100); });
  num.addEventListener('change', () => { if (num.value !== '') set(num.value); });
  root.querySelectorAll('.chips button').forEach(b => b.addEventListener('click', () => set(b.dataset.v)));
  root.querySelector('.cancel').addEventListener('click', close);
  root.querySelector('.save').addEventListener('click', save);
  root.querySelector('.back').addEventListener('click', ev => { if (ev.target.classList.contains('back')) close(); });
  document.addEventListener('keydown', key, true);
  document.body.appendChild(host);
  card.hover(true); // no redraw of the card underneath while it is open
  setTimeout(() => { num.focus(); num.select(); }, 30);
}

// the car takes power. Without a power reading (the sensor is optional, and can drop off): it is given current, and
// nothing says that it takes none
const evCharging = (c, paused, d) => !!c.connected && !paused && (c.power_w != null ? c.power_w > 200
  : d.active !== false && c.current_a > 0 && c.current_a >= (c.min_current_a || 0) && !c.starting && !evHold(c) && !(c.v2x && c.v2x.giving)
    && !['target_reached', 'full', 'car_full'].includes(c.reason));
// why the charger does what it does
// the charger does not answer, or waits for a tag (card): goes before what is planned
const evHold = c => c.offline ? 'offline' : c.waits_tag && !c.paused ? 'tag' : null;
const evOffNote = (c, d, f) => f.s('offline_since', { t: f.when(c.offline_since || d.now, d.now) });
const evWhy = (c, f) => !evHold(c) && c.sun_bridge_until && c.reason === 'solar' ? f.s('c_sun_bridge', { t: f.time(c.sun_bridge_until) }) : evHold(c) ? f.s(c.offline ? 'c_unreachable' : 'c_waits_tag') : c.reason === 'car_full' && c.soc != null ? f.s('c_car_full_v', { v: f.pct(c.soc) }) : f.s('c_' + (c.reason || 'mode_off'));
// ... where the countdown stands next to it
const evWhyShort = (c, f) => c.sun_low && c.sun_bridge_until && !evHold(c) && c.reason === 'solar' ? f.s('c_sun_low') : evWhy(c, f);
// switched on and the car not drawing power yet: what to expect (the learned time a start takes)
const startingNote = (c, f) => c.start_lag_s ? f.s('starting_note', { s: f._n0.format(Math.max(5, Math.round(c.start_lag_s / 5) * 5)) }) : f.s('starting_note0');
function chargerDevice(c, d, f, sys, dark, st) {
  const { paused, chargeOn, charging, giving, e, proj } = st;
  const done = c.connected && !charging && !paused && ['target_reached', 'full', 'car_full'].includes(c.reason);
  const hold = evHold({ ...c, paused });
  const state = hold ? hold : !c.connected ? 'idle' : paused ? 'paused' : charging ? 'charging' : c.starting ? 'starting' : done ? 'done' : 'waiting';
  const green = '#30d158', led = { offline: '#8e8e93', tag: '#ffd60a', idle: 'rgba(255,255,255,.9)', paused: '#ff9f0a', charging: green, starting: green, done: green, waiting: '#0a84ff' }[state];
  const ledOn = { offline: .5, tag: .9, idle: .35, paused: .9, charging: 1, starting: .8, done: .9, waiting: .8 }[state];
  const ph = ms => `animation-delay:-${((Date.now() % ms) / 1000).toFixed(2)}s`;
  const icon = (k, col = 'currentColor', size = 17) => evIcon(EV_ICONS[k], col, size);
  const title = f.s(hold === 'offline' ? 'st_offline_l' : hold ? 'c_waits_tag' : giving ? 'scr_giving' : 'scr_' + state), sub = hold === 'offline' ? evOffNote(c, d, f) : hold ? f.s('tag_wait_hint') : state === 'charging' ? f.s('scr_charging_sub') : state === 'idle' ? f.s('plug_in_hint')
    : state === 'starting' ? startingNote(c, f)
    : evWhy(c, f);
  // the ring: the state of charge, with the target as a small mark
  const soc = c.connected && c.soc != null ? clamp(c.soc, 0, 100) : null, R = 44, C = 2 * Math.PI * R;
  const gid = 'evr' + String(c.id).replace(/[^a-z0-9]/gi, '');
  const tgt = soc != null && c.target_soc != null && c.target_soc < 100 ? (() => {
    const a = c.target_soc / 100 * 2 * Math.PI - Math.PI / 2;
    return `<line x1="${(50 + Math.cos(a) * 37).toFixed(2)}" y1="${(50 + Math.sin(a) * 37).toFixed(2)}" x2="${(50 + Math.cos(a) * 51).toFixed(2)}" y2="${(50 + Math.sin(a) * 51).toFixed(2)}" stroke="rgba(255,255,255,.85)" stroke-width="1.6" stroke-linecap="round"/>`;
  })() : '';
  const ring = `<div class="ring"><svg viewBox="0 0 100 100"><defs><linearGradient id="${gid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#b6f5c4"/><stop offset="1" stop-color="${green}"/></linearGradient>
      <filter id="${gid}f" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="2.2"/></filter></defs>
    <circle cx="50" cy="50" r="${R}" fill="none" stroke="rgba(255,255,255,.13)" stroke-width="7"/>
    ${soc != null ? `${charging ? `<circle cx="50" cy="50" r="${R}" fill="none" stroke="${green}" stroke-width="7" stroke-linecap="round" stroke-dasharray="${(C * soc / 100).toFixed(1)} ${C.toFixed(1)}" transform="rotate(-90 50 50)" filter="url(#${gid}f)" class="evbreath" style="${ph(2800)}" opacity=".7"/>` : ''}
      <circle cx="50" cy="50" r="${R}" fill="none" stroke="url(#${gid})" stroke-width="7" stroke-linecap="round" stroke-dasharray="${(C * soc / 100).toFixed(1)} ${C.toFixed(1)}" transform="rotate(-90 50 50)"/>` : ''}
    ${tgt}</svg>
    <div class="in">${soc != null ? `<span class="pct">${esc(f._n0.format(soc))}<small>%</small></span>`
      : `<span style="opacity:.75">${evIcon(state === 'idle' ? '<path d="M9 3v4.5M15 3v4.5"/><path d="M6.5 7.5h11v3.2a5.5 5.5 0 0 1-11 0z"/><path d="M12 16.2V21"/>' : EV_ICONS.bolt, '#f5f5f7', 34)}</span>`}
      <span class="st">${state === 'charging' ? icon('bolt', green, 13) : ''}${esc(f.s(hold === 'offline' ? 'st_offline' : hold ? 'st_wait_tag' : giving ? 'st_giving' : state === 'charging' ? 'st_charging' : state === 'starting' ? 'st_starting_s' : state === 'idle' ? 'scr_ring_idle' : state === 'paused' ? 'ev_paused_l' : state === 'done' ? 'st_ready' : soc == null ? 'soc_unknown_s' : 'connected_t'))}</span></div></div>`;
  const kwh = c.session_kwh || 0;
  const under = c.connected ? `<div class="under"><span>${icon('battery', '#f5f5f7', 18)}${esc(soc != null ? f.pct(soc) + (c.soc_estimated ? '*' : '') : '—')}${c.range_km != null ? ' · ' + esc(f._n0.format(c.range_km)) + ' km' : ''} · ${esc(f.n1(kwh))} kWh</span>
    <small>${esc(soc != null && c.target_soc != null ? f.s('scr_target', { v: (c.car_known === false && c.follows_calendar && c.trip && c.trip.applies && c.trip.soc != null ? '≈ ' : '') + f.pct(c.goal_soc ?? c.target_soc) + (c.range_target_km != null ? ` (${f._n0.format(c.range_target_km)} km)` : '') }) + (c.soc_estimated ? ' · ' + f.s('scr_est') : '') : f.s('ses_kwh'))}</small></div>` : '';
  // the numbers beside the ring
  const mins = proj && proj.ready && c.needed_kwh > 0.05 ? Math.max(0, Math.round((proj.ready - d.now) / 60000)) : null;
  const left = mins == null ? (c.connected && c.needed_kwh <= 0.05 ? f.s('ses_ready_now') : '—')
    : mins >= 60 ? f.s('dur_hm', { h: Math.floor(mins / 60), m: String(mins % 60).padStart(2, '0') }) : f.s('dur_m', { m: mins });
  const stat = (k, l, v) => `<div class="stat"><span class="ic">${icon(k, '#f5f5f7')}</span><span class="tx"><span class="l">${esc(l)}</span><span class="v">${esc(v)}</span></span></div>`;
  const stats = c.connected ? [
    stat('bolt', f.s('scr_speed'), giving ? '−' + f.kw(c.v2x.power_w) : charging ? f.kw(c.power_w) : hold === 'offline' || c.power_w == null ? '—' : '0 kW'),
    stat('clock', mins != null && mins > 12 * 60 ? f.s('ses_ready') + (f.day(proj.ready) !== f.day(d.now) ? ' · ' + f.day(proj.ready) : '') : f.s('scr_left'), mins != null && mins > 12 * 60 ? f.time(proj.ready) : left),
    stat('leaf', f.s('ses_sun_l'), kwh > 0.05 && c.session_solar_kwh != null ? f.pct(c.session_solar_kwh / kwh * 100) : '—'),
    stat('euro', f.s('scr_cost'), f.money(c.session_cost || 0)),
  ] : [
    stat('clock', f.s('dep'), (c.departure_day || 'next') === 'none' ? f.s('dep_none') : c.departure ? f.when(c.departure, d.now) : '—'),
    stat('battery', f.s('target_soc'), f.pct(c.target_soc)),
    stat('bolt', f.s('ev_mode_t'), f.s('e_' + c.mode)),
  ];
  // two cards: the plan and the price now
  const day = c.departure_day || 'next';
  const planTxt = !c.connected ? f.s('scr_plan_idle') : c.next_start && c.next_start > d.now ? f.s('scr_plan_from', { t: f.when(c.next_start, d.now) })
    : charging ? f.s('scr_plan_now') : f.s('scr_plan_none');
  const depTxt = day === 'none' ? f.s('dep_none') : c.departure ? f.s('dep') + ' ' + f.when(c.departure, d.now) : '';
  const cards = `<div class="cards">
    <div class="cd">${evIcon('<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/><path d="M9 15l2 2 4-4"/>', '#f5f5f7', 22)}<span class="tx"><span class="l">${esc(planTxt)}</span><span class="s">${esc(depTxt)}</span></span></div>
    <div class="cd">${evIcon('<path d="M4 20V16M8 20v-6M12 20V11M16 20V8M20 20V5"/>', '#f5f5f7', 22)}<span class="tx"><span class="l">${esc(f.s('scr_rate'))}</span><span class="s" style="color:#f5f5f7;font-size:.9em;font-weight:600">${esc(d.import_price != null ? f.price(d.import_price) + '/kWh' : '—')}</span></span></div>
  </div>`;
  const acts = [];
  if (e.ev_paused && c.connected) acts.push(`<button class="pillbtn" data-act="toggle|${e.ev_paused}|${paused}">${paused
    ? '<svg width="14" height="14" viewBox="0 0 14 14"><path d="M3 1.5v11l9.5-5.5z" fill="#111"/></svg>' : '<svg width="13" height="13" viewBox="0 0 13 13"><rect width="13" height="13" rx="2.5" fill="#111"/></svg>'}${esc(f.s(paused ? 'ev_resume' : 'ev_pause'))}</button>`);
  if (e.ev_charge_on && c.connected && !paused && (chargeOn || c.reason === 'target_reached' || c.reason === 'full'))
    acts.push(`<button class="pillbtn ${chargeOn ? 'on' : 'dark'}" title="${esc(f.s('ev_charge_on_t'))}" data-act="toggle|${e.ev_charge_on}|${chargeOn}">${icon('bolt', chargeOn ? '#05210d' : '#f5f5f7', 15)}${esc(f.s(chargeOn ? 'ev_charge_on_stop' : 'ev_charge_on'))}</button>`);
  const screen = `<div class="scr">
    <div class="bar"><span>${evIcon('<path d="M3.5 11L12 4l8.5 7"/><path d="M6 9.5V20h12V9.5"/>', 'rgba(255,255,255,.85)', 16)}</span>
      <span>${evIcon('<path d="M2.5 9a14 14 0 0 1 19 0M5.5 12.5a9.5 9.5 0 0 1 13 0M8.5 16a5 5 0 0 1 7 0"/><circle cx="12" cy="19" r=".6" fill="rgba(255,255,255,.85)"/>', 'rgba(255,255,255,.85)', 16)}${esc(f.time(d.now))}</span></div>
    <h3>${esc(title)}</h3><div class="sub">${esc(sub)}</div>
    <div class="mid"><div class="ringbox">${ring}${under}</div><div class="stats">${stats.join('')}</div></div>
    ${cards}${acts.length ? `<div class="acts">${acts.join('')}</div>` : ''}</div>`;
  const low = `<div class="low"><div class="sock"><span class="glow ${state === 'charging' ? 'breath' : state === 'waiting' || state === 'starting' || state === 'tag' ? 'slow' : ''}" style="${ph(state === 'charging' ? 2800 : 5500)}"></span>${c.connected ? '<span class="hole"></span>' : TYPE2_SOCKET}</div>
    ${c.connected ? '<div class="cable"></div><div class="plug"></div>' : ''}</div>`;
  const wall = dark ? 'linear-gradient(160deg,#2a2a2c 0%,#18181a 100%)' : 'linear-gradient(160deg,#f1f0ee 0%,#dedcd8 100%)';
  const alu = dark ? 'linear-gradient(160deg,#6b6e73 0%,#4a4d52 45%,#3a3c40 100%)' : 'linear-gradient(160deg,#f7f7f8 0%,#dcdde0 40%,#c4c6ca 100%)';
  return `<div class="wall" style="--ev-wall:${wall};--ev-alu:${alu};--ev-led:${led};--ev-led-o:${ledOn};--ev-green:${green}"><div class="dev">${screen}${low}</div></div>`;
}

// what a kWh charged in a measured quarter cost, as the session's cost is counted: the grid at the import price, the
// battery at what is paid for what it holds, the sun at what selling it would have brought
function evPaid(d, used, { grid, bat, ip, ep }) {
  if (ip == null || grid == null) return ip;
  const sunPrice = Math.max(0, ep || 0), all = Math.max(1, used);
  const fromGrid = clamp(grid / all, 0, 1), fromBat = Math.min(1 - fromGrid, Math.max(0, -(bat || 0)) / all);
  return fromGrid * ip + fromBat * ((d.battery || {}).charge_cost ?? sunPrice) + (1 - fromGrid - fromBat) * sunPrice;
}
// The plan: the state of charge (or the energy) above, the charging power per quarter below, on one time axis.
// The session so far: per quarter since the car was plugged in (the last 48 hours HomeEMS keeps), what it charged and
// the car's state of charge then; the quarter under way up to now from the live values.
function evPast(c, d, useSoc) {
  if (!c.connected || !c.session_start || c.session_start >= d.now) return [];
  const hist = (d.history || []).filter(h => h.e > c.session_start && h.s < d.now).sort((a, b) => a.s - b.s);
  const kwh0 = Math.max(0, (c.session_kwh || 0) - hist.reduce((a, h) => a + ((h.loads || {})[c.id] || 0) / 1000 * (h.e - Math.max(h.s, c.session_start)) / 3600000, 0));
  let acc = kwh0, out = [];
  // cars that charge at the same time share what comes from the grid
  const together = of => (d.chargers || []).reduce((a, x) => a + Math.max(0, of(x) || 0), 0);
  const row = (s, e, w, v, q, used) => {
    const price = evPaid(d, used, q);
    out.push({ s, e, w, v, ip: q.ip, cost: price == null ? null : w / 1000 * (e - s) / 3600000 * price, past: 1 });
  };
  for (const h of hist) {
    const s = Math.max(h.s, c.session_start), w = (h.loads || {})[c.id] || 0;
    acc += w / 1000 * (h.e - s) / 3600000;
    const soc = h.evsoc && h.evsoc[c.id] != null ? h.evsoc[c.id] : null;
    row(s, h.e, w, useSoc ? soc : acc, h, together(x => (h.loads || {})[x.id]));
  }
  const from = out.length ? out[out.length - 1].e : c.session_start;
  if (d.now - from > 30000) row(from, d.now, c.power_w || 0, useSoc ? c.soc : (c.session_kwh || 0),
    { grid: d.grid_w, bat: (d.live || {}).battery_w, ip: d.import_price, ep: d.export_price }, together(x => x.power_w));
  // a quarter without a state of charge (before the car's reading): the next known one, else leave it out of the line
  if (useSoc) for (let i = out.length - 2; i >= 0; i--) if (out[i].v == null) out[i].v = out[i + 1].v;
  return out.filter(r => r.v != null);
}

// how far the plan chart goes: the set hours, or (planned at a predicted price further on) until that charge
function planEnd(c, d, hours) {
  return Math.max(d.now + hours * 3600000, ...evProjection(c, d).rows.filter(r => r.pf && r.w > 1).map(r => r.e));
}
function planUntil(c, d, f, hours) {
  const end = planEnd(c, d, hours);
  return end > d.now + hours * 3600000 + 1000 ? f.s('until_v', { t: f.when(end, d.now) }) : f.s('next_hours', { h: hours });
}

// the quarters of the plan, for the chart and the table: what was charged this session, then what is planned
function chargerPlanRows(c, d, hours) {
  const proj = evProjection(c, d), useSoc = proj.useSoc, past = evPast(c, d, useSoc);
  // the set hours; further when the car is planned at a predicted price beyond them (a departure days away)
  const end = planEnd(c, d, hours);
  // energy mode: on top of what this session already took
  const ahead = proj.rows.filter(r => r.s < end).map(r => useSoc ? r : Object.assign({}, r, { v: r.v + (c.session_kwh || 0) }));
  return { useSoc, past, rows: [...past, ...ahead] };
}
// big: the full-screen view, this wide (360-640: on a phone as the card, else wider; always taller); else the chart on the charger tab, which
// opens that view when clicked
function chargerPlanChart(c, d, f, sys, dark, hours, big) {
  const { useSoc, past, rows } = chargerPlanRows(c, d, hours);
  if (!rows.length || !rows.some(r => r.w > 1 || r.g)) return '';
  const pts = [[rows[0].s, past.length ? past[0].v : useSoc ? c.soc : (c.session_kwh || 0)], ...rows.map(r => [r.e, r.v])];
  const W = big ? Math.round(clamp(big, 360, 640)) : 360, L = big ? 34 : 30, R = 6, iw = W - L - R, x0 = rows[0].s, x1 = rows[rows.length - 1].e;
  const X = t => L + (clamp(t, x0, x1) - x0) / (x1 - x0) * iw;
  const kv = big ? 1.9 : 1, a0 = 24, a1 = a0 + Math.round(60 * kv), b0 = a1 + 32, b1 = b0 + Math.round(44 * kv), st0 = b1 + 6, H = st0 + 24;
  const vmax = useSoc ? 100 : Math.max(1, niceTicks(0, rows[rows.length - 1].v, 3).slice(-1)[0]);
  const Ya = v => a1 - v / vmax * (a1 - a0);
  const peak = Math.max(...rows.map(r => Math.max(r.w, r.g || 0))), pTop = Math.max(1000, niceTicks(0, peak / 1000, 2).slice(-1)[0] * 1000);
  const Yb = w => b1 - w / pTop * (b1 - b0);
  const id = 'evp' + String(c.id).replace(/[^a-z0-9]/gi, ''), grid = dark ? 'rgba(255,255,255,.08)' : 'rgba(0,0,0,.06)';
  const out = [`<defs><linearGradient id="${id}a" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${sys.green}" stop-opacity=".38"/><stop offset="1" stop-color="${sys.green}" stop-opacity="0"/></linearGradient>
    <linearGradient id="${id}b" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffb340"/><stop offset="1" stop-color="${sys.orange}"/></linearGradient></defs>`];
  const goal = c.goal_soc ?? c.target_soc; // what it charges to: the appointment's goal, or the fixed one
  const title = (y, t, v) => `<text x="0" y="${y}" font-size="10.5" font-weight="600" fill="${sys.label}">${esc(t)}</text>`
    + (v ? `<text x="${W}" y="${y}" font-size="10.5" font-weight="600" text-anchor="end" fill="${sys.label}">${esc(v)}</text>` : '');
  out.push(title(a0 - 12, f.s(useSoc ? 'pc_soc' : 'pc_kwh'), useSoc && goal != null ? f.s('pc_target', { v: f.pct(goal) }) : ''), title(b0 - 12, f.s('pc_power'), f.s('pc_peak', { v: f.kw(peak) })));
  for (const v of useSoc ? [0, 50, 100] : niceTicks(0, vmax, 2).filter(v => v <= vmax))
    out.push(`<line x1="${L}" x2="${W - R}" y1="${Ya(v).toFixed(1)}" y2="${Ya(v).toFixed(1)}" stroke="${grid}" stroke-dasharray="${v ? '2 3' : ''}"/>`,
      `<text x="${L - 6}" y="${(Ya(v) + 3.5).toFixed(1)}" font-size="9" text-anchor="end" fill="${sys.label}">${esc(useSoc ? v + '%' : f.n1(v))}</text>`);
  for (const w of [0, pTop]) out.push(`<line x1="${L}" x2="${W - R}" y1="${Yb(w).toFixed(1)}" y2="${Yb(w).toFixed(1)}" stroke="${grid}" stroke-dasharray="${w ? '2 3' : ''}"/>`,
    `<text x="${L - 6}" y="${(Yb(w) + 3.5).toFixed(1)}" font-size="9" text-anchor="end" fill="${sys.label}">${esc(w ? f.n1(w / 1000) + ' kW' : '0')}</text>`);
  if (useSoc && goal != null)
    out.push(`<line x1="${L}" x2="${W - R}" y1="${Ya(goal).toFixed(1)}" y2="${Ya(goal).toFixed(1)}" stroke="${sys.green}" stroke-opacity=".7" stroke-width="1.2" stroke-dasharray="4 4"/>`);
  const line = pts.map(([t, v], i) => `${i ? 'L' : 'M'}${X(t).toFixed(1)},${Ya(v).toFixed(1)}`).join('');
  out.push(`<path d="${line}L${X(x1).toFixed(1)},${a1}L${X(x0).toFixed(1)},${a1}Z" fill="url(#${id}a)"/>`,
    `<path d="${line}" fill="none" stroke="${sys.green}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>`,
    `<circle cx="${X(d.now).toFixed(1)}" cy="${Ya(useSoc ? (c.soc ?? pts[0][1]) : (c.session_kwh || 0)).toFixed(1)}" r="4" fill="${sys.green}" stroke="var(--ev-knob)" stroke-width="2"/>`);
  // what already happened: shaded, with a line at now
  if (past.length) out.push(`<rect x="${L}" y="${a0 - 4}" width="${(X(d.now) - L).toFixed(1)}" height="${(st0 + 8 - a0).toFixed(1)}" fill="${dark ? 'rgba(255,255,255,.035)' : 'rgba(0,0,0,.03)'}"/>`,
    `<line x1="${X(d.now).toFixed(1)}" x2="${X(d.now).toFixed(1)}" y1="${a0 - 4}" y2="${st0 + 4}" stroke="${sys.label}" stroke-opacity=".5" stroke-width="1"/>`);
  const ramp = PRICE_RAMP[dark ? 'dark' : 'light'], lvl = priceLevel(allPrices(d));
  for (const r of rows) {
    const xa = X(r.s) + 0.7, wd = Math.max(0.8, X(r.e) - X(r.s) - 1.4);
    if (r.w > 1) { const y = Yb(r.w), hh = b1 - y; out.push(`<rect x="${xa.toFixed(1)}" y="${y.toFixed(1)}" width="${wd.toFixed(1)}" height="${hh.toFixed(1)}" rx="${Math.min(wd / 2, 2.5).toFixed(1)}" fill="url(#${id}b)"${r.past ? ' opacity=".55"' : r.pf ? ' opacity=".5"' : ''}/>`); }
    if (r.g) out.push(`<rect x="${xa.toFixed(1)}" y="${Yb(r.g).toFixed(1)}" width="${wd.toFixed(1)}" height="${(b1 - Yb(r.g)).toFixed(1)}" rx="${Math.min(wd / 2, 2.5).toFixed(1)}" fill="${sys.blue}" opacity=".85"/>`);
    const l = lvl(r.ip);
    // a predicted price: lighter, with a gap (it is not known yet); a charge planned there is lighter too
    if (l != null) out.push(r.pf ? `<rect x="${(xa + wd * 0.2).toFixed(1)}" y="${st0 + 1}" width="${(wd * 0.6).toFixed(1)}" height="2" rx="1" fill="${ramp[l]}" opacity=".6"/>`
      : `<rect x="${xa.toFixed(1)}" y="${st0}" width="${wd.toFixed(1)}" height="4" rx="1.5" fill="${ramp[l]}" opacity=".9"/>`);
  }
  const span = (x1 - x0) / 3600000, step = [1, 2, 3, 6, 12].find(h => h * iw / span >= (big ? 44 : 36)) || 24;
  for (let t = Math.ceil(x0 / 3600000) * 3600000; t < x1; t += 3600000) {
    const hr = Number(f.hour(t)), x = X(t);
    if (hr % step || x < L + 10 || x > W - R - 14 || Math.abs(x - X(d.now)) < 20) continue;
    out.push(`<text x="${x.toFixed(1)}" y="${H - 3}" font-size="9" text-anchor="middle" fill="${hr === 0 ? sys.ink : sys.label}" font-weight="${hr === 0 ? 700 : 500}">${esc(hr === 0 ? f.day(t) : f.hour(t))}</text>`);
  }
  const xn = X(d.now), nowRight = xn > W - R - 20;
  out.push(`<text x="${xn.toFixed(1)}" y="${H - 3}" font-size="9" fill="${sys.ink}" font-weight="700" text-anchor="${past.length ? (nowRight ? 'end' : 'middle') : 'start'}">${esc(f.s('now'))}</text>`);
  if (c.departure && c.departure > x0 && c.departure <= x1) {
    const x = X(c.departure).toFixed(1), right = X(c.departure) > W - 60;
    out.push(`<line x1="${x}" x2="${x}" y1="${a0}" y2="${st0 + 4}" stroke="${sys.blue}" stroke-width="1.4" stroke-dasharray="3 3"/>`,
      `<rect x="${right ? Number(x) - 48 : Number(x) - 24}" y="${a0 - 2}" width="48" height="15" rx="7.5" fill="${sys.blue}"/>`,
      `<text x="${right ? Number(x) - 24 : x}" y="${a0 + 8.5}" font-size="8.5" font-weight="700" text-anchor="middle" fill="#fff">${esc(f.time(c.departure))}</text>`);
  }
  out.push(`<line class="evx" x1="0" x2="0" y1="${a0}" y2="${st0 + 4}" stroke="${sys.label}" stroke-width="1" visibility="hidden"/>`,
    `<circle class="evdot" r="4.5" fill="${sys.green}" stroke="var(--ev-knob)" stroke-width="2" visibility="hidden"/>`);
  const data = rows.map(r => [r.s, r.e, Math.round(r.w), Math.round(r.v * 10) / 10, r.ip, r.pf ? 1 : 0]);
  const key = `<div class="key"><span><i style="background:${sys.green}"></i>${esc(f.s(useSoc ? 'pc_soc' : 'pc_kwh'))}</span><span><i style="background:${sys.orange}"></i>${esc(f.s('pc_power'))}</span>${rows.some(r => r.g) ? `<span><i style="background:${sys.blue}"></i>${esc(f.s('st_giving'))}</span>` : ''}
    <span>${ramp.map(cl => `<i style="background:${cl};width:7px;height:7px;border-radius:2px"></i>`).join('')} ${esc(f.s('cheap_exp'))}</span>${rows.some(r => r.pf) ? `<span><i style="background:repeating-linear-gradient(90deg,${ramp[2]} 0 3px,transparent 3px 6px);height:3px"></i>${esc(f.s('price_predicted'))}</span>` : ''}${c.departure && c.departure <= x1 ? `<span><i style="background:${sys.blue}"></i>${esc(f.s('dep'))}</span>` : ''}</div>`;
  return `<div class="chart evplan${big ? ' evbig' : ''}"${big ? '' : ` data-full="${esc(c.id)}" aria-label="${esc(f.s('pc_open'))}" role="button" tabindex="0"`} data-rows="${esc(JSON.stringify(data))}" data-soc="${useSoc ? 1 : 0}" data-x="${x0},${x1},${L},${iw},${W}" data-ya="${a0},${a1},${vmax}">
    <svg viewBox="0 0 ${W} ${H}" data-own-scale role="img" aria-label="${esc(f.s('pc_title'))}">${out.join('')}</svg><div class="evtip"></div>${key}</div>`;
}

const TRIP_CSS = `
  .tr{display:flex;flex-direction:column;gap:6px;font-size:.92em}
  .tr-h{font-weight:600;margin-top:8px}
  .tr-c{display:flex;gap:8px;align-items:flex-start;cursor:pointer;line-height:1.35}
  .tr-c input{margin-top:2px;flex:none}
  .tr-p{display:flex;flex-direction:column;gap:4px;padding-left:4px} .tr-p small{color:var(--secondary-text-color)}
  .tr select,.tr input[type=text],.tr input[type=url],.tr input[type=number],.tr input[type=time]{font:inherit;color:inherit;background:var(--secondary-background-color);border:none;border-radius:8px;padding:5px 8px;max-width:220px}
  .tr input[type=number]{width:70px} .tr-n{white-space:nowrap}
  .tr-a{display:flex;align-items:center;gap:10px;margin-top:6px}
  .tr-g{display:flex;flex-direction:column;gap:6px;padding:10px;border-radius:10px;background:var(--secondary-background-color);line-height:1.4}
`;
// what the charging planned costs: from the plan itself (sun at what selling it would bring); an integration from before
// that does not tell: what is still to come at the import price
const chargeCost = (c, d) => c.planned_cost != null ? c.planned_cost : (d.slots || []).filter(s => s.e > d.now)
  .reduce((a, s) => a + ((s.loads || {})[c.id] || 0) / 1000 * (s.e - Math.max(s.s, d.now)) / 3600000 * (s.ip || 0), 0);
class HomeEMSChargerCard extends HomeEMSSingleCard {
  static getConfigForm() { return withCommon({ schema: [{ name: 'device', selector: { text: {} } }, { name: 'title', selector: { text: {} } }, { name: 'hours', selector: { number: { min: 3, max: 72, mode: 'box' } } }] }); }
  get css() { return super.css + EV_CSS + EV_DEV_CSS + TRIP_CSS; }
  body(d, f) {
    const c = pickDevice(d.chargers || [], this._config), sys = EV_SYS[this.dark ? 'dark' : 'light'];
    if (!c) return this._head(f.s('k_charger')) + this._missing(f);
    const e = (d.entities || {})[c.id] || {}, slots = this._future(d);
    const paused = !!Optim.pick(e.ev_paused, !!c.paused), chargeOn = !!Optim.pick(e.ev_charge_on, !!c.charge_on);
    const charging = evCharging(c, paused, d);
    const kw = s => ((s.loads || {})[c.id] || 0);
    const cost = chargeCost(c, d);
    const vars = `--ev-ink:${sys.ink};--ev-label:${sys.label};--ev-fill:${sys.fill};--ev-fill2:${sys.fill2};--ev-sep:${sys.sep};--ev-hero:${sys.hero};--ev-blue:${sys.blue};--ev-knob:${this.dark ? '#636366' : '#fff'}`;
    // the status, as a pill with a dot in its colour
    const starting = c.connected && !paused && !charging && !!c.starting;
    const giving = c.connected && !!(c.v2x && c.v2x.giving);
    const hold = evHold({ ...c, paused });
    const st = hold === 'offline' ? ['st_offline', sys.gray] : hold ? ['st_wait_tag', sys.orange] : !c.connected ? ['not_connected', sys.gray] : giving ? ['st_giving', sys.green] : paused ? ['ev_paused_l', sys.orange] : charging ? ['st_charging', sys.green]
      : starting ? ['st_starting', sys.green]
      : ['target_reached', 'full', 'car_full'].includes(c.reason) ? ['st_ready', sys.green] : ['connected', sys.blue];
    const pill = `<span class="pill${starting ? ' starting' : ''}" style="color:${st[1]}"><i></i><span style="color:var(--ev-ink)">${esc(f.s(st[0]))}</span></span>`;
    const title = this._config.title === false ? '' : `<div class="head"><span class="tt">${esc(this._config.title || c.name)}${c.connected && c.car ? `<small>${esc(c.car)}</small>` : ''}</span>${pill}</div>`;
    const proj = c.connected ? evProjection(c, d) : null;
    const hero = chargerDevice(c, d, f, sys, this.dark, { paused, chargeOn, charging, giving, e, proj });
    const row = (l, v) => `<div class="row"><span class="l">${esc(l)}</span><span>${v}</span></div>`;
    // the car (with its battery size) and the tag it charges with now
    const carObj = (c.cars || []).find(v => v.id === c.car_id);
    const cars = c.cars && c.cars.length && c.connected && e.ev_car
      ? row(f.s('car_now'), this._pick([['auto', f.s('car_auto') + (!c.car_manual && c.car ? ' · ' + c.car : '')], ...this._carOptions(e.ev_car).map(n => [n, n])], this._stateOf(e.ev_car, 'auto'), e.ev_car, f.s('car_now')))
      : c.cars && c.cars.length && c.connected
      ? row(f.s('car_now'), esc(c.car ? c.car + (carObj && carObj.capacity_kwh ? ` · ${f.n1(carObj.capacity_kwh)} kWh` : '') : f.s('car_unknown'))) : '';
    const tagRow = c.tag_entity && c.connected ? row(f.s('tag_l'), esc(c.tag ? `${c.tag} · ${c.tag_car || f.s('tag_free')}` : f.s('tag_none')))
      + (c.tag && !c.tag_car ? `<div class="note">${esc(f.s('tag_hint'))}</div>` : '') : '';
    const day = Optim.pick(e.ev_departure_day, c.departure_day || 'next');
    // the target as % or km: the choice only once the car plugged in is known with its state of charge and range
    const kmOn = !!(c.km_ready && e.ev_target_unit && e.ev_target_km);
    const unit = kmOn ? Optim.pick(e.ev_target_unit, c.target_unit || 'percent') : 'percent';
    // the goal from the calendar (the next event: its trip there and back) or the fixed target and departure time
    const src = c.has_calendar && e.ev_goal_source ? Optim.pick(e.ev_goal_source, c.goal_source || 'calendar') : 'fixed';
    const byCal = src === 'calendar' && c.has_calendar, trip = byCal ? c.trip : null;
    const tc = c.trips_conf || {}, tripKm = !!(trip && trip.km && trip.soc != null);
    const depNote = byCal && trip ? '' : day === 'none' ? f.s('dep_none_l') : c.departure ? f.s('dep_at', { t: f.when(c.departure, d.now) }) : '';
    // a car without a state of charge sensor: enter it by hand (a dialog)
    const socEnt = c.car_id ? ((d.entities || {})[c.car_id] || {}).vehicle_manual_soc : e.ev_manual_soc;
    const socRow = socEnt && c.connected ? row(f.s('soc_l'), `<span class="socv">${esc(c.soc != null ? f.pct(c.soc) + (c.soc_manual ? ' · ' + f.s('soc_manual') : '') : f.s('soc_unknown_s'))}</span>
      <button class="btn socbtn" data-act="socdlg|${socEnt}|${c.soc ?? ''}|${esc(c.car || c.name)}">${esc(f.s(c.soc != null ? 'soc_change' : 'soc_enter'))}</button>`) : '';
    const srcSeg = c.has_calendar && e.ev_goal_source ? `<div class="row" style="display:block;padding:8px 0">${this._seg([['calendar', f.s('goal_src_cal')], ['fixed', f.s('goal_src_fixed')]], src, `select|${e.ev_goal_source}`)}</div>` : '';
    let appt = '';
    if (byCal && trip) {
      const fixedS = f.pct(c.target_unit === 'km' && kmOn && c.target_km && c.km_per_pct ? Math.min(100, c.target_km / c.km_per_pct) : c.target_soc);
      // more events that day as one trip: home, each event with the distance from the place before, home again
      const stops = trip.stops && trip.stops.length > 1 ? trip.stops : null;
      const km = v => v != null ? f.s('rt_km', { km: f._n1.format(v) }) : '';
      const route = stops ? `<div class="row route">${[`<div class="rp"><i class="dot home"></i><b>${esc(f.s('rt_home'))}</b></div>`,
        ...stops.map(x => `${x.km != null ? `<div class="rl">${esc(km(x.km))}</div>` : ''}<div class="rp${x.km == null ? ' off' : ''}"><i class="dot"></i>
          <span class="rw"><span><span class="rt">${esc(f.time ? f.time(x.start) : f.when(x.start, d.now))}</span> ${esc(x.title || '')}</span>
          <small>${esc(x.location ? (x.km == null ? x.location + ' · ' + f.s(x.found === false ? 'rt_nf' : 'rt_noloc') : x.location) : f.s('rt_noloc'))}</small></span></div>`),
        `<div class="rl">${esc(km(trip.back_km))}</div><div class="rp"><i class="dot home"></i><b>${esc(f.s('rt_home'))}</b></div>`].join('')}</div>` : '';
      appt = (stops
        ? row(f.s('appt_route_l'), esc(trip.km != null ? f.s('appt_route_v', { n: stops.length, km: f._n0.format(trip.km) }) : f.s('trip_v', { t: f.when(trip.start || trip.at, d.now), v: trip.title || '' }))) + route
        : row(f.s('appt_l'), esc(f.s('trip_v', { t: f.when(trip.start || trip.at, d.now), v: trip.title || '' })))
          + (trip.location ? row(f.s('appt_loc_l'), esc(trip.location)) : ''))
        + (tripKm ? (stops ? '' : row(f.s('appt_ret_l'), esc(f.s('appt_ret_v', { km: f._n0.format(trip.km) })))) + row(f.s('appt_dep_l'), c.car_known === false ? esc(f.s('appt_dep_unknown')) : `<b>${esc(f.pct(c.goal_soc))}</b>`) : '')
        + row(f.s('appt_leave_l'), esc(f.s('appt_leave_v', { t: f.when(trip.at, d.now), m: f._n0.format(tc.ev_calendar_lead_min ?? 0) })))
        + `<div class="note">${esc(tripKm ? f.s(c.car_known === false ? 'appt_note_est' : stops ? 'appt_note_route' : 'appt_note', { s: f.pct(c.goal_soc), t: f.when(trip.at, d.now), km: f._n0.format(trip.km), r: f._n0.format(tc.ev_trip_reserve_km ?? 0),
            e: c.estimate_car ? f.s('appt_est_car', { s: f.pct(c.goal_soc), c: c.estimate_car }) : f.s('appt_est_own', { s: f.pct(c.goal_soc) }) })
          : !tc.ev_calendar_distance ? f.s('appt_no_dist', { s: fixedS }) : !trip.location ? f.s('appt_no_loc', { s: fixedS }) : f.s('appt_nf', { l: trip.location, s: fixedS }))}</div>`;
    } else if (byCal) appt = `<div class="note">${esc(f.s('appt_none', { s: f.pct(c.target_unit === 'km' && kmOn && c.target_km && c.km_per_pct ? Math.min(100, c.target_km / c.km_per_pct) : c.target_soc) }))}</div>`;
    // the fixed target: shown with the fixed target, and following the calendar while it gives no distance
    // following the calendar: the fixed target is set under "Fixed target" (the notes say when it applies)
    const showFixed = !byCal, showDep = !(byCal && trip);
    if (byCal && trip) appt += `<div class="btns"><button class="btn" data-skip="1">${esc(f.s('skip_b'))}</button></div>`;
    if (byCal && c.trip_skipped) appt = row(f.s('skip_l'), `${esc(c.trip_skipped.title || '')} <button class="btn" data-skip="0">${esc(f.s('skip_undo'))}</button>`) + appt;
    if (c.hard_limit) appt += row(f.s('hard_l'), esc(f.pct(c.hard_limit)));
    const goal = `<div class="grp">${cars}${tagRow}${socRow}${srcSeg}${appt}
      ${showFixed && kmOn ? `<div class="row" style="display:block;padding:8px 0">${this._seg([['percent', f.s('unit_pct')], ['km', f.s('unit_km')]], unit, `select|${e.ev_target_unit}`)}</div>` : ''}
      ${!showFixed ? '' : unit === 'km' && kmOn ? row(f.s(byCal ? 'appt_fixed_l' : 'target_km_l'), this._stepper(`${f._n0.format(c.target_km || 0)} km`, `num|${e.ev_target_km}|${c.target_km || 0}|10|10|1500`, v => `${f._n0.format(v)} km`, f.s(byCal ? 'appt_fixed_l' : 'target_km_l')))
        : row(f.s(byCal ? 'appt_fixed_l' : 'target_soc'), e.ev_target_soc ? this._stepper(f.pct(c.target_soc), `num|${e.ev_target_soc}|${c.target_soc}|5|0|100`, v => f.pct(v), f.s(byCal ? 'appt_fixed_l' : 'target_soc')) : esc(f.pct(c.target_soc)))}
      ${showFixed && unit === 'km' && kmOn && c.target_km && c.goal_soc != null ? `<div class="note">${esc(f.s('target_km_note', { s: f.pct(c.goal_soc), km: f._n0.format(c.target_km) }))}</div>` : ''}
      ${e.ev_energy_target && c.soc == null ? row(f.s('target_kwh'), this._stepper(`${f.n1(c.energy_target_kwh ?? 0)} kWh`, `num|${e.ev_energy_target}|${c.energy_target_kwh ?? 0}|1|0|200`, v => `${f.n1(v)} kWh`, f.s('target_kwh'))) : ''}
      ${e.ev_min_soc ? row(f.s('prio_soc'), this._stepper(c.min_soc ? f.pct(c.min_soc) : f.s('ev_off'), `num|${e.ev_min_soc}|${c.min_soc}|5|0|100`, v => v ? f.pct(v) : f.s('ev_off'), f.s('prio_soc'))) : ''}
      ${!showDep ? '' : row(f.s('dep'), e.ev_departure ? `<input type="time" value="${esc(c.departure_time || (c.departure ? f.hm(c.departure) : ''))}" data-act="time|${e.ev_departure}"${day === 'none' ? ' disabled' : ''}>` : esc(f.time(c.departure)))}
      ${showDep && e.ev_departure_day ? `<div class="row" style="display:block;padding:8px 0">${this._seg([['next', f.s('dep_next')], ['day_later', f.s('dep_day_later')], ['date', f.s('dep_date')], ['none', f.s('dep_none')]], day, `select|${e.ev_departure_day}`)}</div>` : ''}
      ${showDep && day === 'date' && e.ev_departure_at ? row(f.s('dep_date_l'), depInput(c, d, e.ev_departure_at, f)) : ''}
    </div>${depNote ? `<div class="note">${esc(depNote)}</div>` : ''}`;
    const plan = c.connected ? [
      c.needed_kwh != null ? row(f.s('still_needed'), esc(f.n1(c.needed_kwh) + ' kWh')) : '',
      c.planned_kwh ? row(f.s('planned_e'), esc(f.n1(c.planned_kwh) + ' kWh' + (c.next_start ? ' · ' + f.s('from_t', { t: f.when(c.next_start, d.now) }) : ''))) : '',
      cost > 0.005 ? row(f.s('exp_cost'), esc(f.money(cost))) : '',
    ].join('') : '';
    if (this._full && c.connected) return `<div class="ev" style="${vars}">${this._evFullHtml(c, d, f, sys, plan)}</div>`;
    const mode = Optim.pick(e.ev_mode, c.mode);
    return `<div class="ev" style="${vars}">${title}${hero}
      <div class="cols"><div class="col">
        <div class="gh">${esc(f.s('ev_mode_t'))}</div>
        ${e.ev_mode ? this._seg(EV_MODES.map(m => [m, f.s('e_' + m)]), c.mode, `select|${e.ev_mode}`) : ''}
        <div class="why">${starting && !hold ? esc(startingNote(c, f)) : hold ? esc(hold === 'offline' ? f.s('c_unreachable') + ' ' + evOffNote(c, d, f) : `${f.s('c_waits_tag')}. ${f.s('tag_wait_hint')}`) : `${esc(evWhyShort(c, f))}${EV_MODES.includes(mode) ? ' ' + esc(f.s('md_' + mode)) : ''}`}${hold ? '' : this._sunLow(c, d, f)}</div>
        ${c.phase_switch && c.phase_switch.fault ? `<div class="warn">⚠ ${esc(f.s('ph_' + c.phase_switch.fault))}</div>` : ''}
        ${this._v2xHtml(c, e, d, f, row)}
        <div class="gh">${esc(f.s('sect_goal'))}</div>${goal}
      </div><div class="col">
        ${c.connected ? `<div class="gh">${esc(f.s('sect_plan'))} · ${esc(planUntil(c, d, f, this.hours))}</div>
          ${plan ? `<div class="grp">${plan}</div>` : ''}
          ${c.shortfall_kwh > 0.05 ? `<div class="warn">⚠ ${esc(f.s('ev_short', { v: f.n1(c.shortfall_kwh) }))}</div>` : ''}
          ${chargerPlanChart(c, d, f, sys, this.dark, this.hours)}` : ''}
        ${this._config.settings ? `<div class="grp">${this._fold('evs-' + c.id, f.s('fold_settings'), this._evSettings(c, e, f))}</div>` : ''}
        ${this._ntSection(c, f)}
      </div></div></div>`;
  }
  _stateOf(entity, other) { const s = ((this._hass || {}).states || {})[entity]; return s ? s.state : other; }
  _carOptions(entity) { const s = ((this._hass || {}).states || {})[entity]; return ((s && s.attributes && s.attributes.options) || []).filter(o => o !== 'auto'); }
  // the car as a battery: on or off, what it gives now, what is planned, or why not
  _v2xHtml(c, e, d, f, row) {
    const v = c.v2x;
    if (!v || !c.connected) return '';
    const kwh = x => `${f.n1(x)} kWh`, why = ['waiting', 'giving'].includes(v.reason) ? '' : f.s('v2w_' + v.reason);
    const plan = v.planned_kwh > 0.05 && v.next_start ? f.s('v2_plan', { k: kwh(v.planned_kwh), t: f.when(Math.max(v.next_start, d.now), d.now), m: f.money(v.planned_saving) }) : '';
    return `<div class="gh">${esc(f.s('v2_t'))}</div><div class="grp">
      ${e.ev_v2x ? row(f.s('v2_l'), this._toggle(e.ev_v2x, v.enabled, f.s('v2_l'))) : ''}
      ${v.fault ? `<div class="warn">⚠ ${esc(f.s('v2f_' + v.fault))}</div>` : ''}
      <div class="note">${esc([v.giving ? f.s('v2_now', { w: f.kw(v.power_w) }) : v.fault ? '' : why, plan || (v.enabled && !why && !v.giving && !v.fault ? f.s('v2_none') : ''),
        v.kwh_today > 0.05 ? f.s('v2_today', { k: kwh(v.kwh_today), m: f.money(v.value_today) }) : '', f.s('v2_min', { s: f.pct(v.min_soc) })].filter(Boolean).map(x => x.replace(/\.$/, '')).join(' · '))}</div></div>`;
  }
  extraKey() { return (this._ntSig || '') + Object.values(((this.data || {}).entities) || {}).map(x => x.ev_car ? this._stateOf(x.ev_car, '') : '').join(); }
  // The plan in full screen (the base's full screen view): the chart wider and taller, with hover, and below it what
  // it is made of, per quarter: what was charged and what is planned.
  _evFullHtml(c, d, f, sys, plan) {
    const hours = Math.max(this.hours || 24, 36), { useSoc, rows } = chargerPlanRows(c, d, hours);
    const q = rows.filter(r => r.w > 1);
    const tbl = q.length ? `<table class="evq"><thead><tr><th>${esc(f.s('pc_col_time'))}</th><th></th><th class="n">${esc(f.s('pc_power'))}</th>
      <th class="n">${esc(f.s(useSoc ? 'pc_soc' : 'pc_kwh'))}</th><th class="n">${esc(f.s('price'))}</th><th class="n">${esc(f.s('pc_col_cost'))}</th></tr></thead><tbody>${q.map(r => {
        return `<tr class="${r.past ? 'past' : ''}"><td>${esc(f.when(r.s, d.now) + ' – ' + f.time(r.e))}</td><td class="k">${esc(f.s(r.past ? 'pc_charged' : 'pc_planned'))}</td>
          <td class="n">${esc(f.watt(r.w))}</td><td class="n">${esc(useSoc ? f.pct(r.v) : f.n1(r.v) + ' kWh')}</td>
          <td class="n">${r.ip != null ? esc(r.pf ? f.s('price_pred_v', { v: f.price(r.ip) }) : f.price(r.ip)) : '—'}</td>
          <td class="n">${esc(f.money(r.cost))}</td></tr>`;
      }).join('')}</tbody></table>` : `<div class="note">${esc(f.s('pc_none_q'))}</div>`;
    return `<div class="head"><span class="tt">${esc(f.s('pc_title'))}<small>${esc(c.name || '')} · ${esc(planUntil(c, d, f, hours))}</small></span></div>
      ${plan ? `<div class="grp evfull-sum">${plan}</div>` : ''}
      ${chargerPlanChart(c, d, f, sys, this.dark, hours, this.clientWidth - 40)}
      <div class="gh">${esc(f.s('pc_quarters'))}</div><div class="evfull-t">${tbl}</div>`;
  }
  // notifications: what the person of this user hears of the tags linked to them; who a tag is linked to (admins)
  _ntLoad() {
    if (!this._hass || this._ntBusy || (this._ntAt && Date.now() - this._ntAt < 60000)) return;
    this._ntBusy = true;
    this._hass.callWS({ type: 'homeems/ev_notify', ...(this.entryId ? { entry_id: this.entryId } : {}) })
      .then(r => this._ntSet(r)).catch(() => {}).finally(() => { this._ntBusy = false; this._ntAt = Date.now(); });
  }
  _ntSet(r) { this._nt = r; this._ntSig = this._ntSaved = JSON.stringify(r); this._ntErr = null; this._render(); }
  async _ntSend(msg) {
    try { this._ntSet(await this._hass.callWS({ ...msg, ...(this.entryId ? { entry_id: this.entryId } : {}) })); }
    catch (err) { this._ntErr = (err && (err.message || err.code)) || String(err); this._ntSig = (this._ntSig || '') + '!'; if (this._ntSaved) this._nt = JSON.parse(this._ntSaved); this._render(); } // as it was last stored
  }
  _ntSection(c, f) {
    const n = this._nt;
    if (!n) return '';
    const ch = (n.chargers || []).find(x => x.id === c.id);
    if (!ch) return '';
    const label = t => f.s('nt_tag', { t: t.tag }) + (t.car ? ' · ' + t.car : '');
    const parts = [];
    // only what concerns this user: which tags are theirs and what they hear of them (never anyone else's)
    if (!n.me) parts.push(`<div class="note">${esc(f.s('nt_noperson'))}</div>`);
    else if (!ch.tags.length) parts.push(`<div class="note">${esc(f.s('nt_notags'))}</div>`);
    else {
      parts.push(`<div class="note" style="margin:2px 4px 4px">${esc(f.s('nt_hint', { p: n.name || '' }))}</div>`);
      for (const t of ch.tags) {
        parts.push(`<div class="row" style="font-weight:600"><span class="l">${esc(label(t))}</span><button class="tg ${t.linked ? 'on' : ''}" aria-pressed="${t.linked}" title="${esc(f.s('nt_mytag'))}" aria-label="${esc(`${label(t)} · ${f.s('nt_mytag')}`)}" data-nt="link|${esc(t.tag)}|${t.linked ? 0 : 1}"></button></div>`);
        if (!t.linked) continue;
        for (const ev of n.events || []) {
          const on = (t.mine || []).includes(ev);
          parts.push(`<div class="row" style="padding-left:14px"><span class="l">${esc(f.s('nt_ev_' + ev))}</span><button class="tg ${on ? 'on' : ''}" aria-pressed="${on}" aria-label="${esc(`${label(t)} · ${f.s('nt_ev_' + ev)}`)}" data-nt="pref|${esc(t.tag)}|${ev}"></button></div>`);
        }
      }
      if (ch.tags.some(t => t.linked)) parts.push(`<div class="note">${esc(n.phones && n.phones.length ? f.s('nt_to', { p: n.phones.map(p => p.replace(/^mobile_app_/, '')).join(', ') }) : f.s('nt_nophone'))}</div>`);
    }
    if (this._ntErr) parts.push(`<div class="warn">${esc(f.s('nt_err', { e: this._ntErr }))}</div>`);
    return `<div class="gh">${esc(f.s('nt_t'))}</div><div class="grp">${parts.join('')}</div>`;
  }

  afterRender(d, f) {
    super.afterRender(d, f);
    this._afterTrips();
    this._ntLoad();
    const c = pickDevice(d.chargers || [], this._config);
    this.shadowRoot.querySelectorAll('[data-skip]').forEach(b => b.addEventListener('click', async () => {
      b.disabled = true;
      try { await this._hass.callWS({ type: 'homeems/trip_skip', charger: c.id, skip: b.dataset.skip === '1', ...(this.entryId ? { entry_id: this.entryId } : {}) }); } catch (e) { notifyFailed(e); } // shown again as it is
      await Store.fetch(this._hass, this.entryId, true); this.rerender();
    }));
    for (const btn of this.shadowRoot.querySelectorAll('[data-nt]')) btn.addEventListener('click', () => {
      const n = this._nt, [kind, tag, x] = btn.dataset.nt.split('|'), ch = c && n && (n.chargers || []).find(q => q.id === c.id);
      const row = ch && ch.tags.find(t => t.tag === tag);
      if (!row) return;
      if (kind === 'pref') {
        const cur = row.mine || [], events = cur.includes(x) ? cur.filter(e => e !== x) : [...cur, x];
        row.mine = events; this._ntSig += '~'; this._render();  // at once; the answer confirms it
        this._ntSend({ type: 'homeems/ev_notify_prefs', charger: c.id, tag, events });
      } else {
        row.linked = x === '1'; row.mine = row.linked ? [] : null; this._ntSig += '~'; this._render();
        this._ntSend({ type: 'homeems/ev_tag_people', charger: c.id, tag, linked: row.linked });
      }
    });
    // the plan chart: a click opens the card in full screen (the details of the plan)
    for (const box of this.shadowRoot.querySelectorAll('.evplan[data-full]'))
      for (const kind of ['click', 'keydown']) box.addEventListener(kind, ev => {
        if (kind === 'keydown' && ev.key !== 'Enter' && ev.key !== ' ') return;
        ev.preventDefault(); this.openFull();
      });
    // the plan chart: hover (or touch) shows the quarter's power, state of charge and price
    for (const box of this.shadowRoot.querySelectorAll('.evplan')) {
      const svg = box.querySelector('svg'), tip = box.querySelector('.evtip'), xl = svg.querySelector('.evx'), dot = svg.querySelector('.evdot');
      const rows = JSON.parse(box.dataset.rows || '[]'), soc = box.dataset.soc === '1';
      const [x0, x1, L, iw, W] = box.dataset.x.split(',').map(Number), [a0, a1, vmax] = box.dataset.ya.split(',').map(Number);
      const hide = () => { tip.style.display = 'none'; xl.setAttribute('visibility', 'hidden'); dot.setAttribute('visibility', 'hidden'); this.hover(false); };
      const show = ev => {
        const r = svg.getBoundingClientRect(), k = r.width / W, vx = (ev.clientX - r.left) / k;
        if (vx < L - 4 || vx > L + iw + 4) { hide(); return; }
        const t = x0 + clamp((vx - L) / iw, 0, 1) * (x1 - x0), row = rows.find(q => t >= q[0] && t < q[1]) || rows[rows.length - 1];
        if (!row) return;
        const px = L + (clamp((row[0] + row[1]) / 2, x0, x1) - x0) / (x1 - x0) * iw;
        xl.setAttribute('x1', px); xl.setAttribute('x2', px); xl.setAttribute('visibility', 'visible');
        dot.setAttribute('cx', L + (row[1] - x0) / (x1 - x0) * iw); dot.setAttribute('cy', a1 - row[3] / vmax * (a1 - a0)); dot.setAttribute('visibility', 'visible');
        tip.innerHTML = `<div class="th">${esc(f.when(row[0], d.now) + ' – ' + f.time(row[1]))}</div>
          <div class="tv">${esc(soc ? f.pct(row[3]) : f.n1(row[3]) + ' kWh')} · ${esc(row[2] > 1 ? f.watt(row[2]) : '0 W')}</div>
          <div class="th">${esc(row[5] ? f.s('price_pred_v', { v: f.price(row[4]) + '/kWh' }) : f.price(row[4]) + '/kWh')}</div>`;
        tip.style.display = 'block';
        const tw = tip.offsetWidth, cx = px * k + (box.clientWidth - r.width) / 2;
        tip.style.left = clamp(cx + 14 + tw > box.clientWidth ? cx - tw - 14 : cx + 14, 0, Math.max(0, box.clientWidth - tw)) + 'px';
      };
      svg.addEventListener('pointerenter', () => this.hover(true));
      svg.addEventListener('pointerdown', ev => { this.hover(true); show(ev); });
      svg.addEventListener('pointermove', show);
      svg.addEventListener('pointerleave', hide);
      svg.addEventListener('pointercancel', hide);
    }
  }
  // the charger's own settings (the charging tab): maximum current, price limit, priority without a state of charge
  _evSettings(c, e, f) {
    const rows = [];
    if (e.ev_max_current) rows.push(this._row(f.s('max_current'), this._stepper(`${f.n1(c.max_current_a)} A`,
      `num|${e.ev_max_current}|${c.max_current_a}|1|${c.min_current_a ?? 6}|${c.max_current_conf ?? 32}`, v => `${f.n1(v)} A`, f.s('max_current'))));
    if (e.ev_price_cap) rows.push(this._row(f.s('price_cap'), this._stepper(c.price_cap > 0 ? f.price(c.price_cap) : f.s('no_limit'),
      `num|${e.ev_price_cap}|${c.price_cap || 0}|0.01|0|2`, v => v > 0 ? f.price(v) : f.s('no_limit'), f.s('price_cap'))));
    if (e.ev_priority_kwh) rows.push(this._row(f.s('prio_kwh'), this._stepper(c.priority_kwh > 0 ? `${f.n1(c.priority_kwh)} kWh` : f.s('ev_off'),
      `num|${e.ev_priority_kwh}|${c.priority_kwh || 0}|1|0|100`, v => v > 0 ? `${f.n1(v)} kWh` : f.s('ev_off'), f.s('prio_kwh'))));
    if (c.connected && c.session_kwh != null) rows.push(this._row(f.s('session_kwh'), esc(`${f.n1(c.session_kwh)} kWh`)));
    if (c.phase_switch) {
      rows.push(this._row(f.s('ph_l'), esc(String(c.phases))));
      if (e.ev_phase_auto) rows.push(this._row(f.s('ph_auto'), this._toggle(e.ev_phase_auto, c.phase_switch.auto, f.s('ph_auto'))));
    }
    rows.push(this._row(f.s('bat_helps'), esc(f.s(c.battery_helps ? 'ev_yes' : 'ev_no'))));
    rows.push(`<div class="why" style="font-size:.8em">${esc(f.s('ev_settings_about'))}</div>`);
    rows.push(this._tripsHtml(c, f));
    return rows.join('');
  }
  // looking addresses up sends the location of an event to OpenStreetMap: only after the user's explicit consent,
  // asked with what is sent and where; withdrawn with one button
  _geoHtml(c, t, f, admin) {
    const dr = (this._tripDraft || {})[c.id] || {}, asking = (this._geoAsk || {})[c.id];
    let body;
    if (t.ev_calendar_geocode) {
      const when = t.ev_calendar_geocode_consent && !('ev_calendar_geocode' in dr)
        ? ' (' + new Date(t.ev_calendar_geocode_consent).toLocaleDateString(f.lang) + ')' : '';
      body = `<div class="note">${esc(dr.ev_calendar_geocode ? f.s('tr_geo_new') : f.s('tr_geo_on', { d: when }))}</div>`
        + (admin ? `<div><button class="btn" data-geo-revoke="${esc(c.id)}">${esc(f.s('tr_geo_revoke'))}</button></div>` : '');
    } else if (asking) {
      body = `<div class="tr-g"><b>${esc(f.s('tr_geo_title'))}</b><div>${esc(f.s('tr_geo_text'))}</div>
        <div class="tr-a"><button class="btn" data-geo-yes="${esc(c.id)}">${esc(f.s('tr_geo_yes'))}</button><button class="btn" data-geo-no="${esc(c.id)}">${esc(f.s('tr_geo_no'))}</button></div></div>`;
    } else {
      body = `<div class="note">${esc(dr.ev_calendar_geocode === false ? f.s('tr_geo_revoked') : f.s('tr_geo_off'))}</div>`
        + (admin ? `<div><button class="btn" data-geo-ask="${esc(c.id)}">${esc(f.s('tr_geo_ask'))}</button></div>` : '');
    }
    return `<div class="tr-p"><small>${esc(f.s('tr_geocode'))}</small>${body}</div>`;
  }
  // reminders and trips: settings of the charger, saved at once with one button (HomeEMS reloads with them)
  _tripsHtml(c, f) {
    if (!c.trips_conf || !this._hass) return '';
    const t = Object.assign({}, c.trips_conf, ((this._tripDraft || {})[c.id]) || {});
    const admin = !this._hass.user || this._hass.user.is_admin;
    const st = this._hass.states || {}, name = id => (st[id] && st[id].attributes.friendly_name) || id;
    const ids = dom => Object.keys(st).filter(k => k.startsWith(dom + '.')).sort((a, b) => name(a).localeCompare(name(b)));
    const dis = admin ? '' : ' disabled';
    const chk = (k, label) => `<label class="tr-c"><input type="checkbox" data-trip="${k}"${t[k] ? ' checked' : ''}${dis}> ${esc(label)}</label>`;
    const num = (k, label, lo, hi, step, unit) => this._row(label, `<span class="tr-n"><input type="number" data-trip="${k}" min="${lo}" max="${hi}" step="${step}" value="${esc(t[k] ?? '')}"${dis}> ${esc(unit)}</span>`);
    const people = ids('person'), cals = ids('calendar'), chosen = t.ev_plug_reminder_people || [];
    const d0 = this.data, cal = t.ev_calendar || '', dr = ((this._tripDraft || {})[c.id]) || {};
    // the link itself is never shown (it gives access to the calendar): only that it is set, and its host
    const urlHost = t.ev_calendar_url_host, urlSet = !!urlHost && dr.ev_calendar_url !== '';
    const urlOn = urlSet || !!dr.ev_calendar_url;
    const calSel = `<select data-trip="ev_calendar"${dis}><option value="">${esc(f.s('tr_none'))}</option>${cals.map(id => `<option value="${esc(id)}"${id === cal ? ' selected' : ''}>${esc(name(id))}</option>`).join('')}</select>`;
    const msg = (this._tripMsg || {})[c.id];
    return `<div class="gh" style="margin-top:12px">${esc(f.s('tr_title'))}</div><div class="tr">
      ${d0 && d0.live && d0.live.has_solar === false ? '' : `<div class="tr-h">${esc(f.s('tr_sm'))}</div>
      ${this._row(f.s('tr_sm_l'), `<select data-trip="ev_sun_mode"${dis}>${['standard', 'pure', 'hybrid'].map(k => `<option value="${k}"${k === (t.ev_sun_mode || 'standard') ? ' selected' : ''}>${esc(f.s('tr_sm_' + k))}</option>`).join('')}</select>`)}
      <div class="tr-p"><small>${esc(f.s('tr_sm_about_' + (t.ev_sun_mode || 'standard')))}</small></div>
      ${t.ev_sun_mode === 'pure' || t.ev_sun_mode === 'hybrid' ? num('ev_sun_back_s', f.s('tr_sm_back'), 0, 1800, 5, 's') + num('ev_sun_slack_w', f.s('tr_sm_slack'), 0, 500, 5, 'W') : ''}`}
      ${chk('ev_sun_past_goal', f.s('tr_sun'))}
      ${chk('ev_negative_charge', f.s('tr_negative'))}
      <div class="tr-h">${esc(f.s('tr_reminder'))}</div>
      ${chk('ev_plug_reminder', f.s('tr_reminder_on'))}
      ${t.ev_plug_reminder ? this._row(f.s('tr_time'), `<input type="time" data-trip="ev_plug_reminder_time" value="${esc(String(t.ev_plug_reminder_time || '21:00').slice(0, 5))}"${dis}>`) : ''}
      <div class="tr-h">${esc(f.s('tr_surplus'))}</div>
      ${chk('ev_surplus_notify', f.s('tr_surplus_on'))}
      ${t.ev_surplus_notify ? num('ev_surplus_notify_w', f.s('tr_surplus_w'), 100, 20000, 100, 'W') + num('ev_surplus_notify_kwh', f.s('tr_surplus_kwh'), 0.5, 50, 0.5, 'kWh') + `<div class="tr-p"><small>${esc(f.s('tr_surplus_about'))}</small></div>` : ''}
      ${t.ev_plug_reminder || t.ev_surplus_notify ? (people.length ? `<div class="tr-p"><small>${esc(f.s('tr_people'))}</small>${people.map(id => `<label class="tr-c"><input type="checkbox" data-trip-person="${esc(id)}"${chosen.includes(id) ? ' checked' : ''}${dis}> ${esc(name(id))}</label>`).join('')}</div>` : '') : ''}
      <div class="tr-h">${esc(f.s('tr_calendar'))}</div>
      ${cals.length ? this._row(f.s('tr_cal'), calSel) : `<div class="note">${esc(f.s('tr_no_cal'))}</div>`}
      ${this._row(f.s('tr_url'), `<input type="url" data-trip="ev_calendar_url" value="${esc(dr.ev_calendar_url || '')}" placeholder="${esc(urlSet ? f.s('tr_url_set', { h: urlHost }) : f.s('tr_url_ph'))}"${dis}>`)}
      <div class="tr-p"><small>${esc(dr.ev_calendar_url === '' ? f.s('tr_url_removed') : f.s('tr_url_about'))}</small>${urlSet && admin ? `<div><button class="btn" data-url-clear="${esc(c.id)}">${esc(f.s('tr_url_clear'))}</button></div>` : ''}</div>
      ${cal || urlOn ? this._row(f.s('tr_filter'), `<input type="text" data-trip="ev_calendar_filter" value="${esc(t.ev_calendar_filter || '')}" placeholder="${esc(f.s('tr_filter_ph'))}"${dis}>`)
        + num('ev_calendar_lead_min', f.s('tr_lead'), 0, 240, 5, 'min')
        + chk('ev_calendar_distance', f.s('tr_distance'))
        + (t.ev_calendar_distance ? chk('ev_calendar_route', f.s('tr_route')) : '')
        + (t.ev_calendar_distance ? this._geoHtml(c, t, f, admin) + num('ev_trip_reserve_km', f.s('tr_reserve'), 0, 500, 5, 'km')
          + num('ev_consumption', f.s('tr_consumption'), 5, 50, 0.5, 'kWh/100 km') : '') : ''}
      ${admin ? `<div class="tr-a"><button class="btn" data-trips-save="${esc(c.id)}"${this._tripBusy ? ' disabled' : ''}>${esc(f.s(this._tripBusy ? 'tr_saving' : 'tr_save'))}</button>${msg ? `<span class="note">${esc(msg)}</span>` : ''}</div>`
        : `<div class="note">${esc(f.s('tr_admin'))}</div>`}
    </div>`;
  }
  // the trips (calendar) settings; called from afterRender (one afterRender per class: a second one would replace it)
  _afterTrips() {
    const root = this.shadowRoot, d = this.data;
    const draft = id => { this._tripDraft = this._tripDraft || {}; return (this._tripDraft[id] = this._tripDraft[id] || {}); };
    const charger = el => { const sec = el.closest('.tr'); const b = sec && sec.querySelector('[data-trips-save]'); return b ? b.dataset.tripsSave : null; };
    root.querySelectorAll('.tr [data-trip], .tr [data-trip-person]').forEach(el => el.addEventListener('change', () => {
      const id = charger(el) || ((d && d.chargers && d.chargers[0]) || {}).id;
      if (!id) return;
      const ch = ((d && d.chargers) || []).find(x => x.id === id) || {}, dr = draft(id);
      if (el.dataset.tripPerson) {
        const cur = new Set(dr.ev_plug_reminder_people || (ch.trips_conf || {}).ev_plug_reminder_people || []);
        el.checked ? cur.add(el.dataset.tripPerson) : cur.delete(el.dataset.tripPerson);
        dr.ev_plug_reminder_people = [...cur];
      } else {
        const k = el.dataset.trip;
        if (el.type === 'number' && el.value === '') { delete dr[k]; setTimeout(() => this.rerender(), 300); return; } // emptied: as it was
        dr[k] = el.type === 'checkbox' ? el.checked : el.type === 'number' ? (el.value === '' ? null : Number(el.value))
          : el.type === 'time' ? (el.value ? el.value + ':00' : null) : el.value;
      }
      (this._tripMsg || {})[id] = '';
      // fields that show or hide others; a moment later, so a click on Save that left this field still lands
      if (el.type === 'checkbox' || el.type === 'url' || el.tagName === 'SELECT') setTimeout(() => this.rerender(), el.type === 'url' ? 300 : 0);
    }));
    // consent to look addresses up: asked, given, or withdrawn (all saved with Save)
    const geo = (attr, fn) => root.querySelectorAll(`[${attr}]`).forEach(b => b.addEventListener('click', () => {
      const id = b.getAttribute(attr); this._geoAsk = this._geoAsk || {}; fn(id, draft(id)); (this._tripMsg || {})[id] = ''; this.rerender();
    }));
    geo('data-url-clear', (id, dr) => { dr.ev_calendar_url = ''; });
    geo('data-geo-ask', id => { this._geoAsk[id] = true; });
    geo('data-geo-no', id => { this._geoAsk[id] = false; });
    geo('data-geo-yes', (id, dr) => { this._geoAsk[id] = false; dr.ev_calendar_geocode = true; dr._consent = true; });
    geo('data-geo-revoke', (id, dr) => { dr.ev_calendar_geocode = false; delete dr._consent; });
    root.querySelectorAll('[data-trips-save]').forEach(b => b.addEventListener('click', async () => {
      const id = b.dataset.tripsSave, values = Object.assign({}, (this._tripDraft || {})[id] || {});
      const consent = !!values._consent; delete values._consent;
      for (const k of Object.keys(values)) if (values[k] === null) delete values[k];
      const f = new Fmt(this._hass, d);
      this._tripMsg = this._tripMsg || {};
      if (!Object.keys(values).length) { this._tripMsg[id] = f.s('tr_nothing'); this.rerender(); return; }
      this._tripBusy = true; this.rerender();
      try {
        await this._hass.callWS({ type: 'homeems/charger_trips', charger_id: id, values, ...(consent ? { consent: true } : {}),
          ...(this.entryId ? { entry_id: this.entryId } : {}) });
        // what was changed meanwhile stays to be saved
        const left = this._tripDraft[id] || {};
        for (const k of Object.keys(values)) if (JSON.stringify(left[k]) === JSON.stringify(values[k])) delete left[k];
        delete left._consent;
        if (!Object.keys(left).length) delete this._tripDraft[id];
        this._tripMsg[id] = f.s('tr_saved');
      } catch (err) {
        this._tripMsg[id] = f.s('tr_error', { e: (err && (err.message || err.code)) || String(err) });
      } finally { this._tripBusy = false; this.rerender(); }
    }));
  }
}

// A compact charger card for a wall panel: state, state of charge against the target, when it is ready and what it
// costs, and the controls that matter day to day (mode, target, departure, pause) as large touch targets.
const CC_CSS = `
  .cc{display:flex;flex-direction:column;gap:12px;color:var(--a-ink);min-width:0}
  .cc .t1{display:flex;align-items:center;gap:10px;min-width:0}
  .cc .nm{flex:1;min-width:0;font-weight:600;font-size:1.05em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .cc .nm small{font-weight:500;color:var(--a-label);margin-left:6px;font-size:.85em}
  .cc .pl{display:inline-flex;align-items:center;gap:6px;font-size:.82em;font-weight:600;padding:4px 10px;border-radius:999px;background:var(--a-fill);white-space:nowrap;flex:none}
  .cc .pl i{width:8px;height:8px;border-radius:50%;background:currentColor}
  .cc .pl span{color:var(--a-ink)}
  .cc .soc{display:flex;align-items:baseline;gap:8px;font-variant-numeric:tabular-nums;min-width:0}
  .cc .soc .v{font-size:2.1em;font-weight:300;letter-spacing:-.035em;line-height:1}
  .cc .soc .g{color:var(--a-label);font-size:.9em;white-space:nowrap}
  .cc .inf{color:var(--a-label);font-size:.85em;margin-top:-4px;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .cc .cb{position:relative;height:8px;border-radius:4px;background:var(--a-fill)}
  .cc .cb i{position:absolute;left:0;top:0;bottom:0;border-radius:4px;transition:width .4s}
  .cc .cb b{position:absolute;top:-4px;bottom:-4px;width:2px;margin-left:-1px;background:var(--a-ink);border-radius:1px;opacity:.7}
  .cc .ctl{display:flex;align-items:flex-end;gap:8px 12px;flex-wrap:wrap}
  .cc .ctl label,.cc .ctl .grp{display:inline-flex;flex-direction:column;align-items:flex-start;gap:4px;font-size:.78em;color:var(--a-label)}
  .cc .ctl .grp>*,.cc .ctl label>*{font-size:1.28em}
  .cc .step button{height:40px;width:40px!important;font-size:1.2em}
  .cc .step span{min-width:50px;color:var(--a-ink);font-variant-numeric:tabular-nums}
  .cc .ctl input[type=time]{height:40px;box-sizing:border-box;font-size:1.28em;padding:4px 10px;border:none;background:var(--a-fill);border-radius:9px;color:var(--a-ink)}
  .cc .ctl .grp>.tv{color:var(--a-ink);font-weight:600;font-size:1.05em;line-height:40px;white-space:nowrap}
  .cc .ib{width:40px;height:40px;margin:-6px 0;border-radius:50%;border:none;background:var(--a-fill);color:var(--a-ink);display:grid;place-items:center;cursor:pointer;flex:none}
  .cc .ib.on{background:var(--a-orange);color:#fff}
  .cc .seg button{padding:10px 4px!important;font-size:.85em}
  .cc .off{color:var(--a-label);font-size:.88em}
  @media (prefers-reduced-motion:reduce){.cc .cb i{transition:none}}`;

class HomeEMSChargerCompactCard extends HomeEMSSingleCard {
  static getConfigForm() { return withCommon({ schema: [{ name: 'device', selector: { text: {} } }, { name: 'title', selector: { text: {} } }] }); }
  get css() { return super.css + CC_CSS; }
  body(d, f) {
    const c = pickDevice(d.chargers || [], this._config), sys = EV_SYS[this.dark ? 'dark' : 'light'];
    if (!c) return this._head(f.s('k_charger')) + this._missing(f);
    const e = (d.entities || {})[c.id] || {};
    const paused = !!Optim.pick(e.ev_paused, !!c.paused);
    const charging = evCharging(c, paused, d), starting = c.connected && !paused && !charging && !!c.starting;
    const giving = c.connected && !!(c.v2x && c.v2x.giving);
    const hold = evHold({ ...c, paused });
    const st = hold === 'offline' ? ['st_offline_l', sys.gray] : hold ? ['c_waits_tag', sys.orange] : !c.connected ? ['not_connected_t', sys.gray] : giving ? ['st_giving', sys.green] : paused ? ['ev_paused_l', sys.orange] : charging ? ['st_charging', sys.green]
      : starting ? ['st_starting_s', sys.green] : ['target_reached', 'full', 'car_full'].includes(c.reason) ? ['st_ready', sys.green] : ['connected_t', sys.blue];
    const pause = e.ev_paused && c.connected ? `<button class="ib${paused ? ' on' : ''}" data-act="toggle|${e.ev_paused}|${paused}" title="${esc(f.s(paused ? 'ev_resume' : 'ev_pause'))}" aria-label="${esc(f.s(paused ? 'ev_resume' : 'ev_pause'))}">${paused
      ? '<svg width="16" height="16" viewBox="0 0 14 14" aria-hidden="true"><path d="M3 1.5v11l9.5-5.5z" fill="currentColor"/></svg>'
      : '<svg width="16" height="16" viewBox="0 0 14 14" aria-hidden="true"><rect x="2.5" y="1.5" width="3" height="11" rx="1" fill="currentColor"/><rect x="8.5" y="1.5" width="3" height="11" rx="1" fill="currentColor"/></svg>'}</button>` : '';
    const name = this._config.title === false ? '' : esc(this._config.title || c.name);
    const head = `<div class="t1"><span class="nm">${name}${c.connected && c.car ? `<small>${esc(c.car)}</small>` : ''}</span>
      <span class="pl" style="color:${st[1]}"><i></i><span>${esc(f.s(st[0]))}${charging && c.power_w != null ? ' · ' + esc(f.kw(c.power_w)) : giving ? ' · ' + esc(f.kw(c.v2x.power_w)) : ''}</span></span>${pause}</div>`;
    // the target: in km (when the car's range is known and km is chosen), in %, or in kWh without a state of charge
    const kmOn = !!(c.km_ready && e.ev_target_unit && e.ev_target_km);
    const unit = kmOn ? Optim.pick(e.ev_target_unit, c.target_unit || 'percent') : 'percent';
    const src = c.has_calendar && e.ev_goal_source ? Optim.pick(e.ev_goal_source, c.goal_source || 'calendar') : 'fixed';
    const trip = src === 'calendar' && c.has_calendar ? c.trip : null;
    const byTrip = !!(trip && trip.km && c.goal_soc != null);  // the appointment sets the goal (its trip there and back)
    const tgtPct = byTrip ? c.goal_soc : unit === 'percent' && e.ev_target_soc ? Optim.pick(e.ev_target_soc, c.target_soc) : (c.goal_soc ?? c.target_soc);
    let target = '';
    if (unit === 'km' && kmOn) target = this._stepper(`${f._n0.format(c.target_km || 0)} km`, `num|${e.ev_target_km}|${c.target_km || 0}|10|10|1500`, v => `${f._n0.format(v)} km`, f.s('target_km_l'));
    else if (c.soc == null && e.ev_energy_target) target = this._stepper(`${f.n1(c.energy_target_kwh ?? 0)} kWh`, `num|${e.ev_energy_target}|${c.energy_target_kwh ?? 0}|1|0|200`, v => `${f.n1(v)} kWh`, f.s('target_kwh'));
    else if (e.ev_target_soc) target = this._stepper(f.pct(c.target_soc), `num|${e.ev_target_soc}|${c.target_soc}|5|0|100`, v => f.pct(v), f.s('target_soc'));
    // the state of charge with a bar to the target
    const soc = c.connected ? c.soc : null;
    const proj = c.connected ? evProjection(c, d) : null;
    const kw = s => ((s.loads || {})[c.id] || 0);
    const cost = c.connected ? chargeCost(c, d) : 0;
    const info = !c.connected ? '' : [
      proj && proj.ready && c.planned_kwh ? f.s('cc_ready', { t: f.when(proj.ready, d.now) })
        : c.next_start ? f.s('scr_plan_from', { t: f.when(c.next_start, d.now) }) : '',
      cost > 0.005 ? f.money(cost) : '',
    ].filter(Boolean).map(esc).join(' · ');
    const pctTgt = tgtPct != null && soc != null ? clamp(tgtPct, 0, 100) : null;
    const big = !c.connected ? `<div class="off">${esc(f.s('plug_in_hint'))}</div>`
      : `<div class="soc"><span class="v">${soc != null ? esc(f.pct(soc)) : c.session_kwh != null ? esc(f.n1(c.session_kwh)) + '<small style="font-size:.45em"> kWh</small>' : '—'}</span>
        ${pctTgt != null ? `<span class="g">→ ${esc(f.pct(pctTgt))}</span>` : ''}</div>
        ${soc != null ? `<div class="cb" role="img" aria-label="${esc(f.pct(soc))}${pctTgt != null ? ' → ' + esc(f.pct(pctTgt)) : ''}"><i style="width:${clamp(soc, 0, 100)}%;background:${paused ? sys.orange : sys.green}"></i>${pctTgt != null ? `<b style="left:${pctTgt}%"></b>` : ''}</div>` : ''}
        ${info ? `<div class="inf">${info}</div>` : ''}`;
    // the departure: from the calendar (shown), or the time to set
    const day = Optim.pick(e.ev_departure_day, c.departure_day || 'next');
    const dep = trip && trip.at ? `<span class="grp">${esc(f.s('dep'))} <span class="tv">${esc(f.when(trip.at, d.now))}</span></span>`
      : e.ev_departure ? `<label>${esc(f.s('dep'))}<input type="time" value="${esc(c.departure_time || (c.departure ? f.hm(c.departure) : ''))}" data-act="time|${e.ev_departure}"${day === 'none' ? ' disabled' : ''}></label>` : '';
    const ctl = target || dep ? `<div class="ctl">${target ? `<span class="grp">${esc(f.s(src === 'calendar' && c.has_calendar ? 'appt_fixed_l' : 'cc_target'))}${target}</span>` : ''}${dep}</div>` : '';
    const modes = e.ev_mode ? this._seg(EV_MODES.map(m => [m, f.s('e_' + m)]), c.mode, `select|${e.ev_mode}`) : '';
    // follow the calendar or a fixed target (only with a calendar set for this charger); with the calendar the
    // appointment the car charges for is shown, and the fixed target stays as the fallback
    const goalSeg = c.has_calendar && e.ev_goal_source
      ? this._seg([['calendar', f.s('goal_src_cal')], ['fixed', f.s('goal_src_fixed')]], src, `select|${e.ev_goal_source}`) : '';
    const appt = src === 'calendar' && c.has_calendar ? `<div class="inf">${esc(trip
      ? f.s('trip_v', { t: f.when(trip.start || trip.at, d.now), v: trip.title || '' }) + (c.goal_soc != null && trip.km ? ' · ' + f.pct(c.goal_soc) : '')
      : f.s('cc_no_appt'))}</div>` : '';
    return `<div class="cc">${head}${big}${modes}${goalSeg}${appt}${ctl}</div>`;
  }
  getCardSize() { return 3; }
}

class HomeEMSBatteryCard extends HomeEMSSingleCard {
  get css() { return super.css + BUDGET_CSS; }
  // several batteries: each with its charge and what it does now, and a switch to leave it out
  _membersHtml(b, d, f) {
    if (!b.members || b.members.length < 2) return '';
    return `<div class="sect">${esc(f.s('bats_t'))}</div>${b.members.map(m => {
      const ent = ((d.entities || {})[m.id] || {}).battery_used, w = m.power_w ?? m.setpoint_w ?? 0;
      const doing = !m.enabled ? f.s('bat_off') : m.online === false || m.soc == null ? f.s('bat_away') : Math.abs(w) < 15 ? f.s('fl_idle') : `${f.s(w > 0 ? 'fl_charging' : 'fl_discharging')} ${f.watt(Math.abs(w))}`;
      return `<div class="row"><span class="l">${esc(m.name)}</span><span style="display:inline-flex;align-items:center;gap:10px">${esc([m.soc != null ? f.pct(m.soc) : '', doing].filter(Boolean).join(' · '))}${ent ? this._toggle(ent, m.enabled, f.s('bat_use', { n: m.name })) : ''}</span></div>`;
    }).join('')}`;
  }
  static getConfigForm() { return withCommon({ schema: [{ name: 'title', selector: { text: {} } }, { name: 'hours', selector: { number: { min: 3, max: 72, mode: 'box' } } }] }); }
  body(d, f) {
    const b = d.battery, p = this.pal;
    if (!b) return this._head(f.s('battery')) + this._missing(f);
    const e = (d.entities || {})[b.id] || {}, slots = this._future(d);
    const kind = a => ['charge_grid', 'charge_solar'].includes(a) ? 'charge' : ['discharge', 'export'].includes(a) ? 'out' : null;
    // the next run of charging, discharging or selling
    let next = null;
    for (const s of planFollowed(b) ? slots : []) {
      if (!next) { if (kind(s.action)) next = { a: s.action, s: s.s, e: s.e }; }
      else if (s.action === next.a && Math.abs(s.s - next.e) < 1000) next.e = s.e;
      else break;
    }
    const pw = b.power_w || 0;
    const flow = Math.abs(pw) < 25 ? '' : `${f.s(pw > 0 ? 'charging' : 'discharging')} ${f.watt(Math.abs(pw))}`;
    const saving = b.cost != null && b.cost_without != null ? b.cost_without - b.cost : null, stored = batteryStored(b);
    return `${this._head(b.name, `<span class="k" style="font-size:.8em;color:var(--secondary-text-color)">${esc(f.s('m_' + b.mode))}</span>`)}<div class="one">
      <div class="big"><span class="v">${esc(f.pct(b.soc))}</span><span class="s">${esc(flow)}</span></div>
      ${batteryFigure(b, f, this.dark, p) || this._bar(b.soc, null, p.battery)}
      <div class="why">${esc(f.s('r_' + (b.reason || 'no_plan')))}${b.reserve_soc ? ' ' + esc(f.s('bat_reserve', { s: f.pct(b.reserve_soc) })) + '.' : ''}</div>
      ${this._membersHtml(b, d, f)}
      ${next ? this._row(f.s('next_up'), esc(`${f.s('a_' + next.a)} ${f.when(Math.max(next.s, d.now), d.now)}–${f.time(next.e)}`)) : ''}
      ${saving != null && saving > 0.005 ? this._row(f.s('saves_plan'), `<b>${esc(f.money(saving))}</b>`) : ''}
      ${(d.savings_battery ?? d.savings_total) ? this._row(f.s('savings'), esc(stored && stored.value >= 0.01
        ? f.s('sav_stored', { a: f.money(d.savings_battery ?? d.savings_total), v: f.money(stored.value) }) : f.money(d.savings_battery ?? d.savings_total))) : ''}
      ${b.charge_cost != null ? this._row(f.s('stored_cost'), esc(stored ? f.s('stored_v', { k: f.n1(stored.kwh) + ' kWh', v: f.money(stored.value), p: f.price(b.charge_cost) }) : f.price(b.charge_cost) + '/kWh')) : ''}
      ${effChart(b.efficiency, f, p)}
      <div class="sect">${esc(f.s('next_hours', { h: this.hours }))}</div>
      ${this._strip(d, f, slots, { val: s => s.soc == null ? null : s.soc / 100,
        color: s => s.action === 'charge_solar' ? p.solar : kind(s.action) === 'charge' ? p.battery : kind(s.action) === 'out' ? p.discharge : p.axis,
        key: [`<span><i class="sw" style="background:${p.battery}"></i>${esc(f.s('band_charge'))}</span>`, `<span><i class="sw" style="background:${p.solar}"></i>${esc(f.s('band_charge_sun'))}</span>`, `<span><i class="sw" style="background:${p.discharge}"></i>${esc(f.s('band_discharge'))}</span>`,
          `<span>${esc(f.s('bar_is_soc'))}</span>`] })}
      ${e.battery_mode ? this._seg(BATTERY_MODES.map(m => [m, f.s('m_' + m)]), b.mode, `select|${e.battery_mode}`) : ''}
      ${this._tradeRows(b, e, f)}
    </div>`;
  }
}

// The battery's efficiency against power: charging, discharging and the round trip, as the plan uses them.
class HomeEMSEfficiencyCard extends HomeEMSSingleCard {
  get slow() { return true; } // a chart: live values alone redraw it less often
  // details: the technical details (counters, plug, runs, the range found) and the efficiency test
  static getConfigForm() { return withCommon({ schema: [{ name: 'title', selector: { text: {} } }, { name: 'details', selector: { boolean: {} } }] }); }
  body(d, f) {
    const b = d.battery;
    if (!b || !b.efficiency) {
      if (this._config.hide_missing) { this.style.display = 'none'; return ''; }
      return this._head(this._config.title || f.s('eff_title')) + this._missing(f);
    }
    this.style.display = '';
    const e = b.efficiency, k = `em_hdr_${e.source || 'setting'}`;
    const plug = e.plug_check === 'one_way' ? `<div class="why" style="color:var(--warning-color,#f4b400)">⚠ ${esc(f.s('plug_one_way'))}</div>` : '';
    return `${this._head(this._config.title || f.s('eff_title'), `<span class="k" style="font-size:.8em;color:var(--secondary-text-color)">${esc(f.s(k))}</span>`)}
      <div class="one">${this._config.details
        ? this._fold('eff-chart', f.s('fold_eff'), `${effChart(e, f, this.pal, true)}${plug}${this._lifeRows(e, f)}`) + this._fold('eff-tests', f.s('fold_tests'), this._testRows(d, b, f))
        : `${effChart(e, f, this.pal, true)}${plug}${this._lifeRows(e, f)}${this._inPanel && (!this._hass.user || this._hass.user.is_admin) ? `<div class="btns"><button class="btn" id="effadv">${esc(f.s('mt_link'))} ›</button></div>` : ''}`}</div>`;
  }
  // what using the battery costs in lifetime, and how much of its capacity is left
  _lifeRows(e, f) {
    const out = [], w = e.wear, hs = e.health;
    if (w && w.cost > 0) out.push(`<div class="row"><span class="l">${esc(f.s('wear_title'))}${infoBtn('wear', f)}</span><span>${esc(f.s('wear_v', { v: f.price(w.cost) }))}</span></div>`
      + infoText('wear', esc(w.source === 'price' ? f.s('wear_from_price', { p: f.money(w.price), c: Math.round(w.cycles) }) : f.s('wear_from_setting')), 'font-size:.8em'));
    if (hs && hs.health != null) {
      const date = new Date(hs.since * 1000).toLocaleDateString(f.lang, { timeZone: f.tz });
      const bad = hs.warn;
      out.push(`<div class="row"><span class="l">${esc(f.s('health_title'))}${infoBtn('health', f)}</span><span${bad ? ' style="color:var(--warning-color,#f4b400)"' : ''}>${bad ? '⚠ ' : ''}${esc(f.s('health_v', { k: f.n1(hs.now_kwh), p: f.pct(hs.health * 100) }))}</span></div>`
        + infoText('health', esc(f.s('health_about', { s: f.n1(hs.start_kwh), t: date }) + (hs.trend_year != null ? ' ' + f.s('health_trend', { v: (hs.trend_year > 0 ? '+' : '') + f.n1(hs.trend_year * 100) }) : '')), 'font-size:.8em')
        + healthChart(hs.points, f, this.pal));
    }
    return out.join('');
  }
  // which efficiency the plan uses, learning from use, the test and what it measured
  _testRows(d, b, f) {
    const ents = (d.entities || {})[b.id] || {}, t = b.efficiency_test, e = b.efficiency || {};
    if (!ents.battery_efficiency_test) return '';
    const pc = v => v == null ? '–' : f.pct(v * 100), kwh = v => v == null ? '–' : `${f.n1(v)} kWh`;
    const kindName = () => f.s('em_roundtrip');
    const date = ms => new Date(ms * 1000).toLocaleDateString(f.lang, { timeZone: f.tz });
    const pts = list => (list || []).map(([w, v]) => w ? f.s('em_at', { v: pc(v), w: f.watt(w) }) : pc(v)).join(' · ');
    const results = e.test_results || {}, model = e.model, running = !!t && t.state === 'running', paused = !!t && t.state === 'paused';
    const info = [];
    // where the curve comes from now
    if (e.source === 'internet' && model) info.push(f.s('em_src_internet', { m: model.name, v: pts(model.points) }));
    else if (e.source === 'setting') info.push(f.s('em_src_setting', { m: e.device || '–' }));
    else if (e.source === 'manual') info.push(f.s('em_src_manual', { v: pts(e.table) }));
    else if (results[e.source]) info.push(f.s('em_src_test', { k: kindName(e.source), t: date(results[e.source].at) }));
    if (e.mode === 'manual') { if (!e.table) info.push(f.s('em_no_table')); }
    else if (e.mode && e.mode !== 'internet' && !results[e.mode]) info.push(f.s('em_not_tested', { k: kindName(e.mode) }));
    if (model && e.source !== 'internet') info.push(f.s('em_model', { m: model.name, v: pts(model.points) }));
    info.push(e.source === 'manual' ? f.s('em_learn_manual') : !e.learning ? f.s('em_learn_off') : e.learned_rt != null ? f.s('em_learn_on', { v: pc(e.learned_rt) }) : f.s('em_learn_wait'));
    // what the test measured
    const r = results.roundtrip;
    if (r) {
      const tot = r.total || {};
      info.push(f.s('em_res', { k: kindName(), t: date(r.at), p: f.n1(r.pct), v: pts(r.points), i: kwh(tot.in_kwh), o: kwh(tot.out_kwh), l: kwh(tot.lost_kwh), r: pc(tot.roundtrip) })
        + (r.complete ? '' : ' ' + f.s('em_partial')));
    }
    // how it was measured
    const runs = e.runs || [0, 0];
    const src = e.has_plug ? f.s('et_source_plug', { n: e.meter_runs || 0 }) : e.counters ? f.s('et_source_counter', { n: e.counter_runs || 0 }) : f.s('et_source_bat');
    info.push(f.s('et_runs', { c: runs[0], d: runs[1] }) + ' ' + src);
    if (e.has_plug) info.push(f.s('et_plug', { w: e.plug_w == null ? '–' : f.watt(e.plug_w), k: e.plug_kwh == null ? '–' : `${e.plug_kwh.toFixed(2)} kWh` }));
    if (e.counters) info.push(f.s('et_counters', { i: kwh(e.counters[0]), o: kwh(e.counters[1]) }));
    const rm = e.rt_meas, cs = e.counter_stats;
    if (rm) info.push(rm.roundtrip != null && rm.cycles
      ? f.s('et_rt_meas', { v: f.pct(rm.roundtrip * 100), n: rm.cycles, src: f.s(rm.source === 'plug' ? 'et_rt_src_plug' : 'et_rt_src_counter') })
      : f.s('et_rt_open', { src: f.s(rm.source === 'plug' ? 'et_rt_src_plug' : 'et_rt_src_counter'), i: kwh(rm.open && rm.open[0]), o: kwh(rm.open && rm.open[1]) }));
    if (cs && cs.roundtrip != null) info.push(f.s('et_counter_rt', { d: Math.round(cs.days), v: f.pct(cs.roundtrip * 100), i: kwh(cs.in_kwh), o: kwh(cs.out_kwh), s: kwh(cs.stored_kwh) }));

    const dur = s => { const m = Math.max(0, Math.round((s || 0) / 60)); return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`; };
    let status = '';
    if (running) status = f.s('et_running', { k: kindName(t.kind), n: t.step, m: t.steps, d: f.s(t.direction === 'charge' ? 'et_charge' : 'et_discharge'), w: f.watt(t.power_w),
      t: dur(t.step_s), l: dur(Math.max(t.left_s || 0, 60)) });
    else if (paused) status = f.s('et_paused', { k: kindName(t.kind), n: t.step, m: t.steps, l: dur(t.left_s) });
    else if (t && t.state === 'done') status = t.skipped ? f.s('et_done_skip', { n: t.skipped }) : f.s('et_done');
    else if (t && t.state === 'stopped') status = f.s('et_stopped');
    // how long the test takes with this battery (as the integration plans it)
    const pct = e.test_pct || 10, cap = b.capacity_kwh || 10, top = Math.min(e.max_charge_w || 0, e.max_discharge_w || 0) || 2500;
    const powers = [100, 350, 800, 2500, 3500].map(p => Math.round(Math.min(p, top))).reduce((a, w) => w >= 100 && a.every(x => Math.abs(w - x) > 50) ? [...a, w] : a, []);
    const part = w => cap * (pct + 0.5) / 100 / w * 3.6e6 + 60;  // seconds: kWh over W
    const hours = powers.reduce((a, w) => a + 2 * part(w), 0);
    const mode = ents.battery_efficiency_mode ? this._seg([['internet', f.s('em_internet')], ['roundtrip', f.s('em_roundtrip')], ['manual', f.s('em_manual')]], e.mode, `select|${ents.battery_efficiency_mode}`) : '';
    const learn = ents.battery_efficiency_learning ? `<button class="btn ${e.learning ? 'pri' : ''}" data-act="toggle|${ents.battery_efficiency_learning}|${!!e.learning}">${esc(f.s(e.learning ? 'em_learn_btn_on' : 'em_learn_btn_off'))}</button>` : '';
    const stepRow = (label, ent, v) => ent ? `<div class="row"><span class="l">${esc(f.s(label))}</span>${this._stepper(`${f.n1(v)}%`, `num|${ent}|${v}|1|2|20`, x => `${f.n1(x)}%`, f.s(label))}</div>` : '';
    const step = stepRow('em_step', ents.battery_test_step, pct);
    const startBtn = ent => ent ? `<button class="btn pri" data-test="${esc(ent)}" data-on="false" data-h="${Math.round(hours)}" data-n="${powers.length}">${esc(f.s('em_start_rt', { t: dur(hours) }))}</button>` : '';
    const runEnt = running || paused ? (ents.battery_efficiency_test) : null;
    const pauseBtn = running && ents.battery_test_pause ? `<button class="btn" data-act="press|${ents.battery_test_pause}">${esc(f.s('et_pause'))}</button>`
      : paused && ents.battery_test_resume ? `<button class="btn pri" data-act="press|${ents.battery_test_resume}">${esc(f.s('et_resume'))}</button>` : '';
    const btns = running || paused
      ? `${pauseBtn}<button class="btn" data-test="${esc(runEnt)}" data-on="true">${esc(f.s('et_stop'))}</button>`
      : startBtn(ents.battery_efficiency_test);
    return `<div class="row"><span class="l">${esc(f.s('em_title'))}${info.length > 1 ? infoBtn('eff_info', f) : ''}</span></div>${mode}
      ${e.mode === 'manual' ? this._tableEditor(e, f, top) : ''}
      <div class="btns">${e.mode === 'manual' ? '' : learn}</div>
      <div class="why" style="font-size:.8em">${esc(info[0] || '')}</div>
      ${info.length > 1 ? infoText('eff_info', info.slice(1).map(esc).join('<br>'), 'font-size:.8em') : ''}
      ${status ? `<div class="row"><span>${esc(status)}</span></div>` : ''}
      ${t && (running || paused || this._etShow) ? this._testMonitor(t, b, e, f) : ''}
      ${running || paused ? '' : `<div class="row"><span class="l">${esc(f.s('em_tests'))}${infoBtn('eff_tests', f)}</span></div>
      ${infoText('eff_tests', esc(f.s('et_about', { p: f.n1(pct) })), 'font-size:.8em')}${step}
      ${d.active === false ? `<div class="why" style="font-size:.8em">${esc(f.s('et_need_control'))}</div>` : ''}`}
      <div class="btns">${btns}${t && !running && !paused ? `<button class="btn" id="effshow">${esc(f.s(this._etShow ? 'et_hide' : 'et_show'))}</button>` : ''}${ents.battery_forget_efficiency ? `<button class="btn" id="efff" data-ent="${esc(ents.battery_forget_efficiency)}">${esc(f.s('et_forget'))}</button>` : ''}</div>`;
  }
  // the user's own round trip per power: rows of power (W) and percentage, saved to HomeEMS
  _tableEditor(e, f, top) {
    const sig = JSON.stringify(e.table || null);
    if (!this._tbl || (!this._tblDirty && this._tblSig !== sig)) {
      this._tblSig = sig;
      const curve = e.points || [];
      const at = w => { // the curve in use now, as a starting point
        if (!curve.length) return 80;
        let v = curve[0][1];
        for (const [pw, pv] of curve) if (pw <= w) v = pv;
        return Math.round(v * 1000) / 10;
      };
      this._tbl = e.table ? e.table.map(([w, v]) => ({ w: String(w), p: String(Math.round(v * 1000) / 10) }))
        : [...new Set([350, 800, 2500, top].map(w => Math.round(Math.min(w, top))))].filter(w => w > 0).map(w => ({ w: String(w), p: String(at(w)) }));
    }
    const rows = this._tbl.map((r, i) => `<tr><td><input type="number" inputmode="numeric" min="1" step="1" data-tw="${i}" value="${esc(r.w)}" style="width:7em"></td>
      <td><input type="number" inputmode="decimal" min="30" max="100" step="0.1" data-tp="${i}" value="${esc(r.p)}" style="width:6em"></td>
      <td><button class="btn" data-tdel="${i}" title="${esc(f.s('em_tbl_del'))}" aria-label="${esc(f.s('em_tbl_del'))}">×</button></td></tr>`).join('');
    const msg = this._tblMsg;
    if (this._hass.user && !this._hass.user.is_admin) return `<div class="why" style="font-size:.8em">${esc(f.s('tr_admin'))}</div>`;
    return `<div class="why" style="font-size:.8em">${esc(f.s('em_tbl_about'))}</div>
      <table class="ettab tbled"><thead><tr><th>${esc(f.s('em_tbl_w'))}</th><th>${esc(f.s('em_tbl_p'))}</th><th></th></tr></thead><tbody>${rows}</tbody></table>
      <div class="btns"><button class="btn" id="tbladd"${this._tbl.length >= 20 ? ' disabled' : ''}>${esc(f.s('em_tbl_add'))}</button><button class="btn pri" id="tblsave">${esc(f.s('em_tbl_save'))}</button>${e.table ? `<button class="btn" id="tblclear">${esc(f.s('em_tbl_clear'))}</button>` : ''}</div>
      ${msg ? `<div class="why" style="font-size:.85em${msg.bad ? ';color:var(--error-color,#db4437)' : ''}">${esc(msg.text)}</div>` : ''}`;
  }
  async _saveTable(points, f) {
    try {
      await this._hass.callWS({ type: 'homeems/battery_table', points, ...(this.entryId ? { entry_id: this.entryId } : {}) });
      this._tblDirty = false;
      this._tbl = null;
      this._tblMsg = { text: f.s(points.length ? 'em_tbl_saved' : 'em_tbl_cleared') };
      Store.fetch(this._hass, this.entryId);
    } catch (err) {
      this._tblMsg = { bad: true, text: err && err.code === 'invalid_format' ? f.s('em_tbl_bad') : f.s('tr_error', { e: (err && (err.message || err.code)) || String(err) }) };
    }
    this.rerender();
  }
  // what the test does now, part by part, and its trace
  _testMonitor(t, b, e, f) {
    const running = t.state === 'running', pc = v => `${f.n1(v)}%`;
    const out = [];
    if (running) {
      let now = f.s('et_now', { soc: b.soc == null ? '—' : pc(b.soc), sp: f.watt(b.setpoint_w ?? 0), bw: b.power_w == null ? '—' : f.watt(b.power_w) });
      if (e.has_plug && e.plug_w != null) now += f.s('et_now_plug', { pw: f.watt(e.plug_w) });
      out.push(`<div class="row"><span>${esc(now)}</span></div>`);
      const cur = (t.rows || []).find(r => r.state === 'current');
      if (cur && cur.phase === 'measure' && cur.done_pct != null)
        out.push(`<div class="etbar"><i style="width:${Math.min(100, cur.done_pct / t.pct * 100).toFixed(0)}%"></i></div>`);
    }
    const steps = t.rows || [], cur = steps.findIndex(r => r.state === 'current');
    const rows = steps.map((r, i) => {
      const ico = { paused: '⏸', no_response: '–', measured: '✓', measured_low: '≈', soc_limit: '■', too_slow: '⧗', no_data: '✕', current: '▶', pending: '', stopped: '■' }[r.state] ?? '';
      let st;
      if (r.state === 'current') st = r.phase === 'wait' ? f.s('et_s_wait', { s: r.phase_s ?? 0 }) : r.phase === 'start' ? f.s('et_s_start')
        : f.s('et_s_progress', { a: f.n1(r.done_pct ?? 0), b: f.n1(t.pct), m: Math.round((r.phase_s || 0) / 60) });
      else if (r.state === 'measured_low') st = f.s('et_s_measured_low', { w: f.watt(r.got_w) });
      else st = r.state === 'pending' ? '' : f.s(`et_s_${r.state}`);
      const got = r.kwh != null ? `${f.n1(r.kwh * 1000)} Wh${r.delta ? ` / ${f.n1(r.delta)}%` : ''}` : '—';
      return `<tr class="${r.state}"${i === cur ? ' id="etcur"' : ''}><td class="ico">${ico}</td><td>${esc(f.s(r.dir > 0 ? 'et_charge' : 'et_discharge'))} ${esc(f.watt(r.w))}</td><td>${esc(got)}</td><td class="res">${esc(st)}</td></tr>`;
    }).join('');
    const pairs = (t.pairs || []).map(p => f.s('em_at', { v: f.pct(p.roundtrip * 100), w: f.watt(p.got_w) })).join(' · ');
    return `<div class="sect" style="font-size:.78em;text-transform:uppercase;letter-spacing:.05em;color:var(--secondary-text-color);margin:8px 0 2px">${esc(f.s('et_monitor'))}</div>
      ${out.join('')}${pairs ? `<div class="why" style="font-size:.85em">${esc(f.s('et_pairs', { v: pairs }))}</div>` : ''}
      <div class="etwrap"><table class="ettab"><thead><tr><th></th><th>${esc(f.s('et_col_step'))}</th><th>${esc(f.s('et_col_got'))}</th><th>${esc(f.s('et_col_state'))}</th></tr></thead><tbody>${rows}</tbody></table></div>
      ${effTestChart(t, f, this.pal)}`;
  }
  afterRender(d, f) {
    super.afterRender(d, f);
    wireEffTestCharts(this.shadowRoot, f, this.pal);
    const adv = this.shadowRoot.getElementById('effadv'), show = this.shadowRoot.getElementById('effshow');
    if (adv) adv.addEventListener('click', () => navTo(this, { tab: 'settings', sel: 'tests:battery' }));
    if (show) show.addEventListener('click', () => { this._etShow = !this._etShow; this.rerender(); });
    const wrap = this.shadowRoot.querySelector('.etwrap'), cur = this.shadowRoot.getElementById('etcur');
    // every refresh draws the table anew: keep where it was scrolled to, or follow the running step
    if (wrap) {
      if (cur && !this._etScrolled) wrap.scrollTop = Math.max(0, cur.getBoundingClientRect().top - wrap.getBoundingClientRect().top - wrap.clientHeight / 2);
      else if (this._etTop != null) wrap.scrollTop = this._etTop;
      this._etTop = wrap.scrollTop;
      wrap.addEventListener('scroll', () => { this._etTop = wrap.scrollTop; }, { passive: true });
    }
    // the user scrolls the table themselves: leave it for a while (programmatic scrolling fires no wheel or touch)
    const hold = () => { this._etScrolled = true; clearTimeout(this._etT); this._etT = setTimeout(() => { this._etScrolled = false; }, 30000); };
    if (wrap) for (const ev of ['wheel', 'touchstart', 'pointerdown']) wrap.addEventListener(ev, hold, { passive: true });
    // the own efficiency table: typing changes the draft only, the buttons change rows or save
    for (const inp of this.shadowRoot.querySelectorAll('input[data-tw],input[data-tp]')) inp.addEventListener('input', () => {
      const i = Number(inp.dataset.tw ?? inp.dataset.tp);
      if (!this._tbl || !this._tbl[i]) return;
      this._tbl[i][inp.dataset.tw != null ? 'w' : 'p'] = inp.value;
      this._tblDirty = true;
      this._tblMsg = null;
    });
    for (const btn of this.shadowRoot.querySelectorAll('button[data-tdel]')) btn.addEventListener('click', () => {
      this._tbl.splice(Number(btn.dataset.tdel), 1);
      this._tblDirty = true;
      this.rerender();
    });
    const tadd = this.shadowRoot.getElementById('tbladd'), tsave = this.shadowRoot.getElementById('tblsave'), tclr = this.shadowRoot.getElementById('tblclear');
    if (tadd) tadd.addEventListener('click', () => { this._tbl.push({ w: '', p: '' }); this._tblDirty = true; this.rerender(); });
    if (tsave) tsave.addEventListener('click', () => {
      const rows = this._tbl.filter(r => String(r.w).trim() !== '' || String(r.p).trim() !== '');
      const pts = rows.map(r => [Number(String(r.w).replace(',', '.')), Number(String(r.p).replace(',', '.'))]);
      const ws = pts.map(p => p[0]);
      if (!pts.length || pts.some(([w, p]) => !(w > 0) || !(p >= 30 && p <= 100)) || new Set(ws).size !== ws.length) {
        this._tblMsg = { bad: true, text: f.s('em_tbl_bad') };
        this.rerender();
        return;
      }
      this._saveTable(pts.sort((a, b) => a[0] - b[0]), f);
    });
    if (tclr) tclr.addEventListener('click', () => { if (window.confirm(f.s('em_tbl_clear_confirm'))) this._saveTable([], f); });
    const fb = this.shadowRoot.getElementById('efff');
    if (fb) fb.addEventListener('click', () => {
      if (window.confirm(f.s('et_forget_confirm'))) Store.act(this._hass, this.entryId, 'button', 'press', { entity_id: fb.dataset.ent });
    });
    for (const btn of this.shadowRoot.querySelectorAll('button[data-test]')) btn.addEventListener('click', async () => {
      const on = btn.dataset.on === 'true';
      if (!on && !window.confirm(f.s('et_confirm', { t: `${Math.round(Number(btn.dataset.h) / 3600)} h`, n: btn.dataset.n }))) return;
      await Store.act(this._hass, this.entryId, 'switch', on ? 'turn_off' : 'turn_on', { entity_id: btn.dataset.test });
      this.rerender();
    });
  }
}

class HomeEMSPriceCard extends HomeEMSSingleCard {
  get slow() { return true; } // a chart: live values alone redraw it less often
  static getConfigForm() { return withCommon({ schema: [{ name: 'title', selector: { text: {} } }, { name: 'hours', selector: { number: { min: 3, max: 72, mode: 'box' } } }, { name: 'window', selector: { number: { min: 0.5, max: 12, step: 0.5, mode: 'box' } } }] }); }
  get hours() { return clamp(Number(this._config.hours) || 24, 3, 72); }
  body(d, f) {
    const slots = this._future(d).filter(s => s.ip != null), ramp = PRICE_RAMP[this.dark ? 'dark' : 'light'];
    if (!slots.length) return this._head(f.s('price_title')) + `<div class="empty">${esc(f.s('no_prices'))}</div>`;
    const ct = v => v == null ? '—' : f.cur === 'EUR' ? f._n0.format(v * 100) + ' ct' : f.price(v);
    const ct1 = v => v == null ? '—' : f.cur === 'EUR' ? f._n1.format(v * 100) + ' ct' : f.price(v);
    const lvl = priceLevel(allPrices(d)), now = d.import_price != null ? d.import_price : slots[0].ip;
    const ln = lvl(now), word = ln == null ? '' : ln <= 1 ? f.s('cheap') : ln >= 3 ? f.s('expensive') : f.s('normal');
    const lo = slots.reduce((a, s) => s.ip < a.ip ? s : a), hi = slots.reduce((a, s) => s.ip > a.ip ? s : a);
    const avg = slots.reduce((a, s) => a + s.ip, 0) / slots.length;
    const mn = Math.min(...slots.map(s => s.ip)), mx = Math.max(...slots.map(s => s.ip));
    // cheapest block of `window` hours in a row (handy for a washing machine)
    const winH = clamp(Number(this._config.window) || 3, 0.5, 12), n = Math.max(1, Math.round(winH * 3600000 / (slots[0].e - slots[0].s)));
    let best = null;
    for (let i = 0; i + n <= slots.length; i++) {
      const part = slots.slice(i, i + n);
      if (part.some((s, k) => k && Math.abs(s.s - part[k - 1].e) > 1000)) continue;
      const a = part.reduce((x, s) => x + s.ip, 0) / n;
      if (!best || a < best.a) best = { a, s: part[0].s, e: part[n - 1].e };
    }
    const chip = ln == null ? '' : `<span class="chip" style="background:${ramp[ln]}">${esc(word)}</span>`;
    return `${this._head(f.s('price_title'), chip)}<div class="one">
      <div class="big"><span class="v">${esc(ct(now))}</span><span class="s">${esc(f.s('per_kwh_now'))}${d.export_price != null ? ' · ' + esc(f.s('export_short')) + ' ' + esc(ct(d.export_price)) : ''}</span></div>
      ${this._strip(d, f, slots, { stripe: false, val: s => 0.12 + 0.88 * (mx > mn ? (s.ip - mn) / (mx - mn) : 0.5), color: s => ramp[lvl(s.ip)],
        tip: s => [`${ct1(s.ip)}/kWh`, ...(s.ep != null ? [`${f.s('export_short')} ${ct1(s.ep)}`] : [])],
        key: [`<span>${ramp.map(c => `<i class="sw" style="background:${c};width:8px;height:8px;border-radius:2px"></i>`).join('')} ${esc(f.s('cheap_exp'))}</span>`] })}
      ${this._row(f.s('cheapest'), esc(`${ct(lo.ip)} · ${f.when(lo.s, d.now)}`))}
      ${this._row(f.s('dearest'), esc(`${ct(hi.ip)} · ${f.when(hi.s, d.now)}`))}
      ${this._row(f.s('average'), esc(ct(avg)))}
      ${best ? this._row(f.s('best_block', { h: f.n1(winH) }), esc(`${f.when(best.s, d.now)}–${f.time(best.e)} · ${ct(best.a)}`)) : ''}
    </div>`;
  }
}

class HomeEMSApplianceCard extends HomeEMSSingleCard {
  static getConfigForm() { return withCommon({ schema: [{ name: 'device', selector: { text: {} } }, { name: 'title', selector: { text: {} } }, { name: 'hours', selector: { number: { min: 3, max: 72, mode: 'box' } } }] }); }
  get hours() { return clamp(Number(this._config.hours) || 24, 3, 72); }
  body(d, f) {
    const a = pickDevice(d.appliances || [], this._config), p = this.pal;
    if (!a) return this._head(f.s('k_appliance')) + this._missing(f);
    const e = (d.entities || {})[a.id] || {}, slots = this._future(d), busy = ['waiting', 'starting', 'running'].includes(a.status);
    const dur = a.duration_s ? `${Math.floor(a.duration_s / 3600)}:${String(Math.round(a.duration_s % 3600 / 60)).padStart(2, '0')} h` : '—';
    const main = a.status === 'waiting' && a.planned_start ? f.s('starts_at', { t: f.when(a.planned_start, d.now) })
      : a.status === 'running' ? f.s('s_running') : f.s('s_' + a.status);
    const save = a.status === 'waiting' && a.planned_cost != null && a.cost_if_now != null ? a.cost_if_now - a.planned_cost : null;
    const ready = e.appliance_finish_by ? `<input type="datetime-local" value="${esc(f.local(a.finish_by))}" data-act="datetime|${e.appliance_finish_by}">` : esc(f.when(a.finish_by, d.now));
    return `${this._head(a.name, `<span class="chip" style="background:${busy ? p.devices : 'var(--disabled-text-color,#9e9e9e)'}">${esc(f.s('s_' + a.status))}</span>`)}<div class="one">
      <div class="big"><span class="v" style="font-size:1.3em">${esc(main)}</span><span class="s">${a.message ? esc(f.has('am_' + a.message) ? f.s('am_' + a.message) : a.message) : ''}</span></div>
      ${this._row(f.s('ready_by_l'), ready)}
      ${this._row(f.s('duration'), esc(dur))}
      ${a.energy_kwh ? this._row(f.s('energy'), esc(f.n1(a.energy_kwh) + ' kWh')) : ''}
      ${a.status === 'waiting' && a.planned_cost != null ? this._row(f.s('cost_l'), esc(`${f.money(a.planned_cost)}${a.cost_if_now != null ? ' · ' + f.s('cost_now', { v: f.money(a.cost_if_now) }) : ''}`)) : ''}
      ${save != null && save > 0.005 ? `<div class="why">${esc(f.s('saves_v', { v: f.money(save) }))}</div>` : ''}
      <div class="sect">${esc(f.s('next_hours', { h: this.hours }))}</div>
      ${this._strip(d, f, slots, { val: s => ((s.loads || {})[a.id] || 0) > 0 ? 1 : null, color: () => p.devices, mark: a.finish_by,
        key: [`<span><i class="sw" style="background:${p.devices}"></i>${esc(f.s('planned_run'))}</span>`, a.finish_by ? `<span>▏${esc(f.s('ready_by'))} ${esc(f.time(a.finish_by))}</span>` : ''] })}
      <div class="btns">${e.appliance_schedule && !busy ? `<button class="btn pri" data-act="press|${e.appliance_schedule}">${esc(f.s('plan_run'))}</button>` : ''}
        ${e.appliance_cancel && busy ? `<button class="btn" data-act="press|${e.appliance_cancel}">${esc(f.s('cancel'))}</button>` : ''}</div>
      ${e.appliance_auto_schedule ? this._row(f.s('auto_plan'), this._toggle(e.appliance_auto_schedule, this._isOn(e.appliance_auto_schedule), f.s('auto_plan'))) : ''}
    </div>`;
  }
}


/* ======================================================================= energy flow (summary) */
// A house with what is configured around it; moving dashes show where the power goes. Below: where the use comes from now.
const FLOW_CSS = `
  .breathe{animation:breathe 4.8s cubic-bezier(.45,0,.55,1) infinite;will-change:opacity}
  @keyframes breathe{0%,100%{opacity:.32}50%{opacity:.72}}
  @keyframes smoke{0%{transform:translate(0,0) scale(.6);opacity:0}15%{opacity:.5}100%{transform:translate(9px,-26px) scale(2.4);opacity:0}}
  .smoke{animation:smoke 6s linear infinite;transform-box:fill-box;transform-origin:center}
  .fogrow{animation:fogdrift 40s ease-in-out infinite alternate}
  @keyframes fogdrift{from{transform:translateX(-18px)}to{transform:translateX(18px)}}
  @media (prefers-reduced-motion:reduce){.fogrow{animation:none}}
  @media (prefers-reduced-motion:reduce){.smoke{animation:none;opacity:.3}}
  @media (prefers-reduced-motion:reduce){.breathe{animation:none;opacity:.5}}
  .flow{overflow-anchor:none} .flow .scene{border-radius:14px;overflow:hidden;contain:layout paint;background:#22262e} .flow .scene.day{background:#d3e8f8}
  .flow .status:empty{display:none}
  :host([hero]) ha-card{padding:0;overflow:hidden} :host([hero]) .flow .scene{border-radius:inherit}
  .flow svg{width:100%;height:auto;display:block}
  .flow .status{display:flex;flex-direction:column;gap:12px;margin-top:14px}
  .flow .si .sh{font-weight:600;font-size:1em;color:var(--primary-text-color)}
  .flow .si .sp{color:var(--secondary-text-color);font-size:.92em;line-height:1.4;margin-top:2px}
  .flow .si .sm{color:var(--secondary-text-color);font-size:.82em;margin-top:3px;font-variant-numeric:tabular-nums}
`;
// The house picture for a light theme: every dark colour lifted (walls go near white, the roof and the ground a
// light grey, the dusk sky a pale blue), so its order stays: what was darker stays darker. Light colours (lamps,
// the cables' green, the sun) are left alone.
// The parts that carry the picture get their own daylight colour (a clear sky, grass, green trees, an anthracite
// roof, white walls): lifting alone made it all one grey-blue, as if in fog.
const DAY = {
  '#1b2029': '#7fb6e6', '#262c37': '#d3e8f8', // the plain sky (no weather entity): top, horizon
  '#33598a': '#5e9fdc', '#7b9cc0': '#cfe5f7', // a clear sky
  '#262a31': '#b4cf8f', '#1b1e23': '#8fb067', // grass
  '#1a1f22': '#5f8f4e', '#192019': '#4f7f40', // trees, bushes
  '#40454d': '#f4f5f7', '#2c2f35': '#e2e5ea', '#25282d': '#c9ced6', // walls: top, bottom, the end
  '#1a1c21': '#3e434c', '#3b4048': '#6a707a', // roof, its edge
  '#ffffff': '#e3e7ec', '#e9ecf0': '#cdd3da', '#c5cbd3': '#a9b1bc', // the home battery: top, front, side
  '#f4f5f7': '#f4f5f7', // the values in the labels: as they are
};
// ``keep``: colours chosen in the settings, also left alone
function lightScene(svg, keep = []) {
  const lift = hex => {
    if (keep.includes(hex)) return hex;
    const own = DAY[hex.toLowerCase()];
    if (own) return own;
    let h = hex.slice(1);
    if (h.length === 3) h = h.split('').map(c => c + c).join('');
    const [r, g, b] = [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16) / 255);
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2;
    const d = mx - mn, sat = d === 0 ? 0 : d / (1 - Math.abs(2 * l - 1));
    // near-white greys (the car, the battery, window frames) a shade darker, or they glare against the white
    // walls by day; pure white (text) stays
    if (l > 0.82 && l < 0.995 && sat < 0.25) {
      const k = (0.82 + (l - 0.82) * 0.45) / l;
      return '#' + [r, g, b].map(v => Math.round(v * k * 255).toString(16).padStart(2, '0')).join('');
    }
    if (l >= 0.4) return hex;
    let hue = 0;
    if (d) hue = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
    const L = Math.min(0.84, 0.3 + Math.max(0, l - 0.06) * 2.1), S = Math.min(1, sat * 1.1);
    const c = (1 - Math.abs(2 * L - 1)) * S, x = c * (1 - Math.abs((hue % 2 + 2) % 2 - 1)), m = L - c / 2;
    const k = Math.floor(((hue % 6) + 6) % 6);
    const [R, G, B] = [[c, x, 0], [x, c, 0], [0, c, x], [0, x, c], [x, 0, c], [c, 0, x]][k];
    return '#' + [R, G, B].map(v => Math.round((v + m) * 255).toString(16).padStart(2, '0')).join('');
  };
  return svg.replace(/#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b/g, lift);
}
/* ---- the weather above the house (flow card). Without a weather entity the sky stays the plain dusk. */
const WX_KIND = {
  'sunny': 'clear', 'clear-night': 'clear', 'windy': 'clear', 'partlycloudy': 'partly', 'windy-variant': 'partly',
  'cloudy': 'cloudy', 'exceptional': 'cloudy', 'fog': 'fog', 'rainy': 'rain', 'pouring': 'pour', 'hail': 'pour',
  'lightning': 'storm', 'lightning-rainy': 'storm', 'snowy': 'snow', 'snowy-rainy': 'sleet',
};
function weatherInfo(wx) {
  const k = WX_KIND[wx.state] || 'cloudy';
  return {
    k, clouds: { clear: 0, partly: 2, cloudy: 5, fog: 3, rain: 5, pour: 6, storm: 6, snow: 5, sleet: 5 }[k],
    grey: !['clear', 'partly'].includes(k), rain: { rain: 1, pour: 2, storm: 2, sleet: 1 }[k] || 0,
    snow: k === 'snow' || k === 'sleet', fog: k === 'fog', bolt: k === 'storm',
  };
}
// [top, bottom] of the sky
function weatherSky(wx) {
  if (!wx) return ['#1b2029', '#262c37'];
  const i = weatherInfo(wx);
  if (wx.night) return i.grey ? ['#16191e', '#22262d'] : ['#0f1522', '#232b3a'];
  return i.grey ? (i.rain === 2 ? ['#2e343d', '#48505b'] : ['#3a414c', '#59616c']) : ['#33598a', '#7b9cc0'];
}
// sun or moon, stars and clouds: behind the house
function weatherBack(wx, id) {
  const i = weatherInfo(wx), out = [], sx = 42, sy = -152;
  if (!i.grey && wx.night) {
    const stars = [[-70, -170], [-48, -150], [-20, -176], [8, -160], [70, -174], [96, -150], [120, -168], [150, -178], [176, -158],
      [214, -172], [238, -150], [262, -166], [-60, -128], [112, -132], [196, -136]];
    out.push(stars.map(([x, y], n) => `<circle cx="${x}" cy="${y}" r="${n % 3 ? 0.55 : 0.8}" fill="#e8ecf5" opacity="${n % 2 ? 0.45 : 0.75}"/>`).join(''));
  }
  if (!i.grey) {
    if (wx.night) {
      // in a mask black and white by name: lightScene changes only colours written as #hex
      out.push(`<mask id="${id('moon')}"><rect x="${sx - 12}" y="${sy - 12}" width="24" height="24" fill="white"/><circle cx="${sx + 4.5}" cy="${sy - 3}" r="7.2" fill="black"/></mask>`
        + `<g style="filter:drop-shadow(0 0 3px rgba(236,232,216,.5))"><circle cx="${sx}" cy="${sy}" r="8" fill="#ece8d8" mask="url(#${id('moon')})"/></g>`);
    } else {
      out.push(`<radialGradient id="${id('sun')}"><stop offset="0" stop-color="rgba(255,221,120,.55)"/><stop offset="1" stop-color="rgba(255,221,120,0)"/></radialGradient>`
        + `<circle cx="${sx}" cy="${sy}" r="26" fill="url(#${id('sun')})"/><circle cx="${sx}" cy="${sy}" r="8.5" fill="#ffd96b"/>`);
    }
  }
  const col = wx.night ? (i.grey ? '#3c424b' : '#5a6170') : i.grey ? (i.rain === 2 ? '#5c636e' : '#8a929e') : '#e6ebf1';
  const shade = wx.night ? 'rgba(0,0,0,.18)' : i.grey ? 'rgba(0,0,0,.14)' : 'rgba(120,140,170,.25)';
  const cloud = (cx, cy, s) => `<g style="filter:blur(.5px)">`
    + `<ellipse cx="${cx}" cy="${cy}" rx="${17 * s}" ry="${6.5 * s}" fill="${col}"/>`
    + `<ellipse cx="${cx - 8 * s}" cy="${cy - 3 * s}" rx="${8 * s}" ry="${6 * s}" fill="${col}"/>`
    + `<ellipse cx="${cx + 3 * s}" cy="${cy - 6 * s}" rx="${9 * s}" ry="${8 * s}" fill="${col}"/>`
    + `<ellipse cx="${cx}" cy="${cy + 3 * s}" rx="${15 * s}" ry="${3 * s}" fill="${shade}"/></g>`;
  const spots = [[62, -145, 0.85], [262, -160, 1.0], [-40, -166, 0.85], [168, -176, 1.1], [112, -158, 0.9], [8, -136, 0.7]];
  out.push(spots.slice(0, i.clouds).map(([x, y, s]) => cloud(x, y, s)).join(''));
  if (i.bolt) out.push('<path d="M182 -160 L175 -146 L181 -146 L174 -130" fill="none" stroke="#fff3b0" stroke-width="1.6" stroke-linejoin="round" style="filter:drop-shadow(0 0 3px #fff3b0)"/>');
  return out.join('');
}
// rain, snow and fog: in front of the house, under the labels. The drops are dashes moved by the flow
// animation; a dash pattern starts again on every sub-path, so each streak starts at its own height.
function weatherFront(wx, VB, id) {
  const i = weatherInfo(wx), out = [];
  let seed = 7;
  const rnd = () => (seed = (seed * 9301 + 49297) % 233280) / 233280;
  const top = VB[1] - 10, bot = VB[1] + VB[3] + 10;
  // many tracks, each with only a drop or two on it at a time: its own spacing, speed and starting point,
  // so the drops fall at random places instead of along a few lines. The spacings divide 1400 (where the
  // dash offset wraps), so the wrap does not show.
  const PERIODS = [100, 140, 175, 200, 280, 350];
  const tracks = (n, slant, len, speed, attrs) => {
    let out = '';
    for (let k = 0; k < n; k++) {
      const per = PERIODS[Math.floor(rnd() * PERIODS.length)], l = len * (0.7 + 0.6 * rnd());
      const x = VB[0] + rnd() * (VB[2] + 80), y0 = top - rnd() * per;
      const v = speed * (0.75 + 0.5 * rnd());
      out += `<path class="fl" data-k="wx${n}-${k}-${len}" data-v="${v.toFixed(1)}" d="M${x.toFixed(1)} ${y0.toFixed(1)} L${(x - slant * (bot - y0)).toFixed(1)} ${bot}" fill="none" stroke-linecap="round" stroke-dasharray="${l.toFixed(1)} ${(per - l).toFixed(1)}" ${attrs}/>`;
    }
    return out;
  };
  if (i.rain) {
    const heavy = i.rain === 2, col = wx.night ? 'rgba(160,180,205,.42)' : 'rgba(205,218,235,.55)';
    out.push(tracks(heavy ? 90 : 50, 0.18, heavy ? 8 : 6, heavy ? 60 : 42, `stroke="${col}" stroke-width=".65"`));
    out.push(tracks(heavy ? 60 : 34, 0.18, 4, heavy ? 44 : 30, `stroke="${col}" stroke-width=".4" opacity=".7"`));
  }
  if (i.snow) {
    out.push(tracks(55, 0.08, 0, 7, 'stroke="#f2f5f9" stroke-width="1.7" opacity=".85"'));
    out.push(tracks(45, 0.05, 0, 5, 'stroke="#f2f5f9" stroke-width="1.1" opacity=".6"'));
  }
  if (i.fog) {
    // low clouds: soft banks at a few heights, thicker near the ground, drifting slowly to and fro. Blurred with an
    // SVG filter (Safari ignores a CSS blur inside an SVG); each cloud's puffs are drawn solid and the cloud made
    // see-through as a whole, so where its puffs overlap it does not get thicker
    const c = wx.night ? '150,158,170' : '232,236,241', boost = wx.night ? 1 : 1.35;
    const fid = id('fog');
    out.push(`<filter id="${fid}" x="-30%" y="-80%" width="160%" height="260%"><feGaussianBlur stdDeviation="5"/></filter>`);
    const puff = (cx, cy, s) => {
      let g = `<ellipse cx="${cx.toFixed(1)}" cy="${(cy + 2 * s).toFixed(1)}" rx="${(30 * s).toFixed(1)}" ry="${(7 * s).toFixed(1)}"/>`;
      for (let n = 0; n < 4; n++) {
        const dx = (n - 1.5) * 13 * s + (rnd() - 0.5) * 6 * s, r = (7 + rnd() * 5) * s * (n === 1 || n === 2 ? 1.2 : 1);
        g += `<ellipse cx="${(cx + dx).toFixed(1)}" cy="${(cy - r * 0.35).toFixed(1)}" rx="${(r * 1.35).toFixed(1)}" ry="${r.toFixed(1)}"/>`;
      }
      return g;
    };
    // [height, size, opacity, how many]: from high and thin to low and a little thicker
    const rows = [[-124, 0.7, 0.12, 3], [-70, 0.85, 0.15, 3], [-14, 0.95, 0.18, 4], [40, 1.05, 0.22, 4]];
    rows.forEach(([y, s, a, n], r) => {
      const step = (VB[2] + 120) / n;
      const clouds = [];
      for (let k = 0; k < n; k++) clouds.push([VB[0] - 60 + (k + 0.2 + rnd() * 0.6) * step, y + (rnd() - 0.5) * 14, s * (0.8 + rnd() * 0.4)]);
      const op = Math.min(0.4, a * boost);
      const shade = wx.night ? '' : `<g fill="rgb(110,120,135)" opacity="${(op * 0.35).toFixed(2)}">${clouds.map(([x, cy, sc]) => `<ellipse cx="${x.toFixed(1)}" cy="${(cy + 5 * sc).toFixed(1)}" rx="${(30 * sc).toFixed(1)}" ry="${(5 * sc).toFixed(1)}"/>`).join('')}</g>`;
      out.push(`<g class="fogrow" style="animation-duration:${36 + r * 9}s;animation-delay:-${(r * 7) % 30}s${r % 2 ? ';animation-direction:alternate-reverse' : ''}"><g filter="url(#${fid})">${shade}`
        + clouds.map(([x, cy, sc]) => `<g fill="rgb(${c})" opacity="${op.toFixed(2)}">${puff(x, cy, sc)}</g>`).join('') + '</g></g>');
    });
  }
  return out.join('');
}

/* ---- more houses for the flow card, each drawn by itself: a modern villa, a barn house, a brick house with more
   detail, a cottage, pairs and rows in two styles, and an apartment. ``T`` holds the drawing tools of the card (projection, faces, cables,
   the car). Colours are given for the dusk and for the day: they are not worked out from each other as in the others. */
const EXTRA_HOUSES = { modern: { K: 15.5 }, barn: { K: 15.5 }, brick: { K: 14.5 }, apartment: { K: 11 },
  small: { K: 17 }, semi_brick: { K: 13.8 }, semi_modern: { K: 13.8 }, terraced_brick: { K: 12.6 }, terraced_modern: { K: 12.6 } };
// three puffs of smoke, each in its own place of the animation: drawing the card again does not start it anew
const chimneySmoke = (top, wx) => { const ms = Date.now() % 6000;
  return [0, 1, 2].map(k => `<circle class="smoke" cx="${top[0].toFixed(1)}" cy="${top[1].toFixed(1)}" r="${(2.6 + k * 0.4).toFixed(1)}" fill="${wx.night ? '#8f97a3' : '#c9ced6'}" filter="blur(1.5px)" style="animation-delay:${(-((ms + k * 2000) % 6000) / 1000).toFixed(2)}s"/>`); };
function extraHouse(style, T) {
  const { P, poly, path, box, cable, id, parts, lay, dark, lit, wx, snowy, snowRim, roller, carModel, hasSolar, solar, charger, charging, carHere, evW, evBack, b, bat, grid, use, C, VB, tint } = T;
  const put = (...x) => parts.push(...x), yw = -0.04;
  // a colour for the dusk and one for the day (as rgb(), which the lift of the other houses by day leaves alone)
  const c = (night, day) => { if (dark) return night; const n = parseInt(day.slice(1), 16); return `rgb(${n >> 16},${(n >> 8) & 255},${n & 255})`; };
  const grad = (name, from, to, dir = '0 0 0 1') => { const [x1, y1, x2, y2] = dir.split(' ');
    put(`<linearGradient id="${id(name)}" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"><stop offset="0" stop-color="${from}"/><stop offset="1" stop-color="${to}"/></linearGradient>`); return `url(#${id(name)})`; };
  const front = (x0, x1, z0, z1, fill, extra = '', y = -0.01) => poly([[x0, y, z0], [x1, y, z0], [x1, y, z1], [x0, y, z1]], fill, extra);
  const lines = (list, stroke, w, extra = '') => `<path d="${list.map(path).join(' ')}" fill="none" stroke="${stroke}" stroke-width="${w}"${extra}/>`;
  const range = (n, f) => Array.from({ length: n }, (_, k) => f(k));
  const glass = grad('xgl', c('#2b3644', '#7f9db8'), c('#171d26', '#3f5870'), '0 0 1 1'), warm = `url(#${id('win')})`;
  // glass in a frame, with a slanted gleam; ``n`` panes
  const glazing = (x0, x1, z0, z1, on, n = 1, frame = c('#0f1114', '#24282e'), y = -0.01) => {
    const w = x1 - x0, g = Math.min(w * 0.3, 0.9);
    return front(x0, x1, z0, z1, on ? warm : glass, '', y)
      + poly([[x0 + w * 0.12, y - 0.005, z0], [x0 + w * 0.12 + g, y - 0.005, z0], [Math.min(x1, x0 + w * 0.45 + g), y - 0.005, z1], [x0 + w * 0.45, y - 0.005, z1]], 'rgba(255,255,255,.09)')
      + lines([[[x0, y - 0.01, z0], [x1, y - 0.01, z0], [x1, y - 0.01, z1], [x0, y - 0.01, z1], [x0, y - 0.01, z0]], ...range(n - 1, k => [[x0 + w * (k + 1) / n, y - 0.01, z0], [x0 + w * (k + 1) / n, y - 0.01, z1]])], frame, 1.3);
  };
  const spill = (x, rx) => { const p = P(x, -1.1, 0); return lit ? `<ellipse cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" rx="${rx}" ry="6" fill="url(#${id('spill')})"/>` : ''; };
  const soft = (pts, a, blur = 2) => poly(pts, `rgba(0,0,0,${a})`, ` filter="blur(${blur}px)"`);
  // solar panels on a face given by at(u, v) with u, v from 0 to 1
  const cells = grad('xpv', c('#2a3554', '#33497c'), c('#141a2a', '#1b2a50'), '0 0 1 1');
  const panels = (at, cols, rows, gap = 0.03) => {
    let out = '';
    for (let r = 0; r < rows; r++) for (let q = 0; q < cols; q++) {
      const u0 = (q + gap) / cols, u1 = (q + 1 - gap) / cols, v0 = (r + gap) / rows, v1 = (r + 1 - gap) / rows, um = (u0 + u1) / 2;
      out += poly([at(u0, v0), at(u1, v0), at(u1, v1), at(u0, v1)], cells, ` stroke="${c('#46506a', '#8b98b5')}" stroke-width=".5"`)
        + lines([[at(um, v0), at(um, v1)], ...[0.33, 0.67].map(k => [at(u0, v0 + (v1 - v0) * k), at(u1, v0 + (v1 - v0) * k)])], 'rgba(170,190,230,.16)', 0.35);
    }
    return out + poly([at(0.02, 0.5), at(0.3, 0.02), at(0.5, 0.02), at(0.02, 0.98)], 'rgba(255,255,255,.05)');
  };
  // what every house has: the box where the lines meet, the battery, the charger with the car, the lines themselves.
  // e: { j: [x, z] box, sun: points above it, use: points to the window, grid: points, bat: [x, z], ev: [x, z], car: [x0, x1, nose y] }
  const energy = (e, s = 1) => {
    const [jx, jz] = e.j, jw = 0.5 * s, jh = 0.7 * s, m = jx + jw / 2, mz = jz + jh / 2;
    if (hasSolar) put(cable([...e.sun(m), [m, yw, jz + jh]], solar, false, tint.sun));
    put(cable(e.use(jx + jw, mz), use, false, tint.house), cable([[m, yw, jz], ...e.grid(m)], grid || 0, (grid || 0) > 0, tint.grid));
    if (b) {
      const [bx, bz] = e.bat, bw = 0.85 * s, bh = 1.75 * s, bm = bx + bw / 2, left = bx < jx;
      put(cable([[left ? jx : jx + jw, yw, jz + jh * 0.25], [left ? bx + bw : bx, yw, jz + jh * 0.25]], bat, bat < 0, tint.bat));
      put(soft([[bx - 0.1, -0.02, bz - 0.05], [bx + bw + 0.15, -0.02, bz - 0.05], [bx + bw + 0.15, -0.02, bz + bh], [bx, -0.02, bz + bh]], 0.3, 1.5));
      put(box(bx, bx + bw, -0.3 * s, 0, bz, bz + bh, { top: c('#ffffff', '#ffffff'), side: c('#b9c0c9', '#c3cad3'), front: grad('xbat', c('#dfe3e8', '#f3f5f7'), c('#f6f7f9', '#fdfdfe'), '0 0 1 0') }));
      const lv = clamp(b.soc || 0, 0, 100) / 100, zl = bz + 0.18 * s, hl = bh - 0.36 * s, yl = -0.31 * s;
      put(poly([[bx + 0.12 * s, yl, zl], [bx + 0.21 * s, yl, zl], [bx + 0.21 * s, yl, zl + hl], [bx + 0.12 * s, yl, zl + hl]], 'rgba(90,100,115,.35)'),
        poly([[bx + 0.12 * s, yl, zl], [bx + 0.21 * s, yl, zl], [bx + 0.21 * s, yl, zl + hl * lv], [bx + 0.12 * s, yl, zl + hl * lv]], '#49cf6a', ` style="filter:drop-shadow(0 0 2px ${C.line})"`));
      lay.bat = [P(bm, -0.3 * s, bz + (e.batTop ? bh : 0)), ...e.batAt];
    }
    put(box(jx, jx + jw, -0.14, 0, jz, jz + jh, { top: c('#6a7079', '#c5cad1'), side: c('#3d424a', '#9aa1ab'), front: c('#565c66', '#d9dde2') }));
    if (charger) {
      const [ex, ez] = e.ev, ew = 0.36 * s, eh = 0.75 * s;
      put(cable([[jx + (ex < jx ? 0 : jw), yw, jz + jh * 0.75], [ex + ew / 2, yw, jz + jh * 0.75], [ex + ew / 2, yw, ez + (ez > jz ? 0 : eh)]], charging ? evW : 0, evBack, tint.ev));
      put(box(ex, ex + ew, -0.2, 0, ez, ez + eh, { top: c('#3a3f47', '#4c525b'), side: c('#22262b', '#2c3138'), front: c('#2b3037', '#3b4048') }));
      put(poly([[ex + 0.07 * s, -0.21, ez + eh * 0.68], [ex + ew - 0.07 * s, -0.21, ez + eh * 0.68], [ex + ew - 0.07 * s, -0.21, ez + eh * 0.78], [ex + 0.07 * s, -0.21, ez + eh * 0.78]], charging ? '#7ee396' : '#8fb7ff'));
      lay.ev = [P(ex, -0.2, ez + eh / 2), ...e.evAt];
      if (carHere) T.later.push(() => carModel(...e.car, P(ex + ew / 2, -0.2, ez)));
    }
  };
  const gridOut = x => { const y = P(0, -1.2, 0)[1]; lay.grid = [[P(x, 0, 0)[0], y], 252, 46]; return m => [[P(m, yw, 0)[0], y], [P(x, 0, 0)[0], y]]; };
  // paving with joints, from the wall to the street
  const paving = (x0, x1, y1, fill, step = 1.2) => put(poly([[x0, 0, 0], [x1, 0, 0], [x1, y1, 0], [x0, y1, 0]], fill),
    lines([...range(Math.floor(-y1 / step), k => [[x0, -(k + 1) * step, 0], [x1, -(k + 1) * step, 0]]), ...range(Math.max(0, Math.round((x1 - x0) / 1.6) - 1), k => { const x = x0 + (k + 1) * (x1 - x0) / Math.round((x1 - x0) / 1.6); return [[x, 0, 0], [x, y1, 0]]; })], c('rgba(255,255,255,.05)', '#aab0b8'), 0.5));
  const grass = (x, y, n, hgt) => { const [px, py] = P(x, y, 0); let g = '';
    for (let k = 0; k < n; k++) { const a = (k / (n - 1) - 0.5) * 1.5, l = hgt * (0.75 + 0.25 * Math.cos(k * 2.4));
      g += `M${(px + a * 2).toFixed(1)} ${py.toFixed(1)} Q${(px + a * 4).toFixed(1)} ${(py - l * 0.7).toFixed(1)} ${(px + a * l * 0.75).toFixed(1)} ${(py - l).toFixed(1)} `; }
    return `<path d="${g}" fill="none" stroke="${c('#3b4a37', '#7f9b5a')}" stroke-width=".9" stroke-linecap="round"/>`; };

  // bricks and roof tiles in one of three colours, with the windows that belong to them; ``key`` keeps the patterns apart
  const masonry = (key, tone, clay) => {
    const mortar = c('#3b302c', '#cdbdb0'), xbr = 'xbr' + key, xti = 'xti' + key, bricks = { red: [['#4d352d', '#a65f47'], ['#573b31', '#b56b50'], ['#452f28', '#97533e'], ['#5e4136', '#bd765a']],
      brown: [['#3f332d', '#86685a'], ['#483a33', '#937363'], ['#382d28', '#785b4e'], ['#4e4038', '#9f7f6e']], yellow: [['#4f4635', '#c4a878'], ['#584e3b', '#cfb588'], ['#473f30', '#b59a6b'], ['#5f5541', '#d8c096']] }[tone].map(x => c(...x));
    put(`<pattern id="${id(xbr)}" width="12" height="6" patternUnits="userSpaceOnUse"><rect width="12" height="6" fill="${mortar}"/>`
      + [[0, 0, 5.6, 0], [6, 0, 5.6, 1], [-3, 3, 5.6, 2], [3, 3, 5.6, 3], [9, 3, 5.6, 2]].map(([x, y, w, k]) => `<rect x="${x}" y="${y}" width="${w}" height="2.6" fill="${bricks[k]}"/>`).join('') + '</pattern>'
      + `<pattern id="${id(xti)}" width="7" height="6" patternUnits="userSpaceOnUse"><rect width="7" height="6" fill="${clay ? c('#3a2621', '#a5553d') : c('#24272d', '#545b66')}"/><path d="M0 0 Q1.75 4.4 3.5 0 Q5.25 4.4 7 0" fill="none" stroke="${clay ? c('#241613', '#7a3a29') : c('#15171b', '#363c45')}" stroke-width="1.1"/><path d="M3.5 1 V6" stroke="${clay ? c('#4a312a', '#c07054') : c('#30343b', '#6d7581')}" stroke-width=".6"/></pattern>`);
    const brick = `url(#${id(xbr)})`, tiles = `url(#${id(xti)})`, white = c('#a3a8af', '#f4f4f1'), stone = c('#777c84', '#dcd8d0');
    const shade = grad('xsh' + key, 'rgba(255,255,255,.07)', 'rgba(0,0,0,.24)'), shadeR = grad('xrs' + key, 'rgba(0,0,0,.26)', 'rgba(255,255,255,.08)');
    const wall = (a, extra = 0) => poly(a, brick) + poly(a, shade) + (extra ? poly(a, `rgba(0,0,0,${extra})`) : '');
    // windows with a white frame, a row of upright bricks above and a stone sill below
    const window_ = (a, z, zt, x, on, n) => {
      const w = x - a;
      return front(a - 0.08, x + 0.08, zt, zt + 0.32, bricks[2]) + lines(range(Math.round(w / 0.17), k => [[a + k * 0.17, -0.02, zt], [a + k * 0.17, -0.02, zt + 0.32]]), mortar, 0.5)
        + front(a - 0.05, x + 0.05, z - 0.03, zt + 0.02, 'rgba(0,0,0,.35)') + glazing(a, x, z, zt, on, n, white) + lines([[[a, -0.03, zt - (zt - z) * 0.28], [x, -0.03, zt - (zt - z) * 0.28]]], white, 1)
        + box(a - 0.15, x + 0.15, -0.14, 0, z - 0.16, z - 0.02, { top: stone, side: stone, front: stone }) + lines([[[a - 0.15, -0.15, z - 0.17], [x + 0.15, -0.15, z - 0.17]]], 'rgba(0,0,0,.35)', 0.8);
    };
    return { brick, tiles, white, stone, shadeR, wall, window_ };
  };
  // round shrubs with light on top
  const shrub = (x, y, r) => { const p = P(x, y, 0); return `<ellipse cx="${p[0].toFixed(1)}" cy="${(p[1] - r * 0.7).toFixed(1)}" rx="${r}" ry="${r * 0.85}" fill="${c('#1f2c20', '#4c7440')}"/><ellipse cx="${(p[0] - r * 0.25).toFixed(1)}" cy="${(p[1] - r * 1.05).toFixed(1)}" rx="${r * 0.6}" ry="${r * 0.4}" fill="${c('#2c3d2c', '#6e9958')}" opacity=".8"/>`; };
  // from the chimney when it is cold
  const smoke = (x, y, z) => { if (wx && wx.cold) put(...chimneySmoke(P(x, y, z), wx)); };

  if (style === 'modern') {
    // white below, dark above and standing out over the glass; flat roofs, the panels on the upper one
    const wall = grad('xw', c('#4a4f57', '#fbfbfa'), c('#33373e', '#e3e5e7')), upper = grad('xu', c('#2c3037', '#5b626c'), c('#1d2025', '#454b54'));
    const wood = grad('xwood', c('#5b4330', '#c08f5f'), c('#38291d', '#9d6f45'), '0 0 1 0');
    paving(0.2, 5, -7, grad('xpav', c('#2c3037', '#cdd1d6'), c('#23262c', '#b9bec5')));
    put(soft([[-0.4, -0.6, 0], [15.6, -0.6, 0], [15.9, 0.6, 0], [0, 0.6, 0]], 0.35, 3));
    put(box(5.4, 15.2, -1.7, 0, 0, 0.12, { top: c('#3b4047', '#dfe2e5'), side: c('#24272c', '#b5bac0'), front: c('#2a2d33', '#c2c7cd') })); // terrace
    put(box(0, 15, 0, 6, 0, 3, { top: c('#30343a', '#cfd3d8'), side: c('#2b2f35', '#cdd1d6'), front: wall }));
    if (snowy) put(snowRim([0, 0, 3], [5, 0, 3], 4));
    // a wide dark door of slats, the deep windows with the light on
    put(front(0.5, 4.5, 0, 2.45, c('#24282e', '#4a515b')), lines(range(9, k => [[0.5, -0.02, 0.27 * (k + 1)], [4.5, -0.02, 0.27 * (k + 1)]]), 'rgba(0,0,0,.35)', 0.6));
    put(glazing(8, 14.6, 0.12, 2.75, lit, 4));
    if (lit) { // a lamp and a table behind the glass
      const l = P(11.8, 0, 2.0);
      put(`<path d="M${l[0].toFixed(1)} ${(l[1] - 11).toFixed(1)} V${l[1].toFixed(1)}" stroke="#3a2c1c" stroke-width=".6"/><path d="M${(l[0] - 6).toFixed(1)} ${(l[1] + 4).toFixed(1)} a6 5 0 0 1 12 0 z" fill="#fff3cf" style="filter:drop-shadow(0 0 4px #ffe2a8)"/>`,
        front(10.6, 13.0, 0.95, 1.03, '#4a3421'), front(10.8, 10.9, 0.12, 0.95, '#4a3421'), front(12.7, 12.8, 0.12, 0.95, '#4a3421'));
    }
    put(roller('down', 8, 14.6, 0.12, 2.75), spill(11.3, 58));
    // the upper volume with its shadow on the wall below it
    put(front(5, 15, 2.55, 3, 'rgba(0,0,0,.28)', '', -0.03));
    put(poly([[5, -0.9, 3], [15.8, -0.9, 3], [15.8, 0, 3], [5, 0, 3]], wood));
    put(box(5, 15.8, -0.9, 5.4, 3, 6, { top: c('#262a30', '#b9bec5'), side: c('#181b1f', '#3d434c'), front: upper }));
    put(front(10.8, 15.8, 3, 6, wood, '', -0.91), lines(range(24, k => [[10.8 + (k + 1) * 0.2, -0.92, 3], [10.8 + (k + 1) * 0.2, -0.92, 6]]), 'rgba(0,0,0,.3)', 0.5));
    put(glazing(5.7, 10.1, 3.5, 5.5, lit, 3, undefined, -0.91), glazing(12.0, 14.6, 3.5, 5.5, false, 2, undefined, -0.91));
    put(lines([[[5, -0.92, 6], [15.8, -0.92, 6]], [[5, -0.92, 3], [15.8, -0.92, 3]]], c('#4a505a', '#2f343b'), 1.6));
    for (const x of [6.5, 9, 11.5, 14]) { const p = P(x, -0.5, 3); put(`<ellipse cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" rx="2" ry=".8" fill="#fff0c8"${dark ? ' style="filter:drop-shadow(0 2px 3px #ffe2a8)"' : ''}/>`); }
    if (snowy) put(snowRim([5, -0.9, 6], [15.8, -0.9, 6], 4.5));
    if (hasSolar) for (const [y0, y1] of [[2.7, 4.7], [-0.2, 1.8]]) { // two rows, tilted, on the flat roof
      put(soft([[5.8, y0, 6], [15.2, y0, 6], [15.2, y1, 6], [5.8, y1, 6]], 0.3, 1.5));
      put(panels((u, v) => [5.8 + 9.4 * u, y0 + (y1 - y0) * v, 6.1 + 0.55 * v], 8, 1, 0.025));
    }
    lay.solar = [P(10.5, 0.8, 6.3), P(10.5, 0.8, 6.3)[0], -160]; lay.house = [P(13.2, 0, 1.6), 250, -70];
    energy({ j: [5.75, 1.3], sun: m => [[m, yw, 2.9]], use: (x, z) => [[x, yw, z + 0.55], [8, yw, z + 0.55]], grid: gridOut(14.6), bat: [6.6, 0.2], batAt: [118, 46], ev: [4.85, 0.95], evAt: [-30, -92], car: [1.5, 3.45, -5.6] });
    put(grass(5.6, -2.1, 9, 13), grass(15.6, -1.6, 9, 15), grass(-0.6, -0.7, 9, 14));
    if (snowy) put(snowRim([5.4, -1.7, 0.12], [15.2, -1.7, 0.12], 2.5));
  } else if (style === 'barn') {
    // black boards under a steep roof of folded metal, a gable of glass in the middle
    const W = 14.6, D = 6, h = 2.7, H = 7.5, o = 0.18, rz = y => h + (H - h) * y / (D / 2), S = (x, v) => [x, (D / 2) * v, rz((D / 2) * v)];
    const boards = grad('xb', c('#2b2d31', '#4a4d52'), c('#1c1d20', '#35383c')), roof = grad('xr', c('#1c1f24', '#5d646e'), c('#2a2e35', '#3f454e')), wood = c('#6a4c33', '#b98556');
    paving(0.2, 5.2, -7, grad('xpav', c('#2f3238', '#d4d0c8'), c('#24272c', '#beb9b0')), 0.9);
    put(soft([[-0.4, -0.7, 0], [15.2, -0.7, 0], [15.4, 0.5, 0], [0, 0.5, 0]], 0.38, 3));
    put(poly([[0, 0, 0], [0, D, 0], [0, D, h], [0, D / 2, H], [0, 0, h]], c('#17181b', '#2d3034')));
    put(lines(range(9, k => { const y = (k + 1) * 0.6; return [[0, y, 0], [0, y, y < 3 ? rz(y) : rz(6 - y)]]; }), 'rgba(255,255,255,.05)', 0.5));
    put(poly([[0, 0, 0], [W, 0, 0], [W, 0, h], [0, 0, h]], boards), lines(range(48, k => [[(k + 1) * 0.3, -0.01, 0], [(k + 1) * 0.3, -0.01, h]]), 'rgba(0,0,0,.35)', 0.5));
    put(poly([S(-o, 0), S(W + o, 0), S(W + o, 1), S(-o, 1)], roof), lines(range(24, k => [S(0.45 + k * 0.6, 0), S(0.45 + k * 0.6, 1)]), c('rgba(255,255,255,.07)', '#767e89'), 0.7));
    put(lines([[S(-o, 0), S(-o, 1), S(W + o, 1), S(W + o, 0), S(-o, 0)]], c('#3f444d', '#2b2f35'), 1.3));
    // the sliding door of wood, a plain window on the right
    put(front(0.7, 4.7, 0, 2.4, wood), lines(range(15, k => [[0.7 + (k + 1) * 0.25, -0.02, 0], [0.7 + (k + 1) * 0.25, -0.02, 2.4]]), 'rgba(0,0,0,.28)', 0.5), lines([[[0.4, -0.03, 2.5], [5.0, -0.03, 2.5]]], c('#4c525c', '#1f2226'), 1.6));
    put(glazing(12.3, 14, 0.9, 2.3, lit, 2));
    // the glass gable: frame of wood, lit behind
    const g0 = 8.1, g1 = 12, gm = (g0 + g1) / 2, gz = 6.7, gy = (gz - h) / (H - h) * D / 2;
    put(poly([[g0 - 0.25, -0.02, h - 0.1], [gm, -0.02, gz + 0.12], [gm, gy, gz + 0.12]], c('#23272d', '#4d545d')));
    const face = [[g0, -0.03, 0.05], [g1, -0.03, 0.05], [g1, -0.03, h], [gm, -0.03, gz], [g0, -0.03, h]];
    put(poly(face, lit ? warm : glass), poly([[g0 + 0.3, -0.035, 0.05], [g0 + 1.2, -0.035, 0.05], [gm + 0.5, -0.035, gz - 1.2], [gm - 0.1, -0.035, gz - 0.4]], 'rgba(255,255,255,.10)'));
    put(lines([[[g0, -0.04, h], [g1, -0.04, h]], [[gm, -0.04, 0.05], [gm, -0.04, gz]], ...[g0 + 0.98, g1 - 0.98].map(x => [[x, -0.04, 0.05], [x, -0.04, h + (gz - h) * 0.5]])], c('#15171a', '#2a2d31'), 1.2));
    put(lines([[face[0], face[4], face[3], face[2], face[1]]], wood, 2.6, ' stroke-linejoin="round"'));
    put(roller('down', g0, g1, 0.05, h), spill(gm, 40));
    if (snowy) put(snowRim(S(-o, 1), S(W + o, 1), 4.5), snowRim(S(-o, 0), S(g0, 0), 4), snowRim(S(g1, 0), S(W + o, 0), 3), snowRim([g0, -0.04, h], [gm, -0.04, gz], 3), snowRim([gm, -0.04, gz], [g1, -0.04, h], 3));
    if (hasSolar) put(panels((u, v) => S(0.5 + 6.6 * u, 0.14 + 0.72 * v), 6, 3, 0.012), panels((u, v) => S(11.7 + 2.5 * u, 0.42 + 0.46 * v), 2, 2, 0.012));
    if (snowy && hasSolar) put(snowRim(S(0.5, 0.86), S(7.1, 0.86), 3));
    lay.solar = [P(...S(3.8, 0.5)), 104, -160]; lay.house = [P(gm + 0.8, 0, 1.9), 250, -72];
    energy({ j: [5.95, 1.35], sun: m => [[m, yw, h]], use: (x, z) => [[x, yw, z + 0.5], [g0, yw, z + 0.5]], grid: gridOut(14.4), bat: [6.85, 0.15], batAt: [112, 46], ev: [5.2, 0.95], evAt: [-30, -88], car: [1.8, 3.75, -5.6] });
    put(grass(7.6, -0.7, 9, 11), grass(12.4, -0.8, 9, 12), grass(14.9, -0.8, 9, 14));
  } else if (style === 'brick') {
    // bricks, roof tiles, stone sills, a bay window and light and shade: closer to a real house
    const x0 = 5.2, x1 = 15.6, D = 6.4, h = 5.1, H = 8.5, o = 0.45, he = h - o * (H - h) / (D / 2), S = (x, v) => [x, -o + v * (D / 2 + o), he + v * (H - he)];
    const { brick, tiles, white, stone, shadeR, wall, window_ } = masonry('b', 'red');
    paving(0.5, 5, -7.5, grad('xpav', c('#33302f', '#b9a9a0'), c('#272524', '#a08f86')), 0.5);
    put(soft([[0, -0.7, 0], [16, -0.7, 0], [16.4, 0.6, 0], [0.4, 0.6, 0]], 0.42, 3));
    // the garage beside it under a flat roof
    put(wall([[0.4, 0.5, 0], [0.4, 5, 0], [0.4, 5, 2.9], [0.4, 0.5, 2.9]], 0.3), wall([[0.4, 0.5, 0], [x0, 0.5, 0], [x0, 0.5, 2.9], [0.4, 0.5, 2.9]]));
    put(front(0.9, 4.3, 0, 2.3, c('#6d727a', '#eceae4'), '', 0.48), lines([...range(5, k => [[0.9, 0.47, 0.46 * (k + 1)], [4.3, 0.47, 0.46 * (k + 1)]]), [[0.9, 0.47, 0], [0.9, 0.47, 2.3], [4.3, 0.47, 2.3], [4.3, 0.47, 0]]], c('#4a4e55', '#b9b5ac'), 0.8));
    put(box(0.2, x0, 0.3, 5.1, 2.9, 3.2, { top: c('#2c3036', '#8b9098'), side: c('#4c5159', '#c9c6bf'), front: white }));
    if (snowy) put(snowRim([0.2, 0.3, 3.2], [x0, 0.3, 3.2], 3.6));
    // the end wall, the front, the roof with its shade
    put(wall([[x0, 0, 0], [x0, D, 0], [x0, D, h], [x0, D / 2, H], [x0, 0, h]], 0.34), wall([[x0, 0, 0], [x1, 0, 0], [x1, 0, h], [x0, 0, h]]));
    put(front(x0, x1, 0, 0.35, c('#33363b', '#8d8a86'))); // the plinth
    const rf = [S(x0 - o, 0), S(x1 + o, 0), S(x1 + o, 1), S(x0 - o, 1)];
    put(front(x0, x1, h - 0.75, h, 'rgba(0,0,0,.30)', ` filter="blur(1.2px)"`), poly(rf, tiles), poly(rf, shadeR));
    put(lines([[S(x0 - o, 1), S(x1 + o, 1)]], c('#4b515b', '#434a54'), 2.4, ' stroke-linecap="round"'), lines([[S(x0 - o, 0), S(x1 + o, 0)]], white, 2.8), lines([[S(x0 - o, 0), S(x0 - o, 1)]], white, 2.2));
    // the chimney, on the ridge
    const chy = D / 2;
    put(wall([[13.6, chy - 0.35, H - 0.5], [13.6, chy + 0.35, H - 0.5], [13.6, chy + 0.35, H + 0.9], [13.6, chy - 0.35, H + 0.9]], 0.3), wall([[13.6, chy - 0.35, H - 0.5], [14.5, chy - 0.35, H - 0.5], [14.5, chy - 0.35, H + 0.9], [13.6, chy - 0.35, H + 0.9]]));
    put(box(13.5, 14.6, chy - 0.45, chy + 0.45, H + 0.9, H + 1.05, { top: stone, side: c('#5a5f66', '#b5b1a9'), front: stone }));
    if (snowy) put(snowRim(S(x0 - o, 1), S(x1 + o, 1), 4), snowRim(S(x0 - o, 0), S(x1 + o, 0), 5));
    put(window_(6, 3.15, 4.45, 7.9, lit, 2), window_(9.4, 3.15, 4.45, 11.3, false, 2), window_(12.8, 3.15, 4.45, 14.7, false, 2));
    put(roller('up1', 6, 7.9, 3.15, 4.45), roller('up2', 9.4, 11.3, 3.15, 4.45), roller('up3', 12.8, 14.7, 3.15, 4.45));
    // the front door under a small porch, a step before it
    put(front(9.3, 10.6, 0.2, 2.5, white), front(9.42, 10.48, 0.2, 2.4, c('#24382f', '#2f5d4a')), front(9.62, 10.28, 1.45, 2.15, lit ? warm : glass), front(9.62, 10.28, 0.5, 1.2, 'rgba(0,0,0,.16)'));
    const knob = P(10.36, -0.02, 1.2); put(`<circle cx="${knob[0].toFixed(1)}" cy="${knob[1].toFixed(1)}" r=".8" fill="#e0c27a"/>`);
    put(box(9.1, 10.8, -0.9, 0, 0, 0.18, { top: stone, side: c('#565b62', '#b0aca4'), front: c('#676c74', '#c4c0b8') }), box(9.05, 10.85, -0.75, 0, 2.62, 2.78, { top: c('#3a3f46', '#7a808a'), side: white, front: white }));
    if (snowy) put(snowRim([9.05, -0.75, 2.78], [10.85, -0.75, 2.78], 2.6));
    // the bay window with a small roof of its own
    const by0 = -0.75, bz = 2.55;
    put(box(11.6, 15, by0, 0, 0, 0.75, { top: stone, side: brick, front: brick }), box(11.6, 15, by0, 0, 0.75, bz, { top: white, side: glass, front: white }));
    put(glazing(11.75, 14.85, 0.85, bz - 0.12, lit, 3, white, by0 - 0.01), lines([[[11.75, by0 - 0.03, 2.0], [14.85, by0 - 0.03, 2.0]]], white, 1));
    put(poly([[11.4, by0 - 0.2, bz], [15.2, by0 - 0.2, bz], [14.9, 0, bz + 0.45], [11.7, 0, bz + 0.45]], tiles), lines([[[11.4, by0 - 0.2, bz], [15.2, by0 - 0.2, bz]]], white, 1.8), spill(13.3, 36));
    if (snowy) put(snowRim([11.4, by0 - 0.2, bz], [15.2, by0 - 0.2, bz], 2.8));
    if (hasSolar) put(poly([S(6.1, 0.1), S(12.9, 0.1), S(12.9, 0.92), S(6.1, 0.92)], 'rgba(0,0,0,.35)', ' filter="blur(1.5px)"'), panels((u, v) => S(6.2 + 6.6 * u, 0.13 + 0.76 * v), 6, 2, 0.015));
    lay.solar = [P(...S(9.5, 0.55)), P(...S(9.5, 0.55))[0], -162]; lay.house = [P(14, by0, 1.5), 250, -66];
    energy({ j: [6.2, 1.25], sun: m => [[m - 0.72, yw, h - 0.3], [m - 0.72, yw, 2.5], [m, yw, 2.5]], use: (x, z) => [[x, yw, z + 0.95], [8.95, yw, z + 0.95], [8.95, yw, 2.9], [11.3, yw, 2.9], [11.3, yw, z], [11.6, yw, z]], grid: gridOut(15.4),
      bat: [7.3, 0.2], batAt: [116, 46], ev: [5.4, 0.95], evAt: [-30, -84], car: [1.7, 3.65, -6] });
    put(shrub(8.7, -0.7, 6), shrub(11.2, -0.8, 5), shrub(15.9, -0.6, 8), shrub(16.8, -1.2, 6));
    smoke(14.05, chy, H + 1.2);
  } else if (style === 'apartment') {
    // three floors of three homes with balconies; ours is the middle one on the first floor
    const x0 = 2.4, x1 = 20.4, F = 3.1, D = 6, top = 3 * F + 0.5, cw = (x1 - x0) / 3;
    const wall = grad('xw', c('#454a52', '#f0ede7'), c('#2f333a', '#d8d4cc')), dim = c('#25282d', '#b7b3ab'), slab = c('#5a6069', '#ffffff'), wood = c('#57412f', '#b98a5d');
    put(poly([[-7, -2.2, 0], [25, -2.2, 0], [25, -7.4, 0], [-7, -7.4, 0]], c('#23262b', '#9ea4ac')), lines([0, 1, 2, 3].map(k => [[-1.6 + k * 2.9, -2.6, 0], [-1.6 + k * 2.9, -7, 0]]), c('#4c525b', '#f2f3f4'), 1));
    put(soft([[x0 - 0.4, -0.8, 0], [x1 + 0.5, -0.8, 0], [x1 + 0.8, 0.6, 0], [x0, 0.6, 0]], 0.4, 3));
    put(box(x0, x1, 0, D, 0, top, { top: c('#30343a', '#c4c1ba'), side: c('#26292e', '#bcb8b0'), front: wall }));
    put(lines([[[x0, -0.01, top], [x1, -0.01, top]]], c('#6a7079', '#8d8a84'), 2));
    for (let f = 0; f < 3; f++) for (let q = 0; q < 3; q++) {
      const a = x0 + q * cw, z = f * F, ours = f === 1 && q === 1, on = ours ? lit : dark && (f * 3 + q) % 4 === 0;
      if (f === 0 && q === 1) { // the entrance
        put(front(a + 1.6, a + 4.4, 0, 2.5, wood), glazing(a + 1.9, a + 4.1, 0, 2.3, dark, 2), box(a + 1.3, a + 4.7, -0.9, 0, 2.55, 2.72, { top: slab, side: dim, front: slab }));
        continue;
      }
      put(glazing(a + 0.7, a + 3.5, z + 0.25, z + 2.5, on, 2), glazing(a + 4.2, a + 5.3, z + 0.95, z + 2.5, on && !ours, 1));
      if (!ours && on) put(front(a + 0.7, a + 3.5, z + 0.25, z + 2.5, 'rgba(15,17,22,.45)', '', -0.02));
      if (ours) put(roller('down', a + 0.7, a + 3.5, z + 0.25, z + 2.5));
      if (f > 0) { // the balcony: slab, glass and rail (over ours the things on it are drawn first)
        const rail = () => put(box(a + 0.3, a + 5.7, -1.0, 0, z - 0.12, z + 0.06, { top: slab, side: dim, front: slab }),
          poly([[a + 0.3, -1, z + 0.06], [a + 5.7, -1, z + 0.06], [a + 5.7, -1, z + 1.0], [a + 0.3, -1, z + 1.0]], ours ? c('rgba(126,227,150,.10)', '#dff0e4') : c('rgba(150,170,195,.16)', '#cfdbe4'), ` opacity="${ours ? 0.35 : 0.55}"`),
          lines([[[a + 0.3, -1, z + 1.0], [a + 5.7, -1, z + 1.0]]], ours ? C.line : c('#8b929c', '#7d848d'), 1.2));
        if (ours) T.later.unshift(() => { const n = parts.length; rail(); return parts.splice(n).join(''); }); else rail();
      }
    }
    const a = x0 + cw;
    if (snowy) put(snowRim([x0, 0, top], [x1, 0, top], 4.5));
    if (hasSolar) for (const [y0, y1] of [[3.2, 5.2], [0.5, 2.5]]) put(panels((u, v) => [x0 + 3 + 12 * u, y0 + (y1 - y0) * v, top + 0.05 + 0.7 * v], 8, 1, 0.03));
    lay.solar = [P(x0 + 10, 1.5, top + 0.4), P(x0 + 10, 1.5, top + 0.4)[0] - 10, -162]; lay.house = [P(a + 1.2, 0, F + 1.7), -26, -112];
    // our own things: the box and the battery on our balcony, the charger at our parking place
    const gx = x1 - 0.3, gy = P(0, -1.5, 0)[1];
    lay.grid = [[P(gx, 0, 0)[0], gy], 252, 46];
    energy({ j: [a + 3.72, F + 1.35], sun: m => [[m + 1.85, yw, top], [m + 1.85, yw, F + 2.75], [m, yw, F + 2.75]], use: (x, z) => [[x - 0.6, yw, z + 0.2], [a + 3.5, yw, z + 0.2]], grid: m => [[m, yw, F + 0.3], [m + 1.6, yw, F + 0.3], [P(m + 1.6, yw, 0)[0], gy], [P(gx, 0, 0)[0], gy]],
      bat: [a + 4.4, F + 0.15], batAt: [252, -84], batTop: true, ev: [x0 + 0.1, 0.8], evAt: [-34, -40], car: [-0.9, 1.05, -6.9] }, 1.05);
    for (const [x, y, r] of [[1.3, -0.4, 6], [21.2, -0.5, 8], [22.6, -0.9, 6]]) { const p = P(x, y, 0); put(`<ellipse cx="${p[0].toFixed(1)}" cy="${(p[1] - r * 0.6).toFixed(1)}" rx="${r}" ry="${r * 0.8}" fill="${c('#1f2c20', '#55804a')}"/>`); }
  } else if (style === 'small') {
    // a small cottage: one floor, a tiled roof with a dormer, shutters beside the window
    const { tiles, white, stone, shadeR } = masonry('small', 'red', true), x0 = 3, x1 = 12, D = 5.4, h = 2.7, H = 5.7, o = 0.4, he = h - 0.3, S = (x, v) => [x, -o + v * (D / 2 + o), he + v * (H - he)];
    const wall = grad('xw', c('#565149', '#fbf4e6'), c('#3b3732', '#e6dac6')), side = c('#2f2c28', '#cdbfa9'), green = c('#2b4036', '#4f7a66');
    paving(0.2, 3, -7, grad('xpav', c('#33302f', '#cbbfae'), c('#272524', '#b5a896')), 0.7);
    put(soft([[2.6, -0.6, 0], [12.4, -0.6, 0], [12.7, 0.5, 0], [3, 0.5, 0]], 0.38, 3));
    put(poly([[x0, 0, 0], [x0, D, 0], [x0, D, h], [x0, D / 2, H], [x0, 0, h]], side), front(x0, x1, 0, h, wall), front(x0, x1, 0, 0.25, c('#33363b', '#9a938a')));
    const rf = [S(x0 - o, 0), S(x1 + o, 0), S(x1 + o, 1), S(x0 - o, 1)];
    put(front(x0, x1, h - 0.55, h, 'rgba(0,0,0,.25)', ' filter="blur(1.2px)"'), poly(rf, tiles), poly(rf, shadeR), lines([[S(x0 - o, 0), S(x1 + o, 0)], [S(x0 - o, 0), S(x0 - o, 1)]], white, 2.2));
    put(box(10.4, 11.1, D / 2 - 0.3, D / 2 + 0.3, H - 0.4, H + 0.8, { top: stone, side, front: wall }));
    if (snowy) put(snowRim(S(x0 - o, 1), S(x1 + o, 1), 4), snowRim(S(x0 - o, 0), S(x1 + o, 0), 4.5));
    if (hasSolar) put(panels((u, v) => S(3.5 + 4.2 * u, 0.14 + 0.72 * v), 4, 2, 0.015));
    // the dormer stands on the slope
    const dy = 0.35, dz = 3.35, dt = 4.75;
    put(box(8.5, 10.1, dy, 1.9, dz, dt, { top: c('#33383f', '#8b9098'), side, front: white }), glazing(8.7, 9.9, dz + 0.2, dt - 0.15, lit, 2, white, dy - 0.01), lines([[[8.35, dy, dt], [10.25, dy, dt]]], c('#4b515b', '#5a616b'), 2.4));
    if (snowy) put(snowRim([8.35, dy, dt], [10.25, dy, dt], 3));
    // the door with a little roof, the window with its shutters and a box of flowers
    put(front(6.35, 7.45, 0.1, 2.25, white), front(6.45, 7.35, 0.1, 2.15, green), front(6.65, 7.15, 1.3, 1.95, lit ? warm : glass), box(6.2, 7.6, -0.6, 0, 0, 0.12, { top: stone, side: stone, front: stone }), box(6.15, 7.65, -0.55, 0, 2.3, 2.42, { top: c('#3a3f46', '#7a808a'), side: white, front: white }));
    put(glazing(8.7, 10.7, 0.85, 2.2, lit, 2, white), lines([[[8.7, -0.03, 1.75], [10.7, -0.03, 1.75]]], white, 1), roller('down', 8.7, 10.7, 0.85, 2.2));
    for (const a of [8.05, 10.8]) put(front(a, a + 0.55, 0.8, 2.25, green), lines(range(6, k => [[a + 0.06, -0.02, 1 + k * 0.2], [a + 0.49, -0.02, 1 + k * 0.2]]), 'rgba(0,0,0,.25)', 0.6));
    put(box(8.7, 10.7, -0.22, 0, 0.6, 0.8, { top: c('#33452f', '#6d9a55'), side: stone, front: c('#4d3a2c', '#a4764f') }), spill(9.7, 34));
    if (!snowy) for (let k = 0; k < 8; k++) { const p = P(8.85 + k * 0.25, -0.2, 0.86); put(`<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="1.3" fill="${k % 2 ? c('#7d4450', '#e0657a') : c('#7a6a3c', '#f2cf5b')}"/>`); }
    lay.solar = [P(...S(5.6, 0.5)), P(...S(5.6, 0.5))[0] + 24, -138]; lay.house = [P(10.2, 0, 1.6), 250, -62];
    energy({ j: [3.95, 1.35], sun: m => [[m, yw, h]], use: (x, z) => [[x, yw, z + 0.45], [6, yw, z + 0.45], [6, yw, 2.5], [7.85, yw, 2.5], [7.85, yw, 0.55], [8.7, yw, 0.55]], grid: gridOut(12), bat: [4.85, 0.2], batAt: [118, 46], ev: [3.2, 0.95], evAt: [-30, -78], car: [0.5, 2.35, -5.6] }, 0.9);
    put(shrub(7.95, -0.4, 5), shrub(12.1, -0.6, 8), shrub(13.1, -1.1, 6));
    smoke(10.75, D / 2, H + 0.95);
  } else if (style === 'semi_brick') {
    // a pair of the thirties: one hipped roof with a wide edge, bay windows over two floors; ours is on the left
    const m1 = masonry('ours', 'red'), m2 = masonry('next', 'brown'), { white, stone, tiles, shadeR } = m1;
    const x0 = 2.4, xm = 9.4, x1 = 16.4, D = 6.4, h = 5, H = 7.9, o = 0.6, a = 2.3, he = h - 0.2, S = (x, v) => [x, -o + v * (D / 2 + o), he + v * (H - he)];
    paving(0, 2.3, -7, grad('xpav', c('#33302f', '#b9a9a0'), c('#272524', '#a08f86')), 0.5);
    put(soft([[2, -0.7, 0], [16.8, -0.7, 0], [17.1, 0.5, 0], [2.4, 0.5, 0]], 0.42, 3));
    put(m1.wall([[x0, 0, 0], [x0, D, 0], [x0, D, h], [x0, 0, h]], 0.34), m1.wall([[x0, 0, 0], [xm, 0, 0], [xm, 0, h], [x0, 0, h]]), m2.wall([[xm, 0, 0], [x1, 0, 0], [x1, 0, h], [xm, 0, h]], 0.12));
    put(front(x0, x1, 0, 0.35, c('#33363b', '#8d8a86')), lines([[[xm, -0.02, 0], [xm, -0.02, h]]], 'rgba(0,0,0,.35)', 1), front(x0, x1, h - 0.8, h, 'rgba(0,0,0,.32)', ' filter="blur(1.2px)"'));
    const half = (q, m, ours) => { // q: the left edge of a half; mirrored for the neighbours
      const w = xm - x0, X = v => (ours ? q + v : q + w - v), F = (u, v, ...r) => [Math.min(X(u), X(v)), Math.max(X(u), X(v)), ...r];
      const pane = (u, v, z, zt, on, n, y) => { const [p, r] = F(u, v); return glazing(p, r, z, zt, on, n, white, y); };
      const [d0, d1] = F(2.75, 3.85), [b0, b1] = F(4.15, 6.7), dm = (d0 + d1) / 2;
      put(front(d0, d1, 0.1, 2.5, white), front(d0 + 0.1, d1 - 0.1, 0.1, 2.05, ours ? c('#24382f', '#2f5d4a') : c('#2c2f3a', '#3c4a66')), front(d0 + 0.1, d1 - 0.1, 2.12, 2.42, ours && lit ? warm : glass), front(dm - 0.2, dm + 0.2, 1.1, 1.8, ours && lit ? warm : glass));
      put(box(d0 - 0.1, d1 + 0.1, -0.6, 0, 0, 0.14, { top: stone, side: stone, front: stone }), box(d0 - 0.15, d1 + 0.15, -0.6, 0, 2.6, 2.75, { top: c('#3a3f46', '#7a808a'), side: white, front: white }));
      { const [p, r] = F(0.9, 2.5); put(m.window_(p, 3.1, 4.3, r, false, 2)); if (ours) put(roller('up2', p, r, 3.1, 4.3)); }
      { const [p, r] = F(2.9, 3.7); put(m.window_(p, 3.3, 4.3, r, false, 1)); if (ours) put(roller('up3', p, r, 3.3, 4.3)); }
      put(box(b0, b1, -0.7, 0, 0, 0.75, { top: stone, side: m.brick, front: m.brick }), box(b0, b1, -0.7, 0, 0.75, 2.4, { top: white, side: glass, front: white }), box(b0, b1, -0.7, 0, 2.4, 3.05, { top: stone, side: m.brick, front: m.brick }), box(b0, b1, -0.7, 0, 3.05, 4.5, { top: white, side: glass, front: white }));
      put(pane(4.27, 6.58, 0.85, 2.3, ours && lit, 3, -0.71), pane(4.27, 6.58, 3.15, 4.38, ours && lit, 3, -0.71), lines([1.9, 4.05].map(z => [[b0 + 0.12, -0.74, z], [b1 - 0.12, -0.74, z]]), white, 1));
      if (snowy) put(snowRim([d0 - 0.15, -0.6, 2.75], [d1 + 0.15, -0.6, 2.75], 2.4));
    };
    half(xm, m2, false); half(x0, m1, true);
    put(poly([S(x0 - o, 0), [x0 - o, D + o, he], [x0 + a, D / 2, H]], c('#1b1e23', '#444b55')));
    const rf = [S(x0 - o, 0), S(x1 + o, 0), S(x1 - a, 1), S(x0 + a, 1)];
    put(poly(rf, tiles), poly(rf, shadeR), lines([[S(x0 - o, 0), S(x0 + a, 1), S(x1 - a, 1), S(x1 + o, 0)]], c('#4b515b', '#434a54'), 2, ' stroke-linejoin="round"'), lines([[S(x0 - o, 0), S(x1 + o, 0)]], white, 3));
    put(m1.wall([[xm - 0.6, 2.9, H - 0.3], [xm + 0.6, 2.9, H - 0.3], [xm + 0.6, 2.9, H + 1], [xm - 0.6, 2.9, H + 1]]), box(xm - 0.7, xm + 0.7, 2.8, 3.4, H + 1, H + 1.15, { top: stone, side: stone, front: stone }));
    if (snowy) put(snowRim(S(x0 + a, 1), S(x1 - a, 1), 4), snowRim(S(x0 - o, 0), S(x1 + o, 0), 5));
    if (hasSolar) put(panels((u, v) => S(x0 + 2.2 + 4.5 * u, 0.1 + 0.76 * v), 4, 2, 0.015));
    lay.solar = [P(...S(7, 0.5)), P(...S(7, 0.5))[0], -160]; lay.house = [P(7.7, -0.7, 3.8), -28, -112];
    energy({ j: [3.2, 1.3], sun: m => [[m - 0.42, yw, h - 0.3], [m - 0.42, yw, 2.5], [m, yw, 2.5]], use: (x, z) => [[x, yw, z + 0.95], [4.95, yw, z + 0.95], [4.95, yw, 2.88], [6.4, yw, 2.88], [6.4, yw, 1.4], [6.55, yw, 1.4]], grid: gridOut(16.2), bat: [4.05, 0.2], batAt: [118, 46], ev: [2.55, 0.95], evAt: [-30, -46], car: [0.1, 2, -5.6] }, 0.9);
    put(...range(6, k => shrub(9.4 + k * 0.08, -0.7 - k * 0.55, 4)), shrub(16.9, -0.7, 7), shrub(6.2, -0.8, 4));
    smoke(xm, 3, H + 1.3);
  } else if (style === 'semi_modern') {
    // a white pair with two pointed fronts, dark frames and wood by the door; ours is on the left
    const x0 = 2.4, w = 6.9, D = 6, h = 4.6, H = 7.7, o = 0.15, wood = c('#57412f', '#b98a5d');
    const wall = grad('xw', c('#4b5058', '#fcfcfb'), c('#34383f', '#e4e6e8')), dim = grad('xwn', c('#3d4249', '#eceeef'), c('#2c3036', '#d3d6da')), roofL = grad('xrl', c('#2f343c', '#5f6771'), c('#23272d', '#4a515b')), roofR = c('#1b1e23', '#3b414a');
    paving(0, 2.3, -7, grad('xpav', c('#2c3037', '#cdd1d6'), c('#23262c', '#b9bec5')));
    put(soft([[2, -0.7, 0], [16.4, -0.7, 0], [16.7, 0.5, 0], [2.4, 0.5, 0]], 0.36, 3));
    [1, 0].forEach(k => {
      const q = x0 + k * w, m = q + w / 2, r = q + w, ours = k === 0, on = ours && lit, L = (u, v) => [q - o + (w / 2 + o) * v, D * u, h + (H - h) * v];
      if (ours) put(poly([[q, 0, 0], [q, D, 0], [q, D, h], [q, 0, h]], c('#2b2f35', '#c6cad0')));
      put(poly([L(0, 0), L(1, 0), L(1, 1), L(0, 1)], roofL), lines(range(9, n => [L((n + 1) / 10, 0), L((n + 1) / 10, 1)]), 'rgba(255,255,255,.08)', 0.6), poly([[m, 0, H], [m, D, H], [r, D, h], [r, 0, h]], roofR));
      if (ours && hasSolar) put(panels((u, v) => L(0.08 + 0.84 * u, 0.12 + 0.76 * v), 5, 2, 0.02));
      const gable = [[q, 0, 0], [r, 0, 0], [r, 0, h], [m, 0, H], [q, 0, h]];
      put(poly(gable, ours ? wall : dim), lines([[[q, -0.01, h], [m, -0.01, H], [r, -0.01, h]]], c('#565d67', '#2f343b'), 2.6, ' stroke-linejoin="round"'), lines([[[r, -0.01, 0], [r, -0.01, h]]], 'rgba(0,0,0,.22)', 0.8));
      put(front(q + 2.6, q + 3.9, 0, 2.6, wood), lines(range(7, n => [[q + 2.6 + (n + 1) * 0.16, -0.02, 0], [q + 2.6 + (n + 1) * 0.16, -0.02, 2.6]]), 'rgba(0,0,0,.28)', 0.5), front(q + 2.8, q + 3.7, 0, 2.25, c('#1f2329', '#343a43'), '', -0.03), front(q + 3.42, q + 3.56, 0.4, 1.9, on ? warm : glass, '', -0.04));
      put(box(q + 2.4, q + 4.0, -0.8, 0, 2.6, 2.72, { top: c('#30343a', '#6a717b'), side: c('#1b1e22', '#30353c'), front: c('#23272d', '#3c424b') }));
      put(glazing(q + 4.3, q + 6.5, 0.12, 2.5, on, 2), glazing(q + 0.8, q + 2.5, 3.15, 4.5, false, 1), glazing(q + 4.3, q + 6.1, 3.15, 4.5, on, 1), glazing(m - 0.45, m + 0.45, 5.2, 6.5, on, 1));
      if (ours) put(roller('down', q + 4.3, q + 6.5, 0.12, 2.5), roller('up1', q + 4.3, q + 6.1, 3.15, 4.5), roller('up2', q + 0.8, q + 2.5, 3.15, 4.5), spill(q + 5.4, 30));
      if (snowy) put(snowRim([q, -0.01, h], [m, -0.01, H], 3), snowRim([m, -0.01, H], [r, -0.01, h], 3), snowRim([q + 2.4, -0.8, 2.72], [q + 4.0, -0.8, 2.72], 2.2));
    });
    lay.solar = [P(x0 + 1.7, 3, 6.1), P(x0 + 1.7, 3, 6.1)[0] + 62, -164]; lay.house = [P(x0 + 5.2, 0, 3.8), -28, -112];
    energy({ j: [3.2, 1.3], sun: m => [[m - 0.42, yw, h], [m - 0.42, yw, 2.5], [m, yw, 2.5]], use: (x, z) => [[x, yw, z + 0.95], [4.85, yw, z + 0.95], [4.85, yw, 2.85], [6.5, yw, 2.85], [6.5, yw, 1.3], [6.7, yw, 1.3]], grid: gridOut(16), bat: [4.05, 0.2], batAt: [118, 46], ev: [2.55, 0.95], evAt: [-30, -46], car: [0.1, 2, -5.6] }, 0.9);
    put(grass(9.4, -1, 9, 12), grass(9.6, -2.2, 9, 12), grass(16.6, -0.8, 9, 14));
  } else if (style === 'terraced_brick') {
    // a street of brick houses, each a little different; ours is the middle one
    const X = -1, w = 6, D = 6, h = 5, H = 7.7, o = 0.35, he = h - 0.15, S = (x, v) => [x, -o + v * (D / 2 + o), he + v * (H - he)];
    const M = [masonry('ra', 'brown'), masonry('rb', 'red'), masonry('rc', 'yellow')], { white, stone } = M[1];
    put(poly([[-7, -4.4, 0], [26, -4.4, 0], [26, -7.4, 0], [-7, -7.4, 0]], c('#2a2d32', '#b4b8bd')));
    put(soft([[X - 0.4, -0.7, 0], [X + 3 * w + 0.4, -0.7, 0], [X + 3 * w + 0.7, 0.5, 0], [X, 0.5, 0]], 0.42, 3));
    paving(5, 7.9, -4.4, c('#33302f', '#b9a9a0'), 0.5);
    [2, 1, 0].forEach(k => { // the far one first: the nearer ones stand before it
      const m = M[k];
      const q = X + k * w, r = q + w, ours = k === 1, on = ours && lit;
      if (!k) put(m.wall([[q, 0, 0], [q, D, 0], [q, D, h], [q, D / 2, H], [q, 0, h]], 0.34));
      put(m.wall([[q, 0, 0], [r, 0, 0], [r, 0, h], [q, 0, h]], ours ? 0 : 0.12), front(q, r, 0, 0.35, c('#33363b', '#8d8a86')), front(q, r, h - 0.6, h, 'rgba(0,0,0,.28)', ' filter="blur(1.2px)"'));
      const rf = [S(q - (k ? 0 : o), 0), S(r + (k === 2 ? o : 0), 0), S(r + (k === 2 ? o : 0), 1), S(q - (k ? 0 : o), 1)];
      put(poly(rf, m.tiles), poly(rf, m.shadeR), lines([[rf[0], rf[1]]], white, 2.6), lines([[rf[3], rf[2]]], c('#4b515b', '#434a54'), 2));
      if (!ours) { // the neighbours have a dormer
        const y = 0.5, a = q + 1.6, b1 = q + 4.4;
        put(box(a, b1, y, 2.3, 5.4, 6.8, { top: c('#33383f', '#8b9098'), side: c('#4c5159', '#c9c6bf'), front: white }), glazing(a + 0.2, b1 - 0.2, 5.6, 6.65, false, 3, white, y - 0.01));
        if (snowy) put(snowRim([a, y, 6.8], [b1, y, 6.8], 3));
      }
      // a chimney on the wall between two houses
      put(m.wall([[r - 0.4, 2.7, H - 0.3], [r + 0.4, 2.7, H - 0.3], [r + 0.4, 2.7, H + 0.9], [r - 0.4, 2.7, H + 0.9]]), box(r - 0.5, r + 0.5, 2.6, 3.2, H + 0.9, H + 1.02, { top: stone, side: stone, front: stone }));
      const door = [c('#3a2f2a', '#7a4a35'), c('#24382f', '#2f5d4a'), c('#2c2f3a', '#3c4a66')][k];
      put(front(q + 2.55, q + 3.55, 0.1, 2.6, white), front(q + 2.64, q + 3.46, 0.1, 2.05, door), front(q + 2.64, q + 3.46, 2.12, 2.5, on ? warm : glass), front(q + 2.85, q + 3.25, 1.1, 1.8, on ? warm : glass), box(q + 2.45, q + 3.65, -0.5, 0, 0, 0.12, { top: stone, side: stone, front: stone }));
      put(m.window_(q + 3.95, 0.8, 2.45, q + 5.7, on, 2), m.window_(q + 0.6, 3.2, 4.4, q + 2.2, false, 2), m.window_(q + 3.95, 3.2, 4.4, q + 5.7, on, 2));
      if (ours) put(roller('down', q + 3.95, q + 5.7, 0.8, 2.45), roller('up1', q + 0.6, q + 2.2, 3.2, 4.4), roller('up2', q + 3.95, q + 5.7, 3.2, 4.4), spill(q + 4.8, 26));
      if (snowy) put(snowRim(rf[3], rf[2], 3.6), snowRim(rf[0], rf[1], 4.4));
    });
    if (hasSolar) put(panels((u, v) => S(5.4 + 4.9 * u, 0.12 + 0.76 * v), 4, 2, 0.015));
    lay.solar = [P(...S(8, 0.5)), P(...S(8, 0.5))[0], -158]; lay.house = [P(9.4, 0, 4), -28, -112];
    energy({ j: [5.65, 1.5], sun: m => [[m - 0.28, yw, h - 0.2], [m - 0.28, yw, 2.75], [m, yw, 2.75]], use: (x, z) => [[x, yw, z + 0.9], [7.4, yw, z + 0.9], [7.4, yw, 2.85], [8.75, yw, 2.85], [8.75, yw, 1.6], [8.95, yw, 1.6]], grid: gridOut(16.6), bat: [6.45, 0.95], batAt: [250, -80], batTop: true, ev: [5.12, 1.1], evAt: [-30, -46], car: [5.3, 7.2, -5.6] }, 0.85);
    // hedges before the gardens
    for (const [p, r] of [[-1, 4.6], [8.2, 10.8], [11.2, 16.8]]) put(box(p, r, -4.4, -4, 0, 0.65, { top: c('#2c3d2c', '#7ba263'), side: c('#1a251b', '#3f6335'), front: c('#1f2c20', '#4f7843') }));
    smoke(11, 2.9, H + 1.1);
  } else if (style === 'terraced_modern') {
    // narrow town houses with flat roofs, each front in its own material; ours is the middle one
    const X = -1, w = 6, D = 6, tops = [6.3, 7, 6], m = masonry('tm', 'brown'), wood = c('#57412f', '#b98a5d');
    const faces = [m.brick, grad('xw', c('#4b5058', '#fcfcfb'), c('#34383f', '#e2e5e8')), grad('xd', c('#2c3037', '#646c77'), c('#1f2328', '#4a515b'))], sides = [c('#2a221f', '#74503f'), c('#2b2f35', '#c6cad0'), c('#181b1f', '#3a4049')];
    put(poly([[-7, -4.4, 0], [26, -4.4, 0], [26, -7.4, 0], [-7, -7.4, 0]], c('#2a2d32', '#b9bdc2')));
    put(soft([[X - 0.4, -0.7, 0], [X + 3 * w + 0.4, -0.7, 0], [X + 3 * w + 0.7, 0.5, 0], [X, 0.5, 0]], 0.38, 3));
    paving(5, 11, -4.4, grad('xpav', c('#2c3037', '#d2d5d9'), c('#23262c', '#c2c6cc')));
    [2, 1, 0].forEach(k => { // the far one first: the nearer ones stand before it
      const face = faces[k], q = X + k * w, r = q + w, t = tops[k], ours = k === 1, on = ours && lit, frame = c('#0f1114', '#24282e');
      put(box(q, r, 0, D, 0, t, { top: c('#2b2f35', '#bfc4ca'), side: sides[k], front: face }), lines([[[q, -0.01, t], [r, -0.01, t]]], c('#5a616b', '#3a4049'), 2), lines([[[r, -0.01, 0], [r, -0.01, t]]], 'rgba(0,0,0,.3)', 0.8));
      if (ours) { // wood around the way in and up to the roof
        put(front(q + 2.5, q + 3.6, 0, t - 0.1, wood), lines(range(5, n => [[q + 2.5 + (n + 1) * 0.18, -0.02, 0], [q + 2.5 + (n + 1) * 0.18, -0.02, t - 0.1]]), 'rgba(0,0,0,.25)', 0.5));
      }
      put(front(q + 2.6, q + 3.5, 0, 2.3, c('#1f2329', '#343a43'), '', -0.03), front(q + 3.2, q + 3.34, 0.4, 1.95, on ? warm : glass, '', -0.04), box(q + 2.4, q + 3.7, -0.7, 0, 2.5, 2.62, { top: c('#30343a', '#6a717b'), side: c('#1b1e22', '#30353c'), front: c('#23272d', '#3c424b') }));
      put(glazing(q + 3.95, q + 5.7, 0.15, 2.45, on, 2), ...(k === 2 ? [glazing(q + 0.5, q + 5.5, 3.4, 5.2, false, 4)] : [glazing(q + 0.6, q + 2.1, 3.2, t - 0.9, false, 1), glazing(q + 3.95, q + 5.7, 3.2, t - 0.9, on, 2)]));
      if (ours) put(roller('down', q + 3.95, q + 5.7, 0.15, 2.45), roller('up1', q + 0.6, q + 2.1, 3.2, t - 0.9), roller('up2', q + 3.95, q + 5.7, 3.2, t - 0.9), spill(q + 4.8, 26));
      if (!k) put(lines(range(9, n => [[q + 3.95 + n * 0.22, -0.3, 3.1], [q + 3.95 + n * 0.22, -0.3, 4]]), frame, 0.8), lines([[[q + 3.85, -0.3, 4], [q + 5.8, -0.3, 4]]], frame, 1.4));
      if (snowy) put(snowRim([q, 0, t], [r, 0, t], 4.2));
      if (ours && hasSolar) for (const [y0, y1] of [[3, 5], [0.4, 2.4]]) put(panels((u, v) => [q + 0.5 + 5 * u, y0 + (y1 - y0) * v, t + 0.05 + 0.6 * v], 4, 1, 0.025));
    });
    lay.solar = [P(8, 1.4, 7.4), P(8, 1.4, 7.4)[0], -162]; lay.house = [P(9.6, 0, 4.9), -28, -112];
    energy({ j: [5.65, 1.5], sun: m => [[m - 0.28, yw, 7], [m - 0.28, yw, 2.75], [m, yw, 2.75]], use: (x, z) => [[x, yw, z + 0.9], [7.35, yw, z + 0.9], [7.35, yw, 2.8], [8.8, yw, 2.8], [8.8, yw, 1.6], [8.95, yw, 1.6]], grid: gridOut(16.6), bat: [6.4, 0.95], batAt: [250, -80], batTop: true, ev: [5.12, 1.1], evAt: [-30, -46], car: [5.3, 7.2, -5.6] }, 0.85);
    put(grass(-1, -1.2, 9, 12), grass(3.8, -1.2, 9, 11), grass(11.4, -1.4, 9, 12), grass(16.6, -1, 9, 13));
  }
}

const SUN_LINE = '#f5c542', BAT_LINE = '#4aa8ff';
// Whose power a line carries: 'sun' when the sun gives 80 % or more of it, else 'bat' when more than half comes out of
// the battery, else ''. The sun goes to the house first, then to the car, then into the battery, and what is left goes
// to the grid (as the words below the picture count it); the battery fills up what the sun leaves open, in the same
// order. A line keeps its colour down to a little below the limit (75 % and 45 %), so it does not flicker around it.
function powerPaths({ solar, house, ev, bat, grid }, was = {}) {
  let sun = Math.max(0, solar || 0), cell = Math.max(0, -(bat || 0));
  const out = {};
  for (const [k, w] of [['house', house], ['ev', ev], ['bat', bat], ['grid', -grid]]) {
    const need = Math.max(0, w || 0), a = Math.min(sun, need), b = Math.min(cell, need - a), had = (was || {})[k];
    sun -= a; cell -= b;
    out[k] = need < 15 ? '' : a / need >= (had === 'sun' ? 0.75 : 0.8) ? 'sun' : b / need > (had === 'bat' ? 0.45 : 0.5) ? 'bat' : '';
  }
  if (bat <= -15) out.bat = 'bat'; // the battery's own line, while it gives
  return out;
}
class HomeEMSFlowCard extends HomeEMSSingleCard {
  static getConfigForm() { return withCommon({ schema: [{ name: 'title', selector: { text: {} } }, { name: 'weather', selector: { entity: { domain: 'weather' } } },
    { name: 'house', selector: { select: { mode: 'dropdown', options: [{ value: 'detached', label: 'Detached / Vrijstaand' }, { value: 'semi_detached', label: 'Semi-detached / Twee-onder-een-kap' }, { value: 'semi_detached_front', label: 'Semi-detached, front / Twee-onder-een-kap, vooraanzicht' }, { value: 'terraced', label: 'Terraced / Rijtjeshuis' }, { value: 'modern', label: 'Modern villa / Moderne villa' }, { value: 'barn', label: 'Barn house / Schuurwoning' }, { value: 'brick', label: 'Brick house, more detail / Bakstenen huis, realistischer' }, { value: 'apartment', label: 'Apartment / Appartement' }, { value: 'small', label: 'Small cottage / Klein huis' }, { value: 'semi_brick', label: 'Semi-detached, brick / Twee-onder-een-kap, baksteen' }, { value: 'semi_modern', label: 'Semi-detached, modern / Twee-onder-een-kap, modern' }, { value: 'terraced_brick', label: 'Terraced, brick / Rijtjeshuis, baksteen' }, { value: 'terraced_modern', label: 'Terraced, modern / Rijtjeshuis, modern' }] } } },
    { type: 'expandable', name: '', title: 'Roller shutters / Rolluiken', schema: COVER_WINDOWS.map(w => ({ name: `cover_${w}`, selector: { entity: { domain: 'cover' } } })) },
    { name: 'green_paths', selector: { boolean: {} } }] }, true); }
  get css() { return super.css + FLOW_CSS; }
  // the weather in the sky: the card's own `weather` entity, else the one set in the integration (Display)
  _weather(d) {
    const h = this._hass, ent = this._config.weather || (d && d.weather_entity), st = ent && h && h.states[ent];
    if (!st || st.state === 'unavailable' || st.state === 'unknown') return null;
    const sun = h.states['sun.sun'];
    const night = st.state === 'clear-night' || (!!sun && sun.state === 'below_horizon');
    const text = h.formatEntityState ? h.formatEntityState(st) : st.state;
    // cold enough for the heating (smoke from the chimney): below 12 °C / 54 °F
    const t = Number(st.attributes.temperature), unit = String(st.attributes.temperature_unit || (h.config && h.config.unit_system && h.config.unit_system.temperature) || '°C');
    const cold = Number.isFinite(t) && t < (unit.includes('F') ? 54 : 12);
    return { state: st.state, night, text, cold };
  }
  // roller shutters: per window the card's own cover, else the one set in the integration (Display)
  _covers(d) {
    const out = {}, h = this._hass;
    for (const w of COVER_WINDOWS) {
      const ent = this._config[`cover_${w}`] || ((d && d.covers) || {})[w], st = ent && h && h.states[ent];
      if (!ent) continue;
      const known = !!st && st.state !== 'unavailable' && st.state !== 'unknown'; // one that is not known is drawn open
      let open = known ? Number(st.attributes.current_position ?? NaN) : 100;
      if (!Number.isFinite(open)) open = st.state === 'closed' ? 0 : 100;
      const name = st ? (st.attributes.friendly_name || ent) : ent;
      out[w] = { ent, open: clamp(open, 0, 100), known, name };
    }
    return out;
  }
  extraKey() {
    const w = this._weather(this.data), c = Object.values(this._covers(this.data)).map(x => `${x.ent}:${x.known ? Math.round(x.open) : '—'}`).join(',');
    return `${w ? `${w.state}|${w.night}|${w.text}|${w.cold}` : ''}|${c}`;
  }
  // An isometric house at dusk: solar panels on the roof (when configured), a home battery on the front wall
  // (when configured), a charger by the drive (when configured) with a car when one is plugged in, and the grid
  // cable leaving under ground. The cables between them light up with moving dashes where power flows now.
  body(d, f) {
    const b = d.battery, chargers = d.chargers || [], now = liveNow(d);
    // the charger to show: the one with the most power (either way; a charger at rest takes a few watts itself), else one with a car
    const busy = c => Math.abs(c.power_w || 0) >= 50 ? Math.abs(c.power_w) : c.connected ? 1 : 0;
    const charger = chargers.reduce((a, c) => (!a || busy(c) > busy(a) ? c : a), null);
    const { hasSolar, grid, house, dev, evBack } = now, solar = now.solar || 0, bat = now.bat || 0;
    // a car that gives power: against the drawn direction
    const evW = charger ? Math.abs(now.ev || 0) : 0, charging = !!charger && evW >= 50, carHere = !!charger && (charger.connected || charging);
    // the house: the card's own `house`, else the one chosen in the integration (Display)
    const style = this._config.house || d.house_style, front = style === 'semi_detached_front';
    const semi = style === 'semi_detached' || front, terraced = style === 'terraced';
    const other = EXTRA_HOUSES[style];
    const row = semi || terraced; // seen a little from the right, two storeys

    // ---- a low, almost frontal view of the long side: x to the right, y away from us, z up. The detached house
    // is seen a little from the left (its left end shows), the semi-detached pair a little from the right.
    const K = other ? other.K : terraced ? 13 : semi ? 17.5 : 16, SX = row ? 1 : -1, uid = this._uid || (this._uid = Math.random().toString(36).slice(2, 8)), id = n => `hs-${n}-${uid}`;
    // the front view looks straight at the front (no side faces); depth only lifts things up the picture
    const OX = front ? 0 : semi ? 0.36 : 0.34, DX = semi ? -62 : 0;
    const P = (x, y, z) => [x * K + SX * y * K * OX + DX, -y * K * 0.42 - z * K];
    const pts = a => a.map(q => P(...q).map(v => v.toFixed(1)).join(',')).join(' ');
    const poly = (a, fill, extra = '') => `<polygon points="${pts(a)}" fill="${fill}"${extra}/>`;
    const path = a => a.map((q, i) => (i ? 'L' : 'M') + P(...q).map(v => v.toFixed(1)).join(' ')).join(' ');
    // a run of cable on screen: points are [x, y] (screen) or [x, y, z] (scene); bends get a round corner
    const rpath = (a, r = 6) => {
      const q = a.map(v => v.length === 3 ? P(...v) : v), n = v => v.toFixed(1);
      let d = `M${n(q[0][0])} ${n(q[0][1])}`;
      for (let i = 1; i < q.length - 1; i++) {
        const [px, py] = q[i - 1], [cx, cy] = q[i], [nx, ny] = q[i + 1];
        const l1 = Math.hypot(cx - px, cy - py) || 1, l2 = Math.hypot(nx - cx, ny - cy) || 1, rr = Math.min(r, l1 / 2, l2 / 2);
        d += ` L${n(cx - (cx - px) / l1 * rr)} ${n(cy - (cy - py) / l1 * rr)} Q${n(cx)} ${n(cy)} ${n(cx + (nx - cx) / l2 * rr)} ${n(cy + (ny - cy) / l2 * rr)}`;
      }
      const e = q[q.length - 1];
      return d + ` L${n(e[0])} ${n(e[1])}`;
    };
    const box = (x0, x1, y0, y1, z0, z1, c) => { // the faces we see: top, the end towards the viewer and front
      const xs = SX < 0 ? x0 : x1;
      return poly([[x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], c.top)
      + poly([[xs, y0, z0], [xs, y1, z0], [xs, y1, z1], [xs, y0, z1]], c.side)
      + poly([[x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1]], c.front);
    };
    const VB = [-82, -182, 364, 252];

    // W: length of the detached house; D: depth; h: eaves; H: ridge; o: roof overhang
    const W = 15, D = semi ? 6 : row ? 8 : 6, h = row ? 5.2 : 3.4, H = semi ? 7.5 : row ? 8.4 : 6.3, o = 0.4, he = h - o * (H - h) / (D / 2);
    const C = { wallTop: '#40454d', wallBot: '#2c2f35', end: '#25282d', roof: '#1a1c21', verge: '#3b4048', line: '#7ee396', idle: '#3c424c' };
    // a line on the sun's power gets the sun's colour, one on the battery's that of the battery, unless switched off
    const paths = powerPaths({ solar, house: now.home ?? dev, ev: evBack ? 0 : now.charged, bat, grid: grid || 0 }, this._paths);
    this._paths = paths;
    const own = (k, x) => /^#[0-9a-f]{6}$/i.test((d.line_colors || {})[k] || '') ? d.line_colors[k] : x, sunC = own('sun', SUN_LINE);
    const shows = { sun: d.solar_paths !== false && !this._config.green_paths && sunC, bat: d.battery_paths !== false && !this._config.green_paths && own('bat', BAT_LINE) };
    const tint = { sun: sunC, ...Object.fromEntries(['house', 'ev', 'bat', 'grid'].map(k => [k, shows[paths[k]] || C.line])) };
    const parts = [];
    // sky, ground and a few trees in the dusk
    const hz = -50, wx = this._weather(d), sky = weatherSky(wx);
    // when it snows, snow lies on the roof, the eaves, the ground and the trees
    const snowy = !!wx && weatherInfo(wx).snow, SN = wx && wx.night ? '#aab4c2' : '#eef2f6';
    let sseed = 11;
    const srnd = () => (sseed = (sseed * 9301 + 49297) % 233280) / 233280;
    // the solar panels on a slope of the roof, three rows high, each with a thin cross
    const slopePanels = (slope, x0, x1, v0, v1, cols, rows = 3) => {
      for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
        const gx = 0.05, gv = 0.012, xa = x0 + (x1 - x0) * c / cols + gx, xb = x0 + (x1 - x0) * (c + 1) / cols - gx;
        const va = v0 + (v1 - v0) * r / rows + gv, vb = v0 + (v1 - v0) * (r + 1) / rows - gv;
        parts.push(poly([slope(xa, va), slope(xb, va), slope(xb, vb), slope(xa, vb)], `url(#${id('panel')})`, ' stroke="#3a4560" stroke-width=".5"'));
        parts.push(`<path d="${path([slope((xa + xb) / 2, va), slope((xa + xb) / 2, vb)])} ${path([slope(xa, (va + vb) / 2), slope(xb, (va + vb) / 2)])}" stroke="#2c3550" stroke-width=".35" fill="none"/>`);
      }
    };
    const snowRim = (a, b, t) => {
      const A = a.length === 3 ? P(...a) : a, B = b.length === 3 ? P(...b) : b;
      const dx = B[0] - A[0], dy = B[1] - A[1], len = Math.hypot(dx, dy) || 1;
      let nx = dy / len, ny = -dx / len;
      if (ny > 0) { nx = -nx; ny = -ny; } // the side facing up
      const n = Math.max(3, Math.round(len / 15)), top = [], bot = [];
      for (let k = 0; k <= n; k++) {
        const u = k / n, end = Math.sin(Math.PI * u) ** 0.45; // thin at the ends
        const up = t * end * (0.45 + 0.8 * srnd()), down = t * end * (0.25 + 0.6 * srnd());
        const x = A[0] + dx * u, y = A[1] + dy * u;
        top.push([x + nx * up, y + ny * up]); bot.push([x - nx * down, y - ny * down]);
      }
      // smooth curves through the points: quadratic segments between the midpoints
      const curve = q => { let d = ''; for (let k = 1; k < q.length - 1; k++) { const m = [(q[k][0] + q[k + 1][0]) / 2, (q[k][1] + q[k + 1][1]) / 2]; d += ` Q${q[k][0].toFixed(1)} ${q[k][1].toFixed(1)} ${m[0].toFixed(1)} ${m[1].toFixed(1)}`; } return d; };
      const back = bot.slice().reverse();
      return `<path d="M${A[0].toFixed(1)} ${A[1].toFixed(1)}${curve(top)} L${B[0].toFixed(1)} ${B[1].toFixed(1)}${curve(back)} Z" fill="${SN}" stroke="rgba(120,135,155,.35)" stroke-width=".4"/>`;
    };
    const gnd = !snowy ? ['#262a31', '#1b1e23'] : wx.night ? ['#5a626e', '#363c45'] : ['#c6ced8', '#9ba5b1'];
    parts.push(`<rect x="${VB[0]}" y="${VB[1]}" width="${VB[2]}" height="${hz - VB[1]}" fill="url(#${id('sky')})"/>`);
    if (wx) parts.push(weatherBack(wx, id));
    parts.push(`<rect x="${VB[0]}" y="${hz}" width="${VB[2]}" height="${VB[1] + VB[3] - hz}" fill="url(#${id('gnd')})"/>`);
    const TREES = terraced ? [[-58, -136, 14], [-34, -130, 10], [266, -136, 15], [246, -128, 9]]
      : semi ? [[-72, -66, 16], [-58, -52, 11], [262, -74, 16], [280, -60, 12], [258, -62, 9],
        [-20, -128, 18], [30, -138, 16], [128, -136, 18], [176, -124, 17], [222, -108, 15]]
      : [[-52, -66, 17], [-70, -52, 13], [-38, -50, 10], [250, -58, 15], [268, -46, 12], [236, -46, 9]];
    const BUSHES = terraced ? [] : semi ? [[...P(-0.07, -1.14, 0), 18, 10], [...P(2.54, -1.71, 0), 15, 9], [...P(5.67, -1.52, 0), 14, 9]] : [[-20, -2, 16, 6], [226, -1, 14, 5]];
    const cap = (x, y, rx, ry) => `<ellipse cx="${x}" cy="${y}" rx="${rx}" ry="${ry}" fill="${SN}" opacity=".7" filter="blur(1px)"/>`;
    const bushes = () => BUSHES.map(([x, y, rx, ry]) => `<ellipse cx="${x}" cy="${y}" rx="${rx}" ry="${ry}" fill="#192019"/>`
      + (snowy ? cap(x, y - ry * 0.72, rx * 0.7, ry * 0.3) : '')).join('');
    parts.push(TREES.map(([x, y, r]) => `<ellipse cx="${x}" cy="${y}" rx="${r}" ry="${r * 1.3}" fill="#1a1f22" filter="blur(1.2px)"/>`).join(''));
    if (snowy) parts.push(TREES.map(([x, y, r]) => cap(x, y - r * 1.02, r * 0.78, r * 0.26)).join(''));
    if (!semi && !other) parts.push(bushes());
    if (!other) parts.push(`<ellipse cx="${row ? 100 : P(W / 2, 0, 0)[0]}" cy="2" rx="${row ? 200 : 190}" ry="9" fill="rgba(0,0,0,.45)" filter="blur(3px)"/>`);
    // ---- shared pieces: the roof slope, the cables and the car
    const slope = (x, v) => [x, -o + v * (D / 2 + o), he + v * (H - he)];
    let ck = 0;
    const cable = (a, w, reverse, col = C.line) => {
      const dd = rpath(a), on = Math.abs(w) >= 15, k = ck++;
      // dash speed in user units a second: faster with more power, negative runs against the drawn direction
      const v = (8 + 12 * Math.sqrt(Math.min(1, Math.abs(w) / 5000))) * (reverse ? -1 : 1);
      return on ? `<path d="${dd}" fill="none" stroke="${col}" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round" style="filter:drop-shadow(0 0 2.5px ${col})"/>`
          + `<path class="fl" data-k="${k}" data-v="${v.toFixed(2)}" d="${dd}" fill="none" stroke="#fffbea" stroke-width="1.7" stroke-linecap="round" stroke-dasharray="2 12"/>`
        : `<path d="${dd}" fill="none" stroke="${C.idle}" stroke-width="1.4" stroke-linejoin="round" stroke-linecap="round"/>`;
    };
    // the car, nose to the street, its side profile along the depth; the charge cable comes from `from` (screen)
    const carModel = (cx0, cx1, yN, from) => {
      const sc = 0.9, Yc = u => yN + (4.8 - u) * sc, side = SX < 0 ? cx0 : cx1, e = SX;
      const prof = [[0.3, 0.32], [4.75, 0.32], [4.8, 0.72], [4.35, 0.92], [3.35, 1.02], [2.75, 1.52], [1.45, 1.56], [0.75, 1.12], [0.3, 1.02]];
      const glassEdges = new Set([4, 6]);
      const car = [];
      const nearX = Math.abs(P(cx0, 0, 0)[0] - from[0]) < Math.abs(P(cx1, 0, 0)[0] - from[0]) ? cx0 : cx1;
      const cT = P(nearX, Yc(0.41), semi ? 0.45 : 0.85);
      car.push(`<ellipse cx="${P((cx0 + cx1) / 2, yN + 2.05, 0)[0].toFixed(1)}" cy="${P(0, yN + 2.05, 0)[1].toFixed(1)}" rx="27" ry="12" fill="rgba(0,0,0,.5)" filter="blur(2px)"/>`);
      // while it charges a soft green glow on the ground in the shape of the car, slowly breathing
      if (charging) car.push(poly([[cx0 - 0.3, Yc(5.0), 0], [cx1 + 0.3, Yc(5.0), 0], [cx1 + 0.3, Yc(0.1), 0], [cx0 - 0.3, Yc(0.1), 0]], tint.ev,
        // a CSS animation with a negative delay from the clock: a redraw continues the breath instead of restarting it
        ` class="breathe" filter="blur(4px)" style="animation-delay:-${((Date.now() % 4800) / 1000).toFixed(2)}s"`));
      car.push(`<path d="${rpath([from, [from[0], cT[1]], cT], 4)}" fill="none" stroke="${charging ? tint.ev : '#4a505a'}" stroke-width="1.3"${charging ? ` style="filter:drop-shadow(0 0 2px ${tint.ev})"` : ''}/>`);
      const faces = [];
      for (let i = 0; i < prof.length; i++) {
        const [ua, za] = prof[i], [ub, zb] = prof[(i + 1) % prof.length];
        const nu = zb - za, nz = -(ub - ua);
        if (nu + 0.42 * nz <= 0.001) continue; // faces away from us
        const fill = glassEdges.has(i) ? '#2a2e36' : nz > Math.abs(nu) ? '#f1f3f5' : '#d4d8dd';
        faces.push([Math.min(Yc(ua), Yc(ub)), poly([[cx0, Yc(ua), za], [cx1, Yc(ua), za], [cx1, Yc(ub), zb], [cx0, Yc(ub), zb]], fill)]);
      }
      faces.sort((q, r) => r[0] - q[0]); // far ones first
      car.push(...faces.map(q => q[1]));
      const sx1 = side + e * 0.01;
      car.push(poly(prof.map(([u, z]) => [side, Yc(u), z]), '#c3c8cf'));
      car.push(poly([[sx1, Yc(1.55), 0.97], [sx1, Yc(2.62), 0.97], [sx1, Yc(2.62), 1.33], [sx1, Yc(1.6), 1.36], [sx1, Yc(1.05), 1.0]], '#2a2e36'));
      car.push(poly([[sx1, Yc(2.72), 0.97], [sx1, Yc(3.25), 0.95], [sx1, Yc(2.72), 1.33]], '#2a2e36'));
      // headlights and a dark lower grille on the nose
      const yf = Yc(4.79) - 0.02;
      car.push(poly([[cx0 + 0.08, yf, 0.6], [cx0 + 0.55, yf, 0.6], [cx0 + 0.55, yf, 0.68], [cx0 + 0.08, yf, 0.7]], '#fff4d6', ' style="filter:drop-shadow(0 0 2px #fff4d6)"'));
      car.push(poly([[cx1 - 0.55, yf, 0.6], [cx1 - 0.08, yf, 0.6], [cx1 - 0.08, yf, 0.7], [cx1 - 0.55, yf, 0.68]], '#fff4d6', ' style="filter:drop-shadow(0 0 2px #fff4d6)"'));
      car.push(poly([[cx0 + 0.5, yf, 0.36], [cx1 - 0.5, yf, 0.36], [cx1 - 0.5, yf, 0.46], [cx0 + 0.5, yf, 0.46]], '#3a3f47'));
      const wheel = u => { const r = 0.34, a = [], hub = []; for (let i = 0; i < 20; i++) { const t = i / 20 * 2 * Math.PI; a.push([side + e * 0.02, Yc(u) + r * Math.cos(t), 0.34 + r * Math.sin(t)]); hub.push([side + e * 0.03, Yc(u) + r * 0.5 * Math.cos(t), 0.34 + r * 0.5 * Math.sin(t)]); } return poly(a, '#0c0d10') + poly(hub, '#9aa1ab'); };
      car.push(wheel(1.2), wheel(3.85));
      return car.join('');
    };
    const win = (x0, x1, z0, z1, fill, frame = '#121418') => poly([[x0, -0.01, z0], [x1, -0.01, z0], [x1, -0.01, z1], [x0, -0.01, z1]], fill)
      + `<path d="${path([[x0, -0.02, z0], [x1, -0.02, z0], [x1, -0.02, z1], [x0, -0.02, z1], [x0, -0.02, z0]])}" fill="none" stroke="${frame}" stroke-width="1.6"/>`;
    // a roller shutter or roller door: a light panel with slats
    const shutter = (x0, x1, z0, z1, col, n) => poly([[x0, -0.01, z0], [x1, -0.01, z0], [x1, -0.01, z1], [x0, -0.01, z1]], col)
      + `<path d="${Array.from({ length: n - 1 }, (_, k) => path([[x0, -0.02, z0 + (z1 - z0) * (k + 1) / n], [x1, -0.02, z0 + (z1 - z0) * (k + 1) / n]])).join(' ')}" stroke="rgba(0,0,0,.22)" stroke-width=".6"/>`;
    // a linked roller shutter: its box above the window (unless the house has one there already) and the curtain
    // let down as far as the shutter is closed; tap it to open Home Assistant's controls for it
    const covers = this._covers(d), pctTxt = v => `${Math.round(v)}%`;
    const roller = (w, x0, x1, z0, z1, hasBox = false) => {
      const c = covers[w];
      if (!c) return '';
      const zb = z1 + 0.22, down = (z1 - z0) * (1 - c.open / 100), zc = z1 - down, n = Math.max(1, Math.round(down / 0.14));
      let g = hasBox ? '' : poly([[x0 - 0.05, -0.03, z1], [x1 + 0.05, -0.03, z1], [x1 + 0.05, -0.03, zb], [x0 - 0.05, -0.03, zb]], '#aeb3ba')
        + `<path d="${path([[x0 - 0.05, -0.035, z1], [x1 + 0.05, -0.035, z1]])}" stroke="rgba(0,0,0,.3)" stroke-width=".6"/>`;
      if (down > 0.01) g += shutter(x0, x1, zc, z1, '#9ea4ad', n)
        + `<path d="${path([[x0, -0.035, zc], [x1, -0.035, zc]])}" stroke="#6b717a" stroke-width="1.1"/>`;
      const hit = poly([[x0 - 0.05, -0.04, z0], [x1 + 0.05, -0.04, z0], [x1 + 0.05, -0.04, zb], [x0 - 0.05, -0.04, zb]], 'transparent');
      return `<g class="cover" data-cover="${esc(c.ent)}"><title>${esc(c.name)}: ${esc(c.known ? pctTxt(c.open) : '—')}</title>${g}${hit}</g>`;
    };
    const lit = (house || 0) > 30;
    const lay = {}; // where the labels go: [anchor, x, y]
    let solarAnchor = null;
    if (other) {
      const later = [];
      extraHouse(style, { P, poly, path, box, cable, id, parts, lay, dark: this.dark, lit, wx, snowy, snowRim, roller, carModel, hasSolar, solar, charger, charging, carHere, evW, evBack, b, bat, grid,
        use: (house || 0) + dev, C, VB, later, tint });
      if (!hasSolar) delete lay.solar;
      parts.push(...later.map(f => f())); // in front of the house: the car, a balcony's rail
    } else if (semi) {
      // a semi-detached pair as seen from the street: the neighbours on the left (plain and a little darker),
      // ours on the right with a flat-roofed carport beside it; the street runs along the front
      const Xl = -1.6, Xp = 4, Xr = 11, Xa = 17, ga = 2.9, yw = -0.04;
      // the street along the front
      parts.push(poly([[-40, -9, 0], [26, -9, 0], [26, -30, 0], [-40, -30, 0]], snowy ? (wx.night ? '#3e444d' : '#a4adb8') : '#1d2024'));
      parts.push(`<path d="${path([[-40, -9, 0], [26, -9, 0]])}" stroke="rgba(255,255,255,.12)" stroke-width="1"/>`);
      // the paved drive in front of our half and the garage
      parts.push(poly([[Xp + 4.6, 0, 0], [Xa + 0.3, 0, 0], [Xa + 0.3, -9, 0], [Xp + 4.6, -9, 0]], `url(#${id('drive')})`));
      parts.push(`<path d="${[1, 2, 3, 4, 5, 6, 7, 8].map(k => path([[Xp + 4.6, -k, 0], [Xa + 0.3, -k, 0]])).join(' ')}" stroke="rgba(255,255,255,.05)" stroke-width=".8"/>`);
      // the house itself is drawn into a group, so the neighbours' half can be shown out of focus below
      const g0 = parts.length;
      // the right gable end with its tall narrow window, the front wall, the roof; first the back slope, which
      // shows past the gable where the roof overhangs it (else the sky would show through there)
      parts.push(poly([[Xl - o, D / 2, H], [Xr + o, D / 2, H], [Xr + o, D + o, he], [Xl - o, D + o, he]], C.roof));
      parts.push(poly([[Xr, 0, 0], [Xr, D, 0], [Xr, D, h], [Xr, D / 2, H], [Xr, 0, h]], C.end));
      // the underside of the overhang along the gable
      parts.push(poly([[Xr, -o, he], [Xr, D / 2, H], [Xr, D + o, he], [Xr + o, D + o, he], [Xr + o, D / 2, H], [Xr + o, -o, he]], '#202328'));
      parts.push(poly([[Xr + 0.01, D / 2 - 0.25, 2.2], [Xr + 0.01, D / 2 + 0.25, 2.2], [Xr + 0.01, D / 2 + 0.25, 6.0], [Xr + 0.01, D / 2 - 0.25, 6.0]], '#232a35'));
      parts.push(poly([[Xl, 0, 0], [Xr, 0, 0], [Xr, 0, h], [Xl, 0, h]], `url(#${id('wall')})`));
      // our chimney behind the ridge (the front slope hides its foot)
      const chx = 4.7, chy = D * 0.68, chTop = H + 0.6;
      parts.push(box(chx, chx + 0.6, chy, chy + 0.5, H - 0.6, chTop, { top: '#1b1d22', side: '#3b3f47', front: '#4a4f58' }));
      parts.push(box(chx - 0.08, chx + 0.68, chy - 0.08, chy + 0.58, chTop, chTop + 0.12, { top: '#2a2d33', side: '#555b64', front: '#60666f' }));
      if (snowy) parts.push(snowRim([chx - 0.08, chy - 0.08, chTop + 0.12], [chx + 0.68, chy - 0.08, chTop + 0.12], 2));
      parts.push(poly([slope(Xl - o, 0), slope(Xr + o, 0), slope(Xr + o, 1), slope(Xl - o, 1)], C.roof));
      parts.push(`<path d="${path([[Xr + o, -o, he], [Xr + o, D / 2, H], [Xr + o, D + o, he]])}" fill="none" stroke="${C.verge}" stroke-width="3" stroke-linejoin="round"/>`);
      parts.push(`<path d="${path([slope(Xl - o, 0), slope(Xr + o, 0)])}" fill="none" stroke="${C.verge}" stroke-width="2.6"/>`);
      parts.push(`<path d="${path([slope(Xl - o, 0), slope(Xl - o, 1)])} ${path([slope(Xl - o, 1), slope(Xr + o, 1)])}" fill="none" stroke="#4a5059" stroke-width="1.4" stroke-linecap="round"/>`);
      // the small front gable in the middle, across both halves: it stands on the eaves, its verges end there too
      const cg0 = 1.2, cg1 = 6.8, cgz = h + 1.05, gy = -o, vy = -o - 0.05;
      parts.push(poly([[cg0, gy, he], [cg1, gy, he], [Xp, gy, cgz]], C.wallTop));
      parts.push(`<path d="${path([[cg0 - 0.35, vy, he], [Xp, vy, cgz + 0.2], [cg1 + 0.35, vy, he]])}" fill="none" stroke="${C.verge}" stroke-width="2.6" stroke-linejoin="round"/>`);
      if (snowy) parts.push(snowRim(slope(Xl - o, 0), slope(Xr + o, 0), 5), snowRim(slope(Xl - o, 1), slope(Xr + o, 1), 4),
        snowRim([Xr + o, -o, he], [Xr + o, D / 2, H], 3.6), snowRim([cg0 - 0.35, vy, he], [Xp, vy, cgz + 0.2], 2.6),
        snowRim([Xp, vy, cgz + 0.2], [cg1 + 0.35, vy, he], 2.6));
      // our solar panels, right of the front gable
      if (hasSolar) {
        const x0 = 7.2, x1 = Xr - 0.3, v0 = 0.14, v1 = 0.9;
        slopePanels(slope, x0, x1, v0, v1, 4);
        if (snowy) parts.push(snowRim(slope(x0, v1), slope(x1, v1), 3));
        solarAnchor = P(...slope((x0 + x1) / 2, 0.55));
      }
      // the neighbours, kept simple: a few plain windows in the same wall
      const nwin = (x0, x1, z0, z1) => poly([[x0, -0.01, z0], [x1, -0.01, z0], [x1, -0.01, z1], [x0, -0.01, z1]], '#20252d');
      parts.push(nwin(-1.1, -0.1, 3.0, 4.3), nwin(0.5, 1.5, 3.0, 4.3), nwin(2.1, 3.1, 3.0, 4.3), nwin(-1.2, 1.0, 0.6, 2.3), nwin(1.8, 2.7, 1.2, 2.0));
      // our half: a hint of brickwork, three windows upstairs (the left one with a roller shutter), the big window
      // below (warm when the house uses power, a panel under it) and a small window; light frames
      const FR = '#9aa0a8';
      parts.push(`<path d="${Array.from({ length: 20 }, (_, k) => path([[Xl, -0.015, 0.25 * (k + 1)], [Xr - 0.05, -0.015, 0.25 * (k + 1)]])).join(' ')}" stroke="rgba(255,255,255,.028)" stroke-width=".5"/>`);
      [4.6, 6.3, 8.0].forEach((ux, k) => parts.push(win(ux, ux + 1.1, 3.0, 4.15, '#232a35', FR), shutter(ux - 0.05, ux + 1.15, 4.15, 4.38, '#aeb3ba', 1),
        roller(`up${k + 1}`, ux, ux + 1.1, 3.0, 4.15, true)));
      const bw0 = 5.0, bw1 = 7.6;
      const bww = (bw1 - bw0 - 0.24) / 3;
      for (let k = 0; k < 3; k++) {
        const x0 = bw0 + k * (bww + 0.12);
        parts.push(win(x0, x0 + bww, 0.75, 2.4, lit ? `url(#${id('win')})` : '#232a35', FR), win(x0, x0 + bww, 0.35, 0.75, '#2a2f38', FR));
      }
      // a house plant on the sill behind the middle pane: a dark silhouette against the warm light
      {
        const [px, py] = P((bw0 + bw1) / 2, -0.012, 0.75), u = K, leaf = lit ? '#2f3a26' : '#1b2027', pot = lit ? '#4a3a2c' : '#22262d';
        const top = py - 0.26 * u;
        let g = '';
        for (const [a, l] of [[-32, 0.5], [-16, 0.72], [0, 0.86], [17, 0.68], [32, 0.48]]) {
          const rad = a * Math.PI / 180, cx = px + Math.sin(rad) * l * u / 2, cy = top - Math.cos(rad) * l * u / 2;
          g += `<path d="M${px.toFixed(1)} ${top.toFixed(1)} L${cx.toFixed(1)} ${cy.toFixed(1)}" stroke="${leaf}" stroke-width=".5"/>`
            + `<ellipse cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" rx="${(0.09 * u).toFixed(1)}" ry="${(l * u / 2).toFixed(1)}" transform="rotate(${a} ${cx.toFixed(1)} ${cy.toFixed(1)})" fill="${leaf}"/>`;
        }
        g += `<polygon points="${[[-0.17, -0.27], [0.17, -0.27], [0.13, 0], [-0.13, 0]].map(([dx, dy]) => `${(px + dx * u).toFixed(1)},${(py + dy * u).toFixed(1)}`).join(' ')}" fill="${pot}"/>`;
        parts.push(`<g opacity="${lit ? 0.92 : 0.8}">${g}</g>`);
      }
      parts.push(roller('down', bw0, bw1, 0.35, 2.4));
      if (lit) parts.push(`<ellipse cx="${P((bw0 + bw1) / 2, -1.2, 0)[0].toFixed(1)}" cy="${P(0, -1.2, 0)[1].toFixed(1)}" rx="34" ry="6" fill="url(#${id('spill')})"/>`);
      // a rain pipe down the corner, from under the gutter (the eaves stand out in front of the wall)
      const pz = he - (o - 0.05) * 0.42;
      parts.push(`<path d="${path([[Xr - 0.05, -0.05, pz], [Xr - 0.05, -0.05, 0.05]])}" stroke="#6b717a" stroke-width="1.3"/>`);
      // a shallow depth of field: the house drawn sharp on our side and blurred on the neighbours' side, with a
      // soft change just left of the party wall
      {
        const art = parts.splice(g0).join(''), xb = P(Xp, 0, 0)[0], r = `x="${VB[0]}" y="${VB[1]}" width="${VB[2]}" height="${VB[3]}"`;
        parts.push(`<defs><g id="${id('semi')}">${art}</g>`
          // the blurred copy lies fully opaque under the whole change (two half-masked copies over each other would
          // only cover ~75 % there and let the trees and the sun behind the roof shine through); the sharp copy on top
          + `<linearGradient id="${id('dofg')}" gradientUnits="userSpaceOnUse" x1="${(xb + 10).toFixed(1)}" x2="${(xb + 16).toFixed(1)}" y1="0" y2="0"><stop offset="0" stop-color="white"/><stop offset="1" stop-color="black"/></linearGradient>`
          + `<linearGradient id="${id('dofs')}" gradientUnits="userSpaceOnUse" x1="${(xb - 60).toFixed(1)}" x2="${(xb + 10).toFixed(1)}" y1="0" y2="0"><stop offset="0" stop-color="black"/><stop offset="1" stop-color="white"/></linearGradient>`
          + `<mask id="${id('soft')}" maskUnits="userSpaceOnUse" ${r}><rect ${r} fill="url(#${id('dofg')})"/></mask>`
          + `<mask id="${id('sharp')}" maskUnits="userSpaceOnUse" ${r}><rect ${r} fill="url(#${id('dofs')})"/></mask>`
          + `<filter id="${id('dof')}" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="1.8"/></filter></defs>`
          + `<g mask="url(#${id('soft')})"><use href="#${id('semi')}" filter="url(#${id('dof')})"/></g>`
          + `<use href="#${id('semi')}" mask="url(#${id('sharp')})"/>`);
      }
      // the open carport on the right under a flat roof: the meter cupboard on its back wall by the house, further
      // along two light garage doors with the home battery between them, two downlights
      const cb = 3.0, cz = 2.6;
      parts.push(poly([[Xr, 0, 0], [Xa, 0, 0], [Xa, D, 0], [Xr, D, 0]], '#25282d'));
      parts.push(poly([[Xr, cb, 0], [Xa, cb, 0], [Xa, cb, cz], [Xr, cb, cz]], '#2d3036'));
      const gdoor = (x0, x1) => poly([[x0, cb - 0.01, 0], [x1, cb - 0.01, 0], [x1, cb - 0.01, 2.15], [x0, cb - 0.01, 2.15]], '#80868f')
        + `<path d="${[1, 2, 3, 4, 5].map(k => path([[x0, cb - 0.02, 2.15 * k / 6], [x1, cb - 0.02, 2.15 * k / 6]])).join(' ')}" stroke="rgba(0,0,0,.18)" stroke-width=".6"/>`;
      parts.push(gdoor(11.9, 13.9), gdoor(15.25, 16.55));
      for (const lx of [11.5, 15.9]) {
        const c = P(lx, cb, 1.7), dot = P(lx, 1.1, cz);
        parts.push(`<ellipse cx="${c[0].toFixed(1)}" cy="${c[1].toFixed(1)}" rx="16" ry="14" fill="url(#${id('glow')})"/>`
          + `<circle cx="${dot[0].toFixed(1)}" cy="${dot[1].toFixed(1)}" r="1.1" fill="#fff4d6" style="filter:drop-shadow(0 0 2px #fff4d6)"/>`);
      }
      // light lines, all meeting at the meter cupboard: it hangs low on the carport's back wall, right by the house,
      // under the roof's edge; each line has its own place: solar and house into its left side, the charger and the
      // grid out of the bottom and across the floor, the battery out of its right side along the back wall
      const mx0 = Xr + 0.15, mx1 = Xr + 0.85, mxc = (mx0 + mx1) / 2, mz0 = 0.25, mz1 = 1.25;
      // a line that runs back along the side wall while it drops by `lift` shows as one level line (straight from the
      // front) or one short level step (from the side) from the front wall into the left side of the meter cupboard
      const my = cb - 0.12, lift = (my - yw) * 0.42, zs = 1.05, zh = 0.55;
      const chx0 = 8.3, chx1 = 8.65;
      if (hasSolar) parts.push(cable([[Xr - 0.35, yw, h - 0.05], [Xr - 0.35, yw, zs + lift], [Xr, yw, zs + lift], [Xr, my, zs], [mx0, my, zs]], solar, false, tint.sun));
      parts.push(cable([[mx0, my, zh], [Xr, my, zh], [Xr, yw, zh + lift], [bw1, yw, zh + lift]], (house || 0) + dev, false, tint.house));
      // the grid line comes from the bottom edge up the drive, parallel to its side and about halfway between the
      // car and the drive's edge, then across the carport floor and up into the bottom of the meter cupboard
      const gx = mx1 - 0.07, gdx = 14.6, gyB = -(VB[1] + VB[3] + 4) / (K * 0.42), gyL = -(VB[1] + VB[3] - 14) / (K * 0.42);
      parts.push(cable([[gx, my, mz0], [gx, my, 0.02], [gx, -0.35, 0], [gdx, -0.35, 0], [gdx, gyB, 0]], grid || 0, (grid || 0) > 0, tint.grid));
      if (charger) {
        // along the foot of the wall, then up and into the charger's right side
        const cx = chx1 + 0.3;
        parts.push(cable([[mx0 + 0.08, my, mz0], [mx0 + 0.08, my, 0.02], [mx0 + 0.08, -0.12, 0.02], [cx, -0.12, 0.02], [cx, -0.12, 0.9], [chx1, -0.12, 0.9]], charging ? evW : 0, evBack, tint.ev));
      }
      const bx0 = 14.2, bx1 = 15.05, by = cb - 0.45;
      if (b) {
        // out of the right side of the meter cupboard along the back wall (the battery hides the last bit)
        parts.push(cable([[mx1, my, 0.75], [bx0 + 0.3, my, 0.75]], bat, bat < 0, tint.bat));
      }
      // the charger low on the wall right of the big window, the car on the drive beside it while it is plugged in
      let carSvg = '';
      if (charger) {
        parts.push(box(chx0, chx1, -0.25, 0, 0.5, 1.3, { top: '#c9ced6', side: '#e8ebef', front: '#b9bfc8' }));
        parts.push(poly([[chx0 + 0.08, -0.26, 1.02], [chx1 - 0.08, -0.26, 1.02], [chx1 - 0.08, -0.26, 1.1], [chx0 + 0.08, -0.26, 1.1]], charging ? '#7ee396' : '#8b929c'));
        if (carHere) carSvg = carModel(10.0, 11.95, -7.6, P((chx0 + chx1) / 2, -0.25, 0.5));
        lay.ev = [P(chx0 + 0.05, -0.25, 0.5), -30, -1.4]; // the leader runs along the foot of the wall: under the window, clear of the car
      }
      const my0 = cb - 0.24, my1 = cb - 0.01;
      parts.push(box(mx0, mx1, my0, my1, mz0, mz1, { top: '#6a7079', side: '#454a52', front: '#555b64' }));
      const bolt = P(mxc, my0 - 0.01, (mz0 + mz1) / 2);
      parts.push(`<path d="M${(bolt[0] + 0.8).toFixed(1)} ${(bolt[1] - 4).toFixed(1)} L${(bolt[0] - 1.4).toFixed(1)} ${(bolt[1] + 0.4).toFixed(1)} L${(bolt[0] + 0.6).toFixed(1)} ${(bolt[1] + 0.4).toFixed(1)} L${(bolt[0] - 0.8).toFixed(1)} ${(bolt[1] + 4).toFixed(1)}" fill="none" stroke="#d5d9df" stroke-width=".8" stroke-linejoin="round"/>`);
      if (b) {
        parts.push(box(bx0, bx1, by, by + 0.4, 0.15, 2.0, { top: '#ffffff', side: '#c5cbd3', front: `url(#${id('bat')})` }));
        const soc = clamp(b.soc || 0, 0, 100) / 100;
        parts.push(poly([[bx0 + 0.12, by - 0.01, 0.35], [bx0 + 0.19, by - 0.01, 0.35], [bx0 + 0.19, by - 0.01, 0.35 + 1.45 * soc], [bx0 + 0.12, by - 0.01, 0.35 + 1.45 * soc]], C.line, ` style="filter:drop-shadow(0 0 2px ${C.line})"`));
        lay.bat = [P((bx0 + bx1) / 2, by, 2.0), 250, -100];
      }
      // the carport's right wall and its flat roof
      parts.push(box(Xa - 0.3, Xa, 0, D, 0, cz, { top: '#33373e', side: C.end, front: `url(#${id('wall')})` }));
      // straight from the front its top would cover the eaves of the house: there it starts beside the verge
      const cr0 = front ? Xr + o + 0.08 : Xr;
      parts.push(box(cr0, Xa + 0.2, -0.1, D + 0.2, cz, ga, { top: '#2a2d33', side: '#5a6069', front: '#8d939b' }));
      if (snowy) parts.push(snowRim([cr0, -0.1, ga], [Xa + 0.2, -0.1, ga], 4));
      // the front garden: shrubs and a garden light
      parts.push(bushes());
      const lamp = P(5.0, -4.6, 0);
      parts.push(`<ellipse cx="${lamp[0]}" cy="${lamp[1] + 1}" rx="12" ry="4" fill="url(#${id('spill')})"/>`
        + `<rect x="${lamp[0] - 1.1}" y="${lamp[1] - 10}" width="2.2" height="10" fill="#3a3f47"/>`
        + `<rect x="${lamp[0] - 1.4}" y="${lamp[1] - 11.5}" width="2.8" height="2.4" fill="#ffe2a8" style="filter:drop-shadow(0 0 3px #ffe2a8)"/>`);
      // a letterbox on a post by the street
      parts.push(box(7.98, 8.1, -8.36, -8.24, 0, 1.0, { top: '#2b2e34', side: '#2b2e34', front: '#3a3e45' }));
      parts.push(box(7.78, 8.3, -8.55, -8.1, 1.0, 1.42, { top: '#3b4049', side: '#2a2e35', front: '#4b515a' }));
      parts.push(poly([[7.88, -8.56, 1.27], [8.2, -8.56, 1.27], [8.2, -8.56, 1.31], [7.88, -8.56, 1.31]], '#1b1d22'));
      parts.push(carSvg);
      // smoke from the chimney when it is cold outside
      if (wx && wx.cold) parts.push(...chimneySmoke(P(chx + 0.3, chy + 0.25, chTop + 0.15), wx));
      if (solarAnchor) lay.solar = [solarAnchor, solarAnchor[0], -165];
      lay.house = [P(6.0, 0, 1.9), -30, -66];
      lay.grid = [P(gdx, gyL, 0), 214, P(gdx, gyL, 0)[1] - 18];
    } else if (terraced) {
      // a row of terraced houses as seen from the street: ours in the middle, the neighbours on both sides
      // (mirrored, plain and a little darker) and the row running on out of the picture
      const HW = 6.4, X0 = 4, X1 = X0 + HW, Xl = X0 - 2 * HW, Xr = X1 + 2 * HW, yw = -0.04;
      const sY = P(0, -6, 0)[1];
      parts.push(`<rect x="${VB[0]}" y="${sY.toFixed(1)}" width="${VB[2]}" height="${(VB[1] + VB[3] - sY).toFixed(1)}" fill="${snowy ? (wx.night ? '#3e444d' : '#a4adb8') : '#1d2024'}"/>`);
      parts.push(`<path d="M${VB[0]} ${sY.toFixed(1)} H${VB[0] + VB[2]}" stroke="rgba(255,255,255,.12)" stroke-width="1"/>`);
      // our front garden is paved: the car stands on it
      parts.push(poly([[X0 + 0.1, 0, 0], [X1 - 0.1, 0, 0], [X1 - 0.1, -6, 0], [X0 + 0.1, -6, 0]], `url(#${id('drive')})`));
      parts.push(`<path d="${[1, 2, 3, 4, 5].map(k => path([[X0 + 0.1, -k, 0], [X1 - 0.1, -k, 0]])).join(' ')}" stroke="rgba(255,255,255,.05)" stroke-width=".8"/>`);
      // the front wall and the roof of the whole row
      parts.push(poly([[Xl, 0, 0], [Xr, 0, 0], [Xr, 0, h], [Xl, 0, h]], `url(#${id('wall')})`));
      // one long roof: a little lighter than the sky, with rows of tiles and a seam between the houses
      parts.push(poly([slope(Xl - o, 0), slope(Xr + o, 0), slope(Xr + o, 1), slope(Xl - o, 1)], `url(#${id('roofrow')})`));
      parts.push(`<path d="${[0.12, 0.24, 0.36, 0.48, 0.6, 0.72, 0.84].map(v => path([slope(Xl - o, v), slope(Xr + o, v)])).join(' ')} ${[Xl + HW, X0, X1, X1 + HW].map(x => path([slope(x, 0), slope(x, 1)])).join(' ')}" stroke="rgba(0,0,0,.32)" stroke-width=".7" fill="none"/>`);
      parts.push(`<path d="${path([slope(Xl - o, 0), slope(Xr + o, 0)])}" fill="none" stroke="${C.verge}" stroke-width="2.6"/>`);
      parts.push(`<path d="${path([slope(Xl - o, 1), slope(Xr + o, 1)])}" fill="none" stroke="#565c66" stroke-width="1.6" stroke-linecap="round"/>`);
      // the neighbours: door, window, two windows upstairs, a hedge in front; each mirrors the next one
      const neighbour = (x0, flip) => {
        const m = x => flip ? x0 + HW - (x - x0) : x, out = [];
        const span = (a, b) => [Math.min(m(a), m(b)), Math.max(m(a), m(b))];
        const [d0, d1] = span(x0 + 0.5, x0 + 1.5), [w0, w1] = span(x0 + 2.1, x0 + 5.9);
        out.push(win(d0, d1, 0, 2.25, '#2a2e35'));
        out.push(poly([[d0 - 0.15, -0.3, 2.3], [d1 + 0.15, -0.3, 2.3], [d1 + 0.15, 0, 2.3], [d0 - 0.15, 0, 2.3]], '#3b4048'));
        out.push(flip ? shutter(w0, w1, 0.25, 2.3, '#7c8189', 8) : win(w0, w1, 0.25, 2.3, '#232a35'));
        const [u0, u1] = span(x0 + 0.5, x0 + 2.5), [v0, v1] = span(x0 + 3.1, x0 + 5.9);
        out.push(win(u0, u1, 3.2, 4.6, '#232a35'), flip ? win(v0, v1, 3.2, 4.6, '#232a35') : shutter(v0, v1, 3.2, 4.6, '#7c8189', 6));
        out.push(poly([[x0, -0.03, 0], [x0 + HW, -0.03, 0], [x0 + HW, -0.03, h], [x0, -0.03, h]], 'rgba(10,12,16,.32)'));
        out.push(poly([slope(x0, 0), slope(x0 + HW, 0), slope(x0 + HW, 1), slope(x0, 1)], 'rgba(10,12,16,.16)'));
        const hd0 = flip ? x0 + 0.3 : x0 + 1.8, hd1 = flip ? x0 + HW - 1.8 : x0 + HW - 0.3;
        out.push(box(hd0, hd1, -3.2, -2.9, 0, 0.75, { top: '#1f2a20', side: '#162016', front: '#1b241b' }));
        if (snowy) out.push(snowRim([hd0, -3.05, 0.75], [hd1, -3.05, 0.75], 2.4));
        return out.join('');
      };
      parts.push(neighbour(Xl, false), neighbour(Xl + HW, true), neighbour(X1, true), neighbour(X1 + HW, false));
      parts.push(`<path d="${[Xl + HW, X0, X1, X1 + HW].map(x => path([[x, -0.04, 0], [x, -0.04, h]])).join(' ')}" stroke="rgba(0,0,0,.4)" stroke-width="1"/>`);
      // our house: the charger and the big window (warm when the house uses power), the battery and the front door
      // under a small canopy, two windows upstairs
      const bw0 = X0 + 0.75, bw1 = X0 + 2.8;
      parts.push(win(bw0, bw1, 0.25, 2.3, lit ? `url(#${id('win')})` : '#232a35'));
      parts.push(`<path d="${path([[(bw0 + bw1) / 2, -0.02, 0.25], [(bw0 + bw1) / 2, -0.02, 2.3]])}" stroke="#121418" stroke-width="1.6"/>`);
      parts.push(roller('down', bw0, bw1, 0.25, 2.3));
      if (lit) parts.push(`<ellipse cx="${P((bw0 + bw1) / 2, -1.2, 0)[0].toFixed(1)}" cy="${P(0, -1.2, 0)[1].toFixed(1)}" rx="30" ry="6" fill="url(#${id('spill')})"/>`);
      const dr0 = X0 + 4.95, dr1 = X0 + 5.95;
      parts.push(win(dr0, dr1, 0, 2.25, '#2a2e35'), poly([[dr0 + 0.15, -0.02, 1.5], [dr1 - 0.15, -0.02, 1.5], [dr1 - 0.15, -0.02, 2.0], [dr0 + 0.15, -0.02, 2.0]], '#3d4654'));
      parts.push(box(dr0 - 0.15, dr1 + 0.15, -0.45, 0, 2.3, 2.45, { top: '#4a5059', side: '#33373e', front: '#3b4048' }));
      if (snowy) parts.push(snowRim([dr0 - 0.15, -0.22, 2.45], [dr1 + 0.15, -0.22, 2.45], 2.4));
      parts.push(win(X0 + 0.6, X0 + 2.6, 3.2, 4.6, '#232a35'), win(X0 + 4.0, X0 + 6.0, 3.2, 4.6, '#232a35'));
      parts.push(roller('up1', X0 + 0.6, X0 + 2.6, 3.2, 4.6), roller('up2', X0 + 4.0, X0 + 6.0, 3.2, 4.6));
      // the roof: snow rims and our solar panels
      if (snowy) parts.push(snowRim(slope(Xl - o, 0), slope(Xr + o, 0), 5), snowRim(slope(Xl - o, 1), slope(Xr + o, 1), 4));
      if (hasSolar) {
        const x0 = X0 + 0.3, x1 = X1 - 0.3, v0 = 0.14, v1 = 0.9;
        slopePanels(slope, x0, x1, v0, v1, 4);
        if (snowy) parts.push(snowRim(slope(x0, v1), slope(x1, v1), 3));
        solarAnchor = P(...slope((x0 + x1) / 2, 0.55));
      }
      // light lines on the wall, all meeting at the box between the upstairs windows
      const jx0 = X0 + 2.9, jx1 = X0 + 3.45, jxc = (jx0 + jx1) / 2, jz0 = 2.5, jz1 = 3.15;
      if (hasSolar) parts.push(cable([[jxc, yw, h - 0.05], [jxc, yw, jz1]], solar, false, tint.sun));
      parts.push(cable([[jx0, yw, 2.8], [(bw0 + bw1) / 2 + 0.3, yw, 2.8], [(bw0 + bw1) / 2 + 0.3, yw, 2.32]], (house || 0) + dev, false, tint.house));
      const gY = sY + 5, gEnd = [VB[0] + VB[2] - 4, gY], gx = X1 - 0.2;
      parts.push(cable([[jx1, yw, 2.95], [gx, yw, 2.95], [P(gx, yw, 0)[0], gY], gEnd], grid || 0, (grid || 0) > 0, tint.grid));
      // the charger on the wall left of the big window, the car on the front garden in front of it while it is plugged in
      let carSvg = '';
      if (charger) {
        const cx0 = X0 + 0.2, cx1 = X0 + 0.55, cxm = (cx0 + cx1) / 2;
        parts.push(cable([[jx0, yw, 2.95], [cxm, yw, 2.95], [cxm, yw, 1.7]], charging ? evW : 0, evBack, tint.ev));
        parts.push(box(cx0, cx1, -0.2, 0, 0.9, 1.7, { top: '#c9ced6', side: '#e8ebef', front: '#b9bfc8' }));
        parts.push(poly([[cx0 + 0.08, -0.21, 1.42], [cx1 - 0.08, -0.21, 1.42], [cx1 - 0.08, -0.21, 1.5], [cx0 + 0.08, -0.21, 1.5]], charging ? '#7ee396' : '#8b929c'));
        if (carHere) carSvg = carModel(X0 + 0.3, X0 + 2.25, -5.5, P(cxm, -0.2, 0.9));
        lay.ev = [P(cx0, -0.2, 1.3), -30, -66];
      }
      if (b) {
        const ba0 = X0 + 3.5, ba1 = X0 + 4.2, bam = (ba0 + ba1) / 2;
        parts.push(cable([[jx1, yw, 2.62], [bam, yw, 2.62], [bam, yw, 2.0]], bat, bat < 0, tint.bat));
        parts.push(box(ba0, ba1, -0.3, 0, 0.45, 2.0, { top: '#ffffff', side: '#c5cbd3', front: `url(#${id('bat')})` }));
        const soc = clamp(b.soc || 0, 0, 100) / 100;
        parts.push(poly([[ba0 + 0.1, -0.31, 0.6], [ba0 + 0.17, -0.31, 0.6], [ba0 + 0.17, -0.31, 0.6 + 1.25 * soc], [ba0 + 0.1, -0.31, 0.6 + 1.25 * soc]], C.line, ` style="filter:drop-shadow(0 0 2px ${C.line})"`));
        lay.bat = [P(bam, -0.3, 2.0), 250, -112];
      }
      parts.push(box(jx0, jx1, -0.16, 0, jz0, jz1, { top: '#5d636c', side: '#3a3e45', front: '#4a4f57' }));
      parts.push(carSvg);
      if (solarAnchor) lay.solar = [solarAnchor, solarAnchor[0], -165];
      lay.house = [P(X0 + 1.4, 0, 1.6), -30, -112];
      lay.grid = [gEnd, 252, 58];
    } else {
      // the driveway in front of the garage
      parts.push(poly([[0.3, 0, 0], [5.8, 0, 0], [5.8, -7, 0], [0.3, -7, 0]], `url(#${id('drive')})`));
      parts.push(`<path d="${path([[0.3, 0, 0], [0.3, -7, 0]])} ${path([[5.8, 0, 0], [5.8, -7, 0]])}" stroke="rgba(255,255,255,.07)" stroke-width="1"/>`);
      // left gable end, front wall, roof
      parts.push(poly([[0, 0, 0], [0, D, 0], [0, D, h], [0, D / 2, H], [0, 0, h]], C.end));
      parts.push(poly([[0, 0, 0], [W, 0, 0], [W, 0, h], [0, 0, h]], `url(#${id('wall')})`));
      // the garage on the left: open with its light on when a charger is configured, else a closed door
      const gx0 = 0.5, gx1 = 5.6, gz = 2.95, gd = 5.4, opening = [[gx0, 0, 0], [gx1, 0, 0], [gx1, 0, gz], [gx0, 0, gz]];
      let evAnchor = null, carSvg = '';
      const afterWall = [];
      if (charger) {
        parts.push(`<clipPath id="${id('gar')}"><polygon points="${pts(opening)}"/></clipPath>`);
        const inner = [poly([[gx0, gd, 0], [gx1, gd, 0], [gx1, gd, gz], [gx0, gd, gz]], '#191c21'),
          poly([[gx0, 0, 0], [gx1, 0, 0], [gx1, gd, 0], [gx0, gd, 0]], '#202329'),
          poly([[gx1, 0, 0], [gx1, gd, 0], [gx1, gd, gz], [gx1, 0, gz]], '#15171b'),
          `<ellipse cx="${P(3, 2, gz)[0].toFixed(1)}" cy="${(P(3, 2, gz)[1] + 16).toFixed(1)}" rx="44" ry="24" fill="url(#${id('glow')})"/>`];
        // the charger on the right-hand wall inside, its light green while it charges
        const chY0 = 2.3, chY1 = 2.8, chX = gx1 - 0.16;
        inner.push(box(chX, gx1, chY0, chY1, 1.0, 1.85, { top: '#c9ced6', side: '#e8ebef', front: '#b9bfc8' }));
        inner.push(poly([[chX - 0.01, chY0 + 0.15, 1.55], [chX - 0.01, chY0 + 0.35, 1.55], [chX - 0.01, chY0 + 0.35, 1.65], [chX - 0.01, chY0 + 0.15, 1.65]], charging ? '#7ee396' : '#8b929c'));
        if (carHere) carSvg = carModel(2.0, 3.95, -4.75, P(chX, chY0 + 0.25, 1.0));
        parts.push(`<g clip-path="url(#${id('gar')})">${inner.join('')}</g>`);
        afterWall.push(carSvg);
        evAnchor = P(chX, (chY0 + chY1) / 2, 1.85);
      } else {
        parts.push(poly(opening, '#2b2f36'));
        for (let k = 1; k < 7; k++) parts.push(`<path d="${path([[gx0, -0.01, gz * k / 7], [gx1, -0.01, gz * k / 7]])}" stroke="#1f2227" stroke-width="1"/>`);
      }
      parts.push(`<path d="${path([[gx0, -0.01, 0], [gx0, -0.01, gz], [gx1, -0.01, gz], [gx1, -0.01, 0]])}" fill="none" stroke="#3f444c" stroke-width="1.2"/>`);
      parts.push(...afterWall);
      // the big window on the right, warm when the house uses power
      const wx0 = 10.3, wx1 = 13.9, wz0 = 0.15, wz1 = 2.7;
      parts.push(poly([[wx0, -0.01, wz0], [wx1, -0.01, wz0], [wx1, -0.01, wz1], [wx0, -0.01, wz1]], lit ? `url(#${id('win')})` : '#232a35'));
      parts.push(`<path d="${path([[wx0, -0.02, wz0], [wx1, -0.02, wz0], [wx1, -0.02, wz1], [wx0, -0.02, wz1], [wx0, -0.02, wz0]])} ${path([[(wx0 + wx1) / 2 - 0.6, -0.02, wz0], [(wx0 + wx1) / 2 - 0.6, -0.02, wz1]])} ${path([[wx1 - 0.6, -0.02, wz0], [wx1 - 0.6, -0.02, wz1]])}" fill="none" stroke="#121418" stroke-width="2"/>`);
      parts.push(roller('down', wx0, wx1, wz0, wz1));
      if (lit) parts.push(`<ellipse cx="${P((wx0 + wx1) / 2, -1.2, 0)[0].toFixed(1)}" cy="${P(0, -1.2, 0)[1].toFixed(1)}" rx="52" ry="8" fill="url(#${id('spill')})"/>`);
      // roof: the front slope with its verge, the left verge over the gable
      parts.push(poly([slope(-o, 0), slope(W + o, 0), slope(W + o, 1), slope(-o, 1)], C.roof));
      parts.push(`<path d="${path([[-o, -o, he], [-o, D / 2, H], [-o, D + o, he]])}" fill="none" stroke="${C.verge}" stroke-width="3" stroke-linejoin="round"/>`);
      parts.push(`<path d="${path([slope(-o, 0), slope(W + o, 0)])}" fill="none" stroke="${C.verge}" stroke-width="2.6"/>`);
      // snow: a soft rim along the gutter, the ridge and the gable edge, not the whole roof
      if (snowy) parts.push(snowRim(slope(-o, 0), slope(W + o, 0), 6), snowRim(slope(-o, 1), slope(W + o, 1), 4.5),
        snowRim([-o, -o, he], [-o, D / 2, H], 4));
      parts.push(`<path d="${path([slope(W + o, 0), slope(W + o, 1)])} ${path([slope(-o, 1), slope(W + o, 1)])}" fill="none" stroke="#4a5059" stroke-width="1.4" stroke-linecap="round"/>`);
      if (hasSolar) {
        const x0 = 5.4, x1 = W - 0.3, v0 = 0.12, v1 = 0.92;
        slopePanels(slope, x0, x1, v0, v1, 8);
        if (snowy) {
          // a thin ridge of snow on the upper edge of the panels
          parts.push(snowRim(slope(x0, v1), slope(x1, v1), 3.2));
        }
        solarAnchor = P(...slope((x0 + x1) / 2, 0.55));
      }
      // light lines on the wall, all meeting at the box in the middle
      const jx0 = 8.45, jx1 = 9.0, jxc = (jx0 + jx1) / 2, yw = -0.04;
      if (hasSolar) parts.push(cable([[jxc, yw, h - 0.05], [jxc, yw, 2.15]], solar, false, tint.sun));
      parts.push(cable([[jx1, yw, 1.8], [wx0, yw, 1.8]], (house || 0) + dev, false, tint.house));
      const gY = P(0, -1.1, 0)[1], gEnd = [P(W + 1.3, 0, 0)[0], gY];
      parts.push(cable([[jxc, yw, 1.45], [P(jxc, yw, 0)[0], gY], gEnd], grid || 0, (grid || 0) > 0, tint.grid));
      if (charger) parts.push(cable([[jx0 + 0.12, yw, 2.15], [jx0 + 0.12, yw, 2.95], [gx1 + 0.1, yw, 2.95]], charging ? evW : 0, evBack, tint.ev));
      let batAnchor = null;
      if (b) {
        parts.push(cable([[jx0, yw, 1.8], [7.45, yw, 1.8]], bat, bat < 0, tint.bat));
        // a white wall battery with a light strip that shows its charge
        parts.push(box(6.25, 7.45, -0.34, 0, 0.2, 2.45, { top: '#ffffff', side: '#c5cbd3', front: `url(#${id('bat')})` }));
        const soc = clamp(b.soc || 0, 0, 100) / 100;
        parts.push(poly([[6.38, -0.35, 0.4], [6.46, -0.35, 0.4], [6.46, -0.35, 0.4 + 1.85 * soc], [6.38, -0.35, 0.4 + 1.85 * soc]], C.line, ` style="filter:drop-shadow(0 0 2px ${C.line})"`));
        batAnchor = P(6.85, -0.34, 0.2);
      }
      parts.push(box(jx0, jx1, -0.16, 0, 1.45, 2.15, { top: '#5d636c', side: '#3a3e45', front: '#4a4f57' }));
      if (solarAnchor) lay.solar = [solarAnchor, solarAnchor[0] - 20, -156];
      lay.house = [P((wx0 + wx1) / 2 + 0.3, 0, wz1 - 0.6), 248, -98];
      if (evAnchor) lay.ev = [evAnchor, -30, -112];
      if (batAnchor) lay.bat = [batAnchor, batAnchor[0] - 34, 46];
      lay.grid = [gEnd, 252, 46];
    }
    if (wx) parts.push(weatherFront(wx, VB, id));
    // labels with leader lines, like a product shot
    const kw = w => f.watt(w == null ? null : Math.abs(w)), batKnown = now.bat != null;
    const cw = Math.max(280, this.clientWidth || 600), u = VB[2] / cw; // scene units per screen pixel
    const ts = this.textScale, fV = clamp(cw * 0.025, 14, 20) * u * ts, fC = clamp(cw * 0.016, 10.5, 13) * u * ts, ic = fV * 1.25, pad = fV * 0.62;
    const chip = (anchor, cx, cy, iconName, cap, valueHtml, valueLen, sub) => {
      if (this._config.hide_details) sub = '';
      const w = Math.max(cap.length * fC * 0.56, valueLen * fV * 0.6, sub ? sub.length * fC * 0.55 : 0) + ic + pad * 3;
      const hgt = fV * (sub ? 3.4 : 2.55), x0 = clamp(cx - w / 2, VB[0] + 3, VB[0] + VB[2] - 3 - w), y0 = cy - hgt / 2;
      const r1 = sub ? 0.31 : 0.42, r2 = sub ? 0.6 : 0.8;
      const inside = anchor[0] >= x0 + 8 && anchor[0] <= x0 + w - 8;
      const ly = anchor[1] < y0 ? y0 : y0 + hgt;
      const line = inside ? `M${anchor[0].toFixed(1)} ${anchor[1].toFixed(1)} V${ly}`
        : rpath([anchor, [anchor[0], cy], [anchor[0] < x0 ? x0 : x0 + w, cy]], 6);
      return `<path d="${line}" fill="none" stroke="rgba(255,255,255,.75)" stroke-width="${(1.2 * u).toFixed(2)}"/>
        <circle cx="${anchor[0].toFixed(1)}" cy="${anchor[1].toFixed(1)}" r="${(3 * u).toFixed(2)}" fill="#fff"/>
        <rect x="${x0.toFixed(1)}" y="${y0.toFixed(1)}" width="${w.toFixed(1)}" height="${hgt.toFixed(1)}" rx="${(10 * u).toFixed(1)}" fill="rgba(22,25,31,.88)" stroke="rgba(255,255,255,.2)" stroke-width="${u.toFixed(2)}"/>
        <svg x="${(x0 + pad).toFixed(1)}" y="${(y0 + (hgt - ic) / 2).toFixed(1)}" width="${ic.toFixed(1)}" height="${ic.toFixed(1)}" viewBox="0 0 24 24" fill="none" stroke="#e7eaf0" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">${LINE_ICONS[iconName]}</svg>
        <text x="${(x0 + pad * 2 + ic).toFixed(1)}" y="${(y0 + hgt * r1).toFixed(1)}" font-size="${fC.toFixed(2)}" fill="#c3c8d0">${esc(cap)}</text>
        <text x="${(x0 + pad * 2 + ic).toFixed(1)}" y="${(y0 + hgt * r2).toFixed(1)}" font-size="${fV.toFixed(2)}" font-weight="500" fill="#f4f5f7">${valueHtml}</text>
        ${sub ? `<text x="${(x0 + pad * 2 + ic).toFixed(1)}" y="${(y0 + hgt * 0.86).toFixed(1)}" font-size="${(fC * 0.95).toFixed(2)}" fill="#9aa3b1">${esc(sub)}</text>` : ''}`;
    };
    if (cw < 480 && lay.bat && lay.bat[2] === 46) lay.bat[1] = 20; // on a phone: beside the grid's label, not under it
    const labels = [];
    // under each live value: today's energy (from the measured quarters)
    const T = todayTotals(d, f), kwhT = v => `${f.n1(v)} kWh`, n1 = v => f.n1(v);
    if (lay.solar) labels.push(chip(...lay.solar, 'sun', f.s('fl_solar'), esc(kw(now.solar)), kw(solar).length, f.s('fl_today', { v: kwhT(T.solar) })));
    labels.push(chip(...lay.house, 'home', f.s('fl_house'), esc(kw(house == null ? null : house + dev)), kw((house || 0) + dev).length, f.s('fl_today', { v: kwhT(T.house) })));
    if (lay.ev) {
      const v = charging ? (evBack ? '−' : '') + kw(evW) : charger.offline || now.ev == null ? '—' : '0 W', socTxt = carHere && charger.soc != null ? f.pct(charger.soc) : '';
      labels.push(chip(...lay.ev, 'plug', f.s('fl_charger'), esc(v) + (socTxt ? ` <tspan font-size="${(fC * 1.15).toFixed(2)}" fill="#aab3c2">${esc(socTxt)}</tspan>` : ''), v.length + socTxt.length * 0.7,
        f.s('fl_today', { v: kwhT(T.ev) })));
    }
    if (lay.bat) {
      const v = batKnown && Math.abs(bat) < 15 ? f.pct(b.soc) : `${f.pct(b.soc)} · ${kw(batKnown ? bat : null)}`;
      labels.push(chip(...lay.bat, 'battery', f.s('fl_bat') + (Math.abs(bat) < 15 ? '' : ' · ' + f.s(bat > 0 ? 'fl_charging' : 'fl_discharging')), esc(v), v.length,
        f.s('fl_bat_today', { c: n1(T.charged), d: kwhT(T.discharged) })));
    }
    if (grid != null) labels.push(chip(...lay.grid, 'grid', `${f.s('fl_grid')}${Math.abs(grid) < 15 ? '' : ' · ' + f.s(grid >= 0 ? 'fl_import' : 'fl_export')}`, esc(kw(grid)), kw(grid).length,
      f.s('fl_grid_today', { i: n1(T.imp), e: kwhT(T.exp) })));
    if (this._config.hide_labels) labels.length = 0;
    const svg = `<svg data-own-scale viewBox="${VB.join(' ')}" role="img" aria-label="${esc(f.s('fl_title') + (wx ? ' · ' + wx.text : ''))}">
      <defs><linearGradient id="${id('panel')}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2d3856"/><stop offset=".55" stop-color="#1d2438"/><stop offset="1" stop-color="#262f49"/></linearGradient>
        <linearGradient id="${id('sky')}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${sky[0]}"/><stop offset="1" stop-color="${sky[1]}"/></linearGradient>
        <linearGradient id="${id('gnd')}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${gnd[0]}"/><stop offset="1" stop-color="${gnd[1]}"/></linearGradient>
        <linearGradient id="${id('wall')}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${C.wallTop}"/><stop offset="1" stop-color="${C.wallBot}"/></linearGradient>
        <linearGradient id="${id('bat')}" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#e9ecf0"/><stop offset="1" stop-color="#ffffff"/></linearGradient>
        <linearGradient id="${id('win')}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f7dca2"/><stop offset=".6" stop-color="#d9a964"/><stop offset="1" stop-color="#8a6236"/></linearGradient>
        <linearGradient id="${id('roofrow')}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3c424c"/><stop offset="1" stop-color="#30353d"/></linearGradient>
        <linearGradient id="${id('drive')}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2d3138"/><stop offset="1" stop-color="#25282e"/></linearGradient>
        <radialGradient id="${id('glow')}"><stop offset="0" stop-color="rgba(255,240,215,.22)"/><stop offset="1" stop-color="rgba(255,240,215,0)"/></radialGradient>
        <radialGradient id="${id('spill')}"><stop offset="0" stop-color="rgba(247,206,140,.28)"/><stop offset="1" stop-color="rgba(247,206,140,0)"/></radialGradient></defs>
      ${parts.join('')}${labels.join('')}</svg>`;

    // ---- system status in words: what powers the house now, and the battery's next step
    const use = now.use, from = now.from;
    const items = [];
    if (house == null) items.push([f.s('no_grid_measurement'), b && b.reason ? f.s('r_' + b.reason) : '', '']); // then the use is not known either
    else if (use >= 15) {
      const src = Object.entries(from).sort((a, c) => c[1] - a[1]);
      const mix = [['fl_solar', from.solar], ['fl_bat', from.battery], ['fl_ev', from.car], ['fl_grid', from.grid]].filter(x => x[1] / use >= 0.005)
        .map(([k, v]) => `${f.pct(v / use * 100)} ${f.s(k).toLowerCase()}`).join(' · ');
      items.push([f.s('st_by_' + src[0][0]), b && b.reason ? f.s('r_' + b.reason) : '', mix]);
    } else items.push([f.s('st_quiet'), b && b.reason ? f.s('r_' + b.reason) : '', '']);
    if (b && planFollowed(b)) {
      const fut = (d.slots || []).filter(x => x.e > d.now && x.action);
      const cur = fut[0] && fut[0].action;
      const nx = fut.find(x => x.s > d.now && x.action !== cur && ['charge_grid', 'charge_solar', 'discharge', 'export'].includes(x.action));
      if (nx) {
        const price = nx.action === 'export' ? nx.ep : nx.ip;
        const pr = price == null ? '—' : f.cur === 'EUR' ? f._n0.format(price * 100) + ' ct' : f.price(price);
        items.push([f.s('nx_' + nx.action, { t: f.when(nx.s, d.now) }), f.s('nxt_' + nx.action, { t: f.time(nx.s), p: pr }), '']);
      }
    }
    const status = this._config.status === false ? '' : items.map(([hd, txt, mix]) => `<div class="si"><div class="sh">${esc(hd)}</div>${txt ? `<div class="sp">${esc(txt)}</div>` : ''}${mix ? `<div class="sm">${esc(mix)}</div>` : ''}</div>`).join('');
    // light theme: the same scene by day (the dark tones lifted; lights, cables and glow stay as they are)
    const scene = this.dark ? svg : lightScene(svg, Object.values(tint));
    return `${this._config.title ? this._head(this._config.title) : ''}<div class="flow"><div class="scene${this.dark ? '' : ' day'}">${scene}</div><div class="status">${status}</div></div>`;
  }
  afterRender(d, f) {
    if (super.afterRender) super.afterRender(d, f);
    for (const el of this.shadowRoot.querySelectorAll('[data-cover]')) {
      el.addEventListener('click', ev => {
        ev.stopPropagation();
        this.dispatchEvent(new CustomEvent('hass-more-info', { detail: { entityId: el.dataset.cover }, bubbles: true, composed: true }));
      });
    }
    this._startFlow();
  }
  get patches() { return true; }
  _onPatch() { this._startFlow(); }
  _onSeen() { if (!this._out) this._startFlow(); }
  // the moving cables: 30 pictures per second, and none while nothing flows, off the screen or in light mode
  _startFlow() {
    this._flowStep(0); // the new paths start where the old ones were, before they are painted
    if (this._raf || this.low || !this._flowOn || this.still) return;
    let last = performance.now();
    const run = now => {
      if (!this.isConnected || this._out || this.low || !this._flowOn || this.still) { this._raf = null; return; }
      if (now - last >= 30) { this._flowStep(Math.min(0.1, (now - last) / 1000)); last = now; }
      this._raf = requestAnimationFrame(run);
    };
    this._raf = requestAnimationFrame(run);
  }
  // each cable keeps its dash position and speed; the speed eases to the new value, so a change of
  // direction slows down, stops and turns instead of jumping
  _flowStep(dt) {
    const st = this._flow || (this._flow = {}), calm = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches ? 0.5 : 1;
    this._flowOn = false;
    for (const el of this.shadowRoot.querySelectorAll('path.fl')) {
      const c = st[el.dataset.k] || (st[el.dataset.k] = { off: 0, v: 0 });
      c.v += (Number(el.dataset.v) * calm - c.v) * Math.min(1, dt * 2.5);
      if (Number(el.dataset.v) || Math.abs(c.v) > 0.05) this._flowOn = true;
      c.off = (c.off - c.v * dt) % 1400;
      el.style.strokeDashoffset = c.off.toFixed(2);
    }
  }
  getCardSize() { return 6; }
}


/* ======================================================================= stats list (one tile per part) */
const STATS_CSS = `
  ha-card{background:none;border:none;padding:0;box-shadow:none}
  .tiles{display:flex;flex-direction:column;gap:12px}
  .tl{display:grid;grid-template-columns:40px minmax(0,1fr);align-items:center;gap:4px 14px;padding:16px 18px;
      background:var(--ha-card-background,var(--card-background-color));border:1px solid var(--ha-card-border-color,var(--divider-color));
      border-radius:var(--ha-card-border-radius,16px);color:var(--primary-text-color);cursor:pointer;transition:border-color .15s}
  .tl:hover{border-color:rgba(255,255,255,.18)}
  .tl .ic{color:var(--secondary-text-color);display:flex;justify-content:center}
  .tl .ln{display:flex;justify-content:space-between;align-items:baseline;gap:10px}
  .tl .lb{font-size:17px;font-weight:600}
  .tl .vl{font-size:22px;font-weight:500;font-variant-numeric:tabular-nums;white-space:nowrap}
  .tl .rt{font-size:14px;color:var(--secondary-text-color);margin-top:3px}
  .tl .pb{height:7px;border-radius:4px;background:rgba(127,127,127,.25);margin-top:9px;overflow:hidden}
  .tl .pb i{display:block;height:100%;border-radius:4px}
`;
// what flows now, for every card that shows it: W, null when it is not known. The battery: up is charging. The chargers
// together: ``ev`` is below zero while the cars give more than they take
const liveNow = d => {
  const L = d.live || {}, b = d.battery, chargers = d.chargers || [];
  const hasSolar = L.has_solar != null ? !!L.has_solar : L.solar_w != null, solar = hasSolar && L.solar_w != null ? Math.max(0, L.solar_w) : null;
  const grid = L.grid_w ?? d.grid_w ?? null, bat = b ? L.battery_w ?? b.power_w ?? null : 0, dev = L.devices_w || 0;
  const charged = L.ev_w || 0, given = L.ev_given_w || 0, evBack = given > charged;
  const evIn = L.ev_in_house_w || 0; // what of the charging counts as house use (a setting of the charger): it is in both
  const house = L.house_w ?? (grid == null ? null : Math.max(0, grid + (solar || 0) + given - (bat || 0) - (charged - evIn) - dev));
  const ev = evBack ? charged - given : !charged && chargers.every(c => c.power_w == null) ? null : Math.max(0, chargers.length === 1 ? chargers[0].power_w || charged : charged);
  // the house without the car, everything that is used, and where that comes from
  const home = house == null ? null : Math.max(0, house - evIn) + dev, use = home == null ? null : home + charged;
  let left = use || 0;
  const take = w => { const x = Math.min(Math.max(0, w), left); left -= x; return x; };
  return { hasSolar, solar, grid, bat, house, dev, charged, given, evBack, ev, home, use, from: { solar: take(solar || 0), battery: take(-(bat || 0)), car: take(given), grid: Math.max(0, left) } };
};
// A quarter's power for a total. Measured for too short to count as a whole quarter: what its 5-minute parts
// did measure ([grid, house, sun, ...]: ``i``), rather than nothing.
const seenW = (h, key, i) => {
  if (h[key] != null) return h[key];
  const parts = (h.f || []).filter(v => v && v[i] != null);
  return parts.length ? parts.reduce((a, v) => a + v[i], 0) / parts.length : 0;
};
// kWh per part today (local day) from the measured quarters
function todayTotals(d, f) {
  const day = f.ymd(d.now), out = { solar: 0, house: 0, imp: 0, exp: 0, charged: 0, discharged: 0, ev: 0 };
  const evIds = new Set((d.chargers || []).map(c => c.id)), inHouse = new Set((d.chargers || []).filter(c => c.in_house).map(c => c.id));
  for (const h of d.history || []) {
    if (f.ymd(h.s) !== day) continue;
    const k = (h.e - h.s) / 3600000 / 1000;
    const loads = h.loads || {};
    const ev = Object.entries(loads).filter(([id]) => evIds.has(id)).reduce((a, [, w]) => a + w, 0);
    // a charger that counts as house use is in the house's total too, as it is in the house's power now
    const other = Object.entries(loads).filter(([id]) => !evIds.has(id) || inHouse.has(id)).reduce((a, [, w]) => a + w, 0);
    out.solar += seenW(h, 'solar', 2) * k; out.house += (seenW(h, 'house', 1) + other) * k; out.ev += ev * k;
    out.imp += Math.max(0, h.grid || 0) * k; out.exp += Math.max(0, -(h.grid || 0)) * k; out.charged += Math.max(0, h.bat || 0) * k; out.discharged += Math.max(0, -(h.bat || 0)) * k;
  }
  return out;
}
class HomeEMSStatsCard extends HomeEMSSingleCard {
  get patches() { return true; }
  static getConfigForm() { return withCommon({ schema: [] }); }
  get css() { return super.css + STATS_CSS; }
  body(d, f) {
    const p = this.pal, b = d.battery, { hasSolar, solar, grid, bat, house, dev, ev, evBack } = liveNow(d);
    const T = todayTotals(d, f), kwh = v => `${f.n1(v)} kWh`, kw = w => w == null ? '—' : f.kw(Math.abs(w));
    const tile = (tab, icon, label, value, right) => `<div class="tl" data-tab="${tab}" role="button" tabindex="0"><span class="ic">${lineIcon(icon, 30, 'currentColor', 1.5)}</span>
      <span><div class="ln"><span class="lb">${esc(label)}</span><span class="vl">${value}</span></div><div class="rt">${right}</div></span></div>`;
    const rows = [];
    if (hasSolar) rows.push(tile('planning', 'sun', f.s('fl_solar'), esc(kw(solar)), esc(f.s('today_v', { v: kwh(T.solar) }))));
    if (b) {
      const st = bat == null ? '—' : Math.abs(bat) < 15 ? f.s('fl_idle') : `${f.s(bat > 0 ? 'fl_charging' : 'fl_discharging')} · ${kw(bat)}`;
      rows.push(tile('devices', 'battery', f.s('fl_bat'), esc(f.pct(b.soc)),
        `${esc(st)}<div class="pb"><i style="width:${clamp(b.soc || 0, 0, 100)}%;background:${p.battery}"></i></div>`));
    }
    rows.push(tile('planning', 'home', f.s('fl_house'), esc(kw(house == null ? null : house + dev)), esc(f.s('today_v', { v: kwh(T.house) }))));
    rows.push(tile('planning', 'grid', f.s('fl_grid'), esc((grid != null && grid < -15 ? '−' : '') + kw(grid)),
      esc(f.s('today_imp', { i: kwh(T.imp) }) + (T.exp >= 0.05 ? f.s('today_exp', { e: kwh(T.exp) }) : ''))));
    // all chargers together: today's energy is of all of them too
    if ((d.chargers || []).length) rows.push(tile('devices', 'plug', f.s('fl_charger'), esc((evBack ? '−' : '') + kw(ev)), esc(f.s('today_v', { v: kwh(T.ev) }))));
    return `<div class="tiles">${rows.join('')}</div>`;
  }
  afterRender(d, f) {
    super.afterRender(d, f);
    for (const t of this.shadowRoot.querySelectorAll('.tl')) {
      const go = () => this.dispatchEvent(new CustomEvent('homeems-nav', { detail: { tab: t.dataset.tab }, bubbles: true, composed: true }));
      t.addEventListener('click', go);
      t.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); go(); } });
    }
  }
}

/* ======================================================================= energy of a day (area chart) */
const ENERGY_CSS = `
  .eh{display:flex;justify-content:space-between;align-items:flex-start;gap:10px;flex-wrap:wrap;margin-bottom:6px}
  .eh .sub{margin-top:3px;font-size:.88em}
  .pills{display:inline-flex;background:rgba(127,127,127,.12);border-radius:12px;padding:3px;gap:2px}
  .pills button{border:none;background:none;color:var(--secondary-text-color);font:inherit;font-size:.86em;padding:6px 14px;border-radius:9px;cursor:pointer}
  .pills button.on{background:rgba(127,127,127,.22);color:var(--primary-text-color);font-weight:500}
  .wrap{position:relative} svg.ec{display:block;width:100%}
  .lg{display:flex;justify-content:center;flex-wrap:wrap;gap:6px 22px;font-size:.86em;color:var(--primary-text-color);margin-top:6px}
  .lg span{display:inline-flex;align-items:center;gap:7px} .lg i{width:9px;height:9px;border-radius:50%;display:inline-block}
  .lg .ls{color:var(--secondary-text-color)}
`;
class HomeEMSEnergyCard extends HomeEMSSingleCard {
  get slow() { return true; } // a chart: live values alone redraw it less often
  static getConfigForm() {
    return withCommon({ schema: [{ name: 'title', selector: { text: {} } }, { type: 'grid', name: '', schema: [
      { name: 'hide_devices', selector: { boolean: {} } }, { name: 'hide_price', selector: { boolean: {} } }] }] });
  }
  get css() { return super.css + ENERGY_CSS; }
  body(d, f) {
    const day = this._day || 'today';
    const m = this._series(d, f, day);
    // today: what was measured so far, plus the expected total of the whole day; tomorrow: the plan
    const { hasSolar } = liveNow(d);
    const kwh = (arr, k) => `${f.n1(arr.reduce((a, q) => a + (q[k] || 0) * (q.e - q.s) / 3.6e9, 0))} kWh`;
    const done = m.filter(q => q.m);
    const last = m[m.length - 1], until = last && last.e < m.t1 - 60000 ? f.s('en_until', { t: f.time(last.e) }) : ''; // a plan that ends during the day
    let sub;
    if (!m.length && day !== 'today') sub = f.s('en_none');
    else if (day === 'today') sub = (hasSolar ? f.s('en_sofar', { g: kwh(done, 'solar'), u: kwh(done, 'use') }) : f.s('en_sofar_u', { u: kwh(done, 'use') }))
      + f.s('en_day_u', { u: kwh(m, 'use') }) + until;
    else sub = (hasSolar ? f.s('en_expect', { g: kwh(m, 'solar'), u: kwh(m, 'use') }) : f.s('en_expect_u', { u: kwh(m, 'use') })) + until;
    return `<div class="eh"><div><div class="title">${esc(this._config.title || f.s(day === 'today' ? 'en_today' : 'en_tomorrow'))}</div><div class="sub">${esc(sub)}</div></div>
      <div class="pills">${['today', 'tomorrow'].map(k => `<button data-day="${k}" class="${k === day ? 'on' : ''}">${esc(f.s('en_tab_' + k))}</button>`).join('')}</div></div>
      <div class="wrap"><svg class="ec" id="svg"></svg><div class="tip" id="tip"></div></div><div class="lg" id="lg"></div>`;
  }
  // solar only counts when a solar meter is configured; a forecast alone (no panels) is ignored here
  // quarters of the chosen local day: measured where we have them, the plan for the rest (beyond the known prices too;
  // there it has no plan for the battery: null)
  _series(d, f, day) {
    const today = f.midnight(d.now), t0 = day === 'today' ? today : f.midnight(today + 129600000), t1 = f.midnight(t0 + 129600000);
    const out = [];
    let from = t0; // up to here it is measured
    const loads = q => Object.values(q.loads || {}).reduce((a, w) => a + w, 0);
    for (const h of d.history || []) {
      if (h.s < t0 || h.s >= t1) continue;
      from = Math.max(from, h.e);
      const base = { m: true, ip: h.ip, pk: h.pk || null, q0: h.s, q1: h.e,
        // what was expected for this quarter beforehand (house as the forecast sees it, plus what really ran on top)
        exp: h.fc != null && h.fc_meas != null ? Math.max(0, h.fc + ((h.house || 0) + loads(h) - h.fc_meas)) : null };
      const quarter = { solar: h.solar || 0, use: (h.house || 0) + loads(h), bat: Math.max(0, h.bat || 0), dev: loads(h) };
      if (Array.isArray(h.f)) { // in its 5-minute parts, so a short peak is not averaged away
        const len = (h.e - h.s) / h.f.length;
        h.f.forEach((v, k) => out.push(Object.assign({ s: h.s + k * len, e: h.s + (k + 1) * len }, base, v
          ? { solar: v[2], use: v[1] + v[4], bat: Math.max(0, v[3]), dev: v[4] } : quarter)));
      } else out.push(Object.assign({ s: h.s, e: h.e }, base, quarter));
    }
    // the plan starts when it was made, not on the quarter: its first slot is cut where the measured part ends, or
    // starts there when that is less than a quarter earlier
    let first = true;
    for (const q of [...(d.slots || []), ...(d.ahead || []).map(a => ({ ...a, pf: 1 }))]) {
      if (q.e <= from || q.s >= t1 || q.e <= d.now - 900000) continue;
      out.push({ s: first && q.s - from < 900000 ? from : Math.max(q.s, from), e: Math.min(q.e, t1), m: false, solar: q.solar || 0, use: (q.house || 0) + loads(q),
        bat: q.pf ? null : Math.max(0, q.bat || 0), dev: loads(q), ip: q.ip, pf: q.pf });
      first = false;
    }
    out.sort((a, b) => a.s - b.s);
    out.t0 = t0; out.t1 = t1;
    return out;
  }
  afterRender(d, f) {
    super.afterRender(d, f);
    for (const btn of this.shadowRoot.querySelectorAll('.pills button')) btn.addEventListener('click', () => { this._day = btn.dataset.day; this.rerender(); });
    const p = this.pal, svg = this.shadowRoot.getElementById('svg'), tip = this.shadowRoot.getElementById('tip');
    const day = this._day || 'today', q = this._series(d, f, day);
    const showPrice = !this._config.hide_price && q.some(x => x.ip != null), price = x => x.pf ? f.s('price_pred_v', { v: f.price(x.ip) }) : f.price(x.ip);
    const W = Math.max(300, this.clientWidth - 40), H = this._tall(W < 520 ? 210 : 250) + (showPrice ? 10 : 0), L = 44, R = 10, T = 22, B = showPrice ? 36 : 26;
    const iw = W - L - R, ih = H - T - B, t0 = q.t0, t1 = q.t1;
    const X = t => L + (t - t0) / (t1 - t0) * iw;
    // devices: the part of the use that the devices HomeEMS knows (controlled or only measured) took
    const showDev = !this._config.hide_devices && q.some(x => x.dev > 0);
    const series = [['solar', '#f5c542', 'en_solar'], ['use', '#5b93f0', 'en_use'], ['bat', '#a585f5', 'en_bat'], ['dev', p.devices, 'en_dev']]
      .filter(([k]) => (k !== 'solar' || liveNow(d).hasSolar) && (k !== 'dev' || showDev) && (k !== 'bat' || !!d.battery));
    const peak = Math.max(1000, ...q.map(x => Math.max(...series.map(([k]) => x[k]))));
    const step = [500, 1000, 2000, 2500, 5000, 10000].find(st => peak / st <= 6) || 20000, top = Math.ceil(peak / step) * step;
    const Y = w => T + ih - w / top * ih;
    const parts = [];
    for (let v = 0; v <= top + 1; v += step) {
      parts.push(`<line x1="${L}" x2="${W - R}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}" stroke="${p.grid}" stroke-width="1"/>`);
      parts.push(`<text x="${L - 8}" y="${(Y(v) + 4).toFixed(1)}" text-anchor="end" font-size="11" fill="${p.ink2}">${esc(f.n1(v / 1000))} kW</text>`);
    }
    for (let hr = 0; hr < 24; hr += W < 520 ? 6 : 3) {
      const t = f.atHour(t0, hr);
      parts.push(`<text x="${X(t).toFixed(1)}" y="${H - 6}" text-anchor="${hr ? 'middle' : 'start'}" font-size="11" fill="${p.ink2}">${String(hr).padStart(2, '0')}:00</text>`);
    }
    // smooth curves: a cubic segment between each pair of quarter midpoints
    const curve = pts => pts.map((pt, i) => i === 0 ? `M${pt[0].toFixed(1)} ${pt[1].toFixed(1)}` : (() => { const pr = pts[i - 1], xm = (pr[0] + pt[0]) / 2; return `C${xm.toFixed(1)} ${pr[1].toFixed(1)} ${xm.toFixed(1)} ${pt[1].toFixed(1)} ${pt[0].toFixed(1)} ${pt[1].toFixed(1)}`; })()).join(' ');
    const defs = [];
    // where measured meets expected: exactly at now, between the last measured and the first expected quarter
    const md = x => (x.s + x.e) / 2;
    const prevM = q.filter(x => x.m && md(x) < d.now).slice(-1)[0], nextE = q.find(x => !x.m && md(x) > d.now);
    let nowPt = null;
    if (day === 'today' && d.now > t0 && d.now < t1 && (prevM || nextE)) {
      const r = prevM && nextE ? (d.now - md(prevM)) / (md(nextE) - md(prevM)) : 0, A = prevM || nextE, Bq = nextE || prevM;
      nowPt = { t: d.now };
      for (const k of ['solar', 'use', 'bat', 'dev']) nowPt[k] = A[k] + (Bq[k] - A[k]) * r;
    }
    for (const [k, c] of series) {
      defs.push(`<linearGradient id="eg-${k}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${c}" stop-opacity=".42"/><stop offset="1" stop-color="${c}" stop-opacity=".02"/></linearGradient>`);
      for (const measured of [true, false]) {
        // the measured part up to now and the expected part from now on, joined at the live value
        const mid = x => (x.s + x.e) / 2;
        let part = q.filter(x => x.m === measured && x[k] != null && (!nowPt || (measured ? mid(x) < d.now : mid(x) > d.now)));
        if (nowPt) part = measured ? part.concat([nowPt]) : [nowPt].concat(part);
        else if (!measured) part = q.filter(x => x.m).slice(-1).concat(part);
        if (part.length < 2) continue;
        const pts = part.map(x => [X(x.t != null ? x.t : mid(x)), Y(x[k])]);
        const line = curve(pts), area = `${line} L${pts[pts.length - 1][0].toFixed(1)} ${Y(0).toFixed(1)} L${pts[0][0].toFixed(1)} ${Y(0).toFixed(1)} Z`;
        parts.push(`<path d="${area}" fill="url(#eg-${k})" opacity="${measured ? 1 : 0.45}"/>`);
        parts.push(`<path d="${line}" fill="none" stroke="${c}" stroke-width="2" stroke-linejoin="round"${measured ? '' : ' stroke-dasharray="5 4" opacity=".85"'}/>`);
      }
    }
    if (day === 'today' && d.now > t0 && d.now < t1) {
      const xn = X(d.now);
      parts.push(`<line x1="${xn}" x2="${xn}" y1="${T - 4}" y2="${T + ih}" stroke="${p.ink2}" stroke-dasharray="3 3"/>`);
      const lbl = f.s('en_now'), lw = lbl.length * 6.5 + 16;
      parts.push(`<rect x="${xn - lw / 2}" y="${T - 20}" width="${lw}" height="18" rx="9" fill="${p.ink}" fill-opacity=".1" stroke="${p.axis}"/><text x="${xn}" y="${T - 7}" text-anchor="middle" font-size="11" fill="${p.ink}">${esc(lbl)}</text>`);
    }
    if (showPrice) {
      const ramp = PRICE_RAMP[this.dark ? 'dark' : 'light'], lvl = priceLevel(q.map(x => x.ip));
      for (const x of q) if (x.ip != null) {
        const x0 = X(x.s), x1 = X(x.e);
        parts.push(`<rect x="${(x0 + 0.3).toFixed(1)}" y="${T + ih + 4}" width="${Math.max(0.5, x1 - x0 - 0.6).toFixed(1)}" height="5" rx="1" fill="${ramp[lvl(x.ip)]}" opacity="${x.m ? 0.55 : 1}"><title>${esc(f.time(x.s))}: ${esc(price(x))}</title></rect>`);
      }
    }
    // peaks of use: the highest minute of a measured quarter, where it went beyond the line
    let peaks = 0;
    for (const x of q) {
      if (!x.m || !x.pk || x.s !== x.q0) continue;
      const hi = Math.max(...q.filter(y => y.q0 === x.q0).map(y => y.use));
      if (x.pk[0] > hi + PEAK_MIN_W) { parts.push(peakCap(X(x.q0), X(x.q1), Y(Math.min(top, x.pk[0])), '#5b93f0')); peaks++; }
    }
    // the check: what was expected beforehand for the quarters that are measured now
    const expPts = q.filter(x => x.m && x.exp != null && x.s === x.q0).map(x => [X((x.q0 + x.q1) / 2), Y(x.exp)]);
    if (expPts.length >= 2) parts.push(`<path d="${curve(expPts)}" fill="none" stroke="#5b93f0" stroke-width="1.5" stroke-dasharray="2 3" opacity=".75"/>`);
    parts.push(`<line id="cross" y1="${T}" y2="${T + ih}" stroke="${p.ink2}" visibility="hidden"/><g id="dots"></g><rect id="hit" x="${L}" y="${T}" width="${iw}" height="${ih}" fill="transparent"/>`);
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('height', H);
    svg.innerHTML = `<defs>${defs.join('')}</defs>${parts.join('')}`;
    this.shadowRoot.getElementById('lg').innerHTML = series.map(([, c, k]) => `<span><i style="background:${c}"></i>${esc(f.s(k))}</span>`).join('')
      + `<span class="ls"><svg width="18" height="6"><line x1="0" x2="18" y1="3" y2="3" stroke="currentColor" stroke-width="2"/></svg>${esc(f.s('en_measured'))}</span>`
      + `<span class="ls"><svg width="18" height="6"><line x1="0" x2="18" y1="3" y2="3" stroke="currentColor" stroke-width="2" stroke-dasharray="4 3"/></svg>${esc(f.s('en_expected'))}</span>`
      + (expPts.length >= 2 ? `<span class="ls"><svg width="18" height="6"><line x1="0" x2="18" y1="3" y2="3" stroke="#5b93f0" stroke-width="1.5" stroke-dasharray="2 3"/></svg>${esc(f.s('en_expect_line'))}</span>` : '')
      + (peaks ? `<span class="ls"><svg width="18" height="6"><line x1="3" x2="15" y1="3" y2="3" stroke="#5b93f0" stroke-width="2" stroke-linecap="round" opacity=".55"/></svg>${esc(f.s('peak_lbl'))}</span>` : '')
      + (showPrice ? `<span class="ls"><svg width="30" height="6">${PRICE_RAMP[this.dark ? 'dark' : 'light'].map((c, i) => `<rect x="${i * 6}" y="0.5" width="5.4" height="5" rx="1" fill="${c}"/>`).join('')}</svg>${esc(f.s('en_price'))}</span>` : '');
    // hover: a line and a dot per series, with the values of that quarter
    const hit = svg.querySelector('#hit'), cross = svg.querySelector('#cross'), dots = svg.querySelector('#dots');
    const hide = () => { tip.style.display = 'none'; cross.setAttribute('visibility', 'hidden'); dots.innerHTML = ''; this.hover(false); };
    hit.addEventListener('pointermove', ev => {
      this.hover(true);
      const r = svg.getBoundingClientRect(), mx = (ev.clientX - r.left) * W / r.width, t = t0 + (mx - L) / iw * (t1 - t0);
      const x = q.find(z => z.s <= t && t < z.e);
      if (!x) { hide(); return; }
      const cx = X((x.s + x.e) / 2);
      cross.setAttribute('x1', cx); cross.setAttribute('x2', cx); cross.setAttribute('visibility', 'visible');
      dots.innerHTML = series.filter(([k]) => x[k] != null).map(([k, c]) => `<circle cx="${cx}" cy="${Y(x[k])}" r="4" fill="${c}" stroke="var(--card-background-color)" stroke-width="2"/>`).join('');
      tip.innerHTML = `<div><b>${esc(f.time(x.s))}–${esc(f.time(x.e))}</b><span class="tag">${esc(f.s(x.m ? 'en_measured' : 'en_expected'))}</span></div>`
        + series.map(([k, c, lk]) => `<div class="row"><span class="k"><i class="sw" style="background:${c}"></i>${esc(f.s(lk))}</span><b>${esc(f.watt(x[k]))}</b></div>`).join('')
        + (x.m && x.exp != null ? `<div class="row"><span class="k">${esc(f.s('en_expect_line'))}</span><b>${esc(f.watt(x.exp))}</b></div>` : '')
        + (showPrice && x.ip != null ? `<div class="row"><span class="k">${esc(f.s('en_price'))}</span><b>${esc(price(x))}</b></div>` : '');
      tip.style.display = 'block';
      const px = cx * r.width / W, tw = tip.offsetWidth;
      tip.style.left = (px + 14 + tw > r.width ? px - tw - 14 : px + 14) + 'px'; tip.style.top = '10px';
    });
    hit.addEventListener('pointerleave', hide);
  }
  getCardSize() { return 5; }
}

/* ======================================================================= dashboard panel (sidebar, with tabs) */
// Registered by the integration as a sidebar page: no YAML, no resources to add.
/* ======================================================================= reaction test */
// How fast a device follows a step (battery, solar inverter, charger), read on a fast meter. Only with a fast meter.
const RT_MSG_MS = 30000;
class HomeEMSResponseCard extends HomeEMSSingleCard {
  _why(code, f) { return f.has('rt_why_' + code) ? f.s('rt_why_' + code) : f.s('rt_why_other', { e: code }); }
  static getConfigForm() { return withCommon({ schema: [{ name: 'device', selector: { text: {} } }, { name: 'title', selector: { text: {} } }] }); }
  body(d, f) {
    const dev = this._config.device || 'battery', x = (d.response || {})[dev];
    if (!x) { this.style.display = 'none'; return ''; }
    this.style.display = '';
    const head = this._head(this._config.title || f.s('rt_title'));
    const about = `<div class="why" style="font-size:.85em">${esc(f.s('rt_about_' + (dev === 'battery' || dev === 'solar' ? dev : 'charger')))}</div>`;
    const inSettings = this._config.tests === false, admin = !this._hass.user || this._hass.user.is_admin;
    if (x.unavailable && inSettings) { this.style.display = 'none'; return ''; }
    if (x.unavailable) return `${head}<div class="one"><div class="why">${esc(f.s('rt_not_avail'))}</div>${this._fold('rt-' + dev, f.s('fold_tests'), `${about}<div class="why">ⓘ ${esc(this._why(x.unavailable, f))}</div>`)}</div>`;
    const run = x.running, last = run || x.last;
    const rows = [], res = [];
    if (run) res.push(`<div class="why">⏳ ${esc(f.s('rt_busy', { i: Math.max(1, run.step), n: run.steps, l: f.s('rt_l_' + run.label) }))}</div>`);
    if (last && (last.results || []).length) {
      const fmtS = v => v == null ? '—' : `${f.n1(v)} s`;
      rows.push(`<table class="rt"><tr><th>${esc(f.s('rt_step'))}</th><th>${esc(f.s('rt_change'))}</th><th>${esc(f.s('rt_dead'))}</th><th>${esc(f.s('rt_t90'))}</th></tr>${last.results.map(r => `<tr><td>${esc(f.s('rt_l_' + r.label))}</td><td>${esc(`${Math.round(r.from_w)} → ${Math.round(r.to_w)} W`)}</td><td>${esc(r.state === 'no_response' ? f.s('rt_none') : fmtS(r.dead_s))}</td><td>${esc(r.state === 'no_response' ? '' : fmtS(r.t90_s) + (r.state === 'slow' ? ' ⚠' : ''))}</td></tr>`).join('')}</table>`);
    }
    if (!run && last) {
      const sm = last.summary || {};
      if (last.state === 'failed' || last.state === 'stopped') rows.push(`<div class="why">${esc(f.s('rt_end_' + last.state, { r: this._why(last.reason || 'stopped', f) }))}</div>`);
      if (sm.t90_s != null) {
        res.push(this._row(f.s('rt_res_dead'), esc(`${f.n1(sm.dead_s ?? 0)} s`)));
        res.push(this._row(f.s('rt_res_t90'), esc(`${f.n1(sm.t90_s)} s`)));
        if (x.response_s != null) {
          res.push(this._row(f.s('rt_setting'), esc(`${f.n1(x.response_s)} s`)));
          res.push(this._row(f.s('rt_advice'), esc(`${f.n1(sm.advice_s)} s`)));
        }
        // timed from sending the setpoint; how long sending took after the step began (when it took a while)
        const send = Math.max(0, ...(last.results || []).map(r => r.send_s || 0));
        const timed = (last.results || []).some(r => r.send_s != null);
        if (timed) rows.push(`<div class="why" style="font-size:.8em">${esc(f.s('rt_timed') + (send >= 0.3 ? ' ' + f.s('rt_send', { v: f.n1(send) }) : ''))}</div>`);
        if (last.finished) rows.push(`<div class="why" style="font-size:.8em">${esc(f.s('rt_when', { t: f.when(last.finished * 1000, d.now) }))}</div>`);
      }
    }
    const btns = [];
    if (!admin) btns.push(`<span class="why">${esc(f.s('tr_admin'))}</span>`);
    else if (run) btns.push(`<button class="btn" data-rt="stop">${esc(f.s('rt_stop'))}</button>`);
    else {
      btns.push(`<button class="btn pri" data-rt="start">${esc(f.s('rt_start'))}</button>`);
      const adv = last && last.summary && last.summary.advice_s;
      if (adv != null && x.response_s != null && Math.abs(adv - x.response_s) >= 0.5) btns.push(`<button class="btn" data-rt="apply">${esc(f.s('rt_apply', { v: f.n1(adv) }))}</button>`);
    }
    // what the last click gave: for a while, and not beside a test that tells more
    const m = this._rtMsg, fresh = m && Date.now() - m.t < RT_MSG_MS && !run && !(last && last.finished * 1000 > m.at);
    const msg = fresh ? `<div class="why" style="color:${m.bad ? 'var(--error-color,#db4437)' : 'inherit'}">${esc(m.text)}</div>` : '';
    if (!res.length) res.push(`<div class="why">${esc(f.s('rt_not_yet'))}</div>`);
    if (inSettings) return `${head}<div class="one">${res.join('')}${admin ? `<div class="btns"><button class="btn" data-totests>${esc(f.s('mt_link'))} ›</button></div>` : ''}</div>`;
    return `${head}<div class="one">${res.join('')}${msg}${this._fold('rt-' + dev, f.s('fold_tests'), `${about}${rows.join('')}<div class="btns">${btns.join('')}</div>`)}</div>`;
  }
  get css() { return super.css + `.rt{width:100%;border-collapse:collapse;font-size:.85em;margin:6px 0;font-variant-numeric:tabular-nums}
    .rt th{text-align:left;font-weight:500;color:var(--secondary-text-color);padding:4px 6px 4px 0}
    .rt td{text-align:left;padding:4px 6px 4px 0;border-top:1px solid var(--divider-color,rgba(0,0,0,.1))}
    .btns{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}`; }
  afterRender(d, f) {
    if (super.afterRender) super.afterRender(d, f);
    this.shadowRoot.querySelectorAll('[data-totests]').forEach(b => b.addEventListener('click', () => navTo(this, { tab: 'settings', sel: `tests:${this._config.device || 'battery'}` })));
    this.shadowRoot.querySelectorAll('[data-rt]').forEach(b => b.addEventListener('click', async () => {
      const action = b.dataset.rt;
      b.disabled = true;
      try {
        const res = await this._hass.callWS({ type: 'homeems/response_test', device: this._config.device || 'battery', action,
          ...(this.entryId ? { entry_id: this.entryId } : {}) });
        this._rtMsg = action === 'apply' ? { text: f.s('rt_applied', { v: f.n1(res.response_s) }) } : null;
      } catch (err) {
        const code = err && (err.code || err.message);
        this._rtMsg = { bad: true, text: this._why(String(code), f) };
      }
      // ``at``: the moment on Home Assistant's clock, as that of a finished test
      if (this._rtMsg) { Object.assign(this._rtMsg, { t: Date.now(), at: (this.data || d).now }); setTimeout(() => this.rerender(), RT_MSG_MS + 200); }
      await Store.fetch(this._hass, this.entryId);
      this.rerender();
    }));
  }
  getCardSize() { return 4; }
}

/* ======================================================================= debug card (the Debug tab) */
const DBG_STR = {
  en: {
    title: 'Debug', pause: 'Pause', resume: 'Resume', copy: 'Copy as JSON', copied: 'Copied', loading: 'Loading…', off: 'The debug tab is off: HomeEMS → Configure → Display.',
    err: 'Could not load the debug data.', updated: 'updated {t}', issues: 'Problems', no_issues: 'Nothing found that looks wrong.',
    grid: 'Grid', solar: 'Solar', battery: 'Battery', house: 'House', slow: 'slow', fast: 'fast', sum: 'sum of the meters',
    sensors: 'Sensors', s_dev: 'Device', s_key: 'Setting', s_ent: 'Entity', s_meter: 'Meter', s_state: 'State', s_val: 'Value', s_age: 'Reported',
    m_slow: 'slow', m_fast: 'fast', m_combined: 'hybrid (calibrated + fast)', m_accurate: 'calibrated meters only', m_other: '—', ago: '{v} ago', checks: 'Sensor checks', mt_t: 'Fast vs calibrated meter', mt_none: 'No meter pairs: a fast meter next to a calibrated one (grid, solar, battery) is needed.', mt_circ: 'Circuit', mt_dev: 'Fast off calibrated (steady)', mt_off: 'Difference', mt_n: 'Measured', mt_last: 'Last steady moment', mt_delay: 'Delay of the calibrated meter', mt_learned: '{v} s learned', mt_set: '{v} s set', mt_wait: 'still learning ({n}/5)', mt_auto_off: 'learning off: {v} s set', mt_house: 'House computed with', mt_hint: 'The deviation is only measured when the power held for 2 minutes (every value within 2 %), so the meters\' own delays do not count. The percentage only above 100 W.', mt_range: '{a} to {b}', c_none: 'No checks yet.', c_wait: 'not judged yet',
    control: 'Control', log: 'Log', l_all: 'All', l_warn: 'Warnings', l_events: 'Changes', l_none: 'Nothing logged yet.', l_level: 'Logger level: {v} (more detail: set custom_components.homeems to debug in the logger integration)',
    i_missing: 'entity does not exist', i_unavailable: 'unavailable', i_not_number: 'not a number', i_unit: 'unit {u} not understood', i_stale: 'no report for {a}',
    i_grid_stale: 'grid measurement too old: the control waits', i_check: 'check {c}: {s}', i_mismatch: 'fast meter {f} vs slow {s} (difference {d})',
    i_balance: 'the meters do not add up: the house comes out at {h}', i_monitors_exceed: 'measured devices {m} exceed the house {h}',
    k_homeems: 'HomeEMS', k_grid: 'Grid connection', k_plan: 'Plan', k_battery: 'Battery',
  },
  nl: {
    title: 'Debug', pause: 'Pauzeren', resume: 'Hervatten', copy: 'Kopiëren als JSON', copied: 'Gekopieerd', loading: 'Laden…', off: 'De debugtab staat uit: HomeEMS → Configureren → Weergave.',
    err: 'Debuggegevens konden niet worden geladen.', updated: 'bijgewerkt {t}', issues: 'Problemen', no_issues: 'Niets gevonden dat niet klopt.',
    grid: 'Net', solar: 'Zon', battery: 'Accu', house: 'Huis', slow: 'traag', fast: 'snel', sum: 'som van de meters',
    sensors: 'Sensoren', s_dev: 'Apparaat', s_key: 'Instelling', s_ent: 'Entiteit', s_meter: 'Meter', s_state: 'Toestand', s_val: 'Waarde', s_age: 'Gemeld',
    m_slow: 'traag', m_fast: 'snel', m_combined: 'hybride (geijkt + snel)', m_accurate: 'alleen geijkte meters', m_other: '—', ago: '{v} geleden', checks: 'Sensorcontroles', mt_t: 'Snelle vs geijkte meter', mt_none: 'Geen meterparen: daarvoor is een snelle meter naast een geijkte nodig (net, zon, accu).', mt_circ: 'Kring', mt_dev: 'Snel t.o.v. geijkt (stabiel)', mt_off: 'Verschil', mt_n: 'Gemeten', mt_last: 'Laatste stabiele moment', mt_delay: 'Vertraging geijkte meter', mt_learned: '{v} s geleerd', mt_set: '{v} s ingesteld', mt_wait: 'nog aan het leren ({n}/5)', mt_auto_off: 'leren uit: {v} s ingesteld', mt_house: 'Huis berekend met', mt_hint: 'De afwijking wordt alleen gemeten als het vermogen 2 minuten gelijk bleef (elke waarde binnen 2 %), zodat de vertraging van de meters niet meetelt. Het percentage alleen boven 100 W.', mt_range: '{a} tot {b}', c_none: 'Nog geen controles.', c_wait: 'nog niet beoordeeld',
    control: 'Regeling', log: 'Logboek', l_all: 'Alles', l_warn: 'Waarschuwingen', l_events: 'Wijzigingen', l_none: 'Nog niets gelogd.', l_level: 'Loggerniveau: {v} (meer detail: zet custom_components.homeems op debug in de logger-integratie)',
    i_missing: 'entiteit bestaat niet', i_unavailable: 'niet beschikbaar', i_not_number: 'geen getal', i_unit: 'eenheid {u} onbekend', i_stale: 'al {a} geen melding',
    i_grid_stale: 'netmeting te oud: de regeling wacht', i_check: 'controle {c}: {s}', i_mismatch: 'snelle meter {f} vs trage {s} (verschil {d})',
    i_balance: 'de meters kloppen niet: het huis komt uit op {h}', i_monitors_exceed: 'gemeten apparaten {m} meer dan het huis {h}',
    k_homeems: 'HomeEMS', k_grid: 'Netaansluiting', k_plan: 'Planning', k_battery: 'Accu',
  },
};
const DEBUG_CSS = `
  .dbg-bar{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:2px 0 12px} .dbg-bar .sp{flex:1}
  .dbg-bar small{color:var(--secondary-text-color)}
  .dbg-sch svg{width:100%;height:auto;display:block}
  .dbg-sch .dot{filter:drop-shadow(0 0 3px currentColor)}
  .dbg h3{font-size:1.05em;font-weight:700;margin:18px 2px 8px;letter-spacing:-.01em}
  .dbg .iss{display:flex;flex-direction:column;gap:6px}
  .dbg .iss div{display:flex;gap:8px;align-items:baseline;padding:8px 12px;border-radius:12px;background:var(--a-fill,rgba(118,118,128,.12))}
  .dbg .bang{display:inline-flex;align-items:center;justify-content:center;width:18px;height:18px;border-radius:50%;font-weight:800;font-size:12px;color:#fff;flex:none}
  .dbg .bang.error{background:#ff453a} .dbg .bang.warn{background:#ff9f0a}
  .dbg .tw{overflow-x:auto;border-radius:12px;background:var(--a-fill,rgba(118,118,128,.12))}
  .dbg table{border-collapse:collapse;width:100%;font-size:.86em;font-variant-numeric:tabular-nums}
  .dbg td,.dbg th{text-align:left !important}
  .dbg th{font-weight:600;color:var(--secondary-text-color);padding:8px 10px;white-space:nowrap}
  .dbg td{padding:6px 10px;border-top:.5px solid var(--divider-color);vertical-align:top}
  .dbg td.e{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.92em;word-break:break-all}
  .dbg tr.bad td{background:rgba(255,69,58,.08)} .dbg tr.wrn td{background:rgba(255,159,10,.08)}
  .dbg td small{display:block;color:var(--secondary-text-color)}
  .dbg .kv{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,320px),1fr));gap:12px}
  .dbg .kv section{border-radius:12px;background:var(--a-fill,rgba(118,118,128,.12));padding:10px 12px;min-width:0}
  .dbg .kv h4{margin:0 0 6px;font-size:.95em}
  .dbg .kv dl{display:grid;grid-template-columns:auto 1fr;gap:2px 12px;margin:0;font-size:.84em}
  .dbg .kv dt{color:var(--secondary-text-color);white-space:nowrap} .dbg .kv dd{margin:0;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;word-break:break-all}
  .dbg .log{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.8em;max-height:420px;overflow:auto;border-radius:12px;background:var(--a-fill,rgba(118,118,128,.12));padding:6px 0}
  .dbg .log div{display:grid;grid-template-columns:auto auto auto 1fr;gap:10px;padding:3px 12px} .dbg .log div:nth-child(odd){background:rgba(127,127,127,.06)}
  .dbg .log .lv{font-weight:700;text-transform:uppercase;font-size:.85em} .dbg .log .lv.warning,.dbg .log .lv.error,.dbg .log .lv.critical{color:#ff9f0a}
  .dbg .log .lv.error,.dbg .log .lv.critical{color:#ff453a} .dbg .log .src{color:var(--secondary-text-color)} .dbg .log .ev{color:#0a84ff}
  .dbg .msg2{color:var(--secondary-text-color);padding:10px 2px}
`;
class HomeEMSDebugCard extends HomeEMSSingleCard {
  get css() { return super.css + DEBUG_CSS; }
  get t() { const l = new Fmt(this._hass, this.data).lang; return DBG_STR[l] || DBG_STR.en; }
  s(k, v) { let x = this.t[k] || DBG_STR.en[k] || k; for (const [a, b] of Object.entries(v || {})) x = x.split(`{${a}}`).join(b); return x; }
  connectedCallback() {
    super.connectedCallback();
    this._poll = setInterval(() => this._fetch(), 2000);
    this._fetch();
  }
  disconnectedCallback() { super.disconnectedCallback(); clearInterval(this._poll); }
  // the whole card only when the language, the theme, the full screen or whether there is data changes: the values are
  // painted in place (keeps the animation)
  _render() {
    if (!this._hass || !this._config || !this.isConnected) return;
    const d = this.data, k = [this.dark, new Fmt(this._hass, d).key, !d ? 0 : d.error ? 1 : 2, !!this._full].join('|');
    if (this._built === k && this._card && this._card.isConnected) return;
    this._built = k; this._key = null; this._sch = null;
    super._render();
  }
  _fetch() {
    if (!this._hass || this._paused || this._busy || document.visibilityState === 'hidden' || !this.offsetParent) return;
    const d = this.data;
    this._busy = true;
    this._hass.callWS({ type: 'homeems/debug', ...(this.entryId || (d && d.entry_id) ? { entry_id: this.entryId || d.entry_id } : {}) })
      .then(r => { this._dbg = r; this._err = null; })
      .catch(e => { this._err = (e && e.code) || 'error'; })
      .finally(() => { this._busy = false; this._paint(); });
  }
  body(d, f) {
    return `<div class="dbg">${this._head(this.s('title'))}
      <div class="dbg-bar"><small id="upd"></small><span class="sp"></span>
        <button class="btn" id="pause">${esc(this.s(this._paused ? 'resume' : 'pause'))}</button>
        <button class="btn" id="copy">${esc(this.s('copy'))}</button></div>
      <div class="dbg-sch" id="sch"></div><div id="rest"></div></div>`;
  }
  afterRender() {
    const sr = this.shadowRoot;
    sr.getElementById('pause').onclick = () => { this._paused = !this._paused; sr.getElementById('pause').textContent = this.s(this._paused ? 'resume' : 'pause'); if (!this._paused) this._fetch(); };
    sr.getElementById('copy').onclick = async () => {
      const text = JSON.stringify(this._dbg, null, 2);
      let ok = false;
      try { await navigator.clipboard.writeText(text); ok = true; }
      catch (e) { // no clipboard over http: the old way
        const ta = document.createElement('textarea');
        ta.value = text; ta.style.cssText = 'position:fixed;opacity:0'; document.body.appendChild(ta); ta.select();
        try { ok = document.execCommand('copy'); } catch (e2) { /* nothing left to try */ }
        ta.remove();
      }
      if (ok) sr.getElementById('copy').textContent = this.s('copied');
      setTimeout(() => { const b = sr.getElementById('copy'); if (b) b.textContent = this.s('copy'); }, 1500);
    };
    this._paint();
  }
  _issue(i, f) {
    const w = v => f.watt(v);
    const map = { unit: { u: i.unit }, stale: { a: this._dur(i.age) }, check: { c: i.check, s: i.state }, mismatch: { f: w(i.fast), s: w(i.slow), d: w(i.diff) },
      balance: { h: w(i.house) }, monitors_exceed: { m: w(i.monitors), h: w(i.house) } };
    return this.s('i_' + i.code, map[i.code]);
  }
  _dur(s) { if (s == null) return '—'; s = Math.round(s); return s < 90 ? `${s} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`; }
  _paint() {
    const sr = this.shadowRoot, rest = sr.getElementById('rest'), sch = sr.getElementById('sch');
    if (!rest || !sch) return;
    const f = new Fmt(this._hass, this.data), x = this._dbg;
    if (!x) { rest.innerHTML = `<div class="msg2">${esc(this._err === 'disabled' ? this.s('off') : this._err ? this.s('err') : this.s('loading'))}</div>`; return; }
    sr.getElementById('upd').textContent = this.s('updated', { t: f.time(x.now * 1000) }) + (this._err ? ' · ' + this.s('err') : '');
    this._schematic(sch, x, f);
    this._fullButton(f); // the card itself is made before there is a drawing to show large
    // keep what is open and the log filter when the rest is rebuilt; not while selecting text in it
    const sel = this.shadowRoot.getSelection ? this.shadowRoot.getSelection() : window.getSelection();
    if (sel && !sel.isCollapsed && rest.contains(sel.anchorNode)) return;
    const logTop = (rest.querySelector('.log') || {}).scrollTop || 0;
    // the tables by the section they are in: one of them can come or go
    const eachTable = fn => { const n = {}; for (const t of rest.querySelectorAll('.tw')) { const k = t.closest('details').dataset.fold; n[k] = (n[k] || 0) + 1; fn(t, k + n[k]); } };
    const left = {};
    eachTable((t, k) => { left[k] = t.scrollLeft; });
    rest.innerHTML = this._sections(x, f);
    const lg = rest.querySelector('.log'); if (lg) lg.scrollTop = logTop;
    eachTable((t, k) => { if (left[k]) t.scrollLeft = left[k]; });
    for (const b of rest.querySelectorAll('[data-lf]')) b.onclick = () => { this._lf = b.dataset.lf; this._paint(); };
    this._folds = this._folds || {};
    for (const el of rest.querySelectorAll('details[data-fold]')) {
      if (this._folds[el.dataset.fold] !== undefined) el.open = this._folds[el.dataset.fold];
      el.addEventListener('toggle', () => { this._folds[el.dataset.fold] = el.open; });
    }
  }
  // ---- the flow: grid left, solar top, battery bottom, house right, devices beside the house
  _schematic(el, x, f) {
    const n = x.nodes, p = this.pal, w = v => f.watt(v);
    const S = n.solar ? Math.max(0, n.solar.value || 0) : 0, G = n.grid.value || 0, B = n.battery ? n.battery.value || 0 : 0;
    const exp = Math.max(0, -G), imp = Math.max(0, G), chg = Math.max(0, B), dis = Math.max(0, -B);
    const sg = Math.min(S, exp), sb = Math.min(S - sg, chg), sh = Math.max(0, S - sg - sb);
    // never more than the battery or the grid gives: meters that do not add up are told in the checks, not drawn
    const gb = Math.min(imp, Math.max(0, chg - sb)), bg = Math.min(dis, Math.max(0, exp - sg)), gh = Math.max(0, imp - gb), bh = Math.max(0, dis - bg);
    const devs = n.devices || [];
    // higher with more devices: each needs room for its circle and its name
    const W = 1000, H = Math.max(560, 100 + devs.length * 100), R = 64, mid = H / 2;
    const P = { grid: [140, mid], solar: [440, mid - 180], battery: [440, mid + 180], house: [740, mid] };
    const col = { grid: p.house, solar: p.solar, battery: p.battery, house: '#30d158', dev: p.devices, discharge: p.discharge };
    const flows = [
      ['solar', 'house', sh, col.solar, `M${P.solar[0] + 20},${P.solar[1] + R - 4} C${P.solar[0] + 40},${mid - 30} ${P.house[0] - 160},${P.house[1] - 20} ${P.house[0] - R},${P.house[1] - 20}`],
      ['solar', 'grid', sg, col.solar, `M${P.solar[0] - 20},${P.solar[1] + R - 4} C${P.solar[0] - 40},${mid - 30} ${P.grid[0] + 160},${P.grid[1] - 20} ${P.grid[0] + R},${P.grid[1] - 20}`],
      ['solar', 'battery', sb, col.solar, `M${P.solar[0]},${P.solar[1] + R} L${P.battery[0]},${P.battery[1] - R}`],
      ['grid', 'house', gh, col.grid, `M${P.grid[0] + R},${P.grid[1]} L${P.house[0] - R},${P.house[1]}`],
      ['grid', 'battery', gb, col.grid, `M${P.grid[0] + R},${P.grid[1] + 20} C${P.grid[0] + 160},${P.grid[1] + 20} ${P.battery[0] - 40},${mid + 30} ${P.battery[0] - 20},${P.battery[1] - R + 4}`],
      ['battery', 'house', bh, col.battery, `M${P.battery[0] + 20},${P.battery[1] - R + 4} C${P.battery[0] + 40},${mid + 30} ${P.house[0] - 160},${P.house[1] + 20} ${P.house[0] - R},${P.house[1] + 20}`],
      ['battery', 'grid', bg, col.discharge, `M${P.battery[0] - 20},${P.battery[1] - R + 4} C${P.battery[0] - 40},${mid + 50} ${P.grid[0] + 160},${P.grid[1] + 32} ${P.grid[0] + R},${P.grid[1] + 32}`],
    ].filter(([a, b]) => n[a] && (b === 'house' || n[b]));
    const dy = devs.length ? Math.min(118, (H - 100) / devs.length) : 0, dy0 = P.house[1] - dy * (devs.length - 1) / 2;
    const dpos = devs.map((d, k) => [920, dy0 + k * dy]);
    const shape = JSON.stringify([f.lang, Object.keys(n).filter(k => n[k]), devs.map(d => d.id), flows.map(fl => [fl[0], fl[1], fl[2] > 15, Math.round(Math.log2(1 + fl[2] / 100))]),
      devs.map(d => (d.value || 0) > 15)]);
    const bang = (issues, cx, cy) => {
      if (!issues || !issues.length) return '';
      const sev = issues.some(i => i.sev === 'error') ? '#ff453a' : '#ff9f0a';
      return `<g><title>${esc(issues.map(i => (i.entity ? i.entity + ': ' : '') + this._issue(i, f)).join('\n'))}</title>
        <circle cx="${cx}" cy="${cy}" r="15" fill="${sev}" stroke="#1c1c1e" stroke-width="3"/><text x="${cx}" y="${cy + 6}" font-size="18" font-weight="800" text-anchor="middle" fill="#fff">!</text></g>`;
    };
    if (this._sch !== shape) {
      this._sch = shape;
      const parts = [`<svg viewBox="0 0 ${W} ${H}" data-own-scale role="img" aria-label="${esc(this.s('title'))}">`];
      for (const [a, b, v, c, d] of flows) {
        const on = v > 15, id = `fl-${a}-${b}`;
        parts.push(`<path id="${id}" d="${d}" fill="none" stroke="${c}" stroke-width="${on ? 2 : 1}" stroke-opacity="${on ? 0.9 : 0.25}"/>`);
        if (on) {
          const dur = clamp(6 - Math.log2(1 + v / 100), 1, 6).toFixed(2);
          parts.push(`<circle r="5" fill="${c}" class="dot" style="color:${c}"><animateMotion dur="${dur}s" repeatCount="indefinite"><mpath href="#${id}"/></animateMotion></circle>`);
        }
      }
      devs.forEach((d, k) => {
        const [cx, cy] = dpos[k], on = (d.value || 0) > 15, id = `fl-dev-${k}`;
        parts.push(`<path id="${id}" d="M${P.house[0] + R},${P.house[1]} C${P.house[0] + 110},${P.house[1]} ${cx - 90},${cy} ${cx - 36},${cy}" fill="none" stroke="${col.dev}" stroke-width="${on ? 2 : 1}" stroke-opacity="${on ? 0.9 : 0.25}"/>`);
        if (on) parts.push(`<circle r="4" fill="${col.dev}" class="dot" style="color:${col.dev}"><animateMotion dur="3s" repeatCount="indefinite"><mpath href="#${id}"/></animateMotion></circle>`);
      });
      const node = (key, label, icon, c, lines) => {
        const [cx, cy] = P[key];
        return `<g><circle cx="${cx}" cy="${cy}" r="${R}" fill="#1c1c1e" stroke="${c}" stroke-width="3"/>
          <svg x="${cx - 13}" y="${cy - 44}" width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="${c}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${LINE_ICONS[icon]}</svg>
          <text x="${cx}" y="${cy + 6}" font-size="19" font-weight="700" text-anchor="middle" fill="#f5f5f7" data-v="${key}-main"></text>
          ${lines.map((l, k) => `<text x="${cx}" y="${cy + 26 + k * 15}" font-size="11.5" text-anchor="middle" fill="rgba(235,235,245,.6)" data-v="${key}-${l}"></text>`).join('')}
          <text x="${cx}" y="${key === 'solar' ? cy - R - 12 : cy + R + 22}" font-size="15" text-anchor="middle" fill="var(--secondary-text-color)">${esc(label)}</text>
          <g data-b="${key}"></g></g>`;
      };
      parts.push(node('grid', this.s('grid'), 'grid', col.grid, ['l1', 'l2']));
      if (n.solar) parts.push(node('solar', this.s('solar'), 'sun', col.solar, ['l1', 'l2']));
      if (n.battery) parts.push(node('battery', n.battery.name || this.s('battery'), 'battery', col.battery, ['l1', 'l2']));
      parts.push(node('house', this.s('house'), 'home', col.house, ['l1', 'l2']));
      devs.forEach((d, k) => {
        const [cx, cy] = dpos[k], ic = d.kind === 'charger' ? 'car' : 'plug';
        parts.push(`<g><circle cx="${cx}" cy="${cy}" r="36" fill="#1c1c1e" stroke="${col.dev}" stroke-width="2.5"/>
          <svg x="${cx - 10}" y="${cy - 26}" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="${col.dev}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${LINE_ICONS[ic]}</svg>
          <text x="${cx}" y="${cy + 12}" font-size="13" font-weight="700" text-anchor="middle" fill="#f5f5f7" data-v="dev${k}-main"></text>
          <text x="${cx}" y="${cy + 52}" font-size="12" text-anchor="middle" fill="var(--secondary-text-color)">${esc((d.name || '').slice(0, 18))}</text><g data-b="dev${k}"></g></g>`);
      });
      parts.push('</svg>');
      el.innerHTML = parts.join('');
    }
    // values and warnings in place
    const set = (k, v) => { const t = el.querySelector(`[data-v="${k}"]`); if (t) t.textContent = v; };
    const ml = m => [m.slow != null ? `${this.s('slow')} ${w(m.slow)}` : '', m.fast != null ? `${this.s('fast')} ${w(m.fast)}` : ''];
    const put = (key, m, extra) => {
      if (!m) return;
      set(key + '-main', extra != null ? extra : w(m.value));
      const [a, b] = ml(m); set(key + '-l1', a); set(key + '-l2', b);
      const g = el.querySelector(`[data-b="${key}"]`); if (g) g.innerHTML = bang(m.issues, P[key][0] + R * 0.72, P[key][1] - R * 0.72);
    };
    put('grid', n.grid);
    put('solar', n.solar);
    if (n.battery) { put('battery', n.battery); set('battery-main', `${w(n.battery.value)}${n.battery.soc != null ? ' · ' + f.pct(n.battery.soc) : ''}`); }
    put('house', { ...n.house, slow: null, fast: null });
    if (n.house.raw != null && n.house.raw !== n.house.value) { set('house-l1', this.s('sum')); set('house-l2', w(n.house.raw)); }
    devs.forEach((d, k) => {
      set(`dev${k}-main`, w(d.value));
      const g = el.querySelector(`[data-b="dev${k}"]`); if (g) g.innerHTML = bang(d.issues, dpos[k][0] + 26, dpos[k][1] - 26);
    });
  }
  _sections(x, f) {
    const all = [];
    const add = (where, i) => all.push({ where, ...i });
    for (const r of x.sensors) for (const i of r.issues) add(`${['grid', 'solar'].includes(r.name) ? this.s(r.name) : r.name} · ${r.entity}`, i);
    for (const i of x.nodes.house.issues) add(this.s('house'), i);
    const order = i => i.sev === 'error' ? 0 : 1;
    all.sort((a, b) => order(a) - order(b));
    const iss = all.length ? `<div class="iss">${all.map(i => `<div><span class="bang ${i.sev}">!</span><span><b>${esc(i.where)}</b> — ${esc(this._issue(i, f))}</span></div>`).join('')}</div>`
      : `<div class="msg2">${esc(this.s('no_issues'))}</div>`;
    // sensors
    const rows = x.sensors.map(r => {
      const sev = r.issues.some(i => i.sev === 'error') ? 'bad' : r.issues.length ? 'wrn' : '';
      const val = r.value == null ? '—' : r.measures === 'power' ? f.watt(r.value) : r.measures === 'current' ? `${f.n1(r.value)} A` : String(r.value);
      const nm = ['grid', 'solar'].includes(r.name) ? this.s(r.name) : r.name;
      return `<tr class="${sev}"><td>${esc(nm)}</td><td>${esc(r.key)}</td><td class="e">${esc(r.entity)}${r.friendly ? `<small>${esc(r.friendly)}</small>` : ''}</td>
        <td>${esc(this.s('m_' + r.meter))}</td><td>${esc(r.state == null ? '—' : `${r.state}${r.unit ? ' ' + r.unit : ''}`)}</td><td>${esc(val)}</td>
        <td>${esc(r.age_s == null ? '—' : this.s('ago', { v: this._dur(r.age_s) }))}</td>
        <td>${r.issues.map(i => `<span class="bang ${i.sev}" title="${esc(this._issue(i, f))}">!</span> ${esc(this._issue(i, f))}`).join('<br>')}</td></tr>`;
    }).join('');
    const sensors = `<div class="tw"><table><thead><tr><th>${esc(this.s('s_dev'))}</th><th>${esc(this.s('s_key'))}</th><th>${esc(this.s('s_ent'))}</th><th>${esc(this.s('s_meter'))}</th>
      <th>${esc(this.s('s_state'))}</th><th>${esc(this.s('s_val'))}</th><th>${esc(this.s('s_age'))}</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`;
    // checks
    const checks = x.checks.length ? `<div class="tw"><table><tbody>${x.checks.map(c => {
      const det = Object.entries(c).filter(([k]) => !['check', 'name', 'entity', 'state'].includes(k)).map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v) : v}`).join(' · ');
      const bad = c.state && c.state !== 'ok';
      return `<tr class="${bad ? 'bad' : ''}"><td>${esc(c.check)}</td><td>${esc(c.name || '')}</td><td class="e">${esc(c.entity || '')}</td><td>${bad ? '<span class="bang error">!</span> ' : ''}${esc(c.state || this.s('c_wait'))}</td><td class="e">${esc(det)}</td></tr>`;
    }).join('')}</tbody></table></div>` : `<div class="msg2">${esc(this.s('c_none'))}</div>`;
    // the meter pairs: how far the fast meter is off the calibrated one at steady moments, and the learned delays
    const mt = x.meters || {}, pairs = Object.entries(mt.delays || {});
    const pc = v => v == null ? '—' : `${v > 0 ? '+' : ''}${f.n1(v)}%`;
    const meters = pairs.length ? `<div class="tw"><table><thead><tr><th>${esc(this.s('mt_circ'))}</th><th>${esc(this.s('mt_dev'))}</th><th>${esc(this.s('mt_off'))}</th>
      <th>${esc(this.s('mt_n'))}</th><th>${esc(this.s('mt_last'))}</th><th>${esc(this.s('mt_delay'))}</th></tr></thead><tbody>${pairs.map(([k, v]) => {
        const dv = v.deviation || {}, l = dv.last, bad = dv.pct != null && Math.abs(dv.pct) >= 10;
        const delay = !mt.auto_delays ? this.s('mt_auto_off', { v: f.n1(v.configured) }) : v.learned != null ? `${this.s('mt_learned', { v: f.n1(v.learned) })} · ${this.s('mt_set', { v: f.n1(v.configured) })}` : this.s('mt_wait', { n: v.votes });
        return `<tr class="${bad ? 'wrn' : ''}"><td>${esc(this.s(k))}</td><td>${esc(pc(dv.pct))}${dv.pct_min != null && dv.n_pct > 1 ? `<small>${esc(this.s('mt_range', { a: pc(dv.pct_min), b: pc(dv.pct_max) }))}</small>` : ''}</td>
          <td>${esc(dv.offset_w == null ? '—' : `${dv.offset_w > 0 ? '+' : ''}${f.watt(dv.offset_w)}`)}</td><td>${dv.n || 0}</td>
          <td>${l ? esc(`${f.time(l.t * 1000)}: ${f.watt(l.slow_w)} → ${f.watt(l.fast_w)}${l.pct != null ? ` (${pc(l.pct)})` : ''}`) : '—'}</td>
          <td>${esc(delay)}${v.corr != null ? `<small>r = ${esc(v.corr.toFixed(2))}</small>` : ''}</td></tr>`;
      }).join('')}</tbody></table></div><div class="msg2">${esc(this.s('mt_hint'))}</div>`
      : `<div class="msg2">${esc(this.s('mt_none'))}</div>`;
    const houseRow = mt.house_meters ? `<div class="msg2">${esc(this.s('mt_house'))}: <b>${esc(this.s('m_' + mt.house_meters))}</b>${mt.house_setting === 'auto' ? ' (auto)' : ''}</div>` : '';
    // control: key/value per part; nested values one level deep, deeper as JSON
    const fmt = v => v == null ? '—' : typeof v === 'object' ? JSON.stringify(v) : String(v);
    const dl = (obj, prefix = '') => Object.entries(obj || {}).map(([k, v]) => v && typeof v === 'object' && !Array.isArray(v) && !prefix
      ? dl(v, k + '.') : `<dt>${esc(prefix + k)}</dt><dd>${esc(fmt(v))}</dd>`).join('');
    const ctl = x.control, secs = [['k_homeems', ctl.homeems], ['k_grid', ctl.grid], ['k_plan', { ...ctl.plan, created: ctl.plan.created ? f.time(ctl.plan.created * 1000) : null, horizon_end: ctl.plan.horizon_end ? f.when(ctl.plan.horizon_end * 1000, x.now * 1000) : null }]];
    if (ctl.battery) secs.push(['k_battery', ctl.battery]);
    for (const c of ctl.chargers || []) secs.push([c.name, c]);
    const control = `<div class="kv">${secs.map(([k, o]) => `<section><h4>${esc(DBG_STR.en[k] ? this.s(k) : k)}</h4><dl>${dl(o)}</dl></section>`).join('')}</div>`;
    // log
    const lf = this._lf || 'all';
    const logs = x.log.filter(l => lf === 'all' || (lf === 'warn' ? ['warning', 'error', 'critical'].includes(l.level) : l.event));
    const log = `<div class="dbg-bar">${['all', 'warn', 'events'].map(k => `<button class="btn${k === lf ? ' pri' : ''}" data-lf="${k}">${esc(this.s('l_' + k))}</button>`).join('')}
        <span class="sp"></span><small>${esc(this.s('l_level', { v: x.logger_level }))}</small></div>
      ${logs.length ? `<div class="log">${logs.map(l => `<div><span>${esc(f._timeS.format(new Date(l.t * 1000)))}</span><span class="lv ${esc(l.level)}">${esc(l.level)}</span>
        <span class="src${l.event ? ' ev' : ''}">${esc(l.src)}</span><span>${esc(l.msg)}</span></div>`).join('')}</div>` : `<div class="msg2">${esc(this.s('l_none'))}</div>`}`;
    const fold = (k, title, html, open) => `<details data-fold="${k}"${open ? ' open' : ''}><summary><h3 style="display:inline">${esc(title)}</h3></summary>${html}</details>`;
    return `<h3>${esc(this.s('issues'))} (${all.length})</h3>${iss}
      ${fold('sensors', `${this.s('sensors')} (${x.sensors.length})`, sensors, true)}
      ${fold('checks', this.s('checks'), checks, true)}
      ${fold('meters', this.s('mt_t'), meters + houseRow, true)}
      ${fold('control', this.s('control'), control, false)}
      ${fold('log', `${this.s('log')} (${x.log.length})`, log, true)}`;
  }
}

const TABS = ['overview', 'planning', 'history', 'devices', 'charging', 'advanced', 'debug', 'notices', 'settings'];
// what is, what comes and what was, then the devices; each with its icon
const TAB_ICONS = {
  overview: 'M12 3 2 12h3v8h6v-6h2v6h6v-8h3L12 3z',
  planning: 'M19 4h-1V2h-2v2H8V2H6v2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2zm0 16H5V9h14v11zm-8-9 5 3.5-5 3.5v-7z',
  history: 'M13 3a9 9 0 0 0-9 9H1l3.9 3.9L9 12H6a7 7 0 1 1 2.05 4.95l-1.42 1.42A9 9 0 1 0 13 3zm-1 5v5l4.25 2.52.77-1.28-3.52-2.09V8H12z',
  devices: 'M4 5h16v2H4V5zm0 6h10v2H4v-2zm0 6h7v2H4v-2zm14-6a3 3 0 1 0 0 6 3 3 0 0 0 0-6z',
  charging: 'M14.5 11 11 17v-4H8.5l3.5-6v4h2.5zM17 3H7a2 2 0 0 0-2 2v16h14V5a2 2 0 0 0-2-2zm0 16H7V5h10v14z',
  advanced: 'M5 21V10h3v11H5zm5.5 0V3h3v18h-3zM16 21v-7h3v7h-3z',
};
class HomeEMSPanel extends HTMLElement {
  constructor() {
    super(); this.attachShadow({ mode: 'open' }); this._cards = []; this._onStore = () => this._update();
    this._onNav = ev => {
      const x = ev.detail;
      if (!x || !TABS.includes(x.tab)) return;
      if (x.tab === 'settings' && x.sel) { if (this._set) this._set.show(x.sel); else this._setSel = x.sel; }
      this._go(x.tab);
    };
  }
  set hass(h) { this._hass = h; if (!this._built) this._build(); this._theme(); for (const c of this._cards) c.hass = h; this._update(); }
  // light or dark: as Home Assistant shows it (its theme setting, or the device's when set to automatic)
  get _isDark() { return !(this._hass && this._hass.themes && this._hass.themes.darkMode === false); }
  _theme() {
    const dark = this._isDark;
    if (dark === this._dk) return;
    this._dk = dark;
    this.classList.toggle('light', !dark);
    for (const c of this._cards) { c._navy = dark; if (c._render) c._render(); }
  }
  set narrow(n) { this._narrow = n; this._update(); }
  set panel(p) { this._panel = p; }
  set route(_r) {}
  connectedCallback() {
    Store.listeners.add(this._onStore);
    this.addEventListener('homeems-nav', this._onNav);
    this._clock = setInterval(() => this._tick(), 5000);
  }
  disconnectedCallback() { Store.listeners.delete(this._onStore); this.removeEventListener('homeems-nav', this._onNav); clearInterval(this._clock); clearInterval(this._busyT); this._busyT = null; }
  get _entry() { return (this._panel && this._panel.config && this._panel.config.entry_id) || undefined; }
  get _tab() { const t = (location.hash || '').replace('#', ''); return TABS.includes(t) ? t : (Kept.get('homeems-tab') || 'overview'); }
  _go(tab) {
    Kept.set('homeems-tab', tab);
    window.history.replaceState(window.history.state, '', '#' + tab);
    this._update();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }
  _build() {
    this._built = true;
    // HomeEMS has its own look, dark or light as Home Assistant shows it. The cards inherit these variables.
    this.shadowRoot.innerHTML = `<style>
      :host{display:block;min-height:100vh;color-scheme:dark;
        --primary-background-color:#000;--secondary-background-color:rgba(118,118,128,.24);--card-background-color:#1c1c1e;--ha-card-background:#1c1c1e;
        --primary-text-color:#f5f5f7;--secondary-text-color:rgba(235,235,245,.6);--divider-color:rgba(84,84,88,.55);--primary-color:#0a84ff;--text-primary-color:#fff;
        --success-color:#30d158;--warning-color:#ff9f0a;--error-color:#ff453a;--disabled-text-color:#636366;
        --ha-card-border-radius:22px;--ha-card-border-color:transparent;--ha-card-border-width:0;--ha-card-box-shadow:none;
        background:#000;color:var(--primary-text-color);
        font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","SF Pro Display","Inter","Segoe UI Variable","Segoe UI",Roboto,sans-serif;
        -webkit-font-smoothing:antialiased;letter-spacing:-.01em}
      :host(.light){color-scheme:light;
        --primary-background-color:#f2f2f7;--secondary-background-color:rgba(118,118,128,.12);--card-background-color:#fff;--ha-card-background:#fff;
        --primary-text-color:#1d1d1f;--secondary-text-color:rgba(60,60,67,.6);--divider-color:rgba(60,60,67,.29);--primary-color:#007aff;
        --success-color:#34c759;--warning-color:#ff9500;--error-color:#ff3b30;--disabled-text-color:#aeaeb2;background:#f2f2f7}
      :host(.light) header{background:rgba(242,242,247,.72);border-bottom-color:rgba(60,60,67,.29)}
      .busy{display:flex;align-items:center;gap:10px;padding:0 16px 8px;font-size:12px;color:var(--secondary-text-color);font-variant-numeric:tabular-nums}
      .busy[hidden]{display:none}
      .busy .trk{flex:1;height:4px;border-radius:2px;background:var(--secondary-background-color);overflow:hidden;position:relative}
      .busy .trk i{position:absolute;left:0;top:0;bottom:0;border-radius:2px;background:var(--primary-color);transition:width .5s linear}
      .busy .trk.ind i{width:30%!important;animation:busyslide 1.4s ease-in-out infinite}
      @keyframes busyslide{0%{left:-30%}100%{left:100%}}
      .busy span{white-space:nowrap}
      :host(.light) .logo{box-shadow:0 0 0 .5px rgba(0,0,0,.1)}
      :host(.light) .live,:host(.light) nav .pl{background:rgba(118,118,128,.12)}
      :host(.light) nav button.on{background:#fff;color:#000}
      header{position:sticky;top:0;z-index:3;background:rgba(0,0,0,.72);backdrop-filter:blur(24px) saturate(1.8);-webkit-backdrop-filter:blur(24px) saturate(1.8);
             border-bottom:.5px solid rgba(84,84,88,.55)}
      ${LOW_ALL ? 'header{backdrop-filter:none!important;-webkit-backdrop-filter:none!important;background:var(--primary-background-color)!important}.busy .trk i{animation:none!important;transition:none!important}' : ''}
      .bar{display:flex;align-items:center;gap:12px;padding:14px 20px 10px;max-width:1600px;margin:0 auto;box-sizing:border-box}
      .logo{width:36px;height:36px;border-radius:9px;flex:none;box-shadow:0 0 0 .5px rgba(255,255,255,.12)}
      .tt{flex:1;min-width:0}
      h1{font-size:30px;font-weight:700;margin:0;letter-spacing:-.025em;line-height:1.15;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
      .st{font-size:14px;color:var(--secondary-text-color);margin-top:2px}
      .live{display:inline-flex;align-items:center;gap:8px;font:inherit;font-size:14px;font-weight:600;color:inherit;padding:8px 14px;border-radius:999px;
            background:rgba(118,118,128,.24);border:none;cursor:pointer}
      .live.prf{appearance:none;-webkit-appearance:none;max-width:150px;text-overflow:ellipsis} .live.prf[hidden]{display:none} .live.prf option{color:#111;background:#fff}
      .live .dt{width:9px;height:9px;border-radius:50%;background:#6b7280}
      .live.on .dt{background:#30d158;box-shadow:0 0 0 4px rgba(48,209,88,.2)}
      .rp svg{width:16px;height:16px;fill:currentColor}
      .rp.spin svg{animation:rpspin 1s linear infinite}.rp:disabled{cursor:default;opacity:.8}
      @keyframes rpspin{to{transform:rotate(360deg)}}
      .clock{font-size:18px;font-weight:600;font-variant-numeric:tabular-nums;min-width:52px;text-align:right}
      nav{display:flex;gap:4px;max-width:1600px;margin:0 auto;padding:0 20px 12px;overflow-x:auto;scrollbar-width:none;box-sizing:border-box}
      nav .pl{display:inline-flex;gap:0;padding:2px;border-radius:10px;background:rgba(118,118,128,.24)}
      nav button{border:none;background:none;color:var(--primary-text-color);font:inherit;font-size:13.5px;font-weight:500;padding:7px 16px;border-radius:8px;cursor:pointer;white-space:nowrap;transition:background .2s}
      nav button svg{width:16px;height:16px;fill:currentColor;opacity:.75;vertical-align:-3px;margin-right:7px} nav button.on svg{opacity:1}
      nav .sep{width:1px;margin:7px 5px;background:var(--divider-color);flex:none}
      nav button.on{background:#636366;color:#fff;font-weight:600;box-shadow:0 3px 8px rgba(0,0,0,.12),0 3px 1px rgba(0,0,0,.04)}
      nav button:hover{color:var(--primary-text-color)}
      main{max-width:1600px;margin:0 auto;padding:20px;box-sizing:border-box}
      .pane{display:none;gap:18px} .pane.on{display:grid}
      .ov{grid-template-columns:minmax(0,1.75fr) minmax(300px,1fr);align-items:start}
      .ov .full{grid-column:1/-1}
      .one{grid-template-columns:minmax(0,1fr)}
      .duo{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:18px;align-items:start}
      .insec{display:flex;flex-direction:column;gap:18px}
      .insec>h2,.advsec h2{display:flex;align-items:baseline;flex-wrap:wrap;gap:4px 10px;font-size:22px;font-weight:700;letter-spacing:-.02em;margin:10px 4px 0}
      .insec>h2 small{font-size:13px;font-weight:400;color:var(--secondary-text-color)}
      .adv{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,560px),1fr));gap:18px;align-items:start}
      .advsec h2{display:flex;align-items:baseline;gap:10px;font-size:22px;font-weight:700;letter-spacing:-.02em;margin:10px 4px 10px}
      .advsec h2 small{font-size:13px;font-weight:400;color:var(--secondary-text-color)}
      .advsec .none{color:var(--secondary-text-color);font-size:14px;margin:0 2px 6px}
      .bell svg{width:18px;height:18px;fill:currentColor}
      .gear[hidden]{display:none} .gear{padding:8px 10px} .gear svg{width:20px;height:20px;fill:currentColor} .gear.on{box-shadow:0 0 0 2px var(--primary-color) inset}
      .bell.has{color:#ff9f0a;background:rgba(255,159,10,.2)} .bell.on{box-shadow:0 0 0 2px var(--primary-color) inset}
      .bell .cnt{font-variant-numeric:tabular-nums;font-weight:700} .bell .cnt:empty{display:none}
      .nb{display:flex;flex-direction:column;gap:10px;max-width:900px}
      .nb-i{display:flex;gap:12px;align-items:flex-start;background:var(--card-background-color);border-radius:16px;padding:14px 16px}
      .nb-d{width:10px;height:10px;border-radius:50%;margin-top:6px;flex:none;background:var(--primary-color)}
      .nb-i.warning .nb-d{background:var(--warning-color)} .nb-i.error .nb-d{background:var(--error-color)}
      .nb-b{flex:1;min-width:0} .nb-b b{display:block;font-size:15px;font-weight:600}
      .nb-b p{margin:3px 0 0;font-size:14px;color:var(--secondary-text-color);line-height:1.4}
      .nb-b small{display:block;margin-top:6px;font-size:12px;color:var(--secondary-text-color)}
      .nb-b a{color:var(--primary-color);cursor:pointer;text-decoration:none}
      .nb-x{border:none;background:var(--secondary-background-color);color:var(--primary-text-color);border-radius:999px;font:inherit;font-size:12.5px;padding:5px 11px;cursor:pointer;flex:none}
      .nb-e{color:var(--secondary-text-color);font-size:14px;margin:4px}
      @media (max-width:980px){.ov{grid-template-columns:minmax(0,1fr)} main{padding:12px} .pane{gap:12px}
        .bar{padding:10px 12px 8px} nav{padding:0 12px 10px} h1{font-size:22px} .st{display:none}}
      @media (max-width:760px){nav button{padding:7px 12px} nav button svg{display:none}}
      @media (max-width:520px){.live .lb,.live.prf{display:none} .logo{display:none}}
    </style>
    <header><div class="bar"><span id="menu"></span><img class="logo" src="${ASSET_BASE}homeems-logo.png" alt="">
      <div class="tt"><h1 id="ttl">HomeEMS</h1><div class="st" id="sub"></div></div>
      <button class="live bell" id="bell" title=""><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 22a2 2 0 0 0 2-2h-4a2 2 0 0 0 2 2zm6-6v-5c0-3.07-1.64-5.64-4.5-6.32V4a1.5 1.5 0 0 0-3 0v.68C7.63 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2z"/></svg><span class="cnt" id="bell-n"></span></button>
      <select class="live prf" id="prof" hidden></select>
      <button class="live" id="ctl" title=""><span class="dt"></span><span class="lb" id="ctl-l"></span></button>
      <button class="live rp" id="replan" title=""><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M17.65 6.35A7.95 7.95 0 0 0 12 4a8 8 0 1 0 7.73 10h-2.08A6 6 0 1 1 12 6c1.66 0 3.14.69 4.22 1.78L13 11h7V4l-2.35 2.35z"/></svg><span class="lb" id="replan-l"></span></button><span class="clock" id="clock"></span>
      <button class="live gear" id="gear" title="" hidden><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19.14 12.94a7.07 7.07 0 0 0 .06-.94 7.07 7.07 0 0 0-.06-.94l2.03-1.58a.49.49 0 0 0 .12-.61l-1.92-3.32a.49.49 0 0 0-.59-.22l-2.39.96a7 7 0 0 0-1.62-.94l-.36-2.54a.48.48 0 0 0-.48-.41h-3.84a.48.48 0 0 0-.48.41l-.36 2.54a7.3 7.3 0 0 0-1.62.94l-2.39-.96a.49.49 0 0 0-.59.22L2.74 8.87a.48.48 0 0 0 .12.61l2.03 1.58a7.4 7.4 0 0 0 0 1.88l-2.03 1.58a.49.49 0 0 0-.12.61l1.92 3.32c.12.22.37.29.59.22l2.39-.96c.5.38 1.04.7 1.62.94l.36 2.54c.05.24.25.41.48.41h3.84c.24 0 .44-.17.48-.41l.36-2.54a7 7 0 0 0 1.62-.94l2.39.96c.22.08.47 0 .59-.22l1.92-3.32a.48.48 0 0 0-.12-.61zM12 15.6A3.6 3.6 0 1 1 12 8.4a3.6 3.6 0 0 1 0 7.2z"/></svg></button></div>
      <nav><div class="pl" id="tabs">${TABS.map(t => `${t === 'devices' ? '<i class="sep"></i>' : ''}<button data-tab="${t}" id="t-${t}">${TAB_ICONS[t] ? `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${TAB_ICONS[t]}"/></svg>` : ''}<span></span></button>`).join('')}</div></nav>
      <div class="busy" id="busy" hidden><div class="trk"><i id="busy-i"></i></div><span id="busy-t"></span></div></header>
    <main>
      <section class="pane ov" id="p-overview">
        <div id="ov-hero"></div><div id="ov-side"></div>
        <div class="full duo" id="ov-more"></div>
        <div class="full" id="ov-chart"></div>
        <div class="full" id="ov-report"></div>
      </section>
      <section class="pane one" id="p-planning"><div id="pl-main" class="insec"></div><div class="duo" id="pl-price"></div></section>
      <section class="pane one" id="p-devices"></section>
      <section class="pane one" id="p-charging"></section>
      <section class="pane one" id="p-history"></section>
      <section class="pane one" id="p-debug"></section>
      <section class="pane one" id="p-notices"><div class="nb" id="nb"></div></section>
      <section class="pane one" id="p-settings"></section>
      <section class="pane one" id="p-advanced">
        <div class="insec"><h2 id="h-review"></h2><div class="duo" id="ins-review"></div></div>
        <div class="insec"><h2 id="h-learn"></h2><div class="duo" id="ins-learn"></div></div>
        <div class="insec" id="ins-dev"><h2 id="h-dev"></h2><div class="insec" id="ins-devs"></div></div>
      </section>
    </main>`;
    const cfg = this._entry ? { entry_id: this._entry } : {};
    const add = (tag, conf, where) => {
      const el = document.createElement(tag);
      el._navy = this._isDark; el._inPanel = true;
      el.setConfig(Object.assign({}, cfg, conf));
      this.shadowRoot.getElementById(where).appendChild(el);
      this._cards.push(el);
      return el;
    };
    add('homeems-flow-card', { status: false }, 'ov-hero').setAttribute('hero', '');
    add('homeems-stats-card', {}, 'ov-side');
    add('homeems-energy-card', {}, 'ov-chart');
    // Now: what happens and why, how the battery is divided, the day so far and the expected rest
    add('homeems-status-card', { compact: true }, 'ov-more');
    add('homeems-battery-budget-card', { hide_missing: true }, 'ov-more');
    add('homeems-report-card', {}, 'ov-report');
    // Plan: the plan as a chart, per device, then the prices
    add('homeems-plan-card', { hours: 24 }, 'pl-main');
    add('homeems-schedule-card', { hours: 24 }, 'pl-main');
    add('homeems-price-card', { hours: 24 }, 'pl-price');
    add('homeems-price-heatmap-card', {}, 'pl-price');
    // Devices: per device its state, controls and (folded) settings
    add('homeems-devices-card', { tuning: false }, 'p-devices');
    // History: one day looked back on (any day HomeEMS counted, or the recorder still has)
    add('homeems-day-card', {}, 'p-history');
    add('homeems-why-card', {}, 'p-history');
    add('homeems-backtest-card', {}, 'p-history');
    // Insights: looking back, what was learned, per device the technical details
    add('homeems-review-card', {}, 'ins-review');
    add('homeems-usage-card', {}, 'ins-review');
    add('homeems-solar-card', { hide_missing: true }, 'ins-review');
    add('homeems-smart-card', {}, 'ins-learn');
    add('homeems-tuning-card', {}, 'ins-learn');
    this._advEff = add('homeems-efficiency-card', { hide_missing: true }, 'ins-devs');
    this.shadowRoot.querySelectorAll('nav button').forEach(b => b.addEventListener('click', () => this._go(b.dataset.tab)));
    this.shadowRoot.getElementById('bell').addEventListener('click', () => this._go(this._tab === 'notices' ? 'overview' : 'notices'));
    this.shadowRoot.getElementById('gear').addEventListener('click', () => {
      if (this._tab !== 'settings') { this._go('settings'); return; }
      if (this._set && this._set.dirty && !window.confirm(this._set.t('leave_q'))) return;
      this._go('overview');
    });
    this.shadowRoot.getElementById('nb').addEventListener('click', ev => {
      const x = ev.target.closest('[data-dismiss]'), link = ev.target.closest('[data-repairs]');
      if (link) {
        ev.preventDefault();
        window.history.pushState(null, '', '/config/repairs');
        window.dispatchEvent(new CustomEvent('location-changed', { detail: { replace: false } }));
        return;
      }
      if (!x || !this._hass) return;
      const id = x.dataset.dismiss;
      this._nbHidden = this._nbHidden || new Set();
      const key = x.dataset.key; // this one, not a later notice of the same kind
      this._nbHidden.add(key); this._nbKey = null; this._update();
      this._hass.callWS({ type: 'homeems/notice_dismiss', notice_id: id, ...(this._entry ? { entry_id: this._entry } : {}) })
        .catch(() => { this._nbHidden.delete(key); this._nbKey = null; this._update(); }); // not removed: shown again
    });
    // plan again now (the plan of every HomeEMS); the icon turns until the new plan is there
    this.shadowRoot.getElementById('replan').addEventListener('click', async ev => {
      const btn = ev.currentTarget;
      if (btn.disabled || !this._hass) return;
      btn.disabled = true; btn.classList.add('spin'); this._replanning = true; this._update();
      try { await Store.act(this._hass, this._entry, 'homeems', 'replan', {}); }
      finally { btn.disabled = false; btn.classList.remove('spin'); this._replanning = false; this._update(); }
    });
    this.shadowRoot.getElementById('ctl').addEventListener('click', () => {
      const d = Store.data[Store.key(this._entry)], id = d && d.entities && d.entities.hub && d.entities.hub.control_active;
      if (id) Store.act(this._hass, this._entry, 'switch', d.active ? 'turn_off' : 'turn_on', { entity_id: id });
    });
  }
  // a progress bar under the header while there is no plan yet: the step, and the time left from how long it took last time
  _busy() {
    const d = Store.data[Store.key(this._entry)], el = this.shadowRoot.getElementById('busy');
    if (!el) return;
    // every plan run shows, also with a valid plan already there; a run that fell between two polls flashes briefly
    let b = d && !d.error && d.busy;
    if (d && d.plan_runs != null) {
      if (this._runs != null && d.plan_runs !== this._runs && !b) this._flashUntil = Date.now() + 900;
      this._runs = d.plan_runs;
    }
    if (!b && this._flashUntil > Date.now()) b = { step: 'plan', since: d.now, expected_s: 0.001 };
    if (!b) { el.hidden = true; clearInterval(this._busyT); this._busyT = null; return; }
    if (this._busySig !== b.step + b.since) { this._busySig = b.step + b.since; this._busyAt = Date.now() - Math.max(0, (d.now || b.since) - b.since); }
    const f = new Fmt(this._hass, d), el2 = this.shadowRoot.getElementById('busy-i'), txt = this.shadowRoot.getElementById('busy-t');
    const run = (Date.now() - this._busyAt) / 1000, exp = b.expected_s;
    el.hidden = false;
    el2.parentElement.classList.toggle('ind', !(exp > 0));
    let note = f.s('busy_wait');
    if (exp > 0) {
      el2.style.width = `${Math.min(97, run / exp * 100).toFixed(1)}%`;
      const left = Math.round(exp - run);
      note = left > 1 ? f.s('busy_left', { t: left >= 60 ? f.s('cd_ms', { m: Math.floor(left / 60), s: String(left % 60).padStart(2, '0') }) : f.s('cd_s', { s: left }) }) : f.s('busy_almost');
    }
    txt.textContent = `${f.s('busy_' + b.step)} · ${note}`;
    if (!this._busyT) this._busyT = setInterval(() => this._busy(), 500);
  }
  _tick() {
    if (!this._hass || !this._built) return;
    const f = new Fmt(this._hass, Store.data[Store.key(this._entry)]);
    this.shadowRoot.getElementById('clock').textContent = f.time(Date.now());
  }
  _update() {
    if (!this._built || !this._hass) return;
    this._busy();
    const f = new Fmt(this._hass, Store.data[Store.key(this._entry)]);
    const d = Store.data[Store.key(this._entry)], ok = d && !d.error;
    // menu button for the sidebar on small screens
    if (customElements.get('ha-menu-button')) {
      if (!this._menu) { this._menu = document.createElement('ha-menu-button'); this.shadowRoot.getElementById('menu').appendChild(this._menu); }
      this._menu.hass = this._hass; this._menu.narrow = this._narrow;
    }
    this._tick();
    this.shadowRoot.getElementById('sub').textContent = ok && d.title && d.title !== 'HomeEMS' ? d.title : '';
    const ctl = this.shadowRoot.getElementById('ctl');
    ctl.classList.toggle('on', !!(ok && d.active));
    ctl.style.display = ok && d.entities && d.entities.hub && d.entities.hub.control_active ? '' : 'none';
    ctl.title = f.s(ok && d.active ? 'active_long' : 'shadow_long');
    this.shadowRoot.getElementById('ctl-l').textContent = f.s(ok && d.active ? 'live' : 'shadow');
    const prof = this.shadowRoot.getElementById('prof'), pEnt = ok && d.entities && d.entities.hub && d.entities.hub.profile;
    prof.hidden = !(ok && d.profiles && pEnt);
    if (!prof.hidden) {
      const html = [['', f.s('prof_normal')], ...d.profiles.list.map(x => [x.id, x.name])].map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join('');
      if (this._profHtml !== html) { this._profHtml = html; prof.innerHTML = html; }
      prof.dataset.e = pEnt; prof.title = f.s('prof_t'); prof.setAttribute('aria-label', f.s('prof_l'));
      prof.classList.toggle('on', !!d.profiles.active);
      wireProfile(prof, d, (dom, s, data) => Store.act(this._hass, this._entry, dom, s, data));
    }
    const rp = this.shadowRoot.getElementById('replan');
    rp.style.display = ok ? '' : 'none';
    rp.title = f.s(this._replanning ? 'replan_busy' : 'replan_b');
    this.shadowRoot.getElementById('replan-l').textContent = f.s(this._replanning ? 'replan_busy' : 'replan_b');
    // the charging tab with a charger: per charger its card (overview, plan, controls and settings), then the reports
    const hasEV = ok && d.chargers.length;
    const evIds = ok ? d.chargers.map(c => c.id).join(',') : this._evIds;
    if (this._ev && evIds !== this._evIds) { // a charger added or removed: build the cards again
      for (const el of this._ev) { el.remove(); this._cards = this._cards.filter(x => x !== el); }
      if (this._evReport) { this._evReport.remove(); this._cards = this._cards.filter(x => x !== this._evReport); }
      this._ev = null; this._evReport = undefined; this._evWait = false; this._calKey = undefined; // the calendars again under them
    }
    this._evIds = evIds;
    if (hasEV && !this._ev) {
      this._ev = [];
      const pane = this.shadowRoot.getElementById('p-charging');
      for (const ch of d.chargers) {
        const el = document.createElement('homeems-charger-card');
        el._navy = this._isDark; el._inPanel = true;
        el.setConfig(Object.assign(this._entry ? { entry_id: this._entry } : {}, { device: ch.id, settings: true, hours: 24 }));
        pane.appendChild(el); this._cards.push(el); el.hass = this._hass; this._ev.push(el);
      }
    }
    // the calendars the chargers follow: to look at and edit (week and month), above the reports
    const cals = hasEV ? [...new Set(d.chargers.map(c => (c.trips_conf || {}).ev_calendar).filter(Boolean))] : [];
    if (ok && cals.join(',') !== this._calKey && customElements.get('homeems-calendar-card')) {
      for (const el of this._cals || []) { el.remove(); this._cards = this._cards.filter(x => x !== el); }
      const pane = this.shadowRoot.getElementById('p-charging');
      this._cals = cals.map(ent => {
        const el = document.createElement('homeems-calendar-card');
        el.setConfig(Object.assign(this._entry ? { entry_id: this._entry } : {}, { entity: ent }));
        pane.insertBefore(el, this._evReport || null); this._cards.push(el); el.hass = this._hass;
        return el;
      });
      this._calKey = cals.join(',');
    } else if (cals.length && !customElements.get('homeems-calendar-card') && !this._calWait && window.customElements.whenDefined) {
      this._calWait = true;
      customElements.whenDefined('homeems-calendar-card').then(() => this._update());
    }
    // the departure HomeEMS follows is marked in the calendar
    if (ok) for (const el of this._cals || []) el.trips = d.chargers.map(c => c.trip).filter(Boolean);
    // the charging reports under the chargers, also when their script loads later
    if (this._ev && !this._evReport && customElements.get('homeems-ev-report-card')) {
      const rep = document.createElement('homeems-ev-report-card');
      try {
        rep.setConfig({ type: 'custom:homeems-ev-report-card' });
        this.shadowRoot.getElementById('p-charging').appendChild(rep); this._cards.push(rep); rep.hass = this._hass; this._evReport = rep;
      } catch (e) { this._evReport = false; }
    } else if (this._ev && this._evReport === undefined && !this._evWait && window.customElements.whenDefined) {
      this._evWait = true;
      customElements.whenDefined('homeems-ev-report-card').then(() => this._update());
    }
    if (ok) this._advanced(d, f);
    this._notices(ok ? d : null, f);
    // the debug tab: only when turned on in the settings
    const dbg = !!(ok && d.debug);
    if (dbg && !this._dbgCard) {
      const el = document.createElement('homeems-debug-card');
      el._navy = this._isDark; el._inPanel = true;
      el.setConfig(this._entry ? { entry_id: this._entry } : {});
      this.shadowRoot.getElementById('p-debug').appendChild(el); this._cards.push(el); el.hass = this._hass; this._dbgCard = el;
    } else if (!dbg && this._dbgCard && ok) {
      this._dbgCard.remove(); this._cards = this._cards.filter(x => x !== this._dbgCard); this._dbgCard = null;
    }
    // the settings (behind the gear): for an administrator, made when first opened (its own script may load later)
    const admin = !!(this._hass.user && this._hass.user.is_admin);
    const gear = this.shadowRoot.getElementById('gear');
    gear.hidden = !admin; gear.title = f.s('gear_t'); gear.setAttribute('aria-label', f.s('gear_t'));
    gear.classList.toggle('on', this._tab === 'settings');
    if (admin && this._tab === 'settings' && !this._set) {
      if (customElements.get('homeems-settings')) {
        const el = document.createElement('homeems-settings');
        el.entryId = this._entry; el._navy = this._isDark;
        if (this._setSel) el.start = this._setSel;
        this.shadowRoot.getElementById('p-settings').appendChild(el); this._cards.push(el); el.hass = this._hass; this._set = el;
      } else if (!this._setWait && window.customElements.whenDefined) {
        this._setWait = true;
        customElements.whenDefined('homeems-settings').then(() => this._update());
      }
    }
    // nothing set up yet besides the connection: straight to the settings, which begin with the step-by-step setup (once)
    if (admin && ok && !d.battery && !(d.live || {}).has_solar && ![d.chargers, d.appliances, d.loads, d.monitors].some(x => x && x.length) && this._tab !== 'settings' && !Kept.get('homeems-guide-seen') && Kept.set('homeems-guide-seen', '1')) {
      this._go('settings');
      return;
    }
    let tab = this._tab;
    if ((tab === 'charging' && !this._ev) || (tab === 'debug' && !this._dbgCard) || (tab === 'settings' && !admin)) tab = 'overview';
    this.shadowRoot.getElementById('ttl').textContent = f.s('tab_' + tab);
    for (const t of TABS) {
      const b = this.shadowRoot.getElementById('t-' + t);
      b.querySelector('span').textContent = f.s('tab_' + t);
      b.classList.toggle('on', t === tab);
      b.style.display = (t === 'charging' && !this._ev) || (t === 'debug' && !this._dbgCard) || t === 'notices' || t === 'settings' ? 'none' : '';
      this.shadowRoot.getElementById('p-' + t).classList.toggle('on', t === tab);
    }
    if (this._shown !== tab) {
      // on a phone the row of tabs is wider than the screen: the chosen one comes into view
      const b = this.shadowRoot.getElementById('t-' + tab), nav = b && b.closest('nav');
      if (nav && b.offsetWidth) nav.scrollLeft = b.offsetLeft - (nav.clientWidth - b.offsetWidth) / 2;
      this._shown = tab; for (const c of this._cards) if (c.rerender && c.offsetParent) { c._out = false; c.rerender(); } }
  }
}
// The bell in the header (orange with the number of notifications) and the notifications page it opens.
HomeEMSPanel.prototype._notices = function (d, f) {
  const hidden = this._nbHidden || new Set();
  const list = ((d && d.notices) || []).filter(n => !hidden.has(`${n.id}|${n.since}`));
  const bell = this.shadowRoot.getElementById('bell');
  bell.classList.toggle('has', list.length > 0);
  bell.classList.toggle('on', this._tab === 'notices');
  bell.title = f.s('nb_bell');
  this.shadowRoot.getElementById('bell-n').textContent = list.length ? String(list.length) : '';
  // the texts of Home Assistant's repair notices of HomeEMS (its own translations, loaded once)
  if (list.some(n => n.kind === 'issue') && !this._issueLoc && this._hass) {
    this._issueLoc = 'loading';
    const done = fn => { this._issueLoc = typeof fn === 'function' ? fn : this._hass.localize; this._nbKey = null; this._update(); };
    if (this._hass.loadBackendTranslation) this._hass.loadBackendTranslation('issues', 'homeems').then(done, () => done());
    else done();
  }
  const key = JSON.stringify([f.key, list, typeof this._issueLoc === 'function', d && d.now ? Math.floor(d.now / 60000) : 0]);
  if (key === this._nbKey) return;
  this._nbKey = key;
  const now = (d && d.now) || Date.now(), p = n => n.params || {};
  const names = v => (v || []).join(', ');
  const text = n => {
    const x = p(n), cur = v => v == null ? '—' : f.price(v);
    switch (n.kind) {
      case 'negative_now': return [f.s('nb_negative_now'), [f.s('nb_negative_now_b', { i: cur(x.import), e: cur(x.export) }),
        x.solar_limited ? f.s('nb_neg_pv') : '', x.cars && x.cars.length ? f.s('nb_neg_cars', { v: names(x.cars) }) : '',
        x.loads ? f.s('nb_neg_loads') : ''].filter(Boolean).join(' ')];
      case 'negative_soon': return [f.s('nb_negative_soon', { a: f.when(Date.parse(x.start), now), b: x.end ? f.time(Date.parse(x.end)) : '' }),
        [f.s('nb_negative_soon_b', { i: cur(x.import), e: cur(x.export) }), x.limit ? f.s('nb_soon_pv') : '',
          x.cars && x.cars.length ? f.s('nb_soon_cars', { v: names(x.cars) }) : ''].filter(Boolean).join(' ')];
      case 'surplus': return [f.s('nb_surplus', { c: x.charger || '' }), f.s('nb_surplus_b', { b: x.battery ? f.s('nb_surplus_bat') : '', w: f.kw(x.w), k: f.n1(x.kwh) })];
      case 'plug': return [f.s('nb_plug', { c: x.charger || '' }), f.s('nb_plug_b', { t: f.when(x.at * 1000, now), k: f.n1(x.kwh),
        x: x.trip ? f.s('nb_plug_trip', { v: x.trip }) : '' })];
      case 'tag': return [f.s('nb_tag', { c: x.charger || '' }), f.s('nb_tag_b')];
      case 'legionella': return [f.s(x.failed ? 'nb_leg_fail' : 'nb_leg_late', { n: x.name || '', t: f.temp(x.temp) }), f.s(x.failed ? 'nb_leg_fail_b' : 'nb_leg_late_b', { t: x.last ? f.when(x.last * 1000, now) : f.s('lg_never') })];
      case 'ical': return [f.s('nb_ical', { c: x.charger || '' }), f.s('nb_ical_b', { e: x.error || '?' })];
      case 'trip': {
        const t = f.when(x.at * 1000, now), s = f.pct(x.soc);
        return [f.s('nb_trip', { c: x.charger || '', v: x.title || '' }), x.km ? f.s(x.car_known === false ? 'nb_trip_km_est' : 'nb_trip_km', { t, km: f._n0.format(x.km), s })
          : x.location && x.found === false ? f.s('nb_trip_nf', { t, l: x.location, s }) : f.s('nb_trip_plain', { t, s })];
      }
      case 'efficiency': return [f.s('nb_eff'), [f.s('nb_eff_b', { a: f.pct(x.plan * 100), b: f.pct(x.measured * 100) }),
        f.s(x.plan > x.measured ? 'nb_eff_high' : 'nb_eff_low'), f.s('nb_eff_do')].join(' ')];
      case 'month': {
        const lbl = new Intl.DateTimeFormat(f.lang, { month: 'long', timeZone: 'UTC' }).format(new Date(Date.UTC(+x.period.slice(0, 4), +x.period.slice(5, 7) - 1, 15)));
        return [f.s('nb_month', { m: lbl, v: f.money(x.tsav) }), [...savedParts(x, f), f.s('nb_month_b', { n: f.money(x.net) })].filter(Boolean).join(' · ')];
      }
      case 'peak': return [f.s('nb_peak', { v: f.kw(x.w) }), [f.s('nb_peak_b', { v: f.kw(x.w), b: f.kw(x.before_w), t: f.when(x.at * 1000, now) }), x.cost ? f.s('nb_peak_c', { c: f.money(x.cost) }) : ''].filter(Boolean).join(' ')];
      case 'standby': return [f.s('nb_standby'), f.s('nb_standby_b', { w: f.watt(x.w), b: f.watt(x.before_w), y: f.money(x.year) })];
      case 'device_use': return [f.s('nb_device', { n: x.name || '' }), f.s('nb_device_b', { a: f.n1(x.kwh), b: f.n1(x.before) })];
      case 'week': return weekText(x, f);
      case 'issue': {
        const loc = typeof this._issueLoc === 'function' ? this._issueLoc : null, ph = Object.assign({}, x);
        delete ph.key;
        const tr = k => (loc && loc(`component.homeems.issues.${x.key}.${k}`, ph)) || '';
        const body = tr('description').replace(/[*_`#>]/g, '');
        return [tr('title') || x.key, body.length > 280 ? body.slice(0, 277) + '…' : body];
      }
      default: return [n.kind, ''];
    }
  };
  const el = this.shadowRoot.getElementById('nb');
  el.innerHTML = list.length ? list.map(n => {
    const [t, b] = text(n), issue = n.kind === 'issue';
    return `<div class="nb-i ${esc(n.level)}"><span class="nb-d"></span><div class="nb-b"><b>${esc(t)}</b>${b ? `<p>${esc(b)}</p>` : ''}
      <small>${esc(n.since ? f.when(n.since, now) : '')}${issue ? ` · ${esc(f.s('nb_issue'))} · <a href="/config/repairs" data-repairs>${esc(f.s('nb_open'))}</a>` : ''}</small></div>
      ${issue ? '' : `<button class="nb-x" data-dismiss="${esc(n.id)}" data-key="${esc(`${n.id}|${n.since}`)}">${esc(f.s('nb_dismiss'))}</button>`}</div>`;
  }).join('') : `<p class="nb-e">${esc(f.s('nb_empty'))}</p>`;
};
// The advanced tab: a section per device with its technical details (for now the battery's efficiency).
HomeEMSPanel.prototype._advanced = function (d, f) {
  const devs = [];
  if (d.battery) devs.push({ id: 'battery', kind: 'adv_battery', name: d.battery.name, card: this._advEff });
  if (d.live && d.live.has_solar) devs.push({ id: 'solar', kind: 'adv_solar' });
  for (const x of d.chargers || []) devs.push({ id: x.id, kind: 'adv_charger', name: x.name });
  // only what was measured or can be: a device without either has nothing to tell here
  const has = id => !!((d.response || {})[id] && !d.response[id].unavailable);
  devs.splice(0, devs.length, ...devs.filter(x => x.kind === 'adv_battery' ? d.battery.efficiency || has('battery') : has(x.id)));
  const key = JSON.stringify([f.lang, devs.map(x => [x.id, x.name]), Object.keys(d.response || {})]);
  if (key === this._advKey) return;
  this._advKey = key;
  const pane = this.shadowRoot.getElementById('ins-devs');
  const hd = (id, k) => { this.shadowRoot.getElementById(id).innerHTML = `${esc(f.s(k))} <small>${esc(f.s(k + '_sub'))}</small>`; };
  hd('h-review', 'ins_review'); hd('h-learn', 'ins_learn'); hd('h-dev', 'ins_devices');
  if (this._advEff) this._advEff.remove();
  pane.innerHTML = devs.length ? '' : `<p class="none">${esc(f.s('adv_empty'))}</p>`;
  for (const x of devs) {
    const sec = document.createElement('section');
    sec.className = 'advsec';
    const title = x.kind === 'adv_battery' || x.kind === 'adv_solar' ? f.s(x.kind) : x.name || f.s(x.kind);
    const sub = x.kind === 'adv_battery' ? (x.name && x.name !== title ? x.name : '') : x.kind === 'adv_solar' ? '' : f.s(x.kind);
    sec.innerHTML = `<h2>${esc(title)}${sub ? ` <small>${esc(sub)}</small>` : ''}</h2>`;
    const body = document.createElement('div');
    body.className = 'adv';
    if (x.card) body.appendChild(x.card);
    const rid = x.kind === 'adv_battery' ? 'battery' : x.kind === 'adv_solar' ? 'solar' : x.kind === 'adv_charger' ? x.id : null;
    if (rid && (d.response || {})[rid]) {
      this._advResp = this._advResp || {};
      let rc = this._advResp[rid];
      if (!rc) {
        rc = document.createElement('homeems-response-card');
        rc._navy = this._isDark; rc._inPanel = true;
        rc.setConfig(Object.assign(this._entry ? { entry_id: this._entry } : {}, { device: rid, tests: false }));
        this._cards.push(rc); rc.hass = this._hass; this._advResp[rid] = rc;
      }
      if (x.card) rc.style.marginTop = '12px';
      body.appendChild(rc);
    }
    sec.appendChild(body);
    pane.appendChild(sec);
  }
};
if (!customElements.get('homeems-panel')) customElements.define('homeems-panel', HomeEMSPanel);

/* ------------------------------------------------------------------ register */

/* ======================================================================= look-back: plan against reality */
const REVIEW_CSS = `
  .rv{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px;margin:6px 0 12px}
  .rv div{background:rgba(127,127,127,.08);border-radius:12px;padding:10px 12px}
  .rv .k{font-size:.84em;color:var(--secondary-text-color)} .rv .v{font-size:1.02em;margin-top:3px;font-variant-numeric:tabular-nums}
  .ev{margin:10px 0 0;padding:0;list-style:none;font-size:.92em} .ev li{padding:6px 0;border-top:1px solid var(--divider-color)}
  .ev li.ok{color:var(--secondary-text-color)} .cov{font-size:.8em;color:var(--secondary-text-color);margin-top:8px}
`;
class HomeEMSReviewCard extends HomeEMSSingleCard {
  get slow() { return true; } // a chart: live values alone redraw it less often
  static getConfigForm() { return withCommon({ schema: [{ name: 'title', selector: { text: {} } }] }); }
  get css() { return super.css + ENERGY_CSS + REVIEW_CSS; }
  // the quarters of the chosen local day that have a plan to compare with
  _quarters(d, f) {
    const day = this._day || 'today', ymd = day === 'today' ? f.ymd(d.now) : f.yesterday(d.now);
    return (d.history || []).filter(h => f.ymd(h.s) === ymd && (h.plan0 || h.plan1)).sort((a, b) => a.s - b.s);
  }
  // runs of consecutive quarters where test(h) holds, with the summed value(h) in kWh
  _runs(q, test, value) {
    const out = [];
    for (const h of q) {
      if (!test(h)) continue;
      const last = out[out.length - 1], kwh = value(h) * (h.e - h.s) / 3.6e9;
      if (last && Math.abs(last.e - h.s) < 1000) { last.e = h.e; last.kwh += kwh; } else out.push({ s: h.s, e: h.e, kwh });
    }
    return out;
  }
  body(d, f) {
    const day = this._day || 'today', q = this._quarters(d, f), b = d.battery;
    const pills = `<div class="pills">${['today', 'yesterday'].map(k => `<button data-day="${k}" class="${k === day ? 'on' : ''}">${esc(f.s('rv_' + k))}</button>`).join('')}</div>`;
    const head = `<div class="eh"><div class="title">${esc(this._config.title || f.s('rv_title'))}</div>${pills}</div>`;
    if (q.length < 4) return `${head}<div class="empty">${esc(f.s('rv_none'))}</div>`;
    const kwh = v => `${f.n1(v)} kWh`, k = h => (h.e - h.s) / 3.6e9;
    const sum = fn => q.reduce((a, h) => a + fn(h) * k(h), 0);
    const pl = h => h.plan1 || h.plan0;
    const tiles = [];
    if (b) {
      tiles.push([f.s('rv_charge'), f.s('rv_pm', { p: kwh(sum(h => Math.max(0, pl(h).b || 0))), m: kwh(sum(h => Math.max(0, h.bat || 0))) })]);
      tiles.push([f.s('rv_discharge'), f.s('rv_pm', { p: kwh(sum(h => Math.max(0, -(pl(h).b || 0)))), m: kwh(sum(h => Math.max(0, -(h.bat || 0)))) })]);
    }
    const withFc = q.filter(h => h.fc_meas != null && pl(h).h != null);
    if (withFc.length) {
      const e = withFc.reduce((a, h) => a + pl(h).h * k(h), 0), m = withFc.reduce((a, h) => a + h.fc_meas * k(h), 0);
      tiles.push([f.s('rv_use'), f.s('rv_pm_use', { p: kwh(e), m: kwh(m) })]);
    }
    const cost = (g, ip, ep) => g >= 0 ? g * ip : g * (ep != null ? ep : 0);
    tiles.push([f.s('rv_cost'), f.s('rv_pm_cost', { p: f.money(sum(h => cost(pl(h).g || 0, pl(h).ip != null ? pl(h).ip : h.ip, h.ep))),
      m: f.money(sum(h => cost(h.grid || 0, h.ip, h.ep))) })]);
    // what stood out: each with the time span it happened
    const ev = [], span = r => ({ a: f.time(r.s), b: f.time(r.e) });
    if (b) {
      const minSoc = (b.min_soc || 0) + 1;
      const empty = q.find(h => h.soc != null && h.soc <= minSoc && h.plan0 && h.plan0.soc != null && h.plan0.soc > minSoc + 4);
      if (empty) ev.push(f.s('rv_empty', { t: f.time(empty.s), v: f.pct(empty.plan0.soc) }));
      for (const r of this._runs(q, h => (h.bat || 0) > 300 && (pl(h).b || 0) < 100, h => h.bat)) if (r.kwh >= 0.1) ev.push(f.s('rv_extra_charge', { ...span(r), v: kwh(r.kwh) }));
      for (const r of this._runs(q, h => (pl(h).b || 0) > 300 && (h.bat || 0) < 100, h => pl(h).b)) if (r.kwh >= 0.1) ev.push(f.s('rv_missed_charge', { ...span(r), v: kwh(r.kwh) }));
    }
    for (const r of this._runs(withFc, h => h.fc_meas - pl(h).h > 700, h => h.fc_meas - pl(h).h)) if (r.kwh >= 0.4) ev.push(f.s('rv_more_use', { ...span(r), v: kwh(r.kwh) }));
    for (const r of this._runs(withFc, h => pl(h).h - h.fc_meas > 500, h => pl(h).h - h.fc_meas)) if (r.kwh >= 0.4) ev.push(f.s('rv_less_use', { ...span(r), v: kwh(r.kwh) }));
    const list = ev.length ? ev.map(t => `<li>${esc(t)}</li>`).join('') : `<li class="ok">${esc(f.s('rv_ok'))}</li>`;
    return `${head}<div class="rv">${tiles.map(([kk, v]) => `<div><div class="k">${esc(kk)}</div><div class="v">${esc(v)}</div></div>`).join('')}</div>
      ${b ? `<div class="wrap"><svg class="ec" id="svg"></svg></div><div class="lg" id="lg"></div>` : ''}
      <ul class="ev">${list}</ul><div class="cov">${esc(f.s('rv_cov', { h: f.n1(q.length / 4) }))}</div>`;
  }
  afterRender(d, f) {
    super.afterRender(d, f);
    for (const btn of this.shadowRoot.querySelectorAll('.pills button')) btn.addEventListener('click', () => { this._day = btn.dataset.day; this.rerender(); });
    const svg = this.shadowRoot.getElementById('svg');
    if (!svg) return;
    // the battery's charge over the day: planned beforehand (dashed) and measured (solid)
    const p = this.pal, q = this._quarters(d, f);
    const t0 = f.midnight(q[0].s), t1 = f.atHour(t0, 24);
    const W = Math.max(300, this.clientWidth - 40), H = this._tall(170), L = 38, R = 10, T = 10, B = 24, iw = W - L - R, ih = H - T - B;
    const X = t => L + (t - t0) / (t1 - t0) * iw, Y = v => T + ih - clamp(v, 0, 100) / 100 * ih;
    const parts = [];
    for (const v of [0, 50, 100]) parts.push(`<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="${p.grid}"/><text x="${L - 6}" y="${Y(v) + 4}" text-anchor="end" font-size="11" fill="${p.ink2}">${v}%</text>`);
    for (let hr = 0; hr <= 24; hr += W < 520 ? 6 : 3) parts.push(`<text x="${X(f.atHour(t0, hr)).toFixed(1)}" y="${H - 6}" text-anchor="${hr === 0 ? 'start' : hr === 24 ? 'end' : 'middle'}" font-size="11" fill="${p.ink2}">${String(hr % 24).padStart(2, '0')}:00</text>`);
    const line = (pts, extra) => pts.length >= 2 ? `<path d="${pts.map((pt, i) => `${i ? 'L' : 'M'}${pt[0].toFixed(1)} ${pt[1].toFixed(1)}`).join(' ')}" fill="none" stroke-width="2" ${extra}/>` : '';
    const mid = h => (h.s + h.e) / 2;
    parts.push(line(q.filter(h => h.plan0 && h.plan0.soc != null).map(h => [X(mid(h)), Y(h.plan0.soc)]), `stroke="#a585f5" stroke-dasharray="5 4" opacity=".8"`));
    parts.push(line(q.filter(h => h.soc != null).map(h => [X(mid(h)), Y(h.soc)]), `stroke="#a585f5"`));
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('height', H);
    svg.innerHTML = parts.join('');
    this.shadowRoot.getElementById('lg').innerHTML =
      `<span class="ls"><svg width="18" height="6"><line x1="0" x2="18" y1="3" y2="3" stroke="#a585f5" stroke-width="2"/></svg>${esc(f.s('rv_soc_real'))}</span>`
      + `<span class="ls"><svg width="18" height="6"><line x1="0" x2="18" y1="3" y2="3" stroke="#a585f5" stroke-width="2" stroke-dasharray="4 3"/></svg>${esc(f.s('rv_soc_plan'))}</span>`;
  }
}

/* ======================================================================= month and year report */
const REPORT_CSS = `
  .rp-k{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px;margin:8px 0 12px}
  .rp-k div{background:rgba(127,127,127,.09);border-radius:12px;padding:9px 12px}
  .rp-k small{display:block;font-size:.78em;color:var(--secondary-text-color)}
  .rp-k b{display:block;font-size:1.18em;font-weight:600;margin:2px 0 1px}
  .rp-k i{font-style:normal;font-size:.76em;color:var(--secondary-text-color)}
  .rp-sel{font:inherit;font-size:.9em;color:var(--primary-text-color);background:rgba(127,127,127,.12);border:none;border-radius:10px;padding:6px 10px}
  .rp-dl{font:inherit;font-size:.9em;font-weight:500;color:#fff;background:var(--primary-color);border:none;border-radius:10px;padding:7px 14px;cursor:pointer}
  .rp-dl[disabled]{opacity:.5;cursor:default}
  .rp-act{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
  .rp-n{font-size:.86em;margin-top:8px}
  svg.rp-c{display:block;width:100%;margin-top:4px}
  .rp-h{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:4px}
  .lg{display:flex;justify-content:center;flex-wrap:wrap;gap:6px 22px;font-size:.86em;color:var(--primary-text-color);margin-top:6px}
  .lg span{display:inline-flex;align-items:center;gap:7px} .lg i{width:9px;height:9px;border-radius:50%;display:inline-block}
  .lg .ls{color:var(--secondary-text-color)}
`;
class HomeEMSReportCard extends HomeEMSSingleCard {
  get slow() { return true; } // a chart: live values alone redraw it less often
  static getConfigForm() { return withCommon({ schema: [{ name: 'title', selector: { text: {} } }] }); }
  get css() { return super.css + REPORT_CSS; }
  extraKey() { return `${this._period || ''}|${this._rep ? this._rep.t : 0}|${this._busy ? 1 : 0}`; }
  _fetch(d, period) {
    if (!this._hass || (this._loading && this._loading === (period || '-'))) return;
    const n = this._reqN = (this._reqN || 0) + 1; // only the answer to the last question counts
    this._loading = period || '-';
    this._hass.callWS({ type: 'homeems/report', entry_id: d.entry_id, ...(period ? { period } : {}) }).then(r => {
      if (n !== this._reqN) return;
      this._rep = { ...r, t: Date.now() }; // ``_period`` stays empty until one is chosen: the newest, also after the month changes
    }).catch(() => { if (n === this._reqN) this._rep = this._rep && !this._rep.error && (!this._period || this._rep.period === this._period) ? { ...this._rep, t: Date.now() - 90000 } : { error: true, t: Date.now() }; }).finally(() => { if (n === this._reqN) { this._loading = false; this.rerender(); } });
  }
  body(d, f) {
    // after an error: try again after 30 s, not on every refresh
    const rep = this._rep, stale = !rep || (rep.error ? Date.now() - rep.t > 30000
      : (rep.period !== this._period && this._period) || Date.now() - rep.t > 120000);
    if (stale) this._fetch(d, this._period);
    const head = this._head(f.s('rp_title'));
    if (!rep) return `${head}<div class="empty" data-hold>${esc(f.s('rp_loading'))}</div>`;
    if (rep.error) return `${head}<div class="empty" data-hold>${esc(f.s('rp_error'))}</div>`;
    const x = rep.data || {}, p = this.pal, month = x.kind === 'month';
    const names = new Intl.DateTimeFormat(f.lang, { month: 'long', year: 'numeric', timeZone: 'UTC' });
    const label = per => per.length === 7 ? names.format(new Date(Date.UTC(+per.slice(0, 4), +per.slice(5, 7) - 1, 15))) : per;
    const periods = rep.periods && rep.periods.length ? rep.periods : [rep.period];
    const sel = `<select class="rp-sel" aria-label="${esc(f.s('rp_period'))}">${periods.map(per => `<option value="${esc(per)}"${per === rep.period ? ' selected' : ''}>${esc(label(per))}</option>`).join('')}</select>`;
    const act = `<div class="rp-h"><span class="title">${esc(this._config.title || f.s('rp_title'))}</span><div class="rp-act">${sel}<button class="rp-dl"${x.days ? '' : ' disabled'}>${esc(this._busy ? f.s('rp_busy') : f.s('rp_pdf'))}</button></div></div>`;
    if (!x.days) return `${act}<div class="empty">${esc(f.s('rp_none'))}</div>`;
    const kwh = v => `${f.n1(v)} kWh`;
    const tile = (l, v, n) => `<div><small>${esc(l)}</small><b>${esc(v)}</b>${n ? `<i>${esc(n)}</i>` : ''}</div>`;
    const tiles = [tile(f.s('rp_imp'), kwh(x.imp), f.money(x.cost)), tile(f.s('rp_exp'), kwh(x.exp), f.money(x.rev)),
      tile(f.s('rp_net'), f.money(x.net_cost), x.avg_imp != null ? f.s('rp_avg', { v: f.price(x.avg_imp) }) : '')];
    if (rep.has_solar) tiles.push(tile(f.s('rp_sol'), kwh(x.sol), x.self_use != null ? f.s('rp_self_use', { v: f.pct(x.self_use * 100) }) : ''));
    if (rep.has_solar || x.evn) tiles.push(tile(f.s('rp_tsav'), f.money(x.tsav), [savedSplit(x, f, rep), storedNote(x, f)].filter(Boolean).join(' · ')));
    else if (rep.has_battery) tiles.push(tile(f.s('rp_sav'), f.money(x.sav), [f.s('rp_bat_io', { a: kwh(x.bin), b: kwh(x.bout) }), storedNote(x, f)].filter(Boolean).join(' · ')));
    if (x.evn) tiles.push(tile(f.s('rp_ev'), f.money(x.evsav || 0), f.s('rp_ev_n', { n: f._n0.format(x.evn), k: kwh(x.evkwh || 0) })));
    // per day (month) or per month (year): from the grid up, to the grid down; one axis
    const bars = month
      ? Array.from({ length: x.length }, (_, k) => { const day = `${x.year}-${String(x.month).padStart(2, '0')}-${String(k + 1).padStart(2, '0')}`;
        return [String(k + 1), (x.rows || []).find(r => r.day === day)]; })
      : (x.rows || []).map(r => [new Intl.DateTimeFormat(f.lang, { month: 'short', timeZone: 'UTC' }).format(new Date(Date.UTC(x.year, r.month - 1, 15))), r.days ? r : null]);
    const W = Math.max(260, (this.clientWidth || 600) - 40), H = this._tall(150), L = 30, T = 8, B = 18, top = Math.max(0.1, ...bars.map(([, r]) => r ? r.imp : 0)), bot = Math.max(0, ...bars.map(([, r]) => r ? r.exp : 0));
    const sc = (H - T - B) / (top + bot), z = T + top * sc, sw = (W - L) / bars.length, bw = Math.max(2, sw * 0.62);
    const rects = bars.map(([lb, r], k) => {
      const bx = L + k * sw + (sw - bw) / 2;
      const tip = r ? `${lb}: ${f.s('rp_imp')} ${kwh(r.imp)}, ${f.s('rp_exp')} ${kwh(r.exp)}` : lb;
      return `<g><title>${esc(tip)}</title><rect x="${bx.toFixed(1)}" y="${T}" width="${bw.toFixed(1)}" height="${H - T - B}" fill="transparent"/>`
        + (r ? `<rect x="${bx.toFixed(1)}" y="${(z - r.imp * sc).toFixed(1)}" width="${bw.toFixed(1)}" height="${(r.imp * sc).toFixed(1)}" rx="2" fill="${p.house}"/>`
          + `<rect x="${bx.toFixed(1)}" y="${(z + 1).toFixed(1)}" width="${bw.toFixed(1)}" height="${(r.exp * sc).toFixed(1)}" rx="2" fill="${p.solar}"/>` : '')
        + ((!month || k % (sw >= 16 ? 2 : 5) === 0) ? `<text x="${(bx + bw / 2).toFixed(1)}" y="${H - 4}" font-size="10" text-anchor="middle" fill="${p.ink2}">${esc(lb)}</text>` : '') + '</g>';
    }).join('');
    const chart = `<svg class="rp-c" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(f.s(month ? 'rp_chart_d' : 'rp_chart_m'))}">
      <line x1="${L}" x2="${W}" y1="${z.toFixed(1)}" y2="${z.toFixed(1)}" stroke="${p.axis}"/>
      <text x="${L - 4}" y="${T + 8}" font-size="10" text-anchor="end" fill="${p.ink2}">${esc(f.n1(top))}</text>
      ${bot > 0 ? `<text x="${L - 4}" y="${H - B}" font-size="10" text-anchor="end" fill="${p.ink2}">${esc(f.n1(bot))}</text>` : ''}${rects}</svg>
      <div class="lg"><span><i style="background:${p.house}"></i>${esc(f.s('rp_imp'))}</span><span><i style="background:${p.solar}"></i>${esc(f.s('rp_exp'))}</span><span class="ls">kWh</span></div>`;
    const notes = [];
    const nm = rep.net_metering;
    if (nm && nm.end && nm.days != null && nm.days > 0) notes.push(f.s(nm.by_law ? 'rp_net_law' : 'rp_net_end', { d: f.day(new Date(nm.end + 'T12:00:00').getTime()), n: nm.days }));
    if (Math.abs(x.net || 0) >= 0.005) notes.push(f.s('rp_net_gave', { v: f.money(x.net) }));
    if ((x.neg_s || 0) >= 60) notes.push(f.s('rp_neg', { h: f.n1(x.neg_s / 3600), a: f.money(x.nearn), c: f.money(x.ncost) })
      + ((x.cut_s || 0) >= 60 ? ' ' + f.s('rp_cut', { h: f.n1(x.cut_s / 3600) }) : ''));
    if (x.days < x.length) notes.push(f.s('rp_partial', { n: x.days, l: x.length }));
    return `${act}<div class="rp-k">${tiles.join('')}</div>${chart}${notes.map(n => `<div class="why rp-n">${esc(n)}</div>`).join('')}`;
  }
  afterRender(d, f) {
    super.afterRender(d, f);
    const sel = this.shadowRoot.querySelector('.rp-sel'), dl = this.shadowRoot.querySelector('.rp-dl');
    if (sel) sel.addEventListener('change', () => { this._period = sel.value; sel.blur(); this._fetch(d, sel.value); });
    if (dl) dl.addEventListener('click', async () => {
      if (this._busy || !this._rep) return;
      this._busy = true; this.rerender();
      try {
        const per = this._rep.period, res = await this._hass.fetchWithAuth(`/api/homeems/report/${d.entry_id}/${per}.pdf`);
        if (!res.ok) throw new Error(String(res.status));
        const url = URL.createObjectURL(await res.blob()), a = document.createElement('a');
        a.href = url; a.download = `homeems-${per}.pdf`; document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 10000);
      } catch (e) { alert(f.s('rp_error')); }
      this._busy = false; this.rerender();
    });
  }
}
const USAGE_CSS = `
  .us{margin-top:6px} .us .r{display:grid;grid-template-columns:minmax(90px,38%) 1fr auto;align-items:center;gap:10px;padding:5px 0}
  .us .n{overflow:hidden;text-overflow:ellipsis;white-space:nowrap} .us .n small{display:block;color:var(--secondary-text-color);font-size:.78em}
  .us .bar{height:10px;border-radius:0 4px 4px 0;min-width:2px} .us .track{background:rgba(127,127,127,.08);border-radius:0 4px 4px 0}
  .us .v{font-variant-numeric:tabular-nums;text-align:right;font-size:.92em} .us .v small{display:block;color:var(--secondary-text-color);font-size:.8em}
  .us .tot{font-size:.86em;color:var(--secondary-text-color);margin:2px 0 6px}
  .hint{font-size:.8em;color:var(--secondary-text-color);margin-top:10px}
`;
// kWh per device for one local day, from the measured quarters: the devices HomeEMS knows and the rest of the house
class HomeEMSUsageCard extends HomeEMSSingleCard {
  get slow() { return true; } // a chart: live values alone redraw it less often
  static getConfigForm() { return withCommon({ schema: [{ name: 'title', selector: { text: {} } }] }); }
  get css() { return super.css + ENERGY_CSS + USAGE_CSS; }
  body(d, f) {
    const day = this._day || 'today', ymd = day === 'today' ? f.ymd(d.now) : f.yesterday(d.now), p = this.pal;
    const q = (d.history || []).filter(h => f.ymd(h.s) === ymd);
    const pills = `<div class="pills">${['today', 'yesterday'].map(k => `<button data-day="${k}" class="${k === day ? 'on' : ''}">${esc(f.s('rv_' + k))}</button>`).join('')}</div>`;
    const head = `<div class="eh"><div class="title">${esc(this._config.title || f.s('us_title'))}</div>${pills}</div>`;
    const mons = d.monitors || [];
    if (!q.length) return `${head}<div class="empty">${esc(f.s('us_none'))}</div>`;
    const kwh = {}, k = h => (h.e - h.s) / 3.6e9;
    let rest = 0;
    for (const h of q) {
      rest += seenW(h, 'house', 1) * k(h);
      for (const [id, w] of Object.entries(h.loads || {})) kwh[id] = (kwh[id] || 0) + w * k(h);
    }
    const info = {};
    for (const x of [...(d.chargers || []), ...(d.appliances || []), ...(d.loads || [])]) info[x.id] = { name: x.name };
    for (const m of mons) info[m.id] = { name: m.name, now: m.power_w, apart: m.apart };
    const rows = Object.entries(kwh).filter(([, v]) => v >= 0.005).map(([id, v]) => ({ id, v, ...(info[id] || { name: id }) }))
      .sort((a, b) => b.v - a.v);
    rows.push({ id: 'rest', v: rest, name: f.s('us_rest'), rest: true });
    const total = rows.reduce((a, r) => a + r.v, 0), max = Math.max(...rows.map(r => r.v), 1e-9);
    const line = r => {
      const sub = [r.now != null && day === 'today' ? f.s('us_now', { v: f.watt(r.now) }) : '', r.apart ? f.s('us_apart') : ''].filter(Boolean).join(' · ');
      return `<div class="r" title="${esc(r.name)}: ${esc(f.n1(r.v))} kWh"><div class="n">${esc(r.name)}${sub ? `<small class="s">${esc(sub)}</small>` : ''}</div>
        <div class="track"><div class="bar" style="width:${(r.v / max * 100).toFixed(1)}%;background:${r.rest ? p.house : p.devices}"></div></div>
        <div class="v">${esc(f.n1(r.v))} kWh<small>${total > 0 ? Math.round(r.v / total * 100) : 0}%</small></div></div>`;
    };
    return `${head}<div class="us"><div class="tot sub">${esc(f.s('us_total', { v: `${f.n1(total)} kWh` }))}</div>${rows.map(line).join('')}</div>
      ${mons.length ? '' : `<div class="hint">${esc(f.s('us_hint'))}</div>`}`;
  }
  afterRender(d, f) {
    super.afterRender(d, f);
    for (const btn of this.shadowRoot.querySelectorAll('.pills button')) btn.addEventListener('click', () => { this._day = btn.dataset.day; this.rerender(); });
  }
}
// the line over a chart at ``x`` (of its width ``W``) and beside it the tip with the values there ([label, text, colour]);
// without rows the line alone, without ``x`` neither
const chartTip = (w, x, W, title, rows) => {
  const svg = w.querySelector('svg'), tip = w.querySelector('.tip'), line = svg.querySelector('.dy-x');
  line.setAttribute('visibility', x == null ? 'hidden' : 'visible');
  if (x != null) { line.setAttribute('x1', x); line.setAttribute('x2', x); }
  if (x == null || !rows) { tip.style.display = 'none'; return; }
  tip.innerHTML = `<b>${esc(title)}</b>` + rows.map(([l, text, c]) => `<div class="row"><span class="k">${c ? `<i class="sw" style="background:${c};margin-right:6px"></i>` : ''}${esc(l)}</span><span>${esc(text)}</span></div>`).join('');
  tip.style.display = 'block';
  const px = x / W * svg.clientWidth, tw = tip.offsetWidth;
  tip.style.left = `${Math.max(0, Math.min(svg.clientWidth - tw, px + 12 + tw > svg.clientWidth ? px - tw - 12 : px + 12))}px`;
  tip.style.top = '6px';
};
const DAY_CSS = `
  .rp-h{padding-right:30px}
  .dy-nav{display:flex;gap:6px;align-items:center;flex-wrap:wrap}
  .dy-nav button.ar{font:inherit;font-size:1.05em;line-height:1;width:32px;height:32px;border:none;border-radius:10px;cursor:pointer;
    background:rgba(127,127,127,.12);color:var(--primary-text-color)} .dy-nav button.ar[disabled]{opacity:.35;cursor:default}
  .dy-nav input{font:inherit;font-size:.9em;color:var(--primary-text-color);background:rgba(127,127,127,.12);border:none;border-radius:10px;padding:6px 10px;color-scheme:inherit}
  .dy-nav .td{font:inherit;font-size:.86em;border:none;border-radius:10px;padding:7px 12px;cursor:pointer;background:rgba(127,127,127,.12);color:var(--primary-text-color)}
  .dy-nav .td.on{background:var(--primary-color);color:#fff}
  .dy-d{font-size:1.5em;font-weight:700;letter-spacing:-.02em;margin:6px 0 2px}
  .dy-h{font-size:.86em;font-weight:600;color:var(--secondary-text-color);text-transform:uppercase;letter-spacing:.04em;margin:16px 0 2px}
  .dy-w{position:relative} .dy-w svg{display:block;width:100%;touch-action:pan-y}
  .rp-k div.ev b{color:inherit}
`;
// One day looked back on: the totals (solar, house, car, grid, battery, money), per hour and per device
class HomeEMSDayCard extends HomeEMSSingleCard {
  get slow() { return true; } // a chart: live values alone redraw it less often
  static getConfigForm() { return withCommon({ schema: [{ name: 'title', selector: { text: {} } }] }); }
  get css() { return super.css + ENERGY_CSS + REPORT_CSS + USAGE_CSS + DAY_CSS; }
  extraKey() { const r = this._days && this._days[this._sel], w = this._pw && this._pw[this._sel]; return `${this._sel || ''}|${r ? r.t : 0}|${this._mode || ''}|${w ? w.at : 0}`; }
  _getPw(d, day) {
    this._pw = this._pw || {};
    const r = this._pw[day], today = day === this._today(new Fmt(this._hass, d));
    if (this._pwLoading === day || (r && !(r.live && !today) && !(r.error && Date.now() - r.at > 30000) && !(today && Date.now() - r.at > 120000))) return r;
    this._pwLoading = day;
    this._hass.callWS({ type: 'homeems/day_power', day, ...(this.entryId || d.entry_id ? { entry_id: this.entryId || d.entry_id } : {}) })
      .then(x => { this._pw[day] = { ...x, at: Date.now(), live: today }; })
      .catch(() => { this._pw[day] = r && !r.error ? { ...r, at: Date.now() - 90000 } : { error: true, at: Date.now() }; })
      .finally(() => { if (this._pwLoading === day) this._pwLoading = null; this.rerender(); });
    return r;
  }
  _today(f) { return f.ymd(Date.now()); }
  _midnight(f, day) { // of that day in the house's time zone (noon in UTC is the next day already from UTC+12 on)
    const noon = Date.parse(day + 'T12:00:00Z');
    return f.midnight(f.ymd(noon) > day ? noon - 43200000 : noon);
  }
  _shift(day, n) { const t = new Date(day + 'T12:00:00Z'); t.setUTCDate(t.getUTCDate() + n); return t.toISOString().slice(0, 10); }
  _get(d, f, day) {
    this._days = this._days || {};
    const r = this._days[day], today = day === this._today(f);
    if (this._loading === day || (r && !(r.live && !today) && !(r.error && Date.now() - r.t > 30000) && !(today && Date.now() - r.t > 120000))) return r;
    this._loading = day;
    this._hass.callWS({ type: 'homeems/day', day, ...(this.entryId || d.entry_id ? { entry_id: this.entryId || d.entry_id } : {}) })
      .then(x => { this._days[day] = { ...x, t: Date.now(), live: today }; })
      .catch(() => { this._days[day] = r && !r.error ? { ...r, t: Date.now() - 90000 } : { error: true, t: Date.now() }; })
      .finally(() => { if (this._loading === day) this._loading = null; this.rerender(); });
    return r;
  }
  body(d, f) {
    const today = this._today(f), p = this.pal;
    if (this._sel !== this._wasToday || !this._sel || this._sel > today) this._sel = this._sel && this._sel <= today ? this._sel : today;
    else this._sel = today; // it showed today: past midnight it shows the new day
    const day = this._sel;
    this._wasToday = day === today ? today : null;
    const r = this._get(d, f, day);
    const long = new Intl.DateTimeFormat(f.lang, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' })
      .format(new Date(day + 'T12:00:00Z'));
    const nav = `<div class="dy-nav"><button class="ar" data-go="-1" aria-label="${esc(f.s('dy_prev'))}" title="${esc(f.s('dy_prev'))}">‹</button>
      <input type="date" class="dy-in" value="${day}" max="${today}" aria-label="${esc(f.s('dy_pick'))}">
      <button class="ar" data-go="1" aria-label="${esc(f.s('dy_next'))}" title="${esc(f.s('dy_next'))}"${day >= today ? ' disabled' : ''}>›</button>
      <button class="td ${day === today ? 'on' : ''}" data-today>${esc(f.s('dy_today'))}</button></div>`;
    const head = `<div class="rp-h"><span class="title">${esc(this._config.title || f.s('dy_title'))}</span>${nav}</div><div class="dy-d">${esc(long)}</div>`;
    if (!r) return `${head}<div class="empty" data-hold>${esc(f.s('dy_loading'))}</div>`;
    if (r.error) return `${head}<div class="empty" data-hold>${esc(f.s('rp_error'))}</div>`;
    const x = r.data;
    if (!x) return `${head}<div class="empty">${esc(f.s('dy_none'))}</div>`;
    const kwh = v => `${f.n1(v || 0)} kWh`, rec = r.source === 'recorder';
    const devs = r.devices || [], cars = devs.filter(v => v.kind === 'charger');
    const ev = cars.reduce((a, c) => a + ((x.dev || {})[c.id] || 0), 0);
    const tile = (l, v, n, dot) => `<div><small>${dot ? `<i class="sw" style="background:${dot};margin-right:6px;vertical-align:-1px"></i>` : ''}${esc(l)}</small><b>${esc(v)}</b>${n ? `<i>${Array.isArray(n) ? n.map(esc).join('<br>') : esc(n)}</i>` : ''}</div>`;
    const tiles = [];
    if (r.has_solar || x.sol > 0.05) tiles.push(tile(f.s('dy_sol'), kwh(x.sol), x.self_use != null ? f.s('dy_selfuse', { v: f.pct(x.self_use * 100) }) : '', p.solar));
    // the house without the car: what the chargers loaded is counted apart (also for days long ago: kept per device)
    const self = x.self_suff != null ? f.s('dy_self', { v: f.pct(x.self_suff * 100) }) : '';
    tiles.push(cars.length ? tile(f.s('dy_use_x'), kwh(Math.max(0, x.use - ev)), [f.s('dy_tot', { v: kwh(x.use) }), self].filter(Boolean).join(' · '), p.house)
      : tile(f.s('dy_use'), kwh(x.use), self, p.house));
    if (cars.length) tiles.push(tile(f.s('dy_ev'), kwh(ev), cars.length > 1 ? cars.map(c => `${c.name || f.s('dy_removed')} ${f.n1((x.dev || {})[c.id] || 0)}`).join(' · ') : '', p.devices));
    tiles.push(tile(f.s('rp_imp'), kwh(x.imp), rec ? '' : f.money(x.cost)), tile(f.s('rp_exp'), kwh(x.exp), rec ? '' : f.money(x.rev)));
    if (r.has_battery || x.bin > 0.05) {
      // how much of the charge came from the sun: per hour, the solar the house did not use and that was not exported
      // (the house is served first), at most what went into the battery; from the day totals when no hours are kept
      const fromSun = (sol, exp, use, bin, bout) => Math.min(bin, Math.max(0, Math.max(0, sol - exp) - Math.max(0, use - bout)));
      const hh = x.hours;
      const sun = hh && hh.bin ? hh.bin.reduce((a, b, i) => a + fromSun(hh.sol[i] || 0, hh.exp[i] || 0, hh.use[i] || 0, b || 0, hh.bout[i] || 0), 0)
        : fromSun(x.sol || 0, x.exp || 0, x.use || 0, x.bin || 0, x.bout || 0);
      const subs = [];
      if ((r.has_solar || x.sol > 0.05) && x.bin > 0.05) subs.push(f.s('dy_bat_sun', { v: kwh(sun), p: f.pct(Math.min(100, sun / x.bin * 100)) }));
      subs.push(f.s('dy_bat_out', { v: kwh(x.bout) }));
      tiles.push(tile(f.s('dy_bat_in'), kwh(x.bin), subs, p.battery));
    }
    if (!rec) {
      tiles.push(tile(f.s('rp_net'), f.money(x.net_cost), x.avg_imp != null ? f.s('rp_avg', { v: f.price(x.avg_imp) }) : ''));
      if ((x.tsav || 0) !== 0) tiles.push(tile(f.s('dy_sav'), f.money(x.tsav), [savedSplit(x, f, r), storedNote(x, f)].filter(Boolean)));
    }
    // per hour: use (the car apart) with solar as a line; the grid, from it up and to it down. kWh, one axis each
    const hs = x.hours, notes = [], mode = this._mode || 'energy';
    let charts = '';
    const pills = `<div class="pills" style="margin-top:14px">${['energy', 'power'].map(m => `<button data-mode="${m}" class="${m === mode ? 'on' : ''}">${esc(f.s('dy_m_' + m))}</button>`).join('')}</div>`;
    this._tipRows = null;
    if (mode === 'power') charts = this._powerCharts(d, f, day, cars, p);
    else if (hs) {
      // an hour that is still to come, or in which nothing was measured, is not an hour without power
      const nowH = day === today ? Number(f.hour(Date.now())) : 24, clock = f.hoursOf(this._midnight(f, day));
      const unknown = h => h > nowH || !!(hs.t && !hs.t[h]);
      const evh = Array.from({ length: 24 }, (_, h) => cars.reduce((a, c) => a + ((hs.dev[c.id] || [])[h] || 0), 0));
      const W = Math.max(280, (this.clientWidth || 640) - 40), L = 34, T = 10, B = 20, sw = (W - L) / 24, bw = Math.max(3, sw * 0.62);
      const bx = h => L + h * sw + (sw - bw) / 2, cx = h => L + h * sw + sw / 2;
      const ticks = h => (h % (sw >= 22 ? 2 : 3) === 0 ? `<text x="${cx(h).toFixed(1)}" y="${'{H}'}" font-size="10" text-anchor="middle" fill="${p.ink2}">${String(h).padStart(2, '0')}</text>` : '');
      // chart 1
      const H1 = this._tall(170), top1 = Math.max(0.1, ...hs.use, ...hs.sol), s1 = (H1 - T - B) / top1, z1 = H1 - B;
      let c1 = '';
      for (let h = 0; h < 24; h++) {
        const car = Math.min(evh[h], hs.use[h]), rest = hs.use[h] - car;
        c1 += `<rect x="${bx(h).toFixed(1)}" y="${(z1 - rest * s1).toFixed(1)}" width="${bw.toFixed(1)}" height="${(rest * s1).toFixed(1)}" rx="2" fill="${p.house}"/>`;
        if (car > 0.005) c1 += `<rect x="${bx(h).toFixed(1)}" y="${(z1 - hs.use[h] * s1).toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(0, car * s1 - 2).toFixed(1)}" rx="2" fill="${p.devices}"/>`;
        c1 += ticks(h).replace('{H}', H1 - 5);
      }
      let pen = 'M';
      const solPath = hs.sol.some(v => v > 0.005) ? `<path d="${hs.sol.map((v, h) => {
        if (unknown(h)) { if (clock[h].length) pen = 'M'; return ''; } // the hour the clock skips leaves no gap
        const to = `${pen}${cx(h).toFixed(1)} ${(z1 - v * s1).toFixed(1)}${pen === 'M' ? 'h0' : ''}`; // h0: an hour by itself is a dot
        pen = 'L';
        return to;
      }).join('')}" fill="none" stroke="${p.solar}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>` : '';
      const grid1 = [0.5, 1].map(k => `<line x1="${L}" x2="${W}" y1="${(z1 - top1 * k * s1).toFixed(1)}" y2="${(z1 - top1 * k * s1).toFixed(1)}" stroke="${p.grid}"/><text x="${L - 5}" y="${(z1 - top1 * k * s1 + 3).toFixed(1)}" font-size="10" text-anchor="end" fill="${p.ink2}">${esc(f.n1(top1 * k))}</text>`).join('');
      const lg1 = `<div class="lg"><span><i style="background:${p.house}"></i>${esc(f.s(cars.length ? 'dy_house' : 'dy_use'))}</span>${cars.length ? `<span><i style="background:${p.devices}"></i>${esc(f.s('dy_car'))}</span>` : ''}${hs.sol.some(v => v > 0.005) ? `<span><i style="background:${p.solar}"></i>${esc(f.s('dy_sol'))}</span>` : ''}<span class="ls">kWh</span></div>`;
      // chart 2
      const H2 = this._tall(140), up = Math.max(0.1, ...hs.imp), dn = Math.max(0, ...hs.exp), s2 = (H2 - T - B) / (up + dn), z2 = T + up * s2;
      let c2 = '';
      for (let h = 0; h < 24; h++) {
        c2 += `<rect x="${bx(h).toFixed(1)}" y="${(z2 - hs.imp[h] * s2).toFixed(1)}" width="${bw.toFixed(1)}" height="${(hs.imp[h] * s2).toFixed(1)}" rx="2" fill="${p.house}"/>`;
        if (hs.exp[h] > 0.005) c2 += `<rect x="${bx(h).toFixed(1)}" y="${(z2 + 1).toFixed(1)}" width="${bw.toFixed(1)}" height="${(hs.exp[h] * s2).toFixed(1)}" rx="2" fill="${p.solar}"/>`;
        c2 += ticks(h).replace('{H}', H2 - 5);
      }
      const ax2 = `<line x1="${L}" x2="${W}" y1="${z2.toFixed(1)}" y2="${z2.toFixed(1)}" stroke="${p.axis}"/><text x="${L - 5}" y="${T + 8}" font-size="10" text-anchor="end" fill="${p.ink2}">${esc(f.n1(up))}</text>`
        + (dn > 0 ? `<text x="${L - 5}" y="${H2 - B}" font-size="10" text-anchor="end" fill="${p.ink2}">${esc(f.n1(dn))}</text>` : '');
      const lg2 = `<div class="lg"><span><i style="background:${p.house}"></i>${esc(f.s('rp_imp'))}</span><span><i style="background:${p.solar}"></i>${esc(f.s('rp_exp'))}</span><span class="ls">kWh</span></div>`;
      const hover = H => `<line class="dy-x" x1="0" x2="0" y1="${T}" y2="${H - B}" stroke="${p.ink2}" stroke-dasharray="2 3" visibility="hidden"/>`;
      // what the tip shows per hour
      this._tipRows = Array.from({ length: 24 }, (_, h) => {
        const v = x => unknown(h) ? null : x;
        return [...(hs.sol.some(v => v > 0.005) ? [[f.s('dy_sol'), v(hs.sol[h]), p.solar]] : []), [f.s(cars.length ? 'dy_house' : 'dy_use'), v(Math.max(0, hs.use[h] - evh[h])), p.house],
          ...(cars.length ? [[f.s('dy_car'), v(evh[h]), p.devices]] : []), [f.s('rp_imp'), v(hs.imp[h])], [f.s('rp_exp'), v(hs.exp[h])],
          ...(r.has_battery ? [[f.s('dy_bat'), null, p.battery, v(f.s('rp_bat_io', { a: kwh(hs.bin[h]), b: kwh(hs.bout[h]) })) || '—']] : [])];
      });
      const geo = `data-l="${L}" data-sw="${sw.toFixed(3)}" data-w="${W}"`;
      charts = `<div class="dy-h">${esc(f.s('dy_c1'))}</div><div class="dy-w" ${geo}><svg viewBox="0 0 ${W} ${H1}" role="img" aria-label="${esc(f.s('dy_c1'))}">
          <line x1="${L}" x2="${W}" y1="${z1}" y2="${z1}" stroke="${p.axis}"/>${grid1}${c1}${solPath}${hover(H1)}</svg><div class="tip"></div></div>${lg1}
        <div class="dy-h">${esc(f.s('dy_c2'))}</div><div class="dy-w" ${geo}><svg viewBox="0 0 ${W} ${H2}" role="img" aria-label="${esc(f.s('dy_c2'))}">${ax2}${c2}${hover(H2)}</svg><div class="tip"></div></div>${lg2}`;
    }
    // per device, the rest of the house as its own row
    // a removed device keeps its name (marked as removed); one removed before names were kept: "removed device"
    const named = devs.map(v => ({ ...v, name: v.name ? (v.removed ? f.s('dy_removed_n', { n: v.name }) : v.name) : f.s('dy_removed'), v: (x.dev || {})[v.id] || 0 }))
      .filter(v => v.v >= 0.005).sort((a, b) => b.v - a.v);
    const restV = Math.max(0, (x.use || 0) - named.reduce((a, v) => a + v.v, 0));
    const rows = [...named, { id: 'rest', name: f.s('dy_rest'), v: restV, rest: true }], total = rows.reduce((a, v) => a + v.v, 0), max = Math.max(1e-9, ...rows.map(v => v.v));
    const list = `<div class="dy-h">${esc(f.s('dy_devs'))}</div><div class="us">${rows.map(v => `<div class="r" title="${esc(v.name)}: ${esc(f.n1(v.v))} kWh"><div class="n">${esc(v.name)}</div>
      <div class="track"><div class="bar" style="width:${(v.v / max * 100).toFixed(1)}%;background:${v.rest ? p.house : v.kind === 'charger' ? p.devices : p.discharge}"></div></div>
      <div class="v">${esc(f.n1(v.v))} kWh<small>${total > 0 ? Math.round(v.v / total * 100) : 0}%</small></div></div>`).join('')}</div>`;
    if (rec) notes.push(f.s('dy_rec'));
    else if (x.t > 0 && day !== today && x.t < 23.5 * 3600) notes.push(f.s('dy_partial', { h: f.n1(x.t / 3600) }));
    const cov = x.coverage || {};
    if (!rec && cov.measured != null && cov.measured < 0.98) notes.push(f.s('dy_cov', { p: `${Math.round(cov.measured * 100)}%` }));
    if (!rec && x.money_complete === false) notes.push(f.s('dy_money'));
    if (!rec && x.bat_src === 'counter') notes.push(f.s('dy_bat_src'));
    return `${head}<div class="rp-k">${tiles.join('')}</div>${pills}${charts}${list}${notes.map(n => `<div class="why rp-n">${esc(n)}</div>`).join('')}`;
  }
  // the power over the day (kW): use, the car and solar; the grid (up: import) and the battery (up: charging)
  _powerCharts(d, f, day, cars, p) {
    const pw = this._getPw(d, day);
    if (!pw) return `<div class="empty" data-hold>${esc(f.s('dy_loading'))}</div>`;
    if (pw.error) return `<div class="empty" data-hold>${esc(f.s('rp_error'))}</div>`;
    if (!pw.t.length) return `<div class="empty">${esc(f.s('dy_p_none'))}</div>`;
    // the place of a point is the part of the day that has passed, not the clock: that one jumps on the day it changes
    const mid = this._midnight(f, day), len = f.atHour(mid, 24) - mid, step = pw.step * 1000, clock = f.hoursOf(mid), at = pw.t.map(t => (t - mid + step / 2) / len);
    const ev = pw.t.map((_, i) => cars.reduce((a, c) => a + ((pw.dev[c.id] || [])[i] || 0), 0)) , hasSol = pw.sol.some(v => v > 20), hasBat = pw.bat.some(v => Math.abs(v) > 20);
    const W = Math.max(280, (this.clientWidth || 640) - 40), L = 34, T = 10, B = 20, X = v => L + v * (W - L);
    const xt = H => Array.from({ length: 13 }, (_, k) => k * 2).filter(h => h < 24 && clock[h].length && (W > 420 || h % 4 === 0)).map(h => `<text x="${X((clock[h][0] - mid) / len).toFixed(1)}" y="${H - 5}" font-size="10" text-anchor="middle" fill="${p.ink2}">${String(h).padStart(2, '0')}</text>`).join('');
    const line = (vals, y, c, w = 2) => `<path d="${vals.map((v, i) => `${i ? 'L' : 'M'}${X(at[i]).toFixed(1)} ${y(v).toFixed(1)}`).join('')}" fill="none" stroke="${c}" stroke-width="${w}" stroke-linejoin="round" stroke-linecap="round"/>`;
    const area = (vals, y, z, c) => `<path d="M${X(at[0]).toFixed(1)} ${z.toFixed(1)}${vals.map((v, i) => `L${X(at[i]).toFixed(1)} ${y(v).toFixed(1)}`).join('')}L${X(at[at.length - 1]).toFixed(1)} ${z.toFixed(1)}Z" fill="${c}" fill-opacity=".28" stroke="none"/>`;
    const kw = v => f.n1(v / 1000);
    // chart 1
    const house = pw.use.map((v, i) => Math.max(0, v - ev[i]));  // the house without the car
    const H1 = this._tall(180), top1 = Math.max(500, ...house, ...ev, ...pw.sol), y1 = v => H1 - B - v / top1 * (H1 - T - B);
    const g1 = [0.5, 1].map(k => `<line x1="${L}" x2="${W}" y1="${y1(top1 * k).toFixed(1)}" y2="${y1(top1 * k).toFixed(1)}" stroke="${p.grid}"/><text x="${L - 5}" y="${(y1(top1 * k) + 3).toFixed(1)}" font-size="10" text-anchor="end" fill="${p.ink2}">${esc(kw(top1 * k))}</text>`).join('');
    const c1 = (hasSol ? area(pw.sol, y1, y1(0), p.solar) + line(pw.sol, y1, p.solar) : '') + line(house, y1, p.house) + (cars.length && ev.some(v => v > 20) ? line(ev, y1, p.devices) : '');
    const lg1 = `<div class="lg"><span><i style="background:${p.house}"></i>${esc(f.s(cars.length ? 'dy_house' : 'dy_use'))}</span>${cars.length ? `<span><i style="background:${p.devices}"></i>${esc(f.s('dy_car'))}</span>` : ''}${hasSol ? `<span><i style="background:${p.solar}"></i>${esc(f.s('dy_sol'))}</span>` : ''}<span class="ls">kW</span></div>`;
    // chart 2: signed, zero in the middle of what there is
    const H2 = this._tall(170), up = Math.max(500, ...pw.grid, ...pw.bat), dn = Math.max(0, ...pw.grid.map(v => -v), ...pw.bat.map(v => -v));
    const y2 = v => T + (up - v) / (up + dn) * (H2 - T - B), z2 = y2(0);
    const c2 = area(pw.grid.map(v => Math.max(0, v)), y2, z2, p.house) + area(pw.grid.map(v => Math.min(0, v)), y2, z2, p.solar)
      + line(pw.grid, y2, p.ink2, 1.2) + (hasBat ? line(pw.bat, y2, p.battery) : '');
    const ax2 = `<line x1="${L}" x2="${W}" y1="${z2.toFixed(1)}" y2="${z2.toFixed(1)}" stroke="${p.axis}"/><text x="${L - 5}" y="${T + 8}" font-size="10" text-anchor="end" fill="${p.ink2}">${esc(kw(up))}</text>`
      + (dn > 0 ? `<text x="${L - 5}" y="${H2 - B}" font-size="10" text-anchor="end" fill="${p.ink2}">−${esc(kw(dn))}</text>` : '');
    const lg2 = `<div class="lg"><span><i style="background:${p.house}"></i>${esc(f.s('rp_imp'))}</span><span><i style="background:${p.solar}"></i>${esc(f.s('rp_exp'))}</span>${hasBat ? `<span><i style="background:${p.battery}"></i>${esc(f.s('dy_bat_l'))}</span>` : ''}<span class="ls">kW</span></div>`;
    const hv = H => `<line class="dy-x" x1="0" x2="0" y1="${T}" y2="${H - B}" stroke="${p.ink2}" stroke-dasharray="2 3" visibility="hidden"/>`;
    this._pwTip = { at, L, W, rows: pw.t.map((t, i) => [f.hm(t) + (pw.step > 300 ? ' – ' + f.hm(t + step) : ''), [
      ...(hasSol ? [[f.s('dy_sol'), pw.sol[i], p.solar]] : []), [f.s(cars.length ? 'dy_house' : 'dy_use'), house[i], p.house],
      ...(cars.length ? [[f.s('dy_car'), ev[i], p.devices]] : []), [f.s('dy_grid_l'), pw.grid[i]], ...(hasBat ? [[f.s('dy_bat_l'), pw.bat[i], p.battery]] : [])]]) };
    const note = pw.step >= 3600 ? `<div class="why rp-n">${esc(f.s('dy_p_hour'))}</div>` : '';
    return `<div class="dy-h">${esc(f.s('dy_p1'))}</div><div class="dy-w pw"><svg viewBox="0 0 ${W} ${H1}" role="img" aria-label="${esc(f.s('dy_p1'))}">
        <line x1="${L}" x2="${W}" y1="${y1(0)}" y2="${y1(0)}" stroke="${p.axis}"/>${g1}${c1}${xt(H1)}${hv(H1)}</svg><div class="tip"></div></div>${lg1}
      <div class="dy-h">${esc(f.s('dy_p2'))}</div><div class="dy-w pw"><svg viewBox="0 0 ${W} ${H2}" role="img" aria-label="${esc(f.s('dy_p2'))}">${ax2}${c2}${xt(H2)}${hv(H2)}</svg><div class="tip"></div></div>${lg2}${note}`;
  }
  afterRender(d, f) {
    super.afterRender(d, f);
    const root = this.shadowRoot, go = day => { this._sel = day; this.rerender(); };
    for (const b of root.querySelectorAll('[data-mode]')) b.addEventListener('click', () => { this._mode = b.dataset.mode; this.rerender(); });
    for (const b of root.querySelectorAll('[data-go]')) b.addEventListener('click', () => go(this._shift(this._sel, +b.dataset.go)));
    const td = root.querySelector('[data-today]');
    if (td) td.addEventListener('click', () => go(this._today(f)));
    const inp = root.querySelector('.dy-in');
    if (inp) { // typed in parts, each a "change": taken after a pause, with Enter or on leaving the field
      let timer = null;
      const take = () => {
        clearTimeout(timer);
        const v = inp.value;
        if (!/^[12]\d{3}-\d{2}-\d{2}$/.test(v) || v === this._sel || !inp.isConnected) return;
        inp.blur(); go(v <= this._today(f) ? v : this._today(f));
      };
      inp.addEventListener('change', () => { clearTimeout(timer); timer = setTimeout(take, 900); });
      inp.addEventListener('blur', take);
      inp.addEventListener('keydown', ev => { if (ev.key === 'Enter') take(); });
    }
    // hover (or touch): one hour, in both charts at once
    const wraps = [...root.querySelectorAll('.dy-w')];
    // the line in both charts, the tip only in the one under the pointer
    if (wraps.length && wraps[0].classList.contains('pw')) return this._pwHover(wraps, f);
    const show = (h, at) => wraps.forEach(w => {
      if (h == null || !this._tipRows) return chartTip(w, null);
      const sw = +w.dataset.sw, hour = k => `${String(k % 24).padStart(2, '0')}:00`;
      chartTip(w, +w.dataset.l + h * sw + sw / 2, +w.dataset.w, `${hour(h)} – ${hour(h + 1)}`,
        w === at && this._tipRows[h].map(([l, v, c, txt]) => [l, txt || (v == null ? '—' : `${f.n1(v)} kWh`), c]));
    });
    for (const w of wraps) {
      const at = ev => {
        const svg = w.querySelector('svg'), rect = svg.getBoundingClientRect(), W = +w.dataset.w;
        const x = (ev.clientX - rect.left) / rect.width * W, h = Math.floor((x - +w.dataset.l) / +w.dataset.sw);
        show(h >= 0 && h < 24 ? h : null, w);
      };
      w.addEventListener('pointermove', at); w.addEventListener('pointerdown', at);
      w.addEventListener('pointerleave', () => show(null));
    }
  }
  _pwHover(wraps, f) {
    const tp = this._pwTip;
    if (!tp) return;
    const show = (i, at) => wraps.forEach(w => {
      if (i == null) return chartTip(w, null);
      const [when, rows] = tp.rows[i];
      chartTip(w, tp.L + tp.at[i] * (tp.W - tp.L), tp.W, when, w === at && rows.map(([l, v, c]) => [l, f.watt(v), c]));
    });
    for (const w of wraps) {
      const at = ev => {
        const rect = w.querySelector('svg').getBoundingClientRect(), x = (ev.clientX - rect.left) / rect.width * tp.W;
        const m = (x - tp.L) / (tp.W - tp.L);
        if (m < 0 || m > 1) return show(null);
        let best = 0;
        for (let k = 1; k < tp.at.length; k++) if (Math.abs(tp.at[k] - m) < Math.abs(tp.at[best] - m)) best = k;
        show(best, w);
      };
      w.addEventListener('pointermove', at); w.addEventListener('pointerdown', at);
      w.addEventListener('pointerleave', () => show(null));
    }
  }
}
const HEATMAP_CSS = `
  .hm{display:grid;grid-template-columns:auto repeat(24,1fr);gap:2px;align-items:center;margin-top:8px}
  .hm .d{font-size:.84em;color:var(--secondary-text-color);padding-right:8px;white-space:nowrap}
  .hm .c{height:30px;border-radius:3px;position:relative} .hm .c.na{background:rgba(127,127,127,.08)}
  .hm .c.now{outline:2px solid var(--primary-text-color);outline-offset:1px;z-index:1}
  .hm .c.past{opacity:.55} .hm .h{font-size:.72em;color:var(--secondary-text-color);text-align:center}
  .hm .av{font-size:.76em;color:var(--secondary-text-color);padding-left:8px;white-space:nowrap}
  .hk{display:flex;align-items:center;gap:6px;font-size:.78em;color:var(--secondary-text-color);margin-top:10px}
  .hk i{display:inline-block;width:18px;height:10px;border-radius:2px}
`;
// the import price per hour: yesterday, today and (once known) tomorrow, cheap (green) to expensive (red)
class HomeEMSPriceHeatmapCard extends HomeEMSSingleCard {
  get slow() { return true; } // a chart: live values alone redraw it less often
  static getConfigForm() { return withCommon({ schema: [{ name: 'title', selector: { text: {} } }] }); }
  get css() { return super.css + HEATMAP_CSS; }
  body(d, f) {
    const head = this._head(f.s('hm_title'));
    // whole hours of the house: not everywhere those of UTC
    const d0 = f.midnight(d.now), hourOf = t => t - (t - d0 % 3600000) % 3600000, nowH = hourOf(d.now);
    const byHour = {}, add = (t, v) => {
      if (v == null) return;
      const h = hourOf(t), b = byHour[h] || (byHour[h] = [0, 0]);
      b[0] += v; b[1] += 1;
    };
    for (const h of d.history || []) add(h.s, h.ip);
    for (const s of d.slots || []) if (s.s >= d.now - 900000 || !byHour[hourOf(s.s)]) add(s.s, s.ip);
    const mean = ts => { const b = ts.map(t => byHour[t]).filter(Boolean); return b.length ? sum(b.map(x => x[0])) / sum(b.map(x => x[1])) : null; };
    const days = [['hm_yesterday', -1], ['hm_today', 0], ['hm_tomorrow', 1]].map(([key, off]) => {
      const hours = f.hoursOf(f.midnight(d0 + off * 86400000 + 43200000));
      return { key, hours, vals: hours.map(mean) };
    }).filter(r => r.vals.some(v => v != null));
    if (!days.length) return `${head}<div class="empty">${esc(f.s('hm_none'))}</div>`;
    const ramp = PRICE_RAMP[this.dark ? 'dark' : 'light'], lvl = priceLevel(days.flatMap(r => r.vals));
    const cell = (ts, v, t = ts[ts.length - 1]) => v == null ? `<div class="c na"></div>`
      : `<div class="c${ts.includes(nowH) ? ' now' : t < nowH ? ' past' : ''}" style="background:${ramp[lvl(v)]}" title="${esc(f.time(ts[0]))}: ${esc(f.price(v))}"></div>`;
    const avg = vals => { const v = vals.filter(x => x != null); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null; };
    const hdr = `<div></div>${Array.from({ length: 24 }, (_, i) => `<div class="h">${i % 6 === 0 ? String(i).padStart(2, '0') : ''}</div>`).join('')}<div></div>`;
    const rows = days.map(r => `<div class="d">${esc(f.s(r.key))}</div>${r.hours.map((t, i) => cell(t, r.vals[i])).join('')}<div class="av s">${avg(r.vals) != null ? esc(f.s('hm_avg', { v: f.price(avg(r.vals)) })) : ''}</div>`).join('');
    const key = `<div class="hk key"><span>${esc(f.s('hm_cheap'))}</span>${ramp.map(c => `<i style="background:${c}"></i>`).join('')}<span>${esc(f.s('hm_dear'))}</span></div>`;
    return `${head}<div class="hm" style="grid-template-columns:auto repeat(24,1fr) auto">${hdr}${rows}</div>${key}`;
  }
}
/* ======================================================================= why, looking back and the smart functions */
Object.assign(I18N.en, {
  r_guard_refill: 'Nearly empty after helping the grid connection: charging in the quiet moments, ready for the next peak.', nb_leg_fail: '{n} did not get to {t}', nb_leg_fail_b: 'The hot run against legionella was not hot enough for long enough. Last time it was: {t}. HomeEMS tries again tomorrow. Check the upper limit of the boiler and whether it can get this hot.', nb_leg_late: '{n} is due for a hot run ({t})', nb_leg_late_b: 'The water has not been hot enough against legionella in time. Last time: {t}. Check whether HomeEMS controls the boiler.',
  nb_tag: '{c}: charging card needed', nb_tag_b: 'The car is plugged in, but the charger waits for a card. Hold the card to it, or it will not charge.',
  r_peak_guard: 'Keeping this quarter below the peak of the month: supplying the house for a moment.', c_hard_limit: 'The hard charge limit is reached: it does not charge further.', hard_l: 'Hard limit',
  nb_peak: 'New monthly peak: {v}', nb_peak_b: 'The highest quarter of this month was {b}, at {t} it became {v}.', nb_peak_c: 'That costs about {c} a month more.',
  nb_standby: 'Standby use has gone up', nb_standby_b: 'At night your house now uses about {w}, before {b}. That is about {y} a year. Is something on that could be off?',
  nb_device: '{n} uses more than normal', nb_device_b: '{a} kWh per day of use lately, {b} kWh before.',
  nb_week: 'Your energy week {a} – {b}', nb_week_b: '{k} kWh used, {p}, {s} saved.', nb_paid: '{v} paid', nb_got: '{v} received', nb_week_n: 'Notable: {n} {a} kWh, {b} kWh the week before.',
  tip_standby: 'Tip: find what uses {w} more at night, it costs {g} a week.', tip_dear_hours: 'Tip: {k} kWh came from the grid in the dearest hours. Moving half of it saves {g} a week.',
  tip_use_sun: 'Tip: {k} kWh of solar went to the grid. Using more yourself saves up to {g} a week.', tip_efficiency: 'Tip: the battery reaches another efficiency than the plan uses. Updating it saves up to {g} a week.',
  skip_b: 'Skip this event', skip_undo: 'Count it again', skip_l: 'Event skipped',
  wy_title: 'Why does it do this?', wy_sub: 'Every decision with its reason, newest first', wy_all: 'Everything', wy_none: 'No decisions kept for this day.', wy_since: 'since {t}', wy_more: 'Show all ({n})',
  wy_away: 'No car connected.', wy_free: 'The solar panels may give all they can.', wy_limited: 'The solar panels are limited: feeding in costs money now.', wy_setp: 'set to {v}', wy_price: 'price {v}', wy_export: 'export price {v}', wy_soc: 'charge {v}', wy_goal: 'goal {v}', wy_next: 'charges from {t}', wy_start: 'starts at {t}',
  wy_ap_idle: 'Nothing planned.', wy_ap_waiting: 'Waiting for its planned start.', wy_ap_starting: 'Being started: the cheapest moment is now.', wy_ap_running: 'Running.', wy_ap_done: 'Finished.', wy_ap_uncertain: 'Started, but whether it runs cannot be seen.', wy_ap_failed: 'Starting did not work.', wy_ap_cancelled: 'The planned run was cancelled.', wy_ap_expired: 'The planned start passed without a run.',
  bt_title: 'Look back: what if?', bt_sub: 'Your own measured days, worked out again with another contract or battery', bt_contract: 'Contract', bt_c_current: 'As it was', bt_c_fixed: 'Fixed price', bt_c_day_night: 'High and low rate', bt_c_dynamic: 'Price per hour',
  bt_battery: 'Battery', bt_b_current: 'As it is', bt_b_none: 'No battery', bt_b_custom: 'Another size', bt_price: 'Price per kWh', bt_high: 'High rate', bt_low: 'Low rate', bt_from: 'Low from', bt_to: 'until', bt_weekend: 'Low rate all weekend', bt_export: 'Paid for export', bt_export_ph: 'as now', bt_net: 'Net metering', bt_net_same: 'As now', bt_yes: 'Yes', bt_no: 'No',
  bt_add: 'Surcharge per kWh', bt_fixed: 'Difference in fixed costs per year', bt_kwh: 'Capacity', bt_w: 'Power', bt_trade: 'Sell from the battery', bt_go: 'Work it out', bt_busy: 'Working it out…', bt_period: 'Days',
  bt_saves: '{v} cheaper', bt_costs: '{v} more expensive', bt_same: 'No difference', bt_over: 'over {n} measured days ({a} – {b})', bt_year: 'About {v} per year (between {a} and {b}).', bt_year_m: 'About {v} more per year (between {a} and {b}).',
  bt_year_s: 'This is not a whole year: summer and winter differ, so take the figure per year as a rough guess.', bt_r_meas: 'Measured: what you really paid', bt_r_base: 'Calculated: as it is now', bt_r_alt: 'Calculated: the choice above',
  bt_assume: 'What this counts with', bt_a1: 'Both calculated lines use the same method, so the difference between them is fair. The measured line only shows how close the method is.', bt_a2: 'The calculated battery knows the prices, the sun and the use beforehand. In real life it does somewhat worse.', bt_a3: 'The car and the devices ran when they really ran. With other prices HomeEMS would have moved them, so a contract with prices per hour can do better than this.', bt_a4: 'It counts per hour, and only days that were measured whole.',
  bt_e_few: 'Too few whole days measured: {n} of the {m} needed.', bt_e_hourly: 'HomeEMS only knows hourly prices with a contract that has them, so this comparison is not possible.', bt_e_size: 'Fill in a capacity and a power above zero.', bt_e_price: 'Fill in the price first.', bt_e_busy: 'Another one is still being worked out.', bt_e_other: 'It did not work: {e}',
  sm_title: 'Smart functions', sm_none: 'No smart functions are on. Turn them on in the settings.', sm_set: 'Settings', sm_peak: 'Monthly peak', sm_peak_v: '{v} · limit now {l}', sm_peak_no: 'below {l}', sm_peak_help: 'The battery now takes {v} off the peak.', sm_peak_up: 'Raised for a car that otherwise is not charged in time.', sm_peak_q: 'This quarter so far {v}.',
  sm_reserve: 'Evening reserve', sm_res_v: '{v} on top', sm_res_fixed: 'Fixed margin.', sm_res_wait: 'Still learning: the fixed margin counts until then.', sm_res_parts: 'Night {a} · morning {b} · afternoon {c} · evening {d}.', sm_res_one: 'Learned from how far your use was above the forecast.',
  sm_wx: 'Weather', sm_wx_used: 'In use: the forecast is {v} better with it.', sm_wx_not: 'Learned, but the forecast does not improve with it. So it is not used.', sm_wx_wait: 'Learning: {n} of {m} days.', sm_wx_err: 'The temperature cannot be read: {e}', sm_wx_heat: '{v} kWh a day more per degree colder than {t}.', sm_wx_cool: '{v} kWh a day more per degree warmer.', sm_wx_out: '{t} outside',
  sm_co2: 'CO₂', sm_co2_now: '{v} g/kWh now', sm_co2_plan: 'Planned use: {a} g/kWh. Without planning about {b} g/kWh.', sm_co2_wait: 'Learning the daily pattern: until then only the price counts.',
  sm_th: '{n}: thermal behaviour', sm_th_ready: 'Warms up {a}° an hour, cools down {b}° an hour.', sm_th_ready_c: 'Cools {a}° an hour, warms up {b}° an hour.', sm_th_wait: 'Learning: {a} of {n} times off and {b} of {n} times on seen.', sm_learned: 'learned', sm_learning: 'learning',
  sm_standby: 'Standby use', sm_sb_v: '{v} at night', sm_sb_ok: 'No rise found.', sm_sb_up: 'Since {t} about {v} more than before.', sm_sb_wait: 'Measuring: {n} nights so far, about 17 are needed.', sm_dev_up: '{n}: {a} kWh per day of use, {b} kWh before.',
  mt_none: 'There is nothing to measure or test for this device.', mt_link: 'Measure and test', temp_exp: 'expected {a} – {b}',
});
Object.assign(I18N.nl, {
  r_guard_refill: 'Bijna leeg na het helpen van de netaansluiting: laadt in de rustige momenten bij, klaar voor de volgende piek.', nb_leg_fail: '{n} haalde de {t} niet', nb_leg_fail_b: 'Het water werd niet lang genoeg heet genoeg tegen legionella. Laatste keer wel: {t}. HomeEMS probeert het morgen opnieuw. Kijk naar de bovengrens van de boiler en of hij zo heet kan worden.', nb_leg_late: '{n} moet nodig heet gestookt worden ({t})', nb_leg_late_b: 'Het water is niet op tijd heet genoeg geweest tegen legionella. Laatste keer: {t}. Kijk of HomeEMS de boiler aanstuurt.',
  nb_tag: '{c}: laadpas nodig', nb_tag_b: 'De auto is aangesloten, maar de laadpaal wacht op een laadpas. Houd de pas ervoor, anders laadt hij niet.',
  r_peak_guard: 'Houdt dit kwartier onder de piek van de maand: levert even aan het huis.', c_hard_limit: 'De harde laadgrens is bereikt: laadt niet verder.', hard_l: 'Harde grens',
  nb_peak: 'Nieuwe maandpiek: {v}', nb_peak_b: 'Het hoogste kwartier van deze maand was {b}, om {t} werd het {v}.', nb_peak_c: 'Dat kost ongeveer {c} per maand extra.',
  nb_standby: 'Sluipverbruik is gestegen', nb_standby_b: '\'s Nachts gebruikt je huis nu ongeveer {w}, eerder {b}. Dat is zo\'n {y} per jaar. Staat er iets aan dat uit kan?',
  nb_device: '{n} gebruikt meer dan normaal', nb_device_b: 'De laatste dagen {a} kWh per dag dat het draait, eerder {b} kWh.',
  nb_week: 'Je energieweek {a} – {b}', nb_week_b: '{k} kWh gebruikt, {p}, {s} bespaard.', nb_paid: '{v} betaald', nb_got: '{v} ontvangen', nb_week_n: 'Opvallend: {n} {a} kWh, een week eerder {b} kWh.',
  tip_standby: 'Tip: zoek uit wat er \'s nachts {w} extra gebruikt, dat kost {g} per week.', tip_dear_hours: 'Tip: {k} kWh kwam in de duurste uren van het net. De helft verschuiven scheelt {g} per week.',
  tip_use_sun: 'Tip: {k} kWh zon ging naar het net. Meer zelf gebruiken scheelt tot {g} per week.', tip_efficiency: 'Tip: de accu haalt een ander rendement dan de planning gebruikt. Bijwerken scheelt tot {g} per week.',
  skip_b: 'Deze afspraak overslaan', skip_undo: 'Weer meetellen', skip_l: 'Afspraak overgeslagen',
  wy_title: 'Waarom doet hij dit?', wy_sub: 'Elke beslissing met de reden, de nieuwste bovenaan', wy_all: 'Alles', wy_none: 'Van deze dag zijn geen beslissingen bewaard.', wy_since: 'sinds {t}', wy_more: 'Toon alles ({n})',
  wy_away: 'Geen auto aangesloten.', wy_free: 'De zonnepanelen mogen alles leveren.', wy_limited: 'De zonnepanelen zijn beperkt: terugleveren kost nu geld.', wy_setp: 'ingesteld op {v}', wy_price: 'prijs {v}', wy_export: 'terugleverprijs {v}', wy_soc: 'lading {v}', wy_goal: 'doel {v}', wy_next: 'laadt vanaf {t}', wy_start: 'start om {t}',
  wy_ap_idle: 'Niets gepland.', wy_ap_waiting: 'Wacht op de geplande start.', wy_ap_starting: 'Wordt gestart: dit is het goedkoopste moment.', wy_ap_running: 'Draait.', wy_ap_done: 'Klaar.', wy_ap_uncertain: 'Gestart, maar of hij draait is niet te zien.', wy_ap_failed: 'Starten lukte niet.', wy_ap_cancelled: 'De geplande beurt is geannuleerd.', wy_ap_expired: 'De geplande start ging voorbij zonder beurt.',
  bt_title: 'Terugrekenen: wat als?', bt_sub: 'Je eigen gemeten dagen, opnieuw uitgerekend met een ander contract of een andere accu', bt_contract: 'Contract', bt_c_current: 'Zoals het was', bt_c_fixed: 'Vaste prijs', bt_c_day_night: 'Dal- en normaaltarief', bt_c_dynamic: 'Prijs per uur',
  bt_battery: 'Accu', bt_b_current: 'Zoals nu', bt_b_none: 'Geen accu', bt_b_custom: 'Andere maat', bt_price: 'Prijs per kWh', bt_high: 'Normaaltarief', bt_low: 'Daltarief', bt_from: 'Dal vanaf', bt_to: 'tot', bt_weekend: 'Hele weekend daltarief', bt_export: 'Vergoeding teruglevering', bt_export_ph: 'zoals nu', bt_net: 'Salderen', bt_net_same: 'Zoals nu', bt_yes: 'Ja', bt_no: 'Nee',
  bt_add: 'Opslag per kWh', bt_fixed: 'Verschil in vaste kosten per jaar', bt_kwh: 'Capaciteit', bt_w: 'Vermogen', bt_trade: 'Verkopen uit de accu', bt_go: 'Reken uit', bt_busy: 'Aan het rekenen…', bt_period: 'Dagen',
  bt_saves: '{v} goedkoper', bt_costs: '{v} duurder', bt_same: 'Geen verschil', bt_over: 'over {n} gemeten dagen ({a} – {b})', bt_year: 'Ongeveer {v} per jaar (tussen {a} en {b}).', bt_year_m: 'Ongeveer {v} per jaar meer (tussen {a} en {b}).',
  bt_year_s: 'Dit is nog geen heel jaar: zomer en winter verschillen, dus zie het bedrag per jaar als een grove schatting.', bt_r_meas: 'Gemeten: wat je echt betaalde', bt_r_base: 'Berekend: zoals het nu is', bt_r_alt: 'Berekend: de keuze hierboven',
  bt_assume: 'Waar dit mee rekent', bt_a1: 'De twee berekende regels gebruiken dezelfde methode, dus het verschil daartussen is eerlijk. De gemeten regel laat alleen zien hoe dicht de methode erbij zit.', bt_a2: 'De berekende accu kent de prijzen, de zon en het verbruik vooraf. In het echt doet hij het iets minder goed.', bt_a3: 'De auto en de apparaten draaiden wanneer ze echt draaiden. Bij andere prijzen had HomeEMS ze verschoven, dus een contract met prijzen per uur kan het beter doen dan hier staat.', bt_a4: 'Er wordt per uur gerekend, en alleen met dagen die helemaal gemeten zijn.',
  bt_e_few: 'Te weinig hele dagen gemeten: {n} van de {m} die nodig zijn.', bt_e_hourly: 'HomeEMS kent uurprijzen alleen bij een contract dat ze heeft, dus deze vergelijking kan niet.', bt_e_size: 'Vul een capaciteit en een vermogen boven nul in.', bt_e_price: 'Vul eerst de prijs in.', bt_e_busy: 'Er loopt nog een andere berekening.', bt_e_other: 'Het lukte niet: {e}',
  sm_title: 'Slimme functies', sm_none: 'Er staan geen slimme functies aan. Zet ze aan bij de instellingen.', sm_set: 'Instellingen', sm_peak: 'Maandpiek', sm_peak_v: '{v} · grens nu {l}', sm_peak_no: 'onder {l}', sm_peak_help: 'De accu haalt nu {v} van de piek af.', sm_peak_up: 'Verhoogd voor een auto die anders niet op tijd vol is.', sm_peak_q: 'Dit kwartier tot nu toe {v}.',
  sm_reserve: 'Avondreserve', sm_res_v: '{v} extra', sm_res_fixed: 'Vaste marge.', sm_res_wait: 'Nog aan het leren: tot dan geldt de vaste marge.', sm_res_parts: 'Nacht {a} · ochtend {b} · middag {c} · avond {d}.', sm_res_one: 'Geleerd van hoe ver je verbruik boven de voorspelling lag.',
  sm_wx: 'Weer', sm_wx_used: 'In gebruik: de voorspelling is er {v} beter door.', sm_wx_not: 'Geleerd, maar de voorspelling wordt er niet beter van. Daarom telt het niet mee.', sm_wx_wait: 'Aan het leren: {n} van {m} dagen.', sm_wx_err: 'De temperatuur is niet te lezen: {e}', sm_wx_heat: '{v} kWh per dag meer per graad kouder dan {t}.', sm_wx_cool: '{v} kWh per dag meer per graad warmer.', sm_wx_out: 'buiten {t}',
  sm_co2: 'CO₂', sm_co2_now: 'nu {v} g/kWh', sm_co2_plan: 'Gepland verbruik: {a} g/kWh. Zonder plannen ongeveer {b} g/kWh.', sm_co2_wait: 'Leert het dagpatroon: tot dan telt alleen de prijs.',
  sm_th: '{n}: warmtegedrag', sm_th_ready: 'Warmt {a}° per uur op, koelt {b}° per uur af.', sm_th_ready_c: 'Koelt {a}° per uur, warmt {b}° per uur op.', sm_th_wait: 'Aan het leren: {a} van {n} keer uit en {b} van {n} keer aan gezien.', sm_learned: 'geleerd', sm_learning: 'leert',
  sm_standby: 'Sluipverbruik', sm_sb_v: '\'s nachts {v}', sm_sb_ok: 'Geen stijging gevonden.', sm_sb_up: 'Sinds {t} ongeveer {v} meer dan daarvoor.', sm_sb_wait: 'Aan het meten: {n} nachten tot nu toe, er zijn er ongeveer 17 nodig.', sm_dev_up: '{n}: {a} kWh per dag dat het draait, eerder {b} kWh.',
  mt_none: 'Bij dit apparaat valt niets te meten of te testen.', mt_link: 'Meten en testen', temp_exp: 'verwacht {a} – {b}',
});
const navTo = (el, detail) => el.dispatchEvent(new CustomEvent('homeems-nav', { detail, bubbles: true, composed: true }));
const ymdText = (s, f) => new Intl.DateTimeFormat(f.lang, { day: 'numeric', month: 'short', timeZone: 'UTC' }).format(new Date(s + 'T12:00:00Z'));
const weekText = (x, f) => {
  const day = s => ymdText(s, f), a = x.advice;
  return [f.s('nb_week', { a: day(x.first), b: day(x.last) }), [f.s('nb_week_b', { k: f._n0.format(x.use), p: f.s(x.net >= 0 ? 'nb_paid' : 'nb_got', { v: f.money(Math.abs(x.net)) }), s: f.money(x.saved) }),
    x.note ? f.s('nb_week_n', { n: x.note.name, a: f.n1(x.note.kwh), b: f.n1(x.note.before) }) : '',
    a ? f.s('tip_' + a.key, { g: f.money(a.gain), k: f.n1(a.kwh), w: f.watt(a.w) }) : ''].filter(Boolean).join(' ')];
};

// one decision as a sentence: what the device does and why
function whyText(x, f, d) {
  const r = x.reason, kind = ((d.loads || []).find(l => l.id === x.dev) || {}).kind;
  if (x.kind === 'battery') return f.has('r_' + r) ? f.s('r_' + r) : f.s('a_' + x.act);
  if (x.kind === 'charger') return x.act === 'away' ? f.s('wy_away') : f.has('c_' + r) ? f.s('c_' + r) : f.s('wy_all');
  if (x.kind === 'solar') return f.s(x.act === 'limited' ? 'wy_limited' : 'wy_free');
  if (x.kind === 'appliance') return f.has('wy_ap_' + x.act) ? f.s('wy_ap_' + x.act) : x.act;
  if (r && f.has('lr_' + r)) return f.s('lr_' + r);
  if (x.act === 'legionella') return f.s('lg_row');
  const lv = { on: 'l_on', surplus: 'l_surplus', free: 'l_free', off: 'l_off' }[x.act];
  return f.s(lv || (f.has(`l_${kind}_${x.act}`) ? `l_${kind}_${x.act}` : 'l_heating_normal'));
}
function whyFacts(x, f) {
  const v = x.v || {}, out = v.shadow ? [f.s('shadow')] : []; // only worked out, not carried out
  if (x.kind === 'battery' && Math.abs(v.w || 0) >= 20) out.push(f.watt(Math.abs(v.w)));
  if (x.kind === 'charger' && v.a > 0) out.push(`${f.n1(v.a)} A`);
  if (x.kind === 'solar') { if (v.export != null) out.push(f.s('wy_export', { v: f.price(v.export) })); } // the panels are limited on what exporting pays
  else if (v.price != null) out.push(f.s('wy_price', { v: f.price(v.price) }));
  if (v.soc != null) out.push(f.s('wy_soc', { v: f.pct(v.soc) }));
  if (x.kind === 'charger' && x.act !== 'away') { if (v.goal != null) out.push(f.s('wy_goal', { v: f.pct(v.goal) })); if (x.act === 'wait' && v.next) out.push(f.s('wy_next', { t: f.when(v.next * 1000, x.t) })); }
  if (x.kind === 'appliance' && v.start && x.act === 'waiting') out.push(f.s('wy_start', { t: f.when(v.start * 1000, x.t) }));
  if (x.kind === 'load' && v.target != null) out.push(f.s('wy_setp', { v: f.temp(v.target) }));
  return out;
}
const WHY_CSS = `
  .wf{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0 4px}
  .wf button{border:none;background:rgba(127,127,127,.12);color:var(--primary-text-color);font:inherit;font-size:.84em;padding:5px 12px;border-radius:999px;cursor:pointer}
  .wf button.on{background:var(--primary-color);color:var(--text-primary-color,#fff)}
  .wl{list-style:none;margin:6px 0 0;padding:0} .wl li{display:grid;grid-template-columns:52px 14px minmax(0,1fr);gap:0 10px;padding:0 0 14px;position:relative}
  .wl .t{font-variant-numeric:tabular-nums;font-size:.9em;color:var(--secondary-text-color);text-align:right;line-height:1.5}
  .wl .p{position:relative} .wl .p i{position:absolute;left:2px;top:6px;width:10px;height:10px;border-radius:50%;background:var(--c)}
  .wl li:not(:last-child) .p::after{content:"";position:absolute;left:6px;top:20px;bottom:-18px;width:2px;background:var(--divider-color,rgba(127,127,127,.25))}
  .wl b{font-weight:600;font-size:.92em} .wl p{margin:1px 0 0;line-height:1.4} .wl small{display:block;color:var(--secondary-text-color);font-size:.84em;margin-top:2px}
`;
class HomeEMSWhyCard extends HomeEMSSingleCard {
  get slow() { return true; }
  static getConfigForm() { return withCommon({ schema: [{ name: 'title', selector: { text: {} } }] }); }
  get css() { return super.css + ENERGY_CSS + WHY_CSS; }
  extraKey() { return `${this._day || ''}|${this._dev || ''}|${this._all ? 1 : 0}|${this._log ? this._log.t : 0}`; }
  _load(d, f, day) {
    const min = Math.floor(d.now / 60000);
    if (!this._hass || this._asked === day + min) return;
    this._asked = day + min;
    const today = f.midnight(d.now), start = day === 'today' ? today : f.midnight(today - 3600000), end = day === 'today' ? d.now + 60000 : today;
    this._hass.callWS({ type: 'homeems/decisions', start, end, ...(this.entryId ? { entry_id: this.entryId } : {}) })
      .then(r => { if ((this._day || 'today') === day) { this._log = { ...r, day, t: Date.now() }; this.rerender(); } })
      .catch(() => { if ((this._day || 'today') === day && !(this._log && this._log.day === day)) { this._log = { items: null, failed: true, day, t: Date.now() }; this.rerender(); } });
  }
  body(d, f) {
    if (!(d.extras || {}).decisions) { this.style.display = 'none'; return ''; }
    this.style.display = '';
    const day = this._day || 'today', log = this._log && this._log.day === day ? this._log.items : null, p = this.pal;
    this._load(d, f, day);
    const head = `<div class="eh"><div><div class="title">${esc(this._config.title || f.s('wy_title'))}</div><div class="sub s">${esc(f.s('wy_sub'))}</div></div><div class="pills">${['today', 'yesterday'].map(k => `<button data-day="${k}" class="${k === day ? 'on' : ''}">${esc(f.s('rv_' + k))}</button>`).join('')}</div></div>`;
    if (!log) return `${head}<div class="empty" data-hold>${this._log && this._log.failed && this._log.day === day ? esc(f.s('rp_error')) : '…'}</div>`;
    const name = x => x.kind === 'solar' ? f.s('adv_solar') : x.name || f.s('adv_' + (x.kind === 'load' ? 'load' : x.kind)), devs = [...new Map(log.map(x => [x.dev, name(x)])).entries()];
    const dev = devs.some(([k]) => k === this._dev) ? this._dev : null, items = log.filter(x => !dev || x.dev === dev), some = this._all ? items : items.slice(0, 14);
    const color = { battery: p.battery, charger: '#0a84ff', solar: p.solar, load: '#bf5af2', appliance: '#64d2ff' }, from = f.midnight(day === 'today' ? d.now : f.midnight(d.now) - 3600000);
    return `${head}${devs.length > 1 ? `<div class="wf">${[[null, f.s('wy_all')], ...devs].map(([k, n]) => `<button data-dev="${esc(k || '')}" class="${k === dev ? 'on' : ''}" aria-pressed="${k === dev}">${esc(n)}</button>`).join('')}</div>` : ''}
      ${some.length ? `<ol class="wl">${some.map(x => `<li style="--c:${color[x.kind] || '#8e8e93'}"><span class="t">${esc(f.time(Math.max(x.t, from)))}</span><span class="p"><i></i></span><div><b>${esc(name(x))}</b><p>${esc(whyText(x, f, d))}</p><small>${esc([...(x.t < from ? [f.s('wy_since', { t: f.when(x.t, d.now) })] : []), ...whyFacts(x, f)].join(' · '))}</small></div></li>`).join('')}</ol>` : `<div class="empty">${esc(f.s('wy_none'))}</div>`}
      ${items.length > some.length ? `<div class="btns"><button class="btn" id="wyall">${esc(f.s('wy_more', { n: items.length }))}</button></div>` : ''}`;
  }
  afterRender(d, f) {
    super.afterRender(d, f);
    const $ = s => this.shadowRoot.querySelectorAll(s);
    $('[data-day]').forEach(b => b.addEventListener('click', () => { this._day = b.dataset.day; this._all = false; this.rerender(); }));
    $('[data-dev]').forEach(b => b.addEventListener('click', () => { this._dev = b.dataset.dev || null; this._all = false; this.rerender(); }));
    $('#wyall').forEach(b => b.addEventListener('click', () => { this._all = true; this.rerender(); }));
  }
  getCardSize() { return 6; }
}

const BACK_CSS = `
  .bf{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:12px 0 4px}
  .bf label{display:flex;flex-direction:column;gap:5px;font-size:.86em;color:var(--secondary-text-color)}
  .bf input,.bf select{font:inherit;font-size:1.12em;color:var(--primary-text-color);background:rgba(127,127,127,.12);border:1px solid transparent;border-radius:10px;padding:8px 10px;min-width:0;width:100%;box-sizing:border-box}
  .bf select option{color:#111;background:#fff}
  .bf input:focus,.bf select:focus{outline:none;border-color:var(--primary-color)}
  .bf .ck{flex-direction:row;align-items:center;gap:9px;align-self:end;padding:8px 0} .bf .ck input{width:18px;height:18px;flex:none}
  .bh{margin:16px 0 4px} .bh b{display:block;font-size:1.9em;font-weight:700;letter-spacing:-.02em} .bh span{color:var(--secondary-text-color);font-size:.9em}
  .bh.good b{color:var(--success-color,#30d158)} .bh.bad b{color:var(--warning-color,#ff9f0a)}
  .br{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 14px;margin:12px 0;align-items:center} .br span{font-variant-numeric:tabular-nums;text-align:right}
  .br .m{grid-column:1/-1;height:7px;border-radius:4px;background:rgba(127,127,127,.18);overflow:hidden;margin-bottom:6px} .br .m i{display:block;height:100%;border-radius:4px}
  .ba{margin:4px 0 0;padding-left:18px;color:var(--secondary-text-color);font-size:.88em;line-height:1.45} .ba li{margin-bottom:5px}
`;
const BACK_PRICES = { fixed: ['price'], day_night: ['price', 'low'] }; // what a contract cannot do without
const isNumber = v => v !== '' && v != null && Number.isFinite(Number(v));
class HomeEMSBacktestCard extends HomeEMSSingleCard {
  get slow() { return true; }
  static getConfigForm() { return withCommon({ schema: [{ name: 'title', selector: { text: {} } }] }); }
  get css() { return super.css + ENERGY_CSS + BACK_CSS; }
  extraKey() { return JSON.stringify([this._ask || 0, this._res ? this._res.t : 0, !!this._run]); }
  body(d, f) {
    const x = d.extras || {}, bat = d.battery;
    if (!x.lookback) { this.style.display = 'none'; return ''; }
    this.style.display = '';
    const day = (d.slots || []).slice(0, 96), mean = day.length ? day.reduce((a, s) => a + s.ip, 0) / day.length : 0.25;
    const a = this._ask = this._ask || { contract: 'fixed', battery: 'current', price: +mean.toFixed(3), low: +(mean * 0.9).toFixed(3), low_start: '23:00', low_end: '07:00', weekend_low: true, export: '', net_metering: '', add: 0, fixed_year: 0,
      capacity_kwh: Math.round(((bat && bat.capacity_kwh) || 5) * 2), power_w: Math.round((bat && bat.max_charge_w) || 2500), days: 365, trading: !!(bat && bat.trading) };
    const sel = (k, label, opts) => `<label>${esc(label)}<select data-k="${k}">${opts.map(([v, l]) => `<option value="${v}"${String(a[k]) === String(v) ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select></label>`;
    const num = (k, label, step, ph) => `<label>${esc(label)}<input type="number" inputmode="decimal" data-k="${k}" step="${step}" value="${esc(a[k])}"${ph ? ` placeholder="${esc(ph)}"` : ''}></label>`;
    const chk = (k, label) => `<label class="ck"><input type="checkbox" data-k="${k}"${a[k] ? ' checked' : ''}>${esc(label)}</label>`;
    const c = a.contract, cont = c === 'current' ? '' : [c === 'fixed' ? num('price', `${f.s('bt_price')} (${f.cur})`, 0.001) : '',
      c === 'day_night' ? num('price', `${f.s('bt_high')} (${f.cur})`, 0.001) + num('low', `${f.s('bt_low')} (${f.cur})`, 0.001) + `<label>${esc(f.s('bt_from'))}<input type="time" data-k="low_start" value="${esc(a.low_start)}"></label><label>${esc(f.s('bt_to'))}<input type="time" data-k="low_end" value="${esc(a.low_end)}"></label>` + chk('weekend_low', f.s('bt_weekend')) : '',
      c === 'dynamic' ? num('add', `${f.s('bt_add')} (${f.cur})`, 0.001) : '',
      num('export', `${f.s('bt_export')} (${f.cur}/kWh)`, 0.001, f.s('bt_export_ph')), sel('net_metering', f.s('bt_net'), [['', f.s('bt_net_same')], ['1', f.s('bt_yes')], ['0', f.s('bt_no')]]), num('fixed_year', `${f.s('bt_fixed')} (${f.cur})`, 1)].join('');
    const contracts = ['current', 'fixed', 'day_night', ...(x.dynamic ? ['dynamic'] : [])];
    const form = `<div class="bf">${sel('contract', f.s('bt_contract'), contracts.map(k => [k, f.s('bt_c_' + k)]))}${sel('battery', f.s('bt_battery'), ['current', ...(bat ? ['none'] : []), 'custom'].map(k => [k, k === 'current' && !bat ? f.s('bt_b_none') : f.s('bt_b_' + k)]))}${num('days', f.s('bt_period'), 1)}</div>
      ${cont ? `<div class="bf">${cont}</div>` : ''}${a.battery === 'custom' ? `<div class="bf">${num('capacity_kwh', f.s('bt_kwh') + ' (kWh)', 0.5)}${num('power_w', f.s('bt_w') + ' (W)', 100)}${chk('trading', f.s('bt_trade'))}</div>` : ''}
      <div class="btns"><button class="btn pri" id="btgo"${this._run ? ' disabled' : ''}>${esc(f.s(this._run ? 'bt_busy' : 'bt_go'))}</button></div>`;
    return `<div class="eh"><div><div class="title">${esc(this._config.title || f.s('bt_title'))}</div><div class="sub s">${esc(f.s('bt_sub'))}</div></div></div>${form}<div id="btres">${this._result(f)}</div>`;
  }
  _result(f) {
    const r = this._res;
    if (!r) return '';
    if (r.error) {
      const t = { too_few_days: ['bt_e_few', { n: r.days, m: r.need }], no_hourly_prices: ['bt_e_hourly'], battery_size: ['bt_e_size'], price_missing: ['bt_e_price'], busy: ['bt_e_busy'] }[r.error] || ['bt_e_other', { e: r.error }];
      return `<div class="why" role="status">ⓘ ${esc(f.s(...t))}</div>`;
    }
    const s = r.saves, near = Math.abs(s) < 0.5, day = x => new Intl.DateTimeFormat(f.lang, { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }).format(new Date(x + 'T12:00:00Z'));
    const alt = r.alt.cost + (r.alt.fixed || 0), money0 = v => new Intl.NumberFormat(f.lang, { style: 'currency', currency: f.cur, maximumFractionDigits: 0 }).format(v), lines = [...(r.measured != null ? [['bt_r_meas', r.measured, 'rgba(127,127,127,.6)']] : []), ['bt_r_base', r.base.cost, '#64d2ff'], ['bt_r_alt', alt, 'var(--primary-color)']];
    const top = Math.max(0.01, ...lines.map(l => Math.abs(l[1]))), up = r.year >= 0;
    return `<div class="bh ${near ? '' : s > 0 ? 'good' : 'bad'}" role="status"><b>${esc(near ? f.s('bt_same') : f.s(s > 0 ? 'bt_saves' : 'bt_costs', { v: f.money(Math.abs(s)) }))}</b><span>${esc(f.s('bt_over', { n: r.days, a: day(r.first), b: day(r.last) }))}</span></div>
      <div>${esc(f.s(up ? 'bt_year' : 'bt_year_m', up ? { v: money0(r.year), a: money0(r.year_low), b: money0(r.year_high) } : { v: money0(-r.year), a: money0(-r.year_high), b: money0(-r.year_low) }))}</div>${r.seasons ? '' : `<div class="why">${esc(f.s('bt_year_s'))}</div>`}
      <div class="br">${lines.map(([k, v, c]) => `<div>${esc(f.s(k))}</div><span>${esc(f.money(v))}</span><div class="m"><i style="width:${(Math.abs(v) / top * 100).toFixed(1)}%;background:${c}"></i></div>`).join('')}</div>
      ${this._fold('bt-as', f.s('bt_assume'), `<ul class="ba">${[1, 2, 3, 4].map(i => `<li>${esc(f.s('bt_a' + i))}</li>`).join('')}</ul>`)}`;
  }
  afterRender(d, f) {
    super.afterRender(d, f);
    this.shadowRoot.querySelectorAll('[data-k]').forEach(i => i.addEventListener('change', () => {
      this._ask = { ...this._ask, [i.dataset.k]: i.type === 'checkbox' ? i.checked : i.value };
      this._res = null; // the answer was to another question: gone at once, whatever field has the focus (it is below
      const old = this.shadowRoot.getElementById('btres'); // the button, so a click on that still lands)
      if (old) old.remove();
      if (i.tagName === 'SELECT') { i.blur(); this.rerender(); } // other fields; a card with a focused field is not drawn
    }));
    const go = this.shadowRoot.getElementById('btgo');
    if (go) go.addEventListener('click', () => this._go());
  }
  // only the questions the choice asks; an empty one is left out (as now)
  _msg() {
    const a = this._ask, out = { type: 'homeems/backtest', contract: a.contract, battery: a.battery }, n = k => { if (isNumber(a[k])) out[k] = Number(a[k]); };
    if (Number(a.days) >= 3) out.days = Math.min(800, Math.round(Number(a.days)));
    if (a.contract !== 'current') { [...(BACK_PRICES[a.contract] || ['add']), 'export', 'fixed_year'].forEach(n); if (a.net_metering !== '') out.net_metering = a.net_metering === '1'; }
    if (a.contract === 'day_night') Object.assign(out, { low_start: a.low_start, low_end: a.low_end, weekend_low: !!a.weekend_low });
    if (a.battery === 'custom') { n('capacity_kwh'); n('power_w'); out.trading = !!a.trading; }
    if (this.entryId) out.entry_id = this.entryId;
    return out;
  }
  async _go() {
    if (this._run) return;
    const ask = this._ask;
    if ((BACK_PRICES[ask.contract] || []).some(k => k in ask && !isNumber(ask[k]))) { // emptied, or not a number: never as a price of zero
      this._res = { error: 'price_missing', t: Date.now() };
      return this.rerender();
    }
    this._run = true; this.rerender();
    let res;
    try { res = { ...await this._hass.callWS(this._msg()), t: Date.now() }; } catch (e) { res = { error: (e && (e.code || e.message)) || '?', t: Date.now() }; }
    if (ask === this._ask) this._res = res; // else the question changed meanwhile
    this._run = false; this.rerender();
  }
  getCardSize() { return 7; }
}

const SMART_CSS = `
  .sm{display:flex;flex-direction:column} .smi{padding:12px 0;border-top:1px solid var(--divider-color,rgba(127,127,127,.2))} .smi:first-child{border-top:none;padding-top:6px}
  .smh{display:flex;justify-content:space-between;gap:12px;align-items:baseline} .smh b{font-weight:600} .smh span{font-variant-numeric:tabular-nums;color:var(--primary-text-color);text-align:right}
  .smi p{margin:3px 0 0;font-size:.9em;color:var(--secondary-text-color);line-height:1.45} .smi p.w{color:var(--warning-color,#ff9f0a)}
  .smb{display:flex;align-items:flex-end;gap:3px;height:42px;margin-top:9px} .smb i{flex:1;max-width:26px;border-radius:3px 3px 0 0;background:rgba(127,127,127,.35);min-height:2px} .smb i.hi{background:var(--primary-color)}
`;
class HomeEMSSmartCard extends HomeEMSSingleCard {
  get slow() { return true; }
  static getConfigForm() { return withCommon({ schema: [{ name: 'title', selector: { text: {} } }] }); }
  get css() { return super.css + SMART_CSS; }
  body(d, f) {
    const x = d.extras || {}, out = [], t2 = v => f._n1.format(Math.abs(v)), one = (k, v, lines, extra = '') => out.push(`<div class="smi"><div class="smh"><b>${esc(k)}</b><span>${esc(v)}</span></div>${lines.filter(Boolean).map(l => `<p${l.warn ? ' class="w"' : ''}>${esc(l.warn || l)}</p>`).join('')}${extra}</div>`);
    const bars = (list, hi) => { const m = Math.max(1, ...list.map(b => b.v)); return `<div class="smb" aria-hidden="true">${list.map(b => `<i class="${hi(b) ? 'hi' : ''}" style="height:${Math.max(4, b.v / m * 100).toFixed(0)}%" title="${esc(b.t)}"></i>`).join('')}</div>`; };
    const r = x.reserve, q = x.peak, w = x.weather, c = x.co2, s = x.watch, pc = v => `${v > 0 ? '+' : ''}${f._n0.format(v)}%`;
    if (r) { const learned = r.mode !== 'fixed' && r.learned; one(f.s('sm_reserve'), f.s('sm_res_v', { v: pc(r.pct) }), [r.mode === 'fixed' ? f.s('sm_res_fixed') : !learned ? f.s('sm_res_wait') : r.parts ? f.s('sm_res_parts', { a: pc(r.parts[0]), b: pc(r.parts[1]), c: pc(r.parts[2]), d: pc(r.parts[3]) }) : f.s('sm_res_one')]); }
    if (q) one(f.s('sm_peak'), q.peak_w > q.floor_w ? f.s('sm_peak_v', { v: f.kw(q.peak_w), l: f.kw(q.limit_w) }) : f.s('sm_peak_no', { l: f.kw(q.limit_w) }), [f.s('sm_peak_q', { v: f.kw(q.quarter_w) }) + (q.helping_w ? ' ' + f.s('sm_peak_help', { v: f.watt(q.helping_w) }) : ''), q.raised && f.s('sm_peak_up')],
      q.months.length > 1 ? bars(q.months.map(m => ({ v: m.w, t: `${m.m}: ${f.kw(m.w)}` })), b => b.t.startsWith(q.months[q.months.length - 1].m)) : '');
    if (c) one(f.s('sm_co2'), c.now_g != null ? f.s('sm_co2_now', { v: f._n0.format(c.now_g) }) : '—', [!['none', 'learning'].includes(c.source || 'none') ? c.plan_g != null && c.mean_g != null && f.s('sm_co2_plan', { a: f._n0.format(c.plan_g), b: f._n0.format(c.mean_g) }) : f.s('sm_co2_wait')]);
    // learned in °C
    const fahr = f.tu === '°F', deg = v => f.temp(fahr ? v * 1.8 + 32 : v), perDeg = v => f.n1(fahr ? v / 1.8 : v);
    if (w) one(f.s('sm_wx'), w.outdoor != null ? f.s('sm_wx_out', { t: deg(w.outdoor) }) : '—', [w.error && { warn: f.s('sm_wx_err', { e: w.error }) },
      w.used ? f.s('sm_wx_used', { v: f.pct((w.gain || 0) * 100) }) : w.need_days && (w.days || 0) < w.need_days ? f.s('sm_wx_wait', { n: w.days || 0, m: w.need_days }) : w.days ? f.s('sm_wx_not') : '',
      w.used && w.heat_kwh_per_k > 0.05 && f.s('sm_wx_heat', { v: perDeg(w.heat_kwh_per_k), t: deg(w.heat_base) }), w.used && w.cool_kwh_per_k > 0.05 && f.s('sm_wx_cool', { v: perDeg(w.cool_kwh_per_k) })]);
    for (const l of d.loads || []) {
      const m = (x.models || {})[l.id];
      if (m) one(f.s('sm_th', { n: l.name }), f.s(m.ready ? 'sm_learned' : 'sm_learning'), [m.ready ? f.s(l.kind === 'cooling' ? 'sm_th_ready_c' : 'sm_th_ready', { a: t2(m.rate), b: t2(m.drift) }) : f.s('sm_th_wait', { a: m.off_seen, b: m.on_seen, n: m.need }),
        l.temps && l.temps.length ? f.s('temp_exp', { a: f.temp(Math.min(...l.temps.map(t => t[1]))), b: f.temp(Math.max(...l.temps.map(t => t[1]))) }) : '']);
    }
    if (s) { const last = s.nights[s.nights.length - 1], up = s.standby, from = up && up.since;
      one(f.s('sm_standby'), last ? f.s('sm_sb_v', { v: f.watt(last[1]) }) : '—', [up ? { warn: f.s('sm_sb_up', { t: ymdText(from, f), v: f.watt(up.more_w) }) } : s.nights.length < 17 ? f.s('sm_sb_wait', { n: s.nights.length }) : f.s('sm_sb_ok'), ...(s.devices || []).map(v => ({ warn: f.s('sm_dev_up', { n: v.name, a: f.n1(v.kwh), b: f.n1(v.before) }) }))],
        s.nights.length > 2 ? bars(s.nights.map(([k, v]) => ({ v, t: `${k}: ${f.watt(v)}`, k })), b => !!from && b.k >= from) : ''); }
    const admin = this._inPanel && this._hass.user && this._hass.user.is_admin;
    return `${this._head(this._config.title || f.s('sm_title'), admin ? `<button class="btn" id="smset">${esc(f.s('sm_set'))} ›</button>` : '')}<div class="sm">${out.join('') || `<p class="s">${esc(f.s('sm_none'))}</p>`}</div>`;
  }
  afterRender(d, f) { super.afterRender(d, f); const b = this.shadowRoot.getElementById('smset'); if (b) b.addEventListener('click', () => navTo(this, { tab: 'settings', sel: 'home' })); }
  getCardSize() { return 5; }
}

/* ======================================================================= light cards for wall panels */
// Made for a slow screen that is always on: the card is built once and after that only the texts, bar lengths and
// colours that changed are written. No charts, shadows, blur, gradients or animations, and at most one update per
// ``refresh`` seconds.
const LITE_CSS = `
  :host{display:block} ha-card{padding:14px 16px;height:100%;box-sizing:border-box;contain:content;color:var(--primary-text-color)}
  .t{font-weight:600;margin-bottom:10px} .t:empty{display:none}
  .g{display:grid;grid-template-columns:repeat(auto-fit,minmax(8.6em,1fr));gap:8px}
  .p{background:var(--secondary-background-color,rgba(127,127,127,.12));border-radius:12px;padding:10px 12px;min-width:0}
  .l{display:flex;align-items:center;gap:7px;font-size:.86em;color:var(--secondary-text-color);white-space:nowrap;overflow:hidden}
  .l i{width:9px;height:9px;border-radius:50%;flex:none}
  .l span{overflow:hidden;text-overflow:ellipsis}
  .v{font-size:1.7em;font-weight:600;line-height:1.25;margin-top:2px;font-variant-numeric:tabular-nums;white-space:nowrap}
  .s{font-size:.82em;color:var(--secondary-text-color);min-height:1.2em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .b{height:6px;border-radius:3px;background:rgba(127,127,127,.28);margin-top:7px;position:relative}
  .b i{display:block;height:100%;border-radius:3px}
  .b b{position:absolute;top:-2px;bottom:-2px;width:2px;background:var(--primary-text-color)}
  .pr{margin-top:12px} .pr:first-of-type{margin-top:0}
  .ph{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap} .ph .v{margin:0} .ph .s{white-space:normal;flex:1;min-width:9em}
  .bars{display:flex;align-items:flex-end;gap:2px;height:4.6em;margin-top:6px}
  .bars i{flex:1;min-width:0;border-radius:2px 2px 0 0}
  .ax{display:flex;font-size:.74em;color:var(--secondary-text-color);margin-top:3px} .ax span{flex:1;min-width:0;white-space:nowrap}
  .n{margin-top:10px;font-size:.95em;line-height:1.45} .n div:empty{display:none} .n div+div{color:var(--secondary-text-color)}
  .m{padding:8px 0;color:var(--secondary-text-color)}
`;
const LITE_PARTS = ['solar', 'house', 'grid', 'battery', 'car', 'price', 'next'];
class HomeEMSLiteCard extends HomeEMSBase {
  static get parts() { return LITE_PARTS; }
  static getConfigForm() {
    const nl = formLang() === 'nl';
    const names = nl ? { solar: 'Zon', house: 'Huis', grid: 'Net', battery: 'Accu', car: 'Laadpalen', price: 'Prijs', next: 'Nu en wat komt er' }
      : { solar: 'Solar', house: 'House', grid: 'Grid', battery: 'Battery', car: 'Chargers', price: 'Price', next: 'Now and coming up' };
    return { schema: [
      { name: 'title', selector: { text: {} } },
      ...(this.parts.length > 1 ? [{ name: 'parts', selector: { select: { multiple: true, mode: 'list', options: this.parts.map(value => ({ value, label: names[value] })) } } }] : []),
      ...(this.parts.includes('price') ? [{ name: 'hours', selector: { number: { min: 6, max: 36, mode: 'box' } } }] : []),
      { name: 'refresh', selector: { number: { min: 1, max: 60, mode: 'box', unit_of_measurement: 's' } } },
      { name: 'tap_path', selector: { navigation: {} } },
      { name: 'text_scale', selector: { number: { min: 0.6, max: 2.5, step: 0.05, mode: 'slider' } } },
    ], computeLabel: x => COMMON_LABELS[formLang()][x.name] || x.name, computeHelper: x => COMMON_HELP[formLang()][x.name] };
  }
  static getStubConfig() { return {}; }
  get low() { return true; }
  get pollMs() { return clamp(Number(this._config && this._config.refresh) || 5, 1, 60) * 1000; }
  get textScale() { return clamp(Number(this._config && this._config.text_scale) || 1, 0.6, 2.5); }
  getCardSize() { return 4; }
  _parts() {
    const c = this._config.parts, own = this.constructor.parts;
    return Array.isArray(c) && c.length ? own.filter(p => c.includes(p)) : own;
  }
  setConfig(config) { this._shape = null; super.setConfig(config); }
  rerender() { this._shape = null; this._render(); }
  _render() {
    if (!this._hass || !this._config || !this.isConnected) return;
    if (this._shape && (this._out || (this.still && this._d))) { this._late = true; return; }
    const d = this.data, ok = d && !d.error;
    // a new plan or setting shows at once, live values at most once per ``refresh``
    if (this._shape && d === this._d && this.dark === this._dk && this._hass.locale === this._loc) return;
    if (this._shape && ok && this._d && d._v === this._d._v && this.dark === this._dk && this._hass.locale === this._loc
      && Date.now() - this._drawnAt < this.pollMs - 100) { this._late = true; return; }
    this._late = false; this._drawnAt = Date.now(); this._d = d; this._dk = this.dark; this._loc = this._hass.locale;
    const f = new Fmt(this._hass, d), v = ok ? this._values(d, f) : { msg: f.s(d ? 'not_found' : 'no_data') };
    // what there is to show: only when that changes the card is built again
    const shape = JSON.stringify([v.msg ? 'msg' : '', (v.tiles || []).map(t => [t.id, t.bar != null, t.mark != null]), v.price ? v.price.bars.length : 0, !!v.next, this.textScale]);
    const built = shape !== this._shape, h = built && this.offsetHeight, above = h && this._isAbove();
    if (h) this.style.minHeight = h + 'px'; // the page keeps its length while the card is built
    if (built) { this._shape = shape; this._build(v); }
    this._patch(v);
    if (h) { this.style.minHeight = v.msg ? h + 'px' : ''; if (above) this._keepPlace(h); }
  }
  _build(v) {
    const tile = t => `<div class="p"><div class="l"><i data-c="${t.id}"></i><span data-t="${t.id}l"></span></div><div class="v" data-t="${t.id}v"></div><div class="s" data-t="${t.id}s"></div>${
      t.bar != null ? `<div class="b"><i data-w="${t.id}"></i>${t.mark != null ? `<b data-x="${t.id}"></b>` : ''}</div>` : ''}</div>`;
    this.shadowRoot.innerHTML = `<style>${LITE_CSS}</style><ha-card>${v.msg ? '<div class="m" data-t="msg"></div>' : `<div class="t" data-t="title"></div>
      ${v.tiles.length ? `<div class="g">${v.tiles.map(tile).join('')}</div>` : ''}
      ${v.price ? `<div class="pr"><div class="l"><span data-t="pl"></span></div><div class="ph"><div class="v" data-t="pv"></div><div class="s" data-t="ps"></div></div>
        <div class="bars" role="img">${v.price.bars.map((_, i) => `<i data-b="${i}"></i>`).join('')}</div><div class="ax">${v.price.bars.map((_, i) => `<span data-t="a${i}"></span>`).join('')}</div></div>` : ''}
      ${v.next ? '<div class="n"><div data-t="n0"></div><div data-t="n1"></div><div data-t="n2"></div></div>' : ''}`}</ha-card>`;
    const card = this._card = this._main = this.shadowRoot.querySelector('ha-card'), k = this.textScale;
    card.style.fontSize = k === 1 ? '' : `${k}em`;
    const path = this._config.tap_path;
    if (path) {
      card.style.cursor = 'pointer';
      card.addEventListener('click', () => {
        window.history.pushState(null, '', path);
        window.dispatchEvent(new CustomEvent('location-changed', { detail: { replace: false } }));
      });
    }
    this._at = {}; this._was = {};
    for (const a of ['t', 'c', 'w', 'x', 'b']) for (const el of this.shadowRoot.querySelectorAll(`[data-${a}]`)) this._at[a + el.dataset[a]] = el;
  }
  // only what changed is written
  _set(key, value, write) {
    const el = this._at[key];
    if (!el || this._was[key] === value) return;
    this._was[key] = value; write(el, value);
    this.writes = (this.writes || 0) + 1;
  }
  _patch(v) {
    const text = (k, x) => this._set('t' + k, x || '', (el, s) => { el.textContent = s; });
    if (v.msg) { text('msg', v.msg); return; }
    text('title', this._config.title || '');
    for (const t of v.tiles) {
      text(t.id + 'l', t.label); text(t.id + 'v', t.value); text(t.id + 's', t.sub);
      this._set('c' + t.id, t.color, (el, c) => { el.style.background = c; });
      if (t.bar != null) this._set('w' + t.id, `${Math.round(clamp(t.bar, 0, 100))}% ${t.color}`, (el, s) => { const [w, c] = s.split(' '); el.style.width = w; el.style.background = c; });
      if (t.mark != null) this._set('x' + t.id, `${Math.round(clamp(t.mark, 0, 100))}%`, (el, s) => { el.style.left = s; });
    }
    if (v.price) {
      text('pl', v.price.label); text('pv', v.price.value); text('ps', v.price.sub);
      v.price.bars.forEach((b, i) => {
        text('a' + i, b.axis);
        this._set('b' + i, `${b.h}% ${b.color}`, (el, s) => { const [h, c] = s.split(' '); el.style.height = h; el.style.background = c; });
      });
    }
    if (v.next) for (let i = 0; i < 3; i++) text('n' + i, v.next[i]);
  }
  _values(d, f) {
    const p = this.pal, now = liveNow(d), b = d.battery, parts = this._parts(), tiles = [], kw = w => w == null ? '—' : f.watt(Math.abs(w));
    const kwh = v => `${f.n1(v)} kWh`, soon = t => (t - d.now < 86400000 ? f.time(t) : f.when(t, d.now));
    // the totals of today change once per quarter
    if (this._hist !== d.history || this._ymd !== f.ymd(d.now)) { this._hist = d.history; this._ymd = f.ymd(d.now); this._tot = todayTotals(d, f); }
    const T = this._tot, has = x => parts.includes(x);
    if (has('solar') && now.hasSolar)
      tiles.push({ id: 'solar', label: f.s('fl_solar'), value: kw(now.solar), sub: f.s('today_v', { v: kwh(T.solar) }), color: p.solar });
    if (has('house') && now.house != null)
      tiles.push({ id: 'house', label: f.s('fl_house'), value: kw(now.house + now.dev), sub: f.s('today_v', { v: kwh(T.house) }), color: p.house });
    if (has('grid')) {
      const g = now.grid;
      tiles.push({ id: 'grid', label: f.s('fl_grid') + (g == null || Math.abs(g) < 15 ? '' : ' · ' + f.s(g > 0 ? 'fl_import' : 'fl_export')), value: kw(g),
        sub: `↓ ${f.n1(T.imp)}${T.exp >= 0.05 ? ` · ↑ ${f.n1(T.exp)}` : ''} kWh`, color: g < -15 ? p.solar : p.ink2 });
    }
    if (has('battery') && b) {
      const w = now.bat;
      tiles.push({ id: 'battery', label: b.name || f.s('fl_bat'), value: f.pct(b.soc), sub: w == null ? '—' : Math.abs(w) < 15 ? f.s('fl_idle') : `${f.s(w > 0 ? 'fl_charging' : 'fl_discharging')} · ${kw(w)}`,
        color: p.battery, bar: b.soc || 0 });
    }
    if (has('car')) (d.chargers || []).forEach((c, i) => {
      const back = c.connected && c.v2x && c.v2x.giving, on = evCharging(c, c.paused, d), goal = c.goal_soc ?? c.target_soc;
      tiles.push({ id: 'car' + i, label: c.name, value: !c.connected ? '—' : c.soc != null ? f.pct(c.soc) : on && c.power_w != null ? kw(c.power_w) : c.session_kwh != null ? kwh(c.session_kwh) : '—',
        sub: evHold(c) ? f.s(c.offline ? 'st_offline' : 'c_waits_tag') : !c.connected ? f.s('not_connected_t') : back ? `${f.s('fl_giving')} · ${kw(c.v2x.power_w)}` : c.paused ? f.s('ev_paused_l') : on ? f.s('fl_charging') + (c.power_w != null ? ` · ${kw(c.power_w)}` : '')
          : c.next_start && c.next_start > d.now ? f.s('ev_charge_at', { t: soon(c.next_start) }) : f.s('connected_t'),
        color: p.devices, ...(c.connected && c.soc != null ? { bar: c.soc, ...(goal != null ? { mark: goal } : {}) } : {}) });
    });
    const next = has('next') ? [HomeEMSStatusCard.prototype._hero.call(this, d, f),
      ...HomeEMSStatusCard.prototype._next.call(this, d, f).slice(0, 2).map(n => `${f.when(n.t, d.now)} · ${n.text}`)] : null;
    return { tiles, price: has('price') ? this._price(d, f) : null, next };
  }
  // the price now and the mean per coming hour; made again only with other prices or in a new hour
  _price(d, f) {
    const H = 3600000, h0 = d.now - d.now % H, hours = clamp(Number(this._config.hours) || 24, 6, 36);
    const key = [h0, d.import_price, hours, this.dark, f.key].join('|');
    if (this._pk === key && this._ps === d.slots) return this._pv;
    this._pk = key; this._ps = d.slots;
    const by = new Map();
    for (const s of d.slots || []) if (s.ip != null && s.e > d.now && s.s < h0 + hours * H) {
      const h = s.s - s.s % H, x = by.get(h) || [0, 0];
      x[0] += s.ip; x[1] += 1; by.set(h, x);
    }
    const list = [...by].sort((a, b) => a[0] - b[0]).map(([t, [a, n]]) => ({ t, v: a / n }));
    if (!list.length) return (this._pv = d.import_price == null ? null : { label: f.s('price_now'), value: f.price(d.import_price), sub: '', bars: [] });
    const vs = list.map(x => x.v), lo = Math.min(...vs, 0), hi = Math.max(...vs), span = hi - lo || 1, min = Math.min(...vs), best = list.find(x => x.v === min);
    const ramp = PRICE_RAMP[this.dark ? 'dark' : 'light'], lvl = priceLevel(vs), step = list.length > 26 ? 6 : list.length > 13 ? 4 : 2;
    return (this._pv = { label: f.s('price_now'), value: f.price(d.import_price ?? list[0].v),
      sub: `${f.s('cheapest')}: ${best.t - d.now < 86400000 ? f.time(best.t) : f.when(best.t, d.now)} · ${f.price(best.v)}`,
      bars: list.map((x, i) => ({ h: Math.round(8 + 92 * (x.v - lo) / span), color: ramp[lvl(x.v)], axis: i % step ? '' : f.time(x.t) })) });
  }
}
class HomeEMSLitePowerCard extends HomeEMSLiteCard { static get parts() { return ['solar', 'house', 'grid', 'battery', 'car']; } }
class HomeEMSLitePriceCard extends HomeEMSLiteCard { static get parts() { return ['price']; } getCardSize() { return 3; } }

const SUNDAY_CSS = `
  .sd .m{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 12px;width:100%;box-sizing:border-box;text-align:left;font:inherit;color:inherit;background:none;border:none;border-radius:10px;padding:8px 10px;margin:0 -10px;cursor:pointer}
  .sd .m{width:calc(100% + 20px)} .sd .m:hover{background:rgba(127,127,127,.08)} .sd .m.on{background:rgba(127,127,127,.14)}
  .sd .m:focus-visible{outline:2px solid var(--primary-color)}
  .sd .m b{font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap} .sd .m .v{font-variant-numeric:tabular-nums;font-weight:600}
  .sd .m small{grid-column:1/-1;color:var(--secondary-text-color);font-size:.8em;line-height:1.4}
  .sd .t{grid-column:1/-1;height:6px;border-radius:0 3px 3px 0;background:rgba(127,127,127,.12);position:relative} .sd .t i{display:block;height:100%;border-radius:0 3px 3px 0;min-width:2px}
`;
// Every solar forecast of today (or tomorrow) next to what the panels gave: which one is right today, and how far apart they are
class HomeEMSSolarCard extends HomeEMSSingleCard {
  get slow() { return true; }
  static getConfigForm() { return withCommon({ schema: [{ name: 'title', selector: { text: {} } }] }); }
  get css() { return super.css + ENERGY_CSS + REPORT_CSS + DAY_CSS + SUNDAY_CSS; }
  extraKey() { const r = this._got && this._got[this._off || 0]; return `${this._off || 0}|${r ? r.at : 0}|${this._pick || ''}`; }
  _get(d) {
    const off = this._off || 0, got = this._got = this._got || {}, r = got[off];
    // the day it is about must still be that day: past midnight today's answer is yesterday's
    if (this._wait || (r && Date.now() - r.at < (r.error ? 30000 : 120000))) return r;
    this._wait = true;
    this._hass.callWS({ type: 'homeems/solar_day', offset: off, ...(this.entryId || d.entry_id ? { entry_id: this.entryId || d.entry_id } : {}) })
      .then(x => { got[off] = { ...x, at: Date.now() }; })
      .catch(() => { got[off] = r && !r.error ? { ...r, at: Date.now() - 90000 } : { error: true, at: Date.now() }; })
      .finally(() => { this._wait = false; this.rerender(); });
    return r;
  }
  body(d, f) {
    const p = this.pal, off = this._off || 0, r = this._get(d), kwh = v => `${f.n1(v)} kWh`;
    const pills = `<div class="pills">${[0, 1].map(k => `<button data-off="${k}" class="${k === off ? 'on' : ''}">${esc(f.s(k ? 'hm_tomorrow' : 'rv_today'))}</button>`).join('')}</div>`;
    const head = `<div class="eh"><div class="title">${esc(this._config.title || f.s('sd_title'))}</div>${pills}</div>`;
    this._tip = null;
    // in the app: not there without a solar forecast
    this.style.display = this._config.hide_missing && r && !r.error && !r.sources.length ? 'none' : '';
    if (!r) return `${head}<div class="empty" data-hold>${esc(f.s('dy_loading'))}</div>`;
    if (r.error) return `${head}<div class="empty" data-hold>${esc(f.s('rp_error'))}</div>`;
    if (!r.sources.length) return `${head}<div class="empty">${esc(f.s('sd_none'))}</div>`;
    const M = r.measured, parts = r.method === 'sum', live = (d.live || {}).solar_w, all = r.sources.map(s => s.kwh);
    const tile = (l, v, n) => `<div><small>${esc(l)}</small><b>${esc(v)}</b>${n ? `<i>${esc(n)}</i>` : ''}</div>`;
    const diff = v => { const k = M && M.kwh >= 0.2 ? v / M.kwh - 1 : null; return k == null ? '' : Math.abs(k) < 0.015 ? f.s('sd_same') : f.s('sd_off', { p: `${k > 0 ? '+' : '−'}${Math.round(Math.abs(k) * 100)}%` }); };
    const tiles = [];
    if (!off && (live ?? r.power_w) != null) tiles.push(tile(f.s('sd_now'), f.watt(live ?? r.power_w)));
    if (M) tiles.push(tile(f.s('sd_meas'), kwh(M.kwh), f.s('sd_fc') + ': ' + kwh(r.used.so_far)));
    tiles.push(tile(f.s(M ? 'sd_exp' : 'sd_fc'), kwh(r.expected_kwh ?? r.used.kwh), !parts && all.length > 1 ? `${f.s('sd_models')}: ${f.s('sd_spread', { a: f.n1(Math.min(...all)), b: kwh(Math.max(...all)) })}` : ''));
    // the hours with sun in any of them
    const lines = [...r.sources.map(s => s.w), r.used.w, ...(M ? [M.w] : [])], some = r.t.map((_, i) => lines.some(w => (w[i] || 0) > 5));
    let a = Math.max(0, some.indexOf(true) - 2), z = Math.min(r.t.length - 1, some.lastIndexOf(true) + 2);
    if (some.indexOf(true) < 0) { a = 24; z = 71; }
    const W = Math.max(280, (this.clientWidth || 640) - 40), H = this._tall(200), L = 34, T = 10, B = 20, n = z - a + 1;
    const top = Math.max(300, ...lines.map(w => Math.max(0, ...w.map(v => v || 0)))), X = i => L + (i - a + 0.5) / n * (W - L), Y = v => H - B - v / top * (H - T - B);
    const line = (w, c, extra) => {
      let on = false, s = '';
      for (let i = a; i <= z; i++) { if (w[i] == null) { on = false; continue; } s += `${on ? 'L' : 'M'}${X(i).toFixed(1)} ${Y(w[i]).toFixed(1)}`; on = true; }
      return s ? `<path d="${s}" fill="none" stroke="${c}" stroke-linejoin="round" stroke-linecap="round" ${extra}/>` : '';
    };
    const known = []; if (M) for (let i = a; i <= z; i++) if (M.w[i] != null) known.push(i);
    const area = known.length ? `<path d="M${X(known[0]).toFixed(1)} ${Y(0).toFixed(1)}${known.map(i => `L${X(i).toFixed(1)} ${Y(M.w[i]).toFixed(1)}`).join('')}L${X(known[known.length - 1]).toFixed(1)} ${Y(0).toFixed(1)}Z" fill="${p.solar}" fill-opacity=".22"/>` : '';
    const every = n / 4 > 10 && W < 480 ? 3 : 2;
    let ax = [0.5, 1].map(k => `<line x1="${L}" x2="${W}" y1="${Y(top * k).toFixed(1)}" y2="${Y(top * k).toFixed(1)}" stroke="${p.grid}"/><text x="${L - 5}" y="${(Y(top * k) + 3).toFixed(1)}" font-size="10" text-anchor="end" fill="${p.ink2}">${esc(f.n1(top * k / 1000))}</text>`).join('');
    for (let i = a; i <= z; i++) { const [h, m] = f.hm(r.t[i]).split(':').map(Number); if (m === 0 && h % every === 0) ax += `<text x="${(X(i) - (W - L) / n / 2).toFixed(1)}" y="${H - 5}" font-size="10" text-anchor="middle" fill="${p.ink2}">${String(h).padStart(2, '0')}</text>`; }
    const nowI = (d.now - r.t[0]) / 900000 - 0.5, nowLine = !off && nowI > a && nowI < z ? `<line x1="${X(nowI).toFixed(1)}" x2="${X(nowI).toFixed(1)}" y1="${T}" y2="${H - B}" stroke="${p.ink2}" stroke-width="1"/>` : '';
    const pick = r.sources.find(s => s.name === this._pick);
    const chart = `<div class="dy-w sdw"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(f.s('sd_title'))}">${ax}<line x1="${L}" x2="${W}" y1="${Y(0)}" y2="${Y(0)}" stroke="${p.axis}"/>${nowLine}${area}
      ${r.sources.filter(s => s !== pick).map(s => line(s.w, p.ink2, `stroke-width="1.2" stroke-opacity="${pick ? 0.3 : 0.6}"`)).join('')}${line(r.used.w, p.ink, 'stroke-width="2" stroke-dasharray="5 5"')}${M ? line(M.w, p.solar, 'stroke-width="2.4"') : ''}
      ${pick ? line(pick.w, p.house, 'stroke-width="2.4"') : ''}<line class="dy-x" x1="0" x2="0" y1="${T}" y2="${H - B}" stroke="${p.ink2}" stroke-dasharray="2 3" visibility="hidden"/></svg><div class="tip"></div></div>
      <div class="lg">${M ? `<span><i style="background:${p.solar}"></i>${esc(f.s('sd_measured'))}</span>` : ''}<span><i style="background:none;width:16px;height:0;border-radius:0;border-top:2px dashed ${p.ink}"></i>${esc(f.s('sd_used'))}</span>${pick ? `<span><i style="background:${p.house}"></i>${esc(pick.name)}</span>` : ''}
        <span><i style="background:${p.ink2};height:2px;width:16px;border-radius:0"></i>${esc(f.s('sd_models'))}</span><span class="ls">kW</span></div>`;
    this._tip = { a, z, L, W, rows: i => [...(M && M.w[i] != null ? [[f.s('sd_measured'), M.w[i], p.solar]] : []), [f.s('sd_used'), r.used.w[i], p.ink],
      ...r.sources.map(s => [s.name, s.w[i], s === pick ? p.house : p.ink2])], when: i => `${f.hm(r.t[i])} – ${f.hm(r.t[i] + 900000)}` };
    // the closest to what was measured first; tomorrow, and before there is sun, from much to little
    const near = M && M.kwh >= 0.2 && !parts, max = Math.max(1e-9, ...all);
    const rows = [...r.sources].sort((x, y) => near ? Math.abs(x.so_far - M.kwh) - Math.abs(y.so_far - M.kwh) : y.kwh - x.kwh).map(s => {
      const sub = [near ? `${f.s('sd_sofar', { v: kwh(s.so_far) })}, ${diff(s.so_far)}` : '', !off && s.before != null ? f.s('sd_before', { v: kwh(s.before) }) : '',
        s.error_kwh != null ? f.s('sd_err', { v: kwh(s.error_kwh), d: s.days }) : '', s.used ? f.s('sd_plan') : ''].filter(Boolean).join(' · ');
      return `<button class="m${s === pick ? ' on' : ''}" data-src="${esc(s.name)}" aria-pressed="${s === pick}"><b>${esc(s.name)}</b><span class="v">${esc(kwh(s.kwh))}</span><span class="t"><i style="width:${(s.kwh / max * 100).toFixed(1)}%;background:${s === pick ? p.house : p.ink2}"></i></span>${sub ? `<small>${esc(sub)}</small>` : ''}</button>`;
    }).join('');
    return `${head}<div class="rp-k">${tiles.join('')}</div>${chart}<div class="sd" style="margin-top:12px">${rows}</div>${(r.dropped || []).map(x => `<div class="why rp-n">${esc(f.s('sd_drop', { n: x }))}</div>`).join('')}<div class="hint x-tap">${esc(f.s('sd_tap'))}</div>`;
  }
  afterRender(d, f) {
    super.afterRender(d, f);
    const root = this.shadowRoot;
    for (const b of root.querySelectorAll('[data-off]')) b.addEventListener('click', () => { this._off = +b.dataset.off; this.rerender(); });
    for (const b of root.querySelectorAll('[data-src]')) b.addEventListener('click', () => { this._pick = this._pick === b.dataset.src ? null : b.dataset.src; this.rerender(); });
    const w = root.querySelector('.sdw'), t = this._tip;
    if (!w || !t) return;
    const n = t.z - t.a + 1, hide = () => chartTip(w, null);
    const at = ev => {
      const rect = w.querySelector('svg').getBoundingClientRect(), i = t.a + Math.floor(((ev.clientX - rect.left) / rect.width * t.W - t.L) / (t.W - t.L) * n);
      if (i < t.a || i > t.z) return hide();
      chartTip(w, t.L + (i - t.a + 0.5) / n * (t.W - t.L), t.W, t.when(i), t.rows(i).map(([l, v, c]) => [l, f.watt(v), c]));
    };
    w.addEventListener('pointermove', at); w.addEventListener('pointerdown', at); w.addEventListener('pointerleave', hide);
  }
  getCardSize() { return 8; }
}

const CARDS = [
  ['homeems-status-card', HomeEMSStatusCard, 'HomeEMS status', 'What HomeEMS does now, and why.'],
  ['homeems-plan-card', HomeEMSPlanCard, 'HomeEMS plan', 'Price, power and battery: measured and planned.'],
  ['homeems-schedule-card', HomeEMSScheduleCard, 'HomeEMS schedule', 'When the battery, chargers and appliances run.'],
  ['homeems-devices-card', HomeEMSDevicesCard, 'HomeEMS devices', 'Every device with its controls.'],
  ['homeems-tuning-card', HomeEMSTuningCard, 'HomeEMS self-learning', 'What HomeEMS learned about this home and the checks of its sensors.'],
  ['homeems-charger-card', HomeEMSChargerCard, 'HomeEMS EV charger', 'One charger: car charge, plan for the coming hours and its controls.'],
  ['homeems-charger-compact-card', HomeEMSChargerCompactCard, 'HomeEMS EV charger (compact)', 'One charger, compact for a wall panel: state of charge, when it is ready, mode, target, departure and pause.'],
  ['homeems-battery-card', HomeEMSBatteryCard, 'HomeEMS home battery', 'The home battery: charge, what it does next, savings and its controls.'],
  ['homeems-stats-card', HomeEMSStatsCard, 'HomeEMS stats', 'Solar, battery, house, grid and charger now, with today\'s totals.'],
  ['homeems-energy-card', HomeEMSEnergyCard, 'HomeEMS energy today', 'Solar, use and battery charging over today (measured) and the rest of the day or tomorrow (expected).'],
  ['homeems-flow-card', HomeEMSFlowCard, 'HomeEMS right now', 'Solar, grid, battery, house and car at a glance, with where your use comes from now.'],
  ['homeems-battery-budget-card', HomeEMSBatteryBudgetCard, 'HomeEMS battery budget', 'The battery as a picture: discharge limit, house use until the next charge, buffer and tradable energy.'],
  ['homeems-efficiency-card', HomeEMSEfficiencyCard, 'HomeEMS battery efficiency', 'The battery\'s charge, discharge and round-trip efficiency against power, as learned and used in the plan.'],
  ['homeems-price-card', HomeEMSPriceCard, 'HomeEMS electricity price', 'The price now and in the coming hours, cheap to expensive.'],
  ['homeems-review-card', HomeEMSReviewCard, 'HomeEMS look-back', 'Plan against reality: what the battery and the house did compared with the plan, and what stood out.'],
  ['homeems-why-card', HomeEMSWhyCard, 'HomeEMS why', 'Every decision of today or yesterday with the reason, newest first.'],
  ['homeems-backtest-card', HomeEMSBacktestCard, 'HomeEMS what if', 'Your measured days worked out again with another contract or battery.'],
  ['homeems-smart-card', HomeEMSSmartCard, 'HomeEMS smart functions', 'Evening reserve, monthly peak, CO₂, weather, thermal behaviour and standby use: what each learned and does now.'],
  ['homeems-solar-card', HomeEMSSolarCard, 'HomeEMS solar forecasts', 'Every solar forecast of today or tomorrow next to what the panels gave.'],
  ['homeems-day-card', HomeEMSDayCard, 'HomeEMS day in review', 'Pick a day: solar, house use, the car, the grid and the battery, per hour and per device.'],
  ['homeems-usage-card', HomeEMSUsageCard, 'HomeEMS use per device', 'How much each device used today or yesterday, and the rest of the house.'],
  ['homeems-debug-card', HomeEMSDebugCard, 'HomeEMS debug', 'Every sensor with its value and what looks wrong, the flow, the control and a log (with the debug tab turned on).'],
  ['homeems-price-heatmap-card', HomeEMSPriceHeatmapCard, 'HomeEMS price per hour', 'Yesterday, today and tomorrow\'s electricity price per hour, cheap to expensive.'],
  ['homeems-report-card', HomeEMSReportCard, 'HomeEMS report', 'Energy and money per month or year, with a PDF to download.'],
  ['homeems-response-card', HomeEMSResponseCard, 'HomeEMS reaction test', 'How fast the battery, solar inverter or charger follows a step, measured on a fast meter.'],
  ['homeems-appliance-card', HomeEMSApplianceCard, 'HomeEMS appliance', 'One appliance: planned start, cost and plan / cancel.'],
  ['homeems-lite-card', HomeEMSLiteCard, 'HomeEMS overview (light)', 'For a wall panel or slow screen: power, battery, car, price and what comes next, with hardly any drawing work.'],
  ['homeems-lite-power-card', HomeEMSLitePowerCard, 'HomeEMS power (light)', 'For a wall panel or slow screen: solar, house, grid, battery and chargers as large numbers.'],
  ['homeems-lite-price-card', HomeEMSLitePriceCard, 'HomeEMS price (light)', 'For a wall panel or slow screen: the price now, the coming hours as bars and the cheapest hour.'],
];
window.customCards = window.customCards || [];
for (const [tag, cls, name, description] of CARDS) {
  if (!customElements.get(tag)) {
    customElements.define(tag, cls);
    window.customCards.push({ type: tag, name, description, preview: true });
  }
}
Store.Fmt = Fmt;
window.__homeemsStore = Store; // for debugging and the tests
window.__homeemsTest = { liveNow, Optim, Fmt, sendWhenDone, Scrolling, EXTRA_HOUSES };
console.info(`%c HOMEEMS-CARDS %c v${VERSION} `, 'background:#191919;color:#fff', 'background:#00b894;color:#fff');
})();
