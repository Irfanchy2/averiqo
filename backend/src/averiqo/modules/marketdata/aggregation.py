"""Resample M1 bars into higher timeframes without look-ahead.

* Buckets follow :func:`floor_to_timeframe` (UTC epoch for <= H1, instrument day boundary for
  H4/D1/W1).
* A bucket is complete only when its close time is <= ``now`` AND every UTC day it spans has been
  fully fetched (``covered_days``). Otherwise it is emitted as a *developing* candle
  (``is_complete=False``) which analysis code must ignore unless explicitly allowed.
* ``spread`` of an aggregated candle is the spread of its last M1 bar (spread at close).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta

from averiqo.core.timeframes import DayBoundary, Timeframe, floor_to_timeframe, next_open
from averiqo.modules.marketdata.schemas import Bar

AGGREGATED_TIMEFRAMES: tuple[Timeframe, ...] = (
    Timeframe.M5,
    Timeframe.M15,
    Timeframe.M30,
    Timeframe.H1,
    Timeframe.H4,
    Timeframe.D1,
    Timeframe.W1,
)


def utc_days_spanned(start: datetime, end: datetime) -> list[date]:
    """UTC calendar days touched by the half-open interval [start, end)."""
    first = start.date()
    last = (end - timedelta(microseconds=1)).date()
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def aggregate(
    bars: Sequence[Bar],
    tf: Timeframe,
    *,
    boundary: DayBoundary,
    now: datetime,
    covered_days: set[date] | None = None,
) -> list[Bar]:
    if tf == Timeframe.M1:
        return list(bars)
    out: list[Bar] = []
    bucket_open: datetime | None = None
    o = h = lo = c = vol = 0.0
    spread: float | None = None
    all_complete = True

    def flush() -> None:
        assert bucket_open is not None
        close_ts = next_open(bucket_open, tf, boundary)
        complete = all_complete and close_ts <= now
        if complete and covered_days is not None:
            complete = all(d in covered_days for d in utc_days_spanned(bucket_open, close_ts))
        out.append(Bar(bucket_open, o, h, lo, c, round(vol, 6), spread, complete))

    for bar in sorted(bars, key=lambda b: b.ts):
        key = floor_to_timeframe(bar.ts, tf, boundary)
        if key != bucket_open:
            if bucket_open is not None:
                flush()
            bucket_open = key
            o, h, lo, c, vol, spread, all_complete = (
                bar.open,
                bar.high,
                bar.low,
                bar.close,
                bar.volume,
                bar.spread,
                bar.is_complete,
            )
            continue
        h = max(h, bar.high)
        lo = min(lo, bar.low)
        c = bar.close
        vol += bar.volume
        spread = bar.spread
        all_complete = all_complete and bar.is_complete
    if bucket_open is not None:
        flush()
    return out


def aggregate_all(
    bars: Sequence[Bar],
    *,
    boundary: DayBoundary,
    now: datetime,
    covered_days: set[date] | None = None,
    timeframes: Iterable[Timeframe] = AGGREGATED_TIMEFRAMES,
) -> dict[Timeframe, list[Bar]]:
    return {
        tf: aggregate(bars, tf, boundary=boundary, now=now, covered_days=covered_days) for tf in timeframes
    }
