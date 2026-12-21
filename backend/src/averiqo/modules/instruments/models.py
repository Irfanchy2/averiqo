from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from averiqo.db.base import Base, TimestampMixin


class Instrument(Base, TimestampMixin):
    """Canonical instrument registry.

    Contract fields here are *reference defaults* only. Position sizing must use the broker's
    own synced specification (``broker_symbols``) because contract size, tick value and volume
    limits differ between brokers and account types.
    """

    __tablename__ = "instruments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(20), nullable=False)
    base_currency: Mapped[str] = mapped_column(String(10), nullable=False)
    quote_currency: Mapped[str] = mapped_column(String(10), nullable=False)
    digits: Mapped[int] = mapped_column(Integer, nullable=False)
    tick_size: Mapped[Decimal] = mapped_column(Numeric(20, 10), nullable=False)
    contract_size: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    min_volume: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    max_volume: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    volume_step: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    market_hours: Mapped[str] = mapped_column(String(30), nullable=False)
    day_boundary: Mapped[str] = mapped_column(String(60), nullable=False, default="UTC")
    correlation_group: Mapped[str] = mapped_column(String(40), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    data_source_symbols: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    broker_symbol_aliases: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    notes: Mapped[str | None] = mapped_column(Text)
