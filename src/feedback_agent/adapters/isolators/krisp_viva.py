"""Local Krisp VIVA voice isolation.

Importing this module does not import ``krisp_audio``. A missing SDK raises
``IsolatorUnavailable`` only when a frame is cleaned with the real engine.
"""

import asyncio
import contextlib
from typing import Protocol

from feedback_agent.domain.audio import AudioFrame
from feedback_agent.domain.enums import KrispBackend
from feedback_agent.domain.errors import IsolatorUnavailable


class VivaEngine(Protocol):
    async def clean(self, pcm16: bytes, sample_rate: int) -> bytes: ...

    def clean_pcm(self, pcm16: bytes, sample_rate: int) -> bytes: ...


class PipecatVivaEngine:
    """Adapts Pipecat's ``KrispVivaFilter``. The SDK import is lazy."""

    def __init__(self, *, model_path: str, api_key: str) -> None:
        self._model_path = model_path
        self._api_key = api_key
        self._filter: object | None = None
        self._sample_rate: int | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    async def clean(self, pcm16: bytes, sample_rate: int) -> bytes:
        self._loop = asyncio.get_running_loop()
        filt = await self._filter_for(sample_rate)
        try:
            cleaned = await filt.filter(pcm16)  # type: ignore[attr-defined]
        except Exception as exc:
            raise IsolatorUnavailable("Krisp VIVA failed to filter a frame") from exc
        if not isinstance(cleaned, bytes):
            raise IsolatorUnavailable("Krisp VIVA returned a non-audio frame")
        return cleaned

    def clean_pcm(self, pcm16: bytes, sample_rate: int) -> bytes:
        loop = self._loop
        if loop is None or not loop.is_running():
            return asyncio.run(self.clean(pcm16, sample_rate))
        future = asyncio.run_coroutine_threadsafe(self.clean(pcm16, sample_rate), loop)
        try:
            return future.result(timeout=5.0)
        except IsolatorUnavailable:
            raise
        except Exception as exc:
            raise IsolatorUnavailable("Krisp VIVA VAD tap failed") from exc

    async def aclose(self) -> None:
        """Stop the SDK filter so its model and session are released after the call."""
        filt = self._filter
        self._filter = None
        self._sample_rate = None
        if filt is not None:
            with contextlib.suppress(Exception):
                await filt.stop()  # type: ignore[attr-defined]

    async def _filter_for(self, sample_rate: int) -> object:
        if self._filter is not None and self._sample_rate == sample_rate:
            return self._filter
        if not self._model_path:
            raise IsolatorUnavailable("KRISP_VIVA_FILTER_MODEL_PATH is empty")
        try:
            from pipecat.audio.filters.krisp_viva_filter import KrispVivaFilter
        except ImportError as exc:
            raise IsolatorUnavailable(
                "Krisp VIVA SDK is not installed. Use Krisp Cloud, or the $0 demo."
            ) from exc
        filt = KrispVivaFilter(model_path=self._model_path, api_key=self._api_key)
        try:
            await filt.start(sample_rate)
        except Exception as exc:
            raise IsolatorUnavailable("Krisp VIVA could not start. Check the model path.") from exc
        self._filter = filt
        self._sample_rate = sample_rate
        return filt


class KrispVivaVoiceCleaner:
    backend = KrispBackend.VIVA

    def __init__(
        self,
        *,
        model_path: str,
        api_key: str,
        engine: VivaEngine | None = None,
    ) -> None:
        self._engine = (
            engine
            if engine is not None
            else PipecatVivaEngine(
                model_path=model_path,
                api_key=api_key,
            )
        )

    async def connect(self) -> None:
        return

    async def aclose(self) -> None:
        closer = getattr(self._engine, "aclose", None)
        if closer is not None:
            await closer()

    async def clean(self, frame: AudioFrame) -> AudioFrame:
        cleaned = await self._engine.clean(frame.pcm16, frame.sample_rate)
        if len(cleaned) != len(frame.pcm16):
            raise IsolatorUnavailable("Krisp VIVA returned a different frame length")
        return frame.model_copy(update={"pcm16": cleaned, "labels": ()})

    def clean_pcm(self, pcm16: bytes, sample_rate: int) -> bytes:
        cleaned = self._engine.clean_pcm(pcm16, sample_rate)
        if len(cleaned) != len(pcm16):
            raise IsolatorUnavailable("Krisp VIVA returned a different frame length")
        return cleaned
