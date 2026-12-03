"""Per-model circuit breaker used as a skip condition of the chain."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable


@dataclass
class _BreakerState:
    failures: int = 0
    opened_at: float | None = None


class CircuitBreaker:
    """Opens after ``failure_threshold`` consecutive failures.

    An open breaker means the model is skipped before the first upstream call,
    with reason ``circuit_open``. After ``reset_after_seconds`` the breaker
    closes again and the model may be tried once more.
    """

    def __init__(
        self,
        failure_threshold: int = 3,
        reset_after_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.reset_after_seconds = reset_after_seconds
        self._clock = clock
        self._states: dict[str, _BreakerState] = {}

    def _state(self, model_id: str) -> _BreakerState:
        return self._states.setdefault(model_id, _BreakerState())

    def is_open(self, model_id: str) -> bool:
        state = self._states.get(model_id)
        if state is None or state.opened_at is None:
            return False
        if self._clock() - state.opened_at >= self.reset_after_seconds:
            state.opened_at = None
            state.failures = 0
            return False
        return True

    def record_failure(self, model_id: str) -> None:
        state = self._state(model_id)
        state.failures += 1
        if state.failures >= self.failure_threshold:
            state.opened_at = self._clock()

    def record_success(self, model_id: str) -> None:
        state = self._state(model_id)
        state.failures = 0
        state.opened_at = None

    def force_open(self, model_id: str) -> None:
        state = self._state(model_id)
        state.failures = max(self.failure_threshold, state.failures)
        state.opened_at = self._clock()

    def state_of(self, model_id: str) -> str:
        return "open" if self.is_open(model_id) else "closed"
