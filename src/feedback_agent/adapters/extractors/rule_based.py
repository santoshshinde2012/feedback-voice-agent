"""Deterministic extractor for the $0 demo and as a live fallback."""

import re
from collections.abc import Sequence

from feedback_agent.domain.enums import Sentiment, SessionSource, SpeakerRole
from feedback_agent.domain.models import CallTelemetry, FeedbackRecord, TranscriptTurn

_SCORE_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
}
_PRAISE = ("smooth", "like", "love", "easy", "great", "fast")
_PAIN = ("freeze", "freezes", "frozen", "crash", "bug", "slow", "force quit")
_AREAS = (
    ("checkout", ("checkout", "purchase")),
    ("reporting", ("analytics", "workspace export", "dashboard")),
    ("login", ("login", "fingerprint", "password")),
    ("transfers", ("transfer", "payment", "wire")),
    ("accounts", ("balance", "card")),
)
_SCORE_TOKEN = r"1|2|3|4|5|one|two|three|four|five"
_REQUEST_CONTACT = re.compile(
    r"\b(?:please|you (?:can|may)|feel free to)\s+"
    r"(?:follow[ -]up|(?:e-?mail|contact|call) me|send me an e-?mail)\b"
)
_DECLINE_CONTACT = re.compile(
    r"(?:\b(?:no|not|never)|n['’]t)\b[^.!?]*\b(?:follow[ -]up|e-?mail|contact|call)\b"
)


class RuleBasedFeedbackExtractor:
    async def extract(
        self,
        *,
        session_id: str,
        created_at: str,
        turns: Sequence[TranscriptTurn],
        telemetry: CallTelemetry,
        source: SessionSource,
    ) -> FeedbackRecord:
        text = _caller_text(turns)
        lowered = text.lower()
        score = _csat(lowered)
        area = _area(lowered)
        highlights = _sentences_with(text, _PRAISE)
        pains = _sentences_with(text, _PAIN)
        sentiment = _sentiment(highlights, pains)
        # A mention of email (for example, a login issue) gives no permission.
        follow_up = bool(_REQUEST_CONTACT.search(lowered)) and not _DECLINE_CONTACT.search(lowered)
        actions: list[str] = []
        if pains:
            actions.append(f"Reproduce the {area} failure and ship a fix.")
        if follow_up:
            actions.append("Follow up with the caller as requested.")
        if not actions:
            actions.append("File the note with the product team. No follow-up was requested.")
        summary = _summary(area, sentiment, score, pains, highlights)
        return FeedbackRecord(
            session_id=session_id,
            created_at=created_at,
            csat_score=score,
            sentiment=sentiment,
            product_area=area,
            highlights=tuple(highlights),
            pain_points=tuple(pains),
            action_items=tuple(actions),
            follow_up_permitted=follow_up,
            summary=summary,
            route_mode=telemetry.route,
            pipeline_mode=telemetry.pipeline_mode,
            telemetry=telemetry,
            transcript=tuple(turns),
            source=source,
        )


def _caller_text(turns: Sequence[TranscriptTurn]) -> str:
    parts: list[str] = []
    for turn in turns:
        if turn.role is not SpeakerRole.CALLER:
            continue
        text = turn.text
        for phrase in turn.leaked_background:
            text = text.replace(phrase, " ")
        for word in turn.clipped_words:
            text = text.replace(word, " ")
        if turn.clipped and not text.strip():
            continue
        parts.append(text)
    return " ".join(parts)


def _csat(lowered: str) -> int:
    """Read an explicit rating. Incidental numbers such as "three months" are ignored."""
    found: list[tuple[int, int]] = []
    patterns = (
        rf"\b(?:give|gave)\s+it\s+(?:a\s+)?({_SCORE_TOKEN})\b",
        rf"\b(?:rate|rated|rating|score|scored)\s+(?:it\s+)?(?:a\s+)?({_SCORE_TOKEN})\b",
        rf"\b(?:satisfaction|csat|satisfied)\b\s+(?:is\s+|was\s+|of\s+)?({_SCORE_TOKEN})\b",
        rf"\b({_SCORE_TOKEN})\s+out of\s+(?:5|five)\b",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, lowered):
            found.append((match.start(1), _score_value(match.group(1))))
    cursor = 0
    for chunk in re.split(r"[.!?]+", lowered):
        index = lowered.find(chunk, cursor)
        if index < 0:
            continue
        cursor = index + len(chunk)
        tokens = chunk.strip().split()
        if len(tokens) == 1 and _is_score_token(tokens[0]):
            found.append((index, _score_value(tokens[0])))
    if not found:
        return 3
    found.sort()
    return found[-1][1]


def _is_score_token(token: str) -> bool:
    return token in _SCORE_WORDS or token in {"1", "2", "3", "4", "5"}


def _score_value(token: str) -> int:
    if token.isdigit():
        return int(token)
    return _SCORE_WORDS[token]


def _area(lowered: str) -> str:
    for name, needles in _AREAS:
        if any(needle in lowered for needle in needles):
            return name
    return "general"


def _sentences_with(text: str, needles: tuple[str, ...]) -> list[str]:
    chunks = re.split(r"(?<=[.!?])\s+", text.strip())
    hits: list[str] = []
    for chunk in chunks:
        lowered = chunk.lower()
        if any(needle in lowered for needle in needles) and chunk.strip():
            hits.append(chunk.strip())
    return hits


def _sentiment(highlights: list[str], pains: list[str]) -> Sentiment:
    if highlights and pains:
        return Sentiment.MIXED
    if pains:
        return Sentiment.NEGATIVE
    if highlights:
        return Sentiment.POSITIVE
    return Sentiment.NEUTRAL


def _summary(
    area: str,
    sentiment: Sentiment,
    score: int,
    pains: list[str],
    highlights: list[str],
) -> str:
    lead = f"The caller rated the product {score} out of 5 and sounded {sentiment.value}."
    if pains:
        return f"{lead} The main pain is in {area}: {pains[0]}"
    if highlights:
        return f"{lead} They highlighted {area}: {highlights[0]}"
    return f"{lead} The notes sit in {area}."
