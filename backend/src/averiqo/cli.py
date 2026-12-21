"""Operational command line: ``averiqo <command>``."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import signal
import sys
from datetime import date
from pathlib import Path

from alembic.config import Config

from averiqo.config import get_settings
from averiqo.core.security.crypto import generate_key_entry
from averiqo.db.session import Database, set_database
from averiqo.logging import configure_logging


def _alembic_config() -> Config:
    ini = Path(__file__).resolve().parents[2] / "alembic.ini"
    return Config(str(ini))


def cmd_migrate(_: argparse.Namespace) -> int:
    from alembic import command

    command.upgrade(_alembic_config(), "head")
    return 0


async def _seed() -> list[str]:
    from averiqo.modules.instruments.registry import seed_instruments

    db = Database(get_settings())
    try:
        async with db.sessionmaker() as session:
            created = await seed_instruments(session)
            await session.commit()
            return created
    finally:
        await db.dispose()


def cmd_seed(_: argparse.Namespace) -> int:
    created = asyncio.run(_seed())
    print(f"instruments created: {', '.join(created) if created else 'none (all present)'}")
    return 0


async def _create_admin(email: str, name: str, password: str) -> str:
    from averiqo.modules.audit.service import Actor
    from averiqo.modules.auth.models import UserRole
    from averiqo.modules.auth.service import create_user

    db = Database(get_settings())
    try:
        async with db.sessionmaker() as session:
            user = await create_user(
                session,
                email=email,
                password=password,
                role=UserRole.ADMIN,
                full_name=name,
                display_timezone=get_settings().default_display_timezone,
                actor=Actor(type="system", label="cli"),
            )
            await session.commit()
            return str(user.id)
    finally:
        await db.dispose()


def cmd_create_admin(args: argparse.Namespace) -> int:
    password = os.environ.get("AVERIQO_ADMIN_PASSWORD") or getpass.getpass("Password (min 12 chars): ")
    if not os.environ.get("AVERIQO_ADMIN_PASSWORD") and getpass.getpass("Repeat password: ") != password:
        print("passwords do not match", file=sys.stderr)
        return 1
    user_id = asyncio.run(_create_admin(args.email, args.name, password))
    print(f"admin created: {user_id}. Enable MFA after first login; sensitive actions require it.")
    return 0


def cmd_generate_key(args: argparse.Namespace) -> int:
    print(generate_key_entry(args.id))
    return 0


async def _ingest(symbol: str, start: date, end: date, spread: bool, run: bool) -> int:
    from averiqo.modules.audit.service import Actor
    from averiqo.modules.instruments.registry import get_by_symbol
    from averiqo.modules.marketdata import ingest
    from averiqo.modules.marketdata.providers.dukascopy import DukascopyClient

    settings = get_settings()
    db = Database(settings)
    try:
        async with db.sessionmaker() as session:
            instrument = await get_by_symbol(session, symbol)
            if instrument is None:
                print(f"unknown instrument {symbol}", file=sys.stderr)
                return 1
            job = await ingest.create_job(
                session,
                instrument=instrument,
                source="dukascopy",
                start=start,
                end=end,
                include_spread=spread,
                actor=Actor(type="system", label="cli"),
            )
            if run:
                job.status = "running"
            await session.commit()
            job_id = job.id
        print(f"job {job_id} {'running' if run else 'queued for the worker'}")
        if not run:
            return 0
        provider = DukascopyClient(
            base_url=settings.dukascopy_base_url,
            min_interval_seconds=settings.dukascopy_min_request_interval_seconds,
            max_retries=settings.dukascopy_max_retries,
            cache_dir=settings.dukascopy_cache_dir,
        )
        try:
            outcome = await ingest.run_job(db.sessionmaker, job_id, provider)
        finally:
            await provider.aclose()
        print(f"job {job_id}: {outcome}")
        return 0 if outcome == "succeeded" else 2
    finally:
        await db.dispose()


def cmd_ingest(args: argparse.Namespace) -> int:
    return asyncio.run(
        _ingest(
            args.symbol,
            date.fromisoformat(args.start),
            date.fromisoformat(args.end),
            not args.no_spread,
            args.run,
        )
    )


async def _verify() -> int:
    from averiqo.modules.audit.service import verify_chain

    db = Database(get_settings())
    try:
        async with db.sessionmaker() as session:
            result = await verify_chain(session)
    finally:
        await db.dispose()
    print(result)
    return 0 if result.ok else 3


def cmd_verify_audit(_: argparse.Namespace) -> int:
    return asyncio.run(_verify())


def cmd_worker(_: argparse.Namespace) -> int:
    from averiqo.workers.runner import run_worker

    settings = get_settings()

    async def main() -> None:
        db = Database(settings)
        set_database(db)
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)
        try:
            await run_worker(settings, db, stop)
        finally:
            await db.dispose()

    asyncio.run(main())
    return 0


def cmd_api(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run(
        "averiqo.main:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        proxy_headers=False,
        log_config=None,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    parser = argparse.ArgumentParser(prog="averiqo")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="apply database migrations").set_defaults(func=cmd_migrate)
    sub.add_parser("seed", help="insert default instruments (never overwrites)").set_defaults(func=cmd_seed)
    p = sub.add_parser("create-admin", help="create an admin user")
    p.add_argument("--email", required=True)
    p.add_argument("--name", default="")
    p.set_defaults(func=cmd_create_admin)
    p = sub.add_parser("generate-key", help="print a new CREDENTIALS_ENCRYPTION_KEYS entry")
    p.add_argument("--id", default="k1")
    p.set_defaults(func=cmd_generate_key)
    p = sub.add_parser("ingest", help="import Dukascopy M1 history")
    p.add_argument("--symbol", required=True)
    p.add_argument("--start", required=True, help="YYYY-MM-DD (UTC)")
    p.add_argument("--end", required=True, help="YYYY-MM-DD (UTC, inclusive)")
    p.add_argument("--no-spread", action="store_true", help="skip ASK files (halves requests, no spread)")
    p.add_argument("--run", action="store_true", help="run now in this process instead of queueing")
    p.set_defaults(func=cmd_ingest)
    sub.add_parser("verify-audit", help="verify the audit hash chain").set_defaults(func=cmd_verify_audit)
    sub.add_parser("worker", help="run background worker").set_defaults(func=cmd_worker)
    p = sub.add_parser("api", help="run the API server")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.set_defaults(func=cmd_api)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
