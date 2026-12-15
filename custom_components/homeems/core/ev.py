"""Electric vehicle: SOC estimation, charge planning and charge-current control."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
import math
import re

from .measurement import PeakHold
from .timeline import Slot

# ---------------------------------------------------------------------------
# SOC estimation
# ---------------------------------------------------------------------------


@dataclass
class SocEstimator:
    """Estimate the vehicle SOC between real readings.

    Many cars only report their SOC when they wake up, not while charging.
    The estimate starts from the last real reading (the *anchor*) and adds the
    energy the charger delivered since then:

    ``soc = anchor_soc + delivered_kwh * efficiency / capacity_kwh * 100``

    A new real reading (a value different from the anchor, or any reading
    reported after the anchor when ``trust_every_report``) becomes the new
    anchor. The charger energy comes from a cumulative meter (kWh) when
    available; otherwise power is integrated.
    """

    capacity_kwh: float
    efficiency: float = 0.9
    anchor_soc: float | None = None
    anchor_t: float | None = None
    anchor_meter_kwh: float | None = None
    integrated_kwh: float = 0.0
    last_meter_kwh: float | None = None
    _last_power_t: float | None = None
    _last_power_w: float = 0.0
    trust_every_report: bool = False
    manual_anchor: bool = False  # the anchor was entered by hand: it holds while the car stays plugged in

    def reading(self, t: float, soc: float | None, reported_t: float | None = None) -> None:
        """A SOC value from the car (``reported_t`` = when the car reported it)."""
        if soc is None or not (0 <= soc <= 100):
            return
        rt = reported_t if reported_t is not None else t
        new_value = self.anchor_soc is None or abs(soc - self.anchor_soc) >= 0.5
        newer = self.anchor_t is None or rt > self.anchor_t + 1
        if new_value or (self.trust_every_report and newer):
            self.anchor_soc = soc
            self.anchor_t = rt
            self.anchor_meter_kwh = self.last_meter_kwh
            self.integrated_kwh = 0.0
            self.manual_anchor = False

    def manual(self, t: float, soc: float) -> None:
        """User-entered SOC (for cars without any SOC sensor)."""
        self.anchor_soc = max(0.0, min(100.0, soc))
        self.anchor_t = t
        self.anchor_meter_kwh = self.last_meter_kwh
        self.integrated_kwh = 0.0
        self.manual_anchor = True

    def forget_manual(self) -> bool:
        """The car was unplugged: a state of charge entered by hand no longer says anything (the car is driven).
        Returns True when one was forgotten; a reading from the car stays."""
        if not self.manual_anchor:
            return False
        self.anchor_soc = self.anchor_t = self.anchor_meter_kwh = None
        self.integrated_kwh = 0.0
        self.manual_anchor = False
        return True

    def meter(self, kwh: float | None) -> None:
        """Cumulative charger energy (kWh). Resets (lower values) are handled."""
        if kwh is None:
            return
        if self.last_meter_kwh is not None and kwh < self.last_meter_kwh - 1e-6:
            if kwh > self.last_meter_kwh * 0.5:
                # a small dip (some chargers' meters read a little low for a moment, then go on): not a reset, and
                # taking it as one would count the whole meter again
                return
            # counter reset (e.g. a per-session counter): bank what we had
            if self.anchor_meter_kwh is not None:
                self.integrated_kwh += self.last_meter_kwh - self.anchor_meter_kwh
            self.anchor_meter_kwh = 0.0 if kwh >= 0 else None
        if self.anchor_meter_kwh is None and self.anchor_soc is not None:
            self.anchor_meter_kwh = kwh
        self.last_meter_kwh = kwh

    def idle_meter(self, kwh: float | None) -> None:
        """The charger's meter while another car charges: follow it without counting it for this car."""
        if kwh is None:
            return
        last = self.last_meter_kwh
        if last is not None and kwh < last - 1e-6 and kwh > last * 0.5:
            return  # a dip, see meter()
        if self.anchor_meter_kwh is not None and last is not None:
            self.anchor_meter_kwh += kwh - last  # what it counted stays the same
        self.last_meter_kwh = kwh
        self._last_power_t = None  # nothing integrated over the time it was away

    def power(self, t: float, watts: float | None) -> None:
        """Charger power, integrated when no energy meter is used."""
        if watts is None:
            return
        if self._last_power_t is not None and self.last_meter_kwh is None:
            dt = max(0.0, min(900.0, t - self._last_power_t))  # longer gaps: no data, do not guess
            self.integrated_kwh += max(0.0, self._last_power_w) * dt / 3_600_000
        self._last_power_t = t
        self._last_power_w = watts

    @property
    def delivered_kwh(self) -> float:
        delivered = self.integrated_kwh
        if self.last_meter_kwh is not None and self.anchor_meter_kwh is not None:
            delivered += max(0.0, self.last_meter_kwh - self.anchor_meter_kwh)
        return delivered

    @property
    def soc(self) -> float | None:
        if self.anchor_soc is None or self.capacity_kwh <= 0:
            return None
        added = self.delivered_kwh * self.efficiency / self.capacity_kwh * 100
        return max(0.0, min(100.0, self.anchor_soc + added))

    @property
    def estimated(self) -> bool:
        return self.delivered_kwh > 0.01

    def to_dict(self) -> dict:
        return {
            "anchor_soc": self.anchor_soc, "anchor_t": self.anchor_t,
            "anchor_meter_kwh": self.anchor_meter_kwh, "integrated_kwh": self.integrated_kwh,
            "last_meter_kwh": self.last_meter_kwh, "manual_anchor": self.manual_anchor,
        }

    def restore(self, data: dict) -> None:
        for key in ("anchor_soc", "anchor_t", "anchor_meter_kwh", "integrated_kwh", "last_meter_kwh", "manual_anchor"):
            if key in data and data[key] is not None:
                setattr(self, key, data[key])


