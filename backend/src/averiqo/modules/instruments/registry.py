"""Default instrument registry (reference specifications).

IMPORTANT: contract size, tick value, volume limits and even symbol names differ between brokers
and account types (e.g. index CFDs may be 1, 10 or 100 units per lot). These values seed the
registry and drive data-source mapping only. Risk and position sizing use the specification
synced from the connected broker (``broker_symbols``), never these defaults.

``data_source_symbols.dukascopy.point_divisor`` converts Dukascopy's integer prices. Only XAUUSD
was verified against live downloads while building Phase 1; the rest follow Dukascopy's
published instrument metadata and are additionally protected by ``sanity_range``: an import
whose prices fall outside that band fails instead of storing mis-scaled data.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from averiqo.modules.instruments.models import Instrument


def _duka(symbol: str, divisor: int, sanity: tuple[float, float], verified: bool = False) -> dict[str, Any]:
    return {
        "dukascopy": {
            "symbol": symbol,
            "point_divisor": divisor,
            "sanity_range": list(sanity),
            "divisor_verified": verified,
        }
    }


DEFAULT_INSTRUMENTS: list[dict[str, Any]] = [
    dict(
        symbol="XAUUSD",
        display_name="Gold / US Dollar",
        asset_class="metal",
        base_currency="XAU",
        quote_currency="USD",
        digits=2,
        tick_size=Decimal("0.01"),
        contract_size=Decimal(100),
        min_volume=Decimal("0.01"),
        max_volume=Decimal(100),
        volume_step=Decimal("0.01"),
        market_hours="cfd_daily_break",
        correlation_group="usd_metals",
        priority=1,
        data_source_symbols=_duka("XAUUSD", 1000, (100, 20000), verified=True),
        broker_symbol_aliases=["XAUUSD", "XAUUSDm", "XAUUSDc", "XAUUSD.r", "GOLD"],
    ),
    dict(
        symbol="XAGUSD",
        display_name="Silver / US Dollar",
        asset_class="metal",
        base_currency="XAG",
        quote_currency="USD",
        digits=3,
        tick_size=Decimal("0.001"),
        contract_size=Decimal(5000),
        min_volume=Decimal("0.01"),
        max_volume=Decimal(100),
        volume_step=Decimal("0.01"),
        market_hours="cfd_daily_break",
        correlation_group="usd_metals",
        priority=2,
        data_source_symbols=_duka("XAGUSD", 1000, (1, 1000)),
        broker_symbol_aliases=["XAGUSD", "XAGUSDm", "XAGUSDc", "SILVER"],
    ),
    dict(
        symbol="BTCUSD",
        display_name="Bitcoin / US Dollar",
        asset_class="crypto",
        base_currency="BTC",
        quote_currency="USD",
        digits=2,
        tick_size=Decimal("0.01"),
        contract_size=Decimal(1),
        min_volume=Decimal("0.01"),
        max_volume=Decimal(100),
        volume_step=Decimal("0.01"),
        market_hours="crypto_24x7",
        correlation_group="crypto_major",
        priority=3,
        data_source_symbols=_duka("BTCUSD", 10, (100, 10_000_000)),
        broker_symbol_aliases=["BTCUSD", "BTCUSDm", "BTCUSDc", "BITCOIN"],
    ),
    dict(
        symbol="ETHUSD",
        display_name="Ethereum / US Dollar",
        asset_class="crypto",
        base_currency="ETH",
        quote_currency="USD",
        digits=2,
        tick_size=Decimal("0.01"),
        contract_size=Decimal(1),
        min_volume=Decimal("0.1"),
        max_volume=Decimal(1000),
        volume_step=Decimal("0.1"),
        market_hours="crypto_24x7",
        correlation_group="crypto_major",
        priority=4,
        data_source_symbols=_duka("ETHUSD", 10, (10, 1_000_000)),
        broker_symbol_aliases=["ETHUSD", "ETHUSDm", "ETHUSDc", "ETHEREUM"],
    ),
    dict(
        symbol="US100",
        display_name="Nasdaq 100 (CFD)",
        asset_class="index",
        base_currency="USD",
        quote_currency="USD",
        digits=2,
        tick_size=Decimal("0.01"),
        contract_size=Decimal(1),
        min_volume=Decimal("0.01"),
        max_volume=Decimal(100),
        volume_step=Decimal("0.01"),
        market_hours="cfd_daily_break",
        correlation_group="us_equity_index",
        priority=5,
        data_source_symbols=_duka("USATECHIDXUSD", 1000, (1000, 100_000)),
        broker_symbol_aliases=["US100", "USTEC", "USTECm", "NAS100", "NDX100", "USTECH"],
    ),
    dict(
        symbol="US30",
        display_name="Dow Jones 30 (CFD)",
        asset_class="index",
        base_currency="USD",
        quote_currency="USD",
        digits=2,
        tick_size=Decimal("0.01"),
        contract_size=Decimal(1),
        min_volume=Decimal("0.01"),
        max_volume=Decimal(100),
        volume_step=Decimal("0.01"),
        market_hours="cfd_daily_break",
        correlation_group="us_equity_index",
        priority=6,
        data_source_symbols=_duka("USA30IDXUSD", 1000, (5000, 200_000)),
        broker_symbol_aliases=["US30", "US30m", "DJ30", "WS30", "DOW30"],
    ),
    dict(
        symbol="US500",
        display_name="S&P 500 (CFD)",
        asset_class="index",
        base_currency="USD",
        quote_currency="USD",
        digits=2,
        tick_size=Decimal("0.01"),
        contract_size=Decimal(1),
        min_volume=Decimal("0.01"),
        max_volume=Decimal(100),
        volume_step=Decimal("0.01"),
        market_hours="cfd_daily_break",
        correlation_group="us_equity_index",
        priority=7,
        data_source_symbols=_duka("USA500IDXUSD", 1000, (500, 50_000)),
        broker_symbol_aliases=["US500", "US500m", "SPX500", "SP500", "USA500"],
    ),
    dict(
        symbol="USOIL",
        display_name="WTI Crude Oil (CFD)",
        asset_class="energy",
        base_currency="WTI",
        quote_currency="USD",
        digits=3,
        tick_size=Decimal("0.001"),
        contract_size=Decimal(1000),
        min_volume=Decimal("0.01"),
        max_volume=Decimal(100),
        volume_step=Decimal("0.01"),
        market_hours="cfd_daily_break",
        correlation_group="energy",
        priority=8,
        data_source_symbols=_duka("LIGHTCMDUSD", 1000, (-50, 500)),
        broker_symbol_aliases=["USOIL", "USOILm", "WTI", "XTIUSD", "CL-OIL", "USCRUDE"],
    ),
    dict(
        symbol="EURUSD",
        display_name="Euro / US Dollar",
        asset_class="fx",
        base_currency="EUR",
        quote_currency="USD",
        digits=5,
        tick_size=Decimal("0.00001"),
        contract_size=Decimal(100_000),
        min_volume=Decimal("0.01"),
        max_volume=Decimal(100),
        volume_step=Decimal("0.01"),
        market_hours="fx_24x5",
        correlation_group="usd_fx",
        priority=9,
        data_source_symbols=_duka("EURUSD", 100_000, (0.5, 2.5)),
        broker_symbol_aliases=["EURUSD", "EURUSDm", "EURUSDc", "EURUSD.r"],
    ),
    dict(
        symbol="GBPUSD",
        display_name="British Pound / US Dollar",
        asset_class="fx",
        base_currency="GBP",
        quote_currency="USD",
        digits=5,
        tick_size=Decimal("0.00001"),
        contract_size=Decimal(100_000),
        min_volume=Decimal("0.01"),
        max_volume=Decimal(100),
        volume_step=Decimal("0.01"),
        market_hours="fx_24x5",
        correlation_group="usd_fx",
        priority=10,
        data_source_symbols=_duka("GBPUSD", 100_000, (0.8, 3.0)),
        broker_symbol_aliases=["GBPUSD", "GBPUSDm", "GBPUSDc", "GBPUSD.r"],
    ),
    dict(
        symbol="USDJPY",
        display_name="US Dollar / Japanese Yen",
        asset_class="fx",
        base_currency="USD",
        quote_currency="JPY",
        digits=3,
        tick_size=Decimal("0.001"),
        contract_size=Decimal(100_000),
        min_volume=Decimal("0.01"),
        max_volume=Decimal(100),
        volume_step=Decimal("0.01"),
        market_hours="fx_24x5",
        correlation_group="usd_fx",
        priority=11,
        data_source_symbols=_duka("USDJPY", 1000, (50, 300)),
        broker_symbol_aliases=["USDJPY", "USDJPYm", "USDJPYc", "USDJPY.r"],
    ),
]


async def seed_instruments(session: AsyncSession) -> list[str]:
    """Insert default instruments that do not exist yet. Existing rows are never modified."""
    existing = set((await session.execute(select(Instrument.symbol))).scalars())
    created: list[str] = []
    for spec in DEFAULT_INSTRUMENTS:
        if spec["symbol"] in existing:
            continue
        session.add(Instrument(**spec, day_boundary="UTC", is_active=True))
        created.append(spec["symbol"])
    await session.flush()
    return created


async def get_by_symbol(session: AsyncSession, symbol: str) -> Instrument | None:
    return (
        await session.execute(select(Instrument).where(Instrument.symbol == symbol.upper()))
    ).scalar_one_or_none()
