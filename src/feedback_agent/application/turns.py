"""Build transcript turns and telemetry from what the isolator kept."""

from feedback_agent.domain.enums import IsolationRoute, KrispBackend, SpeakerRole, VoicePipelineMode
from feedback_agent.domain.models import CallTelemetry, HeardSpan, TranscriptTurn


def turn_from_spans(
    *,
    index: int,
    role: SpeakerRole,
    heard: tuple[HeardSpan, ...],
    route: IsolationRoute,
    pipeline_mode: VoicePipelineMode,
) -> TranscriptTurn | None:
    kept = [span for span in heard if span.audible or span.clipped or span.false_barge_in]
    if not kept:
        return None
    leaked = tuple(span.text for span in kept if span.leaked)
    clipped_words = tuple(span.text for span in kept if span.clipped)
    visible = [span.text for span in kept if span.audible or span.clipped or span.leaked]
    return TranscriptTurn(
        turn_index=index,
        role=role,
        text=" ".join(visible).strip(),
        leaked_background=leaked,
        clipped_words=clipped_words,
        false_barge_in=any(span.false_barge_in for span in kept),
        clipped=any(span.clipped for span in kept),
        route=route,
        pipeline_mode=pipeline_mode,
    )


def telemetry_from_turns(
    *,
    turns: tuple[TranscriptTurn, ...],
    route: IsolationRoute,
    pipeline_mode: VoicePipelineMode,
    backend: KrispBackend,
    latencies_ms: tuple[float, ...],
    frames_in: int = 0,
    frames_suppressed: int = 0,
    failover_to_raw: bool = False,
    failover_reason: str = "",
) -> CallTelemetry:
    leaked_words = 0
    for turn in turns:
        for phrase in turn.leaked_background:
            leaked_words += len(phrase.split())
    clipped = sum(len(turn.clipped_words) for turn in turns)
    latency = sum(latencies_ms) / len(latencies_ms) if latencies_ms else 0.0
    basis = (
        "modeled"
        if backend is KrispBackend.DETERMINISTIC and route is not IsolationRoute.RAW
        else "measured"
    )
    return CallTelemetry(
        leaked_background_words=leaked_words,
        false_barge_ins=sum(1 for turn in turns if turn.false_barge_in),
        clipped_words=clipped,
        caller_turns=sum(1 for turn in turns if turn.role is SpeakerRole.CALLER),
        agent_turns=sum(1 for turn in turns if turn.role is SpeakerRole.AGENT),
        bystander_turns=sum(1 for turn in turns if turn.role is SpeakerRole.BYSTANDER),
        isolation_latency_ms=latency,
        isolation_latency_basis=basis,
        frames_in=frames_in,
        frames_suppressed=frames_suppressed,
        failover_to_raw=failover_to_raw,
        failover_reason=failover_reason,
        route=route,
        pipeline_mode=pipeline_mode,
        krisp_backend=backend,
    )
