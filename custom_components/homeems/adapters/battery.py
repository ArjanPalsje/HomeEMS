"""Home battery adapter.

Supported control styles:

* ``signed_number``: one ``number`` entity, positive = charge (or inverted);
* ``number_direction``: a ``number`` with the absolute power plus a
  ``select`` for the direction (e.g. Anker SOLIX: charge / discharge).

Writes are filtered (minimum change, minimum interval). A change of
direction is done as **0 W -> direction -> new power**, so the battery never
jumps from charging to discharging in one step.

An optional watchdog keeps an operating-mode ``select`` on the option that
allows external control (some batteries fall back to their own mode after a
communication problem).

Stall detection: some batteries accept a new setpoint in the external mode but
keep standing still until that mode is selected again. When a configured
"kick" option is set and the battery stays near 0 W for a while although a
real power is asked, the adapter selects the kick option, then the control
option again, and repeats the setpoint.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
import time
from typing import Any

from homeassistant.core import HomeAssistant

from ..const import (
    CONF_BATTERY_FAST_INVERT, CONF_BATTERY_FAST_POWER, CONF_BATTERY_POWER, CONF_BATTERY_POWER_INVERT, CONF_CAPACITY_ENTITY, CONF_CAPACITY_KWH, CONF_CHARGE_POWER,
    CONF_CONTROL_TYPE, CONF_DIRECTION_CHARGE, CONF_DISCHARGE_SETPOINT_ENTITY, CONF_DIRECTION_DISCHARGE, CONF_DIRECTION_ENTITY, CONF_DISCHARGE_POWER,
    CONF_MAX_CHARGE_W, CONF_MAX_DISCHARGE_W, CONF_MAX_SOC, CONF_MAX_SOC_ENTITY, CONF_MIN_SOC, CONF_MIN_SOC_ENTITY,
    CONF_MODE_ENTITY, CONF_MODE_OPTION, CONF_MODE_RESTORE_S, CONF_SETPOINT_ENTITY, CONF_SETPOINT_INVERT,
    CONF_SOC_ENTITY, CONF_STALL_OPTION, CONF_STALL_S, CONF_WRITE_MIN_DELTA_W, CONF_WRITE_MIN_INTERVAL_S, CONTROL_DIRECTION, DEFAULTS,
)
from ..core.measurement import FusedChannel
from . import call_service, as_float, read, reported_at

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class BatteryReading:
    soc: float | None
    capacity_kwh: float | None
    min_soc: float
    max_soc: float
    power_w: float | None  # measured, + = charge
    setpoint_w: float | None  # what the battery was told, signed
    max_charge_w: float
    max_discharge_w: float


class BatteryAdapter:
    def __init__(self, hass: HomeAssistant, conf: dict[str, Any]) -> None:
        self.hass = hass
        self.conf = {**DEFAULTS, **conf}
        self._last_write_t = 0.0
        self._last_written: float | None = None
        self._runaway_since: float | None = None  # the battery does more than asked, since
        self._runaway_t: float | None = None  # last time the setpoint was sent again for it
        self.channel: FusedChannel | None = None  # with a fast meter: the battery power and the fast meter combined
        self._runaway_backoff = 60.0
        self._lock = asyncio.Lock()
        self._custom_since: float | None = None
        self._last_restore_t = 0.0
        self.last_error: str | None = None
        self._stall_since: float | None = None
        self._stall_sign = 0
        self._last_kick_t: float | None = None
        self._kick_backoff = 300.0
        self._stall_warned = False

    def _c(self, key: str) -> Any:
        return self.conf.get(key)

    # ----------------------------------------------------------------- read
    def entities(self) -> list[str]:
        keys = (CONF_SOC_ENTITY, CONF_CAPACITY_ENTITY, CONF_MIN_SOC_ENTITY, CONF_MAX_SOC_ENTITY, CONF_BATTERY_POWER,
                CONF_CHARGE_POWER, CONF_DISCHARGE_POWER, CONF_SETPOINT_ENTITY, CONF_DISCHARGE_SETPOINT_ENTITY,
                CONF_DIRECTION_ENTITY, CONF_MODE_ENTITY)
        return [self.conf[k] for k in keys if self.conf.get(k)]

    def measured_power(self) -> float | None:
        """Battery power (+ = charging); with a fast meter, the battery power plus what the fast meter moved since."""
        raw = self.raw_power()
        # only while the battery's own meter gives a value: unavailable, the last value must not stay forever
        if self.channel is not None and raw is not None:
            value = self.channel.value(time.time())
            if value is not None:
                return value
        return raw

    def raw_power(self) -> float | None:
        signed = read(self.hass, self._c(CONF_BATTERY_POWER), "power")
        if signed is not None:
            return -signed if self._c(CONF_BATTERY_POWER_INVERT) else signed
        ch = read(self.hass, self._c(CONF_CHARGE_POWER), "power")
        dis = read(self.hass, self._c(CONF_DISCHARGE_POWER), "power")
        if ch is None and dis is None:
            return None
        return (ch or 0.0) - (dis or 0.0)

    def power_reported_at(self) -> float | None:
        """When the battery power was last reported (the newest of its sensors)."""
        ts = [reported_at(self.hass.states.get(e)) for e in (self._c(CONF_BATTERY_POWER), self._c(CONF_CHARGE_POWER),
                                                              self._c(CONF_DISCHARGE_POWER)) if e]
        ts = [t for t in ts if t is not None]
        return max(ts) if ts else None

    def fast_power(self) -> float | None:
        """The fast meter, in the battery's sign (+ = charging)."""
        value = read(self.hass, self._c(CONF_BATTERY_FAST_POWER), "power")
        if value is None:
            return None
        return -value if self._c(CONF_BATTERY_FAST_INVERT) else value

    def _setpoint_entity(self, discharge: bool) -> str | None:
        """The number written for this direction: some devices have a separate one for discharging."""
        if discharge and self._c(CONF_CONTROL_TYPE) == CONTROL_DIRECTION and self._c(CONF_DISCHARGE_SETPOINT_ENTITY):
            return self._c(CONF_DISCHARGE_SETPOINT_ENTITY)
        return self._c(CONF_SETPOINT_ENTITY)

    def current_setpoint(self) -> float | None:
        if self._c(CONF_CONTROL_TYPE) == CONTROL_DIRECTION:
            direction = self.hass.states.get(self._c(CONF_DIRECTION_ENTITY) or "")
            if direction is None:
                return None
            discharge = direction.state == self._c(CONF_DIRECTION_DISCHARGE)
            value = read(self.hass, self._setpoint_entity(discharge), "power")
            if value is None:
                return None
            if discharge:
                return -abs(value)
            if direction.state != self._c(CONF_DIRECTION_CHARGE) and self._c(CONF_DISCHARGE_SETPOINT_ENTITY):
                return 0.0  # neither direction (standby): nothing flows
            return abs(value)
        value = read(self.hass, self._c(CONF_SETPOINT_ENTITY), "power")
        if value is None:
            return None
        return -value if self._c(CONF_SETPOINT_INVERT) else value

    def reading(self) -> BatteryReading:
        cap = read(self.hass, self._c(CONF_CAPACITY_ENTITY), "energy") or as_float(self._c(CONF_CAPACITY_KWH))
        min_soc = read(self.hass, self._c(CONF_MIN_SOC_ENTITY))
        max_soc = read(self.hass, self._c(CONF_MAX_SOC_ENTITY))
        # a configured minimum is a floor on top of the device's own limit
        min_soc = max(as_float(self._c(CONF_MIN_SOC)) or 0.0, min_soc or 0.0)
        max_soc = min(as_float(self._c(CONF_MAX_SOC)) or 100.0, max_soc if max_soc is not None else 100.0)
        max_ch = as_float(self._c(CONF_MAX_CHARGE_W)) or 0.0
        max_dis = as_float(self._c(CONF_MAX_DISCHARGE_W)) or 0.0
        for discharge in (False, True):
            ent = self._setpoint_entity(discharge) or ""
            sp = self.hass.states.get(ent)
            if sp is None:
                continue
            scale = self._kw_scale(ent)  # a number in kW has its limits in kW
            if self._c(CONF_CONTROL_TYPE) == CONTROL_DIRECTION:
                attr_max = as_float(sp.attributes.get("max"))  # a magnitude per direction
                top = attr_max * scale if attr_max else None
            else:
                # one signed number: charging takes the positive side, discharging the negative one (the other
                # way round when inverted); a side the number cannot reach is a limit of 0 W
                invert = bool(self._c(CONF_SETPOINT_INVERT))
                use_min = discharge != invert
                edge = as_float(sp.attributes.get("min" if use_min else "max"))
                top = None if edge is None else max(0.0, -edge if use_min else edge) * scale
            if top is not None and discharge:
                max_dis = min(max_dis, top)
            elif top is not None:
                max_ch = min(max_ch, top)
        return BatteryReading(
            soc=read(self.hass, self._c(CONF_SOC_ENTITY)),
            capacity_kwh=cap,
            min_soc=min_soc,
            max_soc=max_soc,
            power_w=self.measured_power(),
            setpoint_w=self.current_setpoint(),
            max_charge_w=max_ch,
            max_discharge_w=max_dis,
        )

    # ----------------------------------------------------------------- write
    async def _call(self, domain: str, service: str, data: dict) -> None:
        await call_service(self.hass, domain, service, data, blocking=True)

    def _kw_scale(self, entity: str | None) -> float:
        """1000 for a number in kW (its values and limits are in kW), else 1."""
        state = self.hass.states.get(entity or "")
        unit = str(state.attributes.get("unit_of_measurement") or "") if state is not None else ""
        return 1000.0 if unit.strip().lower() == "kw" else 1.0

    async def _write_number(self, value: float, entity: str | None = None) -> None:
        """Write ``value`` W, in the unit of the number (W, or kW)."""
        entity = entity or self._c(CONF_SETPOINT_ENTITY)
        domain = entity.split(".", 1)[0]
        scale = self._kw_scale(entity)
        out = round(value / scale, 3) if scale != 1.0 else round(value)
        # within the number's own range: out of range is refused (number), or raises (input_number)
        state = self.hass.states.get(entity)
        if state is not None:
            lo, hi = as_float(state.attributes.get("min")), as_float(state.attributes.get("max"))
            if hi is not None:
                out = min(out, hi)
            if lo is not None:
                out = max(out, lo)
        await self._call(domain, "set_value", {"entity_id": entity, "value": out})

    async def async_set(self, watts: float, force: bool = False) -> bool:
        """Write a signed setpoint (+ charge). Returns True when something was written."""
        if not self._c(CONF_SETPOINT_ENTITY):
            return False
        now = time.monotonic()
        watts = float(round(watts))
        async with self._lock:
            current = self.current_setpoint()
            reference = current if current is not None else self._last_written
            delta = float(self._c(CONF_WRITE_MIN_DELTA_W) or 0)
            interval = float(self._c(CONF_WRITE_MIN_INTERVAL_S) or 0)
            # the first write after a start always goes out: the entity may show a value the device no longer
            # (or not yet) runs, e.g. 0 W after a restart while it still charges at the last power
            if not force:
                if (self._last_written is not None and reference is not None and abs(watts - reference) < delta
                        and not (watts == 0 and reference != 0)):
                    return False
                if now - self._last_write_t < interval:
                    return False
            try:
                if self._c(CONF_CONTROL_TYPE) == CONTROL_DIRECTION:
                    await self._set_with_direction(watts, current)
                else:
                    value = -watts if self._c(CONF_SETPOINT_INVERT) else watts
                    await self._write_number(value)
            except Exception as err:  # noqa: BLE001 - any refusal (input_number raises vol.Invalid): try again later
                self.last_error = str(err)
                self._last_write_t = now  # the next try waits the normal interval, not every control step
                _LOGGER.warning("Writing battery setpoint failed: %s", err)
                return False
            self.last_error = None
            self._last_write_t = now
            self._last_written = watts
            return True

    async def _set_with_direction(self, watts: float, current: float | None) -> None:
        dir_entity = self._c(CONF_DIRECTION_ENTITY)
        want = self._c(CONF_DIRECTION_CHARGE) if watts >= 0 else self._c(CONF_DIRECTION_DISCHARGE)
        state = self.hass.states.get(dir_entity) if dir_entity else None
        if watts == 0:
            # stop: 0 W on every number the device has, also the discharge one when the direction stays on discharge
            for entity in dict.fromkeys([self._setpoint_entity(False), self._setpoint_entity(True)]):
                await self._write_number(0, entity)
            return
        if state is not None and state.state != want:
            if current is not None and current != 0:
                await self._write_number(0, self._setpoint_entity(current < 0))  # direction change: first 0 W
            # a select or an input_select
            await self._call(dir_entity.split(".", 1)[0], "select_option", {"entity_id": dir_entity, "option": want})
        await self._write_number(abs(watts), self._setpoint_entity(watts < 0))

    async def _select_mode(self, entity: str, option: str) -> None:
        """Put the mode entity on ``option``: a select, or a switch with on / off."""
        domain = entity.split(".", 1)[0]
        if domain in ("switch", "input_boolean"):
            await self._call(domain, "turn_on" if option == "on" else "turn_off", {"entity_id": entity})
        else:
            await self._call(domain, "select_option", {"entity_id": entity, "option": option})

    async def async_stop(self) -> None:
        await self.async_set(0.0, force=True)

    # ----------------------------------------------------------------- watchdog
    async def async_watchdog(self, now: float) -> str | None:
        """Keep the operating mode on the external-control option. Returns a log message."""
        entity, option = self._c(CONF_MODE_ENTITY), self._c(CONF_MODE_OPTION)
        if not entity or not option:
            return None
        state = self.hass.states.get(entity)
        if state is None or state.state in ("unavailable", "unknown"):
            return None
        if state.state == option:
            self._custom_since = None
            return None
        if self._custom_since is None:
            self._custom_since = now
            return None
        if now - self._custom_since < float(self._c(CONF_MODE_RESTORE_S) or 60) or now - self._last_restore_t < 300:
            return None
        self._last_restore_t = now
        try:
            await self._select_mode(entity, option)
        except Exception as err:  # noqa: BLE001 - also a timeout: tried again later
            return f"restore_failed: {err}"
        return f"restored {entity} from {state.state} to {option}"

    # ----------------------------------------------------------------- stall
    STALL_MIN_W = 200.0  # smaller requests are not checked

    async def async_check_runaway(self, now: float, setpoint: float, reading: BatteryReading) -> str | None:
        """Send the setpoint again when the battery does clearly more than asked, or the opposite.

        The entity can show the value HomeEMS wants while the device still runs an older one (after a restart, a
        lost command, an app or a schedule of the maker), so the normal "only write changes" rule would never
        correct it. Doing less than asked is the stall check's job (a full or empty battery cannot follow).
        """
        measured = reading.power_w
        runaway = measured is not None and (
            abs(measured) > abs(setpoint) + max(150.0, 0.3 * abs(setpoint))
            or (abs(setpoint) >= 50 and measured * setpoint < 0 and abs(measured) > 150.0)
        )
        if not runaway:
            self._runaway_since = None
            if measured is not None and self._runaway_backoff > 60.0 and abs(measured - setpoint) < 150.0:
                self._runaway_backoff = 60.0  # follows again
            return None
        if self._runaway_since is None:
            self._runaway_since = now
        if now - self._runaway_since < 45.0:
            return None
        if self._runaway_t is not None and now - self._runaway_t < self._runaway_backoff:
            return None
        if self._runaway_t is not None:
            self._runaway_backoff = min(900.0, self._runaway_backoff * 2)
        self._runaway_t = now
        await self.async_set(setpoint, force=True)
        return f"battery ran at {measured:.0f} W instead of {setpoint:.0f} W: sent {setpoint:.0f} W again"

    STALL_WARN_S = 600.0  # standing still this long with nothing to try: say so (once per stall)

    async def async_check_stall(self, now: float, setpoint: float, reading: BatteryReading) -> str | None:
        """Wake a battery that ignores a real setpoint. Returns a log message.

        With a kick option: select it, then the control mode again. Without one, a battery steered by a power plus a
        direction select gets the other direction for a moment and then its own again (an Anker SOLIX that fell
        into standby wakes up from that). With neither, a stall that lasts is reported once."""
        entity, option, kick = self._c(CONF_MODE_ENTITY), self._c(CONF_MODE_OPTION), self._c(CONF_STALL_OPTION)
        use_mode = bool(entity and option and kick and kick != option)
        dir_entity = self._c(CONF_DIRECTION_ENTITY) if self._c(CONF_CONTROL_TYPE) == CONTROL_DIRECTION else None
        charge, discharge = self._c(CONF_DIRECTION_CHARGE), self._c(CONF_DIRECTION_DISCHARGE)
        use_dir = not use_mode and bool(dir_entity and charge and discharge)
        state = self.hass.states.get(entity) if use_mode else None
        sign = 1 if setpoint > 0 else -1
        measured = reading.power_w
        stalled = (
            (not use_mode or (state is not None and state.state == option))
            and abs(setpoint) >= self.STALL_MIN_W and measured is not None
            and measured * sign < max(50.0, 0.1 * abs(setpoint))
            and reading.soc is not None
            and (reading.soc < reading.max_soc - 1 if sign > 0 else reading.soc > reading.min_soc + 1)
        )
        if not stalled or sign != self._stall_sign:
            if not stalled and self._last_kick_t is not None and measured is not None and abs(measured) >= self.STALL_MIN_W:
                self._kick_backoff = 300.0  # the battery follows again
            self._stall_since = now if stalled else None
            self._stall_sign = sign if stalled else 0
            self._stall_warned = False
            return None
        if not use_mode and not use_dir:
            if now - self._stall_since >= self.STALL_WARN_S and not getattr(self, "_stall_warned", False):
                self._stall_warned = True
                return (f"battery_stalled: the battery has stood still for {(now - self._stall_since) / 60:.0f} min "
                        f"although {setpoint:.0f} W is asked; set a kick option to let HomeEMS wake it")
            return None
        if now - self._stall_since < float(self._c(CONF_STALL_S) or 90):
            return None
        if self._last_kick_t is not None and now - self._last_kick_t < self._kick_backoff:
            return None
        if use_mode:
            options = state.attributes.get("options")
            if options and kick not in options:
                return f"stall_kick_unknown_option: {kick}"
        if self._last_kick_t is not None:
            self._kick_backoff = min(1800.0, self._kick_backoff * 2)
        self._last_kick_t = now
        self._stall_since = now
        try:
            if use_mode:
                await self._select_mode(entity, kick)
                await asyncio.sleep(2)
                await self._select_mode(entity, option)
            else:
                want, other = (charge, discharge) if sign > 0 else (discharge, charge)
                for entity_id in dict.fromkeys([self._setpoint_entity(False), self._setpoint_entity(True)]):
                    await self._write_number(0, entity_id)
                await self._select_mode(dir_entity, other)
                await asyncio.sleep(2)
                await self._select_mode(dir_entity, want)
        except Exception as err:  # noqa: BLE001 - also a timeout
            if use_mode:  # never leave the battery in the kick option
                try:
                    await self._select_mode(entity, option)
                except Exception:  # noqa: BLE001 - the watchdog restores it
                    pass
            return f"stall_kick_failed: {err}"
        self._custom_since = None
        await self.async_set(setpoint, force=True)
        if use_mode:
            return f"battery stood still at {setpoint:.0f} W: selected {kick} and {option} again"
        return f"battery stood still at {setpoint:.0f} W: switched its direction to {other} and back to {want}"
