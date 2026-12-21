import os
import uuid
from datetime import UTC, datetime, timedelta

import pyotp
import pytest

from averiqo.config import get_settings
from averiqo.core.errors import AuthenticationError
from averiqo.core.security import totp
from averiqo.core.security.crypto import CredentialCipher, DecryptionError
from averiqo.core.security.passwords import hash_password, password_policy_problems, verify_password
from averiqo.core.security.ratelimit import InMemoryRateLimiter
from averiqo.core.security.tokens import create_token, decode_token, hash_opaque_token, new_refresh_token


def test_password_hash_roundtrip() -> None:
    h = hash_password("Correct-Horse-9")
    assert h.startswith("$argon2id$")
    assert verify_password(h, "Correct-Horse-9")
    assert not verify_password(h, "wrong")
    assert not verify_password(None, "anything")


def test_password_policy() -> None:
    assert password_policy_problems("short") != []
    assert password_policy_problems("alllowercaseletters") != []
    assert password_policy_problems("Gold-Trader-2026!") == []
    assert password_policy_problems("Alice-Secret-99", email="alice@example.com") != []


def test_access_token_roundtrip_and_type_enforced() -> None:
    settings = get_settings()
    uid, sid = uuid.uuid4(), uuid.uuid4()
    token, _ = create_token(settings, user_id=uid, role="admin", token_type="access", session_id=sid)
    claims = decode_token(settings, token, "access")
    assert claims.subject == uid and claims.session_id == sid and claims.role == "admin"
    with pytest.raises(AuthenticationError):
        decode_token(settings, token, "step_up")


def test_expired_and_tampered_tokens_rejected() -> None:
    settings = get_settings()
    token, _ = create_token(
        settings,
        user_id=uuid.uuid4(),
        role="viewer",
        token_type="access",
        now=datetime.now(UTC) - timedelta(hours=2),
    )
    with pytest.raises(AuthenticationError):
        decode_token(settings, token, "access")
    good, _ = create_token(settings, user_id=uuid.uuid4(), role="viewer", token_type="access")
    with pytest.raises(AuthenticationError):
        decode_token(settings, good[:-2] + ("aa" if good[-2:] != "aa" else "bb"), "access")


def test_refresh_tokens_are_random_and_hashed() -> None:
    a, b = new_refresh_token(), new_refresh_token()
    assert a != b and len(a) >= 60
    assert hash_opaque_token(a) != a and len(hash_opaque_token(a)) == 64


def test_totp_accepts_drift_and_blocks_replay() -> None:
    secret = totp.generate_secret()
    now = datetime(2026, 1, 1, 12, 0, 15, tzinfo=UTC)
    code = pyotp.TOTP(secret).at(now)
    step = totp.verify_code(secret, code, None, now)
    assert step is not None
    assert totp.verify_code(secret, code, step, now) is None  # replay
    later_code = pyotp.TOTP(secret).at(now + timedelta(seconds=30))
    assert totp.verify_code(secret, later_code, step, now) is not None  # +1 step drift
    assert totp.verify_code(secret, "12345", None, now) is None
    assert totp.verify_code(secret, "abcdef", None, now) is None


def test_cipher_roundtrip_context_binding_and_rotation() -> None:
    k1, k2 = os.urandom(32), os.urandom(32)
    old = CredentialCipher([("k1", k1)])
    blob = old.encrypt("bridge-token-value", "broker_connection:A:bridge_token")
    assert b"bridge-token-value" not in blob
    assert old.decrypt(blob, "broker_connection:A:bridge_token") == "bridge-token-value"
    with pytest.raises(DecryptionError):
        old.decrypt(blob, "broker_connection:B:bridge_token")  # copied to another row
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(DecryptionError):
        old.decrypt(tampered, "broker_connection:A:bridge_token")
    rotated = CredentialCipher([("k2", k2), ("k1", k1)])
    assert rotated.decrypt(blob, "broker_connection:A:bridge_token") == "bridge-token-value"
    assert rotated.key_id_of(rotated.encrypt("x", "c")) == "k2"
    with pytest.raises(DecryptionError):
        CredentialCipher([("k2", k2)]).decrypt(blob, "broker_connection:A:bridge_token")


async def test_in_memory_rate_limiter() -> None:
    limiter = InMemoryRateLimiter()
    results = [await limiter.hit("k", 3, 60) for _ in range(5)]
    assert results == [True, True, True, False, False]
