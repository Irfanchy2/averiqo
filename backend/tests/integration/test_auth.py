import pytest

from averiqo.config import get_settings

from .conftest import TotpClock, enable_mfa, login, make_user, step_up

pytestmark = pytest.mark.integration


async def test_login_me_and_refresh_cookie(client, db) -> None:  # type: ignore[no-untyped-def]
    from averiqo.modules.auth.models import UserRole

    user = await make_user(db, UserRole.VIEWER)
    r = await client.post("/api/v1/auth/login", json={"email": user.email.upper(), "password": user.password})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"]
    assert "averiqo_refresh=" in cookie and "HttpOnly" in cookie and "Path=/api/v1/auth" in cookie
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == user.email and "password_hash" not in me.json()


async def test_unauthenticated_requests_rejected(client) -> None:  # type: ignore[no-untyped-def]
    assert (await client.get("/api/v1/system/status")).status_code == 401
    r = await client.get("/api/v1/system/status", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "authentication_failed"


async def test_lockout_after_repeated_failures(client, db) -> None:  # type: ignore[no-untyped-def]
    from averiqo.modules.auth.models import UserRole

    user = await make_user(db, UserRole.VIEWER)
    for _ in range(get_settings().login_max_failures):
        r = await client.post(
            "/api/v1/auth/login", json={"email": user.email, "password": "Wrong-Password-1"}
        )
        assert r.status_code == 401
    r = await client.post("/api/v1/auth/login", json={"email": user.email, "password": user.password})
    assert r.status_code == 401 and r.json()["error"]["code"] == "account_locked"


async def test_unknown_user_same_error_as_bad_password(client) -> None:  # type: ignore[no-untyped-def]
    r = await client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "Whatever-123"}
    )
    assert r.status_code == 401 and r.json()["error"]["message"] == "invalid email or password"


async def test_refresh_rotation_and_reuse_detection(client, db) -> None:  # type: ignore[no-untyped-def]
    from averiqo.modules.auth.models import UserRole

    user = await login(client, await make_user(db, UserRole.TRADER))
    original = client.cookies.get("averiqo_refresh")
    r = await client.post("/api/v1/auth/refresh")
    assert r.status_code == 200
    rotated_access = r.json()["access_token"]
    assert client.cookies.get("averiqo_refresh") != original
    # Replay the old refresh token: whole session family is revoked.
    client.cookies.set("averiqo_refresh", original, path="/api/v1/auth")
    r = await client.post("/api/v1/auth/refresh")
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_revoked"
    r = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {rotated_access}"})
    assert r.status_code == 401
    assert user.token


async def test_logout_revokes_session(client, trader) -> None:  # type: ignore[no-untyped-def]
    assert (await client.post("/api/v1/auth/logout", headers=trader.headers)).status_code == 204
    assert (await client.get("/api/v1/auth/me", headers=trader.headers)).status_code == 401


async def test_mfa_login_flow(client, db, totp_clock: TotpClock) -> None:  # type: ignore[no-untyped-def]
    from averiqo.modules.auth.models import UserRole

    user = await enable_mfa(client, await login(client, await make_user(db, UserRole.TRADER)), totp_clock)
    r = await client.post("/api/v1/auth/login", json={"email": user.email, "password": user.password})
    assert r.status_code == 401 and r.json()["error"]["code"] == "mfa_required"
    r = await client.post(
        "/api/v1/auth/login", json={"email": user.email, "password": user.password, "totp_code": "000000"}
    )
    assert r.status_code == 401
    assert (await login(client, user, totp_clock.code(user.totp_secret))).token  # type: ignore[arg-type]


async def test_step_up_requires_mfa_enrollment(client, trader) -> None:  # type: ignore[no-untyped-def]
    r = await client.post("/api/v1/auth/step-up", headers=trader.headers, json={"password": trader.password})
    assert r.status_code == 400 and r.json()["error"]["code"] == "mfa_enrollment_required"


async def test_user_admin_requires_role_and_step_up(client, admin, viewer, totp_clock) -> None:  # type: ignore[no-untyped-def]
    body = {"email": "new-user-x@example.com", "password": "Brand-New-User-9", "role": "viewer"}
    assert (await client.get("/api/v1/users", headers=viewer.headers)).status_code == 403
    r = await client.post("/api/v1/users", headers=admin.headers, json=body)
    assert r.status_code == 403 and r.json()["error"]["code"] == "step_up_required"
    headers = await step_up(client, admin, totp_clock)
    r = await client.post("/api/v1/users", headers=headers, json=body)
    assert r.status_code == 201, r.text
    r = await client.post("/api/v1/users", headers=headers, json={**body, "password": "weak"})
    assert r.status_code == 422
    r = await client.patch(f"/api/v1/users/{admin.id}", headers=headers, json={"role": "viewer"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "self_demotion"


async def test_deactivated_user_loses_access(client, admin, trader, totp_clock) -> None:  # type: ignore[no-untyped-def]
    headers = await step_up(client, admin, totp_clock)
    r = await client.patch(f"/api/v1/users/{trader.id}", headers=headers, json={"is_active": False})
    assert r.status_code == 200
    assert (await client.get("/api/v1/auth/me", headers=trader.headers)).status_code == 401
    r = await client.post("/api/v1/auth/login", json={"email": trader.email, "password": trader.password})
    assert r.status_code == 401


async def test_preferences_timezone_validated(client, viewer) -> None:  # type: ignore[no-untyped-def]
    r = await client.patch("/api/v1/auth/me", headers=viewer.headers, json={"display_timezone": "Asia/Dubai"})
    assert r.status_code == 200 and r.json()["display_timezone"] == "Asia/Dubai"
    r = await client.patch("/api/v1/auth/me", headers=viewer.headers, json={"display_timezone": "Mars/Base"})
    assert r.status_code == 422


async def test_login_rate_limit(client, db, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(get_settings(), "login_rate_limit_per_minute", 2)
    for _ in range(2):
        await client.post("/api/v1/auth/login", json={"email": "rl@example.com", "password": "x"})
    r = await client.post("/api/v1/auth/login", json={"email": "rl@example.com", "password": "x"})
    assert r.status_code == 429
