"""Electric vehicle: SOC estimation, charge planning and charge-current control."""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import pairwise
import math
import re
from statistics import median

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

    Only a demonstrably new reading becomes the new anchor: with a report time,
    one reported after the anchor (a state of charge entered by hand included);
    without one, a value the car changed since it was last seen. An old reading
    can so never replace a newer anchor (an old 25 % from the car does not undo a
    60 % entered by hand). A car that was away (:meth:`left`) is read again with its first report since, also when it
    says the same as before the last charge.

    The charger energy comes from a cumulative meter (kWh) when there is one;
    otherwise power is integrated. While a meter that was seen is away
    (unavailable), power is integrated in ``gap_kwh``; when the meter returns
    it settles the gap: the meter's own increase replaces the estimate (no double
    counting), and when it was reset meanwhile the larger of the two counts (no
    loss). ``source`` tells which one counts now.
    """

    capacity_kwh: float
    efficiency: float = 0.9
    anchor_soc: float | None = None
    anchor_t: float | None = None
    anchor_meter_kwh: float | None = None
    # energy counted besides the meter's increase since the anchor; may be below zero when the anchor was set while
    # the meter was away (the part of ``gap_kwh`` from before the anchor)
    integrated_kwh: float = 0.0
    last_meter_kwh: float | None = None
    gap_kwh: float = 0.0  # integrated while a meter that was seen is away (settled when it returns)
    _last_power_t: float | None = None
    _last_power_w: float = 0.0
    away_t: float | None = None  # unplugged then, and nothing reported since
    manual_anchor: bool = False  # the anchor was entered by hand: it holds while the car stays plugged in
    meter_live: bool = False  # the meter gave a value at its last update
    discharge_efficiency: float = 0.9  # giving back: the energy given is this part of what leaves the battery
    given_kwh: float = 0.0  # given back since the anchor (the car discharges)
    _seen_soc: float | None = None  # the car's own value seen last (also when it was not taken as anchor)

    def _anchor(self, soc: float, t: float, manual: bool) -> None:
        self.anchor_soc, self.anchor_t, self.manual_anchor = soc, t, manual
        self.anchor_meter_kwh = self.last_meter_kwh
        # energy integrated in a meter gap so far was before this anchor: it does not count for it
        self.integrated_kwh = -self.gap_kwh
        self.given_kwh = 0.0
        self.away_t = None

    def reading(self, t: float, soc: float | None, reported_t: float | None = None) -> None:
        """A SOC value from the car (``reported_t`` = when the car reported it, None: not known)."""
        if soc is None or not (0 <= soc <= 100):
            return
        seen_before = self._seen_soc
        if seen_before is None or not self.manual_anchor or abs(soc - seen_before) >= 0.5:
            self._seen_soc = soc  # (one entered by hand holds: small steps add up to another value)
        if self.anchor_soc is None:
            self._anchor(soc, reported_t if reported_t is not None else t, False)
            return
        differs = abs(soc - self.anchor_soc) >= 0.5
        if reported_t is not None:
            newer = self.anchor_t is None or reported_t > self.anchor_t + 1
            if self.manual_anchor:
                # a car that is asked again and again repeats its old value with a new time: only another value counts
                accept = newer and differs and (seen_before is None or abs(soc - seen_before) >= 0.5)
            else:
                accept = newer and (differs or (self.away_t is not None and reported_t > self.away_t))
            rt = reported_t
        else:
            # no report time: only a value the car changed is a new reading. The first one seen (after a restart)
            # may replace an anchor that came from the car, never one entered by hand
            changed = abs(soc - seen_before) >= 0.5 if seen_before is not None else not self.manual_anchor
            accept = differs and changed
            rt = t
        if accept:
            self._anchor(soc, rt, False)

    def manual(self, t: float, soc: float) -> None:
        """User-entered SOC (for cars without any SOC sensor)."""
        self._anchor(max(0.0, min(100.0, soc)), t, True)

    def left(self, t: float) -> bool:
        """The car was unplugged at ``t`` and has been away for a while. What is known since (reported, or entered for
        the next charge) stays. Returns True when a state of charge entered by hand was forgotten."""
        if self.anchor_t is not None and self.anchor_t > t:
            return False
        self.away_t = t
        return self.forget_manual()

    def forget_manual(self) -> bool:
        """The car was unplugged: a state of charge entered by hand no longer says anything (the car is driven).
        Returns True when one was forgotten; a reading from the car stays."""
        if not self.manual_anchor:
            return False
        self.anchor_soc = self.anchor_t = self.anchor_meter_kwh = None
        self.integrated_kwh = self.given_kwh = 0.0
        self.manual_anchor = False
        return True

    def meter(self, kwh: float | None) -> None:
        """Cumulative charger energy (kWh); None: the meter is away (power is integrated until it returns).
        Resets (lower values) are handled."""
        if kwh is None:
            if self.last_meter_kwh is not None:
                self.meter_live = False
            return
        last = self.last_meter_kwh
        returning = not self.meter_live and last is not None
        if last is not None and kwh < last - 1e-6:
            if kwh > last * 0.5:
                # a small dip (some chargers' meters read a little low for a moment, then go on): not a reset, and
                # taking it as one would count the whole meter again
                if returning:
                    self.gap_kwh = 0.0  # the meter is back: it says nothing more was delivered
                    self.meter_live = True
                return
            # counter reset (e.g. a per-session counter): bank what we had
            if self.anchor_meter_kwh is not None:
                self.integrated_kwh += last - self.anchor_meter_kwh
            if returning:
                # reset while away: the gap is at least what the meter counted since its reset
                self.integrated_kwh += max(0.0, self.gap_kwh - max(0.0, kwh))
                self.gap_kwh = 0.0
            self.anchor_meter_kwh = 0.0 if kwh >= 0 else None
        elif returning:
            self.gap_kwh = 0.0  # the meter went on counting while away: its increase replaces the estimate
        if self.anchor_meter_kwh is None and self.anchor_soc is not None:
            self.anchor_meter_kwh = kwh
        self.last_meter_kwh = kwh
        self.meter_live = True

    def idle_meter(self, kwh: float | None) -> None:
        """The charger's meter while another car charges: follow it without counting it for this car."""
        if kwh is None:
            if self.last_meter_kwh is not None:
                self.meter_live = False
            return
        last = self.last_meter_kwh
        if last is not None and kwh < last - 1e-6 and kwh > last * 0.5:
            return  # a dip, see meter()
        if self.anchor_meter_kwh is not None and last is not None:
            self.anchor_meter_kwh += kwh - last  # what it counted stays the same
        # what was integrated for this car while the meter was away stays counted (the meter's increase is not its)
        self.integrated_kwh += self.gap_kwh
        self.gap_kwh = 0.0
        self.last_meter_kwh = kwh
        self.meter_live = True
        self._last_power_t = None  # nothing integrated over the time it was away

    def power(self, t: float, watts: float | None) -> None:
        """Charger power, integrated when no energy meter is used (or while a meter that was seen is away)."""
        if watts is None:
            self._last_power_t = None  # no data: nothing integrated over this time
            return
        if self._last_power_t is not None and self._last_power_w < 0:  # a charging meter does not count this
            self.given_kwh -= self._last_power_w * max(0.0, min(900.0, t - self._last_power_t)) / 3_600_000
        if self._last_power_t is not None and not self.meter_live:
            dt = max(0.0, min(900.0, t - self._last_power_t))  # longer gaps: no data, do not guess
            kwh = max(0.0, self._last_power_w) * dt / 3_600_000
            if self.last_meter_kwh is None:
                self.integrated_kwh += kwh
            else:
                self.gap_kwh += kwh
        self._last_power_t = t
        self._last_power_w = watts

    @property
    def source(self) -> str | None:
        """What counts the energy now: ``meter``, ``power`` (no meter, or a meter that is away) or None."""
        if self.meter_live:
            return "meter"
        return "power" if self._last_power_t is not None else None

    @property
    def delivered_kwh(self) -> float:
        delivered = self.integrated_kwh + self.gap_kwh
        if self.last_meter_kwh is not None and self.anchor_meter_kwh is not None:
            delivered += max(0.0, self.last_meter_kwh - self.anchor_meter_kwh)
        return max(0.0, delivered)

    @property
    def soc(self) -> float | None:
        if self.anchor_soc is None or self.capacity_kwh <= 0:
            return None
        change = self.delivered_kwh * self.efficiency - self.given_kwh / max(0.1, self.discharge_efficiency)
        return max(0.0, min(100.0, self.anchor_soc + change / self.capacity_kwh * 100))

    @property
    def estimated(self) -> bool:
        return self.delivered_kwh > 0.01 or self.given_kwh > 0.01

    def to_dict(self) -> dict:
        return {
            "anchor_soc": self.anchor_soc, "anchor_t": self.anchor_t,
            "anchor_meter_kwh": self.anchor_meter_kwh, "integrated_kwh": self.integrated_kwh,
            "last_meter_kwh": self.last_meter_kwh, "manual_anchor": self.manual_anchor, "gap_kwh": self.gap_kwh,
            "given_kwh": self.given_kwh, "away_t": self.away_t, "seen_soc": self._seen_soc,
        }

    def restore(self, data: dict) -> None:
        for key in ("anchor_soc", "anchor_t", "anchor_meter_kwh", "integrated_kwh", "last_meter_kwh", "manual_anchor",
                    "gap_kwh", "given_kwh", "away_t"):
            if key in data and data[key] is not None:
                setattr(self, key, data[key])
        if data.get("seen_soc") is not None:
            self._seen_soc = float(data["seen_soc"])


