"""Pure filters over saved feedback. No database and no audio."""

from collections.abc import Sequence

from feedback_agent.domain.enums import Sentiment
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
    total = len(records)
    if total == 0:
        return FeedbackStats(
            total_calls=0,
            average_csat=0.0,
            positive_sentiment_pct=0.0,
            barge_ins_prevented=0,
        )
    average = sum(record.csat_score for record in records) / total
    positive = sum(1 for record in records if record.sentiment is Sentiment.POSITIVE)
    prevented = sum(record.telemetry.frames_suppressed for record in records)
    return FeedbackStats(
        total_calls=total,
        average_csat=round(average, 2),
        positive_sentiment_pct=round(100.0 * positive / total, 1),
        barge_ins_prevented=prevented,
    )
