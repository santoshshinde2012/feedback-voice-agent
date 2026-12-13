"""SQLite store for finalized text records. Audio bytes are not a column."""

import asyncio
import sqlite3
from collections.abc import Sequence
from pathlib import Path

from feedback_agent.domain.models import FeedbackRecord


class SqliteFeedbackRepository:
    def __init__(self, path: Path) -> None:
        self._path = path

    async def save(self, record: FeedbackRecord) -> None:
        payload = record.model_dump_json()
        await asyncio.to_thread(self._save_sync, record, payload)

    async def get(self, session_id: str) -> FeedbackRecord | None:
        return await asyncio.to_thread(self._get_sync, session_id)

    async def list_recent(self, limit: int = 50) -> Sequence[FeedbackRecord]:
        return await asyncio.to_thread(self._list_sync, limit)

    def _connect(self) -> sqlite3.Connection:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self._path)
        connection.row_factory = sqlite3.Row
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS feedback (
                session_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                csat_score INTEGER NOT NULL,
                sentiment TEXT NOT NULL,
                route_mode TEXT NOT NULL,
                pipeline_mode TEXT NOT NULL,
                source TEXT NOT NULL,
                payload TEXT NOT NULL
            )
            """
        )
        return connection

    def _save_sync(self, record: FeedbackRecord, payload: str) -> None:
        if "pcm16" in payload or '"audio"' in payload:
            raise ValueError("refusing to store an audio payload")
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO feedback (
                    session_id, created_at, csat_score, sentiment,
                    route_mode, pipeline_mode, source, payload
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    created_at = excluded.created_at,
                    csat_score = excluded.csat_score,
                    sentiment = excluded.sentiment,
                    route_mode = excluded.route_mode,
                    pipeline_mode = excluded.pipeline_mode,
                    source = excluded.source,
                    payload = excluded.payload
                """,
                (
                    record.session_id,
                    record.created_at,
                    record.csat_score,
                    record.sentiment.value,
                    record.route_mode.value,
                    record.pipeline_mode.value,
                    record.source.value,
                    payload,
                ),
            )

    def _get_sync(self, session_id: str) -> FeedbackRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT payload FROM feedback WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        if row is None:
            return None
        return FeedbackRecord.model_validate_json(str(row["payload"]))

    def _list_sync(self, limit: int) -> list[FeedbackRecord]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT payload FROM feedback ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [FeedbackRecord.model_validate_json(str(row["payload"])) for row in rows]
