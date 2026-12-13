"""SmallWebRTC offer/answer handling. The browser never sees provider keys."""

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any, cast

from pipecat.transports.smallwebrtc.connection import IceServer, SmallWebRTCConnection
from pipecat.transports.smallwebrtc.request_handler import (
    IceCandidate,
    SmallWebRTCPatchRequest,
    SmallWebRTCRequest,
    SmallWebRTCRequestHandler,
)

StartBot = Callable[[SmallWebRTCConnection, Any], Coroutine[Any, Any, None]]


class WebRTCSignaling:
    def __init__(self) -> None:
        self._handler = SmallWebRTCRequestHandler(
            ice_servers=[IceServer(urls="stun:stun.l.google.com:19302")]
        )
        self._tasks: set[asyncio.Task[None]] = set()

    async def offer(self, payload: dict[str, Any], start: StartBot) -> dict[str, Any]:
        request = SmallWebRTCRequest.from_dict(dict(payload))

        async def _callback(connection: SmallWebRTCConnection) -> None:
            task: asyncio.Task[None] = asyncio.create_task(start(connection, request.request_data))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

        answer = await self._handler.handle_web_request(request, _callback)
        if not isinstance(answer, dict):
            raise RuntimeError("WebRTC signaling produced no SDP answer")
        return answer

    async def patch(self, payload: dict[str, Any]) -> None:
        raw_candidates = payload.get("candidates") or []
        candidates = [_candidate(item) for item in raw_candidates if isinstance(item, dict)]
        request = SmallWebRTCPatchRequest(pc_id=str(payload["pc_id"]), candidates=candidates)
        await self._handler.handle_patch_request(request)

    async def close(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        closer = cast(Callable[[], Awaitable[None]], self._handler.close)
        await closer()


def _candidate(raw: dict[str, Any]) -> IceCandidate:
    index = raw.get("sdp_mline_index", raw.get("sdpMLineIndex", 0))
    return IceCandidate(
        candidate=str(raw.get("candidate", "")),
        sdp_mid=str(raw.get("sdp_mid", raw.get("sdpMid", ""))),
        sdp_mline_index=int(index),
    )
