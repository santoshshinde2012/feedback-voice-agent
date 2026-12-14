# Architecture

[Documentation](README.md) · [API reference](api.md) · [Testing](testing.md) · [Operations](operations.md)

Feedback Voice Agent runs a React Studio and a FastAPI application on one machine. Scripted demos and live calls produce the same [feedback record](../src/feedback_agent/domain/models.py). They differ in how they collect turns, measure audio and extract feedback.

| Concern | Scripted demo | Live microphone |
| --- | --- | --- |
| Input | Labeled phrases from a local scenario | Browser microphone over WebRTC |
| Agent replies | Scripted strategy for the selected mode | Pipecat with OpenAI Modular or Realtime services |
| Cleaning | Deterministic simulation or raw passthrough | Krisp Cloud, local VIVA or raw passthrough |
| Studio updates | Server-sent events (SSE) | Pipecat client callbacks over the live connection |
| Extraction | Local rules | OpenAI with a local fallback for handled extraction failures |
| Completion | Fetch the record after `done` | Disconnect, then poll for the saved record |

## Runtime and dependencies

[The launcher](../src/feedback_agent/__main__.py) configures the process and starts Uvicorn. The [application factory](../src/feedback_agent/bootstrap/server.py) loads settings, builds the [dependency container](../src/feedback_agent/bootstrap/container.py) and supplies it to [FastAPI](../src/feedback_agent/api/app.py) through the [StudioServices protocol](../src/feedback_agent/application/runtime.py).

The arrows below show the main Python import directions. Bootstrap chooses implementations. Application services depend on protocols that describe the operations they need.

```mermaid
flowchart TD
    B[Bootstrap] --> H[HTTP API]
    B --> A[Application services]
    B --> D[Adapters]
    H --> A
    H --> O[Observability]
    D --> A
    H --> P[Ports]
    D --> P
    A --> P
    P --> M[Domain]
    A --> M
    H --> M
    D --> M
```

| Package | Responsibility | Start reading |
| --- | --- | --- |
| [Domain](../src/feedback_agent/domain) | Record validation, audio shape, speech labels, pipeline plans and search rules | [Models](../src/feedback_agent/domain/models.py) · [Hearing](../src/feedback_agent/domain/hearing.py) |
| [Ports](../src/feedback_agent/ports) | Protocols for audio, signaling, media, extraction, events and storage | [Audio](../src/feedback_agent/ports/audio.py) · [Storage](../src/feedback_agent/ports/storage.py) |
| [Application](../src/feedback_agent/application) | Call lifecycles, reporting, queries and exports | [Demo](../src/feedback_agent/application/demo_call.py) · [Live](../src/feedback_agent/application/live_call.py) · [Offers](../src/feedback_agent/application/offers.py) |
| [Adapters](../src/feedback_agent/adapters) | Provider clients, media processing, SQLite and in-memory implementations | [Pipecat](../src/feedback_agent/adapters/pipecat_runtime) · [Isolators](../src/feedback_agent/adapters/isolators) |
| [API](../src/feedback_agent/api) | HTTP validation, loopback policy, rate limits, streaming and the built Studio | [Routers](../src/feedback_agent/api/routers) · [Access checks](../src/feedback_agent/api/security.py) |
| [Bootstrap](../src/feedback_agent/bootstrap) | Settings, implementation selection and resource ownership | [Configuration](../src/feedback_agent/bootstrap/config.py) · [Container](../src/feedback_agent/bootstrap/container.py) |

The [import tests](../tests/test_architecture.py) inspect direct, aliased and relative imports. The domain has no dependencies on other project layers. The API and adapters can call application services independently. Neither imports the other. Vendor dependencies stay outside the use cases.

On the client, [useStudioCall](../web/src/hooks/useStudioCall.ts) manages call state and cancellation. The [HTTP client](../web/src/api/client.ts) handles streams and report lookup. The [media adapter](../web/src/api/live.ts) owns the Pipecat client and remote playback. Navigation, cancellation or a new session releases the previous call. The Studio displays **Saved** after it retrieves the record.

## Demo lifecycle

1. The [sessions router](../src/feedback_agent/api/routers/sessions.py) validates the route, pipeline, scenario and pacing. It publishes `queued` before launching a background task so an immediate subscriber can find the stream. The HTTP response reports `running`. With `wait=true` the router awaits the use case directly and skips the queue.
2. [DemoFeedbackUseCase](../src/feedback_agent/application/demo_call.py) publishes `running` and walks the [script](../src/feedback_agent/application/scenario.py). It selects the deterministic backend even when live credentials exist. Raw Mic bypasses cleaning.
3. The script labels speech, short answers and background voices. The deterministic cleaner suppresses short and background spans. [Hearing rules](../src/feedback_agent/domain/hearing.py) decide what reaches the turn detector and speech model. [Turn assembly](../src/feedback_agent/application/turns.py) records leakage, clipping and interruptions.
4. Each script step emits a `turn` when there is visible text and a cumulative `telemetry` event. Local rules extract the report. The writer saves it before the use case publishes `done`. A failed background task publishes `error`.
5. The Studio fetches `GET /api/feedback/{session_id}`. Closing the event stream stops playback in the browser. The server task can still finish and save.

