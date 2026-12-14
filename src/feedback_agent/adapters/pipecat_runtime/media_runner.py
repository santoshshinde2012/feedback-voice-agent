"""Pipecat live call. Failover and the runner stay in this adapter."""

import logging
from typing import cast

from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection

from feedback_agent.adapters.isolators.failover import FailoverIsolator
from feedback_agent.adapters.isolators.raw import RawPassThroughIsolator
from feedback_agent.adapters.pipecat_runtime.runner import run_live_session
from feedback_agent.application.live_call import LiveFeedbackUseCase
from feedback_agent.domain.enums import IsolationRoute, KrispBackend, VoicePipelineMode
from feedback_agent.domain.models import SessionEvent
from feedback_agent.ports.audio import AudioIsolator
from feedback_agent.ports.events import SessionEventPublisher
from feedback_agent.ports.factories import IsolatorFactory

logger = logging.getLogger(__name__)


class PipecatLiveMediaRunner:
    def __init__(
        self,
        *,
        isolators: IsolatorFactory,
        live: LiveFeedbackUseCase,
        publisher: SessionEventPublisher,
        backend: KrispBackend,
        api_key: str,
        stt_model: str,
        llm_model: str,
        tts_model: str,
        tts_voice: str,
        realtime_model: str,
    ) -> None:
        self._isolators = isolators
        self._live = live
        self._publisher = publisher
        self._backend = backend
        self._api_key = api_key
        self._stt_model = stt_model
        self._llm_model = llm_model
        self._tts_model = tts_model
        self._tts_voice = tts_voice
        self._realtime_model = realtime_model

    async def run(
        self,
        connection: object,
        session_id: str,
        route: IsolationRoute,
        pipeline: VoicePipelineMode,
    ) -> None:
        isolator: AudioIsolator | None = None
        try:
            isolator = self._isolators.create(route, self._backend)
            if route is not IsolationRoute.RAW:
                isolator = FailoverIsolator(isolator, RawPassThroughIsolator())
            await isolator.connect()
            await run_live_session(
                connection=cast(SmallWebRTCConnection, connection),
                session_id=session_id,
                route=route,
                pipeline_mode=pipeline,
                isolator=isolator,
                backend=self._backend,
                api_key=self._api_key,
                stt_model=self._stt_model,
                llm_model=self._llm_model,
                tts_model=self._tts_model,
                tts_voice=self._tts_voice,
                realtime_model=self._realtime_model,
                live=self._live,
            )
        except Exception as exc:
            logger.error("live session failed error_type=%s", type(exc).__name__)
            await self._publisher.publish(
                SessionEvent(
                    session_id=session_id,
                    kind="error",
                    payload={"message": "The live call failed before a report was saved."},
                )
            )
        finally:
            # The Krisp Cloud socket and the VIVA filter belong to this call only.
            if isolator is not None:
                try:
                    await isolator.aclose()
                except Exception as exc:
                    logger.warning("isolator close failed error_type=%s", type(exc).__name__)
