# Deployment

The recommended layout:

- a **Linux VPS** running Docker Compose: Caddy, dashboard, API, worker, PostgreSQL/TimescaleDB, Redis;
- a **Windows host** running MetaTrader 5 and the read-only bridge;
- a private network between them (WireGuard).

## 1. Linux VPS with Docker Compose

```bash
git clone <your fork> averiqo && cd averiqo
cp .env.example .env
```

Edit `.env`:

| Setting | Value |
| --- | --- |
| `POSTGRES_PASSWORD` | long random value |
| `JWT_SECRET` | `python3 -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `CREDENTIALS_ENCRYPTION_KEYS` | `docker compose run --rm --no-deps api averiqo generate-key --id k1` |
| `PUBLIC_HOST` | your DNS name, e.g. `trade.example.com`, with an A/AAAA record pointing at the VPS |
| `CORS_ORIGINS` | `https://trade.example.com` |
| `TRADINGVIEW_WEBHOOK_SECRET` | optional |

Keep `ALLOW_LIVE_TRADING=false`.

Then start the stack and create the first admin:

```bash
docker compose up -d --build
docker compose logs -f migrate      # applies migrations and seeds instruments, then exits
docker compose run --rm api averiqo create-admin --email you@example.com
```

Open `https://trade.example.com`, sign in and **enable MFA immediately**.

The API refuses to start in production when `JWT_SECRET` or `CREDENTIALS_ENCRYPTION_KEYS` is missing or weak, when `REFRESH_COOKIE_SECURE` is not `true`, when `REQUIRE_MFA_FOR_SENSITIVE_ACTIONS` is not `true`, or when `CORS_ORIGINS` contains `*`.

### Hardening checklist

- Firewall: only 80 and 443 open publicly, plus the WireGuard UDP port. PostgreSQL and Redis are not published by compose.
- Store `.env` with `chmod 600`. Prefer a secrets manager for `JWT_SECRET` and `CREDENTIALS_ENCRYPTION_KEYS`, and keep an offline backup of the encryption keys: losing them makes stored bridge tokens and MFA secrets unrecoverable.
- Give every person their own account with the least role needed. Admins must use MFA.
- Keep the host patched. Rebuild images regularly with `docker compose build --pull`.

### Backups

```bash
# daily logical backup (keep several generations off-site)
docker compose exec -T db pg_dump -U averiqo -Fc averiqo > backup-$(date -u +%F).dump
# restore into an empty database
docker compose exec -T db pg_restore -U averiqo -d averiqo --clean --if-exists < backup-YYYY-MM-DD.dump
```

Test restores regularly. After a restore, run `docker compose run --rm api averiqo verify-audit` to confirm the audit chain.

### Upgrades

```bash
git pull
docker compose up -d --build        # the migrate service applies new migrations before api/worker start
```

Migrations are additive and never delete market, audit or trading data.

## 2. MT5 bridge (Windows)

Full instructions are in [`bridge/mt5/README.md`](../bridge/mt5/README.md). In short:

1. Install MT5 from your broker (for Exness, the Exness MT5 terminal) and log in, starting with a **demo** account.
2. Install Python 3.10+ (64-bit), then in `bridge/mt5`:
   ```powershell
   py -m venv .venv; .venv\Scripts\pip install -e .
   copy .env.example .env
   ```
   Edit `.env`:
   - `BRIDGE_TOKEN`: 32+ random characters.
   - `BIND_HOST`: the WireGuard IP.
   - `ALLOWED_IPS`: the VPS WireGuard IP.
   - `SERVER_TIMEZONE`: the broker's server clock zone.
3. Run `.venv\Scripts\python -m averiqo_mt5_bridge` as a service (NSSM or Task Scheduler) in the same user session as the terminal.
4. In the dashboard, open **Broker Connections → Add connection**. Enter the bridge URL (e.g. `http://10.8.0.2:8710`), the same token, and the environment matching the account. Then click **Test** and **Sync from terminal**.

`/v1/health` reports `clock_skew_seconds`. A value near a whole number of hours means `SERVER_TIMEZONE` is wrong.

## 3. TradingView alerts (optional)

1. Set `TRADINGVIEW_WEBHOOK_SECRET` in `.env` and restart: `docker compose up -d api`.
2. In TradingView, set the alert webhook URL to `https://trade.example.com/api/v1/webhooks/tradingview`.
3. Use a JSON message such as:
   ```json
   {"passphrase": "<your secret>", "symbol": "{{ticker}}", "action": "buy", "price": {{close}}, "time": "{{timenow}}"}
   ```

Alerts are stored as untrusted signals and are never executed.

## Monitoring

| What | Where |
| --- | --- |
| Liveness | `GET /api/v1/health`: database and Redis checks. Suitable for an external uptime monitor |
| Trading state | **Overview** page: mode, halt state, feed health and broker heartbeat |
| Logs | `docker compose logs -f api worker`. Use `LOG_JSON=true` to ship logs to a collector; secret-like fields are redacted |
