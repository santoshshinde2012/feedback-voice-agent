"""Publish session events. Subscribers live in the API adapter, not here."""

from typing import Protocol

from feedback_agent.domain.models import SessionEvent


class SessionEventPublisher(Protocol):
    async def publish(self, event: SessionEvent) -> None: ...