@dataclass
class CarRange:
    """The range the car reports, and how far it gets per percent state of charge: the range at another state of
    charge (the estimated one while charging, the target). Learned from the car's own readings, range and state of
    charge reported together."""

    km: float | None = None  # the last range reported
    soc: float | None = None  # the state of charge reported with it
    per_pct: float | None = None  # km per percent, a running mean of the readings

    def reading(self, km: float | None, soc: float | None) -> None:
        if km is None or km < 0 or km > 3000:
            return
        if km == self.km and soc == self.soc:
            return  # the same report again
        self.km, self.soc = km, soc
        if soc is not None and soc >= 10 and km > 0:  # a low state of charge says little about the range per percent
            p = km / soc
            self.per_pct = p if self.per_pct is None else 0.7 * self.per_pct + 0.3 * p

    def to_dict(self) -> dict:
        return {"km": self.km, "soc": self.soc, "per_pct": self.per_pct}

    def restore(self, data: dict) -> None:
        """What was learned before a restart (the car's integration may be out then)."""
        try:
            per = float(data["per_pct"]) if data.get("per_pct") else None
        except (TypeError, ValueError):
            return
        if per is not None and 0.5 <= per <= 30:
            self.per_pct = per
            self.km = data.get("km") if isinstance(data.get("km"), (int, float)) else None
            self.soc = data.get("soc") if isinstance(data.get("soc"), (int, float)) else None

    def at(self, soc: float | None) -> float | None:
        """The range at this state of charge (None: not known)."""
        if soc is None or self.per_pct is None:
            return self.km if soc is None or soc == self.soc else None
        return max(0.0, soc * self.per_pct)


