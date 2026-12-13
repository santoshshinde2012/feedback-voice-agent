"""Krisp Cloud voice isolation.

The master API key is used only to mint a short-lived session token.
The websocket receives that token, never the master key, and never a file path.
"""

import asyncio
import json
from typing import Protocol

import httpx

from feedback_agent.adapters.tls import default_ssl_context
from feedback_agent.domain.audio import AudioFrame
from feedback_agent.domain.enums import KrispBackend
from feedback_agent.domain.errors import IsolatorUnavailable

TOKEN_URL = "https://api.developers.krisp.ai/v2/sdk/tokens/session"
SOCKET_URL = "wss://streaming.krisp.ai/voice-isolation"
_FRAME_MS = 30


def token_request(api_key: str) -> tuple[str, dict[str, str], dict[str, object]]:
    """Build the session-token call. The key stays in the header, not in a log line."""
    return (
        TOKEN_URL,
        {"Authorization": f"api-key {api_key}", "Content-Type": "application/json"},
        {"usage_type": "viva", "expiration_ttl": 30},
    )


def hello_message(*, model: str, sample_rate: int, suppression_level: float) -> dict[str, object]:
    return {
        "model": model,
        "sample_rate": sample_rate,
        "suppression_level": suppression_level,
    }


class KrispCloudTransport(Protocol):
    async def session_token(self, api_key: str) -> str: ...

    async def isolate_frame(
        self,
        *,
        session_token: str,
        hello: dict[str, object],
        pcm16: bytes,
    ) -> bytes: ...


class HttpxKrispCloudTransport:
    """Production transport. Tests inject a fake instead of calling this."""

    def __init__(self, *, model: str, suppression_level: float) -> None:
        self._model = model
        self._suppression_level = suppression_level

    async def session_token(self, api_key: str) -> str:
        url, headers, body = token_request(api_key)
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(url, headers=headers, json=body)
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPError as exc:
            raise IsolatorUnavailable("Krisp Cloud rejected the session token request") from exc
        data = payload.get("data") if isinstance(payload, dict) else None
        token = data.get("session_key") if isinstance(data, dict) else None
        if not isinstance(token, str) or not token:
            raise IsolatorUnavailable("Krisp Cloud returned no session token")
        return token

    async def isolate_frame(
        self,
        *,
        session_token: str,
        hello: dict[str, object],
        pcm16: bytes,
    ) -> bytes:
        try:
            import websockets
        except ImportError as exc:  # pragma: no cover - websockets ships with pipecat
            raise IsolatorUnavailable("websockets is not installed") from exc
        try:
            async with websockets.connect(
                SOCKET_URL,
                additional_headers={"Authorization": f"api-key {session_token}"},
                open_timeout=15,
                ssl=default_ssl_context(),
            ) as socket:
                await socket.send(json.dumps(hello))
                ready = await socket.recv()
                if isinstance(ready, bytes) or '"ready"' not in str(ready):
                    raise IsolatorUnavailable("Krisp Cloud did not accept the session")
                await socket.send(pcm16)
                cleaned = await socket.recv()
        except IsolatorUnavailable:
            raise
        except Exception as exc:
            raise IsolatorUnavailable("Krisp Cloud voice isolation failed") from exc
        if not isinstance(cleaned, bytes):
            raise IsolatorUnavailable("Krisp Cloud returned a non-audio frame")
        return cleaned

    async def isolate_sequence(
        self,
        *,
        session_token: str,
        hello: dict[str, object],
        frames: list[bytes],
    ) -> list[bytes]:
        """One websocket for a whole clip. Each frame is exactly 30 ms."""
        if not frames:
            return []
        try:
            import websockets
        except ImportError as exc:  # pragma: no cover - websockets ships with pipecat
            raise IsolatorUnavailable("websockets is not installed") from exc
        cleaned: list[bytes] = []
        try:
            async with websockets.connect(
                SOCKET_URL,
                additional_headers={"Authorization": f"api-key {session_token}"},
                open_timeout=15,
                ssl=default_ssl_context(),
            ) as socket:
                await socket.send(json.dumps(hello))
                ready = await asyncio.wait_for(socket.recv(), timeout=15)
                if isinstance(ready, bytes) or '"ready"' not in str(ready):
                    raise IsolatorUnavailable("Krisp Cloud did not accept the session")
                for frame in frames:
                    await socket.send(frame)
                    item = await asyncio.wait_for(socket.recv(), timeout=10)
                    if not isinstance(item, bytes):
                        raise IsolatorUnavailable("Krisp Cloud returned a non-audio frame")
                    cleaned.append(item)
        except IsolatorUnavailable:
            raise
        except Exception as exc:
            raise IsolatorUnavailable("Krisp Cloud voice isolation failed") from exc
        return cleaned


