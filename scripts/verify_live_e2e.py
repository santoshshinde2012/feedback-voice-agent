"""Bounded live checks for OpenAI, Krisp, and the local studio.

Missing keys print SKIPPED. Secret values are never printed.
Point this at an existing env file with ENV_FILE=/path/to/.env.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import struct
import sys
import tempfile
import time
import wave
from collections.abc import Awaitable, Sequence
from dataclasses import dataclass
from pathlib import Path

import httpx
from dotenv import load_dotenv

from feedback_agent.adapters.extractors.openai_extractor import OpenAIFeedbackExtractor
from feedback_agent.adapters.isolators.krisp_cloud import KrispCloudVoiceCleaner
from feedback_agent.adapters.openai.chat import OpenAIChatClient
from feedback_agent.adapters.storage.sqlite import SqliteFeedbackRepository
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
from feedback_agent.ports.chat import ChatMessage

_SPEECH = "The login screen freezes after fingerprint. I would give it a four."


@dataclass(frozen=True)
class StepResult:
    name: str
    status: str
    latency_s: float
    detail: str


def setting(env: dict[str, str], key: str, default: str) -> str:
    """Blank entries from ``_load_env`` are missing values, not an explicit model name."""
    return (env.get(key) or "").strip() or default


def redact(text: str, secrets: Sequence[str]) -> str:
    cleaned = text
    for secret in secrets:
        if secret:
            cleaned = cleaned.replace(secret, "[redacted]")
    return cleaned


def wav_bytes(pcm16: bytes, sample_rate: int) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm16)
    return buffer.getvalue()


def tone_pcm(sample_rate: int, seconds: float, amplitude: int = 4000) -> bytes:
    samples = int(sample_rate * seconds)
    # A short tone plus a quieter second tone so isolation has something to return.
    pcm = bytearray()
    for index in range(samples):
        sample = amplitude if (index // 40) % 2 == 0 else amplitude // 5
        pcm.extend(struct.pack("<h", sample))
    return bytes(pcm)


def exit_code(results: Sequence[StepResult]) -> int:
    return 1 if any(item.status == "FAIL" for item in results) else 0


def format_table(results: Sequence[StepResult]) -> str:
    lines = [
        "step                  status    latency   detail",
        "--------------------  --------  --------  ------",
    ]
    for item in results:
        latency = "-" if item.status == "SKIPPED" else f"{item.latency_s:.2f}s"
        lines.append(f"{item.name:<20}  {item.status:<8}  {latency:<8}  {item.detail}")
    return "\n".join(lines)


async def verify(env: dict[str, str]) -> list[StepResult]:
    secrets = [
        env.get("OPENAI_API_KEY", ""),
        env.get("KRISP_API_KEY", ""),
        env.get("KRISP_VIVA_API_KEY", ""),
    ]
    results: list[StepResult] = []
    results.append(await _guard("openai_modular", secrets, _openai_modular(env)))
    results.append(await _guard("openai_realtime", secrets, _openai_realtime(env)))
    results.append(await _guard("krisp_cloud", secrets, _krisp_cloud(env)))
    results.append(await _guard("local_api", secrets, _local_api(env)))
    return results


async def _guard(name: str, secrets: Sequence[str], call: Awaitable[str]) -> StepResult:
    started = time.perf_counter()
    try:
        detail = await call
    except Exception as exc:
        return StepResult(
            name, "FAIL", time.perf_counter() - started, redact(type(exc).__name__, secrets)
        )
    elapsed = time.perf_counter() - started
    if detail.startswith("SKIPPED"):
        return StepResult(
            name, "SKIPPED", 0.0, redact(detail.removeprefix("SKIPPED").strip(" :"), secrets)
        )
    return StepResult(name, "PASS", elapsed, redact(detail, secrets))


async def _openai_modular(env: dict[str, str]) -> str:
    key = env.get("OPENAI_API_KEY", "").strip()
    if not key:
        return "SKIPPED no OPENAI_API_KEY"
    stt_model = setting(env, "OPENAI_STT_MODEL", "gpt-4o-mini-transcribe")
    llm_model = setting(env, "OPENAI_LLM_MODEL", "gpt-4o-mini")
    voice = setting(env, "OPENAI_TTS_VOICE", "alloy")
    async with httpx.AsyncClient(timeout=40.0) as client:
        speech = await client.post(
            "https://api.openai.com/v1/audio/speech",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": "gpt-4o-mini-tts",
                "voice": voice if voice else "alloy",
                "input": _SPEECH,
                "response_format": "wav",
            },
        )
        if speech.status_code >= 400 and voice != "alloy":
            speech = await client.post(
                "https://api.openai.com/v1/audio/speech",
                headers={"Authorization": f"Bearer {key}"},
                json={
                    "model": "gpt-4o-mini-tts",
                    "voice": "alloy",
                    "input": _SPEECH,
                    "response_format": "wav",
                },
            )
        speech.raise_for_status()
        audio = speech.content
        if len(audio) < 44 or not audio.startswith(b"RIFF"):
            raise RuntimeError("tts returned no wav")
        transcript = await client.post(
            "https://api.openai.com/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {key}"},
            data={"model": stt_model},
            files={"file": ("clip.wav", audio, "audio/wav")},
        )
        transcript.raise_for_status()
        text = str(transcript.json().get("text", "")).strip()
        if not text:
            raise RuntimeError("stt returned empty text")
    chat = OpenAIChatClient(api_key=key, model=llm_model)
    reply = (await chat.complete((ChatMessage(role="user", content=text),))).strip()
    if not reply:
        raise RuntimeError("llm returned empty text")
    turns = (
        TranscriptTurn(
            turn_index=0,
            role=SpeakerRole.CALLER,
            text=text,
            route=IsolationRoute.RAW,
            pipeline_mode=VoicePipelineMode.MODULAR,
        ),
    )
    telemetry = CallTelemetry(
        leaked_background_words=0,
        false_barge_ins=0,
        clipped_words=0,
        caller_turns=1,
        agent_turns=0,
        bystander_turns=0,
        isolation_latency_ms=0,
        route=IsolationRoute.RAW,
        pipeline_mode=VoicePipelineMode.MODULAR,
        krisp_backend=KrispBackend.DETERMINISTIC,
    )
    record = await OpenAIFeedbackExtractor(chat).extract(
        session_id="live-verify",
        created_at="live-verify",
        turns=turns,
        telemetry=telemetry,
        source=SessionSource.LIVE,
    )
    with tempfile.TemporaryDirectory() as folder:
        store = SqliteFeedbackRepository(Path(folder) / "verify.db")
        await store.save(record)
        loaded = await store.get(record.session_id)
        await store.close()
    if loaded is None or not loaded.summary:
        raise RuntimeError("record was not saved")
    return f"transcript {len(text)} chars, csat {record.csat_score}"


async def _openai_realtime(env: dict[str, str]) -> str:
    key = env.get("OPENAI_API_KEY", "").strip()
    if not key:
        return "SKIPPED no OPENAI_API_KEY"
    model = setting(env, "OPENAI_REALTIME_MODEL", "gpt-realtime-2.1")
    import websockets

    url = f"wss://api.openai.com/v1/realtime?model={model}"
    async with websockets.connect(
        url,
        additional_headers={"Authorization": f"Bearer {key}"},
        open_timeout=15,
        ssl=default_ssl_context(),
    ) as socket:
        raw = await asyncio.wait_for(socket.recv(), timeout=15)
    payload = json.loads(raw if isinstance(raw, str) else raw.decode())
    event_type = str(payload.get("type", ""))
    if event_type == "error":
        raise RuntimeError("realtime session error")
    if not event_type:
        raise RuntimeError("realtime session sent no event")
    return f"event {event_type}"


async def _krisp_cloud(env: dict[str, str]) -> str:
    key = env.get("KRISP_API_KEY", "").strip()
    if not key:
        return "SKIPPED no KRISP_API_KEY"
    pcm = tone_pcm(16000, 3.0)
    cleaner = KrispCloudVoiceCleaner(
        api_key=key,
        model=setting(env, "KRISP_CLOUD_MODEL", "VIVA-tel"),
    )
    cleaned = await cleaner.clean(AudioFrame(pcm16=pcm, sample_rate=16000))
    if len(cleaned.pcm16) != len(pcm):
        raise RuntimeError("isolated audio length changed")
    if cleaned.pcm16 == pcm:
        return "same length, unchanged samples"
    return f"isolated {len(cleaned.pcm16)} bytes"


async def _local_api(env: dict[str, str]) -> str:
    port = env.get("PORT") or "7865"
    base = (env.get("VERIFY_BASE_URL") or f"http://127.0.0.1:{port}").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=3.0, trust_env=False) as client:
            health = await client.get(f"{base}/api/health")
            config = await client.get(f"{base}/api/config")
            offer = await client.post(f"{base}/api/webrtc/offer", json={"sdp": "", "type": "offer"})
    except httpx.HTTPError:
        return "SKIPPED studio is not running"
    if health.status_code != 200 or health.json().get("status") != "ok":
        raise RuntimeError("health check failed")
    body = config.text
    for secret in (env.get("OPENAI_API_KEY", ""), env.get("KRISP_API_KEY", "")):
        if secret and secret in body:
            raise RuntimeError("config response included a secret")
    if "audio_stored" not in config.json() or config.json()["audio_stored"] is not False:
        raise RuntimeError("config did not confirm audio is not stored")
    if offer.status_code not in {400, 409}:
        raise RuntimeError("webrtc offer contract was unexpected")
    offer_body = offer.text
    for secret in (env.get("OPENAI_API_KEY", ""), env.get("KRISP_API_KEY", "")):
        if secret and secret in offer_body:
            raise RuntimeError("offer response included a secret")
    return f"health ok, offer {offer.status_code}"


def _load_env(path: Path | None) -> dict[str, str]:
    if path is not None:
        load_dotenv(path, override=True)
    else:
        load_dotenv(override=False)
    keys = (
        "OPENAI_API_KEY",
        "OPENAI_STT_MODEL",
        "OPENAI_LLM_MODEL",
        "OPENAI_TTS_VOICE",
        "OPENAI_REALTIME_MODEL",
        "KRISP_API_KEY",
        "KRISP_CLOUD_MODEL",
        "KRISP_VIVA_API_KEY",
        "PORT",
        "VERIFY_BASE_URL",
    )
    return {key: os.environ.get(key, "") for key in keys}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check live providers without printing secrets.")
    parser.add_argument(
        "--env-file", default=os.environ.get("ENV_FILE", ""), help="Optional env file path."
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    env_path = Path(args.env_file) if args.env_file else None
    if env_path is not None and not env_path.is_file():
        print("step                  status    latency   detail")
        print("env file              FAIL      -         env file was not found")
        return 1
    env = _load_env(env_path)
    results = asyncio.run(verify(env))
    print(format_table(results))
    return exit_code(results)


if __name__ == "__main__":
    sys.exit(main())
