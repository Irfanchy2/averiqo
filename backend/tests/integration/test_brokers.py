"""Broker integration with a FAKE adapter (no real broker). Account figures are SYNTHETIC."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from averiqo.config import Environment, Settings
from averiqo.core.errors import DomainError
from averiqo.modules.brokers import service as broker_service
from averiqo.modules.brokers.adapters.base import (
    AccountInfo,
    BridgeHealth,
    BrokerQuote,
    SymbolSpec,
)

from .conftest import step_up

pytestmark = pytest.mark.integration
TOKEN = "bridge-token-" + "z" * 24


class FakeAdapter:
    trade_mode = "demo"
    terminal_connected = True
    equity = 10_000.0

    def __init__(self, token: str) -> None:
        assert token == TOKEN  # the decrypted token reaches the adapter intact
        self.last_latency_ms = 3.2

    async def health(self) -> BridgeHealth:
        return BridgeHealth(status="ok", terminal_connected=FakeAdapter.terminal_connected)

    async def account(self) -> AccountInfo:
        return AccountInfo(
            login="5550001",
            server="FakeBroker-Demo",
            currency="USD",
            balance=10_000.0,
            equity=FakeAdapter.equity,
            margin=0.0,
            margin_free=FakeAdapter.equity,
            profit=0.0,
            trade_mode=FakeAdapter.trade_mode,
        )  # type: ignore[arg-type]

    async def symbols(self, names=None):  # type: ignore[no-untyped-def]
        def spec(name: str, contract: float) -> SymbolSpec:
            return SymbolSpec(
                name=name,
                digits=2,
                point=0.01,
                trade_tick_size=0.01,
                trade_tick_value=1.0,
                trade_contract_size=contract,
                volume_min=0.01,
                volume_max=50,
                volume_step=0.01,
                currency_profit="USD",
                trade_mode="full",
            )

        return [spec("XAUUSDm", 100), spec("USTECm", 1), spec("SOMETHINGm", 1)]

    async def quotes(self, symbols):  # type: ignore[no-untyped-def]
        now = datetime.now(UTC)
        return [
            BrokerQuote(symbol="XAUUSDm", bid=2650.10, ask=2650.32, time=now),
            BrokerQuote(symbol="USTECm", bid=0.0, ask=1.0, time=now),
        ]  # invalid bid: must be dropped


@pytest.fixture(autouse=True)
def fake_factory():  # type: ignore[no-untyped-def]
    FakeAdapter.trade_mode, FakeAdapter.terminal_connected, FakeAdapter.equity = "demo", True, 10_000.0
    broker_service.set_adapter_factory(lambda conn, token: FakeAdapter(token))  # type: ignore[arg-type,return-value]
    yield
    broker_service.set_adapter_factory(None)


async def _create(client, admin, totp_clock, environment: str = "demo") -> dict:  # type: ignore[no-untyped-def]
    headers = await step_up(client, admin, totp_clock)
    r = await client.post(
        "/api/v1/brokers",
        headers=headers,
        json={
            "name": f"conn-{datetime.now(UTC).timestamp()}",
            "environment": environment,
            "broker_name": "FakeBroker",
            "bridge_url": "https://10.8.0.2:8710",
            "bridge_token": TOKEN,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


async def test_connection_secret_is_encrypted_and_never_returned(client, admin, db, totp_clock) -> None:  # type: ignore[no-untyped-def]
    conn = await _create(client, admin, totp_clock)
    assert "bridge_token" not in conn and conn["token_configured"] is True
    async with db.sessionmaker() as s:
        blob = (
            await s.execute(
                text("SELECT bridge_token_encrypted FROM broker_connections WHERE id=:i"), {"i": conn["id"]}
            )
        ).scalar_one()
    assert TOKEN.encode() not in bytes(blob)
    listed = (await client.get("/api/v1/brokers", headers=admin.headers)).text
    assert TOKEN not in listed


async def test_creating_connection_needs_admin_step_up(client, trader, admin) -> None:  # type: ignore[no-untyped-def]
    body = {"name": "x1", "environment": "demo", "bridge_url": "https://10.0.0.1", "bridge_token": TOKEN}
    assert (await client.post("/api/v1/brokers", headers=trader.headers, json=body)).status_code == 403
    r = await client.post("/api/v1/brokers", headers=admin.headers, json=body)
    assert r.json()["error"]["code"] == "step_up_required"


async def test_test_sync_quotes_and_snapshot(client, admin, trader, db, totp_clock) -> None:  # type: ignore[no-untyped-def]
    conn = await _create(client, admin, totp_clock)
    r = await client.post(f"/api/v1/brokers/{conn['id']}/test", headers=trader.headers)
    assert r.json()["status"] == "connected" and r.json()["account_trade_mode"] == "demo"
    r = await client.post(f"/api/v1/brokers/{conn['id']}/sync-symbols", headers=trader.headers)
    report = r.json()
    assert report["mapped"] == {"XAUUSD": "XAUUSDm", "US100": "USTECm"}
    assert "EURUSD" in report["unmapped_instruments"]
    symbols = (await client.get(f"/api/v1/brokers/{conn['id']}/symbols", headers=trader.headers)).json()
    assert {s["broker_symbol"] for s in symbols} == {"XAUUSDm", "USTECm"}

    from averiqo.api.deps import get_cipher
    from averiqo.config import get_settings
    from averiqo.modules.brokers.models import BrokerConnection

    async with db.sessionmaker() as s:
        model = await s.get(BrokerConnection, conn["id"])
        quotes = await broker_service.poll_quotes(s, get_cipher(get_settings()), model)
    assert [(q.symbol, q.broker_symbol) for q in quotes] == [("XAUUSD", "XAUUSDm")]
    assert quotes[0].spread == pytest.approx(0.22)

    overview = (await client.get(f"/api/v1/brokers/{conn['id']}/account", headers=trader.headers)).json()
    assert overview["latest"]["equity"] == 10_000.0
    # Only one snapshot, taken now: no window has a baseline yet -> reported as unknown, not zero.
    assert all(w["change"] is None for w in overview["windows"])


async def test_pnl_windows_from_snapshots(client, admin, trader, db, totp_clock) -> None:  # type: ignore[no-untyped-def]
    conn = await _create(client, admin, totp_clock)
    async with db.sessionmaker() as s:
        await s.execute(
            text(
                "INSERT INTO account_snapshots (broker_connection_id, ts, currency, balance, equity, margin, "
                "free_margin, profit) VALUES (:c, :ts, 'USD', 10000, 10400, 0, 10400, 0)"
            ),
            {"c": conn["id"], "ts": datetime.now(UTC) - timedelta(days=40)},
        )
        await s.commit()
    FakeAdapter.equity = 10_192.0
    await client.post(f"/api/v1/brokers/{conn['id']}/test", headers=trader.headers)
    overview = (await client.get(f"/api/v1/brokers/{conn['id']}/account", headers=trader.headers)).json()
    monthly = next(w for w in overview["windows"] if w["label"] == "monthly")
    assert monthly["change"] == pytest.approx(-208.0)
    assert overview["drawdown"]["current_pct"] == pytest.approx(2.0)


async def test_environment_mismatch_blocks_connection(client, admin, trader, totp_clock) -> None:  # type: ignore[no-untyped-def]
    conn = await _create(client, admin, totp_clock, environment="demo")
    FakeAdapter.trade_mode = "real"
    r = await client.post(f"/api/v1/brokers/{conn['id']}/test", headers=trader.headers)
    assert r.json()["status"] == "error" and "ENVIRONMENT MISMATCH" in r.json()["status_detail"]
    r = await client.post(f"/api/v1/brokers/{conn['id']}/sync-symbols", headers=trader.headers)
    assert r.json()["error"]["code"] == "connection_error"
    r = await client.get(f"/api/v1/brokers/{conn['id']}/positions", headers=trader.headers)
    assert r.json()["error"]["code"] == "connection_error"


async def test_terminal_disconnected_status(client, admin, trader, totp_clock) -> None:  # type: ignore[no-untyped-def]
    conn = await _create(client, admin, totp_clock)
    FakeAdapter.terminal_connected = False
    r = await client.post(f"/api/v1/brokers/{conn['id']}/test", headers=trader.headers)
    assert r.json()["status"] == "disconnected"


def test_bridge_url_rules() -> None:
    prod = Settings(environment=Environment.PRODUCTION)
    assert broker_service.validate_bridge_url("http://10.8.0.2:8710/", prod) == "http://10.8.0.2:8710"
    with pytest.raises(DomainError):
        broker_service.validate_bridge_url("http://bridge.example.com", prod)
    with pytest.raises(DomainError):
        broker_service.validate_bridge_url("https://user:pw@bridge.example.com", prod)
    with pytest.raises(DomainError):
        broker_service.validate_bridge_url("ftp://bridge.example.com", prod)
