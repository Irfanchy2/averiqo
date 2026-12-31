"""Technical indicators on closed-candle arrays.

Conventions (documented in docs/ANALYSIS_ENGINE.md):

* Every function is causal: output ``i`` depends only on inputs ``0..i``. Appending candles never
  changes an earlier output, which the no-repaint tests check.
* Outputs have the input's length. Values that are not yet defined (warm-up) are ``NaN``.
* Recursive averages (EMA, Wilder's RMA) are seeded with the simple mean of their first ``n``
  valid inputs, the convention TA-Lib and TradingView document. A seed, then a recursion, is a
  sequential computation; it is a tight loop over floats rather than a numpy expression.
* Standard deviations are population deviations (``ddof = 0``), as Bollinger defined the bands.
* Volume is whatever the source reports. For Dukascopy and MT5 that is tick volume, so VWAP here is
  tick-volume weighted, not exchange-volume weighted.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from averiqo.modules.analysis.series import FloatArray, IntArray


def _check_period(n: int) -> None:
    if n < 1:
        raise ValueError("period must be >= 1")


def _nan_like(x: FloatArray) -> FloatArray:
    return np.full(x.shape, np.nan, dtype=np.float64)


def first_valid(x: FloatArray) -> int:
    """Index of the first non-NaN value, or ``len(x)`` when there is none."""
    valid = np.flatnonzero(~np.isnan(x))
    return int(valid[0]) if valid.size else len(x)


def sma(x: FloatArray, n: int) -> FloatArray:
    """Simple moving average of the last ``n`` values; NaN while any of them is NaN."""
    _check_period(n)
    out = _nan_like(x)
    if len(x) >= n:
        out[n - 1 :] = sliding_window_view(x, n).mean(axis=1)
    return out


def _seeded_recursive(x: FloatArray, n: int, alpha: float) -> FloatArray:
    """``y[t] = alpha * x[t] + (1 - alpha) * y[t-1]``, seeded with the mean of the first ``n`` valid
    values. Leading NaNs are skipped; a NaN after the seed propagates."""
    _check_period(n)
    out = _nan_like(x)
    start = first_valid(x)
    seed_at = start + n - 1
    if seed_at >= len(x):
        return out
    values = x.tolist()
    prev = math.fsum(values[start : seed_at + 1]) / n
    out[seed_at] = prev
    keep = 1.0 - alpha
    for i in range(seed_at + 1, len(values)):
        prev = alpha * values[i] + keep * prev
        out[i] = prev
    return out


def ema(x: FloatArray, n: int) -> FloatArray:
    """Exponential moving average, ``alpha = 2 / (n + 1)``, seeded with an SMA."""
    return _seeded_recursive(x, n, 2.0 / (n + 1))


def rma(x: FloatArray, n: int) -> FloatArray:
    """Wilder's moving average (smoothed MA), ``alpha = 1 / n``, seeded with an SMA."""
    return _seeded_recursive(x, n, 1.0 / n)


def rsi(close: FloatArray, n: int = 14) -> FloatArray:
    """Wilder's RSI. First defined at index ``n``. 100 when there were no losses, 0 when there were
    no gains."""
    change = np.full(close.shape, np.nan)
    change[1:] = np.diff(close)
    gain = np.where(np.isnan(change), np.nan, np.maximum(change, 0.0))
    loss = np.where(np.isnan(change), np.nan, np.maximum(-change, 0.0))
    up = rma(gain, n)
    down = rma(loss, n)
    out = _nan_like(close)
    valid = ~np.isnan(up) & ~np.isnan(down)
    with np.errstate(divide="ignore", invalid="ignore"):
        rs = up / down
        out[valid] = 100.0 - 100.0 / (1.0 + rs[valid])
    out[valid & (down == 0)] = 100.0
    out[valid & (down != 0) & (up == 0)] = 0.0
    return out


def true_range(
    high: FloatArray, low: FloatArray, close: FloatArray, *, first_bar: str = "range"
) -> FloatArray:
    """``max(high - low, |high - prev close|, |low - prev close|)``.

    The first candle has no previous close: ``first_bar="range"`` uses ``high - low`` there (the ATR
    convention), ``first_bar="nan"`` leaves it undefined (the DMI convention).
    """
    if first_bar not in ("range", "nan"):
        raise ValueError("first_bar must be 'range' or 'nan'")
    tr = high - low
    if len(tr) > 1:
        prev = close[:-1]
        tr[1:] = np.maximum.reduce([high[1:] - low[1:], np.abs(high[1:] - prev), np.abs(low[1:] - prev)])
    if first_bar == "nan" and len(tr):
        tr[0] = np.nan
    return tr


def atr(high: FloatArray, low: FloatArray, close: FloatArray, n: int = 14) -> FloatArray:
    """Average true range: Wilder's RMA of the true range. First defined at index ``n - 1``."""
    return rma(true_range(high, low, close), n)


@dataclass(frozen=True)
class Dmi:
    plus_di: FloatArray
    minus_di: FloatArray
    adx: FloatArray


