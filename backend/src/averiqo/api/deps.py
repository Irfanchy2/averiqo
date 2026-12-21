"""Shared FastAPI dependencies: authentication, RBAC, step-up, client identity."""

from __future__ import annotations

import ipaddress
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from averiqo.config import Settings, get_settings
from averiqo.core.errors import AuthenticationError, PermissionDeniedError, StepUpRequiredError
from averiqo.core.security.crypto import CredentialCipher
from averiqo.core.security.tokens import decode_token
from averiqo.db.session import get_session
from averiqo.modules.audit.service import Actor
from averiqo.modules.auth.models import RefreshToken, User, UserRole

SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def client_ip(request: Request, settings: Settings | None = None) -> str | None:
    """Client IP, honouring X-Forwarded-For only for the configured number of trusted proxies."""
    settings = settings or get_settings()
    peer = request.client.host if request.client else None
    if settings.trusted_proxy_count > 0:
        forwarded = request.headers.get("x-forwarded-for", "")
        hops = [h.strip() for h in forwarded.split(",") if h.strip()]
        if len(hops) >= settings.trusted_proxy_count:
            candidate = hops[-settings.trusted_proxy_count]
            try:
                ipaddress.ip_address(candidate)
                return candidate
            except ValueError:
                return peer
    return peer


def get_cipher(settings: SettingsDep) -> CredentialCipher:
    keys = settings.encryption_keys()
    if not keys:
        raise PermissionDeniedError(
            "secret storage is not configured: set CREDENTIALS_ENCRYPTION_KEYS "
            "(generate one with `averiqo generate-key`)",
            code="encryption_not_configured",
        )
    return CredentialCipher(keys)


CipherDep = Annotated[CredentialCipher, Depends(get_cipher)]


@dataclass
class CurrentUser:
    user: User
    session_id: uuid.UUID | None
    ip: str | None

    @property
    def id(self) -> uuid.UUID:
        return self.user.id

    @property
    def role(self) -> UserRole:
        return self.user.role_enum

    def actor(self) -> Actor:
        return Actor(type="user", id=self.user.id, label=self.user.email, ip=self.ip)


async def get_current_user(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    authorization: Annotated[str | None, Header()] = None,
) -> CurrentUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthenticationError("missing bearer token")
    claims = decode_token(settings, authorization[7:].strip(), "access")
    user = await session.get(User, claims.subject)
    if user is None or not user.is_active:
        raise AuthenticationError("account is not active")
    if claims.session_id is not None:
        live = (
            await session.execute(
                select(RefreshToken.id)
                .where(RefreshToken.family_id == claims.session_id, RefreshToken.revoked_at.is_(None))
                .limit(1)
            )
        ).scalar_one_or_none()
        if live is None:
            raise AuthenticationError("session has been revoked")
    return CurrentUser(user=user, session_id=claims.session_id, ip=client_ip(request, settings))


CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]


def require_role(minimum: UserRole) -> Callable[[CurrentUser], Awaitable[CurrentUser]]:
    async def dependency(current: CurrentUserDep) -> CurrentUser:
        if current.role.rank < minimum.rank:
            raise PermissionDeniedError(f"requires role '{minimum.value}' or higher")
        return current

    return dependency


ViewerDep = Annotated[CurrentUser, Depends(require_role(UserRole.VIEWER))]
TraderDep = Annotated[CurrentUser, Depends(require_role(UserRole.TRADER))]
AdminDep = Annotated[CurrentUser, Depends(require_role(UserRole.ADMIN))]


async def require_step_up(
    current: CurrentUserDep,
    settings: SettingsDep,
    x_step_up_token: Annotated[str | None, Header()] = None,
) -> CurrentUser:
    """Sensitive actions need a fresh step-up token (password + TOTP re-verification)."""
    if not x_step_up_token:
        raise StepUpRequiredError("this action requires re-authentication (step-up)")
    claims = decode_token(settings, x_step_up_token, "step_up")
    if claims.subject != current.id:
        raise StepUpRequiredError("step-up token belongs to a different user")
    if settings.require_mfa_for_sensitive_actions and "otp" not in claims.amr:
        raise StepUpRequiredError("this action requires multi-factor re-authentication", code="mfa_required")
    return current


StepUpDep = Annotated[CurrentUser, Depends(require_step_up)]
