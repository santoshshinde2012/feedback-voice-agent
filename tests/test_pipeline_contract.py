"""Every voice pipeline strategy exposes the same plan and reply contract."""

import pytest

from feedback_agent.adapters.pipelines.openai_strategy import OpenAIVoicePipeline
from feedback_agent.adapters.pipelines.registry import PipelineRegistry
from feedback_agent.adapters.pipelines.scripted import ScriptedVoicePipeline
from feedback_agent.application.scenario import AGENT_REPLIES
from feedback_agent.domain.catalog import pipeline_stages
from feedback_agent.domain.enums import IsolationRoute, VoicePipelineMode
from feedback_agent.domain.models import TranscriptTurn
from feedback_agent.ports.pipeline import VoicePipelineStrategy
from tests.conftest import ScriptedChat


def _strategies() -> list[VoicePipelineStrategy]:
    chat = ScriptedChat("Thanks for telling me about the login screen.")
    return [
        ScriptedVoicePipeline(VoicePipelineMode.MODULAR, AGENT_REPLIES),
        ScriptedVoicePipeline(VoicePipelineMode.REALTIME, AGENT_REPLIES),
        OpenAIVoicePipeline(VoicePipelineMode.MODULAR, chat),
        OpenAIVoicePipeline(VoicePipelineMode.REALTIME, chat),
    ]


@pytest.mark.parametrize("strategy", _strategies())
@pytest.mark.parametrize("route", list(IsolationRoute))
async def test_pipeline_contract(strategy: VoicePipelineStrategy, route: IsolationRoute) -> None:
    plan = strategy.plan(route)
    assert plan.mode is strategy.mode
    assert plan.route is route
    assert plan.stages == pipeline_stages(strategy.mode)
    if strategy.mode is VoicePipelineMode.MODULAR:
        assert "stt" in plan.stages
        assert "llm" in plan.stages
        assert "tts" in plan.stages
        assert "realtime" not in plan.stages
    else:
        assert "realtime" in plan.stages
        assert "stt" not in plan.stages
        assert "tts" not in plan.stages
    if route is IsolationRoute.RAW:
        assert plan.vad_hears == "original"
        assert plan.stt_hears == "original"
    elif route is IsolationRoute.KRISP_ISOLATION:
        assert plan.vad_hears == "isolated"
        assert plan.stt_hears == "isolated"
    else:
        assert plan.vad_hears == "isolated"
        assert plan.stt_hears == "original"
    reply = await strategy.next_reply((), "")
    again = await strategy.next_reply((), "")
    assert reply.strip()
    assert again == reply
    assert "pcm" not in reply.lower()


def test_registry_swaps_modes_without_a_new_use_case() -> None:
    registry = PipelineRegistry()
    registry.register(
        VoicePipelineMode.MODULAR,
        lambda: ScriptedVoicePipeline(VoicePipelineMode.MODULAR, AGENT_REPLIES),
    )
    created = registry.create(VoicePipelineMode.MODULAR)
    assert created.mode is VoicePipelineMode.MODULAR


async def test_scripted_reply_apologizes_after_a_false_barge_in() -> None:
    strategy = ScriptedVoicePipeline(VoicePipelineMode.MODULAR, AGENT_REPLIES)
    first = await strategy.next_reply((), "")
    history = (
        TranscriptTurn(
            turn_index=0,
            role=__import__(
                "feedback_agent.domain.enums", fromlist=["SpeakerRole"]
            ).SpeakerRole.AGENT,
            text=first,
            route=IsolationRoute.RAW,
            pipeline_mode=VoicePipelineMode.MODULAR,
        ),
        TranscriptTurn(
            turn_index=1,
            role=__import__(
                "feedback_agent.domain.enums", fromlist=["SpeakerRole"]
            ).SpeakerRole.BYSTANDER,
            text="Pass the salt",
            leaked_background=("Pass the salt",),
            false_barge_in=True,
            route=IsolationRoute.RAW,
            pipeline_mode=VoicePipelineMode.MODULAR,
        ),
    )
    reply = await strategy.next_reply(history, "")
    assert "someone else in the room" in reply
