"""Running a surplus load when the sun gives a little too little: the full battery makes up the difference.

Example: the panels give 700 W, the house uses 200 W, the battery is full. A
700 W heater would need 200 W more than the surplus of 500 W. Rather than
waiting (and delivering 500 W for little), the heater runs and the battery
supplies the 200 W. Once the battery has given a few percent, the heater
pauses so the surplus fills the battery again; when it is full, the heater may
run again. So the battery ends the day full, as long as the sun that is still
expected today can refill what it lent: without that, nothing is lent.

Pure logic; the runtime feeds it every control step.
"""

from __future__ import annotations

from dataclasses import dataclass

IDLE = "idle"
BRIDGING = "bridging"
RECHARGING = "recharging"

BAND_PCT = 4.0  # the battery lends at most this many percent before the load pauses to let it refill
FULL_PCT = 0.5  # within this of the maximum state of charge counts as full
MARGIN = 1.3  # the sun still expected today must cover what is to be refilled this many times


@dataclass(slots=True)
class BridgeInputs:
    now: float
    soc: float | None
    max_soc: float
    capacity_kwh: float
    surplus_w: float  # solar surplus without this load and without the battery discharging (W, may be < 0)
    power_w: float  # what the load uses when it runs
    max_help_w: float  # the most the battery may supply for it
    rest_kwh: float  # solar surplus still expected today (forecast, without this load)
    delay_s: float = 120.0  # conditions must hold this long before the load starts


class BatteryBridge:
    def __init__(self, band_pct: float = BAND_PCT) -> None:
        self.band_pct = band_pct
        self.state = IDLE
        self.help_w = 0.0  # what the battery supplies now (estimate: the shortfall)
        self._since: float | None = None
        self._bad_since: float | None = None

    def _refill_ok(self, i: BridgeInputs, lend_pct: float) -> bool:
        deficit = i.capacity_kwh * max(0.0, i.max_soc - (i.soc or 0.0) + lend_pct) / 100
        return i.rest_kwh >= MARGIN * deficit

    def step(self, i: BridgeInputs) -> bool:
        """Whether the load may run on surplus with the battery's help now."""
        if i.soc is None or i.max_help_w <= 0 or i.capacity_kwh <= 0 or i.power_w <= 0:
            self.state, self.help_w, self._since = IDLE, 0.0, None
            return False
        short = i.power_w - i.surplus_w
        full = i.soc >= i.max_soc - FULL_PCT
        if self.state == RECHARGING:
            self.help_w = 0.0
            if not full:
                return False
            self.state = IDLE
        if self.state == IDLE:
            self.help_w = 0.0
            ok = full and 0 < short <= i.max_help_w and self._refill_ok(i, self.band_pct)
            if not ok:
                self._since = None
                return False
            self._since = self._since if self._since is not None else i.now
            if i.now - self._since < i.delay_s:
                return False
            self.state, self._bad_since = BRIDGING, None
        # bridging: until the battery lent its share, the sun drops too far, or it could not refill any more
        if i.soc <= i.max_soc - self.band_pct or not self._refill_ok(i, 0.0):
            self.state, self.help_w, self._since = RECHARGING, 0.0, None
            return False
        if short > 1.2 * i.max_help_w:
            # a cloud: give it the start delay before stopping
            self._bad_since = self._bad_since if self._bad_since is not None else i.now
            if i.now - self._bad_since >= i.delay_s:
                self.state, self.help_w, self._since = RECHARGING if not full else IDLE, 0.0, None
                return False
        else:
            self._bad_since = None
        self.help_w = max(0.0, min(short, 1.2 * i.max_help_w))
        return True
