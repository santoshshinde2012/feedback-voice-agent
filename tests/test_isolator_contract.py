"""Every isolator honors the same shape contract. No network."""

import asyncio
from collections.abc import Callable

import pytest

from feedback_agent.adapters.isolators.deterministic import DeterministicVoiceCleaner
from feedback_agent.adapters.isolators.krisp_cloud import (
    KrispCloudVoiceCleaner,
    hello_message,
    token_request,
)
from feedback_agent.adapters.isolators.krisp_viva import KrispVivaVoiceCleaner
from feedback_agent.adapters.isolators.raw import RawPassThroughIsolator
from feedback_agent.adapters.isolators.registry import IsolatorRegistry
from feedback_agent.adapters.isolators.routes import MirroredIsolator, SplitPathIsolator
from feedback_agent.domain.audio import AudioFrame, frame_for_span, is_silent, make_pcm
from feedback_agent.domain.enums import IsolationRoute, KrispBackend
from feedback_agent.domain.errors import IsolatorUnavailable
from feedback_agent.ports.audio import AudioIsolator


class _FlipTransport:
    def __init__(self) -> None:
        self.api_keys: list[str] = []

    async def session_token(self, api_key: str) -> str:
        self.api_keys.append(api_key)
        return "session-token"

    async def isolate_frame(
        self,
        *,
        session_token: str,
        hello: dict[str, object],
        pcm16: bytes,
    ) -> bytes:
        assert session_token == "session-token"
        assert hello["sample_rate"] == 16000
        flipped = bytearray(pcm16)
        if flipped:
            flipped[0] ^= 0x1
        return bytes(flipped)


class _IdentityEngine:
    async def clean(self, pcm16: bytes, sample_rate: int) -> bytes:
        del sample_rate
        return pcm16

    def clean_pcm(self, pcm16: bytes, sample_rate: int) -> bytes:
        del sample_rate
        return pcm16


def _factories() -> list[Callable[[], AudioIsolator]]:
    transport = _FlipTransport()
    cloud = KrispCloudVoiceCleaner(api_key="krisp-test-key", transport=transport)
    viva = KrispVivaVoiceCleaner(model_path="", api_key="", engine=_IdentityEngine())
    demo = DeterministicVoiceCleaner()
    return [
        RawPassThroughIsolator,
        lambda: MirroredIsolator(demo),
        lambda: SplitPathIsolator(demo),
        lambda: MirroredIsolator(cloud),
        lambda: SplitPathIsolator(cloud),
        lambda: MirroredIsolator(viva),
        lambda: SplitPathIsolator(viva),
    ]


@pytest.mark.parametrize("factory", _factories())
async def test_isolator_contract(factory: Callable[[], AudioIsolator]) -> None:
    isolator = factory()
    await isolator.connect()
    frame = AudioFrame(
        pcm16=make_pcm(sample_rate=16000, speech=True), sample_rate=16000, labels=("speech",)
    )
    result = await isolator.isolate(frame)
    assert result.vad_frame.sample_rate == frame.sample_rate
    assert result.stt_frame.sample_rate == frame.sample_rate
    assert len(result.vad_frame.pcm16) == len(frame.pcm16)
    assert len(result.stt_frame.pcm16) == len(frame.pcm16)
    assert result.latency_ms >= 0
    assert frame.pcm16 == make_pcm(sample_rate=16000, speech=True)
    if isolator.route is IsolationRoute.RAW:
        assert result.vad_frame.pcm16 == frame.pcm16
        assert result.stt_frame.pcm16 == frame.pcm16
        assert result.suppressed is False
        assert result.clipped is False
    elif isolator.route is IsolationRoute.KRISP_ISOLATION:
        assert result.vad_frame.pcm16 == result.stt_frame.pcm16
    else:
        assert result.stt_frame.pcm16 == frame.pcm16
        assert result.clipped is False
    empty = AudioFrame(pcm16=b"", sample_rate=16000)
    empty_result = await isolator.isolate(empty)
    assert empty_result.vad_frame.pcm16 == b""
    assert empty_result.stt_frame.pcm16 == b""
    cleaned = await asyncio.to_thread(isolator.clean_for_vad, frame.pcm16, frame.sample_rate)
    assert len(cleaned) == len(frame.pcm16)


