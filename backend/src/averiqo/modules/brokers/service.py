"""Broker connections: registration, verification, symbol sync, heartbeat, quotes, account P&L."""

from __future__ import annotations

import ipaddress
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from averiqo.config import Settings
from averiqo.core.errors import DomainError, NotFoundError, UpstreamError
from averiqo.core.security.crypto import CredentialCipher
from averiqo.core.time import utc_now
from averiqo.core.timeframes import DayBoundary, Timeframe, floor_to_timeframe
from averiqo.modules.audit import service as audit
from averiqo.modules.audit.service import Actor
from averiqo.modules.brokers.adapters.base import AccountInfo, BrokerReadAdapter
from averiqo.modules.brokers.adapters.mt5_bridge import Mt5BridgeClient
from averiqo.modules.brokers.models import AccountSnapshot, BrokerConnection, BrokerSymbol
from averiqo.modules.instruments.models import Instrument
from averiqo.modules.marketdata.schemas import Quote

AdapterFactory = Callable[[BrokerConnection, str], BrokerReadAdapter]

EXPECTED_TRADE_MODES = {"demo": {"demo", "contest"}, "live": {"real"}}


def token_context(connection_id: uuid.UUID) -> str:
    return f"broker_connection:{connection_id}:bridge_token"


def default_adapter_factory(connection: BrokerConnection, token: str) -> BrokerReadAdapter:
    return Mt5BridgeClient(connection.bridge_url, token)


_adapter_factory: AdapterFactory = default_adapter_factory


def set_adapter_factory(factory: AdapterFactory | None) -> None:
    """Swap the adapter factory (tests, or a future non-MT5 adapter registry)."""
    global _adapter_factory
    _adapter_factory = factory or default_adapter_factory


def validate_bridge_url(url: str, settings: Settings) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise DomainError("bridge URL must be an http(s) URL", code="invalid_url")
    if parsed.username or parsed.password:
        raise DomainError("do not embed credentials in the bridge URL", code="invalid_url")
    if parsed.scheme == "http" and settings.is_production:
        try:
            private = ipaddress.ip_address(parsed.hostname).is_private
        except ValueError:
            private = parsed.hostname in ("localhost",)
        if not private:
            raise DomainError(
                "plain http is only allowed to private/VPN addresses in production; use https",
                code="insecure_url",
            )
    return url.rstrip("/")


async def get_connection(session: AsyncSession, connection_id: uuid.UUID) -> BrokerConnection:
    conn = await session.get(BrokerConnection, connection_id)
    if conn is None:
        raise NotFoundError("broker connection not found")
    return conn


async def create_connection(
    session: AsyncSession,
    settings: Settings,
    cipher: CredentialCipher,
    *,
    name: str,
    environment: str,
    broker_name: str,
    bridge_url: str,
    bridge_token: str,
    day_boundary: str,
    actor: Actor,
) -> BrokerConnection:
    if environment not in EXPECTED_TRADE_MODES:
        raise DomainError("environment must be 'demo' or 'live'", code="invalid_environment")
    if len(bridge_token) < 24:
        raise DomainError("bridge token must be at least 24 characters", code="weak_token")
    conn_id = uuid.uuid4()
    conn = BrokerConnection(
        id=conn_id,
        name=name.strip(),
        adapter="mt5_bridge",
        environment=environment,
        broker_name=broker_name.strip(),
        bridge_url=validate_bridge_url(bridge_url, settings),
        bridge_token_encrypted=cipher.encrypt(bridge_token, token_context(conn_id)),
        day_boundary=str(DayBoundary.parse(day_boundary)),
        is_enabled=True,
        status="unknown",
        created_by=actor.id,
    )
    session.add(conn)
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="broker.connection_created",
        entity_type="broker_connection",
        entity_id=conn.id,
        details={
            "name": conn.name,
            "environment": environment,
            "broker": conn.broker_name,
            "url": conn.bridge_url,
        },
    )
    return conn


async def update_connection(
    session: AsyncSession,
    settings: Settings,
    cipher: CredentialCipher,
    conn: BrokerConnection,
    *,
    changes: dict[str, Any],
    actor: Actor,
) -> BrokerConnection:
    logged: dict[str, Any] = {}
    if "bridge_url" in changes:
        conn.bridge_url = validate_bridge_url(changes["bridge_url"], settings)
        logged["bridge_url"] = conn.bridge_url
    if "bridge_token" in changes:
        if len(changes["bridge_token"]) < 24:
            raise DomainError("bridge token must be at least 24 characters", code="weak_token")
        conn.bridge_token_encrypted = cipher.encrypt(changes["bridge_token"], token_context(conn.id))
        logged["bridge_token"] = "rotated"
    if "is_enabled" in changes:
        conn.is_enabled = bool(changes["is_enabled"])
        logged["is_enabled"] = conn.is_enabled
    if "day_boundary" in changes:
        conn.day_boundary = str(DayBoundary.parse(changes["day_boundary"]))
        logged["day_boundary"] = conn.day_boundary
    if "broker_name" in changes:
        conn.broker_name = changes["broker_name"]
        logged["broker_name"] = conn.broker_name
    conn.status = "unknown" if logged.keys() & {"bridge_url", "bridge_token"} else conn.status
    await audit.record(
        session,
        actor=actor,
        action="broker.connection_updated",
        entity_type="broker_connection",
        entity_id=conn.id,
        details=logged,
    )
    return conn


