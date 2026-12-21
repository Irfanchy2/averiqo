"""Provider interfaces. Implementations must never fabricate data: when a source has nothing
for a period they return an empty result, and when it fails they raise."""

from __future__ import annotations

from datetime import date, datetime
from typing import Protocol, runtime_checkable

from averiqo.modules.marketdata.schemas import Bar, Quote, TickRecord


@runtime_checkable
class HistoricalBarProvider(Protocol):
    source_name: str

    async def minute_bars_for_day(
        self, source_symbol: str, day: date, *, divisor: float, include_spread: bool
    ) -> list[Bar]:
        """All M1 bars of one UTC day (empty list for a day without trading)."""
        ...


@runtime_checkable
class HistoricalTickProvider(Protocol):
    source_name: str

    async def ticks_for_hour(
        self, source_symbol: str, hour_start: datetime, *, divisor: float
    ) -> list[TickRecord]: ...


@runtime_checkable
class LiveQuoteProvider(Protocol):
    source_name: str

    async def quotes(self, broker_symbols: list[str]) -> list[Quote]: ...
