"""TOTP (RFC 6238) multi-factor authentication with replay protection."""

from __future__ import annotations

from datetime import datetime

import pyotp

from averiqo.core.time import utc_now

STEP_SECONDS = 30


def generate_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(secret: str, account: str, issuer: str = "Averiqo") -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=account, issuer_name=issuer)


def verify_code(
    secret: str, code: str, last_used_step: int | None, now: datetime | None = None
) -> int | None:
    """Verify ``code`` allowing +/- one step of clock drift.

    Returns the matched time-step so the caller can persist it; a code whose step is not newer
    than ``last_used_step`` is rejected (a captured code cannot be replayed).
    """
    code = code.strip().replace(" ", "")
    if not code.isdigit() or len(code) != 6:
        return None
    now = now or utc_now()
    totp = pyotp.TOTP(secret)
    current_step = int(now.timestamp()) // STEP_SECONDS
    for step in (current_step - 1, current_step, current_step + 1):
        if last_used_step is not None and step <= last_used_step:
            continue
        if pyotp.utils.strings_equal(totp.generate_otp(step), code):
            return step
    return None
