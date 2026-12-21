import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from averiqo.modules.audit import service as audit
from averiqo.modules.audit.service import Actor, verify_chain
from averiqo.modules.instruments.models import Instrument
from averiqo.modules.system.service import get_state

pytestmark = pytest.mark.integration


async def test_system_state_seeded_safe(session) -> None:  # type: ignore[no-untyped-def]
    state = await get_state(session)
    assert state.operating_mode in ("analysis",)
    assert state.id == 1


async def test_instruments_seeded(session) -> None:  # type: ignore[no-untyped-def]
    symbols = list((await session.execute(select(Instrument.symbol).order_by(Instrument.priority))).scalars())
    assert symbols[0] == "XAUUSD"
    assert set(symbols) >= {
        "XAUUSD",
        "XAGUSD",
        "BTCUSD",
        "ETHUSD",
        "US100",
        "US30",
        "US500",
        "USOIL",
        "EURUSD",
        "GBPUSD",
        "USDJPY",
    }


@pytest.mark.parametrize(
    "statement",
    ["UPDATE audit_log SET action = 'tampered'", "DELETE FROM audit_log", "TRUNCATE audit_log"],
)
async def test_audit_log_is_append_only(db, statement: str) -> None:  # type: ignore[no-untyped-def]
    async with db.sessionmaker() as s:
        await audit.record(s, actor=Actor.system("tests"), action="test.append_only")
        await s.commit()
    async with db.sessionmaker() as s:
        with pytest.raises(DBAPIError, match="append-only"):
            await s.execute(text(statement))
        await s.rollback()


async def test_audit_chain_verifies_and_detects_tampering(db) -> None:  # type: ignore[no-untyped-def]
    async with db.sessionmaker() as s:
        for i in range(3):
            await audit.record(
                s, actor=Actor.system("tests"), action="test.chain", details={"i": i, "f": 1.5}
            )
        await s.commit()
    async with db.sessionmaker() as s:
        result = await verify_chain(s)
        assert result.ok, result
        assert result.checked >= 3
    # Tamper inside a transaction that is rolled back (requires superuser to bypass the trigger).
    async with db.sessionmaker() as s:
        await s.execute(text("ALTER TABLE audit_log DISABLE TRIGGER audit_log_no_update_delete"))
        target = (
            await s.execute(text("SELECT max(id) FROM audit_log WHERE action='test.chain'"))
        ).scalar_one()
        await s.execute(text("UPDATE audit_log SET details = '{\"i\": 99}' WHERE id = :id"), {"id": target})
        tampered = await verify_chain(s)
        await s.rollback()
    assert not tampered.ok and tampered.first_invalid_id == target
    async with db.sessionmaker() as s:
        assert (await verify_chain(s)).ok
