"""The WebRTC offer keeps the pipeline chosen when the live session was opened."""

from collections.abc import Awaitable, Callable

import pytest

from feedback_agent.adapters.isolators.deterministic import DeterministicVoiceCleaner
from feedback_agent.adapters.isolators.raw import RawPassThroughIsolator
from feedback_agent.adapters.isolators.routes import SplitPathIsolator
from feedback_agent.adapters.pipecat_runtime.assembly import build_feedback_pipeline
from feedback_agent.application.live_call import LiveFeedbackUseCase
from feedback_agent.application.offers import LiveOfferService
from feedback_agent.domain.enums import IsolationRoute, VoicePipelineMode
from feedback_agent.domain.errors import OfferRejected
from feedback_agent.domain.models import FeedbackRecord, SessionEvent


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
        start: Callable[..., Awaitable[None]],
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
