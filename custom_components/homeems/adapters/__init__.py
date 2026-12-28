"""Adapters translate between Home Assistant entities and the core models.

Each device type has one adapter class that knows how to read its state and
how to write a setpoint. New device types are added here without touching
the planners or controllers.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextvars import ContextVar
import logging
import time
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State

_LOGGER = logging.getLogger(__name__)

_POWER = {"W": 1.0, "kW": 1000.0, "MW": 1_000_000.0, "mW": 0.001}
_ENERGY = {"Wh": 0.001, "kWh": 1.0, "MWh": 1000.0}
_CURRENT = {"A": 1.0, "mA": 0.001}


def as_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if out != out or out in (float("inf"), float("-inf")):
        return None
    return out


def state_value(state: State | None, kind: str | None = None) -> float | None:
    """Numeric state, converted to W / kWh / A when ``kind`` is power/energy/current."""
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN, "", None):
        return None
    value = as_float(state.state)
    if value is None:
        return None
    unit = str(state.attributes.get("unit_of_measurement") or "").strip()
    table = {"power": _POWER, "energy": _ENERGY, "current": _CURRENT}.get(kind or "")
    if table:
        # exact first (mW is not MW), else ignoring case: some devices report "KW" or "kwh"
        factor = table.get(unit)
        if factor is None:
            factor = next((f for u, f in table.items() if u.lower() == unit.lower() and u not in ("mW", "MW")), None)
        if factor is not None:
            value *= factor
    return value


_DISTANCE = {"km": 1.0, "m": 0.001, "mi": 1.609344}


def distance_km(state: State | None) -> float | None:
    """A distance (a car's range) in km, from km, m or miles."""
    value = state_value(state)
    if value is None:
        return None
    unit = str(state.attributes.get("unit_of_measurement") or "km").strip().lower()
    return value * _DISTANCE.get(unit, 1.0)


def read(hass: HomeAssistant, entity_id: str | None, kind: str | None = None) -> float | None:
    if not entity_id:
        return None
    return state_value(hass.states.get(entity_id), kind)


def reported_at(state: State | None) -> float | None:
    """When the entity last reported a value (even an unchanged one)."""
    if state is None:
        return None
    ts = getattr(state, "last_reported", None) or state.last_updated
    return ts.timestamp()


def state_in(hass: HomeAssistant, entity_id: str | None, states: list[str] | None) -> bool | None:
    """True/False if ``entity_id`` is (not) in ``states``; None when unknown or unset."""
    if not entity_id:
        return None
    st = hass.states.get(entity_id)
    if st is None or st.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return None
    wanted = [s.strip().lower() for s in (states or ["on"]) if str(s).strip()]
    return st.state.strip().lower() in wanted


def domain_of(entity_id: str) -> str:
    return entity_id.split(".", 1)[0]


def set_value_call(entity_id: str, value: float) -> tuple[str, str, dict]:
    """The action that sets a number: ``set_value``, or a script run with the variable ``value`` (for a device that
    has no number but an action of its own: the script passes it on)."""
    domain, name = entity_id.split(".", 1)
    if domain == "script":
        return "script", name, {"value": value}
    return domain, "set_value", {"entity_id": entity_id, "value": value}


SERVICE_TIMEOUT_S = 15.0
# told of every device call: (hass, domain, service, data, when (epoch s), how long (s), the error or None)
CALL_WATCHERS: set[Callable[..., None]] = set()
# set while HomeEMS itself calls an action: the technical log tells its commands from those of others
OWN_CALL: ContextVar[bool] = ContextVar("homeems_own_call", default=False)


async def call_service(hass, domain: str, service: str, data: dict, blocking: bool = True,
                       timeout: float = SERVICE_TIMEOUT_S) -> None:
    """A device call with a time limit: a slow cloud integration must not hold up the control loop (and with it the
    protection of the grid connection). A timeout raises TimeoutError, which the callers handle as a failed write."""
    if not CALL_WATCHERS:
        async with asyncio.timeout(timeout):
            await hass.services.async_call(domain, service, data, blocking=blocking)
        return
    t, t0, error = time.time(), time.monotonic(), None
    own = OWN_CALL.set(True)
    try:
        async with asyncio.timeout(timeout):
            await hass.services.async_call(domain, service, data, blocking=blocking)
    except BaseException as err:
        error = err
        raise
    finally:
        OWN_CALL.reset(own)
        for told in list(CALL_WATCHERS):
            try:
                told(hass, domain, service, data, t, time.monotonic() - t0, error)
            except Exception:  # noqa: BLE001 - who listens must never stop a command
                _LOGGER.exception("Noting a device call failed")
