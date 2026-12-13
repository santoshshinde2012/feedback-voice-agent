"""Health, public config, and the static studio."""

import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from feedback_agent.application.runtime import StudioServices
from feedback_agent.domain.catalog import (
    BUDGET_ROWS,
    PIPELINE_COMPARISON,
    ROUTE_COMPARISON,
    pipeline_stages,
)
from feedback_agent.domain.enums import VoicePipelineMode
from feedback_agent.ports.settings import StudioSnapshot

logger = logging.getLogger(__name__)
_REPO_ROOT = Path(__file__).resolve().parents[4]


def system_router(services: StudioServices) -> APIRouter:
    router = APIRouter()

    @router.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @router.get("/api/ready")
    async def ready() -> Response:
        try:
            ok = await services.ready()
        except Exception:
            logger.error("readiness check failed")
            ok = False
        if not ok:
            return JSONResponse(status_code=503, content={"status": "degraded"})
        return JSONResponse(status_code=200, content={"status": "ready"})

    @router.get("/api/config")
    async def config() -> dict[str, Any]:
        return studio_payload(services.config, sqlite_ready=await services.ready())

    @router.get("/favicon.ico", include_in_schema=False, response_model=None)
    async def favicon() -> Response:
        return Response(status_code=204)

    return router


def studio_payload(cfg: StudioSnapshot, *, sqlite_ready: bool) -> dict[str, Any]:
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
        "sqlite_ready": sqlite_ready,
    }


def mount_studio(app: FastAPI) -> None:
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


def _dist_dir() -> Path:
    for candidate in (Path.cwd() / "web" / "dist", _REPO_ROOT / "web" / "dist"):
        if candidate.is_dir():
            return candidate
    return _REPO_ROOT / "web" / "dist"
