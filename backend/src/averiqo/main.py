"""FastAPI application factory."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.asyncio import Redis

from averiqo import __version__
from averiqo.api import stream
from averiqo.config import Settings, get_settings
from averiqo.core.errors import DomainError
from averiqo.core.security.ratelimit import InMemoryRateLimiter, RedisRateLimiter
from averiqo.db.session import get_database
from averiqo.logging import configure_logging, get_logger
from averiqo.modules.analysis.router import router as analysis_router
from averiqo.modules.audit.router import router as audit_router
from averiqo.modules.auth.router import router as auth_router
from averiqo.modules.auth.router import users_router
from averiqo.modules.brokers.router import router as brokers_router
from averiqo.modules.instruments.router import router as instruments_router
from averiqo.modules.marketdata.router import router as marketdata_router
from averiqo.modules.sessions.router import router as sessions_router
from averiqo.modules.system.router import health_router
from averiqo.modules.system.router import router as system_router
from averiqo.modules.webhooks.router import router as webhooks_router

log = get_logger(__name__)
API_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)
    if settings.is_production:
        problems = settings.validate_for_production()
        if problems:
            raise RuntimeError("refusing to start in production: " + "; ".join(problems))

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        redis: Redis | None = None
        if settings.redis_url:
            redis = Redis.from_url(settings.redis_url, decode_responses=True)
            try:
                await redis.ping()
            except Exception as exc:  # noqa: BLE001
                log.warning("redis.unavailable", error=str(exc))
                await redis.aclose()
                redis = None
        app.state.redis = redis
        app.state.rate_limiter = RedisRateLimiter(redis) if redis else InMemoryRateLimiter()
        log.info("api.started", version=__version__, environment=settings.environment.value)
        yield
        if redis is not None:
            await redis.aclose()
        await get_database().dispose()

    app = FastAPI(
        title="Averiqo API",
        version=__version__,
        lifespan=lifespan,
        docs_url=None if settings.is_production else "/api/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/api/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Step-Up-Token", "X-Request-Id"],
    )

    @app.middleware("http")
    async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > settings.max_request_body_bytes:
            return JSONResponse(
                {"error": {"code": "payload_too_large", "message": "request body too large"}}, status_code=413
            )
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        if settings.is_production:
            response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        return response

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            {"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
            status_code=exc.status_code,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [{"loc": list(e.get("loc", ())), "msg": e.get("msg")} for e in exc.errors()]
        return JSONResponse(
            {
                "error": {
                    "code": "validation_error",
                    "message": "invalid request",
                    "details": {"errors": errors},
                }
            },
            status_code=422,
        )

    for router in (
        health_router,
        auth_router,
        users_router,
        system_router,
        instruments_router,
        marketdata_router,
        analysis_router,
        brokers_router,
        sessions_router,
        audit_router,
        webhooks_router,
    ):
        app.include_router(router, prefix=API_PREFIX)
    app.include_router(stream.router)
    return app
