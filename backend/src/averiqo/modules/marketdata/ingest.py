"""Historical import jobs (durable queue in PostgreSQL, executed by the worker)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from averiqo.core.errors import DomainError, NotFoundError
from averiqo.core.sessions import MarketHoursTemplate
from averiqo.core.time import utc_now
from averiqo.core.timeframes import DayBoundary, Timeframe, floor_to_timeframe, next_open
from averiqo.logging import get_logger
from averiqo.modules.audit import service as audit
from averiqo.modules.audit.service import Actor
from averiqo.modules.instruments.models import Instrument
from averiqo.modules.marketdata import repository as repo
from averiqo.modules.marketdata.aggregation import AGGREGATED_TIMEFRAMES, aggregate
from averiqo.modules.marketdata.models import IngestJob
from averiqo.modules.marketdata.providers.base import HistoricalBarProvider
from averiqo.modules.marketdata.providers.dukascopy import PriceSanityError, check_sanity

log = get_logger(__name__)

MAX_DAYS_PER_JOB = 1500
SUPPORTED_SOURCES = ("dukascopy",)
TERMINAL = ("succeeded", "failed", "cancelled")


async def create_job(
    session: AsyncSession,
    *,
    instrument: Instrument,
    source: str,
    start: date,
    end: date,
    include_spread: bool,
    actor: Actor,
) -> IngestJob:
    if source not in SUPPORTED_SOURCES:
        raise DomainError(f"unsupported historical source '{source}'", code="unsupported_source")
    if source not in instrument.data_source_symbols:
        raise DomainError(f"{instrument.symbol} has no '{source}' symbol mapping", code="no_source_mapping")
    today = utc_now().date()
    if end >= today:
        end = today - timedelta(days=1)  # the current UTC day is never complete
    if start > end:
        raise DomainError("start must be on or before end (and before today)", code="invalid_range")
    if (end - start).days + 1 > MAX_DAYS_PER_JOB:
        raise DomainError(
            f"a job may cover at most {MAX_DAYS_PER_JOB} days; split the range", code="range_too_large"
        )
    job = IngestJob(
        source=source,
        kind="m1_candles",
        instrument_id=instrument.id,
        range_start=datetime(start.year, start.month, start.day, tzinfo=UTC),
        range_end=datetime(end.year, end.month, end.day, tzinfo=UTC) + timedelta(days=1),
        options={"include_spread": include_spread, "skip_existing": True},
        status="pending",
        requested_by=actor.id,
    )
    session.add(job)
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="marketdata.ingest_requested",
        entity_type="ingest_job",
        entity_id=job.id,
        details={
            "symbol": instrument.symbol,
            "source": source,
            "start": start.isoformat(),
            "end": end.isoformat(),
        },
    )
    return job


async def request_cancel(session: AsyncSession, job_id: uuid.UUID, actor: Actor) -> IngestJob:
    job = await session.get(IngestJob, job_id, with_for_update=True)
    if job is None:
        raise NotFoundError("job not found")
    if job.status in TERMINAL:
        return job
    job.status = "cancelled" if job.status == "pending" else "cancel_requested"
    await audit.record(
        session, actor=actor, action="marketdata.ingest_cancel", entity_type="ingest_job", entity_id=job.id
    )
    return job


async def claim_next_job(session: AsyncSession) -> uuid.UUID | None:
    row = (
        await session.execute(
            text(
                """
                UPDATE ingest_jobs SET status = 'running', started_at = now(), attempts = attempts + 1,
                       updated_at = now()
                WHERE id = (
                    SELECT id FROM ingest_jobs WHERE status = 'pending'
                    ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1
                )
                RETURNING id
                """
            )
        )
    ).scalar_one_or_none()
    await session.commit()
    return row


async def recover_stale_jobs(session: AsyncSession, *, stale_after: timedelta = timedelta(minutes=30)) -> int:
    """Return jobs orphaned by a crashed worker to the queue (imports are idempotent)."""
    result = await session.execute(
        update(IngestJob)
        .where(IngestJob.status == "running", IngestJob.updated_at < utc_now() - stale_after)
        .values(status="pending")
    )
    await session.commit()
    return result.rowcount or 0  # type: ignore[attr-defined]


def days_in_range(start: datetime, end: datetime) -> list[date]:
    first, last = start.date(), (end - timedelta(microseconds=1)).date()
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def closed_all_day(template: str, day: date) -> bool:
    """Saturday is closed for every non-crypto reference template (no request needed)."""
    return MarketHoursTemplate(template) != MarketHoursTemplate.CRYPTO_24X7 and day.weekday() == 5


async def rebuild_aggregates(
    session: AsyncSession,
    *,
    instrument: Instrument,
    source: str,
    start: datetime,
    end: datetime,
    now: datetime | None = None,
) -> int:
    """Recompute M5..W1 for every bucket overlapping [start, end), in week-aligned chunks."""
    now = now or utc_now()
    boundary = DayBoundary.parse(instrument.day_boundary)
    chunk_start = floor_to_timeframe(start, Timeframe.W1, boundary)
    stop = next_open(
        floor_to_timeframe(end - timedelta(microseconds=1), Timeframe.W1, boundary), Timeframe.W1, boundary
    )
    written = 0
    while chunk_start < stop:
        chunk_end = chunk_start
        for _ in range(4):
            chunk_end = next_open(chunk_end, Timeframe.W1, boundary)
        chunk_end = min(chunk_end, stop)
        m1 = await repo.load_bars(
            session,
            instrument_id=instrument.id,
            source=source,
            timeframe=Timeframe.M1,
            start=chunk_start,
            end=chunk_end,
        )
        if m1:
            covered = await repo.covered_days(
                session,
                instrument_id=instrument.id,
                source=source,
                start=chunk_start.date() - timedelta(days=1),
                end=chunk_end.date() + timedelta(days=1),
            )
            for tf in AGGREGATED_TIMEFRAMES:
                bars = aggregate(m1, tf, boundary=boundary, now=now, covered_days=covered)
                written += await repo.upsert_candles(
                    session, instrument_id=instrument.id, source=source, timeframe=tf, bars=bars
                )
        chunk_start = chunk_end
    return written


async def run_job(
    sessionmaker: async_sessionmaker[AsyncSession], job_id: uuid.UUID, provider: HistoricalBarProvider
) -> str:
    """Execute one claimed job. Each day is committed separately, so a crash loses at most one
    day of work and a retry resumes where it stopped (``skip_existing``)."""
    async with sessionmaker() as session:
        job = await session.get(IngestJob, job_id)
        if job is None:
            return "missing"
        instrument = await session.get(Instrument, job.instrument_id)
        assert instrument is not None
        mapping: dict[str, Any] = instrument.data_source_symbols[job.source]
        source_symbol = mapping["symbol"]
        divisor = float(mapping["point_divisor"])
        sanity: tuple[float, float] | None = (
            (float(mapping["sanity_range"][0]), float(mapping["sanity_range"][1]))
            if mapping.get("sanity_range")
            else None
        )
        include_spread = bool(job.options.get("include_spread", True))
        skip_existing = bool(job.options.get("skip_existing", True))
        days = days_in_range(job.range_start, job.range_end)
        already = (
            await repo.covered_days(
                session, instrument_id=instrument.id, source=job.source, start=days[0], end=days[-1]
            )
            if skip_existing
            else set()
        )
        log.info("ingest.start", job=str(job.id), symbol=instrument.symbol, days=len(days))

        fetched = skipped = bars_total = 0
        try:
            for index, day in enumerate(days):
                await session.refresh(job, attribute_names=["status"])
                if job.status == "cancel_requested":
                    await _rebuild_partial(session, instrument, job)
                    job.status = "cancelled"
                    job.finished_at = utc_now()
                    await session.commit()
                    return "cancelled"
                if day in already:
                    skipped += 1
                    continue
                if closed_all_day(instrument.market_hours, day):
                    await repo.mark_coverage(
                        session,
                        instrument_id=instrument.id,
                        source=job.source,
                        day=day,
                        bar_count=0,
                        note="closed_reference_hours",
                    )
                    skipped += 1
                else:
                    bars = await provider.minute_bars_for_day(
                        source_symbol, day, divisor=divisor, include_spread=include_spread
                    )
                    check_sanity(bars, sanity, instrument.symbol)
                    await repo.upsert_candles(
                        session,
                        instrument_id=instrument.id,
                        source=job.source,
                        timeframe=Timeframe.M1,
                        bars=bars,
                    )
                    await repo.mark_coverage(
                        session,
                        instrument_id=instrument.id,
                        source=job.source,
                        day=day,
                        bar_count=len(bars),
                        note=None if bars else "no_data",
                    )
                    fetched += 1
                    bars_total += len(bars)
                    job.rows_written += len(bars)
                job.progress = {
                    "days_total": len(days),
                    "days_done": index + 1,
                    "days_fetched": fetched,
                    "days_skipped": skipped,
                    "current_day": day.isoformat(),
                }
                await session.commit()

            aggregated = await rebuild_aggregates(
                session, instrument=instrument, source=job.source, start=job.range_start, end=job.range_end
            )
            job.progress = {**job.progress, "aggregated_rows": aggregated}
            job.status = "succeeded"
            job.error = None
            job.finished_at = utc_now()
            await audit.record(
                session,
                actor=Actor(type="service", label="worker"),
                action="marketdata.ingest_completed",
                entity_type="ingest_job",
                entity_id=job.id,
                details={
                    "symbol": instrument.symbol,
                    "m1_rows": bars_total,
                    "days_fetched": fetched,
                    "days_skipped": skipped,
                },
            )
            await session.commit()
            log.info("ingest.done", job=str(job.id), rows=bars_total)
            return "succeeded"
        except (PriceSanityError, Exception) as exc:  # noqa: BLE001 - job must record any failure
            await session.rollback()
            job = await session.get(IngestJob, job_id)
            assert job is not None
            job.status = "failed"
            job.error = f"{type(exc).__name__}: {exc}"[:2000]
            job.finished_at = utc_now()
            # Days committed before the failure stay stored (and are skipped by a retry); build their
            # higher timeframes now so the stored M1 data is usable.
            refreshed = await session.get(Instrument, job.instrument_id)
            if refreshed is not None:
                await _rebuild_partial(session, refreshed, job)
            await audit.record(
                session,
                actor=Actor(type="service", label="worker"),
                action="marketdata.ingest_failed",
                outcome="failure",
                entity_type="ingest_job",
                entity_id=job.id,
                details={"error": job.error[:500]},
            )
            await session.commit()
            log.error("ingest.failed", job=str(job_id), error=str(exc))
            return "failed"


async def _rebuild_partial(session: AsyncSession, instrument: Instrument, job: IngestJob) -> None:
    """Best-effort aggregate rebuild after a job stops early. Candles over days that were not
    fetched stay incomplete, because completeness requires coverage of every spanned day."""
    try:
        aggregated = await rebuild_aggregates(
            session, instrument=instrument, source=job.source, start=job.range_start, end=job.range_end
        )
        job.progress = {**(job.progress or {}), "aggregated_rows": aggregated}
    except Exception as exc:  # noqa: BLE001 - must not mask the original failure
        await session.rollback()
        log.warning("ingest.partial_rebuild_failed", job=str(job.id), error=str(exc))


async def list_jobs(session: AsyncSession, limit: int = 50) -> list[IngestJob]:
    return list(
        (
            await session.execute(select(IngestJob).order_by(IngestJob.created_at.desc()).limit(limit))
        ).scalars()
    )
