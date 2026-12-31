# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [0.2.0] - 2026-12-31

Phase 2 (market analysis engine). The engine describes the market. It does not decide or trade, and no trading mode unlocks in this release.

### Added

**Analysis engine** (`modules/analysis`, engine version 0.2.0)
- Indicators on closed candles: SMA, EMA, Wilder RMA, RSI, ATR, DMI/ADX, MACD, Bollinger Bands, VWAP anchored per trading day (intraday) or week (D1), and classic, Fibonacci and Camarilla pivots from completed D1/W1 candles.
- Market structure, with every term defined precisely:
  - Fractal swings, with sweep vs run decided by the close.
  - BOS and CHoCH on candle closes.
  - Order blocks with mitigation and invalidation.
  - Fair value gaps with consequent encroachment and fill tracking.
  - Equal highs and lows, buy-side and sell-side liquidity, MSNR A/V levels (fresh, tested, broken), and the dealing range with premium, discount and equilibrium.
- Every event records when it became knowable (`confirmed_at` and lifecycle timestamps), so the state at any past time can be reconstructed exactly.
- Regime classification with reasons: trending up or down, ranging, high volatility, illiquid, transitional, insufficient data.
- Bias per timeframe (structure plus EMA), and weighted W1 → M1 alignment that excludes timeframes without enough data instead of estimating them.
- Analysis API: `GET /analysis/engine`, `/analysis/mtf` and `/analysis/timeframe`, all point-in-time through `as_of`. Responses carry the engine version, a parameter hash and a SHA-256 fingerprint of the input candles. Stale and missing data is reported as warnings.
- Analysis snapshots (migration `0002`): immutable stored results with an input fingerprint and result hash. Verification reports `reproduced`, `input_changed`, `engine_changed` or `repainted`. Creating one is audited.

**Dashboard**
- Multi-Timeframe Analysis page:
  - Live or point-in-time view, with the alignment score and data warnings.
  - Alignment matrix (status, bias, structure, EMA, regime, zone, last break, RSI, ADX).
  - Per-timeframe regime reasons, live levels and indicators.
  - Pivot table, and snapshots with Verify.
- Market Terminal overlays: EMA 20/50/200, Bollinger, VWAP, BOS/CHoCH, order blocks, fair value gaps, liquidity and sweeps, MSNR levels and D1 pivots. The analysis panel replaces the earlier placeholder.

**Quality and docs**
- 86 new tests:
  - Hand-worked and independent reference values for every indicator, and hand-labelled structure fixtures.
  - No-repaint tests at many cut points, look-ahead tests that rewrite future candles in memory and in PostgreSQL, and determinism tests.
  - Snapshot lifecycle and permission tests.
- New `docs/ANALYSIS_ENGINE.md`. Architecture, database, API and roadmap documentation updated.

### Changed
- The `indicator_values`, `structure_events` and `market_regimes` tables planned for Phase 2 were not created. The analysis is computed on demand from candles, and snapshots store results that must be kept.

## [0.1.0] - 2026-12-21

Phase 1 (foundation). No component can place, modify or close orders in this release.

### Added

**Backend**
- FastAPI modular monolith, PostgreSQL schema with migration `0001`, TimescaleDB hypertables for `candles` and `ticks` when the extension is available.
- Authentication and access control:
  - Argon2id passwords with a password policy.
  - JWT access tokens, and rotating refresh tokens with reuse detection held in an HttpOnly, SameSite=Strict cookie.
  - TOTP MFA with replay protection, and step-up confirmation for sensitive actions.
  - RBAC (viewer, trader, admin), login rate limits and account lockout.
- Append-only, SHA-256 hash-chained audit log. Database triggers block UPDATE, DELETE and TRUNCATE, and chain verification runs via the API and CLI.
- Operating modes (`analysis`, `paper`, `demo_autonomous`, `live_autonomous`):
  - Capability gates: modes stay locked until their engines exist.
  - `ALLOW_LIVE_TRADING=false` by default.
  - Typed confirmation for live, emergency halt, and admin + MFA resume.
- Instrument registry: XAUUSD, XAGUSD, BTCUSD, ETHUSD, US100, US30, US500, USOIL, EURUSD, GBPUSD, USDJPY, with broker symbol aliases.
- Time model: UTC storage, DST-aware UTC / New York close day boundaries, trading sessions and kill zones, market-hours templates.
- Market data:
  - Provider interfaces, and Dukascopy historical import with paced requests, retries, a price sanity check and per-day coverage.
  - Aggregation to M5–W1, candle completeness, and point-in-time (`as_of`) queries.
  - Feed freshness monitoring and a live quote cache.
- Read-only MT5 bridge client:
  - Account, symbol specs, quotes, positions, orders and deals.
  - Demo/live environment mismatch detection.
  - Account snapshots with daily, weekly and monthly P&L and drawdown.
- TradingView webhook intake (passphrase, IP allowlist, size limit). Alerts are stored as untrusted data and never executed.
- Authenticated WebSocket stream for status and quotes, with an origin allowlist.
- Encrypted credential storage (AES-256-GCM with key ids for rotation), and structured logging with secret redaction.
- CLI: `migrate`, `seed`, `create-admin`, `generate-key`, `ingest`, `verify-audit`, `api`, `worker`.
- `DEFAULT_DISPLAY_TIMEZONE` (default `Asia/Dubai`) for new users.

**MT5 bridge**
- Read-only Windows bridge service (`bridge/mt5`) with bearer-token auth, an IP allowlist and server-clock to UTC conversion.

**Dashboard**
- Next.js dashboard: login with MFA, and an app shell with an always-visible emergency stop, mode badge, stream and broker status, and UTC plus display-zone clocks.
- Overview and the Market Terminal (Lightweight Charts, M1–W1, forming candle drawn in grey, tick-volume pane).
- Broker Connections, Market Data (imports with retry), Instruments, System Settings (modes, MFA, password, preferences, users) and Audit Logs.
- Read-only Active Positions, Pending Orders and Trading History.
- Roadmap placeholders that never show simulated data.

**Operations and quality**
- Docker Compose deployment (TimescaleDB, Redis, API, worker, dashboard, Caddy with automatic TLS).
- GitHub Actions CI covering backend lint, types, tests and migration round trip, bridge tests, frontend lint/build/typecheck, and image builds.
- Unit and integration tests against real PostgreSQL and Redis, using synthetic market-data fixtures labelled as such.
- Documentation: architecture, database, environment, integrations and blockers, strategy and risk rules, failure scenarios, roadmap, installation, deployment, API.

### Fixed during development
- A failed or cancelled import now builds higher-timeframe candles for the days it did store, and a retry fetches only the missing days.
- The MT5 bridge no longer fails to start when optional `.env` values (such as `MT5_LOGIN=`) are left blank.
