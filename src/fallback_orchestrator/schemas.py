"""Pydantic request / response schemas of the gateway HTTP API."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ChatMessageIn(BaseModel):
    role: str = Field(default="user")
    content: str


class ResponseFormatIn(BaseModel):
    type: str = Field(default="text")
    schema_: dict[str, Any] | None = Field(default=None, alias="schema")
    downgrade: str | None = None

    model_config = {"populate_by_name": True}


class ChatCompletionIn(BaseModel):
    """Gateway request body."""

    messages: list[ChatMessageIn] = Field(min_length=1)
    route_key: str = Field(default="default")
    preferred_model_id: str | None = None
    fallback_model_ids: list[str] = Field(default_factory=list)
    stream: bool = False
    response_format: ResponseFormatIn = Field(default_factory=ResponseFormatIn)
    max_tokens: int = Field(default=512, ge=1, le=8192)
    request_id: str = Field(default="req-local")


class AttemptOut(BaseModel):
    model_id: str
    vendor: str
    status: str
    reason_code: str
    upstream_calls: int
    switch_reason: str | None = None
    detail: str = ""


class ChatCompletionOut(BaseModel):
    """Successful gateway answer."""

    model_id: str
    content: str
    fallback_used: bool
    attempts: list[AttemptOut]
    prompt_tokens: int = 0
    completion_tokens: int = 0
