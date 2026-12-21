"""Dukascopy historical data (public datafeed, ``datafeed.dukascopy.com``).

What it is
    Dukascopy Bank's own historical quotes, published as LZMA-compressed binary files: one file
    of minute candles per UTC day (``BID_candles_min_1.bi5`` / ``ASK_candles_min_1.bi5``) and one
    tick file per UTC hour (``HHh_ticks.bi5``). Months in the URL are zero-based.

Limitations (see docs/EXTERNAL_INTEGRATIONS.md)
    * Prices are Dukascopy's, not your broker's; spreads and wicks differ from an MT5 broker feed.
    * Volume is Dukascopy's tick/indicative volume, not centralised exchange volume.
    * Historical only: the current day is not published, so this is not a live feed.
    * The service rate-limits aggressively (HTTP 429). Requests are serialised with a minimum
      interval and exponential backoff; respect Dukascopy's terms of use for your use case.
"""

from __future__ import annotations

import asyncio
import lzma
import struct
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx

from averiqo.core.errors import UpstreamError
from averiqo.logging import get_logger
from averiqo.modules.marketdata.schemas import Bar, TickRecord

log = get_logger(__name__)

_CANDLE = struct.Struct(">5If")  # seconds, open, close, low, high, volume
_TICK = struct.Struct(">3I2f")  # milliseconds, ask, bid, ask volume, bid volume


class PriceSanityError(ValueError):
    """Decoded prices are outside the instrument's plausible range: wrong divisor or bad data."""


def candle_url(base_url: str, symbol: str, day: date, side: str) -> str:
    return f"{base_url}/{symbol}/{day.year:04d}/{day.month - 1:02d}/{day.day:02d}/{side}_candles_min_1.bi5"


def tick_url(base_url: str, symbol: str, hour_start: datetime) -> str:
    h = hour_start.astimezone(UTC)
    return f"{base_url}/{symbol}/{h.year:04d}/{h.month - 1:02d}/{h.day:02d}/{h.hour:02d}h_ticks.bi5"


def _decompress(raw: bytes) -> bytes:
    if not raw:
        return b""
    try:
        return lzma.decompress(raw)
    except lzma.LZMAError as exc:
        raise UpstreamError("Dukascopy returned a file that is not valid LZMA data") from exc


def decode_minute_candles(raw: bytes, day: date, divisor: float) -> list[Bar]:
    """Decode a daily minute-candle file. Filler minutes (no ticks: zero volume and a flat
    price) are dropped so weekends and illiquid minutes do not become fake candles."""
    data = _decompress(raw)
    if len(data) % _CANDLE.size:
        raise UpstreamError("Dukascopy candle file has an unexpected length")
    day_start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    bars: list[Bar] = []
    for secs, o, c, lo, hi, vol in _CANDLE.iter_unpack(data):
        if vol == 0 and o == c == lo == hi:
            continue
        bar = Bar(
            ts=day_start + timedelta(seconds=secs),
            open=o / divisor,
            high=hi / divisor,
            low=lo / divisor,
            close=c / divisor,
            volume=float(round(vol, 6)),
        )
        bar.validate()
        bars.append(bar)
    return bars


def decode_ticks(raw: bytes, hour_start: datetime, divisor: float) -> list[TickRecord]:
    data = _decompress(raw)
    if len(data) % _TICK.size:
        raise UpstreamError("Dukascopy tick file has an unexpected length")
    start = hour_start.astimezone(UTC)
    return [
        TickRecord(
            ts=start + timedelta(milliseconds=ms),
            ask=ask / divisor,
            bid=bid / divisor,
            ask_volume=float(round(av, 6)),
            bid_volume=float(round(bv, 6)),
        )
        for ms, ask, bid, av, bv in _TICK.iter_unpack(data)
    ]


def check_sanity(bars: list[Bar], sanity_range: tuple[float, float] | None, symbol: str) -> None:
    if not bars or not sanity_range:
        return
    lo, hi = sanity_range
    worst = min(bars, key=lambda b: b.low), max(bars, key=lambda b: b.high)
    if worst[0].low < lo or worst[1].high > hi:
        raise PriceSanityError(
            f"{symbol}: decoded prices {worst[0].low:g}..{worst[1].high:g} fall outside the plausible "
            f"range {lo:g}..{hi:g}; check data_source_symbols.dukascopy.point_divisor"
        )


