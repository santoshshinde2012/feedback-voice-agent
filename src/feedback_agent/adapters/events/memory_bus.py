"""In-process event bus with a backlog so a late subscriber still sees the call."""

import asyncio
import threading

from feedback_agent.domain.models import SessionEvent


class MemoryEventBus:
    def __init__(self) -> None:
        self._history: dict[str, list[SessionEvent]] = {}
        self._queues: dict[str, list[asyncio.Queue[SessionEvent]]] = {}
        self._lock = threading.Lock()

    async def publish(self, event: SessionEvent) -> None:
        with self._lock:
            self._history.setdefault(event.session_id, []).append(event)
            queues = list(self._queues.get(event.session_id, []))
        for queue in queues:
            queue.put_nowait(event)

    def subscribe(self, session_id: str) -> asyncio.Queue[SessionEvent]:
        queue: asyncio.Queue[SessionEvent] = asyncio.Queue()
        with self._lock:
            history = list(self._history.get(session_id, []))
            self._queues.setdefault(session_id, []).append(queue)
        for event in history:
            queue.put_nowait(event)
        return queue

    def history(self, session_id: str) -> tuple[SessionEvent, ...]:
        return tuple(self._history.get(session_id, []))
