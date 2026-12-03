"""Provider (vendor model) client interface and a scripted stub for tests.

The orchestrator never talks to a vendor SDK directly. It only uses the
protocol below, so the degradation chain can be exercised end to end with a
deterministic stub and no outbound traffic.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterator, Mapping, Protocol, Sequence

from .errors import FailureCode, ProviderError
from .models import Message, ModelSpec, ResponseFormat


@dataclass(frozen=True)
class ProviderResponse:
    """One non-streaming provider answer."""

    model_id: str
    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


class ChatProvider(Protocol):
    """Minimal contract the orchestrator needs from a vendor client."""

    def complete(
        self,
        *,
        model_id: str,
        messages: Sequence[Message],
        max_tokens: int,
        response_format: ResponseFormat,
    ) -> ProviderResponse: ...

    def stream(
        self,
        *,
        model_id: str,
        messages: Sequence[Message],
        max_tokens: int,
        response_format: ResponseFormat,
    ) -> Iterator[bytes]: ...


@dataclass
class ScriptedProvider:
    """Deterministic stub used by the unit tests and by the demo API.

    ``script`` holds the outcome of each call: a :class:`ProviderResponse` for
    success or a :class:`ProviderError` for a failure. When the script runs
    out of entries the last entry is repeated, which keeps the always-failing
    scenarios stable.
    """

    model_id: str
    script: list[ProviderResponse | ProviderError] = field(default_factory=list)
    calls: list[list[Message]] = field(default_factory=list)

    def _next_outcome(self) -> ProviderResponse | ProviderError:
        if not self.script:
            raise ProviderError(FailureCode.UPSTREAM_UNAVAILABLE, upstream_detail="empty provider script")
        index = min(len(self.calls), len(self.script) - 1)
        return self.script[index]

    def complete(
        self,
        *,
        model_id: str,
        messages: Sequence[Message],
        max_tokens: int,
        response_format: ResponseFormat,
    ) -> ProviderResponse:
        self.calls.append(list(messages))
        outcome = self._next_outcome()
        if isinstance(outcome, ProviderError):
            raise outcome
        return outcome

    def stream(
        self,
        *,
        model_id: str,
        messages: Sequence[Message],
        max_tokens: int,
        response_format: ResponseFormat,
    ) -> Iterator[bytes]:
        self.calls.append(list(messages))
        outcome = self._next_outcome()
        if isinstance(outcome, ProviderError):
            raise outcome
        content = outcome.content
        for index in range(0, len(content), 8):
            yield content[index : index + 8].encode("utf-8")


@dataclass
class FlakyStreamProvider:
    """Streaming stub that fails before or after the first byte on demand."""

    model_id: str
    fail_before_first_byte: bool = False
    fail_after_first_byte: bool = False
    content: str = "streamed answer"
    calls: list[list[Message]] = field(default_factory=list)

    def complete(
        self,
        *,
        model_id: str,
        messages: Sequence[Message],
        max_tokens: int,
        response_format: ResponseFormat,
    ) -> ProviderResponse:
        self.calls.append(list(messages))
        raise ProviderError(
            FailureCode.UPSTREAM_UNAVAILABLE,
            upstream_detail="streaming stub used for a non-streaming call",
        )

    def stream(
        self,
        *,
        model_id: str,
        messages: Sequence[Message],
        max_tokens: int,
        response_format: ResponseFormat,
    ) -> Iterator[bytes]:
        self.calls.append(list(messages))
        if self.fail_before_first_byte:
            raise ProviderError(
                FailureCode.UPSTREAM_UNAVAILABLE,
                upstream_detail="upstream refused before the first byte",
            )
        yield self.content[:8].encode("utf-8")
        if self.fail_after_first_byte:
            raise ProviderError(
                FailureCode.UPSTREAM_SERVER_ERROR,
                upstream_detail="upstream dropped the connection mid stream",
            )
        yield self.content[8:].encode("utf-8")


class ProviderRegistry:
    """Holds the model capability table and the provider client per model."""

    def __init__(
        self,
        models: Mapping[str, ModelSpec],
        providers: Mapping[str, ChatProvider],
    ) -> None:
        self.models = dict(models)
        self.providers = dict(providers)

    def model(self, model_id: str) -> ModelSpec | None:
        return self.models.get(model_id)

    def provider(self, model_id: str) -> ChatProvider | None:
        return self.providers.get(model_id)

    def call_count(self, model_id: str) -> int:
        provider = self.providers.get(model_id)
        calls = getattr(provider, "calls", None)
        return len(calls) if calls is not None else 0
