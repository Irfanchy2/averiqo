# Database

PostgreSQL 16, with TimescaleDB when it is available. Migrations live in `backend/migrations` (Alembic, async) and are applied with `averiqo migrate`. Every timestamp is `timestamptz` in UTC.

If the `timescaledb` extension is installable (the `timescale/timescaledb` image), migration `0001` turns `candles` (30-day chunks) and `ticks` (1-day chunks) into hypertables. On plain PostgreSQL they stay ordinary tables with the same keys, so the application code is identical.

**Data safety:** migrations never drop or rewrite existing market, audit or trading data in an upgrade. Downgrades exist for development only. The audit log has database-level protection, described below.

## Phase 1 tables

### Identity and security

| Table | Key | Purpose |
| --- | --- | --- |
| `users` | `id` uuid | Email, Argon2id hash, role (`viewer`/`trader`/`admin`), `display_timezone`, MFA state (secret encrypted, `mfa_last_used_step` for replay protection), lockout counters |
| `refresh_tokens` | `id` uuid | SHA-256 of each refresh token, `family_id` for rotation and reuse detection, expiry and revocation |

### Audit

| Table | Key | Purpose |
| --- | --- | --- |
| `audit_log` | `id` bigint | Actor, action, entity, outcome (`success`/`denied`/`failure`), IP, JSON details, `prev_hash`, `hash` |

Each row's `hash` is SHA-256 over the canonical JSON of the row plus the previous row's hash. Inserts are serialized with an advisory lock. The triggers `audit_log_no_update_delete` and `audit_log_no_truncate` raise on UPDATE, DELETE and TRUNCATE, so even the application role cannot rewrite history. `averiqo verify-audit` and `GET /api/v1/audit/verify` recompute the chain.

### Platform state

| Table | Key | Purpose |
| --- | --- | --- |
| `system_state` | `id` = 1 | Singleton holding the operating mode, halt flag and reason, who changed them, and an optimistic-lock `version` |
| `instruments` | `id`, unique `symbol` | Contract spec, `market_hours` template, `day_boundary` (`UTC` / `NY_CLOSE`), correlation group, `data_source_symbols` (e.g. Dukascopy symbol, point divisor, sanity range), `broker_symbol_aliases` |

### Market data

| Table | Key | Purpose |
| --- | --- | --- |
| `candles` | (`instrument_id`, `source`, `timeframe`, `ts`) | OHLC, tick volume, average spread, `is_complete`, `ingested_at`. `ts` is the candle open time in UTC |
| `ticks` | (`instrument_id`, `source`, `ts`, `seq`) | Bid/ask with volumes, for tick-level research and backtests |
| `data_coverage` | (`instrument_id`, `source`, `day`) | One row per fetched UTC day: bar count and note (`no_data`, `closed_reference_hours`). Drives candle completeness and lets retries skip work |
| `ingest_jobs` | `id` uuid | Durable job queue: range, options, status (`pending`, `running`, `cancel_requested`, `succeeded`, `failed`, `cancelled`), progress JSON, error, attempts |

### Brokers and external inputs

| Table | Key | Purpose |
| --- | --- | --- |
| `broker_connections` | `id` uuid | Bridge URL, **encrypted** bridge token, declared environment (`demo`/`live`), status and heartbeat, latency, reported account login/server/currency/trade mode |
| `broker_symbols` | `id` | Symbol specs synced from the terminal (digits, tick size and value, contract size, volume limits, stops and freeze levels, swaps, spread, trade mode) and mapping to `instruments` |
| `account_snapshots` | `id`, index (`broker_connection_id`, `ts`) | Balance, equity, margin, free margin, margin level and floating P&L over time. Used for daily, weekly and monthly P&L and drawdown |
| `tradingview_alerts` | `id` | Raw alert payload (passphrase removed), source IP, status. **Untrusted data** |

## Phase 2 tables

Migration `0002` adds one table and changes nothing in the Phase 1 tables.

| Table | Key | Purpose |
| --- | --- | --- |
| `analysis_snapshots` | `id` uuid, index (`instrument_id`, `as_of`) | Frozen multi-timeframe result: source, `as_of`, engine version, parameters and their hash, SHA-256 `input_fingerprint` of every candle used, the result JSON and its SHA-256 `result_hash`, note, creator. The trigger `analysis_snapshots_no_update` rejects UPDATE. `instrument_id` is `ON DELETE RESTRICT` |

Indicators and structure events are computed on demand from stored candles, which takes about 20 ms per timeframe over 600 candles. They are not cached in tables. The `indicator_values`, `structure_events` and `market_regimes` tables planned for Phase 2 were therefore not created. A snapshot stores the exact result whenever one must be kept, for example as the input to a decision. A cache will be added only if measurements call for it, and it will be keyed by engine version and parameter hash.

## Planned tables (later phases)

These are design targets. They will be added by new migrations, without altering existing data.

| Phase | Table | Purpose |
| --- | --- | --- |
| 3 | `strategies`, `strategy_versions` | Immutable versioned strategy definitions and parameters |
| 3 | `setups` | Candidate setups with score breakdown, entry, stop, targets and invalidation |
| 3 | `decisions` | Every decision (BUY/SELL/WAIT/NO TRADE/CLOSE/MODIFY/EMERGENCY HALT) with its inputs snapshot, reasoning and model/agent provenance |
| 3 | `ai_reports` | Generated trade reports linked to setups and decisions |
| 4 | `economic_events`, `news_items` | Calendar events (forecast, previous, actual) and headlines with source, tags and sentiment. Text is stored as untrusted data |
| 5 | `risk_policies`, `risk_checks` | Versioned limits, and the result of every pre-trade check with reasons |
| 6 | `backtest_runs`, `backtest_trades`, `backtest_metrics` | Reproducible runs: code version, data range, cost model, seed, results |
| 7–8 | `orders`, `order_events`, `fills`, `positions`, `position_events` | Paper and broker orders with full lifecycle, broker tickets, slippage, and reconciliation against MT5 |
| 9 | `performance_daily`, `notifications`, `notification_deliveries`, `learning_reviews` | Analytics roll-ups, alert routing and delivery log, and human-approved learning changes |

## Retention and backups

- Market data can be large: XAUUSD M1 is about 360k rows a year. TimescaleDB compression on chunks older than 90 days is recommended and planned as an operational migration.
- The audit log is retained indefinitely.
- Back up with `pg_dump` (or continuous WAL archiving) at least daily, and test restores. See [DEPLOYMENT.md](DEPLOYMENT.md).
