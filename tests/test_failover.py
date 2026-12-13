"""Krisp failures fall back to raw audio instead of ending the call."""

import asyncio

from feedback_agent.adapters.isolators.failover import FailoverIsolator
from feedback_agent.adapters.isolators.raw import RawPassThroughIsolator
from feedback_agent.adapters.isolators.routes import MirroredIsolator, SplitPathIsolator
from feedback_agent.domain.audio import AudioFrame, IsolationResult, make_pcm
from feedback_agent.domain.enums import IsolationRoute, KrispBackend
from feedback_agent.domain.errors import IsolatorUnavailable


class _Down:
    route = IsolationRoute.KRISP_SPLIT_PATH
    backend = KrispBackend.CLOUD

    async def aclose(self) -> None:
        return

    async def connect(self) -> None:
        return

    async def isolate(self, frame: AudioFrame) -> IsolationResult:
        del frame
        raise IsolatorUnavailable("upstream timed out")

    def clean_for_vad(self, pcm16: bytes, sample_rate: int) -> bytes:
        del pcm16, sample_rate
        raise IsolatorUnavailable("upstream timed out")


class _Slow:
    route = IsolationRoute.KRISP_ISOLATION
    backend = KrispBackend.CLOUD

    async def aclose(self) -> None:
        return

    async def connect(self) -> None:
        return

    async def isolate(self, frame: AudioFrame) -> IsolationResult:
        import asyncio

        del frame
        await asyncio.sleep(1)
        raise AssertionError("should have timed out")

    def clean_for_vad(self, pcm16: bytes, sample_rate: int) -> bytes:
        return pcm16


async def test_unavailable_krisp_falls_back_to_raw() -> None:
    frame = AudioFrame(pcm16=make_pcm(sample_rate=16000, speech=True), sample_rate=16000)
    isolator = FailoverIsolator(_Down(), RawPassThroughIsolator(), timeout_s=0.2)
    first = await isolator.isolate(frame)
    assert isolator.used_fallback is True
    assert isolator.fallback_reason == "unavailable"
    assert first.stt_frame.pcm16 == frame.pcm16
    second = await isolator.isolate(frame)
    assert second.vad_frame.pcm16 == frame.pcm16
    assert isolator.clean_for_vad(frame.pcm16, 16000) == frame.pcm16


async def test_slow_handshake_uses_the_connect_budget_not_the_frame_timeout() -> None:
    class _Cold:
        route = IsolationRoute.KRISP_SPLIT_PATH
        backend = KrispBackend.CLOUD

        def __init__(self) -> None:
            self.ready = False
            self.stall = False

        async def aclose(self) -> None:
            return

        async def connect(self) -> None:
            import asyncio

            await asyncio.sleep(0.2)
            self.ready = True

        async def isolate(self, frame: AudioFrame) -> IsolationResult:
            import asyncio

            assert self.ready
            if self.stall:
                await asyncio.sleep(0.2)
            return IsolationResult(
                vad_frame=frame,
                stt_frame=frame,
                suppressed=False,
                clipped=False,
                latency_ms=1.0,
            )

        def clean_for_vad(self, pcm16: bytes, sample_rate: int) -> bytes:
            del sample_rate
            return pcm16

    frame = AudioFrame(pcm16=make_pcm(sample_rate=16000, speech=True), sample_rate=16000)
    primary = _Cold()
    isolator = FailoverIsolator(
        primary,
        RawPassThroughIsolator(),
        timeout_s=0.05,
        connect_timeout_s=1.0,
    )
    warmed = await isolator.isolate(frame)
    assert isolator.used_fallback is False
    assert warmed.latency_ms == 1.0

    primary.stall = True
    stalled = await isolator.isolate(frame)
    assert isolator.used_fallback is True
    assert isolator.fallback_reason == "timeout"
    assert stalled.latency_ms == 0.0

    preconnected = _Cold()
    early = FailoverIsolator(
        preconnected,
        RawPassThroughIsolator(),
        timeout_s=0.05,
        connect_timeout_s=1.0,
    )
    await early.connect()
    assert early.used_fallback is False
    assert preconnected.ready is True
    kept = await early.isolate(frame)
    assert early.used_fallback is False
    assert kept.latency_ms == 1.0
    preconnected.stall = True
    dropped = await early.isolate(frame)
    assert early.fallback_reason == "timeout"
    assert dropped.latency_ms == 0.0


