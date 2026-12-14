"""Assemble both OpenAI pipelines offline. No test here opens a socket or calls a paid API."""

import asyncio
import random
from typing import Any, cast

import pytest
from pipecat.frames.frames import InputAudioRawFrame
from pipecat.observers.base_observer import BaseObserver
from pipecat.processors.frame_processor import FrameDirection

from feedback_agent.adapters.isolators.deterministic import DeterministicVoiceCleaner
from feedback_agent.adapters.isolators.raw import RawPassThroughIsolator
from feedback_agent.adapters.isolators.routes import MirroredIsolator, SplitPathIsolator
from feedback_agent.adapters.pipecat_runtime.assembly import build_feedback_pipeline
from feedback_agent.adapters.pipecat_runtime.cleaned_audio import CleanedFrameShare
from feedback_agent.adapters.pipecat_runtime.processors import RouteAudioProcessor, chunk_bytes
from feedback_agent.adapters.pipecat_runtime.runner import _rtvi_observer
from feedback_agent.adapters.pipecat_runtime.vad import SplitPathVADAnalyzer
from feedback_agent.domain.audio import AudioFrame, make_pcm
from feedback_agent.domain.catalog import pipeline_stages
from feedback_agent.domain.enums import IsolationRoute, KrispBackend, VoicePipelineMode
from feedback_agent.ports.audio import AudioIsolator

_KEY = "sk-test-not-used"


def _isolator(route: IsolationRoute) -> AudioIsolator:
    if route is IsolationRoute.RAW:
        return RawPassThroughIsolator()
    cleaner = DeterministicVoiceCleaner()
    if route is IsolationRoute.KRISP_ISOLATION:
        return MirroredIsolator(cleaner)
    return SplitPathIsolator(cleaner)


@pytest.mark.parametrize("mode", list(VoicePipelineMode))
@pytest.mark.parametrize("route", list(IsolationRoute))
def test_pipeline_assembles_without_a_paid_call(
    mode: VoicePipelineMode, route: IsolationRoute
) -> None:
    _pipeline, report, processor, _context, transport = build_feedback_pipeline(
        mode=mode,
        route=route,
        isolator=_isolator(route),
        api_key=_KEY,
        system_prompt="You are a product feedback interviewer.",
        stt_model="gpt-4o-mini-transcribe",
        llm_model="gpt-4o-mini",
        tts_model="gpt-realtime-2.1-mini",
        tts_voice="marin",
        realtime_model="gpt-realtime-2.1",
    )
    assert transport is None
    assert report.plan.stages == pipeline_stages(mode)
    assert processor.name == f"route.{route.value}"
    types = report.processor_types
    assert "RouteAudioProcessor" in types
    if mode is VoicePipelineMode.MODULAR:
        assert report.uses_separate_stt_llm_tts is True
        assert report.uses_realtime_llm is False
        assert "OpenAISTTService" in types
        assert "OpenAILLMService" in types
        assert "OpenAIRealtimeTTSService" in types
        assert "OpenAIRealtimeLLMService" not in types
    else:
        assert report.uses_realtime_llm is True
        assert report.uses_separate_stt_llm_tts is False
        assert "OpenAIRealtimeLLMService" in types
        assert "OpenAISTTService" not in types
        assert "OpenAIRealtimeTTSService" not in types
    if route is IsolationRoute.KRISP_SPLIT_PATH:
        assert report.vad_type == "SplitPathVADAnalyzer"
    else:
        assert report.vad_type == "SileroVADAnalyzer"
    assert _KEY not in " ".join(types)
    assert "RTVIProcessor" in types


