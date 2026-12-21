from datetime import UTC, datetime

from averiqo.core.sessions import (
    DEFAULT_SESSIONS,
    active_kill_zones,
    active_sessions,
    is_market_open,
    london_new_york_overlap,
)


def dt(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def test_london_session_moves_with_uk_dst() -> None:
    london = DEFAULT_SESSIONS["london"]
    assert london.bounds_for(dt(2025, 1, 15).date()) == (dt(2025, 1, 15, 8), dt(2025, 1, 15, 17))
    assert london.bounds_for(dt(2025, 7, 15).date()) == (dt(2025, 7, 15, 7), dt(2025, 7, 15, 16))


def test_new_york_session_moves_with_us_dst() -> None:
    ny = DEFAULT_SESSIONS["new_york"]
    assert ny.bounds_for(dt(2025, 1, 15).date()) == (dt(2025, 1, 15, 13), dt(2025, 1, 15, 22))
    assert ny.bounds_for(dt(2025, 7, 15).date()) == (dt(2025, 7, 15, 12), dt(2025, 7, 15, 21))


def test_us_uk_dst_mismatch_week_changes_overlap() -> None:
    # 2025-03-10..28: US already on DST, UK not yet -> overlap is 12:00-17:00 UTC (5h).
    assert london_new_york_overlap(dt(2025, 3, 12).date()) == (dt(2025, 3, 12, 12), dt(2025, 3, 12, 17))
    # Normal summer: 12:00-16:00 UTC (4h).
    assert london_new_york_overlap(dt(2025, 7, 15).date()) == (dt(2025, 7, 15, 12), dt(2025, 7, 15, 16))


def test_sydney_southern_hemisphere_dst() -> None:
    sydney = DEFAULT_SESSIONS["sydney"]
    # January = AEDT (UTC+11): 07:00 local = 20:00 UTC previous day.
    assert sydney.bounds_for(dt(2025, 1, 15).date())[0] == dt(2025, 1, 14, 20)
    # July = AEST (UTC+10): 07:00 local = 21:00 UTC previous day.
    assert sydney.bounds_for(dt(2025, 7, 15).date())[0] == dt(2025, 7, 14, 21)


def test_asian_range_crosses_midnight() -> None:
    asian = DEFAULT_SESSIONS["asian"]
    window = asian.window_containing(dt(2025, 7, 16, 2, 0))  # 22:00 NY on the 15th
    assert window == (dt(2025, 7, 16, 0), dt(2025, 7, 16, 4))


def test_active_sessions_and_kill_zones() -> None:
    now = dt(2025, 7, 15, 13, 0)  # 09:00 NY, 14:00 London
    names = active_sessions(now)
    assert {"london", "new_york", "london_new_york_overlap"} <= set(names)
    assert active_kill_zones(now) == ["new_york_kz"]


def test_market_hours_templates() -> None:
    saturday = dt(2025, 7, 19, 12)
    assert not is_market_open("fx_24x5", saturday)
    assert is_market_open("crypto_24x7", saturday)
    assert is_market_open("fx_24x5", dt(2025, 7, 13, 21, 30))  # Sun 17:30 NY
    assert not is_market_open("cfd_daily_break", dt(2025, 7, 13, 21, 30))  # opens 18:00 NY
    assert not is_market_open("cfd_daily_break", dt(2025, 7, 15, 21, 30))  # daily break 17-18 NY
    assert is_market_open("cfd_daily_break", dt(2025, 7, 15, 22, 30))
    assert not is_market_open("fx_24x5", dt(2025, 7, 18, 21, 0))  # Fri 17:00 NY close