def dmi(high: FloatArray, low: FloatArray, close: FloatArray, n: int = 14, adx_n: int = 14) -> Dmi:
    """Wilder's directional movement index and ADX.

    +DM is the up-move when it exceeds the down-move and is positive, else 0 (and vice versa for
    -DM). DI = 100 * RMA(DM) / RMA(TR); DX = 100 * |+DI - -DI| / (+DI + -DI); ADX = RMA(DX).
    +DI/-DI are first defined at index ``n``, ADX at ``n + adx_n - 1``. Where the smoothed true
    range is 0 (no movement at all) both DIs are 0.
    """
    up = np.full(high.shape, np.nan)
    down = np.full(high.shape, np.nan)
    up[1:] = high[1:] - high[:-1]
    down[1:] = low[:-1] - low[1:]
    valid = ~np.isnan(up)
    plus_dm = np.where(valid, np.where((up > down) & (up > 0), up, 0.0), np.nan)
    minus_dm = np.where(valid, np.where((down > up) & (down > 0), down, 0.0), np.nan)
    tr_s = rma(true_range(high, low, close, first_bar="nan"), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        plus = np.where(tr_s == 0, 0.0, 100.0 * rma(plus_dm, n) / tr_s)
        minus = np.where(tr_s == 0, 0.0, 100.0 * rma(minus_dm, n) / tr_s)
        total = plus + minus
        dx = 100.0 * np.abs(plus - minus) / np.where(total == 0, 1.0, total)
    plus[np.isnan(tr_s)] = np.nan
    minus[np.isnan(tr_s)] = np.nan
    dx[np.isnan(tr_s)] = np.nan
    return Dmi(plus_di=plus, minus_di=minus, adx=rma(dx, adx_n))


@dataclass(frozen=True)
class Macd:
    macd: FloatArray
    signal: FloatArray
    histogram: FloatArray


def macd(close: FloatArray, fast: int = 12, slow: int = 26, signal: int = 9) -> Macd:
    """MACD line = EMA(fast) - EMA(slow); signal = EMA of the MACD line; histogram = difference."""
    if fast >= slow:
        raise ValueError("fast period must be shorter than slow period")
    line = ema(close, fast) - ema(close, slow)
    sig = ema(line, signal)
    return Macd(macd=line, signal=sig, histogram=line - sig)


@dataclass(frozen=True)
class Bands:
    basis: FloatArray
    upper: FloatArray
    lower: FloatArray


def bollinger(close: FloatArray, n: int = 20, k: float = 2.0) -> Bands:
    """Bollinger Bands: SMA(n) +/- k population standard deviations of the last ``n`` closes."""
    _check_period(n)
    basis = sma(close, n)
    dev = _nan_like(close)
    if len(close) >= n:
        dev[n - 1 :] = sliding_window_view(close, n).std(axis=1, ddof=0)
    return Bands(basis=basis, upper=basis + k * dev, lower=basis - k * dev)


def anchored_vwap(
    high: FloatArray, low: FloatArray, close: FloatArray, volume: FloatArray, anchors: IntArray
) -> FloatArray:
    """VWAP of the typical price (H+L+C)/3 that restarts whenever ``anchors`` changes value.

    ``anchors[i]`` identifies the period candle ``i`` belongs to (e.g. its trading day). NaN until the
    period has traded some volume.
    """
    n = len(close)
    out = _nan_like(close)
    if n == 0:
        return out
    typical = (high + low + close) / 3.0
    pv = typical * volume
    starts = np.ones(n, dtype=bool)
    starts[1:] = anchors[1:] != anchors[:-1]
    group = np.cumsum(starts) - 1
    start_idx = np.flatnonzero(starts)
    cum_pv = np.cumsum(pv)
    cum_v = np.cumsum(volume)
    base_pv = (cum_pv - pv)[start_idx][group]
    base_v = (cum_v - volume)[start_idx][group]
    sess_pv = cum_pv - base_pv
    sess_v = cum_v - base_v
    ok = sess_v > 0
    out[ok] = sess_pv[ok] / sess_v[ok]
    return out


def rolling_max(x: FloatArray, n: int) -> FloatArray:
    _check_period(n)
    out = _nan_like(x)
    if len(x) >= n:
        out[n - 1 :] = sliding_window_view(x, n).max(axis=1)
    return out


def rolling_min(x: FloatArray, n: int) -> FloatArray:
    _check_period(n)
    out = _nan_like(x)
    if len(x) >= n:
        out[n - 1 :] = sliding_window_view(x, n).min(axis=1)
    return out


def classic_pivots(high: float, low: float, close: float) -> dict[str, float]:
    """Floor-trader pivots for the next period from one completed period's high, low and close."""
    p = (high + low + close) / 3.0
    rng = high - low
    return {
        "p": p,
        "r1": 2 * p - low,
        "s1": 2 * p - high,
        "r2": p + rng,
        "s2": p - rng,
        "r3": high + 2 * (p - low),
        "s3": low - 2 * (high - p),
    }


def fibonacci_pivots(high: float, low: float, close: float) -> dict[str, float]:
    p = (high + low + close) / 3.0
    rng = high - low
    return {
        "p": p,
        "r1": p + 0.382 * rng,
        "s1": p - 0.382 * rng,
        "r2": p + 0.618 * rng,
        "s2": p - 0.618 * rng,
        "r3": p + rng,
        "s3": p - rng,
    }


def camarilla_pivots(high: float, low: float, close: float) -> dict[str, float]:
    rng = high - low
    return {
        "r1": close + rng * 1.1 / 12,
        "s1": close - rng * 1.1 / 12,
        "r2": close + rng * 1.1 / 6,
        "s2": close - rng * 1.1 / 6,
        "r3": close + rng * 1.1 / 4,
        "s3": close - rng * 1.1 / 4,
        "r4": close + rng * 1.1 / 2,
        "s4": close - rng * 1.1 / 2,
    }
