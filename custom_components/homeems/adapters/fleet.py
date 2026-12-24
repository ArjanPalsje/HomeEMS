"""Several home batteries that work as one.

:class:`BatteryFleet` has the interface of a :class:`~.battery.BatteryAdapter`, so the plan and the control see one
battery: the energy and the limits together, the states of charge weighed by capacity. A power asked of it is divided
over the batteries (see ``core/fleet_split``). A battery without a state of charge gets nothing until it is back, and
the others go on; one switched off for HomeEMS is left alone and not counted.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace
import time
from typing import Any

from homeassistant.core import HomeAssistant

from ..const import (
    CONF_AC_ENERGY, CONF_AC_POWER, CONF_BAT_CHARGE_ENERGY, CONF_BAT_DISCHARGE_ENERGY, CONF_BATTERY_CYCLES,
    CONF_BATTERY_DELAY_S, CONF_BATTERY_FAST_POWER, CONF_BATTERY_PHASE, CONF_BATTERY_POWER, CONF_BATTERY_PRICE,
    CONF_CAPACITY_ENTITY, CONF_CAPACITY_KWH, CONF_CHARGE_POWER, CONF_DISCHARGE_POWER, CONF_MAX_CHARGE_W,
    CONF_MAX_DISCHARGE_W, CONF_MEASURE_DELAY_S, CONF_RESPONSE_S, CONF_ROUNDTRIP_EFF, CONF_SETPOINT_ENTITY,
    CONF_SOC_ENTITY, CONF_WEAR_COST, DEFAULTS, roundtrip_setting,
)
from ..core.fleet_split import Unit, charge_room_w, guard_room_w, split
from . import as_float
from .battery import BatteryAdapter, BatteryReading, BatteryWriteResult, SocReading

SOC_GRACE_S = 120.0  # a battery's state of charge gone: its last one counts this long
SOC_STALE_S = 1800.0  # not reported again for this long: unknown
FLEET_KEY = "fleet"  # in the settings of the whole: the ids of the batteries

# measured or set per battery: the whole has none of its own
_OWN = (CONF_BATTERY_POWER, CONF_CHARGE_POWER, CONF_DISCHARGE_POWER, CONF_BATTERY_FAST_POWER, CONF_AC_POWER, CONF_AC_ENERGY,
        CONF_BAT_CHARGE_ENERGY, CONF_BAT_DISCHARGE_ENERGY, CONF_SOC_ENTITY, CONF_CAPACITY_ENTITY)


def _num(conf: dict, key: str) -> float:
    return as_float(conf.get(key, DEFAULTS.get(key))) or 0.0


@dataclass
class FleetMember:
    subentry_id: str
    name: str
    adapter: BatteryAdapter
    enabled: bool = True
    target_w: float = 0.0  # its part of the last power asked
    good: tuple[float, BatteryReading] | None = field(default=None, repr=False)  # last reading with a state of charge

    @property
    def conf(self) -> dict[str, Any]:
        return self.adapter.conf

    @property
    def phase(self) -> int | None:
        """Index of its phase; None: on all of them."""
        nr = int(as_float(self.conf.get(CONF_BATTERY_PHASE)) or 0)
        return None if nr == 0 else nr - 1

    def online(self) -> bool:
        st = self.adapter.hass.states.get(self.conf.get(CONF_SETPOINT_ENTITY) or "")
        return st is not None and (st.state != "unavailable" or st.domain == "script")


def merged_conf(members: list[FleetMember]) -> dict[str, Any]:
    """The settings of the whole: how it is used (selling, care mode, the car) as set for the first battery, what they
    can do together added up, the slowest answer."""
    first = members[0].conf
    out = {k: v for k, v in first.items() if k not in _OWN}
    caps = [max(0.1, _num(m.conf, CONF_CAPACITY_KWH)) for m in members]
    out[CONF_CAPACITY_KWH] = sum(caps)
    for key in (CONF_MAX_CHARGE_W, CONF_MAX_DISCHARGE_W):
        out[key] = sum(_num(m.conf, key) for m in members)
    for key in (CONF_RESPONSE_S, CONF_MEASURE_DELAY_S, CONF_BATTERY_DELAY_S):
        out[key] = max(_num(m.conf, key) for m in members)
    out[CONF_ROUNDTRIP_EFF] = sum(c * _num(roundtrip_setting(m.conf), CONF_ROUNDTRIP_EFF)
                                  for c, m in zip(caps, members)) / sum(caps)
    out[FLEET_KEY] = [m.subentry_id for m in members]
    return out


class BatteryFleet:
    channel = None  # the fast meters belong to one battery

    def __init__(self, hass: HomeAssistant, members: list[FleetMember]) -> None:
        self.hass = hass
        self.members = members
        self.conf = {**DEFAULTS, **merged_conf(members)}
        self.last_error: str | None = None
        self.last_result: BatteryWriteResult | None = None
        self.requested_w: float | None = None
        self.phase_room_w: list[float] | None = None  # what each phase takes for charging (W), set by the control
        self.guard: tuple[int, float] | None = None  # (phase, W) of the power asked that relieves a phase

    # ----------------------------------------------------------------- the batteries
    @property
    def used(self) -> list[FleetMember]:
        return [m for m in self.members if m.enabled]

    @property
    def reserve_soc(self) -> float:
        return self.members[0].adapter.reserve_soc

    @reserve_soc.setter
    def reserve_soc(self, value: float) -> None:
        for m in self.members:
            m.adapter.reserve_soc = value

    def entities(self) -> list[str]:
        return [e for m in self.members for e in m.adapter.entities()]

    def member_reading(self, m: FleetMember) -> BatteryReading:
        """Its reading, with the state of charge of a moment ago when it drops out shortly."""
        now = time.time()
        r = m.adapter.reading()
        if r.soc is not None and r.soc_received_at is not None and now - r.soc_received_at > SOC_STALE_S:
            r = replace(r, soc=None)
        if r.soc is not None:
            m.good = (now, r)
        elif m.good is not None and now - m.good[0] < SOC_GRACE_S:
            r = replace(r, soc=m.good[1].soc, soc_received_at=m.good[1].soc_received_at)
        return r

    def units(self, readings: list[BatteryReading] | None = None) -> list[Unit]:
        """Every battery for the division, in order."""
        out = []
        for i, m in enumerate(self.members):
            r = readings[i] if readings is not None else self.member_reading(m)
            out.append(Unit(r.soc or 0.0, r.min_soc, r.max_soc, r.capacity_kwh or 0.0, r.max_charge_w, r.max_discharge_w,
                            m.phase, abs(m.target_w) > 0, m.enabled and r.soc is not None and m.online()))
        return out

    def phase_shares(self, phases: int) -> list[float]:
        """How the charging is spread over the phases (together 1): as last divided, else by what each can charge."""
        w = [max(0.0, m.target_w) for m in self.used]
        if not sum(w):
            w = [max(1.0, _num(m.conf, CONF_MAX_CHARGE_W)) for m in self.used]
        out = [0.0] * phases
        for m, x in zip(self.used, w):
            for p in range(phases):
                if m.phase is None or phases == 1:
                    out[p] += x / phases
                elif min(m.phase, phases - 1) == p:
                    out[p] += x
        total = sum(out)
        return [x / total for x in out] if total else [1.0 / phases] * phases

    def phase_power_w(self, phases: int) -> list[float]:
        """The batteries' measured power on each phase (+ charging)."""
        out = [0.0] * phases
        for m in self.used:
            w = m.adapter.measured_power() or 0.0
            for p in range(phases):
                if m.phase is None or phases == 1:
                    out[p] += w / phases
                elif min(m.phase, phases - 1) == p:
                    out[p] += w
        return out

    def covers(self, phase: int, phases: int) -> bool:
        """A battery that can discharge now is on this phase."""
        return any(u.limit(False) > 0 and (u.phase is None or min(u.phase, phases - 1) == phase) for u in self.units())

    def charge_room_w(self, room_w: list[float]) -> float:
        return charge_room_w(self.units(), room_w)

    def guard_room_w(self, phase: int) -> float:
        return guard_room_w(self.units(), phase)

    def wear(self) -> tuple[float, str]:
        """What a kWh in or out costs in lifetime: each battery's own, weighed by capacity."""
        total = caps = 0.0
        src = "setting"
        for m in self.used or self.members:
            cap = m.adapter.reading().capacity_kwh or 0.0
            price, cycles = _num(m.conf, CONF_BATTERY_PRICE), _num(m.conf, CONF_BATTERY_CYCLES)
            if price > 0 and cycles > 0 and cap:
                cost, src = price / (2 * cycles * cap), "price"
            else:
                cost = _num(m.conf, CONF_WEAR_COST)
            total, caps = total + cost * max(0.1, cap), caps + max(0.1, cap)
        return total / caps, src

    def info(self) -> list[dict]:
        """Per battery, for the dashboard."""
        out = []
        for m in self.members:
            r = self.member_reading(m)
            out.append({"id": m.subentry_id, "name": m.name, "enabled": m.enabled, "online": m.online(), "soc": r.soc,
                        "power_w": r.power_w, "setpoint_w": m.target_w, "capacity_kwh": r.capacity_kwh,
                        "min_soc": r.min_soc, "max_soc": r.max_soc})
        return out

    # ----------------------------------------------------------------- read (as one battery)
    def measured_power(self) -> float | None:
        return self._power([m.adapter.measured_power() for m in self.used])

    def raw_power(self) -> float | None:
        return self._power([m.adapter.raw_power() for m in self.used])

    def _power(self, values: list[float | None]) -> float | None:
        """Together. One that is off the network does nothing HomeEMS can count on: 0; one that is there but does not
        measure its power leaves the sum unknown."""
        total, known = 0.0, False
        for m, w in zip(self.used, values):
            if w is not None:
                total, known = total + w, True
            elif m.online():
                return None
        return total if known else None

    def power_reported_at(self) -> float | None:
        ts = [t for m in self.used if (t := m.adapter.power_reported_at()) is not None]
        return max(ts) if ts else None

    def fast_power(self) -> float | None:
        return None

    def current_setpoint(self) -> float | None:
        values = [v for m in self.used if (v := m.adapter.current_setpoint()) is not None]
        return sum(values) if values else None

    def soc_reading(self) -> SocReading:
        r = self.reading()
        return SocReading(r.soc, r.soc, r.soc_received_at, "ok" if r.soc is not None else "unavailable")

    def nominal(self) -> BatteryReading:
        """With what they can do together over time, also of one that is full or empty now: for the plan."""
        return self.reading(nominal=True)

    def reading(self, nominal: bool = False) -> BatteryReading:
        rs = [self.member_reading(m) for m in self.members]
        units = self.units(rs)
        use = [(r, u) for r, u in zip(rs, units) if u.usable]
        power = self.measured_power()
        base = use or [(r, u) for r, u, m in zip(rs, units, self.members) if m.enabled] or list(zip(rs, units))
        cap = sum(max(0.0, r.capacity_kwh or 0.0) for r, _u in base)

        def mean(values: list[float]) -> float:
            w = [max(0.001, r.capacity_kwh or 0.0) for r, _u in base]
            return sum(a * b for a, b in zip(w, values)) / sum(w)

        lo, hi = mean([r.min_soc for r, _u in base]), mean([r.max_soc for r, _u in base])
        soc = mean([r.soc for r, _u in use]) if use else None
        charge, discharge = sum(u.limit(True) for _r, u in use), sum(u.limit(False) for _r, u in use)
        if soc is not None:  # one below its minimum must not hold back the energy in another, nor one above its maximum
            if discharge > 0:
                soc = max(soc, min(hi, lo + 0.5))
            if charge > 0:
                soc = min(soc, max(lo, hi - 0.5))
        if nominal:
            charge, discharge = sum(r.max_charge_w for r, _u in base), sum(r.max_discharge_w for r, _u in base)
        ts = [r.soc_received_at for r, _u in use if r.soc_received_at is not None]
        return BatteryReading(
            soc=soc, capacity_kwh=cap or None, min_soc=lo, max_soc=hi, power_w=power, setpoint_w=self.current_setpoint(),
            max_charge_w=charge, max_discharge_w=discharge, soc_received_at=max(ts) if ts else None,
            power_measured=power is not None, power_received_at=self.power_reported_at() if power is not None else None,
            requested_w=self.requested_w)

    # ----------------------------------------------------------------- write
    async def async_set(self, watts: float, force: bool = False) -> BatteryWriteResult:
        self.requested_w = watts = float(round(watts))
        phase, extra = self.guard or (None, 0.0)
        parts = split(watts, self.units(), self.phase_room_w, phase, extra) if watts or extra else [0.0] * len(self.members)
        return await self._send(watts, [(m, w) for m, w in zip(self.members, parts) if m.enabled and m.online()], force)

    async def async_stop(self) -> BatteryWriteResult:
        """Every battery HomeEMS uses, also one that does not answer: the result says so."""
        self.requested_w, self.guard = 0.0, None
        return await self._send(0.0, [(m, 0.0) for m in self.used], True)

    async def _send(self, watts: float, parts: list[tuple[FleetMember, float]], force: bool) -> BatteryWriteResult:
        for m, w in parts:
            m.target_w = float(round(w))
        done = await asyncio.gather(*(m.adapter.async_set(m.target_w, force=force) for m, _w in parts))
        res = BatteryWriteResult("ok", watts, steps=[s for r in done for s in r.steps])
        bad = [f"{m.name}: {r.reason}" for (m, _w), r in zip(parts, done) if r.status in ("failed", "partial")]
        if not parts:
            res.status, res.reason = "failed", "no_battery_available"
        elif bad:
            res.status = "failed" if all(r.status == "failed" for r in done) else "partial"
            res.reason = "; ".join(bad)
        elif all(r.status == "skipped" for r in done):
            res.status, res.reason = "skipped", done[0].reason
        self.last_result = res
        self.last_error = res.reason if bad or not parts else None
        return res

    async def async_enable(self, m: FleetMember, on: bool) -> None:
        """Use a battery or leave it alone; one that is let go is stopped first."""
        if m.enabled and not on:
            m.target_w = 0.0
            await m.adapter.async_stop()
        m.enabled = on

    # ----------------------------------------------------------------- watchdogs, each battery by its own part
    async def async_watchdog(self, now: float) -> str | None:
        return self._message([(m, await m.adapter.async_watchdog(now)) for m in self.used])

    async def async_check_runaway(self, now: float, setpoint: float, reading: BatteryReading) -> str | None:
        return self._message([(m, await m.adapter.async_check_runaway(now, m.target_w, m.adapter.reading()))
                              for m in self.used if m.online()])

    async def async_check_stall(self, now: float, setpoint: float, reading: BatteryReading) -> str | None:
        return self._message([(m, await m.adapter.async_check_stall(now, m.target_w, m.adapter.reading()))
                              for m in self.used if m.online()])

    @staticmethod
    def _message(rows: list[tuple[FleetMember, str | None]]) -> str | None:
        texts = [f"{m.name}: {msg}" for m, msg in rows if msg]
        return "; ".join(texts) or None
