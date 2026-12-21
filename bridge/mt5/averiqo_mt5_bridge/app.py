"""HTTP API of the bridge. Read-only: there is no endpoint that can place, modify or close
orders in this version. Order routing (Phase 8) will be added behind its own explicit switch."""

from __future__ import annotations

import hmac
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool

from averiqo_mt5_bridge import __version__
from averiqo_mt5_bridge.config import BridgeSettings
from averiqo_mt5_bridge.gateway import TIMEFRAMES, Gateway, TerminalUnavailable

MAX_RATES_SPAN = timedelta(days=31)


def create_app(settings: BridgeSettings, gateway: Gateway) -> FastAPI:
    app = FastAPI(title="Averiqo MT5 bridge", version=__version__, docs_url=None, redoc_url=None,
                  openapi_url=None)

    async def authorize(request: Request, authorization: str | None = Header(default=None)) -> None:
        peer = request.client.host if request.client else ""
        if settings.allowed_ips and peer not in settings.allowed_ips:
            raise HTTPException(status_code=403, detail="address not allowed")
        expected = f"Bearer {settings.bridge_token}".encode()
        if not authorization or not hmac.compare_digest(authorization.encode(), expected):
            raise HTTPException(status_code=401, detail="unauthorized")

    @app.middleware("http")
    async def no_cache(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    async def call(fn: Callable[..., Any], *args: Any) -> Any:
        try:
            return await run_in_threadpool(fn, *args)
        except TerminalUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    def parse_symbols(raw: str) -> list[str]:
        items = [s.strip() for s in raw.split(",") if s.strip()]
        if not items or len(items) > 100:
            raise HTTPException(status_code=422, detail="provide 1-100 symbols")
        return items

    def parse_range(start: datetime, end: datetime, limit: timedelta | None = None) -> tuple[datetime, datetime]:
        if start.tzinfo is None or end.tzinfo is None:
            raise HTTPException(status_code=422, detail="start/end must include a timezone")
        if end <= start or (limit and end - start > limit):
            raise HTTPException(status_code=422, detail="invalid time range")
        return start.astimezone(UTC), end.astimezone(UTC)

    deps = [Depends(authorize)]

    @app.get("/v1/health", dependencies=deps)
    async def health() -> dict[str, Any]:
        result: dict[str, Any] = await call(gateway.health)
        result["bridge_version"] = __version__
        result["read_only"] = True
        return result

    @app.get("/v1/account", dependencies=deps)
    async def account() -> dict[str, Any]:
        result: dict[str, Any] = await call(gateway.account)
        return result

    @app.get("/v1/symbols", dependencies=deps)
    async def symbols(names: str | None = None) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = await call(gateway.symbols, parse_symbols(names) if names else None)
        return result

    @app.get("/v1/quotes", dependencies=deps)
    async def quotes(symbols: str = Query(...)) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = await call(gateway.quotes, parse_symbols(symbols))
        return result

    @app.get("/v1/positions", dependencies=deps)
    async def positions() -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = await call(gateway.positions)
        return result

    @app.get("/v1/orders", dependencies=deps)
    async def orders() -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = await call(gateway.orders)
        return result

    @app.get("/v1/deals", dependencies=deps)
    async def deals(start: datetime, end: datetime) -> list[dict[str, Any]]:
        s, e = parse_range(start, end, timedelta(days=366))
        result: list[dict[str, Any]] = await call(gateway.deals, s, e)
        return result

    @app.get("/v1/rates", dependencies=deps)
    async def rates(symbol: str, timeframe: str, start: datetime, end: datetime) -> list[dict[str, Any]]:
        if timeframe not in TIMEFRAMES:
            raise HTTPException(status_code=422, detail=f"timeframe must be one of {TIMEFRAMES}")
        s, e = parse_range(start, end, MAX_RATES_SPAN)
        result: list[dict[str, Any]] = await call(gateway.rates, symbol, timeframe, s, e)
        return result

    return app
