"""Integration fixtures: a freshly created PostgreSQL database migrated with Alembic, the real
FastAPI app over ASGI, and Redis (db 15) when available."""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import httpx
import pyotp
import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from redis.asyncio import Redis
from sqlalchemy.engine import make_url

import averiqo.core.security.totp as totp_module
from averiqo.config import get_settings
from averiqo.core.security.ratelimit import InMemoryRateLimiter
from averiqo.db.session import Database, set_database
from averiqo.main import create_app
from averiqo.modules.audit.service import Actor
from averiqo.modules.auth.models import UserRole
from averiqo.modules.auth.service import create_user
from averiqo.modules.instruments.registry import seed_instruments

pytestmark = pytest.mark.integration
BACKEND_ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "Integration-Test-Pw-1"


def _asyncpg_dsn(url: str, database: str) -> str:
    u = make_url(url).set(drivername="postgresql", database=database)
    return u.render_as_string(hide_password=False)


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ["DATABASE_URL"]
    name = make_url(url).database
    assert name and "test" in name, "integration tests only run against a database whose name contains 'test'"

    async def recreate() -> None:
        conn = await asyncpg.connect(_asyncpg_dsn(url, "postgres"), timeout=5)
        try:
            await conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            await conn.execute(f'CREATE DATABASE "{name}"')
        finally:
            await conn.close()

    try:
        asyncio.run(recreate())
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"PostgreSQL not available for integration tests: {exc}")
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.attributes["database_url"] = url
    command.upgrade(cfg, "head")
    return url


@pytest_asyncio.fixture(scope="session")
async def db(database_url: str) -> AsyncIterator[Database]:
    database = Database(get_settings())
    set_database(database)
    async with database.sessionmaker() as session:
        await seed_instruments(session)
        await session.commit()
    yield database
    await database.dispose()


@pytest_asyncio.fixture(scope="session")
async def redis() -> AsyncIterator[Redis | None]:
    client = Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    try:
        await client.ping()
        await client.flushdb()
    except Exception:  # noqa: BLE001 - Redis is optional for most tests
        await client.aclose()
        yield None
        return
    yield client
    await client.flushdb()
    await client.aclose()


@pytest_asyncio.fixture(scope="session")
async def app(db: Database, redis: Redis | None):  # type: ignore[no-untyped-def]
    application = create_app(get_settings())
    application.state.redis = redis
    application.state.rate_limiter = InMemoryRateLimiter()
    return application


@pytest_asyncio.fixture
async def client(app) -> AsyncIterator[httpx.AsyncClient]:  # type: ignore[no-untyped-def]
    transport = httpx.ASGITransport(app=app, client=("203.0.113.10", 50000))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


@pytest_asyncio.fixture
async def session(db: Database):  # type: ignore[no-untyped-def]
    async with db.sessionmaker() as s:
        yield s


class TotpClock:
    """Deterministic clock for TOTP so every generated code falls in a new time-step."""

    def __init__(self) -> None:
        self.t = datetime.now(UTC)

    def now(self) -> datetime:
        return self.t

    def code(self, secret: str) -> str:
        self.t += timedelta(seconds=30)
        return pyotp.TOTP(secret).at(self.t)


@pytest.fixture
def totp_clock(monkeypatch: pytest.MonkeyPatch) -> TotpClock:
    clock = TotpClock()
    monkeypatch.setattr(totp_module, "utc_now", clock.now)
    return clock


@dataclass
class TestUser:
    id: uuid.UUID
    email: str
    password: str
    role: UserRole
    token: str = ""
    totp_secret: str | None = None

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}


async def make_user(db: Database, role: UserRole) -> TestUser:
    email = f"{role.value}-{uuid.uuid4().hex[:10]}@example.com"
    async with db.sessionmaker() as s:
        user = await create_user(s, email=email, password=PASSWORD, role=role, actor=Actor.system("tests"))
        await s.commit()
        return TestUser(user.id, email, PASSWORD, role)


async def login(client: httpx.AsyncClient, user: TestUser, code: str | None = None) -> TestUser:
    body: dict[str, str] = {"email": user.email, "password": user.password}
    if code:
        body["totp_code"] = code
    r = await client.post("/api/v1/auth/login", json=body)
    assert r.status_code == 200, r.text
    user.token = r.json()["access_token"]
    return user


async def enable_mfa(client: httpx.AsyncClient, user: TestUser, clock: TotpClock) -> TestUser:
    r = await client.post("/api/v1/auth/mfa/enroll/start", headers=user.headers)
    assert r.status_code == 200, r.text
    secret = r.json()["secret"]
    r = await client.post(
        "/api/v1/auth/mfa/enroll/confirm", headers=user.headers, json={"totp_code": clock.code(secret)}
    )
    assert r.status_code == 204, r.text
    user.totp_secret = secret
    return user


async def step_up(client: httpx.AsyncClient, user: TestUser, clock: TotpClock) -> dict[str, str]:
    body = {"password": user.password}
    if user.totp_secret:
        body["totp_code"] = clock.code(user.totp_secret)
    r = await client.post("/api/v1/auth/step-up", headers=user.headers, json=body)
    assert r.status_code == 200, r.text
    return {**user.headers, "X-Step-Up-Token": r.json()["step_up_token"]}


@pytest_asyncio.fixture
async def admin(db: Database, client: httpx.AsyncClient, totp_clock: TotpClock) -> TestUser:
    user = await login(client, await make_user(db, UserRole.ADMIN))
    return await enable_mfa(client, user, totp_clock)


@pytest_asyncio.fixture
async def trader(db: Database, client: httpx.AsyncClient) -> TestUser:
    return await login(client, await make_user(db, UserRole.TRADER))


@pytest_asyncio.fixture
async def viewer(db: Database, client: httpx.AsyncClient) -> TestUser:
    return await login(client, await make_user(db, UserRole.VIEWER))
