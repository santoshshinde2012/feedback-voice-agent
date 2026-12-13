"""Publish session events. The API subscribes; it does not own the bus."""

import asyncio
from typing import Protocol

from feedback_agent.domain.models import SessionEvent


class SessionEventPublisher(Protocol):
    async def publish(self, event: SessionEvent) -> None: ...


class SessionEventBus(Protocol):
    async def publish(self, event: SessionEvent) -> None: ...

    def subscribe(self, session_id: str) -> asyncio.Queue[SessionEvent]: ...

    def unsubscribe(self, session_id: str, queue: asyncio.Queue[SessionEvent]) -> None: ...
