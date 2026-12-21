from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from averiqo import __version__
from averiqo.api.deps import AdminDep, SessionDep, SettingsDep, StepUpDep, TraderDep, ViewerDep
from averiqo.core.time import utc_now
from averiqo.modules.system import capabilities, service
from averiqo.modules.system.capabilities import Component
from averiqo.modules.system.service import OperatingMode

router = APIRouter(prefix="/system", tags=["system"])


class GateOut(BaseModel):
    mode: OperatingMode
    allowed: bool
    reasons: list[str]


class SystemStatusOut(BaseModel):
    server_time: datetime
    version: str
    environment: str
    operating_mode: OperatingMode
    mode_changed_at: datetime | None
    trading_halted: bool
    halt_reason: str | None
    halted_at: datetime | None
    live_trading_allowed_by_env: bool
    components: dict[str, bool]
    mode_gates: list[GateOut]


class ModeChangeRequest(BaseModel):
    mode: OperatingMode
    reason: str = Field(min_length=3, max_length=500)
    confirmation: str | None = Field(default=None, max_length=60)


class HaltRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


async def _status(session: Any, settings: Any) -> SystemStatusOut:
    state = await service.get_state(session)
    return SystemStatusOut(
        server_time=utc_now(),
        version=__version__,
        environment=settings.environment.value,
        operating_mode=OperatingMode(state.operating_mode),
        mode_changed_at=state.mode_changed_at,
        trading_halted=state.trading_halted,
        halt_reason=state.halt_reason,
        halted_at=state.halted_at,
        live_trading_allowed_by_env=settings.allow_live_trading,
        components={c.value: c in capabilities.IMPLEMENTED_COMPONENTS for c in Component},
        mode_gates=[
            GateOut(
                mode=m,
                **{
                    k: v
                    for k, v in service.evaluate_gates(
                        m, settings=settings, halted=state.trading_halted
                    ).__dict__.items()
                    if k != "target"
                },
            )
            for m in OperatingMode
        ],
    )


@router.get("/status", response_model=SystemStatusOut)
async def status(_: ViewerDep, session: SessionDep, settings: SettingsDep) -> SystemStatusOut:
    return await _status(session, settings)


@router.post("/mode/escalate", response_model=SystemStatusOut)
async def escalate_mode(
    body: ModeChangeRequest, admin: AdminDep, _: StepUpDep, session: SessionDep, settings: SettingsDep
) -> SystemStatusOut:
    await service.change_mode(
        session,
        settings,
        target=body.mode,
        actor=admin.actor(),
        actor_role=admin.role,
        step_up_verified=True,
        confirmation=body.confirmation,
        reason=body.reason,
    )
    return await _status(session, settings)


@router.post("/mode/de-escalate", response_model=SystemStatusOut)
async def de_escalate_mode(
    body: ModeChangeRequest, trader: TraderDep, session: SessionDep, settings: SettingsDep
) -> SystemStatusOut:
    state = await service.get_state(session)
    if body.mode.level > OperatingMode(state.operating_mode).level:
        from averiqo.core.errors import DomainError

        raise DomainError("use /system/mode/escalate to move to a riskier mode", code="not_a_de_escalation")
    await service.change_mode(
        session,
        settings,
        target=body.mode,
        actor=trader.actor(),
        actor_role=trader.role,
        step_up_verified=False,
        confirmation=None,
        reason=body.reason,
    )
    return await _status(session, settings)


@router.post("/halt", response_model=SystemStatusOut)
async def halt(
    body: HaltRequest, trader: TraderDep, session: SessionDep, settings: SettingsDep
) -> SystemStatusOut:
    await service.halt(session, actor=trader.actor(), reason=body.reason)
    return await _status(session, settings)


@router.post("/resume", response_model=SystemStatusOut)
async def resume(
    body: HaltRequest, admin: AdminDep, _: StepUpDep, session: SessionDep, settings: SettingsDep
) -> SystemStatusOut:
    await service.resume(session, actor=admin.actor(), reason=body.reason)
    return await _status(session, settings)


health_router = APIRouter(tags=["health"])


@health_router.get("/health")
async def health(request: Request, session: SessionDep) -> dict[str, Any]:
    """Unauthenticated liveness/readiness probe. Reveals no configuration."""
    checks: dict[str, str] = {}
    try:
        await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:  # noqa: BLE001 - any failure means not ready
        checks["database"] = "error"
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        checks["redis"] = "not_configured"
    else:
        try:
            await redis.ping()
            checks["redis"] = "ok"
        except Exception:  # noqa: BLE001
            checks["redis"] = "error"
    ok = checks["database"] == "ok" and checks["redis"] != "error"
    return {"status": "ok" if ok else "degraded", "checks": checks, "time": utc_now().isoformat()}
