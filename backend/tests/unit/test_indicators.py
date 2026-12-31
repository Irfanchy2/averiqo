"""Indicator reference tests.

Three kinds of reference: values worked out by hand from the published formulas, independent
loop implementations of the textbook definitions, and pandas where its conventions coincide.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from numpy.testing import assert_allclose

from averiqo.modules.analysis import indicators as ind

NAN = math.nan


def arr(*xs: float) -> np.ndarray:
    return np.array(xs, dtype=np.float64)


def random_ohlc(n: int = 600, seed: int = 7) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    close = 2000 + np.cumsum(rng.normal(0, 1.5, n))
    open_ = np.r_[close[0], close[:-1]] + rng.normal(0, 0.3, n)
    high = np.maximum(open_, close) + rng.exponential(0.8, n)
    low = np.minimum(open_, close) - rng.exponential(0.8, n)
    volume = rng.integers(50, 500, n).astype(np.float64)
    return high, low, close, volume


# ---------------------------------------------------------------- hand-worked values


def test_sma_hand_values() -> None:
    assert_allclose(ind.sma(arr(1, 2, 3, 4, 5), 3), arr(NAN, NAN, 2, 3, 4), equal_nan=True)


def test_ema_hand_values_seeded_with_sma() -> None:
    # alpha = 2/(3+1) = 0.5; seed = mean(1,2,3) = 2 at index 2.
    assert_allclose(ind.ema(arr(1, 2, 3, 4, 5), 3), arr(NAN, NAN, 2, 3, 4), equal_nan=True)


def test_rma_hand_values() -> None:
    # alpha = 1/2; seed = 1.5 at index 1.
    assert_allclose(ind.rma(arr(1, 2, 3, 4, 5), 2), arr(NAN, 1.5, 2.25, 3.125, 4.0625), equal_nan=True)


def test_recursive_average_skips_leading_nans() -> None:
    assert_allclose(
        ind.ema(arr(NAN, NAN, 1, 2, 3, 4, 5), 3), arr(NAN, NAN, NAN, NAN, 2, 3, 4), equal_nan=True
    )


def test_rsi_hand_values() -> None:
    # changes +1, -1, +1, -1 with n = 2 (worked in the module docs).
    assert_allclose(ind.rsi(arr(10, 11, 10, 11, 10), 2), arr(NAN, NAN, 50, 75, 37.5), equal_nan=True)


def test_rsi_extremes() -> None:
    up = np.arange(1, 40, dtype=np.float64)
    assert np.all(ind.rsi(up, 14)[14:] == 100)
    assert np.all(ind.rsi(up[::-1].copy(), 14)[14:] == 0)
    assert np.isnan(ind.rsi(up, 14)[:14]).all()


def test_true_range_and_atr_hand_values() -> None:
    h, lo, c = arr(10, 11, 12), arr(9, 10, 10), arr(9.5, 10.5, 11.5)
    assert_allclose(ind.true_range(h, lo, c), arr(1, 1.5, 2))
    assert_allclose(ind.true_range(h, lo, c, first_bar="nan"), arr(NAN, 1.5, 2), equal_nan=True)
    assert_allclose(ind.atr(h, lo, c, 2), arr(NAN, 1.25, 1.625), equal_nan=True)


def test_dmi_hand_values() -> None:
    h = arr(10, 12, 13, 12, 14)
    lo = arr(9, 10, 11, 10, 12)
    c = arr(9.5, 11.5, 12.5, 10.5, 13.5)
    d = ind.dmi(h, lo, c, n=2, adx_n=2)
    assert_allclose(d.plus_di, arr(NAN, NAN, 66.666667, 31.578947, 46.808511), rtol=1e-6, equal_nan=True)
    assert_allclose(d.minus_di, arr(NAN, NAN, 0, 21.052632, 8.510638), rtol=1e-6, atol=1e-9, equal_nan=True)
    assert_allclose(d.adx, arr(NAN, NAN, NAN, 60.0, 64.615385), rtol=1e-6, equal_nan=True)


def test_dmi_flat_market_is_zero_not_nan() -> None:
    flat = np.full(40, 5.0)
    d = ind.dmi(flat, flat, flat, n=14, adx_n=14)
    assert np.all(d.plus_di[14:] == 0) and np.all(d.minus_di[14:] == 0)
    assert np.all(d.adx[27:] == 0)


def test_bollinger_hand_values() -> None:
    b = ind.bollinger(arr(1, 2, 3), n=3, k=2)
    dev = math.sqrt(2 / 3)
    assert_allclose(b.basis, arr(NAN, NAN, 2), equal_nan=True)
    assert_allclose(b.upper, arr(NAN, NAN, 2 + 2 * dev), equal_nan=True)
    assert_allclose(b.lower, arr(NAN, NAN, 2 - 2 * dev), equal_nan=True)
    flat = ind.bollinger(np.full(30, 7.0), 20, 2)
    assert np.all(flat.upper[19:] == 7.0) and np.all(flat.lower[19:] == 7.0)


def test_macd_of_constant_is_zero_and_warmup_lengths() -> None:
    m = ind.macd(np.full(60, 3.0))
    assert np.isnan(m.macd[:25]).all() and np.all(m.macd[25:] == 0)
    assert np.isnan(m.signal[:33]).all() and np.all(m.signal[33:] == 0)
    with pytest.raises(ValueError):
        ind.macd(np.ones(10), fast=26, slow=12)


def test_anchored_vwap_hand_values_and_reset() -> None:
    h, lo, c = arr(11, 12, 13, 21, 22), arr(9, 10, 11, 19, 20), arr(10, 11, 12, 20, 21)
    v = arr(1, 3, 0, 2, 2)
    anchors = np.array([1, 1, 1, 2, 2], dtype=np.int64)
    out = ind.anchored_vwap(h, lo, c, v, anchors)
    # session 1: typicals 10, 11, 12 -> (10*1 + 11*3) / 4 = 10.75, then unchanged by zero volume.
    # session 2 restarts: 20, then (20*2 + 21*2) / 4 = 20.5.
    assert_allclose(out, arr(10, 10.75, 10.75, 20, 20.5))
    assert np.isnan(ind.anchored_vwap(h, lo, c, np.zeros(5), anchors)).all()


def test_pivot_formulas() -> None:
    assert ind.classic_pivots(110, 100, 105) == {
        "p": 105,
        "r1": 110,
        "s1": 100,
        "r2": 115,
        "s2": 95,
        "r3": 120,
        "s3": 90,
    }
    fib = ind.fibonacci_pivots(110, 100, 105)
    assert fib["r1"] == pytest.approx(108.82) and fib["s2"] == pytest.approx(98.82) and fib["r3"] == 115
    cam = ind.camarilla_pivots(110, 100, 105)
    assert cam["r1"] == pytest.approx(105 + 11 / 12) and cam["s4"] == pytest.approx(99.5)


# ---------------------------------------------------------------- independent loop references


def ref_ema(x: list[float], n: int, alpha: float) -> list[float]:
    out = [NAN] * len(x)
    prev = sum(x[:n]) / n
    out[n - 1] = prev
    for i in range(n, len(x)):
        prev = alpha * x[i] + (1 - alpha) * prev
        out[i] = prev
    return out


def ref_rsi(c: list[float], n: int) -> list[float]:
    out = [NAN] * len(c)
    gains = [max(c[i] - c[i - 1], 0.0) for i in range(1, len(c))]
    losses = [max(c[i - 1] - c[i], 0.0) for i in range(1, len(c))]
    ag, al = sum(gains[:n]) / n, sum(losses[:n]) / n
    for i in range(n, len(c)):
        if i > n:
            ag = (ag * (n - 1) + gains[i - 1]) / n
            al = (al * (n - 1) + losses[i - 1]) / n
        out[i] = 100.0 if al == 0 else 100.0 - 100.0 / (1 + ag / al)
    return out


def ref_atr(h: list[float], lo: list[float], c: list[float], n: int) -> list[float]:
    tr = [h[0] - lo[0]] + [
        max(h[i] - lo[i], abs(h[i] - c[i - 1]), abs(lo[i] - c[i - 1])) for i in range(1, len(h))
    ]
    out = [NAN] * len(h)
    a = sum(tr[:n]) / n
    out[n - 1] = a
    for i in range(n, len(h)):
        a = (a * (n - 1) + tr[i]) / n
        out[i] = a
    return out


def ref_adx(h: list[float], lo: list[float], c: list[float], n: int) -> list[float]:
    """Wilder's ADX written out step by step from his running-sum formulation."""
    size = len(h)
    tr = [NAN] + [max(h[i] - lo[i], abs(h[i] - c[i - 1]), abs(lo[i] - c[i - 1])) for i in range(1, size)]
    pdm, mdm = [NAN], [NAN]
    for i in range(1, size):
        up, down = h[i] - h[i - 1], lo[i - 1] - lo[i]
        pdm.append(up if up > down and up > 0 else 0.0)
        mdm.append(down if down > up and down > 0 else 0.0)

    def wilder(xs: list[float], start: int) -> list[float]:
        out = [NAN] * size
        v = sum(xs[start : start + n]) / n
        out[start + n - 1] = v
        for i in range(start + n, size):
            v = (v * (n - 1) + xs[i]) / n
            out[i] = v
        return out

    str_, sp, sm = wilder(tr, 1), wilder(pdm, 1), wilder(mdm, 1)
    dx = [NAN] * size
    for i in range(n, size):
        pdi, mdi = 100 * sp[i] / str_[i], 100 * sm[i] / str_[i]
        dx[i] = 100 * abs(pdi - mdi) / (pdi + mdi)
    return wilder(dx, n)