# ---------------------------------------------------------------------------
# Charge planning
# ---------------------------------------------------------------------------

EV_MODE_OFF = "off"
EV_MODE_SOLAR = "solar"
EV_MODE_MIN_SOLAR = "min_solar"  # retired: a stored one becomes smart
EV_MODE_NORMAL = "normal"
EV_MODE_FAST = "fast"
EV_MODE_SMART = "smart"
EV_MODES = [EV_MODE_OFF, EV_MODE_SOLAR, EV_MODE_NORMAL, EV_MODE_FAST, EV_MODE_SMART]


def vehicle_tags(value: object) -> list[str]:
    """The tags of a car: a list (as the settings keep it now), or one text, perhaps several split by commas."""
    items = value if isinstance(value, (list, tuple)) else re.split(r"[,;\n]", str(value or ""))
    out: list[str] = []
    for t in items:
        t = str(t).strip()
        if t and t not in out:
            out.append(t)
    return out


@dataclass(slots=True)
class EVPlanRequest:
    energy_kwh: float  # energy to deliver from the grid/solar (AC side)
    deadline: float | None  # departure time (epoch s); None = no deadline
    min_power_w: float
    max_power_w: float
    solar_only: bool = False
    price_cap: float | None = None  # never charge from the grid above this import price (sun always counts)


@dataclass
class EVPlan:
    valid: bool
    reason: str | None = None
    power_by_slot: list[float] = field(default_factory=list)
    energy_kwh: float = 0.0
    shortfall_kwh: float = 0.0
    cost: float = 0.0

    def power_at(self, slots: Sequence[Slot], ts: float) -> float:
        for s, p in zip(slots, self.power_by_slot):
            if s.start <= ts < s.end:
                return p
        return 0.0


def _under_cap(s: Slot, req: EVPlanRequest) -> bool:
    return req.price_cap is None or s.import_price <= req.price_cap


