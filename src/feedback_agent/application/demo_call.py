"""Play the scripted feedback call through the isolator and the chosen pipeline."""

import asyncio
import uuid
from contextlib import aclosing
from dataclasses import dataclass, field
from datetime import UTC, datetime

from feedback_agent.application.scenario import ScenarioBeat, scenario_for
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
from feedback_agent.domain.models import (
    CallTelemetry,
    FeedbackRecord,
    HeardSpan,
    SessionEvent,
    TranscriptTurn,
)
from feedback_agent.ports.audio import AudioIsolator
from feedback_agent.ports.events import SessionEventPublisher
from feedback_agent.ports.extraction import FeedbackExtractor
from feedback_agent.ports.factories import IsolatorFactory, PipelineFactory
from feedback_agent.ports.pipeline import VoicePipelineStrategy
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
        async with aclosing(self._isolators.create(route, KrispBackend.DETERMINISTIC)) as isolator:
            await isolator.connect()
            playback = _Playback(isolator, strategy)
            for beat in script.beats:
                turn = await playback.play(beat)
                if turn is not None:
                    await self._publish(session_id, "turn", {"turn": turn.model_dump(mode="json")})
                await self._publish(
                    session_id, "telemetry", playback.telemetry().model_dump(mode="json")
                )
                await asyncio.sleep(max(0, pace_ms) / 1000)

        record = await self._extractor.extract(
            session_id=session_id,
            created_at=created_at,
            turns=playback.turns,
            telemetry=playback.telemetry(),
            source=SessionSource.DEMO,
        )
        await self._writer.save(record)
        await self._publish(session_id, "done", {"session_id": session_id, "source": "demo"})
        return record

    async def _publish(self, session_id: str, kind: str, payload: dict[str, object]) -> None:
        await self._publisher.publish(
            SessionEvent(session_id=session_id, kind=kind, payload=payload)
        )


@dataclass
class _Playback:
    """Simulate one script and count exactly what each listener heard."""

    isolator: AudioIsolator
    strategy: VoicePipelineStrategy
    turns: list[TranscriptTurn] = field(default_factory=list)
    latencies: list[float] = field(default_factory=list)
    suppressed: int = 0

    async def play(self, beat: ScenarioBeat) -> TranscriptTurn | None:
        if beat.role is SpeakerRole.AGENT:
            turn: TranscriptTurn | None = TranscriptTurn(
                turn_index=len(self.turns),
                role=beat.role,
                text=await self.strategy.next_reply(self.turns, beat.agent_line),
                route=self.isolator.route,
                pipeline_mode=self.strategy.mode,
            )
        else:
            turn = await self._listen(beat)
        if turn is not None:
            self.turns.append(turn)
        return turn

    async def _listen(self, beat: ScenarioBeat) -> TranscriptTurn | None:
        heard: list[HeardSpan] = []
        for span in beat.spans:
            frame = frame_for_span(
                sample_rate=_SAMPLE_RATE,
                speech=True,
                labels=_labels(span.background, span.short),
            )
            result = await self.isolator.isolate(frame)
            self.latencies.append(result.latency_ms)
            outcome = hear_span(span, result, agent_holding_floor=beat.agent_holding_floor)
            if span.background and beat.agent_holding_floor and not outcome.false_barge_in:
                self.suppressed += 1
            heard.append(outcome)
        return turn_from_spans(
            index=len(self.turns),
            role=beat.role,
            heard=tuple(heard),
            route=self.isolator.route,
            pipeline_mode=self.strategy.mode,
        )

    def telemetry(self) -> CallTelemetry:
        return telemetry_from_turns(
            turns=tuple(self.turns),
            route=self.isolator.route,
            pipeline_mode=self.strategy.mode,
            backend=self.isolator.backend,
            latencies_ms=tuple(self.latencies),
            frames_in=len(self.latencies),
            frames_suppressed=self.suppressed,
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
