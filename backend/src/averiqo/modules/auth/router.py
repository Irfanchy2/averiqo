from __future__ import annotations

import uuid

from fastapi import APIRouter, Cookie, Request, Response
from sqlalchemy import select

from averiqo.api.deps import (
    AdminDep,
    CurrentUserDep,
    SessionDep,
    SettingsDep,
    StepUpDep,
    client_ip,
    get_cipher,
)
from averiqo.api.ratelimit import enforce
from averiqo.config import Settings
from averiqo.core.errors import AuthenticationError, DomainError
from averiqo.core.security.crypto import CredentialCipher
from averiqo.modules.audit import service as audit
from averiqo.modules.auth import service
from averiqo.modules.auth.models import User
from averiqo.modules.auth.schemas import (
    LoginRequest,
    MfaCode,
    MfaEnrollStart,
    PasswordChange,
    PreferencesUpdate,
    StepUpRequest,
    StepUpResponse,
    TokenResponse,
    UserCreate,
    UserOut,
    UserUpdate,
)

router = APIRouter(prefix="/auth", tags=["auth"])
users_router = APIRouter(prefix="/users", tags=["users"])

REFRESH_COOKIE = "averiqo_refresh"
REFRESH_COOKIE_PATH = "/api/v1/auth"


def _optional_cipher(settings: Settings) -> CredentialCipher | None:
    try:
        return get_cipher(settings)
    except (DomainError, ValueError):
        return None


def _set_refresh_cookie(response: Response, settings: Settings, issued: service.IssuedSession) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        issued.refresh_token,
        max_age=settings.refresh_token_ttl_seconds,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite=settings.refresh_cookie_samesite,  # type: ignore[arg-type]
        path=REFRESH_COOKIE_PATH,
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest, request: Request, response: Response, session: SessionDep, settings: SettingsDep
) -> TokenResponse:
    ip = client_ip(request, settings)
    await enforce(request, f"login:ip:{ip}", settings.login_rate_limit_per_minute)
    await enforce(request, f"login:email:{body.email.lower()}", settings.login_rate_limit_per_minute)
    issued = await service.login(
        session,
        settings,
        _optional_cipher(settings),
        email=body.email,
        password=body.password,
        totp_code=body.totp_code,
        ip=ip,
        user_agent=request.headers.get("user-agent"),
    )
    _set_refresh_cookie(response, settings, issued)
    return TokenResponse(access_token=issued.access_token, expires_at=issued.access_expires_at)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    averiqo_refresh: str | None = Cookie(default=None),
) -> TokenResponse:
    if not averiqo_refresh:
        raise AuthenticationError("no refresh session")
    ip = client_ip(request, settings)
    await enforce(request, f"refresh:ip:{ip}", 60)
    issued = await service.refresh(
        session, settings, token=averiqo_refresh, ip=ip, user_agent=request.headers.get("user-agent")
    )
    _set_refresh_cookie(response, settings, issued)
    return TokenResponse(access_token=issued.access_token, expires_at=issued.access_expires_at)


@router.post("/logout", status_code=204)
async def logout(current: CurrentUserDep, response: Response, session: SessionDep) -> None:
    if current.session_id:
        await service.revoke_family(session, current.session_id, reason="logout")
    await audit.record(
        session,
        actor=current.actor(),
        action="auth.logout",
        entity_type="session",
        entity_id=current.session_id,
    )
    await session.commit()
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)


@router.get("/me", response_model=UserOut)
async def me(current: CurrentUserDep) -> User:
    return current.user


@router.patch("/me", response_model=UserOut)
async def update_me(body: PreferencesUpdate, current: CurrentUserDep, session: SessionDep) -> User:
    user = current.user
    if body.full_name is not None:
        user.full_name = body.full_name
    if body.display_timezone is not None:
        user.display_timezone = body.display_timezone
    await session.commit()
    return user


@router.post("/step-up", response_model=StepUpResponse)
async def step_up(
    body: StepUpRequest, request: Request, current: CurrentUserDep, session: SessionDep, settings: SettingsDep
) -> StepUpResponse:
    await enforce(request, f"stepup:user:{current.id}", 10)
    token, expires, amr = await service.step_up(
        session,
        settings,
        _optional_cipher(settings),
        current.user,
        password=body.password,
        totp_code=body.totp_code,
        ip=current.ip,
    )
    return StepUpResponse(step_up_token=token, expires_at=expires, factors=list(amr))


@router.post("/mfa/enroll/start", response_model=MfaEnrollStart)
async def mfa_enroll_start(
    current: CurrentUserDep, session: SessionDep, settings: SettingsDep
) -> MfaEnrollStart:
    secret, uri = await service.mfa_enroll_start(session, get_cipher(settings), current.user)
    return MfaEnrollStart(secret=secret, provisioning_uri=uri)


@router.post("/mfa/enroll/confirm", status_code=204)
async def mfa_enroll_confirm(
    body: MfaCode, request: Request, current: CurrentUserDep, session: SessionDep, settings: SettingsDep
) -> None:
    await enforce(request, f"mfa:user:{current.id}", 10)
    await service.mfa_enroll_confirm(session, get_cipher(settings), current.user, body.totp_code, current.ip)


@router.post("/mfa/disable", status_code=204)
async def mfa_disable(current: StepUpDep, session: SessionDep) -> None:
    await service.mfa_disable(session, current.user, current.actor())


@router.post("/password", status_code=204)
async def change_password(body: PasswordChange, current: CurrentUserDep, session: SessionDep) -> None:
    await service.change_password(
        session,
        current.user,
        current=body.current_password,
        new=body.new_password,
        keep_session=current.session_id,
        actor=current.actor(),
    )


@users_router.get("", response_model=list[UserOut])
async def list_users(_: AdminDep, session: SessionDep) -> list[User]:
    return list((await session.execute(select(User).order_by(User.created_at))).scalars())


@users_router.post("", response_model=UserOut, status_code=201)
async def create_user(
    body: UserCreate, admin: AdminDep, _: StepUpDep, session: SessionDep, settings: SettingsDep
) -> User:
    user = await service.create_user(
        session,
        email=body.email,
        password=body.password,
        role=body.role,
        full_name=body.full_name,
        display_timezone=settings.default_display_timezone,
        actor=admin.actor(),
    )
    await session.commit()
    return user


@users_router.patch("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: uuid.UUID, body: UserUpdate, admin: AdminDep, _: StepUpDep, session: SessionDep
) -> User:
    return await service.update_user(
        session,
        user_id,
        full_name=body.full_name,
        role=body.role,
        is_active=body.is_active,
        actor=admin.actor(),
    )