def adapter_for(
    conn: BrokerConnection, cipher: CredentialCipher, factory: AdapterFactory | None = None
) -> BrokerReadAdapter:
    return (factory or _adapter_factory)(
        conn, cipher.decrypt(conn.bridge_token_encrypted, token_context(conn.id))
    )


async def _close(adapter: BrokerReadAdapter) -> None:
    close = getattr(adapter, "aclose", None)
    if close is not None:
        await close()


@dataclass
class CheckResult:
    status: str
    detail: str | None
    account: AccountInfo | None


async def check_connection(
    session: AsyncSession,
    cipher: CredentialCipher,
    conn: BrokerConnection,
    *,
    factory: AdapterFactory | None = None,
    record_snapshot: bool = True,
) -> CheckResult:
    """Health + account check. Verifies the account type matches the declared environment, so a
    'demo' connection can never silently point at a real-money account (and vice versa)."""
    adapter = adapter_for(conn, cipher, factory)
    now = utc_now()
    account: AccountInfo | None = None
    try:
        health = await adapter.health()
        if not health.terminal_connected:
            status, detail = (
                "disconnected",
                "bridge is up but the MT5 terminal is not connected to the broker",
            )
        else:
            account = await adapter.account()
            if account.trade_mode not in EXPECTED_TRADE_MODES[conn.environment]:
                status = "error"
                detail = (
                    f"ENVIRONMENT MISMATCH: connection declared '{conn.environment}' but the broker "
                    f"reports a '{account.trade_mode}' account. All use of this connection is blocked."
                )
            else:
                status, detail = "connected", None
            conn.account_login = account.login
            conn.account_server = account.server
            conn.account_currency = account.currency
            conn.account_trade_mode = account.trade_mode
        conn.last_latency_ms = getattr(adapter, "last_latency_ms", None)
    except UpstreamError as exc:
        status, detail = "disconnected", exc.message
    finally:
        await _close(adapter)
    changed = status != conn.status
    conn.status = status
    conn.status_detail = detail
    if status in ("connected", "error"):
        conn.last_heartbeat_at = now
    if account is not None and record_snapshot and status == "connected":
        session.add(
            AccountSnapshot(
                broker_connection_id=conn.id,
                ts=now,
                currency=account.currency,
                balance=account.balance,
                equity=account.equity,
                margin=account.margin,
                free_margin=account.margin_free,
                margin_level=account.margin_level,
                profit=account.profit,
            )
        )
    if changed:
        await audit.record(
            session,
            actor=Actor(type="service", label="broker-monitor"),
            action="broker.status_changed",
            outcome="success" if status == "connected" else "failure",
            entity_type="broker_connection",
            entity_id=conn.id,
            details={"status": status, "detail": detail},
        )
    return CheckResult(status, detail, account)


def match_symbols(instruments: list[Instrument], broker_symbols: list[str]) -> dict[str, str]:
    """Map canonical instrument -> broker symbol using the registry's alias order."""
    available = {s.upper(): s for s in broker_symbols}
    mapping: dict[str, str] = {}
    for inst in instruments:
        for alias in inst.broker_symbol_aliases or [inst.symbol]:
            if alias.upper() in available:
                mapping[inst.symbol] = available[alias.upper()]
                break
    return mapping


async def sync_symbols(
    session: AsyncSession,
    cipher: CredentialCipher,
    conn: BrokerConnection,
    *,
    actor: Actor,
    factory: AdapterFactory | None = None,
) -> dict[str, Any]:
    if conn.status == "error":
        raise DomainError(conn.status_detail or "connection is in error state", code="connection_error")
    instruments = list((await session.execute(select(Instrument))).scalars())
    adapter = adapter_for(conn, cipher, factory)
    try:
        specs = await adapter.symbols()
    finally:
        await _close(adapter)
    by_name = {s.name: s for s in specs}
    mapping = match_symbols(instruments, list(by_name))
    inst_by_symbol = {i.symbol: i for i in instruments}
    now = utc_now()
    for canonical, broker_symbol in mapping.items():
        spec = by_name[broker_symbol]
        values = dict(
            broker_connection_id=conn.id,
            instrument_id=inst_by_symbol[canonical].id,
            broker_symbol=spec.name,
            description=spec.description,
            digits=spec.digits,
            point=spec.point,
            tick_size=spec.trade_tick_size,
            tick_value=spec.trade_tick_value,
            contract_size=spec.trade_contract_size,
            volume_min=spec.volume_min,
            volume_max=spec.volume_max,
            volume_step=spec.volume_step,
            currency_base=spec.currency_base,
            currency_profit=spec.currency_profit,
            currency_margin=spec.currency_margin,
            trade_mode=spec.trade_mode,
            stops_level=spec.trade_stops_level,
            freeze_level=spec.trade_freeze_level,
            swap_long=spec.swap_long,
            swap_short=spec.swap_short,
            spread_points=spec.spread,
            spread_float=spec.spread_float,
            raw=spec.raw,
            synced_at=now,
        )
        stmt = insert(BrokerSymbol).values(**values)
        await session.execute(
            stmt.on_conflict_do_update(
                index_elements=["broker_connection_id", "broker_symbol"],
                set_={
                    k: getattr(stmt.excluded, k)
                    for k in values
                    if k not in ("broker_connection_id", "broker_symbol")
                },
            )
        )
    report = {
        "broker_symbols_seen": len(specs),
        "mapped": mapping,
        "unmapped_instruments": sorted(set(inst_by_symbol) - set(mapping)),
    }
    await audit.record(
        session,
        actor=actor,
        action="broker.symbols_synced",
        entity_type="broker_connection",
        entity_id=conn.id,
        details=report,
    )
    return report


