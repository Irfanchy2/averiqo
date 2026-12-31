"""Market structure: labelled fixtures, then no-repaint and look-ahead properties."""

from __future__ import annotations

import numpy as np
import pytest

from averiqo.core.timeframes import DayBoundary, Timeframe
from averiqo.modules.analysis import indicators as ind
from averiqo.modules.analysis.params import StructureParams
from averiqo.modules.analysis.series import Series
from averiqo.modules.analysis.structure import (
    analyze_structure,
    detect_equal_levels,
    detect_msnr,
    detect_swings,
)
from averiqo.modules.marketdata.schemas import Bar

from .analysis_fixtures import LABELLED, T0, random_walk_bars, series_from_ohlc

P1 = StructureParams(swing_left=1, swing_right=1, msnr_left=1, msnr_right=1)


def labelled():
    s = series_from_ohlc(LABELLED)
    return s, analyze_structure(s, P1, np.ones(len(s)))


def test_swings_on_labelled_sequence() -> None:
    _, r = labelled()
    got = [
        (sw.kind, sw.index, sw.price, sw.confirmed_index, sw.swept_index, sw.sweep) for sw in r.events.swings
    ]
    assert got == [
        ("high", 2, 12.0, 3, 7, "run"),
        ("low", 5, 9.7, 6, None, None),
        ("high", 8, 13.0, 9, None, None),
        ("low", 11, 11.1, 12, 13, "run"),
        ("high", 13, 12.3, 14, 16, "run"),
        ("low", 14, 10.5, 15, None, None),
    ]


def test_swing_confirmation_time_is_close_of_right_window() -> None:
    s, r = labelled()
    first = r.events.swings[0]
    assert first.time == T0 + 2 * Timeframe.M1.nominal
    assert first.confirmed_at == s.close_times[3] == T0 + 4 * Timeframe.M1.nominal


def test_bos_and_choch_on_labelled_sequence() -> None:
    _, r = labelled()
    got = [(b.kind, b.direction, b.level, b.swing_index, b.index) for b in r.events.breaks]
    assert got == [
        ("BOS", "bullish", 12.0, 2, 7),
        ("CHoCH", "bearish", 11.1, 11, 13),
        ("CHoCH", "bullish", 12.3, 13, 16),
    ]
    assert r.state.trend == "bullish"
    assert r.state.last_break is not None and r.state.last_break.index == 16


def test_order_blocks_on_labelled_sequence() -> None:
    _, r = labelled()
    got = [
        (ob.direction, ob.index, ob.top, ob.bottom, ob.break_index, ob.mitigated_index, ob.invalidated_index)
        for ob in r.events.order_blocks
    ]
    assert got == [
        ("bullish", 4, 11.0, 9.9, 7, 13, None),
        ("bearish", 12, 12.2, 11.5, 13, 16, 16),
        ("bullish", 14, 11.0, 10.5, 16, None, None),
    ]


def test_fair_value_gaps_on_labelled_sequence() -> None:
    _, r = labelled()
    got = [
        (g.direction, g.index, g.bottom, g.top, g.touched_index, g.filled_index)
        for g in r.events.fair_value_gaps
    ]
    assert got == [
        ("bullish", 7, 10.6, 11.4, 10, 14),
        ("bullish", 8, 11.6, 12.2, 9, 10),
        ("bearish", 10, 12.1, 12.2, 12, 12),
        ("bearish", 14, 11.0, 11.5, 15, 16),
        ("bullish", 16, 11.0, 11.2, None, None),
    ]
    assert r.events.fair_value_gaps[0].ce == pytest.approx(11.0)


def test_fvg_minimum_size_filter_uses_atr() -> None:
    s = series_from_ohlc(LABELLED)
    big = analyze_structure(s, StructureParams(swing_left=1, swing_right=1, fvg_min_atr=0.5), np.ones(len(s)))
    # only gaps of at least 0.5 survive: 10.6..11.4 (0.8) and 11.6..12.2 (0.6) and 11.0..11.5 (0.5)
    assert [g.index for g in big.events.fair_value_gaps] == [7, 8, 14]
    undefined = analyze_structure(s, StructureParams(fvg_min_atr=0.5), np.full(len(s), np.nan))
    assert undefined.events.fair_value_gaps == []


def test_premium_discount_dealing_range() -> None:
    _, r = labelled()
    dr = r.state.dealing_range
    assert dr is not None
    # last swing high 12.3 stretched to the 12.5 traded since; last swing low 10.5.
    assert (dr.high, dr.low, dr.equilibrium) == (12.5, 10.5, 11.5)
    assert dr.position == pytest.approx(0.95) and dr.zone == "premium"


def test_equal_highs_and_their_sweep() -> None:
    rows = [
        (1.0, 1.2, 0.8, 1.0),
        (1.0, 3.0, 0.9, 2.5),  # swing high 3.00
        (2.5, 2.6, 1.0, 1.2),
        (1.2, 3.05, 1.1, 2.9),  # swing high 3.05: within 0.1 of 3.00
        (2.9, 2.95, 1.5, 1.6),
        (1.6, 3.2, 1.5, 3.0),  # wick above 3.05, close back below: sweep
        (3.0, 3.1, 2.0, 2.1),
    ]
    s = series_from_ohlc(rows)
    swings = detect_swings(s, P1)
    eq = detect_equal_levels(s, swings, P1, np.ones(len(s)))
    assert len(eq) == 1
    e = eq[0]
    assert (e.kind, e.first_index, e.second_index, e.level, e.swept_index) == ("equal_highs", 1, 3, 3.05, 5)
    swept = next(sw for sw in swings if sw.index == 3)
    assert swept.sweep == "sweep"  # closed back below the level
    tight = detect_equal_levels(s, swings, StructureParams(equal_tolerance_atr=0.01), np.ones(len(s)))
    assert tight == []


