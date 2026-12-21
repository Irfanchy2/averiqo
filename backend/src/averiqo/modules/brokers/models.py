from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from averiqo.db.base import Base, TimestampMixin


class BrokerConnection(Base, TimestampMixin):
    """A connection to a broker through an adapter (Phase 1: the Windows MT5 bridge).

    The MT5 login password never reaches this service: it stays on the Windows host running the
    terminal. Only the bridge's API token is stored here, encrypted with AES-256-GCM.
    """

    __tablename__ = "broker_connections"
    __table_args__ = (
        CheckConstraint("environment in ('demo','live')", name="environment_valid"),
        CheckConstraint("adapter in ('mt5_bridge')", name="adapter_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    adapter: Mapped[str] = mapped_column(String(30), nullable=False, default="mt5_bridge")
    environment: Mapped[str] = mapped_column(String(10), nullable=False)
    broker_name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    bridge_url: Mapped[str] = mapped_column(String(500), nullable=False)
    bridge_token_encrypted: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    day_boundary: Mapped[str] = mapped_column(String(60), nullable=False, default="UTC")
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    status: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    status_detail: Mapped[str | None] = mapped_column(Text)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_latency_ms: Mapped[float | None] = mapped_column(Float)
    account_login: Mapped[str | None] = mapped_column(String(50))
    account_server: Mapped[str | None] = mapped_column(String(100))
    account_currency: Mapped[str | None] = mapped_column(String(10))
    account_trade_mode: Mapped[str | None] = mapped_column(String(10))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))


class BrokerSymbol(Base):
    """Broker-specific symbol specification, synced from the broker (source of truth for sizing)."""

    __tablename__ = "broker_symbols"
    __table_args__ = (UniqueConstraint("broker_connection_id", "broker_symbol"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    broker_connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("broker_connections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    instrument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("instruments.id"))
    broker_symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(String(200))
    digits: Mapped[int] = mapped_column(Integer, nullable=False)
    point: Mapped[float] = mapped_column(Float, nullable=False)
    tick_size: Mapped[float] = mapped_column(Float, nullable=False)
    tick_value: Mapped[float] = mapped_column(Float, nullable=False)
    contract_size: Mapped[float] = mapped_column(Float, nullable=False)
    volume_min: Mapped[float] = mapped_column(Float, nullable=False)
    volume_max: Mapped[float] = mapped_column(Float, nullable=False)
    volume_step: Mapped[float] = mapped_column(Float, nullable=False)
    currency_base: Mapped[str | None] = mapped_column(String(10))
    currency_profit: Mapped[str | None] = mapped_column(String(10))
    currency_margin: Mapped[str | None] = mapped_column(String(10))
    trade_mode: Mapped[str | None] = mapped_column(String(20))
    stops_level: Mapped[int | None] = mapped_column(Integer)
    freeze_level: Mapped[int | None] = mapped_column(Integer)
    swap_long: Mapped[float | None] = mapped_column(Float)
    swap_short: Mapped[float | None] = mapped_column(Float)
    spread_points: Mapped[int | None] = mapped_column(Integer)
    spread_float: Mapped[bool | None] = mapped_column(Boolean)
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AccountSnapshot(Base):
    """Periodic account balance/equity snapshots: the basis for daily/weekly P&L and drawdown."""

    __tablename__ = "account_snapshots"
    __table_args__ = (Index("ix_account_snapshots_connection_ts", "broker_connection_id", "ts"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    broker_connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("broker_connections.id", ondelete="CASCADE"), nullable=False
    )
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False)
    balance: Mapped[float] = mapped_column(Float, nullable=False)
    equity: Mapped[float] = mapped_column(Float, nullable=False)
    margin: Mapped[float] = mapped_column(Float, nullable=False)
    free_margin: Mapped[float] = mapped_column(Float, nullable=False)
    margin_level: Mapped[float | None] = mapped_column(Float)
    profit: Mapped[float] = mapped_column(Float, nullable=False)