class KrispCloudVoiceCleaner:
    """Streams PCM to Krisp Cloud and returns cleaned PCM of the same length."""

    backend = KrispBackend.CLOUD

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "VIVA-tel",
        suppression_level: float = 100.0,
        transport: KrispCloudTransport | None = None,
    ) -> None:
        if not api_key:
            raise IsolatorUnavailable("KRISP_API_KEY is empty")
        self._api_key = api_key
        self._model = model
        self._suppression_level = suppression_level
        self._transport = transport or HttpxKrispCloudTransport(
            model=model,
            suppression_level=suppression_level,
        )
        self._token: str | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def attach_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Let the VAD thread hop back onto the loop that owns the socket."""
        self._loop = loop

    async def clean(self, frame: AudioFrame) -> AudioFrame:
        self._loop = asyncio.get_running_loop()
        cleaned = await self._isolate(frame.pcm16, frame.sample_rate)
        return frame.model_copy(update={"pcm16": cleaned, "labels": ()})

    def clean_pcm(self, pcm16: bytes, sample_rate: int) -> bytes:
        loop = self._loop
        if loop is None or not loop.is_running():
            return asyncio.run(self._isolate(pcm16, sample_rate))
        future = asyncio.run_coroutine_threadsafe(self._isolate(pcm16, sample_rate), loop)
        try:
            return future.result(timeout=5.0)
        except Exception as exc:
            raise IsolatorUnavailable("Krisp Cloud VAD tap timed out") from exc

    async def _isolate(self, pcm16: bytes, sample_rate: int) -> bytes:
        if not pcm16:
            return pcm16
        if self._token is None:
            self._token = await self._transport.session_token(self._api_key)
        hello = hello_message(
            model=self._model,
            sample_rate=sample_rate,
            suppression_level=self._suppression_level,
        )
        if sample_rate not in (8000, 16000):
            raise IsolatorUnavailable("Krisp Cloud accepts 8000 or 16000 Hz audio")
        frame_bytes = expected_frame_bytes(sample_rate)
        padded = pcm16 + (b"\x00" * ((-len(pcm16)) % frame_bytes))
        chunks = [
            padded[index : index + frame_bytes] for index in range(0, len(padded), frame_bytes)
        ]
        sequence = getattr(self._transport, "isolate_sequence", None)
        if sequence is not None:
            cleaned_chunks = await sequence(session_token=self._token, hello=hello, frames=chunks)
        else:
            cleaned_chunks = []
            for chunk in chunks:
                cleaned_chunks.append(
                    await self._transport.isolate_frame(
                        session_token=self._token,
                        hello=hello,
                        pcm16=chunk,
                    )
                )
        if len(cleaned_chunks) != len(chunks) or any(
            len(item) != frame_bytes for item in cleaned_chunks
        ):
            raise IsolatorUnavailable("Krisp Cloud returned a different frame length")
        return b"".join(cleaned_chunks)[: len(pcm16)]


def expected_frame_bytes(sample_rate: int) -> int:
    """Krisp Cloud expects 30 ms frames. Exposed for live setup and tests."""
    return sample_rate * _FRAME_MS // 1000 * 2
