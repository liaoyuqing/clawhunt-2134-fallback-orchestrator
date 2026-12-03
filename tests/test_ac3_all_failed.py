"""AC3: all three models fail.

Expected: the answer is 502 ALL_PROVIDERS_FAILED, it lists three failure
reasons and it does not contain the raw upstream error text.
"""
from __future__ import annotations

import json

import pytest

from fallback_orchestrator.errors import ALL_PROVIDERS_FAILED, AllProvidersFailedError, FailureCode

from conftest import (
    MODEL_A,
    MODEL_B,
    MODEL_C,
    UPSTREAM_SECRET_TEXT,
    build_orchestrator,
    failing_provider,
)


def test_three_failing_models_produce_502_with_three_failure_reasons(
    model_specs,
    simple_request,
):
    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: failing_provider(MODEL_B, FailureCode.UPSTREAM_RATE_LIMITED),
        MODEL_C: failing_provider(MODEL_C, FailureCode.UPSTREAM_SERVER_ERROR),
    }
    orchestrator = build_orchestrator(model_specs, providers)

    with pytest.raises(AllProvidersFailedError) as excinfo:
        orchestrator.execute(simple_request)

    error = excinfo.value
    assert error.code == ALL_PROVIDERS_FAILED
    assert error.code == "ALL_PROVIDERS_FAILED"

    # exactly three reasons, one per model, in chain order
    assert len(error.failure_reasons) == 3
    assert error.failure_reasons == [
        FailureCode.UPSTREAM_TIMEOUT.value,
        FailureCode.UPSTREAM_RATE_LIMITED.value,
        FailureCode.UPSTREAM_SERVER_ERROR.value,
    ]

    # every model of the chain was tried
    assert [attempt.model_id for attempt in error.attempts] == [MODEL_A, MODEL_B, MODEL_C]
    assert all(attempt.status == "failed" for attempt in error.attempts)
    assert len(providers[MODEL_A].calls) == 1
    assert len(providers[MODEL_B].calls) == 1
    assert len(providers[MODEL_C].calls) == 1

    # the raw upstream error text is not part of the payload
    payload = json.dumps(error.to_payload(), ensure_ascii=False)
    assert UPSTREAM_SECRET_TEXT not in payload
    assert "quota bucket exploded" not in payload


def test_all_failed_payload_carries_the_error_code_and_the_attempts(
    model_specs,
    simple_request,
):
    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: failing_provider(MODEL_B, FailureCode.UPSTREAM_RATE_LIMITED),
        MODEL_C: failing_provider(MODEL_C, FailureCode.UPSTREAM_SERVER_ERROR),
    }
    orchestrator = build_orchestrator(model_specs, providers)

    with pytest.raises(AllProvidersFailedError) as excinfo:
        orchestrator.execute(simple_request)

    payload = excinfo.value.to_payload()
    assert payload["error"]["code"] == "ALL_PROVIDERS_FAILED"
    assert len(payload["error"]["failure_reasons"]) == 3
    assert len(payload["error"]["attempts"]) == 3
    assert payload["error"]["fallback_used"] is False

    # the reason codes are stable identifiers, not sentences from the vendor
    for reason in payload["error"]["failure_reasons"]:
        assert reason.startswith("upstream_")
        assert " " not in reason
