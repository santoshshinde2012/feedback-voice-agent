"""Open and close a live feedback session. The Pipecat runner is not imported here."""

import uuid
from datetime import UTC, datetime

from feedback_agent.domain.enums import IsolationRoute, SessionSource, VoicePipelineMode
from feedback_agent.domain.errors import LiveNotConfigured
from feedback_agent.domain.models import CallTelemetry, FeedbackRecord, SessionEvent, TranscriptTurn
from feedback_agent.ports.events import SessionEventPublisher
from feedback_agent.ports.extraction import FeedbackExtractor
from feedback_agent.ports.storage import FeedbackWriter


class LiveFeedbackUseCase:
    def __init__(
        self,
        *,
        extractor: FeedbackExtractor,
        writer: FeedbackWriter,
        publisher: SessionEventPublisher,
        openai_configured: bool,
        krisp_ready: bool,
    ) -> None:
        self._extractor = extractor
        self._writer = writer
        self._publisher = publisher
        self._openai_configured = openai_configured
        self._krisp_ready = krisp_ready
        self._open: dict[str, tuple[IsolationRoute, VoicePipelineMode]] = {}

    def assert_ready(self, route: IsolationRoute) -> None:
        if not self._openai_configured:
            raise LiveNotConfigured("OPENAI_API_KEY")
        if route is not IsolationRoute.RAW and not self._krisp_ready:
            raise LiveNotConfigured("KRISP_API_KEY or KRISP_VIVA_FILTER_MODEL_PATH")

    async def open(self, route: IsolationRoute, pipeline_mode: VoicePipelineMode) -> str:
        self.assert_ready(route)
        session_id = str(uuid.uuid4())
        self._open[session_id] = (route, pipeline_mode)
        await self._publisher.publish(
            SessionEvent(
                session_id=session_id,
                kind="status",
                payload={
                    "state": "live",
                    "route": route.value,
                    "pipeline": pipeline_mode.value,
                },
            )
        )
        return session_id

    def peek(self, session_id: str) -> tuple[IsolationRoute, VoicePipelineMode] | None:
        return self._open.get(session_id)

    def drop_open(self) -> None:
        self._open.clear()

    async def finalize(
        self,
        session_id: str,
        turns: tuple[TranscriptTurn, ...],
        telemetry: CallTelemetry,
    ) -> FeedbackRecord:
        created_at = datetime.now(UTC).isoformat()
        record = await self._extractor.extract(
            session_id=session_id,
            created_at=created_at,
            turns=turns,
            telemetry=telemetry,
            source=SessionSource.LIVE,
        )
        await self._writer.save(record)
        self._open.pop(session_id, None)
        await self._publisher.publish(
            SessionEvent(
                session_id=session_id,
                kind="done",
                payload={"session_id": session_id, "source": "live"},
            )
        )
        return record
