# Architecture

## Principles

1. **Deterministic engines decide, AI advises.** Analysis, scoring, risk and execution are rule-based and testable. AI models summarize evidence, propose and explain. They never hold broker credentials, and they never bypass the risk engine.
2. **Fail closed.** If market data is stale, the broker link is down or the risk engine is unavailable, new trades are blocked. Safety switches only ever make the system *more* restrictive without authentication.
3. **Evidence over prediction.** Every decision will be stored with the data snapshot it used. Results are never fabricated: pages for unbuilt modules show nothing rather than sample numbers.
4. **UTC everywhere internally.** Timestamps are stored and processed in UTC. The display time zone is a per-user preference, defaulting to Asia/Dubai.
5. **Modular monolith.** One deployable backend with strict module boundaries. It is simpler to operate and audit than microservices, and a module can still be extracted later if load requires it.

## System overview

```
                     ┌──────────────────────────── Linux VPS (docker compose) ──────────────────────────────┐
 Browser ──HTTPS──▶  │ Caddy ──/──────▶ web (Next.js dashboard)                                              │
                     │       ──/api,/ws▶ api (FastAPI) ──▶ PostgreSQL + TimescaleDB                          │
 TradingView ─HTTPS─▶│                          │          ──▶ Redis (quote cache, rate limits)               │
   (webhooks)        │                          │                                                             │
                     │                   worker (ingest queue, broker heartbeat, quote polling)               │
                     └──────────────────────────┼───────────────────────────────────────────────────────────┘
                                                │ HTTP + bearer token over a private network (WireGuard/VPN)
                     ┌──────────────── Windows host ────────────────┐
                     │ averiqo-mt5-bridge (read-only) ── MetaTrader5 │──▶ Broker (e.g. Exness MT5 server)
                     └───────────────────────────────────────────────┘
 Dukascopy datafeed ◀── worker (historical candles, HTTPS)
```

- **api**: REST under `/api/v1`, plus the WebSocket stream `/ws/stream` (status snapshots and quotes).
- **worker**: runs ingest jobs from a durable PostgreSQL queue (`FOR UPDATE SKIP LOCKED`), recovers stale jobs, polls broker heartbeats and account snapshots, and caches live quotes in Redis.
- **MT5 bridge**: the official `MetaTrader5` Python package runs only on Windows next to a logged-in terminal. The bridge wraps it as a small, token-protected HTTP service. In Phase 1 it is **read-only** and exposes no endpoint that can trade.

## Backend modules (`backend/src/averiqo/`)

| Module | Responsibility | Phase |
| --- | --- | --- |
| `config.py` | Typed settings from env. Production start is refused on unsafe config | 1 |
| `core/security` | Argon2id passwords, JWT, TOTP with replay protection, AES-256-GCM credential encryption with key rotation, rate limiters | 1 |
| `core/timeframes.py`, `core/sessions.py` | Candle alignment (UTC or New York 17:00 day boundary, DST-aware), candle completeness, trading sessions, kill zones, market-hours templates | 1 |
| `modules/auth` | Login, refresh rotation with reuse detection, MFA enrollment, step-up, users and RBAC | 1 |
| `modules/audit` | Append-only hash-chained audit log and chain verification | 1 |
| `modules/system` | Operating mode, capability gates, halt and resume | 1 |
| `modules/instruments` | Instrument registry and broker/data-source symbol mapping | 1 |
| `modules/marketdata` | Provider adapters (Dukascopy), ingestion queue, aggregation, coverage, point-in-time queries, feed health, quote cache | 1 |
| `modules/brokers` | Broker connections, the MT5 bridge client, symbol sync, account snapshots and P&L windows, read-only positions/orders/deals | 1 |
| `modules/webhooks` | TradingView alert intake (untrusted) | 1 |
| `modules/sessions` | Session clock API | 1 |
| `modules/analysis` | Indicators, market structure (swings, BOS/CHoCH, order blocks, FVGs, liquidity, MSNR), regime, MTF alignment, immutable snapshots. See [ANALYSIS_ENGINE.md](ANALYSIS_ENGINE.md) | 2 |
| `modules/decision`, `modules/strategies`, `modules/agents` | Setup score, BUY/SELL/WAIT/NO TRADE/CLOSE/MODIFY/EMERGENCY HALT decisions, strategy versions, AI reports | 3 |
| `modules/news` | Calendar, headlines, news-protection windows | 4 |
| `modules/risk` | Deterministic risk checks and position sizing | 5 |
| `modules/backtest` | Event-driven backtests with cost models | 6 |
| `modules/execution` | Paper (Phase 7) and broker (Phase 8) execution, trade management, reconciliation | 7–8 |
| `modules/performance`, `modules/notifications`, `modules/learning` | Analytics, alerts, controlled learning reviews | 9 |

Module rules: routers depend on services and services on repositories and models. Modules interact through service functions and typed schemas, never through each other's tables. Every state-changing service writes an audit record in the same transaction.

## Request security

