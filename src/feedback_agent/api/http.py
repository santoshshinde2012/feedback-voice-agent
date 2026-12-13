"""Helpers shared by the HTTP routers."""

from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import Response

from feedback_agent.api.throttle import SlidingWindowLimiter
from feedback_agent.application.runtime import StudioServices
from feedback_agent.domain.enums import IsolationRoute, Sentiment, VoicePipelineMode
from feedback_agent.domain.errors import NotFoundError
from feedback_agent.domain.models import FeedbackFilter


def parse_filter(
    limit: int,
    route: str | None,
    pipeline: str | None,
    sentiment: str | None,
    keyword: str,
) -> FeedbackFilter:
    try:
        return FeedbackFilter(
            limit=min(max(limit, 1), 200),
            route=IsolationRoute(route) if route else None,
            pipeline=VoicePipelineMode(pipeline) if pipeline else None,
            sentiment=Sentiment(sentiment) if sentiment else None,
            keyword=keyword[:80],
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Unknown filter.") from exc


async def saved_record(services: StudioServices, session_id: str) -> dict[str, Any]:
    try:
        record = await services.query.get(session_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail="No feedback for that session.") from exc
    return record.model_dump(mode="json")


def enforce_rate_limit(request: Request, limiter: SlidingWindowLimiter, name: str) -> None:
    host = request.client.host if request.client else "local"
    if not limiter.allow(f"{name}:{host}"):
        raise HTTPException(status_code=429, detail="Too many requests. Wait and try again.")


def download(filename: str, body: str, media_type: str) -> Response:
    return Response(
        content=body,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def read_json(request: Request) -> dict[str, Any]:
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Expected a JSON object.") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Expected a JSON object.")
    return payload
