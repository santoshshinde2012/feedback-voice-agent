"""Build a Pipecat pipeline for either OpenAI voice path. Does not place a call."""

from typing import cast

from pipecat.pipeline.pipeline import Pipeline
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameProcessor
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.services.openai.realtime.events import (
    AudioConfiguration,
    AudioInput,
    InputAudioTranscription,
    SessionProperties,
)
from pipecat.services.openai.realtime.llm import OpenAIRealtimeLLMService
from pipecat.services.openai.stt import OpenAISTTService
from pipecat.services.openai.tts import OpenAIRealtimeTTSService
from pipecat.transports.base_transport import TransportParams
from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
from pydantic import BaseModel, ConfigDict

from feedback_agent.adapters.pipecat_runtime.cleaned_audio import CleanedFrameShare
from feedback_agent.adapters.pipecat_runtime.processors import RouteAudioProcessor
from feedback_agent.adapters.pipecat_runtime.vad import EnergyVADAnalyzer, SplitPathVADAnalyzer
from feedback_agent.domain.catalog import pipeline_plan
from feedback_agent.domain.enums import IsolationRoute, VoicePipelineMode
from feedback_agent.domain.models import PipelinePlan
from feedback_agent.ports.audio import AudioIsolator


class AssemblyReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    plan: PipelinePlan
    processor_types: tuple[str, ...]
    vad_type: str
    uses_realtime_llm: bool
    uses_separate_stt_llm_tts: bool


class PassThroughProcessor(FrameProcessor):
    def __init__(self, name: str) -> None:
        super().__init__(name=name)

    async def process_frame(self, frame: object, direction: object) -> None:
        await super().process_frame(frame, direction)  # type: ignore[arg-type]
        await self.push_frame(frame, direction)  # type: ignore[arg-type]


def build_feedback_pipeline(
    *,
    mode: VoicePipelineMode,
    route: IsolationRoute,
    isolator: AudioIsolator,
    api_key: str,
    system_prompt: str,
    stt_model: str,
    llm_model: str,
    tts_model: str,
    tts_voice: str,
    realtime_model: str,
    webrtc_connection: SmallWebRTCConnection | None = None,
) -> tuple[object, AssemblyReport, RouteAudioProcessor, LLMContext, SmallWebRTCTransport | None]:
    """Assemble processors. Pass a connection for a live call; omit it for offline tests."""
    transport: SmallWebRTCTransport | None = None
    if webrtc_connection is not None:
        transport = SmallWebRTCTransport(
            webrtc_connection=webrtc_connection,
            params=TransportParams(
                audio_in_enabled=True,
                audio_out_enabled=True,
                audio_in_passthrough=True,
            ),
            input_name="transport.input",
            output_name="transport.output",
        )
        incoming: FrameProcessor = transport.input()
        outgoing: FrameProcessor = transport.output()
    else:
        incoming = PassThroughProcessor("transport.input")
        outgoing = PassThroughProcessor("transport.output")

    share = CleanedFrameShare() if route is IsolationRoute.KRISP_SPLIT_PATH else None
    route_processor = RouteAudioProcessor(isolator, share=share)
    vad = (
        SplitPathVADAnalyzer(isolator, share=share)
        if route is IsolationRoute.KRISP_SPLIT_PATH
        else EnergyVADAnalyzer()
    )
    context = LLMContext([{"role": "developer", "content": system_prompt}])
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(vad_analyzer=vad),
    )
    stages: list[FrameProcessor] = [incoming]
    rtvi = _rtvi_processor()
    if rtvi is not None:
        stages.append(rtvi)
    stages.append(route_processor)
    if mode is VoicePipelineMode.MODULAR:
        stages.extend(
            [
                OpenAISTTService(
                    api_key=api_key,
                    settings=OpenAISTTService.Settings(model=stt_model),
                ),
                user_aggregator,
                OpenAILLMService(
                    api_key=api_key,
                    settings=OpenAILLMService.Settings(
                        model=llm_model,
                        system_instruction=system_prompt,
                    ),
                ),
                OpenAIRealtimeTTSService(
                    api_key=api_key,
                    settings=OpenAIRealtimeTTSService.Settings(model=tts_model, voice=tts_voice),
                ),
                outgoing,
                assistant_aggregator,
            ]
        )
    else:
        realtime = OpenAIRealtimeLLMService(
            api_key=api_key,
            settings=OpenAIRealtimeLLMService.Settings(
                model=realtime_model,
                system_instruction=system_prompt,
                session_properties=_realtime_session(route=route, stt_model=stt_model),
            ),
        )
        stages.extend([user_aggregator, realtime, outgoing, assistant_aggregator])

    pipeline = Pipeline(stages)
    names = tuple(type(processor).__name__ for processor in stages)
    report = AssemblyReport(
        plan=pipeline_plan(mode, route),
        processor_types=names,
        vad_type=type(vad).__name__,
        uses_realtime_llm=mode is VoicePipelineMode.REALTIME,
        uses_separate_stt_llm_tts=mode is VoicePipelineMode.MODULAR,
    )
    return cast(object, pipeline), report, route_processor, context, transport


def _realtime_session(*, route: IsolationRoute, stt_model: str) -> SessionProperties:
    """Build the OpenAI Realtime session.

    Split path already runs Krisp-cleaned local VAD. ``turn_detection=False``
    tells this Pipecat version to leave barge-in to that local analyzer.
    The field serializes to JSON null. Other routes keep the server default.
    """
    turn_detection: bool | None = False if route is IsolationRoute.KRISP_SPLIT_PATH else None
    return SessionProperties(
        audio=AudioConfiguration(
            input=AudioInput(
                transcription=InputAudioTranscription(model=stt_model),
                turn_detection=turn_detection,
            )
        )
    )


def _rtvi_processor() -> FrameProcessor | None:
    """Include RTVI when this Pipecat build ships it, so live transcripts reach the browser."""
    try:
        from pipecat.processors.frameworks.rtvi import RTVIProcessor
    except ImportError:  # pragma: no cover - present in the pinned Pipecat release
        return None
    return RTVIProcessor(name="rtvi")
