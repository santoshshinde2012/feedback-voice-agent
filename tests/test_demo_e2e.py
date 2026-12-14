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
from feedback_agent.domain.enums import (
    DemoScenarioId,
    IsolationRoute,
    KrispBackend,
    Sentiment,
    VoicePipelineMode,
)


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
        assert record.sentiment is Sentiment.MIXED
        assert record.product_area == "login"
        assert record.follow_up_permitted is True
        assert record.telemetry.pipeline_mode is mode
        assert record.telemetry.isolation_latency_basis == (
            "measured" if record.route_mode is IsolationRoute.RAW else "modeled"
        )
        if record.route_mode is not IsolationRoute.RAW:
            assert record.telemetry.isolation_latency_ms == 18.0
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


async def test_three_scenarios_are_distinct_and_keep_the_route() -> None:
    use_case = _use_case(MemoryEventBus(), MemoryFeedbackRepository())
    cafe = await use_case.run(
        route=IsolationRoute.RAW,
        pipeline_mode=VoicePipelineMode.MODULAR,
        scenario_id=DemoScenarioId.NOISY_CAFE,
    )
    office_raw = await use_case.run(
        route=IsolationRoute.RAW,
        pipeline_mode=VoicePipelineMode.MODULAR,
        scenario_id=DemoScenarioId.OPEN_OFFICE,
    )
    office_split = await use_case.run(
        route=IsolationRoute.KRISP_SPLIT_PATH,
        pipeline_mode=VoicePipelineMode.REALTIME,
        scenario_id=DemoScenarioId.OPEN_OFFICE,
    )
    quiet = await use_case.run(
        route=IsolationRoute.KRISP_ISOLATION,
        pipeline_mode=VoicePipelineMode.MODULAR,
        scenario_id=DemoScenarioId.QUIET_CHECKOUT,
    )

    assert cafe.product_area == "login"
    assert cafe.csat_score == 4
    assert cafe.sentiment is Sentiment.MIXED
    assert cafe.follow_up_permitted is True
    assert cafe.route_mode is IsolationRoute.RAW

    assert office_raw.product_area == "reporting"
    assert office_raw.csat_score == 4
    assert office_raw.sentiment is Sentiment.POSITIVE
    assert office_raw.follow_up_permitted is True
    assert office_raw.telemetry.false_barge_ins >= 1
    assert "standup" in " ".join(turn.text for turn in office_raw.transcript)
    assert office_split.product_area == "reporting"
    assert office_split.csat_score == 4
    assert office_split.route_mode is IsolationRoute.KRISP_SPLIT_PATH
    assert office_split.telemetry.false_barge_ins == 0
    assert office_split.telemetry.leaked_background_words >= 1
    blob = " ".join(turn.text for turn in office_split.transcript).lower()
    assert "standup" in blob
    assert "workspace export" in blob

    assert quiet.product_area == "checkout"
    assert quiet.csat_score == 5
    assert quiet.sentiment is Sentiment.POSITIVE
    assert quiet.follow_up_permitted is False
    assert quiet.telemetry.false_barge_ins == 0
    assert quiet.telemetry.clipped_words == 0
    assert quiet.telemetry.leaked_background_words == 0
    assert quiet.route_mode is IsolationRoute.KRISP_ISOLATION


async def test_demo_releases_the_cleaner_on_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    lifecycle: list[str] = []

    async def connect(self: DeterministicVoiceCleaner) -> None:
        lifecycle.append("connect")

    async def close(self: DeterministicVoiceCleaner) -> None:
        lifecycle.append("close")

    async def fail(self: DeterministicVoiceCleaner, frame: object) -> None:
        lifecycle.append("clean")
        raise RuntimeError("failed cleaning")

    monkeypatch.setattr(DeterministicVoiceCleaner, "connect", connect)
    monkeypatch.setattr(DeterministicVoiceCleaner, "aclose", close)
    monkeypatch.setattr(DeterministicVoiceCleaner, "clean", fail)
    bus = MemoryEventBus()
    store = MemoryFeedbackRepository()
    with pytest.raises(RuntimeError, match="failed cleaning"):
        await _use_case(bus, store).run(
            session_id="failed",
            route=IsolationRoute.KRISP_SPLIT_PATH,
            pipeline_mode=VoicePipelineMode.MODULAR,
        )
    assert lifecycle == ["connect", "clean", "close"]
    assert not await store.list_recent()
    assert all(event.kind != "done" for event in bus.history("failed"))