def test_ema_and_rma_match_loop_reference() -> None:
    _, _, close, _ = random_ohlc()
    xs = close.tolist()
    assert_allclose(ind.ema(close, 20), ref_ema(xs, 20, 2 / 21), rtol=1e-12, equal_nan=True)
    assert_allclose(ind.rma(close, 14), ref_ema(xs, 14, 1 / 14), rtol=1e-12, equal_nan=True)


def test_rsi_matches_loop_reference() -> None:
    _, _, close, _ = random_ohlc()
    assert_allclose(ind.rsi(close, 14), ref_rsi(close.tolist(), 14), rtol=1e-10, equal_nan=True)


def test_atr_matches_loop_reference() -> None:
    h, lo, c, _ = random_ohlc()
    assert_allclose(
        ind.atr(h, lo, c, 14), ref_atr(h.tolist(), lo.tolist(), c.tolist(), 14), rtol=1e-12, equal_nan=True
    )


def test_adx_matches_loop_reference() -> None:
    h, lo, c, _ = random_ohlc()
    assert_allclose(
        ind.dmi(h, lo, c, 14, 14).adx,
        ref_adx(h.tolist(), lo.tolist(), c.tolist(), 14),
        rtol=1e-9,
        equal_nan=True,
    )


def test_sma_and_bollinger_match_pandas() -> None:
    _, _, close, _ = random_ohlc()
    s = pd.Series(close)
    assert_allclose(ind.sma(close, 20), s.rolling(20).mean().to_numpy(), rtol=1e-12, equal_nan=True)
    b = ind.bollinger(close, 20, 2.0)
    std = s.rolling(20).std(ddof=0).to_numpy()
    assert_allclose(b.upper, s.rolling(20).mean().to_numpy() + 2 * std, rtol=1e-12, equal_nan=True)


