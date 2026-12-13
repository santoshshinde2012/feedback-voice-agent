"""Assemble both OpenAI pipelines offline. The test never starts a worker or a socket."""

from typing import Any, cast

import pytest
from pipecat.frames.frames import InputAudioRawFrame
from pipecat.observers.base_observer import BaseObserver
from pipecat.processors.frame_processor import FrameDirection

from feedback_agent.adapters.isolators.deterministic import DeterministicVoiceCleaner
from feedback_agent.adapters.isolators.raw import RawPassThroughIsolator
from feedback_agent.adapters.isolators.routes import MirroredIsolator, SplitPathIsolator
from feedback_agent.adapters.pipecat_runtime.assembly import build_feedback_pipeline
from feedback_agent.adapters.pipecat_runtime.cleaned_audio import CleanedFrameShare
from feedback_agent.adapters.pipecat_runtime.processors import RouteAudioProcessor
from feedback_agent.adapters.pipecat_runtime.runner import _rtvi_observer
from feedback_agent.adapters.pipecat_runtime.vad import SplitPathVADAnalyzer
from feedback_agent.domain.audio import AudioFrame, make_pcm
from feedback_agent.domain.catalog import pipeline_stages
from feedback_agent.domain.enums import IsolationRoute, KrispBackend, VoicePipelineMode
from feedback_agent.ports.audio import AudioIsolator

_KEY = "sk-test-not-used"


def _isolator(route: IsolationRoute) -> AudioIsolator:
    if route is IsolationRoute.RAW:
        return RawPassThroughIsolator()
    cleaner = DeterministicVoiceCleaner()
    if route is IsolationRoute.KRISP_ISOLATION:
        return MirroredIsolator(cleaner)
    return SplitPathIsolator(cleaner)


@pytest.mark.parametrize("mode", list(VoicePipelineMode))
@pytest.mark.parametrize("route", list(IsolationRoute))
def test_pipeline_assembles_without_a_paid_call(
    mode: VoicePipelineMode, route: IsolationRoute
) -> None:
    _pipeline, report, processor, _context, transport = build_feedback_pipeline(
        mode=mode,
        route=route,
        isolator=_isolator(route),
        api_key=_KEY,
        system_prompt="You are a product feedback interviewer.",
        stt_model="gpt-4o-mini-transcribe",
        llm_model="gpt-4o-mini",
        tts_model="gpt-realtime-2.1-mini",
        tts_voice="marin",
        realtime_model="gpt-realtime-2.1",
    )
    assert transport is None
    assert report.plan.stages == pipeline_stages(mode)
    assert processor.name == f"route.{route.value}"
    types = report.processor_types
    assert "RouteAudioProcessor" in types
    if mode is VoicePipelineMode.MODULAR:
        assert report.uses_separate_stt_llm_tts is True
        assert report.uses_realtime_llm is False
        assert "OpenAISTTService" in types
        assert "OpenAILLMService" in types
        assert "OpenAIRealtimeTTSService" in types
        assert "OpenAIRealtimeLLMService" not in types
    else:
        assert report.uses_realtime_llm is True
        assert report.uses_separate_stt_llm_tts is False
        assert "OpenAIRealtimeLLMService" in types
        assert "OpenAISTTService" not in types
        assert "OpenAIRealtimeTTSService" not in types
    if route is IsolationRoute.KRISP_SPLIT_PATH:
        assert report.vad_type == "SplitPathVADAnalyzer"
    else:
        assert report.vad_type == "EnergyVADAnalyzer"
    assert _KEY not in " ".join(types)
    assert "RTVIProcessor" in types


def test_realtime_split_path_disables_server_turn_detection() -> None:
    pipeline, _report, _processor, _context, _transport = build_feedback_pipeline(
        mode=VoicePipelineMode.REALTIME,
        route=IsolationRoute.KRISP_SPLIT_PATH,
        isolator=_isolator(IsolationRoute.KRISP_SPLIT_PATH),
        api_key=_KEY,
        system_prompt="You are a product feedback interviewer.",
        stt_model="gpt-4o-mini-transcribe",
        llm_model="gpt-4o-mini",
        tts_model="gpt-realtime-2.1-mini",
        tts_voice="marin",
        realtime_model="gpt-realtime-2.1",
    )
    service = _realtime_service(pipeline)
    turn_detection = _turn_detection(service)
    assert turn_detection is False

    raw_pipeline, *_rest = build_feedback_pipeline(
        mode=VoicePipelineMode.REALTIME,
        route=IsolationRoute.RAW,
        isolator=_isolator(IsolationRoute.RAW),
        api_key=_KEY,
        system_prompt="You are a product feedback interviewer.",
        stt_model="gpt-4o-mini-transcribe",
        llm_model="gpt-4o-mini",
        tts_model="gpt-realtime-2.1-mini",
        tts_voice="marin",
        realtime_model="gpt-realtime-2.1",
    )
    assert _turn_detection(_realtime_service(raw_pipeline)) is None


async def test_split_path_reuses_the_cleaned_frame() -> None:
    class _Counting:
        backend = KrispBackend.CLOUD

        def __init__(self) -> None:
            self.clean_calls = 0
            self.pcm_calls = 0

        async def connect(self) -> None:
            return

        async def clean(self, frame: AudioFrame) -> AudioFrame:
            self.clean_calls += 1
            return frame.model_copy(update={"pcm16": b"\x00" * len(frame.pcm16), "labels": ()})

        def clean_pcm(self, pcm16: bytes, sample_rate: int) -> bytes:
            del sample_rate
            self.pcm_calls += 1
            return b"\x11" * len(pcm16)

    cleaner = _Counting()
    isolator = SplitPathIsolator(cleaner)
    share = CleanedFrameShare()
    processor = RouteAudioProcessor(isolator, share=share)

    async def _push(frame: object, direction: object = FrameDirection.DOWNSTREAM) -> None:
        del frame, direction

    processor.push_frame = _push  # type: ignore[method-assign]
    pcm = make_pcm(sample_rate=16000, speech=True, duration_ms=20)
    await processor.process_frame(
        InputAudioRawFrame(audio=pcm, sample_rate=16000, num_channels=1),
        FrameDirection.DOWNSTREAM,
    )
    vad = SplitPathVADAnalyzer(isolator, share=share)
    assert vad.voice_confidence(pcm) == 0.0
    assert vad.voice_confidence(pcm[2:-2]) == 0.0
    assert cleaner.clean_calls == 1
    assert cleaner.pcm_calls == 0


def test_rtvi_processor_exposes_an_observer() -> None:
    pipeline, *_rest = build_feedback_pipeline(
        mode=VoicePipelineMode.MODULAR,
        route=IsolationRoute.RAW,
        isolator=_isolator(IsolationRoute.RAW),
        api_key=_KEY,
        system_prompt="You are a product feedback interviewer.",
        stt_model="gpt-4o-mini-transcribe",
        llm_model="gpt-4o-mini",
        tts_model="gpt-realtime-2.1-mini",
        tts_voice="marin",
        realtime_model="gpt-realtime-2.1",
    )
    observer = _rtvi_observer(pipeline)
    assert isinstance(observer, BaseObserver)


def _realtime_service(pipeline: object) -> Any:
    processors = cast(Any, pipeline).processors
    for processor in processors:
        if type(processor).__name__ == "OpenAIRealtimeLLMService":
            return processor
    raise AssertionError("realtime service was not assembled")


def _turn_detection(service: Any) -> object:
    settings = service._settings
    props = settings.session_properties
    audio = props.audio
    assert audio is not None and audio.input is not None
    return audio.input.turn_detection
