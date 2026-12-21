"""Latest-quote cache in Redis (written by the worker's broker poller, read by API/WebSocket)."""

from __future__ import annotations

import json

from redis.asyncio import Redis

from averiqo.modules.marketdata.schemas import Quote

QUOTES_KEY = "averiqo:quotes:latest"


async def store_quotes(redis: Redis, quotes: list[Quote]) -> None:
    if not quotes:
        return
    await redis.hset(QUOTES_KEY, mapping={f"{q.source}|{q.symbol}": q.model_dump_json() for q in quotes})


async def read_quotes(redis: Redis | None) -> list[Quote]:
    if redis is None:
        return []
    raw = await redis.hgetall(QUOTES_KEY)
    out: list[Quote] = []
    for value in raw.values():
        try:
            out.append(Quote.model_validate(json.loads(value)))
        except (ValueError, TypeError):
            continue
    return sorted(out, key=lambda q: (q.symbol, q.source))
