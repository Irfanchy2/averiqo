"""HTTP client for the Averiqo MT5 bridge (``bridge/mt5``), which runs on Windows next to the
MetaTrader 5 terminal. The bridge normalises all broker server times to UTC."""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

import httpx
from pydantic import TypeAdapter, ValidationError

from averiqo.core.errors import UpstreamError
from averiqo.modules.brokers.adapters.base import (
    AccountInfo,
    BridgeHealth,
    BrokerQuote,
    Deal,
    PendingOrder,
    Position,
    RateBar,
    SymbolSpec,
)


class Mt5BridgeClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {token}", "User-Agent": "averiqo-backend/0.1"},
            timeout=httpx.Timeout(timeout_seconds),
            transport=transport,
        )
        self.last_latency_ms: float | None = None

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> Mt5BridgeClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def _get(self, path: str, model: Any, params: dict[str, Any] | None = None) -> Any:
        started = time.perf_counter()
        try:
            response = await self._client.get(path, params=params)
        except httpx.TimeoutException as exc:
            raise UpstreamError("MT5 bridge timed out", code="bridge_timeout") from exc
        except httpx.TransportError as exc:
            raise UpstreamError(
                f"MT5 bridge unreachable: {type(exc).__name__}", code="bridge_unreachable"
            ) from exc
        self.last_latency_ms = round((time.perf_counter() - started) * 1000, 2)
        if response.status_code == 401:
            raise UpstreamError("MT5 bridge rejected the API token", code="bridge_unauthorized")
        if response.status_code == 503:
            raise UpstreamError(
                f"MT5 terminal unavailable: {response.text[:200]}", code="terminal_unavailable"
            )
        if response.status_code >= 400:
            raise UpstreamError(
                f"MT5 bridge error {response.status_code}: {response.text[:200]}", code="bridge_error"
            )
        try:
            return TypeAdapter(model).validate_python(response.json())
        except (ValidationError, ValueError) as exc:
            raise UpstreamError(
                "MT5 bridge returned an unexpected payload", code="bridge_bad_payload"
            ) from exc

    async def health(self) -> BridgeHealth:
        result: BridgeHealth = await self._get("/v1/health", BridgeHealth)
        return result

    async def account(self) -> AccountInfo:
        result: AccountInfo = await self._get("/v1/account", AccountInfo)
        return result

    async def symbols(self, names: list[str] | None = None) -> list[SymbolSpec]:
        params = {"names": ",".join(names)} if names else None
        result: list[SymbolSpec] = await self._get("/v1/symbols", list[SymbolSpec], params)
        return result

    async def quotes(self, symbols: list[str]) -> list[BrokerQuote]:
        if not symbols:
            return []
        result: list[BrokerQuote] = await self._get(
            "/v1/quotes", list[BrokerQuote], {"symbols": ",".join(symbols)}
        )
        return result

    async def positions(self) -> list[Position]:
        result: list[Position] = await self._get("/v1/positions", list[Position])
        return result

    async def orders(self) -> list[PendingOrder]:
        result: list[PendingOrder] = await self._get("/v1/orders", list[PendingOrder])
        return result

    async def deals(self, start: datetime, end: datetime) -> list[Deal]:
        result: list[Deal] = await self._get(
            "/v1/deals", list[Deal], {"start": start.isoformat(), "end": end.isoformat()}
        )
        return result

    async def rates(self, symbol: str, timeframe: str, start: datetime, end: datetime) -> list[RateBar]:
        result: list[RateBar] = await self._get(
            "/v1/rates",
            list[RateBar],
            {"symbol": symbol, "timeframe": timeframe, "start": start.isoformat(), "end": end.isoformat()},
        )
        return result
