"""Real end-to-end checks against live Krisp Cloud and OpenAI.

These tests are deselected by default. Run them with ``make test-e2e``.
They read keys from the local .env file (or ENV_FILE), start the real studio on a
free loopback port with a temporary SQLite file, and place a real WebRTC call.
No secret value is printed, logged, or put in an assertion message.
"""

from __future__ import annotations

import asyncio
import contextlib
import fractions
import io
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
import wave
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import av
import httpx
import numpy as np
import pytest
import websockets
from aiortc import MediaStreamTrack, RTCPeerConnection, RTCSessionDescription
from dotenv import dotenv_values
from numpy.typing import NDArray
from pipecat.services.openai.realtime.events import SessionUpdateEvent

from feedback_agent.adapters.extractors.openai_extractor import OpenAIFeedbackExtractor
from feedback_agent.adapters.isolators.krisp_cloud import KrispCloudVoiceCleaner
from feedback_agent.adapters.openai.chat import OpenAIChatClient
from feedback_agent.adapters.pipecat_runtime.assembly import _realtime_session
from feedback_agent.adapters.pipelines.openai_strategy import OpenAIVoicePipeline
from feedback_agent.adapters.storage.sqlite import has_audio_key
from feedback_agent.adapters.tls import default_ssl_context
from feedback_agent.domain.audio import AudioFrame
from feedback_agent.domain.enums import (
    IsolationRoute,
    KrispBackend,
    SessionSource,
    SpeakerRole,
    VoicePipelineMode,
)
from feedback_agent.domain.models import CallTelemetry, TranscriptTurn

REPO = Path(__file__).resolve().parents[1]
RUN = os.environ.get("RUN_REAL_E2E") == "1"

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not RUN, reason="set RUN_REAL_E2E=1 (make test-e2e) to call live providers"),
]

RATE = 16_000
WEBRTC_RATE = 48_000
CALLER_LINE = (
    "Hi. The transfer flow is smooth, but the login screen freezes after the fingerprint step. "
    "I would give it a four out of five. Yes, you can follow up with me by email."
)
BYSTANDER_LINE = "Order forty eight twenty one is ready at the counter. Pass me the salt, please."
REQUIRED_KEYS = ("OPENAI_API_KEY", "KRISP_API_KEY")


# ---------------------------------------------------------------- settings


@dataclass(frozen=True)
class Live:
    """Settings for the run. The repr never shows a value, so a failing test cannot leak one."""

    env: dict[str, str] = field(repr=False)

    def __repr__(self) -> str:
        return "Live(<env redacted>)"

    def get(self, key: str, default: str = "") -> str:
        return (self.env.get(key) or "").strip() or default

    @property
    def openai_key(self) -> str:
        return self.get("OPENAI_API_KEY")

    @property
    def krisp_key(self) -> str:
        return self.get("KRISP_API_KEY")

    @property
    def stt_model(self) -> str:
        return self.get("OPENAI_STT_MODEL", "gpt-4o-mini-transcribe")

    @property
    def llm_model(self) -> str:
        return self.get("OPENAI_LLM_MODEL", "gpt-4o-mini")

    @property
    def realtime_model(self) -> str:
        return self.get("OPENAI_REALTIME_MODEL", "gpt-realtime-2.1")

    @property
    def secrets(self) -> tuple[str, ...]:
        names = ("OPENAI_API_KEY", "KRISP_API_KEY", "KRISP_VIVA_API_KEY")
        return tuple(value for value in (self.get(name) for name in names) if len(value) >= 8)


def _load_env() -> dict[str, str]:
    """The .env file first, then the real environment, which wins."""
    path = Path(os.environ.get("ENV_FILE") or REPO / ".env")
    merged: dict[str, str] = {}
    if path.is_file():
        merged.update({key: value for key, value in dotenv_values(path).items() if value})
    merged.update({key: value for key, value in os.environ.items() if value})
    return merged


def assert_no_secret(text: str, live: Live) -> None:
    """Raise without echoing the value, so a failure cannot leak it."""
    for secret in live.secrets:
        if secret in text:
            raise AssertionError("a secret value appeared in output")


