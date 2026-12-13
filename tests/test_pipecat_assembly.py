"""Assemble both OpenAI pipelines offline. The test never starts a worker or a socket."""

import pytest

from feedback_agent.adapters.isolators.deterministic import DeterministicVoiceCleaner
from feedback_agent.adapters.isolators.raw import RawPassThroughIsolator
from feedback_agent.adapters.isolators.routes import MirroredIsolator, SplitPathIsolator
from feedback_agent.adapters.pipecat_runtime.assembly import build_feedback_pipeline
from feedback_agent.domain.catalog import pipeline_stages
from feedback_agent.domain.enums import IsolationRoute, VoicePipelineMode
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
