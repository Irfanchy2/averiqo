"""Market regime classification for one timeframe at its last closed candle.

Rules are evaluated in a fixed order and the first that holds is the regime; every condition that
holds is also listed in ``flags`` with a plain-language reason, so a decision made later can say
exactly why a regime was assigned:

1. ``insufficient_data``: fewer than ``min_bars`` candles, or an input indicator still warming up.
2. ``illiquid``: no range at all (ATR 0), recent volume far below its longer median, or the
   recent median spread is a large fraction of ATR.
3. ``high_volatility``: short ATR at least ``high_vol_ratio`` times the long ATR.
4. ``trending_up`` / ``trending_down``: ADX at or above ``adx_trend`` with +DI/-DI, the fast/slow
   EMA order and the close all pointing the same way.
5. ``ranging``: ADX below ``adx_range``.
6. ``transitional``: anything else (ADX between the two, or trend signals disagree).
"""

from __future__ import annotations

import math
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict

from averiqo.modules.analysis.params import RegimeParams
from averiqo.modules.analysis.series import FloatArray, Series

RegimeLabel = Literal[
    "insufficient_data",
    "illiquid",
    "high_volatility",
    "trending_up",
    "trending_down",
    "ranging",
    "transitional",
]


class Regime(BaseModel):
    model_config = ConfigDict(frozen=True)

    label: RegimeLabel
    flags: list[RegimeLabel]
    reasons: list[str]
    metrics: dict[str, float | None]


def _last(x: FloatArray) -> float:
    return float(x[-1]) if len(x) else math.nan


def _num(x: float) -> float | None:
    return None if math.isnan(x) else x


def classify_regime(
    s: Series,
    p: RegimeParams,
    *,
    adx: FloatArray,
    plus_di: FloatArray,
    minus_di: FloatArray,
    atr_short: FloatArray,
    atr_long: FloatArray,
    ema_fast: FloatArray,
    ema_slow: FloatArray,
) -> Regime:
    n = len(s)
    close = _last(s.close)
    a, pdi, mdi = _last(adx), _last(plus_di), _last(minus_di)
    atr_s, atr_l = _last(atr_short), _last(atr_long)
    ef, es = _last(ema_fast), _last(ema_slow)
    atr_ratio = atr_s / atr_l if atr_l and not math.isnan(atr_l) else math.nan

    vol_ratio = math.nan
    if n >= p.volume_short * 2:
        long_med = float(np.median(s.volume[-p.volume_long :]))
        if long_med > 0:
            vol_ratio = float(np.median(s.volume[-p.volume_short :])) / long_med
    spread_atr = math.nan
    recent_spread = s.spread[-p.volume_short :]
    if recent_spread.size and not np.isnan(recent_spread).all() and atr_s and not math.isnan(atr_s):
        spread_atr = float(np.nanmedian(recent_spread)) / atr_s

    metrics = {
        "close": _num(close),
        "adx": _num(a),
        "plus_di": _num(pdi),
        "minus_di": _num(mdi),
        "atr": _num(atr_s),
        "atr_long": _num(atr_l),
        "atr_ratio": _num(atr_ratio),
        "ema_fast": _num(ef),
        "ema_slow": _num(es),
        "volume_ratio": _num(vol_ratio),
        "spread_to_atr": _num(spread_atr),
    }

    if n < p.min_bars or any(math.isnan(v) for v in (a, pdi, mdi, atr_s, ef, es)):
        return Regime(
            label="insufficient_data",
            flags=["insufficient_data"],
            reasons=[f"{n} closed candles; indicators need at least {p.min_bars} and a full warm-up"],
            metrics=metrics,
        )

    flags: list[RegimeLabel] = []
    reasons: list[str] = []
    illiquid = []
    if atr_s == 0:
        illiquid.append("no price range (ATR 0)")
    if not math.isnan(vol_ratio) and vol_ratio < p.illiquid_volume_ratio:
        illiquid.append(f"recent volume {vol_ratio:.2f}x its longer median (< {p.illiquid_volume_ratio})")
    if not math.isnan(spread_atr) and spread_atr > p.illiquid_spread_atr:
        illiquid.append(f"median spread {spread_atr:.2f} ATR (> {p.illiquid_spread_atr})")
    if illiquid:
        flags.append("illiquid")
        reasons.extend(illiquid)
    if not math.isnan(atr_ratio) and atr_ratio >= p.high_vol_ratio:
        flags.append("high_volatility")
        reasons.append(f"ATR {atr_ratio:.2f}x its long average (>= {p.high_vol_ratio})")
    if a >= p.adx_trend:
        up = pdi > mdi and ef > es and close > es
        down = mdi > pdi and ef < es and close < es
        if up:
            flags.append("trending_up")
            reasons.append(f"ADX {a:.1f} >= {p.adx_trend}, +DI > -DI, EMA fast > slow, close above slow EMA")
        elif down:
            flags.append("trending_down")
            reasons.append(f"ADX {a:.1f} >= {p.adx_trend}, -DI > +DI, EMA fast < slow, close below slow EMA")
        else:
            reasons.append(f"ADX {a:.1f} is high but DI, EMA order and close disagree on direction")
    elif a < p.adx_range:
        flags.append("ranging")
        reasons.append(f"ADX {a:.1f} < {p.adx_range}")
    else:
        reasons.append(f"ADX {a:.1f} between {p.adx_range} and {p.adx_trend}")

    order: list[RegimeLabel] = ["illiquid", "high_volatility", "trending_up", "trending_down", "ranging"]
    label: RegimeLabel = next((f for f in order if f in flags), "transitional")
    return Regime(label=label, flags=flags or ["transitional"], reasons=reasons, metrics=metrics)
