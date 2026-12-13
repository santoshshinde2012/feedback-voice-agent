"""Text side of the two OpenAI voice pipelines.

The live audio path is assembled by the Pipecat runtime. ``next_reply`` is the
shared contract: a non-empty spoken line, produced here by a chat client so
tests never open a socket.
"""

from collections.abc import Sequence

from feedback_agent.domain.catalog import pipeline_plan
from feedback_agent.domain.enums import IsolationRoute, SpeakerRole, VoicePipelineMode
from feedback_agent.domain.models import PipelinePlan, TranscriptTurn
from feedback_agent.ports.chat import ChatClient, ChatMessage

_SYSTEM = (
    "You are a product-feedback interviewer on a phone call. "
    "Speak one or two short sentences. No markdown, no lists, no emoji. "
    "Ask for a 1 to 5 score, the product area, and whether you may follow up."
)


class OpenAIVoicePipeline:
    def __init__(self, mode: VoicePipelineMode, client: ChatClient) -> None:
        self._mode = mode
        self._client = client

    @property
    def mode(self) -> VoicePipelineMode:
        return self._mode

    def plan(self, route: IsolationRoute) -> PipelinePlan:
        return pipeline_plan(self._mode, route)

    async def next_reply(self, history: Sequence[TranscriptTurn], user_text: str) -> str:
        messages: list[ChatMessage] = [ChatMessage(role="system", content=_SYSTEM)]
        for turn in history:
            role = "assistant" if turn.role is SpeakerRole.AGENT else "user"
            messages.append(ChatMessage(role=role, content=turn.text))
        if user_text.strip():
            messages.append(ChatMessage(role="user", content=user_text.strip()))
        reply = (await self._client.complete(messages)).strip()
        if not reply:
            raise ValueError("voice pipeline returned an empty reply")
        return reply