@pytest.fixture(scope="session")
def live() -> Live:
    loaded = Live(_load_env())
    missing = [name for name in REQUIRED_KEYS if not loaded.get(name)]
    if missing:
        pytest.fail("make test-e2e needs " + ", ".join(missing) + " in .env or the environment")
    return loaded


# ------------------------------------------------------------------- audio


def _resample(samples: NDArray[np.float64], source: int, target: int) -> NDArray[np.float64]:
    count = int(len(samples) * target / source)
    positions = np.linspace(0, len(samples) - 1, count)
    return np.interp(positions, np.arange(len(samples)), samples)


def _to_pcm16(samples: NDArray[np.float64]) -> bytes:
    return np.clip(samples, -32768, 32767).astype("<i2").tobytes()


def _from_pcm16(pcm16: bytes) -> NDArray[np.float64]:
    return np.frombuffer(pcm16, dtype="<i2").astype(np.float64)


def _rms(samples: NDArray[np.float64]) -> float:
    return float(np.sqrt(np.mean(np.square(samples)))) if len(samples) else 0.0


def _wav(pcm16: bytes, rate: int = RATE) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm16)
    return buffer.getvalue()


def _speech(live: Live, text: str, voice: str) -> NDArray[np.float64]:
    """Real spoken audio from OpenAI speech, as 16 kHz samples."""
    with httpx.Client(timeout=90.0) as client:
        reply = client.post(
            "https://api.openai.com/v1/audio/speech",
            headers={"Authorization": f"Bearer {live.openai_key}"},
            json={
                "model": "gpt-4o-mini-tts",
                "voice": voice,
                "input": text,
                "response_format": "pcm",
            },
        )
    reply.raise_for_status()
    return _resample(_from_pcm16(reply.content), 24_000, RATE)


@dataclass(frozen=True)
class CallAudio:
    """A noisy call: room noise, then a bystander, then the caller, all over the room noise."""

    pcm16: bytes = field(repr=False)
    room_samples: int
    lead_samples: int
    speech_samples: int

    @property
    def seconds(self) -> float:
        return len(self.pcm16) / 2 / RATE


@dataclass(frozen=True)
class Voices:
    caller: NDArray[np.float64] = field(repr=False)
    bystander: NDArray[np.float64] = field(repr=False)


@pytest.fixture(scope="session")
def voices(live: Live) -> Voices:
    return Voices(
        caller=_speech(live, CALLER_LINE, "alloy"), bystander=_speech(live, BYSTANDER_LINE, "onyx")
    )


@pytest.fixture(scope="session")
def cafe_call(voices: Voices) -> CallAudio:
    """The live call: the caller talks while a bystander talks behind them in a noisy room."""
    lead = int(RATE * 1.0)
    tail = int(RATE * 0.8)
    caller = voices.caller
    bystander = voices.bystander * 0.25
    mix = np.zeros(lead + len(caller) + tail)
    mix[lead : lead + len(caller)] += caller
    start = lead + int(RATE * 1.0)
    end = min(len(mix), start + len(bystander))
    mix[start:end] += bystander[: end - start]
    mix += np.random.default_rng(11).normal(0.0, 600.0, len(mix))
    return CallAudio(
        pcm16=_to_pcm16(mix), room_samples=lead, lead_samples=lead, speech_samples=len(caller)
    )


@pytest.fixture(scope="session")
def call_audio(voices: Voices) -> CallAudio:
    caller = voices.caller
    bystander = voices.bystander * 0.35
    lead = int(RATE * 1.5) + len(bystander)
    tail = int(RATE * 0.8)
    mix = np.zeros(lead + len(caller) + tail)
    start = int(RATE * 0.5)
    mix[start : start + len(bystander)] += bystander
    mix[lead : lead + len(caller)] += caller
    mix += np.random.default_rng(7).normal(0.0, 600.0, len(mix))
    return CallAudio(
        pcm16=_to_pcm16(mix), room_samples=start, lead_samples=lead, speech_samples=len(caller)
    )


