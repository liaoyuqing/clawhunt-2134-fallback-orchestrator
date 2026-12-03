"""Prompt sanitization (desensitization).

The orchestrator sanitizes exactly once per request and reuses the very same
sanitized message list for every candidate model of the degradation chain.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Protocol, Sequence

from .models import Message


class MessageSanitizer(Protocol):
    """Redacts sensitive content from the prompt before it leaves the gateway."""

    def sanitize(self, messages: Sequence[Message]) -> list[Message]: ...


@dataclass
class RegexPiiSanitizer:
    """Regex based sanitizer for the data classes the gateway handles.

    Every pattern is replaced by a fixed marker, so the sanitized prompt keeps
    a stable length structure for the token estimation.
    """

    _email: re.Pattern[str] = field(default_factory=lambda: re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"))
    _mobile: re.Pattern[str] = field(default_factory=lambda: re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"))
    _id_card: re.Pattern[str] = field(default_factory=lambda: re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"))
    _bank_card: re.Pattern[str] = field(default_factory=lambda: re.compile(r"(?<!\d)\d{16,19}(?!\d)"))

    def sanitize(self, messages: Sequence[Message]) -> list[Message]:
        sanitized: list[Message] = []
        for message in messages:
            content = self._email.sub("[REDACTED_EMAIL]", message.content)
            content = self._mobile.sub("[REDACTED_PHONE]", content)
            content = self._id_card.sub("[REDACTED_ID]", content)
            content = self._bank_card.sub("[REDACTED_CARD]", content)
            sanitized.append(Message(role=message.role, content=content))
        return sanitized
