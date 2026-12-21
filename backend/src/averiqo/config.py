"""Application configuration.

All settings come from environment variables (optionally a ``.env`` file). Secrets are never
given defaults that are usable in production: :meth:`Settings.validate_for_production` refuses
to start the service with placeholder or weak values.
"""

from __future__ import annotations

import base64
import json
from enum import StrEnum
from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from averiqo.core.time import is_valid_timezone

DEV_JWT_SECRET = "dev-only-insecure-jwt-secret-change-me-0000000000"  # noqa: S105 - dev placeholder


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: Environment = Environment.DEVELOPMENT
    app_name: str = "Averiqo"
    log_level: str = "INFO"
    log_json: bool = False

    # --- persistence -------------------------------------------------------------------
    database_url: str = "postgresql+asyncpg://averiqo:averiqo@localhost:5432/averiqo"
    database_pool_size: int = 10
    redis_url: str | None = "redis://localhost:6379/0"

    # --- HTTP ----------------------------------------------------------------------------
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["http://localhost:3000"])
    trusted_proxy_count: int = 0  # number of reverse proxies whose X-Forwarded-For we trust
    max_request_body_bytes: int = 1_000_000

    # --- authentication ------------------------------------------------------------------
    jwt_secret: str = DEV_JWT_SECRET
    jwt_issuer: str = "averiqo"
    access_token_ttl_seconds: int = 900
    refresh_token_ttl_seconds: int = 7 * 24 * 3600
    step_up_token_ttl_seconds: int = 300
    refresh_cookie_secure: bool = False
    refresh_cookie_samesite: str = "strict"
    login_max_failures: int = 5
    login_lockout_seconds: int = 900
    login_rate_limit_per_minute: int = 10
    require_mfa_for_sensitive_actions: bool = True

    # --- secrets at rest -----------------------------------------------------------------
    # Comma separated "key_id:base64(32 bytes)" entries. The FIRST entry encrypts new data;
    # all entries can decrypt, which allows key rotation without downtime.
    credentials_encryption_keys: str = ""

    # --- presentation --------------------------------------------------------------------
    # All data is stored and processed in UTC; this is only the initial display zone for new
    # users (each user can change theirs).
    default_display_timezone: str = "Asia/Dubai"

    # --- trading safety gates ------------------------------------------------------------
    # Live trading is impossible unless this is explicitly true AND every live gate passes.
    allow_live_trading: bool = False

    # --- market data ---------------------------------------------------------------------
    dukascopy_base_url: str = "https://datafeed.dukascopy.com/datafeed"
    dukascopy_min_request_interval_seconds: float = 1.5
    dukascopy_max_retries: int = 5
    dukascopy_cache_dir: str | None = None
    quote_poll_interval_seconds: float = 1.0
    broker_heartbeat_interval_seconds: float = 15.0

    # --- inbound webhooks ----------------------------------------------------------------
    tradingview_webhook_secret: str | None = None
    # Published by TradingView for its webhook senders; empty list disables the IP check.
    tradingview_allowed_ips: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["52.89.214.238", "34.212.75.30", "54.218.53.128", "52.32.178.7"]
    )

    @field_validator("cors_origins", "tradingview_allowed_ips", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                return json.loads(stripped)
            return [item.strip() for item in stripped.split(",") if item.strip()]
        return value

    @field_validator("default_display_timezone")
    @classmethod
    def _valid_zone(cls, value: str) -> str:
        if not is_valid_timezone(value):
            raise ValueError(f"unknown IANA time zone: {value}")
        return value

    @property
    def is_production(self) -> bool:
        return self.environment == Environment.PRODUCTION

    def encryption_keys(self) -> list[tuple[str, bytes]]:
        keys: list[tuple[str, bytes]] = []
        for raw in filter(None, (part.strip() for part in self.credentials_encryption_keys.split(","))):
            key_id, sep, encoded = raw.partition(":")
            if not sep or not key_id:
                raise ValueError("CREDENTIALS_ENCRYPTION_KEYS entries must look like 'key_id:base64key'")
            key = base64.b64decode(encoded)
            if len(key) != 32:
                raise ValueError(f"encryption key '{key_id}' must decode to exactly 32 bytes")
            keys.append((key_id, key))
        return keys

    def validate_for_production(self) -> list[str]:
        """Return a list of configuration problems that must block a production start."""
        problems: list[str] = []
        if self.jwt_secret == DEV_JWT_SECRET or len(self.jwt_secret) < 32:
            problems.append("JWT_SECRET must be set to a random value of at least 32 characters")
        try:
            if not self.encryption_keys():
                problems.append("CREDENTIALS_ENCRYPTION_KEYS must contain at least one key")
        except ValueError as exc:
            problems.append(str(exc))
        if not self.refresh_cookie_secure:
            problems.append("REFRESH_COOKIE_SECURE must be true in production (HTTPS only)")
        if not self.require_mfa_for_sensitive_actions:
            problems.append("REQUIRE_MFA_FOR_SENSITIVE_ACTIONS must be true in production")
        if any(origin == "*" for origin in self.cors_origins):
            problems.append("CORS_ORIGINS must not contain '*'")
        return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()
