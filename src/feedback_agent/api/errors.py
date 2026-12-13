"""Typed error envelopes. Bodies never include secrets or audio."""

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from feedback_agent.observability import redact

_CODES = {
    400: "bad_request",
    403: "local_only",
    404: "not_found",
    409: "not_configured",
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
    return envelope(status, detail, request_id_from(request))


async def validation_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    del exc
    return envelope(422, "Request body is invalid.", request_id_from(request))


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    del exc
    return envelope(500, "The server could not finish that request.", request_id_from(request))
