"""WebSocket stream: system status + latest quotes.

The client authenticates with its first message ``{"type": "auth", "token": "<access token>"}``
(tokens are kept out of URLs so they never appear in proxy logs). The server then pushes
``status`` snapshots every few seconds and ``quotes`` whenever the cache changes.
"""

from __future__ import annotations

import asyncio
import contextlib
import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from averiqo.config import get_settings
from averiqo.core.errors import AuthenticationError
from averiqo.core.security.tokens import decode_token
from averiqo.core.time import utc_now
from averiqo.db.session import get_database
from averiqo.modules.auth.models import User
from averiqo.modules.marketdata.quotes import read_quotes
from averiqo.modules.system.service import get_state

router = APIRouter()

STATUS_INTERVAL = 5.0
QUOTE_INTERVAL = 1.0


@router.websocket("/ws/stream")
async def stream(ws: WebSocket) -> None:
    settings = get_settings()
    # Browsers always send Origin on WebSocket handshakes. Authentication is by bearer token in
    # the first message (never cookies), so cross-site hijacking is not possible anyway; the origin
    # allowlist is defence in depth. Non-browser clients without an Origin header are allowed.
    origin = ws.headers.get("origin")
    if origin is not None and origin not in settings.cors_origins:
        await ws.close(code=4403)
        return
    await ws.accept()
    try:
        first = await asyncio.wait_for(ws.receive_text(), timeout=10)
        message = json.loads(first)
        claims = decode_token(settings, str(message.get("token", "")), "access")
        async with get_database().sessionmaker() as session:
            user = await session.get(User, claims.subject)
            if user is None or not user.is_active:
                raise AuthenticationError("inactive")
    except (TimeoutError, json.JSONDecodeError, AuthenticationError, AttributeError):
        await ws.send_json({"type": "error", "code": "unauthorized"})
        await ws.close(code=4401)
        return

    redis = getattr(ws.app.state, "redis", None)
    last_quotes = ""
    last_status_at = 0.0
    loop = asyncio.get_running_loop()
    try:
        await ws.send_json({"type": "hello", "server_time": utc_now().isoformat()})
        while True:
            if claims.expires_at <= utc_now():
                await ws.send_json({"type": "error", "code": "token_expired"})
                await ws.close(code=4401)
                return
            if loop.time() - last_status_at >= STATUS_INTERVAL:
                async with get_database().sessionmaker() as session:
                    state = await get_state(session)
                    await ws.send_json(
                        {
                            "type": "status",
                            "server_time": utc_now().isoformat(),
                            "operating_mode": state.operating_mode,
                            "trading_halted": state.trading_halted,
                            "halt_reason": state.halt_reason,
                            "redis": redis is not None,
                        }
                    )
                last_status_at = loop.time()
            quotes = await read_quotes(redis)
            payload = json.dumps([q.model_dump(mode="json") for q in quotes])
            if payload != last_quotes:
                await ws.send_text(json.dumps({"type": "quotes", "quotes": json.loads(payload)}))
                last_quotes = payload
            with contextlib.suppress(TimeoutError):
                incoming = await asyncio.wait_for(ws.receive_text(), timeout=QUOTE_INTERVAL)
                if incoming == "ping":
                    await ws.send_text('{"type":"pong"}')
    except WebSocketDisconnect:
        return
