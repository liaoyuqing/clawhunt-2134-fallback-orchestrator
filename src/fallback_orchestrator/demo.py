"""Fictional demo data and the four acceptance scenarios.

All model names, vendors and prompts are fictional. The demo uses the
stub provider, so it never leaves the machine.
"""
from __future__ import annotations

from .capabilities import CapabilityFilter, CharsPerTokenEstimator
from .circuit import CircuitBreaker
from .config import GatewayConfig
from .errors import AllProvidersFailedError, FallbackDisabledError, FailureCode, ProviderError
from .logging import SwitchLog
from .models import ChatRequest, Message, ModelSpec, ResponseFormat, RouteSpec
from .orchestrator import FallbackOrchestrator
from .providers import ProviderRegistry, ProviderResponse, ScriptedProvider

VENDOR_A = "vendor-alpha"
VENDOR_B = "vendor-beta"
VENDOR_C = "vendor-gamma"

MODEL_A = "fictional-model-a"
MODEL_B = "fictional-model-b"
MODEL_C = "fictional-model-c"

LONG_PROMPT = "member space review note. " * 200


def _specs() -> dict[str, ModelSpec]:
    return {
        MODEL_A: ModelSpec(MODEL_A, VENDOR_A, context_window=8192),
        MODEL_B: ModelSpec(MODEL_B, VENDOR_B, context_window=512),
        MODEL_C: ModelSpec(MODEL_C, VENDOR_C, context_window=8192),
    }


def _build(
    *,
    allow_fallback: bool = True,
    breaker: CircuitBreaker | None = None,
    providers: dict | None = None,
) -> FallbackOrchestrator:
    specs = _specs()
    if providers is None:
        providers = {
            MODEL_A: ScriptedProvider(MODEL_A, [ProviderError(FailureCode.UPSTREAM_TIMEOUT)]),
            MODEL_B: ScriptedProvider(MODEL_B, [ProviderResponse(MODEL_B, "answer from model b")]),
            MODEL_C: ScriptedProvider(MODEL_C, [ProviderResponse(MODEL_C, "answer from model c")]),
        }
    registry = ProviderRegistry(specs, providers)
    config = GatewayConfig(allow_fallback=allow_fallback, retry_max_attempts=1)
    return FallbackOrchestrator(
        registry,
        breaker=breaker,
        capability_filter=CapabilityFilter(CharsPerTokenEstimator()),
        config=config,
        switch_log=SwitchLog(),
    )


def scenario_circuit_open() -> dict:
    """AC1: the preferred model has an open breaker, a fallback answers."""
    breaker = CircuitBreaker(failure_threshold=1)
    breaker.force_open(MODEL_A)
    orchestrator = _build(breaker=breaker)
    request = ChatRequest(
        messages=(Message("user", "hello"),),
        route=RouteSpec(MODEL_A, (MODEL_B, MODEL_C)),
    )
    result = orchestrator.execute(request)
    return {
        "scenario": "ac1_circuit_open",
        "model_id": result.model_id,
        "fallback_used": result.fallback_used,
        "attempts": result.attempts_summary,
        "switches": [record.to_dict() for record in result.switch_records],
    }


def scenario_context_window() -> dict:
    """AC2: the prompt does not fit into the context window of model b."""
    orchestrator = _build(
        providers={
            MODEL_A: ScriptedProvider(MODEL_A, [ProviderError(FailureCode.UPSTREAM_TIMEOUT)]),
            MODEL_B: ScriptedProvider(MODEL_B, [ProviderResponse(MODEL_B, "answer from model b")]),
            MODEL_C: ScriptedProvider(MODEL_C, [ProviderResponse(MODEL_C, "answer from model c")]),
        },
    )
    request = ChatRequest(
        messages=(Message("user", LONG_PROMPT),),
        route=RouteSpec(MODEL_A, (MODEL_B, MODEL_C)),
    )
    result = orchestrator.execute(request)
    return {
        "scenario": "ac2_context_window",
        "model_id": result.model_id,
        "fallback_used": result.fallback_used,
        "attempts": result.attempts_summary,
        "switches": [record.to_dict() for record in result.switch_records],
    }


def scenario_all_failed() -> dict:
    """AC3: all three models fail, the answer is 502 ALL_PROVIDERS_FAILED."""
    providers = {
        MODEL_A: ScriptedProvider(MODEL_A, [ProviderError(FailureCode.UPSTREAM_TIMEOUT)]),
        MODEL_B: ScriptedProvider(MODEL_B, [ProviderError(FailureCode.UPSTREAM_RATE_LIMITED)]),
        MODEL_C: ScriptedProvider(MODEL_C, [ProviderError(FailureCode.UPSTREAM_SERVER_ERROR)]),
    }
    orchestrator = _build(providers=providers)
    request = ChatRequest(
        messages=(Message("user", "hello"),),
        route=RouteSpec(MODEL_A, (MODEL_B, MODEL_C)),
    )
    try:
        orchestrator.execute(request)
    except AllProvidersFailedError as exc:
        return {
            "scenario": "ac3_all_failed",
            "code": exc.code,
            "failure_reasons": exc.failure_reasons,
            "attempts": [attempt.to_dict() for attempt in exc.attempts],
        }
    raise AssertionError("expected AllProvidersFailedError")


def scenario_fallback_disabled() -> dict:
    """AC4: allow_fallback=false, no fallback model is called."""
    providers = {
        MODEL_A: ScriptedProvider(MODEL_A, [ProviderError(FailureCode.UPSTREAM_TIMEOUT)]),
        MODEL_B: ScriptedProvider(MODEL_B, [ProviderResponse(MODEL_B, "answer from model b")]),
    }
    orchestrator = _build(allow_fallback=False, providers=providers)
    request = ChatRequest(
        messages=(Message("user", "hello"),),
        route=RouteSpec(MODEL_A, (MODEL_B,)),
    )
    try:
        orchestrator.execute(request)
    except FallbackDisabledError as exc:
        return {
            "scenario": "ac4_fallback_disabled",
            "code": exc.code,
            "model_a_calls": len(providers[MODEL_A].calls),
            "model_b_calls": len(providers[MODEL_B].calls),
        }
    raise AssertionError("expected FallbackDisabledError")


def main() -> int:
    import json

    for scenario in (
        scenario_circuit_open,
        scenario_context_window,
        scenario_all_failed,
        scenario_fallback_disabled,
    ):
        print(json.dumps(scenario(), ensure_ascii=False, indent=2))
    return 0
