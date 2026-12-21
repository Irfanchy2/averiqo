from datetime import UTC, datetime, timedelta

import pytest

from averiqo.core.timeframes import (
    DayBoundary,
    Timeframe,
    floor_to_timeframe,
    is_candle_complete,
    next_open,
)

NY = DayBoundary.new_york_close()
UTC_B = DayBoundary.utc()


def dt(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


@pytest.mark.parametrize(
    ("ts", "tf", "expected"),
    [
        (dt(2025, 3, 5, 10, 7, 30), Timeframe.M1, dt(2025, 3, 5, 10, 7)),
        (dt(2025, 3, 5, 10, 7, 30), Timeframe.M5, dt(2025, 3, 5, 10, 5)),
        (dt(2025, 3, 5, 10, 59), Timeframe.M15, dt(2025, 3, 5, 10, 45)),
        (dt(2025, 3, 5, 10, 59), Timeframe.M30, dt(2025, 3, 5, 10, 30)),
        (dt(2025, 3, 5, 10, 59), Timeframe.H1, dt(2025, 3, 5, 10)),
        (dt(2025, 3, 5, 10, 59), Timeframe.H4, dt(2025, 3, 5, 8)),
        (dt(2025, 3, 5, 23, 59), Timeframe.D1, dt(2025, 3, 5)),
        (dt(2025, 3, 5, 10), Timeframe.W1, dt(2025, 3, 2)),  # Wednesday -> Sunday 00:00 UTC
    ],
)
def test_floor_utc_boundary(ts: datetime, tf: Timeframe, expected: datetime) -> None:
    assert floor_to_timeframe(ts, tf, UTC_B) == expected


def test_ny_close_daily_boundary_follows_dst() -> None:
    # Summer (EDT, UTC-4): trading day opens 21:00 UTC.
    assert floor_to_timeframe(dt(2025, 7, 15, 20, 59), Timeframe.D1, NY) == dt(2025, 7, 14, 21)
    assert floor_to_timeframe(dt(2025, 7, 15, 21, 0), Timeframe.D1, NY) == dt(2025, 7, 15, 21)
    # Winter (EST, UTC-5): opens 22:00 UTC.
    assert floor_to_timeframe(dt(2025, 1, 15, 21, 59), Timeframe.D1, NY) == dt(2025, 1, 14, 22)
    assert floor_to_timeframe(dt(2025, 1, 15, 22, 0), Timeframe.D1, NY) == dt(2025, 1, 15, 22)


def test_ny_close_h4_aligned_to_trading_day() -> None:
    # Summer: H4 blocks at 21, 01, 05, 09, 13, 17 UTC.
    assert floor_to_timeframe(dt(2025, 7, 15, 12, 30), Timeframe.H4, NY) == dt(2025, 7, 15, 9)
    assert floor_to_timeframe(dt(2025, 7, 15, 0, 30), Timeframe.H4, NY) == dt(2025, 7, 14, 21)


def test_week_opens_sunday_boundary() -> None:
    assert floor_to_timeframe(dt(2025, 7, 13, 21, 30), Timeframe.W1, NY) == dt(2025, 7, 13, 21)
    assert floor_to_timeframe(dt(2025, 7, 18, 20, 0), Timeframe.W1, NY) == dt(2025, 7, 13, 21)
    assert floor_to_timeframe(dt(2025, 7, 13, 20, 59), Timeframe.W1, NY) == dt(2025, 7, 6, 21)


@pytest.mark.parametrize("tf", list(Timeframe))
@pytest.mark.parametrize("boundary", [UTC_B, NY])
def test_next_open_is_next_bucket(tf: Timeframe, boundary: DayBoundary) -> None:
    # Walk across the March 2025 US DST change; every bucket must tile time without gaps/overlaps.
    ts = floor_to_timeframe(dt(2025, 3, 6), tf, boundary)
    for _ in range(30):
        nxt = next_open(ts, tf, boundary)
        assert nxt > ts
        assert floor_to_timeframe(nxt, tf, boundary) == nxt
        assert floor_to_timeframe(nxt - timedelta(microseconds=1), tf, boundary) == ts
        ts = nxt


def test_dst_week_has_short_trading_day() -> None:
    # 2025-03-09 US DST starts: the trading day opened Sun 2025-03-09 17:00 EDT = 21:00 UTC.
    d_before = floor_to_timeframe(dt(2025, 3, 7, 12), Timeframe.D1, NY)
    assert d_before == dt(2025, 3, 6, 22)
    assert floor_to_timeframe(dt(2025, 3, 10, 12), Timeframe.D1, NY) == dt(2025, 3, 9, 21)


def test_completeness_requires_close() -> None:
    open_ts = dt(2025, 3, 5, 10)
    assert not is_candle_complete(open_ts, Timeframe.H1, dt(2025, 3, 5, 10, 59, 59))
    assert is_candle_complete(open_ts, Timeframe.H1, dt(2025, 3, 5, 11))


def test_naive_datetime_rejected() -> None:
    with pytest.raises(ValueError):
        floor_to_timeframe(datetime(2025, 1, 1), Timeframe.H1)  # noqa: DTZ001


def test_day_boundary_parse_roundtrip() -> None:
    assert DayBoundary.parse("UTC") == UTC_B
    assert DayBoundary.parse("ny_close") == NY
    assert str(DayBoundary.parse("Europe/Athens@0")) == "Europe/Athens@0"
    with pytest.raises(Exception):  # noqa: B017
        DayBoundary.parse("Not/AZone@0")
