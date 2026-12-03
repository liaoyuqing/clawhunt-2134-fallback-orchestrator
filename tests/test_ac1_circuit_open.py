"""AC1: the preferred model has an open circuit breaker.

Expected: the very first request is completed by the fallback model, the
response reports ``x_gw.fallback_used=true`` and the attempts summary shows
the skip reason ``circuit_open``.
"""
from __future__ import annotations

from fallback_orchestrator.circuit import CircuitBreaker
from fallback_orchestrator.errors import FallbackReason, FailureCode
from fallback_orchestrator.models import ChatRequest, Message, RouteSpec

from conftest import (
    MODEL_A,
    MODEL_B,
    MODEL_C,
    build_orchestrator,
    failing_provider,
    ok_provider,
)


def test_open_circuit_lets_the_fallback_model_answer_the_first_request(
    model_specs,
    simple_request,
):
    breaker = CircuitBreaker(failure_threshold=1)
    breaker.force_open(MODEL_A)
    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: ok_provider(MODEL_B, "answer from the fallback model"),
        MODEL_C: ok_provider(MODEL_C, "answer from the third model"),
    }
    orchestrator = build_orchestrator(model_specs, providers, breaker=breaker)

    result = orchestrator.execute(simple_request)

    # The fallback model answered the first request.
    assert result.model_id == MODEL_B
    assert result.content == "answer from the fallback model"
    assert result.fallback_used is True

    # The preferred model was never called upstream: it was skipped.
    assert len(providers[MODEL_A].calls) == 0
    assert len(providers[MODEL_B].calls) == 1

    # The attempts summary shows the skip reason circuit_open.
    assert len(result.attempts) == 2
    first, second = result.attempts
    assert first.model_id == MODEL_A
    assert first.status == "skipped"
    assert first.reason_code == FallbackReason.CIRCUIT_OPEN.value
    assert first.switch_reason == FallbackReason.CIRCUIT_OPEN.value
    assert first.upstream_calls == 0
    assert second.model_id == MODEL_B
    assert second.status == "succeeded"

    # The switch record carries from_model / to_model / reason.
    assert len(result.switch_records) == 1
    record = result.switch_records[0]
    assert record.from_model == MODEL_A
    assert record.to_model == MODEL_B
    assert record.reason == FallbackReason.CIRCUIT_OPEN
    assert record.reason_value in FallbackReason.values()


def test_http_response_of_the_same_scenario_carries_the_fallback_used_header(
    model_specs,
    simple_request,
):
    """The HTTP answer of AC1 carries x_gw.fallback_used=true."""
    from fastapi.testclient import TestClient

    from fallback_orchestrator.api import create_app
    from fallback_orchestrator.models import RouteSpec
    from fallback_orchestrator.service import GatewayService

    breaker = CircuitBreaker(failure_threshold=1)
    breaker.force_open(MODEL_A)
    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: ok_provider(MODEL_B, "answer from the fallback model"),
        MODEL_C: ok_provider(MODEL_C, "answer from the third model"),
    }
    orchestrator = build_orchestrator(model_specs, providers, breaker=breaker)
    service = GatewayService(
        orchestrator,
        route_resolver=lambda key: RouteSpec(MODEL_A, (MODEL_B, MODEL_C)),
    )
    client = TestClient(create_app(service))

    response = client.post(
        "/v1/chat/completions",
        json={
            "messages": [{"role": "user", "content": "hello"}],
            "route_key": "default",
        },
    )

    assert response.status_code == 200
    assert response.headers["x_gw.fallback_used"] == "true"
    body = response.json()
    assert body["model_id"] == MODEL_B
    assert body["fallback_used"] is True
    assert body["attempts"][0]["reason_code"] == "circuit_open"


def test_switch_reason_is_one_of_the_three_allowed_values(
    model_specs,
    simple_request,
):
    breaker = CircuitBreaker(failure_threshold=1)
    breaker.force_open(MODEL_A)
    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: ok_provider(MODEL_B),
    }
    orchestrator = build_orchestrator(model_specs, providers, breaker=breaker)

    result = orchestrator.execute(simple_request)

    assert result.switch_records[0].reason_value in {
        "retry_exhausted",
        "circuit_open",
        "capability_mismatch",
    }
