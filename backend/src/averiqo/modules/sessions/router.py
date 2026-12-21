from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import select

from averiqo.api.deps import SessionDep, ViewerDep
from averiqo.core.errors import DomainError
from averiqo.core.sessions import (
    DEFAULT_KILL_ZONES,
    DEFAULT_SESSIONS,
    active_kill_zones,
    active_sessions,
    is_market_open,
)
from averiqo.core.time import ensure_utc, is_valid_timezone, utc_now
from averiqo.modules.instruments.models import Instrument

router = APIRouter(prefix="/sessions", tags=["sessions"])


class WindowOut(BaseModel):
    name: str
    kind: str
    start: datetime
    end: datetime
    active: bool


class SessionsNow(BaseModel):
    now: datetime
    display_timezone: str
    active_sessions: list[str]
    active_kill_zones: list[str]
    windows: list[WindowOut]
    market_open: dict[str, bool]


@router.get("/now", response_model=SessionsNow)
async def sessions_now(
    _: ViewerDep, session: SessionDep, tz: str = Query(default="UTC"), at: datetime | None = None
) -> SessionsNow:
    if not is_valid_timezone(tz):
        raise DomainError("unknown timezone", code="invalid_timezone")
    now = ensure_utc(at) if at else utc_now()
    windows: list[WindowOut] = []
    for registry in (DEFAULT_SESSIONS, DEFAULT_KILL_ZONES):
        for window in registry.values():
            seen: set[datetime] = set()
            for offset in (-1, 0, 1):
                local_day = (now + timedelta(days=offset)).astimezone(ZoneInfo(window.zone)).date()
                start, end = window.bounds_for(local_day)
                if start in seen or end < now - timedelta(hours=12) or start > now + timedelta(hours=24):
                    continue
                seen.add(start)
                windows.append(
                    WindowOut(
                        name=window.name, kind=window.kind, start=start, end=end, active=start <= now < end
                    )
                )
    instruments = (await session.execute(select(Instrument).where(Instrument.is_active.is_(True)))).scalars()
    return SessionsNow(
        now=now,
        display_timezone=tz,
        active_sessions=active_sessions(now),
        active_kill_zones=active_kill_zones(now),
        windows=sorted(windows, key=lambda w: w.start),
        market_open={i.symbol: is_market_open(i.market_hours, now) for i in instruments},
    )