def test_realtime_split_path_disables_server_turn_detection() -> None:
    pipeline, _report, _processor, _context, _transport = build_feedback_pipeline(
        mode=VoicePipelineMode.REALTIME,
        route=IsolationRoute.KRISP_SPLIT_PATH,
        isolator=_isolator(IsolationRoute.KRISP_SPLIT_PATH),
        api_key=_KEY,
        system_prompt="You are a product feedback interviewer.",
        stt_model="gpt-4o-mini-transcribe",
        llm_model="gpt-4o-mini",
        tts_model="gpt-realtime-2.1-mini",
        tts_voice="marin",
        realtime_model="gpt-realtime-2.1",
    )
    service = _realtime_service(pipeline)
    turn_detection = _turn_detection(service)
    assert turn_detection is False

    raw_pipeline, *_rest = build_feedback_pipeline(
        mode=VoicePipelineMode.REALTIME,
        route=IsolationRoute.RAW,
        isolator=_isolator(IsolationRoute.RAW),
        api_key=_KEY,
        system_prompt="You are a product feedback interviewer.",
        stt_model="gpt-4o-mini-transcribe",
        llm_model="gpt-4o-mini",
        tts_model="gpt-realtime-2.1-mini",
        tts_voice="marin",
        realtime_model="gpt-realtime-2.1",
    )
    assert _turn_detection(_realtime_service(raw_pipeline)) is None


class _Counting:
    """A slow cleaner that zeroes audio and counts how often it is called."""

    backend = KrispBackend.CLOUD

    def __init__(self, delay_s: float = 0.0) -> None:
        self.clean_calls = 0
        self.pcm_calls = 0
        self.sizes: list[int] = []
        self._delay_s = delay_s

    async def aclose(self) -> None:
        return

    async def connect(self) -> None:
        return

    async def clean(self, frame: AudioFrame) -> AudioFrame:
        self.clean_calls += 1
        self.sizes.append(len(frame.pcm16))
        if self._delay_s:
            await asyncio.sleep(self._delay_s)
        return frame.model_copy(update={"pcm16": b"\x00" * len(frame.pcm16), "labels": ()})

    def clean_pcm(self, pcm16: bytes, sample_rate: int) -> bytes:
        del sample_rate
        self.pcm_calls += 1
        return b"\x11" * len(pcm16)


def _capture(processor: RouteAudioProcessor) -> list[InputAudioRawFrame]:
    pushed: list[InputAudioRawFrame] = []

    async def _push(frame: object, direction: object = FrameDirection.DOWNSTREAM) -> None:
        del direction
        if isinstance(frame, InputAudioRawFrame):
            pushed.append(frame)

    processor.push_frame = _push  # type: ignore[method-assign]
    return pushed


def _mic_frames(count: int) -> list[bytes]:
    return [
        make_pcm(sample_rate=16000, speech=True, duration_ms=20)[:-2] + bytes([index, 1])
        for index in range(count)
    ]


async def _feed(processor: RouteAudioProcessor, frames: list[bytes]) -> None:
    for pcm in frames:
        await processor.process_frame(
            InputAudioRawFrame(audio=pcm, sample_rate=16000, num_channels=1),
            FrameDirection.DOWNSTREAM,
        )


async def test_split_path_reuses_the_cleaned_frame() -> None:
    cleaner = _Counting()
    isolator = SplitPathIsolator(cleaner)
    share = CleanedFrameShare()
    processor = RouteAudioProcessor(isolator, share=share)
    pushed = _capture(processor)
    frames = _mic_frames(3)
    await _feed(processor, frames)
    for _ in range(100):
        if len(pushed) == 3:
            break
        await asyncio.sleep(0.01)
    assert [bytes(frame.audio) for frame in pushed] == frames
    vad = SplitPathVADAnalyzer(isolator, share=share, cleaned_wait_s=2.0)
    vad.set_sample_rate(16000)
    window = b"".join(frames)[: vad.num_frames_required() * 2]
    assert await asyncio.to_thread(vad.cleaned_window, window) == b"\x00" * len(window)
    assert await asyncio.to_thread(vad.cleaned_window, frames[1][2:-2]) == b"\x00" * 636
    assert await asyncio.to_thread(vad.voice_confidence, window) < 0.1
    assert cleaner.pcm_calls == 0
    assert vad.late_windows == 0
    assert all(size % chunk_bytes(16000) == 0 for size in cleaner.sizes)
    await processor.stop_worker()


