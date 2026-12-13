"""The live verifier never prints secrets and skips providers that are not configured."""

import pytest
from scripts.verify_live_e2e import StepResult, exit_code, format_table, main, redact, wav_bytes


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
