"""Aggregation tests on SYNTHETIC bars."""

from datetime import UTC, datetime, timedelta

from averiqo.core.timeframes import DayBoundary, Timeframe
from averiqo.modules.marketdata.aggregation import aggregate, utc_days_spanned
from averiqo.modules.marketdata.schemas import Bar

UTC_B = DayBoundary.utc()
NY = DayBoundary.new_york_close()


def minute_bars(start: datetime, count: int, base: float = 100.0) -> list[Bar]:
    bars = []
    for i in range(count):
        o = base + i
        bars.append(Bar(start + timedelta(minutes=i), o, o + 2, o - 1, o + 1, 1.0, 0.1 * (i % 3)))
    return bars


def test_m5_ohlc_and_volume() -> None:
    bars = minute_bars(datetime(2025, 1, 6, 10, tzinfo=UTC), 10)
    m5 = aggregate(bars, Timeframe.M5, boundary=UTC_B, now=datetime(2025, 1, 7, tzinfo=UTC))
    assert len(m5) == 2
    first = m5[0]
    assert first.ts == datetime(2025, 1, 6, 10, tzinfo=UTC)
    assert (first.open, first.high, first.low, first.close, first.volume) == (100, 106, 99, 105, 5.0)
    assert first.spread == bars[4].spread  # spread at the close
    assert all(b.is_complete for b in m5)


def test_developing_candle_not_complete() -> None:
    bars = minute_bars(datetime(2025, 1, 6, 10, tzinfo=UTC), 30)
    h1 = aggregate(bars, Timeframe.H1, boundary=UTC_B, now=datetime(2025, 1, 6, 10, 30, tzinfo=UTC))
    assert len(h1) == 1 and not h1[0].is_complete


def test_completeness_requires_coverage_of_every_spanned_day() -> None:
    # NY-close D1 opening 2025-01-06 22:00 UTC spans UTC days Jan 6 and Jan 7.
    start = datetime(2025, 1, 6, 22, tzinfo=UTC)
    bars = minute_bars(start, 60)
    now = datetime(2025, 2, 1, tzinfo=UTC)
    only_jan6 = {start.date()}
    d1 = aggregate(bars, Timeframe.D1, boundary=NY, now=now, covered_days=only_jan6)
    assert d1[0].ts == start and not d1[0].is_complete
    both = {start.date(), start.date() + timedelta(days=1)}
    assert aggregate(bars, Timeframe.D1, boundary=NY, now=now, covered_days=both)[0].is_complete


def test_incomplete_source_bar_propagates() -> None:
    bars = minute_bars(datetime(2025, 1, 6, 10, tzinfo=UTC), 5)
    bars[-1] = Bar(bars[-1].ts, 1, 2, 0.5, 1.5, 1, None, is_complete=False)
    m5 = aggregate(bars, Timeframe.M5, boundary=UTC_B, now=datetime(2025, 2, 1, tzinfo=UTC))
    assert not m5[0].is_complete


def test_utc_days_spanned() -> None:
    s = datetime(2025, 1, 6, 22, tzinfo=UTC)
    assert utc_days_spanned(s, s + timedelta(hours=2)) == [s.date()]
    assert utc_days_spanned(s, s + timedelta(hours=24)) == [s.date(), s.date() + timedelta(days=1)]
