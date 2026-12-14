"""Bound JSON requests before FastAPI buffers or validates the body."""

from fastapi import HTTPException, Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from feedback_agent.api.errors import envelope, request_id_from

# Only call options and WebRTC signaling use the HTTP request body. Audio uses WebRTC.
MAX_BODY_BYTES = 256 * 1024


class RequestBodyLimit:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in {"POST", "PATCH"}:
            await self._app(scope, receive, send)
            return
        request = Request(scope)
        declared = request.headers.get("content-length")
        if declared is not None:
            try:
                length = int(declared)
            except ValueError:
                length = -1
            if length < 0 or length > MAX_BODY_BYTES:
                status = 400 if length < 0 else 413
                response = envelope(status, "Invalid request size.", request_id_from(request))
                await response(scope, receive, send)
                return

        remaining = MAX_BODY_BYTES

        async def bounded_receive() -> Message:
            nonlocal remaining
            message = await receive()
            if message["type"] == "http.request":
                remaining -= len(message.get("body", b""))
                if remaining < 0:
                    raise HTTPException(413, "Request body too large.")
            return message

        await self._app(scope, bounded_receive, send)
