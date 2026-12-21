"""Timeframes and candle alignment.

Intraday timeframes up to H1 align to the UTC epoch. D1, H4 and W1 align to a configurable
*day boundary*, because brokers disagree on when a trading day starts:

* ``DayBoundary.utc()`` — midnight UTC (e.g. brokers whose MT5 server time is GMT+0).
* ``DayBoundary.new_york_close()`` — 17:00 America/New_York, DST aware. Equivalent to the
  GMT+2/GMT+3 server time used by many MT5 brokers; gives five daily candles per FX week.

Using the wrong boundary silently changes daily opens, previous-day highs/lows and every
level derived from them, so it is an explicit setting rather than an assumption.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from averiqo.core.time import ensure_utc

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class Timeframe(StrEnum):
    M1 = "M1"
    M5 = "M5"
    M15 = "M15"
    M30 = "M30"
    H1 = "H1"
    H4 = "H4"
    D1 = "D1"
    W1 = "W1"

    @property
    def nominal(self) -> timedelta:
        return _NOMINAL[self]

    @property
    def is_intraday_fixed(self) -> bool:
        return self in (Timeframe.M1, Timeframe.M5, Timeframe.M15, Timeframe.M30, Timeframe.H1)


_NOMINAL = {
    Timeframe.M1: timedelta(minutes=1),
    Timeframe.M5: timedelta(minutes=5),
    Timeframe.M15: timedelta(minutes=15),
    Timeframe.M30: timedelta(minutes=30),
    Timeframe.H1: timedelta(hours=1),
    Timeframe.H4: timedelta(hours=4),
    Timeframe.D1: timedelta(days=1),
    Timeframe.W1: timedelta(weeks=1),
}

# The analysis stack defined by the platform, highest first.
ANALYSIS_TIMEFRAMES: tuple[Timeframe, ...] = (
    Timeframe.D1,
    Timeframe.H4,
    Timeframe.H1,
    Timeframe.M30,
    Timeframe.M15,
    Timeframe.M5,
    Timeframe.M1,
)


@dataclass(frozen=True)
class DayBoundary:
    zone: str
    hour: int

    @classmethod
    def utc(cls) -> DayBoundary:
        return cls("UTC", 0)

    @classmethod
    def new_york_close(cls) -> DayBoundary:
        return cls("America/New_York", 17)

    @classmethod
    def parse(cls, value: str) -> DayBoundary:
        """Parse ``"UTC"``, ``"NY_CLOSE"`` or ``"<IANA zone>@<hour>"``."""
        upper = value.strip().upper()
        if upper == "UTC":
            return cls.utc()
        if upper in ("NY_CLOSE", "NEW_YORK_CLOSE"):
            return cls.new_york_close()
        zone, _, hour = value.partition("@")
        ZoneInfo(zone)  # validates
        return cls(zone, int(hour or 0))

    def __str__(self) -> str:
        if self == DayBoundary.utc():
            return "UTC"
        if self == DayBoundary.new_york_close():
            return "NY_CLOSE"
        return f"{self.zone}@{self.hour}"


def _trading_day_open(ts: datetime, boundary: DayBoundary) -> datetime:
    tz = ZoneInfo(boundary.zone)
    local = ts.astimezone(tz)
    shifted = local - timedelta(hours=boundary.hour)
    day = shifted.date()
    return datetime.combine(day, time(boundary.hour), tzinfo=tz).astimezone(UTC)


def floor_to_timeframe(ts: datetime, tf: Timeframe, boundary: DayBoundary | None = None) -> datetime:
    """Return the open time of the candle of timeframe ``tf`` that contains ``ts``."""
    ts = ensure_utc(ts)
    boundary = boundary or DayBoundary.utc()
    if tf.is_intraday_fixed:
        step = int(tf.nominal.total_seconds())
        seconds = int((ts - _EPOCH).total_seconds())
        return _EPOCH + timedelta(seconds=seconds - seconds % step)
    day_open = _trading_day_open(ts, boundary)
    if tf == Timeframe.D1:
        return day_open
    if tf == Timeframe.H4:
        tz = ZoneInfo(boundary.zone)
        local_ts = ts.astimezone(tz)
        local_open = day_open.astimezone(tz)
        # Wall-clock hours since the trading day opened (DST days give one 3h or 5h candle).
        wall_hours = (local_ts.replace(tzinfo=None) - local_open.replace(tzinfo=None)).total_seconds() / 3600
        block = int(wall_hours // 4) * 4
        candidate_local = local_open.replace(tzinfo=None) + timedelta(hours=block)
        candidate = candidate_local.replace(tzinfo=tz).astimezone(UTC)
        if candidate > ts:  # only reachable around a skipped (spring-forward) wall-clock hour
            candidate = (candidate_local - timedelta(hours=4)).replace(tzinfo=tz).astimezone(UTC)
        return max(candidate, day_open)
    if tf == Timeframe.W1:
        # Weeks open at the boundary hour on Sunday (MT5 convention): the most recent such instant.
        tz = ZoneInfo(boundary.zone)
        local = ts.astimezone(tz)
        sunday = local.date() - timedelta(days=(local.weekday() + 1) % 7)
        candidate = datetime.combine(sunday, time(boundary.hour), tzinfo=tz)
        if candidate > local:
            candidate = datetime.combine(sunday - timedelta(days=7), time(boundary.hour), tzinfo=tz)
        return candidate.astimezone(UTC)
    raise ValueError(f"unsupported timeframe {tf}")


def next_open(open_ts: datetime, tf: Timeframe, boundary: DayBoundary | None = None) -> datetime:
    """Open time of the candle that follows the candle opened at ``open_ts``.

    Robust to DST: a trading day lasts 23-25 hours, an H4 block 3-5 hours, a week 167-169 hours.
    """
    open_ts = ensure_utc(open_ts)
    if tf.is_intraday_fixed:
        return open_ts + tf.nominal
    probe = {
        Timeframe.H4: timedelta(hours=5),
        Timeframe.D1: timedelta(hours=25),
        Timeframe.W1: timedelta(hours=169),
    }[tf]
    return floor_to_timeframe(open_ts + probe, tf, boundary)


def is_candle_complete(
    open_ts: datetime, tf: Timeframe, as_of: datetime, boundary: DayBoundary | None = None
) -> bool:
    """A candle is complete once its close boundary is at or before ``as_of``."""
    return next_open(open_ts, tf, boundary) <= ensure_utc(as_of)
