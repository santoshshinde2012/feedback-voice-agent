"""Production HTTP, data-handling and lifecycle checks. No provider network calls."""

import csv
import io
import logging
import sqlite3
from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

from feedback_agent.adapters.storage.sqlite import SqliteFeedbackRepository
from feedback_agent.api.app import create_app
from feedback_agent.api.body_limit import MAX_BODY_BYTES
from feedback_agent.api.routers import sessions
from feedback_agent.application.export import render_csv
from feedback_agent.bootstrap.config import AppConfig
from feedback_agent.bootstrap.container import build_container
from feedback_agent.domain.models import CallTelemetry, SessionEvent, TranscriptTurn
from feedback_agent.observability import RedactSecrets
from tests.conftest import record_from


@pytest.mark.parametrize(
    "origin",
    [
        "http://localhost",
        "http://127.0.0.1:5173",
        "https://127.0.0.1",
        "http://127.0.0.1/path",
        "null",
        "http://[invalid",
    ],
)
async def test_browser_origin_must_match_scheme_host_and_port(
    api_client: AsyncClient, origin: str
) -> None:
    response = await api_client.get("/api/feedback", headers={"origin": origin})
    assert response.status_code == 403
    assert response.json()["code"] == "local_only"


@pytest.mark.parametrize("host", ["127.0.0.1:notaport", "[::1]suffix", "localhost:99999"])
async def test_invalid_authority_is_rejected(api_client: AsyncClient, host: str) -> None:
    response = await api_client.get("/api/feedback", headers={"host": host})
    assert response.status_code == 403


async def test_explicit_local_cors_origin_can_use_the_api(tmp_path: Path) -> None:
    origin = "http://127.0.0.1:5173"
    config = AppConfig(sqlite_path=tmp_path / "local.db", cors_origins=(origin,))
    app = create_app(build_container(config))
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://127.0.0.1:7865"
    ) as client:
        response = await client.get(
            "/api/feedback", headers={"origin": origin, "sec-fetch-site": "same-site"}
        )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


@pytest.mark.parametrize("origin", ["*", "https://example.org", "http://localhost:7777/api"])
def test_invalid_cors_policy_fails_at_startup(origin: str) -> None:
    with pytest.raises(ValueError, match="loopback"):
        create_app(build_container(AppConfig(cors_origins=(origin,))))


@pytest.mark.parametrize("container_network", [False, True])
async def test_native_peer_check_and_container_bridge(
    tmp_path: Path, container_network: bool
) -> None:
    app = create_app(
        build_container(
            AppConfig(sqlite_path=tmp_path / "peer.db", container_network=container_network)
        )
    )
    transport = ASGITransport(app=app, client=("172.18.0.1", 9000))
    async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        response = await client.get("/api/feedback")
        assert response.status_code == (200 if container_network else 403)
        public = await client.get("/api/feedback", headers={"host": "public.example"})
        assert public.status_code == 403


@pytest.mark.parametrize("path", ["/api/demo/sessions", "/api/live/sessions", "/api/webrtc/offer"])
@pytest.mark.parametrize("chunked", [False, True])
async def test_json_size_bound_covers_buffered_and_chunked_requests(
    api_client: AsyncClient, path: str, chunked: bool
) -> None:
    async def chunks() -> AsyncIterator[bytes]:
        yield b" " * MAX_BODY_BYTES
        yield b"{}"

    response = await api_client.post(
        path,
        content=chunks() if chunked else b" " * MAX_BODY_BYTES + b"{}",
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["code"] == "payload_too_large"
    assert response.headers["x-request-id"] == response.json()["request_id"]
    assert response.headers["cache-control"] == "no-store"


async def test_expired_stream_returns_404_instead_of_hanging(api_client: AsyncClient) -> None:
    response = await api_client.get("/api/demo/sessions/absent/events")
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


async def test_abandoned_stream_expires_and_unsubscribes(monkeypatch: pytest.MonkeyPatch) -> None:
    container = build_container(AppConfig())
    await container.bus.publish(SessionEvent(session_id="idle", kind="status", payload={}))
    monkeypatch.setattr(sessions, "_HEARTBEAT_SECONDS", 0.01)
    monkeypatch.setattr(sessions, "_IDLE_STREAM_SECONDS", 0)
    transport = ASGITransport(app=create_app(container))
    async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        response = await client.get("/api/demo/sessions/idle/events")
    assert "event: status" in response.text
    assert container.bus.listener_count("idle") == 0


async def test_private_access_logs_omit_search_terms_and_ids(
    api_client: AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="feedback_agent.api.app"):
        response = await api_client.get(
            "/api/feedback/private-session", params={"q": "private-keyword"}
        )
    assert response.headers["cache-control"] == "no-store"
    entries = [r.getMessage() for r in caplog.records if r.name == "feedback_agent.api.app"]
    assert len(entries) == 1
    assert "private-" not in entries[0]
    assert "/api/feedback/{session_id}" in entries[0]
    assert "status=404" in entries[0]


def test_log_filter_suppresses_provider_exception_and_opaque_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("KRISP_API_KEY", "opaque-test-credential")
    failure = ValueError("private transcript")
    record = logging.LogRecord(
        "service",
        logging.ERROR,
        __file__,
        1,
        "failed %s",
        ("opaque-test-credential",),
        (ValueError, failure, None),
    )
    RedactSecrets().filter(record)
    text = logging.Formatter().format(record)
    assert "opaque-test-credential" not in text
    assert "private transcript" not in text
    assert "ValueError" in text


async def test_readiness_checks_sqlite_write_access(tmp_path: Path) -> None:
    path = tmp_path / "reports.db"
    store = SqliteFeedbackRepository(path)
    assert await store.ping()
    assert (await store.stats()).total_calls == 0
    read_only = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, check_same_thread=False)
    with patch.object(store, "_connect", return_value=read_only):
        assert not await store.ping()


async def test_database_failure_is_reported_without_disclosing_paths(tmp_path: Path) -> None:
    blocked = tmp_path / "private-folder"
    blocked.touch()
    app = create_app(build_container(AppConfig(sqlite_path=blocked / "test.db")))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1") as client:
        response = await client.get("/api/feedback")
        assert response.status_code == 503
        assert response.json()["code"] == "unavailable"
        assert "private-folder" not in response.text


def test_csv_preserves_rows_and_escapes_formula_like_text(
    sample_turns: tuple[TranscriptTurn, ...], sample_telemetry: CallTelemetry
) -> None:
    record = record_from(
        session_id="c1", created_at="t1", turns=sample_turns, telemetry=sample_telemetry
    ).model_copy(
        update={"summary": " \t=2+2", "product_area": "first\rsecond", "highlights": ("＠item",)}
    )
    rows = list(csv.DictReader(io.StringIO(render_csv([record]), newline="")))
    assert len(rows) == 1
    assert rows[0]["summary"] == "' \t=2+2"
    assert rows[0]["product_area"] == "first\rsecond"
    assert rows[0]["highlights"] == "'＠item"
