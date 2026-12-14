"""Operational backups include committed WAL data and preserve existing files."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from scripts.backup_reports import backup_reports

from feedback_agent.adapters.storage.sqlite import SqliteFeedbackRepository
from feedback_agent.domain.models import CallTelemetry, TranscriptTurn
from tests.conftest import record_from


async def test_hot_backup_can_be_restored_without_touching_the_original(
    tmp_path: Path,
    sample_turns: tuple[TranscriptTurn, ...],
    sample_telemetry: CallTelemetry,
) -> None:
    source = tmp_path / "live reports.db"
    snapshot = tmp_path / "private" / "backup.db"
    restored = tmp_path / "restored.db"
    store = SqliteFeedbackRepository(source)
    assert await store.ping()
    record = record_from(
        session_id="original", created_at="t1", turns=sample_turns, telemetry=sample_telemetry
    )
    with closing(sqlite3.connect(source)) as reader:
        reader.execute("SELECT * FROM feedback").fetchall()
        await store.save(record)
        assert Path(str(source) + "-wal").stat().st_size > 0
        backup_reports(source, snapshot)
    assert snapshot.stat().st_mode & 0o777 == 0o600
    await store.save(record.model_copy(update={"summary": "A later update"}))
    with pytest.raises(FileExistsError):
        backup_reports(source, snapshot)
    backup_reports(snapshot, restored)
    assert await SqliteFeedbackRepository(restored).get("original") == record
    assert await store.get("original") != record


def test_backup_rejects_wrong_source_without_creating_empty_files(tmp_path: Path) -> None:
    missing = tmp_path / "missing.db"
    snapshot = tmp_path / "backup.db"
    with pytest.raises(sqlite3.Error):
        backup_reports(missing, snapshot)
    assert not missing.exists()
    other = tmp_path / "unrelated.db"
    with closing(sqlite3.connect(other)) as db:
        db.execute("CREATE TABLE unrelated (value TEXT)")
    with pytest.raises(sqlite3.Error):
        backup_reports(other, snapshot)
    assert not snapshot.exists()
