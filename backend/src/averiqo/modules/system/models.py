from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from averiqo.db.base import Base


class SystemState(Base):
    """Singleton row (id = 1) holding the platform operating mode and the global kill switch."""

    __tablename__ = "system_state"
    __table_args__ = (
        CheckConstraint("id = 1", name="singleton"),
        CheckConstraint(
            "operating_mode in ('analysis','paper','demo_autonomous','live_autonomous')", name="mode_valid"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    operating_mode: Mapped[str] = mapped_column(String(30), nullable=False, default="analysis")
    mode_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mode_changed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    trading_halted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    halt_reason: Mapped[str | None] = mapped_column(Text)
    halted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    halted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