async def mapped_symbols(session: AsyncSession, conn_id: uuid.UUID) -> list[tuple[str, BrokerSymbol]]:
    rows = await session.execute(
        select(Instrument.symbol, BrokerSymbol)
        .join(BrokerSymbol, BrokerSymbol.instrument_id == Instrument.id)
        .where(BrokerSymbol.broker_connection_id == conn_id, Instrument.is_active.is_(True))
    )
    return [(sym, bs) for sym, bs in rows]


async def poll_quotes(
    session: AsyncSession,
    cipher: CredentialCipher,
    conn: BrokerConnection,
    *,
    factory: AdapterFactory | None = None,
) -> list[Quote]:
    pairs = await mapped_symbols(session, conn.id)
    if not pairs:
        return []
    canonical = {bs.broker_symbol: sym for sym, bs in pairs}
    adapter = adapter_for(conn, cipher, factory)
    try:
        raw = await adapter.quotes(list(canonical))
    finally:
        await _close(adapter)
    received = utc_now()
    return [
        Quote(
            symbol=canonical[q.symbol],
            broker_symbol=q.symbol,
            source=f"mt5:{conn.name}",
            bid=q.bid,
            ask=q.ask,
            spread=round(q.ask - q.bid, 10),
            ts=q.time,
            received_at=received,
        )
        for q in raw
        if q.symbol in canonical and q.bid > 0 and q.ask >= q.bid
    ]


@dataclass
class PnlWindow:
    label: str
    start: datetime
    start_equity: float | None
    change: float | None
    change_pct: float | None


async def account_overview(session: AsyncSession, conn: BrokerConnection) -> dict[str, Any]:
    """Equity-based P&L from stored snapshots. Windows without a snapshot at or before their start
    report ``None`` (insufficient history) rather than a guess."""
    latest = (
        await session.execute(
            select(AccountSnapshot)
            .where(AccountSnapshot.broker_connection_id == conn.id)
            .order_by(AccountSnapshot.ts.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if latest is None:
        return {"connection_id": str(conn.id), "latest": None, "windows": [], "drawdown": None}
    boundary = DayBoundary.parse(conn.day_boundary)
    now = utc_now()
    day_start = floor_to_timeframe(now, Timeframe.D1, boundary)
    week_start = floor_to_timeframe(now, Timeframe.W1, boundary)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    windows: list[PnlWindow] = []
    for label, start in (("daily", day_start), ("weekly", week_start), ("monthly", month_start)):
        base = (
            await session.execute(
                select(AccountSnapshot.equity)
                .where(AccountSnapshot.broker_connection_id == conn.id, AccountSnapshot.ts <= start)
                .order_by(AccountSnapshot.ts.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if base is None:
            windows.append(PnlWindow(label, start, None, None, None))
        else:
            change = latest.equity - base
            windows.append(
                PnlWindow(
                    label, start, base, round(change, 2), round(change / base * 100, 4) if base else None
                )
            )
    peak = (
        await session.execute(
            select(AccountSnapshot.equity)
            .where(AccountSnapshot.broker_connection_id == conn.id)
            .order_by(AccountSnapshot.equity.desc())
            .limit(1)
        )
    ).scalar_one()
    first_ts = (
        await session.execute(
            select(AccountSnapshot.ts)
            .where(AccountSnapshot.broker_connection_id == conn.id)
            .order_by(AccountSnapshot.ts)
            .limit(1)
        )
    ).scalar_one()
    drawdown_pct = round((peak - latest.equity) / peak * 100, 4) if peak > 0 else None
    return {
        "connection_id": str(conn.id),
        "latest": {
            "ts": latest.ts,
            "currency": latest.currency,
            "balance": latest.balance,
            "equity": latest.equity,
            "margin": latest.margin,
            "free_margin": latest.free_margin,
            "margin_level": latest.margin_level,
            "floating_profit": latest.profit,
        },
        "windows": [w.__dict__ for w in windows],
        "drawdown": {
            "peak_equity": peak,
            "current_pct": drawdown_pct,
            "measured_since": first_ts,
            "note": "peak-to-current equity drawdown over recorded snapshots only",
        },
        "stale": (now - latest.ts) > timedelta(minutes=2),
    }
