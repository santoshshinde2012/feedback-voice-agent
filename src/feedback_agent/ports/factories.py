"""Factories the use cases call. Registrations live in the composition root."""

from typing import Protocol

from feedback_agent.domain.enums import IsolationRoute, KrispBackend, VoicePipelineMode
from feedback_agent.ports.audio import AudioIsolator
from feedback_agent.ports.pipeline import VoicePipelineStrategy


class IsolatorFactory(Protocol):
    def create(self, route: IsolationRoute, backend: KrispBackend) -> AudioIsolator: ...


class PipelineFactory(Protocol):
    def create(self, mode: VoicePipelineMode) -> VoicePipelineStrategy: ...
