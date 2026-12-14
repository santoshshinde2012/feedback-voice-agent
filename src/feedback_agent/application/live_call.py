"""Open and close a live feedback session. The Pipecat runner is not imported here."""

import uuid
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime
from time import monotonic

from feedback_agent.domain.enums import (
    IsolationRoute,
    SessionSource,
    SpeakerRole,
    VoicePipelineMode,
)
from feedback_agent.domain.errors import ExtractionError, LiveNotConfigured
from feedback_agent.domain.models import CallTelemetry, FeedbackRecord, SessionEvent, TranscriptTurn
from feedback_agent.ports.events import SessionEventPublisher
from feedback_agent.ports.extraction import FeedbackExtractor
from feedback_agent.ports.storage import FeedbackWriter

# An unclaimed microphone prompt must not keep a reservation indefinitely.
_OFFER_WINDOW_SECONDS = 300
_MAX_PENDING = 256


@dataclass(frozen=True)
class _Reservation:
    expires_at: float
    route: IsolationRoute
    pipeline: VoicePipelineMode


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
        self._pending: OrderedDict[str, _Reservation] = OrderedDict()

    def assert_ready(self, route: IsolationRoute) -> None:
        if not self._openai_configured:
            raise LiveNotConfigured("OPENAI_API_KEY")
        if route is not IsolationRoute.RAW and not self._krisp_ready:
            raise LiveNotConfigured("KRISP_API_KEY or KRISP_VIVA_FILTER_MODEL_PATH")

    async def open(self, route: IsolationRoute, pipeline_mode: VoicePipelineMode) -> str:
        self.assert_ready(route)
        session_id = str(uuid.uuid4())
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
        self._expire_pending()
        if len(self._pending) >= _MAX_PENDING:
            self._pending.popitem(last=False)
        self._pending[session_id] = _Reservation(
            monotonic() + _OFFER_WINDOW_SECONDS, route, pipeline_mode
        )
        return session_id

    def _expire_pending(self) -> None:
        now = monotonic()
        while self._pending and next(iter(self._pending.values())).expires_at <= now:
            self._pending.popitem(last=False)

    def peek(self, session_id: str) -> tuple[IsolationRoute, VoicePipelineMode] | None:
        self._expire_pending()
        pending = self._pending.get(session_id)
        return (pending.route, pending.pipeline) if pending else None

    def discard(self, session_id: str) -> None:
        self._pending.pop(session_id, None)

    def drop_open(self) -> None:
        self._pending.clear()

    async def finalize(
        self,
        session_id: str,
        turns: tuple[TranscriptTurn, ...],
        telemetry: CallTelemetry,
    ) -> FeedbackRecord:
        self.discard(session_id)
        if not any(turn.role is SpeakerRole.CALLER and turn.text.strip() for turn in turns):
            raise ExtractionError("No caller feedback was transcribed.")
        created_at = datetime.now(UTC).isoformat()
        record = await self._extractor.extract(
            session_id=session_id,
            created_at=created_at,
            turns=turns,
            telemetry=telemetry,
            source=SessionSource.LIVE,
        )
        await self._writer.save(record)
        await self._publisher.publish(
            SessionEvent(
                session_id=session_id,
                kind="done",
                payload={"session_id": session_id, "source": "live"},
            )
        )
        return record
