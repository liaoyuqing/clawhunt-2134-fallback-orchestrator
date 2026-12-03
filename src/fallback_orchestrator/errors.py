"""Error codes and exception types used by the fallback orchestrator.

Two rules are enforced by this module:

1. A switch reason may only be one of the three enumerated values in
   :class:`FallbackReason` (retry_exhausted / circuit_open / capability_mismatch).
2. Upstream (vendor) error bodies never reach the caller. Providers report a
   stable :class:`FailureCode`; the raw upstream text is kept on the exception
   for local debugging only and is never rendered into a response payload.
"""
from __future__ import annotations

from enum import Enum
from typing import Any


class FallbackReason(str, Enum):
    """The only three reasons that may be written into a switch record."""

    RETRY_EXHAUSTED = "retry_exhausted"
    CIRCUIT_OPEN = "circuit_open"
    CAPABILITY_MISMATCH = "capability_mismatch"

    @classmethod
    def values(cls) -> tuple[str, ...]:
        return tuple(member.value for member in cls)


class FailureCode(str, Enum):
    """Stable per-model failure codes that are safe to return to the caller."""

    UPSTREAM_TIMEOUT = "upstream_timeout"
    UPSTREAM_RATE_LIMITED = "upstream_rate_limited"
    UPSTREAM_SERVER_ERROR = "upstream_server_error"
    UPSTREAM_UNAVAILABLE = "upstream_unavailable"
    UPSTREAM_INVALID_RESPONSE = "upstream_invalid_response"
    UPSTREAM_UNKNOWN_ERROR = "upstream_unknown_error"
    MODEL_NOT_REGISTERED = "model_not_registered"
    STREAM_INTERRUPTED = "stream_interrupted"


ALL_PROVIDERS_FAILED = "ALL_PROVIDERS_FAILED"
FALLBACK_DISABLED = "FALLBACK_DISABLED"


class ProviderError(Exception):
    """Raised by a provider client.

    The exception message is the stable code only. ``upstream_detail`` may hold
    the raw vendor text for local logs, but it is never rendered into an API
    response and never written into the attempts summary.
    """

    def __init__(
        self,
        code: FailureCode = FailureCode.UPSTREAM_UNKNOWN_ERROR,
        *,
        retryable: bool = True,
        upstream_detail: str | None = None,
    ) -> None:
        super().__init__(code.value)
        self.code = code
        self.retryable = retryable
        self.upstream_detail = upstream_detail

    def __str__(self) -> str:
        return self.code.value


class AllProvidersFailedError(Exception):
    """Raised when the degradation chain has no usable candidate left."""

    def __init__(
        self,
        attempts: list[Any],
        *,
        code: str = ALL_PROVIDERS_FAILED,
        message: str = "all candidate providers failed or were skipped",
        fallback_used: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.attempts = list(attempts)
        self.fallback_used = fallback_used

    @property
    def failure_reasons(self) -> list[str]:
        """One stable reason code per candidate model, in chain order."""
        return [attempt.reason_code for attempt in self.attempts]

    def to_payload(self) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "fallback_used": self.fallback_used,
                "attempts": [attempt.to_dict() for attempt in self.attempts],
                "failure_reasons": self.failure_reasons,
            }
        }


class FallbackDisabledError(Exception):
    """Raised when the preferred model fails while fallback is disabled.

    In this mode the request fails directly: no fallback model is called and
    no switch record is written.
    """

    code = "PREFERRED_PROVIDER_FAILED"

    def __init__(self, attempts: list[Any], *, model_id: str, reason_code: str) -> None:
        super().__init__(self.code)
        self.attempts = list(attempts)
        self.model_id = model_id
        self.reason_code = reason_code

    def to_payload(self) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": "preferred provider failed and fallback is disabled",
                "fallback_used": False,
                "attempts": [attempt.to_dict() for attempt in self.attempts],
                "failure_reasons": [attempt.reason_code for attempt in self.attempts],
            }
        }


class StreamInterruptedError(Exception):
    """Raised when a streaming provider fails after the first byte was emitted.

    At that point the degradation chain must not switch providers any more,
    because bytes of the previous model have already been handed to the caller.
    """

    def __init__(self, model_id: str, *, code: FailureCode = FailureCode.STREAM_INTERRUPTED) -> None:
        super().__init__(code.value)
        self.model_id = model_id
        self.code = code

    def __str__(self) -> str:
        return self.code.value
