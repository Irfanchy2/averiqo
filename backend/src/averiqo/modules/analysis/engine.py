"""One-timeframe analysis: indicators, structure, regime and bias from a closed-candle series."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict

from averiqo.core.timeframes import Timeframe, floor_to_timeframe
from averiqo.modules.analysis import indicators as ind
from averiqo.modules.analysis.params import AnalysisParams
from averiqo.modules.analysis.regime import Regime, classify_regime
from averiqo.modules.analysis.series import FloatArray, Series
from averiqo.modules.analysis.structure import (
    ActiveLevels,
    StructureEvents,
    StructureState,
    active_levels,
    analyze_structure,
)

Bias = Literal["bullish", "bearish", "neutral"]


def _num(x: float) -> float | None:
    return None if math.isnan(x) else float(x)


def _list(x: FloatArray) -> list[float | None]:
    return [None if math.isnan(v) else v for v in x.tolist()]


class IndicatorValues(BaseModel):
    """Indicator values at the last closed candle. ``None`` while an indicator is warming up."""

    model_config = ConfigDict(frozen=True)

    ema_fast: float | None
    ema_slow: float | None
    ema_trend: float | None
    rsi: float | None
    atr: float | None
    adx: float | None
    plus_di: float | None
    minus_di: float | None
    macd: float | None
    macd_signal: float | None
    macd_histogram: float | None
    bb_upper: float | None
    bb_basis: float | None
    bb_lower: float | None
    vwap: float | None


class IndicatorSeries(BaseModel):
    """Full indicator series aligned with ``candles`` (for chart overlays)."""

    model_config = ConfigDict(frozen=True)

    ema_fast: list[float | None]
    ema_slow: list[float | None]
    ema_trend: list[float | None]
    bb_upper: list[float | None]
    bb_basis: list[float | None]
    bb_lower: list[float | None]
    vwap: list[float | None]
    rsi: list[float | None]
    atr: list[float | None]
    adx: list[float | None]
    macd: list[float | None]
    macd_signal: list[float | None]
    macd_histogram: list[float | None]


class BiasReading(BaseModel):
    """Directional read of one timeframe from two independent inputs.

    ``structure`` is the BOS/CHoCH trend. ``ema`` is bullish when the close is above the slow EMA and
    the fast EMA is above the slow one (bearish mirrored). Agreement gives a strong bias, one neutral
    input a weak one, disagreement a neutral one. ``score`` is their mean (-1..1).
    """

    model_config = ConfigDict(frozen=True)

    structure: Bias
    ema: Bias
    bias: Bias
    strength: Literal["strong", "weak", "none"]
    score: float


class Candle(BaseModel):
    model_config = ConfigDict(frozen=True)

    time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


class TimeframeAnalysis(BaseModel):
    model_config = ConfigDict(frozen=True)

    timeframe: Timeframe
    bars: int
    first_open: datetime | None
    last_open: datetime | None
    known_at: datetime | None  # close of the last candle: nothing later was used
    close: float | None
    vwap_anchor: str | None
    indicators: IndicatorValues
    structure: StructureState
    active: ActiveLevels
    regime: Regime
    bias: BiasReading


class TimeframeDetail(BaseModel):
    """``TimeframeAnalysis`` plus every structure event and the indicator series."""

    model_config = ConfigDict(frozen=True)

    analysis: TimeframeAnalysis
    candles: list[Candle]
    events: StructureEvents
    series: IndicatorSeries


def _vwap_anchors(s: Series) -> tuple[np.ndarray, str | None]:
    """Intraday VWAP restarts each trading day, D1 each week; W1 has no anchor."""
    if s.timeframe == Timeframe.W1:
        return np.zeros(0, dtype=np.int64), None
    period = Timeframe.W1 if s.timeframe == Timeframe.D1 else Timeframe.D1
    cache: dict[datetime, int] = {}
    keys = np.empty(len(s), dtype=np.int64)
    for i, t in enumerate(s.open_times):
        hour = t.replace(minute=0, second=0, microsecond=0)
        if hour not in cache:
            cache[hour] = int(floor_to_timeframe(hour, period, s.boundary).timestamp())
        keys[i] = cache[hour]
    return keys, "week" if period == Timeframe.W1 else "trading_day"


def _sign(b: Bias) -> int:
    return {"bullish": 1, "bearish": -1, "neutral": 0}[b]


def bias_reading(trend: str, close: float, ema_fast: float, ema_slow: float) -> BiasReading:
    structure: Bias = "bullish" if trend == "bullish" else "bearish" if trend == "bearish" else "neutral"
    ema: Bias = "neutral"
    if not (math.isnan(ema_fast) or math.isnan(ema_slow) or math.isnan(close)):
        if close > ema_slow and ema_fast > ema_slow:
            ema = "bullish"
        elif close < ema_slow and ema_fast < ema_slow:
            ema = "bearish"
    a, b = _sign(structure), _sign(ema)
    if a and b and a != b:
        return BiasReading(structure=structure, ema=ema, bias="neutral", strength="none", score=0.0)
    total = a + b
    bias: Bias = "bullish" if total > 0 else "bearish" if total < 0 else "neutral"
    strength: Literal["strong", "weak", "none"] = "strong" if abs(total) == 2 else "weak" if total else "none"
    return BiasReading(structure=structure, ema=ema, bias=bias, strength=strength, score=total / 2)


def _compute(s: Series, params: AnalysisParams) -> tuple[TimeframeAnalysis, StructureEvents, IndicatorSeries]:
    ip = params.indicators
    h, lo, c, v = s.high, s.low, s.close, s.volume
    ema_fast, ema_slow, ema_trend = ind.ema(c, ip.ema_fast), ind.ema(c, ip.ema_slow), ind.ema(c, ip.ema_trend)
    rsi = ind.rsi(c, ip.rsi)
    atr = ind.atr(h, lo, c, ip.atr)
    atr_long = ind.atr(h, lo, c, params.regime.atr_long)
    dmi = ind.dmi(h, lo, c, ip.adx, ip.adx)
    macd = ind.macd(c, ip.macd_fast, ip.macd_slow, ip.macd_signal)
    bands = ind.bollinger(c, ip.bb_period, ip.bb_k)
    anchors, anchor_name = _vwap_anchors(s)
    vwap = ind.anchored_vwap(h, lo, c, v, anchors) if anchor_name else np.full(len(s), np.nan)

    structure = analyze_structure(s, params.structure, atr)
    regime = classify_regime(
        s,
        params.regime,
        adx=dmi.adx,
        plus_di=dmi.plus_di,
        minus_di=dmi.minus_di,
        atr_short=atr,
        atr_long=atr_long,
        ema_fast=ema_fast,
        ema_slow=ema_slow,
    )

    def last(x: FloatArray) -> float:
        return float(x[-1]) if len(x) else math.nan

    close = last(c)
    values = IndicatorValues(
        ema_fast=_num(last(ema_fast)),
        ema_slow=_num(last(ema_slow)),
        ema_trend=_num(last(ema_trend)),
        rsi=_num(last(rsi)),
        atr=_num(last(atr)),
        adx=_num(last(dmi.adx)),
        plus_di=_num(last(dmi.plus_di)),
        minus_di=_num(last(dmi.minus_di)),
        macd=_num(last(macd.macd)),
        macd_signal=_num(last(macd.signal)),
        macd_histogram=_num(last(macd.histogram)),
        bb_upper=_num(last(bands.upper)),
        bb_basis=_num(last(bands.basis)),
        bb_lower=_num(last(bands.lower)),
        vwap=_num(last(vwap)),
    )
    analysis = TimeframeAnalysis(
        timeframe=s.timeframe,
        bars=len(s),
        first_open=s.open_times[0] if len(s) else None,
        last_open=s.open_times[-1] if len(s) else None,
        known_at=s.close_times[-1] if len(s) else None,
        close=_num(close),
        vwap_anchor=anchor_name,
        indicators=values,
        structure=structure.state,
        active=active_levels(structure.events, close),
        regime=regime,
        bias=bias_reading(structure.state.trend, close, last(ema_fast), last(ema_slow)),
    )
    series = IndicatorSeries(
        ema_fast=_list(ema_fast),
        ema_slow=_list(ema_slow),
        ema_trend=_list(ema_trend),
        bb_upper=_list(bands.upper),
        bb_basis=_list(bands.basis),
        bb_lower=_list(bands.lower),
        vwap=_list(vwap),
        rsi=_list(rsi),
        atr=_list(atr),
        adx=_list(dmi.adx),
        macd=_list(macd.macd),
        macd_signal=_list(macd.signal),
        macd_histogram=_list(macd.histogram),
    )
    return analysis, structure.events, series


def analyze_timeframe(s: Series, params: AnalysisParams) -> TimeframeAnalysis:
    return _compute(s, params)[0]


def analyze_timeframe_detail(s: Series, params: AnalysisParams) -> TimeframeDetail:
    analysis, events, series = _compute(s, params)
    candles = [
        Candle(
            time=s.open_times[i],
            open=float(s.open[i]),
            high=float(s.high[i]),
            low=float(s.low[i]),
            close=float(s.close[i]),
            volume=float(s.volume[i]),
        )
        for i in range(len(s))
    ]
    return TimeframeDetail(analysis=analysis, candles=candles, events=events, series=series)
