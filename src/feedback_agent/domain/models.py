"""Feedback records, transcripts, and call telemetry. Text only."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from feedback_agent.domain.enums import (
    IsolationRoute,
    KrispBackend,
    Sentiment,
    SessionSource,
    SpeakerRole,
    VoicePipelineMode,
)


class TranscriptTurn(BaseModel):
    """One finalized spoken turn. Audio bytes are not part of this model."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    turn_index: int = Field(ge=0)
    role: SpeakerRole
    text: str
    leaked_background: tuple[str, ...] = ()
    clipped_words: tuple[str, ...] = ()
    false_barge_in: bool = False
    clipped: bool = False
    route: IsolationRoute
    pipeline_mode: VoicePipelineMode


class CallTelemetry(BaseModel):
    """Counters for a finished call. No audio payloads."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    leaked_background_words: int = Field(ge=0)
    false_barge_ins: int = Field(ge=0)
    clipped_words: int = Field(ge=0)
    caller_turns: int = Field(ge=0)
    agent_turns: int = Field(ge=0)
    bystander_turns: int = Field(ge=0)
    isolation_latency_ms: float = Field(ge=0)
    isolation_latency_basis: Literal["modeled", "measured"] = "measured"
    frames_in: int = Field(ge=0, default=0)
    frames_suppressed: int = Field(ge=0, default=0)
    failover_to_raw: bool = False
    failover_reason: str = ""
    route: IsolationRoute
    pipeline_mode: VoicePipelineMode
    krisp_backend: KrispBackend


class FeedbackRecord(BaseModel):
    """Structured product feedback extracted from finalized text turns."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    session_id: str = Field(min_length=1)
    created_at: str = Field(min_length=1)
    csat_score: int = Field(ge=1, le=5)
    sentiment: Sentiment
    product_area: str = Field(min_length=1)
    highlights: tuple[str, ...]
    pain_points: tuple[str, ...]
    action_items: tuple[str, ...]
    follow_up_permitted: bool
    summary: str = Field(min_length=1)
    route_mode: IsolationRoute
    pipeline_mode: VoicePipelineMode
    telemetry: CallTelemetry
    transcript: tuple[TranscriptTurn, ...]
    source: SessionSource

    @field_validator("transcript")
    @classmethod
    def _turn_indexes_are_dense(
        cls, turns: tuple[TranscriptTurn, ...]
    ) -> tuple[TranscriptTurn, ...]:
        expected = list(range(len(turns)))
        actual = [turn.turn_index for turn in turns]
        if actual != expected:
            raise ValueError("transcript turn indexes must be 0..n-1 in order")
        return turns


class FeedbackFilter(BaseModel):
    """How the reports workspace narrows the saved sessions."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    limit: int = Field(default=50, ge=1, le=200)
    route: IsolationRoute | None = None
    pipeline: VoicePipelineMode | None = None
    sentiment: Sentiment | None = None
    keyword: str = ""


class FeedbackStats(BaseModel):
    """Totals for the reports strip. Computed from stored text, never from audio."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    total_calls: int = Field(ge=0)
    average_csat: float = Field(ge=0)
    positive_sentiment_pct: float = Field(ge=0, le=100)
    barge_ins_prevented: int = Field(ge=0)


class SpokenSpan(BaseModel):
    """A slice of a scripted utterance before isolation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str = Field(min_length=1)
    background: bool = False
    short: bool = False


class HeardSpan(BaseModel):
    """How one span survived a route. ``audible`` means the words stay in the transcript."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    leaked: bool
    clipped: bool
    false_barge_in: bool
    audible: bool


class PipelinePlan(BaseModel):
    """The stage list a voice pipeline would assemble for a route. No I/O."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mode: VoicePipelineMode
    route: IsolationRoute
    stages: tuple[str, ...]
    vad_hears: str
    stt_hears: str


class SessionEvent(BaseModel):
    """A text event the studio can stream. Payloads must stay free of audio bytes."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    session_id: str
    kind: str
    payload: dict[str, object]
