"""Ingestion pipeline tests with a SYNTHETIC provider (deterministic fake prices, labelled as such).
No real market data is used or asserted."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select, text

from averiqo.core.timeframes import Timeframe, next_open
from averiqo.modules.instruments.models import Instrument
from averiqo.modules.marketdata import ingest
from averiqo.modules.marketdata.models import Candle, DataCoverage, IngestJob
from averiqo.modules.marketdata.schemas import Bar

pytestmark = pytest.mark.integration


class SyntheticProvider:
    """Deterministic SYNTHETIC minute bars for weekdays 00:00-23:59 UTC (test-only)."""

    source_name = "dukascopy"

    def __init__(self, price: float = 2000.0) -> None:
        self.calls: list[date] = []
        self.price = price

    async def minute_bars_for_day(
        self, source_symbol: str, day: date, *, divisor: float, include_spread: bool
    ) -> list[Bar]:
        self.calls.append(day)
        if day.weekday() >= 5:
            return []
        start = datetime(day.year, day.month, day.day, tzinfo=UTC)
        bars = []
        for i in range(0, 1440):
            o = self.price + (i % 60) * 0.1
            bars.append(Bar(start + timedelta(minutes=i), o, o + 0.5, o - 0.4, o + 0.2, 1.0, 0.3))
        return bars


async def _run(db, job_id, provider) -> str:  # type: ignore[no-untyped-def]
    async with db.sessionmaker() as s:
        await s.execute(text("UPDATE ingest_jobs SET status='running' WHERE id=:id"), {"id": job_id})
        await s.commit()
    return await ingest.run_job(db.sessionmaker, job_id, provider)


async def test_ingest_job_end_to_end(client, db, trader, viewer) -> None:  # type: ignore[no-untyped-def]
    # 2024-01-05 (Fri) .. 2024-01-09 (Tue): includes a Saturday (skipped without a request) and a Sunday.
    r = await client.post(
        "/api/v1/market-data/ingest-jobs",
        headers=trader.headers,
        json={"symbol": "XAUUSD", "start": "2024-01-05", "end": "2024-01-09"},
    )
    assert r.status_code == 201, r.text
    job_id = r.json()["id"]
    provider = SyntheticProvider()
    assert await _run(db, job_id, provider) == "succeeded"
    assert date(2024, 1, 6) not in provider.calls  # Saturday: closed by reference hours
    assert date(2024, 1, 7) in provider.calls

    async with db.sessionmaker() as s:
        job = await s.get(IngestJob, job_id)
        assert job.rows_written == 3 * 1440 and job.progress["days_total"] == 5
        gold = (await s.execute(select(Instrument).where(Instrument.symbol == "XAUUSD"))).scalar_one()
        coverage = list(
            (
                await s.execute(
                    select(DataCoverage).where(
                        DataCoverage.instrument_id == gold.id, DataCoverage.source == "dukascopy"
                    )
                )
            ).scalars()
        )
        assert {c.day for c in coverage} >= {date(2024, 1, d) for d in range(5, 10)}
        d1 = list(
            (
                await s.execute(
                    select(Candle)
                    .where(
                        Candle.instrument_id == gold.id,
                        Candle.timeframe == "D1",
                        Candle.source == "dukascopy",
                        Candle.ts >= datetime(2024, 1, 5, tzinfo=UTC),
                        Candle.ts < datetime(2024, 1, 10, tzinfo=UTC),
                    )
                    .order_by(Candle.ts)
                )
            ).scalars()
        )
        assert [c.ts.day for c in d1] == [5, 8, 9]
        assert all(c.is_complete for c in d1)
        assert d1[0].high == pytest.approx(2000 + 5.9 + 0.5)
        w1 = list(
            (
                await s.execute(
                    select(Candle)
                    .where(
                        Candle.instrument_id == gold.id,
                        Candle.timeframe == "W1",
                        Candle.source == "dukascopy",
                        Candle.ts >= datetime(2023, 12, 30, tzinfo=UTC),
                        Candle.ts < datetime(2024, 1, 10, tzinfo=UTC),
                    )
                    .order_by(Candle.ts)
                )
            ).scalars()
        )
        # Weeks open Sunday 00:00 UTC. Week of Dec 31 is only partly imported (Dec 31-Jan 4 missing) and
        # the week of Jan 7 continues past the imported range: neither may be marked complete.
        assert [c.ts.date() for c in w1] == [date(2023, 12, 31), date(2024, 1, 7)]
        assert [c.is_complete for c in w1] == [False, False]

    # Re-running the same range does not refetch covered days.
    r = await client.post(
        "/api/v1/market-data/ingest-jobs",
        headers=trader.headers,
        json={"symbol": "XAUUSD", "start": "2024-01-05", "end": "2024-01-09"},
    )
    provider2 = SyntheticProvider()
    assert await _run(db, r.json()["id"], provider2) == "succeeded"
    assert provider2.calls == []

    # Point-in-time API: nothing that closes after as_of is visible.
    as_of = datetime(2024, 1, 8, 13, 30, tzinfo=UTC)
    r = await client.get(
        "/api/v1/market-data/candles",
        headers=viewer.headers,
        params={"symbol": "XAUUSD", "timeframe": "H1", "as_of": as_of.isoformat(), "limit": 50},
    )
    candles = r.json()["candles"]
    assert len(candles) == 24 + 13  # all of Fri Jan 5, then Mon Jan 8 00:00..12:00
    last = datetime.fromisoformat(candles[-1]["time"])
    assert last == datetime(2024, 1, 8, 12, tzinfo=UTC)
    assert all(next_open(datetime.fromisoformat(c["time"]), Timeframe.H1) <= as_of for c in candles)
    assert "not centralised exchange volume" in r.json()["volume_note"]

    r = await client.get("/api/v1/market-data/sources", headers=viewer.headers, params={"symbol": "XAUUSD"})
    assert {s["timeframe"] for s in r.json()["series"]} >= {"M1", "M5", "H1", "H4", "D1", "W1"}


async def test_sanity_check_fails_job_instead_of_storing_bad_prices(client, db, trader) -> None:  # type: ignore[no-untyped-def]
    r = await client.post(
        "/api/v1/market-data/ingest-jobs",
        headers=trader.headers,
        json={"symbol": "EURUSD", "start": "2024-02-05", "end": "2024-02-05"},
    )
    assert await _run(db, r.json()["id"], SyntheticProvider(price=2000.0)) == "failed"
    jobs = (await client.get("/api/v1/market-data/ingest-jobs", headers=trader.headers)).json()
    failed = next(j for j in jobs if j["id"] == r.json()["id"])
    assert "PriceSanityError" in failed["error"] and "point_divisor" in failed["error"]
    async with db.sessionmaker() as s:
        count = (
            await s.execute(
                text(
                    "SELECT count(*) FROM candles c JOIN instruments i ON i.id=c.instrument_id "
                    "WHERE i.symbol='EURUSD' AND c.ts >= '2024-02-05' AND c.ts < '2024-02-06'"
                )
            )
        ).scalar_one()
    assert count == 0


class FlakyProvider(SyntheticProvider):
    """SYNTHETIC provider that fails on one day, like a datafeed returning repeated 503s."""

    def __init__(self, fail_on: date, price: float) -> None:
        super().__init__(price=price)
        self.fail_on = fail_on

    async def minute_bars_for_day(
        self, source_symbol: str, day: date, *, divisor: float, include_spread: bool
    ) -> list[Bar]:
        if day == self.fail_on:
            raise RuntimeError("upstream unavailable")
        return await super().minute_bars_for_day(
            source_symbol, day, divisor=divisor, include_spread=include_spread
        )


async def test_failed_job_keeps_completed_days_and_builds_their_aggregates(client, db, trader) -> None:  # type: ignore[no-untyped-def]
    body = {"symbol": "XAGUSD", "start": "2024-03-04", "end": "2024-03-06", "include_spread": False}
    r = await client.post("/api/v1/market-data/ingest-jobs", headers=trader.headers, json=body)
    assert await _run(db, r.json()["id"], FlakyProvider(fail_on=date(2024, 3, 6), price=25.0)) == "failed"

    params = {
        "symbol": "XAGUSD",
        "timeframe": "H1",
        "start": "2024-03-04T00:00:00Z",
        "end": "2024-03-07T00:00:00Z",
    }
    h1 = (await client.get("/api/v1/market-data/candles", headers=trader.headers, params=params)).json()
    days = {c["time"][:10] for c in h1["candles"]}
    assert days == {"2024-03-04", "2024-03-05"}
    assert all(c["is_complete"] for c in h1["candles"])

    # A retry fetches only the missing day.
    r = await client.post("/api/v1/market-data/ingest-jobs", headers=trader.headers, json=body)
    provider = SyntheticProvider(price=25.0)
    assert await _run(db, r.json()["id"], provider) == "succeeded"
    assert provider.calls == [date(2024, 3, 6)]


async def test_job_validation_and_permissions(client, trader, viewer) -> None:  # type: ignore[no-untyped-def]
    body = {"symbol": "XAUUSD", "start": "2020-01-01", "end": "2025-01-01"}
    r = await client.post("/api/v1/market-data/ingest-jobs", headers=trader.headers, json=body)
    assert r.json()["error"]["code"] == "range_too_large"
    r = await client.post(
        "/api/v1/market-data/ingest-jobs",
        headers=viewer.headers,
        json={"symbol": "XAUUSD", "start": "2024-01-01", "end": "2024-01-02"},
    )
    assert r.status_code == 403
    today = datetime.now(UTC).date()
    r = await client.post(
        "/api/v1/market-data/ingest-jobs",
        headers=trader.headers,
        json={"symbol": "XAUUSD", "start": str(today), "end": str(today + timedelta(days=3))},
    )
    assert r.json()["error"]["code"] == "invalid_range"  # today/future is never complete


async def test_cancel_pending_job(client, trader) -> None:  # type: ignore[no-untyped-def]
    r = await client.post(
        "/api/v1/market-data/ingest-jobs",
        headers=trader.headers,
        json={"symbol": "XAGUSD", "start": "2024-03-04", "end": "2024-03-05"},
    )
    r = await client.post(f"/api/v1/market-data/ingest-jobs/{r.json()['id']}/cancel", headers=trader.headers)
    assert r.json()["status"] == "cancelled"


async def test_claim_uses_skip_locked_queue(db, client, trader) -> None:  # type: ignore[no-untyped-def]
    await client.post(
        "/api/v1/market-data/ingest-jobs",
        headers=trader.headers,
        json={"symbol": "XAGUSD", "start": "2024-03-11", "end": "2024-03-11"},
    )
    async with db.sessionmaker() as a, db.sessionmaker() as b:
        first = await ingest.claim_next_job(a)
        second = await ingest.claim_next_job(b)
    assert first is not None and first != second


async def test_market_data_health_lists_instruments(client, viewer) -> None:  # type: ignore[no-untyped-def]
    r = await client.get("/api/v1/market-data/health", headers=viewer.headers)
    statuses = {(h["symbol"], h["kind"]): h["status"] for h in r.json()}
    assert statuses[("XAUUSD", "historical")] == "historical_only"
    assert ("USDJPY", "none") in statuses
