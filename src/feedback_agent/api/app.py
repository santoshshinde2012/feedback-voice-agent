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
from fastapi.responses import FileResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from feedback_agent.api.errors import (
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from feedback_agent.api.security import enforce_local_control
from feedback_agent.bootstrap.config import load_config
from feedback_agent.bootstrap.container import Container, build_container
from feedback_agent.bootstrap.logging import configure_logging, request_id_var
from feedback_agent.domain.catalog import (
    BUDGET_ROWS,
    PIPELINE_COMPARISON,
    ROUTE_COMPARISON,
    pipeline_stages,
)
from feedback_agent.domain.enums import IsolationRoute, Sentiment, VoicePipelineMode
from feedback_agent.domain.errors import LiveNotConfigured, NotFoundError
from feedback_agent.domain.models import FeedbackFilter, SessionEvent

logger = logging.getLogger(__name__)
_REPO_ROOT = Path(__file__).resolve().parents[3]


class DemoBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route: IsolationRoute
    pipeline: VoicePipelineMode
    pace_ms: int | None = Field(default=None, ge=0, le=10_000)
    wait: bool = False


class LiveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route: IsolationRoute
    pipeline: VoicePipelineMode


def create_app(container: Container | None = None) -> FastAPI:
    bound = container or build_container(load_config())

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        app.state.tasks = set()
        yield
        for task in list(app.state.tasks):
            task.cancel()
        await app.state.container.signaling.close()
        await app.state.container.repository.close()

    app = FastAPI(title="Feedback voice agent", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.container = bound
    app.state.tasks = set()
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)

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
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.info("%s %s %.1fms", request.method, request.url.path, elapsed_ms)
        return response

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/config")
    async def config() -> dict[str, Any]:
        cfg = bound.config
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
            "sqlite_ready": _sqlite_ready(cfg.sqlite_path),
        }

    @app.post("/api/demo/sessions")
    async def start_demo(body: DemoBody, request: Request) -> dict[str, Any]:
        enforce_local_control(request)
        pace = bound.config.demo_pace_ms if body.pace_ms is None else body.pace_ms
        if body.wait:
            record = await bound.demo.run(
                route=body.route, pipeline_mode=body.pipeline, pace_ms=pace
            )
            return {
                "session_id": record.session_id,
                "status": "done",
                "feedback": record.model_dump(mode="json"),
            }
        session_id = str(uuid.uuid4())

        async def _run() -> None:
            try:
                await bound.demo.run(
                    route=body.route,
                    pipeline_mode=body.pipeline,
                    pace_ms=pace,
                    session_id=session_id,
                )
            except Exception as exc:
                logger.error("demo session failed error_type=%s", type(exc).__name__)
                await bound.bus.publish(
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
        queue = bound.bus.subscribe(session_id)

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
        stats = await bound.query.stats()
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
        try:
            query = FeedbackFilter(
                limit=min(max(limit, 1), 200),
                route=IsolationRoute(route) if route else None,
                pipeline=VoicePipelineMode(pipeline) if pipeline else None,
                sentiment=Sentiment(sentiment) if sentiment else None,
                keyword=q[:80],
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Unknown filter.") from exc
        records = await bound.query.search(query)
        return {"sessions": [record.model_dump(mode="json") for record in records]}

    @app.get("/api/feedback/{session_id}")
    async def get_feedback(session_id: str, request: Request) -> dict[str, Any]:
        enforce_local_control(request)
        try:
            record = await bound.query.get(session_id)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail="No feedback for that session.") from exc
        return record.model_dump(mode="json")

    @app.get("/api/feedback/{session_id}/export.md")
    async def export_md(session_id: str, request: Request) -> Response:
        enforce_local_control(request)
        try:
            filename, body = await bound.export.as_markdown(session_id)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail="No feedback for that session.") from exc
        return _download(filename, body, "text/markdown; charset=utf-8")

    @app.get("/api/feedback/{session_id}/export.json")
    async def export_json(session_id: str, request: Request) -> Response:
        enforce_local_control(request)
        try:
            filename, body = await bound.export.as_json(session_id)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail="No feedback for that session.") from exc
        return _download(filename, body, "application/json; charset=utf-8")

    @app.post("/api/live/sessions")
    async def open_live(body: LiveBody, request: Request) -> dict[str, str]:
        enforce_local_control(request)
        try:
            session_id = await bound.live.open(body.route, body.pipeline)
        except LiveNotConfigured as exc:
            raise HTTPException(status_code=409, detail=f"Live call needs {exc.missing}.") from exc
        return {"session_id": session_id, "offer_path": "/api/webrtc/offer"}

    @app.post("/api/webrtc/offer")
    async def webrtc_offer(request: Request) -> dict[str, Any]:
        enforce_local_control(request)
        payload = await _json_object(request)
        route, pipeline = _route_from_offer(payload, bound)
        try:
            bound.live.assert_ready(route)
        except LiveNotConfigured as exc:
            raise HTTPException(status_code=409, detail=f"Live call needs {exc.missing}.") from exc
        request_data = _request_data(payload)
        session_id = str(request_data.get("session_id") or "")
        if not session_id or bound.live.peek(session_id) is None:
            session_id = await bound.live.open(route, pipeline)
            request_data["session_id"] = session_id
            request_data["route"] = route.value
            request_data["pipeline"] = pipeline.value
            _write_request_data(payload, request_data)

        async def start(connection: Any, data: Any) -> None:
            await _run_live(bound, connection, data, session_id, route, pipeline)

        try:
            answer = await bound.signaling.offer(payload, start)
        except HTTPException:
            raise
        except Exception as exc:
            logger.error("webrtc offer failed error_type=%s", type(exc).__name__)
            raise HTTPException(status_code=400, detail="WebRTC offer was rejected.") from exc
        answer["session_id"] = session_id
        return answer

    @app.patch("/api/webrtc/offer")
    async def webrtc_patch(request: Request) -> dict[str, str]:
        enforce_local_control(request)
        payload = await _json_object(request)
        if "pc_id" not in payload:
            raise HTTPException(status_code=400, detail="pc_id is required.")
        try:
            await bound.signaling.patch(payload)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="WebRTC patch was rejected.") from exc
        return {"status": "ok"}

    @app.get("/favicon.ico", include_in_schema=False, response_model=None)
    async def favicon() -> Response:
        return Response(status_code=204)

    _mount_studio(app)
    return app


