"""Shared fixtures. Only tests marked e2e call paid APIs, and pytest deselects them by default."""

from collections.abc import AsyncIterator, Sequence
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from feedback_agent.api.app import create_app
from feedback_agent.bootstrap.config import AppConfig
from feedback_agent.bootstrap.container import build_container
from feedback_agent.domain.enums import (
    IsolationRoute,
    KrispBackend,
    Sentiment,
    SessionSource,
    SpeakerRole,
    VoicePipelineMode,
)
from feedback_agent.domain.models import CallTelemetry, FeedbackRecord, TranscriptTurn
from feedback_agent.ports.chat import ChatMessage


@pytest.fixture
def sample_turns() -> tuple[TranscriptTurn, ...]:
    route = IsolationRoute.KRISP_SPLIT_PATH
    mode = VoicePipelineMode.MODULAR
    return (
        TranscriptTurn(
            turn_index=0,
            role=SpeakerRole.AGENT,
            text="How has the mobile banking app been for you?",
            route=route,
            pipeline_mode=mode,
        ),
        TranscriptTurn(
            turn_index=1,
            role=SpeakerRole.CALLER,
            text=(
                "The transfer flow is smooth. The login screen freezes after fingerprint. "
                "Order 4821 is ready Please follow up by email. I would give it a four."
            ),
            leaked_background=("Order 4821 is ready",),
            route=route,
            pipeline_mode=mode,
        ),
    )


@pytest.fixture
def sample_telemetry() -> CallTelemetry:
    return CallTelemetry(
        leaked_background_words=4,
        false_barge_ins=0,
        clipped_words=0,
        caller_turns=1,
        agent_turns=1,
        bystander_turns=0,
        isolation_latency_ms=18.0,
        route=IsolationRoute.KRISP_SPLIT_PATH,
        pipeline_mode=VoicePipelineMode.MODULAR,
        krisp_backend=KrispBackend.DETERMINISTIC,
    )


def record_from(
    *,
    session_id: str,
    created_at: str,
    turns: Sequence[TranscriptTurn],
    telemetry: CallTelemetry,
) -> FeedbackRecord:
    return FeedbackRecord(
        session_id=session_id,
        created_at=created_at,
        csat_score=4,
        sentiment=Sentiment.MIXED,
        product_area="login",
        highlights=("The transfer flow is smooth.",),
        pain_points=("The login screen freezes after fingerprint.",),
        action_items=("Reproduce the login failure.",),
        follow_up_permitted=True,
        summary="The caller rated the product 4 out of 5. Login freezes.",
        route_mode=telemetry.route,
        pipeline_mode=telemetry.pipeline_mode,
        telemetry=telemetry,
        transcript=tuple(turns),
        source=SessionSource.DEMO,
    )


class ScriptedChat:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.seen: list[Sequence[ChatMessage]] = []

    async def complete(self, messages: Sequence[ChatMessage]) -> str:
        self.seen.append(messages)
        return self.reply


@pytest.fixture
async def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[AsyncClient]:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("KRISP_API_KEY", raising=False)
    monkeypatch.delenv("KRISP_VIVA_API_KEY", raising=False)
    config = AppConfig(sqlite_path=tmp_path / "feedback.db", demo_pace_ms=0)
    app = create_app(build_container(config))
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        yield client