- **Access token**: HS256 JWT, 15 minutes, held only in browser memory.
- **Refresh token**: opaque random value, stored server-side only as a SHA-256 hash. It is sent as an HttpOnly, `SameSite=Strict`, `Secure` (in production) cookie scoped to `/api/v1/auth`, and rotated on every use. Reusing a rotated token revokes the whole session family.
- **Step-up**: sensitive actions require a 5-minute step-up token obtained with password + TOTP. These are escalating the mode, resuming after a halt, broker credentials, user administration, instrument edits and disabling MFA.
- **RBAC**: `viewer` reads. `trader` operates, imports data, halts and de-escalates. `admin` configures, escalates and resumes.
- **Rate limits and lockout**: per-IP and per-account login limits, with lockout after repeated failures. Redis-backed, falling back to in-memory.
- **Headers and limits**: request size limit, request ids, HSTS in production, and frame/content-type/referrer/permissions headers on both the API and the dashboard. API docs are disabled in production.
- **Secrets**: broker bridge tokens and TOTP secrets are encrypted with AES-256-GCM, bound to their record by associated data, and tagged with a key id for rotation. They are never returned by the API, and structured logs redact secret-like keys.
- **WebSocket**: the access token is sent as the first message, never in the URL. Handshakes from browser origins outside `CORS_ORIGINS` are refused.

## Trading safety design

- **Operating modes**, from least to most autonomous: `analysis`, `paper`, `demo_autonomous`, `live_autonomous`.
  - Escalating requires an admin, MFA step-up, a reason, and every component the target mode needs to be implemented (see `modules/system/capabilities.py`).
  - Live additionally requires `ALLOW_LIVE_TRADING=true` on the server and the typed phrase `ENABLE LIVE TRADING`.
  - De-escalation never needs step-up.
- **Halt**: any trader can halt instantly. Resuming needs an admin with MFA. Every change is audited.
- **Environment check**: a broker connection declared `demo` that reports a real account (or the reverse) is put into `error` and cannot be used.
- **Untrusted inputs**: TradingView alerts and (later) news or social text are stored as data with their source. They cannot change permissions, risk settings or system behaviour, whatever they contain.
- **AI isolation** (from Phase 3): agents receive read-only, structured context and return structured proposals. Only the execution module, after a risk-engine approval, can reach the bridge's (future) trading endpoints, and the bridge token is decrypted only inside that module.

## Market data design

- **Ingestion**: providers implement small protocols (`HistoricalBarProvider`, `HistoricalTickProvider`, `LiveQuoteProvider`) in `modules/marketdata/providers/base.py`.
- **Dukascopy**: fetched one UTC day at a time. Prices are decoded with a per-instrument point divisor and rejected if they fall outside the instrument's sanity range. Days are committed individually, and a retried job skips days already covered.
- **Aggregation**: M1 is aggregated to M5–W1 using each instrument's day boundary.
- **Completeness**: an aggregated candle is *complete* only if its period has closed **and** every UTC day it spans is covered. A candle over missing data is never presented as final.
- **No look-ahead**: `GET /market-data/candles?as_of=…` returns only candles that had closed by `as_of`. The analysis engine reads only through this path, with `only_complete=true`. Backtests will too.
- **Freshness**: a live quote is stale after 15 s while the market is open. Stale or missing data blocks trading in modes that trade.

## Analysis engine

- **Pure core**: `indicators.py`, `structure.py`, `regime.py`, `engine.py` and `mtf.py` are numpy functions with no I/O, clock or randomness. `service.py` loads candles point-in-time and `router.py` serves them.
- **Knowable time**: every structure event and lifecycle fact carries the close time of the candle that made it knowable, and `StructureEvents.as_of(t)` reconstructs what was known at `t`. Tests assert that analysing a prefix equals clipping the full result.
- **Provenance**: every response includes the engine version, a parameter hash and a SHA-256 fingerprint of the input candles. Snapshots add a result hash and can be re-verified at any time.
- **Not a decision**: the engine never reads or changes modes, risk settings or orders. `analysis_engine` stays out of the implemented components until Phase 3 completes it, so no trading mode unlocks on it.

## Frontend (`frontend/`)

- **Stack**: Next.js App Router, TypeScript (strict), Tailwind v4, hand-written shadcn-style primitives (Radix), TanStack Query, Lightweight Charts, IBM Plex fonts.
- **Backend access**: the browser talks only to its own origin. `/api/*` and `/ws/*` are proxied, by Caddy in production or by Next rewrites in development. No secret or API key ever reaches the browser.
- **Pages**: overview, market terminal (with analysis overlays), multi-timeframe analysis, broker connections, market data, instruments, system settings, audit logs, active positions, pending orders and trading history are functional. The remaining modules show what they will do, what they depend on and what blocks them.

## Folder structure

```
backend/
  src/averiqo/
    api/            deps (auth, RBAC, step-up), rate limiting, WebSocket stream
    core/           errors, time, timeframes, sessions, security/
    db/             base, session, model registry
    modules/        auth, audit, system, instruments, marketdata, brokers, webhooks, sessions
    workers/        background worker loops
    cli.py, main.py
  migrations/       Alembic (async)
  tests/unit, tests/integration
bridge/mt5/
  averiqo_mt5_bridge/  config, gateway (MT5 wrapper and server clock), app
  tests/
frontend/src/
  app/(app)/        authenticated pages; app/login
  components/       ui/, shell/, chart/
  lib/              api client, auth, step-up, stream, queries, formatting
deploy/Caddyfile
docs/
```
