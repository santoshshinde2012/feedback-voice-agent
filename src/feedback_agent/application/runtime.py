"""The HTTP layer depends on this surface. Bootstrap supplies the object."""

from typing import Protocol

from feedback_agent.application.demo_call import DemoFeedbackUseCase
from feedback_agent.application.export import FeedbackExportUseCase
from feedback_agent.application.live_call import LiveFeedbackUseCase
from feedback_agent.application.offers import LiveOfferService
from feedback_agent.application.query import FeedbackQueryUseCase
from feedback_agent.ports.events import SessionEventBus
from feedback_agent.ports.settings import RuntimeView


class StudioServices(Protocol):
    @property
    def config(self) -> RuntimeView: ...

    demo: DemoFeedbackUseCase
    live: LiveFeedbackUseCase
    query: FeedbackQueryUseCase
    export: FeedbackExportUseCase

    @property
    def events(self) -> SessionEventBus: ...

    offers: LiveOfferService

    async def ready(self) -> bool: ...

    async def shutdown(self) -> None: ...
