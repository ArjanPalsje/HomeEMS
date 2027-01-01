"""Limiting the solar inverter when delivering (or producing) costs money.

At a negative export price every kWh delivered costs money; at a negative
import price even every kWh produced does (it replaces energy the grid would pay
you to take). The battery takes what it can first; only what it cannot take is
curtailed:

* import price below zero: the panels off (limit 0): the house then takes all it
  uses from the grid and is paid for it. With an export price above zero at the same time only when
  that pays more than selling the surplus does;
* export price below zero: the panels limited to what the house and the battery
  use, so nothing is delivered (a car or device that waits for solar surplus gets to see it first);
* otherwise: no limit.

Two kinds of control: a number (a power limit in W, kW or % of the peak
power), driven to keep the grid at zero, or a switch (the inverter on or off),
switched off only when delivering the surplus would cost more than
importing what the house uses. Pure logic; the runtime reads and writes.

For the switch, an unknown surplus (no forecast) is not zero. While the
panels produce, the measured export is the surplus: off once it has paid to
be off for ``START_S`` (with a margin of ``HYST_W``). While they are off,
the export cannot be measured: the forecast surplus decides, or else the
surplus measured just before switching off, for ``HOLD_S``. With neither the
panels go back on to measure again, and ``limitation`` tells why.
"""

from __future__ import annotations

from dataclasses import dataclass

FREE = "free"
LIMIT = "limit"
OFF = "off"

START_EXPORT_W = 100.0  # delivering at least this long enough before limiting starts
START_S = 20.0
DEADBAND_W = 30.0
MIN_WRITE_S = 10.0  # between two changes of a number limit
MIN_SWITCH_S = 300.0  # between two switchings of an inverter switch
HYST_W = 100.0  # switch: the surplus must be this far past break-even to switch off, or below it to switch on
PROBE_AGAIN_S = 1800.0  # a car or device that did not start on the surplus it was shown: tried again after this long
HOLD_S = 1800.0  # switch: how long the surplus measured before switching off still counts without a forecast


@dataclass(slots=True)
class CurtailInputs:
    now: float
    import_price: float | None
    export_price: float | None
    grid_w: float  # + import, - export
    solar_w: float | None  # measured production, when there is a sensor
    battery_room: bool  # the battery could take more now (not full, not at its maximum charging power)
    peak_w: float  # the most the panels give: the limit when not curtailing
    # for a switch: what the house uses and the solar surplus expected (from the plan); None: not known (no
    # forecast), which is not the same as none
    use_w: float = 0.0
    surplus_w: float | None = 0.0
    # for a number at a negative export price: something that would start on the surplus gets the time to see it
    # (``SunProbe``), and the grid power aimed at: below zero while a car needs to see a surplus to take more
    awaited: bool = False
    target_w: float = 0.0


class SunProbe:
    """Cars and devices on solar surplus only start after seeing it for a while, and a limit that keeps the export at
    zero leaves nothing to see. So what waits is given that time, counted while power is really delivered. If it has
    not started by then (too little sun for it), the limit holds and it gets another try ``again_s`` later."""

    def __init__(self, again_s: float = PROBE_AGAIN_S) -> None:
        self.again_s = again_s
        self._tries: dict[str, tuple[float, float]] = {}  # (seconds left to see it, when they were used up)
        self._t: float | None = None

    def step(self, now: float, waiting: dict[str, float], exporting: bool) -> bool:
        """``waiting``: who waits, with how long it needs to see the surplus (s). True: let the sun through now."""
        dt = 0.0 if self._t is None or not exporting else min(5.0, max(0.0, now - self._t))
        self._t = now
        tries = {}
        for key, need_s in waiting.items():
            left, end = self._tries.get(key, (need_s, now))
            if left <= 0 and not 0 <= now - end < self.again_s:
                left = need_s
            elif left > 0:
                left, end = left - dt, now
            tries[key] = (left, end)
        self._tries = tries  # one that started (or left) begins afresh the next time
        return any(left > 0 for left, _end in tries.values())

    def reset(self) -> None:
        self._tries, self._t = {}, None


