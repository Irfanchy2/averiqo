"""Background worker: historical import queue, broker heartbeats, live quote polling.

Run as a separate process (``averiqo worker``) so a slow import or a hung bridge never blocks
the API. All loops are independent; one failing loop is logged and retried, never fatal.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable

from redis.asyncio import Redis
from sqlalchemy import select

from averiqo.config import Settings
from averiqo.core.security.crypto import CredentialCipher
from averiqo.db.session import Database
from averiqo.logging import get_logger
from averiqo.modules.brokers import service as brokers
from averiqo.modules.brokers.models import BrokerConnection
from averiqo.modules.marketdata import ingest
from averiqo.modules.marketdata.providers.dukascopy import DukascopyClient
from averiqo.modules.marketdata.quotes import store_quotes

log = get_logger("worker")


async def _forever(
    name: str, interval: float, body: Callable[[], Awaitable[bool]], stop: asyncio.Event
) -> None:
    """Run ``body`` repeatedly; it returns True when it did work (loop again immediately)."""
    while not stop.is_set():
        did_work = False
        try:
            did_work = await body()
        except Exception as exc:  # noqa: BLE001 - keep the loop alive
            log.error("worker.loop_error", loop=name, error=f"{type(exc).__name__}: {exc}")
        if not did_work:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=interval)


async def run_worker(settings: Settings, db: Database, stop: asyncio.Event) -> None:
    keys = settings.encryption_keys()
    cipher = CredentialCipher(keys) if keys else None
    if cipher is None:
        log.warning("worker.no_encryption_keys", note="broker heartbeats and quote polling are disabled")
    redis: Redis | None = (
        Redis.from_url(settings.redis_url, decode_responses=True) if settings.redis_url else None
    )
    provider = DukascopyClient(
        base_url=settings.dukascopy_base_url,
        min_interval_seconds=settings.dukascopy_min_request_interval_seconds,
        max_retries=settings.dukascopy_max_retries,
        cache_dir=settings.dukascopy_cache_dir,
    )

    async with db.sessionmaker() as session:
        recovered = await ingest.recover_stale_jobs(session)
        if recovered:
            log.info("worker.recovered_jobs", count=recovered)

    async def ingest_once() -> bool:
        async with db.sessionmaker() as session:
            job_id = await ingest.claim_next_job(session)
        if job_id is None:
            return False
        await ingest.run_job(db.sessionmaker, job_id, provider)
        return True

    async def heartbeat_once() -> bool:
        if cipher is None:
            return False
        async with db.sessionmaker() as session:
            conns = list(
                (
                    await session.execute(
                        select(BrokerConnection).where(BrokerConnection.is_enabled.is_(True))
                    )
                ).scalars()
            )
            for conn in conns:
                await brokers.check_connection(session, cipher, conn)
                await session.commit()
        return False

    async def quotes_once() -> bool:
        if cipher is None or redis is None:
            return False
        async with db.sessionmaker() as session:
            conns = list(
                (
                    await session.execute(
                        select(BrokerConnection).where(
                            BrokerConnection.is_enabled.is_(True), BrokerConnection.status == "connected"
                        )
                    )
                ).scalars()
            )
            for conn in conns:
                try:
                    await store_quotes(redis, await brokers.poll_quotes(session, cipher, conn))
                except Exception as exc:  # noqa: BLE001
                    log.warning("worker.quote_poll_failed", connection=conn.name, error=str(exc))
        return False

    log.info("worker.started")
    try:
        await asyncio.gather(
            _forever("ingest", 2.0, ingest_once, stop),
            _forever("heartbeat", settings.broker_heartbeat_interval_seconds, heartbeat_once, stop),
            _forever("quotes", settings.quote_poll_interval_seconds, quotes_once, stop),
        )
    finally:
        await provider.aclose()
        if redis is not None:
            await redis.aclose()
        log.info("worker.stopped")
