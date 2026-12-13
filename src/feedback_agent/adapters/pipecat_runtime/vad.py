"""Energy VAD. Split path scores the cleaned copy and leaves STT audio alone."""

from pipecat.audio.vad.vad_analyzer import VADAnalyzer, VADParams

from feedback_agent.adapters.pipecat_runtime.cleaned_audio import CleanedFrameShare
from feedback_agent.domain.audio import rms
from feedback_agent.ports.audio import AudioIsolator


class EnergyVADAnalyzer(VADAnalyzer):
    """Confidence from PCM energy. No model download."""

    def __init__(self, *, sample_rate: int | None = None, params: VADParams | None = None) -> None:
        super().__init__(
            sample_rate=sample_rate,
            params=params
            or VADParams(confidence=0.45, start_secs=0.2, stop_secs=0.3, min_volume=0.0),
        )

    def num_frames_required(self) -> int:
        rate = self.sample_rate or 16000
        return max(rate // 100, 1)

    def voice_confidence(self, buffer: bytes) -> float:
        return _confidence(buffer)


class SplitPathVADAnalyzer(EnergyVADAnalyzer):
    """Run the energy gate on isolated audio while the pipeline forwards the original."""

    def __init__(
        self,
        isolator: AudioIsolator,
        *,
        share: CleanedFrameShare | None = None,
        params: VADParams | None = None,
    ) -> None:
        super().__init__(params=params)
        self._isolator = isolator
        self._share = share

    def voice_confidence(self, buffer: bytes) -> float:
        shared = self._share.cleaned_for(buffer) if self._share is not None else None
        cleaned = (
            shared
            if shared is not None
            else self._isolator.clean_for_vad(buffer, self.sample_rate or 16000)
        )
        return _confidence(cleaned)


def _confidence(buffer: bytes) -> float:
    level = rms(buffer) / 8000.0
    if level < 0:
        return 0.0
    if level > 1:
        return 1.0
    return level