def immediate_cost(prices: Sequence[tuple[float, float]], start: float, kwh: float, max_kw: float) -> float | None:
    """What ``kwh`` would have cost charged at once on plugging in at ``start``, at full power ``max_kw``, from the
    grid at the import price: ``prices`` are (moment, price from then on), in order. None: no price or no power."""
    if kwh <= 0 or max_kw <= 0 or not prices:
        return None
    end = start + kwh / max_kw * 3600
    total = 0.0
    for i, (t, p) in enumerate(prices):
        a = start if i == 0 else max(start, t)  # before the first price known: that price
        b = min(end, prices[i + 1][0]) if i + 1 < len(prices) else end
        if b > a:
            total += (b - a) / 3600 * max_kw * p
    return total


@dataclass
class SessionEnergy:
    """Energy of one charging session: from a cumulative kWh meter when there is one, else from power.

    ``update()`` returns the energy added since the previous update (kWh), so a caller can attribute cost and
    solar share per step. A meter reset (a per-session counter going back to about zero) counts what it shows
    after the reset; a small dip is ignored. While a meter that was seen is unavailable, power is integrated;
    when it returns its increase settles that estimate without double counting (and without loss when it was
    reset meanwhile). ``start()`` begins a new session: what the meter showed before does not count.

    ``to_dict()`` and ``restore()`` keep the meter's last value over a restart, so what was charged meanwhile counts
    (``caught_up``: that was in the last update).
    """

    kwh: float = 0.0
    max_dt_s: float = 60.0  # longer between two power updates: no data, nothing integrated
    _last_meter: float | None = None
    _meter_live: bool = False
    _gap_kwh: float = 0.0
    _last_power_t: float | None = None
    _last_power_w: float = 0.0
    _last_t: float = 0.0  # the last update
    _saved: tuple[float, float] | None = None  # restored: (saved when, the charger's most in W), until the meter answers
    caught_up: bool = False

    def start(self) -> None:
        if self._saved is not None:
            self._last_meter = self._saved = None  # of the session before the restart, never settled
        self.kwh = 0.0
        self._gap_kwh = 0.0
        self._last_power_t = None

    def idle(self, meter_kwh: float | None) -> None:
        """No car: what the meter still reports of the last session (it is often late) is not for the next one."""
        if meter_kwh is None:
            return
        self._last_meter, self._meter_live, self._saved = meter_kwh, True, None

    def to_dict(self) -> dict:
        # restored and the meter has not answered since: still the moment its last value is from
        return {"meter": self._last_meter, "t": self._saved[0] if self._saved is not None else self._last_t}

    def restore(self, data: dict, max_w: float) -> None:
        """The same session after a restart; ``max_w``: the most the charger gives (never more than that meanwhile)."""
        if data.get("meter") is not None:
            self._last_meter, self._meter_live = float(data["meter"]), False
            self._saved = (float(data.get("t") or 0.0), max_w)

    @property
    def source(self) -> str | None:
        if self._meter_live:
            return "meter"
        return "power" if self._last_power_t is not None else None

    def update(self, t: float, meter_kwh: float | None, power_w: float | None) -> float:
        added = 0.0
        self._last_t, self.caught_up = t, False
        if meter_kwh is not None:
            last = self._last_meter
            returning = not self._meter_live and last is not None
            if last is None:
                pass  # the first value: the baseline
            elif meter_kwh < last - 1e-6 and meter_kwh > last * 0.5:
                meter_kwh = last  # a dip: nothing delivered, the old value stays the reference
                if returning:
                    self._gap_kwh = 0.0
            elif meter_kwh < last - 1e-6:
                # reset: what it counted since; while away the gap is at least that
                counted = max(0.0, meter_kwh)
                added = max(0.0, counted - self._gap_kwh) if returning else counted
                self._gap_kwh = 0.0
            else:
                delta = meter_kwh - last
                added = max(0.0, delta - self._gap_kwh) if returning else delta
                self._gap_kwh = 0.0
            if self._saved is not None:
                since, max_w = self._saved
                added = min(added, max_w * max(0.0, t - since) / 3_600_000)
                self._saved, self.caught_up = None, added > 0
            self._last_meter = meter_kwh
            self._meter_live = True
        elif self._last_meter is not None:
            self._meter_live = False
        if power_w is None:
            self._last_power_t = None
        else:
            if not self._meter_live and self._last_power_t is not None:
                dt = t - self._last_power_t
                if 0 < dt <= self.max_dt_s:
                    step = max(0.0, self._last_power_w) * dt / 3_600_000
                    added += step
                    if self._last_meter is not None:
                        self._gap_kwh += step
            self._last_power_t = t
            self._last_power_w = power_w
        self.kwh += added
        return added


# ---------------------------------------------------------------------------
# Charge planning
# ---------------------------------------------------------------------------

EV_MODE_OFF = "off"
EV_MODE_SOLAR = "solar"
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
    # what the charger can really be given: whole current steps of ``current_step_a`` at ``volts`` per amp and
    # phase (the voltage times the learned charger ratio). None: any power (no rounding)
    volts: float | None = None
    phases: int = 1
    current_step_a: float = 1.0
    start_delay_s: float = 0.0  # from a pause until the car draws the power asked (the charger's start delay)
    charging: bool = False  # it charges now: no start delay in the first slot

    @property
    def step_w(self) -> float:
        """The power of one current step (0: no rounding)."""
        if not self.volts or self.volts <= 0:
            return 0.0
        return self.volts * max(1, self.phases) * (self.current_step_a or 1.0)


