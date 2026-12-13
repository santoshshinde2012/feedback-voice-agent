"""Turn a transcript into a feedback record."""

from collections.abc import Sequence
from typing import Protocol

from feedback_agent.domain.enums import SessionSource
from feedback_agent.domain.models import CallTelemetry, FeedbackRecord, TranscriptTurn


class FeedbackExtractor(Protocol):
    async def extract(
        self,
        *,
        session_id: str,
        created_at: str,
        turns: Sequence[TranscriptTurn],
        telemetry: CallTelemetry,
        source: SessionSource,
    ) -> FeedbackRecord: ...
