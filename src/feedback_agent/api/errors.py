"""Typed error envelopes. Bodies never include secrets or audio."""

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from feedback_agent.domain.errors import (
    LiveNotConfigured,
    NotFoundError,
    OfferRejected,
    StorageUnavailable,
)
from feedback_agent.observability import redact

_CODES = {
    400: "bad_request",
    403: "local_only",
    404: "not_found",
    405: "method_not_allowed",
    409: "not_configured",
    413: "payload_too_large",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    503: "unavailable",
}


def request_id_from(request: Request) -> str:
    value = getattr(request.state, "request_id", "")
    return value if isinstance(value, str) and value else "-"


def envelope(status: int, detail: str, request_id: str, code: str | None = None) -> JSONResponse:
    stable = code or _CODES.get(status, "error")
    safe_detail = redact(detail)
    return JSONResponse(
        status_code=status,
        content={
            "error": stable,
            "code": stable,
            "detail": safe_detail,
            "request_id": request_id,
        },
        headers={"x-request-id": request_id},
    )


async def http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    status = exc.status_code if isinstance(exc, HTTPException) else 500
    detail = (
        exc.detail
        if isinstance(exc, HTTPException) and isinstance(exc.detail, str)
        else "Request failed."
    )
    response = envelope(status, detail, request_id_from(request))
    if isinstance(exc, HTTPException) and exc.headers:
        response.headers.update(exc.headers)
    return response


async def feedback_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    request_id = request_id_from(request)
    if isinstance(exc, NotFoundError):
        return envelope(404, "No feedback for that session.", request_id)
    if isinstance(exc, StorageUnavailable):
        return envelope(503, "The feedback database is unavailable.", request_id)
    if isinstance(exc, LiveNotConfigured):
        return envelope(409, f"Live call needs {exc.missing}.", request_id)
    if isinstance(exc, OfferRejected):
        return envelope(400, exc.detail, request_id)
    return await unhandled_exception_handler(request, exc)


async def validation_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    del exc
    return envelope(422, "Request body is invalid.", request_id_from(request))


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    del exc
    return envelope(500, "The server could not finish that request.", request_id_from(request))
