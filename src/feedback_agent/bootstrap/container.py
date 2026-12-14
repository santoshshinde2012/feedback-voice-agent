"""Composition root. This is the one place that chooses concrete adapters."""

from collections.abc import Callable
from dataclasses import dataclass

from feedback_agent.adapters.events.memory_bus import MemoryEventBus
from feedback_agent.adapters.extractors.openai_extractor import (
    FallbackFeedbackExtractor,
    OpenAIFeedbackExtractor,
)
from feedback_agent.adapters.extractors.rule_based import RuleBasedFeedbackExtractor
from feedback_agent.adapters.isolators.deterministic import DeterministicVoiceCleaner
from feedback_agent.adapters.isolators.krisp_cloud import KrispCloudVoiceCleaner
from feedback_agent.adapters.isolators.krisp_viva import KrispVivaVoiceCleaner
from feedback_agent.adapters.isolators.registry import IsolatorRegistry
from feedback_agent.adapters.openai.chat import OpenAIChatClient
from feedback_agent.adapters.pipecat_runtime.media_runner import PipecatLiveMediaRunner
from feedback_agent.adapters.pipecat_runtime.signaling import WebRTCSignaling
from feedback_agent.adapters.pipelines.registry import PipelineRegistry
from feedback_agent.adapters.pipelines.scripted import ScriptedVoicePipeline
from feedback_agent.adapters.storage.sqlite import SqliteFeedbackRepository
from feedback_agent.adapters.tls import ensure_ssl_cert_file
from feedback_agent.application.demo_call import DemoFeedbackUseCase
from feedback_agent.application.export import FeedbackExportUseCase
from feedback_agent.application.live_call import LiveFeedbackUseCase
from feedback_agent.application.offers import LiveOfferService
from feedback_agent.application.query import FeedbackQueryUseCase
from feedback_agent.application.scenario import AGENT_REPLIES
from feedback_agent.bootstrap.config import AppConfig
from feedback_agent.domain.enums import KrispBackend, VoicePipelineMode
from feedback_agent.ports.extraction import FeedbackExtractor
from feedback_agent.ports.pipeline import VoicePipelineStrategy


@dataclass
class Container:
    config: AppConfig
    bus: MemoryEventBus
    demo: DemoFeedbackUseCase
    live: LiveFeedbackUseCase
    query: FeedbackQueryUseCase
    export: FeedbackExportUseCase
    signaling: WebRTCSignaling
    repository: SqliteFeedbackRepository
    offers: LiveOfferService

    @property
    def events(self) -> MemoryEventBus:
        return self.bus

    async def ready(self) -> bool:
        try:
            return await self.repository.ping()
        except Exception:
            return False

    async def shutdown(self) -> None:
        try:
            await self.signaling.close()
        finally:
            self.live.drop_open()
            await self.repository.close()


def _scripted(mode: VoicePipelineMode) -> Callable[[], VoicePipelineStrategy]:
    def factory() -> VoicePipelineStrategy:
        return ScriptedVoicePipeline(mode, AGENT_REPLIES)

    return factory


def _isolators(config: AppConfig) -> IsolatorRegistry:
    isolators = IsolatorRegistry()
    isolators.register_cleaner(KrispBackend.DETERMINISTIC, DeterministicVoiceCleaner)
    if config.krisp_cloud_configured:
        isolators.register_cleaner(
            KrispBackend.CLOUD,
            lambda: KrispCloudVoiceCleaner(
                api_key=config.secret(config.krisp_api_key),
                model=config.krisp_cloud_model,
                suppression_level=config.krisp_suppression_level,
            ),
        )
    if config.krisp_viva_configured:
        isolators.register_cleaner(
            KrispBackend.VIVA,
            lambda: KrispVivaVoiceCleaner(
                model_path=config.krisp_viva_model_path,
                api_key=config.secret(config.krisp_viva_api_key),
            ),
        )
    return isolators


def build_container(config: AppConfig) -> Container:
    ensure_ssl_cert_file()
    repository = SqliteFeedbackRepository(config.sqlite_path)
    bus = MemoryEventBus()
    rules = RuleBasedFeedbackExtractor()
    isolators = _isolators(config)
    demo_pipelines = PipelineRegistry()
    for mode in VoicePipelineMode:
        demo_pipelines.register(mode, _scripted(mode))

    live_extractor: FeedbackExtractor = rules
    if config.openai_configured:
        chat = OpenAIChatClient(
            api_key=config.secret(config.openai_api_key), model=config.llm_model
        )
        live_extractor = FallbackFeedbackExtractor(OpenAIFeedbackExtractor(chat), rules)

    demo = DemoFeedbackUseCase(
        isolators=isolators,
        pipelines=demo_pipelines,
        extractor=rules,
        writer=repository,
        publisher=bus,
    )
    live = LiveFeedbackUseCase(
        extractor=live_extractor,
        writer=repository,
        publisher=bus,
        openai_configured=config.openai_configured,
        krisp_ready=isolators.supports_live(config.krisp_backend),
    )
    query = FeedbackQueryUseCase(repository)
    export = FeedbackExportUseCase(query)
    signaling = WebRTCSignaling()
    runner = PipecatLiveMediaRunner(
        isolators=isolators,
        live=live,
        publisher=bus,
        backend=config.krisp_backend,
        api_key=config.secret(config.openai_api_key),
        stt_model=config.stt_model,
        llm_model=config.llm_model,
        tts_model=config.tts_model,
        tts_voice=config.tts_voice,
        realtime_model=config.realtime_model,
    )
    offers = LiveOfferService(
        live=live,
        signaling=signaling,
        runner=runner,
        default_route=config.default_route,
        default_pipeline=config.default_pipeline,
    )
    return Container(
        config=config,
        bus=bus,
        demo=demo,
        live=live,
        query=query,
        export=export,
        signaling=signaling,
        repository=repository,
        offers=offers,
    )
