"""Read and write are separate protocols so a caller can depend on only one."""

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from feedback_agent.domain.models import FeedbackFilter, FeedbackRecord, FeedbackStats


@runtime_checkable
class FeedbackWriter(Protocol):
    async def save(self, record: FeedbackRecord) -> None: ...


@runtime_checkable
class FeedbackReader(Protocol):
    async def get(self, session_id: str) -> FeedbackRecord | None: ...

    async def list_recent(self, limit: int = 50) -> Sequence[FeedbackRecord]: ...

    async def search(self, query: FeedbackFilter) -> Sequence[FeedbackRecord]: ...

    async def stats(self) -> FeedbackStats: ...
