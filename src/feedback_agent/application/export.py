"""Render a saved record as Markdown or JSON. No audio section exists to render."""

import json

from feedback_agent.application.query import FeedbackQueryUseCase
from feedback_agent.domain.models import FeedbackRecord, TranscriptTurn


class FeedbackExportUseCase:
    def __init__(self, query: FeedbackQueryUseCase) -> None:
        self._query = query

    async def as_json(self, session_id: str) -> tuple[str, str]:
        record = await self._query.get(session_id)
        body = json.dumps(record.model_dump(mode="json"), indent=2)
        return f"feedback-{session_id}.json", body + "\n"

    async def as_markdown(self, session_id: str) -> tuple[str, str]:
        record = await self._query.get(session_id)
        return f"feedback-{session_id}.md", render_markdown(record)


def render_markdown(record: FeedbackRecord) -> str:
    telemetry = record.telemetry
    lines = [
        f"# Feedback {record.session_id}",
        "",
        f"- CSAT: {record.csat_score} / 5",
        f"- Sentiment: {record.sentiment.value}",
        f"- Product area: {record.product_area}",
        f"- Follow-up permitted: {'yes' if record.follow_up_permitted else 'no'}",
        f"- Source: {record.source.value}",
        f"- Route: {record.route_mode.value}",
        f"- Pipeline: {record.pipeline_mode.value}",
        f"- Krisp backend: {telemetry.krisp_backend.value}",
        "",
        "## Summary",
        "",
        record.summary,
        "",
        "## Highlights",
        "",
        *_bullets(record.highlights),
        "",
        "## Pain points",
        "",
        *_bullets(record.pain_points),
        "",
        "## Action items",
        "",
        *_bullets(record.action_items),
        "",
        "## Telemetry",
        "",
        f"- Leaked background words: {telemetry.leaked_background_words}",
        f"- False barge-ins: {telemetry.false_barge_ins}",
        f"- Clipped words: {telemetry.clipped_words}",
        f"- Caller turns: {telemetry.caller_turns}",
        f"- Agent turns: {telemetry.agent_turns}",
        f"- Modeled isolation latency (ms): {telemetry.isolation_latency_ms:.1f}",
        "",
        "## Transcript",
        "",
    ]
    for turn in record.transcript:
        lines.append(_turn_line(turn))
        lines.append("")
    lines.append("Audio was not stored.")
    lines.append("")
    return "\n".join(lines)


def _bullets(items: tuple[str, ...]) -> list[str]:
    if not items:
        return ["- None"]
    return [f"- {item}" for item in items]


def _turn_line(turn: TranscriptTurn) -> str:
    flags: list[str] = []
    if turn.false_barge_in:
        flags.append("false barge-in")
    if turn.clipped:
        flags.append("clipped")
    if turn.leaked_background:
        flags.append("leaked background: " + ", ".join(turn.leaked_background))
    suffix = f" ({'; '.join(flags)})" if flags else ""
    return f"**{turn.role.value}.** {turn.text}{suffix}"