@dataclass
class EVPlan:
    valid: bool
    reason: str | None = None
    # the power asked from the charger while it charges in each slot (a whole number of current steps when the
    # request has them): in a slot with the departure it charges at this power until the departure
    power_by_slot: list[float] = field(default_factory=list)
    energy_kwh: float = 0.0  # what the plan delivers in all (before and, when short, after the departure)
    shortfall_kwh: float = 0.0  # what is missing at the departure
    cost: float = 0.0  # what is expected to be paid: without what only steers the choice (CO₂, caution)
    energy_before_departure_kwh: float = 0.0  # what the plan's commands deliver before the departure
    # how long it is expected to charge in each slot (s): less than the slot with the departure in it or a start
    # delay. The slot's mean power (for the load in the plan) is power x charge_s / slot length
    charge_s_by_slot: list[float] = field(default_factory=list)
    cost_by_slot: list[float] = field(default_factory=list)  # ``cost`` per slot

    def power_at(self, slots: Sequence[Slot], ts: float) -> float:
        for s, p in zip(slots, self.power_by_slot):
            if s.start <= ts < s.end:
                return p
        return 0.0

    def mean_power(self, k: int, slot: Slot) -> float:
        """The mean power over slot ``k`` (what it adds to the load there)."""
        p = self.power_by_slot[k] if k < len(self.power_by_slot) else 0.0
        if p <= 0 or k >= len(self.charge_s_by_slot):
            return p
        length = slot.end - slot.start
        return p * self.charge_s_by_slot[k] / length if length > 0 else 0.0


def _under_cap(s: Slot, req: EVPlanRequest) -> bool:
    return req.price_cap is None or s.paid_price <= req.price_cap


def plan_ev(slots: Sequence[Slot], req: EVPlanRequest, max_import_w: float) -> EVPlan:
    """Cheapest slots before the deadline that deliver ``energy_kwh``.

    Per slot the charger can use what the connection leaves after the other
    loads. Expected solar surplus is used first (valued at its solar price:
    the export price it would otherwise earn, or free with self-consumption), then the cheapest grid slots; the last slot is
    filled partially. A charger cannot run below ``min_power_w``: with less sun than that the slot costs what the sun
    and the rest from the grid cost together.

    The energy counted is what the commands deliver: the power (rounded to the
    charger's current steps) times the time it charges, i.e. in the slot with
    the departure only until the departure, and after a pause less the start
    delay.
    """
    n = len(slots)
    power = [0.0] * n
    if req.energy_kwh <= 0.01:
        return EVPlan(True, None, power, 0.0, 0.0, charge_s_by_slot=[0.0] * n, cost_by_slot=[0.0] * n)
    step = req.step_w
    dl = req.deadline

    def q_down(w: float) -> float:
        return math.floor(w / step + 1e-9) * step if step > 0 else w

    def q_up(w: float) -> float:
        return math.ceil(w / step - 1e-9) * step if step > 0 else w

    def begin(k: int) -> float:
        """When charging in slot ``k`` delivers: after the start delay when it starts there after a pause."""
        s = slots[k]
        if k == 0:
            starts = not req.charging
        else:
            starts = power[k - 1] <= 0 or abs(s.start - slots[k - 1].end) > 1
        return s.start + (req.start_delay_s if starts else 0.0)

    def spans(k: int) -> tuple[float, float]:
        """(seconds before, seconds after the departure) that slot ``k`` charges, were it to charge."""
        s, b = slots[k], begin(k)
        if dl is None:
            return max(0.0, s.end - b), 0.0
        return max(0.0, min(s.end, dl) - b), max(0.0, s.end - max(dl, b))

    def delivered() -> tuple[float, float]:
        pre = post = 0.0
        for k in range(n):
            if power[k] > 0:
                a, b = spans(k)
                pre += power[k] * a
                post += power[k] * b
        return pre / 3_600_000, post / 3_600_000

    caps = [0.0] * n
    for k, s in enumerate(slots):
        room = max(0.0, max_import_w - s.load_w - s.fixed_load_w + s.solar_w)
        caps[k] = q_down(min(req.max_power_w, room))
    usable_cap = [c >= req.min_power_w * 0.999 and c > 0 for c in caps]

    # (price per kWh to choose by, slot index, max W, price per kWh that is paid)
    options: list[tuple[float, int, float, float]] = []
    for k, s in enumerate(slots):
        if dl is not None and s.start >= dl:
            continue
        if not usable_cap[k]:
            continue
        cap = caps[k]
        surplus = max(0.0, s.surplus_w)
        if surplus >= req.min_power_w:
            options.append((s.solar_price, k, min(cap, surplus), s.solar_price))
            if not req.solar_only and cap > surplus and _under_cap(s, req):
                options.append((s.import_price, k, cap - surplus, s.expected_price))
        elif not req.solar_only and _under_cap(s, req):
            least = q_up(req.min_power_w)
            if surplus > 0 and s.solar_price < s.import_price and least <= cap + 1e-6:
                # too little sun for the least power it can charge at: that power as one block, partly on the sun
                sun = min(1.0, surplus / least)
                options.append((s.solar_price * sun + s.import_price * (1 - sun), k, least,
                                s.solar_price * sun + s.expected_price * (1 - sun)))
                if cap > least:
                    options.append((s.import_price, k, cap - least, s.expected_price))
            else:
                options.append((s.import_price, k, cap, s.expected_price))
    options.sort(key=lambda o: (o[0], slots[o[1]].start))
    costs = [0.0] * n
    for _price, k, opt_cap, paid in options:
        before = delivered()[0]
        remaining = req.energy_kwh - before
        if remaining <= 1e-6:
            break
        eff = spans(k)[0]
        if eff <= 0:
            continue  # the start delay takes all of the time left before the departure
        # on top of the sun this slot already takes: up to all it can take (the sun's part was rounded down to a step)
        hi = caps[k] if power[k] > 0 else opt_cap
        q = q_up(min(power[k] + remaining * 3_600_000 / eff, hi))
        if q > hi + 1e-6:
            q = q_down(hi)
        q = min(q, caps[k])
        if q < req.min_power_w - 1e-6:
            q = q_up(req.min_power_w)
            if q > caps[k] + 1e-6:
                continue
        if q <= power[k] + 1e-9:
            continue
        power[k] = q
        costs[k] += (delivered()[0] - before) * paid
    # the last slot may have to charge more than was left (the least power): that much less in the dearest slots
    for k in sorted((k for k in range(n) if power[k] > 0), key=lambda k: -slots[k].import_price):
        over = delivered()[0] - req.energy_kwh
        if over <= 1e-6:
            break
        s, eff = slots[k], spans(k)[0]
        sun = max(0.0, s.surplus_w)
        cut = min(power[k] - max(q_up(req.min_power_w), min(power[k], q_up(sun))), over * 3_600_000 / eff if eff > 0 else 0.0)
        cut = q_down(max(0.0, cut))
        power[k] -= cut
        costs[k] -= cut * eff / 3_600_000 * s.expected_price
    pre, post = delivered()
    short = max(0.0, req.energy_kwh - pre)
    after: set[int] = set()
    # what does not fit before the departure: should the car still be there, it goes on charging right after it
    if short > 0.01 and dl is not None and not req.solar_only:
        for k, s in enumerate(slots):
            pre, post = delivered()
            remaining = req.energy_kwh - pre - post
            if remaining <= 1e-6:
                break
            if s.end <= dl or not _under_cap(s, req) or not usable_cap[k]:
                continue
            eff = spans(k)[1]
            if eff <= 0:
                continue
            q = min(caps[k], max(q_up(req.min_power_w), q_up(power[k] + remaining * 3_600_000 / eff)))
            after.add(k)
            if q <= power[k] + 1e-9:
                continue
            total = pre + post
            power[k] = q
            costs[k] += (sum(delivered()) - total) * s.expected_price
        pre, post = delivered()
        short = max(0.0, req.energy_kwh - pre)
    charge_s = []
    for k, s in enumerate(slots):
        if power[k] <= 0:
            charge_s.append(0.0)
            continue
        a, b = spans(k)
        charge_s.append(a + (b if dl is None or s.start >= dl or k in after else 0.0))
    delivered_kwh = min(req.energy_kwh, pre + (post if after else 0.0))
    return EVPlan(True, None, power, delivered_kwh, short, sum(costs), pre, charge_s, costs)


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


