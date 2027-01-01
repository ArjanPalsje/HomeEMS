"""A charger that lets the car give power back (V2H, V2G): the control of one charger.

The planner says when (``core/v2x.py``); here that becomes a discharge power, kept safe: only on smart charging with a
car plugged in whose state of charge is known, never below its minimum, always over a stop between charging and
giving, and off at once when the plan, the grid meter, the car or the user no longer allows it. A charger that does not
do what was asked (its power never goes below zero) is stopped and left alone for a while.
"""

from __future__ import annotations

from functools import partial
import logging
import time
from typing import TYPE_CHECKING, Any

from homeassistant.util import dt as dt_util

from .adapters.charger import CHARGING_W
from .const import (
    CONF_V2X_EFFICIENCY, CONF_V2X_MARGIN, CONF_V2X_MAX_W, CONF_V2X_MIN_SOC, CONF_V2X_MODE, CONF_V2X_WEAR,
    CONF_VEHICLE_V2X, CONF_VEHICLE_V2X_MIN_SOC, V2X_GRID, V2X_OFF,
)
from .core.ev import EV_MODE_SMART
from .core.v2x import V2XSpec, give_now_w

if TYPE_CHECKING:
    from .runtime import HomeEMSRuntime
    from .parts.common import ChargerRuntime

_LOGGER = logging.getLogger(__name__)

NO_ANSWER_S = 90.0  # asked to give, and its power shows nothing of it
BLOCK_S = 1800.0  # then left alone this long
WRONG_WAY_S = 20.0  # asked to give, and it charges
STOP_RETRY_S = 15.0
MIN_GAP_S = 60.0  # between a stop and the next start


def v2x_on(conf: dict[str, Any]) -> bool:
    return (conf.get(CONF_V2X_MODE) or V2X_OFF) != V2X_OFF


