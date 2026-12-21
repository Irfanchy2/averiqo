"""TradingView webhook receiver.

TradingView cannot send custom headers, so the shared secret travels in the JSON body
(``"passphrase"``) and is compared in constant time; sender IPs can additionally be restricted to
TradingView's published webhook addresses. Alerts are stored as untrusted input and never
trigger execution.
"""

from __future__ import annotations

import hmac
import json
from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel
from sqlalchemy import select

from averiqo.api.deps import SessionDep, SettingsDep, ViewerDep, client_ip
from averiqo.api.ratelimit import enforce
from averiqo.core.errors import AuthenticationError, DomainError, PermissionDeniedError
from averiqo.core.time import utc_now
from averiqo.logging import get_logger
from averiqo.modules.webhooks.models import TradingViewAlert

log = get_logger(__name__)
router = APIRouter(prefix="/webhooks", tags=["webhooks"])
MAX_ALERT_BYTES = 16_384


class AlertOut(BaseModel):
    id: str
    received_at: str
    symbol: str | None
    action: str | None
    status: str
    payload: dict[str, Any]


def verify_passphrase(expected: str | None, provided: object) -> bool:
    if not expected or not isinstance(provided, str):
        return False
    return hmac.compare_digest(expected.encode(), provided.encode())


@router.post("/tradingview", status_code=202)
async def tradingview(request: Request, session: SessionDep, settings: SettingsDep) -> dict[str, str]:
    ip = client_ip(request, settings)
    await enforce(request, f"tv:ip:{ip}", 120)
    if not settings.tradingview_webhook_secret:
        raise PermissionDeniedError("TradingView webhooks are not enabled", code="webhook_disabled")
    if settings.tradingview_allowed_ips and ip not in settings.tradingview_allowed_ips:
        log.warning("tradingview.rejected_ip", ip=ip)
        raise PermissionDeniedError("sender not allowed")
    body = await request.body()
    if len(body) > MAX_ALERT_BYTES:
        raise DomainError("alert payload too large", code="payload_too_large")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise DomainError("alert body must be JSON", code="invalid_json") from exc
    if not isinstance(payload, dict):
        raise DomainError("alert body must be a JSON object", code="invalid_json")
    if not verify_passphrase(settings.tradingview_webhook_secret, payload.pop("passphrase", None)):
        log.warning("tradingview.bad_passphrase", ip=ip)
        raise AuthenticationError("invalid passphrase")
    symbol = payload.get("symbol") or payload.get("ticker")
    action = payload.get("action") or payload.get("side")
    session.add(
        TradingViewAlert(
            received_at=utc_now(),
            source_ip=ip,
            payload=payload,
            symbol=str(symbol)[:64] if symbol else None,
            action=str(action)[:40] if action else None,
            status="received",
        )
    )
    await session.commit()
    return {"status": "accepted", "note": "stored as untrusted evidence; alerts never execute trades"}


@router.get("/tradingview/alerts", response_model=list[AlertOut])
async def recent_alerts(
    _: ViewerDep, session: SessionDep, limit: int = Query(default=50, ge=1, le=500)
) -> list[AlertOut]:
    rows = (
        await session.execute(
            select(TradingViewAlert).order_by(TradingViewAlert.received_at.desc()).limit(limit)
        )
    ).scalars()
    return [
        AlertOut(
            id=str(r.id),
            received_at=r.received_at.isoformat(),
            symbol=r.symbol,
            action=r.action,
            status=r.status,
            payload=r.payload,
        )
        for r in rows
    ]
