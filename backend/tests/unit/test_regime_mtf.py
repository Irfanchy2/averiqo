"""Regime classification, per-timeframe bias, MTF alignment and the full engine's no-repaint property."""

from __future__ import annotations

from datetime import timedelta

import numpy as np
import pytest

from averiqo.core.timeframes import DayBoundary, Timeframe
from averiqo.modules.analysis.engine import (
    BiasReading,
    analyze_timeframe,
    analyze_timeframe_detail,
    bias_reading,
)
from averiqo.modules.analysis.mtf import MTF_ORDER, alignment, pivot_levels
from averiqo.modules.analysis.params import AnalysisParams, IndicatorParams, RegimeParams
from averiqo.modules.analysis.series import Series
from averiqo.modules.marketdata.schemas import Bar

from .analysis_fixtures import T0, random_walk_bars

PARAMS = AnalysisParams()


def synthetic(
    n: int,
    *,
    drift: float = 0.0,
    sigma: float = 1.0,
    tf: Timeframe = Timeframe.H1,
    seed: int = 3,
    volume: float = 500.0,
    spread: float = 0.2,
) -> list[Bar]:
    rng = np.random.default_rng(seed)
    close = 2000 + np.cumsum(drift + rng.normal(0, sigma, n))
    open_ = np.r_[close[0], close[:-1]]
    high = np.maximum(open_, close) + np.abs(rng.normal(0, sigma * 0.3, n))
    low = np.minimum(open_, close) - np.abs(rng.normal(0, sigma * 0.3, n))
    return [
        Bar(
            T0 + i * tf.nominal,
            float(open_[i]),
            float(high[i]),
            float(low[i]),
            float(close[i]),
            volume,
            spread,
            True,
        )
        for i in range(n)
    ]


