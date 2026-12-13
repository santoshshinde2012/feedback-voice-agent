"""Narrow protocols. Use cases depend on these, not on adapters."""

from feedback_agent.ports.audio import AudioIsolator, VoiceCleaner
from feedback_agent.ports.chat import ChatClient
from feedback_agent.ports.events import SessionEventPublisher
from feedback_agent.ports.extraction import FeedbackExtractor
from feedback_agent.ports.pipeline import VoicePipelineStrategy
from feedback_agent.ports.storage import FeedbackReader, FeedbackWriter

__all__ = [
    "AudioIsolator",
    "ChatClient",
    "FeedbackExtractor",
    "FeedbackReader",
    "FeedbackWriter",
    "SessionEventPublisher",
    "VoiceCleaner",
    "VoicePipelineStrategy",
]
