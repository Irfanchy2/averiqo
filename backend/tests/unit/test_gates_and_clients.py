"""Safety gates and broker bridge client (HTTP faked with httpx.MockTransport; payloads are
SYNTHETIC examples of the bridge contract, not account data)."""

from datetime import UTC, datetime

import httpx
import pytest

from averiqo.config import Settings
from averiqo.core.errors import UpstreamError
from averiqo.modules.brokers.adapters.mt5_bridge import Mt5BridgeClient
from averiqo.modules.brokers.service import match_symbols
from averiqo.modules.instruments.models import Instrument
from averiqo.modules.system.capabilities import IMPLEMENTED_COMPONENTS, Component
from averiqo.modules.system.service import OperatingMode, evaluate_gates


def test_only_analysis_mode_available_in_phase_1() -> None:
    settings = Settings(allow_live_trading=True)
    assert evaluate_gates(OperatingMode.ANALYSIS, settings=settings, halted=False).allowed
    for mode in (OperatingMode.PAPER, OperatingMode.DEMO_AUTONOMOUS, OperatingMode.LIVE_AUTONOMOUS):
        result = evaluate_gates(mode, settings=settings, halted=False)
        assert not result.allowed
        assert "risk_engine" in result.reasons[0]


def test_live_needs_env_flag_even_with_all_components() -> None:
    everything = frozenset(Component)
    blocked = evaluate_gates(
        OperatingMode.LIVE_AUTONOMOUS,
        settings=Settings(allow_live_trading=False),
        halted=False,
        implemented=everything,
    )
    assert not blocked.allowed and any("ALLOW_LIVE_TRADING" in r for r in blocked.reasons)
    allowed = evaluate_gates(
        OperatingMode.LIVE_AUTONOMOUS,
        settings=Settings(allow_live_trading=True),
        halted=False,
        implemented=everything,
    )
    assert allowed.allowed


def test_halt_blocks_escalation() -> None:
    result = evaluate_gates(
        OperatingMode.PAPER, settings=Settings(), halted=True, implemented=frozenset(Component)
    )
    assert not result.allowed and any("halted" in r for r in result.reasons)


def test_phase_1_capabilities() -> None:
    assert frozenset({Component.MARKET_DATA, Component.AUTH_AUDIT}) == IMPLEMENTED_COMPONENTS


def test_symbol_matching_uses_alias_priority() -> None:
    gold = Instrument(symbol="XAUUSD", broker_symbol_aliases=["XAUUSD", "XAUUSDm", "GOLD"])
    nas = Instrument(symbol="US100", broker_symbol_aliases=["US100", "USTEC", "USTECm"])
    oil = Instrument(symbol="USOIL", broker_symbol_aliases=["USOIL"])
    mapping = match_symbols([gold, nas, oil], ["XAUUSDm", "USTECm", "GOLD", "EURUSDm"])
    assert mapping == {"XAUUSD": "XAUUSDm", "US100": "USTECm"}


def bridge(handler):  # type: ignore[no-untyped-def]
    return Mt5BridgeClient("https://bridge.test", "t" * 32, transport=httpx.MockTransport(handler))


async def test_bridge_client_parses_account_and_sends_token() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        return httpx.Response(
            200,
            json={
                "login": "1234",
                "server": "Demo-Server",
                "currency": "USD",
                "balance": 1000.0,
                "equity": 1001.5,
                "margin": 0.0,
                "margin_free": 1001.5,
                "margin_level": None,
                "profit": 1.5,
                "trade_mode": "demo",
            },
        )

    async with bridge(handler) as client:
        account = await client.account()
    assert account.trade_mode == "demo" and account.equity == 1001.5
    assert seen["auth"] == "Bearer " + "t" * 32
    assert client.last_latency_ms is not None


@pytest.mark.parametrize(
    ("status", "code"), [(401, "bridge_unauthorized"), (503, "terminal_unavailable"), (500, "bridge_error")]
)
async def test_bridge_client_maps_errors(status: int, code: str) -> None:
    async with bridge(lambda r: httpx.Response(status, text="nope")) as client:
        with pytest.raises(UpstreamError) as info:
            await client.health()
    assert info.value.code == code


async def test_bridge_client_rejects_malformed_payload() -> None:
    async with bridge(lambda r: httpx.Response(200, json={"unexpected": True})) as client:
        with pytest.raises(UpstreamError) as info:
            await client.account()
    assert info.value.code == "bridge_bad_payload"


async def test_bridge_client_unreachable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    async with bridge(handler) as client:
        with pytest.raises(UpstreamError) as info:
            await client.quotes(["XAUUSD"])
    assert info.value.code == "bridge_unreachable"


async def test_bridge_quotes_parse() -> None:
    payload = [{"symbol": "XAUUSD", "bid": 2650.1, "ask": 2650.3, "time": "2026-01-05T10:00:00Z"}]
    async with bridge(lambda r: httpx.Response(200, json=payload)) as client:
        quotes = await client.quotes(["XAUUSD"])
    assert quotes[0].time == datetime(2026, 1, 5, 10, tzinfo=UTC)
