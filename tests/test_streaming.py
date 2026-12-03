"""Streaming: a switch is only allowed before the first byte was emitted."""
from __future__ import annotations

import pytest

from fallback_orchestrator.errors import FailureCode, StreamInterruptedError
from fallback_orchestrator.models import ChatRequest, Message, RouteSpec
from fallback_orchestrator.providers import FlakyStreamProvider, ProviderResponse, ScriptedProvider

from conftest import (
    MODEL_A,
    MODEL_B,
    MODEL_C,
    build_orchestrator,
    ok_provider,
)


def _request() -> ChatRequest:
    return ChatRequest(
        messages=(Message("user", "hello"),),
        route=RouteSpec(MODEL_A, (MODEL_B, MODEL_C)),
        stream=True,
    )


def test_switch_is_possible_when_the_first_model_fails_before_the_first_byte(model_specs):
    providers = {
        MODEL_A: FlakyStreamProvider(MODEL_A, fail_before_first_byte=True),
        MODEL_B: ScriptedProvider(MODEL_B, [ProviderResponse(MODEL_B, "streamed from model b")]),
    }
    orchestrator = build_orchestrator(model_specs, providers)

    result = orchestrator.stream(_request())

    chunks = b"".join(result.generator)
    assert chunks == b"streamed from model b"
    assert result.model_id == MODEL_B
    assert result.fallback_used is True


def test_no_switch_happens_after_the_first_byte_was_emitted(model_specs):
    providers = {
        MODEL_A: FlakyStreamProvider(MODEL_A, fail_after_first_byte=True),
        MODEL_B: ScriptedProvider(MODEL_B, [ProviderResponse(MODEL_B, "streamed from model b")]),
    }
    orchestrator = build_orchestrator(model_specs, providers)

    result = orchestrator.stream(_request())

    # the first chunk was delivered
    first = next(result.generator)
    assert first == b"streamed"

    # the stream fails, but no other model is called any more
    with pytest.raises(StreamInterruptedError):
        next(result.generator)
    assert len(providers[MODEL_B].calls) == 0


def test_streaming_model_without_stream_support_is_skipped(model_specs):
    from dataclasses import replace

    specs = dict(model_specs)
    specs[MODEL_B] = replace(specs[MODEL_B], supports_streaming=False)
    providers = {
        MODEL_A: FlakyStreamProvider(MODEL_A, fail_before_first_byte=True),
        MODEL_B: ScriptedProvider(MODEL_B, [ProviderResponse(MODEL_B, "must not be called")]),
        MODEL_C: ScriptedProvider(MODEL_C, [ProviderResponse(MODEL_C, "streamed from model c")]),
    }
    orchestrator = build_orchestrator(specs, providers)

    result = orchestrator.stream(_request())

    chunks = b"".join(result.generator)
    assert chunks == b"streamed from model c"
    assert len(providers[MODEL_B].calls) == 0
    skipped = [a for a in result.attempts if a.model_id == MODEL_B][0]
    assert skipped.reason_code == "capability_mismatch"
    assert skipped.detail == "streaming_not_supported"