The [event bus](../src/feedback_agent/adapters/events/memory_bus.py) keeps the histories of up to 256 recently updated sessions in memory. A late subscriber receives the backlog and then new events. History can disappear while the saved report remains available. See [SSE replay](api.md#follow-an-event-stream).

## Live call lifecycle

```mermaid
sequenceDiagram
    participant UI as Voice Studio
    participant API as Local API
    participant Media as Pipecat runner
    participant App as Live use case
    participant DB as SQLite
    UI->>API: Reserve route and pipeline
    API->>App: Check configuration and reserve
    App-->>API: Session ID
    API-->>UI: Session ID and offer path
    UI->>UI: Request microphone permission
    UI->>API: Send SDP offer with session ID
    API-->>UI: SDP answer and peer ID
    UI->>Media: Connect WebRTC media
    Media-->>UI: Agent audio and transcript updates
    UI->>Media: Disconnect
    Media->>App: Finalized turns and telemetry
    alt Caller speech and successful extraction
        App->>DB: Save feedback
        DB-->>App: Write complete
        App->>App: Publish done
        UI->>API: Fetch saved session
        API->>DB: Read report
        DB-->>API: Saved record
        API-->>UI: Report
    else Missing caller text or failed call
        Media->>Media: Publish error
    end
```

- **Reservation.** The [live use case](../src/feedback_agent/application/live_call.py) checks OpenAI configuration and the chosen cleaner. Up to 256 unclaimed reservations are held for five minutes each. At capacity, the oldest one is evicted. An active call can outlive this window.
- **Negotiation.** [LiveOfferService](../src/feedback_agent/application/offers.py) checks ownership before delegating to [WebRTC signaling](../src/feedback_agent/adapters/pipecat_runtime/signaling.py). A failed negotiation before media startup can leave an explicit reservation available for retry. A failed implicit reservation is discarded. An expired or already active session cannot start another runner.
- **Peer lifetime.** The first accepted offer starts one media runner. Renegotiation can rotate the peer ID while retaining the session ID. A stale peer ID cannot start a replacement call or accept more ICE candidates.
- **Finalization.** The [runner](../src/feedback_agent/adapters/pipecat_runtime/runner.py) stops the audio worker and hands finalized text and telemetry to the live use case. It requires a nonempty caller turn. The [extractor](../src/feedback_agent/adapters/extractors/openai_extractor.py) can fall back to [local rules](../src/feedback_agent/adapters/extractors/rule_based.py) on extraction, timeout or I/O errors. Review generated scores and follow-up permission against the transcript.
- **Completion.** The use case publishes `done` after the write succeeds. The browser retries `GET /api/sessions/{session_id}` on 404 for about 20 seconds after hang-up. A slow report may appear later in Feedback Reports. The [media adapter](../src/feedback_agent/adapters/pipecat_runtime/media_runner.py) publishes an error on failure and closes the call’s isolator during cleanup.

On shutdown the server cancels background demos, disconnects peers and lets active media tasks finish for up to five seconds. It cancels remaining work, waits for cleanup, drops reservations and closes storage. See [upgrade and rollback](operations.md#upgrade-and-rollback) before restarting an active server.

## Audio routing

A route chooses the audio heard by voice activity detection (VAD) and by the speech model. A pipeline chooses the services that process that audio. The two selections are independent.

| Route | Local VAD | Speech model | Consequence |
| --- | --- | --- | --- |
| Raw Mic | Original | Original | No cleaner delay. Background speech may interrupt the agent. |
| Krisp Isolation | Cleaned | Cleaned | Both listeners lose any short words suppressed by the cleaner. |
| Krisp Split Path | Cleaned copy | Original | The model retains short answers and can also receive bystander speech. |

[Pipeline assembly](../src/feedback_agent/adapters/pipecat_runtime/assembly.py) starts with transport input, an optional RTVI processor for client updates and `RouteAudioProcessor`. It ends with transport output and the assistant context aggregator.

| Mode | Stages between routing and output |
| --- | --- |
| Modular | `OpenAISTTService` → user aggregator → `OpenAILLMService` → `OpenAIRealtimeTTSService` |
| Realtime | User aggregator → `OpenAIRealtimeLLMService` with input transcription |

Both pipelines configure a local Silero analyzer on the user aggregator. On Realtime Split Path, the adapter explicitly disables provider turn detection by sending `null` so that the local analyzer controls interruptions. Other Realtime routes retain the provider default.

The [route processor](../src/feedback_agent/adapters/pipecat_runtime/processors.py) forwards raw frames immediately. For cleaned routes a worker batches whole 30 ms chunks, up to about three seconds per batch, and releases frames in order. Isolation replaces downstream audio with cleaned samples. Split Path forwards original samples and publishes the aligned cleaned copy through [CleanedFrameShare](../src/feedback_agent/adapters/pipecat_runtime/cleaned_audio.py). The [split analyzer](../src/feedback_agent/adapters/pipecat_runtime/vad.py) can reuse that copy without a second cleaner request.

### When cleaning falls behind

| Condition | Behavior |
| --- | --- |
| A cleaned VAD window is missing | Wait up to 0.5 seconds, then score the original window. Subsequent misses skip the wait until a cleaned window arrives. |
| Worker backlog exceeds four seconds | Release held frames unchanged and resume cleaning on new audio. |
| Backlog exceeds twelve seconds or the worker fails | Switch to raw audio for the rest of the call. Record `behind` or `error`. |
| Cleaner connection or processing fails | [FailoverIsolator](../src/feedback_agent/adapters/isolators/failover.py) uses raw audio for the rest of the call. Record `timeout` or `unavailable`. Connection gets ten seconds. Processing gets 2.5 seconds plus the batch’s audio duration. |

A persistent switch sets `telemetry.failover_to_raw` and `telemetry.failover_reason`. The record keeps the requested route. Brief passthrough or a missed VAD window can occur without that flag. Cleaning cannot guarantee that background audio stays private.

### Reading telemetry

- A demo uses known labels. Cleaned demos model 18 ms of isolation latency. Raw demos report zero. These values describe the simulation.
- The live runner averages batch cleaning latency over input frames. `isolation_latency_ms` excludes other stages such as speech generation and playback. Check `isolation_latency_basis` before comparing records.
- Live transcripts lack the demo’s labels for bystanders and short words. Zero leakage, clipping or false interruptions cannot prove the absence of those events. Live `frames_suppressed` counts frames in suppressed batches. Only labeled demo events contribute to the dashboard’s **Noise Blocked** total.

## Report storage and privacy

The [SQLite repository](../src/feedback_agent/adapters/storage/sqlite.py) uses WAL, serializes initial setup and opens a connection for each operation. It stores the validated record as JSON with structured columns and indexes for creation time, route and sentiment. It rejects nested keys named `pcm16`, `audio`, `audio_bytes`, `wav` or `samples` regardless of case.

Structured filters run in SQL. Keyword searches scan candidates using the same [matching rules](../src/feedback_agent/domain/search.py) as the in-memory store until the result limit is reached. Rare terms can require a full scan. The dashboard aggregates across all stored reports. [Exports](../src/feedback_agent/application/export.py) read from the query service.

The application handles call audio in memory. Transcripts and extracted reports persist, and live providers receive audio or text according to the route. Treat the database, exports and backups as private. See [data lifecycle](operations.md#data-lifecycle).

## Applying SOLID when making changes

| Principle | Design decision | How to verify a change |
| --- | --- | --- |
| Single responsibility | Routing chooses which audio each listener receives. Extraction creates a record. Storage persists it. | Exercise each responsibility independently before testing the complete call. |
| Open/closed | [IsolatorRegistry](../src/feedback_agent/adapters/isolators/registry.py) and [PipelineRegistry](../src/feedback_agent/adapters/pipelines/registry.py) select factories for existing modes. | Replace a registered implementation in the container and rerun its contract tests. |
| Liskov substitution | Implementations of each port must preserve its behavior, including frame shape, cleanup and result ordering. | Run the [isolator](../tests/test_isolator_contract.py), [extractor](../tests/test_extractor_contract.py), [pipeline](../tests/test_pipeline_contract.py) and [repository](../tests/test_repository_contract.py) contracts. |
| Interface segregation | Queries use `FeedbackReader`, saves use `FeedbackWriter` and each router receives its own services. | Pass the smallest protocol needed by the consumer. Keep provider keys and database paths out of the public settings snapshot. |
| Dependency inversion | Bootstrap injects adapters through ports. Use cases can run with local implementations. | Run [import checks](../tests/test_architecture.py) and exercise the use case without a network connection. |

**Adding a cleaner** requires a `VoiceCleaner` implementation with the same sample rate, channel count and sample count as the input. Register a per-call factory in the container and cover cleanup and failure behavior. A new backend identifier also requires configuration, readiness and Studio changes.

**Adding a live pipeline** requires a [stage plan](../src/feedback_agent/domain/catalog.py), Pipecat assembly, controls and [assembly tests](../tests/test_pipecat_assembly.py). The scripted registry supplies demo replies only. Exercise both the [offline suite and live checks](testing.md) for a change that affects both paths.