def plan_ev(slots: Sequence[Slot], req: EVPlanRequest, max_import_w: float) -> EVPlan:
    """Cheapest slots before the deadline that deliver ``energy_kwh``.

    Per slot the charger can use what the connection leaves after the other
    loads. Expected solar surplus is used first (valued at the export price
    it would otherwise earn), then the cheapest grid slots; the last slot is
    filled partially. A charger cannot run below ``min_power_w``.
    """
    n = len(slots)
    power = [0.0] * n
    if req.energy_kwh <= 0.01:
        return EVPlan(True, None, power, 0.0, 0.0)
    options: list[tuple[float, int, float]] = []  # (price per kWh, slot index, max W)
    for k, s in enumerate(slots):
        if req.deadline is not None and s.start >= req.deadline:
            continue
        h_end = min(s.end, req.deadline) if req.deadline is not None else s.end
        if h_end <= s.start:
            continue
        other = s.load_w + s.fixed_load_w
        room = max(0.0, max_import_w - other + s.solar_w)
        cap = min(req.max_power_w, room) * (h_end - s.start) / (s.end - s.start)
        if cap < req.min_power_w * 0.999:
            continue
        surplus = max(0.0, s.solar_w - other)
        if surplus >= req.min_power_w:
            options.append((s.export_price, k, min(cap, surplus)))
            if not req.solar_only and cap > surplus and _under_cap(s, req):
                options.append((s.import_price, k, cap - surplus))
        elif not req.solar_only and _under_cap(s, req):
            options.append((s.import_price, k, cap))
    options.sort(key=lambda o: (o[0], slots[o[1]].start))
    remaining = req.energy_kwh
    cost = 0.0
    for price, k, cap_w in options:
        if remaining <= 1e-6:
            break
        h = slots[k].hours
        add_w = min(cap_w, remaining / h * 1000)
        if power[k] + add_w < req.min_power_w:
            add_w = min(cap_w, req.min_power_w - power[k])
        if add_w <= 0:
            continue
        power[k] += add_w
        kwh = add_w * h / 1000
        remaining -= kwh
        cost += kwh * price
    short = max(0.0, remaining)
    # what does not fit before the departure: should the car still be there, it goes on charging right after it
    if short > 0.01 and req.deadline is not None and not req.solar_only:
        for k, s in enumerate(slots):
            if remaining <= 1e-6:
                break
            if s.end <= req.deadline or not _under_cap(s, req):
                continue
            start = max(s.start, req.deadline)
            room = max(0.0, max_import_w - s.load_w - s.fixed_load_w + s.solar_w)
            cap = min(req.max_power_w, room) * (s.end - start) / (s.end - s.start) - power[k]
            if cap < req.min_power_w * 0.999:
                continue
            add_w = min(cap, max(req.min_power_w, remaining / s.hours * 1000))
            power[k] += add_w
            kwh = add_w * s.hours / 1000
            remaining -= kwh
            cost += kwh * s.import_price
    delivered = req.energy_kwh - max(0.0, remaining)
    return EVPlan(True, None, power, delivered, short, cost)


# ---------------------------------------------------------------------------
# Real-time charge-current control
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class ChargerLimits:
    phases: int = 1
    min_current_a: float = 6.0
    max_current_a: float = 16.0
    voltage: float = 230.0
    current_step_a: float = 1.0


@dataclass(slots=True)
class CurrentControlConfig:
    """Tuning of the charge-current controller.

    ``safety_band_a``: when the free current on a phase is within this band
    of the limit, the controller treats the situation as "close to the limit".
    ``upscale_delay_s``: increase the current only after the load has stayed
    out of the safety band for this long (stops following an induction hob
    that switches on and off). ``response_s``: how long the charger needs to
    reach a new current; no new decision upwards within this time.
    ``max_up_step_a``: largest increase per decision.
    """

    safety_band_a: float = 2.0
    upscale_delay_s: float = 120.0
    response_s: float = 15.0
    max_up_step_a: float = 2.0
    start_delay_s: float = 60.0
    stop_delay_s: float = 300.0
    solar_start_margin_w: float = 0.0


