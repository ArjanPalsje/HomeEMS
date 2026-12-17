from datetime import datetime, timezone

from core.battery_plan import BatterySpec
from core.consumption import ConsumptionForecast
from core.ev import EVPlanRequest
from core.grid import GridConnection
from core.planner import EVInput, PlannerConfig, make_plan
from core.price_forecast import PriceForecaster
from core.solar import SolarForecast
from core.tariff import DynamicTariff

H = 3600.0
T0 = datetime(2026, 11, 2, tzinfo=timezone.utc).timestamp()  # a Monday


def local(ts: float) -> tuple[int, int]:
    d = datetime.fromtimestamp(ts, timezone.utc)
    return d.weekday(), d.hour


def price(ts: float, level: float = 0.0, sun: float = 0.0) -> float:
    wd, hr = local(ts)
    base = 0.25 + (0.10 if 17 <= hr < 21 else 0.0) - (0.06 if 1 <= hr < 5 else 0.0)
    return base - (0.04 if wd >= 5 else 0.0) + level - 0.10 * sun


def blocks(start: float, hours: int, **kw) -> list:
    return [(start + i * H, start + (i + 1) * H, price(start + i * H, **kw)) for i in range(hours)]


def test_learns_the_day_shape_and_the_weekend() -> None:
    fc = PriceForecaster()
    now = T0 + 14 * 86400
    fc.learn(blocks(T0, 14 * 24 + 24), now)  # two weeks, and tomorrow's prices
    out = fc.predict(now + 24 * H, now + 96 * H, now, local)
    assert len(out) == 72
    assert max(abs(v - price(b0)) for b0, _b1, v in out) < 0.01  # the shape, also of the Saturday and Sunday
    assert fc.predict(now, now + H, now, local) and PriceForecaster().predict(now, now + H, now, local) == []


def test_level_of_the_last_days_carries_forward_and_fades() -> None:
    fc = PriceForecaster()
    now = T0 + 14 * 86400
    fc.learn(blocks(T0, 12 * 24), now)
    fc.learn(blocks(T0 + 12 * 86400, 3 * 24, level=0.08), now)  # the last days dearer (little wind, say)
    out = fc.predict(now + 24 * H, now + 96 * H, now, local)
    near = out[0][2] - price(out[0][0])
    far = out[-1][2] - price(out[-1][0])
    assert near > 0.04 and 0 < far < near


def test_error_is_measured_when_the_real_price_comes() -> None:
    fc = PriceForecaster()
    now = T0 + 14 * 86400
    fc.learn(blocks(T0, 14 * 24), now)
    assert fc.mae() is None and fc.margin() > 0  # before any error: a part of the usual spread
    fc.predict(now + 24 * H, now + 72 * H, now, local)
    fc.learn(blocks(now + 24 * H, 24, level=0.02), now + 30 * H)  # the next day's prices come: 2 ct higher
    assert abs(fc.mae() - 0.02) < 0.005 and abs(fc.margin() - 0.01) < 0.003
    again = PriceForecaster()
    again.restore(fc.to_dict())
    assert again.mae() == fc.mae() and len(again.hours) == len(fc.hours)


