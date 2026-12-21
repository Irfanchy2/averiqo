"""Bridge configuration (environment variables prefixed ``BRIDGE_`` / ``MT5_``)."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class BridgeSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Shared secret the Averiqo backend presents as "Authorization: Bearer <token>".
    bridge_token: str = Field(min_length=24)
    bind_host: str = "127.0.0.1"
    port: int = 8710
    # Optional allowlist of backend IPs (e.g. the WireGuard address of the Linux VPS).
    allowed_ips: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # MetaTrader 5 terminal. The password stays on this Windows host and is never sent anywhere.
    mt5_path: str | None = None
    mt5_login: int | None = None
    mt5_password: str | None = None
    mt5_server: str | None = None
    mt5_timeout_ms: int = 60_000

    # IANA zone of the broker's MT5 *server time*. MT5 reports bar/tick/deal times as server wall
    # time; the bridge converts them to real UTC with this zone. Examples: "UTC" (server GMT+0),
    # "Europe/Athens" or "Asia/Nicosia" (GMT+2 winter / GMT+3 summer). Verify with /v1/health.
    server_timezone: str = "UTC"
    # Liquid symbol used by /v1/health to estimate the server clock offset.
    clock_probe_symbol: str | None = None

    @field_validator("mt5_path", "mt5_login", "mt5_password", "mt5_server", "clock_probe_symbol", mode="before")
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        # ".env" files commonly carry "MT5_LOGIN=" for "not set"; treat blanks as None.
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("allowed_ips", mode="before")
    @classmethod
    def _split(cls, value: object) -> object:
        if isinstance(value, str):
            return [v.strip() for v in value.split(",") if v.strip()]
        return value
