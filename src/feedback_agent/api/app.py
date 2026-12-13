"""Thin HTTP layer. It checks the caller, then calls a use case."""

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, cast

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from feedback_agent.api.errors import (
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from feedback_agent.api.headers import SecurityHeaders
from feedback_agent.api.security import enforce_local_control
from feedback_agent.api.throttle import SlidingWindowLimiter
from feedback_agent.application.runtime import StudioServices
from feedback_agent.domain.catalog import (
    BUDGET_ROWS,
    PIPELINE_COMPARISON,
    ROUTE_COMPARISON,
    pipeline_stages,
)
from feedback_agent.domain.enums import DemoScenarioId, IsolationRoute, Sentiment, VoicePipelineMode
from feedback_agent.domain.errors import LiveNotConfigured, NotFoundError, OfferRejected
from feedback_agent.domain.models import FeedbackFilter, SessionEvent
from feedback_agent.observability import configure_logging, request_id_var

logger = logging.getLogger(__name__)
_REPO_ROOT = Path(__file__).resolve().parents[3]


class DemoBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route: IsolationRoute
    pipeline: VoicePipelineMode
    scenario_id: DemoScenarioId = DemoScenarioId.NOISY_CAFE
    pace_ms: int | None = Field(default=None, ge=0, le=10_000)
    wait: bool = False


class LiveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route: IsolationRoute
    pipeline: VoicePipelineMode


def create_app(services: StudioServices) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        app.state.tasks = set()
        yield
        pending = list(app.state.tasks)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        await services.shutdown()

    app = FastAPI(title="Feedback voice agent", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.services = services
    app.state.tasks = set()
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
    if services.config.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(services.config.cors_origins),
            allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
            allow_headers=["*"],
        )
    app.add_middleware(SecurityHeaders)

    demo_limit = SlidingWindowLimiter(
        services.config.demo_rate_limit, services.config.rate_window_seconds
    )
    offer_limit = SlidingWindowLimiter(
        services.config.offer_rate_limit, services.config.rate_window_seconds
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next: Any) -> Response:
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _safe_request_id(incoming) else str(uuid.uuid4())
        request.state.request_id = request_id
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        try:
            raw = await call_next(request)
        finally:
            request_id_var.reset(token)
        response = cast(Response, raw)
        response.headers["x-request-id"] = request_id
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        response.headers["x-response-time-ms"] = str(elapsed_ms)
        logger.info("%s %s %sms", request.method, request.url.path, elapsed_ms)
        return response

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/ready")
    async def ready() -> Response:
        try:
            ok = await services.ready()
        except Exception:
            logger.error("readiness check failed")
            ok = False
        if not ok:
            return JSONResponse(status_code=503, content={"status": "degraded"})
        return JSONResponse(status_code=200, content={"status": "ready"})

    @app.get("/api/config")
    async def config() -> dict[str, Any]:
        cfg = services.config
        return {
            "live_ready": cfg.openai_configured,
            "openai_configured": cfg.openai_configured,
            "krisp_cloud_configured": cfg.krisp_cloud_configured,
            "krisp_viva_configured": cfg.krisp_viva_configured,
            "krisp_backend": cfg.krisp_backend.value,
            "default_route": cfg.default_route.value,
            "default_pipeline": cfg.default_pipeline.value,
            "demo_pace_ms": cfg.demo_pace_ms,
            "routes": list(ROUTE_COMPARISON),
            "pipelines": list(PIPELINE_COMPARISON),
            "budget": list(BUDGET_ROWS),
            "plans": {
                VoicePipelineMode.MODULAR.value: list(pipeline_stages(VoicePipelineMode.MODULAR)),
                VoicePipelineMode.REALTIME.value: list(pipeline_stages(VoicePipelineMode.REALTIME)),
            },
            "audio_stored": False,
            "webrtc_ready": True,
            "sqlite_ready": await services.ready(),
        }

    @app.post("/api/demo/sessions")
    async def start_demo(body: DemoBody, request: Request) -> dict[str, Any]:
        enforce_local_control(request)
        _limit(request, demo_limit, "demo")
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

    @app.get("/api/demo/sessions/{session_id}/events")
    async def demo_events(session_id: str, request: Request) -> StreamingResponse:
        enforce_local_control(request)
        queue = services.events.subscribe(session_id)

        async def generate() -> AsyncIterator[str]:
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

        return StreamingResponse(generate(), media_type="text/event-stream")

    @app.get("/api/feedback/stats")
    async def feedback_stats(request: Request) -> dict[str, Any]:
        enforce_local_control(request)
        stats = await services.query.stats()
        return stats.model_dump(mode="json")

    @app.get("/api/feedback")
    async def list_feedback(
        request: Request,
        limit: int = 50,
        route: str | None = None,
        pipeline: str | None = None,
        sentiment: str | None = None,
        q: str = "",
    ) -> dict[str, Any]:
        enforce_local_control(request)
        query = _parse_filter(limit, route, pipeline, sentiment, q)
        records = await services.query.search(query)
        return {"sessions": [record.model_dump(mode="json") for record in records]}

    @app.get("/api/sessions/export.csv")
    async def export_sessions_csv(
        request: Request,
        limit: int = 200,
        route: str | None = None,
        pipeline: str | None = None,
        sentiment: str | None = None,
        q: str = "",
    ) -> Response:
        enforce_local_control(request)
        query = _parse_filter(limit, route, pipeline, sentiment, q)
        filename, body = await services.export.as_csv(query)
        return _download(filename, body, "text/csv; charset=utf-8")

    @app.get("/api/sessions/{session_id}")
    async def get_session(session_id: str, request: Request) -> dict[str, Any]:
        enforce_local_control(request)
        return await _saved_record(services, session_id)

    @app.get("/api/feedback/{session_id}")
    async def get_feedback(session_id: str, request: Request) -> dict[str, Any]:
        enforce_local_control(request)
        return await _saved_record(services, session_id)

    @app.get("/api/feedback/{session_id}/export.md")
    async def export_md(session_id: str, request: Request) -> Response:
        enforce_local_control(request)
        try:
            filename, body = await services.export.as_markdown(session_id)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail="No feedback for that session.") from exc
        return _download(filename, body, "text/markdown; charset=utf-8")

    @app.get("/api/feedback/{session_id}/export.json")
    async def export_json(session_id: str, request: Request) -> Response:
        enforce_local_control(request)
        try:
            filename, body = await services.export.as_json(session_id)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail="No feedback for that session.") from exc
        return _download(filename, body, "application/json; charset=utf-8")

    @app.post("/api/live/sessions")
    async def open_live(body: LiveBody, request: Request) -> dict[str, str]:
        enforce_local_control(request)
        try:
            session_id = await services.live.open(body.route, body.pipeline)
        except LiveNotConfigured as exc:
            raise HTTPException(status_code=409, detail=f"Live call needs {exc.missing}.") from exc
        return {"session_id": session_id, "offer_path": "/api/webrtc/offer"}

    @app.post("/api/webrtc/offer")
    async def webrtc_offer(request: Request) -> dict[str, Any]:
        enforce_local_control(request)
        _limit(request, offer_limit, "offer")
        payload = await _read_json(request)
        try:
            return await services.offers.offer(payload)
        except LiveNotConfigured as exc:
            raise HTTPException(status_code=409, detail=f"Live call needs {exc.missing}.") from exc
        except OfferRejected as exc:
            raise HTTPException(status_code=400, detail=exc.detail) from exc

    @app.patch("/api/webrtc/offer")
    async def webrtc_patch(request: Request) -> dict[str, str]:
        enforce_local_control(request)
        payload = await _read_json(request)
        try:
            await services.offers.patch(payload)
        except OfferRejected as exc:
            raise HTTPException(status_code=400, detail=exc.detail) from exc
        return {"status": "ok"}

    @app.get("/favicon.ico", include_in_schema=False, response_model=None)
    async def favicon() -> Response:
        return Response(status_code=204)

    _mount_studio(app)
    return app