def test_sun_lowers_the_predicted_price() -> None:
    fc = PriceForecaster()
    now = T0 + 21 * 86400

    def sun_at(ts: float, k: int) -> float:
        hr = local(ts)[1]
        return (1.0 if k % 2 else 0.2) * max(0.0, 1 - abs(hr - 12) / 5)  # sunny and grey days in turn

    for i in range(21 * 24):
        t = T0 + i * H
        s = sun_at(t, i // 24)
        fc.observe_sun(t, 4 * s)
        fc.learn([(t, t + H, price(t, sun=s))], now)
    day = now + 2 * 86400
    sunny = {b0: v for b0, _b1, v in fc.predict(day, day + 86400, now, local, lambda a, b: 4 * sun_at(a, 1))}
    grey = {b0: v for b0, _b1, v in fc.predict(day, day + 86400, now, local, lambda a, b: 4 * sun_at(a, 0))}
    noon = day + 12 * H
    assert sunny[noon] < grey[noon] - 0.05
    assert abs(sunny[day + 2 * H] - grey[day + 2 * H]) < 1e-9  # at night the sun changes nothing


def _plan(fc_price: float, margin: float):
    """Known prices for 24 h at 0.30; then predicted ones at ``fc_price``; a car leaving in 60 h."""
    known = [(i * H, (i + 1) * H, 0.30) for i in range(24)]
    ahead = [(i * H, (i + 1) * H, fc_price) for i in range(24, 72)]
    tariff = DynamicTariff(import_blocks=known + ahead, forecast_from=24 * H, forecast_margin=margin)
    cons = ConsumptionForecast(timezone="UTC", extra_pct=0, fallback_w=500)
    grid = GridConnection(phases=1, fuse_a=25, voltage=230, safety_margin_a=0)
    bat = BatterySpec(capacity_kwh=5, soc=50, max_charge_w=2500, max_discharge_w=2500, charge_efficiency=0.95,
                      discharge_efficiency=((0, 0.95),), energy_step_kwh=0.1)
    ev = EVInput("ev", EVPlanRequest(energy_kwh=10, deadline=60 * H, min_power_w=1400, max_power_w=3700))
    return make_plan(0.0, tariff, cons, SolarForecast(), grid, bat, [ev], config=PlannerConfig(ahead_s=72 * H))


def test_car_waits_for_a_predicted_cheap_day_only_when_clearly_cheaper() -> None:
    plan = _plan(0.15, 0.03)
    assert plan.valid and plan.slots[-1].end <= 24 * H and plan.ahead  # the battery only plans with known prices
    assert len(plan.battery.dispatch) == len(plan.slots)
    power = plan.ev["ev"].power_by_slot
    assert len(power) == len(plan.slots) + len(plan.ahead)
    assert sum(power[len(plan.slots):]) > 0 and sum(power[:len(plan.slots)]) == 0  # moved to the cheap day
    assert all(s.predicted == 0.15 and abs(s.import_price - 0.18) < 1e-9 for s in plan.ahead)
    # a predicted price only a little lower: with the margin for its error the known price wins
    plan = _plan(0.28, 0.03)
    power = plan.ev["ev"].power_by_slot
    assert sum(power[len(plan.slots):]) == 0 and sum(power[:len(plan.slots)]) > 0


def test_one_odd_saturday_hour_is_no_pattern_but_a_cheaper_weekend_is() -> None:
    """With a week and a bit of prices: the one Saturday seen had a dear first hour (a jump at midnight). The next
    Saturday's first hour leans on all days' midnight, while the weekend stays cheaper over the whole day."""
    fc = PriceForecaster()
    now = T0 + 9 * 86400  # Wednesday of the second week: one weekend seen
    pts = blocks(T0, 9 * 24)
    sat0 = T0 + 5 * 86400  # the Saturday's midnight
    pts = [(b0, b1, v + 0.12 if b0 == sat0 else v) for b0, b1, v in pts]
    fc.learn(pts, now)
    out = {int(b0): v for b0, _b1, v in fc.predict(now, now + 5 * 86400, now, local)}
    nxt_sat0 = int(sat0 + 7 * 86400)
    assert out[nxt_sat0] < price(sat0) + 0.12 - 0.06  # not the odd hour again
    sat_noon, wed_noon = int(nxt_sat0 + 12 * H), int(now + 12 * H)
    assert out[sat_noon] < out[wed_noon] - 0.02  # the weekend is cheaper


def test_forecast_carries_on_from_the_last_known_price() -> None:
    """Where the known prices end, the forecast starts from them and goes to its pattern over a few hours: no jump
    of several cents in one hour."""
    fc = PriceForecaster()
    now = T0 + 14 * 86400
    fc.learn(blocks(T0, 14 * 24 - 2), now)
    end = T0 + (14 * 24 - 2) * H
    fc.learn([(end, end + H, price(end) - 0.07), (end + H, end + 2 * H, price(end + H) - 0.07)], now)
    out = fc.predict(end + 2 * H, end + 24 * H, now, local)
    first = out[0][2]
    # close to where the known prices left off: well under half of the 7 ct the pattern alone would jump
    assert abs(first - (price(end + 2 * H) - 0.07)) < 0.035
    assert abs(out[-1][2] - price(out[-1][0])) < abs(first - price(out[0][0]))  # and back to the pattern
