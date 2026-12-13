"""Closed sets the rest of the agent talks about."""

from enum import StrEnum


class IsolationRoute(StrEnum):
    """Which audio each listener (VAD and STT) receives."""

    RAW = "raw"
    KRISP_ISOLATION = "krisp_isolation"
    KRISP_SPLIT_PATH = "krisp_split_path"


class VoicePipelineMode(StrEnum):
    """Which OpenAI voice pipeline a live call assembles."""

    MODULAR = "modular"
    REALTIME = "realtime"


class KrispBackend(StrEnum):
    """Who performs voice isolation. The demo backend makes no network calls."""

    DETERMINISTIC = "deterministic"
    CLOUD = "cloud"
    VIVA = "viva"


class SpeakerRole(StrEnum):
    CALLER = "caller"
    AGENT = "agent"
    BYSTANDER = "bystander"


class Sentiment(StrEnum):
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"
    MIXED = "mixed"


class SessionSource(StrEnum):
    DEMO = "demo"
    LIVE = "live"


class DemoScenarioId(StrEnum):
    """Which $0 script to play. Independent of the audio route."""

    NOISY_CAFE = "noisy_cafe"
    OPEN_OFFICE = "open_office"
    QUIET_CHECKOUT = "quiet_checkout"
