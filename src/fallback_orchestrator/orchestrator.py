"""The FallbackOrchestrator: degradation chain orchestration for the gateway.

Behaviour required by the order:

* the preferred model is tried first; when its retries are exhausted or its
  circuit breaker is open, the next model of the route ``fallback_model_ids``
  is tried, in order;
* a candidate is skipped when its breaker is open, when its vendor or the
  model itself is disabled, or when it does not satisfy the requested
  capabilities (json_schema without a downgrade plan, streaming, prompt token
  budget larger than the context window);
* every switch writes a record with from_model / to_model / reason, and the
  reason is one of retry_exhausted / circuit_open / capability_mismatch;
* the prompt is sanitized exactly once and the same sanitized messages are
  reused for every candidate of the chain;
* a streaming request may only switch while no byte has been emitted yet;
* when every candidate is exhausted the caller gets ALL_PROVIDERS_FAILED with
  one stable reason code per model and never the raw upstream error text.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any, Callable, Iterator, Sequence

from .capabilities import CapabilityFilter, CharsPerTokenEstimator
from .circuit import CircuitBreaker
from .config import GatewayConfig
from .errors import (
    AllProvidersFailedError,
    FallbackDisabledError,
    FallbackReason,
    FailureCode,
    ProviderError,
    StreamInterruptedError,
)
from .logging import Attempt, SwitchLog, SwitchRecord
from .models import ChatRequest, Message, ModelSpec
from .providers import ProviderRegistry
from .sanitizer import MessageSanitizer, RegexPiiSanitizer


@dataclass(frozen=True)
class CompletionResult:
    """Result of a non-streaming orchestrated call."""

    model_id: str
    content: str
    fallback_used: bool
    attempts: list[Attempt] = field(default_factory=list)
    switch_records: list[SwitchRecord] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def attempts_summary(self) -> list[dict[str, Any]]:
        return [attempt.to_dict() for attempt in self.attempts]


@dataclass(frozen=True)
class StreamResult:
    """Result of an orchestrated streaming call."""

    model_id: str
    generator: Iterator[bytes]
    fallback_used: bool
    attempts: list[Attempt] = field(default_factory=list)
    switch_records: list[SwitchRecord] = field(default_factory=list)

    @property
    def attempts_summary(self) -> list[dict[str, Any]]:
        return [attempt.to_dict() for attempt in self.attempts]


class FallbackOrchestrator:
    """Orchestrates one request over the degradation chain of its route."""

    def __init__(
        self,
        registry: ProviderRegistry,
        *,
        breaker: CircuitBreaker | None = None,
        sanitizer: MessageSanitizer | None = None,
        capability_filter: CapabilityFilter | None = None,
        config: GatewayConfig | None = None,
        switch_log: SwitchLog | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.registry = registry
        self.config = config or GatewayConfig()
        self.breaker = breaker or CircuitBreaker(
            failure_threshold=self.config.breaker_failure_threshold,
            reset_after_seconds=self.config.breaker_reset_seconds,
        )
        self.sanitizer = sanitizer or RegexPiiSanitizer()
        self.capability_filter = capability_filter or CapabilityFilter(
            CharsPerTokenEstimator(
                chars_per_token=self.config.chars_per_token,
                tokens_per_message=self.config.tokens_per_message,
                priming_tokens=self.config.priming_tokens,
            )
        )
        self.switch_log = switch_log if switch_log is not None else SwitchLog()
        self._sleep = sleep

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _chain(self, request: ChatRequest) -> list[str]:
        """Preferred model first, then the ordered fallback chain."""
        chain = [request.route.preferred_model_id]
        for model_id in request.route.fallback_model_ids:
            if model_id not in chain:
                chain.append(model_id)
        return chain

    def _candidates(self, request: ChatRequest) -> list[str]:
        """Chain of the request; only the preferred model when fallback is off."""
        chain = self._chain(request)
        if not self.config.allow_fallback:
            return chain[:1]
        return chain

    def _spec(self, model_id: str) -> ModelSpec:
        spec = self.registry.model(model_id)
        if spec is None:
            raise ProviderError(FailureCode.MODEL_NOT_REGISTERED, retryable=False)
        return spec

    def _sanitize_once(self, request: ChatRequest) -> list[Message]:
        """Sanitize the prompt exactly once; the result is reused for all.

        The whole degradation chain reuses this list, so no candidate ever
        sees the raw prompt and the sanitizer is never called twice.
        """
        return list(self.sanitizer.sanitize(request.messages))

    def _write_switch(
        self,
        request: ChatRequest,
        from_model: str,
        to_model: str,
        reason: FallbackReason,
    ) -> SwitchRecord:
        record = SwitchRecord(
            from_model=from_model,
            to_model=to_model,
            reason=reason,
            request_id=request.request_id,
        )
        self.switch_log.write(record)
        return record

    def _skip_reason(
        self,
        request: ChatRequest,
        model_id: str,
        messages: Sequence[Message],
    ) -> tuple[FallbackReason, str] | None:
        """Return the skip reason of a candidate, or None when it may run."""
        spec = self.registry.model(model_id)
        if spec is None:
            return FallbackReason.CAPABILITY_MISMATCH, "model_not_registered"
        if self.breaker.is_open(model_id):
            return FallbackReason.CIRCUIT_OPEN, "circuit_open"
        decision = self.capability_filter.evaluate(request, spec, messages)
        if not decision.allowed:
            reason = decision.reason or FallbackReason.CAPABILITY_MISMATCH
            return reason, decision.detail
        return None

    def _retry_budget(self) -> int:
        return max(1, self.config.retry_max_attempts)

    def _advance(
        self,
        request: ChatRequest,
        records: list[SwitchRecord],
        candidates: list[str],
        index: int,
        reason: FallbackReason,
    ) -> int:
        """Move to the next candidate and write the switch record."""
        next_index = index + 1
        if next_index >= len(candidates):
            return next_index
        records.append(
            self._write_switch(request, candidates[index], candidates[next_index], reason)
        )
        return next_index

    # ------------------------------------------------------------------
    # non streaming
    # ------------------------------------------------------------------
    def execute(self, request: ChatRequest) -> CompletionResult:
        """Run the request over the degradation chain."""
        candidates = self._candidates(request)
        sanitized = self._sanitize_once(request)
        attempts: list[Attempt] = []
        records: list[SwitchRecord] = []
        index = 0

        while index < len(candidates):
            model_id = candidates[index]

            skip = self._skip_reason(request, model_id, sanitized)
            if skip is not None:
                reason, detail = skip
                spec = self.registry.model(model_id)
                attempts.append(
                    Attempt(
                        model_id=model_id,
                        vendor=spec.vendor if spec else "unknown",
                        status="skipped",
                        reason_code=reason.value,
                        switch_reason=reason.value,
                        detail=detail,
                        upstream_calls=0,
                    )
                )
                if not self.config.allow_fallback:
                    # No fallback model exists, so the request cannot be served.
                    raise AllProvidersFailedError(attempts)
                index = self._advance(request, records, candidates, index, reason)
                continue

            spec = self._spec(model_id)
            provider = self.registry.provider(model_id)
            if provider is None:
                attempts.append(
                    Attempt(
                        model_id=model_id,
                        vendor=spec.vendor,
                        status="failed",
                        reason_code=FailureCode.MODEL_NOT_REGISTERED.value,
                        switch_reason=FallbackReason.RETRY_EXHAUSTED.value,
                        detail="provider_not_registered",
                        upstream_calls=0,
                    )
                )
                if not self.config.allow_fallback:
                    raise FallbackDisabledError(
                        attempts,
                        model_id=model_id,
                        reason_code=FailureCode.MODEL_NOT_REGISTERED.value,
                    )
                index = self._advance(
                    request, records, candidates, index, FallbackReason.RETRY_EXHAUSTED
                )
                continue

            upstream_calls = 0
            last_code = FailureCode.UPSTREAM_UNKNOWN_ERROR.value
            succeeded = False
            content = ""
            prompt_tokens = 0
            completion_tokens = 0
            for attempt_index in range(self._retry_budget()):
                try:
                    upstream_calls += 1
                    response = provider.complete(
                        model_id=model_id,
                        messages=sanitized,
                        max_tokens=request.max_tokens,
                        response_format=request.response_format,
                    )
                except ProviderError as exc:
                    last_code = exc.code.value
                    self.breaker.record_failure(model_id)
                    if attempt_index + 1 < self._retry_budget():
                        if self.config.retry_backoff_seconds > 0:
                            self._sleep(self.config.retry_backoff_seconds)
                        continue
                    break
                succeeded = True
                content = response.content
                prompt_tokens = response.prompt_tokens
                completion_tokens = response.completion_tokens
                break

            if succeeded:
                self.breaker.record_success(model_id)
                attempts.append(
                    Attempt(
                        model_id=model_id,
                        vendor=spec.vendor,
                        status="succeeded",
                        reason_code="ok",
                        upstream_calls=upstream_calls,
                    )
                )
                return CompletionResult(
                    model_id=model_id,
                    content=content,
                    fallback_used=model_id != candidates[0],
                    attempts=attempts,
                    switch_records=records,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                )

            attempts.append(
                Attempt(
                    model_id=model_id,
                    vendor=spec.vendor,
                    status="failed",
                    reason_code=last_code,
                    switch_reason=FallbackReason.RETRY_EXHAUSTED.value,
                    detail="retry_budget_exhausted",
                    upstream_calls=upstream_calls,
                )
            )
            if not self.config.allow_fallback:
                raise FallbackDisabledError(
                    attempts,
                    model_id=model_id,
                    reason_code=last_code,
                )
            index = self._advance(
                request, records, candidates, index, FallbackReason.RETRY_EXHAUSTED
            )

        raise AllProvidersFailedError(attempts)

    # ------------------------------------------------------------------
    # streaming
    # ------------------------------------------------------------------
    def stream(self, request: ChatRequest) -> StreamResult:
        """Run the request over the degradation chain and return a stream.

        The candidate selection happens before the first byte is handed out,
        so a failing candidate may still be replaced. Once a byte was
        emitted the chain is frozen and no other model is called.
        """
        candidates = self._candidates(request)
        sanitized = self._sanitize_once(request)
        attempts: list[Attempt] = []
        records: list[SwitchRecord] = []
        index = 0

        while index < len(candidates):
            model_id = candidates[index]

            skip = self._skip_reason(request, model_id, sanitized)
            if skip is not None:
                reason, detail = skip
                spec = self.registry.model(model_id)
                attempts.append(
                    Attempt(
                        model_id=model_id,
                        vendor=spec.vendor if spec else "unknown",
                        status="skipped",
                        reason_code=reason.value,
                        switch_reason=reason.value,
                        detail=detail,
                        upstream_calls=0,
                    )
                )
                if not self.config.allow_fallback:
                    raise AllProvidersFailedError(attempts)
                index = self._advance(request, records, candidates, index, reason)
                continue

            spec = self._spec(model_id)
            provider = self.registry.provider(model_id)
            if provider is None:
                attempts.append(
                    Attempt(
                        model_id=model_id,
                        vendor=spec.vendor,
                        status="failed",
                        reason_code=FailureCode.MODEL_NOT_REGISTERED.value,
                        switch_reason=FallbackReason.RETRY_EXHAUSTED.value,
                        detail="provider_not_registered",
                        upstream_calls=0,
                    )
                )
                if not self.config.allow_fallback:
                    raise FallbackDisabledError(
                        attempts,
                        model_id=model_id,
                        reason_code=FailureCode.MODEL_NOT_REGISTERED.value,
                    )
                index = self._advance(
                    request, records, candidates, index, FallbackReason.RETRY_EXHAUSTED
                )
                continue

            upstream_calls = 0
            last_code = FailureCode.UPSTREAM_UNKNOWN_ERROR.value
            first_chunk: bytes | None = None
            iterator: Iterator[bytes] | None = None
            for attempt_index in range(self._retry_budget()):
                try:
                    upstream_calls += 1
                    iterator = provider.stream(
                        model_id=model_id,
                        messages=sanitized,
                        max_tokens=request.max_tokens,
                        response_format=request.response_format,
                    )
                    first_chunk = next(iterator)
                except StopIteration:
                    last_code = FailureCode.UPSTREAM_INVALID_RESPONSE.value
                    iterator = None
                    break
                except ProviderError as exc:
                    last_code = exc.code.value
                    self.breaker.record_failure(model_id)
                    iterator = None
                    if attempt_index + 1 < self._retry_budget():
                        if self.config.retry_backoff_seconds > 0:
                            self._sleep(self.config.retry_backoff_seconds)
                        continue
                    break
                else:
                    break

            if first_chunk is not None and iterator is not None:
                self.breaker.record_success(model_id)
                attempts.append(
                    Attempt(
                        model_id=model_id,
                        vendor=spec.vendor,
                        status="succeeded",
                        reason_code="ok",
                        upstream_calls=upstream_calls,
                    )
                )
                generator = self._stream_body(iterator, first_chunk, model_id, attempts)
                return StreamResult(
                    model_id=model_id,
                    generator=generator,
                    fallback_used=model_id != candidates[0],
                    attempts=attempts,
                    switch_records=records,
                )

            attempts.append(
                Attempt(
                    model_id=model_id,
                    vendor=spec.vendor,
                    status="failed",
                    reason_code=last_code,
                    switch_reason=FallbackReason.RETRY_EXHAUSTED.value,
                    detail="retry_budget_exhausted",
                    upstream_calls=upstream_calls,
                )
            )
            if not self.config.allow_fallback:
                raise FallbackDisabledError(
                    attempts,
                    model_id=model_id,
                    reason_code=last_code,
                )
            index = self._advance(
                request, records, candidates, index, FallbackReason.RETRY_EXHAUSTED
            )

        raise AllProvidersFailedError(attempts)

    def _stream_body(
        self,
        iterator: Iterator[bytes],
        first_chunk: bytes,
        model_id: str,
        attempts: list[Attempt],
    ) -> Iterator[bytes]:
        """Yield the stream body; no provider switch is possible any more."""
        yield first_chunk
        try:
            for chunk in iterator:
                yield chunk
        except ProviderError as exc:
            # The first byte already reached the caller: the chain must not
            # switch any more, the stream is truncated instead.
            for attempt in attempts:
                if attempt.model_id == model_id:
                    attempt.status = "interrupted"
                    attempt.reason_code = FailureCode.STREAM_INTERRUPTED.value
                    break
            raise StreamInterruptedError(model_id) from exc
