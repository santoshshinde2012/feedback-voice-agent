"""SQLite store for finalized text records. Audio bytes are not a column."""

import asyncio
import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Lock

from feedback_agent.domain.enums import Sentiment, SessionSource
from feedback_agent.domain.errors import StorageUnavailable
from feedback_agent.domain.models import FeedbackFilter, FeedbackRecord, FeedbackStats
from feedback_agent.domain.search import record_matches, summarize_totals

# Keys that would mean audio is about to be written. Checked on keys, not on text,
# so a caller who says "audio" or a product area named "audio" still saves.
_AUDIO_KEYS = frozenset({"pcm16", "audio", "audio_bytes", "wav", "samples"})


def has_audio_key(value: object) -> bool:
    """True when any object key in a decoded JSON payload names raw audio."""
    if isinstance(value, dict):
        return any(
            (isinstance(key, str) and key.lower() in _AUDIO_KEYS) or has_audio_key(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(has_audio_key(item) for item in value)
    return False


class SqliteFeedbackRepository:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._setup_lock = Lock()
        self._initialized = False

    async def save(self, record: FeedbackRecord) -> None:
        payload = record.model_dump_json()
        await asyncio.to_thread(self._save_sync, record, payload)

    async def get(self, session_id: str) -> FeedbackRecord | None:
        return await asyncio.to_thread(self._get_sync, session_id)

    async def list_recent(self, limit: int = 50) -> Sequence[FeedbackRecord]:
        return await self.search(FeedbackFilter(limit=limit))

    async def search(self, query: FeedbackFilter) -> Sequence[FeedbackRecord]:
        return await asyncio.to_thread(self._search_sync, query)

    async def stats(self) -> FeedbackStats:
        return await asyncio.to_thread(self._stats_sync)

    async def ping(self) -> bool:
        try:
            return await asyncio.to_thread(self._ping_sync)
        except StorageUnavailable:
            return False

    async def close(self) -> None:
        await asyncio.to_thread(self._checkpoint)

    @contextmanager
    def _session(self) -> Iterator[sqlite3.Connection]:
        """Commit on success, roll back on error, and always close the handle."""
        try:
            with self._transaction() as connection:
                yield connection
        except (OSError, sqlite3.Error) as exc:
            raise StorageUnavailable("SQLite operation failed.") from exc

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with closing(self._connect()) as connection:
            connection.row_factory = sqlite3.Row
            # Concurrent worker threads can race the initial switch to WAL.
            with self._setup_lock:
                if (
                    not self._initialized
                    or not connection.execute("PRAGMA schema_version").fetchone()[0]
                ):
                    self._initialize(connection)
                    self._initialized = True
            connection.execute("PRAGMA synchronous=NORMAL")
            with connection:
                yield connection

    def _connect(self) -> sqlite3.Connection:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self._path)

    @staticmethod
    def _initialize(connection: sqlite3.Connection) -> None:
        connection.execute("PRAGMA journal_mode=WAL")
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
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_feedback_created ON feedback(created_at DESC)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_feedback_route ON feedback(route_mode, created_at DESC)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_feedback_sentiment "
            "ON feedback(sentiment, created_at DESC)"
        )

    def _save_sync(self, record: FeedbackRecord, payload: str) -> None:
        if has_audio_key(json.loads(payload)):
            raise ValueError("refusing to store an audio payload")
        with self._session() as connection:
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
        with self._session() as connection:
            row = connection.execute(
                "SELECT payload FROM feedback WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        if row is None:
            return None
        return FeedbackRecord.model_validate_json(str(row["payload"]))

    def _search_sync(self, query: FeedbackFilter) -> list[FeedbackRecord]:
        clauses = ["1 = 1"]
        params: list[str | int] = []
        if query.route is not None:
            clauses.append("route_mode = ?")
            params.append(query.route.value)
        if query.pipeline is not None:
            clauses.append("pipeline_mode = ?")
            params.append(query.pipeline.value)
        if query.sentiment is not None:
            clauses.append("sentiment = ?")
            params.append(query.sentiment.value)
        sql = (
            "SELECT payload FROM feedback WHERE "
            + " AND ".join(clauses)
            + " ORDER BY created_at DESC"
        )
        # Python's Unicode matching applies to selected text fields only. Limit keyword
        # searches after matching so recent non-matches never hide an older hit.
        if not query.keyword.strip():
            sql += " LIMIT ?"
            params.append(query.limit)
        matched: list[FeedbackRecord] = []
        with self._session() as connection:
            for row in connection.execute(sql, params):
                record = FeedbackRecord.model_validate_json(row["payload"])
                if record_matches(record, query):
                    matched.append(record)
                    if len(matched) == query.limit:
                        break
        return matched

    def _stats_sync(self) -> FeedbackStats:
        with self._session() as connection:
            row = connection.execute(
                """
                SELECT COUNT(*) AS total,
                       COALESCE(SUM(csat_score), 0) AS score_total,
                       COUNT(CASE WHEN sentiment = ? THEN 1 END) AS positive,
                       COALESCE(SUM(CASE WHEN source = ? THEN
                           json_extract(payload, '$.telemetry.frames_suppressed')
                       END), 0) AS prevented
                FROM feedback
                """,
                (Sentiment.POSITIVE.value, SessionSource.DEMO.value),
            ).fetchone()
        return summarize_totals(
            total=row["total"],
            score_total=row["score_total"],
            positive=row["positive"],
            prevented=row["prevented"],
        )

    def _ping_sync(self) -> bool:
        with self._session() as connection:
            # Check the write path and required columns without inserting a probe row.
            connection.execute(
                """
                INSERT INTO feedback (session_id, created_at, csat_score, sentiment,
                                      route_mode, pipeline_mode, source, payload)
                SELECT NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL WHERE 0
                """
            )
            connection.rollback()
        return True

    def _checkpoint(self) -> None:
        if not self._path.exists():
            return
        with self._session() as connection:
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