async def test_timeout_krisp_falls_back_to_raw() -> None:
    frame = AudioFrame(pcm16=make_pcm(sample_rate=16000, speech=True), sample_rate=16000)
    isolator = FailoverIsolator(_Slow(), RawPassThroughIsolator(), timeout_s=0.05)
    result = await isolator.isolate(frame)
    assert isolator.fallback_reason == "timeout"
    assert result.stt_frame.pcm16 == frame.pcm16


async def test_malformed_frame_falls_back_to_raw() -> None:
    class _OddLength:
        backend = KrispBackend.CLOUD

        async def aclose(self) -> None:
            return

        async def connect(self) -> None:
            return

        async def clean(self, frame: AudioFrame) -> AudioFrame:
            return frame.model_copy(update={"pcm16": b"", "labels": ()})

        def clean_pcm(self, pcm16: bytes, sample_rate: int) -> bytes:
            del pcm16, sample_rate
            return b""

    frame = AudioFrame(pcm16=make_pcm(sample_rate=16000, speech=True), sample_rate=16000)
    mirrored = FailoverIsolator(
        MirroredIsolator(_OddLength()),
        RawPassThroughIsolator(),
        timeout_s=0.2,
    )
    mirrored_result = await mirrored.isolate(frame)
    assert mirrored.used_fallback is True
    assert mirrored.fallback_reason == "unavailable"
    assert mirrored_result.stt_frame.pcm16 == frame.pcm16
    assert mirrored_result.vad_frame.pcm16 == frame.pcm16

    split = FailoverIsolator(SplitPathIsolator(_OddLength()), RawPassThroughIsolator())
    assert split.clean_for_vad(frame.pcm16, 16000) == frame.pcm16
    assert split.used_fallback is True
    assert split.fallback_reason == "unavailable"


async def test_value_error_from_an_isolator_falls_back_to_raw() -> None:
    class _Raises:
        route = IsolationRoute.KRISP_ISOLATION
        backend = KrispBackend.CLOUD

        async def aclose(self) -> None:
            return

        async def connect(self) -> None:
            return

        async def isolate(self, frame: AudioFrame) -> IsolationResult:
            del frame
            raise ValueError("cleaner changed the sample count")

        def clean_for_vad(self, pcm16: bytes, sample_rate: int) -> bytes:
            del sample_rate
            raise ValueError("cleaner changed the sample count")

    frame = AudioFrame(pcm16=make_pcm(sample_rate=16000, speech=True), sample_rate=16000)
    isolator = FailoverIsolator(_Raises(), RawPassThroughIsolator(), timeout_s=0.2)
    result = await isolator.isolate(frame)
    assert isolator.used_fallback is True
    assert isolator.fallback_reason == "unavailable"
    assert result.stt_frame.pcm16 == frame.pcm16

    vad = FailoverIsolator(_Raises(), RawPassThroughIsolator())
    assert vad.clean_for_vad(frame.pcm16, 16000) == frame.pcm16
    assert vad.used_fallback is True
    assert vad.fallback_reason == "unavailable"


def test_failover_type_is_an_isolator() -> None:
    isolator = FailoverIsolator(_Down(), RawPassThroughIsolator())
    assert isolator.route is IsolationRoute.KRISP_SPLIT_PATH
    assert isolator.backend is KrispBackend.CLOUD
    assert isolator.clean_for_vad(b"\x00\x00", 16000) == b"\x00\x00"
    assert isolator.used_fallback is True


async def test_a_batch_gets_its_audio_length_on_top_of_the_budget() -> None:
    """A one-second batch that takes longer than the 20 ms budget is not a failure."""

    class _Steady:
        route = IsolationRoute.KRISP_SPLIT_PATH
        backend = KrispBackend.CLOUD

        async def aclose(self) -> None:
            return

        async def connect(self) -> None:
            return

        async def isolate(self, frame: AudioFrame) -> IsolationResult:
            await asyncio.sleep(0.2)
            return IsolationResult(
                vad_frame=frame, stt_frame=frame, suppressed=False, clipped=False, latency_ms=200.0
            )

        def clean_for_vad(self, pcm16: bytes, sample_rate: int) -> bytes:
            del sample_rate
            return pcm16

    isolator = FailoverIsolator(_Steady(), RawPassThroughIsolator(), timeout_s=0.05)
    batch = AudioFrame(pcm16=b"\x01\x00" * 16000, sample_rate=16000)
    result = await isolator.isolate(batch)
    assert isolator.used_fallback is False
    assert result.latency_ms == 200.0
