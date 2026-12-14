# Feedback Voice Agent

Collect product feedback in a browser call and turn the conversation into a searchable customer satisfaction (CSAT) report. The Studio combines a React client, a FastAPI server, Pipecat WebRTC, and SQLite. Live calls use OpenAI, with optional Krisp voice isolation.

**Deployment scope** — Run one server process on a trusted workstation. Anyone with access to the local control API can read reports and start calls that incur provider charges. The application has no user accounts or tenant isolation. Keep the listener private.

[Studio guide](docs/README.md) · [Live setup](docs/live-setup.md) · [API](docs/api.md) · [Operations](docs/operations.md) · [Architecture](docs/architecture.md) · [Testing](docs/testing.md) · [License](LICENSE)

## Run your first call

Use Python 3.12, Node.js 22.14+ with npm, and Make. Run these commands from the repository root in a POSIX shell.

```bash
make setup PYTHON=python3.12
make app
```

1. Open [Voice Studio](http://127.0.0.1:7865/). Select **$0 Demo**, **Modular** and **Krisp Split Path**. On phones, expand the settings below **Input mode** to change the pipeline or route.
2. Select **Run $0 Demo Call**. The default Noisy Café scenario uses scripted turns and simulated audio telemetry. It needs no microphone, provider keys, or paid requests.
3. Wait for **Saved** and select **View report**. The login session should show **4/5** in [Feedback Reports](http://127.0.0.1:7865/reports). Review the transcript, highlights, pain points, proposed actions and follow-up permission.
4. Try **Raw Mic** or **Krisp Isolation** with the same scenario to compare how each route handles interruptions and short answers.

**End** stops demo playback in the browser. The server can finish the script and save the report. In live mode, **End** disconnects the microphone and waits for the report. A live call needs transcribed caller speech to produce a report.

[Watch the current scripted walkthrough](docs/assets/demo.gif) · [Recorded WebRTC call in an earlier Studio layout](docs/assets/demo-live.mp4)

## Choose an audio route

Voice activity detection (VAD) determines when a speaker has the floor. The audio used for turn detection can differ from the audio sent to the speech model.

| Route | Turn detection | Speech model input | Tradeoff |
| --- | --- | --- | --- |
| Raw Mic | Original | Original | No Krisp dependency. Background speech can interrupt the agent. |
| Krisp Isolation | Cleaned | Cleaned | Reduces background speech in both paths. Cleaning can suppress short answers. |
| Krisp Split Path (default) | Cleaned | Original | Preserves the original speech signal. Bystander speech can reach the model and transcript. |

If cleaning falls behind or fails, the runner can pass original audio through. A sustained fallback sets `telemetry.failover_to_raw` in the saved report. Choose a quiet location when a conversation must stay private.

## Enable live calls

Create a local configuration file once. Keep an existing `.env` intact.

```bash
test -e .env || cp .env.example .env
```

Set `OPENAI_API_KEY` in `.env` and choose a route. Use `ISOLATION_ROUTE=raw` to start with OpenAI alone. For the default split path, also set `KRISP_BACKEND=cloud` and `KRISP_API_KEY`, or follow the [local VIVA instructions](docs/live-setup.md#local-viva).

Stop any server using the same port and run `make live-agent`. Select **Live Mic**, start the call and allow microphone access. Live calls and provider verification can incur charges. **OpenAI key set** indicates that a key is present. It does not verify credentials, model access or network connectivity.

| Pipeline | Live processing |
| --- | --- |
| Modular (default) | Separate speech recognition, language model, and speech synthesis stages |
| Realtime | A speech-to-speech session with input transcription for the report |

On completion the server extracts a report from the transcript. If extraction fails, local rules can generate a fallback report. Review generated scores and follow-up permission against the transcript before acting on them.

## Configuration

Process environment variables take precedence over `.env`, then [YAML defaults](configs/default.yaml). Restart the server after a configuration change. See [`.env.example`](.env.example) for model, voice, logging, and request-limit settings.

| Setting | Default | Purpose |
| --- | --- | --- |
| `HOST`, `PORT` | `127.0.0.1`, `7865` | Native HTTP listener |
| `SQLITE_PATH` | `data/feedback.db` | Persistent report database |
| `PIPELINE_MODE` | `modular` | `modular` or `realtime` |
| `ISOLATION_ROUTE` | `krisp_split_path` | `raw`, `krisp_isolation`, or `krisp_split_path` |
| `KRISP_BACKEND` | `deterministic` | The demo always uses simulation. Live isolation requires `cloud` or `viva`. |
| `DEMO_PACE_MS` | `280` | Delay between scripted steps |
| `LOG_FORMAT` | `text` | `text` or `json` |

## Operate the service

The native server is the simplest way to test microphone calls. For a containerized Studio and API, run `docker compose up --build`. Compose publishes the HTTP port on loopback and persists SQLite in the `feedback-data` volume. WebRTC media connectivity depends on the host network. Verify it separately before using the container for live interviews.

```bash
curl -fsS http://127.0.0.1:7865/api/health
curl -fsS http://127.0.0.1:7865/api/ready
```

Health checks whether the process responds. Readiness checks local storage and returns HTTP 503 on failure. Neither endpoint makes a paid provider request.

**Data handling** — The application processes audio in memory. Live audio goes to OpenAI and, when enabled, Krisp Cloud. SQLite retains transcripts, reports, and telemetry until the operator removes them. Exports and backups can contain personal information. See the [operations guide](docs/operations.md) for storage protection, backup, recovery, and deployment boundaries.

## Use the API

This example writes one simulated report and returns it in the response.

```bash
curl -fsS http://127.0.0.1:7865/api/demo/sessions \
  -H 'Content-Type: application/json' \
  -d '{"route":"krisp_split_path","pipeline":"modular","scenario_id":"noisy_cafe","pace_ms":0,"wait":true}'
```

| Request | Result |
| --- | --- |
| `GET /api/feedback?q=login` | Recent matching sessions. Filter by `route`, `pipeline`, or `sentiment`. |
| `GET /api/feedback/{session_id}` | Full saved report and transcript |
| `GET /api/feedback/stats` | Totals across all saved sessions |
| `GET /api/feedback/{session_id}/export.md` or `export.json` | One report in Markdown or JSON |
| `GET /api/sessions/export.csv` | Up to 200 filtered reports |

The [OpenAPI schema](http://127.0.0.1:7865/openapi.json) includes signaling and event-stream endpoints. Error responses include a `request_id` for matching the request to server logs.

## Test and contribute

| Command | Provider usage | Coverage |
| --- | --- | --- |
| `make check` | None | Python tests, architecture rules, lint, formatting, strict types, frontend tests, and production build |
| `make test` | None | Python suite, including all 18 scripted scenario, route, and pipeline combinations |
| `make verify-live` | Metered | Bounded OpenAI and Krisp Cloud checks |
| `make test-e2e` | Metered | Live WebRTC calls with generated speech, both pipelines, isolation, reporting, and exports on a temporary server and database |

The metered commands read credentials from `.env` or `ENV_FILE`. See the [testing guide](docs/testing.md) for prerequisites, skipped checks and manual microphone verification. Run `make help` for all targets.

## License and support

Released under the [MIT License](LICENSE). [Support the project on Buy Me a Coffee](https://buymeacoffee.com/santoshshin).