async def test_deterministic_routes_model_barge_in_and_clipping() -> None:
    speech = frame_for_span(sample_rate=16000, speech=True, labels=("speech",))
    background = frame_for_span(sample_rate=16000, speech=True, labels=("background",))
    short = frame_for_span(sample_rate=16000, speech=True, labels=("short", "speech"))
    cleaner = DeterministicVoiceCleaner()
    raw = RawPassThroughIsolator()
    mirrored = MirroredIsolator(cleaner)
    split = SplitPathIsolator(cleaner)

    raw_bg = await raw.isolate(background)
    assert not is_silent(raw_bg.vad_frame.pcm16)
    assert not is_silent(raw_bg.stt_frame.pcm16)

    iso_bg = await mirrored.isolate(background)
    assert iso_bg.suppressed is True
    assert is_silent(iso_bg.stt_frame.pcm16)
    assert is_silent(iso_bg.vad_frame.pcm16)

    split_bg = await split.isolate(background)
    assert split_bg.suppressed is True
    assert is_silent(split_bg.vad_frame.pcm16)
    assert split_bg.stt_frame.pcm16 == background.pcm16

    iso_short = await mirrored.isolate(short)
    assert iso_short.clipped is True
    assert is_silent(iso_short.stt_frame.pcm16)
    split_short = await split.isolate(short)
    assert split_short.clipped is False
    assert split_short.stt_frame.pcm16 == short.pcm16

    kept = await mirrored.isolate(speech)
    assert kept.clipped is False
    assert kept.stt_frame.pcm16 == speech.pcm16


async def test_live_cleaner_reports_measured_latency_and_demo_stays_modeled() -> None:
    class _Slow:
        backend = KrispBackend.CLOUD

        async def aclose(self) -> None:
            return

        async def connect(self) -> None:
            return

        async def clean(self, frame: AudioFrame) -> AudioFrame:
            await asyncio.sleep(0.03)
            return frame

        def clean_pcm(self, pcm16: bytes, sample_rate: int) -> bytes:
            del sample_rate
            return pcm16

    speech = frame_for_span(sample_rate=16000, speech=True, labels=("speech",))
    modeled = await MirroredIsolator(DeterministicVoiceCleaner()).isolate(speech)
    assert modeled.latency_ms == 18.0
    measured = await SplitPathIsolator(_Slow()).isolate(speech)
    assert measured.latency_ms >= 20
    assert measured.latency_ms < 500
    assert measured.latency_ms != 18.0


def test_registry_accepts_a_new_cleaner_without_a_use_case_change() -> None:
    registry = IsolatorRegistry()
    registry.register_cleaner(KrispBackend.DETERMINISTIC, DeterministicVoiceCleaner)
    created = registry.create(IsolationRoute.KRISP_SPLIT_PATH, KrispBackend.DETERMINISTIC)
    assert created.route is IsolationRoute.KRISP_SPLIT_PATH
    with pytest.raises(IsolatorUnavailable):
        registry.create(IsolationRoute.KRISP_ISOLATION, KrispBackend.CLOUD)


def test_cloud_token_request_does_not_put_the_key_in_the_url() -> None:
    url, headers, body = token_request("super-secret-key")
    assert "super-secret-key" not in url
    assert headers["Authorization"] == "api-key super-secret-key"
    assert body["usage_type"] == "viva"
    hello = hello_message(model="VIVA-tel", sample_rate=16000, suppression_level=100)
    assert hello["model"] == "VIVA-tel"


async def test_changed_frame_shape_becomes_isolator_unavailable() -> None:
    class _OddRate:
        backend = KrispBackend.CLOUD

        async def aclose(self) -> None:
            return

        async def connect(self) -> None:
            return

        async def clean(self, frame: AudioFrame) -> AudioFrame:
            return frame.model_copy(update={"sample_rate": 8000, "labels": ()})

        def clean_pcm(self, pcm16: bytes, sample_rate: int) -> bytes:
            del sample_rate
            return pcm16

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
    with pytest.raises(IsolatorUnavailable, match="frame shape"):
        await SplitPathIsolator(_OddRate()).isolate(frame)
    with pytest.raises(IsolatorUnavailable, match="sample count"):
        await MirroredIsolator(_OddLength()).isolate(frame)
    with pytest.raises(IsolatorUnavailable, match="sample count"):
        SplitPathIsolator(_OddLength()).clean_for_vad(frame.pcm16, frame.sample_rate)


async def test_viva_without_sdk_raises_a_clear_error() -> None:
    cleaner = KrispVivaVoiceCleaner(model_path="/tmp/does-not-matter.kef", api_key="")
    frame = AudioFrame(pcm16=make_pcm(sample_rate=16000, speech=True), sample_rate=16000)
    with pytest.raises(IsolatorUnavailable, match="VIVA"):
        await cleaner.clean(frame)
