"""In-memory store. Same contract as SQLite, used by tests and as a double."""

from collections.abc import Sequence

from feedback_agent.domain.models import FeedbackFilter, FeedbackRecord, FeedbackStats
from feedback_agent.domain.search import record_matches, summarize


class MemoryFeedbackRepository:
    def __init__(self) -> None:
        self._rows: dict[str, FeedbackRecord] = {}

    async def save(self, record: FeedbackRecord) -> None:
        self._rows[record.session_id] = record

    async def get(self, session_id: str) -> FeedbackRecord | None:
        return self._rows.get(session_id)

    async def list_recent(self, limit: int = 50) -> Sequence[FeedbackRecord]:
        return await self.search(FeedbackFilter(limit=limit))

    async def search(self, query: FeedbackFilter) -> Sequence[FeedbackRecord]:
        rows = [record for record in self._rows.values() if record_matches(record, query)]
        rows.sort(key=lambda record: record.created_at, reverse=True)
        return rows[: query.limit]

    async def stats(self) -> FeedbackStats:
        return summarize(tuple(self._rows.values()))

    async def ping(self) -> bool:
        return True

    async def close(self) -> None:
        return None
