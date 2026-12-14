"""Security headers on every HTTP response, including static files and streams."""

from typing import Any


class SecurityHeaders:
    def __init__(self, app: Any) -> None:
        self._app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        async def send_with(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                if scope["path"].startswith("/api/"):
                    # Transcripts, events and downloads may contain personal information.
                    headers.append((b"cache-control", b"no-store"))
                elif not scope["path"].startswith("/assets/"):
                    headers.append((b"cache-control", b"no-cache"))
                headers.extend(
                    (
                        (b"x-content-type-options", b"nosniff"),
                        (b"x-frame-options", b"DENY"),
                        (b"referrer-policy", b"no-referrer"),
                    )
                )
                message = {**message, "headers": headers}
            await send(message)

        await self._app(scope, receive, send_with)
