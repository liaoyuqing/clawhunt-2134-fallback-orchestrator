"""FastAPI application of the model gateway fallback chain.

Endpoints:

* ``POST /v1/chat/completions``  - non-streaming orchestrated call
* ``POST /v1/chat/completions/stream`` - streaming orchestrated call

The response carries the header ``x_gw.fallback_used`` and the attempts
summary. When every candidate fails the answer is ``502`` with the error code
``ALL_PROVIDERS_FAILED`` and one stable reason code per model; the raw
upstream error text is never part of the answer.
"""
from __future__ import annotations

from typing import Any, Iterator

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from .errors import StreamInterruptedError
from .schemas import ChatCompletionIn
from .service import GatewayAnswer, GatewayService


def create_app(service: GatewayService) -> FastAPI:
    """Build the FastAPI application around a gateway service."""
    app = FastAPI(
        title="Member Space Model Gateway",
        version="1.0.0",
        description="Fallback chain orchestration, capability filtering and switch records.",
    )
    app.state.service = service

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/v1/chat/completions")
    def chat_completions(payload: ChatCompletionIn, request: Request) -> JSONResponse:
        answer: GatewayAnswer = service.complete(payload, route_key=payload.route_key)
        return JSONResponse(status_code=answer.status_code, content=answer.body, headers=answer.headers)

    @app.post("/v1/chat/completions/stream")
    def chat_completions_stream(payload: ChatCompletionIn, request: Request) -> Any:
        answer: GatewayAnswer = service.stream(payload, route_key=payload.route_key)
        if answer.stream is None:
            return JSONResponse(status_code=answer.status_code, content=answer.body, headers=answer.headers)

        def body() -> Iterator[bytes]:
            try:
                for chunk in answer.stream.generator:
                    yield chunk
            except StreamInterruptedError:
                # The first byte was already delivered: the chain must not
                # switch any more, the stream simply ends.
                return

        return StreamingResponse(
            content=body(),
            media_type="application/octet-stream",
            headers=answer.headers,
        )

    return app