async def _isolate(live: Live, audio: CallAudio) -> tuple[bytes, float, float]:
    cleaner = KrispCloudVoiceCleaner(
        api_key=live.krisp_key, model=live.get("KRISP_CLOUD_MODEL", "VIVA-tel")
    )
    started = time.perf_counter()
    await cleaner.connect()
    connected = time.perf_counter()
    try:
        cleaned = await cleaner.clean(AudioFrame(pcm16=audio.pcm16, sample_rate=RATE))
    finally:
        await cleaner.aclose()
    finished = time.perf_counter()
    assert cleaned.sample_rate == RATE
    return cleaned.pcm16, connected - started, finished - connected


async def _transcribe(live: Live, pcm16: bytes) -> str:
    async with httpx.AsyncClient(timeout=90.0) as client:
        reply = await client.post(
            "https://api.openai.com/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {live.openai_key}"},
            data={"model": live.stt_model},
            files={"file": ("caller.wav", _wav(pcm16), "audio/wav")},
        )
    reply.raise_for_status()
    return str(reply.json().get("text", "")).strip()


def _mentions_login(text: str) -> bool:
    lowered = text.lower()
    return any(word in lowered for word in ("login", "log in", "log-in", "fingerprint"))


# -------------------------------------------------------------- the server


@dataclass(frozen=True)
class Server:
    base: str
    folder: Path
    db: Path
    log: Path


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture(scope="session")
def server(live: Live, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Server]:
    """The real studio process on a free port. Only this process is stopped afterwards."""
    folder = tmp_path_factory.mktemp("e2e-server")
    port = _free_port()
    db = folder / "feedback.db"
    log = folder / "server.log"
    env = dict(live.env)
    env.update(
        {
            "HOST": "127.0.0.1",
            "PORT": str(port),
            "SQLITE_PATH": str(db),
            "DEMO_PACE_MS": "0",
            "ISOLATION_ROUTE": IsolationRoute.KRISP_SPLIT_PATH.value,
            "PIPELINE_MODE": VoicePipelineMode.MODULAR.value,
            "KRISP_BACKEND": KrispBackend.CLOUD.value,
            "LOG_FORMAT": "json",
            "FEEDBACK_AGENT_CORS_ORIGINS": "",
            "PYTHONUNBUFFERED": "1",
        }
    )
    base = f"http://127.0.0.1:{port}"
    with log.open("wb") as sink:
        process = subprocess.Popen(
            [sys.executable, "-m", "feedback_agent"],
            cwd=REPO,
            env=env,
            stdout=sink,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 60
            while True:
                if process.poll() is not None:
                    pytest.fail("the studio process exited during startup")
                with contextlib.suppress(httpx.HTTPError):
                    if (
                        httpx.get(f"{base}/api/health", timeout=2.0, trust_env=False).status_code
                        == 200
                    ):
                        break
                if time.monotonic() > deadline:
                    pytest.fail("the studio did not answer /api/health within 60 s")
                time.sleep(0.25)
            yield Server(base=base, folder=folder, db=db, log=log)
        finally:
            process.terminate()
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)


@contextlib.asynccontextmanager
async def _http(server: Server) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url=server.base, timeout=30.0, trust_env=False) as client:
        yield client


async def _wait_for_events(
    client: httpx.AsyncClient, session_id: str, events: list[dict[str, Any]]
) -> None:
    """Read the SSE stream until the call says done or error."""
    path = f"/api/demo/sessions/{session_id}/events"
    async with client.stream("GET", path, timeout=None) as stream:
        assert stream.status_code == 200
        assert stream.headers["content-type"].startswith("text/event-stream")
        async for line in stream.aiter_lines():
            if not line.startswith("data: "):
                continue
            event = json.loads(line.removeprefix("data: "))
            events.append(event)
            if event["kind"] in {"done", "error"}:
                return


# ----------------------------------------------------------------- 1. server


