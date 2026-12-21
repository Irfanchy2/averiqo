"""Time helpers. Everything inside the platform is timezone-aware UTC."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo, available_timezones


def utc_now() -> datetime:
    return datetime.now(UTC)


def ensure_utc(ts: datetime) -> datetime:
    """Reject naive datetimes instead of guessing their zone (a classic source of data bugs)."""
    if ts.tzinfo is None or ts.utcoffset() is None:
        raise ValueError(f"naive datetime is not allowed: {ts!r}")
    return ts.astimezone(UTC)


def from_epoch_ms(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def to_epoch_ms(ts: datetime) -> int:
    return int(ensure_utc(ts).timestamp() * 1000)


def is_valid_timezone(name: str) -> bool:
    return name in available_timezones()


def to_zone(ts: datetime, zone: str) -> datetime:
    return ensure_utc(ts).astimezone(ZoneInfo(zone))
