"""Gateway service: turns an HTTP request into an orchestrated call.

The service owns the route resolution, the sanitization and the mapping of
the orchestrator result onto the HTTP response (including the
``x_gw.fallback_used`` header and the attempts summary).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Sequence

from .config import GatewayConfig
from .errors import AllProvidersFailedError, FallbackDisabledError, StreamInterruptedError
from .models import ChatRequest, Message, ResponseFormat, RouteSpec
from .orchestrator import CompletionResult, FallbackOrchestrator, StreamResult


@dataclass(frozen=True)
class GatewayAnswer:
    """HTTP level answer of the gateway."""

    status_code: int
    body: dict[str, Any]
    headers: dict[str, str]
    result: CompletionResult | None = None
    stream: StreamResult | None = None


class GatewayService:
    """Wraps the orchestrator and shapes the HTTP answer."""

    def __init__(
        self,
        orchestrator: FallbackOrchestrator,
        *,
        route_resolver: Callable[[str], RouteSpec | None] | None = None,
        config: GatewayConfig | None = None,
    ) -> None:
        self.orchestrator = orchestrator
        self.route_resolver = route_resolver
        self.config = config or orchestrator.config

    def resolve_route(self, route_key: str, preferred: str | None, fallbacks: Sequence[str]) -> RouteSpec:
        """Resolve the route: explicit request values win over the table."""
        if preferred or fallbacks:
            return RouteSpec(
                preferred_model_id=preferred or "",
                fallback_model_ids=tuple(fallbacks),
            )
        if self.route_resolver is not None:
            route = self.route_resolver(route_key)
            if route is not None:
                return route
        return RouteSpec(preferred_model_id="", fallback_model_ids=())

    def build_request(
        self,
        payload: Any,
        *,
        route_key: str = "default",
    ) -> ChatRequest:
        messages = tuple(
            Message(role=message.role, content=message.content) for message in payload.messages
        )
        route = self.resolve_route(
            route_key,
            getattr(payload, "preferred_model_id", None),
            getattr(payload, "fallback_model_ids", []) or [],
        )
        fmt_in = getattr(payload, "response_format", None)
        if fmt_in is None:
            response_format = ResponseFormat()
        else:
            response_format = ResponseFormat(
                type=getattr(fmt_in, "type", "text"),
                schema=getattr(fmt_in, "schema_", None) or getattr(fmt_in, "schema", None),
                downgrade=getattr(fmt_in, "downgrade", None),
            )
        return ChatRequest(
            messages=messages,
            route=route,
            stream=bool(getattr(payload, "stream", False)),
            response_format=response_format,
            max_tokens=int(getattr(payload, "max_tokens", 512)),
            request_id=str(getattr(payload, "request_id", "req-local")),
        )

    def complete(self, payload: Any, *, route_key: str = "default") -> GatewayAnswer:
        """Execute a non-streaming request and build the HTTP answer."""
        request = self.build_request(payload, route_key=route_key)
        try:
            result = self.orchestrator.execute(request)
        except AllProvidersFailedError as exc:
            return GatewayAnswer(
                status_code=502,
                body=exc.to_payload(),
                headers={"x_gw.fallback_used": "false"},
            )
        except FallbackDisabledError as exc:
            return GatewayAnswer(
                status_code=502,
                body=exc.to_payload(),
                headers={"x_gw.fallback_used": "false"},
            )
        body = {
            "model_id": result.model_id,
            "content": result.content,
            "fallback_used": result.fallback_used,
            "attempts": result.attempts_summary,
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
        }
        return GatewayAnswer(
            status_code=200,
            body=body,
            headers={"x_gw.fallback_used": "true" if result.fallback_used else "false"},
            result=result,
        )

    def stream(self, payload: Any, *, route_key: str = "default") -> GatewayAnswer:
        """Execute a streaming request and build the streaming answer."""
        request = self.build_request(payload, route_key=route_key)
        try:
            result = self.orchestrator.stream(request)
        except AllProvidersFailedError as exc:
            return GatewayAnswer(
                status_code=502,
                body=exc.to_payload(),
                headers={"x_gw.fallback_used": "false"},
            )
        except FallbackDisabledError as exc:
            return GatewayAnswer(
                status_code=502,
                body=exc.to_payload(),
                headers={"x_gw.fallback_used": "false"},
            )
        body = {
            "model_id": result.model_id,
            "fallback_used": result.fallback_used,
            "attempts": result.attempts_summary,
        }
        return GatewayAnswer(
            status_code=200,
            body=body,
            headers={"x_gw.fallback_used": "true" if result.fallback_used else "false"},
            stream=result,
        )
