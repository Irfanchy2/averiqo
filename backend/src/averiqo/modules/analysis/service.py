"""Loads point-in-time candles, runs the engine and stores/verifies snapshots.

This is the only analysis code that touches the database or the clock. Candles are always loaded
through ``query_candles(as_of=..., only_complete=True)``, so an analysis "as of t" can only see
candles that had closed by ``t``.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from averiqo.core.errors import NotFoundError
from averiqo.core.sessions import is_market_open
from averiqo.core.time import ensure_utc, utc_now
from averiqo.core.timeframes import DayBoundary, Timeframe
from averiqo.modules.analysis import ENGINE_VERSION
from averiqo.modules.analysis.engine import (
    TimeframeAnalysis,
    TimeframeDetail,
    analyze_timeframe,
    analyze_timeframe_detail,
)
from averiqo.modules.analysis.models import AnalysisSnapshot
from averiqo.modules.analysis.mtf import MTF_ORDER, Alignment, PivotLevels, alignment, pivot_levels
from averiqo.modules.analysis.params import AnalysisParams
from averiqo.modules.analysis.series import Series
from averiqo.modules.audit.service import Actor, record
from averiqo.modules.instruments.models import Instrument
from averiqo.modules.marketdata.repository import query_candles
from averiqo.modules.marketdata.schemas import Bar

# A live analysis warns when the newest closed candle is older than this many candle periods while
# the market is open; Phase 3 decision rules turn such warnings into a refusal to trade.
STALE_PERIODS = 3


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def fingerprint_bars(series: dict[Timeframe, list[Bar]]) -> str:
    """Hash of every candle value the analysis used, in a fixed order."""
    h = hashlib.sha256()
    for tf in sorted(series, key=lambda t: t.value):
        h.update(f"#{tf.value}\n".encode())
        for b in series[tf]:
            h.update(
                f"{b.ts.isoformat()}|{b.open!r}|{b.high!r}|{b.low!r}|{b.close!r}|{b.volume!r}|{b.spread!r}\n".encode()
            )
    return h.hexdigest()


class TimeframeStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    timeframe: Timeframe
    status: Literal["ok", "insufficient_data", "no_data"]
    stale: bool
    analysis: TimeframeAnalysis


class MtfAnalysis(BaseModel):
    """Everything here is a pure function of (candles closed by ``as_of``, ``params``, engine)."""

    model_config = ConfigDict(frozen=True)

    symbol: str
    source: str
    as_of: datetime
    engine_version: str
    params_hash: str
    input_fingerprint: str
    market_open: bool
    timeframes: list[TimeframeStatus]
    alignment: Alignment
    pivots: list[PivotLevels]
    warnings: list[str]


class TimeframeDetailResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    symbol: str
    source: str
    as_of: datetime
    engine_version: str
    params_hash: str
    input_fingerprint: str
    detail: TimeframeDetail


@dataclass(frozen=True)
class _Loaded:
    bars: list[Bar]
    series: Series


async def _load(
    session: AsyncSession, instrument: Instrument, source: str, tf: Timeframe, as_of: datetime, lookback: int
) -> _Loaded:
    boundary = DayBoundary.parse(instrument.day_boundary)
    bars = await query_candles(
        session,
        instrument_id=instrument.id,
        source=source,
        timeframe=tf,
        boundary=boundary,
        start=None,
        end=None,
        as_of=as_of,
        only_complete=True,
        limit=lookback,
    )
    return _Loaded(bars=bars, series=Series.from_bars(bars, tf, boundary))


def _is_stale(a: TimeframeAnalysis, as_of: datetime, market_open: bool) -> bool:
    if a.known_at is None or not market_open or not a.timeframe.is_intraday_fixed:
        return False
    return (as_of - a.known_at) > a.timeframe.nominal * STALE_PERIODS


def resolve_as_of(as_of: datetime | None) -> datetime:
    """``None`` means now. Microseconds are dropped so the same instant always hashes the same."""
    return ensure_utc(as_of or utc_now()).replace(microsecond=0)


async def analyze_mtf(
    session: AsyncSession,
    instrument: Instrument,
    *,
    source: str,
    as_of: datetime | None,
    params: AnalysisParams | None = None,
) -> MtfAnalysis:
    params = params or AnalysisParams()
    at = resolve_as_of(as_of)
    market_open = is_market_open(instrument.market_hours, at)
    loaded = {tf: await _load(session, instrument, source, tf, at, params.lookback) for tf in MTF_ORDER}
    analyses = {tf: analyze_timeframe(loaded[tf].series, params) for tf in MTF_ORDER}

    statuses: list[TimeframeStatus] = []
    warnings: list[str] = []
    for tf in MTF_ORDER:
        a = analyses[tf]
        status: Literal["ok", "insufficient_data", "no_data"] = (
            "no_data"
            if a.bars == 0
            else "insufficient_data"
            if a.regime.label == "insufficient_data"
            else "ok"
        )
        stale = _is_stale(a, at, market_open)
        if stale and a.known_at is not None:
            age = int((at - a.known_at).total_seconds() // 60)
            warnings.append(f"{tf.value}: newest closed candle is {age} min old while the market is open")
        if status == "no_data":
            warnings.append(f"{tf.value}: no closed candles from {source} before as_of")
        statuses.append(TimeframeStatus(timeframe=tf, status=status, stale=stale, analysis=a))

    pivots = []
    for period, tf in (("D1", Timeframe.D1), ("W1", Timeframe.W1)):
        if loaded[tf].bars:
            pivots.append(pivot_levels(period, loaded[tf].bars[-1]))  # type: ignore[arg-type]

    return MtfAnalysis(
        symbol=instrument.symbol,
        source=source,
        as_of=at,
        engine_version=ENGINE_VERSION,
        params_hash=params.fingerprint(),
        input_fingerprint=fingerprint_bars({tf: loaded[tf].bars for tf in MTF_ORDER}),
        market_open=market_open,
        timeframes=statuses,
        alignment=alignment({tf: a for tf, a in analyses.items() if a.bars}),
        pivots=pivots,
        warnings=warnings,
    )


async def analyze_detail(
    session: AsyncSession,
    instrument: Instrument,
    *,
    source: str,
    timeframe: Timeframe,
    as_of: datetime | None,
    params: AnalysisParams | None = None,
) -> TimeframeDetailResponse:
    params = params or AnalysisParams()
    at = resolve_as_of(as_of)
    loaded = await _load(session, instrument, source, timeframe, at, params.lookback)
    return TimeframeDetailResponse(
        symbol=instrument.symbol,
        source=source,
        as_of=at,
        engine_version=ENGINE_VERSION,
        params_hash=params.fingerprint(),
        input_fingerprint=fingerprint_bars({timeframe: loaded.bars}),
        detail=analyze_timeframe_detail(loaded.series, params),
    )


def result_hash(result: MtfAnalysis) -> tuple[dict[str, Any], str]:
    payload: dict[str, Any] = result.model_dump(mode="json")
    return payload, sha256_hex(canonical_json(payload))


async def create_snapshot(
    session: AsyncSession,
    instrument: Instrument,
    *,
    source: str,
    as_of: datetime | None,
    params: AnalysisParams | None,
    note: str | None,
    actor: Actor,
) -> AnalysisSnapshot:
    params = params or AnalysisParams()
    result = await analyze_mtf(session, instrument, source=source, as_of=as_of, params=params)
    payload, digest = result_hash(result)
    snap = AnalysisSnapshot(
        id=uuid.uuid4(),
        instrument_id=instrument.id,
        source=source,
        kind="mtf",
        as_of=result.as_of,
        engine_version=result.engine_version,
        params=params.model_dump(mode="json"),
        params_hash=result.params_hash,
        input_fingerprint=result.input_fingerprint,
        result=payload,
        result_hash=digest,
        note=note,
        created_by=actor.id,
    )
    session.add(snap)
    await session.flush()
    await record(
        session,
        actor=actor,
        action="analysis.snapshot.create",
        entity_type="analysis_snapshot",
        entity_id=snap.id,
        details={
            "symbol": instrument.symbol,
            "source": source,
            "as_of": result.as_of.isoformat(),
            "engine_version": result.engine_version,
            "result_hash": digest,
        },
    )
    return snap


class SnapshotVerification(BaseModel):
    snapshot_id: uuid.UUID
    match: bool
    verdict: Literal["reproduced", "input_changed", "engine_changed", "repainted"]
    explanation: str
    stored_result_hash: str
    recomputed_result_hash: str
    stored_input_fingerprint: str
    recomputed_input_fingerprint: str
    stored_engine_version: str
    current_engine_version: str


async def get_snapshot(session: AsyncSession, snapshot_id: uuid.UUID) -> AnalysisSnapshot:
    snap = await session.get(AnalysisSnapshot, snapshot_id)
    if snap is None:
        raise NotFoundError("analysis snapshot not found")
    return snap


async def verify_snapshot(session: AsyncSession, snapshot_id: uuid.UUID) -> SnapshotVerification:
    """Recompute a snapshot from the database as it is now and say whether anything moved."""
    snap = await get_snapshot(session, snapshot_id)
    instrument = await session.get(Instrument, snap.instrument_id)
    if instrument is None:
        raise NotFoundError("instrument for snapshot not found")
    params = AnalysisParams.model_validate(snap.params)
    result = await analyze_mtf(session, instrument, source=snap.source, as_of=snap.as_of, params=params)
    _, digest = result_hash(result)
    if digest == snap.result_hash:
        verdict, why = "reproduced", "recomputed result is byte-for-byte identical"
    elif result.input_fingerprint != snap.input_fingerprint:
        verdict, why = (
            "input_changed",
            "candles closed by as_of were revised or backfilled since the snapshot; not a repaint",
        )
    elif snap.engine_version != ENGINE_VERSION:
        verdict, why = (
            "engine_changed",
            f"engine changed from {snap.engine_version} to {ENGINE_VERSION}; outputs are not comparable",
        )
    else:
        verdict, why = "repainted", "same candles and engine gave a different result: this is a defect"
    return SnapshotVerification(
        snapshot_id=snap.id,
        match=digest == snap.result_hash,
        verdict=verdict,
        explanation=why,
        stored_result_hash=snap.result_hash,
        recomputed_result_hash=digest,
        stored_input_fingerprint=snap.input_fingerprint,
        recomputed_input_fingerprint=result.input_fingerprint,
        stored_engine_version=snap.engine_version,
        current_engine_version=ENGINE_VERSION,
    )


async def list_snapshots(
    session: AsyncSession, *, instrument_id: int | None, limit: int
) -> list[AnalysisSnapshot]:
    stmt = select(AnalysisSnapshot).order_by(AnalysisSnapshot.created_at.desc()).limit(limit)
    if instrument_id is not None:
        stmt = stmt.where(AnalysisSnapshot.instrument_id == instrument_id)
    return list((await session.execute(stmt)).scalars())
