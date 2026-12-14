"""Start demos and stream session events."""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from feedback_agent.api.http import enforce_rate_limit
from feedback_agent.api.throttle import SlidingWindowLimiter
from feedback_agent.application.demo_call import DemoFeedbackUseCase
from feedback_agent.domain.enums import DemoScenarioId, IsolationRoute, VoicePipelineMode
from feedback_agent.domain.models import SessionEvent
from feedback_agent.ports.events import SessionEventBus

logger = logging.getLogger(__name__)
_HEARTBEAT_SECONDS = 15.0
_IDLE_STREAM_SECONDS = 30 * 60


class DemoBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route: IsolationRoute
    pipeline: VoicePipelineMode
    scenario_id: DemoScenarioId = DemoScenarioId.NOISY_CAFE
    pace_ms: int | None = Field(default=None, ge=0, le=10_000)
    wait: bool = False


def sessions_router(
    demo: DemoFeedbackUseCase,
    events: SessionEventBus,
    default_pace_ms: int,
    demo_limit: SlidingWindowLimiter,
) -> APIRouter:
    router = APIRouter()

    @router.post("/api/demo/sessions")
    async def start_demo(body: DemoBody, request: Request) -> dict[str, Any]:
        enforce_rate_limit(request, demo_limit, "demo")
        pace = default_pace_ms if body.pace_ms is None else body.pace_ms
        if body.wait:
            record = await demo.run(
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
        # A listener can connect before the background task has had a chance to run.
        await events.publish(
            SessionEvent(session_id=session_id, kind="status", payload={"state": "queued"})
        )

        async def _run() -> None:
            try:
                await demo.run(
                    route=body.route,
                    pipeline_mode=body.pipeline,
                    pace_ms=pace,
                    session_id=session_id,
                    scenario_id=body.scenario_id,
                )
            except Exception as exc:
                logger.error("demo session failed error_type=%s", type(exc).__name__)
                await events.publish(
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
        if not events.has_session(session_id):
            raise HTTPException(404, "Unknown or expired session stream.")

        async def generate() -> AsyncIterator[str]:
            queue = events.subscribe(session_id)
            last_event = asyncio.get_running_loop().time()
            try:
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=_HEARTBEAT_SECONDS)
                    except TimeoutError:
                        if asyncio.get_running_loop().time() - last_event >= _IDLE_STREAM_SECONDS:
                            break
                        yield ": keep-alive\n\n"
                        continue
                    last_event = asyncio.get_running_loop().time()
                    yield f"event: {event.kind}\ndata: {event.model_dump_json()}\n\n"
                    if event.kind in {"done", "error"}:
                        break
            finally:
                events.unsubscribe(session_id, queue)

        return StreamingResponse(generate(), media_type="text/event-stream")

    return router
