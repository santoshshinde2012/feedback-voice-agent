"""The WebRTC offer keeps the pipeline chosen when the live session was opened."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from feedback_agent.adapters.isolators.deterministic import DeterministicVoiceCleaner
from feedback_agent.adapters.isolators.raw import RawPassThroughIsolator
from feedback_agent.adapters.isolators.routes import SplitPathIsolator
from feedback_agent.adapters.pipecat_runtime.assembly import build_feedback_pipeline
from feedback_agent.application import live_call
from feedback_agent.application.live_call import LiveFeedbackUseCase
from feedback_agent.application.offers import LiveOfferService
from feedback_agent.domain.enums import IsolationRoute, VoicePipelineMode
from feedback_agent.domain.errors import OfferRejected
from feedback_agent.domain.models import FeedbackRecord, SessionEvent
from feedback_agent.ports.signaling import StartCall


class _Publisher:
    async def publish(self, event: SessionEvent) -> None:
        del event


class _Extractor:
    async def extract(self, **kwargs: object) -> FeedbackRecord:
        del kwargs
        raise AssertionError("offer setup does not extract")


class _Writer:
    async def save(self, record: FeedbackRecord) -> None:
        del record


class _Signaling:
    """Invoke the bot the way Pipecat does, with only the fields the client sent."""

    def __init__(self, body: dict[str, object]) -> None:
        self._body = body
        self.offers = 0

    async def offer(
        self,
        payload: dict[str, object],
        start: StartCall,
    ) -> dict[str, str]:
        del payload
        self.offers += 1
        await start(object(), dict(self._body))
        return {"sdp": "v=0", "type": "answer"}

    async def patch(self, payload: dict[str, object]) -> None:
        del payload

    async def close(self) -> None:
        return None


class _Runner:
    def __init__(self) -> None:
        self.calls: list[tuple[str, IsolationRoute, VoicePipelineMode]] = []

    async def run(
        self,
        connection: object,
        session_id: str,
        route: IsolationRoute,
        pipeline: VoicePipelineMode,
    ) -> None:
        del connection
        self.calls.append((session_id, route, pipeline))


def _live() -> LiveFeedbackUseCase:
    return LiveFeedbackUseCase(
        extractor=_Extractor(),
        writer=_Writer(),
        publisher=_Publisher(),
        openai_configured=True,
        krisp_ready=True,
    )


def _service(
    live: LiveFeedbackUseCase,
    runner: _Runner,
    body: dict[str, object],
) -> LiveOfferService:
    return LiveOfferService(
        live=live,
        signaling=_Signaling(body),
        runner=runner,
        default_route=IsolationRoute.RAW,
        default_pipeline=VoicePipelineMode.MODULAR,
    )


async def test_offer_uses_the_pipeline_stored_on_the_live_session() -> None:
    live = _live()
    realtime_id = await live.open(IsolationRoute.KRISP_SPLIT_PATH, VoicePipelineMode.REALTIME)
    modular_id = await live.open(IsolationRoute.RAW, VoicePipelineMode.MODULAR)
    runner = _Runner()

    realtime = _service(live, runner, {"session_id": realtime_id})
    await realtime.offer(
        {"sdp": "v=0", "type": "offer", "request_data": {"session_id": realtime_id}}
    )
    modular = _service(live, runner, {"session_id": modular_id})
    await modular.offer({"sdp": "v=0", "type": "offer", "request_data": {"session_id": modular_id}})

    assert runner.calls[0][1:] == (IsolationRoute.KRISP_SPLIT_PATH, VoicePipelineMode.REALTIME)
    assert runner.calls[1][1:] == (IsolationRoute.RAW, VoicePipelineMode.MODULAR)
    _assert_pipeline(*runner.calls[0][1:])
    _assert_pipeline(*runner.calls[1][1:])


async def test_offer_request_data_can_name_the_pipeline() -> None:
    live = _live()
    session_id = await live.open(IsolationRoute.KRISP_SPLIT_PATH, VoicePipelineMode.MODULAR)
    runner = _Runner()
    service = _service(
        live,
        runner,
        {"session_id": session_id, "pipeline": "realtime", "route": "krisp_split_path"},
    )
    await service.offer(
        {
            "sdp": "v=0",
            "type": "offer",
            "request_data": {
                "session_id": session_id,
                "route": "krisp_split_path",
                "pipeline": "realtime",
            },
        }
    )
    assert runner.calls[0][1:] == (IsolationRoute.KRISP_SPLIT_PATH, VoicePipelineMode.REALTIME)
    _assert_pipeline(*runner.calls[0][1:])


def _assert_pipeline(route: IsolationRoute, mode: VoicePipelineMode) -> None:
    isolator = (
        RawPassThroughIsolator()
        if route is IsolationRoute.RAW
        else SplitPathIsolator(DeterministicVoiceCleaner())
    )
    _pipeline, report, *_rest = build_feedback_pipeline(
        mode=mode,
        route=route,
        isolator=isolator,
        api_key="sk-test-not-used",
        system_prompt="You are a product feedback interviewer.",
        stt_model="gpt-4o-mini-transcribe",
        llm_model="gpt-4o-mini",
        tts_model="gpt-realtime-2.1-mini",
        tts_voice="marin",
        realtime_model="gpt-realtime-2.1",
    )
    if mode is VoicePipelineMode.REALTIME:
        assert report.uses_realtime_llm is True
        assert "OpenAIRealtimeLLMService" in report.processor_types
        assert "OpenAILLMService" not in report.processor_types
    else:
        assert report.uses_separate_stt_llm_tts is True
        assert "OpenAILLMService" in report.processor_types
        assert "OpenAIRealtimeTTSService" in report.processor_types
        assert "OpenAIRealtimeLLMService" not in report.processor_types


@pytest.mark.parametrize(
    "payload",
    [
        {"sdp": "", "type": "offer"},
        {"sdp": "   ", "type": "offer"},
        {"type": "offer"},
        {"sdp": "v=0", "type": "answer"},
        {"sdp": 7, "type": "offer"},
    ],
)
async def test_malformed_offer_is_rejected_before_any_session_starts(
    payload: dict[str, object],
) -> None:
    """A configured studio must not open a peer connection or pipeline for an empty offer."""
    live = _live()
    runner = _Runner()
    signaling = _Signaling({})
    service = LiveOfferService(
        live=live,
        signaling=signaling,
        runner=runner,
        default_route=IsolationRoute.RAW,
        default_pipeline=VoicePipelineMode.MODULAR,
    )
    with pytest.raises(OfferRejected):
        await service.offer(dict(payload))
    assert signaling.offers == 0
    assert runner.calls == []


async def test_pending_sessions_expire_and_are_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = 0.0
    monkeypatch.setattr(live_call, "monotonic", lambda: clock)
    monkeypatch.setattr(live_call, "_MAX_PENDING", 2)
    live = _live()
    first, second, third = [
        await live.open(IsolationRoute.RAW, VoicePipelineMode.MODULAR) for _ in range(3)
    ]
    assert live.peek(first) is None
    assert live.peek(second) is not None
    clock += live_call._OFFER_WINDOW_SECONDS
    assert live.peek(second) is None
    with pytest.raises(OfferRejected, match="unavailable"):
        await _service(live, _Runner(), {}).offer(
            {"type": "offer", "sdp": "v=0", "requestData": {"session_id": third}}
        )


async def test_signaling_failure_only_preserves_an_explicit_reservation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    live = _live()
    runner = _Runner()
    reservation = await live.open(IsolationRoute.RAW, VoicePipelineMode.REALTIME)
    offer = {"type": "offer", "sdp": "v=0", "requestData": {"session_id": reservation}}
    service = _service(live, runner, {})
    with monkeypatch.context() as patch:
        patch.setattr(_Signaling, "offer", AsyncMock(side_effect=ValueError("internal error")))
        patch.setattr("feedback_agent.application.live_call.uuid.uuid4", lambda: "implicit")
        with pytest.raises(OfferRejected, match="WebRTC offer was rejected"):
            await service.offer({"type": "offer", "sdp": "v=0"})
        assert live.peek("implicit") is None
        with pytest.raises(OfferRejected):
            await service.offer(offer)
    assert live.peek(reservation) == (IsolationRoute.RAW, VoicePipelineMode.REALTIME)
    assert (await service.offer(offer))["session_id"] == reservation
    assert live.peek(reservation) is None
    with pytest.raises(OfferRejected):
        await service.offer(offer)
    assert len(runner.calls) == 1


async def test_active_peer_can_renegotiate_without_starting_a_second_runner() -> None:
    live = _live()
    session_id = await live.open(IsolationRoute.RAW, VoicePipelineMode.MODULAR)
    runner = _Runner()
    callbacks: list[StartCall] = []

    class Peer(_Signaling):
        async def offer(self, payload: dict[str, object], start: StartCall) -> dict[str, str]:
            if not payload.get("pc_id"):
                callbacks.append(start)
            peer = "rotated" if payload.get("restart_pc") else "peer"
            return {"type": "answer", "pc_id": peer, "sdp": "v=0"}

    service = LiveOfferService(
        live=live,
        signaling=Peer({}),
        runner=runner,
        default_route=IsolationRoute.RAW,
        default_pipeline=VoicePipelineMode.MODULAR,
    )
    offer = {"type": "offer", "sdp": "v=0", "request_data": {"session_id": session_id}}
    await service.offer(offer)
    with pytest.raises(OfferRejected):
        await service.offer(offer)
    renewed = await service.offer({**offer, "pc_id": "peer"})
    assert renewed["session_id"] == session_id
    with pytest.raises(OfferRejected):
        await service.offer({**offer, "pc_id": "unknown"})
    restarted = await service.offer({**offer, "pc_id": "peer", "restart_pc": True})
    assert restarted["pc_id"] == "rotated"
    await service.patch({"pc_id": "rotated", "candidates": []})
    with pytest.raises(OfferRejected):
        await service.patch({"pc_id": "peer", "candidates": []})
    with pytest.raises(OfferRejected):
        await service.offer({**offer, "pc_id": "peer"})
    # A callback cannot change a validated route, pipeline or session ID.
    data = {"route": "krisp_isolation", "session_id": "other", "pipeline": "realtime"}
    await asyncio.gather(callbacks[0](object(), data), callbacks[0](object(), data))
    assert runner.calls == [(session_id, IsolationRoute.RAW, VoicePipelineMode.MODULAR)]
    with pytest.raises(OfferRejected):
        await service.offer({**offer, "pc_id": "rotated"})
    with pytest.raises(OfferRejected):
        await service.patch({"pc_id": "rotated", "candidates": []})
