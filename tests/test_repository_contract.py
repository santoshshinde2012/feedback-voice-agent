"""Memory and SQLite repositories share one contract. Neither stores audio."""

import asyncio
import sqlite3
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import pytest

from feedback_agent.adapters.storage.memory import MemoryFeedbackRepository
from feedback_agent.adapters.storage.sqlite import SqliteFeedbackRepository
from feedback_agent.domain.enums import Sentiment, SessionSource
from feedback_agent.domain.models import (
    CallTelemetry,
    FeedbackFilter,
    FeedbackRecord,
    FeedbackStats,
    TranscriptTurn,
)
from feedback_agent.ports.storage import FeedbackReader, FeedbackWriter
from tests.conftest import record_from


def _builders(
    tmp_path: Path,
) -> list[Callable[[], MemoryFeedbackRepository | SqliteFeedbackRepository]]:
    return [
        MemoryFeedbackRepository,
        lambda: SqliteFeedbackRepository(tmp_path / "feedback.db"),
    ]


@pytest.mark.parametrize("index", [0, 1])
async def test_repository_contract(
    index: int,
    tmp_path: Path,
    sample_turns: tuple[TranscriptTurn, ...],
    sample_telemetry: CallTelemetry,
) -> None:
    store = _builders(tmp_path)[index]()
    assert isinstance(store, FeedbackWriter)
    assert isinstance(store, FeedbackReader)
    assert await store.get("missing") is None
    older = record_from(
        session_id="older",
        created_at="t1",
        turns=sample_turns,
        telemetry=sample_telemetry,
    )
    newer = record_from(
        session_id="newer",
        created_at="t2",
        turns=sample_turns,
        telemetry=sample_telemetry,
    )
    await store.save(older)
    await store.save(newer)
    assert await store.get("older") == older
    listed = await store.list_recent(10)
    assert [item.session_id for item in listed] == ["newer", "older"]
    replaced = older.model_copy(update={"summary": "Updated summary stays text."})
    await store.save(replaced)
    assert (await store.get("older")) == replaced
    payload = replaced.model_dump_json()
    assert "pcm16" not in payload
    assert "RIFF" not in payload


@pytest.mark.parametrize("index", [0, 1])
async def test_search_and_stats_contract(
    index: int,
    tmp_path: Path,
    sample_turns: tuple[TranscriptTurn, ...],
    sample_telemetry: CallTelemetry,
) -> None:
    store = _builders(tmp_path)[index]()
    assert await store.stats() == FeedbackStats(
        total_calls=0, average_csat=0, positive_sentiment_pct=0, barge_ins_prevented=0
    )
    older = record_from(
        session_id="older",
        created_at="t1",
        turns=sample_turns,
        telemetry=sample_telemetry.model_copy(update={"frames_suppressed": 1}),
    ).model_copy(update={"summary": "A café call."})
    middle = older.model_copy(update={"session_id": "middle", "created_at": "t2"})
    newest = older.model_copy(
        update={
            "session_id": "newest",
            "created_at": "t3",
            "source": SessionSource.LIVE,
            "summary": "Quiet call.",
            "sentiment": Sentiment.POSITIVE,
            "csat_score": 5,
            "telemetry": sample_telemetry.model_copy(update={"frames_suppressed": 100}),
        }
    )
    for record in (older, newest, middle):
        await store.save(record)

    assert await store.list_recent(limit=1) == [newest]
    assert await store.search(FeedbackFilter(limit=1, keyword="  CAFÉ  ")) == [middle]
    assert await store.search(FeedbackFilter(limit=1, sentiment=Sentiment.MIXED)) == [middle]
    assert await store.search(FeedbackFilter(keyword="fingerprint")) == [newest, middle, older]
    assert await store.stats() == FeedbackStats(
        total_calls=3, average_csat=4.33, positive_sentiment_pct=33.3, barge_ins_prevented=2
    )


async def test_sqlite_decodes_only_until_limit_and_skips_decoding_for_stats(
    tmp_path: Path, sample_turns: tuple[TranscriptTurn, ...], sample_telemetry: CallTelemetry
) -> None:
    store = SqliteFeedbackRepository(tmp_path / "feedback.db")
    for index in range(5):
        await store.save(
            record_from(
                session_id=f"call-{index}",
                created_at=f"t{index}",
                turns=sample_turns,
                telemetry=sample_telemetry,
            )
        )
    with patch.object(
        FeedbackRecord, "model_validate_json", wraps=FeedbackRecord.model_validate_json
    ) as decode:
        assert (await store.stats()).total_calls == 5
        assert decode.call_count == 0
        assert len(await store.list_recent(limit=1)) == 1
        assert decode.call_count == 1
        assert len(await store.search(FeedbackFilter(keyword="login", limit=2))) == 2
        assert decode.call_count == 3


async def test_sqlite_concurrent_first_access(tmp_path: Path) -> None:
    store = SqliteFeedbackRepository(tmp_path / "feedback.db")
    assert all(await asyncio.gather(*(store.ping() for _ in range(16))))


async def test_sqlite_setup_failure_closes_connection_and_allows_retry(tmp_path: Path) -> None:
    path = tmp_path / "feedback.db"
    path.write_bytes(b"invalid database" * 16)
    store = SqliteFeedbackRepository(path)
    connection = sqlite3.connect(path, check_same_thread=False)
    with patch.object(store, "_connect", return_value=connection):
        assert await store.ping() is False
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        connection.execute("SELECT 1")
    path.unlink()
    assert await store.list_recent() == []


async def test_sqlite_refuses_an_audio_key(
    tmp_path: Path, sample_turns: tuple[TranscriptTurn, ...], sample_telemetry: CallTelemetry
) -> None:
    store = SqliteFeedbackRepository(tmp_path / "feedback.db")
    record = record_from(
        session_id="s", created_at="t1", turns=sample_turns, telemetry=sample_telemetry
    )
    with pytest.raises(ValueError, match="audio"):
        store._save_sync(record, '{"pcm16": true}')
