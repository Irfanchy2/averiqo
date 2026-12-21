from __future__ import annotations

import uuid
from datetime import date, datetime

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from averiqo.api.deps import SessionDep, TraderDep, ViewerDep
from averiqo.core.errors import DomainError, NotFoundError
from averiqo.core.time import ensure_utc
from averiqo.core.timeframes import DayBoundary, Timeframe
from averiqo.modules.instruments.models import Instrument
from averiqo.modules.instruments.registry import get_by_symbol
from averiqo.modules.marketdata import ingest, repository
from averiqo.modules.marketdata.health import assess_historical, assess_live_quote
from averiqo.modules.marketdata.quotes import read_quotes
from averiqo.modules.marketdata.schemas import Quote

router = APIRouter(prefix="/market-data", tags=["market-data"])


class CandleOut(BaseModel):
    time: datetime
    open: float
    high: float
    low: float
    close: float
    tick_volume: float
    spread: float | None
    is_complete: bool


class CandlesResponse(BaseModel):
    symbol: str
    source: str
    timeframe: Timeframe
    day_boundary: str
    as_of: datetime | None
    volume_note: str = "tick/indicative volume reported by the source; not centralised exchange volume"
    candles: list[CandleOut]


class IngestJobCreate(BaseModel):
    symbol: str
    source: str = "dukascopy"
    start: date
    end: date
    include_spread: bool = True


class IngestJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source: str
    kind: str
    instrument_id: int
    range_start: datetime
    range_end: datetime
    status: str
    progress: dict[str, object]
    rows_written: int
    error: str | None
    attempts: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class FeedHealthOut(BaseModel):
    symbol: str
    source: str
    kind: str
    last_update: datetime | None
    age_seconds: float | None
    market_open: bool
    status: str


async def _instrument(session: SessionDep, symbol: str) -> Instrument:
    instrument = await get_by_symbol(session, symbol)
    if instrument is None:
        raise NotFoundError(f"unknown instrument {symbol}")
    return instrument


@router.get("/candles", response_model=CandlesResponse)
async def candles(
    _: ViewerDep,
    session: SessionDep,
    symbol: str,
    timeframe: Timeframe = Timeframe.H1,
    source: str = "dukascopy",
    start: datetime | None = None,
    end: datetime | None = None,
    as_of: datetime | None = Query(
        default=None, description="point-in-time view: only candles closed by then"
    ),
    only_complete: bool = False,
    limit: int = Query(default=500, ge=1, le=5000),
) -> CandlesResponse:
    instrument = await _instrument(session, symbol)
    boundary = DayBoundary.parse(instrument.day_boundary)
    try:
        bars = await repository.query_candles(
            session,
            instrument_id=instrument.id,
            source=source,
            timeframe=timeframe,
            boundary=boundary,
            start=ensure_utc(start) if start else None,
            end=ensure_utc(end) if end else None,
            as_of=ensure_utc(as_of) if as_of else None,
            only_complete=only_complete,
            limit=limit,
        )
    except ValueError as exc:
        raise DomainError(str(exc), code="invalid_time") from exc
    return CandlesResponse(
        symbol=instrument.symbol,
        source=source,
        timeframe=timeframe,
        day_boundary=str(boundary),
        as_of=as_of,
        candles=[
            CandleOut(
                time=b.ts,
                open=b.open,
                high=b.high,
                low=b.low,
                close=b.close,
                tick_volume=b.volume,
                spread=b.spread,
                is_complete=b.is_complete,
            )
            for b in bars
        ],
    )


@router.get("/sources")
async def sources(_: ViewerDep, session: SessionDep, symbol: str) -> dict[str, object]:
    instrument = await _instrument(session, symbol)
    return {"symbol": instrument.symbol, "series": await repository.source_summary(session, instrument.id)}


@router.get("/quotes", response_model=list[Quote])
async def quotes(_: ViewerDep, request: Request) -> list[Quote]:
    return await read_quotes(getattr(request.app.state, "redis", None))


@router.get("/health", response_model=list[FeedHealthOut])
async def health(_: ViewerDep, request: Request, session: SessionDep) -> list[FeedHealthOut]:
    instruments = list(
        (
            await session.execute(
                select(Instrument).where(Instrument.is_active.is_(True)).order_by(Instrument.priority)
            )
        ).scalars()
    )
    by_id = {i.id: i for i in instruments}
    out: list[FeedHealthOut] = []
    for (iid, src), ts in (await repository.latest_bar_times(session)).items():
        inst = by_id.get(iid)
        if inst is None:
            continue
        h = assess_historical(inst.symbol, src, inst.market_hours, ts)
        out.append(FeedHealthOut(kind="historical", **h.__dict__))
    for q in await read_quotes(getattr(request.app.state, "redis", None)):
        inst = next((i for i in instruments if i.symbol == q.symbol), None)
        if inst is None:
            continue
        h = assess_live_quote(inst.symbol, q.source, inst.market_hours, q.received_at)
        out.append(FeedHealthOut(kind="live", **h.__dict__))
    reported = {o.symbol for o in out}
    for inst in instruments:
        if inst.symbol not in reported:
            h = assess_historical(inst.symbol, "-", inst.market_hours, None)
            out.append(FeedHealthOut(kind="none", **h.__dict__))
    priority = {i.symbol: i.priority for i in instruments}
    return sorted(out, key=lambda o: (priority.get(o.symbol, 999), o.kind, o.source))


@router.post("/ingest-jobs", response_model=IngestJobOut, status_code=201)
async def create_ingest_job(body: IngestJobCreate, trader: TraderDep, session: SessionDep) -> object:
    instrument = await _instrument(session, body.symbol)
    job = await ingest.create_job(
        session,
        instrument=instrument,
        source=body.source,
        start=body.start,
        end=body.end,
        include_spread=body.include_spread,
        actor=trader.actor(),
    )
    await session.commit()
    return job


@router.get("/ingest-jobs", response_model=list[IngestJobOut])
async def list_ingest_jobs(
    _: ViewerDep, session: SessionDep, limit: int = Query(default=50, ge=1, le=200)
) -> object:
    return await ingest.list_jobs(session, limit=limit)


@router.post("/ingest-jobs/{job_id}/cancel", response_model=IngestJobOut)
async def cancel_ingest_job(job_id: uuid.UUID, trader: TraderDep, session: SessionDep) -> object:
    job = await ingest.request_cancel(session, job_id, trader.actor())
    await session.commit()
    return job
