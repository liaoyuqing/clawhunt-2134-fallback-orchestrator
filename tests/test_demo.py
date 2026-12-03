"""The demo scenarios mirror the four acceptance criteria."""
from __future__ import annotations

from fallback_orchestrator.demo import (
    MODEL_A,
    MODEL_B,
    MODEL_C,
    scenario_all_failed,
    scenario_circuit_open,
    scenario_context_window,
    scenario_fallback_disabled,
)


def test_demo_scenario_ac1():
    result = scenario_circuit_open()
    assert result["model_id"] == MODEL_B
    assert result["fallback_used"] is True
    assert result["switches"][0]["reason"] == "circuit_open"


def test_demo_scenario_ac2():
    result = scenario_context_window()
    assert result["model_id"] == MODEL_C
    reasons = [attempt["reason_code"] for attempt in result["attempts"]]
    assert "capability_mismatch" in reasons


def test_demo_scenario_ac3():
    result = scenario_all_failed()
    assert result["code"] == "ALL_PROVIDERS_FAILED"
    assert len(result["failure_reasons"]) == 3


def test_demo_scenario_ac4():
    result = scenario_fallback_disabled()
    assert result["code"] == "PREFERRED_PROVIDER_FAILED"
    assert result["model_b_calls"] == 0
