"""Krisp Cloud keeps one socket open and overlaps send with receive."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from feedback_agent.adapters.isolators.krisp_cloud import (
    HttpxKrispCloudTransport,
    KrispCloudVoiceCleaner,
    expected_frame_bytes,
    hello_message,
)
from feedback_agent.domain.audio import AudioFrame, make_pcm
from feedback_agent.domain.errors import IsolatorUnavailable


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class _Socket:
    def __init__(self) -> None:
        self.events: list[str] = []
        self.max_inflight = 0
        self._inflight = 0
        self._queue: asyncio.Queue[str | bytes] = asyncio.Queue()
        self.closed = False

    async def send(self, data: str | bytes) -> None:
        self.events.append("send")
        if isinstance(data, str):
            await self._queue.put('{"status":"ready"}')
            return
        self._inflight += 1
        self.max_inflight = max(self.max_inflight, self._inflight)

        async def _respond() -> None:
            await asyncio.sleep(0.02)
            self._inflight -= 1
            flipped = bytearray(data)
            flipped[0] ^= 0x1
            await self._queue.put(bytes(flipped))

        asyncio.create_task(_respond())

    async def recv(self) -> str | bytes:
        return await self._queue.get()

    async def close(self) -> None:
        self.closed = True


def _transport(
    clock: _Clock | None = None,
) -> tuple[HttpxKrispCloudTransport, list[str], list[_Socket]]:
    tokens: list[str] = []
    sockets: list[_Socket] = []

    async def fetch(api_key: str) -> str:
        assert api_key == "master-key"
        token = f"session-{len(tokens) + 1}"
        tokens.append(token)
        return token

    async def connect(session_token: str) -> _Socket:
        assert session_token in tokens
        assert "master-key" not in session_token
        socket = _Socket()
        sockets.append(socket)
        return socket

    transport = HttpxKrispCloudTransport(
        model="VIVA-tel",
        suppression_level=100,
        connect=connect,
        token_fetcher=fetch,
        clock=clock or _Clock(),
    )
    return transport, tokens, sockets


async def test_three_second_clip_uses_one_socket_and_pipelines_frames() -> None:
    transport, tokens, sockets = _transport()
    frame = expected_frame_bytes(16000)
    frames = [b"\x10" * frame for _ in range(100)]
    hello = hello_message(model="VIVA-tel", sample_rate=16000, suppression_level=100)
    started = asyncio.get_running_loop().time()
    cleaned = await transport.stream_frames(api_key="master-key", hello=hello, frames=frames)
    elapsed = asyncio.get_running_loop().time() - started
    assert len(cleaned) == 100
    assert len(tokens) == 1
    assert len(sockets) == 1
    assert sockets[0].max_inflight > 10
    assert elapsed < 0.8
    again = await transport.stream_frames(api_key="master-key", hello=hello, frames=frames[:2])
    assert len(again) == 2
    assert len(tokens) == 1
    assert len(sockets) == 1
    await transport.aclose()


async def test_open_socket_is_kept_past_the_token_ttl() -> None:
    """A live call checked against Krisp Cloud: reopening every 25 s stalled the audio."""
    clock = _Clock()
    transport, tokens, sockets = _transport(clock)
    hello = hello_message(model="VIVA-tel", sample_rate=16000, suppression_level=100)
    frame = b"\x20" * expected_frame_bytes(16000)
    await transport.stream_frames(api_key="master-key", hello=hello, frames=[frame])
    for now in (24, 25, 90, 600):
        clock.now = now
        await transport.stream_frames(api_key="master-key", hello=hello, frames=[frame])
    assert len(tokens) == 1
    assert len(sockets) == 1
    assert transport.session_age_s == 600
    other = hello_message(model="VIVA-tel", sample_rate=8000, suppression_level=100)
    await transport.stream_frames(
        api_key="master-key", hello=other, frames=[b"\x20" * expected_frame_bytes(8000)]
    )
    assert len(tokens) == 2
    assert len(sockets) == 2
    assert sockets[0].closed is True
    await transport.aclose()
    assert transport.session_age_s == 0.0


async def test_cleaner_streams_a_clip_through_one_session() -> None:
    transport, tokens, sockets = _transport()
    cleaner = KrispCloudVoiceCleaner(api_key="master-key", transport=transport)
    pcm = make_pcm(sample_rate=16000, speech=True, duration_ms=90)
    cleaned = await cleaner.clean(AudioFrame(pcm16=pcm, sample_rate=16000))
    assert len(cleaned.pcm16) == len(pcm)
    assert len(tokens) == 1
    assert len(sockets) == 1
    assert sockets[0].max_inflight > 1
    await transport.aclose()


async def test_cancelled_handshake_closes_the_unconfirmed_socket() -> None:
    socket = AsyncMock()
    waiting = asyncio.Event()

    async def wait_for_ready() -> str:
        waiting.set()
        return await asyncio.Future[str]()

    socket.recv.side_effect = wait_for_ready
    transport = HttpxKrispCloudTransport(
        model="VIVA-tel", suppression_level=100, connect=AsyncMock(return_value=socket)
    )
    opening = asyncio.create_task(
        transport.isolate_frame(session_token="test", hello={}, pcm16=b"pcm")
    )
    await asyncio.wait_for(waiting.wait(), timeout=1)
    opening.cancel()
    with pytest.raises(asyncio.CancelledError):
        await opening
    await transport.aclose()
    socket.close.assert_awaited_once()


async def test_send_failure_stops_pending_receive_before_returning() -> None:
    socket = AsyncMock()
    receiving = asyncio.Event()
    stopped = asyncio.Event()

    async def send(data: str | bytes) -> None:
        if isinstance(data, bytes):
            await asyncio.wait_for(receiving.wait(), timeout=1)
            raise OSError("connection lost")

    async def receive() -> str:
        if socket.recv.await_count == 1:
            return '{"status":"ready"}'
        receiving.set()
        try:
            return await asyncio.Future[str]()
        finally:
            stopped.set()

    socket.send.side_effect = send
    socket.recv.side_effect = receive
    transport = HttpxKrispCloudTransport(
        model="VIVA-tel", suppression_level=100, connect=AsyncMock(return_value=socket)
    )
    with pytest.raises(IsolatorUnavailable):
        await transport.isolate_frame(session_token="test", hello={}, pcm16=b"pcm")
    assert stopped.is_set()
    socket.close.assert_awaited_once()
