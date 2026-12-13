"""Voice pipeline strategy. Live and demo implementations share this contract."""

from collections.abc import Sequence
from typing import Protocol

from feedback_agent.domain.enums import IsolationRoute, VoicePipelineMode
from feedback_agent.domain.models import PipelinePlan, TranscriptTurn


class VoicePipelineStrategy(Protocol):
    @property
    def mode(self) -> VoicePipelineMode: ...

    def plan(self, route: IsolationRoute) -> PipelinePlan:
        """Describe the stages and which audio each listener hears."""
        ...

    async def next_reply(self, history: Sequence[TranscriptTurn], user_text: str) -> str:
        """Return the next spoken agent line. Must be non-empty text, never audio."""
        ...
