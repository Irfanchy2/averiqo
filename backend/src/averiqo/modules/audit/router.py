from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from averiqo.api.deps import AdminDep, SessionDep, TraderDep
from averiqo.modules.audit.models import AuditLog
from averiqo.modules.audit.service import verify_chain

router = APIRouter(prefix="/audit", tags=["audit"])


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: datetime
    actor_type: str
    actor_id: uuid.UUID | None
    actor_label: str | None
    action: str
    entity_type: str | None
    entity_id: str | None
    outcome: str
    ip: str | None
    details: dict[str, Any]
    hash: str


class AuditPage(BaseModel):
    items: list[AuditOut]
    next_before_id: int | None


@router.get("", response_model=AuditPage)
async def list_audit(
    _: TraderDep,
    session: SessionDep,
    action: str | None = Query(default=None, max_length=100),
    outcome: str | None = Query(default=None, pattern="^(success|denied|failure)$"),
    before_id: int | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> AuditPage:
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if action:
        stmt = stmt.where(AuditLog.action.startswith(action))
    if outcome:
        stmt = stmt.where(AuditLog.outcome == outcome)
    if before_id:
        stmt = stmt.where(AuditLog.id < before_id)
    rows = list((await session.execute(stmt)).scalars())
    return AuditPage(
        items=[AuditOut.model_validate(r) for r in rows],
        next_before_id=rows[-1].id if len(rows) == limit else None,
    )


@router.get("/verify")
async def verify(_: AdminDep, session: SessionDep) -> dict[str, Any]:
    result = await verify_chain(session)
    return result.__dict__
