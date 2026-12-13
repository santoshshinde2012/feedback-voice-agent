"""Regressions found in the end-to-end audit. No test here calls a paid API."""

import asyncio
import sqlite3
from pathlib import Path
from typing import Any

import httpx
import pytest

from feedback_agent.adapters.events.memory_bus import MemoryEventBus
from feedback_agent.adapters.extractors.rule_based import RuleBasedFeedbackExtractor
from feedback_agent.adapters.isolators.deterministic import DeterministicVoiceCleaner
from feedback_agent.adapters.isolators.failover import FailoverIsolator
from feedback_agent.adapters.isolators.krisp_cloud import (
    HttpxKrispCloudTransport,
    KrispCloudVoiceCleaner,
)
from feedback_agent.adapters.isolators.raw import RawPassThroughIsolator
from feedback_agent.adapters.isolators.registry import IsolatorRegistry
from feedback_agent.adapters.isolators.routes import SplitPathIsolator
from feedback_agent.adapters.pipecat_runtime import media_runner
from feedback_agent.adapters.storage.memory import MemoryFeedbackRepository
from feedback_agent.adapters.storage.sqlite import SqliteFeedbackRepository, has_audio_key
from feedback_agent.api.app import create_app
from feedback_agent.application.live_call import LiveFeedbackUseCase
from feedback_agent.bootstrap.config import AppConfig
from feedback_agent.bootstrap.container import build_container
from feedback_agent.domain.audio import AudioFrame, IsolationResult, make_pcm
from feedback_agent.domain.enums import IsolationRoute, KrispBackend, VoicePipelineMode
from feedback_agent.domain.errors import IsolatorUnavailable
from feedback_agent.domain.models import CallTelemetry, SessionEvent, TranscriptTurn
from tests.conftest import record_from


async def test_sqlite_saves_text_that_mentions_audio(
    tmp_path: Path, sample_turns: tuple[TranscriptTurn, ...], sample_telemetry: CallTelemetry
) -> None:
    """The old gate matched text, so a product area called "audio" could not be saved."""
    store = SqliteFeedbackRepository(tmp_path / "feedback.db")
    record = record_from(
        session_id="audio-talk", created_at="t1", turns=sample_turns, telemetry=sample_telemetry
    ).model_copy(
        update={
            "product_area": "audio",
            "highlights": ("audio",),
            "summary": "The caller said the pcm16 export setting is confusing.",
        }
    )
    await store.save(record)
    assert await store.get("audio-talk") == record


def test_audio_gate_checks_nested_keys() -> None:
    assert has_audio_key({"transcript": [{"text": "hi", "pcm16": "AAAA"}]})
    assert has_audio_key({"Audio": True})
    assert not has_audio_key({"product_area": "audio", "highlights": ["pcm16"]})