RESTART_FIRST_S = 60.0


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
    restart_first_s: float = RESTART_FIRST_S  # after a stop by the connection: the first new start waits this long
    max_up_step_a: float = 2.0
    start_delay_s: float = 60.0
    stop_delay_s: float = 300.0
    # an overload must last this long before the safety cut (a car starting draws a peak for a moment, a fuse
    # takes that easily); this far above the room it cuts at once
    overload_confirm_s: float = 0.0
    overload_hard_a: float = 6.0


class SunSurplus:
    """The solar surplus a car may follow: the median of the last half minute.

    The grid meter shows the car's power before the charger's own meter does. In between, the car itself looks like
    the house using more: the surplus seems gone for a moment, the car was stopped for it, and started again. The
    same happens at every step of the current, and with a kettle or a cloud of a few seconds."""

    def __init__(self, window_s: float = 30.0, gap_s: float = 15.0) -> None:
        self.window_s, self.gap_s = window_s, gap_s
        self._seen: deque[tuple[float, float]] = deque()

    def add(self, now: float, watts: float) -> float:
        if self._seen and not 0 <= now - self._seen[-1][0] <= self.gap_s:
            self._seen.clear()  # what it was before a gap says nothing now
        self._seen.append((now, watts))
        while now - self._seen[0][0] > self.window_s:
            self._seen.popleft()
        return median(w for _, w in self._seen)


# how the car follows the sun: with the delays set for the charger; on the sun only (less than it needs: a stop at once);
# or a dip filled up from the grid for a while, at the least current: the less it is short, the longer
SUN_STANDARD, SUN_PURE, SUN_HYBRID = "standard", "pure", "hybrid"
SUN_MODES = [SUN_STANDARD, SUN_PURE, SUN_HYBRID]
METER_LATE_S = 15.0  # the charger's own meter may show a change this much later than the grid meter does


def bridge_s(short_w: float, curve: list[tuple[float, float]]) -> float:
    """How long the grid may fill up a shortfall: the more it is, the shorter. ``curve``: (W, s) from little to much;
    in between along the curve through the points (both on a logarithmic scale), past the ends the nearest point."""
    pts = sorted((max(1.0, w), max(1.0, s)) for w, s in curve)
    if not pts:
        return 0.0
    if short_w <= pts[0][0]:
        return pts[0][1]
    for (w0, s0), (w1, s1) in pairwise(pts):
        if short_w <= w1:
            return s1 if w1 <= w0 else math.exp(
                math.log(s0) + math.log(short_w / w0) / math.log(w1 / w0) * (math.log(s1) - math.log(s0)))
    return pts[-1][1]


