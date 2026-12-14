"""Pure filters over saved feedback. No database and no audio."""

from collections.abc import Sequence

from feedback_agent.domain.enums import Sentiment, SessionSource
from feedback_agent.domain.models import FeedbackFilter, FeedbackRecord, FeedbackStats


def record_matches(record: FeedbackRecord, query: FeedbackFilter) -> bool:
    if query.route is not None and record.route_mode is not query.route:
        return False
    if query.pipeline is not None and record.pipeline_mode is not query.pipeline:
        return False
    if query.sentiment is not None and record.sentiment is not query.sentiment:
        return False
    keyword = query.keyword.strip().lower()
    if not keyword:
        return True
    haystack = " ".join(
        [
            record.summary,
            record.product_area,
            *(turn.text for turn in record.transcript),
        ]
    ).lower()
    return keyword in haystack


def summarize(records: Sequence[FeedbackRecord]) -> FeedbackStats:
    return summarize_totals(
        total=len(records),
        score_total=sum(record.csat_score for record in records),
        positive=sum(record.sentiment is Sentiment.POSITIVE for record in records),
        # Only the demo identifies a bystander speaking while the agent holds the floor.
        prevented=sum(
            record.telemetry.frames_suppressed
            for record in records
            if record.source is SessionSource.DEMO
        ),
    )


def summarize_totals(
    *, total: int, score_total: int, positive: int, prevented: int
) -> FeedbackStats:
    """Apply the same rounding to in-memory counts and database aggregates."""
    return FeedbackStats(
        total_calls=total,
        average_csat=round(score_total / total, 2) if total else 0.0,
        positive_sentiment_pct=round(100.0 * positive / total, 1) if total else 0.0,
        barge_ins_prevented=prevented,
    )
