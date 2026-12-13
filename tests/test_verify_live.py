"""The live verifier never prints secrets and skips providers that are not configured."""

from pathlib import Path

import pytest
from scripts.verify_live_e2e import (
    StepResult,
    _load_env,
    exit_code,
    format_table,
    main,
    redact,
    setting,
    wav_bytes,
)


def test_redact_removes_secret_values() -> None:
    secret = "sk-live-verify-secret"
    assert secret not in redact(f"failed with {secret}", [secret])
    assert "[redacted]" in redact(f"failed with {secret}", [secret])


def test_exit_code_ignores_skips() -> None:
    assert exit_code([StepResult("a", "SKIPPED", 0, ""), StepResult("b", "PASS", 0.1, "ok")]) == 0
    assert exit_code([StepResult("a", "FAIL", 0.2, "no")]) == 1


def test_wav_bytes_stay_in_memory() -> None:
    payload = wav_bytes(b"\x00\x00" * 16, 16000)
    assert payload.startswith(b"RIFF")
    assert b"pcm16" not in payload


def test_table_has_no_secret(capsys: object) -> None:
    del capsys
    text = format_table([StepResult("openai_modular", "SKIPPED", 0, "no OPENAI_API_KEY")])
    assert "SKIPPED" in text
    assert "sk-" not in text


def test_empty_model_vars_fall_back_to_defaults(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    for name in (
        "OPENAI_API_KEY",
        "KRISP_API_KEY",
        "OPENAI_STT_MODEL",
        "OPENAI_LLM_MODEL",
        "OPENAI_TTS_VOICE",
        "OPENAI_REALTIME_MODEL",
        "KRISP_CLOUD_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)
    env_file = tmp_path / "providers.env"
    env_file.write_text(
        "OPENAI_API_KEY=present-openai\n"
        "KRISP_API_KEY=present-krisp\n"
        "OPENAI_STT_MODEL=\n"
        "OPENAI_LLM_MODEL=\n"
        "OPENAI_TTS_VOICE=\n"
        "OPENAI_REALTIME_MODEL=\n"
        "KRISP_CLOUD_MODEL=\n",
        encoding="utf-8",
    )
    loaded = _load_env(env_file)
    assert loaded["OPENAI_API_KEY"] == "present-openai"
    assert loaded["KRISP_API_KEY"] == "present-krisp"
    assert loaded["OPENAI_STT_MODEL"] == ""
    assert setting(loaded, "OPENAI_STT_MODEL", "gpt-4o-mini-transcribe") == "gpt-4o-mini-transcribe"
    assert setting(loaded, "OPENAI_LLM_MODEL", "gpt-4o-mini") == "gpt-4o-mini"
    assert setting(loaded, "OPENAI_TTS_VOICE", "alloy") == "alloy"
    assert setting(loaded, "OPENAI_REALTIME_MODEL", "gpt-realtime-2.1") == "gpt-realtime-2.1"
    assert setting(loaded, "KRISP_CLOUD_MODEL", "VIVA-tel") == "VIVA-tel"


def test_main_skips_when_keys_are_absent(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("KRISP_API_KEY", raising=False)
    monkeypatch.setenv("VERIFY_BASE_URL", "http://127.0.0.1:9")

    def _noop(*_args: object, **_kwargs: object) -> bool:
        return False

    monkeypatch.setattr("scripts.verify_live_e2e.load_dotenv", _noop)
    code = main([])
    output = capsys.readouterr().out
    assert code == 0
    assert output.count("SKIPPED") >= 3
    assert "sk-" not in output