@dataclass
class SunBridge:
    """Too little sun filled up from the grid: each moment uses up a part of the time that this shortfall may last, so a
    dip that gets deeper stops sooner. Enough sun gives it back, in full after ``back_s``."""

    used: float = 0.0  # the part used up (1: over)
    until: float | None = None  # when it stops, if the shortfall stays as it is (None: enough sun)
    short_w: float = 0.0  # the shortfall now
    _t: float | None = None

    def step(self, now: float, short_w: float, enough_w: float, curve: list[tuple[float, float]], back_s: float,
             seen_late_s: float = 0.0) -> bool:
        """True: it lasted too long. ``enough_w``: a shortfall up to this does not count; ``seen_late_s``: how long a
        dip is there already when it shows."""
        dt = 0.0 if self._t is None else min(10.0, max(0.0, now - self._t))
        self._t = now
        if short_w <= enough_w:
            self.until = None
            self.used = max(0.0, self.used - dt / max(1.0, back_s))
            return False
        self.short_w = short_w
        may = bridge_s(short_w, curve)
        self.used += (seen_late_s if self.until is None else dt) / may
        self.until = now + max(0.0, 1.0 - self.used) * may
        return self.used >= 1.0

    def reset(self) -> None:
        self.used, self.until, self._t = 0.0, None, None


@dataclass
class SunHold:
    """A car before the home battery in the order of the sun has it while it charges, also when it charges for another
    reason (planned, normal, fast): the battery then does not take it. With less than the car's least current the sun
    is for the battery, but only once that lasted as long as the way chosen for the sun allows."""

    has: bool = False
    bridge: SunBridge = field(default_factory=SunBridge)
    since: float | None = None  # too little sun since (has it), or enough again since (has it not)
    fresh: bool = True  # it has just started charging: enough sun counts at once

    def step(self, now: float, charging: bool, on_sun: bool, short_w: float, enough_w: float,
             curve: list[tuple[float, float]] | None, back_s: float, stop_s: float, seen_late_s: float = 0.0) -> bool:
        """``on_sun``: it charges on the sun alone (that has a clock of its own, and stops the car); ``short_w``: what
        the sun lacks for the least current, up to ``enough_w`` does not count; ``curve``: how long a shortfall may
        last (None: ``stop_s``)."""
        if not charging:
            self.reset()
        elif on_sun:
            self.has, self.fresh, self.since = True, False, None
            self.bridge.reset()
        elif self.has:
            if curve is not None:
                over = self.bridge.step(now, short_w, enough_w, curve, back_s, seen_late_s)
            elif short_w <= enough_w:
                self.since, over = None, False
            else:
                self.since = now if self.since is None else self.since
                over = now - self.since >= stop_s
            if over:
                self.has, self.since = False, None
                self.bridge.reset()
        elif short_w > enough_w:
            self.since, self.fresh = None, False
        else:
            self.since = now if self.since is None else self.since
            if self.fresh or now - self.since >= back_s:
                self.has, self.fresh, self.since = True, False, None
        return self.has

    def reset(self) -> None:
        self.has, self.since, self.fresh = False, None, True
        self.bridge.reset()


def sun_with_car(surplus_w: float, asked_w: float, drawn_w: float) -> float:
    """The surplus while the charger's meter is still behind the grid meter: what the car draws already, but its meter
    does not show, looks like the sun gone. At most what the car was given, so it is never a reason to go up."""
    return max(surplus_w, min(surplus_w + max(0.0, asked_w - drawn_w), asked_w))


CAR_DONE_S = 600.0  # a car that takes nothing this long of what it is offered, stopped by itself
CAR_RESUME_DRAW_S = 60.0  # ... and drawing power this long it charges again (not a moment of balancing)
CAR_RETRY_S = 3600.0  # the sun is offered again this long after the car stopped by itself
STOP_SOC_LEAST = 40.0  # a stop below this is no charge limit of the car (a timer, a fault)
STOP_SOC_PAST = 2.0  # charged this much (%) past the limit remembered: it is no longer that


@dataclass
class CarStop:
    """The car stopped charging by itself (its own limit) while the charger goes on offering current."""

    done: bool = False
    done_t: float = 0.0
    idle_s: float = 0.0  # how long it takes nothing of what it is offered
    retry_s: float = CAR_RETRY_S
    draw_s: float = 0.0  # how long it draws power again

    def step(self, now: float, dt: float, drawing: bool, offered: bool, took: bool) -> str | None:
        """``took``: it charged in this session. ``"done"`` when it stopped by itself, ``"resumed"`` when it goes on."""
        if drawing:
            self.idle_s = 0.0
            self.draw_s += dt
            if self.done and self.draw_s >= CAR_RESUME_DRAW_S:
                self.done = False
                return "resumed"
            return None
        self.draw_s = 0.0
        if not offered or not took:
            self.idle_s = 0.0
            return None
        self.idle_s += dt
        if self.idle_s < CAR_DONE_S:
            return None
        self.idle_s, self.done_t = 0.0, now
        was, self.done = self.done, True
        return None if was else "done"

    def no_sun(self, now: float) -> bool:
        """Not offered the sun now: it stopped by itself a short while ago."""
        return self.done and now - self.done_t < self.retry_s

    def reset(self) -> None:
        self.done, self.done_t, self.idle_s, self.draw_s = False, 0.0, 0.0, 0.0


DRAW_RISE_A = 0.5  # this much more than the most it seemed to take: it was not its limit
DRAW_SAME_A = 1.0  # a difference this small is the meter's noise, or the car's own rounding


