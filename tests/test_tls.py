"""certifi is the CA bundle websockets use on macOS Python 3.12."""

import os
import ssl
from pathlib import Path

import certifi
import pytest
from scripts.verify_live_e2e import _load_env

from feedback_agent.adapters.tls import default_ssl_context, ensure_ssl_cert_file


def test_default_ssl_context_trusts_certifi() -> None:
    context = default_ssl_context()
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
    bundle = certifi.where()
    assert Path(bundle).is_file()
    loaded = context.get_ca_certs()
    assert loaded


def test_ensure_ssl_cert_file_sets_a_missing_bundle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    ensure_ssl_cert_file()
    assert os.environ["SSL_CERT_FILE"] == certifi.where()


def test_ensure_ssl_cert_file_keeps_an_explicit_bundle(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    chosen = tmp_path / "custom-ca.pem"
    chosen.write_text("not-used\n", encoding="utf-8")
    monkeypatch.setenv("SSL_CERT_FILE", str(chosen))
    ensure_ssl_cert_file()
    assert os.environ["SSL_CERT_FILE"] == str(chosen)


def test_explicit_env_file_overrides_a_stale_shell(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "stale-shell")
    monkeypatch.setenv("KRISP_API_KEY", "stale-krisp")
    env_file = tmp_path / "providers.env"
    env_file.write_text(
        "OPENAI_API_KEY=from-file\nKRISP_API_KEY=from-file-krisp\n",
        encoding="utf-8",
    )
    loaded = _load_env(env_file)
    assert loaded["OPENAI_API_KEY"] == "from-file"
    assert loaded["KRISP_API_KEY"] == "from-file-krisp"


def test_default_dotenv_does_not_override_the_shell(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "keep-shell")
    monkeypatch.setenv("KRISP_API_KEY", "keep-krisp")
    loaded = _load_env(None)
    assert loaded["OPENAI_API_KEY"] == "keep-shell"
    assert loaded["KRISP_API_KEY"] == "keep-krisp"
