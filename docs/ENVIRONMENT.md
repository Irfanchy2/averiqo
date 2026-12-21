# Environment variables

Every value is read from the process environment. The backend also reads a `.env` file in its working directory. Never commit real values: `.env` files are git-ignored. **REQUIRED** means the API refuses to start in `ENVIRONMENT=production` without it.

## Backend (API, worker, CLI)

### General

| Variable | Default | Description |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | `development`, `test` or `production`. Production enables the strict config check, HSTS and secure cookies, and disables the API docs |
| `LOG_LEVEL` | `INFO` | Python log level |
| `LOG_JSON` | `false` | JSON log lines (recommended in production). Secret-like keys are always redacted |
| `DEFAULT_DISPLAY_TIMEZONE` | `Asia/Dubai` | Initial display zone for new users (IANA name, validated). Storage is always UTC |

### Persistence

| Variable | Default | Description |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+asyncpg://averiqo:averiqo@localhost:5432/averiqo` | SQLAlchemy async URL |
| `DATABASE_POOL_SIZE` | `10` | Connection pool size per process |
| `REDIS_URL` | `redis://localhost:6379/0` | Quote cache and shared rate limits. If Redis is unreachable the API falls back to in-memory rate limiting and reports Redis as down in `/health` |

### HTTP

| Variable | Default | Description |
| --- | --- | --- |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated (or JSON list) dashboard origins. Also the WebSocket origin allowlist. `*` is rejected in production |
| `TRUSTED_PROXY_COUNT` | `0` | Number of reverse proxies whose `X-Forwarded-For` hop is trusted for the client IP (`1` behind the bundled Caddy) |
| `MAX_REQUEST_BODY_BYTES` | `1000000` | Larger requests get HTTP 413 |

### Authentication

| Variable | Default | Description |
| --- | --- | --- |
| `JWT_SECRET` | dev placeholder | **REQUIRED**: random, at least 32 characters. Rotating it signs everyone out |
| `JWT_ISSUER` | `averiqo` | `iss` claim |
| `ACCESS_TOKEN_TTL_SECONDS` | `900` | Access token lifetime |
| `REFRESH_TOKEN_TTL_SECONDS` | `604800` | Refresh session lifetime (7 days) |
| `STEP_UP_TOKEN_TTL_SECONDS` | `300` | Lifetime of a password + TOTP confirmation |
| `REFRESH_COOKIE_SECURE` | `false` | **REQUIRED `true`** in production (HTTPS only) |
| `REFRESH_COOKIE_SAMESITE` | `strict` | Cookie SameSite policy |
| `LOGIN_MAX_FAILURES` | `5` | Failed logins before an account lockout |
| `LOGIN_LOCKOUT_SECONDS` | `900` | Lockout duration |
| `LOGIN_RATE_LIMIT_PER_MINUTE` | `10` | Per IP and per email |
| `REQUIRE_MFA_FOR_SENSITIVE_ACTIONS` | `true` | **REQUIRED `true`** in production. Step-up must include a TOTP code |

### Secrets at rest

| Variable | Default | Description |
| --- | --- | --- |
| `CREDENTIALS_ENCRYPTION_KEYS` | empty | **REQUIRED**: comma-separated `key_id:base64(32 bytes)` entries, created with `averiqo generate-key --id k2`. The first key encrypts and all keys decrypt, so you rotate by prepending a new key, re-saving credentials, then removing the old key. Losing every key makes stored bridge tokens and MFA secrets unrecoverable |

### Trading safety

| Variable | Default | Description |
| --- | --- | --- |
| `ALLOW_LIVE_TRADING` | `false` | Server-level permission for `live_autonomous`. Even when `true`, every engine gate, an admin with MFA and a typed confirmation are still needed |

### Market data and brokers

| Variable | Default | Description |
| --- | --- | --- |
| `DUKASCOPY_BASE_URL` | `https://datafeed.dukascopy.com/datafeed` | Historical datafeed |
| `DUKASCOPY_MIN_REQUEST_INTERVAL_SECONDS` | `1.5` | Minimum spacing between requests. The datafeed rate-limits aggressively |
| `DUKASCOPY_MAX_RETRIES` | `5` | Retries on 429/5xx and network errors, with backoff that honours `Retry-After` |
| `DUKASCOPY_CACHE_DIR` | unset | Optional on-disk cache of raw `.bi5` files |
| `QUOTE_POLL_INTERVAL_SECONDS` | `1.0` | Worker polling interval for live MT5 quotes |
| `BROKER_HEARTBEAT_INTERVAL_SECONDS` | `15.0` | Worker interval for bridge health checks and account snapshots |

### Webhooks

| Variable | Default | Description |
| --- | --- | --- |
| `TRADINGVIEW_WEBHOOK_SECRET` | unset | Passphrase every alert must carry in its JSON body (`"passphrase"`). Unset or empty disables the endpoint (HTTP 403 `webhook_disabled`) |
| `TRADINGVIEW_ALLOWED_IPS` | TradingView's 4 published sender IPs | Comma-separated allowlist. Set it empty to disable the IP check (for example in development) |

### CLI and tests only

| Variable | Description |
| --- | --- |
| `AVERIQO_ADMIN_PASSWORD` | Lets `averiqo create-admin` run non-interactively. Otherwise it prompts |
| `TEST_DATABASE_URL` | Database for integration tests (default `…/averiqo_test`). The test suite **drops and recreates** it, and refuses names that do not contain `test` |

## Docker Compose (`.env` at the repository root)

| Variable | Description |
| --- | --- |
| `POSTGRES_USER`, `POSTGRES_PASSWORD` (**required**), `POSTGRES_DB` | Database credentials, also used to build `DATABASE_URL` |
| `PUBLIC_HOST` | DNS name Caddy serves, with automatic TLS for real domains |

Compose sets `DATABASE_URL`, `REDIS_URL`, `TRUSTED_PROXY_COUNT=1` and `DUKASCOPY_CACHE_DIR` itself.

## MT5 bridge (`bridge/mt5/.env` on the Windows host)

| Variable | Default | Description |
| --- | --- | --- |
| `BRIDGE_TOKEN` | none | **Required**, at least 24 characters. The same value goes into the broker connection in the dashboard |
| `BIND_HOST` | `127.0.0.1` | Bind to localhost or a private VPN address only |
| `PORT` | `8710` | Listen port |
| `ALLOWED_IPS` | empty | Comma-separated backend addresses allowed to call. Empty allows any address that has the token |
| `MT5_PATH` | unset | Path to `terminal64.exe` |
| `MT5_LOGIN`, `MT5_PASSWORD`, `MT5_SERVER` | unset | Optional explicit login. Leave empty to use the account already logged in. These values never leave the Windows host |
| `MT5_TIMEOUT_MS` | `60000` | Terminal initialization timeout |
| `SERVER_TIMEZONE` | `UTC` | IANA zone of the broker's server clock, used to convert MT5 times to UTC |
| `CLOCK_PROBE_SYMBOL` | `XAUUSD` | Symbol used to detect clock skew in `/v1/health` |

## Frontend

| Variable | Default | Description |
| --- | --- | --- |
| `BACKEND_INTERNAL_URL` | `http://127.0.0.1:8000` | Target of Next's `/api/*` and `/ws/*` rewrites. Server-side only, fixed at build time for `next build` |
| `NEXT_PUBLIC_WS_URL` | empty | Optional stream URL override. Empty means same-origin `/ws/stream` |
