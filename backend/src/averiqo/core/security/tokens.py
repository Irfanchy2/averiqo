"""JWT access / step-up tokens and opaque refresh tokens."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

import jwt

from averiqo.config import Settings
from averiqo.core.errors import AuthenticationError
from averiqo.core.time import utc_now

TokenType = Literal["access", "step_up"]
_ALGORITHM = "HS256"


@dataclass(frozen=True)
class TokenClaims:
    subject: uuid.UUID
    token_type: TokenType
    role: str
    session_id: uuid.UUID | None
    jti: str
    issued_at: datetime
    expires_at: datetime
    amr: tuple[str, ...]


def _encode(settings: Settings, claims: dict[str, Any]) -> str:
    return jwt.encode(claims, settings.jwt_secret, algorithm=_ALGORITHM)


def create_token(
    settings: Settings,
    *,
    user_id: uuid.UUID,
    role: str,
    token_type: TokenType,
    session_id: uuid.UUID | None = None,
    amr: tuple[str, ...] = ("pwd",),
    now: datetime | None = None,
) -> tuple[str, datetime]:
    now = now or utc_now()
    ttl = settings.access_token_ttl_seconds if token_type == "access" else settings.step_up_token_ttl_seconds
    expires = now + timedelta(seconds=ttl)
    claims: dict[str, Any] = {
        "iss": settings.jwt_issuer,
        "sub": str(user_id),
        "typ": token_type,
        "role": role,
        "sid": str(session_id) if session_id else None,
        "jti": secrets.token_hex(16),
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
        "amr": list(amr),
    }
    return _encode(settings, claims), expires


def decode_token(settings: Settings, token: str, expected_type: TokenType) -> TokenClaims:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[_ALGORITHM],
            issuer=settings.jwt_issuer,
            options={"require": ["exp", "iat", "sub", "typ", "iss"]},
            leeway=5,
        )
    except jwt.PyJWTError as exc:
        raise AuthenticationError("invalid or expired token") from exc
    if payload.get("typ") != expected_type:
        raise AuthenticationError("wrong token type")
    try:
        from datetime import UTC

        return TokenClaims(
            subject=uuid.UUID(payload["sub"]),
            token_type=payload["typ"],
            role=str(payload.get("role", "")),
            session_id=uuid.UUID(payload["sid"]) if payload.get("sid") else None,
            jti=str(payload.get("jti", "")),
            issued_at=datetime.fromtimestamp(payload["iat"], tz=UTC),
            expires_at=datetime.fromtimestamp(payload["exp"], tz=UTC),
            amr=tuple(payload.get("amr") or ()),
        )
    except (KeyError, ValueError) as exc:
        raise AuthenticationError("malformed token") from exc


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_opaque_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
