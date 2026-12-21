# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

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
