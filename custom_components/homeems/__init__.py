"""HomeEMS: home energy management for Home Assistant.

Plans a home battery, EV chargers and deferrable appliances against
(dynamic or fixed) electricity prices, solar forecast and the expected house
consumption, and keeps the grid connection within its limits.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.exceptions import ServiceValidationError, Unauthorized, UnknownUser
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .const import (
    CONF_NAME, CONF_PV_LIMIT_ENTITY, CONF_SOLAR_ENTITIES, CONF_SOLAR_ENTRIES, CONF_SOLAR_POWER, SOLAR_KEYS, SUBENTRY_SOLAR,
    ATTR_DEPARTURE, ATTR_DEPARTURE_DAY, DEPARTURE_DAYS, ATTR_DURATION, ATTR_EARLIEST_START, ATTR_ENERGY, ATTR_FINISH_BY, ATTR_SOC, ATTR_TARGET_SOC,
    DOMAIN, NAME, PLATFORMS, SERVICE_CANCEL, SERVICE_REPLAN, SERVICE_SCHEDULE, SERVICE_SET_EV_SOC,
    SERVICE_SAVE_REPORT, SERVICE_SET_EV_TARGET, VERSION,
)
from .core.ev import EV_MODES
from .core.report import PERIOD_RE
from .runtime import HomeEMSRuntime

type HomeEMSConfigEntry = ConfigEntry[HomeEMSRuntime]

LEFT_AS_IS = f"{DOMAIN}_left_as_is"  # hass.data: runtimes unloaded for a reload, with devices left as they were

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_DEVICE = vol.Required(ATTR_DEVICE_ID)

SCHEDULE_SCHEMA = vol.Schema({
    _DEVICE: cv.string,
    vol.Optional(ATTR_FINISH_BY): cv.datetime,
    vol.Optional(ATTR_EARLIEST_START): cv.datetime,
    vol.Optional(ATTR_DURATION): vol.All(vol.Coerce(float), vol.Range(min=1, max=1440)),
    vol.Optional(ATTR_ENERGY): vol.All(vol.Coerce(float), vol.Range(min=0.01, max=100)),
})
CANCEL_SCHEMA = vol.Schema({_DEVICE: cv.string})
EV_TARGET_SCHEMA = vol.Schema({
    _DEVICE: cv.string,
    vol.Optional(ATTR_TARGET_SOC): vol.All(vol.Coerce(float), vol.Range(min=0, max=100)),
    vol.Optional(ATTR_DEPARTURE): cv.time,
    vol.Optional(ATTR_DEPARTURE_DAY): vol.In(DEPARTURE_DAYS),
    vol.Optional("mode"): vol.In(EV_MODES),
})
EV_SOC_SCHEMA = vol.Schema({_DEVICE: cv.string, vol.Required(ATTR_SOC): vol.All(vol.Coerce(float), vol.Range(min=0, max=100))})
REPLAN_SCHEMA = vol.Schema({})
REPORT_SCHEMA = vol.Schema({vol.Optional("period"): vol.Match(PERIOD_RE)})


def _resolve(hass: HomeAssistant, device_id: str) -> tuple[HomeEMSRuntime, str]:
    """Map a HomeEMS device to (runtime, subentry_id)."""
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="unknown_device")
    for domain, ident in device.identifiers:
        if domain != DOMAIN:
            continue
        for entry in hass.config_entries.async_loaded_entries(DOMAIN):
            if ident in entry.subentries:
                return entry.runtime_data, ident
    raise ServiceValidationError(translation_domain=DOMAIN, translation_key="unknown_device")


def _local(value: datetime | None) -> datetime | None:
    """A time from a service call: without a time zone it is Home Assistant's local time."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=dt_util.get_default_time_zone())
    return dt_util.as_local(value)


