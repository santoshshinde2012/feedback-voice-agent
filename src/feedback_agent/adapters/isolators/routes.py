"""Route wrappers. They do not know whether the cleaner is cloud, VIVA, or demo."""

import time

from feedback_agent.adapters.isolators.energy import collapsed, same_shape
from feedback_agent.domain.audio import AudioFrame, IsolationResult
from feedback_agent.domain.enums import IsolationRoute, KrispBackend
from feedback_agent.domain.errors import IsolatorUnavailable
from feedback_agent.ports.audio import VoiceCleaner

# The $0 deterministic cleaner is effectively instant. Reports keep this
# constant and label it modeled, so demo telemetry does not flicker.
_MODELED_DEMO_LATENCY_MS = 18.0


def _require_same_shape(original: AudioFrame, cleaned: AudioFrame) -> None:
    try:
        same_shape(original, cleaned)
    except ValueError as exc:
        raise IsolatorUnavailable(str(exc)) from exc


def _latency_ms(backend: KrispBackend, started: float) -> float:
    """Live cleaners report the measured duration. The demo cleaner stays modeled."""
    if backend is KrispBackend.DETERMINISTIC:
        return _MODELED_DEMO_LATENCY_MS
    return (time.perf_counter() - started) * 1000.0


class MirroredIsolator:
    """Krisp isolation: VAD and STT both receive the cleaned frame."""

    route = IsolationRoute.KRISP_ISOLATION

    def __init__(self, cleaner: VoiceCleaner) -> None:
        self._cleaner = cleaner

    @property
    def backend(self) -> KrispBackend:
        return self._cleaner.backend

    async def isolate(self, frame: AudioFrame) -> IsolationResult:
        started = time.perf_counter()
        cleaned = await self._cleaner.clean(frame)
        latency_ms = _latency_ms(self.backend, started)
        _require_same_shape(frame, cleaned)
        short = "short" in frame.labels
        went_quiet = collapsed(frame.pcm16, cleaned.pcm16)
        clipped = short and went_quiet
        suppressed = (not short) and ("background" in frame.labels) and went_quiet
        return IsolationResult(
            vad_frame=cleaned,
            stt_frame=cleaned,
            suppressed=suppressed,
            clipped=clipped,
            latency_ms=latency_ms,
        )

    async def connect(self) -> None:
        await self._cleaner.connect()

    async def aclose(self) -> None:
        await self._cleaner.aclose()

    def clean_for_vad(self, pcm16: bytes, sample_rate: int) -> bytes:
        # The route processor already replaced the downstream audio.
        del sample_rate
        return pcm16


class SplitPathIsolator:
    """Cleaned audio for VAD. Original audio for STT. Short answers are not clipped."""

    route = IsolationRoute.KRISP_SPLIT_PATH

    def __init__(self, cleaner: VoiceCleaner) -> None:
        self._cleaner = cleaner

    @property
    def backend(self) -> KrispBackend:
        return self._cleaner.backend

    async def isolate(self, frame: AudioFrame) -> IsolationResult:
        started = time.perf_counter()
        cleaned = await self._cleaner.clean(frame)
        latency_ms = _latency_ms(self.backend, started)
        _require_same_shape(frame, cleaned)
        went_quiet = collapsed(frame.pcm16, cleaned.pcm16)
        suppressed = ("background" in frame.labels) and went_quiet
        return IsolationResult(
            vad_frame=cleaned,
            stt_frame=frame,
            suppressed=suppressed,
            clipped=False,
            latency_ms=latency_ms,
        )

    async def connect(self) -> None:
        await self._cleaner.connect()

    async def aclose(self) -> None:
        await self._cleaner.aclose()

    def clean_for_vad(self, pcm16: bytes, sample_rate: int) -> bytes:
        cleaned = self._cleaner.clean_pcm(pcm16, sample_rate)
        if len(cleaned) != len(pcm16):
            raise IsolatorUnavailable("cleaner changed the sample count")
        return cleaned
