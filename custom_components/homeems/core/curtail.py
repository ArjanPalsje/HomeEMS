"""Limiting the solar inverter when delivering (or producing) costs money.

At a negative export price every kWh delivered costs money; at a negative
import price even every kWh produced does (it replaces energy the grid would pay
you to take). The battery takes what it can first; only what it cannot take is
curtailed:

* import price below zero: the panels off (limit 0): the house then takes all it
  uses from the grid and is paid for it;
* export price below zero: the panels limited to what the house and the battery
  use, so nothing is delivered;
* otherwise: no limit.

Two kinds of control: a number (a power limit in W, kW or % of the peak
power), driven to keep the grid at zero, or a switch (the inverter on or off),
switched off only when delivering the expected surplus would cost more than
importing what the house uses. Pure logic; the runtime reads and writes.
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


@dataclass(slots=True)
class CurtailInputs:
    now: float
    import_price: float | None
    export_price: float | None
    grid_w: float  # + import, - export
    solar_w: float | None  # measured production, when there is a sensor
    battery_room: bool  # the battery could take more now (not full, not at its maximum charging power)
    peak_w: float  # the most the panels give: the limit when not curtailing
    # for a switch: what the house uses and the solar surplus expected (from the plan) when the panels are off
    use_w: float = 0.0
    surplus_w: float = 0.0


class SolarLimiter:
    def __init__(self) -> None:
        self.state = FREE
        self.reason: str | None = None
        self.limit_w: float | None = None  # the limit written last (number); None: no limit
        self._export_since: float | None = None
        self._written_t = 0.0
        self.on = True  # switch
        self._switched_t = -1e9

    def _why(self, i: CurtailInputs) -> str | None:
        if i.import_price is not None and i.import_price < 0:
            return "import_negative"
        if i.export_price is not None and i.export_price < 0:
            return "export_negative"
        return None

    def number(self, i: CurtailInputs) -> float | None:
        """The power limit for a number entity (W), None for no limit. Changes at most every ``MIN_WRITE_S``."""
        why = self._why(i)
        if why is None:
            self._free()
            return None
        if why == "import_negative":
            self.state, self.reason, self.limit_w = OFF, why, 0.0
            return 0.0
        # export price below zero: only once delivering for a while, and only what the battery cannot take
        if self.state == FREE:
            if i.grid_w < -START_EXPORT_W and not i.battery_room:
                self._export_since = self._export_since if self._export_since is not None else i.now
            else:
                self._export_since = None
            if self._export_since is None or i.now - self._export_since < START_S:
                return None
            self.state, self.reason = LIMIT, why
            self.limit_w = i.solar_w if i.solar_w is not None else i.peak_w
            self._written_t = 0.0
        self.reason = why
        if i.battery_room and i.grid_w > -DEADBAND_W:
            # the battery can take more: let the panels give more, step by step, until the limit is gone
            proposed = (self.limit_w or 0.0) + max(200.0, 0.1 * i.peak_w)
        elif abs(i.grid_w) <= DEADBAND_W:
            return self.limit_w
        else:
            # half the correction at a time: the inverter takes a few seconds to follow. Delivering: from what the
            # panels give now (the limit may not bind yet); importing: the limit binds, raise it
            base = self.limit_w if self.limit_w is not None else i.peak_w
            if i.grid_w < 0 and i.solar_w is not None:
                base = min(base, i.solar_w)
            proposed = base + 0.5 * i.grid_w
        proposed = max(0.0, min(i.peak_w, proposed))
        if proposed >= i.peak_w - 1:
            self._free()
            return None
        if i.now - self._written_t < MIN_WRITE_S and self.limit_w is not None:
            return self.limit_w
        self.limit_w, self._written_t = proposed, i.now
        return proposed

    def _free(self) -> None:
        self.state, self.reason, self.limit_w, self._export_since = FREE, None, None, None

    def switch(self, i: CurtailInputs) -> bool:
        """Whether an inverter on a switch should produce. Off only when that pays, at most every ``MIN_SWITCH_S``."""
        why = self._why(i)
        want = True
        if why == "import_negative":
            want = False
        elif why == "export_negative" and not i.battery_room:
            ip = i.import_price if i.import_price is not None else 0.0
            # delivering the surplus costs surplus x |export price|; off costs what the house then imports
            want = i.surplus_w * -(i.export_price or 0.0) <= max(0.0, i.use_w) * ip
        if want != self.on and i.now - self._switched_t >= MIN_SWITCH_S:
            self.on, self._switched_t = want, i.now
        if not self.on:
            self.state, self.reason = OFF, why or self.reason
        else:
            self.state, self.reason = FREE, None
        return self.on
