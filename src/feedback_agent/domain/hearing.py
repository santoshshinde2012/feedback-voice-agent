"""Pure rules for how an isolation route changes what the transcript keeps."""

from feedback_agent.domain.audio import IsolationResult, is_silent
from feedback_agent.domain.models import HeardSpan, SpokenSpan


def hear_span(
    span: SpokenSpan,
    result: IsolationResult,
    *,
    agent_holding_floor: bool,
) -> HeardSpan:
    """Decide whether a span is leaked, clipped, a false barge-in, or dropped.

    Silence on a stream means that listener did not receive the words.
    The split route keeps the original samples on the STT stream, so a
    bystander can still be transcribed without opening a turn on the VAD stream.
    """
    stt_silent = is_silent(result.stt_frame.pcm16)
    vad_silent = is_silent(result.vad_frame.pcm16)
    if span.background:
        leaked = not stt_silent
        barge = agent_holding_floor and not vad_silent
        return HeardSpan(
            text=span.text,
            leaked=leaked,
            clipped=False,
            false_barge_in=barge,
            audible=leaked,
        )
    clipped = bool(result.clipped or (span.short and stt_silent))
    return HeardSpan(
        text=span.text,
        leaked=False,
        clipped=clipped,
        false_barge_in=False,
        audible=not clipped and not stt_silent,
    )
