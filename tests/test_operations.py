"""Readiness, security headers, rate limit, shutdown, and secret-safe logs."""

import logging
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from feedback_agent.api.app import create_app
from feedback_agent.api.errors import envelope
from feedback_agent.bootstrap.config import AppConfig
from feedback_agent.bootstrap.container import build_container
from feedback_agent.observability import JsonFormatter, RedactSecrets, configure_logging


async def test_health_is_live_and_ready_checks_sqlite(api_client: AsyncClient) -> None:
    health = await api_client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-frame-options"] == "DENY"
    assert health.headers["referrer-policy"] == "no-referrer"
    assert health.headers["x-request-id"]
    assert health.headers["x-response-time-ms"].isdigit()

    ready = await api_client.get("/api/ready")
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"


async def test_ready_is_degraded_when_sqlite_cannot_open(tmp_path: Path) -> None:
    blocked = tmp_path / "not-a-directory"
    blocked.write_text("x", encoding="utf-8")
    config = AppConfig(sqlite_path=blocked / "feedback.db", demo_pace_ms=0)
    app = create_app(build_container(config))
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        ready = await client.get("/api/ready")
    assert ready.status_code == 503
    assert ready.json()["status"] == "degraded"


async def test_demo_rate_limit_returns_429(tmp_path: Path) -> None:
    config = AppConfig(sqlite_path=tmp_path / "feedback.db", demo_pace_ms=0, demo_rate_limit=1)
    app = create_app(build_container(config))
    body = {"route": "raw", "pipeline": "modular", "pace_ms": 0, "wait": True}
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        first = await client.post("/api/demo/sessions", json=body)
        second = await client.post("/api/demo/sessions", json=body)
    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["code"] == "rate_limited"
    assert second.headers["x-request-id"] == second.json()["request_id"]


async def test_shutdown_closes_the_store(tmp_path: Path) -> None:
    container = build_container(AppConfig(sqlite_path=tmp_path / "feedback.db", demo_pace_ms=0))
    assert await container.ready() is True
    await container.shutdown()
    assert await container.ready() is True
    container.live.drop_open()
    assert container.live.peek("missing") is None


def test_error_envelope_redacts_secrets() -> None:
    secret = "sk-test-envelope-secret"
    response = envelope(500, f"failed with {secret}", "req-1")
    text = bytes(response.body).decode()
    assert secret not in text
    assert "[redacted]" in text


def test_json_log_format_redacts_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_FORMAT", "json")
    configure_logging()
    handler = logging.getLogger().handlers[0]
    assert isinstance(handler.formatter, JsonFormatter)
    secret = "sk-test-json-secret-value"
    record = logging.LogRecord(
        "feedback.test",
        logging.INFO,
        __file__,
        1,
        "calling with %s",
        (secret,),
        None,
    )
    assert RedactSecrets().filter(record) is True
    assert handler.formatter is not None
    line = handler.formatter.format(record)
    assert line.startswith("{")
    assert secret not in line
    assert "[redacted]" in line
    monkeypatch.delenv("LOG_FORMAT", raising=False)
    configure_logging()


async def test_every_control_route_rejects_foreign_origins(api_client: AsyncClient) -> None:
    paths = (await api_client.get("/openapi.json")).json()["paths"]
    public = {"/api/health", "/api/ready", "/api/config"}
    for route, methods in paths.items():
        if not route.startswith("/api/") or route in public:
            continue
        for method in methods:
            response = await api_client.request(
                method,
                route.replace("{session_id}", "some-id"),
                headers={"origin": "https://unrelated.example"},
                json={"route": "raw", "pipeline": "modular"},
            )
            assert response.status_code == 403, (method, route)
            assert response.json()["code"] == "local_only"


async def test_access_log_retains_request_id(
    api_client: AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    configure_logging()
    with caplog.at_level(logging.INFO, logger="feedback_agent.api.app"):
        response = await api_client.get("/api/health", headers={"x-request-id": "request_123"})
    assert response.headers["x-request-id"] == "request_123"
    records = [record for record in caplog.records if record.name == "feedback_agent.api.app"]
    assert len(records) == 1
    assert getattr(records[0], "request_id", None) == "request_123"


@pytest.mark.parametrize("template", ["Authorization: Bearer %s", "api-key %s"])
def test_credentials_split_across_log_arguments_are_redacted(template: str) -> None:
    record = logging.LogRecord("test", logging.INFO, __file__, 1, template, ("private",), None)
    RedactSecrets().filter(record)
    assert "private" not in record.getMessage()
    assert "[redacted]" in record.getMessage()
