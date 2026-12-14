"""SmallWebRTC offer/answer handling. The browser never sees provider keys."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any, cast

from pipecat.transports.smallwebrtc.connection import IceServer, SmallWebRTCConnection
from pipecat.transports.smallwebrtc.request_handler import (
    IceCandidate,
    SmallWebRTCPatchRequest,
    SmallWebRTCRequest,
    SmallWebRTCRequestHandler,
)

from feedback_agent.domain.errors import OfferRejected
from feedback_agent.ports.signaling import StartCall

logger = logging.getLogger(__name__)
# Give a disconnected call time to save its report before cancelling stalled workers.
_DRAIN_SECONDS = 5.0


class WebRTCSignaling:
    def __init__(
        self, *, ice_server_urls: tuple[str, ...] = ("stun:stun.l.google.com:19302",)
    ) -> None:
        self._handler = SmallWebRTCRequestHandler(
            ice_servers=[IceServer(urls=url) for url in ice_server_urls]
        )
        self._tasks: set[asyncio.Task[None]] = set()
        self._closing = False

    async def offer(self, payload: dict[str, Any], start: StartCall) -> dict[str, Any]:
        if self._closing:
            raise OfferRejected("WebRTC signaling is shutting down.")
        request = SmallWebRTCRequest.from_dict(dict(payload))
        created: SmallWebRTCConnection | None = None

        async def capture(connection: SmallWebRTCConnection) -> None:
            nonlocal created
            created = connection

        # Pipecat invokes the callback before confirming the answer, including when
        # a stale peer ID caused it to create a replacement instead of renegotiating.
        try:
            answer = await self._handler.handle_web_request(request, capture)
            if self._closing:
                raise OfferRejected("WebRTC signaling is shutting down.")
            if not isinstance(answer, dict):
                raise RuntimeError("WebRTC signaling produced no SDP answer")
            if created is not None and request.pc_id:
                raise OfferRejected("The peer connection has ended.")
        except BaseException:
            if created is not None:
                await _disconnect(created)
            raise

        if created is not None:
            task = asyncio.create_task(_run_media(created, start, request.request_data))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        return answer

    async def patch(self, payload: dict[str, Any]) -> None:
        raw_candidates = payload.get("candidates") or []
        candidates = [_candidate(item) for item in raw_candidates if isinstance(item, dict)]
        request = SmallWebRTCPatchRequest(pc_id=str(payload["pc_id"]), candidates=candidates)
        await self._handler.handle_patch_request(request)

    async def close(self) -> None:
        self._closing = True
        tasks = tuple(self._tasks)
        closer = cast(Callable[[], Awaitable[None]], self._handler.close)
        try:
            # Peer disconnect drives normal pipeline teardown and report extraction.
            await closer()
            if tasks:
                await asyncio.wait(tasks, timeout=_DRAIN_SECONDS)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


async def _run_media(connection: SmallWebRTCConnection, start: StartCall, data: object) -> None:
    try:
        await start(connection, data)
    except Exception as exc:
        # Background task exceptions must be observed without logging transcript or SDP data.
        logger.error("media task failed error_type=%s", type(exc).__name__)
    finally:
        # Setup failures can happen before Pipecat has attached its transport cleanup.
        await _disconnect(connection)


async def _disconnect(connection: SmallWebRTCConnection) -> None:
    try:
        if connection.pc.connectionState != "closed":
            disconnect = cast(Callable[[], Awaitable[None]], connection.disconnect)
            await disconnect()
    except Exception as exc:
        logger.warning("peer close failed error_type=%s", type(exc).__name__)


def _candidate(raw: dict[str, Any]) -> IceCandidate:
    index = raw.get("sdp_mline_index", raw.get("sdpMLineIndex", 0))
    return IceCandidate(
        candidate=str(raw.get("candidate", "")),
        sdp_mid=str(raw.get("sdp_mid", raw.get("sdpMid", ""))),
        sdp_mline_index=int(index),
    )
