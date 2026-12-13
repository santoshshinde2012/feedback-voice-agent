"""Process entry for uvicorn. This module is the only factory that builds adapters."""

from fastapi import FastAPI

from feedback_agent.api.app import create_app as create_api
from feedback_agent.bootstrap.config import load_config
from feedback_agent.bootstrap.container import build_container


def create_app() -> FastAPI:
    return create_api(build_container(load_config()))
