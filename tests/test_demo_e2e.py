"""The $0 demo call differs by route and still saves a feedback report."""

from collections.abc import Callable

import pytest

from feedback_agent.adapters.events.memory_bus import MemoryEventBus
from feedback_agent.adapters.extractors.rule_based import RuleBasedFeedbackExtractor
from feedback_agent.adapters.isolators.deterministic import DeterministicVoiceCleaner
from feedback_agent.adapters.isolators.registry import IsolatorRegistry
from feedback_agent.adapters.pipelines.registry import PipelineRegistry
from feedback_agent.adapters.pipelines.scripted import ScriptedVoicePipeline
from feedback_agent.adapters.storage.memory import MemoryFeedbackRepository
from feedback_agent.application.demo_call import DemoFeedbackUseCase
from feedback_agent.application.export import render_markdown
from feedback_agent.application.scenario import AGENT_REPLIES
from feedback_agent.domain.enums import IsolationRoute, KrispBackend, VoicePipelineMode


def _use_case(bus: MemoryEventBus, store: MemoryFeedbackRepository) -> DemoFeedbackUseCase:
    isolators = IsolatorRegistry()
    isolators.register_cleaner(KrispBackend.DETERMINISTIC, DeterministicVoiceCleaner)
    pipelines = PipelineRegistry()

    def _scripted(mode: VoicePipelineMode) -> Callable[[], ScriptedVoicePipeline]:
        def factory() -> ScriptedVoicePipeline:
            return ScriptedVoicePipeline(mode, AGENT_REPLIES)

        return factory

    for mode in (VoicePipelineMode.MODULAR, VoicePipelineMode.REALTIME):
        pipelines.register(mode, _scripted(mode))
    return DemoFeedbackUseCase(
        isolators=isolators,
        pipelines=pipelines,
        extractor=RuleBasedFeedbackExtractor(),
        writer=store,
        publisher=bus,
    )


@pytest.mark.parametrize("mode", list(VoicePipelineMode))
async def test_demo_routes(mode: VoicePipelineMode) -> None:
    bus = MemoryEventBus()
    store = MemoryFeedbackRepository()
    use_case = _use_case(bus, store)
    reports = {}
    for route in IsolationRoute:
        reports[route] = await use_case.run(route=route, pipeline_mode=mode, pace_ms=0)

    raw = reports[IsolationRoute.RAW]
    isolated = reports[IsolationRoute.KRISP_ISOLATION]
    split = reports[IsolationRoute.KRISP_SPLIT_PATH]

    assert raw.telemetry.false_barge_ins >= 1
    assert raw.telemetry.leaked_background_words >= 1
    assert raw.telemetry.clipped_words == 0
    assert any(turn.false_barge_in for turn in raw.transcript)
    assert "Pass the salt" in " ".join(turn.text for turn in raw.transcript)

    assert isolated.telemetry.false_barge_ins == 0
    assert isolated.telemetry.leaked_background_words == 0
    assert isolated.telemetry.clipped_words >= 1
    assert "4821" not in " ".join(turn.text for turn in isolated.transcript)
    assert "Pass the salt" not in " ".join(turn.text for turn in isolated.transcript)
    assert any(turn.clipped for turn in isolated.transcript)

    assert split.telemetry.false_barge_ins == 0
    assert split.telemetry.leaked_background_words >= 1
    assert split.telemetry.clipped_words == 0
    assert "4821" in " ".join(turn.text for turn in split.transcript)
    assert "Four." in " ".join(turn.text for turn in split.transcript)
    assert not any(turn.false_barge_in for turn in split.transcript)

    for record in reports.values():
        assert record.csat_score == 4
        assert record.product_area == "login"
        assert record.follow_up_permitted is True
        assert record.telemetry.pipeline_mode is mode
        assert "4821" not in record.summary
        saved = await store.get(record.session_id)
        assert saved == record
        markdown = render_markdown(record)
        assert "Audio was not stored." in markdown
        assert f"CSAT: {record.csat_score}" in markdown
        kinds = [event.kind for event in bus.history(record.session_id)]
        assert "turn" in kinds
        assert "telemetry" in kinds
        assert kinds[-1] == "done"


async def test_raw_agent_acknowledges_the_barge_in() -> None:
    use_case = _use_case(MemoryEventBus(), MemoryFeedbackRepository())
    record = await use_case.run(
        route=IsolationRoute.RAW,
        pipeline_mode=VoicePipelineMode.MODULAR,
        pace_ms=0,
    )
    agent = " ".join(turn.text for turn in record.transcript if turn.role.value == "agent")
    assert "someone else in the room" in agent