class SolarLimiter:
    def __init__(self, export_w: float = START_EXPORT_W, start_s: float = START_S, write_s: float = MIN_WRITE_S,
                 switch_s: float = MIN_SWITCH_S) -> None:
        self.export_w, self.start_s, self.write_s, self.switch_s = export_w, start_s, write_s, switch_s
        self.state = FREE
        self.reason: str | None = None
        self.limit_w: float | None = None  # the limit written last (number); None: no limit
        self._export_since: float | None = None
        self._written_t = 0.0
        self.on = True  # switch
        self._switched_t = -1e9
        self._pays_since: float | None = None  # switch: since when being off pays (measured)
        self._seen_w: float | None = None  # switch: the surplus measured last while producing
        self._seen_t = -1e9
        self._choice_t = -1e9  # when selling or being off at a negative import price was chosen last
        self.limitation: str | None = None  # switch: why it cannot decide on evidence now (None: it can)

    def _why(self, i: CurtailInputs) -> str | None:
        if i.import_price is not None and i.import_price < 0:
            return None if self._selling_pays(i) else "import_negative"
        if i.export_price is not None and i.export_price < 0:
            return "export_negative"
        return None

    def _selling_pays(self, i: CurtailInputs) -> bool:
        """At a negative import price: whether producing (and selling the surplus) earns more than being off does."""
        off = self.state == OFF
        if not off:
            self._seen_w, self._seen_t = max(0.0, -i.grid_w), i.now  # producing: the surplus is what is exported
        if not i.export_price or i.export_price < 0:
            return False
        even = max(0.0, i.use_w) * -(i.import_price or 0.0) / i.export_price
        surplus = i.surplus_w if off and i.surplus_w is not None else self._seen_w
        if surplus is None or off and i.surplus_w is None and i.now - self._seen_t > HOLD_S:
            return True  # not known: on again, to measure
        # without any surplus there is nothing to sell: what the panels give then only replaces use one is paid for
        pays = surplus > max(0.0, even + HYST_W if off else even - HYST_W)
        if pays is off and i.now - self._choice_t < self.switch_s:
            return not off
        if pays is off:
            self._choice_t = i.now
        return pays

    def number(self, i: CurtailInputs) -> float | None:
        """The power limit for a number entity (W), None for no limit. Changes at most every ``MIN_WRITE_S``."""
        why = self._why(i)
        if why is None:
            self._free()
            return None
        if why == "import_negative":
            self.state, self.reason, self.limit_w = OFF, why, 0.0
            return 0.0
        if i.awaited:
            self._free()
            return None
        # export price below zero: only once delivering for a while, and only what the battery cannot take
        off_w = i.grid_w - i.target_w
        if self.state == FREE:
            if off_w < -self.export_w and not i.battery_room:
                self._export_since = self._export_since if self._export_since is not None else i.now
            else:
                self._export_since = None
            if self._export_since is None or i.now - self._export_since < self.start_s:
                return None
            self.state, self.reason = LIMIT, why
            self.limit_w = i.solar_w if i.solar_w is not None else i.peak_w
            self._written_t = 0.0
        self.reason = why
        if i.battery_room and off_w > -DEADBAND_W:
            # the battery can take more: let the panels give more, step by step, until the limit is gone
            proposed = (self.limit_w or 0.0) + max(200.0, 0.1 * i.peak_w)
        elif abs(off_w) <= DEADBAND_W:
            return self.limit_w
        else:
            # half the correction at a time: the inverter takes a few seconds to follow. Delivering: from what the
            # panels give now (the limit may not bind yet); importing: the limit binds, raise it
            base = self.limit_w if self.limit_w is not None else i.peak_w
            if off_w < 0 and i.solar_w is not None:
                base = min(base, i.solar_w)
            proposed = base + 0.5 * off_w
        proposed = max(0.0, min(i.peak_w, proposed))
        if proposed >= i.peak_w - 1:
            self._free()
            return None
        if i.now - self._written_t < self.write_s and self.limit_w is not None:
            return self.limit_w
        self.limit_w, self._written_t = proposed, i.now
        return proposed

    def _free(self) -> None:
        self.state, self.reason, self.limit_w, self._export_since = FREE, None, None, None

    def _export_negative(self, i: CurtailInputs) -> bool:
        """Switch: whether to produce at a negative export price (the battery cannot take more)."""
        ip = i.import_price if i.import_price is not None else 0.0
        price = -(i.export_price or 0.0)
        # delivering the surplus costs surplus x |export price|; off costs what the house then imports: the surplus
        # above which being off pays
        even = max(0.0, i.use_w) * ip / price if price > 0 else float("inf")
        if self.on:
            measured = max(0.0, -i.grid_w)
            if measured >= self.export_w and measured > even + HYST_W:
                self._pays_since = self._pays_since if self._pays_since is not None else i.now
            else:
                self._pays_since = None
            return self._pays_since is None or i.now - self._pays_since < self.start_s
        self._pays_since = None
        if i.surplus_w is not None:
            surplus = i.surplus_w  # the forecast
        elif self._seen_w is not None and i.now - self._seen_t <= HOLD_S:
            surplus = self._seen_w  # measured just before switching off
        else:
            self.limitation = "surplus_unknown"  # no forecast and no recent measurement: on again to measure
            return True
        return surplus < even - HYST_W

    def switch(self, i: CurtailInputs) -> bool:
        """Whether an inverter on a switch should produce. Off only when that pays, at most every ``MIN_SWITCH_S``."""
        why = self._why(i)
        want = True
        self.limitation = None
        if self.on:
            # producing: the export measured now is the surplus (the best evidence there is)
            self._seen_w, self._seen_t = max(0.0, -i.grid_w), i.now
        if why == "import_negative":
            want = False
            self._pays_since = None
        elif why == "export_negative" and not i.battery_room:
            want = self._export_negative(i)
        else:
            self._pays_since = None
        if want != self.on and i.now - self._switched_t >= self.switch_s:
            self.on, self._switched_t = want, i.now
        if not self.on:
            self.state, self.reason = OFF, why or self.reason
        else:
            self.state, self.reason = FREE, None
        return self.on
