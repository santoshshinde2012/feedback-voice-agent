"""Start a live media session. The application does not import Pipecat."""

from typing import Protocol

from feedback_agent.domain.enums import IsolationRoute, VoicePipelineMode


class LiveMediaRunner(Protocol):
    async def run(
        self,
        connection: object,
        session_id: str,
        route: IsolationRoute,
        pipeline: VoicePipelineMode,
    ) -> None: ...
