# Roadmap

Each phase ends with acceptance tests that run in CI. A trading mode unlocks only when every component it needs is implemented and verified (`backend/src/averiqo/modules/system/capabilities.py`). The UI shows a phase badge (`P3`, `P4`, …) on every page that is not built yet.

| Phase | Name | Unlocks component | Status |
| --- | --- | --- | --- |
| 1 | Foundation | `market_data`, `auth_audit` | **Done** |
| 2 | Market analysis engine | `analysis_engine` (part 1) | **Done** |
| 3 | Decision engine, strategies and AI reports | `analysis_engine` (complete) | Next |
| 4 | News, calendar and news protection | `news_protection` | Planned (blocked on a data licence) |
| 5 | Risk engine and position sizing | `risk_engine` | Planned |
| 6 | Backtesting lab | `backtesting` | Planned |
| 7 | Paper trading and trade management | `paper_execution`, `trade_management` | Planned |
| 8 | Demo broker execution | `broker_execution` | Planned |
| 9 | Performance, notifications, controlled learning | (operational) | Planned |
| 10 | Live readiness review and hardening | `live_readiness_review` | Planned |

## Phase 1: Foundation (done)

- [x] Modular monolith backend, configuration with a production safety check, structured logging with secret redaction
- [x] PostgreSQL schema and Alembic migration, TimescaleDB hypertables when available
- [x] Authentication: Argon2id, JWT and rotating refresh tokens, TOTP MFA, step-up, RBAC, lockout and rate limits
- [x] Hash-chained, append-only audit log with DB-enforced immutability and verification
- [x] Operating modes with capability gates, halt and resume, live trading disabled by default
- [x] Instrument registry for all 11 instruments, with broker alias mapping
- [x] Time model: UTC storage, DST-aware day boundaries, sessions and kill zones, market-hours templates
- [x] Market data adapter interfaces. Dukascopy historical import with coverage tracking, aggregation, completeness and `as_of` queries
- [x] MT5 bridge (read-only) and backend client: account, symbols, quotes, positions, orders, deals. Account P&L windows and drawdown
- [x] TradingView webhook intake as untrusted data. WebSocket stream
- [x] Dashboard foundation: shell with emergency stop, overview, market terminal, brokers, data, instruments, settings, audit, read-only trading views
- [x] Tests (unit and integration on real PostgreSQL and Redis), CI, Docker Compose, documentation

## Phase 2: Market analysis engine (done)

- [x] Indicator library on stored candles: EMA/SMA, RSI, ATR, ADX/DMI, MACD, Bollinger, VWAP (anchored per trading day or week), classic/Fibonacci/Camarilla pivots. Vectorised, and every function tested against hand-worked values and independent references
- [x] Market structure: swings and sweeps, BOS/CHoCH, premium/discount, equal highs and lows, liquidity pools, order blocks, fair value gaps, MSNR levels. Each is defined precisely in code and [ANALYSIS_ENGINE.md](ANALYSIS_ENGINE.md), and computed only from **closed** candles
- [x] Multi-timeframe alignment W1 → M1 and regime classification (trending, ranging, high volatility, illiquid, transitional, insufficient data)
- [x] Analysis API, immutable snapshots with verification, Multi-Timeframe page and chart overlays

**Acceptance (met):** determinism tests; no-repaint tests on indicators, structure and the full engine, and through the API with data imported after `as_of`; look-ahead tests that rewrite future candles in memory and in the database.

**Deferred:** MSNR gap levels and QM patterns, OTE zones, breaker blocks, and a persistent indicator cache (see [DATABASE.md](DATABASE.md)).

## Phase 3: Decision engine, strategies and AI reports

**Milestones**
1. Versioned strategy definitions with a validator that rejects forbidden behaviours.
2. 0–100 setup score with an explicit component breakdown.
3. Decision engine returning `BUY`, `SELL`, `WAIT`, `NO TRADE`, `CLOSE`, `MODIFY` or `EMERGENCY HALT`, with reasons, always recorded in the decision journal.
4. AI agents (analyst, risk critic, report writer) that receive structured read-only context and return structured outputs. Model and prompt versions are recorded. Agents have no credentials.
5. AI Market Analysis, Trade Opportunities, Strategy Builder and Decision Journal pages.

**Acceptance:**
- Decisions are reproducible from the stored snapshot.
- Prompt-injection tests: hostile text in alerts or news cannot change a decision's permissions or limits.

## Phase 4: News, calendar and news protection

**Blocker:** licensed calendar and news API (see [EXTERNAL_INTEGRATIONS.md](EXTERNAL_INTEGRATIONS.md)).

**Milestones**
1. Provider adapters and storage.
2. Instrument/currency mapping.
3. Protection windows around high-impact events.
4. Holiday calendar.
5. Untrusted-text pipeline.

**Acceptance:** entries are blocked inside protection windows, and the system fails closed when the calendar is stale.

## Phase 5: Risk engine and position sizing

**Milestones**
1. Implement every rule in [STRATEGY_AND_RISK_RULES.md](STRATEGY_AND_RISK_RULES.md) deterministically.
2. Sizing from equity, stop distance and broker tick value and contract size.
3. Exposure and correlation limits.
4. Daily, weekly and monthly loss limits with automatic halt.
5. Risk Center page.

**Acceptance:** property-based tests show limits are never exceeded and sizes are never increased after losses; every rejection carries reasons.

## Phase 6: Backtesting lab

**Milestones**
1. Event-driven engine using `as_of` data.
2. Spread, commission, swap and slippage models.
3. Walk-forward and out-of-sample validation, and parameter-stability reports.
4. Reproducible runs (code version, data hash, seed).

**Acceptance:**
- A known strategy on synthetic data gives a hand-computed result.
- No look-ahead.
- Reports come only from stored runs.

## Phase 7: Paper trading and trade management

**Milestones**
1. Paper execution against live broker quotes, with realistic fills.
2. Trade management: break-even, partial close, trailing stop, time exit. Stops can only be tightened.
3. Paper results are always labelled as paper.

**Acceptance:** two weeks of continuous paper operation without unhandled errors; all decisions reconciled.

## Phase 8: Demo broker execution

**Milestones**
1. Bridge order endpoints behind their own switch, with idempotency keys.
2. Pre-trade risk approval token required by the bridge.
3. Order and position reconciliation, and handling of partial fills, requotes and rejections.
4. Demo accounts only: the environment check is enforced.

**Acceptance:** fault-injection tests (bridge down, timeouts, duplicate submits, stale quotes) all fail closed.

## Phase 9: Performance, notifications, controlled learning

**Milestones**
1. Analytics from real deals and decisions.
2. Email and Telegram alerts.
3. Learning reviews that propose parameter changes as new strategy versions, which a human must approve. No self-modifying live behaviour.

## Phase 10: Live readiness review and hardening

**Milestones**
1. Security review and penetration test.
2. Backup and restore drills.
3. Operational runbooks.
4. A minimum demo track record defined in advance.
5. Small-size live pilot with tight limits.

Live autonomous mode stays impossible until this phase's checklist is signed off and `ALLOW_LIVE_TRADING=true` is set deliberately.
