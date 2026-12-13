"""Text completion port used by the OpenAI chat adapters. Not a voice API."""

from collections.abc import Sequence
from typing import Protocol

from pydantic import BaseModel, ConfigDict


class ChatMessage(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    role: str
    content: str


class ChatClient(Protocol):
    async def complete(self, messages: Sequence[ChatMessage]) -> str: ...
