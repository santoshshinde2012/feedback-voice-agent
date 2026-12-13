"""Baseline route. VAD and STT both hear the original frame."""

from feedback_agent.domain.audio import AudioFrame, IsolationResult
from feedback_agent.domain.enums import IsolationRoute, KrispBackend


class RawPassThroughIsolator:
    route = IsolationRoute.RAW
    backend = KrispBackend.DETERMINISTIC

    async def connect(self) -> None:
        return

    async def aclose(self) -> None:
        return

    async def isolate(self, frame: AudioFrame) -> IsolationResult:
        return IsolationResult(
            vad_frame=frame,
            stt_frame=frame,
            suppressed=False,
            clipped=False,
            latency_ms=0.0,
        )

    def clean_for_vad(self, pcm16: bytes, sample_rate: int) -> bytes:
        del sample_rate
        return pcm16
