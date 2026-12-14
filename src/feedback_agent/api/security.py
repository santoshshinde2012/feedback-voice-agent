"""HTTP access rules for a single trusted operator on loopback."""

import re
from ipaddress import ip_address

from fastapi import HTTPException, Request

from feedback_agent.ports.settings import HttpPolicy

_LOCAL_ORIGIN = re.compile(
    r"(?P<scheme>https?)://(?P<host>localhost|127\.0\.0\.1|\[::1\])(?::(?P<port>[0-9]{1,5}))?",
    re.IGNORECASE,
)


def _origin(value: str) -> str | None:
    """Compare the entire authority, including the effective port."""
    match = _LOCAL_ORIGIN.fullmatch(value)
    if not match:
        return None
    scheme = match["scheme"].lower()
    default_port = 443 if scheme == "https" else 80
    port = int(match["port"] or default_port)
    if not 1 <= port <= 65535:
        return None
    suffix = "" if port == default_port else f":{port}"
    return f"{scheme}://{match['host'].lower()}{suffix}"


def _local_peer(host: str) -> bool:
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


class LocalControl:
    """Apply the same origin policy to all routes handling private data or calls."""

    def __init__(self, policy: HttpPolicy) -> None:
        self._container = policy.container_network
        self.origins: list[str] = []
        for origin in policy.cors_origins:
            normalized = _origin(origin)
            if normalized is None:
                raise ValueError("CORS entries must be individual HTTP(S) loopback origins.")
            self.origins.append(normalized)

    async def __call__(self, request: Request) -> None:
        # The container bridge can replace the host's loopback source address.
        # Compose publishes only on 127.0.0.1. Native processes check the TCP peer.
        if not self._container and (not request.client or not _local_peer(request.client.host)):
            raise HTTPException(403, "This endpoint only accepts loopback clients.")
        hosts = request.headers.getlist("host")
        host = _origin(f"{request.scope['scheme']}://{hosts[0]}") if len(hosts) == 1 else None
        if not host:
            raise HTTPException(403, "This endpoint requires a loopback host.")
        origins = request.headers.getlist("origin")
        origin = _origin(origins[0]) if len(origins) == 1 else None
        if origin in self.origins:
            return
        if origins and origin != host:
            raise HTTPException(403, "Cross-origin request blocked.")
        if request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}:
            raise HTTPException(403, "Cross-site request blocked.")
