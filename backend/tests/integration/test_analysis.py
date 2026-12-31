"""Analysis API on real stored candles: point-in-time loading, no-repaint when later data arrives,
look-ahead immunity on stored data, snapshots and their verification, permissions."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import numpy as np
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from averiqo.modules.marketdata import ingest
from averiqo.modules.marketdata.schemas import Bar

pytestmark = pytest.mark.integration

SYMBOL = "XAUUSD"
WEEK1 = ("2024-06-03", "2024-06-07")  # Mon..Fri
WEEK2 = ("2024-06-10", "2024-06-14")
AS_OF = datetime(2024, 6, 7, 12, 0, tzinfo=UTC)  # Friday midday, inside week 1


class RandomWalkProvider:
    """SYNTHETIC test data: a seeded random walk per day, deterministic for a given date."""

    source_name = "dukascopy"

    async def minute_bars_for_day(
        self, source_symbol: str, day: date, *, divisor: float, include_spread: bool
    ) -> list[Bar]:
        if day.weekday() >= 5:
            return []
        rng = np.random.default_rng(day.toordinal())
        start = datetime(day.year, day.month, day.day, tzinfo=UTC)
        price = 2300.0 + (day.toordinal() % 7) * 3
        bars = []
        for i in range(1440):
            o = price
            c = o + float(rng.normal(0, 0.4))
            h = max(o, c) + float(rng.exponential(0.15))
            lo = min(o, c) - float(rng.exponential(0.15))
            bars.append(Bar(start + timedelta(minutes=i), o, h, lo, c, float(rng.integers(20, 200)), 0.25))
            price = c
        return bars


async def _import(client, db, trader, start: str, end: str) -> None:  # type: ignore[no-untyped-def]
    r = await client.post(
        "/api/v1/market-data/ingest-jobs",
        headers=trader.headers,
        json={"symbol": SYMBOL, "start": start, "end": end},
    )
    assert r.status_code == 201, r.text
    job_id = r.json()["id"]
    async with db.sessionmaker() as s:
        await s.execute(text("UPDATE ingest_jobs SET status='running' WHERE id=:id"), {"id": job_id})
        await s.commit()
    assert await ingest.run_job(db.sessionmaker, job_id, RandomWalkProvider()) == "succeeded"


async def _mtf(client, user, as_of: datetime = AS_OF) -> dict:  # type: ignore[no-untyped-def]
    r = await client.get(
        "/api/v1/analysis/mtf", headers=user.headers, params={"symbol": SYMBOL, "as_of": as_of.isoformat()}
    )
    assert r.status_code == 200, r.text
    return r.json()


async def test_analysis_is_point_in_time_and_does_not_repaint(client, db, trader, viewer) -> None:  # type: ignore[no-untyped-def]
    await _import(client, db, trader, *WEEK1)
    before = await _mtf(client, viewer)

    assert before["as_of"].startswith("2024-06-07T12:00:00")
    by_tf = {t["timeframe"]: t for t in before["timeframes"]}
    for t in before["timeframes"]:
        known = t["analysis"]["known_at"]
        assert known is None or datetime.fromisoformat(known) <= AS_OF
    # M1: the last candle used opened 11:59 and closed exactly at as_of.
    assert by_tf["M1"]["analysis"]["known_at"].startswith("2024-06-07T12:00:00")
    assert by_tf["M1"]["status"] == "ok" and by_tf["M15"]["status"] == "ok"
    # Only four closed D1 candles exist before Friday midday: far too few to classify.
    assert by_tf["D1"]["status"] == "insufficient_data" and by_tf["D1"]["analysis"]["bars"] == 4
    assert by_tf["W1"]["status"] == "no_data"  # the only week is still open at as_of
    assert "W1" in before["alignment"]["missing"] and "M1" in before["alignment"]["used"]
    assert before["market_open"] is True and before["warnings"] == [
        "W1: no closed candles from dukascopy before as_of"
    ]
    assert [p["period"] for p in before["pivots"]] == ["D1"]
    assert before["pivots"][0]["based_on"].startswith("2024-06-06")  # Thursday: last completed day

    # Later data arrives (all of week 2, completing Friday, its D1 and week 1's W1 candle).
    await _import(client, db, trader, *WEEK2)
    after = await _mtf(client, viewer)
    assert after == before, "analysis at a fixed as_of changed after later data arrived (repaint)"

    later = await _mtf(client, viewer, datetime(2024, 6, 13, 12, tzinfo=UTC))
    assert later["input_fingerprint"] != before["input_fingerprint"]
    # Week 1's W1 candle spans Sunday 2 Jun .. Saturday 8 Jun; the weekend days were never imported,
    # so strict coverage keeps it incomplete and the analysis never uses it.
    assert {t["timeframe"]: t["status"] for t in later["timeframes"]}["W1"] == "no_data"


async def test_future_candles_cannot_influence_the_past(client, db, trader, viewer) -> None:  # type: ignore[no-untyped-def]
    """Look-ahead on stored data: rewriting every candle after as_of leaves the analysis unchanged."""
    await _import(client, db, trader, *WEEK1)
    await _import(client, db, trader, *WEEK2)
    as_of = datetime(2024, 6, 11, 15, 30, tzinfo=UTC)
    base = await _mtf(client, viewer, as_of)
    detail_params = {"symbol": SYMBOL, "timeframe": "M5", "as_of": as_of.isoformat()}
    detail = (
        await client.get("/api/v1/analysis/timeframe", headers=viewer.headers, params=detail_params)
    ).json()
    async with db.sessionmaker() as s:
        changed = await s.execute(
            text(
                "UPDATE candles SET open = open + 37, high = high + 40, low = low + 30, close = close + 35 "
                "WHERE instrument_id = (SELECT id FROM instruments WHERE symbol = :sym) AND ts >= :t"
            ),
            {"sym": SYMBOL, "t": as_of},
        )
        assert changed.rowcount > 1000
        await s.commit()
    assert await _mtf(client, viewer, as_of) == base
    again = (
        await client.get("/api/v1/analysis/timeframe", headers=viewer.headers, params=detail_params)
    ).json()
    assert again == detail
    # Restore the original data for the other tests.
    await _import(client, db, trader, "2024-06-11", "2024-06-14")


async def test_timeframe_detail_contract(client, db, trader, viewer) -> None:  # type: ignore[no-untyped-def]
    await _import(client, db, trader, *WEEK1)
    as_of = datetime(2024, 6, 5, 9, 7, 30, tzinfo=UTC)
    r = await client.get(
        "/api/v1/analysis/timeframe",
        headers=viewer.headers,
        params={"symbol": SYMBOL, "timeframe": "M15", "as_of": as_of.isoformat(), "lookback": 200},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["as_of"].startswith("2024-06-05T09:07:30")
    detail = body["detail"]
    candles = detail["candles"]
    assert len(candles) == 200 == detail["analysis"]["bars"]
    last_open = datetime.fromisoformat(candles[-1]["time"])
    assert last_open == datetime(2024, 6, 5, 8, 45, tzinfo=UTC)  # 09:00 candle is still open at 09:07:30
    for name, values in detail["series"].items():
        assert len(values) == 200, name
    events = detail["events"]
    assert events["swings"] and events["fair_value_gaps"]
    for group in events.values():
        for e in group:
            assert datetime.fromisoformat(e["confirmed_at"]) <= as_of
    engine = (await client.get("/api/v1/analysis/engine", headers=viewer.headers)).json()
    assert engine["timeframes"] == ["W1", "D1", "H4", "H1", "M15", "M5", "M1"]
    assert body["engine_version"] == engine["engine_version"]
    assert body["params_hash"] != engine["default_params_hash"]  # lookback 200 differs from default


async def test_snapshot_lifecycle_and_verification(client, db, trader, viewer) -> None:  # type: ignore[no-untyped-def]
    await _import(client, db, trader, *WEEK1)
    r = await client.post(
        "/api/v1/analysis/snapshots",
        headers=trader.headers,
        json={"symbol": SYMBOL, "as_of": AS_OF.isoformat(), "note": "pre-release check"},
    )
    assert r.status_code == 201, r.text
    snap = r.json()
    assert datetime.fromisoformat(snap["result"]["as_of"]) == datetime.fromisoformat(snap["as_of"]) == AS_OF
    assert snap["result"]["input_fingerprint"] == snap["input_fingerprint"]
    assert len(snap["result_hash"]) == 64 and snap["note"] == "pre-release check"

    listed = (
        await client.get("/api/v1/analysis/snapshots", headers=viewer.headers, params={"symbol": SYMBOL})
    ).json()
    assert snap["id"] in [s["id"] for s in listed]
    assert "result" not in listed[0]

    verify = (
        await client.post(f"/api/v1/analysis/snapshots/{snap['id']}/verify", headers=viewer.headers)
    ).json()
    assert verify["verdict"] == "reproduced" and verify["match"] is True

    # Later data does not disturb it.
    await _import(client, db, trader, *WEEK2)
    verify = (
        await client.post(f"/api/v1/analysis/snapshots/{snap['id']}/verify", headers=viewer.headers)
    ).json()
    assert verify["verdict"] == "reproduced"

    # A revision of a candle that was visible at as_of is reported as changed input, not a repaint.
    async with db.sessionmaker() as s:
        await s.execute(
            text(
                "UPDATE candles SET high = high + 1, close = close + 1 WHERE timeframe = 'M1' AND ts = :t "
                "AND instrument_id = (SELECT id FROM instruments WHERE symbol = :sym)"
            ),
            {"t": AS_OF - timedelta(minutes=5), "sym": SYMBOL},
        )
        await s.commit()
    verify = (
        await client.post(f"/api/v1/analysis/snapshots/{snap['id']}/verify", headers=viewer.headers)
    ).json()
    assert verify["verdict"] == "input_changed" and verify["match"] is False
    await _import(client, db, trader, "2024-06-07", "2024-06-07")  # restore

    # Snapshots are immutable evidence.
    async with db.sessionmaker() as s:
        with pytest.raises(DBAPIError, match="immutable"):
            await s.execute(
                text("UPDATE analysis_snapshots SET note = 'edited' WHERE id = :id"), {"id": snap["id"]}
            )
        await s.rollback()
        audit = (
            await s.execute(
                text(
                    "SELECT action FROM audit_log WHERE entity_type = 'analysis_snapshot' AND entity_id = :id"
                ),
                {"id": snap["id"]},
            )
        ).scalars()
        assert list(audit) == ["analysis.snapshot.create"]


async def test_analysis_permissions_and_errors(client, viewer) -> None:  # type: ignore[no-untyped-def]
    assert (await client.get("/api/v1/analysis/mtf", params={"symbol": SYMBOL})).status_code == 401
    r = await client.get("/api/v1/analysis/mtf", headers=viewer.headers, params={"symbol": "NOPE"})
    assert r.status_code == 404
    r = await client.post("/api/v1/analysis/snapshots", headers=viewer.headers, json={"symbol": SYMBOL})
    assert r.status_code == 403
    r = await client.get(
        "/api/v1/analysis/timeframe", headers=viewer.headers, params={"symbol": SYMBOL, "lookback": 5}
    )
    assert r.status_code == 422
    r = await client.get(
        "/api/v1/analysis/snapshots/00000000-0000-0000-0000-000000000000", headers=viewer.headers
    )
    assert r.status_code == 404


async def test_analysis_without_data_reports_no_data(client, viewer) -> None:  # type: ignore[no-untyped-def]
    r = await client.get(
        "/api/v1/analysis/mtf",
        headers=viewer.headers,
        params={"symbol": "USDJPY", "as_of": "2024-06-07T12:00:00Z"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert {t["status"] for t in body["timeframes"]} == {"no_data"}
    assert body["alignment"]["score"] is None and body["alignment"]["direction"] == "neutral"
    assert len(body["warnings"]) == 7
