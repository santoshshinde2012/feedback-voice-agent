"""Read-only settings the HTTP layer is allowed to see. No secret values."""

from pathlib import Path
from typing import Protocol

from feedback_agent.domain.enums import IsolationRoute, KrispBackend, VoicePipelineMode


class RuntimeView(Protocol):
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

    @property
    def sqlite_path(self) -> Path: ...

    @property
    def cors_origins(self) -> tuple[str, ...]: ...

    @property
    def demo_rate_limit(self) -> int: ...

    @property
    def offer_rate_limit(self) -> int: ...

    @property
    def rate_window_seconds(self) -> float: ...
