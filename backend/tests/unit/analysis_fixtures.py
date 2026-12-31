"""Shared builders for analysis tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np

from averiqo.core.timeframes import DayBoundary, Timeframe
from averiqo.modules.analysis.series import Series
from averiqo.modules.marketdata.schemas import Bar

T0 = datetime(2025, 3, 3, 0, 0, tzinfo=UTC)  # a Monday


def series_from_ohlc(
    rows: list[tuple[float, float, float, float]],
    tf: Timeframe = Timeframe.M1,
    volume: float = 100.0,
    start: datetime = T0,
) -> Series:
    bars = [
        Bar(start + i * tf.nominal, o, h, lo, c, volume, None, True) for i, (o, h, lo, c) in enumerate(rows)
    ]
    return Series.from_bars(bars, tf, DayBoundary.utc())


def random_walk_bars(
    n: int = 800, seed: int = 11, tf: Timeframe = Timeframe.M15, start: datetime = T0, drift: float = 0.0
) -> list[Bar]:
    rng = np.random.default_rng(seed)
    close = 2000 + np.cumsum(rng.normal(drift, 2.0, n))
    open_ = np.r_[close[0], close[:-1]] + rng.normal(0, 0.4, n)
    high = np.maximum(open_, close) + rng.exponential(1.0, n)
    low = np.minimum(open_, close) - rng.exponential(1.0, n)
    vol = rng.integers(100, 1000, n)
    step = tf.nominal if tf != Timeframe.W1 else timedelta(days=7)
    return [
        Bar(
            start + i * step,
            float(open_[i]),
            float(high[i]),
            float(low[i]),
            float(close[i]),
            float(vol[i]),
            0.3,
            True,
        )
        for i in range(n)
    ]


# A labelled sequence worked out by hand (swing strength 1/1). See test_structure.py for the
# expected swings, breaks, order blocks and gaps.
LABELLED = [
    (10.0, 10.5, 9.5, 10.0),  # 0
    (10.0, 11.0, 9.8, 10.8),  # 1
    (10.8, 12.0, 10.5, 11.8),  # 2  swing high 12.0
    (11.4, 11.5, 10.6, 10.9),  # 3
    (10.9, 11.0, 9.9, 10.2),  # 4  last down-close before the low -> bullish OB
    (10.2, 10.6, 9.7, 10.5),  # 5  swing low 9.7
    (10.5, 11.6, 10.4, 11.5),  # 6
    (11.5, 12.6, 11.4, 12.4),  # 7  close above 12.0 -> BOS (bullish); bullish FVG 10.6..11.4
    (12.4, 13.0, 12.2, 12.8),  # 8  swing high 13.0; bullish FVG 11.6..12.2
    (12.8, 12.9, 11.8, 12.0),  # 9
    (12.0, 12.1, 11.2, 11.3),  # 10 bearish FVG 12.1..12.2
    (11.3, 11.9, 11.1, 11.8),  # 11 swing low 11.1
    (11.8, 12.2, 11.5, 12.1),  # 12 last up-close before the high -> bearish OB
    (12.1, 12.3, 10.8, 10.9),  # 13 close below 11.1 -> CHoCH (bearish); swing high 12.3
    (10.9, 11.0, 10.5, 10.6),  # 14 swing low 10.5; bearish FVG 11.0..11.5
    (10.6, 11.4, 10.55, 11.3),  # 15
    (11.3, 12.5, 11.2, 12.4),  # 16 close above 12.3 -> CHoCH (bullish); bullish FVG 11.0..11.2
]