@dataclass
class DrawLimit:
    """The most a car proves to take: its own limit, one phase of the charger's three, or nothing (full).

    Offered more than it takes for longer than a start and the meter need, the rest is not coming, and need not be
    kept free for it. That holds until it takes more. A car held back by the current it is given proves nothing."""

    takes_a: float | None = None  # None: not known, so all it is offered
    since: float | None = None  # since when it takes less than it is offered (or the last time that was settled)
    peak_a: float = 0.0  # the most it took since then

    def step(self, now: float, offered_a: float, draws_a: float, wait_s: float) -> None:
        if self.takes_a is not None and draws_a > self.takes_a + DRAW_RISE_A:
            self.reset()
        if offered_a <= 0 or draws_a >= offered_a - DRAW_SAME_A:
            self.since = None
            return
        if self.since is None or now < self.since:
            self.since, self.peak_a = now, draws_a
        self.peak_a = max(self.peak_a, draws_a)
        if now - self.since >= wait_s:
            self.takes_a, self.since, self.peak_a = self.peak_a, now, draws_a

    def missing_a(self, wanted_a: float, draws_a: float) -> float:
        """What it may still come to take of ``wanted_a`` on top of what it draws now."""
        if self.takes_a is not None and self.takes_a - draws_a < DRAW_SAME_A:
            return 0.0  # it takes what it takes
        return max(0.0, (wanted_a if self.takes_a is None else min(wanted_a, self.takes_a)) - draws_a)

    def reset(self) -> None:
        self.takes_a = self.since = None
        self.peak_a = 0.0


RESTART_MAX_S = 1800.0  # ``restart_first_s`` doubles with each further stop, up to this
RESTART_MEMORY_S = 3600.0  # stops this long ago no longer count
RESTART_STABLE_S = 900.0  # charging this long without a stop: the backoff starts afresh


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
    over_since: float | None = None  # since when it draws more than the room (not yet a safety cut)
    below_min_since: float | None = None
    above_min_since: float | None = None
    grid_limited: bool = False  # below what the mode wants because of the grid connection (or waiting after it)
    up_at: float | None = None  # when it may go up again (None: not limited, or no room yet at all)
    want_a: float = 0.0  # what the mode wants, within the charger's minimum and maximum (what it would charge at)
    # stops by the connection (the safety cut to a pause): each one shortly after another makes the next start wait
    # longer (a charger that simulates unplugging on every start, a car that gives up after a few: no flapping)
    grid_stops: list[float] = field(default_factory=list)
    started_t: float | None = None  # when it last went from a pause to charging
    restart_at: float | None = None  # no new start before this (after a stop by the connection)
    _load_peak: PeakHold = field(init=False)
    _now: float = -1e9  # the time of the last step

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
        quick: bool = False,
        start_delay_s: float | None = None,
        stop_delay_s: float | None = None,
        fuse_free_a: float | None = None,
    ) -> float:
        """New current (A, 0 = pause).

        ``free_a``: current the charger could use **in addition to the other
        loads** right now, on its worst phase (limit - other loads), i.e. it
        already excludes what the charger itself draws.
        ``wanted_a``: what the mode wants (max for fast/normal, surplus for
        solar, plan for smart), before connection limits.
        ``quick``: a start without ``start_delay_s`` (planned or asked for, not the sun's passing room).
        ``start_delay_s``, ``stop_delay_s``: for this step instead of those in the config.
        ``fuse_free_a``: ``free_a`` without a chosen import limit (None: the same).
        """
        c, lim = self.config, self.limits
        start_s = c.start_delay_s if start_delay_s is None else start_delay_s
        stop_s = c.stop_delay_s if stop_delay_s is None else stop_delay_s
        cur = self.current_a
        if now < self._now - 1.0:
            self._clock_back(self._now - now)
        self._now = now
        if self.grid_stops and cur >= lim.min_current_a and self.started_t is not None \
                and now - self.started_t >= RESTART_STABLE_S:
            self.grid_stops.clear()  # charging calmly for a good while: the backoff starts afresh
            self.restart_at = None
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
        up_a = max(c.max_up_step_a, lim.current_step_a)  # at least a step of the charger, or it never goes up

        over = cur > free_a + 1e-9
        since = self.over_since if self.over_since is not None else now
        self.over_since = since if over else None
        # a moment above the room (the peak of a car starting, a meter's spike) is waited out; a lasting or large
        # overload is cut at once
        safety_cut = over and (now - since >= c.overload_confirm_s or cur - free_a >= c.overload_hard_a)
        if safety_cut:
            new = self._round(max(0.0, free_a))  # protection: down immediately
        elif target < cur:
            new = self._round(target)  # the mode wants less
        elif over:
            new = cur  # held (not raised) while it is seen whether it lasts
        elif calm and settled and not (cur > 0 and charger_a_measured is not None
                                       and charger_a_measured < 0.5 * lim.min_current_a):
            # up only once the car draws what it was given: going up before it started (a charger that simulates
            # unplugging, a car waking up) adds a step the grid shows only all at once
            new = max(cur, self._round(min(target, worst_free, cur + up_a if cur > 0 else target)))
        else:
            new = cur

        if new < lim.min_current_a:
            self.above_min_since = None
            if cur >= lim.min_current_a and not safety_cut and target > 0 and free_a >= lim.min_current_a:
                # e.g. less sun: keep the minimum for a while before pausing
                if self.below_min_since is None:
                    self.below_min_since = now
                new = 0.0 if now - self.below_min_since >= stop_s else lim.min_current_a
            else:
                if cur >= lim.min_current_a and safety_cut:
                    self._grid_stop(now)
                new = 0.0
                self.below_min_since = None
        else:
            self.below_min_since = None
            if cur < lim.min_current_a:
                # starting: needs room for the minimum for ``start_delay_s`` and a calm grid
                if self.above_min_since is None:
                    self.above_min_since = now
                if (not quick and now - self.above_min_since < start_s) or not calm or \
                        (self.restart_at is not None and now < self.restart_at):
                    new = 0.0
                else:
                    # a start leaves the safety band free: started right at the limit, the next load (or the battery
                    # taking its share back) stops it again at once
                    room = self._round(free_a - c.safety_band_a)
                    new = max(lim.min_current_a, min(new, lim.min_current_a + up_a, room))
                    # the band is for the fuse: a chosen limit may be passed for a moment, and a start at the least
                    # current just under it is what the plan counts on
                    fuse_a = free_a if fuse_free_a is None else fuse_free_a
                    if new > (min(free_a, fuse_a - c.safety_band_a) if new <= lim.min_current_a
                              else free_a - c.safety_band_a) + 1e-9:
                        new = 0.0
                    else:
                        self.started_t = now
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
            if new < lim.min_current_a and self.above_min_since is not None and not quick:
                t = max(t, self.above_min_since + start_s)
            if new < lim.min_current_a and self.restart_at is not None:
                t = max(t, self.restart_at)
            self.up_at = t
        if new < lim.min_current_a and self.restart_at is not None and now < self.restart_at and target > 0:
            self.grid_limited = True  # waiting after stops by the connection
            self.up_at = max(self.up_at or now, self.restart_at)
        return new

    def _clock_back(self, by: float) -> None:
        """The system clock was set back: what was timed keeps its age, or an overload would wait until the clock is
        there again."""
        self.last_change_t -= by
        self.last_tight_t -= by
        self.over_since = self.over_since - by if self.over_since is not None else None
        self.below_min_since = self.below_min_since - by if self.below_min_since is not None else None
        self.above_min_since = self.above_min_since - by if self.above_min_since is not None else None
        self.started_t = self.started_t - by if self.started_t is not None else None
        self.restart_at = self.restart_at - by if self.restart_at is not None else None
        self.grid_stops = [t - by for t in self.grid_stops]
        self._load_peak.shift(-by)

    def _grid_stop(self, now: float) -> None:
        """A stop by the connection: the next start waits 1, 2, 4 ... minutes (at most RESTART_MAX_S) for each such
        stop in the last hour."""
        self.grid_stops = [t for t in self.grid_stops if now - t < RESTART_MEMORY_S] + [now]
        n = len(self.grid_stops)
        self.restart_at = now + min(RESTART_MAX_S, self.config.restart_first_s * 2 ** (n - 1))
        self.started_t = None

    def power_for_amps(self, amps: float) -> float:
        return amps * self.limits.voltage * self.limits.phases


