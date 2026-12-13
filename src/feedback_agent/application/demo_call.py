"""Play the scripted feedback call through the isolator and the chosen pipeline."""

import asyncio
import uuid
from datetime import UTC, datetime

from feedback_agent.application.scenario import scenario_for
from feedback_agent.application.turns import telemetry_from_turns, turn_from_spans
from feedback_agent.domain.audio import frame_for_span
from feedback_agent.domain.enums import (
    DemoScenarioId,
    IsolationRoute,
    KrispBackend,
    SessionSource,
    SpeakerRole,
    VoicePipelineMode,
)
from feedback_agent.domain.hearing import hear_span
from feedback_agent.domain.models import FeedbackRecord, HeardSpan, SessionEvent, TranscriptTurn
from feedback_agent.ports.events import SessionEventPublisher
from feedback_agent.ports.extraction import FeedbackExtractor
from feedback_agent.ports.factories import IsolatorFactory, PipelineFactory
from feedback_agent.ports.storage import FeedbackWriter

_SAMPLE_RATE = 16000


class DemoFeedbackUseCase:
    """Always uses the deterministic cleaner, so a clone with no keys can run it."""

    def __init__(
        self,
        *,
        isolators: IsolatorFactory,
        pipelines: PipelineFactory,
        extractor: FeedbackExtractor,
        writer: FeedbackWriter,
        publisher: SessionEventPublisher,
    ) -> None:
        self._isolators = isolators
        self._pipelines = pipelines
        self._extractor = extractor
        self._writer = writer
        self._publisher = publisher

    async def run(
        self,
        *,
        route: IsolationRoute,
        pipeline_mode: VoicePipelineMode,
        pace_ms: int = 0,
        session_id: str | None = None,
        scenario_id: DemoScenarioId = DemoScenarioId.NOISY_CAFE,
    ) -> FeedbackRecord:
        session_id = session_id or str(uuid.uuid4())
        created_at = datetime.now(UTC).isoformat()
        script = scenario_for(scenario_id)
        isolator = self._isolators.create(route, KrispBackend.DETERMINISTIC)
        strategy = self._pipelines.create(pipeline_mode)
        await self._publish(
            session_id,
            "status",
            {
                "state": "running",
                "route": route.value,
                "pipeline": pipeline_mode.value,
                "scenario_id": scenario_id.value,
            },
        )
        turns: list[TranscriptTurn] = []
        latencies: list[float] = []
        suppressed = 0
        for beat in script.beats:
            if beat.role is SpeakerRole.AGENT:
                reply = await strategy.next_reply(turns, beat.agent_line)
                turns.append(
                    TranscriptTurn(
                        turn_index=len(turns),
                        role=SpeakerRole.AGENT,
                        text=reply,
                        route=route,
                        pipeline_mode=pipeline_mode,
                    )
                )
                await self._emit_turn(session_id, turns[-1])
            else:
                heard: list[HeardSpan] = []
                for span in beat.spans:
                    frame = frame_for_span(
                        sample_rate=_SAMPLE_RATE,
                        speech=True,
                        labels=_labels(span.background, span.short),
                    )
                    result = await isolator.isolate(frame)
                    latencies.append(result.latency_ms)
                    heard_span = hear_span(
                        span,
                        result,
                        agent_holding_floor=beat.agent_holding_floor,
                    )
                    if (
                        span.background
                        and beat.agent_holding_floor
                        and not heard_span.false_barge_in
                    ):
                        suppressed += 1
                    heard.append(heard_span)
                built = turn_from_spans(
                    index=len(turns),
                    role=beat.role,
                    heard=tuple(heard),
                    route=route,
                    pipeline_mode=pipeline_mode,
                )
                if built is not None:
                    turns.append(built)
                    await self._emit_turn(session_id, built)
            await self._emit_telemetry(session_id, turns, route, pipeline_mode, latencies)
            if pace_ms > 0:
                await asyncio.sleep(pace_ms / 1000)
            else:
                await asyncio.sleep(0)
        telemetry = telemetry_from_turns(
            turns=tuple(turns),
            route=route,
            pipeline_mode=pipeline_mode,
            backend=KrispBackend.DETERMINISTIC,
            latencies_ms=tuple(latencies),
            frames_in=len(latencies),
            frames_suppressed=suppressed,
        )
        record = await self._extractor.extract(
            session_id=session_id,
            created_at=created_at,
            turns=turns,
            telemetry=telemetry,
            source=SessionSource.DEMO,
        )
        await self._writer.save(record)
        await self._publish(session_id, "done", {"session_id": session_id, "source": "demo"})
        return record

    async def _emit_turn(self, session_id: str, turn: TranscriptTurn) -> None:
        await self._publish(session_id, "turn", {"turn": turn.model_dump(mode="json")})

    async def _emit_telemetry(
        self,
        session_id: str,
        turns: list[TranscriptTurn],
        route: IsolationRoute,
        pipeline_mode: VoicePipelineMode,
        latencies: list[float],
    ) -> None:
        snapshot = telemetry_from_turns(
            turns=tuple(turns),
            route=route,
            pipeline_mode=pipeline_mode,
            backend=KrispBackend.DETERMINISTIC,
            latencies_ms=tuple(latencies),
            frames_in=len(latencies),
        )
        await self._publish(session_id, "telemetry", snapshot.model_dump(mode="json"))

    async def _publish(self, session_id: str, kind: str, payload: dict[str, object]) -> None:
        await self._publisher.publish(
            SessionEvent(session_id=session_id, kind=kind, payload=payload)
        )


def _labels(background: bool, short: bool) -> tuple[str, ...]:
    labels: list[str] = []
    if background:
        labels.append("background")
    if short:
        labels.append("short")
    if not background:
        labels.append("speech")
    return tuple(labels)
