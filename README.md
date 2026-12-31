# Averiqo

A disciplined, explainable, risk-controlled trading platform for XAUUSD, metals, crypto, index CFDs, oil and major FX pairs.

Averiqo is built as a set of deterministic engines (data, analysis, decision, risk, execution) with AI in an advisory role. It is not an AI that places trades on predictions. Capital preservation, execution reliability and evidence come first. Live trading is disabled by default and needs several independent gates before it can be turned on.

> **Status: Phase 2 of 10 (market analysis engine).** Phase 1 covers the platform architecture, the database, authentication and security, market data, the read-only broker bridge and the dashboard. Phase 2 adds the point-in-time analysis engine: indicators, market structure, regime, multi-timeframe alignment, snapshots, the Multi-Timeframe page and chart overlays. **No component can place, modify or close orders yet.** Pages for later phases say so explicitly. They never show sample, mock or simulated numbers.

## What works today

| Area | Implemented |
| --- | --- |
| Security | Argon2id passwords, short-lived JWT access tokens, rotating refresh tokens with reuse detection (HttpOnly, SameSite=Strict cookie), TOTP MFA, MFA step-up for sensitive actions, RBAC (viewer < trader < admin), account lockout and rate limits |
| Audit | Append-only, SHA-256 hash-chained audit log. Database triggers reject UPDATE, DELETE and TRUNCATE. Chain verification runs from the UI or the CLI |
| Safety controls | Operating modes `analysis → paper → demo_autonomous → live_autonomous`, gated on implemented engines. `ALLOW_LIVE_TRADING=false` by default. Always-visible emergency stop. Resuming needs admin + MFA |
| Instruments | Registry of all 11 instruments with contract specs, market-hours templates, day boundaries, correlation groups, data-source mappings and broker symbol aliases (e.g. `XAUUSDm` on Exness) |
| Market data | Dukascopy historical import (minute candles, optional spread), aggregation to M5–W1, per-day coverage tracking, point-in-time (`as_of`) queries that prevent look-ahead, freshness monitoring, live quote cache |
| Analysis | Point-in-time engine on closed candles: EMA/RSI/ATR/ADX/MACD/Bollinger/VWAP/pivots, swings, BOS/CHoCH, order blocks, fair value gaps, liquidity and sweeps, equal highs/lows, MSNR levels, premium/discount, regime and W1→M1 alignment. No-repaint and look-ahead tests, immutable snapshots with re-verification |
| Broker | Read-only MT5 bridge (Windows service) and backend client: health, account, symbol specs, quotes, positions, orders and deals. Demo/real environment mismatch is detected and blocked |
| TradingView | Webhook intake with passphrase and IP allowlist. Alerts are stored as **untrusted** signals and never executed |
| Dashboard | Terminal-style Next.js UI: overview, market terminal (Lightweight Charts with analysis overlays), multi-timeframe analysis, brokers, market data, instruments, settings (modes, MFA, users, display time zone), audit log, read-only positions/orders/history, and honest placeholders for the remaining modules |

## Repository layout

```
backend/         FastAPI modular monolith (Python 3.13): API, worker, CLI, migrations, tests
bridge/mt5/      Read-only MT5 bridge for the Windows host that runs MetaTrader 5
frontend/        Next.js dashboard (TypeScript, Tailwind, Lightweight Charts)
deploy/          Caddy reverse-proxy configuration
docs/            Architecture, database, environment, integrations, roadmap, operations
docker-compose.yml
```

## Quick start (local development)

Prerequisites: Python 3.13, Node.js 22, PostgreSQL 16 (TimescaleDB optional), Redis 7.

```bash
# backend
cd backend
python3.13 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.lock && pip install --no-deps -e .
# backend/.env is read automatically by the API, worker and CLI (git-ignored)
{
  echo "DATABASE_URL=postgresql+asyncpg://averiqo:averiqo@localhost:5432/averiqo"
  echo "JWT_SECRET=$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
  echo "CREDENTIALS_ENCRYPTION_KEYS=$(averiqo generate-key --id k1)"
} > .env
averiqo migrate && averiqo seed
averiqo create-admin --email you@example.com      # prompts for a password
averiqo api                                        # http://127.0.0.1:8000
averiqo worker                                     # second terminal: imports, broker polling

# dashboard
cd ../frontend && npm ci && npm run dev             # http://localhost:3000
```

Sign in, then go to **System Settings → Security** and enable MFA. Every sensitive action requires it. Import some history under **Market Data** and open the **Market Terminal**.

See [docs/INSTALLATION.md](docs/INSTALLATION.md) for details and [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for the Docker Compose production setup and the Windows MT5 bridge.

## Tests

```bash
cd backend && pytest -q                 # unit + integration (needs PostgreSQL and Redis)
cd bridge/mt5 && pytest -q              # bridge, with a fake MT5 gateway
cd frontend && npm run lint && npm run build && npm run typecheck
```

Integration tests run against a real PostgreSQL and Redis. Where tests need market data they use small **synthetic** fixtures, and those fixtures are labelled synthetic in the code. No test data reaches the application database.

## Documentation

- [Architecture](docs/ARCHITECTURE.md): modules, data flow, security model, trading-safety design
- [Analysis engine](docs/ANALYSIS_ENGINE.md): exact indicator, structure, regime and alignment definitions, plus the no-repaint guarantees
- [Database](docs/DATABASE.md): current schema and tables planned for later phases
- [Environment variables](docs/ENVIRONMENT.md)
- [External integrations and blockers](docs/EXTERNAL_INTEGRATIONS.md): what MT5/Exness, TradingView, Dukascopy and news providers can and cannot do
- [Strategy and risk rules](docs/STRATEGY_AND_RISK_RULES.md)
- [Failure scenarios](docs/FAILURE_SCENARIOS.md)
- [Roadmap](docs/ROADMAP.md)
- [API reference](docs/API.md)
- [Changelog](CHANGELOG.md)

## Risk notice

Trading leveraged products such as CFDs, FX and crypto carries a high risk of losing money. This software guarantees no profit. No performance figure is shown unless it comes from real recorded results. Test any configuration on demo accounts before considering live use, and enable live trading only after you have reviewed the code and the risks yourself.
