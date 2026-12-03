"""The prompt is sanitized exactly once and reused for every candidate."""
from __future__ import annotations

from fallback_orchestrator.errors import FailureCode
from fallback_orchestrator.models import ChatRequest, Message, RouteSpec

from conftest import (
    MODEL_A,
    MODEL_B,
    MODEL_C,
    build_orchestrator,
    failing_provider,
    ok_provider,
)


def test_sanitizer_is_called_exactly_once_even_with_three_candidates(model_specs, sanitizer):
    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: failing_provider(MODEL_B, FailureCode.UPSTREAM_RATE_LIMITED),
        MODEL_C: ok_provider(MODEL_C, "answer from the third model"),
    }
    orchestrator = build_orchestrator(model_specs, providers, sanitizer=sanitizer)
    request = ChatRequest(
        messages=(Message("user", "contact me at member@example.com"),),
        route=RouteSpec(MODEL_A, (MODEL_B, MODEL_C)),
    )

    orchestrator.execute(request)

    # the sanitizer ran once for the whole degradation chain
    assert sanitizer.calls == 1


def test_every_candidate_receives_the_same_sanitized_messages(model_specs, sanitizer):
    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: failing_provider(MODEL_B, FailureCode.UPSTREAM_RATE_LIMITED),
        MODEL_C: ok_provider(MODEL_C, "answer from the third model"),
    }
    orchestrator = build_orchestrator(model_specs, providers, sanitizer=sanitizer)
    request = ChatRequest(
        messages=(Message("user", "phone 13800138000 and card 6222020200012345"),),
        route=RouteSpec(MODEL_A, (MODEL_B, MODEL_C)),
    )

    orchestrator.execute(request)

    sent_a = providers[MODEL_A].calls[0]
    sent_b = providers[MODEL_B].calls[0]
    sent_c = providers[MODEL_C].calls[0]
    assert sent_a == sent_b == sent_c

    # the raw sensitive values never reach the provider
    payload = sent_c[0].content
    assert "13800138000" not in payload
    assert "6222020200012345" not in payload
    assert "[REDACTED_PHONE]" in payload
    assert "[REDACTED_CARD]" in payload


def test_the_raw_prompt_never_reaches_a_provider(model_specs, sanitizer):
    providers = {
        MODEL_A: ok_provider(MODEL_A),
    }
    orchestrator = build_orchestrator(model_specs, providers, sanitizer=sanitizer)
    request = ChatRequest(
        messages=(Message("user", "member@example.com"),),
        route=RouteSpec(MODEL_A, ()),
    )

    orchestrator.execute(request)

    sent = providers[MODEL_A].calls[0][0].content
    assert "member@example.com" not in sent
    assert "[REDACTED_EMAIL]" in sent
