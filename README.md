# Feedback Voice Agent

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![React + TypeScript](https://img.shields.io/badge/React-TypeScript-3178C6?logo=typescript&logoColor=white)](web/package.json)
[![Pipecat](https://img.shields.io/badge/Pipecat-WebRTC-111827)](https://github.com/pipecat-ai/pipecat)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Buy Me A Coffee](https://img.shields.io/badge/Buy%20Me%20A%20Coffee-support-FFDD00?style=flat&logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/santoshshin)

Voice agents break in real rooms: a bystander's voice cuts the agent off, and heavy noise removal can swallow a short answer like "Four." This repo is a working product-feedback voice agent that keeps both problems visible, fixes them with Krisp voice isolation, and turns every call into a structured CSAT report without ever saving audio.

![Voice Studio walkthrough](docs/assets/demo.gif)

**▶ [Watch the real live end-to-end video (`docs/assets/demo-live.mp4`)](docs/assets/demo-live.mp4).** A Live Mic call over real WebRTC, with Krisp Cloud voice isolation and OpenAI Modular answering turn by turn, then the saved 4/5 CSAT report, the Feedback Reports page, and System & Architecture.

*The walkthrough plays the $0 **Noisy Café** call on the Krisp Split Path route. The live transcript and Krisp telemetry update turn by turn, the call is saved as a 4/5 CSAT report, and the Feedback Reports and System & Architecture pages show the full transcript, provider readiness, and budget.*

## What it does (in simple words)

1. **A noisy call comes in.** The browser microphone reaches the agent over Pipecat WebRTC, or the $0 demo plays a scripted noisy call.
2. **Krisp cleans the audio on a split path.** Turn detection (VAD) hears the cleaned audio, so background voices do not interrupt the agent. Speech-to-text hears the original audio, so short answers are not clipped.
3. **An OpenAI pipeline talks back.** Pick **Modular** (STT → LLM → TTS) or **Realtime** (one speech-to-speech session). Both sit behind the same interface.
4. **Only text is stored.** Audio stays in memory for the call. SQLite holds the transcript and the report, never audio bytes.
5. **You get a structured CSAT report.** Score, sentiment, product area, highlights, pain points, action items, follow-up permission, a summary, and call telemetry, with search, stats, and Markdown, JSON, and CSV exports.

## Architecture overview

```mermaid
flowchart LR
    Caller["Browser mic<br/>(WebRTC)"] --> Route["Route processor<br/>raw, isolation, split path"]
    Route -->|cleaned copy| VAD["Silero VAD<br/>turn detection"]
    Route -->|original audio| Pipe{"Voice pipeline"}
    Krisp["Krisp Cloud<br/>or Krisp VIVA"] <--> Route
    Pipe --> Modular["Modular<br/>STT → LLM → TTS"]
    Pipe --> Realtime["Realtime<br/>speech-to-speech"]
    Modular --> Report["Feedback extractor<br/>CSAT report"]
    Realtime --> Report
    Report --> DB[("SQLite<br/>text only")]
    DB --> API["Reports API<br/>search, stats, exports"]
```

The code follows ports and adapters. Arrows point inward, and `tests/test_architecture.py` fails the build if they do not.

| Layer | Folder | Owns |
| --- | --- | --- |
| Domain | `src/feedback_agent/domain/` | Feedback record, transcript turns, telemetry, routes, hearing rules |
| Ports | `src/feedback_agent/ports/` | `AudioIsolator`, `VoiceCleaner`, `VoicePipelineStrategy`, `FeedbackExtractor`, reader and writer protocols |
| Application | `src/feedback_agent/application/` | Demo call, live call, WebRTC offers, query, export |
| Adapters | `src/feedback_agent/adapters/` | Krisp Cloud and VIVA, OpenAI, Pipecat runtime, SQLite, event bus |
| API | `src/feedback_agent/api/` | FastAPI routes, server-sent events, loopback and origin checks, the Studio bundle |
| Bootstrap | `src/feedback_agent/bootstrap/` | Config and the one composition root that wires concrete adapters |

More detail, including the SOLID mapping and the exact Pipecat stage order, is in [docs/architecture.md](docs/architecture.md).

## Modular vs. Realtime pipelines

Both pipelines share the route processor, the VAD, the transcript observer, and the report. Switch with `PIPELINE_MODE` or in the Studio.

| | **Modular** (default) | **Realtime** |
| --- | --- | --- |
| Shape | `OpenAISTTService` → `OpenAILLMService` → `OpenAIRealtimeTTSService` | One `OpenAIRealtimeLLMService` session |
| Who decides a turn ended | Local Silero VAD (on cleaned audio in split path) | Local Silero VAD in split path. Server turn detection is switched off so the two never compete |
| Caller transcript | Per turn from the STT stage | From the session's input transcription |
| Cost | Lowest. Text tokens for the LLM | Higher. Audio tokens cost more than text |
| Debugging | Each stage can be inspected on its own | One opaque speech-to-speech hop |
| Use it when | Cost, control, and a clear transcript matter most | The most natural back-and-forth matters most |

Verified by the real end-to-end suite: both pipelines completed a live WebRTC call through Krisp Cloud, produced caller transcripts, and saved a CSAT 4 report; the Realtime session accepted the split-path settings with server turn detection set to `null`.

## Estimated budget and credits

These are estimates, not a bill. Provider prices change, so check your OpenAI and Krisp plans.

| Path | What you pay for | Estimate |
| --- | --- | --- |
| **$0 demo** | Nothing. No OpenAI or Krisp calls | **$0** |
| **OpenAI Modular** | Transcription, a small chat model, speech synthesis | **About $0.03 to $0.08** per 3-minute call |
| **OpenAI Realtime** | Speech-to-speech audio tokens | Several times the modular pipeline on a talkative 3-minute call |
| **Krisp Cloud** | Krisp's streaming voice-isolation rate | Metered by Krisp |
| **Krisp VIVA (local)** | A Krisp SDK license and your CPU | No per-minute cloud fee |
| **`make test-e2e`** | Two short live calls, speech synthesis for the test caller, a few transcriptions, and Krisp streaming | A few cents of OpenAI usage per run, plus Krisp minutes |

## Quickstart

Requires Python 3.12+ and Node.js.

```bash
make setup      # virtualenv, Python package, web install and build
make app        # Studio at http://127.0.0.1:7865
```

The Studio's **Input mode** switch has two ways to run a call:

| Mode | What happens | Needs |
| --- | --- | --- |
| **Demo** | **Run $0 Demo Call** plays a scripted noisy call (**Noisy Café**, **Open Office**, or **Quiet Checkout**) through the route and pipeline you pick, then saves a report | Nothing |
| **Live Mic** | **Start Live Call** connects your browser microphone over WebRTC to the real pipeline | `OPENAI_API_KEY`, plus a Krisp backend for the Krisp routes |

For live calls, copy the example env file, fill in only what you use, and start the agent:

```bash
cp .env.example .env
make live-agent  # same server as make app, exits if OPENAI_API_KEY is missing
```

All `make` targets:

| Command | What it does |
| --- | --- |
| `make setup` | Create `.venv`, install the package with dev tools, install and build `web/` |
| `make app` | Serve the Studio and API on `PORT` (default 7865) |
| `make live-agent` | Same server, but refuse to start without `OPENAI_API_KEY` |
| `make check` | Offline: pytest, ruff, format check, strict mypy, web tests, web build |
| `make test` | Offline pytest only |
| `make test-e2e` | Real end-to-end suite against Krisp Cloud and OpenAI |
| `make verify-live` | Quick bounded provider check that prints a status table |
| `make help` | List the targets |

## Configuration

Precedence: real environment variables, then `.env`, then `configs/default.yaml`. Secret values are never logged or returned by the API.

| Variable | Used for | Example |
| --- | --- | --- |
| `OPENAI_API_KEY` | Any live call | your OpenAI key |
| `PIPELINE_MODE` | Default pipeline | `modular` or `realtime` |
| `ISOLATION_ROUTE` | Default route | `raw`, `krisp_isolation`, `krisp_split_path` |
| `KRISP_BACKEND` | Who cleans audio on a live Krisp route | `deterministic` ($0 demo), `cloud`, `viva` |
| `KRISP_API_KEY` | Krisp Cloud | from the Krisp developer portal |
| `KRISP_VIVA_API_KEY` / `KRISP_VIVA_FILTER_MODEL_PATH` | Krisp VIVA local SDK | SDK key / path to a `.kef` model |
| `OPENAI_STT_MODEL`, `OPENAI_LLM_MODEL`, `OPENAI_TTS_MODEL`, `OPENAI_TTS_VOICE`, `OPENAI_REALTIME_MODEL` | Model overrides | see `.env.example` |
| `HOST` / `PORT` / `SQLITE_PATH` | Bind address and database file | `127.0.0.1` / `7865` / `data/feedback.db` |
| `LOG_FORMAT` | `text` or `json` logs, both redacted | `json` |
| `FEEDBACK_AGENT_CORS_ORIGINS` | Extra browser origins, blank for same-origin only | blank |
| `ENV_FILE` | Point `make test-e2e` or `make verify-live` at an env file outside the repo | `/path/to/.env` |

Krisp and Pipecat setup notes are in [docs/live-setup.md](docs/live-setup.md).

## Testing and real end-to-end verification

| Command | Calls paid APIs | What it proves |
| --- | --- | --- |
| `make check` | No | Unit, contract, architecture, API, and $0 demo tests across all routes; offline Pipecat assembly; ruff; strict mypy; web tests and build |
| `make test-e2e` | Yes | The whole use case against real providers (below) |
| `make verify-live` | Yes | A short status table for each provider, useful before a demo |

`make check` stays fast and offline: tests marked `e2e` are deselected by default.

`make test-e2e` reads keys from `.env` (or `ENV_FILE`), starts the real server on a free loopback port with a temporary SQLite file, and stops only that server when it is done. It fails, rather than skips, when a key is missing. It runs:

| Test | What is real |
| --- | --- |
| Server lifecycle | `/api/health`, `/api/ready`, `/api/config` (`live_ready`, no secret in the body), security headers, Studio HTML |
| Krisp Cloud isolation | Spoken audio mixed with a bystander and room noise, streamed to Krisp Cloud; room noise must drop sharply while the caller stays |
| OpenAI Modular | The Krisp-cleaned speech goes through OpenAI STT, the agent's LLM reply, and the feedback extractor; the report must say CSAT 4 and mention the login freeze |
| OpenAI Realtime | A real Realtime session accepts the repo's split-path settings, with server turn detection off |
| Full call, both pipelines | A real WebRTC client calls the running server: audio → Krisp split path → Modular or Realtime → SSE `done` → SQLite with zero audio bytes → report, Markdown, JSON, CSV, search, and stats |
| $0 demo over HTTP | A demo call streams its events over SSE and saves a report |
| Guardrails | Empty or malformed WebRTC offers return 400 and create nothing; cross-origin, cross-site, and non-loopback requests return 403 |
| Log hygiene | The server log contains no secret value |

A full run takes about two minutes.

## Project structure

```
src/feedback_agent/
  domain/          records, routes, hearing rules (no I/O)
  ports/           protocols the use cases depend on
  application/     demo call, live call, offers, query, export
  adapters/        Krisp, OpenAI, Pipecat runtime, SQLite, event bus
  api/             FastAPI routers, security, the Studio bundle
  bootstrap/       config and the composition root
web/               React and TypeScript Studio (Vite)
configs/           default.yaml
docs/              architecture, live setup, demo GIF
scripts/           verify_live_e2e.py
tests/             offline suite, plus test_e2e_real.py for real providers
```

## Privacy guarantees

- **No audio on disk.** Frames live in memory for the call only. The SQLite schema has no audio column, and the save path refuses any record with an audio key (`pcm16`, `audio`, `wav`, and similar).
- **Checked for real.** The end-to-end suite opens the SQLite file after live calls and confirms every stored value is text or a number, with no binary data.
- **Keys stay on the server.** The Krisp master key only mints a short-lived session token. The browser never receives a provider key, and logs redact secret values.
- **Local by default.** The Studio binds to loopback. Control routes reject non-loopback hosts and cross-site browser requests.
- **Failover is recorded.** If Krisp is slow or unavailable, the call continues on raw audio and the report sets `failover_to_raw` with a reason.

## Docker

```bash
docker compose up --build
```

The image builds the web bundle and runs the API as a non-root user with SQLite on a volume. `GET /api/health` is the liveness probe and `GET /api/ready` returns 503 when SQLite does not answer.

## License

MIT. See [LICENSE](LICENSE).
