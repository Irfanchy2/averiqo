"""Dukascopy decoding tests. Binary fixtures are SYNTHETIC, built in-test with the documented
record layout; they are not real quotes."""

import lzma
import struct
from datetime import UTC, date, datetime

import httpx
import pytest

from averiqo.core.errors import UpstreamError
from averiqo.modules.marketdata.providers.dukascopy import (
    DukascopyClient,
    PriceSanityError,
    candle_url,
    check_sanity,
    decode_minute_candles,
    decode_ticks,
    merge_spread,
    tick_url,
)


def synthetic_candle_file(rows: list[tuple[int, int, int, int, int, float]]) -> bytes:
    payload = b"".join(struct.pack(">5If", *r) for r in rows)
    return lzma.compress(payload, format=lzma.FORMAT_ALONE)


def test_urls_use_zero_based_months() -> None:
    assert candle_url("https://x/datafeed", "XAUUSD", date(2025, 1, 3), "BID") == (
        "https://x/datafeed/XAUUSD/2025/00/03/BID_candles_min_1.bi5"
    )
    assert tick_url("https://x/datafeed", "EURUSD", datetime(2025, 12, 31, 23, tzinfo=UTC)) == (
        "https://x/datafeed/EURUSD/2025/11/31/23h_ticks.bi5"
    )


def test_decode_minute_candles_scales_and_drops_filler() -> None:
    raw = synthetic_candle_file(
        [
            (0, 3979285, 3981835, 3977865, 3981855, 0.0237),  # secs, open, close, low, high, volume
            (60, 3981835, 3981835, 3981835, 3981835, 0.0),  # filler minute: no ticks
            (120, 3985295, 3982245, 3980355, 3986555, 0.0345),
        ]
    )
    bars = decode_minute_candles(raw, date(2025, 11, 3), 1000)
    assert len(bars) == 2
    first = bars[0]
    assert first.ts == datetime(2025, 11, 3, 0, 0, tzinfo=UTC)
    assert (first.open, first.high, first.low, first.close) == (3979.285, 3981.855, 3977.865, 3981.835)
    assert bars[1].ts == datetime(2025, 11, 3, 0, 2, tzinfo=UTC)


def test_decode_rejects_inconsistent_ohlc() -> None:
    raw = synthetic_candle_file([(0, 100, 100, 200, 150, 1.0)])  # low above high
    with pytest.raises(ValueError):
        decode_minute_candles(raw, date(2025, 1, 2), 1)


def test_empty_file_means_no_data() -> None:
    assert decode_minute_candles(b"", date(2025, 1, 4), 1000) == []


def test_decode_ticks() -> None:
    payload = struct.pack(">3I2f", 1500, 108123, 108120, 1.5, 2.25)
    ticks = decode_ticks(
        lzma.compress(payload, format=lzma.FORMAT_ALONE), datetime(2025, 1, 2, 10, tzinfo=UTC), 100000
    )
    assert ticks[0].ts == datetime(2025, 1, 2, 10, 0, 1, 500000, tzinfo=UTC)
    assert (ticks[0].ask, ticks[0].bid) == (1.08123, 1.0812)


def test_sanity_range_catches_wrong_divisor() -> None:
    bars = decode_minute_candles(
        synthetic_candle_file([(0, 3979285, 3981835, 3977865, 3981855, 1.0)]), date(2025, 1, 2), 100
    )  # wrong divisor: 39792.85
    with pytest.raises(PriceSanityError):
        check_sanity(bars, (100, 20000), "XAUUSD")


def test_merge_spread_uses_close_difference() -> None:
    d = date(2025, 1, 2)
    bid = decode_minute_candles(synthetic_candle_file([(0, 1000, 1010, 990, 1020, 1.0)]), d, 10)
    ask = decode_minute_candles(synthetic_candle_file([(0, 1003, 1013, 993, 1023, 1.0)]), d, 10)
    assert merge_spread(bid, ask)[0].spread == pytest.approx(0.3)


async def test_client_backs_off_on_429_then_succeeds() -> None:
    calls = {"n": 0}
    body = synthetic_candle_file([(0, 3979285, 3981835, 3977865, 3981855, 0.02)])

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(429, json={"error": "Too Many Requests"})
        return httpx.Response(200, content=body)

    slept: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    client = DukascopyClient(
        base_url="https://duka.test/datafeed",
        min_interval_seconds=0,
        max_retries=4,
        http=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        sleep=fake_sleep,
    )
    bars = await client.minute_bars_for_day("XAUUSD", date(2025, 1, 2), divisor=1000, include_spread=False)
    assert len(bars) == 1 and calls["n"] == 3
    assert slept[0] >= 5 and slept[1] > slept[0]  # exponential backoff


async def test_client_404_is_no_data_and_json_error_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "BID" in request.url.path:
            return httpx.Response(404)
        return httpx.Response(200, content=b'{"error":"x"}')

    async def no_sleep(_: float) -> None:
        return None

    client = DukascopyClient(
        base_url="https://duka.test/datafeed",
        min_interval_seconds=0,
        http=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        sleep=no_sleep,
    )
    assert (
        await client.minute_bars_for_day("XAUUSD", date(2025, 1, 2), divisor=1000, include_spread=True) == []
    )
    with pytest.raises(UpstreamError):
        await client.fetch("https://duka.test/datafeed/XAUUSD/2025/00/02/ASK_candles_min_1.bi5")


async def test_client_gives_up_after_retries() -> None:
    async def no_sleep(_: float) -> None:
        return None

    client = DukascopyClient(
        base_url="https://duka.test/datafeed",
        min_interval_seconds=0,
        max_retries=2,
        http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503))),
        sleep=no_sleep,
    )
    with pytest.raises(UpstreamError):
        await client.fetch("https://duka.test/datafeed/X/2025/00/02/BID_candles_min_1.bi5")
    assert client.requests_made == 3
