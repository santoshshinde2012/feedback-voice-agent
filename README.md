# Feedback Voice Agent

Turn a browser interview into a searchable product feedback report. Review the customer satisfaction (CSAT) score, pain points, and permission to follow up alongside the transcript.

[Quick start](#quick-start) · [Live calls](#live-calls) · [API](#reports-and-api) · [Architecture](docs/architecture.md) · [Operations](docs/operations.md) · [Testing](docs/testing.md)

![Voice Studio captures a fingerprint login issue during a live call and saves a mobile banking report with a score of 4/5, mixed sentiment, and permission to follow up.](docs/assets/demo-live.gif)

[Full video with captions (1 min 49 sec)](docs/assets/demo-live.mp4) · [Free demo GIF](docs/assets/demo.gif)

This live test uses OpenAI, Krisp Cloud, and AI-generated voices. The report captures a fingerprint login freeze and a **4/5** rating. The transcript confirms that the caller agreed to an email about the login issue.

## Quick start

Try the **$0 Demo** without a microphone, API keys, or provider charges. Setup downloads dependencies. The demo runs locally with scripted conversations and simulated audio processing.

Use Python 3.12, Node.js 22.14 or later with npm, and Make. From the repository root, run these commands in a POSIX shell.

```bash
make setup PYTHON=python3.12
make app
```

1. Open [Voice Studio](http://127.0.0.1:7865/) and choose **$0 Demo**. Keep **Modular** and **Krisp Split Path** selected.
2. Select **Run $0 Demo Call** to start **Noisy Café**. Wait for **Saved**.
3. Select **View report**, then **Show transcript**. Look for the **4/5** score, the fingerprint login issue, and the highlighted background speech.
4. Repeat the call with **Raw Mic** or **Krisp Isolation**. Compare which routes let a bystander interrupt the agent and which keep the caller’s one-word answer, “Four.”

In demo mode, **End** stops playback in the browser. The server can still finish the script and save a report. The [Studio guide](docs/README.md) covers all three scenarios, mobile controls, and [expected results by route](docs/README.md#compare-audio-routes).

**Docker Compose** also runs the Studio at the same URL. Use `docker compose up --build --wait` to start it. Reports persist in the `feedback-data` volume. For microphone calls, start with the native server or [verify WebRTC connectivity in Docker](docs/operations.md#docker-compose).

## Live calls

**Live calls can incur provider charges.** Keep the server on a trusted workstation. Anyone with control API access can read reports and start calls. The app has no user accounts or tenant isolation.

Stop the demo server. Create a private configuration file if you don’t already have one.

```bash
umask 077
test -e .env || cp .env.example .env
```

Set `OPENAI_API_KEY` in `.env`. Keep credentials on the server and out of version control.

| To run | Set in `.env` |
| --- | --- |
| A first call with OpenAI alone | `ISOLATION_ROUTE=raw` |
| The route shown in the live demo | `ISOLATION_ROUTE=krisp_split_path`, `KRISP_BACKEND=cloud`, and `KRISP_API_KEY` |
| Voice isolation on the workstation | Follow the [Krisp VIVA setup](docs/live-setup.md#local-viva) for the SDK, license, and model |

```bash
make live-agent
```

In [Voice Studio](http://127.0.0.1:7865/), select **Live Mic**, choose **Start Live Call**, and allow microphone access. Wait for the greeting, describe a product experience, and answer the agent’s questions. Once your final answer appears, select **End** and wait for **Saved**. A report requires at least one transcribed caller turn.

**OpenAI key set** indicates that a key is present. Use the [provider checks](docs/testing.md#provider-checks) to verify access or the [troubleshooting guide](docs/live-setup.md#troubleshoot-a-call) if the call fails.

### Choose a pipeline and audio route

The **Modular** pipeline uses separate stages for speech recognition, text generation, and speech synthesis. **OpenAI Realtime** uses a speech-to-speech session. Both produce the same report format.

The audio route controls what the turn detector and the speech model hear. You can change it independently of the pipeline between calls.

| Route | Turn detection | Speech model | What to expect |
| --- | --- | --- | --- |
| Raw Mic | Original | Original | Background speech can interrupt the agent. |
| Krisp Isolation | Cleaned | Cleaned | Cleaning can suppress bystanders and short answers. |
| Krisp Split Path (default) | Cleaned | Original | Short answers reach the model, along with any background speech. |

If cleaning stalls or fails, the server can pass through original audio. A lasting switch sets `telemetry.failover_to_raw` in the report. See [audio routing and fallback](docs/architecture.md#audio-routing).

## Reports and API

Open [Feedback Reports](http://127.0.0.1:7865/reports) to search transcripts and summaries, filter by route, pipeline, or sentiment, and export results. Check generated scores and follow-up actions against the caller’s words before acting on them.

To try the API, run this command in a second terminal. It saves one scripted report and returns the result as JSON.

```bash
curl -fsS http://127.0.0.1:7865/api/demo/sessions \
  -H 'Content-Type: application/json' \
  -d '{"route":"krisp_split_path","pipeline":"modular","scenario_id":"noisy_cafe","pace_ms":0,"wait":true}'
```

| Request | Result |
| --- | --- |
| `GET /api/feedback?q=login` | Matching sessions |
| `GET /api/feedback/{session_id}` | Saved report, transcript, and audio metrics |
| `GET /api/feedback/{session_id}/export.md` | Markdown report. Use `export.json` for JSON. |
| `GET /api/sessions/export.csv` | Up to 200 matching reports |
| `GET /api/feedback/stats` | Totals across live and scripted calls |

See the [API reference](docs/api.md) for filters, events, WebRTC signaling, and errors, or open the [OpenAPI schema](http://127.0.0.1:7865/openapi.json) on the running server.

## Deployment and privacy

The React Studio connects to a FastAPI server. Pipecat handles WebRTC calls, and SQLite stores the results. Run **one server process** on loopback. Call reservations, active connections, and event history live in that process.

- **Audio** stays in memory in the app. Live calls send audio and transcript text to OpenAI. Krisp Cloud also receives audio when enabled. We recorded the demo video separately.
- **Reports** persist in `data/feedback.db` by default. Protect transcripts, exports, and backups. See [backup and recovery](docs/operations.md#back-up-and-restore-reports).
- **Configuration** comes from process variables, then `.env`, then [YAML defaults](configs/default.yaml). Restart after changes. The [configuration template](.env.example) lists model, voice, storage, and rate-limit settings.

Check the process and database without contacting providers.

```bash
curl -fsS http://127.0.0.1:7865/api/health
curl -fsS http://127.0.0.1:7865/api/ready
```

Health checks that the process responds. Readiness checks SQLite and returns HTTP 503 if storage is unavailable. See the [operations guide](docs/operations.md#readiness-and-failure-handling) for recovery steps.

## Development and testing

| Command | Provider usage | Coverage |
| --- | --- | --- |
| `make test` | None | Python tests, including all 18 scripted scenario, route, and pipeline combinations |
| `make check` | None | Python and frontend tests, dependency checks, lint, formatting, strict types, and production build |
| `make verify-live` | Metered | Individual OpenAI and Krisp Cloud checks |
| `make test-e2e` | Metered | WebRTC calls with generated speech, both pipelines, isolation, reports, and exports on a temporary server and database |

The metered commands read credentials from `.env` or `ENV_FILE`. Review the [testing guide](docs/testing.md) before running them. For changes to providers or storage, see the [architecture and dependency rules](docs/architecture.md#applying-solid-when-making-changes).

## License and support

[MIT License](LICENSE) · [Support the project on Buy Me a Coffee](https://buymeacoffee.com/santoshshin)
