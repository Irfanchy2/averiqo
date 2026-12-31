"""Columnar OHLCV view of closed candles, the only input the analysis engine accepts."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

import numpy as np
import numpy.typing as npt

from averiqo.core.time import ensure_utc
from averiqo.core.timeframes import DayBoundary, Timeframe, next_open
from averiqo.modules.marketdata.schemas import Bar

FloatArray = npt.NDArray[np.float64]
IntArray = npt.NDArray[np.int64]


@dataclass(frozen=True, eq=False)
class Series:
    """Closed candles of one instrument, source and timeframe, oldest first.

    ``open_times[i]`` is when candle ``i`` opened and ``close_times[i]`` when it closed. Anything
    derived from candle ``i`` becomes known at ``close_times[i]``, never earlier.
    """

    timeframe: Timeframe
    boundary: DayBoundary
    open_times: tuple[datetime, ...]
    close_times: tuple[datetime, ...]
    open: FloatArray
    high: FloatArray
    low: FloatArray
    close: FloatArray
    volume: FloatArray
    spread: FloatArray  # NaN where the source gave no spread

    def __len__(self) -> int:
        return len(self.open_times)

    @classmethod
    def from_bars(cls, bars: Sequence[Bar], timeframe: Timeframe, boundary: DayBoundary) -> Series:
        """Build a series, refusing incomplete, unordered or inconsistent candles."""
        times: list[datetime] = []
        for i, b in enumerate(bars):
            if not b.is_complete:
                raise ValueError(
                    f"candle {b.ts.isoformat()} is not complete; analysis uses closed candles only"
                )
            b.validate()
            ts = ensure_utc(b.ts)
            if times and ts <= times[-1]:
                raise ValueError(f"candles must be strictly ascending (index {i})")
            times.append(ts)
        return cls(
            timeframe=timeframe,
            boundary=boundary,
            open_times=tuple(times),
            close_times=tuple(next_open(t, timeframe, boundary) for t in times),
            open=np.array([b.open for b in bars], dtype=np.float64),
            high=np.array([b.high for b in bars], dtype=np.float64),
            low=np.array([b.low for b in bars], dtype=np.float64),
            close=np.array([b.close for b in bars], dtype=np.float64),
            volume=np.array([b.volume for b in bars], dtype=np.float64),
            spread=np.array([np.nan if b.spread is None else b.spread for b in bars], dtype=np.float64),
        )

    def head(self, n: int) -> Series:
        """The first ``n`` candles, i.e. the series as it was known at ``close_times[n - 1]``."""
        return Series(
            timeframe=self.timeframe,
            boundary=self.boundary,
            open_times=self.open_times[:n],
            close_times=self.close_times[:n],
            open=self.open[:n].copy(),
            high=self.high[:n].copy(),
            low=self.low[:n].copy(),
            close=self.close[:n].copy(),
            volume=self.volume[:n].copy(),
            spread=self.spread[:n].copy(),
        )
