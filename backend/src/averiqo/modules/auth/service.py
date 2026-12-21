"""Authentication: login with lockout, refresh-token rotation with reuse detection, TOTP MFA,
step-up re-authentication and user administration."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from averiqo.config import Settings
from averiqo.core.errors import AuthenticationError, ConflictError, DomainError, NotFoundError
from averiqo.core.security import totp
from averiqo.core.security.crypto import CredentialCipher
from averiqo.core.security.passwords import (
    hash_password,
    needs_rehash,
    password_policy_problems,
    verify_password,
)
from averiqo.core.security.tokens import create_token, hash_opaque_token, new_refresh_token
from averiqo.core.time import utc_now
from averiqo.modules.audit import service as audit
from averiqo.modules.audit.service import Actor
from averiqo.modules.auth.models import RefreshToken, User, UserRole


class MfaRequiredError(AuthenticationError):
    code = "mfa_required"


@dataclass(frozen=True)
class IssuedSession:
    user: User
    access_token: str
    access_expires_at: datetime
    refresh_token: str
    refresh_expires_at: datetime
    session_id: uuid.UUID


def normalise_email(email: str) -> str:
    return email.strip().lower()


def _mfa_context(user_id: uuid.UUID) -> str:
    return f"user:{user_id}:totp"


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    return (
        await session.execute(select(User).where(User.email == normalise_email(email)))
    ).scalar_one_or_none()


async def create_user(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    role: UserRole,
    full_name: str = "",
    display_timezone: str = "UTC",
    actor: Actor,
) -> User:
    email = normalise_email(email)
    problems = password_policy_problems(password, email)
    if problems:
        raise DomainError("password policy: " + "; ".join(problems), code="weak_password")
    if await get_user_by_email(session, email):
        raise ConflictError("a user with this email already exists")
    user = User(
        email=email,
        full_name=full_name,
        password_hash=hash_password(password),
        role=role.value,
        display_timezone=display_timezone,
        password_changed_at=utc_now(),
    )
    session.add(user)
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="user.created",
        entity_type="user",
        entity_id=user.id,
        details={"email": email, "role": role.value},
    )
    return user


async def _issue(
    session: AsyncSession,
    settings: Settings,
    user: User,
    *,
    family_id: uuid.UUID,
    amr: tuple[str, ...],
    ip: str | None,
    user_agent: str | None,
) -> IssuedSession:
    now = utc_now()
    refresh = new_refresh_token()
    refresh_row = RefreshToken(
        user_id=user.id,
        family_id=family_id,
        token_hash=hash_opaque_token(refresh),
        issued_at=now,
        expires_at=now + timedelta(seconds=settings.refresh_token_ttl_seconds),
        ip=ip,
        user_agent=(user_agent or "")[:400] or None,
    )
    session.add(refresh_row)
    await session.flush()
    access, access_exp = create_token(
        settings, user_id=user.id, role=user.role, token_type="access", session_id=family_id, amr=amr, now=now
    )
    return IssuedSession(user, access, access_exp, refresh, refresh_row.expires_at, family_id)


async def login(
    session: AsyncSession,
    settings: Settings,
    cipher: CredentialCipher | None,
    *,
    email: str,
    password: str,
    totp_code: str | None,
    ip: str | None,
    user_agent: str | None,
) -> IssuedSession:
    now = utc_now()
    user = await get_user_by_email(session, email)
    actor = Actor(type="external", label=normalise_email(email), ip=ip)

    if user is not None and user.locked_until and user.locked_until > now:
        await audit.record(
            session,
            actor=actor,
            action="auth.login",
            outcome="denied",
            entity_type="user",
            entity_id=user.id,
            details={"reason": "locked"},
        )
        await session.commit()
        raise AuthenticationError("account temporarily locked after repeated failures", code="account_locked")

    password_ok = verify_password(user.password_hash if user else None, password)
    if user is None or not password_ok or not user.is_active:
        if user is not None:
            user.failed_login_count += 1
            if user.failed_login_count >= settings.login_max_failures:
                user.locked_until = now + timedelta(seconds=settings.login_lockout_seconds)
                user.failed_login_count = 0
            await audit.record(
                session,
                actor=actor,
                action="auth.login",
                outcome="denied",
                entity_type="user",
                entity_id=user.id,
                details={"reason": "bad_credentials" if user.is_active else "inactive"},
            )
            await session.commit()
        raise AuthenticationError("invalid email or password")

    amr: tuple[str, ...] = ("pwd",)
    if user.mfa_enabled:
        if not totp_code:
            raise MfaRequiredError("enter the code from your authenticator app")
        if cipher is None or user.mfa_secret_encrypted is None:
            raise AuthenticationError("MFA is enabled but secret storage is unavailable")
        secret = cipher.decrypt(user.mfa_secret_encrypted, _mfa_context(user.id))
        step = totp.verify_code(secret, totp_code, user.mfa_last_used_step)
        if step is None:
            user.failed_login_count += 1
            if user.failed_login_count >= settings.login_max_failures:
                user.locked_until = now + timedelta(seconds=settings.login_lockout_seconds)
                user.failed_login_count = 0
            await audit.record(
                session,
                actor=actor,
                action="auth.login",
                outcome="denied",
                entity_type="user",
                entity_id=user.id,
                details={"reason": "bad_totp"},
            )
            await session.commit()
            raise AuthenticationError("invalid authentication code", code="invalid_totp")
        user.mfa_last_used_step = step
        amr = ("pwd", "otp")

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    issued = await _issue(
        session, settings, user, family_id=uuid.uuid4(), amr=amr, ip=ip, user_agent=user_agent
    )
    await audit.record(
        session,
        actor=Actor(type="user", id=user.id, label=user.email, ip=ip),
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        details={"factors": list(amr), "session_id": str(issued.session_id)},
    )
    await session.commit()
    return issued


async def refresh(
    session: AsyncSession, settings: Settings, *, token: str, ip: str | None, user_agent: str | None
) -> IssuedSession:
    now = utc_now()
    row = (
        await session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == hash_opaque_token(token)).with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        raise AuthenticationError("invalid refresh token")
    user = await session.get(User, row.user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("account is not active")
    if row.revoked_at is not None:
        # A rotated/revoked token was presented again: treat the session as stolen.
        await revoke_family(session, row.family_id, reason="reuse_detected")
        await audit.record(
            session,
            actor=Actor(type="user", id=user.id, label=user.email, ip=ip),
            action="auth.refresh_reuse_detected",
            outcome="denied",
            entity_type="session",
            entity_id=row.family_id,
        )
        await session.commit()
        raise AuthenticationError("refresh token reuse detected; session revoked", code="session_revoked")
    if row.expires_at <= now:
        raise AuthenticationError("refresh token expired")
    amr: tuple[str, ...] = ("pwd", "otp") if user.mfa_enabled else ("pwd",)
    issued = await _issue(
        session, settings, user, family_id=row.family_id, amr=amr, ip=ip, user_agent=user_agent
    )
    row.revoked_at = now
    row.revoked_reason = "rotated"
    row.replaced_by_id = (
        await session.execute(
            select(RefreshToken.id).where(RefreshToken.token_hash == hash_opaque_token(issued.refresh_token))
        )
    ).scalar_one()
    await session.commit()
    return issued


async def revoke_family(session: AsyncSession, family_id: uuid.UUID, *, reason: str) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utc_now(), revoked_reason=reason)
    )


async def revoke_all_for_user(
    session: AsyncSession, user_id: uuid.UUID, *, reason: str, except_family: uuid.UUID | None = None
) -> None:
    stmt = update(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
    if except_family is not None:
        stmt = stmt.where(RefreshToken.family_id != except_family)
    await session.execute(stmt.values(revoked_at=utc_now(), revoked_reason=reason))


async def step_up(
    session: AsyncSession,
    settings: Settings,
    cipher: CredentialCipher | None,
    user: User,
    *,
    password: str,
    totp_code: str | None,
    ip: str | None,
) -> tuple[str, datetime, tuple[str, ...]]:
    actor = Actor(type="user", id=user.id, label=user.email, ip=ip)
    if not verify_password(user.password_hash, password):
        await audit.record(
            session, actor=actor, action="auth.step_up", outcome="denied", details={"reason": "bad_password"}
        )
        await session.commit()
        raise AuthenticationError("password is incorrect")
    amr: tuple[str, ...] = ("pwd",)
    if user.mfa_enabled:
        if not totp_code:
            raise MfaRequiredError("authentication code required")
        if cipher is None or user.mfa_secret_encrypted is None:
            raise AuthenticationError("secret storage unavailable")
        secret = cipher.decrypt(user.mfa_secret_encrypted, _mfa_context(user.id))
        step = totp.verify_code(secret, totp_code, user.mfa_last_used_step)
        if step is None:
            await audit.record(
                session, actor=actor, action="auth.step_up", outcome="denied", details={"reason": "bad_totp"}
            )
            await session.commit()
            raise AuthenticationError("invalid authentication code", code="invalid_totp")
        user.mfa_last_used_step = step
        amr = ("pwd", "otp")
    elif settings.require_mfa_for_sensitive_actions:
        raise DomainError(
            "multi-factor authentication must be enabled before performing sensitive actions",
            code="mfa_enrollment_required",
        )
    token, expires = create_token(settings, user_id=user.id, role=user.role, token_type="step_up", amr=amr)
    await audit.record(session, actor=actor, action="auth.step_up", details={"factors": list(amr)})
    await session.commit()
    return token, expires, amr


async def mfa_enroll_start(session: AsyncSession, cipher: CredentialCipher, user: User) -> tuple[str, str]:
    if user.mfa_enabled:
        raise ConflictError("MFA is already enabled")
    secret = totp.generate_secret()
    user.mfa_pending_secret_encrypted = cipher.encrypt(secret, _mfa_context(user.id) + ":pending")
    await session.commit()
    return secret, totp.provisioning_uri(secret, user.email)


async def mfa_enroll_confirm(
    session: AsyncSession, cipher: CredentialCipher, user: User, code: str, ip: str | None
) -> None:
    if user.mfa_pending_secret_encrypted is None:
        raise DomainError("no MFA enrollment in progress", code="mfa_not_pending")
    secret = cipher.decrypt(user.mfa_pending_secret_encrypted, _mfa_context(user.id) + ":pending")
    step = totp.verify_code(secret, code, None)
    if step is None:
        raise AuthenticationError("invalid authentication code", code="invalid_totp")
    user.mfa_secret_encrypted = cipher.encrypt(secret, _mfa_context(user.id))
    user.mfa_pending_secret_encrypted = None
    user.mfa_enabled = True
    user.mfa_last_used_step = step
    await audit.record(
        session,
        actor=Actor(type="user", id=user.id, label=user.email, ip=ip),
        action="auth.mfa_enabled",
        entity_type="user",
        entity_id=user.id,
    )
    await session.commit()


async def mfa_disable(session: AsyncSession, user: User, actor: Actor) -> None:
    user.mfa_enabled = False
    user.mfa_secret_encrypted = None
    user.mfa_pending_secret_encrypted = None
    user.mfa_last_used_step = None
    await audit.record(
        session, actor=actor, action="auth.mfa_disabled", entity_type="user", entity_id=user.id
    )
    await session.commit()


async def change_password(
    session: AsyncSession, user: User, *, current: str, new: str, keep_session: uuid.UUID | None, actor: Actor
) -> None:
    if not verify_password(user.password_hash, current):
        raise AuthenticationError("current password is incorrect")
    problems = password_policy_problems(new, user.email)
    if problems:
        raise DomainError("password policy: " + "; ".join(problems), code="weak_password")
    user.password_hash = hash_password(new)
    user.password_changed_at = utc_now()
    await revoke_all_for_user(session, user.id, reason="password_changed", except_family=keep_session)
    await audit.record(
        session, actor=actor, action="auth.password_changed", entity_type="user", entity_id=user.id
    )
    await session.commit()


async def update_user(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    full_name: str | None,
    role: UserRole | None,
    is_active: bool | None,
    actor: Actor,
) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundError("user not found")
    changes: dict[str, object] = {}
    if full_name is not None and full_name != user.full_name:
        changes["full_name"] = full_name
        user.full_name = full_name
    if role is not None and role.value != user.role:
        if user.id == actor.id and role != UserRole.ADMIN:
            raise DomainError("you cannot demote yourself", code="self_demotion")
        changes["role"] = {"from": user.role, "to": role.value}
        user.role = role.value
    if is_active is not None and is_active != user.is_active:
        if user.id == actor.id and not is_active:
            raise DomainError("you cannot deactivate yourself", code="self_deactivation")
        changes["is_active"] = is_active
        user.is_active = is_active
        if not is_active:
            await revoke_all_for_user(session, user.id, reason="deactivated")
    if changes:
        await audit.record(
            session,
            actor=actor,
            action="user.updated",
            entity_type="user",
            entity_id=user.id,
            details=changes,
        )
    await session.commit()
    return user


async def count_admins(session: AsyncSession) -> int:
    return int(
        (
            await session.execute(
                select(func.count()).select_from(User).where(User.role == "admin", User.is_active.is_(True))
            )
        ).scalar_one()
    )
