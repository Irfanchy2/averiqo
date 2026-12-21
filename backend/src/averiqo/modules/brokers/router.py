from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from averiqo.api.deps import AdminDep, CipherDep, SessionDep, SettingsDep, StepUpDep, TraderDep, ViewerDep
from averiqo.core.errors import DomainError
from averiqo.core.time import utc_now
from averiqo.modules.brokers import service
from averiqo.modules.brokers.adapters.base import Deal, PendingOrder, Position
from averiqo.modules.brokers.models import BrokerConnection, BrokerSymbol

router = APIRouter(prefix="/brokers", tags=["brokers"])


class ConnectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    adapter: str
    environment: str
    broker_name: str
    bridge_url: str
    day_boundary: str
    is_enabled: bool
    status: str
    status_detail: str | None
    last_heartbeat_at: datetime | None
    last_latency_ms: float | None
    account_login: str | None
    account_server: str | None
    account_currency: str | None
    account_trade_mode: str | None
    created_at: datetime
    token_configured: bool = True


class ConnectionCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    environment: str = Field(pattern="^(demo|live)$")
    broker_name: str = Field(default="", max_length=100)
    bridge_url: str = Field(max_length=500)
    bridge_token: str = Field(min_length=24, max_length=500)
    day_boundary: str = "UTC"


class ConnectionUpdate(BaseModel):
    broker_name: str | None = Field(default=None, max_length=100)
    bridge_url: str | None = Field(default=None, max_length=500)
    bridge_token: str | None = Field(default=None, min_length=24, max_length=500)
    is_enabled: bool | None = None
    day_boundary: str | None = None


class SymbolOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    broker_symbol: str
    instrument_id: int | None
    description: str | None
    digits: int
    tick_size: float
    tick_value: float
    contract_size: float
    volume_min: float
    volume_max: float
    volume_step: float
    currency_profit: str | None
    trade_mode: str | None
    stops_level: int | None
    swap_long: float | None
    swap_short: float | None
    spread_points: int | None
    synced_at: datetime


@router.get("", response_model=list[ConnectionOut])
async def list_connections(_: ViewerDep, session: SessionDep) -> list[BrokerConnection]:
    return list(
        (await session.execute(select(BrokerConnection).order_by(BrokerConnection.created_at))).scalars()
    )


@router.post("", response_model=ConnectionOut, status_code=201)
async def create_connection(
    body: ConnectionCreate,
    admin: AdminDep,
    _: StepUpDep,
    session: SessionDep,
    settings: SettingsDep,
    cipher: CipherDep,
) -> BrokerConnection:
    conn = await service.create_connection(
        session,
        settings,
        cipher,
        name=body.name,
        environment=body.environment,
        broker_name=body.broker_name,
        bridge_url=body.bridge_url,
        bridge_token=body.bridge_token,
        day_boundary=body.day_boundary,
        actor=admin.actor(),
    )
    await session.commit()
    return conn


@router.patch("/{connection_id}", response_model=ConnectionOut)
async def update_connection(
    connection_id: uuid.UUID,
    body: ConnectionUpdate,
    admin: AdminDep,
    _: StepUpDep,
    session: SessionDep,
    settings: SettingsDep,
    cipher: CipherDep,
) -> BrokerConnection:
    conn = await service.get_connection(session, connection_id)
    await service.update_connection(
        session, settings, cipher, conn, changes=body.model_dump(exclude_none=True), actor=admin.actor()
    )
    await session.commit()
    return conn


@router.post("/{connection_id}/test", response_model=ConnectionOut)
async def test_connection(
    connection_id: uuid.UUID, trader: TraderDep, session: SessionDep, cipher: CipherDep
) -> BrokerConnection:
    conn = await service.get_connection(session, connection_id)
    await service.check_connection(session, cipher, conn)
    from averiqo.modules.audit import service as audit

    await audit.record(
        session,
        actor=trader.actor(),
        action="broker.connection_tested",
        entity_type="broker_connection",
        entity_id=conn.id,
        details={"status": conn.status},
    )
    await session.commit()
    return conn


@router.post("/{connection_id}/sync-symbols")
async def sync_symbols(
    connection_id: uuid.UUID, trader: TraderDep, session: SessionDep, cipher: CipherDep
) -> dict[str, Any]:
    conn = await service.get_connection(session, connection_id)
    report = await service.sync_symbols(session, cipher, conn, actor=trader.actor())
    await session.commit()
    return report


@router.get("/{connection_id}/symbols", response_model=list[SymbolOut])
async def list_symbols(connection_id: uuid.UUID, _: ViewerDep, session: SessionDep) -> list[BrokerSymbol]:
    return list(
        (
            await session.execute(
                select(BrokerSymbol)
                .where(BrokerSymbol.broker_connection_id == connection_id)
                .order_by(BrokerSymbol.broker_symbol)
            )
        ).scalars()
    )


async def _usable(session: SessionDep, connection_id: uuid.UUID) -> BrokerConnection:
    conn = await service.get_connection(session, connection_id)
    if conn.status == "error":
        raise DomainError(conn.status_detail or "connection is in error state", code="connection_error")
    if not conn.is_enabled:
        raise DomainError("connection is disabled", code="connection_disabled")
    return conn


@router.get("/{connection_id}/positions", response_model=list[Position])
async def positions(
    connection_id: uuid.UUID, _: ViewerDep, session: SessionDep, cipher: CipherDep
) -> list[Position]:
    conn = await _usable(session, connection_id)
    adapter = service.adapter_for(conn, cipher)
    try:
        return await adapter.positions()
    finally:
        await service._close(adapter)


@router.get("/{connection_id}/orders", response_model=list[PendingOrder])
async def orders(
    connection_id: uuid.UUID, _: ViewerDep, session: SessionDep, cipher: CipherDep
) -> list[PendingOrder]:
    conn = await _usable(session, connection_id)
    adapter = service.adapter_for(conn, cipher)
    try:
        return await adapter.orders()
    finally:
        await service._close(adapter)


@router.get("/{connection_id}/deals", response_model=list[Deal])
async def deals(
    connection_id: uuid.UUID,
    _: ViewerDep,
    session: SessionDep,
    cipher: CipherDep,
    days: int = Query(default=7, ge=1, le=365),
) -> list[Deal]:
    conn = await _usable(session, connection_id)
    adapter = service.adapter_for(conn, cipher)
    end = utc_now()
    try:
        return await adapter.deals(end - timedelta(days=days), end)
    finally:
        await service._close(adapter)


@router.get("/{connection_id}/account")
async def account_overview(connection_id: uuid.UUID, _: ViewerDep, session: SessionDep) -> dict[str, Any]:
    conn = await service.get_connection(session, connection_id)
    return await service.account_overview(session, conn)
