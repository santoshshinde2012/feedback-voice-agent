"""In-memory store. Same contract as SQLite, used by tests and as a double."""

from collections.abc import Sequence

from feedback_agent.domain.models import FeedbackRecord


class MemoryFeedbackRepository:
    def __init__(self) -> None:
        self._rows: dict[str, FeedbackRecord] = {}

    async def save(self, record: FeedbackRecord) -> None:
        self._rows[record.session_id] = record

    async def get(self, session_id: str) -> FeedbackRecord | None:
        return self._rows.get(session_id)

    async def list_recent(self, limit: int = 50) -> Sequence[FeedbackRecord]:
        rows = sorted(self._rows.values(), key=lambda record: record.created_at, reverse=True)
        return rows[:limit]
