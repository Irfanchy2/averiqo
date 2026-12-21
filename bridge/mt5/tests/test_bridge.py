"""Bridge HTTP layer tests with a FAKE gateway (the real MetaTrader5 package only runs on
Windows). Values are SYNTHETIC."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from averiqo_mt5_bridge.app import create_app
from averiqo_mt5_bridge.config import BridgeSettings
from averiqo_mt5_bridge.gateway import ServerClock, TerminalUnavailable

TOKEN = "b" * 32


class FakeGateway:
    connected = True

    def health(self) -> dict[str, Any]:
        return {"status": "ok", "terminal_connected": self.connected}

    def account(self) -> dict[str, Any]:
        if not self.connected:
            raise TerminalUnavailable("terminal not connected")
        return {"login": "1", "server": "S", "currency": "USD", "balance": 1.0, "equity": 1.0, "margin": 0.0,
                "margin_free": 1.0, "profit": 0.0, "trade_mode": "demo"}

    def symbols(self, names: list[str] | None) -> list[dict[str, Any]]:
        return [{"name": n} for n in (names or ["XAUUSD"])]

    def quotes(self, symbols: list[str]) -> list[dict[str, Any]]:
        return [{"symbol": s, "bid": 1.0, "ask": 1.1, "time": "2026-01-01T00:00:00+00:00"} for s in symbols]

    def positions(self) -> list[dict[str, Any]]:
        return []

    def orders(self) -> list[dict[str, Any]]:
        return []

    def deals(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        return [{"start": start.isoformat(), "end": end.isoformat()}]

    def rates(self, symbol: str, timeframe: str, start: datetime, end: datetime) -> list[dict[str, Any]]:
        return [{"symbol": symbol, "timeframe": timeframe}]


@pytest.fixture
def gateway() -> FakeGateway:
    return FakeGateway()


def client(gateway: FakeGateway, **overrides: Any) -> TestClient:
    settings = BridgeSettings(bridge_token=TOKEN, **overrides)
    return TestClient(create_app(settings, gateway))


AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_requires_token(gateway: FakeGateway) -> None:
    c = client(gateway)
    assert c.get("/v1/health").status_code == 401
    assert c.get("/v1/health", headers={"Authorization": "Bearer wrong"}).status_code == 401
    r = c.get("/v1/health", headers=AUTH)
    assert r.status_code == 200 and r.json()["read_only"] is True


def test_ip_allowlist(gateway: FakeGateway) -> None:
    c = client(gateway, allowed_ips=["10.8.0.1"])
    assert c.get("/v1/health", headers=AUTH).status_code == 403


def test_terminal_unavailable_maps_to_503(gateway: FakeGateway) -> None:
    gateway.connected = False
    r = client(gateway).get("/v1/account", headers=AUTH)
    assert r.status_code == 503


def test_no_write_endpoints_exist(gateway: FakeGateway) -> None:
    c = client(gateway)
    for path in ("/v1/orders", "/v1/positions", "/v1/order", "/v1/trade"):
        assert c.post(path, headers=AUTH, json={}).status_code in (404, 405)


def test_validation(gateway: FakeGateway) -> None:
    c = client(gateway)
    assert c.get("/v1/quotes", headers=AUTH, params={"symbols": ""}).status_code == 422
    assert c.get("/v1/rates", headers=AUTH, params={"symbol": "XAUUSD", "timeframe": "M2",
                                                    "start": "2026-01-01T00:00:00Z",
                                                    "end": "2026-01-02T00:00:00Z"}).status_code == 422
    assert c.get("/v1/deals", headers=AUTH, params={"start": "2026-01-01T00:00:00",
                                                    "end": "2026-01-02T00:00:00"}).status_code == 422
    r = c.get("/v1/deals", headers=AUTH, params={"start": "2026-01-01T04:00:00+04:00",
                                                 "end": "2026-01-02T00:00:00Z"})
    assert r.status_code == 200 and r.json()[0]["start"] == "2026-01-01T00:00:00+00:00"


def test_server_clock_conversion_handles_dst() -> None:
    clock = ServerClock("Europe/Athens")  # GMT+2 winter, GMT+3 summer
    winter_wall = datetime(2026, 1, 15, 12, 0, tzinfo=UTC).timestamp()  # server shows 12:00
    summer_wall = datetime(2026, 7, 15, 12, 0, tzinfo=UTC).timestamp()
    assert clock.to_utc(winter_wall) == datetime(2026, 1, 15, 10, 0, tzinfo=UTC)
    assert clock.to_utc(summer_wall) == datetime(2026, 7, 15, 9, 0, tzinfo=UTC)
    assert clock.to_server(datetime(2026, 7, 15, 9, 0, tzinfo=UTC)) == datetime(2026, 7, 15, 12, 0, tzinfo=UTC)
    assert ServerClock("UTC").to_utc(winter_wall) == datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


def test_blank_optional_settings_from_env_file_are_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    # The shipped .env.example leaves MT5_LOGIN etc. empty; that must not crash start-up.
    monkeypatch.setenv("BRIDGE_TOKEN", "t" * 32)
    for name in ("MT5_LOGIN", "MT5_PASSWORD", "MT5_SERVER", "MT5_PATH", "CLOCK_PROBE_SYMBOL"):
        monkeypatch.setenv(name, "")
    settings = BridgeSettings(_env_file=None)  # type: ignore[call-arg]
    assert settings.mt5_login is None and settings.mt5_path is None and settings.clock_probe_symbol is None
    monkeypatch.setenv("MT5_LOGIN", "12345678")
    assert BridgeSettings(_env_file=None).mt5_login == 12345678  # type: ignore[call-arg]
