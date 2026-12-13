# Feedback voice agent

[![Buy Me A Coffee](https://img.shields.io/badge/Buy%20Me%20A%20Coffee-support-FFDD00?style=flat&logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/santoshshin)

A local voice agent that runs a product-feedback call, then writes a structured report. You can try the whole call for **$0**, with no API keys. When you add keys, the same studio places a live microphone call through [Pipecat](https://github.com/pipecat-ai/pipecat) WebRTC.

![Voice Studio walkthrough](docs/assets/demo.gif)

The caller talks about a product. The agent asks what is working, what hurts, a 1–5 score, and whether a follow-up is allowed. Background voices in the room are the hard part: they can interrupt the agent, and aggressive noise removal can clip a short answer like “Four.” This repo keeps both problems visible, and lets you switch how audio is routed.

## What you can run

| Mode | What it does |
| --- | --- |
| **$0 demo** | Plays one noisy feedback call on your machine. No OpenAI call. No Krisp call. |
| **Live WebRTC** | Browser microphone to a Pipecat `SmallWebRTCTransport` pipeline. Needs `OPENAI_API_KEY`. |

Both modes use the same feedback record: score, sentiment, product area, highlights, pain points, action items, follow-up flag, summary, the route, the pipeline, telemetry, and the transcript. **Raw audio is never written to disk.**

## Two OpenAI pipelines, one interface

`VoicePipelineStrategy` is the switch. Config, `.env`, and the studio all set the same enum.

| Pipeline | Code | When to use it |
| --- | --- | --- |
| **STT + LLM + TTS** (default) | `VoicePipelineMode.MODULAR` | Lowest cost. You can see transcription, the reply, and speech as separate stages. |
| **Realtime API** | `VoicePipelineMode.REALTIME` | Lowest latency. One speech-to-speech model hears the caller and talks back. |

The modular path is Pipecat’s `OpenAISTTService`, `OpenAILLMService`, and `OpenAIRealtimeTTSService` (text in, speech out). The realtime path is `OpenAIRealtimeLLMService`. The deprecated HTTP TTS client is not used.

The $0 demo does not call either API. It still records which pipeline you picked, and the Architecture page shows the stage list that a live call would assemble.

## Three isolation routes, one interface

`AudioIsolator` decides what voice activity detection (VAD) hears and what speech-to-text (STT) hears.

| Route | VAD | STT | What you should notice in the demo |
| --- | --- | --- | --- |
| **Raw** | Original audio | Original audio | Bystander words stay in the transcript and can cut the agent off (false barge-in). Short answers stay. |
| **Krisp Isolation** | Cleaned audio | The same cleaned audio | Background voices are gone, so they do not barge in. A short “Four.” can be clipped. |
| **Krisp Split Path** | Cleaned audio | Original audio | Background voices do not barge in. Short answers are not clipped. Bystander words can still show up in the transcript, marked as leaked. |

Krisp itself has two adapters behind that route:

- **Krisp Cloud** — session token from `KRISP_API_KEY`, then the voice-isolation websocket. The master key is not sent to the browser.
- **Krisp VIVA** — local SDK via Pipecat’s `KrispVivaFilter`, using `KRISP_VIVA_FILTER_MODEL_PATH` and `KRISP_VIVA_API_KEY`.
- **Deterministic** — the $0 cleaner. It needs no key. Live Krisp routes refuse to start on this backend.

New cleaners and new pipelines register in the composition root. Use cases do not grow a new `if` for each vendor.

## SOLID, by module

| Principle | Where it shows up |
| --- | --- |
| **S** Single responsibility | `domain/` models and hearing rules. `ports/` protocols. `adapters/` Krisp, OpenAI, SQLite, Pipecat. `application/` use cases. `api/` HTTP. `bootstrap/` wiring. |
| **O** Open/closed | `IsolatorRegistry` and `PipelineRegistry`. Add a factory; do not edit `DemoFeedbackUseCase` or the route handlers. |
| **L** Liskov | `tests/test_isolator_contract.py`, `test_extractor_contract.py`, `test_pipeline_contract.py`, `test_repository_contract.py`. Every implementation of a port passes the same checks. |
| **I** Interface segregation | `FeedbackReader` and `FeedbackWriter` are separate. `StudioSnapshot` and `HttpPolicy` split the settings the HTTP layer may see. `AudioIsolator`, `VoiceCleaner`, `VoicePipelineStrategy`, `FeedbackExtractor`, `SessionEventPublisher`, and `ChatClient` each do one job. |
| **D** Dependency inversion | Use cases take ports. `tests/test_architecture.py` fails if `domain/`, `ports/`, `application/`, or `api/` import a layer they do not own. Only `bootstrap/` wires concrete adapters. |

`docs/architecture.md` draws the same split.

## Budget

Figures for OpenAI are rough per-call estimates for about three minutes, not a bill. Krisp prices come from Krisp.

| Path | What you pay | Rough 3-minute call |
| --- | --- | --- |
| **$0 demo** | Nothing. No OpenAI calls and no Krisp calls. | **$0** |
| **Krisp Cloud** | Krisp’s streaming voice-isolation rate, plus any OpenAI usage. | Metered by Krisp. The demo cleaner does not call Krisp. |
| **Krisp VIVA (local)** | A Krisp SDK license and CPU on your machine. | No Krisp per-minute cloud fee. |
| **OpenAI STT + LLM + TTS** | Transcription, a small chat model, and speech synthesis. | **About $0.03–$0.08** |
| **OpenAI Realtime** | Speech-to-speech audio tokens. | Higher than the modular pipeline, often several times as much, because audio tokens cost more than text. |

## $0 quick start

```bash
make setup
make app
```

Open `http://127.0.0.1:7865`. The studio is a 12-column widget grid. Pick Krisp Split Path, Krisp Isolation, or Raw Mic, then Modular STT→LLM→TTS or OpenAI Realtime. Press **Run $0 Demo Call**, or a scenario chip. **Noisy Café**, **Open Office**, and **Quiet Checkout** are three different scripts. The chip does not change the audio route you already picked. The transcript highlights leaked background words, false barge-ins, and clipped words. Open **Feedback Reports** to see the KPI strip move as those calls differ, and download Markdown, JSON, or a filtered CSV. A dark theme toggle sits at the bottom of the sidebar.

You do not need a `.env` file for this path. `configs/default.yaml` already selects the deterministic cleaner and the modular pipeline.

Reports land in `data/feedback.db` (git-ignored).

## Live providers

Copy `.env.example` to `.env` and fill in only what you use. A variable already exported in the shell wins over `.env`. `.env` wins over the YAML file. The process never logs secret values.

| Variable | Required for | Example |
| --- | --- | --- |
| `OPENAI_API_KEY` | Any live call | `sk-...` |
| `PIPELINE_MODE` | Choosing the live pipeline | `modular` or `realtime` |
| `ISOLATION_ROUTE` | Default route | `raw`, `krisp_isolation`, `krisp_split_path` |
| `KRISP_BACKEND` | Who cleans audio on a live Krisp route | `cloud` or `viva` |
| `KRISP_API_KEY` | Krisp Cloud | from the Krisp developer portal |
| `KRISP_VIVA_API_KEY` | Krisp VIVA SDK 1.6.1+ | from the Krisp developer portal |
| `KRISP_VIVA_FILTER_MODEL_PATH` | Krisp VIVA | `/path/to/krisp-viva-model.kef` |
| `HOST` / `PORT` | Bind address | `127.0.0.1` / `7865` |

Then:

```bash
make live-agent
```

`make live-agent` is the same server as `make app`, and it exits if `OPENAI_API_KEY` is missing. In the studio, **Start live call** connects the browser with `@pipecat-ai/small-webrtc-transport` to `POST /api/webrtc/offer`. Raw live calls need only the OpenAI key. Krisp routes also need the matching backend. If Krisp times out, is unreachable, or returns a frame of the wrong length during a live call, the call continues on raw audio and the report records that failover. Setup notes for the SDK and the websocket are in `docs/live-setup.md`.

The studio has three workspaces: Voice Studio, Feedback Reports, and System & Architecture. Reports can be searched and filtered by route, pipeline, sentiment, and keyword. System shows provider readiness as booleans only.

Control endpoints (demo, live, WebRTC, and saved reports) accept loopback clients only, and they reject a cross-site `Origin`.

## Verify

```bash
make check
```

That runs:

1. `pytest` — unit tests, SOLID contract tests, the import-direction test, API tests, the $0 demo across all three routes, and offline Pipecat pipeline assembly (no paid API calls)
2. `ruff check` and `ruff format --check`
3. `mypy --strict` on `src`, `tests`, and `scripts`
4. `cd web && npm test && npm run build`

`make test` is pytest only.

## Check live providers

```bash
make verify-live
```

Or point it at an env file you already have, without copying secrets into this repo:

```bash
ENV_FILE=/path/to/.env make verify-live
```

The command never prints secret values. A provider with no key is `SKIPPED`. A failed check is `FAIL` and the process exits non-zero.

| Step | Runs when |
| --- | --- |
| OpenAI STT + LLM + TTS and the feedback extractor | `OPENAI_API_KEY` is set. Uses a short spoken clip. Saves the record in a temporary database. |
| OpenAI Realtime session | `OPENAI_API_KEY` is set. Opens a session and closes it without generating a long reply. |
| Krisp Cloud voice isolation | `KRISP_API_KEY` is set. Sends about three seconds of audio and checks the cleaned length. |
| Local API and WebRTC offer | The studio is already running. Confirms health, that config contains no secret, and that an empty offer is rejected. |

## Docker

The image builds the web bundle, then runs the API as a non-root user. SQLite lives on a volume. A `.env` file is optional. Inside the container the process binds `0.0.0.0` so the published port works. The browser still talks to `127.0.0.1`, and control routes still reject any other `Host`.

```bash
docker compose up --build
```

`GET /api/health` is the liveness probe. `GET /api/ready` returns 200 when SQLite answers and 503 when it does not. Responses include `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `X-Request-ID`, and `X-Response-Time-Ms`. `LOG_FORMAT=json` switches logs to one JSON object per line. Secret values are redacted in text logs, JSON logs, and error bodies. Demo starts and WebRTC offers use an in-memory sliding window and return 429 when the limit is exceeded. Set `FEEDBACK_AGENT_CORS_ORIGINS` only if a browser on another origin should call the API.

## Layout

```
src/feedback_agent/
  domain/          models, routes, hearing rules
  ports/           protocols
  adapters/        isolators, pipelines, extractors, SQLite, Pipecat
  application/     demo, live, query, export
  api/             FastAPI plus the studio bundle
  bootstrap/       config and the composition root
web/               React studio (Vite)
configs/default.yaml
docs/architecture.md
docs/live-setup.md
tests/
```

## License

MIT. See `LICENSE`.