async def test_stop_releases_held_audio_and_rejects_late_frames() -> None:
    share = CleanedFrameShare()
    processor = RouteAudioProcessor(SplitPathIsolator(_Counting()), share=share)
    pushed = _capture(processor)
    frames = _mic_frames(3)
    share.publish(frames[0], frames[0])
    await _feed(processor, frames[:1])
    # The first 20 ms must wait for a complete 30 ms cleaner chunk.
    await asyncio.sleep(0)
    await _feed(processor, frames[1:2])
    await processor.stop_worker()
    await _feed(processor, frames[2:])
    share.publish(frames[2], frames[2])
    assert not processor._pending and not processor._queue
    assert not processor._carry and not processor._cleaned
    assert not share._original and not share._cleaned
    assert processor._worker is None
    assert not pushed
    assert share.cleaned_for(frames[0]) is None
    assert share.cleaned_for(frames[2]) is None


async def test_split_path_keeps_real_time_on_a_slow_cleaner() -> None:
    """Live Krisp Cloud answered in about 260 ms. One request per 20 ms frame fell behind."""
    cleaner = _Counting(delay_s=0.05)
    processor = RouteAudioProcessor(SplitPathIsolator(cleaner), share=CleanedFrameShare())
    pushed = _capture(processor)
    frames = _mic_frames(30)
    for pcm in frames:
        await _feed(processor, [pcm])
        await asyncio.sleep(0.005)
    for _ in range(100):
        if len(pushed) == len(frames):
            break
        await asyncio.sleep(0.01)
    # STT hears every original frame, in order, once the VAD has its cleaned copy.
    assert [bytes(frame.audio) for frame in pushed] == frames
    assert cleaner.clean_calls < len(frames) // 2
    assert processor.frames_in == 30
    assert processor.fell_back is False
    await processor.stop_worker()


async def test_late_cleaned_window_is_scored_on_the_original() -> None:
    cleaner = _Counting()
    vad = SplitPathVADAnalyzer(
        SplitPathIsolator(cleaner), share=CleanedFrameShare(), cleaned_wait_s=0.01
    )
    pcm = make_pcm(sample_rate=16000, speech=True, duration_ms=20)
    assert vad.cleaned_window(pcm) == pcm
    assert vad.late_windows == 1
    assert cleaner.pcm_calls == 0


async def test_isolation_route_forwards_cleaned_frames_in_order() -> None:
    cleaner = _Counting(delay_s=0.01)
    processor = RouteAudioProcessor(MirroredIsolator(cleaner))
    pushed = _capture(processor)
    frames = _mic_frames(6)
    await _feed(processor, frames)
    for _ in range(100):
        if len(pushed) == 6:
            break
        await asyncio.sleep(0.01)
    assert len(pushed) == 6
    assert all(bytes(frame.audio) == b"\x00" * len(frames[0]) for frame in pushed)
    await processor.stop_worker()


async def test_route_worker_failure_falls_back_to_raw_audio() -> None:
    class _Broken(_Counting):
        async def clean(self, frame: AudioFrame) -> AudioFrame:
            raise RuntimeError("cleaner bug")

    processor = RouteAudioProcessor(MirroredIsolator(_Broken()))
    pushed = _capture(processor)
    frames = _mic_frames(6)
    await _feed(processor, frames)
    for _ in range(100):
        if len(pushed) == 6:
            break
        await asyncio.sleep(0.01)
    await _feed(processor, frames[:1])
    assert [bytes(frame.audio) for frame in pushed] == [*frames, frames[0]]
    assert processor.fell_back is True
    assert processor.fallback_reason == "error"
    await processor.stop_worker()