async def test_real_server_health_config_and_studio(server: Server, live: Live) -> None:
    async with _http(server) as client:
        health = await client.get("/api/health")
        ready = await client.get("/api/ready")
        config = await client.get("/api/config")
        studio = await client.get("/")
        reports = await client.get("/reports")

    assert health.status_code == 200 and health.json() == {"status": "ok"}
    assert ready.status_code == 200 and ready.json() == {"status": "ready"}
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-request-id"]

    assert config.status_code == 200
    assert_no_secret(config.text, live)
    payload = config.json()
    assert payload["live_ready"] is True
    assert payload["openai_configured"] is True
    assert payload["krisp_cloud_configured"] is True
    assert payload["krisp_backend"] == "cloud"
    assert payload["default_route"] == "krisp_split_path"
    assert payload["audio_stored"] is False
    assert payload["sqlite_ready"] is True
    assert set(payload["plans"]) == {"modular", "realtime"}

    for page in (studio, reports):
        assert page.status_code == 200
        assert page.headers["content-type"].startswith("text/html")
        assert "<div id=" in page.text
        assert_no_secret(page.text, live)


# ------------------------------------------------------------ 2. Krisp Cloud


async def test_real_krisp_cloud_isolates_a_noisy_call(live: Live, call_audio: CallAudio) -> None:
    cleaned, connect_s, stream_s = await _isolate(live, call_audio)

    assert len(cleaned) == len(call_audio.pcm16)
    assert cleaned != call_audio.pcm16
    noisy = _from_pcm16(call_audio.pcm16)
    clean = _from_pcm16(cleaned)
    room = slice(0, call_audio.room_samples)
    speech = slice(call_audio.lead_samples, call_audio.lead_samples + call_audio.speech_samples)
    room_before, room_after = _rms(noisy[room]), _rms(clean[room])
    speech_before, speech_after = _rms(noisy[speech]), _rms(clean[speech])
    print(
        f"krisp connect={connect_s:.2f}s stream={stream_s:.2f}s audio={call_audio.seconds:.1f}s "
        f"room_noise_rms {room_before:.0f}->{room_after:.0f} "
        f"caller_rms {speech_before:.0f}->{speech_after:.0f}"
    )
    assert room_after < room_before * 0.3, "room noise was not removed"
    assert speech_after > speech_before * 0.3, "the caller was removed along with the noise"
    assert connect_s < 10.0


# ------------------------------------------------------- 3. OpenAI modular


async def test_real_openai_modular_pipeline_on_isolated_speech(
    live: Live, call_audio: CallAudio
) -> None:
    cleaned, _, _ = await _isolate(live, call_audio)
    started = time.perf_counter()
    text = await _transcribe(live, cleaned)
    stt_s = time.perf_counter() - started
    assert _mentions_login(text)

    chat = OpenAIChatClient(api_key=live.openai_key, model=live.llm_model)
    mode = VoicePipelineMode.MODULAR
    route = IsolationRoute.KRISP_SPLIT_PATH
    greeting = TranscriptTurn(
        turn_index=0,
        role=SpeakerRole.AGENT,
        text="How has the mobile banking app been for you?",
        route=route,
        pipeline_mode=mode,
    )
    started = time.perf_counter()
    reply = await OpenAIVoicePipeline(mode, chat).next_reply([greeting], text)
    llm_s = time.perf_counter() - started
    assert reply

    turns = (
        greeting,
        TranscriptTurn(
            turn_index=1, role=SpeakerRole.CALLER, text=text, route=route, pipeline_mode=mode
        ),
        TranscriptTurn(
            turn_index=2, role=SpeakerRole.AGENT, text=reply, route=route, pipeline_mode=mode
        ),
    )
    telemetry = CallTelemetry(
        leaked_background_words=0,
        false_barge_ins=0,
        clipped_words=0,
        caller_turns=1,
        agent_turns=2,
        bystander_turns=0,
        isolation_latency_ms=0.0,
        route=route,
        pipeline_mode=mode,
        krisp_backend=KrispBackend.CLOUD,
    )
    started = time.perf_counter()
    record = await OpenAIFeedbackExtractor(chat).extract(
        session_id="e2e-modular",
        created_at="e2e",
        turns=turns,
        telemetry=telemetry,
        source=SessionSource.LIVE,
    )
    extract_s = time.perf_counter() - started
    print(
        f"modular stt={stt_s:.2f}s llm={llm_s:.2f}s extract={extract_s:.2f}s "
        f"csat={record.csat_score}"
    )
    assert record.csat_score == 4
    assert record.follow_up_permitted is True
    assert record.summary.strip()
    assert record.pain_points
    assert _mentions_login(" ".join((*record.pain_points, record.summary)))


