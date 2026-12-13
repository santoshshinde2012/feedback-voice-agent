"""Turn detection for live calls.

Pipecat's bundled Silero model scores speech, so nothing is downloaded. Split
path scores the Krisp-cleaned copy of each window while the pipeline forwards
the original audio to STT.
"""

import numpy as np
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams

from feedback_agent.adapters.pipecat_runtime.cleaned_audio import CleanedFrameShare
from feedback_agent.ports.audio import AudioIsolator


def speech_vad(params: VADParams | None = None) -> SileroVADAnalyzer:
    """The VAD for the raw and isolation routes. They hear the audio STT hears."""
    return SileroVADAnalyzer(params=params)


class SplitPathVADAnalyzer(SileroVADAnalyzer):
    """Score isolated audio while the pipeline forwards the original.

    With a share, the route processor has already cleaned the window before
    releasing it downstream, so the lookup normally finds it at once. The VAD
    waits up to ``cleaned_wait_s`` as a safety margin. A window that is still
    missing is scored on the original audio and counted in ``late_windows``, so a
    slow link never stalls turn taking.
    """

    def __init__(
        self,
        isolator: AudioIsolator,
        *,
        share: CleanedFrameShare | None = None,
        params: VADParams | None = None,
        cleaned_wait_s: float = 1.5,
    ) -> None:
        super().__init__(params=params)
        self._isolator = isolator
        self._share = share
        self._cleaned_wait_s = cleaned_wait_s
        self.late_windows = 0

    def cleaned_window(self, buffer: bytes) -> bytes:
        if self._share is None:
            return self._isolator.clean_for_vad(buffer, self.sample_rate or 16000)
        cleaned = self._share.cleaned_for(buffer, timeout_s=self._cleaned_wait_s)
        if cleaned is None:
            self.late_windows += 1
            return buffer
        return cleaned

    def voice_confidence(self, buffer: bytes) -> float:
        # Silero returns a one-element array.
        return float(np.asarray(super().voice_confidence(self.cleaned_window(buffer))).item())
