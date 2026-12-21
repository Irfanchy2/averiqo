# Installation (development)

## Prerequisites

- Python **3.13**
- Node.js **22** and npm
- PostgreSQL **16**. TimescaleDB is optional locally; the migration creates hypertables only if the extension is available
- Redis **7**. Optional: without it the API uses in-memory rate limits and live quotes are unavailable

A quick way to get the databases is `docker compose up -d db redis` from the repository root (after creating `.env` from `.env.example`). Otherwise, install them natively:

```bash
sudo -u postgres psql -c "CREATE ROLE averiqo LOGIN PASSWORD 'averiqo' CREATEDB;"
sudo -u postgres psql -c "CREATE DATABASE averiqo OWNER averiqo;"
```

`CREATEDB` lets the integration tests drop and recreate `averiqo_test`.

## Backend

```bash
cd backend
python3.13 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.lock
pip install --no-deps -e .
```

Create `backend/.env`. It is git-ignored and read by the API, worker and CLI:

```bash
{
  echo "ENVIRONMENT=development"
  echo "DATABASE_URL=postgresql+asyncpg://averiqo:averiqo@localhost:5432/averiqo"
  echo "REDIS_URL=redis://localhost:6379/0"
  echo "JWT_SECRET=$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
  echo "CREDENTIALS_ENCRYPTION_KEYS=$(averiqo generate-key --id k1)"
  echo "TRADINGVIEW_ALLOWED_IPS="
} > .env
```

Initialise the database and create the first administrator:

```bash
averiqo migrate                                  # apply migrations
averiqo seed                                     # add missing default instruments (never overwrites)
averiqo create-admin --email you@example.com     # prompts for a password (12+ chars, 3 classes)
```

Run the services:

```bash
averiqo api        # http://127.0.0.1:8000, OpenAPI docs at /docs (disabled in production)
averiqo worker     # separate terminal: ingest queue, broker heartbeats, quote polling
```

Import history, either from the dashboard (**Market Data → Import history**, processed by the worker) or directly:

```bash
averiqo ingest --symbol XAUUSD --start 2025-12-01 --end 2025-12-12 --run
```

## Dashboard

```bash
cd frontend
npm ci
cp .env.example .env.local     # defaults point at http://127.0.0.1:8000
npm run dev                    # http://localhost:3000
```

`/api/*` and `/ws/*` are proxied to the backend by Next rewrites, so the browser stays same-origin.

## First steps in the UI

1. Sign in with the admin account.
2. **System Settings → Security → Set up MFA.** Sensitive actions (broker credentials, user management, mode escalation, resume) need it.
3. **System Settings → Preferences:** pick the display time zone (default Asia/Dubai).
4. **Market Data:** queue an import, then open **Market Terminal**.
5. **Broker Connections:** add your MT5 bridge (see [DEPLOYMENT.md](DEPLOYMENT.md#mt5-bridge-windows)).

## Tests and checks

```bash
cd backend
ruff check src tests migrations && ruff format --check src tests migrations
mypy src
pytest -q                       # needs PostgreSQL + Redis; uses TEST_DATABASE_URL (…/averiqo_test)

cd ../bridge/mt5 && pip install -e ".[dev]" && pytest -q

cd ../../frontend && npm run lint && npm run build && npm run typecheck
```
