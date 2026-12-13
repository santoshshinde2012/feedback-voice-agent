"""Scripted agent lines for the $0 demo. Both pipeline modes share the lines."""

from collections.abc import Sequence

from feedback_agent.domain.catalog import pipeline_plan
from feedback_agent.domain.enums import IsolationRoute, SpeakerRole, VoicePipelineMode
from feedback_agent.domain.models import PipelinePlan, TranscriptTurn


class ScriptedVoicePipeline:
    def __init__(self, mode: VoicePipelineMode, replies: tuple[str, ...]) -> None:
        if not replies:
            raise ValueError("scripted pipeline needs at least one reply")
        self._mode = mode
        self._replies = replies

    @property
    def mode(self) -> VoicePipelineMode:
        return self._mode

    def plan(self, route: IsolationRoute) -> PipelinePlan:
        return pipeline_plan(self._mode, route)

    async def next_reply(self, history: Sequence[TranscriptTurn], user_text: str) -> str:
        """Speak the next scripted line.

        The $0 demo passes that line as ``user_text``. An empty string keeps the
        reply list this pipeline was built with, which the contract tests use.
        """
        agent_turns = sum(1 for turn in history if turn.role is SpeakerRole.AGENT)
        index = min(agent_turns, len(self._replies) - 1)
        line = user_text.strip() or self._replies[index]
        if _barge_since_last_agent(history):
            return f"Sorry, I heard someone else in the room. I am still with you. {line}"
        return line


def _barge_since_last_agent(history: Sequence[TranscriptTurn]) -> bool:
    for turn in reversed(history):
        if turn.role is SpeakerRole.AGENT:
            return False
        if turn.false_barge_in:
            return True
    return False
