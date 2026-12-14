"""In-process event bus with a backlog so a late subscriber still sees the call."""

import asyncio
import threading
from collections import OrderedDict

from feedback_agent.domain.models import SessionEvent

# Enough sessions for a studio run. Older backlogs are dropped so memory stays flat.
MAX_SESSIONS = 256


class MemoryEventBus:
    def __init__(self, *, max_sessions: int = MAX_SESSIONS) -> None:
        self._history: OrderedDict[str, list[SessionEvent]] = OrderedDict()
        self._queues: dict[str, list[asyncio.Queue[SessionEvent]]] = {}
        self._max_sessions = max(1, max_sessions)
        self._lock = threading.Lock()

    async def publish(self, event: SessionEvent) -> None:
        with self._lock:
            backlog = self._history.setdefault(event.session_id, [])
            backlog.append(event)
            self._history.move_to_end(event.session_id)
            while len(self._history) > self._max_sessions:
                self._history.popitem(last=False)
            queues = list(self._queues.get(event.session_id, []))
        for queue in queues:
            queue.put_nowait(event)

    def has_session(self, session_id: str) -> bool:
        with self._lock:
            return session_id in self._history

    def subscribe(self, session_id: str) -> asyncio.Queue[SessionEvent]:
        queue: asyncio.Queue[SessionEvent] = asyncio.Queue()
        with self._lock:
            history = list(self._history.get(session_id, []))
            self._queues.setdefault(session_id, []).append(queue)
        for event in history:
            queue.put_nowait(event)
        return queue

    def unsubscribe(self, session_id: str, queue: asyncio.Queue[SessionEvent]) -> None:
        """Forget a listener once its stream closes, so queues do not pile up."""
        with self._lock:
            queues = self._queues.get(session_id, [])
            if queue in queues:
                queues.remove(queue)
            if not queues:
                self._queues.pop(session_id, None)

    def listener_count(self, session_id: str) -> int:
        with self._lock:
            return len(self._queues.get(session_id, []))

    def history(self, session_id: str) -> tuple[SessionEvent, ...]:
        with self._lock:
            return tuple(self._history.get(session_id, []))