def zigzag(n: int, *, direction: int = 1, tf: Timeframe = Timeframe.H1, seed: int = 1) -> list[Bar]:
    """Staircase trend: six candles with the trend, three against it, repeated; ends mid-impulse.
    Every impulse leg closes beyond the previous swing, so structure breaks are guaranteed."""
    rng = np.random.default_rng(seed)
    steps = np.array(([1.0] * 6 + [-0.8] * 3) * (n // 9 + 1))[:n] * direction
    steps[-4:] = direction * 1.0
    close = 2000 + np.cumsum(steps + rng.normal(0, 0.05, n))
    open_ = np.r_[close[0] - direction, close[:-1]]
    high = np.maximum(open_, close) + 0.2
    low = np.minimum(open_, close) - 0.2
    return [
        Bar(
            T0 + i * tf.nominal,
            float(open_[i]),
            float(high[i]),
            float(low[i]),
            float(close[i]),
            500,
            0.2,
            True,
        )
        for i in range(n)
    ]


def mean_reverting(n: int, *, seed: int = 0, k: float = 0.3) -> list[Bar]:
    """Ornstein-Uhlenbeck closes around 2000: no persistent direction."""
    rng = np.random.default_rng(seed)
    x, closes = 0.0, []
    for _ in range(n):
        x = x * (1 - k) + rng.normal(0, 1.0)
        closes.append(2000 + x)
    close = np.array(closes)
    open_ = np.r_[close[0], close[:-1]]
    high = np.maximum(open_, close) + np.abs(rng.normal(0, 0.3, n))
    low = np.minimum(open_, close) - np.abs(rng.normal(0, 0.3, n))
    return [
        Bar(
            T0 + i * Timeframe.H1.nominal,
            float(open_[i]),
            float(high[i]),
            float(low[i]),
            float(close[i]),
            500,
            0.2,
            True,
        )
        for i in range(n)
    ]


def run(bars: list[Bar], tf: Timeframe = Timeframe.H1, params: AnalysisParams = PARAMS):
    return analyze_timeframe(Series.from_bars(bars, tf, DayBoundary.utc()), params)


def test_strong_uptrend_is_trending_up_with_bullish_bias() -> None:
    a = run(zigzag(400))
    assert a.regime.label == "trending_up"
    assert a.bias.bias == "bullish" and a.bias.strength == "strong"
    assert a.structure.trend == "bullish"


def test_strong_downtrend_is_trending_down() -> None:
    a = run(zigzag(400, direction=-1))
    assert a.regime.label == "trending_down" and a.bias.bias == "bearish" and a.bias.strength == "strong"
    assert a.structure.last_break is not None and a.structure.last_break.direction == "bearish"


@pytest.mark.parametrize("seed", range(9))
def test_mean_reverting_market_is_ranging(seed: int) -> None:
    a = run(mean_reverting(400, seed=seed))
    assert a.regime.label == "ranging"
    assert a.regime.metrics["adx"] is not None and a.regime.metrics["adx"] < 20


def test_volatility_expansion_is_high_volatility() -> None:
    calm = synthetic(400, sigma=0.5, seed=4)
    wild = synthetic(40, sigma=6.0, seed=5)
    last = calm[-1]
    shifted = []
    for i, b in enumerate(wild):
        d = last.close - wild[0].open
        shifted.append(
            Bar(
                last.ts + (i + 1) * Timeframe.H1.nominal,
                b.open + d,
                b.high + d,
                b.low + d,
                b.close + d,
                500,
                0.2,
                True,
            )
        )
    a = run(calm + shifted)
    assert "high_volatility" in a.regime.flags
    assert a.regime.label in {"high_volatility", "illiquid"}
    assert a.regime.metrics["atr_ratio"] is not None and a.regime.metrics["atr_ratio"] >= 1.8


def test_volume_collapse_is_illiquid() -> None:
    bars = zigzag(400)
    thin = [Bar(b.ts, b.open, b.high, b.low, b.close, 20.0, b.spread, True) for b in bars[-25:]]
    a = run(bars[:-25] + thin)
    assert a.regime.label == "illiquid"
    assert any("volume" in r for r in a.regime.reasons)


def test_wide_spread_is_illiquid() -> None:
    bars = zigzag(400)
    wide = [Bar(b.ts, b.open, b.high, b.low, b.close, b.volume, 50.0, True) for b in bars]
    a = run(wide)
    assert a.regime.label == "illiquid" and any("spread" in r for r in a.regime.reasons)


def test_missing_volume_and_spread_do_not_imply_illiquid() -> None:
    bars = [Bar(b.ts, b.open, b.high, b.low, b.close, 0.0, None, True) for b in zigzag(400)]
    a = run(bars)
    assert a.regime.label == "trending_up"
    assert a.regime.metrics["volume_ratio"] is None and a.regime.metrics["spread_to_atr"] is None


def test_too_few_candles_is_insufficient_data() -> None:
    a = run(synthetic(40))
    assert a.regime.label == "insufficient_data" and a.regime.flags == ["insufficient_data"]
    empty = run([])
    assert empty.regime.label == "insufficient_data" and empty.close is None and empty.known_at is None


def test_regime_params_are_validated() -> None:
    with pytest.raises(ValueError):
        RegimeParams(adx_range=30, adx_trend=25)
    with pytest.raises(ValueError):
        IndicatorParams(ema_fast=50, ema_slow=20)


@pytest.mark.parametrize(
    ("trend", "close", "fast", "slow", "ema", "bias", "strength"),
    [
        ("bullish", 10, 9, 8, "bullish", "bullish", "strong"),
        ("bullish", 7, 7.5, 8, "bearish", "neutral", "none"),  # structure and EMAs disagree
        ("undefined", 10, 9, 8, "bullish", "bullish", "weak"),
        ("bearish", 9, 7, 8, "neutral", "bearish", "weak"),  # close above slow EMA, fast below it
        ("undefined", 9, 7, 8, "neutral", "neutral", "none"),
        ("bearish", 7, 7.5, 8, "bearish", "bearish", "strong"),
    ],
)
def test_bias_reading_table(
    trend: str, close: float, fast: float, slow: float, ema: str, bias: str, strength: str
) -> None:
    r = bias_reading(trend, close, fast, slow)
    assert (r.ema, r.bias, r.strength) == (ema, bias, strength)
    assert r.score == {"strong": 1.0, "weak": 0.5, "none": 0.0}[strength] * (-1 if bias == "bearish" else 1)


def _analyses(drift: float) -> dict[Timeframe, object]:
    out = {}
    for k, tf in enumerate(MTF_ORDER):
        out[tf] = run(zigzag(300, direction=1 if drift > 0 else -1, tf=tf, seed=20 + k), tf)
    return out


def test_alignment_all_bullish() -> None:
    al = alignment(_analyses(1.0))  # type: ignore[arg-type]
    assert al.direction == "bullish" and al.aligned and al.score == pytest.approx(100.0)
    assert al.used == list(MTF_ORDER) and al.conflicting == [] and al.missing == []


def test_alignment_weights_and_conflicts() -> None:
    analyses = _analyses(1.0)
    bear = BiasReading(structure="bearish", ema="bearish", bias="bearish", strength="strong", score=-1.0)
    for tf in (Timeframe.M15, Timeframe.M5, Timeframe.M1):
        analyses[tf] = analyses[tf].model_copy(update={"bias": bear})  # type: ignore[attr-defined]
    al = alignment(analyses)  # type: ignore[arg-type]
    # weights 4+3+3+2 bullish = 12, 2+1+1 bearish = 4, total 16: (12 - 4) / 16 = 50.
    assert al.score == pytest.approx(50.0)
    assert al.direction == "bullish" and not al.aligned
    assert al.conflicting == [Timeframe.M15, Timeframe.M5, Timeframe.M1]


def test_alignment_excludes_timeframes_without_data() -> None:
    analyses = _analyses(-1.0)
    analyses[Timeframe.W1] = run(synthetic(10, tf=Timeframe.W1), Timeframe.W1)
    del analyses[Timeframe.M1]
    al = alignment(analyses)  # type: ignore[arg-type]
    assert al.missing == [Timeframe.W1, Timeframe.M1]
    assert al.direction == "bearish" and al.aligned
    assert alignment({}).score is None


def test_pivot_levels_from_completed_period_only() -> None:
    bar = Bar(T0, 100, 110, 100, 105, 0, None, True)
    pv = pivot_levels("D1", bar)
    assert pv.classic["p"] == 105 and pv.classic["r1"] == 110 and pv.based_on == T0
    with pytest.raises(ValueError):
        pivot_levels("D1", Bar(T0, 100, 110, 100, 105, 0, None, False))


def test_vwap_anchors_restart_each_trading_day() -> None:
    bars = random_walk_bars(200, tf=Timeframe.M15)
    d = analyze_timeframe_detail(Series.from_bars(bars, Timeframe.M15, DayBoundary.utc()), PARAMS)
    assert d.analysis.vwap_anchor == "trading_day"
    day_start = next(i for i, c in enumerate(d.candles) if c.time == T0 + timedelta(days=1))
    c = d.candles[day_start]
    assert d.series.vwap[day_start] == pytest.approx((c.high + c.low + c.close) / 3)
    weekly = run(synthetic(50, tf=Timeframe.W1), Timeframe.W1)
    assert weekly.vwap_anchor is None and weekly.indicators.vwap is None


@pytest.mark.parametrize("cut", [150, 333, 599])
def test_engine_output_at_t_is_reproduced_from_truncated_data(cut: int) -> None:
    """The summary at the last candle depends only on candles up to it, and the indicator series of
    a longer run starts with exactly the truncated run's series (no repaint)."""
    s = Series.from_bars(random_walk_bars(600, tf=Timeframe.M15), Timeframe.M15, DayBoundary.utc())
    full = analyze_timeframe_detail(s, PARAMS)
    part = analyze_timeframe_detail(s.head(cut), PARAMS)
    assert part.events == full.events.as_of(s.close_times[cut - 1])
    for name, values in part.series:
        assert values == getattr(full.series, name)[:cut], name
    again = analyze_timeframe_detail(s.head(cut), PARAMS)
    assert again == part  # deterministic
