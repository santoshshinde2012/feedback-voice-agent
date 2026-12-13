"""Secrets stay out of logs and config views. Audio stays out of the database file."""

import logging
from pathlib import Path

import pytest

from feedback_agent.adapters.events.memory_bus import MemoryEventBus
from feedback_agent.adapters.extractors.rule_based import RuleBasedFeedbackExtractor
from feedback_agent.adapters.isolators.deterministic import DeterministicVoiceCleaner
from feedback_agent.adapters.isolators.registry import IsolatorRegistry
from feedback_agent.adapters.pipelines.registry import PipelineRegistry
from feedback_agent.adapters.pipelines.scripted import ScriptedVoicePipeline
from feedback_agent.adapters.storage.sqlite import SqliteFeedbackRepository
from feedback_agent.application.demo_call import DemoFeedbackUseCase
from feedback_agent.application.scenario import AGENT_REPLIES
from feedback_agent.bootstrap.config import AppConfig, load_config
from feedback_agent.bootstrap.logging import configure_logging
from feedback_agent.domain.enums import IsolationRoute, KrispBackend, VoicePipelineMode


async def test_sqlite_file_has_no_audio_bytes(tmp_path: Path) -> None:
    store = SqliteFeedbackRepository(tmp_path / "feedback.db")
    isolators = IsolatorRegistry()
    isolators.register_cleaner(KrispBackend.DETERMINISTIC, DeterministicVoiceCleaner)
    pipelines = PipelineRegistry()
    pipelines.register(
        VoicePipelineMode.MODULAR,
        lambda: ScriptedVoicePipeline(VoicePipelineMode.MODULAR, AGENT_REPLIES),
    )
    use_case = DemoFeedbackUseCase(
        isolators=isolators,
        pipelines=pipelines,
        extractor=RuleBasedFeedbackExtractor(),
        writer=store,
        publisher=MemoryEventBus(),
    )
    await use_case.run(route=IsolationRoute.RAW, pipeline_mode=VoicePipelineMode.MODULAR, pace_ms=0)
    blob = (tmp_path / "feedback.db").read_bytes()
    assert b"pcm16" not in blob
    assert b"RIFF" not in blob
    assert b"FOUR." not in blob or b"Four." in blob


def test_config_public_view_hides_the_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "sk-test-config-secret-value"
    monkeypatch.setenv("OPENAI_API_KEY", secret)
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "feedback.db"))
    config = load_config(tmp_path / "missing.yaml")
    rendered = repr(config)
    assert secret not in rendered
    assert config.openai_configured is True
    assert config.secret(config.openai_api_key) == secret


def test_log_filter_redacts_a_key(caplog: pytest.LogCaptureFixture) -> None:
    configure_logging()
    secret = "sk-test-log-secret-value"
    with caplog.at_level(logging.INFO):
        logging.getLogger("feedback.test").info("calling with %s", secret)
    assert secret not in caplog.text
    assert "[redacted]" in caplog.text


def test_defaults_are_local_and_deterministic() -> None:
    config = AppConfig()
    assert config.host == "127.0.0.1"
    assert config.port == 7865
    assert config.krisp_backend is KrispBackend.DETERMINISTIC
    assert config.default_pipeline is VoicePipelineMode.MODULAR
    assert config.default_route is IsolationRoute.KRISP_SPLIT_PATH
    assert config.openai_configured is False