def test_equal_levels_require_no_break_between() -> None:
    rows = [
        (1.0, 1.2, 0.8, 1.0),
        (1.0, 3.0, 0.9, 2.5),  # swing high 3.0
        (2.5, 2.6, 1.0, 1.2),
        (1.2, 4.0, 1.1, 2.0),  # swing high 4.0 between them
        (2.0, 2.1, 1.0, 1.1),
        (1.1, 3.02, 1.0, 1.5),  # swing high 3.02: equal to 3.0 in price but 4.0 traded in between
        (1.5, 1.6, 1.0, 1.1),
    ]
    s = series_from_ohlc(rows)
    eq = detect_equal_levels(s, detect_swings(s, P1), P1, np.ones(len(s)))
    assert [(e.first_index, e.second_index) for e in eq] == []


def test_msnr_a_and_v_levels_freshness() -> None:
    rows = [
        (1.0, 1.1, 0.9, 1.0),
        (1.0, 2.1, 0.9, 2.0),
        (2.0, 3.2, 1.9, 3.0),  # A level at close 3.0
        (3.0, 3.1, 1.9, 2.0),
        (2.0, 2.1, 0.4, 0.5),  # V level at close 0.5
        (0.5, 1.6, 0.45, 1.5),
        (1.5, 3.05, 1.4, 2.8),  # wick touches 3.0 (A tested), closes below; V still fresh
        (2.8, 3.5, 2.7, 3.4),  # closes above 3.0: A broken
    ]
    s = series_from_ohlc(rows)
    levels = detect_msnr(s, P1)
    a = next(lv for lv in levels if lv.kind == "A")
    v = next(lv for lv in levels if lv.kind == "V")
    assert (a.index, a.price, a.touched_index, a.broken_index) == (2, 3.0, 6, 7)
    assert (v.index, v.price, v.touched_index, v.broken_index) == (4, 0.5, None, None)


def test_series_rejects_incomplete_or_unordered_candles() -> None:
    good = Bar(T0, 1, 2, 0.5, 1.5, 1, None, True)
    with pytest.raises(ValueError, match="closed candles"):
        Series.from_bars(
            [good, Bar(T0 + Timeframe.M1.nominal, 1, 2, 0.5, 1.5, 1, None, False)],
            Timeframe.M1,
            DayBoundary.utc(),
        )
    with pytest.raises(ValueError, match="ascending"):
        Series.from_bars([good, good], Timeframe.M1, DayBoundary.utc())
    with pytest.raises(ValueError, match="inconsistent"):
        Series.from_bars([Bar(T0, 1, 0.9, 0.5, 1.5, 1, None, True)], Timeframe.M1, DayBoundary.utc())


# ---------------------------------------------------------------- properties


def _run(s: Series, p: StructureParams = StructureParams()):
    return analyze_structure(s, p, ind.atr(s.high, s.low, s.close, 14))


@pytest.mark.parametrize("cut", [30, 101, 257, 512, 799])
def test_structure_does_not_repaint(cut: int) -> None:
    """What an analysis at time t reported is exactly what the later, longer analysis says was known at t."""
    s = Series.from_bars(random_walk_bars(800), Timeframe.M15, DayBoundary.utc())
    full = _run(s)
    part = _run(s.head(cut))
    assert part.events == full.events.as_of(s.close_times[cut - 1])


def test_structure_ignores_future_perturbation() -> None:
    bars = random_walk_bars(700)
    k = 400
    rng = np.random.default_rng(5)
    moved = list(bars[: k + 1])
    for b in bars[k + 1 :]:
        d = float(rng.normal(0, 40))
        moved.append(
            Bar(b.ts, b.open + d, b.high + d + 3, b.low + d - 3, b.close + d, b.volume, b.spread, True)
        )
    a = _run(Series.from_bars(bars, Timeframe.M15, DayBoundary.utc()))
    b = _run(Series.from_bars(moved, Timeframe.M15, DayBoundary.utc()))
    t = bars[k].ts + Timeframe.M15.nominal
    assert a.events.as_of(t) == b.events.as_of(t)
    assert a.events != b.events  # the perturbation did change the future


def test_structure_is_deterministic_and_finds_events() -> None:
    s = Series.from_bars(random_walk_bars(800), Timeframe.M15, DayBoundary.utc())
    a, b = _run(s), _run(s)
    assert a == b
    ev = a.events
    assert ev.swings and ev.breaks and ev.order_blocks and ev.fair_value_gaps and ev.msnr_levels
    kinds = {x.kind for x in ev.breaks}
    assert kinds == {"BOS", "CHoCH"}
    for brk in ev.breaks:  # every break is a close beyond the swing it names
        close = float(s.close[brk.index])
        assert close > brk.level if brk.direction == "bullish" else close < brk.level
        swing = next(sw for sw in ev.swings if sw.index == brk.swing_index and sw.price == brk.level)
        assert swing.confirmed_index < brk.index