async def _authorize(hass: HomeAssistant, call: ServiceCall, device_id: str | None = None, admin: bool = False) -> None:
    """May the caller do this? An automation or script (no user) may; an admin may; another user only with control
    over the device's entities (``device_id``) or, for an action on all of HomeEMS, over one of its entities."""
    user_id = call.context.user_id
    if not user_id:
        return
    user = await hass.auth.async_get_user(user_id)
    if user is None:
        raise UnknownUser(context=call.context)
    if user.is_admin:
        return
    if admin:
        raise Unauthorized(context=call.context)
    reg = er.async_get(hass)
    entities = ([e.entity_id for e in er.async_entries_for_device(reg, device_id)] if device_id else
                [e.entity_id for e in reg.entities.values() if e.platform == DOMAIN])
    if not any(user.permissions.check_entity(eid, POLICY_CONTROL) for eid in entities):
        raise Unauthorized(context=call.context, permission=POLICY_CONTROL)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services (once, for all entries)."""

    async def schedule(call: ServiceCall) -> ServiceResponse:
        runtime, sub = _resolve(hass, call.data[ATTR_DEVICE_ID])
        await _authorize(hass, call, call.data[ATTR_DEVICE_ID])
        if sub not in runtime.appliances:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_an_appliance")
        finish_by = _local(call.data.get(ATTR_FINISH_BY))
        if finish_by is not None and finish_by <= dt_util.now():
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="finish_by_in_the_past")
        job = await runtime.async_schedule(
            sub, finish_by=finish_by, earliest=_local(call.data.get(ATTR_EARLIEST_START)),
            duration_min=call.data.get(ATTR_DURATION), energy_kwh=call.data.get(ATTR_ENERGY),
        )
        return job.to_dict()

    async def cancel(call: ServiceCall) -> None:
        runtime, sub = _resolve(hass, call.data[ATTR_DEVICE_ID])
        await _authorize(hass, call, call.data[ATTR_DEVICE_ID])
        if sub not in runtime.appliances:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_an_appliance")
        await runtime.async_cancel(sub)

    async def set_ev_target(call: ServiceCall) -> None:
        runtime, sub = _resolve(hass, call.data[ATTR_DEVICE_ID])
        await _authorize(hass, call, call.data[ATTR_DEVICE_ID])
        if sub not in runtime.chargers:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_a_charger")
        values: dict[str, Any] = {}
        if ATTR_TARGET_SOC in call.data:
            values["target_soc"] = call.data[ATTR_TARGET_SOC]
        if ATTR_DEPARTURE in call.data:
            values["departure"] = call.data[ATTR_DEPARTURE]
        if ATTR_DEPARTURE_DAY in call.data:
            values["departure_day"] = call.data[ATTR_DEPARTURE_DAY]
        if "mode" in call.data:
            values["mode"] = call.data["mode"]
        runtime.update_charger(sub, **values)

    async def set_ev_soc(call: ServiceCall) -> None:
        runtime, sub = _resolve(hass, call.data[ATTR_DEVICE_ID])
        await _authorize(hass, call, call.data[ATTR_DEVICE_ID])
        if sub not in runtime.chargers:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_a_charger")
        runtime.update_charger(sub, manual_soc=call.data[ATTR_SOC])

    async def replan(call: ServiceCall) -> None:
        await _authorize(hass, call)
        for entry in hass.config_entries.async_loaded_entries(DOMAIN):
            entry.runtime_data.request_replan()
            await entry.runtime_data.async_plan()

    hass.services.async_register(DOMAIN, SERVICE_SCHEDULE, schedule, SCHEDULE_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, SERVICE_CANCEL, cancel, CANCEL_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_SET_EV_TARGET, set_ev_target, EV_TARGET_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_SET_EV_SOC, set_ev_soc, EV_SOC_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_REPLAN, replan, REPLAN_SCHEMA)

    async def save_report(call: ServiceCall) -> ServiceResponse:
        """Write the report of a month or year as PDF into the configuration folder (not served on the web)."""
        await _authorize(hass, call, admin=True)  # writes a file
        period = call.data.get("period")
        if not period:
            first = dt_util.now().date().replace(day=1)
            period = (first - timedelta(days=1)).strftime("%Y-%m")  # last month
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")
        rt = entries[0].runtime_data
        folder = hass.config.path("homeems", "reports")
        path = f"{folder}/homeems-{period}.pdf"

        build = rt.report_job(period)  # the numbers are taken here, on the event loop

        def _write() -> None:
            import os  # noqa: PLC0415

            os.makedirs(folder, exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(build())

        await hass.async_add_executor_job(_write)
        return {"path": path, "period": period}

    hass.services.async_register(DOMAIN, SERVICE_SAVE_REPORT, save_report, REPORT_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)

    from .websocket import async_register as register_ws  # noqa: PLC0415

    register_ws(hass)  # data source of the bundled cards
    if "http" in hass.config.components:
        from .http import async_register as register_http  # noqa: PLC0415

        register_http(hass)  # the reports as PDF
    if "frontend" in hass.config.components:
        # The bundled cards; skipped in setups without a frontend (e.g. tests).
        from .frontend import async_register_card  # noqa: PLC0415

        await async_register_card(hass)
    return True


async def _migrate_solar(hass: HomeAssistant, entry: HomeEMSConfigEntry) -> None:
    """Version 1.0 kept the solar panels in the hub's options: move them to their own subentry, once."""
    if any(s.subentry_type == SUBENTRY_SOLAR for s in entry.subentries.values()):
        return
    opts = dict(entry.options)
    if not any(opts.get(k) for k in (CONF_SOLAR_POWER, CONF_SOLAR_ENTRIES, CONF_SOLAR_ENTITIES, CONF_PV_LIMIT_ENTITY)):
        return
    from types import MappingProxyType  # noqa: PLC0415

    from homeassistant.config_entries import ConfigSubentry  # noqa: PLC0415

    from .config_flow import _default_name  # noqa: PLC0415

    title = await _default_name(hass, "solar", "Solar panels")
    data = {k: v for k in SOLAR_KEYS if k in opts and (v := opts.pop(k)) not in (None, "", [])}
    data[CONF_NAME] = title
    hass.config_entries.async_add_subentry(entry, ConfigSubentry(
        data=MappingProxyType(data), subentry_type=SUBENTRY_SOLAR, title=title, unique_id=None))
    hass.config_entries.async_update_entry(entry, options=opts)


