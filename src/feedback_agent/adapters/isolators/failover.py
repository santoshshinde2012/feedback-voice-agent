"""If Krisp cannot clean a frame, keep the call on the raw route."""

import asyncio
import logging

from feedback_agent.domain.audio import AudioFrame, IsolationResult
from feedback_agent.domain.enums import IsolationRoute, KrispBackend
from feedback_agent.domain.errors import IsolatorUnavailable
from feedback_agent.ports.audio import AudioIsolator

logger = logging.getLogger(__name__)


class FailoverIsolator:
    """Wraps a Krisp route. After the first failure, every later frame is raw."""

    def __init__(
        self,
        primary: AudioIsolator,
        fallback: AudioIsolator,
        *,
        timeout_s: float = 2.5,
    ) -> None:
        self._primary = primary
        self._fallback = fallback
        self._timeout_s = timeout_s
        self.used_fallback = False
        self.fallback_reason = ""

    @property
    def route(self) -> IsolationRoute:
        return self._primary.route

    @property
    def backend(self) -> KrispBackend:
        return KrispBackend.DETERMINISTIC if self.used_fallback else self._primary.backend

    async def isolate(self, frame: AudioFrame) -> IsolationResult:
        if self.used_fallback:
            return await self._fallback.isolate(frame)
        try:
            return await asyncio.wait_for(self._primary.isolate(frame), timeout=self._timeout_s)
        except (IsolatorUnavailable, TimeoutError, OSError) as exc:
            self.used_fallback = True
            self.fallback_reason = "timeout" if isinstance(exc, TimeoutError) else "unavailable"
            logger.warning("krisp failover error_type=%s", type(exc).__name__)
            return await self._fallback.isolate(frame)

    def clean_for_vad(self, pcm16: bytes, sample_rate: int) -> bytes:
        if self.used_fallback:
            return self._fallback.clean_for_vad(pcm16, sample_rate)
        try:
            return self._primary.clean_for_vad(pcm16, sample_rate)
        except (IsolatorUnavailable, TimeoutError, OSError) as exc:
            self.used_fallback = True
            self.fallback_reason = "timeout" if isinstance(exc, TimeoutError) else "unavailable"
            logger.warning("krisp vad failover error_type=%s", type(exc).__name__)
            return self._fallback.clean_for_vad(pcm16, sample_rate)
