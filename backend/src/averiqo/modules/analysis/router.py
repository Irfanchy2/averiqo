"""Read-only market analysis endpoints. Nothing here can place, modify or close an order."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from averiqo.api.deps import SessionDep, TraderDep, ViewerDep
from averiqo.core.errors import NotFoundError
from averiqo.core.timeframes import Timeframe
from averiqo.modules.analysis import ENGINE_VERSION, service
from averiqo.modules.analysis.mtf import MTF_ORDER, MTF_WEIGHTS
from averiqo.modules.analysis.params import AnalysisParams
from averiqo.modules.instruments.models import Instrument
from averiqo.modules.instruments.registry import get_by_symbol

router = APIRouter(prefix="/analysis", tags=["analysis"])

AS_OF = Query(default=None, description="point-in-time analysis: only candles closed by then (default: now)")


async def _instrument(session: SessionDep, symbol: str) -> Instrument:
    instrument = await get_by_symbol(session, symbol)
    if instrument is None:
        raise NotFoundError(f"unknown instrument {symbol}")
    return instrument


class EngineInfo(BaseModel):
    engine_version: str
    timeframes: list[Timeframe]
    weights: dict[str, int]
    default_params: AnalysisParams
    default_params_hash: str


@router.get("/engine", response_model=EngineInfo)
async def engine_info(_: ViewerDep) -> EngineInfo:
    params = AnalysisParams()
    return EngineInfo(
        engine_version=ENGINE_VERSION,
        timeframes=list(MTF_ORDER),
        weights={tf.value: w for tf, w in MTF_WEIGHTS.items()},
        default_params=params,
        default_params_hash=params.fingerprint(),
    )


@router.get("/mtf", response_model=service.MtfAnalysis)
async def mtf(
    _: ViewerDep,
    session: SessionDep,
    symbol: str,
    source: str = "dukascopy",
    as_of: datetime | None = AS_OF,
    lookback: int = Query(default=600, ge=100, le=5000),
) -> service.MtfAnalysis:
    instrument = await _instrument(session, symbol)
    return await service.analyze_mtf(
        session, instrument, source=source, as_of=as_of, params=AnalysisParams(lookback=lookback)
    )


@router.get("/timeframe", response_model=service.TimeframeDetailResponse)
async def timeframe_detail(
    _: ViewerDep,
    session: SessionDep,
    symbol: str,
    timeframe: Timeframe = Timeframe.H1,
    source: str = "dukascopy",
    as_of: datetime | None = AS_OF,
    lookback: int = Query(default=600, ge=100, le=5000),
) -> service.TimeframeDetailResponse:
    instrument = await _instrument(session, symbol)
    return await service.analyze_detail(
        session,
        instrument,
        source=source,
        timeframe=timeframe,
        as_of=as_of,
        params=AnalysisParams(lookback=lookback),
    )


class SnapshotCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    source: str = "dukascopy"
    as_of: datetime | None = None
    params: AnalysisParams | None = None
    note: str | None = Field(default=None, max_length=200)


class SnapshotSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    instrument_id: int
    source: str
    kind: str
    as_of: datetime
    engine_version: str
    params_hash: str
    input_fingerprint: str
    result_hash: str
    note: str | None
    created_by: uuid.UUID | None
    created_at: datetime


class SnapshotOut(SnapshotSummary):
    params: dict[str, Any]
    result: dict[str, Any]


@router.post("/snapshots", response_model=SnapshotOut, status_code=201)
async def create_snapshot(body: SnapshotCreate, trader: TraderDep, session: SessionDep) -> object:
    instrument = await _instrument(session, body.symbol)
    snap = await service.create_snapshot(
        session,
        instrument,
        source=body.source,
        as_of=body.as_of,
        params=body.params,
        note=body.note,
        actor=trader.actor(),
    )
    await session.commit()
    return snap


@router.get("/snapshots", response_model=list[SnapshotSummary])
async def list_snapshots(
    _: ViewerDep,
    session: SessionDep,
    symbol: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> object:
    instrument_id = (await _instrument(session, symbol)).id if symbol else None
    return await service.list_snapshots(session, instrument_id=instrument_id, limit=limit)


@router.get("/snapshots/{snapshot_id}", response_model=SnapshotOut)
async def get_snapshot(snapshot_id: uuid.UUID, _: ViewerDep, session: SessionDep) -> object:
    return await service.get_snapshot(session, snapshot_id)


@router.post("/snapshots/{snapshot_id}/verify", response_model=service.SnapshotVerification)
async def verify_snapshot(snapshot_id: uuid.UUID, _: ViewerDep, session: SessionDep) -> object:
    return await service.verify_snapshot(session, snapshot_id)
