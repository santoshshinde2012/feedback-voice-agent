"""Start the studio on loopback."""

import logging
import sys

import uvicorn

from feedback_agent.adapters.tls import ensure_ssl_cert_file
from feedback_agent.bootstrap.config import load_config
from feedback_agent.observability import configure_logging


def main() -> None:
    ensure_ssl_cert_file()
    configure_logging()
    config = load_config()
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
    )


if __name__ == "__main__":
    main()