class ChargerV2X:
    """What one charger's car gives back."""

    def __init__(self, rt: HomeEMSRuntime, ch: ChargerRuntime) -> None:
        self.rt, self.ch, self.conf = rt, ch, ch.conf
        self.enabled = True  # the switch on the dashboard
        self.planned: list[tuple[float, float, float]] = []  # (start, end, W)
        self.planned_kwh = self.planned_saving = 0.0
        self.want_w = 0.0  # what it should give now
        self.export_w = 0.0  # the part meant for the grid
        self.reason = "waiting"  # why it does (not) give now
        self.hold: tuple[float, float, float] | None = None  # the planned quarter it gives in: a new plan lets it end
        self.started_t = 0.0
        self.stopped_t = -1e9
        self.blocked_until = 0.0
        self.fault: str | None = None
        self._stop_t = -1e9
        self.instead_of: str | None = None  # while it gives power: why the car is not charged
        self._meter_t: float | None = None
        self._meter_w = 0.0
        self._house_w: float | None = None
        self.day: str | None = None
        self.kwh_today = self.value_today = 0.0
        self.kwh_total = self.value_total = 0.0

    # ------------------------------------------------------------- limits
    @property
    def sells(self) -> bool:
        return self.conf.get(CONF_V2X_MODE) == V2X_GRID

    @property
    def power_w(self) -> float:
        """What the car gives now (measured)."""
        return max(0.0, -(self.ch.adapter.power_w() or 0.0))

    @property
    def giving(self) -> bool:
        return self.ch.adapter.discharging

    def min_soc(self) -> float:
        car = self.ch.car
        own = car.conf.get(CONF_VEHICLE_V2X_MIN_SOC) if car is not None else None
        base = float(own if own is not None else self.conf.get(CONF_V2X_MIN_SOC) or 0)
        return max(base, float(self.ch.min_soc or 0))

    def not_now(self) -> str | None:
        """Why the car may not give at all now (None: it may)."""
        ch = self.ch
        if not self.enabled:
            return "switched_off"
        if self.rt.profiles.no_v2x:
            return "profile"
        if ch.mode != EV_MODE_SMART:
            return "not_smart"
        if not ch.connected:
            return "not_connected"
        if ch.paused:
            return "paused"
        if ch.car is None and self.rt._cars_of(ch):  # noqa: SLF001
            return "car_unknown"
        if ch.car is not None and not ch.car.conf.get(CONF_VEHICLE_V2X, True):
            return "car_not_allowed"
        if ch.soc.soc is None:
            return "soc_unknown"
        if ch.charge_on or ch.overdue:
            return "charging_first"
        if time.time() < self.blocked_until:
            return self.fault or "blocked"
        return None

    def spec(self) -> V2XSpec | None:
        """For the planner; None: nothing to plan."""
        ch = self.ch
        if self.not_now() is not None or ch.soc.capacity_kwh <= 0:
            return None
        volts = self.rt._voltage()  # noqa: SLF001
        return V2XSpec(
            max_w=float(self.conf.get(CONF_V2X_MAX_W) or 0), soc=ch.soc.soc, min_soc=self.min_soc(),
            goal_soc=ch.goal_soc, capacity_kwh=ch.soc.capacity_kwh, charge_efficiency=ch.soc.efficiency,
            discharge_efficiency=float(self.conf.get(CONF_V2X_EFFICIENCY) or 0.9), export=self.sells,
            cost_kwh=float(self.conf.get(CONF_V2X_MARGIN) or 0) + float(self.conf.get(CONF_V2X_WEAR) or 0),
            phases_max_w=self.rt.grid.limit_a * volts * ch.phases)

    def apply_plan(self, slots, plan) -> None:
        self.planned = [] if plan is None else [(s.start, s.end, w) for s, w in zip(slots, plan.power_w) if w > 0]
        self.planned_kwh = 0.0 if plan is None else plan.kwh
        self.planned_saving = 0.0 if plan is None else plan.saving

    # ------------------------------------------------------------- the power now
    def decide(self, now: float, grid_w: float, battery_w: float, phase_i: list[float]) -> float:
        """What it should give now (W); 0: nothing. Called when the car is not to charge now."""
        self.want_w = self.export_w = 0.0
        why = self.not_now()
        if why is not None:
            self.reason, self.hold = why, None
            return 0.0
        slot = next(((s, e, w) for s, e, w in self.planned if s <= now < e), None)
        if slot is not None:
            self.hold = slot
        elif self.hold is not None and self.giving and self.hold[0] <= now < self.hold[1]:
            slot = self.hold
        else:
            self.hold = None
        if slot is None:
            self.reason = "waiting"
            return 0.0
        rt, ch = self.rt, self.ch
        if ch.soc.soc <= self.min_soc() + (0.0 if self.giving else 1.0):
            self.reason, self.hold = "min_soc", None
            return 0.0
        if rt.import_price is None or (self.sells and rt.export_price is None):
            self.reason = "price_unknown"
            return 0.0
        gives = self.power_w
        # what the house takes: not the other cars (one car does not charge another), nor what the battery stores
        # (nor this car's own charging: a charger that goes the wrong way would be asked for ever more)
        cars = sum(max(0.0, c.adapter.power_w() or 0.0) for c in rt.chargers.values())
        house = grid_w - battery_w + gives - cars
        self._house_w = house if self._house_w is None else self._house_w + 0.5 * (house - self._house_w)
        want = give_now_w(slot[2], float(self.conf.get(CONF_V2X_MAX_W) or 0), min(house, self._house_w), self.sells
                          and (rt.export_price or 0) > 0, rt.grid.max_export_w, gives)
        # never more to the grid on a phase than its fuse carries
        volts, n = rt._voltage(), len(phase_i)  # noqa: SLF001
        if n:
            room = rt.grid.limit_a
            if n == 1 or (rt.phases_measured and rt._phase_sign.signed):  # noqa: SLF001
                own_a = gives / (volts * ch.phases)  # with what the house takes on them (what the car gives is in there)
                room += min(phase_i[p] + own_a for p in range(n) if rt._charger_on_phase(ch, p, n))  # noqa: SLF001
            else:
                # the phases are a guess, or their meters do not show the direction: perhaps the house takes nothing there,
                # and what goes to the grid besides the car (the sun, a battery) all goes out there
                # (spread over the phases only when that was chosen)
                room += min(0.0, grid_w + gives) / (volts * (n if rt._phase_even() else 1))  # noqa: SLF001
            want = min(want, max(0.0, room) * volts * ch.phases)
        self.want_w = want = ch.adapter.discharge_step(want, volts * ch.phases)
        self.export_w = max(0.0, want - max(0.0, house))
        self.reason = "giving" if want > 0 else "no_house_use"
        return want

    async def step(self, now: float, amps: float) -> bool:
        """Before every command to the charger: True when this one is the car giving power (or stopping that), so the
        charging command waits. Charging and giving never follow each other without a confirmed stop."""
        ch, ad = self.ch, self.ch.adapter
        key = f"charger:{ch.subentry_id}"
        want = self.want_w if amps <= 0 else 0.0
        power = ad.power_w()
        if not ad.discharging:
            if power is not None and power < -CHARGING_W:
                # it gives power nobody asked for (a restart of Home Assistant, a stop that did not take)
                await self._stop(now)
                return True
            if want <= 0:
                return False
            if ch.current_a > 0 or power is None or power > CHARGING_W or now - self.stopped_t < MIN_GAP_S:
                return False  # first the charging stops (the normal way), and is seen to
            self.rt._write_release(key)  # noqa: SLF001
            self.started_t, self.fault = now, None
            await self._send(want)
            return True
        ch.current_a = 0.0
        if want > 0 and now - self.started_t > WRONG_WAY_S and (power or 0.0) > CHARGING_W:
            self._block(now, "v2x_charges")
            want = 0.0
        elif want > 500 and now - self.started_t > NO_ANSWER_S and (power is None or power > -100):
            self._block(now, "v2x_no_answer")
            want = 0.0
        if want <= 0:
            await self._stop(now)
            return True
        await self._send(want)
        return True

    async def _send(self, watts: float) -> None:
        ch = self.ch
        volts = self.rt._voltage() * ch.phases  # noqa: SLF001
        ch.adapter.discharging = True  # from here on it must be stopped, also when a part of the start failed
        await self.rt._write_latest(f"charger:{ch.subentry_id}", partial(ch.adapter.async_discharge, watts, volts))  # noqa: SLF001

    async def _stop(self, now: float) -> None:
        if now - self._stop_t < STOP_RETRY_S:
            return
        self._stop_t = now
        done = await self.rt._write_latest(  # noqa: SLF001
            f"charger:{self.ch.subentry_id}", self.ch.adapter.async_stop_discharge)
        self.stopped_t = now
        if done is False:
            self.ch.limitation = "write_failed"

    def _block(self, now: float, fault: str) -> None:
        if self.fault != fault:
            _LOGGER.warning("%s does not give power as asked (%s): not tried again for half an hour", self.ch.name, fault)
        self.fault, self.blocked_until = fault, now + BLOCK_S
        self.rt.request_replan()

    # ------------------------------------------------------------- what it gave
    def meter(self, now: float, grid_w: float) -> None:
        """Count the energy given and what it was worth: the house's part at the import price, the rest as sold."""
        day = dt_util.as_local(dt_util.utc_from_timestamp(now)).date().isoformat()
        if day != self.day:
            self.day, self.kwh_today, self.value_today = day, 0.0, 0.0
        if self._meter_t is not None and self._meter_w > 0:
            kwh = self._meter_w * min(60.0, max(0.0, now - self._meter_t)) / 3_600_000
            sold = min(1.0, max(0.0, -grid_w) / self._meter_w)
            value = kwh * ((1 - sold) * (self.rt.import_price or 0.0) + sold * (self.rt.export_price or 0.0))
            self.kwh_today += kwh
            self.kwh_total += kwh
            self.value_today += value
            self.value_total += value
        self._meter_t, self._meter_w = now, self.power_w

    def info(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled, "sells": self.sells, "giving": self.giving, "power_w": round(self.power_w),
            "want_w": round(self.want_w), "reason": self.reason, "fault": self.fault, "min_soc": self.min_soc(),
            "planned_kwh": round(self.planned_kwh, 2), "planned_saving": round(self.planned_saving, 2),
            "next_start": self.planned[0][0] if self.planned else None,
            "kwh_today": round(self.kwh_today, 2), "value_today": round(self.value_today, 2),
            "kwh_total": round(self.kwh_total, 1), "value_total": round(self.value_total, 2),
        }

    def to_dict(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "day": self.day, "kwh_today": self.kwh_today, "value_today": self.value_today,
                "kwh_total": self.kwh_total, "value_total": self.value_total}

    def restore(self, data: dict[str, Any]) -> None:
        self.enabled = bool(data.get("enabled", True))
        self.day = data.get("day")
        for key in ("kwh_today", "value_today", "kwh_total", "value_total"):
            setattr(self, key, float(data.get(key) or 0.0))
