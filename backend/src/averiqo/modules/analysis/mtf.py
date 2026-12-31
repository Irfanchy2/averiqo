"""Top-down multi-timeframe alignment (W1 -> M1) and reference pivot levels."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from averiqo.core.timeframes import Timeframe
from averiqo.modules.analysis import indicators as ind
from averiqo.modules.analysis.engine import Bias, TimeframeAnalysis
from averiqo.modules.marketdata.schemas import Bar

MTF_ORDER: tuple[Timeframe, ...] = (
    Timeframe.W1,
    Timeframe.D1,
    Timeframe.H4,
    Timeframe.H1,
    Timeframe.M15,
    Timeframe.M5,
    Timeframe.M1,
)

# Higher timeframes carry more weight in the alignment score; the weights are part of the engine
# version and documented in docs/ANALYSIS_ENGINE.md.
MTF_WEIGHTS: dict[Timeframe, int] = {
    Timeframe.W1: 4,
    Timeframe.D1: 3,
    Timeframe.H4: 3,
    Timeframe.H1: 2,
    Timeframe.M15: 2,
    Timeframe.M5: 1,
    Timeframe.M1: 1,
}


class Alignment(BaseModel):
    """Weighted agreement of the per-timeframe biases.

    ``score`` is ``100 * sum(weight * bias score) / sum(weight)`` over timeframes with enough data,
    so -100 is every timeframe strongly bearish and +100 every one strongly bullish. ``direction`` is
    bullish at +25 or more and bearish at -25 or less. ``aligned`` means every usable timeframe has
    the same non-neutral bias. This is an input to the Phase 3 setup score, not a trade signal.
    """

    model_config = ConfigDict(frozen=True)

    score: float | None
    direction: Bias
    aligned: bool
    used: list[Timeframe]
    missing: list[Timeframe]
    agreeing: list[Timeframe]
    conflicting: list[Timeframe]
    neutral: list[Timeframe]


def alignment(analyses: dict[Timeframe, TimeframeAnalysis]) -> Alignment:
    used = [tf for tf in MTF_ORDER if tf in analyses and analyses[tf].regime.label != "insufficient_data"]
    missing = [tf for tf in MTF_ORDER if tf not in used]
    if not used:
        return Alignment(
            score=None,
            direction="neutral",
            aligned=False,
            used=[],
            missing=missing,
            agreeing=[],
            conflicting=[],
            neutral=[],
        )
    total_w = sum(MTF_WEIGHTS[tf] for tf in used)
    score = 100.0 * sum(MTF_WEIGHTS[tf] * analyses[tf].bias.score for tf in used) / total_w
    direction: Bias = "bullish" if score >= 25 else "bearish" if score <= -25 else "neutral"
    biases = {tf: analyses[tf].bias.bias for tf in used}
    opposite = {"bullish": "bearish", "bearish": "bullish"}.get(direction)
    agreeing = [tf for tf in used if direction != "neutral" and biases[tf] == direction]
    conflicting = [tf for tf in used if opposite is not None and biases[tf] == opposite]
    neutral = [tf for tf in used if biases[tf] == "neutral"]
    aligned = direction != "neutral" and len(agreeing) == len(used)
    return Alignment(
        score=round(score, 6),
        direction=direction,
        aligned=aligned,
        used=used,
        missing=missing,
        agreeing=agreeing,
        conflicting=conflicting,
        neutral=neutral,
    )


class PivotLevels(BaseModel):
    """Pivots for the period after the completed candle opened at ``based_on``."""

    model_config = ConfigDict(frozen=True)

    period: Literal["D1", "W1"]
    based_on: datetime
    high: float
    low: float
    close: float
    classic: dict[str, float]
    fibonacci: dict[str, float]
    camarilla: dict[str, float]


def pivot_levels(period: Literal["D1", "W1"], bar: Bar) -> PivotLevels:
    if not bar.is_complete:
        raise ValueError("pivots are only computed from a completed period")
    return PivotLevels(
        period=period,
        based_on=bar.ts,
        high=bar.high,
        low=bar.low,
        close=bar.close,
        classic=ind.classic_pivots(bar.high, bar.low, bar.close),
        fibonacci=ind.fibonacci_pivots(bar.high, bar.low, bar.close),
        camarilla=ind.camarilla_pivots(bar.high, bar.low, bar.close),
    )
