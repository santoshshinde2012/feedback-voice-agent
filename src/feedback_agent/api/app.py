"""Thin HTTP layer. It checks the caller, then calls a use case."""

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, cast

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from starlette.exceptions import HTTPException

from feedback_agent.api.body_limit import RequestBodyLimit
from feedback_agent.api.errors import (
    feedback_exception_handler,
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from feedback_agent.api.headers import SecurityHeaders
from feedback_agent.api.routers.live import live_router
from feedback_agent.api.routers.reports import reports_router
from feedback_agent.api.routers.sessions import sessions_router
from feedback_agent.api.routers.system import mount_studio, system_router
from feedback_agent.api.security import LocalControl
from feedback_agent.api.throttle import SlidingWindowLimiter
from feedback_agent.application.runtime import StudioServices
from feedback_agent.domain.errors import FeedbackError
from feedback_agent.observability import configure_logging, request_id_var
from feedback_agent.ports.settings import HttpPolicy

logger = logging.getLogger(__name__)


def create_app(services: StudioServices) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        try:
            yield
        finally:
            pending = list(app.state.tasks)
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            await services.shutdown()

    app = FastAPI(title="Feedback voice agent", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.tasks = set()
    app.add_exception_handler(FeedbackError, feedback_exception_handler)
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
    access = LocalControl(services.config)
    demo_limit, offer_limit = _install_http_policy(app, services.config, access)

    @app.middleware("http")
    async def request_context(request: Request, call_next: Any) -> Response:
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _safe_request_id(incoming) else str(uuid.uuid4())
        request.state.request_id = request_id
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        try:
            response = cast(Response, await call_next(request))
            response.headers["x-request-id"] = request_id
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            response.headers["x-response-time-ms"] = str(elapsed_ms)
            route = getattr(request.scope.get("route"), "path", "unmatched")
            logger.info(
                "%s %s status=%s %sms", request.method, route, response.status_code, elapsed_ms
            )
            return response
        finally:
            request_id_var.reset(token)

    app.include_router(system_router(services.config, services.ready))
    controls = APIRouter(dependencies=[Depends(access)])
    controls.include_router(
        sessions_router(services.demo, services.events, services.config.demo_pace_ms, demo_limit)
    )
    controls.include_router(reports_router(services.query, services.export))
    controls.include_router(live_router(services.live, services.offers, offer_limit))
    app.include_router(controls)
    mount_studio(app)
    return app


def _install_http_policy(
    app: FastAPI,
    policy: HttpPolicy,
    access: LocalControl,
) -> tuple[SlidingWindowLimiter, SlidingWindowLimiter]:
    app.add_middleware(RequestBodyLimit)
    if access.origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=access.origins,
            allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
            allow_headers=["*"],
        )
    app.add_middleware(SecurityHeaders)
    return (
        SlidingWindowLimiter(policy.demo_rate_limit, policy.rate_window_seconds),
        SlidingWindowLimiter(policy.offer_rate_limit, policy.rate_window_seconds),
    )


def _safe_request_id(value: str) -> bool:
    if not value or len(value) > 64:
        return False
    return all(character.isalnum() or character in "-_" for character in value)
