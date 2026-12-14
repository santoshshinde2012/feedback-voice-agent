"""Krisp Cloud voice isolation.

The master API key is used only to mint a short-lived session token.
The websocket receives that token, never the master key, and never a file path.
One socket stays open for the call and frames are pipelined on it. The token
only authorizes the websocket handshake: an open socket keeps working past the
token TTL, so a fresh token is minted only when a socket is opened again.
Reopening mid-call would stall the audio and reset the model, so it never
happens on a timer.
"""

import asyncio
import json
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Protocol, cast

import httpx

from feedback_agent.adapters.tls import default_ssl_context
from feedback_agent.domain.audio import AudioFrame
from feedback_agent.domain.enums import KrispBackend
from feedback_agent.domain.errors import IsolatorUnavailable

TOKEN_URL = "https://api.developers.krisp.ai/v2/sdk/tokens/session"
SOCKET_URL = "wss://streaming.krisp.ai/voice-isolation"
_FRAME_MS = 30
_TOKEN_TTL_S = 30.0
_TOKEN_REFRESH_MARGIN_S = 5.0


class KrispCloudSocket(Protocol):
    async def send(self, data: str | bytes) -> None: ...

    async def recv(self) -> str | bytes: ...

    async def close(self) -> None: ...


Connect = Callable[[str], Awaitable[KrispCloudSocket]]
TokenFetcher = Callable[[str], Awaitable[str]]
Clock = Callable[[], float]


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
    """One websocket for the call. Sends and receives frames at the same time.

    Tests inject ``connect``, ``token_fetcher``, and ``clock`` instead of the network.
    """

    def __init__(
        self,
        *,
        model: str,
        suppression_level: float,
        connect: Connect | None = None,
        token_fetcher: TokenFetcher | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._model = model
        self._suppression_level = suppression_level
        self._connect = connect or _open_socket
        self._token_fetcher = token_fetcher
        self._clock = clock or time.monotonic
        self._lock = asyncio.Lock()
        self._socket: KrispCloudSocket | None = None
        self._token: str | None = None
        self._minted_at = 0.0
        self._hello: dict[str, object] | None = None

    async def session_token(self, api_key: str) -> str:
        if self._token_fetcher is not None:
            token = await self._token_fetcher(api_key)
            if not token:
                raise IsolatorUnavailable("Krisp Cloud returned no session token")
            return token
        url, headers, body = token_request(api_key)
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(url, headers=headers, json=body)
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPError as exc:
            raise IsolatorUnavailable("Krisp Cloud rejected the session token request") from exc
        except ValueError as exc:
            raise IsolatorUnavailable("Krisp Cloud returned an unreadable token reply") from exc
        data = payload.get("data") if isinstance(payload, dict) else None
        minted = data.get("session_key") if isinstance(data, dict) else None
        if not isinstance(minted, str) or not minted:
            raise IsolatorUnavailable("Krisp Cloud returned no session token")
        return minted

    async def isolate_frame(
        self,
        *,
        session_token: str,
        hello: dict[str, object],
        pcm16: bytes,
    ) -> bytes:
        """Reuse the open socket. A new token or a new hello opens a new one."""
        async with self._lock:
            if self._socket is None or self._token != session_token or self._hello != hello:
                await self._open(session_token, hello)
            cleaned = await self._pipeline([pcm16])
        return cleaned[0]

    async def isolate_sequence(
        self,
        *,
        session_token: str,
        hello: dict[str, object],
        frames: list[bytes],
    ) -> list[bytes]:
        """One websocket for a clip, with send and receive overlapped."""
        if not frames:
            return []
        async with self._lock:
            if self._socket is None or self._token != session_token or self._hello != hello:
                await self._open(session_token, hello)
            return await self._pipeline(frames)

    async def open_session(self, *, api_key: str, hello: dict[str, object]) -> None:
        """Mint a token and finish the websocket hello before any audio frame."""
        async with self._lock:
            if self._needs_session(hello):
                token = await self.session_token(api_key)
                await self._open(token, hello)

    async def stream_frames(
        self,
        *,
        api_key: str,
        hello: dict[str, object],
        frames: list[bytes],
    ) -> list[bytes]:
        """Persistent session. One token and one socket for the call; frames are pipelined."""
        if not frames:
            return []
        async with self._lock:
            if self._needs_session(hello):
                token = await self.session_token(api_key)
                await self._open(token, hello)
            return await self._pipeline(frames)

    async def aclose(self) -> None:
        async with self._lock:
            await self._drop()

    @property
    def session_age_s(self) -> float:
        """Seconds since the open socket was authorized. 0 when no socket is open."""
        return self._clock() - self._minted_at if self._socket is not None else 0.0

    def _needs_session(self, hello: dict[str, object]) -> bool:
        """Open a socket only when none is open or the audio format changed."""
        return self._socket is None or self._token is None or self._hello != hello

    @asynccontextmanager
    async def _guard_socket(self) -> AsyncIterator[None]:
        """Discard an incomplete handshake or a stream with replies still in flight."""
        try:
            yield
        except (asyncio.CancelledError, IsolatorUnavailable):
            await self._drop()
            raise
        except Exception as exc:
            await self._drop()
            raise IsolatorUnavailable("Krisp Cloud voice isolation failed") from exc

    async def _open(self, session_token: str, hello: dict[str, object]) -> None:
        await self._drop()
        async with self._guard_socket():
            socket = await self._connect(session_token)
            self._socket = socket
            self._minted_at = self._clock()
            await socket.send(json.dumps(hello))
            ready = await asyncio.wait_for(socket.recv(), timeout=15)
            if isinstance(ready, bytes) or '"ready"' not in ready:
                raise IsolatorUnavailable("Krisp Cloud did not accept the session")
            self._token = session_token
            self._hello = dict(hello)

    async def _pipeline(self, frames: list[bytes]) -> list[bytes]:
        socket = self._socket
        if socket is None:
            raise IsolatorUnavailable("Krisp Cloud voice isolation failed")

        async def send_all() -> None:
            for frame in frames:
                await socket.send(frame)

        async def recv_all() -> list[bytes]:
            cleaned: list[bytes] = []
            for _ in frames:
                item = await asyncio.wait_for(socket.recv(), timeout=10)
                if not isinstance(item, bytes):
                    raise IsolatorUnavailable("Krisp Cloud returned a non-audio frame")
                cleaned.append(item)
            return cleaned

        # A failure on either side must stop its peer before this socket is closed.
        async with self._guard_socket(), asyncio.TaskGroup() as group:
            group.create_task(send_all())
            received = group.create_task(recv_all())
        return received.result()

    async def _drop(self) -> None:
        socket = self._socket
        self._socket = None
        self._token = None
        self._hello = None
        self._minted_at = 0.0
        if socket is not None:
            await _close_quietly(socket)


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
        self._token_minted_at = 0.0
        self._loop: asyncio.AbstractEventLoop | None = None

    async def connect(self) -> None:
        """Warm the Cloud socket. The first live frame then only sends audio."""
        hello = hello_message(
            model=self._model,
            sample_rate=16000,
            suppression_level=self._suppression_level,
        )
        opener = getattr(self._transport, "open_session", None)
        if opener is None:
            return
        await opener(api_key=self._api_key, hello=hello)

    async def aclose(self) -> None:
        """Close the call's websocket. Without this a finished call keeps its socket open."""
        closer = getattr(self._transport, "aclose", None)
        if closer is not None:
            await closer()
        self._token = None
        self._token_minted_at = 0.0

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
        stream = getattr(self._transport, "stream_frames", None)
        if stream is not None:
            cleaned_chunks = await stream(api_key=self._api_key, hello=hello, frames=chunks)
        else:
            if self._token is None or _token_is_stale(self._token_minted_at):
                self._token = await self._transport.session_token(self._api_key)
                self._token_minted_at = time.monotonic()
            sequence = getattr(self._transport, "isolate_sequence", None)
            if sequence is not None:
                cleaned_chunks = await sequence(
                    session_token=self._token, hello=hello, frames=chunks
                )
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


def _token_is_stale(minted_at: float, *, now: float | None = None) -> bool:
    if minted_at <= 0:
        return True
    age = (time.monotonic() if now is None else now) - minted_at
    return age >= (_TOKEN_TTL_S - _TOKEN_REFRESH_MARGIN_S)


async def _open_socket(session_token: str) -> KrispCloudSocket:
    try:
        import websockets
    except ImportError as exc:  # pragma: no cover - websockets ships with pipecat
        raise IsolatorUnavailable("websockets is not installed") from exc
    socket = await websockets.connect(
        SOCKET_URL,
        additional_headers={"Authorization": f"api-key {session_token}"},
        open_timeout=15,
        ssl=default_ssl_context(),
    )
    return cast(KrispCloudSocket, socket)


async def _close_quietly(socket: KrispCloudSocket) -> None:
    try:
        await socket.close()
    except Exception:
        return