async def _run_live(
    container: Container,
    connection: Any,
    data: Any,
    session_id: str,
    route: IsolationRoute,
    pipeline: VoicePipelineMode,
) -> None:
    from feedback_agent.adapters.pipecat_runtime.runner import run_live_session

    info = data if isinstance(data, dict) else {}
    chosen_route = IsolationRoute(str(info.get("route", route.value)))
    chosen_pipeline = VoicePipelineMode(str(info.get("pipeline", pipeline.value)))
    chosen_id = str(info.get("session_id") or session_id)
    cfg = container.config
    primary = container.isolators.create(chosen_route, cfg.krisp_backend)
    from feedback_agent.adapters.isolators.failover import FailoverIsolator
    from feedback_agent.adapters.isolators.raw import RawPassThroughIsolator

    isolator = (
        primary
        if chosen_route is IsolationRoute.RAW
        else FailoverIsolator(primary, RawPassThroughIsolator())
    )
    try:
        await run_live_session(
            connection=connection,
            session_id=chosen_id,
            route=chosen_route,
            pipeline_mode=chosen_pipeline,
            isolator=isolator,
            backend=cfg.krisp_backend,
            api_key=cfg.secret(cfg.openai_api_key),
            stt_model=cfg.stt_model,
            llm_model=cfg.llm_model,
            tts_model=cfg.tts_model,
            tts_voice=cfg.tts_voice,
            realtime_model=cfg.realtime_model,
            live=container.live,
        )
    except Exception as exc:
        logger.error("live session failed error_type=%s", type(exc).__name__)
        await container.bus.publish(
            SessionEvent(
                session_id=chosen_id,
                kind="error",
                payload={"message": "The live call failed before a report was saved."},
            )
        )


def _route_from_offer(
    payload: dict[str, Any], container: Container
) -> tuple[IsolationRoute, VoicePipelineMode]:
    data = _request_data(payload)
    route_raw = str(data.get("route") or container.config.default_route.value)
    pipeline_raw = str(data.get("pipeline") or container.config.default_pipeline.value)
    try:
        return IsolationRoute(route_raw), VoicePipelineMode(pipeline_raw)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Unknown route or pipeline.") from exc


def _request_data(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("request_data", payload.get("requestData", {}))
    if not isinstance(data, dict):
        return {}
    return dict(data)


def _write_request_data(payload: dict[str, Any], data: dict[str, Any]) -> None:
    if "requestData" in payload and "request_data" not in payload:
        payload["requestData"] = data
    else:
        payload["request_data"] = data


async def _json_object(request: Request) -> dict[str, Any]:
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Expected a JSON object.") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Expected a JSON object.")
    return payload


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


def _sqlite_ready(path: Path) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return False
    return path.parent.is_dir()


def _dist_dir() -> Path:
    for candidate in (Path.cwd() / "web" / "dist", _REPO_ROOT / "web" / "dist"):
        if candidate.is_dir():
            return candidate
    return _REPO_ROOT / "web" / "dist"
