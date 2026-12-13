"""Static descriptions of routes, pipelines, and cost. No I/O."""

from feedback_agent.domain.enums import IsolationRoute, VoicePipelineMode
from feedback_agent.domain.models import PipelinePlan


def pipeline_stages(mode: VoicePipelineMode) -> tuple[str, ...]:
    if mode is VoicePipelineMode.MODULAR:
        return (
            "transport.input",
            "route_audio",
            "stt",
            "user_aggregator",
            "llm",
            "tts",
            "transport.output",
            "assistant_aggregator",
        )
    return (
        "transport.input",
        "route_audio",
        "user_aggregator",
        "realtime",
        "transport.output",
        "assistant_aggregator",
    )


def audio_paths(route: IsolationRoute) -> tuple[str, str]:
    """Return ``(vad_hears, stt_hears)``."""
    if route is IsolationRoute.RAW:
        return ("original", "original")
    if route is IsolationRoute.KRISP_ISOLATION:
        return ("isolated", "isolated")
    return ("isolated", "original")


def pipeline_plan(mode: VoicePipelineMode, route: IsolationRoute) -> PipelinePlan:
    vad_hears, stt_hears = audio_paths(route)
    return PipelinePlan(
        mode=mode,
        route=route,
        stages=pipeline_stages(mode),
        vad_hears=vad_hears,
        stt_hears=stt_hears,
    )


ROUTE_COMPARISON: tuple[dict[str, str], ...] = (
    {
        "route": IsolationRoute.RAW.value,
        "title": "Raw",
        "vad_hears": "Original microphone audio",
        "stt_hears": "Original microphone audio",
        "barge_in": "Bystander voices can open a turn and cut the agent off",
        "short_answers": "Kept",
        "best_for": "A baseline with no isolation",
    },
    {
        "route": IsolationRoute.KRISP_ISOLATION.value,
        "title": "Krisp Isolation",
        "vad_hears": "Cleaned audio",
        "stt_hears": "The same cleaned audio",
        "barge_in": "Background voices are removed before turn detection",
        "short_answers": "Can be clipped, because STT only hears the cleaned stream",
        "best_for": "Noisy rooms when you would rather miss a short word than a false interruption",
    },
    {
        "route": IsolationRoute.KRISP_SPLIT_PATH.value,
        "title": "Krisp Split Path",
        "vad_hears": "Cleaned audio",
        "stt_hears": "Original microphone audio",
        "barge_in": "Background voices do not open a turn",
        "short_answers": "Kept, because STT still hears the original samples",
        "best_for": "Product calls where both false barge-ins and clipped yes/no answers hurt",
    },
)

PIPELINE_COMPARISON: tuple[dict[str, str], ...] = (
    {
        "pipeline": VoicePipelineMode.MODULAR.value,
        "title": "STT + LLM + TTS",
        "shape": "Separate transcription, chat, and speech stages",
        "why": "Lowest cost and a transcript you can inspect at each stage",
        "cost": "About $0.03 to $0.08 for a 3-minute call",
    },
    {
        "pipeline": VoicePipelineMode.REALTIME.value,
        "title": "Realtime API",
        "shape": "One speech-to-speech model",
        "why": "Lowest latency. The model hears audio and speaks back",
        "cost": "Higher than the modular pipeline, because audio tokens cost more than text",
    },
)

BUDGET_ROWS: tuple[dict[str, str], ...] = (
    {
        "path": "$0 demo",
        "pay": "Nothing. No OpenAI calls and no Krisp calls",
        "estimate": "$0",
    },
    {
        "path": "Krisp Cloud",
        "pay": "Krisp's streaming voice-isolation rate, on top of any OpenAI usage",
        "estimate": "Metered by Krisp. The demo cleaner does not call Krisp",
    },
    {
        "path": "Krisp VIVA (local)",
        "pay": "A Krisp SDK license and CPU on your machine",
        "estimate": "No Krisp per-minute cloud fee",
    },
    {
        "path": "OpenAI STT + LLM + TTS",
        "pay": "Transcription, a small chat model, and speech synthesis",
        "estimate": "About $0.03 to $0.08 per 3-minute call",
    },
    {
        "path": "OpenAI Realtime",
        "pay": "Speech-to-speech audio tokens",
        "estimate": "Several times the modular pipeline on a talkative 3-minute call",
    },
)
