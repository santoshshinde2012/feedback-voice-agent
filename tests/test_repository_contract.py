"""Memory and SQLite repositories share one contract. Neither stores audio."""

from collections.abc import Callable
from pathlib import Path

import pytest

from feedback_agent.adapters.storage.memory import MemoryFeedbackRepository
from feedback_agent.adapters.storage.sqlite import SqliteFeedbackRepository
from feedback_agent.domain.models import CallTelemetry, TranscriptTurn
from feedback_agent.ports.storage import FeedbackReader, FeedbackWriter
from tests.conftest import record_from


class _Repo:
    def __init__(self, store: FeedbackReader) -> None:
        self.store = store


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


async def test_sqlite_refuses_an_audio_key(
    tmp_path: Path, sample_turns: tuple[TranscriptTurn, ...], sample_telemetry: CallTelemetry
) -> None:
    store = SqliteFeedbackRepository(tmp_path / "feedback.db")
    record = record_from(
        session_id="s", created_at="t1", turns=sample_turns, telemetry=sample_telemetry
    )
    with pytest.raises(ValueError, match="audio"):
        store._save_sync(record, '{"pcm16": true}')
