"""Read saved feedback. Writes go through a different port."""

from collections.abc import Sequence

from feedback_agent.domain.errors import NotFoundError
from feedback_agent.domain.models import FeedbackFilter, FeedbackRecord, FeedbackStats
from feedback_agent.ports.storage import FeedbackReader


class FeedbackQueryUseCase:
    def __init__(self, reader: FeedbackReader) -> None:
        self._reader = reader

    async def get(self, session_id: str) -> FeedbackRecord:
        record = await self._reader.get(session_id)
        if record is None:
            raise NotFoundError(session_id)
        return record

    async def list_recent(self, limit: int = 50) -> Sequence[FeedbackRecord]:
        bounded = min(max(limit, 1), 200)
        return await self._reader.list_recent(bounded)

    async def search(self, query: FeedbackFilter) -> Sequence[FeedbackRecord]:
        return await self._reader.search(query)

    async def stats(self) -> FeedbackStats:
        return await self._reader.stats()
