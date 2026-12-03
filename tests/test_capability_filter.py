"""The capability filter rules and the token estimation algorithm."""
from __future__ import annotations

from fallback_orchestrator.capabilities import CapabilityFilter, CharsPerTokenEstimator
from fallback_orchestrator.errors import FallbackReason
from fallback_orchestrator.models import ChatRequest, Message, ModelSpec, ResponseFormat, RouteSpec

from conftest import MODEL_A, MODEL_B


def _request(**kwargs) -> ChatRequest:
    """Helper that builds a request without touching the routing table."""
    payload = {"messages": (Message("user", "hi"),), "route": RouteSpec("fictional-model-a", ())}
    payload.update(kwargs)
    return ChatRequest(**payload)


def test_token_estimation_formula_is_documented_and_reproducible():
    estimator = CharsPerTokenEstimator()
    messages = (Message("user", "abcd"), Message("assistant", "ab"))
    # 3 priming + (4 + ceil(4/4)) + (4 + ceil(2/4))
    assert estimator.estimate(messages) == 3 + 5 + 5


def test_token_estimation_grows_with_the_prompt_length():
    estimator = CharsPerTokenEstimator()
    short = estimator.estimate((Message("user", "a" * 40),))
    long = estimator.estimate((Message("user", "a" * 4000),))
    assert long > short
    assert long == 3 + 4 + 1000


def test_vendor_disabled_is_rejected():
    filter_ = CapabilityFilter()
    spec = ModelSpec(MODEL_B, "vendor-beta", context_window=1024, vendor_enabled=False)
    decision = filter_.evaluate(_request(), spec)
    assert decision.allowed is False
    assert decision.reason == FallbackReason.CAPABILITY_MISMATCH
    assert decision.detail == "vendor_disabled"


def test_model_disabled_is_rejected():
    filter_ = CapabilityFilter()
    spec = ModelSpec(MODEL_B, "vendor-beta", context_window=1024, model_enabled=False)
    decision = filter_.evaluate(_request(), spec)
    assert decision.allowed is False
    assert decision.detail == "model_disabled"


def test_json_schema_without_support_and_without_downgrade_is_rejected():
    filter_ = CapabilityFilter()
    request = _request(response_format=ResponseFormat(type="json_schema", schema={"type": "object"}))
    spec = ModelSpec(MODEL_B, "vendor-beta", context_window=1024, supports_json_schema=False)
    decision = filter_.evaluate(request, spec)
    assert decision.allowed is False
    assert decision.reason == FallbackReason.CAPABILITY_MISMATCH
    assert decision.detail == "json_schema_not_supported"


def test_json_schema_with_downgrade_plan_is_allowed():
    filter_ = CapabilityFilter()
    request = _request(
        response_format=ResponseFormat(type="json_schema", schema={"type": "object"}, downgrade="text"),
    )
    spec = ModelSpec(MODEL_B, "vendor-beta", context_window=1024, supports_json_schema=False)
    decision = filter_.evaluate(request, spec)
    assert decision.allowed is True
    assert decision.downgraded is True
    assert decision.effective_format is not None
    assert decision.effective_format.type == "text"


def test_streaming_on_a_model_without_stream_support_is_rejected():
    filter_ = CapabilityFilter()
    request = _request(stream=True)
    spec = ModelSpec(MODEL_B, "vendor-beta", context_window=1024, supports_streaming=False)
    decision = filter_.evaluate(request, spec)
    assert decision.allowed is False
    assert decision.reason == FallbackReason.CAPABILITY_MISMATCH
    assert decision.detail == "streaming_not_supported"


def test_prompt_beyond_the_context_window_is_rejected():
    filter_ = CapabilityFilter()
    request = _request(messages=(Message("user", "x" * 4000),))
    spec = ModelSpec(MODEL_B, "vendor-beta", context_window=512)
    decision = filter_.evaluate(request, spec)
    assert decision.allowed is False
    assert decision.reason == FallbackReason.CAPABILITY_MISMATCH
    assert decision.detail == "estimated_prompt_tokens_exceed_context_window"


def test_a_usable_model_passes_every_rule():
    filter_ = CapabilityFilter()
    spec = ModelSpec(MODEL_A, "vendor-alpha", context_window=8192)
    decision = filter_.evaluate(_request(), spec)
    assert decision.allowed is True
    assert decision.reason is None
