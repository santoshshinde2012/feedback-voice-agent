"""Read-only settings the HTTP layer is allowed to see. No secret values.

``StudioSnapshot`` is what the studio may display.
``HttpPolicy`` is CORS and rate limits.
``RuntimeView`` is both. The SQLite path stays on the composition root.
"""

from typing import Protocol

from feedback_agent.domain.enums import IsolationRoute, KrispBackend, VoicePipelineMode


class StudioSnapshot(Protocol):
    """Public studio values. No filesystem paths and no secrets."""

    @property
    def demo_pace_ms(self) -> int: ...

    @property
    def openai_configured(self) -> bool: ...

    @property
    def krisp_cloud_configured(self) -> bool: ...

    @property
    def krisp_viva_configured(self) -> bool: ...

    @property
    def krisp_backend(self) -> KrispBackend: ...

    @property
    def default_route(self) -> IsolationRoute: ...

    @property
    def default_pipeline(self) -> VoicePipelineMode: ...


class HttpPolicy(Protocol):
    """Loopback HTTP controls. They never appear in the public config payload."""

    @property
    def container_network(self) -> bool: ...

    @property
    def cors_origins(self) -> tuple[str, ...]: ...

    @property
    def demo_rate_limit(self) -> int: ...

    @property
    def offer_rate_limit(self) -> int: ...

    @property
    def rate_window_seconds(self) -> float: ...


class RuntimeView(StudioSnapshot, HttpPolicy, Protocol):
    """Everything ``create_app`` may read. Narrow callers use one parent."""
