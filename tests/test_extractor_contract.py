"""Every feedback extractor pulls the same facts from the same transcript."""

from collections.abc import Sequence

import pytest

from feedback_agent.adapters.extractors.openai_extractor import (
    FallbackFeedbackExtractor,
    OpenAIFeedbackExtractor,
)
from feedback_agent.adapters.extractors.rule_based import RuleBasedFeedbackExtractor, _csat
from feedback_agent.domain.enums import (
    IsolationRoute,
    KrispBackend,
    Sentiment,
    SessionSource,
    VoicePipelineMode,
)
from feedback_agent.domain.errors import ExtractionError
from feedback_agent.domain.models import CallTelemetry, FeedbackRecord, TranscriptTurn
from feedback_agent.ports.chat import ChatMessage
from feedback_agent.ports.extraction import FeedbackExtractor
from tests.conftest import ScriptedChat

_JSON = """
{
  "csat_score": 4,
  "sentiment": "mixed",
  "product_area": "login",
  "highlights": ["The transfer flow is smooth."],
  "pain_points": ["The login screen freezes after fingerprint."],
  "action_items": ["Reproduce the login failure and ship a fix."],
  "follow_up_permitted": true,
  "summary": "The caller rated the product 4 out of 5 because the login screen freezes."
}
"""


class _Broken:
    async def extract(self, **kwargs: object) -> FeedbackRecord:
        del kwargs
        raise ExtractionError("model unavailable")


def _extractors() -> list[FeedbackExtractor]:
    return [
        RuleBasedFeedbackExtractor(),
        OpenAIFeedbackExtractor(ScriptedChat(_JSON)),
        FallbackFeedbackExtractor(_Broken(), RuleBasedFeedbackExtractor()),
    ]


@pytest.mark.parametrize("extractor", _extractors())
async def test_extractor_contract(
    extractor: FeedbackExtractor,
    sample_turns: tuple[TranscriptTurn, ...],
    sample_telemetry: CallTelemetry,
) -> None:
    record = await extractor.extract(
        session_id="session-1",
        created_at="t1",
        turns=sample_turns,
        telemetry=sample_telemetry,
        source=SessionSource.DEMO,
    )
    assert record.csat_score == 4
    assert record.sentiment is Sentiment.MIXED
    assert record.product_area == "login"
    assert record.follow_up_permitted is True
    assert any("freeze" in item.lower() or "login" in item.lower() for item in record.pain_points)
    assert record.route_mode is sample_telemetry.route
    assert record.pipeline_mode is sample_telemetry.pipeline_mode
    assert record.transcript == sample_turns
    blob = " ".join([record.summary, *record.highlights, *record.pain_points, *record.action_items])
    assert "4821" not in blob
    assert 1 <= record.csat_score <= 5
    dumped = record.model_dump(mode="json")
    assert "pcm16" not in dumped
    assert "audio" not in dumped


def test_csat_ignores_incidental_numbers() -> None:
    assert _csat("the transfer flow is smooth.") == _csat("i have used it for three months.")
    assert _csat("i would give it a four. i have used the app for three months.") == 4
    assert _csat("three months later the login still freezes. four.") == 4
    assert _csat("five.") == 5
    assert _csat("i rate it a 5.") == 5
    assert _csat("i would give it a 4 out of 5 after three months.") == 4


def test_openai_prompt_tells_the_model_to_ignore_leaks() -> None:
    chat = ScriptedChat(_JSON)

    async def _go() -> None:
        await OpenAIFeedbackExtractor(chat).extract(
            session_id="session-1",
            created_at="t1",
            turns=(),
            telemetry=CallTelemetry(
                leaked_background_words=0,
                false_barge_ins=0,
                clipped_words=0,
                caller_turns=0,
                agent_turns=0,
                bystander_turns=0,
                isolation_latency_ms=0,
                route=IsolationRoute.RAW,
                pipeline_mode=VoicePipelineMode.MODULAR,
                krisp_backend=KrispBackend.DETERMINISTIC,
            ),
            source=SessionSource.LIVE,
        )

    import asyncio

    asyncio.run(_go())
    messages: Sequence[ChatMessage] = chat.seen[0]
    assert "leaked_background" in messages[0].content
