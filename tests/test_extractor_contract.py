"""Every feedback extractor pulls the same facts from the same transcript."""

import json
from collections.abc import Sequence
from unittest.mock import AsyncMock

import httpx
import pytest

from feedback_agent.adapters.extractors.openai_extractor import (
    FallbackFeedbackExtractor,
    OpenAIFeedbackExtractor,
)
from feedback_agent.adapters.extractors.rule_based import RuleBasedFeedbackExtractor, _csat
from feedback_agent.adapters.openai.chat import OpenAIChatClient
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


@pytest.mark.parametrize(
    ("text", "permitted"),
    [
        ("Do not email me.", False),
        ("Email login is broken.", False),
        ("No follow up, thanks.", False),
        ("Please follow up. Actually, don't contact me.", False),
        ("Yes, you can follow up with me by email.", True),
        ("Please email me.", True),
    ],
)
async def test_rule_extractor_requires_explicit_permission(
    text: str,
    permitted: bool,
    sample_turns: tuple[TranscriptTurn, ...],
    sample_telemetry: CallTelemetry,
) -> None:
    agent, caller = sample_turns
    record = await RuleBasedFeedbackExtractor().extract(
        session_id="permission",
        created_at="now",
        turns=(agent, caller.model_copy(update={"text": text})),
        telemetry=sample_telemetry,
        source=SessionSource.LIVE,
    )
    assert record.follow_up_permitted is permitted


async def test_string_false_is_never_coerced_to_consent(
    sample_turns: tuple[TranscriptTurn, ...], sample_telemetry: CallTelemetry
) -> None:
    chat = ScriptedChat(_JSON.replace("true", '"false"'))
    with pytest.raises(ExtractionError, match="boolean"):
        await OpenAIFeedbackExtractor(chat).extract(
            session_id="permission",
            created_at="now",
            turns=sample_turns,
            telemetry=sample_telemetry,
            source=SessionSource.LIVE,
        )


@pytest.mark.parametrize(
    ("field", "invalid"),
    [("product_area", None), ("summary", " "), ("highlights", [3]), ("action_items", "call")],
)
async def test_invalid_extraction_fields_trigger_local_fallback(
    field: str,
    invalid: object,
    sample_turns: tuple[TranscriptTurn, ...],
    sample_telemetry: CallTelemetry,
) -> None:
    data = json.loads(_JSON)
    data[field] = invalid
    model = OpenAIFeedbackExtractor(ScriptedChat(json.dumps(data)))
    fallback = RuleBasedFeedbackExtractor()
    extractor = FallbackFeedbackExtractor(model, fallback)
    record = await extractor.extract(
        session_id="invalid-field",
        created_at="now",
        turns=sample_turns,
        telemetry=sample_telemetry,
        source=SessionSource.LIVE,
    )
    expected = await fallback.extract(
        session_id="invalid-field",
        created_at="now",
        turns=sample_turns,
        telemetry=sample_telemetry,
        source=SessionSource.LIVE,
    )
    assert record == expected


@pytest.mark.parametrize(("status", "body"), [(429, ""), (200, "<html>"), (200, "{}")])
async def test_provider_failure_still_produces_a_local_report(
    status: int,
    body: str,
    monkeypatch: pytest.MonkeyPatch,
    sample_turns: tuple[TranscriptTurn, ...],
    sample_telemetry: CallTelemetry,
) -> None:
    response = httpx.Response(status, text=body, request=httpx.Request("POST", "https://test"))
    monkeypatch.setattr(httpx.AsyncClient, "post", AsyncMock(return_value=response))
    chat = OpenAIChatClient(api_key="test", model="test")
    extractor = FallbackFeedbackExtractor(
        OpenAIFeedbackExtractor(chat), RuleBasedFeedbackExtractor()
    )
    record = await extractor.extract(
        session_id="fallback",
        created_at="now",
        turns=sample_turns,
        telemetry=sample_telemetry,
        source=SessionSource.LIVE,
    )
    assert record.csat_score == 4
    assert record.transcript == sample_turns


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
