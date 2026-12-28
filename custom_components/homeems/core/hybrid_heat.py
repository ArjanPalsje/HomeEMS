"""Gas or electricity for a hybrid heat pump: which source gives the heat for less, per hour.

* electricity: the price per kWh divided by the COP, which falls with the outdoor temperature;
* gas: the price per m³ divided by the heat one m³ gives in the boiler.

Solar surplus counts at what it would earn on the grid. The other source is only taken when it is cheaper by a
margin, and below a set outdoor temperature it is always gas. Pure Python, temperatures in °C.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

ELECTRIC, GAS = "electricity", "gas"
COLD_C, MILD_C = -7.0, 7.0  # the outdoor temperatures the two COPs are given for (as on a data sheet)
COP_MIN, COP_MAX = 1.0, 8.0


@dataclass(slots=True)
class HybridSpec:
    cop_cold: float  # at −7 °C
    cop_mild: float  # at +7 °C
    gas_kwh_m3: float = 9.77  # heat in one m³ of gas (upper value)
    boiler_eff: float = 0.95
    margin: float = 0.05  # the other source must be this much cheaper
    min_outdoor_c: float | None = None  # colder than this: gas


@dataclass(slots=True)
class HeatHour:
    start: float
    end: float
    power_price: float | None = None  # per kWh of electricity
    outdoor_c: float | None = None
    cop: float | None = None
    cost_electric: float | None = None  # per kWh of heat
    cost_gas: float | None = None
    source: str | None = None
    reason: str = "unknown"


def cop_at(spec: HybridSpec, outdoor_c: float) -> float:
    per_deg = (spec.cop_mild - spec.cop_cold) / (MILD_C - COLD_C)
    return min(COP_MAX, max(COP_MIN, spec.cop_cold + per_deg * (outdoor_c - COLD_C)))


def gas_heat_cost(spec: HybridSpec, gas_price: float) -> float:
    return gas_price / max(0.1, spec.gas_kwh_m3 * spec.boiler_eff)


def decide(hour: HeatHour, spec: HybridSpec, gas_price: float | None, current: str | None) -> HeatHour:
    """Fill in the costs and the source of ``hour``. What is not known leaves the source as it is."""
    if hour.outdoor_c is not None:
        hour.cop = cop_at(spec, hour.outdoor_c)
        if hour.power_price is not None:
            hour.cost_electric = hour.power_price / hour.cop
    if gas_price is not None:
        hour.cost_gas = gas_heat_cost(spec, gas_price)
    if hour.outdoor_c is not None and spec.min_outdoor_c is not None and hour.outdoor_c < spec.min_outdoor_c:
        hour.source, hour.reason = GAS, "too_cold"
        return hour
    e, g = hour.cost_electric, hour.cost_gas
    if e is None or g is None:
        hour.source = current
        hour.reason = "no_temperature" if hour.outdoor_c is None else "no_gas_price" if g is None else "no_price"
        return hour
    cheapest = ELECTRIC if e <= g else GAS
    # the margin only holds the source it has now; without one the cheapest counts
    gain = abs(e - g)
    if current is not None and cheapest != current and gain < spec.margin * max(abs(e), abs(g)):
        hour.source, hour.reason = current, "small_difference"
    else:
        hour.source, hour.reason = cheapest, "cheapest"
    return hour


def plan_hours(hours: Sequence[HeatHour], spec: HybridSpec, gas_price: float | None, current: str | None) -> list[HeatHour]:
    out = []
    for h in hours:
        decide(h, spec, gas_price, current)
        current = h.source or current
        out.append(h)
    return out
