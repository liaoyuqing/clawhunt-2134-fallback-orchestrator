"""Capability filtering: the skip rules of the degradation chain.

Rules are evaluated in a fixed order so that the reported reason is stable:

1. vendor disabled or model disabled -> capability_mismatch
2. json_schema requested but not supported and no downgrade plan -> capability_mismatch
3. streaming requested but not supported -> capability_mismatch
4. estimated prompt tokens larger than the context window -> capability_mismatch

The token estimation is documented in the README and is implemented by
:class:`CharsPerTokenEstimator`, which works fully offline.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol, Sequence

from .errors import FallbackReason
from .models import ChatRequest, Message, ModelSpec, ResponseFormat


class TokenEstimator(Protocol):
    """Estimates the prompt token count of a message list."""

    def estimate(self, messages: Sequence[Message]) -> int: ...


@dataclass(frozen=True)
class CharsPerTokenEstimator:
    """Offline token estimator (no tokenizer download, no outbound call).

    estimated_tokens = priming_tokens
                       + sum(tokens_per_message + ceil(len(content) / chars_per_token))

    Defaults: 4 characters per token, 4 tokens overhead per message and
    3 priming tokens for the reply priming of the chat template.
    """

    chars_per_token: int = 4
    tokens_per_message: int = 4
    priming_tokens: int = 3

    def estimate(self, messages: Sequence[Message]) -> int:
        total = self.priming_tokens
        for message in messages:
            total += self.tokens_per_message + math.ceil(len(message.content) / self.chars_per_token)
        return total


@dataclass(frozen=True)
class CapabilityDecision:
    """Outcome of one capability check against one candidate model."""

    allowed: bool
    reason: FallbackReason | None = None
    detail: str = ""
    downgraded: bool = False
    effective_format: ResponseFormat | None = None


class CapabilityFilter:
    """Applies the capability rules to one candidate model."""

    def __init__(self, estimator: TokenEstimator | None = None) -> None:
        self.estimator = estimator or CharsPerTokenEstimator()

    def evaluate(
        self,
        request: ChatRequest,
        model: ModelSpec,
        messages: Sequence[Message] | None = None,
    ) -> CapabilityDecision:
        """Check one candidate model against the requested capabilities.

        ``messages`` is the prompt that will really be sent (the sanitized
        one); the token budget is checked against that prompt.
        """
        if not model.vendor_enabled:
            return CapabilityDecision(False, FallbackReason.CAPABILITY_MISMATCH, "vendor_disabled")
        if not model.model_enabled:
            return CapabilityDecision(False, FallbackReason.CAPABILITY_MISMATCH, "model_disabled")

        fmt = request.response_format
        if fmt.type == "json_schema" and not model.supports_json_schema:
            if fmt.downgrade == "json_object" and model.supports_json_object:
                downgraded = ResponseFormat(type="json_object", schema=fmt.schema, downgrade=fmt.downgrade)
                return CapabilityDecision(True, None, "downgraded_to_json_object", True, downgraded)
            if fmt.downgrade == "text":
                downgraded = ResponseFormat(type="text", schema=None, downgrade=fmt.downgrade)
                return CapabilityDecision(True, None, "downgraded_to_text", True, downgraded)
            return CapabilityDecision(False, FallbackReason.CAPABILITY_MISMATCH, "json_schema_not_supported")
        if fmt.type == "json_object" and not model.supports_json_object:
            if fmt.downgrade == "text":
                downgraded = ResponseFormat(type="text", schema=None, downgrade=fmt.downgrade)
                return CapabilityDecision(True, None, "downgraded_to_text", True, downgraded)
            return CapabilityDecision(False, FallbackReason.CAPABILITY_MISMATCH, "json_object_not_supported")
        if request.stream and not model.supports_streaming:
            return CapabilityDecision(False, FallbackReason.CAPABILITY_MISMATCH, "streaming_not_supported")

        prompt = list(messages) if messages is not None else list(request.messages)
        estimated_tokens = self.estimator.estimate(prompt)
        if estimated_tokens > model.context_window:
            return CapabilityDecision(
                False,
                FallbackReason.CAPABILITY_MISMATCH,
                "estimated_prompt_tokens_exceed_context_window",
            )
        return CapabilityDecision(True)

    def estimate_tokens(self, messages: Sequence[Message]) -> int:
        return self.estimator.estimate(messages)
