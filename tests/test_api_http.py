"""The HTTP layer: the x_gw.fallback_used header and the 502 answer."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from fallback_orchestrator.api import create_app
from fallback_orchestrator.errors import FailureCode
from fallback_orchestrator.models import RouteSpec
from fallback_orchestrator.service import GatewayService

from conftest import (
    MODEL_A,
    MODEL_B,
    MODEL_C,
    UPSTREAM_SECRET_TEXT,
    build_orchestrator,
    failing_provider,
    ok_provider,
)


def _client(model_specs, providers, **kwargs) -> TestClient:
    orchestrator = build_orchestrator(model_specs, providers, **kwargs)
    service = GatewayService(
        orchestrator,
        route_resolver=lambda key: RouteSpec(MODEL_A, (MODEL_B, MODEL_C)),
    )
    return TestClient(create_app(service))


def test_http_answer_carries_the_fallback_used_header(model_specs):
    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: ok_provider(MODEL_B, "answer from model b"),
    }
    client = _client(model_specs, providers)
    response = client.post(
        "/v1/chat/completions",
        json={
            "messages": [{"role": "user", "content": "hello"}],
            "route_key": "default",
        },
    )
    assert response.status_code == 200
    assert response.headers["x_gw.fallback_used"] == "true"
    body = response.json()
    assert body["fallback_used"] is True
    assert body["model_id"] == MODEL_B
    assert len(body["attempts"]) == 2


def test_http_answer_without_fallback_uses_false_in_the_header(model_specs):
    providers = {MODEL_A: ok_provider(MODEL_A, "answer from model a")}
    client = _client(model_specs, providers)
    response = client.post(
        "/v1/chat/completions",
        json={"messages": [{"role": "user", "content": "hello"}], "route_key": "default"},
    )
    assert response.status_code == 200
    assert response.headers["x_gw.fallback_used"] == "false"


def test_http_answer_is_502_with_the_error_code_and_three_reasons(model_specs):
    providers = {
        MODEL_A: failing_provider(MODEL_A, FailureCode.UPSTREAM_TIMEOUT),
        MODEL_B: failing_provider(MODEL_B, FailureCode.UPSTREAM_RATE_LIMITED),
        MODEL_C: failing_provider(MODEL_C, FailureCode.UPSTREAM_SERVER_ERROR),
    }
    client = _client(model_specs, providers)
    response = client.post(
        "/v1/chat/completions",
        json={"messages": [{"role": "user", "content": "hello"}], "route_key": "default"},
    )
    assert response.status_code == 502
    body = response.json()
    assert body["error"]["code"] == "ALL_PROVIDERS_FAILED"
    assert len(body["error"]["failure_reasons"]) == 3
    assert len(body["error"]["attempts"]) == 3

    # the raw upstream error text is not in the answer
    raw = json.dumps(body, ensure_ascii=False)
    assert UPSTREAM_SECRET_TEXT not in raw


def test_healthz_endpoint(model_specs):
    providers = {MODEL_A: ok_provider(MODEL_A)}
    client = _client(model_specs, providers)
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
