"""Route processor and transcript observer. Neither writes audio to disk."""

import asyncio
import logging
import time
from collections import deque

from pipecat.frames.frames import (
    BotStoppedSpeakingFrame,
    Frame,
    InputAudioRawFrame,
    InterimTranscriptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    TranscriptionFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from feedback_agent.adapters.pipecat_runtime.cleaned_audio import CleanedFrameShare
from feedback_agent.domain.audio import AudioFrame
from feedback_agent.domain.enums import IsolationRoute
from feedback_agent.ports.audio import AudioIsolator

logger = logging.getLogger(__name__)

# Krisp Cloud works on 30 ms frames. Cleaning whole 30 ms chunks avoids padding
# silence into the middle of the stream. Other cleaners do not mind the size.
_CHUNK_MS = 30
# One request carries at most this much audio. Krisp Cloud answers in about 260 ms
# whatever the batch size, so after a slow reply the next, larger batch catches up
# instead of falling further behind real time.
_MAX_BATCH_S = 3.0
# If the cleaner falls this far behind the microphone, the held frames go out raw and
# cleaning resumes. Three times this with the cleaner still stuck, the call stays raw.
_MAX_BACKLOG_S = 4.0
_STUCK_FACTOR = 3.0
# Batches slower than this are logged, so a slow link shows up before a failover.
_SLOW_BATCH_S = 1.0


def chunk_bytes(sample_rate: int) -> int:
    return max(sample_rate * _CHUNK_MS // 1000 * 2, 2)


def _seconds(byte_count: int, sample_rate: int) -> float:
    return byte_count / 2 / max(sample_rate, 1)


class RouteAudioProcessor(FrameProcessor):
    """Apply the isolator without one network round trip per 20 ms frame.

    Raw audio passes straight through. On a Krisp route, a background worker
    cleans everything that arrived since its last request in one batch, so a
    slow link adds a fixed delay but never falls behind real time. Frames are
    released in order once their cleaned samples are back:

    * Split path publishes the cleaned copy for the VAD and forwards the
      original frame, so STT and VAD stay aligned on the same delay.
    * Isolation forwards the cleaned samples in place of the original.

    A network spike that leaves the cleaner a few seconds behind releases the
    held frames unchanged and cleaning resumes on the next audio, so one slow
    reply costs a moment of raw audio, not the rest of the call. If the cleaner
    raises, or stays stuck far behind, the rest of the call is raw.
    """

    def __init__(
        self,
        isolator: AudioIsolator,
        *,
        share: CleanedFrameShare | None = None,
        max_backlog_s: float = _MAX_BACKLOG_S,
        **kwargs: object,
    ) -> None:
        super().__init__(name=f"route.{isolator.route.value}", **kwargs)  # type: ignore[arg-type]
        self._isolator = isolator
        self._share = share
        self._max_backlog_s = max_backlog_s
        self.frames_in = 0
        self.frames_suppressed = 0
        self.latency_ms_total = 0.0
        self.batches = 0
        self.fell_back = False
        self.fallback_reason = ""
        self.catch_ups = 0
        self._catch_up = False
        self._queue: deque[InputAudioRawFrame] = deque()
        self._wake = asyncio.Event()
        self._worker: asyncio.Task[None] | None = None
        self._stopped = False
        self._carry = b""
        self._pending: deque[InputAudioRawFrame] = deque()
        self._cleaned = bytearray()

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM and isinstance(frame, InputAudioRawFrame):
            if self._stopped:
                return
            self.frames_in += 1
            if self._isolator.route is not IsolationRoute.RAW and not self.fell_back:
                backlog_s = self._backlog_s(frame.sample_rate or 16000)
                if backlog_s > self._max_backlog_s * _STUCK_FACTOR:
                    await self._fall_back("behind")
                else:
                    if backlog_s > self._max_backlog_s:
                        self._catch_up = True
                    self._ensure_worker()
                    self._queue.append(frame)
                    self._wake.set()
                    return
        await self.push_frame(frame, direction)

    async def stop_worker(self) -> None:
        """Stop cleaning. Frames still held are dropped along with the call."""
        self._stopped = True
        worker = self._worker
        try:
            if worker is not None:
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
        finally:
            self._worker = None
            self._discard_held()
            if self._share is not None:
                self._share.close()

    async def cleanup(self) -> None:
        await self.stop_worker()
        await super().cleanup()  # type: ignore[no-untyped-call]

    def _backlog_s(self, sample_rate: int) -> float:
        held = sum(len(frame.audio) for frame in self._queue)
        held += sum(len(frame.audio) for frame in self._pending)
        return _seconds(held, sample_rate)

    def _ensure_worker(self) -> None:
        if self._worker is None:
            self._worker = asyncio.create_task(self._run())

    async def _run(self) -> None:
        while not self.fell_back:
            if not self._queue:
                self._wake.clear()
                await self._wake.wait()
                continue
            if self._catch_up:
                await self._release_held_raw()
                continue
            frames = self._take_batch()
            try:
                await self._clean_batch(frames)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # A cleaner bug must not silence the caller.
                logger.warning("route worker stopped error_type=%s", type(exc).__name__)
                await self._fall_back("error")

    def _take_batch(self) -> list[InputAudioRawFrame]:
        rate = self._queue[0].sample_rate or 16000
        limit = int(_MAX_BATCH_S * rate * 2)
        frames: list[InputAudioRawFrame] = []
        size = 0
        while self._queue and (not frames or size + len(self._queue[0].audio) <= limit):
            frame = self._queue.popleft()
            frames.append(frame)
            size += len(frame.audio)
        return frames

    async def _clean_batch(self, frames: list[InputAudioRawFrame]) -> None:
        rate = frames[0].sample_rate or 16000
        self._pending.extend(frames)
        data = self._carry + b"".join(bytes(frame.audio) for frame in frames)
        size = len(data) // chunk_bytes(rate) * chunk_bytes(rate)
        ready, self._carry = data[:size], data[size:]
        if not ready:
            return
        started = time.perf_counter()
        result = await self._isolator.isolate(AudioFrame(pcm16=ready, sample_rate=rate))
        took_s = time.perf_counter() - started
        if took_s > _SLOW_BATCH_S:
            logger.info(
                "slow isolation batch audio_s=%.2f took_s=%.2f backlog_s=%.2f",
                _seconds(len(ready), rate),
                took_s,
                self._backlog_s(rate),
            )
        self.batches += 1
        self.latency_ms_total += result.latency_ms * len(frames)
        if result.suppressed:
            self.frames_suppressed += len(frames)
        if self._share is not None:
            self._share.publish(ready, result.vad_frame.pcm16)
        self._cleaned.extend(result.stt_frame.pcm16)
        while self._pending and len(self._pending[0].audio) <= len(self._cleaned):
            frame = self._pending.popleft()
            count = len(frame.audio)
            if self._isolator.route is IsolationRoute.KRISP_ISOLATION:
                frame.audio = bytes(self._cleaned[:count])
            del self._cleaned[:count]
            await self.push_frame(frame, FrameDirection.DOWNSTREAM)

    def _take_held(self) -> list[InputAudioRawFrame]:
        held = list(self._pending) + list(self._queue)
        self._discard_held()
        return held

    def _discard_held(self) -> None:
        self._pending.clear()
        self._queue.clear()
        self._carry = b""
        self._cleaned.clear()

    async def _release_held_raw(self) -> None:
        """Catch up after a slow reply: send what is held unchanged, then clean again."""
        self._catch_up = False
        held = self._take_held()
        if not held:
            return
        self.catch_ups += 1
        rate = held[0].sample_rate or 16000
        raw = b"".join(bytes(frame.audio) for frame in held)
        logger.warning("route caught up on raw audio held_s=%.2f", _seconds(len(raw), rate))
        if self._share is not None:
            # The VAD scores these windows on the original audio.
            self._share.publish(raw, raw)
        for frame in held:
            await self.push_frame(frame, FrameDirection.DOWNSTREAM)

    async def _fall_back(self, reason: str) -> None:
        if self.fell_back:
            return
        self.fell_back = True
        self.fallback_reason = reason
        logger.warning("route fell back to raw audio reason=%s", reason)
        held = self._take_held()
        self._wake.set()
        worker = self._worker
        if worker is not None and worker is not asyncio.current_task():
            worker.cancel()
        for frame in held:
            await self.push_frame(frame, FrameDirection.DOWNSTREAM)


class TranscriptObserver(BaseObserver):
    """Keep finalized text. Audio frames are ignored."""

    def __init__(self) -> None:
        super().__init__(observe_every_push=False)
        self.turns: list[tuple[str, str]] = []
        self._agent_parts: list[str] = []

    async def on_push_frame(self, data: FramePushed) -> None:
        frame = data.frame
        if isinstance(frame, InterimTranscriptionFrame):
            return
        if isinstance(frame, TranscriptionFrame):
            text = frame.text.strip()
            if text:
                self.turns.append(("caller", text))
            return
        if isinstance(frame, LLMFullResponseStartFrame):
            self._agent_parts = []
            return
        if isinstance(frame, LLMTextFrame):
            self._agent_parts.append(frame.text)
            return
        if isinstance(frame, (LLMFullResponseEndFrame, BotStoppedSpeakingFrame)):
            self._flush_agent()

    def _flush_agent(self) -> None:
        text = "".join(self._agent_parts).strip()
        self._agent_parts = []
        if text:
            self.turns.append(("agent", text))
