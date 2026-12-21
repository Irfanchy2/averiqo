# Averiqo MT5 bridge (Windows)

The official `MetaTrader5` Python package only works on **Windows**, in the same machine/session
as a running MetaTrader 5 terminal. The Averiqo backend runs on Linux, so this small service runs
next to the terminal and exposes a narrow, authenticated, **read-only** HTTP API that the backend's
`Mt5BridgeClient` consumes.

```
Linux VPS (backend, worker)  --WireGuard/TLS-->  Windows VPS: averiqo_mt5_bridge  -->  MT5 terminal  -->  broker
```

## What it does (v0.1, Phase 1)

| Endpoint | Purpose |
| --- | --- |
| `GET /v1/health` | terminal connection state, build, optional clock-skew check |
| `GET /v1/account` | balance, equity, margin, free margin, margin level, **account type (demo/contest/real)** |
| `GET /v1/symbols` | broker symbol specifications (contract size, tick size/value, volume limits, swaps, stops level) |
| `GET /v1/quotes?symbols=` | latest bid/ask |
| `GET /v1/positions`, `/v1/orders` | open positions, pending orders |
| `GET /v1/deals?start=&end=` | deal history |
| `GET /v1/rates?symbol=&timeframe=&start=&end=` | OHLC bars (max 31 days per call) |

There is **no endpoint that can place, modify or close orders**. Order routing arrives in Phase 8,
behind its own configuration switch, idempotency keys and broker-side reconciliation.

## Security model

* The MT5 **password stays on the Windows host** (`.env` or the terminal's saved login). The backend
  only knows the bridge token, which it stores encrypted (AES-256-GCM).
* Every request needs `Authorization: Bearer <BRIDGE_TOKEN>` (constant-time comparison).
* Bind to `127.0.0.1` or a private VPN address (WireGuard recommended), never to a public interface
  without TLS. Use `ALLOWED_IPS` to accept only the backend's address.
* The AI/analysis components of Averiqo never talk to the bridge. Only the broker service does.

## Time zones (important)

MT5 reports bar, tick and deal times in the **broker's server wall-clock time**, not UTC. Set
`SERVER_TIMEZONE` to the IANA zone matching your broker's server clock (for example `UTC` for a
GMT+0 server, or `Europe/Athens` for the common GMT+2/GMT+3 schedule). With `CLOCK_PROBE_SYMBOL`
set, `/v1/health` reports `clock_skew_seconds` while the market is open: a value near a multiple of
3600 means `SERVER_TIMEZONE` is wrong.

## Install (Windows)

1. Install MetaTrader 5 from your broker and log in to the account (demo first).
   In *Tools → Options → Expert Advisors*, algorithmic trading can stay **disabled**: the bridge only reads.
2. Install 64-bit Python 3.10+ for Windows.
3. In this folder:
   ```powershell
   py -m venv .venv
   .venv\Scripts\pip install -e .
   copy .env.example .env   # then edit: BRIDGE_TOKEN, SERVER_TIMEZONE, ALLOWED_IPS
   .venv\Scripts\python -m averiqo_mt5_bridge
   ```
4. Run it as a service (e.g. NSSM or Task Scheduler "at log on") in the **same Windows user session**
   as the terminal.
5. In Averiqo → Broker Connections, add the bridge URL and the same token, choose `demo` or `live`
   to match the account, then *Test*. A mismatch between the declared environment and the account
   type reported by MT5 puts the connection into an error state and blocks its use.

## Tests

The HTTP layer is tested on any OS with a fake gateway:

```bash
pip install -e ".[dev]" && pytest
```

The `Mt5Gateway` class itself requires Windows + a terminal and is **not** exercised in CI.
