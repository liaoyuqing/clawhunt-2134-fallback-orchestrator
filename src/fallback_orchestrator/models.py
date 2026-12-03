"""Plain data structures shared by the orchestrator, the filters and the API."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True)
class Message:
    """A single chat message."""

    role: str
    content: str


@dataclass(frozen=True)
class ModelSpec:
    """Capabilities of one candidate model.

    The fields map one to one onto the capability filtering rules documented
    in the README (vendor switch, json_schema, streaming, context window).
    """

    model_id: str
    vendor: str
    context_window: int
    supports_streaming: bool = True
    supports_json_schema: bool = False
    supports_json_object: bool = False
    model_enabled: bool = True
    vendor_enabled: bool = True
    max_output_tokens: int = 4096


@dataclass(frozen=True)
class RouteSpec:
    """The routing rule: preferred model plus the ordered fallback chain."""

    preferred_model_id: str
    fallback_model_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class ResponseFormat:
    """Requested response format.

    ``downgrade`` is the degradation plan used when the model cannot honour
    ``json_schema`` (None means "no downgrade plan").
    """

    type: str = "text"
    schema: Mapping[str, Any] | None = None
    downgrade: str | None = None


@dataclass(frozen=True)
class ChatRequest:
    """A gateway request."""

    messages: tuple[Message, ...]
    route: RouteSpec
    stream: bool = False
    response_format: ResponseFormat = field(default_factory=ResponseFormat)
    max_tokens: int = 512
    request_id: str = "req-local"
