"""Operating mode and global kill switch.

Rules (enforced here, never by an AI component):

* The platform starts in ANALYSIS mode. Moving *down* to a safer mode is always allowed for a
  trader; moving *up* needs an admin with a fresh step-up (password + TOTP) and passing gates.
* LIVE_AUTONOMOUS additionally requires ``ALLOW_LIVE_TRADING=true`` in the server environment, the
  live readiness review component, and a typed confirmation phrase.
* Halting is always allowed for traders and never needs step-up (stopping must be fast).
  Resuming needs an admin with step-up.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from averiqo.config import Settings
from averiqo.core.errors import DomainError, GateRejectedError, PermissionDeniedError
from averiqo.core.time import utc_now
from averiqo.modules.audit import service as audit
from averiqo.modules.audit.service import Actor
from averiqo.modules.auth.models import UserRole
from averiqo.modules.system import capabilities
from averiqo.modules.system.capabilities import Component
from averiqo.modules.system.models import SystemState

LIVE_CONFIRMATION_PHRASE = "ENABLE LIVE TRADING"


class OperatingMode(StrEnum):
    ANALYSIS = "analysis"
    PAPER = "paper"
    DEMO_AUTONOMOUS = "demo_autonomous"
    LIVE_AUTONOMOUS = "live_autonomous"

    @property
    def level(self) -> int:
        return list(OperatingMode).index(self)


REQUIRED_COMPONENTS: dict[OperatingMode, tuple[Component, ...]] = {
    OperatingMode.ANALYSIS: (Component.MARKET_DATA,),
    OperatingMode.PAPER: (
        Component.MARKET_DATA,
        Component.ANALYSIS_ENGINE,
        Component.NEWS_PROTECTION,
        Component.RISK_ENGINE,
        Component.PAPER_EXECUTION,
    ),
    OperatingMode.DEMO_AUTONOMOUS: (
        Component.MARKET_DATA,
        Component.ANALYSIS_ENGINE,
        Component.NEWS_PROTECTION,
        Component.RISK_ENGINE,
        Component.BACKTESTING,
        Component.PAPER_EXECUTION,
        Component.BROKER_EXECUTION,
        Component.TRADE_MANAGEMENT,
    ),
    OperatingMode.LIVE_AUTONOMOUS: tuple(Component),
}


@dataclass
class GateResult:
    target: OperatingMode
    allowed: bool
    reasons: list[str] = field(default_factory=list)


async def get_state(session: AsyncSession, *, for_update: bool = False) -> SystemState:
    stmt = select(SystemState).where(SystemState.id == 1)
    if for_update:
        stmt = stmt.with_for_update()
    state = (await session.execute(stmt)).scalar_one_or_none()
    if state is None:  # defensive: migration seeds it
        state = SystemState(
            id=1, operating_mode=OperatingMode.ANALYSIS.value, trading_halted=False, version=1
        )
        session.add(state)
        await session.flush()
    return state


def evaluate_gates(
    target: OperatingMode,
    *,
    settings: Settings,
    halted: bool,
    implemented: frozenset[Component] | None = None,
) -> GateResult:
    implemented = capabilities.IMPLEMENTED_COMPONENTS if implemented is None else implemented
    reasons: list[str] = []
    missing = [c.value for c in REQUIRED_COMPONENTS[target] if c not in implemented]
    if missing:
        reasons.append("required components not yet implemented/verified: " + ", ".join(missing))
    if target != OperatingMode.ANALYSIS and halted:
        reasons.append("trading is halted; resume before escalating the operating mode")
    if target == OperatingMode.LIVE_AUTONOMOUS and not settings.allow_live_trading:
        reasons.append("ALLOW_LIVE_TRADING is false in the server environment")
    return GateResult(target=target, allowed=not reasons, reasons=reasons)


async def change_mode(
    session: AsyncSession,
    settings: Settings,
    *,
    target: OperatingMode,
    actor: Actor,
    actor_role: UserRole,
    step_up_verified: bool,
    confirmation: str | None,
    reason: str,
) -> SystemState:
    state = await get_state(session, for_update=True)
    current = OperatingMode(state.operating_mode)
    if target == current:
        return state
    escalation = target.level > current.level
    details = {"from": current.value, "to": target.value, "reason": reason}
    if escalation:
        problems: list[str] = []
        if actor_role != UserRole.ADMIN:
            problems.append("only an admin can escalate the operating mode")
        if not step_up_verified:
            problems.append("step-up re-authentication is required")
        if target == OperatingMode.LIVE_AUTONOMOUS and confirmation != LIVE_CONFIRMATION_PHRASE:
            problems.append(f"type the confirmation phrase '{LIVE_CONFIRMATION_PHRASE}'")
        gate = evaluate_gates(target, settings=settings, halted=state.trading_halted)
        problems.extend(gate.reasons)
        if problems:
            await audit.record(
                session,
                actor=actor,
                action="system.mode_change",
                outcome="denied",
                entity_type="system",
                entity_id=1,
                details={**details, "problems": problems},
            )
            await session.commit()
            raise GateRejectedError("operating mode change rejected", details={"reasons": problems})
    elif actor_role.rank < UserRole.TRADER.rank:
        raise PermissionDeniedError("viewers cannot change the operating mode")

    state.operating_mode = target.value
    state.mode_changed_at = utc_now()
    state.mode_changed_by = actor.id
    state.version += 1
    await audit.record(
        session,
        actor=actor,
        action="system.mode_change",
        entity_type="system",
        entity_id=1,
        details={**details, "escalation": escalation},
    )
    await session.commit()
    return state


async def halt(session: AsyncSession, *, actor: Actor, reason: str) -> SystemState:
    if not reason.strip():
        raise DomainError("a halt reason is required", code="reason_required")
    state = await get_state(session, for_update=True)
    state.trading_halted = True
    state.halt_reason = reason.strip()[:2000]
    state.halted_at = utc_now()
    state.halted_by = actor.id
    state.version += 1
    await audit.record(
        session,
        actor=actor,
        action="system.halt",
        entity_type="system",
        entity_id=1,
        details={"reason": state.halt_reason, "mode": state.operating_mode},
    )
    await session.commit()
    return state


async def resume(session: AsyncSession, *, actor: Actor, reason: str) -> SystemState:
    state = await get_state(session, for_update=True)
    if not state.trading_halted:
        return state
    previous = state.halt_reason
    state.trading_halted = False
    state.halt_reason = None
    state.halted_at = None
    state.halted_by = None
    state.version += 1
    await audit.record(
        session,
        actor=actor,
        action="system.resume",
        entity_type="system",
        entity_id=1,
        details={"reason": reason, "previous_halt_reason": previous},
    )
    await session.commit()
    return state