async def test_sqlite_closes_every_connection(
    tmp_path: Path,
    sample_turns: tuple[TranscriptTurn, ...],
    sample_telemetry: CallTelemetry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = SqliteFeedbackRepository(tmp_path / "feedback.db")
    opened: list[sqlite3.Connection] = []
    original = store._connect

    def tracking() -> sqlite3.Connection:
        connection = original()
        opened.append(connection)
        return connection

    monkeypatch.setattr(store, "_connect", tracking)
    record = record_from(
        session_id="s1", created_at="t1", turns=sample_turns, telemetry=sample_telemetry
    )
    await store.save(record)
    await store.get("s1")
    await store.stats()
    assert await store.ping() is True
    assert len(opened) == 4
    for connection in opened:
        with pytest.raises(sqlite3.ProgrammingError):
            connection.execute("SELECT 1")


async def test_event_bus_drops_listeners_and_old_backlogs() -> None:
    bus = MemoryEventBus(max_sessions=2)
    queue = bus.subscribe("a")
    assert bus.listener_count("a") == 1
    bus.unsubscribe("a", queue)
    bus.unsubscribe("a", queue)
    assert bus.listener_count("a") == 0
    for session in ("a", "b", "c"):
        await bus.publish(SessionEvent(session_id=session, kind="status", payload={}))
    assert bus.history("a") == ()
    assert len(bus.history("c")) == 1


async def test_demo_event_stream_unsubscribes_when_done(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("OPENAI_API_KEY", "KRISP_API_KEY", "KRISP_VIVA_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    container = build_container(AppConfig(sqlite_path=tmp_path / "feedback.db", demo_pace_ms=0))
    app = create_app(container)
    bus = container.events
    assert isinstance(bus, MemoryEventBus)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        started = await client.post(
            "/api/demo/sessions",
            json={"route": "krisp_split_path", "pipeline": "modular", "pace_ms": 0},
        )
        session_id = started.json()["session_id"]
        for _ in range(100):
            if any(event.kind == "done" for event in bus.history(session_id)):
                break
            await asyncio.sleep(0.02)
        stream = await client.get(f"/api/demo/sessions/{session_id}/events")
    assert stream.status_code == 200
    assert "event: done" in stream.text
    assert bus.listener_count(session_id) == 0


async def test_krisp_token_reply_that_is_not_json_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, text="<html>gateway</html>")

    real_client = httpx.AsyncClient

    def fake_client(**kwargs: Any) -> httpx.AsyncClient:
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", fake_client)
    transport = HttpxKrispCloudTransport(model="VIVA-tel", suppression_level=100.0)
    with pytest.raises(IsolatorUnavailable):
        await transport.session_token("not-a-real-key")


async def test_failover_connect_survives_a_malformed_reply() -> None:
    class _Garbled:
        route = IsolationRoute.KRISP_SPLIT_PATH
        backend = KrispBackend.CLOUD

        async def aclose(self) -> None:
            return

        async def connect(self) -> None:
            raise ValueError("unreadable handshake")

        async def isolate(self, frame: AudioFrame) -> IsolationResult:
            raise AssertionError("primary should not be used after a failed connect")

        def clean_for_vad(self, pcm16: bytes, sample_rate: int) -> bytes:
            return pcm16

    isolator = FailoverIsolator(_Garbled(), RawPassThroughIsolator())
    await isolator.connect()
    assert isolator.used_fallback is True
    assert isolator.fallback_reason == "unavailable"
    frame = AudioFrame(pcm16=make_pcm(sample_rate=16000, speech=True), sample_rate=16000)
    result = await isolator.isolate(frame)
    assert result.stt_frame.pcm16 == frame.pcm16


class _ClosingSocket:
    def __init__(self) -> None:
        self.closed = False

    async def send(self, data: str | bytes) -> None:
        del data

    async def recv(self) -> str | bytes:
        return '{"status": "ready"}'

    async def close(self) -> None:
        self.closed = True


async def test_krisp_cloud_cleaner_closes_its_socket_when_the_call_ends() -> None:
    socket = _ClosingSocket()

    async def connect(token: str) -> _ClosingSocket:
        del token
        return socket

    async def token(api_key: str) -> str:
        del api_key
        return "session-token"

    transport = HttpxKrispCloudTransport(
        model="VIVA-tel", suppression_level=100.0, connect=connect, token_fetcher=token
    )
    cleaner = KrispCloudVoiceCleaner(api_key="master-key", transport=transport)
    isolator = FailoverIsolator(SplitPathIsolator(cleaner), RawPassThroughIsolator())
    await isolator.connect()
    assert socket.closed is False
    await isolator.aclose()
    assert socket.closed is True


async def test_live_runner_closes_the_isolator_after_every_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed: list[str] = []

    class _Tracked(DeterministicVoiceCleaner):
        async def aclose(self) -> None:
            closed.append("closed")

    async def _boom(**kwargs: object) -> None:
        del kwargs
        raise RuntimeError("pipeline crashed")

    monkeypatch.setattr(media_runner, "run_live_session", _boom)
    registry = IsolatorRegistry()
    registry.register_cleaner(KrispBackend.DETERMINISTIC, _Tracked)
    bus = MemoryEventBus()
    runner = media_runner.PipecatLiveMediaRunner(
        isolators=registry,
        live=LiveFeedbackUseCase(
            extractor=RuleBasedFeedbackExtractor(),
            writer=MemoryFeedbackRepository(),
            publisher=bus,
            openai_configured=True,
            krisp_ready=True,
        ),
        publisher=bus,
        backend=KrispBackend.DETERMINISTIC,
        api_key="",
        stt_model="stt",
        llm_model="llm",
        tts_model="tts",
        tts_voice="voice",
        realtime_model="realtime",
    )
    await runner.run(object(), "call-1", IsolationRoute.KRISP_SPLIT_PATH, VoicePipelineMode.MODULAR)
    assert closed == ["closed"]
    assert [event.kind for event in bus.history("call-1")] == ["error"]
