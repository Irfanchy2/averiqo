import pytest

import averiqo.modules.system.capabilities as capabilities
from averiqo.config import get_settings
from averiqo.modules.system.capabilities import Component

from .conftest import step_up

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
async def reset_state(db):  # type: ignore[no-untyped-def]
    yield
    from sqlalchemy import text

    async with db.sessionmaker() as s:
        await s.execute(
            text(
                "UPDATE system_state SET operating_mode='analysis', trading_halted=false, "
                "halt_reason=NULL WHERE id=1"
            )
        )
        await s.commit()


async def test_status_reports_gates(client, viewer) -> None:  # type: ignore[no-untyped-def]
    r = await client.get("/api/v1/system/status", headers=viewer.headers)
    assert r.status_code == 200
    body = r.json()
    assert body["operating_mode"] == "analysis" and body["live_trading_allowed_by_env"] is False
    gates = {g["mode"]: g for g in body["mode_gates"]}
    assert gates["analysis"]["allowed"] is True
    assert gates["live_autonomous"]["allowed"] is False
    assert body["components"]["risk_engine"] is False


async def test_escalation_rejected_in_phase_1_and_audited(client, admin, totp_clock) -> None:  # type: ignore[no-untyped-def]
    headers = await step_up(client, admin, totp_clock)
    r = await client.post(
        "/api/v1/system/mode/escalate", headers=headers, json={"mode": "paper", "reason": "try paper trading"}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "gate_rejected"
    assert any("risk_engine" in reason for reason in r.json()["error"]["details"]["reasons"])
    audit = await client.get("/api/v1/audit?action=system.mode_change&outcome=denied", headers=admin.headers)
    assert audit.json()["items"][0]["details"]["to"] == "paper"


async def test_escalation_requires_admin_and_step_up(client, admin, trader) -> None:  # type: ignore[no-untyped-def]
    body = {"mode": "paper", "reason": "x" * 5}
    assert (
        await client.post("/api/v1/system/mode/escalate", headers=trader.headers, json=body)
    ).status_code == 403
    r = await client.post("/api/v1/system/mode/escalate", headers=admin.headers, json=body)
    assert r.json()["error"]["code"] == "step_up_required"


async def test_escalation_and_de_escalation_when_components_exist(  # type: ignore[no-untyped-def]
    client, admin, trader, totp_clock, monkeypatch
) -> None:
    monkeypatch.setattr(capabilities, "IMPLEMENTED_COMPONENTS", frozenset(Component))
    headers = await step_up(client, admin, totp_clock)
    r = await client.post(
        "/api/v1/system/mode/escalate",
        headers=headers,
        json={"mode": "demo_autonomous", "reason": "simulated readiness"},
    )
    assert r.status_code == 200 and r.json()["operating_mode"] == "demo_autonomous"
    # Live still blocked: env flag off and missing confirmation phrase.
    r = await client.post(
        "/api/v1/system/mode/escalate", headers=headers, json={"mode": "live_autonomous", "reason": "go live"}
    )
    reasons = " ".join(r.json()["error"]["details"]["reasons"])
    assert "ALLOW_LIVE_TRADING" in reasons and "confirmation phrase" in reasons
    monkeypatch.setattr(get_settings(), "allow_live_trading", True)
    r = await client.post(
        "/api/v1/system/mode/escalate",
        headers=headers,
        json={"mode": "live_autonomous", "reason": "go live", "confirmation": "ENABLE LIVE TRADING"},
    )
    assert r.status_code == 200 and r.json()["operating_mode"] == "live_autonomous"
    # A trader can always step down, without step-up.
    r = await client.post(
        "/api/v1/system/mode/de-escalate",
        headers=trader.headers,
        json={"mode": "analysis", "reason": "back to safety"},
    )
    assert r.status_code == 200 and r.json()["operating_mode"] == "analysis"
    r = await client.post(
        "/api/v1/system/mode/de-escalate",
        headers=trader.headers,
        json={"mode": "paper", "reason": "sneaky escalation"},
    )
    assert r.json()["error"]["code"] == "not_a_de_escalation"


async def test_halt_and_resume(client, admin, trader, viewer, totp_clock) -> None:  # type: ignore[no-untyped-def]
    body = {"reason": "unexpected volatility"}
    assert (await client.post("/api/v1/system/halt", headers=viewer.headers, json=body)).status_code == 403
    r = await client.post("/api/v1/system/halt", headers=trader.headers, json=body)
    assert r.status_code == 200 and r.json()["trading_halted"] is True
    gates = {g["mode"]: g for g in r.json()["mode_gates"]}
    assert any("halted" in reason for reason in gates["paper"]["reasons"])
    assert (await client.post("/api/v1/system/resume", headers=trader.headers, json=body)).status_code == 403
    r = await client.post(
        "/api/v1/system/resume",
        headers=await step_up(client, admin, totp_clock),
        json={"reason": "conditions normal"},
    )
    assert r.status_code == 200 and r.json()["trading_halted"] is False


async def test_health_endpoint_is_public_and_minimal(client) -> None:  # type: ignore[no-untyped-def]
    r = await client.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["checks"]["database"] == "ok"
    assert set(r.json()) == {"status", "checks", "time"}
    assert r.headers["x-content-type-options"] == "nosniff"