def test_ema_matches_pandas_ewm_after_seed() -> None:
    _, _, close, _ = random_ohlc()
    n = 50
    seeded = pd.Series(np.r_[close[:n].mean(), close[n:]])
    expected = seeded.ewm(alpha=2 / (n + 1), adjust=False).mean().to_numpy()
    assert_allclose(ind.ema(close, n)[n - 1 :], expected, rtol=1e-12)


def test_vwap_matches_pandas_groupby() -> None:
    h, lo, c, v = random_ohlc(300)
    anchors = (np.arange(300) // 37).astype(np.int64)
    df = pd.DataFrame({"pv": (h + lo + c) / 3 * v, "v": v, "g": anchors})
    expected = (df.groupby("g")["pv"].cumsum() / df.groupby("g")["v"].cumsum()).to_numpy()
    assert_allclose(ind.anchored_vwap(h, lo, c, v, anchors), expected, rtol=1e-12)


# ---------------------------------------------------------------- causality


def _all_outputs(h: np.ndarray, lo: np.ndarray, c: np.ndarray, v: np.ndarray) -> dict[str, np.ndarray]:
    d = ind.dmi(h, lo, c)
    m = ind.macd(c)
    b = ind.bollinger(c)
    anchors = (np.arange(len(c)) // 60).astype(np.int64)
    return {
        "sma": ind.sma(c, 20),
        "ema": ind.ema(c, 50),
        "rsi": ind.rsi(c),
        "atr": ind.atr(h, lo, c),
        "pdi": d.plus_di,
        "mdi": d.minus_di,
        "adx": d.adx,
        "macd": m.macd,
        "signal": m.signal,
        "bb_up": b.upper,
        "bb_lo": b.lower,
        "vwap": ind.anchored_vwap(h, lo, c, v, anchors),
        "hh": ind.rolling_max(h, 20),
        "ll": ind.rolling_min(lo, 20),
    }


@pytest.mark.parametrize("cut", [1, 13, 14, 15, 34, 100, 333, 599])
def test_indicators_are_prefix_stable(cut: int) -> None:
    """Computing on the first ``cut`` candles gives exactly the first ``cut`` outputs of the full run."""
    h, lo, c, v = random_ohlc()
    full = _all_outputs(h, lo, c, v)
    part = _all_outputs(h[:cut], lo[:cut], c[:cut], v[:cut])
    for name, values in part.items():
        np.testing.assert_array_equal(values, full[name][:cut], err_msg=name)


def test_indicators_ignore_future_perturbation() -> None:
    """Look-ahead check: rewriting every candle after ``k`` leaves outputs up to ``k`` untouched."""
    h, lo, c, v = random_ohlc()
    k = 250
    rng = np.random.default_rng(99)
    h2, lo2, c2, v2 = h.copy(), lo.copy(), c.copy(), v.copy()
    shift = rng.normal(0, 50, len(c) - k - 1)
    c2[k + 1 :] += shift
    h2[k + 1 :] += shift + 5
    lo2[k + 1 :] += shift - 5
    v2[k + 1 :] = rng.integers(1, 10_000, len(c) - k - 1)
    base, moved = _all_outputs(h, lo, c, v), _all_outputs(h2, lo2, c2, v2)
    for name in base:
        np.testing.assert_array_equal(base[name][: k + 1], moved[name][: k + 1], err_msg=name)
        assert not np.array_equal(base[name][k + 1 :], moved[name][k + 1 :], equal_nan=True), name


def test_indicators_are_deterministic() -> None:
    h, lo, c, v = random_ohlc()
    a, b = _all_outputs(h, lo, c, v), _all_outputs(h.copy(), lo.copy(), c.copy(), v.copy())
    for name in a:
        np.testing.assert_array_equal(a[name], b[name])


def test_short_input_is_all_nan_not_an_error() -> None:
    x = arr(1, 2)
    assert np.isnan(ind.ema(x, 5)).all() and np.isnan(ind.rsi(x, 14)).all() and np.isnan(ind.sma(x, 3)).all()
    assert ind.anchored_vwap(x, x, x, x, np.array([0, 0], dtype=np.int64)).tolist() == [1, 5 / 3]
    empty = np.zeros(0)
    for out in (
        ind.rsi(empty),
        ind.atr(empty, empty, empty),
        ind.dmi(empty, empty, empty).adx,
        ind.macd(empty).signal,
    ):
        assert out.shape == (0,)
    with pytest.raises(ValueError):
        ind.sma(x, 0)
