"""Domain errors mapped to HTTP responses by the API layer."""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    status_code = 400
    code = "domain_error"

    def __init__(self, message: str, *, code: str | None = None, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.details = details or {}


class NotFoundError(DomainError):
    status_code = 404
    code = "not_found"


class ConflictError(DomainError):
    status_code = 409
    code = "conflict"


class AuthenticationError(DomainError):
    status_code = 401
    code = "authentication_failed"


class PermissionDeniedError(DomainError):
    status_code = 403
    code = "permission_denied"


class StepUpRequiredError(DomainError):
    status_code = 403
    code = "step_up_required"


class RateLimitedError(DomainError):
    status_code = 429
    code = "rate_limited"


class GateRejectedError(DomainError):
    """A safety gate refused an action (mode change, live enablement, ...)."""

    status_code = 409
    code = "gate_rejected"


class UpstreamError(DomainError):
    """An external dependency (broker bridge, data provider) failed or is unavailable."""

    status_code = 502
    code = "upstream_error"
