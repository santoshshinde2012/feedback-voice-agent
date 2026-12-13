"""Shared PCM checks for isolator adapters."""

from feedback_agent.domain.audio import AudioFrame, rms

_COLLAPSE_IN = 500.0
_COLLAPSE_OUT = 80.0


def collapsed(before: bytes, after: bytes) -> bool:
    return rms(before) > _COLLAPSE_IN and rms(after) < _COLLAPSE_OUT


def same_shape(original: AudioFrame, cleaned: AudioFrame) -> None:
    if cleaned.sample_rate != original.sample_rate or cleaned.channels != original.channels:
        raise ValueError("cleaner changed the frame shape")
    if len(cleaned.pcm16) != len(original.pcm16):
        raise ValueError("cleaner changed the sample count")