async def async_setup_entry(hass: HomeAssistant, entry: HomeEMSConfigEntry) -> bool:
    runtime = None
    try:
        await _migrate_solar(hass, entry)
        runtime = HomeEMSRuntime(hass, entry)
        entry.runtime_data = runtime
        # the hub device; battery, chargers and appliances are linked to it
        hub = dr.async_get(hass).async_get_or_create(
            config_entry_id=entry.entry_id, identifiers={(DOMAIN, entry.entry_id)}, name=entry.title or NAME,
            manufacturer=NAME, model="Energy management", sw_version=VERSION,
        )
        runtime.hub_device_id = hub.id
        await runtime.async_start()
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except BaseException:
        # a setup that fails halfway leaves nothing running: timers, listeners and tasks of this entry go
        if runtime is not None:
            await runtime.async_stop()
        await _let_go(hass, entry)
        raise
    hass.data.get(LEFT_AS_IS, {}).pop(entry.entry_id, None)  # reloaded: the devices are steered again
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: HomeEMSConfigEntry) -> None:
    """Options or subentries changed: rebuild everything (not for an option HomeEMS saved and uses already)."""
    rt = getattr(entry, "runtime_data", None)
    quiet = getattr(rt, "quiet_options", None)
    if quiet is not None:
        rt.quiet_options = None
        if dict(entry.options) == quiet:
            return
    await hass.config_entries.async_reload(entry.entry_id)


async def _let_go(hass: HomeAssistant, entry: HomeEMSConfigEntry) -> None:
    """No new start after an unload: the devices it left as they were are let go of after all."""
    old = hass.data.get(LEFT_AS_IS, {}).pop(entry.entry_id, None)
    if old is not None:
        await old.async_let_go_left()


async def async_remove_entry(hass: HomeAssistant, entry: HomeEMSConfigEntry) -> None:
    """The integration is removed: its stored data and repair notices go too."""
    await _let_go(hass, entry)
    runtime = HomeEMSRuntime(hass, entry)
    runtime.clear_issues()
    await runtime.async_remove_stores()


async def async_unload_entry(hass: HomeAssistant, entry: HomeEMSConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        runtime = entry.runtime_data
        # a reload (a changed setting) is no reason to switch a charger; removing HomeEMS unloads it first as well,
        # so what it lets go of waits until it is known that no new start follows
        reload = entry.disabled_by is None
        await runtime.async_stop(reload=reload)
        if reload and runtime.active:
            hass.data.setdefault(LEFT_AS_IS, {})[entry.entry_id] = runtime
        runtime.clear_issues()
    return ok


async def async_remove_config_entry_device(hass: HomeAssistant, entry: HomeEMSConfigEntry, device: dr.DeviceEntry) -> bool:
    """Allow removing stale sub-devices whose subentry no longer exists."""
    return not any(ident in entry.subentries or ident == entry.entry_id for d, ident in device.identifiers if d == DOMAIN)
