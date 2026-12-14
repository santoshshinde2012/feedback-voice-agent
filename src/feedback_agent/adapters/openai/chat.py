"""OpenAI chat completions client. The API key is never logged."""

from collections.abc import Sequence

import httpx

from feedback_agent.domain.errors import ChatUnavailable, LiveNotConfigured
from feedback_agent.ports.chat import ChatMessage


class OpenAIChatClient:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str = "https://api.openai.com/v1",
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")

    async def complete(self, messages: Sequence[ChatMessage]) -> str:
        if not self._api_key:
            raise LiveNotConfigured("OPENAI_API_KEY")
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    f"{self._base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    json={
                        "model": self._model,
                        "temperature": 0.2,
                        "messages": [
                            {"role": item.role, "content": item.content} for item in messages
                        ],
                    },
                )
                response.raise_for_status()
                body = response.json()
        except httpx.HTTPError as exc:
            raise ChatUnavailable("OpenAI chat request failed") from exc
        except ValueError as exc:
            raise ChatUnavailable("OpenAI chat response was not valid JSON") from exc
        choices = body.get("choices") if isinstance(body, dict) else None
        if not isinstance(choices, list) or not choices:
            raise ChatUnavailable("OpenAI chat response had no choices")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise ChatUnavailable("OpenAI chat response was empty")
        return content
