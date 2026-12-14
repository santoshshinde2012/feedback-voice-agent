"""Open/closed registry. New cleaners register here; use cases do not change."""

from collections.abc import Callable

from feedback_agent.adapters.isolators.raw import RawPassThroughIsolator
from feedback_agent.adapters.isolators.routes import MirroredIsolator, SplitPathIsolator
from feedback_agent.domain.enums import IsolationRoute, KrispBackend
from feedback_agent.domain.errors import IsolatorUnavailable
from feedback_agent.ports.audio import AudioIsolator, VoiceCleaner


class IsolatorRegistry:
    def __init__(self) -> None:
        self._cleaners: dict[KrispBackend, Callable[[], VoiceCleaner]] = {}

    def register_cleaner(self, backend: KrispBackend, factory: Callable[[], VoiceCleaner]) -> None:
        self._cleaners[backend] = factory

    def supports_live(self, backend: KrispBackend) -> bool:
        return backend is not KrispBackend.DETERMINISTIC and backend in self._cleaners

    def create(self, route: IsolationRoute, backend: KrispBackend) -> AudioIsolator:
        if route is IsolationRoute.RAW:
            return RawPassThroughIsolator()
        factory = self._cleaners.get(backend)
        if factory is None:
            raise IsolatorUnavailable(f"no voice cleaner registered for {backend.value}")
        cleaner = factory()
        if route is IsolationRoute.KRISP_ISOLATION:
            return MirroredIsolator(cleaner)
        if route is IsolationRoute.KRISP_SPLIT_PATH:
            return SplitPathIsolator(cleaner)
        raise IsolatorUnavailable(f"unknown isolation route {route.value}")
