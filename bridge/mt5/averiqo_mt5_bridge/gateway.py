"""Thin, *read-only* wrapper around the ``MetaTrader5`` package.

All times returned by MT5 are broker server wall-clock times encoded as epoch seconds; they are
converted to real UTC here. The MetaTrader5 package is not thread-safe, so every call holds a
process-wide lock. No order functions are wrapped in this version of the bridge.
"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from averiqo_mt5_bridge.config import BridgeSettings


class TerminalUnavailable(RuntimeError):
    pass


class Gateway(Protocol):
    def health(self) -> dict[str, Any]: ...
    def account(self) -> dict[str, Any]: ...
    def symbols(self, names: list[str] | None) -> list[dict[str, Any]]: ...
    def quotes(self, symbols: list[str]) -> list[dict[str, Any]]: ...
    def positions(self) -> list[dict[str, Any]]: ...
    def orders(self) -> list[dict[str, Any]]: ...
    def deals(self, start: datetime, end: datetime) -> list[dict[str, Any]]: ...
    def rates(self, symbol: str, timeframe: str, start: datetime, end: datetime) -> list[dict[str, Any]]: ...


class ServerClock:
    """Converts between MT5 server wall time (as epoch) and UTC."""

    def __init__(self, zone: str) -> None:
        self.zone = ZoneInfo(zone)

    def to_utc(self, server_epoch: float) -> datetime:
        wall = datetime(1970, 1, 1) + timedelta(seconds=server_epoch)  # naive server wall time
        return wall.replace(tzinfo=self.zone).astimezone(UTC)

    def to_server(self, ts: datetime) -> datetime:
        """UTC -> the naive-as-UTC datetime MT5 expects for server-time arguments."""
        wall = ts.astimezone(self.zone).replace(tzinfo=None)
        return wall.replace(tzinfo=UTC)


TIMEFRAMES = ("M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1")
ACCOUNT_TRADE_MODE = {0: "demo", 1: "contest", 2: "real"}
SYMBOL_TRADE_MODE = {0: "disabled", 1: "longonly", 2: "shortonly", 3: "closeonly", 4: "full"}
ORDER_TYPES = {0: "buy", 1: "sell", 2: "buy_limit", 3: "sell_limit", 4: "buy_stop", 5: "sell_stop",
               6: "buy_stop_limit", 7: "sell_stop_limit", 8: "close_by"}
DEAL_TYPES = {0: "buy", 1: "sell", 2: "balance", 3: "credit", 4: "charge", 5: "correction", 6: "bonus",
              7: "commission", 8: "commission_daily", 9: "commission_monthly", 10: "agent_daily",
              11: "agent_monthly", 12: "interest", 13: "buy_canceled", 14: "sell_canceled", 15: "dividend",
              16: "dividend_franked", 17: "tax"}
DEAL_ENTRY = {0: "in", 1: "out", 2: "inout", 3: "out_by"}


def _none_if_zero(value: float) -> float | None:
    return value if value else None


class Mt5Gateway:
    def __init__(self, settings: BridgeSettings) -> None:
        import MetaTrader5 as mt5  # Windows only

        self._mt5 = mt5
        self._settings = settings
        self._lock = threading.Lock()
        self._clock = ServerClock(settings.server_timezone)
        self._last_init_attempt = 0.0

    # -- connection -------------------------------------------------------------------
    def _ensure(self) -> None:
        info = self._mt5.terminal_info()
        if info is not None and info.connected:
            return
        if time.monotonic() - self._last_init_attempt < 5:
            raise TerminalUnavailable("terminal not connected (retrying)")
        self._last_init_attempt = time.monotonic()
        kwargs: dict[str, Any] = {"timeout": self._settings.mt5_timeout_ms}
        if self._settings.mt5_path:
            kwargs["path"] = self._settings.mt5_path
        if self._settings.mt5_login:
            kwargs.update(login=self._settings.mt5_login, password=self._settings.mt5_password or "",
                          server=self._settings.mt5_server or "")
        if not self._mt5.initialize(**kwargs):
            raise TerminalUnavailable(f"initialize failed: {self._mt5.last_error()}")

    def _call(self, fn: Any) -> Any:
        with self._lock:
            self._ensure()
            return fn()

    # -- read endpoints -----------------------------------------------------------------
    def health(self) -> dict[str, Any]:
        with self._lock:
            try:
                self._ensure()
            except TerminalUnavailable:
                return {"status": "degraded", "terminal_connected": False, "read_only": True}
            info = self._mt5.terminal_info()
            result: dict[str, Any] = {
                "status": "ok",
                "terminal_connected": bool(info.connected),
                "trade_allowed": bool(info.trade_allowed),
                "terminal_build": int(info.build),
                "read_only": True,
                "server_timezone": self._settings.server_timezone,
            }
            probe = self._settings.clock_probe_symbol
            if probe:
                tick = self._mt5.symbol_info_tick(probe)
                if tick is not None and tick.time:
                    tick_utc = self._clock.to_utc(tick.time)
                    result["server_time"] = tick_utc.isoformat()
                    result["clock_skew_seconds"] = round((datetime.now(UTC) - tick_utc).total_seconds(), 1)
            return result

    def account(self) -> dict[str, Any]:
        a = self._call(self._mt5.account_info)
        if a is None:
            raise TerminalUnavailable(f"account_info failed: {self._mt5.last_error()}")
        return {
            "login": str(a.login), "server": a.server, "name": a.name, "company": a.company,
            "currency": a.currency, "leverage": a.leverage, "balance": a.balance, "equity": a.equity,
            "margin": a.margin, "margin_free": a.margin_free,
            "margin_level": a.margin_level if a.margin else None, "profit": a.profit,
            "trade_mode": ACCOUNT_TRADE_MODE.get(a.trade_mode, "unknown"), "trade_allowed": bool(a.trade_allowed),
            "limit_orders": a.limit_orders,
        }

    def _symbol_dict(self, s: Any) -> dict[str, Any]:
        raw = s._asdict()
        return {
            "name": s.name, "description": s.description, "digits": s.digits, "point": s.point,
            "trade_tick_size": s.trade_tick_size, "trade_tick_value": s.trade_tick_value,
            "trade_contract_size": s.trade_contract_size, "volume_min": s.volume_min,
            "volume_max": s.volume_max, "volume_step": s.volume_step, "currency_base": s.currency_base,
            "currency_profit": s.currency_profit, "currency_margin": s.currency_margin,
            "trade_mode": SYMBOL_TRADE_MODE.get(s.trade_mode, str(s.trade_mode)),
            "trade_stops_level": s.trade_stops_level, "trade_freeze_level": s.trade_freeze_level,
            "swap_long": s.swap_long, "swap_short": s.swap_short, "spread": s.spread,
            "spread_float": bool(s.spread_float),
            "raw": {k: v for k, v in raw.items() if isinstance(v, int | float | str | bool)},
        }

    def symbols(self, names: list[str] | None) -> list[dict[str, Any]]:
        def fetch() -> list[dict[str, Any]]:
            if names:
                out = []
                for n in names:
                    info = self._mt5.symbol_info(n)
                    if info is not None:
                        out.append(self._symbol_dict(info))
                return out
            return [self._symbol_dict(s) for s in (self._mt5.symbols_get() or ())]

        result: list[dict[str, Any]] = self._call(fetch)
        return result

    def quotes(self, symbols: list[str]) -> list[dict[str, Any]]:
        def fetch() -> list[dict[str, Any]]:
            out = []
            for name in symbols:
                self._mt5.symbol_select(name, True)
                tick = self._mt5.symbol_info_tick(name)
                if tick is None or not tick.bid or not tick.ask:
                    continue
                out.append({"symbol": name, "bid": tick.bid, "ask": tick.ask,
                            "time": self._clock.to_utc(tick.time_msc / 1000).isoformat()})
            return out

        result: list[dict[str, Any]] = self._call(fetch)
        return result

    def positions(self) -> list[dict[str, Any]]:
        rows = self._call(self._mt5.positions_get) or ()
        return [{
            "ticket": p.ticket, "symbol": p.symbol, "side": "buy" if p.type == 0 else "sell", "volume": p.volume,
            "price_open": p.price_open, "sl": _none_if_zero(p.sl), "tp": _none_if_zero(p.tp),
            "price_current": p.price_current, "profit": p.profit, "swap": p.swap, "magic": p.magic,
            "comment": p.comment, "opened_at": self._clock.to_utc(p.time_msc / 1000).isoformat(),
        } for p in rows]

    def orders(self) -> list[dict[str, Any]]:
        rows = self._call(self._mt5.orders_get) or ()
        return [{
            "ticket": o.ticket, "symbol": o.symbol, "type": ORDER_TYPES.get(o.type, str(o.type)),
            "volume": o.volume_current, "price_open": o.price_open, "sl": _none_if_zero(o.sl),
            "tp": _none_if_zero(o.tp), "magic": o.magic, "comment": o.comment,
            "placed_at": self._clock.to_utc(o.time_setup_msc / 1000).isoformat(),
        } for o in rows]

    def deals(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        rows = self._call(lambda: self._mt5.history_deals_get(self._clock.to_server(start),
                                                              self._clock.to_server(end))) or ()
        return [{
            "ticket": d.ticket, "order": d.order, "position_id": d.position_id, "symbol": d.symbol,
            "type": DEAL_TYPES.get(d.type, str(d.type)), "entry": DEAL_ENTRY.get(d.entry, str(d.entry)),
            "volume": d.volume, "price": d.price, "profit": d.profit, "commission": d.commission, "swap": d.swap,
            "fee": d.fee, "magic": d.magic, "comment": d.comment,
            "time": self._clock.to_utc(d.time_msc / 1000).isoformat(),
        } for d in rows]

    def rates(self, symbol: str, timeframe: str, start: datetime, end: datetime) -> list[dict[str, Any]]:
        tf = getattr(self._mt5, f"TIMEFRAME_{timeframe}")
        rows = self._call(lambda: self._mt5.copy_rates_range(symbol, tf, self._clock.to_server(start),
                                                             self._clock.to_server(end)))
        if rows is None:
            return []
        return [{
            "time": self._clock.to_utc(int(r["time"])).isoformat(), "open": float(r["open"]),
            "high": float(r["high"]), "low": float(r["low"]), "close": float(r["close"]),
            "tick_volume": float(r["tick_volume"]), "spread": int(r["spread"]),
        } for r in rows]