# ------------------------------------------------------- 4. OpenAI Realtime


async def _realtime_session_update(live: Live, route: IsolationRoute) -> dict[str, Any]:
    url = f"wss://api.openai.com/v1/realtime?model={live.realtime_model}"
    session = _realtime_session(route=route, stt_model=live.stt_model)
    async with websockets.connect(
        url,
        additional_headers={"Authorization": f"Bearer {live.openai_key}"},
        open_timeout=20,
        ssl=default_ssl_context(),
    ) as connection:
        created = json.loads(await asyncio.wait_for(connection.recv(), timeout=20))
        assert created["type"] == "session.created"
        await connection.send(
            json.dumps(SessionUpdateEvent(session=session).model_dump(exclude_none=True))
        )
        while True:
            event = json.loads(await asyncio.wait_for(connection.recv(), timeout=20))
            if event["type"] == "error":
                raise AssertionError(
                    "realtime rejected the session: " + str(event["error"].get("code"))
                )
            if event["type"] == "session.updated":
                updated: dict[str, Any] = event["session"]
                return updated


async def test_real_openai_realtime_session_uses_split_path_turns(live: Live) -> None:
    started = time.perf_counter()
    split = await _realtime_session_update(live, IsolationRoute.KRISP_SPLIT_PATH)
    raw = await _realtime_session_update(live, IsolationRoute.RAW)
    print(f"realtime two sessions={time.perf_counter() - started:.2f}s")

    split_input = split["audio"]["input"]
    raw_input = raw["audio"]["input"]
    assert split_input["transcription"]["model"] == live.stt_model
    # Split path keeps barge-in on the local Krisp-cleaned VAD, so the server VAD is off.
    assert split_input["turn_detection"] is None
    assert raw_input["turn_detection"] is not None


# --------------------------------------------- 5. full use case over WebRTC


class CallerTrack(MediaStreamTrack):
    """Plays the noisy call into WebRTC at real time, then silence."""

    kind = "audio"
    _samples_per_frame = WEBRTC_RATE // 50

    def __init__(self, pcm16: bytes, lead_seconds: float) -> None:
        super().__init__()
        upsampled = _resample(_from_pcm16(pcm16), RATE, WEBRTC_RATE)
        lead = np.zeros(int(WEBRTC_RATE * lead_seconds))
        self._samples = np.clip(np.concatenate([lead, upsampled]), -32768, 32767).astype("<i2")
        self._position = 0
        self._pts = 0
        self._started: float | None = None
        self.finished = asyncio.Event()

    async def recv(self) -> av.AudioFrame:
        if self._started is None:
            self._started = time.monotonic()
        else:
            wait = self._started + self._pts / WEBRTC_RATE - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
        size = self._samples_per_frame
        chunk = self._samples[self._position : self._position + size]
        self._position += size
        if len(chunk) < size:
            self.finished.set()
            chunk = np.concatenate([chunk, np.zeros(size - len(chunk), dtype="<i2")])
        frame = av.AudioFrame.from_ndarray(chunk.reshape(1, -1), format="s16", layout="mono")
        frame.sample_rate = WEBRTC_RATE
        frame.pts = self._pts
        frame.time_base = fractions.Fraction(1, WEBRTC_RATE)
        self._pts += size
        return frame


@dataclass
class AgentAudio:
    frames: int = 0
    voiced: int = 0


async def _drain(track: Any, heard: AgentAudio) -> None:
    with contextlib.suppress(Exception):
        while True:
            frame = await track.recv()
            heard.frames += 1
            if np.abs(frame.to_ndarray()).max(initial=0) > 500:
                heard.voiced += 1