@dataclass
class ReactionLearner:
    """How long after a current change the charger's own power meter shows it (s), learned during normal control.

    It includes the charger's and the car's reaction and how often the meter reports: the time the control has to
    wait before it can judge its last step. ``value`` is the upper quarter of the last results (None: too few).

    The starting point is the power measured *before* the command (``before_w``): a reading taken after the write
    was confirmed may already include the step, and the learner would then wait for a second rise that never comes.
    The response is timed with the meter's own report time (``measured_t``) when known, and a reading reported
    before the command is never taken as its response. Hold one per vehicle (and phases): see
    :class:`ReactionLearners`.
    """

    samples: list[float] = field(default_factory=list)
    pending: tuple[float, float, float] | None = None  # (sent, power before, expected change) in s, W, W
    keep: int = 8
    timeout_s: float = 60.0
    min_change_w: float = 300.0

    def sent(self, t: float, power_w: float | None, change_w: float, before_w: float | None = None) -> None:
        """A new current was sent at ``t`` while charging; ``change_w``: the change in power it should give.

        ``before_w``: the charger power measured before the command (preferred); otherwise ``power_w`` is used."""
        base = before_w if before_w is not None else power_w
        if base is None or abs(change_w) < self.min_change_w:
            self.pending = None
            return
        self.pending = (t, base, change_w)

    def seen(self, t: float, power_w: float | None, measured_t: float | None = None) -> None:
        """The charger's power at ``t`` (reported by the meter at ``measured_t``, when known): the first time it
        moved half the expected change, the time it took is kept."""
        if self.pending is None or power_w is None:
            return
        t0, p0, change = self.pending
        if t - t0 > self.timeout_s:
            self.pending = None  # the car did not follow (full, limited by the car itself): no result
            return
        mt = measured_t if measured_t is not None else t
        if mt < t0:
            return  # reported before the command: it cannot show the response
        if (power_w - p0) / change >= 0.5:
            self.samples = (self.samples + [round(max(0.0, mt - t0), 1)])[-self.keep:]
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


def reaction_key(vehicle: str | None, phases: int | None = None) -> str:
    """The key of the reaction learned for a vehicle (None: a car not told apart) on a number of phases."""
    return f"{vehicle or ''}|{phases or 0}"


@dataclass
class ReactionLearners:
    """One :class:`ReactionLearner` per vehicle (and phases): two cars on one charger respond differently."""

    learners: dict[str, ReactionLearner] = field(default_factory=dict)

    def get(self, key: str) -> ReactionLearner:
        if key not in self.learners:
            self.learners[key] = ReactionLearner()
        return self.learners[key]

    def to_dict(self) -> dict:
        return {"by_vehicle": {k: v.to_dict() for k, v in self.learners.items()}}

    def restore(self, data: dict, legacy_key: str | None = None) -> None:
        """Restore; an old record of a single learner (``samples`` at the top) goes to ``legacy_key``."""
        data = data or {}
        for k, v in (data.get("by_vehicle") or {}).items():
            self.get(str(k)).restore(v)
        if "samples" in data and legacy_key is not None:
            self.get(legacy_key).restore(data)
