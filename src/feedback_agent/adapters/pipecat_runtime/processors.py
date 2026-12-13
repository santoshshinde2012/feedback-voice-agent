"""Route processor and transcript observer. Neither writes audio to disk."""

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


class RouteAudioProcessor(FrameProcessor):
    """Apply the isolator. Isolation replaces the frame. Split and raw keep it for STT."""

    def __init__(
        self,
        isolator: AudioIsolator,
        *,
        share: CleanedFrameShare | None = None,
        **kwargs: object,
    ) -> None:
        super().__init__(name=f"route.{isolator.route.value}", **kwargs)  # type: ignore[arg-type]
        self._isolator = isolator
        self._share = share
        self.frames_in = 0
        self.frames_suppressed = 0
        self.latency_ms_total = 0.0

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM and isinstance(frame, InputAudioRawFrame):
            self.frames_in += 1
            source = bytes(frame.audio)
            domain_frame = AudioFrame(
                pcm16=source,
                sample_rate=frame.sample_rate or 16000,
                channels=frame.num_channels or 1,
            )
            result = await self._isolator.isolate(domain_frame)
            self.latency_ms_total += result.latency_ms
            if result.suppressed:
                self.frames_suppressed += 1
            if self._share is not None:
                self._share.publish(source, result.vad_frame.pcm16)
            if self._isolator.route is IsolationRoute.KRISP_ISOLATION:
                frame.audio = result.stt_frame.pcm16
        await self.push_frame(frame, direction)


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