@dataclass
class CurrentController:
    """Decide the charge current from the free current per phase.

    The free current that counts is the **lowest** seen during the last
    ``upscale_delay_s`` (peak-hold of the other loads). Decreases happen
    immediately when needed; increases are slow and step-limited. Below the
    minimum current the charger pauses (with a delay against flapping).
    """

    limits: ChargerLimits
    config: CurrentControlConfig
    current_a: float = 0.0
    last_change_t: float = -1e9
    last_tight_t: float = -1e9
    below_min_since: float | None = None
    above_min_since: float | None = None
    grid_limited: bool = False  # below what the mode wants because of the grid connection (or waiting after it)
    up_at: float | None = None  # when it may go up again (None: not limited, or no room yet at all)
    want_a: float = 0.0  # what the mode wants, within the charger's minimum and maximum (what it would charge at)
    _load_peak: PeakHold = field(init=False)

    def __post_init__(self) -> None:
        self._load_peak = PeakHold(self.config.upscale_delay_s)

    def _round(self, amps: float) -> float:
        st = self.limits.current_step_a or 1.0
        return math.floor(amps / st + 1e-9) * st

    def step(
        self,
        now: float,
        free_a: float,
        wanted_a: float,
        charger_a_measured: float | None = None,
    ) -> float:
        """New current (A, 0 = pause).

        ``free_a``: current the charger could use **in addition to the other
        loads** right now, on its worst phase (limit - other loads), i.e. it
        already excludes what the charger itself draws.
        ``wanted_a``: what the mode wants (max for fast/normal, surplus for
        solar, plan for smart), before connection limits.
        """
        c, lim = self.config, self.limits
        cur = self.current_a
        # lowest free current in the window = highest load of the others
        self._load_peak.add(now, -free_a)
        peak = self._load_peak.value(now)
        worst_free = free_a if peak is None else min(free_a, -peak)
        # "tight": the remaining margin (with the charger running) is inside the safety band
        if free_a - cur < c.safety_band_a:
            self.last_tight_t = now
        calm = now - self.last_tight_t >= c.upscale_delay_s
        settled = now - self.last_change_t >= c.response_s
        target = max(0.0, min(wanted_a, lim.max_current_a))

        safety_cut = cur > free_a + 1e-9
        if safety_cut:
            new = self._round(max(0.0, free_a))  # protection: down immediately
        elif target < cur:
            new = self._round(target)  # the mode wants less
        elif calm and settled:
            new = max(cur, self._round(min(target, worst_free, cur + c.max_up_step_a if cur > 0 else target)))
        else:
            new = cur

        if new < lim.min_current_a:
            self.above_min_since = None
            if cur >= lim.min_current_a and not safety_cut and target > 0 and free_a >= lim.min_current_a:
                # e.g. less sun: keep the minimum for a while before pausing
                if self.below_min_since is None:
                    self.below_min_since = now
                new = 0.0 if now - self.below_min_since >= c.stop_delay_s else lim.min_current_a
            else:
                new = 0.0
                self.below_min_since = None
        else:
            self.below_min_since = None
            if cur < lim.min_current_a:
                # starting: needs room for the minimum for ``start_delay_s`` and a calm grid
                if self.above_min_since is None:
                    self.above_min_since = now
                if now - self.above_min_since < c.start_delay_s or not calm:
                    new = 0.0
                else:
                    new = max(lim.min_current_a, min(new, lim.min_current_a + c.max_up_step_a))
                    if new > free_a:
                        new = 0.0
        if new != cur:
            self.last_change_t = now
        self.current_a = new
        # why it is below what the mode wants, and when it may go up: the connection (now, or the calm time after it)
        want = self._round(min(target, lim.max_current_a))
        self.want_a = want
        self.grid_limited = new < want - 1e-6 and (safety_cut or worst_free < want - 1e-6 or not calm)
        self.up_at = None
        # room now (the held peak of the others clears with the calm time); still tight (the house takes so much that
        # the margin is inside the safety band): no time, it waits for the house to use less
        if self.grid_limited and self.last_tight_t < now and free_a > new + 0.5 and free_a >= lim.min_current_a:
            t = max(now, self.last_tight_t + c.upscale_delay_s, self.last_change_t + c.response_s)
            if new < lim.min_current_a and self.above_min_since is not None:
                t = max(t, self.above_min_since + c.start_delay_s)
            self.up_at = t
        return new

    def amps_for_power(self, watts: float) -> float:
        return max(0.0, watts) / (self.limits.voltage * self.limits.phases)

    def power_for_amps(self, amps: float) -> float:
        return amps * self.limits.voltage * self.limits.phases


@dataclass
class ReactionLearner:
    """How long after a current change the charger's own power meter shows it (s), learned during normal control.

    It includes the charger's and the car's reaction and how often the meter reports: the time the control has to
    wait before it can judge its last step. ``value`` is the upper quarter of the last results (None: too few).
    """

    samples: list[float] = field(default_factory=list)
    pending: tuple[float, float, float] | None = None  # (sent, power before, expected change) in s, W, W
    keep: int = 8
    timeout_s: float = 60.0
    min_change_w: float = 300.0

    def sent(self, t: float, power_w: float | None, change_w: float) -> None:
        """A new current was sent while charging; ``change_w``: the change in power it should give."""
        if power_w is None or abs(change_w) < self.min_change_w:
            self.pending = None
            return
        self.pending = (t, power_w, change_w)

    def seen(self, t: float, power_w: float | None) -> None:
        """The charger's power now: the first time it moved half the expected change, the time it took is kept."""
        if self.pending is None or power_w is None:
            return
        t0, p0, change = self.pending
        if t - t0 > self.timeout_s:
            self.pending = None  # the car did not follow (full, limited by the car itself): no result
            return
        if (power_w - p0) / change >= 0.5:
            self.samples = (self.samples + [round(t - t0, 1)])[-self.keep:]
            self.pending = None

    @property
    def value(self) -> float | None:
        if len(self.samples) < 3:
            return None
        s = sorted(self.samples)
        return s[min(len(s) - 1, int(0.75 * len(s)))]

    def to_dict(self) -> dict:
        return {"samples": self.samples}

    def restore(self, data: dict) -> None:
        self.samples = [float(x) for x in (data or {}).get("samples", []) if isinstance(x, (int, float))][-self.keep:]
