"""Start the studio on loopback."""

import logging
import os
import sys

import uvicorn

from feedback_agent.adapters.tls import ensure_ssl_cert_file
from feedback_agent.bootstrap.config import load_config
from feedback_agent.observability import configure_logging


def main() -> None:
    # New SQLite files, WAL sidecars and directories contain private feedback.
    os.umask(0o077)
    ensure_ssl_cert_file()
    config = load_config()
    configure_logging()
    # Pipecat's default Loguru sink can include transcripts and provider payloads.
    # Disable it before importing any runtime adapters. The application logs status.
    os.environ["LOGURU_AUTOINIT"] = "false"
    if config.require_live and not config.openai_configured:
        logging.getLogger(__name__).error("live agent requires OPENAI_API_KEY")
        sys.exit(2)
    logging.getLogger(__name__).info(
        "feedback studio on %s:%s openai=%s krisp_cloud=%s krisp_viva=%s",
        config.host,
        config.port,
        config.openai_configured,
        config.krisp_cloud_configured,
        config.krisp_viva_configured,
    )
    uvicorn.run(
        "feedback_agent.bootstrap.server:create_app",
        factory=True,
        host=config.host,
        port=config.port,
        log_level="info",
        log_config=None,
        access_log=False,
        proxy_headers=False,
        timeout_graceful_shutdown=20,
    )


if __name__ == "__main__":
    main()
