from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from averiqo.db.base import Base


class AnalysisSnapshot(Base):
    """An analysis result frozen with everything needed to reproduce it.

    Rows are immutable (a trigger rejects UPDATE). ``input_fingerprint`` hashes the exact candles
    used, ``result_hash`` the canonical JSON of ``result``. Re-running the engine at the same
    ``as_of`` with the same ``params`` must give the same hash unless the stored candles were revised
    (fingerprint differs) or the engine changed (``engine_version`` differs); anything else is a
    repaint and is reported as such by the verify endpoint.
    """

    __tablename__ = "analysis_snapshots"
    __table_args__ = (Index("ix_analysis_snapshots_instrument_as_of", "instrument_id", "as_of"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    instrument_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("instruments.id", ondelete="RESTRICT"), nullable=False
    )
    source: Mapped[str] = mapped_column(String(60), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="mtf")
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(20), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    params_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    input_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    result_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[str | None] = mapped_column(String(200))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