async def test_one_slow_reply_costs_a_moment_of_raw_audio_not_the_call() -> None:
    class _SlowOnce(_Counting):
        async def clean(self, frame: AudioFrame) -> AudioFrame:
            if self.clean_calls == 0:
                await asyncio.sleep(0.3)
            return await super().clean(frame)

    processor = RouteAudioProcessor(MirroredIsolator(_SlowOnce()), max_backlog_s=0.1)
    pushed = _capture(processor)
    frames = _mic_frames(12)
    for pcm in frames:
        await _feed(processor, [pcm])
        await asyncio.sleep(0.005)
    for _ in range(100):
        if len(pushed) == len(frames):
            break
        await asyncio.sleep(0.01)
    later = _mic_frames(3)
    for pcm in later:
        await _feed(processor, [pcm])
        await asyncio.sleep(0.02)
    for _ in range(100):
        if len(pushed) == len(frames) + len(later):
            break
        await asyncio.sleep(0.01)
    silence = b"\x00" * len(frames[0])
    sent = [bytes(frame.audio) for frame in pushed]
    assert processor.fell_back is False
    assert processor.catch_ups == 1
    assert len(sent) == len(frames) + len(later)
    # Held frames went out unchanged; audio after the spike is cleaned again.
    assert sent[1 : len(frames)] == frames[1:]
    assert sent[-1] == silence
    await processor.stop_worker()


async def test_route_falls_back_when_the_cleaner_stays_behind() -> None:
    class _Stuck(_Counting):
        async def clean(self, frame: AudioFrame) -> AudioFrame:
            await asyncio.sleep(60)
            return frame

    processor = RouteAudioProcessor(SplitPathIsolator(_Stuck()), max_backlog_s=0.1)
    pushed = _capture(processor)
    frames = _mic_frames(20)
    await _feed(processor, frames)
    assert processor.fell_back is True
    assert processor.fallback_reason == "behind"
    assert [bytes(frame.audio) for frame in pushed] == frames
    await processor.stop_worker()


def test_rtvi_processor_exposes_an_observer() -> None:
    pipeline, *_rest = build_feedback_pipeline(
        mode=VoicePipelineMode.MODULAR,
        route=IsolationRoute.RAW,
        isolator=_isolator(IsolationRoute.RAW),
        api_key=_KEY,
        system_prompt="You are a product feedback interviewer.",
        stt_model="gpt-4o-mini-transcribe",
        llm_model="gpt-4o-mini",
        tts_model="gpt-realtime-2.1-mini",
        tts_voice="marin",
        realtime_model="gpt-realtime-2.1",
    )
    observer = _rtvi_observer(pipeline)
    assert isinstance(observer, BaseObserver)


def _realtime_service(pipeline: object) -> Any:
    processors = cast(Any, pipeline).processors
    for processor in processors:
        if type(processor).__name__ == "OpenAIRealtimeLLMService":
            return processor
    raise AssertionError("realtime service was not assembled")


def _turn_detection(service: Any) -> object:
    settings = service._settings
    props = settings.session_properties
    audio = props.audio
    assert audio is not None and audio.input is not None
    return audio.input.turn_detection


def test_catch_up_does_not_evict_windows_the_vad_still_needs() -> None:
    """A catch-up publishes seconds of held audio at once. The VAD must still find its windows."""
    share = CleanedFrameShare()
    # Four seconds of 16 kHz PCM16 with no repeats, so only the first window matches.
    held = random.Random(7).randbytes(4 * 16000 * 2)
    share.publish(held, held)
    window = held[:1024]
    assert share.cleaned_for(window) == window


async def test_missing_windows_cost_one_wait_not_one_per_window() -> None:
    """A run of late windows once stalled turn taking for many seconds on a live call."""
    vad = SplitPathVADAnalyzer(
        SplitPathIsolator(_Counting()), share=CleanedFrameShare(), cleaned_wait_s=0.2
    )
    loop = asyncio.get_running_loop()
    pcm = make_pcm(sample_rate=16000, speech=True, duration_ms=20)
    started = loop.time()
    for index in range(10):
        window = pcm[: len(pcm) - 2 * index]
        assert await asyncio.to_thread(vad.cleaned_window, window) == window
    assert loop.time() - started < 1.0
    assert vad.late_windows == 10
