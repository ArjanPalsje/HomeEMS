"""One power over several batteries."""

from __future__ import annotations

import pytest

from core.fleet_split import Unit, split


def _unit(soc=50, cap=5, w=2500, **kw):
    return Unit(soc, 10, 100, cap, w, w, **kw)


def test_by_what_each_still_has() -> None:
    out = split(-3000, [_unit(90), _unit(30)])
    assert sum(out) == pytest.approx(-3000) and out[0] < out[1] < 0 and out[0] == pytest.approx(-2400, abs=1)


def test_nobody_above_its_limit_and_the_rest_to_the_others() -> None:
    out = split(4000, [_unit(20, w=1000), _unit(80, w=5000)])
    assert out[0] == pytest.approx(1000) and sum(out) == pytest.approx(4000)
    assert sum(split(9000, [_unit(), _unit()])) == pytest.approx(5000)


def test_empty_full_or_away_gets_nothing() -> None:
    assert split(-1000, [_unit(10), _unit(50)]) == pytest.approx([0, -1000])
    assert split(1000, [_unit(100), _unit(50)]) == pytest.approx([0, 1000])
    assert split(-1000, [_unit(usable=False), _unit()]) == pytest.approx([0, -1000])
    assert split(500, [_unit(usable=False)]) == [0]


def test_a_small_power_on_one_battery() -> None:
    out = split(-180, [_unit(60), _unit(50)])
    assert sorted(out)[1] == 0 and sum(out) == pytest.approx(-180)
