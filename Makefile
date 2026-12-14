PYTHON ?= python3
VENV ?= .venv
PORT ?= 7865

.PHONY: setup app check test test-e2e live-agent verify-live help

help:
	@echo "setup        Create the virtualenv, install Python and the web app, build web/dist"
	@echo "app          Serve the studio at http://127.0.0.1:$(PORT)"
	@echo "check        ruff, format, mypy, pytest, and the web tests plus build"
	@echo "test         pytest (offline, no paid API calls)"
	@echo "test-e2e     Real end-to-end suite: Krisp Cloud, OpenAI, WebRTC, SQLite. Uses .env or ENV_FILE."
	@echo "live-agent   Same server, but exit if OPENAI_API_KEY is missing"
	@echo "verify-live  Bounded provider check. Uses .env or ENV_FILE. Prints no secrets."
	@echo "help         Show this list"

setup:
	$(PYTHON) -m venv $(VENV)
	$(VENV)/bin/python -m pip install -c constraints.txt -e ".[dev]"
	cd web && npm ci && npm run build

app:
	$(VENV)/bin/python -m feedback_agent

check: test
	$(VENV)/bin/python -m pip check
	$(VENV)/bin/ruff check .
	$(VENV)/bin/ruff format --check .
	$(VENV)/bin/mypy --strict src tests scripts
	cd web && npm test && npm run build

test:
	$(VENV)/bin/pytest

test-e2e:
	RUN_REAL_E2E=1 $(VENV)/bin/pytest -m e2e tests/test_e2e_real.py -v -s -rA --tb=short --durations=0

live-agent:
	FEEDBACK_AGENT_REQUIRE_LIVE=1 $(VENV)/bin/python -m feedback_agent

verify-live:
	$(VENV)/bin/python -m scripts.verify_live_e2e
