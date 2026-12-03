"""The circuit breaker as a skip condition of the degradation chain."""
from __future__ import annotations

from fallback_orchestrator.circuit import CircuitBreaker


def test_breaker_opens_after_the_configured_number_of_failures():
    breaker = CircuitBreaker(failure_threshold=3)
    for _ in range(2):
        breaker.record_failure("model-x")
    assert breaker.is_open("model-x") is False
    breaker.record_failure("model-x")
    assert breaker.is_open("model-x") is True
    assert breaker.state_of("model-x") == "open"


def test_a_success_resets_the_breaker():
    breaker = CircuitBreaker(failure_threshold=2)
    breaker.record_failure("model-x")
    breaker.record_success("model-x")
    breaker.record_failure("model-x")
    assert breaker.is_open("model-x") is False


def test_an_open_breaker_closes_again_after_the_reset_window():
    now = {"value": 1000.0}
    breaker = CircuitBreaker(failure_threshold=1, reset_after_seconds=60.0, clock=lambda: now["value"])
    breaker.force_open("model-x")
    assert breaker.is_open("model-x") is True
    now["value"] = 1061.0
    assert breaker.is_open("model-x") is False


def test_an_unknown_model_is_not_open():
    breaker = CircuitBreaker()
    assert breaker.is_open("never-seen") is False
