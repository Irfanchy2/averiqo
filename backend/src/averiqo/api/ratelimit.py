from __future__ import annotations

from fastapi import Request

from averiqo.core.errors import RateLimitedError
from averiqo.core.security.ratelimit import InMemoryRateLimiter, RateLimiter


def get_rate_limiter(request: Request) -> RateLimiter:
    limiter: RateLimiter | None = getattr(request.app.state, "rate_limiter", None)
    if limiter is None:
        limiter = InMemoryRateLimiter()
        request.app.state.rate_limiter = limiter
    return limiter


async def enforce(request: Request, key: str, limit: int, window_seconds: int = 60) -> None:
    if not await get_rate_limiter(request).hit(key, limit, window_seconds):
        raise RateLimitedError("too many requests, slow down")
