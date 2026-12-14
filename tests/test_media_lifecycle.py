"""Offline checks for live call teardown and terminal events."""

import asyncio
from collections.abc import Awaitable, Callable
from unittest.mock import AsyncMock, Mock

import pytest

from feedback_agent.adapters.events.memory_bus import MemoryEventBus
from feedback_agent.adapters.extractors.rule_based import RuleBasedFeedbackExtractor
from feedback_agent.adapters.isolators.raw import RawPassThroughIsolator
from feedback_agent.adapters.pipecat_runtime import runner
from feedback_agent.adapters.pipecat_runtime import signaling as signaling_module
from feedback_agent.adapters.pipecat_runtime.media_runner import PipecatLiveMediaRunner
from feedback_agent.adapters.pipecat_runtime.processors import TranscriptObserver
from feedback_agent.adapters.pipecat_runtime.signaling import WebRTCSignaling
from feedback_agent.adapters.storage.memory import MemoryFeedbackRepository
from feedback_agent.application.live_call import LiveFeedbackUseCase
from feedback_agent.domain.enums import IsolationRoute, KrispBackend, VoicePipelineMode
from feedback_agent.domain.errors import OfferRejected


@pytest.mark.parametrize("failure", ["create", "connect", "run", "empty", None])
async def test_media_runner_emits_one_terminal_event_and_closes_resources(
    failure: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = Mock()
    isolator = Mock(spec=RawPassThroughIsolator)
    factory.create.return_value = isolator
    workers = AsyncMock()
    if failure == "create":
        factory.create.side_effect = RuntimeError()
    if failure == "connect":
        isolator.connect.side_effect = RuntimeError()
    if failure == "run":
        workers.run.side_effect = RuntimeError()
    processor = Mock(
        frames_in=0,
        frames_suppressed=0,
        fell_back=False,
        fallback_reason="",
        stop_worker=AsyncMock(),
    )
    assembly = (None, None, processor, None, Mock())
    monkeypatch.setattr(runner, "build_feedback_pipeline", Mock(return_value=assembly))
    monkeypatch.setattr(runner, "PipelineWorker", Mock())
    monkeypatch.setattr(runner, "WorkerRunner", Mock(return_value=workers))
    if failure != "empty":
        observer = TranscriptObserver()
        observer.turns.append(("caller", "I rate it a four."))
        monkeypatch.setattr(runner, "TranscriptObserver", lambda: observer)
    bus = MemoryEventBus()
    store = MemoryFeedbackRepository()
    live = LiveFeedbackUseCase(
        extractor=RuleBasedFeedbackExtractor(),
        writer=store,
        publisher=bus,
        openai_configured=True,
        krisp_ready=True,
    )
    media = PipecatLiveMediaRunner(
        isolators=factory,
        live=live,
        publisher=bus,
        backend=KrispBackend.DETERMINISTIC,
        api_key="",
        stt_model="stt",
        llm_model="llm",
        tts_model="tts",
        tts_voice="voice",
        realtime_model="realtime",
    )
    await media.run(object(), "call", IsolationRoute.RAW, VoicePipelineMode.MODULAR)
    assert [event.kind for event in bus.history("call")] == ["error" if failure else "done"]
    assert (await store.stats()).total_calls == (0 if failure else 1)
    if failure != "create":
        isolator.aclose.assert_awaited_once()
    if failure not in {"create", "connect"}:
        processor.stop_worker.assert_awaited_once()


async def test_signaling_waits_for_media_cleanup_before_returning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(signaling_module, "_DRAIN_SECONDS", 0)
    signaling = WebRTCSignaling()
    stopped = asyncio.Event()

    async def run() -> None:
        try:
            await asyncio.Future[None]()
        finally:
            await asyncio.sleep(0)
            stopped.set()

    task = asyncio.create_task(run())
    signaling._tasks.add(task)
    await asyncio.sleep(0)
    await signaling.close()
    assert stopped.is_set()


async def test_shutdown_disconnects_before_draining_in_flight_report(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    signaling = WebRTCSignaling()
    disconnected = asyncio.Event()
    saved = asyncio.Event()
    monkeypatch.setattr(signaling._handler, "close", AsyncMock(side_effect=disconnected.set))

    async def finish_report() -> None:
        await disconnected.wait()
        await asyncio.sleep(0)
        saved.set()

    task = asyncio.create_task(finish_report())
    signaling._tasks.add(task)
    await asyncio.sleep(0)
    await asyncio.wait_for(signaling.close(), timeout=1)
    assert saved.is_set()
    with pytest.raises(OfferRejected, match="shutting down"):
        await signaling.offer({"sdp": "v=0", "type": "offer"}, AsyncMock())


@pytest.mark.parametrize("failure", [False, True])
async def test_media_exit_releases_peer_before_server_shutdown(
    failure: bool, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    signaling = WebRTCSignaling()
    peer = AsyncMock()
    start = AsyncMock(side_effect=RuntimeError("private payload") if failure else None)

    async def accept(
        request: object, capture: Callable[[object], Awaitable[None]]
    ) -> dict[str, str]:
        await capture(peer)
        return {"type": "answer", "pc_id": "new", "sdp": "v=0"}

    monkeypatch.setattr(signaling._handler, "handle_web_request", accept)
    await signaling.offer({"sdp": "v=0", "type": "offer"}, start)
    await asyncio.gather(*signaling._tasks)
    peer.disconnect.assert_awaited_once()
    assert "private payload" not in caplog.text
    if failure:
        assert "error_type=RuntimeError" in caplog.text
    await signaling.close()


async def test_renegotiation_rejects_a_replacement_peer(monkeypatch: pytest.MonkeyPatch) -> None:
    signaling = WebRTCSignaling()
    peer = AsyncMock()
    start = AsyncMock()

    async def replace(
        request: object, capture: Callable[[object], Awaitable[None]]
    ) -> dict[str, str]:
        await capture(peer)
        return {"type": "answer", "pc_id": "replacement", "sdp": "v=0"}

    monkeypatch.setattr(signaling._handler, "handle_web_request", replace)
    with pytest.raises(OfferRejected):
        await signaling.offer({"sdp": "v=0", "type": "offer", "pc_id": "stale"}, start)
    peer.disconnect.assert_awaited_once()
    start.assert_not_called()
