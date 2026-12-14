"""Run one live WebRTC call and persist text only when it ends."""

from pipecat.frames.frames import LLMRunFrame
from pipecat.observers.base_observer import BaseObserver
from pipecat.pipeline.worker import PipelineWorker
from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
from pipecat.workers.runner import WorkerRunner

from feedback_agent.adapters.pipecat_runtime.assembly import build_feedback_pipeline
from feedback_agent.adapters.pipecat_runtime.processors import TranscriptObserver
from feedback_agent.adapters.pipecat_runtime.prompts import SYSTEM_PROMPT
from feedback_agent.application.live_call import LiveFeedbackUseCase
from feedback_agent.application.turns import telemetry_from_turns
from feedback_agent.domain.enums import IsolationRoute, KrispBackend, SpeakerRole, VoicePipelineMode
from feedback_agent.domain.models import TranscriptTurn
from feedback_agent.ports.audio import AudioIsolator


async def run_live_session(
    *,
    connection: SmallWebRTCConnection,
    session_id: str,
    route: IsolationRoute,
    pipeline_mode: VoicePipelineMode,
    isolator: AudioIsolator,
    backend: KrispBackend,
    api_key: str,
    stt_model: str,
    llm_model: str,
    tts_model: str,
    tts_voice: str,
    realtime_model: str,
    live: LiveFeedbackUseCase,
) -> None:
    pipeline, _report, route_processor, context, transport = build_feedback_pipeline(
        mode=pipeline_mode,
        route=route,
        isolator=isolator,
        api_key=api_key,
        system_prompt=SYSTEM_PROMPT,
        stt_model=stt_model,
        llm_model=llm_model,
        tts_model=tts_model,
        tts_voice=tts_voice,
        realtime_model=realtime_model,
        webrtc_connection=connection,
    )
    if transport is None:
        raise RuntimeError("live session requires a WebRTC transport")
    observer = TranscriptObserver()
    observers: list[BaseObserver] = [observer]
    rtvi_observer = _rtvi_observer(pipeline)
    if rtvi_observer is not None:
        observers.append(rtvi_observer)
    worker = PipelineWorker(pipeline, observers=observers, idle_timeout_secs=180)  # type: ignore[arg-type]
    runner = WorkerRunner(handle_sigint=False)

    @transport.event_handler("on_client_connected")  # type: ignore[untyped-decorator]
    async def _on_connected(_transport: object, _client: object) -> None:
        context.add_message(
            {"role": "developer", "content": "Greet the caller and ask how the product is going."}
        )
        await worker.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_client_disconnected")  # type: ignore[untyped-decorator]
    async def _on_disconnected(_transport: object, _client: object) -> None:
        await runner.cancel()

    try:
        await runner.add_workers(worker)
        # A client disconnect ends the runner normally. A failure must only emit an error.
        await runner.run()
    finally:
        # Even a failed worker startup must release held audio before extraction or teardown.
        await route_processor.stop_worker()
    turns = _turns(observer, route, pipeline_mode)
    latency = (
        route_processor.latency_ms_total / route_processor.frames_in
        if route_processor.frames_in
        else 0.0
    )
    telemetry = telemetry_from_turns(
        turns=turns,
        route=route,
        pipeline_mode=pipeline_mode,
        backend=backend,
        latencies_ms=(latency,) if route_processor.frames_in else (),
        frames_in=route_processor.frames_in,
        frames_suppressed=route_processor.frames_suppressed,
        failover_to_raw=bool(getattr(isolator, "used_fallback", False))
        or route_processor.fell_back,
        failover_reason=str(getattr(isolator, "fallback_reason", ""))
        or route_processor.fallback_reason,
    )
    await live.finalize(session_id, turns, telemetry)


def _rtvi_observer(pipeline: object) -> BaseObserver | None:
    """Pair the assembled RTVI processor with the observer that emits transcripts."""
    try:
        from pipecat.processors.frameworks.rtvi import RTVIProcessor
    except ImportError:  # pragma: no cover - present in the pinned Pipecat release
        return None
    processors = getattr(pipeline, "processors", None)
    if not isinstance(processors, list):
        return None
    for processor in processors:
        if isinstance(processor, RTVIProcessor):
            created = processor.create_rtvi_observer()
            if isinstance(created, BaseObserver):
                return created
    return None


def _turns(
    observer: TranscriptObserver,
    route: IsolationRoute,
    pipeline_mode: VoicePipelineMode,
) -> tuple[TranscriptTurn, ...]:
    built: list[TranscriptTurn] = []
    for role_name, text in observer.turns:
        role = SpeakerRole.CALLER if role_name == "caller" else SpeakerRole.AGENT
        built.append(
            TranscriptTurn(
                turn_index=len(built),
                role=role,
                text=text,
                route=route,
                pipeline_mode=pipeline_mode,
            )
        )
    return tuple(built)