async def _place_call(
    client: httpx.AsyncClient, audio: CallAudio, mode: VoicePipelineMode
) -> tuple[str, list[dict[str, Any]], AgentAudio, float]:
    route = IsolationRoute.KRISP_SPLIT_PATH
    opened = await client.post(
        "/api/live/sessions", json={"route": route.value, "pipeline": mode.value}
    )
    assert opened.status_code == 200
    session_id = str(opened.json()["session_id"])
    events: list[dict[str, Any]] = []
    listener = asyncio.create_task(_wait_for_events(client, session_id, events))

    peer = RTCPeerConnection()
    caller = CallerTrack(audio.pcm16, lead_seconds=4.0)
    heard = AgentAudio()
    drains: list[asyncio.Task[None]] = []

    @peer.on("track")
    def _on_track(track: Any) -> None:
        if track.kind == "audio":
            drains.append(asyncio.create_task(_drain(track, heard)))

    peer.addTrack(caller)
    started = time.perf_counter()
    try:
        await peer.setLocalDescription(await peer.createOffer())
        answer = await client.post(
            "/api/webrtc/offer",
            json={
                "sdp": peer.localDescription.sdp,
                "type": peer.localDescription.type,
                "request_data": {
                    "session_id": session_id,
                    "route": route.value,
                    "pipeline": mode.value,
                },
            },
        )
        assert answer.status_code == 200
        body = answer.json()
        assert body["session_id"] == session_id
        await peer.setRemoteDescription(RTCSessionDescription(sdp=body["sdp"], type=body["type"]))
        await asyncio.wait_for(caller.finished.wait(), timeout=audio.seconds + 60)
        # Leave time for the agent to hear the last turn and answer it.
        await asyncio.sleep(14)
    finally:
        await peer.close()
        for task in drains:
            task.cancel()
    await asyncio.wait_for(listener, timeout=120)
    return session_id, events, heard, time.perf_counter() - started


def _sqlite_has_no_audio(db: Path) -> int:
    """Every stored value is text or a number. Returns the stored row count."""
    connection = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        tables = [
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        ]
        rows = 0
        for table in tables:
            columns = [row[1] for row in connection.execute(f"PRAGMA table_info({table})")]
            for column in columns:
                assert column.lower() not in {"audio", "pcm16", "wav", "samples", "audio_bytes"}
                blobs = connection.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE typeof({column}) = 'blob'"
                ).fetchone()[0]
                assert blobs == 0, f"{table}.{column} holds binary data"
            rows += connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            if "payload" in columns:
                for (payload,) in connection.execute(f"SELECT payload FROM {table}"):
                    assert not has_audio_key(json.loads(payload))
        return rows
    finally:
        connection.close()


@pytest.mark.parametrize("mode", [VoicePipelineMode.MODULAR, VoicePipelineMode.REALTIME])
async def test_real_feedback_call_end_to_end(
    server: Server, live: Live, cafe_call: CallAudio, mode: VoicePipelineMode
) -> None:
    async with _http(server) as client:
        session_id, events, heard, call_s = await _place_call(client, cafe_call, mode)
        kinds = [event["kind"] for event in events]
        assert kinds[-1] == "done", "the live call ended without a saved report"
        assert events[-1]["payload"] == {"session_id": session_id, "source": "live"}

        record = (await client.get(f"/api/feedback/{session_id}")).json()
        saved = (await client.get(f"/api/sessions/{session_id}")).json()
        markdown = await client.get(f"/api/feedback/{session_id}/export.md")
        exported = await client.get(f"/api/feedback/{session_id}/export.json")
        csv_export = await client.get("/api/sessions/export.csv", params={"pipeline": mode.value})
        search = await client.get("/api/feedback", params={"q": "login", "pipeline": mode.value})
        stats = await client.get("/api/feedback/stats")

    caller_text = " ".join(t["text"] for t in record["transcript"] if t["role"] == "caller")
    agent_turns = [t for t in record["transcript"] if t["role"] == "agent"]
    telemetry = record["telemetry"]
    print(
        f"{mode.value} call={call_s:.1f}s agent_audio_frames={heard.voiced} "
        f"turns={len(record['transcript'])} csat={record['csat_score']} "
        f"frames_in={telemetry['frames_in']} isolation_ms={telemetry['isolation_latency_ms']:.1f}"
    )

    # The call itself: real audio both ways, Krisp Cloud on the route, no failover.
    assert heard.voiced > 0, "no agent speech reached the caller"
    assert record["source"] == "live"
    assert record["route_mode"] == "krisp_split_path"
    assert record["pipeline_mode"] == mode.value
    assert telemetry["krisp_backend"] == "cloud"
    assert telemetry["failover_to_raw"] is False
    assert telemetry["frames_in"] > 0
    assert agent_turns, "the agent never spoke"
    assert _mentions_login(caller_text)

    # The structured report.
    assert record["csat_score"] == 4
    assert record["summary"].strip()
    assert record == saved

    # Zero audio: the record and every SQLite value are text.
    assert not has_audio_key(record)
    assert _sqlite_has_no_audio(server.db) >= 1
    stored = {path.name for path in server.folder.iterdir()}
    assert stored <= {"feedback.db", "feedback.db-wal", "feedback.db-shm", "server.log"}

    # Exports, search, and stats.
    assert markdown.status_code == 200
    assert markdown.headers["content-type"].startswith("text/markdown")
    assert "attachment" in markdown.headers["content-disposition"]
    assert session_id in markdown.text
    assert exported.status_code == 200
    assert json.loads(exported.text)["session_id"] == session_id
    assert csv_export.status_code == 200
    header, *rows = csv_export.text.strip().splitlines()
    assert "session_id" in header
    assert any(session_id in row for row in rows)
    assert search.status_code == 200
    assert session_id in {item["session_id"] for item in search.json()["sessions"]}
    assert stats.status_code == 200
    assert stats.json()["total_calls"] >= 1
    for body in (markdown.text, exported.text, csv_export.text, json.dumps(record)):
        assert_no_secret(body, live)


