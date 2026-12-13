"""Loopback and same-origin checks for local control endpoints."""

from urllib.parse import urlparse

from fastapi import HTTPException, Request

_LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})


def enforce_local_control(request: Request) -> None:
    """Reject public hosts and cross-site browsers. The studio is a local tool."""
    host = request.headers.get("host", "")
    if host.startswith("["):
        hostname = host[1:].split("]", 1)[0]
    else:
        hostname = host.split(":", 1)[0]
    if hostname not in _LOOPBACK:
        raise HTTPException(status_code=403, detail="This endpoint only accepts loopback clients.")
    origin = request.headers.get("origin")
    if origin:
        parsed = urlparse(origin)
        if parsed.hostname not in _LOOPBACK:
            raise HTTPException(status_code=403, detail="Cross-origin request blocked.")
    site = request.headers.get("sec-fetch-site")
    if site in {"cross-site", "same-site"}:
        raise HTTPException(status_code=403, detail="Cross-site request blocked.")
