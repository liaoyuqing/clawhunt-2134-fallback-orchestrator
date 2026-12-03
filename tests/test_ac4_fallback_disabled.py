"""AC4: allow_fallback=false.

Expected: when the preferred model fails, the request fails directly and
no fallback model is called at all (call counter stays at zero).
"""
from __future__ import annotations

import pytest

from fallback_orchestrator.errors import FailureCode
from fallback_orchestrator.models import ChatRequest, Message, RouteSpec
from fallback_orchestrator.orchestrator import FallbackDisabledError

from conftest import (
    MODEL_A,
    MODEL_B,
    MODEL_C,
    build_orchestrator,
    failing_provider,
    ok_provider,
)


def test_no_fallback_model_is_called_when_fallback_is_disabled(
    model_specs,
):
    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: ok_provider(MODEL_B, "model b must not be called"),
        MODEL_C: ok_provider(MODEL_C, "model c must not be called"),
    }
    orchestrator = build_orchestrator(model_specs, providers, allow_fallback=False)
    request = ChatRequest(
        messages=(Message("user", "hello"),),
        route=RouteSpec(MODEL_A, (MODEL_B, MODEL_C)),
    )

    with pytest.raises(FallbackDisabledError) as excinfo:
        orchestrator.execute(request)

    # the fallback models were never called
    assert len(providers[MODEL_B].calls) == 0
    assert len(providers[MODEL_C].calls) == 0
    # only the preferred model was called, once per retry attempt
    assert len(providers[MODEL_A].calls) == 1

    error = excinfo.value
    assert error.code == "PREFERRED_PROVIDER_FAILED"
    assert len(error.attempts) == 1
    assert error.attempts[0].model_id == MODEL_A
    assert error.attempts[0].status == "failed"


def test_fallback_disabled_reports_the_failure_code_without_upstream_text(
    model_specs,
):
    import json

    from conftest import UPSTREAM_SECRET_TEXT

    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: ok_provider(MODEL_B, "model b must not be called"),
    }
    orchestrator = build_orchestrator(model_specs, providers, allow_fallback=False)
    request = ChatRequest(
        messages=(Message("user", "hello"),),
        route=RouteSpec(MODEL_A, (MODEL_B,)),
    )

    with pytest.raises(FallbackDisabledError) as excinfo:
        orchestrator.execute(request)

    payload = json.dumps(excinfo.value.to_payload(), ensure_ascii=False)
    assert UPSTREAM_SECRET_TEXT not in payload
    assert len(providers[MODEL_B].calls) == 0
