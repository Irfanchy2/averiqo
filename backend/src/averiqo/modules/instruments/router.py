from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select

from averiqo.api.deps import AdminDep, SessionDep, StepUpDep, ViewerDep
from averiqo.core.errors import NotFoundError
from averiqo.core.sessions import is_market_open
from averiqo.core.time import utc_now
from averiqo.core.timeframes import DayBoundary
from averiqo.modules.audit import service as audit
from averiqo.modules.instruments.models import Instrument
from averiqo.modules.instruments.registry import get_by_symbol

router = APIRouter(prefix="/instruments", tags=["instruments"])


class InstrumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    symbol: str
    display_name: str
    asset_class: str
    base_currency: str
    quote_currency: str
    digits: int
    tick_size: Decimal
    contract_size: Decimal
    min_volume: Decimal
    max_volume: Decimal
    volume_step: Decimal
    market_hours: str
    day_boundary: str
    correlation_group: str
    priority: int
    is_active: bool
    data_source_symbols: dict[str, Any]
    broker_symbol_aliases: list[str]
    notes: str | None
    updated_at: datetime
    market_open_now: bool = False


class InstrumentUpdate(BaseModel):
    is_active: bool | None = None
    day_boundary: str | None = Field(default=None, max_length=60)
    broker_symbol_aliases: list[str] | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("day_boundary")
    @classmethod
    def _boundary(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return str(DayBoundary.parse(value))


def _out(instrument: Instrument) -> InstrumentOut:
    out = InstrumentOut.model_validate(instrument)
    out.market_open_now = is_market_open(instrument.market_hours, utc_now())
    return out


@router.get("", response_model=list[InstrumentOut])
async def list_instruments(_: ViewerDep, session: SessionDep) -> list[InstrumentOut]:
    rows = (
        await session.execute(select(Instrument).order_by(Instrument.priority, Instrument.symbol))
    ).scalars()
    return [_out(i) for i in rows]


@router.get("/{symbol}", response_model=InstrumentOut)
async def get_instrument(symbol: str, _: ViewerDep, session: SessionDep) -> InstrumentOut:
    instrument = await get_by_symbol(session, symbol)
    if instrument is None:
        raise NotFoundError(f"unknown instrument {symbol}")
    return _out(instrument)


@router.patch("/{symbol}", response_model=InstrumentOut)
async def update_instrument(
    symbol: str, body: InstrumentUpdate, admin: AdminDep, _: StepUpDep, session: SessionDep
) -> InstrumentOut:
    instrument = await get_by_symbol(session, symbol)
    if instrument is None:
        raise NotFoundError(f"unknown instrument {symbol}")
    changes = body.model_dump(exclude_none=True)
    before = {k: getattr(instrument, k) for k in changes}
    for key, value in changes.items():
        setattr(instrument, key, value)
    await audit.record(
        session,
        actor=admin.actor(),
        action="instrument.updated",
        entity_type="instrument",
        entity_id=instrument.symbol,
        details={"before": before, "after": changes},
    )
    await session.commit()
    await session.refresh(instrument)
    return _out(instrument)
