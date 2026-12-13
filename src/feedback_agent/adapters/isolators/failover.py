"""If Krisp cannot clean a frame, keep the call on the raw route."""

import asyncio
import logging

from feedback_agent.domain.audio import AudioFrame, IsolationResult
from feedback_agent.domain.enums import IsolationRoute, KrispBackend
from feedback_agent.domain.errors import IsolatorUnavailable
from feedback_agent.ports.audio import AudioIsolator

logger = logging.getLogger(__name__)

# A malformed frame or reply is a cleaner failure, same as a timeout or a dropped socket.
_FAILOVER_ERRORS = (IsolatorUnavailable, TimeoutError, OSError, ValueError)


def _audio_seconds(frame: AudioFrame) -> float:
    """A batch of audio gets its own length on top of the steady-state budget."""
    return len(frame.pcm16) / 2 / max(frame.sample_rate * frame.channels, 1)


class FailoverIsolator:
    """Wraps a Krisp route. After the first failure, every later frame is raw.

    The first connect (token mint plus websocket handshake) gets its own budget.
    Once that finishes, each request uses the shorter steady-state timeout plus
    the length of the audio it carries, so a batched request is not cut short.
    """

    def __init__(
        self,
        primary: AudioIsolator,
        fallback: AudioIsolator,
        *,
        timeout_s: float = 2.5,
        connect_timeout_s: float = 10.0,
    ) -> None:
        self._primary = primary
        self._fallback = fallback
        self._timeout_s = timeout_s
        self._connect_timeout_s = connect_timeout_s
        self._connected = False
        self.used_fallback = False
        self.fallback_reason = ""

    @property
    def route(self) -> IsolationRoute:
        return self._primary.route

    @property
    def backend(self) -> KrispBackend:
        return KrispBackend.DETERMINISTIC if self.used_fallback else self._primary.backend

    async def connect(self) -> None:
        """Open Krisp before audio arrives. A slow handshake is not a frame timeout."""
        if self.used_fallback or self._connected:
            return
        try:
            await asyncio.wait_for(self._primary.connect(), timeout=self._connect_timeout_s)
        except _FAILOVER_ERRORS as exc:
            self._fail(exc)
            return
        self._connected = True

    async def isolate(self, frame: AudioFrame) -> IsolationResult:
        if self.used_fallback:
            return await self._fallback.isolate(frame)
        if not self._connected:
            await self.connect()
            if self.used_fallback:
                return await self._fallback.isolate(frame)
        try:
            budget = self._timeout_s + _audio_seconds(frame)
            return await asyncio.wait_for(self._primary.isolate(frame), timeout=budget)
        except _FAILOVER_ERRORS as exc:
            self._fail(exc)
            return await self._fallback.isolate(frame)

    async def aclose(self) -> None:
        """Close both routes. A cleaner that fails to close must not fail the call."""
        for isolator in (self._primary, self._fallback):
            try:
                await isolator.aclose()
            except Exception as exc:
                logger.warning("isolator close failed error_type=%s", type(exc).__name__)
        self._connected = False

    def _fail(self, exc: BaseException) -> None:
        self.used_fallback = True
        self.fallback_reason = "timeout" if isinstance(exc, TimeoutError) else "unavailable"
        logger.warning("krisp failover error_type=%s", type(exc).__name__)

    def clean_for_vad(self, pcm16: bytes, sample_rate: int) -> bytes:
        if self.used_fallback:
            return self._fallback.clean_for_vad(pcm16, sample_rate)
        try:
            return self._primary.clean_for_vad(pcm16, sample_rate)
        except _FAILOVER_ERRORS as exc:
            self._fail(exc)
            return self._fallback.clean_for_vad(pcm16, sample_rate)
