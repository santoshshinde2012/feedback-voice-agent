"""$0 cleaner that models Krisp side effects from frame labels.

Background speech is silenced. Short primary speech is silenced too, which
is the clipping artifact of sending cleaned audio to STT. Frames with no
labels pass through, so this cleaner is safe to construct in tests that
only check length and shape.
"""

from feedback_agent.domain.audio import AudioFrame
from feedback_agent.domain.enums import KrispBackend


class DeterministicVoiceCleaner:
    backend = KrispBackend.DETERMINISTIC

    async def connect(self) -> None:
        return

    async def aclose(self) -> None:
        return

    async def clean(self, frame: AudioFrame) -> AudioFrame:
        return frame.model_copy(
            update={"pcm16": self._apply(frame.pcm16, frame.labels), "labels": ()}
        )

    def clean_pcm(self, pcm16: bytes, sample_rate: int) -> bytes:
        del sample_rate
        return self._apply(pcm16, ())

    def _apply(self, pcm16: bytes, labels: tuple[str, ...]) -> bytes:
        if "background" in labels or "short" in labels:
            return b"\x00" * len(pcm16)
        return pcm16
