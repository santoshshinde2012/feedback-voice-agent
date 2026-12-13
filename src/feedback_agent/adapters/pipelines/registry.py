"""Register a pipeline mode without editing the use case."""

from collections.abc import Callable

from feedback_agent.domain.enums import VoicePipelineMode
from feedback_agent.domain.errors import LiveNotConfigured
from feedback_agent.ports.pipeline import VoicePipelineStrategy


class PipelineRegistry:
    def __init__(self) -> None:
        self._factories: dict[VoicePipelineMode, Callable[[], VoicePipelineStrategy]] = {}

    def register(
        self,
        mode: VoicePipelineMode,
        factory: Callable[[], VoicePipelineStrategy],
    ) -> None:
        self._factories[mode] = factory

    def create(self, mode: VoicePipelineMode) -> VoicePipelineStrategy:
        factory = self._factories.get(mode)
        if factory is None:
            raise LiveNotConfigured(mode.value)
        return factory()
