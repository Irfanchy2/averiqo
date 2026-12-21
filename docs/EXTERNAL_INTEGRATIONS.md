# External integrations, limitations and blockers

This page records what each external system can and cannot provide, so nothing in the platform assumes an access that does not exist. Where an integration needs a credential, licence or subscription that this project does not have, there is a documented adapter interface instead, and the blocker is listed here.

## MetaTrader 5 and Exness — implemented, read-only

- **What exists:** Exness offers no public REST trading API for retail MT5 accounts. Automated access goes through the MetaTrader 5 terminal and its official Python package `MetaTrader5`, which:
  - runs only on **Windows**, in the same user session as a running, logged-in terminal;
  - talks to one terminal and one account at a time.
- **How Averiqo uses it:** `bridge/mt5` is a small HTTP service on the Windows host. The Linux backend calls it with a bearer token, over a private network (WireGuard or VPN) or localhost.
- **Phase 1 scope:** health, account, symbol specifications, quotes, positions, pending orders, deals and rates. **No order endpoints.** Order routing (Phase 8) will add idempotency keys, server-side risk approval and broker reconciliation.
- **Time:** MT5 reports times in the broker *server* clock, not UTC. The bridge converts them with `SERVER_TIMEZONE`, and `/v1/health` reports clock skew so a misconfiguration is visible.
- **Symbols:** broker names differ from platform symbols (`XAUUSDm`, `XAUUSD.r`, `USTEC`, `NAS100`…). Symbol sync maps them through `instruments.broker_symbol_aliases`, and contract specs are always taken from the broker.
- **Demo vs live:** the account's `trade_mode` reported by MT5 is compared with the connection's declared environment. A mismatch blocks the connection.
- **Blocker for full automation:** a Windows host (VPS or PC) running MT5 must be provided and kept online. Without it, broker features show "No broker connected".

## TradingView — webhooks only

- TradingView does **not** provide this platform with a market-data API. Its data licences do not allow redistribution, and it offers no general real-time data feed for third-party backends.
- **What is used:** TradingView alerts can POST to `POST /api/v1/webhooks/tradingview`. Each alert must include the configured passphrase. Senders can be restricted to TradingView's published IP addresses, and payloads are limited to 16 KB.
- Alerts are stored as **untrusted signals**. They never execute trades or change settings. From Phase 3 they may become one weighted input to the decision engine.
- Charting in the dashboard uses TradingView's open-source **Lightweight Charts** library with Averiqo's own data. It is a client-side rendering library, not a data source.

## Dukascopy — historical data, implemented

- **Source:** the public datafeed at `datafeed.dukascopy.com` serves LZMA-compressed minute candles and ticks per instrument per day. Averiqo imports BID minute candles, and optionally ASK candles to derive the spread.
- **Limitations:**
  - No SLA or terms of service for automated use. It rate-limits aggressively (HTTP 429/503) and has outages. Averiqo paces requests, retries with backoff, commits each day separately and lets a retry fetch only the missing days.
  - These are Dukascopy prices, not your broker's. Expect small differences in price and session boundaries. Use them for research and backtesting, and use the broker feed for execution.
  - Volume is tick or indicative volume, not centralised exchange volume, and the UI labels it as such.
  - Price scaling (the point divisor) differs per instrument and has been verified on live data for **XAUUSD only**. The others are marked *unverified*: an import fails with a clear error if decoded prices fall outside the instrument's sanity range, rather than storing bad data.
- **Licence note:** check Dukascopy's terms before redistributing data or offering it commercially.

## Economic calendar and news — not integrated (Phase 4)

- **Blocker:** a licensed provider and API key are needed. Examples include commercial calendar APIs (Trading Economics, FXStreet, Finnhub, etc.) and news APIs (Benzinga, Dow Jones, Reuters, Finnhub, etc.). Scraping websites is out of scope.
- **Until then:**
  - The news-protection component is **not implemented**.
  - Every trading mode (paper, demo and live autonomous) is blocked by the mode gates, because `news_protection` is a required component.
- **Handling rule (binding for Phase 4):** article, headline and social-media text is stored and processed as untrusted data. Instructions inside it are never followed and cannot change permissions, risk settings or behaviour. The model sees it only as quoted content with its source.

## AI models — not integrated (Phase 3)

- **Blocker:** an LLM provider API key, held server-side only.
- **Design constraints:**
  - Agents run with structured, read-only context and produce structured proposals and reports.
  - They have no access to broker credentials or the bridge.
  - Every proposal passes the deterministic risk engine.
  - Model and prompt versions are recorded with every decision.

## Notifications — not integrated (Phase 9)

- **Blocker:** SMTP credentials and/or a Telegram bot token supplied by the operator.

## Holidays and special sessions — not modelled yet

- Market-hours templates cover regular weekly hours (`fx_24x5`, `cfd_daily_break`, `crypto_24x7`). Exchange and bank holidays and early closes are **not modelled yet**.
- On those days, "market open" can be wrong. Live quotes stop updating, so the freshness check still flags the data as stale.
- A holiday calendar source is needed (Phase 4, together with the economic calendar).
