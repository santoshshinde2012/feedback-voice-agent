"""Saved feedback: search, stats, and per-session exports."""

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from feedback_agent.api.http import download, parse_filter, saved_record
from feedback_agent.api.security import enforce_local_control
from feedback_agent.application.runtime import StudioServices
from feedback_agent.domain.errors import NotFoundError


def reports_router(services: StudioServices) -> APIRouter:
    router = APIRouter()

    @router.get("/api/feedback/stats")
    async def feedback_stats(request: Request) -> dict[str, Any]:
        enforce_local_control(request)
        stats = await services.query.stats()
        return stats.model_dump(mode="json")

    @router.get("/api/feedback")
    async def list_feedback(
        request: Request,
        limit: int = 50,
        route: str | None = None,
        pipeline: str | None = None,
        sentiment: str | None = None,
        q: str = "",
    ) -> dict[str, Any]:
        enforce_local_control(request)
        query = parse_filter(limit, route, pipeline, sentiment, q)
        records = await services.query.search(query)
        return {"sessions": [record.model_dump(mode="json") for record in records]}

    @router.get("/api/feedback/{session_id}")
    async def get_feedback(session_id: str, request: Request) -> dict[str, Any]:
        enforce_local_control(request)
        return await saved_record(services, session_id)

    @router.get("/api/feedback/{session_id}/export.md")
    async def export_md(session_id: str, request: Request) -> Response:
        enforce_local_control(request)
        try:
            filename, body = await services.export.as_markdown(session_id)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail="No feedback for that session.") from exc
        return download(filename, body, "text/markdown; charset=utf-8")

    @router.get("/api/feedback/{session_id}/export.json")
    async def export_json(session_id: str, request: Request) -> Response:
        enforce_local_control(request)
        try:
            filename, body = await services.export.as_json(session_id)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail="No feedback for that session.") from exc
        return download(filename, body, "application/json; charset=utf-8")

    return router
