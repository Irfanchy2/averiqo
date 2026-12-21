"""Broker adapter contract.

Phase 1 implements the *read* side only. Order placement (Phase 8) will be a separate
``BrokerExecutionAdapter`` used exclusively by the execution service after the risk service has
approved an order intent; analysis and AI components never receive an execution adapter.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field


class BridgeHealth(BaseModel):
    status: str
    terminal_connected: bool
    trade_allowed: bool | None = None
    terminal_build: int | None = None
    bridge_version: str | None = None
    read_only: bool = True
    server_time: datetime | None = None
    server_timezone: str | None = None


class AccountInfo(BaseModel):
    login: str
    server: str
    name: str | None = None
    company: str | None = None
    currency: str
    leverage: int | None = None
    balance: float
    equity: float
    margin: float
    margin_free: float
    margin_level: float | None = None
    profit: float
    trade_mode: Literal["demo", "contest", "real", "unknown"]
    trade_allowed: bool | None = None
    limit_orders: int | None = None


class SymbolSpec(BaseModel):
    name: str
    description: str | None = None
    digits: int
    point: float
    trade_tick_size: float
    trade_tick_value: float
    trade_contract_size: float
    volume_min: float
    volume_max: float
    volume_step: float
    currency_base: str | None = None
    currency_profit: str | None = None
    currency_margin: str | None = None
    trade_mode: str | None = None
    trade_stops_level: int | None = None
    trade_freeze_level: int | None = None
    swap_long: float | None = None
    swap_short: float | None = None
    spread: int | None = None
    spread_float: bool | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class BrokerQuote(BaseModel):
    symbol: str
    bid: float
    ask: float
    time: datetime


class Position(BaseModel):
    ticket: int
    symbol: str
    side: Literal["buy", "sell"]
    volume: float
    price_open: float
    sl: float | None = None
    tp: float | None = None
    price_current: float
    profit: float
    swap: float = 0.0
    magic: int | None = None
    comment: str | None = None
    opened_at: datetime


class PendingOrder(BaseModel):
    ticket: int
    symbol: str
    type: str
    volume: float
    price_open: float
    sl: float | None = None
    tp: float | None = None
    magic: int | None = None
    comment: str | None = None
    placed_at: datetime


class Deal(BaseModel):
    ticket: int
    order: int | None = None
    position_id: int | None = None
    symbol: str
    type: str
    entry: str | None = None
    volume: float
    price: float
    profit: float
    commission: float = 0.0
    swap: float = 0.0
    fee: float = 0.0
    magic: int | None = None
    comment: str | None = None
    time: datetime


class RateBar(BaseModel):
    time: datetime
    open: float
    high: float
    low: float
    close: float
    tick_volume: float
    spread: int | None = None


@runtime_checkable
class BrokerReadAdapter(Protocol):
    async def health(self) -> BridgeHealth: ...
    async def account(self) -> AccountInfo: ...
    async def symbols(self, names: list[str] | None = None) -> list[SymbolSpec]: ...
    async def quotes(self, symbols: list[str]) -> list[BrokerQuote]: ...
    async def positions(self) -> list[Position]: ...
    async def orders(self) -> list[PendingOrder]: ...
    async def deals(self, start: datetime, end: datetime) -> list[Deal]: ...
    async def rates(self, symbol: str, timeframe: str, start: datetime, end: datetime) -> list[RateBar]: ...
