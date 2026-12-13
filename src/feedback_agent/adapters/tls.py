"""CA bundle for websockets on macOS Python, where the default store is empty."""

import os
import ssl

import certifi


def default_ssl_context() -> ssl.SSLContext:
    """Trust the certifi CA bundle. websockets otherwise calls create_default_context()."""
    return ssl.create_default_context(cafile=certifi.where())


def ensure_ssl_cert_file() -> None:
    """Point SSL_CERT_FILE at certifi when the process has not chosen a bundle.

    Pipecat opens its own OpenAI Realtime socket and does not take an SSL context.
    Libraries that call ssl.create_default_context() honor SSL_CERT_FILE.
    """
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
