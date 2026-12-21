# API reference

Base path `/api/v1`. JSON only. Errors look like `{"error": {"code": "…", "message": "…", "details": {…}}}`.
Authenticated calls send `Authorization: Bearer <access token>`; step-up calls also send `X-Step-Up-Token`.
Interactive OpenAPI docs are served at `/docs` outside production. This table is generated from the OpenAPI schema.

Roles are cumulative: viewer < trader < admin.

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| GET | `/api/v1/health` | public | Health |
| POST | `/api/v1/auth/login` | public (rate-limited) | Login |
| POST | `/api/v1/auth/refresh` | refresh cookie | Refresh |
| POST | `/api/v1/auth/logout` | refresh cookie | Logout |
| GET | `/api/v1/auth/me` | any user | Me |
| PATCH | `/api/v1/auth/me` | any user | Update Me |
| POST | `/api/v1/auth/step-up` | any user | Step Up |
| POST | `/api/v1/auth/mfa/enroll/start` | any user | Mfa Enroll Start |
| POST | `/api/v1/auth/mfa/enroll/confirm` | any user | Mfa Enroll Confirm |
| POST | `/api/v1/auth/mfa/disable` | any user + step-up | Mfa Disable |
| POST | `/api/v1/auth/password` | any user | Change Password |
| GET | `/api/v1/users` | admin | List Users |
| POST | `/api/v1/users` | admin + step-up | Create User |
| PATCH | `/api/v1/users/{user_id}` | admin + step-up | Update User |
| GET | `/api/v1/system/status` | viewer | Status |
| POST | `/api/v1/system/mode/escalate` | admin + step-up | Escalate Mode |
| POST | `/api/v1/system/mode/de-escalate` | trader | De Escalate Mode |
| POST | `/api/v1/system/halt` | trader | Halt |
| POST | `/api/v1/system/resume` | admin + step-up | Resume |
| GET | `/api/v1/instruments` | viewer | List Instruments |
| GET | `/api/v1/instruments/{symbol}` | viewer | Get Instrument |
| PATCH | `/api/v1/instruments/{symbol}` | admin + step-up | Update Instrument |
| GET | `/api/v1/market-data/candles` | viewer | Candles |
| GET | `/api/v1/market-data/sources` | viewer | Sources |
| GET | `/api/v1/market-data/quotes` | viewer | Quotes |
| GET | `/api/v1/market-data/health` | viewer | Health |
| POST | `/api/v1/market-data/ingest-jobs` | trader | Create Ingest Job |
| GET | `/api/v1/market-data/ingest-jobs` | viewer | List Ingest Jobs |
| POST | `/api/v1/market-data/ingest-jobs/{job_id}/cancel` | trader | Cancel Ingest Job |
| GET | `/api/v1/brokers` | viewer | List Connections |
| POST | `/api/v1/brokers` | admin + step-up | Create Connection |
| PATCH | `/api/v1/brokers/{connection_id}` | admin + step-up | Update Connection |
| POST | `/api/v1/brokers/{connection_id}/test` | trader | Test Connection |
| POST | `/api/v1/brokers/{connection_id}/sync-symbols` | trader | Sync Symbols |
| GET | `/api/v1/brokers/{connection_id}/symbols` | viewer | List Symbols |
| GET | `/api/v1/brokers/{connection_id}/positions` | viewer | Positions |
| GET | `/api/v1/brokers/{connection_id}/orders` | viewer | Orders |
| GET | `/api/v1/brokers/{connection_id}/deals` | viewer | Deals |
| GET | `/api/v1/brokers/{connection_id}/account` | viewer | Account Overview |
| GET | `/api/v1/sessions/now` | viewer | Sessions Now |
| GET | `/api/v1/audit` | trader | List Audit |
| GET | `/api/v1/audit/verify` | admin | Verify |
| POST | `/api/v1/webhooks/tradingview` | passphrase in body (+ IP allowlist) | Tradingview |
| GET | `/api/v1/webhooks/tradingview/alerts` | viewer | Recent Alerts |

## WebSocket `/ws/stream`

1. Connect (browser origins must be listed in `CORS_ORIGINS`).
2. Send `{"type": "auth", "token": "<access token>"}` within 10 s. The token is never placed in the URL.
3. Receive `hello`, then `status` snapshots (mode, halt state, server time) every 5 s and `quotes` whenever the quote cache changes. Send `ping` to receive `pong`.
4. The server closes with code `4401` on invalid or expired tokens and `4403` for a disallowed origin. Reconnect with a fresh token.

## Point-in-time candles

`GET /market-data/candles?symbol=XAUUSD&timeframe=H1&as_of=2025-12-05T12:00:00Z` returns only candles that had **closed** by `as_of`, so research code cannot see the future. `only_complete=true` additionally drops candles that span days with missing data.
