"""Data freshness. Downstream decision logic must refuse to trade on anything not ``fresh``."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from averiqo.core.sessions import is_market_open
from averiqo.core.time import utc_now


class Freshness(StrEnum):
    FRESH = "fresh"
    STALE = "stale"
    MARKET_CLOSED = "market_closed"
    NO_DATA = "no_data"
    HISTORICAL_ONLY = "historical_only"  # source is not a live feed


LIVE_QUOTE_MAX_AGE = timedelta(seconds=15)


@dataclass(frozen=True)
class FeedHealth:
    symbol: str
    source: str
    last_update: datetime | None
    age_seconds: float | None
    market_open: bool
    status: Freshness


def assess_live_quote(
    symbol: str,
    source: str,
    market_hours: str,
    last_quote: datetime | None,
    now: datetime | None = None,
    max_age: timedelta = LIVE_QUOTE_MAX_AGE,
) -> FeedHealth:
    now = now or utc_now()
    open_ = is_market_open(market_hours, now)
    if last_quote is None:
        status = Freshness.NO_DATA
        age = None
    else:
        age = (now - last_quote).total_seconds()
        if not open_:
            status = Freshness.MARKET_CLOSED
        else:
            status = Freshness.FRESH if age <= max_age.total_seconds() else Freshness.STALE
    return FeedHealth(symbol, source, last_quote, age, open_, status)


def assess_historical(
    symbol: str, source: str, market_hours: str, last_bar: datetime | None, now: datetime | None = None
) -> FeedHealth:
    now = now or utc_now()
    age = (now - last_bar).total_seconds() if last_bar else None
    return FeedHealth(
        symbol,
        source,
        last_bar,
        age,
        is_market_open(market_hours, now),
        Freshness.NO_DATA if last_bar is None else Freshness.HISTORICAL_ONLY,
    )
