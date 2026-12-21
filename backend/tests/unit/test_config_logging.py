import base64

from averiqo.config import DEV_JWT_SECRET, Environment, Settings
from averiqo.logging import REDACTED, redact_processor


def test_production_validation_rejects_unsafe_defaults() -> None:
    s = Settings(
        environment=Environment.PRODUCTION,
        jwt_secret=DEV_JWT_SECRET,
        credentials_encryption_keys="",
        refresh_cookie_secure=False,
        cors_origins=["*"],
    )
    problems = " ".join(s.validate_for_production())
    for needle in ("JWT_SECRET", "CREDENTIALS_ENCRYPTION_KEYS", "REFRESH_COOKIE_SECURE", "CORS_ORIGINS"):
        assert needle in problems


def test_production_validation_accepts_hardened_config() -> None:
    key = base64.b64encode(b"\x02" * 32).decode()
    s = Settings(
        environment=Environment.PRODUCTION,
        jwt_secret="z" * 48,
        credentials_encryption_keys=f"k1:{key}",
        refresh_cookie_secure=True,
        cors_origins=["https://app.example.com"],
    )
    assert s.validate_for_production() == []


def test_live_trading_disabled_by_default() -> None:
    assert Settings().allow_live_trading is False


def test_csv_list_env_parsing() -> None:
    s = Settings(cors_origins="https://a.example, https://b.example")  # type: ignore[arg-type]
    assert s.cors_origins == ["https://a.example", "https://b.example"]


def test_log_redaction() -> None:
    event = {
        "event": "x",
        "password": "p",
        "bridge_token": "t",
        "details": {"api_key": "k", "nested": [{"secret": "s"}], "ok": 1},
    }
    out = redact_processor(None, "info", event)
    assert out["password"] == REDACTED and out["bridge_token"] == REDACTED
    assert out["details"]["api_key"] == REDACTED
    assert out["details"]["nested"][0]["secret"] == REDACTED
    assert out["details"]["ok"] == 1


def test_display_timezone_defaults_to_dubai_and_is_validated() -> None:
    import pytest
    from pydantic import ValidationError

    assert Settings().default_display_timezone == "Asia/Dubai"
    with pytest.raises(ValidationError):
        Settings(default_display_timezone="Mars/Olympus_Mons")
