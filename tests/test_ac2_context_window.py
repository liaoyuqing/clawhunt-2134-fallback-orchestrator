"""AC2: the prompt does not fit into the context window of the fallback model.

Expected: the fallback model is skipped, the skip is recorded with
``capability_mismatch`` and the next model of the chain answers.
"""
from __future__ import annotations

from fallback_orchestrator.capabilities import CharsPerTokenEstimator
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

# 200 repetitions of a 24 character phrase: about 1200 estimated tokens.
LONG_PROMPT = "member space review note. " * 200


def test_model_beyond_its_context_window_is_skipped_with_capability_mismatch(
    model_specs,
):
    # model b has a context window of 512 tokens, the prompt needs more.
    estimator = CharsPerTokenEstimator()
    estimated_tokens = estimator.estimate((Message("user", LONG_PROMPT),))
    assert estimated_tokens > model_specs[MODEL_B].context_window
    assert estimated_tokens <= model_specs[MODEL_C].context_window

    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: ok_provider(MODEL_B, "model b should never be called"),
        MODEL_C: ok_provider(MODEL_C, "answer from the third model"),
    }
    orchestrator = build_orchestrator(model_specs, providers)
    request = ChatRequest(
        messages=(Message("user", LONG_PROMPT),),
        route=RouteSpec(MODEL_A, (MODEL_B, MODEL_C)),
    )

    result = orchestrator.execute(request)

    # model b was skipped, it never received an upstream call
    assert len(providers[MODEL_B].calls) == 0
    assert result.model_id == MODEL_C
    assert result.fallback_used is True

    # the skip is recorded with capability_mismatch
    skipped = [attempt for attempt in result.attempts if attempt.model_id == MODEL_B]
    assert len(skipped) == 1
    assert skipped[0].status == "skipped"
    assert skipped[0].reason_code == FallbackReason.CAPABILITY_MISMATCH.value
    assert skipped[0].switch_reason == FallbackReason.CAPABILITY_MISMATCH.value
    assert skipped[0].detail == "estimated_prompt_tokens_exceed_context_window"

    # the switch record of the skipped model uses capability_mismatch
    reasons = [record.reason for record in result.switch_records]
    assert FallbackReason.CAPABILITY_MISMATCH in reasons
    assert all(record.reason_value in FallbackReason.values() for record in result.switch_records)


def test_json_schema_without_downgrade_plan_is_skipped_with_capability_mismatch(
    model_specs,
):
    """A model that cannot honour json_schema is skipped when no downgrade is planned."""
    from dataclasses import replace

    from fallback_orchestrator.models import ResponseFormat

    # the third model of the chain does support json_schema
    specs = dict(model_specs)
    specs[MODEL_C] = replace(specs[MODEL_C], supports_json_schema=True)

    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: ok_provider(MODEL_B, "model b does not support json schema"),
        MODEL_C: ok_provider(MODEL_C, "answer from the third model"),
    }
    orchestrator = build_orchestrator(specs, providers)
    request = ChatRequest(
        messages=(Message("user", "give me a json object"),),
        route=RouteSpec(MODEL_A, (MODEL_B, MODEL_C)),
        response_format=ResponseFormat(
            type="json_schema",
            schema={"type": "object"},
            downgrade=None,
        ),
    )

    result = orchestrator.execute(request)

    assert len(providers[MODEL_B].calls) == 0
    skipped = [attempt for attempt in result.attempts if attempt.model_id == MODEL_B][0]
    assert skipped.reason_code == FallbackReason.CAPABILITY_MISMATCH.value
    assert skipped.detail == "json_schema_not_supported"


def test_json_schema_with_downgrade_plan_is_allowed(
    model_specs,
):
    """A planned downgrade makes the model usable instead of skipping it."""
    from fallback_orchestrator.models import ResponseFormat

    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: ok_provider(MODEL_B, "model b answers with a json object"),
    }
    orchestrator = build_orchestrator(model_specs, providers)
    request = ChatRequest(
        messages=(Message("user", "give me a json object"),),
        route=RouteSpec(MODEL_A, (MODEL_B,)),
        response_format=ResponseFormat(
            type="json_schema",
            schema={"type": "object"},
            downgrade="text",
        ),
    )

    result = orchestrator.execute(request)

    assert result.model_id == MODEL_B
    assert len(providers[MODEL_B].calls) == 1
