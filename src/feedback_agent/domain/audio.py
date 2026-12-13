"""PCM value objects. Frames are never written to disk by the domain."""

import array
import math

from pydantic import BaseModel, ConfigDict, Field, model_validator

_SILENCE_CEILING = 80


class AudioFrame(BaseModel):
    """One mono PCM16 chunk.

    ``labels`` exist so the deterministic cleaner can simulate background
    speech and short answers. Live frames leave ``labels`` empty. Real
    cleaners ignore labels and only transform ``pcm16``.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pcm16: bytes
    sample_rate: int = Field(gt=0)
    channels: int = 1
    labels: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _pcm_is_mono_s16(self) -> "AudioFrame":
        if self.channels != 1:
            raise ValueError("only mono frames are supported")
        if len(self.pcm16) % 2 != 0:
            raise ValueError("pcm16 length must be a whole number of samples")
        return self


class IsolationResult(BaseModel):
    """What VAD and STT should hear after a route decision."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    vad_frame: AudioFrame
    stt_frame: AudioFrame
    suppressed: bool
    clipped: bool
    latency_ms: float = Field(ge=0)


def make_pcm(*, sample_rate: int, speech: bool, duration_ms: int = 20) -> bytes:
    """Build a flat tone or silence. Used by the demo and by contract tests."""
    samples = sample_rate * duration_ms // 1000
    amplitude = 12000 if speech else 0
    return array.array("h", [amplitude] * samples).tobytes()


def rms(pcm16: bytes) -> float:
    if len(pcm16) < 2:
        return 0.0
    values = array.array("h")
    values.frombytes(pcm16)
    if not values:
        return 0.0
    total = 0.0
    for sample in values:
        total += float(sample) * float(sample)
    return math.sqrt(total / len(values))


def is_silent(pcm16: bytes) -> bool:
    return rms(pcm16) < _SILENCE_CEILING


def frame_for_span(
    *,
    sample_rate: int,
    speech: bool,
    labels: tuple[str, ...],
    duration_ms: int = 20,
) -> AudioFrame:
    return AudioFrame(
        pcm16=make_pcm(sample_rate=sample_rate, speech=speech, duration_ms=duration_ms),
        sample_rate=sample_rate,
        labels=labels,
    )
