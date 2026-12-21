"""Append-only, hash-chained audit trail."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from averiqo.core.time import utc_now
from averiqo.modules.audit.models import AuditLog

GENESIS_HASH = "0" * 64
# Arbitrary constant key for pg_advisory_xact_lock: serialises appends so the chain stays linear.
_AUDIT_LOCK_KEY = 7_311_046_202


@dataclass(frozen=True)
class Actor:
    type: str  # user | system | service | external
    id: uuid.UUID | None = None
    label: str | None = None
    ip: str | None = None

    @classmethod
    def system(cls, label: str = "system") -> Actor:
        return cls(type="system", label=label)


def _canonical(record: dict[str, Any]) -> str:
    return json.dumps(record, sort_keys=True, separators=(",", ":"), default=str, ensure_ascii=False)


def compute_hash(prev_hash: str, row: dict[str, Any]) -> str:
    return hashlib.sha256((prev_hash + "|" + _canonical(row)).encode()).hexdigest()


def _hashable_fields(
    *,
    occurred_at: datetime,
    actor_type: str,
    actor_id: uuid.UUID | None,
    actor_label: str | None,
    action: str,
    entity_type: str | None,
    entity_id: str | None,
    outcome: str,
    ip: str | None,
    details: dict[str, Any],
) -> dict[str, Any]:
    return {
        "occurred_at": occurred_at.isoformat(),
        "actor_type": actor_type,
        "actor_id": str(actor_id) if actor_id else None,
        "actor_label": actor_label,
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "outcome": outcome,
        "ip": ip,
        "details": details,
    }


async def record(
    session: AsyncSession,
    *,
    actor: Actor,
    action: str,
    outcome: str = "success",
    entity_type: str | None = None,
    entity_id: str | uuid.UUID | int | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an audit event inside the caller's transaction (commits with the audited change)."""
    # Normalise details through JSON so the stored JSONB and the hashed form are identical.
    clean_details: dict[str, Any] = json.loads(_canonical(details or {}))
    await session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _AUDIT_LOCK_KEY})
    prev = (
        await session.execute(select(AuditLog.hash).order_by(AuditLog.id.desc()).limit(1))
    ).scalar_one_or_none() or GENESIS_HASH
    occurred_at = utc_now()
    fields = _hashable_fields(
        occurred_at=occurred_at,
        actor_type=actor.type,
        actor_id=actor.id,
        actor_label=actor.label,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        outcome=outcome,
        ip=actor.ip,
        details=clean_details,
    )
    entry = AuditLog(
        occurred_at=occurred_at,
        actor_type=actor.type,
        actor_id=actor.id,
        actor_label=actor.label,
        action=action,
        entity_type=entity_type,
        entity_id=fields["entity_id"],
        outcome=outcome,
        ip=actor.ip,
        details=clean_details,
        prev_hash=prev,
        hash=compute_hash(prev, fields),
    )
    session.add(entry)
    await session.flush()
    return entry


@dataclass(frozen=True)
class ChainVerification:
    ok: bool
    checked: int
    first_invalid_id: int | None = None
    reason: str | None = None


async def verify_chain(session: AsyncSession, batch_size: int = 5000) -> ChainVerification:
    prev = GENESIS_HASH
    checked = 0
    last_id = 0
    while True:
        rows = (
            (
                await session.execute(
                    select(AuditLog).where(AuditLog.id > last_id).order_by(AuditLog.id).limit(batch_size)
                )
            )
            .scalars()
            .all()
        )
        if not rows:
            return ChainVerification(ok=True, checked=checked)
        for row in rows:
            if row.prev_hash != prev:
                return ChainVerification(False, checked, row.id, "prev_hash does not match preceding row")
            fields = _hashable_fields(
                occurred_at=row.occurred_at,
                actor_type=row.actor_type,
                actor_id=row.actor_id,
                actor_label=row.actor_label,
                action=row.action,
                entity_type=row.entity_type,
                entity_id=row.entity_id,
                outcome=row.outcome,
                ip=row.ip,
                details=row.details,
            )
            if compute_hash(prev, fields) != row.hash:
                return ChainVerification(False, checked, row.id, "row content does not match its hash")
            prev = row.hash
            checked += 1
            last_id = row.id
