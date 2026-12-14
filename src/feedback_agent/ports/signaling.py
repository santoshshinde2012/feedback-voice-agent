"""WebRTC signaling port. Pipecat stays in the adapter."""

from collections.abc import Callable, Coroutine
from typing import Any, Protocol

StartCall = Callable[[object, object], Coroutine[Any, Any, None]]


class SignalingPort(Protocol):
    async def offer(self, payload: dict[str, Any], start: StartCall) -> dict[str, Any]: ...

    async def patch(self, payload: dict[str, Any]) -> None: ...

    async def close(self) -> None: ...
