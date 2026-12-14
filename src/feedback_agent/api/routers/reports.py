"""Read saved feedback, including the session aliases and file exports."""

from typing import Any

from fastapi import APIRouter
from fastapi.responses import Response

from feedback_agent.api.http import download, parse_filter
from feedback_agent.application.export import FeedbackExportUseCase
from feedback_agent.application.query import FeedbackQueryUseCase


def reports_router(reports: FeedbackQueryUseCase, export: FeedbackExportUseCase) -> APIRouter:
    router = APIRouter()

    @router.get("/api/feedback/stats")
    async def feedback_stats() -> dict[str, Any]:
        stats = await reports.stats()
        return stats.model_dump(mode="json")

    @router.get("/api/feedback")
    async def list_feedback(
        limit: int = 50,
        route: str | None = None,
        pipeline: str | None = None,
        sentiment: str | None = None,
        q: str = "",
    ) -> dict[str, Any]:
        query = parse_filter(limit, route, pipeline, sentiment, q)
        records = await reports.search(query)
        return {"sessions": [record.model_dump(mode="json") for record in records]}

    @router.get("/api/sessions/export.csv")
    async def export_sessions_csv(
        limit: int = 200,
        route: str | None = None,
        pipeline: str | None = None,
        sentiment: str | None = None,
        q: str = "",
    ) -> Response:
        query = parse_filter(limit, route, pipeline, sentiment, q)
        filename, body = await export.as_csv(query)
        return download(filename, body, "text/csv; charset=utf-8")

    @router.get("/api/feedback/{session_id}")
    @router.get("/api/sessions/{session_id}")
    async def get_feedback(session_id: str) -> dict[str, Any]:
        record = await reports.get(session_id)
        return record.model_dump(mode="json")

    @router.get("/api/feedback/{session_id}/export.md")
    async def export_md(session_id: str) -> Response:
        filename, body = await export.as_markdown(session_id)
        return download(filename, body, "text/markdown; charset=utf-8")

    @router.get("/api/feedback/{session_id}/export.json")
    async def export_json(session_id: str) -> Response:
        filename, body = await export.as_json(session_id)
        return download(filename, body, "application/json; charset=utf-8")

    return router
