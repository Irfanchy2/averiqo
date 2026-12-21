"""Market data domain types shared by providers, aggregation and storage."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

from pydantic import BaseModel


@dataclass(frozen=True, slots=True)
class Bar:
    ts: datetime  # candle open time, UTC
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0  # tick / indicative volume of the source, not exchange volume
    spread: float | None = None  # ask - bid at the close, price units
    is_complete: bool = True

    def with_spread(self, spread: float | None) -> Bar:
        return replace(self, spread=spread)

    def validate(self) -> None:
        if not (self.low <= min(self.open, self.close) and self.high >= max(self.open, self.close)):
            raise ValueError(f"inconsistent OHLC at {self.ts.isoformat()}: {self}")


@dataclass(frozen=True, slots=True)
class TickRecord:
    ts: datetime
    bid: float
    ask: float
    bid_volume: float | None = None
    ask_volume: float | None = None


class Quote(BaseModel):
    symbol: str  # canonical instrument symbol
    broker_symbol: str | None = None
    source: str
    bid: float
    ask: float
    spread: float
    ts: datetime  # quote time reported by the source
    received_at: datetime  # when the platform received it
