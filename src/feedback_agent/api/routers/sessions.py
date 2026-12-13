"""Demo sessions and saved-session lookup."""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from feedback_agent.api.http import download, enforce_rate_limit, parse_filter, saved_record
from feedback_agent.api.security import enforce_local_control
from feedback_agent.api.throttle import SlidingWindowLimiter
from feedback_agent.application.runtime import StudioServices
from feedback_agent.domain.enums import DemoScenarioId, IsolationRoute, VoicePipelineMode
from feedback_agent.domain.models import SessionEvent

logger = logging.getLogger(__name__)


class DemoBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route: IsolationRoute
    pipeline: VoicePipelineMode
    scenario_id: DemoScenarioId = DemoScenarioId.NOISY_CAFE
    pace_ms: int | None = Field(default=None, ge=0, le=10_000)
    wait: bool = False


def sessions_router(services: StudioServices, demo_limit: SlidingWindowLimiter) -> APIRouter:
    router = APIRouter()

    @router.post("/api/demo/sessions")
    async def start_demo(body: DemoBody, request: Request) -> dict[str, Any]:
        enforce_local_control(request)
        enforce_rate_limit(request, demo_limit, "demo")
        pace = services.config.demo_pace_ms if body.pace_ms is None else body.pace_ms
        if body.wait:
            record = await services.demo.run(
                route=body.route,
                pipeline_mode=body.pipeline,
                pace_ms=pace,
                scenario_id=body.scenario_id,
            )
            return {
                "session_id": record.session_id,
                "status": "done",
                "feedback": record.model_dump(mode="json"),
            }
        session_id = str(uuid.uuid4())

        async def _run() -> None:
            try:
                await services.demo.run(
                    route=body.route,
                    pipeline_mode=body.pipeline,
                    pace_ms=pace,
                    session_id=session_id,
                    scenario_id=body.scenario_id,
                )
            except Exception as exc:
                logger.error("demo session failed error_type=%s", type(exc).__name__)
                await services.events.publish(
                    SessionEvent(
                        session_id=session_id,
                        kind="error",
                        payload={"message": "The demo call failed."},
                    )
                )

        task = asyncio.create_task(_run())
        request.app.state.tasks.add(task)
        task.add_done_callback(request.app.state.tasks.discard)
        return {"session_id": session_id, "status": "running"}

    @router.get("/api/demo/sessions/{session_id}/events")
    async def demo_events(session_id: str, request: Request) -> StreamingResponse:
        enforce_local_control(request)
        queue = services.events.subscribe(session_id)

        async def generate() -> AsyncIterator[str]:
            try:
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=15.0)
                    except TimeoutError:
                        yield ": keep-alive\n\n"
                        continue
                    yield f"event: {event.kind}\ndata: {event.model_dump_json()}\n\n"
                    if event.kind in {"done", "error"}:
                        break
            finally:
                services.events.unsubscribe(session_id, queue)

        return StreamingResponse(generate(), media_type="text/event-stream")

    @router.get("/api/sessions/export.csv")
    async def export_sessions_csv(
        request: Request,
        limit: int = 200,
        route: str | None = None,
        pipeline: str | None = None,
        sentiment: str | None = None,
        q: str = "",
    ) -> Response:
        enforce_local_control(request)
        query = parse_filter(limit, route, pipeline, sentiment, q)
        filename, body = await services.export.as_csv(query)
        return download(filename, body, "text/csv; charset=utf-8")

    @router.get("/api/sessions/{session_id}")
    async def get_session(session_id: str, request: Request) -> dict[str, Any]:
        enforce_local_control(request)
        return await saved_record(services, session_id)

    return router
