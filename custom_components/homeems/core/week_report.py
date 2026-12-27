"""The week that ended: what it cost and saved, what stood out, and one thing worth doing.

The advice is the one with the most money behind it; every candidate gives its own amount per week, reckoned from what
was measured. Nothing worth it: no advice, rather than a filler.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

MIN_DAYS = 4  # measured days in the week before it is reported
WORTH = 0.5  # per week, in the currency at prices around 0.25 per kWh (scaled with the price)


def notable_device(now: dict[str, float], before: dict[str, float], days: float, days_before: float) -> dict | None:
    """The device whose use changed most against the week before (kWh per day, brought back to a week)."""
    if days < MIN_DAYS or days_before < MIN_DAYS:
        return None
    best: dict[str, Any] | None = None
    for sid in now.keys() | before.keys():
        a, b = now.get(sid, 0.0) / days * 7, before.get(sid, 0.0) / days_before * 7
        diff = a - b
        if abs(diff) < max(1.0, 0.25 * max(a, b)):
            continue
        if best is None or abs(diff) > abs(best["diff"]):
            best = {"dev": sid, "kwh": round(a, 1), "before": round(b, 1), "diff": round(diff, 1)}
    return best


def dear_hours(rows: Sequence[tuple[float, float]]) -> dict | None:
    """``rows``: (kWh from the grid, price) per hour. What the dearest fifth of the hours took, and what the same energy
    would have saved in the cheapest half."""
    rows = [(k, p) for k, p in rows if p is not None]
    if len(rows) < 72:
        return None
    prices = sorted(p for _k, p in rows)
    high, low = prices[int(0.8 * len(prices))], prices[: len(prices) // 2]
    cheap = sum(low) / len(low)
    kwh = sum(k for k, p in rows if p >= high)
    cost = sum(k * (p - cheap) for k, p in rows if p >= high)
    return {"kwh": kwh, "gain": 0.5 * cost, "from": high}  # half of it can move at best


def advice(x: dict[str, Any], price: float) -> dict | None:
    """The one thing worth doing: {"key", "gain" per week, values}. ``x``: what is known of the week."""
    out: list[dict] = []
    if (r := x.get("standby")) is not None:
        out.append({"key": "standby", "gain": r["more_w"] * 168 / 1000 * price, "w": r["more_w"]})
    if (d := x.get("dear")) is not None:
        out.append({"key": "dear_hours", "gain": d["gain"], "kwh": round(d["kwh"], 1), "from": round(d["from"], 4)})
    exp, ip, ep = x.get("exp_kwh") or 0.0, price, x.get("export_price")
    if x.get("solar") and not x.get("net_metering") and ep is not None and exp > 5:
        out.append({"key": "use_sun", "gain": 0.3 * exp * max(0.0, ip - ep), "kwh": round(exp, 1)})
    if (e := x.get("efficiency")) is not None:
        out.append({"key": "efficiency", "gain": e["gain"], "plan": e["plan"], "measured": e["measured"]})
    limit = WORTH * max(price, 0.01) / 0.25
    out = [a for a in out if a["gain"] >= limit]
    if not out:
        return None
    best = max(out, key=lambda a: a["gain"])
    return {**best, "gain": round(best["gain"], 2)}
