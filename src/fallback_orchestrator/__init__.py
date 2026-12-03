"""Fallback chain orchestration for the member-space model gateway.

Public entry points:

* :class:`FallbackOrchestrator` - the degradation chain
* :class:`CapabilityFilter` - the skip rules
* :class:`CircuitBreaker` - the per-model breaker
* :class:`GatewayService` / :func:`create_app` - the HTTP layer
"""
from __future__ import annotations

from .capabilities import CapabilityDecision, CapabilityFilter, CharsPerTokenEstimator, TokenEstimator
from .circuit import CircuitBreaker
from .config import GatewayConfig
from .errors import (
    ALL_PROVIDERS_FAILED,
    AllProvidersFailedError,
    FallbackReason,
    FailureCode,
    ProviderError,
    StreamInterruptedError,
)
from .logging import Attempt, SwitchLog, SwitchRecord
from .models import ChatRequest, Message, ModelSpec, ResponseFormat, RouteSpec
from .orchestrator import (
    CompletionResult,
    FallbackDisabledError,
    FallbackOrchestrator,
    StreamResult,
)
from .providers import ProviderRegistry, ProviderResponse, ScriptedProvider
from .sanitizer import MessageSanitizer, RegexPiiSanitizer
from .service import GatewayAnswer, GatewayService

__all__ = [
    "ALL_PROVIDERS_FAILED",
    "AllProvidersFailedError",
    "Attempt",
    "CapabilityDecision",
    "CapabilityFilter",
    "CharsPerTokenEstimator",
    "ChatRequest",
    "CircuitBreaker",
    "CompletionResult",
    "FallbackDisabledError",
    "FallbackOrchestrator",
    "FallbackReason",
    "FailureCode",
    "GatewayAnswer",
    "GatewayConfig",
    "GatewayService",
    "Message",
    "MessageSanitizer",
    "ModelSpec",
    "ProviderError",
    "ProviderRegistry",
    "ProviderResponse",
    "RegexPiiSanitizer",
    "ResponseFormat",
    "RouteSpec",
    "ScriptedProvider",
    "StreamInterruptedError",
    "StreamResult",
    "SwitchLog",
    "SwitchRecord",
    "TokenEstimator",
]
