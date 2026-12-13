PYTHON ?= python3
VENV ?= .venv
PORT ?= 7865

.PHONY: setup app check test live-agent verify-live help

help:
	@echo "setup        Create the virtualenv, install Python and the web app, build web/dist"
	@echo "app          Serve the studio at http://127.0.0.1:$(PORT)"
	@echo "check        ruff, format, mypy, pytest, and the web tests plus build"
	@echo "test         pytest"
	@echo "live-agent   Same server, but exit if OPENAI_API_KEY is missing"
	@echo "verify-live  Bounded provider check. Uses .env or ENV_FILE. Prints no secrets."
	@echo "help         Show this list"

setup:
	$(PYTHON) -m venv $(VENV)
	$(VENV)/bin/pip install --upgrade pip
	$(VENV)/bin/pip install -e ".[dev]"
	cd web && npm install && npm run build

app:
	$(VENV)/bin/python -m feedback_agent

check: test
	$(VENV)/bin/ruff check .
	$(VENV)/bin/ruff format --check .
	$(VENV)/bin/mypy --strict src tests scripts
	cd web && npm test && npm run build

test:
	$(VENV)/bin/pytest

live-agent:
	FEEDBACK_AGENT_REQUIRE_LIVE=1 $(VENV)/bin/python -m feedback_agent

verify-live:
	$(VENV)/bin/python -m scripts.verify_live_e2e
