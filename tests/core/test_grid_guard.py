from core.grid_guard import GridGuard

V = 230.0


def _run(g: GridGuard, house_a: float, steps: int, t0: float = 0.0, charger: bool = False, max_w: float = 3000.0):
    """The battery's help lowers the phase current at once (the meter sees it)."""
    t = t0
    for _ in range(steps):
        phase = max(0.0, house_a - g.help_w / V)
        g.step(t, phase, charger, max_w)
        t += 1.0
    return max(0.0, house_a - g.help_w / V), t


def test_stays_out_below_the_limit():
    g = GridGuard(27.0)
    phase, _ = _run(g, 26.0, 60)
    assert g.help_w == 0 and not g.active


def test_brings_the_phase_below_the_limit_and_holds():
    g = GridGuard(27.0)
    phase, t = _run(g, 31.0, 30)
    assert g.active and 24.5 <= phase <= 27.0
    held = g.help_w
    phase, t = _run(g, 31.0, 30, t)
    assert abs(g.help_w - held) < 1e-6  # in the band below the limit it holds: no swinging


def test_gives_the_help_back_slowly_once_the_load_drops():
    g = GridGuard(27.0)
    _, t = _run(g, 31.0, 30)
    phase, t = _run(g, 20.0, 3, t)
    assert g.active  # not all at once
    _, t = _run(g, 20.0, 120, t)
    assert g.help_w == 0 and not g.active


def test_waits_for_the_charger_first():
    g = GridGuard(27.0)
    _, t = _run(g, 28.0, 10, charger=True)
    assert g.help_w == 0  # the car still goes lower: its turn first
    _, t = _run(g, 28.0, 10, t, charger=True)
    assert g.active  # it did not get below the limit in time: the battery helps after all
    g2 = GridGuard(27.0)
    _run(g2, 31.0, 2, charger=True)
    assert g2.active  # far above the limit: no waiting


def test_no_more_than_the_battery_can_give():
    g = GridGuard(27.0)
    phase, _ = _run(g, 40.0, 30, max_w=1000.0)
    assert g.help_w == 1000.0 and phase > 27


def test_exporting_gives_room_it_is_not_load() -> None:
    """Without phase meters: export spreads as negative current, so a charger may take the export plus the limit."""
    from custom_components.homeems.core.grid import GridConnection

    g = GridConnection(phases=1, fuse_a=35, safety_margin_a=1)
    i = g.phase_currents_from_power(-6900, 230)
    assert i == [-30.0]
    assert g.headroom_a(i) == [64.0]
    g3 = GridConnection(phases=3, fuse_a=25, safety_margin_a=1)
    assert g3.headroom_a(g3.phase_currents_from_power(6900, 230)) == [14.0, 14.0, 14.0]