async def test_real_demo_call_streams_over_sse_and_saves(server: Server) -> None:
    async with _http(server) as client:
        started = await client.post(
            "/api/demo/sessions",
            json={
                "route": "krisp_split_path",
                "pipeline": "modular",
                "scenario_id": "noisy_cafe",
                "pace_ms": 50,
            },
        )
        assert started.status_code == 200
        session_id = started.json()["session_id"]
        events: list[dict[str, Any]] = []
        await asyncio.wait_for(_wait_for_events(client, session_id, events), timeout=60)
        record = (await client.get(f"/api/feedback/{session_id}")).json()

    kinds = [event["kind"] for event in events]
    assert kinds[0] == "status" and kinds[-1] == "done"
    assert "turn" in kinds and "telemetry" in kinds
    assert record["source"] == "demo"
    assert record["telemetry"]["false_barge_ins"] == 0
    assert record["telemetry"]["clipped_words"] == 0


# ------------------------------------------------------ 6. guardrails


async def test_real_guardrails_reject_bad_offers_and_cross_site_calls(server: Server) -> None:
    async with _http(server) as client:
        before = (await client.get("/api/feedback/stats")).json()["total_calls"]
        empty = await client.post("/api/webrtc/offer", json={"sdp": "", "type": "offer"})
        wrong_type = await client.post("/api/webrtc/offer", json={"sdp": "v=0", "type": "answer"})
        not_json = await client.post(
            "/api/webrtc/offer", content=b"not json", headers={"content-type": "application/json"}
        )
        cross_origin = await client.post(
            "/api/demo/sessions",
            json={"route": "raw", "pipeline": "modular"},
            headers={"origin": "https://attacker.example"},
        )
        cross_site = await client.post(
            "/api/webrtc/offer",
            json={"sdp": "v=0", "type": "offer"},
            headers={"sec-fetch-site": "cross-site"},
        )
        public_host = await client.get("/api/feedback", headers={"host": "studio.example.com"})
        await asyncio.sleep(0.5)
        after = (await client.get("/api/feedback/stats")).json()["total_calls"]

    for response in (empty, wrong_type, not_json):
        assert response.status_code == 400
        assert "session_id" not in response.text
    for response in (cross_origin, cross_site, public_host):
        assert response.status_code == 403
    assert after == before


def test_real_server_log_has_no_secret(server: Server, live: Live) -> None:
    text = server.log.read_text(encoding="utf-8", errors="replace")
    assert text.strip()
    assert_no_secret(text, live)
