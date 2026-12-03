"""Switch records: from_model / to_model / reason, with the three reasons only."""
from __future__ import annotations

import pytest

from fallback_orchestrator.errors import AllProvidersFailedError, FallbackReason, FailureCode
from fallback_orchestrator.logging import SwitchLog, SwitchRecord
from fallback_orchestrator.models import ChatRequest, Message, RouteSpec

from conftest import (
    MODEL_A,
    MODEL_B,
    MODEL_C,
    build_orchestrator,
    failing_provider,
    ok_provider,
)


def test_switch_record_is_written_for_each_switch(model_specs, simple_request):
    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: failing_provider(MODEL_B, FailureCode.UPSTREAM_RATE_LIMITED),
        MODEL_C: ok_provider(MODEL_C, "answer from the third model"),
    }
    log = SwitchLog()
    orchestrator = build_orchestrator(model_specs, providers, switch_log=log)

    result = orchestrator.execute(simple_request)

    assert len(log.records) == 2
    first, second = log.records
    assert (first.from_model, first.to_model, first.reason_value) == (
        MODEL_A,
        MODEL_B,
        FallbackReason.RETRY_EXHAUSTED.value,
    )
    assert (second.from_model, second.to_model, second.reason_value) == (
        MODEL_B,
        MODEL_C,
        FallbackReason.RETRY_EXHAUSTED.value,
    )
    assert log.to_list() == [
        {"from_model": MODEL_A, "to_model": MODEL_B, "reason": "retry_exhausted"},
        {"from_model": MODEL_B, "to_model": MODEL_C, "reason": "retry_exhausted"},
    ]


def test_switch_log_rejects_a_reason_outside_the_three_allowed_values():
    log = SwitchLog()
    with pytest.raises(ValueError):
        log.write(SwitchRecord(MODEL_A, MODEL_B, "some_other_reason"))  # type: ignore[arg-type]


def test_switch_record_contains_only_the_three_fields(model_specs, simple_request):
    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: ok_provider(MODEL_B),
    }
    log = SwitchLog()
    orchestrator = build_orchestrator(model_specs, providers, switch_log=log)
    orchestrator.execute(simple_request)

    record = log.records[0]
    assert set(record.to_dict()) == {"from_model", "to_model", "reason"}
    assert record.reason_value in FallbackReason.values()


def test_vendor_disabled_model_is_skipped_with_capability_mismatch(model_specs, simple_request):
    from dataclasses import replace

    specs = dict(model_specs)
    specs[MODEL_B] = replace(specs[MODEL_B], vendor_enabled=False)
    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: ok_provider(MODEL_B, "must not be called"),
        MODEL_C: ok_provider(MODEL_C, "answer from the third model"),
    }
    log = SwitchLog()
    orchestrator = build_orchestrator(specs, providers, switch_log=log)

    result = orchestrator.execute(simple_request)

    assert len(providers[MODEL_B].calls) == 0
    skipped = [a for a in result.attempts if a.model_id == MODEL_B][0]
    assert skipped.reason_code == "capability_mismatch"
    assert skipped.detail == "vendor_disabled"


def test_model_disabled_is_skipped_with_capability_mismatch(model_specs, simple_request):
    from dataclasses import replace

    specs = dict(model_specs)
    specs[MODEL_C] = replace(specs[MODEL_C], model_enabled=False)
    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: failing_provider(MODEL_B, FailureCode.UPSTREAM_RATE_LIMITED),
        MODEL_C: ok_provider(MODEL_C, "must not be called"),
    }
    orchestrator = build_orchestrator(specs, providers)

    with pytest.raises(AllProvidersFailedError) as excinfo:
        orchestrator.execute(simple_request)

    assert len(providers[MODEL_C].calls) == 0
    skipped = [a for a in excinfo.value.attempts if a.model_id == MODEL_C][0]
    assert skipped.reason_code == "capability_mismatch"
    assert skipped.detail == "model_disabled"