def merge_spread(bid: list[Bar], ask: list[Bar]) -> list[Bar]:
    """Attach ask-bid spread at the close for minutes present in both sides."""
    ask_close = {b.ts: b.close for b in ask}
    out: list[Bar] = []
    for bar in bid:
        a = ask_close.get(bar.ts)
        out.append(bar.with_spread(round(a - bar.close, 10) if a is not None else None))
    return out


class DukascopyClient:
    source_name = "dukascopy"

    def __init__(
        self,
        *,
        base_url: str,
        min_interval_seconds: float = 1.5,
        max_retries: int = 5,
        cache_dir: str | None = None,
        http: httpx.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._min_interval = min_interval_seconds
        self._max_retries = max_retries
        self._cache = Path(cache_dir) if cache_dir else None
        self._http = http or httpx.AsyncClient(
            timeout=httpx.Timeout(30.0), headers={"User-Agent": "averiqo/0.1"}
        )
        self._owns_http = http is None
        self._sleep = sleep
        self._lock = asyncio.Lock()
        self._last_request = 0.0
        self.requests_made = 0

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    def _cache_path(self, url: str) -> Path | None:
        if self._cache is None:
            return None
        return self._cache / url.removeprefix(self._base).lstrip("/")

    async def fetch(self, url: str) -> bytes:
        """GET a datafeed file. Returns b"" when the file does not exist (no data)."""
        cached = self._cache_path(url)
        if cached is not None and cached.exists():
            return cached.read_bytes()
        async with self._lock:  # one request at a time, politely spaced
            delay = 0.0
            for attempt in range(self._max_retries + 1):
                wait = max(self._min_interval - (time.monotonic() - self._last_request), 0.0) + delay
                if wait > 0:
                    await self._sleep(wait)
                self._last_request = time.monotonic()
                self.requests_made += 1
                try:
                    response = await self._http.get(url)
                except httpx.TransportError as exc:
                    log.warning("dukascopy.transport_error", url=url, attempt=attempt, error=str(exc))
                    delay = min(2.0 ** (attempt + 1), 120.0)
                    continue
                if response.status_code == 404:
                    return b""
                if response.status_code == 429 or response.status_code >= 500:
                    retry_after = response.headers.get("retry-after")
                    delay = (
                        float(retry_after)
                        if retry_after and retry_after.isdigit()
                        else min(5.0 * 2.0**attempt, 300.0)
                    )
                    log.warning("dukascopy.throttled", url=url, status=response.status_code, retry_in=delay)
                    continue
                if response.status_code != 200:
                    raise UpstreamError(f"Dukascopy returned HTTP {response.status_code} for {url}")
                body = response.content
                if body[:1] == b"{":  # JSON error document instead of a data file
                    raise UpstreamError(f"Dukascopy returned an error document: {body[:200]!r}")
                if cached is not None:
                    cached.parent.mkdir(parents=True, exist_ok=True)
                    cached.write_bytes(body)
                return body
        raise UpstreamError(f"Dukascopy request failed after {self._max_retries + 1} attempts: {url}")

    async def minute_bars_for_day(
        self, source_symbol: str, day: date, *, divisor: float, include_spread: bool
    ) -> list[Bar]:
        bid = decode_minute_candles(
            await self.fetch(candle_url(self._base, source_symbol, day, "BID")), day, divisor
        )
        if not include_spread or not bid:
            return bid
        ask = decode_minute_candles(
            await self.fetch(candle_url(self._base, source_symbol, day, "ASK")), day, divisor
        )
        return merge_spread(bid, ask)

    async def ticks_for_hour(
        self, source_symbol: str, hour_start: datetime, *, divisor: float
    ) -> list[TickRecord]:
        return decode_ticks(
            await self.fetch(tick_url(self._base, source_symbol, hour_start)), hour_start, divisor
        )
