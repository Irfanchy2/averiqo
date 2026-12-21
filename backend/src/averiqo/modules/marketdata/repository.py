"""Persistence for candles, ticks and coverage."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime

from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from averiqo.core.timeframes import DayBoundary, Timeframe, next_open
from averiqo.modules.marketdata.models import Candle, DataCoverage, Tick
from averiqo.modules.marketdata.schemas import Bar, TickRecord

_BATCH = 4000


async def upsert_candles(
    session: AsyncSession, *, instrument_id: int, source: str, timeframe: Timeframe, bars: Sequence[Bar]
) -> int:
    written = 0
    for i in range(0, len(bars), _BATCH):
        chunk = bars[i : i + _BATCH]
        stmt = insert(Candle).values(
            [
                {
                    "instrument_id": instrument_id,
                    "source": source,
                    "timeframe": timeframe.value,
                    "ts": b.ts,
                    "open": b.open,
                    "high": b.high,
                    "low": b.low,
                    "close": b.close,
                    "tick_volume": b.volume,
                    "spread": b.spread,
                    "is_complete": b.is_complete,
                }
                for b in chunk
            ]
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["instrument_id", "source", "timeframe", "ts"],
            set_={
                "open": stmt.excluded.open,
                "high": stmt.excluded.high,
                "low": stmt.excluded.low,
                "close": stmt.excluded.close,
                "tick_volume": stmt.excluded.tick_volume,
                "spread": stmt.excluded.spread,
                "is_complete": stmt.excluded.is_complete,
                "ingested_at": func.now(),
            },
        )
        await session.execute(stmt)
        written += len(chunk)
    return written


async def insert_ticks(
    session: AsyncSession, *, instrument_id: int, source: str, ticks: Sequence[TickRecord]
) -> int:
    rows = []
    last_ts: datetime | None = None
    seq = 0
    for t in ticks:
        seq = seq + 1 if t.ts == last_ts else 0
        last_ts = t.ts
        rows.append(
            {
                "instrument_id": instrument_id,
                "source": source,
                "ts": t.ts,
                "seq": seq,
                "bid": t.bid,
                "ask": t.ask,
                "bid_volume": t.bid_volume,
                "ask_volume": t.ask_volume,
            }
        )
    for i in range(0, len(rows), _BATCH):
        await session.execute(insert(Tick).values(rows[i : i + _BATCH]).on_conflict_do_nothing())
    return len(rows)


def _row_to_bar(row: Candle) -> Bar:
    return Bar(row.ts, row.open, row.high, row.low, row.close, row.tick_volume, row.spread, row.is_complete)


async def load_bars(
    session: AsyncSession,
    *,
    instrument_id: int,
    source: str,
    timeframe: Timeframe,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int | None = None,
    newest_first: bool = False,
) -> list[Bar]:
    conds = [
        Candle.instrument_id == instrument_id,
        Candle.source == source,
        Candle.timeframe == timeframe.value,
    ]
    if start is not None:
        conds.append(Candle.ts >= start)
    if end is not None:
        conds.append(Candle.ts < end)
    stmt = select(Candle).where(and_(*conds)).order_by(Candle.ts.desc() if newest_first else Candle.ts)
    if limit is not None:
        stmt = stmt.limit(limit)
    return [_row_to_bar(r) for r in (await session.execute(stmt)).scalars()]


async def query_candles(
    session: AsyncSession,
    *,
    instrument_id: int,
    source: str,
    timeframe: Timeframe,
    boundary: DayBoundary,
    start: datetime | None,
    end: datetime | None,
    as_of: datetime | None,
    only_complete: bool,
    limit: int,
) -> list[Bar]:
    """Latest ``limit`` candles in [start, end), oldest first.

    With ``as_of``: point-in-time view for research/backtests. Only candles that had *closed* by
    ``as_of`` are returned, so a caller cannot see the future through this API.
    """
    upper = end
    if as_of is not None:
        upper = min(upper, as_of) if upper else as_of
    bars = await load_bars(
        session,
        instrument_id=instrument_id,
        source=source,
        timeframe=timeframe,
        start=start,
        end=upper,
        limit=limit + 2,
        newest_first=True,
    )
    if as_of is not None:
        bars = [b for b in bars if next_open(b.ts, timeframe, boundary) <= as_of]
    if only_complete:
        bars = [b for b in bars if b.is_complete]
    return list(reversed(bars[:limit]))


async def mark_coverage(
    session: AsyncSession,
    *,
    instrument_id: int,
    source: str,
    day: date,
    bar_count: int,
    note: str | None = None,
) -> None:
    stmt = insert(DataCoverage).values(
        instrument_id=instrument_id, source=source, day=day, bar_count=bar_count, note=note
    )
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=["instrument_id", "source", "day"],
            set_={"bar_count": stmt.excluded.bar_count, "note": stmt.excluded.note, "fetched_at": func.now()},
        )
    )


async def covered_days(
    session: AsyncSession,
    *,
    instrument_id: int,
    source: str,
    start: date | None = None,
    end: date | None = None,
) -> set[date]:
    conds = [DataCoverage.instrument_id == instrument_id, DataCoverage.source == source]
    if start is not None:
        conds.append(DataCoverage.day >= start)
    if end is not None:
        conds.append(DataCoverage.day <= end)
    return set((await session.execute(select(DataCoverage.day).where(and_(*conds)))).scalars())


async def source_summary(session: AsyncSession, instrument_id: int) -> list[dict[str, object]]:
    rows = await session.execute(
        select(
            Candle.source,
            Candle.timeframe,
            func.count(),
            func.min(Candle.ts),
            func.max(Candle.ts),
        )
        .where(Candle.instrument_id == instrument_id)
        .group_by(Candle.source, Candle.timeframe)
    )
    return [
        {"source": s, "timeframe": tf, "count": int(n), "first": first, "last": last}
        for s, tf, n, first, last in rows
    ]


async def latest_bar_times(session: AsyncSession) -> dict[tuple[int, str], datetime]:
    rows = await session.execute(
        select(Candle.instrument_id, Candle.source, func.max(Candle.ts))
        .where(Candle.timeframe == Timeframe.M1.value)
        .group_by(Candle.instrument_id, Candle.source)
    )
    return {(iid, src): ts for iid, src, ts in rows}
