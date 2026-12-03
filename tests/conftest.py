"""Shared fixtures: fictional models, providers and a counting sanitizer."""
from __future__ import annotations

import pytest

from fallback_orchestrator.capabilities import CapabilityFilter, CharsPerTokenEstimator
from fallback_orchestrator.circuit import CircuitBreaker
from fallback_orchestrator.config import GatewayConfig
from fallback_orchestrator.logging import SwitchLog
from fallback_orchestrator.errors import FailureCode, ProviderError
from fallback_orchestrator.models import ChatRequest, Message, ModelSpec, ResponseFormat, RouteSpec
from fallback_orchestrator.orchestrator import FallbackOrchestrator
from fallback_orchestrator.providers import ProviderRegistry, ProviderResponse, ScriptedProvider
from fallback_orchestrator.sanitizer import RegexPiiSanitizer

VENDOR_A = "vendor-alpha"
VENDOR_B = "vendor-beta"
VENDOR_C = "vendor-gamma"

MODEL_A = "fictional-model-a"
MODEL_B = "fictional-model-b"
MODEL_C = "fictional-model-c"

# A fictional upstream error text. It must never appear in a response body.
UPSTREAM_SECRET_TEXT = "vendor-alpha internal trace 7f3a says quota bucket exploded"


class CountingSanitizer:
    """Sanitizer wrapper that counts how often it was called."""

    def __init__(self) -> None:
        self.inner = RegexPiiSanitizer()
        self.calls = 0

    def sanitize(self, messages):
        self.calls += 1
        return self.inner.sanitize(messages)


@pytest.fixture
def model_specs() -> dict[str, ModelSpec]:
    return {
        MODEL_A: ModelSpec(MODEL_A, VENDOR_A, context_window=8192),
        MODEL_B: ModelSpec(MODEL_B, VENDOR_B, context_window=512),
        MODEL_C: ModelSpec(MODEL_C, VENDOR_C, context_window=8192),
    }


@pytest.fixture
def switch_log() -> SwitchLog:
    return SwitchLog()


@pytest.fixture
def sanitizer() -> CountingSanitizer:
    return CountingSanitizer()


def build_orchestrator(
    specs,
    providers,
    *,
    allow_fallback: bool = True,
    breaker: CircuitBreaker | None = None,
    switch_log: SwitchLog | None = None,
    sanitizer=None,
    retry_max_attempts: int = 1,
) -> FallbackOrchestrator:
    """Helper that builds an orchestrator with deterministic settings."""
    config = GatewayConfig(allow_fallback=allow_fallback, retry_max_attempts=retry_max_attempts)
    return FallbackOrchestrator(
        ProviderRegistry(specs, providers),
        breaker=breaker,
        sanitizer=sanitizer,
        capability_filter=CapabilityFilter(CharsPerTokenEstimator()),
        config=config,
        switch_log=switch_log if switch_log is not None else SwitchLog(),
    )


def ok_provider(model_id: str, content: str = "ok") -> ScriptedProvider:
    return ScriptedProvider(model_id, [ProviderResponse(model_id, content)])


def failing_provider(model_id: str, code, detail: str = UPSTREAM_SECRET_TEXT) -> ScriptedProvider:
    return ScriptedProvider(model_id, [ProviderError(code, upstream_detail=detail)])


@pytest.fixture
def simple_request() -> ChatRequest:
    return ChatRequest(
        messages=(Message("user", "summarize the fictional member note"),),
        route=RouteSpec(MODEL_A, (MODEL_B, MODEL_C)),
    )