def _parse_filter(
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


async def _saved_record(services: StudioServices, session_id: str) -> dict[str, Any]:
    try:
        record = await services.query.get(session_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail="No feedback for that session.") from exc
    return record.model_dump(mode="json")


def _limit(request: Request, limiter: SlidingWindowLimiter, name: str) -> None:
    host = request.client.host if request.client else "local"
    if not limiter.allow(f"{name}:{host}"):
        raise HTTPException(status_code=429, detail="Too many requests. Wait and try again.")


def _download(filename: str, body: str, media_type: str) -> Response:
    return Response(
        content=body,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _mount_studio(app: FastAPI) -> None:
    dist = _dist_dir()
    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/", response_model=None)
    @app.get("/studio", response_model=None)
    @app.get("/reports", response_model=None)
    @app.get("/system", response_model=None)
    @app.get("/architecture", response_model=None)
    async def studio() -> FileResponse | PlainTextResponse:
        index = dist / "index.html"
        if index.is_file():
            return FileResponse(index)
        return PlainTextResponse(
            "UI bundle missing. From the repo root run: make setup",
            status_code=503,
        )


def _safe_request_id(value: str) -> bool:
    if not value or len(value) > 64:
        return False
    return all(character.isalnum() or character in "-_" for character in value)


async def _read_json(request: Request) -> dict[str, Any]:
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Expected a JSON object.") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Expected a JSON object.")
    return payload


def _dist_dir() -> Path:
    for candidate in (Path.cwd() / "web" / "dist", _REPO_ROOT / "web" / "dist"):
        if candidate.is_dir():
            return candidate
    return _REPO_ROOT / "web" / "dist"
