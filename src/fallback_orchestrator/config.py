"""Gateway configuration read from environment variables only."""
from __future__ import annotations

from dataclasses import dataclass
import os


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class GatewayConfig:
    """Runtime configuration of the model gateway.

    Every field has an environment variable; no secret or endpoint is stored
    in the source tree.
    """

    allow_fallback: bool = True
    retry_max_attempts: int = 2
    retry_backoff_seconds: float = 0.0
    breaker_failure_threshold: int = 3
    breaker_reset_seconds: float = 60.0
    chars_per_token: int = 4
    tokens_per_message: int = 4
    priming_tokens: int = 3

    @classmethod
    def from_env(cls) -> "GatewayConfig":
        return cls(
            allow_fallback=_env_bool("GW_ALLOW_FALLBACK", True),
            retry_max_attempts=int(os.environ.get("GW_RETRY_MAX_ATTEMPTS", "2")),
            retry_backoff_seconds=float(os.environ.get("GW_RETRY_BACKOFF_SECONDS", "0")),
            breaker_failure_threshold=int(os.environ.get("GW_BREAKER_FAILURE_THRESHOLD", "3")),
            breaker_reset_seconds=float(os.environ.get("GW_BREAKER_RESET_SECONDS", "60")),
            chars_per_token=int(os.environ.get("GW_CHARS_PER_TOKEN", "4")),
            tokens_per_message=int(os.environ.get("GW_TOKENS_PER_MESSAGE", "4")),
            priming_tokens=int(os.environ.get("GW_PRIMING_TOKENS", "3")),
        )
