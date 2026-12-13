"""Voice isolation ports.

``VoiceCleaner`` turns noisy PCM into cleaned PCM.
``AudioIsolator`` decides which of those streams VAD and STT receive.
"""

from typing import Protocol

from feedback_agent.domain.audio import AudioFrame, IsolationResult
from feedback_agent.domain.enums import IsolationRoute, KrispBackend


class VoiceCleaner(Protocol):
    """One isolation engine. Cloud and local VIVA are interchangeable here."""

    @property
    def backend(self) -> KrispBackend: ...

    async def connect(self) -> None:
        """Open sockets or models before the first frame. A no-op is valid."""
        ...

    async def clean(self, frame: AudioFrame) -> AudioFrame:
        """Return a frame with the same rate, channel count, and sample count."""
        ...

    def clean_pcm(self, pcm16: bytes, sample_rate: int) -> bytes:
        """Synchronous tap used by the VAD thread. Same sample count as ``pcm16``."""
        ...

    async def aclose(self) -> None:
        """Release sockets or models once the call ends. A no-op is valid."""
        ...


class AudioIsolator(Protocol):
    """A route: raw, mirrored isolation, or split path."""

    @property
    def route(self) -> IsolationRoute: ...

    @property
    def backend(self) -> KrispBackend: ...

    async def connect(self) -> None:
        """Warm the route before audio arrives. A no-op is valid."""
        ...

    async def isolate(self, frame: AudioFrame) -> IsolationResult:
        """Return VAD and STT frames. Must not persist ``frame``."""
        ...

    def clean_for_vad(self, pcm16: bytes, sample_rate: int) -> bytes:
        """PCM the turn detector should score. Split path cleans; raw does not."""
        ...

    async def aclose(self) -> None:
        """Close the cleaner behind the route once the call ends. A no-op is valid."""
        ...
